# -*- coding: utf-8 -*-
"""owner_staff.py — 소유 구단 지도자의 연봉·계약·위약금, 수석코치 사단, 유스 감독 교체. [2026-12-22 신설 — 구단 운영 3-1단계, 신민용 확정]

확정 규칙
  · 소유 구단의 1군·B군 감독과 수석코치, 유스 감독 연봉을 해마다 한 번 낸다. 소유하지 않은 구단은 아무것도 만들지도 빼지도 않는다.
    [2026-12-23 신민용 확정] 이 연봉은 시즌 결산(club_finance — 선수 연봉·운영비·구단 수입)의 비용에 합쳐 한 번만 나간다. 그 전에 시작한
    시즌(club_staff_payroll.merged 0)만 예전처럼 감독·코치 연봉을 내 재산에서 따로 낸다.
  · 연봉 비율(그 구단 1군 감독 연봉 기준, [2026-12-22 신민용 요청으로 낮춤]): 수석 40% · B군 감독 25%(두 번째 산하팀(C팀)부터 12%) ·
    U-21 15% · U-18 12% · U-15 8%. B군·C팀 수석은 자기 감독 연봉의 33%. 능력 보정 = 그 직책의 기대 능력과의 차이 1점당 2%, 0.8~1.2배.
    B군 감독은 기존 연봉(자기 리그 기준)과 새 기준 중 높은 쪽. 유스 감독은 그 구단 B군·C팀 감독 중 가장 적은 연봉을 넘지 않는다.
    예전 비율로 맺은 계약은 다음 시즌부터(1주차에 켜면 이번 시즌부터) 새 비율만큼 줄인다 — 협상으로 깎은 만큼은 그대로 남는다.
  · 연봉은 계약 때 정하고 계약 기간 동안 고정한다. 승강하면 감독 연봉(manager_salary 승강 조정)과 같이 다음 시즌부터 다시 계산한다.
  · 수석코치는 감독 사단이다. 감독을 내보내면 함께 떠나고(각자 남은 계약만큼 위약금 합산), 잔류를 원하고 구단이 허용하면
    남는다(수석 위약금 없음). 감독을 원하는 수석만 승격 후보. 새 감독에게 데려올 수석이 없으면 무직 → 우리 유스 감독 → 신규.
  · 유스 감독은 언제나 바로 바꿀 수 있다. 후보의 희망 조건·협상·가족 후보는 owner_talks.py.
  · [2026-12-23 신민용 확정] U-18·U-21은 경력자 우선 — 무직 유스 감독 · 무직 수석코치 · 현직 유스 감독(_working_youth: 같은 나라,
    지금 자리 2년 이상, 지금보다 낮은 자리). 신인은 맞는 경력자가 5명이 안 될 때 5명까지만 채운다. U-15는 예전 규칙 그대로.
      우리 구단 아래 단계에서 올리는 것은 바로 되고(떠난 자리는 공석 — 고르지 않으면 연말에 저절로 채워진다), 다른 구단 현직은
      44~52주에 합의해 보상금(남은 계약 × 다음 시즌 연봉)을 내고 다음 해에 부임한다. 예약 = club_staff_contracts의 active 2
      (arrivals). 그 사람은 연말까지 지금 자리에 있고, 연도 전환의 감독·수석·유스 시장과 은퇴 추첨에서 빠진다: 전환이 시작될 때
      묶어 두고(hold_arrivals) 같은 전환의 youth_coach.offseason_pass가 맨 먼저 옮기며 푼다(seat_arrivals). 취소·변경은 없다.
      AI 구단 유스 감독은 계약 자료가 없어 계약 길이를 사람마다 1~3년으로 고정해 센다(_youth_until — 구단을 살 때 첫 계약과 같은 식).

[돈이 나가는 때 — 한 해 한 번]
  리그가 끝난 직후(300일이 지나 44주차로 넘어갈 때) 그 시즌 연봉을 한꺼번에 낸다(settle). 구단 매매는 1주·45~52주에만 되므로
  산 해·판 해에도 그 시즌을 운영한 구단주가 정확히 한 번 낸다. 구단·연도마다 club_staff_payroll 한 줄이고 due가 정해지면
  다시 계산하지 않는다 — 저장했다 불러오거나 창을 여러 번 열어도 두 번 나가지 않는다.
    · 승강 조정·재계약은 다음 시즌 연봉이라, 처리 순서와 관계없이 이번 시즌 지출은 이번 시즌 연봉으로 계산된다.
    · 시즌 중 바꾼 자리는 떠난 사람 (떠난 주 − 1)주분 + 새 사람 나머지 주분(43주 기준). 떠난 사람의 남은 주는 위약금에 들어간다.
    · 이 기능이 처음 켜진 주부터 센다 — 이미 구단을 가진 세이브를 시즌 중에 불러오면 그 주부터, 시즌이 끝난 뒤면 다음 시즌부터.
    · 재산이 모자라면 있는 만큼 내고 나머지는 미지급으로 남아 매주 먼저 빠진다. 결산 전의 미지급과 결산 미지급을 합쳐 오래된 해부터,
      그 구단 예산 → 내 재산 순으로 갚는다. 미지급이 있어도 감독·코치는 바꿀 수 있고(위약금은 그때 재산으로), 구단을 팔면 매각 대금에서 뺀다.

[저장] club_staff_contracts 코치(수석·유스 감독) 계약 — 감독 계약은 예전처럼 managers.contract_until·team_managers.salary_log.
       club_staff_pay 사람별 지급 줄 · club_staff_payroll 구단·연도별 합계. 금액은 천원.
[게임 영향] 연봉·계약은 경기·성장·시장이 읽지 않는다. 소유 구단이 없으면 전부 빈 결과이고 전역 난수를 쓰지 않는다."""
import json
import random
import sqlite3
import zlib

import constants as C
from constants import CLUB_SEASON_END_DAY

DDL = (
    """CREATE TABLE IF NOT EXISTS club_staff_contracts(
        id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER, team_id INTEGER, seat TEXT, manager_id INTEGER,
        sign_year INTEGER, until INTEGER, pay_log TEXT DEFAULT '', league_id INTEGER, active INTEGER DEFAULT 1)""",
    """CREATE TABLE IF NOT EXISTS club_staff_pay(
        id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER, team_id INTEGER, year INTEGER, seat TEXT,
        manager_id INTEGER, salary INTEGER, weeks INTEGER, to_week INTEGER, amount INTEGER)""",
    """CREATE TABLE IF NOT EXISTS club_staff_payroll(
        owner_id INTEGER, year INTEGER, from_week INTEGER, due INTEGER DEFAULT NULL, paid INTEGER DEFAULT 0,
        PRIMARY KEY(owner_id, year))""",
)
# pay_log: "적용 시작 시즌:연봉;…" — 그 시즌 이후로 적용되는 마지막 값이 그 시즌 연봉.
# club_staff_pay: 시즌 중 떠난 사람은 떠날 때, 나머지는 시즌 끝 정산 때 적는다. to_week = 그 사람이 일한 마지막 주.
TABLES = ("club_staff_contracts", "club_staff_pay", "club_staff_payroll")

RATE_ASSISTANT, RATE_B_ASSISTANT = 0.40, 0.33      # 1군 수석 / B군·C팀 수석(자기 감독 연봉 기준)
RATE_YOUTH = {"U-21": 0.15, "U-18": 0.12, "U-15": 0.08}
RATE_B = (0.25, 0.12)                    # 첫 B군, 그다음 산하팀(C팀 …)
B_FLAG = ("Q", "D")                     # salary_log 표시 — 새 기준으로 정한 연봉(첫 B군 / C팀). P·R·L은 승강 조정(manager_salary)
# 예전 비율(같은 날 앞 버전) — 그 비율로 맺은 계약을 한 번 줄일 때만 쓴다. B군 표시 "O" = 35%(C팀은 25%), "C" = C팀 10%.
OLD_RATE_YOUTH = {"U-21": 0.30, "U-18": 0.25, "U-15": 0.15}
OLD_RATE_B = {("O", 0): 0.35, ("O", 1): 0.25, ("C", 0): 0.35, ("C", 1): 0.10}
RATE_RULE = 2                            # club_staff_contracts.rule — 지금 비율로 정한 계약
ABILITY_STEP, ABILITY_LO, ABILITY_HI = 0.02, 0.8, 1.2
YOUTH_FIRST_YEARS = 3                    # 이미 있던·구단이 뽑은 유스 감독의 첫 계약: 1~3년(사람마다 고정)
HEAD_WISH = (0.25, 0.50)                 # 수석이 감독을 원할 확률 = 앞 + 뒤 × 자리 적합도(ASSISTANT_PROMO_FIT)
FREE_LIMIT, ROOKIES = 30, 3
YOUTH_ENOUGH = 5                         # U-18·U-21: 맞는 경력자가 이보다 적을 때만 신인으로 채운다
PENDING = 2                              # club_staff_contracts.active — 다음 해 부임이 예약된 유스 감독
# 연도 전환 동안만 쓰는 managers.status — 감독·수석·유스 시장, 은퇴 추첨, 감독 능력 성장이 모두 이미 빼는 값(database.NOT_ASSISTANT_SQL)
# 이라 다른 파일을 고치지 않고도 아무도 데려가지 못한다. retired는 0 그대로이고 같은 전환 안에서 'youth'로 돌아온다(화면에 안 보임).
YOUTH_HELD = "youth_retired"
YOUTH_SOURCE_KO = {"family": "가족", "own": "승격", "club": "현직", "free": "무직 유스", "asst": "무직 수석", "rookie": "신인"}   # 보여줄 순서
SEAT_ORDER = {"U21": 0, "ONE": 0, "U18": 1, "U15": 2}


def create_tables(c):
    for s in DDL:
        c.execute(s)
    if "rule" not in {r[1] for r in c.execute("PRAGMA table_info(club_staff_contracts)")}:
        c.execute("ALTER TABLE club_staff_contracts ADD COLUMN rule INTEGER DEFAULT 1")
    if "hire" not in {r[1] for r in c.execute("PRAGMA table_info(club_staff_contracts)")}:
        c.execute("ALTER TABLE club_staff_contracts ADD COLUMN hire TEXT DEFAULT NULL")       # 예약의 부가 정보(arrivals)
    from club import club_finance
    club_finance.create_columns(c)


def _rng(tag, *key):
    from database import get_world_salt
    return random.Random(zlib.crc32(f"{tag}:{get_world_salt()}:{':'.join(str(k) for k in key)}".encode("utf-8")))


def _owned(conn):
    from club import club_owner as CO
    return sorted(CO.owned_team_ids(conn, with_b=False))


def _over(clk):
    return clk[2] > CLUB_SEASON_END_DAY


def pay_year(clk):
    """지금 정하는 연봉이 적용되는 첫 시즌 — 시즌 중이면 올해, 리그가 끝난 뒤면 다음 해."""
    return clk[0] + 1 if _over(clk) else clk[0]


def _weeks():
    from club import owner_manager as OM
    return OM.SEASON_WEEKS


# ════════════════════════════════════════════════════════════════
# 자리와 연봉 계산
# ════════════════════════════════════════════════════════════════
def _open_manager(conn, team_id):
    r = conn.execute("""SELECT manager_id FROM team_managers WHERE team_id=? AND end_year IS NULL
                        AND COALESCE(job_kind,'club')='club' ORDER BY id DESC LIMIT 1""", (team_id,)).fetchone()
    return int(r[0]) if r else None


def _open_assistant(conn, team_id):
    """(manager id, 재임 id, 시작 연도) 또는 None."""
    try:
        r = conn.execute("""SELECT manager_id, id, start_year FROM team_assistants WHERE team_id=? AND end_year IS NULL
                            AND COALESCE(job_kind,'club')='club' ORDER BY id DESC LIMIT 1""", (team_id,)).fetchone()
    except sqlite3.OperationalError:
        return None
    return (int(r[0]), int(r[1]), int(r[2] or 0)) if r else None


def youth_seats(conn, owner):
    """이 구단 유스 감독 자리 — [{team_id(가상 유스팀), seat, title, manager_id 또는 None, link_id, first_year(맡은 첫 시즌)}]
    U-21 → U-15."""
    from youth import youth_coach as YC
    out = []
    try:
        vys = [int(r[0]) for r in conn.execute("SELECT id FROM teams WHERE parent_team_id=? AND "
                                               "classification_status='VIRTUAL_YOUTH' ORDER BY id", (owner,))]
        gone = YC.closed_teams(conn) if vys else ()             # 폐쇄된 유스팀은 자리가 없다(다시 열리면 돌아온다)
        vys = [v for v in vys if v not in gone]
        if not vys or not YC.enabled():
            return out
        aff = {owner} if conn.execute("SELECT 1 FROM teams WHERE classification_status='AFFILIATE' AND parent_team_id=? LIMIT 1",
                                      (owner,)).fetchone() else set()
        vy = {v: (owner, "") for v in vys}
        ph = ",".join("?" * len(vys))
        plan = {int(a): int(b) for a, b in conn.execute(
            f"SELECT team_id, seats FROM youth_seat_plan WHERE team_id IN ({ph})", vys)}
        links = {(int(r[2]), r[3]): r for r in conn.execute(
            f"""SELECT l.id, l.manager_id, l.team_id, l.seat, l.title, l.start_year,
                       COALESCE(m.youth_seed, 0) AND l.id = (SELECT MIN(x.id) FROM youth_coach_links x WHERE x.manager_id = l.manager_id)
                FROM youth_coach_links l JOIN managers m ON m.id = l.manager_id
                WHERE l.end_year IS NULL AND l.team_id IN ({ph}) ORDER BY l.id""", vys)}
        from database import get_game_start_year
        gsy = int(get_game_start_year())
        for k in YC._seat_keys(plan, vy, aff):
            lk = links.get(k)
            out.append({"team_id": k[0], "seat": k[1], "title": (lk[4] if lk else "") or YC._seat_title(k, vy, aff),
                        "manager_id": int(lk[1]) if lk else None, "link_id": int(lk[0]) if lk else None,
                        # 첫 시즌 = start_year + 1, 게임 시작 때부터 있던 사람만 시작 연도(world_browser와 같은 규칙)
                        "first_year": (gsy if lk[6] and lk[5] == gsy else int(lk[5] or 0) + 1) if lk else None})
    except sqlite3.OperationalError:
        return []
    return sorted(out, key=lambda s: (s["team_id"], SEAT_ORDER.get(s["seat"], 9)))


def coach_seats(conn, owner):
    """연봉·계약을 만드는 코치 자리 전부 — 1군·B군 수석, 유스 감독. [{team_id, seat, title, manager_id}]"""
    from club import club_owner as CO
    out = []
    for t in [owner] + CO.b_team_ids(owner, conn):
        a = _open_assistant(conn, t)
        out.append({"team_id": t, "seat": "assistant", "title": "수석코치", "manager_id": a[0] if a else None})
    return out + youth_seats(conn, owner)


def salary_quote(conn, team_id, manager_id, year, level, memo=None):
    """감독 연봉 식(manager_salary.club_salary)으로 미리 보는 값. 그 식이 기억해 두는 리그 기준값(_BASE_CACHE — 처음 계산한 때의
    선수단 기준)을 건드리지 않는다 — 먼저 만들어 두면 나중에 AI 감독의 연봉 기록이 달라진다."""
    from manager import manager_salary as MS
    memo = {} if memo is None else memo
    kept = MS._BASE_CACHE
    MS._BASE_CACHE = memo.setdefault("owner_base", {})
    try:
        return int(MS.club_salary(conn, team_id, manager_id, year, level, memo=memo))
    finally:
        MS._BASE_CACHE = kept


def manager_salary(conn, team_id, year):
    """그 팀 감독의 year 시즌 연봉 — 세계 축구 기록실과 같은 값. 기록이 없거나 공석이면 지금 기준으로 계산."""
    import world_browser as wb
    v = wb._finance_manager_salary(conn, team_id, year)
    if v:
        return int(v)
    from club import owner_manager as OM
    info = OM._team_info(conn, team_id)
    return salary_quote(conn, team_id, _open_manager(conn, team_id) or 0, year, info["level"]) if info else 0


def base_salary(conn, team_id, year):
    """[2026-12-26] 다른 자리 연봉의 기준으로 쓰는 감독 연봉 — 어려운 계약 조건의 대가는 그 감독 본인의 몫이라 뺀다
    (수석코치·유스 감독·B군 감독 연봉이 따라 오르지 않는다). 조건이 없으면 manager_salary와 같은 값."""
    from club import owner_conditions as CD
    v, m = manager_salary(conn, team_id, year), CD.pay_mult(conn, team_id, year)
    return v if m == 1.0 else max(1, int(round(v / m)))


def ability_mult(gap):
    return max(ABILITY_LO, min(ABILITY_HI, 1.0 + ABILITY_STEP * float(gap)))


def _team_req(conn, team_id, year):
    """그 팀 자리의 요구 능력(상위 11명 평균 OVR, 선수가 없으면 자리 수준 환산) — 감독 시장·수석 시장과 같은 눈금."""
    from club import owner_manager as OM
    v = OM._team_ovr(conn, team_id)
    return v if v is not None else OM._level_ovr(conn, OM._team_info(conn, team_id)["level"], year)


def _youth_req(conn, owner, seat, year):
    """유스 감독 자리의 요구 능력 — youth_coach._Req와 같은 값."""
    from club import owner_manager as OM
    return OM._level_ovr(conn, _youth_level(conn, owner, seat), year)


def _youth_level(conn, owner, seat):
    from club import owner_manager as OM
    return OM._team_info(conn, owner)["level"] * float(C.YOUTH_STAGE_LEVEL_MULT["U18" if seat == "ONE" else seat])


def coach_mult(conn, owner, s, manager_id, year):
    from manager import assistant_coach as AC
    r = conn.execute("SELECT COALESCE(assistant_ability,0) FROM managers WHERE id=?", (manager_id,)).fetchone()
    if not r or not r[0]:
        return 1.0
    req = _team_req(conn, s["team_id"], year) if s["seat"] == "assistant" else _youth_req(conn, owner, s["seat"], year)
    return ability_mult(AC.coach_gap(r[0], req))


def youth_cap(conn, owner, year):
    """유스 감독 연봉의 위 끝(U-18 기준 — U-15는 비율만큼 더 낮다, _capped) = 그 구단 B군·C팀 감독 연봉 중 가장 적은 값. 산하팀이
    없으면 None."""
    from club import club_owner as CO
    pay = []
    for i, t in enumerate(CO.b_team_ids(owner, conn)):
        r = conn.execute("""SELECT COALESCE(salary_log,''), COALESCE(contract_log,'') FROM team_managers WHERE team_id=?
                            AND end_year IS NULL AND COALESCE(job_kind,'club')='club' ORDER BY id DESC LIMIT 1""", (t,)).fetchone()
        if r:
            v, end, segs = base_salary(conn, t, year), r[1].split(";")[-1].split(":"), r[0].split(";")[-1].split("|")
            seg = segs[-1].split(":")
            # 그 시즌까지 새 기준으로 맺은 계약이 있으면 그 연봉, 아니면(재계약 전·아직 안 산 구단) 새 기준과 비교해 높은 쪽
            # (덧붙인 조정은 적힌 해의 다음 해부터 효력 — 아직 효력 전이면 옛 연봉이 아니라 새 기준으로 본다)
            fixed = (len(seg) > 3 and seg[3] in B_FLAG and len(end) > 1 and int(end[1]) >= year
                     and (len(segs) == 1 or int(seg[0]) < year))
            pay.append(v if fixed else max(v, b_floor(conn, owner, t, i, year, premium=False)))
    return min(pay) if pay else None


def _capped(v, cap, title):
    return v if cap is None else min(v, max(1, int(round(cap * min(1.0, RATE_YOUTH.get(title, RATE_YOUTH["U-18"]) / RATE_YOUTH["U-18"])))))


def coach_salary(conn, owner, s, year, mult=None, base=None, cap=None):
    """코치 자리 s의 year 시즌 연봉(지금 계약한다면) — 기준 감독 연봉 × 비율 × 능력 보정. 최저 1천원. cap: youth_cap을 미리 구해 뒀으면."""
    if mult is None:
        mult = coach_mult(conn, owner, s, s["manager_id"], year)
    if s["seat"] == "assistant":
        rate, base_team = RATE_ASSISTANT if int(s["team_id"]) == int(owner) else RATE_B_ASSISTANT, s["team_id"]
    else:
        rate, base_team = RATE_YOUTH.get(s["title"], RATE_YOUTH["U-18"]), owner
    if base is None:
        base = base_salary(conn, base_team, year)
    v = max(1, int(round(base * rate * mult)))
    if s["seat"] == "assistant":
        return v
    return _capped(v, youth_cap(conn, owner, year) if cap is None else cap, s["title"])


def b_rate(idx):
    return RATE_B[min(idx, len(RATE_B) - 1)]


def b_flag(conn, team_id):
    """소유 구단 B군이면 연봉 기록에 붙일 표시(":Q"/":D") — 협상으로 정한 연봉을 새 기준으로 다시 올리지 않게. 1군이면 ""."""
    from club import club_owner as CO
    owner = CO.owner_team_of(team_id, conn)
    if owner == int(team_id):
        return ""
    return ":" + B_FLAG[min(CO.b_team_ids(owner, conn).index(int(team_id)), 1)]


def b_floor(conn, owner, team_id, idx, year, premium=True):
    """B군 감독의 새 기준 연봉 = 1군 감독 연봉(조건의 대가 빼고) × 25%(두 번째 산하팀부터 12%) × 능력 보정 × 본인 조건의 대가."""
    r = conn.execute("SELECT COALESCE(manager_ability,0) FROM managers WHERE id=?", (_open_manager(conn, team_id),)).fetchone()
    ability = r[0] if r else 0
    mult = 1.0
    if ability:
        mult = ability_mult(ability - (_team_req(conn, team_id, year) + C.MANAGER_ROOKIE_ABILITY_OFFSET))
    from club import owner_conditions as CD
    if premium:
        mult *= CD.pay_mult(conn, team_id, year)      # [2026-12-26] 어려운 계약 조건의 대가 — 1군 기준으로 올릴 때도 남는다
    return max(1, int(round(base_salary(conn, owner, year) * b_rate(idx) * mult)))


def estimate(team_id, conn, year=None):
    """그 구단 지도자 연봉 합(지금 사람들 기준) — 읽기 전용. year가 없으면 지금 정하는 연봉이 적용되는 첫 시즌."""
    from club import club_owner as CO
    from club import owner_manager as OM
    clk = OM._now(conn)
    y = pay_year(clk) if year is None else int(year)
    pay, base = {}, {}                                 # base: 코치 연봉의 기준(조건의 대가 빼고)
    if _open_manager(conn, team_id):
        pay[team_id], base[team_id] = manager_salary(conn, team_id, y), base_salary(conn, team_id, y)
    for i, b in enumerate(CO.b_team_ids(team_id, conn)):
        if _open_manager(conn, b):
            pay[b] = max(manager_salary(conn, b, y), b_floor(conn, team_id, b, i, y))
            base[b] = max(base_salary(conn, b, y), b_floor(conn, team_id, b, i, y, premium=False))
    tot = sum(pay.values())
    for s in coach_seats(conn, team_id):
        if s["manager_id"]:
            tot += coach_salary(conn, team_id, s, y, base=base.get(s["team_id"]) if s["seat"] == "assistant" else base.get(team_id))
    return tot


# ════════════════════════════════════════════════════════════════
# 계약
# ════════════════════════════════════════════════════════════════
def _salary_in(pay_log, year):
    v = 0
    for seg in (pay_log or "").split(";"):
        if seg:
            a, b = seg.split(":")
            if int(a) <= year or not v:
                v = int(b)
    return v


def contract(conn, team_id, seat):
    """지금 계약 {"id", "manager_id", "until", "pay_log", "league_id", "sign_year"} 또는 None."""
    try:
        r = conn.execute("""SELECT id, manager_id, until, pay_log, league_id, sign_year, COALESCE(rule,1) FROM club_staff_contracts
                            WHERE team_id=? AND seat=? AND active=1 ORDER BY id DESC LIMIT 1""", (team_id, seat)).fetchone()
    except sqlite3.OperationalError:
        return None
    return dict(zip(("id", "manager_id", "until", "pay_log", "league_id", "sign_year", "rule"), r)) if r else None


def coach_terms(conn, team_id, seat, clk):
    """화면용 (만료 연도, 이번 연봉) — 계약이 없으면 (None, None)."""
    k = contract(conn, team_id, seat)
    return (int(k["until"]), _salary_in(k["pay_log"], clk[0])) if k else (None, None)


def coach_severance(conn, team_id, seat, clk, with_manager=False):
    """코치 한 명을 내보내는 위약금 — 감독과 같은 식(남은 계약 × 연봉). {"manager_id", "until", "salary", "weeks", "seasons", "fee"}
    with_manager: 감독을 바꾸면서 같이 내보내는 수석(조건 미달 해지면 면제). 수석만 바꿀 때는 해지권과 상관없이 위약금이 있다."""
    from club import owner_manager as OM
    k = contract(conn, team_id, seat)
    if not k:
        return {"manager_id": None, "until": None, "salary": 0, "weeks": 0, "seasons": 0, "fee": 0}
    weeks, seasons = OM.remaining_term(k["until"], clk[0], clk[2])
    sal = _salary_in(k["pay_log"], pay_year(clk))
    out = {"manager_id": int(k["manager_id"]), "until": int(k["until"]), "salary": sal, "weeks": weeks, "seasons": seasons,
           "fee": OM.fee_amount(sal, weeks, seasons)}
    if with_manager and seat == "assistant":           # [2026-12-26] 감독을 조건 미달로 해지하면 수석코치 위약금도 없다
        OM.waive(conn, team_id, out)
    return out


def _sign(conn, owner, s, until, year, salary=None):
    lid = conn.execute("SELECT COALESCE(league_id, join_league_id) FROM teams WHERE id=?",
                       (s["team_id"] if s["seat"] == "assistant" else owner,)).fetchone()[0]
    conn.execute("UPDATE club_staff_contracts SET active=0 WHERE team_id=? AND seat=? AND active=1", (s["team_id"], s["seat"]))
    conn.execute("""INSERT INTO club_staff_contracts(owner_id, team_id, seat, manager_id, sign_year, until, pay_log, league_id, rule)
                    VALUES(?,?,?,?,?,?,?,?,?)""", (owner, s["team_id"], s["seat"], s["manager_id"], year, until,
                                                 f"{year}:{salary or coach_salary(conn, owner, s, year)}", lid, RATE_RULE))


def _manager_until(conn, team_id):
    r = conn.execute("""SELECT m.contract_until FROM team_managers tm JOIN managers m ON m.id=tm.manager_id WHERE tm.team_id=?
                        AND tm.end_year IS NULL AND COALESCE(tm.job_kind,'club')='club' ORDER BY tm.id DESC LIMIT 1""",
                     (team_id,)).fetchone()
    return int(r[0]) if r and r[0] else None


def _rate_from(clk):
    """바뀐 비율이 적용되는 첫 시즌 — 1주차면 이번 시즌, 그 밖에는 다음 시즌."""
    return clk[0] if clk[1] == 1 else clk[0] + 1


def _new_rate(conn, owner, s, k, clk):
    """예전 비율로 맺은 코치 계약의 연봉 기록(pay_log)을 새 비율로 — 바뀔 것이 없으면 그대로 돌려준다."""
    eff = _rate_from(clk)
    cur = _salary_in(k["pay_log"], eff)
    if int(k["until"]) < eff:
        return k["pay_log"]
    if s["seat"] == "assistant":
        new = cur if int(s["team_id"]) == int(owner) else min(cur, coach_salary(conn, owner, s, eff))
    else:
        new = max(1, int(round(cur * RATE_YOUTH.get(s["title"], RATE_YOUTH["U-18"]) / OLD_RATE_YOUTH.get(s["title"], OLD_RATE_YOUTH["U-18"]))))
        new = _capped(new, youth_cap(conn, owner, eff), s["title"])
    return k["pay_log"] if new == cur else f"{k['pay_log']};{eff}:{new}"


def _sync_b_managers(conn, owner, clk):
    """B군 감독 연봉을 새 기준까지 올린다 — 지금 계약의 연봉 기록(salary_log)에 승강 조정과 같은 형식으로 한 번 덧붙인다
    ("연도:금액:리그:Q", 다음 해부터 적용). 계약마다(그리고 승강 조정 뒤마다) 한 번만.
    예전 비율로 정한 연봉(표시 O·C)은 새 비율만큼 바꾼다(그 리그 원래 연봉보다 낮아지지는 않는다).
    반환: 바꾼 팀 {team_id: 적용 시작 시즌}"""
    from club import club_owner as CO
    raised = {}
    for i, t in enumerate(CO.b_team_ids(owner, conn)):
        r = conn.execute("""SELECT id, manager_id, COALESCE(contract_log,''), COALESCE(salary_log,'') FROM team_managers
                            WHERE team_id=? AND end_year IS NULL AND COALESCE(job_kind,'club')='club' ORDER BY id DESC LIMIT 1""",
                         (t,)).fetchone()
        if not r:
            continue
        cl, sl = r[2].split(";"), r[3].split(";")
        if len(cl) != len(sl) or not cl[-1] or not sl[-1]:
            continue                                   # 연봉 기록 전(다음 reconcile 뒤에)
        segs = [x.split(":") for x in sl[-1].split("|")]
        last, flag = segs[-1], B_FLAG[min(i, 1)]
        if len(last) < 3 or (len(last) > 3 and last[3] in B_FLAG):
            continue
        if len(last) > 3 and last[3] in ("O", "C"):    # 예전 비율로 정한 연봉 — 수석은 sync가 이어서 맞춘다(rule)
            eff = _rate_from(clk)
            if int(cl[-1].split(":")[1]) >= eff:
                orig = next((int(x[1]) for x in reversed(segs) if len(x) == 3), 0)
                amt = max(1, orig, int(round(int(last[1]) * min(1.0, b_rate(i) / OLD_RATE_B.get((last[3], min(i, 1)), b_rate(i))))))
                sl[-1] += f"|{eff - 1}:{amt}:{last[2]}:{flag}"
                conn.execute("UPDATE team_managers SET salary_log=? WHERE id=?", (";".join(sl), r[0]))
            continue
        # 시즌 중 구단주가 막 앉힌 감독은 이번 시즌부터, 나머지는 1주차면 이번 시즌·그 밖에는 다음 시즌부터
        fresh = not _over(clk) and conn.execute(
            "SELECT 1 FROM club_manager_orders WHERE team_id=? AND year=? AND mode='now' AND new_manager_id=?",
            (t, clk[0], r[1])).fetchone()
        eff = clk[0] if (clk[1] == 1 or fresh) else clk[0] + 1
        if int(cl[-1].split(":")[1]) < eff:
            continue
        fl = b_floor(conn, owner, t, i, eff)
        if fl > manager_salary(conn, t, eff):
            sl[-1] += f"|{eff - 1}:{fl}:{last[2]}:{flag}"
            conn.execute("UPDATE team_managers SET salary_log=? WHERE id=?", (";".join(sl), r[0]))
            raised[t] = eff
    return raised


def sync(conn, clk, commit=True):
    """소유 구단의 지급 장부·코치 계약을 지금 재임 상태에 맞춘다(새로 온 사람 계약, 떠난 사람 계약 끝, 만료 재계약, 승강 조정).
    몇 번을 불러도 같은 결과 — 소유 구단이 없으면 아무것도 안 한다."""
    from club import club_finance as FIN
    from club import club_owner as CO
    owners = _owned(conn)
    if not owners:
        return
    y, w, _d = clk
    first = pay_year(clk)
    from club import owner_conditions as CD
    CD.keep_premium(conn)                              # [2026-12-26] 승강 조정으로 새로 정한 연봉에 조건의 대가를 다시 넣는다
    for o in owners:
        if not conn.execute("SELECT 1 FROM club_staff_payroll WHERE owner_id=? AND year=?", (o, y)).fetchone():
            conn.execute("INSERT INTO club_staff_payroll(owner_id, year, from_week, due, merged) VALUES(?,?,?,?,?)",
                         (o, y, w, 0 if _over(clk) else None, int(not _over(clk) and FIN.starts_merged(conn, o, y, w))))
        FIN.open_transfers(conn, o, y)                 # 이적 손익을 어디서부터 셀지(한 해 한 번)
        raised = _sync_b_managers(conn, o, clk)
        live = set()
        for s in coach_seats(conn, o):
            if not s["manager_id"]:
                continue
            live.add((s["team_id"], s["seat"]))
            k = contract(conn, s["team_id"], s["seat"])
            mu = _manager_until(conn, s["team_id"]) if s["seat"] == "assistant" else None
            if not k or int(k["manager_id"]) != s["manager_id"]:
                if s["seat"] == "assistant":           # 수석 계약은 자기 감독 계약과 같이 끝난다
                    until = mu if mu and mu >= y else first + 1
                else:
                    until = first + zlib.crc32(f"youth_term:{s['manager_id']}".encode()) % YOUTH_FIRST_YEARS
                _sign(conn, o, s, until, first)
                eff = raised.get(s["team_id"], 0) if s["seat"] == "assistant" else 0
                if first < eff <= until:               # 시즌 중에 만든 계약 — B군 감독 연봉이 오르는 시즌부터 수석도 그 기준으로
                    k = contract(conn, s["team_id"], s["seat"])
                    conn.execute("UPDATE club_staff_contracts SET pay_log=? WHERE id=?",
                                 (f"{k['pay_log']};{eff}:{coach_salary(conn, o, s, eff)}", k["id"]))
                continue
            if int(k["until"]) < y:                    # 지난 시즌으로 끝난 계약 — 감독처럼 자동 재계약
                until = mu if mu and mu >= y else y + CO.OWNER_AUTO_RENEW_YEARS - 1
                _sign(conn, o, s, until, y)
                continue
            lid = conn.execute("SELECT COALESCE(league_id, join_league_id) FROM teams WHERE id=?",
                               (s["team_id"] if s["seat"] == "assistant" else o,)).fetchone()[0]
            if lid != k["league_id"]:                  # 승강 — 감독 연봉과 같이 다음 시즌부터
                eff = y if w == 1 else y + 1
                log = k["pay_log"]
                if int(k["until"]) >= eff:
                    log += f";{eff}:{coach_salary(conn, o, s, eff)}"
                conn.execute("UPDATE club_staff_contracts SET pay_log=?, league_id=?, rule=? WHERE id=?", (log, lid, RATE_RULE, k["id"]))
            elif k["rule"] < RATE_RULE:
                conn.execute("UPDATE club_staff_contracts SET pay_log=?, rule=? WHERE id=?",
                             (_new_rate(conn, o, s, k, clk), RATE_RULE, k["id"]))
        for kid, t, seat in conn.execute("SELECT id, team_id, seat FROM club_staff_contracts WHERE owner_id=? AND active=1",
                                         (o,)).fetchall():
            if (int(t), seat) not in live:
                conn.execute("UPDATE club_staff_contracts SET active=0 WHERE id=?", (kid,))
    if commit:
        conn.commit()


# ════════════════════════════════════════════════════════════════
# 연봉 지출 — 한 해 한 번
# ════════════════════════════════════════════════════════════════
def _from_week(conn, owner, team_id, seat, year):
    """지금 앉은 사람 몫이 시작되는 주 — 장부 시작 주와, 올해 이 자리에서 떠난 사람의 마지막 주 다음 중 늦은 쪽."""
    r = conn.execute("SELECT from_week FROM club_staff_payroll WHERE owner_id=? AND year=?", (owner, year)).fetchone()
    m = conn.execute("SELECT MAX(to_week) FROM club_staff_pay WHERE owner_id=? AND team_id=? AND seat=? AND year=?",
                     (owner, team_id, seat, year)).fetchone()[0]
    return max(int(r[0]) if r else 1, int(m or 0) + 1)


def _share(salary, weeks):
    return int(round(int(salary) * weeks / _weeks()))


def leave_line(conn, owner, team_id, seat, manager_id, salary, clk):
    """시즌 중 자리가 바뀔 때 — 떠나는 사람이 지난주까지 일한 몫을 적어 둔다(시즌 끝에 같이 나간다). 시즌이 끝났으면 없음."""
    if _over(clk):
        return
    y, w = clk[0], clk[1]
    weeks = max(0, w - _from_week(conn, owner, team_id, seat, y))
    conn.execute("""INSERT INTO club_staff_pay(owner_id, team_id, year, seat, manager_id, salary, weeks, to_week, amount)
                    VALUES(?,?,?,?,?,?,?,?,?)""",
                 (owner, team_id, y, seat, manager_id, int(salary or 0), weeks, w - 1, _share(salary or 0, weeks) if manager_id else 0))


def lines(conn, owner, year):
    """year 시즌에 지금 앉은 사람들의 지급 줄 — [(team_id, seat, manager_id, 연봉, 주 수, 금액)]."""
    from club import club_owner as CO
    out = []

    def add(t, seat, mid, sal):
        wk = max(0, _weeks() - _from_week(conn, owner, t, seat, year) + 1)
        out.append((t, seat, mid, int(sal), wk, _share(sal, wk)))
    for t in [owner] + CO.b_team_ids(owner, conn):
        mid = _open_manager(conn, t)
        if mid:
            add(t, "manager", mid, manager_salary(conn, t, year))
    for s in coach_seats(conn, owner):
        k = contract(conn, s["team_id"], s["seat"]) if s["manager_id"] else None
        if k and int(k["manager_id"]) == s["manager_id"]:
            add(s["team_id"], s["seat"], s["manager_id"], _salary_in(k["pay_log"], year))
    return out


def settle(conn, clk, commit=True):
    """리그가 끝났으면 올해 지도자 연봉을 확정하고 시즌 결산(club_finance.close)을 한다. 이미 확정한 해는 건너뛴다. 밀린 돈도 여기서 갚는다 —
    모든 소유 구단의 미지급을 오래된 해부터, 그 구단 예산 → 내 재산 순으로."""
    from club import club_finance as FIN
    from club import club_owner as CO
    owned, new = _owned(conn), {}
    for o in owned:
        r = conn.execute("SELECT due, COALESCE(merged,0) FROM club_staff_payroll WHERE owner_id=? AND year=?", (o, clk[0])).fetchone()
        if r and r[0] is None and _over(clk):
            for t, seat, mid, sal, wk, amt in lines(conn, o, clk[0]):
                conn.execute("""INSERT INTO club_staff_pay(owner_id, team_id, year, seat, manager_id, salary, weeks, to_week, amount)
                                VALUES(?,?,?,?,?,?,?,?,?)""", (o, t, clk[0], seat, mid, sal, wk, _weeks(), amt))
            due = conn.execute("SELECT COALESCE(SUM(amount),0) FROM club_staff_pay WHERE owner_id=? AND year=?",
                               (o, clk[0])).fetchone()[0]
            # 결산에 합치는 해는 "결산으로 냄"(paid = due)이라 따로 빠져나가지 않는다
            conn.execute("UPDATE club_staff_payroll SET due=?, paid=? WHERE owner_id=? AND year=?", (int(due), int(due) if r[1] else 0, o, clk[0]))
            new[o] = FIN.close(conn, o, clk, int(due)) if r[1] else None
            if not r[1]:
                FIN.close_transfers(conn, o, clk[0])   # 예전 방식으로 끝난 해 — 이적 손익은 다음 시즌분부터
    paid = {}
    for y, _k, o, left in sorted([(y, 0, o, d) for o in owned for y, d in debts(conn, o)] + [(y, 1, o, d) for o in owned for y, d in FIN.debts(conn, o)]):
        cover = min(max(0, CO.club_budget(o, conn)), left)
        pay = min(max(0, CO._assets(conn)), left - cover)
        for amount, src in ((cover, "budget"), (pay, "assets")):
            if amount and _k:
                FIN.book(conn, o, y, amount, clk, src)
            elif amount:
                _book(conn, o, y, amount, clk, src)
        if y == clk[0]:
            paid[o] = (cover, pay, left - cover - pay)
    for o, d in new.items():
        div = FIN.dividend(conn, o, clk, d)            # 미지급금을 다 갚은 뒤 — 상한을 넘은 구단 예산을 내 재산으로
        name, (cover, pay, short) = conn.execute("SELECT name FROM teams WHERE id=?", (o,)).fetchone()[0], paid.get(o, (0, 0, 0))
        head = f"🏟️ {name} {clk[0]}시즌 결산" if d else f"🏟️ {name} 감독·코치 연봉({clk[0]}년)"
        if d and d.get("transfer"):
            head += f" (이적 손익 {'+' if d['transfer'] > 0 else '-'}{CO._fmt(abs(d['transfer']))} 포함)"
        if d and d["net"] < 0:
            CO._log(f"{head}  흑자 {CO._fmt(-d['net'])} → 구단 예산" + (f" · 배당 +{CO._fmt(div)} → 내 재산" if div else ""), clk[0], clk[1])
        elif d or pay or cover or short:
            CO._log(f"{head}  -{CO._fmt(pay)}  (총자산: {CO._fmt(CO._assets(conn))})" + (f" · 구단 예산 -{CO._fmt(cover)}" if cover else "")
                    + (f"  ⚠ 재산이 모자라 {CO._fmt(short)} 미지급" if short else ""), clk[0], clk[1])
    if commit:
        conn.commit()


def _book(conn, owner, year, pay, clk, source):
    """감독·코치 연봉 미지급(예전 방식의 해)을 갚는다 — source: "budget"(구단 예산) · "assets"(내 재산) · "sale"(매각 대금에서 뺌)."""
    conn.execute("UPDATE club_staff_payroll SET paid = paid + ? WHERE owner_id=? AND year=?", (pay, owner, year))
    if source == "budget":
        from club import club_owner as CO
        CO._budget_add(conn, owner, -pay, "season_cover", f"{year}년 연봉", clk[0], clk[1])
        return
    if source == "assets":
        conn.execute("UPDATE my_player SET total_assets = total_assets - ? WHERE id=1", (pay,))
    conn.execute("INSERT INTO club_budget_log(team_id, year, week, kind, amount, note) VALUES(?,?,?,?,?,?)",
                 (owner, clk[0], clk[1], "staff_pay", -pay, f"{year}년 연봉"))


def debts(conn, owner):
    """감독·코치 연봉 미지급(예전 방식의 해) [(연도, 남은 금액)] 오래된 해부터 — 결산 미지급은 club_finance.debts."""
    try:
        return [(int(y), int(d - p)) for y, d, p in conn.execute(
            "SELECT year, due, paid FROM club_staff_payroll WHERE owner_id=? AND due IS NOT NULL AND paid < due ORDER BY year",
            (owner,))]
    except sqlite3.OperationalError:
        return []


def payroll_view(conn, owner, clk):
    """화면용 — {"year", "settled", "total"(올해 낼 돈 — 확정 전이면 지금 사람 기준 예상), "from_week", "debt"(결산 미지급까지), "next"(다음
    시즌 예상), "merged"(올해 연봉이 시즌 결산에 들어가나)}."""
    from club import club_finance as FIN
    y = clk[0]
    r = conn.execute("SELECT from_week, due, COALESCE(merged,0) FROM club_staff_payroll WHERE owner_id=? AND year=?", (owner, y)).fetchone()
    settled = bool(r and r[1] is not None)
    if settled:
        total = int(r[1])
    else:
        gone = conn.execute("SELECT COALESCE(SUM(amount),0) FROM club_staff_pay WHERE owner_id=? AND year=?", (owner, y)).fetchone()[0]
        total = int(gone) + sum(x[5] for x in lines(conn, owner, y))
    return {"year": y, "settled": settled, "total": total, "from_week": int(r[0]) if r else clk[1],
            "debt": sum(d for _y, d in debts(conn, owner) + FIN.debts(conn, owner)), "merged": bool(r and r[2]),
            "next": sum(x[3] for x in lines(conn, owner, y + 1)) if settled else None}


def weekly(year, week):
    """매주 끝(game_engine._advance_week — 감독 연봉 기록 직후). 소유 구단이 없으면 조회 한 번으로 끝난다."""
    from database import get_conn
    conn = get_conn()
    try:
        if int(week) == 1 and _drop_stale(conn, int(year)):
            conn.commit()
        if not _owned(conn):
            return
        from founding import club_founding
        club_founding.weekly(conn, year, week)
        clk = (int(year), int(week), (int(week) - 1) * 7 + 1)
        from club import owner_conditions as CD
        if int(week) == 1:
            CD.apply_renew_pay(conn, int(year))
        sync(conn, clk, commit=False)
        settle(conn, clk, commit=False)
        conn.commit()
        try:
            from club import owner_manager
            owner_manager.notice(conn, int(year), int(week))      # [2026-12-26] 감독 계약 만료 알림(1·44주차)
        except Exception as e:
            print(f"[구단주] 감독 계약 만료 알림 실패(무시하고 계속): {e}")
        if CD.on() and int(week) >= CD.JUDGE_WEEKS[0]:
            try:
                CD.judge(conn, clk)                               # [2026-12-26] 조건부 계약 판정(45주 한 번)
                conn.commit()
            except Exception as e:
                conn.rollback()
                print(f"[구단주] 감독 계약 조건 판정 실패(다음 주에 다시): {e}")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def refresh(conn):
    """화면을 열거나 교체하기 직전 — 장부·계약을 지금 상태로 맞추고, 리그가 끝났는데 아직이면 올해 연봉을 먼저 낸다."""
    from club import owner_manager as OM
    clk = OM._now(conn)
    if _owned(conn):
        sync(conn, clk, commit=False)
        settle(conn, clk)
    return clk


def on_sell(conn, owner, clk):
    """매각 — 계약·이번 시즌 장부를 닫고, 매각 대금에서 뺄 미지급(감독·코치 연봉 + 시즌 결산)을 돌려준다."""
    from club import club_finance as FIN
    left = 0
    for y, d in debts(conn, owner):
        _book(conn, owner, y, d, clk, "sale")
        left += d
    for y, d in FIN.debts(conn, owner):
        FIN.book(conn, owner, y, d, clk, "sale")
        left += d
    conn.execute("DELETE FROM club_staff_pay WHERE owner_id=? AND year IN "
                 "(SELECT year FROM club_staff_payroll WHERE owner_id=? AND due IS NULL)", (owner, owner))
    conn.execute("DELETE FROM club_staff_payroll WHERE owner_id=? AND due IS NULL", (owner,))
    conn.execute("UPDATE club_staff_contracts SET active=0 WHERE owner_id=? AND active=1", (owner,))
    return left


# ════════════════════════════════════════════════════════════════
# 수석코치 사단
# ════════════════════════════════════════════════════════════════
def assistant_wish(conn, team_id, clk):
    """이 팀 수석의 뜻 — {"manager_id", "link_id", "head": 감독 희망, "stay": 잔류 희망} 또는 None(공석).
    사람·팀·연도마다 고정(창을 다시 열어도 같다). 감독 희망은 감독 능력이 이 자리에 맞을수록 많고, 잔류 희망은 수석 시장에서
    새 감독 밑에 남는 비율(ASSISTANT_KEEP_PROB)과 같다."""
    a = _open_assistant(conn, team_id)
    if not a:
        return None
    r = conn.execute("SELECT status, COALESCE(manager_ability,0), retired FROM managers WHERE id=?", (a[0],)).fetchone()
    if not r or r[0] != "assistant" or r[2]:
        return None
    from club import owner_manager as OM
    off, span = C.ASSISTANT_PROMO_FIT
    fit = max(0.0, min(1.0, (r[1] - _team_req(conn, team_id, clk[0]) + off) / span))
    g = _rng("asst_wish", clk[0], team_id, a[0])
    u, v = g.random(), g.random()
    return {"manager_id": a[0], "link_id": a[1], "stay": v < C.ASSISTANT_KEEP_PROB,
            "head": u < HEAD_WISH[0] + HEAD_WISH[1] * fit and not OM._too_early(conn, a[0], team_id)}


def _nation(conn, team_id):
    from military_service import manager_nationality_for
    cn = conn.execute("SELECT cn.name FROM teams t JOIN countries cn ON cn.id=t.country_id WHERE t.id=?", (team_id,)).fetchone()
    cn = cn[0] if cn else ""
    return manager_nationality_for(cn) or cn


def _pick_close(g, rows, req):
    """[(id, 코치 능력)] 중 자리 기대 코치 능력에 가까울수록 잘 뽑힌다 — 수석 시장과 같은 가중·같은 한도."""
    from manager import assistant_coach as AC
    rows = [x for x in rows if x[1] and abs(AC.coach_gap(x[1], req)) <= C.ASSISTANT_FREE_MAX_GAP]
    return AC._weighted(g, rows, [AC._closeness(AC.coach_gap(x[1], req), 0.0, C.ASSISTANT_PICK_SIGMA) for x in rows]) \
        if rows else None


def next_assistant(conn, team_id, manager_key, clk, exclude=()):
    """새 감독이 데려올 수석 — {"source": own/free/youth/new, "id" 또는 "spec", "name", "age", "ability"}. 읽기 전용, 같은 날 같은
    감독이면 늘 같은 사람. manager_key: managers.id 또는 아직 감독 행이 없는 후보 표시("rookie0") — 예전 수석이 없다.
    순서: 그 감독을 모셨던 무직 수석(동행 확률 ASSISTANT_FOLLOW_PROB) → 무직 수석 → 우리 유스 감독(1군만) → 신규."""
    from club import club_owner as CO
    import world_browser as wb
    ex = {int(x) for x in exclude if x is not None}
    nat, req = _nation(conn, team_id), _team_req(conn, team_id, clk[0])
    g = _rng("own_asst", clk[0], clk[1], team_id, manager_key)

    def made(source, mid):
        b = wb.get_assistant_brief(mid, None, clk[0], "club", conn) or {}
        return {"source": source, "id": int(mid), "name": b.get("display_name") or str(mid), "age": b.get("age"),
                "ability": b.get("ability")}
    if isinstance(manager_key, int):
        r = conn.execute("""SELECT a.manager_id FROM team_assistants a JOIN managers m ON m.id=a.manager_id
                            WHERE a.under_manager_id=? AND m.status='asst_free' AND m.retired=0 ORDER BY a.id DESC LIMIT 1""",
                         (manager_key,)).fetchone()
        if r and int(r[0]) not in ex and g.random() < C.ASSISTANT_FOLLOW_PROB:
            return made("own", r[0])
    p = _pick_close(g, [(int(a), int(b)) for a, b in conn.execute(
        """SELECT id, COALESCE(assistant_ability,0) FROM managers WHERE retired=0 AND status='asst_free' AND nationality=?
           ORDER BY id""", (nat,)) if int(a) not in ex], req)
    if p:
        return made("free", p[0])
    if int(team_id) in CO.owned_team_ids(conn, with_b=False):
        ys = {s["manager_id"] for s in youth_seats(conn, int(team_id)) if s["manager_id"]} - ex - promised(conn)
        p = _pick_close(g, [(int(a), int(b)) for a, b in conn.execute(
            f"SELECT id, COALESCE(assistant_ability,0) FROM managers WHERE status='youth' AND nationality=? AND id IN "
            f"({','.join(str(x) for x in sorted(ys)) or '0'}) ORDER BY id", (nat,))], req)
        if p:
            return made("youth", p[0])
    from manager import assistant_coach as AC
    from club import owner_manager as OM
    from club import owner_records as OR
    from database import build_manager_row
    row = build_manager_row(g, nat, clk[0], age_range=(C.MANAGER_ROOKIE_AGE_MIN, C.MANAGER_ROOKIE_AGE_MAX))
    if g.random() < C.ASSISTANT_NEW_EXPLAYER_SHARE:
        xp = OM._pick_explayer(conn, OM._explayers(conn, nat, clk[0]), nat, g, req, share=1.0, mix=C.ASSISTANT_EXPLAYER_LEVEL_MIX)
        if xp is not None:
            row = (row[0], row[1], xp[1], row[3], xp[0]) + tuple(row[5:])
    age = clk[0] - int(row[2])
    ab, pot, aa = AC._make_abilities(g, req, age, req)
    from club import owner_talks as OT
    new_id = OT.reserve_id(conn, team_id, "assistant", clk[0], f"{clk[1]}:{manager_key}")
    names = OR._player_names(conn, [row[4]]) if row[4] else {}
    return {"source": "new", "id": None, "new_id": new_id, "spec": (row, ab, pot, aa), "name": names.get(row[4]) or OT.code(new_id),
            "age": age, "ability": aa}


ASST_SOURCE_KO = {"own": "새 감독의 사단", "free": "무직 수석", "youth": "우리 유스 감독", "new": "신규"}


def _insert_person(c, spec, status, mid=None):
    from club import owner_talks as OT
    row, ab, pot, aa = spec
    mid = OT.insert_manager(c, row, mid)
    c.execute("""UPDATE managers SET status=?, contract_until=0, jobless_since=NULL, manager_ability=?, manager_potential=?,
                 assistant_ability=? WHERE id=?""", (status, ab, pot, aa, mid))
    return mid


def close_assistant(c, link_id, manager_id, end_year, year, reason, level=None):
    """수석 재임을 닫고 무직으로 — 승격이면 재임만 닫는다(reason 'promoted')."""
    c.execute("UPDATE team_assistants SET end_year=?, end_reason=? WHERE id=?", (end_year, reason, link_id))
    if reason != "promoted":
        c.execute("UPDATE managers SET status='asst_free', jobless_since=? WHERE id=? AND status='assistant' AND retired=0",
                  (year, manager_id))


def hold_assistant(c, plan):
    """비시즌 예약 — 새 수석이 연말까지 다른 데로 가지 않게 잡아 둔다. 반환: managers.id. 우리 유스 감독은 연말까지 유스를 맡는다."""
    from club import owner_manager as OM
    if plan["source"] == "new":
        return _insert_person(c, plan["spec"], OM.RESERVED, plan["new_id"])
    if plan["source"] in ("own", "free"):
        c.execute("UPDATE managers SET status=? WHERE id=?", (OM.RESERVED, plan["id"]))
    return plan["id"]


def seat_assistant(c, team_id, plan, manager_id, start_year, level, clk=None):
    """새 수석을 앉힌다. 우리 유스 감독이면 유스 자리를 닫는다 — clk가 있으면(시즌 중) 그 자리도 바로 채우고, 없으면(연도 전환)
    바로 뒤 유스 감독 처리(youth_coach.offseason_pass ⓪·⑤)가 닫고 채운다."""
    from manager import assistant_coach as AC
    mid = plan["id"] if plan["id"] is not None else _insert_person(c, plan["spec"], "assistant", plan["new_id"])
    if plan["source"] == "youth" and clk is not None:
        s = next(x for x in youth_seats(c, team_id) if x["manager_id"] == mid)
        k = contract(c, s["team_id"], s["seat"])
        leave_line(c, team_id, s["team_id"], s["seat"], mid, _salary_in(k["pay_log"], clk[0]) if k else 0, clk)
        c.execute("UPDATE youth_coach_links SET end_year=?, end_reason='to_assistant' WHERE id=?", (clk[0] - 1, s["link_id"]))
        cs = youth_candidates(team_id, s["team_id"], s["seat"], c, clk, family=False)     # 가족은 구단주가 직접 고를 때만
        _seat_youth(c, team_id, s, cs[0], clk)
    c.execute("UPDATE managers SET status='assistant', jobless_since=NULL WHERE id=?", (mid,))
    AC._open(c, start_year, [(mid, ("club", int(team_id)), level, manager_id)])
    return mid


def promised(conn):
    """예약된 감독 교체에서 다음 수석으로 정해진 사람 {manager id} — 우리 유스 감독이면 연말까지 유스 자리에 있다."""
    from club import owner_manager as OM
    return {int(o["new_asst_id"]) for o in OM.pending_orders(conn).values() if o.get("new_asst_id")}


def apply_assistant(c, o, manager_id, level, year):
    """연도 전환 — 예약된 감독이 앉은 직후 그 팀 수석을 정한 대로 맞춘다. 뒤이은 수석 시장은 '이미 맞는 자리'로 보고 건드리지 않는다."""
    tid = int(o["team_id"])
    a = _open_assistant(c, tid)
    if a:
        st = c.execute("SELECT status FROM managers WHERE id=?", (a[0],)).fetchone()[0]
        if a[0] == int(manager_id):
            close_assistant(c, a[1], a[0], year, year, "promoted")
        elif o.get("asst_keep") and st == "assistant":
            c.execute("UPDATE team_assistants SET under_manager_id=? WHERE id=?", (manager_id, a[1]))
            return
        else:
            close_assistant(c, a[1], a[0], year, year, "replaced" if st == "assistant" else "hired_manager")
    nid = o.get("new_asst_id")
    r = c.execute("SELECT status, retired FROM managers WHERE id=?", (nid,)).fetchone() if nid else None
    if r and not r[1] and r[0] in ("reserved", "youth"):
        plan = {"source": "youth" if r[0] == "youth" else "free", "id": int(nid)}
    else:                                              # 그사이 다른 데로 간 경우(유스 감독이 감독이 됨 등) — 같은 규칙으로 다시
        plan = next_assistant(c, tid, int(manager_id), (year, 52, 364), exclude=[a[0] if a else None, manager_id])
    seat_assistant(c, tid, plan, int(manager_id), year, level)


# ════════════════════════════════════════════════════════════════
# 유스 감독 교체
# ════════════════════════════════════════════════════════════════
def _youth_seat(conn, vy_id, seat):
    r = conn.execute("SELECT parent_team_id FROM teams WHERE id=? AND classification_status='VIRTUAL_YOUTH'", (vy_id,)).fetchone()
    owner = int(r[0]) if r and r[0] else None
    if owner is None or owner not in _owned(conn):
        return None, None
    return owner, next((s for s in youth_seats(conn, owner) if s["team_id"] == int(vy_id) and s["seat"] == seat), None)


# ── 다음 해 부임 예약(다른 구단 현직 유스 감독) ──
def arrivals(conn):
    """{(가상 유스팀 id, 자리): {"id"(계약 줄), "owner", "manager_id", "until", "years", "salary", **hire}} — 없으면 빈 dict.
    hire: {"team"(원소속), "comp"(보상금), "reason"(지금 감독이 떠나는 사유)}"""
    try:
        rows = conn.execute("SELECT id, owner_id, team_id, seat, manager_id, sign_year, until, pay_log, COALESCE(hire,'{}') "
                            "FROM club_staff_contracts WHERE active=? ORDER BY id", (PENDING,)).fetchall()
    except sqlite3.OperationalError:
        return {}
    return {(int(r[2]), r[3]): dict(json.loads(r[8]), id=int(r[0]), owner=int(r[1]), manager_id=int(r[4]), until=int(r[6]),
                                    years=int(r[6]) - int(r[5]) + 1, salary=_salary_in(r[7], int(r[5])), year=int(r[5])) for r in rows}


def hold_arrivals(conn):
    """연도 전환의 시작(owner_talks.signed_players — 감독 시장보다 먼저) — 예약된 사람을 묶는다(YOUTH_HELD). 예약이 없으면 아무것도 안 한다."""
    for o in arrivals(conn).values():
        conn.execute("UPDATE managers SET status=? WHERE id=? AND status='youth' AND retired=0", (YOUTH_HELD, o["manager_id"]))


def _cancel_arrival(conn, o, year):
    """옮길 수 없게 된 예약 — 묶은 것을 풀고 보상금을 돌려준다."""
    from club import club_owner as CO
    conn.execute("UPDATE club_staff_contracts SET active=0 WHERE id=?", (o["id"],))
    conn.execute("UPDATE managers SET status='youth' WHERE id=? AND status=? AND retired=0", (o["manager_id"], YOUTH_HELD))
    if o.get("comp"):
        conn.execute("UPDATE my_player SET total_assets = total_assets + ? WHERE id=1", (o["comp"],))
    CO._log(f"🏟️ 유스 감독 부임 취소 — {o.get('team') or '-'} 감독이 올 수 없게 돼 보상금 {CO._fmt(o.get('comp') or 0)}을 돌려받음", year)


def _drop_stale(conn, year):
    """새해 1주 — 부임할 해가 됐는데 남아 있는 예약을 정리한다(연도 전환의 유스 감독 처리가 실패했을 때만 생긴다)."""
    old = [o for o in arrivals(conn).values() if o["year"] <= year]
    for o in old:
        _cancel_arrival(conn, o, year)
    return len(old)


def seat_arrivals(conn, year, keys, title_of):
    """연도 전환 — 유스 감독 처리(youth_coach.offseason_pass)가 떠남·은퇴·시장보다 먼저 부른다. 예약된 사람을 새 자리로 옮기고, 지금
    감독은 무직으로 보낸다(위약금은 정할 때 냈다). 떠난 자리는 같은 처리의 유스 시장이 채운다. 옮길 수 없으면(정상이면 없음 — 그 사람이
    없어졌거나 자리가 없어짐) 보상금을 돌려주고 자리는 시장에 맡긴다. keys: 지금 있는 자리 집합, title_of(자리) → 직함.
    반환: 이번에 앉은 managers.id 집합(올해 은퇴 추첨에서 뺀다)."""
    from club import club_owner as CO
    from club import owner_manager as OM
    from youth import youth_coach as YC
    seated = set()
    for k, o in sorted(arrivals(conn).items()):
        mid = o["manager_id"]
        st = conn.execute("SELECT status, retired FROM managers WHERE id=?", (mid,)).fetchone()
        src = conn.execute("SELECT id FROM youth_coach_links WHERE manager_id=? AND end_year IS NULL", (mid,)).fetchall()
        name = conn.execute("SELECT name FROM teams WHERE id=?", (o["owner"],)).fetchone()
        name = name[0] if name else str(o["owner"])
        if k not in keys or not src or not st or st[1] or st[0] not in ("youth", YOUTH_HELD):
            _cancel_arrival(conn, o, year)
            continue
        YC._close(conn, year, [(int(r[0]), "moved") for r in src])
        for lid, old in conn.execute("SELECT id, manager_id FROM youth_coach_links WHERE team_id=? AND seat=? AND end_year IS NULL",
                                     k).fetchall():
            YC._close(conn, year, [(lid, o.get("reason") or "sacked")])
            conn.execute("UPDATE managers SET status='youth_free', jobless_since=? WHERE id=? AND status='youth'", (year, old))
        title = title_of(k)
        YC._open(conn, year, [(mid, k, title, _youth_level(conn, o["owner"], k[1]), "moved")])
        conn.execute("UPDATE managers SET status='youth', jobless_since=NULL WHERE id=?", (mid,))
        lg = conn.execute("SELECT COALESCE(league_id, join_league_id) FROM teams WHERE id=?", (o["owner"],)).fetchone()
        conn.execute("UPDATE club_staff_contracts SET active=0 WHERE team_id=? AND seat=? AND active=1", k)
        conn.execute("UPDATE club_staff_contracts SET active=?, league_id=? WHERE id=?",
                     (int(o["owner"] in _owned(conn)), lg[0] if lg else None, o["id"]))
        seated.add(mid)
        CO._log(f"🏟️ 유스 감독 부임: {OM._name(conn, mid)}({o.get('team') or '-'}) → {name} {title} ({o['years']}년)", year)
    return seated


# ── U-18·U-21 경력자 후보 ──
def _served(first_year, clk):
    """그 자리에서 끝까지 치른 시즌 수 — 시즌 중이면 올해는 아직 안 센다."""
    return (clk[0] if _over(clk) else clk[0] - 1) - int(first_year) + 1


def _youth_until(mid, first_year, year):
    """소유하지 않은 구단 유스 감독의 계약 만료 연도 — 첫 시즌부터 1~3년(사람마다 고정)씩 이어 간다고 본다."""
    n = 1 + zlib.crc32(f"youth_term:{mid}".encode()) % YOUTH_FIRST_YEARS
    first = min(int(first_year), int(year))
    return first + n * ((int(year) - first) // n + 1) - 1


def _signed_pay(conn, team_id, seat, manager_id, year):
    """소유 구단에서 실제로 맺은 코치 계약이 그 해를 덮으면 (연봉 천원, 계약 N년, 시작, 만료, True), 없으면 None."""
    try:
        r = conn.execute("""SELECT sign_year, until, pay_log FROM club_staff_contracts WHERE team_id=? AND seat=? AND manager_id=?
                            AND active<>? AND sign_year<=? AND until>=? ORDER BY id DESC LIMIT 1""",
                         (team_id, seat, manager_id, PENDING, year, year)).fetchone()
    except sqlite3.OperationalError:
        return None
    return (_salary_in(r[2], int(year)), int(r[1]) - int(r[0]) + 1, int(r[0]), int(r[1]), True) if r else None


_NAT_REQ = {}       # 대표팀 수석 자리의 요구 능력 — 전 세계 팀 전력을 모아 0.5초쯤 걸려서 같은 세이브·같은 주 안에서만 다시 쓴다(화면 전용)


def _nation_req(conn, kind, country_id, country):
    from database import get_world_salt
    from manager import assistant_coach as AC
    w = tuple(conn.execute("SELECT current_year, current_week FROM season_state WHERE id=1").fetchone()) + (get_world_salt(),)
    if _NAT_REQ.get("when") != w:
        _NAT_REQ.clear()
        _NAT_REQ["when"] = w
    k = (kind, int(country_id))
    if k not in _NAT_REQ:
        _NAT_REQ[k] = AC._Req(conn).coach((kind, country_id), {"country": country})
    return _NAT_REQ[k]


def assistant_pay_for_year(conn, kind, place_id, country, manager_id, first_year, year):
    """[2026-12-23 신민용 요청 — 세계 축구 기록실 수석코치 연도 펼침] 그 수석의 year 시즌 (연봉 천원, 계약 N년, 시작, 만료, 실제 계약
    기록이면 True). 그 해 감독의 연봉 기록이 없으면(공석 등) None. 읽기 전용. kind: club(place_id = 팀) / nation·u23(place_id = 나라).
      · 소유 구단에서 맺은 계약이 그 해를 덮으면 그 기록 그대로.
      · 없으면 소유 구단 수석과 같은 식 — 그 해 모신 감독의 연봉 × 40%(산하팀 33%) × 능력 보정. 계약은 감독 계약과 같이 끝난다(sync와
        같은 규칙 — 감독보다 늦게 왔으면 온 해부터). 대표팀·U-23도 1군 수석 비율. 능력 보정은 지금 능력·지금 자리 수준으로 본다."""
    import world_browser as wb
    from manager import assistant_coach as AC
    rate = RATE_ASSISTANT
    if kind == "club":
        k = _signed_pay(conn, place_id, "assistant", manager_id, year)
        if k:
            return k
        r = conn.execute("SELECT classification_status, parent_team_id FROM teams WHERE id=?", (place_id,)).fetchone()
        if r and r[0] == "AFFILIATE" and r[1]:
            rate = RATE_B_ASSISTANT
    pay = wb.seat_manager_pay(conn, kind, place_id, year)
    if not pay or not pay[0]:
        return None
    if kind == "club":
        mult = coach_mult(conn, None, {"team_id": place_id, "seat": "assistant"}, manager_id, year)
    else:
        r = conn.execute("SELECT COALESCE(assistant_ability,0) FROM managers WHERE id=?", (manager_id,)).fetchone()
        mult = ability_mult(AC.coach_gap(r[0], _nation_req(conn, kind, place_id, country))) if r and r[0] else 1.0
    start, until = max(int(pay[2]), int(first_year)), int(pay[3])
    return max(1, int(round(pay[0] * rate * mult))), max(1, until - start + 1), start, until, False


def youth_pay_for_year(conn, owner, vy_id, seat, title, manager_id, first_year, year):
    """[2026-12-23 신민용 요청 — 세계 축구 기록실 유스 감독 연도 펼침] 그 유스 감독의 year 시즌
    (연봉 천원, 계약 N년, 시작, 만료, 실제 계약 기록이면 True). 읽기 전용.
      · 소유 구단에서 맺은 계약(club_staff_contracts)이 그 해를 덮으면 그 기록 그대로 — 끝난 계약도(부임 예약 중인 것은 뺀다).
      · 없으면(소유하지 않은 구단, 사기 전 시즌) 유스 감독 영입 창·구매 확인 창과 같은 식 — 1군 감독 연봉 × 직함 비율 ×
        능력 보정(coach_salary). 계약 기간은 _youth_until, 연봉은 계약 첫 시즌 값으로 계약 내내 고정(소유 구단 계약과 같은 원칙).
        능력 보정은 지금 구단 수준으로 본다."""
    k = _signed_pay(conn, vy_id, seat, manager_id, year)
    if k:
        return k
    s = {"team_id": vy_id, "seat": seat, "title": title, "manager_id": manager_id}
    until = _youth_until(manager_id, first_year, year)
    n = 1 + zlib.crc32(f"youth_term:{manager_id}".encode()) % YOUTH_FIRST_YEARS
    start = until - n + 1
    return coach_salary(conn, owner, s, start), n, start, until, False


def _working_youth(conn, owner, vy_id, seat, nat, expected, clk, fam_ids=()):
    """이 자리로 올 수 있는 현직 유스 감독 — ([우리 구단], [다른 구단]). 같은 나라 · 지금 자리 YOUTH_TITLE_MIN_YEARS년 이상 · 지금보다
    낮은 자리 · 능력 ±15(AI 유스 시장과 같은 조건). 다른 구단은 44~52주에만, 내가 가진 다른 구단·이미 옮기기로 한 사람·내년에 강제
    은퇴 나이인 사람은 뺀다. [{id, team, team_id, seat, title, level, first, until}] 능력순."""
    from club import owner_manager as OM
    from database import get_game_start_year
    owned, gsy, lv = set(_owned(conn)), int(get_game_start_year()), _youth_level(conn, owner, seat)
    arr = arrivals(conn)
    busy = {o["manager_id"] for o in arr.values()} | promised(conn)
    mine, other, far = [], [], set()
    for r in conn.execute(
            f"""SELECT m.id, l.team_id, l.seat, l.title, l.start_year, t.parent_team_id, p.name, m.birth_year,
                      COALESCE(m.youth_seed,0) AND l.id = (SELECT MIN(x.id) FROM youth_coach_links x WHERE x.manager_id=m.id), m.assistant_ability
               FROM youth_coach_links l JOIN managers m ON m.id=l.manager_id JOIN teams t ON t.id=l.team_id
               JOIN teams p ON p.id=t.parent_team_id
               WHERE l.end_year IS NULL AND m.status='youth' AND m.retired=0 AND m.nationality=? AND COALESCE(m.assistant_ability,0)>0
                 AND (ABS(m.assistant_ability-?)<=? OR (m.assistant_ability>? AND m.id IN ({OM._ids(fam_ids)}))) ORDER BY m.assistant_ability DESC, m.id""",
            (nat, expected, C.ASSISTANT_FREE_MAX_GAP, expected)).fetchall():
        mid, par, sy = int(r[0]), int(r[5]), int(r[4] or 0)
        same = par == int(owner)
        if mid in busy or (par in owned and not same) or (same and (int(r[1]), r[2]) in arr) or (not same and not OM.club_window(clk)):
            continue
        first = sy if r[8] and sy == gsy else sy + 1
        if _served(first, clk) < C.YOUTH_TITLE_MIN_YEARS or (not same and r[7] and clk[0] + 1 - int(r[7]) >= C.manager_retire_hard_age()):
            continue
        cur = _youth_level(conn, par, r[2])
        if cur >= lv:
            continue
        (mine if same else other).append({"id": mid, "team": f"{r[6]} {r[3]}", "team_id": int(r[1]), "parent": par, "seat": r[2],
                                          "title": r[3], "level": cur, "first": first,
                                          "until": None if same else _youth_until(mid, first, clk[0])})
        if abs(r[9] - expected) > C.ASSISTANT_FREE_MAX_GAP:
            far.add(mid)
    # 능력이 높은 가족(차이 15 초과)은 다른 사람을 밀어내지 않게 뒤에 덧붙인다
    return mine, [x for x in other if x["id"] not in far][:FREE_LIMIT] + [x for x in other if x["id"] in far]


def _youth_comp(conn, x, clk):
    """다른 구단 유스 감독의 보상금 내역(severance와 같은 형식) = 남은 계약 × 그 자리의 다음 시즌 연봉."""
    from club import owner_manager as OM
    sal = coach_salary(conn, x["parent"], {"team_id": x["team_id"], "seat": x["seat"], "title": x["title"], "manager_id": x["id"]},
                       pay_year(clk))
    left = max(0, x["until"] - clk[0])
    return {"manager_id": x["id"], "until": x["until"], "salary": sal, "weeks": 0, "seasons": left, "fee": OM.fee_amount(sal, 0, left),
            "in_season": False}


def _careered(conn, owner, vy_id, seat, nat, expected, clk, fam_ids, cur):
    """U-18·U-21의 경력자 후보 — 승격 · 현직(44~52주) · 무직 유스 감독 · 무직 수석코치. 능력 ±15 안의 사람 전부(추리기는 부른 쪽).
    반환: ([후보], {id: (지금 자리 수준, 무직 햇수)})"""
    from club import owner_manager as OM
    out, career = [], {}

    def add(source, ids, note, **kw):
        bf = OM.briefs(conn, ids, clk[0])
        for m in ids:
            b = bf[m]
            out.append({"source": source, "key": m, "cand": f"mgr:{m}", "new_id": m, "name": b["display_name"],
                        "nationality": b["nationality"], "age": b["age"], "ability": b["coach"], "note": note(m),
                        **{k: f(m) for k, f in kw.items()}})
    mine, other = _working_youth(conn, owner, vy_id, seat, nat, expected, clk, fam_ids)
    at = {x["id"]: x for x in mine + other}
    career.update({m: (x["level"], 0) for m, x in at.items()})
    add("own", [x["id"] for x in mine], lambda m: f"우리 구단 {at[m]['title']} 감독 · {_served(at[m]['first'], clk)}시즌", club=at.get)
    comp = {x["id"]: _youth_comp(conn, x, clk) for x in other}
    add("club", [x["id"] for x in other], lambda m: f"{at[m]['team']} 감독 · {_served(at[m]['first'], clk)}시즌 · 계약 ~{at[m]['until']}년",
        club=at.get, comp=comp.get)
    for source, status, label in (("free", "youth_free", "무직 유스 감독"), ("asst", "asst_free", "무직 수석코치")):
        js = {int(r[0]): r[1] for r in conn.execute(
            """SELECT id, jobless_since FROM managers WHERE retired=0 AND status=? AND nationality=? AND COALESCE(assistant_ability,0)>0
               AND ABS(assistant_ability-?)<=? ORDER BY assistant_ability DESC, id""",
            (status, nat, expected, C.ASSISTANT_FREE_MAX_GAP)).fetchall()
            if int(r[0]) not in fam_ids and not (cur and cur["manager_id"] == int(r[0]))}
        ids = list(js)[:FREE_LIMIT]
        career.update({m: (None, max(0, clk[0] - int(js[m])) if js[m] else 0) for m in ids})
        add(source, ids, lambda m, s=label: s + (f" · {js[m]}년~" if js[m] else ""))
    return out, career


def youth_candidates(owner, vy_id, seat, conn, clk, family=True):
    """유스 감독 후보. [{source, key, cand, name, nationality, age, ability, note, record, new_id, terms(희망 조건·협상 상태),
    spec/family/club/comp}] 세계는 바꾸지 않는다(커밋은 부른 쪽).
      · U-15: 가족 → 무직 유스 감독(같은 국적·능력이 자리에 맞는 사람, 능력순) → 신인 3명, 수준에 맞는 사람만(owner_manager.fit_only — 가족은 능력이 높은 쪽 제한이 없다).
      · U-18·U-21: 가족 → 경력자(_careered) → 맞는 경력자가 YOUTH_ENOUGH명이 안 되면 그만큼만 신인.
      · family=False는 자리를 저절로 채울 때 — 예전 규칙 그대로, 가족 없이, 추리지 않고."""
    from manager import assistant_coach as AC
    from club import owner_manager as OM
    from club import owner_records as OR
    from club import owner_talks as OT
    from youth import youth_coach as YC
    from database import build_manager_row
    lap = OM._Lap()
    nat, req = _nation(conn, owner), _youth_req(conn, owner, seat, clk[0])
    cur = next((s for s in youth_seats(conn, owner) if s["team_id"] == int(vy_id) and s["seat"] == seat), None)
    y = pay_year(clk)
    base = base_salary(conn, owner, y)
    out, fam_ids, jobless = [], OT.family_ids(conn)[1], {}
    expected = AC.coach_center(req)
    senior = bool(family and cur and cur["title"] != "U-15")
    career, need, gap = {}, ROOKIES, None
    for f in (OT.family_candidates(conn, "youth", clk) if family else ()):
        mid = f["manager_id"]
        out.append({"source": "family", "key": mid or -f["fid"], "cand": f"mgr:{mid}" if mid else f"family:{f['fid']}",
                    "new_id": mid or OT.reserve_id(conn, vy_id, seat, clk[0], f"family:{f['fid']}"), "name": f["name"],
                    "nationality": f["nat"], "age": f["age"], "ability": f["ability"], "note": f["note"], "family": f,
                    "record": ("player", f["player_id"]) if f["player_id"] else None})
    lap("가족")
    if senior:
        exp, career = _careered(conn, owner, vy_id, seat, nat, expected, clk, fam_ids, cur)
        gap = OM.FIT_GAPS[0] if sum(abs(x["ability"] - expected) <= OM.FIT_GAPS[0] for x in exp) >= OM.FIT_ENOUGH else OM.FIT_GAPS[-1]
        need = max(0, YOUTH_ENOUGH - len(OM.fit_only(exp, expected)))         # 신인 수는 예전 기준으로 — 능력이 높은 가족은 세지 않는다
        exp = OM.fit_only(exp, expected, fam_ids)
        order = {k: i for i, k in enumerate(YOUTH_SOURCE_KO)}
        out = [x for x in out if abs(float(x["ability"] or 0) - expected) <= gap or OM.over_family(x, expected)] + sorted(exp, key=lambda x: order[x["source"]])
        lap("경력자")
    free = []
    for mid, ab, js in () if senior else conn.execute(
            """SELECT id, COALESCE(assistant_ability,0), jobless_since FROM managers WHERE retired=0 AND status='youth_free'
               AND nationality=? ORDER BY COALESCE(assistant_ability,0) DESC, id""", (nat,)).fetchall():
        if not ab or abs(AC.coach_gap(ab, req)) > C.ASSISTANT_FREE_MAX_GAP or (cur and cur["manager_id"] == mid) or mid in fam_ids:
            continue
        jobless[int(mid)] = max(0, clk[0] - int(js)) if js else 0
        free.append(int(mid))
        if len(free) >= FREE_LIMIT:
            break
    bf = OM.briefs(conn, free, clk[0])
    for mid in free:
        b = bf[mid]
        out.append({"source": "free", "key": mid, "cand": f"mgr:{mid}", "new_id": mid, "name": b["display_name"],
                    "nationality": b["nationality"], "age": b["age"], "ability": b["coach"], "note": "무직 유스 감독"})
    lap("무직")
    n = conn.execute("SELECT COUNT(*) FROM club_staff_contracts WHERE team_id=? AND seat=? AND sign_year>=?",
                     (vy_id, seat, clk[0])).fetchone()[0]
    g, crng = _rng("own_youth", clk[0], vy_id, seat, n), _rng("own_youth_c", clk[0], vy_id, seat, n)
    pool = OM._explayers(conn, nat, clk[0], C.YOUTH_EXPLAYER_AGE) if need else {}
    fam = {int(owner)} | {int(r[0]) for r in conn.execute("SELECT id FROM teams WHERE parent_team_id=?", (owner,))}
    pids = [x[0] for x in pool.get(nat, ())]
    home = {int(owner): {int(r[0]) for i in range(0, len(pids), 500) for r in conn.execute(
        f"SELECT id, last_team_id FROM ai_players_retired WHERE id IN ({','.join('?' * len(pids[i:i + 500]))})",
        pids[i:i + 500]) if r[1] in fam}}
    taken, rows = set(), []
    for _i in range(YOUTH_ENOUGH * 6 if senior else ROOKIES):      # senior: 맞는 사람이 need명 찰 때까지(번호 = 만든 순서, 늘 같다)
        if senior and sum(abs(r[4] - expected) <= gap for r in rows) >= need:
            break
        row = build_manager_row(g, nat, clk[0], age_range=(C.MANAGER_ROOKIE_AGE_MIN, C.MANAGER_ROOKIE_AGE_MAX))
        xp = None
        if g.random() < C.YOUTH_NEW_EXPLAYER_SHARE:
            xp = YC._take_explayer(pool, home, nat, owner, g, req, taken)
            if xp is not None:
                taken.add(xp[0])
                row = (row[0], row[1], xp[1], row[3], xp[0]) + tuple(row[5:])
        rows.append((row, xp) + YC._make_abilities(g, crng, req, clk[0] - int(row[2])))
    names = OR._player_names(conn, [r[0][4] for r in rows if r[0][4]])
    for i, (row, xp, ab, pot, aa) in enumerate(rows):
        if senior and abs(aa - expected) > gap:
            continue
        mid = OT.reserve_id(conn, vy_id, seat, clk[0], f"rookie:{n}:{i}")
        out.append({"source": "rookie", "key": i, "cand": f"rookie:{n}:{i}", "new_id": mid,
                    "name": names.get(row[4]) or OT.code(mid), "nationality": nat, "age": clk[0] - int(row[2]), "ability": aa,
                    "note": ("우리 구단 은퇴 선수" if xp[2] else "은퇴 선수 출신") if xp else "비선출",
                    "record": ("player", row[4]) if row[4] else None,
                    "spec": (row, ab, pot, aa), "origin": ("explayer_home" if xp[2] else "explayer") if xp else "nonplayer"})
    lap("신인·은퇴 선수 기록")
    if family and not senior:
        out = OM.fit_only(out, expected)
    recs = OT.manager_records(conn, [x["key"] for x in out if x["cand"].startswith("mgr:")])
    cap = youth_cap(conn, owner, y)
    for x in out:
        if x["cand"].startswith("mgr:"):
            x["record"] = recs.get(x["key"])
        ask = coach_salary(conn, owner, cur, y, mult=ability_mult(x["ability"] - expected), base=base, cap=cap) if cur else 1
        if x["source"] == "club":           # 지금 받는 것보다 적게 부르지 않는다(유스 감독 연봉의 위 끝은 그대로)
            ask = _capped(max(ask, x["comp"]["salary"]), cap, cur["title"])
        lv, idle = career.get(x["key"], (None, 0)) if x["cand"].startswith("mgr:") else (None, 0)
        x["terms"] = OT.terms(conn, vy_id, seat, clk[0], x["cand"], ask, x["age"],
                              OT.willingness(x["ability"], expected, _youth_level(conn, owner, seat) if lv else 0.0, lv,
                                             jobless.get(x["key"], 0) or idle),
                              family=x["source"] == "family" or x["key"] in fam_ids and x["source"] in ("own", "club"))
    lap("희망 조건")
    return out


def _seat_youth(c, owner, s, cand, clk):
    """유스 자리에 새 사람 — 시즌 중이면 올해부터, 시즌 뒤면 다음 해부터 그 자리 감독으로 기록된다(youth_coach 연도 규칙: 첫 해 =
    start_year + 1)."""
    from club import owner_talks as OT
    from youth import youth_coach as YC
    if cand["source"] == "rookie":
        mid = _insert_person(c, cand["spec"], "youth", cand["new_id"])
    elif cand["source"] == "family":
        mid = OT.hire_family(c, cand["family"], owner, clk[0], cand["new_id"], _over(clk))
    else:
        mid = cand["key"]
    c.execute("UPDATE managers SET status='youth', jobless_since=NULL WHERE id=?", (mid,))
    YC._open(c, clk[0] if _over(clk) else clk[0] - 1,
             [(mid, (s["team_id"], s["seat"]), s["title"], _youth_level(c, owner, s["seat"]),
               cand.get("origin") or ("moved" if cand["source"] == "own" else "rehired"))])
    return mid


def _promise_youth(c, owner, s, cand, sv, clk):
    """다른 구단 현직과 합의 — 다음 해 부임 예약을 적는다(계약 줄 active 2). 그 사람은 연말까지 지금 자리에 있다."""
    t, y = cand["terms"], pay_year(clk)
    lid = c.execute("SELECT COALESCE(league_id, join_league_id) FROM teams WHERE id=?", (owner,)).fetchone()[0]
    hire = {"team": cand["club"]["team"], "comp": cand["comp"]["fee"], "reason": "sacked" if sv["seasons"] else "contract_end"}
    c.execute("""INSERT INTO club_staff_contracts(owner_id, team_id, seat, manager_id, sign_year, until, pay_log, league_id, active, rule,
                 hire) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
              (owner, s["team_id"], s["seat"], cand["key"], y, y + t["years"] - 1, f"{y}:{t['salary']}", lid, PENDING, RATE_RULE,
               json.dumps(hire, ensure_ascii=False)))


def change_youth_coach(vy_id, seat, source, key, conn=None):
    """유스 감독 교체 — 다른 구단 현직("club")은 다음 해 부임 예약, 나머지는 언제나 바로. 계약은 그 후보의 지금 협상 조건대로.
    {"ok", "reason", "fee"(위약금 + 보상금), "comp", "manager_id", "mode": now/next}. 돈은 개인 자산에서, 모자라면 아무것도 안 바뀐다."""
    from club import club_owner as CO
    from club import owner_manager as OM
    conn, own = OM._with_conn(conn)
    try:
        owner, s = _youth_seat(conn, vy_id, seat)
        if not s:
            return OM._fail("소유한 구단의 유스 자리가 아님")
        if (s["team_id"], seat) in arrivals(conn):
            return OM._fail("이미 새 감독이 정해져 있음 — 다음 시즌에 부임")
        clk = refresh(conn)
        if s["manager_id"] and s["manager_id"] in promised(conn):
            return OM._fail("다음 시즌 수석코치로 정해진 사람 — 연말에 옮기면 유스 자리는 자동으로 채워짐")
        cand = next((x for x in youth_candidates(owner, vy_id, seat, conn, clk)
                     if x["source"] == source and x["key"] == int(key)), None)
        if not cand:
            return OM._fail("지금은 선임할 수 없는 후보")
        t = cand["terms"]
        if t["broken"]:
            return OM._fail("협상이 결렬된 후보 — 올해는 데려올 수 없음")
        sv = coach_severance(conn, s["team_id"], seat, clk)
        comp, late = cand["comp"]["fee"] if source == "club" else 0, source == "club"
        if CO._assets(conn) < sv["fee"] + comp:
            return OM._fail("자산 부족", fee=sv["fee"] + comp)
        y, over = clk[0], _over(clk)
        old = OM._name(conn, s["manager_id"]) if s["manager_id"] else "공석"
        c = conn.cursor()
        try:
            if not late:
                leave_line(c, owner, s["team_id"], seat, s["manager_id"],
                           _salary_in((contract(c, s["team_id"], seat) or {}).get("pay_log"), y), clk)
            if sv["fee"]:
                OM.pay_fee(c, owner, clk, sv["fee"], f"{s['title']} 감독 {old}")
            if comp:
                OM.pay_fee(c, owner, clk, comp, f"{cand['club']['team']} 감독 {cand['name']} 보상금")
            if source == "own":             # 떠나는 아래 단계 자리 — 일한 몫을 적고 재임·계약을 닫는다(위약금 없음, 그 자리는 공석)
                fr = next(x for x in youth_seats(c, owner) if x["manager_id"] == cand["key"])
                leave_line(c, owner, fr["team_id"], fr["seat"], cand["key"],
                           _salary_in((contract(c, fr["team_id"], fr["seat"]) or {}).get("pay_log"), y), clk)
                c.execute("UPDATE youth_coach_links SET end_year=?, end_reason='moved' WHERE id=?", (y if over else y - 1, fr["link_id"]))
                c.execute("UPDATE club_staff_contracts SET active=0 WHERE team_id=? AND seat=? AND active=1", (fr["team_id"], fr["seat"]))
            if late:
                _promise_youth(c, owner, s, cand, sv, clk)
            if s["manager_id"] and not late:
                c.execute("UPDATE youth_coach_links SET end_year=?, end_reason=? WHERE id=?",
                          (y if over else y - 1, "sacked" if sv["weeks"] or sv["seasons"] else "contract_end", s["link_id"]))
                c.execute("UPDATE managers SET status='youth_free', jobless_since=? WHERE id=? AND status='youth'", (y, s["manager_id"]))
            mid = cand["key"] if late else _seat_youth(c, owner, s, cand, clk)
            if not late:
                _sign(c, owner, dict(s, manager_id=mid), pay_year(clk) + t["years"] - 1, pay_year(clk), t["salary"])
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        CO._log(f"🏟️ {conn.execute('SELECT name FROM teams WHERE id=?', (owner,)).fetchone()[0]} {s['title']} 감독 교체: {old} → "
                f"{cand['name']} ({t['years']}년 · 연봉 {CO._fmt(t['salary'])})"
                + (f"  위약금 -{CO._fmt(sv['fee'])}" if sv["fee"] else "")
                + (f"  {cand['club']['team']} 보상금 -{CO._fmt(comp)}" if comp else "") + (" — 다음 시즌부터" if late else "")
                + (f" · {fr['title']} 감독 자리는 공석" if source == "own" else ""), clk[0], clk[1])
        CO.save_soon()
        return {"ok": True, "fee": sv["fee"] + comp, "comp": comp, "manager_id": mid, "years": t["years"], "salary": t["salary"],
                "mode": "next" if late else "now"}
    finally:
        if own:
            conn.close()


def keep_seats(conn):
    """연도 전환 유스 감독 처리에서 '이유 없이 떠남' 추첨을 빼는 자리 {(가상 유스팀 id, 자리)} — 소유 구단에서 계약이 다음 시즌까지
    남은 유스 감독과, 계약이 이번 시즌까지인 가족(감독처럼 자동 재계약). 소유 구단이 없으면 빈 집합."""
    try:
        y = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()[0]
        return {(int(a), b) for a, b in conn.execute(
            "SELECT team_id, seat FROM club_staff_contracts WHERE active=1 AND seat<>'assistant' AND (until>? OR manager_id IN "
            "(SELECT manager_id FROM family_members WHERE manager_id IS NOT NULL AND is_player=0))", (y,))}
    except (sqlite3.OperationalError, TypeError):
        return set()