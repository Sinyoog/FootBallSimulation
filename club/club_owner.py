# -*- coding: utf-8 -*-
"""club_owner.py — 구단 구매(구단주) 기본 세팅. [2026-10 신설, 신민용 확정]

신민용 확정 방향:
  · [2026-12-19 가격 재설계, 신민용 확정] 가격 = 선수단 가치 × 2 + 구단 브랜드 가치 (_club_price 주석 참고).
    (예전: 그 해 선수단 추정 몸값 합 × 1.5)
  · [2026-12-22 신민용 확정] B군(리그를 뛰는 산하팀 — 카스티야·C팀 등)은 모구단과 한 묶음이다. 가격에 B군 선수단
    가치 × 2를 더하고(_club_price), 모구단을 사고팔면 B군도 같이 넘어간다. 소유 행(club_ownership)은 모구단 하나만
    남기고 B군은 볼 때마다 teams.parent_team_id로 찾는다(b_team_ids) — 산하팀이 새로 생기거나 없어져도 어긋나지 않는다.
  · 현역 선수·은퇴 후 모두 살 수 있다. 사고팔기는 오프시즌(OWNER_WINDOW_WEEKS)과 매년 1주차(OWNER_TRADE_EXTRA_WEEKS)에만.
  · [2026-10 변경, 신민용 확정] 여러 구단을 동시에 소유할 수 있다(멀티클럽 오너십). 구단마다 예산·감독
    선임·매입·매각 기록이 따로다 — 개인 자산(my_player.total_assets)에서 원하는 구단 예산으로 넣고,
    구단 예산끼리는 절대 자동으로 합치거나 옮기지 않는다. 같은 대회 소유 구단 간 거래 제한 같은
    규칙은 아직 없다(필요하면 나중에 별도로).
  · 역할 구분 — "구단주일 때는 감독만 선임, 감독일 때는 선수 영입(금액 한도 있음)".
      구단주: 이적 투자금을 넣고(owner_invest), 감독을 바꾼다(owner_manager.change_manager).
              선수 영입은 직접 못 한다.
      사용자 감독: 선수 영입은 구단 예산 한도 안에서만 — club_budget_spend가 그 한도 검사 창구다.
              (감독 모드 화면·영입 흐름은 아직 없다. 감독 모드를 만들 때 이 함수로 붙인다.)
  · 이번 범위는 함수·저장만(UI 없음).

[게임 진행 영향] 구단을 사지 않으면 지금과 100% 같다 — 소유 행이 없으면 아래 연결부
(ai_lifecycle._manager_turnover의 구단주 팀 분기, run_ai_offseason의 선임 적용)가 전부 빈
집합이라 아무것도 안 바뀐다. 난수는 어디에서도 쓰지 않는다.

[구단주 팀의 감독 — AI 시장과의 관계]
  · AI 시장은 구단주 팀 감독을 경질하지 않는다(경질·교체는 구단주 몫). 계약이 끝나면
    OWNER_AUTO_RENEW_YEARS년 자동 재계약 — 바꾸고 싶으면 구단주가 새 감독을 선임한다.
    [2026-12-26] 계약 마지막 해에 "이번 시즌까지만"을 골랐으면 재계약하지 않고 만료로 떠난다(owner_manager [계약 만료]).
  · 은퇴·대표팀 이동·다른 클럽 이직으로 자리가 비면 예전처럼 AI 시장이 채운다(구단주는 이후 교체 가능).
  · [2026-12-22 신민용 확정] 감독 교체는 owner_manager.py — 시즌 중에는 바로, 시즌이 끝난 뒤에는 위약금만 바로 내고
    부임은 연도 전환의 감독 시장이 기존 감독을 평가한 직후(apply_owner_appointments)다. 위약금은 개인 자산에서 낸다.

금액 단위는 게임 공통 천원(fmt_money와 같다)."""
import json
import sqlite3

from constants import INTL_CALLUP_WEEK, INTL_OFFSEASON_WEEK_END

CLUB_PRICE_MULT = 2.0                 # [2026-12-19] 선수단 몸값 합 × 2 (예전 1.5)
CLUB_PRICE_FLOOR = 10_000             # 최저 가격 1천만원(선수단 몸값이 거의 0인 팀 대비)
# [2026-12-19 신민용 확정] 구단 브랜드 가치 — 명문 등급(data.prestige_clubs 지정 목록 그대로)별 기본 금액, 2025년 금액·천원.
# 실존 구단별 예외·임의 보정은 두지 않는다.
CLUB_BRAND_BASE_2025 = {3: 3_000_000_000, 2: 1_800_000_000, 1: 800_000_000}   # 3조 / 1조 8,000억 / 8,000억
CLUB_BRAND_BASE_YEAR = 2025           # 위 금액의 기준 연도 — 시대 지수 = fee_index(그 해) / fee_index(2025)
CLUB_BRAND_MARKET_EXP = 1.5           # 시장 보정 L(나라 1부 선수단 몸값 중앙값 / 잉글랜드 1부 중앙값)의 지수
CLUB_BRAND_REF_COUNTRY = "잉글랜드"     # 시장 보정 기준 나라(L = 1)
CLUB_MARKET_MIN_TEAMS = 6             # 나라 1부가 이보다 적으면 같은 리그 등급 나라들의 1부를 합쳐 중앙값을 쓴다
CLUB_TIER_AVG_SEASONS = 3             # 부수 평균에 쓰는 시즌 수(이번 시즌 + 지난 시즌 최대 2개, 있는 만큼만)
OWNER_WINDOW_WEEKS = (INTL_CALLUP_WEEK, INTL_OFFSEASON_WEEK_END)   # 45~52주 — 승강 PO 다음 주부터 연말
OWNER_AUTO_RENEW_YEARS = 2            # 구단주 팀 감독 계약 만료 시 자동 재계약 기간

DDL = (
    """CREATE TABLE IF NOT EXISTS club_ownership(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        team_id INTEGER, start_year INTEGER, start_week INTEGER,
        end_year INTEGER, end_week INTEGER,
        price_paid INTEGER DEFAULT 0, sale_price INTEGER DEFAULT 0,
        pending_manager_id INTEGER, pending_years INTEGER DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS club_budget(
        team_id INTEGER PRIMARY KEY, balance INTEGER DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS club_budget_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        team_id INTEGER, year INTEGER, week INTEGER,
        kind TEXT, amount INTEGER, note TEXT DEFAULT '')""",
)
# [2026-12-19 신민용 요청: "구단을 사면 이름을 바꿀 수 있게 — AI 선수 이름처럼 비워 두면 원래 이름으로"]
# teams.name은 원래 이름 그대로 둔다 — 우승 기록(trophy_log.team_name)·명문 등급표(data.prestige_clubs)·승강 기록이 전부
# 이 이름으로 이어져 있어서, 원본을 바꾸면 그 구단의 옛 기록·판정이 끊긴다. 바꾼 이름은 이 표에만 두고 화면에서
# 보여줄 때만 바꿔 쓴다(display_team_names). 이름을 비우면 행을 지워 원래 이름으로 돌아간다.
DDL = DDL + (
    """CREATE TABLE IF NOT EXISTS team_custom_names(
        team_id INTEGER PRIMARY KEY, custom_name TEXT, year INTEGER, week INTEGER)""",
    # [2026-12-19 신민용 요청: "대표 구단 3개는 상세 창에서 저장하면 메인 화면에 뜨게"] slot 1~3
    """CREATE TABLE IF NOT EXISTS club_owner_featured(
        slot INTEGER PRIMARY KEY, team_id INTEGER)""",
)
FEATURED_MAX = 3
CLUB_NAME_MAX = 30
RESET_TABLES = ("club_ownership", "club_budget", "club_budget_log", "team_custom_names", "club_owner_featured",
                "club_manager_orders", "club_manager_plans", "club_manager_conds",
                "club_manager_cond_results", "club_staff_contracts", "club_staff_pay", "club_staff_payroll",
                "club_staff_talks", "club_staff_codes")


def create_tables(c):
    for s in DDL:
        c.execute(s)
    if "log_from" not in {r[1] for r in c.execute("PRAGMA table_info(club_ownership)")}:
        c.execute("ALTER TABLE club_ownership ADD COLUMN log_from TEXT")       # 산 때까지의 마지막 이적 기록 번호(club_finance.log_mark)
    from club import owner_manager
    owner_manager.create_tables(c)
    from club import owner_staff
    from club import owner_talks
    owner_staff.create_tables(c)
    owner_talks.create_tables(c)
    from club import owner_conditions
    owner_conditions.create_tables(c)      # [2026-12-26] 조건부 계약
    from founding import club_founding
    club_founding.create_tables(c)         # [2026-12-23] 구단 창설
    # [2026-12-19] 구단 가격의 부수 평균(_played_tiers)이 구단별 지난 시즌 리그를 빨리 찾게 — 기존 세이브는 처음 불러올 때
    # 한 번 만들어진다. hist가 아직 없거나(구세이브 변환 중 등) 표가 없으면 조용히 넘어간다(가격 계산은 색인 없이도 맞다).
    try:
        c.execute("CREATE INDEX IF NOT EXISTS hist.idx_lss_team_year ON league_season_standings(team_id, year)")
    except sqlite3.OperationalError:
        pass


def _with_conn(conn):
    if conn is not None:
        return conn, False
    from database import get_conn
    return get_conn(), True


def _clock(conn):
    r = conn.execute("SELECT current_year, current_week FROM season_state WHERE id=1").fetchone()
    return (int(r[0]), int(r[1])) if r else (None, None)


def in_owner_window(week):
    """오프시즌(45~52주)."""
    return week is not None and OWNER_WINDOW_WEEKS[0] <= int(week) <= OWNER_WINDOW_WEEKS[1]


# [2026-12-19 신민용 요청: "구매 기간은 1주차도 가능하게"] 구단 사고팔기는 매년 1주차도 허용한다(감독 교체는 언제나).
OWNER_TRADE_EXTRA_WEEKS = (1,)
TRADE_WINDOW_TEXT = f"1주차·{OWNER_WINDOW_WEEKS[0]}~{OWNER_WINDOW_WEEKS[1]}주"


def in_trade_window(week):
    """구단 매입·매각 가능 주차 — 오프시즌(45~52주) + 매년 1주차."""
    return in_owner_window(week) or (week is not None and int(week) in OWNER_TRADE_EXTRA_WEEKS)


def _assets(conn):
    r = conn.execute("SELECT COALESCE(total_assets, 0) FROM my_player WHERE id=1").fetchone()
    return int(r[0]) if r else 0


def _log(text, year=None, week=None):
    try:
        from game_engine import add_log
        add_log(text, "salary", year=year, week=week)
    except Exception:
        pass


def _fmt(v):
    try:
        from game_engine import fmt_money
        return fmt_money(int(v))
    except Exception:
        return f"{int(v):,}천원"


def _fail(reason, **kw):
    return {"ok": False, "reason": reason, **kw}


# ════════════════════════════════════════════════════════════════
# 조회
# ════════════════════════════════════════════════════════════════
def current_ownership(team_id, conn=None):
    """team_id를 지금 소유 중이면 그 소유 행(dict), 아니면 None."""
    conn, own = _with_conn(conn)
    try:
        r = conn.execute("SELECT * FROM club_ownership WHERE team_id=? AND end_year IS NULL "
                         "ORDER BY id DESC LIMIT 1", (team_id,)).fetchone()
        return dict(r) if r else None
    except sqlite3.OperationalError:
        return None
    finally:
        if own:
            conn.close()


def current_ownerships(conn=None):
    """지금 소유 중인 구단 행 전부(구매 순)."""
    conn, own = _with_conn(conn)
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM club_ownership WHERE end_year IS NULL ORDER BY id")]
    except sqlite3.OperationalError:
        return []
    finally:
        if own:
            conn.close()


def b_team_ids(team_id, conn=None):
    """이 구단의 B군(리그를 뛰는 산하팀) id 목록 — 부수 높은 순. 산하팀 아래 산하팀도 포함, 가상 유스팀(리그 없음)은 제외."""
    conn, own = _with_conn(conn)
    try:
        found, todo = {}, [int(team_id)]
        while todo:
            rows = conn.execute(
                f"""SELECT t.id, l.tier FROM teams t JOIN leagues l ON l.id = t.league_id
                    WHERE t.classification_status = 'AFFILIATE'
                      AND t.parent_team_id IN ({','.join('?' * len(todo))})""", todo).fetchall()
            todo = [int(r[0]) for r in rows if int(r[0]) not in found and int(r[0]) != int(team_id)]
            for r in rows:
                if int(r[0]) in todo:
                    found[int(r[0])] = int(r[1] or 99)
        return sorted(found, key=lambda t: (found[t], t))
    except sqlite3.OperationalError:
        return []
    finally:
        if own:
            conn.close()


def owned_team_ids(conn=None, with_b=True):
    """구단주 팀 집합 — 감독 시장이 경질·재계약을 건너뛸 때 쓴다. 소유가 없으면 빈 집합.
    [2026-12-22 신민용 확정] 산 구단의 B군도 포함한다. with_b=False면 직접 산 구단만(경기 엔진 대상 — controlled_matches)."""
    conn, own = _with_conn(conn)
    try:
        ids = {int(r[0]) for r in conn.execute(
            "SELECT team_id FROM club_ownership WHERE end_year IS NULL")}
        if with_b:
            for t in sorted(ids):
                ids.update(b_team_ids(t, conn))
        return ids
    except sqlite3.OperationalError:
        return set()
    finally:
        if own:
            conn.close()


# ════════════════════════════════════════════════════════════════
# 구단 이름 바꾸기(소유 구단만) · 화면 표시 이름
# ════════════════════════════════════════════════════════════════
def display_team_names(team_ids=None, conn=None):
    """{team_id: 바꾼 이름} — 이름을 바꾼 구단만 키가 있다(없으면 호출부가 teams.name을 그대로 쓴다).
    team_ids=None이면 전부. 표가 없는 세이브면 빈 dict."""
    conn, own = _with_conn(conn)
    try:
        if team_ids is None:
            rows = conn.execute("SELECT team_id, custom_name FROM team_custom_names").fetchall()
        else:
            ids = [int(t) for t in team_ids if t]
            if not ids:
                return {}
            rows = []
            for k in range(0, len(ids), 500):
                part = ids[k:k + 500]
                rows += conn.execute(f"SELECT team_id, custom_name FROM team_custom_names "
                                     f"WHERE team_id IN ({','.join('?' * len(part))})", part).fetchall()
        return {int(r[0]): r[1] for r in rows if (r[1] or "").strip()}
    except sqlite3.OperationalError:
        return {}
    finally:
        if own:
            conn.close()


def display_team_name(team_id, fallback="", conn=None):
    """구단 하나의 화면 표시 이름 — 바꾼 이름, 없으면 fallback(보통 teams.name)."""
    return display_team_names([team_id], conn).get(int(team_id) if team_id else 0) or fallback


def original_team_name(team_id, conn=None):
    conn, own = _with_conn(conn)
    try:
        r = conn.execute("SELECT name FROM teams WHERE id=?", (team_id,)).fetchone()
        return r[0] if r else ""
    finally:
        if own:
            conn.close()


def rename_club(team_id, name, conn=None):
    """소유 중인 구단의 이름을 바꾼다. 비우면(공백만이어도) 원래 이름으로 되돌린다.
    다른 구단의 원래 이름·바꾼 이름과 같으면 안 된다(검색·기록에서 헷갈리지 않게). 반환 {"ok", "reason", "name"}."""
    conn, own = _with_conn(conn)
    try:
        if not current_ownership(team_id, conn):
            return _fail("소유한 구단만 이름을 바꿀 수 있음")
        orig = original_team_name(team_id, conn)
        name = " ".join((name or "").split())
        year, week = _clock(conn)
        if not name or name == orig:
            conn.execute("DELETE FROM team_custom_names WHERE team_id=?", (team_id,))
            conn.commit()
            return {"ok": True, "name": orig, "reverted": True}
        if len(name) > CLUB_NAME_MAX:
            return _fail(f"이름은 {CLUB_NAME_MAX}자까지")
        if conn.execute("SELECT 1 FROM teams WHERE name=? AND id<>?", (name, team_id)).fetchone() or \
                conn.execute("SELECT 1 FROM team_custom_names WHERE custom_name=? AND team_id<>?",
                             (name, team_id)).fetchone():
            return _fail("다른 구단이 이미 쓰는 이름")
        conn.execute("""INSERT INTO team_custom_names(team_id, custom_name, year, week) VALUES(?,?,?,?)
                        ON CONFLICT(team_id) DO UPDATE SET custom_name=excluded.custom_name,
                        year=excluded.year, week=excluded.week""", (team_id, name, year, week))
        conn.commit()
        _log(f"🏟️ 구단 이름 변경: {orig} → {name}", year, week)
        return {"ok": True, "name": name, "reverted": False}
    finally:
        if own:
            conn.close()


# ════════════════════════════════════════════════════════════════
# 대표 구단(메인 화면 '내 구단' 상자에 보이는 최대 3개)
# ════════════════════════════════════════════════════════════════
def featured_team_ids(conn=None):
    """메인 화면에 보일 구단 — 올려 둔 구단(지금도 소유 중인 것만, 올린 순서). 한 번도 올리기·내리기를 안 했으면
    구매 순 앞 3개(예전 세이브·첫 구매). 0번 칸(team_id 비움)은 '사용자가 정했다'는 표시 — 다 내려도 비어 있게."""
    conn, own = _with_conn(conn)
    try:
        owned = [int(o["team_id"]) for o in current_ownerships(conn)]
        try:
            rows = conn.execute("SELECT slot, team_id FROM club_owner_featured ORDER BY slot").fetchall()
        except sqlite3.OperationalError:
            rows = []
        if not rows:
            return owned[:FEATURED_MAX]
        return [int(r[1]) for r in rows if r[0] > 0 and r[1] is not None and int(r[1]) in owned][:FEATURED_MAX]
    finally:
        if own:
            conn.close()


def has_saved_featured(conn=None):
    conn, own = _with_conn(conn)
    try:
        return conn.execute("SELECT 1 FROM club_owner_featured LIMIT 1").fetchone() is not None
    except sqlite3.OperationalError:
        return False
    finally:
        if own:
            conn.close()


def set_featured(team_ids, conn=None):
    """대표 구단 저장(최대 3개, 소유 중인 구단만, 준 순서대로). 빈 목록 = 저장 지움(구매 순 앞 3개로)."""
    conn, own = _with_conn(conn)
    try:
        owned = {int(o["team_id"]) for o in current_ownerships(conn)}
        ids = []
        for t in team_ids or []:
            t = int(t)
            if t in owned and t not in ids:
                ids.append(t)
        if len(ids) > FEATURED_MAX:
            return _fail(f"대표 구단은 최대 {FEATURED_MAX}개")
        conn.execute("DELETE FROM club_owner_featured")
        conn.executemany("INSERT INTO club_owner_featured(slot, team_id) VALUES(?,?)",
                         [(0, None)] + [(i + 1, t) for i, t in enumerate(ids)])
        conn.commit()
        return {"ok": True, "team_ids": ids}
    finally:
        if own:
            conn.close()


def feature_add(team_id, conn=None):
    """[2026-12-19 신민용 요청: "메인 화면 올리기"] 소유 구단 하나를 메인 화면에 올린다(맨 뒤에, 최대 3개)."""
    conn, own = _with_conn(conn)
    try:
        cur = featured_team_ids(conn)
        if int(team_id) in cur:
            return {"ok": True, "team_ids": cur}
        if len(cur) >= FEATURED_MAX:
            return _fail(f"메인 화면에는 최대 {FEATURED_MAX}개까지 — 먼저 하나를 내려 주세요")
        return set_featured(cur + [int(team_id)], conn)
    finally:
        if own:
            conn.close()


def feature_remove(team_id, conn=None):
    """[2026-12-19 신민용 요청: "메인에서 내리기"] 메인 화면에서 내린다(남은 구단 순서는 그대로)."""
    conn, own = _with_conn(conn)
    try:
        return set_featured([t for t in featured_team_ids(conn) if t != int(team_id)], conn)
    finally:
        if own:
            conn.close()


def club_price(team_id, year=None, conn=None):
    """구단 가격(천원) — _club_price 주석 참고. 몸값은 재정 화면 "최고/최저 몸값"과 같은 economy.estimate_transfer_fee(난수 없음)."""
    from economy import display_rank_scope
    # [2026-11] 가격 계산이 게임의 세계 순위표를 건드리지 않게 화면 전용 범위에서 계산한다
    # (그 해 게임 순위표가 이미 있으면 그것을 그대로 쓰므로 값은 예전과 같다).
    with display_rank_scope():
        return _club_price(team_id, year, conn)


def _team_row(conn, team_id):
    return conn.execute(
        """SELECT t.id, t.name AS tname, cn.name AS cname, cn.grade AS ngrade, l.tier AS tier
           FROM teams t JOIN leagues l ON l.id = COALESCE(t.league_id, t.join_league_id)
           JOIN countries cn ON l.country_id = cn.id WHERE t.id=?""", (team_id,)).fetchone()


def _grade_of(cname, ngrade):
    from constants import get_country_league_grade
    try:
        return get_country_league_grade(cname, ngrade)
    except Exception:
        return ngrade


def _squad(conn, team_id, with_me=True):
    """(ovr, age, position) 목록 — AI 선수 + (소속이면) 내 선수."""
    squad = [(r[0], r[1], r[2]) for r in conn.execute(
        "SELECT ovr, age, position FROM ai_players WHERE team_id=?", (team_id,))]
    if with_me:
        me = conn.execute("SELECT ovr, age, position, current_team_id FROM my_player WHERE id=1").fetchone()
        if me and me["current_team_id"] == team_id:
            squad.append((me["ovr"], me["age"], me["position"]))
    return squad


def _squad_value(squad, grade, tier, cname, tname, year):
    """선수단 추정 몸값 합(천원) — 같은 선수단을 tier 부수 구단으로 본 값."""
    from economy import estimate_transfer_fee
    total = 0
    for ovr, age, pos in squad:
        if not ovr:
            continue
        try:
            total += int(estimate_transfer_fee(grade, tier or 1, ovr, country=cname, team_name=tname,
                                               position=pos or None, age=age, year=year) or 0)
        except Exception:
            continue
    return total


def _played_tiers(conn, team_id, cur_tier, year):
    """부수 평균에 쓸 부수 목록 — [이번 시즌(지금 소속 리그)] + 지난 시즌들에 실제로 뛴 리그의 부수(최근부터, 최대
    CLUB_TIER_AVG_SEASONS − 1개). 기록이 없는 시즌은 넣지 않는다(첫해면 이번 시즌 하나). 이번 해(year) 기록은 이미
    이번 시즌이므로 빼고 year 미만만 본다(시즌이 기록표로 옮겨진 뒤에 불러도 같은 시즌을 두 번 세지 않게)."""
    tiers = [int(cur_tier or 1)]
    try:
        rows = conn.execute(
            """SELECT s.year, l.tier FROM league_season_standings s JOIN leagues l ON l.id = s.league_id
               WHERE s.team_id=? AND s.year < ? ORDER BY s.year DESC""", (team_id, year)).fetchall()
    except sqlite3.OperationalError:
        rows = []
    seen = set()
    for y, t in rows:
        if y in seen or t is None:
            continue
        seen.add(y)
        tiers.append(int(t))
        if len(tiers) >= CLUB_TIER_AVG_SEASONS:
            break
    return tiers


def _squad_value_avg(conn, t, year):
    """(선수단 가치, 평균에 쓴 부수 목록) — t(_team_row)의 지금 선수단을 최근 시즌에 뛴 부수들로 평가한 평균."""
    grade = _grade_of(t["cname"], t["ngrade"])
    squad = _squad(conn, t["id"])
    tiers = _played_tiers(conn, t["id"], t["tier"], year)
    by_tier = {tr: _squad_value(squad, grade, tr, t["cname"], t["tname"], year) for tr in set(tiers)}
    return sum(by_tier[tr] for tr in tiers) / len(tiers), tiers


_MARKET_CACHE = {}       # (DB 경로, 연도, 주차, 나라) → 1부 선수단 몸값 중앙값 — 같은 주 안에서 여러 구단 가격을 낼 때 재사용


def _top_flight_median(conn, cname, year):
    """그 나라 1부 구단들의 선수단 몸값 중앙값(천원, 그 해 금액). 1부가 CLUB_MARKET_MIN_TEAMS팀 미만이면 같은 리그
    등급 나라들의 1부 구단을 합쳐서 잰다. 1부가 없으면 None."""
    import statistics
    import database as _db
    week = _clock(conn)[1]
    key = (getattr(_db, "DB_PATH", ""), year, week, cname)
    if key in _MARKET_CACHE:
        return _MARKET_CACHE[key]
    rows = conn.execute(
        """SELECT t.id, t.name, cn.name, cn.grade FROM teams t JOIN leagues l ON t.league_id = l.id
           JOIN countries cn ON l.country_id = cn.id WHERE l.tier = 1 AND cn.name = ?""", (cname,)).fetchall()
    if 0 < len(rows) < CLUB_MARKET_MIN_TEAMS:
        g = _grade_of(rows[0][2], rows[0][3])
        pool = [r for r in conn.execute(
            """SELECT t.id, t.name, cn.name, cn.grade FROM teams t JOIN leagues l ON t.league_id = l.id
               JOIN countries cn ON l.country_id = cn.id WHERE l.tier = 1""").fetchall()
                if _grade_of(r[2], r[3]) == g]
        if len(pool) >= CLUB_MARKET_MIN_TEAMS:
            rows = pool
    vals = [_squad_value(_squad(conn, r[0], with_me=False), _grade_of(r[2], r[3]), 1, r[2], r[1], year) for r in rows]
    med = statistics.median(vals) if vals else None
    if len(_MARKET_CACHE) > 512:
        _MARKET_CACHE.clear()
    _MARKET_CACHE[key] = med
    return med


def club_brand_value(team_id, year=None, conn=None):
    """구단 브랜드 가치(천원) = 명문 등급 기본 금액 × L^1.5 × 시대 지수. 명문이 아니면 0.
    L = 그 나라 1부 선수단 몸값 중앙값 / 잉글랜드 1부 중앙값 — 지금 뛰는 부수가 아니라 나라 기준이라 강등돼도 유지된다.
    시대 지수 = economy.fee_index(year) / fee_index(2025)(이적료와 같은 지수)."""
    conn, own = _with_conn(conn)
    try:
        if year is None:
            year = _clock(conn)[0]
        t = _team_row(conn, team_id)
        if not t:
            return 0
        from data.prestige_clubs import prestige_level
        base = CLUB_BRAND_BASE_2025.get(prestige_level(t["cname"], t["tname"]), 0)
        if not base:
            return 0
        from economy import display_rank_scope, fee_index
        with display_rank_scope():
            ref = _top_flight_median(conn, CLUB_BRAND_REF_COUNTRY, year)
            mine = _top_flight_median(conn, t["cname"], year)
        if not ref or mine is None:
            return 0
        era = fee_index(year) / fee_index(CLUB_BRAND_BASE_YEAR)
        return int(round(base * (mine / ref) ** CLUB_BRAND_MARKET_EXP * era))
    finally:
        if own:
            conn.close()


def club_price_parts(team_id, year=None, conn=None):
    """가격 구성(천원) — {"squad": 선수단 가치(부수 평균, 배수 전), "squad_part": × CLUB_PRICE_MULT, "brand": 브랜드,
    "b_part": B군 선수단 가치 합 × CLUB_PRICE_MULT, "b_teams": [{"id", "part"}], "tiers": 평균에 쓴 부수 목록,
    "price": 최종 가격}. 구단 정보 화면·테스트용. 없는 팀이면 None."""
    from economy import display_rank_scope
    conn, own = _with_conn(conn)
    try:
        if year is None:
            year = _clock(conn)[0]
        t = _team_row(conn, team_id)
        if not t:
            return None
        with display_rank_scope():
            squad_v, tiers = _squad_value_avg(conn, t, year)
            b_vals = []                       # B군 — 모구단과 같은 방식(그 팀 부수 기준), 브랜드는 모구단에 한 번만
            for bid in b_team_ids(team_id, conn):
                bt = _team_row(conn, bid)
                if bt:
                    b_vals.append((bid, _squad_value_avg(conn, bt, year)[0]))
        brand = club_brand_value(team_id, year, conn)
        b_v = sum(v for _b, v in b_vals)
        price = max(CLUB_PRICE_FLOOR, int(round((squad_v + b_v) * CLUB_PRICE_MULT + brand)))
        return {"squad": int(round(squad_v)), "squad_part": int(round(squad_v * CLUB_PRICE_MULT)), "brand": brand,
                "b_part": int(round(b_v * CLUB_PRICE_MULT)),
                "b_teams": [{"id": b, "part": int(round(v * CLUB_PRICE_MULT))} for b, v in b_vals],
                "tiers": tiers, "price": price}
    finally:
        if own:
            conn.close()


def _club_price(team_id, year, conn):
    """[2026-12-19 가격 재설계, 신민용 확정]
    가격 = (선수단 가치 + B군 선수단 가치 합) × CLUB_PRICE_MULT(2) + 브랜드 가치(club_brand_value), 최저 CLUB_PRICE_FLOOR,
    천원 정수(반올림). [2026-12-22 신민용 확정] B군 몫 추가 — B군이 없는 구단은 예전 가격 그대로.
      · 선수단 가치 = 지금 선수단(AI + 소속이면 내 선수)을 최근 시즌들에 실제로 뛴 부수(이번 시즌 + 지난 시즌 최대 2개,
        있는 만큼만)로 각각 평가한 몸값의 평균 — 승격·강등 직후 가격이 한 번에 몇 배씩 뛰지 않고 2~3년에 걸쳐 따라간다.
        선수단 자체는 지금 값이라 선수를 팔면 그 선수 몸값 × 2(부수 평균 기준)만큼 바로 내려간다.
      · 브랜드 가치는 나라 기준이라 강등돼도 그대로.
    난수·게임 상태 변경 없음(읽기만)."""
    parts = club_price_parts(team_id, year, conn)
    return None if parts is None else parts["price"]


def club_budget(team_id, conn=None):
    conn, own = _with_conn(conn)
    try:
        r = conn.execute("SELECT balance FROM club_budget WHERE team_id=?", (team_id,)).fetchone()
        return int(r[0]) if r else 0
    except sqlite3.OperationalError:
        return 0
    finally:
        if own:
            conn.close()


def _budget_add(conn, team_id, amount, kind, note, year, week):
    conn.execute("INSERT OR IGNORE INTO club_budget(team_id, balance) VALUES(?, 0)", (team_id,))
    conn.execute("UPDATE club_budget SET balance = balance + ? WHERE team_id=?", (int(amount), team_id))
    conn.execute("INSERT INTO club_budget_log(team_id, year, week, kind, amount, note) "
                 "VALUES(?,?,?,?,?,?)", (team_id, year, week, kind, int(amount), note))


# ════════════════════════════════════════════════════════════════
# 구단주 행동 — 반환은 {"ok": bool, "reason": 실패 사유, ...}
# ════════════════════════════════════════════════════════════════
def save_soon():
    """[2026-12-23 신민용 리포트: "방금 산 구단과 넣은 자식들이 백수가 됐다"] 매매·감독 선임을 확정하면 뒤에서 바로 자동저장한다 — 예전엔
    4주마다 하는 자동저장이나 정상 종료 전에 게임이 꺼지면 그 사이 한 일이 사라졌다."""
    try:
        from database import flush_to_disk_async
        flush_to_disk_async()
    except Exception as e:
        print(f"[구단주] 자동저장 실패(다음 자동저장 때 저장됨): {e}")


def _take_club(conn, team_id, year, week, paid):
    """내 구단으로 만든다(구매·창설 공통) — 돈을 빼고 소유 기록·예산·메인 화면 자리를 만든다. 반환 소유 기록 id."""
    conn.execute("UPDATE my_player SET total_assets = total_assets - ? WHERE id=1", (paid,))
    oid = conn.execute("INSERT INTO club_ownership(team_id, start_year, start_week, price_paid) "
                       "VALUES(?,?,?,?)", (team_id, year, week, paid)).lastrowid
    from club import club_finance                 # 이미 끝난 이적은 내 이적 손익에 넣지 않는다
    conn.execute("UPDATE club_ownership SET log_from=? WHERE id=?", (json.dumps(club_finance.log_mark(conn)), oid))
    conn.execute("INSERT OR IGNORE INTO club_budget(team_id, balance) VALUES(?, 0)", (team_id,))
    # [2026-12-19] 메인 화면 자리가 비어 있으면 새로 산 구단을 바로 올린다(정한 적이 없으면 구매 순 앞 3개라 그대로)
    try:
        if has_saved_featured(conn):
            cur = featured_team_ids(conn)
            if len(cur) < FEATURED_MAX and int(team_id) not in cur:
                conn.execute("DELETE FROM club_owner_featured")
                conn.executemany("INSERT INTO club_owner_featured(slot, team_id) VALUES(?,?)",
                                 [(0, None)] + [(i + 1, x) for i, x in enumerate(cur + [int(team_id)])])
    except sqlite3.OperationalError:
        pass
    return oid


def buy_club(team_id, conn=None):
    """오프시즌에 구단을 산다(B군도 함께). 내 총자산에서 가격을 뺀다. 여러 구단 소유 가능, 산하(B)팀 단독·군팀 불가."""
    conn, own = _with_conn(conn)
    try:
        year, week = _clock(conn)
        if not in_trade_window(week):
            return _fail(f"구단 매매는 {TRADE_WINDOW_TEXT}에만 가능")
        if current_ownership(team_id, conn):
            return _fail("이미 소유한 구단")
        t = conn.execute("SELECT id, name, parent_team_id FROM teams WHERE id=?", (team_id,)).fetchone()
        if not t:
            return _fail("없는 팀")
        if t["parent_team_id"]:
            return _fail("산하팀은 따로 살 수 없음 — 모구단을 사면 함께 따라옴")
        try:
            from military_service import is_military_team
            if is_military_team(conn, team_id):
                return _fail("군팀은 살 수 없음")
        except ImportError:
            pass
        price = club_price(team_id, year, conn)
        assets = _assets(conn)
        if price is None:
            return _fail("가격 계산 불가")
        if assets < price:
            return _fail("자산 부족", price=price, assets=assets)
        _take_club(conn, team_id, year, week, price)
        conn.commit()
        from club import owner_staff                 # [2026-12-22 3-1단계] 감독·코치 계약과 연봉 장부 시작
        owner_staff.refresh(conn)
        n_b = len(b_team_ids(team_id, conn))
        _log(f"🏟️ 구단 구매: {t['name']}" + (f" (B군 {n_b}팀 포함)" if n_b else "")
             + f"  -{_fmt(price)}  (총자산: {_fmt(assets - price)})", year, week)
        from club import owner_manager
        owner_manager.notice(conn, year, week, only=team_id)      # [2026-12-26] 올해로 끝나는 감독 계약이 있으면 바로 알린다
        save_soon()
        return {"ok": True, "price": price, "assets": assets - price}
    finally:
        if own:
            conn.close()


def sell_club(team_id, conn=None):
    """오프시즌에 소유 구단 하나를 지금 가격으로 판다(B군도 함께). 그 구단의 남은 예산도 돌려받는다(다른 소유 구단
    예산은 그대로). 이미 위약금을 내고 정해 둔 새 감독은 팔아도 그대로 부임한다.
    [2026-12-23] 직접 만든 구단은 매각 금지 기간과 매각가가 따로 있다(founding/club_founding.py sale_block·sale_price)."""
    conn, own = _with_conn(conn)
    try:
        year, week = _clock(conn)
        if not in_trade_window(week):
            return _fail(f"구단 매매는 {TRADE_WINDOW_TEXT}에만 가능")
        o = current_ownership(team_id, conn)
        if not o:
            return _fail("소유한 구단이 아님")
        tid = o["team_id"]
        from founding import club_founding
        why = club_founding.sale_block(tid, conn)
        if why:
            return _fail(why)
        price = club_founding.sale_price(tid, year, conn) or 0
        from club import owner_manager
        from club import owner_staff
        clk = owner_manager._now(conn)
        owner_staff.settle(conn, clk, commit=False)      # 리그가 끝난 해의 결산이 아직이면 먼저 한다(흑자면 예산이 늘어 아래에서 돌려받는다)
        from club import club_finance
        what = "연말 이적 손익" + ("·클럽 월드컵 상금" if club_finance._pending_cwc(conn, tid) else "")
        moved, owe = club_finance.sell_transfers(conn, tid, clk)      # 아직 결산하지 않은 이적 손익(1주차 매각 = 직전 연말 이적)·클럽 월드컵 상금
        from club import club_invest
        fund = club_invest.on_sell(conn, tid, (year, week))   # 안 쓴 이적 투자금 — 돌려받는다
        left = club_budget(tid, conn)
        if left:
            _budget_add(conn, tid, -left, "withdraw", "매각 정산", year, week)
        from club import owner_conditions
        owner_conditions.on_sell(conn, [tid] + list(b_team_ids(tid, conn)))
        debt = owner_staff.on_sell(conn, tid, clk) + owe      # 못 낸 연봉·시즌 결산은 매각 대금에서 뺀다
        conn.execute("UPDATE my_player SET total_assets = total_assets + ? WHERE id=1", (price + left + fund - debt,))
        conn.execute("UPDATE club_ownership SET end_year=?, end_week=?, sale_price=?, "
                     "pending_manager_id=NULL, pending_years=0 WHERE id=?", (year, week, price, o["id"]))
        conn.commit()
        name = conn.execute("SELECT name FROM teams WHERE id=?", (tid,)).fetchone()
        _log(f"🏟️ 구단 매각: {name[0] if name else tid}  +{_fmt(price)}"
             + (f" · 남은 예산 +{_fmt(left)}" if left else "") + (f" · 안 쓴 투자금 +{_fmt(fund)}" if fund else "")
             + (f" · 밀린 미지급금 -{_fmt(debt - owe)}" if debt > owe else "")
             + (f" · {what} {'+' if moved > 0 else '-'}{_fmt(abs(moved))}" + (" (예산에 포함)" if moved > 0 else "") if moved else ""), year, week)
        save_soon()
        return {"ok": True, "price": price, "budget_returned": left, "staff_debt": debt, "transfer": moved, "fund_returned": fund}
    finally:
        if own:
            conn.close()


def owner_invest(team_id, amount, conn=None, source="assets"):
    """[2026-12-23 신민용 확정] 구단주의 이적 투자 — 규칙·한도·저장은 club_invest.py. (예전에는 구단 예산에 넣어 적자를 메우는 데 쓰였다.)"""
    from club import club_invest
    return club_invest.invest(team_id, amount, source, conn)


def club_budget_spend(team_id, amount, note="", conn=None):
    """구단 예산에서 지출 — 사용자 감독의 선수 영입 등 "금액 한도" 검사 창구. 잔액이 모자라면 실패하고
    아무것도 바꾸지 않는다. (구단주는 이 함수로 선수를 사지 않는다 — 구단주는 감독 선임만.)"""
    conn, own = _with_conn(conn)
    try:
        amount = int(amount)
        if amount <= 0:
            return _fail("금액은 0보다 커야 함")
        bal = club_budget(team_id, conn)
        if bal < amount:
            return _fail("구단 예산 한도 초과", balance=bal)
        year, week = _clock(conn)
        _budget_add(conn, team_id, -amount, "spend", note, year, week)
        conn.commit()
        return {"ok": True, "balance": bal - amount}
    finally:
        if own:
            conn.close()


# ════════════════════════════════════════════════════════════════
# 감독 교체 — owner_manager.py(경질·위약금·후보·부임). 여기는 연도 전환 연결부만.
# ════════════════════════════════════════════════════════════════
def owner_team_of(team_id, conn=None):
    """소유 구단이면 그 id, 소유 구단의 B군이면 모구단 id(거래 기록은 모구단에 모은다). 아니면 team_id 그대로."""
    conn, own = _with_conn(conn)
    try:
        for t in owned_team_ids(conn, with_b=False):
            if t == int(team_id) or int(team_id) in b_team_ids(t, conn):
                return t
        return int(team_id)
    finally:
        if own:
            conn.close()


def apply_owner_appointments(c, year):
    """ai_lifecycle.run_ai_offseason이 감독 시장(_manager_turnover) 직후 부른다 — 예약된 감독을 앉힌다.
    반환: 감독이 바뀐 team_id 집합(예약이 없으면 빈 집합 — 아무것도 안 바꾼다)."""
    from club import owner_manager
    return owner_manager.apply_orders(c, year)