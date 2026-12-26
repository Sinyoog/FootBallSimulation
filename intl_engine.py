"""
intl_engine.py ─ 국제대회(월드컵/대륙컵) 엔진

시즌 중 17~24주 국제대회 윈도우에서 실제 경기 단위로 진행한다.
  17주차: 예선 결과 발표 + 조 추첨 + 국가대표 소집
  18~20주차: 조별리그 3경기
  월드컵:  16강(21) → 8강(22) → 4강(23) → 결승(24)
  대륙컵:  8강(21) → 4강(22) → 결승(23)

[예선 정책]
  - 월드컵 예선(wc_qual) : 내 대륙 전체 참가, 6R 홈앤어웨이, 통과국 qual_results 저장
  - 대륙컵 예선(cont_qual): 폐지 → 랜덤 선발로 바로 본선
본선 진출국은 피파 랭킹 줄세우기가 아니라
'등급 기본 점수 + 랜덤 노이즈' 예선 점수로 대륙별 쿼터만큼 선발
→ 강호도 가끔 예선 탈락, 약체도 가끔 깜짝 진출.
"""

import random
from youth import virtual_youth as _VY   # [2026-11-22 1단계] 가상 유스 공통 판정
from competition.league_regions import full_matches as _lg_full   # [2026-12-22 권역 리그] 미국 1부 34경기
import math

from database import get_conn

def _get_field_pos(p):
    """현재 팀 포메이션 기반 배치 포지션 계산 (순환 import 방지용 로컬 버전)."""
    if not p:
        return "CM"
    primary = p.get("position", "CM")
    team_id = p.get("current_team_id", 0)
    if not team_id:
        return primary
    try:
        from constants import POSITION_COMPAT, FORMATION_SLOTS
        conn = get_conn()
        row = conn.execute("SELECT formation FROM teams WHERE id=?", (team_id,)).fetchone()
        conn.close()
        formation = (row["formation"] if row else None) or "4-4-2"
        slots = FORMATION_SLOTS.get(formation, FORMATION_SLOTS["4-4-2"])
        compat = POSITION_COMPAT.get(primary, [primary])
        best, best_rank = primary, 999
        for slot in slots:
            if slot in compat:
                rank = compat.index(slot)
                if rank < best_rank:
                    best_rank = rank
                    best = slot
        return best
    except Exception:
        return primary

from constants import (
    WC_START_YEAR, WC_INTERVAL,
    CWC_START_YEAR, CWC_INTERVAL,
    CONTINENTAL_START_YEAR, CONTINENTAL_INTERVAL,
    INTL_CALLUP_WEEK, INTL_GROUP_WEEKS, INTL_KO_WEEKS,
    WC_TEAMS, WC_GROUPS, WC_QUOTA,
    WC_EXPAND_YEAR, WC_TEAMS_BIG, WC_GROUPS_BIG, WC_QUOTA_BIG, WC_BEST_THIRDS_BIG,
    CONT_TEAMS, CONT_GROUPS, CONT_BEST_THIRDS,
    CONFEDERATIONS, CONTINENT_TO_CONF, CONF_CUP_NAME,
    WC_QUAL_32, WC_QUAL_48, EURO_QUAL,
    # [2026-09 신설] 64팀 예선/본선 사전설계(WC_EXPAND_YEAR_64가 None인
    # 동안은 wc_tier()가 32/48만 반환하므로 비활성 상태 그대로 유지됨).
    wc_tier, WC_TEAMS_BY_TIER, WC_GROUPS_BY_TIER, WC_QUOTA_BY_TIER,
    WC_QUAL_BY_TIER, WC_BEST_THIRDS_BY_TIER, WC_SCHEDULE_KEY_BY_TIER,
    GRADE_TEAM_OVR, GRADE_QUAL_BASE, QUAL_NOISE,
    INTL_SELECTION_OVR, INTL_MAX_TIER, INTL_MIN_MATCHES,
    INTL_SELECTION_MARGIN, INTL_SQUAD_QUOTA,
    GK_POS, DF_POS, MF_POS, FW_POS,
    get_country_ovr_bonus, get_league_grade,
    get_stage_rule, stage_round_start_day, assign_match_days, week_to_day,
    day_to_week, TOURNAMENT_SCHEDULE_RULES,
    INTL_QUAL_START_DAY, INTL_QUAL_ROUND_GAP_DAYS, INTL_QUAL_WEEK,
)


_NAT_SQUAD_POSITIONS = ["GK", "CB", "CB", "LB", "RB", "CDM", "CM", "CAM", "LW", "RW", "ST"]

def _tournament_start_years():
    """[2026-08 버그수정, 신민용 리포트: "1986년으로 시작하면 월드컵/
    네이션스컵/클럽월드컵/지역컵이 하나도 안 열린다"] 위에서 import한
    WC_START_YEAR/CWC_START_YEAR/CONTINENTAL_START_YEAR는 intl_engine.py가
    맨 처음 로드되는 시점의 constants.GAME_START_YEAR(하드코딩된 기본값
    2000)로 딱 한 번 계산된 값이라, 새 선수 생성 화면에서 실제로 다른
    시작 연도(예: 1986)를 골라도 전혀 반영이 안 됐다 - 대회 개최년도
    판정이 계속 "2000년 기준"으로만 이뤄지는 버그였다. 이 함수는
    database.get_game_start_year()(실제로 선택된 시작 연도, 없으면
    기존 상수로 폴백)를 기준으로 매번 새로 계산해서 돌려준다."""
    from database import get_game_start_year
    from constants import (get_next_tournament_year,
                            WC_ANCHOR_YEAR, CWC_ANCHOR_YEAR,
                            CONTINENTAL_ANCHOR_YEAR, REGIONAL_CUP_ANCHOR_YEAR,
                            REGIONAL_CUP_INTERVAL)
    gsy = get_game_start_year()
    return {
        "wc": get_next_tournament_year(gsy, WC_ANCHOR_YEAR, WC_INTERVAL),
        "cwc": get_next_tournament_year(gsy, CWC_ANCHOR_YEAR, CWC_INTERVAL),
        "continental": get_next_tournament_year(gsy, CONTINENTAL_ANCHOR_YEAR, CONTINENTAL_INTERVAL),
        "regional": get_next_tournament_year(gsy, REGIONAL_CUP_ANCHOR_YEAR, REGIONAL_CUP_INTERVAL),
    }



# ── [2026-10 4단계 신설, 신민용 확정: "네이션스 2년 주기"] ─────────────────
# constants.NATIONS_* 주석 참고. 짝수 해 후반기 A매치 기간에 예선(kind='cont_qual',
# 4개 대륙) → 다음 홀수 해 같은 기간에 본선(kind='continent', 이름 CONF_CUP_NAME).
# 같은 kind를 쓰는 유로(EURO)와는 연도·이름으로 구분한다:
#   - 유로 예선(cont_qual)은 홀수 해(2001..) 겨울, 네이션스 예선은 짝수 해 → 연도로 구분
#   - 유로 본선은 이름이 EURO_NAME, 네이션스 본선은 그 외 이름 → 이름으로 구분
#   - 예선 통과국(qual_results): 유로 kind='continent'(같은 해), 네이션스 kind='nations'
#     (target_year = 예선 해 + 1)
def _nations_on():
    import constants as _C
    return bool(getattr(_C, "NATIONS_CYCLE_ENABLED", False))


def _is_nations_qual_t(t):
    """t(intl_tournaments 행)가 네이션스 예선인가."""
    from constants import is_nations_qual_year
    return bool(t) and t.get("kind") == "cont_qual" and is_nations_qual_year(t.get("year"))


def _is_nations_finals_t(t):
    """t가 네이션스 본선인가(유로 본선과 이름으로 구분)."""
    from constants import is_nations_finals_year, EURO_NAME
    return (bool(t) and t.get("kind") == "continent" and t.get("name") != EURO_NAME
            and is_nations_finals_year(t.get("year")))


def _is_euro_qual_year(year):
    """[2026-10] 그 해 유럽 cont_qual이 유로(EURO) 예선인가 — 지역컵(유로) 주기 해.
    world_browser._is_euro_cycle_year와 같은 판정(그쪽은 표시용, 이쪽은 생성 시 이름)."""
    from constants import REGIONAL_CUP_INTERVAL
    _rs = _tournament_start_years()["regional"]
    return year is not None and year >= _rs and (year - _rs) % REGIONAL_CUP_INTERVAL == 0


def _wc_qual_cfg(t, continent):
    """[2026-10 올림픽] 월드컵 예선 엔진을 쓰는 예선의 대륙 설정. 월드컵 예선은 그 해 체제
    (32/48/64), U-23 올림픽 예선(kind='oly_qual')은 연도와 무관하게 항상 32팀 체제."""
    if t.get("kind") == "oly_qual":
        return WC_QUAL_32.get(continent, {})
    return WC_QUAL_BY_TIER[wc_tier(t["year"])].get(continent, {})


def _is_oly(t):
    """[2026-10 올림픽] U-23 올림픽 대회(예선·본선)인가."""
    return bool(t) and t.get("kind") in ("oly_qual", "olympic")


def _comp_icon(t):
    """[2026-10 4단계] 로그·화면 아이콘 — 올림픽 🏅, 그 밖의 국가대표 대회는 예전대로 🌍."""
    if _is_oly(t):
        from constants import OLYMPIC_UI_ICON
        return OLYMPIC_UI_ICON
    return "🌍"


def _qual_round_day(year, qual_kind, idx):
    """예선 라운드 idx(0~5 조별, 6 PO)의 경기일. 네이션스 예선이면 후반기 A매치 기간
    (constants.NATIONS_QUAL_ROUND_DAYS / NATIONS_QUAL_PO_DAY), 그 외(월드컵·유로 예선)는
    예전 그대로 겨울 휴식기(INTL_QUAL_START_DAY부터 INTL_QUAL_ROUND_GAP_DAYS 간격)."""
    from constants import is_nations_qual_year, NATIONS_QUAL_ROUND_DAYS, NATIONS_QUAL_PO_DAY
    if qual_kind == "cont_qual" and is_nations_qual_year(year):
        return NATIONS_QUAL_ROUND_DAYS[idx] if idx < len(NATIONS_QUAL_ROUND_DAYS) else NATIONS_QUAL_PO_DAY
    return INTL_QUAL_START_DAY + idx * INTL_QUAL_ROUND_GAP_DAYS


# [2026-09 신설, 신민용 지적: "국제대회도 리그/챔스처럼 전부 선수 OVR
# 기반이어야 한다"] _get_real_squad_ovr는 이제 예선~지역컵까지 포함해
# 대회 생성 시점마다(대륙당 최대 수십~200개국) 매번 불린다 — game_engine.
# _team_ovr_cache(클럽 팀 평균 OVR 세션 캐시)와 동일한 원칙으로 국가별
# 결과를 메모이즈한다. ai_players.ovr/소속은 세션 내내(시즌 중) 안 바뀌고
# 시즌전환·리맵 시점에만 바뀌므로(_team_ovr_cache 상단 주석과 동일 근거),
# game_engine._invalidate_team_ovr_cache()가 그 타이밍에 이 캐시도 함께
# 비운다(_invalidate_real_squad_ovr_cache 참고).
_real_squad_ovr_cache: dict = {}


def _invalidate_real_squad_ovr_cache():
    """game_engine._invalidate_team_ovr_cache()가 시즌전환/리맵 시점에 호출."""
    _real_squad_ovr_cache.clear()
    _nat_mgr_bonus_cache.clear()   # [2026-10 6번 ③-1] 대표팀 감독 보정도 같은 타이밍


# [2026-10 신설 — 6번 ③-1 대표팀] 대표팀 감독 능력 경기 보정 — 클럽과 완전히 같은 식
# (constants.manager_match_bonus: +0.10/−0.03, −0.5~+2)을 "감독 능력 vs 그 나라
# 베스트11 평균(_get_real_squad_ovr — 대표팀 경기 전력과 같은 값)"으로 계산하고,
# 국가대표 곡선(_intl_effective_diff) **뒤에** 더한다. {나라 이름: 보정}.
# 시즌 전환(위 함수)과 대표팀 감독이 바뀐 직후(national_manager)에 비운다.
_nat_mgr_bonus_cache: dict = {}


def _nat_mgr_bonus(country):
    from constants import MANAGER_MATCH_BONUS_ENABLED, manager_match_bonus
    if not MANAGER_MATCH_BONUS_ENABLED or not country:
        return 0.0
    if "__built__" not in _nat_mgr_bonus_cache:
        from database import get_conn
        conn = get_conn()
        try:
            rows = conn.execute(
                """SELECT c.name, COALESCE(m.manager_ability, 0)
                   FROM national_team_managers n
                   JOIN countries c ON c.id = n.country_id
                   JOIN managers m ON m.id = n.manager_id
                   WHERE n.end_year IS NULL""").fetchall()
        except Exception as _e:
            print(f"[MGR-MATCH] 대표팀 감독 보정 계산 실패(보정 없이 진행): {_e}")
            rows = []
        finally:
            conn.close()
        from constants import MANAGER_MATCH_REL as _REL
        for cn, ab in rows:
            if _REL:
                # [2026-11 상대 비교형] 나라별 감독 능력만 — 가산은 _nat_mgr_pair가 두 나라로 계산.
                if ab:
                    _nat_mgr_bonus_cache[cn] = float(ab)
                continue
            b = manager_match_bonus(ab, _get_real_squad_ovr(cn)) if ab else 0.0
            if b:
                _nat_mgr_bonus_cache[cn] = b
        _nat_mgr_bonus_cache["__built__"] = True
    return _nat_mgr_bonus_cache.get(country, 0.0)


def _nat_mgr_pair(home, away):
    """[2026-11 상대 비교형] (홈 가산, 원정 가산) — 두 나라 대표팀 감독 능력 차이(constants.manager_rel_pair).
    MANAGER_MATCH_REL이 꺼져 있으면 예전 한쪽형 그대로."""
    from constants import MANAGER_MATCH_REL, manager_rel_pair
    if not MANAGER_MATCH_REL:
        return _nat_mgr_bonus(home), _nat_mgr_bonus(away)
    _nat_mgr_bonus(home)      # 캐시 채우기(스위치·국가 검사 포함)
    return manager_rel_pair(_nat_mgr_bonus_cache.get(home, 0.0), _nat_mgr_bonus_cache.get(away, 0.0))


def _get_real_squad_ovr(country):
    """[2026-07 신설, 신민용 확정: "국적 배정했으니 스쿼드도 실제 선수로
    뽑아야"] database.get_country_avg_squad_ovr()의 3단계 폴백(국적태그→
    자국리그→해외 하위리그)으로 실제 선수 풀을 최대한 넓게 확보한다.
    그래도 8명(포지션) 미만이면 None을 반환해 호출부가 기존 공식값을 쓰게 한다.

    [2026-07 버그수정, 신민용 리포트: "국대 실제값이 밴드 상한을 훨씬
    넘어선다"] 원래는 get_country_squad_players(포지션당 1등 픽)를 썼는데,
    단일 이상치(707명 중 우연히 EPL 소속인 1명 때문에 평균이 88.6까지
    치솟은 실측 사례)에 취약했다 — get_country_avg_squad_ovr(포지션당
    상위 3명 평균)로 교체해서 안정성을 높였다.

    [2026-09 캐시 추가] 위 주석 참고 — country당 세션 1회만 실제 쿼리하고
    이후엔 캐시를 반환한다(min_count=8 고정 호출만 캐시 대상 — 이 함수의
    유일한 호출 형태).

    [2026-09 재설계, 신민용 확정: "월드컵 등 국제대회도 리그처럼 선수 OVR
    평균으로 둬야 한다"] 1순위를 database.get_country_best_xi_ovr(클럽
    _team_avg_ovr과 완전히 같은 "OVR 상위 11명 단순 평균" 규칙)로 바꾼다 —
    그 함수 정의부 주석에 바꾼 이유와 실측 비교표가 있다. 기존
    get_country_avg_squad_ovr(포지션당 상위 3명 평균)은 국적자가 11명도
    안 되는 극단적인 경우(구세이브 등)에만 쓰이는 2순위 폴백으로 내린다 —
    그 함수의 3단계 폴백(자국리그/해외 하위리그)이 필요한 상황이 정확히
    그 경우이기 때문이다."""
    if not country:
        return None
    if country in _real_squad_ovr_cache:
        return _real_squad_ovr_cache[country]
    from database import get_country_best_xi_ovr, get_country_avg_squad_ovr
    val = get_country_best_xi_ovr(country, min_count=8)
    if val is None:
        val = get_country_avg_squad_ovr(country, min_count=8)
    _real_squad_ovr_cache[country] = val
    return val


_grade_rank_cache = {}   # {grade: [(country_name, fifa_rank), ...] 오름차순} — 등급별 1회만 조회


def get_nat_ovr_band(name, grade):
    """[2026-07 신설, 신민용+GPT 검토] 나라 이름 -> (하한, 중간값, 상한) 밴드.
    NAT_OVR_BAND에 직접 지정된 나라(S/A/B 61개국 + C등급 예외 4개국)는
    그 값을 그대로 쓰고, 없으면 등급별 범위(NAT_OVR_GRADE_BAND_RANGE)
    안에서 fifa_rank 오름차순 순위 비율로 선형보간한다."""
    from constants import NAT_OVR_BAND, NAT_OVR_GRADE_BAND_RANGE
    if name in NAT_OVR_BAND:
        return NAT_OVR_BAND[name]

    lo_r, mid_r, hi_r = NAT_OVR_GRADE_BAND_RANGE.get(grade, ((30, 30), (40, 40), (50, 50)))
    if grade not in _grade_rank_cache:
        conn = get_conn()
        rows = conn.execute(
            "SELECT name, fifa_rank FROM countries WHERE grade=? ORDER BY fifa_rank",
            (grade,)).fetchall()
        conn.close()
        _grade_rank_cache[grade] = [(r["name"], r["fifa_rank"]) for r in rows]
    ranked = _grade_rank_cache[grade]
    total = len(ranked)
    idx = next((i for i, (n, _) in enumerate(ranked) if n == name), total // 2)
    t = idx / max(1, total - 1)   # 0(등급 내 1위) ~ 1(등급 내 꼴찌)

    def _interp(rng):
        lo, hi = rng
        return round(hi - t * (hi - lo), 1)
    return (_interp(lo_r), _interp(mid_r), _interp(hi_r))


def _get_generation_coef(name, year):
    """[2026-07 신설, 신민용+GPT 검토: "밴드만 있으면 매년 독립적으로
    난수를 뽑아서 올해 하한 찍었다가 내년 바로 상한 찍는 롤러코스터가
    나온다"] 나라별 '세대 계수'(0.97~1.03)를 nat_generation 테이블에
    저장해두고, 8~12년 주기로만 새 목표치를 뽑은 뒤 그 목표를 향해
    매년 조금씩(NAT_GENERATION_STEP) 다가간다 — 같은 해에 여러 번
    불려도 같은 값을 반환하고(연도 단위 일관성), 연도가 바뀌면 딱
    그만큼만 진행시킨다.

    [2026-08 성능수정, 신민용 리포트: "27→28주(예선 생성 트리거)에 텀이
    있다"] 이 함수는 _nat_team_ovr을 통해 월드컵/대륙컵/지역컵 예선
    시드 계산(전세계 200여 개국을 한 번에 순회하는 4곳 — intl_engine.py의
    _nat_team_ovr 호출부 전부 fast=True로 이 루프용)에서 나라마다 한 번씩
    불린다 — 즉 예선이 열리는 해엔 이 함수 하나가 한 트리거당 최대
    200번 호출된다. 그런데 호출마다 conn.commit()을 개별적으로 실행하고
    있었다 — SQLite의 commit은 (인메모리 DB라 fsync는 없어도) 저널/WAL
    갱신 오버헤드가 매번 붙는 연산이라, 이 게임의 다른 대량 처리
    지점(OVR 아카이브 등)은 전부 "다 계산한 뒤 executemany + commit 딱
    1번"으로 되어 있는데 이 함수만 그 패턴을 안 따르고 있었다.

    이 커넥션(get_conn())은 앱 생명주기 내내 살아있는 단일 인메모리
    커넥션이라, 여기서 commit()을 안 해도 같은 커넥션 안에서는 방금 쓴
    값이 그대로 다음 조회에 보인다(SQLite는 자기 자신의 미커밋 쓰기는
    항상 볼 수 있음) — 그래서 이 함수를 부르는 루프 안에서 나라를
    바꿔가며 반복 호출해도 아무 문제가 없다. 실제로 디스크/스냅샷에
    반영되려면 다른 커넥션(flush_to_disk의 스냅샷 커넥션 등)이 봐야
    하는데, 이 함수는 항상 게임 진행 중(_advance_week의 일일 루프 안)
    에서만 불리고, 그 루프는 매일 current_day를 갱신하며 반드시 한 번
    더 commit()을 한다(game_engine._advance_week) — 그 커밋이 이 함수가
    미뤄둔 쓰기까지 같은 트랜잭션으로 함께 반영해준다. 그 사이(같은 날
    안)에 정확히 크래시가 나면 이번 세대 계수 갱신 1건만 유실되는데,
    이건 국가대표 OVR 생성용 절차적 노이즈일 뿐이라 잃어도 다음 호출에
    다시 자연스럽게 계산된다 — 실제 게임 데이터 손실이 아니다."""
    if not name or not year:
        return 1.0
    from constants import NAT_GENERATION_STEP, NAT_GENERATION_RANGE, NAT_GENERATION_CYCLE_YEARS
    conn = get_conn()
    c = conn.cursor()
    row = c.execute("SELECT * FROM nat_generation WHERE country=?", (name,)).fetchone()
    if row is None:
        # 최초 생성 — 나라마다 랜덤 위상으로 시작해서 모든 나라가 동시에
        # 세대교체하지 않게 한다.
        cycle_len = random.randint(*NAT_GENERATION_CYCLE_YEARS)
        target = round(random.uniform(*NAT_GENERATION_RANGE), 4)
        coef = round(random.uniform(*NAT_GENERATION_RANGE), 4)
        c.execute("""INSERT INTO nat_generation(country, coef, target, cycle_start_year, cycle_len, last_year)
                     VALUES(?,?,?,?,?,?)""", (name, coef, target, year, cycle_len, year))
        return coef

    coef, target = row["coef"], row["target"]
    cycle_start, cycle_len = row["cycle_start_year"], row["cycle_len"]
    last_year = row["last_year"]
    if year <= last_year:
        return coef   # 같은 해(또는 과거) 재조회 — 이미 저장된 값 그대로

    y = last_year
    while y < year:
        y += 1
        if (y - cycle_start) >= cycle_len:
            target = round(random.uniform(*NAT_GENERATION_RANGE), 4)
            cycle_start = y
            cycle_len = random.randint(*NAT_GENERATION_CYCLE_YEARS)
        coef = round(coef + (target - coef) * NAT_GENERATION_STEP, 4)
    c.execute("""UPDATE nat_generation SET coef=?, target=?, cycle_start_year=?, cycle_len=?, last_year=?
                 WHERE country=?""", (coef, target, cycle_start, cycle_len, y, name))
    return coef


def _nat_team_ovr(grade, name="", continent="", year=None):
    """[2026-07 전면 재설계, 신민용+GPT 검토: "OVR가 100에 몰린다/등급이
    역전된다"] 예전 방식(등급 base + 대륙보정 + 국가별 조정치 + 노이즈를
    따로따로 더하고 빼는 방식)은 최종 합산값이 어디 떨어지는지 검증할
    수 없어서, 노이즈를 더하기도 전에 이미 상한(100)을 넘는 나라가
    생기고(포르투갈 47.8%가 그냥 100) 등급 역전(모로코 S인데 A 밑)도
    나왔다. 이제 나라마다 (하한, 중간값, 상한) 밴드를 직접 지정하고
    (get_nat_ovr_band), random.triangular(하, 상, 중)으로 뽑는다 — 값
    자체가 이미 1~100 안에서 확정되므로 클램프에 쏠리는 문제가 구조적
    으로 없다. 이 공식값은 실제 스쿼드 데이터가 없는 나라(아래 참고)에
    대한 폴백 전용이다.

    [세대 계수] 밴드 안에서 매년 완전 독립적으로 뽑으면 "올해 하한,
    내년 바로 상한" 롤러코스터가 나오므로, 8~12년 주기로 서서히 움직이는
    나라별 계수(_get_generation_coef)를 곱한다 — "국가 등급은 안 바뀌고
    세대만 바뀐다"는 설계 원칙을 결과값에도 반영한다. year를 안 넘기면
    (연도 무관 호출) 계수 없이 밴드 삼각분포만 쓴다.

    [실제 스쿼드 반영] ai_players.nationality로 실제 스쿼드를 구성할 수
    있으면(포지션별 8명 이상) 그 실제 평균(_get_real_squad_ovr)을 그대로
    쓴다(2026-09 수정 — 예전엔 이 실제 평균을 70%만 반영하고 나머지 30%는
    아래 밴드 기반 공식값을 섞었는데, 그러면 실제 선수 개개인 OVR이 아무리
    높아도 그 30%만큼 낮게 나올 수 있었다 — get_nat_ovr_band 정의부 아래
    수정 사유 주석 참고). 스쿼드가 min_count(8명/포지션) 미만이라 실제
    평균 자체를 못 구하는 나라만 아래 공식값을 그대로 쓴다.

    [2026-09 fast 파라미터 폐지, 신민용 리포트: "월드컵 같은 국가대항전은
    선수 OVR 올려도 의미가 없다" → 원인규명: 예선(_create_qual_tournament)/
    지역컵(_qualify_region)/유럽 외 대륙컵(_qualify_continental 폴백)이
    전부 fast=True로 이 실제 스쿼드 조회 자체를 건너뛰고 있었다 — 그
    결과 어느 나라가 본선에 가는지, 그리고(유럽 외 대륙컵·지역컵은) 본선
    경기 결과 자체까지 실제 선수 OVR과 완전히 무관했다(리그/챔스는 이미
    실제 스쿼드 기반이라 이 문제가 없었음). fast 자체를 없애고 항상 실제
    평균을 먼저 시도하도록 통일한다 — 성능 부담(원래 fast=True를 도입한
    이유)은 _get_real_squad_ovr에 추가한 세션 캐시(_real_squad_ovr_cache,
    game_engine._team_ovr_cache와 동일 원칙)로 해소한다."""
    real_val = _get_real_squad_ovr(name) if name else None
    if real_val is not None:
        return round(min(100.0, max(1.0, real_val)), 2)
    lo, mid, hi = get_nat_ovr_band(name, grade)
    gen_coef = _get_generation_coef(name, year) if (name and year) else 1.0
    return min(100.0, max(1.0, random.triangular(lo, hi, mid) * gen_coef))

STAGE_KO = {"group": "조별리그", "R32": "32강", "R16": "16강", "QF": "8강", "SF": "4강", "F": "결승", "TP": "3/4위전",
            "qual_group": "조별리그", "qual_group2": "조별리그2", "qual_po": "플레이오프"}
# [2026-09 버그수정, 신민용 리포트: "세계 축구 기록실에서 조별리그가 1차/2차로
# 나뉘는 대회(아시아/북미/아프리카 월드컵 예선 32·48·64강 체제)를 보면 1차가
# 통째로 안 뜨고 2차만 뜬다"] "qual_group2"에 대응하는 한글 라벨이 없어서
# STAGE_KO.get(stage, stage)가 원본 영문 키를 그대로 흘려보내고 있었다
# (2번째 스크린샷의 "qual_group2" 노출이 바로 이 증상) — 이제 "조별리그2"로
# 정상 표시된다. 1차("qual_group")는 원래도 "조별리그"로 잘 나오지만, 2차가
# 함께 있는 대회에서는 world_browser.get_country_intl_match_log에서 "조별리그1"로
# 별도 표시해 1차/2차를 구분한다(단일 단계 예선까지 "1"을 붙이면 오히려
# 어색하므로 STAGE_KO 자체는 그대로 "조별리그" 유지).

# ── entry 캐시 ─────────────────────────────────────
# intl_entries(ovr/flag/grade)는 대회 진행 중 불변 → (tid, country)별 1회 조회.
_entry_cache = {}

def _clear_entry_cache():
    _entry_cache.clear()
    # [2026-09] 새 대회가 생성될 때마다 같이 비운다 — tournament_id는
    # DB 전역에서 항상 새로 발급되므로 실질적 충돌은 없지만, 새 게임을
    # 새로 불러온 뒤(같은 프로세스에서 DB_PATH만 바뀌는 드문 경로 등)
    # 이전 세이브의 잔여 캐시가 남지 않도록 같은 시점에 정리한다.
    try:
        _intl_formation_cache.clear()
    except NameError:
        pass  # 모듈 로드 순서상 아직 정의 전이면 조용히 무시

# 그룹 라벨
_GROUP_LABELS = ["A", "B", "C", "D", "E", "F", "G", "H",
                 "I", "J", "K", "L", "M", "N", "O", "P"]

# 조별리그 라운드 매칭 (4팀, 인덱스)
_GROUP_ROUNDS = [
    [(0, 1), (2, 3)],
    [(0, 2), (1, 3)],
    [(0, 3), (1, 2)],
]


def _round_robin_pairs(n):
    """[2026-08 신설] N개 팀의 라운드로빈 대진(인덱스 쌍)을 3라운드
    구조로 반환 — region 모드는 조 인원이 3명일 수도 있어서(4팀 고정인
    _GROUP_ROUNDS로는 인덱스 3에서 죽는다) 필요해졌다. 4팀은 기존
    _GROUP_ROUNDS와 완전히 동일(호환). 3팀은 매 라운드 한 경기씩(한
    팀은 그 라운드 부전승)."""
    if n == 4:
        return _GROUP_ROUNDS
    if n == 3:
        return [[(0, 1)], [(0, 2)], [(1, 2)]]
    if n <= 1:
        return []
    # 일반화(추후 다른 조 인원수 대비) — 서클 메소드
    teams = list(range(n))
    if n % 2:
        teams.append(None)  # 부전승 자리
    rounds = []
    m = len(teams)
    for _ in range(m - 1):
        pairs = [(teams[i], teams[m - 1 - i]) for i in range(m // 2)
                 if teams[i] is not None and teams[m - 1 - i] is not None]
        rounds.append(pairs)
        teams = [teams[0]] + [teams[-1]] + teams[1:-1]
    return rounds

# 예선 조별리그: 4팀 홈앤어웨이 = 6라운드(앞 3R + 홈/원정 뒤집은 3R)
_QUAL_ROUNDS = [
    [(0, 1), (2, 3)],
    [(0, 2), (1, 3)],
    [(0, 3), (1, 2)],
    [(1, 0), (3, 2)],   # 홈/원정 반전
    [(2, 0), (3, 1)],
    [(3, 0), (2, 1)],
]


# ─────────────────────────────────────────────
# 조회 헬퍼
# ─────────────────────────────────────────────

def get_tournament(year):
    """해당 연도의 국제대회 row (없으면 None)."""
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM intl_tournaments WHERE year=? ORDER BY id DESC LIMIT 1",
        (year,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_tournaments(year):
    """[복수대륙컵] 해당 연도의 모든 국제대회 row 리스트 (없으면 빈 리스트).
    미고정 복수국적이면 한 해에 대륙컵이 2~3개 존재할 수 있다."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM intl_tournaments WHERE year=? ORDER BY id ASC",
        (year,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def _my_continent_key(p):
    """플레이어 국적이 속한 연맹(4키: 유럽/아메리카/아시아/아프리카).
    committed(확정 국적)가 있으면 그걸, 없으면 1국적 기준."""
    nat = (p.get("intl_committed") or "") or (p.get("nationality") or "")
    if not nat:
        return None
    conn = get_conn()
    row = conn.execute("SELECT continent FROM countries WHERE name=?", (nat,)).fetchone()
    conn.close()
    if not row:
        return None
    return _conf_key(row["continent"])


def get_my_tournament(year=None, qual=None, kinds=None):
    """[복수대륙컵] '내가 실제로 출전 중/표시 대상'인 대회 1개를 선별 반환.

    qual=None  : 본선/예선 구분 없이 (기존 호환)
    qual=False : 본선 대회만 (world/continent)
    qual=True  : 예선 대회만 (wc_qual)

    kinds: [2026-09 신설, 신민용 리포트: "랭킹 평가전은 경기 일정에 안
        뜬다"] 대회 kind를 직접 지정하면 qual 분기 대신 이 목록으로만
        거른다. 아래 두 화이트리스트(qual=True/False)는 kind가 하나씩
        늘 때마다 빠뜨려서 탭이 통째로 사라지는 사고가 이미 세 번
        반복됐다(cont_qual 누락 → 유로 예선 안 뜸, region 누락 → 국제대회
        탭 자체가 안 뜸, 그리고 이번 power_eval 누락 → 랭킹 평가전 안 뜸).
        호출부가 "이 대회 종류를 보여달라"고 직접 말할 수 있게 해서, 새
        대회를 추가할 때 이 함수를 고치지 않아도 되게 한다.

    우선순위:
      1) my_selected==1 (출전 확정) 대회
      2) my_selected==3 (선택 대기) 대회
      3) 그 외 — 표시용 대표 대회
    """
    # [2026-10 병역 시스템, 신민용 리포트: "군대에 있는데 동아시안컵 발탁이 뜬다"] 복무 중이면
    # 발탁 창/출전 대회를 절대 내주지 않는다. 대회가 만들어질 때 막는 장치(_mil_block_sel)만으론
    # 입대 전·패치 전에 이미 만들어진 발탁(1/3)이 남아 있었다 — 여기서 미선발(2)로 닫는다.
    if _mil_close_callups():
        return None
    from game_engine import get_state, get_player
    if year is None:
        st = get_state()
        if not st:
            return None
        year = st["current_year"]
    ts = get_tournaments(year)
    if not ts:
        return None
    # 본선/예선 필터
    # [2026-08 버그수정, 신민용 리포트: "2001년부터 하는 유로 예선은 경기
    # 일정에 안 뜬다"] 유로 예선(kind='cont_qual')이 나중에 추가됐는데,
    # 이 필터가 여전히 'wc_qual'(월드컵 예선)만 걸러서 유로 예선 대회를
    # 놓치고 있었다 — schedule_window._make_intl_tab(qual=True)가 이
    # 함수를 거쳐 "국제대회(예선)" 탭을 만드는데, 유로 예선이 있는
    # 해(2001, 2005, 2009...)엔 이 필터가 빈 리스트를 반환해서 None이
    # 되고 탭 자체가 생성되지 않았다.
    if kinds is not None:
        ts = [t for t in ts if t.get("kind") in kinds]
    elif qual is True:
        ts = [t for t in ts if t.get("kind") in ("wc_qual", "cont_qual")]
    elif qual is False:
        # [2026-08 버그수정, 신민용 리포트: "경기 일정 창에 국제대회 탭
        # 자체가 안 뜬다"] 지역컵(kind='region')이 이 화이트리스트에
        # 없어서, schedule_window._make_intl_tab(qual=False)가 이
        # 함수를 거쳐 갈 때마다 매 지역컵 시즌(2001,05,09..)에 활성
        # 대회가 있어도 get_my_tournament가 None을 반환 — "🌍 국제대회"
        # 탭 자체가 생성되지 않았다.
        ts = [t for t in ts if t.get("kind") in ("world", "continent", "region")]
    if not ts:
        return None
    # [2026-07 버그 수정, 신민용 리포트: "월드컵 일정이 안 떠"] 예선과 본선이
    # 이제 같은 해에 공존한다(예선은 이미 끝나 status='done', 본선은 진행
    # 중) — my_selected==1인 대회가 이 둘 다일 수 있는데, 예선이 id가 더
    # 작아(먼저 생성됨) 항상 먼저 반환되면서 get_my_match의
    # status=='done' 체크에 걸려 본선 일정이 통째로 안 보였다. 끝나지
    # 않은(진행 중인) 대회를 먼저 찾고, 그게 없을 때만(둘 다 done이거나
    # 예선만 있는 경우) done인 대회라도 표시용으로 반환한다.
    for t in ts:
        if t.get("my_selected") == 1 and t.get("status") != "done":
            return t
    for t in ts:
        if t.get("my_selected") == 1:
            return t
    for t in ts:
        if t.get("my_selected") == 3:
            return t
    # [버그수정] my_selected=0(미선발)/2(탈락·미참가)인 대회는 표시용으로만 반환.
    # 기존: kind='world'/'wc_qual'이면 my_selected 무관하게 반환
    # → 예선 미선발(my_selected=0)인데도 월드컵 탭이 보이고 선택창이 다시 뜨는 버그.
    # 수정: my_selected=2(탈락/미참가) 대회만 표시용으로 반환.
    #       my_selected=0(미선발)은 반환하지 않음 — 출전 자격 자체가 없음.
    # [2026-10 버그수정, 신민용 리포트 14번: "아프리카 국적·아프리카 국대인데 국제대회에 안 나가면
    # 일정에 유럽 예선 같은 게 뜬다"] 아래 표시용 폴백(my_selected=2)이 대륙을 안 보고 id가 가장
    # 작은 대회(=유럽, 생성 순서가 유럽→아메리카→아시아→아프리카)를 먼저 집었다 — 특히 바로 아래
    # world/wc_qual/cont_qual 줄이 "내 대륙 우선" 블록보다 앞에 있어서 그 블록이 소용없었다.
    # 이제 대륙 대회(예선·대륙컵·지역컵)는 내가 나갈 수 있는 나라(확정 국적, 없으면 보유 국적
    # 전부)의 연맹/대륙 대회만 표시용으로 고른다. 월드컵 본선처럼 대륙이 없는 대회는 그대로.
    _p_disp = get_player() or {}
    _ok = _display_continent_filter(_p_disp)
    ts_disp = [t for t in ts if _ok(t)]
    # 복수국적(확정 전)이면 1국적(확정 국적) 대륙 대회를 먼저 — 정렬은 안정 정렬이라 나머지 순서는 그대로.
    _mc_disp = _my_continent_key(_p_disp)
    if _mc_disp:
        def _is_my_cont(t):
            tc = (t.get("continent") or "").strip()
            return bool(tc) and (_conf_key(tc) == _mc_disp or _cont_key(tc) == _cont_key(_mc_disp))
        ts_disp.sort(key=lambda t: 0 if _is_my_cont(t) else 1)
    for t in ts_disp:
        if t.get("my_selected") == 2 and t.get("kind") in ("world", "wc_qual", "cont_qual"):
            return t
    # [2026-07 버그수정, 신민용 리포트: "국대로 못 뽑히면 일정에 유럽권이
    # 무조건 뜬다"] 대륙컵들이 유럽→아메리카→아시아→아프리카 순서로
    # 생성되다 보니 유럽 대회가 항상 가장 작은 id를 가져서, 아래 표시용
    # 폴백이 그냥 리스트의 첫 번째(=유럽)를 집어왔다. 내 국적이 속한
    # 대륙 대회가 있으면 그걸 우선 보여준다.
    _my_cont = _my_continent_key(get_player() or {})
    if _my_cont:
        for t in ts_disp:
            if t.get("my_selected") == 2 and _conf_key(t.get("continent") or "") == _my_cont:
                return t
    for t in ts_disp:
        if t.get("my_selected") == 2:
            return t
    return None


def get_my_tournaments(year=None, qual=None, kinds=None):
    """[2026-10 신설, 신민용 리포트: "경기 일정에서 국제대회는 그 해에 있는 국제대회가 다 떠야
    하는데, 네이션스가 있을 땐 다른 지역 예선 봤던 게 안 뜨고 네이션스만 떴다가, 예선 봤던 대회
    본선이 오면 네이션스 기록이 사라진다"] get_my_tournament의 목록판. 예전 경기 일정은 예선 칸·
    본선 칸마다 대회를 "하나만" 골라서(진행 중인 대회 우선), 한 해에 예선이 둘(월드컵 지역 예선 +
    네이션스 예선)이거나 본선이 둘(네이션스 본선 + 연말 대륙컵)이면 나중 대회가 앞 대회를
    밀어냈다. 이 함수는 get_my_tournament가 그 해 어느 시점에든 고를 수 있는 대회를 전부
    돌려준다 — 출전 확정(1)·발탁 대기(3) 대회 전부 + 표시용(2, 미선발·탈락) 대회 중 내 국적
    연맹/대륙 대회(_display_continent_filter와 같은 기준). 미선발(0)은 예전처럼 뺀다.
    필터(qual/kinds) 뜻은 get_my_tournament와 같고, 순서는 생성 순(id)."""
    if _mil_close_callups():
        return []
    from game_engine import get_state, get_player
    if year is None:
        st = get_state()
        if not st:
            return []
        year = st["current_year"]
    ts = get_tournaments(year)
    if kinds is not None:
        ts = [t for t in ts if t.get("kind") in kinds]
    elif qual is True:
        ts = [t for t in ts if t.get("kind") in ("wc_qual", "cont_qual")]
    elif qual is False:
        ts = [t for t in ts if t.get("kind") in ("world", "continent", "region")]
    if not ts:
        return []
    # [2026-10 버그수정, 신민용 리포트: "내가 참여하지 않는 국제대회는 일정표에 안 떠야 하는데
    # 뜬다"] 예전엔 표시용으로 미참가(2) 대회 중 내 대륙 대회를 같이 돌려줬다 — 그래서 소속팀도
    # 없는 16세(엘살바도르)에게 "남북미 대륙컵 예선(예선 미참가)"·"U-23 올림픽 북미 예선"이
    # 일정표에 떴다. 이제 내가 실제로 참여한 대회만 돌려준다(i_took_part).
    return [t for t in ts if i_took_part(t)]


def i_took_part(t):
    """[2026-10 신설] 일정표에 보여줄 "내가 참여한 대회"인가.
    출전 확정(1)·발탁 대기(3)는 참여. 닫힌 대회(2)는 실제로 뛰었거나(내 출전 경기 1경기 이상)
    대회 도중 부상으로 소집 해제된 경우만 참여 — 미선발·국적 미선택·예선 미참가·대회 전 부상
    제외·입대로 닫힌 발탁은 참여가 아니다. 미선발(0)도 참여가 아니다."""
    sel = t.get("my_selected")
    if sel in (1, 3):
        return True
    if sel != 2:
        return False
    if (t.get("my_result") or "") == INTL_INJURY_RELEASE_RESULT:
        return True
    conn = get_conn()
    try:
        return bool(conn.execute(
            "SELECT 1 FROM intl_matches WHERE tournament_id=? AND my_played=1 LIMIT 1",
            (t["id"],)).fetchone())
    finally:
        conn.close()


def get_my_schedule_tournament(year=None, qual=None, kinds=None):
    """[2026-10 신설] 일정표용 get_my_tournament — 같은 우선순위(진행 중인 출전 확정 → 출전 확정 →
    발탁 대기 → 참여했던 닫힌 대회)로 고르되, 내가 참여한 대회(i_took_part) 중에서만 고른다.
    get_my_tournament의 "표시용" 폴백(미참가 대회)은 일정표에선 쓰지 않는다."""
    ts = get_my_tournaments(year, qual=qual, kinds=kinds)
    for cond in (lambda t: t.get("my_selected") == 1 and t.get("status") != "done",
                 lambda t: t.get("my_selected") == 1,
                 lambda t: t.get("my_selected") == 3,
                 lambda t: True):
        for t in ts:
            if cond(t):
                return t
    return None


def _display_continent_filter(p):
    """[2026-10] get_my_tournament 표시용 폴백 전용 — 대회 t를 보여줘도 되는지 판정하는 함수를
    돌려준다. 대륙이 없는 대회(월드컵 본선·랭킹 평가전 등, continent='')는 항상 통과. 대륙이 있는
    대회는 내 국적 나라들의 연맹 키(월드컵 예선 단위: 유럽/남미/북미/아시아/아프리카) 또는 대륙
    키(대륙컵 단위: 유럽/아메리카/아시아/아프리카)와 맞을 때만 통과. 국적을 하나도 못 읽으면
    예전처럼 전부 통과(표시만 바뀌는 판정이라 안전한 쪽)."""
    committed = (p.get("intl_committed") or "").strip()
    nats = [committed] if committed else [
        n for n in (p.get("nationality"), p.get("nationality2"), p.get("nationality3"), p.get("nationality4"))
        if n]
    allowed = set()
    if nats:
        conn = get_conn()
        try:
            for n in nats:
                row = conn.execute("SELECT continent FROM countries WHERE name=?", (n,)).fetchone()
                if row and row["continent"]:
                    allowed.add(_conf_key(row["continent"]))
                    allowed.add(_cont_key(row["continent"]))
        finally:
            conn.close()
    if not allowed:
        return lambda t: True

    def _ok(t):
        tc = (t.get("continent") or "").strip()
        if not tc:
            if t.get("kind") == "region":
                # 지역컵은 continent가 비어 저장된다(NULL) — 내 국적 나라가 참가국일 때만.
                conn2 = get_conn()
                try:
                    return bool(conn2.execute(
                        f"SELECT 1 FROM intl_entries WHERE tournament_id=? AND country IN "
                        f"({','.join('?' * len(nats))}) LIMIT 1", (t["id"], *nats)).fetchone())
                finally:
                    conn2.close()
            return True
        return tc in allowed or _conf_key(tc) in allowed
    return _ok


def _mil_close_callups():
    """복무 중이면 아직 안 끝난 내 발탁(출전 확정 1·발탁 대기 3)을 전부 미선발(2)로 닫고 True."""
    try:
        from game_engine import get_player
        _p = get_player()
        if not _p or ((_p.get("military_status") or "") != "serving" and not int(_p.get("pro_retired") or 0)):
            return False   # [2026-12-20] 프로 은퇴한 선수도 복무 중과 같이 발탁을 닫는다
        _c = get_conn()
        try:
            _c.execute("UPDATE intl_tournaments SET my_selected=2 WHERE my_selected IN (1,3) AND status != 'done'")
            _c.commit()
        finally:
            _c.close()
        return True
    except Exception:
        return False


def _mil_block_sel(my_sel):
    """[2026-10 병역 7단계, 신민용 확정] 복무 중이면 대회 발탁(1=출전 확정, 3=발탁 동의 대기)을
    아예 만들지 않는다 — 예선 통과로 본선이 자동 확정되는 경로, 친선전처럼 재판정 없이
    뽑히는 경로까지 전부 여기서 막는다. 대표팀(국적) 선택 자체는 이 값과 무관하게 그대로."""
    if my_sel in (1, 3):
        try:
            from game_engine import get_player
            _p = get_player()
            if _p and ((_p.get("military_status") or "") == "serving" or int(_p.get("pro_retired") or 0)):
                return 2   # 2 = 미선발(나이 탈락 등과 같은 값) — 대회 자체는 내 나라 대회로 그대로 보인다
        except Exception:
            pass
    return my_sel


def get_pending_choice():
    """[복수국적·복수대륙컵] 대표팀 선택/동의가 필요한 대회들을 하나로 묶어 반환.

    그 해 my_selected==3(선택 대기)인 모든 대회의 후보 국적을 평탄화해
    최대 3개의 선택지로 제시한다. 각 선택지는 (국적, 대회명, tournament_id)를
    가지므로, 예를 들어 '크로아티아 → 유럽 챔피언십', '대한민국 → 아시안컵'이
    같은 발탁창에 함께 뜬다. 전부 거절도 가능하다.

    [선택 우선 원칙] 후보는 cand_nats(선발 통과국)에서 가져온다. 선택해서
    출전(choose_national_team)하면 그제서야 예선 통과/탈락이 드러나고,
    본선에 출전하면 그 나라로 영구 고정(cap-tie)된다."""
    # [2026-10 병역 시스템, 신민용 리포트: "군대에 있는데 동아시안컵 발탁이 뜬다"] 복무 중이면
    # 발탁 창/출전 대회를 절대 내주지 않는다. 대회가 만들어질 때 막는 장치(_mil_block_sel)만으론
    # 입대 전·패치 전에 이미 만들어진 발탁(1/3)이 남아 있었다 — 여기서 미선발(2)로 닫는다.
    if _mil_close_callups():
        return None
    from game_engine import get_state, get_player
    st = get_state(); p = get_player()
    if not st or not p:
        return None
    ts = [t for t in get_tournaments(st["current_year"])
          if t.get("my_selected") == 3]
    if not ts:
        return None

    conn = get_conn()
    opts = []
    seen = set()   # (nat, tournament_id) 중복 방지
    flag_cache = {}
    for t in ts:
        cand_raw = (t.get("cand_nats", "") or "")
        cand = [n for n in cand_raw.split(",") if n]
        for n in cand:
            key = (n, t["id"])
            if not n or key in seen:
                continue
            seen.add(key)
            if n not in flag_cache:
                fr = conn.execute("SELECT flag FROM countries WHERE name=?", (n,)).fetchone()
                flag_cache[n] = fr["flag"] if fr else ""
            opts.append({"nat": n, "flag": flag_cache[n],
                         "tournament_id": t["id"], "competition": t["name"],
                         # [2026-10] 발탁창이 올림픽 안내(국적 고정 없음)를 띄우려고 대회 종류를 싣는다.
                         "kind": t.get("kind", "")})
    conn.close()
    if len(opts) < 1:
        return None
    opts = opts[:3]   # 최대 3개 선택지
    # 대표 tournament_id(구버전 UI 호환): 첫 선택지의 대회.
    # 대회명은 여러 개일 수 있으므로 '/'로 묶어 표기.
    comp_names = []
    for o in opts:
        if o["competition"] not in comp_names:
            comp_names.append(o["competition"])
    return {"tournament_id": opts[0]["tournament_id"],
            "name": " / ".join(comp_names),
            "year": st["current_year"], "options": opts,
            "multi": True}


def choose_national_team(tournament_id, nat):
    """[복수국적] 대표팀 선택 확정 → 그 나라로 고정하고 대회 출전국 설정.
    선발 판정을 다시 수행해 my_selected를 1(선발)/0(미선발)로 갱신."""
    from game_engine import get_player, update_player
    p = get_player()
    if not p:
        return None
    conn = get_conn()
    # [2026-10] U-23 올림픽 발탁창 — 같은 창을 쓰되 판정(18명 선발·후보 탈락)은 olympics가 한다.
    _k_oly = conn.execute("SELECT kind FROM intl_tournaments WHERE id=?", (tournament_id,)).fetchone()
    if _k_oly and _k_oly["kind"] in ("oly_qual", "olympic"):
        conn.close()
        from competition import olympics as _oly
        return _oly.choose_national_team(tournament_id, nat)
    grow = conn.execute("SELECT grade, continent FROM countries WHERE name=?", (nat,)).fetchone()
    grade = grow["grade"] if grow else "F"
    nat_continent = grow["continent"] if grow else ""
    conn.close()

    # [버그수정] 선택 시점에는 절대 고정하지 않는다.
    #   cap-tie(국적 영구 고정)는 FIFA 규정대로 '본선 A매치 실제 출전' 시점에만
    #   일어나야 한다. 본선 출전 처리는 simulate_my_match()가 담당하며,
    #   여기서는 미선발/예선탈락이어도 고정되지 않아 다음 대회에 다른 나라를
    #   다시 선택할 수 있다. (기존엔 선택 즉시 update_player(intl_committed=nat)을
    #   호출해, 본선에 못 가도 영구 고정돼버리는 버그가 있었다.)
    from game_engine import get_state
    _st = get_state() or {}

    # ── [선택 우선] 결과 공개 순서: ① 컷오프 → ② 선발 여부 → ③ 예선 통과 여부 ──
    from game_engine import add_log
    p = get_player()

    # ① 컷오프 체크: 선택한 나라가 예선 풀 자체에 없으면 예선 진출 실패
    _cut_check, _trow2 = _qual_cutoff_hit(tournament_id, nat)

    if _cut_check:
        # 컷오프 → 예선 진출 실패
        conn2 = get_conn()
        _tr2 = conn2.execute("SELECT year, name FROM intl_tournaments WHERE id=?",
                              (tournament_id,)).fetchone()
        _ty2 = _tr2["year"] if _tr2 else _st.get("current_year")
        _tn2 = _tr2["name"] if _tr2 else ""
        conn2.execute("UPDATE intl_tournaments SET my_nat=?, my_selected=2 WHERE id=?",
                      (nat, tournament_id))
        conn2.commit(); conn2.close()
        try:
            from game_engine import update_player as _upd_cut
            _upd_cut(qual_pledged_nat="")  # 컷오프: pledge 초기화
        except Exception:
            pass
        _save_trophy(_ty2, nat, _tn2, "예선 진출 실패")
        add_log(f"❌ {nat} {_tn2} 진출 실패 (랭킹 하위권)", "event")
        return {"nat": nat, "selected": False, "qualified": False,
                "result": "예선진출실패", "kind": _trow2["kind"]}

    selected = _check_selection(p, grade, country=nat, continent=nat_continent,
                                tournament_id=tournament_id)
    # [2026-11-21 신민용 확정 ①(가)] 예전 "내 측면 칸 AI가 모두 뛰었으면 발탁하지 않음"(2:2 고정 시절) 규칙은 없앴다 —
    # 측면 상한이 없어져 다른 칸·비측면 선수를 빼도 측면 규칙이 깨지지 않는다(intl_my_join_drops 참고).
    if not selected and p.get("injured") and _tournament_injury_eval(
            tournament_id, nat, _my_injury_return_day(p))[0] == "exclude":
        from game_engine import add_log as _add_log_inj
        _add_log_inj(f"🚑 부상(회복까지 {p.get('injury_weeks')}일) — 대회 기간 안에 복귀할 수 없어 "
                     f"발탁에서 제외됐습니다.", "event")

    conn = get_conn()
    trow = conn.execute("SELECT year, name, kind FROM intl_tournaments WHERE id=?",
                        (tournament_id,)).fetchone()
    tyear = trow["year"] if trow else _st.get("current_year")
    tname = trow["name"] if trow else ""
    tkind = trow["kind"] if trow else ""
    # 선택한 나라가 이번 대회 본선에 진출했는가(예선 통과 여부 — 이제야 공개)
    qrow = conn.execute(
        "SELECT 1 FROM intl_entries WHERE tournament_id=? AND country=? LIMIT 1",
        (tournament_id, nat)).fetchone()
    qualified = bool(qrow)

    if not selected:
        # ① 선발 미달 — 예선 결과와 무관하게 이번 대회 출전 없음
        my_sel = 0
        conn.execute("UPDATE intl_tournaments SET my_nat=?, my_selected=? WHERE id=?",
                     (nat, my_sel, tournament_id))
        conn.commit(); conn.close()
        try:
            from game_engine import update_player as _upd_ms
            _upd_ms(qual_pledged_nat="")  # 미선발: pledge 초기화
        except Exception:
            pass
        _save_trophy(tyear, nat, tname, "국가대표 미선발")
        return {"nat": nat, "selected": False, "qualified": qualified, "result": "미선발", "kind": tkind}

    if not qualified:
        # ② 선발은 됐지만 그 나라가 예선 탈락 → 본선 출전 불가
        my_sel = 2
        conn.execute("UPDATE intl_tournaments SET my_nat=?, my_selected=? WHERE id=?",
                     (nat, my_sel, tournament_id))
        conn.commit(); conn.close()
        try:
            from game_engine import update_player as _upd_et
            _upd_et(qual_pledged_nat="")  # 예선탈락: pledge 초기화
        except Exception:
            pass
        _save_trophy(tyear, nat, tname, "예선 탈락")
        return {"nat": nat, "selected": True, "qualified": False, "result": "예선탈락", "kind": tkind}

    # ③ 선발 + 본선 진출 → 정식 출전. 내 경기로 일정 재태깅.
    #   [고정 시점] 실제 영구 고정은 본선 첫 경기 출전 시 simulate_my_match()가
    #   처리한다. 여기서는 본선 확정 사실만 연혁에 commit으로 남긴다.
    my_sel = 1
    conn.execute("UPDATE intl_tournaments SET my_nat=?, my_selected=? WHERE id=?",
                 (nat, my_sel, tournament_id))
    # 이 대회 경기들 중 선택국이 낀 경기를 내 경기로 표시(선택 전에는 후보 전체였음)
    conn.execute("UPDATE intl_matches SET is_my=0 WHERE tournament_id=?", (tournament_id,))
    conn.execute("UPDATE intl_matches SET is_my=1 WHERE tournament_id=? AND (home=? OR away=?)",
                 (tournament_id, nat, nat))
    # [복수대륙컵] 본선 출전을 확정했으므로, 같은 해 다른 '선택 대기(3)' 대회는
    #   이번엔 출전하지 않는 것으로 마감(my_selected=2). 한 해에 본선 출전(1)은
    #   동시에 1개만 존재하도록 보장한다. (명시적 거절 기록은 남기지 않음 —
    #   다른 나라를 골랐을 뿐이며, 이 나라로 cap-tie되면 다음 해부터 자동 정리됨.)
    if tyear is not None:
        # [2026-07 버그수정, 신민용 리포트: "호주/앙골라 복수국적인데 호주를
        # 선택했는데 커리어에 앙골라 대륙컵 경기도 같이 기록됨"] 대회
        # 생성 시점엔 아직 선택 전이라 후보국(cand_nats) 경기 전부에
        # is_my=1이 미리 찍혀 있다(발탁창 뜨기 전엔 어느 나라를 고를지
        # 모르므로). 그런데 여기서 다른 대회를 my_selected=2로 닫을 때
        # my_selected만 바꾸고 intl_matches.is_my는 그대로 1로 남겨뒀다 —
        # 그래서 그 대회가 매주 AI 시뮬레이션될 때(_sim_ai_match)
        # "m['is_my']==1"만 보고 내 경기로 착각해 커리어 로그에 그대로
        # 찍혔다(고르지도 않은 나라의 결과가 "부상으로 결장"과 함께 남는
        # 사고). 이제 다른 대회를 닫을 때 그 대회의 intl_matches.is_my도
        # 함께 0으로 초기화해 완전히 "내 경기 아님" 처리한다.
        _closed = [r["id"] for r in conn.execute(
            "SELECT id FROM intl_tournaments WHERE year=? AND id<>? AND my_selected=3",
            (tyear, tournament_id)).fetchall()]
        conn.execute(
            "UPDATE intl_tournaments SET my_selected=2 "
            "WHERE year=? AND id<>? AND my_selected=3",
            (tyear, tournament_id))
        if _closed:
            _ph = ",".join("?" * len(_closed))
            conn.execute(f"UPDATE intl_matches SET is_my=0 WHERE tournament_id IN ({_ph})",
                         _closed)
    conn.commit(); conn.close()
    # [국적 연혁] 본선 출전 확정 → 대표 국적 commit 기록 (중복은 add_nat_history가 무시)
    #   단, 예선(wc_qual)은 영구고정이 아니므로 commit 기록하지 않는다.
    #   (예선은 cap-tie 안 됨 → 다음 예선 때 다른 나라 선택 가능)
    _is_qual = False
    try:
        _cc = get_conn()
        _kr = _cc.execute("SELECT kind FROM intl_tournaments WHERE id=?",
                          (tournament_id,)).fetchone()
        _cc.close()
        if _kr and _kr["kind"] in ("wc_qual", "cont_qual"):
            _is_qual = True
    except Exception:
        pass
    if _is_qual:
        # 예선 선택: cap-tie는 안 하되, 이 사이클(예선→본선) 동안 그 나라로 출전하도록 pledge
        try:
            from game_engine import update_player as _upd2
            _upd2(qual_pledged_nat=nat)
        except Exception:
            pass
    else:
        try:
            from game_engine import add_nat_history
            _fl = ""
            for _nk, _fk in (("nationality","flag"),("nationality2","flag2"),("nationality3","flag3")):
                if (p.get(_nk,"") or "") == nat:
                    _fl = p.get(_fk,"") or ""; break
            add_nat_history("commit", nat, _fl,
                            _st.get("current_year"), _st.get("current_week"))
        except Exception:
            pass
    return {"nat": nat, "selected": True, "qualified": True, "result": "선발", "kind": tkind}


def _qual_cutoff_hit(tournament_id, nat):
    """(컷오프 여부, 대회 행). 예선(wc_qual/cont_qual)에서 nat이 랭킹 하위 컷오프로 예선 풀에 못 든
    경우 True — choose_national_team ①단계와 발탁 거절 기록 판정(_callup_outcome)이 함께 쓴다."""
    _trow2 = None
    try:
        from constants import WC_QUAL_BY_TIER, wc_tier
        _qc2 = get_conn()
        _trow2 = _qc2.execute("SELECT year, kind, continent FROM intl_tournaments WHERE id=?",
                               (tournament_id,)).fetchone()
        _qc2.close()
        if _trow2 and _trow2["kind"] in ("wc_qual", "cont_qual"):
            _tyear2 = _trow2["year"]
            _tconf2 = (_trow2["continent"] or "").strip()
            if _trow2["kind"] == "cont_qual":
                from constants import EURO_QUAL
                _qcfg2 = EURO_QUAL.get(_tconf2, {})
            else:
                _qcfg2 = WC_QUAL_BY_TIER[wc_tier(_tyear2 + 1)].get(_tconf2, {})
            _all_rows2 = _rank_rows_by_power(_enrich_countries(_conf_countries(_tconf2), year=_tyear2))
            _cutoff2 = _qcfg2.get("cutoff_bottom", 0)
            _cut_names2 = {r["name"] for r in _all_rows2[len(_all_rows2)-_cutoff2:]}
            return nat in _cut_names2, _trow2
    except Exception:
        pass
    return False, _trow2


def _callup_outcome(p, tournament_id, nat, kind=""):
    """[2026-10 버그수정, 신민용 리포트: "2000년 시작하면 '발탁 거절'이 뜨는데 실제로는 안 뽑힌 것"]
    미고정 선수의 발탁창은 국적 선택을 먼저 받으려고 실력과 무관하게 뜬다(선택 → 컷오프 → 선발 순으로
    공개 — choose_national_team). 그래서 거절하면 "안 뽑혔을" 나라까지 전부 '발탁 거절'로 남았다.
    거절 시점에 choose_national_team과 같은 판정을 미리 해 본다: "cut"(예선 진출 실패) / "no"(미선발) /
    "yes"(선발됐을 것). U-23 올림픽(oly_*)은 olympics.choose_national_team과 같은 판정(예선 풀에 없음 →
    "cut", 18인 선발 select_squad에 내가 들면 "yes").
    판정 중 쓰이는 난수(선발 경계 접전 등)가 게임 난수 흐름을 바꾸지 않도록 random 상태를 저장했다가
    통째로 되돌린다 — 거절 처리 전후로 난수 흐름은 예전과 같다."""
    _rs = random.getstate()
    try:
        return _callup_outcome_inner(p, tournament_id, nat, kind)
    except Exception:
        return "yes"       # 판정이 실패하면 예전 동작(거절 기록)으로
    finally:
        random.setstate(_rs)


def _callup_outcome_inner(p, tournament_id, nat, kind):
    if kind in ("oly_qual", "olympic"):
        _c = get_conn()
        _in = _c.execute("SELECT 1 FROM intl_entries WHERE tournament_id=? AND country=? LIMIT 1",
                         (tournament_id, nat)).fetchone()
        _yr = _c.execute("SELECT year FROM intl_tournaments WHERE id=?", (tournament_id,)).fetchone()
        _c.close()
        if not _in:
            return "cut"
        from competition.olympics import select_squad as _oly_sel
        _plan = _oly_sel(nat, _yr["year"] if _yr else None, kind, p=p, include_me=True,
                         allow_flip=True)
        return "yes" if _plan.get("me_in") else "no"
    if _qual_cutoff_hit(tournament_id, nat)[0]:
        return "cut"
    _c = get_conn()
    grow = _c.execute("SELECT grade, continent FROM countries WHERE name=?", (nat,)).fetchone()
    _c.close()
    sel = _check_selection(p, grow["grade"] if grow else "F", country=nat,
                           continent=grow["continent"] if grow else "",
                           tournament_id=tournament_id)
    return "yes" if sel else "no"


def decline_national_team(tournament_id):
    """[복수국적·복수대륙컵] 이번 대표팀 발탁을 거절(보류). 영구 고정하지 않는다.

    같은 해에 선택 대기(my_selected==3)인 대회가 여러 개면(여러 대륙컵) 전부
    거절 처리한다. 즉 발탁창의 '전부 거절'에 해당한다. 다음 대회에서 다시 제안된다.

    [거절 기록] 거절도 커리어에 남긴다 (은퇴창/AI요약 표시용).
      - year       : 거절한 연도
      - team_name  : 거절한 후보 국가 전부 (대회 통합, 예: '크로아티아/대한민국')
      - league_name: '발탁 거절'
      - competition: 대회명(들)
    과거 거절은 나중에 같은 나라 대표로 뛰어도 그대로 남는다(역사 보존)."""
    from game_engine import get_player as _gp_dec
    _p_dec = _gp_dec() or {}
    conn = get_conn()
    trow = conn.execute(
        "SELECT year FROM intl_tournaments WHERE id=?", (tournament_id,)).fetchone()
    year = trow["year"] if trow else None
    # 그 해 선택 대기 대회 전부 수집 (후보 국가/대회명 통합 기록용)
    # [2026-10 버그수정] 대회마다 "실제로 뽑혔을 나라"가 하나라도 있을 때만 '발탁 거절'로 묶고,
    # 하나도 없으면 그 대회는 미선발(전부 컷오프면 예선 진출 실패)로 따로 기록한다(_callup_outcome).
    cand_all = []
    comp_all = []
    missed = []      # (대회 id, 대회명, 후보 국가들, 결과)
    if year is not None:
        rows = conn.execute(
            "SELECT id, name, kind, cand_nats FROM intl_tournaments WHERE year=? AND my_selected=3",
            (year,)).fetchall()
        conn.close()
        for r in rows:
            _cands = [n for n in (r["cand_nats"] or "").split(",") if n]
            _outs = {n: _callup_outcome(_p_dec, r["id"], n, r["kind"]) for n in _cands}
            _yes = [n for n in _cands if _outs[n] == "yes"]
            if _yes or not _cands:
                if r["name"] and r["name"] not in comp_all:
                    comp_all.append(r["name"])
                for n in _yes:
                    if n not in cand_all:
                        cand_all.append(n)
            else:
                # [2026-12] 올림픽 미선발도 choose 경로처럼 결과 줄을 남긴다(예전엔 둘 다 안 남김)
                _all_cut = all(_outs[n] == "cut" for n in _cands)
                _res = ("예선 진출 실패" if _all_cut else
                        ("U-23 올림픽 대표팀 미선발" if r["kind"] in ("oly_qual", "olympic") else "국가대표 미선발"))
                missed.append((r["id"], r["name"] or "대표팀", _cands, _res))
        conn = get_conn()
        _miss_ids = [m[0] for m in missed]
        if _miss_ids:
            _ph = ",".join("?" * len(_miss_ids))
            conn.execute(f"UPDATE intl_tournaments SET my_nat='', my_selected=0 WHERE id IN ({_ph})",
                         _miss_ids)
        conn.execute(
            "UPDATE intl_tournaments SET my_nat='', my_selected=2 "
            "WHERE year=? AND my_selected=3", (year,))
    else:
        conn.execute("UPDATE intl_tournaments SET my_nat='', my_selected=2 WHERE id=?",
                     (tournament_id,))
    conn.commit(); conn.close()

    # [버그수정] 거절 시 qual_pledged_nat 초기화
    # 예선 발탁 거절했는데 qual_pledged_nat가 남아있으면
    # 다음 해 월드컵 본선에서 pledged 로직으로 자동 참가하는 버그가 있었음
    try:
        from game_engine import update_player as _upd_p
        _upd_p(qual_pledged_nat="")
    except Exception:
        pass

    if year is not None:
        for _tid_m, _name_m, _cands_m, _res_m in missed:
            if _res_m:
                _save_trophy(year, "/".join(_cands_m), _name_m, _res_m)
        if comp_all:
            nat_str = "/".join(cand_all) if cand_all else "대표팀"
            comp_str = " / ".join(comp_all)
            _save_decline(year, nat_str, comp_str)
    return True


def decline_national_team_option(tournament_id, nat):
    """[2026-08 신설, 신민용 요청: "국적이 2개면 동시에 창이 뜨고, 하나만
    거절하면 그 나라만 닫히고 나머지는 그대로 떠있어야 한다"]
    decline_national_team()은 그 해 선택 대기(my_selected==3) 대회를 전부
    한꺼번에 거절한다 — "잉글랜드는 거절하되 코트디부아르는 계속 고민한다"가
    안 됐다. 이 함수는 딱 그 (tournament_id, nat) 하나만 후보에서 뺀다.

    그 대회에 남은 후보 국적이 있으면(복수 대륙컵이 같은 대회에 묶인
    경우는 없지만, cand_nats 하나에 여러 나라가 들어있는 경우 — 예:
    월드컵 본선처럼 서로 다른 대륙 예선을 통과한 복수국적자) my_selected는
    3(선택 대기)으로 그대로 두고 cand_nats에서 그 나라만 제거한다.
    후보가 그 나라 하나뿐이었으면 그 대회 자체를 my_selected=2로 닫는다
    (한 번 거절해도 다음 대회에서 다시 제안되는 기존 정책과 동일).

    choose_national_team()이 이미 '하나를 수락하면 같은 해 다른 대기
    대회를 전부 자동으로 닫는' 로직을 갖고 있으므로("네를 선택하면
    나머지는 사라지게"는 별도 구현 불필요 — 기존 인프라 그대로 재사용),
    이 함수는 "거절" 쪽 대칭만 채워 넣으면 된다."""
    conn = get_conn()
    row = conn.execute(
        "SELECT year, name, kind, cand_nats FROM intl_tournaments WHERE id=?",
        (tournament_id,)).fetchone()
    if not row:
        conn.close()
        return False
    conn.close()
    # [2026-10 버그수정] 이 나라가 실제로 나를 뽑았을지 먼저 판정(_callup_outcome) — 안 뽑았을
    # 나라를 빼는 건 '거절'이 아니다.
    from game_engine import get_player as _gp_opt
    _out = _callup_outcome(_gp_opt() or {}, tournament_id, nat, row["kind"])
    conn = get_conn()
    cand = [n for n in (row["cand_nats"] or "").split(",") if n and n != nat]
    if cand:
        # 남은 후보가 있으면 그 나라들만으로 계속 선택 대기 상태 유지
        conn.execute("UPDATE intl_tournaments SET cand_nats=? WHERE id=?",
                     (",".join(cand), tournament_id))
    else:
        # 이 대회의 후보가 그 나라 하나뿐이었음 → 대회 자체를 닫는다
        # (안 뽑혔을 나라면 미선발과 같은 상태 my_selected=0)
        conn.execute("UPDATE intl_tournaments SET my_nat='', my_selected=?, "
                     "cand_nats=? WHERE id=?", (2 if _out == "yes" else 0, "", tournament_id))
    conn.commit()
    year = row["year"]
    conn.close()

    # 거절 기록은 그 나라 하나만 남긴다(decline_national_team의 '전부 통합'
    # 기록과 구분 — 나중에 커리어에서 "잉글랜드 발탁 거절"처럼 개별로 보임).
    # [2026-10 버그수정] 안 뽑혔을 나라는 '발탁 거절'을 남기지 않는다. 대회가 이걸로 닫히면 그
    # 대회 결과로 미선발(전부 컷오프면 예선 진출 실패)을 남기고, 다른 후보가 남아 대회가 열려 있으면
    # 아무것도 남기지 않는다(그 대회의 최종 결과 줄을 _save_trophy가 따로 쓰므로).
    if year is not None:
        if _out == "yes":
            _save_decline(year, nat, row["name"] or "대표팀")
        elif not cand:
            # [2026-12] 올림픽 미선발도 남긴다(choose 경로와 같게 — 예전엔 올림픽은 컷오프만 남겼다)
            _save_trophy(year, nat, row["name"] or "대표팀",
                         "예선 진출 실패" if _out == "cut" else
                         ("U-23 올림픽 대표팀 미선발" if row["kind"] in ("oly_qual", "olympic") else "국가대표 미선발"))
    return True


def _save_decline(year, nat_str, competition):
    """[거절 기록] 발탁 거절을 trophy_log(tier=0)에 남긴다.
    같은 (year, competition)에 거절 기록이 이미 있으면 중복 방지.
    선발/예선 결과 줄과 별개로 '발탁 거절' 줄을 따로 남길 수 있도록
    league_name='발탁 거절' 조건까지 함께 본다."""
    conn = get_conn()
    existing = conn.execute(
        "SELECT id FROM trophy_log WHERE year=? AND competition=? AND league_name=?",
        (year, competition, "발탁 거절")).fetchone()
    if not existing:
        conn.execute(
            """INSERT INTO trophy_log(year, team_name, league_name, tier, competition)
               VALUES(?,?,?,0,?)""", (year, nat_str, "발탁 거절", competition))
        conn.commit()
    conn.close()


def get_forced_commit():
    """[복수국적] 22세 1~4주차(비시즌)에 아직 대표팀을 고정하지 않았다면,
    강제로 국적을 정하게 하는 정보 반환. 없으면 None.

    - 조건: 미고정(intl_committed=='') + 나이 == 22 + 현재 주차 1~4
    - 본선 진출 여부와 무관하게 '보유 국적 전부'를 선택지로 제공한다.
      (대회에 안 나가도 평생 뛸 대표팀을 이 시점에 확정)
    - 이 선택으로 intl_committed만 설정되며, 보유 국적(nationality/2/3)은
      그대로 유지된다(국적이 사라지지 않음).
    """
    from game_engine import get_state, get_player
    st = get_state(); p = get_player()
    if p and int(p.get("pro_retired") or 0):   # [2026-12-20] 프로 은퇴 뒤에는 대표팀 확정 창도 없다
        return None
    if not st or not p:
        return None
    if (p.get("intl_committed", "") or ""):
        return None   # 이미 고정됨
    week = st.get("current_week", 0)
    from constants import SEASON_PHASES
    _ps_s, _ps_e = SEASON_PHASES["preseason1"]
    if not (_ps_s <= week <= _ps_e):
        return None
    year = st.get("current_year", 0)
    # [버그수정] 나이는 'age' 컬럼이 정확하다. birth_year는 게임 내내 갱신되지 않아
    #   (year - birth_year)는 실제 나이보다 16 적게 나온다 → 22세 판정이 영원히 실패했었다.
    age = p.get("age", 0) or 0
    if age != 22:
        return None

    # 보유 국적 전부 (본선 진출 무관)
    pairs = [
        (p.get("nationality", "")  or "", p.get("flag", "")  or ""),
        (p.get("nationality2", "") or "", p.get("flag2", "") or ""),
        (p.get("nationality3", "") or "", p.get("flag3", "") or ""),
    ]
    opts = []
    seen = set()
    for nat, flag in pairs:
        if nat and nat not in seen:
            seen.add(nat)
            opts.append({"nat": nat, "flag": flag})
    if not opts:
        return None
    return {"forced": True, "year": year, "options": opts}


def commit_nationality(nat):
    """[복수국적] 22세 강제 선택 확정 → intl_committed만 그 나라로 설정.
    보유 국적(nationality/2/3)은 건드리지 않아 사라지지 않는다."""
    from game_engine import get_player, update_player
    p = get_player()
    if not p:
        return None
    update_player(intl_committed=nat)
    # [국적 연혁] 22세 강제확정 사건 기록
    try:
        from game_engine import add_nat_history, get_state
        _st = get_state() or {}
        _fl = ""
        for _nk, _fk in (("nationality","flag"),("nationality2","flag2"),("nationality3","flag3")):
            if (p.get(_nk,"") or "") == nat:
                _fl = p.get(_fk,"") or ""; break
        add_nat_history("commit", nat, _fl,
                        _st.get("current_year"), _st.get("current_week"))
    except Exception:
        pass
    return {"nat": nat}


def fmt_nationalities(p):
    """[복수국적] 보유 국적 전부를 '국기+이름' 문자열로 (예: '🇦🇹오스트리아 / 🇵🇦파나마')."""
    if not p:
        return ""
    pairs = [
        (p.get("nationality", "")  or "", p.get("flag", "")  or ""),
        (p.get("nationality2", "") or "", p.get("flag2", "") or ""),
        (p.get("nationality3", "") or "", p.get("flag3", "") or ""),
    ]
    seen = set(); out = []
    for nat, flag in pairs:
        if nat and nat not in seen:
            seen.add(nat)
            out.append(f"{flag}{nat}")
    return " / ".join(out)


def fmt_rep_nationality(p):
    """[복수국적] 축구 대표로 뛰는 국적(국기 포함). 미고정이면 '미정'."""
    if not p:
        return "미정"
    rep = p.get("intl_committed", "") or ""
    if not rep:
        return "미정"
    # 국기 찾기
    for nat_key, flag_key in (("nationality", "flag"),
                              ("nationality2", "flag2"),
                              ("nationality3", "flag3")):
        if (p.get(nat_key, "") or "") == rep:
            return f"{p.get(flag_key, '') or ''}{rep}"
    return rep


def _my_nat(t, p):
    """[복수국적] 이 대회에서 내가 뛰는 나라.
    대회에 저장된 my_nat 우선, 없으면(구 세이브) 주 국적으로 폴백."""
    if t:
        mn = t.get("my_nat") if isinstance(t, dict) else t["my_nat"]
        if mn:
            return mn
    return (p.get("nationality", "") if p else "") or ""


def _active_tournament():
    from game_engine import get_state
    st = get_state()
    if not st:
        return None
    t = get_my_tournament(st["current_year"])
    if t and t["status"] != "done":
        return t
    return t  # done이어도 반환 (UI 표시용) ─ 호출부에서 status 체크


def get_my_match(week, day=None, p=None, st=None):
    """이번 주차(또는 특정 day)에 내가 뛸 국가대표 경기가 있으면 dict, 없으면 None.

    [2026-07 수정] 한 주에 예선 라운드가 2개 이상 들어갈 수 있게 되면서
    (중간 휴식기 4일 간격 배정), week만으로 조회하면 그 주의 여러 경기 중
    아무거나 하나만 (그것도 SQL이 우연히 먼저 반환하는 순서로) 잡히는
    문제가 있었다. day를 넘기면 day가 있는 행은 정확히 그 날짜의 경기만
    골라내고, day가 아직 없는 행(옛 세이브 등)은 그대로 week만으로 찾는다.

    [2026-07 최적화, 신민용 리포트: "일 단위 전환 후 전체적으로 렉"]
    화면 미리보기(center_panel._get_match_for_day)는 하루 셀 하나마다
    이 함수를 여러 번 호출하는데, 그때마다 get_player()가 다시 DB
    왕복을 해서(한 화면 새로고침에 최대 100회 가까이) 누적 지연의
    절반 이상을 차지했다. 호출부가 이미 조회해둔 p를 넘기면 재조회를
    생략한다 — 안 넘기면 예전처럼 직접 조회(하위호환)."""
    from game_engine import get_player, get_state
    if p is None:
        p = get_player()
    if st is None:
        st = get_state()
    if not p or not st:
        return None
    t = get_my_tournament(st["current_year"])
    if not t or t["status"] == "done" or t["my_selected"] != 1:
        return None
    nat = _my_nat(t, p)
    conn = get_conn()
    if day is not None:
        m = conn.execute(
            """SELECT * FROM intl_matches
               WHERE tournament_id=? AND week=? AND home_score=-1
                 AND (home=? OR away=?) AND (day=? OR day IS NULL)""",
            (t["id"], week, nat, nat, day)).fetchone()
    else:
        m = conn.execute(
            """SELECT * FROM intl_matches
               WHERE tournament_id=? AND week=? AND home_score=-1
                 AND (home=? OR away=?)""",
            (t["id"], week, nat, nat)).fetchone()
    if not m:
        conn.close()
        return None
    is_home = (m["home"] == nat)
    opp = m["away"] if is_home else m["home"]
    fr = conn.execute("SELECT flag FROM intl_entries WHERE tournament_id=? AND country=?",
                      (t["id"], opp)).fetchone()
    conn.close()
    return {
        "intl": True,
        "match_id": m["id"],
        "tournament_id": t["id"],
        "league_name": t["name"],
        "kind": t.get("kind", ""),
        "stage": m["stage"],
        "stage_ko": STAGE_KO.get(m["stage"], m["stage"]),
        "grp": m["grp"],
        "opp": opp,
        "opp_flag": fr["flag"] if fr else "",
        "is_home": is_home,
        "week": week,
    }


def _in_ko_bracket(conn, tid, country):
    """그 나라가 이 대회 KO 대진(stage!='group') 어딘가에 이미 배정돼 있는가.
    조별리그 종료 때 첫 KO 라운드는 진출국으로 전부 채워지므로(_fill_ko_shell),
    status='ko'인데 여기 없으면 조별리그에서 탈락한 나라다."""
    return conn.execute(
        """SELECT 1 FROM intl_matches WHERE tournament_id=? AND stage!='group'
           AND (home=? OR away=?) LIMIT 1""",
        (tid, country, country)).fetchone() is not None


def _repair_unadvanced_group_teams(t):
    """[2026-11 신설 — 기존 세이브 보정] 예전 _finalize_groups는 3위 구제가 없는
    형식(n_best == 0: 랭킹 평가전·64개국 월드컵·best_thirds=0 지역컵)에서 조 3위를
    탈락 처리하지 않았다(alive=1 잔존, 내 국가면 성적 기록 누락). 이미 KO로 넘어간
    대회에서 'KO 대진에 없는데 alive=1'인 나라를 찾아 alive=0으로 고치고, 그게
    내 국가이고 아직 성적이 없으면 원래 그때 됐어야 할 "조별리그 탈락"을 기록한다.
    조별리그 경기가 있는 대회만 대상(조 없이 바로 KO인 소규모 지역컵 제외). 멱등 —
    고칠 게 없으면 SELECT 한 번으로 끝난다."""
    if t.get("status") != "ko":
        return
    tid = t["id"]
    conn = get_conn()
    stale = [r["country"] for r in conn.execute(
        """SELECT e.country FROM intl_entries e
           WHERE e.tournament_id=? AND e.alive=1
             AND EXISTS (SELECT 1 FROM intl_matches g
                         WHERE g.tournament_id=e.tournament_id AND g.stage='group')
             AND NOT EXISTS (SELECT 1 FROM intl_matches m
                             WHERE m.tournament_id=e.tournament_id AND m.stage!='group'
                               AND (m.home=e.country OR m.away=e.country))""",
        (tid,)).fetchall()]
    if not stale:
        conn.close()
        return
    conn.executemany("UPDATE intl_entries SET alive=0 WHERE tournament_id=? AND country=?",
                     [(tid, c_) for c_ in stale])
    conn.commit()
    my_result = conn.execute(
        "SELECT my_result FROM intl_tournaments WHERE id=?", (tid,)).fetchone()
    conn.close()
    from game_engine import get_player
    p = get_player()
    nat = _my_nat(t, p) if p else ""
    if nat and nat in stale and not ((my_result and my_result["my_result"]) or ""):
        _record_my_exit(t, "조별리그 탈락")


def get_my_pending_stage(week, day=None, p=None, st=None):
    """[2026-07 신설, 신민용 요청: "8강 날짜가 되면 이기기 전까지는 미정
    이렇게 메인 화면에 떠야 한다"] get_my_match는 내 국가가 실제로 배정된
    (home/away에 내 국가명이 들어간) 행만 찾는다 — 그런데
    _precreate_ko_shell로 미리 만든 미래 라운드는 그 라운드가 실제로
    올 때까지 home/away가 빈 문자열이라(아직 대진 미확정) get_my_match가
    절대 못 찾는다. 그래서 오늘이 어떤 라운드의 예정일인데 아직 대진이
    안 정해졌으면, 이 함수가 그 사실을 찾아서 "미정" 표시용 정보를
    돌려준다. 내 국가가 이미 탈락(alive=0)했으면 None(더 이상 내 대회가
    아니므로 표시 안 함).

    [2026-07 최적화] get_my_match와 동일하게 p를 넘기면 get_player()
    재조회를 생략한다."""
    from game_engine import get_player, get_state
    if p is None:
        p = get_player()
    if st is None:
        st = get_state()
    if not p or not st or day is None:
        return None
    t = get_my_tournament(st["current_year"])
    if not t or t["status"] not in ("group", "ko") or t["my_selected"] != 1:
        return None
    nat = _my_nat(t, p)
    if not nat:
        return None
    conn = get_conn()
    alive_row = conn.execute(
        "SELECT alive FROM intl_entries WHERE tournament_id=? AND country=?",
        (t["id"], nat)).fetchone()
    if alive_row and alive_row["alive"] == 0:
        conn.close()
        return None
    # [2026-11 버그수정] 조별리그가 끝났는데(status='ko') 내 국가가 KO 대진
    # 어디에도 없으면 = 조별리그 탈락. 예전 _finalize_groups 버그로 alive=1이
    # 남아 있는 세이브에서도 "4강 (미정)"이 뜨지 않게 한 번 더 막는다
    # (_repair_unadvanced_group_teams가 다음 진행 때 alive도 바로잡는다).
    if t["status"] == "ko" and not _in_ko_bracket(conn, t["id"], nat):
        conn.close()
        return None
    m = conn.execute(
        """SELECT * FROM intl_matches WHERE tournament_id=? AND day=?
           AND stage!='group' AND (home='' OR away='') LIMIT 1""",
        (t["id"], day)).fetchone()
    if m and m["stage"] in ("F", "TP"):
        # [2026-07 신설, 신민용 리포트: "결승 진출이 확정됐으면 3/4위전은
        # 안 보여도 될 것 같다"] 결승(F)과 3/4위전(TP)은 같은 4강에서
        # 갈라지는 '서로 배타적인' 두 갈래다(4강 승자→결승, 패자→3/4위전)
        # — 내 국가가 이미 한쪽에 확정 배치됐으면 반대쪽엔 절대 갈 수
        # 없으므로, 그 반대쪽 placeholder는 더 이상 "혹시 나일 수도"가
        # 아니라 무조건 남의 경기다. 표시할 이유가 없다.
        other_stage = "TP" if m["stage"] == "F" else "F"
        other_row = conn.execute(
            "SELECT home, away FROM intl_matches WHERE tournament_id=? AND stage=?",
            (t["id"], other_stage)).fetchone()
        if other_row and nat in (other_row["home"], other_row["away"]):
            conn.close()
            return None
    conn.close()
    if not m:
        return None
    return {
        "intl": True,
        "pending": True,   # 대진 미확정 placeholder임을 표시
        "icon": ("🏅" if _is_oly(t) else None),   # [2026-10 4단계] 없으면 카드가 예전처럼 🌍
        "match_id": m["id"],
        "tournament_id": t["id"],
        "league_name": t["name"],
        "kind": t.get("kind", ""),
        "stage": m["stage"],
        "stage_ko": STAGE_KO.get(m["stage"], m["stage"]),
        "week": week,
    }


def has_my_match_between(week_from, week_to):
    """주차 범위 내 내 국가대표 경기 존재 여부 (센터패널 표시용)."""
    for w in range(week_from, week_to + 1):
        if get_my_match(w):
            return True
    return False


# ─────────────────────────────────────────────
# 대회 생성 (17주차 진입 시)
# ─────────────────────────────────────────────

def _gather_nat_context(p):
    """국적/고정여부/대륙정보 조회 — start_intl_tournament와
    start_qualifying_if_needed가 공유하는 공통 설정."""
    nat1 = p.get("nationality", "") or ""
    nat2 = p.get("nationality2", "") or ""
    nat3 = p.get("nationality3", "") or ""
    committed = p.get("intl_committed", "") or ""
    if committed:
        my_nats = [committed]
    else:
        my_nats = [n for n in (nat1, nat2, nat3) if n]

    conn = get_conn()
    nat_info = {}
    if my_nats:
        _ph = ",".join("?" * len(my_nats))
        for r in conn.execute(
                f"SELECT name, continent, grade FROM countries WHERE name IN ({_ph})",
                my_nats).fetchall():
            nat_info[r["name"]] = {"continent": r["continent"], "grade": r["grade"]}
    conn.close()
    return my_nats, nat_info, committed


def _pct_scoped(fn):
    """[2026-12-22 성능] 대회를 한꺼번에 만드는 함수 안에서만 세계 전력 순위를 다시 쓴다(national_manager.pct_scope 주석)."""
    import functools

    @functools.wraps(fn)
    def run(*a, **kw):
        from manager import national_manager as _nm_ps
        return _nm_ps.pct_scope(fn)(*a, **kw)
    return run


@_pct_scoped
def start_qualifying_if_needed(year):
    """[2026-07 신설] 중간 휴식기 시작 주(INTL_QUAL_WEEK) 진입 시 호출.
    올해가 월드컵 해면 지금(비시즌 중간 휴식기, 28~31주) 예선을 생성한다.

    [2026-07 재설계] 예전엔 예선이 본선 '전년도'(예: 2001년 예선 →
    2002 월드컵)에 연말 오프시즌에서 진행됐다. 이제는 예선과 본선이
    '같은 해'(2002년) 안에서, 예선은 중간 휴식기에 본선은 연말
    오프시즌에 나눠 진행된다 — 그래서 예선 생성 시점의 year가 곧
    본선 연도와 같다(더는 year+1 오프셋 없음)."""
    from game_engine import get_player
    p = get_player()
    if not p:
        return

    # [2026-08 버그수정] 정적 상수(WC_START_YEAR 등) 대신, 실제로 선택된
    # 시작 연도 기준으로 매번 다시 계산한다 (_tournament_start_years 참고).
    _ty = _tournament_start_years()
    is_wc = year >= _ty["wc"] and (year - _ty["wc"]) % WC_INTERVAL == 0
    is_cont = (not is_wc and year >= _ty["continental"]
               and (year - _ty["continental"]) % CONTINENTAL_INTERVAL == 0)
    # [2026-10 4단계] 네이션스 2년 주기가 켜져 있으면 예전 대륙컵 해(2000·2004..) 겨울 예선은
    # 없다 — 네이션스 예선은 start_nations_if_needed가 후반기 A매치 기간에 만든다.
    if _nations_on():
        is_cont = False
    # [2026-08 신설, 신민용 확정: "유로(EURO)는 기존 대륙컵('유럽
    # 네이션스컵', 2004년 주기)과는 완전히 별개로 지역컵과 같은 해
    # (2001,05,09..)에 새로 연다"] 지역컵 주기와 동일한 년도 판정을
    # 그대로 재사용 — REGIONAL_CUP_START_YEAR/INTERVAL이 정확히 2001/4.
    from constants import REGIONAL_CUP_INTERVAL
    is_euro_cycle = (not is_wc and not is_cont and year >= _ty["regional"]
                     and (year - _ty["regional"]) % REGIONAL_CUP_INTERVAL == 0)
    if not is_wc and not is_cont and not is_euro_cycle:
        return

    if is_wc:
        if [t for t in get_tournaments(year) if t["kind"] == "wc_qual"]:
            return  # 이미 이 해 예선이 생성됨 → 중복 방지

        # [2026-08 신설, 옐로카드 시스템] 새 월드컵 예선 사이클이 시작되는
        # 시점에 wc_qual 그룹의 결장카운터/시즌누적경고를 리셋한다 — 국가
        # 대표는 클럽처럼 매년 리셋할 수 없어서(소집 자체가 가끔이라) "그
        # 대회 사이클이 새로 열릴 때"를 리셋 시점으로 삼는다. 지난 예선
        # 사이클에서 미처 소진되지 않고 남아있던 결장/누적이 다음 예선까지
        # 이어지는 걸 막는다(월드컵 본선/기타 국제대회 그룹인 intl_suspension/
        # season_yellow_intl은 여기서 건드리지 않음 — 별도 그룹이라 그대로 유지).
        # [2026-10 대회별 카드 규칙] 그냥 0으로 지우던 것을 "끝난 대회 정리"로 — 경고·경고누적 정지는 소멸,
        # 퇴장 정지는 다음 공식 경기로 이월(FIFA 징계규정 69조). 표시용 시즌 누적만 따로 0.
        from game_engine import update_player as _reset_wcq
        try:
            from competition import card_rules as _cr_q
            _cr_q.finalize_family("wc_qual")
            _reset_wcq(season_yellow_wc_qual=0)
        except Exception:
            _reset_wcq(wc_qual_suspension=0, season_yellow_wc_qual=0,
                       yellow_susp_progress_wc_qual=0)

        _clear_entry_cache()
        my_nats, nat_info, committed = _gather_nat_context(p)

        # [2026-07 신설, 신민용 리포트: "2002년 월드컵이 통째로 사라졌다"]
        # 대륙별로 예외를 격리해서, 한 대륙이 실패해도 나머지 대륙은 정상적으로
        # 예선이 생성되게 한다(에러는 로그에 남기되 다른 대륙까지 함께
        # 망가지는 것만 막는다).
        # [2026-09 개편] "아메리카" → 남미/북미 분리(5개 연맹).
        all_confs = ["유럽", "남미", "북미", "아시아", "아프리카"]
        for conf in all_confs:
            try:
                _create_qual_tournament(year, "wc_qual", conf,
                                        p=p, my_nats=my_nats, nat_info=nat_info,
                                        committed=committed)
            except Exception as e:
                from game_engine import add_log
                add_log(f"⚠ {year}년 월드컵 {conf} 예선 생성 오류: {e}"
                        f"  (다른 대륙 예선은 정상 진행)", "event")
        return

    # [2026-08 신설, 신민용 확정: "유로(EURO)는 다른 지역컵과 달리 여름
    # 예선 → 겨울 본선"] 대륙컵 해(2004,08..)의 '유럽 네이션스컵'과 별개로
    # 지역컵 해(2001,05..)의 '유로(EURO)'도 여기서 같은 방식으로 예선을
    # 돈다 — 이 함수는 year만 받아서 그 해 기준으로 동작하므로(연도
    # 자체에 하드코딩된 분기가 없음) is_cont든 is_euro_cycle이든 같은
    # 코드로 자연히 처리된다. 다른 3개 대륙(아시아/아메리카/아프리카)은
    # 여전히 기존 랜덤 노이즈 직행 선발 그대로 유지 — 호출부인
    # start_intl_tournament의 본선 생성 쪽에서 유럽만 이 예선 결과를 읽고
    # 나머지는 손 안 댐.
    if [t for t in get_tournaments(year) if t["kind"] == "cont_qual"]:
        return  # 이미 이 해 예선이 생성됨(유로/골드컵) → 중복 방지
    _clear_entry_cache()
    my_nats, nat_info, committed = _gather_nat_context(p)
    # [2026-09 폐지, 신민용 확정: "골드컵 예선 이거 없애줘 — 보니까 다
    # 올라가는데 할 이유가 없잖아. 골드컵도 44주차 이후에 하는 본선에서만
    # 하는 걸로 해"] 골드컵 예선(cont_qual, 북미)은 실측상 예선의 의미가
    # 전혀 없었다: 북미 33개국에서 하위 9개국을 컷오프한 24개국이 12조×2팀
    # 으로 나뉘는데, 조 1위 12팀(direct) + 조 2위 12팀(wildcard) = 24팀이
    # 그대로 전원 본선에 올라간다 — 예선을 치르든 안 치르든 진출국이 항상
    # 똑같다(EURO_QUAL["북미"] 정의부 참고). 그래서 여름 예선 자체를 아예
    # 만들지 않고, 다른 지역컵과 동일하게 44주차(INTL_CALLUP_WEEK) 본선
    # 생성 시점에 _qualify_region("북미")의 OVR 상위컷으로 24개국을
    # 정한다. 예선이 실제로 의미를 갖는 유럽(54개국→24개국)만 남긴다.
    # [2026-09 확장] 대륙컵 주기(2004,08..)면 4개 대륙 전부 예선을 돌린다.
    # 유로 주기(2001,05..)의 cont_qual은 유로(EURO) 전용이고 유로는 유럽
    # 단독 대회이므로 그 해엔 유럽만 만든다 — 안 그러면 유로 해에 아시안컵
    # 예선까지 같이 생성된다(본선이 없는 예선이 떠버림).
    cont_qual_confs = (["유럽", "아메리카", "아시아", "아프리카"]
                       if is_cont else ["유럽"])
    for _cq_cont in cont_qual_confs:
        try:
            _create_qual_tournament(year, "cont_qual", _cq_cont,
                                    p=p, my_nats=my_nats, nat_info=nat_info,
                                    committed=committed)
        except Exception as e:
            from game_engine import add_log
            add_log(f"⚠ {year}년 {_cq_cont} 대륙컵 예선 생성 오류: {e}", "event")


@_pct_scoped
def start_intl_tournament(year):
    """44주차(INTL_CALLUP_WEEK) 진입 시 호출. 해당 연도 본선/대륙컵/
    클럽월드컵을 생성한다(예선은 이제 start_qualifying_if_needed가
    중간 휴식기에 별도로 처리 — 이 함수에서는 다루지 않음).

    [2026-07 재설계] 4년 주기:
      WC해     (2002,2006..) : 예선(이미 중간휴식기에 생성됨) + 본선(지금, 44주)
      WC해+1   (2003,2007..) : 클럽월드컵
      대륙컵해 (2004,2008..) : 대륙컵
      WC해+3   (2001,2005..) : 완전히 빈 해 — 아무 국제대회도 없음

    [복수국적·복수대륙컵] 미고정 선수가 서로 다른 대륙 국적을 보유하면,
    대륙컵 해에는 보유 국적이 속한 '각 대륙'의 대륙컵을 모두 생성한다.
    월드컵 해에는 종전과 동일하게 단일 대회만 생성한다.
    committed(고정)면 그 나라 대륙의 대륙컵 1개만 생성한다.
    """
    from game_engine import get_player
    p = get_player()
    if not p:
        return

    # [2026-08 버그수정] 정적 상수 대신 매번 실제 시작 연도 기준으로
    # 재계산 (_tournament_start_years 참고).
    _ty2 = _tournament_start_years()
    is_wc = year >= _ty2["wc"] and (year - _ty2["wc"]) % WC_INTERVAL == 0
    is_cont = (not is_wc and year >= _ty2["continental"]
               and (year - _ty2["continental"]) % CONTINENTAL_INTERVAL == 0)
    # [2026-10 4단계] 네이션스 2년 주기면 예전 대륙컵 해(2000·2004..) 연말 본선은 없다
    # (그 자리는 비워 둔다 — 나중에 올림픽). 본선은 start_nations_if_needed가 홀수 해
    # 후반기 A매치 기간에 만든다.
    if _nations_on():
        is_cont = False
    is_cwc = (not is_wc and not is_cont and year >= _ty2["cwc"]
              and (year - _ty2["cwc"]) % CWC_INTERVAL == 0)

    if is_cwc:
        # 월드컵 다음 해 — 캘린더 겹침이 전혀 없어서(챔스는 이미 23주차에
        # 다 끝나있는 상태) 이 해에 클럽 월드컵을 연다.
        from competition.club_world_cup_engine import start_club_world_cup
        start_club_world_cup(year)
        return
    if not is_wc and not is_cont:
        # [2026-08 신설] 완전히 빈 해였던 자리(2001,05,09..)에 3단계
        # 지역컵을 채운다 — 월드컵/대륙컵/클럽월드컵 어느 것과도 주기가
        # 안 겹치는 유일한 해라 스케줄 충돌이 없다.
        from constants import REGIONAL_CUP_INTERVAL, REGION_LIST
        is_regional = (year >= _ty2["regional"]
                       and (year - _ty2["regional"]) % REGIONAL_CUP_INTERVAL == 0)
        if not is_regional:
            return  # 정말 빈 해
        if [t for t in get_tournaments(year) if t["kind"] == "region"]:
            return  # 이미 그 해 지역컵이 생성됨 → 중복 생성 방지
        _clear_entry_cache()
        my_nats, nat_info, committed = _gather_nat_context(p)
        for region in REGION_LIST:
            _create_one_tournament(year, is_wc=False, my_continent=None,
                                   p=p, my_nats=my_nats, nat_info=nat_info,
                                   committed=committed, my_region=region)
        # [2026-08 신설, 신민용 확정] 유로(EURO) — 지역컵과 같은 해에,
        # 유럽만 별도로 한 번 더 대륙컵 형식(24개국 본선)을 연다. 여름에
        # start_qualifying_if_needed가 이미 이 해의 예선을 돌려놨을
        # 것이므로(_qualify_continental이 qual_results를 자동으로
        # 먼저 확인), 그 통과국 24개국이 그대로 본선에 들어간다.
        from constants import EURO_NAME
        if not [t for t in get_tournaments(year) if t["kind"] == "continent" and t["name"] == EURO_NAME]:
            try:
                _create_one_tournament(year, is_wc=False, my_continent="유럽",
                                       p=p, my_nats=my_nats, nat_info=nat_info,
                                       committed=committed, name_override=EURO_NAME)
            except Exception as e:
                from game_engine import add_log
                add_log(f"⚠ {year}년 유로(EURO) 생성 오류: {e}", "event")
        # [2026-09] 골드컵(북미)은 위 REGION_LIST 루프에서 다른 지역컵과
        # 완전히 똑같이 kind='region'으로 생성된다 — 예선 특수분기는
        # 폐지됐다(start_qualifying_if_needed의 cont_qual_confs 주석 참고).
        _close_other_pending_when_committed(year, slot="yearend")
        return

    if [t for t in get_tournaments(year) if t["kind"] in ("world", "continent")]:
        return  # 이미 그 해 본선/대륙컵이 생성됨 → 중복 생성 방지

    _clear_entry_cache()   # 새 대회 → 이전 캐시 무효화
    my_nats, nat_info, committed = _gather_nat_context(p)

    if is_wc:
        # 월드컵: 전 세계 단일 대회. (대륙 개념 없음)
        _create_one_tournament(year, is_wc=True, my_continent=None,
                               p=p, my_nats=my_nats, nat_info=nat_info,
                               committed=committed)
        return

    # ── 대륙컵(2004,08..주기): 4개 대륙 연맹 생성 ──
    #   예전엔 '내 국적이 속한 대륙'만 만들었으나, 챔피언스리그처럼
    #   4개 대륙 전부 항상 생성하도록 확장 — 다른 대륙 대회 결과도 역대기록에서
    #   조회 가능해짐. _create_one_tournament 내부는 my_nats를 그 대륙 국적과
    #   교집합해서 참가여부(my_sel)를 판정하므로, 내 국적이 없는 대륙은 그냥
    #   'AI끼리 진행되는 배경 대회'가 되고 선택창 등 기존 동작에는 영향 없다.
    # [2026-09 정정, 신민용: "네이션스컵은 북남미 합쳐서 하는걸로... 이건
    # 원래처럼 북미 남미 합쳐서 하는거고"] 이 대륙컵(2004,08..주기) 티어는
    # 남미/북미를 나누지 않고 원래 설계대로 "아메리카"(둘을 합친 가상
    # 연맹키, CONFEDERATIONS["아메리카"] 참고) 하나로 연다. 월드컵 예선과
    # 클럽대항전만 남미/북미로 분리된 채 유지된다. 골드컵(북미)은 이제 이
    # 티어와 무관하게 지역컵 주기(2001,05..)에서 별도로 열린다(아래
    # start_intl_tournament의 "완전히 빈 해" 분기, REGION_LIST 참고).
    all_confs = ["유럽", "아메리카", "아시아", "아프리카"]
    for cont in all_confs:
        _create_one_tournament(year, is_wc=False, my_continent=cont,
                               p=p, my_nats=my_nats, nat_info=nat_info,
                               committed=committed)

    # [본선 자동출전 정리] pledge/committed로 my_sel=1 확정된 본선이 있으면,
    #   같은 해 다른 '선택 대기(3)' 본선 대회는 닫는다(한 해 본선 출전 1개 보장).
    _close_other_pending_when_committed(year, slot="yearend")


@_pct_scoped
def start_nations_if_needed(year):
    """[2026-10 4단계 신설, 신민용 확정: "네이션스 2년 주기"] 첫 후반기 A매치 기간
    바로 전 주(constants.NATIONS_CREATE_WEEK=30주) 진입 시 호출.
      - 짝수 해: 4개 대륙 네이션스 예선(cont_qual) — 예선 형식·조 편성은 예전과 같고,
        경기일만 A매치 기간(_qual_round_day). 통과국은 다음 해 본선용으로 저장된다.
      - 홀수 해: 4개 대륙 네이션스 본선(continent) — 직전 짝수 해 예선 통과국 24개국,
        일정은 TOURNAMENT_SCHEDULE_RULES["nations_finals"](212~268일).
    발탁(내 선수 선택창)은 대회 생성과 함께 열린다(game_engine이 이 주를 넘기기 전에 멈춤)."""
    if not _nations_on():
        return
    from game_engine import get_player, add_log
    from constants import is_nations_qual_year, is_nations_finals_year, EURO_NAME
    p = get_player()
    if not p:
        return
    confs = ["유럽", "아메리카", "아시아", "아프리카"]
    if is_nations_qual_year(year):
        if [t for t in get_tournaments(year) if t["kind"] == "cont_qual"]:
            return   # 이미 이 해 네이션스 예선이 생성됨 → 중복 방지
        _clear_entry_cache()
        my_nats, nat_info, committed = _gather_nat_context(p)
        for cont in confs:
            try:
                _create_qual_tournament(year, "cont_qual", cont, p=p, my_nats=my_nats,
                                        nat_info=nat_info, committed=committed)
            except Exception as e:
                add_log(f"⚠ {year}년 {cont} 네이션스 예선 생성 오류: {e}", "event")
    elif is_nations_finals_year(year):
        if [t for t in get_tournaments(year) if t["kind"] == "continent" and t["name"] != EURO_NAME]:
            return   # 이미 이 해 네이션스 본선이 생성됨 → 중복 방지
        _clear_entry_cache()
        my_nats, nat_info, committed = _gather_nat_context(p)
        for cont in confs:
            try:
                _create_one_tournament(year, is_wc=False, my_continent=cont, p=p, my_nats=my_nats,
                                       nat_info=nat_info, committed=committed, nations=True)
            except Exception as e:
                add_log(f"⚠ {year}년 {cont} 네이션스 본선 생성 오류: {e}", "event")
        _close_other_pending_when_committed(year, slot="nations")


def _close_other_pending_when_committed(year, slot="yearend"):
    """그 해 본선 중 my_selected=1(자동/확정 출전)이 있으면,
    같은 해 나머지 본선 '선택 대기(3)'를 닫는다(my_selected=2).
    예선 pledge로 본선 자동출전한 경우, 다른 대륙 본선 선택창이 또 뜨는 것 방지.

    [2026-10 4단계] slot — 같은 해라도 시기가 다른 본선끼리는 서로 닫지 않는다.
    "nations" = 후반기 A매치 기간의 네이션스 본선만, "yearend" = 연말 본선(월드컵·
    유로·지역컵)만. 예: 2001년 네이션스 본선에 출전(1)했다고 연말 유로 발탁(3)이
    닫히면 안 된다."""
    conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        """SELECT id, year, kind, name, my_selected FROM intl_tournaments
           WHERE year=? AND kind IN ('world','continent','region')""", (year,)).fetchall()]
    rows = [r for r in rows if _is_nations_finals_t(r) == (slot == "nations")]
    has_committed = any(r["my_selected"] == 1 for r in rows)
    if has_committed:
        # [2026-07 버그수정] choose_national_team의 동일 버그와 같은 이유로,
        # 여기서 닫히는 대회들의 intl_matches.is_my도 함께 초기화해야
        # "선택 안 한 나라 경기가 커리어에 같이 기록"되는 사고를 막는다.
        _closed2 = [r["id"] for r in rows if r["my_selected"] == 3]
        if _closed2:
            _ph0 = ",".join("?" * len(_closed2))
            conn.execute(f"UPDATE intl_tournaments SET my_selected=2 WHERE id IN ({_ph0})", _closed2)
        if _closed2:
            _ph2 = ",".join("?" * len(_closed2))
            conn.execute(f"UPDATE intl_matches SET is_my=0 WHERE tournament_id IN ({_ph2})",
                         _closed2)
        conn.commit()
    conn.close()


def _conf_key(continent):
    """대륙명 → 5개 통합 '연맹'(confederation) 대표키.
    유럽/남미/북미/아시아/아프리카로 정규화.

    [계층 주의 — 2026-09 명시] 이 프로젝트에는 서로 다른 두 계층이 있고
    둘을 한 필드로 합치면 안 된다:
      · 연맹(이 함수, 5키)  — 월드컵 예선 단위. 쿼터가 연맹별로 다르기
        때문에 남미(5장)와 북미(3장)를 반드시 나눠야 한다.
      · 대륙(_cont_key, 4키) — 대륙컵 단위. 남미 12개국만으로는 24개국
        본선이 성립하지 않아 남북미를 "아메리카" 하나로 묶는다.
    같은 나라가 두 계층에서 다른 키를 갖는 게 정상이다(브라질: 연맹
    "남미" / 대륙 "아메리카")."""
    return CONTINENT_TO_CONF.get(continent, continent)


def _cont_key(continent):
    """대륙명 → 4개 '대륙'(continent) 대표키 — 유럽/아메리카/아시아/
    아프리카. 대륙컵(kind='continent')과 그 예선(cont_qual), 그리고
    constants.EURO_QUAL / CONF_CUP_NAME이 쓰는 계층이다.

    예전엔 이 자리에 _conf_key를 그대로 썼는데, CONTINENT_TO_CONF에
    "아메리카" 항목이 없어서 .get(x, x) 폴백 덕분에 우연히 통과하고
    있었을 뿐이다(남미/북미를 넘기면 조용히 연맹 키로 갈라져 45개국
    풀이 12개국/33개국으로 쪼개진다). 위 _conf_key 주석의 계층 구분을
    코드에서도 분리해 둔다."""
    c = CONTINENT_TO_CONF.get(continent, continent)
    return {"남미": "아메리카", "북미": "아메리카", "북중미": "아메리카"}.get(c, c)


def _precreate_ko_shell(conn, c, tid, tournament_type, tournament_start_day):
    """[2026-07 신설, 신민용 설계 제안: "경기 자체는 미리 존재하고 참가팀만
    나중에 확정된다"] 조별리그를 만드는 시점에 그 뒤 전체 토너먼트
    (R32/R16~결승, 3/4위전)의 '빈 대진' 행을 미리 만들어둔다 — home/away를
    빈 문자열로 둔 placeholder다. 실제 진출국이 정해지면(_finalize_groups/
    _advance_knockout) 새 행을 INSERT하는 대신 이 placeholder를
    UPDATE해서 팀 이름만 채워 넣는다.

    이 방식의 핵심 이점:
      - day/week가 대회 시작 시점에 전부 확정돼, 그 뒤 어떤 진행
        순서로 진행되든(하루씩/1주씩, 유저가 그 나라 선수든 아니든)
        일정이 다시 계산되거나 밀리는 일이 구조적으로 없어진다 —
        "8강전이 실제 날짜도 되기 전에 결장 처리된다"류의 타이밍 버그
        (지난 세션에 process_intl_week day필터로 막았던 것)의 근본
        원인 자체가 사라진다.
      - schedule_window.py 같은 화면에서 "8강 진출 시 경기 예정"을
        자연스럽게 보여줄 수 있다 — 행이 이미 존재하므로 그냥 home/away
        가 빈 문자열이면 "상대 미정"으로 표시하면 된다.

    match_count/day는 constants.TOURNAMENT_SCHEDULE_RULES를 그대로
    쓴다 — _advance_knockout이 다음 라운드 day를 계산할 때 쓰던 것과
    완전히 동일한 규칙이라 결과가 항상 일치한다. TP(3/4위전)는 기존
    관례대로 slot=999 하나만 둔다.

    [2026-08 버그수정, 신민용 리포트: "16강 미정인데 8강은 상대가 이미
    정해져서 뜬다"] 지역컵(kind='region')은 규모가 4/8/16강으로
    지역마다 달라서, TOURNAMENT_SCHEDULE_RULES["region"]에는 R16~F
    체인 전체를 등록해뒀다(_ko_seq가 실제로 어디부터 시작할지 골라
    씀) — 근데 이 함수는 그 표를 그대로 다 읽어서 8강부터 시작하는
    대회(예: AFF)에도 "절대 안 쓰일 16강" 빈 대진을 만들어버렸다.
    그 안 쓰이는 R16 자리를 schedule_window.py가 "다음 경기(미정)"로
    잘못 집어서, 실제로 이미 상대가 정해진 8강보다 먼저 보여준 것 —
    이 대회가 실제로 안 쓰는 앞단계 스테이지는 애초에 shell 자체를
    안 만든다.
    """
    _skip_stages = set()
    _skip_rounds = set()  # [2026-08 신설] (stage, round) 튜플 — 이 대회가
    # 실제로 안 쓰는 그룹 라운드(예: 3팀 조뿐인 대회의 group 4·5라운드)
    if tournament_type == "region":
        from constants import regional_cup_format
        _n_entries = c.execute(
            "SELECT COUNT(*) n FROM intl_entries WHERE tournament_id=?", (tid,)).fetchone()["n"]
        _fmt = regional_cup_format(_n_entries)
        _bracket = _fmt["bracket_size"]
        _full_seq = ["R16", "QF", "SF", "F"]
        _start_idx = {16: 0, 8: 1, 4: 2, 2: 3}.get(_bracket, 0)
        _skip_stages = set(_full_seq[:_start_idx])
        if "SF" in _skip_stages:
            # [2026-08 버그수정, 신민용 리포트: "CAFA/북아프리카(1개조,
            # 결승만 있는 대회)가 계속 진행중에서 안 끝난다"] bracket_
            # size=2(4강 없이 곧장 결승)인 대회는 3/4위전(TP)을 정할
            # 준결승 패자 자체가 없다 — 근데 TP shell을 그대로 만들면
            # "F는 끝났는데 TP는 영원히 미배정"이라 완료 판정(tp_done)이
            # 절대 True가 안 됐다. SF가 없는 대회는 TP도 같이 뺀다.
            _skip_stages.add("TP")
        # [2026-08 버그수정, 신민용 리포트: "3팀 조만 있는 대회는 원래
        # 1주면 끝나는데 다음 스테이지가 2주 넘게 밀린다"] 이 대회의
        # 실제 최대 조 인원(3~5명)으로 진짜 필요한 라운드 수를 구해서,
        # 그보다 많은 group round(예: 4·5라운드)는 다음 스테이지 시작일
        # 계산에서도, shell 생성에서도 완전히 빼버린다.
        _max_group_size = max(_fmt["group_sizes"]) if _fmt["group_sizes"] else 4
        _rounds_needed = len(_round_robin_pairs(_max_group_size))
        for _rd in range(_rounds_needed + 1, 6):
            _skip_rounds.add(("group", _rd))
        # [2026-08 버그수정] 위 _skip_stages(건너뛰는 KO 스테이지, 예:
        # SAFF는 R16·QF 둘 다 건너뛰고 SF부터 시작)는 shell 생성에서만
        # 빼고 있었지, "다음 스테이지 시작일" 누적 계산(stage_round_
        # start_day)에서는 안 빼고 있었다 — 그래서 SAFF는 4강 시작일을
        # 계산할 때도 "안 쓰는 16강+8강 몫"까지 그대로 더해져 불필요한
        # 공백이 더 컸다. 같은 skip 집합에 합쳐서 한 번에 넘긴다.
        _skip_rounds |= {(s, 1) for s in _skip_stages}

    rows = []
    for r in TOURNAMENT_SCHEDULE_RULES.get(tournament_type, []):
        stage = r["stage"]
        if stage == "group" or stage in _skip_stages:
            continue
        start_day = stage_round_start_day(tournament_type, stage, r["round"], tournament_start_day,
                                           skip=_skip_rounds)
        n = r["match_count"]
        day_list = assign_match_days(start_day, n, r["cap"])
        for idx in range(n):
            d = day_list[idx]
            wk = day_to_week(d)
            slot = 999 if stage == "TP" else idx
            rows.append((tid, stage, "", wk, d, "", "", -1, -1, 0, slot))
    if rows:
        c.executemany("""INSERT INTO intl_matches
                     (tournament_id, stage, grp, week, day, home, away,
                      home_score, away_score, is_my, slot)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?)""", rows)


def _fill_ko_shell(conn, c, tid, stage, home_away_by_slot):
    """[2026-07 신설] _precreate_ko_shell로 미리 만들어둔 그 stage의
    placeholder 행에 실제 팀 이름을 채워 넣는다(slot 번호로 매칭).
    혹시 그 stage의 placeholder가 없는 예외 상황(과거 세이브 호환,
    TOURNAMENT_SCHEDULE_RULES에 없는 잠정 체제 등)이면 해당 slot만
    새로 INSERT해서(day=None) 예전 동작으로 안전하게 폴백한다 — 대회가
    조용히 멈추는 것보다 day 정밀도 없이라도 진행되는 게 낫다.
    home_away_by_slot: {slot: (home, away, is_my)}
    """
    for slot, (home, away, is_my) in home_away_by_slot.items():
        cur = c.execute(
            """UPDATE intl_matches SET home=?, away=?, is_my=?
               WHERE tournament_id=? AND stage=? AND slot=?""",
            (home, away, is_my, tid, stage, slot))
        if cur.rowcount == 0:
            c.execute(
                """INSERT INTO intl_matches
                   (tournament_id, stage, grp, week, day, home, away,
                    home_score, away_score, is_my, slot)
                   VALUES(?,?,?,?,?,?,?,-1,-1,?,?)""",
                (tid, stage, "", 1, None, home, away, is_my, slot))


def _create_one_tournament(year, is_wc, my_continent, p, my_nats, nat_info, committed,
                            my_region=None, name_override=None, nations=False):
    """대회 1개를 생성(조 추첨·일정 포함)하고 로그를 남긴다.

    - is_wc=True  : 월드컵(전 세계 단일). my_continent 무시.
    - is_wc=False : my_continent 대륙컵. cand_nats는 그 대륙 소속 보유국적만.
    - my_region 지정(is_wc=False와 함께): [2026-08 신설] 3단계 지역컵.
      my_continent는 무시되고, COUNTRY_REGION 기준 그 지역 소속 보유국적만
      후보가 된다. 조 편성은 regional_cup_format()으로 지역 규모에 맞춰
      자동 결정(4팀 고정 포트 방식이 아니라 3~4명 들쭉날쭉한 조를 스네이크
      시드로 채움) — 아래 group_sizes 참고.
    - name_override: [2026-08 신설] "유로(EURO)" — 유럽만 대륙컵 자리
      (2004년 주기, '유럽 네이션스컵')와 별개로 지역컵과 같은 해(2001년
      주기)에 한 번 더 열린다. CONF_CUP_NAME 고정 조회 대신 이 값으로
      대회명을 강제 지정한다 — 그 외 로직(조 편성·선발·기록)은 일반
      대륙컵과 100% 동일.
    """
    from game_engine import add_log

    group_sizes = None  # [2026-08 신설] region 모드에서만 씀(들쭉날쭉한 조 인원)
    if is_wc:
        kind, name = "world", "월드컵"
        entries = _qualify_world(year, p=p, my_nats=my_nats, nat_info=nat_info)
        n_groups = WC_GROUPS_BY_TIER[wc_tier(year)]
        # 월드컵은 대륙 무관 → 내 국적 전부가 후보 대상
        cont_nats = [n for n in my_nats if n]
    elif my_region:
        from constants import REGION_CUP_NAME, COUNTRY_REGION, regional_cup_format
        kind = "region"
        name = REGION_CUP_NAME.get(my_region, f"{my_region} 지역컵")
        entries = _qualify_region(my_region, p=p, my_nats=my_nats, nat_info=nat_info)
        _fmt = regional_cup_format(len(entries))
        n_groups = _fmt["n_groups"]
        group_sizes = _fmt["group_sizes"]
        # 이 지역컵 후보 = 그 지역 소속 보유 국적만
        cont_nats = [n for n in my_nats if COUNTRY_REGION.get(n) == my_region]
    else:
        kind = "continent"
        name = name_override or CONF_CUP_NAME.get(my_continent, "대륙컵")
        entries = _qualify_continental(my_continent, p=p, my_nats=my_nats, nat_info=nat_info,
                                       nations=nations)
        n_groups = CONT_GROUPS
        # 이 대륙컵 후보 = 그 대륙(연맹) 소속 보유 국적만
        confs = set(CONFEDERATIONS.get(my_continent, [my_continent]))
        cont_nats = [n for n in my_nats
                     if nat_info.get(n, {}).get("continent") in confs]

    entry_names = {e["name"] for e in entries}
    # 이 대회 본선 진출한 내 국적
    qualified_nats = [n for n in cont_nats if n in entry_names]

    # [2026-08 신설, 신민용 리포트: "유로(EURO)는 예선 때 국대로 뽑혀도
    # 본선에서 탈락되는 경우가 있다 — 다른 국제대회(월드컵)처럼 예선
    # 통과하면 본선까지 그대로 가게 해달라"] 이 함수 안의 "본선에서 예선
    # 결과를 신뢰할지, 다시 실력 재검증(_check_selection)할지"는 원래
    # is_wc(월드컵인가)로만 갈렸다 — 월드컵은 예선(wc_qual)이 있으니 그
    # 결과를 신뢰하고, 그 외(is_wc=False)는 전부 "예선 자체가 없는 대회"로
    # 취급해 매번 재검증했다. 그런데 유로(EURO)는 나중에 자체 예선
    # (cont_qual)이 추가됐는데도 is_wc=False라서 여전히 "예선 없는 대회"
    # 취급을 받아, 예선을 통과한 선수가 본선 직전에 다시 재검증당해
    # 탈락할 수 있었다. has_qualifying으로 "이 대회가 예선을 실제로
    # 거쳤는가"를 is_wc와 분리해서 판단한다 — name_override(EURO_NAME)가
    # 있는 게 지금은 유로뿐이라 이걸로 구분한다. qual_kind는 그 예선
    # 기록을 실제로 조회할 때 쓸 intl_tournaments.kind 값이다(월드컵은
    # 'wc_qual', 유로는 'cont_qual').
    # [2026-09 폐지] 골드컵 예선이 없어졌으므로(진출국이 예선 참가국과
    # 항상 동일 — start_qualifying_if_needed 주석 참고) 북미도 다른 지역컵과
    # 똑같이 "예선 없는 대회"다 — 예전에 여기 있던 my_region=="북미" 예외를
    # 되돌린다.
    has_qualifying = is_wc or bool(name_override) or nations
    qual_kind = "wc_qual" if is_wc else "cont_qual"
    # [2026-10 4단계] 네이션스 본선(홀수 해)의 예선은 직전 짝수 해에 있었다. 월드컵·유로는
    # 예전 그대로 같은 해 예선. 아래 예선 기록 조회 3곳이 이 연도를 쓴다.
    _qual_year = year - 1 if nations else year

    # 출전국/선발 결정
    my_nat = ""
    cand_nats = []
    # [정책] pledge는 wc_qual → 월드컵 본선 연계에만 사용.
    #        대륙컵은 예선이 없으므로 pledge가 있어도 대륙컵 발탁에 영향 없음.
    pledged = (p.get("qual_pledged_nat", "") or "") if is_wc else ""
    _age_dropped = False  # [신규] 팀은 본선에 나갔지만 개인 재판정에서 탈락한 경우
    if committed:
        # [bugfix] committed path: also check wc_qual result
        #   If wc_qual existed last year, committed player who was
        #   not selected (my_selected=0) or eliminated (my_selected=2)
        #   must NOT participate in the main tournament.
        if committed not in cont_nats:
            my_sel = 2
        elif committed in qualified_nats:
            _blocked_by_qual = False
            if has_qualifying:
                try:
                    # [버그 수정 — 근본 원인] 예선에서 개인 재판정(_check_selection)에
                    # 떨어지면 my_nat이 ""(빈 문자열)로 저장된다(위
                    # _create_qual_tournament의 "my_nat = committed if
                    # my_sel==1 else ''" 참고). 그런데 여기 조회는
                    # "my_nat=committed"로 필터링해서, 정작 "미선발"이었던
                    # 바로 그 케이스(my_nat="")를 못 찾고 _bqr=None이
                    # 됐다 — None이면 _blocked_by_qual이 초기값 False로
                    # 남아서, 예선 미선발이었던 선수가 본선에는 오히려
                    # 자동 선발되는 정반대 결과가 나왔다(신민용 지적:
                    # "2009년 미선발인데 2010년 갑자기 본선 출전"). my_nat이
                    # 아니라 continent로 그 시즌 예선 기록 자체를 찾은 뒤,
                    # my_selected==1이면서 my_nat도 committed와 일치하는지
                    # 둘 다 확인한다.
                    # [2026-07 버그수정, 신민용 리포트: "예선 탈락했는데 본선에서
                    # 또 발탁창이 뜬다"] 예선·본선이 '같은 해'(year)에 진행되도록
                    # 재설계(start_qualifying_if_needed 참고)됐는데, 이 조회는
                    # 그 이전(예선이 전년도였던) 구조의 잔재로 여전히 year-1을
                    # 찾고 있었다 — 실제 wc_qual 레코드는 항상 year에 저장되므로
                    # year-1 조회는 영원히 빈 결과만 반환해 _bqr이 항상 None이
                    # 되고, 그 결과 예선 기록 유무와 무관하게 매번 _check_selection
                    # 재검증(사실상 예선 탈락 여부를 무시)으로 새 버그가 생겼다.
                    # [2026-08 버그수정, 신민용 리포트: "유로는 예선 통과해도
                    # 본선에서 탈락한다"] 이 조회가 kind='wc_qual'로 고정돼
                    # 있어서, 유로의 예선 기록(kind='cont_qual')은 찾지 못하고
                    # 매번 "예선 기록 없음" 폴백(아래 else — 실력 재검증)으로
                    # 빠졌다 — 사실상 유로는 예선을 봐놓고도 그 결과가 한 번도
                    # 안 쓰인 것. qual_kind로 월드컵/유로를 구분해 조회한다.
                    _committed_cont = nat_info.get(committed, {}).get("continent", "")
                    if nations:   # 네이션스 예선은 대륙(4키, 예: 남미·북미 → 아메리카) 단위로 저장됨
                        _committed_cont = _cont_key(_committed_cont)
                    _bqc = get_conn()
                    _bqr = _bqc.execute(
                        """SELECT my_selected, my_nat FROM intl_tournaments
                           WHERE year=? AND kind=? AND continent=?
                           LIMIT 1""",
                        (_qual_year, qual_kind, _committed_cont)).fetchone()
                    _bqc.close()
                    if _bqr is not None:
                        _blocked_by_qual = not (_bqr["my_selected"] == 1
                                                 and _bqr["my_nat"] == committed)
                    else:
                        # [버그수정] 예선 기록 자체가 없는 경우(대륙명 표기 불일치,
                        # 저장 시점 문제 등으로 조회가 안 되는 경우 포함) 여기서
                        # "기록이 없으니 통과한 걸로 치자"고 넘어가면 정말로
                        # 예선에 출전조차 안 한 선수가 본선에 자동 발탁되는
                        # 사고가 난다(신민용 지적: 2028년 대륙컵 국가대표
                        # 미선발 + 2029년 예선 미참가 상태였는데 2030년
                        # 월드컵 본선에 OVR 70으로 출전). 증명할 예선 기록이
                        # 없으면 "통과했다"고 가정하지 말고, 대륙컵과 동일한
                        # 실력 재검증(_check_selection)을 거쳐야 한다.
                        _blocked_by_qual = not _check_selection(
                            p, nat_info.get(committed, {}).get("grade", "F"),
                            country=committed,
                            continent=nat_info.get(committed, {}).get("continent", ""))
                except Exception:
                    # [버그수정] 조회 중 예외가 나도 "통과로 간주"는 금물 —
                    # 위와 같은 이유로 실력 재검증으로 대체한다.
                    try:
                        _blocked_by_qual = not _check_selection(
                            p, nat_info.get(committed, {}).get("grade", "F"),
                            country=committed,
                            continent=nat_info.get(committed, {}).get("continent", ""))
                    except Exception:
                        _blocked_by_qual = False
            if _blocked_by_qual:
                my_sel = 2
                # [버그 수정] 이 케이스는 "우리나라가 예선에서 떨어졌다"가
                # 아니라 "나라는 본선에 갔는데 내가 예선 때 개인 재판정에서
                # 떨어졌다"는 완전히 다른 사실이다. 이 플래그가 없으면
                # 아래 로그가 무조건 "예선 탈락"(팀 실패)으로 찍혀서,
                # 실제로는 팀이 본선에 갔는데도 사실과 다른 메시지가
                # 남았다(스크린샷 사례: 2005년 "미선발" 다음 2006년
                # "예선 탈락"으로 바뀌어 마치 사유가 달라진 것처럼 보임 —
                # 신민용 지적).
                _age_dropped = True
            else:
                # [버그 수정 — 근본 원인] 대륙컵은 예선 자체가 없어서(제도상
                # 폐지됨), committed(국적 확정) 선수는 지금까지 "그 나라가
                # 대회 본선에 나가기만 하면" 개인 컨디션(OVR/나이)과 완전히
                # 무관하게 무조건 발탁(my_sel=1)됐다. 월드컵은 예선 단계
                # (_create_qual_tournament)에서 _check_selection이 한 번은
                # 걸러주지만, 대륙컵은 그 관문 자체가 없어서 한 번 국가를
                # 확정하면 이후로는 나이 먹어 기량이 떨어져도 평생 대표팀에
                # 뽑히는 것처럼 보였다(신민용 지적). choose_national_team이
                # 선택 확정 시 쓰는 것과 같은 판정 함수로 그 시점 실제
                # 기량을 재검증한다 — 월드컵/유로는 예선 통과로 이미
                # 검증됐으니(재판정하면 오히려 예선 이후 짧은 폼 기복에
                # 흔들릴 수 있어) 그대로 둔다.
                if (not has_qualifying) and not _check_selection(
                        p, nat_info.get(committed, {}).get("grade", "F"),
                        country=committed,
                        continent=nat_info.get(committed, {}).get("continent", "")):
                    my_sel = 2
                    _age_dropped = True
                else:
                    # [2026-08 신설, 신민용 요청: "22살 이후 국대 결정한 후엔
                    # 본선도 자동으로 치뤄지는데, 이것도 발탁 거절 형태로
                    # 뜨게 해달라"] 예전엔 committed 확정 이후로는 여기서
                    # 곧바로 my_sel=1로 확정해버려서, 미고정 시절(선택창이
                    # 뜨던 시절)과 달리 그 뒤로는 매 대회 소집을 거부할
                    # 기회가 영영 사라졌다. 미고정 케이스(my_sel=3)와 동일한
                    # 발탁창 경로로 보내되 cand_nats를 내 나라 하나만 담아
                    # 넘긴다 — choose_national_team/decline_national_team이
                    # 후보 1개짜리도 그대로 처리하므로(위 "🌍 {나라} 대표팀에서
                    # 발탁을 제안합니다" 단일 후보 로그 분기 참고) 새 로직 없이
                    # 기존 발탁/거절 인프라를 그대로 재사용한다.
                    my_nat = ""
                    my_sel = 3
                    cand_nats = [committed]
        else:
            my_sel = 2
    elif pledged and pledged in cont_nats:
        # [월드컵 예선 연계] 예선에서 pledge한 나라가 이 월드컵 후보군에 있음.
        if pledged in qualified_nats:
            # [2026-08 신설, 신민용 요청: 위와 동일 이유] pledge 확정 자동
            # 출전도 발탁창(my_sel=3)을 통해 수락/거절을 선택할 수 있게 한다.
            my_nat = ""
            my_sel = 3
            cand_nats = [pledged]
        else:
            my_sel = 2   # pledge한 나라가 본선 진출 실패(예선 탈락) → 출전 없음
    else:
        # 미고정 + pledge 없음.
        #   [월드컵/유로] 같은 해 예선(wc_qual/cont_qual)이 있었는데 그
        #                 결과가 없다 = 예선 미선발/탈락 → 본선 출전 불가.
        #   [일반 대륙컵] 예선 자체가 없으므로 무조건 발탁창을 띄운다.
        _had_qual = False
        if has_qualifying:
            try:
                _cc = get_conn()
                # [2026-07 버그수정, 신민용 리포트: "예선 탈락했는데 국제대회때
                # 한번 더 국대 나가실래요가 뜬다"] 예선·본선이 이제 '같은 해'
                # (year)에 진행되도록 재설계됐는데(start_qualifying_if_needed
                # 참고), 이 조회는 예선이 전년도였던 옛 구조 그대로 year-1을
                # 찾고 있었다 — 실제 wc_qual 레코드는 항상 같은 year에 저장돼
                # year-1 조회는 늘 빈 결과라 _had_wc_qual이 항상 False였다.
                # 그 결과 "예선이 아예 없었던 해"와 동일하게 취급돼, 예선에서
                # 떨어진 선수에게도 무조건(자격 재검증 없이) 발탁창이 떴다.
                # [2026-08 버그수정, 신민용 리포트: "유로는 예선 통과해도
                # 본선에서 탈락한다"] kind='wc_qual' 고정이라 유로의
                # cont_qual 예선 기록은 못 찾았다 — qual_kind로 구분.
                _qr = _cc.execute(
                    """SELECT 1 FROM intl_tournaments
                       WHERE year=? AND kind=? LIMIT 1""",
                    (_qual_year, qual_kind)).fetchone()
                _cc.close()
                _had_qual = bool(_qr)
            except Exception:
                pass

        cand_nats = [n for n in cont_nats if n]
        if has_qualifying and _had_qual:
            # 같은 해 예선이 있었음 → 예선에서 내 처리 결과 확인
            # my_selected=0(미선발)/2(예선탈락·미참가) → 본선 발탁창 없음
            # my_selected=1(예선출전확정) + pledge → 본선 발탁창 제시
            # [2026-07 버그수정] 위 _had_wc_qual과 동일한 이유로 year-1을
            # year로 수정 — wc_qual 레코드는 항상 같은 year에 있다.
            _qual_results = []
            try:
                _qc = get_conn()
                _qual_results = [dict(r) for r in _qc.execute(
                    "SELECT my_selected, my_nat FROM intl_tournaments"
                    " WHERE year=? AND kind=?",
                    (_qual_year, qual_kind)).fetchall()]
                _qc.close()
            except Exception:
                pass
            # 예선에서 선발 확정(my_selected=1)된 대회가 하나라도 있고
            # 그 나라가 본선에도 진출했으면 발탁창 제시 — 단, 후보가 하나뿐이면
            # (아직 국적이 안 고정된 선수라도 예선 단계에서 이미 그 나라 하나로만
            # 뛰어서 실질적으로 고를 게 없다) [2026-08 버그수정, 신민용 리포트:
            # "2002년 월드컵 예선에서 이미 그 나라로 뛰겠다고 선택해서 뛰었는데,
            # 같은 2002년 월드컵 본선 시작 직전에 똑같은 걸 또 물어본다"] 실제로
            # 선택할 게 없는데도(후보 1개) 매번 다시 팝업이 떠서 불필요한 반복
            # 이었다 — 후보가 2개 이상(진짜 복수국적 갈등)일 때만 재확인 발탁창을
            # 띄우고, 후보가 1개면 예선 선택을 그대로 이어받아 자동으로 확정한다.
            _qual_passed_nats = [
                r["my_nat"] for r in _qual_results
                if r["my_selected"] == 1 and r["my_nat"] in entry_names
            ]
            if len(_qual_passed_nats) == 1:
                my_sel = 1
                my_nat = _qual_passed_nats[0]
                cand_nats = []
            elif _qual_passed_nats:
                my_sel = 3
                cand_nats = _qual_passed_nats
            else:
                # 예선 미선발/탈락/미참가 → 본선 발탁창 없음
                my_sel = 2
                cand_nats = []
        elif cand_nats:
            # [2026-07 신설, 신민용 요청: "16세에 대륙컵 발탁창이 뜨는데
            # 이건 좀 비현실적이지 않나"] 대회 자체(전 세계 다른 나라들의
            # 대륙컵 진행)는 그대로 두고, 내가 후보로 뽑힐 수 있는 최소
            # 나이만 따로 제한한다 — 미달이면 그냥 "이 대회에 낄 수 있는
            # 후보가 없음(my_sel=2)"과 동일하게 처리해 발탁창 자체가 안 뜬다.
            from constants import MIN_INTL_CALLUP_AGE
            if p.get("age", 0) < MIN_INTL_CALLUP_AGE:
                my_sel = 2
                cand_nats = []
            else:
                my_sel = 3   # 발탁창 제시
        else:
            my_sel = 2   # 이 대회에 낄 수 있는 보유 국적 없음

    conn = get_conn()
    c = conn.cursor()
    # [2026-09 버그수정, 신민용 리포트: "AFCON 우승한 세네갈 선수가 발롱도르
    # 트로피 점수 0점" — 원인: 이 INSERT에 continent 컬럼이 아예 빠져 있어서
    # kind='continent' 대륙컵(유로/코파아메리카/아시안컵/AFCON) 전부 스키마
    # 기본값('')으로 저장됨. _get_player_intl_bonus/_get_nationality_major_
    # stage_result가 "continent=?"로 조회하는데 빈 문자열과는 매칭이 안 돼서
    # 4개 연맹(유럽 포함) 전체의 대륙컵 우승 보너스가 조용히 0으로 새고 있었음.
    # my_continent는 함수 인자로 이미 들어와 있으므로 그대로 저장만 하면 됨
    # (region 대회는 호출부에서 my_continent=None으로 넘어와 NULL 저장되는데,
    # kind='region'은 애초에 저 두 함수가 조회 대상으로 삼지 않아 무해함).
    c.execute("""INSERT INTO intl_tournaments(year, kind, name, status, my_selected, my_nat, cand_nats, continent)
                 VALUES(?,?,?,?,?,?,?,?)""",
              (year, kind, name, "group", _mil_block_sel(my_sel), my_nat, ",".join(cand_nats), my_continent))
    tid = c.lastrowid

    # 포트 추첨: 전력순 4개 포트 → 조마다 포트별 1팀
    # [2026-08 신설] region 모드는 조 인원이 3~4명으로 들쭉날쭉해서(예:
    # CECAFA 5조[4,4,4,3,3]) 4팀 고정 포트 방식이 안 맞는다 — 대신 OVR
    # 내림차순으로 정렬한 뒤 조를 순환하며 채우는 방식(라운드마다 그룹
    # 0→1→2...로 한 바퀴, 자리가 찬 조는 건너뜀)으로 강팀이 고르게
    # 분산되게 한다. group_sizes 합계 == len(entries)라 무조건 다 채워짐.
    entries.sort(key=lambda e: e["ovr"], reverse=True)
    groups = {g: [] for g in _GROUP_LABELS[:n_groups]}
    if kind == "region" and group_sizes:
        labels = _GROUP_LABELS[:n_groups]
        caps = list(group_sizes)
        gi = 0
        for e in entries:
            while caps[gi % n_groups] <= 0:
                gi += 1
            slot = gi % n_groups
            g = labels[slot]
            groups[g].append(e)
            caps[slot] -= 1
            gi += 1
            pot = len(groups[g])  # 그 조 안에서 몇 번째로 들어왔는지(포트 대용 표시값)
            c.execute("""INSERT INTO intl_entries
                         (tournament_id, country, flag, grade, ovr, grp, pot, alive)
                         VALUES(?,?,?,?,?,?,?,1)""",
                      (tid, e["name"], e["flag"], e["grade"], e["ovr"], g, pot))
    else:
        pot_size = len(entries) // 4
        for pot in range(4):
            pool = entries[pot * pot_size:(pot + 1) * pot_size]
            random.shuffle(pool)
            for gi, e in enumerate(pool):
                g = _GROUP_LABELS[gi]
                groups[g].append(e)
                c.execute("""INSERT INTO intl_entries
                             (tournament_id, country, flag, grade, ovr, grp, pot, alive)
                             VALUES(?,?,?,?,?,?,?,1)""",
                          (tid, e["name"], e["flag"], e["grade"], e["ovr"], g, pot + 1))

    # 조별리그 일정 (18~20주 앵커 → 이 시점부터 실제 day도 함께 배정)
    w0 = INTL_GROUP_WEEKS[0]
    # [Phase 2] 32/48개국 체제 판별은 위에서 n_groups 정할 때 쓴 것과 동일한
    # 기준(year >= WC_EXPAND_YEAR)을 그대로 재사용.
    # [2026-08 신설] region은 TOURNAMENT_SCHEDULE_RULES에 등록된 체제가
    # 아니라 get_stage_rule이 항상 None을 반환 → day는 NULL로 남고 week만
    # 배정된다(기존에도 "잠정치 미확정 체제"에 이미 있던 안전한 폴백 경로,
    # 새 코드 아님).
    tournament_type = (WC_SCHEDULE_KEY_BY_TIER[wc_tier(year)]
                        if is_wc else ("region" if kind == "region" else "continental"))
    tournament_start_day = week_to_day(w0)
    if nations:
        # [2026-10 4단계] 네이션스 본선 — 후반기 A매치 기간 3번(212~268일)
        from constants import NATIONS_QUAL_ROUND_DAYS
        tournament_type = "nations_finals"
        tournament_start_day = NATIONS_QUAL_ROUND_DAYS[0]
        w0 = day_to_week(tournament_start_day)
    if my_nat:
        _my_match_nats = {my_nat}
    elif my_sel == 3:
        _my_match_nats = set(cand_nats)
    else:
        # my_sel==2: 출전 없음 → 내 경기 없음 (기존엔 cont_nats 전체가 들어가던 버그)
        _my_match_nats = set()
    # [2026-08 신설] region 모드는 조마다 인원(3~4명)이 달라서 라운드별
    # 대진(pairs)도 조마다 따로 계산해야 한다 — _GROUP_ROUNDS 하나를
    # 전체 조가 공유하던 기존 방식 대신, 조별로 _round_robin_pairs(그
    # 조 인원)를 미리 구해두고 라운드 인덱스로 조회한다. 4팀 조는
    # _round_robin_pairs(4) == _GROUP_ROUNDS라 기존 대륙컵/월드컵 경로는
    # 값 그대로 100% 동일하게 동작(회귀 없음).
    _group_round_pairs = {g: _round_robin_pairs(len(members)) for g, members in groups.items()}
    _max_rounds = max((len(rp) for rp in _group_round_pairs.values()), default=0) \
        if kind == "region" else len(_GROUP_ROUNDS)
    for rd in range(_max_rounds):
        # [2026-07 버그 수정, DB로 실제 확인] wk = w0 + rd(라운드 인덱스로
        # 대충 계산)는 day_list가 4일 capacity 기준으로 분산 배정되는 것과
        # 안 맞았다 — 한 라운드(4일)가 실제 캘린더 week 경계(7일 단위)와
        # 어긋나서, day는 맞는데 week 컬럼이 틀린 행이 생겼다(실제 재현:
        # day313은 진짜 45주인데 저장은 46주로 찍힘 → get_my_match가
        # week=45로 조회하면 이 행을 영원히 못 찾음). day가 먼저 정해지면
        # week는 항상 그 day로부터 역산한다(day_to_week) — 아래서 매치별로
        # 처리.
        # [Phase 2, 중요] 이 라운드에 속한 모든 (조, 매치) 쌍을 먼저 한 줄로
        # 펼친 다음 day 리스트를 1:1로 대응시킨다 — 라운드 하나에 day 값
        # 하나만 주면 daily_match_capacity가 무시되고 "day라는 이름의
        # week"밖에 안 나온다(실제로 이 실수를 했다가 지적받고 고침).
        round_matches = [(g, hi, ai) for g in groups
                          for rp in [_group_round_pairs[g]] if rd < len(rp)
                          for hi, ai in rp[rd]]
        rule = get_stage_rule(tournament_type, "group", rd + 1)
        if rule:
            round_start_day = stage_round_start_day(
                tournament_type, "group", rd + 1, tournament_start_day)
            day_list = assign_match_days(round_start_day, len(round_matches), rule["cap"])
        else:
            # tournament_schedule_rules에 없는 체제(잠정치 미확정 등)는
            # day를 NULL로 남긴다 — week 기반 진행에는 영향 없음.
            day_list = [None] * len(round_matches)
        for (g, hi, ai), day_val in zip(round_matches, day_list):
            members = groups[g]
            home, away = members[hi], members[ai]
            is_my = 1 if (home["name"] in _my_match_nats or away["name"] in _my_match_nats) else 0
            wk = day_to_week(day_val) if day_val is not None else (w0 + rd)
            c.execute("""INSERT INTO intl_matches
                         (tournament_id, stage, grp, week, day, home, away,
                          home_score, away_score, is_my, slot)
                         VALUES(?,?,?,?,?,?,?,-1,-1,?,0)""",
                      (tid, "group", g, wk, day_val, home["name"], away["name"], is_my))

    # [2026-07 신설] 그룹리그가 끝나기도 전에, 이후 전체 토너먼트의 '빈
    # 대진'을 미리 만들어둔다 — 자세한 이유는 _precreate_ko_shell 참고.
    _precreate_ko_shell(conn, c, tid, tournament_type, tournament_start_day)

    conn.commit()
    conn.close()

    # [2026-09 신설 — 감독 시스템 ③-d] 참가국의 전력·목표를 여기서 굳힌다.
    # 이 지점이어야 하는 이유: intl_entries가 전부 들어갔고 경기는 하나도
    # 치르지 않은 시점이다(모든 match가 home_score=-1). 신민용 강조:
    # "목표는 대회 시작 전에 고정. 대회 도중 선수 OVR이 변했다고 목표까지
    # 바뀌면 이상해짐." fix_national_objectives는 멱등이라 재호출해도 안전.
    try:
        from manager import national_manager as _natmgr
        _natmgr.fix_national_objectives(tid)
    except Exception as _e:      # 대표팀 감독 표가 없는 구세이브 등
        add_log(f"[경고] 대표팀 목표 산정 건너뜀({_e})", "sep")

    # ── 로그 ──
    # [2026-10 4단계] 네이션스 본선은 30주(생성 주)에 개막 로그를 남긴다.
    from constants import NATIONS_CREATE_WEEK as _NCW
    _lw = _NCW if nations else INTL_CALLUP_WEEK
    add_log("─" * 44, "sep")
    add_log(f"🌍 {year}년 {name} 개막!  본선 {len(entries)}개국", "event", year, _lw)

    if my_sel == 3:
        nat_list = " / ".join(cand_nats)
        if len(cand_nats) == 1:
            add_log(f"   🌍 {nat_list} 대표팀에서 발탁을 제안합니다! 출전 여부를 선택하세요",
                    "event", year, _lw)
        else:
            add_log(f"   🌍 여러 나라가 당신을 원합니다! {nat_list} 중 대표팀을 선택하세요",
                    "event", year, _lw)
    elif my_nat:
        _grow = _country_flag(my_nat)
        try:
            my_g = next(g for g, ms in groups.items() if any(m["name"] == my_nat for m in ms))
            mates = [f"{m['flag']}{m['name']}" for m in groups[my_g] if m["name"] != my_nat]
            add_log(f"   {_grow}{my_nat} {my_g}조 편성  (vs {', '.join(mates)})",
                    "event", year, _lw)
        except StopIteration:
            pass
        if my_sel == 1:
            _grp_txt = (f"후반기 A매치 기간({w0}~{w0 + 2}주)" if nations else f"조별리그 {w0}~{w0+2}주차")
            add_log(f"   📣 국가대표 소집! {_grp_txt}", "event", year, _lw)
        else:
            add_log("   📋 국가대표 미선발... 대표팀 경기를 지켜봅니다", "event", year, _lw)
            _save_trophy(year, my_nat, name, "국가대표 미선발")
    else:
        # my_sel==2
        #   committed가 이 대회 대륙이고 예선 탈락한 경우만 기록.
        #   (committed가 타 대륙이라 이 대회와 무관하면 아무 기록도 남기지 않는다.)
        # [버그 수정] 팀은 본선에 나갔는데 개인 재판정(_age_dropped)에서
        # 떨어진 경우까지 "예선 탈락"으로 뭉뚱그리면 사실과 다른 메시지가
        # 된다 — 나이/기량 저하로 못 뽑힌 것과 국가가 본선에 못 간 것은
        # 다른 사실이므로 구분해서 기록한다.
        if committed and committed in cont_nats:
            if _age_dropped:
                add_log(f"   📋 {committed} 대표팀 미선발 (기량 저하) — 이번 대회 출전 없음",
                        "event", year, _lw)
                _save_trophy(year, committed, name, "국가대표 미선발")
            else:
                add_log(f"   📋 {committed} 예선 탈락 — 이번 대회 출전 없음", "event", year, _lw)
                _save_trophy(year, committed, name, "예선 탈락")

def _country_flag(name):
    """국가 국기 조회 (없으면 빈 문자열)."""
    conn = get_conn()
    r = conn.execute("SELECT flag FROM countries WHERE name=?", (name,)).fetchone()
    conn.close()
    return r["flag"] if r else ""


def _vet_bonus(age):
    """베테랑 가산점: 노련함 프리미엄. 최대 +5. (절대 하한은 별도 보장)"""
    if age >= 36:
        return 5
    if age >= 33:
        return 4
    if age >= 30:
        return 2
    return 0


def _intl_form_raw(pos, goals, assists, rating, cs=0):
    """[2026-07 신설] 국가대표 선발 전용 '순수 폼' 점수 — 개인상의
    _position_award_score와 같은 포지션별 가중치를 쓰되 ovr*0.3 항은 뺀다.
    최종 선발점수에서 OVR을 이미 45%로 따로 반영하니, 폼 안에 또 섞이면
    이중 반영이 된다(신민용 지적)."""
    if pos in GK_POS:
        return cs * 3.0 + rating * 8.0
    if pos in DF_POS:
        return goals * 1.0 + assists * 1.5 + rating * 7.0
    if pos in MF_POS:
        return goals * 1.5 + assists * 2.0 + rating * 6.0
    return goals * 2.0 + assists * 1.0 + rating * 5.0  # FW/기타


def _normalize_form(raw_by_id, my_id, my_raw):
    """그 포지션 그룹 후보 전원의 raw 폼 점수를 상대 정규화(최고=100,
    최저=40)한다 — 시대·리그 수준이 달라도(1960년대 vs 2020년대) 항상
    같은 스케일로 비교 가능하게. 후보가 나 하나뿐이면 70(평균) 취급."""
    all_raw = list(raw_by_id.values()) + [my_raw]
    mx, mn = max(all_raw), min(all_raw)
    if mx == mn:
        return {k: 70.0 for k in raw_by_id}, 70.0
    def _norm(v):
        return 40.0 + (v - mn) / (mx - mn) * 60.0
    return {k: _norm(v) for k, v in raw_by_id.items()}, _norm(my_raw)


def _intl_tier_penalty(tier):
    """[2026-07 신설, 신민용 지적: "K2/K3에서만 뛴 선수가 국가대표 주전
    경쟁을 하는 건 비현실적 — 선발 로직이 지금 뛰는 리그 등급(1부인지
    하위리그인지)을 아예 안 본다"] OVR·폼만으로 선발을 정하면, 하위리그
    에서도 OVR/폼 수치만 맞으면 1부 경험이 전무해도 상위 대표팀 경쟁에서
    이길 수 있다 — 실제로는 "지금 어느 무대에서 검증되고 있는지"가 대표팀
    선발에 크게 작용한다(스카우트 노출·코칭 수준·경기 강도 차이). 모든
    나라·포지션에 공통 적용되는 완만한 페널티를 선발점수에 추가한다 —
    1부는 무페널티, 부수가 내려갈수록 커진다. 절대 문턱(하위리그는 무조건
    탈락)은 아니라서, 정말 압도적인 폼/OVR을 가진 '깜짝 발탁'은 여전히
    가능하다(실제 축구에도 드물게 있는 사례) — 다만 그 정도로 확실하게
    나아야 한다는 문턱만 높였다.
    """
    t = tier or 1
    if t <= 1:
        return 0.0
    return {2: -4.0, 3: -9.0, 4: -15.0}.get(t, -18.0)


# [2026-11-15 채택, 신민용 확정 — 국대 선발 M1(리그 역전 탈락) 해결] 부수 감점 면제.
# 조사: 기존 선발의 M1(더 높은 OVR·같거나 높은 역할·리그 파워 +30 이상인데 탈락) 쌍의 77%가 부수 감점 때문이었다 —
# 부수 감점은 리그 강도와 무관하게 부수 번호만 보고 깎아서, 자국 1부보다 훨씬 강한 해외 하위리그(예: 잉글랜드 2부)
# 핵심 선수도 약한 자국 1부 선수에게 밀렸다. 자국 1부보다 리그 파워가 30 이상 높은 리그의 핵심·주전만 부수 감점을
# 0으로 한다(로테이션 이하·파워 없음은 그대로). 정적 비교(5개 스냅샷)·1시즌·10시즌×2시드 검증 통과
# (M1 34~36%, 약한 하위리그 발탁 비율 오히려 감소, 리그 쏠림·출전 기회·발롱 분포 허용 범위 안).
_TIER_EXEMPT_MARGIN = 30.0
_TIER_EXEMPT_ROLES = ("핵심", "주전")
_intl_lp_cache: dict = {"year": None, "lid": {}, "power": {}}


def _intl_league_power_tables(year=None):
    """(나라, 부수) -> 리그 id, 리그 id -> 리그 파워. 리그 파워 = league_power 표에서 (올해−1) 이하 가장 최근
    연도 값, 없으면 league_power_initial의 가장 최근 값 — M1 측정과 같은 출처. 연도가 바뀔 때만 다시 읽는다."""
    if year is None:
        try:
            from game_engine import get_state
            year = (get_state() or {}).get("current_year")
        except Exception:
            year = None
    if year is None:
        return {}, {}
    if _intl_lp_cache["year"] == year:
        return _intl_lp_cache["lid"], _intl_lp_cache["power"]
    lid, power = {}, {}
    conn = get_conn()
    try:
        for r in conn.execute("SELECT l.id, cn.name, l.tier FROM leagues l JOIN countries cn ON cn.id = l.country_id"):
            lid[(r[1], r[2] or 1)] = r[0]
        try:
            _py = conn.execute("SELECT MAX(year) FROM league_power WHERE year <= ?", (int(year) - 1,)).fetchone()[0]
            if _py is not None:
                power = dict(conn.execute("SELECT league_id, power FROM league_power WHERE year=?", (_py,)).fetchall())
        except Exception:
            power = {}
        if not power:
            try:
                _py = conn.execute("SELECT MAX(year) FROM league_power_initial").fetchone()[0]
                if _py is not None:
                    power = dict(conn.execute("SELECT league_id, power FROM league_power_initial WHERE year=?",
                                              (_py,)).fetchall())
            except Exception:
                power = {}
    finally:
        conn.close()
    _intl_lp_cache.update(year=year, lid=lid, power=power)
    return lid, power


def _intl_league_power(country, tier=1):
    lid, power = _intl_league_power_tables()
    k = lid.get((country, tier or 1))
    return power.get(k) if k is not None else None


def _intl_tier_penalty_for(cand, metrics, nat):
    """부수 감점 — 소속 리그가 2부 이하이고, 역할이 핵심·주전이고, 소속 리그 파워가 자국(nat = 지금 선발 중인 대표팀의
    나라 — 선수 개인 국적이 아님) 1부 파워 + 30 이상이면 0(면제). 둘 중 하나라도 리그 파워가 없으면 면제하지 않는다. 그 밖은 _intl_tier_penalty 그대로."""
    pen = _intl_tier_penalty(cand.get("club_tier"))
    if pen == 0.0 or not nat:
        return pen
    if ((metrics or {}).get("role") or "") not in _TIER_EXEMPT_ROLES:
        return pen
    p_club = _intl_league_power(cand.get("club_country"), cand.get("club_tier"))
    p_home = _intl_league_power(nat, 1)
    if p_club is None or p_home is None:
        return pen
    return 0.0 if p_club >= p_home + _TIER_EXEMPT_MARGIN else pen


# [2026-09 재설계, 신민용 확정: "나이 가중치를 넣을 이유가 거의 없다 —
# 국대 선발 점수는 OVR + 폼 보정 + 경험 보너스 + 리그 보정으로 끝내고,
# 모르는 정보는 0으로 두고 있는 정보만 가산한다"]
# 예전 구조는 (OVR, 폼, 경험)을 나이별 가중치(합계 1.0, 18세 OVR 80% →
# 33세 OVR 42%)로 섞었다. 그런데 경험 점수는 대표팀 출전이 없으면 0이라,
# 나이가 많을수록 경험 비중만큼 점수가 그대로 날아갔다 — 게임 시작
# 시점(전원 출전 0)엔 사실상 "나이 벌점"이었다(실측: 폼 동일일 때 21세
# OVR92=83.0점, 19세 OVR85=79.2점, 27세 OVR98=75.5점, 29세 OVR95=69.5점
# — 신민용 리포트 "프랑스 RB 98/95를 두고 92를 뽑는다"의 원인). 뽑힌 어린
# 선수만 출전이 쌓이니 해가 갈수록 굳어지는 구조이기도 했다.
# 이제 나이는 선발 점수에 전혀 안 들어간다(노화에 따른 OVR 하락은 이미
# peak_ovr 노화 곡선이 OVR 자체에 반영하므로 따로 넣을 필요가 없다).
# OVR이 기본 서열이고, 아래 두 보정은 OVR 차이가 몇 점 이내일 때만
# 순위를 뒤집을 수 있는 크기로 제한한다.
_INTL_FORM_ADJ_MAX = 3.0        # 폼 보정 ±3
_INTL_FORM_ADJ_PER_SD = 1.5     # 포지션 평균 대비 1표준편차당 +1.5 (2SD에서 상한)
_INTL_FORM_MIN_POOL = 8         # 같은 포지션 비교 표본이 이보다 적으면 폼 보정 0
_INTL_FORM_SD_FLOOR = 0.03      # 표본 분산이 비정상적으로 작을 때 z 폭주 방지
_INTL_EXP_BONUS_MAX = 2.0       # 경험 보너스 0 ~ +2


def _intl_experience_score(appearances, cap=50):
    """대표팀 통산 출전(appearances, 전 대회 합산)을 sqrt 포화곡선으로
    0~100 정규화 — [2026-09 신설, 신민용 리포트: "34세 국대 110경기와
    25세 국대 12경기를 그대로 점수화하면 노장에게 너무 강한 보너스가
    붙는다 / 100회는 60회와 거의 차이 없어야 한다"] cap(기본 50경기)
    이상은 전부 sqrt(cap)로 동일 취급 — cap을 넘는 순간 60경기든
    100경기든 정확히 같은 점수가 되어 "그 이상은 더 안 유리해지는"
    요구를 그대로 만족한다."""
    capped = min(max(appearances or 0, 0), cap)
    return 100.0 * math.sqrt(capped) / math.sqrt(cap)


def intl_squad_selection_score(ovr, tier, form_adj, appearances):
    """[구버전 — v3 이전 호환용] OVR + 폼 보정(±3) + 경험 보너스(0~+2) +
    리그 보정. 실제 선발은 이제 intl_selection_score_v3가 담당한다(아래
    "국가대표 선발 v3" 섹션 참고) — 이 함수는 v3가 필요한 기록 데이터가
    아예 없는 경로(구세이브 등)의 폴백으로만 남는다."""
    exp_bonus = _intl_experience_score(appearances) / 100.0 * _INTL_EXP_BONUS_MAX
    return (ovr or 0) + (form_adj or 0.0) + exp_bonus + _intl_tier_penalty(tier)


# ═══════════════════════════════════════════════════════════════════
# 국가대표 선발 v3 — 다요소 선발점수
# ═══════════════════════════════════════════════════════════════════
# [2026-09 재설계, 신민용 확정 요구사항 원문]
#   "하위팀 에이스 vs 상위팀 괜찮은 선수 — 소속팀 순위보다 선수 개인
#    경기력을 우선 평가.
#    개인 경기력(가장 중요): 출전시간 / 선발 비율 / 공격·수비 기록 /
#      경기 평점 / 최근 폼
#    팀 내 역할: 에이스·핵심주전·일반주전·로테이션
#    소속팀 수준: 리그 수준 / 팀 전력 / 팀 순위 — 단, 가산점·보정 요소로만
#    상대 수준: 강팀 상대 경기력까지 고려, 약팀에서 스탯만 쌓은 선수의
#      과대평가 방지
#    국대 적합성: 포지션 필요성 / 전술 적합성 / 멀티 포지션 능력"
#
# ── v2(직전)가 왜 이 요구를 못 만족했나: 실측 ────────────────────
# v2 점수 = OVR + 폼(±3) + 경험(0~+2) + 부수페널티. 즉 사실상 OVR 순위다.
# 2시즌 진행한 실제 세계(26.9만 명)에서 대한민국 후보 상위를 뽑아보면:
#     OVR 79 CM  역할 대기   9경기  1골 1도움 → 선발점수 80.35 (뽑힘)
#     OVR 76 CM  역할 전력외 6경기  0골 0도움 → 77.82 (뽑힘)
#     OVR 74 ST  역할 핵심  40경기 15골 3도움 → 76.88 (탈락권)
#     OVR 75 CM  역할 핵심  41경기  3골 9도움 → 76.44 (탈락권)
# 브라질도 같다(OVR 92 RW 대기 9경기 94.36 > OVR 91 ST 주전 31경기 16골
# 94.00). 즉 "상위팀 벤치"가 "하위팀 에이스"를 항상 이기는 구조였다 —
# 신민용이 지적한 바로 그 증상이다.
#
# ── 이 엔진에 실제로 존재하는 데이터(설계 전 확인) ────────────────
# AI 선수의 시즌 기록은 hist.ai_player_season_stats(matches/goals/assists/
# rating/clean_sheets/saves/goals_conceded) + hist.ai_player_position_
# history(position, role)에 남는다. 2026-09에 역할 기반 출전 배분
# (ai_lifecycle._ROLE_PLAY_RATIO)이 들어가면서 **출전수라는 축이 처음으로
# 실제로 생겼다** — 2시즌 실측 평균 출전: 핵심 31.8 / 주전 28.3 /
# 로테이션 19.1 / 대기 9.9 / 유망주 5.0 / 전력외 3.2경기. 그 전까지는
# 전원이 팀 경기수를 그대로 받아서(26~49경기, 0경기 0명) 출전 기반
# 판정이 아무 일도 못 했다(ai_lifecycle의 같은 주석 참고).
#
# 반면 **"경기 평점"은 독립적인 축이 아니다**: AI 평점은 실제 경기 결과가
# 아니라 `6.0 + (시즌OVR-60)/35 + 골×0.02 + 도움×0.015`로 만들어진다
# (_intl_form_adjustments 주석의 실측). 그래서 평점을 따로 한 축으로
# 더하면 OVR과 골·도움을 두 번 세는 것이 된다 — v3는 평점을 직접 쓰지
# 않고, 그 대신 평점의 원재료인 골·도움을 "출전당 생산성"으로 쓴다
# (요구사항의 "공격/수비 기록"·"경기 평점" 두 항목이 이 엔진에서는 같은
# 정보라는 뜻).
#
# ── v3 점수 구조 ────────────────────────────────────────────────
# 기준선은 그대로 OVR이다(신민용 리포트 "프랑스 국대에 98~96 다 안 뽑히고
# 95가 뽑힌다"의 재발 방지 — 기본 기량 서열은 유지돼야 한다). 그 위에
# "개인 경기력" 계열 보정을 v2의 ±3보다 훨씬 크게(최대 −17 ~ +8) 얹어서,
# 거의 안 뛰는 선수는 실제로 밀려나고 하위팀 에이스는 실제로 올라오게
# 한다. 소속팀 수준 계열은 신민용 지시대로 **가산(양수) 전용**이다 —
# 하위팀 소속이라는 이유로 깎지 않는다(부수 페널티만 예외적으로 유지:
# 2부 이하는 "무대 검증 자체가 안 된 것"이라는 기존 합의).
#
#   점수 = OVR                             ← 기준선(리그 수준이 이미 내장돼 있음)
#        + 출전 보정      (−12.0 ~ +1.5)   출전률(=출전수/팀 최다출전)
#        + 역할 보정      ( −2.0 ~ +1.0)   핵심/주전/로테이션/대기/전력외
#        + 생산성 보정    ( −2.0 ~ +2.0)   출전당 골·도움(GK는 무실점·선방),
#                                          포지션 내 z점수, 리그 순위로 할인
#        + 최근 폼 보정   ( −1.5 ~ +1.5)   직전 시즌 대비 생산성 변화
#        + 강한상대 보정  (  0.0 ~ +2.5)   대륙대항전(챔스/유로파/컨퍼런스)
#        + 경험 보너스    (  0.0 ~ +2.0)   대표팀 통산 출전(기존 그대로)
#        + 멀티포지션     (  0.0 ~ +0.8)   여러 포지션군 소화 가능
#        + 부수 보정      (−18.0 ~  0.0)   _intl_tier_penalty(기존 그대로)
#   ※ 리그 수준은 가산 항목이 아니다 — 아래 "리그 수준을 어떻게 쓸 것인가"
#     주석 참고(OVR 이중계산 방지).
#   × 포지션 적합도(INTL_GROUP_FIT) — 호출부가 곱한다(기존 구조 유지)
#
# 데이터가 없는 항목은 정확히 0이다 — 기록이 아직 없는 신인·구세이브·
# 게임 첫 시즌은 v2(=OVR 서열)와 거의 같게 동작한다.
# [2026-09 3차 조정, 신민용 지적: "전력외라도 EPL 리그에서 뛴다는 건
# 경쟁력이 최소한 있다는 건데, 베트남 리그 영웅은 EPL 2부도 못 밟는다 —
# 무조건 베트남 리그 에이스가 EPL보다 약하다"] 출전 감점이 너무 강해서
# 리그·OVR의 기본 서열을 비정상적으로 뒤집고 있었다.
# 실측(상위 60개국 전수, "더 높은 OVR + 더 강한 리그인데 탈락"한 역전 사례):
#     이전(-12/-2): 378건, 중앙 3점, p90 7점, 최대 15점, 10점+ 역전 17건
#       최악 사례 — 헝가리 CB: OVR73 국내핵심 뽑힘 ← OVR88 독일1부 전력외 탈락
#     이후(아래 값): 335건, 중앙 2점, p90 6점, 최대 12점, 10점+ 역전 4건
# 감점 폭을 0.8배로 줄이고(역할 감점은 0.9배), 아래 _INTL_SEL_BENCH_RELIEF로
# "강한 리그에서 못 뛰는 것"을 "약한 리그에서 못 뛰는 것"보다 덜 깎는다.
# 원래 이 시스템을 만든 계기(대한민국 OVR79 대기 9경기 > OVR74 핵심 40경기
# 15골)는 그대로 해결된 상태로 유지된다(실측 마진 +4.06).
_INTL_SEL_PLAY_ANCHORS = [   # (출전률, 보정) — 사이는 선형보간
    (0.00, -9.6), (0.25, -5.6), (0.45, -2.4), (0.60, 0.0), (0.80, 1.0), (1.00, 1.5),
]
# 출전·역할 감점(음수일 때만)을 리그 강도로 완화하는 비율.
# 감점 배수 = 1 - _INTL_SEL_BENCH_RELIEF × 리그강도
#   잉글랜드 1부(1.000) → 0.65배 / K리그(0.663) → 0.77배 / 베트남(0.466) → 0.84배
# 근거(신민용): 강한 리그 스쿼드에 들어가 있다는 것 자체가 최소한의 경쟁력
# 증거다 — 같은 "전력외"라도 그 의미가 리그마다 다르다. 가산(양수) 쪽에는
# 적용하지 않는다 — 그건 "실제로 뛰었다"는 사실이라 리그와 무관하게 같은
# 값이어야 하고, 완화를 양쪽에 걸면 강한 리그 주전만 유리해져 "EPL이라는
# 이유만으로 선발"이라는 반대쪽 함정에 빠진다.
_INTL_SEL_BENCH_RELIEF = 0.35
# 역할 — formation_logic.compute_squad_roles가 내는 다섯 값 + 핵심.
# 요구사항의 "에이스/핵심주전/일반주전/로테이션"에 그대로 대응한다.
_INTL_SEL_ROLE_ADJ = {
    "핵심": 1.0, "주전": 0.5, "준주전": 0.25, "로테이션": 0.0,     # [2026-11-16] 준주전 = 주전·로테 중간
    "대기": -0.9, "전력외": -1.8,
    # 유망주는 10대 육성 대상이라 출전이 적은 게 정상 — 출전 보정에서
    # 이미 크게 깎이므로 역할로 또 깎지 않는다(이중 감점 방지).
    "유망주": -0.45,
}
# [2026-09 2차 조정, 신민용 확정] 생산성·폼 상한을 ±3/±2에서 ±2/±1.5로
# 좁혔다. 둘 다 꾸준히 뛰는 선수끼리는 이 두 항목이 사실상 유일한 변별
# 수단이라, ±3+±2(합계 스윙 10점)면 "기록만으로 OVR 8점을 뒤집는" 일이
# 생긴다 — 그러면 OVR이 기준선이라는 원칙(그리고 그 안에 들어 있는 리그
# 수준)이 무너진다. 실측: 잉글1부 로테이션 OVR88 vs K리그 MVP OVR80의
# 점수차가 ±3/±2에서 1.07점(거의 동률)이었는데, ±2/±1.5에서는 2.26점으로
# 벌어진다. 대신 "거의 안 뛰는 선수"를 걸러내는 일은 출전 보정(−12)이
# 계속 담당하므로, EPL 대기 OVR88이 K리그 MVP OVR80에 밀리는 관계는
# 그대로다(그게 바로 의도한 동작).
_INTL_SEL_PROD_MAX = 2.0        # 생산성 보정 ±2
_INTL_SEL_PROD_PER_SD = 1.0     # 포지션 평균 대비 1표준편차당
_INTL_SEL_PROD_MIN_MATCHES = 5  # 이보다 적게 뛰면 생산성 판정 불가(0)
_INTL_SEL_PROD_MIN_POOL = 8     # 같은 포지션 표본이 이보다 적으면 전원 0
_INTL_SEL_PROD_SD_FLOOR = 0.02  # 표본 분산이 비정상적으로 작을 때 z 폭주 방지
_INTL_SEL_FORM_MAX = 1.5        # 최근 폼 보정 ±1.5
_INTL_SEL_BIGGAME_MAX = 2.5     # 강한 상대(대륙대항전) 0 ~ +2.5
_INTL_SEL_STAGE_MAX = 2.0       # 무대(리그 등급) 0 ~ +2
_INTL_SEL_MULTIPOS_MAX = 0.8    # 멀티포지션 0 ~ +0.8
_INTL_SEL_ASSIST_W = 0.7        # 생산성에서 도움의 가중치(골=1.0 기준)
# 포지션별 숏리스트 인원 — 이 나라 그 포지션 OVR 상위 몇 명까지를 선발
# 경쟁(과 지표 조회·z점수 표본)에 넣는가. v2는 (그룹 정원×6, 최소 20)
# 이었는데, v3는 출전 보정이 −12까지 가므로 "OVR은 조금 낮지만 매 경기
# 뛰는 하위팀 에이스"가 실제로 역전할 수 있어야 해서 넓혔다. 그룹 정원과
# 무관한 고정값이어야 하는 이유는 _build_intl_squad_by_group의 성능 주석
# 참고(지표를 나라당 한 번만 계산하려면 대상 목록이 그룹마다 달라지면
# 안 된다). 상한이 있는 이유는 v2와 같다 — 포지션당 수백~수천 명 전원을
# z점수 표본에 넣으면 극단치 하나가 전체 스케일을 왜곡한다.
_INTL_SEL_SHORTLIST_PER_POS = 40
# _intl_candidate_metrics 결과에 포지션별 (생산성 평균, 표준편차)를 함께
# 실어 보낼 때 쓰는 예약 키 — 내 선수를 AI와 같은 척도로 z점수화하려면
# 그 표본 통계가 필요하다(_check_selection 참고).
_INTL_POS_STAT_KEY = "__pos_stat__"

# [2026-10 신설, 신민용 확정 — 13번 ①·② 가안] 소속팀이 바뀐 선수(이적·임대·전역)의 선발 지표.
# 리포트: "군대에서 핵심이었으면 그 리그 핵심으로 본다 — 국대로 뽑힌 시즌엔 K리그 로테였는데 뽑혔다".
# 원인: 시즌 중 선발은 출전률·생산성을 "기록이 남은 가장 최근 시즌"(= 지난 시즌)에서 가져오는데,
#   ① 그 기록이 다른 팀(군팀 등)에서 나온 것이어도 출전률을 그 팀 기준(군팀 최다 출전 대비) 그대로 쓰고,
#      생산성은 지금 소속팀 리그 배율로 해석했다 — 군팀 핵심의 출전·골이 "K리그 핵심"처럼 읽혔다.
#   ② 역할만 이번 시즌 값(오프시즌 끝에 미리 정해 둔 hist.ai_player_position_history의 올해 행)이었다.
# True면 "가장 최근 시즌 기록의 팀 ≠ 지금 소속팀"인 선수만:
#   · 출전률 = 이번 시즌 역할의 기대 출전률(ai_lifecycle._ROLE_PLAY_RATIO 평균값). 올해 역할이 없으면 기록 없음(0).
#   · 생산성·최근 폼 = 기록이 나온 그 팀의 리그(국가·부수) 배율로 해석한다(군팀이면 군 리그 기준).
# 소속팀이 그대로인 선수는 예전과 완전히 같다. False면 예전과 100% 동일.
INTL_SEL_TEAM_CHANGE_FIX = True
_INTL_SEL_ROLE_PLAY_FALLBACK = {   # ai_lifecycle._ROLE_PLAY_RATIO 평균값(그쪽을 못 읽을 때만)
    "핵심": 0.90, "주전": 0.80, "준주전": 0.67, "로테이션": 0.54, "대기": 0.28, "전력외": 0.09, "유망주": 0.14,
}


# [2026-10 신설, 신민용 확정 — 13번 ③] "K리그(B급 이하 리그)에서 국대에 뽑히려면 최소 주전은 해야 한다".
# A대표 선발에서만(U-23 올림픽은 competition/olympics 별도 경로라 무관), B급 이하 리그 소속 선수의 이번
# 시즌 역할이 로테이션 이하(로테이션·대기·전력외·유망주)면 선발점수에서 아래 값을 뺀다 — 자격을 빼앗는
# 게 아니라 "같은 포지션에 이 점수 차 안의 주전급 후보가 있으면 주전급을 먼저" 뽑게 하는 우선순위다.
# 후보가 모자라면(그 나라 그 포지션에 대신할 주전급이 없으면) 그대로 뽑힌다. A급 이상 리그 소속은 제외.
# 리그 등급은 constants.get_country_league_grade(클럽 리그 등급, 국대 등급 아님). False면 예전과 100% 동일.
INTL_SEL_LOW_LEAGUE_STARTER_PRIORITY = True
INTL_SEL_LOW_LEAGUE_GRADES = ("B", "C", "D", "E", "F")
INTL_SEL_LOW_LEAGUE_NONSTARTER_PENALTY = 5.0
_INTL_SEL_NONSTARTER_ROLES = ("준주전", "로테이션", "대기", "전력외", "유망주")   # [2026-11-16] 준주전도 선발 11명 밖
_intl_low_league_grade_cache: dict = {}


def _intl_low_league_nonstarter_penalty(cand, metrics):
    """13번 ③ — 위 INTL_SEL_LOW_LEAGUE_STARTER_PRIORITY 주석 참고. 반환: 뺄 점수(0 이상)."""
    if not INTL_SEL_LOW_LEAGUE_STARTER_PRIORITY:
        return 0.0
    if ((metrics or {}).get("role") or "") not in _INTL_SEL_NONSTARTER_ROLES:
        return 0.0
    cn = cand.get("club_country") or ""
    g = _intl_low_league_grade_cache.get(cn)
    if g is None:
        from constants import get_country_league_grade
        g = _intl_low_league_grade_cache[cn] = get_country_league_grade(cn) if cn else ""
    return INTL_SEL_LOW_LEAGUE_NONSTARTER_PENALTY if g in INTL_SEL_LOW_LEAGUE_GRADES else 0.0


def _intl_sel_role_play_frac(role):
    """이번 시즌 역할 → 기대 출전률(없으면 None — 기록 없음과 같다)."""
    if not role:
        return None
    try:
        from ai_lifecycle import _ROLE_PLAY_RATIO
        v = _ROLE_PLAY_RATIO.get(role)
        if v is not None:
            return v[0]
    except Exception:
        pass
    return _INTL_SEL_ROLE_PLAY_FALLBACK.get(role)

# ── 리그 수준을 어떻게 쓸 것인가 ─────────────────────────────────
# [2026-09 재설계 2차, 신민용 확정] 두 가지를 분리한다.
#
# (1) 리그 수준을 **선발점수에 가산**하지 않는다(무대 가산 폐지).
#     이 엔진에서는 OVR 자체가 이미 리그 수준을 내장하고 있기 때문이다 —
#     실측(26.9만 명 세계, 리그등급별 1부 선수 평균 OVR):
#         SS 91.0 / S 88.7 / A 80.4 / B 71.3 / C 60.0 / D 52.3 / E 42.2 / F 33.2
#     대한민국 국적자만 봐도 A등급 리그 1부 소속은 평균 75.7, B등급(K리그)
#     1부는 61.2다. 즉 "잉글랜드에서 1인분 하는 선수 > K리그 MVP"라는
#     기준선은 이미 OVR 숫자 그 자체에 10~17점 차이로 박혀 있다. 여기에
#     리그 가산점을 또 얹으면 같은 정보를 두 번 세는 것이다.
#
# (2) 반면 리그 수준으로 **기록을 해석하는 배율**은 유지한다 — "22골을
#     넣었다"가 어느 수준의 리그에서 나온 기록인지는 OVR과 별개 정보이고,
#     "약한 리그에서 스탯만 쌓은 선수의 과대평가 방지"(신민용 요구사항)가
#     정확히 이 축이다. 골·도움 원값에 (0.5 + 0.5×가중)을 곱한다.
#
# 그 가중치는 새로 만들지 않고 **이미 있는 리그 순위표를 그대로 쓴다** —
# game_engine._league_strength_weight(= _country_trophy_weight)는
# _COUNTRY_RANK_WITHIN_GRADE(등급 내 국가 순위)와 _GRADE_VALUE_RANGE를
# 선형보간해 만든 국가별 리그 강도이고, 발롱도르의 평점·생산성 보정이
# 이미 같은 값을 쓰고 있다. 등급 8단계보다 훨씬 촘촘하다(같은 B등급
# 안에서도 콜롬비아 0.73 ↔ 캐나다 0.61).
#
# 부수(tier)도 리그 수준의 일부다 — 같은 잉글랜드라도 2부는 1부와 경쟁
# 수준이 다르다. 순위표는 그 나라 1부 기준이므로 부수별 배율을 곱한다
# (_intl_tier_penalty의 −4/−9/−15/−18과 같은 서열, 배율로 환산).
_INTL_SEL_TIER_WEIGHT = {1: 1.00, 2: 0.75, 3: 0.55, 4: 0.45}
# game_engine을 못 부르는 예외 경로용 폴백(등급 8단계 평균값).
_INTL_SEL_LEAGUE_GRADE_FALLBACK = {
    "SS": 1.00, "S": 0.95, "A": 0.84, "B": 0.67,
    "C": 0.51, "D": 0.375, "E": 0.275, "F": 0.20,
}
_intl_league_weight_cache: dict = {}


def _intl_sel_play_adj(play_frac):
    """출전률(0~1) -> 출전 보정. _INTL_SEL_PLAY_ANCHORS 선형보간.
    play_frac이 None(기록 없음)이면 0 — 데이터 없음은 감점하지 않는다."""
    if play_frac is None:
        return 0.0
    f = max(0.0, min(1.0, play_frac))
    lo_f, lo_v = _INTL_SEL_PLAY_ANCHORS[0]
    if f <= lo_f:
        return lo_v
    for hi_f, hi_v in _INTL_SEL_PLAY_ANCHORS[1:]:
        if f <= hi_f:
            t = (f - lo_f) / (hi_f - lo_f)
            return lo_v + t * (hi_v - lo_v)
        lo_f, lo_v = hi_f, hi_v
    return lo_v


def _intl_sel_role_adj(role):
    return _INTL_SEL_ROLE_ADJ.get(role or "", 0.0)


def _intl_sel_league_weight(club_country, club_tier=1):
    """소속 리그(국가 + 부수) -> 생산성 해석 가중(0~1). 위 "리그 수준을
    어떻게 쓸 것인가" 주석 참고 — 선발점수 가산이 아니라 **기록을
    할인하는 배율**로만 쓴다.

    국가별 값은 game_engine._league_strength_weight(리그 순위표 기반)를
    그대로 쓴다. 클럽 리그 등급을 직접 판정해야 하는 폴백 경로에서는
    반드시 constants.get_country_league_grade를 쓴다 —
    countries.grade(국가대표 등급)를 리그 등급처럼 쓰던 버그가 과거에
    4곳 있었다(world_browser.py 경고 주석 참고)."""
    if not club_country:
        return 0.55
    key = (club_country, club_tier or 1)
    cached = _intl_league_weight_cache.get(key)
    if cached is not None:
        return cached
    try:
        from game_engine import _league_strength_weight
        base = _league_strength_weight(club_country)
    except Exception:
        from constants import get_country_league_grade
        base = _INTL_SEL_LEAGUE_GRADE_FALLBACK.get(
            get_country_league_grade(club_country), 0.4)
    t = _INTL_SEL_TIER_WEIGHT.get(club_tier or 1, 0.40)
    val = max(0.05, min(1.0, base * t))
    _intl_league_weight_cache[key] = val
    return val


def _intl_sel_multipos_adj(position):
    """멀티포지션 보정 — 그 포지션이 INTL_GROUP_FIT상 몇 개의 다른
    포지션군까지 커버할 수 있는지로 0~+0.8. "국대 적합성 — 멀티 포지션
    능력"(신민용 요구사항) 항목이다. 스페셜리스트 스타를 뒤집을 만큼
    크면 안 되므로 상한을 작게 둔다."""
    from constants import INTL_GROUP_FIT, INTL_POSITION_TO_GROUP
    if not position:
        return 0.0
    own = INTL_POSITION_TO_GROUP.get(position)
    n = sum(1 for grp, table in INTL_GROUP_FIT.items()
            if grp != own and position in table)
    return min(_INTL_SEL_MULTIPOS_MAX, 0.4 * n)


def _intl_sel_prod_raw(pos, matches, goals, assists, clean_sheets, saves, conceded,
                       league_w):
    """출전당 생산성 원값. 필드 플레이어는 (골 + 0.7×도움)/출전,
    GK는 무실점률 + 선방률로 만든다(요구사항의 "공격/수비 기록").
    리그 강도 가중(league_w)으로 할인해 "약한 리그에서 스탯만 쌓은
    선수"의 과대평가를 막는다 — z점수화 **전에** 곱해야 실제로 순위가
    내려간다."""
    m = matches or 0
    if m < _INTL_SEL_PROD_MIN_MATCHES:
        return None
    if pos in GK_POS:
        sv, gc = (saves or 0), (conceded or 0)
        save_ratio = sv / (sv + gc) if (sv + gc) > 0 else 0.0
        raw = (clean_sheets or 0) / m + 0.6 * save_ratio
    else:
        raw = ((goals or 0) + _INTL_SEL_ASSIST_W * (assists or 0)) / m
    return raw * (0.5 + 0.5 * league_w)


def _intl_candidate_metrics(candidates, year=None):
    """[2026-09 신설, 국가대표 선발 v3] 후보 전원의 선발 판정용 지표를
    **배치 조회 한 번**으로 만들어 {player_id: metrics dict}로 돌려준다.
    metrics 키: play_frac / role / prod_adj / form_adj / big_adj.

    이 함수가 v2의 _intl_form_adjustments를 대체한다(그 함수는 평점 잔차
    ±3 하나만 만들었다). 조회 대상은 예전과 같은 hist 표들이고, 연도만
    최근 3시즌(올해·작년·재작년)으로 넓혔다 — 최근 폼(직전 시즌 대비
    변화)을 계산하려면 두 시즌이 필요하기 때문이다.

    성능: 후보 수(한 나라 국적자 중 포지션별 숏리스트)는 수백 명 규모이고
    조회는 IN(...) 500개 청크 4건(시즌기록 / 역할 / 팀 최다출전 / 대회별
    기록)이다 — 예전(_intl_form_adjustments) 2건에서 2건 늘었다. 대표팀이
    처음 꾸려지는 주차에 211개국을 도는 경로이므로, 후보 목록을 그대로
    받아 추가 조회를 나라마다 1세트로 묶는 기존 구조를 유지한다.
    """
    if not candidates:
        return {}
    import statistics as _stats
    from game_engine import get_state
    if year is None:
        try:
            year = (get_state() or {}).get("current_year")
        except Exception:
            year = None
    if not year:
        return {}
    try:
        from database import history_drain, history_sync_for_read
        history_sync_for_read()  # [2026-11-01 비동기 기록 경합 수정] 커밋 + 대기(예전 history_drain)   # read-after-write: 43주차 스냅샷이 큐에 남아 있을 수 있다
    except Exception as _e:
        print(f"[INTL] history_drain 실패(낡은 스냅샷으로 계속 진행): {_e}")

    ids = [c["id"] for c in candidates]
    years = (year, year - 1, year - 2)
    stats_by_id: dict = {}      # pid -> {year: row dict}
    role_by_id: dict = {}       # pid -> role (가장 최근 연도)
    comp_by_id: dict = {}       # pid -> {"matches":, "ga":}  (대륙대항전, 최근 연도)
    team_year_max: dict = {}    # (team_id, year) -> 그 팀 최다 출전수
    cur_team_by_id: dict = {}   # [2026-10 13번] pid -> 지금 소속팀
    team_league: dict = {}      # [2026-10 13번] team_id -> (국가, 부수) — 기록이 나온 팀의 리그
    conn = get_conn()
    try:
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            ph = ",".join("?" * len(chunk))
            for r in conn.execute(
                    f"""SELECT player_id, year, team_id, matches, goals, assists,
                               clean_sheets, saves, goals_conceded
                        FROM hist.ai_player_season_stats
                        WHERE player_id IN ({ph}) AND year IN (?,?,?)""",
                    (*chunk, *years)):
                stats_by_id.setdefault(r["player_id"], {})[r["year"]] = dict(r)
            for r in conn.execute(
                    f"""SELECT player_id, year, role FROM hist.ai_player_position_history
                        WHERE player_id IN ({ph}) AND year IN (?,?,?)""",
                    (*chunk, *years)):
                prev = role_by_id.get(r["player_id"])
                if prev is None or r["year"] > prev[0]:
                    role_by_id[r["player_id"]] = (r["year"], r["role"] or "")
            # 대륙대항전(챔스/유로파/컨퍼런스) — _snapshot_season_ratings가
            # 셋을 'cl' 하나로 합쳐 저장한다(그 함수의 워터폴 주석 참고).
            for r in conn.execute(
                    f"""SELECT player_id, SUM(matches) AS m,
                               SUM(goals) AS g, SUM(assists) AS a
                        FROM hist.ai_player_season_stats_by_comp
                        WHERE player_id IN ({ph}) AND year IN (?,?) AND competition='cl'
                        GROUP BY player_id""",
                    (*chunk, year, year - 1)):
                comp_by_id[r["player_id"]] = {"matches": r["m"] or 0,
                                              "ga": (r["g"] or 0) + (r["a"] or 0)}
        # 출전률 분모 — "그 팀 그 시즌 최다 출전수". 팀 경기수 자체를
        # 따로 세지 않고 이 값을 쓰는 이유: 리그 규모(경기수)가 나라마다
        # 다르고 컵/대륙대항전 출전도 섞이는데, 같은 팀 동료와의 상대
        # 비교면 그 차이가 자동으로 상쇄되기 때문이다(핵심 역할의 실측
        # 출전률이 0.90 근방이라 분모가 팀 경기수와 거의 같다).
        team_years = {(v["team_id"], y) for m in stats_by_id.values()
                      for y, v in m.items() if v.get("team_id")}
        tids = sorted({t for t, _y in team_years})
        # [2026-11 성능] 예전엔 나라마다 "WHERE team_id IN (...)"로 이 표를 통째로 훑었다(team_id 인덱스가
        # 없어 시즌이 쌓일수록 나라당 수백 ms — 34시즌에서 나라당 0.5초). 값은 (팀, 연도)별 최댓값이라
        # 어느 나라가 물어도 같으므로 세 연도치를 한 번만 훑어 재사용한다(_team_year_max_map).
        # 아래에서 .get((팀, 연도))로만 쓰므로 요청하지 않은 팀의 값이 같이 들어 있어도 결과는 같다.
        if tids:
            team_year_max = _team_year_max_map(conn, years)
        # [2026-10 13번] 지금 소속팀과, 기록이 나온 팀들의 리그(국가·부수) — INTL_SEL_TEAM_CHANGE_FIX 주석 참고.
        if INTL_SEL_TEAM_CHANGE_FIX:
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                ph = ",".join("?" * len(chunk))
                for r in conn.execute(f"SELECT id, team_id FROM ai_players WHERE id IN ({ph})", chunk):
                    cur_team_by_id[r["id"]] = r["team_id"]
            for i in range(0, len(tids), 500):
                chunk = tids[i:i + 500]
                ph = ",".join("?" * len(chunk))
                for r in conn.execute(
                        f"""SELECT t.id, t.current_tier AS tier, cn.name AS cname
                            FROM teams t {_VY.nt_join(conn)}
                            WHERE t.id IN ({ph})""", chunk):   # [2026-11-22 1단계] 가상 유스 팀 = 가상 리그 수준
                    team_league[r["id"]] = (r["cname"], r["tier"] or 1)
    except Exception as _e:
        print(f"[INTL] 선발 지표 조회 실패(OVR 기준으로 진행): {_e}")
        stats_by_id = {}
    finally:
        conn.close()

    # 1차 패스 — 후보별 원시 생산성(리그 강도 할인 포함)과 출전률.
    base: dict = {}
    prod_by_pos: dict = {}
    for cand in candidates:
        pid = cand["id"]
        per_year = stats_by_id.get(pid) or {}
        if not per_year:
            continue
        latest_y = max(per_year)
        s = per_year[latest_y]
        league_w = _intl_sel_league_weight(cand.get("club_country"), cand.get("club_tier"))
        mx = team_year_max.get((s.get("team_id"), latest_y)) or 0
        play_frac = (s["matches"] / mx) if mx > 0 else None
        prev = per_year.get(latest_y - 1)
        league_w_prev = league_w
        # [2026-10 13번 ①·② 가안] 기록의 팀 ≠ 지금 소속팀(이적·임대·전역) — INTL_SEL_TEAM_CHANGE_FIX 주석 참고.
        _cur_tid = cur_team_by_id.get(pid)
        if (INTL_SEL_TEAM_CHANGE_FIX and _cur_tid and s.get("team_id")
                and s["team_id"] != _cur_tid):
            _ry, _role_now = role_by_id.get(pid) or (0, "")
            play_frac = _intl_sel_role_play_frac(_role_now) if _ry == year else None
            _lg = team_league.get(s["team_id"])
            if _lg:
                league_w = _intl_sel_league_weight(_lg[0], _lg[1])
            _lgp = team_league.get(prev.get("team_id")) if prev else None
            league_w_prev = _intl_sel_league_weight(_lgp[0], _lgp[1]) if _lgp else league_w
        prod = _intl_sel_prod_raw(cand["position"], s["matches"], s["goals"], s["assists"],
                                  s["clean_sheets"], s["saves"], s["goals_conceded"], league_w)
        prod_prev = None
        if prev:
            prod_prev = _intl_sel_prod_raw(cand["position"], prev["matches"], prev["goals"],
                                           prev["assists"], prev["clean_sheets"], prev["saves"],
                                           prev["goals_conceded"], league_w_prev)
        base[pid] = {"play_frac": play_frac,
                     "role": (role_by_id.get(pid) or (0, ""))[1],
                     "_prod": prod, "_prod_prev": prod_prev, "_m": s.get("matches") or 0}
        if prod is not None:
            prod_by_pos.setdefault(cand["position"], []).append(prod)

    # 2차 패스 — 생산성을 같은 포지션 안에서 z점수화(포지션별 기대치
    # 차이를 표본으로 흡수한다. v2의 평점 잔차 z점수와 같은 방식이고,
    # 원재료만 "평점 잔차"에서 "출전당 골·도움"으로 바뀌었다).
    pos_stat = {}
    for pos, vals in prod_by_pos.items():
        if len(vals) < _INTL_SEL_PROD_MIN_POOL:
            continue
        mean = _stats.fmean(vals)
        sd = _stats.pstdev(vals) if len(vals) > 1 else 0.0
        pos_stat[pos] = (mean, max(sd, _INTL_SEL_PROD_SD_FLOOR))

    # [2026-09] 포지션별 (평균, 표준편차)를 결과 dict에 함께 실어 보낸다 —
    # 내 선수 발탁 판정(_check_selection)이 "AI 후보와 **같은 척도**"로
    # 자기 생산성을 z점수화해야 하기 때문이다(그 함수 주석 참고). 키는
    # 문자열이라 player_id(정수)와 절대 충돌하지 않는다.
    out = {_INTL_POS_STAT_KEY: pos_stat}
    for cand in candidates:
        pid = cand["id"]
        b = base.get(pid)
        if not b:
            continue
        pos = cand["position"]
        prod_adj = 0.0
        form_adj = 0.0
        if pos in pos_stat and b["_prod"] is not None:
            mean, sd = pos_stat[pos]
            z = (b["_prod"] - mean) / sd
            prod_adj = max(-_INTL_SEL_PROD_MAX,
                           min(_INTL_SEL_PROD_MAX, z * _INTL_SEL_PROD_PER_SD))
            if b["_prod_prev"] is not None:
                dz = (b["_prod"] - b["_prod_prev"]) / sd
                form_adj = max(-_INTL_SEL_FORM_MAX, min(_INTL_SEL_FORM_MAX, dz))
            # [2026-11 v4] 표본 보정(양방향) — intl_squad_v4.V4_SHRINK_K 주석
            _k = _v4_shrink(b.get("_m"))
            prod_adj *= _k
            form_adj *= _k
        cm = comp_by_id.get(pid)
        big_adj = 0.0
        if cm:
            if pos in GK_POS:
                big_adj = min(_INTL_SEL_BIGGAME_MAX, cm["matches"] * 0.10)
            else:
                big_adj = min(_INTL_SEL_BIGGAME_MAX,
                              cm["matches"] * 0.06 + cm["ga"] * 0.25)
        out[pid] = {"play_frac": b["play_frac"], "role": b["role"],
                    "prod_adj": prod_adj, "form_adj": form_adj, "big_adj": big_adj}
    return out


_intl_metrics_cache: dict = {}   # (country, year) -> {pid: metrics}

# [2026-11 성능] (팀, 연도) → 그 팀 그 시즌 최다 출전수. hist.ai_player_season_stats가 바뀌면
# (database.apss_generation의 세대가 오르면) 다시 훑는다 — 값은 매번 표에서 직접 읽던 것과 같다.
_team_year_max_state: dict = {"gen": None, "years": None, "map": None}


def _team_year_max_map(conn, years):
    from database import apss_generation
    st = _team_year_max_state
    gen = apss_generation(watch=True)
    if st["map"] is None or st["gen"] != gen or st["years"] != tuple(years):
        m = {}
        for r in conn.execute(
                """SELECT team_id, year, MAX(matches) AS mx
                   FROM hist.ai_player_season_stats
                   WHERE year IN (?,?,?)
                   GROUP BY team_id, year""", tuple(years)):
            m[(r["team_id"], r["year"])] = r["mx"] or 0
        st["gen"] = apss_generation(watch=True)
        st["years"] = tuple(years)
        st["map"] = m
    return st["map"]


def _invalidate_intl_metrics_cache():
    """시즌전환/리맵 시점에 game_engine._invalidate_team_ovr_cache가 호출
    (_invalidate_real_squad_ovr_cache와 같은 타이밍·같은 이유)."""
    _intl_metrics_cache.clear()
    _v4_cand_cache.clear()
    _team_year_max_state["map"] = None
    _intl_lp_cache["year"] = None     # [2026-11-15] 부수 감점 면제용 리그 파워 표도 다시 읽게


# ══════════════════════════════════════════════════════════════════════
# [2026-11 국가대표 선발 v4, 신민용 확정] — 설계는 intl_squad_v4.py 머리 주석.
# 고정 정원(INTL_SQUAD_GROUP_QUOTA)·OVR−나이 주전 선정 대신: 선발 점수 × 자리 적합도로 포메이션별 베스트 11
# → 포메이션(전력 85 + 감독 성향 15) → 주전 → 중복 없는 백업 → 나머지 점수순. 내 선수도 같은 후보 목록·같은
# 점수식으로 들어간다(발탁 = 그 26명 안에 드는가).
# ══════════════════════════════════════════════════════════════════════
_v4_cand_cache: dict = {}   # (country, year) -> [후보 dict(_score 포함)]


# [2026-11 성능] intl_squad_v4 모듈이 없으면(지금 상태) import가 호출마다 실패하는데, 파이썬은 실패한
# import를 기억하지 않아 매번 폴더를 다시 뒤진다(한 시즌 약 14만 번). 없다는 걸 한 번 확인하면 기억한다 —
# 동작은 같다(없으면 False). 모듈이 있으면 예전 그대로 매번 V4_ENABLED를 읽는다.
_v4_module_missing = False


def _v4_on():
    global _v4_module_missing
    if _v4_module_missing:
        return False
    try:
        from squad import intl_squad_v4 as _v4
        return bool(_v4.V4_ENABLED)
    except ImportError:
        _v4_module_missing = True
        return False
    except Exception:
        return False


def _v4_shrink(matches):
    """생산성·최근폼 표본 보정 배율 = 출전 ÷ (출전 + K). v4가 꺼져 있으면 1.0(예전과 같다)."""
    if not _v4_on():
        return 1.0
    from squad import intl_squad_v4 as _v4
    m = float(matches or 0)
    return m / (m + _v4.V4_SHRINK_K) if m > 0 else 0.0


def _v4_candidates(country, year=None):
    """그 나라 후보(포지션별 숏리스트, 정원 없음) — 각 dict에 _score(intl_selection_score_v3 − 하위리그 비주전
    감점, 포지션 적합도 배율 없음 — 적합도는 자리마다 intl_squad_v4가 곱한다). (나라, 연도)당 1회 계산."""
    from game_engine import get_state
    if year is None:
        try:
            year = (get_state() or {}).get("current_year")
        except Exception:
            year = None
    key = (country, year)
    if key in _v4_cand_cache:
        return _v4_cand_cache[key]
    from database import get_country_nationals_shortlist, get_player_total_intl_appearances
    # [2026-12 성능] 포지션별 OVR 상위 _INTL_SEL_SHORTLIST_PER_POS명만 읽는다 — 아래 두 곳 모두 그 상위만 쓰므로 결과 동일
    # (database.get_country_nationals_shortlist 주석).
    nat_by_pos = get_country_nationals_shortlist(country, _INTL_SEL_SHORTLIST_PER_POS)
    metrics = _intl_metrics_for_country(country, nat_by_pos, year=year)
    cands = []
    for _pos in sorted(nat_by_pos):
        lst = sorted(nat_by_pos[_pos], key=lambda c: -(c["ovr"] or 0))[:_INTL_SEL_SHORTLIST_PER_POS]
        cands.extend(dict(c) for c in lst)
    apps = get_player_total_intl_appearances([c["id"] for c in cands])
    try:
        from squad import sub_positions as _subp
        _subp.attach(cands, first_only=True)   # [2026-11-25 SUB_POS_V2] 대표팀은 첫 번째 부포만
    except Exception:
        pass
    for c in cands:
        m = metrics.get(c["id"])
        c["_score"] = (intl_selection_score_v3(c, m, apps.get(c["id"], 0), nat=country)
                       - _intl_low_league_nonstarter_penalty(c, m))
    _v4_cand_cache[key] = cands
    return cands


def _v4_my_candidate(p, nat, tournament_id=None):
    """내 선수 후보 dict(id = -1) — AI와 같은 점수식(intl_selection_score_v3 + 표본 보정) − 기록에 안 남는
    감점(부상·감독불화, 기존 _check_selection과 같다). 대회 기준 부상 제외면 None."""
    if not p:
        return None
    penalty = 0.0
    if p.get("injured") and tournament_id:
        _inj_st, _inj_pen = _tournament_injury_eval(tournament_id, nat, _my_injury_return_day(p))
        if _inj_st == "exclude":
            return None
        penalty += _inj_pen
    rel = p.get("manager_relation", 50)
    if rel < 30:
        penalty += 8.0
    elif rel < 50:
        penalty += 3.0
    _metrics = _intl_metrics_for_country(nat) if nat else {}
    _pos_stat = _metrics.get(_INTL_POS_STAT_KEY) or {}
    cand = {"id": -1, "name": p.get("name") or "ME", "position": p.get("position", "ST"),
            "ovr": p.get("ovr", 0), "age": p.get("age", 25), "foot": p.get("foot") or "",
            "sub_role": p.get("sub_role") or "", "club_tier": p.get("current_tier", 1),
            "club_country": _my_club_country(p)}
    try:
        from squad import sub_positions as _subp
        _ms = _subp.my_sub()
        if _ms:
            cand["sub_pos"] = _ms
    except Exception:
        pass
    _my_m = _my_selection_metrics(p, _pos_stat)
    cand["_score"] = (intl_selection_score_v3(cand, _my_m, appearances=_my_total_intl_appearances(), nat=nat)
                      - penalty - _intl_low_league_nonstarter_penalty(cand, _my_m))
    return cand


def _v4_style(country, tournament_id=None):
    """그 나라 대표팀 감독 성향 3축(대회 감독 → 현재 감독). 없으면 None."""
    try:
        conn = get_conn()
        try:
            return _intl_manager_style(conn, tournament_id or 0, country)[1]
        finally:
            conn.close()
    except Exception:
        return None


def intl_size_for(tournament_id=None):
    """[2026-12-25] 그 대회 연도의 국대 인원(constants.intl_squad_size). 대회가 없으면 현재 연도."""
    from constants import intl_squad_size
    year = None
    if tournament_id:
        conn = get_conn()
        try:
            row = conn.execute("SELECT year FROM intl_tournaments WHERE id=?", (tournament_id,)).fetchone()
            year = row[0] if row else None
        finally:
            conn.close()
    if not year:
        from game_engine import get_state
        year = (get_state() or {}).get("current_year")
    return intl_squad_size(year)


def _v4_build(country, size, me=None, tournament_id=None):
    """v4 26인 — 반환 intl_squad_v4.build_squad 결과. me가 있으면 후보에 넣고 반드시 포함(이미 발탁된 경우)."""
    from squad import intl_squad_v4 as _v4
    cands = list(_v4_candidates(country))
    force = ()
    if me is not None:
        cands = cands + [me]
        force = (me["id"],)
    return _v4.build_squad(cands, size, style=_v4_style(country, tournament_id), force_ids=force)


# ── [2026-11-20 신설, 신민용 확정 — v4 26인 측면 보정(A안)] ─────────────────────────────────────────
# v4 선발(intl_squad_v4.build_squad)에는 좌우 개념이 없어 나라마다 한쪽 측면이 비었다(1시즌 기준선: 윙 양쪽
# 2명+ 63%, 풀백 59%). 예전 정원 방식의 측면 2:2(_intl_rebuild_side_groups)는 v4가 켜져 있으면 실행되지 않는다.
# 규칙(신민용 확정):
#   · 측면 칸 = 윙 좌{LW,LM}/우{RW,RM}, 풀백 좌{LB,LWB}/우{RB,RWB}. 선수 한 명 = 한 칸 — 주포가 측면이면 주포 쪽,
#     아니면 부포가 측면이면 부포 쪽(주포·부포가 다른 쪽이면 주포). 둘 다 아니면 측면 선수가 아니다.
#   · 각 칸 필요 인원 = 대회 포메이션의 그 쪽 칸 수 + 1, 최소 V4_SIDE_MIN(2)명(3-4-3 윙 좌 LM·LW = 3).
#     [2026-11-20 보완] 그 쪽 칸이 있으면 같은 쪽 후보(대회 주전 아닌 측면 선수) ≥ 1. 대회 주전은 빼지 않는다.
#     보정 뒤 대회 포메이션·주전 재계산 → 조건이 깨지면 다시 보정(최대 3회), 안정 안 되면 unstable 기록.
#     상한 없음(3:2 그대로) — 부족한 칸이 있을 때만 바꾼다.
#   · 잠금: v4 빌드 XI 11명 · GK 전원(3명) · 이미 발탁된 내 선수. v4 칸별 백업은 잠그지 않는다.
#   · 넣을 선수: 26명 밖 같은 쪽 전문 선수(위 규칙으로 그 칸인 선수)만 — 배치 점수(선발 점수 × 엔진 자리 배율,
#     _intl_side_place) 최고. 대체 포지션(CB·ST 등)은 쓰지 않는다.
#   · 뺄 선수: ① 같은 그룹 반대쪽이 3명+면 그쪽 최저 선발 점수 → ② 다른 그룹에서 3명+인 칸의 최저 →
#     ③ 비측면 최저. 어떤 칸도 2명 미만으로 만들지 않는다.
#   · 미충족(억지로 채우지 않음): "no_candidate" = 26명 밖에 그 칸 전문 선수 없음 / "no_safe_swap" = 후보는
#     있지만 잠금·다른 칸 최소 인원 때문에 뺄 선수가 없음(설계 예외인지 검토용으로 따로 남긴다).
# [2026-11-21 채택, 신민용 확정] 10시즌 검증(2시드·20시즌 필수 기준 전부 통과) 후 상시 적용 — 스위치 없음.
#   명단 생성 때 보정(아래 _v4_side_balance) + 대회 첫 경기 주전 확정 직전 마지막 확인(_v4_first_match_side_fix).
#   올림픽(U-23)은 자기 경로라 대상 아님.
V4_SIDE_MIN = 2
V4_SIDE_CARDS = (("WG", "L"), ("WG", "R"), ("FB", "L"), ("FB", "R"))
_V4_SIDE_OF_POS = {"LW": ("WG", "L"), "LM": ("WG", "L"), "RW": ("WG", "R"), "RM": ("WG", "R"),
                   "LB": ("FB", "L"), "LWB": ("FB", "L"), "RB": ("FB", "R"), "RWB": ("FB", "R")}
_V4_SIDE_SLOT = {("WG", "L"): "LW", ("WG", "R"): "RW", ("FB", "L"): "LB", ("FB", "R"): "RB"}


def v4_side_card(c):
    """선수 dict → 측면 칸 (그룹, 쪽) 또는 None. 주포 우선, 주포가 측면이 아니면 부포."""
    k = _V4_SIDE_OF_POS.get(c.get("position") or "")
    if k is not None:
        return k
    return _V4_SIDE_OF_POS.get(c.get("sub_pos") or "")


V4_SIDE_MAX_ROUNDS = 3   # [2026-11-20 보완] 포메이션 재계산 최대 횟수


def v4_side_needs(formation):
    """칸별 필요 인원 = max(V4_SIDE_MIN, 그 포메이션에서 그 쪽 칸 수 + 1). 예: 3-4-3 윙 좌(LM·LW)=3."""
    from constants import FORMATION_SLOTS
    slots = FORMATION_SLOTS.get(formation) or []
    n = {k: 0 for k in V4_SIDE_CARDS}
    for sl in slots:
        k = _V4_SIDE_OF_POS.get(sl)
        if k is not None:
            n[k] += 1
    return {k: max(V4_SIDE_MIN, n[k] + 1) for k in V4_SIDE_CARDS}


def _v4_side_has_slot(formation):
    """칸별로 그 포메이션에 그 쪽 측면 칸이 있는가."""
    from constants import FORMATION_SLOTS
    out = {k: False for k in V4_SIDE_CARDS}
    for sl in FORMATION_SLOTS.get(formation) or []:
        k = _V4_SIDE_OF_POS.get(sl)
        if k is not None:
            out[k] = True
    return out


def _v4_side_short(squad, starters, need, has_slot, skip=()):
    """조건 미달 칸 목록 [(칸, 인원, 후보 수)] — 인원 < need, 또는 그 쪽 칸이 있는데 같은 쪽 비주전(후보) 0명."""
    import collections as _co
    cnt = _co.Counter(v4_side_card(c) for c in squad)
    bench = _co.Counter(v4_side_card(c) for c in squad if c["id"] not in starters)
    return [(k, cnt[k], bench[k]) for k in V4_SIDE_CARDS
            if k not in skip and (cnt[k] < need[k] or (has_slot[k] and bench[k] < 1))], cnt, bench


def _v4_side_pass(squad, outside, locked, need, has_slot, starters):
    """보정 1회(포메이션·주전 고정). squad·outside를 직접 바꾼다. 반환 (swaps, unmet).
    넣은 선수는 이번 회차에선 후보로 친다(주전은 다음 회차 재계산에서 확인)."""
    swaps, unmet = [], {}
    starters = set(starters)
    lock = set(locked) | starters          # 실제 대회 주전도 이 회차에서는 빼지 않는다
    while True:
        short, cnt, bench = _v4_side_short(squad, starters, need, has_slot, skip=unmet)
        if not short:
            break
        k = min(short, key=lambda t: (t[1] - need[t[0]], t[2], V4_SIDE_CARDS.index(t[0])))[0]
        pool = [c for c in outside if v4_side_card(c) == k]
        if not pool:
            unmet[k] = {"reason": "no_candidate", "have": cnt[k], "bench": bench[k], "need": need[k]}
            continue
        slot = _V4_SIDE_SLOT[k]
        add = max(pool, key=lambda c: (_intl_side_place(c, slot, float(c.get("_score") or 0.0))[0], -c["id"]))

        def surplus(x):        # 빼도 그 칸 조건(인원·후보)이 유지되는가
            return cnt[x] > need[x] and (not has_slot[x] or bench[x] > 1)
        opp = (k[0], "R" if k[1] == "L" else "L")
        free = [c for c in squad if c["id"] not in lock]
        tiers = (
            [c for c in free if v4_side_card(c) == opp and surplus(opp)],
            [c for c in free if v4_side_card(c) is not None and v4_side_card(c)[0] != k[0]
             and surplus(v4_side_card(c))],
            [c for c in free if v4_side_card(c) is None],
        )
        drop, tier = None, None
        for ti, lst in enumerate(tiers, 1):
            if lst:
                drop, tier = min(lst, key=lambda c: (float(c.get("_score") or 0.0), c["id"])), ti
                break
        if drop is None:
            unmet[k] = {"reason": "no_safe_swap", "have": cnt[k], "bench": bench[k], "need": need[k],
                        "candidates": len(pool), "locked_in_squad": sum(1 for c in squad if c["id"] in lock),
                        "side_counts": {f"{a}{b}": cnt[(a, b)] for a, b in V4_SIDE_CARDS}}
            continue
        squad.remove(drop)
        squad.append(add)
        outside.remove(add)
        outside.append(drop)
        swaps.append({"card": f"{k[0]}{k[1]}", "need": need[k], "in": add["id"], "in_pos": add.get("position"),
                      "in_sub": add.get("sub_pos"), "in_score": float(add.get("_score") or 0.0),
                      "out": drop["id"], "out_pos": drop.get("position"),
                      "out_score": float(drop.get("_score") or 0.0), "out_tier": tier})
    return swaps, unmet


def _v4_side_balance(res, cands, lock_ids=(), country=None, path="", style=None, formation_fn=None):
    """v4 build_squad 결과(res)의 26인을 측면 규칙(위 주석)으로 보정한 새 결과 dict — xi·backups는 그대로,
    squad만 바뀐다(인원 수 동일). cands = 그 빌드에 넣은 후보 전체(내 선수 포함 가능). 난수 미사용.
    [2026-11-20 보완, 신민용 승인] 대회 포메이션·주전(이 26명으로 게임과 같은 intl_squad_v4.choose_formation) 기준:
    ① 칸별 인원 ≥ max(2, 그 쪽 칸 수 + 1), ② 그 쪽 칸이 있으면 같은 쪽 비주전(후보) ≥ 1. 실제 대회 주전은 그
    회차에서 빼지 않는다. 보정 뒤 포메이션·주전을 다시 계산해 조건이 깨지면 다시 보정(최대 V4_SIDE_MAX_ROUNDS회).
    그 안에 안정되지 않으면 "unstable"(합격 처리 안 함).
    formation_fn(squad) → (포메이션, 주전 id 집합) — 테스트용 주입, 기본 = choose_formation(squad, style)."""
    if formation_fn is None:
        from squad import intl_squad_v4 as _v4m

        def formation_fn(sq):
            f_, _xb, asg = _v4m.choose_formation(sq, style)
            return f_, {c["id"] for _s, c in asg if c is not None}
    squad = list(res.get("squad") or [])
    xi_ids = {c["id"] for _s, c in (res.get("xi") or []) if c is not None}
    locked = xi_ids | {c["id"] for c in squad if (c.get("position") or "") == "GK"} | set(lock_ids or ())
    in_ids = {c["id"] for c in squad}
    outside = [c for c in cands if c["id"] not in in_ids and (c.get("position") or "") != "GK"]
    swaps, unmet, stable = [], {}, False
    f, st = formation_fn(squad)
    for _r in range(V4_SIDE_MAX_ROUNDS):
        need, has = v4_side_needs(f), _v4_side_has_slot(f)
        sw, unmet = _v4_side_pass(squad, outside, locked, need, has, st)
        swaps += sw
        f2, st2 = formation_fn(squad) if sw else (f, st)
        left = _v4_side_short(squad, st2, v4_side_needs(f2), _v4_side_has_slot(f2), skip=unmet)[0]
        f, st = f2, st2
        if not left:            # 다시 계산한 포메이션·주전 기준으로도 조건 충족(미충족 칸 제외) → 안정
            stable = True
            break
    final_need = v4_side_needs(f)
    out = dict(res)
    out["squad"] = squad
    out["side_swaps"] = swaps
    out["side_unmet"] = unmet
    out["side_stable"] = stable
    out["side_formation"] = f
    out["side_starters"] = st
    out["side_need"] = final_need
    return out


def _v4_squad_for_group_builder(country, quota_by_group, candidates_out, size=None, formation_out=None):
    """_build_intl_squad_by_group의 v4 경로 — AI 명단(dict 목록)을 돌려준다. 정원 합계가 26보다 작으면(내가
    발탁돼 한 자리를 비운 경우) 나를 넣어 26명을 짠 뒤 나를 뺀다(나와 AI가 한 기준으로 경쟁)."""
    from constants import INTL_SQUAD_TOTAL
    total = sum((quota_by_group or {}).values()) or INTL_SQUAD_TOTAL
    size = size or intl_size_for()
    has_me = total < INTL_SQUAD_TOTAL           # 정원표(26 기준)가 1 줄어 있으면 내 자리가 있다
    total = size - (1 if has_me else 0)
    me = None
    if has_me:
        try:
            from game_engine import get_player
            p = get_player()
            me = _v4_my_candidate(p, country) if p else None
        except Exception:
            me = None
    res = _v4_build(country, total + (1 if me is not None else 0), me=me)
    # [2026-11-21 채택] 측면 보정 — 내 선수 발탁 판정과 같은 함수
    if size >= INTL_SQUAD_TOTAL:                # [2026-12-25] 22·23명은 포메이션 후보 그대로(측면 규칙 미적용)
        res = _v4_side_balance(res, list(_v4_candidates(country)) + ([me] if me is not None else []),
                               lock_ids=((me["id"],) if me is not None else ()), country=country, path="ai",
                               style=_v4_style(country))
    picked = [c for c in res["squad"] if c["id"] != -1][:total]
    # [2026-12-25] 22·23명: 명단을 짠 포메이션을 대회에서도 쓰도록 호출부(database)에 넘긴다
    if formation_out is not None and size < INTL_SQUAD_TOTAL and picked:
        formation_out.append(res["formation"])
    if candidates_out is not None:
        used = {c["id"] for c in picked}
        by_b = {}
        for c in _v4_candidates(country):
            _b = _INTL_CALLUP_BUCKET_OF.get(c.get("position") or "")
            if _b:
                by_b.setdefault(_b, []).append(c)
        for _b in INTL_CALLUP_BUCKETS:
            lst = sorted(by_b.get(_b, ()), key=lambda x: (-x["_score"], x["id"]))
            keep = [c for c in lst if c["id"] in used] + [c for c in lst if c["id"] not in used][:INTL_CALLUP_POOL_PER_BUCKET]
            keep.sort(key=lambda x: (-x["_score"], x["id"]))
            for rk, c in enumerate(keep, 1):
                candidates_out.append({"bucket": _b, "rank": rk, "id": c["id"], "score": c["_score"],
                                       "position": c.get("position") or "", "picked": c["id"] in used})
    out = []
    for c in picked:
        d = {k: v for k, v in c.items() if not k.startswith("_")}
        out.append(d)
    return out


def _intl_metrics_for_country(country, nat_by_pos=None, year=None):
    """그 나라 선발 후보(포지션별 OVR 상위 _INTL_SEL_SHORTLIST_PER_POS명)의
    선발 지표를 만들어 {pid: metrics}로 돌려준다 — 나라·연도당 1회만
    계산하고 캐시한다.

    한 나라는 같은 해에 예선·본선·지역컵 등 여러 대회에서 각각 26인을
    꾸리는데(get_or_create_intl_squad는 tournament_id 단위), 후보 지표는
    그 대회와 무관하게 같은 값이므로 매번 다시 조회할 이유가 없다.
    hist 기록은 시즌전환 시점에만 바뀌므로 캐시 무효화도 그 타이밍
    하나로 충분하다(_invalidate_intl_metrics_cache)."""
    from game_engine import get_state
    if year is None:
        try:
            year = (get_state() or {}).get("current_year")
        except Exception:
            year = None
    key = (country, year, _v41_phase(year)[1] if _v4_on() else "")
    if key in _intl_metrics_cache:
        return _intl_metrics_cache[key]
    if nat_by_pos is None:
        from database import get_country_nationals_shortlist   # [2026-12 성능] 아래도 상위만 쓴다(결과 동일)
        nat_by_pos = get_country_nationals_shortlist(country, _INTL_SEL_SHORTLIST_PER_POS)
    shortlist = []
    for _pos, lst in nat_by_pos.items():
        ranked = sorted(lst, key=lambda c: -(c["ovr"] or 0))
        shortlist.extend(ranked[:_INTL_SEL_SHORTLIST_PER_POS])
    val = (_v41_candidate_metrics(shortlist, year) if _v4_on()      # [2026-11 v4.1] 평가 기간 통일
           else _intl_candidate_metrics(shortlist, year=year))
    _intl_metrics_cache[key] = val
    return val


def intl_selection_score_v3(cand, metrics=None, appearances=0, national_grade=None, nat=None):
    """국가대표 선발점수 v3 — 위 섹션 주석의 구조 그대로.
    cand: 후보 dict(ovr/position/club_tier/club_country 필요 —
          database.get_country_nationals_by_position의 행 형식).
    metrics: _intl_candidate_metrics가 만든 그 선수의 지표(없으면 기록
          데이터가 없는 것으로 보고 개인 경기력 계열 전부 0).
    반환은 OVR과 같은 단위라 그대로 비교·정렬할 수 있다(포지션 적합도
    배율은 호출부가 곱한다 — 기존 구조 유지)."""
    m = metrics or {}
    exp_bonus = _intl_experience_score(appearances) / 100.0 * _INTL_EXP_BONUS_MAX
    play_adj = _intl_sel_play_adj(m.get("play_frac"))
    role_adj = _intl_sel_role_adj(m.get("role"))
    # 감점일 때만 리그 강도로 완화 — _INTL_SEL_BENCH_RELIEF 주석 참고.
    if (play_adj + role_adj) < 0:
        _relief = 1.0 - _INTL_SEL_BENCH_RELIEF * _intl_sel_league_weight(
            cand.get("club_country"), cand.get("club_tier"))
        play_adj *= _relief
        role_adj *= _relief
    return ((cand.get("ovr") or 0)
            + play_adj
            + role_adj
            + (m.get("prod_adj") or 0.0)
            + (m.get("form_adj") or 0.0)
            + (m.get("big_adj") or 0.0)
            + exp_bonus
            + _intl_sel_multipos_adj(cand.get("position"))
            + _intl_tier_penalty_for(cand, m, nat))


def _my_selection_metrics(p, pos_stat=None, year=None):
    """[2026-11 v4.1] v4가 켜져 있으면 AI와 같은 기간·범위(_v41_my_metrics). 아니면 아래 v3 그대로."""
    if _v4_on():
        return _v41_my_metrics(p, pos_stat, year)
    return _my_selection_metrics_v3(p, pos_stat, year)


def _my_selection_metrics_v3(p, pos_stat=None, year=None):
    """[2026-09 신설, 국가대표 선발 v3] 내 선수의 선발 지표를 AI 후보와
    **완전히 같은 형식**(_intl_candidate_metrics의 metrics dict)으로 만든다.
    _check_selection이 나와 AI를 한 점수 척도에서 비교할 수 있게 하는 어댑터다.

    ── AI와 다른 점(불가피한 비대칭, 전부 의도적) ──────────────────
    · 출전률: AI는 "직전 확정 시즌 출전수 / 그 팀 최다출전"이고, 나는
      "이번 시즌 지금까지 출전수 / 내 팀이 지금까지 치른 경기수"다. 월드컵
      예선은 시즌 중간(클럽 시즌 약 60% 지점)에 열리므로 내 누적치는
      아직 풀시즌이 아니다 — 둘 다 **비율**이라 이 시점 차이가 상쇄된다
      (예전 v2가 38경기 페이스로 환산하던 보정이 더 이상 필요 없어졌다).
    · 역할: 내 선수에게는 role 컬럼이 없다(AI는 formation_logic.
      compute_squad_roles 결과가 hist에 남는다). 출전률에서 역할을
      역산한다 — 역할별 실측 출전률(ai_lifecycle._ROLE_PLAY_RATIO:
      핵심 0.90 / 주전 0.80 / 로테이션 0.54 / 대기 0.28)의 경계로 자른다.
    · 강한상대: 대륙대항전 골·도움은 내 선수 쪽에 스냅샷이 없어서
      출전수만 쓴다(cl/el/ecl_matches의 my_played=1 집계 — AI의 GK 계산과
      같은 계수 0.10). 골·도움까지 세는 AI 필드플레이어보다 약간 불리할
      수 있는데, 없는 데이터를 추정해 넣는 것보다 낫다고 판단했다.
    """
    from game_engine import get_state
    st = get_state() or {}
    if year is None:
        year = st.get("current_year")
    pos = p.get("position", "ST")
    matches = p.get("season_matches", 0) or 0
    # 출전률 분모 — 내 선수 자신의 기록으로 만든다: 뛴 경기 + 결장한
    # 경기(부상/출전정지/벤치). teams.wins+draws+losses("팀이 치른 경기수")를
    # 쓰면 시즌전환 직후 0으로 리셋되고 컵/대항전 경기가 안 세져서
    # 시점에 따라 분모가 무의미해진다 — 이 세 결장 카운터는 정확히
    # "내가 뛸 수 있었던 경기 중 못 뛴 수"라 시점과 무관하게 항상 맞다.
    missed = ((p.get("season_injury_matches_missed", 0) or 0)
              + (p.get("season_suspension_matches_missed", 0) or 0)
              + (p.get("season_bench_matches_missed", 0) or 0))
    team_played = matches + missed
    conn = get_conn()
    try:
        prev = conn.execute(
            """SELECT matches, goals, assists FROM my_player_season_stats
               WHERE year < ? ORDER BY year DESC LIMIT 1""", (year or 0,)).fetchone()
        my_cl_matches = 0
        for _pfx in ("cl", "el", "ecl"):
            try:
                r = conn.execute(
                    f"""SELECT COUNT(*) AS n FROM {_pfx}_matches m
                        JOIN {_pfx}_tournaments t ON m.tournament_id=t.id
                        WHERE t.year=? AND m.my_played=1""", (year or 0,)).fetchone()
                my_cl_matches += (r["n"] if r else 0) or 0
            except Exception:
                pass
    finally:
        conn.close()

    play_frac = (matches / team_played) if team_played > 0 else None
    if play_frac is not None:
        play_frac = min(1.0, play_frac)
    # 출전률 -> 역할 역산(위 docstring 참고).
    role = ""
    if play_frac is not None:
        role = ("핵심" if play_frac >= 0.85 else
                "주전" if play_frac >= 0.735 else      # [2026-11-16] 주전·준주전 출전률 중간
                "준주전" if play_frac >= 0.605 else    # 준주전·로테이션 출전률 중간
                "로테이션" if play_frac >= 0.42 else
                "대기" if play_frac >= 0.20 else "전력외")

    league_w = _intl_sel_league_weight(_my_club_country(p), p.get("current_tier", 1))
    if pos in GK_POS:
        from game_engine import _calc_clean_sheets_for_player
        cs = _calc_clean_sheets_for_player(p) or 0
        # 실점은 my_player.season_goals_against(컬럼명이 AI 쪽
        # goals_conceded와 다르다)를 쓴다.
        prod = _intl_sel_prod_raw(pos, matches, 0, 0, cs, p.get("season_saves", 0),
                                  p.get("season_goals_against", 0), league_w)
    else:
        prod = _intl_sel_prod_raw(pos, matches, p.get("season_goals", 0),
                                  p.get("season_assists", 0), 0, 0, 0, league_w)
    prod_prev = None
    if prev:
        prod_prev = _intl_sel_prod_raw(pos, prev["matches"], prev["goals"], prev["assists"],
                                       0, 0, 0, league_w)

    prod_adj = form_adj = 0.0
    _ps = (pos_stat or {}).get(pos)
    if _ps and prod is not None:
        mean, sd = _ps
        z = (prod - mean) / sd
        prod_adj = max(-_INTL_SEL_PROD_MAX, min(_INTL_SEL_PROD_MAX, z * _INTL_SEL_PROD_PER_SD))
        if prod_prev is not None:
            dz = (prod - prod_prev) / sd
            form_adj = max(-_INTL_SEL_FORM_MAX, min(_INTL_SEL_FORM_MAX, dz))
        # [2026-11 v4] AI 후보와 같은 표본 보정(양방향)
        _k = _v4_shrink(matches)
        prod_adj *= _k
        form_adj *= _k
    big_adj = min(_INTL_SEL_BIGGAME_MAX, my_cl_matches * 0.10)
    return {"play_frac": play_frac, "role": role, "prod_adj": prod_adj,
            "form_adj": form_adj, "big_adj": big_adj}


def _my_club_country(p):
    """내 소속 클럽이 있는 나라 이름(리그 등급 판정용). 팀/리그 정보가
    없으면 빈 문자열."""
    lid = p.get("current_league_id", 0)
    if not lid:
        return ""
    conn = get_conn()
    try:
        row = conn.execute(
            """SELECT cn.name AS country FROM leagues l
               JOIN countries cn ON l.country_id=cn.id WHERE l.id=?""", (lid,)).fetchone()
    finally:
        conn.close()
    return (row["country"] if row else "") or ""


def _intl_form_adjustments(candidates):
    """[2026-09 신설, 신민용 확정: "폼도 _estimate_ai_season의 랜덤 추정값을
    쓰지 말고, 직전 시즌 실제 기록이 있으면 쓰고 없으면 0"] candidates
    (get_country_nationals_for_positions 행 목록)의 폼 보정값(±3)을
    {player_id: adj}로 돌려준다 — 기록이 없는 선수는 dict에 아예 없다(=0).

    데이터: hist.ai_player_season_stats(세계기록실 "연도별 기록"의 평균평점과
    같은 원본)에서 각 선수의 가장 최근 확정 시즌(올해 또는 작년)을 쓴다.
    [주의 — 헤드리스 실측으로 확인한 사실] AI 평점은 개별 경기 결과가 아니라
    `6.0 + (그 시즌 OVR-60)/35 + 골×0.02 + 도움×0.015`로 기록된다. 평점을
    그대로 비교하면 OVR을 한 번 더 세는 셈이 되므로, 그 시즌 OVR
    (hist.ai_player_ovr_history, 같은 year)로 기대 평점을 빼서 "OVR로
    설명되지 않는 몫"(=그 시즌 골·도움 성과)만 남긴다. 이 잔차는 포지션마다
    크기가 전혀 달라서(실측 평균: CB/RB/GK 약 0.03, CM 0.12, 윙어 0.16,
    ST 0.24) 같은 포지션 후보끼리 평균·표준편차로 z점수화한 뒤 1SD당 1.5점,
    ±3점에서 자른다. 같은 포지션 표본이 _INTL_FORM_MIN_POOL(8) 미만이면
    평균 자체를 신뢰할 수 없으므로 그 포지션은 전원 0이다(작은 나라).
    예전 방식(min-max 40~100 정규화 × 가중치)은 극단치 하나가 전체 스케일을
    결정해 난수만으로 8~17점이 흔들렸다 — z점수+상한은 그 폭을 ±3으로 묶는다.
    역할(주전/로테이션/대기)은 AI 평점 기록에 반영돼 있지 않다(실측: 역할별
    잔차 평균이 0.090~0.099로 동일) — 여기서도 쓰지 않는다."""
    if not candidates:
        return {}
    from game_engine import get_state
    import statistics as _stats
    ids = [c["id"] for c in candidates]
    try:
        cur_year = (get_state() or {}).get("current_year")
    except Exception:
        cur_year = None
    if not cur_year:
        return {}
    try:
        from database import history_drain, history_sync_for_read
        history_sync_for_read()  # [2026-11-01 비동기 기록 경합 수정] 커밋 + 대기(예전 history_drain)   # 방금 큐에 들어간 43주차 스냅샷까지 읽기 위함(read-after-write)
    except Exception as _e:
        # [2026-09 버그수정, 정적감사] 여기만 read-after-write drain 실패를
        # 통째로 삼키고 있었다(다른 호출부는 전부 전파하거나 최소한 출력함)
        # — drain이 실패하면 아래 조회가 "아직 안 써진 43주차 스냅샷"을 못
        # 보고 낡은 값으로 대표팀 선발이 돌아가는데, 그 사실이 아무 데도
        # 안 남아 원인 추적이 불가능했다. 동작(계속 진행)은 그대로 두고
        # database.refresh_career_years의 같은 패턴과 동일하게 출력만 남긴다.
        print(f"[INTL] history_drain 실패(낡은 스냅샷으로 계속 진행): {_e}")
    conn = get_conn()
    latest = {}   # pid -> (year, rating, season_ovr)
    try:
        for i in range(0, len(ids), 500):   # SQLite IN(...) 500개씩 청크(프로젝트 관례)
            chunk = ids[i:i + 500]
            ph = ",".join("?" * len(chunk))
            rows = conn.execute(
                f"""SELECT s.player_id AS pid, s.year AS year, s.rating AS rating, h.ovr AS ovr
                    FROM hist.ai_player_season_stats s
                    JOIN hist.ai_player_ovr_history h ON h.player_id = s.player_id AND h.year = s.year
                    WHERE s.player_id IN ({ph}) AND s.year IN (?, ?) AND s.matches > 0""",
                (*chunk, cur_year, cur_year - 1)).fetchall()
            for r in rows:
                if r["rating"] is None or r["ovr"] is None:
                    continue
                prev = latest.get(r["pid"])
                if prev is None or r["year"] > prev[0]:
                    latest[r["pid"]] = (r["year"], r["rating"], r["ovr"])
    except Exception:
        latest = {}
    finally:
        conn.close()
    if not latest:
        return {}
    resid_by_pos: dict = {}
    for c in candidates:
        rec = latest.get(c["id"])
        if rec is None:
            continue
        _y, rating, season_ovr = rec
        resid = rating - (6.0 + (season_ovr - 60) / 35.0)
        resid_by_pos.setdefault(c["position"], []).append((c["id"], resid))
    out = {}
    for pos, lst in resid_by_pos.items():
        if len(lst) < _INTL_FORM_MIN_POOL:
            continue
        vals = [v for _, v in lst]
        mean = _stats.fmean(vals)
        sd = max(_stats.pstdev(vals), _INTL_FORM_SD_FLOOR)
        for pid, v in lst:
            adj = (v - mean) / sd * _INTL_FORM_ADJ_PER_SD
            out[pid] = max(-_INTL_FORM_ADJ_MAX, min(_INTL_FORM_ADJ_MAX, adj))
    return out


def _intl_group_fit(position, group):
    """[2026-09 신설, 신민용+advisor 확정 — "포지션 적합도는 최종 점수와
    분리, 곱연산으로"] position이 group에 얼마나 어울리는지(0~1) —
    constants.INTL_GROUP_FIT(기존 POSITION_COMPAT의 "존재 여부"를 숫자
    등급으로 확장한 표) 조회. 그룹 핵심 포지션(정확히 그 그룹 소속)은
    항상 1.00, 표에 없는 조합은 0(그 그룹 후보 자격 자체가 없음)."""
    from constants import INTL_POSITION_GROUPS, INTL_GROUP_FIT
    if position in INTL_POSITION_GROUPS.get(group, []):
        return 1.00
    return INTL_GROUP_FIT.get(group, {}).get(position, 0.0)


# [2026-10 신설 — 대표팀 후보군] 표시 그룹: 선수 자신의 포지션 기준. 그룹당 저장 인원.
INTL_CALLUP_BUCKETS = ("GK", "CB", "LB", "RB", "DM", "CM", "AM", "LW", "RW", "ST")
_INTL_CALLUP_BUCKET_OF = {"GK": "GK", "CB": "CB", "LB": "LB", "RB": "RB", "CDM": "DM",
                          "CM": "CM", "CAM": "AM", "LW": "LW", "RW": "RW", "ST": "ST",
                          "CF": "ST"}
INTL_CALLUP_POOL_PER_BUCKET = 5


# ── [2026-11-16 신설, 신민용 확정 — 국대 측면 2:2 고정 + 26명 밖 대체] ─────────────────────────────
# 풀백·윙어 그룹은 그룹 루프(기존 선발 순서·정원 그대로)를 다 돌린 뒤, 마지막에 측면 8칸(LB·RB·LW·RW 각 2칸)만
# 다시 채운다 — GK·CB·CM·AM·ST 그룹의 선발 결과는 기존과 완전히 같다(윙어 그룹이 ST 그룹보다 먼저 뽑으므로
# 루프 안에서 바꾸면 ST 그룹까지 달라진다 — 그래서 2단계).
#   · 칸마다 그 자리 주포 전문 후보 최고 vs 허용 대체 후보 최고를 배치 점수(선발 점수 × 엔진 배치 배율 =
#     formation_logic._slot_value / OVR — 포지션 거리·반대발·부포 경로 포함)로 비교해, 대체 후보가 1.0점
#     넘게 높을 때만 대체 후보를 뽑는다. 반대쪽 풀백·윙어는 후보가 아니다(점수와 무관 — 좌우 2:2가 선발
#     점수보다 우선하는 제약).
#   · 대체 후보 = 비측면 그룹에 뽑히지 않은(26명 밖) CB(풀백 칸) / ST·CF·CAM·CM(윙 칸). 이미 다른 자리에
#     뽑힌 선수는 다시 가져오지 않는다.
#   · 한 칸을 채운 뒤 남은 후보끼리 다시 비교하고, 네 칸 중 고른 선수의 배치 점수가 가장 높은 칸부터 채운다
#     (CB가 LB·RB 둘 다 되면 더 높은 쪽). 내 선수가 그쪽이면 그 칸 하나는 내가 차지한 것으로 친다.
#   · 후보 = 포지션별 OVR 상위 _INTL_SEL_SHORTLIST_PER_POS명(선발 지표 계산 대상과 같다). 난수 미소비.
#   · 정적 비교(5개 시점 × 211개국, C1·C2 위반 0건)와 같은 규칙.
_INTL_SIDE_SLOTS = {"FB": ("LB", "RB"), "WG": ("LW", "RW")}
INTL_SIDE_SUBS = {"FB": ("CB",), "WG": ("ST", "CF", "CAM", "CM")}
INTL_SIDE_SUB_MARGIN = 1.0
INTL_SIDE_PER_SLOT = 2
_INTL_SIDE_GROUP_OF = {s: g for g, ss in _INTL_SIDE_SLOTS.items() for s in ss}
# 측면 칸을 다시 채울 때(예선 승계 보충·소집 해제 대체)의 후보군(intl_callup_pool) 버킷 — 같은 쪽 전문 버킷이
# 비었을 때만 대체 버킷. 반대쪽·다른 측면 버킷은 쓰지 않는다.
_INTL_SIDE_REFILL_SUB_BUCKETS = {"FB": ("CB",), "WG": ("ST", "AM", "CM")}
INTL_SIDE_STATS = {"fail": 0}   # 측면 칸을 규칙으로 못 채운 횟수(계측 전용 — 정적 비교에선 0)


def _intl_side_place(d, slot, base):
    """배치 점수 = 선발 점수 × (그 칸 엔진 유효값 / OVR). 반환 (배치 점수, 배율)."""
    o = d.get("ovr") or 0
    if o <= 0:
        return 0.0, 0.0
    from squad.formation_logic import _slot_value
    m = _slot_value(d, slot) / o
    return base * m, m


def _intl_side_fill(grp, cands, blocked_ids, open_slots):
    """측면 칸 채우기. cands = [(선발 점수, 선수 사본)], open_slots = {칸: 남은 수}.
    반환 (rows, 실패 칸 또는 None) — rows = [(칸, 선수, 배치 점수, 배율, 대체 여부)] (채운 순서)."""
    left, right = _INTL_SIDE_SLOTS[grp]
    subs_pos = INTL_SIDE_SUBS[grp]
    open_ = {left: open_slots.get(left, 0), right: open_slots.get(right, 0)}
    used = set(blocked_ids)
    out = []
    while any(v > 0 for v in open_.values()):
        best = None
        for side, k in open_.items():
            if k <= 0:
                continue
            bs = bu = None
            for b, d in cands:
                if d["id"] in used:
                    continue
                pos = d.get("position")
                if pos == side:
                    ps, m = _intl_side_place(d, side, b)
                    if bs is None or (ps, -d["id"]) > (bs[0], -bs[2]["id"]):
                        bs = (ps, m, d)
                elif pos in subs_pos:
                    ps, m = _intl_side_place(d, side, b)
                    if bu is None or (ps, -d["id"]) > (bu[0], -bu[2]["id"]):
                        bu = (ps, m, d)
            if bs is None and bu is None:
                return out, side
            if bu is not None and (bs is None or bu[0] > bs[0] + INTL_SIDE_SUB_MARGIN):
                ch = (side, bu[2], bu[0], bu[1], True)
            else:
                ch = (side, bs[2], bs[0], bs[1], False)
            if best is None or (ch[2], -ch[1]["id"]) > (best[2], -best[1]["id"]):
                best = ch
        out.append(best)
        used.add(best[1]["id"])
        open_[best[0]] -= 1
    return out, None


def _intl_rebuild_side_groups(country, quota_by_group, my_side, grp_picks, nat_by_pos, metrics, role_rows):
    """_build_intl_squad_by_group 2단계 — 측면 그룹(FB/WG) 선발을 버리고 측면 칸을 다시 채운다.
    grp_picks = {그룹: [기존 선발 선수]}. 반환 ({그룹: [선수(원본 dict), 채운 순서]}, {선수 id: 배치 점수}) 또는
    None(측면 그룹 정원이 없음). role_rows(리스트)를 넘기면 측면 카드 후보 라인 행을 쌓는다(표시 전용)."""
    from database import get_player_total_intl_appearances
    from squad import sub_positions as _subp
    side_grps = [g for g in quota_by_group if g in _INTL_SIDE_SLOTS and (quota_by_group.get(g) or 0) > 0]
    if not side_grps:
        return None
    blocked = {c["id"] for g, lst in grp_picks.items() if g not in _INTL_SIDE_SLOTS for c in lst}
    need = set()
    for g in side_grps:
        need |= set(_INTL_SIDE_SLOTS[g]) | set(INTL_SIDE_SUBS[g])
    orig, pool = {}, []
    for pos in sorted(need):
        for x in sorted(nat_by_pos.get(pos, ()), key=lambda x: -(x["ovr"] or 0))[:_INTL_SEL_SHORTLIST_PER_POS]:
            if x["id"] not in orig:
                orig[x["id"]] = x
                pool.append(dict(x))
    for g in side_grps:     # 기존 측면 선발(숏리스트 밖에서 뽑힌 경우 포함)도 후보
        for x in grp_picks.get(g, ()):
            if x["id"] not in orig:
                orig[x["id"]] = x
                pool.append(dict(x))
    apps = get_player_total_intl_appearances([d["id"] for d in pool])
    _subp.attach(pool, first_only=True)   # [2026-11-25 SUB_POS_V2] 대표팀은 첫 번째 부포만
    cands = [((intl_selection_score_v3(d, metrics.get(d["id"]), apps.get(d["id"], 0), nat=country)
               - _intl_low_league_nonstarter_penalty(d, metrics.get(d["id"]))), d) for d in pool]
    new, place, filled = {}, {}, {}
    used = set(blocked)
    for g in side_grps:
        left, right = _INTL_SIDE_SLOTS[g]
        open_slots = {left: INTL_SIDE_PER_SLOT, right: INTL_SIDE_PER_SLOT}
        if my_side in open_slots:
            open_slots[my_side] -= 1
        rows, err = _intl_side_fill(g, cands, used, open_slots)
        if err:
            INTL_SIDE_STATS["fail"] += 1
        filled[g] = rows
        new[g] = [orig[r[1]["id"]] for r in rows]
        for r in rows:
            used.add(r[1]["id"])
            place[r[1]["id"]] = r[2]
    if role_rows is not None:
        for g in side_grps:
            subs_pos = INTL_SIDE_SUBS[g]
            # 안 뽑힌 후보는 배치 점수가 더 높은 칸 카드 하나에만 넣는다(후보 라인 표의 키가 그룹+선수라서 —
            # CB가 LB·RB 둘 다 후보면 한 칸에만).
            _best_card = {}
            for side in _INTL_SIDE_SLOTS[g]:
                for b, d in cands:
                    if d["id"] in used or not (d.get("position") == side or d.get("position") in subs_pos):
                        continue
                    ps, m = _intl_side_place(d, side, b)
                    if d["id"] not in _best_card or ps > _best_card[d["id"]][0]:
                        _best_card[d["id"]] = (ps, side)
            for side in _INTL_SIDE_SLOTS[g]:
                rk = 0
                for slot, d, ps, m, is_sub in filled[g]:
                    if slot != side:
                        continue
                    rk += 1
                    role_rows.append({"grp": g, "card": side, "quota": INTL_SIDE_PER_SLOT, "rank": rk,
                                      "id": d["id"], "score": ps, "position": d.get("position") or "",
                                      "fit": m, "picked": True, "via": "side_sub" if is_sub else "side"})
                cut = []
                for b, d in cands:
                    if d["id"] in used or not (d.get("position") == side or d.get("position") in subs_pos):
                        continue
                    if _best_card[d["id"]][1] != side:
                        continue
                    ps, m = _intl_side_place(d, side, b)
                    cut.append((ps, m, d))
                cut.sort(key=lambda t: (-t[0], t[2]["id"]))
                for ps, m, d in cut[:INTL_CALLUP_POOL_PER_BUCKET]:
                    rk += 1
                    role_rows.append({"grp": g, "card": side, "quota": INTL_SIDE_PER_SLOT, "rank": rk,
                                      "id": d["id"], "score": ps, "position": d.get("position") or "",
                                      "fit": m, "picked": False,
                                      "via": "side" if d.get("position") == side else "side_sub"})
    return new, place


def intl_side_refill_tiers(slot):
    """측면 칸(slot) 하나를 후보군(intl_callup_pool)에서 다시 채울 때의 버킷 순서 — [[같은 쪽 전문], [대체]].
    측면 칸이 아니면 None."""
    g = _INTL_SIDE_GROUP_OF.get(slot or "")
    if not g:
        return None
    return [[_INTL_CALLUP_BUCKET_OF[slot]], list(_INTL_SIDE_REFILL_SUB_BUCKETS[g])]


INTL_SIDE_BUCKETS = ("LB", "RB", "LW", "RW")


def intl_pick_refill(cands, slot, my_bucket=None, n=1):
    """후보군 행(dict: player_id, bucket, rank, score — 이미 명단에 있는 선수는 미리 빼서 넘긴다)에서 n명을 고른다.
    slot이 측면 칸이면 같은 쪽 전문 버킷 → (그게 비었을 때만) 대체 버킷 순. 아니면 측면 버킷을 빼고 예전 순서
    (my_bucket 우선, 순위 오름차순, 점수 내림차순). 반환 player_id 목록."""
    tiers = intl_side_refill_tiers(slot)
    key = lambda r: (r["rank"], -(r["score"] or 0))
    if tiers:
        for t in tiers:
            got = sorted([r for r in cands if r["bucket"] in t], key=key)
            if got:
                return [r["player_id"] for r in got[:n]]
        return []
    got = sorted([r for r in cands if r["bucket"] not in INTL_SIDE_BUCKETS],
                 key=lambda r: (r["bucket"] != (my_bucket or ""), r["rank"], -(r["score"] or 0)))
    return [r["player_id"] for r in got[:n]]


def intl_inherit_side_cards(conn, src_tid, country, players):
    """예선 명단 승계 — 측면 칸 배정 {선수 id: 칸}. 원 대회 후보 라인(측면 카드, 뽑힘)에서 읽고, 기록이 없으면
    (구세이브) 주포가 LB·RB·LW·RW인 선수를 그 칸으로 본다."""
    cards = {}
    try:
        for r in conn.execute(
                "SELECT player_id, card FROM intl_callup_role_pool WHERE tournament_id=? AND country=? "
                "AND picked=1 AND grp IN ('FB','WG') AND card IN ('LB','RB','LW','RW')",
                (src_tid, country)).fetchall():
            cards[r[0]] = r[1]
    except Exception:
        cards = {}
    ids = {p["id"] for p in players}
    cards = {k: v for k, v in cards.items() if k in ids}
    if not cards:
        cards = {p["id"]: p["position"] for p in players if (p.get("position") or "") in INTL_SIDE_BUCKETS}
    return cards


def intl_my_join_drops(result, my_pos, target, my_sub=None):
    """이미 만들어진 이 대회 명단에 내가 나중에 발탁될 때 뺄 AI id 목록 — 명단이 target명(내 자리 1칸을 뺀 인원)이
    될 만큼만 뺀다(보통 1명: AI 26 → 25 + 나 = 26). 이미 이 대회에서 뛴 선수는 빼지 않는다. 순서는 예전과 같이
    (OVR, −나이) 오름차순. 예선 명단 승계에 내가 새로 들어올 때도 이 함수를 쓴다.
    [2026-12-25 신민용 확정] GK 정원 유지(내가 GK면 AI 후보 GK, 필드면 필드 후보를 뺀다), 필드는 같은 포지션 우선,
    주전은 마지막에만. 좌우 최소 인원은 26명(target 25)에만 본다. 아래 11-21 항목의 순서는 그 다음이다.
    [2026-11-21 신민용 확정 ①(가)] 예전 "측면 각 2칸 고정(2:2)" 시절 규칙(내 칸 AI를 1명 남을 때까지 총원과 무관하게
    뺌 → AI 24명이 되던 문제, 내 칸 AI가 모두 뛰었으면 발탁 거절)을 채택된 측면 규칙(최소 2명·상한 없음)에 맞춘다.
      · 측면 분류는 채택 규칙과 같다(v4_side_card — 주포 우선, 아니면 부포, LM·RM·LWB·RWB 포함).
      · 내가 GK면 GK 최저(AI GK 3 → 2 + 나 = 3).
      · 내 자리가 측면 칸이고 그 칸 AI가 2명 이상이면 그 칸 최저(AI 1명 이상 + 나 ≥ 2).
      · 아니면 비측면(GK 제외) 최저. 그것도 없으면 최소 인원(2)을 넘는 다른 측면 칸 최저.
    주전이 이미 정해진 대회라면 호출부가 뺀 뒤 측면 확인(intl_side_recheck_after_join)을 다시 한다."""
    from collections import Counter
    rows = sorted([dict(r) for r in result], key=lambda r: ((r.get("ovr") or 0), -(r.get("age") or 0)))
    try:
        from squad import sub_positions as _sp
        _sp.attach(rows, first_only=True)   # [2026-11-25 SUB_POS_V2] 대표팀은 첫 번째 부포만
    except Exception:
        pass
    n = max(0, len(rows) - target)
    if not n:
        return []
    card = {r["id"]: v4_side_card(r) for r in rows}
    cnt = Counter(card.values())
    free = [r for r in rows if not r.get("appearances")]
    my_card = v4_side_card({"position": my_pos or "", "sub_pos": my_sub}) if my_pos != "GK" else None
    drop = []

    def _take(pred):
        for r in free:
            if len(drop) >= n:
                return
            if r["id"] not in drop and pred(r):
                drop.append(r["id"])
                cnt[card[r["id"]]] -= 1

    from constants import INTL_SQUAD_TOTAL, intl_gk_total
    side_rule = target >= INTL_SQUAD_TOTAL - 1
    bench = lambda r: not r.get("starter")
    field = lambda r: (r.get("position") or "") != "GK"
    if my_pos == "GK":
        n_gk = sum((r.get("position") or "") == "GK" for r in rows)
        keep = intl_gk_total(target + 1) - 1          # 내 자리를 뺀 AI GK 수
        for pred in (bench, lambda r: True):
            for r in free:
                if len(drop) < n and n_gk > keep and r["id"] not in drop and not field(r) and pred(r):
                    drop.append(r["id"])
                    n_gk -= 1
    else:
        _take(lambda r: bench(r) and r.get("position") == my_pos
              and (not side_rule or card[r["id"]] in (None, my_card) or cnt[card[r["id"]]] > V4_SIDE_MIN))
        if side_rule and my_card is not None:
            _take(lambda r: bench(r) and card[r["id"]] == my_card and cnt[my_card] >= 2)
    _take(lambda r: bench(r) and card[r["id"]] is None and field(r))
    _take(lambda r: bench(r) and field(r) and card[r["id"]] is not None
          and (not side_rule or (card[r["id"]] != my_card and cnt[card[r["id"]]] > V4_SIDE_MIN)))
    _take(lambda r: field(r) and (not side_rule or card[r["id"]] is None))   # 후보만으로 모자랄 때
    return drop


def intl_side_recheck_after_join(tournament_id, country, pool):
    """[2026-11-21 신민용 확정 ①(가)] 주전이 이미 정해진 대회에 내가 들어와 AI를 뺀 뒤 — 저장된 대회 포메이션·주전
    기준으로 첫 경기 보정(_v4_first_match_side_fix)을 한 번 더 돌린다(같은 규칙·같은 잠금, 출전 선수 보호).
    주전이 빠졌으면 _pick_intl_starters가 주전을 다시 정하면서 보정하므로 여기서는 하지 않는다.
    반환: 명단이 바뀌었는가(호출부는 다시 읽는다)."""
    if not _v4_on():
        return False
    st = [r["id"] for r in pool if r.get("starter")]
    if not st or len(st) < min(11, len(pool)):
        return False
    from database import get_conn
    conn = get_conn()
    try:
        row = conn.execute("SELECT formation FROM intl_formations WHERE tournament_id=? AND country=?",
                           (tournament_id, country)).fetchone()
    finally:
        conn.close()
    from constants import FORMATION_SLOTS
    formation = row[0] if row else None
    if formation not in FORMATION_SLOTS:
        return False
    r = _v4_first_match_side_fix(tournament_id, country, formation,
                                 _v4_pool_with_scores(tournament_id, country, pool), st)
    return bool(r["swaps"])


def intl_inherit_vacancies(picked, side_cards, my_pos):
    """승계 명단의 빈 측면 칸 목록(칸 이름을 빈 수만큼) — 각 칸 정원 2, 내가 그쪽이면 1."""
    cap = {s: INTL_SIDE_PER_SLOT for s in INTL_SIDE_BUCKETS}
    if my_pos in cap:
        cap[my_pos] -= 1
    ids = {r["id"] for r in picked}
    out = []
    for s in INTL_SIDE_BUCKETS:
        have = sum(1 for pid, c in side_cards.items() if c == s and pid in ids)
        out.extend([s] * max(0, cap[s] - have))
    return out


def _build_intl_squad_by_group(country, quota_by_group=None, candidates_out=None, role_out=None,
                               my_side=None, size=None, formation_out=None):
    """[2026-09 신설, 신민용+advisor 확정] database.get_country_squad_
    by_group이 하던 "그룹별 SQL ORDER BY(순수 OVR-나이 intl_score) LIMIT"을
    대체 — 그룹별 진짜 국적자 후보 전원을 가져와(database.
    get_country_nationals_for_positions), intl_squad_selection_score
    (OVR + 폼 보정 ±3 + 경험 보너스 0~+2 + 리그 보정, 나이 미반영)로 최종
    순위를 매겨 그룹 목표 인원만큼 뽑는다.
    [2026-09 재설계] 예전엔 폼을 _estimate_ai_season 난수 추정 + min-max
    정규화로 만들고 나이별 가중치로 섞었다 — intl_squad_selection_score/
    _intl_form_adjustments 주석 참고. (주의: _check_selection(내 선수 발탁
    판정)은 아직 예전 OVR×0.45+정규화폼×0.55 공식 그대로라 이 함수와
    기준이 같지 않다 — 별도 과제.)
    [2026-09 확장, 신민용+advisor 확정 — "②포지션 적합도"] 후보 풀을
    그룹 핵심 포지션만이 아니라 _intl_group_fit>0인 인접 포지션까지
    넓히고, 최종 점수에 적합도를 곱한다(선발점수 자체에는 안 섞음 —
    advisor 확정: "포지션 점수는 최종 점수와 분리"). 곱연산이라 격차가
    아주 크지 않은 한 핵심 포지션 후보가 자연히 이긴다 — 예: ST 95
    (적합도 0.45)가 RW 88(적합도 1.00) 자리를 차지하려면 기본 선발점수
    차이가 적합도 격차(0.55배)를 뒤집을 만큼 압도적이어야 한다(기본값은
    반대 — 핵심 포지션이 이긴다).
    [2026-11-16 신설] 풀백·윙어 그룹은 루프가 끝난 뒤 측면 8칸으로 다시 채운다(_intl_rebuild_side_groups —
    위 "국대 측면 2:2 고정" 주석). my_side = 내 선수가 차지한 측면 칸(LB/RB/LW/RW, 아니면 None)."""
    from constants import (INTL_POSITION_GROUPS, INTL_GROUP_FIT, INTL_SQUAD_GROUP_QUOTA,
                           INTL_POSITION_TO_GROUP, INTL_GROUP_SIDES)
    from database import get_country_nationals_by_position, get_player_total_intl_appearances

    quota_by_group = quota_by_group or INTL_SQUAD_GROUP_QUOTA
    if _v4_on():    # [2026-11 v4] 고정 정원 대신 포메이션·자리 적합도 기반(위 v4 섹션)
        return _v4_squad_for_group_builder(country, quota_by_group, candidates_out, size, formation_out)

    # [2026-09 성능] 그룹마다 get_country_nationals_for_positions를 따로 부르면
    # 같은 나라 국적자를 (그룹별 후보 포지션이 겹치므로) 2~3번씩 다시 조회하게
    # 된다 — 이 나라 국적자를 딱 한 번만 읽어 포지션별로 나눠두고 그룹별로
    # 꺼내 쓴다. 목록도 순서도 예전과 완전히 같다(database.
    # get_country_nationals_by_position 주석의 "결과 불변" 항목 참고).
    _nat_by_pos = get_country_nationals_by_position(country)

    # [2026-09 성능, v3] 선발 지표(_intl_candidate_metrics)는 그룹과 무관
    # 하므로 나라당 딱 한 번만 계산한다 — 그룹 루프 안에서 부르면 7번
    # 반복되고, 조회 고정비(history_drain + 4쿼리)가 후보 수보다 크기
    # 때문에 그것만으로 나라당 0.27초(211개국이면 한 주에 60초)가 됐다.
    # 실측: 나라당 0.27s → 0.06s.
    _metrics = _intl_metrics_for_country(country, _nat_by_pos)

    picked = []
    used_ids: set = set()
    # [2026-11-15 신설, 신민용 요청: "후보 라인의 LB 6명은 주포가 LB인 6명이 아니라, 주포가 CB든 어디든 국대에서
    # 그 자리로 쓸 후보"] role_out(리스트)을 넘기면 선발 그룹(GK/CB/FB/CM/AM/WG/ST)마다 실제로 그 그룹 경쟁에
    # 들어온 후보(주포가 달라도 적합도>0이면 포함, 점수 = 선발 점수 × 그 그룹 적합도)를 남긴다 — 표시 전용,
    # 선발 결과·난수 소비 불변.
    _role_groups = [] if role_out is not None else None
    # [2026-10 신설 — 대표팀 후보군] candidates_out(리스트)을 넘기면 그룹 숏리스트에서
    # 실제로 선발 점수를 받은 선수의 최고 점수를 모아 둔다(선발 결과·난수 불변).
    _cand_best = {} if candidates_out is not None else None
    _grp_picks = {}     # [2026-11-16] 그룹별 선발(측면 재구성 전)
    for grp, n in quota_by_group.items():
        if n <= 0:
            continue
        core_positions = INTL_POSITION_GROUPS.get(grp, [])
        if not core_positions:
            continue
        # 핵심 포지션 + 적합도>0인 인접 포지션까지 후보 풀을 넓힌다.
        candidate_positions = list(core_positions) + list(INTL_GROUP_FIT.get(grp, {}).keys())
        # 예전 SQL은 "WHERE position IN (...)"을 인덱스(true_nationality,
        # position, ovr DESC)로 풀었으므로 결과가 (포지션 오름차순, OVR
        # 내림차순) 순서로 나왔다 — sorted(set(...))로 같은 순서를 재현한다
        # (IN 목록의 중복도 SQL과 동일하게 한 번씩만 반영).
        all_candidates = [c for _pos in sorted(set(candidate_positions))
                          for c in _nat_by_pos.get(_pos, ())
                          if c["id"] not in used_ids]
        if not all_candidates:
            continue
        # [2026-09 버그수정 2차, 신민용 리포트: "프랑스 국대에 98~96 다
        # 안뽑히고 95가 뽑히는데?" — 1차 수정(그룹 전체가 아니라 정확히
        # 같은 포지션끼리만 정규화)으로는 부족했다] 인구가 많은 나라는
        # "정확히 같은 포지션" 하나만 해도 수백~수천 명이 된다(실측:
        # 프랑스 CB만 600명대) — 그 정도 규모에서도 _estimate_ai_season의
        # 무작위 성분(_tailed_season_mult) 극단치 하나가 40~100 정규화
        # 범위의 "최댓값"을 차지해 다른 후보 전원의 폼 점수를 짓눌렀다.
        # 실제로 26인 안에 들 가능성이 있는 건 애초에 OVR 상위권뿐이므로,
        # 포지션별로 OVR 상위 일부(그룹 목표 인원의 6배, 최소 20명)만
        # 폼 추정 대상으로 좁힌다 — 표본이 작아지면 극단치 하나가 전체
        # 스케일을 왜곡하는 효과도 같이 줄어들고(정말 26인 근처 경쟁만
        # 남으므로), _estimate_ai_season 호출 수도 크게 줄어 성능도 낫다.
        # [2026-09 재설계 v3] 숏리스트 크기는 이제 그룹 정원과 무관한
        # 포지션별 고정값(_INTL_SEL_SHORTLIST_PER_POS)이다 — 지표를 나라당
        # 한 번만 계산하려면(위 _intl_metrics_for_country) 지표 대상 목록이
        # 그룹마다 달라지면 안 되기 때문이고, v3는 출전 보정이 −12까지
        # 가므로 "OVR은 조금 낮지만 매 경기 뛰는 하위팀 에이스"가 실제로
        # 역전할 수 있어야 해서 v2의 (정원×6, 최소 20)보다 넓혀야 한다.
        _shortlist_n = _INTL_SEL_SHORTLIST_PER_POS
        by_pos_all: dict = {}
        for c in all_candidates:
            by_pos_all.setdefault(c["position"], []).append(c)
        candidates = []
        for pos, lst in by_pos_all.items():
            lst.sort(key=lambda c: -(c["ovr"] or 0))
            candidates.extend(lst[:_shortlist_n])
        # [2026-09 재설계 v3, "국가대표 선발 v3" 섹션 주석 참고] 선발점수를
        # OVR+폼(±3)에서 다요소 점수(출전·역할·생산성·최근폼·강한상대·무대·
        # 경험·멀티포지션)로 교체한다.
        apps_by_id = get_player_total_intl_appearances([c["id"] for c in candidates])
        scored = []
        for c in candidates:
            base_score = (intl_selection_score_v3(
                c, _metrics.get(c["id"]), apps_by_id.get(c["id"], 0), nat=country)
                - _intl_low_league_nonstarter_penalty(c, _metrics.get(c["id"])))   # [2026-10 13번 ③]
            fit = _intl_group_fit(c["position"], grp)
            scored.append((base_score * fit, c))
            if _cand_best is not None:
                _prev = _cand_best.get(c["id"])
                if _prev is None or base_score * fit > _prev[0]:
                    _cand_best[c["id"]] = (base_score * fit, c)
        scored.sort(key=lambda t: -t[0])

        # [2026-09 신설, 신민용 확정] 좌우가 한 그룹으로 묶인 그룹
        # (FB=LB/RB, WG=LW/RW)은 각 방향 최소 1명을 먼저 확보한 뒤
        # 나머지를 점수순으로 채운다 — constants.INTL_GROUP_SIDES 주석
        # 참고. 확보는 "그 방향 후보가 실제로 있을 때만" 한다. 정확히
        # 그 포지션인 후보만 세며(인접 포지션은 그 방향을 대신하지
        # 못한다), 순서는 scored가 이미 점수 내림차순이라 각 방향의
        # 최고점 1명이 잡힌다.
        _sides = INTL_GROUP_SIDES.get(grp)
        _take = []
        _take_ids = set()
        if _sides and n >= len(_sides):
            for _side_pos in _sides:
                for _sc, _c in scored:
                    if _c["position"] == _side_pos and _c["id"] not in _take_ids:
                        _take.append(_c)
                        _take_ids.add(_c["id"])
                        break
        for _score, c in scored:
            if len(_take) >= n:
                break
            if c["id"] in _take_ids:
                continue
            _take.append(c)
            _take_ids.add(c["id"])
        for c in _take[:n]:
            picked.append(c)
            used_ids.add(c["id"])
        _grp_picks[grp] = list(_take[:n])
        if _role_groups is not None:
            _role_groups.append((grp, n, scored, [c["id"] for c in _take[:n]]))

    # [2026-09 버그수정, 신민용 리포트: "국대는 무조건 26명 뽑는데 24명
    # 뽑힌 곳도 있다"] 위 루프는 그룹별로 딱 quota_by_group[grp]명씩만
    # 뽑고 끝난다 — 그 나라에 그 그룹 국적자가 목표 인원보다 적으면(예:
    # CB 국적자가 5명 목표에 3명뿐인 소국) 그만큼 모자란 채로 그냥
    # 넘어가고, 다른 그룹에 남는 후보가 있어도 그쪽으로 채워주지
    # 않았다 — 그래서 총원이 26 밑(24명 등)으로 떨어지는 나라가 나왔다.
    # 전체 목표(quota_by_group 합계)에 못 미치면, 포지션 그룹 구분 없이
    # 아직 안 뽑힌 국적자 전원(포지션 무관, 모든 포지션)을 같은 선발
    # 점수(intl_squad_selection_score)로 다시 채점해 부족한 만큼 상위
    # 점수부터 채운다 — 이 시점엔 이미 그룹별 1순위 후보들이 소진된
    # 뒤라 포지션 적합도 배율은 적용하지 않는다(포지션이 조금 겹치더라도
    # 26명을 채우는 쪽이 우선). 그래도 그 나라 전체 국적자가 26명이 안
    # 되면(극단적으로 작은 나라) 있는 만큼만 뽑힌다 — 그 경우는 정상.
    # [2026-11-16 신설] 2단계 — 측면 8칸 재구성. 비측면 그룹 선발은 그대로, 명단 순서도 그룹 순서 그대로.
    _side_rows = [] if _role_groups is not None else None
    _side = _intl_rebuild_side_groups(country, quota_by_group, my_side, _grp_picks, _nat_by_pos, _metrics,
                                      _side_rows)
    if _side is not None:
        _side_new, _side_place = _side
        picked = []
        for grp in quota_by_group:
            if grp in _side_new:
                picked.extend(_side_new[grp])
            else:
                picked.extend(_grp_picks.get(grp, ()))
        used_ids = {c["id"] for c in picked}
        if _role_groups is not None:
            _role_groups = [rg for rg in _role_groups if rg[0] not in _side_new]
        if _cand_best is not None:
            for _c in picked:
                _ps = _side_place.get(_c["id"])
                if _ps is not None and (_c["id"] not in _cand_best or _ps > _cand_best[_c["id"]][0]):
                    _cand_best[_c["id"]] = (_ps, _c)

    target_total = sum(quota_by_group.values())
    shortfall = target_total - len(picked)
    _role_backfill = []
    if shortfall > 0:
        all_positions = list(INTL_POSITION_TO_GROUP.keys())
        # 위 그룹 루프와 같은 이유·같은 순서 재현(이미 읽어둔 _nat_by_pos 재사용).
        backfill_pool = [c for _pos in sorted(set(all_positions))
                         for c in _nat_by_pos.get(_pos, ())
                         if c["id"] not in used_ids]
        if backfill_pool:
            apps_by_id = get_player_total_intl_appearances([c["id"] for c in backfill_pool])
            # 지표는 위에서 나라당 한 번 계산한 것을 그대로 쓴다 — 숏리스트
            # (포지션별 OVR 상위) 밖 선수는 지표가 없어 OVR 기준으로만
            # 채점된다(여기까지 내려온 건 그 나라 국적자가 26명도 안 되는
            # 소국이라, 어차피 있는 대로 다 뽑히는 경로다).
            backfill_pool.sort(key=lambda c: -(intl_selection_score_v3(
                c, _metrics.get(c["id"]), apps_by_id.get(c["id"], 0), nat=country)
                - _intl_low_league_nonstarter_penalty(c, _metrics.get(c["id"]))))   # [2026-10 13번 ③]
            for c in backfill_pool[:shortfall]:
                picked.append(c)
                used_ids.add(c["id"])
                if _role_groups is not None:
                    _role_backfill.append(c)
    if _role_groups is not None:
        _intl_collect_role_pool(_role_groups, _role_backfill, used_ids, role_out)
        if _side_rows:
            role_out.extend(_side_rows)
    if _cand_best is not None:
        # [2026-10 개정, 신민용 요청: "후보 라인에서 뽑힌 선수는 이름만 금색"] 그룹마다
        # 최종 명단에 든 선수 전원 + 빠진 선수 점수 상위 INTL_CALLUP_POOL_PER_BUCKET명을
        # 한 줄로 세운다(순위 = 그 그룹 안 선발 점수 순). 뽑혔는지는 저장하지 않는다 —
        # 화면·기록이 intl_squad로 판정한다(후보탈락 줄도 intl_squad에 없는 경우만).
        _by_bucket = {}
        for _c in picked:
            _b = _INTL_CALLUP_BUCKET_OF.get(_c.get("position") or "")
            if _b:
                _sc = (_cand_best.get(_c["id"]) or (0.0, None))[0]
                _by_bucket.setdefault(_b, []).append((_sc, _c["id"], _c, True))
        _cut_by_bucket = {}
        for _pid, (_sc, _c) in _cand_best.items():
            if _pid in used_ids:
                continue
            _b = _INTL_CALLUP_BUCKET_OF.get(_c.get("position") or "")
            if _b:
                _cut_by_bucket.setdefault(_b, []).append((_sc, _pid, _c, False))
        for _b in INTL_CALLUP_BUCKETS:
            _cut = sorted(_cut_by_bucket.get(_b, ()), key=lambda x: (-x[0], x[1]))
            _lst = sorted(_by_bucket.get(_b, []) + _cut[:INTL_CALLUP_POOL_PER_BUCKET],
                          key=lambda x: (-x[0], x[1]))
            for _rk, (_sc, _pid, _c, _pk) in enumerate(_lst, 1):
                candidates_out.append({"bucket": _b, "rank": _rk, "id": _pid, "score": _sc,
                                       "position": _c.get("position") or "", "picked": _pk})
    return picked


def _intl_collect_role_pool(role_groups, backfill, used_ids, out):
    """[2026-11-15 신설] 선발 그룹별 후보 라인(표시 전용) — _build_intl_squad_by_group의 role_out.
    그룹마다: 그 그룹에서 뽑힌 선수 전원 + 최종적으로 어디에도 안 뽑힌 후보 중 점수 상위
    INTL_CALLUP_POOL_PER_BUCKET명. 다른 그룹에서 뽑힌 선수는 넣지 않는다(그 그룹 카드에 뽑힘으로 나온다).
    정원이 모자라 포지션 무관으로 채운 선수(backfill)는 자기 포지션 그룹 카드에 "보충"으로 넣는다.
    [2026-11-15 개정, 신민용 요청: "LB·RB는 따로, 카드 = 국대에서 쓰는 자리(주포가 RW여도 ST로 뽑히면 ST)"]
    카드는 그룹이 아니라 자리(card) 단위 — _intl_role_card 참고. 뽑힌 선수 전원 + 안 뽑힌 후보 중 자리별 점수 상위
    INTL_CALLUP_POOL_PER_BUCKET명.
    out에 dict(grp, card, quota, rank, id, score, position, fit, picked, via)를 쌓는다."""
    from constants import INTL_POSITION_TO_GROUP
    cards = {}      # card -> {"grp", "quota", "rows": [...], "cut": [...]}
    for grp, n, scored, picked_ids in role_groups:
        _pk = set(picked_ids)
        for sc, c in scored:
            if c["id"] in _pk:
                k = "rows"
            elif c["id"] not in used_ids:
                k = "cut"
            else:
                continue
            cd = cards.setdefault(_intl_role_card(grp, c), {"grp": grp, "quota": n, "rows": [], "cut": []})
            cd[k].append((sc, c, k == "rows", ""))
    for c in backfill:
        grp = INTL_POSITION_TO_GROUP.get(c.get("position") or "")
        if not grp:
            continue
        cd = cards.setdefault(_intl_role_card(grp, c), {"grp": grp, "quota": 0, "rows": [], "cut": []})
        cd["rows"] = [x for x in cd["rows"] if x[1]["id"] != c["id"]]
        cd["cut"] = [x for x in cd["cut"] if x[1]["id"] != c["id"]]
        cd["rows"].append((0.0, c, True, "backfill"))
    for card, cd in cards.items():
        cut = sorted(cd["cut"], key=lambda x: (-x[0], x[1]["id"]))[:INTL_CALLUP_POOL_PER_BUCKET]
        rows = sorted(cd["rows"] + cut, key=lambda x: (x[3] == "backfill", -x[0], x[1]["id"]))
        for rk, (sc, c, pk, via) in enumerate(rows, 1):
            out.append({"grp": cd["grp"], "card": card, "quota": cd["quota"], "rank": rk, "id": c["id"],
                        "score": sc, "position": c.get("position") or "",
                        "fit": _intl_group_fit(c.get("position") or "", cd["grp"]),
                        "picked": pk, "via": via})


def intl_my_callup_role_row(country):
    """[2026-11-15 신설, 신민용 리포트: "최종 국대 인원엔 플레이어가 있는데 후보 라인엔 없다"] 내 선수가 이
    대회 대표팀에 뽑혀 26인을 짤 때 후보 라인에 넣을 내 줄 — 표시 전용. 점수는 내 발탁 판정(_check_selection)과
    같은 식(선발 점수 − 하위리그 비주전 감점 − 감독 관계 감점, × 그 그룹 적합도 — 부상 판정은 대회 일정이 필요해
    여기선 빼고), 자리는 AI와 같은 카드 규칙(_intl_role_card). 내 선수가 없거나 실패하면 None."""
    try:
        from game_engine import get_player
        from constants import INTL_POSITION_TO_GROUP
        p = get_player()
        if not p:
            return None
        my_pos = p.get("position", "ST")
        grp = INTL_POSITION_TO_GROUP.get(my_pos) or next(
            (g for g, tbl in INTL_GROUP_FIT.items() if my_pos in tbl), "CM")
        from database import get_country_nationals_by_position
        _metrics = _intl_metrics_for_country(country, get_country_nationals_by_position(country))
        _pos_stat = _metrics.get(_INTL_POS_STAT_KEY) or {}
        cand = {"ovr": p.get("ovr", 0), "position": my_pos, "club_tier": p.get("current_tier", 1),
                "club_country": _my_club_country(p)}
        _m = _my_selection_metrics(p, _pos_stat)
        rel = p.get("manager_relation", 50)
        pen = 8.0 if rel < 30 else (3.0 if rel < 50 else 0.0)
        fit = _intl_group_fit(my_pos, grp)
        score = (intl_selection_score_v3(cand, _m, appearances=_my_total_intl_appearances(), nat=country)
                 - pen - _intl_low_league_nonstarter_penalty(cand, _m)) * fit
        return {"grp": grp, "card": _intl_role_card(grp, {"position": my_pos, "foot": p.get("foot")}),
                "quota": 0, "rank": 0, "id": -1, "score": score, "position": my_pos, "fit": fit,
                "picked": True, "via": ""}
    except Exception:
        return None


# [2026-11-15] 선발 그룹 → 후보 라인 카드(국대에서 쓰는 자리). 좌우가 묶인 그룹은 자기 포지션이 그 그룹의 핵심
# 포지션이면 그 자리, 아니면(예: CB가 풀백 경쟁, ST가 윙 경쟁) 주발로 왼쪽/오른쪽(왼발 → 왼쪽, 오른발·양발 → 오른쪽).
_INTL_ROLE_CARD_SINGLE = {"GK": "GK", "CB": "CB", "AM": "CAM", "ST": "ST"}
_INTL_ROLE_CARD_SIDES = {"FB": ("LB", "RB"), "WG": ("LW", "RW")}


def _intl_role_card(grp, c):
    pos = c.get("position") or ""
    if grp in _INTL_ROLE_CARD_SINGLE:
        return _INTL_ROLE_CARD_SINGLE[grp]
    if grp in _INTL_ROLE_CARD_SIDES:
        left, right = _INTL_ROLE_CARD_SIDES[grp]
        if pos in (left, right):
            return pos
        return left if (c.get("foot") or "") == "왼발" else right
    if grp == "CM":
        return "CDM" if pos == "CDM" else "CM"
    return grp


def _intl_ovr_gap_penalty(ovr, real_squad_ovr):
    """[2026-07 재설계, 신민용 지적: "OVR 컷은 좋은 아이디어지만 하드컷
    보다는 평균과의 격차에 따라 단계적으로 문턱이 낮아지는 게 현실적이다
    — 88.4는 절대 못 뽑히는 게 아니니까"] 하드컷(딱 잘라 탈락) 대신
    평균과의 gap을 5단계로 나눠 선발점수에서 깎는 정도를 조절한다.
    "후보 자격을 아예 박탈"하는 게 아니라 "경쟁에서 불리하게 만드는"
    방식이라, 폼이 특출나면(아래 형식 경쟁에서) 여전히 역전 가능하다.

      평균+2 이상   → 0점 감점    (무조건 후보)
      평균 ~ +2     → 1점 감점    (대부분 후보)
      평균-2 ~ 0    → 6점 감점    (폼이 좋아야 후보)
      평균-5 ~ -2   → 14점 감점   (특수한 경우만)
      평균-5 미만   → 30점 감점   (거의 불가능하지만 절대불가는 아님)
    """
    if real_squad_ovr is None:
        return 0.0
    gap = ovr - real_squad_ovr
    if gap >= 2:
        return 0.0
    elif gap >= 0:
        return 1.0
    elif gap >= -2:
        return 6.0
    elif gap >= -5:
        return 14.0
    else:
        return 30.0


# ── [2026-10 신설, 신민용 확정 — 국대 부상 소집 규칙] ─────────────────────────
# 부상 판정은 "그 대회에서 실제로 뛸 수 있는가"를 일정으로 본다(예전: 부상이면 −15 고정).
#   · 회복 처리일 = 오늘 + 남은 부상 일수(injury_weeks — 이름과 달리 '일' 단위). 그날
#     경기는 이미 결장 처리되므로 출전 가능한 첫날은 그 다음 날 → "경기일 > 회복 처리일".
#   · 대회 마지막 날까지 뛸 경기가 없으면(회복 처리일 ≥ 대회 마지막 경기일) 발탁 제외.
#   · 첫 경기 전 회복이면 감점 0. 그 사이면 15 × (놓치는 내 조별·예선 경기 수 + 토너먼트
#     첫 경기까지 놓치면 1) ÷ (내 조별·예선 경기 수 + 토너먼트가 있으면 1), 최대 15.
#     토너먼트(조별·예선 외 단계)가 없는 대회는 그 항을 0으로 둔다.
#   · 적용: 본선·대륙컵·예선(발탁창 수락 = 감점 경쟁, 자동 발탁 = 제외 여부만).
#     친선전·U-23 올림픽은 이번 범위 밖. AI 선수는 개인 부상 상태가 없어 해당 없음.
#   · 소집 후 부상: 대회 마지막 날 전 회복이면 유지(복귀 전 경기만 결장), 아니면 소집 해제.
#     대회 시작 후 해제는 대체 발탁 없이 25명 유지(명단 생성 전이면 AI가 26명으로 자동 구성).
INTL_INJURY_RELEASE_RESULT = "부상 소집 해제"
INTL_INJURY_EXCLUDE_RESULT = "부상 제외"


def _is_groupish_stage(stage):
    """조별리그·예선 단계면 True(토너먼트 단계가 아님)."""
    stage = stage or ""
    return stage == "group" or stage.startswith("qual")


def _my_injury_return_day(p):
    """부상 중이면 회복 처리일(오늘 + 남은 일수), 아니면 None."""
    if not p or not p.get("injured"):
        return None
    from game_engine import get_state
    st = get_state() or {}
    return (st.get("current_day") or 0) + int(p.get("injury_weeks") or 0)


def _refresh_my_status(t):
    """주 초에 읽어 둔 대회 dict의 my_selected·my_result를 DB 최신값으로 갱신한 사본."""
    try:
        conn = get_conn()
        try:
            r = conn.execute("SELECT my_selected, my_result FROM intl_tournaments WHERE id=?",
                             (t["id"],)).fetchone()
        finally:
            conn.close()
        if r:
            t = dict(t)
            t["my_selected"] = r["my_selected"]
            t["my_result"] = r["my_result"]
    except Exception:
        pass
    return t


def _tournament_injury_eval(tournament_id, nat, return_day):
    """→ ("ok", 0.0) / ("penalty", 감점) / ("exclude", None). 일정이 없으면 ("ok", 0.0)."""
    if return_day is None or not tournament_id:
        return ("ok", 0.0)
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT stage, day, week, home, away FROM intl_matches WHERE tournament_id=?",
            (tournament_id,)).fetchall()
    finally:
        conn.close()
    sched = []
    for r in rows:
        d = r["day"] or (week_to_day(r["week"]) if r["week"] else 0)
        if d:
            sched.append((r["stage"], d, r["home"], r["away"]))
    if not sched:
        return ("ok", 0.0)
    last_day = max(d for _, d, _, _ in sched)
    if return_day >= last_day:
        return ("exclude", None)
    my_group = sorted(d for st_, d, h, a in sched if _is_groupish_stage(st_) and nat in (h, a))
    ko_days = [d for st_, d, _, _ in sched if not _is_groupish_stage(st_)]
    first_day = my_group[0] if my_group else (min(ko_days) if ko_days else last_day)
    if return_day < first_day:
        return ("ok", 0.0)
    missed = sum(1 for d in my_group if d <= return_day)
    denom = len(my_group) + (1 if ko_days else 0)
    if ko_days and return_day >= min(ko_days):
        missed += 1
    pen = 15.0 * missed / denom if denom else 15.0
    return ("penalty", round(min(15.0, pen), 2))


def enforce_injury_on_auto_callups(year):
    """대회 생성 직후 호출 — 발탁창 없이 자동 발탁(my_selected=1)된 대회는 선발점수
    경쟁을 다시 하지 않고(예선 통과로 이미 검증), 대회 마지막 날까지 회복 못 할 때만
    제외한다(신민용 확정 3번)."""
    from game_engine import get_player, add_log
    p = get_player()
    rd = _my_injury_return_day(p)
    if rd is None:
        return
    conn = get_conn()
    try:
        ts = [dict(r) for r in conn.execute(
            "SELECT * FROM intl_tournaments WHERE year=? AND my_selected=1 AND status!='done' "
            "AND COALESCE(my_result,'')=''", (year,))]
    finally:
        conn.close()
    for t in ts:
        if t.get("kind") in ("oly_qual", "olympic"):
            continue
        nat = _my_nat(t, p)
        if _tournament_injury_eval(t["id"], nat, rd)[0] != "exclude":
            continue
        conn = get_conn()
        conn.execute("UPDATE intl_tournaments SET my_selected=2, my_result=? WHERE id=?",
                     (INTL_INJURY_EXCLUDE_RESULT, t["id"]))
        conn.commit(); conn.close()
        add_log(f"🚑 부상(회복까지 {p.get('injury_weeks')}일) — {nat} {t['name']} 기간 안에 복귀할 수 없어 "
                f"대표팀 발탁에서 제외됐습니다.", "event")


def _injury_replacement_callup(conn, tournament_id, nat, my_position):
    """[첫 경기 전 소집 해제] 이미 저장된 명단(나 때문에 AI 25명)에 한 자리를 채운다 —
    26인 선발 때 같은 포지션 그룹에서 탈락한 후보(intl_callup_pool) 중 최상위, 없으면
    전체 후보 최상위. 명단이 아직 없으면(첫 경기 때 생성) 아무것도 안 한다 — 그때는
    my_selected가 1이 아니라 AI 26명으로 뽑힌다. 반환: 대체 선수 dict 또는 None."""
    n = conn.execute("SELECT COUNT(*) FROM intl_squad WHERE tournament_id=? AND country=?",
                     (tournament_id, nat)).fetchone()[0]
    if not n:
        return None
    bucket = _INTL_CALLUP_BUCKET_OF.get(my_position or "")
    cands = conn.execute(
        """SELECT cp.player_id, cp.bucket, cp.rank, cp.score, ap.name, ap.position, ap.ovr
           FROM intl_callup_pool cp JOIN ai_players ap ON ap.id = cp.player_id
           WHERE cp.tournament_id=? AND cp.country=?
             AND cp.player_id NOT IN (SELECT player_id FROM intl_squad WHERE tournament_id=? AND country=?)
           ORDER BY (cp.bucket = ?) DESC, cp.rank ASC, cp.score DESC""",
        (tournament_id, nat, tournament_id, nat, bucket or "")).fetchall()
    if not cands:
        return None
    # [2026-11-16] 내 자리가 측면 칸이면 같은 쪽 전문 → (없을 때만) 대체 버킷, 아니면 측면 버킷 제외(좌우 2:2 유지).
    _c_rows = [dict(r) for r in cands]
    _pick = intl_pick_refill(_c_rows, my_position, my_bucket=bucket, n=1)
    if not _pick:
        return None
    r = next(x for x in _c_rows if x["player_id"] == _pick[0])
    conn.execute("INSERT OR IGNORE INTO intl_squad(tournament_id, country, player_id, appearances, position) "
                 "VALUES (?,?,?,0,?)", (tournament_id, nat, r["player_id"], r["position"] or ""))
    # 후보군 표에서는 뺀다 — 이제 "후보 탈락"이 아니라 최종 명단이다.
    conn.execute("DELETE FROM intl_callup_pool WHERE tournament_id=? AND country=? AND player_id=?",
                 (tournament_id, nat, r["player_id"]))
    # [2026-11-16] 측면 칸을 채웠으면 후보 라인 그 칸 카드에도 남긴다(표시·검증용).
    if my_position in INTL_SIDE_BUCKETS:
        try:
            conn.execute(
                "INSERT INTO intl_callup_role_pool(tournament_id, country, grp, quota, rank, player_id, "
                "score, position, fit, picked, via, card) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(tournament_id, country, grp, player_id) DO UPDATE SET picked=1, via=excluded.via, "
                "card=excluded.card, quota=excluded.quota",
                (tournament_id, nat, _INTL_SIDE_GROUP_OF[my_position], INTL_SIDE_PER_SLOT, 99, r["player_id"],
                 0.0, r.get("position") or "", None, 1, "injury_fill", my_position))
        except Exception:
            pass
    return r


def on_my_injury():
    """[소집 후 부상] 내 선수가 부상당한 직후 호출(game_engine._apply_injury 등). 출전 확정
    (my_selected=1)이고 아직 내 성적이 확정되지 않은 대회 중, 대회 마지막 날까지 회복할 수
    없는 대회는 소집 해제한다. 대회 첫 경기 전이면 같은 포지션 후보로 한 자리를 채워 26명을
    맞추고(명단이 아직 없으면 생성 때 AI 26명), 대회가 시작된 뒤면 대체 없이 25명으로 간다."""
    from game_engine import get_player, add_log, get_state
    p = get_player()
    rd = _my_injury_return_day(p)
    if rd is None:
        return
    year = (get_state() or {}).get("current_year")
    conn = get_conn()
    try:
        ts = [dict(r) for r in conn.execute(
            "SELECT * FROM intl_tournaments WHERE year=? AND my_selected=1 AND status!='done' "
            "AND COALESCE(my_result,'')=''", (year,))]
    finally:
        conn.close()
    for t in ts:
        if t.get("kind") in ("oly_qual", "olympic"):
            continue
        nat = _my_nat(t, p)
        if _tournament_injury_eval(t["id"], nat, rd)[0] != "exclude":
            continue
        conn = get_conn()
        agg = conn.execute(
            """SELECT COUNT(*) caps, COALESCE(SUM(my_goals),0) g, COALESCE(SUM(my_assists),0) a,
                      COALESCE(AVG(my_rating),0) r
               FROM intl_matches WHERE tournament_id=? AND my_played=1""", (t["id"],)).fetchone()
        conn.execute("UPDATE intl_tournaments SET my_selected=2, my_result=? WHERE id=?",
                     (INTL_INJURY_RELEASE_RESULT, t["id"]))
        _started = conn.execute("SELECT COUNT(*) FROM intl_matches WHERE tournament_id=? AND home_score>=0",
                                (t["id"],)).fetchone()[0]
        _repl = None if _started else _injury_replacement_callup(conn, t["id"], nat, p.get("position"))
        conn.execute("""INSERT INTO intl_history(year, competition, team_name, result,
                                                 goals, assists, caps, rating)
                        VALUES(?,?,?,?,?,?,?,?)""",
                     (t["year"], t["name"], nat, INTL_INJURY_RELEASE_RESULT,
                      agg["g"], agg["a"], agg["caps"], round(agg["r"], 2) if agg["caps"] else 0))
        conn.commit(); conn.close()
        add_log(f"🚑 부상(회복까지 {p.get('injury_weeks')}일)으로 {nat} {t['name']} 대표팀 소집이 "
                f"해제됐습니다. (출전 {agg['caps']}경기)"
                + (f" — 대체 발탁: {_repl['name']}({_repl['position']}, OVR {_repl['ovr']})" if _repl
                   else (" — 대회가 이미 시작돼 대체 발탁 없음" if _started else "")), "event")
        if _repl:
            _invalidate_real_squad_ovr_cache()


def _check_selection(p, my_grade, country="", continent="", tournament_id=None):
    """국가대표 선발 판정 — [2026-07 전면 재설계, 신민용 확정] "OVR이 그
    나라 평균과 비슷하면 무조건 뽑힌다"는 절대 문턱 방식에서, 실제
    국가대표처럼 포지션별 정원(23인 = GK3/DF8/MF8/FW4) 안에서 동포지션
    후보들과 경쟁하는 방식으로 바꿨다. 같은 포지션에 나보다 잘하는 동포
    선수가 이미 정원만큼 있으면, 내 OVR이 웬만큼 높아도 밀릴 수 있다
    (실제로 그렇듯이).

    [2026-09 재설계 v3] 선발점수는 이제 AI 26인 선발
    (_build_intl_squad_by_group)과 **완전히 같은** intl_selection_score_v3
    (OVR + 출전·역할·생산성·최근폼·강한상대·무대·경험·멀티포지션 + 부수
    보정)이다 — 예전의 독자 공식(OVR×45% + 정규화폼×55%)과 AI 폼 난수
    추정(_estimate_ai_season)은 _check_selection_legacy_v2에 원본 그대로
    보존만 해두고 더 이상 쓰지 않는다. 자세한 설계 근거는 "국가대표 선발
    v3" 섹션 주석, 나/AI 지표의 불가피한 비대칭은 _my_selection_metrics
    주석 참고.

    그 외 구조는 그대로다:
      - 포지션 그룹(GK/DF/MF/FW)별 정원(INTL_SQUAD_QUOTA) 안에서 동포지션
        AI 후보 전원과 점수 경쟁 → 정원 안에 들면 선발.
      - 기록에 안 남는 정보(장기부상 −15, 감독불화 −3~−8)는 여전히
        선발점수에서 직접 깎는다. "출장시간 부족 −6"만 제거했다 — v3의
        출전 보정이 같은 정보를 더 정교하게 반영해 이중 감점이 되므로.
      - 정원 경계(마지노선, INTL_SELECTION_MARGIN=3점 이내 차이)에서는
        25% 확률로 순위가 뒤집힐 수 있다.

    [2026-09 v3 추가 수정 — 정원 분류도 AI와 통일] 예전엔 내 선수만
    4분류(INTL_SQUAD_QUOTA: GK3/DF8/MF8/FW4 = 23인)로 경쟁했는데, 실제
    26인 선발은 7분류(INTL_SQUAD_GROUP_QUOTA: GK3/CB5/FB4/CM6/AM2/WG4/ST2
    = 26인)를 쓴다. 예를 들어 내가 ST면 나는 "FW 4자리"를 놓고 LW/RW까지
    포함한 후보 전원과 싸우는데, 정작 AI는 그 선수들을 WG 4 + ST 2 = 6
    자리에 나눠 뽑고 있었다 — 내 선수만 자리가 좁은 구조적 불이익이다.
    이제 내 포지션이 속한 그룹(INTL_POSITION_TO_GROUP)의 정원으로,
    그 그룹의 후보 풀·포지션 적합도 배율까지 AI와 똑같이 적용해 겨룬다."""
    # [2026-10 병역 7단계] 군인은 국가대표에 뽑히지 않는다.
    if p and (p.get("military_status") or "") == "serving":
        return []
    from constants import (MIN_INTL_CALLUP_AGE, INTL_POSITION_GROUPS, INTL_GROUP_FIT,
                           INTL_SQUAD_GROUP_QUOTA, INTL_POSITION_TO_GROUP)
    if p.get("age", 0) < MIN_INTL_CALLUP_AGE:
        return False

    my_pos = p.get("position", "ST")
    my_grp = INTL_POSITION_TO_GROUP.get(my_pos)
    if not my_grp:
        # 포메이션 전용 슬롯(LM/RM 등)으로 등록된 예외 — 가장 가까운
        # 그룹으로 폴백한다(적합도 표에 그 포지션이 있는 첫 그룹).
        my_grp = next((g for g, tbl in INTL_GROUP_FIT.items() if my_pos in tbl), "CM")
    group_members = list(INTL_POSITION_GROUPS.get(my_grp, [])) + \
        list(INTL_GROUP_FIT.get(my_grp, {}).keys())

    nat = country or p.get("nationality", "")

    if _v4_on() and nat:
        # [2026-11 v4] AI 26인과 같은 후보 목록·같은 점수식·같은 구성 규칙으로 26명을 짜서, 내가 들면 발탁.
        _me = _v4_my_candidate(p, nat, tournament_id)
        if _me is None:
            return False
        from squad import intl_squad_v4 as _v4
        from constants import INTL_SQUAD_TOTAL
        _cands_me = list(_v4_candidates(nat)) + [_me]
        _size = intl_size_for(tournament_id)
        _res = _v4.build_squad(_cands_me, _size,
                               style=_v4_style(nat, tournament_id))
        # [2026-11-21 채택] AI 26인과 같은 측면 보정(나도 일반 후보로 경쟁)
        if _size >= INTL_SQUAD_TOTAL:
            _res = _v4_side_balance(_res, _cands_me, country=nat, path="my_check",
                                    style=_v4_style(nat, tournament_id))
        return any(c["id"] == -1 for c in _res["squad"])

    quota = INTL_SQUAD_GROUP_QUOTA.get(my_grp, 4)

    # ── [2026-09 재설계 v3] AI 26인 선발과 같은 기준으로 통일 ──────────
    # 예전 구조는 여기만 독자 공식(OVR×0.45 + 정규화폼×0.55)을 썼고, AI
    # 후보의 폼도 _estimate_ai_season 난수 추정으로 즉석 생성했다 —
    # _build_intl_squad_by_group(실제 26인을 뽑는 함수)이 v2로 바뀐 뒤에도
    # 이 함수만 예전 공식으로 남아 있었고(그 함수 주석에 "별도 과제"로
    # 명시돼 있었다), 그래서 "AI는 이 기준으로 뽑히는데 나는 저 기준으로
    # 판정된다"는 이중 기준이 계속 남아 있었다. 이제 둘 다
    # intl_selection_score_v3(OVR + 출전·역할·생산성·최근폼·강한상대·무대·
    # 경험·멀티포지션 + 부수 보정) 하나만 쓴다.
    #
    # 포지션 정원(INTL_SQUAD_QUOTA: GK/DF/MF/FW 4분류)과 마지노선 25%
    # 뒤집기는 기존 구조를 그대로 유지한다 — 바뀐 건 "점수를 어떻게
    # 매기는가"뿐이다.
    from database import get_country_nationals_by_position, get_player_total_intl_appearances
    _nat_by_pos = get_country_nationals_by_position(nat) if nat else {}
    _metrics = _intl_metrics_for_country(nat, _nat_by_pos) if nat else {}
    _pos_stat = _metrics.get(_INTL_POS_STAT_KEY) or {}
    ai_cands = [c for _pos in group_members for c in _nat_by_pos.get(_pos, ())]
    _apps = get_player_total_intl_appearances([c["id"] for c in ai_cands])

    my_ovr = p.get("ovr", 0)

    # [2026-09 v3] _intl_ovr_gap_penalty(그 나라 평균 대비 격차 5단계
    # 감점)는 이 경로에서 제거했다.
    #   · 애초에 이 함수는 v2 시절 _check_selection에만 있었고, 실제 26인을
    #     뽑는 _build_intl_squad_by_group은 한 번도 쓰지 않는다 — 즉 나한테만
    #     걸리는 잣대였다.
    #   · 감점 폭이 −30까지라 v3 보정(−17~+8) 전체를 압도한다. 실측: 대한민국
    #     (국대평균 86.64) ST 후보 점수가 OVR84 → 74.2, OVR82 → 72.4,
    #     OVR80 → 53.8로 "평균−5"에서 절벽이 생겼다. 그러면 v3의 핵심
    #     목표(OVR은 낮아도 매 경기 뛰며 생산하는 하위팀 에이스가 올라온다)가
    #     그 절벽 아래에서 통째로 무력화된다 — 실제로 AI 26인에는 OVR74
    #     핵심(40경기 15골)이 뽑히는데, 같은 프로필의 내 선수는 −30을 맞는
    #     비대칭이 생긴다.
    #   · 대체 장치는 이미 있다 — 경쟁 자체다. 그 나라 그 그룹 정원이 이미
    #     더 좋은 후보로 차 있으면 점수 비교에서 그냥 밀린다(인위적 절벽 없이).
    # 페널티(선발점수 직접 감점) — 기존 항목 중 "출장시간 부족 −6"만
    # 제거했다. v3의 출전 보정(−12 ~ +1.5)이 같은 정보를 이미, 더 정교하게
    # 반영하므로 이중 감점이 된다. 부상·감독불화는 기록에 안 남는 정보라
    # 그대로 유지한다.
    penalty = 0.0
    # [2026-10 국대 부상 소집 규칙] 고정 −15 대신 그 대회 일정 기준 판정(위 헬퍼 주석 참고).
    # 대회를 모르는 호출(대회 생성 시점의 후보 거르기)에선 부상을 보지 않는다 — 발탁창 수락
    # (choose_national_team)이 대회 일정으로 다시 판정하고, 자동 발탁은
    # enforce_injury_on_auto_callups가 제외 여부만 본다.
    if p.get("injured") and tournament_id:
        _inj_st, _inj_pen = _tournament_injury_eval(tournament_id, nat, _my_injury_return_day(p))
        if _inj_st == "exclude":
            return False
        penalty += _inj_pen
    rel = p.get("manager_relation", 50)
    if rel < 30:
        penalty += 8.0
    elif rel < 50:
        penalty += 3.0
    my_cand = {"ovr": my_ovr, "position": my_pos,
               "club_tier": p.get("current_tier", 1),
               "club_country": _my_club_country(p)}
    # 포지션 적합도 배율도 AI 선발과 같은 방식으로 곱한다(_build_intl_squad_
    # by_group과 동일) — 내가 그 그룹의 핵심 포지션이면 1.00.
    _my_m = _my_selection_metrics(p, _pos_stat)
    my_score = (intl_selection_score_v3(
        my_cand, _my_m,
        appearances=_my_total_intl_appearances(), nat=nat,
    ) - penalty - _intl_low_league_nonstarter_penalty(my_cand, _my_m)) * _intl_group_fit(my_pos, my_grp)

    # [2026-10 13번 ③] AI 후보도 _build_intl_squad_by_group과 같은 규칙으로 채점한다.
    ai_scores = sorted(
        ((intl_selection_score_v3(c, _metrics.get(c["id"]), _apps.get(c["id"], 0), nat=nat)
          - _intl_low_league_nonstarter_penalty(c, _metrics.get(c["id"])))
         * _intl_group_fit(c["position"], my_grp)
         for c in ai_cands), reverse=True)

    if len(ai_scores) < quota:
        return True  # 그 포지션에 나 포함해도 정원이 안 찬 나라 — 자동 선발

    boundary_top = ai_scores[quota - 1] if quota - 1 < len(ai_scores) else -999
    boundary_bottom = ai_scores[quota] if quota < len(ai_scores) else -999
    my_rank = 1 + sum(1 for s in ai_scores if s > my_score)

    if my_rank <= quota:
        if my_rank == quota and (boundary_top - boundary_bottom) <= INTL_SELECTION_MARGIN:
            return random.random() < 0.75   # 마지노선 접전 — 25% 확률로 밀려남
        return True
    else:
        if my_rank == quota + 1 and (boundary_top - boundary_bottom) <= INTL_SELECTION_MARGIN:
            return random.random() < 0.25   # 마지노선 접전 — 25% 확률로 발탁
        return False


def _my_total_intl_appearances():
    """내 선수의 대표팀 통산 출전 — AI의 get_player_total_intl_appearances와
    같은 의미의 값을 intl_history에서 센다(내 기록은 intl_squad가 아니라
    이쪽에 남는다). 조회가 실패하면 0(경험 보너스 없음)."""
    try:
        conn = get_conn()
        try:
            row = conn.execute(
                "SELECT competition, caps FROM intl_history").fetchall()
        finally:
            conn.close()
        # [2026-10] U-23 올림픽 기록(대회 이름으로 판정)은 A매치 경험이 아니다.
        from competition.olympics import is_olympic_name as _is_oly_name
        return sum((r["caps"] or 0) for r in row if not _is_oly_name(r["competition"]))
    except Exception:
        return 0


def _check_selection_legacy_v2(p, my_grade, country="", continent=""):
    """[2026-09 보존] v3 이전(OVR×0.45 + 정규화폼×0.55) 판정 로직 — 지금은
    호출되지 않는다. v3 결과가 이상할 때 같은 세이브로 즉시 대조해볼 수
    있도록 원본 그대로 남겨둔다(삭제하면 비교 기준이 사라진다)."""
    from constants import MIN_INTL_CALLUP_AGE
    if p.get("age", 0) < MIN_INTL_CALLUP_AGE:
        return False

    my_pos = p.get("position", "ST")
    if my_pos in GK_POS:
        pos_group, group_members = "GK", GK_POS
    elif my_pos in DF_POS:
        pos_group, group_members = "DF", DF_POS
    elif my_pos in MF_POS:
        pos_group, group_members = "MF", MF_POS
    else:
        pos_group, group_members = "FW", FW_POS

    nat = country or p.get("nationality", "")
    _real_squad_ovr = _get_real_squad_ovr(nat) if nat else None
    quota = INTL_SQUAD_QUOTA.get(pos_group, 4)

    _league_grade_team = get_league_grade(country, my_grade)
    team_avg = GRADE_TEAM_OVR.get(my_grade, 45) + \
        get_country_ovr_bonus(country, _league_grade_team, continent)

    # 그 나라 동포지션 AI 후보 전원 수집 + 폼 추정 (+ 실제 소속 리그 부수)
    # [2026-07 재설계] AI 후보 쪽도 SQL로 아예 걸러내지 않는다 — 나만
    # 경쟁에서 불리해지고 AI는 무조건 후보 자격을 유지하는 비대칭을
    # 피하기 위해, 아래 ai_scores 계산에서 동일한 그라데이션 감점을
    # 각 AI 후보의 OVR 기준으로 적용한다(경쟁 자체에서 자연스럽게 밀림).
    conn = get_conn()
    ph = ",".join("'%s'" % pp for pp in group_members)
    # [2026-09 수정, database.py true_nationality 컬럼 주석 참고] 내
    # 선수와 경쟁하는 "동포 AI 후보 풀"도 nationality 대신 true_nationality로
    # 걸러야 한다 — 그렇지 않으면 클럽 쿼터 전환으로 "국적만 바뀐" AI가
    # 경쟁 풀에 섞여 들어와(또는 원래 그 나라 선수인데 빠져서) 내 선수의
    # 국대 발탁 여부가 실제와 다르게 판정될 수 있다.
    rows = conn.execute(
        f"""SELECT ap.id, ap.ovr, ap.position, ap.sub_role, ap.age, l.tier AS tier
            FROM ai_players ap
            LEFT JOIN teams t ON ap.team_id = t.id
            LEFT JOIN leagues l ON t.league_id = l.id
            WHERE ap.true_nationality=? AND ap.position IN ({ph})""", (nat,)).fetchall()
    conn.close()
    from game_engine import _estimate_ai_season, _estimate_ai_clean_sheets, _calc_clean_sheets_for_player
    raw_by_id, ovr_by_id, tier_by_id = {}, {}, {}
    for r in rows:
        # [2026-07 버그수정, 신민용 리포트: "K2/K3에서만 뛴 선수가 국가대표
        # 로 너무 쉽게 뽑힌다"] _estimate_ai_season/_estimate_ai_clean_sheets에
        # full_season_matches를 안 넘겨서 기본값 14로 계산되고 있었다 —
        # 반면 내 선수의 폼은 실제 풀시즌(보통 30~38경기) 누적치를 그대로
        # 쓴다. 즉 AI 동포 후보 전원의 추정 생산량이 실제의 1/3 수준으로
        # 깎인 채 나(전체 시즌 실측치)와 비교됐다 — 그 결과 내 폼이 OVR
        # 90대 AI보다도 항상 정규화 최고점(100)을 받아버려서, 부수 페널티
        # 정도로는 이 격차를 절대 못 뒤집었다. 38경기(리그 대표 기준,
        # GOALS_PER_GAME_FOR_TITLE 등 다른 곳에서 쓰는 기준과 동일)로
        # 맞춰서 AI도 나와 동일한 '풀시즌' 기준으로 비교되게 한다.
        g, a, rt = _estimate_ai_season(r["ovr"], r["position"], team_avg, team_avg, r["sub_role"],
                                        full_season_matches=38)
        cs = _estimate_ai_clean_sheets(r["position"], r["ovr"], team_avg, team_avg, 38) if pos_group == "GK" else 0
        raw_by_id[r["id"]] = _intl_form_raw(r["position"], g, a, rt, cs)
        ovr_by_id[r["id"]] = r["ovr"]
        tier_by_id[r["id"]] = r["tier"] or 1   # 팀 정보 없음(드묾) → 무페널티 폴백

    # 내 폼(실제 이번 시즌 기록)
    # [2026-07 버그수정, 신민용 리포트: "발롱도르 5회 FIFA/UEFA 올해의
    # 선수인 선수가 국가대표에 단 한 번도 못 뽑힌다"] 월드컵 예선은 시즌
    # 중간(INTL_QUAL_START_DAY, 클럽 시즌의 약 60% 지점)에 열리는데, 이
    # 시점의 내 season_goals/season_assists는 '그 시즌 지금까지 누적치'
    # (아직 시즌 안 끝남)인 반면, AI 동포 후보는 _estimate_ai_season이
    # 처음부터 풀시즌(38경기) 기준으로 추정된다 — 즉 내 폼만 시즌 중간
    # 스냅샷과 AI의 풀시즌 추정치를 그대로 비교하는 규격 불일치가 있었다.
    # 아무리 압도적인 시즌을 보내고 있어도 시즌이 덜 끝났다는 이유만으로
    # 골/어시 누적치가 AI보다 항상 낮게 나와 선발점수가 부당하게 깎였다.
    # 지금까지 뛴 경기 수 기준으로 38경기(AI와 동일한 풀시즌 기준) 페이스로
    # 환산해서 비교한다 — 평점(rating)은 총량이 아니라 평균이라 이미
    # 시즌 길이와 무관하므로 그대로 둔다.
    _rc = p.get("season_rating_cnt", 0)
    my_avg_rating = (p.get("season_rating_sum", 0) / _rc) if _rc > 0 else 6.0
    my_cs = _calc_clean_sheets_for_player(p) if pos_group == "GK" else 0
    _played_so_far = p.get("season_matches", 0)
    if 0 < _played_so_far < 38:
        _pace = 38.0 / _played_so_far
        _my_g = p.get("season_goals", 0) * _pace
        _my_a = p.get("season_assists", 0) * _pace
        if pos_group == "GK":
            my_cs = my_cs * _pace
    else:
        _my_g = p.get("season_goals", 0)
        _my_a = p.get("season_assists", 0)
    my_raw = _intl_form_raw(my_pos, _my_g, _my_a, my_avg_rating, my_cs)

    norm_by_id, my_norm = _normalize_form(raw_by_id, id(p), my_raw)

    # 페널티(선발점수 직접 감점 — 예전처럼 임계값 상향이 아님)
    penalty = 0.0
    if p.get("injured"):
        penalty += 15.0
    rel = p.get("manager_relation", 50)
    if rel < 30:
        penalty += 8.0
    elif rel < 50:
        penalty += 3.0
    if p.get("season_matches", 0) < 10:
        penalty += 6.0
    penalty -= _intl_tier_penalty(p.get("current_tier", 1))   # 마이너스 페널티를 더하는 형태이므로 부호 반전
    penalty += _intl_ovr_gap_penalty(p.get("ovr", 0), _real_squad_ovr)

    my_ovr = p.get("ovr", 0)
    my_score = my_ovr * 0.45 + my_norm * 0.55 - penalty
    ai_scores = sorted((ovr_by_id[k] * 0.45 + norm_by_id[k] * 0.55 + _intl_tier_penalty(tier_by_id.get(k, 1))
                        - _intl_ovr_gap_penalty(ovr_by_id[k], _real_squad_ovr)
                        for k in raw_by_id), reverse=True)

    if len(ai_scores) < quota:
        return True  # 그 포지션에 나 포함해도 정원이 안 찬 나라 — 자동 선발

    boundary_top = ai_scores[quota - 1] if quota - 1 < len(ai_scores) else -999
    boundary_bottom = ai_scores[quota] if quota < len(ai_scores) else -999
    my_rank = 1 + sum(1 for s in ai_scores if s > my_score)

    if my_rank <= quota:
        if my_rank == quota and (boundary_top - boundary_bottom) <= INTL_SELECTION_MARGIN:
            return random.random() < 0.75   # 마지노선 접전 — 25% 확률로 밀려남
        return True
    else:
        if my_rank == quota + 1 and (boundary_top - boundary_bottom) <= INTL_SELECTION_MARGIN:
            return random.random() < 0.25   # 마지노선 접전 — 25% 확률로 발탁
        return False


def _qualify_world(year=0, p=None, my_nats=None, nat_info=None):
    """5개 대륙 연맹(2026-09부터 남미/북미 분리)의 예선 결과(qual_results)를
    조합해 본선 진출국 확정.

    - 예선 결과가 있는 연맹: qual_results에서 읽어 그대로 사용
    - 예선 결과가 없는 연맹(이전 세이브 호환 등): 등급 기반 랜덤 선발
    - 쿼터 합산이 본선 팀 수(32 or 48)와 맞지 않으면 부족분을 랜덤으로 보충

    [2026-09 정리, 신민용 리포트 조사 중 발견] 예전엔 여기서 전세계
    countries(약 200개국) 전체에 대해 _nat_team_ovr(fast=True)로 OVR/qual
    점수를 미리 계산해뒀었다 — "예선 결과 없는 연맹은 이 값으로 랜덤
    보충"하던 구식 폴백용이었는데, 그 폴백 자체가 "예선 결과 누락은
    오류(RuntimeError)"로 바뀐 뒤에도 이 계산 루프만 남아 매번 전세계를
    돌면서 결과를 그냥 버리고 있었다(아래 어디서도 all_countries를 다시
    안 씀) — 완전한 데드 코드라 제거.

    [2026-09 수정] p/my_nats/nat_info를 받아 _apply_my_ovr_to_qual_rows를
    적용한다 — _save_qual_results가 qual_results를 최종 확정할 때(fast=False
    accurate 재계산)는 예선 단계의 "내 OVR 반영분"이 다시 빠지므로, 본선
    진출국 목록(entries의 기준값)을 만드는 여기서 한 번 더 걸어준다."""
    _tier = wc_tier(year)
    quota_map = WC_QUOTA_BY_TIER[_tier]
    n_teams   = WC_TEAMS_BY_TIER[_tier]

    # 예선 통과국 로드
    conn = get_conn()
    qual_rows = [dict(r) for r in conn.execute(
        "SELECT country, flag, grade, ovr, continent FROM qual_results WHERE target_year=? AND kind='world'",
        (year,)).fetchall()]
    conn.close()

    # [버그 수정 — 근본 원인] qual_results에 같은 나라가 중복으로 들어있으면
    # (과거 _save_qual_results의 중복 저장 버그, 지금은 수정됨) 아래
    # "[:quota]" 자르기에서 중복 항목이 자리를 차지해 실제로 예선을
    # 통과한 나라가 쿼터 밖으로 밀려나는 문제가 있었다(예: 유럽 13장인데
    # 어떤 나라가 3번 겹쳐 들어가면 진짜 13번째 통과국이 잘려나감 —
    # "예선은 통과로 기록됐는데 본선 진출국 명단엔 없다"는 모순의 원인).
    # _save_qual_results 쪽 중복 저장 자체는 이미 막았지만, 혹시 모를
    # 잔존 데이터나 재발에도 안전하도록 여기서도 국가명 기준으로 한 번 더
    # 중복 제거한다.
    qual_by_conf = {}   # conf_key → [국가dict]
    _seen_by_conf = {}  # conf_key → {country_name, ...}
    for q in qual_rows:
        ck = _conf_key(q.get("continent", ""))
        if not ck:
            continue
        seen = _seen_by_conf.setdefault(ck, set())
        if q["country"] in seen:
            continue
        seen.add(q["country"])
        qual_by_conf.setdefault(ck, []).append({
            "name": q["country"], "flag": q["flag"],
            "continent": ck, "grade": q["grade"], "ovr": q["ovr"], "qual": 1.0
        })

    picked = []
    picked_names = set()

    # 1) 예선 결과 있는 연맹: 그대로 사용 (쿼터만큼)
    for conf, quota in quota_map.items():
        ck = _conf_key(conf)
        if ck in qual_by_conf:
            teams = qual_by_conf[ck][:quota]
            picked.extend(teams)
            picked_names.update(t["name"] for t in teams)

    # 2) 예선 결과 누락 연맹 → 오류 로그 + 예외 발생
    # 예선 시스템이 정상 작동한다면 모든 연맹에 qual_results가 있어야 한다.
    # 랜덤 보충은 "예선이 없던 시대" 호환용이었으나, 현재는 예선 버그를
    # 숨기는 역할만 하므로 제거하고 명시적 오류를 발생시킨다.
    missing_confs = []
    for conf in quota_map:
        ck = _conf_key(conf)
        if ck not in qual_by_conf:
            missing_confs.append(conf)
    if missing_confs:
        from game_engine import add_log
        msg = f"[오류] {year}년 월드컵 본선: 예선 결과 누락 — {missing_confs}"
        add_log(msg, "event")
        raise RuntimeError(msg)

    # 각 연맹 쿼터 충족 여부 검증 (초과는 허용, 미달만 오류)
    for conf, quota in quota_map.items():
        ck = _conf_key(conf)
        actual = len(qual_by_conf.get(ck, []))
        if actual < quota:
            from game_engine import add_log
            msg = (f"[오류] {year}년 월드컵 본선: {conf} 예선 통과국 {actual}팀 < 쿼터 {quota}팀"
                   f" — 예선이 완료되지 않았거나 qual_results가 불완전합니다")
            add_log(msg, "event")
            raise RuntimeError(msg)

    if p is not None:
        _apply_my_ovr_to_qual_rows(picked, p, my_nats or [], nat_info or {})
    return picked[:n_teams]


def _qualify_continental(my_continent, p=None, my_nats=None, nat_info=None, nations=False):
    """내 대륙 연맹의 대륙컵 24개국 선발 (남북미 통합, 오세아니아→아시아).
    작년 예선 결과(qual_results)가 있으면 우선 사용, 없으면 랜덤 계산.

    [2026-09 수정, 신민용 리포트: "월드컵 같은 국가대항전은 선수 OVR
    올려도 의미가 없다"] 폴백 경로(유럽 외 대륙컵 — 아시안컵/코파아메리카/
    AFCON)는 fast=True라 실제 스쿼드를 전혀 안 보고 있었다 — 제거(아래
    _nat_team_ovr가 이제 항상 실제 스쿼드를 먼저 시도). p/my_nats/nat_info를
    받아 _apply_my_ovr_to_qual_rows도 적용 — wc_qual/cont_qual(유럽)
    예선과 동일하게, 내가 그 나라 대표팀에 낄 실력이면 그 나라 OVR에도
    반영되게 한다(기존엔 이 갈래에서 전혀 반영 안 됐음). 예선 결과 사용
    경로(qual_rows 있음, 유럽)도 동일하게 적용 — _save_qual_results가
    qual_results를 최종 확정할 때는 내 OVR 반영분이 다시 빠지므로, 본선
    진출국 목록을 쓰는 여기서 한 번 더 걸어준다."""
    from game_engine import get_state
    st = get_state() or {}
    year = st.get("current_year", 0)
    # [2026-09] 대륙컵 계층이므로 _conf_key(연맹 5키)가 아니라 _cont_key.
    # 지금 호출부는 항상 4개 대륙 키를 넘기므로 값은 동일하다 —
    # 남미/북미가 실수로 들어와도 아메리카로 정규화되게만 바꾼다.
    cont_key = _cont_key(my_continent)

    conn = get_conn()
    # [2026-10 4단계] 네이션스 본선은 직전 해 네이션스 예선 통과국(kind='nations',
    # target_year=올해). 유로는 예전 그대로 kind='continent'(같은 해 예선).
    qual_rows = [dict(r) for r in conn.execute(
        """SELECT country, flag, grade, ovr FROM qual_results
           WHERE target_year=? AND kind=? AND continent=?""",
        (year, "nations" if nations else "continent", cont_key)).fetchall()]
    conn.close()

    if qual_rows:
        # 예선 통과국 사용. [버그 수정] world 쪽과 동일한 이유로 국가명
        # 기준 중복 제거 후 자른다(위 _qualify_world 주석 참고).
        seen = set()
        result = []
        for q in qual_rows:
            if q["country"] in seen:
                continue
            seen.add(q["country"])
            result.append({"name": q["country"], "flag": q["flag"], "grade": q["grade"],
                            "ovr": q["ovr"]})
        if p is not None:
            _apply_my_ovr_to_qual_rows(result, p, my_nats or [], nat_info or {})
        return result[:CONT_TEAMS]

    # 폴백: 기존 랜덤 방식
    confs = CONFEDERATIONS.get(my_continent, [my_continent])
    conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        f"SELECT name, flag, continent, grade FROM countries WHERE continent IN ({','.join('?'*len(confs))})",
        confs).fetchall()]
    conn.close()
    for r in rows:
        r["qual"] = GRADE_QUAL_BASE.get(r["grade"], 0.2) + random.uniform(-QUAL_NOISE, QUAL_NOISE)
        r["ovr"] = _nat_team_ovr(r["grade"], r["name"], r["continent"], year=year)
    if p is not None:
        _apply_my_ovr_to_qual_rows(rows, p, my_nats or [], nat_info or {})
    rows.sort(key=lambda r: r["qual"], reverse=True)
    return rows[:CONT_TEAMS]


def _qualify_region(my_region, p=None, my_nats=None, nat_info=None):
    """[2026-08 재설계 v2] 지역컵 참가국 = 그 지역 소속 국가 풀에서 목표
    본선 규모(REGION_TARGET_SIZE)만큼, 그 해 국가 OVR 상위 순으로 뽑는다.
    풀이 목표보다 크면(예: WAFF 12개국 풀 → 12개국 목표는 그대로, CECAFA
    11개국 풀 → 8개국 목표는 상위 8개국만) 나머지는 그 대회에 못 낀다 —
    고정 제외가 아니라 매 대회마다 그 시점 실력으로 다시 판정한다(신민용
    확정: "그 당시 국가 OVR 기준으로 낮은 국가는 참여 안 하는 걸로").
    풀이 이미 목표 이하면(예: CAFA 5개국 풀=5개국 목표) 전원 참가.

    [2026-09 폐지] 예전엔 골드컵(북미)만 여름 예선(cont_qual)을 거쳐
    그 통과국을 여기서 읽어왔지만, 그 예선은 진출국이 예선 참가국과
    항상 똑같아서(전원 통과) 의미가 없다는 것이 확인돼 폐지됐다 —
    이제 북미도 다른 모든 지역컵과 완전히 동일하게 이 함수의 OVR
    상위컷 하나로만 결정된다(start_qualifying_if_needed 주석 참고).

    [2026-09 수정, 신민용 리포트: "월드컵 같은 국가대항전은 선수 OVR
    올려도 의미가 없다"] fast=True 제거(_nat_team_ovr가 이제 항상 실제
    스쿼드를 먼저 시도) + _apply_my_ovr_to_qual_rows 적용 — 이 대회들은
    wc_qual/cont_qual 같은 별도 예선 단계가 아예 없어서, 기존엔 내가
    그 나라 대표팀에 뽑힐 실력이어도 이 함수가 반환하는 OVR엔 전혀
    반영이 안 됐다(모든 참가국 컷·조 편성·경기 결과가 전부 이 OVR
    기준)."""
    from game_engine import get_state
    from constants import COUNTRY_REGION, REGION_TARGET_SIZE
    st = get_state() or {}
    year = st.get("current_year", 0)

    names = [c for c, r in COUNTRY_REGION.items() if r == my_region]
    conn = get_conn()
    ph = ",".join("?" * len(names))
    rows = [dict(r) for r in conn.execute(
        f"SELECT name, flag, continent, grade FROM countries WHERE name IN ({ph})",
        names).fetchall()]
    conn.close()
    for r in rows:
        r["ovr"] = _nat_team_ovr(r["grade"], r["name"], r["continent"], year=year)
    if p is not None:
        _apply_my_ovr_to_qual_rows(rows, p, my_nats or [], nat_info or {})
    target = REGION_TARGET_SIZE.get(my_region, len(rows))
    if len(rows) > target:
        rows.sort(key=lambda r: r["ovr"], reverse=True)
        rows = rows[:target]
    return rows



# ─────────────────────────────────────────────

def _continent_qual_quota(qual_kind, continent, year):
    """이 대륙(연맹)이 올해(=예선과 같은 해) 본선에서 차지하는 진출 쿼터(장수)."""
    if qual_kind == "wc_qual":
        quota_map = WC_QUOTA_BY_TIER[wc_tier(year)]
        ck = _conf_key(continent)
        return quota_map.get(ck, 4)
    else:
        return CONT_TEAMS


def _conf_countries(conf_key):
    """연맹 대표키 → 해당 연맹 전체 국가 목록 (DB 조회)."""
    confs = CONFEDERATIONS.get(conf_key, [conf_key])
    conn = get_conn()
    placeholders = ",".join("?" * len(confs))
    rows = [dict(r) for r in conn.execute(
        f"SELECT name, flag, continent, grade FROM countries WHERE continent IN ({placeholders})",
        confs).fetchall()]
    conn.close()
    return rows


def _enrich_countries(rows, year=None):
    """국가 목록에 ovr/qual 점수 추가."""
    import time
    _t0 = time.perf_counter()
    for r in rows:
        r["ovr"]  = _nat_team_ovr(r["grade"], r.get("name", ""), r.get("continent", ""), year=year)
        r["qual"] = GRADE_QUAL_BASE.get(r["grade"], 0.2) + random.uniform(-QUAL_NOISE, QUAL_NOISE)
    if len(rows) >= 20:   # 소규모 호출까지 매번 찍으면 로그 스팸이라 큰 호출만
        print(f"[PERF] _enrich_countries {len(rows)}개국 OVR계산 {time.perf_counter()-_t0:.2f}s")
    return rows


def _rank_rows_by_power(rows):
    """[2026-11 신설, 신민용 확정: "국제대회 참가국은 대륙별 국가 파워랭킹 순서대로"] 예선 컷오프용
    정렬 — 국가 파워랭킹 레이팅(레이어A+B, 연말 갱신값) 내림차순. 레이팅이 전 세계 공통 척도라
    통합 연맹(아시아+오세아니아, 남미+북미)도 대륙별 순위를 따로 매기지 않고 세계 순위 순서 그대로
    한 줄로 선다(예: 호주 세계 36위·대한민국 세계 45위면 호주가 위). 동점이면 기존 순서(OVR 정렬 전
    입력 순서) 유지. 각 행에 "power_rating"을 남긴다(디버그용)."""
    from records.power_ranking import country_selection_ratings
    conn = get_conn()
    try:
        pr = country_selection_ratings(conn, [r.get("name", "") for r in rows])
    finally:
        conn.close()
    for r in rows:
        r["power_rating"] = pr.get(r.get("name", ""), 0.0)
    return sorted(rows, key=lambda r: r["power_rating"], reverse=True)


def _apply_my_ovr_to_qual_rows(rows, p, my_nats, nat_info):
    """[2026-08 신설, 신민용 요청: "내가 국대로 뽑혔을 때는 내 OVR도
    예선 컷오프 기준 국가 OVR 계산에 반영되게 해달라"] _enrich_countries는
    fast=True라 실제 스쿼드(내 선수 포함)를 전혀 조회하지 않고 순수
    밴드 공식값만 쓴다 — 그래서 유저가 그 나라 대표팀에 낄 실력이어도
    예선 컷오프 판정엔 지금까지 아무 영향이 없었다.

    여기서는 내 후보국(my_nats — committed면 이미 [committed] 하나로
    좁혀진 상태라 많아야 1~3개국, 200여 개국을 도는 _enrich_countries와
    달리 부담 없음)에 한해서만 _check_selection으로 "내가 실제로 그
    나라 대표팀에 뽑힐 실력인지"를 먼저 검증한다. 뽑힐 실력이면 23인
    스쿼드(INTL_SQUAD_QUOTA 합) 평균에 나 한 명이 낀 것처럼
    (내 OVR − 국가 OVR)/23 만큼만 그 나라 OVR을 밀어올리거나(내가 평균
    이상) 끌어내린다(내가 평균 이하) — 스쿼드 전체를 다시 조회하지
    않고도 "내가 있으면 평균이 이만큼 움직인다"를 근사한다. 뽑힐
    실력이 안 되면(포지션 경쟁에서 밀림 등) 기존처럼 내 존재는 그 나라
    OVR에 전혀 영향을 주지 않는다 — "내가 국대에 껴야만" 반영되게 하는
    게 요청 취지였기 때문."""
    candidates = [n for n in my_nats if n]
    my_ovr = p.get("ovr", 0) if p else 0
    if not candidates or not my_ovr:
        return
    from constants import INTL_SQUAD_QUOTA
    squad_size = sum(INTL_SQUAD_QUOTA.values())  # 23 (GK3+DF8+MF8+FW4)
    for r in rows:
        name = r.get("name", "")
        if name not in candidates:
            continue
        info = nat_info.get(name, {})
        grade = info.get("grade", r.get("grade", "F"))
        continent = info.get("continent", r.get("continent", ""))
        if _check_selection(p, grade, country=name, continent=continent):
            old_ovr = r["ovr"]
            r["ovr"] = round(min(100.0, max(1.0,
                old_ovr + (my_ovr - old_ovr) / squad_size)), 2)
            r["my_ovr_applied"] = True   # 디버그/로그용 — "내 OVR 반영됨" 표시


def _sim_single_match_ai(home, away):
    """단판 AI vs AI 시뮬. 전력 기반 확률로 승패 결정. 승자 dict 반환."""
    h_str = home.get("ovr", 50); a_str = away.get("ovr", 50)
    total = h_str + a_str
    h_win_p = (h_str / total) * 0.6 + 0.2   # 홈 어드밴티지 포함
    r = random.random()
    return home if r < h_win_p else away


def _create_qual_tournament(year, qual_kind, continent, p, my_nats, nat_info, committed):
    """월드컵 예선(wc_qual) 및 유로 예선(cont_qual, 유럽 전용) 대회 생성.

    단계:
      18주차 — 1차 예선 (하위국 단판, DB에 qual_r1 스테이지로 저장)
      19~24주차 — 조별리그 (qual_group, 홈앤어웨이 6경기)
      25주차 — 플레이오프 (qual_po, 단판 / 32팀 체제만)

    내 국적이 이 연맹에 속하면 is_my=1, 아니면 0.
    통과국은 _finalize_qual이 qual_results에 저장.

    qual_kind="cont_qual"(2026-08 신설): 유로 전용 — EURO_QUAL 설정을
    쓴다. 다른 대륙(아시아/아메리카/아프리카)은 아직 이 경로를 안 타서
    (호출부에서 유럽만 넘김) 기존 "랜덤 노이즈 직행 선발" 그대로다.
    """
    from game_engine import add_log

    if qual_kind == "cont_qual":
        qual_cfg = EURO_QUAL.get(continent)
        # [2026-08 버그수정, 신민용 리포트: "2000년에 '유로 유럽 예선'이라고
        # 뜨는데 이 시기엔 유로가 아니라 유럽 네이션스컵 예선이다"] 대회명이
        # "{year} 유로 {continent} 예선" 형태였는데, cont_qual은 지금
        # 유럽 전용이라 continent가 항상 "유럽"이라서 "유로 유럽 예선"처럼
        # 어색하게 겹쳤다. 정식 명칭인 "유럽 네이션스컵 예선"으로 바꾸고,
        # 이미 "유럽"을 포함하므로 continent를 또 붙이지 않는다.
        # [2026-09 정정] cont_qual이 "북미"(골드컵)에도 쓰이지만, 골드컵은
        # 대륙컵(CONF_CUP_NAME) 티어가 아니라 지역컵(REGION_CUP_NAME) 티어
        # 소속이므로 이름은 거기서 가져온다("유럽"→CONF_CUP_NAME의
        # "유럽 네이션스컵", "북미"→REGION_CUP_NAME의 "골드컵").
        # [2026-10 버그수정, 신민용 리포트: "네이션스 예선은 2000년에 했는데 2001년 중간
        # 비시즌에 네이션스리그 예선을 또 한다"] 홀수 해(유로 주기) 여름의 유럽 cont_qual은
        # 유로(EURO) 예선인데(통과국 → 같은 해 겨울 유로 본선, qual_results kind='continent'),
        # 이름만 CONF_CUP_NAME("유럽 네이션스컵")으로 붙어 로그·메인 화면·일정표에
        # "2001 유럽 네이션스컵 예선"으로 떴다. 세계기록실은 이미 _is_euro_cycle_year로
        # "유로(EURO) 예선"으로 바꿔 보여주고 있었다(world_browser._country_result_name) —
        # 저장 이름 자체를 같은 판정으로 맞춘다. 네이션스 예선(짝수 해)은 그대로.
        if continent == "유럽" and _is_euro_qual_year(year):
            from constants import EURO_NAME as _EN
            _cq_cup_name = _EN
        elif continent == "북미":
            from constants import REGION_CUP_NAME as _RCN
            _cq_cup_name = _RCN.get("북미", "골드컵")
        else:
            _cq_cup_name = CONF_CUP_NAME.get(continent, f"{continent} 대륙컵")
        _qual_full_name = f"{year} {_cq_cup_name} 예선"
    else:
        qual_cfg = WC_QUAL_BY_TIER[wc_tier(year)].get(continent)
        _qual_full_name = f"{year} 월드컵 {continent} 예선"
    if not qual_cfg:
        return

    # [2026-09 신설] 2단계 체제(북미/아시아/아프리카) 여부 — qual_cfg에
    # "stage2" 키가 있으면 1차만 여기서 만들고(편도 3라운드), 2차는
    # _finalize_qual_stage1이 1차 종료 시 별도로 생성한다. EURO_QUAL
    # (cont_qual)은 이 키를 절대 안 쓰므로 항상 False — 기존 동작 그대로.
    two_stage = ("stage2" in qual_cfg)

    # 예선 사이클 리셋 (pledge 해제)
    # [2026-10 4단계] 네이션스 예선(짝수 해 후반기)은 같은 해 겨울 월드컵 예선의
    # pledge(월드컵 본선 연계)를 지우면 안 된다 — 네이션스 예선이면 건너뛴다.
    if not committed and not (qual_kind == "cont_qual" and _nations_on()
                              and _is_nations_qual_t({"kind": qual_kind, "year": year})):
        try:
            from game_engine import update_player as _upd0
            _upd0(qual_pledged_nat="")
        except Exception:
            pass

    # 연맹 전체 국가 조회
    all_rows = _enrich_countries(_conf_countries(continent), year=year)
    if len(all_rows) < 4:
        return

    # [2026-08 신설] 내가 후보국 대표팀에 뽑힐 실력이면 그 나라 OVR에도 반영
    _apply_my_ovr_to_qual_rows(all_rows, p, my_nats, nat_info)

    # [2026-11 변경, 신민용 확정] 예선 참가 자격(하위 컷오프)은 스쿼드 OVR이 아니라 국가 파워랭킹
    # 순서로 정한다(_rank_rows_by_power). ovr은 그대로 경기 전력·조 편성 포트에만 쓴다.
    all_rows = _rank_rows_by_power(all_rows)

    # ─── 1차 예선 컷오프: 실제 경기 없이 하위국 제외 ───
    # 하위국은 조별리그 진출 실패로 성적에만 기록 (대륙컵 예선 미참가 방식과 동일)
    cutoff_n  = qual_cfg["cutoff_bottom"]
    top_rows  = all_rows[: len(all_rows) - cutoff_n]   # 조별리그 진출
    cut_rows  = all_rows[len(all_rows) - cutoff_n:]    # 예선 진출 실패
    cut_names = {r["name"] for r in cut_rows}

    # 내 나라 컷오프 여부는 my_nats/committed 기준으로만 판정 (sel_cand 계산 전)
    my_cut_nat = ""
    check_nats = [committed] if committed else [n for n in my_nats if n]
    for cand in check_nats:
        if cand in cut_names:
            my_cut_nat = cand
            break

    pool = list(top_rows)
    random.shuffle(pool)

    # ─── 내 국적 처리 ───
    cont_set = set(CONFEDERATIONS.get(continent, [continent]))
    if committed:
        cand_nats = [committed] if nat_info.get(committed, {}).get("continent") in cont_set else []
    else:
        cand_nats = [n for n in my_nats
                     if n and nat_info.get(n, {}).get("continent") in cont_set]

    # [2026-08 버그수정, 신민용 리포트: "월드컵은 MIN_INTL_CALLUP_AGE(17세)에
    # 영향을 안 받는 것 같다"] 대륙컵(예선 없는 대회, 위쪽 cand_nats 분기 —
    # "16세에 대륙컵 발탁창이 뜨는데 이건 좀 비현실적이지 않나" 코멘트 참고)엔
    # 최소 나이 필터가 있는데, 월드컵/유로 "예선"을 만드는 이 함수에는 같은
    # 필터가 빠져 있었다. cand_nats가 대륙 소속 여부만으로 정해지다 보니,
    # 16세도 예선 발탁창(my_sel=3)이 그대로 떴다 — "수락"을 눌러도 이후
    # _check_selection(나이 체크 포함)에서 결국 미선발 처리되긴 하지만,
    # 애초에 나이 미달자에게 발탁창 자체가 뜨면 안 된다는 원칙(대륙컵과 동일)이
    # 여기만 깨져 있었다. 대륙컵과 동일하게 여기서도 후보 자체를 비워
    # my_sel이 아예 3(발탁창)이 아니라 2(대상 없음)로 떨어지게 한다.
    from constants import MIN_INTL_CALLUP_AGE
    if p.get("age", 0) < MIN_INTL_CALLUP_AGE:
        cand_nats = []

    # OVR 조건 통과 여부 (choose_national_team에서 미선발 처리에 사용)
    sel_cand = [n for n in cand_nats
                if _check_selection(p, nat_info.get(n, {}).get("grade", "F"),
                                     country=n,
                                     continent=nat_info.get(n, {}).get("continent", ""))]

    # ─── my_sel 결정 ───
    # [핵심 설계] 순서: 국적 선택 → 예선 진출 실패 → 예선 탈락 → 조별리그 탈락 → 토너먼트
    # 컷오프 걸린 국적도 선택창 먼저 띄우고, choose_national_team에서 결과 처리.
    if my_cut_nat:
        # 컷오프 걸린 국적이 있어도 선택창 제시 (committed면 자동처리)
        if committed:
            # 이미 고정된 나라가 컷오프 → 바로 예선 진출 실패 기록
            failed_nat = committed
            _save_trophy(year, failed_nat, _qual_full_name, "예선 진출 실패")
            try:
                conn_fc = get_conn()
                conn_fc.execute("""INSERT INTO intl_history(year, competition, team_name, result,
                                                            goals, assists, caps, rating)
                                   VALUES(?,?,?,?,?,?,?,?)""",
                                (year, _qual_full_name,
                                 failed_nat, "예선 진출 실패", 0, 0, 0, 0.0))
                conn_fc.commit(); conn_fc.close()
            except Exception:
                pass
            from game_engine import add_log
            add_log(f"❌ {failed_nat} {_qual_full_name} 진출 실패 (랭킹 하위권)", "event")
            my_sel = 2; my_nat = ""; cand_nats_final = []
        else:
            # 미고정: 컷오프 국적 포함해서 선택창 제시
            # choose_national_team에서 컷오프 여부 확인 후 "예선 진출 실패" 처리
            my_sel = 3; my_nat = ""; cand_nats_final = cand_nats
    elif committed:
        if committed in sel_cand:
            # [2026-08 신설, 신민용 요청: "22살 이후 국대 결정한 후엔 예선도
            # 자동으로 치뤄지는데, 이것도 발탁 거절 형태로 뜨게 해달라"]
            # 예전엔 committed(평생 대표국 확정) 이후로는 선발 재검증만 하고
            # my_sel=1로 바로 확정해버려서, 미고정 시절(선택창이 뜨던 시절)과
            # 달리 그 뒤로는 매 예선마다 소집을 거부할 기회가 영영 사라졌다
            # (실제 사례: 무소속 선수가 committed 이후 예선 전 경기를 전부
            # 부상-AI 대체로 자동 소화, 발탁 거절 로그가 한 줄도 안 남음).
            # 미고정 케이스(아래 else 분기, my_sel=3)와 동일한 발탁창
            # 경로로 보내되 cand_nats_final을 내 나라 하나만 담아 넘긴다 —
            # choose_national_team/decline_national_team이 후보 1개짜리도
            # 그대로 처리하므로 새 로직 없이 기존 발탁/거절 인프라를 그대로
            # 재사용한다. 거절 시 _save_decline이 trophy_log에 남기는
            # '발탁 거절' 기록도 미고정 시절과 동일하게 남는다.
            my_sel = 3; my_nat = ""; cand_nats_final = [committed]
        else:
            my_sel = 2; my_nat = ""; cand_nats_final = []
    else:
        # 미고정: 해당 연맹 소속 국적 있으면 선택창 (OVR 무관)
        if cand_nats:
            my_sel = 3; my_nat = ""; cand_nats_final = cand_nats
        else:
            my_sel = 2; my_nat = ""; cand_nats_final = []

    # ─── 조별리그 편성 (2단계 체제면 1차 조만 여기서 생성) ───
    n_groups   = qual_cfg["n_groups"]
    group_size = qual_cfg["group_size"]
    legs       = qual_cfg.get("legs", 2)   # 1=편도, 2=왕복(홈+원정, 기존 방식)

    pool.sort(key=lambda r: r["ovr"], reverse=True)
    glabels = _qual_group_labels(n_groups)
    groups  = {g: [] for g in glabels}
    for pot in range(group_size):
        segment = pool[pot * n_groups:(pot + 1) * n_groups]
        random.shuffle(segment)
        for gi, e in enumerate(segment):
            if gi < n_groups:
                groups[glabels[gi]].append(e)

    # ─── DB 저장 ───
    name = _qual_full_name
    status0 = "qual_stage1" if two_stage else "qual_group"
    conn = get_conn(); c = conn.cursor()
    c.execute("""INSERT INTO intl_tournaments(year, kind, name, status, my_selected, my_nat, cand_nats, continent)
                 VALUES(?,?,?,?,?,?,?,?)""",
              (year, qual_kind, name, status0, _mil_block_sel(my_sel), my_nat,
               ",".join(cand_nats_final), continent))
    tid = c.lastrowid

    # entries 저장
    my_grp = None
    for g, members in groups.items():
        for e in members:
            is_my = 0
            if my_nat and e["name"] == my_nat:
                is_my = 1; my_grp = g
            elif my_sel == 3 and any(e["name"] == n for n in cand_nats_final):
                is_my = 1; my_grp = g
            c.execute("""INSERT INTO intl_entries
                         (tournament_id, country, flag, grade, ovr, grp, is_my, continent)
                         VALUES(?,?,?,?,?,?,?,?)""",
                      (tid, e["name"], e.get("flag",""), e.get("grade","F"),
                       round(e["ovr"], 1), g, is_my, e.get("continent","")))

    # 홈앤어웨이 6라운드 일정 생성 — [2026-07 재설계] 연말 오프시즌이 아니라
    # 중간 휴식기(비시즌, INTL_QUAL_START_DAY부터) 안에서 4일 간격으로 진행.
    # 라운드로빈 알고리즘: 1팀 고정 + 나머지 회전 → 정방향 3R + 역방향 3R

    def _round_robin_schedule(names):
        """n팀 라운드로빈. 각 라운드는 (홈, 원정) 쌍의 리스트."""
        t = list(names)
        if len(t) % 2 == 1:
            t.append(None)  # 홀수 더미
        nt = len(t)
        rounds = []
        for _ in range(nt - 1):
            pairs = []
            for i in range(nt // 2):
                h, a = t[i], t[nt - 1 - i]
                if h is not None and a is not None:
                    pairs.append((h, a))
            rounds.append(pairs)
            t = [t[0]] + [t[-1]] + t[1:-1]
        return rounds

    # [2026-07 단순화] 같은 라운드의 다른 조 경기는 서로 다른 나라라서
    # 같은 날짜에 겹쳐도 실제 충돌이 아니다(실제 FIFA 매치데이도 여러 조가
    # 동시 진행됨) — 그래서 week 버킷/capacity 분산 없이 라운드=day를
    # 직접 매핑한다. 라운드 수는 그룹 크기에 따라 달라질 수 있어
    # len(all_rounds) 기준으로 매번 계산한다(4팀 조면 6라운드).
    cand_set = set(cand_nats_final)
    for g, members in groups.items():
        names = [e["name"] for e in members]
        fwd_rounds = _round_robin_schedule(names)
        if legs >= 2:
            # 왕복(홈+원정 반전) — 기존 단일단계 체제(유럽/남미 32·48팀,
            # cont_qual) 전부 여기로: 4팀 조 기준 6라운드.
            rev_rounds = [[(a, h) for h, a in rnd] for rnd in fwd_rounds]
            all_rounds = fwd_rounds + rev_rounds
        else:
            # 편도 — 2단계 체제(북미/아시아/아프리카)의 1차, 또는 남미
            # 64팀(6팀 조, 편도 5라운드): 4팀 조면 3라운드.
            all_rounds = fwd_rounds

        for rnd_idx, rnd_pairs in enumerate(all_rounds):
            day = _qual_round_day(year, qual_kind, rnd_idx)
            wk = day_to_week(day)
            for home_nat, away_nat in rnd_pairs:
                is_my_match = (
                    (my_nat and (home_nat == my_nat or away_nat == my_nat)) or
                    (my_sel == 3 and (home_nat in cand_set or away_nat in cand_set))
                )
                c.execute("""INSERT INTO intl_matches
                             (tournament_id, week, day, stage, grp, home, away, is_my, my_played)
                             VALUES(?,?,?,?,?,?,?,?,?)""",
                          (tid, wk, day, "qual_group", g, home_nat, away_nat,
                           1 if is_my_match else 0, 0))

    conn.commit(); conn.close()

    # [2026-11 국가대표 평가 v2] 참가국·조가 확정되고 경기는 0개인 지금 예선 목표를 굳힌다(national_eval).
    try:
        from manager import national_eval as _nev
        if _nev.enabled():
            _cq = get_conn()
            try:
                _nev.fix_qual_objectives(_cq, tid)
            finally:
                _cq.close()
    except Exception as _e:
        print(f"[NAT-V2] 예선 목표 고정 실패: {_e}")

    # 플레이오프 주차(25주차) 레코드는 _finalize_qual이 조별 완료 시 생성
    # (qual_cfg["po_teams"] > 0 인 체제에서만)

    # 로그
    # [2026-10] 대회명이 이미 "… 예선"으로 끝나서 "예선 예선 조 추첨"으로 두 번 붙던 표기 정리.
    _qn = name if str(name).endswith("예선") else f"{name} 예선"
    add_log(f"🌐 {_qn} 조 추첨 완료 ({n_groups}개 조)", "event")
    if my_sel == 3:
        add_log(f"   발탁 후보: {', '.join(cand_nats_final)}", "event")
    elif my_sel == 1:
        add_log(f"   {my_nat} 대표로 출전 확정", "event")

    # 미선발 로그
    # [최적화] 예전엔 cand_nats 후보 수만큼 동일한 UPDATE를 반복 실행했다
    #  (n2를 쿼리에서 쓰지 않아 매번 같은 tid에 같은 값을 덮어씀 → 불필요한
    #   커밋 반복). 결과는 항상 같으므로 후보 수와 무관하게 1회만 실행한다.
    if my_sel == 2 and cand_nats:
        conn2 = get_conn()
        conn2.execute("UPDATE intl_tournaments SET my_result=? WHERE id=?",
                      ("예선 미선발", tid))
        conn2.commit(); conn2.close()


def _build_stage2_groups(pot1, pot2, n_groups2, max_retries=8):
    """[2026-09 신설] 2단계 체제(북미/아시아/아프리카) 2차 조 재편성.

    pot1(1차 각 조 1위)/pot2(1차 각 조 2위)는 (origin_group, row) 튜플
    리스트 — 각각 정확히 n_groups2*2개. 2차 조 하나당 포트1에서 2팀 +
    포트2에서 2팀씩 배정(항상 정확히 4팀/조, i%n_groups2 순환 배정이라
    보장됨). 같은 1차 조 출신끼리 2차에서 다시 만나는 조합을 최대한
    피한다 — champions_engine(competition_common.league_phase_pairs)이
    이미 쓰는 "몇 번 섞어보고 충돌 제일 적은 조합 채택" 방식과 동일한
    수준의 보장(완전 배제를 100% 보증하진 않음, 이 프로젝트의 기존 관례).

    반환: [[(origin_group, row), ...] * n_groups2] (조 하나당 4팀).
    """
    best_groups, best_conflicts = None, None
    for _try in range(max_retries):
        p1 = pot1[:]; p2 = pot2[:]
        random.shuffle(p1); random.shuffle(p2)
        groups = [[] for _ in range(n_groups2)]
        for i, item in enumerate(p1):
            groups[i % n_groups2].append(item)
        for i, item in enumerate(p2):
            groups[i % n_groups2].append(item)
        conflicts = 0
        for grp in groups:
            origins = [og for og, _r in grp]
            conflicts += len(origins) - len(set(origins))
        if best_conflicts is None or conflicts < best_conflicts:
            best_groups, best_conflicts = groups, conflicts
        if conflicts == 0:
            break
    return best_groups


def _qual_stage_standings_for(entries, matches):
    """1차/2차 조별리그 순위표 계산(공용) — entries/matches는 그 조 것만."""
    tbl = {e["country"]: {"country": e["country"], "flag": e["flag"], "ovr": e["ovr"],
                          "grade": e.get("grade", "F"), "p": 0, "w": 0, "d": 0, "l": 0,
                          "gf": 0, "ga": 0, "pts": 0}
           for e in entries}
    for m in matches:
        h, a = tbl.get(m["home"]), tbl.get(m["away"])
        if not h or not a:
            continue
        hs, as_ = m["home_score"], m["away_score"]
        h["p"] += 1; a["p"] += 1
        h["gf"] += hs; h["ga"] += as_
        a["gf"] += as_; a["ga"] += hs
        if hs > as_:
            h["pts"] += 3; h["w"] += 1; a["l"] += 1
        elif hs < as_:
            a["pts"] += 3; a["w"] += 1; h["l"] += 1
        else:
            h["pts"] += 1; a["pts"] += 1; h["d"] += 1; a["d"] += 1
    rows = list(tbl.values())
    rows.sort(key=lambda r: (r["pts"], r["gf"] - r["ga"], r["gf"], r["ovr"]), reverse=True)
    return rows


def _finalize_qual_stage1(t):
    """[2026-09 신설] 2단계 체제(북미/아시아/아프리카)의 1차 조별리그
    (편도 3라운드, 169/173/177일) 종료 → 상위 2팀씩(포트1=조1위/포트2=
    조2위)을 모아 2차 조를 재편성(_build_stage2_groups)하고, 181/185/
    189일에 2차 조별리그(편도 3라운드, stage='qual_group2')를 생성한다.
    status를 'qual_stage2'로 전환 — 이후 _finalize_qual_stage2가 처리.
    """
    from game_engine import add_log, get_player
    tid = t["id"]
    continent = _conf_key((t.get("continent") or "").strip() or "유럽")
    qual_cfg = _wc_qual_cfg(t, continent)   # [2026-10] 올림픽 예선은 항상 32팀 체제
    stage2_cfg = qual_cfg.get("stage2") or {}
    advance_n = qual_cfg.get("advance_per_group1", 2)

    conn = get_conn()
    grps = [r["grp"] for r in conn.execute(
        "SELECT DISTINCT grp FROM intl_entries WHERE tournament_id=? ORDER BY grp", (tid,)).fetchall()]
    _all_entries = [dict(r) for r in conn.execute(
        "SELECT * FROM intl_entries WHERE tournament_id=?", (tid,)).fetchall()]
    _all_matches = [dict(r) for r in conn.execute(
        """SELECT * FROM intl_matches WHERE tournament_id=?
           AND stage='qual_group' AND home_score>=0""", (tid,)).fetchall()]
    conn.close()
    _entries_by_grp: dict = {}
    for e in _all_entries:
        _entries_by_grp.setdefault(e["grp"], []).append(e)
    _matches_by_grp: dict = {}
    for m in _all_matches:
        _matches_by_grp.setdefault(m["grp"], []).append(m)

    pot1, pot2 = [], []   # (origin_group, row) — 포트1=1차 조1위, 포트2=조2위
    for g in grps:
        standings = _qual_stage_standings_for(_entries_by_grp.get(g, []), _matches_by_grp.get(g, []))
        for rank_idx in range(advance_n):
            if rank_idx < len(standings):
                (pot1 if rank_idx == 0 else pot2).append((g, standings[rank_idx]))

    n_groups2 = stage2_cfg.get("n_groups", max(1, len(pot1) // 2))
    stage2_groups = _build_stage2_groups(pot1, pot2, n_groups2)

    def _round_robin_schedule(names):
        tm = list(names)
        if len(tm) % 2 == 1:
            tm.append(None)
        nt = len(tm)
        rounds = []
        for _ in range(nt - 1):
            pairs = []
            for i in range(nt // 2):
                h, a = tm[i], tm[nt - 1 - i]
                if h is not None and a is not None:
                    pairs.append((h, a))
            rounds.append(pairs)
            tm = [tm[0]] + [tm[-1]] + tm[1:-1]
        return rounds

    glabels2 = ["S2-" + x for x in _qual_group_labels(n_groups2)]
    conn = get_conn(); c = conn.cursor()
    p = get_player()
    my_nat = _my_nat(t, p) if p else ""
    cand_nats = {n for n in (t.get("cand_nats") or "").split(",") if n}

    for gi, members in enumerate(stage2_groups):
        g = glabels2[gi]
        for _origin_g, row in members:
            is_my = 1 if (row["country"] == my_nat or row["country"] in cand_nats) else 0
            c.execute("""INSERT INTO intl_entries
                         (tournament_id, country, flag, grade, ovr, grp, is_my, continent)
                         VALUES(?,?,?,?,?,?,?,?)""",
                      (tid, row["country"], row.get("flag", ""), row.get("grade", "F"),
                       row["ovr"], g, is_my, continent))
        names = [row["country"] for _og, row in members]
        fwd_rounds = _round_robin_schedule(names)
        for rnd_idx, rnd_pairs in enumerate(fwd_rounds):
            day = _qual_round_day(t["year"], t["kind"], 3 + rnd_idx)
            wk = day_to_week(day)
            for home_nat, away_nat in rnd_pairs:
                is_my_match = 1 if (home_nat == my_nat or away_nat == my_nat or
                                     home_nat in cand_nats or away_nat in cand_nats) else 0
                c.execute("""INSERT INTO intl_matches
                             (tournament_id, week, day, stage, grp, home, away, is_my, my_played)
                             VALUES(?,?,?,?,?,?,?,?,?)""",
                          (tid, wk, day, "qual_group2", g, home_nat, away_nat, is_my_match, 0))

    c.execute("UPDATE intl_tournaments SET status='qual_stage2' WHERE id=?", (tid,))
    conn.commit(); conn.close()
    add_log(f"🌐 {t['name']} 1차 조별리그 종료 → 2차 조 편성 완료 ({n_groups2}개 조)", "event")


def _finalize_qual_stage2(t):
    """[2026-09 신설] 2단계 체제 2차 조별리그(편도 3라운드, 181/185/189일,
    stage='qual_group2') 종료 → stage2_cfg의 direct_top/wildcard/po
    설정에 따라 직행·와일드카드 확정, 필요하면 193일 플레이오프 생성
    (status='qual_po') 또는 곧장 최종 저장(_save_qual_results).
    """
    from game_engine import add_log, get_player
    tid = t["id"]
    continent = _conf_key((t.get("continent") or "").strip() or "유럽")
    qual_cfg = _wc_qual_cfg(t, continent)   # [2026-10] 올림픽 예선은 항상 32팀 체제
    stage2_cfg = qual_cfg.get("stage2") or {}

    conn = get_conn()
    grps = [r["grp"] for r in conn.execute(
        "SELECT DISTINCT grp FROM intl_entries WHERE tournament_id=? AND grp LIKE 'S2-%' ORDER BY grp",
        (tid,)).fetchall()]
    _all_entries = [dict(r) for r in conn.execute(
        "SELECT * FROM intl_entries WHERE tournament_id=? AND grp LIKE 'S2-%'", (tid,)).fetchall()]
    _all_matches = [dict(r) for r in conn.execute(
        """SELECT * FROM intl_matches WHERE tournament_id=?
           AND stage='qual_group2' AND home_score>=0""", (tid,)).fetchall()]
    conn.close()
    _entries_by_grp: dict = {}
    for e in _all_entries:
        _entries_by_grp.setdefault(e["grp"], []).append(e)
    _matches_by_grp: dict = {}
    for m in _all_matches:
        _matches_by_grp.setdefault(m["grp"], []).append(m)

    by_rank: dict = {}
    for g in grps:
        standings = _qual_stage_standings_for(_entries_by_grp.get(g, []), _matches_by_grp.get(g, []))
        for idx, row in enumerate(standings):
            by_rank.setdefault(idx + 1, []).append(row)

    direct_top     = stage2_cfg.get("direct_top", 1)
    wildcard_rank  = stage2_cfg.get("wildcard_rank", 0)
    wildcard_count = stage2_cfg.get("wildcard_count", 0)
    po_teams       = stage2_cfg.get("po_teams", 0)
    po_pool_rank   = stage2_cfg.get("po_pool_rank") or (wildcard_rank or (direct_top + 1))
    po_seeded      = stage2_cfg.get("po_seeded", False)

    direct_teams = []
    for r in range(1, direct_top + 1):
        direct_teams.extend(by_rank.get(r, []))

    wc_pool_sorted = []
    if wildcard_count > 0 and wildcard_rank:
        wc_pool_sorted = sorted(by_rank.get(wildcard_rank, []),
                                 key=lambda r: (r["pts"], r["gf"] - r["ga"], r["gf"], r["ovr"]),
                                 reverse=True)
        direct_teams = direct_teams + wc_pool_sorted[:wildcard_count]

    if po_teams > 0:
        if direct_teams:
            _save_qual_results(t, continent, direct_teams, set_done=False)
        if wildcard_rank == po_pool_rank and wildcard_count > 0:
            pool_sorted, skip_n = wc_pool_sorted, wildcard_count
        else:
            pool_sorted = sorted(by_rank.get(po_pool_rank, []),
                                  key=lambda r: (r["pts"], r["gf"] - r["ga"], r["gf"], r["ovr"]),
                                  reverse=True)
            skip_n = 0
        po_pool = pool_sorted[skip_n: skip_n + po_teams]
        if po_seeded:
            n = len(po_pool)
            _pairs = [(po_pool[i], po_pool[n - 1 - i]) for i in range(n // 2)]
        else:
            _shuf = list(po_pool); random.shuffle(_shuf)
            _pairs = [(_shuf[i], _shuf[i + 1]) for i in range(0, len(_shuf) - 1, 2)]

        conn = get_conn(); c = conn.cursor()
        p = get_player()
        my_nat = _my_nat(t, p) if p else ""
        po_day = _qual_round_day(t["year"], t["kind"], 6)
        po_week = day_to_week(po_day)
        for home, away in _pairs:
            is_my = 1 if my_nat and (home["country"] == my_nat or away["country"] == my_nat) else 0
            c.execute("""INSERT INTO intl_matches
                         (tournament_id, week, day, stage, home, away, is_my, my_played)
                         VALUES(?,?,?,?,?,?,?,?)""",
                      (tid, po_week, po_day, "qual_po", home["country"], away["country"], is_my, 0))
        c.execute("UPDATE intl_tournaments SET status='qual_po' WHERE id=?", (tid,))
        conn.commit(); conn.close()
        add_log(f"🏆 {t['name']} 플레이오프 시작! ({po_week}주차)", "event")
        return

    _save_qual_results(t, continent, direct_teams)


def _qual_group_labels(n):
    """예선 조가 8개를 넘을 수 있으므로 A~Z, 그 이상은 A1,A2... 로 확장."""
    base = [chr(ord("A") + i) for i in range(26)]
    if n <= 26:
        return base[:n]
    labels = list(base)
    i = 0
    while len(labels) < n:
        labels.append(f"{base[i % 26]}{i // 26 + 1}")
        i += 1
    return labels[:n]




def process_intl_week(week, day=None):
    """이번 주차의 남은 국제대회 경기(AI) 시뮬 + 라운드 진행.
    [복수대륙컵] 그 해 열린 모든 대회를 각각 진행한다.

    [2026-07 버그수정, 신민용 리포트: "아시안컵 8강/4강이 메인화면에서
    사라지고 부상으로 결장 처리된다 — 강철체질이라 부상일 리 없다"]
    이 함수는 이제(4강/3-4위전이 늦게 뜨는 버그 수정으로) 매일 호출된다.
    day를 함께 넘기면 _process_one_tournament_week가 '오늘(day)까지'만
    쓸어담고, day가 아직 안 된 미래 경기(같은 주 안에 있어도)는 그날이
    와서 정상적으로(get_my_match→simulate_my_match) 처리될 때까지
    건드리지 않는다."""
    from game_engine import get_state
    st = get_state()
    if not st:
        return
    # [2026-12 성능] 국제대회 처리 안에서는 클럽 경기가 진행되지 않는다 — 팀별 그 해 경기 합계를 이 호출 동안 한 번만
    # 만든다(_TSF_SCOPE 주석). 같은 날 대회 여러 개(대륙별 예선 등)가 각자 다시 훑던 것을 한 번으로.
    with team_so_far_scope():
        for t in get_tournaments(st["current_year"]):
            if t.get("status") == "done":
                continue
            _process_one_tournament_week(t, week, day=day)


def _process_one_tournament_week(t, week, day=None):
    """대회 1개의 이번 주차 경기 시뮬 + 라운드 진행.

    [2026-07 버그수정, DB로 실제 확인한 버그: "8강/4강 경기가 실제 날짜가
    되기도 전에 '부상 결장'으로 자동 처리돼버린다"] 국제대회는 Phase 2로
    한 주 안에도 서로 다른 day를 가진 경기가 여러 개 있을 수 있는데(예:
    조별리그 2라운드가 같은 주의 다른 날, 또는 다음 라운드가 이번 주 뒷날에
    이미 생성돼 있는 경우), 이 함수가 매일 호출되면서도 pending을 week
    기준으로만 걸러 골랐다 — 그러면 아직 그 경기의 실제 날짜(day)가 오지도
    않았는데 이번 주에 속한다는 이유만으로 오늘 즉시 AI(결장) 시뮬로
    넘어가버렸다(실제 세이브에서 재현: day329 8강전이 day327에 이미
    '부상으로 결장' 처리됨). day를 받으면 day<=오늘 인 경기만 쓸어담고,
    아직 안 된 day는 그대로 두어 실제 그날 advance_days의 정상 경로
    (get_my_match/simulate_my_match)가 처리하게 한다."""
    conn = get_conn()
    if day is not None:
        pending = [dict(r) for r in conn.execute(
            """SELECT * FROM intl_matches
               WHERE tournament_id=? AND home_score=-1 AND home!='' AND away!=''
                 AND ((day IS NOT NULL AND day<=?) OR (day IS NULL AND week<=?))
               ORDER BY id""",
            (t["id"], day, week)).fetchall()]
    else:
        pending = [dict(r) for r in conn.execute(
            """SELECT * FROM intl_matches
               WHERE tournament_id=? AND week<=? AND home_score=-1
                 AND home!='' AND away!='' ORDER BY id""",
            (t["id"], week)).fetchall()]
    conn.close()

    # [최적화] champions_engine/cup_engine과 동일한 패턴: 경기마다 커넥션을
    # 열고 commit/close 하던 것을, 한 커넥션·한 트랜잭션으로 일괄 처리.
    # 국제대회 주간에는 대회 여러 개(월드컵+대륙컵+예선 등)가 동시에 진행돼
    # pending이 수십~백 건 이상일 수 있어 개별 commit 누적 비용이 체감됨.
    # [2026-07 추가 최적화] 개별 execute()도 batch에 모아 executemany()로
    # 한 번에 반영 — champions_engine/cup_engine과 동일하게 "1주 진행"
    # 체감 지연을 더 줄인다.
    if pending:
        conn2 = get_conn()
        _batch = []
        with team_so_far_scope():      # [2026-12 성능] 이 묶음 안에서는 클럽 경기가 진행되지 않는다(_TSF_SCOPE 주석)
            for m in pending:
                _sim_ai_match(t, m, batch=_batch)
        if _batch:
            conn2.executemany(
                """UPDATE intl_matches SET home_score=?, away_score=?,
                   pso_winner=?, pso_score=?, day=?, my_absence_reason=? WHERE id=?""",
                _batch)
        conn2.commit()
        conn2.close()

    # ── 예선 진행 ──
    # [2026-08 버그수정, 신민용 리포트: "유로 예선이 조별리그에서 영원히
    # 안 끝난다"] 이 블록이 kind=="wc_qual"만 통과시켜서, 유로 예선
    # (kind='cont_qual')은 매주 이 처리 자체를 건너뛰고 있었다 — 조별리그
    # 경기는 생성됐지만 마감 판정(_finalize_qual 호출)이 한 번도 안 불려서
    # status가 'qual_group'에 영원히 머물렀다.
    if t["kind"] in ("wc_qual", "cont_qual", "oly_qual"):   # [2026-10] U-23 올림픽 예선도 같은 엔진
        # [버그수정] t는 루프 시작 시의 스냅샷이므로 status를 DB에서 재조회한다.
        # _finalize_qual 내부에서 status='qual_po' or 'done'으로 갱신되기 때문에
        # 스냅샷 값으로 판정하면 PO 체제에서 다음 주차 호출이 누락될 수 있다.
        conn2 = get_conn()
        cur_row = conn2.execute(
            "SELECT status FROM intl_tournaments WHERE id=?", (t["id"],)).fetchone()
        conn2.close()
        status = cur_row["status"] if cur_row else t.get("status", "qual_group")

        # 조별리그: 완료 주차(그룹 구간 마지막 주)에 마감
        # [2026-07 수정] 예선이 이제 중간 휴식기(INTL_QUAL_START_DAY)
        # 기준이라, 완료 판정도 그 앵커로 계산해야 한다 — 옛 오프시즌
        # 앵커(INTL_GROUP_WEEKS)를 그대로 쓰면 이 조건이 영영 안 걸려서
        # 예선이 조별리그에서 멈춰버린다(실제로 이 버그로 재현됨).
        qual_group_last_day = _qual_round_day(t["year"], t["kind"], 5)
        qual_po_day = _qual_round_day(t["year"], t["kind"], 6)
        # [2026-09 신설] 2단계 체제(북미/아시아/아프리카)의 1차/2차 조별리그
        # 마감일 — 1차는 편도 3라운드(인덱스 0~2, 마지막=177일), 2차도
        # 편도 3라운드지만 인덱스 3~5(마지막=189일, 기존 단일단계 6라운드
        # 마지막 날짜와 우연히 같음 — 같은 일정표를 재사용하기 때문).
        qual_stage1_last_day = _qual_round_day(t["year"], t["kind"], 2)
        qual_stage2_last_day = _qual_round_day(t["year"], t["kind"], 5)
        # [2026-07 버그수정, 신민용 리포트: "플레이오프가 31주차에 열린다면서
        # 대진표에 팀만 뜨고 스코어가 영원히 안 나온다"] 이 마감 판정이
        # week 단위였다 — PO 경기 실제 day(214)가 그 주(31주차=211~217일)
        # 중간인데, week>=31이 그 주 첫날(211일)부터 이미 참이 돼서 실제
        # 경기 날짜가 오기도 전에 _finalize_qual_po가 불려버렸다.
        # _finalize_qual_po는 그 시점에 경기가 아직 미시뮬 상태(-1,-1)면
        # intl_matches 행은 그대로 둔 채 별도 코인플립(_sim_single_match_ai)
        # 으로만 승자를 정해버려서, 대회 결과(예선 통과)는 확정되는데 정작
        # 화면에 보이는 그 경기 박스는 스코어 없이 영원히 빈 채로 남았다.
        # day가 있으면 day 기준으로, 없으면(구버전 호출 등) week로 폴백한다.
        if status == "qual_group":
            ready = (day >= qual_group_last_day) if day is not None \
                    else (week >= day_to_week(qual_group_last_day))
            if ready:
                _finalize_qual(t)   # 직행 확정 or qual_po 생성
        # [2026-09 신설] 2단계 체제 1차 조별리그 마감 → 2차 조 편성
        elif status == "qual_stage1":
            ready = (day >= qual_stage1_last_day) if day is not None \
                    else (week >= day_to_week(qual_stage1_last_day))
            if ready:
                _finalize_qual_stage1(t)   # 2차 조 편성(qual_stage2로 전환)
        # [2026-09 신설] 2단계 체제 2차 조별리그 마감 → 직행/PO 확정
        elif status == "qual_stage2":
            ready = (day >= qual_stage2_last_day) if day is not None \
                    else (week >= day_to_week(qual_stage2_last_day))
            if ready:
                _finalize_qual_stage2(t)   # 직행 확정 or qual_po 생성
        # 플레이오프: 완료 시 마감
        elif status == "qual_po":
            ready = (day >= qual_po_day) if day is not None \
                    else (week >= day_to_week(qual_po_day))
            if ready:
                _finalize_qual_po(t)  # 플레이오프 승자 → qual_results
        return

    # 라운드 진행 — [2026-07 재설계, DB로 확인한 실제 버그: "예선은 끝났는데
    # 16강을 안 한다"] 예전엔 "각 단계는 정확히 1주씩 걸린다"고 가정한 week
    # 기반 plan 딕셔너리(last_group_week에 +1씩)로 다음 단계 트리거 시점을
    # 판정했다. 그런데 압축된 day 기반 일정(daily_match_capacity) 때문에
    # 한 단계가 여러 주에 걸치거나(예: 8강이 47~48주 두 주에 걸침), 조별
    # 리그 종료 주(day로 역산하면 실제로는 46주)가 하드코딩된
    # INTL_GROUP_WEEKS[1](47)와 안 맞는 경우가 생겼다 — 이러면 트리거
    # 주차가 아예 안 걸리거나 한 단계씩 밀려서 다음 라운드가 영원히
    # 안 생긴다. week 대신 stage 이름으로 "지금 어느 단계가 진행 중이고
    # 끝났는지"를 직접 판정하면 며칠/몇 주에 걸치든 항상 정확하다.
    big = (wc_tier(t["year"]) >= 48) if t["kind"] == "world" else False
    if t["kind"] == "world":
        _ko_seq = ["R32", "R16", "QF", "SF", "F"] if big else ["R16", "QF", "SF", "F"]
    elif t["kind"] == "region":
        # [2026-08 신설] 지역컵은 규모(브래킷 4/8/16강)가 지역마다 달라서,
        # 대회별 실제 참가국 수로 다시 계산해 그 브래킷 크기에 맞는
        # 지점부터 KO 시퀀스를 시작한다 — 조 편성 때 쓴 것과 같은
        # regional_cup_format()이라 값이 항상 일치.
        from constants import regional_cup_format
        _conn_rc = get_conn()
        _n_entries = _conn_rc.execute(
            "SELECT COUNT(*) n FROM intl_entries WHERE tournament_id=?", (t["id"],)).fetchone()["n"]
        _conn_rc.close()
        _bracket = regional_cup_format(_n_entries)["bracket_size"]
        _full_seq = ["R16", "QF", "SF", "F"]
        _start_idx = {16: 0, 8: 1, 4: 2, 2: 3}.get(_bracket, 1)
        _ko_seq = _full_seq[_start_idx:]
    elif t["kind"] == "power_eval":
        # [2026-09 신설] 랭킹 평가전 — 밴드당 4조×4팀=16개국, 조 1·2위
        # 8팀이 곧장 8강부터(16강 없음). 나머지 밴드(power_eval_extra,
        # KO 자체가 없음)는 이 분기를 타지 않는다(status가 'ko'로 안
        # 바뀌므로 아래 "status!='ko'면 return"에서 자동으로 빠짐).
        _ko_seq = ["QF", "SF", "F"]
    else:
        _ko_seq = ["R16", "QF", "SF", "F"]

    conn_s = get_conn()
    if t["status"] == "group":
        group_pending = conn_s.execute(
            "SELECT COUNT(*) n FROM intl_matches WHERE tournament_id=? AND stage='group' AND home_score=-1",
            (t["id"],)).fetchone()["n"]
        conn_s.close()
        if group_pending == 0:
            if t["kind"] == "power_eval_extra":
                # [2026-09 신설] 나머지(16개국 미만) 밴드는 조별리그만 하고
                # 끝 — KO 브래킷 자체가 없으므로 _finalize_groups(다음
                # 스테이지 대진 생성)를 부르지 않고 곧장 done 처리한다.
                # 우승/트로피 개념도 없어 _finish_tournament 대신 상태만
                # 바꾼다(파워랭킹 Layer A는 group 경기 결과만으로 이미
                # 충분히 반영됨).
                conn_d = get_conn()
                conn_d.execute("UPDATE intl_tournaments SET status='done' WHERE id=?", (t["id"],))
                conn_d.commit()
                conn_d.close()
            else:
                _finalize_groups(t, _ko_seq[0], week)
        return

    if t["status"] != "ko":
        conn_s.close()
        return

    _repair_unadvanced_group_teams(t)   # [2026-11] 예전 세이브의 조 3위 alive 잔존 보정

    # [2026-07 재설계, KO 셸 사전생성에 맞춰 재작성] 예전엔 "stage!='group'
    # 인 미완료 행이 하나라도 있으면 이번 주차엔 할 게 없다"고 판단했는데,
    # 이제 R16~결승/3-4위전 전 스테이지가 대회 시작 시점에 이미
    # placeholder(home='', away='')로 전부 존재한다 — 그러면 이 조건이
    # 대회 내내(마지막 스테이지가 끝나기 전까지) 항상 참이 되어 다음
    # 라운드가 영원히 대진 확정이 안 되는 회귀가 생긴다. 이제 각 스테이지를
    # "채워졌는지(home!='')"와 "다 끝났는지(home_score!=-1)"로 직접 걸어서
    # 확인한다 — _ko_seq 순서대로 훑으며, 채워지고 끝난 스테이지인데 바로
    # 다음 스테이지가 아직 채워지지 않았으면 그 전환을 진행한다.
    def _stage_rows(stage):
        return conn_s.execute(
            "SELECT home, away, home_score FROM intl_matches WHERE tournament_id=? AND stage=?",
            (t["id"], stage)).fetchall()

    for i, cur_stage in enumerate(_ko_seq[:-1]):
        rows = _stage_rows(cur_stage)
        if not rows:
            continue
        if any(r["home"] == "" for r in rows):
            # 이 스테이지가 아직 채워지지 않았다 = 그 이전 단계가 아직
            # 안 끝났다는 뜻(정상 — 순서대로면 여기서 멈춰야 함).
            conn_s.close()
            return
        if any(r["home_score"] == -1 for r in rows):
            # 채워졌지만 아직 진행 중.
            conn_s.close()
            return
        next_stage = _ko_seq[i + 1]
        next_rows = _stage_rows(next_stage)
        if next_rows and all(r["home"] == "" for r in next_rows):
            conn_s.close()
            _advance_knockout(t, cur_stage, next_stage, week)
            return
        # next_stage가 이미 채워졌으면(직전 호출에서 처리됨) 계속 다음으로.

    # 여기 도달 = 마지막 KO 스테이지(F, 그리고 있다면 TP)까지 전부 채워짐.
    # F/TP 완료 여부를 확인해 대회 종료를 트리거한다.
    f_rows = _stage_rows("F")
    tp_rows = _stage_rows("TP")
    conn_s.close()
    f_done = bool(f_rows) and all(r["home"] != "" and r["home_score"] != -1 for r in f_rows)
    tp_done = (not tp_rows) or all(r["home"] != "" and r["home_score"] != -1 for r in tp_rows)
    if f_done and tp_done:
        _finish_tournament(t, week)


# ─────────────────────────────────────────────
# 경기 시뮬 (AI)
# ─────────────────────────────────────────────

def _entry(tid, country):
    key = (tid, country)
    cached = _entry_cache.get(key)
    if cached is not None:
        return cached
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM intl_entries WHERE tournament_id=? AND country=?",
        (tid, country)).fetchone()
    conn.close()
    val = dict(row) if row else {"ovr": 50, "flag": "", "grade": "F"}
    _entry_cache[key] = val
    return val


# [2026-09 신설] 국가대표 경기 전력차 계수 — 아래 _match_outcome의
# docstring에 이 값의 실측 유도 과정이 있다(예전엔 그 함수 안의 지역변수
# 리터럴이었다). 클럽(game_engine._match_win_probs)의 diff 계수 0.020과
# 쌍을 이루는 값이며, 둘의 비(_INTL_DIFF_TO_CLUB_SCALE)가 "국가대표 OVR
# 1점 = 클럽 OVR 몇 점에 해당하는가"다 — _gen_intl_score가 스코어
# 생성에 쓴다(그 함수 주석 참고).
_INTL_DIFF_COEF = 0.0452
_CLUB_DIFF_COEF = 0.020          # game_engine._match_win_probs의 diff 계수
_INTL_DIFF_TO_CLUB_SCALE = _INTL_DIFF_COEF / _CLUB_DIFF_COEF   # ≈ 2.26

# 스코어(몇 대 몇) 생성에 쓰는 전력차 환산비 — _gen_intl_score 참고.
# 이론적으로는 위 _INTL_DIFF_TO_CLUB_SCALE(2.26, 승패 판정과 완전히 같은
# 스케일)이 맞지만, 실측하면 국제대회 득점환경이 너무 뜨거워진다. 실제
# 세이브 2시즌치 국제경기 1,256건의 전력차·승패를 그대로 재사용하고
# 스코어만 배율별로 25회씩 재생성한 결과:
#     배율   경기당총골(예선/본선)   강팀 4골차+ (전력차 0~5 / 10~15 / 25+)
#     1.00      3.40 / 3.13          4.5% / 17.1% / 41.5%
#     1.20      3.50 / 3.19          4.8% / 20.0% / 48.7%
#     1.60      3.70 / 3.31          5.3% / 24.7% / 62.3%
#     1.80      3.82 / 3.37          5.6% / 28.5% / 66.8%
#     2.26      4.15 / 3.52          6.2% / 34.7% / 77.7%
#   (수정 전 원본: 예선 3.02 / 본선 2.97 — 다만 그 값은 전력차 15~42
#    구간이 통째로 죽어 있던 상태의 값이다. _gen_score 톱니 주석 참고.)
# 실제 국제축구는 월드컵 본선 약 2.6~2.8골, 대륙별 예선 약 3.0~3.3골이다.
# 1.60을 고른 이유:
#   · 예선 3.70 / 본선 3.31 — 톱니 수정으로 불가피하게 오르는 폭(1.00에서
#     이미 3.40/3.13) 위에서 가장 현실값에 가까운 구간.
#   · 전 세계 최대 격차(상위국 97 vs 최약체 47.7 ≈ 49점)가 ×1.6 = 78로
#     _GEN_SCORE_ANCHORS의 극초압도 앵커(80) 바로 앞에 닿는다 — "오스트레일리아
#     31-0 아메리칸사모아"(역사상 단 한 번, FIFA 75위 vs 203위)가 정확히
#     그 정도 극단에서만 가능해진다. 원본(배율 1.0)에서는 이 구간이 도달
#     불가능한 죽은 코드였다.
#   · 이변 완화(_GEN_SCORE_UPSET_FADE=20)가 국가대표 전력차 12.5점에서
#     완전히 걸린다(원본은 20점 — 월드컵 본선에서는 사실상 도달 불가).
# 득점이 많다/적다고 느끼면 이 값 하나만 위 표대로 조정하면 된다.
_INTL_MARGIN_DIFF_SCALE = 1.6


# [2026-10 신설, 신민용 확정 "F2": 국가대표 전용 OVR 수준 곡선]
# 리그·국내컵(game_engine._LEAGUE_CUP_OVR_CURVE_PTS, 1.3/1.6/2.0배)과 같은
# 원칙 — "같은 5점 차이라도 90 vs 85보다 100 vs 95가 더 큰 실질 차이" —
# 이지만 국가대표는 따로, 더 완만하게 잡는다:
#   85 이하 1.0배 / 85~90 1.2배 / 90~95 1.3배 / 95~100 1.4배 / 100 초과 1.4배 연장
#   원시 5점 차이의 실질 차이: 80 vs 75 → 5.0, 90 vs 85 → 6.0,
#   95 vs 90 → 6.5, 100 vs 95 → 7.0
# 기울기 _INTL_DIFF_COEF(0.0452)는 그대로 둔다(신민용 확정). 곡선에 맞춰
# 기울기를 다시 낮추면(브라질-한국 승률 유지 목적) 85 이하 구간 — 예선의
# 80 vs 72 같은 경기 — 이변률이 6% → 17~21%로 뛰는 게 사전 비교에서
# 확인됐다. 기울기 고정이면 85 이하 경기(대부분의 예선)는 예전과 완전히
# 같고, 상위권(88+)끼리의 차이만 조금 더 크게 반영된다.
# 사전 비교(공식 기준, 강팀 승/무/패 %):
#   브라질(96.7)-대한민국(86.0) 중립  현재 85/13/2 → F2 87/11/2
#   대한민국(86.0)-필리핀(60.0) 예선  현재 92/5/3  → F2 92/5/3
#   브라질(96.7)-프랑스(96.0) 중립    현재 41/23/35 → F2 43/23/34
#   브라질(96.7)-아르헨티나(94.4) 중립 현재 49/22/29 → F2 54/21/25
# 챔스·유로파 곡선(competition_common), 리그·국내컵 곡선(game_engine)과는
# 별개다 — 국가대표 OVR(상위 11명 평균)은 클럽보다 격차가 압축돼 있어서
# 같은 곡선을 그대로 쓰면 과하다.
_INTL_OVR_CURVE_PTS = [(85.0, 85.0), (90.0, 91.0), (95.0, 97.5), (100.0, 104.5)]
_INTL_OVR_TOP_SLOPE = 1.4


def _intl_effective_ovr(ovr):
    """국가대표 전용 OVR 수준 곡선(위 _INTL_OVR_CURVE_PTS)."""
    pts = _INTL_OVR_CURVE_PTS
    if ovr <= pts[0][0]:
        return ovr
    if ovr >= pts[-1][0]:
        return pts[-1][1] + (ovr - pts[-1][0]) * _INTL_OVR_TOP_SLOPE
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= ovr <= x1:
            return y0 + (ovr - x0) * (y1 - y0) / (x1 - x0)
    return ovr


def _intl_effective_diff(h_ovr, a_ovr):
    """[2026-10 신설] 국가대표 실질 전력차 = 곡선(홈) − 곡선(원정).
    승/무/패(_match_outcome)와 스코어(_gen_intl_score 호출부)가 같은 값을
    쓴다 — 리그·국내컵도 곡선 적용 diff를 _gen_score에 그대로 넘긴다.
    승부차기(_resolve_pso)는 원래 전력 영향을 ±10%로 작게 묶어둔 공식이라
    원시 OVR차를 그대로 쓴다."""
    return _intl_effective_ovr(h_ovr) - _intl_effective_ovr(a_ovr)


# [2026-10 A* 꼬리, 신민용 확정] 국가대표 AI 경기 승/무/패 꼬리 상수.
# 예전 공식은 직선식에 고정 클램프(중립: 승 ≤ .95 / 무 ≥ .05 / 패 ≥ .02,
# 예선: 홈 승 ≥ .04)를 씌워서, 실질 전력차 약 15 이상(예: 100 vs 80)부터는
# 100 vs 60이든 100 vs 80이든 무 4.9% / 패 2.0%로 똑같이 포화됐다(예선
# 원정에서는 약팀 홈 승률이 4%까지). 또 홈 하한(.04)과 원정 하한(.02)이
# 달라 중립 경기도 극단 격차에서 대칭이 아니었다(약팀이 홈 칸이면 3.8%,
# 원정 칸이면 2.0%).
# 이제 클램프 없이:
#   · 약팀 승: 실질차 _INTL_TAIL_LOSS_START까지(예선은 같은 확률 지점까지)
#     예전 직선식 그대로, 그 뒤로는 _INTL_TAIL_LOSS_DECAY마다 1/e로 감소.
#   · 무승부: 실질차 _INTL_TAIL_DRAW_START까지 예전 직선식(0.24 − 0.009×차),
#     그 뒤로는 _INTL_TAIL_DRAW_DECAY마다 1/e로 감소(거의 평평 — 0.5% 안팎).
#   · 강팀 승 = 1 − 무 − 약팀 승. 0이 되는 확률은 없다(작은 이변은 남는다).
#   · 예선(비중립)은 예전 비대칭 머리(홈 0.46 + diff×계수)를 그대로 두고
#     같은 꼬리만 붙인다 — 동전력 홈 46 / 24 / 30 유지.
# 자동 탐색(S1)과 3시드 × 4시즌 대회 검증(S2) 결과(중립, 강팀 승/무/패 %):
#   97 vs 94  58.4 / 20.3 / 21.3 (예전과 동일)
#   100 vs 90 86.6 / 11.85 / 1.50 (예전 87.3 / 10.9 / 1.8)
#   100 vs 80 97.6 / 1.95 / 0.43  (예전 93.1 / 4.9 / 2.0)
#   100 vs 70 99.3 / 0.57 / 0.14  (예전 93.1 / 4.9 / 2.0 포화값)
#   100 vs 60 99.4 / 0.54 / 0.044 (예전 93.1 / 4.9 / 2.0 포화값)
#   하한이 안 걸리던 실질차 0~8 구간은 예전과 0.5%p 이내.
#   예선 조에서 실질차 15+ 약팀 상대로 한 번이라도 못 이긴 강팀 35.2% → 16.4%.
_INTL_TAIL_LOSS_START = 8.7
_INTL_TAIL_LOSS_DECAY = 8.8
_INTL_TAIL_DRAW_START = 26.0
_INTL_TAIL_DRAW_DECAY = 178.0


def _intl_outcome_probs(diff, neutral):
    """[2026-10 A* 꼬리] 실질 전력차 diff(홈 − 원정, 곡선·감독 보정 포함)로
    (홈 승, 무, 원정 승) 확률을 낸다. 합은 항상 1, 모든 값 > 0.
    neutral=True면 diff 부호만 뒤집어 대칭, False면 예선용 비대칭(홈 우세)."""
    c = _INTL_DIFF_COEF
    x = abs(diff)
    d_start, d_decay = _INTL_TAIL_DRAW_START, _INTL_TAIL_DRAW_DECAY
    l_start, l_decay = _INTL_TAIL_LOSS_START, _INTL_TAIL_LOSS_DECAY
    if x <= d_start:
        dw = 0.24 - 0.009 * x
    else:
        dw = (0.24 - 0.009 * d_start) * math.exp(-(x - d_start) / d_decay)
    # 꼬리가 시작되는 지점의 약팀 승률(중립 직선식 값, 약 2.6%)
    l_sw = (1.0 - (0.24 - 0.009 * l_start)) / 2.0 - l_start * c
    if neutral:
        if x <= l_start:
            under = (1.0 - (0.24 - 0.009 * x)) / 2.0 - x * c
        else:
            under = l_sw * math.exp(-(x - l_start) / l_decay)
        fav = 1.0 - dw - under
        return (fav, dw, under) if diff >= 0 else (under, dw, fav)
    if diff >= 0:
        # 홈이 강팀: 원정 약팀 승률 머리 = 1 − (0.46 + x·c) − (0.24 − 0.009x)
        x_sw = (1.0 - 0.46 - 0.24 - l_sw) / (c - 0.009)
        if x <= x_sw:
            aw = 1.0 - (0.46 + x * c) - (0.24 - 0.009 * x)
        else:
            aw = l_sw * math.exp(-(x - x_sw) / l_decay)
        return 1.0 - dw - aw, dw, aw
    # 원정이 강팀: 홈 약팀 승률 머리 = 0.46 − x·c
    x_sw = (0.46 - l_sw) / c
    if x <= x_sw:
        hw = 0.46 - x * c
    else:
        hw = l_sw * math.exp(-(x - x_sw) / l_decay)
    return hw, dw, 1.0 - dw - hw


def _match_outcome(h_ovr, a_ovr, knockout, neutral=False, h_mgr=0.0, a_mgr=0.0):
    """'home'/'draw'/'away' 반환 (KO는 무승부 → 승부차기).
    [수정] 무승부 확률을 전력차에 반비례하도록 개선 (기존 dw=0.22 고정 →
    전력차 무관하게 항상 22% 무승부였음. 국내리그 _match_win_probs와 같은 취지).

    [2026-07 재조정, 신민용 지적: 대한민국(A급, OVR≈84) vs 필리핀(E급,
    OVR≈51)처럼 33점 차이나는 예선에서도 필리핀 승률이 7%나 나와 이변이
    너무 잦았다] game_engine._match_win_probs와 동일한 취지로 diff 반영폭을
    올렸다 — diff=0(균형)은 기존과 동일하게 유지, 격차가 클수록(diff 20~
    이상) 훨씬 더 확실하게 강팀 쪽으로 쏠리도록 기울기만 가파르게 했다.

    [2026-09 확장, 신민용 확정: "아시안컵/월드컵/동아시안컵/유로/코파 등
    국가끼리 붙는 국제대회는 홈 어드벤티지 없이 둘 다 원정"] 이 함수는
    docstring과 달리 diff=0이어도 홈 46%/원정 30%로 비대칭이었다(클럽
    대항전 결승 작업 때 이미 확인된 것과 같은 특성) — neutral=True면
    diff=0에서 정확히 hw==aw인 진짜 대칭 공식을 쓴다. 호출부는 그 대회의
    kind가 예선(wc_qual/cont_qual)이 아닐 때만 이 플래그를 켠다 — 월드컵
    예선처럼 실제 각국 홈/원정 2연전으로 치르는 대회는 그대로 편향을
    유지한다(이번 요청 범위 밖).

    [2026-09 재조정, 신민용 리포트: "96·97로 거의 도배된 국대가 89~91에
    96·94 한둘 섞인 팀한테 월드컵에서 지기도 하던데 밸 잘못 잡은 거
    아니냐"] he_ovr/a_ovr(intl_engine._nat_team_ovr → 실제 스쿼드가 있으면
    database.get_country_avg_squad_ovr, 포지션당 상위 3명 평균의 포지션간
    평균)로 두 팀을 계산해보면, "스타 한둘"은 그 포지션 하나의 top_n=3
    평균에만 살짝 반영될 뿐 나머지 9개 포지션엔 전혀 영향을 못 줘서,
    실제 diff는 보이는 인상(96~97 vs 89~91)보다 작게(대략 5~8점) 잡힌다.
    그런데 이 diff*0.022 기울기로는 diff=6.5에서도 favorite 승률이 겨우
    55%(언더독 27%)라 "거의 도배한" 팀이 4번에 1번꼴로 지는 셈이었다 —
    diff=33처럼 이미 포화(0.95 클램프)되는 극단적 격차는 그대로 두고,
    중간 격차(diff 5~15)에서만 훨씬 더 확실하게 강팀 쪽으로 쏠리도록
    기울기를 0.022 → 0.0325로 올린다(diff=33은 0.0325로도 어차피 그대로
    0.95 클램프라 기존 재조정 사례엔 영향 없음 — diff=6.5 기준 favorite
    승률 약 55%→65%, 언더독 약 27%→18%로 변화).

    [2026-09 재보정, 국가대표 OVR을 "리그와 같은 규칙"(OVR 상위 11명 평균,
    database.get_country_best_xi_ovr)으로 바꾼 데 따른 후속 조정] 전력값의
    스케일 자체가 바뀌면 같은 계수라도 승률이 달라진다 — 기존 공식(포지션당
    상위 3명 평균)은 약팀을 더 크게 저평가해서 강팀-약팀 격차가 실제보다
    부풀려져 있었다. 신규 세계 실측으로 두 스케일의 격차를 회귀한 결과,
    월드컵 본선급 32개국 496쌍 기준 평균 격차가 5.12 → 3.72(기울기 0.7197)로
    줄었다(전 세계 211개국 22,155쌍 기준으로는 18.52 → 16.68, 기울기 0.8886
    — 예선처럼 격차가 큰 매치업은 어차피 0.95 클램프라 계수 영향이 없다).
    그래서 본선급 기울기로 나눠 0.0325 / 0.7197 ≈ 0.0452로 올려, 이 재설계
    전에 신민용이 맞춰둔 승률(예: 브라질 vs 대한민국 강팀승 약 86%)을 그대로
    유지한다. 실측 대조는 아래 확인:
        브라질 vs 대한민국  기존 diff +13.18 → 신규 +10.00
        아르헨티나 vs 파나마 기존 +11.24 → 신규 +8.73
        대한민국 vs 괌      기존 +37.03 → 신규 +33.45 (양쪽 다 클램프 구간)

    [2026-10 F2, 신민용 확정] diff를 원시 OVR차 대신 국가대표 전용 곡선
    적용 차이(_intl_effective_diff)로 낸다 — 중립(본선)·비중립(예선)
    양쪽 모두. 기울기(_INTL_DIFF_COEF)·무승부식·클램프는 그대로다.
    85 이하끼리의 경기는 곡선이 항등이라 예전과 완전히 같다.

    [2026-10 A* 꼬리, 신민용 확정] 고정 상한·하한(승 ≤ .95, 무 ≥ .05,
    패 ≥ .02, 예선 홈 승 ≥ .04)을 없애고 이변 확률이 격차에 따라 계속
    줄어드는 꼬리로 바꿨다 — 실제 계산은 _intl_outcome_probs. 감독 보정·
    곡선·기울기·난수 소비(random.random() 1회)는 그대로다.
    """
    from constants import MANAGER_MATCH_REL
    if MANAGER_MATCH_REL and (h_mgr or a_mgr):
        # [2026-11 상대 비교형] 감독 가산은 팀 전력 단위 — 곡선 앞에서 더한다.
        h_ovr, a_ovr, h_mgr, a_mgr = h_ovr + h_mgr, a_ovr + a_mgr, 0.0, 0.0
    diff = _intl_effective_diff(h_ovr, a_ovr)
    # [2026-10 6번 ③-1 대표팀] 감독 능력 보정은 곡선 뒤(기본 0 = 예전과 같음).
    diff = diff + (h_mgr - a_mgr)
    hw, dw, aw = _intl_outcome_probs(diff, neutral)
    # [2026-11] 상위 레벨은 공통 상위 표(game_engine._ai_top_probs). 예선(비중립)은 고정 홈 이점.
    from game_engine import _ai_top_blend, _AI_TOP_HOME_FIXED
    hw, dw, aw = _ai_top_blend((hw, dw, aw), h_ovr, a_ovr,
                               (0.0 if neutral else _AI_TOP_HOME_FIXED) + (h_mgr - a_mgr))
    roll = random.random()
    if roll < hw:
        return "home"
    elif roll < hw + dw:
        return "draw"
    return "away"


def _gen_intl_score(outcome, diff=0.0, top=None):
    """[2026-09 수정, 신민용 요청: "오스트레일리아 31-0 아메리칸사모아,
    대한민국 16-0 네팔 같은 A매치 역사적 대승이 재현 가능해야 한다"]
    allow_extreme=True로 넘겨 game_engine._gen_score의 극초압도 구간
    (adv>=80, 정의부 주석 참고)을 국가대표 경기에 한해 열어준다.

    [2026-09 재수정, 신민용 리포트: "약팀이 강팀을 5대0으로 이기는 경우도
    있던데 이건 이상한데 / 무언가 과하게 가중치를 주는 거 같기도 하고"]
    원인은 한 경기를 정하는 두 단계가 서로 다른 전력차 스케일을 쓰고
    있었던 것이다:
      · 승/무/패는 _match_outcome이 국가대표 전용 계수(_INTL_DIFF_COEF
        =0.0452)로 정한다 — 클럽(_match_win_probs, 0.020)의 2.26배다.
        국가대표 OVR(상위 11명 평균)은 클럽보다 격차가 압축돼 있어서
        (월드컵 본선급 평균 3.7점) 같은 계수로는 이변이 너무 잦았기
        때문에 신민용이 직접 맞춰둔 값이다(그 함수 주석의 회귀 실측표).
      · 그런데 '몇 대 몇'은 _gen_score에 **원본 diff를 그대로** 넘겼다.
        _gen_score의 구간 임계값(15/30/58/80)과 언더독 완화 폭
        (_GEN_SCORE_UPSET_FADE=20)은 전부 **클럽 OVR 단위**로 잡힌
        값이라, 국가대표 경기는 전력차가 아무리 커도 거의 전부 "박빙"
        구간에 들어가고 언더독 완화(u=adv/20)도 사실상 안 걸렸다.
        예: 잉글랜드(97.4) vs 대한민국(85.9)은 승패 쪽에서는 강팀승
        86%(=확실한 우세)로 계산되는데, 스코어 쪽에서는 u=0.57·
        t=0.76(박빙)이라 약팀이 이기면 3~4골차도 나올 수 있었다.
    이제 국가대표 전력차를 클럽 스케일로 환산한 diff를 넘긴다
    (_INTL_MARGIN_DIFF_SCALE=1.6). 이론적으로 맞는 환산비는 두 계수의
    비(0.0452/0.020 = 2.26)인데, 그 값으로는 국제대회 득점환경이 실제보다
    뜨거워지는 게 실측으로 확인돼(예선 4.15골/경기) 득점환경 목표로
    따로 캘리브레이션했다 — 배율별 실측표는 _INTL_MARGIN_DIFF_SCALE
    정의부에 있다.

    부수효과(의도된 것):
      · 강팀은 전력차만큼 확실하게 크게 이긴다(월드컵 예선 대량득점).
      · 언더독 승리는 근소승으로 수렴한다(_GEN_SCORE_UPSET_FADE가 이제
        국가대표 diff 12.5점에서 완전히 걸린다 — 20/1.6. 원본은 20점이라
        월드컵 본선 전력차로는 사실상 도달 불가였다).
      · 다만 남은 "약팀의 대승"은 대부분 전력차 0~5 구간에서 나오고, 그
        구간은 이 엔진 입장에서 진짜 호각이다 — 신민용이 "약팀"이라고
        보는 매치업이 실제로는 전력차 몇 점밖에 안 되는 경우(상위 10개국이
        전부 95.2~97.4에 몰려 있는 국가대표 OVR 압축)가 근본 원인이고,
        그건 이 함수가 아니라 국가등급↔선수재능 분리 쪽 과제다.
      · adv>=80(극초압도, 31-0류) 구간이 처음으로 실제로 열린다. 원본
        diff로는 전 세계 최대 격차(약 50점)로도 80에 도달할 수 없어서
        이 구간이 여태 도달 불가능한 죽은 코드였다."""
    from game_engine import _gen_score
    # [2026-11 2단계] top=(홈 전력, 원정 전력)이면 상위 레벨은 공통 상위 점수 표(game_engine._ai_score_weights).
    return _gen_score(outcome, (diff or 0.0) * _INTL_MARGIN_DIFF_SCALE,
                      allow_extreme=True, top=top)


def _resolve_pso(h_ovr, a_ovr, neutral=False):
    """승부차기: 전력이 살짝 유리하게.
    [2026-09 확장] PSO 자체는 애초에 홈/원정 구분 없는 순수 OVR차 공식이라
    neutral 유무로 결과가 달라지진 않는다 — 시그니처만 _match_outcome과
    맞춰 호출부를 단순하게 둔다."""
    p_home = 0.5 + max(-0.1, min(0.1, (h_ovr - a_ovr) * 0.006))
    winner_home = random.random() < p_home
    score = random.choice(["5-4", "4-3", "4-2", "3-2", "5-3"])
    return winner_home, score


# [2026-08 신설, 신민용 요청: "월드컵 로테이션도 중요하며 출전을 몇 번
# 했는지만 표시해줘" + "선발 기준은 OVR/나이 위주로"] ui/formation_widget.py
# 의 _INTL_STARTER_POSITIONS/_INTL_BENCH_POSITIONS와 완전히 동일한 값 —
# get_or_create_intl_squad가 26인 풀을 새로 뽑을 때 쓰는 포지션 구성이라
# 두 파일이 어긋나면 화면에 보이는 26인과 실제 고정된 26인이 갈라진다
# (UI 쪽은 PyQt 의존이라 여기서 직접 import하지 않고 그대로 복제 유지 —
# 값을 바꿀 땐 반드시 양쪽 다 같이 바꿔야 한다).
_INTL_MATCHDAY_STARTER_POS = ["GK", "CB", "CB", "LB", "RB", "CM", "CM", "CAM", "LW", "RW", "ST"]
_INTL_MATCHDAY_BENCH_POS = ["GK", "GK", "CB", "CB", "LB", "RB",
                            "CDM", "CM", "CAM", "CM", "ST", "ST", "ST", "ST", "ST"]
_INTL_MATCHDAY_FULL_POS = _INTL_MATCHDAY_STARTER_POS + _INTL_MATCHDAY_BENCH_POS
# [2026-08 버그수정, 신민용 리포트: "월드컵 출전기록이 이상하게 흩어진다
# — 주전 골키퍼도 3연속 못 뛰고 2/3·1/3·0/3으로 나뉜다"] 예전엔 여기서
# "이미 뛴 횟수 1회당 선발 점수 -1.0" 로테이션 페널티를 매 경기 다시
# 매겨 포지션별 선발을 처음부터 다시 경쟁시켰다. 그런데 이 AI 26인
# 풀에는(내 선수와 달리) 부상·출전정지 같은 결장 사유가 애초에 없어서,
# 그 페널티가 사실상 "OVR이 비슷한 후보를 강제로 돌아가며 세우는" 역할만
# 했다 — 같은 포지션 후보끼리 OVR이 2~3점만 차이나도(백업 골키퍼가
# 흔히 그렇다) 한두 경기 만에 순위가 뒤집혔다. 실제 대표팀은 그렇게
# 매 경기 주전을 바꾸지 않는다(특히 골키퍼는 부상 아니면 대회 내내
# 거의 고정). 그래서 지금은 대회에서 처음 소집되는 시점에 포지션별
# 최적 11명을 딱 한 번 뽑아 고정하고(database.set_intl_squad_starters),
# 이후 이 대회의 모든 경기는 그 표시를 그대로 따른다 — 출전횟수는
# 계속 집계하되(화면 표시용) 다음 선발에 더 이상 영향을 주지 않는다.


_intl_formation_cache: dict = {}


def _intl_formation_for(tournament_id, country, pool):
    """[2026-09 버그수정, 신민용 리포트: "챔스나 코파 같은 국대 라인업이
    실제 포메이션과 다르게 뜬다(리그는 정상인데) — 원래는 경기 상세에서
    포메이션이 제대로 떴었다"] 국가대표는 클럽(teams.formation)과 달리
    포메이션을 저장할 자리가 없어서, 스타팅 11을 항상 고정된 임의 배치
    (_INTL_MATCHDAY_STARTER_POS, 어떤 이름있는 FORMATION_SLOTS 값과도
    안 맞는 모양)로만 뽑아왔다 — 그 결과 tactical_engine.simulate_tactical_
    match에 home_formation/away_formation을 못 넘겨서(그 함수 docstring
    "포메이션이 5-2-3인데 라인업 화면엔 4-2-2-2로 뜬다" 문제의 국가대표판),
    화면엔 나라 불문 항상 같은 애매한 모양(대충 4-2-2-2로 보임)만 떴다.

    이제 그 나라 26인 풀의 실제 포지션 구성을 formation_logic.
    formation_fit_penalty로 모든 FORMATION_SLOTS 후보와 비교해, 가장 잘
    맞는(페널티가 가장 낮은) 포메이션을 이름 그대로 골라 쓴다 — 무작위
    요소가 전혀 없는 결정론적 계산이라(같은 26인 풀이면 항상 같은 결과),
    대회 내내(풀이 고정되는 동안) 같은 포메이션을 안정적으로 유지하면서도
    나라마다 실제로 다른 이름의 포메이션이 나온다. 대회당(tournament_id,
    country) 1번만 계산하도록 세션 캐시를 둔다."""
    key = (tournament_id, country)
    if key in _intl_formation_cache:
        return _intl_formation_cache[key]
    # [2026-10 변경, 신민용: "대표팀도 이제 감독 성향에 맞춰서 포메이션이 정해지는
    # 원리로"] 클럽(_shuffle_formations)과 같은 선택기 — 스쿼드 적합도 60% +
    # 감독 성향 30% + 랜덤 10%(formation_logic.choose_formation_prepped) — 로
    # 그 대회를 맡은 감독(national_objectives에 대회 시작 때 기록된 감독, 없으면
    # 지금 재임 감독)의 3축을 넣어 고르고, intl_formations에 (대회, 나라)당 한 번
    # 저장한다. 그 뒤로는 저장값을 그대로 읽는다 — 대회 내내, 그리고 나중에
    # 기록실에서 다시 볼 때도 같은 포메이션.
    # 난수는 (월드 salt, 대회, 나라)에서 파생한 Random만 쓴다(전역 random 불변).
    # 이 변경 전에 주전 자리(intl_squad.slot)가 이미 확정된 대회는 그 자리
    # 구성과 똑같은 포메이션을 찾아 저장한다 — 진행 중이던 대회의 배치가 바뀌지
    # 않게.
    from constants import FORMATION_SLOTS
    from database import get_conn
    conn = get_conn()
    try:
        try:
            row = conn.execute(
                "SELECT formation FROM intl_formations WHERE tournament_id=? AND country=?",
                (tournament_id, country)).fetchone()
        except Exception:
            row = None
        if row and row[0] in FORMATION_SLOTS:
            _intl_formation_cache[key] = row[0]
            return row[0]
        name, mgr_id = _intl_formation_compute(conn, tournament_id, country, pool)
        try:
            conn.execute(
                "INSERT OR REPLACE INTO intl_formations(tournament_id, country, formation, "
                "manager_id) VALUES(?,?,?,?)", (tournament_id, country, name, mgr_id or 0))
            conn.commit()
        except Exception:
            pass
    finally:
        conn.close()
    _intl_formation_cache[key] = name
    return name


def _intl_formation_compute(conn, tournament_id, country, pool):
    """_intl_formation_for의 "아직 저장값이 없을 때 고르는" 부분만 떼어 낸 것(저장·캐시 없음) —
    (포메이션 이름, 감독 id). 전역 random을 쓰지 않는다(파생 Random만). [2026-11-13] 화면 미리보기
    (preview_intl_lineup)가 DB에 아무것도 쓰지 않고 같은 값을 얻으려고 분리했다 — 계산 내용은 예전 그대로."""
    try:
        _done = [r[0] for r in conn.execute(
            "SELECT slot FROM intl_squad WHERE tournament_id=? AND country=? "
            "AND starter=1 AND COALESCE(slot,'')<>''", (tournament_id, country))]
    except Exception:
        _done = []
    name = _formation_from_slots(_done)
    mgr_id, style = _intl_manager_style(conn, tournament_id, country)
    if not name and _v4_on():
        # [2026-11 v4] 26인(+ 발탁된 나) 선발 점수 × 자리 적합도로 포메이션별 베스트 11 → 전력 85 + 성향 15.
        from squad import intl_squad_v4 as _v4
        name = _v4.choose_formation(_v4_pool_with_scores(tournament_id, country, pool), style)[0]
    if not name:
        from squad.formation_logic import prep_roster, choose_formation_prepped
        import zlib as _z
        from database import get_world_salt
        rng = random.Random(_z.crc32(
            f"intlform:{get_world_salt()}:{tournament_id}:{country}".encode("utf-8")))
        name, _pen = choose_formation_prepped(
            prep_roster(pool), "4-4-2", (style or {}).get("style_attack") or "BALANCED",
            rng=rng, style=style)
    return name, mgr_id


def preview_intl_lineup(tournament_id, country, pool):
    """[2026-11-13 신설, 신민용 리포트: "메인 화면 좌측 국대 포메이션은 4-4-2인데 경기 상세·기록실은 4-3-3"]
    화면(메인 포메이션 위젯) 전용 — 그 대회 그 나라가 실제 경기에서 쓰는 포메이션과 선발 11명
    (_intl_tactical_lineup과 같은 재료·규칙: 대회 포메이션 + 나이 보정 점수 _greedy_fill_slots)을 돌려준다.
    pool은 호출부가 이미 받아 둔 get_or_create_intl_squad 결과(26인). **DB에 아무것도 쓰지 않는다** —
    포메이션이 아직 저장되지 않은 대회(첫 경기 전)는 저장 없이 같은 계산으로 미리 보여 주고, 실제 저장은
    예전처럼 경기 쪽(_intl_formation_for)이 한다(화면을 열었는지와 무관하게 경기 결과가 같다).
    반환: (포메이션 이름, FORMATION_SLOTS 순서 라인업[행 dict 또는 None]) — 풀이 8명 미만이면 (None, None)."""
    from constants import FORMATION_SLOTS
    from squad.formation_logic import _greedy_fill_slots
    if not pool or len(pool) < 8:
        return None, None
    key = (tournament_id, country)
    formation = _intl_formation_cache.get(key)
    if formation not in FORMATION_SLOTS:
        from database import get_conn
        conn = get_conn()
        try:
            try:
                row = conn.execute(
                    "SELECT formation FROM intl_formations WHERE tournament_id=? AND country=?",
                    (tournament_id, country)).fetchone()
            except Exception:
                row = None
            if row and row[0] in FORMATION_SLOTS:
                formation = row[0]
            else:
                # 월드 salt는 처음 읽힐 때 meta에 확정된다(database.get_world_salt) — 화면이 그 시점을
                # 앞당기면 안 되므로, 아직 확정 전이면 미리보기를 하지 않는다(호출부가 예전 표시로 폴백).
                try:
                    import database as _db
                    _salt_ready = (_db._world_salt_cache is not None or conn.execute(
                        "SELECT 1 FROM meta WHERE key='world_salt' AND COALESCE(value,'')<>''").fetchone())
                except Exception:
                    _salt_ready = False
                if not _salt_ready:
                    return None, None
                formation = _intl_formation_compute(conn, tournament_id, country, pool)[0]
        finally:
            conn.close()
    slot_order = FORMATION_SLOTS.get(formation, _INTL_MATCHDAY_STARTER_POS)

    def _score(r):
        return r["ovr"] - abs(r.get("age", 27) - 27) * 0.3

    id_to_row = {r["id"]: r for r in pool}
    # [2026-12-01 버그수정, 신민용 리포트: "ST 78이 있는데, 원래 OVR 83이지만 ST로 가서 75가 된 선수를 주포로 쓴다 —
    # 옳지 않은 포지션으로 갔을 때 감소하는 OVR을 안 보는 것 같다"] 실제 경기(v4 — _pick_intl_starters /
    # _intl_tactical_lineup)는 주전·자리를 "OVR × 자리 적합도"(intl_squad_v4.best_xi, 경기 엔진과 같은
    # formation_logic._slot_value — 부포 −1·거리 단계 감점)로 정하는데, 이 미리보기(메인 화면 국대 포메이션)만 예전
    # 그리디(_greedy_fill_slots — OVR−나이 점수 순으로 호환 순위 자리를 먼저 차지, 감점 없음)로 골라서, OVR이 높은
    # 다른 포지션 선수가 감점된 채 ST에 서고 진짜 ST는 벤치로 가는 화면이 나왔다(빨간 깎인 OVR). v4가 켜져 있으면
    # 경기와 같은 결과를 보여준다 — 주전이 이미 저장된 대회는 저장된 주전·자리 그대로(_intl_tactical_lineup과 같은
    # 매핑), 아직 첫 경기 전이면 같은 best_xi 계산을 DB에 쓰지 않고 미리 계산한다. 실패하면 예전 그리디.
    if _v4_on():
        try:
            target_n = min(11, len(pool))
            stored = [r for r in pool if r.get("starter")]
            if len(stored) >= target_n and all((r.get("slot") or "") for r in stored):
                _by_slot = {}
                for r in stored:
                    _by_slot.setdefault(r.get("slot") or "", []).append(r)
                lineup = []
                for s in slot_order:
                    lst = _by_slot.get(s) or []
                    lineup.append(id_to_row.get(lst.pop(0)["id"]) if lst else None)
                if sum(1 for x in lineup if x is not None) >= target_n:
                    return formation, lineup
            from squad import intl_squad_v4 as _v4
            _sp = [c for c in _v4_pool_with_scores(tournament_id, country, pool) if c["id"] != -1]
            _asg, _m = _v4.best_xi(list(slot_order), _sp)
            lineup = [id_to_row.get(c["id"]) if (c is not None) else None for _s, c in _asg]
            if sum(1 for x in lineup if x is not None) >= target_n:
                return formation, lineup
        except Exception as _pe:
            print(f"[국대 미리보기] v4 배치 실패 — 예전 그리디로 표시: {_pe!r}")
    placed = _greedy_fill_slots([dict(r, ovr=_score(r)) for r in pool], slot_order)
    return formation, [id_to_row[p["id"]] if p is not None else None for p in placed]


def _v4_pool_with_scores(tournament_id, country, pool):
    """26인 풀에 v4 선발 점수(_score)를 붙인 복사본 — 후보 점수표(_v4_candidates)에서 찾고, 없으면 OVR.
    이 대회에 내가 발탁돼 있으면 나도 넣는다(포메이션은 나까지 포함한 명단 기준)."""
    sc = {c["id"]: c for c in _v4_candidates(country)}
    out = []
    for r in pool:
        d = dict(r)
        src = sc.get(r["id"])
        d["_score"] = src["_score"] if src else float(r.get("ovr") or 0)
        if src and src.get("sub_pos") and not d.get("sub_pos"):
            d["sub_pos"] = src["sub_pos"]
        out.append(d)
    try:
        from database import _my_player_intl_slot
        if _my_player_intl_slot(tournament_id, country):
            from game_engine import get_player
            me = _v4_my_candidate(get_player(), country)
            if me is not None:
                out.append(me)
    except Exception:
        pass
    return out


def _formation_from_slots(slots):
    """주전 11명의 자리 목록과 구성이 똑같은 FORMATION_SLOTS 이름(없으면 None)."""
    from collections import Counter
    from constants import FORMATION_SLOTS
    if len(slots) != 11:
        return None
    want = Counter(slots)
    for name, s in FORMATION_SLOTS.items():
        if Counter(s) == want:
            return name
    return None


def _intl_manager_style(conn, tournament_id, country):
    """그 대회에서 그 나라를 맡은 감독 id와 스타일 3축(없으면 (0, None))."""
    mid = 0
    try:
        r = conn.execute("SELECT manager_id FROM national_objectives "
                         "WHERE tournament_id=? AND country=?", (tournament_id, country)).fetchone()
        mid = int(r[0] or 0) if r else 0
        if not mid:
            r = conn.execute(
                """SELECT n.manager_id FROM national_team_managers n
                   JOIN countries c ON c.id = n.country_id
                   WHERE c.name = ? AND n.end_year IS NULL ORDER BY n.id DESC LIMIT 1""",
                (country,)).fetchone()
            mid = int(r[0] or 0) if r else 0
        if not mid:
            return 0, None
        m = conn.execute("SELECT style_attack, style_buildup, style_press FROM managers "
                         "WHERE id=?", (mid,)).fetchone()
        if not m:
            return mid, None
        return mid, {"style_attack": m[0], "style_buildup": m[1], "style_press": m[2]}
    except Exception:
        return mid, None


def _v4_first_match_side_fix(tournament_id, country, formation, scored_pool, starter_ids):
    """[2026-11-21 마지막 재시도, 신민용 승인] 대회 포메이션·주전이 실제로 정해지는 순간(_pick_intl_starters가
    주전을 저장하기 직전)에 측면 규칙을 한 번 더 확인하고, 깨져 있으면 후보만 바꾼다. 명단 생성 때 보정(A안)은
    그대로 두고, 이 단계가 마지막 확인이다. 승계 명단·대회 중 주전 재선정도 모두 이 자리를 지난다.
    규칙은 A안과 같다(_v4_side_pass: 같은 쪽 전문 선수만, 빼는 3단계, 미충족은 사유와 함께 기록).
      잠금: 이번 주전 11명 · GK 전원 · 이 대회에 이미 출전한 선수 · 내 선수(id -1).
      포메이션은 이미 저장돼 있고 주전은 잠겨 있으므로 다시 계산하지 않는다(한 번만 확인).
    DB: 빠진 선수 intl_squad 행 삭제(출전 0만), 들어온 선수 행 추가(출전 0, 포지션 스냅샷). 후보군
    (intl_callup_pool)은 뽑힌 선수도 담는 표라 그대로 두면 빠진 선수가 "후보탈락"으로 보인다. 후보 라인
    (intl_callup_role_pool)은 행이 있을 때만 뽑힘 표시를 맞춘다. 난수 미사용.
    반환: {"swaps": 교체 목록, "unmet": 미충족 칸 {칸: 사유}, "stable": 남은 부족 없음}."""
    from constants import INTL_SQUAD_TOTAL
    if intl_size_for(tournament_id) < INTL_SQUAD_TOTAL:   # [2026-12-25] 22·23명은 측면 규칙 미적용
        return {"swaps": [], "unmet": {}, "stable": True}
    squad = [dict(c) for c in scored_pool]
    apps = {c["id"]: int(c.get("appearances") or 0) for c in squad}
    starter_ids = set(starter_ids)
    locked = (starter_ids | {c["id"] for c in squad if (c.get("position") or "") == "GK"}
              | {i for i, n in apps.items() if n > 0} | {-1})
    in_ids = {c["id"] for c in squad}
    outside = [dict(c) for c in _v4_candidates(country)
               if c["id"] not in in_ids and (c.get("position") or "") != "GK" and v4_side_card(c) is not None]
    from database import get_conn
    conn = get_conn()
    try:
        if outside:
            _ph = ",".join("?" * len(outside))
            _ok = {r[0] for r in conn.execute(
                f"SELECT ap.id FROM ai_players ap JOIN teams t ON ap.team_id=t.id WHERE ap.id IN ({_ph})",
                [c["id"] for c in outside])}
            outside = [c for c in outside if c["id"] in _ok]
        need, has = v4_side_needs(formation), _v4_side_has_slot(formation)
        swaps, unmet = _v4_side_pass(squad, outside, locked, need, has, starter_ids)
        left = _v4_side_short(squad, starter_ids, need, has, skip=unmet)[0]
        if swaps:
            _rows = {c["id"]: c for c in squad}
            conn.executemany(
                "DELETE FROM intl_squad WHERE tournament_id=? AND country=? AND player_id=? AND appearances=0",
                [(tournament_id, country, sw["out"]) for sw in swaps])
            conn.executemany(
                "INSERT OR IGNORE INTO intl_squad(tournament_id, country, player_id, appearances, position) "
                "VALUES (?,?,?,0,?)",
                [(tournament_id, country, sw["in"], _rows[sw["in"]].get("position") or "") for sw in swaps])
            try:
                if conn.execute("SELECT 1 FROM intl_callup_role_pool WHERE tournament_id=? AND country=? LIMIT 1",
                                (tournament_id, country)).fetchone():
                    conn.executemany(
                        "UPDATE intl_callup_role_pool SET picked=0 WHERE tournament_id=? AND country=? AND player_id=?",
                        [(tournament_id, country, sw["out"]) for sw in swaps])
                    conn.executemany(
                        "INSERT INTO intl_callup_role_pool(tournament_id, country, grp, quota, rank, player_id, "
                        "score, position, fit, picked, via, card) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(tournament_id, country, grp, player_id) DO UPDATE SET picked=1, "
                        "via=excluded.via, card=excluded.card, quota=excluded.quota",
                        [(tournament_id, country, sw["card"][:2], V4_SIDE_MIN, 99, sw["in"],
                          round(float(sw["in_score"]), 2), sw.get("in_pos") or "", None, 1, "side_fix",
                          _V4_SIDE_SLOT[(sw["card"][:2], sw["card"][2:])]) for sw in swaps])
            except Exception:
                pass
            conn.commit()
    finally:
        conn.close()
    return {"swaps": swaps, "unmet": unmet, "stable": not left}


def _pick_intl_starters(tournament_id, country, avg_ovr):
    """이번 경기에 실제로 뛰는 11명을 이 대회 동안 고정된 26인 풀
    (database.get_or_create_intl_squad)에서 골라낸다. 대회에서 이 나라가
    처음 소집되는 시점에 포지션별 최적(OVR 주 기준, 27세 근접 소폭 가중)
    11명을 딱 한 번 뽑아 database.set_intl_squad_starters로 영구
    고정하고, 그 다음부터는 이번 경기든 다음 경기든 항상 그 11명을
    그대로 반환한다(매 경기 다시 경쟁시키지 않음 — 실제 대표팀처럼
    대회 내내 같은 주전 유지). 풀이 8명 미만(극단적으로 부실한 팀)이면
    빈 리스트를 반환 — 호출부는 이 경우 그냥 출전 카운트를 건너뛴다
    (경기 결과 자체는 이 함수와 무관하게 이미 팀 평균 OVR로 결정돼
    있어 영향 없음)."""
    from database import get_or_create_intl_squad, set_intl_squad_starters
    from squad.formation_logic import _greedy_fill_slots
    pool = get_or_create_intl_squad(tournament_id, country, avg_ovr, _INTL_MATCHDAY_FULL_POS)
    if len(pool) < 8:
        return []

    # [2026-08 버그수정, 신민용 리포트: "국제대회 왜 주전이 8명 이렇게
    # 떠? 11로 잘 뜨는 곳도 있고 8~10 이렇게 뜨는 경우도 있다"] 이
    # starter=1 표시는 대회에서 처음 소집될 때 "한 번만" 계산해서 영구
    # 고정해두는 값이다 — 그런데 아래 패치(POSITION_COMPAT 기반
    # _greedy_fill_slots 도입) 이전에 이미 계산·저장된 세이브는, 그때
    # 쓰던 예전 알고리즘(정확 포지션 일치만) 결과가 그대로 DB에 박제돼
    # 있다. 그래서 "already가 있으면 무조건 그대로 반환"만 하면, 코드는
    # 고쳐졌어도 이미 저장된 예전 세이브의 불완전한(8~10명) 주전 명단은
    # 절대 다시 계산되지 않는다. 풀에 11명 이상 있는데 이미 표시된
    # 주전이 11명보다 적으면 — 그건 정상적으로는 나올 수 없는 상태(이제
    # 알고리즘이 항상 11명을 다 채우므로)이므로 예전 버그의 잔재로 보고
    # 한 번만 다시 계산해 덮어쓴다. 11명이 이미 맞게 채워져 있으면(또는
    # 풀 자체가 11명 미만인 극단적으로 부실한 팀이면) 그대로 반환해
    # "대회 내내 같은 주전 유지" 원칙을 지킨다.
    already = [r for r in pool if r.get("starter")]
    target_n = min(11, len(pool))
    if len(already) >= target_n:
        # [2026-09 신설, 신민용 리포트: "선수 검색의 국가대표 출전 포지션이
        # 무조건 주포로 뜬다"] 주전 구성은 그대로 두되(대회 내내 고정이
        # 원칙), slot 컬럼이 아직 안 채워진 옛 세이브면 여기서 한 번만
        # 채워준다 — 지금 이 시점의 배정은 아래 새로 뽑는 경로와 똑같은
        # 재료·규칙으로 계산되므로 결과가 갈리지 않는다.
        if not any((r.get("slot") or "") for r in already):
            _fill_intl_starter_slots(tournament_id, country, pool, already)
        return already

    def _score(r):
        return r["ovr"] - abs(r.get("age", 27) - 27) * 0.3

    # [2026-08 버그수정, 신민용 리포트: "국제대회 왜 주전이 9~10명 이렇게
    # 떠?"] 예전엔 슬롯 포지션 문자열과 정확히 같은 포지션의 후보가 풀에
    # 없으면(예: 26인 풀에 CAM이 한 명도 없음) 그 슬롯을 그냥 건너뛰어서
    # 11명을 못 채웠다. 클럽팀 포메이션 배정에 쓰는 것과 동일한
    # formation_logic._greedy_fill_slots(POSITION_COMPAT 기반 호환 슬롯 →
    # 카테고리 매치 → 마지막 수단 순으로 3단계 배정)로 교체해, 풀에 11명
    # 이상 있으면 항상 11자리를 전부 채운다. 원래 나이 보정 점수(_score)를
    # 유지하기 위해 임시로 ovr 필드만 그 점수로 덮어쓴 사본을 넘기고(원본
    # pool dict는 건드리지 않음), 배정 결과는 id로 원본 행을 다시 찾아
    # 반환한다.
    # [2026-09 버그수정] 고정된 임의 배치 대신, 이 나라 26인 풀에 실제로
    # 맞는 이름있는 포메이션(_intl_formation_for)의 슬롯 순서로 뽑는다.
    from constants import FORMATION_SLOTS
    formation = _intl_formation_for(tournament_id, country, pool)
    if _v4_on():
        # [2026-11 v4] 주전 = 선발 점수 × 자리 적합도 최적 배정(OVR−나이 대신). AI 26인 풀 기준(내 선수 기용은
        # 경기 쪽 기존 규칙 그대로).
        from squad import intl_squad_v4 as _v4
        _sp_all = _v4_pool_with_scores(tournament_id, country, pool)
        _sp = [c for c in _sp_all if c["id"] != -1]
        _asg, _m = _v4.best_xi(list(FORMATION_SLOTS.get(formation, _INTL_MATCHDAY_STARTER_POS)), _sp)
        id_to_row = {r["id"]: r for r in pool}
        starters, _slots = [], {}
        for _s, _c in _asg:
            if _c is not None and _c["id"] in id_to_row:
                starters.append(id_to_row[_c["id"]])
                _slots[_c["id"]] = _s
        for r in starters:
            r["slot"] = _slots.get(r["id"], "")
        if formation in FORMATION_SLOTS:
            # [2026-11-21] 실제 대회 포메이션·주전 기준 마지막 측면 확인(후보만 교체) — 주전 저장 직전.
            _v4_first_match_side_fix(tournament_id, country, formation, _sp_all, [r["id"] for r in starters])
        set_intl_squad_starters(tournament_id, country, [r["id"] for r in starters], slots=_slots)
        return starters
    slot_order = FORMATION_SLOTS.get(formation, _INTL_MATCHDAY_STARTER_POS)
    scored_pool = [dict(r, ovr=_score(r)) for r in pool]
    id_to_row = {r["id"]: r for r in pool}
    placed = _greedy_fill_slots(scored_pool, slot_order)
    starters = [id_to_row[p["id"]] for p in placed if p is not None]
    # [2026-09 신설] placed는 slot_order와 같은 길이·순서라, i번째 자리에
    # 놓인 선수가 곧 slot_order[i]를 맡는다 — 그 대응을 그대로 저장한다.
    _slots = {p["id"]: slot_order[i] for i, p in enumerate(placed) if p is not None}
    for r in starters:
        r["slot"] = _slots.get(r["id"], "")
    set_intl_squad_starters(tournament_id, country, [r["id"] for r in starters],
                             slots=_slots)
    return starters


def _fill_intl_starter_slots(tournament_id, country, pool, starters):
    """[2026-09 신설] 주전 11명은 이미 확정돼 있는데 intl_squad.slot만
    비어 있는 경우(그 컬럼이 생기기 전에 확정된 대회), 그 11명이 각각
    어느 자리였는지를 채워 넣는다.

    배정 규칙은 _pick_intl_starters가 처음 뽑을 때 쓰는 것과 완전히 동일
    (_intl_formation_for로 그 나라 포메이션을 고르고 _greedy_fill_slots로
    배치) — 다만 후보를 26인 풀 전체가 아니라 "이미 주전으로 확정된 11명"
    으로 한정한다. 주전 구성 자체는 절대 안 건드린다는 뜻이다(대회 내내
    같은 주전 유지 원칙).

    한 번 저장되면 그 뒤로는 이 함수를 다시 타지 않으므로, 나중에 선수의
    OVR·주포지션이 바뀌어도 이 대회의 자리는 그대로 남는다(화면에 보이는
    값이 시간이 지나며 조용히 바뀌던 문제가 여기서 끝난다).
    """
    from database import set_intl_squad_starters
    from squad.formation_logic import _greedy_fill_slots
    from constants import FORMATION_SLOTS
    if not starters:
        return {}
    formation = _intl_formation_for(tournament_id, country, pool)
    slot_order = FORMATION_SLOTS.get(formation, _INTL_MATCHDAY_STARTER_POS)
    placed = _greedy_fill_slots([dict(r) for r in starters], slot_order)
    slots = {p["id"]: slot_order[i] for i, p in enumerate(placed) if p is not None}
    for r in starters:
        r["slot"] = slots.get(r["id"], "")
    set_intl_squad_starters(tournament_id, country, [r["id"] for r in starters],
                             slots=slots)
    return slots


def resolve_intl_starter_slots(tournament_id, country, squad_rows):
    """[2026-09 신설, 신민용 리포트: "국가대표 출전 포지션도 그 당시 애가
    맡은 포지션이 떠야 한다"] 이 대회·이 나라 주전들이 맡았던 자리를
    {player_id: 슬롯}으로 돌려준다 — 이미 저장돼 있으면 그대로,
    아직 비어 있는 옛 대회면 _fill_intl_starter_slots로 한 번 채우고
    그 결과를 돌려준다(그 뒤로는 저장된 값을 그대로 읽는다).

    squad_rows: intl_squad 한 대회·한 나라의 행들(각 dict에 최소
    id/position/starter/slot). 호출부가 이미 조회해둔 걸 그대로 넘기므로
    이 함수는 추가 조회를 하지 않는다 — 화면에 뜨는 대회 수만큼 쿼리가
    늘어나면 안 되는 경로(선수 검색 상세)에서 불리기 때문이다.

    포지션 스냅샷(intl_squad.position)조차 없는 아주 오래된 대회는 배치
    자체를 복원할 근거가 없으므로 빈 dict을 돌려준다 — 호출부는 그 경우
    기존대로 position(주포) 스냅샷이나 "-"로 폴백한다.
    """
    if not squad_rows:
        return {}
    existing = {r["id"]: (r.get("slot") or "")
                for r in squad_rows if (r.get("slot") or "")}
    if existing:
        return existing
    starters = [r for r in squad_rows if r.get("starter")]
    if not starters:
        return {}
    if not all((r.get("position") or "") for r in squad_rows):
        return {}   # 포지션 스냅샷 이전 대회 — 소급 복원 불가
    return _fill_intl_starter_slots(tournament_id, country, squad_rows, starters)


# [2026-11 신설, 신민용 확정: "국대 교체가 5장(연장 6장)인데 1/3 출전이 한 명뿐 — 교체한 애들도 1이
# 올라가야 한다"] 공식 경로(내가 안 뽑힌 대회·모든 예선 — 실제 교체 이벤트가 없는 경로)의 교체 인원과
# 투입 선수. 예전 _get_intl_substitution_count는 "점수차 × 0.9"라 무승부면 0명, 팀당 경기 평균 0.9~1.4명
# 이었고, _pick_intl_substitutes는 포지션과 무관하게 벤치 상위 OVR에만 몰렸다.
#   · 인원: 경기 엔진 경로(실제 교체 기록) 실측 분포 — 5명 93% / 4명 7%(팀당 4.93명). 연장까지 간
#     토너먼트 경기(공식 경로에서는 녹아웃 무승부 → 승부차기)만 +1명(최대 6명).
#   · 누가 나가나(교체 우선순위): 공격수·윙어 > 미드필더 > 풀백 > CB 가중 추첨, GK 제외.
#   · 누가 들어가나(포지션 적합성, 우선순위와 따로 계산): 나간 선수 자리에 ① 같은 포지션(주포·부포)
#     ② 그 자리를 소화할 수 있는 포지션(POSITION_COMPAT) ③ 그 밖의 선수 순으로 후보를 좁히고, 그 안에서
#     자리 적합도(formation_logic._slot_value) 순위 가중(1/(순위+1)) 추첨. GK 제외.
# 주전 11명은 그대로 대회 내내 고정(N/N) — 교체로 나간 주전도 출전이다.
# 검증(2026-11, 원본·수정 × 시드 12345·777 10시즌): 공식 경로 팀당 일반 4.93명(최대 5)·연장 5.92~5.95명(최대 6),
# 7명 이상 0건, 주전 N/N 위반 0건, 투입 선수 같은 포지션 60%·소화 가능 36%·대체 4%.
_INTL_FORMULA_SUB_DIST = ((5, 0.93), (4, 0.07))
_INTL_FORMULA_ET_EXTRA_SUBS = 1
_INTL_SUB_OFF_LINE = {"ST": "ATT", "CF": "ATT", "LW": "ATT", "RW": "ATT",
                      "CAM": "MID", "CM": "MID", "CDM": "MID", "LM": "MID", "RM": "MID",
                      "LB": "FB", "RB": "FB", "LWB": "FB", "RWB": "FB", "CB": "CB"}
_INTL_SUB_OFF_WEIGHT = {"ATT": 3.0, "MID": 2.0, "FB": 1.2, "CB": 0.6}


def _intl_formula_sub_count(went_extra_time):
    """공식 경로 한 팀의 이번 경기 교체 인원(일반 4~5명, 연장 경기만 +1)."""
    r = random.random()
    acc = 0.0
    n = _INTL_FORMULA_SUB_DIST[-1][0]
    for k, p in _INTL_FORMULA_SUB_DIST:
        acc += p
        if r < acc:
            n = k
            break
    return n + (_INTL_FORMULA_ET_EXTRA_SUBS if went_extra_time else 0)


def _pick_intl_substitutes_v2(starters, pool, n_subs):
    """이번 경기 교체 투입 선수 n_subs명 — 위 주석 규칙. [(나간 주전, 들어간 선수, 자리)] 목록을 돌려주며
    intl_squad에는 아무것도 쓰지 않는다(호출부가 starters와 합쳐 bump_intl_squad_appearances)."""
    if n_subs <= 0:
        return []
    from constants import POSITION_COMPAT
    from squad.formation_logic import _slot_value
    starter_ids = {r["id"] for r in starters}
    on_field = [r for r in starters
                if r.get("position") != "GK" and (r.get("slot") or r.get("position")) != "GK"]
    bench = [r for r in pool if r["id"] not in starter_ids and r.get("position") != "GK"]
    out = []
    for _ in range(n_subs):
        if not on_field or not bench:
            break
        w_off = [_INTL_SUB_OFF_WEIGHT.get(_INTL_SUB_OFF_LINE.get(r.get("slot") or r.get("position") or "CM", "MID"), 2.0)
                 for r in on_field]
        off = random.choices(on_field, weights=w_off, k=1)[0]
        on_field.remove(off)
        slot = off.get("slot") or off.get("position") or "CM"
        compat = list(POSITION_COMPAT.get(slot, [slot]))

        def _tier(c):
            if c.get("position") == slot or (c.get("sub_pos") or "") == slot:
                return 0
            if c.get("position") in compat or (c.get("sub_pos") or "") in compat:
                return 1
            return 2
        best_t = min(_tier(c) for c in bench)
        cands = sorted((c for c in bench if _tier(c) == best_t),
                       key=lambda c: (-_slot_value(c, slot), c["id"]))
        pick = random.choices(cands, weights=[1.0 / (i + 1) for i in range(len(cands))], k=1)[0]
        bench.remove(pick)
        out.append((off, pick, slot))
    return out


def _intl_tactical_lineup(tournament_id, country, avg_ovr):
    """[2026-08 신설, 신민용 요청: "챔피언스리그처럼 다른 국가 팀이랑 하면
    라인업 평점이 안 뜬다"] 국가대표는 클럽(ai_players.team_id)과 달리
    "26인 소집 명단"(intl_squad)에서 매 경기 스타팅 11을 고른다 —
    match_sim.match_flow._select_lineup(팀 로스터 기반)을 그대로 못 쓰므로
    같은 결과물(FORMATION_SLOTS 순서, 빈 슬롯은 None)을 여기서 직접
    만든다. _pick_intl_starters와 완전히 동일한 재료(get_or_create_intl_squad
    +_greedy_fill_slots)로 계산하므로 이미 고정된 주전 11명과 항상
    일치한다 — 다만 _pick_intl_starters는 화면 표시/출전카운트용으로
    None 슬롯을 걸러내 반환하는 반면, 여기는 tactical_engine이 요구하는
    "슬롯 인덱스와 정렬된 목록"(빈 슬롯 그대로 None)이 필요해서 필터링
    전 상태를 그대로 돌려준다. 풀이 8명 미만이면 (None, None)(호출부가
    예전 방식으로 폴백).

    [2026-09 버그수정, 신민용 리포트: "국대 라인업이 실제 포메이션과
    다르게 뜬다 — 원래는 경기 상세에서 포메이션이 제대로 떴었다"] 반환값에
    실제 사용한 포메이션 이름도 함께 담아(튜플) 돌려준다 — 호출부
    (simulate_my_match)가 이 이름을 tactical_engine.simulate_tactical_match의
    home_formation/away_formation으로 넘겨야 화면에 실제 포메이션이
    표시된다(_intl_formation_for 참고 — 이 함수와 _pick_intl_starters가
    항상 같은 포메이션을 쓰도록 세션 캐시로 통일돼 있음)."""
    from database import get_or_create_intl_squad
    from squad.formation_logic import _greedy_fill_slots
    from constants import FORMATION_SLOTS
    pool = get_or_create_intl_squad(tournament_id, country, avg_ovr, _INTL_MATCHDAY_FULL_POS)
    if len(pool) < 8:
        return None, None

    def _score(r):
        return r["ovr"] - abs(r.get("age", 27) - 27) * 0.3

    formation = _intl_formation_for(tournament_id, country, pool)
    slot_order = FORMATION_SLOTS.get(formation, _INTL_MATCHDAY_STARTER_POS)
    scored_pool = [dict(r, ovr=_score(r)) for r in pool]
    id_to_row = {r["id"]: r for r in pool}
    if _v4_on():
        # [2026-11 v4] 주전·자리는 _pick_intl_starters가 저장한 값 그대로(같은 라벨 자리는 순서대로).
        _st = _pick_intl_starters(tournament_id, country, avg_ovr) or []
        _by_slot = {}
        for r in _st:
            _by_slot.setdefault(r.get("slot") or "", []).append(r)
        lineup = []
        for s in slot_order:
            lst = _by_slot.get(s) or []
            lineup.append(id_to_row.get(lst.pop(0)["id"]) if lst else None)
        if sum(1 for x in lineup if x is not None) >= min(11, len(_st)) and _st:
            return lineup, formation
    placed = _greedy_fill_slots(scored_pool, slot_order)
    lineup = [id_to_row[p["id"]] if p is not None else None for p in placed]
    return lineup, formation


def _intl_manager_type(t, country):
    """그 나라 대표팀 감독의 관리 성향(U-23 올림픽·감독 없음은 "" = 일반)."""
    if _is_oly(t):
        return ""
    conn = get_conn()
    try:
        r = conn.execute("SELECT m.manager_type FROM national_team_managers n JOIN managers m ON m.id=n.manager_id "
                         "JOIN countries c ON c.id=n.country_id WHERE c.name=? AND n.end_year IS NULL LIMIT 1",
                         (country,)).fetchone()
        return (r[0] if r else "") or ""
    except Exception:
        return ""
    finally:
        conn.close()


def _intl_form_history(t, country):
    from squad import form_rule as _fr
    conn = get_conn()
    try:
        return _fr.history(conn, _fr.team_key("intl", f"intl:{t['id']}", country))
    finally:
        conn.close()


def _intl_form_lineup(t, country, lineup, formation, avg_ovr, match_id):
    """[2026-12-18 신설, 신민용 요청: "국대는 애초에 어지간하면 주전들로 가고 너무 못하면 내리지 않나"] 대회 고정 주전에서
    이 대회 경기를 아주 못한 선수만(constants.NAT_FORM_BENCH_ADD) 이번 경기 선발에서 뺀다 — 고정 주전 자체는 안 바뀌어
    다음 경기엔 다시 판정한다. 대신할 선수는 26인 명단에서. 반환 (lineup, [빠진 선수 이름]). 엔진 경기에서만 부른다."""
    try:
        from squad import form_rule as _fr
        from constants import FORMATION_SLOTS
        if not lineup:
            return lineup, []
        hist = _intl_form_history(t, country)
        if len(hist) < 3:
            return lineup, []
        from database import get_or_create_intl_squad
        pool = get_or_create_intl_squad(t["id"], country, avg_ovr, _INTL_MATCHDAY_FULL_POS)
        used = {p.get("id") for p in lineup if p}
        slots = FORMATION_SLOTS.get(formation, _INTL_MATCHDAY_STARTER_POS)
        outs = _fr.pick_out(lineup, slots, [dict(r) for r in pool if r["id"] not in used], hist,
                            _intl_manager_type(t, country), f"intl:{t['id']}:{match_id}:{country}", nat=True)
        if not outs:
            return lineup, []
        sw = {q["id"]: b for q, b, _s in outs}
        return ([sw.get(p["id"], p) if p else None for p in lineup],
                [_fr.name_of(q) for q, _b, _s in outs])
    except Exception as e:
        print("국가대표 부진 기용 오류(건너뜀):", e)
        return lineup, []


def _intl_my_form(t, country):
    """내 국가대표 벤치 판정에 넘길 폼 — 이 대회에서 아주 못할 때만 {"add", "manager_type"}, 아니면 None."""
    try:
        from squad import form_rule as _fr
        add, _gap = _fr.form_of(_intl_form_history(t, country), _fr.ME, nat=True)
        return {"add": add, "manager_type": _intl_manager_type(t, country)} if add > 0 else None
    except Exception:
        return None


def _intl_bench(lineup, tournament_id, country, avg_ovr=50, size=10):
    """[2026-09 신설] 국가대표 교체 후보 — 26인 소집 명단에서 선발 11명을
    뺀 나머지를 OVR 순으로. 클럽의 match_flow.select_bench와 같은 역할이며,
    국가대표는 명단 자체가 이미 "그 경기 소집 인원"이므로 벤치 크기를 좀
    더 넉넉히 둔다(실제 A매치 벤치도 12명 수준). 명단 조회가 실패하면 빈
    리스트 → 교체 없이 예전과 동일하게 동작한다."""
    try:
        from database import get_or_create_intl_squad
        pool = get_or_create_intl_squad(tournament_id, country, avg_ovr,
                                        _INTL_MATCHDAY_FULL_POS)
    except Exception:
        return []
    if not pool:
        return []
    used = {p.get("id") for p in (lineup or []) if p and p.get("id") is not None}
    rest = [dict(r) for r in pool if r["id"] not in used]
    gks = sorted((p for p in rest if p.get("position") == "GK"),
                 key=lambda p: -(p.get("ovr") or 0))
    others = sorted((p for p in rest if p.get("position") != "GK"),
                    key=lambda p: -(p.get("ovr") or 0))
    bench = gks[:1] + others[:max(0, size - 1)]
    return bench


def _sim_ai_match(t, m, my_played=False, conn=None, reason="injury", batch=None):
    """AI끼리(또는 내가 결장한 내 경기) 시뮬.

    conn: 외부에서 연 커넥션을 재사용해 다수 경기를 한 트랜잭션으로 묶는다
          (champions_engine._sim_ai_match와 동일한 패턴).
          None이면 자체 커넥션을 열고 commit/close(기존 동작 = 하위 호환).
    reason: 내 경기인데 결장한 사유 — 'injury'(부상)/'suspension'(출전정지) 등.
    batch: [2026-07 성능 최적화] 리스트를 넘기면 UPDATE를 즉시 실행하지 않고
           이 리스트에 튜플만 쌓아둔다 — 호출부(_process_one_tournament_week)가
           그 주 모든 국제대회 경기를 다 모은 뒤 executemany()로 한 번에
           반영한다(월드컵/대륙컵은 한 라운드에 수십~수백 개국 경기가 동시에
           돈다 — "1주 진행" 체감 지연을 줄인다).
    """
    from game_engine import add_log, get_player, _week_intl_cl_day
    he = _entry(t["id"], m["home"])
    ae = _entry(t["id"], m["away"])
    knockout = m["stage"] not in ("group", "qual_group", "qual_group2")  # [2026-09] 2단계 예선 2차도 무승부 허용
    # [2026-09 신설, 신민용 확정] 예선(wc_qual/cont_qual)이 아닌 대회(월드컵
    # 본선/대륙컵/지역컵)는 홈 어드벤티지 없이 원정 vs 원정.
    # [2026-11-24] 판정 목록은 constants.INTL_HOME_ADVANTAGE_KINDS 한 곳(국가 파워랭킹과 공유).
    from constants import intl_kind_is_neutral as _intl_neutral
    _neutral = _intl_neutral(t.get("kind"))

    # [2026-10 6번 ③-1 대표팀] 감독 능력 보정(내가 뛰는 대표팀 경기는 0 — 클럽과 같은 범위)
    _hm = _am = 0.0
    # [2026-10] U-23 올림픽은 성인 대표팀 감독 보정 대신 U-23 감독 보정(같은 식, 기준 = 그 대회
    # U-23 명단 전력 — competition/oly_manager.match_bonus).
    if not (bool(m["is_my"]) and t.get("my_selected") == 1) and not _is_oly(t):   # 실제 내 경기만 제외(아래 _really_mine과 같은 판정)
        _hm, _am = _nat_mgr_pair(m["home"], m["away"])
    elif not (bool(m["is_my"]) and t.get("my_selected") == 1):
        from competition.oly_manager import match_pair as _oly_mp
        _hm, _am = _oly_mp(t["id"], m["home"], he["ovr"], m["away"], ae["ovr"])
    outcome = _match_outcome(he["ovr"], ae["ovr"], knockout, neutral=_neutral,
                             h_mgr=_hm, a_mgr=_am)
    pso_winner, pso_score = "", ""
    if knockout and outcome == "draw":
        from competition import shootout as _so   # [2026-12-01] 승부차기 공통 시스템(킥별) — 공식 경기는 고정 주전 11명
        win_home, pso_score, _pso_res = _so.resolve_nat(t["id"], m["home"], m["away"], he["ovr"], ae["ovr"],
                                                        neutral=_neutral, year=t.get("year"))
        pso_winner = m["home"] if win_home else m["away"]
    # [버그수정 2026-07] diff 누락 — 예전엔 항상 diff=0(박빙 취급)이라 강팀이
    # 약팀을 만나도 승패(outcome)만 전력차를 반영하고 스코어차는 전력차와
    # 무관하게 항상 근소하게(최대 4골차)만 나왔다. game_engine/champions_engine/
    # cup_engine은 이미 diff를 넘기고 있었는데 국제대회 조별/예선 AI 매치만
    # 빠져 있었음.
    # [2026-10 F2] 스코어도 승패와 같은 곡선 적용 전력차를 쓴다.
    hs, as_ = _gen_intl_score(outcome, _intl_effective_diff(he["ovr"], ae["ovr"]), top=(he["ovr"], ae["ovr"]))

    # [2026-10 A안, 신민용 확정] 내가 대표로 뽑혀 참가하는 대회(my_selected==1)의 경기는 AI끼리
    # 경기(+내가 결장한 우리나라 경기)도 내 경기와 같은 전술 엔진으로 돌린다 — 그 대회 모든 선수의
    # 골·도움·평점이 실측(real_stats, comp "intl")이 된다. 출전 수도 엔진 평점표의 실제 출전자로
    # 올린다. 엔진이 실패하면(명단 8명 미만 등) 위 공식 결과 그대로.
    # [2026-10 신민용 확정] 예선(월드컵·대륙컵·올림픽 예선)은 제외 — 공식 시뮬레이션 그대로. 엔진으로 돌리면
    # 평균 골은 같아도 득점 분포가 달라졌다(예선 4개 대회 566경기 비교: 0-0 1.9%→4.1%, 4골 이상
    # 59.0%→50.6%, 4개 대회 모두 같은 방향 — 리그와 같은 기준으로 복귀). 내가 결장한 우리나라 예선
    # 경기도 이 함수를 타므로 같이 공식으로 처리된다. 본선은 분포가 같아 엔진 유지.
    _cov_ids = None
    if t.get("my_selected") == 1 and t.get("kind") not in ("wc_qual", "cont_qual", "oly_qual"):
        try:
            from match_sim.tactical_engine import simulate_tactical_match
            _hl, _hfm = _intl_tactical_lineup(t["id"], m["home"], he["ovr"])
            _al, _afm = _intl_tactical_lineup(t["id"], m["away"], ae["ovr"])
            if _hl is None or _al is None:
                raise ValueError("intl squad pool too small")
            _hl, _ = _intl_form_lineup(t, m["home"], _hl, _hfm, he["ovr"], m["id"])   # [2026-12-18] 아주 부진한 주전만
            _al, _ = _intl_form_lineup(t, m["away"], _al, _afm, ae["ovr"], m["id"])
            _csim = simulate_tactical_match(
                _hl, _al, home_boost=0.0, away_boost=0.0,
                home_boost_position=None, away_boost_position=None, home_adv=0.0,
                home_formation=_hfm, away_formation=_afm,
                home_bench=_intl_bench(_hl, t["id"], m["home"], he["ovr"]),
                away_bench=_intl_bench(_al, t["id"], m["away"], ae["ovr"]),
                extra_time=bool(knockout))
            _cpr = {"home": _csim.get("home_player_ratings") or [],
                    "away": _csim.get("away_player_ratings") or []}
            hs, as_ = _csim["home_score"], _csim["away_score"]
            outcome = "draw" if hs == as_ else ("home" if hs > as_ else "away")
            pso_winner, pso_score = "", ""
            if knockout and outcome == "draw":
                from competition import shootout as _so   # [2026-12-01] 승부차기 공통 시스템(킥별) — 종료 시점 그라운드 선수
                win_home, pso_score, _pso_res = _so.resolve_nat(t["id"], m["home"], m["away"], he["ovr"], ae["ovr"],
                                                                sim=_csim, neutral=_neutral, year=t.get("year"))
                pso_winner = m["home"] if win_home else m["away"]
            _cov_ids = _intl_participant_ids(_cpr)
            try:
                from match_sim import real_stats as _rs
                _rc = get_conn()
                _ry = t.get("year")
                _rs.record(_rc, {"comp": "intl", "tkey": f"intl:{t['id']}", "home": m["home"], "away": m["away"]},
                           _cpr, hs, as_, _ry)
                _rc.commit()
            except Exception:
                pass
        except Exception:
            _cov_ids = None

    # [2026-08 신설, 신민용 요청: "출전을 몇 번 했는지만 표시해줘"] 이 경기의
    # 실제 스타팅 11(양 팀 각각)을 정하고 그 선수들만 intl_squad.appearances를
    # +1 한다. _sim_ai_match는 이 경기(m)가 미진행(home_score=-1)일 때만
    # 호출되고 호출 즉시 결과를 채워 다시는 이 경기로 안 돌아오므로(화면을
    # 몇 번을 열고 닫아도 재호출되지 않음), 여기가 중복 카운트 걱정 없는
    # 유일한 지점이다 — UI 쪽(포메이션 화면 렌더링)에 걸면 화면을 열 때마다
    # 매번 다시 올라가 버려서 여기로 옮겨야만 했다. 실패해도(예: 아직 26인
    # 풀이 없어 새로 뽑는 중 예외 등) 출전 카운트는 부가 기능일 뿐 경기
    # 결과 자체엔 영향이 없어야 하므로 조용히 넘어간다.
    # [2026-09 확장, 신민용 리포트: "주전들만 7/7 이렇게 뜨고 그 외에는
    # 다 0/7 이렇게 뜨거든? 교체되는 카드들도 있고 그러잖아"] 예전엔
    # 여기서 고정된 starters만 올렸다 — 이번 경기 한정으로 벤치에서
    # 소수를 추첨하는 _pick_intl_substitutes를 추가해 starters와 합쳐
    # 올린다. 26인 전체를 매번 다 올리면 "전원 N/N"이 되는 정반대 버그가
    # 생기므로(신민용이 명시적으로 경계한 지점), 반드시 이 소수의 교체
    # 인원만 추가한다 — _pick_intl_substitutes 자체가 intl_squad에
    # 아무것도 쓰지 않는 순수 함수라 여기서 최종적으로 합쳐 한 번에
    # 반영하는 구조.
    # [2026-09 재설계, 신민용+advisor 확정 — "④교체 인원은 경기 결과+
    # 전력차 기반 사후 근사로"] 몇 명 교체할지를 더 이상 고정 랜덤(0~3)이
    # 아니라 _get_intl_substitution_count(이 경기의 최종 스코어+전력차)로
    # 정한다 — 대승/대패일수록 많고, 그 결과가 전력차 대비 뜻밖일수록
    # (예상 밖 대승/예상 밖 패배 모두) 적게 나온다. he["ovr"]-ae["ovr"]가
    # 이미 홈 관점 전력차이므로 원정팀은 부호만 뒤집어 쓴다.
    try:
        from database import bump_intl_squad_appearances, get_or_create_intl_squad
        home_starters = _pick_intl_starters(t["id"], m["home"], he["ovr"])
        away_starters = _pick_intl_starters(t["id"], m["away"], ae["ovr"])
        _strength_diff_home = he["ovr"] - ae["ovr"]
        if _cov_ids is not None:
            # [A안] 엔진으로 돈 경기 — 실제 출전자(선발+교체 투입)만 +1 (주전 고정은 위 호출이 이미 함)
            for _sk, _cn in (("home", m["home"]), ("away", m["away"])):
                if _cov_ids.get(_sk):
                    bump_intl_squad_appearances(t["id"], _cn, _cov_ids[_sk])
            home_starters = away_starters = None
        # [2026-11] 공식 경로 교체 — _intl_formula_sub_count 정의부 주석 참고. 공식 경로의 "연장까지 간
        # 경기"는 녹아웃 무승부(→ 승부차기)뿐이다(연장 골을 따로 만들지 않는다).
        _went_et = bool(knockout) and hs == as_
        if home_starters:
            home_pool = get_or_create_intl_squad(t["id"], m["home"], he["ovr"], _INTL_MATCHDAY_FULL_POS)
            home_subs = [x[1] for x in _pick_intl_substitutes_v2(
                home_starters, home_pool, _intl_formula_sub_count(_went_et))]
            bump_intl_squad_appearances(
                t["id"], m["home"], [r["id"] for r in home_starters] + [r["id"] for r in home_subs])
        if away_starters:
            away_pool = get_or_create_intl_squad(t["id"], m["away"], ae["ovr"], _INTL_MATCHDAY_FULL_POS)
            away_subs = [x[1] for x in _pick_intl_substitutes_v2(
                away_starters, away_pool, _intl_formula_sub_count(_went_et))]
            bump_intl_squad_appearances(
                t["id"], m["away"], [r["id"] for r in away_starters] + [r["id"] for r in away_subs])
    except Exception:
        pass

    # [2026-07 신설] 이 경기가 실제로 진행되는 날짜를 지금 시점 기준으로
    # 한 번 계산해 저장한다 — 나중에 커리어/은퇴창에서 재계산 없이 그대로 쓴다.
    # [2026-07 성능 수정] cup_engine/champions_engine과 동일한 이유로,
    # my_played=1(내 경기)로 조회될 때만 의미가 있으므로 AI끼리 경기에서는
    # 계산을 건너뛴다(월드컵/네이션스컵은 한 라운드에 수십~수백 개국 경기가
    # 동시에 도는데, 그때마다 get_player() DB 조회를 하던 낭비를 없앤다).
    # [2026-07 버그수정] m["is_my"] 하나만 보고 "내 경기"로 취급하면, 복수
    # 국적으로 후보에 올랐다가 다른 나라가 선택돼 이 대회는 my_selected=2로
    # 닫혔는데도(선택 시점에 is_my가 항상 정리되도록 위쪽도 고쳤지만, 이미
    # 오염된 기존 세이브에는 여전히 is_my=1이 남아있을 수 있다) 선택하지
    # 않은 나라의 경기가 커리어 로그에 같이 찍히는 사고가 난다. 실제로
    # "내 경기"인지는 is_my 플래그와 함께 그 대회가 현재 my_selected==1
    # (정식 선택·출전 확정) 상태인지도 같이 봐야 한다.
    _really_mine = bool(m["is_my"]) and t.get("my_selected") == 1
    # [2026-07 재수정, 국제대회 일 단위 전환 Phase 2 버그 수정] 이전엔
    # "내 경기가 아니면 day=None"으로 무조건 덮어썼는데, 이제 예선/본선
    # 생성 시점에 모든 경기(AI 포함)에 이미 정확한 day가 채워져 있다
    # (Phase 2 참고) — 여기서 무조건 None을 넣으면 그 값을 시뮬레이션
    # 순간 지워버리는 회귀 버그가 된다(실제로 재현됨: 생성 직후엔 day가
    # 있는데 process_intl_week가 한 번 돌면 싹 NULL로 바뀜).
    #
    # [2026-07 재재수정, DB로 실제 확인한 버그] 바로 위 수정("내 경기만
    # _week_intl_cl_day로 재계산")이 또 다른 회귀였다 — Phase 2가 생성
    # 시점에 이미 capacity 기반으로 정확히 배정해둔 day(예: round2라서
    # 315일)를, "내 경기"라는 이유로 _week_intl_cl_day가 그 주(week) 안의
    # 아무 날로나(예: 318일, 사실은 round3 구간) 다시 계산해서 덮어썼다.
    # 그 결과 week(46, round2)와 day(318, 실은 round3 날짜)가 서로 안
    # 맞는 행이 생겼고, 화면에서 "오늘(day) 경기 있냐"고 물어봐도
    # 못 찾았다(실제 세이브에서 재현·확인됨: round2가 313~316일에 4개씩
    # 깔끔하게 나뉘어야 하는데 내 경기 하나만 318일로 튀어서 315일 자리가
    # 비었었다). _week_intl_cl_day는 day가 아예 없던 옛 구조(챔스/컵/CWC)를
    # 위한 폴백이지, 이미 정확한 day가 있는 예선/본선엔 애초에 쓸 이유가
    # 없었다 — "내 경기"든 아니든 이제 항상 저장된 day를 그대로 보존한다.
    day = m.get("day")

    _absence = reason if _really_mine else None
    _row = (hs, as_, pso_winner, pso_score, day, _absence, m["id"])
    if batch is not None:
        batch.append(_row)
    else:
        _own = conn is None
        if _own:
            conn = get_conn()
        conn.execute("""UPDATE intl_matches SET home_score=?, away_score=?,
                        pso_winner=?, pso_score=?, day=?, my_absence_reason=? WHERE id=?""",
                     _row)
        if _own:
            conn.commit()
            conn.close()

    # 내 국가 경기(결장 포함)는 로그 출력. AI끼리 경기는 get_player() 불필요.
    if _really_mine:
        p = get_player()
        nat = _my_nat(t, p)
        if nat in (m["home"], m["away"]):
            stage_ko = STAGE_KO.get(m["stage"], "")
            pso_txt = f"  (승부차기 {pso_score})" if pso_winner else ""
            add_log(f"{_comp_icon(t)} {t['name']} {stage_ko}  "
                    f"{he['flag']}{m['home']} {hs}-{as_} {ae['flag']}{m['away']}{pso_txt}", "match")
            if t["my_selected"] == 1 and not my_played:
                _reason_ko = {"injury": "부상", "suspension": "출전정지", "bench": "벤치"}.get(reason, reason)
                add_log(f"   🚑 {_reason_ko}(으)로 대표팀 경기 결장", "match")


def _intl_participant_ids(player_ratings):
    """전술엔진 평점표(선발 + 교체 투입, 빈 슬롯 None)에서 AI 출전자 id만 — {"home": [...], "away": [...]}.
    내 선수(id None)는 빠진다. 평점표가 없으면(전술엔진 폴백 경로) None.
    [2026-11 국대 체인 이식] 체인 엔진 경기는 내가 id -1(tactical_engine.MY_SIM_PLAYER_ID)로 평점표에
    들어가 있다 — AI 출전 집계에 섞이지 않게 같이 뺀다."""
    if not player_ratings:
        return None
    return {sk: [r["id"] for r in (player_ratings.get(sk) or [])
                 if r and r.get("id") is not None and r.get("id") != _MY_SIM_ID]
            for sk in ("home", "away")}


def _record_my_intl_squad(t, m, he, ae, pre_ids, player_ratings, played, is_home):
    """[2026-10 버그수정, 신민용 리포트: "플레이어가 들어가니 국가대표 선수 다 사라진다"]
    내가 뛰는 국가대표 경기(simulate_my_match)는 _sim_ai_match를 안 타서 그 경기의 두 나라
    모두 주전 고정(intl_squad.starter/slot)과 출전 수(appearances)가 한 번도 기록되지 않았다.
    그래서 내가 전 경기를 뛴 대회는 우리 AI 주전이 starter=0인 채로 남았고, 화면은 "나"만
    주전으로 보여줬다(상대국도 나와 만난 경기 출전이 빠졌다).

    AI 경기 경로와 같은 함수로 주전을 고정하고(_pick_intl_starters — 난수 없음, 이미 고정돼
    있으면 그대로), 출전은 전술엔진이 실제로 뛰게 한 선수(선발 + 교체 투입)만 +1 한다:
      · 내 나라: 내가 실제로 뛰었으면 내 슬롯 치환 "후" 목록(나 대신 빠진 AI 제외),
                 결장(정지·벤치)이면 치환 "전" 목록(그 자리 AI가 뛰었다).
      · 상대국 : 치환과 무관하므로 그대로.
    전역 random을 쓰지 않는다(교체 인원 추첨 _pick_intl_substitutes 대신 실제 교체 기록 사용).
    부가 기록이라 실패해도 경기 결과에는 영향이 없게 조용히 넘어간다(_sim_ai_match와 같은 원칙)."""
    if pre_ids is None:
        return
    try:
        from database import bump_intl_squad_appearances
        _pick_intl_starters(t["id"], m["home"], he["ovr"])
        _pick_intl_starters(t["id"], m["away"], ae["ovr"])
        post_ids = _intl_participant_ids(player_ratings) or pre_ids
        my_side = "home" if is_home else "away"
        for sk, country in (("home", m["home"]), ("away", m["away"])):
            ids = post_ids[sk] if (played and sk == my_side) else pre_ids[sk]
            if ids:
                bump_intl_squad_appearances(t["id"], country, ids)
    except Exception:
        pass


def _winner_of(m):
    if m["pso_winner"]:
        return m["pso_winner"]
    return m["home"] if m["home_score"] > m["away_score"] else m["away"]


# ─────────────────────────────────────────────
# 내 경기 시뮬
# ─────────────────────────────────────────────

def sim_my_match_as_ai(week, p, reason="injury", day=None):
    """[2026-07 신설, 버그수정] 부상 등으로 내가 못 뛸 때 내 국가대표 경기를
    AI끼리 시뮬레이션 — cup_engine.sim_my_cup_match_as_ai와 동일한 이유로
    신설(이게 없으면 그 경기가 영원히 미완료로 남아 대회 진행이 멈춘다)."""
    info = get_my_match(week, day=day)
    if not info:
        return
    conn = get_conn()
    t = dict(conn.execute("SELECT * FROM intl_tournaments WHERE id=?",
                          (info["tournament_id"],)).fetchone())
    m = dict(conn.execute("SELECT * FROM intl_matches WHERE id=?",
                          (info["match_id"],)).fetchone())
    conn.close()
    if m["home_score"] != -1:
        return  # 이미 처리됨(멱등)
    _sim_ai_match(t, m, my_played=False, reason=reason)


# [2026-11 국대 체인 이식, 신민용 확정] 내가 뛰는 국가대표 경기를 클럽 내 경기와 같은 포제션 체인
# 엔진(match_sim.chain_engine)으로 돌린다 — 챔피언스리그 G1 이식과 같은 구조:
#   · 예전 캐리 보너스(격차 × 별점 공식, 30 소프트캡)는 체인 경로에서 0 — 내 능력치가 체인 경합에
#     직접 들어가고, 스타 캐리는 클럽과 같은 규칙(스타 프리미엄 v2 + 35% 완화)이 그대로 걸린다.
#     국대 전용 캐리 배율은 두지 않는다.
#   · 팀 프리미엄 기본 전력 감쇠: 클럽 A3와 같은 모양(+3부터, +6에서 하한 0.05), 기준은 월드컵 본선
#     참가국 평균(실측 89.7)으로 고정 — 모든 국대 경기 공통. 대륙 평균(아시아 66.9처럼 약소국에 끌려
#     내려가 베트남급까지 감쇠됨)·대회별 참가국 평균(같은 나라가 예선/본선에서 달라짐)은 쓰지 않는다.
#   · 체인 시뮬레이션(라인업 구성 + 엔진)이 실패하면 아무 기록도 남지 않은 상태에서 예전 경로 전체
#     (분 단위 엔진 + 보너스 + _player_perf)로 돌아간다. 시뮬레이션이 성공하면 체인 경로로 확정 —
#     그 뒤로 _player_perf·_roll_card_events는 부르지 않는다.
#   · AI끼리 국대 경기·내가 결장해 AI로 처리되는 경기(_sim_ai_match)는 바꾸지 않는다.
# False로 두면 예전과 완전히 같은 경로.
INTL_MY_CHAIN = True
INTL_PREM_BASE_REF = 89.7
INTL_PREM_BASE_FROM = 3.0
INTL_PREM_BASE_FULL = 6.0
INTL_PREM_BASE_FLOOR = 0.05
_MY_SIM_ID = -1   # tactical_engine.MY_SIM_PLAYER_ID와 같은 값


def _intl_prem_scale(country):
    """[2026-11 국대 체인 이식] 팀 프리미엄 기본 전력 감쇠 배율(tactical_engine.star_prem_base_scale의
    국대판). 팀 전력 = 대표팀 OVR 상위 11명 평균(내 선수 제외 — _get_real_squad_ovr), 기준 =
    INTL_PREM_BASE_REF 고정. 실패하면 1.0(감쇠 없음)."""
    try:
        from match_sim import chain_engine as _ce
        if not (_ce.STAR_REL_ENABLED and _ce.STAR_PREM_BASE_DAMP):
            return 1.0
        v = _get_real_squad_ovr(country)
        if v is None:
            return 1.0
        rel = float(v) - INTL_PREM_BASE_REF
        span = max(0.01, INTL_PREM_BASE_FULL - INTL_PREM_BASE_FROM)
        g = min(1.0, max(0.0, (rel - INTL_PREM_BASE_FROM) / span))
        return 1.0 - (1.0 - INTL_PREM_BASE_FLOOR) * g
    except Exception:
        return 1.0


def simulate_my_match(week, p, day=None):
    """내가 출전하는 국가대표 경기."""
    from game_engine import (add_log, get_player, update_player,
                             _player_perf, _my_result, _update_pop, _gen_score,
                             _save_match_detail, _soft_cap,
                             _check_suspended, _check_bench, _roll_red_card,
                             _apply_red_card_dismissal,
                             _roll_card_events)
    info = get_my_match(week, day=day)
    if not info:
        return
    conn = get_conn()
    t = dict(conn.execute("SELECT * FROM intl_tournaments WHERE id=?",
                          (info["tournament_id"],)).fetchone())
    m = dict(conn.execute("SELECT * FROM intl_matches WHERE id=?",
                          (info["match_id"],)).fetchone())
    conn.close()

    nat = _my_nat(t, p)
    # 예선(wc_qual)은 cap-tie 대상이 아니다 → 국적 고정 안 함.
    _is_qual = t.get("kind") in ("wc_qual", "cont_qual", "oly_qual")
    # [2026-11-24] 홈 어드밴티지(중립 여부) 판정은 constants.intl_kind_is_neutral 한 곳(국가 파워랭킹과 공유).
    from constants import intl_kind_is_neutral as _intl_neutral
    _neutral_k = _intl_neutral(t.get("kind"))
    # [2026-10] U-23 올림픽은 A매치가 아니다 — 국적 고정(cap-tie)·캡·A매치 골 집계에서 뺀다.
    _is_oly_t = _is_oly(t)
    # [복수국적] A매치 첫 출전 → 그 나라로 영구 고정(cap-tie). (본선만)
    # [2026-11 신민용 확정] 예전엔 여기(경기 시작 시점)에서 출전 여부와 무관하게 고정했다 — 벤치에서
    # 끝까지 못 뛴 경기도 고정됐다. 이제 경기 결과에서 실제 출전(선발·교체)이 확인된 뒤 고정한다
    # (아래 _commit_cap_tie 호출부).
    he = _entry(t["id"], m["home"])
    ae = _entry(t["id"], m["away"])
    is_home = info["is_home"]
    knockout = m["stage"] not in ("group", "qual_group", "qual_group2")  # [2026-09] 2단계 예선 2차도 무승부 허용

    # [2026-08 신설, 옐로카드 시스템] 월드컵 예선(wc_qual)은 본선과 카드
    # 누적 그룹을 분리한다 — 예선 마지막 경기에서 받은 퇴장/정지가 본선
    # 개막전 결장으로 이어지던 버그 수정. 그 외(cont_qual/본선/유로/AFCON/
    # 아시안컵/지역컵 등)는 지금 단계에서 전부 intl_suspension 하나로
    # 유지(신민용+GPT 협의 확정 — 국가대표 대회가 클럽만큼 빈번하지 않아
    # 더 세분화할 실익이 작음).
    # [2026-10 대회별 카드 규칙, 신민용 확정] 대회 종류마다 카드 묶음을 따로 두고(월드컵 예선/본선, 대륙컵
    # 예선/본선, 지역컵, 친선전), 공식 규정대로 단계 경계 초기화·끝난 대회 징계 정리·이월을 한다 —
    # card_rules.prepare_intl_match 참고. 올림픽은 예전 경로(olympics.py가 초기화 담당) 그대로.
    _prep = None
    if not _is_oly_t:
        try:
            from competition import card_rules as _cr
            _prep = _cr.prepare_intl_match(p, t, m.get("stage"))
        except Exception as _cre:
            print("card_rules 국가대표 경기 준비 오류(예전 규칙으로):", _cre)
            _prep = None
    if _prep is not None:
        _susp_field, _suspended, _cr_log = _prep
        p = get_player() or p
        if _suspended and _cr_log:
            add_log(_cr_log, "event")
    else:
        _susp_field = "wc_qual_suspension" if t.get("kind") == "wc_qual" else "intl_suspension"
        if _is_oly_t:
            _susp_field = "oly_suspension"   # [2026-10] 성인 대표팀과 따로 센다(예선 퇴장 → 본선 이월)

        # [2026-07 신설] 출전정지 체크 — 퇴장 다음 경기는 강제 결장.
        _suspended, _new_susp = _check_suspended(p, field=_susp_field)
        if _suspended:
            update_player(**{_susp_field: _new_susp})
            from game_engine import suspension_log_text as _susp_log_text
            add_log(_susp_log_text(_susp_field, _new_susp),
                    "event")

    # 내 출전 보너스 (격차 기반 에이스 영향력)
    # [2026-07 통일] 리그(game_engine._simulate_match)와 동일한 볼록가속+
    # 소프트캡 공식으로 교체 — 예전 선형+하드컷(14.0)보다 월드클래스급
    # 선수의 캐리력이 정확히 반영된다.
    _my_ovr = p.get("ovr", 40)
    _team_ovr = he["ovr"] if is_home else ae["ovr"]
    _gap = max(0.0, _my_ovr - _team_ovr)
    # [2026-08 신설, 신민용 리포트: "월드컵 등 국가대표도 리그처럼 벤치가
    # 있어야 한다"] 리그와 동일한 _check_bench 재사용 — 비교 기준은
    # _team_ovr(이 경기에서 내가 속한 팀의 OVR)인데, 국가대표 경기에선
    # 이 값 자체가 이미 "국가대표팀 평균 OVR"이라(클럽 OVR이 아님) 별도
    # 보정 없이 그대로 넘기면 된다 — 클럽에선 벤치 멤버라도 국가대표에선
    # 주전일 수 있고 그 반대도 가능하다는 원칙이 자연스럽게 반영된다.
    # 출전정지면 벤치 확률은 무의미하므로 건너뛴다.
    _benched = (not _suspended) and _check_bench(p, team_avg_ovr=_team_ovr, nat_form=_intl_my_form(t, nat))
    _my_started_pre = 0 if (_suspended or _benched) else 1   # [2026-11] 경기 전 선발 여부(교체 출전 구분용)
    if _benched:
        add_log("🪑 벤치 대기로 결장", "event")
    _star = 1.0 + max(0.0, (_my_ovr - 60) / 40.0) ** 1.8 * 3.0
    bonus = _gap * 0.30 * _star + max(0.0, _my_ovr - 50) * 0.08
    bonus = _soft_cap(bonus, 30.0)
    # [2026-07 신설] '리더십' 성격의 team_win_bonus 연결 (정의만 돼있고
    # 실제 경기엔 미연결 상태였음) — 캐리 보너스에 작은 배율만 얹는다.
    from constants import PERSONALITY_EFFECTS
    _pe = PERSONALITY_EFFECTS.get(p.get("personality", ""), {})
    if "team_win_bonus" in _pe:
        bonus *= (1.0 + _pe["team_win_bonus"])
    if _suspended or _benched:
        bonus = 0.0
    h_ovr = he["ovr"] + (bonus if is_home else 0)
    a_ovr = ae["ovr"] + (0 if is_home else bonus)

    # [2026-08 신설, 신민용 요청: "챔피언스리그처럼 다른 국가 팀이랑 하면
    # 라인업 평점이 안 뜬다"] 국가대표도 라인업 평점을 지원한다. 클럽과
    # 달리 team_id 기반 로스터가 없어 match_sim.tactical_engine.
    # simulate_my_match(편의 함수)를 못 쓰고, 대신 26인 소집 명단에서
    # _intl_tactical_lineup으로 직접 슬롯 정렬 라인업을 만들어 저수준
    # 함수(simulate_tactical_match)를 호출한다. 국가대표는 "중립 구장
    # 가정"(_match_outcome 주석 참고)이라 home_adv=0.0.
    my_position = p.get("position", "")
    engine_stats = None
    engine_plog = None
    player_ratings = None
    # [2026-09 신설] 정규시간 스코어 / 연장 진입 여부 / 교체 기록.
    hs90 = as90 = None
    went_et = False
    _subs = {"home": [], "away": []}
    # [2026-11 국대 체인 이식] 체인 엔진 먼저. 이 블록(라인업 구성 + 시뮬레이션)은 DB에 기록을 남기지
    # 않는다(26인 명단·대회 포메이션 고정은 예전 경로도 똑같이 하는 멱등 작업) — 실패하면 아래 예전
    # 경로가 처음부터 그대로 돈다.
    _chain = None
    if INTL_MY_CHAIN:
        try:
            from match_sim.tactical_engine import simulate_my_intl_match
            from game_engine import _chain_me_spec
            _hl, _hfm = _intl_tactical_lineup(t["id"], m["home"], he["ovr"])
            _al, _afm = _intl_tactical_lineup(t["id"], m["away"], ae["ovr"])
            if _hl is None or _al is None:
                raise ValueError("intl squad pool too small")
            _hl, _hn = _intl_form_lineup(t, m["home"], _hl, _hfm, he["ovr"], m["id"])   # [2026-12-18] 아주 부진한 주전만
            _al, _an = _intl_form_lineup(t, m["away"], _al, _afm, ae["ovr"], m["id"])
            from squad import form_rule as _fr_n
            _fr_n.note(m["home"], m["away"], {"home": _hn, "away": _an})
            _me_spec = _chain_me_spec(p, is_home, "out" if _suspended else ("bench" if _benched else "start"))
            if _me_spec.get("player"):
                # 배치 포지션 = 주포지션(= 이 대회 대표팀 배정 자리). get_field_pos(소속 클럽 포메이션 기준)는
                # 국대 경기에 쓰지 않는다 — 대표팀 포메이션에 그 자리가 없을 때만 _insert_me가 호환 자리로 보낸다.
                _me_spec["field_pos"] = my_position or None
            _csim = simulate_my_intl_match(
                _hl, _al, _hfm, _afm,
                home_bench=_intl_bench(_hl, t["id"], m["home"], he["ovr"]),
                away_bench=_intl_bench(_al, t["id"], m["away"], ae["ovr"]),
                extra_time=bool(knockout), me=_me_spec,
                home_prem_scale=_intl_prem_scale(m["home"]),
                away_prem_scale=_intl_prem_scale(m["away"]))
            _chain = _csim
        except Exception as _e_chain:
            from game_engine import _chain_note_error
            _chain_note_error("intl", _e_chain)
            _chain = None
    if _chain is not None:
        bonus = 0.0   # 캐리 보정 없음 — 승부차기 전력에도 안 들어간다(챔스 G1과 같다)
        h_ovr, a_ovr = he["ovr"], ae["ovr"]
        hs, as_ = _chain["home_score"], _chain["away_score"]
        hs90, as90 = _chain.get("home_score_90", hs), _chain.get("away_score_90", as_)
        went_et = bool(_chain.get("went_extra_time"))
        _subs = {"home": _chain.get("home_subs") or [], "away": _chain.get("away_subs") or []}
        engine_stats = {"home": _chain["home_stats"], "away": _chain["away_stats"]}
        engine_plog = _chain["possession_log"]
        player_ratings = {"home": _chain.get("home_player_ratings") or [],
                          "away": _chain.get("away_player_ratings") or []}
        outcome = "draw" if hs == as_ else ("home" if hs > as_ else "away")
    else:
        try:
            from match_sim.tactical_engine import simulate_tactical_match
            home_lineup, home_formation = _intl_tactical_lineup(t["id"], m["home"], he["ovr"])
            away_lineup, away_formation = _intl_tactical_lineup(t["id"], m["away"], ae["ovr"])
            if home_lineup is None or away_lineup is None:
                raise ValueError("intl squad pool too small")
            # [2026-09 버그수정] home_formation/away_formation을 넘겨야
            # tactical_engine이 실제 포메이션 기준으로 구역·포지션 라벨을
            # 계산한다(_intl_formation_for 주석 참고) — 이게 빠져 있어서
            # 국가대표 경기만 항상 같은 애매한 모양으로 떴었다.
            sim = simulate_tactical_match(
                home_lineup, away_lineup,
                home_boost=(bonus if is_home else 0.0),
                away_boost=(bonus if not is_home else 0.0),
                home_boost_position=(my_position if is_home else None),
                away_boost_position=(my_position if not is_home else None),
                home_adv=0.0,
                home_formation=home_formation, away_formation=away_formation,
                # [2026-09] 국가대표는 26인 소집 명단이 그대로 벤치 풀이다 —
                # 선발 11명을 뺀 나머지를 교체 후보로 넘긴다. 연장은 녹아웃
                # 단계에서만(조별리그/예선 조별리그는 무승부 허용).
                home_bench=_intl_bench(home_lineup, t["id"], m["home"], he["ovr"]),
                away_bench=_intl_bench(away_lineup, t["id"], m["away"], ae["ovr"]),
                extra_time=bool(knockout))
            hs, as_ = sim["home_score"], sim["away_score"]
            hs90, as90 = sim.get("home_score_90", hs), sim.get("away_score_90", as_)
            went_et = bool(sim.get("went_extra_time"))
            _subs = {"home": sim.get("home_subs") or [], "away": sim.get("away_subs") or []}
            engine_stats = {"home": sim["home_stats"], "away": sim["away_stats"]}
            engine_plog = sim["possession_log"]
            player_ratings = {"home": sim.get("home_player_ratings") or [],
                              "away": sim.get("away_player_ratings") or []}
            outcome = "draw" if hs == as_ else ("home" if hs > as_ else "away")
        except Exception:
            outcome = _match_outcome(h_ovr, a_ovr, knockout, neutral=_neutral_k)
            # [2026-09 수정] 전술엔진 폴백도 AI 경기와 같은 스코어 생성기를
            # 타야 한다 — _gen_score를 직접 부르면 국가대표 전력차 스케일
            # 환산(_gen_intl_score 주석 참고)이 빠져 같은 매치업인데도
            # 경로에 따라 스코어 분포가 달라진다.
            hs, as_ = _gen_intl_score(outcome, _intl_effective_diff(h_ovr, a_ovr), top=(h_ovr, a_ovr))   # [2026-10 F2]

    pso_winner, pso_score = "", ""
    _pso_res = None
    if knockout and outcome == "draw":
        from competition import shootout as _so   # [2026-12-01] 승부차기 공통 시스템(킥별) — 종료 시점 그라운드 선수(나 포함)
        win_home, pso_score, _pso_res = _so.resolve_nat(t["id"], m["home"], m["away"], h_ovr, a_ovr,
                                                        sim=_chain, neutral=_neutral_k, year=t.get("year"))
        pso_winner = m["home"] if win_home else m["away"]

    # [2026-11 국대 체인 이식] _played = 이 경기에 실제로 경기장에 들어갔는가(선발·교체). 캡·A매치 골/도움·
    # 국적 영구 고정·출전 표시가 전부 이 값 하나를 따른다.
    _played = not (_suspended or _benched)
    if _chain is not None:
        # 체인 경로 — 내 기록은 체인 엔진이 실제로 기록한 사건 그대로(카드 카운터도 _chain_me_result가
        # 한 번만 반영). _player_perf·_roll_card_events는 이 경로에서 부르지 않는다.
        goals, assists, saves, rating = 0, 0, 0, 0.0
        events, detail = [], {"shots": 0, "shots_on": 0, "key_passes": 0,
                              "dribbles": 0, "blocks": 0, "pass_acc": 0.0}
        _absence_reason = "suspension" if _suspended else None
        _yellow_cnt = 0
        _played = False
        if not _suspended:
            from game_engine import _chain_me_result, _chain_note_error
            _cr = _chain_me_result(p, _chain, is_home, _susp_field)
            if _cr["appeared"]:
                _benched = False          # 벤치에서 교체로 들어갔으면 출전
                _played = True
                goals, assists, saves, rating = _cr["goals"], _cr["assists"], _cr["saves"], _cr["rating"]
                events, detail = _cr["events"], _cr["detail"]
                _absence_reason = _cr["red_reason"]
                _yellow_cnt = _cr["yellow"]
            elif not _benched:
                # 선발인데 출전 기록이 없다(정상이라면 나올 수 없음) — 결장으로 처리하고 오류만 남긴다.
                _chain_note_error("intl", RuntimeError("선발인데 출전 기록 없음"))
                _my_started_pre = 0
    elif _suspended or _benched:
        goals, assists, saves, rating = 0, 0, 0, 0.0
        events, detail = [], {"shots": 0, "shots_on": 0, "key_passes": 0,
                              "dribbles": 0, "blocks": 0, "pass_acc": 0.0}
        _absence_reason = "suspension" if _suspended else None
        _yellow_cnt = 0
    else:
        # [수정] 국제대회 개인 경기력은 '상대 국가대표 평균 OVR'을 dom 기준으로
        # 삼는다. 내가 홈이면 상대는 ae(원정), 원정이면 he(홈). 강팀 상대면
        # 개인도 고전, 약체국 상대면 골·평점 폭발 — 클럽 리그 기준이 아니라
        # 상대 국가 강함 반영.
        _opp_ovr = (ae["ovr"] if is_home else he["ovr"])
        goals, assists, saves, rating, events, detail = _player_perf(
            p, outcome, is_home, hs, as_, opp_ovr=_opp_ovr, is_big_match=True)
        _absence_reason = None
        _yellow_cnt = 0
        # [2026-07 신설 → 2026-08 확장(옐로카드)] 카드 판정.
        _dismissed, _card_reason, _yellow_ev, _yellow_cnt = _roll_card_events(p, _susp_field)
        if _dismissed:
            goals, assists, saves, rating, events, detail = _apply_red_card_dismissal(
                p, field=_susp_field, reason=_card_reason)
            _absence_reason = _card_reason
        elif _yellow_ev:
            events = list(events) + _yellow_ev
    # [2026-07 신설] '소심함' 성격의 big_match_rating 연결 — 국가대표 경기는
    # 전부 빅매치 성격이라(챔스와 동일 기준) 모든 경기에 적용한다.
    if _played and "big_match_rating" in _pe:
        rating = max(min(4.0, rating), min(10.0, round(rating + _pe["big_match_rating"], 1)))   # 이미 4.0 아래(퇴장)면 끌어올리지 않음

    # [2026-08 신설, 신민용 요청] champions_engine과 동일한 "나" 슬롯
    # 바꿔치기 — 26인 소집 명단엔 "나"가 없으므로(따로 my_player 관리)
    # 포지션이 같은 슬롯을 찾아 방금 계산된 내 실제 기록으로 덮어쓴다.
    # [2026-09 버그수정, 신민용 리포트: "2대0인데 골이 3개 어시가 3개"]
    # 이제 슬롯 치환 직후 "팀 골 합계 == 실제 스코어"를 복원하는 공용
    # 헬퍼(competition_common.merge_my_slot)로 전 대회를 통일했다 — 자세한
    # 원인/불변식은 그 함수 주석 참고.
    # [2026-09 신설, 신민용 리포트: "경기 상세에서 나만 뜨는 것 같은데
    # 다른 선수들이 골 넣어도 다 뜨게 해줘"] 내가 관여 안 한 우리 팀 득점을
    # 실제 득점자 이름과 함께 타임라인에 채운다. 반드시 merge_my_slot
    # **이전에** 불러야 한다 — 이유는 augment_team_goal_events 주석 참고.
    from competition.competition_common import (merge_my_slot,
                                                augment_team_goal_events)
    events = augment_team_goal_events(
        p, is_home, hs, as_, goals, assists, _played,
        events, engine_plog, player_ratings)
    # [2026-10 버그수정] 내 슬롯 치환 "전" 출전자(선발 + 교체 투입) — 내가 결장한 경기면
    # 내 자리의 AI가 실제로 뛴 것이므로 이 목록을 그대로 출전으로 센다(아래 _record_my_intl_squad).
    _pre_ids = _intl_participant_ids(player_ratings)
    if _chain is None:   # [2026-11 국대 체인 이식] 체인 경기는 내가 이미 선수 기록줄에 있다(치환 없음)
        _side_key, _idx = merge_my_slot(
            player_ratings, is_home, my_position,
            {"id": None, "name": p.get("name") or "나",
             "position": None, "ovr": p.get("ovr", 40),
             "goals": goals, "assists": assists,
             "shots": detail.get("shots", 0),
             "shots_on": detail.get("shots_on", 0),
             "saves": saves, "is_gk": (my_position == "GK"),
             "rating": rating, "is_me": True},
            hs, as_, played=_played)
    _record_my_intl_squad(t, m, he, ae, _pre_ids, player_ratings,
                          played=_played, is_home=is_home)

    my_result = _my_result(outcome, is_home)
    my_conceded = (as_ if is_home else hs)
    # [2026-11 국대 출전 포지션 기록, 신민용 확정] 예전엔 _get_field_pos(p)(소속 클럽 포메이션 기준 배치)를
    # 저장해서, 대표팀에서 실제로 선 자리와 기록이 달라질 수 있었다. 이제 이 경기 선수 기록줄에서 내가 실제로
    # 맡은 자리(체인: 엔진 배치·교체 투입 자리 / 예전 경로: merge_my_slot이 고른 자리)를 저장하고, 못 뛴 경기면
    # 주포지션(= 대표팀 배정 자리)을 저장한다.
    _my_pos_rec = my_position or "CM"
    try:
        for _e in (player_ratings or {}).get("home" if is_home else "away") or []:
            if _e and _e.get("is_me"):
                _my_pos_rec = _e.get("position") or _my_pos_rec
                break
    except Exception:
        pass

    # [2026-07 재수정] 실제 진행 날짜는 Phase 2가 생성 시점에 이미
    # 정확히 배정해뒀다 — _week_intl_cl_day로 다시 계산하면 그 값을
    # (week는 그대로 둔 채) 엉뚱한 날로 덮어써서 week/day 불일치가
    # 생긴다(_sim_ai_match에서 실제로 재현·수정된 것과 동일한 버그).
    day = m.get("day")

    conn = get_conn()
    # [2026-09 신설] 기록실용 90분 스코어 — database.py _ET_SCORE_COLS 참고.
    # 국제대회는 녹아웃에서만 연장이 있으므로(extra_time=bool(knockout)),
    # 조별리그·예선은 자연스럽게 went_extra_time=0으로 남는다.
    from database import ET_SCORE_SET_SQL, et_score_values
    conn.execute(f"""UPDATE intl_matches SET home_score=?, away_score=?,
                    {ET_SCORE_SET_SQL},
                    pso_winner=?, pso_score=?,
                    my_played=?, my_nat=?, my_position=?,
                    my_saves=?, my_goals=?, my_assists=?, my_rating=?,
                    my_shots=?, my_shots_on=?, my_key_passes=?,
                    my_dribbles=?, my_blocks=?, my_pass_acc=?, my_conceded=?,
                    day=?, my_absence_reason=?, my_yellow_cards=?, my_started=?
                    WHERE id=?""",
                 (hs, as_, *et_score_values(hs90, as90, went_et),
                  pso_winner, pso_score,
                  1 if _played else 0, nat, _my_pos_rec,
                  saves, goals, assists, rating,
                  detail["shots"], detail["shots_on"], detail["key_passes"],
                  detail["dribbles"], detail["blocks"], detail["pass_acc"],
                  my_conceded, day, _absence_reason, _yellow_cnt, _my_started_pre, m["id"]))
    conn.commit()
    conn.close()

    # 국가대표 개인 기록 (클럽 시즌 통계와 분리)
    #  [cap-tie] 본선 무대를 밟으면 그 나라로 영구 고정. 단 예선은 고정 안 함.
    if _is_oly_t:
        pass   # [2026-10] 올림픽 — 캡·A매치 골/도움 미반영(기록은 intl_matches·intl_history에 남는다)
    elif not _played:
        # [2026-11 신민용 확정] 실제로 경기장에 들어간 경기(선발·교체)만 캡·A매치 골/도움·국적 고정 —
        # 예전엔 출전정지·벤치 미출전 경기도 캡이 +1 됐다.
        pass
    elif _is_qual:
        # 예선: caps/goals/assists 누적만, capped/committed 미설정 (국적 변경 자유)
        update_player(
            intl_caps=p.get("intl_caps", 0) + 1,
            intl_goals=p.get("intl_goals", 0) + goals,
            intl_assists=p.get("intl_assists", 0) + assists,
        )
    else:
        update_player(
            intl_caps=p.get("intl_caps", 0) + 1,
            intl_goals=p.get("intl_goals", 0) + goals,
            intl_assists=p.get("intl_assists", 0) + assists,
            intl_capped=1,
            intl_committed=(p.get("intl_committed", "") or nat),
            qual_pledged_nat="",   # 본선 출전으로 영구고정됐으니 pledge 정리
        )
        # [국적 연혁] A매치 첫 출전으로 자동 고정된 경우 commit 기록 — [2026-11] 예전엔 경기 시작
        # 시점(출전 여부 확인 전)에 했다. 이제 실제 출전이 확인된 이 자리에서 한 번만.
        if nat and not (p.get("intl_committed", "") or ""):
            try:
                from game_engine import add_nat_history, get_state
                _st = get_state() or {}
                _fl = ""
                for _nk, _fk in (("nationality","flag"),("nationality2","flag2"),("nationality3","flag3")):
                    if (p.get(_nk,"") or "") == nat:
                        _fl = p.get(_fk,"") or ""; break
                add_nat_history("commit", nat, _fl,
                                _st.get("current_year"), _st.get("current_week"))
            except Exception:
                pass
    # [세부 지표] 통산(total_*)에도 누적 → 커리어 통합 통계에 A매치 반영
    p2 = get_player()
    update_player(
        total_shots=p2.get("total_shots", 0) + detail["shots"],
        total_shots_on=p2.get("total_shots_on", 0) + detail["shots_on"],
        total_key_passes=p2.get("total_key_passes", 0) + detail["key_passes"],
        total_dribbles=p2.get("total_dribbles", 0) + detail["dribbles"],
        total_blocks=p2.get("total_blocks", 0) + detail["blocks"],
    )

    # 인기/스트레스/행복
    p2 = get_player()
    _update_pop(p2, goals, assists, rating)
    p2 = get_player()
    # [2026-07 조정, 신민용 지적: "경기 스트레스가 고강도 훈련만큼은 돼야
    # 하지 않나"] 리그/컵/챔스와 동일 원칙으로 상향.
    # [2026-11 통일] 리그와 같은 결과 기반 공식(game_engine.match_stress_gain) — 예전 +20 고정
    from game_engine import match_stress_gain
    ns = min(100, p2["stress"] + match_stress_gain(my_result))
    nh = p2["happiness"]
    if my_result == "win":
        nh = min(100, nh + 4)
    elif my_result == "loss":
        nh = max(0, nh - 4)
    update_player(stress=ns, happiness=nh)

    # ── 로그 ──
    stage_ko = STAGE_KO.get(m["stage"], "")
    grp_txt = f" {m['grp']}조" if m["stage"] == "group" else ""
    rs = {"win": "승", "draw": "무", "loss": "패"}.get(my_result, "")
    pso_txt = ""
    if pso_winner:
        # [2026-10 신민용 요청] "(무)  (승부차기 5-3 패)" 대신 "승부차기 (5-3) 패배"로 —
        # 결과 칸 자체를 바꾼다(로그 '경기' 필터가 줄 끝 결과 표기로 결과 줄을 찾는다).
        from game_engine import pso_result_text
        pso_txt = pso_result_text(pso_score, pso_winner == nat)
        rs = "무"
    comp_name = f"{t['name']} {stage_ko}{grp_txt}".strip()
    home_disp = f"{he['flag']}{m['home']}"
    away_disp = f"{ae['flag']}{m['away']}"
    pso = {"won": pso_winner == nat, "score": pso_score} if pso_winner else None
    if pso and _pso_res:   # [2026-12-01] 킥별 기록(경기 상세)
        from competition import shootout as _so
        pso.update(_so.detail(_pso_res))
    detail_id = _save_match_detail(
        p, week, comp_name, is_home, home_disp, away_disp,
        hs, as_, my_result, goals, assists, saves, rating,
        events, _played, _benched, detail, pso=pso,
        engine_stats=engine_stats, engine_plog=engine_plog, player_ratings=player_ratings,
        match_extra={"score_90": ([hs90, as90] if hs90 is not None else [hs, as_]),
                     "went_extra_time": went_et, "subs": _subs,
                     "neutral": bool(_neutral_k)},   # [2026-11] 경기 상세 머리글 "(중립)"
        # [2026-10 신설] 이 경기 AI 선수 실측 기록(real_stats)
        real_ctx={"comp": "intl", "tkey": f"intl:{t['id']}", "home": m["home"], "away": m["away"]})
    # [2026-10 4단계] 올림픽 경기는 로그 상자를 은색으로(log_panel "olympic").
    marker = f" [match:{detail_id}:{'olympic' if _is_oly(t) else 'intl'}]" if detail_id else ""

    add_log("─" * 44, "sep")
    # [2026-07 신설, 신민용 요청: "48주차가 아니라 11월 27일처럼 실제
    # 날짜로 떠야 한다"] 이제 국제대회도 day 기반이라 실제 날짜를 알 수
    # 있는데 로그엔 계속 '주차'만 찍히고 있었다 — day가 있으면 실제
    # 날짜로, 없으면(구버전 호출 등) 기존처럼 '주차'로 폴백한다.
    if day is not None:
        from constants import day_to_date_str
        when_txt = day_to_date_str(day)
    else:
        when_txt = f"{week}주차"
    add_log(f"{_comp_icon(t)} {comp_name}  {when_txt}{marker}", "match")
    add_log(f"   {home_disp} {hs}-{as_} {away_disp}  {pso_txt or f'({rs})'}", "match")
    # [2026-12] 결장(벤치·정지·부상)이면 리그처럼 사유 한 줄 — 예전엔 '평점 0.0 골 0 어시 0'이 찍혔다.
    from game_engine import log_my_match_stat_line as _lmsl
    _lmsl(p, _played, _benched, rating, goals, assists, saves, absence_reason=None)
    from game_engine import _log_highlight, _min_sortkey
    _timed = sorted([(int(e[0]), e[1]) if isinstance(e, tuple) else
                     (random.randint(1, 90), str(e)) for e in events],
                    key=lambda x: _min_sortkey(x[0]))
    hi = _log_highlight(goals, assists, _timed)
    if hi:
        add_log(f"   {hi}", "match")


# ─────────────────────────────────────────────
# 조별리그 마감 / 토너먼트 진행
# ─────────────────────────────────────────────

def _qual_group_standings(tid, grp, stage="qual_group"):
    """예선 조 순위. stage 기본값은 1차/단일단계(qual_group) — 2단계 체제
    2차 조 순위를 보려면 stage='qual_group2'로 호출(grp도 "S2-A" 형태)."""
    conn = get_conn()
    entries = [dict(r) for r in conn.execute(
        "SELECT * FROM intl_entries WHERE tournament_id=? AND grp=?",
        (tid, grp)).fetchall()]
    matches = [dict(r) for r in conn.execute(
        """SELECT * FROM intl_matches WHERE tournament_id=? AND grp=?
           AND stage=? AND home_score>=0""", (tid, grp, stage)).fetchall()]
    conn.close()

    tbl = {e["country"]: {"country": e["country"], "flag": e["flag"], "ovr": e["ovr"],
                          "grade": e["grade"], "p": 0, "w": 0, "d": 0, "l": 0,
                          "gf": 0, "ga": 0, "pts": 0}
           for e in entries}
    for m in matches:
        h, a = tbl.get(m["home"]), tbl.get(m["away"])
        if not h or not a:
            continue
        hs, as_ = m["home_score"], m["away_score"]
        h["p"] += 1; a["p"] += 1
        h["gf"] += hs; h["ga"] += as_
        a["gf"] += as_; a["ga"] += hs
        if hs > as_:
            h["pts"] += 3; h["w"] += 1; a["l"] += 1
        elif hs < as_:
            a["pts"] += 3; a["w"] += 1; h["l"] += 1
        else:
            h["pts"] += 1; a["pts"] += 1; h["d"] += 1; a["d"] += 1
    rows = list(tbl.values())
    rows.sort(key=lambda r: (r["pts"], r["gf"] - r["ga"], r["gf"], r["ovr"]), reverse=True)
    return rows


def get_qual_advance_status(t, stage=None):
    """예선(wc_qual/cont_qual) 각 국가의 본선 진출 상태를 계산해 반환.

    [2026-10 버그수정, 신민용 리포트: "2차 예선까지 있는 대회는 1차 화면에 2차로 간 나라가
    녹색이어야 하는데 최상위 5개국만 녹색으로 뜬다"] stage=1이면 2단계 체제의 1차 조 화면용으로
    판정한다 — 1차가 끝났으면 "2차 진출 확정"(2차 조 명단에 든 나라)을 'direct', 나머지를
    'eliminated'로 돌려준다. 예전엔 1차 탭도 이 함수의 기본 판정(2차 이후엔 2차 순위 기준 =
    월드컵 직행권)을 그대로 써서, 2차에 올라간 나라 대부분이 1차 표에서 회색으로 떴다.
    stage=None/2는 예전과 같다(2차 탭·국가 검색 결과는 최종 본선 진출 기준).

    [2026-08 신설, 신민용 리포트: "국제대회(예선) 탭에서 실제로 본선에
    올라가는 팀들이 초록색으로 안 뜨고 조 1위만 뜬다"] UI(schedule_window)
    쪽의 기존 색상 결정(_intl_advance_count)은 예선 대회 설정을 전혀 보지
    않고 무조건 "조 1위만 직행, 나머지는 전부 탈락(회색)"으로 그려왔다.
    이 함수가 실제 예선 로직(_finalize_qual/_finalize_qual_stage1/2와
    동일한 설정표)을 그대로 재현해 진행 중에도 잠정 상태를 보여준다.

    [2026-09 재설계] 2단계 체제(북미/아시아/아프리카, wc_qual)는 1차
    조별리그 중엔 "누가 2차로 올라갈지"만 알 수 있고(po_bubble로 표시),
    2차가 시작된 뒤에야 direct/po 판정이 의미가 생긴다 — status(대회
    진행 단계)를 보고 어느 조별리그(1차/2차) 순위를 볼지 고른다.

    반환: {country: status}
      'direct'     — 직행권 확보
      'po_bubble'  — 아직 경쟁 중(2단계면 1차 상위권=2차 진출권 후보,
                     2차라면 직행/PO 후보 미확정)
      'po_ok'      — 플레이오프 승리로 진출 확정
      'eliminated' — 탈락 / 진출 가능성 없음
    """
    from constants import EURO_QUAL

    tid = t["id"]
    conn = get_conn()
    all_countries = {r["country"] for r in conn.execute(
        "SELECT country FROM intl_entries WHERE tournament_id=?", (tid,)).fetchall()}
    po_matches = [dict(r) for r in conn.execute(
        "SELECT * FROM intl_matches WHERE tournament_id=? AND stage='qual_po'", (tid,)).fetchall()]
    conn.close()

    status = {c: "eliminated" for c in all_countries}
    if not all_countries:
        return status

    continent = _conf_key((t.get("continent") or "").strip() or "유럽")
    is_wc = (t.get("kind") != "cont_qual")
    qual_cfg = _wc_qual_cfg(t, continent) if is_wc \
        else EURO_QUAL.get(continent, {})
    two_stage = is_wc and ("stage2" in qual_cfg)
    t_status = t.get("status", "")

    if two_stage and t_status == "qual_stage1":
        # 1차 진행 중 — 아직 직행/PO 판정 자체가 무의미하니 "2차 진출권"
        # 잠정 후보(조 1·2위)만 po_bubble, 나머지는 eliminated로 표시.
        conn = get_conn()
        grps = [r["grp"] for r in conn.execute(
            "SELECT DISTINCT grp FROM intl_entries WHERE tournament_id=? ORDER BY grp", (tid,)).fetchall()]
        conn.close()
        advance_n = qual_cfg.get("advance_per_group1", 2)
        for g in grps:
            rows = _qual_group_standings(tid, g, stage="qual_group")
            for row in rows[:advance_n]:
                if row["country"] in status:
                    status[row["country"]] = "po_bubble"
        return status

    if two_stage and stage == 1:
        # 1차 종료 뒤의 1차 화면 — 2차 조(S2-*) 명단에 든 나라 = 2차 진출 확정.
        conn = get_conn()
        stage2_countries = {r["country"] for r in conn.execute(
            "SELECT country FROM intl_entries WHERE tournament_id=? AND grp LIKE 'S2-%'",
            (tid,)).fetchall()}
        conn.close()
        for c in stage2_countries:
            if c in status:
                status[c] = "direct"
        return status

    if two_stage:
        # 2차 이후(qual_stage2/qual_po/done) — 2차 조 순위 기준으로 판정.
        conn = get_conn()
        grps = [r["grp"] for r in conn.execute(
            "SELECT DISTINCT grp FROM intl_entries WHERE tournament_id=? AND grp LIKE 'S2-%' ORDER BY grp",
            (tid,)).fetchall()]
        conn.close()
        stage_cfg = qual_cfg.get("stage2") or {}
        direct_top     = stage_cfg.get("direct_top", 1)
        wildcard_rank  = stage_cfg.get("wildcard_rank", 0)
        wildcard_count = stage_cfg.get("wildcard_count", 0)
        po_teams       = stage_cfg.get("po_teams", 0)
        po_pool_rank   = stage_cfg.get("po_pool_rank") or (wildcard_rank or (direct_top + 1))

        by_rank: dict = {}
        for g in grps:
            rows = _qual_group_standings(tid, g, stage="qual_group2")
            for idx, row in enumerate(rows):
                by_rank.setdefault(idx + 1, []).append(row)

        direct_set = set()
        for r in range(1, direct_top + 1):
            direct_set |= {row["country"] for row in by_rank.get(r, [])}

        wc_sorted = []
        if wildcard_count > 0 and wildcard_rank:
            wc_sorted = sorted(by_rank.get(wildcard_rank, []),
                                key=lambda r: (r["pts"], r["gf"]-r["ga"], r["gf"], r["ovr"]), reverse=True)
            direct_set |= {row["country"] for row in wc_sorted[:wildcard_count]}

        po_pool = []
        if po_teams > 0:
            if wildcard_rank == po_pool_rank and wc_sorted:
                pool_sorted, skip_n = wc_sorted, wildcard_count
            else:
                pool_sorted = sorted(by_rank.get(po_pool_rank, []),
                                      key=lambda r: (r["pts"], r["gf"]-r["ga"], r["gf"], r["ovr"]), reverse=True)
                skip_n = 0
            po_pool = pool_sorted[skip_n: skip_n + po_teams]

        for c in direct_set:
            if c in status:
                status[c] = "direct"
        for r in po_pool:
            if r["country"] in status:
                status[r["country"]] = "po_bubble"
    else:
        # ── 단일단계(cont_qual 전부 + wc_qual 유럽/남미) — 기존 로직 유지 ──
        conn = get_conn()
        grps = [r["grp"] for r in conn.execute(
            "SELECT DISTINCT grp FROM intl_entries WHERE tournament_id=? ORDER BY grp", (tid,)).fetchall()]
        conn.close()
        if not grps:
            return status

        if not is_wc:
            # cont_qual(EURO_QUAL) — 기존 old-schema 필드 그대로.
            direct_n = qual_cfg.get("direct", len(grps))
            po_teams = qual_cfg.get("po_teams", 0)
            wildcard = qual_cfg.get("wildcard", 0)

            winners, runners = [], []
            # [2026-09 신설] 위 _finalize_qual_single과 같은 랭크별 풀 —
            # 화면 표시(po_bubble)가 실제 확정 로직과 어긋나지 않게 한다.
            by_rank: dict = {}
            for g in grps:
                rows = _qual_group_standings(tid, g)
                for _ri, _rrow in enumerate(rows):
                    by_rank.setdefault(_ri + 1, []).append(_rrow)
                if len(rows) >= 1: winners.append(rows[0])
                if len(rows) >= 2: runners.append(rows[1])

            if direct_n < len(winners):
                winners = sorted(winners, key=lambda r: (r["pts"], r["gf"]-r["ga"], r["gf"], r["ovr"]),
                                  reverse=True)
            direct_set = {w["country"] for w in winners[:direct_n]}

            runners_sorted = sorted(runners, key=lambda r: (r["pts"], r["gf"]-r["ga"], r["gf"], r["ovr"]),
                                     reverse=True)
            # [2026-09 신설] po_pool_rank(조 3위 등)를 쓰는 설정이면 그
            # 풀에서 뽑는다 — 확정 로직(_finalize_qual_single)과 동일한 규칙.
            _po_rank = qual_cfg.get("po_pool_rank", 0)
            if wildcard > 0:
                direct_set |= {r["country"] for r in runners_sorted[:wildcard]}
            if _po_rank and po_teams > 0:
                _po_sorted = sorted(by_rank.get(_po_rank, []),
                                     key=lambda r: (r["pts"], r["gf"]-r["ga"], r["gf"], r["ovr"]),
                                     reverse=True)
                _po_skip = wildcard if (_po_rank == 2 and wildcard > 0) else 0
                po_pool = _po_sorted[_po_skip:_po_skip + po_teams]
            elif wildcard > 0:
                po_pool = runners_sorted[wildcard:wildcard + po_teams]
            elif direct_n == 0 and po_teams > 0:
                po_pool = winners[:po_teams]
            else:
                po_pool = runners_sorted[:po_teams]
        else:
            # wc_qual 단일단계(유럽/남미) — 신규 스키마.
            direct_top     = qual_cfg.get("direct_top", 1)
            wildcard_rank  = qual_cfg.get("wildcard_rank", 0)
            wildcard_count = qual_cfg.get("wildcard_count", 0)
            po_teams       = qual_cfg.get("po_teams", 0)
            po_pool_rank   = qual_cfg.get("po_pool_rank") or (wildcard_rank or (direct_top + 1))

            by_rank: dict = {}
            for g in grps:
                rows = _qual_group_standings(tid, g)
                for idx, row in enumerate(rows):
                    by_rank.setdefault(idx + 1, []).append(row)

            direct_set = set()
            for r in range(1, direct_top + 1):
                direct_set |= {row["country"] for row in by_rank.get(r, [])}

            wc_sorted = []
            if wildcard_count > 0 and wildcard_rank:
                wc_sorted = sorted(by_rank.get(wildcard_rank, []),
                                    key=lambda r: (r["pts"], r["gf"]-r["ga"], r["gf"], r["ovr"]), reverse=True)
                direct_set |= {row["country"] for row in wc_sorted[:wildcard_count]}

            po_pool = []
            if po_teams > 0:
                if wildcard_rank == po_pool_rank and wc_sorted:
                    pool_sorted, skip_n = wc_sorted, wildcard_count
                else:
                    pool_sorted = sorted(by_rank.get(po_pool_rank, []),
                                          key=lambda r: (r["pts"], r["gf"]-r["ga"], r["gf"], r["ovr"]), reverse=True)
                    skip_n = 0
                po_pool = pool_sorted[skip_n: skip_n + po_teams]

        for c in direct_set:
            if c in status:
                status[c] = "direct"
        for r in po_pool:
            if r["country"] in status:
                status[r["country"]] = "po_bubble"

    # 플레이오프 경기 결과 반영 (경기가 끝난 만큼만 확정 상태로 갱신, 모든 경로 공통)
    for m in po_matches:
        h, a = m["home"], m["away"]
        hs = m.get("home_score", -1)
        if hs is None or hs < 0:
            continue
        as_ = m["away_score"]
        if hs > as_:
            winner, loser = h, a
        elif as_ > hs:
            winner, loser = a, h
        elif m.get("pso_winner"):
            winner = m["pso_winner"]
            loser = a if winner == h else h
        else:
            continue
        if winner in status:
            status[winner] = "po_ok"
        if loser in status:
            status[loser] = "eliminated"

    return status


def _finalize_qual(t):
    """예선 조별 종료 → 플레이오프 생성 or 통과국 확정.

    [32팀 체제] po_teams>0 이면 25주차 플레이오프 경기를 생성하고 status='qual_po'로 전환.
                플레이오프 완료 후 _finalize_qual_po()가 최종 진출국 확정.
    [48팀 체제] 조 1위(+와일드카드) 직행 → 즉시 qual_results 저장.
    """
    from game_engine import add_log, get_player

    tid = t["id"]
    conn = get_conn()
    grps = [r["grp"] for r in conn.execute(
        "SELECT DISTINCT grp FROM intl_entries WHERE tournament_id=? ORDER BY grp", (tid,)).fetchall()]
    # [2026-07 최적화, 신민용 리포트: "49~50주에 렉이 심하다" — 실측 [PERF-WEEK]
    # 로그로 국제대회 처리에서만 6~7초가 나오는 게 확인됨] 원래 조 라벨마다
    # _qual_group_standings(tid, g)를 따로 호출했는데, 그 함수가 매번 새
    # 커넥션을 열고 entries/matches 쿼리를 2번씩 날렸다. 월드컵 예선은 유럽12+
    # 아메리카8+아시아10+아프리카12 = 조 42개나 있어서(대륙컵보다 훨씬 많음)
    # champions_engine._finalize_groups에서 고쳤던 것과 똑같은 문제가 여기서는
    # 훨씬 크게 터졌다. 대회 전체 entries/matches를 딱 2번의 쿼리로 한 번에
    # 가져와서 파이썬에서 조별로 나눈다.
    _all_entries = [dict(r) for r in conn.execute(
        "SELECT * FROM intl_entries WHERE tournament_id=?", (tid,)).fetchall()]
    _all_matches = [dict(r) for r in conn.execute(
        """SELECT * FROM intl_matches WHERE tournament_id=?
           AND stage='qual_group' AND home_score>=0""", (tid,)).fetchall()]
    conn.close()
    _entries_by_grp: dict = {}
    for e in _all_entries:
        _entries_by_grp.setdefault(e["grp"], []).append(e)
    _matches_by_grp: dict = {}
    for m in _all_matches:
        _matches_by_grp.setdefault(m["grp"], []).append(m)

    def _qual_standings_for(entries, matches):
        tbl = {e["country"]: {"country": e["country"], "flag": e["flag"], "ovr": e["ovr"],
                              "grade": e["grade"], "p": 0, "w": 0, "d": 0, "l": 0,
                              "gf": 0, "ga": 0, "pts": 0}
               for e in entries}
        for m in matches:
            h, a = tbl.get(m["home"]), tbl.get(m["away"])
            if not h or not a:
                continue
            hs, as_ = m["home_score"], m["away_score"]
            h["p"] += 1; a["p"] += 1
            h["gf"] += hs; h["ga"] += as_
            a["gf"] += as_; a["ga"] += hs
            if hs > as_:
                h["pts"] += 3; h["w"] += 1; a["l"] += 1
            elif hs < as_:
                a["pts"] += 3; a["w"] += 1; h["l"] += 1
            else:
                h["pts"] += 1; a["pts"] += 1; h["d"] += 1; a["d"] += 1
        rows = list(tbl.values())
        rows.sort(key=lambda r: (r["pts"], r["gf"] - r["ga"], r["gf"], r["ovr"]), reverse=True)
        return rows

    continent = _conf_key((t.get("continent") or "").strip() or "유럽")
    # [2026-08 버그수정, 신민용 리포트: "유로 예선이 qual_group에서 안
    # 끝난다"] 이 함수가 대회의 kind를 보지 않고 무조건 WC_QUAL_32/48만
    # 읽고 있었다 — 유로 예선(kind='cont_qual')도 월드컵 유럽 예선 설정
    # (직행12+플레이오프2)이 그대로 적용돼서, 원래 필요 없는 플레이오프
    # 단계를 기다리다 멈췄다. 대회 kind로 올바른 설정표를 고른다.
    #
    # [2026-09 재설계] 이 함수는 이제 "단일단계 체제"만 처리한다 —
    # cont_qual(EURO_QUAL, 기존 로직 100% 그대로 유지) + wc_qual 중
    # 유럽/남미(2단계로 안 바뀐 대륙, 신규 스키마)만 여기로 온다. 북미/
    # 아시아/아프리카(wc_qual, 2단계 체제)는 애초에 status='qual_stage1'로
    # 생성되므로 이 함수가 호출될 일이 없다(_finalize_qual_stage1/2가 처리).
    if t["kind"] == "cont_qual":
        from constants import EURO_QUAL
        qual_cfg = EURO_QUAL.get(continent, {})

        # ── 기존 로직 100% 그대로 (EURO_QUAL 전용, 절대 안 건드림) ──
        winners = []
        runners = []
        # [2026-09 신설, 상류 예선 4대륙 확장] 조 3위 이하 풀도 쓸 수 있게
        # 랭크별로 전부 모아둔다 — wc_qual 쪽 _finalize_qual이 이미 쓰는
        # by_rank와 완전히 같은 구조다(거기서 그대로 가져온 방식). 아래
        # winners/runners는 기존 경로가 그대로 쓰므로 같이 유지한다.
        by_rank: dict = {}
        for g in grps:
            standings = _qual_standings_for(_entries_by_grp.get(g, []), _matches_by_grp.get(g, []))
            if not standings:
                continue
            for _ri, _rrow in enumerate(standings):
                by_rank.setdefault(_ri + 1, []).append(_rrow)
            if len(standings) >= 1: winners.append(standings[0])
            if len(standings) >= 2: runners.append(standings[1])

        direct_n  = qual_cfg.get("direct", len(winners))
        po_teams  = qual_cfg.get("po_teams", 0)
        wildcard  = qual_cfg.get("wildcard", 0)

        if direct_n < len(winners):
            winners = sorted(winners, key=lambda r: (r["pts"], r["gf"] - r["ga"], r["gf"], r["ovr"]),
                              reverse=True)
        direct_teams = winners[:direct_n]

        if wildcard > 0:
            runners.sort(key=lambda r: (r["pts"], r["gf"]-r["ga"], r["gf"], r["ovr"]), reverse=True)
            direct_teams = direct_teams + runners[:wildcard]

        if po_teams > 0:
            if direct_teams:
                _save_qual_results(t, continent, direct_teams, set_done=False)
            # [2026-09 신설, 신민용 확정: "아메리카는 조 3위 중 가장 점수
            # 높은 애들끼리 단판 토너먼트를 통해 가면 된다"] po_pool_rank가
            # 있으면 그 순위 풀에서 뽑는다(3위 풀 등). 없으면 기존 경로
            # (direct_n==0이면 조 1위, 아니면 조 2위) 그대로다 — 값·순서·
            # 정렬키가 한 글자도 안 바뀐다.
            _po_rank = qual_cfg.get("po_pool_rank", 0)
            if _po_rank:
                _po_sorted = sorted(by_rank.get(_po_rank, []),
                                     key=lambda r: (r["pts"], r["gf"]-r["ga"], r["gf"], r["ovr"]),
                                     reverse=True)
                # 그 순위가 이미 와일드카드로 직행한 풀이면(기본 2위) 직행분을
                # 건너뛰고 그 다음부터 — _qual_progress_status의 동작과 동일.
                _po_skip = wildcard if (_po_rank == 2 and wildcard > 0) else 0
                po_pool = _po_sorted[_po_skip:_po_skip + po_teams]
            elif direct_n == 0:
                po_pool = winners[:po_teams]
            else:
                runners.sort(key=lambda r: (r["pts"], r["gf"]-r["ga"], r["gf"], r["ovr"]), reverse=True)
                po_pool = runners[:po_teams]
            random.shuffle(po_pool)
            conn = get_conn(); c = conn.cursor()
            p = get_player()
            my_nat = _my_nat(t, p) if p else ""
            po_day = _qual_round_day(t["year"], t["kind"], 6)
            po_week = day_to_week(po_day)
            _po_pairs = [(po_pool[i], po_pool[i+1]) for i in range(0, len(po_pool)-1, 2)]
            for home, away in _po_pairs:
                is_my = 1 if my_nat and (home["country"] == my_nat or away["country"] == my_nat) else 0
                c.execute("""INSERT INTO intl_matches
                             (tournament_id, week, day, stage, home, away, is_my, my_played)
                             VALUES(?,?,?,?,?,?,?,?)""",
                          (tid, po_week, po_day, "qual_po", home["country"], away["country"], is_my, 0))
            c.execute("UPDATE intl_tournaments SET status='qual_po' WHERE id=?", (tid,))
            conn.commit(); conn.close()
            add_log(f"🏆 {t['name']} 플레이오프 시작! ({po_week}주차)", "event")
            return

        _save_qual_results(t, continent, direct_teams)
        return

    # ── wc_qual 단일단계(유럽/남미) — 2026-09 신규 스키마 ──
    qual_cfg = _wc_qual_cfg(t, continent)   # [2026-10] 올림픽 예선은 항상 32팀 체제

    # 조별 전체 순위(랭크별 리스트) 수집 — direct_top/wildcard_rank가
    # 몇 위까지 필요로 하든(예: 남미 64팀 direct_top=4) 대응한다.
    by_rank: dict = {}
    for g in grps:
        standings = _qual_standings_for(_entries_by_grp.get(g, []), _matches_by_grp.get(g, []))
        for idx, row in enumerate(standings):
            by_rank.setdefault(idx + 1, []).append(row)

    direct_top     = qual_cfg.get("direct_top", 1)
    wildcard_rank  = qual_cfg.get("wildcard_rank", 0)
    wildcard_count = qual_cfg.get("wildcard_count", 0)
    po_teams       = qual_cfg.get("po_teams", 0)
    po_pool_rank   = qual_cfg.get("po_pool_rank") or (wildcard_rank or (direct_top + 1))
    po_seeded      = qual_cfg.get("po_seeded", False)

    # 직행(매 조 상위 direct_top명, 조간비교 없이 그대로)
    direct_teams = []
    for r in range(1, direct_top + 1):
        direct_teams.extend(by_rank.get(r, []))

    # 와일드카드(특정 순위끼리 조간 성적비교, 상위 N팀 추가 직행)
    wc_pool_sorted = []
    if wildcard_count > 0 and wildcard_rank:
        wc_pool_sorted = sorted(by_rank.get(wildcard_rank, []),
                                 key=lambda r: (r["pts"], r["gf"]-r["ga"], r["gf"], r["ovr"]),
                                 reverse=True)
        direct_teams = direct_teams + wc_pool_sorted[:wildcard_count]

    if po_teams > 0:
        if direct_teams:
            _save_qual_results(t, continent, direct_teams, set_done=False)
        # PO 후보 = po_pool_rank 순위끼리 조간비교, 와일드카드가 이미
        # 가져간 만큼(wildcard_count) 다음 순번부터(같은 순위를 공유할 때만).
        if wildcard_rank == po_pool_rank and wildcard_count > 0:
            pool_sorted, skip_n = wc_pool_sorted, wildcard_count
        else:
            pool_sorted = sorted(by_rank.get(po_pool_rank, []),
                                  key=lambda r: (r["pts"], r["gf"]-r["ga"], r["gf"], r["ovr"]),
                                  reverse=True)
            skip_n = 0
        po_pool = pool_sorted[skip_n: skip_n + po_teams]

        if po_seeded:
            # 시드 배정: 강한 팀(앞쪽)과 약한 팀(뒤쪽)을 맞붙인다(완전
            # 무작위 대신 1위 vs 꼴찌 … 식으로 — 신민용 개선 요청 반영).
            n = len(po_pool)
            _po_pairs = [(po_pool[i], po_pool[n - 1 - i]) for i in range(n // 2)]
        else:
            _shuf = list(po_pool); random.shuffle(_shuf)
            _po_pairs = [(_shuf[i], _shuf[i+1]) for i in range(0, len(_shuf)-1, 2)]

        conn = get_conn(); c = conn.cursor()
        p = get_player()
        my_nat = _my_nat(t, p) if p else ""
        po_day = _qual_round_day(t["year"], t["kind"], 6)
        po_week = day_to_week(po_day)
        for home, away in _po_pairs:
            is_my = 1 if my_nat and (home["country"] == my_nat or away["country"] == my_nat) else 0
            c.execute("""INSERT INTO intl_matches
                         (tournament_id, week, day, stage, home, away, is_my, my_played)
                         VALUES(?,?,?,?,?,?,?,?)""",
                      (tid, po_week, po_day, "qual_po", home["country"], away["country"], is_my, 0))
        c.execute("UPDATE intl_tournaments SET status='qual_po' WHERE id=?", (tid,))
        conn.commit(); conn.close()
        add_log(f"🏆 {t['name']} 플레이오프 시작! ({po_week}주차)", "event")
        return  # 플레이오프 완료 후 _finalize_qual_po가 처리

    # ─── 즉시 확정 (플레이오프 없는 체제) ───
    _save_qual_results(t, continent, direct_teams)


def _finalize_qual_po(t):
    """25주차 플레이오프 완료 → 승자를 qual_results에 저장."""
    from game_engine import add_log, get_player
    tid = t["id"]
    continent = _conf_key((t.get("continent") or "").strip() or "유럽")

    conn = get_conn()
    po_matches = [dict(r) for r in conn.execute(
        "SELECT * FROM intl_matches WHERE tournament_id=? AND stage='qual_po'", (tid,)).fetchall()]
    conn.close()

    p = get_player()
    my_nat = _my_nat(t, p) if p else ""
    winners = []
    po_logs = []  # 경기 결과 로그 버퍼 (헤더와 함께 출력)
    for m in po_matches:
        home_row = _entry(tid, m["home"])
        away_row = _entry(tid, m["away"])
        home = {"country": m["home"], "flag": home_row.get("flag",""),
                "grade": home_row.get("grade","F"), "ovr": home_row.get("ovr",50)}
        away = {"country": m["away"], "flag": away_row.get("flag",""),
                "grade": away_row.get("grade","F"), "ovr": away_row.get("ovr",50)}
        if m.get("home_score", -1) >= 0:
            hs, as_ = m["home_score"], m["away_score"]
            if hs > as_:
                winner = home
            elif as_ > hs:
                winner = away
            elif m.get("pso_winner"):
                # [버그수정 2026-07, 신민용 지적] 동점(무승부)이면 승부차기로
                # 이미 승자가 정해져 있는데(sim_my_match_as_ai/_sim_ai_match가
                # _resolve_pso로 pso_winner를 DB에 저장하고 경기 로그에도
                # "승부차기 4-3 승/패"로 표시함), 여기선 그 결과를 무시하고
                # 완전히 새로운 50/50 코인플립으로 승자를 다시 뽑고 있었다.
                # 그 결과 "승부차기에서 졌다"고 로그에 뜨고서 예선 통과는
                # 반대로 표시되는(로그와 결과가 서로 다른 RNG를 쓰는) 모순이
                # 발생했다. cup_engine/champions_engine의 동일 로직
                # (_winner_of 등)은 이미 pso_winner를 우선 확인하고 있었음 —
                # 국제대회 PO만 이 체크가 빠져 있었다.
                winner = home if m["pso_winner"] == home["country"] else away
            else:
                # 승부차기 기록이 없는 경우에만 방어적으로 코인플립 (이론상
                # knockout 무승부는 항상 PSO를 거치므로 거의 발생하지 않음).
                winner = home if random.random() > 0.5 else away
        else:
            # [2026-07 버그수정, 신민용 리포트: "플레이오프가 대진표엔
            # 팀만 뜨고 스코어가 영원히 안 나온다"] 이 분기(경기가 아직
            # 미시뮬 상태로 마감 시점이 온 경우)는 예전엔 승자만 내부적으로
            # 정하고 intl_matches 행은 그대로 -1,-1로 남겨뒀다 — 대회
            # 결과(예선 통과 여부)는 확정되는데 화면에 보이는 그 경기
            # 박스는 스코어 없이 영원히 빈 채로 남는 불일치가 있었다.
            # 이제 실제 스코어도 같이 생성해서 DB에 반영한다(위의 day
            # 타이밍 수정으로 이 분기 자체가 훨씬 드물어지지만, 만에
            # 하나를 위한 안전장치로 결과 일관성은 항상 보장한다).
            _outcome = _match_outcome(home["ovr"], away["ovr"], True)
            _pso_w, _pso_s = "", ""
            if _outcome == "draw":
                from competition import shootout as _so   # [2026-12-01] 승부차기 공통 시스템(킥별)
                _win_home, _pso_s, _pso_res = _so.resolve_nat(tid, home["country"], away["country"],
                                                              home["ovr"], away["ovr"], neutral=False,
                                                              year=t.get("year"))
                _hs, _as = 1, 1
                _pso_w = home["country"] if _win_home else away["country"]
            else:
                _hs, _as = _gen_intl_score(_outcome, _intl_effective_diff(home["ovr"], away["ovr"]), top=(home["ovr"], away["ovr"]))   # [2026-10 F2]
            _conn_fix = get_conn()
            _conn_fix.execute(
                """UPDATE intl_matches SET home_score=?, away_score=?,
                   pso_winner=?, pso_score=? WHERE id=?""",
                (_hs, _as, _pso_w, _pso_s, m["id"]))
            _conn_fix.commit()
            _conn_fix.close()
            winner = home if (_pso_w == home["country"] if _pso_w else _hs > _as) else away
        winners.append(winner)
        loser = away if winner["country"] == home["country"] else home
        my_marker = ""
        if my_nat:
            if winner["country"] == my_nat:
                my_marker = " ← 우리팀 통과 ✅"
            elif loser["country"] == my_nat:
                my_marker = " ← 우리팀 탈락 ❌"
        po_logs.append(f"   {home['flag']}{m['home']} vs {away['flag']}{m['away']}"
                       f" → {winner['flag']}{winner['country']} 통과{my_marker}")

    # PO 경기 결과 로그 출력 (경기 시뮬 완료 후)
    if po_logs:
        add_log("─" * 44, "sep")
        add_log(f"🏆 {t['name']} 플레이오프 결과", "event")
        for _line in po_logs:
            add_log(_line, "event")

    # [버그수정] PO 승자만 넘기면 _save_qual_results의 DELETE가
    # 기존 직행팀을 지워버린다. 직행팀을 미리 읽어 PO 승자와 합쳐서
    # 전체를 한 번에 저장한다.
    target_year = t["year"]
    target_kind = "world" if t["kind"] == "wc_qual" else "continent"
    if t["kind"] == "oly_qual":   # [2026-10] U-23 올림픽 예선 → 같은 해 올림픽 본선
        target_kind = "olympic"
    # [2026-10 4단계] 네이션스 예선은 _save_qual_results와 같은 키(다음 해, kind='nations')로
    # 저장돼 있다 — 같은 키로 직행팀을 읽어야 PO 승자와 합쳐진다(안 그러면 직행팀이 지워짐).
    if _is_nations_qual_t(t):
        target_year = t["year"] + 1
        target_kind = "nations"
    conn_pre = get_conn()
    existing_rows = [dict(r) for r in conn_pre.execute(
        "SELECT country, flag, grade, ovr FROM qual_results"
        " WHERE target_year=? AND kind=? AND continent=?",
        (target_year, target_kind, continent)).fetchall()]
    conn_pre.close()
    existing_names = {r["country"] for r in existing_rows}
    # 직행팀 dict를 _save_qual_results 형식에 맞게 변환
    direct_teams = [{"country": r["country"], "flag": r["flag"],
                     "grade": r["grade"], "ovr": r["ovr"]} for r in existing_rows]
    # po_winners 값만큼만 PO 승자 반영 (유럽: 4팀 PO → 승자 2팀이지만 po_winners=1)
    # [2026-09 일반화] 2단계 체제(북미/아시아/아프리카)에서 PO가 생겼다면
    # 그 설정은 qual_cfg["stage2"] 안에 있다 — 지금 확정된 설계에서는
    # 전부 po_teams=0(PO 자체가 없음)이라 실제로는 안 타는 분기지만,
    # 나중에 stage2에도 PO를 추가할 경우를 대비해 안전하게 both를 본다.
    # [2026-10 4단계] 대륙컵 예선(cont_qual — 네이션스·유로)은 EURO_QUAL 설정을 본다
    # (예전엔 월드컵 예선 표를 봐서 "아메리카" 키가 없어 PO 승자 전원으로 폴백했다 —
    # 아메리카 PO 승자 수가 설정값과 같아 결과는 같았지만, 설정을 따르게 바로잡는다).
    qual_cfg = (EURO_QUAL.get(continent, {}) if t["kind"] == "cont_qual"
                else _wc_qual_cfg(t, continent))
    po_cfg = qual_cfg.get("stage2") or qual_cfg
    po_winners_n = po_cfg.get("po_winners", len(winners))
    po_new = [w for w in winners if w["country"] not in existing_names][:po_winners_n]
    all_qualified = direct_teams + po_new
    _save_qual_results(t, continent, all_qualified)


def _save_qual_results(t, continent, qualified_list, set_done=True):
    """통과국 목록을 qual_results에 저장 + 내 성적 기록.

    set_done=False: status를 'done'으로 갱신하지 않는다.
    PO 체제(유럽/아시아/아프리카 32팀)에서 직행팀 먼저 저장 시 사용.
    PO 완료(_finalize_qual_po) 시에는 True(기본값)로 호출해 'done' 처리.

    [버그 수정] set_done=False 경로는 지금까지 그냥 INSERT만 해서, 어떤
    이유로든 _finalize_qual()이 같은 (target_year, continent)에 대해
    두 번 이상 불리면(예: 주차 진행 로직이 같은 주차를 다시 처리하는
    경우) 직행팀이 그대로 중복 저장됐다 — 유럽만 direct>0이면서 동시에
    po_teams>0인 유일한 대륙이라 이 경로를 타서, 유독 유럽 예선 통과국
    목록에서만 같은 나라가 2~3개씩 중복으로 보이는 원인이었다(다른
    대륙은 set_done=True만 쓰거나 이 중간 저장 자체를 안 타서 매번
    DELETE 후 재삽입되니 중복이 안 생겼음). 이제 set_done 여부와 무관하게
    country 단위로 먼저 지우고 넣어서, 같은 목록으로 몇 번을 다시
    호출해도 항상 국가당 한 줄만 남는다(멱등).
    """
    from game_engine import add_log, get_player

    t = _refresh_my_status(t)   # [2026-10] 예선 도중 부상 소집 해제가 있었을 수 있다
    tid = t["id"]
    target_year = t["year"]
    # [2026-09] 골드컵 예선 폐지 이후 cont_qual은 유럽 전용이라 항상
    # 'continent'다 — 옛 세이브에 남아있는 북미 cont_qual이 혹시라도 이
    # 경로를 마저 타는 경우에만 예전처럼 지역컵 티어로 저장한다(그 결과를
    # 읽던 _qualify_region의 북미 분기는 이미 폐지됐으므로 실제로 쓰이진
    # 않지만, 옛 데이터를 대륙컵 티어로 잘못 섞어 넣지는 않게 유지).
    target_kind = ("world" if t["kind"] == "wc_qual"
                   else "olympic" if t["kind"] == "oly_qual"   # [2026-10] U-23 올림픽
                   else "region" if continent == "북미"
                   else "continent")
    # [2026-10 4단계] 네이션스 예선(짝수 해) → 다음 해(홀수 해) 네이션스 본선용. 유로 예선
    # 통과국(kind='continent', 같은 해)과 섞이지 않게 kind='nations'로 따로 저장한다.
    if _is_nations_qual_t(t):
        target_year = t["year"] + 1
        target_kind = "nations"
    qualified_names = {q["country"] for q in qualified_list}

    conn = get_conn(); c = conn.cursor()
    if set_done:
        # 최종 저장(PO 완료 or 직행 전원 확정): 기존 행 전부 지우고 새로 씀
        c.execute("DELETE FROM qual_results WHERE target_year=? AND kind=? AND continent=?",
                  (target_year, target_kind, continent))
    # set_done=True(최종): DELETE 후 qualified_list 전체를 새로 저장.
    # set_done=False(직행팀 중간 저장): _finalize_qual_po가 나중에
    #   직행팀+PO승자를 합쳐 set_done=True로 한 번에 덮어씀.
    for q in qualified_list:
        # [2026-07 신설, 이후 2026-09 갱신] 예선 통과국(최종 32~48개국
        # 정도의 소규모 목록) 확정 시점에 실제 스쿼드 기준 OVR을 다시
        # 계산해 qual_results에 저장한다 — _nat_team_ovr가 이제 항상
        # 실제 스쿼드를 먼저 시도하므로(캐시 적용) 이 재계산은 사실상
        # 그룹 편성 시점 값과 같아야 정상이지만, 그 사이 스쿼드가 조금이라도
        # 바뀌었을 가능성에 대비해 그대로 유지한다.
        # [2026-10] 올림픽은 성인 대표팀 공식값이 아니라 U-23 명단 전력(예선 엔트리 값) 그대로
        # — 본선 직전에 명단을 다시 뽑으며 다시 계산한다(성인 공식값·난수 불사용).
        _accurate_ovr = (q.get("ovr", 0) if t["kind"] == "oly_qual" else
                         _nat_team_ovr(q.get("grade", "F"), q["country"], continent, year=target_year))
        # DELETE로 이미 저장돼 있으면(재호출로 인한 중복 삽입
        # 방지) 먼저 지운 뒤 다시 넣는다 — set_done=False라 위에서 전체
        # DELETE를 안 했어도 국가 단위로는 항상 유일하게 유지된다.
        c.execute("""DELETE FROM qual_results
                     WHERE target_year=? AND kind=? AND continent=? AND country=?""",
                  (target_year, target_kind, continent, q["country"]))
        c.execute("""INSERT INTO qual_results
                     (target_year, kind, continent, country, flag, grade, ovr)
                     VALUES(?,?,?,?,?,?,?)""",
                  (target_year, target_kind, continent,
                   q["country"], q.get("flag",""), q.get("grade","F"), _accurate_ovr))
    if set_done:
        c.execute("UPDATE intl_tournaments SET status='done' WHERE id=?", (tid,))
    conn.commit(); conn.close()

    # 내 나라 성적 기록
    p = get_player()
    my_nat = _my_nat(t, p) if p else ""
    if my_nat and t["my_selected"] == 1:
        passed = my_nat in qualified_names
        result = "예선 통과" if passed else "예선 탈락"
        conn = get_conn()
        conn.execute("UPDATE intl_tournaments SET my_result=? WHERE id=?", (result, tid))
        agg = conn.execute(
            """SELECT COUNT(*) caps, COALESCE(SUM(my_goals),0) g,
                      COALESCE(SUM(my_assists),0) a, COALESCE(AVG(my_rating),0) r
               FROM intl_matches WHERE tournament_id=? AND my_played=1""", (tid,)).fetchone()
        conn.execute("""INSERT INTO intl_history(year, competition, team_name, result,
                                                 goals, assists, caps, rating)
                        VALUES(?,?,?,?,?,?,?,?)""",
                     (t["year"], t["name"], my_nat, result,
                      agg["g"], agg["a"], agg["caps"], round(agg["r"], 2)))
        conn.commit(); conn.close()
        _save_trophy(t["year"], my_nat, t["name"], result)
        icon = "✅" if passed else "❌"
        add_log("─" * 44, "sep")
        add_log(f"{icon} {t['name']} 결과: {my_nat} {result}", "event")
        if passed:
            add_log(f"   → {target_year}년 "
                    f"{'U-23 올림픽' if t['kind'] == 'oly_qual' else '월드컵'} 본선 진출!", "event")
        elif t["kind"] != "oly_qual":   # [2026-10] 올림픽 예선 탈락은 월드컵 pledge와 무관
            # [버그수정] 예선 탈락 시 pledge 초기화
            # qual_pledged_nat가 살아있으면 다음 해 본선 _create_one_tournament에서
            # pledged 경로로 진입해 오동작할 수 있음
            try:
                from game_engine import update_player as _upd_pledged
                _upd_pledged(qual_pledged_nat="")
            except Exception:
                pass
    elif (t.get("my_result") or "") not in (INTL_INJURY_RELEASE_RESULT, INTL_INJURY_EXCLUDE_RESULT):
        conn = get_conn()
        conn.execute("UPDATE intl_tournaments SET my_result=? WHERE id=?", ("예선 미참가", tid))
        conn.commit(); conn.close()

    # 각 대륙 예선 완료 시 무조건 진출국 목록 출력
    if set_done:
        add_log("─" * 44, "sep")
        _qn2 = t['name'] if str(t['name']).endswith("예선") else f"{t['name']} 예선"
        add_log(f"🌐 {_qn2} 완료 — {len(qualified_list)}개국 본선 진출", "event")
        for _q in qualified_list:
            add_log(f"   ✈️  {_q.get('flag','')} {_q['country']}", "event")


def get_group_standings(tid, grp):
    """조 순위 계산: 승점 → 득실 → 다득점 → 팀 전력."""
    conn = get_conn()
    entries = [dict(r) for r in conn.execute(
        "SELECT * FROM intl_entries WHERE tournament_id=? AND grp=?",
        (tid, grp)).fetchall()]
    matches = [dict(r) for r in conn.execute(
        """SELECT * FROM intl_matches WHERE tournament_id=? AND grp=?
           AND stage='group' AND home_score>=0""", (tid, grp)).fetchall()]
    conn.close()

    tbl = {e["country"]: {"country": e["country"], "flag": e["flag"], "ovr": e["ovr"],
                          "p": 0, "w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0, "pts": 0}
           for e in entries}
    for m in matches:
        h, a = tbl.get(m["home"]), tbl.get(m["away"])
        if not h or not a:
            continue
        hs, as_ = m["home_score"], m["away_score"]
        h["p"] += 1; a["p"] += 1
        h["gf"] += hs; h["ga"] += as_
        a["gf"] += as_; a["ga"] += hs
        if hs > as_:
            h["w"] += 1; h["pts"] += 3; a["l"] += 1
        elif hs < as_:
            a["w"] += 1; a["pts"] += 3; h["l"] += 1
        else:
            h["d"] += 1; a["d"] += 1; h["pts"] += 1; a["pts"] += 1
    rows = list(tbl.values())
    rows.sort(key=lambda r: (r["pts"], r["gf"] - r["ga"], r["gf"], r["ovr"]), reverse=True)
    return rows


def _pair_avoiding_same_group(strong, weak):
    """[버그 수정] strong/weak: [(조라벨, 값), ...] 리스트. 순서대로 그냥
    짝지으면(예전 방식) 3위 진출팀 배정 순서에 따라 같은 조 1위와 3위가
    바로 다음 라운드에서 다시 만나는 경우가 실제로 자주 생겼다(강한 조가
    1·3위를 같이 배출하면 거의 확정적으로 발생 — 실측 확인됨). 실제
    대회는 이런 조 충돌을 드로우 규칙으로 원천 차단하므로, 여기서도 같은
    조 라벨끼리는 절대 페어링되지 않도록 순서를 유지하며 건너뛴다."""
    weak = list(weak)
    pairs = []
    for sg, s in strong:
        idx = next((i for i, (wg, _w) in enumerate(weak) if wg != sg), None)
        if idx is None:
            idx = 0 if weak else None  # 정말 다 같은 조뿐이면(극단적 예외) 어쩔 수 없이 배정
        if idx is not None:
            _wg, w = weak.pop(idx)
            pairs.append((s, w))
    # 남은 weak끼리 페어링할 때도 같은 조 충돌 회피
    leftover = list(weak)
    while len(leftover) >= 2:
        g0, v0 = leftover.pop(0)
        idx = next((i for i, (g, _v) in enumerate(leftover) if g != g0), None)
        if idx is None:
            idx = 0 if leftover else None
        if idx is not None:
            _g1, v1 = leftover.pop(idx)
            pairs.append((v0, v1))
    return pairs


def _finalize_groups(t, next_stage, next_week):
    """조별리그 종료 → 진출국 확정, 다음 라운드 대진 생성.
    - 월드컵 32개국(8조): 각 조 1·2위 = 16팀 → R16
    - 월드컵 48개국(12조): 각 조 1·2위(24팀) + 3위 중 상위 8팀 = 32팀 → R32
    - 대륙컵(6조): 각 조 1·2위(12팀) + 3위 중 상위 4팀 = 16팀 → R16
    """
    from game_engine import add_log, get_player
    from constants import WC_BEST_THIRDS_BIG
    tid = t["id"]
    is_wc = (t["kind"] in ("world", "olympic"))   # [2026-10] 올림픽 본선 = 월드컵 32팀 형식
    is_region = (t["kind"] == "region")
    is_big = t["kind"] == "world" and wc_tier(t["year"]) >= 48   # 48개국 이상(48/64) 시대

    # [2026-07 최적화, 신민용 리포트: "국제대회 주간(47~51주)에 렉이 심하다"]
    # 원래 get_group_standings(tid, g)를 조 라벨마다 따로 호출했는데, 그
    # 함수 자체가 매번 새 커넥션을 열고 entries/matches 쿼리를 2번씩
    # 날렸다 — 조 6~12개 × 대회 최대 5개(월드컵+대륙컵 4개가 겹치는 해)가
    # 동시에 이 함수를 타는 주간에는 쿼리가 수십~백 건까지 쌓였다. 이
    # 대회의 전체 조(entries+group stage matches)를 딱 2번의 쿼리로 한
    # 번에 가져와서 파이썬에서 조별로 나누는 방식으로 바꾼다.
    conn0 = get_conn()
    _all_entries = [dict(r) for r in conn0.execute(
        "SELECT * FROM intl_entries WHERE tournament_id=?", (tid,)).fetchall()]
    _all_matches = [dict(r) for r in conn0.execute(
        """SELECT * FROM intl_matches WHERE tournament_id=?
           AND stage='group' AND home_score>=0""", (tid,)).fetchall()]
    conn0.close()

    # [2026-08 신설] region은 조 개수가 저장돼 있지 않으므로(대회마다
    # 나라 수가 달라서 규모 자체가 다름) 실제 참가국 수로 그때그때
    # regional_cup_format()을 다시 돌려 n_groups/best_thirds를 구한다 —
    # 조 편성 때 쓴 것과 완전히 같은 함수라 값도 항상 일치한다.
    if is_wc:
        _wtier = wc_tier(t["year"]) if t["kind"] == "world" else 32
        n_groups = WC_GROUPS_BY_TIER[_wtier]
        n_best = WC_BEST_THIRDS_BY_TIER[_wtier]
    elif is_region:
        from constants import regional_cup_format
        _fmt = regional_cup_format(len(_all_entries))
        n_groups = _fmt["n_groups"]
        n_best = _fmt["best_thirds"]
    elif t["kind"] == "power_eval":
        # [2026-09 신설] 랭킹 평가전 — 밴드당 항상 정확히 4조×4팀=16개국,
        # 각 조 1·2위(8팀)만 8강 진출(3위 구제 없음 — 8팀이면 딱 맞아
        # 굳이 필요 없음). 나머지 밴드(power_eval_extra, 16개국 미만)는
        # 애초에 KO 없이 group만 쓰므로 이 분기를 안 탄다(그쪽은
        # _process_one_tournament_week가 group 종료 시 바로 done 처리).
        n_groups = 4
        n_best = 0
    else:
        n_groups = CONT_GROUPS
        n_best = CONT_BEST_THIRDS
    labels = _GROUP_LABELS[:n_groups]

    _entries_by_grp: dict = {}
    for e in _all_entries:
        _entries_by_grp.setdefault(e["grp"], []).append(e)
    _matches_by_grp: dict = {}
    for m in _all_matches:
        _matches_by_grp.setdefault(m["grp"], []).append(m)

    def _standings_for(entries, matches):
        tbl = {e["country"]: {"country": e["country"], "flag": e["flag"], "ovr": e["ovr"],
                              "p": 0, "w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0, "pts": 0}
               for e in entries}
        for m in matches:
            h, a = tbl.get(m["home"]), tbl.get(m["away"])
            if not h or not a:
                continue
            hs, as_ = m["home_score"], m["away_score"]
            h["p"] += 1; a["p"] += 1
            h["gf"] += hs; h["ga"] += as_
            a["gf"] += as_; a["ga"] += hs
            if hs > as_:
                h["w"] += 1; h["pts"] += 3; a["l"] += 1
            elif hs < as_:
                a["w"] += 1; a["pts"] += 3; h["l"] += 1
            else:
                h["d"] += 1; a["d"] += 1; h["pts"] += 1; a["pts"] += 1
        rows = list(tbl.values())
        rows.sort(key=lambda r: (r["pts"], r["gf"] - r["ga"], r["gf"], r["ovr"]), reverse=True)
        return rows

    firsts, seconds = {}, {}
    thirds = []      # (조라벨, row) — best-3rd 후보
    eliminated = []
    for g in labels:
        rows = _standings_for(_entries_by_grp.get(g, []), _matches_by_grp.get(g, []))
        if len(rows) < 2:
            continue
        firsts[g]  = rows[0]["country"]
        seconds[g] = rows[1]["country"]
        if is_wc and not is_big:
            # 32개국 월드컵: 3위 이하 전부 탈락
            eliminated.extend(r["country"] for r in rows[2:])
        else:
            # 48개국 월드컵 / 대륙컵: 3위는 best-3rd 경쟁, 4위는 탈락
            if len(rows) >= 3:
                thirds.append((g, rows[2]))
            eliminated.extend(r["country"] for r in rows[3:])

    # 3위 팀 진출 처리 (48개국 월드컵 & 대륙컵 & 지역컵 공통, n_best는 위에서 이미 결정됨)
    # [2026-11 버그수정, 신민용 리포트: "랭킹 평가전 조별리그에서 탈락했는데
    # 메인 화면에 4강 (미정)이 뜬다"] 예전엔 `if n_best > 0 and thirds:` 안에서만
    # 3위를 탈락 처리했다 — 3위 구제가 없는 형식(n_best == 0: 랭킹 평가전,
    # 64개국 월드컵, best_thirds=0인 지역컵)은 이 블록을 통째로 건너뛰어서
    # 3위 팀이 alive=1로 남았다. 그 결과 (1) get_my_pending_stage가 내 국가를
    # 아직 살아있다고 보고 4강·결승 placeholder를 "미정"으로 띄웠고,
    # (2) _record_my_exit("조별리그 탈락")도 안 불려 이 대회 성적이 기록되지
    # 않았다. n_best가 0이어도 3위 전원을 탈락시키도록 조건에서 n_best를 뺀다
    # (n_best == 0이면 adv가 빈 리스트라 thirds 전부가 탈락 쪽으로 간다).
    best_thirds = []
    if thirds:
        thirds.sort(key=lambda gr: (gr[1]["pts"], gr[1]["gf"] - gr[1]["ga"],
                                    gr[1]["gf"], gr[1]["ovr"]), reverse=True)
        adv = thirds[:n_best]
        best_thirds = [(g, r["country"]) for g, r in adv]
        eliminated.extend(r["country"] for _, r in thirds[n_best:])

    conn = get_conn()
    c = conn.cursor()
    if eliminated:
        c.executemany("UPDATE intl_entries SET alive=0 WHERE tournament_id=? AND country=?",
                      [(tid, nat_e) for nat_e in eliminated])

    # ── 다음 라운드 대진 생성 ──
    if is_wc and not is_big:
        # 32개국: 1A-2B, 1C-2D, … / 1B-2A, 1D-2C, … → 16강
        # [버그수정] firsts/seconds에 없는 조 라벨 접근 시 KeyError 방지
        pairs = []
        for i in range(0, n_groups - 1, 2):
            if i + 1 >= len(labels): break
            g1, g2 = labels[i], labels[i + 1]
            if g1 not in firsts or g2 not in seconds: continue
            pairs.append((firsts[g1], seconds[g2]))
        for i in range(0, n_groups - 1, 2):
            if i + 1 >= len(labels): break
            g1, g2 = labels[i], labels[i + 1]
            if g2 not in firsts or g1 not in seconds: continue
            pairs.append((firsts[g2], seconds[g1]))

    elif is_big:
        # 48개국: 조 1·2위(24팀) + 3위 8팀 = 32팀 → 32강
        # [버그 수정] 같은 조 1위·3위(또는 1위·2위)가 32강에서 바로 다시
        # 만나지 않도록 _pair_avoiding_same_group으로 조 충돌을 회피한다.
        strong = [(g, firsts[g]) for g in labels if g in firsts]
        weak = list(best_thirds) + [(g, seconds[g]) for g in labels if g in seconds]
        pairs = _pair_avoiding_same_group(strong, weak)

    else:
        # 대륙컵 24개국: 1위6 + 2위6 + 3위4 = 16팀 → 16강
        # [버그 수정] 위와 동일하게 같은 조 충돌 회피.
        strong = [(g, firsts[g]) for g in labels if g in firsts]
        weak = list(best_thirds) + [(g, seconds[g]) for g in labels if g in seconds]
        pairs = _pair_avoiding_same_group(strong, weak)

    p = get_player()
    nat = _my_nat(t, p)
    # [2026-07 재설계] day는 더 이상 여기서 재계산하지 않는다 — 대회
    # 생성 시점에 _precreate_ko_shell이 이미 이 스테이지의 모든 슬롯에
    # 정확한 day/week를 배정해뒀다(그때와 완전히 같은 규칙이라 값도
    # 항상 일치한다). 여기서는 그 placeholder에 실제 진출국 이름만
    # slot 번호로 매칭해 채워 넣는다 — "경기 자체는 미리 존재하고
    # 참가팀만 나중에 확정된다"는 설계(신민용 제안).
    fills = {}
    for slot, (home, away) in enumerate(pairs):
        is_my = 1 if nat in (home, away) else 0
        fills[slot] = (home, away, is_my)
    _fill_ko_shell(conn, c, tid, next_stage, fills)
    c.execute("UPDATE intl_tournaments SET status='ko' WHERE id=?", (tid,))
    conn.commit()
    conn.close()

    add_log(f"{_comp_icon(t)} {t['name']} 조별리그 종료 → {STAGE_KO[next_stage]} 진출국 확정",
            "event")
    # 내 국가가 조별 탈락했으면 결과 확정
    if nat and nat in eliminated:
        _record_my_exit(t, "조별리그 탈락")


def _advance_knockout(t, cur_stage, next_stage, next_week):
    """현재 KO 라운드(cur_stage) 종료 → 패자 탈락, 다음 라운드 생성.

    [2026-07 재설계] 예전엔 week=?로 현재 라운드 경기를 찾았는데, 압축된
    day 기반 일정 때문에 한 라운드가 여러 주에 걸칠 수 있어서(예: 8강이
    47~48주 두 주에 걸침) week 하나만 보면 그 라운드의 절반을 놓친다.
    stage 이름으로 조회하면 몇 주에 걸치든 항상 그 라운드 전체를 정확히
    찾는다."""
    from game_engine import add_log, get_player
    tid = t["id"]
    conn = get_conn()
    cur = [dict(r) for r in conn.execute(
        """SELECT * FROM intl_matches WHERE tournament_id=? AND stage=?
           ORDER BY slot""", (tid, cur_stage)).fetchall()]
    conn.close()
    if not cur:
        return

    p = get_player()
    nat = _my_nat(t, p)
    cur_stage_ko = STAGE_KO.get(cur[0]["stage"], "")

    winners = []
    is_sf = cur and cur[0]["stage"] == "SF"

    conn = get_conn()
    c = conn.cursor()
    for m in cur:
        w = _winner_of(m)
        loser = m["away"] if w == m["home"] else m["home"]
        winners.append((m["slot"], w))
        # SF 패자는 3/4위전을 뛰므로 alive=0으로 즉시 탈락 처리하지 않는다.
        # (탈락은 _finish_tournament에서 4위 확정 후 처리)
        if not is_sf:
            c.execute("UPDATE intl_entries SET alive=0 WHERE tournament_id=? AND country=?",
                      (tid, loser))
        if nat and loser == nat and not is_sf:
            conn.commit()
            conn.close()
            _record_my_exit(t, cur_stage_ko)
            conn = get_conn()
            c = conn.cursor()

    # 4강(SF) 종료 시: 패자 2팀으로 3/4위전(TP) 생성 (결승과 같은 주차)
    losers = []
    if is_sf:
        for m in cur:
            w = _winner_of(m)
            loser = m["away"] if w == m["home"] else m["home"]
            losers.append(loser)

    # [2026-07 재설계] day는 더 이상 여기서 재계산하지 않는다 — 대회
    # 생성 시점에 _precreate_ko_shell이 next_stage/TP 슬롯의 day/week를
    # 이미 정확히 배정해뒀다. 여기서는 승자 이름만 slot 번호로 매칭해
    # placeholder를 채운다("경기는 미리 존재, 참가팀만 나중에 확정").
    winners.sort()
    _next_pairs = []
    for slot in range(0, len(winners), 2):
        if slot + 1 >= len(winners):
            break
        _next_pairs.append((winners[slot][1], winners[slot + 1][1]))

    fills = {}
    for idx, (home, away) in enumerate(_next_pairs):
        is_my = 1 if nat in (home, away) else 0
        fills[idx] = (home, away, is_my)
    _fill_ko_shell(conn, c, tid, next_stage, fills)

    # 3/4위전: SF 패자 2팀 — TP placeholder(slot=999)를 채운다.
    if len(losers) == 2:
        tp_home, tp_away = losers[0], losers[1]
        is_my_tp = 1 if nat in (tp_home, tp_away) else 0
        _fill_ko_shell(conn, c, tid, "TP", {999: (tp_home, tp_away, is_my_tp)})
        add_log(f"🥉 {t['name']} 3/4위전 대진: {tp_home} vs {tp_away}", "event")

    conn.commit()
    conn.close()
    add_log(f"{_comp_icon(t)} {t['name']} {cur_stage_ko} 종료 → {STAGE_KO[next_stage]} 대진 확정", "event")


def _intl_country_stage_weights(tid):
    """월드컵/대륙컵 참가국별 '진출 라운드 가중치' — champions_engine.
    _cl_team_stage_weights와 동일한 설계(신민용 확정: "대회 MVP/베스트11에
    팀(국가) 성적을 반영하자"). intl_matches는 팀 ID 대신 국가명(country
    TEXT)으로 식별한다. 조별리그만=0.70, 32강=0.75, 16강=0.80, 8강=0.90,
    4강(3/4위전 포함)=0.96, 준우승=0.99, 우승=1.00."""
    conn = get_conn()
    t = conn.execute("SELECT winner FROM intl_tournaments WHERE id=?", (tid,)).fetchone()
    winner_nat = t["winner"] if t else ""
    _ORDER = {"R32": 0, "R16": 1, "QF": 2, "SF": 3}
    _TIER_W = {0: 0.75, 1: 0.80, 2: 0.90, 3: 0.96}
    furthest = {}
    runner_up_nat = None
    for m in conn.execute(
            "SELECT stage, home, away FROM intl_matches "
            "WHERE tournament_id=? AND stage IN ('R32','R16','QF','SF','F','TP') "
            "AND home_score>=0", (tid,)).fetchall():
        stg = m["stage"]
        if stg == "F":
            loser = m["away"] if m["home"] == winner_nat else m["home"]
            runner_up_nat = loser
            continue
        if stg == "TP":
            for nat in (m["home"], m["away"]):
                furthest[nat] = max(furthest.get(nat, -1), _ORDER["SF"])
            continue
        if stg not in _ORDER:
            continue
        idx = _ORDER[stg]
        for nat in (m["home"], m["away"]):
            furthest[nat] = max(furthest.get(nat, -1), idx)
    conn.close()

    def _weight(country):
        if country == winner_nat:
            return 1.00
        if country == runner_up_nat:
            return 0.99
        return _TIER_W.get(furthest.get(country, -1), 0.70)
    return _weight


def _award_intl_awards(t):
    """[2026-07 확장, 신민용 확정] 월드컵 골든볼/골든부트/베스트11/영플레이어상,
    대륙컵 MVP/득점왕/베스트11/영플레이어상 + 골든글러브. 이제 ai_players.
    nationality로 실제 각국 선수를 조회할 수 있으므로, champions_engine.
    _award_cl_awards와 동일 패턴으로 실제 선수 기반 AI 경쟁 풀을 구성한다.
    내가 조기 탈락해도(4강 못 가도) 대회 전체 기준으로 별개 판정.
    [2026-07 추가 확장, 설계문서 v2 반영] 결승·준결승 빅게임 보너스(가산,
    상한 있음), 골든글러브 세이브율·평균실점 품질 게이트, 그리고 "월드컵/
    대륙컵 영플레이어상은 사실상 평생 한 번"을 실제로 강제하는 로직을
    추가한다(과거에 같은 대회 성격으로 이미 영플레이어상을 받았으면 후보
    제외 — 나이 조건만으로는 극단적으로 어린 나이에 데뷔한 경우 두 번
    받는 게 이론적으로 가능했음)."""
    from game_engine import (get_player, add_log, _evaluate_extra_awards,
                             _cap_additive_bonus, _gk_quality_ok, GK_POS)
    tid = t["id"]
    is_wc = (t["kind"] == "world")
    conn = get_conn()
    my_row = conn.execute(
        """SELECT COUNT(*) n, COALESCE(SUM(my_goals),0) g, COALESCE(SUM(my_assists),0) a,
                  COALESCE(AVG(my_rating),0) r, COALESCE(SUM(my_saves),0) sv,
                  COALESCE(SUM(my_conceded),0) gc
           FROM intl_matches WHERE tournament_id=? AND my_played=1""", (tid,)).fetchone()
    if not my_row or my_row["n"] == 0:
        conn.close()
        return
    n_games = max(1, my_row["n"])
    p = get_player()
    my_pos = p.get("position", "ST") if p else "ST"
    my_ovr = p.get("ovr", 60) if p else 60
    my_age = p.get("age", 25) if p else 25
    my_nat = _my_nat(t, p)
    my_cs = conn.execute(
        """SELECT COUNT(*) c FROM intl_matches WHERE tournament_id=? AND my_played=1
           AND ((home=? AND away_score=0) OR (away=? AND home_score=0))""",
        (tid, my_nat, my_nat)).fetchone()["c"]

    pool = [{"position": my_pos, "goals": my_row["g"], "assists": my_row["a"], "rating": my_row["r"],
             "ovr": my_ovr, "cs": my_cs, "age": my_age, "is_mine": True, "country": my_nat,
             "matches": n_games}]

    # [2026-09 재설계, 신민용 요청: "월드컵 등 대회 상도 이젠 수치가 있으니
    # 그거에 맞춰서 짜자"] AI 후보를 즉석 추정(_estimate_ai_season, team_avg/
    # league_avg를 85/85로 근사)하던 것 대신, _finish_tournament가 방금
    # 저장해둔 intl_squad(rating/goals/assists/clean_sheets)를 그대로 읽는다
    # — 이 대회를 나중에 "선수 검색"에서 조회했을 때 보이는 값과 완전히
    # 같은 숫자로 시상 판정된다(리그 개인수상과 동일 원리).
    entries = conn.execute(
        "SELECT country FROM intl_entries WHERE tournament_id=?", (tid,)).fetchall()
    for e in entries:
        if e["country"] == my_nat:
            continue
        rows = conn.execute(
            """SELECT ap.position AS position, ap.age AS age, ap.ovr AS ovr,
                      s.rating AS rating, s.goals AS goals, s.assists AS assists, s.clean_sheets AS cs,
                      s.appearances AS matches
               FROM intl_squad s JOIN ai_players ap ON ap.id = s.player_id
               WHERE s.tournament_id=? AND s.country=? AND s.appearances > 0""",
            (tid, e["country"])).fetchall()
        for r in rows:
            pool.append({"position": r["position"], "goals": r["goals"] or 0, "assists": r["assists"] or 0,
                        "rating": r["rating"] or 0, "ovr": r["ovr"], "cs": r["cs"] or 0,
                        "age": r["age"] or 25, "is_mine": False, "country": e["country"],
                        "matches": r["matches"] or 0})

    # [2026-07 신설] 국가 진출 라운드 가중치 — 골든볼(MVP)/베스트11/영플레이어에만 적용
    _stage_w = _intl_country_stage_weights(tid)
    # [2026-09 재설계, 신민용 확정: "MVP는 평점 1등이 받으면 되는거 아니야?"]
    # 포지션별 가중 공식(_position_award_score) 대신 순수 평점을 기본점수로.
    my_base_score = my_row["r"]
    my_score = my_base_score * _stage_w(my_nat)

    # [2026-07 신설] 빅게임 보너스 — 결승/준결승/3·4위전 경기의 실제 기록만
    # 따로 계산해 가산(고정 숫자 아님, 상한은 기준 점수의 10%). champions_engine.
    # _award_cl_awards와 동일한 설계. [2026-09] 기본점수가 순수 평점으로
    # 바뀌어도 이 보너스 자체(빅게임 평점+골+도움 가산)는 그대로 유지 —
    # 성격이 다른 별도 보정 장치라 이번 재설계 대상이 아님.
    _bg = conn.execute(
        """SELECT COUNT(*) n, COALESCE(AVG(my_rating),0) r, COALESCE(SUM(my_goals),0) g,
                  COALESCE(SUM(my_assists),0) a
           FROM intl_matches WHERE tournament_id=? AND my_played=1 AND stage IN ('SF','F','TP')""",
        (tid,)).fetchone()
    if _bg and _bg["n"] > 0:
        _raw_bonus = (_bg["r"] - 6.0) * 1.2 + (_bg["g"] + _bg["a"]) * 0.8
        my_score += _cap_additive_bonus(_raw_bonus, my_base_score, cap_ratio=0.10)

    others = [x for x in pool if not x["is_mine"]]
    # [2026-07 확장, 신민용 확정] 골든볼/골든부트를 "내가 1등이냐"만 보던 걸
    # sorted()로 순위 전체를 매겨서 2위(실버)·3위(브론즈)까지 판정한다.
    # 비용은 max()→sorted() 수준이라 거의 없다. 실제로도 월드컵은 골든볼/
    # 실버볼/브론즈볼, 골든부트/실버부트/브론즈부트를 전부 시상한다.
    # [2026-11-13 신민용 확정] 골든부트(득점왕) 동률 순위 = 골 → 도움 → 출전 경기 수가 적은 쪽 → 평점
    # (game_engine._scorer_key(boot=True)와 같은 순서 — 기록실 명단과 내 경력이 같은 사람을 고르게).
    def _boot_key(x):
        return ((x.get("goals") or 0), (x.get("assists") or 0), -(x.get("matches") or 0), (x.get("rating") or 0))
    _ai_scorer_scores = sorted((_boot_key(x) for x in others), reverse=True)
    _ai_mvp_scores = sorted((x["rating"] * _stage_w(x["country"]) for x in others), reverse=True)

    # [2026-09 통일] 순위 계산은 game_engine._rank_among_ai(도메스틱 베스트11
    # top-K 판정과 공유)를 그대로 쓴다 — 로컬 _my_rank 중복정의 제거.
    from game_engine import _rank_among_ai as _my_rank

    year = t["year"]
    mvp_name = "골든볼" if is_wc else f"{t['name']} MVP"
    boot_name = "골든부트" if is_wc else f"{t['name']} 득점왕"
    glove_name = "골든글러브" if is_wc else f"{t['name']} 골든글러브"
    best11_name = "베스트11" if is_wc else f"{t['name']} 베스트11"
    young_name = "영플레이어상" if is_wc else f"{t['name']} 영플레이어상"
    # 은/동메달용 이름 — 월드컵만 실제 명칭(실버볼 등)이 있고, 대륙컵은
    # 실제로 이런 시상이 없어 "MVP 2위/득점 2위" 식으로 이름 붙인다.
    mvp2_name = "실버볼" if is_wc else f"{t['name']} MVP 2위"
    mvp3_name = "브론즈볼" if is_wc else f"{t['name']} MVP 3위"
    boot2_name = "실버부트" if is_wc else f"{t['name']} 득점 2위"
    boot3_name = "브론즈부트" if is_wc else f"{t['name']} 득점 3위"
    awards = []
    if my_row["g"] > 0:
        _scorer_rank = _my_rank(_boot_key(next(x for x in pool if x.get("is_mine"))), _ai_scorer_scores)
        if _scorer_rank == 1:
            awards.append((boot_name, f"{my_row['g']}골"))
        elif _scorer_rank == 2:
            awards.append((boot2_name, f"{my_row['g']}골"))
        elif _scorer_rank == 3:
            awards.append((boot3_name, f"{my_row['g']}골"))
    _mvp_rank = _my_rank(my_score, _ai_mvp_scores)
    if _mvp_rank == 1:
        awards.append((mvp_name, f"{year} {t['name']}"))
    elif _mvp_rank == 2:
        awards.append((mvp2_name, f"{year} {t['name']}"))
    elif _mvp_rank == 3:
        awards.append((mvp3_name, f"{year} {t['name']}"))
    # [2026-07 신설, 설계문서 v2 반영] 월드컵/대륙컵 영플레이어상은 4년 주기
    # 대회 특성상 실제로는 사실상 평생 한 번인데, 나이 조건(<=21)만으로는
    # 아주 어린 나이에 데뷔한 극소수 케이스가 두 번 받는 게 이론상 가능했다.
    # 과거에 같은 대회 성격(월드컵이면 월드컵끼리, 대륙컵이면 이 대회 이름
    # 그대로)으로 이미 영플레이어상을 받은 적이 있으면 이번엔 후보에서 제외한다.
    _already_won_young = conn.execute(
        "SELECT 1 FROM awards WHERE is_mine=1 AND award_type=? AND year<?",
        (young_name, year)).fetchone() is not None
    # [2026-10 신민용 확정: "내 선수 수상 판정을 명단 기준으로 통일"] 월드컵·대륙컵·지역컵의 내
    # 베스트 11은 여기서 정하지 않는다 — 시즌 종료 때 세계기록실 명단을 만들면서 내가 들었으면
    # 같은 이름으로 경력에 넣는다(game_engine._compute_intl_individual_awards). 시즌 중 은퇴면
    # finalize_season_for_retire가 같은 규칙으로 그때 정한다. 그 밖의 대회 종류는 예전 판정 그대로.
    from game_engine import _MY_XI_FROM_LIST_INTL_KINDS
    for label in _evaluate_extra_awards(pool, my_pos, my_age,
                                         weight_fn=lambda x: _stage_w(x["country"]),
                                         include_best11=t["kind"] not in _MY_XI_FROM_LIST_INTL_KINDS):
        if label == "베스트11":
            awards.append((best11_name, f"{year} {t['name']} {label}"))
        elif not _already_won_young:
            awards.append((young_name, f"{year} {t['name']} {label}"))
    # [2026-11-29 신민용 확정] 월드컵·대륙컵·지역컵의 골든글러브는 시즌 종료 세계기록실 명단(v3.2, golden_glove.py)으로
    # 정한다(game_engine._my_intl_list_awards, 시즌 중 은퇴는 _settle_my_intl_best11_early) — 여기 클린시트 최다 즉석
    # 판정은 그 밖의 대회 종류에서만 쓴다.
    if (t["kind"] not in _MY_XI_FROM_LIST_INTL_KINDS and my_pos in GK_POS and my_cs >= 2
            and _gk_quality_ok(my_row["sv"], my_row["gc"], n_games, n_games, min_play_ratio=0.0)):
        gk_group = [x for x in pool if x["position"] in GK_POS]
        best_gk = max(gk_group, key=lambda x: x["cs"]) if gk_group else None
        if best_gk and best_gk["is_mine"]:
            awards.append((glove_name, f"{my_cs} 클린시트"))

    # [2026-11 신민용 확정: "내 선수 경력 수상을 세계 기록실 명단과 통일"] 월드컵·대륙컵·지역컵의 MVP(골든·
    # 실버·브론즈볼, MVP 2·3위)·영플레이어상은 베스트 11처럼 시즌 종료 때 세계기록실 명단으로 정한다
    # (game_engine._compute_intl_individual_awards → _my_intl_list_awards, 시즌 중 은퇴면
    # _settle_my_intl_best11_early가 같은 규칙으로) — 여기서는 뺀다. 그 밖의 대회 종류는 예전 판정 그대로.
    if t["kind"] in _MY_XI_FROM_LIST_INTL_KINDS:
        _list_kinds = {mvp_name, mvp2_name, mvp3_name, young_name}
        awards = [a for a in awards if a[0] not in _list_kinds]
    for atype, detail in awards:
        add_log(f"🏅 {atype} 수상! ({detail})", "event")
        conn.execute(
            "INSERT INTO awards(year,award_type,league_name,detail,is_mine) VALUES(?,?,?,?,1)",
            (year, atype, t["name"], detail))
    if awards:
        conn.commit()
    conn.close()


def _finish_tournament(t, final_week):
    """결승 + 3/4위전 종료 → 우승국·3위 확정, 내 결과 기록."""
    from game_engine import add_log, get_player
    tid = t["id"]
    conn = get_conn()
    fm = conn.execute(
        """SELECT * FROM intl_matches WHERE tournament_id=? AND stage='F'
           AND home_score>=0""", (tid,)).fetchone()
    tp = conn.execute(
        """SELECT * FROM intl_matches WHERE tournament_id=? AND stage='TP'
           AND home_score>=0""", (tid,)).fetchone()
    conn.close()
    if not fm:
        return
    fm = dict(fm)
    winner  = _winner_of(fm)
    runner  = fm["away"] if winner == fm["home"] else fm["home"]

    # 3/4위전 결과
    third = fourth = None
    if tp:
        tp = dict(tp)
        third  = _winner_of(tp)
        fourth = tp["away"] if third == tp["home"] else tp["home"]

    conn = get_conn()
    conn.execute("UPDATE intl_tournaments SET status='done', winner=? WHERE id=?",
                 (winner, tid))
    conn.execute("UPDATE intl_entries SET alive=0 WHERE tournament_id=? AND country=?",
                 (tid, runner))
    if fourth:
        conn.execute("UPDATE intl_entries SET alive=0 WHERE tournament_id=? AND country=?",
                     (tid, fourth))
    conn.commit()
    conn.close()

    we = _entry(tid, winner)
    add_log(f"🏆 {t['name']} 우승: {we['flag']}{winner}!", "event")
    if third:
        te = _entry(tid, third)
        add_log(f"🥉 {t['name']} 3위: {te['flag']}{third}", "event")

    p = get_player()
    nat = _my_nat(t, p)
    if nat == winner:
        _record_my_exit(t, "우승")
    elif nat == runner:
        _record_my_exit(t, "준우승")
    elif nat == third:
        _record_my_exit(t, "3위")
    elif nat == fourth:
        _record_my_exit(t, "4위")

    # [2026-10 버그수정] 내 선수 병역 면제(한국 대표 최종 명단 + 면제 성적) — 대회가 끝난 즉시
    # 반영해야 12월 마지막 주 오퍼 창에 입대 카드가 안 뜬다. 해당 없으면 아무것도 안 한다.
    try:
        from game_engine import _my_military_check_exemption
        _my_military_check_exemption()
    except Exception:
        pass

    # [2026-09 신설, 신민용 요청: "월드컵 등 대회 상도 이젠 수치가 있으니
    # 그거에 맞춰서 짜자"] 시상 판정보다 먼저 이 대회 하나만 intl_squad에
    # 스냅샷(리그 개인수상이 _end_of_season에서 하는 것과 같은 원리) —
    # _award_intl_awards가 이 저장값을 그대로 읽어쓴다.
    conn2 = get_conn()
    from ai_lifecycle import _snapshot_intl_tournament_ratings
    _snapshot_intl_tournament_ratings(conn2.cursor(), tid)
    conn2.commit()

    # [2026-07 신설] 조기탈락해도 골든볼/골든부트는 별개로 판정
    if _is_oly(t):
        # [2026-10] U-23 올림픽 — 성인 대표팀 감독 평가·시상 없음(올림픽 시상·U-23 감독은
        # 다음 단계). 내 선수 병역 혜택(메달)만 판정한다.
        from competition import olympics as _oly
        _oly.on_finish(t)
        return

    _award_intl_awards(t)

    # [2026-09 신설 — 감독 시스템 ③-d] 대표팀 감독 평가. 여기가 대회
    # 생명주기의 마지막이고(_process_one_tournament_week의 dispatch 끝),
    # status='done'과 winner가 이미 쓰여 있어 국가별 도달 단계를 다 읽을 수
    # 있다. 클럽 감독 시장(_manager_turnover)은 주 52→1 전환에서 도니까
    # 여기서 무직이 된 감독은 같은 해 클럽 시장에 곧바로 후보로 들어간다.
    try:
        from manager import national_manager as _natmgr
        _natmgr.evaluate_national_tournament(tid)
    except Exception as _e:
        add_log(f"[경고] 대표팀 감독 평가 건너뜀({_e})", "sep")


# ─────────────────────────────────────────────
# 내 결과 확정 + 보상
# ─────────────────────────────────────────────

_REWARD = {  # 결과: (명성, 인기, 행복도) ─ 월드컵 기준
    "우승":         (25, 15, 20),
    "준우승":       (15,  8, 10),
    "3위":          (12,  6,  8),
    "4위":          ( 9,  4,  5),
    "4강":          (10,  5,  6),   # 3/4위전 없는 대회(대륙컵 등) 호환
    "8강":          ( 6,  3,  3),
    "16강":         ( 3,  2,  1),
    "32강":         ( 2,  1,  0),   # 48팀 체제 전용 (32팀 체제엔 없는 라운드)
    "조별리그 탈락": ( 1,  0, -2),
}


def _record_my_exit(t, result):
    """내 국가의 최종 성적 확정: 트로피/이력 기록 + 보상 (선발됐을 때만)."""
    from game_engine import add_log, get_player, update_player
    p = get_player()
    if not p:
        return
    nat = _my_nat(t, p)

    # 미선발(또는 출전 보류)이면 이 대회 성적은 내 경력이 아니다.
    #  - my_result는 'XX 미선발'로만 표시(대회 화면 일관성용)
    #  - trophy_log / intl_history(개인기록) / 보상은 일절 기록하지 않는다.
    #    (선발 안 됐는데 대표팀이 우승했다고 내 우승 트로피로 박히던 버그 방지)
    if _is_oly(t):
        from competition.olympics import result_label as _oly_label
        _raw_result, result = result, _oly_label(result)   # [2026-10] 금·은·동메달 / "8강 탈락" 식
    else:
        _raw_result = result

    t = _refresh_my_status(t)   # [2026-10] 대회 도중 부상 소집 해제가 있었을 수 있다
    if t["my_selected"] != 1:
        if (t.get("my_result") or "") in (INTL_INJURY_RELEASE_RESULT, INTL_INJURY_EXCLUDE_RESULT):
            return   # [2026-10] 부상 소집 해제/제외 기록은 그대로 둔다
        conn = get_conn()
        conn.execute("UPDATE intl_tournaments SET my_result=? WHERE id=?",
                     (f"{result} (미선발)", t["id"]))
        conn.commit()
        conn.close()
        return

    conn = get_conn()
    conn.execute("UPDATE intl_tournaments SET my_result=? WHERE id=?", (result, t["id"]))
    conn.commit()
    conn.close()

    _save_trophy(t["year"], nat, t["name"], result)

    fame_g, pop_g, hap_g = _REWARD.get(_raw_result, (0, 0, 0))
    if t["kind"] != "world":  # 대륙컵은 60% 스케일
        fame_g = round(fame_g * 0.6)
        pop_g = round(pop_g * 0.6)
        hap_g = round(hap_g * 0.6)

    update_player(
        fame=min(100, p.get("fame", 0) + fame_g),
        popularity=min(100, p.get("popularity", 0) + pop_g),
        happiness=max(0, min(100, p.get("happiness", 50) + hap_g)),
    )

    # 이번 대회 개인 기록 집계 → intl_history (대회 단위)
    conn = get_conn()
    agg = conn.execute(
        """SELECT COUNT(*) caps, COALESCE(SUM(my_goals),0) g,
                  COALESCE(SUM(my_assists),0) a, COALESCE(AVG(my_rating),0) r
           FROM intl_matches
           WHERE tournament_id=? AND my_played=1""", (t["id"],)).fetchone()
    conn.execute("""INSERT INTO intl_history(year, competition, team_name, result,
                                             goals, assists, caps, rating)
                    VALUES(?,?,?,?,?,?,?,?)""",
                 (t["year"], t["name"], nat, result,
                  agg["g"], agg["a"], agg["caps"], round(agg["r"], 2)))
    conn.commit()
    conn.close()

    icon = "🏆" if result == "우승" else "🌍"
    add_log(f"{icon} {t['year']}년 {t['name']} 최종 성적: {result}  "
            f"(명성 +{fame_g}, 인기 +{pop_g})", "event")


def _save_trophy(year, nat, competition, result):
    conn = get_conn()
    existing = conn.execute(
        "SELECT id FROM trophy_log WHERE year=? AND competition=?",
        (year, competition)).fetchone()
    if not existing:
        conn.execute("""INSERT INTO trophy_log(year, team_name, league_name, tier, competition)
                        VALUES(?,?,?,0,?)""", (year, nat, result, competition))
        conn.commit()
    conn.close()


# ─────────────────────────────────────────────
# 국제전 이력 조회 (커리어창 / 은퇴창 공용)
# ─────────────────────────────────────────────

def get_my_intl_matches(only_qual=False):
    """내가 실제 출전한 A매치 목록 (시간순). 결장 경기는 제외.

    only_qual=False: 본선 경기만 (world/continent)
    only_qual=True : 예선 경기만 (wc_qual)

    반환 dict: year, week, position, nat, nat_flag, comp, stage,
               opp, opp_flag, goals, assists, saves, conceded,
               rating, score, result(승/무/패, PSO 표기 포함)
    """
    if only_qual:
        # [2026-08 버그수정, 신민용 리포트: "은퇴엔 국제전(예선)이 있는데
        # 커리어에는 이게 사라졌다"] 유로 예선(kind='cont_qual')이 나중에
        # 추가됐는데 이 필터가 여전히 'wc_qual'만 걸러서, 유로 예선에서
        # 뛴 경기가 커리어/은퇴창 "국제전(예선)" 탭에서 통째로 빠지고
        # 있었다 — get_my_tournament()의 동일 버그(스케줄 탭 자체가 안
        # 뜨는 문제)와 같은 원인.
        # [2026-09 신설, 신민용 요청: "랭킹 평가전도 예선전 칸에 들어가야
        # 한다 — 국제대회에 다 기록하면 너무 길어지니"] power_eval(랭킹
        # 평가전)도 실제로는 예선이 아니라 별도 친선 대회지만, 표시
        # 성격(대회성적 보너스 없음·MatchRating만 반영)이 예선과 같아서
        # 같은 탭에 묶는다.
        # [2026-10 신설, 신민용 리포트: "올림픽은 지금까지 내 커리어 국제대회에 기록이 안 된다 —
        # 예선은 국제전 예선, 본선은 국제전으로. 다만 A매치는 아니니 통산 A매치엔 추가 안 되게"]
        # U-23 올림픽 예선(oly_qual)도 이 탭에 넣는다. A매치 통산(intl_caps 등)은 경기 처리 쪽에서
        # 이미 올림픽을 빼고 있고, 화면 요약은 "is_olympic" 표시로 따로 센다.
        kind_filter = "t.kind IN ('wc_qual', 'cont_qual', 'power_eval', 'oly_qual')"
    else:
        # [2026-08 신설, 신민용 리포트: "지역컵 경기가 국제전 기록에 하나도
        # 안 들어간다"] 3단계 지역컵(kind='region')이 이 화이트리스트에
        # 없어서, 실제로 뛴 지역컵 경기가 커리어/은퇴창 "국제전" 탭에서
        # 통째로 빠지고 있었다 — 개인 통계는 저장되고 있었는데(스탯 컬럼
        # 자체는 kind 무관하게 채워짐) 이 조회 하나가 걸러버린 것.
        # [2026-10] U-23 올림픽 본선(olympic)도 국제전 탭에 — 위 예선 쪽 주석 참고.
        kind_filter = "t.kind IN ('world','continent','region','olympic')"
    conn = get_conn()
    # [2026-07 재수정, 신민용 지적: "다친 게 아니라 그냥 벤치라 안 뛴
    # 경기도 있는데 그건 빠진다"] my_played=1이거나 absence_reason이
    # 있는 것만 걸렀더니, "건강한데 로테이션으로 그냥 안 뛴" 경기
    # (my_played=0이면서 absence_reason도 NULL)가 통째로 빠졌다 —
    # 내 대표팀 소속으로 치러진 경기는 전부 보여주고(결과가 난 것만,
    # is_my=1로 범위 한정), 뛰었는지 안 뛰었는지는 화면에서
    # my_played/absence_reason으로 구분한다.
    # [2026-07 재수정, 신민용 리포트: "국가대표 미선발인데 국제전 기록에
    # 벤치로 뜬다"] is_my=1은 "이 나라가 내 후보국"이라는 뜻일 뿐, "이
    # 대회에 실제로 선발됐다"는 뜻이 아니다(intl_matches.is_my는 후보국
    # 매치에도 미리 찍혀 있음 — database.py 주석 참고). 실제 선발 여부는
    # intl_tournaments.my_selected(1=선발)에 따로 있는데 이걸 빼먹어서,
    # 미선발 대회의 경기까지 전부 "벤치"로 잘못 나왔다 — t.my_selected=1
    # 조건을 추가해서 진짜 선발된 대회만 가져온다.
    rows = [dict(r) for r in conn.execute(
        f"""SELECT m.*, t.year AS t_year, t.name AS comp, t.kind AS t_kind
           FROM intl_matches m
           JOIN intl_tournaments t ON m.tournament_id = t.id
           WHERE m.is_my = 1 AND m.home_score >= 0 AND {kind_filter}
             AND (t.my_selected = 1
                  OR (t.my_result = '{INTL_INJURY_RELEASE_RESULT}' AND m.my_played = 1))
           ORDER BY t.year, m.week""").fetchall()]
    # [2026-08 성능 수정, 신민용 리포트: "재능 좋은 선수로 오래 뛰면
    # 은퇴/커리어창이 심하게 렉걸린다"] intl_entries 전체 대신 내 경기가
    # 걸쳐있는 tournament_id만 걸러서 가져온다.
    _tids = {r["tournament_id"] for r in rows}
    flags = {}
    if _tids:
        _ph = ",".join("?" * len(_tids))
        flags = {(r["tournament_id"], r["country"]): r["flag"]
                 for r in conn.execute(
                     f"SELECT tournament_id, country, flag "
                     f"FROM intl_entries WHERE tournament_id IN ({_ph})",
                     tuple(_tids)).fetchall()}
    conn.close()

    from game_engine import get_player
    p = get_player()
    # [2026-07 수정] 결장(부상/출전정지) 경기는 my_nat이 안 남겨져 있으므로
    # (실제로 뛴 경기만 my_nat을 기록했음), 현재 확정된 국적(intl_committed)을
    # 대신 써서 홈/원정을 판별한다 — 대표팀 국적은 첫 A매치 이후 보통 고정.
    _committed_nat = (p.get("intl_committed") or "") if p else ""

    out = []
    for m in rows:
        nat = m["my_nat"] or _committed_nat
        is_home = (m["home"] == nat)
        opp  = m["away"] if is_home else m["home"]
        my_s = m["home_score"] if is_home else m["away_score"]
        op_s = m["away_score"] if is_home else m["home_score"]

        if m["pso_winner"]:
            result = "승(PSO)" if m["pso_winner"] == nat else "패(PSO)"
        elif my_s > op_s:
            result = "승"
        elif my_s < op_s:
            result = "패"
        else:
            result = "무"

        stage = STAGE_KO.get(m["stage"], m["stage"])
        if m["stage"] in ("group", "qual_group") and m["grp"]:
            stage = f"조별 {m['grp']}조"

        # [2026-07 신설] 'N주차' 대신 실제 날짜(YYYY-MM-DD). day가 저장돼
        # 있으면(신규 경기) 그대로, 없으면(구버전 세이브의 과거 경기) 그
        # 주의 첫날로 근사한다.
        from constants import day_to_iso_date_str, week_to_iso_date_str
        date_str = (day_to_iso_date_str(m["t_year"], m["day"]) if m.get("day")
                    else week_to_iso_date_str(m["t_year"], m["week"]))

        out.append({
            "year": m["t_year"], "week": m["week"], "date": date_str,
            "position": m["my_position"], "nat": nat,
            "nat_flag": flags.get((m["tournament_id"], nat), ""),
            "comp": m["comp"], "stage": stage,
            "opp": opp, "opp_flag": flags.get((m["tournament_id"], opp), ""),
            "goals": m["my_goals"], "assists": m["my_assists"],
            "saves": m["my_saves"], "conceded": op_s,
            "rating": m["my_rating"],
            "shots": m.get("my_shots", 0), "shots_on": m.get("my_shots_on", 0),
            "key_passes": m.get("my_key_passes", 0), "dribbles": m.get("my_dribbles", 0),
            "blocks": m.get("my_blocks", 0), "pass_acc": m.get("my_pass_acc", 0),
            "score": f"{my_s}-{op_s}", "result": result,
            "absence_reason": m.get("my_absence_reason"),
            "my_played": m.get("my_played", 0),
            # [2026-10] U-23 올림픽(예선·본선) 경기 — A매치가 아니라 통산 A매치 요약에서 뺀다.
            "is_olympic": m.get("t_kind") in ("oly_qual", "olympic"),
            # [2026-08 신설, PHASE 2: opponent_context_engine] 이 경기가
            # 열린 대회 id — 상대가 그 대회에서 최종적으로 어디까지
            # 갔는지(opponent_context.get_intl_opponent_stage)를 나중에
            # 조회하려면 필요하다. 기존 소비처는 이 키를 안 쓰므로
            # 하위호환에 영향 없음(추가만, 제거/변경 없음).
            "tournament_id": m["tournament_id"],
        })
    return out


def get_my_qual_matches():
    """내가 출전한 예선 경기만 반환 (커리어/은퇴 '국제전(예선)' 탭용)."""
    return get_my_intl_matches(only_qual=True)

# ─────────────────────────────────────────────
# 랭킹 평가전 (power_eval) — [2026-09 신설, 신민용 설계 요청]
# 클럽월드컵 있는 해(국가대표가 25~28주에 원래 할 일 없는 해)에만,
# 대륙별 파워랭킹 16개국 밴드로 4조×4팀 조별리그(3경기)→8강~결승/
# 3·4위전. 성적 보너스(AchievementRating) 없음, MatchRating만 반영
# (power_ranking.py 쪽 등록은 그 파일에서 별도 처리). 내 캐릭터도
# 월드컵처럼 발탁 대상(발탁창+거절 가능) — 이 대회엔 예선 자체가
# 없으므로 _create_one_tournament의 "예선 없는 대륙컵" 경로와 동일한
# 단순 로직(_check_selection 하나로 즉시 판정)만 쓴다.
# ─────────────────────────────────────────────

def is_power_eval_year(year: int) -> bool:
    """이 해가 클럽월드컵 해인지 — start_qualifying_if_needed와 동일한
    위상 계산(4년 주기, CWC_INTERVAL) 재사용. 이 해엔 월드컵/대륙컵/
    지역컵이 전부 안 열려 국가대표가 25~28주에 할 일이 없다."""
    from constants import CWC_INTERVAL
    ty = _tournament_start_years()
    return year >= ty["cwc"] and (year - ty["cwc"]) % CWC_INTERVAL == 0


def build_power_eval_bands(conn):
    """[2026-09 재설계, 신민용 리포트: "원래 설계는 대륙 구분 없이 2003년
    기준 파워랭킹 1~16위, 17~32위 ... 이런 식으로 전세계를 16개국씩 묶어
    그룹 3경기 + 8강/4강/결승/3·4위전을 2주 안에 하는 거였는데, 다른
    대화창에서 실수로 대륙별로 쪼개서 만들어놨다 — 남미(CONMEBOL 10개국)
    는 애초에 16개를 못 채워서 '나머지' 밴드로만 계속 잡히는 문제까지
    있었다"] 대륙 구분 없이 전세계 국가를 현재 파워랭킹(country_power_
    rating.a+b) 내림차순 하나의 표로 합쳐서 정렬한 뒤 16개국씩 순서대로
    끊는다. 아직 한 번도 갱신 안 된 나라(레코드 없음)는 0점 취급으로
    맨 뒤에 깔린다. 16으로 안 나눠떨어지는 마지막 나머지(2개국 이상)는
    "나머지" 밴드(band_index=-1)로 묶어 라운드로빈만 한다 — 1개국만
    남으면(상대가 없음) 버린다.
    반환: [{"band_index": 1,2,3.. 또는 -1, "countries":[...]}, ...]
    현재 국가 수(211개) 기준: 16개국씩 13밴드(208개국) + 나머지 3개국."""
    from data.countries import COUNTRY_DATA
    ps_by_country = {r["country"]: (r["a_rating"] or 0) + (r["b_rating"] or 0)
                      for r in conn.execute(
                          "SELECT country, a_rating, b_rating FROM country_power_rating").fetchall()}
    ordered = [name for name, _f, _cont, _l, _r in COUNTRY_DATA]
    ordered.sort(key=lambda cn: ps_by_country.get(cn, 0), reverse=True)
    n = len(ordered)
    bands = []
    full_bands = n // 16
    for i in range(full_bands):
        bands.append({"band_index": i + 1, "countries": ordered[i * 16:(i + 1) * 16]})
    remainder = ordered[full_bands * 16:]
    if len(remainder) >= 2:
        bands.append({"band_index": -1, "countries": remainder})
    return bands


def _seed_groups_snake(countries_16):
    """16개국(파워랭킹 순 정렬됨)을 4개조(A~D)로 스네이크 시딩 —
    포트1(1~4위)은 A,B,C,D 한 명씩, 포트2(5~8위)는 역순(D,C,B,A),
    포트3(9~12위)는 다시 정순, 포트4(13~16위)는 역순 — 각 조가 각
    포트에서 정확히 1개국씩만 갖도록 조별 전력을 고르게 맞춘다."""
    groups = {"A": [], "B": [], "C": [], "D": []}
    letters = ["A", "B", "C", "D"]
    for pot in range(4):
        pot_countries = countries_16[pot * 4:(pot + 1) * 4]
        order = letters if pot % 2 == 0 else list(reversed(letters))
        for letter, cname in zip(order, pot_countries):
            groups[letter].append(cname)
    return groups


def _create_power_eval_tournament(year, band, p, my_nats):
    """밴드 하나(16개국 또는 나머지)에 대해 실제 intl_tournaments/
    intl_entries/intl_matches를 생성한다. 16개국이면 kind='power_eval'
    (4조×4팀, 조당 3경기 + 8강~결승/3·4위전 셸), 그 외(나머지밴드)는
    kind='power_eval_extra'(단일 그룹, 라운드로빈 최대 3라운드, KO 없음
    — _process_one_tournament_week가 group 종료 시 곧장 done 처리).
    선발 판정: 이 대회엔 예선이 없으므로 _check_selection() 재검증 없이
    "내 보유 국적이 이 밴드에 있으면 곧장 발탁창(my_sel=3)"으로 단순
    처리한다(_create_one_tournament의 "예선 없는 대륙컵" 경로와 동일
    원칙 — has_qualifying=False)."""
    from constants import MIN_INTL_CALLUP_AGE, POWER_EVAL_GROUP_START_DAY, day_to_week
    from data.countries import COUNTRY_DATA
    country_cont = {nm: cont for nm, _f, cont, _l, _r in COUNTRY_DATA}
    countries = band["countries"]
    n = len(countries)
    is_full = (n == 16)
    kind = "power_eval" if is_full else "power_eval_extra"
    band_label = f"{band['band_index']}밴드" if band["band_index"] > 0 else "나머지"
    name = f"랭킹 평가전 - {band_label}"

    cont_nats = [nm for nm in my_nats if nm in countries]
    cand_nats = []
    my_sel = 2
    if cont_nats:
        if p.get("age", 0) < MIN_INTL_CALLUP_AGE:
            my_sel = 2
        else:
            my_sel = 3
            cand_nats = cont_nats

    conn = get_conn()
    c = conn.cursor()
    c.execute("""INSERT INTO intl_tournaments(year, kind, name, status, my_selected, my_nat, cand_nats)
                 VALUES(?,?,?,?,?,?,?)""",
              (year, kind, name, "group", _mil_block_sel(my_sel), "", ",".join(cand_nats)))
    tid = c.lastrowid

    for idx, cname in enumerate(countries):
        row = conn.execute("SELECT flag, grade FROM countries WHERE name=?", (cname,)).fetchone()
        flag = row["flag"] if row else ""
        grade = row["grade"] if row else "F"
        _cn_cont = country_cont.get(cname, "")
        ovr = _nat_team_ovr(grade, cname, _cn_cont)
        is_my = 1 if cname in cont_nats else 0
        c.execute("""INSERT INTO intl_entries(tournament_id, country, flag, grade, ovr, grp, pot,
                     alive, is_my, continent) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                  (tid, cname, flag, grade, ovr, "", idx + 1, 1, is_my, _cn_cont))

    groups = _seed_groups_snake(countries) if is_full else {"A": countries}
    for g, members in groups.items():
        if members:
            qmarks = ",".join("?" * len(members))
            c.execute(f"UPDATE intl_entries SET grp=? WHERE tournament_id=? AND country IN ({qmarks})",
                      (g, tid, *members))

    match_rows = []
    for g, members in groups.items():
        rounds = _round_robin_pairs(len(members))[:3]
        for rd, pairs in enumerate(rounds):
            day = POWER_EVAL_GROUP_START_DAY + rd * 2
            wk = day_to_week(day)
            for i0, i1 in pairs:
                home, away = members[i0], members[i1]
                is_my = 1 if (home in cont_nats or away in cont_nats) else 0
                match_rows.append((tid, "group", g, wk, day, home, away, -1, -1, is_my))
    if match_rows:
        c.executemany("""INSERT INTO intl_matches(tournament_id, stage, grp, week, day, home, away,
                     home_score, away_score, is_my) VALUES(?,?,?,?,?,?,?,?,?,?)""", match_rows)

    if is_full:
        _precreate_ko_shell(conn, c, tid, "power_eval", POWER_EVAL_GROUP_START_DAY)

    conn.commit()
    conn.close()


def start_power_eval_if_needed(year):
    """POWER_EVAL_CALLUP_WEEK(25주) 진입 시 호출. 클럽월드컵 해에만
    대륙별 밴드 전부에 대해 랭킹 평가전을 생성한다."""
    if not is_power_eval_year(year):
        return
    if [t for t in get_tournaments(year) if t["kind"] in ("power_eval", "power_eval_extra")]:
        return  # 이미 이 해 생성됨 → 중복 생성 방지
    from game_engine import get_player
    p = get_player()
    if not p:
        return
    _clear_entry_cache()
    my_nats, _nat_info, _committed = _gather_nat_context(p)
    conn = get_conn()
    bands = build_power_eval_bands(conn)
    conn.close()
    for band in bands:
        _create_power_eval_tournament(year, band, p, my_nats)


# ══════════════════════════════════════════════════════════════════════
# [2026-11 국가대표 선발 v4.1 — 평가 기간 통일, 신민용 확정]
#   예전: AI = 가장 최근 확정 시즌(43주차 리그 추정치), 나 = 이번 시즌 진행분 리그 기록 → 같은 대회인데 기간이 달랐다
#   (28주 예선이면 AI는 작년, 나는 올해 상반기).
#   이제 둘 다 같은 기간·같은 범위:
#     · 시즌 중 대회(44주 이전: 25~26주 평가전, 28~31주 예선) — 올해 상반기 60% + 작년 전체 40%
#     · 시즌 종료 후 대회(44~52주 본선) — 올해 전체 60% + 작년 전체 40%
#     · 범위 = 리그 + 국내컵 + 하부컵 + 대륙대회(챔스·유로파·컨퍼런스). 국가대표 경기는 경험 보너스로 따로.
#     · 출전 수 신뢰도 r = 출전 ÷ (출전 + 10) — 기간마다 따로. 생산성 z = (0.6·r올해·z올해 + 0.4·r작년·z작년),
#       최근폼 = (z올해 − z작년) × min(r올해, r작년). 출전이 적은 기간은 영향이 줄어 OVR 쪽으로 끌려간다.
#   AI 상반기 기록: AI 선수는 경기별 기록이 없어서(시즌 기록은 43주차 추정치뿐) 그 해 처음 필요할 때(25주 또는 28주)
#   후보에 한해 상반기 추정치를 만들어 intl_half_stats에 저장한다 — 그 해 안에서는 같은 값을 다시 쓴다.
#   출전 = 소속팀이 그때까지 치른 경기 수(리그+국내컵+하부컵+대륙대회 실측) × 역할 출전률, 골·도움 = 시즌 추정과 같은
#   식(_estimate_ai_season의 포지션·팀 강도 기준치, 꼬리 난수는 (월드 salt, 선수, 연도) 고정)을 출전 비율로 나눈 값,
#   GK = 소속팀 실제 무실점·실점 × 출전 비율과 선방 추정.
# ══════════════════════════════════════════════════════════════════════
V41_W_THIS = 0.6
V41_W_LAST = 0.4


def _v41_phase(year=None):
    """(연도, 'half'|'full') — 44주 이후면 시즌 종료 후 대회."""
    from game_engine import get_state
    from constants import INTL_OFFSEASON_WEEK_START
    st = get_state() or {}
    y = year if year is not None else st.get("current_year")
    wk = int(st.get("current_week") or 0)
    return y, ("full" if wk >= INTL_OFFSEASON_WEEK_START else "half")


# [2026-12 성능] 팀별 그 해 경기 합계 재사용 범위 — 국가대표 명단을 여러 나라 한꺼번에 짜는 구간(국제대회 경기 묶음
# 처리·U-23 예선/본선 생성)에서만 켠다. 나라마다 리그·컵·대륙대회 경기표를 다시 훑던 것을(188개국이면 188번) 범위
# 안에서 한 번만 훑어 전 팀 합계를 만들어 둔다. 이 구간에서는 클럽 경기가 진행되지 않으므로(국가대표 경기·명단·
# 브레이크아웃만 — 경기표는 안 바뀐다) 값이 나라마다 다시 훑은 것과 같다. 범위를 벗어나면 예전처럼 매번 조회.
_TSF_SCOPE = [None]     # None = 꺼짐 / dict = {연도: {팀: [경기, 무실점, 실점]} 또는 False(조회 실패 — 예전 방식)}


class _TeamSoFarScope:
    __slots__ = ("_outer",)

    def __enter__(self):
        self._outer = _TSF_SCOPE[0] is not None
        if not self._outer:
            _TSF_SCOPE[0] = {}
            _AVG_SCOPE[0] = {"on": None, "t": {}, "l": {}, "dirty": set(), "reset": False, "team_league": None}
        return self

    def __exit__(self, *exc):
        if not self._outer:
            _TSF_SCOPE[0] = None
            _avg_scope_close()
        return False


# [2026-12 성능] 팀·리그 평균 OVR 재사용 — 위와 같은 범위 안에서만. 나라마다 소속 리그(나라당 수십 개, 빅리그는 거의
# 모든 나라에 겹친다)의 평균 OVR을 다시 묻던 것을 한 번 구한 값으로 재사용한다(네이션스·월드컵 예선 첫날 약 2초).
# 이 구간 안에서도 국대 브레이크아웃 등으로 선수 OVR이 바뀔 수 있으므로, 범위가 켜져 있는 동안만 ai_players·teams에
# 임시 트리거를 걸어 바뀐 행을 알아낸다:
#   · 선수 추가·삭제·OVR/소속팀 변경 → 그 선수의 (예전·지금) 팀과 그 팀 리그의 재사용 값만 버린다(다음에 다시 조회)
#   · teams 추가·삭제·리그 변경 → 재사용 값 전부 버린다
# 바뀐 곳은 항상 다시 조회하므로 값은 매번 조회한 것과 같다. 트리거는 범위를 벗어날 때 지운다(세이브에는 안 남는다 —
# 임시 트리거는 이 커넥션 메모리에만 있다). 트리거 설치에 실패하면 예전처럼 매번 조회한다.
_AVG_SCOPE = [None]
_AVG_TRIGGERS = (
    ("_intl_avg_tr_pi", "AFTER INSERT ON main.ai_players BEGIN SELECT _intl_avg_touch(NEW.team_id, NULL); END"),
    ("_intl_avg_tr_pd", "AFTER DELETE ON main.ai_players BEGIN SELECT _intl_avg_touch(OLD.team_id, NULL); END"),
    ("_intl_avg_tr_pu", "AFTER UPDATE OF ovr, team_id ON main.ai_players "
                        "BEGIN SELECT _intl_avg_touch(OLD.team_id, NEW.team_id); END"),
    ("_intl_avg_tr_ti", "AFTER INSERT ON main.teams BEGIN SELECT _intl_avg_reset(); END"),
    ("_intl_avg_tr_td", "AFTER DELETE ON main.teams BEGIN SELECT _intl_avg_reset(); END"),
    ("_intl_avg_tr_tu", "AFTER UPDATE OF id, league_id ON main.teams BEGIN SELECT _intl_avg_reset(); END"),
)


def _avg_touch(old_tid, new_tid):
    sc = _AVG_SCOPE[0]
    if sc is not None:
        sc["dirty"].add(old_tid)
        sc["dirty"].add(new_tid)
    return 0


def _avg_reset():
    sc = _AVG_SCOPE[0]
    if sc is not None:
        sc["reset"] = True
    return 0


def _avg_raw_conn():
    c = get_conn()
    try:
        return object.__getattribute__(c, "_real")
    except Exception:
        return c


_AVG_DROP_PENDING = [False]   # 트리거 지우기가 실패했으면 다음 기회에 다시 지운다(남아 있어도 값은 안 바뀌고 비용만 든다)


def _avg_drop_triggers():
    try:
        rc = _avg_raw_conn()
        for name, _body in _AVG_TRIGGERS:
            rc.execute(f"DROP TRIGGER IF EXISTS temp.{name}")
        _AVG_DROP_PENDING[0] = False
    except Exception:
        _AVG_DROP_PENDING[0] = True


def _avg_scope_close():
    sc = _AVG_SCOPE[0]
    _AVG_SCOPE[0] = None
    if (sc and sc.get("on")) or _AVG_DROP_PENDING[0]:
        _avg_drop_triggers()


def _avg_cache(conn):
    """범위 안이면 재사용 dict({"t": 팀→AVG, "l": 리그→(AVG, 팀 수)}), 아니면 None. 바뀐 팀·리그는 여기서 버린다."""
    sc = _AVG_SCOPE[0]
    if sc is None or sc.get("on") is False:
        return None
    if sc["on"] is None:
        try:
            rc = _avg_raw_conn()
            rc.create_function("_intl_avg_touch", 2, _avg_touch)
            rc.create_function("_intl_avg_reset", 0, _avg_reset)
            for name, body in _AVG_TRIGGERS:
                rc.execute(f"CREATE TEMP TRIGGER IF NOT EXISTS {name} {body}")
            sc["on"] = True
        except Exception:
            sc["on"] = False
            _avg_drop_triggers()
            return None
    if sc["reset"]:
        sc["t"].clear()
        sc["l"].clear()
        sc["dirty"].clear()
        sc["team_league"] = None
        sc["reset"] = False
    if sc["dirty"]:
        if sc["team_league"] is None:
            sc["team_league"] = {r[0]: r[1] for r in conn.execute("SELECT id, league_id FROM teams")}
        tl = sc["team_league"]
        for t in sc["dirty"]:
            if t is None:
                continue
            sc["t"].pop(t, None)
            sc["l"].pop(tl.get(t), None)
        sc["dirty"].clear()
    return sc


def team_so_far_scope():
    """with team_so_far_scope(): ... — 위 _TSF_SCOPE 주석. 안에서 클럽 경기를 진행하면 안 된다."""
    return _TeamSoFarScope()


def _v41_team_so_far_all(conn, year):
    """전 팀 (그 해 경기 수, 무실점, 실점) — _v41_team_so_far와 같은 표·조건·같은 셈(행마다 양 팀 각각 1번)."""
    tot = {}
    srcs = [("match_results", "year=?", (year,))]
    for tb, tt in (("cup_matches", "cup_tournaments"), ("lower_cup_matches", "lower_cup_tournaments"),
                   ("cl_matches", "cl_tournaments"), ("el_matches", "el_tournaments"),
                   ("ecl_matches", "ecl_tournaments")):
        srcs.append((tb, f"tournament_id IN (SELECT id FROM {tt} WHERE year=?)", (year,)))
    for tb, cond, args in srcs:
        try:
            rows = conn.execute(
                f"""SELECT home_team_id, away_team_id, home_score, away_score FROM {tb}
                    WHERE {cond} AND home_score >= 0""", args).fetchall()
        except Exception:
            return False
        for r in rows:
            for side, opp in ((r[0], r[3]), (r[1], r[2])):
                o = tot.get(side)
                if o is None:
                    o = tot[side] = [0, 0, 0]
                o[0] += 1
                o[1] += 1 if (opp or 0) == 0 else 0
                o[2] += opp or 0
    return tot


def _v41_team_so_far(conn, team_ids, year):
    """팀별 (그 해 지금까지 치른 경기 수, 무실점 경기 수, 실점) — 리그 + 국내컵 + 하부컵 + 대륙대회 실측."""
    out = {t: [0, 0, 0] for t in team_ids}
    if not team_ids:
        return out
    tids = list(team_ids)
    _sc = _TSF_SCOPE[0]
    if _sc is not None and len(tids) <= 400:
        # 팀 목록이 400개 이하(아래 조회가 한 덩어리)일 때 — 그때 아래 셈은 "목록 안 팀이 낀 경기마다 그 팀 +1"이라
        # 전 팀 합계에서 꺼낸 값과 같다(400개를 넘으면 덩어리 경계에서 같은 경기를 두 번 세는 예전 셈 그대로 둔다).
        _tot = _sc.get(year)
        if _tot is None:
            _tot = _sc[year] = _v41_team_so_far_all(conn, year)
        if _tot is not False:
            for t in out:
                v = _tot.get(t)
                if v is not None:
                    out[t] = [v[0], v[1], v[2]]
            return out
    srcs = [("match_results", "year=?", (year,))]
    for tb, tt in (("cup_matches", "cup_tournaments"), ("lower_cup_matches", "lower_cup_tournaments"),
                   ("cl_matches", "cl_tournaments"), ("el_matches", "el_tournaments"),
                   ("ecl_matches", "ecl_tournaments")):
        srcs.append((tb, f"tournament_id IN (SELECT id FROM {tt} WHERE year=?)", (year,)))
    for tb, cond, args in srcs:
        for i in range(0, len(tids), 400):
            ch = tids[i:i + 400]
            ph = ",".join("?" * len(ch))
            rows = None
            if tb == "match_results":
                # [2026-12 성능] 예전 문장은 idx_mr_year로 그 해 리그 경기 전체(약 20만 행)를 나라마다 훑었다(네이션스
                # 예선 명단 날 188개국 × 약 0.03초). 같은 행 집합을 홈/원정 팀 인덱스로 나눠 가져온다 — 홈 팀이 목록에
                # 있는 행 + (홈 팀은 목록 밖이고) 원정 팀이 목록에 있는 행 = 예전 OR 조건과 정확히 같은 행이고, 아래
                # 합산은 정수 덧셈이라 행 순서와 무관하다(결과 동일). 인덱스가 없는 예전 세이브 등에서 실패하면 예전 문장.
                try:
                    rows = conn.execute(
                        f"""SELECT home_team_id, away_team_id, home_score, away_score
                              FROM match_results INDEXED BY idx_mr_home_team
                             WHERE home_team_id IN ({ph}) AND {cond} AND home_score >= 0
                            UNION ALL
                            SELECT home_team_id, away_team_id, home_score, away_score
                              FROM match_results INDEXED BY idx_mr_away_team
                             WHERE away_team_id IN ({ph}) AND (home_team_id IS NULL OR home_team_id NOT IN ({ph}))
                               AND {cond} AND home_score >= 0""",
                        (*ch, *args, *ch, *ch, *args)).fetchall()
                except Exception:
                    rows = None
            if rows is None:
                try:
                    rows = conn.execute(
                        f"""SELECT home_team_id, away_team_id, home_score, away_score FROM {tb}
                            WHERE {cond} AND home_score >= 0
                              AND (home_team_id IN ({ph}) OR away_team_id IN ({ph}))""",
                        (*args, *ch, *ch)).fetchall()
                except Exception:
                    rows = []
            for r in rows:
                for side, opp in ((r[0], r[3]), (r[1], r[2])):
                    if side in out:
                        o = out[side]
                        o[0] += 1
                        o[1] += 1 if (opp or 0) == 0 else 0
                        o[2] += opp or 0
    return out


def _v41_ai_half_stats(candidates, year):
    """후보 AI 선수의 그 해 상반기 추정 기록 {pid: dict(team_id, matches, goals, assists, clean_sheets, saves,
    goals_conceded)} — 저장돼 있으면 그대로, 없으면 만들어 저장(위 섹션 주석)."""
    import zlib
    if not candidates or not year:
        return {}
    conn = get_conn()
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS intl_half_stats(
            player_id INTEGER, year INTEGER, team_id INTEGER, matches INTEGER, goals INTEGER, assists INTEGER,
            clean_sheets INTEGER, saves INTEGER, goals_conceded INTEGER, PRIMARY KEY(player_id, year))""")
        ids = [c["id"] for c in candidates]
        have = {}
        for i in range(0, len(ids), 500):
            ch = ids[i:i + 500]
            ph = ",".join("?" * len(ch))
            for r in conn.execute(f"SELECT * FROM intl_half_stats WHERE year=? AND player_id IN ({ph})",
                                  (year, *ch)):
                have[r["player_id"]] = dict(r)
        need = [c for c in candidates if c["id"] not in have]
        if need:
            from game_engine import (_SUB_ROLE_MATCH_MOD, _POS_TEAM_STRENGTH_COEF, _DEFAULT_TEAM_STRENGTH_COEF,
                                     _tailed_season_mult)
            from constants import EST_POS_GOAL, EST_POS_ASSIST, get_goal_env_mult, legs_for_team_count
            from database import get_world_salt
            salt = get_world_salt()
            nid = [c["id"] for c in need]
            info = {}
            for i in range(0, len(nid), 500):
                ch = nid[i:i + 500]
                ph = ",".join("?" * len(ch))
                for r in conn.execute(
                        f"""SELECT ap.id, ap.team_id, t.league_id, cn.name AS lcountry FROM ai_players ap
                            JOIN teams t ON t.id = ap.team_id JOIN leagues l ON l.id = t.league_id
                            JOIN countries cn ON cn.id = l.country_id WHERE ap.id IN ({ph})""", ch):
                    info[r[0]] = (r[1], r[2], r[3])
            tids = {v[0] for v in info.values()}
            lids = {v[1] for v in info.values()}
            tavg, lavg, lsize = {}, {}, {}
            # [2026-12 성능] 팀·리그마다 한 문장씩(나라당 수십~백여 번) 묻던 평균을 묶어서 묻는다 — 같은 인덱스로
            # 팀(리그)별 같은 행을 같은 순서로 읽어 평균을 내므로 값이 같다(OVR은 정수 — 합이 정확). 선수가 없는
            # 팀·리그는 예전처럼 60(·20팀).
            _ac = _avg_cache(conn)      # [2026-12 성능] 범위 안이면 재사용(_AVG_SCOPE 주석) — 없는 것만 조회
            _tl = sorted(tids, key=lambda x: (x is None, x))
            _got = {}
            if _ac is not None:
                _got = {t: _ac["t"][t] for t in _tl if t in _ac["t"]}
                _tl = [t for t in _tl if t not in _got]
            _got_new = {}
            for i in range(0, len(_tl), 500):
                ch = _tl[i:i + 500]
                ph = ",".join("?" * len(ch))
                for r in conn.execute(f"SELECT team_id, AVG(ovr) FROM ai_players WHERE team_id IN ({ph}) "
                                      f"GROUP BY team_id", ch):
                    _got_new[r[0]] = r[1]
            if _ac is not None:
                for t in _tl:
                    if t is not None:
                        _ac["t"][t] = _got_new.get(t)
            _got.update(_got_new)
            for t in tids:
                tavg[t] = float(_got.get(t) or 60)
            _ll = sorted(lids, key=lambda x: (x is None, x))
            _gotl = {}
            if _ac is not None:
                _gotl = {l: _ac["l"][l] for l in _ll if l in _ac["l"]}
                _ll = [l for l in _ll if l not in _gotl]
            _gotl_new = {}
            for i in range(0, len(_ll), 500):
                ch = _ll[i:i + 500]
                ph = ",".join("?" * len(ch))
                for r in conn.execute(f"""SELECT t.league_id, AVG(ap.ovr), COUNT(DISTINCT t.id) FROM ai_players ap
                                          JOIN teams t ON t.id = ap.team_id WHERE t.league_id IN ({ph})
                                          GROUP BY t.league_id""", ch):
                    _gotl_new[r[0]] = (r[1], r[2])
            if _ac is not None:
                for l in _ll:
                    if l is not None:
                        _ac["l"][l] = _gotl_new.get(l, (None, None))
            _gotl.update(_gotl_new)
            for l in lids:
                v = _gotl.get(l, (None, None))
                lavg[l] = float(v[0] or 60)
                lsize[l] = int(v[1] or 20)
            so_far = _v41_team_so_far(conn, tids, year)
            # 역할(가장 최근 연도) → 출전률
            roles = {}
            try:
                for i in range(0, len(nid), 500):
                    ch = nid[i:i + 500]
                    ph = ",".join("?" * len(ch))
                    for r in conn.execute(
                            f"""SELECT player_id, year, role FROM hist.ai_player_position_history
                                WHERE player_id IN ({ph}) AND year IN (?,?)""", (*ch, year, year - 1)):
                        if r[0] not in roles or r[1] > roles[r[0]][0]:
                            roles[r[0]] = (r[1], r[2] or "")
            except Exception:
                pass
            rows = []
            for c in need:
                if c["id"] not in info:
                    continue
                t, l, lc = info[c["id"]]
                tm, tcs, tconc = so_far.get(t, [0, 0, 0])
                share = _intl_sel_role_play_frac((roles.get(c["id"]) or (0, ""))[1])
                share = 0.6 if share is None else share
                m = int(round(tm * share))
                rr = random.Random(zlib.crc32(f"half:{salt}:{c['id']}:{year}".encode("utf-8")))
                pos = c.get("position") or "CM"
                full = _lg_full(l, lsize.get(l, 20)) or max(1, (lsize.get(l, 20) - 1) * legs_for_team_count(lsize.get(l, 20)))
                g = a = cs = sv = gc = 0
                if pos == "GK":
                    cs = int(round(tcs * share))
                    gc = int(round(tconc * share))
                    # 선방 = 실점 × 선방률/(1−선방률) — 선방률은 시즌 추정(_estimate_ai_gk_saves)과 같은 기준식(난수 없음,
                    # 전역 난수를 건드리지 않는다)
                    _sp = 0.60 + max(0, min(50, (c.get("ovr") or 60) - 50)) / 50.0 * 0.28 + (tavg[t] - lavg[l]) * 0.001
                    _sp = max(0.45, min(0.92, _sp))
                    sv = int(round(gc * _sp / (1.0 - _sp)))
                elif m > 0:
                    _m = _SUB_ROLE_MATCH_MOD.get((pos, c.get("sub_role") or ""))
                    _gd, _ad = _POS_TEAM_STRENGTH_COEF.get(pos, _DEFAULT_TEAM_STRENGTH_COEF)
                    d = tavg[t] - lavg[l]
                    scale = (full / 38.0) ** 0.35
                    gm = get_goal_env_mult(lc)
                    gb = max(0.0, (EST_POS_GOAL.get(pos, 1) + d * _gd) * scale * gm * ((_m or {}).get("g_mult", 1.0)))
                    ab = max(0.0, (EST_POS_ASSIST.get(pos, 1) + d * _ad) * scale * gm * ((_m or {}).get("a_mult", 1.0)))
                    frac = m / float(full)
                    g = int(round(gb * _tailed_season_mult(rr.random()) * frac))
                    a = int(round(ab * _tailed_season_mult(rr.random()) * frac))
                rows.append((c["id"], year, t, m, g, a, cs, sv, gc))
                have[c["id"]] = {"player_id": c["id"], "year": year, "team_id": t, "matches": m, "goals": g,
                                 "assists": a, "clean_sheets": cs, "saves": sv, "goals_conceded": gc}
            conn.executemany("INSERT OR REPLACE INTO intl_half_stats VALUES(?,?,?,?,?,?,?,?,?)", rows)
            conn.commit()
        return have
    finally:
        conn.close()


def _v41_full_stats(conn, ids, year):
    """{pid: 합계 dict} — 그 해 전체(리그 hist.ai_player_season_stats + 대회별 cup·lower_cup·cl)."""
    out = {}
    for i in range(0, len(ids), 500):
        ch = ids[i:i + 500]
        ph = ",".join("?" * len(ch))
        try:
            for r in conn.execute(
                    f"""SELECT player_id, team_id, matches, goals, assists, clean_sheets, saves, goals_conceded
                        FROM hist.ai_player_season_stats WHERE year=? AND player_id IN ({ph})""", (year, *ch)):
                out[r[0]] = {"team_id": r[1], "matches": r[2] or 0, "goals": r[3] or 0, "assists": r[4] or 0,
                             "clean_sheets": r[5] or 0, "saves": r[6] or 0, "goals_conceded": r[7] or 0}
            for r in conn.execute(
                    f"""SELECT player_id, SUM(matches), SUM(goals), SUM(assists), SUM(clean_sheets), SUM(saves),
                               SUM(goals_conceded) FROM hist.ai_player_season_stats_by_comp
                        WHERE year=? AND player_id IN ({ph}) AND competition IN ('cup','lower_cup','cl')
                        GROUP BY player_id""", (year, *ch)):
                o = out.setdefault(r[0], {"team_id": None, "matches": 0, "goals": 0, "assists": 0,
                                          "clean_sheets": 0, "saves": 0, "goals_conceded": 0})
                o["matches"] += r[1] or 0
                o["goals"] += r[2] or 0
                o["assists"] += r[3] or 0
                # GK 무실점·선방·실점도 같은 범위(리그+컵+대륙) — 출전 수와 분모를 맞춘다(내 선수 기록과 같은 범위)
                o["clean_sheets"] += r[4] or 0
                o["saves"] += r[5] or 0
                o["goals_conceded"] += r[6] or 0
        except Exception:
            pass
    return out


def _v41_rel(m):
    m = float(m or 0)
    return m / (m + 10.0) if m > 0 else 0.0


def _v41_prod(pos, s, league_w):
    if not s:
        return None
    return _intl_sel_prod_raw(pos, s.get("matches"), s.get("goals"), s.get("assists"), s.get("clean_sheets"),
                              s.get("saves"), s.get("goals_conceded"), league_w)


def _v41_pos_stat(prods):
    import statistics as _stats
    out = {}
    for pos, vals in prods.items():
        if len(vals) < _INTL_SEL_PROD_MIN_POOL:
            continue
        mean = _stats.fmean(vals)
        sd = _stats.pstdev(vals) if len(vals) > 1 else 0.0
        out[pos] = (mean, max(sd, _INTL_SEL_PROD_SD_FLOOR))
    return out


def _v41_combine(pos, prod_t, prod_l, m_t, m_l, ps_t, ps_l):
    """(prod_adj, form_adj) — 위 섹션 주석의 60/40 + 출전 신뢰도."""
    z_t = z_l = None
    if prod_t is not None and pos in ps_t:
        z_t = (prod_t - ps_t[pos][0]) / ps_t[pos][1]
    if prod_l is not None and pos in ps_l:
        z_l = (prod_l - ps_l[pos][0]) / ps_l[pos][1]
    r_t, r_l = _v41_rel(m_t), _v41_rel(m_l)
    z = V41_W_THIS * r_t * (z_t or 0.0) + V41_W_LAST * r_l * (z_l or 0.0)
    prod_adj = max(-_INTL_SEL_PROD_MAX, min(_INTL_SEL_PROD_MAX, z * _INTL_SEL_PROD_PER_SD))
    form_adj = 0.0
    if z_t is not None and z_l is not None:
        form_adj = max(-_INTL_SEL_FORM_MAX, min(_INTL_SEL_FORM_MAX, z_t - z_l)) * min(r_t, r_l)
    return prod_adj, form_adj


def _v41_candidate_metrics(candidates, year):
    """v4.1 AI 후보 지표 — _intl_candidate_metrics와 같은 키(play_frac/role/prod_adj/form_adj/big_adj) +
    _INTL_POS_STAT_KEY에 {"t": 올해 기간 분포, "l": 작년 분포, "phase": ...}(내 선수가 같은 척도로 쓴다)."""
    if not candidates:
        return {}
    y, phase = _v41_phase(year)
    # 역할·대륙대회·작년 팀 최다출전 등은 예전 함수가 이미 잘 만든다 — 그대로 받아 쓴다(생산성·폼만 새로).
    base = _intl_candidate_metrics(candidates, year=y)
    try:
        from database import history_sync_for_read
        history_sync_for_read()
    except Exception:
        pass
    ids = [c["id"] for c in candidates]
    conn = get_conn()
    try:
        last = _v41_full_stats(conn, ids, y - 1)
        this = _v41_full_stats(conn, ids, y) if phase == "full" else {}
        tl = {}
        tids = sorted({v.get("team_id") for v in list(last.values()) + list(this.values()) if v.get("team_id")})
        for i in range(0, len(tids), 500):
            ch = tids[i:i + 500]
            ph = ",".join("?" * len(ch))
            for r in conn.execute(f"""SELECT t.id, t.current_tier, cn.name FROM teams t {_VY.nt_join(conn)}
                                      WHERE t.id IN ({ph})""", ch):   # [2026-11-22 1단계] 가상 유스 팀 = 가상 리그 수준
                tl[r[0]] = (r[2], r[1] or 1)
    finally:
        conn.close()
    if phase == "half":
        this = _v41_ai_half_stats(candidates, y)
    prods_t, prods_l, per = {}, {}, {}
    for c in candidates:
        pid, pos = c["id"], c["position"]
        def _lw(s):
            lg = tl.get((s or {}).get("team_id"))
            return (_intl_sel_league_weight(lg[0], lg[1]) if lg
                    else _intl_sel_league_weight(c.get("club_country"), c.get("club_tier")))
        st, sl = this.get(pid), last.get(pid)
        pt = _v41_prod(pos, st, _lw(st)) if st else None
        pl = _v41_prod(pos, sl, _lw(sl)) if sl else None
        per[pid] = (pt, pl, (st or {}).get("matches", 0), (sl or {}).get("matches", 0))
        if pt is not None:
            prods_t.setdefault(pos, []).append(pt)
        if pl is not None:
            prods_l.setdefault(pos, []).append(pl)
    ps_t, ps_l = _v41_pos_stat(prods_t), _v41_pos_stat(prods_l)
    out = {_INTL_POS_STAT_KEY: {"t": ps_t, "l": ps_l, "phase": phase}}
    for c in candidates:
        pid = c["id"]
        b = dict(base.get(pid) or {"play_frac": None, "role": "", "big_adj": 0.0})
        pt, pl, mt, ml = per[pid]
        b["prod_adj"], b["form_adj"] = _v41_combine(c["position"], pt, pl, mt, ml, ps_t, ps_l)
        if phase == "half" and this.get(pid):
            # 올해 상반기 출전률(소속팀이 치른 경기 대비) — 작년 기준보다 이 기간을 쓴다
            _tm = this[pid]
            _fr = _intl_sel_role_play_frac(b.get("role"))
            b["play_frac"] = _fr if _fr is not None else b.get("play_frac")
        out[pid] = b
    return out


def _v41_my_records(year):
    """내 선수 그 해 기록(리그 + 국내컵 + 하부컵 + 대륙대회 — match_details, 국가대표·올림픽·슈퍼컵·클럽월드컵 제외)."""
    conn = get_conn()
    try:
        rows = conn.execute("""SELECT league_name, is_home, home_score, away_score, rating, goals, assists, saves
                               FROM match_details WHERE year=?""", (year,)).fetchall()
    except Exception:
        rows = []
    finally:
        conn.close()
    tot = {"matches": 0, "goals": 0, "assists": 0, "clean_sheets": 0, "saves": 0, "goals_conceded": 0}
    for r in rows:
        nm = r[0] or ""
        if any(k in nm for k in ("올림픽", "월드컵", "네이션스", "대륙컵", "예선", "평가전", "슈퍼컵", "클럽 월드컵",
                                  "골드컵", "아시안컵", "코파", "AFCON", "유로")) and not any(
                k in nm for k in ("챔피언스리그", "유로파", "컨퍼런스")):
            continue
        if not (r[4] and float(r[4]) > 0):
            continue
        tot["matches"] += 1
        tot["goals"] += r[5] or 0
        tot["assists"] += r[6] or 0
        tot["saves"] += r[7] or 0
        conc = (r[3] if r[1] else r[2]) or 0
        tot["goals_conceded"] += conc
        tot["clean_sheets"] += 1 if conc == 0 else 0
    return tot


def _v41_my_metrics(p, pos_stat=None, year=None):
    """v4.1 내 선수 지표 — AI와 같은 기간·범위·결합식(_v41_combine). 출전률·역할·강한상대는 예전 그대로."""
    base = _my_selection_metrics_v3(p, None, year)
    y, phase = _v41_phase(year)
    ps = pos_stat or {}
    ps_t, ps_l = (ps.get("t") or {}), (ps.get("l") or {})
    pos = p.get("position", "ST")
    league_w = _intl_sel_league_weight(_my_club_country(p), p.get("current_tier", 1))
    st, sl = _v41_my_records(y), _v41_my_records(y - 1)
    pt = _v41_prod(pos, st, league_w) if st["matches"] else None
    pl = _v41_prod(pos, sl, league_w) if sl["matches"] else None
    base["prod_adj"], base["form_adj"] = _v41_combine(pos, pt, pl, st["matches"], sl["matches"], ps_t, ps_l)
    return base