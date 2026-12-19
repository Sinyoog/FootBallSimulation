# -*- coding: utf-8 -*-
"""[2026-12-19] 결혼 → 배우자 국적 → 출산 → 국적 상속 → 다음 세대까지 이어서 보는 장기 점검 — 세계 시뮬레이션 없이 가족 코드만.
결혼·배우자·출산·국적·사는 나라는 세계 표(ai_players 등)를 쓰지 않는 가족 전용 계산이라 가족만 수백 년 돌려 확인한다.
세계와 닿는 곳(16세 유스 입단·18~21세 하부 리그·지도자)은 test_family_world·통합 검증에서 이미 1:1로 확인했다.
  G1 사는 나라 상속 — 22세 전 아이는 가문 쪽 부모와 같은 나라, 22세 이후 고정·결혼 이사만, "군대" 없음
  G2 배우자 국적 — 결혼하는 순간의 사는 나라 기준: 해외 거주 60/35/5, 국적 나라 거주 95/5
  G3 국적 상속 — 자녀 국적 ⊆ 가문 쪽 부모 보유 ∪ 배우자 국적, 최대 2개 · 결혼 이사 비율 30%
  G4 세대 확장 — 세대별 인원·국적 구성 변화(서술) · 관계 무결성
  G5 처리 시간 — 가문이 커졌을 때 1년 처리 시간
  G6 가족 창 — 구성원 500명(판정)·2500명(참고)일 때 조회·창 만들기·가계도 전환 시간
실행: 프로젝트 폴더에서  python3 -m family.test_family_generations"""
import collections
import os
import shutil
import statistics as st
import sys
import tempfile
import time

from family import core as F
from family.test_family import new_db, add_member

RESULTS, FAILS = [], []
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def check(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    if not ok:
        FAILS.append(name)


def world_db(key, team_country):
    """가족 + 최소 세계(나라·팀·플레이어). 플레이어는 대한민국 국적, team_country 팀 소속."""
    c = new_db(key)
    c.executemany("INSERT INTO countries(name, continent) VALUES(?,?)",
                  [("잉글랜드", "유럽"), ("스페인", "유럽"), ("군대", "아시아")])
    cid = {r[1]: r[0] for r in c.execute("SELECT id, name FROM countries")}
    c.execute("CREATE TABLE teams(id INTEGER PRIMARY KEY, country_id INTEGER, classification_status TEXT)")
    c.executemany("INSERT INTO teams VALUES(?,?,NULL)", [(i + 1, cid[n]) for i, n in
                                                       enumerate(("대한민국", "잉글랜드", "스페인", "군대"))])
    tid = {"대한민국": 1, "잉글랜드": 2, "스페인": 3, "군대": 4}[team_country]
    c.execute("""CREATE TABLE my_player(id INTEGER PRIMARY KEY, nationality TEXT, nationality2 TEXT, nationality3 TEXT,
                 nationality4 TEXT, age INTEGER, current_team_id INTEGER, residency_country TEXT)""")
    c.execute("INSERT INTO my_player VALUES(1,'대한민국','','','',30,?,?)", (tid, team_country))
    root = add_member(c, "M", 1990, "대한민국", target=4, mtype="family", mage=26)
    c.execute("UPDATE family_members SET is_player=1, generation=0 WHERE id=?", (root,))
    return c, root


def main(n_fam=80, years=230):
    t0 = time.time()
    rec = []                                            # 결혼 순간 기록(사는 나라·보유 국적·배우자 국적)
    _orig = F.make_spouse

    def spy(conn, m, year, key, *a, **k):
        res = F.residence(conn, m)
        hn = F.held_nats(conn, m)
        own = F.own_nat(conn, m)
        _orig(conn, m, year, key, *a, **k)
        sp = conn.execute("SELECT spouse_nat FROM family_members WHERE id=?", (m["id"],)).fetchone()[0]
        rec.append((res, tuple(hn), own, sp))
    F.make_spouse = spy
    dbs = []
    year_cost = []
    for f in range(n_fam):
        team = ("잉글랜드", "대한민국", "스페인", "군대")[f % 4]
        c, root = world_db(9000 + f, team)
        # 플레이어 자녀 4명(실제 게임에선 버튼 — 여기선 바로 넣는다): 가족 코드가 그 아래 세대를 돌린다
        for k in range(4):
            kid = add_member(c, "M" if k % 2 == 0 else "F", 2020 + k, "대한민국", gen=1, parent=root)
            rng = F.make_rng(9000 + f, "seedplan", k)
            t, mt, a = F.draw_life_plan(rng)
            c.execute("UPDATE family_members SET target_children=?, marry_type=?, plan_marry_age=? WHERE id=?",
                      (t, mt, a, kid))
        for y in range(2021, 2021 + years):
            t1 = time.perf_counter()
            F.on_week(y, 1, c)
            F.on_week(y, 41, c)
            if f == 0:
                year_cost.append((y, c.execute("SELECT COUNT(*) FROM family_members").fetchone()[0],
                                  time.perf_counter() - t1))
        dbs.append((c, team))
    F.make_spouse = _orig
    end = 2021 + years - 1

    # G1 사는 나라 상속
    bad1, n_child, n_adult = [], 0, 0
    srcs = collections.Counter()
    for c, team in dbs:
        ms = {r["id"]: dict(r) for r in c.execute("SELECT * FROM family_members")}
        for m in ms.values():
            if m["is_player"]:
                continue
            res = F.residence(c, m)
            if res == "군대" or m.get("spouse_nat") == "군대" or "군대" in (m.get("nat1"), m.get("nat2")):
                bad1.append(("군대", m["id"]))
            age = end - m["birth_year"]
            par = ms.get(m["lineage_parent_id"])
            if age < F.CAREER_AGE and not m.get("res_src"):
                n_child += 1
                if par and res != F.residence(c, par):
                    bad1.append(("아이 ≠ 부모 나라", m["id"]))
            elif age >= F.CAREER_AGE + 1:
                n_adult += 1
                srcs[m.get("res_src")] += 1
                if m.get("res_src") not in ("fixed", "moved"):
                    bad1.append(("성인 저장값 없음", m["id"], m.get("res_src"), m.get("career_status")))
    check("G1 사는 나라 상속 — 22세 전 아이는 부모 나라 · 22세 이후 고정/결혼 이사 · 군대 없음", not bad1,
          f"아이 {n_child}명 · 성인 {n_adult}명 저장 {dict(srcs)} · 위반 {len(bad1)} {bad1[:3]}")

    # G2 배우자 국적(결혼 순간 기준)
    ab = [r for r in rec if r[0] and r[0] not in r[1]]
    hm = [r for r in rec if not (r[0] and r[0] not in r[1])]
    ab_res = sum(r[3] == r[0] for r in ab) / max(1, len(ab))
    ab_own = sum(r[3] == r[2] for r in ab) / max(1, len(ab))
    hm_home = sum(r[3] == (r[0] if r[0] in r[1] else r[2]) for r in hm) / max(1, len(hm))
    tol_ab = 3 * (0.25 / max(1, len(ab))) ** 0.5
    tol_hm = 3 * (0.05 / max(1, len(hm))) ** 0.5
    ok2 = len(ab) >= 200 and abs(ab_res - 0.60) < tol_ab + 0.01 and abs(ab_own - 0.35) < tol_ab + 0.01 \
        and abs(hm_home - 0.95) < tol_hm + 0.005 and all(r[3] != "군대" for r in rec)
    check("G2 배우자 국적 — 해외 거주 60/35/5 · 국적 나라 거주 95/5 (결혼하는 순간의 사는 나라 기준)", ok2,
          f"결혼 {len(rec)}건 · 해외 거주 {len(ab)}건: 사는 나라 {ab_res:.3f} · 내 국적 {ab_own:.3f} / "
          f"국적 나라 거주 {len(hm)}건: 그 나라 {hm_home:.3f}")

    # G3 국적 상속 · 결혼 이사
    bad3, moved, elig = [], 0, 0
    for c, team in dbs:
        ms = {r["id"]: dict(r) for r in c.execute("SELECT * FROM family_members")}
        for m in ms.values():
            par = ms.get(m["lineage_parent_id"])
            if par and not m["is_player"]:
                allowed = set(F.held_nats(c, par)) | ({par["spouse_nat"]} if par.get("spouse_nat") else set())
                mine = [x for x in (m.get("nat1"), m.get("nat2")) if x]
                if len(mine) > 2 or not set(mine) <= allowed or not mine:
                    bad3.append((m["id"], mine, sorted(allowed)))
        for r in c.execute("SELECT member_id, detail FROM family_events WHERE kind='move'"):
            moved += 1
    for r in rec:
        pass
    # 결혼 이사 대상: 활동 안 하는 후손이 다른 나라 배우자와 결혼한 경우(배우자 나라 ≠ 결혼 순간 사는 나라)
    elig = sum(1 for r in rec if r[3] and r[3] != r[0])
    mv = moved / max(1, elig)
    ok3 = not bad3 and abs(mv - 0.30) < 3 * (0.21 / max(1, elig)) ** 0.5 + 0.01
    check("G3 국적 상속(부모 보유 ∪ 배우자 국적, 최대 2개) · 결혼 이사 30%", ok3,
          f"국적 위반 {len(bad3)} {bad3[:2]} · 이사 {moved}/{elig} = {mv:.3f}")

    # G4 세대 확장 — 세대별 인원·대한민국 국적 보유 비율(서술) + 무결성
    gen = collections.Counter()
    kr = collections.Counter()
    by_team = collections.defaultdict(collections.Counter)
    bad4 = []
    for c, team in dbs:
        ms = {r["id"]: dict(r) for r in c.execute("SELECT * FROM family_members")}
        for m in ms.values():
            if m["is_player"]:
                continue
            g = m["generation"]
            gen[g] += 1
            kr[g] += "대한민국" in (m.get("nat1"), m.get("nat2"))
            if g <= 4:
                for n in (m.get("nat1"), m.get("nat2")):
                    if n:
                        by_team[team][n] += 1
            p = ms.get(m["lineage_parent_id"])
            if p is None or m["generation"] != p["generation"] + 1 or m["birth_year"] - p["birth_year"] < 21:
                bad4.append(m["id"])
    gl = " / ".join(f"{g}세대 {gen[g]}명(대한민국 보유 {kr[g] / gen[g] * 100:.0f}%)" for g in sorted(gen) if gen[g] >= 20)
    tl = " / ".join(f"아빠 {t} 소속: " + ", ".join(f"{n} {v}" for n, v in by_team[t].most_common(3)) for t in by_team)
    check("G4 세대 확장 — 관계 무결성(부모·세대·부모 나이)", not bad4, f"{gl} || 1~4세대 국적 상위 {tl}")

    # G5 처리 시간 — 첫 가문의 1년 처리 시간(가족 인원별)
    big = [x for x in year_cost if x[1] >= max(x[1] for x in year_cost) * 0.8]
    per_year = st.fmean(t for _y, _n, t in big)
    check("G5 처리 시간 — 가문이 커져도 1년 처리 1초 미만", per_year < 1.0,
          f"첫 가문 {year_cost[-1][1]}명일 때 1년 {per_year * 1000:.1f}ms · 전체 {n_fam}가문 × {years}년 {time.time() - t0:.0f}초")

    g6(500, judge=True)
    g6(2500, judge=False)
    for name, ok, d in RESULTS:
        print(("통과 " if ok else "실패 ") + name + (f"  — {d}" if d else ""))
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} 통과  ({time.time() - t0:.0f}초)")
    return 1 if FAILS else 0


def g6(n=2500, judge=True):
    """실제 세이브 사본에 구성원 n명(여러 세대)을 넣고 가족 창 조회·창 만들기·가계도 전환 시간을 잰다."""
    tmp = tempfile.mkdtemp(prefix="family_gen_")
    for f in ("game.db", "game.history.db"):
        if os.path.exists(os.path.join(ROOT, "DB", f)):
            shutil.copy(os.path.join(ROOT, "DB", f), os.path.join(tmp, f))
    cwd = os.getcwd()
    os.chdir(tmp)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    import database
    database.DB_PATH = os.path.join(tmp, "game.db")
    database.flush_to_disk_async = lambda *a, **k: None
    database.init_db()
    c = database.get_conn()
    root = F.ensure_player_root(c, 2000)
    parents = [root]
    made = 0
    g = 1
    while made < n:
        nxt = []
        for p in parents:
            for k in range(2):
                if made >= n:
                    break
                c.execute("""INSERT INTO family_members(lineage_parent_id, generation, is_player, sex, birth_year,
                             birth_week, nat1, football_z, coach_z, career_status, target_children, marry_type,
                             created_year, spouse_nat, married_year)
                             VALUES(?,?,0,?,?,41,'대한민국',0,0,'civilian',2,'family',2000,'잉글랜드',?)""",
                          (p, g, "M" if k == 0 else "F", 1990 + 25 * g, 2015 + 25 * g))
                nxt.append(c.execute("SELECT MAX(id) FROM family_members").fetchone()[0])
                made += 1
        parents, g = nxt, g + 1
    c.commit()
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    from family.window import FamilyWindow
    t1 = time.perf_counter()
    mem = F.members_for_window()
    t_q = time.perf_counter() - t1
    t1 = time.perf_counter()
    w = FamilyWindow()
    w.refresh()
    app.processEvents()
    t_w = time.perf_counter() - t1
    t1 = time.perf_counter()
    w.set_view("graph")
    app.processEvents()
    t_g = time.perf_counter() - t1
    w.close()
    os.chdir(cwd)
    if judge:     # 실제 게임 규모(한 가문 200여 년 ≈ 수백 명) — 각 2초 미만
        check(f"G6 가족 창 — 구성원 {len(mem)}명(세대 {g - 1}개)에서 조회·창·가계도 각 2초 미만",
              len(mem) >= n and t_q < 2 and t_w < 2 and t_g < 2,
              f"조회 {t_q:.2f}초 · 창 만들기 {t_w:.2f}초 · 가계도 전환 {t_g:.2f}초")
    else:         # 극단 규모 — 서술만
        print(f"[G6 참고] 구성원 {len(mem)}명(세대 {g - 1}개): 조회 {t_q:.2f}초 · 창 만들기 {t_w:.2f}초 · 가계도 전환 {t_g:.2f}초")


if __name__ == "__main__":
    sys.exit(main())