# -*- coding: utf-8 -*-
"""가문 시스템 1·2단계 단위 테스트 — 게임 DB·세계를 쓰지 않는다(메모리 DB에 가족 표만).
실행: 프로젝트 폴더에서  python3 -m family.test_family
"""
import math
import random
import sqlite3
import statistics as st
import sys
import time

from family import core as F

FAILS = []
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    if not ok:
        FAILS.append(name)


def new_db(key=12345):
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    F.create_tables(c)
    c.execute("CREATE TABLE countries(id INTEGER PRIMARY KEY, name TEXT, continent TEXT)")
    c.executemany("INSERT INTO countries(name, continent) VALUES(?,?)",
                  [("대한민국", "아시아"), ("일본", "아시아"), ("중국", "아시아"), ("독일", "유럽"),
                   ("프랑스", "유럽"), ("브라질", "남미")])
    c.execute("INSERT INTO family_meta(k, v) VALUES('key', ?)", (key,))
    return c


def add_member(c, sex, by, nat1, nat2=None, target=2, mtype="family", mage=27, fz=0.0, surname="김",
               gen=1, parent=None):
    c.execute("""INSERT INTO family_members(lineage_parent_id, generation, is_player, sex, birth_year, birth_week,
                 given_name, surname, nat1, nat2, football_z, coach_z, career_status, target_children, marry_type,
                 plan_marry_age, created_year) VALUES(?,?,0,?,?,41,'테스트',?,?,?,?,0,'child',?,?,?,?)""",
              (parent, gen, sex, by, surname, nat1, nat2, fz, target, mtype, mage, by))
    return c.execute("SELECT MAX(id) FROM family_members").fetchone()[0]


def run_years(c, y0, y1):
    for y in range(y0, y1 + 1):
        F.on_week(y, 1, c)
        F.on_week(y, 41, c)


# ── T1 선수 재능 수식 ───────────────────────────────────────────────────────────────────────────────────
def t1():
    rng = random.Random(1)
    A, B, C = [], [], []
    for _ in range(100000):
        a, b = rng.gauss(0, 1), rng.gauss(0, 1)
        A.append(a); B.append(b); C.append(F.child_football_z(a, rng))

    def corr(x, y):
        mx, my = st.fmean(x), st.fmean(y)
        return sum((p - mx) * (q - my) for p, q in zip(x, y)) / len(x) / (st.pstdev(x) * st.pstdev(y))
    ca, cb, vc = corr(A, C), corr(B, C), st.pvariance(C)
    check("T1 가문 쪽 부모 한 명과 상관 0.4·배우자와 무관·분산 1",
          abs(ca - 0.4) < 0.01 and abs(cb) < 0.01 and abs(vc - 1) < 0.02,
          f"가문 쪽 부모 {ca:.3f} 배우자 {cb:.3f} 분산 {vc:.3f}")


# ── T2 상속 표 재현 ─────────────────────────────────────────────────────────────────────────────────────
def t2():
    exp = {70: (56, 1.4, 0.45), 90: (66, 5.3, 2.0), 99: (75, 14.8, 6.8)}
    rng = random.Random(2)
    lines, ok = [], True
    for cap, (med, p90, p95) in exp.items():
        zf = F.talent_cap_to_z(cap)
        pots = [F.z_to_potential(F.child_football_z(zf, rng)) for _ in range(60000)]
        m = st.median(pots)
        r90 = sum(1 for x in pots if x >= 90) / len(pots) * 100
        r95 = sum(1 for x in pots if x >= 95) / len(pots) * 100
        ok &= abs(m - med) <= 1 and abs(r90 - p90) <= max(0.6, p90 * 0.1) and abs(r95 - p95) <= max(0.3, p95 * 0.15)
        lines.append(f"{cap}: 중앙 {m:.0f} 90+ {r90:.1f}% 95+ {r95:.2f}%")
    check("T2 아버지 재능별 자녀 잠재력 표", ok, " / ".join(lines))
    # [2026-12-19 C·D안] 105(신)는 99보다 높고, 재능이 오를수록 z는 늘 커진다(1~105). 자녀 잠재력 상한 99는 그대로
    check("T2b 단조(1~105)·99 < 105·자녀 상한 99", F.talent_cap_to_z(105) > F.talent_cap_to_z(99)
          and F.z_to_potential(9) == 99 and F.z_to_potential(-9) >= 1
          and all(F.talent_cap_to_z(v) <= F.talent_cap_to_z(v + 1) for v in range(1, 105)))


# ── T3 지휘 재능 ────────────────────────────────────────────────────────────────────────────────────────
def t3():
    rng = random.Random(3)
    zs = [F.child_coach_z(rng.gauss(0, 1), rng) for _ in range(100000)]
    zf = F.talent_cap_to_z(99)
    top = [F.child_coach_z(zf, rng) for _ in range(200000)]
    thr = F._ND.inv_cdf(0.99)
    p = sum(1 for z in top if z > thr) / len(top) * 100
    check("T3 지휘 재능 평범 부모 = 표준정규, 최상위 아버지 상위1% ≈ 1.9%",
          abs(st.fmean(zs)) < 0.01 and abs(st.pvariance(zs) - 1) < 0.02 and 1.6 <= p <= 2.3,
          f"평균 {st.fmean(zs):.3f} 분산 {st.pvariance(zs):.3f} 상위1% {p:.2f}%")


# ── T4 인생 계획 분포 ───────────────────────────────────────────────────────────────────────────────────
def t4():
    rng = random.Random(4)
    tg, mt, ages = [0] * 5, {"none": 0, "childless": 0, "family": 0}, []
    N = 200000
    for _ in range(N):
        t, m, a = F.draw_life_plan(rng)
        tg[t] += 1; mt[m] += 1
        if a is not None:
            ages.append(a)
    tp = [x / N for x in tg]
    bands = [sum(1 for a in ages if lo <= a <= hi) / len(ages) for lo, hi, _ in F.MARRY_AGE_BANDS]
    ok = all(abs(tp[i] - F.TARGET_DIST[i]) < 0.005 for i in range(5)) \
        and abs(mt["none"] / N - 0.09) < 0.005 and abs(mt["childless"] / N - 0.06) < 0.005 \
        and all(abs(bands[i] - F.MARRY_AGE_BANDS[i][2]) < 0.005 for i in range(5))
    check("T4 목표 자녀·미혼 9%·무자녀 6%·결혼 나이 분포", ok,
          f"목표 {[round(x, 3) for x in tp]} 미혼 {mt['none']/N:.3f} 무자녀 {mt['childless']/N:.3f}")


# ── T5 시간표·규칙 (실제 표에서 여러 가정 진행) ─────────────────────────────────────────────────────────
def t5():
    c = new_db(55)
    ids = [add_member(c, "M" if i % 2 == 0 else "F", 1990 + i % 7, "대한민국", target=1 + i % 4,
                      mage=22 + i % 18) for i in range(600)]
    run_years(c, 2005, 2060)
    bad = []
    for m in F._rows(c, "SELECT * FROM family_members WHERE id IN (%s)" % ",".join(map(str, ids))):
        preg = F._rows(c, "SELECT * FROM family_pregnancies WHERE member_id=? ORDER BY conceived_year", (m["id"],))
        kids = F._rows(c, "SELECT * FROM family_members WHERE lineage_parent_id=?", (m["id"],))
        if m["married_year"] is not None and m["married_year"] != m["birth_year"] + m["plan_marry_age"]:
            bad.append(("결혼 나이", m["id"]))
        prev = None
        for p in preg:
            if p["conceived_year"] <= m["married_year"]:
                bad.append(("결혼한 해 임신", m["id"]))
            if prev is not None and p["conceived_year"] <= prev + 1:
                bad.append(("출산 다음 해 판정", m["id"]))
            pby = F.pregnant_birth_year(m)
            if p["conceived_year"] - pby > F.PREG_LAST_AGE:
                bad.append(("49세 초과 임신", m["id"]))
            prev = p["conceived_year"]
        if len(kids) > m["target_children"]:
            bad.append(("목표 초과", m["id"]))
        for k in kids:
            if k["birth_week"] != F.BIRTH_WEEK:
                bad.append(("41주차 아님", k["id"]))
            pr = next(p for p in preg if p["id"] == k["born_preg_id"])
            if k["birth_year"] != pr["conceived_year"]:
                bad.append(("출생 연도 ≠ 판정 연도", k["id"]))
            # [5단계] 이름은 자동으로 짓지 않는다 — 자녀·배우자 이름 칸은 비어 있어야 한다(표시는 코드)
            if k["given_name"] is not None or m["spouse_given"] is not None or k["generation"] != 2:
                bad.append(("이름 자동 생성·세대", k["id"]))
    tw = F._rows(c, "SELECT * FROM family_pregnancies WHERE count=2")
    check("T5 결혼 나이·임신 시점·출산 41주·다음 해 건너뜀·49세·목표·이름 비움", not bad,
          f"위반 {len(bad)}건 {bad[:3]} / 쌍둥이 임신 {len(tw)}건")


# ── T6 중복 방지 ────────────────────────────────────────────────────────────────────────────────────────
def t6():
    c = new_db(66)
    for i in range(200):
        add_member(c, "M", 1995, "대한민국", target=4, mage=24)
    for y in range(2015, 2045):
        for _ in range(3):   # 같은 주를 세 번 처리해도
            F.on_week(y, 1, c)
            F.on_week(y, 41, c)
    a = c.execute("SELECT COUNT(*) FROM family_members").fetchone()[0]
    born = c.execute("SELECT COALESCE(SUM(count),0) FROM family_pregnancies WHERE delivered=1").fetchone()[0]
    ev = c.execute("SELECT COUNT(*) FROM family_events WHERE kind='birth'").fetchone()[0]
    # 출산을 강제로 다시 시도해도 같은 아이가 안 생김
    for p in F._rows(c, "SELECT * FROM family_pregnancies"):
        F.deliver(c, p, p["due_year"], p["due_week"], 66)
    b = c.execute("SELECT COUNT(*) FROM family_members").fetchone()[0]
    check("T6 같은 주 반복·출산 재실행에도 중복 없음", a == b and a - 200 == born == ev, f"구성원 {a}→{b} 출생 {born} 사건 {ev}")


# ── T7 아들·딸 차이 ─────────────────────────────────────────────────────────────────────────────────────
def t7():
    c = new_db(77)
    s = add_member(c, "M", 1990, "대한민국", target=4, mage=25, surname="박")
    d = add_member(c, "F", 1990, "대한민국", target=4, mage=25, surname="박")
    run_years(c, 2010, 2050)
    ms, md = (F._row(c, "SELECT * FROM family_members WHERE id=?", (i,)) for i in (s, d))
    ok = (abs(ms["spouse_birth_year"] - ms["birth_year"]) <= 20
          and abs(md["spouse_birth_year"] - md["birth_year"]) <= 20
          and ms["married_year"] - ms["spouse_birth_year"] >= F.SPOUSE_MIN_AGE
          and md["married_year"] - md["spouse_birth_year"] >= F.SPOUSE_MIN_AGE
          and F.pregnant_birth_year(ms) == ms["spouse_birth_year"]
          and F.pregnant_birth_year(md) == md["birth_year"])
    ks = F._rows(c, "SELECT * FROM family_members WHERE lineage_parent_id=?", (s,))
    kd = F._rows(c, "SELECT * FROM family_members WHERE lineage_parent_id=?", (d,))
    ok &= all(k["given_name"] is None for k in ks + kd) and md["spouse_given"] is None
    # 같은 함수 경로: 둘 다 year_tick_member → judge_pregnancy (코드 경로 하나)
    check("T7 아들(배우자 나이) / 딸(본인 나이) · 이름 자동 생성 없음", ok,
          f"아들 자녀 {len(ks)} 딸 자녀 {len(kd)}")


# ── T8 국적 ─────────────────────────────────────────────────────────────────────────────────────────────
def t8():
    c = new_db(88)
    ids = [add_member(c, "M", 1990, "대한민국", "독일", target=3, mage=25) for _ in range(3000)]
    run_years(c, 2010, 2045)
    sp = [r[0] for r in c.execute("SELECT spouse_nat FROM family_members WHERE id IN (%s) AND married_year IS NOT NULL"
                                  % ",".join(map(str, ids)))]
    same = sum(1 for x in sp if x == "대한민국") / len(sp)
    other = [x for x in sp if x != "대한민국"]
    ok_sp = abs(same - 0.95) < 0.015 and all(x in ("일본", "중국") for x in other)
    bad = 0
    for k in F._rows(c, "SELECT k.nat1, k.nat2, m.nat1 AS p1, m.nat2 AS p2, m.spouse_nat FROM family_members k "
                        "JOIN family_members m ON m.id=k.lineage_parent_id"):
        allowed = {k["p1"], k["p2"], k["spouse_nat"]} - {None}
        held = [x for x in (k["nat1"], k["nat2"]) if x]
        if not held or any(x not in allowed for x in held) or len(held) > 2 or k["nat1"] == k["nat2"]:
            bad += 1
    check("T8 배우자 국적(국내 거주 → 같은 95%·같은 대륙 5%)·자녀는 부모 국적만, 최대 2개",
          ok_sp and bad == 0, f"배우자 같은 국적 {same:.3f}, 다른 나라 {sorted(set(other))}, 자녀 위반 {bad}")


# ── T9 5세대 — 실제 코드로 모형 기준선 재현 ─────────────────────────────────────────────────────────────
def t9(n_fam=400):
    t0 = time.time()
    gens = [[] for _ in range(5)]
    real = []
    for f in range(n_fam):
        c = new_db(1000 + f)
        add_member(c, "M", 2030, "대한민국", target=0, mtype="none")   # 자리표시 — 아래에서 계획을 다시 뽑는다
        add_member(c, "F", 2032, "대한민국", target=0, mtype="none")
        rng = F.make_rng(1000 + f, "seedplan")
        for mid in (1, 2):
            t, mt, a = F.draw_life_plan(rng)
            c.execute("UPDATE family_members SET target_children=?, marry_type=?, plan_marry_age=? WHERE id=?",
                      (t, mt, a, mid))
        run_years(c, 2030, 2230)
        for g in range(5):
            gens[g].append(c.execute("SELECT COUNT(*) FROM family_members WHERE generation=?", (g + 1,)).fetchone()[0])
        for r in c.execute("SELECT m.id, (SELECT COUNT(*) FROM family_members k WHERE k.lineage_parent_id=m.id) "
                           "FROM family_members m WHERE m.generation BETWEEN 1 AND 4"):
            real.append(r[1])
    mean_real = st.fmean(real)
    g5 = st.fmean(gens[4])
    ext5 = sum(1 for x in gens[4] if x == 0) / n_fam
    # [2026-12-19] 목표 자녀 15/25/30/20/10 — 독립 모형(규칙 숫자만, 2만 가문) 기준선 1.715명·손자 3.45·5세대 17.3
    ok = abs(mean_real - 1.715) < 0.06 and abs(g5 - 17.3) < 2.6 and abs(st.fmean(gens[1]) - 3.45) < 0.25
    check("T9 5세대(실제 코드) ≈ 기준선 1.715명·손자 3.45·5세대 17.3", ok,
          f"실제 평균 자녀 {mean_real:.3f} / 세대 평균 {[round(st.fmean(x), 2) for x in gens]} / "
          f"5세대 단절 {ext5:.3f} / {n_fam}가문 {time.time()-t0:.0f}초")


# ── T10 플레이어 뿌리 ───────────────────────────────────────────────────────────────────────────────────
def t10():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    F.create_tables(c)
    c.execute("""CREATE TABLE my_player(id INTEGER PRIMARY KEY, name TEXT, nationality TEXT, nationality2 TEXT,
                 nationality3 TEXT, nationality4 TEXT, birth_year INTEGER, talent_cap INTEGER, current_year INTEGER,
                 current_team_id INTEGER, residency_country TEXT)""")
    c.execute("INSERT INTO my_player VALUES(1,'손흥민','대한민국','','','',1985,103,2000,0,'')")
    a = F.ensure_player_root(c, 2000)
    b = F.ensure_player_root(c, 2001)
    r = F._row(c, "SELECT * FROM family_members WHERE is_player=1")
    n = c.execute("SELECT COUNT(*) FROM family_members").fetchone()[0]
    ok = a == b and n == 1 and r["initial_talent_cap"] == 103 and r["surname"] == "손" and r["given_name"] == "흥민" \
        and abs(r["football_z"] - F.talent_cap_to_z(103)) < 1e-9 and F.family_key(c) is not None
    check("T10 플레이어 뿌리 1번만·처음 talent_cap 고정·성/이름 분리", ok,
          f"뿌리 {n}개, 처음 한계 {r['initial_talent_cap']}, 성 '{r['surname']}' 이름 '{r['given_name']}'")


# ── T11 연결 확인(정적) ─────────────────────────────────────────────────────────────────────────────────
def t11():
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    db = open(os.path.join(root, "database.py"), encoding="utf-8").read()
    ge = open(os.path.join(root, "game_engine.py"), encoding="utf-8").read()
    ok = all(f'"{t}"' in db for t in ("family_members", "family_pregnancies", "family_events", "family_meta")) \
        and "_family_create_tables(c)" in db and "_family.on_week(new_year, new_week)" in ge \
        and "_family.ensure_player_root(conn, _start_year)" in ge
    check("T11 초기화 목록·표 생성·주간 훅·새 게임 훅 연결", ok)


# ══ 2단계: 플레이어 결혼·출산 시도·페널티 ══════════════════════════════════════════════════════════════
def player_db(key_name="테스트 선수", cap=90, age=20, by=1980):
    from constants import ALL_STATS
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    F.create_tables(c)
    c.execute("CREATE TABLE countries(id INTEGER PRIMARY KEY, name TEXT, continent TEXT)")
    c.executemany("INSERT INTO countries(name, continent) VALUES(?,?)",
                  [("대한민국", "아시아"), ("일본", "아시아"), ("독일", "유럽")])
    cols = ", ".join(f"{s} REAL, {s}_max REAL" for s in ALL_STATS)
    c.execute(f"""CREATE TABLE my_player(id INTEGER PRIMARY KEY, name TEXT, nationality TEXT, nationality2 TEXT,
                  nationality3 TEXT, nationality4 TEXT, birth_year INTEGER, age INTEGER, talent_cap INTEGER,
                  talent_tier TEXT, position TEXT, ovr INTEGER, peak_ovr INTEGER, current_year INTEGER,
                  current_week INTEGER, current_team_id INTEGER, residency_country TEXT, {cols})""")
    vals = {s: 60.37 for s in ALL_STATS}
    vals.update({s + "_max": 80.5 for s in ALL_STATS})
    c.execute("INSERT INTO my_player(id, name, nationality, birth_year, age, talent_cap, talent_tier, position, ovr,"
              " peak_ovr, current_year, current_week, current_team_id, residency_country, "
              + ", ".join(vals) + ") VALUES(1,?,?,?,?,?,?,?,?,?,?,?,0,''," + ",".join("?" * len(vals)) + ")",
              (key_name, "대한민국", by, age, cap, "elite", "CM", 60, 60, by + age, 1, *vals.values()))
    c.execute("CREATE TABLE season_state(id INTEGER PRIMARY KEY, current_year INTEGER, current_week INTEGER)")
    c.execute("INSERT INTO season_state VALUES(1, ?, 1)", (by + age,))
    F.ensure_player_root(c, by + age)
    return c


def set_now(c, y, w, age=None):
    c.execute("UPDATE season_state SET current_year=?, current_week=? WHERE id=1", (y, w))
    c.execute("UPDATE my_player SET current_year=?, current_week=? WHERE id=1", (y, w))
    if age is not None:
        c.execute("UPDATE my_player SET age=? WHERE id=1", (age,))


def t12():
    c = player_db(age=19)
    r1 = F.player_marry(c)
    c.execute("UPDATE my_player SET age=20 WHERE id=1")
    r2 = F.player_marry(c, spouse_nat="일본", spouse_birth_year=1982)
    r3 = F.player_marry(c)
    m = F._row(c, "SELECT * FROM family_members WHERE is_player=1")
    ok = (r1["reason"] == "too_young" and r2["ok"] and r3["reason"] == "already_married"
          and m["spouse_nat"] == "일본" and m["spouse_birth_year"] == 1982 and m["married_year"] == 1999
          and m["spouse_surname"] is None and m["spouse_given"] is None
          and m["spouse_z"] is None and c.execute("SELECT COUNT(*) FROM family_events WHERE kind='marriage'")
          .fetchone()[0] == 1)
    c2 = player_db(age=22)
    set_now(c2, 2003, 2)
    w2 = F.player_marry(c2)["reason"]
    set_now(c2, 2003, 1)
    w1 = F.player_marry(c2)["ok"]
    ok &= (w2 == "not_week1" and w1)
    check("T12 플레이어 결혼(20세 이상·한 번·1주차만·직접 지정 항목 저장·배우자 재능 없음)", ok,
          f"{r1['reason']} / {r2.get('ok')} / {r3['reason']} / 2주차 {w2} / 1주차 {w1}")


def t13():
    c = player_db()
    F.player_marry(c, spouse_birth_year=1982)
    reasons = [F.player_birth_status(c)["reason"]]          # 결혼한 해
    set_now(c, 2001, 2)
    reasons.append(F.player_birth_status(c)["reason"])      # 2주차
    # 불러오기 재현: 시도 전 상태를 복사해 두고 시도 → 복원 후 다시 시도 → 같은 결과
    same = True
    for y in range(2001, 2012):
        set_now(c, y, 1)
        st0 = F.player_birth_status(c)
        if not st0["ok"]:
            continue
        c.commit()
        snap = sqlite3.connect(":memory:"); snap.row_factory = sqlite3.Row
        c.backup(snap)
        a = F.player_try_birth(c)
        again = F.player_try_birth(c)
        b = F.player_try_birth(snap)
        same &= (a.get("result") == b.get("result")) and again["reason"] in ("already_tried", "pregnant")
        if a.get("result") == "pregnant":
            set_now(c, y, 40); F.on_week(y, 40, c)
            before = c.execute("SELECT COUNT(*) FROM family_members WHERE is_player=0").fetchone()[0]
            set_now(c, y, 41); F.on_week(y, 41, c)
            after = c.execute("SELECT COUNT(*) FROM family_members WHERE is_player=0").fetchone()[0]
            set_now(c, y + 1, 1)
            r_next = F.player_birth_status(c)["reason"]
            set_now(c, y + 2, 1)
            r_next2 = F.player_birth_status(c)["reason"]
            kid = F._row(c, "SELECT * FROM family_members WHERE is_player=0 ORDER BY id LIMIT 1")
            ok = (reasons == ["ok", "not_week1"] and same and before == 0 and after >= 1
                  and kid["birth_year"] == y and kid["birth_week"] == 41 and r_next in ("ok", "full")
                  and r_next2 in ("ok", "full"))
            check("T13 1주차만·결혼한 주에 바로 가능·1년 1번·불러오기 후 같은 결과·41주 출산·플레이어는 다음 해 바로 가능", ok,
                  f"{reasons} / 임신 {y}년 → 출생 {kid['birth_year']}년 {kid['birth_week']}주 / 다음 해 {r_next} / 그다음 해 {r_next2}")
            return
    check("T13 출산 시도 흐름", False, "10년 안에 임신 없음")


def _force_preg(c, count, year):
    rid = c.execute("SELECT id FROM family_members WHERE is_player=1").fetchone()[0]
    c.execute("INSERT INTO family_pregnancies(member_id, conceived_year, count, due_year, due_week, delivered)"
              " VALUES(?,?,?,?,41,0)", (rid, year, count, year))


def t15():
    from constants import ALL_STATS
    import game_engine as ge
    c = player_db(cap=90)
    F.player_marry(c, spouse_birth_year=1982)
    root0 = F._row(c, "SELECT * FROM family_members WHERE is_player=1")
    p0 = F._row(c, "SELECT * FROM my_player WHERE id=1")
    _force_preg(c, 1, 2001); F.on_week(2001, 41, c)
    p1 = F._row(c, "SELECT * FROM my_player WHERE id=1")
    _force_preg(c, 2, 2003); F.on_week(2003, 41, c)          # 쌍둥이
    p2 = F._row(c, "SELECT * FROM my_player WHERE id=1")
    root2 = F._row(c, "SELECT * FROM family_members WHERE is_player=1")
    ok1 = p1["talent_cap"] == 89 and all(abs(p1[s] - (p0[s] - 1)) < 1e-9 and abs(p1[s + "_max"] - (p0[s + "_max"] - 1)) < 1e-9
                                          for s in ALL_STATS)
    ok2 = p2["talent_cap"] == 87 and all(abs(p2[s] - (p0[s] - 3)) < 1e-9 for s in ALL_STATS)
    exp_ovr = ge._injury_recalc_ovr(dict(p2), {s: p2[s] for s in ALL_STATS})
    ok3 = p2["ovr"] == exp_ovr and root2["initial_talent_cap"] == 90 and root2["football_z"] == root0["football_z"] \
        and root2["birth_penalty_total"] == 3
    check("T15 페널티 아이 1명 −1·쌍둥이 −2 (한계 정수, 스탯·천장 소수 유지, OVR 재계산, 처음 한계·재능 그대로)",
          ok1 and ok2 and ok3,
          f"한계 90→{p1['talent_cap']}→{p2['talent_cap']}, 슈팅 {p0['shooting']}→{p1['shooting']}→{p2['shooting']}, "
          f"슈팅 천장 {p0['shooting_max']}→{p2['shooting_max']}, OVR {p0['ovr']}→{p2['ovr']}(재계산 {exp_ovr}), 누적 {root2['birth_penalty_total']}")


def t16():
    c = player_db(cap=90)
    F.player_marry(c, spouse_birth_year=1982)
    _force_preg(c, 2, 2001)
    for _ in range(3):
        F.on_week(2001, 41, c); F.on_week(2001, 52, c); F.on_week(2002, 1, c)
    for p in F._rows(c, "SELECT * FROM family_pregnancies"):
        F.deliver(c, p, 2001, 41, F.family_key(c))
    cap = c.execute("SELECT talent_cap FROM my_player").fetchone()[0]
    kids = c.execute("SELECT COUNT(*) FROM family_members WHERE is_player=0").fetchone()[0]
    pen = c.execute("SELECT COUNT(*) FROM family_events WHERE kind='birth_penalty'").fetchone()[0]
    check("T16 주차 재처리·출산 재실행에도 아이·페널티 한 번", cap == 88 and kids == 2 and pen == 1,
          f"한계 {cap}, 아이 {kids}, 페널티 사건 {pen}")


def t17():
    c = player_db(cap=90)
    F.player_marry(c, spouse_birth_year=1982)
    m = F._row(c, "SELECT * FROM family_members WHERE is_player=1")
    old = (F.TWIN_P, F.PREG_PROB)
    F.TWIN_P, F.PREG_PROB = 1.0, ((99, 1.0),)
    try:
        n1 = F.judge_pregnancy(c, m, 2001, 1)                 # 자리 4 → 쌍둥이 2
        F.deliver(c, F._row(c, "SELECT * FROM family_pregnancies ORDER BY id DESC LIMIT 1"), 2001, 41, 1)
        _force_preg(c, 1, 2003); F.on_week(2003, 41, c)      # 3명
        m = F._row(c, "SELECT * FROM family_members WHERE is_player=1")
        n2 = F.judge_pregnancy(c, m, 2005, 1)                 # 자리 1 → 쌍둥이라도 1
        F.deliver(c, F._row(c, "SELECT * FROM family_pregnancies ORDER BY id DESC LIMIT 1"), 2005, 41, 1)
    finally:
        F.TWIN_P, F.PREG_PROB = old
    set_now(c, 2007, 1)
    full = F.player_birth_status(c)["reason"]
    kids = c.execute("SELECT COUNT(*) FROM family_members WHERE is_player=0").fetchone()[0]
    cap = c.execute("SELECT talent_cap FROM my_player").fetchone()[0]
    check("T17 최대 4명(남은 자리 1이면 쌍둥이 안 됨)·누적 −4", n1 == 2 and n2 == 1 and full == "full" and kids == 4 and cap == 86,
          f"첫 임신 {n1}명, 마지막 {n2}명, 상태 {full}, 아이 {kids}, 한계 {cap}")


def t18():
    c = player_db()
    F.player_marry(c, spouse_birth_year=1982)
    set_now(c, 2001, 1)
    a = F.player_birth_status(c)["reason"]
    F.player_set_stop_births(True, c)
    b = F.player_birth_status(c)["reason"]
    F.player_set_stop_births(False, c)
    d = F.player_birth_status(c)["reason"]
    c.execute("UPDATE family_members SET spouse_birth_year=1950 WHERE is_player=1")
    e = F.player_birth_status(c)["reason"]
    check("T18 그만 낳기·임신하는 배우자 49세 초과", (a, b, d, e) == ("ok", "stopped", "ok", "too_old"), f"{a}/{b}/{d}/{e}")


# ── T19 가문 지도자 재능 꼬리(5단계) ─────────────────────────────────────────────────────────────────────
def t19():
    import random as _r
    import manager_ability as mab
    from constants import MANAGER_ROOKIE_TALENT_TIERS as TT
    same_state = same_val = n_cmp = 0
    hits = {"genius": 0, "none": 0}
    for seed in range(4000):
        a, b = _r.Random(seed), _r.Random(seed)
        z = F._ND.inv_cdf(min(0.999999, max(1e-6, _r.Random(seed + 10 ** 6).random())))
        va = mab._rookie_ability(a, 50)
        vb = F.rookie_ability_family(b, 50, z)
        # 원래 추첨 결과와 지휘 재능 추첨 결과가 같은 칸(둘 다 꽝 포함)이면 값·난수 상태가 원래와 같아야 한다
        x0 = _r.Random(seed); x0.gauss(0, 1); u = x0.random()
        def tier(x):
            acc = 0.0
            for k, (p, lo, hi) in enumerate(TT):
                acc += p
                if x < acc:
                    return k
            return None
        if tier(u) == tier(1.0 - F._ND.cdf(z)) and tier(u) is None:
            n_cmp += 1
            same_val += va == vb
            same_state += a.getstate() == b.getstate()
    for z, k in ((4.0, "genius"), (-4.0, "none")):
        r = _r.Random(1)
        v = F.rookie_ability_family(r, 50, z)
        r2 = _r.Random(1); base = 50 + r2.gauss(__import__("constants").MANAGER_ROOKIE_ABILITY_OFFSET,
                                                __import__("constants").MANAGER_ROOKIE_ABILITY_SD)
        hits[k] = v - round(base)
    t_hi = F.pick_tier_family(_r.Random(3), TT, 4.0)
    t_lo = F.pick_tier_family(_r.Random(3), TT, -4.0)
    ok = (n_cmp > 3000 and same_val == n_cmp and same_state == n_cmp and hits["genius"] >= 17 and abs(hits["none"]) <= 1
          and t_hi is not None and 18.0 <= t_hi <= 28.0 and t_lo is None)
    check("T19 지도자 재능 꼬리 — 지휘 재능 상위 0.1%는 천재 칸, 꽝끼리는 원래 식과 값·난수 상태 같음", ok,
          f"비교 {n_cmp}건 값 같음 {same_val} 상태 같음 {same_state} · z+4 가산 {hits['genius']} · z−4 가산 {hits['none']}")


# ── T20 유스 감독 친정 우선 분기 지휘 재능 배율(2026-12-19 확정) ─────────────────────────────────────────
def t20():
    import random as _r
    import youth_coach as YC
    import constants as C
    pool = {"대한민국": [(i, 1980, 60) for i in range(1, 11)]}
    home = {500: {1, 2, 3, 4}}
    old_p = C.YOUTH_HOME_PICK_PROB
    C.YOUTH_HOME_PICK_PROB = 1.0                          # 친정 분기만 보도록

    def run(n):
        out = []
        for s_ in range(n):
            r = _r.Random(s_)
            out.append((YC._take_explayer(pool, home, "대한민국", 500, r, 60, set()), r.getstate()))
        return out
    F._EXP_MULT.clear()
    base = run(3000)
    F._EXP_MULT.update({9: 2.5})                          # 친정 후보 밖 선수만 배율 → 친정 분기는 그대로여야 함
    other = run(3000)
    F._EXP_MULT.clear(); F._EXP_MULT.update({1: 2.5})     # 친정 후보 1번이 가문 출신 상위 1%
    fam = run(20000)
    F._EXP_MULT.clear()
    C.YOUTH_HOME_PICK_PROB = old_p
    same = base == other
    st_same = all(a[1] == b[1] for a, b in zip(base, fam))   # 가중이어도 난수 소비 개수 같음
    r0 = sum(x[0][0] == 1 for x in base) / len(base)
    r1 = sum(x[0][0] == 1 for x in fam) / len(fam)
    ok = same and st_same and abs(r0 - 0.25) < 0.03 and abs(r1 - 2.5 / 5.5) < 0.015
    check("T20 친정 우선 분기 배율 — 가문 출신 없으면 결과·난수 그대로, 상위1% 가문 후보 ×2.5", ok,
          f"1번 비율 기본 {r0:.3f} → 가문 ×2.5 {r1:.3f}(목표 {2.5 / 5.5:.3f}) · 무관 배율 결과 같음 {same} · 난수 소비 같음 {st_same}")


# ── T21 배우자 나이 차이 분포·결혼 후보(2026-12-19 확정) ──────────────────────────────────────────────
def t21():
    rng = random.Random(21)
    N = 100000
    gaps, older = [], 0
    for _ in range(N):
        by = F.draw_spouse_birth_year(rng, 1980, "M", 2030)        # 50세 남자(20세 하한에 안 걸리는 나이 — 띠 그대로)
        d = by - 1980
        gaps.append(abs(d)); older += d > 0                          # 배우자가 늦게 태어남 = 남자가 많음
    bands = [sum(1 for g in gaps if lo <= g <= hi) / N for _p, lo, hi in F.SPOUSE_GAP_BANDS]
    exp = [p for p, _a, _b in F.SPOUSE_GAP_BANDS]
    p_older = older / max(1, sum(1 for g in gaps if g > 0))
    ys = [2015 - F.draw_spouse_birth_year(rng, 1980, "M", 2015) for _ in range(20000)]   # 35세 남자
    young20s = sum(1 for a in ys if a < 30) / len(ys)
    old40s = sum(1 for a in ys if a >= 40) / len(ys)
    ok_dist = all(abs(bands[i] - exp[i]) < 0.006 for i in range(4)) and abs(p_older - 0.60) < 0.01 and young20s > 0.05 and old40s > 0.03
    # 20세 미만 배우자 없음(22세 남자 + 연하 큰 차이)
    mins = [2002 - F.draw_spouse_birth_year(rng, 1980, "M", 2002) for _ in range(20000)]
    ok_min = min(mins) >= F.SPOUSE_MIN_AGE
    # 후보: 3~5명, 내 국적·지금 뛰는 리그 나라 각 1명 이상, 같은 회차 = 같은 후보, 새로 찾기 = 다른 후보
    c = player_db(age=28)
    c.execute("CREATE TABLE teams(id INTEGER PRIMARY KEY, country_id INTEGER, name TEXT)")
    c.execute("INSERT INTO teams VALUES(7, 3, '테스트FC')")                  # 독일 팀
    c.execute("UPDATE my_player SET current_team_id=7 WHERE id=1")
    seen_n, miss, diff_seen = set(), 0, False
    first = F.player_spouse_candidates(c)
    same = F.player_spouse_candidates(c)["candidates"] == first["candidates"]
    prev = first["candidates"]
    for _ in range(60):
        r = F.player_spouse_candidates(c, reroll=True)
        cs = r["candidates"]
        seen_n.add(len(cs))
        nats = {x["nat"] for x in cs}
        if "대한민국" not in nats or "독일" not in nats:
            miss += 1
        if any(x["age"] < F.SPOUSE_MIN_AGE for x in cs):
            miss += 1
        diff_seen |= cs != prev
        prev = cs
    ok_c = seen_n == {3, 4, 5} and miss == 0 and same and diff_seen and first["league"] == "독일"
    check("T21 배우자 나이 차이(0~3 60·4~7 28·8~12 10·13~20 2%, 남자 연상 60%)·20세 이상·후보 3~5명(내 국적·리그 나라 포함)",
          ok_dist and ok_min and ok_c,
          f"띠 {[round(b, 3) for b in bands]} · 남자 연상 {p_older:.3f} · 35세 남자의 20대 배우자 {young20s:.2f}·40대 {old40s:.2f} · "
          f"최소 {min(mins)}세 · 후보 수 {sorted(seen_n)} · 국적·나이 위반 {miss} · 같은 회차 같음 {same}")


# ── T22 대표 국적 직접 고르기 → 유스 나라 순서 ──────────────────────────────────────────────────────────
def t22():
    c = player_db(age=30)
    pid = c.execute("SELECT id FROM family_members WHERE is_player=1").fetchone()[0]
    kid = add_member(c, "M", 2000, "대한민국", nat2="일본", parent=pid)
    m = F._row(c, "SELECT * FROM family_members WHERE id=?", (kid,))
    order0, _ = F.candidate_countries(c, m)
    ok1 = F.set_rep_nat(kid, "일본", c)
    bad = F.set_rep_nat(kid, "독일", c)                       # 보유하지 않은 국적
    m = F._row(c, "SELECT * FROM family_members WHERE id=?", (kid,))
    order1, _ = F.candidate_countries(c, m)
    c.execute("UPDATE family_members SET ai_player_id=123 WHERE id=?", (kid,))
    locked = F.set_rep_nat(kid, "대한민국", c)                 # 선수가 된 뒤에는 못 바꿈
    check("T22 대표 국적 고르기(보유 국적만·선수 되기 전만) → 그 나라 유스 먼저",
          ok1 and not bad and not locked and order1[0] == "일본" and set(order1) == set(order0),
          f"고르기 전 {order0} → 일본 고른 뒤 {order1} · 없는 국적 {bad} · 선수 된 뒤 {locked}")


# ── T23 재능 꼬리(C·D안) 합격 기준 1~4 + 기존 세이브 호환 ──────────────────────────────────────────────
def t23():
    import math
    def old_z(v):                                   # 바꾸기 전 식(99 이상은 99)
        v = max(1, min(99, v))
        lo = F.POT_CDF[v - 2] if v >= 2 else 0.0
        return F._ND.inv_cdf(min(1 - 1e-5, max(1e-5, (lo + F.POT_CDF[v - 1]) / 2.0)))
    same94 = all(F.talent_cap_to_z(v) == old_z(v) for v in range(1, 95))           # 기준 1
    def ana(z, p):                                   # 계산값: 자녀 z ~ N(0.4z, 0.84)
        thr = F._ND.inv_cdf(F.POT_CDF[p - 2])
        return (1 - F._ND.cdf((thr - F.FOOT_B * z) / F.FOOT_NOISE)) * 100
    targets = {99: (14.7, 6.85), 105: (21.4, 10.95)}
    rng = random.Random(23)
    res, ok_t = {}, True
    for cap, (t90, t95) in targets.items():
        z = F.talent_cap_to_z(cap)
        a90, a95 = ana(z, 90), ana(z, 95)
        pots = [F.z_to_potential(F.child_football_z(z, rng)) for _ in range(200000)]
        s90 = sum(1 for x in pots if x >= 90) / len(pots) * 100
        s95 = sum(1 for x in pots if x >= 95) / len(pots) * 100
        ok_t &= abs(a90 - t90) < 0.1 and abs(a95 - t95) < 0.1 and abs(s90 - t90) <= 0.5 and abs(s95 - t95) <= 0.3
        res[cap] = (round(a90, 2), round(a95, 2), round(s90, 2), round(s95, 2))       # 기준 2·3
    zs = [F.talent_cap_to_z(v) for v in range(90, 106)]
    p90 = [ana(z, 90) for z in zs]; p95 = [ana(z, 95) for z in zs]
    mono = all(b > a for a, b in zip(zs, zs[1:])) and all(b > a for a, b in zip(p90, p90[1:])) \
        and all(b > a for a, b in zip(p95, p95[1:]))                               # 기준 4(역전 없음)
    jump = F.talent_cap_to_z(95) - F.talent_cap_to_z(94)
    cont = abs(jump - F.TAIL_SLOPE) < 1e-9 and jump < 0.25                          # 94→95 끊김 없음
    # 기존 세이브: 옛 z(99 이상 = 3.94)로 저장된 뿌리 → 불러오면 처음 재능은 그대로, z만 새 식으로 1번, 자녀는 그대로
    c = player_db(cap=103)
    root = c.execute("SELECT id FROM family_members WHERE is_player=1").fetchone()[0]
    c.execute("UPDATE family_members SET football_z=? WHERE id=?", (old_z(99), root))
    kid = add_member(c, "M", 2001, "대한민국", parent=root, fz=1.234)
    c.commit()
    kid_before = tuple(c.execute("SELECT * FROM family_members WHERE id=?", (kid,)).fetchone())
    F.ensure_player_root(c); c.commit()
    z1, cap1 = c.execute("SELECT football_z, initial_talent_cap FROM family_members WHERE id=?", (root,)).fetchone()
    F.ensure_player_root(c); F.ensure_player_root(c); c.commit()
    n_ev = c.execute("SELECT COUNT(*) FROM family_events WHERE kind='z_recalc'").fetchone()[0]
    snap = sqlite3.connect(":memory:"); c.backup(snap)                                # 저장 → 다시 불러오기
    F.ensure_player_root(snap); snap.commit()
    z2 = snap.execute("SELECT football_z FROM family_members WHERE id=?", (root,)).fetchone()[0]
    n_ev2 = snap.execute("SELECT COUNT(*) FROM family_events WHERE kind='z_recalc'").fetchone()[0]
    kid_after = tuple(snap.execute("SELECT * FROM family_members WHERE id=?", (kid,)).fetchone())
    compat = (cap1 == 103 and abs(z1 - F.talent_cap_to_z(103)) < 1e-12 and z1 != old_z(99) and n_ev == 1
              and z2 == z1 and n_ev2 == 1 and kid_after == kid_before)
    check("T23 재능 꼬리 C·D안 — 94 이하 그대로·99 = 14.7/6.85%·105 = 21.4/10.95%·역전 없음·끊김 없음·기존 세이브 z 1번 재계산",
          same94 and ok_t and mono and cont and compat,
          f"94 이하 같음 {same94} · 99/105 (계산 90+,95+ / 20만 뽑기 90+,95+) {res} · 단조 {mono} · 94→95 {jump:.3f} · "
          f"세이브: 처음 재능 {cap1} z {old_z(99):.3f}→{z1:.3f} 재계산 {n_ev}번 · 다시 불러와도 {z2 == z1} · 자녀 그대로 {kid_after == kid_before}")


# ══ 2026-12-19: 사는 나라(따로 저장) · 배우자 국적(사는 나라 중심) · 군 복무 중 결혼 금지 ═══════════════════════
def res_db(key=24):
    c = new_db(key)
    c.executemany("INSERT INTO countries(name, continent) VALUES(?,?)", [("잉글랜드", "유럽"), ("군대", "아시아")])
    cid = {r[1]: r[0] for r in c.execute("SELECT id, name FROM countries")}
    c.execute("CREATE TABLE teams(id INTEGER PRIMARY KEY, country_id INTEGER, classification_status TEXT)")
    c.executemany("INSERT INTO teams VALUES(?,?,NULL)", [(1, cid["대한민국"]), (2, cid["잉글랜드"]), (3, cid["군대"]),
                                                       (4, cid["일본"])])
    c.execute("""CREATE TABLE my_player(id INTEGER PRIMARY KEY, nationality TEXT, nationality2 TEXT, nationality3 TEXT,
                 nationality4 TEXT, age INTEGER, current_team_id INTEGER, residency_country TEXT)""")
    c.execute("INSERT INTO my_player VALUES(1,'대한민국','','','',40,1,'대한민국')")
    c.execute("CREATE TABLE ai_players(id INTEGER PRIMARY KEY, team_id INTEGER)")
    c.execute("CREATE TABLE managers(id INTEGER PRIMARY KEY, status TEXT, retired INTEGER, nationality TEXT, "
              "birth_year INTEGER, manager_ability INTEGER, assistant_ability INTEGER, from_player_id INTEGER)")
    c.execute("CREATE TABLE youth_coach_links(id INTEGER PRIMARY KEY, manager_id INTEGER, team_id INTEGER, "
              "title TEXT, start_year INTEGER, end_year INTEGER)")
    root = add_member(c, "M", 1980, "대한민국")
    c.execute("UPDATE family_members SET is_player=1 WHERE id=?", (root,))
    return c, root


def _m(c, i):
    return F._row(c, "SELECT * FROM family_members WHERE id=?", (i,))


def _son_in(c, root, team, spouse_nat=None, nat2=None, pid=None):
    s = add_member(c, "M", 2000, "대한민국", nat2, gen=2, parent=root)
    pid = pid or 1000 + s
    c.execute("INSERT INTO ai_players VALUES(?,?)", (pid, team))
    c.execute("UPDATE family_members SET ai_player_id=?, rep_nat='대한민국', spouse_nat=?, career_status='player', "
              "married_year=CASE WHEN ? IS NULL THEN NULL ELSE 2025 END WHERE id=?", (pid, spouse_nat, spouse_nat, s))
    return s


def t24():
    c, root = res_db()
    key = F.family_key(c)
    out = []
    # ① K리그 아빠 · EPL 아들 · 손녀(대한민국+잉글랜드) — 아들·손녀 모두 잉글랜드
    son = _son_in(c, root, 2, "잉글랜드")
    gd = add_member(c, "F", 2030, "대한민국", "잉글랜드", gen=3, parent=son)
    a1 = (F.residence(c, _m(c, root)), F.residence(c, _m(c, son)), F.residence(c, _m(c, gd)))
    ok1 = a1 == ("대한민국", "잉글랜드", "잉글랜드")
    out.append(f"① 아빠/아들/손녀 {a1}")
    # ② 은퇴 정착 — 배우자가 그 나라 사람 80% / 아니면 40%, 남지 않으면 대표 국적 나라. 손주는 아들을 따라간다
    eng, kor = [], []
    for k in range(1500):
        eng.append(_son_in(c, root, 2, "잉글랜드"))
        kor.append(_son_in(c, root, 2, "대한민국"))
    F.refresh_residence(c, 2040, key)                    # 활동 중 → club 저장
    c.execute("UPDATE ai_players SET team_id=NULL")       # 모두 은퇴(소속 없음)
    F.refresh_residence(c, 2041, key)
    stay_e = sum(F.residence(c, _m(c, i)) == "잉글랜드" for i in eng) / len(eng)
    stay_k = sum(F.residence(c, _m(c, i)) == "잉글랜드" for i in kor) / len(kor)
    back = {F.residence(c, _m(c, i)) for i in eng + kor} <= {"잉글랜드", "대한민국"}
    F.refresh_residence(c, 2041, key)                    # 같은 해 두 번 → 그대로
    again = sum(F.residence(c, _m(c, i)) == "잉글랜드" for i in eng) / len(eng) == stay_e
    gd_follow = F.residence(c, _m(c, gd)) == F.residence(c, _m(c, son))
    ok2 = abs(stay_e - 0.80) < 0.035 and abs(stay_k - 0.40) < 0.04 and back and again and gd_follow
    out.append(f"② 은퇴 뒤 잉글랜드에 남음: 배우자 잉글랜드 {stay_e:.3f} · 배우자 한국 {stay_k:.3f} · 같은 해 재실행 그대로 {again}"
               f" · 손녀가 아들 따라감 {gd_follow}")
    # ③ 22세 진로 때 고정 — 그 뒤 아빠(플레이어)가 이적해도 안 따라감, 22세 전 아이는 따라감
    civ = add_member(c, "F", 2000, "대한민국", gen=2, parent=root)
    kid = add_member(c, "M", 2010, "대한민국", gen=2, parent=root)
    F.judge_career(c, _m(c, civ), 2022, key)
    c.execute("UPDATE my_player SET current_team_id=2")   # 아빠 EPL 이적
    a3 = (F.residence(c, _m(c, civ)), F.residence(c, _m(c, kid)), _m(c, civ)["res_src"])
    ok3 = a3 == ("대한민국", "잉글랜드", "fixed")
    out.append(f"③ 22세 고정 딸/10대 아들/저장 {a3}")
    c.execute("UPDATE my_player SET current_team_id=1")
    # ④ 결혼 이사 30% — 일반인이 다른 나라 배우자와 결혼
    movers = []
    for k in range(3000):
        i = add_member(c, "F", 1995, "대한민국", gen=2, parent=root)
        c.execute("UPDATE family_members SET career_status='civilian', res_country='대한민국', res_src='fixed', "
                  "spouse_nat='일본', married_year=2025 WHERE id=?", (i,))
        F.marriage_move(c, _m(c, i), 2025, key)
        movers.append(F.residence(c, _m(c, i)) == "일본")
    mv = sum(movers) / len(movers)
    ok4 = abs(mv - 0.30) < 0.03
    out.append(f"④ 결혼 이사 {mv:.3f}")
    # ⑤ 지도자 — 유스 감독이면 그 구단 나라(일본)
    co = add_member(c, "M", 1990, "대한민국", gen=2, parent=root)
    c.execute("INSERT INTO managers(id, status, retired) VALUES(77,'youth',0)")
    c.execute("INSERT INTO youth_coach_links(manager_id, team_id, end_year) VALUES(77,4,NULL)")
    c.execute("UPDATE family_members SET manager_id=77, career_status='coach' WHERE id=?", (co,))
    ok5 = F.residence(c, _m(c, co)) == "일본"
    out.append(f"⑤ 유스 감독 {F.residence(c, _m(c, co))}")
    # ⑥ 군 복무 — 사는 나라 대한민국, 후손 결혼 미룸 → 제대 뒤 첫 1주차 결혼, 플레이어는 결혼 불가
    ms = add_member(c, "M", 2000, "대한민국", gen=2, parent=root, target=2, mtype="family", mage=21)
    c.execute("INSERT INTO ai_players VALUES(9001, 3)")
    c.execute("UPDATE family_members SET ai_player_id=9001, career_status='player' WHERE id=?", (ms,))
    r_mil = F.residence(c, _m(c, ms))
    F.year_tick_member(c, _m(c, ms), 2022, key)
    wait = _m(c, ms)["married_year"]
    c.execute("UPDATE ai_players SET team_id=1 WHERE id=9001")
    F.year_tick_member(c, _m(c, ms), 2023, key)
    after = _m(c, ms)["married_year"]
    ok6 = r_mil == "대한민국" and wait is None and after == 2023
    out.append(f"⑥ 군팀 사는 나라 {r_mil} · 복무 중 결혼 {wait} → 제대 뒤 {after}")
    c2 = player_db(age=25)
    c2.execute("UPDATE season_state SET current_week=1")
    F.ensure_player_root(c2)
    c2.execute("CREATE TABLE IF NOT EXISTS teams(id INTEGER PRIMARY KEY, country_id INTEGER)")
    c2.execute("INSERT INTO countries(name, continent) VALUES('군대','아시아')")
    mil_cid = c2.execute("SELECT id FROM countries WHERE name='군대'").fetchone()[0]
    c2.execute("INSERT INTO teams VALUES(30, ?)", (mil_cid,))
    c2.execute("UPDATE my_player SET current_team_id=30")
    st_mil = F.player_marry_status(c2)["reason"]
    c2.execute("UPDATE my_player SET current_team_id=0")
    st_ok = F.player_marry_status(c2)["reason"]
    ok6 = ok6 and st_mil == "military" and st_ok == "ok"
    out.append(f"플레이어 군팀 {st_mil} / 제대 {st_ok}")
    check("T24 사는 나라 — EPL 아들·손녀 잉글랜드 · 은퇴 정착 80/40% · 22세 고정 · 결혼 이사 30% · 지도자 · 군 복무",
          ok1 and ok2 and ok3 and ok4 and ok5 and ok6, " / ".join(out))


def t25():
    c, root = res_db(25)
    son = _son_in(c, root, 2, None)                              # 대한민국 국적, 잉글랜드 거주
    dual = add_member(c, "F", 2030, "대한민국", "잉글랜드", gen=3, parent=son)   # 이중국적, 아빠 따라 잉글랜드 거주
    home = add_member(c, "M", 2001, "대한민국", gen=2, parent=root)  # 대한민국 거주

    def mix(i, n=20000):
        rng = random.Random(i)
        out = {}
        for _ in range(n):
            x = F.spouse_nationality(c, _m(c, i), rng.random(), rng.random())
            out[x] = out.get(x, 0) + 1
        return {k: v / n for k, v in out.items()}
    a, b, h = mix(son), mix(dual), mix(home)
    eur_other = lambda d: sum(v for k, v in d.items() if k in ("독일", "프랑스"))
    asia_other = lambda d: sum(v for k, v in d.items() if k in ("일본", "중국"))
    ok = (abs(a.get("잉글랜드", 0) - 0.60) < 0.012 and abs(a.get("대한민국", 0) - 0.35) < 0.012
          and abs(eur_other(a) - 0.05) < 0.006
          and abs(b.get("잉글랜드", 0) - 0.95) < 0.006 and abs(eur_other(b) - 0.05) < 0.006 and "대한민국" not in b
          and abs(h.get("대한민국", 0) - 0.95) < 0.006 and abs(asia_other(h) - 0.05) < 0.006
          and all("군대" not in d for d in (a, b, h)))
    fmt = lambda d: ", ".join(f"{k} {v * 100:.1f}%" for k, v in sorted(d.items(), key=lambda t: -t[1]))
    check("T25 배우자 국적 — 해외 거주 60/35/5 · 이중국적 그 나라 거주 95/5 · 국적 나라 거주 95/5 · 군대 없음", ok,
          f"한국 국적 잉글랜드 거주 [{fmt(a)}] / 이중국적 잉글랜드 거주 [{fmt(b)}] / 한국 거주 [{fmt(h)}]")


def main():
    for t in (t1, t2, t3, t4, t5, t6, t7, t8, t9, t10, t11, t12, t13, t15, t16, t17, t18, t19, t20, t21, t22, t23, t24, t25):
        t()
    for name, ok, d in RESULTS:
        print(("통과 " if ok else "실패 ") + name + (f"  — {d}" if d else ""))
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} 통과")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())