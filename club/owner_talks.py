# -*- coding: utf-8 -*-
"""owner_talks.py — 구단주가 뽑는 감독·유스 감독 후보의 희망 조건과 협상, 은퇴를 앞둔 선수 후보, 가족 후보.
[2026-12-22 신설 — 구단 운영 3-1 보완, 신민용 확정]

[희망 조건] 후보마다 희망 연봉과 희망 계약 기간이 있다(사람·팀·연도마다 고정). 희망 연봉은 감독 연봉 식(manager_salary) 그대로,
  B군 감독은 새 기준(owner_staff.b_floor)과 비교해 높은 쪽, 유스 감독은 owner_staff.coach_salary.
[협상] 연봉과 기간을 따로 협상한다. 기회(1~5번)와 회당 성공률은 선수 협상과 같은 함수(game_engine.roll_negotiation_attempts ·
  negotiation_success_prob)에 '받아들일 의향'(willingness)을 넣은 값 — 팀 수준보다 좋거나 능력 자체가 높은 사람일수록 낮다.
    · 연봉: 성공 한 번에 2~5%씩 내려가고 희망 연봉의 80%가 바닥이다(기회가 남아도 더 안 내려간다). 실패해도 결렬되지 않는다.
    · 기간: 성공 한 번에 1년씩 원하는 쪽으로. 마지막 기회에 실패하면 결렬 — 그해에는 그 사람을 데려올 수 없다.
  협상을 한 번이라도 하면 그때의 희망 조건과 남은 기회를 저장한다(club_staff_talks) — 창을 닫았다 열거나 저장했다 불러와도 그대로고,
  성패는 사람·회차마다 고정 난수라 다시 불러와서 결과를 바꿀 수도 없다.
[은퇴를 앞둔 선수] 34세가 되는 현역 선수마다 연말 은퇴 추첨과 같은 식의 확률(retire_prob)로 한 번 따로 추첨해 걸린 사람만 보여준다.
  이 추첨은 고정 난수(전역 난수를 쓰지 않음)이고 아무것도 저장하지 않는다 — 보기만 해서는 세계가 바뀌지 않는다. 계약한 선수만 연말
  은퇴 추첨에서 확률 1이 되고(signed_players — ai_lifecycle._retire_and_replace), 나머지는 원래 추첨 그대로다.
[가족] 선수로 뛰지 않고 지도자로 재직 중이 아닌 자식·손자. 유스 감독은 22세부터 경력 없이, B군 감독은 지도자 경력 3시즌, 1군 감독은
  30세와 지도자 경력 5시즌부터. 전력 60 이하 구단은 경력을 안 본다(나이는 그대로). 능력이 모자라면 안 되는 것은 다른 후보와 같고,
  구단보다 높은 것은 괜찮다(owner_manager.fit_only). 후보가 아닌 어른 가족은 이유를 알려 준다(family_notes).
  지도자 경력이 있으면 그 능력, 없으면 지휘 재능 백분위를 지금 그 직책 사람들의 능력 분포에 대 본 값(감독은 30세 전 한 살당 −1).
[코드] 아직 사람 행이 없는 신인도 MG 코드로 보여준다 — 다음에 쓸 번호를 표(club_staff_codes)에 맡아 두고, 뽑히면 그 번호로 등록한다.
  감독 표는 건드리지 않으므로 보기만 해서는 세계가 바뀌지 않는다. 그사이 그 번호를 다른 사람이 쓰면 새 번호로 바뀐다."""
import json
import math
import random
import sqlite3
import zlib

import constants as C

DDL = (
    """CREATE TABLE IF NOT EXISTS club_staff_talks(
        team_id INTEGER, seat TEXT, year INTEGER, cand TEXT, ask_salary INTEGER, ask_years INTEGER, willing REAL,
        salary INTEGER, years INTEGER, sal_used INTEGER DEFAULT 0, yrs_used INTEGER DEFAULT 0, broken INTEGER DEFAULT 0,
        PRIMARY KEY(team_id, seat, year, cand))""",
    """CREATE TABLE IF NOT EXISTS club_staff_codes(
        team_id INTEGER, seat TEXT, year INTEGER, tag TEXT, manager_id INTEGER, PRIMARY KEY(team_id, seat, year, tag))""",
)
TABLES = ("club_staff_talks", "club_staff_codes")

FLOOR = 0.80                              # 연봉 협상 바닥(희망 연봉 대비)
YEARS_WEIGHTS = ((1, 10), (2, 30), (3, 35), (4, 17), (5, 8))      # 희망 계약 기간(년, 가중치)
OLD_AGE, OLD_MAX_YEARS = 62, 2            # 이 나이부터는 길어야 2년
FAMILY_YEARS_P = 0.85                      # [2026-12-23 신민용 요청] 가족은 계약 기간 협상 성공률이 이 값 아래로 내려가지 않는다
W_BASE, W_EDGE = 0.55, 0.06               # 받아들일 의향 = 0.55 − 0.06 × 우위 + 자리 상승 + 무직 기간
ABS_FROM, ABS_K = 75, 0.5                 # 능력 자체의 우위 = (능력 − 75) × 0.5
RETIRE_FROM_WEEK = 28                     # 은퇴를 앞둔 선수는 하반기부터
RETIRE_MIN_AGE = 34                       # 시즌이 끝난 뒤 나이
# [2026-12-22 신민용 확정] 가족은 유스 감독부터 — 유스 22세·경력 불필요, B군은 지도자 경력 3시즌, 1군은 5시즌·30세.
FAMILY_MIN_AGE = {"youth": 22, "b": 24, "first": 30}
FAMILY_MIN_SEASONS = {"youth": 0, "b": 3, "first": 5}
# [2026-12-24 신민용 확정] 전력이 이 값 이하인 구단은 가족의 지도자 경력을 안 본다(나이 조건은 그대로) — 유스팀이 없는 약한 구단에서는
# 가족이 경력을 쌓기 시작할 자리가 없었다. 능력이 구단보다 높은 것도 가족은 탈락 사유가 아니다(owner_manager.fit_only).
FAMILY_FREE_POWER = 60
FAMILY_NOTE_AGE = 18                      # 교체 창에서 "왜 후보가 아닌지"를 알려 주는 나이
WHY_PLAYING, WHY_WORKING = "아직 선수로 뛰는 중", "다른 자리에서 일하는 중"
FAMILY_EXP_AGE = 30                       # 경력 없는 가족 감독 — 이 나이 전 한 살당 능력 −1


def create_tables(c):
    for s in DDL:
        c.execute(s)


def _rng(tag, *key):
    from database import get_world_salt
    return random.Random(zlib.crc32(f"{tag}:{get_world_salt()}:{':'.join(str(k) for k in key)}".encode("utf-8")))


# ════════════════════════════════════════════════════════════════
# MG 코드 — 번호 맡아 두기
# ════════════════════════════════════════════════════════════════
def reserve_id(conn, team_id, seat, year, tag):
    """이 후보가 뽑히면 쓸 managers.id. 커밋하지 않는다(부른 쪽이)."""
    r = conn.execute("SELECT manager_id FROM club_staff_codes WHERE team_id=? AND seat=? AND year=? AND tag=?",
                     (team_id, seat, year, tag)).fetchone()
    if r and not conn.execute("SELECT 1 FROM managers WHERE id=?", (r[0],)).fetchone():
        return int(r[0])
    conn.execute("DELETE FROM club_staff_codes WHERE year<?", (year,))
    hi = max(int(conn.execute(q).fetchone()[0] or 0) for q in
             ("SELECT MAX(id) FROM managers", "SELECT MAX(manager_id) FROM club_staff_codes"))
    conn.execute("INSERT OR REPLACE INTO club_staff_codes(team_id, seat, year, tag, manager_id) VALUES(?,?,?,?,?)",
                 (team_id, seat, year, tag, hi + 1))
    return hi + 1


def code(mid):
    from constants import ai_manager_code
    return ai_manager_code(mid)


def insert_manager(c, row, mid=None):
    """감독 행 하나 — 맡아 둔 번호(mid)가 비어 있으면 그 번호로. 반환: managers.id"""
    from database import MANAGER_INSERT_SQL, assign_manager_codes
    c.execute(MANAGER_INSERT_SQL, tuple(row))
    new = int(c.execute("SELECT last_insert_rowid()").fetchone()[0])
    if mid and mid != new and not c.execute("SELECT 1 FROM managers WHERE id=?", (mid,)).fetchone():
        c.execute("UPDATE managers SET id=? WHERE id=?", (mid, new))
        new = int(mid)
    assign_manager_codes(c)
    return new


# ════════════════════════════════════════════════════════════════
# 희망 조건과 협상
# ════════════════════════════════════════════════════════════════
def willingness(ability, expected, level=0.0, recent_level=None, jobless=0):
    """받아들일 의향(0.03~0.95). expected = 이 자리의 기대 능력. 우위 = 기대보다 높은 만큼과 능력 자체의 높이 중 큰 쪽."""
    edge = max(float(ability or 0) - float(expected), (float(ability or 0) - ABS_FROM) * ABS_K)
    up = max(-30.0, min(30.0, float(level) - float(recent_level))) if recent_level else 0.0
    return max(C.APPLY_PROB_FLOOR, min(C.APPLY_PROB_CEIL,
                                       W_BASE - W_EDGE * edge + 0.005 * up + 0.05 * min(3, max(0, int(jobless or 0)))))


def _ask_years(team_id, seat, year, cand, age):
    n = _rng("ask_years", team_id, seat, year, cand).choices([y for y, _w in YEARS_WEIGHTS], [w for _y, w in YEARS_WEIGHTS])[0]
    return min(n, OLD_MAX_YEARS) if (age or 0) >= OLD_AGE else n


def _chances(team_id, seat, year, cand, willing):
    """(연봉, 기간) 협상 기회 — 후보마다 고정."""
    from game_engine import roll_negotiation_attempts
    g = _rng("talk_n", team_id, seat, year, cand)
    return roll_negotiation_attempts(willing, g), roll_negotiation_attempts(willing, g)


def terms(conn, team_id, seat, year, cand, ask_salary, age, willing, family=False):
    """지금 협상 상태 — 저장된 것이 있으면 그것, 없으면 희망 조건 그대로. 읽기 전용. family: 가족이면 기간 협상이 잘 된다."""
    r = conn.execute("""SELECT ask_salary, ask_years, willing, salary, years, sal_used, yrs_used, broken FROM club_staff_talks
                        WHERE team_id=? AND seat=? AND year=? AND cand=?""", (team_id, seat, year, cand)).fetchone()
    if r:
        t = dict(zip(("ask_salary", "ask_years", "willing", "salary", "years", "sal_used", "yrs_used", "broken"), r))
    else:
        n = _ask_years(team_id, seat, year, cand, age)
        t = {"ask_salary": int(ask_salary), "ask_years": n, "willing": float(willing), "salary": int(ask_salary), "years": n,
             "sal_used": 0, "yrs_used": 0, "broken": 0}
    a, b = _chances(team_id, seat, year, cand, t["willing"])
    t.update(cand=cand, family=bool(family), floor=max(1, math.ceil(t["ask_salary"] * FLOOR)), sal_left=max(0, a - t["sal_used"]),
             yrs_left=max(0, b - t["yrs_used"]), broken=bool(t["broken"]))
    return t


def salary_chance(t):
    """지금 연봉 협상 한 번의 성공률 — 바닥에 가까울수록 낮다(선수 협상의 시장 격차 배율과 같은 폭)."""
    from game_engine import negotiation_success_prob
    if t["broken"] or not t["sal_left"] or t["salary"] <= t["floor"]:
        return 0.0
    span = max(1, t["ask_salary"] - t["floor"])
    return negotiation_success_prob(t["willing"]) * (1.0 - (1.0 - C.SALARY_NEG_GAP_MIN_FACTOR)
                                                     * min(1.0, (t["ask_salary"] - t["salary"]) / span))


def years_chance(t):
    from game_engine import negotiation_success_prob
    p = 0.0 if t["broken"] or not t["yrs_left"] else negotiation_success_prob(t["willing"])
    return max(p, FAMILY_YEARS_P) if p and t.get("family") else p


def _save(conn, team_id, seat, year, t):
    conn.execute("""INSERT OR REPLACE INTO club_staff_talks(team_id, seat, year, cand, ask_salary, ask_years, willing, salary, years,
                    sal_used, yrs_used, broken) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (team_id, seat, year, t["cand"], t["ask_salary"], t["ask_years"], t["willing"], t["salary"], t["years"],
                  t["sal_used"], t["yrs_used"], int(t["broken"])))
    conn.commit()


def talk_salary(conn, team_id, seat, year, t):
    """연봉 협상 한 번 — t(terms)를 갱신해 저장한다. 반환 {"ok": 시도했나, "success", "reason"}"""
    from game_engine import roll_salary_raise_pct
    if t["broken"]:
        return {"ok": False, "reason": "협상이 결렬된 후보"}
    if t["salary"] <= t["floor"]:
        return {"ok": False, "reason": "더 내릴 수 없는 연봉"}
    if not t["sal_left"]:
        return {"ok": False, "reason": "남은 기회 없음"}
    p = salary_chance(t)
    t["sal_used"] += 1
    t["sal_left"] -= 1
    g = _rng("talk_sal", team_id, seat, year, t["cand"], t["sal_used"])
    pct = roll_salary_raise_pct(g)
    ok = g.random() < p
    if ok:
        t["salary"] = max(t["floor"], int(round(t["salary"] * (1 - pct / 100))))
    _save(conn, team_id, seat, year, t)
    return {"ok": True, "success": ok}


def talk_years(conn, team_id, seat, year, t, target):
    """기간 협상 한 번 — 성공하면 target 쪽으로 1년. 마지막 기회에 실패하면 결렬(broken)."""
    from club.owner_manager import CONTRACT_YEARS
    target = int(target)
    if t["broken"]:
        return {"ok": False, "reason": "협상이 결렬된 후보"}
    if not CONTRACT_YEARS[0] <= target <= CONTRACT_YEARS[1] or target == t["years"]:
        return {"ok": False, "reason": "지금과 다른 기간을 골라야 함"}
    if not t["yrs_left"]:
        return {"ok": False, "reason": "남은 기회 없음"}
    p = years_chance(t)
    t["yrs_used"] += 1
    t["yrs_left"] -= 1
    ok = _rng("talk_yrs", team_id, seat, year, t["cand"], t["yrs_used"]).random() < p
    if ok:
        t["years"] += 1 if target > t["years"] else -1
    elif not t["yrs_left"]:
        t["broken"] = True
    _save(conn, team_id, seat, year, t)
    return {"ok": True, "success": ok}


# ════════════════════════════════════════════════════════════════
# 은퇴를 앞둔 선수
# ════════════════════════════════════════════════════════════════
def signed_players(conn):
    """연도 전환의 첫 연결부(ai_lifecycle._retire_and_replace가 감독 시장보다 먼저 한 번 부른다). 감독 계약을 맺고 이번 시즌 뒤 은퇴하기로
    한 선수 id 집합 — 연말 은퇴 추첨이 확률 1로 본다. 없으면 빈 집합.
    [2026-12-23] 다음 해 부임하기로 한 유스 감독도 여기서 묶는다(owner_staff.hold_arrivals — 이어지는 감독·수석 시장이 데려가지 않게)."""
    from club.owner_staff import hold_arrivals
    hold_arrivals(conn)
    return _signed(conn)


def _signed(conn):
    try:
        return {int(r[0]) for r in conn.execute(
            "SELECT player_id FROM club_manager_orders WHERE status='pending' AND player_id IS NOT NULL")}
    except sqlite3.OperationalError:
        return set()


def _teams_info(conn, tids):
    """{팀 id: (나라 등급, 부수, 나라, 은퇴 구간, 그 나라 최대 부수)} — 은퇴 추첨의 team_info와 같은 값(군팀·유스팀 제외)."""
    import ai_lifecycle as AL
    from constants import get_country_league_grade
    from military_service import get_military_team_ids
    mil, out, deep = set(get_military_team_ids(conn)), {}, {}
    ids = [t for t in tids if t not in mil]
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        for t, cid, cn, tier in conn.execute(
                f"""SELECT t.id, cn.id, cn.name, t.current_tier FROM teams t JOIN leagues l ON l.id=t.league_id
                    JOIN countries cn ON cn.id=l.country_id WHERE t.id IN ({','.join('?' * len(part))})""", part).fetchall():
            if cid not in deep:
                deep[cid] = conn.execute("SELECT MAX(tier) FROM leagues WHERE country_id=?", (cid,)).fetchone()[0]
            g, tier = get_country_league_grade(cn), tier or 1
            out[int(t)] = (g, tier, cn, AL._retire_league_category(g, tier, deep[cid] or tier), deep[cid] or tier)
    return out


def _roles(conn, year, pids):
    """{선수 id: 팀 내 역할 순번} — 올해 기록이 있으면 올해, 아직이면 지난해(은퇴 추첨의 _load_role_index와 같은 규칙)."""
    import ai_lifecycle as AL
    for y in (year, year - 1):
        out = {}
        for i in range(0, len(pids), 500):
            part = pids[i:i + 500]
            for pid, role in conn.execute(f"SELECT player_id, role FROM hist.ai_player_position_history WHERE year=? AND "
                                          f"player_id IN ({','.join('?' * len(part))})", [y] + part):
                if role in AL._ROLE_INDEX:
                    out[int(pid)] = AL._ROLE_INDEX[role]
        if out:
            return out
    return {}


def retire_prob(pid, age, ovr, pos, info, role, family=False):
    """이번 시즌 뒤 은퇴할 확률 — ai_lifecycle._retire_and_replace가 30세 이상에게 쓰는 식과 같다. age = 시즌이 끝난 뒤 나이."""
    import ai_lifecycle as AL
    g, tier, cn, cat, deep = info
    p = AL._ai_retirement_probability(age, ovr, pos, category=cat,
                                      relative_mult=AL._relative_ovr_retire_mult(ovr, g, tier, cn, deep),
                                      career_finish_bonus=AL._career_finish_bonus(pid, age, g, tier), role_i=role)
    if age >= AL._SHORTFALL_RETIRE_AGE:
        gap = AL._league_shortfall(ovr, g, tier, cn)
        if gap > 0:
            p = min(1.0, p * AL._interp_pts(AL._SHORTFALL_RETIRE_PTS, gap))
    if family:
        from family.core import retire_mult
        p *= retire_mult(age)
    return p


def retiring_players(conn, nat, clk):
    """은퇴를 앞둔 이 나라 현역 선수 [{id, age(지금), ovr, position, prob}] — 하반기부터 연말까지. 임대·복무 중인 선수는 뺀다."""
    year, week, _d = clk
    if week < RETIRE_FROM_WEEK:
        return []
    from constants import MILITARY_STATUS_SERVING
    rows = conn.execute(
        """SELECT id, team_id, age, ovr, position FROM ai_players WHERE nationality=? AND age>=? AND team_id IS NOT NULL
             AND COALESCE(on_loan_from_team_id,0)=0 AND COALESCE(military_status,'')<>? AND COALESCE(military_retire_pending,0)=0
           ORDER BY ovr DESC, id""", (nat, RETIRE_MIN_AGE - 1, MILITARY_STATUS_SERVING)).fetchall()
    if not rows:
        return []
    info = _teams_info(conn, sorted({int(r[1]) for r in rows}))
    roles = _roles(conn, year, [int(r[0]) for r in rows])
    try:
        from family.core import family_player_ids
        fam = family_player_ids(conn)
    except Exception:
        fam = set()
    taken, out = _signed(conn), []
    for pid, tid, age, ovr, pos in rows:
        if int(tid) not in info or pid in taken:
            continue
        p = retire_prob(pid, int(age) + 1, ovr, pos, info[int(tid)], roles.get(pid), pid in fam)
        if _rng("retire_hint", year, pid).random() < p:
            out.append({"id": int(pid), "age": int(age), "ovr": ovr, "position": pos, "prob": p})
    return out


def player_spec(conn, team_id, p, nat, year, req):
    """그 선수가 감독이 될 때의 (감독 행, 능력, 잠재력) — 은퇴 선수 출신 신인과 같은 식, 사람·팀마다 고정."""
    from manager import manager_ability as MA
    from database import build_manager_row
    g = _rng("retire_mgr", year, team_id, p["id"])
    row = build_manager_row(g, nat, year, age_range=(p["age"], p["age"]))
    row = (row[0], row[1], year - p["age"], row[3], p["id"]) + tuple(row[5:])
    ab = MA._rookie_ability(g, req)
    return row, ab, MA._rookie_potential(g, ab, p["age"])


# ════════════════════════════════════════════════════════════════
# 가족
# ════════════════════════════════════════════════════════════════
_DIST = {"manager": """SELECT m.manager_ability FROM team_managers t JOIN managers m ON m.id=t.manager_id
                       WHERE t.end_year IS NULL AND COALESCE(t.job_kind,'club')='club' AND m.manager_ability>0""",
         "assistant": "SELECT assistant_ability FROM managers WHERE retired=0 AND status='assistant' AND assistant_ability>0",
         "youth": "SELECT assistant_ability FROM managers WHERE retired=0 AND status='youth' AND assistant_ability>0"}


def talent_ability(conn, kind, coach_z, pools=None):
    """지휘 재능 백분위를 지금 그 직책 사람들의 능력 분포에 대 본 값. pools: 여러 명을 볼 때 분포를 담아 두는 dict."""
    from statistics import NormalDist
    lst = pools.get(kind) if pools is not None else None
    if lst is None:
        lst = sorted(int(r[0]) for r in conn.execute(_DIST[kind]))
        if pools is not None:
            pools[kind] = lst
    return lst[min(len(lst) - 1, int(NormalDist().cdf(coach_z or 0.0) * len(lst)))] if lst else 50


def coach_seasons(conn, manager_id, clk):
    """지도자(감독·수석·유스·대표팀)로 끝까지 치른 시즌 수. 재임 표의 첫 시즌 = start_year + 1(연말 부임), 올해는 리그가 끝나야 센다."""
    from club.owner_staff import _over
    done, ys = clk[0] if _over(clk) else clk[0] - 1, set()
    for tbl in ("team_managers", "team_assistants", "youth_coach_links", "national_team_managers", "oly_team_managers"):
        try:
            for a, b in conn.execute(f"SELECT start_year, end_year FROM {tbl} WHERE manager_id=?", (manager_id,)):
                ys.update(range(int(a or 0) + 1, min(done, int(b) if b is not None else done) + 1))
        except sqlite3.OperationalError:
            pass
    return len(ys)


def family_barred(conn, manager_id, role, clk, power=None):
    """이 지도자가 가족인데 아직 그 자리(first/b/youth)의 나이·경력이 모자라면 True. 가족이 아니면 False. power: 그 구단 전력."""
    try:
        r = conn.execute("SELECT birth_year FROM family_members WHERE manager_id=? AND is_player=0", (manager_id,)).fetchone()
    except sqlite3.OperationalError:
        return False
    return bool(r) and (clk[0] - int(r[0]) < FAMILY_MIN_AGE[role] or
                        not _career_free(role, power) and coach_seasons(conn, manager_id, clk) < FAMILY_MIN_SEASONS[role])


def family_ids(conn):
    """(가족 선수 id 집합, 가족 지도자 id 집합) — 가족은 가족 줄로만 나오게 신인·무직·은퇴 예정 후보에서 뺀다."""
    try:
        rows = conn.execute("SELECT ai_player_id, manager_id FROM family_members WHERE is_player=0").fetchall()
    except sqlite3.OperationalError:
        return set(), set()
    return {int(r[0]) for r in rows if r[0]}, {int(r[1]) for r in rows if r[1]}


def _career_free(role, power):
    """이 자리는 가족의 지도자 경력을 안 보나 — 유스, 그리고 전력 FAMILY_FREE_POWER 이하 구단. power=None이면 모름(경력을 본다)."""
    return not FAMILY_MIN_SEASONS[role] or (power is not None and power <= FAMILY_FREE_POWER)


def _family_look(conn, role, clk, power, min_age):
    """min_age살부터의 자식·손자를 한 사람씩 본다 — [(가족 행, 후보 dict 또는 None, 후보가 아닌 이유)]. 읽기 전용."""
    year = clk[0]
    try:
        from family import core as F
        rows = F._rows(conn, "SELECT * FROM family_members WHERE is_player=0 AND ?-birth_year>=? ORDER BY birth_year, id", (year, min_age))
    except Exception:
        return []
    out, pools = [], {}                                 # pools: 직책별 능력 분포 — 가족이 많아도 한 번만 읽는다
    seat = {"first": "1군", "b": "B군", "youth": "유스"}[role]
    for m in rows:
        pid, mid = m.get("ai_player_id"), m.get("manager_id")
        age = year - int(m["birth_year"])
        if pid and conn.execute("SELECT 1 FROM ai_players WHERE id=?", (pid,)).fetchone():
            out.append((m, None, WHY_PLAYING))
            continue
        ab = pot = None
        if mid:
            r = conn.execute("""SELECT status, retired, COALESCE(manager_ability,0), COALESCE(manager_potential,0),
                                       COALESCE(assistant_ability,0) FROM managers WHERE id=?""", (mid,)).fetchone()
            if not r or r[1]:
                out.append((m, None, "지도자에서 은퇴함"))
                continue
            if r[0] not in ("free", "asst_free", "youth_free"):
                out.append((m, None, WHY_WORKING))      # 재직 중(현직 영입은 owner_manager._club_managers 등)
                continue
            ab, pot = (r[4], 0) if role == "youth" else (r[2], r[3])
        if age < FAMILY_MIN_AGE[role]:
            out.append((m, None, f"{seat} 감독은 {FAMILY_MIN_AGE[role]}세부터(지금 {age}세)"))
            continue
        if not _career_free(role, power):
            n = coach_seasons(conn, mid, clk) if mid else 0
            if n < FAMILY_MIN_SEASONS[role]:
                out.append((m, None, f"지도자 경력 {FAMILY_MIN_SEASONS[role]}시즌 필요(지금 {n}시즌) — 전력 {FAMILY_FREE_POWER} 넘는 구단의 {seat} 감독"))
                continue
        if not ab:
            kind = "youth" if role == "youth" else "manager"
            full = talent_ability(conn, kind, m.get("coach_z"), pools)
            ab = full if role == "youth" else max(C.MANAGER_ABILITY_MIN, full - max(0, FAMILY_EXP_AGE - age))
            pot = full
        out.append((m, {"fid": int(m["id"]), "manager_id": int(mid) if mid else None, "player_id": int(pid) if pid else None,
                        "name": F.display_name(m, conn), "nat": m.get("rep_nat") or m.get("nat1") or "", "age": age, "ability": int(ab),
                        "potential": int(max(ab, pot or 0)), "note": "지도자 경력" if mid else ("은퇴 선수" if pid else "경력 없음"),
                        "member": m}, None))
    return out


def family_candidates(conn, role, clk, power=None):
    """role: "first"/"b"/"youth". [{fid, manager_id(지도자 경력이 있으면), player_id(은퇴 선수면), name, nat, age, ability, potential,
    note, member}] 1군·B군은 지도자 경력이 있어야 한다(FAMILY_MIN_SEASONS) — 전력(power)이 FAMILY_FREE_POWER 이하면 없어도 된다."""
    return [f for _m, f, _why in _family_look(conn, role, clk, power, FAMILY_MIN_AGE[role]) if f]


def family_notes(conn, role, clk, power, cands, hard=False):
    """교체 창 안내 — 후보에 없는 어른 가족과 그 이유 [(이름, 이유)]. cands: 지금 창에 나온 후보. hard: 어려움(능력 숫자를 안 보인다)."""
    shown = {x["key"] for x in cands if x["source"] == "family"} | {x["key"] for x in cands if x["cand"].startswith("mgr:")}
    out = []
    for m, f, why in _family_look(conn, role, clk, power, FAMILY_NOTE_AGE):
        if (m.get("manager_id") or -int(m["id"])) in shown:
            continue
        if f:
            why = "이 자리를 맡기엔 능력이 모자람" + ("" if hard else f"(능력 {f['ability']})")
        from family import core as F
        busy = not f and why in (WHY_PLAYING, WHY_WORKING)
        out.append((busy, F.display_name(m, conn), why))
    return [x[1:] for x in sorted(out, key=lambda x: x[0])]      # 나이·경력·능력이 모자란 사람 먼저, 이미 다른 일을 하는 사람은 뒤에


def family_row(conn, f, team_id, year):
    """경력 없는 가족의 감독 행 — 성향은 사람마다 고정."""
    from database import build_manager_row
    row = build_manager_row(_rng("family_mgr", f["fid"]), f["nat"], year, age_range=(f["age"], f["age"]))
    return (row[0], row[1], int(f["member"]["birth_year"]), row[3], f["player_id"]) + tuple(row[5:])


def hire_family(c, f, team_id, year, mid, over):
    """가족을 지도자로 — 경력이 없으면 감독 행을 만들고 가족 표에 잇는다. 반환: managers.id(상태는 부른 쪽이 정한다)."""
    from family import core as F
    if f["manager_id"]:
        return f["manager_id"]
    z = f["member"].get("coach_z")
    ab = max(C.MANAGER_ABILITY_MIN, talent_ability(c, "manager", z) - max(0, FAMILY_EXP_AGE - f["age"]))
    new = insert_manager(c, family_row(c, f, team_id, year), mid)
    c.execute("UPDATE managers SET manager_ability=?, manager_potential=?, assistant_ability=? WHERE id=?",
              (ab, max(ab, talent_ability(c, "manager", z)), talent_ability(c, "assistant", z), new))
    if f["player_id"]:                                  # 은퇴 선수 출신 — 이름은 선수 이름 표가 원본이라 연결만 한다
        c.execute("UPDATE family_members SET manager_id=?, career_status='coach' WHERE id=?", (new, f["fid"]))
        F._event(c, year + 1 if over else year, 0, f["fid"], "coach_entry", str(new))
    else:
        F.link_new_coaches(c, year if over else year - 1, [(f["member"], new)])
    return new


# ════════════════════════════════════════════════════════════════
# 기록실에서 볼 것
# ════════════════════════════════════════════════════════════════
def manager_records(conn, mids):
    """{지도자 id: 기록실에서 열 곳} — 감독·수석·유스 감독 기록이 있으면 ("manager", id), 선수 시절만 있으면 ("player", 선수 id).
    아무 기록도 없으면 빠진다."""
    mids = [int(m) for m in mids]
    if not mids:
        return {}
    ph = ",".join("?" * len(mids))
    out = {int(r[0]): ("player", int(r[1])) for r in conn.execute(
        f"SELECT id, from_player_id FROM managers WHERE from_player_id IS NOT NULL AND id IN ({ph})", mids)}
    for tbl in ("team_managers", "team_assistants", "youth_coach_links", "national_team_managers", "oly_team_managers"):
        try:
            out.update({int(r[0]): ("manager", int(r[0])) for r in conn.execute(
                f"SELECT DISTINCT manager_id FROM {tbl} WHERE manager_id IN ({ph})", mids)})
        except sqlite3.OperationalError:
            pass
    return out


def dump_spec(spec):
    return json.dumps(spec, ensure_ascii=False)


def load_spec(text):
    row, ab, pot = json.loads(text)
    return tuple(row), ab, pot