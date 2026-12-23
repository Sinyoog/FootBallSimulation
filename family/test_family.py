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
    check(f"T1 가문 쪽 부모 한 명과 상관 {F.FOOT_B}·배우자와 무관·분산 1",   # [2026-12-21] 0.4 → 0.6
          abs(ca - F.FOOT_B) < 0.01 and abs(cb) < 0.01 and abs(vc - 1) < 0.02,
          f"가문 쪽 부모 {ca:.3f} 배우자 {cb:.3f} 분산 {vc:.3f}")


# ── T2 상속 표 재현 ─────────────────────────────────────────────────────────────────────────────────────
def t2():
    exp = {70: (61, 1.49, 0.37), 90: (74, 11.1, 4.25), 99: (87, 40.2, 22.7)}   # [2026-12-21] 계수 0.6 계산값(예전 0.4: 56/66/75)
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
    # [2026-12-19 C·D안] 105(신)는 99보다 높고, 재능이 오를수록 z는 늘 커진다. [2026-12-20] 눈금 1~117(DNA 기준 연장).
    #   자녀 잠재력 상한 99는 그대로
    check("T2b 단조(1~117)·99 < 105 < 117·자녀 상한 99", F.talent_cap_to_z(105) > F.talent_cap_to_z(99)
          and F.talent_cap_to_z(117) > F.talent_cap_to_z(105) and F.CAP_MAX == 117
          and F.z_to_potential(9) == 99 and F.z_to_potential(-9) >= 1
          and all(F.talent_cap_to_z(v) <= F.talent_cap_to_z(v + 1) for v in range(1, 117)))


# ── T3 지휘 재능 ────────────────────────────────────────────────────────────────────────────────────────
def t3():
    rng = random.Random(3)
    # [2026-12-21] 지휘 재능 = 0.4 × 자기 타고난 축구 z + 잡음 — 축구 재능 평범 = 표준정규, 축구 재능 99급 본인 상위1% ≈ 19.2%
    fz = [rng.gauss(0, 1) for _ in range(100000)]
    zs = [F.child_coach_z(z, rng) for z in fz]
    zf = F.talent_cap_to_z(99)
    top = [F.child_coach_z(zf, rng) for _ in range(200000)]
    thr = F._ND.inv_cdf(0.99)
    p = sum(1 for z in top if z > thr) / len(top) * 100
    mx, my = st.fmean(fz), st.fmean(zs)
    cr = sum((a - mx) * (b - my) for a, b in zip(fz, zs)) / len(fz) / (st.pstdev(fz) * st.pstdev(zs))
    check("T3 지휘 재능 = 자기 축구 재능과 상관 0.4·분산 1, 축구 재능 99급 본인 상위1% ≈ 19.2%",
          abs(st.fmean(zs)) < 0.01 and abs(st.pvariance(zs) - 1) < 0.02 and abs(cr - F.COACH_R) < 0.01 and 18.4 <= p <= 20.0,
          f"평균 {st.fmean(zs):.3f} 분산 {st.pvariance(zs):.3f} 상관 {cr:.3f} 상위1% {p:.2f}%")


# ── T4 인생 계획 분포 ───────────────────────────────────────────────────────────────────────────────────
def t4():
    rng = random.Random(4)
    tg, mt, ages = [0] * len(F.TARGET_DIST), {"none": 0, "childless": 0, "family": 0}, []
    N = 200000
    for _ in range(N):
        t, m, a = F.draw_life_plan(rng)
        tg[t] += 1; mt[m] += 1
        if a is not None:
            ages.append(a)
    tp = [x / N for x in tg]
    bands = [sum(1 for a in ages if lo <= a <= hi) / len(ages) for lo, hi, _ in F.MARRY_AGE_BANDS]
    ok = all(abs(tp[i] - F.TARGET_DIST[i]) < 0.005 for i in range(len(F.TARGET_DIST))) \
        and abs(mt["none"] / N - 0.09) < 0.005 and abs(mt["childless"] / N - 0.06) < 0.005 \
        and all(abs(bands[i] - F.MARRY_AGE_BANDS[i][2]) < 0.005 for i in range(len(F.MARRY_AGE_BANDS)))
    avg = st.fmean(ages)
    core = sum(1 for a in ages if 24 <= a <= 29) / len(ages)
    ok = ok and 26.0 <= avg <= 27.5 and 0.62 <= core <= 0.68 and min(ages) >= 18
    check("T4 목표 자녀·미혼 9%·무자녀 6%·결혼 나이 분포(2026-12-20: 평균 26~27세 · 24~29세 약 65%)", ok,
          f"목표 {[round(x, 3) for x in tp]} 미혼 {mt['none']/N:.3f} 무자녀 {mt['childless']/N:.3f} · "
          f"결혼 나이 띠 {[round(b, 3) for b in bands]} · 평균 {avg:.2f}세 · 24~29세 {core:.3f} · 최소 {min(ages)}")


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
        if len(preg) > m["target_children"]:              # [2026-12-22] 쌍둥이는 1명으로 센다 = 출산 횟수가 목표 이하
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
    # [2026-12-20 (다)] 국내 거주: 그 나라 75 + 예전 리그 나라 없음 7 → 82 · 다른 보유 국적(독일) 8 · 같은 대륙 7 · 먼 나라 3
    n = len(sp)
    same = sum(1 for x in sp if x == "대한민국") / n
    de = sum(1 for x in sp if x == "독일") / n
    asia = sum(1 for x in sp if x in ("일본", "중국")) / n
    far = sum(1 for x in sp if x in ("프랑스", "브라질")) / n
    other = [x for x in sp if x != "대한민국"]
    ok_sp = (abs(same - 0.82) < 0.025 and abs(de - 0.08) < 0.015 and abs(asia - 0.07) < 0.015 and abs(far - 0.03) < 0.01
             and all(x in ("독일", "일본", "중국", "프랑스", "브라질") for x in other))
    bad = 0
    for k in F._rows(c, "SELECT k.nat1, k.nat2, m.nat1 AS p1, m.nat2 AS p2, m.spouse_nat FROM family_members k "
                        "JOIN family_members m ON m.id=k.lineage_parent_id"):
        allowed = {k["p1"], k["p2"], k["spouse_nat"]} - {None}
        held = [x for x in (k["nat1"], k["nat2"]) if x]
        if not held or any(x not in allowed for x in held) or len(held) > 2 or k["nat1"] == k["nat2"]:
            bad += 1
    check("T8 배우자 국적(국내 거주 → 그 나라 82·다른 보유 국적 8·같은 대륙 7·먼 나라 3)·자녀는 부모 국적만, 최대 2개",
          ok_sp and bad == 0, f"배우자 한국 {same:.3f} 독일 {de:.3f} 같은 대륙 {asia:.3f} 먼 나라 {far:.3f} · "
                             f"다른 나라 {sorted(set(other))}, 자녀 위반 {bad}")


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
    # [2026-12-20] 목표 자녀 15/25/30/20/6/4 · 아들 90% — 독립 모형(규칙 숫자만, 1.2만 가문) 기준선 1.735명·손자 3.54·5세대 18.5
    #   (같은 모형이 예전 값 15/25/30/20/10 · 아들 70%에서 1.715·3.47·17.5 — 예전 기준선 1.715·3.45·17.3 재현)
    ok = abs(mean_real - 1.735) < 0.06 and abs(g5 - 18.5) < 2.8 and abs(st.fmean(gens[1]) - 3.54) < 0.25
    check("T9 5세대(실제 코드) ≈ 기준선 1.735명·손자 3.54·5세대 18.5", ok,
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
    dna = F.dna_cap(None, 103)                       # 포지션 칸 없음 → CM
    ok = a == b and n == 1 and r["initial_talent_cap"] == 103 and r["surname"] == "손" and r["given_name"] == "흥민" \
        and r["initial_dna_cap"] == dna == F.dna_cap("CM", 103) \
        and abs(r["football_z"] - F.talent_cap_to_z(dna)) < 1e-9 and F.family_key(c) is not None
    check("T10 플레이어 뿌리 1번만·처음 talent_cap·DNA 기준 고정·성/이름 분리", ok,
          f"뿌리 {n}개, 처음 한계 {r['initial_talent_cap']}, DNA 기준 {r['initial_dna_cap']}, "
          f"성 '{r['surname']}' 이름 '{r['given_name']}'")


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
        and root2["initial_dna_cap"] == root0["initial_dna_cap"] == F.dna_cap("CM", 90) \
        and root2["birth_penalty_total"] == 3
    check("T15 페널티 아이 1명 −1·쌍둥이 −2 (한계 정수, 스탯·천장 소수 유지, OVR 재계산, 처음 한계·DNA 기준·재능 그대로)",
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
        # [2026-12-22] 쌍둥이는 1명으로 센다 — 첫 출산이 쌍둥이여도 자리는 하나만 쓰고 5번까지 낳는다
        n1 = F.judge_pregnancy(c, m, 2001, 1)
        r0 = F.remaining_slots(c, m)                          # 임신 중에도 1자리
        F.deliver(c, F._row(c, "SELECT * FROM family_pregnancies ORDER BY id DESC LIMIT 1"), 2001, 41, 1)
        rem = [r0, F.remaining_slots(c, m)]
        for y in (2003, 2005, 2007):
            _force_preg(c, 1, y); F.on_week(y, 41, c)
            rem.append(F.remaining_slots(c, m))
        n2 = F.judge_pregnancy(c, m, 2009, 1)                 # 마지막 자리에서도 쌍둥이 가능
        F.deliver(c, F._row(c, "SELECT * FROM family_pregnancies ORDER BY id DESC LIMIT 1"), 2009, 41, 1)
        n3 = F.judge_pregnancy(c, m, 2011, 1)                 # 자리 없음
    finally:
        F.TWIN_P, F.PREG_PROB = old
    set_now(c, 2012, 1)
    full = F.player_birth_status(c)["reason"]
    kids = c.execute("SELECT COUNT(*) FROM family_members WHERE is_player=0").fetchone()[0]
    cap = c.execute("SELECT talent_cap FROM my_player").fetchone()[0]
    check("T17 최대 5명, 쌍둥이는 1명으로 셈(첫·마지막 출산 쌍둥이 → 아이 7명) · 페널티는 아이 수대로 · 그 뒤 full",
          n1 == 2 and rem == [4, 4, 3, 2, 1] and n2 == 2 and n3 == 0 and full == "full" and kids == 7 and cap == 83,
          f"첫 임신 {n1}명, 남은 자리 {rem}, 마지막 {n2}명, 그 뒤 {n3}, 상태 {full}, 아이 {kids}, 한계 {cap}")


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
    from manager import manager_ability as mab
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
    from youth import youth_coach as YC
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


# ── T21 배우자 나이 차이 분포·결혼 후보(2026-12-19 확정 · 2026-12-20 나이 차이 표·후보 국적 자리 개편) ──────────
def t21():
    rng = random.Random(21)
    N = 200000
    exp = [p for p, _a, _b in F.SPOUSE_AGE_DIFF_BANDS]
    res = {}
    for sex in ("M", "F"):
        ds = [F.draw_spouse_birth_year(rng, 1980, sex, 2030) - 1980 for _ in range(N)]   # 50세 — 18세 하한에 안 걸림
        sgn = 1 if sex == "M" else -1                                                    # 딸은 표를 뒤집어 본다
        bands = [sum(1 for d in ds if lo <= sgn * d <= hi) / N for _p, lo, hi in F.SPOUSE_AGE_DIFF_BANDS]
        res[sex] = (bands, st.fmean(ds))
    ok_dist = (all(abs(res["M"][0][i] - exp[i]) < 0.004 for i in range(len(exp)))
               and all(abs(res["F"][0][i] - exp[i]) < 0.004 for i in range(len(exp)))
               and 1.2 <= res["M"][1] <= 1.7 and -1.7 <= res["F"][1] <= -1.2)
    # 18세 미만 배우자 없음(19세 남자 + 연하 큰 차이)
    mins = [2001 - F.draw_spouse_birth_year(rng, 1982, "M", 2001) for _ in range(20000)]
    ok_min = min(mins) >= F.SPOUSE_MIN_AGE == 18
    # 후보 국적 자리: 내 고향 · 리그 나라 · 내 고향 · 대륙 주변국 · (50%) 먼 나라(유럽·북미·남미, 내 대륙 아님)
    c = player_db(age=28)
    c.executemany("INSERT INTO countries(name, continent) VALUES(?,?)",
                  [("중국", "아시아"), ("프랑스", "유럽"), ("미국", "북미"), ("브라질", "남미")])
    c.execute("CREATE TABLE teams(id INTEGER PRIMARY KEY, country_id INTEGER, name TEXT)")
    c.execute("INSERT INTO teams VALUES(7, 3, '테스트FC')")                  # 독일 팀
    c.execute("UPDATE my_player SET current_team_id=7 WHERE id=1")
    cont = {r[0]: r[1] for r in c.execute("SELECT name, continent FROM countries")}
    seen_n, bad, far_n, diff_seen = set(), [], 0, False
    first = F.player_spouse_candidates(c)
    same = F.player_spouse_candidates(c)["candidates"] == first["candidates"]
    prev = first["candidates"]
    R = 400
    for _ in range(R):
        cs = F.player_spouse_candidates(c, reroll=True)["candidates"]
        seen_n.add(len(cs))
        sl = [x["slot"] for x in cs]
        nats = [x["nat"] for x in cs]
        if sl[:4] != ["home", "league", "home", "neighbor"] or nats[0] != "대한민국" or nats[2] != "대한민국" \
                or nats[1] != "독일" or cont.get(nats[3]) != "아시아" or nats[3] == "대한민국":
            bad.append(("slots", sl, nats))
        if len(cs) == 5:
            far_n += 1
            if sl[4] != "far" or cont.get(nats[4]) not in ("유럽", "북미", "남미") or nats[4] in nats[:4]:
                bad.append(("far", sl, nats))
        if any(x["age"] < F.SPOUSE_MIN_AGE for x in cs):
            bad.append(("age", [x["age"] for x in cs]))
        diff_seen |= cs != prev
        prev = cs
    # 소속팀이 없으면 리그 자리 없음(3~4명)
    c.execute("UPDATE my_player SET current_team_id=NULL WHERE id=1")
    seen_free, bad_free = set(), 0
    for _ in range(100):
        r = F.player_spouse_candidates(c, reroll=True)
        seen_free.add(len(r["candidates"]))
        bad_free += any(x["slot"] == "league" for x in r["candidates"]) or r["league"] is not None
    ok_c = (seen_n == {4, 5} and not bad and same and diff_seen and first["league"] == "독일"
            and 0.42 <= far_n / R <= 0.58 and seen_free == {3, 4} and bad_free == 0)
    check("T21 배우자 나이 차이 표(연상 25·동갑 15·연하 60, 딸은 반대)·18세 이상·후보 자리(고향·리그·고향·주변국·먼 나라 50%)",
          ok_dist and ok_min and ok_c,
          f"아들 띠 {[round(b, 3) for b in res['M'][0]]} 평균 {res['M'][1]:+.2f} · 딸 평균 {res['F'][1]:+.2f} · "
          f"최소 {min(mins)}세 · 후보 수 {sorted(seen_n)} · 먼 나라 {far_n / R:.2f} · 위반 {bad[:2]} · 같은 회차 같음 {same} · "
          f"무소속 후보 수 {sorted(seen_free)} 리그 자리 {bad_free}")


# ── T28 기존 세이브 미혼 후손 결혼 예정 나이 다시 뽑기(2026-12-20, 한 번) ────────────────────────────────────
def t28():
    c = new_db(28)
    singles = [add_member(c, "M", 2000, "대한민국", mage=42) for _ in range(20000)]
    none_id = add_member(c, "F", 2000, "대한민국", mtype="none", mage=None)
    wed = add_member(c, "M", 1990, "대한민국", mage=33)
    c.execute("UPDATE family_members SET married_year=2023 WHERE id=?", (wed,))
    n1 = F.migrate_marry_age(c, F.family_key(c))
    n2 = F.migrate_marry_age(c, F.family_key(c))
    ages = [r[0] for r in c.execute(f"SELECT plan_marry_age FROM family_members WHERE id IN ({','.join(map(str, singles))})")]
    bands = [sum(1 for a in ages if lo <= a <= hi) / len(ages) for lo, hi, _ in F.MARRY_AGE_BANDS]
    exp = [p for _lo, _hi, p in F.MARRY_AGE_BANDS]
    keep = (c.execute("SELECT plan_marry_age FROM family_members WHERE id=?", (none_id,)).fetchone()[0] is None
            and c.execute("SELECT plan_marry_age FROM family_members WHERE id=?", (wed,)).fetchone()[0] == 33)
    # 같은 세이브를 다시 돌려도 같은 값(가족 전용 난수)
    c2 = new_db(28)
    s2 = [add_member(c2, "M", 2000, "대한민국", mage=42) for _ in range(50)]
    F.migrate_marry_age(c2, F.family_key(c2))
    same = [r[0] for r in c2.execute("SELECT plan_marry_age FROM family_members ORDER BY id")] == ages[:50]
    # 다음 1주차에 새 예정 나이가 지났으면 결혼한다
    c3 = new_db(29)
    late = add_member(c3, "M", 1990, "대한민국", mage=44)                 # 예전 예정 44세 → 지금 35세
    s0 = random.getstate()
    F.on_week(2025, 1, c3)
    wed3 = c3.execute("SELECT married_year, plan_marry_age FROM family_members WHERE id=?", (late,)).fetchone()
    wed_ok = (wed3[1] <= 35 and wed3[0] == 2025) or (wed3[1] > 35 and wed3[0] is None)
    ok = (n1 == 20000 and n2 == 0 and all(abs(bands[i] - exp[i]) < 0.01 for i in range(len(exp))) and keep and same
          and wed_ok and random.getstate() == s0)
    check("T28 기존 세이브 미혼 후손 결혼 예정 나이 새 분포로 한 번(기혼·평생 미혼 그대로, 재현, 게임 난수 무소비)", ok,
          f"다시 뽑음 {n1} → 두 번째 {n2} · 띠 {[round(b, 3) for b in bands]} · 유지 {keep} · 재현 {same} · "
          f"35세 예전 예정 44 → 새 {wed3[1]} 결혼 {wed3[0]}")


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
    targets = {99: (40.24, 22.69), 105: (57.8, 38.02)}   # [2026-12-21] 계수 0.6 계산값(예전 0.4: 99 14.7/6.85 · 105 21.4/10.95)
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
    c.execute("UPDATE family_members SET football_z=?, initial_dna_cap=NULL WHERE id=?", (old_z(99), root))
    kid = add_member(c, "M", 2001, "대한민국", parent=root, fz=1.234)
    c.commit()
    kid_before = tuple(c.execute("SELECT * FROM family_members WHERE id=?", (kid,)).fetchone())
    F.ensure_player_root(c); c.commit()
    z1, cap1, dna1 = c.execute("SELECT football_z, initial_talent_cap, initial_dna_cap FROM family_members WHERE id=?",
                               (root,)).fetchone()
    F.ensure_player_root(c); F.ensure_player_root(c); c.commit()
    n_ev = c.execute("SELECT COUNT(*) FROM family_events WHERE kind='z_recalc'").fetchone()[0]
    snap = sqlite3.connect(":memory:"); c.backup(snap)                                # 저장 → 다시 불러오기
    F.ensure_player_root(snap); snap.commit()
    z2 = snap.execute("SELECT football_z FROM family_members WHERE id=?", (root,)).fetchone()[0]
    n_ev2 = snap.execute("SELECT COUNT(*) FROM family_events WHERE kind='z_recalc'").fetchone()[0]
    kid_after = tuple(snap.execute("SELECT * FROM family_members WHERE id=?", (kid,)).fetchone())
    compat = (cap1 == 103 and dna1 == F.dna_cap("CM", 103) and abs(z1 - F.talent_cap_to_z(dna1)) < 1e-12
              and z1 != old_z(99) and n_ev == 1
              and z2 == z1 and n_ev2 == 1 and kid_after == kid_before)
    check("T23 재능 꼬리 C·D안 — 94 이하 그대로·99 = 40.2/22.7%·105 = 57.8/38.0%(계수 0.6)·역전 없음·끊김 없음·기존 세이브 DNA 기준 채움·z 1번 재계산",
          same94 and ok_t and mono and cont and compat,
          f"94 이하 같음 {same94} · 99/105 (계산 90+,95+ / 20만 뽑기 90+,95+) {res} · 단조 {mono} · 94→95 {jump:.3f} · "
          f"세이브: 처음 재능 {cap1} DNA 기준 {dna1} z {old_z(99):.3f}→{z1:.3f} 재계산 {n_ev}번 · 다시 불러와도 {z2 == z1} · 자녀 그대로 {kid_after == kid_before}")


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
    c.executemany("INSERT INTO countries(name, continent) VALUES(?,?)", [("독일", "유럽"), ("프랑스", "유럽"), ("미국", "북미")]) \
        if not c.execute("SELECT 1 FROM countries WHERE name='미국'").fetchone() else None
    son = _son_in(c, root, 2, None)                              # 대한민국 국적, 잉글랜드 거주, 예전 리그 기록 없음
    dual = add_member(c, "F", 2030, "대한민국", "잉글랜드", gen=3, parent=son)   # 이중국적, 아빠 따라 잉글랜드 거주
    home = add_member(c, "M", 2001, "대한민국", gen=2, parent=root)  # 대한민국 거주
    # 예전 리그: 일본 팀 → 잉글랜드 팀으로 이적한 기록이 있는 아들
    c.execute("CREATE TABLE ai_transfer_log(id INTEGER PRIMARY KEY, year INTEGER, player_id INTEGER, from_team_id INTEGER, "
              "to_team_id INTEGER)")
    son2 = _son_in(c, root, 2, None)
    pid2 = _m(c, son2)["ai_player_id"]
    c.execute("INSERT INTO ai_transfer_log(year, player_id, from_team_id, to_team_id) VALUES(2020, ?, 4, 2)", (pid2,))

    def mix(i, n=40000):
        rng = random.Random(i)
        out = {}
        for _ in range(n):
            x = F.spouse_nationality(c, _m(c, i), rng.random(), rng.random())
            out[x] = out.get(x, 0) + 1
        return {k: v / n for k, v in out.items()}
    a, b, h, a2 = mix(son), mix(dual), mix(home), mix(son2)
    eur = lambda d: sum(v for k, v in d.items() if k in ("독일", "프랑스"))
    asia = lambda d: sum(v for k, v in d.items() if k in ("일본", "중국"))
    amer = lambda d: sum(v for k, v in d.items() if k in ("브라질", "미국"))
    near = lambda x, y, t=0.012: abs(x - y) < t
    ok = (near(a.get("잉글랜드", 0), 0.63) and near(a.get("대한민국", 0), 0.25) and near(eur(a), 0.08, 0.008)
          and near(amer(a) + asia(a), 0.04, 0.006) and asia(a) > 0      # [2026-12-23] 먼 나라에 아시아도 들어간다
          and near(a2.get("잉글랜드", 0), 0.55) and near(a2.get("일본", 0), 0.08, 0.008) and near(a2.get("대한민국", 0), 0.25)
          and near(b.get("잉글랜드", 0), 0.82) and near(b.get("대한민국", 0), 0.08, 0.008) and near(eur(b), 0.07, 0.008)
          and near(amer(b) + asia(b), 0.03, 0.006) and asia(b) > 0
          and near(h.get("대한민국", 0), 0.90) and near(asia(h), 0.07, 0.008)
          and near(sum(v for k, v in h.items() if k not in ("대한민국", "일본", "중국")), 0.03, 0.006)
          and all("군대" not in d for d in (a, b, h, a2)))
    fmt = lambda d: ", ".join(f"{k} {v * 100:.1f}%" for k, v in sorted(d.items(), key=lambda t: -t[1]))
    check("T25 배우자 국적(2026-12-20 (다)) — 해외 거주 45/25/10/8/8/4 · 이중국적·국적 나라 거주 75/8/7/7/3 · 예전 리그 나라 · "
          "빈 칸은 기본 나라로 · 군대 없음", ok,
          f"한국 국적 잉글랜드 거주 [{fmt(a)}] / + 일본 리그 경력 [{fmt(a2)}] / 이중국적 잉글랜드 거주 [{fmt(b)}] / "
          f"한국 거주 [{fmt(h)}]")


def t34():
    """[2026-12-23] 먼 나라 칸 — 전 대륙 · 강국 쪽으로 올라갈수록 어렵게(반대는 감점 없음)."""
    meta = {"잉글랜드": ("유럽", 5, None, "S"), "스위스": ("유럽", 15, None, "A"), "라트비아": ("유럽", 128, None, "E"),
            "일본": ("아시아", 20, None, "A"), "베트남": ("아시아", 112, None, "D"), "나이지리아": ("아프리카", 29, None, "B"),
            "브라질": ("남미", 2, None, "S"), "미국": ("북미", 19, None, "A"), "호주": ("오세아니아", 30, None, "B")}
    pool = lambda h: dict(F._far_pool(meta, h, {h}))
    eng, vn = pool("잉글랜드"), pool("베트남")
    raw = dict(F._far_pool({k: v[:3] + (None,) for k, v in meta.items()}, "베트남", {"베트남"}))     # 등급을 안 볼 때
    ok = (set(eng) == set(meta) - {"잉글랜드", "스위스", "라트비아"} and "일본" not in vn
          and abs(eng["일본"] + eng["베트남"] - F.SPOUSE_FAR_CONT_W["아시아"]) < 1e-9         # 강국 → 약한 나라 감점 없음
          and abs(vn["잉글랜드"] / raw["잉글랜드"] - 0.125) < 1e-9 and abs(vn["스위스"] / raw["스위스"] - 0.25) < 1e-9
          and abs(vn["라트비아"] / raw["라트비아"] - 1.0) < 1e-9)
    check("T34 먼 나라 — 유럽인에게 아시아·아프리카 · 베트남 → 잉글랜드 1/8 · 내려가는 쪽 감점 없음", ok,
          f"잉글랜드 기준 {eng} / 베트남 기준 {vn}")


# ── T26 선수 출신 감독 연결(2026-12-20 성능 개선) — 예전 UPDATE 식과 결과가 같은가 ───────────────────────────────
_OLD_LINK = """UPDATE family_members SET manager_id=(SELECT id FROM managers m
               WHERE m.from_player_id=family_members.ai_player_id ORDER BY m.id LIMIT 1)
               WHERE manager_id IS NULL AND ai_player_id IS NOT NULL
               AND EXISTS(SELECT 1 FROM managers m WHERE m.from_player_id=family_members.ai_player_id)"""


def t26():
    def mk():
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        F.create_tables(c)
        c.execute("CREATE TABLE managers(id INTEGER PRIMARY KEY AUTOINCREMENT, from_player_id INTEGER)")
        c.execute("INSERT INTO family_meta(k, v) VALUES('key', 777)")
        return c
    bad = steps = linked = 0
    for seed in range(150):
        rng = random.Random(seed)
        a, b = mk(), mk()
        nf = rng.randint(1, 40)
        for c in (a, b):
            for _ in range(nf):
                c.execute("INSERT INTO family_members(lineage_parent_id, is_player, sex, birth_year) VALUES(1,0,'M',2000)")
        nxt = 1000
        for _ in range(rng.randint(1, 25)):
            ops = []
            for _ in range(rng.randint(0, 4)):                   # 새 가족 선수 연결
                nxt += 1
                ops.append(("UPDATE family_members SET ai_player_id=? WHERE id=? AND ai_player_id IS NULL",
                            (nxt, rng.randint(1, nf))))
            for _ in range(rng.randint(0, 30)):                  # 새 감독(가족 선수 출신·중복·미래 선수 id 포함)
                ops.append(("INSERT INTO managers(from_player_id) VALUES(?)",
                            (rng.choice([None, None, rng.randint(1001, nxt + 3), rng.randint(1, 50)]),)))
            if rng.random() < 0.05:
                ops.append(("UPDATE family_meta SET v=v+1 WHERE k='key'", ()))
            for c in (a, b):
                for q, args in ops:
                    c.execute(q, args)
            a.execute(_OLD_LINK)
            F._link_managers(b)
            steps += 1
            ra = [tuple(x) for x in a.execute("SELECT id, manager_id FROM family_members ORDER BY id")]
            rb = [tuple(x) for x in b.execute("SELECT id, manager_id FROM family_members ORDER BY id")]
            bad += ra != rb
        linked += sum(1 for x in rb if x[1] is not None)
    check("T26 선수 출신 감독 연결 — 새 식(새 감독만 보기) = 예전 UPDATE 식", bad == 0 and linked > 0,
          f"시나리오 150 · 단계 {steps} · 불일치 {bad} · 연결 {linked}")


# ── T27 가문 지도자 진입 — 유스 26세·수석 28세 · 재능에 맞는 자리 · 나라별 (유스 + 수석) 절반 상한(2026-12-20) ────────────
def t27():
    from manager.assistant_coach import coach_center
    c = new_db(27)
    c.execute("CREATE TABLE managers(id INTEGER PRIMARY KEY, assistant_ability INTEGER, status TEXT, retired INTEGER)")
    c.executemany("INSERT INTO managers(assistant_ability, status, retired) VALUES(?, 'assistant', 0)",
                  [(40 + i % 50,) for i in range(1000)])            # 현직 코치 능력 40~89 고르게
    year = 2030

    def waiter(by, cz, nat="대한민국"):
        i = add_member(c, "F", by, nat)
        c.execute("UPDATE family_members SET career_status='coach_wait', rep_nat=?, coach_z=? WHERE id=?", (nat, cz, i))
        return i
    a27, a29, a40 = waiter(2003, 0.0), waiter(2001, 0.0), waiter(1990, 0.0)
    top = waiter(1995, 2.6)
    low_req = 50.0                                                   # 낮은 자리(기대 코치 능력 50)
    hi_req = 95.0                                                    # 명문급 자리
    F.coach_cap_reset(year)
    # 나이: 수석 = 28세 이상만(27세 제외), 가장 나이 많은 사람부터
    got = []
    for _ in range(8):
        m = F.take_assistant_coach(c, "대한민국", year, set(got), low_req)
        if m:
            got.append(m["id"])
    age_ok = a27 not in got and got[:1] == [a40]
    # 상한: 자리 8개를 봤으면 최대 4명(가문 대기자 수 3명 — 27세 제외 → a40·top·a29)
    F.coach_cap_reset(year)
    seen_take = []
    for k in range(7):
        m = F.take_assistant_coach(c, "대한민국", year, set(seen_take), low_req) if k % 2 == 0 else \
            F.take_youth_coach(c, "대한민국", year, set(seen_take), low_req)
        if m:
            seen_take.append(m["id"])
    cap_ok = len(seen_take) <= int(7 * 0.5) and F._COACH_CAP["nat"]["대한민국"] == [7, len(seen_take)]
    # 첫 자리에서는 못 받는다(1 × 0.5 내림 = 0) · 대표팀 수석 자리는 합계에만 센다
    F.coach_cap_reset(year)
    first = F.take_assistant_coach(c, "대한민국", year, set(), low_req)
    F.count_coach_slot("대한민국", year)
    third = F.take_assistant_coach(c, "대한민국", year, set(), low_req)
    early_ok = first is None and third is not None and F._COACH_CAP["nat"]["대한민국"] == [3, 1]
    # 재능 적합: 보통 재능은 명문급 자리 못 받고 상위 재능(z 2.6)만 받음
    st = {"pool": None}
    e0 = F.expected_coach_ability(c, 0.0, st)
    e_top = F.expected_coach_ability(c, 2.6, st)
    fit_ok = (not F.coach_fits(c, {"coach_z": 0.0}, hi_req, st) and F.coach_fits(c, {"coach_z": 2.6}, hi_req, st)
              and F.coach_fits(c, {"coach_z": 0.0}, low_req, st))
    F.coach_cap_reset(year)
    for _ in range(3):
        F.count_coach_slot("대한민국", year)
    m_hi = F.take_assistant_coach(c, "대한민국", year, set(), hi_req)
    fit_ok &= m_hi is not None and m_hi["id"] == top                 # 더 나이 많은 a40은 재능이 안 맞아 건너뜀
    # 유스는 26세부터(27세 a27도 받을 수 있음)
    F.coach_cap_reset(year)
    F.count_coach_slot("대한민국", year)
    yt = [F.take_youth_coach(c, "대한민국", year, {a40, a29, top}, low_req)]
    youth_ok = yt[0] is not None and yt[0]["id"] == a27
    check("T27 가문 지도자 진입 — 수석 28세·유스 26세·나이 순·재능 적합·나라별 (유스 + 수석) 절반 상한(내림)",
          age_ok and cap_ok and early_ok and fit_ok and youth_ok,
          f"수석 순서 {got} (27세 {a27} 제외 {age_ok}) · 상한 7자리 → {len(seen_take)}명 {F._COACH_CAP['nat'].get('대한민국')} · "
          f"첫 자리 막힘 {early_ok} · 기대 코치 능력 보통 {e0}/상위1% {e_top}, 명문급 자리 기준 {coach_center(hi_req):.1f} → "
          f"{fit_ok} · 유스 27세 {youth_ok}")


# ── T29 뛰어난 가문 지도자는 30세 전에도 1군 감독 후보(2026-12-20) ─────────────────────────────────────────
def t29():
    from statistics import NormalDist
    nd = NormalDist()
    c = new_db(29)
    c.execute("CREATE TABLE managers(id INTEGER PRIMARY KEY, birth_year INTEGER)")
    year = 2030
    cases = []            # (나이, 지휘 재능 백분위, 후보에서 빠져야 하나)
    for age in (25, 26, 27, 28, 29, 30, 31):
        for pct, z in (("보통", 0.0), ("상위10%", nd.inv_cdf(0.95)), ("상위1%", nd.inv_cdf(0.995))):
            lim = 26 if pct == "상위1%" else (28 if pct == "상위10%" else 30)
            mid = len(cases) + 1
            c.execute("INSERT INTO managers VALUES(?, ?)", (mid, year - age))
            fid = add_member(c, "F", year - age, "대한민국", mtype="none")
            c.execute("UPDATE family_members SET manager_id=?, coach_z=? WHERE id=?", (mid, z, fid))
            cases.append((mid, age, pct, age < lim))
    got = F.young_family_managers(c, year)
    bad = [(a, p) for mid, a, p, block in cases if (mid in got) != block]
    edge = (F.family_manager_min_age(nd.inv_cdf(0.90)) == 28 and F.family_manager_min_age(nd.inv_cdf(0.8999)) == 30
            and F.family_manager_min_age(nd.inv_cdf(0.99)) == 26 and F.family_manager_min_age(None) == 30)
    check("T29 1군 감독 가능 나이 — 보통 30세 · 지휘 재능 상위 10% 28세 · 상위 1% 26세(경계 포함)",
          not bad and edge, f"어긋난 칸 {bad} · 경계 {edge} · 막힌 수 {len(got)}/{len(cases)}")


# ── T30 가문 지도자 — 보유 국적 나라 자리 · 가문 몫 3년 누적(2026-12-20 (다)) ──────────────────────────────
def t30():
    def waiter(c, nat1, nat2, rep, age, year):
        fid = add_member(c, "F", year - age, nat1, nat2, mtype="none")
        c.execute("UPDATE family_members SET career_status='coach_wait', rep_nat=? WHERE id=?", (rep, fid))
        return fid
    year = 2040
    # ① 보유 국적: 대표 국적 한국 + 일본 국적 보유 → 일본 자리에 들어감 · 일본 자리에서는 대표 국적 일본인 사람 먼저
    c = new_db(30)
    a = waiter(c, "대한민국", "일본", "대한민국", 40, year)          # 나이 많음, 대표 한국
    b = waiter(c, "일본", "대한민국", "일본", 30, year)              # 젊음, 대표 일본
    d = waiter(c, "대한민국", None, "대한민국", 41, year)            # 일본 국적 없음
    F.coach_cap_reset(year)
    taken = set()
    got = []
    for _ in range(6):
        m = F.take_assistant_coach(c, "일본", year, taken)
        if m is not None:
            taken.add(m["id"]); got.append(m["id"])
    kr = F.take_assistant_coach(c, "대한민국", year, taken)
    kr2 = F.take_assistant_coach(c, "대한민국", year, taken)
    ok1 = got == [b, a] and d not in got and (kr is None and kr2 is not None and kr2["id"] == d)
    # ② 3년 누적: 자리 1개뿐인 나라 — 예전 규칙이면 영원히 0명, 지금은 몇 해에 한 번
    c = new_db(31)
    for i in range(30):
        waiter(c, "괌", None, "괌", 30, year)
    yrs_got = []
    for y in range(year, year + 12):
        F.coach_cap_reset(y)
        if F.take_youth_coach(c, "괌", y, set()) is not None:
            yrs_got.append(y)
    ok2 = len(yrs_got) == 4 and all(F.coach_quota_block_start(y) + 1 == y for y in yrs_got)   # 3년 묶음마다 둘째 해 1명
    # ③ 어느 3년 창을 잘라도 가문 ≤ 자리 × 0.5(내림) — 해마다 자리 수가 들쭉날쭉해도
    c = new_db(32)
    for i in range(400):
        waiter(c, "대한민국", None, "대한민국", 27, year + 12)        # 40년 내내 나이 범위 안에 있게 해마다 새 대기자
    for i in range(400):
        waiter(c, "대한민국", None, "대한민국", 27, year + 30)
    rng = random.Random(30)
    hist = []
    for y in range(year, year + 40):
        F.coach_cap_reset(y)
        k = rng.choice([0, 0, 1, 1, 2, 3, 5, 8])
        n = 0
        for _ in range(k):
            if rng.random() < 0.3:
                F.count_coach_slot("대한민국", y, c)               # 가문이 못 받는 자리(대표팀 수석)도 합계에
            elif F.take_youth_coach(c, "대한민국", y, set()) is not None:
                n += 1
        if k:
            hist.append((k, n))
        else:
            hist.append((0, 0))
    # 3년 묶음(연도 // 3)마다: 묶음 합계 ≤ 묶음 자리 × 0.5(내림), 묶음 안 매 해까지의 누적도 마찬가지
    viol = []
    for i, y in enumerate(range(year, year + 40)):
        b0 = F.coach_quota_block_start(y) - year
        part = hist[max(0, b0):i + 1]
        if sum(h[1] for h in part) > int(sum(h[0] for h in part) * 0.5):
            viol.append(y)
    used = sum(h[1] for h in hist) / max(1, sum(h[0] for h in hist))
    ok3 = not viol and 0.30 <= used <= 0.5          # 자리 30%는 가문이 못 받는 대표팀 수석이라 50%까지 다 차지 않음
    # ④ 같은 연도를 다시 처리해도 같은 결과(그해 기록을 지우고 처음부터) · 맞는 대기자가 없으면 몫을 쓰지 않음
    c = new_db(33)
    for i in range(5):
        waiter(c, "독일", None, "독일", 30, year)
    def one_year(y):
        F.coach_cap_reset(y)
        return [F.take_youth_coach(c, "독일", y, set()) is not None for _ in range(3)]
    r1 = one_year(year); r1b = one_year(year)
    row = c.execute("SELECT seats, taken FROM family_coach_quota WHERE year=? AND nat='독일'", (year,)).fetchone()
    c2 = new_db(34)
    F.coach_cap_reset(year)
    none_fit = [F.take_youth_coach(c2, "독일", year, set()) for _ in range(4)]
    row2 = c2.execute("SELECT seats, taken FROM family_coach_quota WHERE year=? AND nat='독일'", (year,)).fetchone()
    ok4 = r1 == r1b and tuple(row) == (3, sum(r1)) and all(x is None for x in none_fit) and tuple(row2) == (4, 0)
    check("T30 가문 지도자 — 보유 국적 나라 자리(대표 국적 먼저·한 사람 한 자리) · 몫 3년 묶음 누적(작은 나라도 기회·어느 묶음도 50% 이하)",
          ok1 and ok2 and ok3 and ok4,
          f"① 일본 자리 순서 {got} (기대 {[b, a]}) · 한국 자리 {kr and kr['id']},{kr2 and kr2['id']} / "
          f"② 1자리 나라 12년 {yrs_got} / ③ 위반 {viol[:3]} · 사용 비율 {used:.2f} / ④ 재처리 같음 {r1 == r1b} 기록 {tuple(row)} · "
          f"대기자 없을 때 {tuple(row2)}")


# ── T31 이중국적 물려받기 — 조지아+튀르키예 부모 × 조지아 배우자 → 아이 조지아+튀르키예(2026-12-20) ─────────────
def t31():
    c = new_db(31)
    c.executemany("INSERT INTO countries(name, continent) VALUES(?,?)", [("조지아", "유럽"), ("튀르키예", "유럽")])
    par = add_member(c, "M", 2000, "조지아", "튀르키예")
    c.execute("UPDATE family_members SET spouse_nat='조지아' WHERE id=?", (par,))
    m = F._row(c, "SELECT * FROM family_members WHERE id=?", (par,))
    got = {F._child_nats(c, m, random.Random(i)) for i in range(200)}
    ok1 = got == {("조지아", "튀르키예")}                          # 항상 둘 다 · 혈통이 겹치는 조지아가 첫 국적
    # 부모 국적 둘 + 다른 나라 배우자 → 합쳐 3개: 가문 쪽 1개(무작위) + 배우자
    c.execute("UPDATE family_members SET spouse_nat='일본' WHERE id=?", (par,))
    m3 = F._row(c, "SELECT * FROM family_members WHERE id=?", (par,))
    got3 = {F._child_nats(c, m3, random.Random(i)) for i in range(200)}
    ok2 = got3 == {("조지아", "일본"), ("튀르키예", "일본")}
    # 한 국적 부모 × 다른 국적 배우자 → 둘 다(예전과 같음), 같은 국적 → 1개
    one = add_member(c, "M", 2000, "대한민국")
    c.execute("UPDATE family_members SET spouse_nat='일본' WHERE id=?", (one,))
    g1 = F._child_nats(c, F._row(c, "SELECT * FROM family_members WHERE id=?", (one,)), random.Random(1))
    c.execute("UPDATE family_members SET spouse_nat='대한민국' WHERE id=?", (one,))
    g2 = F._child_nats(c, F._row(c, "SELECT * FROM family_members WHERE id=?", (one,)), random.Random(1))
    ok3 = g1 == ("대한민국", "일본") and g2 == ("대한민국", None)
    # 기존 세이브: 조지아만 받은 손자 → 튀르키예 채움(한 번), 3개 합인 경우는 그대로
    c.execute("UPDATE family_members SET spouse_nat='조지아' WHERE id=?", (par,))
    kid = add_member(c, "M", 2025, "조지아", parent=par, gen=2)
    par2 = add_member(c, "M", 2000, "조지아", "튀르키예")
    c.execute("UPDATE family_members SET spouse_nat='일본' WHERE id=?", (par2,))
    kid2 = add_member(c, "M", 2025, "조지아", parent=par2, gen=2)
    s0 = random.getstate()
    n1 = F.migrate_child_nats(c); n2 = F.migrate_child_nats(c)
    k1 = F._row(c, "SELECT nat1, nat2 FROM family_members WHERE id=?", (kid,))
    k2 = F._row(c, "SELECT nat1, nat2 FROM family_members WHERE id=?", (kid2,))
    ok4 = (n1 == 1 and n2 == 0 and (k1["nat1"], k1["nat2"]) == ("조지아", "튀르키예") and k2["nat2"] is None
           and random.getstate() == s0)
    check("T31 이중국적 물려받기 — 부모 둘 국적 합 2개 이하면 전부(혈통 겹치는 나라가 첫 국적) · 3개면 가문 1 + 배우자 · "
          "기존 세이브 빠진 국적 채움(한 번)", ok1 and ok2 and ok3 and ok4,
          f"조지아+튀르키예×조지아 {sorted(got)} · ×일본 {sorted(got3)} · 한국×일본 {g1} · 한국×한국 {g2} · "
          f"기존 세이브 채움 {n1}→{n2}, 손자 {(k1['nat1'], k1['nat2'])}, 3개 합 손자 {(k2['nat1'], k2['nat2'])}")


# ── T32 국가대표 국적 고르기 — 점수 비율 추첨(2026-12-20) ─────────────────────────────────────────────────
def t32():
    def db():
        c = new_db(32)
        c.executemany("INSERT INTO countries(name, continent) VALUES(?,?)", [("조지아", "유럽"), ("튀르키예", "유럽")])
        c.execute("CREATE TABLE ai_players(id INTEGER PRIMARY KEY, nationality TEXT, ovr INTEGER, team_id INTEGER)")
        rows = [("조지아", 74 - i) for i in range(30)] + [("튀르키예", 85 - i) for i in range(30)]
        c.executemany("INSERT INTO ai_players(nationality, ovr) VALUES(?,?)", rows)   # 조지아 상위11 평균 69·23번째 52
        return c                                                                       # 튀르키예 상위11 평균 80·23번째 63
    def kid(c, par_nat1, par_nat2, spouse, k1, k2, res, user_rep=None):
        par = add_member(c, "M", 1990, par_nat1, par_nat2)
        c.execute("UPDATE family_members SET spouse_nat=? WHERE id=?", (spouse, par))
        k = add_member(c, "M", 2020, k1, k2, parent=par, gen=2)
        c.execute("UPDATE family_members SET res_country=?, res_src='fixed', rep_nat=?, rep_nat_user=? WHERE id=?",
                  (res, user_rep, 1 if user_rep else 0, k))
        return F._row(c, "SELECT * FROM family_members WHERE id=?", (k,))
    c = db()
    sc = lambda m, team=None, pot=None: {n: v[1] for n, v in F.nt_nat_scores(c, m, team, pot).items()}
    # 1·2 혈통: 부모 둘 다 조지아 → +2 / 부모가 조지아·튀르키예 → 각 +1
    a = sc(kid(c, "조지아", None, "조지아", "조지아", "튀르키예", "조지아"))
    b = sc(kid(c, "조지아", None, "튀르키예", "조지아", "튀르키예", "조지아"))
    ok12 = a["조지아"].get("parent") == 2 and "parent" not in a["튀르키예"] \
        and b["조지아"].get("parent") == 1 and b["튀르키예"].get("parent") == 1
    # 3 유스팀 나라 ≠ 사는 나라
    m3 = kid(c, "조지아", "튀르키예", "조지아", "조지아", "튀르키예", "조지아")
    s3 = sc(m3, team="튀르키예")
    ok3 = s3["튀르키예"].get("team") == 3 and "res" not in s3["튀르키예"] and s3["조지아"].get("res") == 2 \
        and "team" not in s3["조지아"]
    # 직접 고른 국적 +5는 사용자가 고른 경우만(자동 대표 국적은 0)
    mu = kid(c, "조지아", "튀르키예", "조지아", "조지아", "튀르키예", "조지아", user_rep="튀르키예")
    ma = dict(mu, rep_nat_user=0)
    ok_user = sc(mu)["튀르키예"].get("user") == 5 and "user" not in sc(ma)["튀르키예"]
    # 경쟁력(잠재력): 85 → 강한 튀르키예 주전급 +2 · 약한 조지아 뽑힐 만함 +1 / 65 → 조지아 +1만 / 50 → 없음
    c85, c65, c50 = sc(m3, pot=85), sc(m3, pot=65), sc(m3, pot=50)
    ok_cmp = (c85["튀르키예"].get("strong") == 2 and c85["조지아"].get("weak") == 1
              and "strong" not in c65["튀르키예"] and c65["조지아"].get("weak") == 1
              and not any(k in c50[n] for n in c50 for k in ("strong", "weak")))
    # 4 보유 국적 하나 → 무조건 그 나라
    s0 = random.getstate()
    one = [F.pick_nt_nationality(c, kid(c, "조지아", None, "조지아", "조지아", None, "튀르키예"), 77 + i,
                                 team_country="튀르키예", pot=90, year=2036) for i in range(50)]
    ok4 = set(one) == {"조지아"}
    # 5 점수 비율 = 선택 비율 — 조지아에서 자람(조지아 유스·조지아 거주, 부모 조지아2·튀르키예1) vs 튀르키예에서 자람
    def rate(team, res, n=4000):
        got = 0
        exp = None
        for i in range(n):
            m = kid(c, "조지아", "튀르키예", "조지아", "조지아", "튀르키예", res)
            if exp is None:
                v = F.nt_nat_scores(c, m, team, None)
                exp = v["조지아"][0] / (v["조지아"][0] + v["튀르키예"][0])
            got += F.pick_nt_nationality(c, m, 5000 + i, team_country=team, year=2036) == "조지아"
        return got / n, exp
    geo, geo_e = rate("조지아", "조지아")
    tur, tur_e = rate("튀르키예", "튀르키예")
    ok5 = abs(geo - geo_e) < 0.025 and abs(tur - tur_e) < 0.025 and geo > 0.8 and tur < 0.35
    # 6 게임 전역 난수 무소비
    ok6 = random.getstate() == s0
    # 7 한 번 정하면 재추첨 없음(점수가 바뀌어도 처음 나라)
    m7 = kid(c, "조지아", "튀르키예", "조지아", "조지아", "튀르키예", "조지아")
    first = F.pick_nt_nationality(c, m7, 4242, team_country="조지아", year=2036)
    c.execute("UPDATE family_members SET res_country='튀르키예', rep_nat='튀르키예', rep_nat_user=1 WHERE id=?", (m7["id"],))
    m7b = F._row(c, "SELECT * FROM family_members WHERE id=?", (m7["id"],))
    again = [F.pick_nt_nationality(c, m7b, 9999 + i, team_country="튀르키예", pot=90, year=2037) for i in range(20)]
    ok7 = set(again) == {first}
    check("T32 국가대표 국적 — 혈통(부모별 +1)·팀 나라 +3·사는 나라 +2·직접 고름 +5(사용자만)·경쟁력(잠재력, 나라별)·"
          "보유 1개면 그 나라·점수 비율대로·전역 난수 무소비·한 번 정하면 그대로",
          ok12 and ok3 and ok_user and ok_cmp and ok4 and ok5 and ok6 and ok7,
          f"혈통 같음 {a['조지아']}/다름 {b['조지아']},{b['튀르키예']} · 팀≠거주 {s3} · 사용자 {ok_user} · "
          f"잠재력85 {c85} · 65 {c65} · 보유1 {ok4} · 조지아에서 자람 → 조지아 {geo:.3f}(기대 {geo_e:.3f}) · "
          f"튀르키예에서 자람 → 조지아 {tur:.3f}(기대 {tur_e:.3f}) · 전역 난수 {ok6} · 재추첨 없음 {ok7}")


# ── T33 DNA 기준 = 보정 후 한계((나-1)안) · 눈금 117까지 연장 ───────────────────────────────────────────
def t33():
    from game_engine import stat_break_cap
    from database import WEIGHTS
    from constants import BODY_TYPE_NAMES, BODY_TYPE_WEIGHTS_BY_POS
    def ref(pos, tc):                                # 정의대로 다시 계산: 체형 확률 가중 평균(체형별 반올림 없음)
        w = WEIGHTS[pos]; bw = BODY_TYPE_WEIGHTS_BY_POS[pos]
        per = [sum(stat_break_cap(pos, b, s, tc) * x for s, x in w.items()) / sum(w.values()) for b in BODY_TYPE_NAMES]
        return int(round(sum(v * pb for v, pb in zip(per, bw)) / sum(bw)))
    bad = [(p, tc) for p in WEIGHTS for tc in range(28, 106) if F.dna_cap(p, tc) != ref(p, tc)]      # ①
    exp_off = {"GK": 7, "CB": 5, "LB": 4, "RB": 4, "CDM": 5, "CM": 5, "CAM": 6, "LW": 6, "RW": 6, "CF": 4, "ST": 5}
    off = {p: F.dna_cap(p, 92) - 92 for p in WEIGHTS}
    ok_off = off == exp_off and F.dna_cap(None, 92) == F.dna_cap("CM", 92) == F.dna_cap("XX", 92)       # ②
    # ③ 눈금: 105 이하 그대로(105 = 4.41), 106~117 같은 절반 기울기로 계속, 117 위는 117
    half = F.TAIL_SLOPE * F.TAIL_ABOVE99_RATIO
    steps = [F.talent_cap_to_z(v + 1) - F.talent_cap_to_z(v) for v in range(99, 117)]
    ok_scale = (abs(F.talent_cap_to_z(105) - 4.41) < 0.01 and all(abs(d - half) < 1e-9 for d in steps)
                and abs(F.talent_cap_to_z(111) - 5.0) < 0.01 and F.talent_cap_to_z(130) == F.talent_cap_to_z(117)
                and F.dna_cap("GK", 105) <= F.CAP_MAX)
    # ④ 새 게임 뿌리: 처음 재능 92 CM → DNA 97, z = 눈금(97); 출산 페널티로 재능이 내려가도 그대로(T15)
    c = player_db(cap=92)
    r = F._row(c, "SELECT * FROM family_members WHERE is_player=1")
    ok_root = r["initial_dna_cap"] == 97 and abs(r["football_z"] - F.talent_cap_to_z(97)) < 1e-12
    # ⑤ 자녀 잠재력(계산값) — 지금(재능 그대로) 대비 상승폭 기록
    def ana(z, p):
        return (1 - F._ND.cdf((F._ND.inv_cdf(F.POT_CDF[p - 2]) - F.FOOT_B * z) / F.FOOT_NOISE)) * 100
    tbl = []
    for tc in (90, 92, 99, 105):
        lo, hi = F.dna_cap("CF", tc), F.dna_cap("GK", tc)
        tbl.append(f"{tc}: 90+ {ana(F.talent_cap_to_z(tc), 90):.1f}% → CF {ana(F.talent_cap_to_z(lo), 90):.1f}%"
                   f" ~ GK {ana(F.talent_cap_to_z(hi), 90):.1f}%")
    check("T33 DNA 기준 = 포지션 가중 평균 보정 후 한계(체형 확률 평균)·포지션 보정 +4~+7·눈금 117까지 절반 기울기·새 게임 고정",
          not bad and ok_off and ok_scale and ok_root,
          f"정의 불일치 {bad[:5]} · 보정 {off} · 눈금 105 {F.talent_cap_to_z(105):.3f} 111 {F.talent_cap_to_z(111):.3f} "
          f"117 {F.talent_cap_to_z(117):.3f} · 뿌리 92 CM → {r['initial_dna_cap']} · " + " / ".join(tbl))


def main():
    for t in (t1, t2, t3, t4, t5, t6, t7, t8, t9, t10, t11, t12, t13, t15, t16, t17, t18, t19, t20, t21, t22, t23, t24, t25,
              t26, t27, t28, t29, t30, t31, t32, t33, t34):
        t()
    for name, ok, d in RESULTS:
        print(("통과 " if ok else "실패 ") + name + (f"  — {d}" if d else ""))
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} 통과")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())