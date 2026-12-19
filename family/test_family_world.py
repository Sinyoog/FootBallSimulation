# -*- coding: utf-8 -*-
"""가문 시스템 3단계 통합 테스트 — 실제 세이브(game.db) 사본에서 U-15 표기·16세 유스 진입(신인 1:1 대체)을 확인한다.
원본 세이브는 읽기만 한다(임시 폴더에 복사). 실행: 프로젝트 폴더에서  python3 -m family.test_family_world"""
import hashlib
import os
import random
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS, FAILS = [], []


def check(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    if not ok:
        FAILS.append(name)


def setup():
    tmp = tempfile.mkdtemp(prefix="family_world_")
    for f in ("game.db", "game.history.db"):
        if os.path.exists(os.path.join(ROOT, f)):
            shutil.copy(os.path.join(ROOT, f), os.path.join(tmp, f))
    os.chdir(tmp)
    import database
    database.DB_PATH = os.path.join(tmp, "game.db")
    database.flush_to_disk_async = lambda *a, **k: None
    database.init_db()
    return database.get_conn()


def ai_hash(c, exclude=()):
    h = hashlib.sha256()
    ex = set(exclude)
    for r in c.execute("SELECT * FROM ai_players ORDER BY id"):
        if r[0] not in ex:
            h.update(repr(tuple(r)).encode())
    return h.hexdigest()[:16]


def add_son(c, F, root, by, nat, z, u15=None):
    c.execute("""INSERT INTO family_members(lineage_parent_id, generation, is_player, sex, birth_year, birth_week,
                 given_name, surname, nat1, football_z, coach_z, career_status, target_children, marry_type,
                 plan_marry_age, u15_team_id, u15_year, created_year)
                 VALUES(?,1,0,'M',?,41,'민준','테스',?,?,0,'child',0,'none',NULL,?,?,?)""",
              (root, by, nat, z, u15, (by + 13) if u15 else None, by))
    return c.execute("SELECT MAX(id) FROM family_members").fetchone()[0]


def main():
    c = setup()
    from family import core as F
    import virtual_youth as VY
    random.seed(11)
    st0 = random.getstate()
    root = F.ensure_player_root(c, 2000)
    year = 2000                       # 끝난 시즌 — 새 시즌 2001에 16세가 되는 아들 = 1985년생
    youth = F._active_youth(c.cursor())
    kr = sorted(v for v, i in youth.items() if i[1] == "대한민국")
    vt_pref = kr[3]
    free15 = [r[0] for r in c.execute(
        "SELECT p.id FROM ai_players p JOIN teams t ON t.id=p.team_id WHERE t.classification_status='VIRTUAL_YOUTH' "
        "AND p.age=15 ORDER BY p.id")]
    first = min(free15)
    n_before = c.execute("SELECT COUNT(*) FROM ai_players").fetchone()[0]

    old = (F.ENTRY_PROB, F.U15_PROB)
    F.ENTRY_PROB = ((0, 1.0),)
    s1 = add_son(c, F, root, 1985, "대한민국", F.talent_cap_to_z(85), u15=vt_pref)    # U-15 구단 우선
    s2 = add_son(c, F, root, 1985, "대한민국", F.talent_cap_to_z(60))                 # 재능 맞는 구단
    s3 = add_son(c, F, root, 1985, "미국령 버진아일랜드", F.talent_cap_to_z(75))      # 국적 나라 유스로
    c.execute("UPDATE family_members SET custom_name='테스민준' WHERE id=?", (s1,))   # 진입 전 사용자가 지은 이름
    snap = {r[0]: tuple(r) for r in c.execute("SELECT * FROM ai_players ORDER BY id")}
    cur = c.cursor()
    done = F.youth_entry(cur, year, first)
    F.ENTRY_PROB = old[0]
    ms = {i: F._row(c, "SELECT * FROM family_members WHERE id=?", (i,)) for i in (s1, s2, s3)}
    pids = [ms[i]["ai_player_id"] for i in (s1, s2, s3)]
    rows = {p: F._row(c, "SELECT * FROM ai_players WHERE id=?", (p,)) for p in pids if p}
    n_after = c.execute("SELECT COUNT(*) FROM ai_players").fetchone()[0]
    names = {p: (c.execute("SELECT custom_name FROM ai_player_custom_names WHERE player_id=?", (p,)).fetchone() or [None])[0]
             for p in pids if p}
    ok = (done == 3 and n_after == n_before and all(pids) and rows[pids[0]]["team_id"] == vt_pref
          and all(r["age"] == 16 for r in rows.values())
          and rows[pids[0]]["nationality"] == "대한민국" and rows[pids[2]]["nationality"] == "미국령 버진아일랜드"
          and all(ms[i]["career_status"] == "youth" for i in (s1, s2, s3))
          and names[pids[0]] == "테스민준" and names[pids[1]] == F.family_code(s2, c)
          and names[pids[2]] == F.family_code(s3, c)
          and F.display_name(ms[s1], c) == "테스민준"
          and F.display_name(ms[s2], c) == F.family_code(s2, c))
    after = {r[0]: tuple(r) for r in c.execute("SELECT * FROM ai_players ORDER BY id")}
    changed = sorted(i for i in after if after[i] != snap.get(i))
    ok = ok and changed == sorted(pids) and set(after) == set(snap)
    check("W1 16세 진입: 신인 1:1 대체(인원 불변)·U-15 구단 우선·나이 16·국적·이름(지은 이름, 없으면 FAMILY 코드)", ok,
          f"진입 {done}명, 선수 수 {n_before}→{n_after}, 팀 {[rows[p]['team_id'] for p in pids]} (U-15 구단 {vt_pref}), "
          f"잠재력 {[rows[p]['potential_ovr'] for p in pids]}, 국적 {[rows[p]['nationality'] for p in pids]}, "
          f"바뀐 AI 행 {len(changed)}개(아들 3명뿐)")

    # W2 같은 오프시즌을 다시 처리해도 추가 대체 없음
    h1 = ai_hash(c)
    again = F.youth_entry(c.cursor(), year, first)
    check("W2 재처리 시 추가 대체 없음", again == 0 and ai_hash(c) == h1, f"재처리 {again}명")

    # W3 재능 적합도 — 잠재력 60 아들은 그 잠재력이 범위에 드는 구단으로
    vt2 = rows[pids[1]]["team_id"]
    fit2 = F.club_fit(c.cursor(), vt2, youth[vt2], ms[s2]["potential"])
    check("W3 재능에 맞는 구단(적합도 > 0.01)", fit2 > 0.01, f"잠재 {ms[s2]['potential']} → 유스팀 {vt2} 적합도 {fit2:.2f}")

    # W4 진입 판정 실패·자리 없음(→ 대기 → 17세 미진입)
    s4 = add_son(c, F, root, 1985, "대한민국", F.talent_cap_to_z(80))
    F.ENTRY_PROB = ((0, 0.0),)
    F.youth_entry(c.cursor(), year, first)
    F.ENTRY_PROB = ((0, 1.0),)
    s5 = add_son(c, F, root, 1985, "대한민국", F.talent_cap_to_z(80))
    F.youth_entry(c.cursor(), year, 10 ** 9)                 # 새 신인 없음 → 대기
    st5a = F._row(c, "SELECT career_status FROM family_members WHERE id=?", (s5,))["career_status"]
    F.youth_entry(c.cursor(), year + 1, 10 ** 9)             # 17세에도 없음 → 미진입
    st5b = F._row(c, "SELECT career_status FROM family_members WHERE id=?", (s5,))["career_status"]
    F.ENTRY_PROB = old[0]
    st4 = F._row(c, "SELECT career_status FROM family_members WHERE id=?", (s4,))["career_status"]
    check("W4 판정 탈락 → 미진입 / 자리 없음 → 대기 → 17세 미진입", (st4, st5a, st5b) == ("not_entered", "entry_wait", "not_entered"),
          f"{st4} / {st5a} → {st5b}")

    # W5 U-15 표기(13세가 되는 해 1주차) — AI 행을 만들지 않음
    F.U15_PROB = ((0, 1.0),)
    s6 = add_son(c, F, root, 2000 - 13 + 1, "대한민국", F.talent_cap_to_z(70))      # 2001년에 13세
    n0 = c.execute("SELECT COUNT(*) FROM ai_players").fetchone()[0]
    F.on_week(2001, 1, c)
    F.U15_PROB = old[1]
    m6 = F._row(c, "SELECT * FROM family_members WHERE id=?", (s6,))
    n1 = c.execute("SELECT COUNT(*) FROM ai_players").fetchone()[0]
    check("W5 U-15 표기만(선수 행 없음)·유스팀 하나", m6["u15_year"] == 2001 and m6["u15_team_id"] in youth
          and n0 == n1 and m6["ai_player_id"] is None,
          f"U-15 {m6['u15_team_id']} ({youth.get(m6['u15_team_id'], (0, '?'))[1]}), 선수 수 {n0}→{n1}")

    # W6 실제 입단 함수(sa_intake) 경로 — 15세 몇 명을 비워 진짜 신인이 생기게 한 뒤 훅이 하나를 바꾸는지
    vt_e = sorted(v for v, i in youth.items() if i[1] == "잉글랜드")[0]
    gone = [r[0] for r in c.execute("SELECT id FROM ai_players WHERE team_id=? AND age=15 ORDER BY id LIMIT 3", (vt_e,))]
    c.execute(f"DELETE FROM ai_players WHERE id IN ({','.join(map(str, gone))})")
    F.ENTRY_PROB = ((0, 1.0),)
    s7 = add_son(c, F, root, 1985, "잉글랜드", F.talent_cap_to_z(80), u15=vt_e)
    n_a = c.execute("SELECT COUNT(*) FROM ai_players").fetchone()[0]
    made = VY.sa_intake(c.cursor(), year)
    F.ENTRY_PROB = old[0]
    m7 = F._row(c, "SELECT * FROM family_members WHERE id=?", (s7,))
    n_b = c.execute("SELECT COUNT(*) FROM ai_players").fetchone()[0]
    r7 = F._row(c, "SELECT * FROM ai_players WHERE id=?", (m7["ai_player_id"],)) if m7["ai_player_id"] else None
    check("W6 sa_intake 훅: 생성된 신인 중 1명을 아들로(인원 = 생성 인원 그대로)",
          r7 is not None and r7["team_id"] == vt_e and r7["age"] == 16 and n_b - n_a == made,
          f"입단 {made}명, 선수 수 +{n_b - n_a}, 아들 → 팀 {r7['team_id'] if r7 else None}")

    # ── 5단계 ──────────────────────────────────────────────────────────────────────────────────────────
    import database as D
    from constants import ai_player_code
    # W8 이름 바꾸기 동기화 — 가문 창 → 세계 축구 기록실 표(ai_player_custom_names), 기록실 → 가문 표시, 비우면 AI 코드
    m2 = F._row(c, "SELECT * FROM family_members WHERE id=?", (s2,))
    F.rename_member(s2, "가문둘째", c)
    a1 = (c.execute("SELECT custom_name FROM ai_player_custom_names WHERE player_id=?", (m2["ai_player_id"],)).fetchone()
          or [None])[0]
    D.set_ai_player_custom_name(m2["ai_player_id"], "기록실이름", c)
    a2 = F.display_name(m2, c)
    F.rename_member(s2, "", c)
    a3 = F.display_name(m2, c)
    cw = add_son(c, F, root, 1990, "대한민국", 0.0)
    c.execute("UPDATE family_members SET sex='F', career_status='civilian' WHERE id=?", (cw,))
    mw = F._row(c, "SELECT * FROM family_members WHERE id=?", (cw,))
    a4 = F.display_name(mw, c)
    F.rename_member(cw, "막내딸", c)
    a5 = F.display_name(F._row(c, "SELECT * FROM family_members WHERE id=?", (cw,)), c)
    a6 = D.family_default_name(player_id=m2["ai_player_id"], conn=c)
    D.set_ai_player_custom_name(m2["ai_player_id"], "", c)            # 기록실에서 비우면 → AI 코드가 아니라 FAMILY 코드
    a7 = (c.execute("SELECT custom_name FROM ai_player_custom_names WHERE player_id=?", (m2["ai_player_id"],)).fetchone()
          or [None])[0]
    check("W8 이름 변경 동기화(가문 ↔ 기록실, 비우면 FAMILY 코드, 연결 전에도 FAMILY 코드)",
          (a1, a2, a3, a4, a5, a6, a7) == ("가문둘째", "기록실이름", F.family_code(s2, c), F.family_code(cw, c), "막내딸",
                                           F.family_code(s2, c), F.family_code(s2, c))
          and a4.startswith("FAMILY") and a3 != ai_player_code(m2["ai_player_id"]),
          f"{a1} / {a2} / {a3} / {a4} / {a5} / {a6} / {a7}")

    # W9 22세 진로 — 지도자 약 20%(상위 1% ≈ 58%) · 관계자 10% · 일반인, 대표 국적, 한 번만
    key = F.family_key(c)
    ids = []
    for i in range(6000):
        cz = 2.6 if i < 1500 else ((-1.0) ** i) * 0.0 + (random.Random(i).gauss(0, 1))
        c.execute("""INSERT INTO family_members(lineage_parent_id, generation, is_player, sex, birth_year, birth_week,
                     nat1, football_z, coach_z, career_status, target_children, marry_type, created_year)
                     VALUES(?,1,0,'F',1978,41,'대한민국',0,?,'child',0,'none',1978)""", (root, cz))
        ids.append(c.execute("SELECT MAX(id) FROM family_members").fetchone()[0])
    random.setstate(st0)
    for i in ids:
        F.judge_career(c, F._row(c, "SELECT * FROM family_members WHERE id=?", (i,)), 2000, key)
    rs = F._rows(c, f"SELECT id, career_status, rep_nat, coach_z FROM family_members WHERE id BETWEEN {ids[0]} AND {ids[-1]}")
    top = [r for r in rs if r["id"] < ids[1500]]
    rest = [r for r in rs if r["id"] >= ids[1500]]
    p_top = sum(r["career_status"] == "coach_wait" for r in top) / len(top)
    p_all = sum(r["career_status"] == "coach_wait" for r in rest) / len(rest)
    p_staff = sum(r["career_status"] == "staff" for r in rest) / len(rest)
    ok9 = abs(p_top - 0.5825) < 0.04 and abs(p_all - 0.20) < 0.02 and abs(p_staff - 0.10) < 0.015 \
        and all(r["rep_nat"] == "대한민국" for r in rs) and random.getstate() == st0
    c.execute(f"DELETE FROM family_members WHERE id BETWEEN {ids[0]} AND {ids[-1]}")
    check("W9 22세 진로(지도자 평균 20%·상위1% 58%·관계자 10%)", ok9,
          f"상위1% 지도자 {p_top:.3f} / 전체 지도자 {p_all:.3f} / 관계자 {p_staff:.3f}")

    # W10 유스 감독 진입 — 비선출 신규 자리만 1:1 대체(감독 수·자리·다른 사람 그대로), 연결·지은 이름 이전
    import youth_coach as YC
    def _snap():
        mg = {r[0]: tuple(r) for r in c.execute("SELECT * FROM managers ORDER BY id")}
        ln = [tuple(r) for r in c.execute("SELECT manager_id, team_id, seat, title, start_year, end_year, origin "
                                          "FROM youth_coach_links ORDER BY id")]
        return mg, ln
    c.commit()
    c.execute("SAVEPOINT w10")
    st_a = dict(YC.offseason_pass(c, year))
    mg_a, ln_a = _snap()
    c.execute("ROLLBACK TO w10")
    _before = set(_snap()[0])
    new_np = [x[0] for x in ln_a if x[0] not in _before and x[6] == "nonplayer"]
    nat0 = mg_a[new_np[0]][2] if new_np else None
    fam_c = []
    for k in range(2):
        fid = add_son(c, F, root, year - 40 - k, nat0 or "대한민국", 0.0)
        c.execute("UPDATE family_members SET sex='F', career_status='coach_wait', rep_nat=?, coach_z=?, custom_name=? "
                  "WHERE id=?", (nat0, 3.2 if k == 0 else -0.5, "가문코치" if k == 0 else None, fid))
        fam_c.append(fid)
    st_b = dict(YC.offseason_pass(c, year))
    mg_b, ln_b = _snap()
    fm = [F._row(c, "SELECT * FROM family_members WHERE id=?", (i,)) for i in fam_c]
    linked = [m for m in fm if m["manager_id"]]
    same_ids = set(mg_a) == set(mg_b) and [x[:4] + x[5:] for x in ln_a] == [x[:4] + x[5:] for x in ln_b]
    diff = [i for i in mg_a if mg_a[i] != mg_b[i]]
    ok10 = (bool(new_np) and same_ids and st_b.get("new_family", 0) == len(linked) >= 1
            and all(mg_b[m["manager_id"]][3] == m["birth_year"] for m in linked)
            and set(diff) <= {m["manager_id"] for m in linked}
            and all(m["career_status"] == "coach" for m in linked)
            and ((c.execute("SELECT custom_name FROM manager_custom_names WHERE manager_id=?",
                            (fm[0]["manager_id"],)).fetchone() or [None])[0] == "가문코치" if fm[0]["manager_id"] else True)
            and F.display_name(fm[0], c) in ("가문코치", F.family_code(fm[0]["id"])))
    check("W10 유스 감독 진입(비선출 신규 자리 1:1, 감독 수·재임 그대로, 연결·이름 이전)", ok10,
          f"비선출 신규 {len(new_np)}자리({nat0}) · 가문 진입 {len(linked)}명 · 감독 id 집합 같음 {same_ids} · "
          f"바뀐 감독 행 {len(diff)}개"
          + "".join(f" [{m['id']}: 지휘z {m['coach_z']:+.1f} → 감독 능력 "
                    f"{tuple(c.execute('SELECT manager_ability, assistant_ability FROM managers WHERE id=?', (m['manager_id'],)).fetchone())}]"
                    for m in linked))
    c.execute("RELEASE w10")

    # W13 유스 감독 진입 나이 하한 26세(2026-12-19 확정) — 25세 제외·26세 가능, 일반 AI 규칙 그대로
    y13 = 2010
    f25 = add_son(c, F, root, y13 - 25, "대한민국", 0.0)
    f26 = add_son(c, F, root, y13 - 26, "대한민국", 0.0)
    c.execute(f"UPDATE family_members SET sex='F', career_status='coach_wait', rep_nat='대한민국' WHERE id IN ({f25},{f26})")
    t1_ = F.take_youth_coach(c, "대한민국", y13)
    t2_ = F.take_youth_coach(c, "대한민국", y13, {f26})
    c.execute(f"DELETE FROM family_members WHERE id IN ({f25},{f26})")
    import constants as _C
    check("W13 유스 감독 진입 하한 26세(25세 대기 · 일반 비선출 신규 34세 그대로)",
          t1_ is not None and t1_["id"] == f26 and t2_ is None and _C.MANAGER_ROOKIE_AGE_MIN == 34,
          f"26세 → {t1_['id'] if t1_ else None}(={f26}) · 25세만 남으면 {t2_}")

    # W14 가문 출신 1군 감독 승격 하한 30세 — 수석 내부 승격·유스 내부 승격·다른 구단 신인 자리 후보에서 제외
    import assistant_coach as AC
    my = 2010
    asst = c.execute("""SELECT a.manager_id, a.team_id, a.start_year, m.nationality, COALESCE(m.manager_ability,0)
                        FROM team_assistants a JOIN managers m ON m.id=a.manager_id
                        WHERE a.end_year IS NULL AND COALESCE(a.job_kind,'club')='club' AND m.status='assistant'
                        ORDER BY a.manager_id LIMIT 1""").fetchone()
    res14 = None
    if asst:
        aid, tid14, sy, nat14, ab14 = int(asst[0]), int(asst[1]), int(asst[2] or 0), asst[3], int(asst[4])
        old_by = c.execute("SELECT birth_year FROM managers WHERE id=?", (aid,)).fetchone()[0]
        fm14 = add_son(c, F, root, my - 29, nat14, 0.0)
        c.execute("UPDATE family_members SET manager_id=?, career_status='coach' WHERE id=?", (aid, fm14))
        c.execute("UPDATE managers SET birth_year=? WHERE id=?", (my - 29, aid))
        salt = D.get_world_salt()
        ctx29 = AC.MarketCtx(c, my, salt)
        # 요구 능력을 그 사람 능력 근처로 — 일반 판정이면 뽑힐 수 있는 조건
        g29 = (aid in ctx29.fam_young, ctx29.try_promote(tid14, ab14, 4),
               aid in [a for a in ctx29.by_nat.get(nat14, ()) if a not in ctx29.fam_young])
        c.execute("UPDATE managers SET birth_year=? WHERE id=?", (my - 30, aid))
        ctx30 = AC.MarketCtx(c, my, salt)
        g30 = (aid in ctx30.fam_young, ctx30.club_seat.get(tid14, (None,))[0] == aid)
        c.execute("UPDATE managers SET birth_year=? WHERE id=?", (old_by, aid))
        c.execute("DELETE FROM family_members WHERE id=?", (fm14,))
        ctx_n = AC.MarketCtx(c, my, salt)
        res14 = (g29, g30, ctx_n.fam_young)
    check("W14 가문 출신 감독 승격 하한 30세(29세 제외 · 30세 후보 · 가족 없으면 빈 집합)",
          res14 is not None and res14[0] == (True, None, False) and res14[1] == (False, True) and res14[2] == set(),
          f"{res14}")

    # W11 선출 감독 연결 + 지휘 재능 가중(가문 출신만, 가족 없으면 표 비움)
    c.execute("DELETE FROM family_members WHERE id IN (%s)" % ",".join(map(str, fam_c)))
    F.refresh_explayer_mult(c)
    k_on = dict(F._EXP_MULT)
    m3 = F._row(c, "SELECT * FROM family_members WHERE id=?", (s3,))
    c.execute("UPDATE family_members SET coach_z=2.6 WHERE id=?", (s3,))
    F.refresh_explayer_mult(c)
    mult3 = F.explayer_mult(m3["ai_player_id"])
    c.execute("INSERT INTO managers(name, nationality, birth_year, retired, from_player_id) VALUES('', '대한민국', 1985, 0, ?)",
              (m3["ai_player_id"],))
    mid3 = c.execute("SELECT MAX(id) FROM managers").fetchone()[0]
    F.sync_links(c)
    m3b = F._row(c, "SELECT * FROM family_members WHERE id=?", (s3,))
    F.rename_member(s3, "셋째감독", c)
    nm = (c.execute("SELECT custom_name FROM ai_player_custom_names WHERE player_id=?", (m3["ai_player_id"],)).fetchone()
          or [None])[0]
    c.execute("DELETE FROM family_members")
    F.refresh_explayer_mult(c)
    import youth_coach as _yc
    ws0 = [1.0, 2.0]
    check("W11 선출 감독 연결·이름(선수 이름 표)·지휘 재능 가중(가족 없으면 그대로)",
          mult3 == 2.5 and m3b["manager_id"] == mid3 and m3b["career_status"] == "coach" and nm == "셋째감독"
          and not F._EXP_MULT and _yc._fam_weights([(1,), (2,)], ws0) is ws0 and len(k_on) >= 1,
          f"배율 {mult3} · 감독 {m3b['manager_id']}/{mid3} · 상태 {m3b['career_status']} · 이름 {nm}")

    # W15 [2026-12-19] 성인 하부 리그 진입 — 은퇴 대체 신인 1명과 1:1, 사는 나라 → 보유 국적, 맨 아래 부수부터 잠재력 맞춰 위로,
    #     외국인 자리면 원래 외국인 신인만, 다른 행·인원·전역 난수 그대로
    kr = c.execute("SELECT id FROM countries WHERE name='대한민국'").fetchone()[0]
    rk = c.execute("""SELECT p.id FROM ai_players p JOIN teams t ON t.id=p.team_id
                      WHERE t.country_id=? AND COALESCE(t.classification_status,'')!='VIRTUAL_YOUTH'
                      AND t.current_tier BETWEEN 1 AND 7 ORDER BY t.current_tier, p.id""", (kr,)).fetchall()
    tiers_kr = sorted({r[0] for r in c.execute("""SELECT DISTINCT current_tier FROM teams WHERE country_id=?
                       AND COALESCE(classification_status,'')!='VIRTUAL_YOUTH' AND current_tier BETWEEN 1 AND 7""", (kr,))})
    # 부수마다 6명씩 이번 오프시즌 은퇴 대체 신인으로 표시(외국인 1명 포함)
    marked = []
    for t in tiers_kr:
        ids = [r[0] for r in c.execute("""SELECT p.id FROM ai_players p JOIN teams t ON t.id=p.team_id WHERE t.country_id=?
                                          AND t.current_tier=? AND COALESCE(t.classification_status,'')!='VIRTUAL_YOUTH'
                                          ORDER BY p.id LIMIT 6""", (kr, t))]
        for k, pid in enumerate(ids):
            c.execute("UPDATE ai_players SET creation_source='retire_repl', created_year=2010, nationality=?, "
                      "true_nationality=?, quota_local_country='' WHERE id=?",
                      ("브라질" if k == 0 else "대한민국", "브라질" if k == 0 else "대한민국", pid))
            marked.append(pid)
    lo_pot = add_son(c, F, root, 2011 - 18, "대한민국", F.talent_cap_to_z(50))
    hi_pot = add_son(c, F, root, 2011 - 19, "대한민국", -9)
    c.execute("UPDATE family_members SET football_z=? WHERE id=?", (8.0, hi_pot))        # 잠재력 99 — 1부까지 올라감
    jp = add_son(c, F, root, 2011 - 20, "일본", F.talent_cap_to_z(50))                   # 일본 국적 · 한국 거주 → 외국인 자리만
    young = add_son(c, F, root, 2011 - 17, "대한민국", 0.0)                              # 17세 — 대상 아님
    for s_ in (lo_pot, hi_pot, jp, young):
        c.execute("UPDATE family_members SET career_status='not_entered', res_country='대한민국', res_src='fixed' WHERE id=?",
                  (s_,))
    n0 = c.execute("SELECT COUNT(*) FROM ai_players").fetchone()[0]
    st_r = random.getstate()
    old_sp = F.SENIOR_PROB
    F.SENIOR_PROB = ((0, 1.0),)
    pot_lo = F.child_potential(F._row(c, "SELECT * FROM family_members WHERE id=?", (lo_pot,)))
    h_before = ai_hash(c, exclude=marked)
    done = F.senior_entry(c.cursor(), 2010)
    F.SENIOR_PROB = old_sp
    n1 = c.execute("SELECT COUNT(*) FROM ai_players").fetchone()[0]
    h_after = ai_hash(c, exclude=marked)
    info = {}
    for s_ in (lo_pot, hi_pot, jp, young):
        m_ = F._row(c, "SELECT * FROM family_members WHERE id=?", (s_,))
        pid = m_["ai_player_id"]
        r_ = c.execute("""SELECT t.current_tier, p.nationality, p.age, p.creation_source FROM ai_players p
                          JOIN teams t ON t.id=p.team_id WHERE p.id=?""", (pid,)).fetchone() if pid else None
        info[s_] = (m_["career_status"], tuple(r_) if r_ else None)
    lo_ok = info[lo_pot][1] and info[lo_pot][1][1] == "대한민국" and info[lo_pot][1][2] == 18
    hi_ok = info[hi_pot][1] and info[hi_pot][1][0] == min(tiers_kr)
    jp_ok = info[jp][1] and info[jp][1][1] == "일본"
    jp_was_foreign = False
    if info[jp][1]:
        pid = F._row(c, "SELECT ai_player_id FROM family_members WHERE id=?", (jp,))["ai_player_id"]
        jp_was_foreign = marked.index(pid) % 6 == 0 if pid in marked else False
    ev = c.execute("SELECT COUNT(*) FROM family_events WHERE kind='senior_entry'").fetchone()[0]
    check("W15 성인 하부 리그 진입 — 1:1(인원 그대로)·사는 나라·맨 아래부터 잠재력 맞춰 위로·외국인 자리·17세 제외·다른 행 그대로",
          done == 3 and n0 == n1 and h_before == h_after and lo_ok and hi_ok and jp_ok and jp_was_foreign
          and info[young][0] == "not_entered" and info[young][1] is None and ev == 3 and random.getstate() == st_r,
          f"{done}명 · 인원 {n0}→{n1} · 다른 행 해시 같음 {h_before == h_after} · 부수 {tiers_kr} · "
          f"잠재력 {pot_lo} → {info[lo_pot]} / 99 → {info[hi_pot]} / 일본 국적 → {info[jp]} (원래 외국인 자리 {jp_was_foreign})"
          f" / 17세 {info[young]}")

    # W5b [2026-12-19] 유스 나라 먼저 → 구단 — 대한민국 아들(아빠 K리그 소속): 낮은 잠재력은 대한민국 압도적, 잠재력이 오를수록
    #     해외 비율 증가, 75 미만 해외는 아시아만, 고른 구단은 잠재력 적합 범위 안
    kr_team = c.execute("""SELECT t.id FROM teams t JOIN countries cn ON cn.id=t.country_id WHERE cn.name='대한민국'
                           AND COALESCE(t.classification_status,'')!='VIRTUAL_YOUTH' AND t.current_tier=1
                           ORDER BY t.id LIMIT 1""").fetchone()[0]
    mp0 = c.execute("SELECT nationality, current_team_id FROM my_player WHERE id=1").fetchone()
    c.execute("UPDATE my_player SET nationality='대한민국', current_team_id=? WHERE id=1", (kr_team,))
    rootk = F.ensure_player_root(c)                     # 앞 단계에서 뿌리가 다시 만들어졌을 수 있다
    sk = add_son(c, F, rootk, 1990, "대한민국", 0.0)
    mk = F._row(c, "SELECT * FROM family_members WHERE id=?", (sk,))
    cwk = F.country_weights(c, mk)
    cur5 = c.cursor()
    asia = {r[0] for r in c.execute("SELECT name FROM countries WHERE continent='아시아'")}
    rows5, ok5b = [], True
    prev_ab = -1
    for pot in (50, 60, 70, 85):
        n_kr = n_ab = n_out = n_fit = 0
        N = 600
        for k in range(N):
            vt = F.pick_youth_team(cur5, mk, pot, set(youth), youth, (k + 0.5) / N, cw=cwk)
            cn = youth[vt][1]
            n_kr += cn == "대한민국"
            n_ab += cn not in cwk
            n_out += cn not in cwk and cn not in asia
            n_fit += F.club_fit(cur5, vt, youth[vt], pot) >= F.FIT_MIN
        ab = n_ab / N
        home_fit = any(F.club_fit(cur5, v, youth[v], pot) >= F.FIT_MIN for v in youth if youth[v][1] in cwk)
        exp_ab = F.prob_by_pot(F.ABROAD_P, pot) if home_fit else 1.0     # 국내권에 맞는 팀이 없으면 해외
        ok5b &= abs(ab - exp_ab) < 0.05 and n_fit == N and ab >= prev_ab and (pot >= F.ABROAD_WORLD_POT or n_out == 0)
        if pot < 65:
            ok5b &= n_kr / N >= 0.85
        prev_ab = ab
        rows5.append(f"잠재력 {pot}{'' if home_fit else '(국내 적합 팀 없음)'}: 대한민국 {n_kr / N:.2f} · 해외 {ab:.2f}(목표 {exp_ab:.2f}) · 아시아 밖 {n_out / N:.2f} · 적합 {n_fit}/{N}")
    c.execute("UPDATE my_player SET nationality=?, current_team_id=? WHERE id=1", tuple(mp0))
    c.execute("DELETE FROM family_members WHERE id=?", (sk,))
    check("W5b 유스 나라 먼저 → 구단 — 낮은 잠재력 국내 압도·잠재력↑ 해외↑·75 미만 해외는 같은 대륙·구단은 적합 범위 안",
          ok5b, f"국내권 {cwk} · " + " / ".join(rows5))

    # W16 [2026-12-19] 가문 후손(자식·손자)은 국가 등급별 90+ 정원(대한민국 B = 5명) 계산·깎기에서 빠진다
    import ai_lifecycle as AL
    import database as DBm
    kr_ids = [r[0] for r in c.execute("SELECT id FROM ai_players WHERE nationality='대한민국' AND true_nationality='대한민국' "
                                      "AND id NOT IN (SELECT ai_player_id FROM family_members WHERE ai_player_id IS NOT NULL) "
                                      "ORDER BY id LIMIT 8")]                 # 앞 단계에서 가족에 연결된 선수는 빼고 고른다
    c.execute("UPDATE ai_players SET ovr=MIN(ovr, 80) WHERE nationality='대한민국' AND ovr>=90")
    c.execute("UPDATE family_members SET ai_player_id=NULL WHERE ai_player_id IS NOT NULL AND id NOT IN "
              "(SELECT id FROM family_members WHERE is_player=1)")   # 앞 단계 연결은 이 항목에선 끊어 둔다(정원 계산을 깨끗이)
    for k, pid in enumerate(kr_ids):
        c.execute("UPDATE ai_players SET ovr=?, ovr_user_locked=0 WHERE id=?", (98 - k, pid))   # 98..91
    rootw = F.ensure_player_root(c)
    son16 = add_son(c, F, rootw, 1990, "대한민국", 0.0)
    c.execute("UPDATE family_members SET ai_player_id=?, career_status='player' WHERE id=?", (kr_ids[6], son16))  # 92
    gs16 = add_son(c, F, son16, 2010, "대한민국", 0.0)
    c.execute("UPDATE family_members SET ai_player_id=?, career_status='player', generation=3 WHERE id=?",
              (kr_ids[7], gs16))                                                                                  # 91
    slot = DBm.intl_breakout_slot_count("대한민국", 90, c)
    _st16 = random.getstate()            # 깎기는 게임 코드라 전역 난수를 쓴다 — W7 판정과 섞이지 않게 되돌린다
    AL._enforce_intl_breakout_caps(c, 2000)
    random.setstate(_st16)
    after = {pid: c.execute("SELECT ovr FROM ai_players WHERE id=?", (pid,)).fetchone()[0] for pid in kr_ids}
    nonfam_hi = sum(1 for pid in kr_ids[:6] if after[pid] >= 90)
    ok16 = (after[kr_ids[6]] == 92 and after[kr_ids[7]] == 91 and nonfam_hi == 5 and after[kr_ids[5]] < 90
            and all(after[kr_ids[k]] == 98 - k for k in range(5)) and slot == 6)
    check("W16 자식·손자는 국가 등급별 90+ 정원(대한민국 5명) 계산·깎기 제외 — 다른 선수는 예전 그대로", ok16,
          f"정원 사용 {slot}(가문 2명 제외) · 깎기 뒤 {[after[p] for p in kr_ids]} (뒤 2명이 자식 92·손자 91)")
    c.execute("DELETE FROM family_members WHERE id IN (?,?)", (son16, gs16))

    check("W7 게임 전역 난수 무소비", random.getstate() == st0)

    # W12 초기화 — 가족 표 전부 비움 → 새 선수 만들면 새 뿌리 하나만
    c.commit()
    D.reset_game_data(skip_ai_regen=True)
    c2 = D.get_conn()
    cnt = [c2.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
           for t in ("family_members", "family_pregnancies", "family_events", "family_meta")]
    import game_engine as GE
    GE.create_player("가문 테스트", "ST", "", nationality="대한민국", talent_tier=None, start_year=2000, start_age=16)
    c3 = D.get_conn()
    after = c3.execute("SELECT COUNT(*), SUM(is_player) FROM family_members").fetchone()
    nm_root = F.display_name(F._row(c3, "SELECT * FROM family_members WHERE is_player=1"), c3)
    sn = F._row(c3, "SELECT surname, given_name FROM family_members WHERE is_player=1")
    check("W12 초기화 후 가족 표 0 → 새 선수 뿌리 1개(띄어 쓴 한국 이름 = 앞이 성)",
          cnt == [0, 0, 0, 0] and tuple(after) == (1, 1) and nm_root == "가문 테스트"
          and (sn["surname"], sn["given_name"]) == ("가문", "테스트"),
          f"초기화 후 {cnt} · 새로 만든 뒤 {tuple(after)} · 성 {sn['surname']} 이름 {sn['given_name']}")
    for name, ok, d in RESULTS:
        print(("통과 " if ok else "실패 ") + name + (f"  — {d}" if d else ""))
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} 통과")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())