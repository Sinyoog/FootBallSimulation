# -*- coding: utf-8 -*-
"""owner_manager.py — 구단주의 감독 교체(경질·위약금·후보·부임). [2026-12-22 신설 — 구단 운영 2단계, 신민용 확정]

확정 규칙
  · 시즌 중·비시즌 언제나 교체할 수 있다. 소유 구단의 1군과 B군 감독 모두.
  · 위약금 = 남은 계약 기간 × 지금 연봉. 구단주 개인 자산(my_player.total_assets)에서 낸다. 모자라면 교체 불가.
  · 후보는 무직 → 신인 → 자기 팀 수석코치 승격.
  · [2026-12-23] 다른 구단 현직 감독(source "club", _club_managers) — 원소속 구단에 남은 계약만큼 보상금(위약금과 같은 식)을 내고
    합의하면 pending 예약만 남는다. 그 감독은 연말까지 원소속 구단 감독(status 'club')이고, 연도 전환의 감독 시장이 시즌 실적만 준 뒤
    보내 준다(hired_away — 재계약·경질·은퇴 판정과 다른 구단·대표팀 후보에서 빠진다). 원소속 구단은 같은 시장에서 후임을 구한다.
  · [2026-12-23] 국가대표 감독(source "nation", _nation_managers) — 예약 방식은 같고, 보내 주는 곳만 다르다: 연말 대표팀 평가
    (national_eval.evaluate_year — 클럽 감독 시장보다 먼저)가 그해 대회 실적을 준 뒤 재임을 닫고 그 자리에서 후임을 뽑는다. 그 나라의
    대회(national_manager.tournament_countries)가 끝나기 전에는 연락할 수 없다.
  · [2026-12-22 3-1 보완] 후보에 가족(자식·손자)과 은퇴를 앞둔 현역 선수를 더했다. 후보마다 희망 연봉·희망 기간이 있고 협상한
    조건으로 계약한다(owner_talks.py). 은퇴를 앞둔 선수는 시즌 중에 정해도 연말에 부임한다 — 지금 감독이 시즌을 마치므로 위약금은
    이후 시즌분만.
  · [2026-12-22] 후보는 구단 전력 ±10인 사람만(5명이 안 되면 ±15, 그래도 모자라면 있는 만큼 — fit_only). 가족도 같은 기준이고, 유스
    감독부터 경력을 쌓아야 한다(B군 3시즌 · 1군 5시즌과 30세 — owner_talks.FAMILY_MIN_SEASONS).
    [2026-12-24] 가족은 구단보다 능력이 높아도 나오고(낮은 쪽 제한은 그대로), 전력 60 이하 구단은 경력을 안 본다(FAMILY_FREE_POWER).
  · [2026-12-23 신민용 확정] 창설 준비 중 구단(founding)은 후보가 다르다(_founding_pool) — 참가할 리그의 실제 평균 전력 ±10 안에서
    하부 경험 7(무직, 최근 자리가 이 자리와 비슷하거나 낮음) · 상위 경험 5(무직, 더 높음) · 다른 구단 현직 수석코치 5(같은 나라, 감독을
    원함) · 신인 3. 무직은 자국인 먼저, 모자라면 있는 만큼만. 가족·우리 수석 승격은 이와 별도로 예전 규칙대로. 현직 감독·대표팀 감독·은퇴를
    앞둔 선수는 나오지 않는다. 현직 수석코치는 보상금이 없고, 즉시 부임이면 원래 구단 재임을 바로 닫고 연말 부임이면 그때까지 남는다 — 빈
    수석 자리는 연말 수석 시장(assistant_coach.offseason_pass)이 채운다.
  · [2026-12-22 3-1단계] 수석코치는 감독 사단이다 — 감독과 함께 떠나며 수석의 남은 계약 위약금도 합산한다. 잔류를 원하는 수석은
    구단이 허용하면 남고(수석 위약금 없음), 승격 후보는 감독을 원하는 수석만. 새 수석은 감독과 같이 정해진다. 수석의 뜻·
    후임 고르기·연봉·유스 감독 교체는 owner_staff.py.

[계약 기간의 뜻 — 2026-12-22 조사] managers.contract_until = 만료 "연도" Y. 그 계약은 Y년 시즌까지다. 리그는 모든 나라가
같은 달력(CLUB_SEASON_END_DAY = 300일, 43주차)에서 끝나고, 만료 처리는 Y년 → Y+1년 연도 전환(ai_lifecycle._manager_turnover)
에서 한다. 그래서 만료 연도와 지금 날짜만으로 남은 기간이 하나로 정해진다:
    시즌 중(300일까지) : 이번 시즌 남은 주 (43 − 주차 + 1) ÷ 43  +  이후 시즌 수 (Y − 올해)
    시즌이 끝난 뒤      : 이후 시즌 수 (Y − 올해)만 — 끝난 시즌분은 넣지 않는다. 0이면 계약 만료라 위약금 없음.
  연봉은 앞으로 받을 연봉이다 — 시즌 중이면 올해 연봉, 시즌 뒤면 다음 시즌 연봉(승강 조정 manager_salary._promotion_adjust가
  이미 반영된 값). 값은 세계 축구 기록실·명세서와 같은 world_browser._finance_manager_salary.

[언제 바뀌나]
  · 시즌 중(day ≤ 300) — 바로("now"). 기존 재임은 end_year = 올해 − 1, 새 재임은 start_year = 올해로 적는다. 감독 기록은
    한 팀 한 해에 한 명(world_browser._pick_tenure_for_year)이고 연말 평가도 그때의 현직이 받으므로, 이렇게 적어야 화면의
    "올해 감독"과 시즌 실적·평판을 받는 감독이 같은 사람(새 감독)이 된다. 경기 보정·전술 성향은 다음 경기부터 적용.
    포메이션은 시즌 전환 때만 정해지므로 이번 시즌은 그대로다.
  · 시즌 뒤(day > 300) — 위약금은 바로 내고 부임은 "next"로 예약된다. 그 시즌을 지휘한 기존 감독의 평가가 아직 안 끝났기
    때문이다(연도 전환). 연도 전환에서 기존 감독은 시즌 실적을 받은 뒤 떠나고(재계약 판정 없음), 감독 시장이 끝난 직후
    새 감독이 앉는다(apply_orders). 새 감독은 그때까지 status='reserved' — 클럽 시장·대표팀·U-23·수석 시장이 데려가지 못한다.
    돈을 이미 냈으므로 예약은 취소하거나 바꿀 수 없다(즉시 교체와 겹치지 않게 그 팀은 부임 때까지 잠긴다).

[계약 만료 — 2026-12-26 신설, 신민용 확정(1단계)] 계약 마지막 해(contract_until = 올해)가 되면 구단주에게 알리고(notice — 1주차·44주차
로그) 둘 중 하나를 고르게 한다(set_plan, 표 club_manager_plans). 고른 것은 그 감독·그해에만 유효하고, 다음 감독이 정해지기 전까지 바꿀 수 있다.
  · 재계약("renew")       : 연도 전환에서 OWNER_AUTO_RENEW_YEARS년 연장 — 아무것도 안 고른 경우와 결과가 같다(알림만 멈춘다).
  · 이번 시즌까지만("leave"): 연도 전환에서 재계약 없이 계약 만료로 떠난다(위약금 없음, end_reason 'contract_end'). 시즌 중에도 다음 감독을
    미리 정할 수 있다(change_manager(at_end=True)) — 시즌 뒤 교체와 같은 "next" 예약이라 지금 감독이 시즌을 마치고 평가도 받는다.
    다음 감독을 안 정하면 그 자리는 은퇴·이직으로 빈 자리처럼 감독 시장이 채운다(공백 없음).
  · 지금 바로 바꾸기(남은 주 위약금)는 예전 그대로 할 수 있다. AI 구단은 이 표를 읽지 않는다.

[신인] 화면에 보인 신인은 아직 사람 행이 없다(같은 날·같은 팀이면 늘 같은 후보 — 고정 난수, 창을 다시 열어도 안 바뀐다). 고른 한 명만 managers에
들어가므로 감독 인구·통계에 중복되지 않는다. 이름은 맡아 둔 번호의 MG 코드(owner_talks.reserve_id). 능력·잠재력은 감독 시장 신인과 같은 식(manager_ability._rookie_*).

[게임 진행 영향] 교체 기록(club_manager_orders)이 없으면 아래 연결부가 전부 빈 결과라 예전과 100% 같다. 전역 난수는
내 선수가 뛰는 팀의 감독을 시즌 중에 바꿀 때만 쓴다(기존 감독 취향 추첨 game_engine._roll_manager_preferences).
금액 단위는 천원."""
import random
import sqlite3
import zlib

from constants import CLUB_SEASON_END_DAY, MANAGER_ROOKIE_ABILITY_OFFSET as ROOKIE_OFFSET, day_to_week

DDL = """CREATE TABLE IF NOT EXISTS club_manager_orders(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    team_id INTEGER, year INTEGER, week INTEGER, mode TEXT, status TEXT,
    old_manager_id INTEGER, end_reason TEXT DEFAULT '',
    new_manager_id INTEGER, source TEXT, years INTEGER, fee INTEGER DEFAULT 0)"""
# [2026-12-26] 계약 마지막 해의 선택 — 구단마다 한 줄. 감독이 바뀌었거나 해가 지났으면 없는 것으로 본다(plan_of)
PLAN_DDL = """CREATE TABLE IF NOT EXISTS club_manager_plans(
    team_id INTEGER PRIMARY KEY, manager_id INTEGER, year INTEGER, week INTEGER, choice TEXT)"""
PLAN_KO = {"renew": "재계약", "leave": "이번 시즌까지만"}
# [3-1단계] 떠나는(또는 남는) 수석 · 잔류 허용 · 새 수석 · 수석 위약금. asst_keep NULL = 2단계에 정한 예약(수석은 예전 규칙대로)
ASST_COLS = (("asst_id", "INTEGER"), ("asst_keep", "INTEGER"), ("new_asst_id", "INTEGER"), ("asst_fee", "INTEGER DEFAULT 0"),
             ("salary", "INTEGER"),                             # 협상한 연봉 — NULL이면 연봉 식 그대로(예전 예약)
             ("player_id", "INTEGER"), ("spec", "TEXT"))        # 은퇴를 앞둔 선수 — 부임할 때 사람 행을 만든다
# mode: now(시즌 중 즉시) / next(시즌 뒤 — 연도 전환 때 부임). status: done / pending
RESERVED = "reserved"                # 부임이 예약된 사람의 managers.status
SEASON_WEEKS = day_to_week(CLUB_SEASON_END_DAY)          # 43
CONTRACT_YEARS = (1, 5)
ROOKIE_CANDIDATES = 3
FREE_LIMIT = 30
PLAYER_LIMIT = 40                    # 은퇴를 앞둔 선수는 OVR 높은 순으로 이만큼만 보여준다
SOURCE_KO = {"family": "가족", "club": "현직", "nation": "대표팀", "low": "하부 경험", "high": "상위 경험", "coach": "현직 수석",
             "free": "무직", "rookie": "신인", "assistant": "수석 승격", "player": "은퇴 예정"}      # 보여줄 순서
# [2026-12-23 신민용 확정] 다른 구단 현직 감독 — 44~52주에 연락해 다음 해 1주차 부임. 지금 자리보다 이만큼 높은 자리만(감독 시장의
# 이직 기준 constants.MANAGER_MOVE_MIN_GAIN과 같은 +8), 자국인·자국 리그 3명 + 해외 2명까지.
CLUB_WEEKS, CLUB_HOME, CLUB_LIMIT = (44, 52), 3, 5
# [2026-12-23 신민용 확정] 국가대표 감독 — 같은 시기·계약·+8 기준에 최대 2명. 클럽으로 옮길 마음이 있을 확률은 감독 시장이 클럽↔대표팀
# 전환에 곱하는 배율(constants.MANAGER_KIND_SWITCH_MULT 0.45) 그대로이고, 협상에 응할 확률에도 같은 배율을 곱한다.
NATION_LIMIT = 2
FOUNDING_PICKS = {"low": 7, "high": 5, "coach": 5}      # + 신인 ROOKIE_CANDIDATES명 = 20명
SAME_LEVEL = 4.0                        # 최근 자리가 이 자리보다 이만큼 넘게 높으면 "상위 경험"(옆 부수와의 차이는 5 이상)
AWAY = ("club", "nation")               # 지금 다른 자리에 있는 후보 — 보상금을 내고 연말까지 그 자리에 둔다


def create_tables(c):
    c.execute(DDL)
    c.execute(PLAN_DDL)
    have = {r[1] for r in c.execute("PRAGMA table_info(club_manager_orders)")}
    for name, typ in ASST_COLS:
        if name not in have:
            c.execute(f"ALTER TABLE club_manager_orders ADD COLUMN {name} {typ}")


def _fail(reason, **kw):
    return {"ok": False, "reason": reason, **kw}


def _with_conn(conn):
    if conn is not None:
        return conn, False
    from database import get_conn
    return get_conn(), True


def _now(conn):
    r = conn.execute("SELECT current_year, current_week, current_day FROM season_state WHERE id=1").fetchone()
    return (int(r[0]), int(r[1]), int(r[2] or 1)) if r else (None, None, None)


# ════════════════════════════════════════════════════════════════
# 예약 조회 — 연도 전환 연결부(기록이 없으면 전부 빈 값)
# ════════════════════════════════════════════════════════════════
def pending_orders(conn=None):
    """{team_id: 예약 행(dict)} — 부임을 기다리는 교체. 표가 없는 세이브면 빈 dict."""
    conn, own = _with_conn(conn)
    try:
        cols = ("id", "team_id", "year", "old_manager_id", "end_reason", "new_manager_id", "source", "years", "fee",
                "asst_id", "asst_keep", "new_asst_id", "salary", "player_id", "spec")
        return {int(r[1]): dict(zip(cols, r)) for r in conn.execute(
            f"SELECT {', '.join(cols)} FROM club_manager_orders WHERE status='pending' ORDER BY id")}
    except sqlite3.OperationalError:
        return {}
    finally:
        if own:
            conn.close()


def hired_away(conn=None, orders=None):
    """{다른 구단·대표팀 현직 감독 id: 데려갈 소유 구단 id} — 합의하고 연말 부임을 기다리는 감독. 없으면 빈 dict."""
    if orders is None:
        orders = pending_orders(conn)
    return {int(o["new_manager_id"]): t for t, o in orders.items() if o["source"] in AWAY and o["new_manager_id"]}


def led_since_in_season(team_id, year, conn=None):
    """그 팀의 지금 감독이 year 시즌 중에 즉시 부임한 사람인가 — 내 선수 감독 관계를 그때 이미 새로 시작했으므로
    연말에 다시 초기화하지 않기 위한 확인(game_engine._maybe_change_manager)."""
    conn, own = _with_conn(conn)
    try:
        r = conn.execute("""SELECT new_manager_id FROM club_manager_orders WHERE team_id=? AND year=? AND mode='now'
                            ORDER BY id DESC LIMIT 1""", (team_id, year)).fetchone()
        return bool(r and conn.execute("SELECT 1 FROM team_managers WHERE team_id=? AND manager_id=? AND end_year IS NULL",
                                       (team_id, r[0])).fetchone())
    except sqlite3.OperationalError:
        return False
    finally:
        if own:
            conn.close()


# ════════════════════════════════════════════════════════════════
# 위약금
# ════════════════════════════════════════════════════════════════
def _seat(conn, team_id):
    """현직 재임 행 (link_id, manager_id, start_year, job_level, contract_until, is_user) 또는 None(공석)."""
    return conn.execute(
        """SELECT tm.id, tm.manager_id, tm.start_year, tm.job_level, COALESCE(m.contract_until, 0), COALESCE(m.is_user, 0)
           FROM team_managers tm JOIN managers m ON m.id = tm.manager_id
           WHERE tm.team_id=? AND tm.end_year IS NULL AND COALESCE(tm.job_kind,'club')='club'
           ORDER BY tm.id DESC LIMIT 1""", (team_id,)).fetchone()


def remaining_term(until, year, day):
    """(남은 주, 남은 이후 시즌 수) — 머리 주석의 계약 기간 규칙. 시즌이 끝났거나 만료면 남은 주 0."""
    until, year, day = int(until or 0), int(year), int(day)
    if until < year:
        return 0, 0
    weeks = SEASON_WEEKS - day_to_week(day) + 1 if day <= CLUB_SEASON_END_DAY else 0
    return max(0, weeks), until - year


def fee_amount(salary, weeks, seasons):
    """위약금(천원, 반올림) = 연봉 × (남은 주 ÷ 43 + 이후 시즌 수)."""
    return int(round(int(salary or 0) * (weeks / SEASON_WEEKS + seasons)))


def end_clock(clk):
    """이번 시즌이 끝난 직후의 시계 — 연말 부임을 시즌 중에 정할 때 위약금(이후 시즌분만) 계산용."""
    return clk if clk[2] > CLUB_SEASON_END_DAY else (clk[0], SEASON_WEEKS + 1, CLUB_SEASON_END_DAY + 2)


def severance(team_id, conn=None, at_end=False):
    """지금 감독을 내보내는 데 드는 위약금 — {"manager_id", "until", "salary", "weeks", "seasons", "fee", "in_season"}.
    공석이면 manager_id None·fee 0. at_end=True면 이번 시즌을 마치고 떠나는 경우."""
    conn, own = _with_conn(conn)
    try:
        year, _week, day = end_clock(_now(conn)) if at_end else _now(conn)
        in_season = day <= CLUB_SEASON_END_DAY
        s = _seat(conn, team_id)
        if not s:
            return {"manager_id": None, "until": None, "salary": 0, "weeks": 0, "seasons": 0, "fee": 0,
                    "in_season": in_season}
        # 다른 구단(내 다른 구단)에 이미 가기로 한 감독이면 줄 위약금이 없다 — 보상금을 이미 냈다
        weeks, seasons = (0, 0) if int(s[1]) in hired_away(conn) else remaining_term(s[4], year, day)
        salary = 0
        if weeks or seasons:
            import world_browser as wb
            pay_year = year if in_season else year + 1
            salary = wb._finance_manager_salary(conn, team_id, pay_year)
            if not salary:            # 연봉 기록이 없는 예전 계약 — 지금 기준으로 계산(명세서엔 0으로 보이는 경우)
                from club import owner_staff as OS
                salary = OS.salary_quote(conn, team_id, int(s[1]), year, s[3])
        return waive(conn, team_id, {"manager_id": int(s[1]), "until": int(s[4]) or None, "salary": int(salary or 0), "weeks": weeks,
                                     "seasons": seasons, "fee": fee_amount(salary, weeks, seasons), "in_season": in_season}, s)
    finally:
        if own:
            conn.close()


def waive(conn, team_id, sv, seat=None):
    """[2026-12-26 조건부 계약] 해지권이 있으면 위약금을 0으로 — 원래 금액은 "waived"에 남긴다(owner_conditions.right)."""
    from club import owner_conditions as CD
    if sv["fee"] and CD.right(conn, team_id, seat):
        sv.update(waived=sv["fee"], fee=0)
    return sv


# ════════════════════════════════════════════════════════════════
# 계약 만료 — 재계약 / 이번 시즌까지만 (머리 주석 [계약 만료])
# ════════════════════════════════════════════════════════════════
def plan_of(conn, team_id, manager_id, year):
    """이 감독에게 올해 고른 것("renew"/"leave") 또는 None."""
    try:
        r = conn.execute("SELECT choice FROM club_manager_plans WHERE team_id=? AND manager_id=? AND year=?",
                         (int(team_id), int(manager_id), int(year))).fetchone()
    except sqlite3.OperationalError:
        return None
    return r[0] if r else None


def leaving(conn, year):
    """{team_id: manager_id} — 올해로 계약을 끝내기로 한 감독(연도 전환 연결부). 표가 없거나 고른 것이 없으면 빈 dict."""
    try:
        return {int(t): int(m) for t, m in conn.execute(
            "SELECT team_id, manager_id FROM club_manager_plans WHERE year=? AND choice='leave'", (int(year),))}
    except sqlite3.OperationalError:
        return {}


def _expires(conn, team_id, year, s=None):
    """올해로 계약이 끝나는 현직 재임 행(_seat) 또는 None — 사용자 감독과 창설 준비 중 구단은 뺀다."""
    from founding.club_founding import waiting
    s = s or _seat(conn, team_id)
    return s if s and not s[5] and int(s[4]) <= int(year) and int(team_id) not in waiting(conn) else None


def expiring(conn=None, owner=None):
    """소유 구단(1군·B군)에서 올해로 계약이 끝나는 감독 — [{team_id, team, owner, manager_id, name, choice, next(다음 감독이 정해졌나)}].
    owner를 주면 그 구단과 B군만."""
    from club import club_owner as CO
    conn, own = _with_conn(conn)
    try:
        year = _now(conn)[0]
        orders, out = pending_orders(conn), []
        ids = CO.owned_team_ids(conn)
        ids = [t for t in ([int(owner)] + list(CO.b_team_ids(owner, conn)) if owner else sorted(ids)) if t in ids]
        for t in ids:
            s = _expires(conn, t, year)
            if s:
                out.append({"team_id": t, "team": CO.display_team_name(t, CO.original_team_name(t, conn), conn),
                            "owner": CO.owner_team_of(t, conn), "manager_id": int(s[1]), "name": _name(conn, s[1]),
                            "choice": plan_of(conn, t, s[1], year), "next": t in orders})
        return out
    finally:
        if own:
            conn.close()


def set_plan(team_id, choice, conn=None):
    """계약 마지막 해의 선택을 저장한다("renew"/"leave"). 돈은 들지 않고, 다음 감독이 정해지기 전까지 바꿀 수 있다. {"ok", "reason"}"""
    from club import club_owner as CO
    if choice not in PLAN_KO:
        return _fail("알 수 없는 선택")
    conn, own = _with_conn(conn)
    try:
        team_id = int(team_id)
        why = _block_reason(conn, team_id)
        if why:
            return _fail(why)
        year, week, _d = _now(conn)
        s = _expires(conn, team_id, year)
        if not s:
            return _fail("올해로 계약이 끝나는 감독이 아님")
        from club import owner_conditions
        owner_conditions.clear_renew(conn, team_id, year)        # 조건 걸고 재계약했다가 바꾸면 조건도 없어진다
        if plan_of(conn, team_id, s[1], year) == choice:
            conn.commit()
            return {"ok": True, "choice": choice}
        conn.execute("INSERT OR REPLACE INTO club_manager_plans(team_id, manager_id, year, week, choice) VALUES(?,?,?,?,?)",
                     (team_id, int(s[1]), year, week, choice))
        conn.commit()
        CO._log(f"📝 {_team_name(conn, team_id)} 감독 {_name(conn, s[1])}: "
                + (f"시즌이 끝나면 {CO.OWNER_AUTO_RENEW_YEARS}년 재계약" if choice == "renew" else
                   "이번 시즌까지만 — 시즌이 끝나면 위약금 없이 떠납니다"), year, week)
        CO.save_soon()
        return {"ok": True, "choice": choice}
    finally:
        if own:
            conn.close()


def _team_name(conn, team_id):
    from club import club_owner as CO
    return CO.display_team_name(team_id, CO.original_team_name(team_id, conn), conn)


def notice(conn, year, week, only=None):
    """계약 만료 알림(로그) — 1주차: 올해 끝나는 계약과 지난해에 고른 것의 결과, 44주차(리그 종료): 아직 안 정한 것. only: 방금 산 구단
    (그 주에 바로 알린다). 세계는 바꾸지 않는다."""
    from club import club_owner as CO
    n = CO.OWNER_AUTO_RENEW_YEARS
    if only is None and week == 1:
        _notice_result(conn, year - 1)
    if only is None and week not in (1, SEASON_WEEKS + 1):
        return
    for x in expiring(conn, only):
        if x["next"] or x["choice"] == "renew":
            continue
        if x["choice"] == "leave":
            text = f"⏳ {x['team']} 감독 {x['name']}이(가) 시즌을 마치고 떠납니다 — 다음 감독을 정하지 않으면 감독 시장이 새 감독을 뽑습니다"
        else:
            text = (f"⏳ {x['team']} 감독 {x['name']}의 계약이 올해로 끝납니다 — 내 구단 > 운영 > 감독·코치에서 재계약 / 이번 시즌까지만을 "
                    f"고르세요 (고르지 않으면 {n}년 자동 재계약)")
        CO._log(text, year, week)


def _notice_result(conn, last):
    """지난해(last) 끝난 계약이 어떻게 됐나 — 재계약, 이번 시즌까지만을 골랐고 감독 시장이 후임을 뽑은 경우(직접 정한 후임은 부임 로그가
    따로 있다), 재계약을 골랐는데 은퇴·이직으로 떠난 경우(감독 시장 규칙은 예전 그대로라 재계약이 이직을 막지는 않는다)."""
    from club import club_owner as CO
    gone = leaving(conn, last)
    keep = {int(t): int(m) for t, m in conn.execute("SELECT team_id, manager_id FROM club_manager_plans WHERE year=? AND choice='renew'", (last,))}
    why = {"moved": "다른 구단으로 떠남", "retired": "은퇴", "moved_to_nation": "대표팀 감독으로 떠남"}
    for t in sorted(CO.owned_team_ids(conn)):
        r = conn.execute("""SELECT manager_id, start_year, COALESCE(contract_log,'') FROM team_managers WHERE team_id=? AND end_year IS NULL
                            AND COALESCE(job_kind,'club')='club' ORDER BY id DESC LIMIT 1""", (t,)).fetchone()
        if not r:
            continue
        log = [x for x in r[2].split(";") if x]
        if len(log) > 1 and log[-1].split(":")[0] == str(last):
            CO._log(f"📝 {_team_name(conn, t)} 감독 {_name(conn, r[0])} 재계약 (~{log[-1].split(':')[1]}년)", last + 1, 1)
        elif t in gone and int(r[0]) != gone[t] and int(r[1] or 0) == last and not conn.execute(
                "SELECT 1 FROM club_manager_orders WHERE team_id=? AND year=? AND mode='next'", (t, last)).fetchone():
            CO._log(f"📝 {_team_name(conn, t)} 감독 {_name(conn, gone[t])} 계약 만료 — 감독 시장에서 {_name(conn, r[0])} 부임", last + 1, 1)
        elif t in keep and int(r[0]) != keep[t] and int(r[1] or 0) == last:
            e = conn.execute("SELECT end_reason FROM team_managers WHERE team_id=? AND manager_id=? ORDER BY id DESC LIMIT 1", (t, keep[t])).fetchone()
            CO._log(f"📝 {_team_name(conn, t)} 감독 {_name(conn, keep[t])} 재계약 무산 — {why.get((e or [''])[0], '팀을 떠남')} · 새 감독 {_name(conn, r[0])}",
                    last + 1, 1)


# ════════════════════════════════════════════════════════════════
# 후보 — 무직 → 신인 → 수석코치
# ════════════════════════════════════════════════════════════════
def _team_info(conn, team_id):
    from constants import get_country_league_grade, manager_job_level
    from data.prestige_clubs import prestige_level
    r = conn.execute("""SELECT t.name, cn.name, l.tier FROM teams t JOIN leagues l ON l.id=COALESCE(t.league_id, t.join_league_id)
                        JOIN countries cn ON cn.id=l.country_id WHERE t.id=?""", (team_id,)).fetchone()
    if not r:
        return None
    return {"name": r[0], "country": r[1],
            "level": manager_job_level(get_country_league_grade(r[1]), r[2], prestige_level(r[1], r[0]) or 0)}


# [2026-12-22 신민용 리포트: "감독 교체 버튼 누르니 렉걸린다"] 예전엔 신인 3명을 만들려고 전 세계 팀 전력(약 0.3초)과 전 세계 은퇴
# 선수의 선수 시절 기록(시즌이 쌓일수록 길어진다)을 날마다 새로 읽었다. 이제 이 팀·이 나라 것만 읽는다 — 후보 규칙·값은 같다.
_LEVEL_OVR_CACHE = {}        # (세이브, 월드, 연도, 자리 수준) → 그 수준 자리의 팀 전력
_RETIRED_CACHE = {}          # (세이브, 월드, 연도) → {"rows": {(나라, 나이 범위): 은퇴 선수}, "stage": {선수 id: 최고 무대}} — 그해에 한 번만 읽는다
PERF = []                    # 후보를 읽는 데 걸린 시간 [(부분, 초)] — 1초가 넘으면 교체 창이 콘솔에 남긴다

# [2026-12-22 신민용 확정] 후보는 구단 전력(그 자리의 기대 능력) ±10. 5명이 안 되면 ±15까지 넓히고, 그래도 모자라면 있는 만큼만.
FIT_GAPS, FIT_ENOUGH = (10, 15), 5


def fit_only(cands, center, fam=()):
    """수준에 맞는 후보만. 가족(구분이 "family"이거나 managers.id가 fam에 있는 사람)은 능력이 center보다 높아도 남긴다
    [2026-12-24 신민용 확정] — 몇 명이 맞는지 세는 것은 예전 그대로라 다른 후보는 바뀌지 않는다."""
    got = []
    for gap in FIT_GAPS:
        got = [x for x in cands if abs(float(x["ability"] or 0) - center) <= gap]
        if len(got) >= FIT_ENOUGH:
            break
    keep = {id(x) for x in got}
    return [x for x in cands if id(x) in keep or over_family(x, center, fam)]


def over_family(x, center, fam=()):
    """능력이 자리보다 높은 가족 후보인가 — 높은 쪽 제한은 가족에게만 없다."""
    return float(x["ability"] or 0) > center and (x["source"] == "family" or (x["key"] in fam and x["cand"].startswith("mgr:")))


class _Lap:
    """부분별 시간 재기 — lap("이름")을 부르면 바로 앞 지점부터 걸린 시간을 PERF에 적는다."""

    def __init__(self):
        import time
        self._now = time.perf_counter
        self._t = self._now()

    def __call__(self, name):
        t = self._now()
        PERF.append((name, t - self._t))
        self._t = t


def briefs(conn, ids, year):
    """{managers.id: {display_name, nationality, age, ability, coach, style_line}} — 후보 표에 쓰는 칸만 한꺼번에 읽는다.
    world_browser.get_manager_brief는 선수 출신마다 역대 국가대표 명단을 뒤져(국적 변경 잠금 확인) 해가 쌓일수록 느려진다."""
    from constants import ai_manager_code
    from database import get_manager_name_info
    ids = [int(i) for i in ids]
    names, out = get_manager_name_info(ids, conn), {}
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        for r in conn.execute(f"""SELECT id, name, nationality, birth_year, COALESCE(manager_ability,0), COALESCE(assistant_ability,0),
                                       style_attack, style_buildup, style_press, manager_type
                                FROM managers WHERE id IN ({','.join('?' * len(part))})""", part):
            n = names.get(int(r[0])) or {}
            out[int(r[0])] = {"display_name": n.get("custom") or n.get("fallback") or r[1] or ai_manager_code(r[0]),
                              "nationality": r[2] or "", "age": (int(year) - int(r[3])) if r[3] else None, "ability": int(r[4]),
                              "coach": int(r[5]), "style_line": _style((None,) * 5 + (r[6] or "", r[7] or "", r[8] or "", r[9] or ""))}
    return out


def _team_ovr(conn, team_id):
    """상위 11명 평균 OVR — manager_ability.team_ovr_map의 이 팀 값과 같다. 창설 준비 중(선수 없음)이면 참가할 리그의 평균, 그 밖에 선수가
    없으면 None."""
    r = conn.execute("SELECT AVG(ovr) FROM (SELECT ovr FROM ai_players WHERE team_id=? ORDER BY ovr DESC LIMIT 11)",
                     (team_id,)).fetchone()
    if r and r[0] is not None:
        return float(r[0])
    from founding.club_founding import league_ovr
    return league_ovr(team_id, conn)


def _rookie_req(conn, team_id, level, year):
    """신인 능력의 기준 = 이 팀 전력. 단 자리 수준이 신인 데뷔 상한(62)을 넘으면 62짜리 자리의 전력까지만 —
    감독 시장의 신인은 62까지만 데뷔하므로, 빅클럽이라고 90대 신인이 생기지 않게 한다(90+ 감독은 희소해야 한다는 확정 규칙)."""
    from constants import MANAGER_ROOKIE_MAX_LEVEL as cap_lv
    req = _team_ovr(conn, team_id)
    if req is not None and level <= cap_lv:
        return req
    cap = _level_ovr(conn, min(level, cap_lv), year)
    return cap if req is None else min(req, cap)


def _level_ovr(conn, at, year):
    """자리 수준 at의 팀 전력 — manager_ability._level_to_ovr_fn과 같은 값(한 해에 한 번 계산)."""
    import database
    from manager import manager_ability as MA
    key = (getattr(database, "DB_PATH", ""), database.get_world_salt(), int(year), float(at))
    if key not in _LEVEL_OVR_CACHE:
        # [3-1 보완 — 신민용 리포트 "교체 창 딜레이"] 팀 수준은 (나라 등급, 부수, 명문)마다 한 번만 계산한다(1만여 팀 → 60여 가지).
        # 환산 함수(_level_to_ovr_fn)는 자리 수준 5칸 구간(3팀 이상)의 중앙값을 직선으로 잇는다 — 구하는 수준의 바로 아래·위
        # 구간 두 개만 있으면 같은 값이다. 구간 가운데가 at 이하 / 초과인 쪽에서 3팀이 찰 때까지 한 칸씩 넓힌다.
        meta = _league_levels(conn)
        bins = {}
        for t, m in meta.items():
            bins.setdefault(int(m[1] // 5), []).append(t)
        tovr = {}
        for side in (sorted((b for b in bins if b * 5 + 2.5 <= at), reverse=True),
                     sorted(b for b in bins if b * 5 + 2.5 > at)):
            for b in side:
                got = {t: v for t, v in ((t, _team_ovr(conn, t)) for t in bins[b]) if v is not None}
                if len(got) >= 3:
                    tovr.update(got)
                    break
        f = MA._level_to_ovr_fn(meta, tovr)
        if len(_LEVEL_OVR_CACHE) > 64:
            _LEVEL_OVR_CACHE.clear()
        _LEVEL_OVR_CACHE[key] = f(at)
    return _LEVEL_OVR_CACHE[key]


def _league_levels(conn):
    """리그가 있는 팀 → (나라, 자리 수준, 명문 등급) — manager_ability._team_meta의 그 팀들과 같은 값."""
    from constants import get_country_league_grade, manager_job_level
    from data.prestige_clubs import prestige_level
    grade, lv, out = {}, {}, {}
    for t, name, cn, tier in conn.execute(
            """SELECT t.id, t.name, cn.name, l.tier FROM teams t LEFT JOIN countries cn ON cn.id=t.country_id
               JOIN leagues l ON l.id=t.league_id""").fetchall():
        cn = cn or ""
        if cn not in grade:
            grade[cn] = get_country_league_grade(cn)
        k = (grade[cn], tier, (prestige_level(cn, name) or 0) if cn else 0)
        if k not in lv:
            lv[k] = manager_job_level(*k)
        out[int(t)] = (cn, lv[k], k[2])
    return out


def _explayers(conn, nat, year, ages=None):
    """감독으로 데뷔할 수 있는 이 나라 은퇴 선수 {국적: [(id, 출생 연도, 최고 OVR, 무대 칸)]} — ai_lifecycle._explayer_pool의
    이 나라 칸과 같은 조건·같은 값(그 함수는 전 세계를 읽는다). ages: 나이 범위(유스 감독은 더 일찍 시작할 수 있다).
    은퇴 선수와 선수 시절 기록은 그해 안에 바뀌지 않으므로 한 번만 읽고, 이미 지도자가 된 사람만 부를 때마다 뺀다.
    플레이어 가족은 가족 후보로만 나오므로 뺀다."""
    import database
    from club import owner_talks as OT
    from constants import MANAGER_EXPLAYER_MIN_GAP_YEARS, MANAGER_ROOKIE_AGE_MAX, MANAGER_ROOKIE_AGE_MIN
    lo, hi = ages or (MANAGER_ROOKIE_AGE_MIN, MANAGER_ROOKIE_AGE_MAX)
    key = (getattr(database, "DB_PATH", ""), database.get_world_salt(), int(year))
    if key not in _RETIRED_CACHE:
        _RETIRED_CACHE.clear()
        _RETIRED_CACHE[key] = {"rows": {}, "stage": {}}
    memo = _RETIRED_CACHE[key]
    try:
        rows = memo["rows"].get((nat, lo, hi))
        if rows is None:
            rows = memo["rows"][(nat, lo, hi)] = [tuple(r) for r in conn.execute(
                """SELECT p.id, p.age, p.retirement_year, COALESCE(p.peak_ovr, p.ovr, 0) FROM ai_players_retired p
                   WHERE p.nationality=? AND p.retirement_year BETWEEN ? AND ? ORDER BY p.id""",
                (nat, year - ((hi - 25) if ages is None else (hi - 15)), year - MANAGER_EXPLAYER_MIN_GAP_YEARS))]
        used = {int(r[0]) for r in conn.execute("SELECT from_player_id FROM managers WHERE from_player_id IS NOT NULL")}
    except sqlite3.OperationalError:
        return {}
    try:
        from family.core import refresh_explayer_mult        # 가문 출신 은퇴 선수의 뽑힐 배율(가족이 없으면 빈 표)
        refresh_explayer_mult(conn)
    except Exception:
        pass
    used |= OT.family_ids(conn)[0]
    lst = []                    # 선수 시절 무대는 뽑을 때 필요한 사람만 읽는다(_pick_explayer)
    for pid, age, ry, pk in rows:
        if pid in used or age is None or ry is None:
            continue
        birth = int(ry) - int(age)
        if lo <= year - birth <= hi:
            lst.append((int(pid), birth, int(pk or 0)))
    return {nat: lst} if lst else {}


# [2026-12-23 신민용 리포트: "후보 찾기 4.29초 — 신인·은퇴 선수 기록 4.16"] 신인 3명을 뽑으려고 그 나라 은퇴 선수 전원의 역대 시즌 기록에서
# 최고 무대를 찾았다(해가 쌓일수록 길어진다). 뽑힐 순서를 먼저 정하고 앞에서부터 PICK_BATCH명씩만 읽는다 — "무대를 먼저 뽑고 그
# 무대 안에서 최고 OVR이 가까울수록 잘 뽑힌다"는 규칙과 확률은 같다. PICK_MAX명 안에 그 무대가 없으면 읽은 사람 중 가장 가까운 무대.
PICK_BATCH, PICK_MAX = 40, 240


def _pick_explayer(conn, pool, nat, rng, target, share=None, mix=None):
    """은퇴 선수 하나 (id, 출생 연도, 최고 OVR) 또는 None — ai_lifecycle._take_explayer와 같은 확률. 꺼낸 선수는 pool에서 빠진다."""
    import math
    from constants import (MANAGER_EXPLAYER_LEVEL_MIX, MANAGER_EXPLAYER_PEAK_FLOOR, MANAGER_EXPLAYER_PEAK_SIGMA,
                           MANAGER_EXPLAYER_SHARE)
    from family.core import explayer_mult
    lst = pool.get(nat)
    if rng.random() >= (MANAGER_EXPLAYER_SHARE if share is None else share) or not lst:
        return None
    mix = MANAGER_EXPLAYER_LEVEL_MIX if mix is None else mix
    want = rng.choices(range(len(mix)), mix)[0]
    key = []
    for i, x in enumerate(lst):         # 무게 w인 사람이 먼저 나올 확률이 w에 비례하는 순서
        w = max(MANAGER_EXPLAYER_PEAK_FLOOR, math.exp(-0.5 * ((x[2] - float(target)) / MANAGER_EXPLAYER_PEAK_SIGMA) ** 2))
        key.append((-math.log(1.0 - rng.random()) / (w * explayer_mult(x[0])), i))
    key.sort()
    memo = next(iter(_RETIRED_CACHE.values()), {"stage": {}})["stage"]        # 방금 이 목록을 만든 _explayers의 그해 저장분
    seen = []
    for a in range(0, min(len(key), PICK_MAX), PICK_BATCH):
        part = [lst[i] for _k, i in key[a:a + PICK_BATCH]]
        miss = [x[0] for x in part if x[0] not in memo]
        if miss:
            memo.update(_career_stage(conn, miss))
        seen += part
        hit = next((x for x in part if memo[x[0]] == want), None)
        if hit:
            break
    else:
        hit = min(enumerate(seen), key=lambda s: (abs(memo[s[1][0]] - want), memo[s[1][0]], s[0]))[1]
    lst.remove(hit)
    return hit


def _career_stage(conn, pids):
    """선수 시절 최고 무대(0 국대 · 1 1부 · 2 2부 · 3 3~4부 · 4 5부↓) — ai_lifecycle._explayer_levels와 같은 판정.
    그 함수는 전 세계 역대 순위표를 다 읽어서, 이 선수들이 뛴 (연도, 팀)만 색인으로 찾는다."""
    import database
    database.history_sync_for_read()
    from military_service import get_military_league_ids
    mil = ",".join(str(int(x)) for x in (get_military_league_ids(conn) or ())) or "0"
    best, nt = {}, set()
    for i in range(0, len(pids), 500):
        part = pids[i:i + 500]
        ph = ",".join("?" * len(part))
        nt.update(int(r[0]) for r in conn.execute(
            f"SELECT player_id FROM ai_nt_career WHERE player_id IN ({ph})", part))
        for pid, t in conn.execute(
                f"""SELECT s.player_id, MIN(COALESCE(
                        (SELECT l.tier FROM hist.league_season_standings q JOIN leagues l ON l.id = q.league_id
                         WHERE q.team_id = s.team_id AND q.year = s.year AND l.id NOT IN ({mil}) ORDER BY q.rowid DESC LIMIT 1),
                        (SELECT l.tier FROM teams t JOIN leagues l ON l.id = t.league_id
                         WHERE t.id = s.team_id AND l.id NOT IN ({mil}))))
                    FROM hist.ai_player_season_stats s WHERE s.player_id IN ({ph}) GROUP BY s.player_id""", part):
            if t is not None:
                best[int(pid)] = int(t)
    return {p: 0 if p in nt else 4 if (best.get(p) or 9) > 4 else 3 if best[p] >= 3 else best[p] for p in pids}


def _rookies(conn, team_id, info, year):
    """이 팀·이 해의 신인 후보(사람 행 없음) — [{key, row, ability, potential, player_id, nationality, age}].
    은퇴 선수 출신 비율·나이·능력은 감독 시장 신인과 같은 규칙. 이 해에 이 팀이 신인을 뽑았으면 다음 묶음."""
    from manager import manager_ability as MA
    from constants import MANAGER_ROOKIE_AGE_MAX, MANAGER_ROOKIE_AGE_MIN
    from database import build_manager_row, get_world_salt
    from military_service import manager_nationality_for
    n = conn.execute("SELECT COUNT(*) FROM club_manager_orders WHERE team_id=? AND year=? AND source='rookie'",
                     (team_id, year)).fetchone()[0]
    rng = random.Random(zlib.crc32(f"owner_rookie:{get_world_salt()}:{team_id}:{year}:{n}".encode("utf-8")))
    nat = manager_nationality_for(info["country"]) or info["country"]
    req = _rookie_req(conn, team_id, info["level"], year)
    pool = _explayers(conn, nat, year)
    out = []
    for i in range(ROOKIE_CANDIDATES):
        row = build_manager_row(rng, nat, year, age_range=(MANAGER_ROOKIE_AGE_MIN, MANAGER_ROOKIE_AGE_MAX))
        xp = _pick_explayer(conn, pool, nat, rng, req)
        if xp is not None:
            row = (row[0], row[1], xp[1], row[3], xp[0]) + tuple(row[5:])
        age = int(year) - int(row[2])
        ab = MA._rookie_ability(rng, req)
        out.append({"key": i, "row": row, "ability": ab, "potential": MA._rookie_potential(rng, ab, age),
                    "player_id": row[4], "nationality": nat, "age": age, "cand": f"rookie:{n}:{i}"})
    return out


def _ids(ids):
    """SQL IN (...)에 넣을 번호 목록 — 비어 있으면 아무도 안 걸리는 값."""
    return ",".join(str(int(i)) for i in sorted(ids)) or "-1"


def _too_early(conn, mid, team_id, waive=True):
    """가족 지도자가 이 팀 감독이 되기엔 이른가(나이·지도자 경력 — owner_talks.family_barred). 가족이 아니면 False."""
    from club import owner_staff as OS
    from club import owner_talks as OT
    if mid not in OT.family_ids(conn)[1]:
        return False
    clk = _now(conn)
    return OT.family_barred(conn, mid, _family_role(conn, team_id), clk, OS._team_req(conn, team_id, clk[0]) if waive else None)


def _family_role(conn, team_id):
    from club import club_owner as CO
    return "first" if int(team_id) in CO.owned_team_ids(conn, with_b=False) else "b"


def _own_assistant(conn, team_id, year):
    """이 팀 수석코치 행(manager id, 재임 id) — 승격할 수 없으면(공석·가족 나이와 경력) None."""
    try:
        r = conn.execute("""SELECT a.manager_id, a.id FROM team_assistants a JOIN managers m ON m.id=a.manager_id
                            WHERE a.team_id=? AND COALESCE(a.job_kind,'club')='club' AND a.end_year IS NULL
                              AND m.status='assistant' AND m.retired=0 ORDER BY a.id DESC LIMIT 1""", (team_id,)).fetchone()
    except sqlite3.OperationalError:
        return None
    return None if (r is None or _too_early(conn, int(r[0]), team_id)) else (int(r[0]), int(r[1]))


def _accepts(m, level, year):
    """무직 감독이 이 자리를 받아들이나 — 감독 시장과 같은 하한(constants.manager_career_floor)."""
    from constants import manager_career_floor
    jl = max(0, year - int(m["jobless_since"])) if m["jobless_since"] else 0
    return level >= manager_career_floor(m["recent_level"], m["reputation"], jl)


def _style(row):
    """감독 행 9-튜플의 성향 한 줄 — world_browser 감독 요약의 style_line과 같은 말."""
    from constants import MANAGER_BUILDUP_SHORT_KO, MANAGER_PRESS_SHORT_KO, TACTIC_TENDENCY_KO
    return " · ".join(x for x in (TACTIC_TENDENCY_KO.get(row[5], ""), MANAGER_BUILDUP_SHORT_KO.get(row[6], ""),
                                  MANAGER_PRESS_SHORT_KO.get(row[7], ""), row[8]) if x)


def _won_league(conn, team_id, season):
    """이번 시즌 리그 우승 팀인가 — 감독 시장의 순위(ai_lifecycle._league_standings)와 같은 판정을 그 리그만."""
    import ai_lifecycle as AL
    r = conn.execute("SELECT league_id FROM match_results WHERE season=? AND home_team_id=? AND home_score>=0 AND league_id IS NOT NULL "
                     "ORDER BY id DESC LIMIT 1", (season, team_id)).fetchone()
    if not r:
        return False
    st = {}
    for h, a, hs, as_ in conn.execute("SELECT home_team_id, away_team_id, home_score, away_score FROM match_results "
                                      "WHERE league_id=? AND season=? AND home_score>=0", (r[0], season)):
        for t, gf, ga in ((h, hs, as_), (a, as_, hs)):
            s = st.setdefault(t, [0, 0, 0])
            s[0] += 3 if gf > ga else 1 if gf == ga else 0
            s[1] += gf - ga
            s[2] += gf
    if len(st) < 4:
        return False
    order = sorted(st, key=lambda t: (-st[t][0], -st[t][1], -st[t][2], t))
    return int(AL._lg_champ_first(r[0], order, lambda t: t, season=season)[0]) == int(team_id)


def club_window(clk):
    return CLUB_WEEKS[0] <= clk[1] <= CLUB_WEEKS[1] and clk[2] > CLUB_SEASON_END_DAY


def _club_managers(conn, team_id, clk, info, power):
    """우리 자리에 관심 있는 다른 구단 현직 감독 — 최대 CLUB_LIMIT명, 그해에는 같은 명단.
    [{id, team_id, team, country, tier, until, level, comp(보상금 내역 — severance와 같은 형식)}]
    조건: 계약이 내년 안에 끝남 · 능력이 구단 전력 ±10(5명이 안 되면 ±15) · 지금 자리보다 +8 이상 높은 자리 · 첫 시즌이 아님 · 이번 시즌 리그
    우승 감독이 아님 · 내 소유 구단·군팀·사용자 감독·이미 합의한 감독이 아님. 자국인이거나 우리 나라 리그에 있는 감독이 먼저."""
    import math
    from club import club_owner as CO
    from club import owner_talks as OT
    from constants import MANAGER_MOVE_MIN_GAIN, manager_foreign_nat_weight, manager_retire_hard_age
    from database import get_game_start_year, get_world_salt
    from military_service import get_military_team_ids, manager_nationality_for
    if not club_window(clk):
        return []
    year, nat = clk[0], manager_nationality_for(info["country"]) or info["country"]
    skip = {int(t) for t in CO.owned_team_ids(conn)} | {int(t) for t in get_military_team_ids(conn) or ()} | {int(team_id)}
    if int(team_id) in set(get_military_team_ids(conn) or ()):
        return []
    gone, fam = set(hired_away(conn)), OT.family_ids(conn)[1]
    gsy = int(get_game_start_year() or 0)
    rng = random.Random(zlib.crc32(f"owner_club:{get_world_salt()}:{team_id}:{year}".encode("utf-8")))
    luck, pool, over, late = rng.getrandbits(32), [], set(), set()
    for r in conn.execute(
            f"""SELECT m.id, tm.team_id, m.nationality, COALESCE(m.manager_ability,0), m.contract_until, tm.start_year, m.birth_year, tm.id
               FROM managers m JOIN team_managers tm ON tm.manager_id=m.id AND tm.end_year IS NULL AND COALESCE(tm.job_kind,'club')='club'
               WHERE m.retired=0 AND m.status='club' AND COALESCE(m.is_user,0)=0 AND m.contract_until BETWEEN ? AND ?
                 AND (ABS(COALESCE(m.manager_ability,0)-?)<=? OR (m.manager_ability>? AND m.id IN ({_ids(fam)}))) ORDER BY m.id""",
            (year, year + 1, power, FIT_GAPS[-1], power)).fetchall():
        mid, tid = int(r[0]), int(r[1])
        if tid in skip or mid in gone or (r[6] and year + 1 - int(r[6]) >= manager_retire_hard_age()):
            continue
        cur = _team_info(conn, tid)
        if not cur or info["level"] - cur["level"] < MANAGER_MOVE_MIN_GAIN:
            continue
        # 부임 첫 시즌(지난 연말 부임 또는 올해 즉시 부임) — 게임 시작 때 이미 있던 감독은 아니다
        if year - int(r[5] or 0) <= 1 and not (int(r[5] or 0) == gsy and not conn.execute(
                "SELECT 1 FROM team_managers WHERE team_id=? AND id<? AND COALESCE(job_kind,'club')='club' LIMIT 1", (tid, r[7])).fetchone()):
            continue
        if mid in fam and _too_early(conn, mid, team_id):
            continue
        home = r[2] == nat or cur["country"] == info["country"] or mid in fam
        w = math.exp(-0.5 * ((r[3] - power) / 8.0) ** 2) * (1.0 if home else max(1e-6, manager_foreign_nat_weight(
            info["country"], r[2] or "", info["level"])))
        u = random.Random(luck ^ (mid * 2654435761 & 0xffffffff)).random()          # 명단이 조금 바뀌어도 남은 사람의 순서는 그대로
        if mid in fam:
            if r[3] > power or _too_early(conn, mid, team_id, waive=False):
                over.add(mid)
            if _too_early(conn, mid, team_id, waive=False):
                late.add(mid)
        pool.append((0.0 if mid in fam else -math.log(1.0 - u) / w, mid, tid, cur, int(r[4]), home, abs(r[3] - power)))
    kin = sorted((x for x in pool if x[1] in over), key=lambda x: x[:2])          # 2026-12-24부터 될 수 있는 가족(능력이 높거나 경력 면제) — 일반 후보를 다 고른 뒤 덧붙인다
    pool = [x for x in pool if x[6] <= FIT_GAPS[-1] and x[1] not in late]
    near = [x for x in pool if x[6] <= FIT_GAPS[0]]
    pool = sorted(near if len(near) >= FIT_ENOUGH else pool, key=lambda x: x[:2])
    season = conn.execute("SELECT MAX(season) FROM match_results WHERE year=?", (year,)).fetchone()[0]
    won, got = {}, []

    def take(xs, n):
        for x in xs:
            if n <= 0:
                break
            if x in got:
                continue
            if x[2] not in won:
                won[x[2]] = season is not None and _won_league(conn, x[2], season)
            if not won[x[2]]:
                got.append(x)
                n -= 1
    take([x for x in pool if x[5]], CLUB_HOME)
    take([x for x in pool if not x[5]], CLUB_LIMIT - CLUB_HOME)
    take(pool, CLUB_LIMIT - len(got))
    take(kin, len(kin))
    tier = {t: conn.execute("SELECT l.tier FROM teams t JOIN leagues l ON l.id=t.league_id WHERE t.id=?", (t,)).fetchone()[0]
            for t in {x[2] for x in got}}
    return [{"id": x[1], "team_id": x[2], "team": x[3]["name"], "country": x[3]["country"], "tier": tier[x[2]], "until": x[4],
             "level": x[3]["level"], "comp": severance(x[2], conn)} for x in got]


def _nation_managers(conn, team_id, clk, info, power):
    """우리 자리에 관심 있는 국가대표 감독 — 최대 NATION_LIMIT명, 그해에는 같은 사람(대회가 끝나는 나라는 그 뒤에 더해진다).
    형식은 _club_managers와 같다(team = "OO 대표팀").
    조건: 정식 감독 · 계약이 내년 안에 끝남 · 그 나라의 대회가 진행 중이 아님 · 능력이 구단 전력 ±10(2명이 안 되면 ±15) · 대표팀 자리보다 +8
    이상 높은 자리 · 클럽으로 옮길 마음이 있음(MANAGER_KIND_SWITCH_MULT) · 사용자 감독·이미 합의한 감독이 아님."""
    import math
    from manager import national_manager as NM
    from club import owner_talks as OT
    from constants import (MANAGER_KIND_SWITCH_MULT, MANAGER_MOVE_MIN_GAIN, get_country_grade, manager_foreign_nat_weight,
                           manager_retire_hard_age, national_job_level)
    from database import get_world_salt
    from military_service import get_military_team_ids, manager_nationality_for
    if not club_window(clk) or int(team_id) in set(get_military_team_ids(conn) or ()):
        return []
    year, nat = clk[0], manager_nationality_for(info["country"]) or info["country"]
    gone, fam, playing = set(hired_away(conn)), OT.family_ids(conn)[1], NM.tournament_countries(conn, year)
    luck, pool, kin = zlib.crc32(f"owner_nation:{get_world_salt()}:{team_id}:{year}".encode("utf-8")), [], []
    for r in conn.execute(
            f"""SELECT m.id, n.id, m.nationality, COALESCE(m.manager_ability,0), n.contract_until, m.birth_year, co.name
               FROM national_team_managers n JOIN managers m ON m.id=n.manager_id JOIN countries co ON co.id=n.country_id
               WHERE n.end_year IS NULL AND COALESCE(n.role,'full')='full' AND m.retired=0 AND m.status='nation'
                 AND COALESCE(m.is_user,0)=0 AND n.contract_until BETWEEN ? AND ?
                 AND (ABS(COALESCE(m.manager_ability,0)-?)<=? OR (m.manager_ability>? AND m.id IN ({_ids(fam)})))
               ORDER BY m.id""", (year, year + 1, power, FIT_GAPS[-1], power)).fetchall():
        mid = int(r[0])
        level = national_job_level(get_country_grade(r[6]))
        if (mid in gone or r[6] in playing or info["level"] - level < MANAGER_MOVE_MIN_GAIN
                or (r[5] and year + 1 - int(r[5]) >= manager_retire_hard_age())):
            continue
        if mid in fam and _too_early(conn, mid, team_id):
            continue
        g = random.Random(luck ^ (mid * 2654435761 & 0xffffffff))
        if g.random() >= MANAGER_KIND_SWITCH_MULT and mid not in fam:
            continue
        w = math.exp(-0.5 * ((r[3] - power) / 8.0) ** 2) * (1.0 if r[2] == nat else max(1e-6, manager_foreign_nat_weight(
            info["country"], r[2] or "", info["level"])))
        pool.append((0.0 if mid in fam else -math.log(1.0 - g.random()) / w, mid, int(r[1]), r[6], int(r[4]), level, abs(r[3] - power)))
        if mid in fam:
            late = _too_early(conn, mid, team_id, waive=False)       # 경력 면제로만 되는 가족 — 다른 후보 자리를 쓰지 않는다
            if late or r[3] > power:
                kin.append(pool[-1])
            if late:
                pool.pop()
    pool = [x for x in pool if x[6] <= FIT_GAPS[-1]]
    near = [x for x in pool if x[6] <= FIT_GAPS[0]]
    out = []
    got = sorted(near if len(near) >= NATION_LIMIT else pool)[:NATION_LIMIT]
    for _k, mid, link, cn, until, level, _gap in got + [x for x in sorted(kin) if x not in got]:
        pay, left = NM.current_salary(conn, link), max(0, until - year)
        out.append({"id": mid, "team_id": None, "team": f"{cn} 대표팀", "country": cn, "until": until, "level": level, "salary": pay,
                    "comp": {"manager_id": mid, "until": until, "salary": pay, "weeks": 0, "seasons": left,
                             "fee": fee_amount(pay, 0, left), "in_season": False}})
    return out


def _founding_pool(conn, team_id, year, info, power, free, skip):
    """창설 준비 중 구단의 무직·현직 수석 후보 — [(구분, managers.id, 비고)]. free: 이 자리를 받아들일 무직 감독, skip: 뺄 사람.
    구분마다 자국인이 먼저, 그 안에서는 능력이 리그 평균에 가까울수록(외국인은 나라 가중치까지) 잘 뽑힌다. 그해에는 같은 순서."""
    import math
    from club import club_owner as CO
    from club import owner_staff as OS
    from constants import manager_foreign_nat_weight
    from database import get_world_salt
    from military_service import get_military_team_ids, manager_nationality_for
    nat = manager_nationality_for(info["country"]) or info["country"]
    luck = zlib.crc32(f"founding_pool:{get_world_salt()}:{team_id}:{year}".encode("utf-8"))
    rows = [("low" if m["recent_level"] <= info["level"] + SAME_LEVEL else "high", m["id"], m["nationality"] or "", m["ability"], m["note"])
            for m in free]
    ban = {int(t) for t in CO.owned_team_ids(conn)} | {int(t) for t in get_military_team_ids(conn) or ()}
    clk = _now(conn)
    for mid, tid, ab, tname, cname, tier in conn.execute(
            """SELECT m.id, a.team_id, COALESCE(m.manager_ability,0), t.name, cn.name, l.tier FROM managers m
               JOIN team_assistants a ON a.manager_id=m.id AND a.end_year IS NULL AND COALESCE(a.job_kind,'club')='club'
               JOIN teams t ON t.id=a.team_id JOIN leagues l ON l.id=t.league_id JOIN countries cn ON cn.id=l.country_id
               WHERE m.retired=0 AND m.status='assistant' AND COALESCE(m.is_user,0)=0 AND m.nationality=? AND ABS(COALESCE(m.manager_ability,0)-?)<=?
               ORDER BY m.id""", (nat, power, FIT_GAPS[0])).fetchall():
        if int(tid) not in ban and int(mid) not in skip and (OS.assistant_wish(conn, int(tid), clk) or {}).get("head"):
            rows.append(("coach", int(mid), nat, ab, f"{tname}({cname} {tier}부) 수석코치 · 감독을 원함"))
    wt, order = {}, []
    for kind, mid, n, ab, note in rows:
        if mid in skip or abs(ab - power) > FIT_GAPS[0]:
            continue
        if n not in wt:
            wt[n] = 1.0 if n == nat else max(1e-6, manager_foreign_nat_weight(info["country"], n, info["level"]))
        w = math.exp(-0.5 * ((ab - power) / 8.0) ** 2) * wt[n]
        order.append((n != nat, -math.log(1.0 - random.Random(luck ^ (mid * 2654435761 & 0xffffffff)).random()) / w, kind, mid, note))
    left, out = dict(FOUNDING_PICKS), []
    for _f, _k, kind, mid, note in sorted(order):
        if left[kind]:
            left[kind] -= 1
            out.append((kind, mid, note))
    return out


def candidates(team_id, conn=None, late=False):
    """교체 후보 — 가족 → 다른 구단 현직·국가대표 감독(44~52주) → 무직(능력 순) → 신인 → 감독을 원하는 수석코치 → 은퇴를 앞둔 선수(OVR 순).
    [{source, key, cand, name, nationality, age, ability, style, note, record, new_id, terms, …}]
      · key: 무직·수석·경력 있는 가족은 managers.id, 신인은 후보 번호, 선수는 선수 id, 경력 없는 가족은 −가족 번호.
      · record: 기록실에서 열 곳(("manager"/"player", id) 또는 None) · terms: 희망 조건과 협상 상태(owner_talks.terms).
    구단 전력에 맞는 사람만 나온다(fit_only — 어느 구분이든 같은 기준). 창설 준비 중 구단은 하부 경험 · 상위 경험 · 현직 수석 · 신인
    (_founding_pool — 머리 주석).
    late: 시즌 중에 연말 부임(at_end)으로 고르는 경우 — 희망 연봉을 첫 시즌인 다음 시즌 기준으로 계산한다. 후보 명단은 같다.
    세계는 바꾸지 않는다 — 신인 MG 코드 번호만 표에 맡아 둔다(커밋은 부른 쪽)."""
    from club import owner_records as OR
    from club import owner_staff as OS
    from club import owner_talks as OT
    from constants import MANAGER_KIND_SWITCH_MULT
    from founding.club_founding import waiting
    conn, own = _with_conn(conn)
    lap = _Lap()
    try:
        clk = _now(conn)
        year = clk[0]
        info = _team_info(conn, team_id)
        if not info:
            return []
        out = []
        power = OS._team_req(conn, team_id, year)
        new = int(team_id) in waiting(conn)          # 창설 준비 중
        s = _seat(conn, team_id)
        cur = int(s[1]) if s else None
        career = {}                         # managers.id → (최근 자리 수준, 무직 햇수) — 받아들일 의향 계산용

        def add(source, key, b, **kw):
            out.append({"source": source, "key": key, "cand": f"mgr:{key}", "new_id": key, "name": b["display_name"],
                        "nationality": b["nationality"], "age": b["age"], "ability": b["ability"], "style": b["style_line"], **kw})
        fam_pl, fam_ids = OT.family_ids(conn)
        fam = [f for f in OT.family_candidates(conn, _family_role(conn, team_id), clk, power) if f["manager_id"] is None or f["manager_id"] != cur]
        bf = briefs(conn, [f["manager_id"] for f in fam if f["manager_id"]], year)
        for f in fam:
            if f["manager_id"]:
                add("family", f["manager_id"], dict(bf[f["manager_id"]], ability=f["ability"], display_name=f["name"]), note=f["note"],
                    family=f)
                continue
            tag = f"family:{f['fid']}"      # [2026-12-24] 경력 없는 가족(전력 60 이하 구단) — 아직 감독 행이 없다. 번호는 신인 번호를 다 맡은 뒤에
            out.append({"source": "family", "key": -f["fid"], "cand": tag, "new_id": None, "name": f["name"], "nationality": f["nat"], "age": f["age"], "ability": f["ability"],
                        "style": _style(OT.family_row(conn, f, team_id, year)), "note": f["note"], "family": f,
                        "record": ("player", f["player_id"]) if f["player_id"] else None})
        lap("가족")
        rows = [dict(zip(("id", "recent_level", "reputation", "jobless_since", "clubs", "ability"), r)) for r in conn.execute(
            """SELECT id, COALESCE(recent_level,0), COALESCE(reputation,0), jobless_since, COALESCE(clubs_managed,0),
                      COALESCE(manager_ability,0)
               FROM managers WHERE retired=0 AND status='free' AND COALESCE(is_user,0)=0
               ORDER BY COALESCE(manager_ability,0) DESC, id""")]
        for m in rows:
            career[m["id"]] = (m["recent_level"], max(0, year - int(m["jobless_since"])) if m["jobless_since"] else 0)
        rows = [m for m in rows if m["id"] != cur and m["id"] not in fam_ids and abs(m["ability"] - power) <= FIT_GAPS[-1]
                and _accepts(m, info["level"], year)]
        bf = briefs(conn, [m["id"] for m in rows], year)
        for m in rows:
            m["note"] = f"맡은 구단 {m['clubs']}곳" + (f" · 무직 {m['jobless_since']}년~" if m["jobless_since"] else "")
            m["nationality"] = bf[m["id"]]["nationality"]
        if new:
            pool = _founding_pool(conn, team_id, year, info, power, rows, set(fam_ids) | {cur})
            bf.update(briefs(conn, [mid for kind, mid, _n in pool if kind == "coach"], year))
            pool.sort(key=lambda x: (-bf[x[1]]["ability"], x[1]))          # 구분 안에서는 능력 순
        else:
            pool = [("free", m["id"], m["note"]) for m in rows]
        for kind, mid, note in pool:
            add(kind, mid, bf[mid], note=note)
        lap("무직")
        clubs = [] if new else _club_managers(conn, team_id, clk, info, power)
        bf = briefs(conn, [m["id"] for m in clubs], year)
        for m in clubs:
            career[m["id"]] = (m["level"], 0)
            add("club", m["id"], bf[m["id"]], comp=m["comp"], club=m,
                note=f"{m['team']}({m['country']} {m['tier']}부) 감독 · 계약 ~{m['until']}년")
        nations = [] if new else _nation_managers(conn, team_id, clk, info, power)
        bf = briefs(conn, [m["id"] for m in nations], year)
        for m in nations:
            career[m["id"]] = (m["level"], 0)
            add("nation", m["id"], bf[m["id"]], comp=m["comp"], club=m, note=f"{m['team']} 감독 · 계약 ~{m['until']}년")
        lap("현직 감독")
        from military_service import manager_nationality_for
        nat = manager_nationality_for(info["country"]) or info["country"]
        pls = [] if new else [p for p in OT.retiring_players(conn, nat, clk) if p["id"] not in fam_pl]
        lap("은퇴 예정 선수")
        rks = _rookies(conn, team_id, info, year)
        req = _rookie_req(conn, team_id, info["level"], year) if pls else None
        lap("신인·은퇴 선수 기록")
        for p in pls:
            spec = OT.player_spec(conn, team_id, p, nat, year, req)
            out.append({"source": "player", "key": p["id"], "cand": f"player:{p['id']}", "nationality": nat,
                        "age": p["age"], "ability": spec[1], "style": _style(spec[0]), "record": ("player", p["id"]),
                        "note": f"현역 {p['position']} · 이번 시즌 뒤 은퇴하고 연말에 부임", "spec": spec, "ovr": p["ovr"]})
        for r in rks:
            out.append({"source": "rookie", "key": r["key"], "cand": r["cand"], "nationality": r["nationality"], "age": r["age"],
                        "ability": r["ability"], "style": _style(r["row"]),
                        "note": "은퇴 선수 출신" if r["player_id"] else "비선출", "rookie": r,
                        "record": ("player", r["player_id"]) if r["player_id"] else None})
        a = _own_assistant(conn, team_id, year)
        if a and (OS.assistant_wish(conn, team_id, clk) or {}).get("head"):
            add("assistant", a[0], briefs(conn, [a[0]], year)[a[0]], note="지금 수석코치 · 감독을 원함")
        left = {"free": FREE_LIMIT, "player": PLAYER_LIMIT}          # 능력 순·OVR 순 그대로 앞에서부터
        kept = []
        for x in ([x for x in out if abs(float(x["ability"] or 0) - power) <= FIT_GAPS[0] or over_family(x, power, fam_ids)] if new else
                  [x for x in out if x["source"] in AWAY] + fit_only([x for x in out if x["source"] not in AWAY], power, fam_ids)):
            if left.get(x["source"], 1) > 0:
                kept.append(x)
                left[x["source"]] = left.get(x["source"], 10 ** 9) - 1
        order = {k: i for i, k in enumerate(SOURCE_KO)}
        out = sorted(kept, key=lambda x: order[x["source"]])
        pid_of = {x["cand"]: x["key"] if x["source"] == "player" else x["rookie"]["player_id"]
                  for x in out if x["source"] in ("player", "rookie")}
        names = OR._player_names(conn, [p for p in pid_of.values() if p])
        for x in out:                       # 이름·MG 번호는 보여 줄 사람만
            if x["cand"] in pid_of:
                x["new_id"] = OT.reserve_id(conn, team_id, "manager", year, x["cand"])
                x["name"] = names.get(pid_of[x["cand"]]) or OT.code(x["new_id"])
        for x in out:
            if x["new_id"] is None:         # 경력 없는 가족 — 신인 번호(희망 연봉이 번호에 묶여 있다)를 밀지 않게 맨 나중에
                x["new_id"] = OT.reserve_id(conn, team_id, "manager", year, x["cand"])
        lap("이름·추리기")
        recs = OT.manager_records(conn, [x["key"] for x in out if x["cand"].startswith("mgr:")])
        expected = power + ROOKIE_OFFSET
        ask = _ask_fn(conn, team_id, end_clock(clk) if late else clk, info, expected)
        from club import owner_conditions as CD
        fame, prest = {}, 0
        if CD.on():                          # [2026-12-26] 어려운 계약 조건을 받아들일 확률(owner_conditions.ease)에 쓰는 명성
            from data.prestige_clubs import prestige_level
            prest = prestige_level(info["country"], info["name"]) or 0
            ids = [int(x["key"]) for x in out if x["cand"].startswith("mgr:")]
            fame = dict(tuple(r) for r in conn.execute(f"SELECT id, COALESCE(reputation,0) FROM managers WHERE id IN ({_ids(ids)})")) if ids else {}
        for x in out:
            x.setdefault("record", recs.get(x["key"]))
            lv, jobless = career.get(x["key"], (None, 0)) if x["cand"].startswith("mgr:") else (None, 0)
            want = ask(x["new_id"], x["ability"])
            if x["source"] in AWAY:         # 지금 받는 것(다음 시즌 연봉)보다 적게 부르지 않는다
                want = max(want, x["club"]["salary"] if x["source"] == "nation" else
                           OS.manager_salary(conn, x["club"]["team_id"], OS.pay_year(clk)))
            if CD.on():
                x["ease"] = CD.ease(x["source"], x["ability"], expected, info["level"], lv, prest,
                                    fame.get(int(x["key"])) if x["cand"].startswith("mgr:") else None,
                                    x["club"]["until"] - year if x["source"] in AWAY else 0, jobless)
            will = OT.willingness(x["ability"], expected, info["level"], lv, jobless)
            if x["source"] == "nation":
                will *= MANAGER_KIND_SWITCH_MULT
            x["terms"] = OT.terms(conn, team_id, "manager", year, x["cand"], want, x["age"], will, family=x["source"] == "family")
        lap("희망 조건")
        return out
    finally:
        if own:
            conn.close()


def family_notes(team_id, conn, clk, cands, hard=False):
    """1군·B군 교체 창 — 후보에 없는 가족과 이유(owner_talks.family_notes). 지금 이 팀 감독인 가족은 뺀다."""
    from club import owner_staff as OS
    from club import owner_talks as OT
    s = _seat(conn, team_id)
    here = [{"source": "family", "key": int(s[1]), "cand": f"mgr:{int(s[1])}"}] if s else []
    return OT.family_notes(conn, _family_role(conn, team_id), clk, OS._team_req(conn, team_id, clk[0]), list(cands) + here, hard)


def _ask_fn(conn, team_id, clk, info, expected):
    """희망 연봉 함수(managers.id, 능력) → 천원. 감독 연봉 식 그대로, B군은 새 기준(owner_staff.b_floor)과 비교해 높은 쪽."""
    from club import club_owner as CO
    from club import owner_staff as OS
    y, memo = OS.pay_year(clk), {}
    owner = CO.owner_team_of(team_id, conn)
    base = None
    if owner != int(team_id):
        base = OS.base_salary(conn, owner, y) * OS.b_rate(CO.b_team_ids(owner, conn).index(int(team_id)))

    def ask(mid, ability):
        v = OS.salary_quote(conn, team_id, mid, y, info["level"], memo)
        if base is not None:
            v = max(v, int(round(base * OS.ability_mult((ability or expected) - expected))))
        return int(v)
    return ask


# ════════════════════════════════════════════════════════════════
# 교체
# ════════════════════════════════════════════════════════════════
def _block_reason(conn, team_id):
    """이 팀 감독을 지금 바꿀 수 없는 이유(없으면 None)."""
    from club import club_owner as CO
    if int(team_id) not in CO.owned_team_ids(conn):
        return "소유한 구단이 아님"
    if int(team_id) in pending_orders(conn):
        return "이미 새 감독이 정해져 있음 — 다음 시즌에 부임"
    s = _seat(conn, team_id)
    if s and s[5]:
        return "사용자 감독은 감독 모드에서 물러남"
    return None


def pay_fee(c, owner, clk, fee, note):
    """위약금을 개인 자산에서 빼고 명세서에 적는다."""
    c.execute("UPDATE my_player SET total_assets = total_assets - ? WHERE id=1", (fee,))
    c.execute("INSERT INTO club_budget_log(team_id, year, week, kind, amount, note) VALUES(?,?,?,?,?,?)",
              (owner, clk[0], clk[1], "severance", -fee, note))


def staff_plan(team_id, source, key, keep_assistant, conn, clk=None, at_end=False):
    """이 후보로 바꾸면 수석은 어떻게 되나 — 확정 전 화면과 실제 교체가 같이 쓴다. 세계는 바꾸지 않는다.
    {"wish": 지금 수석의 뜻(공석이면 None), "keep": 남는가, "fee": 수석 위약금 내역, "new": 새 수석(남으면 None)}"""
    from club import owner_staff as OS
    clk = clk or _now(conn)
    w = OS.assistant_wish(conn, team_id, clk)
    promoted = source == "assistant"
    keep = bool(w and keep_assistant and w["stay"] and not promoted)
    none = {"manager_id": None, "until": None, "salary": 0, "weeks": 0, "seasons": 0, "fee": 0}
    sv = none if (keep or promoted or not w) else OS.coach_severance(conn, team_id, "assistant",
                                                                     end_clock(clk) if (source == "player" or at_end) else clk, with_manager=True)
    person = source not in ("rookie", "player") and int(key) > 0        # 이미 감독 행이 있는 사람만 예전 수석이 있을 수 있다
    new = None if keep else OS.next_assistant(conn, team_id, int(key) if person else f"{source}{key}", clk,
                                              exclude=[w["manager_id"] if w else None, key if person else None])
    return {"wish": w, "keep": keep, "fee": sv, "new": new}


def change_manager(team_id, source, key, keep_assistant=False, conn=None, at_end=False, cond=None):
    """소유 구단(1군·B군)의 감독을 바꾼다. source/key는 candidates()가 준 값. 계약은 그 후보의 지금 협상 조건(terms)대로.
    keep_assistant: 잔류를 원하는 수석을 남긴다. at_end: 시즌 중에 다음 감독만 미리 정한다 — "이번 시즌까지만"을 고른 감독만
    (지금 감독이 시즌을 마치고 위약금 없이 떠난 뒤 부임). 시즌이 끝난 뒤에는 at_end와 상관없이 연말 부임이다.
    cond: 새 감독과의 계약 조건(owner_conditions — {"league", "cup"}). 어려운 조건이면 연봉이 오르거나 거절한다.
    반환 {"ok", "reason", "fee"(감독 + 수석), "asst_fee", "mode", "manager_id"(은퇴를 앞둔 선수면 부임 전이라 None), …}.
    위약금 지불·기존 재임 정리·새 감독 부임(또는 예약)이 한 번에 저장된다 — 중간에 실패하면 아무것도 바뀌지 않는다."""
    from club import club_owner as CO
    from club import owner_staff as OS
    from club import owner_talks as OT
    conn, own = _with_conn(conn)
    try:
        team_id = int(team_id)
        why = _block_reason(conn, team_id)
        if why:
            return _fail(why)
        clk = year, week, _day = OS.refresh(conn)
        owner = CO.owner_team_of(team_id, conn)
        info = _team_info(conn, team_id)
        if not info:
            return _fail("리그에 없는 팀")
        if at_end:
            s0 = _expires(conn, team_id, year)
            if not s0 or plan_of(conn, team_id, s0[1], year) != "leave":
                return _fail("먼저 지금 감독의 계약을 '이번 시즌까지만'으로 정해야 함")
        x = next((c for c in candidates(team_id, conn, late=at_end) if c["source"] == source and c["key"] == int(key)), None)
        if not x:
            return _fail("지금은 선임할 수 없는 후보")
        t = x["terms"]
        if t["broken"]:
            return _fail("협상이 결렬된 후보 — 올해는 데려올 수 없음")
        years, salary = int(t["years"]), int(t["salary"])
        player = source == "player"
        from club import owner_conditions as CD
        cq = None
        if CD.on() and not CD.empty(cond):
            cq = CD.quote(conn, team_id, cond, years, t["willing"], x["ease"], x["cand"], player or at_end or not severance(team_id, conn)["in_season"])
            if not cq["ok"]:
                return _fail(cq["reason"])
            salary = int(round(salary * cq["mult"]))
        asst = _own_assistant(conn, team_id, year) if source == "assistant" else None
        sv = severance(team_id, conn, at_end=player or at_end)
        sp = staff_plan(team_id, source, key, keep_assistant, conn, clk, at_end)
        a_fee = sp["fee"]["fee"]
        comp = x["comp"]["fee"] if source in AWAY else 0            # 원소속 구단·대표팀 보상금
        assets = CO._assets(conn)
        if assets < sv["fee"] + a_fee + comp:
            return _fail("자산 부족", fee=sv["fee"] + a_fee + comp, assets=assets)
        seat = _seat(conn, team_id)
        now = sv["in_season"]                       # 은퇴를 앞둔 선수와 at_end는 늘 False — 연말 부임
        fired = CD.right(conn, team_id, seat, clk)      # 조건 미달 해지권을 쓴다(위약금은 severance·staff_plan이 이미 0으로)
        reason = "" if not seat else "cond_fail" if fired else ("sacked" if (sv["weeks"] or sv["seasons"]) else "contract_end")
        c = conn.cursor()
        w = sp["wish"]
        old_nm = _name(conn, seat[1]) if seat else "공석"
        try:
            if sv["fee"]:
                pay_fee(c, owner, clk, sv["fee"], f"{info['name']} {old_nm}")
            if a_fee:
                pay_fee(c, owner, clk, a_fee, f"{info['name']} 수석코치 {_name(conn, w['manager_id'])}")
            if comp:
                pay_fee(c, owner, clk, comp, f"{x['club']['team']} 감독 {x['name']} 보상금")
            if now:                    # 떠나는 사람이 지난주까지 일한 몫 — 시즌 끝에 새 사람 몫과 같이 나간다
                OS.leave_line(c, owner, team_id, "manager", seat[1] if seat else None,
                              OS.manager_salary(conn, team_id, year) if seat else 0, clk)
                if not sp["keep"]:
                    k = OS.contract(c, team_id, "assistant") if w else None
                    OS.leave_line(c, owner, team_id, "assistant", w["manager_id"] if w else None,
                                  OS._salary_in(k["pay_log"], year) if k else 0, clk)
            if source == "rookie":
                new_id = _insert_rookie(c, x["rookie"], x["new_id"])
            elif source == "family":
                new_id = OT.hire_family(c, x["family"], team_id, year, x["new_id"], over=not now)
            else:
                new_id = None if player else int(key)
            new_asst = None
            if now:
                if source == "coach":           # 다른 구단 현직 수석 — 원래 자리를 바로 비운다(연말 부임이면 수석 시장이 그때 닫는다)
                    for lk in c.execute("SELECT id FROM team_assistants WHERE manager_id=? AND end_year IS NULL", (new_id,)).fetchall():
                        OS.close_assistant(c, lk[0], new_id, year - 1, year, "hired_manager")
                if seat:
                    c.execute("UPDATE team_managers SET end_year=?, end_reason=? WHERE id=?", (year - 1, reason, seat[0]))
                    # recent_level = 방금 떠난 자리 — 연말 평가를 거치지 않고 떠나므로 여기서 적어야 다음 자리의 하한이 맞다
                    c.execute("UPDATE managers SET status='free', contract_until=0, recent_level=?, "
                              "jobless_since=COALESCE(jobless_since, ?) WHERE id=? AND retired=0",
                              (info["level"], year, seat[1]))
                _seat_manager(c, team_id, new_id, year, year + years - 1, info["level"], salary)
                a = OS._open_assistant(c, team_id)
                if sp["keep"]:
                    c.execute("UPDATE team_assistants SET under_manager_id=? WHERE id=?", (new_id, w["link_id"]))
                else:
                    if a:
                        OS.close_assistant(c, a[1], a[0], year - 1, year, "promoted" if asst else "replaced")
                    new_asst = OS.seat_assistant(c, team_id, sp["new"], new_id, year, info["level"], clk)
            else:
                if not player and source not in AWAY:        # 다른 구단·대표팀 현직은 연말까지 그 자리 감독(hired_away)
                    c.execute("UPDATE managers SET status=? WHERE id=?", (RESERVED, new_id))
                if not sp["keep"]:
                    new_asst = OS.hold_assistant(c, sp["new"])
            cur = c.execute("""INSERT INTO club_manager_orders(team_id, year, week, mode, status, old_manager_id, end_reason,
                                                         new_manager_id, source, years, fee, asst_id, asst_keep, new_asst_id,
                                                         asst_fee, salary, player_id, spec) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (team_id, year, week, "now" if now else "next", "done" if now else "pending",
                       seat[1] if seat else None, reason, new_id, source, years, sv["fee"],
                       w["manager_id"] if w else None, int(sp["keep"]), new_asst, a_fee, salary,
                       int(key) if player else None, OT.dump_spec(x["spec"]) if player else None))
            if fired:
                CD.use(c, team_id, year, seat[1])
            if cq:
                CD.save(c, team_id, cond, cq, "hire", year, manager_id=new_id if now else None, order_id=None if now else cur.lastrowid)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        CO._log(f"🏟️ {info['name']} 감독 교체: {old_nm} → {x['name']} ({years}년 · 연봉 {CO._fmt(salary)})"
                + (f"  위약금 -{CO._fmt(sv['fee'] + a_fee)}" if sv["fee"] + a_fee else "")
                + (f" (수석 {CO._fmt(a_fee)} 포함)" if a_fee else "")
                + (f"  {x['club']['team']} 보상금 -{CO._fmt(comp)}" if comp else "")
                + ("" if now else " — 이번 시즌 뒤 은퇴하고 부임" if player else " — 다음 시즌부터")
                + (" · 조건 미달 해지(위약금 없음)" if fired else "")
                + (f" · 계약 조건: {CD.text(cond, CD.reference(conn, team_id)['league'])}" if cq else ""), year, week)
        if now:
            _after_now(conn, team_id, new_id)
            OS.sync(conn, clk)         # 새 감독·수석 계약(연봉 기록이 생긴 뒤)
        CO.save_soon()
        return {"ok": True, "fee": sv["fee"] + a_fee + comp, "comp": comp, "asst_fee": a_fee, "mode": "now" if now else "next",
                "manager_id": new_id, "assistant_id": w["manager_id"] if sp["keep"] else new_asst, "years": years, "salary": salary}
    finally:
        if own:
            conn.close()


def _name(conn, mid):
    return (briefs(conn, [mid], 0).get(int(mid)) or {}).get("display_name") or str(mid)


def _insert_rookie(c, r, mid=None):
    """고른 신인 한 명만 managers에 넣는다 — 번호(MG 코드)·능력·잠재력도 화면에 보인 값 그대로(시즌 전환의 빈 능력치 채움 대상이 아니게)."""
    from club import owner_talks as OT
    mid = OT.insert_manager(c, r["row"], mid)
    c.execute("UPDATE managers SET manager_ability=?, manager_potential=? WHERE id=?", (r["ability"], r["potential"], mid))
    return mid


def _seat_manager(c, team_id, mid, year, until, level, salary=None):
    """새 재임 시작 — 감독 시장의 부임과 같은 칸들을 채운다(ai_lifecycle._manager_turnover의 hires 반영과 같은 규칙).
    salary: 협상한 연봉 — 연봉 기록(manager_salary.reconcile과 같은 형식)에 바로 적는다. None이면 reconcile이 식으로 채운다."""
    from club import owner_staff as OS
    log = ""
    if salary:
        lid = c.execute("SELECT COALESCE(league_id, join_league_id) FROM teams WHERE id=?", (team_id,)).fetchone()[0]
        log = f"{year}:{int(salary)}:{lid}" + OS.b_flag(c, team_id)
    c.execute("""INSERT INTO team_managers(team_id, manager_id, start_year, end_year, job_kind, country_id, job_level,
                                           contract_log, salary_log) VALUES(?,?,?,NULL,'club',NULL,?,?,?)""",
              (team_id, mid, year, level, f"{year}:{until}", log))
    c.execute("UPDATE managers SET contract_until=?, status='club', jobless_since=NULL, "
              "best_level_year=CASE WHEN ? > COALESCE(career_best_level,0) THEN ? ELSE best_level_year END, "
              "career_best_level=MAX(COALESCE(career_best_level,0), ?), recent_level=?, "
              "clubs_managed=COALESCE(clubs_managed,0)+1 WHERE id=?", (until, level, year, level, level, mid))
    c.execute("UPDATE teams SET tactic_tendency=(SELECT style_attack FROM managers WHERE id=?) WHERE id=?", (mid, team_id))


def _after_now(conn, team_id, mid):
    """즉시 교체 뒤 — 연봉 기록, 경기 보정 캐시(이 팀만), 내 선수 소속팀이면 감독 성향·관계를 새로 시작."""
    from manager import manager_salary as MS
    MS.reconcile(conn)
    try:
        import game_engine as ge
        for nm in ("_team_formation_cache", "_team_formation_fit_cache"):
            getattr(ge, nm, {}).pop(team_id, None)
        cache = getattr(ge, "_mgr_match_bonus_cache", {})
        if cache.get("__built__"):          # 아직 안 만들어졌으면 다음 경기 때 새 감독으로 만들어진다
            from manager import manager_ability as MA
            from constants import MANAGER_MATCH_REL, manager_match_bonus
            ab = conn.execute("SELECT COALESCE(manager_ability,0) FROM managers WHERE id=?", (mid,)).fetchone()[0]
            v = float(ab) if MANAGER_MATCH_REL else manager_match_bonus(ab, MA.team_ovr_map(conn).get(team_id))
            if v:
                cache[team_id] = v
            else:
                cache.pop(team_id, None)
        me = conn.execute("SELECT current_team_id FROM my_player WHERE id=1").fetchone()
        if me and me[0] == team_id:
            mt = conn.execute("SELECT manager_type FROM managers WHERE id=?", (mid,)).fetchone()[0]
            ge.update_player(manager_type=mt, manager_relation=50, **ge._roll_manager_preferences())
    except Exception as e:
        print(f"[구단주] 감독 교체 뒤 화면·경기 갱신 실패(다음 시즌 전환 때 맞춰짐): {e}")


def apply_orders(c, year):
    """연도 전환 — 감독 시장 직후. 예약된 감독을 앉힌다. 반환: 감독이 바뀐 team_id 집합(포메이션 재검토 대상).
    기존 감독의 재임은 감독 시장이 시즌 평가 뒤 이미 닫았다(예약 팀은 경질·재계약 판정과 공석 채우기에서 빠진다)."""
    from club import club_owner as CO
    changed = set()
    for tid, o in pending_orders(c).items():
        info = _team_info(c, tid)
        if not info:
            continue
        # 정상이면 0행 — 혹시 남은 현직이 있으면 닫아 한 팀 두 감독을 막는다
        for lk in c.execute("SELECT id, manager_id FROM team_managers WHERE team_id=? AND end_year IS NULL "
                            "AND COALESCE(job_kind,'club')='club'", (tid,)).fetchall():
            c.execute("UPDATE team_managers SET end_year=?, end_reason=? WHERE id=?",
                      (year, o["end_reason"] or "sacked", lk[0]))
            c.execute("UPDATE managers SET status='free', contract_until=0, jobless_since=COALESCE(jobless_since, ?) "
                      "WHERE id=? AND retired=0", (year, lk[1]))
        mid = int(o["new_manager_id"]) if o["new_manager_id"] else _debut_player(c, tid, o, info, year)
        if o["source"] == "club":       # 정상이면 0행 — 원소속 구단 재임은 감독 시장이 닫았다
            c.execute("UPDATE team_managers SET end_year=?, end_reason='moved' WHERE manager_id=? AND end_year IS NULL", (year, mid))
        elif o["source"] == "nation":   # 정상이면 0건 — 연말 대표팀 평가가 닫고 후임도 뽑았다
            from manager import national_manager as NM
            NM.release(getattr(c, "connection", c), mid, year)
        c.execute("UPDATE club_manager_orders SET new_manager_id=? WHERE id=?", (mid, o["id"]))
        _seat_manager(c, tid, mid, year, year + int(o["years"]), info["level"], o["salary"])
        if o["asst_keep"] is not None:
            from club import owner_staff as OS
            OS.apply_assistant(c, o, mid, info["level"], year)
        c.execute("UPDATE club_manager_orders SET status='done' WHERE id=?", (o["id"],))
        changed.add(tid)
        CO._log(f"🏟️ 감독 부임: {_name(c, mid)} → {info['name']} ({o['years']}년)", year)
    return changed


def _debut_player(c, team_id, o, info, year):
    """은퇴를 앞두고 계약한 선수의 감독 행을 만든다(이 연도 전환에서 방금 은퇴했다 — ai_lifecycle._retire_and_replace). 은퇴가
    확인되지 않으면(정상이면 없음) 신인 첫 후보로 대신한다. 반환: managers.id"""
    from club import owner_talks as OT
    if o["player_id"] and not c.execute("SELECT 1 FROM ai_players WHERE id=?", (o["player_id"],)).fetchone():
        row, ab, pot = OT.load_spec(o["spec"])
        r = c.execute("SELECT manager_id FROM club_staff_codes WHERE team_id=? AND tag=?",
                      (team_id, f"player:{o['player_id']}")).fetchone()
        return _insert_rookie(c, {"row": row, "ability": ab, "potential": pot}, int(r[0]) if r else None)
    print(f"[구단주] 은퇴 예정 선수 {o['player_id']}가 은퇴하지 않아 신인 감독으로 대신함")
    return _insert_rookie(c, _rookies(c, team_id, info, year)[0])