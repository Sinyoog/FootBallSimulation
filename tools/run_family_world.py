# -*- coding: utf-8 -*-
"""[2026-12-19] 가문 시스템 최종 통합 검증 러너 — 게임 코드는 바꾸지 않는다(측정용 감싸기만).

한 번 실행 = 한 팔: 새 임시 폴더에 game.db·game.history.db 복사 → 시드 FAMW_SEED로 새 세계(2000) → 더미 선수 생성 →
(FAMW_ARM=exp) 가족 행만 넣는다(AI 행은 직접 안 만듦, 전용 난수 — 전역 난수 무소비) → FAMW_SEASONS시즌 진행.
  넣는 가족: 1세대 8명(성인 아들, 재능 70·90·99·105 아버지 대역) 아래 2세대 아들 40명(2000년 13~17세 — 출생 1983~1987),
            지도자 대기자 20명(2000년 26~34세, 대표 국적 10개 나라).
측정(두 팔 공통): 매 시즌 세계 지표(선수 수·90+·95+·가상 유스 인원·유스 출신 성인팀 인원·감독 상태별·국대 기록 수),
  가상 유스 입단(sa_intake)·유스 감독 충원(youth_coach.offseason_pass) 전후 인원(1:1 확인), 오류·가족 훅 예외.
측정(exp): 후손 아들·지도자의 시즌별 상태, 입단 시점의 비교군(같은 나이·포지션·잠재력 ±3·유스팀 나라 리그 등급이 같은
  일반 유스 선수) 스냅숏과 시즌별 추적, 연결 무결성.
[2026-12-19 보강] 성인 하부 리그 진입(family.core.senior_entry) 전후 인원·바꾼 행(이번 은퇴 대체 신인인지)·나라·부수·나이,
  유스 입단 때의 국내권(country_weights 키)·유스팀 나라·대륙·잠재력도 기록한다.
환경변수: FAMW_ROOT(코드 폴더), FAMW_SEED(기본 12345), FAMW_ARM(ctl/exp), FAMW_SEASONS(기본 5)."""
import collections
import contextlib
import io
import json
import os
import random
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("FAMW_ROOT") or os.path.dirname(HERE)
DATA_ROOT = os.path.dirname(HERE)
SEED = int(os.environ.get("FAMW_SEED", "12345"))
ARM = os.environ.get("FAMW_ARM", "ctl")
SEASONS = int(os.environ.get("FAMW_SEASONS", "5"))

COACH_NATS = ["잉글랜드", "스페인", "독일", "이탈리아", "프랑스", "브라질", "아르헨티나", "대한민국", "일본", "네덜란드"]
SON_NATS = ["잉글랜드", "스페인", "독일", "이탈리아", "프랑스", "브라질", "대한민국", "일본"]
PARENT_CAPS = [70, 90, 99, 105]


def world_metrics(c):
    q = lambda sql, a=(): c.execute(sql, a).fetchone()[0]
    out = {
        "players": q("SELECT COUNT(*) FROM ai_players"),
        "n90": q("SELECT COUNT(*) FROM ai_players WHERE ovr>=90"),
        "n95": q("SELECT COUNT(*) FROM ai_players WHERE ovr>=95"),
        "vy_players": q("""SELECT COUNT(*) FROM ai_players p JOIN teams t ON t.id=p.team_id
                           WHERE t.classification_status='VIRTUAL_YOUTH'"""),
        "vy_born_senior": q("""SELECT COUNT(*) FROM ai_players p JOIN teams t ON t.id=p.team_id
                               WHERE p.creation_source='virtual_youth' AND t.classification_status!='VIRTUAL_YOUTH'"""),
        "retired_players": q("SELECT COUNT(*) FROM ai_players_retired"),
        "managers_total": q("SELECT COUNT(*) FROM managers"),
        "nt_career_rows": q("SELECT COUNT(*) FROM ai_nt_career"),
    }
    for st, n in c.execute("SELECT CASE WHEN retired=1 THEN 'retired' ELSE COALESCE(status,'') END, COUNT(*) "
                           "FROM managers GROUP BY 1"):
        out["mgr_" + (st or "none")] = n
    return out


def inject_family(c, year):
    """가족 행만 넣는다 — 전용 난수(random.Random)라 게임 전역 난수를 쓰지 않는다."""
    from family import core as F
    rng = random.Random(SEED * 7 + 1)
    root = c.execute("SELECT id FROM family_members WHERE is_player=1").fetchone()[0]

    def ins(**kw):
        cols = ",".join(kw)
        c.execute(f"INSERT INTO family_members({cols}) VALUES({','.join('?' * len(kw))})", list(kw.values()))
        return c.execute("SELECT MAX(id) FROM family_members").fetchone()[0]
    parents = []
    for i in range(8):
        cap = PARENT_CAPS[i % 4]
        nat = SON_NATS[i]
        pid = ins(lineage_parent_id=root, generation=1, is_player=0, sex="M", birth_year=1955 + i, birth_week=41,
                  nat1=nat, football_z=F.talent_cap_to_z(cap), coach_z=0.0, career_status="civilian",
                  job_label="일반인", target_children=0, marry_type="none", created_year=year, rep_nat=nat)
        parents.append((pid, cap, nat))
    sons = []
    for k in range(40):
        pid, cap, nat = parents[k % 8]
        by = 1983 + (k % 5)                      # 2000년 17·16·15·14·13세
        fz = F.child_football_z(F.talent_cap_to_z(cap), rng)
        sid = ins(lineage_parent_id=pid, generation=2, is_player=0, sex="M", birth_year=by, birth_week=41,
                  nat1=nat, football_z=fz, coach_z=rng.gauss(0, 1), career_status="child",
                  target_children=0, marry_type="none", created_year=year)
        sons.append({"id": sid, "birth_year": by, "parent_cap": cap, "nat": nat, "z": fz,
                     "pot": F.z_to_potential(fz)})
    coaches = []
    for k in range(20):
        nat = COACH_NATS[k % 10]
        by = 1966 + (k % 9)                      # 2000년 34~26세
        pid = parents[k % 8][0]
        cz = rng.gauss(0, 1)
        mid = ins(lineage_parent_id=pid, generation=2, is_player=0, sex="F" if k % 2 else "M", birth_year=by,
                  birth_week=41, nat1=nat, football_z=rng.gauss(0, 1), coach_z=cz, career_status="coach_wait",
                  rep_nat=nat, target_children=0, marry_type="none", created_year=year)
        coaches.append({"id": mid, "birth_year": by, "nat": nat, "coach_z": cz})
    c.connection.commit() if hasattr(c, "connection") else None
    return sons, coaches


def team_info(c):
    from constants import get_country_league_grade
    info = {}
    for tid, cls, tier, cn in c.execute("""SELECT t.id, t.classification_status, l.tier, cn.name FROM teams t
                                           LEFT JOIN leagues l ON l.id=t.league_id
                                           LEFT JOIN countries cn ON cn.id=t.country_id"""):
        try:
            g = get_country_league_grade(cn) if cn else ""
        except Exception:
            g = ""
        info[tid] = {"vy": cls == "VIRTUAL_YOUTH", "tier": tier, "country": cn, "grade": g}
    return info


def player_state(c, pid, tinfo):
    r = c.execute("SELECT team_id, age, ovr, potential_ovr, position FROM ai_players WHERE id=?", (pid,)).fetchone()
    if r:
        ti = tinfo.get(r[0], {})
        return {"where": "vy" if ti.get("vy") else ("senior" if r[0] else "free"), "team": r[0], "age": r[1],
                "ovr": r[2], "pot": r[3], "pos": r[4], "tier": ti.get("tier"), "grade": ti.get("grade")}
    z = c.execute("SELECT age, ovr FROM ai_players_retired WHERE id=?", (pid,)).fetchone()
    if z:
        return {"where": "retired", "age": z[0], "ovr": z[1]}
    return {"where": "missing"}


def main():
    tmp = tempfile.mkdtemp(prefix=f"famw_{ARM}_{SEED}_")
    for f in ("game.db", "game.history.db"):
        shutil.copy(os.path.join(DATA_ROOT, "DB", f), os.path.join(tmp, f))
    os.chdir(tmp)
    sys.path.insert(0, ROOT)
    import database as DB
    DB.DB_PATH = os.path.join(tmp, "game.db")
    DB.flush_to_disk_async = lambda *a, **k: None
    log = io.StringIO()
    out = {"arm": ARM, "seed": SEED, "seasons": [], "intake": [], "youth_coach": [], "senior": [], "youth_where": []}
    with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        DB.init_db()
        random.seed(SEED)
        DB.reset_game_data(start_year=2000)
        import game_engine as ge
        import intl_engine
        ge.create_player(name="Headless Dummy", position="CM", sub_role="")
    c = DB.get_conn().cursor()
    year0 = ge.get_state().get("current_year")
    sons, coaches = [], []
    if ARM == "exp":
        st_before = random.getstate()
        sons, coaches = inject_family(c, year0)
        DB.get_conn().commit()
        out["inject_global_random_untouched"] = random.getstate() == st_before
    out["start"] = world_metrics(c)

    # ── 측정용 감싸기(게임 동작은 그대로 — 전후 인원만 센다) ──
    from youth import virtual_youth as VY
    from youth import youth_coach as YC
    _orig_intake, _orig_yc = VY.sa_intake, YC.offseason_pass
    cmp_groups = {}

    def intake_wrap(cc, year):
        cur = cc if hasattr(cc, "execute") else cc
        n0 = cur.execute("SELECT COUNT(*) FROM ai_players").fetchone()[0]
        e0 = cur.execute("SELECT COUNT(*) FROM family_events WHERE kind='youth_entry'").fetchone()[0]
        made = _orig_intake(cc, year)
        n1 = cur.execute("SELECT COUNT(*) FROM ai_players").fetchone()[0]
        e1 = cur.execute("SELECT COUNT(*) FROM family_events WHERE kind='youth_entry'").fetchone()[0]
        out["intake"].append({"year": year, "made": made, "delta": n1 - n0, "family_entries": e1 - e0})
        if ARM == "exp" and e1 > e0:
            # 이번에 들어간 후손마다 비교군 스냅숏 — 같은 나이·포지션·잠재력 ±3·유스팀 나라 리그 등급, 일반 유스 선수
            tinfo = team_info(cur)
            fam_ids = {r[0] for r in cur.execute("SELECT ai_player_id FROM family_members WHERE ai_player_id IS NOT NULL")}
            new = cur.execute("""SELECT f.id, f.ai_player_id FROM family_members f JOIN family_events e ON e.member_id=f.id
                                 WHERE e.kind='youth_entry' ORDER BY e.id DESC LIMIT ?""", (e1 - e0,)).fetchall()
            for fid, pid in new:
                me = cur.execute("SELECT age, position, potential_ovr, team_id FROM ai_players WHERE id=?", (pid,)).fetchone()
                if not me:
                    continue
                g = tinfo.get(me[3], {}).get("grade")
                ycn = tinfo.get(me[3], {}).get("country")
                cont = lambda n: (cur.execute("SELECT continent FROM countries WHERE name=?", (n,)).fetchone() or [None])[0]
                home = last_cw.get(fid, [])
                out["youth_where"].append({"member": fid, "year": year, "age": me[0],
                                           "pot": cur.execute("SELECT potential FROM family_members WHERE id=?",
                                                              (fid,)).fetchone()[0], "country": ycn,
                                           "continent": cont(ycn), "home": home,
                                           "home_continents": sorted({x for x in map(cont, home) if x}),
                                           "abroad": ycn not in home})
                ids = [r[0] for r in cur.execute(
                    """SELECT p.id, p.team_id FROM ai_players p JOIN teams t ON t.id=p.team_id
                       WHERE t.classification_status='VIRTUAL_YOUTH' AND p.age=? AND p.position=?
                       AND ABS(COALESCE(p.potential_ovr,0) - ?) <= 3 ORDER BY p.id""", (me[0], me[1], me[2] or 0))
                    if r[0] not in fam_ids and tinfo.get(r[1], {}).get("grade") == g]
                cmp_groups[str(fid)] = {"pid": pid, "entry_year": year, "age": me[0], "pos": me[1], "pot": me[2],
                                        "grade": g, "cmp_ids": ids}
        return made

    def yc_wrap(cc, year, verbose=False):
        m0 = cc.execute("SELECT COUNT(*) FROM managers").fetchone()[0]
        st = _orig_yc(cc, year, verbose)
        m1 = cc.execute("SELECT COUNT(*) FROM managers").fetchone()[0]
        out["youth_coach"].append({"year": year, "added": m1 - m0,
                                   "new_explayer": st.get("new_explayer", 0), "new_nonplayer": st.get("new_nonplayer", 0),
                                   "seeded": st.get("seeded", 0), "new_family": st.get("new_family", 0),
                                   "refill_free": st.get("refill_free", 0)})
        return st
    VY.sa_intake, YC.offseason_pass = intake_wrap, yc_wrap

    # [보강] 성인 하부 리그 진입 — ai_lifecycle이 부를 때마다 family.core에서 찾으므로 모듈 함수를 감싼다
    from family import core as FC
    _orig_se, _orig_cw = FC.senior_entry, FC.country_weights
    last_cw = {}

    def cw_wrap(conn, m):
        w = _orig_cw(conn, m)
        last_cw[m["id"]] = sorted(w)
        return w

    def se_wrap(cc, year):
        cur = cc if hasattr(cc, "execute") else cc
        n0 = cur.execute("SELECT COUNT(*) FROM ai_players").fetchone()[0]
        e0 = cur.execute("SELECT COALESCE(MAX(id),0) FROM family_events").fetchone()[0]
        done = _orig_se(cc, year)
        n1 = cur.execute("SELECT COUNT(*) FROM ai_players").fetchone()[0]
        rows = []
        for mid, det in cur.execute("SELECT member_id, detail FROM family_events WHERE kind='senior_entry' AND id>?",
                                    (e0,)).fetchall():
            d = dict(x.split("=", 1) for x in det.split("|") if "=" in x)
            pid = int(d.get("pid", 0))
            src = cur.execute("SELECT creation_source, created_year, age FROM ai_players WHERE id=?", (pid,)).fetchone()
            by = cur.execute("SELECT birth_year FROM family_members WHERE id=?", (mid,)).fetchone()[0]
            rows.append({"member": mid, "pid": pid, "country": d.get("country"), "tier": int(d.get("tier") or 0),
                         "age": year + 1 - by, "row_age": src[2] if src else None,
                         "was_retire_repl": bool(src) and src[0] == "retire_repl" and src[1] == year})
        out["senior"].append({"year": year, "done": done, "delta": n1 - n0, "rows": rows})
        return done
    FC.senior_entry, FC.country_weights = se_wrap, cw_wrap

    track = {"sons": {str(s["id"]): {**s, "seasons": []} for s in sons},
             "coaches": {str(k["id"]): {**k, "seasons": []} for k in coaches}}
    cmp_track = collections.defaultdict(list)          # 비교군 선수 id → 시즌별 상태
    schedule = [(d, "휴식", {}) for d in range(1, 365)]
    for i in range(SEASONS):
        t0 = time.perf_counter()
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            remaining = list(schedule)
            for _g in range(30):
                ge.advance_days(remaining)
                pending = intl_engine.get_pending_choice()
                if not pending:
                    break
                for opt in pending.get("options", []):
                    intl_engine.decline_national_team(opt["tournament_id"])
                cur_day = ge.get_state().get("current_day")
                remaining = [it for it in schedule if it[0] >= cur_day]
                if not remaining:
                    break
        c = DB.get_conn().cursor()
        m = world_metrics(c)
        m["year"] = ge.get_state().get("current_year")
        m["season_sec"] = round(time.perf_counter() - t0, 1)
        out["seasons"].append(m)
        if ARM == "exp":
            tinfo = team_info(c)
            for sid, s in track["sons"].items():
                f = c.execute("SELECT career_status, ai_player_id, manager_id, rep_nat, u15_team_id FROM family_members "
                              "WHERE id=?", (int(sid),)).fetchone()
                row = {"year": m["year"], "status": f[0], "ai": f[1], "mgr": f[2], "rep_nat": f[3]}
                if f[1]:
                    row.update(player_state(c, f[1], tinfo))
                s["seasons"].append(row)
            for kid, k in track["coaches"].items():
                f = c.execute("SELECT career_status, manager_id FROM family_members WHERE id=?", (int(kid),)).fetchone()
                row = {"year": m["year"], "status": f[0], "mgr": f[1]}
                if f[1]:
                    mm = c.execute("SELECT status, retired, birth_year, manager_ability, assistant_ability FROM managers "
                                   "WHERE id=?", (f[1],)).fetchone()
                    if mm:
                        row.update(mstatus=mm[0], mretired=mm[1], mbirth=mm[2], mab=mm[3], aab=mm[4])
                    lk = c.execute("SELECT team_id, title, start_year FROM youth_coach_links WHERE manager_id=? "
                                   "AND end_year IS NULL", (f[1],)).fetchone()
                    if lk:
                        row.update(yteam=lk[0], ytitle=lk[1], ystart=lk[2])
                k["seasons"].append(row)
            for g in cmp_groups.values():
                for pid in g["cmp_ids"]:
                    cmp_track[pid].append({"year": m["year"], **player_state(c, pid, tinfo)})
        DB.get_conn().commit()

    c = DB.get_conn().cursor()
    if ARM == "exp":
        # 연결 무결성 — 가족 행이 가리키는 선수·감독이 실제 표에 있는가, 이름이 기록실과 같은가
        from family import core as F
        bad = []
        for r in c.execute("SELECT * FROM family_members").fetchall():
            m = dict(r) if hasattr(r, "keys") else None
            if m is None:
                continue
            if m.get("ai_player_id"):
                ok = c.execute("SELECT 1 FROM ai_players WHERE id=? UNION SELECT 1 FROM ai_players_retired WHERE id=?",
                               (m["ai_player_id"], m["ai_player_id"])).fetchone()
                if not ok:
                    bad.append(("선수 없음", m["id"]))
                if F.display_name(m, DB.get_conn()) != (
                        (c.execute("SELECT custom_name FROM ai_player_custom_names WHERE player_id=?",
                                   (m["ai_player_id"],)).fetchone() or [None])[0]
                        or __import__("constants").ai_player_code(m["ai_player_id"])):
                    bad.append(("이름 불일치", m["id"]))
            if m.get("manager_id"):
                if not c.execute("SELECT 1 FROM managers WHERE id=?", (m["manager_id"],)).fetchone():
                    bad.append(("감독 없음", m["id"]))
        out["link_bad"] = bad
        out["family_count"] = c.execute("SELECT COUNT(*) FROM family_members").fetchone()[0]
        out["track"] = track
        out["cmp_groups"] = cmp_groups
        out["cmp_track"] = {str(k): v for k, v in cmp_track.items()}
    txt = log.getvalue()
    out["traceback_count"] = txt.count("Traceback")
    out["family_error_lines"] = [l for l in txt.splitlines() if "[가문]" in l or "[FAMILY]" in l][:20]
    out["error_lines"] = [l for l in txt.splitlines() if "Traceback" in l or "Error" in l][:20]
    with open(os.path.join(tmp, "run_log.txt"), "w", encoding="utf-8") as fh:
        fh.write(txt)
    out["log_path"] = os.path.join(tmp, "run_log.txt")
    res = os.path.join(tmp, "result.json")
    with open(res, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False)
    print("@@RESULT@@" + res)


if __name__ == "__main__":
    main()