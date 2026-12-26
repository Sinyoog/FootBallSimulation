# constants.py
import random

GAME_START_YEAR = 2000
# [2026-11-19 변경, 신민용 확정] 기본 시작 나이 16 → 15(입단은 시작 나이+1 = 16세부터 — 성인팀 입단 나이와 같다).
PLAYER_START_AGE = 15
MIN_JOIN_AGE = 17   # 옛 세이브(my_player.min_join_age 없음) 폴백 — 새 선수는 선수별 min_join_age(시작 나이+1)를 쓴다
# [2026-07 신설, 신민용 요청] 16세에 대륙컵(네이션스컵) 발탁 선택창이 뜨는 게
# 비현실적이라는 피드백 — 세계 대회 자체(AI 국가들 진행)는 그대로 두고,
# "내가 후보로 뽑힐 수 있는 최소 나이"만 따로 제한한다.
MIN_INTL_CALLUP_AGE = 17
# [2026-08 신설, 신민용 요청: "새 선수 생성 때 시작 연도/나이 직접 선택
# 가능하게"] 새 선수 생성 화면에서 GAME_START_YEAR/PLAYER_START_AGE를 이
# 범위 안에서 직접 고를 수 있다(안 고르면 기본값 그대로 GAME_START_YEAR/
# PLAYER_START_AGE 사용). MAX_AGE(기존 50)는 로그 한 줄 찍는 것 말고
# 실질적인 효과가 없어서(강제 은퇴 등 아무것도 안 함) 신민용 요청으로
# 제거했다.
PLAYER_START_YEAR_MIN = 1986
PLAYER_START_YEAR_MAX = 2020
PLAYER_START_AGE_MIN = 13   # [2026-11-19 변경, 신민용 확정] 14 → 13
PLAYER_START_AGE_MAX = 28

# ── 시즌 구조 (2026-07 FIFA식 일 단위 캘린더로 재설계) ─────────────
# 1년 = 364일(52주). 클럽 시즌과 국제대회(월드컵/대륙컵/예선)가 절대 겹치지
# 않도록, 국제대회는 클럽 시즌이 완전히 끝난 뒤의 전용 비시즌 구간에만 연다.
#   - 프리시즌 + 여름 이적시장:  1~21일   (1~3주)
#   - 클럽 시즌(리그+컵대회):   22~300일  (4~43주, 총 279일)
#       · 팀 수 최대 30 기준 더블 라운드로빈 = 29+29 = 58라운드.
#         279일에 58라운드를 고르게 분배하면 평균 간격 약 4.9일.
#       · 겨울 이적시장(아래 WINTER_OFFER_*)은 이 구간 '중간에 겹쳐서' 열림
#         — 실제 프리미어리그처럼 겨울 이적시장 동안에도 경기는 계속된다.
#         (분데스리가식으로 완전히 경기를 끊고 싶으면 이 구간만 빼고
#         라운드를 재분배하면 되는데, 지금은 안 뺀 채로 간다.)
#   - 국제대회 전용 비시즌:    302~364일 (44~52주, 총 63일) — 이 구간엔
#     클럽 경기가 전혀 없다. 월드컵/대륙컵 본선·예선이 전부 여기서 열린다.
#     [2026-07 버그수정, 신민용 리포트: "42주차에 끝나던 일정이 43주차까지
#     늘어남 / 월드컵·네이션스컵 기록이 없다"] 예전엔 301일로 잡혀 있었는데,
#     day_to_week()가 (day-1)//7+1 이라 실제로는 301일도 43주차(클럽
#     시즌의 마지막 주와 동일)로 계산돼 국제대회 주간이 클럽 시즌 마지막
#     주와 겹쳐버렸다(SEASON_PHASES의 second_half=(23,43)과 postseason=
#     (43,52)이 43에서 겹치는 것으로 확인됨). 44주차의 진짜 첫째 날은
#     302일이다.
CLUB_PRESEASON_START_DAY = 1
CLUB_PRESEASON_END_DAY   = 21

CLUB_SEASON_START_DAY = 22
CLUB_SEASON_MID_DAY   = 161   # 상/하반기 분기점(홈/원정 반전 기준)
CLUB_SEASON_END_DAY   = 300

# [2026-12-13 신설 — 카라바오컵 최종 설계 1번, 신민용 승인(테스트 사본)] 나라·부수별 리그 시작일.
# 표에 없는 리그는 CLUB_SEASON_START_DAY(22일 = 4주차 첫날) 그대로. 잉글랜드 1부만 15일(3주차 첫날) —
# 카라바오컵·FA컵·유럽대항전이 겹치는 상반기에 1부 리그 라운드를 한 주 앞에서 시작해 날짜 여유를 만든다.
# 리그 일정 생성(game_engine._build_league_schedule_rows)·컵 주 완화 계산(_league_cup_week_weights)·일정 검사
# (_league_schedule_day_check)가 모두 league_start_day()로 같은 시작일을 쓴다(season_cycle_windows의 start_day).
# 상반기 끝(WINTER_OFFER_START_DAY - 1)·하반기 창은 바뀌지 않는다. 군 리그는 별도 달력(토요일 고정)이라 대상 아님.
LEAGUE_START_DAY_BY_COUNTRY_TIER = {
    ("잉글랜드", 1): 15,
}


def league_start_day(country_name, tier) -> int:
    """그 나라 그 부수 리그의 시작일(표에 없으면 CLUB_SEASON_START_DAY)."""
    return LEAGUE_START_DAY_BY_COUNTRY_TIER.get((country_name, tier), CLUB_SEASON_START_DAY)

INTL_OFFSEASON_START_DAY = 302
INTL_OFFSEASON_END_DAY   = 364

# 중간 휴식기(구 겨울 이적시장) — [2026-07 확장] 원래 2주(190~203)였던 걸
# 클럽 경기가 통째로 쉬는 4주 휴식기로 확장. 이 기간엔 경기가 없다(이전엔
# "경기는 안 끊김"이었으나 이번 변경으로 뒤집힘). 월드컵 예선이 있는 해엔
# 이 4주 안에서 예선(7라운드, 4일 간격)이 전부 진행된다.
#
# [2026-08 재조정, 신민용 확정: "후반기(12주)가 전반기(24주)의 절반도
# 안 돼서 후반기만 경기가 지나치게 촘촘하다"] 휴식기를 4주 앞당겨서
# 전/후반기 길이 비율을 2.02:1(168일:83일) → 1.40:1(147일:105일)로
# 완화했다 — 휴식기 자체의 길이(4주)와 시즌 총 종료 시점(43주차,
# CLUB_SEASON_END_DAY=300)은 그대로 유지, 오직 휴식기의 "위치"만 앞으로
# 당김. week_to_day(25)=169, week_to_day(29)-1=196으로 정확히 4주(28일)
# 폭을 유지한다.
WINTER_OFFER_START_DAY = 169   # 25주차 시작 (기존 190=28주차)
WINTER_OFFER_END_DAY   = 196   # 28주차 끝   (기존 217=31주차 끝)

# 상/하반기 라운드 매칭 (8팀, 인덱스 기반) — 8팀 전용 리그에서만 사용,
# 그 외(대부분)는 아래 generate_round_robin()으로 팀 수에 맞게 생성.
ROUND_MATCHES = [
    [(0,7),(1,6),(2,5),(3,4)],
    [(0,6),(7,5),(1,4),(2,3)],
    [(0,5),(6,4),(7,3),(1,2)],
    [(0,4),(5,3),(6,2),(7,1)],
    [(0,3),(4,2),(5,1),(6,7)],
    [(0,2),(3,1),(4,7),(5,6)],
    [(0,1),(2,7),(3,6),(4,5)],
]

# ── 팀 수 무관 라운드로빈 대진표 생성기 (원형법 / circle method) ──────────
# n(팀 수)이 짝수면 n-1라운드 × n/2경기, 홀수면 n라운드 × (n-1)/2경기(매 라운드 1팀 부전승).
# 반환값: [[(idx_a, idx_b), ...], ...] (0-based 팀 인덱스). 팀 수는 최대 30 기준.
def generate_round_robin(n: int):
    """n팀에 대한 더블 라운드로빈의 '상반기(편도)' 라운드 구성을 생성.
    n < 2 면 빈 리스트 반환."""
    if n < 2:
        return []
    teams = list(range(n))
    bye = None
    if n % 2 == 1:
        teams.append(bye)  # 부전승 자리
    m = len(teams)
    rounds = []
    for _ in range(m - 1):
        pairs = []
        for i in range(m // 2):
            a, b = teams[i], teams[m - 1 - i]
            if a is not bye and b is not bye:
                pairs.append((a, b))
        rounds.append(pairs)
        teams = [teams[0]] + [teams[-1]] + teams[1:-1]  # 첫 팀 고정, 나머지 회전
    return rounds

# ── 일 단위 캘린더 헬퍼 ────────────────────────────────────────
# 팀 수가 리그마다 8~30(짝수)로 달라지면서 라운드 수(n-1)도 7~29로 달라진다.
# 리그별 라운드 수에 맞춰 상/하반기 구간(day) 안에 라운드를 균등 분배한다.
#   - 팀 8개  → 7라운드  → 139일/6≈23.2일 간격
#   - 팀 20개 → 19라운드 → 139일/18≈7.7일 간격
#   - 팀 30개 → 29라운드 → 139일/28≈5.0일 간격
# 팀이 많은(=상위) 리그일수록 실제 프로리그처럼 경기가 잦아지고,
# 팀이 적은 리그는 널널해진다 — 별도 튜닝 없이 팀 수만으로 자연스럽게 나옴.
#
# week 컬럼과의 관계: day → week 는 항상 (day-1)//7 + 1 로 역산 가능하게
# 맞춰뒀다. 그래서 _sim_all_ai_matches 등 기존 'WHERE week=?' 로 매치를
# 찾는 코드는 전혀 손대지 않아도 된다 — 한 주(week)에 라운드가 여러 개
# 몰리는 리그(팀 30개 등)도 그 주가 시뮬레이션될 때 한꺼번에 처리된다.
DAYS_PER_WEEK = 7

# [2026-09 신설, 신민용 리포트 20번: "7/20에 리그 경기가 있고 7/21에 슈퍼컵
# 결승이 잡힌다. 경기 사이에 최소 하루는 쉬어야 한다"]
# 한 팀의 두 경기 사이에 있어야 하는 최소 날짜 차이. 게임의 강제 휴식 규칙
# ("어제 경기가 있었으면 오늘은 무조건 휴식")을 두 경기 A일·B일(A<B)에
# 적용하면 "B는 A+1일 수 없다" = |A-B| >= 2 와 정확히 같다.
# 일정 편성 쪽(season_cycle_windows의 다리 경계)과 대회 날짜 회피 쪽
# (competition_common.DEFAULT_MATCH_DAY_GAP / game_engine._week_intl_cl_day)이
# 전부 이 하나의 값을 쓴다 — 예전엔 세 곳에 2와 "abs(diff) <= 1"이 따로
# 박혀 있어서 한쪽만 고치면 어긋날 수 있었다.
MIN_MATCH_DAY_GAP = 2

# [2026-10 신설, 신민용 확정: "리그 중간(후반기)에 A매치 기간을 넣는다 —
# 네이션스 2년 주기(예선/본선) 경기 위치 이동용"] 클럽 경기가 전혀 없는
# 구간(모든 리그·국내컵·3·4부컵·슈퍼컵 공통 금지일). (시작일, 끝일) 포함
# 범위 목록. 빈 목록이면 기존 동작과 100% 동일하다(가상일 = 실제일).
#
# 리그 일정은 "가상 달력"(금지일을 뺀 연속 날짜)에서 기존 공식 그대로
# 짜고, 마지막에 club_day_from_virtual()로 실제 날짜로 펼친다 — 그래서
# 라운드 스프레드·리그별 요일 오프셋·마지막 라운드 동시진행·다리 경계
# 휴식(MIN_MATCH_DAY_GAP) 로직을 손대지 않고 그대로 재사용한다. 금지 구간
# 앞뒤 경기는 실제 날짜로 펼치면 오히려 간격이 넓어지므로 휴식 규칙이
# 깨질 수 없다. 컵대회 날짜 선택기(pick_free_day / _week_intl_cl_day)는
# is_club_blackout_day()로 후보일을 걸러낸다.
#
# 금지 구간은 클럽 시즌 구간(전반기/후반기 풀) 시작일·끝일을 포함하면
# 안 된다(풀 경계가 가상 달력에서 사라짐) — 모듈 로드 시 assert로 확인.
# [2026-10 4단계, 신민용 확정: "1안 A — 후반기 A매치 기간 3번(31·35·39주, 각 1주)"]
# 네이션스 예선(짝수 해)·본선(홀수 해)이 이 세 기간에만 열린다(NATIONS_* 참고).
# 빈 리스트로 바꾸면 클럽 일정은 예전과 같아지지만 네이션스 경기와 겹친다.
# [2026-10 개정, 신민용 확정: "네이션스 예선은 2주, 본선은 3주에 다 끝내고 리그로 — 예선 해 31~32주,
# 본선 해 31~33주 금지, 기존 35·39주 금지는 제거, 연도를 알 수 없는 경로는 31~33주 전부 금지"]
# 금지 구간이 이제 연도마다 다르다(club_blackouts_for_year). AMATCH_CLUB_BLACKOUTS는 "연도를 모를 때"
# 쓰는 안전한 합집합(두 해 금지 구간을 모두 덮는 31~33주)이다.
NATIONS_QUAL_BLACKOUT = (211, 224)     # 예선 해(짝수 해) 31~32주
NATIONS_FINALS_BLACKOUT = (211, 231)   # 본선 해(홀수 해) 31~33주
AMATCH_CLUB_BLACKOUTS = [(211, 231)]   # 연도 미지정 폴백 = 위 두 구간의 합


def club_blackouts_for_year(year=None):
    """그 해 A매치 기간(클럽 경기 금지일) 목록 [(시작일, 끝일)]. year=None이면 안전한 합집합
    (AMATCH_CLUB_BLACKOUTS). 네이션스 2년 주기가 꺼져 있으면 금지 구간 없음."""
    if year is None:
        return list(AMATCH_CLUB_BLACKOUTS)
    if not NATIONS_CYCLE_ENABLED:
        return []
    if is_nations_qual_year(year):
        return [NATIONS_QUAL_BLACKOUT]
    if is_nations_finals_year(year):
        return [NATIONS_FINALS_BLACKOUT]
    return []


def first_open_club_day(day, year=None):
    """[2026-10 신설, 신민용 요청: "컵 날짜 선택기가 금지일에 기본 날짜를 반환하지 않는지"] day가 그 해
    A매치 금지일이면 그 금지 구간이 끝난 다음 날을, 아니면 day를 그대로 돌려준다. 그 주의 모든 후보일이
    금지일일 때(지금 대회 주차 배치로는 생기지 않는 경우) 날짜 선택기의 마지막 안전장치로만 쓴다."""
    if day is None:
        return day
    for s_, e_ in _norm_blackouts(year):
        if s_ <= day <= e_:
            return e_ + 1
    return day


def _norm_blackouts(year=None):
    return sorted((int(s), int(e)) for s, e in club_blackouts_for_year(year) if e >= s)


def is_club_blackout_day(day, year=None) -> bool:
    """day가 그 해(year) A매치 기간(클럽 경기 금지일)이면 True. year를 모르면 31~33주 전부 금지로 본다."""
    if day is None:
        return False
    return any(s <= day <= e for s, e in club_blackouts_for_year(year))


# [2026-10 신설, 신민용 확정: "1안 A — 리그별 컵 주 완화"] 금지 구간 때문에
# 후반기 리그 일정이 촘촘해지면, 컵 라운드가 있는 주에 리그 경기가 몰려 양 팀
# 모두 쉴 날이 없는 컵 경기가 생긴다(2026-10 실측). 그래서 리그 일정을 짤 때
# "그 리그가 실제로 참가하는 컵의 라운드 주"를 가상 달력에서 하루 = 가중치만큼만
# 세서(예: 0.5면 반나절), 리그 라운드가 그 주엔 덜 들어가고 나머지 주에 들어가게
# 한다. 리그 경기 수·시즌 종료일(풀 끝날)·금지 구간은 그대로다.
#   - 어느 주가 컵 주인지·어느 부수가 참가하는지: competition/cup_plan.py가
#     시즌 시작 시점 정보만으로 계산(실제 컵과 212개국 전 항목 일치 실측).
#   - 국내컵 주는 W_DOM, 3·4부컵 주는 W_LOW, 둘 다면 작은 값(중복 감산 없음).
#   - 리그마다 목표값에서 STEP씩 올려 가며, 엔진과 같은 공식으로 계산한 실제
#     경기일이 ①팀별 최소 날짜 차이 >= MIN_MATCH_DAY_GAP ②마지막 경기일 <=
#     CLUB_SEASON_END_DAY ③한 팀 한 주 리그 경기 <= LEAGUE_MAX_MATCHES_PER_WEEK
#     를 모두 만족하는 가장 낮은 값을 쓴다. 1.0까지 안 되면 1.0(완화 없음)으로
#     두고 실패로 기록한다(game_engine.LEAGUE_CUP_RELIEF_LOG).
# 꺼져 있으면(기본값) 기존과 100% 동일하다.
LEAGUE_CUP_RELIEF_ENABLED = True    # [2026-10 4단계] A매치 기간과 함께 켠다(1안 A)
LEAGUE_CUP_RELIEF_W_DOM = 0.5
LEAGUE_CUP_RELIEF_W_LOW = 0.5
LEAGUE_CUP_RELIEF_STEP = 0.05
# [2026-12-13 신설 — 카라바오컵 최종 설계 3번, 신민용 확정] 나라 → {부수: {주: 가중치}} — 컵 라운드 주가 아닌 주에
# 리그 완화를 더하는 칸(국내컵·3·4부컵·카라바오컵 완화와 겹치면 더 작은 값). 적용 방식은 카라바오컵 표와 같다:
# 표 값에서 시작해 리그 조건을 못 맞출 때마다 LEAGUE_CUP_RELIEF_STEP씩 올린다(game_engine._league_cup_week_weights).
# 잉글랜드 3부 13·15주 0.35: 16주 카라바오컵 32강에 나오는 3부 팀의 리그 라운드를 앞당겨 16주 날짜를 비운다.
LEAGUE_EXTRA_WEEK_WEIGHTS = {
    "잉글랜드": {3: {13: 0.35, 15: 0.35}},
}
LEAGUE_MAX_MATCHES_PER_WEEK = 3
# [2026-10 신설, 신민용 확정: "L1e"] 상반기 국내컵 라운드 주(5~7주)도 완화 대상에
# 넣되, 그 주 국내컵에 실제로 참가하는(그때까지 합류한) 부수에만 적용한다 —
# 그 주에 아직 합류하지 않은 부수(대부분 나라의 1부)는 완화하지 않는다.
# 하반기 국내컵 주는 지금처럼 컵 참가 부수 전체에 적용한다. 완화
# (LEAGUE_CUP_RELIEF_ENABLED)가 꺼져 있으면 아무 효과 없다.
LEAGUE_CUP_RELIEF_FIRST_HALF_DOM = True    # [2026-10 4단계] L1e 채택

# [2026-10 신설, 신민용 확정: "L1e — 3·4부컵 상·하반기 분할"] 켜면
#   - 3·4부컵이 하반기 시작이 아니라 상반기 시작 주(FIRST_HALF_START=4주, 승강 직후)에
#     개막한다(참가 부수·참가 팀·대진 규모는 같다).
#   - 예선 PO·64강·32강(16강보다 큰 라운드)은 LOWER_CUP_FIRST_HALF_WEEKS를 차례로,
#     16강·8강·4강·결승(3·4위전 포함)은 LOWER_CUP_SECOND_HALF_WEEKS의 정해진 칸을 쓴다
#     (8강부터 시작하는 작은 대회는 8강이 38주).
#     [2026-12] LOWER_CUP_SECOND_HALF_WEEKS가 비어 있으면 전 라운드 상반기(아래 주석 참고).
#   - 시드: 같은 부수 안에서 직전 시즌 (부수, 최종 순위) 순 — 강등팀 → 잔류팀 → 승격팀,
#     각 그룹 안은 직전 시즌 최종 순위(동률은 게임 순위표 순서). 직전 시즌 기록이 없으면
#     (첫 시즌 등) 맨 뒤에 OVR 높은 순. 상위 부수가 항상 위인 원칙은 그대로.
# 끄면(기본값) 예전과 100% 동일(하반기 시작 개막, LOWER_CUP_ROUND_WEEKS_POOL, 상반기 순위 시드).
LOWER_CUP_SPLIT_ENABLED = True    # [2026-10 4단계] L1e 채택
# [2026-12 개편, 신민용 확정: "3·4부컵 전체 일정을 상반기로"] 예선 PO부터 결승까지 전부 상반기.
# 칸은 라운드 크기로 정한다(뒤에서부터): 결승·3·4위전 24, 4강 23, 8강 21, 16강 19, 32강 17,
# 64강 13 — 예선 PO는 첫 본선 라운드 바로 앞 칸. 국내컵 상반기 칸(cup_engine.CUP_FIRST_HALF_WEEKS
# = 5·6·7·9·12·15)과 겹치지 않는다. 하반기 36~42주는 카라바오컵(추후) 자리로 비워 둔다.
LOWER_CUP_FIRST_HALF_WEEKS = [10, 13, 17, 19, 21, 23, 24]
LOWER_CUP_SECOND_HALF_WEEKS = []     # [2026-12] 쓰지 않음(하반기 라운드 없음)

# [2026-10 신설, 신민용 확정: "B 방식 — 국내컵·대륙대항전 AI 경기에도 실제 날짜를
# 확정하고 양 팀 일정을 함께 검증"] (3단계) 켜면 국내컵·3·4부컵·챔스·유로파·
# 컨퍼런스 경기가 라운드 생성 시점에 양 팀의 모든 클럽 경기와 A매치 금지일을
# 함께 피한 날짜로 확정·저장된다(competition_common.assign_club_match_days).
# 그 주 안에 휴식 규칙을 지킬 날이 없으면 가장 덜 붙는 날을 쓰고
# competition_common.CLUB_DAY_ASSIGN_LOG에 실패로 남긴다. 날짜 결정에 난수를
# 쓰지 않아 대진·경기 결과는 끈 상태와 같다. 끄면 예전과 100% 동일.
CLUB_CUP_DAY_ASSIGN_ENABLED = True

_VCAL_CACHE = {}


def _vcal(week_weights=None, year=None):
    """가상 달력 표: V[d] = 1 + (d 이전 날짜들의 가중치 합). 금지일 0, 컵 주는
    week_weights[주], 나머지 1. 전부 1이면 V[d] = d. [2026-10] 금지일은 그 해(year) 기준."""
    key = (tuple(_norm_blackouts(year)), tuple(sorted((week_weights or {}).items())))
    V = _VCAL_CACHE.get(key)
    if V is None:
        V = [0.0] * 366
        acc = 1.0
        for d in range(1, 366):
            V[d] = acc
            if is_club_blackout_day(d, year):
                w = 0.0
            elif week_weights and ((d - 1) // DAYS_PER_WEEK + 1) in week_weights:
                w = float(week_weights[(d - 1) // DAYS_PER_WEEK + 1])
            else:
                w = 1.0
            acc += w
        _VCAL_CACHE[key] = V
    return V


def _vcal_identity(week_weights=None, year=None):
    return not club_blackouts_for_year(year) and all(float(v) == 1.0 for v in (week_weights or {}).values())


def club_virtual_day(day: int, week_weights=None, year=None):
    """실제일 → 가상일. 금지 구간·주 가중치가 없으면 항등. [2026-10] 금지일은 그 해(year) 기준."""
    if _vcal_identity(week_weights, year):
        return day
    return _vcal(week_weights, year)[day]


def club_day_from_virtual(vday, week_weights=None, year=None) -> int:
    """가상일 → 실제일: 가상값이 vday 이상인 가장 이른 '금지일 아닌' 날.
    금지 구간·주 가중치가 없으면 항등. 가상일 차이가 2 이상이면 실제일 차이도
    2 이상이 보장된다(가중치가 전부 1 이하이므로)."""
    if _vcal_identity(week_weights, year):
        return vday
    # [2026-11 성능] 일정 생성이 경기마다(한 시즌 약 40만 번) 이 함수를 부르는데, 매번 1일부터 훑어 찾았다
    # (일정계산 약 4초의 대부분). 답은 (금지 구간, 주 가중치, 가상일)만으로 정해지므로 _vcal과 같은 키로
    # 기억해 둔다 — 처음 한 번은 아래 예전 계산 그대로다.
    key = (tuple(_norm_blackouts(year)), tuple(sorted((week_weights or {}).items())))
    memo = _CDFV_CACHE.get(key)
    if memo is None:
        if len(_CDFV_CACHE) > 4096:
            _CDFV_CACHE.clear()
        memo = _CDFV_CACHE[key] = {}
    hit = memo.get(vday)
    if hit is not None:
        return hit
    V = _vcal(week_weights, year)
    out = 364
    for d in range(1, 366):
        if V[d] >= vday - 1e-9 and not is_club_blackout_day(d, year):
            out = d
            break
    memo[vday] = out
    return out


_CDFV_CACHE = {}

# [2026-09 신설, 신민용 요청 32번] 귀화(복수국적 획득)에 필요한 "그 나라
# **1부 리그**에서 뛴 시즌 수". 예전엔 game_engine에 2가 그냥 박혀 있었고
# (주석만 '3년'이라고 잘못 적혀 있었다 — 실제 동작은 2년), 부수 조건도
# 없어서 몇 부 리그든 그 나라에 있기만 하면 카운트됐다. 이제 1부에서 뛴
# 시즌만 센다(2부 이하 시즌은 리셋이 아니라 '멈춤' — 자세한 규칙은
# game_engine._update_residency_and_naturalization 주석 참고).
NATURALIZE_MIN_TIER1_YEARS = 2

FIRST_HALF_START_DAY  = CLUB_SEASON_START_DAY        # 22
# [2026-07 수정] 중간 휴식기(WINTER_OFFER_START/END_DAY, 190~217일) 도입으로
# 상/하반기가 더는 붙어있지 않고 그 사이에 간격이 생긴다. 이 간격은
# _phase_label()의 "week < ss" 폴백이 자동으로 '비시즌'으로 표시한다
# (새 UI 코드 불필요 — 이 상수만 바뀌면 화면에 그대로 반영됨).
FIRST_HALF_END_DAY    = WINTER_OFFER_START_DAY - 1   # 189
SECOND_HALF_START_DAY = WINTER_OFFER_END_DAY + 1     # 197
SECOND_HALF_END_DAY   = CLUB_SEASON_END_DAY          # 300

# [2026-09 신설, 신민용 리포트 20번: "슈퍼컵이 잡힌 상황에서 라리가 뒤에
# 휴식이 있어야 하는데 그냥 바로 슈퍼컵을 해버리는 경우가 있던데 —
# 7/16 슈퍼컵, 7/20 리그 경기, 7/21 슈퍼컵 결승. 7/18 7/19일에 리그를
# 넣으면 해결인데 이게 안 되는 거 같은데?"]
#
# 리그 후반기가 시작하는 주(SECOND_HALF_START = 29주차, 197~203일 = 7/16~7/22)가
# **대륙 슈퍼컵이 열리는 바로 그 주**다(super_cup_engine.SC_START_WEEK =
# constants.SECOND_HALF_START). 그래서 같은 주에 리그 경기와 슈퍼컵
# 준결승·결승이 동시에 들어가고, 그 주 7일 안에서 날짜를 어떻게 골라도
# 양 팀 리그 일정을 동시에 피할 수 없는 경기가 남는다 — 슈퍼컵 쪽에서
# 경기별로 최선의 날을 고르도록 이미 고쳤지만(_assign_sc_sf_days /
# _assign_sc_final_days) 그것만으로는 구조적으로 0이 안 됐다
# (실측: 4개 대륙 16경기 중 4경기가 리그 다음날에 걸림).
#
# 그래서 신민용님이 짚어주신 두 번째 해법("리그를 그 주에서 빼거나 다른
# 날에 넣는다")을 택한다: **리그 후반기 시작을 한 주 뒤로 미뤄** 슈퍼컵
# 주를 리그 경기가 없는 주로 만든다. 슈퍼컵 주차(SC_START_WEEK)는 그대로
# 29주차이고 리그만 30주차부터 시작하므로, 슈퍼컵은 리그와 절대 겹칠 수
# 없게 된다.
#
# ── 실측해보고 채택하지 않은 이유 (신민용 판단 대기) ──────────
# 한 주 미루기(+DAYS_PER_WEEK)를 실제로 구현해 2시즌 헤드리스로 측정했다.
# 슈퍼컵 쪽은 완벽해진다:
#     슈퍼컵 주 리그 경기        4,945건 → 0건
#     대륙슈퍼컵 휴식일 미확보        4건 → 0건 (리그와 최소 거리 2~12일)
#     리그 연속 출전 위반           0건 → 0건 (변화 없음)
# 그런데 **3·4부컵이 더 나빠진다**. 후반기 구간이 104일 → 97일로 줄면서
# 3·4부 리그(10~12팀 다전제라 구간을 꽉 채우는 쪽)의 일정이 촘촘해지고,
# 컵 라운드 주차(32·34·36·38·40·42·43주)에 리그 경기가 2개 들어가는
# (팀,주) 비율이 올라간다:
#     컵 라운드 주차에 리그 2경기 이상   26.1% → 32.9%
#     3·4부컵 + 리그 이틀 연속          865건 → 1,380건 (+515)
# 총 위반 수로는 869건 → 1,380건이라 오히려 손해다(둘 다 '같은 날 2경기'는
# 0건 유지). 그래서 기본값은 미루지 않는 쪽(= 기존과 동일)으로 둔다.
#
# 다른 후보도 막혀 있다: 리그가 없는 주(25~28주차, 겨울 휴식기)는 이미
# **국가대표 경기**가 쓰고 있어서 슈퍼컵을 그쪽으로 옮길 수 없고, 시즌
# 종료일(300일)을 늘리는 것도 44주차 승강 플레이오프와 겹친다.
# 구멍을 며칠로 줄여도 비용은 "구간이 짧아진 일수"에 비례하므로 성질이
# 같다.
#
# 슈퍼컵 4경기(연 4개 대륙 × 1경기꼴)를 3·4부컵 515경기와 바꿀지는 값
# 판단이라, 바꾸고 싶으면 이 줄 끝에 ` + DAYS_PER_WEEK`만 붙이면 된다
# (다른 코드는 전부 이 상수 하나만 본다).
LEAGUE_SECOND_HALF_START_DAY = SECOND_HALF_START_DAY   # 197 (미루지 않음)

def round_to_day(rd: int, rounds_total: int, half_start_day: int, half_end_day: int,
                  offset: int = 0) -> int:
    """편도 라운드 인덱스(rd, 0-based)를 half_start_day~half_end_day 구간 안의
    날짜로 배치. rounds_total=1이면 구간 시작일 그대로 반환.

    [2026-07 수정] 이전엔 라운드 수와 무관하게 구간 전체(half_start~half_end)에
    '균등 분배'했다 — 그래서 팀이 적은 리그(예: 8팀=7라운드)는 라운드 간격이
    23일까지 벌어지는 등, 실제 축구와 전혀 다르게 한 달에 한 번꼴로만 경기가
    있는 비현실적인 일정이 나왔다(현실은 라운드 수와 무관하게 거의 매주 한
    경기씩). 이제는 간격을 최대 1주(7일)로 캡 씌운다:
      - 라운드가 적은(=팀 적은) 리그는 매주(7일 간격)로 경기하다가 그 시즌
        전반부 안에서 일찍 끝난다 (구간을 억지로 다 채우지 않음).
      - 라운드가 많은(=팀 많은) 리그, 예: 30팀=29라운드는 여전히 구간 전체를
        거의 다 채워야 해서 간격이 7일보다 좁아진다(약 5일 — 미드위크 경기가
        섞인 상위 리그처럼 촘촘한 일정, 기존과 동일).

    [2026-07 추가] offset — 대부분의 리그가 interval=7(1주 캡)로 수렴하다
    보니, half_start_day가 전 세계 모든 리그에 공유되는 하나의 상수라서
    사실상 '지구상의 모든 리그가 매주 정확히 같은 날짜에 개막/라운드를
    치른다'는 비현실적인 결과가 나왔다(예: 22일에 전 세계 동시 개막, 이후
    29일/36일/... 도 전부 동일). offset(보통 리그별 0~6 고정값)을 더해
    리그마다 그 리그의 '고정 요일'을 며칠 어긋나게 만든다 — 간격 패턴
    자체(매주 1회)는 그대로 유지하면서, 리그마다 실제로 다른 날짜에
    경기가 열리게 분산시킨다.

    [2026-07 버그 수정] offset을 마지막에 그냥 더하기만 하면(구간 폭은
    그대로 두고 매 라운드 날짜에 +offset), 라운드 수가 많아 간격이 안
    잘리는 리그(interval이 캡에 안 걸리는 경우)의 '마지막 라운드'가
    half_end_day를 offset만큼 넘어가버렸다 — 그러면 그 다음 다리(leg)의
    첫 라운드 날짜 구간을 침범해서 같은 팀이 겹쳐 뛰는 충돌이 생겼다.
    이제는 offset을 구간 '시작점'에 반영해서(eff_start = half_start_day
    + offset) 구간을 그만큼 뒤에서 시작하도록 하고, 구간 '끝점'은
    half_end_day 그대로 고정한다 — 간격(interval)이 이 줄어든 구간
    기준으로 재계산되므로, 라운드가 몇 개든 offset이 몇이든 마지막
    라운드는 항상 half_end_day를 넘지 않는다(수학적으로 보장됨).
    """
    eff_start = half_start_day + offset
    if rounds_total <= 1:
        return eff_start
    even_interval = (half_end_day - eff_start) / (rounds_total - 1)
    interval = min(DAYS_PER_WEEK, even_interval)
    return eff_start + round(rd * interval)


def league_day_offset(league_id: int) -> int:
    """리그별 고정 요일 오프셋(0~DAYS_PER_WEEK-1). 리그 id 기반 결정론적 값이라
    같은 리그는 시즌이 바뀌어도 항상 같은 오프셋을 받는다(재현 가능성 유지).
    소수(7과 서로소인 3)를 곱해 인접한 league_id끼리도 값이 뭉치지 않게 한다.
    """
    return (int(league_id) * 3) % DAYS_PER_WEEK


# ── 라운드 내부 요일 분산 (2026-07 추가) ────────────────────────
# 실제 프리미어리그도 "1라운드"가 하루에 다 열리지 않는다 — 토요일에 몇
# 경기, 일요일에 몇 경기, 월요일 나이트게임 하나 이런 식으로 한 라운드가
# 보통 토~화 사이 4일 정도에 걸쳐 흩어진다. round_to_day()는 그 라운드의
# '기준일'만 잡아주므로, 실제 경기별 날짜는 이 함수로 그 기준일 근처
# 며칠에 걸쳐 흩뿌린다.
def round_match_days(rd: int, rounds_total: int, half_start_day: int, half_end_day: int,
                      n_matches: int, offset: int = 0, max_spread: int = 4) -> list:
    """한 라운드에 속한 n_matches개 경기 각각의 날짜 리스트(경기 순서 그대로)를
    반환한다. 기준일(round_to_day)부터 최대 max_spread일 안에 고르게 분산.
    다음 라운드 시작일을 침범하지 않도록, 라운드 간 간격(interval)보다 짧게
    스프레드를 자동으로 줄인다(라운드가 촘촘한 대형 리그일수록 스프레드가
    좁아짐 — 상위 리그가 미드위크 경기까지 섞여 촘촘한 것과 비슷한 느낌).

    [2026-07 버그 수정] 마지막 라운드(rd == rounds_total-1)는 기준일 자체가
    이미 half_end_day에 정확히 맞춰져 있는데, 거기에 스프레드를 더하면
    half_end_day를 넘어 '다음 다리(leg)'의 첫 라운드 날짜 구간까지
    침범했다 — 그 결과 같은 팀이 (이번 다리 마지막 라운드 상대)와
    (다음 다리 첫 라운드 상대)를 같은 날 동시에 뛰어야 하는 겹침이
    생겼다. half_start_day~half_end_day 범위로 항상 클램프해서 방지한다
    (막판 며칠 매치가 half_end_day 하루에 살짝 더 몰릴 수는 있지만,
    경계를 넘어 다음 다리와 충돌하는 것보다는 훨씬 안전하다).
    """
    base_day = round_to_day(rd, rounds_total, half_start_day, half_end_day, offset=offset)
    if n_matches <= 1:
        return [min(max(base_day, half_start_day), half_end_day)] * max(n_matches, 0)
    if rounds_total <= 1:
        interval = max_spread
    else:
        eff_start = half_start_day + offset
        even_interval = (half_end_day - eff_start) / (rounds_total - 1)
        interval = min(DAYS_PER_WEEK, even_interval)
    # 다음 라운드 기준일을 절대 못 넘게: 스프레드 폭은 interval보다 항상 좁게.
    # [2026-07 버그 수정] int(interval)을 그대로 스프레드 상한으로 쓰면, 라운드
    # 간격이 소수(예: 4.93일, 팀 30개 같은 대형 리그)일 때 누적 반올림
    # 오차로 이번 라운드의 스프레드 끝자락이 바로 다음 라운드 시작일과
    # 맞닿거나 겹치는 경우가 실제로 있었다(같은 팀이 이틀 연속 겹쳐 뛰는
    # 버그로 이어짐). 안전 마진 1일을 항상 남겨서 방지한다.
    spread = max(1, min(max_spread, n_matches, int(interval) - 1))
    days = [base_day + (i * spread) // n_matches for i in range(n_matches)]
    return [min(max(d, half_start_day), half_end_day) for d in days]


def final_round_day(rd_second_last: int, rounds_total: int, half_start_day: int, half_end_day: int,
                     n_matches_second_last: int, offset: int = 0, max_spread: int = 4,
                     buffer_days: int = 2) -> int:
    """시즌 마지막 라운드는 전 구단이 한날한시에 치러야 공정하다(순위/강등이
    걸린 마지막 라운드에 다른 경기 결과를 보고 뛸 수 있으면 안 됨) — 그래서
    스프레드 없이 단 하루로 고정한다. 그 하루는 '모든 팀이 (마지막 라운드
    직전) 자기 경기를 1개씩만 남긴 시점' — 즉 마지막에서 두 번째 라운드가
    스프레드로 인해 가장 늦게 끝나는 날 — 로부터 buffer_days일 뒤로 잡는다.
    이렇게 하면 그 라운드에서 가장 늦게(스프레드 마지막 날) 뛴 팀도 최소
    buffer_days일은 쉬고 마지막 라운드를 맞이한다(이틀 연속 경기 방지)."""
    prev_days = round_match_days(rd_second_last, rounds_total, half_start_day, half_end_day,
                                  n_matches_second_last, offset=offset, max_spread=max_spread)
    last_day_all_have_one_left = max(prev_days) if prev_days else half_start_day
    return last_day_all_have_one_left + buffer_days


# ── 소규모 리그 "다전제" 확장 (2026-07 추가) ────────────────────
# [문제] 기존엔 모든 리그가 팀 수와 무관하게 왕복 2전(더블 라운드로빈)
# 하나뿐이었다. 라운드 간격을 최대 1주(7일)로 캡 씌우다 보니(비현실적인
# 한 달 간격 방지), 라운드 자체가 적은 소규모 리그(예: 8팀=7라운드)는
# 시즌 전체가 훨씬 일찍 끝나버렸다 — 30팀 리그가 5월까지 하는데 8팀
# 리그는 2월에 끝나는 식으로 3개월 넘게 격차가 났다.
# [해법] 실제 K리그1(12개 팀, 서로 3번씩 붙어 33라운드)처럼, 팀이 적을수록
# 서로 더 여러 번(다전제) 붙게 한다. 기존 '왕복 2전' 구조(상반기 1다리 +
# 하반기 반전 1다리)를 그대로 '사이클' 단위로 재사용 — 시즌 전체 기간을
# N개 사이클로 나누고, 사이클 하나당 기존 왕복 2전을 통째로 반복한다.
# 그래서 새 코드를 안 만들고 기존 라운드 스프레드·오프셋·마지막 라운드
# 동시진행 로직을 사이클마다 그대로 재사용할 수 있다.
TARGET_ROUNDS_PER_LEG = 19   # 20팀 리그의 라운드 수(=19)를 기준점으로 삼음

# [2026-08 재설계, 신민용 확정: "round(19/(n-1)) 반올림 때문에 13팀→48경기,
# 14팀→26경기처럼 팀 수 경계마다 불규칙한 절벽이 생긴다"] 예전 방식은
# 20팀 기준 라운드 수를 거꾸로 역산하다 보니 매끄럽지 않은 계단이 생겼다.
# 대신 "팀 수 구간별 고정 다전제 배수" 표로 바꿔서, 절벽이 딱 두 지점
# (13→14팀: 다전제→왕복, 24→25팀: 왕복→단판)에만 생기게 하고 나머지
# 구간은 항상 매끄럽게 4경기씩만 늘어난다. 이 두 절벽도 실제 축구에서
# "왕복리그/단판리그 포맷이 갈리는 지점"과 같은 성격이라 정상이다.
# 25팀 이상은 legs=1(단판, 전 팀이 서로 딱 1번씩만) — _build_league_
# schedule_rows의 is_single_round 분기가 이 경우를 별도 처리한다.
def legs_for_team_count(n: int, target: int = TARGET_ROUNDS_PER_LEG) -> int:
    """총 맞대결 횟수. legs=1이면 단판(왕복 아님) — 그 외는 전부 짝수
    (기존 '왕복 2전 사이클' 구조 재사용).
    예: 7팀 이하→6전, 8~13팀→4전, 14~24팀→2전(기존과 동일), 25팀 이상→1전(단판)."""
    if n <= 1:
        return 2
    if n <= 7:
        return 6
    if n <= 13:
        return 4
    if n <= 24:
        return 2
    return 1

def season_cycle_windows(n_cycles: int, week_weights=None, year=None, start_day=None):
    """[2026-07 재설계, 중간 휴식기 도입] 예전엔 CLUB_SEASON_START_DAY~
    END_DAY(22~300) 전체를 통짜로 n_cycles개로 나눴는데, 이러면 중간
    휴식기(WINTER_OFFER_START_DAY~END_DAY, 190~217)를 관통하는 라운드가
    생길 수 있다 — 그 구간엔 경기가 없어야 하므로 이건 버그가 된다.

    그래서 이제 시즌을 휴식기 기준으로 두 풀로 미리 나눠둔다:
      pre_pool  (22~189)  — 모든 사이클의 1다리(h1)는 여기서만 배정
      post_pool (218~300) — 모든 사이클의 2다리(h2)는 여기서만 배정
    각 풀 안에서 사이클 수(n_cycles)만큼 다시 균등 분할한다(사이클이
    여러 개인 소규모 다전제 리그, 예: 8팀 3사이클 대응). 이러면 어떤
    다리/라운드도 휴식기 내부를 침범할 수 없다 — 풀 경계 자체가 이미
    휴식기를 피해서 그어져 있기 때문.

    사이클이 1개(legs=2, 대부분의 팀 수)면 h1=pre_pool 전체,
    h2=post_pool 전체가 되어 "1다리=전반기, 2다리=후반기, 그 사이에
    휴식기" 라는 가장 직관적인 형태로 자연스럽게 떨어진다.

    [2026-07 이전 버그 수정, 유지] 사이클 경계가 겹쳐서 같은 팀이 같은
    날 두 번 배정되던 문제 — 첫 구간을 뺀 나머지는 이전 구간 끝난
    다음날부터 시작해서 경계일이 안 겹치게 하는 방식은 각 풀 내부에도
    동일하게 적용한다.

    [2026-09 버그수정, 신민용 리포트 20번 계측 중 발견 — 실측 136건]
    "다음날부터 시작"(+1)은 같은 날 겹침만 막고 '이틀 연속 경기'는 그대로
    남겼다. 실측(3시즌 헤드리스, 10~12팀 리그 전부):
        덴마크 수페르리가 등 12팀 리그 — 1사이클 2다리 마지막 라운드가
        창 끝날(249일)에 클램프돼 6경기가 한날에 몰리고, 2사이클 2다리
        첫 라운드가 바로 다음날(250일)에 시작 → 4팀이 249·250 연속 출전.
    원인: 한 다리의 마지막 라운드는 round_match_days의 클램프로 창
    끝날(w_end)에 정확히 붙고, 다음 다리 첫 라운드는 창 시작일(w_start)
    부터 시작하므로, 두 창이 하루 차이로 붙어 있으면 반드시 이틀 연속
    경기가 나온다(하반기 풀은 창이 좁아 간격 캡(7일)에 안 걸려서 마지막
    라운드가 항상 w_end에 정확히 붙는다 — 그래서 상반기 경계보다 하반기
    경계에서 훨씬 자주 터진다).
    이제 다음 구간을 MIN_MATCH_DAY_GAP만큼 뒤에서 시작해 "다리가 바뀔
    때도 최소 하루는 쉰다"를 창 경계 자체로 보장한다 — 다리 '안'의
    라운드 간격은 round_match_days가 이미 보장하고 있으므로(스프레드
    폭 < 라운드 간격), 이 한 줄로 리그 일정의 연속 출전이 구조적으로
    사라진다.
    """
    # [2026-12-13] start_day — 나라·부수별 리그 시작일(league_start_day). None이면 예전과 같은 22일.
    pre_start, pre_end   = (CLUB_SEASON_START_DAY if start_day is None else int(start_day)), WINTER_OFFER_START_DAY - 1
    # [2026-09 수정, 신민용 리포트 20번] 후반기 시작을 휴식기 다음날이 아니라
    # LEAGUE_SECOND_HALF_START_DAY로 잡는다 — 그 한 주(슈퍼컵 주)를 리그
    # 경기가 없는 주로 비워두기 위함. 자세한 근거·실측은 그 상수 주석 참고.
    post_start, post_end = LEAGUE_SECOND_HALF_START_DAY, CLUB_SEASON_END_DAY

    def _split_pool(pool_start, pool_end, n):
        total = pool_end - pool_start
        span = total / n
        bps = [pool_start + round(i * span) for i in range(n + 1)]
        bps[-1] = pool_end  # 마지막 경계는 항상 그 풀의 끝날
        out = []
        for i in range(n):
            s = bps[i] if i == 0 else bps[i] + MIN_MATCH_DAY_GAP
            e = bps[i + 1]
            # 사이클이 많고 풀이 좁으면(이론상) 구간이 뒤집힐 수 있다 —
            # 그 경우엔 최소 1일 구간으로 눌러서 방어한다.
            out.append((s, max(s, e)))
        return out

    # [2026-10 신설] A매치 기간(AMATCH_CLUB_BLACKOUTS) — 풀 경계를 "가상
    # 달력"(금지일 제거) 기준으로 바꾼다. 반환되는 창은 가상일이므로 호출부
    # (game_engine._build_league_schedule_rows)가 최종 날짜를
    # club_day_from_virtual()로 실제일로 펼쳐야 한다. 금지 구간이 없으면
    # 가상일 = 실제일이라 기존과 완전히 같다. week_weights는 리그별 컵 주
    # 완화(LEAGUE_CUP_RELIEF_*)용 {주: 가중치} — 없으면 기존과 같다.
    for _bd in (pre_start, pre_end, post_start, post_end):
        if is_club_blackout_day(_bd, year):
            raise ValueError(f"A매치 금지 구간이 리그 풀 경계일({_bd})을 덮는다")
    pre_start, pre_end = (club_virtual_day(pre_start, week_weights, year),
                          club_virtual_day(pre_end, week_weights, year))
    post_start, post_end = (club_virtual_day(post_start, week_weights, year),
                            club_virtual_day(post_end, week_weights, year))

    h1_windows = _split_pool(pre_start, pre_end, n_cycles)
    h2_windows = _split_pool(post_start, post_end, n_cycles)
    return [(h1s, h1e, h2s, h2e)
            for (h1s, h1e), (h2s, h2e) in zip(h1_windows, h2_windows)]

def day_to_week(day: int) -> int:
    """일자를 기존 week 체계로 역산 (1~52로 클램프)."""
    w = (day - 1) // DAYS_PER_WEEK + 1
    return max(1, min(52, w))


def week_to_day(week: int) -> int:
    """week 체계를 day로 정방향 변환 — 그 주의 첫째 날.
    (day_to_week의 역함수. INTL_GROUP_WEEKS 등 기존 week 상수를
    tournament_start_day 앵커로 쓸 때 사용)"""
    return (week - 1) * DAYS_PER_WEEK + 1

# ── 실제 달력(월/일) 표시용 ────────────────────────────────────
# [2026-07 수정] 1일차 = 8월 1일로 했던 걸 1월 1일로 되돌렸다 — 시즌
# 진행(day 1~364)이 그대로 그 시즌 연도(season_year) 하나 안에 전부
# 들어가서, 연도 넘어가는 계산(day_to_calendar_year_offset)이 필요 없어져
# 더 깔끔하다(요청: "1주차를 2000-01-01으로, 날짜만 달라지고 하루하루
# 진행되는 로직은 동일"). 게임 내부 로직(day/week, CLUB_SEASON_START_DAY
# 등 시즌 구간 상수)은 이 표시와 완전히 무관하게 그대로 1~364 정수로
# 동작 — 이건 순수 화면 표시용 변환일 뿐이다.
_CALENDAR_MONTH_ORDER  = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]
_CALENDAR_MONTH_LENGTH = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 30]  # 합계 364(12월만 30일로 1일 축소)

def day_to_calendar_date(day: int):
    """day(1~364) → (월, 일) 튜플. 1월 1일 = 1일차."""
    d = ((day - 1) % 364)
    for month, length in zip(_CALENDAR_MONTH_ORDER, _CALENDAR_MONTH_LENGTH):
        if d < length:
            return (month, d + 1)
        d -= length
    return (7, 30)   # 방어적 폴백 (도달할 일 없음)

def day_to_date_str(day: int) -> str:
    """day → '8월 1일' 형식 문자열."""
    m, d = day_to_calendar_date(day)
    return f"{m}월 {d}일"

# [2026-07 수정] 이제 1일차=1월 1일이라 시즌(1~364일) 전체가 항상
# season_year 한 해 안에 다 들어간다 — 그래서 연도 보정이 더는 필요 없다
# (예전엔 8월 시작이라 1~7월 구간에 +1년이 필요했음). 함수는 다른 코드와의
# 호환을 위해 그대로 남겨두되 항상 0을 반환한다.
def day_to_calendar_year_offset(day: int) -> int:
    """항상 0 — 시즌이 1월 1일에 시작해 그 해 안에서 끝나므로 연도 보정 불필요."""
    return 0

def day_to_full_date_str(season_year: int, day: int) -> str:
    """day → 'season_year년 월 일' 전체 문자열."""
    yr = season_year + day_to_calendar_year_offset(day)
    return f"{yr}년 {day_to_date_str(day)}"

def day_to_iso_date_str(season_year: int, day: int) -> str:
    """day → 'YYYY-MM-DD' 형식 문자열. 커리어/은퇴창 등에서 'N주차' 대신
    실제 날짜를 보여줄 때 쓴다 (2026-07 신설, 신민용 요청)."""
    yr = season_year + day_to_calendar_year_offset(day)
    m, d = day_to_calendar_date(day)
    return f"{yr:04d}-{m:02d}-{d:02d}"

def week_to_iso_date_str(season_year: int, week: int) -> str:
    """day 컬럼이 없는(구버전 세이브 등) 경기 기록을 위한 폴백 —
    그 주의 첫째 날로 근사한 날짜를 반환한다."""
    day = (week - 1) * DAYS_PER_WEEK + 1
    return day_to_iso_date_str(season_year, day)

def week_to_iso_date_str_end(season_year: int, week: int) -> str:
    """기간 표시용 '종료일' — 그 주의 마지막 날짜를 반환한다.
    [2026-07 버그수정, 신민용 리포트: "같은 주에 입단·이적하면
    2001-01-01~2001-01-01처럼 시작=종료로 찍힌다, 2001-01-01~2001-01-07
    이어야 한다"] week_to_iso_date_str()는 항상 그 주의 첫째 날을
    반환하므로, 재직 '기간' 표시에서 종료일에도 그대로 쓰면 같은 주
    안에서 시작과 종료가 같은 날로 보인다. 종료일은 그 주가 끝나는
    마지막 날(7일째)로 잡아야 "그 주까지 재직했다"는 의미가 정확히
    전달된다."""
    day = week * DAYS_PER_WEEK
    return day_to_iso_date_str(season_year, day)


def add_days_to_iso_date_str(season_year: int, day: int, add_days: int) -> str:
    """[2026-08 신설, 부상 이력용] (season_year, day) 기준에서 add_days만큼
    뒤의 날짜를 ISO 문자열로. day는 current_day처럼 큰 누적값일 수 있어서
    (연초로 리셋되지 않음) 실제 datetime을 쓰지 않는다 — 이 게임 캘린더는
    1년=364일(실제 그레고리력 365/366일과 다름)이라 Python datetime으로
    계산하면 여러 해가 지날수록 오차가 누적된다. 대신 day_to_calendar_date가
    쓰는 것과 동일한 364일 경계 기준으로 몇 번째 해로 넘어가는지만 직접
    계산해서 season_year를 그만큼 보정한다."""
    year_blocks_before = (day - 1) // 364
    total_day = day + add_days
    year_blocks_after = (total_day - 1) // 364
    year_offset = year_blocks_after - year_blocks_before
    return day_to_iso_date_str(season_year + year_offset, total_day)


def iso_date_str_to_absolute_day(iso_str: str) -> int:
    """[2026-08 신설, 재발 취약기 판정용] 'YYYY-MM-DD' -> 절대 일수
    (연도*364 + 그 해의 며칠째). 이 함수로 변환한 값끼리만 대소 비교가
    유효하다(예: 취약기 만료일이 지났는지 판정) — 이 게임 캘린더가
    1년=364일이라 실제 그레고리력 날짜 차이 계산과는 안 맞음."""
    y, m, d = map(int, iso_str.split("-"))
    day_of_year = d
    for month, length in zip(_CALENDAR_MONTH_ORDER, _CALENDAR_MONTH_LENGTH):
        if month == m:
            break
        day_of_year += length
    return y * 364 + day_of_year

# ── 기존(주 단위) 코드와의 호환용 파생값 ──────────────────────────
# game_engine.py 등 아직 'week' 정수로 시즌 구간을 비교하는 코드가 많아서,
# 위 day 상수들로부터 주차를 역산해 그대로 제공한다. 이 값들 자체를
# 직접 바꾸지 말고 위 *_DAY 상수를 바꾸면 여기로 자동 반영된다.
FIRST_HALF_START  = day_to_week(FIRST_HALF_START_DAY)    # 4주
SECOND_HALF_START = day_to_week(SECOND_HALF_START_DAY)    # 32주 (중간 휴식기 반영)

SEASON_PHASES = {
    "preseason1":  (day_to_week(CLUB_PRESEASON_START_DAY), day_to_week(CLUB_PRESEASON_END_DAY)),
    "first_half":  (FIRST_HALF_START, day_to_week(FIRST_HALF_END_DAY)),
    "second_half": (SECOND_HALF_START, day_to_week(CLUB_SEASON_END_DAY)),
    "postseason":  (day_to_week(INTL_OFFSEASON_START_DAY), 52),   # = 국제대회 전용 구간
}

# 국제대회 윈도우 — 클럽 시즌과 완전히 안 겹치는 전용 비시즌(301~364일=44~52주)
# 전체를 사용. 월드컵은 조별리그+토너먼트, 대륙컵/예선도 전부 이 안에서 진행.
#
# [2026-07 승강 플레이오프 도입, 캘린더 재설계] 원래는 INTL_OFFSEASON_WEEK_START
# (44주)가 곧 소집 주(INTL_CALLUP_WEEK)였다 — 그 주엔 실제 경기가 없고
# "국가대표 소집!" 로그만 뜨는 순수 버퍼 주였다. 승강 PO를 넣으면서 이 44주를
# PO 전용 주로 쓰기로 했고, 원래 있던 "소집 주"는 그대로 없애지 않고 PO
# 바로 다음 주(45주)로 옮겼다 — 새 이벤트를 만든 게 아니라 기존 소집
# 이벤트가 원래 하려던 역할(경기 없이 대표팀 합류를 준비하는 한 주)을 PO
# 때문에 밀려난 자리에서 되찾은 것뿐이다. 이 아래로 파생되는 GROUP_WEEKS/
# KO_WEEKS는 전부 INTL_CALLUP_WEEK 기준 상대값이라 자동으로 함께 밀린다
# (club_world_cup_engine.CWC_START_DAY 등도 마찬가지로 자동 반영).
#
#   44주 = 승강 플레이오프 (아직 미구현 — 그 전까지는 그냥 빈 주)
#   45주 = 국가대표 소집 (기존 이벤트, 경기 없음)
#   46주 = 조별리그 시작
INTL_OFFSEASON_WEEK_START = day_to_week(INTL_OFFSEASON_START_DAY)   # 44
INTL_OFFSEASON_WEEK_END   = 52
PLAYOFF_WEEK      = INTL_OFFSEASON_WEEK_START                        # 44 — 승강 PO 전용 주
INTL_CALLUP_WEEK  = INTL_OFFSEASON_WEEK_START + 1                    # 45 — 소집/조 추첨
INTL_GROUP_WEEKS  = (INTL_CALLUP_WEEK + 1, INTL_CALLUP_WEEK + 3)   # 조별리그 3경기 (46~48)
INTL_KO_WEEKS     = (INTL_CALLUP_WEEK + 4, INTL_OFFSEASON_WEEK_END)   # 16강~결승 (49~52)

# [2026-09 신설] 랭킹 평가전(power_eval) — 클럽월드컵 해 25주(발탁/조추첨)
# 진입 시 생성, 첫 매치데이는 26주(day176). game_engine._advance_week의
# "POWER_EVAL_CALLUP_WEEK 진입 시 start_power_eval_if_needed 호출" 훅과
# intl_engine._create_power_eval_tournament의 그룹전 시작일 계산에서
# 참조한다 — 두 파일에 이미 있던 import가 정의를 찾지 못해 발생한
# ImportError를 여기서 해소한다(신민용 리포트: 지연 탭 진입 시 크래시).
POWER_EVAL_CALLUP_WEEK = 25
POWER_EVAL_GROUP_START_DAY = week_to_day(26)   # 176

# 오퍼(이적시장) 구간 — [2026-07 확장] 비시즌 3개 구간(프리시즌/중간
# 휴식기/국제 오프시즌) 전부에서 오퍼가 온다. 자동 오퍼 팝업은 이 구간
# 안(in_zone)일 때만 뜬다 (ui/center_panel.py 참고).
#
# [2026-08 버그수정, 신민용 리포트: "오퍼가 44주(PLAYOFF_WEEK)부터 오는데
# 내 팀이 승강 플레이오프에 걸리면 충돌 안 나?"] 정확한 지적 — 자동 오퍼
# 팝업은 모달(dlg.exec())이라 뜨는 동안 진행 자체를 막는데, 44주는 바로 그
# PO 경기가 실제로 열리는 주(위 PLAYOFF_WEEK 설명 참고)라 PO 경기를
# 진행해야 하는 그 주에 오퍼 모달이 끼어들 수 있었다. 국제 오프시즌 쪽
# 오퍼 시작을 PO 다음 주인 INTL_CALLUP_WEEK(45주 — 원래도 "경기 없는
# 순수 버퍼 주"로 설계돼 있던 주)로 한 주 늦춘다 — PO가 없는 팀도 이
# 버퍼 주엔 어차피 아무 경기가 없으니 손해가 없고, PO가 있는 팀은 더 이상
# 겹치지 않는다.
# [2026-11-01 신민용 승인 — 프리시즌 오퍼 1주차 제한]
# 프리시즌(1~3주) 자체는 그대로 두고, 오퍼·무소속 입단이 가능한 주만 1주차로 줄인다 — 2~3주차에
# 입단·이적이 다시 열리면 "1주차 입단 → 2주차 다른 팀 오퍼 수락"으로 밀려난 AI 선수만 사라지고
# 팀 간 이동만 남는 꼬임이 생긴다. 겨울 이적시장·국제 오프시즌 구간은 그대로.
PRESEASON_OFFER_LAST_WEEK = 1
# [2026-11-13 신민용 확정: "시즌 시작 전에 미리 합류해 팀과 합 맞출 시간을"] 내 선수 예약 이적·임대가 실제로
# 실행되는 주(이동 시점). 예전엔 상반기 시작(4주)·하반기 시작(29주)이었다.
#   · 프리시즌: 오퍼·입단은 1주차뿐이라 그 바로 다음 주(2주)에 이동.
#   · 겨울: 오퍼 수락은 25~26주까지(아래 OFFER_ZONES), 27주에 이동 — 하반기(29주) 전 2주 합류.
# 반 시즌 임대의 상반기 끝 복귀도 27주. AI 겨울 이적시장(29주)·상/하반기 기록 분리는 그대로.
MY_PRESEASON_MOVE_WEEK = PRESEASON_OFFER_LAST_WEEK + 1   # 2
MY_WINTER_MOVE_WEEK = 27
OFFER_ZONES = [
    (day_to_week(CLUB_PRESEASON_START_DAY), PRESEASON_OFFER_LAST_WEEK),                # 프리시즌(오퍼·입단은 1주차만)
    (day_to_week(WINTER_OFFER_START_DAY),   MY_WINTER_MOVE_WEEK - 1),                  # 중간 휴식기(오퍼 수락 25~26주, 27주 이동)
    (INTL_CALLUP_WEEK,                       52),                                        # 국제 오프시즌(PO 다음 주부터)
]

# [2026-09 신설, 신민용+GPT 협업 확정: "강팀 오퍼가 너무 잦다"] SS/S(1·2부)·
# A(1부) 26명 고정 팀들은 예전엔 전부 항상 26명이라 OVR 마진만 맞으면
# 전 세계 강팀 어디서든 오퍽가 뜰 수 있었다. 이제 이 팀들 중 일부만
# 매 시즌 "1자리 빈(25명)" 상태로 만들어서, 그 빈자리가 있는 팀만
# ai_lifecycle._roll_offer_vacancy_teams()가 골라 game_engine.
# generate_offers()의 오퍼 후보에 남긴다 — 26명 꽉 찬 팀은 자동 제외.
# 리그마다 이번 시즌 "빈자리 팀 비율"을 이 범위에서 랜덤으로 하나 뽑는다
# (0%면 그 리그는 이번 시즌 강팀 오퍼가 아예 없음, 35%면 꽤 여러 팀).
OFFER_VACANCY_LEAGUE_PCT_RANGE = (0.0, 0.35)
# 빈자리로 뽑힐 팀을 정할 때, 팀을 "상위권/중위권/하위권" 3그룹으로 나눠
# 그룹별 가중치로 추첨한다(가중치가 클수록 그 시즌 빈자리가 생기기 쉬움) —
# 하위권일수록 자주, 명문/강팀일수록 드물게(완전히 0은 아님) 빈자리가
# 생겨야 "강팀 오퍼는 희귀해지되 아예 사라지진 않는다"는 목표에 맞다.
OFFER_VACANCY_RANK_WEIGHT = {"top": 10, "mid": 30, "bottom": 60}
# 상위권 판정 = 명문팀(data.prestige_clubs.is_prestige) OR 전 시즌 그 리그
# 순위가 상위 OFFER_VACANCY_TOP_PCT 이내. 명문팀은 성적과 무관하게 항상
# 상위권 취급(레알 마드리드가 전 시즌 8위여도 여전히 상위권) — 반대로
# 비명문팀이 전 시즌 돌풍으로 상위 20%에 들면 그 시즌만 상위권 취급.
# 나머지(명문도 아니고 상위 20%도 아닌 팀)는 그다음 OFFER_VACANCY_MID_PCT만큼
# 중위권, 남는 팀은 전부 하위권.
OFFER_VACANCY_TOP_PCT = 0.20
OFFER_VACANCY_MID_PCT = 0.50

# [2026-08 신설, 신민용 확정: 세계기록실 "국가 검색" 탭] intl_tournaments.kind
# 값 → 화면 표시 라벨/짧은 글리프. 국가별 우승 집계(world_browser.
# get_country_trophy_summary 등)가 이 kind 값 기준으로 GROUP BY 하므로,
# 나중에 대회 종류가 늘어나도(예: 컨페더레이션스컵, 네이션스리그 등) 실제
# 대회 생성 코드에서 intl_tournaments.kind에 새 값만 쓰면 집계에는 자동으로
# 잡힌다 — 다만 화면에 예쁜 한글 라벨/이모지로 보이게 하려면 여기에 한 줄만
# 추가하면 된다(안 추가해도 kind 원문 그대로 표시되니 깨지지는 않음).
INTL_TOURNAMENT_KIND_LABELS = {
    "world":     "🌐 월드컵",
    "continent": "🎖 대륙컵",
    "wc_qual":   "🎫 월드컵 예선",
    "region":    "🌏 지역컵",
    # [2026-08 버그수정, 신민용 리포트: "2000년에 '유로 유럽 예선'이라고
    # 뜨는데 유로가 아니라 유럽 네이션스컵 예선이다"] 이 버그를 고칠 때
    # 대회명(intl_engine._create_qual_tournament의 _qual_full_name)은
    # "{year} 유럽 네이션스컵 예선"으로 바로잡았는데, 바로 옆 "종류" 칸에
    # 쓰이는 이 라벨은 그대로 "유로 예선"으로 남아있어서 같은 화면 안에서
    # 이름-종류가 서로 모순됐다. wc_qual이 "continent"가 아니라 "world"의
    # 예선이라는 걸 라벨로 그대로 보여주듯, cont_qual도 "continent"(대륙컵)
    # 의 예선이라는 카테고리를 보여줘야 맞다 — "유로"라는 특정 대회 브랜드는
    # 본선 단계에서만(effective_kind="euro") 쓰고, 예선 단계는 대회명 칸에
    # 이미 "유럽 네이션스컵 예선"으로 정확히 나오므로 종류 칸까지 겹쳐서
    # "유로"를 또 넣을 필요가 없다.
    "cont_qual": "🎫 대륙컵 예선",
    # [2026-08 신설] DB엔 kind='continent'로 같이 저장되지만(유로도 대륙컵과
    # 100% 동일한 조편성/선발 로직을 쓰는 대회라 kind를 안 나눔), 화면
    # 표시/필터링에서는 name으로 구분한 "유효 종류"(world_browser._effective_kind)
    # 로 이 라벨을 따로 쓴다 — DB의 실제 kind 값은 아님, 표시 전용.
    "euro":      "⚡ 유로",
    # [2026-08 신설, 신민용 리포트: "유로(EURO) 예선인데 종류가 대륙컵
    # 예선으로 뜬다"] cont_qual은 유럽 전용으로만 생성되는 대회라서(다른
    # 대륙은 아직 이 경로를 안 탐 — intl_engine._create_qual_tournament
    # 참고) 항상 유로 예선이다. world_browser._effective_kind가 cont_qual을
    # 이 "euro_qual" 유효 종류로 매핑해서 여기 라벨을 쓰게 한다 — 위의
    # "cont_qual" 원본 라벨은 그대로 두되(다른 코드가 kind 원문 그대로
    # 참조할 수 있으므로 하위 호환용으로 유지), 실제 화면은 effective_kind
    # 우선이라 이 라벨이 보인다.
    "euro_qual": "🎫 유로 예선",
    # [2026-09 신설, 신민용 리포트: "영국령 버진아일랜드는 북미팀인데
    # 2001 유로 예선이라고 뜬다"] cont_qual이 유럽 전용이던 시절에 만든
    # 위 euro_qual 매핑은 "cont_qual + 지역컵 주기 연도"면 무조건 유로
    # 예선으로 단정했는데, 2026-09에 골드컵(북미) 예선이 같은 kind로
    # 추가되면서 북미 대회까지 "유로 예선"으로 잘못 라벨링됐다(대회명
    # 칸에는 "2001 골드컵 예선"으로 제대로 떠서 같은 줄 안에서 이름과
    # 종류가 서로 모순됐다). 골드컵 예선 자체는 이제 폐지됐지만, 이미
    # 그 예선을 치른 기존 세이브의 과거 기록은 그대로 남아있으므로 이
    # 라벨이 필요하다 — world_browser._effective_kind가 대회명으로
    # 지역컵 티어 예선을 가려내 이 라벨을 쓴다.
    "region_qual": "🎫 지역컵 예선",
    # [2026-09 신설, 예선 4대륙 확장] 예전엔 cont_qual이 유럽 전용이라
    # 위 "cont_qual"/"euro_qual" 두 라벨로 충분했지만, 이제 네 대륙이
    # 전부 같은 kind로 예선을 치른다 — 종류 칸이 전부 "대륙컵 예선"으로
    # 뭉뚱그려지면 어느 대륙 예선인지 구분이 안 된다. kind 자체는
    # 'cont_qual' 그대로 두고(대회 판정 로직 불변), world_browser.
    # _effective_kind가 intl_tournaments.continent 컬럼을 보고 아래
    # 라벨로 갈라준다 — 대회명 문자열 추측이 아니라 컬럼 기준이라
    # 대회명이 바뀌어도 라벨이 틀어지지 않는다.
    # (유럽은 주기에 따라 유로 예선 / 유럽 네이션스컵 예선으로 더 갈린다.)
    "cont_qual_eu": "🎫 유럽 네이션스컵 예선",
    "cont_qual_am": "🎫 남북미 대륙컵 예선",
    "cont_qual_as": "🎫 아시안컵 예선",
    "cont_qual_af": "🎫 아프리카 네이션스컵 예선",
    # [2026-09 신설, 신민용 요청: "국가 검색 종류 칸에 power_eval이라고
    # 원문 그대로 뜨는데 친선전으로 뜨게 해달라"] GLYPHS에는 이미
    # power_eval/power_eval_extra 항목이 있었지만(위 주석 참고) 이 화면
    # 라벨 표(LABELS)엔 빠져 있었다 — ui/world_browser_window.py의
    # kind_label 계산이 LABELS.get(effective_kind, kind)라서 못 찾으면
    # kind 원문("power_eval")이 그대로 화면/기록복사에 노출됐던 것.
    # power_eval_extra(16개국 미만 나머지 밴드)도 사용자 입장에선 똑같은
    # "친선전"이므로 같은 라벨을 쓴다.
    "power_eval":       "📊 친선전",
    "power_eval_extra": "📊 친선전",
    # [2026-10 신설] U-23 올림픽 — 본선 🏅, 예선 🎫(다른 예선과 같은 표).
    "olympic":   "🏅 U-23 올림픽",
    "oly_qual":  "🎫 U-23 올림픽 예선",
}
INTL_TOURNAMENT_KIND_GLYPHS = {
    "world":     "🌐",
    "continent": "🎖",
    "wc_qual":   "🎫",
    "region":    "🌏",
    "cont_qual": "🎫",
    "euro":      "⚡",
    "euro_qual": "🎫",
    # [2026-09 신설] 위 LABELS의 대륙별 예선 4종 — 전부 예선이라 🎫.
    "cont_qual_eu": "🎫",
    "cont_qual_am": "🎫",
    "cont_qual_as": "🎫",
    "cont_qual_af": "🎫",
    # [2026-09 신설] 랭킹 평가전(power_eval) — 빠져있어서 국가 검색 등에서
    # 미등록 종류로 취급돼 기본 트로피(🏆)로만 표시되던 문제 수정.
    "power_eval":       "📊",
    "power_eval_extra": "📊",
    # [2026-10 신설] U-23 올림픽
    "olympic":   "🏅",
    "oly_qual":  "🎫",
}
INTL_TOURNAMENT_KIND_FALLBACK_LABEL = "🏆"

# ── [2026-07 신설, 국제대회 일 단위 전환 Phase 2] stage+round 기반 일정 규칙 ──
# 설계 원칙(중요): 각 stage/round는 "하루"가 아니라 "며칠짜리 창"이다.
# 그 창 안에서 daily_match_capacity만큼씩 채워가며 여러 날에 나눠 배정해야
# 실제로 day가 week의 재탕이 아니게 된다 — 라운드당 day 하나만 쓰면 안 됨
# (이전에 이 실수를 했다가 지적받고 수정함: 그러면 "day라는 이름의 week"밖에
# 안 나옴). match_count는 daily_capacity의 배수가 되도록 맞춰뒀다
# (days == ceil(match_count / daily_capacity)).
#
# 필드: (round_number, match_count, days, rest_days_after, daily_match_capacity,
#        min_team_rest_days)
# [2026-07 재조정 v2, 신민용 재요청: "월드컵 실제 기간(32강 4주/48강
# 5~6주)에 맞게 토너먼트를 1일 단위로 압축해서 단축해라"] 한 라운드를
# 1주 간격으로 뒀던 v1(rest_after=6)은 32강 체제 기준 6주, 48강 체제
# 기준 7주가 나와 실제 대회 기간(각각 ~4주/~5~6주)보다 훨씬 길었다.
# R32/R16/QF/SF는 그대로 라운드 전체를 하루(cap=match_count)에 몰아서
# 열되, 다음 라운드까지의 휴식을 6일 → 3일로 줄여 "라운드 간격 4일"
# (실제 대회의 라운드 간 텀과 비슷한 폭)이 되도록 압축한다 — 이렇게
# 해도 하루 사전생성 셸(_precreate_ko_shell) 구조 덕분에 "일정이 안
# 떠서 오류가 난다"던 예전 버그는 재발하지 않는다(그 버그의 원인은
# 간격이 아니라 라운드 진출 시점에 새 행을 INSERT하던 구조 자체였음).
# 실측 결과: 32강 체제 조별리그~결승 총 4주(28일), 48강 체제 총
# 4.5주(32일)로 목표 기간에 맞게 단축됨. 3/4위전(TP)과 결승(F)은
# 실제 대회처럼 그대로 바로 다음날 붙여서(둘 다 rest_after=0) 연다.
TOURNAMENT_SCHEDULE_RULES = {
    "world_cup_32": [
        {"stage": "group", "round": 1, "match_count": 16, "days": 4, "rest_after": 0, "cap": 4, "min_rest": 0},
        {"stage": "group", "round": 2, "match_count": 16, "days": 4, "rest_after": 0, "cap": 4, "min_rest": 2},
        {"stage": "group", "round": 3, "match_count": 16, "days": 4, "rest_after": 2, "cap": 4, "min_rest": 2},
        {"stage": "R16",   "round": 1, "match_count": 8,  "days": 1, "rest_after": 3, "cap": 8, "min_rest": 2},
        {"stage": "QF",    "round": 1, "match_count": 4,  "days": 1, "rest_after": 3, "cap": 4, "min_rest": 3},
        {"stage": "SF",    "round": 1, "match_count": 2,  "days": 1, "rest_after": 3, "cap": 2, "min_rest": 3},
        {"stage": "TP",    "round": 1, "match_count": 1,  "days": 1, "rest_after": 0, "cap": 1, "min_rest": 3},
        {"stage": "F",     "round": 1, "match_count": 1,  "days": 1, "rest_after": 0, "cap": 1, "min_rest": 3},
    ],
    "world_cup_48": [
        {"stage": "group", "round": 1, "match_count": 24, "days": 4, "rest_after": 0, "cap": 6, "min_rest": 0},
        {"stage": "group", "round": 2, "match_count": 24, "days": 4, "rest_after": 0, "cap": 6, "min_rest": 2},
        {"stage": "group", "round": 3, "match_count": 24, "days": 4, "rest_after": 2, "cap": 6, "min_rest": 2},
        {"stage": "R32",   "round": 1, "match_count": 16, "days": 1, "rest_after": 3, "cap": 16, "min_rest": 2},
        {"stage": "R16",   "round": 1, "match_count": 8,  "days": 1, "rest_after": 3, "cap": 8, "min_rest": 2},
        {"stage": "QF",    "round": 1, "match_count": 4,  "days": 1, "rest_after": 3, "cap": 4, "min_rest": 3},
        {"stage": "SF",    "round": 1, "match_count": 2,  "days": 1, "rest_after": 3, "cap": 2, "min_rest": 3},
        {"stage": "TP",    "round": 1, "match_count": 1,  "days": 1, "rest_after": 0, "cap": 1, "min_rest": 3},
        {"stage": "F",     "round": 1, "match_count": 1,  "days": 1, "rest_after": 0, "cap": 1, "min_rest": 3},
    ],
    # [2026-09 신설] 64팀 체제 — WC_EXPAND_YEAR_64가 설정되기 전까지는
    # 이 항목 자체가 그냥 미사용 상태(아무 대회도 tournament_type=
    # "world_cup_64"로 생성되지 않음). 16조(64팀)라 그룹 라운드당
    # 경기수만 world_cup_48(12조)의 4/3배(24→32)로 늘고, KO 체인은
    # world_cup_48과 완전히 동일(조 1·2위=32팀이 정확히 떨어져서
    # best-3rd 구제가 필요 없어 브래킷 크기가 48팀 체제의 R32와 같음).
    "world_cup_64": [
        {"stage": "group", "round": 1, "match_count": 32, "days": 4, "rest_after": 0, "cap": 8, "min_rest": 0},
        {"stage": "group", "round": 2, "match_count": 32, "days": 4, "rest_after": 0, "cap": 8, "min_rest": 2},
        {"stage": "group", "round": 3, "match_count": 32, "days": 4, "rest_after": 2, "cap": 8, "min_rest": 2},
        {"stage": "R32",   "round": 1, "match_count": 16, "days": 1, "rest_after": 3, "cap": 16, "min_rest": 2},
        {"stage": "R16",   "round": 1, "match_count": 8,  "days": 1, "rest_after": 3, "cap": 8, "min_rest": 2},
        {"stage": "QF",    "round": 1, "match_count": 4,  "days": 1, "rest_after": 3, "cap": 4, "min_rest": 3},
        {"stage": "SF",    "round": 1, "match_count": 2,  "days": 1, "rest_after": 3, "cap": 2, "min_rest": 3},
        {"stage": "TP",    "round": 1, "match_count": 1,  "days": 1, "rest_after": 0, "cap": 1, "min_rest": 3},
        {"stage": "F",     "round": 1, "match_count": 1,  "days": 1, "rest_after": 0, "cap": 1, "min_rest": 3},
    ],
    # [잠정] 대륙컵(24개국, 6조): 조별리그 매치수만 world_cup_32의 3/4 규모로
    # 축소하고 나머지 라운드 구조는 동일하게 재사용. 실전 확인 전까지 잠정치.
    "continental": [
        {"stage": "group", "round": 1, "match_count": 12, "days": 4, "rest_after": 0, "cap": 3, "min_rest": 0},
        {"stage": "group", "round": 2, "match_count": 12, "days": 4, "rest_after": 0, "cap": 3, "min_rest": 2},
        {"stage": "group", "round": 3, "match_count": 12, "days": 4, "rest_after": 2, "cap": 3, "min_rest": 2},
        {"stage": "R16",   "round": 1, "match_count": 8,  "days": 1, "rest_after": 3, "cap": 8, "min_rest": 2},
        {"stage": "QF",    "round": 1, "match_count": 4,  "days": 1, "rest_after": 3, "cap": 4, "min_rest": 3},
        {"stage": "SF",    "round": 1, "match_count": 2,  "days": 1, "rest_after": 3, "cap": 2, "min_rest": 3},
        {"stage": "TP",    "round": 1, "match_count": 1,  "days": 1, "rest_after": 0, "cap": 1, "min_rest": 3},
        {"stage": "F",     "round": 1, "match_count": 1,  "days": 1, "rest_after": 0, "cap": 1, "min_rest": 3},
    ],
    # [2026-08 신설] 지역컵 — 규모가 지역마다 다르지만(브래킷 4/8/16강)
    # KO 단계 체인 자체는 항상 R16→QF→SF→F 순서 중 뒷부분을 쓰는 형태라
    # (_ko_seq가 실제로 어디부터 시작할지 골라 씀) 체인 전체를 하나로
    # 등록해둔다 — _precreate_ko_shell이 이 표를 보고 R16/QF/SF/F 전
    # 스테이지의 빈 대진(placeholder) 행을 미리 만들어야 다음 라운드로
    # 정상 진행된다(등록 안 돼 있으면 첫 KO 라운드 이후 진행이 멈춤 —
    # 실측으로 확인된 버그, 신민용 리포트). match_count는 최댓값 기준
    # (카리브 23개국) 참고용 상한이고, 실제 배정은 그때그때 조 수만큼만
    # 채워진다(assign_match_days가 실제 개수를 직접 받아서 처리).
    # [2026-08 버그수정, 신민용 지적: "한 조에 5팀 들어갈 때랑 8강부터
    # 시작할 때 설계가 덜 된 거 아니냐"] 정확한 지적이었다 — 조 인원이
    # 3~4명이면 라운드로빈 3라운드로 끝나지만, 5명이면 4라운드가
    # 필요한데(_round_robin_pairs(5)는 5라운드를 반환) 이 표엔 원래
    # 3라운드 분량밖에 없었다. stage_round_start_day가 이 표를 그대로
    # 누적해서 다음 스테이지(KO) 시작일을 계산하기 때문에, 5팀 조가
    # 있는 대회(CECAFA/WAFU)는 실제 조별리그가 아직 4~5라운드째
    # 진행 중인데 다음 KO 스테이지 날짜가 이미 지나버리는 충돌이
    # 생길 수 있었다. 조 최대 인원(5)에 맞춰 라운드를 5개까지로
    # 늘려서 안전하게 여유를 둔다 — 3~4팀짜리 조뿐인 대회는 4·5라운드
    # 자리에 배정할 경기가 아예 없어서(그 라운드의 round_matches가
    # 비어있음) 실질적으로 아무 영향 없다.
    "region": [
        {"stage": "group", "round": 1, "match_count": 14, "days": 4, "rest_after": 0, "cap": 4, "min_rest": 0},
        {"stage": "group", "round": 2, "match_count": 14, "days": 4, "rest_after": 0, "cap": 4, "min_rest": 2},
        {"stage": "group", "round": 3, "match_count": 14, "days": 4, "rest_after": 2, "cap": 4, "min_rest": 2},
        {"stage": "group", "round": 4, "match_count": 14, "days": 4, "rest_after": 2, "cap": 4, "min_rest": 2},
        {"stage": "group", "round": 5, "match_count": 14, "days": 4, "rest_after": 2, "cap": 4, "min_rest": 2},
        {"stage": "R16",   "round": 1, "match_count": 8,  "days": 1, "rest_after": 3, "cap": 8, "min_rest": 2},
        {"stage": "QF",    "round": 1, "match_count": 4,  "days": 1, "rest_after": 3, "cap": 4, "min_rest": 3},
        {"stage": "SF",    "round": 1, "match_count": 2,  "days": 1, "rest_after": 3, "cap": 2, "min_rest": 3},
        {"stage": "TP",    "round": 1, "match_count": 1,  "days": 1, "rest_after": 0, "cap": 1, "min_rest": 3},
        {"stage": "F",     "round": 1, "match_count": 1,  "days": 1, "rest_after": 0, "cap": 1, "min_rest": 3},
    ],    # [2026-09 버그수정, 신민용 리포트: "랭킹 평가전이 8강에서 멈추고
    # 4강/결승/3·4위전이 영원히 안 생긴다"] 원인은 위 "region" 항목
    # 주석에 이미 한 번 적혀있던 바로 그 버그다 — _precreate_ko_shell/
    # stage_round_start_day가 이 표(TOURNAMENT_SCHEDULE_RULES)를 보고
    # R16~결승 전 스테이지의 빈 대진을 미리 만들어야 다음 라운드로
    # 진행되는데, power_eval은 이 표에 아예 등록이 안 돼 있었다(표에
    # 없으면 .get(tournament_type, [])이 빈 리스트를 반환 → 8강 이후
    # 스테이지 shell이 하나도 안 만들어짐). group 라운드 3개는 실제
    # shell 생성엔 안 쓰이지만(_precreate_ko_shell이 stage=="group"은
    # 항상 skip) stage_round_start_day가 QF 시작일을 "그룹 스테이지
    # 끝난 뒤"로 정확히 누적 계산하려면 필요해서 그대로 넣어둔다 —
    # 실제 조별리그 날짜(_create_power_eval_tournament의
    # POWER_EVAL_GROUP_START_DAY + rd*2, rd=0~2)와 맞춘 값.
    # [2026-10 4단계 신설, 신민용 확정] 네이션스 본선(24개국, 6조) — [2026-10 개정] 31~33주 3주 연속:
    # 조별 212·214·216일 → 16강 219 → 8강 222 → 4강 225 → 3·4위전·결승 228일
    # (예전: 31·35·39주에 나눠 216 → 240 … 268일). tournament_start_day=212(NATIONS_QUAL_ROUND_DAYS[0])로 넘겨서
    # days+rest_after 누적이 정확히 이 날짜들이 되게 맞춘 표다(같은 라운드는 하루에 전부).
    "nations_finals": [
        {"stage": "group", "round": 1, "match_count": 12, "days": 1, "rest_after": 1,  "cap": 12, "min_rest": 0},
        {"stage": "group", "round": 2, "match_count": 12, "days": 1, "rest_after": 1,  "cap": 12, "min_rest": 1},
        {"stage": "group", "round": 3, "match_count": 12, "days": 1, "rest_after": 2,  "cap": 12, "min_rest": 1},
        {"stage": "R16",   "round": 1, "match_count": 8,  "days": 1, "rest_after": 2,  "cap": 8,  "min_rest": 1},
        {"stage": "QF",    "round": 1, "match_count": 4,  "days": 1, "rest_after": 2,  "cap": 4,  "min_rest": 1},
        {"stage": "SF",    "round": 1, "match_count": 2,  "days": 1, "rest_after": 2,  "cap": 2,  "min_rest": 1},
        {"stage": "TP",    "round": 1, "match_count": 1,  "days": 0, "rest_after": 0,  "cap": 1,  "min_rest": 1},
        {"stage": "F",     "round": 1, "match_count": 1,  "days": 1, "rest_after": 0,  "cap": 1,  "min_rest": 1},
    ],
    "power_eval": [
        {"stage": "group", "round": 1, "match_count": 8, "days": 1, "rest_after": 1, "cap": 8, "min_rest": 0},
        {"stage": "group", "round": 2, "match_count": 8, "days": 1, "rest_after": 1, "cap": 8, "min_rest": 2},
        {"stage": "group", "round": 3, "match_count": 8, "days": 1, "rest_after": 2, "cap": 8, "min_rest": 2},
        {"stage": "QF",    "round": 1, "match_count": 4, "days": 1, "rest_after": 3, "cap": 4, "min_rest": 3},
        {"stage": "SF",    "round": 1, "match_count": 2, "days": 1, "rest_after": 3, "cap": 2, "min_rest": 3},
        {"stage": "TP",    "round": 1, "match_count": 1, "days": 1, "rest_after": 0, "cap": 1, "min_rest": 3},
        {"stage": "F",     "round": 1, "match_count": 1, "days": 1, "rest_after": 0, "cap": 1, "min_rest": 3},
    ],
}


def get_stage_rule(tournament_type, stage, round_number=1):
    """해당 stage/round의 규칙 dict를 반환. 없으면 None(예: 32개국 체제엔
    round32 자체가 없어 자동으로 None → 생성기가 스킵)."""
    for r in TOURNAMENT_SCHEDULE_RULES.get(tournament_type, []):
        if r["stage"] == stage and r["round"] == round_number:
            return r
    return None


def stage_round_start_day(tournament_type, stage, round_number, tournament_start_day, skip=None):
    """tournament_start_day부터 시작해 이전 stage/round들의 days+rest_after를
    누적해서 해당 stage/round가 시작하는 절대 day를 계산한다.

    skip: [2026-08 신설, 신민용 리포트: "3팀 조만 있는 대회는 원래 1주면
    끝나는데 다음 스테이지가 5팀 조 대회 기준으로 밀려서 2주 넘게 공백이
    생긴다"] 지역컵은 조 인원(3~5명)에 따라 실제 필요한 라운드 수가
    3~5로 대회마다 다른데, 이 표(TOURNAMENT_SCHEDULE_RULES)는 모든
    "region" 대회가 공유한다. skip에 (stage, round) 튜플 집합을 넘기면
    그 항목들은 누적 계산에서 통째로 건너뛴다 — 이 대회가 실제로 안
    쓰는 라운드(예: 3팀 조뿐인 대회의 group round 4/5)만큼 다음
    스테이지 시작일이 그만큼 앞당겨진다. None(기본값)이면 기존과
    100% 동일하게 동작(월드컵/대륙컵 호출부는 안 건드림)."""
    day = tournament_start_day
    for r in TOURNAMENT_SCHEDULE_RULES.get(tournament_type, []):
        if r["stage"] == stage and r["round"] == round_number:
            return day
        if skip and (r["stage"], r["round"]) in skip:
            continue
        day += r["days"] + r.get("rest_after", 0)
    raise ValueError(f"unknown stage/round: {tournament_type}/{stage}/{round_number}")


def assign_match_days(start_day, match_count, daily_capacity):
    """start_day부터 match_count개 경기를 daily_capacity개씩 채워가며 날짜를
    배정한다. 라운드 전체에 day 하나만 주는 게 아니라 실제로 여러 날에
    나눠 떨어지게 하는 게 핵심(그래야 day가 week 재탕이 안 됨).
    반환: 매치 순서대로 대응하는 day 리스트."""
    if not daily_capacity or daily_capacity <= 0:
        daily_capacity = max(match_count, 1)
    return [start_day + (i // daily_capacity) for i in range(match_count)]


# [2026-07 재설계] 예선을 연말 오프시즌이 아니라 중간 휴식기(비시즌,
# WINTER_OFFER_START~END_DAY) 안에서 진행한다. 조별리그 6라운드 + PO
# 1라운드 = 7라운드를 4일 간격으로 압축하면 정확히 4주(28일) 휴식기
# 안에 들어맞는다(설계 검증 완료: 190,194,198,202,206,210,214일).
#
# [capacity 방식 폐기] 예전엔 같은 week에 여러 조 경기가 몰리는 걸
# INTL_QUAL_DAILY_CAPACITY로 나눠 배정했는데, 다시 보니 불필요한
# 복잡도였다 — 같은 라운드 안의 다른 조 경기는 서로 다른 나라(팀)라서
# 같은 날짜에 겹쳐도 실제 시뮬레이션 충돌이 아니다(실제 FIFA 예선도
# 여러 조가 같은 매치데이에 동시 진행됨). 그래서 라운드 하나 = day
# 하나로 단순화한다.
# [2026-11-17 수정, 신민용 리포트: "리그 경기 다음 날 바로 월드컵 예선을 한다"] 상반기 리그 마지막 라운드가
# 휴식기 직전 날(168일)에 붙는데 예선 1라운드가 휴식기 첫날(169일)이라 국가대표 선수가 이틀 연속 경기를 뛰었다.
# 하루 미뤄 170일부터 시작한다(168일 경기 → 169일 휴식 → 170일 예선, PO 194일 → 후반기 197일). 네이션스 예선
# (NATIONS_QUAL_ROUND_DAYS)과 클럽 일정은 그대로다. 이미 만들어진 예선은 저장된 날짜를 그대로 쓴다(새로 생성되는 예선부터 적용).
INTL_QUAL_START_DAY      = WINTER_OFFER_START_DAY + 1   # 170 (중간 휴식기 둘째 날)
INTL_QUAL_ROUND_GAP_DAYS = 4                          # 라운드 간 간격
INTL_QUAL_WEEK           = day_to_week(WINTER_OFFER_START_DAY)  # 트리거용 주차(28)



# 훈련 설정
# gain_min/max: 일반훈련(중/저/집중)은 소프트캡과 함께 점진 성장하도록 하향.
#               고강도(exceed_limit=True)는 max~talent_cap 돌파용이라 강하게 유지.
# [일 단위 전환 임시조치 — 2026-07] 예전엔 훈련 1회 = 1주(또는 4주) 단위였는데,
# [2026-07 재조정, 신민용 확정] 1/7로 낮췄더니 재능 상한(talent_cap)까지
# 전혀 못 미쳤다(월드클래스 등급 실측: 최고 OVR 66~80, 재능상한 95인데
# 크게 부족). 실측 시뮬레이션으로 배율을 올려가며 검증한 결과 4/7일 때
# 월드클래스가 26세 무렵 재능상한(95)에 거의 정확히 도달했다 — 4배로 상향.
_TRAIN_GAIN_SCALE = 4 / 7

TRAINING_CONFIG = {
    # [2026-08 재조정, 부상 시스템 QA-0 — 신민용+GPT 확정] 실측 결과 기존
    # 값(16/14/12/8/-20)으로는 "정상 운영"만 해도 stress가 월 1회꼴로
    # 100(하드캡→강제부상)에 도달했다(90+ 체류 13.0%, 100도달 15년간 89회).
    # 목표: "중강도 위주로 적당히 쉬며 뛰면 부담이 거의 안 쌓이고, 고강도를
    # 자주 섞어야만 서서히 위험해지는" 구조(신민용 확정 철학). 휴식(-20)은
    # 그대로 유지(100→0 회복이 5일이면 충분해서 회복 쪽은 문제가 아니었음
    # — 실측으로 확인됨) — 증가 쪽만 낮췄다. 같은 테스트 패턴으로 재실측한
    # 결과: 90+ 체류 13.0%→5.2%, 100도달 89→26회(15년) — 상대적 강도 순서
    # (고강도>강점/약점>중강도>저강도)는 그대로 유지. 자세한 실측 과정은
    # 부상시스템 설계 문서 참고. 1차 실험값 — 추가 QA로 조정 예정.
    # [2026-12-07 성장 개편(MYG), 신민용 확정] 성장량 하향 — 고강도 4.0~5.5 → 2.0~3.0, 강·약점 3.3~4.6 → 1.0~1.5,
    # 중강도 2.0~3.0 → 0.5~0.8, 저강도 1.1~1.8 → 0.1~0.5. 경기(실전·유스)가 가장 큰 성장원이 되도록.
    # 스트레스·부상 관련 값은 그대로. 아래 MYG_* 설정 참고.
    "고강도":   {"stress":+11, "injury_chance":0.05, "gain_min":2.0 * _TRAIN_GAIN_SCALE, "gain_max":3.0 * _TRAIN_GAIN_SCALE, "exceed_limit":True},
    "강점훈련": {"stress":+9,  "injury_chance":0.00, "gain_min":1.0 * _TRAIN_GAIN_SCALE, "gain_max":1.5 * _TRAIN_GAIN_SCALE, "exceed_limit":False, "focus_mode":"strong"},
    "약점훈련": {"stress":+9,  "injury_chance":0.00, "gain_min":1.0 * _TRAIN_GAIN_SCALE, "gain_max":1.5 * _TRAIN_GAIN_SCALE, "exceed_limit":False, "focus_mode":"weak"},
    "중강도":   {"stress":+5,  "injury_chance":0.00, "gain_min":0.5 * _TRAIN_GAIN_SCALE, "gain_max":0.8 * _TRAIN_GAIN_SCALE, "exceed_limit":False},
    "저강도":   {"stress":+3,  "injury_chance":0.00, "gain_min":0.1 * _TRAIN_GAIN_SCALE, "gain_max":0.5 * _TRAIN_GAIN_SCALE, "exceed_limit":False},
    # [2026-12-25 신설, 신민용 확정] 포지션 훈련 — 익힐 자리의 숙련도를 올리는 훈련(subpos/my_subpos.py). 능력치는 거의 오르지
    #   않는다(저강도의 절반 이하). 스트레스·신체부담은 중강도와 같다.
    "포지션훈련": {"stress":+5, "injury_chance":0.00, "gain_min":0.0, "gain_max":0.2 * _TRAIN_GAIN_SCALE, "exceed_limit":False},
    "휴식":     {"stress":-20, "injury_chance":0.00, "gain_min":-1 * _TRAIN_GAIN_SCALE,  "gain_max":-1 * _TRAIN_GAIN_SCALE,  "exceed_limit":False},
    # [2026-12-07 MYG] 경기 성장 — 훈련과 같은 대상 선정으로 성장시키는 "활동" 항목(스케줄 선택지 아님).
    #   경기실전: 실제 경기 출전 시 엔진이 자동 적용(스트레스·부상은 각 경기 엔진이 따로 처리 → 여기 stress 0).
    #   유스경기: 가상 유스 소속 중 주 1회 고르는 일정(스트레스 +14, 신체부담 +8, 경기 부상 규칙).
    "경기실전": {"stress":0,   "injury_chance":0.00, "gain_min":4.0 * _TRAIN_GAIN_SCALE, "gain_max":5.0 * _TRAIN_GAIN_SCALE, "exceed_limit":False},
    "유스경기": {"stress":+14, "injury_chance":0.00, "gain_min":4.0 * _TRAIN_GAIN_SCALE, "gain_max":4.5 * _TRAIN_GAIN_SCALE, "exceed_limit":False},
}

# ════════════════════════════════════════════════════════════════
# [2026-12-07 신설, 신민용 확정 — 내 선수 성장 개편(MYG)] 내 선수 전용. AI 성장·생성과 무관.
#   · 일반 최대(능력치 천장 {stat}_max)는 생성 때 일반 최대 OVR = 재능 상한 × MYG_GENERAL_MAX_FRAC 가 되도록 축소.
#   · 일반 성장 배율 = 재능 상한/100 × 환경 배율(훈련만) × 나이 기준선 배율. 경기 성장은 환경 배율 없음.
#   · 성장 대상: 기본(신체1+기술1~2) + 멘탈 1칸 + 비핵심 1칸, 성장 총량은 (기본 수 ÷ 최종 수)로 나눠 유지.
#   · 한계 돌파: 활동별 확률(MYG_BREAK_PROB)로 1회 1개, 일반 최대 +MYG_BREAK_STEP(재능 배율 없음).
#     기존 고강도 40%·강약점 10% 돌파(HIGH_BREAK_PROB/FOCUS_BREAK_PROB*)는 MYG_ON이면 쓰지 않는다.
#   · 재능 상한: 소수점 OVR 기준, 일반 성장·돌파 모두 상한을 넘지 않는다(넘는 만큼 잘라냄).
#   · MYG_ON=False면 예전 동작 그대로.
MYG_ON = True
MYG_GENERAL_MAX_FRAC = 0.90
MYG_ENV_TRAIN = {"solo": 0.6, "youth": 1.0, "bteam": 1.2, "first": 1.0}   # [검증 필요] 실험 가정값
MYG_BREAK_PROB = {"경기실전": 0.25, "유스경기": 0.12, "고강도": 0.03, "강점훈련": 0.01, "약점훈련": 0.01}
MYG_BREAK_STEP = 1.0
MYG_MAX_TOL = 0.1                 # 일반 최대까지 이만큼 이내면 도달로 본다(0.1 반올림 때문에 영원히 못 닿는 문제 방지)
MYG_MATCH_TTYPES = ("경기실전", "유스경기")
# 나이 기준선 = 재능 상한 × F(나이 + 1 + (25 − 피크 나이) × MYG_LINE_PEAK_SHIFT)
MYG_LINE_F = {13: .28, 14: .40, 15: .50, 16: .58, 17: .64, 18: .695, 19: .745, 20: .79,
              21: .81, 22: .845, 23: .90, 24: .95, 25: 1.0}
MYG_LINE_PEAK_SHIFT = 0.15
MYG_CATCHUP_MAX = 0.5             # 기준선 아래: ×(1 + min(이 값, 차이 ÷ MYG_CATCHUP_DIV)) → 최대 ×1.5
MYG_CATCHUP_DIV = 10.0
MYG_ABOVE_MARGIN = 3.0            # 기준선 + 이 값 초과: ×MYG_ABOVE_MULT (무소속은 무소속 천장 초과 시 ×MYG_SOLO_ABOVE_MULT)
MYG_ABOVE_MULT = 0.25
MYG_SOLO_ABOVE_MULT = 0.20
MYG_SOLO_GAP = {13: 4, 14: 6, 15: 10, 16: 14, 17: 18, 18: 22}   # 무소속 천장 = 기준선 − 이 값(19세+ MYG_SOLO_GAP_DEFAULT)
MYG_SOLO_GAP_DEFAULT = 25
MYG_REST_DECAY = (0.1, 0.4)       # 휴식 하루 능력치당 감소(×_TRAIN_GAIN_SCALE, 능력치 1~2개)
MYG_INJURY_DECAY = (0.2, 0.5)     # 부상 하루 능력치당 감소(×_TRAIN_GAIN_SCALE, 능력치 1~2개)
MYG_INJURY_FLOOR = (0.92, 6.0)    # 부상 하한 = max(부상 직전 × 0.92, 부상 직전 − 6)
MYG_YOUTH_MATCH_LOAD = 8          # 유스 경기 신체부담(고정)
MYG_VIRTUAL_START_AGES = (14, 15) # 이 나이로 시작하면 13세부터 무소속 가상 성장(별도 난수). 16세+는 기존 동작 유지
MYG_VIRTUAL_WEEK = ["고강도", "휴식", "고강도", "휴식", "고강도", "휴식", "휴식"]

# [2026-08 대체됨, 신민용 확정] 절대 포인트 기반 소프트캡 — 아래
# PROGRESS_SOFTCAP_* (진행률% 기반)로 고강도/중강도/저강도/집중훈련이
# 전부 통일되면서 이 두 값을 쓰던 코드가 없어졌다. 다른 곳에서 참조 중일
# 수 있어 상수 자체는 남겨두되, 신규 훈련 감속 로직에는 쓰지 않는다.
SOFTCAP_DENOM = 40.0
SOFTCAP_FLOOR = 0.10

# 강점/약점 집중훈련: max 도달 후 talent_cap까지 한계 돌파 확률.
# 고강도(상시 돌파)와 달리 가끔만 돌파한다. 두 모드 동일 — 차이는 '타겟 스탯'뿐.
#   - 강점훈련: 한계치(_max)가 높은 스탯을 집중해서 그 한계까지 채움
#   - 약점훈련: 한계치가 낮은 스탯을 집중해서 그 한계까지 채움
# [2026-08 재조정, 신민용 확정] 0.05 → 0.10으로 상향. 아래 진행률(%) 기반
# 감속 커브가 새로 생기면서 max 도달 자체가 예전보다 오래 걸리게 됐고,
# 그만큼 도달 이후의 돌파 확률을 올려 균형을 맞췄다.
FOCUS_BREAK_PROB_STRONG = 0.10
FOCUS_BREAK_PROB_WEAK   = 0.10
FOCUS_BREAK_PROB        = 0.10

# [2026-08 신설, 신민용 확정] 훈련 gain(과 휴식 시 스탯 감소폭)을 "한계까지
# 남은 절대 포인트"가 아니라 "시작값→한계값 전체 구간 중 진행률(%)"로
# 감속한다. 스탯마다 시작~한계 폭이 달라도(예: 40→75 vs 40→95) 항상 같은
# 모양의 커브가 적용되게 하기 위함. 고강도/중강도/저강도/강점훈련/
# 약점훈련의 gain과, 휴식의 감소폭까지 전부 이 커브 하나로 통일한다
# (game_engine._progress_soft 참고).
#   - PROGRESS_SOFTCAP_BREAK_PCT: 이 진행률(%)에 도달하기 전까진 감속 없이
#     풀스피드(배율 1.0). 0.5면 "절반 왔을 때부터 느려지기 시작".
#   - PROGRESS_SOFTCAP_FLOOR: 진행률이 100%에 가까워져도 배율이 이 값
#     밑으로는 절대 안 내려가는 바닥. 0으로 두면 이론상 한계에 영원히
#     못 닿을 수 있어(무한 점근), 진행 자체가 죽지 않도록 바닥을 깔아둔다.
#     (참고: 고강도/집중훈련의 실제 '한계 돌파'는 이 배율과 무관하게
#     HIGH_BREAK_PROB/FOCUS_BREAK_PROB가 별도로 담당 — cur이 실제로 mx에
#     닿은 '다음'부터는 이 커브가 아니라 그쪽 확률이 성장을 이어받는다.)
#   - PROGRESS_SOFTCAP_POWER: BREAK_PCT~100% 구간 안에서 커브가 얼마나
#     급하게 꺾이는지. 클수록 후반부(한계 바로 앞)에서 급격히 느려지는
#     "막판 정체감"이 강해진다.
# [실측 캘리브레이션] 신민용이 예시로 든 "60/80→×1.0, 70/80→×0.9,
# 75/80→×0.7, 78/80→×0.4, 79/80→×0.15"는 시작값을 기본 스탯 시작 범위인
# 40으로 가정하면 진행률 50%/75%/87.5%/95%/97.5%에 해당한다. 아래
# 파라미터(BREAK=0.5, FLOOR=0.15, POWER=3.0)로 계산하면 각각 1.0/0.89/
# 0.64/0.38/0.27로, 막판 1점(79/80)만 약간 완만하고 나머지는 근접 일치.
PROGRESS_SOFTCAP_BREAK_PCT = 0.5
PROGRESS_SOFTCAP_FLOOR     = 0.15
PROGRESS_SOFTCAP_POWER     = 3.0

# [2026-08 신설, 신민용 확정] 오퍼/입단 협상의 "기간 협상" — 연봉 협상과
# 완전히 독립된 별도 트랙(독립 시도 횟수, 독립 성공/실패). 최종 계약은
# 연봉·기간 둘 다 "결렬 없이" 끝나야 성사되고, 둘 중 하나라도 마지막
# 시도에서 실패하면 계약 전체가 결렬된다(ui/offer_window.py 참고).
# [2026-08 재설계 v2, 신민용 확정: "직접 지원 화면에 뜨는 성공 가능성
# (유력/가능성있음/쉽지않음/거의불가능)과 협상 결렬 위험이 같은 기준을
# 써야 한다 — 단순 OVR 격차가 아니라 실제 입단 성공확률(등급 게이트·
# 점프 페널티까지 반영된 값)을 봐야 한다"] 연봉/기간 협상 공통으로,
# 오퍼의 실제 입단 성공확률(join_prob, calc_apply_success_prob과 동일
# 공식)에 따라 시도 횟수(1~5회) 분포와 회당 성공확률이 둘 다 달라진다 —
# game_engine.roll_negotiation_attempts()/negotiation_success_prob() 참고.
NEG_ATTEMPTS_MIN = 1
NEG_ATTEMPTS_MAX = 5
NEG_SUCCESS_PROB_MIN = 0.08
NEG_SUCCESS_PROB_MAX = 0.85
# [2026-11-17 신설, 신민용 확정 — 재계약 연봉 복리 상승 차단] 재계약 팝업의 연봉 협상 규칙.
# 예전엔 성공 1회당 +10~30%를 상한 없이 복리로 곱해(최대 5회) 한 번의 재계약으로 연봉이 평균 ×2.5,
# 최대 ×3.7까지 올랐고, 조기 재계약(현재 연봉 이하로 안 깎음)·승격 인상(×1.5~2.0)이 그 값을 그대로
# 이어받아 계속 불어났다. 이제:
#  - 성공 1회 인상폭: 2~5%(기본 3%, 5%는 드물게) — SALARY_NEG_RAISE_STEPS(%, 가중치)
#  - 실패해도 연봉은 그대로(결렬 없음) — 기간 협상의 결렬 규칙은 그대로
#  - 회당 성공확률 = 기존 negotiation_success_prob × 시장 격차 배율. 제안 연봉 / 시장 연봉(M) 비율이
#    SALARY_NEG_GAP_FULL 이하면 1.0, SALARY_NEG_GAP_END에서 SALARY_NEG_GAP_MIN_FACTOR까지 선형 하락
#  - 상한 C = min(M × SALARY_NEG_CAP_MULT, 국가 절대 상한) — 닿으면 연봉 협상 버튼을 없앤다
#  M = 지금 팀 기준 내 선수 적정 연봉(_my_fair_salary: 새 계약 규칙, 랜덤·폼 없음).
SALARY_NEG_RAISE_STEPS = ((2, 20), (3, 55), (4, 20), (5, 5))
SALARY_NEG_CAP_MULT = 1.20
SALARY_NEG_GAP_FULL = 0.80
SALARY_NEG_GAP_END = 1.20
SALARY_NEG_GAP_MIN_FACTOR = 0.20
# calc_apply_prob_with_context()가 실제로 반환하는 확률 범위(0.03~0.95) —
# join_prob을 회당 협상 성공확률로 선형 매핑할 때 양끝 기준으로 쓴다.
APPLY_PROB_FLOOR = 0.03
APPLY_PROB_CEIL  = 0.95

# [2026-08 v3.2 파워랭킹 재설계] B(AchievementRating)는 "누적 업적 자산"이고
# A(MatchRating)는 "현재 실력"이라 서로 다른 속도로 옅어져야 한다는
# 신민용+GPT 합의 결론 — A는 그 팀 스쿼드 수준(시드값) 쪽으로 천천히
# 회귀시키고(REGRESSION_BASE 그대로), B는 그냥 매년 이 비율만큼 곱해서
# 빠르게 감쇠시킨다(0 미만으로는 안 내려감). 처음부터 여러 값을 한 번에
# 바꾸지 않기 위해 클럽/국가 둘 다 0.30 하나로 시작 — 다년 시뮬레이션
# 결과를 보고 필요할 때만(반짝 우승 효과가 안 사라지는 것으로 확인될
# 때만) 0.35~0.45 쪽으로 개별 조정한다. 이름을 처음부터 분리해두는 건
# 클럽과 국가가 시즌 주기·대회 비중이 달라 나중에 서로 다른 값이 필요할
# 가능성이 높기 때문(신민용 확정).
# [2026-08 재조정, 신민용 확정: "국가 파워랭킹이 대회 한 번으로 너무 쉽게
# 뒤집힌다"] 0.30이면 1년 뒤에도 70%, 2년 뒤 49%가 남아 대회 성적 하나가
# 사실상 장기 명성 점수처럼 남는다는 실측 지적(프랑스가 통산 우승 0회에도
# 월드컵 준우승 1회만으로 즉시 세계 4위권까지 튀어오름) — 국가만 0.50으로
# 별도 상향해 1년 뒤 50%/2년 뒤 25%/3년 뒤 12.5%로 훨씬 빠르게 옅어지게
# 한다. 클럽은 이번엔 건드리지 않음(이미 여러 세션에 걸쳐 이 값 기준으로
# 명문팀 우승비율 등이 튜닝돼 있어 별개 사안으로 분리).
CLUB_B_DECAY_RATE = 0.30
COUNTRY_B_DECAY_RATE = 0.50
# [2026-08 신설, 신민용 확정] 국가 레이어B(대회 업적)가 무한히 누적되는 것
# 방지 — 월드컵+대륙컵을 연달아 우승해도 B 자체가 이 값을 넘지 못하게
# 캡을 건다. "B는 A(경기 기반 Elo)를 살짝 보정하는 역할일 뿐, 국가의
# 실제 실력을 뒤집으면 안 된다"는 설계 원칙(신민용 확정)에 따른 안전장치.
COUNTRY_B_MAX = 30.0

# [구버전, 하위호환 폴백용] 팀 평균 OVR을 못 구하는 예외적인 경우에만 쓰는
# 값 — 정상 흐름은 위 NEG_* 값 기반 함수를 쓴다.
CONTRACT_YEARS_NEG_MAX_ATTEMPTS = 2     # 기간 협상 시도 횟수(연봉과 별개) [폴백]
CONTRACT_YEARS_NEG_SUCCESS_PROB = 0.50  # 시도 1회당 성공 확률 [폴백]
# 시도 성공 시 한 번에 옮길 수 있는 연수 폭 — 구단 티어가 낮을수록(하위
# 리그·소규모 구단) 선수를 잡으려 유연하게 맞춰주고, 1부 등 상위 티어는
# 계약 정책이 완고해 폭이 좁다.
CONTRACT_YEARS_NEG_DELTA_BY_TIER = {1: 1, 2: 1, 3: 2}
CONTRACT_YEARS_NEG_DELTA_DEFAULT = 2
CONTRACT_YEARS_MIN = 1
CONTRACT_YEARS_MAX = 6

# 고강도 훈련: _max 도달 후 한 번 훈련 시 _max를 +1 끌어올릴 확률.
#   집중훈련(5%)보다 높게 둬서 고강도가 한계 돌파의 주력 트랙임을 분명히 한다.
HIGH_BREAK_PROB = 0.40

# 재능 등급별 고강도 돌파 상한 (talent_cap). 일반훈련 max와는 별개의 천장.
# 부상 없이 고강도를 꾸준히 하면 이 값까지 개별 스탯을 올릴 수 있음.
#   이 cap은 '개별 스탯이 고강도 돌파로 도달 가능한 평균적 천장'이자
#   전성기 OVR 의 목표 범위이기도 하다 (강점은 cap+α로 100 초과 가능,
#   약점은 cap 아래라 평균은 cap 부근에서 균형).
#
# [2026-08 재설계, 신민용 확정] 5단계 → 9단계로 확장. 리그 등급(SS~F,
# COUNTRY_LEAGUE_GRADE/OVR_RANGES와 동일 체계)에 그대로 대응시켜서
# "이 재능이면 대충 어느 리그에서 뛰는 수준인지" 감이 바로 오게 했다:
#   - 신(god):          OVR 100~105 — GOAT급, 신 등급만 100을 넘길 수 있다.
#                       (실제 상한은 100~105 사이 숨겨진 개별값 — 신이라고
#                       다 105는 아니고, 그 안에서도 "신들린 개체차"가 있다.)
#   - 월드클래스:        SS~S급 리그 핵심 선수 수준 (OVR_RANGES SS/S tier1 상단)
#   - 슈퍼스타:          S급 리그 주전 + A급 상위권 핵심 (S/A tier1 중상단)
#   - 엘리트:            A급 리그에서 뛰는 선수 (A tier1 일반 수준)
#   - 프로:              B급 리그 수준
#   - 세미프로:          C급 리그 수준
#   - 아마추어:          D급 리그 수준
#   - 평범:              E급 리그 수준
#   - 재능없음(untalented): F급 리그 수준 — 선수는 됐지만 재능은 거의 없음
#
# [100 하드 가드] "신이 아니면 절대 100을 못 찍는다"는 요구사항 — 개별
# 스탯은 강점 브레이크(talent_cap+12)로 cap을 넘어설 수 있어서, OVR(가중
# 평균)이 통계적으로는 100 근처까지 갈 수도 있었다(과거엔 안전장치 없이
# "약점이 낮아서 평균은 대충 유지된다"는 기대에만 의존). 이제 신 외
# 모든 등급은 cap_max를 99 이하로 두고, OVR 계산부(_apply_training_result
# 등 talent_tier를 아는 지점)에서 "신이 아니면 min(ovr, 99)로 강제
# 클램프"하는 안전장치를 추가로 건다(아래 _clamp_ovr_by_talent 참고) —
# 가중평균이 어쩌다 100이 나와도 최종 표시값은 절대 100이 될 수 없다.
#
# [확률] 예전엔 상위 등급일수록 새 게임 랜덤 확률이 높았다(월드클래스
# 15%가 최다) — 신민용 확정으로 9등급 전부 동일 확률(1/9)로 바꿨다.
# [2026-12-20 신민용 확정 — 10단계] 월드클래스를 95~99로 좁히고 그 아래를 슈퍼스타 90~94 · 탑클래스(새로 추가) 83~89 ·
# 엘리트 74~82로 다시 나눈다. 슈퍼스타는 기존 키(superstar)를 그대로 쓰고 범위만 바꾼다(기존 세이브 등급 값 유지 —
# 이미 만든 선수는 고를 때의 등급 그대로). 쉬움·보통 무작위 = 10등급 각 1/10, 어려움 = TALENT_TIER_HARD_PROB(신 제외).
TALENT_TIERS = {
    # [2026-08 확장, 신민용 지시] 신 등급도 talent_cap을 100 고정이 아니라
    # 100~105 사이에서 랜덤으로 뽑는다 — "신 등급이라고 다 100에서 끝나는
    # 게 아니라, 그중에서도 진짜 초월적인 개체는 105까지 간다"는 의도.
    # cap_min은 여전히 100이라 "신은 최소 100은 보장"은 그대로 유지된다.
    "god":         {"prob": 1/10, "cap_min": 100, "cap_max": 105},
    "worldclass":  {"prob": 1/10, "cap_min": 95,  "cap_max": 99},
    "superstar":   {"prob": 1/10, "cap_min": 90,  "cap_max": 94},
    "topclass":    {"prob": 1/10, "cap_min": 83,  "cap_max": 89},
    "elite":       {"prob": 1/10, "cap_min": 74,  "cap_max": 82},
    "pro":         {"prob": 1/10, "cap_min": 64,  "cap_max": 73},
    "semipro":     {"prob": 1/10, "cap_min": 55,  "cap_max": 63},
    "amateur":     {"prob": 1/10, "cap_min": 46,  "cap_max": 54},
    "ordinary":    {"prob": 1/10, "cap_min": 37,  "cap_max": 45},
    "untalented":  {"prob": 1/10, "cap_min": 28,  "cap_max": 36},
}

# [신규] 재능 등급 한글/영문 표시명 — 새 게임 화면의 등급 선택 콤보박스와
# 선수 패널의 뱃지가 이 하나의 표를 공유한다(표시 문구가 여러 곳에서
# 따로 하드코딩되어 서로 어긋나는 걸 방지).
TALENT_TIER_KO = {
    "god": "신", "worldclass": "월드클래스", "superstar": "슈퍼스타", "topclass": "탑클래스",
    "elite": "엘리트", "pro": "프로", "semipro": "세미프로",
    "amateur": "아마추어", "ordinary": "평범", "untalented": "재능없음",
}
TALENT_TIER_EN = {
    "god": "God", "worldclass": "World Class", "superstar": "Superstar", "topclass": "Top Class",
    "elite": "Elite", "pro": "Professional", "semipro": "Semi-Pro",
    "amateur": "Amateur", "ordinary": "Ordinary", "untalented": "Untalented",
}
# 새 게임 화면 콤보박스에 보여줄 순서(강한 순).
# [2026-08 신설, 골 시상 시스템] "OO 올해의 골"(리그마다 이름이 다름, 수백 종류)
# / "OO 최고의 골"(대회마다 이름이 다름) / "FIFA 푸스카스상"은 award_type 자체가
# award_type=display_name이라(기존 발롱도르/MVP 등과 같은 저장 방식 유지 —
# 새 컬럼 없이 그대로 호환), 정확한 문자열 목록으로 하드코딩된 기존 요약/집계
# 로직(story_generator.py, ui/career_window.py, ui/retire_window.py 3곳 전부)이
# 이 상들을 인식 못 하는 문제가 있었다. award_type을 "리그 올해의 골"/
# "대회 최고의 골"/"FIFA 푸스카스상" 3개 버킷으로 정규화하는 공용 헬퍼로 통일한다
# (한 군데만 고치면 3곳 다 정확해짐 — 리그/대회 이름이 몇 개든 상관없음).
def normalize_award_bucket(award_type: str) -> str:
    """개인상 요약 집계(Counter)용 — 리그/대회별로 이름이 다른 골 관련 상을
    공통 버킷 이름으로 묶는다. 그 외 상(발롱도르/MVP 등)은 원래 이름 그대로."""
    if award_type == "FIFA 푸스카스상":
        return award_type
    if award_type.endswith("올해의 골"):
        return "리그 올해의 골"
    if award_type.endswith("최고의 골"):
        return "대회 최고의 골"
    return award_type


_GOAL_AWARD_ICON = {"FIFA 푸스카스상": "💥", "리그 올해의 골": "⚽", "대회 최고의 골": "🌍"}


def award_icon(award_type: str, fallback_map: dict = None) -> str:
    """개인상 아이콘 조회 — 골 관련 상은 버킷 아이콘, 그 외는 fallback_map(호출부
    기존 icon 딕셔너리) 우선, 없으면 기본 🏅."""
    bucket = normalize_award_bucket(award_type)
    if bucket in _GOAL_AWARD_ICON:
        return _GOAL_AWARD_ICON[bucket]
    if fallback_map:
        return fallback_map.get(award_type, "🏅")
    return "🏅"


TALENT_TIER_ORDER = ["god", "worldclass", "superstar", "topclass", "elite", "pro",
                     "semipro", "amateur", "ordinary", "untalented"]

# [2026-08 신설, 난이도 시스템 13번] 어려움 난이도에서는 새 선수 생성 시 재능
# 등급을 "신"(god)이 절대 뽑히지 않게 한다(신민용 확정) — god을 제외한 8개
# 등급으로 재배분한 확률표를 별도로 둔다. 합계 100%, 중간 등급(프로)이 가장
# 흔하고 양 끝(신급 바로 아래인 월드클래스, 최하단인 재능없음)이 가장 희귀한
# 형태: 월드클래스5%/슈퍼스타12%/엘리트18%/프로20%/세미프로18%/아마추어12%/
# 평범10%/재능없음5%.
TALENT_TIER_ORDER_HARD = [t for t in TALENT_TIER_ORDER if t != "god"]
# [2026-12-20 신민용 확정 — 10단계] 어려움: 월드클래스 4 · 슈퍼스타 6 · 탑클래스 14 · 엘리트 22 · 프로 25 · 세미프로 13 ·
# 아마추어 8 · 평범 4 · 재능없음 4 (합 100, 신 0). 예전 8단계: 5/12/18/20/18/12/10/5.
TALENT_TIER_HARD_PROB = {
    "worldclass": 0.04, "superstar": 0.06, "topclass": 0.14, "elite": 0.22, "pro": 0.25,
    "semipro": 0.13, "amateur": 0.08, "ordinary": 0.04, "untalented": 0.04,
}

# (구버전 호환) 예전 티어명을 새 티어로 매핑 — worldclass/elite/pro/semipro/
# ordinary는 이름이 그대로 남아있어(캡 수치만 재조정) 기존 세이브의
# talent_tier 값이 별도 변환 없이도 새 TALENT_TIERS에서 바로 유효하다.
_LEGACY_TALENT_ALIAS = {
    "gifted": "worldclass", "mid": "elite",
    "normal": "pro", "limited": "semipro",
}

MATCH_STRESS = +20
MATCH_STAT_GAIN_MIN = 1
MATCH_STAT_GAIN_MAX = 2

# 슬럼프
SLUMP_STRESS_THRESHOLD   = 60
SLUMP_HAPPY_THRESHOLD     = 20
SLUMP_CHANCE             = 0.50
SLUMP_RECOVER_STRESS     = 40
SLUMP_TRAIN_PENALTY      = 0.50  # 슬럼프 시 모든 훈련 효율 50% 감소
SLUMP_RATING_PENALTY     = -1.0

# [행복도 연동] 행복도가 낮으면 스트레스가 60에 못 미쳐도(40 이상) 슬럼프 가능.
#   - 행복도가 LOW_HAPPY 이하이면 슬럼프 스트레스 임계치를 60 → 40으로 낮춘다.
#   - 단 이 저행복 구간 발동 확률은 정규 구간보다 낮게(스트레스 60+ 만큼 흔하진 않게).
SLUMP_LOW_HAPPY          = 35   # 행복도 이 값 이하면 '저행복 슬럼프' 구간 진입
SLUMP_LOW_HAPPY_STRESS   = 40   # 저행복일 때 적용되는 낮춘 스트레스 임계치
SLUMP_LOW_HAPPY_CHANCE   = 0.30 # 저행복 구간(스트레스 40~59)에서의 슬럼프 발동 확률

# 부상
# [2026-07 확장] 예전엔 등급(경미/중간/심각) 하나로만 뭉뚱그려서 "부상"이라고만
# 뜨고 회복 기간도 등급 통짜 범위(예: 심각=5~6주)에서 균등하게 뽑았다 — 실제
# 축구 부상은 등급이 같아도 구체적으로 뭐가 다쳤냐에 따라 회복 기간 편차가
# 크다(발목 염좌 2주 vs 십자인대 파열 30주는 둘 다 '심각'으로 뭉치면 안 됨).
# 그래서 등급별로 여러 '구체 부상'을 두고, 그 구체 부상마다 자기 회복 기간
# 범위를 따로 갖게 세분화했다. INJURY_TYPES(등급→주수 범위)는 기존 코드
# 호환용으로 그대로 두고(등급 자체의 대략적 스펙트럼 표시용), 실제 부상 발생
# 시엔 아래 INJURY_DETAILS에서 등급 안의 구체 부상 하나를 더 골라 그 부상
# 고유의 좁은 회복 범위로 주수를 정한다.
INJURY_TYPES = {
    "경미":     (1, 2),
    "중간":     (3, 5),
    "심각":     (6, 10),
    "매우 심각": (16, 32),
}

# 등급 → [(구체 부상명, (최소주, 최대주)), ...]. 등급 안에서 균등 확률로 하나 선택.
INJURY_DETAILS = {
    "경미": [
        ("타박상",          (1, 1)),
        ("근육 경직",        (1, 1)),
        ("경미한 발목 염좌",  (1, 2)),
        ("경미한 무릎 타박상", (1, 2)),
    ],
    "중간": [
        ("햄스트링 경미 손상",   (3, 4)),
        ("발목 인대 염좌",      (3, 4)),
        ("종아리 근육 파열(경도)", (3, 5)),
        ("무릎 염좌",          (4, 5)),
    ],
    "심각": [
        ("햄스트링 심각 손상",   (6, 8)),
        ("발목 인대 파열",      (6, 8)),
        ("반월판 부분 손상",     (7, 9)),
        ("피로 골절",          (8, 10)),
    ],
    "매우 심각": [
        ("전방십자인대(ACL) 파열", (24, 32)),
        ("아킬레스건 파열",       (20, 28)),
        ("경골/비골 골절",       (16, 24)),
    ],
}

# 등급별 발생 확률. 예전(60/30/10) 대비 '매우 심각' 신설분만큼 심각을 살짝 줄임.
INJURY_TIER_CHANCE = {
    "경미": 0.60, "중간": 0.28, "심각": 0.10, "매우 심각": 0.02,
}

# ════════════════════════════════════════════════════════════════
# [2026-08 신설, 부상 시스템 확장 1차] 신민용 제공 부상 데이터 풀
# (실제 스포츠의학 자료 기반 100여 개 항목)을 그대로 데이터화한다.
#
# 위 INJURY_TYPES/INJURY_DETAILS/INJURY_TIER_CHANCE(구버전)는 등급을 먼저
# 뽑고 그 등급 안에서 구체 부상을 고르는 2단계 방식이었다 — 이제는 부상
# 하나하나가 자기 발생가중치(weight)를 직접 들고 있어서 "회복기간이 긴
# 부상일수록 덜 뽑히게" 훨씬 세밀하게 조절할 수 있다. 구버전 dict들은
# 다른 곳에서 참조하는 코드가 없어 그대로 남겨두되(하위호환/비교용),
# _apply_injury()는 이제 아래 INJURY_POOL만 사용한다.
#
# 필드:
#   id           고유 식별자(영문, snake_case)
#   body_part    신체 실루엣 zone 키(ui/player_panel.py의 BodySilhouette와 동일
#                네이밍) — sided=True면 런타임에 'l_'/'r_' 접두사가 랜덤으로 붙는다.
#   sided        좌/우 구분이 있는 부위인지(팔다리 등) — 없으면(머리/목/척추/
#                골반/가슴 등 중앙 부위) 접두사 없이 그대로 사용.
#   name         화면에 표시될 한글 부상명
#   tier         경미/중간/심각/매우 심각 — 기존 등급 체계와 동일 문자열
#                (happy_penalty 등 등급 기반 로직을 그대로 재사용하기 위함)
#   recovery_days 실제 발생 시 회복기간(일)을 이 (최소,최대) 범위에서
#                random.randint로 뽑는다. [2026-08] 신민용 자료의 '경기 복귀
#                기준' 값을 그대로 사용(의학적 완치가 아니라 게임용 기준).
#   pos_cat      포지션별 발생가중치 보정 카테고리(INJURY_POSITION_MULT 키).
#                None이면 포지션 보정 없음(대부분의 부상은 포지션 편차가
#                크지 않다는 게 신민용 방향 — 명시적으로 지정된 것만 보정).
# ════════════════════════════════════════════════════════════════

# 등급별 기본 발생가중치. 숫자가 클수록 잘 뽑힘 — 회복기간이 짧을수록
# (=등급이 낮을수록) 압도적으로 자주 나오게 설계(신민용 확정치 그대로).
INJURY_TIER_BASE_WEIGHT = {
    "경미": 100, "중간": 45, "심각": 12, "매우 심각": 2,
}

# 같은 '매우 심각' 등급이어도 특별히 더 희귀해야 하는 항목(신민용 확정:
# "180~365일짜리 부상은 처음부터 극희귀로 잡아두는 게 좋음") — 등급
# 기본 가중치(2) 대신 이 값을 쓴다. 값은 예시로 준 "ACL 완전파열=1,
# 아킬레스건 완전파열=0.5"를 기준점 삼아 비슷한 수준의 초중증 부상들에
# 상대적으로 배분했다 — 1차 구현 단계 잠정치, 장기 시뮬레이션(100~200년)
# 실측 후 위아래로 조정 예정(신민용 방향과 동일).
INJURY_WEIGHT_OVERRIDE = {
    "acl_complete":            1.0,
    "achilles_complete":       0.5,
    "femur_fracture":          0.3,
    "pelvis_fracture":         0.5,
    "cervical_fracture":       0.3,
    "femoral_neck_fracture":   0.4,
    "multi_ligament_injury":   0.4,
    "patellar_tendon_rupture": 0.8,
    "pcl_injury":              0.8,
    "hip_labrum":              0.8,
    "tibia_fibula_fracture":   0.6,
    "hamstring_complete":      0.8,
    "quad_complete_tear":      0.8,
}

# (id, body_part, sided, name, tier, (최소일,최대일), pos_cat)
_INJURY_POOL_RAW = [
    # ── 1. 머리/얼굴 (unsided) ──
    ("head_contusion",        "head", False, "두부 타박상",       "경미", (2, 7),    "face"),
    ("face_contusion",        "head", False, "안면 타박상",       "경미", (2, 7),    "face"),
    ("nose_contusion",        "head", False, "코 타박상",         "경미", (2, 7),    "face"),
    ("face_laceration",       "head", False, "안면 열상",         "경미", (3, 14),   "face"),
    ("concussion",            "head", False, "뇌진탕",            "중간", (7, 21),   "face"),
    ("concussion_severe",     "head", False, "심한 뇌진탕",       "심각", (21, 42),  "face"),
    ("nasal_fracture",        "head", False, "코뼈 골절",         "중간", (14, 35),  "face"),
    ("zygomatic_fracture",    "head", False, "광대뼈 골절",       "심각", (28, 56),  "face"),
    ("orbital_fracture",      "head", False, "안와 골절",         "심각", (42, 84),  "face"),
    ("mandible_fracture",     "head", False, "하악골 골절",       "심각", (42, 90),  "face"),

    # ── 2. 목 (unsided) ──
    ("neck_strain",           "neck", False, "목 근육 염좌",      "경미", (3, 14),   None),
    ("neck_tension",          "neck", False, "목 근육 긴장",      "경미", (3, 14),   None),
    ("cervical_contusion",    "neck", False, "경추 타박상",       "경미", (7, 21),   None),
    ("cervical_sprain",       "neck", False, "경추 염좌",         "중간", (14, 42),  None),
    ("cervical_disc",         "neck", False, "경추 디스크 손상",  "심각", (28, 90),  None),
    ("cervical_fracture",     "neck", False, "경추 골절",         "매우 심각", (90, 180), None),

    # ── 3. 어깨 (sided) ──
    ("shoulder_contusion",     "shoulder", True, "어깨 타박상",         "경미", (3, 10),   "shoulder"),
    ("shoulder_muscle_sprain", "shoulder", True, "어깨 근육 염좌",      "경미", (7, 21),   "shoulder"),
    ("shoulder_joint_sprain",  "shoulder", True, "어깨 관절 염좌",      "중간", (7, 28),   "shoulder"),
    ("shoulder_dislocation",   "shoulder", True, "어깨 탈구",           "심각", (28, 84),  "shoulder"),
    ("shoulder_labrum",        "shoulder", True, "어깨 관절순 손상",    "매우 심각", (42, 120), "shoulder"),
    ("rotator_cuff",           "shoulder", True, "회전근개 손상",       "심각", (21, 90),  "shoulder"),
    ("clavicle_fracture",      "shoulder", True, "쇄골 골절",           "심각", (42, 90),  "shoulder"),

    # ── 4. 팔/팔꿈치 (sided) ──
    ("arm_contusion",       "upper_arm", True, "팔 타박상",       "경미", (2, 7),   None),
    ("arm_muscle_sprain",   "upper_arm", True, "팔 근육 염좌",    "경미", (5, 21),  None),
    ("elbow_contusion",     "elbow",     True, "팔꿈치 타박상",   "경미", (3, 10),  None),
    ("elbow_sprain",        "elbow",     True, "팔꿈치 염좌",     "중간", (7, 28),  None),
    ("elbow_dislocation",   "elbow",     True, "팔꿈치 탈구",     "심각", (28, 70), None),
    ("humerus_fracture",    "upper_arm", True, "상완골 골절",     "매우 심각", (60, 120), None),
    ("olecranon_fracture",  "elbow",     True, "주두 골절",       "매우 심각", (60, 120), None),

    # ── 5. 손/손목 (sided, 손가락·손목은 hand zone으로 통합) ──
    ("hand_contusion",              "hand",    True, "손 타박상",           "경미", (2, 7),   "wrist"),
    ("finger_contusion",            "hand",    True, "손가락 타박상",       "경미", (2, 7),   "finger"),
    ("finger_sprain",               "hand",    True, "손가락 염좌",         "경미", (3, 14),  "finger"),
    ("finger_dislocation",          "hand",    True, "손가락 탈구",         "중간", (14, 42), "finger"),
    ("wrist_sprain",                "hand",    True, "손목 염좌",           "중간", (7, 28),  "wrist"),
    ("wrist_ligament",              "hand",    True, "손목 인대 손상",      "심각", (21, 70), "wrist"),
    ("radius_forearm_fracture",     "forearm", True, "요골 골절",           "매우 심각", (45, 90), "wrist"),
    ("ulna_forearm_fracture",       "forearm", True, "척골 골절",           "매우 심각", (45, 90), "wrist"),
    ("wrist_distal_radius_fracture","hand",    True, "손목 골절",           "매우 심각", (42, 90), "wrist"),
    ("metacarpal_fracture",         "hand",    True, "중수골 골절",         "심각", (28, 70), "wrist"),
    ("phalanx_fracture",            "hand",    True, "손가락 골절",         "중간", (21, 56), "finger"),

    # ── 6. 가슴/갈비뼈 (unsided) ──
    ("chest_contusion",     "chest", False, "가슴 타박상",       "경미", (3, 10),  None),
    ("rib_contusion",       "chest", False, "갈비뼈 타박상",     "경미", (7, 21),  None),
    ("intercostal_muscle",  "chest", False, "늑간근 손상",       "중간", (14, 42), None),
    ("thoracic_sprain",     "chest", False, "흉곽 염좌",         "중간", (7, 28),  None),
    ("single_rib_fracture", "chest", False, "단일 갈비뼈 골절",  "중간", (21, 42), None),
    ("multi_rib_fracture",  "chest", False, "다발성 갈비뼈 골절", "심각", (42, 84), None),

    # ── 7. 허리/척추 (unsided, 발생 확률 낮게 — 가중치로 처리) ──
    ("low_back_strain",        "back", False, "허리 근육 긴장",     "경미", (3, 14),  None),
    ("lumbar_sprain",          "back", False, "요추 염좌",          "중간", (7, 28),  None),
    ("low_back_muscle_injury", "back", False, "허리 근육 손상",     "중간", (14, 42), None),
    ("spinal_contusion",       "back", False, "척추 타박상",        "중간", (14, 42), None),
    ("lumbar_disc",            "back", False, "요추 디스크 손상",   "매우 심각", (28, 90), None),

    # ── 8. 골반/엉덩이 (unsided) ──
    ("pelvis_contusion",     "pelvis", False, "골반 타박상",         "경미", (3, 10),   None),
    ("glute_contusion",      "pelvis", False, "둔근 타박상",         "경미", (3, 10),   None),
    ("glute_strain",         "pelvis", False, "둔근 근육 긴장",      "경미", (7, 21),   None),
    ("glute_tear",           "pelvis", False, "둔근 근육 파열",      "심각", (21, 56),  None),
    ("hip_sprain",           "pelvis", False, "고관절 염좌",         "중간", (14, 42),  None),
    ("hip_impingement",      "pelvis", False, "고관절 충돌 증후군",  "중간", (14, 60),  None),
    ("hip_labrum",           "pelvis", False, "고관절 관절순 손상",  "매우 심각", (42, 120), None),
    ("pelvis_fracture",      "pelvis", False, "골반 골절",           "매우 심각", (90, 180), None),
    ("femoral_neck_fracture","pelvis", False, "대퇴골 경부 골절",    "매우 심각", (120, 240), None),

    # ── 9. 사타구니/내전근 (thigh zone, sided) ──
    ("groin_pain",             "thigh", True, "사타구니 통증",       "경미", (3, 14),  "groin"),
    ("adductor_sprain",        "thigh", True, "내전근 염좌",         "경미", (7, 21),  "groin"),
    ("adductor_muscle_injury", "thigh", True, "내전근 근육 손상",    "중간", (14, 42), "groin"),
    ("adductor_partial_tear",  "thigh", True, "내전근 부분 파열",    "심각", (21, 56), "groin"),
    ("adductor_complete_tear", "thigh", True, "내전근 완전 파열",    "매우 심각", (42, 90), "groin"),
    ("sports_hernia",          "thigh", True, "스포츠 탈장",         "심각", (28, 84), "groin"),

    # ── 10. 허벅지 - 햄스트링 (sided) ──
    ("hamstring_tension",  "thigh", True, "햄스트링 근육 긴장",     "경미", (5, 14),   "hamstring"),
    ("hamstring_minor",    "thigh", True, "햄스트링 경미한 손상",   "경미", (7, 21),   "hamstring"),
    ("hamstring_partial",  "thigh", True, "햄스트링 부분 파열",     "중간", (21, 42),  "hamstring"),
    ("hamstring_moderate", "thigh", True, "햄스트링 중등도 파열",   "심각", (28, 56),  "hamstring"),
    ("hamstring_severe",   "thigh", True, "햄스트링 중증 파열",     "매우 심각", (42, 90),  "hamstring"),
    ("hamstring_complete", "thigh", True, "햄스트링 완전 파열",     "매우 심각", (90, 180), "hamstring"),

    # ── 11. 허벅지 - 대퇴사두근 (sided) ──
    ("quad_contusion",     "thigh", True, "대퇴사두근 타박상",     "경미", (3, 14),   None),
    ("quad_tension",       "thigh", True, "대퇴사두근 근육 긴장",  "경미", (5, 14),   None),
    ("quad_injury",        "thigh", True, "대퇴사두근 손상",       "중간", (7, 28),   None),
    ("quad_partial_tear",  "thigh", True, "대퇴사두근 부분 파열",  "심각", (21, 56),  None),
    ("quad_severe_tear",   "thigh", True, "대퇴사두근 중증 파열",  "매우 심각", (42, 90),  None),
    ("quad_complete_tear", "thigh", True, "대퇴사두근 완전 파열",  "매우 심각", (90, 180), None),

    # ── 12. 허벅지 - 기타 (sided) ──
    ("thigh_contusion",             "thigh", True, "대퇴근 타박상",        "경미", (3, 14),  None),
    ("rectus_femoris_injury",       "thigh", True, "대퇴직근 손상",        "중간", (7, 42),  None),
    ("tensor_fasciae_latae_injury", "thigh", True, "대퇴근막장근 손상",    "경미", (7, 28),  None),
    ("thigh_cramp",                 "thigh", True, "허벅지 근육 경련",     "경미", (1, 3),   None),
    ("femur_fracture",              "thigh", True, "대퇴골 골절",          "매우 심각", (180, 365), None),

    # ── 13. 무릎 - 인대 (sided) ──
    ("knee_sprain",             "knee", True, "무릎 염좌",                    "경미", (7, 21),   "knee_ligament"),
    ("mcl_minor",                "knee", True, "내측측부인대(MCL) 경미 손상", "중간", (14, 28),  "knee_ligament"),
    ("mcl_partial",              "knee", True, "MCL 부분 파열",               "중간", (28, 56),  "knee_ligament"),
    ("mcl_complete",             "knee", True, "MCL 완전 파열",               "심각", (56, 90),  "knee_ligament"),
    ("lcl_injury",               "knee", True, "외측측부인대(LCL) 손상",      "심각", (21, 60),  "knee_ligament"),
    ("acl_partial",              "knee", True, "전방십자인대(ACL) 부분 손상", "매우 심각", (60, 150), "knee_ligament"),
    ("acl_complete",             "knee", True, "전방십자인대(ACL) 완전 파열", "매우 심각", (180, 300), "knee_ligament"),
    ("pcl_injury",               "knee", True, "후방십자인대(PCL) 손상",      "매우 심각", (60, 180), "knee_ligament"),
    ("multi_ligament_injury",    "knee", True, "다중 인대 손상",              "매우 심각", (180, 365), "knee_ligament"),

    # ── 14. 무릎 - 반월상연골 (sided) ──
    ("meniscus_minor",     "knee", True, "반월상연골 타박/경미 손상", "중간", (7, 21),   "knee_ligament"),
    ("meniscus_tear",      "knee", True, "반월상연골 파열",           "심각", (28, 70),  "knee_ligament"),
    ("meniscus_repair",    "knee", True, "반월상연골 봉합술",         "매우 심각", (60, 120), "knee_ligament"),
    ("meniscus_resection", "knee", True, "반월상연골 절제술",         "심각", (30, 60),  "knee_ligament"),

    # ── 15. 무릎 - 힘줄/관절 (sided) ──
    ("patellar_tendinitis",     "knee", True, "슬개건염",              "중간", (14, 60),  None),
    ("patellar_tendon_partial", "knee", True, "슬개건 부분 손상",      "심각", (28, 90),  None),
    ("patellar_tendon_rupture", "knee", True, "슬개건 파열",           "매우 심각", (120, 240), None),
    ("patella_contusion",       "knee", True, "슬개골 타박상",         "경미", (7, 21),   None),
    ("patellofemoral_pain",     "knee", True, "슬개대퇴 통증 증후군",  "중간", (14, 60),  None),
    ("knee_synovitis",          "knee", True, "무릎 관절염/활액막염",  "경미", (7, 42),   None),
    ("patella_fracture",        "knee", True, "슬개골 골절",           "매우 심각", (60, 120), None),

    # ── 16. 종아리 (sided) ──
    ("calf_contusion",       "calf", True, "종아리 타박상",     "경미", (3, 10),   None),
    ("calf_tension",         "calf", True, "종아리 근육 긴장",  "경미", (5, 14),   None),
    ("calf_injury",          "calf", True, "종아리 근육 손상",  "중간", (7, 28),   None),
    ("gastrocnemius_partial","calf", True, "비복근 부분 파열",  "심각", (21, 56),  None),
    ("soleus_injury",        "calf", True, "가자미근 손상",     "중간", (14, 42),  None),
    ("calf_severe_tear",     "calf", True, "종아리 중증 파열",  "매우 심각", (42, 90),  None),
    ("tibia_fracture",       "calf", True, "경골 골절",         "매우 심각", (90, 180), None),
    ("fibula_fracture",      "calf", True, "비골 골절",         "심각", (45, 90),  None),
    ("tibia_fibula_fracture","calf", True, "경골+비골 골절",    "매우 심각", (120, 240), None),

    # ── 17. 아킬레스건 (ankle zone, sided) ──
    ("achilles_pain",        "ankle", True, "아킬레스건 통증",      "중간", (7, 42),   None),
    ("achilles_tendinitis",  "ankle", True, "아킬레스건염",         "심각", (21, 90),  None),
    ("achilles_partial",     "ankle", True, "아킬레스건 부분 손상", "매우 심각", (60, 150), None),
    ("achilles_complete",    "ankle", True, "아킬레스건 완전 파열", "매우 심각", (180, 365), None),

    # ── 18. 발목 (sided) ──
    ("ankle_contusion",           "ankle", True, "발목 타박상",              "경미", (2, 7),    "ankle_sprain"),
    ("ankle_sprain_minor",        "ankle", True, "발목 염좌 경미",           "경미", (3, 10),   "ankle_sprain"),
    ("ankle_sprain_moderate",     "ankle", True, "발목 염좌 중등도",         "중간", (14, 28),  "ankle_sprain"),
    ("ankle_sprain_severe",       "ankle", True, "발목 염좌 중증",           "심각", (28, 60),  "ankle_sprain"),
    ("lateral_ligament_injury",   "ankle", True, "외측 인대 손상",           "중간", (14, 42),  "ankle_sprain"),
    ("lateral_ligament_partial",  "ankle", True, "외측 인대 부분 파열",      "심각", (21, 56),  "ankle_sprain"),
    ("lateral_ligament_complete", "ankle", True, "외측 인대 완전 파열",      "매우 심각", (42, 90),  "ankle_sprain"),
    ("deltoid_ligament_injury",   "ankle", True, "내측 삼각인대 손상",       "매우 심각", (28, 90),  "ankle_sprain"),
    ("high_ankle_sprain",         "ankle", True, "발목 경비인대 손상(High ankle sprain)", "매우 심각", (30, 90), "ankle_sprain"),
    ("ankle_fracture",            "ankle", True, "발목 골절",                "매우 심각", (60, 150), "ankle_sprain"),

    # ── 19. 발/발가락 (foot zone, sided — 발가락은 발에 통합) ──
    ("foot_contusion",         "foot", True, "발 타박상",           "경미", (2, 7),    None),
    ("plantar_fasciitis",      "foot", True, "발바닥 근막염",       "중간", (14, 60),  None),
    ("foot_dorsum_contusion",  "foot", True, "발등 타박상",         "경미", (3, 10),   None),
    ("metatarsal_contusion",   "foot", True, "중족골 타박상",       "경미", (7, 21),   None),
    ("toe_sprain",             "foot", True, "발가락 염좌",         "경미", (3, 14),   None),
    ("metatarsal_fracture",    "foot", True, "중족골 골절",         "심각", (42, 90),  None),
    ("foot_bone_fracture",     "foot", True, "발뼈 골절",           "매우 심각", (42, 120), None),
    ("toe_fracture",           "foot", True, "발가락 골절",         "중간", (21, 56),  None),
    ("big_toe_joint_injury",   "foot", True, "엄지발가락 관절 손상","중간", (14, 42),  None),
    ("talus_fracture",         "foot", True, "거골 골절",           "매우 심각", (90, 180), None),
    ("calcaneus_fracture",     "foot", True, "종골 골절",           "매우 심각", (90, 180), None),

    # ── 21. 피부/기타 (부위는 흔한 발생 위치로 배치, sided) ──
    ("skin_abrasion",             "calf", True,  "피부 찰과상",         "경미", (1, 3),  None),
    ("skin_laceration",           "calf", True,  "피부 열상",           "경미", (2, 10), None),
    ("skin_laceration_stitches",  "calf", True,  "봉합이 필요한 열상",  "경미", (5, 21), None),
    ("toenail_injury",            "foot", True,  "발톱 손상",           "경미", (3, 21), None),
    ("hematoma",                  "thigh",True,  "혈종",                "경미", (3, 21), None),
    ("muscle_cramp",              "calf", True,  "근육 경련",           "경미", (1, 3),  None),
    ("heat_exhaustion",           "abdomen", False, "탈수/열탈진",       "경미", (1, 3),  None),
]

INJURY_POOL = [
    {
        "id": _id, "body_part": _bp, "sided": _sd, "name": _nm, "tier": _tr,
        "recovery_days": _rd, "pos_cat": _pc,
        "weight": INJURY_WEIGHT_OVERRIDE.get(_id, INJURY_TIER_BASE_WEIGHT.get(_tr, 10)),
    }
    for (_id, _bp, _sd, _nm, _tr, _rd, _pc) in _INJURY_POOL_RAW
]

# 포지션 그룹 — 기존 position_group()(GK/DEF/ATK 3그룹, CDM을 DEF로 취급)과는
# 목적이 달라 별도로 둔다. 부상 위치 보정은 실제 스포츠의학 관점(GK=손/손목/
# 어깨 특화, MF=활동량 기반 햄스트링/발목 등)이 기준이라 CDM은 MF로 분류.
INJURY_POS_GROUP = {
    "GK": "GK",
    "CB": "DF", "LB": "DF", "RB": "DF",
    "CDM": "MF", "CM": "MF", "CAM": "MF",
    "LW": "FW", "RW": "FW", "CF": "FW", "ST": "FW",
}


def get_injury_pos_group(position: str) -> str:
    """포지션 문자열 → 'GK'/'DF'/'MF'/'FW'. 못 찾으면 'MF'(가장 무난한 기본값)."""
    return INJURY_POS_GROUP.get(position, "MF")


# [2026-08 신설, 신민용 확정 — 1차 구현은 명시적으로 지정된 카테고리만
# 보정] "포지션마다 부상 확률 전체를 다르게"가 아니라 "부상 종류별
# 발생가중치를 포지션에 따라 보정"하는 구조. pos_cat이 None인 부상(대다수)은
# 포지션 무관 동일 가중치 — 실제 축구도 특정 포지션이 특정 부상만 걸리는
# 게 아니므로, 명시적 근거가 있는 카테고리에만 약하게(0.7~2.0배) 적용한다.
INJURY_POSITION_MULT = {
    "hamstring":     {"GK": 0.7, "DF": 1.0, "MF": 1.2, "FW": 1.2},
    "ankle_sprain":  {"GK": 0.9, "DF": 1.1, "MF": 1.2, "FW": 1.2},
    "knee_ligament": {"GK": 0.8, "DF": 1.1, "MF": 1.1, "FW": 1.2},
    "groin":         {"GK": 0.7, "DF": 0.9, "MF": 1.2, "FW": 1.2},
    "shoulder":      {"GK": 1.8, "DF": 1.0, "MF": 0.7, "FW": 0.6},
    "finger":        {"GK": 2.0, "DF": 0.5, "MF": 0.3, "FW": 0.3},
    "wrist":         {"GK": 1.8, "DF": 0.7, "MF": 0.4, "FW": 0.3},
    "face":          {"GK": 1.4, "DF": 1.1, "MF": 1.0, "FW": 1.0},
}


def _lerp_curve(points, x):
    """points: [(x0,y0),(x1,y1),...] x 오름차순 정렬된 구간표를 선형보간.
    x가 범위 밖이면 양 끝값으로 clamp. 확률/배율 커브 전부 이 함수 하나로
    통일해서 쓴다(위험 factor 커브, 위험 배율 커브, 심각도 배율 커브 등)."""
    if x <= points[0][0]:
        return points[0][1]
    if x >= points[-1][0]:
        return points[-1][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x0 <= x <= x1:
            t = (x - x0) / (x1 - x0)
            return y0 + (y1 - y0) * t
    return points[-1][1]


# ════════════════════════════════════════════════════════════════
# [2026-08 신설, 부상 시스템 확장 3단계 — GPT 3~4차 검토 + 신민용 확정]
# stress/injury_load → 부상 발생 확률. 하드 임계값(100=강제부상)은 "최종
# 안전장치"로 남기고, 100 미만 구간에도 완만하게 확률이 붙는 구조.
# risk_score(0~1 factor)와 injury_probability(실제 %)를 완전히 분리한다
# — 섞어서 계산하면(예: 0.002+0.45+0.55=1.002) 의미 없는 값이 나온다는
# 지적을 반영.
# ════════════════════════════════════════════════════════════════

# stress/injury_load 각각을 0~1 위험 factor로 바꾸는 구간표(선형보간).
# 둘 다 같은 형태를 쓴다 — 50 미만은 사실상 안전, 90 넘어가면 급격히 위험.
INJURY_RISK_FACTOR_CURVE = [
    (0, 0.00), (50, 0.00), (65, 0.10), (80, 0.30),
    (90, 0.60), (97, 0.85), (100, 1.00),
]

# 위 stress_factor/load_factor를 가중합쳐 combined_factor(0~1)를 만들 때의
# 가중치. injury_load 쪽을 더 크게 — "이 시스템의 존재 이유가 stress와
# 별개로 장기 혹사를 추적하는 것"이기 때문(GPT 근거).
INJURY_RISK_STRESS_WEIGHT = 0.45
INJURY_RISK_LOAD_WEIGHT   = 0.55

# combined_factor(0~1) → 기본확률에 곱할 배율.
INJURY_RISK_MULT_CURVE = [
    (0.00, 1.0), (0.25, 1.5), (0.50, 3.0),
    (0.75, 6.0), (0.90, 12.0), (0.97, 25.0), (1.00, 25.0),
]

# 세션당 기본 확률과 상한 — 둘 다 잠정치, QA 1 결과 보고 조정 예정.
# base: "부상 없는 평상시"에도 걸리는 최소 확률. max: 100 미만 구간에서
# 아무리 위험해도 이 값을 넘지 않음(100 이상은 별도로 무조건 발동).
INJURY_BASE_PROBABILITY = 0.0015   # 0.15%
INJURY_MAX_PROBABILITY  = 0.08     # 8% (GPT 권고 5~10% 구간의 중간값)

# [2026-09 신설, 신민용 리포트: "고강도 훈련도 지금은 부상 확률이 아예
# 없는 거나 마찬가지다 — 1%정도는 넣어줘"] 위 INJURY_BASE_PROBABILITY는
# stress/injury_load가 둘 다 낮은(50 미만) 평소엔 0.15%에 mult=1.0이
# 그대로 곱해져 사실상 체감이 안 됐다 — 고강도를 휴식과 번갈아 관리
# 잘하면 stress/load가 항상 50 밑에 머물러 몇 시즌을 해도 부상을 거의
# 못 본다는 뜻. "재능 프로가 고강도 풀로 해도 100을 못 찍는 것처럼,
# 고강도는 그 자체로 부상 위험이 있는 훈련이어야 한다"는 설계 의도에
# 맞춰, 고강도 세션 전용 기본확률을 훨씬 높게 잡는다 — stress/load가
# 낮은 평소에도 최소 1%는 깔리고, 여기에 기존 mult(stress/load 위험도)가
# 그대로 곱해져 더 위험할 땐 더 위험해진다. 중강도/저강도/휴식은
# 기존 INJURY_BASE_PROBABILITY 그대로 유지(요청 범위 밖).
HIGH_INTENSITY_INJURY_BASE_PROBABILITY = 0.004  # [2026-12-07 MYG 확정] 1% → 0.4%


def calc_injury_probability(stress: float, injury_load: float, ttype: str = None) -> float:
    """100 미만 구간에서 이번 세션에 부상이 발생할 확률(0~1)을 계산.
    100 이상 강제발동은 호출부에서 별도로 처리(이 함수는 그 경우 안 씀).
    [2026-09 확장] ttype="고강도"면 위 HIGH_INTENSITY_INJURY_BASE_PROBABILITY
    (1%)를 기본확률로 쓴다 — 그 외(중강도/저강도/휴식/None)는 기존과
    동일하게 INJURY_BASE_PROBABILITY(0.15%)."""
    stress_factor = _lerp_curve(INJURY_RISK_FACTOR_CURVE, stress)
    load_factor   = _lerp_curve(INJURY_RISK_FACTOR_CURVE, injury_load)
    combined = (INJURY_RISK_STRESS_WEIGHT * stress_factor
                + INJURY_RISK_LOAD_WEIGHT * load_factor)
    mult = _lerp_curve(INJURY_RISK_MULT_CURVE, combined)
    base = HIGH_INTENSITY_INJURY_BASE_PROBABILITY if ttype == "고강도" else INJURY_BASE_PROBABILITY
    return min(INJURY_MAX_PROBABILITY, base * mult)


# ════════════════════════════════════════════════════════════════
# [2026-08 신설, 부상 시스템 확장 — 경기 중 부상] 신민용 확정: 훈련 부상은
# "관리의 결과"(stress/injury_load가 쌓이면 위험도 같이 오르는 연속적 구조),
# 경기 부상은 "경기에서 발생하는 희귀한 사고"라는 성격 차이를 명확히 둔다.
# 그래서 훈련과 같은 risk_score 합성 방식을 쓰지 않고, 포지션·부상체질별
# 고정 기본 확률(매우 낮음) × injury_load 보정이라는 훨씬 단순한 구조로
# 간다 — "관리 잘해서 경기 나갔더니 경기에서 계속 다친다"는 이상한
# 결과를 피하기 위해 injury_load 보정 자체도 완만하게(최대 2.5배) 잡는다.
# ════════════════════════════════════════════════════════════════

# 경기당 기본 부상 확률(신민용 확정치) — 부상체질만 명시, 나머지는 전부
# 동일하게 기본값(강철체질은 애초에 injury_immune이라 이 표 자체를 안 봄 —
# 호출부에서 면역 체크가 먼저 걸린다).
MATCH_INJURY_BASE_PROBABILITY = {
    "부상체질": 0.05,
}
MATCH_INJURY_BASE_PROBABILITY_DEFAULT = 0.01

# injury_load에 따른 경기 부상 확률 배율 — 완만하게(최대 ×2.5). 훈련 쪽
# INJURY_RISK_MULT_CURVE(최대 ×25)를 그대로 갖다 쓰면 기본 1~5%에 곱해져
# 극단적으로 커지므로(예: 5%×25=125%) 별도의 훨씬 완만한 커브를 쓴다.
MATCH_INJURY_LOAD_RISK_CURVE = [
    (0, 1.0), (50, 1.0), (70, 1.3), (85, 1.7), (95, 2.1), (100, 2.5),
]
# 최종 확률 상한 — injury_load가 극단(100 근처)이어도 이 값을 못 넘음.
MATCH_INJURY_MAX_PROBABILITY = 0.15

# [2026-09 신설, 신민용 요청: "경기 전날 고강도 훈련을 하면 경기 부상
# 확률을 높여줘"] injury_load 곡선만으로는 고강도 세션 딱 한 번만으로는
# 거의 안 움직인다(위 커브가 50 미만이면 배율 1.0 그대로라, 그 전까지
# 잘 관리해온 선수라면 하루 고강도 정도로는 50을 잘 안 넘음) — "바로
# 전날 고강도를 했다"는 사실 자체에 대한 별도의 직접적인 배율을 둔다.
MATCH_INJURY_PREV_HIGH_INTENSITY_MULT = 1.5


def calc_match_injury_probability(injury_load: float, physical_trait: str,
                                   prev_day_high_intensity: bool = False) -> float:
    """경기 1회당 부상 확률(0~1). 강철체질(injury_immune)은 호출부에서
    이 함수 자체를 안 부르고 걸러낸다 — 이 함수는 "면역이 아닌 선수"만
    대상으로 한다.
    [2026-09 확장] prev_day_high_intensity=True(경기 바로 전날 고강도
    훈련을 했음)면 MATCH_INJURY_PREV_HIGH_INTENSITY_MULT(1.5배)를 추가로
    곱한다 — injury_load 배율과는 별개로 겹쳐 적용된다(둘 다 반영해야
    "몸 상태 자체도 안 좋은데 전날 무리까지 했다"가 제대로 표현됨)."""
    base = MATCH_INJURY_BASE_PROBABILITY.get(physical_trait, MATCH_INJURY_BASE_PROBABILITY_DEFAULT)
    mult = _lerp_curve(MATCH_INJURY_LOAD_RISK_CURVE, injury_load)
    if prev_day_high_intensity:
        mult *= MATCH_INJURY_PREV_HIGH_INTENSITY_MULT
    return min(MATCH_INJURY_MAX_PROBABILITY, base * mult)


# [2026-08 신설] injury_load가 높을수록 심각/매우심각 쪽으로 부상 종류
# 가중치가 이동하도록 — 등급(tier)별로 서로 다른 커브를 곱한다. 84와 85
# 사이에 갑자기 다른 세상이 되지 않도록 계단식이 아니라 연속 선형보간.
# 숫자는 "심각" 등급에 대해 GPT가 준 예시(20→×0.8 ... 95→×2.2)를 기준점
# 삼아, 등급이 낮을수록 반대 방향(낮은 load일 때 유리)으로, 등급이 높을
# 수록 더 가파르게 되도록 대칭적으로 확장한 잠정치 — QA 후 조정 예정.
INJURY_LOAD_SEVERITY_CURVE = {
    "경미":     [(0, 1.3), (20, 1.2), (50, 1.0), (70, 0.8), (85, 0.6), (95, 0.4), (100, 0.4)],
    "중간":     [(0, 1.0), (20, 1.0), (50, 1.0), (70, 1.05), (85, 1.1), (95, 1.1), (100, 1.1)],
    "심각":     [(0, 0.7), (20, 0.8), (50, 1.0), (70, 1.3), (85, 1.7), (95, 2.2), (100, 2.2)],
    "매우 심각": [(0, 0.4), (20, 0.5), (50, 1.0), (70, 1.6), (85, 2.4), (95, 3.4), (100, 3.4)],
}

# [2026-08 신설] 나이가 들수록 injury_load가 더 크게 쌓이는 배율. 20대=1.0,
# 30대=1.2, 40대=1.4, 50대 이상=1.6(상한 clamp). 저장하지 않고 나이에서
# 매번 즉시 계산(GPT 권고 — "시즌 전환 때만 갱신"은 생일이 시즌 중일 수
# 있어 부정확해질 여지가 있고, 이런 단순 산술은 매 세션 계산해도 성능에
# 영향 없음).
def get_injury_load_age_mult(age: int) -> float:
    return min(1.6, 1.0 + max(0, (age - 20) // 10) * 0.2)


# [2026-08 v5 신설, 신민용+GPT 확정 — v4 실패 이후 재설계] injury_load
# 훈련 증가값을 stress_delta 재사용에서 완전히 독립된 자체 스케일로
# 분리한다. v4가 실패한 이유는 stress_delta(11)를 그대로 베이스로 쓰고
# 거기에 배율(×1.8)+경기배율(×1.4)을 곱해서 두 배율이 겹쳐 곱셈 폭발이
# 났기 때문 — 이번엔 처음부터 작은 자체 숫자로 시작해서 배율을 겹치지
# 않는다. 목표: 중강도(4)-휴식(7)은 거의 회복, 고강도(14)-휴식(7)은
# 절반이 남아서 반복하면 서서히 누적(14→7→21→14→28→21...). "stress는
# 이번엔 다시 안 건드린다"는 원칙 — 이 표는 stress와 완전히 무관.
INJURY_LOAD_TRAINING_VALUE = {
    "유스경기": 8,   # [2026-12-07 MYG] 유스 경기 신체부담(고정 +8)
    "저강도": 2,
    "중강도": 4,
    "포지션훈련": 4,   # [2026-12-25] 중강도와 같다
    "강점훈련": 7,
    "약점훈련": 7,
    "고강도": 14,
}
# injury_load 전용 휴식 회복값 — stress의 -20과 별개. -7/-11도 실측해봤으나
# -7은 A(중강도3+휴식3+경기1) 같은 "안전해야 할" 패턴까지 연 2.53회로
# 터졌고(경기 자체가 새 훈련 스케일보다 상대적으로 커서), -11도 B(고강도
# 2회+휴식3+경기1)가 연 3.00회로 아직 높았다. -13에서 A/B(고강도 0~2회)는
# 연 0.2~0.4회로 안전, C/D(고강도 3~4회)는 연 4.3~5.9회로 뚜렷하게
# 위험해지는 깔끔한 계단이 나와 이 값으로 확정(자세한 실측 과정은 부상
# 시스템 설계 문서 3.13 참고).
INJURY_LOAD_REST_RECOVERY = -16   # [2026-12-14 신민용 확정 안2] -13 → -16 — 경기 신체부담 상향분을 휴식이 흡수(아래 경기 값 주석)


# [2026-08 v5 수정 — 실측 후 GPT 지시 재검토] "경기는 기존 age×match
# 방식 유지"로 시작했으나, 실제로 돌려보니 문제가 발견됨: 훈련은 독립
# 스케일로 작게 줄었는데(고강도=14) 경기는 옛 stress 기반 큰 값(승6~패16)
# ×1.4를 그대로 써서 경기 하나(평균 15.4)가 "중강도3+휴식3" 6일 전체
# 순변화(-9)보다 커져버렸다 — 결과적으로 경기가 있는 주는 훈련을 어떻게
# 짜든 거의 항상 순증가로 뒤집혀서, "안전해야 할" 패턴(A)까지 연 2.53회로
# 폭증(실측 확인). 그래서 경기도 훈련과 같은 독립 스케일 원칙으로
# 맞춘다 — MATCH_INJURY_LOAD_MULT는 더 이상 쓰지 않고, 승/무/패 각각의
# injury_load 값을 훈련 스케일과 비슷한 크기로 직접 지정(경기가 "고강도
# 훈련 한 번과 비슷하거나 약간 더 부담" 수준이 되도록 — 실제로 경기가
# 어떤 단일 훈련보다도 신체 부담이 크다는 원래 취지는 유지하되 스케일만
# 맞춤).
# [2026-12-14 신민용 확정 안2: "경기 스트레스·신체부담이 고강도보다 낮은 건 문제"] 4/8/13 → 15/16/18 — 이긴 경기도
# 고강도(14)보다 무겁게. 휴식 회복을 -13 → -16으로 같이 올려 주간 패턴별 연간 부상은 예전 수준 유지(측정: 중강도3·휴식3·경기1
# 0.76회 그대로, 고강도2 주 0.98 → 0.96, 고강도3 주 1.69 → 1.61, 고강도4 주는 여전히 위험 7~8회).
INJURY_LOAD_MATCH_VALUE = {"win": 15, "draw": 16, "loss": 18}

# [2026-08 신설, 신민용+GPT 확정: "스트레스는 리그 경기에서 더 쌓이며
# 승/무/패에 따라 차이가 있어야"] 경기 stress = 기본부하 + 결과보정.
# 1차 실험값 — 승6 / 무11 / 패16. base+modifier로 분리해두면 나중에
# 라이벌전/컵결승/연패 같은 상황을 modifier 쪽에 추가로 얹기 쉽다.
# [2026-12-14 신민용 확정 안2] 승 6 / 무 11 / 패 16 → 승 12 / 무 15 / 패 18 — 이긴 경기도 고강도 훈련(+11)보다 무겁게.
MATCH_STRESS_BASE = 15
MATCH_RESULT_STRESS_MOD = {"win": -3, "draw": 0, "loss": 3}


def get_position_multiplier(entry: dict, pos_group: str = None) -> float:
    """부상 종류 하나(entry)에 대한 포지션 보정 배율. pos_group은
    get_injury_pos_group()의 반환값('GK'/'DF'/'MF'/'FW')."""
    if pos_group and entry["pos_cat"]:
        return INJURY_POSITION_MULT.get(entry["pos_cat"], {}).get(pos_group, 1.0)
    return 1.0


def get_severity_multiplier(entry: dict, injury_load: float = None) -> float:
    """injury_load가 높을수록 심각/매우심각 쪽으로 분포를 이동시키는 배율
    (INJURY_LOAD_SEVERITY_CURVE, 등급별 연속 보정)."""
    if injury_load is not None:
        curve = INJURY_LOAD_SEVERITY_CURVE.get(entry["tier"])
        if curve:
            return _lerp_curve(curve, injury_load)
    return 1.0


def get_recurrence_multiplier(entry: dict, pos_group: str = None,
                               activity_type: str = None, training_type: str = None,
                               vulnerable_body_part: str = None) -> float:
    """[2026-08 구현, GPT 확정 — 부상 시스템 확장 5단계: 재발]
    vulnerable_body_part(예: 'l_knee', 재발 취약기가 활성화된 부위)가 주어지고
    이 entry의 부위(좌우 접두사 뗀 기준 — 재발 판정은 부위 단위, 좌우는
    _apply_injury에서 별도로 그 방향에 살짝 더 치우치게 뽑음)가 같으면,
    activity_type/training_type에 따라 가중치를 올린다. "부상 발생 확률"이
    아니라 "발생했을 때 하필 그 부위일 확률"만 올리는 것 — 일반 훈련은
    보정 없음(×1.0 그대로), 고강도 훈련·경기만 취약 부위 가중치를 올린다."""
    if not vulnerable_body_part:
        return 1.0
    parts = vulnerable_body_part.split("_", 1)
    base_vuln = parts[1] if len(parts) == 2 and parts[0] in ("l", "r") else vulnerable_body_part
    if entry["body_part"] != base_vuln:
        return 1.0
    if activity_type == "match":
        return INJURY_RECURRENCE_MULT.get("경기", 1.0)
    if training_type == "고강도":
        return INJURY_RECURRENCE_MULT.get("고강도", 1.0)
    return INJURY_RECURRENCE_MULT.get("기본", 1.0)


# [2026-08 신설, GPT 확정] 재발 취약기 중 부위 가중치 배율. "일반 훈련은
# 재발 보정 없음"이 곧 ×1.0이라는 뜻 — 고강도/경기만 명시적으로 올린다.
INJURY_RECURRENCE_MULT = {
    "기본": 1.0,   # 중강도/저강도/강점/약점훈련 등 — 보정 없음
    "고강도": 1.4,
    "경기": 1.9,
}


def get_training_injury_multiplier(entry: dict, activity_type: str = None,
                                    training_type: str = None) -> float:
    """[2026-08 신설, 자리만 확보 — GPT 권고] 나중에 훈련 종류가 세분화되면
    (예: 스프린트→햄스트링/종아리, 점프→무릎/발목, GK반사훈련→손/손목/어깨
    같은 방향) 여기서 activity_type("training"/"match")과 training_type
    (구체 훈련 종류)에 따라 부상 종류별 가중치를 보정할 자리. 지금은 훈련
    종류 자체가 세분화되지 않았고 그 배율을 미리 정하면 나중에 훈련
    시스템이 바뀔 때 다시 갈아엎어야 하므로, 인터페이스만 만들고 항상
    1.0을 반환한다."""
    return 1.0


def get_injury_weight(entry: dict, position: str = None, injury_load: float = None,
                       activity_type: str = None, training_type: str = None,
                       vulnerable_body_part: str = None) -> float:
    """부상 종류 하나(entry)의 최종 추첨 가중치 = 기본가중치 × 각 보정의
    곱. 보정을 여기 한 곳에 모아두면 새 보정(재발, 훈련종류별 등)이
    추가돼도 pick_injury() 자체는 안 건드려도 된다."""
    pos_group = get_injury_pos_group(position) if position else None
    w = entry["weight"]
    w *= get_position_multiplier(entry, pos_group)
    w *= get_severity_multiplier(entry, injury_load)
    w *= get_recurrence_multiplier(entry, pos_group, activity_type, training_type,
                                    vulnerable_body_part)
    w *= get_training_injury_multiplier(entry, activity_type, training_type)
    return w


def pick_injury(position: str = None, injury_load: float = None,
                 activity_type: str = None, training_type: str = None,
                 vulnerable_body_part: str = None):
    """INJURY_POOL에서 가중치 기반으로 부상 하나를 뽑는다. 실제 가중치
    계산은 get_injury_weight()에 위임(보정 항목이 늘어나도 이 함수는
    안 바뀜). vulnerable_body_part가 주어지면(재발 취약기 활성 중) 그
    부위 계열 항목의 가중치가 activity_type/training_type에 따라 올라간다
    (get_recurrence_multiplier — 재발 시스템, 2026-08 구현).
    반환: INJURY_POOL의 항목 dict 하나(그대로 복사하지 않고 참조 반환하므로
    호출부에서 내용을 변경하지 말 것)."""
    weights = [get_injury_weight(entry, position, injury_load, activity_type,
                                  training_type, vulnerable_body_part)
               for entry in INJURY_POOL]
    return random.choices(INJURY_POOL, weights=weights, k=1)[0]

# 성격
PERSONALITY_EFFECTS = {
    "성실함":   {"train_eff": 1.20},
    "게으름":   {"train_eff": 0.80},
    "냉철함":   {"stress_mult": 0.90},
    "긍정적":   {"happy_gain_mult": 1.15},
    "소심함":   {"big_match_rating": -0.3},
    "승부욕":   {"losing_rating": +0.3},
    "리더십":   {"team_win_bonus": 0.03},
    # [2026-08 옐로카드 시스템 도입 시, 신민용+GPT 협의] 원래 폭력적
    # 성격은 스트레이트 레드 확률(1.2%)에만 +5%p를 얹었는데, 옐로카드를
    # 도입하며 "폭력적 성향이 옐로카드를 통해서도 드러나야 한다"는 방향
    # 으로 yellow_card_chance(+3%p)를 추가했다.
    # [2026-08 재조정, 신민용 밸런스 요청: "폭력적인 경우엔 레드를 2~3장
    # 받을 정도로 눈에 띄어야 한다"] yellow_card_chance만으로는 시즌
    # 기대 레드카드가 0.6~0.7장까지 떨어져 성격 효과가 잘 안 느껴졌다 —
    # 스트레이트 레드에도 다시 보정을 얹는다(예전 +5%p보다 낮은 +4%p로
    # 완화). 시즌 44경기 기준 기대치: 스트레이트 레드(1.2%+4%=5.2%/경기)
    # 약 2.3장 + 2차옐로 경유 약 0.16장 ≈ 시즌 합계 2.5장 근처(TUNE LATER,
    # 실제 리그별 경기 수 14~58경기 편차가 있어 몬테카를로 재검증 필요).
    "폭력적":   {"yellow_card_chance": 0.03, "red_card_chance": 0.04},
    "완벽주의": {"high_train_bonus": 1.10, "low_train_penalty": 0.90},
    "멘탈갑":   {"slump_chance_mult": 0.70},
    "겁쟁이":   {"cup_rating": -0.5},
    # 성격 천재: 멘탈 스탯 성장 + 자연 성장 보너스 (재능이 '머리/정신'에서 옴)
    "천재":     {"natural_growth_bonus": 0.20, "mental_growth_mult": 1.25},
    # 멘탈 계열
    "강철멘탈": {"no_slump": True},                          # 슬럼프 면역
    "유리멘탈": {"slump_threshold_reduce": 20,
                 "slump_chance_add": 0.30},                  # 40 이상부터 발동, 60+ 확률+30%
    "훈련광":   {"train_eff": 1.20, "stress_mult": 1.10},    # 훈련효율+20%, 스트레스도 10% 더 쌓임
    # [2026-09 신설, 신민용 확정] 홈보이: 홈경기 레이팅 보너스 / 원정경기
    # 페널티 — game_engine._player_perf 최종 평점 계산부(승부욕
    # losing_rating과 같은 지점)에서 is_home 여부로 분기 적용.
    "홈보이":   {"home_rating": 0.35, "away_rating": -0.25},
    # 승부사: 중요경기(is_big_match)에서만 슈팅 시도↑ 대신 정확도(gprob)↓
    # 하이리스크·하이리턴 — game_engine._player_perf의 gprob/shots 계산부.
    "승부사":   {"clutch_shot_mult": 1.25, "clutch_goal_mult": 0.85},
    # 은둔형: 인기도 상승 속도 느림(popularity_gain_mult, _calc_pop에서
    # 골/도움 가산분에만 적용) + 이적 요청 시 감독관계 하락폭이 더 작음
    # ("잡음 없이 조용히" — request_transfer는 플레이어 직접 행동이라
    # '확률'을 낮출 대상이 없어, 대신 이적 요청이 조용히·저마찰로
    # 처리되는 쪽으로 구현했다. transfer_rel_penalty_mult).
    "은둔형":   {"popularity_gain_mult": 0.70, "transfer_rel_penalty_mult": 0.5},
    # [2026-11-21 신설, 신민용 요청] 페어플레이어: 옐로카드·레드카드를 절대 받지 않는다(모든 대회·국가대표 공통).
    # 체인 엔진은 내 파울의 카드 확률을 0으로(game_engine._chain_me_spec → tactical_engine → chain_engine.foul),
    # 예전 경로는 _roll_red_card/_roll_yellow_card가 항상 False(난수는 똑같이 한 번 뽑아 흐름을 유지).
    "페어플레이어": {"no_cards": True},
}
PERSONALITIES = list(PERSONALITY_EFFECTS.keys())

# ════════════════════════════════════════════════════════════════
# 신체 특징 (physical trait) — 성격과 별개. 선수는 특징 1개를 가진다.
#   '부상체질/강철체질'처럼 체질·신체 계열은 성격이 아니라 여기로 분리.
#   '무난함'은 특별한 특징이 없는 평범한 신체(가중치 높음).
# ════════════════════════════════════════════════════════════════
PHYSICAL_TRAIT_EFFECTS = {
    "무난함":     {},                                         # 특징 없음(평범)
    # [2026-08 재설계, 신민용 확정: "훈련에서 확률적으로 부상을 입히는
    # 기능은 없애고, 신체 부담(injury_load) 시스템으로 대체"] 예전엔
    # injury_add(부상 확률 직접 가산)로 매 훈련 세션마다 별도 룰렛을
    # 돌렸다 — 이제 부상은 injury_load가 100에 도달했을 때만 발생하므로
    # (game_engine._process_training 참고), 부상체질은 "그 100에 더 빨리
    # 도달하도록" injury_load가 쌓이는 속도 자체를 배로 만드는 방식으로
    # 바뀐다. 강철체질은 injury_immune 플래그로 "부담이 100이어도 부상
    # 자체가 아예 발생하지 않는" 완전 면역을 명시적으로 표현한다(예전엔
    # injury_add=-1.0이라는 별도 문서화 안 된 센티널 값으로 면역을
    # 표현했었음).
    "부상체질":   {"injury_load_mult": 1.5},                    # 신체 부담 누적 속도 ×1.5
    "강철체질":   {"injury_immune": True, "stamina_train": 1.15}, # 부상 완전 면역 + 체력훈련+15%
    "지구력형":   {"stress_mult": 0.85},                      # 스트레스 덜 쌓임(체력 좋음)
    "스피드스타": {"phys_growth_mult": 1.20, "phys_stat": "speed"},  # 스피드 성장↑
    "피지컬몬스터":{"phys_growth_mult": 1.15},                 # 신체 스탯 전반 성장↑
    # 신체 천재: 초반 신체 스탯이 높게 생성 + 신체 성장 보너스
    "신체천재":   {"phys_start_bonus": +8, "phys_growth_mult": 1.20},
    # [2026-09 신설, 신민용 확정: "올라운더" — ST sub_role에 이미 같은
    # 이름이 있어 "다재다능"으로 명명] 포지션 미스매치 페널티
    # (POSITION_MISMATCH_PENALTY) 완전 면역 — game_engine.calc_positional_ovr
    # 에서 이 플래그가 있으면 미스매치 차감을 0으로 만든다. 효과가 강해
    # 무난함보다도 희귀하게(가중치 최저).
    "다재다능":   {"mismatch_immune": True},
    # 동안/노화저항: 30대 이후(new_age>=29) 연간 OVR 낙폭(annual_drop)을
    # 완화 — game_engine 시즌 종료 나이 처리부.
    "동안":       {"aging_decline_mult": 0.6},
    # 회복력: 부상 복귀 기간(일수) 단축 — game_engine._apply_injury.
    "회복력":     {"injury_recovery_mult": 0.7},
}
PHYSICAL_TRAITS = list(PHYSICAL_TRAIT_EFFECTS.keys())
# 등장 가중치: 무난함이 흔하고, 천재/몬스터는 희귀
# [2026-09 확장] 다재다능/동안/회복력 3종 추가 — 다재다능은 미스매치
# 페널티를 완전히 없애는 강한 효과라 가장 희귀하게(6), 동안/회복력은
# 기존 특징들과 비슷한 빈도(10)로.
PHYSICAL_TRAIT_WEIGHTS = [34, 12, 8, 14, 12, 10, 10, 6, 10, 10]

# ──────────────────────────────────────────────────────────────
# [신체 아키타입] 체형 유형. PHYSICAL_TRAIT(부상/성장 특성)와는 별개의 축.
#   - 선수의 키/체중을 결정하고, 일부 스탯을 ±로 보정한다(현실적 ±5~8).
#   - 포지션이 어떤 타입이 나올지 '확률을 기울이되' 고정하진 않는다.
#     → 윙어인데 포켓로켓(메시형)이 나오거나, 작은데 종결자 체급(트라오레)도
#       드물게 가능. 현실의 다양성을 재현.
#
# 스탯 보정(stat_bias)은 '시작 스탯 + 잠재(max) 양쪽'에 더해진다.
#   양수 = 그 스탯이 또래보다 높게 시작/성장, 음수 = 낮게.
#   몸싸움 계열(strength/heading/jump)은 크게, 부차 스탯은 작게 둬서
#   "키 작으면 몸싸움 밀린다"가 분명히 체감되되 개성은 유지되게 한다.
# ──────────────────────────────────────────────────────────────
BODY_TYPES = {
    "하드웨어 종결자형": {
        "desc": "압도적 체격으로 육체적으로 제압. 포스트플레이·제공권.",
        "height": (186, 196),
        "weight": (84, 100),
        "stat_bias": {
            "strength": +8, "heading": +7, "jump": +6,
            "speed": -5, "dribbling": -5, "stamina": -2,
        },
    },
    "음속 지배자형": {
        "desc": "폭발적인 속도로 측면을 파괴. 치고 달리기·역습.",
        "height": (172, 186),
        "weight": (66, 76),
        "stat_bias": {
            "speed": +8, "stamina": +4, "dribbling": +3,
            "strength": -5, "heading": -4, "jump": -2,
        },
    },
    "포켓 로켓형": {
        "desc": "작지만 단단하고 민첩. 좁은 공간 탈압박·방향전환.",
        "height": (165, 175),
        "weight": (63, 73),
        "stat_bias": {
            "dribbling": +8, "speed": +4, "setpiece": +2,
            "strength": -6, "heading": -7, "jump": -5,
        },
    },
    "인간 발전기형": {
        "desc": "공수 양면 활동량과 밸런스. 육각형 미드필더.",
        "height": (175, 185),
        "weight": (70, 80),
        "stat_bias": {
            "stamina": +7, "passing": +3, "tackling": +2,
            "confidence": +1,   # 큰 약점 없이 골고루(보정폭 작게)
        },
    },
}
BODY_TYPE_NAMES = list(BODY_TYPES.keys())

# 포지션별 아키타입 등장 확률(가중치). 합이 100이 아니어도 됨(상대 비율).
#   정석 타입에 무게를 싣되, 다른 타입도 0이 아니게 둬서 이질적 선수를 허용한다.
#   순서: [종결자, 음속, 포켓로켓, 발전기]
BODY_TYPE_WEIGHTS_BY_POS = {
    "GK":  [55, 10,  5, 30],   # 키 큰 편
    "CB":  [60, 10,  3, 27],   # 종결자 다수
    "LB":  [10, 55, 20, 15],   # 측면=음속
    "RB":  [10, 55, 20, 15],
    "CDM": [30, 10, 10, 50],   # 발전기 다수
    "CM":  [12, 13, 20, 55],   # 발전기 중심
    "CAM": [ 6, 14, 50, 30],   # 포켓로켓(창의형) 많음
    "LW":  [ 8, 52, 30, 10],   # 음속/포켓로켓
    "RW":  [ 8, 52, 30, 10],
    "CF":  [40, 18, 17, 25],   # 타깃맨~섀도우 다양
    "ST":  [48, 22, 12, 18],   # 종결자(타깃맨) 우세하되 발빠른 9번도
}

# 에이전트
# [2026-08 재설계, 신민용 확정: "에이전트 기본 상태를 '없음'으로 하고,
# F급도 이제 실제로 돈 주고 사는 등급으로 만들자 — F는 E 수준으로,
# E는 D 수준으로... 한 단계씩 밀어올리고, S는 그 위에 10억 단위로 새로
# 얹는다"] 예전엔 F가 사실상 "에이전트 없음"의 대역이었다(수수료 0%,
# 계약금 0, 기본 상태) — 이제 그 역할은 AGENT_NONE("없음")으로 완전히
# 분리하고, F부터는 전부 실제로 계약금을 내고 사는 등급이 된다. 사다리
# 전체가 한 칸씩 밀린 것뿐이라(F←old E, E←old D, D←old C, C←old B,
# B←old A, A←old S), 기존에 이미 튜닝돼 있던 등급 간 격차 자체는 그대로
# 유지된다. S만 기존 최상단(old S) 위에 새 값으로 얹는다.
AGENT_NONE = "없음"
AGENT_GRADES = ["F","E","D","C","B","A","S"]
AGENT_FEE_RATE = {
    "없음": 0.00,  # old F
    "F": 0.03,     # old E
    "E": 0.06,     # old D
    "D": 0.10,     # old C
    "C": 0.15,     # old B
    "B": 0.20,     # old A
    "A": 0.28,     # old S
    "S": 0.35,     # 신설 — 기존 최상단(28%)보다 한 단계 더 위
}
AGENT_UPPER_LEAGUE_BONUS = {
    "없음": 0,  # old F
    "F": 1,     # old E
    "E": 1,     # old D
    "D": 2,     # old C
    "C": 2,     # old B
    "B": 3,     # old A
    "A": 3,     # old S
    "S": 4,     # 신설
}

# 포지션
POSITIONS = ["GK","CB","LB","RB","CDM","CM","CAM","LW","RW","CF","ST"]

# 포지션 그룹: 커리어/은퇴 지표를 포지션 성격에 맞게 보여주기 위한 분류.
#   - GK: 선방/실점/선방률/무실점이 핵심 (골·어시 무의미)
#   - 수비수(DEF): 무실점·실점·평점이 핵심, 골·어시는 보조
#   - 그 외(미드/공격): 골·어시·평점이 핵심
GK_POSITIONS  = ["GK"]
DEF_POSITIONS = ["CB", "LB", "RB", "CDM"]   # 중앙·측면 수비 + 수비형 미드
ATK_POSITIONS = ["CM", "CAM", "LW", "RW", "CF", "ST"]

def position_group(pos):
    """포지션 → 'GK' / 'DEF' / 'ATK' 그룹 반환."""
    if pos in GK_POSITIONS:
        return "GK"
    if pos in DEF_POSITIONS:
        return "DEF"
    return "ATK"

# 세부역할
SUB_ROLES = {
    # [2026-07 세분화] 포지션당 2개 → 3개로 확장. 새로 추가한 역할은
    # game_engine._SUB_ROLE_MATCH_MOD에도 대응 가중치를 같이 넣어야
    # 실제 경기에 반영된다(기존 2개는 이미 매치 반영이 검증됨).
    "GK":  ["스위퍼킵퍼","전통형","세이브전문형"],
    "CB":  ["볼플레잉","수비형","리베로"],
    "LB":  ["공격형","수비형","윙백"],
    "RB":  ["공격형","수비형","윙백"],
    "CDM": ["홀딩","박스투박스","딥라잉플레이메이커"],
    "CM":  ["박스투박스","플레이메이커","워크호스"],
    "CAM": ["섀도우","클래식","세컨드스트라이커"],
    "LW":  ["인버티드","클래식윙어","폴스윙어"],
    "RW":  ["인버티드","클래식윙어","폴스윙어"],
    "CF":  ["딥라잉","타깃형","폴스나인"],
    "ST":  ["포처","타깃형","올라운더"],
}

# 집중훈련 가능 스탯 (포지션별)
FOCUS_TRAIN_STATS = {
    "GK":  ["stamina","jump","positioning"],
    "CB":  ["tackling","heading","jump","stamina","positioning"],
    "LB":  ["tackling","speed","passing","stamina","positioning"],
    "RB":  ["tackling","speed","passing","stamina","positioning"],
    "CDM": ["tackling","passing","positioning","stamina"],
    "CM":  ["passing","dribbling","positioning","stamina","shooting"],
    "CAM": ["passing","dribbling","shooting","positioning","setpiece"],
    "LW":  ["dribbling","speed","shooting","passing","positioning"],
    "RW":  ["dribbling","speed","shooting","passing","positioning"],
    "CF":  ["shooting","heading","dribbling","positioning","passing"],
    "ST":  ["shooting","heading","jump","speed","positioning"],
}

# 포지션별 핵심(우선순위 높은) 기술 스탯 — 훈련 시 tech_pool에서 이 스탯 먼저 선택
PRIORITY_TECH_STATS = {
    "GK":  [],
    "CB":  ["tackling","heading"],
    "LB":  ["tackling","passing"],
    "RB":  ["tackling","passing"],
    "CDM": ["tackling","passing"],
    "CM":  ["passing","dribbling"],
    "CAM": ["passing","dribbling","shooting"],
    "LW":  ["dribbling","shooting"],
    "RW":  ["dribbling","shooting"],
    "CF":  ["shooting","heading"],
    "ST":  ["shooting","heading"],
}

ALL_STATS = [
    "stamina","speed","jump","strength","shooting","passing","dribbling",
    "tackling","heading","positioning","setpiece",
    "mental","confidence","leadership","concentration"
]

# 훈련으로 오르는 스탯 분류
PHYSICAL_STATS  = ["stamina","speed","jump","strength"]
TECHNICAL_STATS = ["shooting","passing","dribbling","tackling","heading","positioning","setpiece"]
MENTAL_STATS    = ["mental","confidence","leadership","concentration"]

STAT_KO = {
    "stamina":"체력","speed":"스피드","jump":"점프력","strength":"몸싸움",
    "shooting":"슈팅","passing":"패스","dribbling":"드리블",
    "tackling":"태클","heading":"헤딩","positioning":"포지셔닝",
    "setpiece":"세트피스","mental":"멘탈","confidence":"자신감",
    "leadership":"리더십","concentration":"집중력"
}
STAT_EN = {
    "stamina":"Stamina","speed":"Speed","jump":"Jump","strength":"Strength",
    "shooting":"Shooting","passing":"Passing","dribbling":"Dribbling",
    "tackling":"Tackling","heading":"Heading","positioning":"Positioning",
    "setpiece":"Set Piece","mental":"Mental","confidence":"Confidence",
    "leadership":"Leadership","concentration":"Concentration"
}

# [2026-08 대개편, 신민용 확정: "포메이션 7개 → 20개, 전술적 다양성 확보"]
# 기존 7개에서 20개로 확장. LAM/RAM을 새 "실제 포지션"으로 만들지 않고
# 기존 CAM 슬롯을 두 번 쓰는 방식으로 통일했다(POSITION_COMPAT에 새
# 항목을 안 만들어도 됨 — LM/RM/LWB/RWB처럼 이미 있는 "포메이션 전용
# 슬롯, 실제 선수 배치는 호환 리스트로 해결" 패턴을 그대로 재사용).
# "-ATT"(공격형) 접미사는 기존 프로젝트의 영문 suffix 스타일에 맞춘
# 표기(신민용 확정) — 문자열 비교/DB/정렬에서 한글 접미사보다 안전하다.
FORMATION_SLOTS = {
    # ── 4백 (9) ──
    "4-4-2":     ["GK","CB","CB","LB","RB","LM","CM","CM","RM","ST","ST"],
    "4-4-1-1":   ["GK","CB","CB","LB","RB","LM","CM","CM","RM","CAM","ST"],
    "4-3-3":     ["GK","CB","CB","LB","RB","CDM","CM","CM","LW","RW","ST"],
    "4-3-3-ATT": ["GK","CB","CB","LB","RB","CM","CM","CAM","LW","RW","ST"],
    "4-1-4-1":   ["GK","CB","CB","LB","RB","CDM","LM","CM","CM","RM","ST"],
    "4-2-3-1":   ["GK","CB","CB","LB","RB","CDM","CDM","LW","CAM","RW","ST"],
    "4-2-2-2":   ["GK","CB","CB","LB","RB","CDM","CDM","CAM","CAM","ST","ST"],
    "4-3-1-2":   ["GK","CB","CB","LB","RB","CDM","CM","CM","CAM","ST","ST"],
    "4-3-2-1":   ["GK","CB","CB","LB","RB","CDM","CM","CM","CAM","CAM","ST"],

    # ── 3백 (5) ──
    "3-4-3":     ["GK","CB","CB","CB","LM","CM","CM","RM","LW","RW","ST"],
    "3-4-2-1":   ["GK","CB","CB","CB","LM","CM","CM","RM","CAM","CAM","ST"],
    "3-4-1-2":   ["GK","CB","CB","CB","LM","CM","CM","RM","CAM","ST","ST"],
    "3-5-2":     ["GK","CB","CB","CB","LWB","CDM","CM","CM","RWB","ST","ST"],
    "3-5-1-1":   ["GK","CB","CB","CB","LWB","CM","CM","CM","RWB","CAM","ST"],

    # ── 5백 (3) ──
    "5-3-2":     ["GK","CB","CB","CB","LWB","RWB","CM","CM","CM","ST","ST"],
    "5-4-1":     ["GK","CB","CB","CB","LWB","RWB","LM","CM","CM","RM","ST"],
    "5-2-3":     ["GK","CB","CB","CB","LWB","RWB","CDM","CDM","LW","RW","ST"],

    # ── 변형 (3) ──
    "4-2-4":      ["GK","CB","CB","LB","RB","CM","CM","LW","RW","ST","ST"],
    "4-1-2-1-2":  ["GK","CB","CB","LB","RB","CDM","LM","RM","CAM","ST","ST"],
    "4-5-1":      ["GK","CB","CB","LB","RB","LM","CM","CDM","CM","RM","ST"],
}

# [2026-11-24 신설, 신민용 확정 — 3-3-2-2 두 변형 추가, 검증용 스위치]
#   중앙형 "3-3-2-2"    : CB3 / CM3 / CAM2 / ST2 — 측면 자원 없이 중앙 집중
#   윙백형 "3-3-2-2-WB" : CB3 / LWB·CM·RWB / CAM2 / ST2 — 윙백이 폭 담당
#   이름 숫자 = 화면 줄 구성([3,3,2,2]), CB 3명이라 감독 계열은 자동으로 3백.
#   켜면 아래 다섯 표(슬롯·공격 성향·빌드업·압박·올림픽 18명)에 두 항목이 맨 뒤에 붙는다 —
#   월드 생성 가중 추첨·재추첨 후보·편성 가능 판정·장부 목표표는 전부 FORMATION_SLOTS를
#   읽어 자동으로 따라온다. 선택을 유도하는 별도 가중치는 없다(다른 포메이션과 같은 식으로
#   추첨·평가되고, 선수가 없어 편성이 안 되면 A(FORMATION_REEVAL_FORMABLE)가 후보에서 뺀다).
#   끄면 두 항목이 아예 없다 — 지금 채택본(A+B+C+D)과 완전히 같다.
FORMATION_3322 = True
# [2026-11-24 신민용 확정 (가)] 월드 생성에서 빼는 포메이션 — 이 목록의 포메이션은 월드 생성 추첨(일반 팀·군 팀)과
#   월드클래스 포지션 보정 계수(database._star_formation_calibration) 계산에 들어가지 않고, 시즌 전환 재추첨으로만
#   등장한다. 기존 포메이션의 추첨 가중치·보정 계수는 그대로(켬 상태에서도 시작 월드가 채택본과 같다).
#   이유: 새 게임은 포메이션을 다시 뽑지 않고 team_formation_seed에서 되돌리므로 생성 추첨에 넣어도 기존 DB에선
#   0팀인데, 보정 계수만 "있다"고 가정해 월드클래스 포지션 비율이 확정표에서 벗어났다(CAM 15.0→13.5% 추정).
FORMATION_WORLDGEN_EXCLUDE = ()
if FORMATION_3322:
    FORMATION_SLOTS["3-3-2-2"] = ["GK","CB","CB","CB","CM","CM","CM","CAM","CAM","ST","ST"]
    FORMATION_SLOTS["3-3-2-2-WB"] = ["GK","CB","CB","CB","LWB","CM","RWB","CAM","CAM","ST","ST"]
    FORMATION_WORLDGEN_EXCLUDE = ("3-3-2-2", "3-3-2-2-WB")

# [2026-11-24 신설, 신민용 확정 — 4-2-2-2 측면형 추가, 검증용 스위치]
#   "4-2-2-2-W" : CB2·LB·RB / CDM2 / LM·RM / ST2 — 기존 4-2-2-2(중앙형, CAM2)의 CAM 둘을 측면 MF로 바꾼 모양.
#   더블 볼란치가 받치고 LM·RM이 폭, 투톱. 이름 숫자 = 화면 줄 [4,2,2,2], CB 2명이라 감독 계열은 4백.
#   3-3-2-2와 같은 방식 — 다섯 표 맨 뒤에 붙고, 월드 생성 추첨·월드클래스 보정 계수에서는 빼서(아래 목록) 재추첨으로만
#   등장한다(시작 월드는 기존과 같다). 선택을 유도하는 가중치 없음, 편성 불가면 A가 후보에서 뺀다.
#   측면 자원이 있으므로 장부 대안 B(무윙 투톱 FW 감축) 대상 아님. 끄면 항목이 아예 없다 — 3-3-2-2 채택본과 완전히 같다.
FORMATION_4222W = True
if FORMATION_4222W:
    FORMATION_SLOTS["4-2-2-2-W"] = ["GK","CB","CB","LB","RB","CDM","CDM","LM","RM","ST","ST"]
    FORMATION_WORLDGEN_EXCLUDE = FORMATION_WORLDGEN_EXCLUDE + ("4-2-2-2-W",)

# ── 포메이션 스타일 보정치 ───────────────────────────────────
# 경기 시뮬(_match_win_probs/diff 계산)에 더해지는 소폭 팀 전력 보정.
#   공격적 포메이션(공격수多)은 +, 수비적 포메이션(CB/수비형MF多)은 -.
#   전력차(OVR)를 뒤집을 정도가 아니라 "같은 실력이면 스타일 차이로
#   승부가 살짝 갈릴 수 있다" 수준의 미세 조정 — [2026-08 재확인, 신민용
#   확정] 20개로 늘려도 상한은 그대로 ±1.5 유지(club_strength/prestige
#   보정 재조정 때 정한 "포메이션 하나로 경기 결과가 지나치게 안 흔들려야
#   한다"는 원칙과 동일하게 적용).
FORMATION_STYLE = {
    "4-4-2":      0.0,   # 기준(중립)
    "4-4-1-1":   -0.2,   # 살짝 수비적 (스트라이커 1 + CAM)
    "4-3-3":     +1.0,   # 공격적 (윙어 2 + 스트라이커)
    "4-3-3-ATT": +1.5,   # 최대 공격형 (수비형MF 없이 CM+CM+CAM)
    "4-1-4-1":   -1.0,   # 수비적 (단일 CDM 앵커)
    "4-2-3-1":   +0.3,   # 균형에 가까운 약공격
    "4-2-2-2":   +0.5,   # 더블 볼란치가 지켜주는 공격형
    "4-3-1-2":   +0.4,   # 중앙 집중 공격형
    "4-3-2-1":   +0.6,   # 중앙 공격 자원 多
    "3-4-3":     +1.5,   # 매우 공격적 (스리백 리스크 감수)
    "3-4-2-1":   +1.0,   # 스리백 + 공격 자원 多
    "3-4-1-2":   +0.8,   # 스리백 + 중앙 공격
    "3-5-2":     -0.5,   # 미드필드 장악형, 약간 수비적
    "3-5-1-1":   -0.3,   # 미드필드 두꺼움, 약한 공격
    "5-3-2":     -1.5,   # 수비적 (스리백+수비형)
    "5-4-1":     -1.5,   # 최대 수비형 (5백 + 스트라이커 1)
    "5-2-3":     -0.8,   # 5백이지만 전방 3 — 수비 우선 하이브리드
    "4-2-4":     +1.5,   # 매우 공격적 (공격수 4)
    "4-1-2-1-2": +0.2,   # 좁은 다이아몬드형, 약공격
    "4-5-1":     -1.2,   # 미드필드 두껍고 최전방 1명, 수비적
}
if FORMATION_3322:
    FORMATION_STYLE["3-3-2-2"] = +1.0      # 측면 없이 중앙 공격 4명(CAM2+ST2) — 3-4-2-1과 같은 급
    FORMATION_STYLE["3-3-2-2-WB"] = +0.6   # 윙백이 폭 담당 — 3-5-2(-0.5)보다 공격적, 중앙형보다 덜
if FORMATION_4222W:
    FORMATION_STYLE["4-2-2-2-W"] = +0.2    # 4-4-2(0.0)와 4-2-2-2(+0.5) 사이 — 더블 볼란치 + 측면 공격

# [2026-08 신설, 신민용 확정: "포메이션 경기 보정은 두 축으로 분리"]
#   FORMATION_STYLE(위, 정적 성향, ±1.5) + SQUAD_FORMATION_FIT(스쿼드가
#   실제로 이 포메이션에 얼마나 맞는지, ±1.0) = 최대 ±2.5. club_strength
#   때와 같은 원칙 — "선택으로 손해/이득을 볼 수는 있지만, 그 자체가
#   실력차를 뒤집을 만큼 크면 안 된다." 계산은 formation_logic.py의
#   formation_fit_bonus() 참고 (POSITION_MISMATCH_PENALTY 기반).
SQUAD_FORMATION_FIT_MAX = 1.0

# [⑦ 2026-10 신설, 신민용 확정] AI 경기 전력을 "포메이션 슬롯 최적 배치 선발 11명의
# 유효 OVR 평균"으로 바꾸는 스위치(team_plan.py ⑦ 주석).
#   True : 전력 = 선발 11명 유효 OVR(포지션 미스매치·주발 반영) + 클럽 강도 + 명문 보너스.
#          FORMATION_STYLE(±1.5)과 SQUAD_FORMATION_FIT(±1.0)은 전력에서 빠진다(둘 다
#          포메이션 선택 점수에는 그대로 쓴다 — 미스매치는 이미 선발 11명 안에 들어 있어
#          적합도 보정을 또 더하면 중복). 내 경기(전술엔진)도 같은 최적 배치 11명.
#          적용: 리그·국내컵·하부컵·국내 슈퍼컵·승강PO 등 _team_avg_ovr를 쓰는 AI 경기 +
#          시즌 시작 전력 기록. 제외: 챔스/유로파/컨퍼런스(참가 시 스쿼드 평균 공식),
#          대표팀, 내 선수 벤치·캐리 판정(예전 OVR 상위 11명 그대로).
#   False: 예전과 비트 단위 동일(OVR 상위 11명 + FORMATION_STYLE + 스쿼드 적합도).
# [2026-10 채택] 새 게임 10시즌 × 2시드(12345·777) 기준선 대비 사전 기준 4개 전부 통과 —
#   1부 순위↔OVR 상위11 상관 0.4913→0.4912, 리그 득점 −0.07%, 5점+ 약팀 승 ×1.023,
#   명문 우승 +1.6%p · OVR 상위6 강등 1192→1161. 공격형 포메이션(+1.0 이상) 승점 잔차
#   +0.074→+0.017, 수비형(−1.0 이하) −0.087→−0.008(경기당) — 이름만으로 얻던 이득 소멸.
#   재현: tools/plan_strength_longrun.py + tools/plan_strength_report.py
PLAN_STRENGTH_ENABLED = True
# [⑦-c 2026-10 신설, 신민용 확정 A안 — 채택] 클럽 시즌 주전 기록(팀 시즌 포메이션·
# 선수 시즌 포지션·역할의 "주전")과 포메이션 화면의 선발 11명을 경기 전력과 같은 최적 배치
# (team_plan.optimal_lineup — 나이 없음)로 통일한다. 문제: 같은 세이브 11,415팀에서 경기 전력
# 선발과 시즌 기록 선발이 89% 팀에서 달랐다(팀당 1.6명, 대부분 기록 쪽 나이 보정 때문).
# 나이 선호는 기록·화면에 따로 두지 않고 나중에 관리 성향(감독별)으로 넣는다. 주전 안의 "핵심"과
# 주전 밖 티어(로테이션/대기/유망주/전력외) 순서는 예전 그대로(나이 보정 포함). 대표팀 경로·
# 교체 명단 순서·내 선수 출전 판정은 대상이 아니다. False = 예전과 비트 단위로 같다(1시즌 짝 실행 101개 표 동일).
# [2026-10 채택] 10시즌 × 2시드(12345·777, 감독 시장 ② walk·DOMPREF 켬 기준선 대비, 두 시드 합산) 사전 기준
# 9개 전부 통과: P1 기록 선발 = 경기 전력 선발(5·10년차 저장본 4개 × 11,415팀 100%) · 30세 이상 은퇴자 평균
# 33.73 → 33.74세 · 마지막 해 현역 36+ 28,943 → 31,158(+7.7%, ≤ +10%) · 발롱도르 30인 평균 28.19 → 28.41세,
# 32+ 14.3 → 15.3% · 대표팀 본선 명단 28.55 → 28.58세, 32+ 23.6 → 24.0% · 이적 리그내 +0.5% · 국내 타부수 −0.5% ·
# 국제 이동 −0.6% · 상위리그 발탁 +0.4% · 완전 이적 −1.7%.
# [관찰 — 의도된 직접 효과] 주전+핵심 비율 35+ 42.8 → 58.9% · 32~34 55.7 → 59.1% · ≤21 19.9 → 23.3% ·
# 22~31 56.5 → 52.5%, 35+ 시즌 평균 출전 18.4 → 20.5경기. 노장 현역 유지가 늘었다(36+ +7.7%) — 나이 선호는
# 관리 성향(감독별) 단계에서 다룬다.
LINEUP_UNIFY_ENABLED = True
# 위 보너스를 만들 때 기준으로 삼는 "평균적인" 미스매치 정도(0~0.15,
# POSITION_MISMATCH_PENALTY 최댓값 기준) — 이보다 적게 어긋나면 +, 많이
# 어긋나면 -. SPAN은 그 기준에서 얼마나 벗어나야 ±MAX에 도달하는지의 폭.
SQUAD_FORMATION_FIT_BASELINE_PENALTY = 0.06
SQUAD_FORMATION_FIT_PENALTY_SPAN = 0.09

# [2026-08 신설, 신민용 확정: "팀 전술 성향 5단계, 완전 균등 랜덤은 안
# 된다 — 대부분은 균형~공격/수비 사이, 극단은 소수"] 팀 생성 시 1회
# 가중 랜덤 배정 후 teams.tactic_tendency에 영구 저장(감독 시스템이 따로
# 생기기 전까지는 시즌마다 안 바뀜 — club_ambition과 달리 이건 "장기
# 구단 전술 철학"에 가깝다는 신민용 판단).
TACTIC_TENDENCIES = ["VERY_ATTACKING", "ATTACKING", "BALANCED", "DEFENSIVE", "VERY_DEFENSIVE"]
TACTIC_TENDENCY_WEIGHTS = [10, 25, 30, 25, 10]
# FORMATION_STYLE과 같은 축(±1.5)에 맞춘 성향별 수치 — 포메이션 선택
# 점수(tendency_fit) 계산 시 FORMATION_STYLE 값과 직접 비교한다.
TACTIC_TENDENCY_LEAN = {
    "VERY_ATTACKING": 1.5,
    "ATTACKING":       0.75,
    "BALANCED":        0.0,
    "DEFENSIVE":      -0.75,
    "VERY_DEFENSIVE": -1.5,
}
TACTIC_TENDENCY_KO = {
    "VERY_ATTACKING": "매우 공격적", "ATTACKING": "공격적", "BALANCED": "균형",
    "DEFENSIVE": "수비적", "VERY_DEFENSIVE": "매우 수비적",
}

# [2026-08 신설] 시즌마다 포메이션을 다시 검토할 확률(기존 _shuffle_
# formations의 20% 순수 랜덤 교체를 대체) — 이 확률에 걸린 팀만 아래
# 가중치로 포메이션을 재선택한다(안 걸리면 기존 포메이션 유지, 단
# formation_fit_bonus는 로스터가 바뀌었을 수 있으므로 전 팀 매 시즌
# 갱신). 재검토 시 스쿼드 적합도가 가장 큰 비중을 갖는다 — "수비 성향
# 팀이라고 무조건 5-4-1만 고르지 않는다"는 신민용 요청 반영.
FORMATION_REEVAL_PROB = 0.30
FORMATION_SCORE_WEIGHTS = {"squad_fit": 0.6, "tendency_fit": 0.3, "random": 0.1}
FORMATION_CANDIDATE_TOP_N = 5

# ── 포지션 호환성 맵 ────────────────────────────────────────
# 주요 포지션 → 포메이션 슬롯 우선순위 리스트
# 앞에 있을수록 자연스러운 배치 (1순위), 뒤로 갈수록 어색 (패널티)
# 경기 퍼포먼스 계수는 배치된 슬롯 포지션 기준으로 결정됨
class _EquivCompatList(list):
    """POSITION_COMPAT 한 줄 — 순서·멤버는 일반 목록 그대로이고, index()만 지정한
    슬롯을 같은 순위(0)로 돌려준다. 미스매치 순위를 `compat.index(slot)`로 구하는
    곳(formation_logic·game_engine·match_sim·competition 7곳)이 고치지 않고 그대로
    동등 순위를 받는다. `in`·순회·len은 일반 list와 같다.
    [2026-10 확정, 신민용+GPT — AI 스쿼드 포지션 목표 ⑤] CF↔ST 양방향 감점 없음."""
    __slots__ = ("_equiv",)

    def __init__(self, items, equiv):
        super().__init__(items)
        self._equiv = dict(equiv)

    def index(self, value, *args):
        if value in self._equiv:
            return self._equiv[value]
        return super().index(value, *args)


POSITION_COMPAT = {
    "ST":  _EquivCompatList(["ST", "CF", "LW", "RW", "CAM"], {"CF": 0}),
    "CF":  _EquivCompatList(["CF", "ST", "CAM", "LW", "RW"], {"ST": 0}),
    "LW":  ["LW", "LM", "CAM", "ST", "RW"],
    "RW":  ["RW", "RM", "CAM", "ST", "LW"],
    "CAM": ["CAM", "CM", "LW", "RW", "LM", "RM"],
    "CM":  ["CM", "CDM", "CAM", "LM", "RM"],
    "CDM": ["CDM", "CM"],
    "LB":  ["LB", "LWB", "CB"],
    "RB":  ["RB", "RWB", "CB"],
    "CB":  ["CB", "LB", "RB"],
    "GK":  ["GK"],
    # 포메이션 전용 슬롯 (등록 포지션으로 선택 불가)
    "LM":  ["LM", "LW", "CM"],
    "RM":  ["RM", "RW", "CM"],
    "LWB": ["LWB", "LB", "CB"],
    "RWB": ["RWB", "RB", "CB"],
}

# 배치 포지션 미스매치 패널티 (주요 포지션과 슬롯이 다를 때)
# 1순위(완벽 매치) → 패널티 없음 / 2순위 → 5% / 3순위 → 10% / 그 이상 → 15%
POSITION_MISMATCH_PENALTY = [0.0, 0.05, 0.10, 0.15, 0.15]

# ── 5번 ① 포지션 거리 단계 감점 + 부포 경로 ────────────────────────────
# [2026-10 신설, 신민용 확정(GPT 검토): "10~15% 세 단계로는 LB→CB와 ST→CB를 구분 못 한다"]
# True면 AI 선발 배치·선발 전력(formation_logic._slot_value — team_plan 최적 배치, lineup_strength)이
# 위 호환 순위표 대신 "포지션 거리 단계"로 감점한다(양방향 같은 값):
#   T1 거의 같은 역할 3% · T2 인접 8% · T3 역할 차이 큼 15% · T4 완전히 다른 라인 25%.
#   T4 = 수비 라인(CB·LB·RB·LWB·RWB) ↔ 공격 라인(ST·CF·LW·RW). 단 같은 측면 풀백·윙백↔윙어는 T3.
#   T1·T2에 없는 나머지 필드 조합은 T3. GK↔필드는 예전 그대로(최적 배치에서 사실상 금지).
# 부포 경로: 부포가 있으면 (OVR − SUB_POS_OVR_COST) × (1 − 부포→그 자리 단계 감점)도 계산해 주포 경로와
# 높은 쪽을 쓴다(부포 자리 자체는 예전 그대로 OVR −1). 부포의 부포 같은 연쇄는 없다(부포는 1개).
# 주발 배율은 예전 그대로 따로 곱한다. 바꾸지 않는 것: 포메이션 선택 점수(formation_fit_penalty —
# D안 별도), 부포 획득 조건(sub_positions.eligible — 다음 단계), 올림픽 선발, 내 선수 포지션 OVR.
# False면 예전과 100% 동일.
# [2026-10 채택] 10시즌 × 2시드(12345·777): 고OVR 벤치(같은 그룹 최약 선발보다 OVR 5+) 1,694→587 / 1,587→584,
#   T4 선발 1,428→82 / 1,458→64, 선발 평균 OVR +0.08 / +0.09, 경기당 득점·전체 OVR 분포 그대로. OFF = 기준선 동일.
POSITION_TIER_PENALTY_ENABLED = True
POSITION_TIER_PCT = (0.0, 0.03, 0.08, 0.15, 0.25)
POSITION_TIER1_PAIRS = (
    ("LB", "RB"), ("LWB", "RWB"), ("LW", "RW"), ("LM", "RM"),
    ("LB", "LWB"), ("RB", "RWB"), ("LW", "LM"), ("RW", "RM"),
    ("CDM", "CM"), ("CM", "CAM"), ("ST", "CF"),
)
POSITION_TIER2_PAIRS = (
    ("LB", "CB"), ("RB", "CB"), ("CB", "CDM"),
    ("LB", "RWB"), ("RB", "LWB"), ("LW", "RM"), ("RW", "LM"),
    ("LWB", "LM"), ("RWB", "RM"),
    ("CAM", "ST"), ("CAM", "CF"), ("LW", "ST"), ("RW", "ST"), ("LW", "CF"), ("RW", "CF"),
    ("LW", "CAM"), ("RW", "CAM"), ("LM", "CAM"), ("RM", "CAM"),
    ("CM", "LM"), ("CM", "RM"),
)
POSITION_TIER_DEF_LINE = ("CB", "LB", "RB", "LWB", "RWB")
POSITION_TIER_ATT_LINE = ("ST", "CF", "LW", "RW")
POSITION_TIER_SAME_FLANK = (("LB", "LW"), ("LWB", "LW"), ("RB", "RW"), ("RWB", "RW"))
# [2026-10 신설, 신민용 확정 — 5번 ②] 부포 획득 조건의 "어느 자리면 부포가 될 수 있나"를 호환표 1~2순위 대신
# 위 거리 단계 T1~T2로 판정한다(sub_positions.eligible). 나머지 조건(2시즌 연속 같은 비주포 슬롯 선발 4개 기록,
# 풀백·윙백 자리 주발 일치, GK 제외, ST↔CF 제외, 1인 1개)은 그대로. False면 예전과 100% 동일.
# [2026-10 채택] 10시즌 × 2시드: 새 조합 부포 4,026 / 4,071명(LW·RW→ST, CDM→CB, CAM→ST, LB↔RB 등), 부포 자리 선발
#   +959 / +963, 자리 손실 감소, T4 선발 감소, 선발 평균 OVR 사실상 동일. OFF = 기준선 동일.
SUB_POS_TIER_ELIGIBILITY = True

# [2026-10 신설, 신민용 확정 — 주포·부포 ③ 명세, 검증 중 스위치] 부포(sub_positions.py 참고).
#   True : 2시즌 연속 같은 비주포 슬롯 선발(호환 1~2순위·풀백/윙백 주발 일치)이면 그 슬롯을 부포로
#          영구 획득(1개). 부포 슬롯은 OVR −1(아래 SUB_POS_OVR_COST — 예전 미스매치 0에서 개정) — AI 클럽 최적 배치·포메이션 선택 적합도·시즌 포지션
#          기록·경기 중 교체, 보충 목표표(선수 1명 = 1칸 배정), 내 선수 클럽 경기, UI 표시·검색.
#          이적시장·대표팀·스쿼드 맞바꾸기는 범위 밖(주포 기준 그대로).
#   False: 예전과 비트 단위 동일(부포 표는 만들어지지만 0행).
# ⑤에서 채택하면 이 스위치 없이 코드 확정, 폐기하면 코드에서 제거한다.
# [2026-10 채택, 신민용 확정] 10시즌 × 시드 12345·777 검증 통과(현역 8.1~8.2% 보유, 규칙 위반 0건, 비주포
# 배치 감점 비율 10.4~11.6% → 7.2~7.4%, 1부 평균 OVR·선수 수 변화 없음) → 켠다.
SUB_POSITIONS_ENABLED = True
# [2026-10 신설, 신민용 확정: "주포 부포는 OVR 감소가 딱 1 수준 — OVR 97 ST의 부포가 LW이면 LW에서는
# OVR 96 LW와 같다"] 예전엔 부포 슬롯이 주포와 똑같이 감점 0이었다. 이제 부포 슬롯 = 주포 OVR − 이 값.
#   - 곱셈형 적합도(OVR × (1 − 미스매치), AI 최적 배치·포메이션 선택): 미스매치 = 이 값 / OVR.
#   - 절대값형(경기 엔진 선발·교체 점수 OVR − 감점): 감점 = 이 값.
#   - 내 선수 실질 OVR(calc_positional_ovr): 주포 기준 OVR − 이 값.
#   어느 경우든 호환 2순위(감점 5% / 5점)보다는 항상 작게 둔다. 배치 우선순위도 주포(0) < 부포 < 2순위(1).
SUB_POS_OVR_COST = 1.0
SUB_POS_RANK = 0.5

# [2026-12-25 신설, 신민용 확정] 내 선수(플레이어) 전용 부포 숙련도 — subpos/my_subpos.py. AI 부포 획득은 위 규칙 그대로.
MY_SUB_REGISTER = 70.0                   # 이 숙련도부터 부포로 등록(기용 희망 선택 가능). 훈련으로 오르는 상한이기도 하다
MY_SUB_MAX = 100.0                       # 완성 — 부포 감점이 SUB_POS_OVR_COST와 같아진다
MY_SUB_TRAIN_GAIN = {1: 0.9, 2: 0.6}     # 포지션 훈련 1회(거리 단계 T1 / T2)
MY_SUB_MATCH_GAIN = {1: 1.5, 2: 1.1}     # 그 자리에서 90분 출전(뛴 시간 비례, 한 경기 최대 90분)
MY_SUB_TRAIN_PER_WEEK = 2                # 한 주에 인정하는 포지션 훈련 횟수(출전은 상한 없음)
MY_SUB_SLOTS = 2                         # 부포 최대 개수
MY_SUB_PREFER_LOSS = 3.0                 # "부포 우선"일 때 감독이 감수하는 선발 11명 전력 합 손실(평균 약 0.27)

# [2026-11-25 신설, 신민용 확정 — 부포 2개·생성 부포(SUB_POS_V2), 검증 중 스위치: 기본 OFF]
#   False: 예전과 100% 같다(예전 부포 표 ai_player_sub_positions만 읽고 쓴다, 새 표를 만들지 않는다).
#   True : 새 표 ai_player_sub_positions_v2(선수, 부포 순서 1·2, 포지션, 얻은 연도, 출처, 종류)를 쓴다.
#     · 선수당 부포 최대 SUB_POS_V2_MAX개(같은 칸 부포 포함). 선수단 장부·보충 목표는 다른 칸 부포만 인원으로 센다.
#     · 생성 부포: 선수가 생길 때(월드 생성·신인·내 선수) 아래 확률표로 한 번 판정한다. 자격은 주포 기준 거리
#       T1~T2 + 발 규칙(첫 부포를 거쳐 넓히지 않는다), GK 없음. 같은 칸 부포는 두 번째 부포로만 나온다.
#       전역 난수를 쓰지 않는다(선수 id·이름·주포·주발로 만든 전용 난수) — 다른 생성·경기 난수 흐름은 그대로.
#     · 기존 세이브: 처음 켤 때 예전 부포를 부포 1로 옮기고(출처 legacy), 생성 판정은 빈 자리에만 넣는다.
#     · 경기 출전 획득(2시즌 4기록)은 그대로 두고 교체 우선순위로 넣는다 — 같은 칸 부포는 같은 칸끼리만 교체,
#       다른 칸 부포는 같은 칸 부포를 먼저 밀어내고 없으면 가장 오래된 다른 칸 부포. 이미 가진 포지션이면 변화 없음.
#     · 경기 적합도: 부포마다 따로 계산해 가장 높은 값. 대표팀은 첫 번째 부포만 본다.
#   [측정 근거 2026-11-25] C2 켬·끔 측정 DB 4개 반사실 배정 — 필드 74.1/23.9/2.05, 포메이션 전환 d1 팀 약 30% 감소.
SUB_POS_V2 = False
SUB_POS_V2_MAX = 2
# 주포 → (부포 1개 이상 보유율, 그중 2개 보유율). 필드 가중 평균 74.4/23.6/2.0(발 규칙 적용 후 실현 74.1/23.9/2.05).
SUB_INNATE_RATE = {"CB": (0.20, 0.010), "LB": (0.30, 0.025), "RB": (0.30, 0.025), "CDM": (0.32, 0.030),
                   "CM": (0.30, 0.030), "CAM": (0.32, 0.030), "LW": (0.28, 0.020), "RW": (0.28, 0.020),
                   "ST": (0.15, 0.010), "CF": (0.25, 0.020)}
# 첫 부포 가중치(자격·발 규칙으로 안 되는 후보는 빼고 나머지 비율로 다시 맞춘다).
SUB_INNATE_FIRST = {
    "CB": {"LB": 0.30, "RB": 0.30, "CDM": 0.40},
    "LB": {"RB": 0.50, "CB": 0.50},
    "RB": {"LB": 0.50, "CB": 0.50},
    "CDM": {"CM": 0.60, "CB": 0.40},
    "CM": {"CDM": 0.40, "CAM": 0.40, "LM": 0.10, "RM": 0.10},
    "CAM": {"CM": 0.35, "LW": 0.15, "RW": 0.15, "ST": 0.35},
    "LW": {"RW": 0.45, "ST": 0.35, "CAM": 0.20},
    "RW": {"LW": 0.45, "ST": 0.35, "CAM": 0.20},
    "ST": {"LW": 0.35, "RW": 0.35, "CAM": 0.30},
    "CF": {"LW": 0.35, "RW": 0.35, "CAM": 0.30},
}
# 첫 부포에 따른 두 번째 부포 가중치(다른 칸). 같은 칸 후보가 있으면 SUB_INNATE_SAME_P 확률로 같은 칸을 고르고,
# 다른 칸 후보가 자격·발 규칙으로 모두 막히면 같은 칸으로 대신한다.
SUB_INNATE_SECOND = {
    "CB": {"LB": {"CDM": 0.7, "RB": 0.3}, "RB": {"CDM": 0.7, "LB": 0.3}, "CDM": {"LB": 0.5, "RB": 0.5}},
    "LB": {"RB": {"CB": 1.0}, "CB": {"RB": 1.0}},
    "RB": {"LB": {"CB": 1.0}, "CB": {"LB": 1.0}},
    "CDM": {"CM": {"CB": 1.0}, "CB": {"CM": 1.0}},
    "CM": {"CDM": {"CAM": 0.6, "LM": 0.2, "RM": 0.2}, "CAM": {"CDM": 0.5, "LM": 0.25, "RM": 0.25},
           "LM": {"CAM": 0.7, "CDM": 0.3}, "RM": {"CAM": 0.7, "CDM": 0.3}},
    "CAM": {"CM": {"ST": 0.5, "LW": 0.25, "RW": 0.25}, "ST": {"LW": 0.4, "RW": 0.4, "CM": 0.2},
            "LW": {"RW": 0.4, "ST": 0.4, "CM": 0.2}, "RW": {"LW": 0.4, "ST": 0.4, "CM": 0.2}},
    "LW": {"RW": {"ST": 0.7, "CAM": 0.3}, "ST": {"RW": 0.5, "CAM": 0.5}, "CAM": {"ST": 0.6, "RW": 0.4}},
    "RW": {"LW": {"ST": 0.7, "CAM": 0.3}, "ST": {"LW": 0.5, "CAM": 0.5}, "CAM": {"ST": 0.6, "LW": 0.4}},
    "ST": {"LW": {"CAM": 0.6, "RW": 0.4}, "RW": {"CAM": 0.6, "LW": 0.4}, "CAM": {"LW": 0.5, "RW": 0.5}},
    "CF": {"LW": {"CAM": 0.6, "RW": 0.4}, "RW": {"CAM": 0.6, "LW": 0.4}, "CAM": {"LW": 0.5, "RW": 0.5}},
}
SUB_INNATE_SAME_P = 0.30
# 같은 칸 후보를 훑는 순서(결정론).
SUB_INNATE_SAME_ORDER = ("LM", "RM", "LWB", "RWB", "LW", "RW", "LB", "RB", "ST", "CF", "CAM", "CM", "CDM", "CB")
# 부포 자리 경기 감점 방식(SUB_POS_V2일 때만): "A" = 모든 부포 OVR −SUB_POS_OVR_COST(예전과 같음),
# "B" = 주포→부포 거리 단계별(SUB_POS_COST_B). V2b에서 비교한 뒤 정한다.
SUB_POS_COST_MODE = "A"
SUB_POS_COST_B = {1: 1.0, 2: 2.0}
# [2026-11-25 신설, 신민용 확정 — 장부 R1, 검증 중 스위치: 기본 OFF] 부포를 경기·선수단 구성에는 쓰되, 전문 선수(주포) 보유량은
# 따로 본다. False면 예전과 100% 같다.
#   · 선발·로테이션·백업(L1·L2·L3) 장부 배정: 그대로 — 주포 우선, 모자라는 자리만 부포로(선수 1명 = 1칸). 포메이션의 선발 11명
#     판정도 그대로(주포 우선 + 부포 보충). 같은 칸에 배정된 선수 중에서는 주포가 먼저 선발 자리를 맡는다(역할·칸별 선발
#     최저 OVR 계산 — 대체 기준 OVR에 쓰임).
#   · 전문 선수 부족 진단: 주포만 센 L1~L3 부족을 따로 계산·기록한다(club_ledger TeamBook.dm/m_deficits).
#   · 판매 판정(club_ledger.Ledger.departure): 장부 부족이 안 늘어도 주포만 센 부족(L1~L3)이 늘면 판매 게이트를 연다
#     (대체 선수 → 유스 → 신인 → 다시 뽑기 → 취소, 기존 절차). 자유 판매 선수는 자기 주포 칸에 L3 목표보다 주포가 많은 선수만.
#   · 대체 후보(find_R·유스 공급원·연쇄 이적): 그 칸이 주포인 선수 우선. 주포 부족 때문에 열린 게이트는 주포 선수만.
#   · C2 끔 이적시장: 측면 좌우 균형 판매 배율은 등록 포지션(주포)만으로 센다(영입 수요 쪽 부포 보정은 그대로).
#   · 경기 배치·적합도, 부포 생성·획득은 바꾸지 않는다.
SUB_POS_LEDGER_R1 = False
# [2026-11-25 신설, 신민용 — 장부 R1 보완 (나), 1시즌 검증 중 스위치: 기본 OFF]
# R1이 켜져 있을 때 주포 부족 게이트가 L2(규칙 단계)에서 열려도 판매 신인(그 칸 주포로 생성)을 허용한다.
# 순서는 그대로 — 같은 칸 주포 대체 이적 → 같은 칸 주포 유스 승격 → 신인 → 취소. 신인은 장부 부족 복원도 확인한다.
# 끄면 기존 그대로(신인은 깊이 부족 L3에서만).
SUB_POS_LEDGER_R1_L2_NEWBIE = False

# [2026-11-25 신설, 신민용 — 가상 유스(첼시 U-21형, 리그·경기 없음) 풀 개편, 검증 중 스위치: 기본 OFF]
# 켜면(가상 유스가 있는 C2 full + 공급원 1단계에서만):
#   · 인원 상한(virtual_youth.K = 4)과 "빈자리를 같은 칸으로 다시 채우는" 정기 입단을 쓰지 않는다.
#   · 정기 입단은 해마다 가상 팀마다 VY_POOL_V2_INTAKE명(승격·24세 정리와 무관하게 고정 인원).
#   · 입단 포지션은 VY_POOL_V2_RATIO 비율대로 늘어놓은 순환표(100칸)를 팀마다 다른 위치에서 차례로 쓴다
#     (같은 해에 모든 팀이 같은 포지션을 뽑지 않게 — 시작 위치는 팀 id로 정해지는 고정값, 전역 난수 안 씀).
#   · 새 월드는 가상 팀마다 VY_POOL_V2_WORLD명으로 시작: 기존 4명은 그대로(같은 난수 흐름) 만들고, 나머지는
#     전체가 목표 비율에 가장 가깝도록 칸을 정해 별도 난수로 만든 뒤 전역 난수 상태를 되돌린다.
#   · 입단 나이·24세 정리·연간 승격 한도(PROMO_LIMIT)·승격 판정은 그대로.
# [2026-11-25 신설, 신민용 — 은퇴 대체 포지션 선택 D안, 검증 중 스위치: 기본 OFF]
# 켜면 은퇴 대체(구매·신인) 칸 고르기의 결정 분기(예외 추첨 SQUAD_TARGET_EXCEPTION_PROB는 그대로)를 이 순서로:
#   ① 장부 L1 부족(선발 11명 불가) → ② 주포 L1 부족 → ③ 주포 L2 부족 → ④ 은퇴자 주포 칸에 주포 L3 부족이 있으면 그 칸
#   → ⑤ 기존(장부 부족 → 목표표 다음 자리). 은퇴자 주포를 무조건 고르지 않는다. 같은 단계 안에서는 부족량 큰 칸 → 칸 순서.
# 난수 소비는 기존과 같다(결정 분기는 난수를 쓰지 않음). 은퇴 대체에만 쓰고 다른 신인 칸 고르기는 그대로.
RETIRE_REPL_MAINFIRST = False

VY_POOL_V2 = False
VY_POOL_V2_INTAKE = 4
VY_POOL_V2_WORLD = 16
# 목표 비율 = 시작 월드 필드 선수 등록 포지션 분포(GK 제외, 2026-11-25 측정 — FW는 ST·CF 합)
VY_POOL_V2_RATIO = {"CB": 0.2139, "LB": 0.0931, "RB": 0.0835, "CDM": 0.0696, "CM": 0.1654, "CAM": 0.0603,
                    "LW": 0.0776, "RW": 0.0773, "FW": 0.1593}
# [2026-11-25 신설, 신민용 확정 — 유스 개편(VY_REFORM)] 가상 유스(VIRTUAL_YOUTH, 첼시 U-21형)에서 나가는 길을 셋으로 나눈다.
#   ① 보충 승격 — 지금 그대로(실제 부족 복구, 연 2명 한도·승격 OVR 하한).
#   ② 육성 승격 — 세대교체 준비. 오프시즌 은퇴 뒤·여름 시장 전, 모구단마다 연 1명(보충 한도와 별도).
#      후보: 그 칸 주포 19~23세, 잠재력 ≥ 그 칸 선발 최저 − 3, OVR ≥ 그 칸 선발 최저 − 9, 세대교체 계기(그 칸 선발 중
#      31세 이상 / 계약 잔여 1년 이하 / 그 칸 주포 부족) 1개 이상. 고르는 순서: 계기 심각도 → 잠재력 → OVR.
#      자리: 은퇴 빈자리(그 신인을 빼도 D안의 주포 L1·L2 부족이 늘지 않을 때만 — C2) → 기존 빈자리 → 유스 전용 정원 → 막힘.
#   ③ 외부 데뷔 — 모구단 계획 밖(잠재력 < 선발 최저 − 3 또는 그 칸 선발 없음, 보충 예비·육성 선발 아님) 19~23세 + 24세(최종 시도).
#      은퇴 빈자리(같은 칸 주포 신인 대신, 국적국 → 대륙 → 세계) → 기존 빈자리(그 칸 주포 부족 팀 먼저). 받을 팀 조건은
#      산하팀 정리와 같고, 상한: OVR ≤ 받는 팀 실제 경기 선발 11명(team_plan.optimal_lineup) 최저 OVR + 3.
#      고르는 순서: 나이 많은 순 → 잠재력 → OVR. 이적료 0(1군 계약 이력 없음).
#   유스 전용 정원: 일반 정원 밖 최대 VY_REFORM_SLOTS명, 육성 승격 선수만. 영구 이탈(이적·방출)로 일반 정원이 비면 시장 영입보다
#   먼저 그 자리를 채운다(임대 이탈은 제외 — 임대 나간 선수도 자리를 차지한 것으로 센다). 은퇴 빈자리로 편입은 C2 조건.
#   VY_REFORM_GRACE시즌이 지나도 정원 밖이면 이적 → 임대 → 자유 이적(산하팀 정리 경로) 순으로 정리한다.
#   False면 예전과 100% 동일(난수 소비 순서 포함).
VY_REFORM = False
VY_REFORM_SLOTS = 2
VY_REFORM_GRACE = 2
VY_REFORM_NURTURE_LIMIT = 1
VY_REFORM_POT_MARGIN = 3
VY_REFORM_OVR_MARGIN = 9
VY_REFORM_DEBUT_CAP = 3

# [2026-11-26 신민용 요청 — 유스팀(U-21) 기본 게임 적용] 가상 유스(첼시 U-21형, 리그 없는 아래 단계 팀)를 C2(공통 수요
# 장부 full)와 떼어 기본 게임(C2 끔)에서도 쓴다. 켜면(C2가 꺼져 있을 때만 동작 — C2를 켜면 기존 1단계 규칙 그대로):
#   · 보유 범위: 리그 등급 S(SS 포함) 1~4부 · A 1~3부 · B 1~2부 · C 이하 1부 클럽(군 팀 제외). B팀(산하팀)이 있는 클럽도
#     U-21을 둔다 — U-21 → B팀 → 1군 사다리(B팀 유스 영입도 모구단 U-21에서 먼저 올린다).
#   · 매 오프시즌 시작에 재평가 — 자격을 새로 얻은 클럽은 바로 유스팀을 만들고 VY_SA_POOL명을 채운다(폐쇄됐던 팀이면 다시 연다).
#     자격을 잃으면 VY_SA_GRACE시즌 유예(그동안 새 입단 없음, 자격을 되찾으면 유예 취소), 유예가 끝나면 폐쇄 — 남은 선수는
#     24세 정리와 같은 방법(보존 기록이 있으면 은퇴 아카이브, 없으면 삭제)으로 정리하고 팀 행은 기록 표시용으로 남긴다.
#   · 입단: 오프시즌 끝에 유예 중이 아닌 유스팀을 VY_SA_POOL명까지 채운다(생성 나이 VY_SA_AGE, 칸은 모구단 포메이션 목표 비율).
#     24세 이상 미데뷔 유스 정리는 기존 그대로(21세가 됐다고 강제 데뷔하지 않는다).
#   · 신인 공급: 은퇴 대체·승강 직후 물갈이·인원 보충·시즌 중 공석 보충·B팀 유스 영입이 신인을 만들 때마다 먼저 유스에서 찾는다
#     (youth_supply.py) — 같은 포지션, OVR = 만들 신인 ± VY_SA_OVR_WIN, VY_SA_DEBUT_MIN_AGE세 이상. 내국인 자리는 자기 구단
#     유스 → 같은 나라 다른 구단 유스, 외국인 자리는 같은 대륙 외국 유스 → 전 세계 유스(예: 첼시 유스가 노르웨이 팀으로 데뷔).
#     외국인 정원이 그대로이도록 내국인·외국인 자리는 바꾸지 않는다. 같은 단계 안에서는 나이 많은 순. 없으면 기존처럼 새로 생성.
VY_STANDALONE = True
VY_SA_POOL = 20
VY_SA_AGE = (15, 21)
VY_SA_GRACE = 2
VY_SA_OVR_WIN = 3
VY_SA_DEBUT_MIN_AGE = 16
# [2026-11-28 신민용+GPT 확정 — A±3 + 95엄격] 신인 자리 유스 대체의 잠재력 조건 폭(youth_supply.pick).
# 유스 잠재력이 대체할 신인 행 잠재력 ± 이 값 안일 때만 대체하고, 신인 잠재 95+ 자리는 유스 잠재 95 ~ (신인 + 이 값)만 허용.
# 같은 단계 후보 중 잠재력 차이가 가장 작은 유스를 먼저 고른다(같으면 나이 많은 순 → OVR 근접 → id). OVR ±VY_SA_OVR_WIN,
# 유스 정원·팀당 한도는 그대로. 6시즌×2시드 검증(main4, 비교안 c95)으로 채택 — 검증용 스위치 VY_SA_POT_MATCH·VY_SA_POT_RULE은
# 제거했고, 기준안(90~94 비대칭)은 불채택. 20시즌 장기 검증은 아직 하지 않았다.
VY_SA_POT_WIN = 3
# [2026-11-30 신민용+GPT 확정 — 유스 공급 구조 v3 새 선발, 검증용 스위치: 기본 OFF] 켜면 youth_supply.substitute가
# 신인 행마다 유스를 고르는 방식이 바뀐다(신인 행을 만드는 시점·개수·공식·난수는 그대로).
#  · 처리 순서: 한 번의 호출 안에서 전 세계 자리를 높은 순(리그 OVR 하한 ↓ → 상한 ↓ → 팀 id → 원래 행 순서)으로. 남은 신인 행은
#    원래 순서 그대로 INSERT. 경로 사이 순서(승격 재구성 → 은퇴 대체 → 산하팀 영입 → 인원 보충)는 그대로.
#  · 자격: 같은 등록 포지션(GK는 GK끼리), 현재 OVR = 자리 리그 하한 − 3 ~ 상한 + 0(18세 이상) / + 3(16~17세 특급)
#    (신인 행 OVR ±3 대신, youth_supply.SEL_*), 잠재력은 18세 이상만 그 자리 신인 행 잠재력 이하(16~17세 특급은 제한 없음,
#    VY_SA_POT_WIN 미사용), 신인 행 잠재 95+ 자리는 유스 잠재 95+만. [2026-11-30 B2안 채택 — 6시즌 × 2시드 측정 근거는 youth_supply 주석] 내국인 자리 = 같은 국적 유스, 외국인 자리 = 다른 국적
#    18세 이상 유스(같은 대륙 → 세계, 대륙은 유스팀 기준), 23세 초과 외국인 신인 행은 대신하지 않음. 16~17세는 특급(vy3_talent 2)
#    + OVR ≥ 리그 하한 + 유스팀 나라 안에서만. 출신 구단 우선 단계 없음(자기 1군 직행은 조기 콜업이 맡는다).
#  · 후보 순서: 잠재력 높은 순 → 현재 OVR 높은 순 → 나이 많은 순 → 선수 id.
#  · 인원 보충(_rebalance_squad_sizes)은 포지션 교체(pos_swap) 행도 대상. GK 행도 대상이지만 유스 GK가 없어 신인 그대로.
VY_SA_SELECT_V3 = True   # [2026-12-01 본 게임 반영 — 10시즌 검증 통과 구성(EX) 기본 ON]
# [2026-12-20 신민용 확정] 유스 신인 자리 대체(새 선발)의 자리 OVR 하한 상한 — 등록 등급의 1부만 하한 = min(리그 하한 − 3, 값).
# S·SS급 1부 전력 외 수준(88)까지 유망주가 들어올 수 있게 한다(88~89를 선수단에 채우라는 뜻이 아니라 입구만 낮춤).
# 하한을 낮추기만 한다(리그 하한 − 3이 이미 88 이하인 리그는 그대로). 신인 생성 범위·진로 시장은 건드리지 않음. 차후 확인.
VY_ENTRY_LO_CAP = {"SS": 88, "S": 88}
# [2026-12-20 유스 우선 공급 — 6판(10시즌 × 시드 2) 검증 구성: VY_V3_PARENT_FLOOR=True, VY_SEL_POT_CAP=False, VY_9B_PLACE=True]
# 판정(결과 전 고정) 전부 통과: 필드 빈자리 유스 충원율 52%→63%, 유스팀 19~23세 적체 −47~49%, 29세 이하 은퇴율 −2.3~2.4%,
# 무소속 0, 26명 초과 0.
# [2026-12-20 신민용 확정] B2 제거·9-B 채택(아래 기본값 켬). 10-A(VY_V3_PARENT_FLOOR)는 처음엔 보류(끔)였다가
# [2026-12-20 신민용 승인] 켬으로 바꿨다 — 지금 구성(10-A 켬 + B2 제거 + 9-B)은 위 6판 10시즌 검증 구성과 같다
# (새 게임 1시즌 헤드리스 확인: 레알·바르사 유스 15세 OVR·잠재력 정상화, 오류·속도 변화 없음).
# B2(18세 이상 유스 잠재력 ≤ 신인 행 잠재력) 사용 여부. True = 기존 그대로, False = 잠재력은 선발 순서로만
# (잠재 95+ 신인 자리에는 잠재 95+ 유스만 — 이 보호는 스위치와 무관하게 유지).
VY_SEL_POT_CAP = False
# 9-B: 유스팀 19~23세 필드 선수를 매년 정원 여유가 있는 성인팀에 배치(virtual_youth.career_place_9b) — 자기 구단 B·C팀 →
# 국내 → 같은 대륙 → 인접 대륙 → 세계. OVR 하한 = 보정 리그 하한 − 3(S·SS 1부는 VY_ENTRY_LO_CAP), 상한 = min(보정 상한 + 3,
# 보정 하한 + 5), 등급 최대 인원 − VY_9B_HEADROOM까지만, 팀당 시즌 2명, 잠재력 상한 없음.
VY_9B_PLACE = True
VY_9B_AGES = (19, 23)
VY_9B_HEADROOM = 1   # 9-B는 등급 최대 인원 − 1까지만 채운다(C~F급 24명, 그 외 25명)
# [2026-11-28 신민용+GPT 확정 — V2 성인 진로 시장, 검증용 스위치: 기본 OFF] [같은 날 재설계 — 인원 보충 뒤 남은 빈자리만]
# 켜면(V2 단독 모드이고 V3가 꺼져 있을 때만) 24세 정리 때 잠재력 85+ 필드 유스만 보류하고(나머지는 기존대로 정리), 보류 선수를
# 신인 대체 후보에서 뺀 채 1차 인원 보충을 돌린 뒤, 남은 빈자리로 성인 구단을 찾아 주고, 못 찾은 보류 선수는 바로 정리한다
# (youth_career.py 머리 주석). 모구단 1군 → 국내 → 같은 대륙 → 세계, 빈자리만(밀어내기 없음), 수준 = 받는 팀 OVR 상위 11명 최저
# −6 ~ +3, 실제 외국인 정원 준수, 팀당 1명, 산하팀(B팀 포함)·군 팀·사용자 구단·26명 고정 팀·내 예약 목적지 제외, 이적료 0.
# False면 보류도 진로 시장도 없어 예전과 100% 같다. 채택 시 스위치 없이 확정 반영, 폐기 시 제거.
VY_SA_CAREER_MKT = False

# [2026-11-28 신민용 확정 ③ — 유스 사다리 내부 승격, 검증용 스위치: 기본 OFF] 켜면 오프시즌 외국인 정원 정리 뒤·산하팀
# 연령 정리 앞(일반 이적시장 뒤)에 youth_ladder.run_ladder가 돈다: 산하팀 1단계(B) → 1군, 2단계(C) → B, 유스 → 가장 아래
# 산하팀(C가 있으면 C만). 23세 이하 필드(GK는 이번 단계 범위에서만 제외), 주전급(받을 팀 OVR 상위 11명 평균 − 5 이상)이고
# 넣으면 받을 팀 18위 이내 + 정원·포지션 그룹·외국인 정원 안일 때만, 빈자리만(밀어내기 없음), 한 오프시즌 한 단계, 연간
# 할당 없음. 이적료 0. False면 이 단계를 부르지 않아 예전과 100% 같다. 채택 시 스위치 없이 확정 반영, 폐기 시 제거.
VY_LADDER_PROMO = False
# [2026-11-28 신민용 확정 ③ — 폐쇄 유스팀 선수 재배치, 검증용 스위치: 기본 OFF] 켜면 virtual_youth.sa_close가 정리(_purge)
# 직전에 youth_ladder.relocate_closed로 폐쇄 유스팀 선수를 모구단 나라 성인 1군 팀에 C2 기준(정원·포지션 그룹·외국인 정원 안,
# 넣으면 팀 18위 이내)으로 잠재력 → OVR 순 배치하고(가장 높은 부, 같으면 주전 평균 높은 팀), 못 들어간 선수만 기존대로
# 정리한다. 유예·폐쇄 규칙은 그대로. False면 예전과 100% 같다. 채택 시 스위치 없이 확정 반영, 폐기 시 제거.
VY_CLOSE_RELOCATE = False

# [2026-11-28 신민용 확정 ③ — 유스 재능·진로 묶음, 검증용 스위치 기본 OFF] youth_paths.py 정의부 주석 참고.
#   VY_TALENT_V2     — 유스 잠재력 생성: 모구단 OVR 상위 11명 평균 기준 네 구간 + 상위 꼬리(대체 방식), 전용 난수(게임 난수 미소비).
#                      현재 OVR 생성은 그대로(virtual_youth._fill_cells에서 잠재력 칸만 바꾼다).
#   (자기 유스 조기 콜업 — 2026-11-29 채택: 스위치 없이 기본 동작, 17~23세 필드·잠재력 ≥ 모구단 평균 − 5·목적지 경쟁력 D·
#    1군 빈자리·모구단당 연 2명. youth_paths.run_own_callup 정의부 참고)
#   VY_SCOUT_YOUTH   — 잠재력 발굴 스카우팅에 유스팀 선수 포함(맞교환 없음·빈자리만, 1군 D 실패 시 영입 구단 산하팀 D, 자기 유스 제외).
#   UPWARD_DEST_GATE — 상위리그 발탁 목적지에 D 추가(통과하는 목적지가 없으면 잔류).
#   AFF_GK_FIRST     — 산하팀 GK 선확보(GK 2명 한 시즌 허용 정책 유지) — 사다리가 정원을 비워 두고 산하팀 영입 직후 GK 먼저 채움.
VY_TALENT_V2 = False
VY_SCOUT_YOUTH = False
UPWARD_DEST_GATE = False
AFF_GK_FIRST = False

# [2026-11-28 ③ 노장 정리 시스템 — vet_cleanup.py, 2026-11-29 채택(스위치 없이 기본 동작)] 33세+ 만료 선수 재계약을
# 이적시장 앞에서 표로 판정(R1), 거절 선수는 그해 시장 매물 후보로 추가 시도·못 가면 35세+ 은퇴 / 33~34세 1년 연장(R2,
# 거절 선수는 받는 팀과 관계없이 규칙 1을 33세부터), 은퇴는 일반 은퇴와 같은 대체 경로로 1:1 대체(R3), 베테랑 행선지
# 경로 OVR 상한 89 → VET_ROUTE_OVR_MAX_ON.
VET_RENEW_MIN_AGE = 33
VET_RENEW_YOUNG_MAX_AGE = 29        # 젊은 대체자: 같은 포지션 그룹 1군, 이 나이 이하
VET_RENEW_YOUNG_GAP = 2             # 젊은 대체자: OVR ≥ 노장 OVR − 이 값
VET_RENEW_GROUP_RANK = {"GK": 2, "DF": 5, "MF": 5, "FW": 4}   # 그룹 순위 안(D 기준과 같은 값)
VET_RENEW_TABLE = {                 # 역할(게임 역할) → 재계약 확률. 준주전·로테: (대체자 있음, 없음), 대기: (대체자 있음, 순위 안, 그 외)
    "33~34": {"핵심": 0.95, "주전": 0.90, "준주전": (0.65, 0.85), "로테": (0.40, 0.75), "대기": (0.10, 0.40, 0.10)},
    "35~36": {"핵심": 0.90, "주전": 0.85, "준주전": (0.50, 0.75), "로테": (0.30, 0.60), "대기": (0.05, 0.20, 0.05)},
    "37+":   {"핵심": 0.85, "주전": 0.75, "준주전": (0.30, 0.50), "로테": (0.15, 0.30), "대기": (0.00, 0.10, 0.00)},
}
VET_FA_TRIES = 3                    # 거절 선수 1명당 그 팀 이적 시도 추가 횟수(성사는 기존 행선지 조건)
VET_ROUTE_OVR_MAX_ON = 99           # 베테랑 행선지 경로 OVR 상한(노장 정리 이전 89)
VET_FIT_TOP_AGE = 33                # SS·S·A급 명문으로 가는 영입(과 그해 재계약 거절 노장의 모든 이적)은 기존 노장 이적 규칙 1(받는 팀 핵심·주전)을 이 나이부터(그 외 35세)

# [2026-11-26 신민용 확정 — 유스 생성 V3(S1): U-18/U-21 분리·현재 OVR과 잠재력 분리] 단독 모드(VY_STANDALONE) 유스의
# 생성 방식만 바꾼다(성장 공식·데뷔·24세 정리·유예·폐쇄는 그대로, 산하팀·1군 승급 단계는 다음 단계).
#   · 구단별 구성: 산하팀(B·C팀)이 있는 구단은 U-18만(20명) — U-18 → C → B → 1군. 산하팀이 없는 구단은 U-18 + U-21
#     합산 20명(목표 각 10명) — U-18 → U-21 → 1군. U-18/U-21은 같은 유스팀 행 안에서 나이로 나눈다(18세 이하 U-18,
#     19세 이상 U-21 — 19세가 되는 오프시즌에 자동으로 U-21). 산하팀 있는 구단의 19세 이상은 U-18 잔류(24세 정리 전까지).
#   · 입단: 새 유스는 15세로만 생성. 정원은 목표이지 채울 의무가 아니다 — 산하팀 있는 구단은 20 − 현재 인원,
#     없는 구단은 min(10 − U-18 인원, 20 − 전체 인원). 잔류자가 많으면 입단이 줄고, 정원을 넘겨 채우지 않는다.
#   · 15세 현재 OVR: 산하팀 있는 구단은 가장 아래 산하팀 리그 하한 − VY_V3_OFF_AFF, 없는 구단은 유스 기준선(모구단 한 부
#     아래 리그 하한) − VY_V3_OFF_NOAFF를 중앙으로 표준편차 VY_V3_OVR_SD(±2배에서 자름). 리그 하한은 신인 생성과 같이
#     대륙·나라 보정 포함.
#   · 잠재력(현재 OVR과 따로): 일반·우수·특급 = VY_V3_POT_SPLIT. 산하팀 있는 구단 — 일반 가장 아래 산하팀 하한−2 ~ 그 팀
#     중앙값+3, 우수 B팀(가장 위 산하팀) 하한−2 ~ B팀 중앙값+3, 특급 1군 하한−3 ~ 1군 중앙값(산하팀이 하나뿐이면 일반을
#     B팀 하한−6 ~ B팀 하한으로 — 일반·우수가 같은 범위가 되지 않게). 없는 구단 — 일반 기준선 ~
#     기준선+4, 우수 기준선+4 ~ 1군 하한, 특급 1군 하한−3 ~ 1군 중앙값. 와일드카드·월드클래스 추첨은 유스에 쓰지 않는다.
#   · 월드 생성·새 유스팀 생성: 나이를 고르게 나눠(산하팀 있는 구단 15~18, 없는 구단 U-18 15~18 + U-21 19~21) 15세로
#     만든 뒤 기존 성장 공식을 현재 나이까지 적용한다.
#   · 난수: 유스 생성·성장 적용은 별도 난수(월드 고유 키 + 연도 + 유스팀으로 시드)를 쓰고 게임 난수 흐름을 소비하지 않는다.
VY_GEN_V3 = True   # [2026-12-01 본 게임 반영 — 10시즌 검증 통과 구성(EX) 기본 ON]
VY_V3_POT_SPLIT = (0.75, 0.20, 0.05)
VY_V3_OFF_AFF = 11
VY_V3_OFF_NOAFF = 12
VY_V3_OVR_SD = 4
VY_V3_SPLIT_TARGET = 10      # 산하팀 없는 구단 U-18 목표 인원
VY_V3_NOAFF_POOL = 20        # [2026-11-26] 산하팀 없는 구단 U-18 + U-21 합산 정원(40명 체계 실험: U-18 20 + 합산 40)
VY_V3_U18_MAX_AGE = 18

# [2026-11-26 신민용 확정 — S4 조기 데뷔 제한] VY_GEN_V3에서만. 유스가 신인 자리를 대신하는 모든 경로(youth_supply)에서
# 15세 불가, 16~17세는 특급(생성 때 기록한 vy3_talent 등급 2) + OVR ≥ 데뷔할 팀 리그 하한 − VY_V3_MKT_LO,
# 18세는 OVR ≥ 데뷔할 팀 리그 하한 − VY_V3_MKT_LO. 자격이 없으면 예전처럼 신인을 새로 만든다(보충량·포지션 그대로).
VY_V3_DEBUT_GATE = False
# [2026-11-26 신민용 확정 — S5 유스 진로 시장] VY_GEN_V3에서만. youth_market.py 머리 주석 참고. 오프시즌 이적시장 뒤·
# 24세 정리 앞에서 유스가 전 세계 성인 구단으로 직접 진출(자기 구단 1군 → B → C 먼저, 아니면 리그 하한 − 지역 감점이
# 가장 높은 팀). 수준 리그 하한 − LO ~ 상한 + HI, 빈자리(정원·포지션 목표) 우선, 밀어내기(같은 칸 최약체보다 DISP_MARGIN
# 이상 높을 때, 밀려날 선수 갈 곳이 있을 때만), 팀당 TEAM_CAP명·밀어내기 DISP_CAP명, 외국인 정원 준수, 사용자 감독 구단은
# 밀어내기 없음. 임대 경로는 진로 시장 검증 뒤 따로.
VY_V3_MARKET = False
# [2026-12-15 신민용 확정 — 24세 유스 진로 시장 B] 24세 정리 직전, 1군에 못 올라간 24세 이상 필드 유스를 성인 리그 팀 빈자리로
# 보낸다(virtual_youth.career_market_b). 위 VY_V3_MARKET(밀어내기 포함 S5 진로 시장)과는 별개. 규칙(실험판 그대로): OVR 높은
# 순, 목적지 = 리그 팀(산하팀·군팀·모구단 제외), 수용 OVR 리그 하한 −3 ~ min(상한 +3, 하한 +5), 선수단 26명 미만, 포메이션
# 목표 칸(26명 기준) 미달, 팀당 시즌 2명, 밀어내기 없음. 국내 → 같은 대륙 → 인접 대륙 → 세계 순, 해외는 OVR ≥ 목적지 리그
# 하한 + 외국인 정원 준수. 같은 조건이면 리그 상한 높은 팀 → 팀 id 순(난수 없음). 계약 2년, 연봉은 리그 기준.
# 실측(10시즌 × 2시드): 기록 없이 사라지는 유스 −59%, 유스 출신 1부 진입 +25%, 26명 초과 0, 세계 90+ 약 −4%(허용).
VY_CAREER_MARKET_B = True

# [2026-12-16 신민용 확정 — 국가별 전력: 유럽 B급 90~94 보강] 해외·자국 스타 자리 국적 추첨에서 국적 기준선(B급 90)을 넘는
# 자리는 원래 ×0.02 벌점을 받는다(database._nat_ceiling_penalty). 유럽 B급 국적이 90~94 자리에 들어갈 때만 이 값으로 완화하고,
# 95 이상 자리는 ×0.02 그대로 둔다. 0이면 끔. 실측(10시즌 × 2시드, 진로 시장 B 위): 유럽 B급 90~94 합계 26/20 → 31/36,
# 상위 11명 평균 86.4/86.0 → 87.1/87.1, 최강국 89.9/90.0. 0.1은 효과 부족, 0.2·0.3 중 0.3 채택.
NAT_EURO_B_90_94_WEIGHT = 0.3

# [2026-12-16 신민용 확정 — 국가별 전력: 미국·멕시코·일본 하향] 국적 기준선(database._NAT_OVR_FLOOR)을 국가별로 덮어쓴다.
# A급은 원래 기준선이 없어 이 국적들이 빅리그 92~99 자리 추첨에서 벌점을 받지 않았다. 기준선 이상 자리는 ×0.02.
# 국대 등급·리그 등급은 그대로. 실측(10시즌 × 2시드, 4판 평균): 미국 상위 11명 92.3 → 89.5, 멕시코 93.4 → 91.5,
# 일본 88.9 → 88.3(일본을 빼면 미국·멕시코 자리가 일본으로 넘어가 91.3까지 오름). 빈 딕셔너리면 예전과 같음.
NAT_STAR_FLOOR_OVERRIDE = {"미국": 93, "멕시코": 94, "일본": 93}
VY_V3_MKT_LO = 3
VY_V3_MKT_HI = 3
VY_V3_MKT_DISP_MARGIN = 5
VY_V3_MKT_TEAM_CAP = 2
VY_V3_MKT_DISP_CAP = 1
VY_V3_MKT_PEN = {"dom": 0, "cont": 5, "world": 10}
# [2026-11-27 신민용+GPT 확정] 진로 시장 위쪽 한도 = min(리그 상한 + VY_V3_MKT_HI, 리그 하한 + 이 값). 윗리그에 자리가
# 없는 유스가 하한보다 훨씬 강한 상태로 아래 리그에 들어가 하위 리그 OVR을 끌어올리던 문제 대응(실측: 하위 리그 데뷔
# OVR 하한 +9 → +3, 4부 이하 3년 상승 +1.8 → +1.2). None이면 리그 상한 +3만 본다. 진로 시장(VY_V3_MARKET)이 켜져 있을 때만 의미.
VY_V3_MKT_HI_FLOOR = 5
# [2026-11-27 신민용+GPT 확정] 19세 진로 판정(산하팀 없는 구단, 40명 체계용) — U-18 → U-21로 올라가는 19세 중 우수·특급은 잔류
# 우선, 일반은 성장 여지(잠재 − OVR) ≥ VY_V3_U21_MIN_ROOM이면 잔류 후보, 아니면 진로 시장 우선 → 실패하면 자유 이적(밀려난
# 성인과 같은 경로) → 그래도 없으면 삭제 없이 잔류. U-21(19세+) 최대 VY_V3_U21_MAX — 넘으면 여지가 작은 일반 잔류 후보부터
# 내보냄. 정원을 채우려고 성장 가능성이 낮은 선수를 남기지 않는다. 진로 시장(VY_V3_MARKET)이 켜져 있을 때만 의미.
VY_V3_U21_GATE = False
# [2026-11-27 신민용+GPT 확정] 신인 자리 대체(youth_supply) 수준 기준 — 켜면 신인 목표 OVR ±VY_SA_OVR_WIN에 더해 진로 시장과 같은
# 수준 범위(리그 하한 −3 ~ min(상한 +3, 하한 +5))의 유스도 대신할 수 있다. 실측: 국내 생성 신인 자리의 38%가 "유스가 신인보다
# 강하다"는 이유로 생성됐다. 포지션·국적·찾는 순서는 그대로. VY_GEN_V3가 켜져 있을 때만.
VY_V3_SUB_MKT_LEVEL = False
# [2026-11-27 신민용+GPT — 실험] 리그 사이 OVR 공백 메우기 — 켜면 진로 시장(및 VY_V3_SUB_MKT_LEVEL의 신인 자리 대체) 위쪽 한도를
# max(기존 한도, 같은 나라 바로 위 리그 하한 − 4)로 넓힌다. 실측: 진로 시장 뒤 남은 유스 중 매년 약 1.4만 명이 두 리그 허용 범위
# 사이(예: 한국 K2 59~67 · K1 71~79 사이 68~70)에 걸려 어느 리그에도 못 들어감, 212개국 중 159개국에 공백.
VY_V3_MKT_GAP_FILL = False
# [2026-11-27 신민용+GPT 확정] 공백 메우기로 넓히는 폭의 최대값 — 새 상한 = max(기존, min(위 리그 하한 − 4, 기존 상한 + 이 값)).
# 공백이 1~3인 리그는 그대로 메우고, B급 4부(기존 상한 44 → 계산상 52)처럼 리그 표 자체의 큰 공백은 48까지만. None = 제한 없음.
VY_V3_MKT_GAP_FILL_MAX = 4
VY_V3_U21_MIN_ROOM = 2
VY_V3_U21_MAX = 20

# [2026-11-26 A안, 신민용+GPT 확정] 일반 유스 잠재력 하향 — 켜면 일반 등급(75%) 범위를 '가장 아래 산하팀 하한 −10 ~
# 하한 +2'(산하팀이 B팀 하나면 B팀 기준), 산하팀 없는 구단은 기존 범위 −8로 바꾼다. 우수·특급·현재 OVR은 그대로.
# VY_GEN_V3가 켜져 있을 때만 의미가 있다.
VY_V3_POT_NORMAL_LOW = False
# [2026-12-20 10-A] 산하팀(B·C팀) 보유 구단 유스 생성에 모구단 한 부 아래 리그 하한을 최소 기준으로 보장(15세 OVR 중심·
# 일반·우수 잠재력 범위). 특급·희귀 95+·75/20/5 비율 불변. 단독 적용은 보류였고 위 6판 검증 구성에 포함.
VY_V3_PARENT_FLOOR = True   # [2026-12-20 신민용 승인 — 켬, 6판 검증 구성과 일치]
VY_V3_NORMAL_LO = 10
VY_V3_NORMAL_HI = 2
VY_V3_NORMAL_NOAFF_SHIFT = 8
# [2026-11-27 신민용+GPT 확정] A안 보정 — 일반 유스 최종 잠재력 = max(추첨값, 15세 OVR + 이 값). 새 범위의 아래쪽이 15세
# OVR 분포와 겹쳐 일반 유스 30~45%가 15세에 잠재 ≤ OVR+2(사실상 성장 없음)가 되던 문제 대응. 범위 상한을 올리는 게 아니라
# 최소 성장 여지만 보장한다. 우수·특급에는 적용하지 않음. VY_V3_POT_NORMAL_LOW가 켜져 있을 때만(0이면 보정 없음).
VY_V3_NORMAL_MIN_GAP = 3

# [2026-11-26 B안, 신민용+GPT 확정] 일반 신인 와일드카드(잠재력 절대값 80~99 추첨) 확률을 출신 리그 성장 상한별로 —
# (상한 하한, 확률)을 위에서부터 판정: 80+ 1.5%(기존) · 70~79 0.5% · 70 미만 0.2%. 와일드카드가 나오면 추첨 범위는
# 기존 그대로. 유스 체계(V3)와 별개 스위치. 꺼짐이면 기존 1.5% 일괄.
POT_WILDCARD_BY_CAP = False
POT_WILDCARD_CAP_RATES = ((80, 0.015), (70, 0.005), (0, 0.002))
VY_V3_ENTRY_AGE = 15
# [2026-11-30 신민용+GPT 확정 — V3 희귀 95+ 복원, 실험 스위치: 기본 OFF] V3 유스 잠재력은 재능 단계 범위(특급 상한 = 모구단 1군
# 중앙값)라 95+가 구조적으로 안 나온다(원본은 유스 95+ 6시즌 약 250명: 명문은 성장 상한 높은 유스팀의 월드클래스 추첨 +
# 와일드카드, 하위 구단은 1.5% 와일드카드). 켜면 V3 유스를 만들 때마다 원본 유스 생성과 같은 추첨(모구단 명문 등급별 스타 확률
# ·포지션 가중치, 유스팀 자기 부수의 성장 상한, 일반 분기 1.5% 와일드카드)을 별도 시드 난수(월드 키·연도·유스팀·생성 순번)로
# 한 번 하고, 결과가 95 이상일 때만 max(V3 잠재력, 결과)로 바꾼다. 95 미만은 V3 그대로, 재능 단계·15세 OVR·V3 난수 흐름·
# 스카우팅은 그대로. 바뀐 선수는 vy3_rare95 표에 기록(검증용).
VY_V3_RARE95 = True   # [2026-12-01 본 게임 반영 — 10시즌 검증 통과 구성(EX) 기본 ON]

# [2026-12-01 신민용+GPT 확정 — 95+ 유스 외부 진출, 실험용 스위치: 기본 OFF] 켜면(유스 단독 모드일 때만) 오프시즌 B2 선발
# (1·2차 인원 보충)과 전 세계 외국인 정원 보정이 모두 끝난 뒤 youth_paths.run_exit95가 돈다: 18세+ 잠재 95+ 필드 유스 중 1년 이상 유스에 남은 선수(대기
# 기록 vy_exit_wait)를 다른 구단 성인 팀으로 보낸다. 목적지는 D 통과 + 성장 상한 ≥ 지금 유스팀(없으면 최악 데뷔선 S4·A3·B2·C~F1
# 이상), 모구단 나라 먼저 → 해외, 팀당 연 1명. 26명 고정 팀(강팀 오퍼 빈자리)·자기 모구단 체계·군팀·내 구단·예약 목적지 제외,
# 다른 구단 산하팀은 허용. 기존 B2 선발·자기 1군 조기 콜업은 그대로. False면 함수가 불리지 않아 예전과 100% 같다.
VY_EXIT95 = True   # [2026-12-01 본 게임 반영 — 10시즌 검증 통과 구성(EX) 기본 ON]

# [2026-10 신설, 신민용 확정 — 유스(리저브팀) 시스템 1차] 산하팀(teams.classification_status=
# 'AFFILIATE', parent_team_id 있음 — 837팀)을 실제 육성 단계로 바꾼다. 내 선수는 범위 밖(AI만).
#   YOUTH_AGE_RULES : 산하팀은 16~23세 중심, 시즌 시작 나이 기준 24세 이상은 팀당 YOUTH_OVERAGE_MAX명까지.
#       · 월드 생성: 산하팀 시작 나이를 YOUTH_SEED_AGE_WEIGHTS(17~23)에서 뽑되, 기존 분포로 뽑힌 24세+는
#         팀당 YOUTH_OVERAGE_MAX명까지만 그대로 둔다.
#       · 시즌 중 생성: 산하팀은 은퇴 대체 시장 영입을 하지 않고(유스는 사 오지 않고 키운다), 외국인 신인의
#         23~29세 완성형 전환(SEASON_FOREIGN_ADULT)도 하지 않는다 — 신인 나이(17~21) 그대로.
#       · 이적시장 목적지: 24세+ 선수는 예외 자리가 남은 산하팀에만 갈 수 있다(이적시장·정원 정리 매각).
#       · 오프시즌 연령 초과 정리(나이 먹기가 끝난 '다음 시즌 시작 나이' 기준): 24세+가 정원을 넘는 산하팀은
#         넘는 인원만 OVR 낮은 순으로 ① 모구단·윗 단계 승격 → ② 이적 → ③ 임대 → ④ 자유 이적(이적료 0,
#         은퇴 처리 아님) → ⑤ 한 시즌 보류. 각 단계는 받을 팀에 선수단 여유·포지션·외국인 정원·리그 수준이
#         맞을 때만. 그 뒤 산하팀이 최소 인원에 모자라면 그만큼만 신인(유스 영입)으로 채운다 — 나간 선수는
#         다른 팀으로 옮겨 간 것이라 1:1로 새로 만들면 세계 인원이 늘어난다.
#   YOUTH_PARENT_CAP: 산하팀의 23세 이하(다음 시즌 나이) 선수는 성장 상한을 모구단 리그 기준으로 올린다
#       (목표 = min(모구단 상한, 개인 잠재력)). 24세+ 예외 선수는 지금처럼 산하팀 리그 기준.
#   둘 다 False면 예전과 100% 동일(추가 난수·추가 조회 없음).
YOUTH_AGE_RULES = True
YOUTH_PARENT_CAP = True
YOUTH_MAX_AGE = 23
YOUTH_OVERAGE_MAX = 3
# [2026-10-31 변경, 신민용 확정: "새 월드 생성이든 시즌 중 생성이든 같은 규칙"] 산하팀(유스) 선수 생성 나이 분포 —
# 월드 생성(database._youth_seed_age)과 시즌 중 생성(ai_lifecycle._roll_newbie_age: 유스 신인 충원·은퇴 대체·스쿼드
# 보충)이 이 표 하나를 같이 쓴다. 생성 가능 나이는 16~23세, 24세 이상은 새로 만들지 않는다(기존 선수는 24세 이후에도
# 계속 뛴다 — 연령 초과 정리 규칙은 그대로). 예전: 월드 생성 17~23세 표(단, 일반 분포로 23세 이하가 나오면 그 나이를
# 그대로 써서 실제로는 이 표를 따르지 않았다) / 시즌 중 17~21세 균등.
YOUTH_SEED_AGE_WEIGHTS = {16: 5, 17: 5, 18: 15, 19: 15, 20: 18, 21: 17, 22: 13, 23: 12}
# [2026-10 신설, 신민용 확정 — 유스 월드 생성 17~23세] 리포트: "새 게임 시작했는데 유스팀에 29세가 있다".
# 실측(시드 12345 새 월드): 산하팀 837팀 전부 24세+를 정확히 3명씩(총 2,511명, 24~35세) 갖고 시작했다 —
# 기존 나이 분포(17~34세, 25세 봉우리)에서 24세+가 절반 넘게 나와 예외 자리 3개가 팀마다 금방 찬다.
# True면 월드 생성 때 산하팀은 전원 YOUTH_SEED_AGE_WEIGHTS(17~23세)로 뽑는다(24세+ 0명). 시즌 중
# 예외 규칙(YOUTH_OVERAGE_MAX)은 그대로다. 새 월드에만 적용되고 기존 세이브는 바뀌지 않는다.
# False면 예전과 100% 동일(난수 소비 순서 포함).
YOUTH_SEED_NO_OVERAGE = True
# [2026-10 신설, 신민용 확정 — 유스 2차: 오프시즌 연령 정리 개편] (ai_lifecycle._affiliate_age_cleanup)
#   · 24~25세: 팀당 YOUTH_OVERAGE_MAX명까지 잔류 — 어린 순(같으면 잠재력·OVR 높은 순)으로 남기고 나머지 정리.
#   · 26세 이상(YOUTH_HARD_OUT_AGE): 예외 자리와 무관하게 전원 정리(30세 이상 포함). 23세 이하는 나이로 정리 안 함.
#   · 경로: 모구단·윗 단계 승격(26세+는 모구단만) → 지역 탐색[지금 산하팀 나라 → 본국(국적이 다를 때) →
#     같은 대륙 다른 나라 → 전 세계] 각 지역 안에서 이적(여유폭 0→FIT) → 임대(24~25세만, LOAN) → 자유 이적(FREE)
#     → 넓힌 재탐색(전 세계, YOUTH_CLEANUP_WIDE_MARGIN, 탐색 상한 없음) → 그래도 없으면 은퇴(아카이브 후 삭제).
#     예전의 "한 시즌 보류"는 없다. 26세+는 임대하지 않는다(임대 종료 후 산하팀으로 돌아와 다시 정리 대상이 됨).
#   · 입구도 같은 규칙: 이적시장·정원 정리 매각·맞트레이드로 26세+가 산하팀에 들어오지 못한다.
#   False면 예전과 100% 동일.
YOUTH_CLEANUP_V2 = True
YOUTH_HARD_OUT_AGE = 26
YOUTH_CLEANUP_WIDE_MARGIN = 15
# 연령 초과 정리 — 받을 팀 조건
YOUTH_CLEANUP_FIT_MARGIN = 2        # 승격·이적: 받을 팀 주전 11번째 OVR − 이 값 이상이면 주전급
YOUTH_CLEANUP_LOAN_MARGIN = 5       # 임대
YOUTH_CLEANUP_FREE_MARGIN = 8       # 자유 이적(하위 리그로 가는 경우가 대부분이라 넉넉히)
YOUTH_POS_GROUP_CAP = {"GK": 3, "DF": 10, "MF": 10, "FW": 7}   # 받을 팀의 포지션 그룹이 이 이상이면 제외

# ── OVR 이력 연도 = 그 해 시즌 시작 값 ──────────────────────────
# [2026-10 신설, 신민용 확정: "1년 지나서 2001년 1주차가 되면 AI 선수들 새 OVR이 있잖아 — 이걸 2001년에
# 기록하면 되는 거 아님?"] 예전엔 Y시즌을 마친 오프시즌(성장·나이+1 직후)의 OVR을 "Y년" 행으로 남겨서,
# 게임 시작 때 깔아 둔 시작 연도 시드(그 해 시즌 시작 값)를 첫 오프시즌이 같은 칸에 덮어썼고, 화면의
# "Y년 OVR"은 사실 Y+1년 시즌 시작 값이었다. True면 오프시즌이 다 끝난 시점의 OVR을 "Y+1년" 행으로
# 남긴다(hist.ai_player_ovr_history·my_player_ovr_history) — 그래서 Y년 행 = Y년 시즌 시작 OVR,
# 시작 연도 시드도 그대로 남는다. 은퇴자는 오프시즌 끝에 이미 없으므로 은퇴 다음 해 행이 안 생긴다
# (경력 연수·마지막 연도 그대로). 복무 중인 선수는 예전처럼 기록하지 않는다.
# 게임 로직 영향 없음 — 이 표를 읽는 경기·이적·선발 로직이 없다(intl_engine._intl_form_adjustments가 같은
# 연도로 맞춰 읽게 짜여 있지만 지금은 아무 데서도 부르지 않는다). 두 시드 10시즌 실측: True/False의
# 세계 상태가 매 시즌 완전히 같았다. 기록실 화면(world_browser)만 이 스위치를 보고 읽는 연도를 맞춘다.
# False면 예전과 100% 동일(화면은 world_browser가 1년 당겨 읽어 같은 의미로 보여준다).
OVR_HIST_SEASON_START = True

# ── 주발 ────────────────────────────────────────────────────
# [2026-09 신설, 신민용 확정: "주발을 설계해둘려고 — 이 주발에 따라
# 월드컵이나 팀에서 포지션 배정될 때 되는거야"] 주발은 단순 표시값이
# 아니라 포지션 배정의 입력값이다. 그래서 전역 단일 분포(현실 인구
# 비율 오른발 75/왼발 20)를 쓰면 안 된다 — 그러면 전 세계 LB의 75%가
# 오른발이 돼서 "자연스러운 LB"가 오히려 희귀해지고, 배정 페널티가
# 상시로 걸린다. 생성 포지션별로 편향을 주어 선수 풀 자체를
# LB→왼발 중심 / RB→오른발 중심으로 형성한다.
#
# 편향을 줘도 반대발은 충분히 생긴다 — 25%면 풀백 규모(전체의 약 20%,
# 실측 26,516+26,570명) 기준으로 반대발 풀백이 1만 명대로 나온다.
#
# 윙어(LW/RW)는 일부러 중앙과 같은 기본 분포를 쓴다. 인버티드 윙어
# (LW+오른발)는 현대 축구에서 표준에 가까운 정상 자원이라, 주발이
# LW/RW를 결정하는 게 아니라 배정 시 sub_role과 함께 평가된다
# (formation_logic의 주발 보정 참고).
FOOT_LEFT  = "왼발"
FOOT_RIGHT = "오른발"
FOOT_BOTH  = "양발"
FEET = (FOOT_LEFT, FOOT_RIGHT, FOOT_BOTH)

# {생성 포지션: (왼발, 오른발, 양발)} — 가중치(합 100 기준이지만 합이
# 달라도 비율로 정규화된다). 여기 없는 포지션은 FOOT_DIST_DEFAULT.
#
# [2026-10 개정, 신민용 확정: "주발이 포지션이랑 안 맞는다 — LB인데 오른발이
# 뜨기도 한다"] 처음 분포는 LB/RB만 70/25로 기울이고 나머지(GK·CB·중앙·
# 윙어)는 전부 기본값 20/75/5를 써서, 오른발 LB가 25%나 되고 RW는 75%가
# 오른발(표의 "왼발 또는 오른발"과 반대), 중앙 자원은 왼발 20%에 양발 5%뿐
# 이었다. 신민용 확정 표로 포지션별 분포를 전부 명시한다:
#   GK 양발 가능/오른발 우세 · CB 왼쪽(LCB)=왼발/오른쪽(RCB)=오른발 —
#   게임엔 CB 하나뿐이라 풀 자체에 왼발 CB를 충분히 두고 슬롯 배치에서
#   왼쪽 CB 자리로 보낸다(formation_logic._order_cb_by_foot) · LB 왼발 ·
#   RB 오른발 · 중앙(CDM/CM/CAM/ST/CF) 오른발/양발 · LW 오른발 또는 왼발 ·
#   RW 왼발 또는 오른발(인버티드 우세, 양쪽 다 정상).
# 기존 세이브는 database._migrate_foot_distribution_v2가 1회 다시 뽑는다
# (내 선수는 제외 — 사용자가 키우는 캐릭터라 건드리지 않음).
FOOT_DIST_BY_POS = {
    "GK":  (10, 70, 20),
    "CB":  (40, 55, 5),
    "LB":  (90, 5, 5),  "LWB": (90, 5, 5),
    "RB":  (5, 90, 5),  "RWB": (5, 90, 5),
    "CDM": (10, 75, 15), "CM": (10, 75, 15), "CAM": (10, 75, 15),
    "ST":  (10, 75, 15), "CF": (10, 75, 15),
    "LW":  (35, 60, 5),  "LM": (35, 60, 5),
    "RW":  (60, 35, 5),  "RM": (60, 35, 5),
}
# 위 표에 없는 포지션(예외적인 값) 폴백 — 중앙 자원과 같은 분포.
FOOT_DIST_DEFAULT = (10, 75, 15)

# 슬롯이 "그 쪽 발"을 요구하는지. 풀백 계열만 요구하고, 윙어는 요구하지
# 않는다(인버티드가 정상이라서). 중앙/GK는 애초에 좌우 개념이 없다.
# {슬롯 포지션: 그 슬롯에 자연스러운 발}
FOOT_SIDED_SLOTS = {
    "LB": FOOT_LEFT,  "LWB": FOOT_LEFT,
    "RB": FOOT_RIGHT, "RWB": FOOT_RIGHT,
}
# 윙어 슬롯 — 반대발이어도 페널티가 없고, sub_role이 "인버티드"면
# 오히려 소폭 보너스를 받는 자리.
FOOT_INVERTED_SLOTS = {
    "LW": FOOT_LEFT, "LM": FOOT_LEFT,
    "RW": FOOT_RIGHT, "RM": FOOT_RIGHT,
}

# [2026-09 신설, D단계 실측 전 잠정값 — 아직 확정치가 아니다] 주발
# 미스매치 페널티와 인버티드 보너스. 두 값 모두 0이면 주발 보정이
# 완전히 무동작이 되도록 formation_logic이 조기 반환하므로, 같은 월드
# A/B의 OFF 기준선을 이 상수만으로 만들 수 있다.
#
# 이 값이 곧 "언제 반대발 대신 실력을 택하는가"의 경계다 —
# 유효 적합도 = OVR × (1 - 포지션 미스매치) × (1 - 주발 미스매치)
# 이므로, 왼쪽 풀백 슬롯에서 OVR 90 오른발과 OVR 60 왼발이 뒤집히는
# 지점은 90 × (1-P) = 60, 즉 P ≈ 0.333이다. 너무 작으면 주발이 장식이
# 되고, 너무 크면 OVR 높은 반대발 선수를 부당하게 밀어낸다 —
# 그래서 이론값으로 박지 않고 D단계에서 같은 월드 A/B로 골랐다.
#
# [D단계 실측 확정, 7시즌 월드 11,399팀 · 신민용 확정] 0.05~0.35를
# 같은 월드에서 sweep한 결과 0.15가 교환비가 꺾이는 무릎이었다:
#   P      반대발   선발OVRΔ  포지션rankΔ  한계효율(반대발%p/OVR)
#   OFF    31.3%     —          —
#   0.05   15.7%   -0.014    -0.0548        1107
#   0.10   13.0%   -0.027    -0.0520         215
#   0.15   10.9%   -0.044    -0.0516         124   <- 채택
#   0.25    8.7%   -0.074    -0.0512          73
#   0.35    7.8%   -0.090    -0.0511          56
# 0.10->0.15는 반대발 2.1%p를 OVR 0.017에 사지만, 0.15->0.25는 2.2%p에
# 0.030을 쓴다. 안전성도 확인됐다 — 교체 시 희생 OVR 중앙값 3,
# 30 이상 희생 0건(P=0.50에서도 0건), 벤치 평균 OVR은 오히려 +0.040.
# 포지션 rank가 같이 개선되는 건 벤치 교환이 "LB 슬롯에 CB가 서 있고
# 진짜 LB가 벤치에 앉아 있던" 배정까지 같이 고치기 때문이다.
#
# [축 분리] 포지션 미스매치(POSITION_MISMATCH_PENALTY)와 합치지 않는다.
# "LB 슬롯에 RB 선수"(포지션 미스매치)와 "LB 슬롯에 오른발 LB"(주발
# 미스매치)는 서로 다른 현상이고, 신체특징 '다재다능'은 앞쪽만 면역이다
# (뒤쪽의 면역은 '양발'이 맡는다 — 축을 겹치지 않게 유지한다).
FOOT_MISMATCH_PENALTY = 0.15
# [2026-10 신설, 신민용 확정 — 5번 ③] 포지션 거리 단계 감점(POSITION_TIER_PENALTY_ENABLED)이 들어간 뒤 반대발
# 감점이 겹치는 불이익을 줄인다 — 풀백·윙백 자리(LB·LWB·RB·RWB) 반대발 감점 15% → 10%. 적용 범위는 위 감점과
# 같다(formation_logic.foot_fit_mult — AI 최적 배치·선발 전력·주발 교환). 부포 획득의 주발 조건은 그대로.
# False면 예전 FOOT_MISMATCH_PENALTY(15%) 그대로.
# [2026-10 채택, 0.10 확정] 10시즌 × 2시드: 고OVR 벤치 594→475 / 569→473, 반대발 풀백·윙백 선발 0.36→2.04% /
#   0.37→1.78%, 선발 평균 OVR·득점 사실상 동일. 비교한 12%는 777에서 벤치 감소 −6%에 그쳐 탈락. OFF = 기준선 동일.
FOOT_PENALTY_V2_ENABLED = True
FOOT_MISMATCH_PENALTY_V2 = 0.10
FOOT_INVERTED_BONUS = 0.03
# [2026-11-17 신설, 신민용 확정 — 주포 우선] 풀백·윙백 자리(LB·LWB·RB·RWB)의 주발 반영을 "주포 → OVR → 주발" 순서로
# 바꾼다(위 FOOT_MISMATCH_PENALTY_V2 비율 감점을 대체 — formation_logic._slot_value).
#   · 그 자리가 선수의 주포면: 주발 감점 없음. 반대발이면 최종 자리 점수에서 FOOT_MAIN_POS_TIEBREAK점만 뺀다(보조
#     요소 — 점수 차이가 이보다 작을 때만 결과를 바꾼다. 정수 OVR이면 사실상 OVR이 같을 때).
#   · 주포가 아닌 자리(부포·이웃 포지션)면: 포지션 감점 위에 반대발일 때만 FOOT_OFFPOS_PENALTY 비율을 더 곱한다
#     (그 자리가 요구하는 주발과 실제 주발이 반대일 때만 — 양발·미배정은 면제).
#   · 윙어(인버티드 가산)·중앙 자리는 예전 그대로(foot_fit_mult).
FOOT_MAIN_POS_TIEBREAK = 0.5
FOOT_OFFPOS_PENALTY = 0.03
# [2026-09 확정, D단계 실측] 선발 11명과 벤치 사이의 교환까지 허용한다.
# 꺼져 있으면 주발 보정은 이미 뽑힌 11명 안에서의 자리 교환만 하는데,
# 그때는 손해 없는 교환만 일어나 OVR/포지션 적합도가 전혀 안 바뀌는
# 대신 반대발도 19.2%까지밖에 안 내려간다(실측). 켜야 "OVR 90 오른발
# LB를 빼고 OVR 60 왼발 LB를 넣을 것인가" 같은 진짜 트레이드오프가
# 생기고, 그때 비로소 FOOT_MISMATCH_PENALTY 값이 결과를 가른다 —
# 경계는 (선발 OVR) x (1 - P) = (벤치 OVR)이다.
FOOT_BENCH_SWAP = True

# [2026-09 신설, 신민용 리포트: "AI 이적시장이 포지션을 안 보고 사고팔아
# 팀 편중이 심하다"] formation_logic.position_sell_weight / position_demand_
# weight를 ai_lifecycle._do_one_transfer_cached에 연결할 때 쓰는 강도
# 계수다. 두 함수가 돌려주는 원래 배율(raw)을 그대로 쓰지 않고
#     적용배율 = 1.0 + STRENGTH x (raw - 1.0)
# 로 희석해서 쓴다 — 0.0이면 기능 꺼짐(기존과 100% 동일), 1.0이면
# 두 함수 정의 그대로의 전력. "처음부터 강하게 적용하지 말 것"이라는
# 확정 지침에 맞춰 중간값에서 출발한다. 두 함수 자체는 안 건드린다.
#   sell  : mover(누가 팔리는가) 가중치 — 과잉 포지션은 더 잘 팔리고
#           목표에 맞거나 부족한 포지션은 덜 팔린다.
#   demand: 목적지(어느 팀이 사는가) 가중치 — 그 포지션이 부족한 팀이
#           더 적극적으로 사러 간다.
POSITION_SELL_STRENGTH = 1.0
POSITION_DEMAND_STRENGTH = 1.0




# 감독 관계 벤치 확률
BENCH_BY_RELATION = [(15,0.30),(10,0.50),(5,0.70),(0,0.90)]

# ════════════════════════════════════════════════════════════════
# 노화 시스템 (재능 티어 × 나이구간 × 스탯계열 차등)
# ════════════════════════════════════════════════════════════════
# 설계 원칙:
#   1) 재능 티어별로 '나이구간 연간 OVR 낙폭'을 직접 지정한다(아래 표).
#      - 28세까지 유지, 29세부터 하락 시작, 나이 들수록 가속.
#      - 재능 높을수록 황혼기가 길다(월클은 40대에도 정상급, 범부는 30대 중반 급락).
#   2) 그 낙폭을 스탯 계열 비중으로 분배한다(AGING_GROUP_WEIGHT).
#      - 신체(speed/stamina/...)가 가장 빨리·많이 빠지고,
#      - 기술(shooting/passing/...)은 늦게·완만히,
#      - 멘탈(mental/confidence/...)은 유지(원칙적으로 안 깎음).
#   3) 노화는 _max(천장)뿐 아니라 '현재 스탯'도 직접 깎는다.
#      → 고강도 훈련으로 일부 상쇄되지만 노화 하락분을 다 메우진 못한다
#        (28세 86이 31세에 86 유지 불가). 훈련 회복은 _process_training 이 담당.
#
# 목표 곡선(피크 OVR 86 기준, 훈련회복 포함 실측 — 멘탈 노화 도입 후):
#   목표 곡선 (전성기 OVR 중간값 기준, 범위폭 7):
#   worldclass(98): 29→97  31→96  34→92  37→88  40→80  43→68
#   elite(91):      29→89  31→85  34→77  37→67  40→56  43→47
#   pro(82):        29→78  31→72  34→62  37→53  40→44  43→37
#   semipro(73):    29→68  31→59  34→46  37→37  40→25  43→15
#   ordinary(64):   29→58  31→48  34→37  37→25  40→15  43→8

# [티어별 나이구간 연간 OVR 낙폭] (start_age, end_age, drop_per_year)
#   29세부터 적용. 28세 이하는 낙폭 0(노화 없음).
#   낙폭이 클수록 빠르게 쇠퇴 → 하위 티어일수록 30대 초반에 사실상 도태.
#   팀 오퍼가 없어 자연 은퇴하는 구조 (강제 은퇴 없음).
#
# [2026-08 확장, 신민용 리포트: "50세까지 뛰니 일부 스탯(117)만 멈춰있고
# 일부(40)만 바닥을 친다"] 두 가지 버그가 겹쳐 있었다:
#   버그1) 이 표가 41~45세 구간까지만 정의돼 있어서, 46세부터는 그 어떤
#          구간에도 안 걸려 annual_drop이 조용히 0으로 떨어졌다(노화 정지).
#          → 46~50/51~55/56+ 구간을 모든 등급에 추가하고, 그래도 정의
#          범위를 넘는 나이는 게임_engine._end_of_season의 안전장치가
#          마지막 구간 값을 계속 적용한다(구조적으로 0이 될 수 없음).
#   버그2) 재능 등급이 실제론 9단계(god/worldclass/superstar/elite/pro/
#          semipro/amateur/ordinary/untalented)인데 이 표는 옛 5단계만
#          있었다 — god/superstar/amateur/untalented는 이 표에 키가 없어
#          매번 조용히 AGING_DECLINE["pro"]로 폴백됐다(가장 재능있는
#          god이 중간 등급 pro와 같거나 더 빨리 늙는 역전 현상). 9단계
#          전부에 키를 채워서 해결한다 — worldclass는 기존 검증값을
#          그대로 보존, superstar/amateur/untalented는 이번에 새로
#          채웠다(god과 동일하게 실전 미검증 추정치).
#
# [등급별 노화 내성 위계] god(가장 느림) > worldclass > superstar > elite
# > pro > semipro > amateur > ordinary > untalented(가장 빠름) — 다만
# 매 구간마다 아래 등급이 반드시 더 큰 값이어야 하는 건 아니고(기존
# 검증값의 구간별 비단조 구간은 그대로 보존), 전체적인 추세만 이 순서를
# 따른다. pro/ordinary가 41~45세에 우연히 같은 값(2.33)인 것은 기존
# 검증값이라 그대로 뒀다 — amateur/untalented처럼 이번에 새로 만든
# 자리만 겹치지 않게 분리했다.
AGING_DECLINE = {
    # [2026-08 v3.5 재설계, 신민용 확정: "신급도 노화가 덜해야 한다 —
    # 40대에도 OVR90 이상. 100은 월드클래스 최상위(WC_TOP)와 비슷한
    # 수준이면 되고, 신급만의 차이는 talent_cap이 105까지 열려있다는
    # 것"] 예전 god 낙폭은 사실상 worldclass보다 딱 두 배 정도만
    # 완만한 수준이라("40대인데 체력이 80일 때가 있다" 버그를 잡은
    # AGING_PHYSICAL_AGE_CAP과 겹치면) peak100 ST가 40세에 81, 45세에
    # 63까지 떨어졌다 — "신급"이라는 이름에 안 맞게 가팔랐다. 아래
    # 표는 실제 시뮬레이션(calc_ovr 그대로 재현)으로 "peak100 ST가
    # 40대 내내 90 안팎을 유지"하도록 다시 잡은 값 — 신체 계열 낙폭이
    # 압도적 비중(1.35)이라 아래 AGING_PHYSICAL_AGE_CAP_GOD(신급 전용
    # 완만한 신체 상한)과 반드시 같이 적용해야 이 목표가 나온다(둘 중
    # 하나만 바꾸면 부족함 — 실측으로 확인됨).
    "god":         [(29,31,0.20),(32,34,0.30),(35,37,0.40),(38,40,0.50),(41,45,0.55),
                     (46,50,0.70),(51,55,1.00),(56,999,1.50)],
    "worldclass":  [(29,31,1.00),(32,34,1.33),(35,37,1.33),(38,40,2.67),(41,45,4.00),
                     (46,50,5.00),(51,55,6.00),(56,999,7.00)],
    # [2026-12-20 10단계] superstar(90~94) = worldclass와 예전 superstar의 중간, topclass(83~89) = 예전 superstar(84~91) 값
    "superstar":   [(29,31,1.25),(32,34,1.67),(35,37,1.82),(38,40,2.94),(41,45,3.75),
                     (46,50,4.50),(51,55,5.25),(56,999,6.00)],
    "topclass":    [(29,31,1.50),(32,34,2.00),(35,37,2.30),(38,40,3.20),(41,45,3.50),
                     (46,50,4.00),(51,55,4.50),(56,999,5.00)],
    # [2026-08 v3.5 재조정, 신민용+검토 확정: "elite~untalented 6개 등급이
    # 전부 38~40세에서 튀어 올랐다가 41세부터 오히려 낙폭이 다시 작아지는
    # 들쭉날쭉한 곡선이다 — god/WC_TOP처럼 매끄럽게 증가해야 자연스럽다"]
    # 29~40세 구간은 이번엔 그대로 두고(별도 논의 대상), 41세 이후 4구간만
    # (a) 각 등급 안에서 41→46→51→56이 항상 증가하고 38~40 값보다도 항상
    # 크도록, (b) superstar<elite<pro<semipro<amateur<ordinary<untalented
    # 순서가 41세 이후 모든 구간에서 유지되도록 다시 잡았다.
    "elite":       [(29,31,2.00),(32,34,2.67),(35,37,3.17),(38,40,3.83),(41,45,4.20),
                     (46,50,4.60),(51,55,5.00),(56,999,5.50)],
    "pro":         [(29,31,3.00),(32,34,3.33),(35,37,3.00),(38,40,3.00),(41,45,4.80),
                     (46,50,5.30),(51,55,5.80),(56,999,6.40)],
    "semipro":     [(29,31,4.50),(32,34,4.33),(35,37,3.00),(38,40,4.17),(41,45,5.40),
                     (46,50,6.00),(51,55,6.60),(56,999,7.30)],
    "amateur":     [(29,31,4.80),(32,34,4.00),(35,37,3.80),(38,40,3.80),(41,45,5.80),
                     (46,50,6.40),(51,55,7.00),(56,999,7.70)],
    "ordinary":    [(29,31,5.00),(32,34,3.67),(35,37,4.17),(38,40,3.33),(41,45,6.20),
                     (46,50,6.80),(51,55,7.40),(56,999,8.10)],
    "untalented":  [(29,31,5.50),(32,34,4.50),(35,37,4.50),(38,40,3.80),(41,45,6.60),
                     (46,50,7.30),(51,55,8.00),(56,999,8.80)],
}
# worldclass 중 talent_cap 98+ 는 더 완만한 곡선 적용
# worldclass 중 talent_cap 98+ 는 더 완만한 곡선 적용
# [2026-08 v3.5 재조정, 신민용+검토 확정: "God 100(인간 최상위)과 WC 99가
# 전성기는 비슷한데 40대부터 WC만 갑자기 훨씬 빨리 늙는 건 이상하다"]
# 예전 값은 40세 79 → 45세 59로 5년 만에 20이 빠지는 등, God 100(40세
# 90→45세 83, 7 하락)과 격차가 너무 벌어졌다. "God 100=인간 최상위 /
# WC 99=그보다 조금 빠르게 늙지만 노장 커리어는 가능 / God 105=인간
# 한계를 초월"이라는 3단 계층이 서게 실측 기반으로 다시 잡았다(신체
# 상한은 기존 AGING_PHYSICAL_AGE_CAP 그대로 재사용 — god과 달리 WC는
# 전용 상한 없이도 목표 곡선에 도달함).
AGING_DECLINE_WC_TOP = [(29,31,0.70),(32,34,0.90),(35,37,1.20),(38,40,1.60),(41,45,2.10),
                        (46,50,2.90),(51,55,3.40),(56,999,4.30)]
AGING_WC_TOP_OVR = 98   # 이 전성기 OVR 이상인 worldclass 는 wc_top 곡선 적용

# [2026-12-01 신설, 신민용 확정 방향 — 내 선수 노화 "A안 모양"] 위 표들은 등급마다 3년 단위라 35~37이 32~34와 같거나
# (worldclass), 오히려 작고(pro 이하), 38세 이후 가속이 약했다. 모양만 바꾼다 — 나이별 배수(AGING_PROFILE_A) ×
# 등급 기준값(AGING_BASE_A): 29~30 0.3 · 31~33 0.5(완만) → 34~35 1.0(본격 노쇠) → 36~37 1.1 → 38세부터 1.3/1.5/1.7/
# 1.9/2.1/2.3/2.5(매년 가속) → 45~50 2.8 · 51~55 3.2 · 56+ 3.6. 기준값 = 예전 표의 29~40세 누적 낙폭 ÷ 10.8(같은 구간
# 배수 합) — 40세까지의 총 낙폭은 예전 표와 같게 두고(신급 40대 높은 OVR·등급 위계·월클 3단계 위계 유지) 모양만
# 바꾼다. ordinary는 amateur보다 빠르게(예전 위계) 되도록 4.65. 꺼지면 예전 표 그대로.
MY_AGING_CURVE_A = True
AGING_PROFILE_A = [(29, 30, 0.3), (31, 33, 0.5), (34, 35, 1.0), (36, 37, 1.1), (38, 38, 1.3), (39, 39, 1.5),
                   (40, 40, 1.7), (41, 41, 1.9), (42, 42, 2.1), (43, 43, 2.3), (44, 44, 2.5), (45, 50, 2.8),
                   (51, 55, 3.2), (56, 999, 3.6)]
# [2026-12-20 10단계] superstar 2.13(worldclass 1.76과 예전 superstar 2.50의 중간) · topclass 2.50(예전 superstar 값)
AGING_BASE_A = {"god": 0.39, "wc_top": 1.22, "worldclass": 1.76, "superstar": 2.13, "topclass": 2.50, "elite": 3.24, "pro": 3.43,
                "semipro": 4.44, "amateur": 4.56, "ordinary": 4.65, "untalented": 5.08}


# [2026-12-01 신민용 확정 — 신급 노쇠 기준] 신급은 위 배수표 대신 "전성기 최고 능력치 대비 누적 하락량(훈련 회복 제외)"
# 30세 0 · 35세 −2 · 37세 −4 · 40세 −7 · 42세 −11 · 45세 −17 · 47세 −22 · 49세 −28 을 그대로 연간 낙폭으로 나눈 표
# (매년 같거나 커지게 — 31~32 0.3, 33 0.4, 34~35 0.5, 36~40 1.0, 41~45 2.0, 46~47 2.5, 48~49 3.0, 이후 0.5씩).
# 낙폭은 OVR 단위 기준값이고, 능력치 계열 배분(신체 > 기술 > 멘탈)·포지션 배수는 기존 그대로 적용된다.
# 신급 신체 상한(AGING_PHYSICAL_AGE_CAP_GOD)도 전성기 기준으로 옮긴다(game_engine._god_phys_cap) — 105 신급이 100보다 더
# 깎이지 않게.
MY_AGING_GOD_REL_CAP = True
AGING_GOD_A = [(29, 30, 0.0), (31, 32, 0.3), (33, 33, 0.4), (34, 35, 0.5), (36, 40, 1.0), (41, 45, 2.0),
               (46, 47, 2.5), (48, 49, 3.0), (50, 51, 3.5), (52, 53, 4.0), (54, 999, 4.5)]


def aging_decline_table_a(key):
    """A안 연간 낙폭 표 [(시작 나이, 끝 나이, 낙폭)] — key: 재능 등급 또는 "wc_top"."""
    if key == "god":
        return list(AGING_GOD_A)
    b = AGING_BASE_A.get(key, AGING_BASE_A["pro"])
    return [(a0, a1, round(b * m, 3)) for a0, a1, m in AGING_PROFILE_A]

# [스탯 계열별 노화 비중] 연간 낙폭을 계열에 차등 분배.
#   신체 > 기술 > 멘탈. 평균이 1.0이 되도록 내부에서 정규화해 쓴다.
AGING_GROUP_WEIGHT = {
    "physical":  1.35,   # 신체: 가장 빨리·많이
    "technical": 0.70,   # 기술: 늦게·완만히
    "mental":    0.45,   # 멘탈: 가장 느리게(하지만 노화함)
}
# [예외] ordinary/semipro 는 노년(41세+)에 멘탈도 일부 깎인다.
AGING_LIMITED_LATE_MENTAL = {"age": 41, "weight": 0.55}

# [포지션별 노화 속도 배수] 윙/공격은 빨리, 수비/GK는 천천히 늙는다.
#   (현실: 윙어는 26세 부근 피크 후 빠르게 쇠퇴, 센터백·GK는 31세까지 정점 유지)
#   [수정] 멘탈 노화 도입(weight 0→0.45)으로 전 포지션이 더 깎이게 되어,
#   가장 늦게 늙어야 할 GK 배수를 0.72→0.50으로 낮춰 목표 곡선(37세 80, 40세 76)에 맞춤.
AGING_POS_MULT = {
    "LW":1.20, "RW":1.20, "ST":1.12, "CF":1.12,
    "CAM":1.0, "CM":1.0,  "LM":1.05, "RM":1.05,
    "CB":0.82, "LB":0.88, "RB":0.88, "GK":0.62,
}

# [노화 하한선] 스탯이 노화로 떨어져도 이 값 밑으론 안 내려간다(바닥).
#   재능 무관 절대 하한. (범부 노년 멘탈 하락 시에도 이 밑으론 안 감)
AGING_STAT_FLOOR = 40

# [2026-08 신설, 신민용 리포트: "40대인데 체력이 80일 때가 있다"]
# 시뮬레이션 검증(god/worldclass 등급 × GK) 결과, AGING_DECLINE 자체는
# 등급별로 잘 갈려있지만, 신체 계열(PHYSICAL_STATS)에 GK 포지션 배수
# (0.62, 전 계열 공통 적용)까지 겹치면 40세에도 스태미나가 80까지 남는
# 비현실적인 경우가 실제로 나온다 — GK가 판단력/포지셔닝을 오래 유지하는
# 건 현실적이지만, 스프린트 능력 같은 신체 스탯까지 그만큼 안 늙는 건
# 과하다. 그렇다고 AGING_DECLINE이나 AGING_POS_MULT 전체를 건드리면
# (기존에 검증된 등급별/계열별 곡선 전부가 다시 영향받아) 부작용이 크므로,
# 신체 스탯 4종에만 나이별 "절대 상한"을 별도로 하나 더 얹는다 — 등급/
# 포지션이 뭐든 이 나이가 되면 신체 스탯은 이 값을 절대 못 넘는다.
# (기술/멘탈 스탯은 전혀 안 건드림 — GK가 노년까지 판단력으로 버티는
# 특성은 그대로 유지된다.) 엘리트 이하 등급은 이미 이 상한보다 한참
# 먼저 자연 하락으로 바닥을 찍어서 실질적 영향이 없고, god/worldclass
# 최상위권에서만 체감된다(시뮬레이션 검증: god GK 스태미나 40세
# 80.1→73.7, 다른 등급/포지션은 변화 없음).
AGING_PHYSICAL_AGE_CAP = [
    (35, 37, 86), (38, 40, 78), (41, 43, 68),
    (44, 46, 58), (47, 49, 50), (50, 52, 44), (53, 999, 40),
]

def get_physical_age_cap(age):
    """나이에 해당하는 신체 스탯 상한을 반환. 정의된 구간 밖(35세 미만)이면
    None(상한 없음 — 그 나이는 AGING_DECLINE 자연 하락만으로 충분함)."""
    for a0, a1, cap in AGING_PHYSICAL_AGE_CAP:
        if a0 <= age <= a1:
            return cap
    return None

# [2026-08 v3.5 신설, 신민용 확정: "신급은 40대에도 OVR90 이상"] 위
# AGING_PHYSICAL_AGE_CAP은 전 등급 공통 상한이라, god 등급도 41세부터
# 신체 스탯이 68로, 47세부터는 50으로 강제로 눌린다 — AGING_DECLINE만
# 아무리 완만하게 해도 이 공통 상한 때문에 결국 신체 계열(가중치 1.35,
# 가장 큰 비중)이 여기 막혀서 OVR이 목표만큼 안 나온다(실측으로 확인:
# god 낙폭만 완화하고 이 상한을 그대로 두면 peak100 ST가 45세에 84에
# 그침). worldclass의 AGING_DECLINE_WC_TOP과 같은 원리로, god 등급만
# 별도의 훨씬 완만한 신체 상한을 쓴다 — game_engine.py의 나이 처리
# 루프에서 tier=="god"일 때만 이 표를 대신 참조한다.
AGING_PHYSICAL_AGE_CAP_GOD = [
    (35, 37, 95), (38, 40, 92), (41, 45, 88),
    (46, 50, 84), (51, 55, 78), (56, 999, 70),
]

def get_physical_age_cap_god(age):
    """god 등급 전용 신체 스탯 상한(get_physical_age_cap과 동일한 형식)."""
    for a0, a1, cap in AGING_PHYSICAL_AGE_CAP_GOD:
        if a0 <= age <= a1:
            return cap
    return None

# 팬수 기본값
BASE_FANS = {
    "S":{1:500000,2:50000,3:500},
    "A":{1:300000,2:30000,3:300},
    "B":{1:200000,2:20000,3:200},
    "C":{1:100000,2:10000,3:100},
    "D":{1:50000, 2:5000, 3:50},
    "E":{1:20000, 2:2000, 3:20},
    "F":{1:50000, 2:25000,3:500},
}
AFRICA_FAN_MULT = 10

# [2026-08 신설, 신민용 요청] 대회 주기를 GAME_START_YEAR에 고정 하드코딩된
# 절대 연도(2001/2002/2003/2004) 대신, 실제 월드컵 캘린더 기준으로 계산한다.
# 예: GAME_START_YEAR=1990이면 실제로 1990년이 월드컵 해이므로 WC_START_YEAR도
# 1990. GAME_START_YEAR=2005면 실제 다음 월드컵은 2006년이므로 WC_START_YEAR=
# 2006. WC_ANCHOR_YEAR=2002는 "실제 월드컵이 열린 해"이기만 하면 되고(4년
# 주기이므로 1930/1990/2002 등 어느 실제 월드컵 해를 기준으로 잡아도 결과는
# 동일 — mod 4 위상이 같음), 기존 GAME_START_YEAR=2000 세이브의 WC_START_YEAR=
# 2002를 그대로 보존하도록 2002를 앵커로 쓴다.
#
# 대륙컵/클럽월드컵/지역컵(유로 포함)은 월드컵과 매년 겹치지 않도록 서로
# 다른 위상(mod 4)으로 설계돼 있다(월드컵=+0, 클럽월드컵=+1, 대륙컵=+2,
# 지역컵=+3) — 이 상대 오프셋 자체가 스케줄 무충돌을 보장하는 핵심이라,
# 각자 독립적인 "실제 역사" 앵커를 따로 잡지 않고 WC_START_YEAR를 기준으로
# 파생시킨다(클럽월드컵은 intl_engine.py에서 이미 WC_START_YEAR+1로 파생
# 중이었음 — 대륙컵/지역컵도 동일한 방식으로 통일).
def get_next_tournament_year(start_year, base_year, cycle):
    """base_year를 기준으로 한 cycle년 주기 대회 중, start_year 이후(포함)
    가장 이른 개최 연도를 반환한다. base_year가 start_year보다 미래여도
    과거여도(예: 실제 앵커=2002인데 GAME_START_YEAR=1980처럼 앵커 이전)
    항상 '실제 대회 주기표'상의 연도가 정확히 나온다 — 순수 모듈러 연산이라
    방향에 상관없이 위상(phase)만으로 판단한다. (파이썬 %는 음수에도 항상
    [0, cycle) 범위의 값을 주므로 start_year가 base_year보다 훨씬 과거여도
    올바르게 동작 — 예: get_next_tournament_year(1980, 2002, 4) == 1982,
    get_next_tournament_year(1990, 2002, 4) == 1990.)"""
    diff = (start_year - base_year) % cycle
    if diff == 0:
        return start_year
    return start_year + (cycle - diff)


# [2026-08 버그수정, 신민용 리포트: "GAME_START_YEAR=2000인데 2000년에
# 대륙컵 없이 빈 해로 시작한다"] 예전엔 CONTINENTAL_START_YEAR를
# "WC_START_YEAR + 2"로 WC에서 파생시켰는데, 이게 틀렸다 — WC_START_YEAR
# 자체가 이미 "GAME_START_YEAR 이후 가장 가까운 WC 해"로 계산된 값이라,
# 여기에 +2를 더하면 대륙컵 앵커(2004) 기준으로 GAME_START_YEAR에 더 가까운
# 해(예: GAME_START_YEAR=2000이면 2004보다 4년 이른 2000 자체가 이미 같은
# 위상)를 그냥 지나쳐버린다. 4개 대회(월드컵/클럽월드컵/대륙컵/지역컵) 전부
# 서로 다른 실제 앵커 연도를 기준으로 "GAME_START_YEAR 이후 가장 가까운
# 해"를 각자 독립적으로 계산해야 한다 — 앵커 4개가 서로 다른 위상(mod 4)에
# 있기만 하면(2001,2002,2003,2004 → 각각 1,2,3,0) 겹칠 일이 없으므로 굳이
# 서로에게서 파생시킬 이유가 없다.
WC_INTERVAL       = 4
WC_ANCHOR_YEAR    = 2002   # 실제 월드컵이 열린 해(앵커) — 어느 실제 해를 써도 무방(4년 주기 위상 동일)
WC_START_YEAR     = get_next_tournament_year(GAME_START_YEAR, WC_ANCHOR_YEAR, WC_INTERVAL)

CWC_INTERVAL      = 4
CWC_ANCHOR_YEAR   = 2003   # 월드컵 다음 해(위상: WC앵커+1) — 클럽월드컵
CWC_START_YEAR    = get_next_tournament_year(GAME_START_YEAR, CWC_ANCHOR_YEAR, CWC_INTERVAL)

CONTINENTAL_INTERVAL   = 4
CONTINENTAL_ANCHOR_YEAR = 2004   # 위상: WC앵커+2
CONTINENTAL_START_YEAR = get_next_tournament_year(GAME_START_YEAR, CONTINENTAL_ANCHOR_YEAR, CONTINENTAL_INTERVAL)

# ══════════════════════════════════════════════════════════════
# 3단계: 지역 대회 (2026-08 설계 확정 v2 — 신민용 최종 개편안 전체 반영)
# ══════════════════════════════════════════════════════════════
# 월드컵(2002,06..)/대륙컵(2004,08..)/클럽월드컵(2003,07..) 사이에 있던
# "완전히 빈 해"(2001,05,09..)를 채운다 — 정확히 이 3개 주기가 안 겹치는
# 유일한 해라 스케줄 충돌이 없다. 유럽/남미는 대륙컵 자체가 이미 그 역할을
# 겸해서(유럽=54개국 예선 있는 유로, 남미=10개국뿐이라 하위분할 불필요)
# 지역대회를 안 둔다 — 오세아니아는 v2에서 새로 추가.
# [2026-09 개편] 북미도 이 목록에서 빠진다 — 옛 UNCAF/카리브 지역컵 2개가
# 골드컵(유로와 동일한 방식: 실제 예선 → 대륙컵 형식 본선, EURO_QUAL["북미"]
# 참고)으로 통합되면서 유럽과 같은 처리를 받는다.
REGIONAL_CUP_INTERVAL   = 4
REGIONAL_CUP_ANCHOR_YEAR = 2001   # 위상: WC앵커-1(=+3)
REGIONAL_CUP_START_YEAR = get_next_tournament_year(GAME_START_YEAR, REGIONAL_CUP_ANCHOR_YEAR, REGIONAL_CUP_INTERVAL)

# ══════════════════════════════════════════════════════════════
# [2026-10 4단계 신설, 신민용 확정: "네이션스 2년 주기"]
#   짝수 해(2000·2002·2004..) 후반기 A매치 기간: 네이션스 예선 → 다음 홀수 해 본선
#   홀수 해(2001·2003·2005..) 후반기 A매치 기간: 네이션스 본선(직전 짝수 해 예선 통과국)
# 형식은 예전과 같다 — 예선은 대륙마다 48팀 12조×4 홈·원정 6경기(아메리카는 44팀 11조
# + 조 3위 PO), 본선은 24팀 6조 → 16강~결승(7경기). 바뀌는 건 "언제·어디서"뿐:
#   - 예선 6라운드: 212·214·216 | 240·242·244일, 아메리카 PO: 268일
#   - 본선: TOURNAMENT_SCHEDULE_RULES["nations_finals"] (212~268일)
#   - 대회 생성(조 추첨·발탁)은 첫 A매치 기간 바로 전 주(30주) 진입 시
# 예전 자리(2000·2004년 겨울 예선 → 연말 본선)는 비운다(나중에 올림픽 자리).
# 겨울·연말 경기로 넘기지 않는다 — A매치 기간 밖 날짜는 쓰지 않는다.
# 주기는 월드컵 앵커(WC_ANCHOR_YEAR=2002)와 같은 위상의 짝수 해가 예선 해다.
# 끄면(False) 예전 4년 주기(대륙컵 해 겨울 예선 → 연말 본선) 그대로.
NATIONS_CYCLE_ENABLED = True
# [2026-10 개정, 신민용 확정] 예선 6라운드 + 아메리카 PO를 31~32주 2주 안에(예전: 212·214·216 | 240·242·244 | PO 268).
NATIONS_QUAL_ROUND_DAYS = (212, 214, 216, 218, 220, 222)
NATIONS_QUAL_PO_DAY = 224
NATIONS_CREATE_WEEK = day_to_week(NATIONS_QUAL_ROUND_DAYS[0]) - 1   # 30주


def is_nations_qual_year(year) -> bool:
    """네이션스 예선 해(짝수 해, 월드컵 앵커와 같은 위상). 주기가 꺼져 있으면 False."""
    import constants as _C
    return bool(_C.NATIONS_CYCLE_ENABLED) and year is not None and (int(year) - WC_ANCHOR_YEAR) % 2 == 0


def is_nations_finals_year(year) -> bool:
    """네이션스 본선 해(홀수 해). 주기가 꺼져 있으면 False."""
    import constants as _C
    return bool(_C.NATIONS_CYCLE_ENABLED) and year is not None and (int(year) - WC_ANCHOR_YEAR) % 2 == 1

# [2026-11-24 신설, 신민용 확정] 국가대표 경기에서 홈 어드밴티지가 있는 대회 종류 — 실제로 홈·원정을 나눠 치르는
# 예선(월드컵·대륙컵·올림픽 예선)뿐이다. 그 밖(월드컵·대륙컵·지역컵 본선, 랭킹 평가전)은 중립 경기.
# 경기 엔진(intl_engine 경기 결과)과 국가 파워랭킹(경기 점수 기대승률)이 이 한 곳의 판정을 같이 쓴다 —
# 따로 목록을 두면 나중에 둘이 어긋난다.
INTL_HOME_ADVANTAGE_KINDS = ("wc_qual", "cont_qual", "oly_qual")


def intl_kind_is_neutral(kind) -> bool:
    """국가대표 대회 종류(intl_tournaments.kind)가 중립 경기(홈 어드밴티지 없음)인가."""
    return kind not in INTL_HOME_ADVANTAGE_KINDS

# [2026-08 신설, 신민용 확정] "유로(EURO)" — 기존 대륙컵 자리(2004년 주기,
# "유럽 네이션스컵"으로 개명)와는 완전히 별개의 새 대회. 지역컵과 같은
# 해(2001,05,09..)에 열리며, 다른 지역컵과 다르게 유럽만 실제 예선을
# 돈다(여름 예선 → 겨울 본선, 54개국→컷오프6→48개국→12조×4→직행24→
# 24개국 본선→6조×4→16강~결승 — 기존 EURO_QUAL과 완전히 같은 포맷을
# 그대로 재사용, 연도만 다른 주기를 탄다).
EURO_NAME = "유로(EURO)"

# [2026-09 개편, 신민용 정정: "골드컵도 지역컵으로 가는거고 지역컵에서
# 표시되어야 하는거고"] 처음엔 골드컵을 유로(EURO)와 같은 "대륙컵(CONF)
# 티어"로 만들었었는데, 이건 잘못 이해한 것이었다 — 골드컵은 (예전
# 중앙아메리카 UNCAF + 카리브 두 지역컵을 합친) 지역컵(REGION) 티어
# 그대로이고, "역대 지역컵" 탭에 떠야 한다. 다만 다른 지역컵과 달리 실제
# 예선(cont_qual)을 거쳐 24개국이 본선에 오르는 특수 케이스로 남겨둔다
# (EURO_QUAL["북미"], intl_engine._qualify_region의 "북미" 분기 참고 —
# 예선 결과가 있으면 그걸 쓰고, 없으면(예선 미실행 등) 다른 지역컵처럼
# OVR 상위컷으로 폴백한다).
REGION_CUP_NAME = {
    "동아시아":     "EAFF E-1 챔피언십",
    "동남아시아":   "AFF 챔피언십",
    "남아시아":     "SAFF 챔피언십",
    "중앙아시아":   "CAFA컵",
    "서아시아":     "WAFF 챔피언십",
    "북아프리카":   "북아프리카컵",
    "서아프리카":   "WAFU컵",
    "중앙아프리카": "중앙아프리카컵",
    "동아프리카":   "CECAFA컵",
    "남부아프리카": "COSAFA컵",
    "남미":         "코파 아메리카",
    "북미":         "골드컵",
    "오세아니아":   "오세아니아컵",
}
REGION_LIST = list(REGION_CUP_NAME.keys())

# [2026-08 신설] 세계기록실 "역대 지역컵" 탭의 대륙 필터용.
REGION_TO_CONTINENT = {
    "동아시아": "아시아", "동남아시아": "아시아", "남아시아": "아시아",
    "중앙아시아": "아시아", "서아시아": "아시아",
    "북아프리카": "아프리카", "서아프리카": "아프리카",
    "중앙아프리카": "아프리카", "동아프리카": "아프리카", "남부아프리카": "아프리카",
    "남미": "남미",
    "북미": "북미",
    "오세아니아": "오세아니아",
}

# [2026-08 신설] 지역별 "본선 목표 참가국 수" — 조 인원이 3·4·5명으로
# 깔끔하게 나누어떨어지도록(신민용 확정: "5팀 우선 → 4팀 → 3팀") 각
# 지역의 실제 회원국 풀에서 몇 개국을 뽑을지 미리 정해둔다. 회원국 풀이
# 이 숫자보다 많으면 그 해 국가 OVR 기준 상위 N개국만 본선行(매번 같은
# 나라가 고정으로 빠지는 게 아니라 그때그때 실력으로 판정). 풀이 이미
# 목표와 같거나 작으면 전원 참가(컷 없음).
REGION_TARGET_SIZE = {
    "동아시아": 8, "동남아시아": 10, "남아시아": 8, "중앙아시아": 5, "서아시아": 12,
    "북아프리카": 5, "서아프리카": 16, "중앙아프리카": 8,
    "동아프리카": 8, "남부아프리카": 12,
    "남미": 10,
    # [2026-09] 골드컵 — 예선 폐지 이후 이 값이 곧 본선 참가국 수다
    # (북미 33개국 중 그 시점 국가 OVR 상위 24개국, EURO_QUAL 주석 참고).
    "북미": 24,
    "오세아니아": 8,
}

# 국가명 → 소속 지역. data/countries.py의 실제 국가 목록과 전수 대조 완료.
COUNTRY_REGION = {
    # ── 동아시아 (EAFF, 9개국 풀 → 8개국 본선) ──
    "대한민국": "동아시아", "북한": "동아시아", "일본": "동아시아", "중국": "동아시아",
    "홍콩": "동아시아", "마카오": "동아시아", "중화 타이베이": "동아시아",
    "몽골": "동아시아", "괌": "동아시아",
    # ── 동남아시아 (AFF, 10개국 — 브루나이 제외) ──
    "베트남": "동남아시아", "태국": "동남아시아", "인도네시아": "동남아시아",
    "말레이시아": "동남아시아", "필리핀": "동남아시아", "미얀마": "동남아시아",
    "캄보디아": "동남아시아", "라오스": "동남아시아", "동티모르": "동남아시아",
    "싱가포르": "동남아시아",
    # (브루나이는 이 지역 미배정 — AFF 목표 참가국 10개 초과분)

    # ── 남아시아 (SAFF, 8개국 — 아프가니스탄 편입) ──
    "인도": "남아시아", "파키스탄": "남아시아", "방글라데시": "남아시아",
    "네팔": "남아시아", "부탄": "남아시아", "몰디브": "남아시아",
    "스리랑카": "남아시아", "아프가니스탄": "남아시아",
    # ── 중앙아시아 (CAFA, 5개국, 신설) ──
    "우즈베키스탄": "중앙아시아", "카자흐스탄": "중앙아시아", "키르기스스탄": "중앙아시아",
    "타지키스탄": "중앙아시아", "투르크메니스탄": "중앙아시아",
    # ── 서아시아 (WAFF, 12개국 — 예멘 제외) ──
    "이란": "서아시아", "사우디아라비아": "서아시아", "이라크": "서아시아",
    "카타르": "서아시아", "아랍에미리트": "서아시아", "오만": "서아시아",
    "쿠웨이트": "서아시아", "바레인": "서아시아", "요르단": "서아시아",
    "시리아": "서아시아", "레바논": "서아시아", "팔레스타인": "서아시아",
    # (예멘은 이 지역 미배정 — WAFF 목표 참가국 12개 초과분)

    # ── 북아프리카 (5개국, 신설) ──
    "모로코": "북아프리카", "알제리": "북아프리카", "튀니지": "북아프리카",
    "리비아": "북아프리카", "이집트": "북아프리카",
    # ── 서아프리카 (WAFU, 16개국 — A/B로 나눴던 걸 신민용 확정으로 다시
    #    하나로 합침: "16개의 팀이 4개씩 4그룹으로 해서 8강부터") ──
    "세네갈": "서아프리카", "말리": "서아프리카", "기니": "서아프리카",
    "기니비사우": "서아프리카", "감비아": "서아프리카", "카보베르데": "서아프리카",
    "라이베리아": "서아프리카", "시에라리온": "서아프리카", "모리타니": "서아프리카",
    "가나": "서아프리카", "나이지리아": "서아프리카", "코트디부아르": "서아프리카",
    "부르키나 파소": "서아프리카", "베냉": "서아프리카", "토고": "서아프리카",
    "니제르": "서아프리카",
    # ── 중앙아프리카 (8개국, 신설) ──
    "카메룬": "중앙아프리카", "콩고 민주 공화국": "중앙아프리카", "콩고 공화국": "중앙아프리카",
    "가봉": "중앙아프리카", "적도 기니": "중앙아프리카", "중앙아프리카공화국": "중앙아프리카",
    "차드": "중앙아프리카", "상투메 프린시페": "중앙아프리카",
    # ── 동아프리카 (CECAFA, 11개국 풀 → 8개국 본선) ──
    "케냐": "동아프리카", "우간다": "동아프리카", "탄자니아": "동아프리카",
    "르완다": "동아프리카", "부룬디": "동아프리카", "에티오피아": "동아프리카",
    "지부티": "동아프리카", "소말리아": "동아프리카", "에리트레아": "동아프리카",
    "남수단": "동아프리카", "수단": "동아프리카",
    # ── 남부아프리카 (COSAFA, 12개국 — 세이셸/코모로 제외) ──
    "남아프리카공화국": "남부아프리카", "잠비아": "남부아프리카", "짐바브웨": "남부아프리카",
    "말라위": "남부아프리카", "모잠비크": "남부아프리카", "앙골라": "남부아프리카",
    "나미비아": "남부아프리카", "보츠와나": "남부아프리카", "레소토": "남부아프리카",
    "에스와티니": "남부아프리카", "마다가스카르": "남부아프리카", "모리셔스": "남부아프리카",
    # (세이셸/코모로는 이 지역 미배정 — COSAFA 목표 참가국 12개 초과분)

    # [2026-09 개편, 신민용 확정: "북미 지역컵 2개(UNCAF/카리브)를 합쳐서
    # 골드컵으로"] 예전엔 "중앙아메리카"/"카리브" 둘로 나눠뒀었는데, 이제
    # 북미 33개국 전부를 하나의 "북미" 지역(골드컵)으로 합친다. 본선은
    # 보통 EURO_QUAL["북미"] 실제 예선 결과(24개국)로 채워진다(지역컵
    # 티어이지만 예선이 있는 특수 케이스 — REGION_CUP_NAME 주석 참고).
    "멕시코": "북미", "미국": "북미", "캐나다": "북미", "파나마": "북미",
    "코스타리카": "북미", "온두라스": "북미", "자메이카": "북미", "퀴라소": "북미",
    "아이티": "북미", "과테말라": "북미", "엘살바도르": "북미",
    "트리니다드 토바고": "북미", "니카라과": "북미", "도미니카 공화국": "북미",
    "세인트키츠 네비스": "북미", "푸에르토리코": "북미", "앤티가 바부다": "북미",
    "그레나다": "북미", "쿠바": "북미", "세인트루시아": "북미", "버뮤다": "북미",
    "세인트빈센트 그레나딘": "북미", "몬트세라트": "북미", "바베이도스": "북미",
    "벨리즈": "북미", "도미니카 연방": "북미", "아루바": "북미",
    "케이맨 제도": "북미", "터크스 케이커스 제도": "북미", "바하마": "북미",
    "미국령 버진아일랜드": "북미", "영국령 버진아일랜드": "북미", "앵귈라": "북미",

    # ── 남미 (코파 아메리카, 10개국, 신설) — 남미 대륙 12개국 풀 중
    #    가이아나/수리남은 미배정(코파 아메리카 실제 전통 참가국이 아님) ──
    "브라질": "남미", "아르헨티나": "남미", "우루과이": "남미", "콜롬비아": "남미",
    "칠레": "남미", "파라과이": "남미", "페루": "남미", "에콰도르": "남미",
    "볼리비아": "남미", "베네수엘라": "남미",

    # ── 오세아니아 (12개국 풀 → 8개국 본선, 신설) ──
    "호주": "오세아니아", "뉴질랜드": "오세아니아", "피지": "오세아니아",
    "솔로몬 제도": "오세아니아", "바누아투": "오세아니아", "사모아": "오세아니아",
    "통가": "오세아니아", "파푸아뉴기니": "오세아니아", "쿡 제도": "오세아니아",
    "뉴칼레도니아": "오세아니아", "타히티": "오세아니아", "미국령 사모아": "오세아니아",
}

def _next_pow2(n: int) -> int:
    p = 1
    while p < n:
        p *= 2
    return p


def regional_cup_format(n_teams: int) -> dict:
    """[2026-08 신설] 지역컵 참가국 수만 보고 조 편성+토너먼트 브래킷을
    자동으로 정한다 — 지역마다 규모가 7~23개국으로 크게 다른데(EAFF 9개국
    ~카리브 23개국), 실제 대회마다 예선/본선 방식이 계속 바뀌는 걸 그대로
    따라가면 유지보수가 안 되므로 "규모 기반 표준 포맷" 하나로 통일한다.
    핵심 원칙: 그 지역 국가는 전원 조별리그부터 바로 참가(예선으로 잘라내지
    않음) — 명성·성장 기회를 지역 전체가 나눠 갖는 게 목적이므로.

    반환: {"n_groups", "group_sizes"(리스트), "advance_per_group",
           "bracket_size", "best_thirds"(브래킷을 채우기 위해 필요한
           3위 중 상위 팀 수 — CONT_BEST_THIRDS와 동일한 개념)}
    """
    if n_teams <= 4:
        return {"n_groups": 0, "group_sizes": [], "advance_per_group": 0,
                "bracket_size": _next_pow2(max(2, n_teams)), "best_thirds": 0}

    def _is_safe(n_groups):
        direct = n_groups * 2
        gap = _next_pow2(direct) - direct
        return gap <= n_groups

    # [2026-08 재조정, 신민용 확정: "3·4·5의 배수로 나누는 게 토너먼트로
    # 넘어가기 깔끔하다 — 우선순위: 5팀×N조 → 4팀×N조 → 3팀×N조"] 처음
    # round(n/3.5) 방식은 "가장 가까운 안전한 조 수"만 찾았지, 조 인원이
    # 균일한지는 안 봤다(예: AFF 10개국이 [4,4,3]으로 갈라져서 "5팀씩
    # 2개조"가 될 수 있었는데도 안 그랬음). 이제 나누어떨어지는 조합을
    # 5→4→3 순서로 먼저 찾고, 없으면(예: 7·13·17개국처럼 어느 것으로도
    # 안 나누어떨어짐) 기존 "가장 가까운 안전한 값" 방식으로 폴백한다.
    for group_size in (5, 4, 3):
        if n_teams % group_size == 0:
            n_groups = n_teams // group_size
            if _is_safe(n_groups):
                group_sizes = [group_size] * n_groups
                advance_per_group = 2
                direct_advance = n_groups * advance_per_group
                bracket_size = _next_pow2(direct_advance)
                best_thirds = max(0, bracket_size - direct_advance)
                return {"n_groups": n_groups, "group_sizes": group_sizes,
                        "advance_per_group": advance_per_group,
                        "bracket_size": bracket_size, "best_thirds": best_thirds}

    # 폴백: 어느 그룹 크기로도 안 나누어떨어지면 "가장 가까운 안전한 조
    # 수"로 들쭉날쭉하게(3~5명 섞어서) 채운다 — 예전 알고리즘과 동일.
    n_groups_est = max(2, round(n_teams / 3.5))
    if _is_safe(n_groups_est):
        n_groups = n_groups_est
    else:
        n_groups = min((c for c in range(2, 13) if _is_safe(c)),
                        key=lambda c: abs(c - n_groups_est))
    base, extra = divmod(n_teams, n_groups)
    group_sizes = [base + 1 if i < extra else base for i in range(n_groups)]
    advance_per_group = 2
    direct_advance = n_groups * advance_per_group
    bracket_size = _next_pow2(direct_advance)
    best_thirds = max(0, bracket_size - direct_advance)
    return {"n_groups": n_groups, "group_sizes": group_sizes,
            "advance_per_group": advance_per_group,
            "bracket_size": bracket_size, "best_thirds": best_thirds}

# ── 국제대회 본선 설정 ──────────────────────────────
WC_TEAMS   = 32   # 월드컵 본선 32개국 (8조 × 4팀)
WC_GROUPS  = 8
CONT_TEAMS = 24   # 대륙컵 본선 24개국 (6조 × 4팀)
CONT_GROUPS = 6
# 24개국 포맷: 각 조 1·2위(12팀) + 성적 좋은 3위 중 상위 4팀 = 16강
CONT_BEST_THIRDS = 4

# ══════════════════════════════════════════════════════════════
# 월드컵 예선 대륙 그룹 (5개 통합 연맹)
# ══════════════════════════════════════════════════════════════
# [2026-09 개편, 신민용 확정: "월드컵/챔스에서 남미 북미를 나눌려고 해"]
# 기존엔 "아메리카"(남미+북미 통합) 1개 연맹이었으나, 남미(CONMEBOL 12개국)와
# 북미(CONCACAF 33개국)를 각자 독립 연맹으로 분리한다 — 국가별 대륙 데이터
# (data/countries.py)에는 원래부터 "남미"/"북미"가 따로 있었는데, 예선/
# 대회 편성 단계에서만 CONFEDERATIONS가 이 둘을 하나로 합쳐왔던 것.
# 오세아니아는 그대로 아시아에 붙는다(변경 없음).
# 연맹 대표키 → 소속 대륙 목록
CONFEDERATIONS = {
    "유럽":     ["유럽"],
    "남미":     ["남미"],
    "북미":     ["북미", "북중미"],
    "아시아":   ["아시아", "오세아니아"],
    "아프리카": ["아프리카"],
    # [2026-09 정정] 대륙컵(네이션스컵) 티어 전용 — 남미+북미를 합친
    # 가상의 연맹키. 월드컵 예선(WC_QUOTA/WC_QUAL_*)이나 클럽대항전은
    # 절대 이 키를 쓰지 않고 위의 "남미"/"북미" 개별 키를 그대로 쓴다.
    "아메리카": ["남미", "북미", "북중미"],
}
# 개별 대륙 → 연맹 대표키 (역방향 조회)
CONTINENT_TO_CONF = {
    "유럽":     "유럽",
    "남미":     "남미",
    "북미":     "북미",
    "북중미":   "북미",
    "아시아":   "아시아",
    "오세아니아":"아시아",
    "아프리카": "아프리카",
}

# [2026-09 정정, 신민용: "네이션스컵은 북남미 합쳐서 하는걸로... 이건
# 원래처럼 북미 남미 합쳐서 하는거고"] 처음엔 대륙컵(CONF 티어,
# 2004,08..주기) "네이션스컵"도 월드컵 예선/챔스처럼 남미·북미로 쪼갰는데,
# 이건 잘못 이해한 것이었다 — 이 티어는 원래 설계대로 남미+북미를
# "아메리카" 하나로 합쳐서 연다(월드컵 예선(WC_QUOTA 등)과 클럽대항전
# (champions_engine)만 남미/북미로 분리된 채 유지되고, 이 대륙컵 티어만
# 다시 합침). 그래서 CONFEDERATIONS에 남미/북미 개별 키와 별도로
# "아메리카"(둘을 합친) 키를 추가해뒀고, 이 대륙컵 티어를 만드는 루프
# (intl_engine.start_qualifying_if_needed의 all_confs)는 "아메리카"를 쓴다.
CONF_CUP_NAME = {
    "유럽":     "유럽 네이션스컵",
    "아메리카": "남북미 대륙컵",
    "아시아":   "아시안컵",
    "아프리카": "아프리카 네이션스컵",
    # 하위호환(개별 남미/북미로 조회되는 경우 대비)
    "남미": "남북미 대륙컵", "북미": "남북미 대륙컵", "북중미": "남북미 대륙컵",
    "오세아니아": "아시안컵",
}

# ══════════════════════════════════════════════════════════════
# 32팀 본선 대륙별 쿼터 (합 32)
# ══════════════════════════════════════════════════════════════
# [2026-09 개편] "아메리카"(8장) → 남미 5 + 북미 3으로 분리. 남미가 국가
# 수(12개국)는 훨씬 적어도 전력이 더 세다는 기존 설계 취지를 그대로 반영해
# 북미(33개국)보다 많이 가져간다. 합계 8은 그대로 유지(WC_QUOTA 총합 32 불변).
WC_QUOTA = {"유럽": 13, "남미": 5, "북미": 3, "아시아": 5, "아프리카": 6}

# 예선 세부 구조 (32팀 체제)
# cutoff_bottom: 하위 N개국 예선 진출 실패 (경기 없이 성적만 기록)
# pool = 전체 - cutoff_bottom → n_groups × group_size 로 딱 떨어져야 함
# direct: 조 1위 중 바로 본선 직행 수 (0이면 전원 플레이오프)
# po_teams: 플레이오프 참가 팀 수 (조 1위들)
# po_winners: 플레이오프 통과 팀 수
# wildcard: 조 2위 중 성적순 와일드카드 수
# [2026-08 신설, 신민용 확정: "유로(EURO)는 다른 지역컵과 달리 여름
# 예선 → 겨울 본선 구조로"] 대륙컵 예선(cont_qual)은 예전엔 있었다가
# "실제 경기 없이 랜덤 노이즈로 이변 느낌만 내자"는 이유로 폐지됐던
# 기능인데(intl_engine.py 상단 주석 참고), 유럽만 다시 되살린다 —
# 실제로 커리어 안에서 예선 A매치를 뛰는 경험 자체가 목적이라 랜덤
# 대체재로는 안 되기 때문. 월드컵 유럽 예선(WC_QUAL_32)과 완전히
# 같은 조 편성(54개국-6컷오프=48개국→12조×4팀)을 그대로 재사용하고,
# "direct"만 24로 바꿔서(조 1·2위 전부 직행) 딱 유로 본선 규모(24개국)에
# 맞춘다 — 플레이오프가 필요 없어서 po_teams/po_winners는 0.
EURO_QUAL = {
    "유럽": {
        "cutoff_bottom": 6,     # 54 - 6 = 48개국 → 12조×4팀 (WC 예선과 동일)
        "n_groups": 12, "group_size": 4,
        # [2026-08 버그수정] "direct"는 조 1위만 채우는 필드였다(실측:
        # direct=24로 두면 winners 리스트가 12개뿐이라 12개만 통과) —
        # 2위는 별도 wildcard 필드로 넣어야 해서, direct=12(1위 전원)
        # + wildcard=12(2위 전원, 12개 조라 정확히 다 들어감)로 분리했다.
        "direct": 12,           # 조 1위 12팀 전원 직행
        "po_teams": 0, "po_winners": 0,
        "wildcard": 12,         # 조 2위 12팀 전원 추가 (12+12=24, 본선 규모와 일치)
        "quota": 24,
    },
    # [2026-09 폐지, 신민용 확정: "골드컵 예선 이거 없애줘 — 다 올라가는데
    # 할 이유가 없잖아"] 여기 있던 "북미"(골드컵) 예선 설정을 제거했다.
    # 폐지 이유를 기록으로 남긴다: 북미 33개국에서 하위 9개국을 컷오프한
    # 24개국을 12조×2팀으로 나눴는데, 조 1위 12팀(direct)과 조 2위 12팀
    # (wildcard)이 전부 통과라 진출국 24개국이 예선 참가국 24개국과 항상
    # 정확히 같았다 — 탈락이 구조적으로 불가능한 예선이었다. 골드컵은 이제
    # 다른 모든 지역컵과 동일하게 44주차(INTL_CALLUP_WEEK) 본선 생성 시점에
    # intl_engine._qualify_region("북미")의 OVR 상위컷(REGION_TARGET_SIZE
    # ["북미"]=24)으로 참가국을 정한다.

    # [2026-09 확장, 신민용 확정: "이제 대륙 네이션스컵들 다 예선전 만들어줘"]
    # 아래 3개 대륙은 예전엔 예선 없이 등급+난수로 본선 24개국을 바로
    # 뽑았다(_qualify_continental의 폴백 경로) — 국가 grade가 고정값이라
    # 선수를 아무리 키워도 본선 진출 확률이 전혀 안 올랐다. 이제 유럽과
    # 똑같이 "OVR 하위컷 → 조별리그(홈·원정 2판씩) → 조 1·2위 진출"을 탄다.
    #
    # 조 수는 24장을 정확히 채우도록 대륙마다 다르다(n_groups x 2 = 24):
    #   유럽/아프리카 54개국 → 6컷 → 48 → 12조x4 → 1·2위 24
    #   아시아        58개국 → 10컷 → 48 → 12조x4 → 1·2위 24
    #   아메리카      45개국 → 1컷  → 44 → 11조x4 → 1·2위 22 + 조3위 PO 2
    # 아메리카만 11조라 1·2위로 22장밖에 안 나온다 — 모자란 2장은 조 3위
    # 11팀 중 상위 4팀의 단판 토너먼트로 채운다(신민용 확정: "아메리카는
    # 조 3위 중 가장 점수 높은 애들끼리 단판 토너먼트를 통해 가면 된다").
    # po_pool_rank=3이 그 "3위 풀"을 가리킨다(intl_engine._finalize_qual).
    #
    # [주의] 이 표의 키는 '대륙'(대륙컵 계층, 4키)이다 — 월드컵 예선이
    # 쓰는 '연맹'(WC_QUAL_32/48, 남미·북미를 나눈 5키)과는 다른 계층이라
    # 서로 섞어 쓰면 안 된다(intl_engine._cont_key / _conf_key 주석 참고).
    "아메리카": {
        "cutoff_bottom": 1,     # 45 - 1 = 44개국 → 11조×4팀
        "n_groups": 11, "group_size": 4, "legs": 2,
        "direct": 11,           # 조 1위 11팀 전원 직행
        "wildcard": 11,         # 조 2위 11팀 전원 추가 (11+11=22)
        "po_teams": 4, "po_winners": 2, "po_pool_rank": 3,
        "quota": 24,            # 22 + PO 승자 2 = 24
    },
    "아시아": {
        "cutoff_bottom": 10,    # 58 - 10 = 48개국 → 12조×4팀
        "n_groups": 12, "group_size": 4, "legs": 2,
        "direct": 12, "wildcard": 12,
        "po_teams": 0, "po_winners": 0,
        "quota": 24,
    },
    "아프리카": {
        "cutoff_bottom": 6,     # 54 - 6 = 48개국 → 12조×4팀 (유럽과 동일)
        "n_groups": 12, "group_size": 4, "legs": 2,
        "direct": 12, "wildcard": 12,
        "po_teams": 0, "po_winners": 0,
        "quota": 24,
    },
}

# ══════════════════════════════════════════════════════════════
# [2026-09 전면 재설계, 신민용 리포트: "월드컵 예선전이 현실보다 가혹함"]
# 기존 구조는 북미/아시아/아프리카에서 "조 1위 전원"이 시드 없는 완전
# 무작위(random.shuffle) 단판(승부차기 포함) 플레이오프 대상이 되어, 자기
# 조 최강팀도 정확히 절반이 동전던지기 한 판으로 탈락했다 — 실제 FIFA
# 예선은 조 1위가 이렇게 쉽게 떨어지지 않는다(직행이거나, 플레이오프가
# 있어도 다리 수가 많거나 애매한 순위만 대상).
#
# [재설계, 신민용+ChatGPT 설계 확정] "1차 조별리그(4팀, 편도 3경기)→상위
# 2팀→2차 조별리그(4팀, 편도 3경기, 1차 1위/2위 포트로 재편성)→직행/
# 와일드카드/(필요시)PO" 2단계 구조로 교체. 예선 창(4주=28일, 169~196일)
# 안에서 매치데이 수가 기존(왕복6+PO1=7)과 정확히 동일(편도3+편도3+PO1=7)
# 해서 캘린더 변경이 전혀 필요 없다 — 169/173/177(1차)/181/185/189(2차)/
# 193(PO) 그대로. 유럽·남미는 참가국이 적거나 티켓이 많아 기존처럼
# 단일단계(조별리그 왕복6경기)를 그대로 유지한다(단, 유럽 플레이오프는
# 이제 완전 무작위 대신 시드 배정 — 상위 시드가 하위 시드와 붙는다).
#
# qual_cfg 스키마(대륙 하나당 dict):
#   cutoff_bottom, n_groups, group_size, legs(1=편도/2=왕복) — 1차(단일단계면
#   유일한) 조별리그 구성
#   "stage2" 키가 있으면 2단계 체제: stage2 안에 그 단계의
#     n_groups/direct_top/wildcard_rank/wildcard_count/po_* 를 담는다.
#     advance_per_group1(기본 2)만큼 1차 각 조 상위팀이 2차로 진출.
#   "stage2"가 없으면 단일단계: direct_top(매 조 상위 K팀이 조간비교 없이
#     그대로 직행)/wildcard_rank+wildcard_count(특정 순위끼리 조간 성적
#     비교해 상위 N팀 추가 직행)/po_teams+po_winners+po_pool_rank+po_seeded
#     (특정 순위끼리 조간비교해 상위 po_teams팀이 PO, po_seeded=True면
#     강한 시드가 약한 시드와 붙게 페어링, False면 기존처럼 무작위)
#   quota — 이 대륙 최종 티켓 수(검증용, 항상 direct_top/wildcard_count/
#     po_winners 합과 일치해야 함)
# ══════════════════════════════════════════════════════════════

WC_QUAL_32 = {
    "유럽": {
        "cutoff_bottom": 6, "n_groups": 12, "group_size": 4, "legs": 2,
        "direct_top": 1,                      # 조 1위 12팀 직행
        "wildcard_rank": 0, "wildcard_count": 0,
        "po_teams": 2, "po_winners": 1, "po_pool_rank": 2, "po_seeded": True,
        "quota": 13,
    },
    "남미": {
        "cutoff_bottom": 0, "n_groups": 3, "group_size": 4, "legs": 2,
        "direct_top": 1,                      # 조 1위 3팀 직행
        "wildcard_rank": 2, "wildcard_count": 2,   # 조 2위 중 상위 2팀
        "po_teams": 0, "po_winners": 0, "po_pool_rank": 0, "po_seeded": False,
        "quota": 5,
    },
    "북미": {
        "cutoff_bottom": 9, "n_groups": 6, "group_size": 4, "legs": 1,
        "advance_per_group1": 2,
        "stage2": {
            "n_groups": 3,                     # 1차 6조 top2=12팀 → 2차 3조×4
            "direct_top": 1,                   # 2차 조 1위 3팀 직행
            "wildcard_rank": 0, "wildcard_count": 0,
            "po_teams": 0, "po_winners": 0, "po_pool_rank": 0, "po_seeded": False,
        },
        "quota": 3,
    },
    "아시아": {
        "cutoff_bottom": 18, "n_groups": 10, "group_size": 4, "legs": 1,
        "advance_per_group1": 2,
        "stage2": {
            "n_groups": 5,                     # 1차 10조 top2=20팀 → 2차 5조×4
            "direct_top": 1,                   # 2차 조 1위 5팀 직행
            "wildcard_rank": 0, "wildcard_count": 0,
            "po_teams": 0, "po_winners": 0, "po_pool_rank": 0, "po_seeded": False,
        },
        "quota": 5,
    },
    "아프리카": {
        "cutoff_bottom": 6, "n_groups": 12, "group_size": 4, "legs": 1,
        "advance_per_group1": 2,
        "stage2": {
            "n_groups": 6,                     # 1차 12조 top2=24팀 → 2차 6조×4
            "direct_top": 1,                   # 2차 조 1위 6팀 직행
            "wildcard_rank": 0, "wildcard_count": 0,
            "po_teams": 0, "po_winners": 0, "po_pool_rank": 0, "po_seeded": False,
        },
        "quota": 6,
    },
}

# ══════════════════════════════════════════════════════════════
# 48팀 본선 대륙별 쿼터 (합 48)
# ══════════════════════════════════════════════════════════════
WC_EXPAND_YEAR     = 2026 # 월드컵 32강 날짜
WC_TEAMS_BIG       = 48
WC_GROUPS_BIG      = 12
WC_BEST_THIRDS_BIG = 8
# [2026-09 개편] "아메리카"(13장) → 남미 + 북미로 분리(합계 48 불변).
# [2026-09 버그수정, 신민용 리포트: "2022년부터 월드컵이 안 열린다"]
# 위 개편 때 이 표만 남미 7 / 북미 6으로 바뀌고, 실제 예선 구조를
# 정의하는 아래 WC_QUAL_48은 그대로 남미 6 / 북미 7이었다(각 연맹의
# "quota" 필드 및 조 편성이 배출하는 팀 수 모두 6/7). 합계는 양쪽 다
# 48이라 총합 검증에는 안 걸렸지만, _qualify_world()의 연맹별 검증
# (actual < quota → RuntimeError)에서 남미가 6 < 7로 매번 걸려
# 월드컵 본선 생성 자체가 통째로 실패했다 — 32팀 체제(~2018)는 다섯
# 연맹이 전부 정확히 맞아서 멀쩡했고, 48팀으로 전환되는
# WC_EXPAND_YEAR(2022)부터 모든 월드컵이 사라진 원인. 예선 구조 쪽을
# 그대로 두고 이 표를 6/7로 맞춘다(현실 CONMEBOL 6장과도 일치).
WC_QUOTA_BIG = {"유럽": 16, "남미": 6, "북미": 7, "아시아": 10, "아프리카": 9}

# 예선 세부 구조 (48팀 체제) — 위 WC_QUAL_32와 동일한 신규 스키마
WC_QUAL_48 = {
    "유럽": {
        "cutoff_bottom": 6, "n_groups": 12, "group_size": 4, "legs": 2,
        "direct_top": 1,                      # 조 1위 12팀 직행
        "wildcard_rank": 0, "wildcard_count": 0,
        "po_teams": 8, "po_winners": 4, "po_pool_rank": 2, "po_seeded": True,
        "quota": 16,
    },
    "남미": {
        "cutoff_bottom": 0, "n_groups": 3, "group_size": 4, "legs": 2,
        "direct_top": 1,                      # 조 1위 3팀 직행
        "wildcard_rank": 2, "wildcard_count": 3,   # 조 2위 3팀 전원
        "po_teams": 0, "po_winners": 0, "po_pool_rank": 0, "po_seeded": False,
        "quota": 6,
    },
    "북미": {
        "cutoff_bottom": 1, "n_groups": 8, "group_size": 4, "legs": 1,
        "advance_per_group1": 2,
        "stage2": {
            "n_groups": 4,                     # 1차 8조 top2=16팀 → 2차 4조×4
            "direct_top": 1,                   # 2차 조 1위 4팀 직행
            "wildcard_rank": 2, "wildcard_count": 3,   # 2차 조 2위 중 상위 3팀
            "po_teams": 0, "po_winners": 0, "po_pool_rank": 0, "po_seeded": False,
        },
        "quota": 7,
    },
    "아시아": {
        "cutoff_bottom": 18, "n_groups": 10, "group_size": 4, "legs": 1,
        "advance_per_group1": 2,
        "stage2": {
            "n_groups": 5,                     # 1차 10조 top2=20팀 → 2차 5조×4
            "direct_top": 2,                   # 2차 조 1·2위 전원 직행(5×2=10)
            "wildcard_rank": 0, "wildcard_count": 0,
            "po_teams": 0, "po_winners": 0, "po_pool_rank": 0, "po_seeded": False,
        },
        "quota": 10,
    },
    "아프리카": {
        "cutoff_bottom": 6, "n_groups": 12, "group_size": 4, "legs": 1,
        "advance_per_group1": 2,
        "stage2": {
            "n_groups": 6,                     # 1차 12조 top2=24팀 → 2차 6조×4
            "direct_top": 1,                   # 2차 조 1위 6팀 직행
            "wildcard_rank": 2, "wildcard_count": 3,   # 2차 조 2위 중 상위 3팀
            "po_teams": 0, "po_winners": 0, "po_pool_rank": 0, "po_seeded": False,
        },
        "quota": 9,
    },
}

# ══════════════════════════════════════════════════════════════
# [2026-09 신설, 신민용: "64팀 본선 — 나중에 켤 것"] 언제든 켤 수 있게
# 미리 설계·구현만 해두고, 실제 활성화는 WC_EXPAND_YEAR_64에 연도를
# 넣기 전까지 절대 발동하지 않는다(None이면 완전 비활성 — wc_tier()가
# 어떤 연도를 넣어도 32/48만 반환). 활성화하려면 이 상수 하나만 실제
# 연도(int)로 바꾸면 그 해부터 자동으로 64팀 체제로 전환된다.
# ══════════════════════════════════════════════════════════════
WC_EXPAND_YEAR_64 = None   # 예: 2038 로 바꾸면 그 해부터 64팀 활성화. None=비활성
WC_TEAMS_64  = 64
WC_GROUPS_64 = 16   # 16조×4팀 → 조 1·2위(32팀)가 정확히 32강 브래킷과 일치
# best-3rd 구제가 필요 없음(48팀 체제와 달리 조/팀 수가 딱 떨어짐)
WC_QUOTA_64 = {"유럽": 22, "남미": 8, "북미": 9, "아시아": 13, "아프리카": 12}

WC_QUAL_64 = {
    "유럽": {
        "cutoff_bottom": 6, "n_groups": 12, "group_size": 4, "legs": 2,
        "direct_top": 1,                      # 조 1위 12팀 직행
        "wildcard_rank": 2, "wildcard_count": 8,   # 조 2위 중 상위 8팀 직행
        "po_teams": 4, "po_winners": 2, "po_pool_rank": 2, "po_seeded": True,
        "quota": 22,                          # 12+8+2=22
    },
    # [특수 케이스] 남미는 64팀 체제에서 8/12장(2/3)이나 줘야 해서 4팀 조
    # 방식이 안 맞는다 — 12개국을 6팀씩 2개조로 나눠(편도 5경기) 각 조
    # 1~4위(상위 4팀)가 그대로 직행. 조별비교/와일드카드/PO 전부 불필요.
    "남미": {
        "cutoff_bottom": 0, "n_groups": 2, "group_size": 6, "legs": 1,
        "direct_top": 4,                      # 매 조 1~4위 직행(조간비교 없음)
        "wildcard_rank": 0, "wildcard_count": 0,
        "po_teams": 0, "po_winners": 0, "po_pool_rank": 0, "po_seeded": False,
        "quota": 8,                           # 2조×4=8
    },
    "북미": {
        "cutoff_bottom": 1, "n_groups": 8, "group_size": 4, "legs": 1,
        "advance_per_group1": 2,
        "stage2": {
            "n_groups": 4,                     # 1차 8조 top2=16팀 → 2차 4조×4
            "direct_top": 2,                   # 2차 조 1·2위 전원 직행(4×2=8)
            "wildcard_rank": 3, "wildcard_count": 1,   # 2차 조 3위 중 상위 1팀
            "po_teams": 0, "po_winners": 0, "po_pool_rank": 0, "po_seeded": False,
        },
        "quota": 9,                           # 8+1=9
    },
    "아시아": {
        "cutoff_bottom": 18, "n_groups": 10, "group_size": 4, "legs": 1,
        "advance_per_group1": 2,
        "stage2": {
            "n_groups": 5,                     # 1차 10조 top2=20팀 → 2차 5조×4
            "direct_top": 2,                   # 2차 조 1·2위 전원 직행(5×2=10)
            "wildcard_rank": 3, "wildcard_count": 3,   # 2차 조 3위 중 상위 3팀
            "po_teams": 0, "po_winners": 0, "po_pool_rank": 0, "po_seeded": False,
        },
        "quota": 13,                          # 10+3=13
    },
    "아프리카": {
        "cutoff_bottom": 6, "n_groups": 12, "group_size": 4, "legs": 1,
        "advance_per_group1": 2,
        "stage2": {
            "n_groups": 6,                     # 1차 12조 top2=24팀 → 2차 6조×4
            "direct_top": 2,                   # 2차 조 1·2위 전원 직행(6×2=12)
            "wildcard_rank": 0, "wildcard_count": 0,
            "po_teams": 0, "po_winners": 0, "po_pool_rank": 0, "po_seeded": False,
        },
        "quota": 12,                          # 6×2=12
    },
}


def wc_tier(year: int) -> int:
    """해당 연도의 월드컵 체제(32/48/64)를 반환. WC_EXPAND_YEAR_64가
    None(기본값, 비활성)이면 64는 절대 반환하지 않는다 — 64팀 인프라가
    코드에 전부 구현되어 있어도, 이 값을 실제 연도로 바꾸기 전까지는
    아무 것도 바뀌지 않는다(기존 32→48 전환과 완전히 동일한 방식)."""
    if WC_EXPAND_YEAR_64 is not None and year >= WC_EXPAND_YEAR_64:
        return 64
    if year >= WC_EXPAND_YEAR:
        return 48
    return 32


WC_TEAMS_BY_TIER  = {32: WC_TEAMS, 48: WC_TEAMS_BIG, 64: WC_TEAMS_64}
WC_GROUPS_BY_TIER = {32: WC_GROUPS, 48: WC_GROUPS_BIG, 64: WC_GROUPS_64}
WC_QUOTA_BY_TIER  = {32: WC_QUOTA, 48: WC_QUOTA_BIG, 64: WC_QUOTA_64}
WC_QUAL_BY_TIER   = {32: WC_QUAL_32, 48: WC_QUAL_48, 64: WC_QUAL_64}
WC_BEST_THIRDS_BY_TIER = {32: 0, 48: WC_BEST_THIRDS_BIG, 64: 0}
WC_SCHEDULE_KEY_BY_TIER = {32: "world_cup_32", 48: "world_cup_48", 64: "world_cup_64"}

# 국가 등급 → 대표팀 전력(OVR) / 예선 기본 점수
# [버그수정 2026-07, 신민용 지적] "SS"(잉글랜드/EPL) 키가 이 4개 표에
# 전부 빠져 있었다 — .get(grade, 기본값) 폴백 때문에 에러 없이 조용히
# 최약체 취급됐다(OVR 45, 예선기준 0.2로 F급보다도 낮음). 클럽 쪽은
# SS가 최상위 등급(OVR_RANGES SS tier1=90~100)인데 국가대표는 정반대로
# 가장 약한 취급을 받고 있었던 것. 아래 값은 OVR_RANGES 상단 주석의
# "tier1 목표 avg: SS=93/S=90/A(유럽)=86/A(아시아)=82/B=75/C=65"를
# 국가대표 기준선으로 그대로 반영(A는 유럽/아시아 평균인 84로 절충).
# [2026-07 재조정, 신민용 지적: "월드컵 등 국제대회 기준 최상위 팀 OVR이
# 너무 낮다 — 각 리그 월드클래스/엘리트가 모인 스쿼드인데 90은 기본으로
# 넘겨야 한다"] S급(FIFA랭크 1~10위 — 아르헨티나/프랑스/스페인/잉글랜드/
# 브라질/독일 등)이 기존 90 base에 ±3 랜덤 노이즈를 그대로 맞아서 87까지도
# 자주 떨어졌다. base를 93으로 올리고, 아래 _nat_team_ovr()의 노이즈 폭도
# ±3→±2로 좁혀서 "월클 스쿼드가 랜덤하게 90 밑으로 자주 떨어지는" 문제를
# 줄인다(대륙보정이 있는 나라는 여전히 그 보정만큼 낮게 나올 수 있음 —
# 예: 모로코처럼 아프리카 대륙보정 -4가 걸린 S급은 90 근처에서 왔다갔다
# 하는 게 오히려 자연스러움).
GRADE_TEAM_OVR  = {"SS": 93, "S": 93, "A": 84, "B": 75, "C": 65, "D": 58, "E": 51, "F": 45}

# ══════════════════════════════════════════════════════════════
# [동적 팀 강도(club_strength)] 2026-08 신설, 신민용 확정
#   "명문팀은 강한 team_strength를 뽑을 확률이 훨씬 높다"(prestige_clubs.py)
#   는 리그 내 스쿼드 OVR 배정 단계의 정적 보정이었다. 여기서는 별도로,
#   시즌 성적이 다음 시즌 경기력에 누적 반영되는 값(teams.club_strength)을
#   둔다. 매치 계산에서만 쓰이고(_team_avg_ovr), 화면에 보이는 개별 선수
#   OVR·스쿼드 구성은 전혀 건드리지 않는다.
#
#   설계 의도: "우승 → 선수단 안정/재정 확충 → 다음 시즌도 강함"이라는
#   선순환과, 반대로 "장기 부진 → 서서히 평범해짐"이라는 하방 모두를
#   재현한다. 정적 명문팀 리스트(PRESTIGE_TEAMS)는 완전히 없애지 않고
#   "초기 시드값"으로만 남겨(new_game 시 1회성 시딩), 이후로는 순수하게
#   그 세이브 안에서의 실제 성적이 위상을 결정하게 한다.
#
#   최종 순위(승점 → 득실차 순)를 기준으로 리그 규모와 무관하게 "상위
#   몇 %/하위 몇 %"로 판정한다 — 참가팀 수가 12팀이든 24팀이든 같은
#   체감 난이도가 되도록.
# [2026-08 재조정, 신민용 확정: "강릉시민축구단(4부 출신) 같은 무명팀이
# 4~5시즌 연속 우승만 하면 그대로 왕조가 되는 버그" 수정 세트 ①] 우승
# 델타 +4.0은 18팀 리그 1위라고 해서 다음 시즌 선수단 자체가 갑자기 확
# 강해지는 게 아닌데 너무 컸다 — 델타 테이블 전체를 완만하게 낮춘다.
CLUB_STRENGTH_DELTA_BY_RANK_PCT = [
    # (순위 백분율 상한, 델타)  — 순위/참가팀수 <= pct 인 첫 항목 적용
    (1/18,  1.5),   # 우승(18팀 리그 기준 1위) 수준
    (3/18,  1.0),   # 2~3위 수준(챔스권 상단)
    (6/18,  0.3),   # 4~6위 수준(유로파권)
    (10/18, 0.0),   # 중위권 — 변화 없음(감쇠만 적용)
    (14/18, -0.5),  # 하위권
    (1.0,  -1.0),   # 강등권
]
# [2026-08 재조정, 신민용 확정: 왕조 스노우볼 버그 수정 ②] "우승 → +4 →
# 누적 → 상한 12"가 감쇠 0.85로는 단 4시즌 만에 사실상 영구 고정값에
# 도달해버리는 게 핵심 원인이었다(x=0.85x+4.0의 수렴값 26.7 >> 상한
# 12.0). 감쇠를 0.70으로 강하게 낮춰 "몇 시즌 반짝"의 효과가 훨씬 빨리
# 정상으로 되돌아오게 하고, 상/하한도 -10~+12(총 22점, 실측 스쿼드 OVR
# 격차 4~5점의 4배 이상)에서 -4.0~+4.0(대칭)으로 대폭 축소한다 —
# club_strength는 이제 "장기 전력"이 아니라 "최근 몇 시즌 폼" 수준의
# 보조 신호로만 기능한다.
CLUB_STRENGTH_DECAY = 0.70
CLUB_STRENGTH_MIN = -4.0
CLUB_STRENGTH_MAX = 4.0

# [2026-08 버그수정, 신민용 리포트: "명문팀이 한 번 나쁜 시즌을 겪으면
# 다시는 2위 안에도 못 든다 — 작년 성적이 계속 유리하게 가는 보정이
# 있는 것 같다"] 실측 확인: 분데스리가 1부 팀들의 순수 스쿼드 OVR
# 격차는 88.6~93.2(약 4.6점)뿐인데, club_strength는 -10~+12(총 22점)
# 스윙을 만들어서 매치 시뮬레이션(_team_avg_ovr)에 그대로 더해지고
# 있었다 — 그 결과 무명 하위팀(카를스루에 SC, 로트바이스 에르푸르트/
# 오버하우젠 등)이 최근 몇 시즌 성적만으로 club_strength가 상한에
# 붙어 실효 강도 103~104까지 올라가고, 반대로 바이에른 뮌헨(98.0)/
# 레버쿠젠(93.2)은 그보다 낮게 나왔다 — 스쿼드 실력이 아니라 최근
# 몇 시즌 성적(club_strength, 그 자체가 최근 성적으로 갱신되는 값)이
# 경기 결과를 지배하는 자기강화 루프가 만들어진 것. club_strength
# 자체의 상/하한(위 MIN/MAX)은 부전승 방어선(CLUB_STRENGTH_RELEGATION_
# FLOOR)이나 신인 OVR 보정(CLUB_STRENGTH_OVR_BONUS_*) 등 다른 용도에도
# 쓰이므로 그대로 두고, "매치 시뮬레이션에 실제로 더해지는 양"만 이
# 가중치로 줄인다 — 순수 스쿼드 격차(약 4~5점)와 비슷한 수준(최대
# ±3점 안팎)이 되도록, 있으나 스쿼드 실력을 뒤엎지는 못하는 보조
# 요인 정도로 낮춘다.
# [2026-08 2차 재조정, 신민용 확정: 왕조 스노우볼 버그 수정 ③] 그런데도
# 옛 MAX(12.0) 기준 최대 +3.0은 여전히 스쿼드 격차(4~5점)의 절반 이상이라
# 무명팀이 몇 시즌 상위권만 찍어도 명문급 매치 보정을 받는 문제가
# 계속됐다. MAX를 4.0으로 낮춘 것과 함께 가중치도 0.10으로 더 낮춰
# 최대 매치 영향력을 ±0.4(4.0×0.10)까지 줄인다 — 이변은 만들되 왕조는
# 못 만드는 수준.
CLUB_STRENGTH_MATCH_WEIGHT = 0.10

# [2026-08 신설, 신민용 설계 확정: "명문팀 우승 비율이 너무 낮다 —
# 잉글랜드 20%/스페인 15%/이탈리아 15%/독일 10%/프랑스 15%인데, 목표는
# 잉글랜드 55~70%/스페인 70~85%/이탈리아 60~75%/독일 65~85%/프랑스
# 60~75%"] club_strength(동적, 실적 기반)만으로는 등급별 우승 비율
# 목표에 크게 못 미쳤다 — 실측(20시즌): 독일 2/20(10%), 스페인 3/20(15%)
# 등 현실의 "특정 최상위권 지배력이 강한 리그" 느낌이 전혀 안 났다.
# CLUB_STRENGTH_MATCH_WEIGHT로 club_strength의 매치 영향력을 줄인 것과
# 별개로, 명문 등급 자체가 주는 "제도적 우위"(선수단 깊이·이적 예산·
# 코칭 인프라 등 시즌 성적과 무관하게 꾸준한 요소)를 매치 강도에 직접
# 더한다 — 예전에 있다가 club_strength로 대체되며 사라진 정적
# PRESTIGE_MATCH_BONUS(8.0, 전체 명문팀 동일)를 등급별로 차등 부활시킨
# 것. 3급(레알/바이에른급)이 가장 크고 2급, 1급 순으로 작아진다 —
# club_strength(변동)와 이 보너스(고정)가 합산되어 매치에 반영된다.
# [잠정값 — 실측 후 조정 예정]
# [2026-08 1차 조정] 6/4/2로 20시즌 실측한 결과: 독일(3급 팀이 바이에른
# 하나뿐)은 70%로 목표(65~85%)에 정확히 들어맞았는데, 잉글랜드/스페인/
# 이탈리아/프랑스는 90~100%로 심하게 오버슈팅했다 — 원인은 그 나라들이
# 3급 팀을 "여러 개"(잉글랜드 3팀, 스페인 2팀, 이탈리아 3팀) 갖고 있어서,
# 같은 보너스를 받는 강팀들끼리 우승을 나눠 가지며 "명문팀 전체 우승
# 비율"이 거의 다 쓸어가 버린 것 — 개별 팀 우승 확률은 그대로여도
# "3급 팀 중 누군가"가 이길 확률은 그 수만큼 곱으로 커진다. 독일처럼
# 3급이 1팀뿐인 나라에 맞춘 값을 그대로 다른 나라에 적용하면 항상
# 과대해진다. 보너스 자체를 낮춰서 재조정한다.
# [2026-08 3차 재조정, 신민용 확정: 왕조 스노우볼 버그 수정 ⑤] club_strength
# 쪽 매치 영향력을 12×0.25=3.0 → 4×0.10=0.4로 대폭 줄이면서, 감쇠 없이
# 세이브 내내 고정으로 붙는 이 값(+4.0/+2.5/+1.2)이 상대적으로 훨씬 더
# 커져 "뮌헨은 경기 시작부터 +4" 식의 결정론적 우위가 오히려 두드러지게
# 됐다. PRESTIGE_WEIGHT_BY_LEVEL(선수단이 강하게 구성될 확률)은 그대로
# 두고, 이미 구성된 선수단에 매 경기 직접 더해지는 이 고정 보너스만
# club_strength와 같은 비율로 축소한다 — "명문이라 좋은 선수단을 가질
# 확률이 높다"는 유지하되 "명문이라 무조건 매 경기 +4"는 없앤다.
# [2026-09 재조정 완료, 신민용 확정: "발롱도르 2002 breakdown까지 다시
# 보니 이 값은 실제로 버그가 아니라 왕조 스노우볼 수정(club_strength
# 매치 가중치 12×0.25=3.0→4×0.10=0.4 축소) 때 같이 5배 과대 축소된
# 것으로 보인다 — club_strength는 그대로 두고 이 정적 보너스만 독립적으로
# 재조정하자"] club_strength/OVR 생성 로직은 전혀 안 건드리고 이 상수만
# 바꿔가며, 새 세이브(1년차부터, 프레스티지 스쿼드 우위가 처음부터
# 누적되도록)에서 독일(레벨3 단일 클럽 — 바이에른 뮌헨) 우승률을 실제
# 경기 시뮬레이션으로 측정해 반복 조정했다.
#   - 3.0/2.0/1.0 테스트(15시즌): 바이에른 3/15=20% — 목표(65~85%) 크게
#     미달. 원인: club_strength가 이미 상한(±4.0)에서 포화돼 명문팀
#     간에도 차이를 못 만들고, OVR 생성 자체도 "격차 압축"(ace_lo, 팀간
#     최대 4~5점) 설계라 정적 보너스 혼자 이 간극을 못 메꿈.
#   - 5.0/3.3/1.7 테스트(같은 세이브 이어서 11시즌): 바이에른 7/11=63.6%,
#     최근 6시즌만 보면 5/6=83% — 스쿼드 우위가 누적되며 목표 구간에
#     안착하는 추세 확인. 최종값으로 채택.
# 잉글랜드/스페인/이탈리아/프랑스처럼 레벨3 클럽이 여러 개인 나라는
# "그 나라 레벨3 클럽 중 누군가 우승"할 확률이 곱으로 커지므로(2818줄
# 1차 조정 히스토리 참고) 독일보다 낮은 목표 구간(각 리그 문서 목표치)을
# 그대로 유지 — 이번 조정은 절대값만 올렸을 뿐 나라별 상대 배율은
# 안 건드렸으므로 그 목표들도 비례해서 같이 올라간다.
# [확인] 2002 발롱도르 회귀 기준(T72 28.03 vs X4Q 27.38)은 이 상수와
# 완전히 무관한 별도 파이프라인(_score_ballon_candidate은 트로피 점수를
# _get_team_trophy_bonus/_get_player_intl_bonus로만 계산 — 둘 다
# PRESTIGE_LEVEL_MATCH_BONUS를 참조하지 않음)이라 이 값 변경으로 흔들리지
# 않는다.
PRESTIGE_LEVEL_MATCH_BONUS = {3: 5.0, 2: 3.3, 1: 1.7}
# new_game 시 정적 명문팀 리스트를 초기 시드로만 환산할 때 쓰는 등급별
# 시작값(PRESTIGE_WEIGHT_BY_LEVEL 3/2/1단계에 대응, data/prestige_clubs.py
# 참고). 이후로는 이 초기값도 매 시즌 CLUB_STRENGTH_DECAY로 서서히
# 깎이므로, 실적이 안 따라주는 명문팀은 몇 시즌 안에 평범해진다.
CLUB_STRENGTH_SEED_BY_PRESTIGE_LEVEL = {3: 6.0, 2: 4.0, 1: 2.0}

# [2026-08 신설, 신민용 확정: "club_strength가 경기력엔 반영되는데 정작
# 선수단(_retire_and_replace 신인 OVR)에는 안 이어진다"] 실측(진단 로그)
# 확인 결과: 아스널은 club_strength가 +5.48→+8.80으로 거의 2배 회복됐는데
# 정작 스쿼드 평균 OVR은 89.0→88.0으로 오히려 소폭 하락했다 — club_strength
# (경기 승률/강등 방어에만 쓰임)와 실제 선수 생성이 완전히 단절돼 있었기
# 때문. 이제 _retire_and_replace()의 신인 목표 OVR에 club_strength 기반
# 보정을 더한다: 보정 = clamp(club_strength * K, MIN, MAX).
#   - K=0.3 기준: club_strength +10 → +3.0 / -10 → -3.0 정도로, 티어 하나당
#     감쇠폭(STEP=8)을 완전히 뒤집진 않으면서도 실제 영향을 준다.
#   - MIN/MAX로 상하한을 걸어 "명문이라 무한 보호"나 "몰락이라 무한 악화"를
#     막는다 — 하한을 상한보다 살짝 좁게 잡은 이유: 이미 존재하는
#     PRESTIGE_LEVEL_OVR_BONUS(양수 전용, +1.2~+1.8)와 중첩되므로, 상한
#     쪽은 그 위에 얹혀도 과하지 않게, 하한 쪽은 몰락한 팀도 완전히
#     리그 바닥으로 꺼지지만은 않게 비대칭으로 뒀다.
#   - 기존 PRESTIGE_LEVEL_OVR_BONUS는 그대로 유지(신민용 지시: "1차
#     실험은 기존 것 유지한 채로 얹어서 봐야 어느 쪽 효과인지 안다") —
#     추후 실측 후 조정.
CLUB_STRENGTH_OVR_BONUS_K = 0.3
CLUB_STRENGTH_OVR_BONUS_MIN = -3.0
CLUB_STRENGTH_OVR_BONUS_MAX = 4.0

# [2026-08 신설, 신민용 확정: "토트넘이 음수 보정 때문에 3부 안정 상태에서
# 4부로 추가 추락했다 — 이미 회복 가능성 있던 팀의 회복까지 막는 부작용"]
# 시드 고정 통제실험(같은 시작점) 결과, club_strength 보정을 넣었을 때
# 아스널(양수, +5.48→+8.80)은 2부→1부 승격까지 성공했고 첼시(음수지만
# -8 안팎에서 유지)는 4부 추락을 막았지만, 토트넘(음수, -6~-9로 바닥에
# 붙어있던 케이스)은 오히려 3부 안정(83→84.6)에서 4부 붕괴(72.9)로
# 악화됐다 — "이미 죽어가는 팀을 더 빨리 죽이는" 비대칭 위험이 실측으로
# 확인됨. 이후 다중 시드 실험(아래 CLUB_STRENGTH_OVR_BONUS_MODE 참고)으로
# symmetric(양+음 모두 반영)과 positive_only(음수는 페널티로 안 씀, 회복
# 보너스 전용) 두 방식을 비교했다. 기본값은 실험 결과를 반영해 정한다 —
# 자세한 실험 결과와 최종 채택 근거는 이 변경을 보낸 대화 메시지에 있음.
#   "symmetric":     bonus = clamp(club_strength * K, MIN, MAX)  — 양쪽 다 반영
#   "positive_only": bonus = clamp(max(0, club_strength) * K, 0, MAX)  — 회복만, 처벌 없음
#   "off":           bonus = 0  — 기존 동작(비교용 베이스라인)
# [2026-08 재조정, 신민용 확정: 왕조 스노우볼 버그 수정 ④] positive_only는
# "잘하는 팀은 계속 보너스, 못하는 팀은 페널티 없음"이라는 비대칭이라
# club_strength 상한에 붙은 팀의 실제 선수단 OVR이 세대교체를 거치며
# 계속 우상향하기만 하는 원인 중 하나였다. 토트넘 사례(이미 죽어가는
# 팀을 더 빨리 죽인다)로 positive_only를 택했던 건데, club_strength
# MIN/MAX 자체를 -10~+12 → -4~+4로 크게 좁힌 지금은 하방 폭도 훨씬
# 완만해졌으므로 같은 부작용이 재현될 위험이 낮다고 보고 symmetric으로
# 되돌린다.
CLUB_STRENGTH_OVR_BONUS_MODE = "symmetric"

# [2026-08 신설, 신민용 확정: club_momentum 시스템] "이번 시즌 있었던 큰
# 사건(강등, 국제대회 우승 등)이 팀 체급을 그 즉시 확 바꾸지 않고, 몇
# 시즌에 걸쳐 서서히 정상으로 수렴하게" 하는 범용 완충 장치. 강등 스노우볼
# 방지로 처음 만들었지만("relegation_shield"), 국제대회 성적처럼 다른
# 이벤트에도 같은 틀을 재사용할 수 있게 이름을 club_momentum으로 일반화.
#
# 이벤트 종류(momentum_type)별로 "남은 시즌 수 → (이번 시즌 감쇠계수,
# 임시 보너스)" 스케줄을 정의한다. 감쇠계수는 정상 CLUB_STRENGTH_DECAY
# (0.85) 대신 쓰이고, 보너스는 그 시즌 델타 위에 추가로 얹힌다. 남은
# 시즌이 0이 되면 자동으로 정상 방식(감쇠 0.85, 보너스 없음)으로 복귀.
#
# - relegation_recovery: 강등 직후 붕괴 방지용. 넉넉하게(약함이지만
#   상대적으로 가장 김) — "강등당한 이력 자체가 몇 시즌 버팀목".
#
# [2026-08 재조정, 신민용 리포트: "명문팀들이 15시즌 굴리니 다 강등당하고
# prestige_clubs.py의 0.5% 강등권 목표가 계속 터진다"] 기존 값(최대
# 보너스 1.5)은 club_strength 상한(12.0)에 비해 너무 약해서 실측 매치
# 승률에 거의 영향을 못 줬다 — 그래서 명문팀도 성적이 나쁘면 그냥
# 평범한 팀처럼 강등당했다(club_strength가 이미 무너진 상태에서 시작하는
# 팀에게 겨우 +1.5는 무의미). 두 단계로 나눈다:
#   1) 일반 팀 전체(relegation_recovery): "강등팀은 보통 새 리그에서
#      상위권 재도전팀"이라는 신민용 요청(상위 30% 70%/30~60% 29%/
#      나머지 1%)에 맞춰 예전보다 훨씬 강하게.
#   2) prestige_clubs.py에 등재된 팀은 그 위에 추가로 등급별
#      (relegation_recovery_p3/_p2/_p1) 전용 스케줄을 얹는다 — 등급별
#      "N시즌 내 복귀 확률" 요구(3급 90/98/99.5%, 2급 80/94/98%,
#      1급 65/85/92%)에 맞춰 세기와 지속 시즌 수를 등급순으로 차등.
#      (주의: club_strength는 매치 승률에 통계적으로 영향을 주는
#      레버라 "N시즌 내 X% 복귀"를 문자 그대로 보장하진 못한다 — 실제
#      매치 시뮬레이션까지 반영한 정밀 검증은 못 했으니, 이 값으로도
#      계속 못 버티면 알려줘. 그땐 확률표를 그대로 강제하는 별도
#      메커니즘(시즌마다 룰렛 돌려서 미승격이면 강제 승격)을 얹는 걸
#      권장한다.)
MOMENTUM_SCHEDULES = {
    # [2026-08 v3.3 재조정, 신민용+검토 확정: "명문 여부가 아니라 실제로
    # 연속 강등하고 있는가를 봐야 한다"] 일반 팀(prestige_clubs.py 미등재)
    # 최소 보호선을 p1과 맞춘다(4.0→5.5) — "명문이라 보호"가 아니라
    # "일단 다들 최소한의 안전판은 있어야 한다"는 원칙. 기존 비율(2.5/1.5
    # 단계도 같은 배율로 스케일)을 유지해서 감쇠 곡선 모양은 그대로 둔다.
    "relegation_recovery":    {3: (1.00, 5.5), 2: (0.90, 3.5), 1: (0.80, 2.0)},
    "relegation_recovery_p3": {5: (1.00, 9.0), 4: (0.95, 7.5), 3: (0.90, 6.0),
                                2: (0.85, 4.0), 1: (0.80, 2.0)},
    "relegation_recovery_p2": {4: (1.00, 7.0), 3: (0.92, 5.5), 2: (0.85, 3.5), 1: (0.80, 1.8)},
    "relegation_recovery_p1": {4: (1.00, 5.5), 3: (0.90, 4.0), 2: (0.85, 2.5), 1: (0.80, 1.2)},
    # [2026-08 v3.3 신설, 신민용+검토 확정: "연속 강등 가속 방지"] 방금
    # 강등된 팀이 직전 시즌에도 강등당했다면(relegation_streak≥2) — 이건
    # "정상적인 강등"이 아니라 "실력 대비 계속 자기 수준보다 아래로
    # 떨어지고 있다"는 신호라서, prestige 등급과 무관하게 이 스케줄이
    # 별도로 적용된다(강등 시점에 prestige 기반 스케줄과 비교해 더 강한
    # 쪽을 채택 — game_engine.py _process_promotion_relegation 참고).
    # 연속 2회부터 시작, 3회/4회+로 갈수록 더 세고 길게.
    "relegation_recovery_streak2": {3: (1.00, 7.0), 2: (0.90, 4.5), 1: (0.80, 2.5)},
    "relegation_recovery_streak3": {4: (1.00, 8.0), 3: (0.92, 6.0),
                                     2: (0.85, 4.0), 1: (0.80, 2.0)},
    "relegation_recovery_streak4plus": {5: (1.00, 9.0), 4: (0.95, 7.5), 3: (0.90, 6.0),
                                         2: (0.85, 4.0), 1: (0.80, 2.0)},
    "ucl_champion":        {3: (1.00, 1.5), 2: (0.90, 1.0), 1: (0.85, 0.5)},
    # [2026-08 신설] 유로파급/컨퍼런스급 우승 momentum — 대회 위상이 챔스보다
    # 낮은 만큼 부스트도 그만큼 약하게 잡는다(우승 momentum 세기 서열:
    # 챔스 > 유로파 > 컨퍼런스).
    "uel_champion":        {2: (0.95, 0.8), 1: (0.85, 0.4)},
    "uecl_champion":       {2: (0.90, 0.5), 1: (0.85, 0.25)},
    # [2026-08 신설] 클럽월드컵(4년 주기, "세계 최강 클럽" 타이틀)은 챔스보다
    # 조금 더 강하게, 국내컵은 리그/챔스보다 확실히 약하게 — 대회 위상 차이를
    # momentum 세기로도 반영한다. 스케줄만 추가하면 되는 구조라 확장이 쉽다.
    "cwc_champion":          {3: (1.00, 1.8), 2: (0.90, 1.2), 1: (0.85, 0.6)},
    "domestic_cup_champion": {2: (1.00, 0.8), 1: (0.90, 0.4)},
    # [2026-08 신설, 10순위] 슈퍼컵 — 참가 자체가 "챔스 우승/준우승 +
    # 유로파급·컨퍼런스급 우승팀"으로 이미 걸러진 4팀뿐이라 격 자체는
    # 낮지 않지만, 경기 수(3경기)가 적어 momentum 세기는 국내컵과
    # 비슷한 수준으로 잡는다.
    "super_cup_champion":    {1: (0.90, 0.5)},
    # [2026-09 신설, 신민용 요청: "3급 명문팀인데 강등은 안 당했지만
    # 중위권에서 몇 년씩 정체할 때가 있다 — 최소 1~3등은 해야 하는
    # 팀 아니냐"] 핵심 원칙(신민용 확정): "명문이라서" 발동하는 보정이
    # 아니라 "명문인데 장기간 기대 이하 성적을 냈기 때문에" 발동하는
    # 반작용이다 — is_prestige 자체나 club_strength 시딩과는 무관하게,
    # 오직 실적 이력(teams.stagnation_streak, game_engine.py
    # _process_promotion_relegation에서 매 시즌 갱신)으로만 판정된다.
    # relegation_recovery와 스케줄 구조는 같지만(감쇠 완화+club_strength
    # 보너스), 이 momentum의 진짜 핵심 효과는 club_strength가 아니라
    # ai_lifecycle.py의 영입확률(BUY_REPLACEMENT_PROB_BY_GRADE 가산)·
    # 방출강도(_team_category "mid"→"weak" 격상)·대체선수 목표 OVR
    # 가산(STAGNATION_TARGET_OVR_BONUS) 쪽에 있다 — 그 세 곳 모두
    # momentum_type 문자열을 그대로 읽어 판단한다. club_strength 보너스는
    # relegation_recovery류보다 훨씬 약하게 잡는다(순위 자체를 직접
    # 밀어올리는 게 아니라는 원칙 — "발동" 부분은 game_engine.py의 다음
    # 조건으로: 최근 2시즌 연속 9위 이하(STAGNATION_TRIGGER_PCT 이하 랭킹)
    # → weak, 3시즌 연속 → strong).
    "mid_table_stagnation_weak":   {2: (0.90, 1.0), 1: (0.85, 0.5)},
    "mid_table_stagnation_strong": {3: (0.92, 2.0), 2: (0.88, 1.5), 1: (0.85, 1.0)},
}
# 이벤트 발생 시 momentum_seasons_left를 이 값으로 리셋한다(=스케줄 길이).
MOMENTUM_START_BY_TYPE = {k: max(v.keys()) for k, v in MOMENTUM_SCHEDULES.items()}

# [2026-09 신설, "중위권 정체 탈출" momentum 판정 상수] 순위를 백분위(rank/
# n_teams)로 정규화해서 리그 규모가 달라도(18팀/20팀/24팀 등) 같은 기준이
# 적용되게 한다 — 20팀 리그 기준으로 환산하면:
#   STAGNATION_RECOVER_PCT=0.20 → 4위 이내(신민용 "1~4위 정도로 복귀")
#   STAGNATION_TRIGGER_PCT=0.40 → 9위 이하(신민용 "9위 이하", pct>0.40이면
#     20팀 기준 9위(0.45)부터 해당, 8위(0.40)는 제외)
# 그 사이(5~8위권)는 "중위권이면 유지" — streak를 늘리지도 리셋하지도 않는다.
STAGNATION_RECOVER_PCT = 0.20
STAGNATION_TRIGGER_PCT = 0.40
STAGNATION_STREAK_WEAK = 2      # 이 값 이상 연속 정체 시 weak momentum
STAGNATION_STREAK_STRONG = 3    # 이 값 이상 연속 정체 시 strong momentum

# [2026-09 신설] "중위권 정체 탈출" momentum의 실제 핵심 효과 — 신민용이
# 명시한 3가지(영입확률↑/방출강도↑/대체선수 목표OVR↑) 중 club_strength로
# 표현 안 되는 두 가지를 여기서 담당한다(방출강도는 ai_lifecycle.py
# _team_category가 momentum_type을 직접 읽어 "mid"를 "weak"로 격상하는
# 방식이라 여기 별도 상수가 필요 없음). _retire_and_replace의 은퇴 대체
# 로직(영입 확률/목표 OVR)에 그대로 더해진다 — 기존 CLUB_STRENGTH_OVR_
# BONUS/BUY_REPLACEMENT_PROB_BY_GRADE 위에 "추가로 얹는" 방식이라 기존
# 로직 자체는 건드리지 않는다(신민용 요청: "기존 시스템을 뜯어고치기보다
# 그 입력값에 추가 modifier 하나를 얹는 방식이 가장 안전").
STAGNATION_BUY_PROB_BONUS = {
    "mid_table_stagnation_weak": 0.15,
    "mid_table_stagnation_strong": 0.30,
}
STAGNATION_TARGET_OVR_BONUS = {
    "mid_table_stagnation_weak": 2.0,
    "mid_table_stagnation_strong": 4.0,
}

# [2026-08 재설계, 신민용 확정: "prestige_clubs.py 안 팀들만 보호하려던 게
# 아니라, 거기 없는 팀도 약간은 보호받아야 한다"] 처음엔 정적 명문팀
# 리스트(레벨1/2/3)로만 바닥 티어를 판정했는데, 그러면:
#   - 레벨1(토트넘·FC서울급)은 하드 플로어가 아예 없어서 실측에서 1부→4부
#     까지 그냥 밀렸고,
#   - 레벨3(바르사·레알급)도 "3부→4부" 경계에서만 걸려서 1부→2부→3부
#     구간은 무방비였고,
#   - 무엇보다 정적 리스트 밖의 팀(그 세이브 안에서 실제로 몇 시즌간
#     잘해서 강해진 팀)은 아예 대상이 아니었다.
# club_strength(동적 팀 강도, 실제 최근 성적으로 매 시즌 갱신됨)를 기준으로
# 바꾼다 — 정적 리스트가 아니라 "지금 이 세이브에서 실제로 강한 팀"이면
# 명문팀이든 아니든 똑같이 보호 대상이 된다. 명문팀은 시딩값(2~6) 덕에
# 자연히 이 밴드에 먼저 들어가지만, 하드코딩 리스트 밖의 팀도 몇 시즌
# 잘하면 club_strength가 올라가 똑같이 보호받는다 — "명문이라 보호"가
# 아니라 "강해서 보호"로 원칙이 바뀐 것.
# (min_club_strength, 바닥 티어, 그 바닥을 뚫으려 할 때 취소 확률) —
# club_strength가 높은 순으로 정렬. 절대 강등 불가가 아니라 확률적 완충.
# [2026-08 신설] 산하팀(리저브/B팀/유스팀) 1부 승격 제한 feature flag.
# [2026-08 확정] 200시즌 A/B 장기 시뮬레이션(seed=12345, PYTHONHASHSEED=0)
# 검증 완료 — ON 200시즌 동안 AUTO/PO 두 경로 모두 AFFILIATE/REVIEW의
# 1부 진입 0건, 자기참조 0건, 크래시 0건. 반대로 OFF 대조군은 200시즌
# 누적 36건(AUTO 30 + PO 6)이 실제로 1부에 진입해 리그 무결성이 깨짐이
# 확인됐다. 이제 예방적 옵션이 아니라 기본 정책으로 True가 기본값.
# True면 _process_promotion_relegation()의 승격 후보 선정 단계에서
# classification_status가 'NORMAL'인 팀만 승격 후보로 인정한다
# (AFFILIATE/REVIEW는 자동 승격/플레이오프 승격 모두 제외).
AFFILIATE_PROMOTION_RESTRICTION = True
# [2026-10-31 신설, 신민용 확정 — 유스팀 작업 A: 승강 규칙] 모구단 > 첫째 유스 > 둘째 유스 … 부수 순서(affiliate_tiers.py
# 모듈 설명 참고). True면 위 일괄 제외 대신 "위 팀이 갈 수 있는 가장 낮은 부보다 위로는 승격 불가"로 판정하고, 위 팀과
# 같은 부가 되면 강제 강등(연쇄, 강등 자리 우선 차지·부족하면 강등·승격 수 확장), PO 뒤 충돌은 맞교환, 새 월드는 생성 때
# 바로잡는다. 예전의 충돌 시 1군 콜업(최대 3명)은 이 경로에서 쓰지 않는다. 검증 중 비교용 스위치 — 채택 시 제거.
# False면 예전과 100% 동일.
AFFILIATE_LADDER_RULES = True

# [2026-08 신설] 산하팀 tier 보정 로직의 감사 로그(tier_audit.jsonl) 기록
# 여부. 이건 정식 게임 기능이 아니라 "산하팀이 부모팀과 tier가 역전되는
# 잔존 버그" 추적 전용 디버깅 계측이다 — 실제 플레이에서는 매 시즌마다
# 불필요한 로그 파일이 쌓이면 안 되므로 기본값은 False.
# 다음 세션에서 "동적 tier 역전 추적"을 다시 시작할 때만 True로 켜고,
# 끝나면 다시 False로 되돌릴 것. (감사 로그를 만드는 코드 자체는
# 지우지 않고 그대로 남겨뒀다 — 이 플래그로 파일 기록만 켜고 끈다.)
TIER_AUDIT_LOGGING = False

# [2026-08 제거, 신민용 확정: "강등 자체를 막으면 안 된다"]
# 예전엔 여기 CLUB_STRENGTH_RELEGATION_FLOOR로 "club_strength가 임계값
# 이상이면 확률적으로 강등을 취소하고 대신 순위표상 더 위였던 팀을
# 대신 강등시키는" 로직(_process_promotion_relegation 안)이 있었다.
# 그런데 이건 매치 시뮬레이션이 다 끝나고 순위(승점→득실차)까지 이미
# 확정된 뒤에 그 결과 자체를 뒤집는 사후 조작이었다 — "19·20위는
# 안 내려가고 대신 17·18위가 강등"되는, 순위표 의미가 훼손되는 결과가
# 실제로 나왔다(2026-08 리포트).
# 강팀이 실제로 잘 안 떨어지게 하려면 이미 있는 CLUB_STRENGTH_MATCH_WEIGHT
# (경기 "결과가 나오기 전" 매치 강도 자체에 반영되는 값)로 처리하는 게
# 맞는 경로라, 이 상수와 그 사용처는 완전히 제거했다. 다시 추가하고
# 싶어지더라도 "순위 확정 후 결과를 바꾸는" 방식은 피할 것.


# [2026-08 신설, 신민용 확정: "일반 강등팀 하부리그 안착 분포"] 예전엔
# 일반(비명문) 강등팀도 명문팀과 마찬가지로 새 리그 상위 25%(pct=0.75)
# 지점 하나로 완전히 결정론적으로 이동시켰다 — 강등된 원인(원래 스쿼드가
# 약해서/불운해서 등)과 무관하게 "강등만 당하면 다들 새 리그 상위권에서
# 시작"하는 부자연스러운 구조였다. 신민용 요청에 따라, 목표 지점을
# 고정값이 아니라 "구간을 먼저 확률로 뽑고, 그 구간 안에서 다시 균등난수로
# percentile을 뽑는" 2단계 방식으로 바꾼다 — 같은 팀이라도 강등할 때마다
# 다른 지점에 착지할 수 있다.
#
# (lo_pct, hi_pct, weight) 튜플의 리스트. lo_pct/hi_pct는
# _cached_league_strong_ovr()/get_league_strong_ovr류 함수가 쓰는 것과
# 동일한 pct 관례(0.0=새 리그에서 가장 약한 팀 지점, 1.0=가장 강한 팀
# 지점 — sorted(team_avgs) 오름차순 인덱싱 기준)를 그대로 쓴다. weight는
# 이 구간이 뽑힐 확률(전체 합 1.0).
#
# 신민용이 준 요구사항은 "그 강등팀이 하부리그에서 차지할 순위 구간"
# 기준(예: 상위 1~10% = 새 리그에서 등수로 봤을 때 최상위 1~10위 구간)
# 이라 "상위 X%"는 강한 쪽이므로 pct 관례로는 (1 - X/100)에 가깝다.
# "강등권"(진짜 위험한 하위권 중에서도 최하단)은 "하위 40%" 안에 포함된
# 부분집합으로 보고, 두 구간이 서로 겹치지 않도록 강등권 몫(하위 10%)을
# 하위40% 쪽에서 미리 떼어냈다 — prestige_clubs.py의 상위권/중위권/
# 하위권/강등권 4단 구분과 같은 관례(강등권은 하위권 중 최하단 서브셋).
#   상위 1~10%(랭크)  → pct [0.90, 1.00]  15%
#   상위 10~25%(랭크) → pct [0.75, 0.90)  30%
#   상위 25~40%(랭크) → pct [0.60, 0.75)  30%
#   40~60%(랭크)      → pct [0.40, 0.60)  18%
#   하위 40%(랭크, 강등권 제외) → pct [0.10, 0.40)  6%
#   강등권(랭크 최하단) → pct [0.00, 0.10)  1%
# 명문팀(prestige_level 1~3)에는 적용하지 않는다 — 명문팀은 기존처럼
# 상위 25%(pct=0.75) 고정 지점을 그대로 유지한다(_process_promotion_
# relegation 참고). 필요하면 나중에 명문팀 전용 분포도 별도로 설계 가능.
GENERAL_RELEGATION_LANDING_BANDS = [
    (0.00, 0.10, 0.01),   # 강등권
    (0.10, 0.40, 0.06),   # 하위 40%(강등권 제외)
    (0.40, 0.60, 0.18),   # 40~60%
    (0.60, 0.75, 0.30),   # 상위 25~40%
    (0.75, 0.90, 0.30),   # 상위 10~25%
    (0.90, 1.00, 0.15),   # 상위 1~10%
]


def sample_general_relegation_landing_pct() -> float:
    """GENERAL_RELEGATION_LANDING_BANDS 확률표에 따라 구간을 하나 뽑고,
    그 구간 안에서 다시 균등난수로 percentile(pct, 0.0~1.0)을 하나 뽑아
    반환한다. 반환값은 _cached_league_strong_ovr(league_id, pct=...)에
    그대로 넘길 수 있는 형식이다."""
    r = random.random()
    cum = 0.0
    for lo, hi, w in GENERAL_RELEGATION_LANDING_BANDS:
        cum += w
        if r <= cum:
            return random.uniform(lo, hi)
    # 부동소수 누적오차로 cum이 1.0에 살짝 못 미쳐 루프를 다 돌아버리는
    # 경우에 대한 안전망 — 마지막 구간에서 뽑는다.
    lo, hi, _ = GENERAL_RELEGATION_LANDING_BANDS[-1]
    return random.uniform(lo, hi)


# [2026-09 신설, 신민용 리포트: "prestige_clubs.py 팀들은 강등당해도 최대
# 3년 안에 복귀하게 해뒀는데 복귀를 못하고 계속 강등당한다 — 이겼던 팀이
# 보너스를 받거나 승격한 팀이 무언가를 받아서 그런 것 같다"] 원인 확인:
# 위 GENERAL_RELEGATION_LANDING_BANDS 주석에 이미 적혀 있듯, 명문팀은
# 등급(1~3) 구분 없이 무조건 하위 리그의 상위 25%(pct=0.75) 지점에만
# 착지했다 — "상위 25%"는 그 리그에서 1등을 확신할 수 있는 자리가 아니라
# 그냥 중상위권일 뿐이라, 다른 팀이 club_strength(실적 기반, update_
# club_strength_after_season)를 잘 쌓거나 자기 나름대로 좋은 시즌을 보내면
# (사용자가 말한 "이겼던 팀의 보너스") 얼마든지 순위에서 앞설 수 있었다.
# 실제로 강등 회복 momentum(relegation_recovery_p1/p2/p3, MOMENTUM_
# SCHEDULES)의 club_strength 보너스도 CLUB_STRENGTH_MIN~MAX(-4~+4)에
# 그대로 클램프되므로, 착실히 잘하고 있는 다른 팀이 정상적으로 도달할 수
# 있는 상한과 사실상 같은 수준으로 눌린다 — 즉 명문팀의 진짜 우위는
# "3년 안 복귀를 보장할 만큼" 크지 않았다. 등급이 높을수록 그 리그
# 최상위에 훨씬 가깝게 착지하도록(3급=거의 확실한 1위권, 2급=최상위권,
# 1급=상위권) 등급별로 나눈다 — _process_promotion_relegation의 강등
# 착지 지점 계산이 이 값을 쓴다.
PRESTIGE_RELEGATION_LANDING_PCT = {3: 0.97, 2: 0.92, 1: 0.85}

# [2026-09 신설, 신민용+GPT 협업: "명문팀은 은퇴자를 유망주 즉시 생성으로
# 채우지 않는다 — 먼저 시장에서 검증된 선수를 영입 시도하고, 정말 적합한
# 선수가 없을 때만 자체 유스 생성을 fallback으로 쓴다"] 지금까지
# _retire_and_replace는 명문팀이든 아니든 항상 그 자리에 16~21세 원석을
# 새로 심었다 — 현실은 반대로, 큰 팀일수록 은퇴 공백을 이미 어딘가에서
# 검증된 선수를 사와서 메우고, 진짜 어린 원석은 작은 팀에서 자라다가
# 이적으로 올라가는 피라미드 구조다. 등급이 높을수록 "영입으로 채울
# 확률"을 높게 잡는다(신민용이 직접 제시한 표) — 못 채우면(확률 미달 또는
# 적합한 후보가 시장에 없음) 기존 유스 생성으로 자연히 폴백한다.
BUY_REPLACEMENT_PROB_BY_GRADE = {
    "SS": 0.90, "S": 0.85, "A": 0.70, "B": 0.50,
    "C": 0.30, "D": 0.10, "E": 0.10, "F": 0.05,
}
# prestige_level(명문 등급, prestige_clubs.py)이 이 문턱 이상이면, 그 팀이
# 등록된 나라의 리그 등급이 SS/S가 아니어도 최소 S급 취급으로 위 표를
# 적용한다 — "명문은 명문"이라는 원칙(다른 명문 보정들과 동일)을 여기도
# 맞춘다.
BIG_CLUB_PRESTIGE_THRESHOLD = 2
# 영입 후보를 찾을 때 목표 OVR(은퇴자가 원래 있던 자리의 "성인 잠재치")
# 대비 허용하는 폭 — (아래로 허용치, 위로 허용치). "레알 마드리드 평균
# 89면 84~90 정도를 찾는다"는 신민용 예시에 맞춰, 목표보다 살짝 낮은
# 선수까지는 넉넉히 허용하고 위로는 좁게(과분한 선수는 애초에 시장에
# 잘 안 나옴) 잡는다.
BUY_REPLACEMENT_OVR_BAND = (10, 4)
# 영입 후보 중 이 나이 이하면 성장여력을 감안해 뽑힐 가중치를 올린다
# ("젊고 성장 가능성이 높은 선수" 우선순위).
BUY_REPLACEMENT_YOUNG_AGE = 26
BUY_REPLACEMENT_YOUNG_WEIGHT = 1.6

# [2026-09 신설, 신민용 요청: "유럽 1부리그 팀들은 특히 잘하는 선수를
# 영입하려는데, 3급은 압도적인 선수를, 2급/1급은 상대적으로 덜한 선수를
# 노려야 한다 — 현실에도 토트넘은 강등은 안 당해도 17위·16위인 적이
# 있으니"] 위 BUY_REPLACEMENT_*는 "은퇴 자리가 생겼을 때만" 작동하는데,
# 그거랑 별개로 명문팀은 은퇴와 무관하게 상시로 세계 시장에서 스카우팅
# 업그레이드를 시도해야 한다(ai_lifecycle._prestige_scouting). 등급이
# 높을수록 그 포지션 세계 랭킹에서 훨씬 좁고 높은 상위권에서만 후보를
# 찾는다 — 3급은 세계 최상위 0.5%(사실상 그 포지션 최정상급)까지 노리고,
# 2급은 상위 3%, 1급은 상위 10%(그냥 "지금보다 확실히 나은" 정도)만
# 본다. 1급이 압도적 인재까지 넘보지 않게 하는 게 "토트넘이 항상 최정상급
# 스쿼드는 아니다"를 만드는 핵심 장치다.
# [2026-09 수정, 헤드리스 재검증 중 자체 발견] 처음엔 "그 등급의 상위
# 몇% *이내*"(누적)로 잘라서, 1급(상위10%)이 3급 몫(상위0.5%)까지
# 그대로 포함해버렸다 — 그러면 세비야(1급)가 세계 3위급(97) 선수를
# 뽑는 등 "1급은 압도적인 선수를 노리면 안 된다"는 요청과 어긋났다.
# 이제 등급별로 겹치지 않는 구간(위 등급의 몫은 제외)으로 나눈다 —
# 3급=최상위 0~0.5%, 2급=0.5~3%, 1급=3~10%.
PRESTIGE_SCOUT_BAND = {3: (0.0, 0.005), 2: (0.005, 0.03), 1: (0.03, 0.10)}
# 시즌당 명문팀 하나가 스카우팅을 "시도"하는 포지션 개수 — 매 시즌 전
# 포지션을 싹 다 갈아치우는 게 아니라, 가끔 한두 자리만 업그레이드를
# 노리는 정도로 제한한다(등급이 높을수록 조금 더 적극적).
PRESTIGE_SCOUT_ATTEMPTS_PER_SEASON = {3: 2, 2: 1, 1: 1}
# 지금 그 자리 선수보다 최소 이만큼은 OVR이 높아야 "업그레이드"로 보고
# 스카우팅을 시도한다 — 이미 그 자리가 강하면(격차가 안 나면) 자연히
# 스카우팅이 안 일어난다.
PRESTIGE_SCOUT_MIN_GAP = 3

# [2026-09 신설, 신민용 요청: "잠재력이 team_cap에 종속되면 안 된다 — 한국
# 하위팀 유망주도 잠재력만 있으면 해외 명문팀에 발굴돼 이적할 수 있어야
# 한다"] 위 PRESTIGE_SCOUT_*(_prestige_scouting)는 "지금 당장의 실력
# 업그레이드"만 본다 — 후보를 현재 OVR 상위 퍼센타일에서 찾으므로, 잠재력은
# 높지만 소속팀 team_cap에 막혀 현재 OVR이 낮은 선수는 애초에 후보 풀에
# 들어오지도 못한다. ai_lifecycle._prestige_potential_scouting은 현재 OVR이
# 아니라 "potential_ovr − 소속팀 team_cap" 격차만 보는 별도 통로 —
# 데려오는 시점엔 당장 도움이 안 되는(심지어 벤치보다 약한) 선수일 수
# 있다는 게 핵심(현실의 "잠재력 보고 데려오는 유스 영입"에 대응).
#
# [2026-09 수정, 신민용 지적: "한계재능(potential_ovr) 90은 리버풀한테
# 벤치급이다 — 왜 그런 선수를 발굴하러 가나" + "6시즌 검증에서 22세
# OVR60짜리가 곧장 리버풀로 간 건 비현실적"] 두 가지를 고친다.
# (1) 발굴 문턱을 전 세계 공통 90 하나로 두지 않고 목적지 명문 레벨별로
#     차등화 — 3급(레알/리버풀/PSG급)은 진짜 세계적 재목(96+)만, 2급은
#     93+, 1급(그냥 "국내 명문" 수준)은 기존 90 그대로. 레벨이 낮을수록
#     상대적으로 덜 대단한 원석도 노려볼 만하다는 뜻(PRESTIGE_SCOUT_BAND가
#     이미 "3급은 최상위 0.5%만, 1급은 상위 10%까지"로 등급별 눈높이를
#     나누는 것과 같은 원리).
# (2) potential_ovr만 보고 현재 실력을 전혀 안 보면 "17세 잠재력만 있고
#     현재 OVR은 바닥"인 선수까지 명문팀이 곧장 데려가는 비현실적인
#     그림이 나온다 — 나이별로 "그래도 이 정도는 이미 보여준 상태"라는
#     현재 OVR 하한을 같이 요구한다(나이가 어릴수록 낮게, 다 클수록
#     높게 — 22세인데 아직 OVR 60이면 잠재력이 아무리 높아도 발굴 서사
#     자체가 성립하지 않는다는 지적 반영).
POTENTIAL_SCOUT_MIN_POTENTIAL_BY_LEVEL = {3: 96, 2: 93, 1: 90}
# [2026-09 수정, 신민용 지적: "22세인데 OVR60이 리버풀 스카우팅 대상이 되는
# 건 말이 안 된다"] 처음엔 나이별 절대 OVR 숫자(17세60/18세65.../22세78)로
# 뒀는데, 헤드리스로 돌려보니 후보가 403명 → 2명으로 폭락했다 — 원인은
# team_cap이 낮은 나라(한국 75 등)는 그 나라 안에서 아무리 잘 커도 절대
# 숫자 자체(78)를 넘을 수 없어서, 정작 이 기능을 만든 이유였던 "한국 등
# 하위리그 원석"이 전부 걸러져버렸기 때문이다(이 gap 조건을 만족하는
# 선수는 정의상 자기 team_cap보다 한참 위의 잠재력을 가졌으니, 절대
# 숫자가 아니라 "자기 team_cap 대비 상대적으로 어디까지 왔는가"로 봐야
# 한다). 그래서 절대 OVR이 아니라 "소속팀 team_cap 대비 비율"로 바꾼다 —
# 나이가 많을수록 자기 환경의 상한에 더 가까이 와 있어야 발굴 후보로
# 본다(22세인데 team_cap의 88%도 못 왔으면 "그 좁은 리그에서도 아직
# 안 통하는" 선수라 발굴 서사가 안 맞는다는 뜻).
POTENTIAL_SCOUT_MIN_OVR_FRAC_BY_AGE = {
    17: 0.55, 18: 0.62, 19: 0.70, 20: 0.77, 21: 0.83, 22: 0.88, 23: 0.90,
}
# [2026-09 추가, 신민용 지적: "한계수치(잠재력) 90인 선수를 리버풀이 왜
# 데려가나 — 벤치급인데" 확인 중 재발견] 위 team_cap 대비 상대 하한만으론
# "자기 나라에선 최상급이지만 절대치로는 OVR 20~30대"인 선수까지 레벨3
# (리버풀·바이에른급) 목적지로 그대로 통과했다(3부 국가리그처럼 team_cap
# 자체가 28인 나라면 그 90%인 25만 넘어도 통과돼버림) — 잠재력이 아무리
# 좋아도 이 정도 절대 수준은 명문팀이 직접 데려갈 원석이 아니라 그 아래
# 단계(자국 상위팀·해외 중소리그)가 먼저 채갈 몫이다. 목적지 레벨별
# 절대 OVR 하한을 추가로 요구한다(레벨이 높을수록 기준도 높다).
POTENTIAL_SCOUT_MIN_ABS_OVR_BY_LEVEL = {3: 60, 2: 50, 1: 42}
POTENTIAL_SCOUT_MIN_GAP = 15         # potential_ovr - 소속팀 team_cap 최소 격차
POTENTIAL_SCOUT_MAX_AGE = 23         # 이 나이 이하만 대상(다 큰 선수는 발굴 서사에 안 맞음)
# 명문 레벨별 "이번 시즌에 이 팀이 실제로 발굴을 시도할 확률" — 시즌마다
# 전 세계 명문팀이 다 같이 도는 게 아니라 가끔 한 팀만 걸리는 정도의
# 희귀한 이벤트로 남긴다(3급일수록 스카우트 네트워크가 넓다고 보고 조금
# 더 자주 시도).
POTENTIAL_SCOUT_PROB_BY_LEVEL = {3: 0.35, 2: 0.15, 1: 0.06}


# [2026-09 신설, 신민용 요청: "이적 종류(이적/임대)도 구분해야 한다"] AI
# 이적시장(_transfer_market)에서 이동하는 선수 중 일부를 완전이적 대신
# 임대로 처리한다 — "AI는 단순해야 한다" 원칙대로, 나이 하나만으로
# 가볍게 가른다(어릴수록 스쿼드 depth 확보/성장 목적의 임대가 현실적으로
# 더 흔함).
AI_LOAN_PROBABILITY_YOUNG = 0.25   # 23세 이하
AI_LOAN_PROBABILITY_OLD = 0.08     # 24세 이상
AI_LOAN_DURATION_YEARS = (1, 2)    # 임대 기간(년) 범위
# [2026-09 신설, 신민용 확정: "브라질 용병(국적 브라질이며 해외에서 뛰는
# 선수)의 %가 전체 용병의 10%로 — S급 리그들은 이대로, A급 리그부터
# 아래까지"] database._pick_nationality가 외국인 슬롯으로 정해진 자리에서
# 이 확률로 곧장 브라질을 고르고, 나머지 자리는 브라질을 뺀 기존 추첨을
# 그대로 쓴다(그래야 "기존 추첨에서 우연히 나온 브라질"까지 더해져 10%를
# 넘지 않는다). 브라질 리그 자체(브라질 국적 = 자국 선수)와 아래 면제
# 등급 리그는 예전 그대로다. 5시즌 헤드리스 실측 기준 수정 전 A급 이하
# 브라질 비율은 3.1%였다.
BRAZIL_FOREIGN_SHARE = 0.10
BRAZIL_FOREIGN_EXEMPT_GRADES = ("SS", "S")
# [2026-10 신설, 신민용 확정: "생성 10%는 맞는데 이적시장 희석으로 5시즌 후
# 8.3% — 생성비율을 등급별로 올리는 건 결과 맞추기용 보정이라 기각, 브라질
# 축구의 선수 수출량으로 10%가 자연스럽게 유지되게"] 브라질 수출 경로.
# 브라질 클럽 소속 브라질 국적 선수가 _transfer_market에서 이적 대상으로
# 뽑히면, 출발 부수별 확률로 목적지 후보를 "A~F급 나라(브라질 제외)의
# 1~2부 팀"으로 바꾼다(ai_lifecycle._try_brazil_export). 목적지 판정(OVR
# 상·하한, 외국인 정원, 격차·인원·포지션 수요 가중치, 계약기간)은 기존 그대로.
# 실측(새 월드 1시즌): 브라질 1부 OVR 83~89는 A급에만 들어갈 수 있고 A급은
# 이미 브라질 9.9%라 1부는 0. 2부(77)→A/B, 3부(69)→C, 4부(59)→D,
# 5부(51)→E, 6부(43)→F로 수준이 맞물린다. 초기값(5·6부 0.25)에서 시작해
# 두 시드 세트(각 5시즌) 검증으로 확정: 6부 0.25는 F에 못 닿고 E로 몰려
# E 11.2%, 5부 0.25는 D 11.2~11.6%로 과잉 → 둘 다 0.18. 확정값 기준 S5
# A~F 전체 브라질 비율 10.0/9.9%(기준선 8.6%), SS/S·외국인 총량·브라질
# 국대·이적시장 시간 부작용 없음. F급(4~5%)은 F 1부 정원 포화·F 2부 정원
# 0·OVR 격차로 이 경로가 닿지 않는 별도 구조 문제로 남겨둔다.
BRAZIL_EXPORT_ROUTE_P = {1: 0.0, 2: 0.05, 3: 0.12, 4: 0.18, 5: 0.18, 6: 0.18}
BRAZIL_EXPORT_DEST_TIERS = (1, 2)
# [2026-10 수정, 5시즌 실측] 목적지를 A~F 전체로 열어두면 실제 목적지가 한
# 등급 위로 쏠렸다(5부 → C 70 / D 66 / E 33 / F 6) — 하위 등급 1부는
# 외국인 정원이 93~99% 차 있어 빈자리가 있는 상위 등급 2부(C급 2부 평균
# 52.9 ≈ 브라질 5부 51.3)로 흘러, C/D 과잉(10.9%)·E/F 부족(8.5%/5.0%)이
# 생겼다. 출발 부수별로 인접 두 등급만 목적지로 허용한다(확률표는 그대로).
BRAZIL_EXPORT_DEST_BY_TIER = {
    2: ("A", "B"),
    3: ("B", "C"),
    4: ("C", "D"),
    5: ("D", "E"),
    6: ("E", "F"),
}
# [2026-09 신설, 신민용 확정: "FIFA 규정 — 동일 클럽 간 임대는 최대
# 1년(특수한 경우 2년), 한 시즌에 한 구단이 보낼 수 있는 임대 선수 수에도
# 제한이 있다. 최대 2년으로 — 11년 동안 임대로 써진 경우도 있었다"]
# 원인은 둘이었다 — (1) _process_loan_returns가 "복귀할 자리가 없으면 1년
# 연장"을 횟수 제한 없이 반복했고, (2) 임대처가 임대 중인 선수를 다시
# 제3의 팀으로 임대·이적시킬 수 있었다(사슬 임대). 같은 선수가 같은 원
# 소속팀 → 같은 임대처로 간 임대 연수(연장 포함, 그 둘 사이 과거 임대까지
# 누적)가 이 값을 넘지 못한다 — 넘으면 연장 대신 복귀, 새 임대는 남은
# 연수만큼만(남은 게 없으면 임대 대신 완전 이적).
AI_LOAN_MAX_TOTAL_YEARS = 2
# 한 시즌(오프시즌 창 + 그 시즌 겨울 창) 동안 한 구단이 새로 보낼 수 있는
# 임대 / 새로 받을 수 있는 임대 / 같은 두 구단 사이 임대 인원 상한 —
# FIFA 임대 규정(2024/25 시즌부터 각 6명, 동일 구단 간 3명) 기준.
# 상한에 걸린 거래는 임대 대신 완전 이적으로 성사된다(거래 자체는 유지).
AI_LOAN_MAX_OUT_PER_SEASON = 6
AI_LOAN_MAX_IN_PER_SEASON = 6
AI_LOAN_MAX_PER_CLUB_PAIR = 3

# [2026-10 신설, 신민용 확정: "임대 갔다가 거기 계약하는 경우도 있는데 AI든
# 플레이어든 안 되어 있다" + "임대 가서 잘하는 거에 따라 달라지게"] 임대
# 만기 때 임대처가 선수를 완전 영입하는 확률. 사전 조건(원 소속팀 비주전,
# 31세 이하, 23세 이하는 잠재력도 비주전급)을 통과한 선수에게만 적용한다.
#   1) 임대 마지막 시즌 평균평점 구간이 확률 범위를 정한다(경계 안 겹침).
#   2) 범위 안 위치는 AI=임대처 역할(로테이션→하단, 주전→중간, 핵심→상단),
#      내 선수=실제 출전비율(40%→하단, 100%→상단)로 정한다.
#   3) 대기/전력외/유망주(내 선수는 출전 40% 미만)는 평점과 무관하게 0~5%.
#   4) 마지막에 나이 보정을 곱하고 0~60%로 자른다.
# 잠정값 — 헤드리스로 평점 분포·발생률을 본 뒤 조정한다(확률 상향 금지).
LOAN_BUY_RATING_BANDS = (       # (평점 하한, 확률 하단, 확률 상단) — 위에서부터 판정
    (7.50, 0.50, 0.60),
    (7.00, 0.40, 0.50),
    (6.50, 0.25, 0.35),
    (6.00, 0.10, 0.20),
    (0.00, 0.00, 0.05),
)
LOAN_BUY_BENCH_RANGE = (0.00, 0.05)   # 대기/전력외 — 평점 무관
# AI 역할 → 구간 안 위치(0=하단, 1=상단). 없는 역할은 대기 취급.
LOAN_BUY_ROLE_POS = {"핵심": 1.0, "주전": 0.5, "준주전": 0.25, "로테이션": 0.0}   # [2026-11-16] 준주전 = 중간
LOAN_BUY_MIN_PLAY_RATIO = 0.40        # 내 선수: 이 미만이면 대기 취급
LOAN_BUY_AGE_MULT = ((21, 0.8), (26, 1.0), (30, 1.1), (31, 0.9))   # (나이 상한, 배율)
LOAN_BUY_MAX_AGE = 31
LOAN_BUY_YOUNG_MAX_AGE = 23           # 이하면 잠재력도 원 소속팀 비주전급이어야 함
LOAN_BUY_PROB_CAP = 0.60
MY_LOAN_BUY_CHECK_WEEK = 44           # 내 선수: 임대 마지막 시즌 이 주차부터 1회 판정

# [2026-10 신설, 신민용 확정] 내 선수 임대(my_loan.py) — 구단 임대 추진·선수 임대 희망.
# 숫자는 전부 첫 시험값(단위 테스트·시즌 런으로 조정). 임대처 범위는 "임대처 팀 평균 OVR −
# 내 OVR" 허용 구간이고, 포지션 조건(같은 포지션에서 나보다 OVR 높은 선수 < 내 슬롯 수)을
# 같이 통과해야 한다.
MY_LOAN_RANGE = {"육성": (-14, -3), "희망": (-11, 2), "정리": (-17, -5)}
# 기간(반 시즌 수) 비중 — 이동 시점(프리시즌 / 겨울)별.
# [2026-11-20 버그수정] 이동 시점이 4·29주 → 2·27주로 바뀔 때(2026-11-13) 이 표의 키가 4·29로 남아,
# 임대처 탐색(my_loan._pick_halves)이 KeyError로 멈췄다 — 구단 임대 제안·임대 희망 오퍼가 하나도 안 만들어졌고
# 오류는 weekly_hook의 "(건너뜀)" 출력에 묻혔다. 키를 이동 시점 상수에 직접 묶는다(비중 값은 그대로).
MY_LOAN_HALVES_WEIGHTS = {MY_PRESEASON_MOVE_WEEK: {1: 15, 2: 65, 3: 5, 4: 15},
                          MY_WINTER_MOVE_WEEK: {1: 70, 2: 15, 3: 10, 4: 5}}
MY_LOAN_MAX_PAIR_HALVES = 4           # 같은 두 구단 사이 누적 최대 2년(반 시즌 4개)
MY_LOAN_MAX_OFFERS = 3
MY_LOAN_PUSH_WEEKS = (22, 40)         # 구단 임대 추진 판정 주차(상반기 출전 / 시즌 출전)
MY_LOAN_PLAY_RATIO_MAX = 0.30         # 육성·정리 판정 출전 비율 상한(기존 강제 임대 기준)
MY_LOAN_MIN_TEAM_MATCHES = 6          # 팀 리그 경기가 이보다 적으면 판정하지 않음
MY_LOAN_YOUTH_MAX_AGE = 23
# [2026-10 육성 판정 ③, 신민용 확정] 육성 = 23세 이하 + 리그 선발 비율(선발 ÷ 팀 리그 경기)
# 30% 미만 + 선발권 밖(팀 포메이션의 내 포지션 슬롯 수 ≤ 나보다 OVR 높은 같은 포지션 선수 수).
# 엘리트 OVR 제외·팀 수준 격차 조건은 없앴다(계측: 18~22세 OVR 79~90 유망주 16건 중 선발
# 기회 부족 11건을 옛 기준은 0건 포착, ③은 11건 포착·선발 50%+ 오분류 0).
MY_LOAN_START_RATIO_MAX = 0.30
MY_LOAN_REFUSE_CLEAR_BENCH_MULT = 1.3 # 정리 목적 임대 거부 → 벤치 확률 배율(시험값)
MY_LOAN_WISH_OFFER_DELAY = (2, 6)     # 임대 희망 승인 후 오퍼 도착(주)
MY_LOAN_WISH_OFFER_COUNT_W = (3, 4, 3)   # 오퍼 1/2/3개 비중(조건 통과 팀 수가 상한)
# [2026-12 신설, 신민용 확정 — O-1 (다)] 계획이 "일반"일 때 임대 희망 판정(확률 판정 폐지 — 결정적 규칙):
#   ① 리그 선발 비율(선발 ÷ 이 팀 합류 이후 팀 리그 경기) ≥ 0.5 → 거절("주전으로 기용 중").
#      팀 리그 경기가 MY_LOAN_MIN_TEAM_MATCHES 미만이면 ①을 건너뛴다.
#   ② 선발권 밖(slot_competition: 나보다 OVR 높은 같은 포지션 수 ≥ 내 자리 슬롯 수) 또는 판정 불가(None) → 허락.
#   ③ 선발권 안 → 대체 선수 충분이면 허락, 아니면 거절("대체 선수 부족"). 충분 = 둘 다:
#      인원 — 나를 뺀 내 자리 포지션 선수 수 ≥ 내 자리 슬롯 수 + 1,
#      수준 — 나보다 OVR이 높지 않은(같은 OVR 포함) 내 자리 포지션 선수 중 최상위 OVR ≥ 내 OVR − MY_LOAN_WISH_REPLACE_GAP.
MY_LOAN_WISH_START_RATIO_DENY = 0.5
MY_LOAN_WISH_REPLACE_GAP = 5
MY_LOAN_FRUSTRATION_STREAK = 2        # 임대 희망 거절 연속 시즌 수 → 임대 불만
MY_LOAN_FRUSTRATION_YEARS = 3         # 임대 불만 유지 기간(기존 거절 카운터 감쇠와 같은 3시즌)
MY_LOAN_BUY_WINTER_WEEKS = (25, MY_WINTER_MOVE_WEEK - 1)   # 반 시즌 임대(27주 복귀)의 완전 영입 판정 주차(겨울 휴식기, 이동 전까지)
MY_LOAN_REJUDGE_WEEK = 44             # 시즌 끝(리그 종료 다음 주) 정리 목적 거부 보정 재판정
# [2026-11-20 신설, 신민용+GPT 확정 — 임대 판정 시점] 상반기 판정을 두 단계로 나눈다:
# 22주엔 육성·정리 대상을 "후보"로만 기록(제안 없음), 25주에 후보였던 경우만 출전 비율·역할·상태를
# 다시 판정해 여전히 육성·정리면 임대를 제안한다(27주 겨울 이동까지 2주 답할 시간). 40주 판정은 그대로.
# False면 예전처럼 22주에 바로 판정·제안한다.
MY_LOAN_TWO_STEP = True
MY_LOAN_CANDIDATE_WEEK = 22           # 후보 선정만(MY_LOAN_PUSH_WEEKS의 상반기 판정 주차와 같음)
MY_LOAN_REEVAL_WEEK = 25              # 후보 재평가 후 실제 제안

# [2026-11-20 신설, 신민용+GPT 확정 — 고가 매각 검토] 계약 중인 내 선수에게 AI 구단 오퍼가 왔을 때
# 그 금액이 "구단이 먼저 팔고 싶어질 만큼" 크면 구단이 매각 의사를 묻는다(판매 추진과 별개 시스템).
#   기준 배수 = 강제 판매 기본 배수(economy.FORCED_SALE_BASE_MULT, 내 리그 등급) × HV_SALE_BASE_RATIO
#   × 아래 보정들의 곱, 단 기본값 대비 HV_SALE_CLAMP 범위로 제한. 오퍼 이적료 ≥ 기준 이적료(_base_fee) × 기준 배수.
#   거절 불이익 0(판매 점수·압박·감독 관계·쿨다운 없음), 이동 창(오퍼 창)당 최대 1회.
HV_SALE_ENABLED = True
HV_SALE_BASE_RATIO = 1.00          # [2026-11-20 GPT 확정: 0.75 → 1.00, 하위 리그 발생률 과다(B 41%·D 87%) 측정 후]
HV_SALE_MOD_BUYER_GAP2 = 0.90         # 사는 쪽 리그가 2단계 이상 높음(셀링 클럽 입장)
HV_SALE_MOD_BIG_CLUB = 1.15           # 내 리그가 SS·S급(빅클럽은 쉽게 안 판다)
HV_SALE_MOD_CONTRACT_SHORT = 0.85     # 계약 잔여 1년 이하(공짜로 잃기 전에 판다)
HV_SALE_MOD_CONTRACT_LONG = 1.10      # 계약 잔여 4년 이상
HV_SALE_MOD_AGE29 = 0.90              # 29세 이상
HV_SALE_MOD_ACE = 1.15                # 팀 내 에이스
HV_SALE_MOD_CORE = 1.05               # 팀 내 핵심
HV_SALE_CLAMP = (0.75, 1.30)          # 최종 배수 = 기본 배수 × (보정 곱, 이 범위로 제한)
# 오퍼가 최소한 기준 이적료(시장가) 이상이어야 "고가"로 본다 — 하위 리그 기본 배수(E·F 1.05)에 보정이 겹쳐
# 시장가보다 싼 제안까지 고가 매각으로 뜨는 것을 막는 바닥. 1.0 = 시장가 이상.
HV_SALE_MIN_FEE_RATIO = 1.0
# [2026-11-20 GPT 확정(시험) — 1.00 재측정 후 D·E 리그 발생률 46~52%] 하위 리그(내 리그 등급 D·E·F)는 기존 오퍼 구조상
# 강제 판매급 오퍼가 잦아 평범한 제안이 고가 매각으로 너무 자주 바뀐다 — 기본 배수에 ×1.15를 더 곱한다(보정 곱·범위와 별개,
# 나이·계약·중요도 보정은 그대로). F급은 강제 판매 기본 배수가 E급과 같아(1.4) 같이 묶었다.
HV_SALE_LOW_LEAGUE_GRADES = ("D", "E", "F")
HV_SALE_MOD_LOW_LEAGUE = 1.15          # [2026-11-20 GPT 확정: ×1.20 실측(D 23%·E 21%·F 14%) 후 1.15]

# [2026-11-20 신설, 신민용+GPT 확정 — 이적 요청과 구단 반응] 같은 구단에서 3시즌 안에 두 번째 이적 요청을
# 하면 구단이 "보유 의향 재평가" — 요청한 시즌과 다음 시즌 동안 오퍼 승인 최소 요구액 ×0.95, 고가 매각 기준
# ×0.9. 첫 요청은 예전 그대로(감독 관계 하락·다음 이적시장 오퍼 증가). 다른 구단으로 옮기면 효과·기록은 끝난다.
# 기존 "오퍼 거절 누적 2회 → 판매 점수 +1"은 그대로 두고, 이 규칙은 거절 카운터를 건드리지 않는다.
TRANSFER_REQ_REEVAL_ENABLED = True
TRANSFER_REQ_REEVAL_WINDOW_YEARS = 3      # 이 기간(요청 연도 포함 3시즌) 안의 같은 구단 요청 수를 센다
TRANSFER_REQ_REEVAL_MIN_COUNT = 2         # 이 횟수째 요청부터 재평가
TRANSFER_REQ_REEVAL_SEASONS = 2           # 효과 기간: 요청 시즌 + 다음 시즌
TRANSFER_REQ_REEVAL_MIN_ACCEPT_MULT = 0.95   # [2026-11-20 GPT 확정: 0.90 → 0.95, 승인 +20% 과다 측정 후]
TRANSFER_REQ_REEVAL_HV_MULT = 0.90

# [2026-10 개정, 신민용 확정: "AI 쪽만 평점 분포에 맞춰 재해석"] AI 평점은
# 개인 경기기록이 아니라 추정치라 척도가 다르다 — 10시즌 헤드리스 실측(약
# 238만 행) 분위수가 50% 5.60 / 75% 6.00 / 90% 6.40 / 97% 6.75로 연도별로도
# 거의 고정이었고, 위 LOAN_BUY_RATING_BANDS(6.0/6.5/7.0/7.5)를 그대로 쓰면
# AI의 74%가 최저 구간에 몰렸다. 그래서 AI는 같은 확률 범위를 이 분위수
# 경계에 건다(내 선수는 위 표 그대로 — 실제 경기 평점이라 척도가 다름).
AI_LOAN_BUY_RATING_BANDS = (
    (6.75, 0.50, 0.60),
    (6.40, 0.40, 0.50),
    (6.00, 0.25, 0.35),
    (5.60, 0.10, 0.20),
    (0.00, 0.00, 0.05),
)
# AI 대기/유망주 — 평점 구간이 높을수록 0~1% 안에서 위로. 전력외는 0%.
# (10시즌 계측: 예전 0~5%에선 완전 이적의 48%가 대기/전력외였다.)
AI_LOAN_BUY_BENCH_RANGE = (0.00, 0.01)
AI_LOAN_BUY_ZERO_ROLES = ("전력외",)


def loan_buy_probability(rating, pos_in_band, age, bench=False,
                         bands=None, bench_range=None):
    """임대 성과 → 완전 이적 확률(0~LOAN_BUY_PROB_CAP). pos_in_band는
    0~1(AI 역할 또는 내 선수 출전비율에서 환산), bench=True면 대기/전력외
    구간(평점 무관, pos_in_band로 그 범위 안 위치). bands/bench_range를
    안 주면 내 선수 기준표(LOAN_BUY_RATING_BANDS/LOAN_BUY_BENCH_RANGE),
    AI는 AI_LOAN_BUY_RATING_BANDS/AI_LOAN_BUY_BENCH_RANGE를 넘긴다."""
    bands = bands or LOAN_BUY_RATING_BANDS
    if bench:
        lo, hi = bench_range or LOAN_BUY_BENCH_RANGE
    else:
        lo, hi = bands[-1][1:]
        r = rating or 0.0
        for _min, _lo, _hi in bands:
            if r >= _min:
                lo, hi = _lo, _hi
                break
    t = max(0.0, min(1.0, pos_in_band or 0.0))
    prob = lo + (hi - lo) * t
    mult = LOAN_BUY_AGE_MULT[-1][1]
    for _max_age, _m in LOAN_BUY_AGE_MULT:
        if (age or 25) <= _max_age:
            mult = _m
            break
    return max(0.0, min(LOAN_BUY_PROB_CAP, prob * mult))

# [2026-09 신설, 신민용 요청: "계약을 언제부터 했냐가 아니라 몇년치
# 했냐인건데... 기간이 늘어나면 연장 이런식으로 하고 연봉 수치도
# 변화하잖아"] 지금까지 AI 선수는 이적할 때만 새 계약(=새 연봉)이
# 생겼다 — 그대로 한 팀에 계속 있으면 계약이 만료돼도 아무 일도 안
# 일어났다(계약만료 임박이 이적시장 확률 가중치로만 조금 반영될 뿐).
# 매 시즌 계약이 만료된(그리고 임대 중이 아닌) 선수를 대상으로 "재계약"
# 여부를 굴린다 — 대부분(이적시장에서 안 팔린 선수는) 그대로 눌러앉는
# 게 현실적이라 확률을 높게 잡는다.
AI_CONTRACT_RENEWAL_PROB = 0.75
AI_CONTRACT_RENEWAL_DURATION_YEARS = (2, 5)   # 재계약 기간(년) 범위


def club_strength_delta_for_rank(rank: int, n_teams: int) -> float:
    """순위(1부터)와 리그 참가팀 수를 받아 시즌 종료 시 club_strength에
    더할 델타를 반환한다. CLUB_STRENGTH_DELTA_BY_RANK_PCT를 순회하며
    순위 백분율이 처음으로 상한 이하가 되는 구간의 델타를 쓴다."""
    if n_teams <= 0:
        return 0.0
    pct = rank / n_teams
    for cap, delta in CLUB_STRENGTH_DELTA_BY_RANK_PCT:
        if pct <= cap:
            return delta
    return CLUB_STRENGTH_DELTA_BY_RANK_PCT[-1][1]

# [2026-07 재설계, 신민용+GPT 검토: "국가대표 OVR이 100에 몰린다/등급이
# 역전된다"] 예전 방식(base + 대륙보정 + 국가별 조정치 + 노이즈)은 값
# 몇 개를 따로따로 더하고 빼다 보니 최종 합산값이 어디 떨어지는지 아무도
# 검증할 수 없어서, 노이즈를 더하기도 전에 이미 상한(100)을 넘는 나라가
# 생기고(포르투갈), 등급 역전(모로코 S인데 A 밑)도 나왔다. 이제 나라마다
# (하한, 중간값, 상한)을 직접 지정한다 — 하한=침체기(4~5년에 한 번),
# 중간값=평상시, 상한=전성기. random.triangular(하, 상, 중)으로 뽑으면
# 값 자체가 이미 1~100 안에서 확정되므로 클램프에 쏠리는 문제가 구조적
# 으로 없어진다.
#
# 등급(S/A/B)은 기존 게임 분류를 그대로 유지하고 "그 안의 수치"만 다시
# 잡았다 — 2026-07-20 FIFA 랭킹(2026 월드컵 우승 스페인, 준결승 스페인/
# 아르헨티나/프랑스/잉글랜드, 아프리카 최고 모로코 6위) + GPT 검토 의견
# (독일을 S등급 안에서 더 위로, 포르투갈은 그 아래로 재배치)을 반영했다.
# 등급 경계에서 일부러 겹치게 뒀다 — "독일이 항상 이탈리아보다 강하진
# 않다"처럼 세대에 따라 순위가 뒤집히는 게 현실적이라는 판단.
NAT_OVR_BAND = {
    # ── S등급 (7개국) ──────────────────────────────────
    "스페인":   (86, 96, 99),
    "프랑스":   (84, 94, 98),
    "아르헨티나": (83, 93, 95),
    "브라질":   (82, 92, 96),
    "잉글랜드": (81, 91, 96),
    "독일":     (80, 90, 95),
    "포르투갈": (78, 88, 94),
    "네덜란드": (77, 87, 93),
    "벨기에":   (76, 86, 92),
    "모로코":   (74, 85, 91),

    # ── A등급 (15개국) ─────────────────────────────────
    "이탈리아": (76, 88, 93),
    "크로아티아": (75, 87, 92),
    "우루과이": (74, 86, 91),
    "콜롬비아": (73, 85, 90),
    "멕시코":   (72, 84, 88),
    "미국":     (70, 83, 88),
    "일본":     (70, 82, 85),
    "세네갈":   (69, 82, 87),
    "스위스":   (69, 81, 86),
    "덴마크":   (68, 80, 85),
    "오스트리아": (67, 79, 84),
    "나이지리아": (66, 79, 85),
    "대한민국": (65, 75, 81),
    "호주":     (64, 76, 81),
    "이란":     (63, 76, 81),

    # ── B등급 (26개국) ─────────────────────────────────
    # [2026-08 재조정] 62~81은 B등급 하단에 가까웠는데, B등급 최상단에
    # 더 가까운 66~84가 더 자연스럽다는 검토를 반영.
    "튀르키예": (66, 76, 84),
    "노르웨이": (61, 74, 80),
    "폴란드":   (60, 73, 79),
    "세르비아": (60, 73, 79),
    "우크라이나": (59, 72, 78),
    "스웨덴":   (58, 71, 77),
    "웨일스":   (57, 70, 76),
    "러시아":   (57, 70, 76),
    "그리스":   (56, 69, 75),
    "스코틀랜드": (56, 69, 74),
    "체코":     (55, 68, 74),
    # [2026-08 재조정] 54~74는 조금 낮았다 — 57~76으로 소폭 상향.
    "코트디부아르": (57, 68, 76),
    "카메룬":   (54, 67, 73),
    # [2026-08 신설] 예전엔 명시 지정이 없어 C등급 보간 폴백(39~59)에
    # 의존했는데, 39~59는 D등급 중상단 정도라 C등급 국대치고 너무 낮다는
    # 지적을 반영해 명시 지정으로 승격.
    "가나":     (52, 62, 71),
    "사우디아라비아": (53, 67, 73),   # 리그(오일머니)는 강해도 국대는 자국
                                      # 선수만 쓰므로 클럽과 분리해 중위권 유지
    "알제리":   (53, 66, 72),
    "이집트":   (52, 66, 72),
    "에콰도르": (52, 65, 71),
    "칠레":     (51, 65, 71),
    "캐나다":   (51, 64, 70),
    "베네수엘라": (50, 63, 69),
    "파라과이": (50, 63, 69),
    "페루":     (49, 62, 68),
    "파나마":   (48, 61, 67),
    "슬로바키아": (48, 61, 67),
    "헝가리":   (47, 60, 66),
    "콩고 민주 공화국": (46, 59, 65),

    # ── C등급 예외 4개국 (2026-07, GPT 검토: "FIFA 랭킹은 경기 수·대륙
    # 대회 영향도 받아서 실력과 안 맞을 때가 있다 — C등급 상위 정도는
    # 손으로 잡는 게 좋다") — 나머지 C~F는 전부 fifa_rank 보간에 맡긴다.
    "핀란드":   (44, 56, 63),
    "루마니아": (43, 55, 62),
    "슬로베니아": (42, 54, 61),
    "조지아":   (41, 53, 60),
}

# C~F 등급(위 예외 4개국 제외) — 등급 안에서 fifa_rank 오름차순 순위
# 비율로 (하한, 중간값, 상한) 범위 안에서 선형보간한다. 국가 수가 많고
# (150개국) 실력 차가 미미해서 일일이 손으로 잡을 실익이 적다는 GPT
# 의견을 반영 — get_nat_ovr_band()에서 사용.
NAT_OVR_GRADE_BAND_RANGE = {
    "C": ((34, 44), (46, 56), (55, 63)),
    "D": ((26, 34), (38, 46), (46, 54)),
    "E": ((20, 26), (31, 38), (39, 46)),
    "F": ((14, 20), (24, 31), (31, 39)),
}

# [2026-07 신설] 국가대표 "세대 계수" — 밴드 안에서 매년 완전 독립적으로
# 난수를 뽑으면 "올해 하한, 내년 바로 상한" 같은 비현실적 롤러코스터가
# 나온다. 이 계수(0.97~1.03)가 8~12년 주기로 서서히 새 목표치를 향해
# 움직이면서 밴드 값에 곱해져 "황금세대/침체기"가 여러 해에 걸쳐 이어지는
# 느낌을 만든다. 매년 목표로 얼마나 다가가는지의 비율(0~1, 클수록 빨리
# 수렴) — nat_generation 테이블/_get_generation_coef()에서 사용.
NAT_GENERATION_STEP = 0.15
NAT_GENERATION_RANGE = (0.97, 1.03)
NAT_GENERATION_CYCLE_YEARS = (8, 12)   # 새 목표치를 뽑는 주기(년), 이 사이 랜덤

GRADE_QUAL_BASE = {"SS": 0.95, "S": 0.90, "A": 0.78, "B": 0.62, "C": 0.48,
                   "D": 0.36, "E": 0.26, "F": 0.16}
QUAL_NOISE = 0.12   # 예선 랜덤 노이즈 (±) → 강호 탈락/약체 진출 이변 발생

# 국가대표 선발 기준 (국가 등급별 최소 OVR / 최대 소속 리그 티어)
INTL_SELECTION_OVR = {"SS": 80, "S": 75, "A": 65, "B": 55, "C": 48, "D": 42, "E": 37, "F": 32}
# 국가대표 선발 마진: 자국 등급평균(GRADE_TEAM_OVR) 대비 이만큼 낮아도 선발.
#   작을수록 엄격(톱권만). 베테랑 보너스(_vet_bonus)가 경계선 선수를 구제한다.
#   ※ 이 시뮬은 '선발=풀타임 출전'(벤치 미구현)이므로, 스쿼드 합류가 아니라
#     '주전으로 뛸 수준'을 기준으로 한다 → 마진을 3으로 좁힘(주전급).
INTL_SELECTION_MARGIN = 3
# [2026-07 신설, 신민용 리포트: "INTL_SQUAD_QUOTA를 찾을 수 없다는 NameError가
# 난다"] _check_selection()의 포지션별 정원 경쟁 로직이 참조하는데 정의가
# 빠져 있었다. 국가 등급별로 다르게 두지 않는다(신민용 확정: "국가대표 명단
# 규모는 강팀과 약팀이 크게 다르지 않고, 선수층 차이는 경쟁에서 자연스럽게
# 드러난다") — 23인(GK3+DF8+MF8+FW4) 고정.
INTL_SQUAD_QUOTA = {"GK": 3, "DF": 8, "MF": 8, "FW": 4}
INTL_MAX_TIER      = {"SS": 1, "S": 1, "A": 1, "B": 2, "C": 2, "D": 3, "E": 3, "F": 3}
INTL_MIN_MATCHES   = 5

# [2026-09 신설, 신민용 리포트: "RW 90/83/82가 있어도 지금 구조에서는
# RW가 최대 1명만 뽑힌다"] database.get_country_squad_players가 AI들끼리
# 26인 국가대표를 뽑을 때 쓰던 "포지션당 고정 슬롯"(_INTL_MATCHDAY_
# FULL_POS, intl_engine.py — GK×3/CB×4/LB×2/RB×2/CM×4/CDM×1/CAM×2/
# LW×1/RW×1/ST×6) 구조는 위 INTL_SQUAD_QUOTA(내 선수 전용, 4개 대분류)
# 와는 별개의 문제 — 슬롯 자체가 포지션 "문자열"마다 딱 1~6자리로 고정돼
# 있어서, 그 포지션에 아무리 강한 후보가 많아도 슬롯 수 이상은 절대
# 못 들어간다(윙어처럼 슬롯이 1개뿐인 포지션이 특히 심함). 그래서 이
# 26인 선발을 "포지션 그룹별 목표 인원"으로 다시 설계한다 — 그룹 안의
# 후보끼리 자유 경쟁시켜 목표 인원까지 채우므로, RW가 여러 명 강하면
# 그만큼(그룹 목표 인원 한도 내에서) 다 들어올 수 있다.
INTL_POSITION_GROUPS = {
    "GK": ["GK"],
    "CB": ["CB"],
    "FB": ["LB", "RB"],
    "CM": ["CDM", "CM"],
    "AM": ["CAM"],
    "WG": ["LW", "RW"],
    "ST": ["ST", "CF"],     # [2026-10 확정] CF도 ST 그룹 핵심(없으면 CF가 대표팀 후보에서 빠진다)
}
# [2026-09 확정, 신민용 승인] 그룹별 목표 인원 — 합계 26(기존 26인 원칙
# 그대로 유지). 이 표만 조정하면 스쿼드 구성 비율이 바뀐다.
INTL_SQUAD_GROUP_QUOTA = {
    "GK": 3, "CB": 5, "FB": 4, "CM": 6, "AM": 2, "WG": 4, "ST": 2,
}
INTL_SQUAD_TOTAL = sum(INTL_SQUAD_GROUP_QUOTA.values())


# [2026-12-25 신민용 확정] 대회 연도별 국대 인원 — ~1998: 22명, ~2020: 23명, 2021~: 26명(올림픽은 별도 규칙 그대로).
# 22·23명 = 주전 11 + 포메이션 필드 자리 후보 10 + 후보 GK(1·2). 좌우 측면 최소 인원 규칙은 26명에만 적용.
def intl_squad_size(year):
    if year and year <= 1998:
        return 22
    if year and year <= 2020:
        return 23
    return INTL_SQUAD_TOTAL


def intl_gk_total(size):
    return 2 if size <= 22 else 3
INTL_POSITION_TO_GROUP = {pos: grp for grp, members in INTL_POSITION_GROUPS.items() for pos in members}

# ── AI 스쿼드 포지션 목표 ──────────────────────────────────────
# [2026-10 확정, 신민용+GPT — "AI 스쿼드 CM 계열 과잉 재설계" 범위 1, 10시즌 × 3시드 검증 후 채택]
#   1) 연말 인원 보충(_gen_topup_rows)의 신인 포지션 — 그 팀 실제 포메이션의 목표 인원표
#      (squad_targets.py) 대비 부족량 85% / 목표표 비율 15% / 부족이 없으면 여유 자리 순서표.
#      임대 보낸 선수는 장기 보유 인원에 포함. 현재 가용 GK가 2명 미만이면 추첨 전에 GK 확정.
#   2) 클럽 감독 포메이션 계열(4백 75% / 3백·5백 25%, 감독 id + 월드 salt 해시, 난수 미소비) —
#      계열 안 포메이션 점수 +0.10. 대표팀 제외.
#   3) CF: 보충에서 FW를 뽑으면 25%가 CF, CF↔ST 감점 없음(POSITION_COMPAT), 대표팀 ST 그룹에 CF 포함.
#   4) GK 최소 2명: 포지션 맞바꾸기·인원 초과 조기은퇴(GK 보호 + 조기은퇴 뒤 맞바꾸기)에서도 보장.
# 은퇴 대체·승강 물갈이·이적시장·월드 생성·기존 맞바꾸기 규칙(GK 90% 생성 등)은 그대로.
SQUAD_TARGET_EXCEPTION_PROB = 0.15        # 목표표 비율로 고르는 예외 확률
SQUAD_TARGET_CF_SHARE = 0.25              # FW 생성 시 CF 비율(ST 75 / CF 25)
# [2026-10-30 신설, 신민용 승인 — 월드 생성 선수단 포메이션 기준 구성(검증 중 스위치)]
#   새 게임 직후부터 포지션 쏠림이 있었다(CB 외 한 포지션 5명+ 25%, 선발 칸 등록 포지션 부족 54%).
#   원인은 월드 생성이 포메이션과 무관한 고정 선발 11명 + 그룹 비율 독립 추첨 후보였기 때문.
#   켜면:
#     ① 월드 생성 선발 11명 = 그 팀 시드 포메이션(team_formation_seed)의 선발 칸을 등록 포지션으로
#        바꾼 것(LM→LW, RM→RW, LWB→LB, RWB→RB, ST·CF 그대로)
#     ② 후보 = 목표표 대비 부족분을 시즌 보충과 같은 85/15 추첨(squad_targets.choose_target_position)
#        으로 채운다. 상한 = 목표+1(목표 0이면 1), GK는 3 고정. 상한에 걸린 칸은 다른 칸으로 넘긴다.
#        후보 FW는 ST 75 / CF 25, 후보 순서는 한 번 섞는다(후보 OVR이 순번 감쇠라서).
#     ③ 목표표 GK 3명(squad_targets.position_targets — 월드 생성·시즌 보충·GK 맞바꾸기 공통)
#     ④ 시즌 중 가용 GK 최소 3명(아래 SQUAD_TARGET_MIN_AVAILABLE_GK)
#     ⑤ 월드클래스 슬롯 포지션 가중치를 포메이션 분포로 보정 — 세계 평균이 STAR_POSITION_WEIGHT
#        확정표와 같아지게(database.star_slot_weights_calibrated). 엘리트 슬롯은 그대로 칸 수 비례.
#   군팀은 선수를 생성하지 않으므로 대상 아님. 끄면 예전 경로 그대로(난수 소비 포함).
#   [2026-10-30 1차 검증 1년차 실패 — GK 3명 미달 29~46팀, 주전 칸 0명 팀 원본 143~176 → 1,698~1,714]
#   설계 재검토 전까지 꺼 둔다(OFF = 원본과 main·hist 전 표 해시 동일 확인).
WORLD_SQUAD_BY_FORMATION = False

# [2026-10-30 신설, 신민용 확정] 내 선수 조기 재계약 제안(만료 2년 전 핵심 주전·장기 육성 대상, 1년 전
# 주전·로테이션) — game_engine.my_early_renewal_check. 끄면 예전처럼 만료 때만 제안한다.
CONTRACT_EARLY_RENEWAL = True
# [2026-10-31 신설, 신민용 확정 — 포메이션 기준 선수단 구성 V3(검증 중 스위치, 채택 시 제거)]
#   위 WORLD_SQUAD_BY_FORMATION에서 "선수단 생성·보충" 부분만 떼어 낸 스위치. 켜면:
#     · 월드 생성: 선발 11명 = 그 팀 시드 포메이션의 선발 칸(등록 포지션), 후보 = 목표표 부족분 85/15 추첨,
#       GK 3명(위 ①②), 월드클래스 슬롯 포지션 보정(⑤). 대체 포메이션 대비 인원(2차)은 쓰지 않는다.
#     · 목표표 GK 3명(③) — 월드 생성·시즌 보충 공통. 시즌 중 가용 GK 최소 3명(④): 3명 미만이면 보충에서 GK를
#       먼저 채우고, 인원이 정상 범위면 필드 선수 1명과 맞바꾼다(총원은 늘리지 않는다 — 26명 목표와 충돌하면
#       다른 포지션 후보를 줄인다).
#     · 보충 예비 추첨에서 GK 3명 이상이면 GK를 뽑지 않고, 조기은퇴는 GK가 3명 미만으로 내려가지 않게 보호.
#     · 포메이션 재검토: 선발 11명을 등록 포지션·부포로(중복 없이) 못 채우는 포메이션은 후보에서 뺀다.
#   쓰지 않는 것: GK 강제 재분배·마지막 정리(_gk_excess_redistribute/_gk_final_balance — WORLD_SQUAD_BY_FORMATION
#   전용으로 남김, 불채택), 포메이션 정의 변경, 이적시장 GK 상한. 둘 다 꺼져 있으면 예전과 100% 동일.
#   [2026-10-31 1시즌 검증 불합격(시드 12345) — CB 외 5명+ 18.0→33.6%, 26명 초과 7→11. 실패 기록으로 꺼 둔다]
SQUAD_BY_FORMATION_V3 = False
# [2026-10-31 신설, 신민용 승인 — V3.1(검증 중 스위치, 채택 시 제거·불채택 시 코드 제거)]
#   V3의 선수단 생성·보충을 그대로 쓰고(위 V3 항목 전부) 아래를 더한다:
#     · 중원 배분(squad_targets._mid_alloc): 목표표의 중원 합계 M(CDM+CM+CAM)은 그대로 두고 종류만 다시 나눈다 —
#       선발 → 백업(선발에 있는 종류마다 1명) → 인접 대비(CM 선발이면 없는 CDM·CAM 1명씩, CM 선발이 없으면 CM 1명)
#       → 나머지는 인원이 적은 종류부터. 동률이면 백업이 적은 쪽, 그래도 같으면 남은 자리가 동률 수 이상일 때
#       양쪽에 1명씩, 1자리뿐이면 CDM 칸·CAM 칸 양쪽 대체 명단에 있는 CM에 준다(CDM = CAM 균형 유지).
#     · GK 3명 = 선수단 기본 구성 원칙(목표가 아니라 기본 구성):
#         - 3명 이하 팀의 GK는 일반 판매 대상이 아니다 — 일반 이적시장 판매 후보·은퇴대체 영입·상위리그 발탁에서
#           빼고, 같은 포지션 맞교환(받는 GK가 있을 때)으로만 나간다. 조기은퇴 보호도 3명 이하.
#         - 4번째 GK부터 추가 영입 억제 — GK 3명 이상 팀은 일반 이적시장·상위리그 발탁·정원 정리 매각에서 GK를
#           받는 목적지가 되지 않는다(맞교환은 인원이 그대로라 예외). 이미 4명 이상인 팀을 강제로 줄이지는 않는다.
#         - 이적시장 포지션 수요·판매 가중치의 GK 기준 인원 2 → 3(3번째 GK를 초과 선수로 보지 않는다).
#     · [2026-10-31 추가, 신민용 승인] 일반 이적시장 포지션 수요·판매 가중치를 고정 기준 대신 그 팀의 목표표
#       (포메이션·현재 인원)와 비교한다(ai_lifecycle._DEMAND_BY_TGT_V31/_SELL_BY_TGT_V31 주석). FW = ST+CF로 집계·보호.
#       GK는 위 3명 원칙 그대로(팀 목표 가중치와 섞지 않는다).
SQUAD_BY_FORMATION_V31 = False

# [2026-11-18 신설, 신민용 확정 — 클럽 측면 좌우 균형] 국대(측면 2:2)처럼 클럽도 측면 인원을 좌우 같게 본다.
#   · 집계 = "포지션(당시)": 주포·부포 둘 다 인정하되 선수 1명은 한 칸(squad_targets.held_assign 배정).
#     LM·LWB는 LW·LB 칸, RM·RWB는 RW·RB 칸으로 센다(목표표 칸 단위).
#   · 목표표: 측면 칸(LB=RB, LW=RW)은 항상 좌우 같은 수. 한쪽만 +1 되는 자리(홀수)는 그 측면 대신 다음 중앙 칸
#     (CB·중원·FW)에 준다(squad_targets._balanced_take).
#   · 허용 차이 SIDE_BALANCE_TOL(1명)까지는 그대로 둔다. 2명 이상 벌어지면:
#       보충(신인 생성) — 부족한 쪽이 목표보다 적을 때 그 쪽 전문을 먼저(반대쪽 선수로 메우지 않는다).
#       일반 이적시장 — 판매: 차이를 2명 이상으로 벌리는 판매는 억제(SIDE_SELL_PROTECT), 많은 쪽 판매는 가산
#       (SIDE_SELL_PUSH). 영입(목적지): 많은 쪽을 더 받아 2명 이상 벌어지면 억제(SIDE_DST_EXCESS_STEPS), 적은 쪽
#       보강이면 가산(SIDE_DST_NEED_STEPS).
#       인원 초과 조기은퇴 — 차이를 2명 이상으로 벌리는 후보는 건너뛴다(다른 후보가 있을 때만).
#   · 측면 불균형만을 이유로 선수를 새로 만들거나 내보내지는 않는다(가중치·순서만 바꾼다).
#   끄면 예전과 같다.
#   [목적지 배율 단위] 일반 이적시장 목적지 가중치는 인원 가중치(ai_lifecycle._size_weight = exp(−(인원−목표)/0.15),
#   인원 1명 차이 ≈ 786배)가 지배한다 — 측면 배율도 "인원 몇 명 차이와 같은가"로 정한다(6시즌 실측: 0.3배·0.02배는
#   인원 반 명도 안 돼 거의 효과가 없었다). 많은 쪽 = 그 팀이 SIDE_DST_EXCESS_STEPS명 더 많은 것과 같게,
#   부족한 쪽 = SIDE_DST_NEED_STEPS명 적은 것과 같게.
#   [2026-11-18 6시즌 검증, 시드 12345] 명단 보유 기준 좌우 2명+ 차이 팀: 변경 전 30.6% → 이 값 5.2%(2005)·8.3%(2006),
#   인원 22~26명·팀 평균 OVR 분포·27세 이하 은퇴 수·리그내 이적 수 변화 없음.
SIDE_BALANCE_ENABLED = True
SIDE_BALANCE_TOL = 1

# [2026-11-21 클럽 선수단 운영 개편 — 검증용 임시 스위치, club_ledger.py 머리 주석 참고]
# "off" = 기존 동작 / "world" = 월드 생성 벤치만 공통 수요 장부 목표표(C안 인원) / "full" = 통합 개편.
# 채택하면 스위치 없이 확정하고, 폐기하면 club_ledger.py와 호출부를 제거한다.
CLUB_LEDGER_MODE = "off"
# [2026-11-22 클럽 선수단 운영 개편 1단계 — 검증용 스위치] CLUB_LEDGER_MODE == "full"일 때만 의미가 있다.
# 외국인 쿼터 대체 예외 · 사는 팀 26명 상한 · 공급원 승격(실제 산하팀 + 가상 유스) · 가상 유스 · 실제 유스 정확히 26명.
# 가상 유스는 이 스위치가 켜진 새 월드(reset_game_data)에서만 만들어진다. 판정·상수는 virtual_youth.py 한 곳.
CLUB_SUPPLY_V2 = False
# [2026-11-22 연쇄 이적] 판매로 부족이 생겼는데 자유 판매 대체자가 없을 때, 같은 나라의 자유 판매가 아닌 선수 P(B팀)를
# 데려오고 B는 같은 거래 안에서 (b) 자유 판매 대체자 · (c) B 유스 승격 · (d) 여름 3단계 부족만 B 신인으로 메운다(1단계 연쇄만).
# CLUB_SUPPLY_V2 + 공통 수요 장부 full 모드에서만 뜻이 있다. 꺼져 있으면 기존 흐름 그대로.
CLUB_CHAIN_V1 = False
CHAIN_B_CAP = 3          # 창구(여름·겨울 이적시장 1회)마다 한 B팀이 연쇄로 내줄 수 있는 선수 수 상한(고정)
# [2026-11-22 채택 — 1시즌 2시드 대조 통과] 인원 재조정의 초과 정리(_ledger_excess_picks)가 장부를 정리 후 목표 인원
# (min(원래 목표 인원, 그 팀 상한))으로 만든다. 끄면 기존 동작(26명 목표표로 25명까지 줄이는 팀은 아무나 빠짐). 최종 통합 때 스위치 제거 예정.
LEDGER_EXCESS_T_FIX = True
# [2026-11-23 채택 — 1시즌 2시드·흐름 대조 2개·FW 경로 추적 통과, ladder=False 조건] 공급원 승격 후보(club_ledger.source_candidate)에서
# 실제 산하팀 선수는 그 산하팀의 목표선 부족(d3)도 늘지 않을 때만 승격한다(연쇄 (c)·판매 ⑤·보충 패스 공통, 가상 유스는 해당 없음).
# 끄면 기존 동작. 최종 통합 때 스위치 제거 예정. 유스 사다리(U-21→C→카스티야) 도입 시 '아래 팀 보충 후 d3'로 재검토.
YOUTH_PROMO_D3_GUARD = True
# [2026-11-23 포메이션 재추첨 개선 — 검증용 스위치] 공통 수요 장부 full 모드(C2)일 때 포메이션 재검토(_shuffle_formations)가
# 지금 선수단으로 선발 11명을 등록 포지션·부포로 선수 중복 없이 채울 수 없는 포메이션을 후보에서 뺀다(squad_targets.formable —
# 공통 장부 d1과 같은 판정). 점수식·가중치·상위 5개·재검토 확률·감독 교체 강제·난수 소비는 그대로, 후보가 없으면 현재 포메이션 유지.
# C2가 꺼져 있으면(장부 off) 의미 없음 — 기존 동작 그대로.
# [2026-11-23 조건부 채택, 신민용 확정] 1시즌 × 2시드(12345·777, 흐름 대조 1쌍): P 시점 지표 채택판과 완전 동일,
#   재추첨 뒤 선발 부족 1군 1,696~1,699 → 0팀·산하 156~157 → 0팀, 인원 범위·GK 위반 0, 다양성(엔트로피) 두 그룹 개선.
#   대가·주의: 산하팀 상위 3개 쏠림 +1.1~1.7%p(사전 기준상 악화), 4-4-2·5-2-3 증가, 3·5백 비율 +4.5~6.5%p,
#   감독 계열 일치 약 −6~9%p(전체 팀 기준), 성향 적합 약 −0.016. 점수식은 바꾸지 않고 10시즌 검증에서 추이 추적.
FORMATION_REEVAL_FORMABLE = True
# [2026-11-24 신설, 신민용 확정 — (가) 수정 A를 C2와 분리, 검증용 스위치] 위 후보 제외(편성 불가 포메이션 제외)를
# C2(장부 full)가 꺼져 있어도 켠다. 게임 기본값(C2 off)에서는 재추첨에 편성 가능 필터가 아예 없어서, 선수단으로 선발을
# 못 채우는 팀도 새 포메이션(3-3-2-2·4-2-2-2-W)이나 기존 포메이션을 골랐다(1단계 1시즌 × 2시드: 새 포메이션 팀 d1
# 34~70% vs 기존 16%, 새 포메이션 d1 팀 291팀 전부 같은 선수단으로 d1 0인 기존 포메이션 존재). C2 full이면 이미 켜져
# 있으므로 동작 그대로. False면 예전과 완전히 같다. 판정 함수·점수식·난수 소비는 위와 같다.
FORMATION_REEVAL_FORMABLE_ALWAYS = True

# [2026-11-23 수정 B — 26명 상한 선발 부족 보충, 검증용 스위치] C2 보충 패스(_ledger_supply_pass)는 26명 팀이면
# 부족이 있어도 멈췄다(supply_cap_block) — 그 뒤 인원 조정이 25명으로 줄여도 보충은 이미 끝나 선발 부족이 P 시점까지
# 남는 경우가 있었다(1시즌 흐름 대조 12345: 북한 청진체육단, CAM 0명). 켜면 1단계(선발) 부족일 때만, 먼저 채우고
# 초과 칸 선수 1명(GK·임대·올해 생성 선수 제외, OVR 낮은 순)을 조기 은퇴로 정리한다. 정리할 선수가 없으면 기존처럼 막는다.
# 규칙·목표선 부족, 선발 부족 없는 팀, 인원 상한·목표 인원은 그대로. C2가 꺼져 있으면 의미 없음.
# [2026-11-23 채택, 신민용 확정] 단위: 청진 재현 d (1,1,2) → (0,0,1)·CAM 보충, 후보 없음·보충 실패 시 아무도 안 빠짐,
#   미발동 DB는 해시·난수 완전 동일. 1시즌 A+B × 4: 흐름 없음 2시드 = 개선판과 P·F·종료 해시 완전 동일(발동 0),
#   흐름 시드 1: 12345 발동 1건(청진 CAM 신인 보충, CM 1명 정리) → P d1 1 → 0팀, 777 발동 0·P 동일. 인원·GK 위반 0.
LEDGER_SUPPLY_CAP_SWAP = True

# [2026-11-23 수정 C — 은퇴 GK 대체, 검증용 스위치] _retire_and_replace는 GK가 은퇴하면 무조건 GK로 대체했다. 군 전역 복귀로
# GK가 이미 3명 이상인 팀은 4명이 됐다(10시즌 A+B ① 12345 2004 용산 건융 FC·777 2008 서울 중랑 축구단 — P 시점 gk4p 중단).
# 켜면 은퇴자를 뺀 GK가 3명 이상일 때만 필드 선수 은퇴처럼 공통 장부로 대체 칸을 고른다(GK 제외). 2명 이하는 기존처럼 GK.
# 군 전역·은퇴 순서, 인원 상한, 다른 보충 규칙은 그대로. C2가 꺼져 있으면(장부 없음) 의미 없음.
# [2026-11-23 채택, 신민용 확정] 단위: 남은 GK 3명 팀 → 끔 GK 신인(4명)·켬 CAM 신인(3명), 남은 GK 2명 팀은 켬/끔 DB·난수
#   완전 동일, 끈 C판 = A+B판 완전 동일. 1시즌 A+B+C × 4(흐름 없음·흐름 1) = A+B판 1시즌 해시 동일(발동 0).
#   10시즌 A+B+C ①: P 시점 GK 4명 팀 모든 시즌 0(발동 12345 6시즌 2회·777 10시즌 13회).
RETIRE_GK_REPL_LEDGER = True

# [2026-11-23 수정 D — 외국인 정원 2차 정리의 선발 보호, 검증용 스위치] 보충 패스 뒤 외국인 정원 2차 정리(_quota_sale_cleanup,
# protect_d1=True 호출 하나)는 OVR 낮은 외국인부터 팔면서 장부를 안 봤다 — 선발 칸의 유일한 선수를 팔면 그 뒤엔 채울 단계가
# 없어 P 시점 선발 부족이 남았다(10시즌 A+B+C ① 12345 2005 르망 II, 유일한 CAM). 켜면 그 팀에서 빼면 선발 부족이 느는
# 선수만 매각·임대 후보에서 빼고 다음 후보로 넘어간다. 남는 초과분은 기존처럼 보류(초과 유지, 카운터 quota_d1_protect_held).
# 1차 정리(보충 패스 앞)·정원 계산·매각 순서·다른 규칙은 그대로. 난수 없음. C2가 꺼져 있으면 의미 없음.
# [2026-11-23 채택, 신민용 확정] 단위: 르망 II 재현 끔 = CAM 매각(d1 0→1)·켬 = CAM 보호·다음 후보 매각(d1 0), 안전한 후보
#   없음 → 전원 보호·초과 1명 보류, 실제 상태 그대로 켬/끔/이전 코드 DB 완전 동일. 1시즌 A+B+C+D × 4: 발동 2런 각 1회
#   (P d1 0), 미발동 2런 해시 A+B판과 동일. 10시즌 ① 두 시드 완주: 보호 12345 4회·777 6회, 보류로 남은 초과 0.
QUOTA_SALE_PROTECT_D1 = True
SIDE_SELL_PROTECT = 0.05
SIDE_SELL_PUSH = 3.0
SIDE_DST_EXCESS_STEPS = 2.0
SIDE_DST_NEED_STEPS = 1.0

# [2026-11-06 채택 확정, 신민용 승인 — GK 3명 보호 정책(10시즌 × 2시드 검증 통과). 스위치 없음 — 아래가 기본 동작]
#   리그 팀(군팀 제외) GK는 3명이 기본 구성이다. 4명 이상은 어느 측정 시점에도 없고, 1명 이하도 없으며, 2명은 한
#   오프시즌까지만(아래 GK_MIN_AVAILABLE·두 오프시즌 연속 금지). GK 보호로 필드 선수를 대신 팔거나 지우지 않는다.
#     · 월드 생성(database._build_squad_positions): 후보 GK가 이미 2명이면 후보 자리에서 GK가 뽑혀도 다시 뽑는다.
#     · 유입 제한: GK 3명 이상 팀은 GK를 받는 목적지가 아니다(일반 이적시장·상위리그 발탁·정원 정리 매각/임대).
#       일반 이적시장 GK 수요 표의 기준 인원 3(ai_lifecycle._DEMAND_W_TABLE_V31 GK 행).
#     · 판매 보호(취소 방식): GK 3명 이하 팀의 GK는 후보에서 미리 빼지 않고, 일반 이적시장·상위리그 발탁에서 뽑히면
#       그 이동을 취소한다(다른 필드 선수로 대신 채우지 않는다). 은퇴대체 영입은 GK 그룹 3명 이하 팀에서 빼 오지 않는다.
#     · 임대 복귀: 돌아오면 원 소속팀 GK가 4명 이상 → ① 임대 연장(AI_LOAN_MAX_TOTAL_YEARS 안에서) → ② 임대처 GK 3명
#       이하면 임대처로 완전 이적 → ③ 둘 다 안 되면 복귀(바로 아래 초과 GK 정리 대상).
#     · 초과 GK 정리(ai_lifecycle._gk3_excess_move): 제대 처리 직후·임대 복귀 직후·스쿼드 보충 전·오프시즌 끝·겨울
#       이적시장 뒤. 내보낼 GK = 그 팀 소유 GK 중 남길 가치(_gk_keep_value)가 가장 낮은 선수, 받는 팀 = GK 3명 미만 팀
#       (같은 나라 → 같은 대륙 → 다른 대륙, 팀 평균 OVR이 가까운 곳). 못 찾으면 리그 수준 조건만 풀고, 최소 인원 때문에
#       못 보내면 받는 팀과 1:1 맞교환(받는 팀은 가장 많은 필드 포지션 백업). 보내는 쪽 제외는 군팀·사용자 감독 팀만.
#       대기 상태·조기은퇴·삭제 없음.
#     · 경로별 입구 차단: 1군 콜업 GK는 모구단 GK 3명 미만·공급원 GK 3명 이상일 때만(game_engine._callup_from_feeder),
#       스카우팅 이적료만 주는 GK 영입 취소, 승강 물갈이에서 GK 3명 이하 팀의 GK 방출은 같은 포지션 신인 교체로.
#     · [2026-11-07 채택] 제대 복귀 정리로 나가는 GK의 이적 기록에 원 소속팀 매각 이적료(economy.estimate_transfer_fee —
#       정원 정리 매각과 같은 계산, 난수 없음)를 남긴다. 기록의 fee 칸만 — AI 구단 예산·선수 가치는 그대로.
#     · 보충 GK 상한: 스쿼드 보충 1명을 고를 때 명단 GK(임대 온 선수 포함, 임대 보낸 선수 제외)가 3명 이상이면 GK를
#       뽑지 않는다(ai_lifecycle._gen_topup_rows).
#   불채택으로 제거한 것: GK 강제 재분배·마지막 정리(2026-10-30, WORLD_SQUAD_BY_FORMATION 2차), 판매 제한의 "후보에서
#   빼기" 방식(2026-11-06 — 필드 선수가 대신 팔려 선발 공백이 늘었다).
# [2026-11-02 신설, 신민용 확정: "모든 팀이 26명까지가 최대 — 27명 이상은 안 된다"] 등급별 최대 인원(S·SS 28, A 27)을
# 26으로 자른다(ai_lifecycle._squad_min_max — 최소 인원은 그대로). 시즌 도중(겨울 이적시장)엔 26명인 팀이 목적지가
# 되지 않는다 — 여름 이적시장 중간의 초과는 오프시즌 스쿼드 보정이 시즌 시작 전에 26명으로 정리한다. 2026-11-02 채택(켬).
SQUAD_MAX_26 = True
# [2026-11-02 신설, 신민용 승인 — 보충 GK 상한] 스쿼드 보충(ai_lifecycle._gen_topup_rows —
# 오프시즌 인원 보충·4주차 빈자리·떠난 팀 보충) 1명을 고를 때 실제 명단 GK(임대 온 선수 포함, 임대 보낸 선수 제외)가
# 3명 이상이면 GK를 후보에서 뺀다: 포지션 추첨에 넘기는 보유 수의 GK만 max(소유 GK, 명단 GK)로 보고, 예비 추첨
# (roll_bench_position)도 GK가 나오면 다시 뽑는다. 보충 인원·명단 GK 2명 미만 확정 보충·필드 목표/부족량·필수 대비·
# 포지션 맞바꾸기는 그대로. (원인: 추첨은 소유 기준 GK 목표 2명이라 임대 온 GK로 명단 3명인 팀에 4번째 GK를 만들었다.)
# [2026-11-03 채택, 신민용 확정] 켬 — 20시즌 × 2시드 실측에서 리그 팀 GK 4명 12팀이 전부 이 경로(마지막 오프시즌
# squad_topup으로 새로 생성된 GK 1명 + 임대로 온 GK 2~3명)였다. [2026-11-06] 스위치 없이 기본 동작(위 GK 3명 보호 정책).
# [2026-11-03 신설, 신민용 확정 — "리그 팀 GK는 무조건 3명, 처음 만들어질 때도 차후에도(군팀은 예외)"] 시즌 중 가용 GK
# 최소 인원(명단 기준 — 임대 온 선수 포함, 임대 보낸 선수 제외). 예전엔 포메이션 생성 스위치(V3 계열)가 꺼져 있으면 2라,
# 이적·임대·입대로 GK가 빠진 팀이 2명에서 멈췄다(20시즌 후 리그 팀 37%가 GK 2명, 세계 GK 필요 인원 대비 약 4,200명 부족).
# 3이면 오프시즌 보충에서 GK를 먼저 확정 보충하고, 인원이 꽉 찬 팀은 포메이션 목표 대비 가장 초과한 필드 포지션의 최저
# OVR 선수와 1:1로 맞바꾼다(그 포지션 마지막 1명은 보호 — 기존 맞바꾸기 규칙). 군팀은 보충 대상이 아니다(_drop_mil_teams).
GK_MIN_AVAILABLE = 3
# [2026-11-06 신설·채택, 신민용 확정 — GK 2명 두 오프시즌 연속 금지(스위치 없음)] 오프시즌 보충에서 GK를 3명으로 못 채운 팀(자리가 꽉 찼고
# 포메이션 목표 대비 넘치는 필드 포지션도 없음)은 그 오프시즌엔 2명으로 둔다. 다음 오프시즌에도 3명 미만이면 그때는 무조건
# 3명 — 기존 추가·맞바꾸기가 다 안 되면 선수가 가장 많은 포지션의 백업 1명(그 포지션 선발 인원 + 백업 1명은 남김)을 GK와
# 1:1로 맞바꾼다(인원 상한까지 자리가 남아 있으면 그냥 추가). 사용자 구단(감독·구단주)은 강제 맞바꾸기 대상이 아니다.
# [2026-11-06 2차] "GK 1명 이하 즉시 보충"은 제거 — 오프시즌 끝 1명 이하는 기존 보충·초과 GK 정리가 이미 0팀으로 만든다.


def squad_v31_on():
    """V3.1(중원 배분·GK 3명 원칙)이 켜져 있는가."""
    return bool(SQUAD_BY_FORMATION_V31)


def squad_v3_family_on():
    """V3 선수단 생성·보충 경로(목표표 GK 3명·보충·조기은퇴 보호·포메이션 재검토 필터)를 쓰는가 — V3 또는 V3.1."""
    return bool(SQUAD_BY_FORMATION_V3 or SQUAD_BY_FORMATION_V31)


def squad_formation_gen_on():
    """선수단을 포메이션 기준으로 만드는가(월드 생성·목표표 GK 3명·가용 GK 최소 3명) — 기존 스위치 또는 V3·V3.1."""
    return bool(WORLD_SQUAD_BY_FORMATION or squad_v3_family_on())


SQUAD_TARGET_MIN_AVAILABLE_GK = 3 if squad_formation_gen_on() else GK_MIN_AVAILABLE   # 현재 가용 GK가 이 수 미만이면 GK 확정 보충·맞바꾸기


def set_world_squad_by_formation(on):
    """검증용 — 스위치와 그에 딸린 GK 최소 인원을 함께 바꾼다(실행 중 모듈 속성으로 읽힘)."""
    global WORLD_SQUAD_BY_FORMATION, SQUAD_TARGET_MIN_AVAILABLE_GK
    WORLD_SQUAD_BY_FORMATION = bool(on)
    SQUAD_TARGET_MIN_AVAILABLE_GK = 3 if squad_formation_gen_on() else GK_MIN_AVAILABLE


def set_squad_by_formation_v3(on):
    """검증용 — V3 스위치와 그에 딸린 GK 최소 인원을 함께 바꾼다."""
    global SQUAD_BY_FORMATION_V3, SQUAD_TARGET_MIN_AVAILABLE_GK
    SQUAD_BY_FORMATION_V3 = bool(on)
    SQUAD_TARGET_MIN_AVAILABLE_GK = 3 if squad_formation_gen_on() else GK_MIN_AVAILABLE


def set_squad_by_formation_v31(on):
    """검증용 — V3.1 스위치와 그에 딸린 GK 최소 인원을 함께 바꾼다."""
    global SQUAD_BY_FORMATION_V31, SQUAD_TARGET_MIN_AVAILABLE_GK
    SQUAD_BY_FORMATION_V31 = bool(on)
    SQUAD_TARGET_MIN_AVAILABLE_GK = 3 if squad_formation_gen_on() else GK_MIN_AVAILABLE


MANAGER_FAMILY_BACK3_PCT = 25             # 감독 포메이션 계열: 3백·5백 비율(%)
MANAGER_FAMILY_SCORE_BONUS = 0.10         # 계열 안 포메이션 선택 점수 가산

# [2026-09 신설, 신민용+advisor 확정 — "②포지션 적합도, 방향성이 중요
# 하다"] 그룹 "핵심" 포지션이 아닌 인접 포지션도 그 그룹의 26인 경쟁에
# 후보로 넣되, 최종 선발점수에 곱하는 적합도 배율로 세기를 조절한다.
# 핵심(정확히 그 그룹 소속)은 코드에서 항상 1.00으로 처리하므로 여기엔
# 없다. 방향이 대칭이 아니다 — 예: 윙어가 스트라이커로 전환되는 쪽
# (WG→ST 0.55)이 스트라이커가 윙으로 가는 쪽(ST→WG 0.45)보다 살짝
# 쉽다(드리블/크로스 능력이 있는 윙어가 최전방으로 가는 게, 정통
# 타겟맨이 측면으로 가는 것보다 현실적으로 더 자연스럽다는 판단).
# 기존 POSITION_COMPAT(클럽 포메이션 배치가 쓰는 표)이 "그 관계가
# 존재하는지"는 이미 담고 있지만, 정도(숫자)까지는 없어서 —
# advisor 확정 예시(WG 그룹 기준 핵심 1.00 / CF류 0.70~0.80 / ST류
# 0.40~0.55, 이 게임엔 CF 태그가 없어 가장 가까운 실존 포지션인 CAM로
# 대응) 그대로 다른 그룹에도 같은 원리(그룹에 인접한 포지션 0.55~0.75,
# 더 먼 포지션 0.30~0.45)를 확장 적용한다. {그룹: {포지션: 적합도}}.
INTL_GROUP_FIT = {
    "WG": {"ST": 0.45, "CAM": 0.65},
    "ST": {"LW": 0.55, "RW": 0.55, "CAM": 0.60},
    "AM": {"ST": 0.45, "LW": 0.60, "RW": 0.60, "CM": 0.70, "CDM": 0.30},
    "CM": {"CAM": 0.75},
    "FB": {"CB": 0.55},
    "CB": {"LB": 0.55, "RB": 0.55},
}

# [2026-09 신설, 신민용 확정: "한쪽에 좋은 선수가 몰려서 반대쪽이 0명"]
# 좌우가 한 그룹으로 묶인 그룹의 (왼쪽, 오른쪽) 포지션. 실측에서
# 12개국 중 2개국(이탈리아 LW4/RW0, 멕시코 LW4/RW0)이 윙어 한쪽 0명으로
# 뽑혔고, 풀백도 3:1 편중이 흔했다 — INTL_POSITION_GROUPS가 FB=[LB,RB],
# WG=[LW,RW]로 묶고 점수순으로만 뽑아 좌우 제약이 전혀 없었기 때문.
#
# 쿼터를 2/2로 쪼개지는 않는다 — 그러면 "오른쪽에 월드클래스가 3명
# 있어도 2명만"이라는 경직성이 생긴다. 각 방향 최소 1명만 먼저 확보하고
# 나머지는 기존 선발 점수순으로 자유롭게 채운다. 그 방향 후보가 아예
# 없는 나라에서는 강제하지 않는다(없는 RB를 억지로 만들지 않는다).
INTL_GROUP_SIDES = {
    "FB": ("LB", "RB"),
    "WG": ("LW", "RW"),
}

# 클럽 입단/오퍼 마진: 팀 평균 OVR 대비 내 OVR이 이만큼까지 낮아도 입단 가능.
#   국대와 같은 논리(입단=주전 출전, 벤치 미구현) → '주전 경쟁 가능' 수준.
#   ※ 국가 등급별 차등: 상위 리그일수록 문턱이 빡빡하다.
#     - S/A급(톱 리그): 마진 1 → 거의 그 팀 평균급이어야 입단.
#       (엘리트 전성기 90 → S급 1부, 평범 85 → A급 1부가 한계, S급은 못 감)
#     - 하위 등급: 점점 관대(아무나 데뷔 가능한 약체 리그).
CLUB_JOIN_MARGIN = 3   # (하위호환용 기본값 — 등급 미상 시 사용. my_join_margin/직접지원 계산 등에서 여전히 사용)
CLUB_JOIN_MARGIN_BY_GRADE = {
    "S": 1, "A": 1, "B": 3, "C": 4, "D": 5, "E": 6, "F": 7,
}

# [밸런스 재설계 2026-07, 신민용 설계+GPT 검토+실데이터(game.db 리그당 팀수
# 6~30팀) 대조 확정] 오퍼/입단/직접지원 세 경로를 하나의 기준으로 통일하기
# 위한 상수 모음. 숫자만 바꿔서 밸런스 조정이 가능하도록 전부 여기 모은다.

# 2) 계약 만료 임박 보너스 — "게임 내 남은 주 수" 기준(시즌=52주 고정).
#    (임계 주 수, 배율) 오름차순. 남은 주가 임계값 이하면 그 배율 적용,
#    마지막 구간을 넘으면 CONTRACT_URGENCY_FALLBACK 적용.
CONTRACT_URGENCY_BONUS = [
    (13,  1.6),   # 3개월 이하
    (26,  1.4),   # 6개월 이하
    (52,  1.2),   # 1년 이하
    (104, 1.0),   # 2년 이하
]
CONTRACT_URGENCY_FALLBACK = 0.9   # 2년 초과 — 장기계약, 관심 다소 낮음


# 4) 팀 후보 필터링 마진 — 국가 등급 대신 "그 팀이 자기 리그 안에서 상위
#    몇 %인가"로 결정. (누적 백분위 상한, 마진) — 리그 최강팀에 가까울수록
#    빡빡(마진1), 최하위권일수록 관대(마진5).
LEAGUE_RELATIVE_MARGIN_BANDS = [
    (0.2, 1),   # 상위 20% = 명문
    (0.4, 2),   # 상위 40% = 상위권
    (0.6, 3),   # 상위 60% = 중위권
    (0.8, 4),   # 상위 80% = 하위권
]
LEAGUE_RELATIVE_MARGIN_FALLBACK = 5   # 하위 20% = 최하위권 (그 이상 전부 포함)

# 4-1b) [2026-10 신설, 오퍼 생성 결함 수정] 패시브 오퍼 후보 팀의 "너무 약함"
#      하한. 기존 마진은 "팀이 나보다 너무 강하면 제외"만 있고 반대쪽 하한이
#      없어서, EPL OVR 90에게 바하마·리그투, 자국 1부 만석이면 2~4부 오퍼가
#      그대로 채워졌다. 팀 평균 OVR이 (내 시장 평가 OVR - 하한) 미만이면 후보에서
#      뺀다. 국내 = 내 보유 국적 나라의 팀, 해외 = 그 외.
OFFER_TEAM_FLOOR_DOMESTIC = 12
OFFER_TEAM_FLOOR_FOREIGN = 10
# 4-1c) [2026-10 버그수정, 신민용 리포트: "OVR 105·에이전트 A·브라질 득점왕인데 오퍼가 하나도 안
#      온다"] 위 하한은 "내 OVR − 10~12"를 그대로 써서, 세계 최강 팀 평균(스쿼드 평균 약 94)보다
#      훨씬 높은 선수(OVR 95 이상)에겐 하한이 "평균 95 이상인 팀"이 되어 지구상의 모든 팀이 "너무
#      약함"으로 빠졌다(소속 선수는 무소속 안전망도 없음 → 오퍼 0개). 하한의 기준 OVR을 세계 상위
#      OFFER_FLOOR_REF_TOPN개 팀 스쿼드 평균으로 상한을 씌운다 — 그보다 약한 선수는 예전과 완전히 같다.
OFFER_FLOOR_REF_TOPN = 5
# 4-1d) [같은 리포트] 26명 고정 리그(SS/S 1·2부, A 1부)의 만석 팀은 패시브 오퍼 후보에서 빠지는데
#      (강팀 오퍼 과다 방지), 팀 평균이 내 시장 평가 OVR보다 이 값 이상 낮은 팀은 "나보다 강한 팀"이
#      아니므로 만석이어도 자리를 비워 제안한다(입단 시 _make_room_on_join이 최저 OVR 선수를 내보낸다).
#      이 예외가 없으면 OVR 93~95 선수는 하한(4-1b) 위의 팀이 거의 전부 26명 고정 리그라 오퍼가 0개였다.
OFFER_STAR_FULL_BYPASS_GAP = 5.0

def get_league_relative_margin(pct: float) -> int:
    """팀의 리그 내 백분위(0에 가까울수록 강팀)로 마진(1~5)을 반환."""
    for cap, margin in LEAGUE_RELATIVE_MARGIN_BANDS:
        if pct <= cap:
            return margin
    return LEAGUE_RELATIVE_MARGIN_FALLBACK


def get_contract_urgency_mult(weeks_left: int) -> float:
    """계약 만료까지 남은 주 수로 오퍼 확률 배율을 반환."""
    for cap, mult in CONTRACT_URGENCY_BONUS:
        if weeks_left <= cap:
            return mult
    return CONTRACT_URGENCY_FALLBACK


CONTINENT_NAMES = ["유럽","아시아","아프리카","북미+남미"]

# OVR 범위 (등급별)
OVR_RANGES = {
    # (하한, 상한): 리그에 존재할 수 있는 선수 OVR 범위
    # 하한 = 최약팀 벤치 수준, 상한 = 최강팀 에이스 수준
    # CONTINENT_OVR_BONUS로 대륙별 추가 보정 (유럽+1, 아시아-3 등)
    # tier1 목표 avg: SS=93 / S=90 / A(유럽)=86 / A(아시아)=82 / B=75 / C=65
    # tier2 목표 avg: SS=88.5 / S=86.6 / A=78.3 / B=67.7 / C=56.5
    # [버그수정 2026-07] SS는 이미 5부(내셔널리그)가 실존하는데 OVR_RANGES가
    # 4부까지만 정의돼 있었다 — 5부 조회 시 아래 폴백(_tier_top_ovr)이 타면서
    # tier1과 비슷한 값이 나오는 문제가 있었다(피라미드 밑바닥인데 최상위급
    # OVR이 나오는 심각한 역전). S도 6부 신설에 맞춰 같이 정의한다.
    # S 6부는 "스페인 6부 ≈ 한국(A급) 4부" 기준(대화에서 합의한 벤치마크)에
    # 맞춰 A 4부(42-53) 근처로 맞추고, 5부는 4부와 6부 사이에 오도록 재조정.
    # [2026-07 재조정, 신민용 지적: "잉글랜드 2부가 스페인 2부랑 비슷하거나
    # 낮다 — 챔피언십은 80후반~90대로 맞춰져야 한다"] 기존 84~94는 S급
    # 2부(86~94, 스페인 세군다 등)보다도 낮은 상한이라 챔피언십이 오히려
    # 밀리는 역전이 있었다.
    # [2026-07 재수정, 신민용 리포트: "잉글랜드 2부가 1부랑 OVR 차이가
    # 아예 안 난다 — 다 90 이상이다"] 위에서 89~99로 올렸던 게 과했다 —
    # tier1(90~100)과 겹치는 폭이 너무 커서(사실상 -1 차이) 실질적으로
    # 구분이 안 됐다. 아래 STAR_COUNT_BY_GRADE 조정(스타 슬롯 축소)과
    # 함께, 상한을 92로 낮춰 "챔피언십 에이스급 = 80대 후반~90대 초반"
    # (실측 목표 평균 ≈88, 스페인 세군다 ≈80.7보다는 확실히 위,
    # 잉글랜드 1부(90~100)와는 명확히 갈리도록) 재조정.
    # [2026-07 버그수정, 신민용 리포트: "잉글랜드 3부 리그가 스페인 3부
    # 리그보다 낮다"] 확인해보니 3~6부 전 구간에서 SS(잉글랜드)가 S(프랑스/
    # 스페인/독일/이탈리아/브라질 공용)보다 낮게 잡혀 있었다 — 예:
    # 3부 SS(68~80) vs S(76~88), 6부 SS(28~40) vs S(44~56). 2부는 앞서
    # 여러 차례(위 주석 참고) 챔피언십 vs 세군다 문제로 조정된 적이
    # 있었지만, 그 아래 3~6부는 그 조정에서 함께 안 딸려 올라와서 예전
    # (더 낮았던) 값 그대로 남아있었다. SS 내부 서열(1부>2부>3부…)은
    # 그대로 유지하면서, 3~6부를 S의 해당 부수보다 확실히 위로 재조정한다.
    # [2026-08 신설, 신민용 확정: "10부까지 늘릴 수 있게 설계"] SS/S(현재
    # 실제로 6부까지 쓰이는 등급)에 7~10부를 명시적으로 채운다. 값은
    # database._tier_top_ovr / _generate_team_players / ai_lifecycle.
    # _retire_and_replace가 "표에 없는 tier"를 만났을 때 쓰던 자동 감쇠
    # 폴백(한 부수당 STEP=8씩 하락, 15 하한)과 정확히 동일한 수식으로
    # 계산했다 — 즉 동작은 이전과 100% 같고, 그 폴백에 의존하던 값을
    # 표에 명시적으로 고정해서 나중에 따로 손볼 수 있게 만든 것뿐이다.
    # A~F는 원래도 6부까지 못 채운 채로 저 폴백에 기대 왔고(A/B는 4부,
    # C~F는 3~4부까지만 정의) 여전히 안전하게 동작하므로 그대로 둔다 —
    # 하위 등급 국가가 실제로 7부 이상을 가질 일은 현실적으로 드물다.
    # [2026-08 재조정, 신민용 리포트: "잉글랜드에 비해 스페인/독일/프랑스/
    # 이탈리아 2부가 너무 높다 — 잉글 2부는 85가 평균인데 87~91이 나와야
    # 하고, 나머지 S(스페인/독일/프랑스/이탈리아) 2부는 90대 초반인데
    # 84~88로 내려가야 한다. 브라질은 그보다 한 단계 더 낮은 83~87"]
    # 실측(2016시즌 세이브): SS 2부 평균 85.9(목표 87~91), S 2부 평균
    # 91.1~91.6(목표 84~88, 브라질만 89.3→목표 83~87). SS는 위로,
    # S는 아래로 재조정. 브라질은 이미 CONTINENT_OVR_BONUS가 유럽(+1)
    # 대비 남미(0)라 S 재조정만으로 자연히 84~88보다 한 단계 낮은
    # 83~87대에 들어온다(실측으로 재확인 완료) — 별도 COUNTRY_OVR_ADJ는
    # 필요 없었다.
    # [2026-08 재조정, 신민용 확정: "챔피언십(2부) 우승권도 89~90은
    # 되어야 한다"] SS는 잉글랜드 전용 등급이라 여기(2부 상한)만 올려도
    # 다른 나라엔 영향이 없다. get_ovr_range()가 COUNTRY_LEAGUE_OVR_
    # OVERRIDE["잉글랜드"](88,98) 대비 이 tier1(90,100) 기본값의 델타(각
    # -2)를 그대로 이 tier2 값에도 적용하므로, 여기 상한을 95→100으로
    # 올리면 실제 잉글랜드 2부 상한은 93→98로 함께 올라간다(database.py의
    # STAR_STRENGTH_PENALTY_MAX_BY_GRADE["SS"], SS 2부 엘리트 슬롯 상한
    # 조정과 함께 실측 반영, 3부 이하는 그대로 유지).
    # [2026-08 재조정, 신민용 지적: "잉글 2부가 스페인/이탈리아/독일/
    # 프랑스 2부보다 하한은 너무 낮고(79) 상한은 1부와 같다(98) — 하한
    # 84대, 상한 91~92가 맞는듯"] get_ovr_range()가 COUNTRY_LEAGUE_OVR_
    # OVERRIDE["잉글랜드"](88,98) 대비 이 tier1(90,100) 기본값의 델타
    # (각 -2)를 그대로 tier2에도 적용하는 구조라, 여기 tier2를
    # (81,100)→(86,94)로 올리면 실제 잉글랜드 2부 범위가 (79,98)→
    # (84,92)가 된다 — 실측한 스페인(84,92)/이탈리아·독일(82,92)/
    # 프랑스(83,92)와 정확히 같은 상한(92)대로 맞춰짐.
    "SS":{1:(90,100),2:(86,94),3:(78,90),4:(66,78),5:(56,68),6:(46,58),
          7:(38,50),8:(30,42),9:(22,34),10:(15,26)},
    "S": {1:(85,96), 2:(80,90),3:(76,88),4:(62,73),5:(52,64),6:(44,56),
          7:(36,48),8:(28,40),9:(20,32),10:(15,24)},
    "A": {1:(82,94), 2:(73,85),3:(65,75),4:(55,68)},
    "B": {1:(72,82), 2:(66,74),3:(55,63),4:(38,49)},
    "C": {1:(63,73), 2:(55,63),3:(43,52),4:(29,40)},
    "D": {1:(53,63), 2:(43,53),3:(33,43)},
    "E": {1:(43,53), 2:(33,43),3:(26,35)},
    "F": {1:(33,43), 2:(25,35),3:(18,27)},
}

# ── 포지션군 (평점/오퍼 임계치 분리용) ──────────────────────
POS_GROUP = {
    "GK":"GK",
    "CB":"수비","LB":"수비","RB":"수비",
    "CDM":"미드","CM":"미드",
    "CAM":"공격","LW":"공격","RW":"공격","CF":"공격","ST":"공격",
}
DEF_POS = {"CB","LB","RB","CDM"}   # 수비 라인 평점 보너스 대상

# 재계약/오퍼 평점 기준선 (포지션군별). 공격수 편향 보정.
RENEW_RATING = {"공격":6.5, "미드":6.3, "수비":6.1, "GK":6.1}

# ── 리그 수준 적합성 / 도태 시스템 ──────────────────────────
# OVR 격차(gap = 팀평균OVR(본인제외) - 내OVR) 기반 벤치 확률
BENCH_BY_GAP = [(-5,0.02),(0,0.08),(5,0.20),(10,0.45),(15,0.70),(999,0.90)]
# [2026-12-11 신설, 신민용 확정 — 내 선수 폼 관리(A)] 클럽 경기 선발 제외 확률에 최근 폼 가산을 더한다(강제 벤치 아님).
#   가산 방식(곱하기 아님): 역할·감독 관계 배율로 이미 작아진 확률에 곱하면 거의 안 움직여서(주전 96% → 91%) 더하기로 확정.
#   OVR이 팀보다 크게 높은 선수도 예외 없이 같은 가산. 더한 뒤 기존 상한(0.95)을 그대로 적용한다.
#   폼 = 내 최근 출전 경기(최대 MY_FORM_MAX_APPS)에서 "내 평점 − 같은 경기 우리 팀 선발(나 제외) 평균 평점"의 평균.
#   팀의 최근 MY_FORM_TEAM_WINDOW 경기(이 클럽 기록 경기) 안에 내 출전이 MY_FORM_MIN_APPS 미만이면 가산 해제(0) —
#   빠진 뒤 몇 경기 지나면 원래 기준(OVR 격차)으로 돌아가 다시 기회를 받는다. 국가대표 경기엔 적용하지 않는다.
#   감독 관계 공식은 그대로. 벤치 판정 난수는 예전과 같은 1개.
MY_FORM_BENCH_ADD = ((-0.5, 0.25), (-0.3, 0.10))   # (팀 평균 대비 평점 이하, 선발 제외 확률 가산) — 위에서부터 먼저 맞는 것
MY_FORM_MAX_APPS = 5
MY_FORM_MIN_APPS = 3
MY_FORM_TEAM_WINDOW = 6
# [2026-12-18 신민용 요청 — 골키퍼 문제] 평점 보정 2가지(실측: 엔진 경기 리그 3개). 골키퍼는 원래 동료보다 0.16~0.33 낮게 나와
#   정상 골키퍼가 26% 확률로 "부진"으로 잡혔다 → 그만큼 올려 비교. 30분도 못 뛴 교체 출전은 0.4~0.7 낮게 나온다 → 폼에서 뺀다.
#   내 선수 · 본 게임 AI 선수 · 게임 모드가 같은 값을 쓴다(form_rule.py).
MY_FORM_GK_BASE = 0.25
MY_FORM_MIN_MINUTES = 30
# [2026-12-18 신민용 요청] 국가대표는 "어지간하면 주전으로 가고 너무 못하면 내린다" — 그 대회 경기만 보고(최소 3경기), 팀 선발
#   평균보다 0.8 이상 낮을 때만 선발 제외 확률을 더한다. 감독 성향 배율은 클럽과 같다.
NAT_FORM_BENCH_ADD = ((-0.8, 0.50),)
# [2026-12-11 신설, 신민용 확정 — 성향별 폼 가산(완화안)] 위 폼 가산(MY_FORM_BENCH_ADD)에만 감독 관리 성향 배율을 곱한다.
#   감독 관계·방출·스트레스·AI 선발은 그대로. 성향이 없거나 모르는 값·나이 조건 밖이면 ×1.0(일반).
MANAGER_FORM_MULT = {"뚝심형": 0.7, "성과주의": 1.3, "엄격함": 1.1, "온화함": 0.85}
MANAGER_FORM_AGE_MULT = {"유스 중시": ("le", 23, 0.5), "베테랑 신뢰": ("ge", 30, 0.5)}   # (비교, 나이, 배율)

# [2026-12-11 신설, 신민용 확정 — AI 로테이션(B)] 내 소속팀이 나오는 클럽 경기(체인 엔진 경로)에서만 양 팀 AI 감독이
#   경기 중요도·상대 전력·직전 경기 간격을 보고 선발 일부를 쉬게 한다. 내 선수 본인·AI끼리 경기·league_live·전력 계산·
#   화면 선발은 대상이 아니다(경기 정보 match_ctx가 넘어올 때만 작동 — team_plan.build_team_plan 주석).
#   · 휴식 인원 = 표[경기 성격][전력 우위 구간] + (직전 경기 ROTATION_CONGEST_DAYS일 이내면 ROTATION_CONGEST_ADD[성격]),
#     상한 ROTATION_MAX_REST, 그다음 감독 성향 배율을 곱해 내림(뚝심형 ×0.5 — 3→1, 5→2).
#   · 전력 우위 = 이 팀 − 상대 팀의 AI 상위 11명 평균 OVR. 구간: ≥ROTATION_GAP_HI / ≥ROTATION_GAP_MID / 그 아래.
#   · GK와 보호 선수(선발 필드 선수 중 "같은 자리 최선 비선발 선수와의 유효 적합도 격차" 상위 ROTATION_PROTECT_N명)는
#     쉬지 않는다. 휴식 선수는 (팀, 연도, 날짜, 대회, 경기) 해시 순서로 고른다 — 공용 난수를 쓰지 않는다.
#   · 대체 = 남은 선수로 최적 배치. 전력외는 다른 선수로 자리를 못 채울 때만(부족한 인원만큼) 후보에 넣는다.
ROTATION_MAX_REST = 5
ROTATION_PROTECT_N = 3
ROTATION_GAP_HI = 8.0
ROTATION_GAP_MID = 3.0
ROTATION_CONGEST_DAYS = 3
# 경기 성격 → (우위 ≥HI, MID~HI, MID 미만) 기본 휴식 인원
ROTATION_REST_TABLE = {
    "top": (0, 0, 0),            # 대륙 토너먼트(PO 이후), 국내컵·하부컵 4강·결승, 슈퍼컵, 국내 슈퍼컵, 클럽월드컵, 승강PO
    "league": (0, 0, 0),
    "cont_league": (2, 1, 0),    # 대륙 대회 리그 단계
    "cup_qf": (2, 0, 0),
    "cup_r16": (3, 2, 0),
    "cup_early": (4, 3, 1),
    "cup_3rd": (3, 3, 3),
}
ROTATION_CONGEST_ADD = {"top": 0, "league": 1, "cont_league": 1, "cup_qf": 1, "cup_r16": 1, "cup_early": 1, "cup_3rd": 1}
ROTATION_MANAGER_MULT = {"뚝심형": 0.5}     # 나머지 성향·미지정 ×1.0

# [리그 등급별 방출 격차 기준] 팀 평균OVR(본인 제외) 대비 내 OVR 격차
#   방출 조건: gap >= 기준 AND manager_relation < RELEASE_REL_THRESHOLD
#   재계약 거부: gap >= 기준 (감독 관계 무관 — 계약 만료 시 무조건 재계약 안 함)
RELEASE_GAP_BY_GRADE = {
    "SS": 2,   # EPL — 조금만 부족해도 교체
    "S":  3,   # 빅리그 — 약간의 관용
    "A":  4,   # 준메이저
    "B":  5,   # 중위리그
    "C":  6,   # 하위리그
    "D":  8,   # 최하위
    "E":  8,
    "F":  8,
}
# 방출 트리거 감독 관계 임계치 (이 값 미만일 때만 방출 실행)
RELEASE_REL_THRESHOLD = 30

# ── 개인 수상 시스템 ────────────────────────────────────────

# [2026-07 신설, 신민용 설계+확정] 인기도(popularity) = "최근 화제성" —
# 같은 활약(골/도움/평점)이라도 뛰는 리그 수준에 따라 실제로 얼마나
# 화제가 되는지는 다르다("K5에서 20골"과 "EPL에서 20골"은 다른 이야기).
# 국내리그 인기도 획득량에 곱하는 배수. 하위 리그라고 너무 심하게
# 깎으면(예: F=0.25배) 하부리그 선수는 아무리 잘해도 인기도가 거의 안
# 올라 답답해지므로, 최저를 0.45로 두어 격차를 과하게 벌리지 않는다.
LEAGUE_POP_MULT = {
    "SS": 1.40, "S": 1.25, "A": 1.10, "B": 1.00,
    "C": 0.90, "D": 0.75, "E": 0.60, "F": 0.45,
}
# 포지션별 시즌 기대 득점 베이스 (14경기 풀시즌 기준).
# [설계 변경] OVR로 스케일링하지 않는다 — 주전 스트라이커는 못하든 잘하든
#   팀 내에서 슈팅 기회 자체를 비슷하게 가져가므로(주포지션 역할이 기회량을
#   결정), OVR70이든 99든 ST는 항상 이 기준치(15~20골) 근방에서 형성된다.
#   실력 차이는 골 수가 아니라 평점(rating)·OVR 자체로 반영된다.
AWARD_POS_GOAL = {"ST":18,"CF":14,"LW":9,"RW":9,"CAM":7,"CM":4,"GK":0.48}
# 포지션별 시즌 기대 도움 베이스 (마찬가지로 OVR 무관 고정 기준치)
AWARD_POS_ASSIST = {"CAM":11,"CM":8,"LW":8,"RW":8,"CF":6,"ST":5,"GK":0.48}
# [2026-09 신설, 신민용 확정: "GK도 득점은 가능하지, 무조건 하는게 문제인거지 /
# 세트피스 담당 여부 같은 별도 능력치를 추가할 필요는 없다"] 이 표에 GK 항목이
# 없어서 game_engine._estimate_ai_season이 .get(pos, 1) 기본값 1로 떨어뜨렸고,
# 그 결과 GK가 CB와 같은 기대치를 받아 전 세계 GK의 16.6%가 매 시즌 득점했다
# (2005시즌 실측 25,670명: 0골 83.4% / 1골 13.3% / 2골 3.0% / 3골 0.2%).
# 기존 값(ST~CM)은 "이미 밸런싱 끝난 값"이라 전혀 건드리지 않고 GK 항목만
# 새로 추가한다. 팀 강도항(_d*0.2)도 GK만 0으로 두어야 강팀 GK가 확정 득점을
# 받지 않는다 — game_engine._POS_TEAM_STRENGTH_COEF 주석 참고.
#
# 0.48은 실제 코드의 득점 생성식(g_base × _tailed_season_mult + 뎁스 감쇠 +
# 팀 득점 예산 배분)을 그대로 태운 헤드리스 실측(1시즌, GK 약 25,900명)으로
# 고른 값이다 — 이론값이 아니라 측정값:
#     기준치 0.05 → 0골 100%    (꼬리가 아예 사라짐, 과교정)
#     기준치 0.30 → 1골 0.08%   (너무 희귀)
#     기준치 0.45 → 1골 1.05% / 2골 0.10% / 3골 0.004%
#     기준치 0.48 → 1골 1.64% / 2골 0.13% / 3골 0.004%   ← 채택
#     기준치 0.50 → 1골 1.99% / 2골 0.15% / 3골 0.008%
#     기준치 0.55 → 1골 3.05% / 2골 0.25%  (목표 상한 초과)
# 신민용 목표치(0골 97~99% / 1골 1~2% / 2골 0.1~0.3% / 3골+ 극소수) 정중앙.
# 도움도 같은 값을 쓴다(실측 1도움 1.62% / 2도움 0.07%).
# [2026-10 신설, 신민용 확정: "수비수들은 잘해봤자 무조건 1G 1A — 이런 포지션들한테도 골 어시가
# 넘어가는 게 맞다"] 위 두 표엔 CB·LB·RB·LWB·RWB·CDM·LM·RM이 없어서 AI 시즌 추정치
# (game_engine._estimate_ai_season / estimate_ai_season_batch)가 .get(pos, 1) 기본값 1골·1도움으로
# 떨어졌고, 뎁스 감쇠·팀 득점 배분을 거치면 CB·풀백·CDM의 90%가 시즌 1골 이하였다(1989시즌 추정치
# 실측: CB 1골 이하 88%, CDM 90%, LM/RM 85%, 수비수 골 비중 6.0%). 기존 값(ST~CM·GK)은 "이미
# 밸런싱 끝난 값"이라 그대로 두고, 빠진 포지션만 추정 전용 표에 채운다 — 발롱도르 채점의 포지션
# 기대치(_BALLON_POS_*_FALLBACK)는 따로라 건드리지 않는다.
# 값은 실제 추정 경로(뎁스 감쇠 + 팀 득점 배분)를 그대로 태운 헤드리스 측정(1989시즌, 15경기+ 약
# 14만 명)으로 골랐다. 팀 득점은 고정이라 수비·미드 몫이 늘면 공격수 몫이 준다 — 리그 득점왕
# 평균 하락을 10% 안으로 묶는 선에서 정했다:
#   기본값(1/1)         수비 골 6.0%  도움 9.2%   득점왕 평균 21.7   CB 1골 이하 88%
#   CB 2.0·CDM 2.2 등   수비 골 12.7% 도움 18.2%  득점왕 평균 17.9(-17%)  ← 과함
#   CB 1.6·CDM 1.6 등   수비 골 10.1% 도움 16.4%  득점왕 평균 19.2(-12%)
#   CB 1.5·CDM 1.4 등   수비 골 9.1%  도움 17.1%  득점왕 평균 19.6(-9.5%)  ← 채택
EST_POS_GOAL = {**AWARD_POS_GOAL, "CB": 1.5, "LB": 1.0, "RB": 1.0, "LWB": 1.2, "RWB": 1.2,
                "CDM": 1.4, "LM": 3.0, "RM": 3.0}
EST_POS_ASSIST = {**AWARD_POS_ASSIST, "CB": 1.3, "LB": 2.4, "RB": 2.4, "LWB": 3.2, "RWB": 3.2,
                  "CDM": 3.0, "LM": 5.0, "RM": 5.0}
# 사모라상(최저 실점 GK) 최소 출전 경기 수.
#   8팀 리그(더블 라운드로빈)는 한 시즌 리그 14경기이므로, 출전 기준이
#   리그 규모를 넘으면(예: 20) 사실상 수상 불가가 된다. 리그 14경기 기준
#   약 85% 출전선인 12로 둔다(골든글러브 클린시트 10개와 비슷한 난이도).
#   ※ season_matches 는 리그 경기만 카운트(챔스/대표전은 미포함).
ZAMORA_MIN_MATCHES = 12
# 공격 가담 포지션 (수상 후보 풀)
ATTACK_POS = ("ST","CF","LW","RW","CAM","CM")
# 발롱도르 후보 리그 등급 (최상위 리그만)
BALLON_DOR_GRADES = ("SS","S")  # SS=EPL, S=유럽 빅4(프랑스/스페인/독일/
# 이탈리아). [2026-09 수정] 브라질은 더 이상 여기 없음 — COUNTRY_LEAGUE_
# GRADE에서 S→A로 내려갔다(포르투갈과 동급). A급은 국제무대 증명이
# 있어야만 발롱도르 후보가 된다(_is_ballon_candidate 참고).
# [버그수정 2026-07, 신민용 지적: "발롱도르는 S급 리그에서만 받게 설계했는데
# A급도 받는 버그"] 원래 S등급 이상만 대상이었는데 A(대륙 메이저 — 한국
# K1, 멕시코, 미국, 일본 등)까지 후보에 끼어드는 상태였다. S 이상으로 되돌림.
# (푸스카스상 게이트(_PUSKAS_GRADES)와 동일하게 SS/S만 남긴다.)
# [2026-07 추가, 신민용 지적: "A급이라도 월드컵 같은 국제무대에서 캐리하면
# 발롱 받을 수 있게"] 이 상수 자체(SS/S만)는 안 바꾼다 — 대신
# game_engine.py의 _process_awards가 이 상수 밖(A급 이하) 선수도
# _major_stage_carry()(월드컵 결승급 활약/유로 우승 실제 증명)를
# 통과하면 별도 경로로 후보 자격을 준다. 즉 "A급이 자국리그 골만으로
# 후보가 되는 것"(위에서 고친 버그)과 "A급이 월드컵을 실제로 캐리해서
# 후보가 되는 것"은 다른 이야기 — 후자만 허용한다.

# 포지션 그룹 (베스트 11 포메이션용)
GK_POS = ("GK",)
DF_POS = ("CB", "LB", "RB", "LWB", "RWB")
MF_POS = ("CDM", "CM", "CAM")
FW_POS = ("LW", "RW", "CF", "ST")

# ── 국가대표 선발 기준 ────────────────────────────────────────
# 국대 grade(FIFA 랭크 기반) 별 월드클래스 수 / 최소 출전 OVR
#   - wc_count: 스쿼드 내 worldclass 선수 목표 수 (min, max)
#   - min_ovr : 출전 가능한 최소 OVR
#   - top2    : S급 중 FIFA 랭크 상위 2개국은 더 높은 기준 적용
NAT_SQUAD_STANDARD = {
    "S": {
        "wc_count": (3, 4),
        "min_ovr":  88,
        "top2_min_ovr": 90,   # S급 피파랭크 상위 2개국 최소 OVR
    },
    "A": {"wc_count": (0, 2), "min_ovr": 80},
    "B": {"wc_count": (0, 1), "min_ovr": 72},
    "C": {"wc_count": (0, 0), "min_ovr": 64},
    "D": {"wc_count": (0, 0), "min_ovr": 55},
    "E": {"wc_count": (0, 0), "min_ovr": 55},
    "F": {"wc_count": (0, 0), "min_ovr": 55},
}

# ── 클럽 리그 등급별 선수 구성 기준 ─────────────────────────
# AI 선수 생성/이적 시 리그 등급에 맞는 talent_tier 비율 목표
# wc_per_team: 팀당 worldclass 선수 목표 수 (min, max)
# min_ovr    : 해당 리그에서 뛸 수 있는 최소 OVR (1부 기준)
LEAGUE_SQUAD_STANDARD = {
    "SS": {"wc_per_team": (3, 4), "min_talent": "elite",    "min_ovr": 90},
    "S":  {"wc_per_team": (1, 2), "min_talent": "elite",    "min_ovr": 85},
    "A":  {"wc_per_team": (0, 1), "min_talent": "pro",      "min_ovr": 78},
    "B":  {"wc_per_team": (0, 0), "min_talent": "pro",      "min_ovr": 70},
    "C":  {"wc_per_team": (0, 0), "min_talent": "semipro",  "min_ovr": 62},
    "D":  {"wc_per_team": (0, 0), "min_talent": "semipro",  "min_ovr": 55},
    "E":  {"wc_per_team": (0, 0), "min_talent": "ordinary", "min_ovr": 45},
    "F":  {"wc_per_team": (0, 0), "min_talent": "ordinary", "min_ovr": 35},
}



# ── 나이별 OVR 성장 곡선(잠재치 대비 비율) ──────────────────
# [2026-08 신설, 신민용 확정(GPT 협업 설계)] "16~17세에 이미 잠재치를
# 거의 다 찍는" 문제(생성 시점 스케일링이 신인 교체/스쿼드 보정 경로엔
# 아예 안 걸려있던 버그, ai_lifecycle.py 참고)를 계기로 나이별 성장
# 곡선 자체를 명시적인 표로 교체한다 — 기존 "16세 86~93%→22세 100%
# 선형보간" 대신, 나이마다 정확한 목표 비율을 지정하고 26세부터 완전
# 성숙(100%)으로 본다. database.py(_generate_team_players, 최초 생성)와
# ai_lifecycle.py(_retire_and_replace/_rebalance_squad_sizes, 신인 교체)
# 양쪽이 이 표 하나를 공유해야 두 생성 경로가 항상 일치한다.
AGE_OVR_FRACTION = {
    16: 0.70, 17: 0.74, 18: 0.78, 19: 0.83, 20: 0.90,
    21: 0.92, 22: 0.94, 23: 0.96, 24: 0.97, 25: 0.98,
}
AGE_OVR_FRACTION_MATURE_AGE = 26  # 이 나이부터 100%(스케일 없음)

# [2026-08 신설] 1% 확률의 "조기 성장형" 특급 유망주 — 같은 나이라도
# 일반 곡선보다 훨씬 높은 비율에서 시작해 26세 이전에 이미 정상급에
# 근접한다("16살인데 이미 프로가 주목하는 괴물" 케이스).
AGE_OVR_FRACTION_ELITE = {
    16: 0.81, 17: 0.83, 18: 0.85, 19: 0.88, 20: 0.91,
    21: 0.93, 22: 0.95, 23: 0.965, 24: 0.975, 25: 0.985,
}
AGE_OVR_ELITE_CHANCE = 0.01  # 신인/유망주 생성 시 이 표를 대신 쓸 확률


# ── 시즌 중 신인 생성 나이 — 성인 구단 첫 진입(2026-10-27 신민용 확정 최종안) ──
# 게임 시작(월드 생성) 나이는 위 SEED_AGE_EQ_* 그대로 두고, 그 뒤 시즌마다 성인 구단(1·2·3부 …)에
# 새로 생겨나는 신인만 이 표로 나이를 뽑는다(은퇴 대체·스쿼드 보충·오퍼 빈자리 보충·포지션 맞바꾸기·
# 승강 물갈이 — ai_lifecycle._roll_newbie_age). 생성 인원은 그대로, 나이만 배분한다.
#   - 중심 18~20세(64%), 16~17세 조기 진입, 21~22세 늦은 진입, 23~24세 늦은 프로 진입, 25세 이상 없음.
#   - 유스(산하팀) 신인 생성·승격 규칙은 별도 — 산하팀 신인은 예전 17~21세 균등 그대로다.
#   - 외국인으로 정해진 신인(해외 유망주 영입)은 NEWBIE_FOREIGN_AGE_RANGE(18~23세) 안에서만 —
#     이 표에서 그 범위 밖(16·17·24세)이 나오면 범위 안 비율(같은 표를 다시 정규화)로 다시 뽑는다.
#     23~29세는 생성 나이가 아니라 해외 이적이 일어나는 나이라 생성에는 쓰지 않는다.
# 현실 통계가 아니라 시뮬레이션 설계값이다(%).
NEWBIE_ADULT_AGE_WEIGHTS = {16: 2, 17: 6, 18: 18, 19: 24, 20: 22, 21: 15, 22: 8, 23: 3, 24: 2}
NEWBIE_FOREIGN_AGE_RANGE = (18, 23)
assert sum(NEWBIE_ADULT_AGE_WEIGHTS.values()) == 100


# ── 국가대표 은퇴(2026-10-27 신민용 확정) ──
# 단위: 그 시즌 은퇴 확률(%). 행 = 판정 시점 나이(28~42), 열 = 마지막 출전 이후 연속 미출전 연수
# (1, 2, …, 9, 10년+). 매 시즌 은퇴하지 않은 선수에게 다시 적용한다(ai_lifecycle._nt_retirement_pass).
#   - 대상: 국가대표 출전(A매치·예선·친선 평가전·올림픽 — intl_squad.appearances > 0) 기록이 한 번이라도
#     있는 AI 선수. 내 선수는 은퇴 경로가 따로 있어 대상이 아니다.
#   - 그 해 미선발(후보탈락 포함)이거나 소집됐지만 출전하지 않았으면 미출전 연수 +1, 출전하면 0.
#   - 28세 미만은 0%, 42세보다 많으면 42세 행, 10년 이상은 10년+ 칸.
#   - 은퇴가 결정되면 그 해로 기록하고 이후 대표팀(올림픽 포함) 선발 대상에서 뺀다.
#   - 클럽 은퇴와는 별개다. 현실 통계가 아니라 시뮬레이션 설계값이다.
NT_RETIRE_PROB_TABLE = {
    #     1   2   3   4   5   6   7    8    9   10+
    28: (0,   5, 10, 15, 20, 25, 30,  35,  40,  45),
    29: (0,   5, 10, 15, 20, 25, 30,  35,  40,  45),
    30: (0,   5, 10, 15, 20, 25, 30,  35,  40,  45),
    31: (0,  10, 15, 20, 25, 30, 35,  40,  45,  50),
    32: (0,  10, 15, 20, 25, 30, 35,  40,  45,  50),
    33: (5,  15, 25, 35, 40, 45, 50,  55,  60,  65),
    34: (5,  15, 25, 35, 40, 45, 50,  55,  60,  65),
    35: (10, 20, 30, 40, 50, 55, 60,  65,  70,  75),
    36: (10, 20, 30, 40, 50, 55, 60,  65,  70,  75),
    37: (15, 30, 40, 50, 60, 65, 70,  75,  80,  85),
    38: (20, 35, 50, 60, 70, 75, 80,  85,  90,  95),
    39: (25, 40, 55, 65, 75, 80, 85,  90,  95, 100),
    40: (35, 50, 65, 75, 85, 90, 95, 100, 100, 100),
    41: (50, 65, 80, 90, 95, 100, 100, 100, 100, 100),
    42: (70, 80, 90, 95, 100, 100, 100, 100, 100, 100),
}
NT_RETIRE_MIN_AGE = 28
NT_RETIRE_MAX_AGE = 42
for _k, _v in NT_RETIRE_PROB_TABLE.items():
    assert len(_v) == 10, _k


def nt_retire_prob(age, dry_years):
    """국가대표 은퇴 확률(0~1). dry_years = 마지막 출전 이후 연속 미출전 연수(0이면 판정 없음)."""
    if age is None or dry_years is None or dry_years < 1 or age < NT_RETIRE_MIN_AGE:
        return 0.0
    row = NT_RETIRE_PROB_TABLE[min(int(age), NT_RETIRE_MAX_AGE)]
    return row[min(int(dry_years), 10) - 1] / 100.0


# ── 월드 생성 시작 나이 분포(평형 분포) ───────────────────────
# [2026-10 신설, 시작 생성기 OVR 하락 조사] 예전엔 월드 생성 시 모든 선수의
# 나이를 리그·부수와 무관하게 triangular(17, 34, 25)로 뽑았다. 15시즌 실측
# (시드 12345·777)에서 시즌 중 규칙이 만드는 평형 나이 분포는 이와 달라서
# (어린 선수·노장이 더 많고 24~27세 봉우리가 낮음), 시작 세대가 은퇴하는
# 약 9시즌 동안 1부 평균이 떨어지는 원인 중 "나이 구성 몫(약 -0.6)"이 됐다.
# 시작 나이를 그 평형 분포에서 직접 뽑아 이 몫을 없앤다.
#   - 표는 15시즌 후 2시드 합산 나이별 비율(%)이다. 열은 17~35세(17 = ≤17).
#   - 36세 이상 꼬리(평형 상태 약 4.5%)는 시작 분포에 넣지 않고 잘라낸 뒤
#     재정규화한다(random.choices가 가중치를 그대로 정규화한다).
#   - 1부는 리그 강도 구간별로 다른 행을 쓴다. 구간은 그 리그 1부 OVR 범위
#     하한(get_ovr_range)으로 정한다 — 생성 시점의 리그 평균은 이 하한과
#     거의 같다(실측: 하한 +0.3~1.5).
# False면 기존 triangular(17, 34, 25)와 완전히 같은 경로를 탄다.
SEED_AGE_EQUILIBRIUM = True
SEED_AGE_EQ_MIN_AGE = 17
SEED_AGE_EQ_TABLE = {
    #           17   18   19   20   21   22   23   24   25   26   27   28   29   30   31   32   33   34   35
    "t1_strong": (0.9, 2.0, 3.4, 5.0, 5.9, 7.0, 7.6, 7.8, 7.7, 7.8, 8.3, 6.6, 6.4, 5.6, 5.0, 4.0, 3.4, 2.6, 1.5),
    "t1_mid":    (1.0, 2.4, 3.9, 5.2, 6.9, 7.3, 7.6, 7.5, 7.7, 7.3, 6.8, 6.4, 5.7, 4.9, 3.9, 3.1, 2.6, 2.4, 2.0),
    "t1_weak":   (1.5, 3.4, 5.0, 6.7, 8.1, 8.3, 8.0, 7.6, 7.3, 6.9, 6.2, 5.7, 4.8, 4.3, 3.5, 2.5, 2.0, 1.7, 1.5),
    "t2":        (1.6, 3.5, 5.3, 7.0, 8.7, 9.3, 8.8, 8.1, 7.5, 6.9, 6.1, 5.3, 4.7, 4.0, 3.4, 2.5, 1.9, 1.4, 1.1),
    "t3plus":    (1.8, 3.8, 5.6, 7.6, 9.1, 9.1, 8.5, 7.8, 7.3, 6.6, 6.1, 5.3, 4.5, 3.8, 3.3, 2.4, 1.8, 1.4, 1.1),
}
# 1부 리그 강도 구간 경계(그 리그 1부 OVR 범위 하한 기준): 75 이상 강, 55 이상 중, 미만 약.
SEED_AGE_EQ_T1_STRONG_LO = 75
SEED_AGE_EQ_T1_MID_LO = 55
_SEED_AGE_EQ_AGES = tuple(range(SEED_AGE_EQ_MIN_AGE,
                                SEED_AGE_EQ_MIN_AGE + len(SEED_AGE_EQ_TABLE["t2"])))
for _k, _v in SEED_AGE_EQ_TABLE.items():
    assert len(_v) == len(_SEED_AGE_EQ_AGES), _k


def seed_age_eq_bucket(tier: int, league_lo: float) -> str:
    """월드 생성용 시작 나이 표의 행 이름. league_lo는 그 리그 1부의
    OVR 범위 하한(get_ovr_range(...)[0])이며 1부에서만 쓴다."""
    if tier >= 3:
        return "t3plus"
    if tier == 2:
        return "t2"
    if league_lo >= SEED_AGE_EQ_T1_STRONG_LO:
        return "t1_strong"
    if league_lo >= SEED_AGE_EQ_T1_MID_LO:
        return "t1_mid"
    return "t1_weak"


def roll_seed_age(bucket: str) -> int:
    """평형 분포 표에서 시작 나이 하나를 뽑는다(난수 1회 소비 —
    triangular와 같은 횟수지만 값이 달라 월드는 통째로 달라진다)."""
    return random.choices(_SEED_AGE_EQ_AGES, weights=SEED_AGE_EQ_TABLE[bucket])[0]


def roll_age_ovr_fraction(age: int) -> float:
    """이 나이의 선수가 잠재치(target) 대비 실제로 발현할 비율을 굴린다.
    26세 이상이면 스케일 없이 1.0(기존 동작과 동일). 1% 확률로 조숙형
    표를 쓰고, 표에서 나온 값에도 약간의 랜덤 오차(±2%p)를 얹어 같은
    나이라도 개인차가 자연스럽게 생기게 한다."""
    if age >= AGE_OVR_FRACTION_MATURE_AGE:
        return 1.0
    table = (AGE_OVR_FRACTION_ELITE if random.random() < AGE_OVR_ELITE_CHANCE
             else AGE_OVR_FRACTION)
    base = table.get(age)
    if base is None:
        # 16 미만(비정상 데이터 방어) 또는 표에 없는 나이는 가장 가까운
        # 정의된 값으로 클램프.
        nearest = min(table.keys(), key=lambda a: abs(a - age)) if age < 16 else 25
        base = table.get(nearest, table[25])
    return max(0.5, min(1.0, base + random.uniform(-0.02, 0.02)))


# ── 리그 부유도(연봉 수준) 오버라이드 ───────────────────────
# FIFA 등급(국대 실력)과 별개로, 리그가 부유한 나라는 연봉이 높음.
# 예: 사우디는 국대 C급이지만 오일머니로 리그 연봉은 S급.
# 여기 없는 나라는 FIFA 등급을 그대로 부유도로 사용.
# ══════════════════════════════════════════════════════════════
# 대륙별 OVR 보정치 — 같은 리그 등급이라도 대륙에 따라 실제 선수 수준 차이
#   유럽 기준 설계이므로 유럽 +1, 나머지는 하향
#   SS는 이미 상한(100)에 근접하므로 보정 적용 시 min(100) 처리
CONTINENT_OVR_BONUS = {
    "유럽":       +1,
    "남미":        0,
    "북미":       -2,
    "북중미":     -2,
    "아시아":     -3,
    "아프리카":   -4,
    "오세아니아": -3,
}

# [2026-07 신설, 신민용 설계+확정: "국가 명성이 아니라 국적에 따른 시장
# 접근성(market accessibility)"] 직접 지원 확률에 쓰는 "출신 대륙 →
# 목적 대륙" 이적 난이도 보정. 나라 단위(COUNTRY_TRANSFER)로 하나하나
# 만들면 관리가 힘들고 확장성도 떨어지므로, 이미 있는 대륙 구분
# (countries.continent / COUNTRY_CONTINENT)을 그대로 재사용해 "축구권"
# 단위로 묶는다 — 한국/일본/중국은 비슷하게, 브라질/아르헨티나도 하나로
# 관리된다.
# 같은 대륙 내 이동은 기본적으로 수월(SAME_CONTINENT_TRANSFER_BONUS).
# 대륙이 다르면 기본적으로 페널티(DEFAULT_CROSS_CONTINENT_PENALTY)를
# 주되, 실제 축구 이적 시장에서 이미 잘 뚫린 전통적 루트(남미→유럽,
# 아프리카→유럽 등 언어·과거 식민 연고 기반 스카우트망)는 페널티를
# 완화하거나 소폭 보너스를 준다. 반대로 아시아→유럽처럼 실제로 드문
# 루트는 기본 페널티보다 더 크게 준다.
SAME_CONTINENT_TRANSFER_BONUS = 4
DEFAULT_CROSS_CONTINENT_PENALTY = -6
TRANSFER_REGION_MOD = {
    ("남미", "유럽"):      +3,   # 브라질/아르헨티나 -> 포르투갈/스페인 등 전통 루트
    ("유럽", "남미"):      -9,   # 반대 방향은 훨씬 드묾
    ("아프리카", "유럽"):  -2,   # 프랑스/벨기에 등으로 이어지는 루트(과거 식민 연고)
    ("유럽", "아프리카"): -10,
    ("아시아", "유럽"):    -9,   # 한국/일본 -> 5대리그는 실제로 매우 드묾
    ("아시아", "남미"):   -10,
    ("북중미", "유럽"):    -7,
    ("오세아니아", "유럽"): -8,
}


def transfer_region_mod(my_continent: str, target_continent: str) -> float:
    """출신 대륙에서 목적 대륙으로 이적할 때의 시장 접근성 보정치."""
    if not my_continent or not target_continent:
        return 0.0
    if my_continent == target_continent:
        return SAME_CONTINENT_TRANSFER_BONUS
    return TRANSFER_REGION_MOD.get((my_continent, target_continent), DEFAULT_CROSS_CONTINENT_PENALTY)


# [신규] 나라별 OVR 미세조정 — 같은 등급(A 등) 안에서도 실제로는 재정·용병
#   수준 차이가 뚜렷한 나라들을 대륙 보정과 별개로 한 번 더 조정한다.
#   (신민용 요청: 오일머니/북미 자본 유입 리그는 위로, 한·일은 상대적으로
#    아래로 — A등급 안에서의 상/중/하위 구분을 대륙보정만으로는 다 못 잡음)
# [2026-07 전면 재설계, 신민용 실측 순위표(50개 리그) 기준] 등급(SS/S/A/B) 안에서도
# 실측 순위 상 세부 서열이 뚜렷하므로, 그 순서를 그대로 반영해 조정치를 다시 잡았다.
# A급 목표 순서(실측 7~15,17~20,23,28위): 포르투갈>네덜란드>벨기에>아르헨티나=터키
#   >사우디=미국>멕시코>일본=스위스>덴마크=오스트리아>스코틀랜드=체코
# B급 최상위 목표 순서(실측 16~30위 중 B급 편입국): 대한민국(24위, 아시아 페널티
#   보정 위해 가장 크게 +) > 폴란드=그리스=노르웨이(25~27위) > 크로아티아(30위)
#   =세르비아=우크라이나(36~37위, 신민용 지정에 따라 최상위권 유지)
COUNTRY_OVR_ADJ = {
    # [2026-09 재조정, 신민용 확정: "브라질 리그를 포르투갈 정도로 내려서
    # A급 최상으로, OVR도 지금보다 좀 내리고"] 브라질이 COUNTRY_LEAGUE_
    # GRADE에서 S급 → A급으로 내려간 것과 짝을 맞춘다 — 옛 -1(S등급
    # 내부에서 다른 S국가보다 살짝 낮춤 목적)은 등급 자체가 A로 내려간
    # 지금은 의미가 없다. 바로 아래 "A급 내부 서열" 포르투갈 항목(+7,
    # "A급 상한에 걸치게" 즉 A급 최상위로 의도적으로 설계된 값)과 정확히
    # 같은 값을 줘서 "포르투갈 정도"라는 요청을 그대로 반영 — 같은
    # +7이라도 대륙보정이 다르므로(포르투갈 유럽 +1, 브라질 남미 0)
    # 브라질이 자동으로 포르투갈보다 살짝 낮게 나온다(둘 다 A급 상한
    # 100 클램프 근처에 걸치므로 실질 차이는 미미).
    "브라질": +7,
    # ── A급 내부 서열 (2026-07 재조정, 신민용 목표표 기준 실측 역산) ──
    # [2026-07] 신민용이 새 목표표(SS~B급, 국가별 상/중/하 스쿼드 평균)를
    # 제시 — 실측 대비 A급 전체가 목표보다 낮고(+2.6~+3.8 부족),
    # B급 상위 클러스터가 목표보다 높아서(-3.9~-5.6 초과) 있었던 "A급
    # 하위권과 B급 상위권이 뒤섞이는" 문제를 이번에 함께 정리한다.
    "포르투갈":   +7,   # [2026-07 미세조정] A급 상한(94+대륙+조정치)이 100에서
                         # 클램프되므로, 포르투갈은 상한에 걸치게 두고 네덜란드·
                         # 벨기에는 그 아래로 내려서(-1) 실질적 차이를 만든다
                         # (조정치를 단순히 더 올려봐야 클램프에 막혀 무의미했음)
    "네덜란드":   +4,
    "벨기에":     +4,
    "아르헨티나": +3,   # [2026-07 미세조정] 국대는 세계 최강이지만 리그 자체
                         # 수준은 예전보다 내려왔다는 지적 반영(+4→+3)
    "튀르키예":   +3,
    # [2026-09 확인, 신민용 확정 — 사우디 빅4 재조정] 초기 생성(database.py
    # _generate_team_players)의 실제 OVR 상한은 COUNTRY_LEAGUE_OVR_OVERRIDE
    # (아래 참고, 이번에 68~79로 낮춤)가 이미 대체해버려서 이 값과는
    # 무관해졌지만, ai_lifecycle.py(은퇴자 교체·성장 상한 등 4곳)는 이
    # 값을 COUNTRY_LEAGUE_OVR_OVERRIDE와 별개로 "성장 가능 상한"에 그대로
    # 더 얹어 쓰고 있어(team_cap = override상한 + 대륙보정+국가조정 + 3)
    # 아직 살아있는 값이다 — 빅4 전용 보정은 database.py의
    # GLOBAL_PRESTIGE_STAR_CFG["사우디아라비아"]로 새로 옮겼지만, 이 값
    # 자체는 ai_lifecycle의 저 4곳까지 전부 다시 실측하기 전까지는 그대로
    # 둔다(건드리면 초기 생성과 무관한 별도 시스템까지 검증 없이 흔들리게
    # 됨 — 범위를 좁게 유지).
    "사우디아라비아": +6,
    "미국":       +2,   # MLS 인프라+스타 영입(메시 등) 확대 — [2026-12-16 신민용 확정] +5 → +2 (MLS 1부 성장 상한 97 → 91)
    "멕시코":     +3,
    "일본":       +1,   # J리그
    "스위스":     -2,
    "덴마크":     -2,
    "오스트리아": -3,
    "스코틀랜드": -4,
    "체코":       -3,   # A급 최하단

    # ── B급 클러스터 (2026-07 재조정) ───────────────────────────
    # 실측상 목표(77~78 부근)보다 크게 높았던 상위 클러스터를 전부 하향.
    # [2026-07 재재조정] 신민용 지적: "한국을 B급 최상위(크로아티아 다음)로
    # 둔 건 리그 실력만 놓고 보면 다소 후한 평가 — 우루과이/콜롬비아/
    # 에콰도르/세르비아 1부가 K리그보다 우위라는 시각이 많다" — 한국을
    # 소폭 내리고 남미·세르비아 클러스터를 그만큼 올려 서열을 바꾼다.
    "대한민국":   1.5,   # (+2 → +1.5, 세르비아·우루과이 등보다 아래, 폴란드·
                          # 스웨덴·노르웨이보다는 위 유지)
    # [2026-10 재조정, 신민용 확정 — 리그 시작 순위 1차] 폴란드·노르웨이·크로아티아·콜롬비아
    # ·우루과이·에콰도르 1부를 41~48위 → 32~40위로 소폭 상향(B등급 유지, 리그 간 격차 유지).
    # 실제 보정치는 round(대륙보정+이 값)이라 ±0.5 단위는 효과가 없다(예: 남미 0 + -0.5 →
    # round = 0) — 전부 정수로 한 칸씩 올린다. 실측(새 월드 2시드): 크로아티아·폴란드·
    # 에콰도르·노르웨이·콜롬비아·우루과이 모두 32~42위 안(시드 편차 ±3), K리그1 30~35위.
    "폴란드":     -1,    # [2026-12-18] 0 → −1: 1부 범위를 COUNTRY_LEAGUE_OVR_OVERRIDE에 직접 등록(대륙 +1 상쇄)
    "그리스":     -1,    # [2026-12-18] 위와 같은 이유
    "노르웨이":   -1,    # [2026-12-18] 0 → −1: 1부 범위를 COUNTRY_LEAGUE_OVR_OVERRIDE에 직접 등록(대륙 +1 상쇄)
    "스웨덴":     -1,    # [2026-12-18] 위와 같은 이유
    "세르비아":   -1.5,  # (-2 → -1.5)
    "우크라이나": -2,
    "크로아티아": -1,    # [2026-12-18] 0 → −1: 1부 범위를 COUNTRY_LEAGUE_OVR_OVERRIDE에 직접 등록(대륙 +1 상쇄)
    "우루과이":   +1,    # (-0.5 → +1)
    "콜롬비아":   +1,    # (-0.5 → +1)
    "에콰도르":   +1,    # (-0.5 → +1)
    "러시아":     -2,
    "아랍에미리트": -1,
    "중국":       -1,

    # ── C급 미세조정 (2026-07) ──────────────────────────────────
    "이란":       +2,   # [신민용 지적] 페르시안걸프프로리그 — 태국·베트남보다
                         # 확실히 위 수준인데 저평가돼 있었음
    "우즈베키스탄": +1,  # 최근 AFC 대항전 성적 상승 추세 반영
}

# 대륙별 연봉 배율 — 같은 등급이라도 리그 재정 차이 반영
#   브라질: 실력은 S급이지만 리그 재정 약해 연봉 낮음
#   아시아: K/J리그 수준 (2~4억)
#   아프리카: 극히 낮음 (1~3천만)
CONTINENT_SALARY_MULT = {
    "유럽":       1.00,
    "남미":       0.25,
    "북미":       0.85,
    "북중미":     0.85,
    "아시아":     0.45,
    "아프리카":   0.10,
    "오세아니아": 0.30,
}

# [2026-07 버그 수정] CONTINENT_SALARY_MULT는 정의만 돼 있고 실제로 어디서도
# 쓰이지 않고 있었다(game_engine._calc_salary는 COUNTRY_SALARY_MULT에 없는
# 나라는 그냥 cont_mult=1.0, 즉 "유럽과 동일 재정"으로 취급했다). 그 결과
# COUNTRY_SALARY_MULT에 개별 지정이 없는 나라(전 세계 211개국 중 다수 —
# 특히 COUNTRY_LEAGUE_GRADE에도 없어 국대 등급으로 대체되는 나라들)는
# 실제로는 유럽/아시아/아프리카 등 어느 대륙이든 상관없이 똑같은 연봉
# 곡선을 썼다 — 신민용이 지적한 "일부 지역은 단순 등급으로만 처리됨"이
# 정확히 이 문제다. get_country_salary_mult()가 그 의도된 폴백(대륙별
# 배율)을 실제로 연결해준다: 1) 나라별 지정값이 있으면 그걸 최우선 사용,
# 2) 없으면 그 나라가 속한 대륙의 CONTINENT_SALARY_MULT를 사용,
# 3) 대륙 정보조차 없으면(이론상 없어야 정상) 최종 안전망으로 1.0.
COUNTRY_CONTINENT = {}

def _register_country_continents():
    """COUNTRY_DATA(국가,국기,대륙,언어,fifa_rank)에서 국가→대륙 맵을 만든다.
    지연 임포트 — constants.py는 원래 다른 모듈에 의존하지 않는 순수 데이터
    파일이라, 맨 위에서 바로 import하는 대신 이 함수가 처음 필요할 때만
    한 번 채운다(순환 임포트 걱정 없이 기존 구조를 그대로 유지)."""
    if COUNTRY_CONTINENT:
        return
    from data.countries import COUNTRY_DATA
    for name, _flag, continent, _lang, _rank in COUNTRY_DATA:
        COUNTRY_CONTINENT[name] = continent


def get_country_continent(country: str) -> str:
    """[2026-07 신설] 나라 이름 -> 대륙. transfer_region_mod()에 쓰기 위한
    공개 조회 헬퍼(기존 COUNTRY_CONTINENT는 지연 초기화라 직접 참조하면
    빈 dict를 볼 수 있어, 항상 이 함수를 통해 조회한다)."""
    _register_country_continents()
    return COUNTRY_CONTINENT.get(country, "")


def get_country_ovr_bonus(country: str, grade: str = None, continent: str = None) -> float:
    """나라 이름(+ 국대/리그 등급, 대륙) -> 최종 OVR 보정치(대륙 보정 +
    국가별 미세조정치 합산, SS등급은 초과 방지로 0 이하로 클램프).

    [2026-07 버그수정, 신민용 리포트: "월드컵/네이션스컵 기록이 없다"]
    intl_engine.py의 실제 호출부(_nat_team_ovr, 국가대표 발탁 판정)는
    이 함수를 (country, grade, continent) 3개 인자로 부르고 있었는데,
    바로 아래 docstring에 적혀 있던 "호환용 복구" 버전은 country 인자
    하나만 받도록 되어 있어서 — 부를 때마다
    'get_country_ovr_bonus() takes 1 positional argument but 3 were given'
    로 즉시 TypeError가 났다. 이 예외가 _qualify_world() 안에서 그대로
    터지면서 월드컵/대륙컵 생성 자체가 중간에 멈춰, 그 대회가 아예
    생성되지 않아 "역대 기록"에도 나타나지 않았던 것이다.
    ai_lifecycle.py/database.py에 있는 동일 공식(대륙보정+국가보정,
    SS등급은 0 이하로 클램프)과 맞춰 세 인자를 받도록 복구하고, 그
    두 파일에서 이미 한 번 잡았던 버그(COUNTRY_OVR_ADJ의 소수점 값이
    그대로 새어나가 다른 곳에서 random.randint에 float로 들어가 터짐)를
    여기서도 반복하지 않도록 round()로 정수화한다. continent를 안 넘기면
    국가명으로 직접 조회한다(과거 시그니처로 불러도 죽지 않게)."""
    if continent is None:
        continent = get_country_continent(country)
    bonus = round(CONTINENT_OVR_BONUS.get(continent, 0) + COUNTRY_OVR_ADJ.get(country, 0))
    if grade == "SS":
        bonus = min(bonus, 0)
    return bonus

_CONTINENT_MULT_MIN = {}   # 대륙별 "실제 지정된 국가들 중 최솟값" 캐시

def _register_continent_mult_min():
    """대륙별로 COUNTRY_SALARY_MULT에 개별 지정된 나라들의 최솟값을 미리
    계산해 캐시한다. [2026-07 버그수정, 신민용 지적: "슬로베니아가 스위스보다
    연봉이 높게 나옴"] CONTINENT_SALARY_MULT(유럽=1.00)로 그냥 폴백하면 —
    이 1.00은 잉글랜드(SS급) 기준값이라 — 개별 지정이 아예 없는 나라가
    실측 기반으로 낮게 잡힌 나라들(스위스 0.10, 오스트리아 0.08 등)보다
    오히려 더 유리해지는 역전이 발생했다. 대륙 평균이 아니라 그 대륙에서
    "가장 박한" 실측값을 미지정국의 기본값으로 쓰는 게 안전하다(별도
    지정이 없다는 건 데이터가 없다는 뜻이지, 부유하다는 뜻이 아니므로)."""
    if _CONTINENT_MULT_MIN:
        return
    _register_country_continents()
    for country, mult in COUNTRY_SALARY_MULT.items():
        continent = COUNTRY_CONTINENT.get(country)
        if continent is None:
            continue
        cur = _CONTINENT_MULT_MIN.get(continent)
        if cur is None or mult < cur:
            _CONTINENT_MULT_MIN[continent] = mult

def get_country_salary_mult(country: str) -> float:
    """나라별 연봉 배율 조회 — COUNTRY_SALARY_MULT(나라별 개별 지정) 우선,
    없으면 그 나라가 속한 대륙에서 실측 지정된 나라들 중 최솟값으로 폴백
    (CONTINENT_SALARY_MULT 대륙 평균 폴백은 미지정국을 과대평가하는 버그가
    있어 폐기 — 위 _register_continent_mult_min() 참고). 그마저 없으면
    CONTINENT_SALARY_MULT, 최종 안전망 1.0."""
    if country in COUNTRY_SALARY_MULT:
        return COUNTRY_SALARY_MULT[country]
    _register_continent_mult_min()
    _register_country_continents()
    continent = COUNTRY_CONTINENT.get(country)
    if continent in _CONTINENT_MULT_MIN:
        return _CONTINENT_MULT_MIN[continent]
    return CONTINENT_SALARY_MULT.get(continent, 1.0)

# ══════════════════════════════════════════════════════════════
# 리그 등급 (국대 FIFA 랭크와 완전 분리)
# countries.grade = 국대 강도 (월드컵 예선/대진 기준)
# COUNTRY_LEAGUE_GRADE = 클럽 리그 수준 (OVR 생성·연봉·오퍼 기준)
# ══════════════════════════════════════════════════════════════
COUNTRY_LEAGUE_GRADE = {
    # SS급 — EPL. 세계 자본의 정점, 연봉·선수 수준 모두 단독 최상위
    "잉글랜드": "SS",

    # S급 — 유럽 빅4
    # [2026-09 재조정, 신민용 확정: "브라질 리그를 포르투갈 정도로
    # 내려서 A급 최상으로 만드는 게 맞는듯"] 실제 발롱도르 최근 결과
    # (2024년 최종 30인 — 1위 로드리부터 공동 29위까지 전원 유럽 5대
    # 리그 소속, 브라질 리그 소속은 단 한 명도 없음)를 보면 브라질
    # 리그가 유럽 빅4와 같은 S급(자동 후보 자격)으로 묶여 있는 건 실측과
    # 어긋난다 — 아래 A급으로 내리고, A급 안에서는 최상위(포르투갈과
    # 동급)로 배치한다(OVR 재조정은 COUNTRY_LEAGUE_OVR_OVERRIDE/
    # COUNTRY_OVR_ADJ의 "브라질" 항목 참고 — 포르투갈과 동일 값으로
    # 맞춰 "포르투갈 정도로 내린" 의도를 그대로 반영). 발롱도르 게이트
    # (BALLON_DOR_GRADES=SS/S만 자동 통과)에도 그대로 반영돼, 이제
    # 브라질 리그 선수는 포르투갈 리그 선수와 마찬가지로 국제무대 증명
    # (월드컵/대륙컵/CL급 우승)이 있어야 발롱도르 후보가 된다.
    "프랑스": "S", "스페인": "S", "독일": "S", "이탈리아": "S",

    # A급 — 대륙별 최상위 메이저
    "아르헨티나": "A", "네덜란드": "A", "포르투갈": "A", "벨기에": "A",
    "브라질": "A",
    "멕시코": "A", "미국": "A", "일본": "A",
    # [2026-07 재조정, 신민용 지적] 호주 A리그는 Opta Power Rankings 등
    # 실측 순위표에서 세계 상위 15개 리그 안에 들지 못한다 — 네덜란드·
    # 포르투갈·멕시코·아르헨티나 같은 진짜 A급과는 격차가 크고, 강한
    # 샐러리캡 제도 때문에 재정 규모도 뚜렷이 작다. B급으로 하향.
    "사우디아라비아": "A", "튀르키예": "A",
    # [2026-07 재조정, 신민용 실측 순위표 기준] 대한민국은 A급 국가들
    # (포르투갈~멕시코, 7~15위권)과 순위가 크게 떨어져 있고(30위),
    # 오히려 현재 B급 국가들(스코틀랜드/노르웨이/크로아티아/스웨덴/
    # 그리스/세르비아/우크라이나, 16~29위) 사이에 낀다 — B급으로 하향.
    # 반대로 스위스/덴마크/오스트리아/스코틀랜드/체코(17~20,23,28위)는
    # 실측 순위표상 A급 최하위권(7~15위)과 거의 붙어있어 A급으로 상향한다.
    "스위스": "A", "덴마크": "A", "오스트리아": "A", "스코틀랜드": "A", "체코": "A",

    # B급 — 견고한 중상위 / 유망주 수출형
    "모로코": "B", "콜롬비아": "B", "크로아티아": "B", "우루과이": "B",
    "노르웨이": "B",
    "이집트": "B", "에콰도르": "B", "우크라이나": "B", "러시아": "B",
    "스웨덴": "B", "그리스": "B",
    # [2026-08 재조정, 신민용 확정: "이번 파워랭킹 밸런스 조정에 맞춰
    # 남아공을 B로 승격" — GLOBAL_PRESTIGE_STAR_CFG로 마멜로디 선다운즈
    # 목표 OVR(81~82)을 이미 맞춰둔 상태라, 등급 자체도 그에 맞게 올린다]
    "남아프리카공화국": "B",
    "호주": "B",
    # [2026-07 재조정, 신민용 실측 순위표 기준] 대한민국/세르비아/폴란드를
    # B급 최상위권으로 편입 (크로아티아/노르웨이/스웨덴/우크라이나와 함께).
    # 등급(품질) 기준으로만 조정 — 연봉은 COUNTRY_SALARY_MULT에서 그대로
    # 실측 목표치를 유지하도록 별도 재계산했다(등급 base가 바뀌므로).
    "대한민국": "B", "세르비아": "B", "폴란드": "B",
    # [2026-10 신설, 신민용 확정] 군데스리가(가상 국가 "군대")는 B등급 —
    # 로스터 범위 23~26명(K리그와 동일)을 맞추기 위한 등록이다. 등급을 보고
    # 돌아가는 다른 로직(연봉/오퍼/파워랭킹 등)에서 군대를 빼는 건 등급이
    # 아니라 military_service.is_military_* 판정이 담당한다(등급을 지워도
    # get_country_league_grade가 국대 등급 F로 폴백할 뿐 격리가 안 됨).
    "군대": "B",
    # [2026-08 신설, 신민용 요청: "캐나다도 평균 OVR 82쯤으로, 등급도 B로"]
    # 포지 FC(캐나다 프리미어리그, 레벨3 명문)를 GLOBAL_PRESTIGE_STAR_CFG
    # (database.py)와 함께 처리.
    "캐나다": "B",
    # [2026-07 재조정, 신민용 지적] 나이지리아는 국가대표(해외파 위주)는
    # 강하지만, 국내리그(NPFL) 자체는 재정·인프라·관중동원 모두 취약해
    # 실제로는 이보다 약한 리그로 알려져 있다 — B급은 "국대 명성"이
    # 잘못 반영된 사례로 보여 C급으로 하향.

    # C급 — 대륙별 프로 안착 및 복병급
    "세네갈": "C", "이란": "C", "알제리": "C", "코트디부아르": "C",
    "파라과이": "C", "헝가리": "C", "카메룬": "C",
    "나이지리아": "C",
    "베네수엘라": "C", "칠레": "C", "페루": "C", "코스타리카": "C", "루마니아": "C",
    # [2026-08 재조정, 신민용 확정: "튀니지도 B로 승격, 1부 리그 OVR
    # 83대로" — 에스페랑스 드 튀니스는 CAF 챔피언스리그 최다 우승팀 중
    # 하나로 이집트·모로코와 비슷한 대우가 맞다고 판단, GLOBAL_PRESTIGE_
    # STAR_CFG(database.py)에도 같이 등록한다]
    "튀니지": "B",
    "우즈베키스탄": "C",
    # [2026-08 재조정, 신민용 확정: "OVR 67~74인데 A급은 너무 높다 —
    # 리그 실력은 C급인데 돈은 A급인 구조를 B로 표현하는 게 낫다"]
    "카타르": "B",
    "이라크": "C", "가나": "C",

    # D급 — 변방 프로 리그
    # [2026-07 밸런스 수정, 실측 데이터] 파나마는 ERI SalaryExpert 실측
    # 평균 연봉이 약 B/.19,412(≈1:1 달러 페그, 한화 약 2,500만원)로 나와서
    # 기존 D급 취급(396만원)보다 훨씬 높다 — 태국/베트남과 같은 패턴으로 C급 상향.
    "웨일스": "D", "파나마": "C", "콩고 민주 공화국": "D",
    # [2026-08 재조정, 신민용 확정: "연봉이 D치고 너무 높다(1094만~2846만,
    # C급 수준)"] 슬로바키아 D→C.
    "슬로바키아": "C", "말리": "D", "부르키나 파소": "D", "카보베르데": "D",
    "보스니아 헤르체고비나": "D", "온두라스": "D", "요르단": "D",
    # [2026-08 재조정, 신민용 확정: "OVR 65~70에 B는 과함, 카타르(B)와
    # 경제력 격차도 너무 크다"] UAE B→C.
    "아랍에미리트": "C", "북마케도니아": "D", "북아일랜드": "D", "자메이카": "D",
    # [2026-07 밸런스 수정, 실측 데이터] 조지아 — Sporting Intelligence 2018
    # 집계 기준 리그 평균 연봉 €13,403(약 2,000만원)로, 기존 D급 취급(466만원)
    # 보다 확실히 높다. C급으로 상향.
    "조지아": "C",
    # [2026-07 밸런스 수정, 실측 데이터] 핀란드/아이슬란드/이스라엘은 국대
    # 성적은 약하지만(D급 국대 등급) 선진 경제국 리그라 실제 연봉은 진짜
    # 변방 D급 나라들과 다르다. 핀란드 베이까우스리가 실측 평균 연봉은
    # 2~3만유로(위키피디아/footystats.org 확인, 한화 약 3,600만~4,500만원)로
    # 태국 등 아세안 C급 리그와 비슷한 수준 — 태국처럼 C급으로 상향한다.
    "아이슬란드": "C", "핀란드": "C", "이스라엘": "C",
    "볼리비아": "D", "코소보": "D", "오만": "D", "몬테네그로": "D", "기니": "D",
    "뉴질랜드": "D", "시리아": "D", "가봉": "D",
    # [2026-08 재조정, 신민용 확정] 불가리아도 슬로바키아와 동일 사유(연봉이
    # D치고 확실히 C급)로 D→C.
    "불가리아": "C", "앙골라": "D",
    "우간다": "D", "잠비아": "D", "바레인": "D",
    # [2026-08 재조정, 신민용+GPT 검토 확정] 중국 — "CSL 한때의 초고액
    # 외국인 영입"이 B급 근거였는데, 2021년 광저우 에버그란데 재정 파탄
    # 이후 리그 전체가 크게 위축됐다(2024년 광저우 해체, 대부분 외국인
    # 스타 이탈). 지금 시점 기준으로는 B급 근거가 더 이상 유효하지 않아
    # C급으로 하향(72~82 → 63~73).
    "중국": "C",
    # [2026-07 밸런스 수정, 신민용 지적] 태국/베트남/말레이시아/인도네시아는
    # 실제로 기업 스폰서·외국인 스타 영입이 있는 정식 프로리그(특히 타이
    # 리그 1은 아시아 내에서도 나름 자리잡은 리그)인데, 그동안 다른 변방
    # D급 국가(오만/코소보 등 사실상 세미프로)와 똑같이 취급돼 연봉이
    # 거의 0에 수렴했다 — "K3보다 태국리그가 돈을 더 번다"는 실제 축구
    # 이적시장 통념과 정반대로, 게임 안에서는 태국 1부가 한국 K3(3부)보다도
    # 한참 낮게 나오고 있었다. 팀 실력 등급(COUNTRY_LEAGUE_GRADE)을 C로
    # 한 단계 올려 더 큰 base 구간을 쓰게 하고, 아래 COUNTRY_SALARY_MULT로
    # 세부 조정한다(팀 OVR 생성도 이 등급을 같이 쓰므로, 연봉만 오르는 게
    # 아니라 선수단 수준도 D급보다 약간 올라간다 — 실제로도 이 네 나라
    # 리그가 주변 D급 변방국보다 스쿼드 수준이 나은 편이라 자연스럽다).
    "태국": "C", "베트남": "C", "말레이시아": "C", "인도네시아": "C",
    # [2026-07 밸런스 수정, 실측 데이터] 키프로스는 국대는 약하지만(D급) 실제
    # 리그 재정은 놀랍도록 좋다 — 부동산/해운 자금이 유입돼 파포스FC 팀 연봉
    # 총액이 €970만(선수당 평균 €42만)에 달하고, 신규 이적생에게 €25~50만도
    # 흔하다(financialmirror.com 확인). 룩셈부르크도 세계 최고 수준 GDP를
    # 반영해 일반 임금 수준 자체가 높다(ERI SalaryExpert 평균 €5.5만 확인).
    # 둘 다 태국/핀란드와 같은 패턴 — C급으로 상향.
    # [2026-07 밸런스 수정, 실측 데이터] 벨라루스/아제르바이잔 — 같은
    # Sporting Intelligence 2018 집계에서 벨라루스 리그 평균 €31,589(약
    # 4,700만원), 아제르바이잔은 €52,638(약 7,900만원 — 국영기업 자금이
    # 들어간 소수 빅클럽이 평균을 끌어올림, 카라바흐 등)로 예상보다 훨씬
    # 높다. 둘 다 C급으로 상향.
    "벨라루스": "C", "과테말라": "D", "룩셈부르크": "C",
    "엘살바도르": "D", "키프로스": "C", "아제르바이잔": "C",

    # [2026-10 신설, 신민용 확정: "리그 등급은 절대 바뀌면 안 된다"] 국대
    # 서열 재배열(data/countries.py)로 아래 세 나라는 국대 등급이 내려갔다
    # (아이티 D→E, 수리남·예멘 E→F). 여기 등록이 없으면 리그 등급이 국대 등급 fallback을 따라
    # 같이 내려가므로(get_country_league_grade), 재배열 직전 리그 등급을
    # 그대로 명시해 고정한다(미등록 114개국 중 리그 등급이 바뀌는 건 이
    # 셋뿐 — 전수 대조로 확인).
    "아이티": "D", "수리남": "E", "예멘": "E",

    # E급 이하는 기본값(countries.grade)으로 충분 — 별도 지정 없음
}

# ── 리그 등급 조회 헬퍼 ──────────────────────────────────────
# [2026-08 신설, grade resolution 단일화] 예전엔 COUNTRY_LEAGUE_GRADE에 없는
# 국가(211개국 중 미등록 다수)를 처리하는 코드 경로마다 서로 다른 fallback을
# 썼다 — 초기 시딩(database.py)은 국대 등급, ai_lifecycle.py의 성장/노화는
# "F", 은퇴자 교체는 "D", 이적시장 대상팀은 "C", 이적시장 랭킹은 fallback
# 자체가 없어 None. 같은 미등록 국가가 시즌 처리 단계마다 완전히 다른 리그
# 수준으로 취급되는 구조적 버그였다. 이제 모든 경로가 get_country_league_grade()
# 하나만 쓴다 — fallback도 "국대 등급"으로 통일(자국 리그 데이터가 없는
# 나라는 국대 실력을 최선의 추정치로 삼되, 사우디처럼 리그와 국대 수준이
# 체계적으로 다르다고 판단되면 COUNTRY_LEAGUE_GRADE에 명시 등록해서
# 이 fallback을 덮어쓰면 된다 — fallback은 어디까지나 데이터 없는 국가를
# 위한 임시 추정치이지 영구적 원칙이 아니다).
_COUNTRY_FIFA_RANK: dict = {}


def _register_country_fifa_ranks():
    """COUNTRY_DATA(국가,국기,대륙,언어,fifa_rank)에서 국가→fifa_rank 맵을 만든다.
    지연 임포트로 순환 임포트를 피한다(_register_country_continents와 동일 패턴)."""
    if _COUNTRY_FIFA_RANK:
        return
    from data.countries import COUNTRY_DATA
    for name, _flag, _cont, _lang, rank in COUNTRY_DATA:
        _COUNTRY_FIFA_RANK[name] = rank


def _grade_from_rank(rank: int) -> str:
    """fifa_rank -> 국대 등급. database.py._grade_from_rank와 동일 산식
    (그쪽은 이 함수를 그대로 import해서 쓰도록 통일 — 산식 이원화 방지).
    [2026-10 재조정, 신민용 확정] data/countries.py 국대 서열 재배열과 짝 —
    S 9 / A 14 / B 26 / C 31 / D 37 / E 41개국, 나머지 F 53개국(예전 경계
    10/25/50/80/120/160). database._grade_from_rank도 같은 값으로 맞춘다."""
    if rank <= 9: return "S"
    if rank <= 23: return "A"
    if rank <= 49: return "B"
    if rank <= 80: return "C"
    if rank <= 117: return "D"
    if rank <= 158: return "E"
    return "F"


# [2026-10 신설, 신민용 확정] 국대 등급 명시 지정표 — 순위 경계(1~9위=S …)
# 대신 등급별로 나라 이름을 직접 적는다. 여기 적힌 나라는 fifa_rank와
# 무관하게 이 등급을 쓰고, 안 적힌 나라만 예전처럼 _grade_from_rank(fifa_rank)
# 로 정한다. 등급이 주는 효과(본선 진출·국대 전력·감독 레벨·국적 배출 등)는
# 그대로 — 바뀌는 건 "어느 나라가 어느 등급이냐"뿐이다.
# 한 나라를 두 등급에 적으면 import 시점에 바로 에러가 난다.
NATIONAL_TEAM_GRADE_TABLE: dict = {
    "S": ["네덜란드", "독일", "스페인", "잉글랜드", "프랑스"],
    "A": ["벨기에", "포르투갈", "덴마크", "스위스", "이탈리아", "크로아티아"],
    "B": ["오스트리아", "튀르키예", "체코", "그리스", "노르웨이", "러시아", "세르비아",
          "스웨덴", "스코틀랜드", "슬로바키아", "우크라이나", "웨일스", "폴란드",
          "헝가리"],
    "C": ["루마니아", "몬테네그로"],
}

_NATIONAL_TEAM_GRADE_FIXED: dict = {}
for _g, _names in NATIONAL_TEAM_GRADE_TABLE.items():
    for _n in _names:
        if _n in _NATIONAL_TEAM_GRADE_FIXED:
            raise ValueError(f"NATIONAL_TEAM_GRADE_TABLE: {_n} 중복 "
                             f"({_NATIONAL_TEAM_GRADE_FIXED[_n]}/{_g})")
        _NATIONAL_TEAM_GRADE_FIXED[_n] = _g
del _g, _names, _n


def country_grade_for(country: str, rank: int) -> str:
    """국가명 + fifa_rank -> 국대 등급. 명시 지정표 우선, 없으면 순위 경계.
    rank를 이미 알고 있는 호출부(database의 countries 삽입/갱신, 이주 후보
    가중치)가 쓰는 단일 진입점 — 모든 경로가 같은 값을 내도록 여기로 모은다."""
    g = _NATIONAL_TEAM_GRADE_FIXED.get(country)
    return g if g is not None else _grade_from_rank(rank)


def get_country_grade(country: str) -> str:
    """국가명 -> 국대 등급(명시 지정표 우선, 없으면 FIFA 랭킹 경계).
    countries.grade 컬럼과 동일 산식이라 DB 조회 없이도 같은 값을 얻을 수
    있다(리그등급 fallback에 필요)."""
    _register_country_fifa_ranks()
    rank = _COUNTRY_FIFA_RANK.get(country, 999)
    return country_grade_for(country, rank)


def get_country_league_grade(country_name: str, national_grade: str = None) -> str:
    """국가명 -> 리그 전용 등급. 모든 호출부가 이 함수 하나만 써야 한다.
    우선순위: 1) COUNTRY_LEAGUE_GRADE 명시 등록  2) 호출부가 이미 알고 있는
    national_grade(중복 조회 방지용, 있으면 재사용)  3) get_country_grade()로
    새로 계산한 국대 등급. 3번 경로로 fallback된 값은 "확정된 리그 실력"이
    아니라 데이터가 없을 때의 임시 추정치임을 유의 — 이 함수가 F가 아닌
    실제 국대 등급을 리턴하는 경우가 있다면, COUNTRY_LEAGUE_GRADE 명시
    등록을 검토할 후보라는 신호다."""
    if country_name in COUNTRY_LEAGUE_GRADE:
        return COUNTRY_LEAGUE_GRADE[country_name]
    return national_grade or get_country_grade(country_name)


# ══════════════════════════════════════════════════════════════
# 국가별 '리그 득점 환경' 계수 — game_engine._estimate_ai_season의
# 득점/도움 기대치에 곱해지는 배율
# ══════════════════════════════════════════════════════════════
# [2026-09 신설, 신민용 요청: "EPL 85 OVR ST와 베트남 85 OVR ST는 같은
# 85라도 실제 득점 기대치는 다르게 만들 수 있어 — 국가별로 리그 득점
# 계수를 하나 두는 걸 추천해"] 지금까지 _estimate_ai_season의 득점/도움
# 기대치는 포지션 고정 기준치(AWARD_POS_GOAL/ASSIST)+소속팀 전력차만
# 반영했지, "그 리그 자체의 득점 환경"(수비 조직력·경기 강도·타이트함)은
# 전혀 반영하지 않았다 — 그 결과 K리그1 ST와 EPL ST가 같은 OVR이면 거의
# 같은 득점 기대치를 받는 구조였다.
#
# COUNTRY_OVR_ADJ/COUNTRY_SALARY_MULT와 완전히 같은 패턴: 유저가 준 표를
# 그대로 국가별 명시 등록하고, 표에 없는 나머지 국가는 COUNTRY_LEAGUE_
# GRADE 등급별 기본값(LEAGUE_GRADE_GOAL_MULT)으로 폴백한다.
#
# 값의 의미: 1.00 = EPL/라리가 기준. 낮을수록 같은 포지션·같은 소속팀
# 전력이어도 득점/도움 기대치가 낮게 나온다. 득점왕 절대치를 좌우하는
# 다른 요소(AWARD_POS_GOAL, 팀 전력차, 경기수 스케일)는 그대로 두고 이
# 계수 하나만 추가로 곱하는 방식이라 기존 밸런스를 크게 흔들지 않는다.
# [신민용 강조: "Tier 4라고 득점왕을 무조건 낮게 제한하면 안 된다"] —
# 이 계수는 기대값(평균)만 낮출 뿐, _estimate_ai_season이 이미 쓰는
# random.uniform(0.8,1.2) 변동폭은 그대로 유지되므로 약체 리그에서도
# 특정 시즌 강팀 에이스가 몰아쳐 20골 안팎을 찍는 변동성은 그대로 남는다.
# ══════════════════════════════════════════════════════════════
# 97~99(월드클래스) 등장 포지션 가중치 — 2026-09 신설
# ══════════════════════════════════════════════════════════════
# 신민용 확정: "97~99 여기서 태어날 비율을 정해야 할 듯. 99가 다 GK거나
# 이러면 뭔가 맛이 덜 사는 것 같거든."
#
# 예전엔 월드클래스 슬롯을 주전 11칸에 random.shuffle로 균등 배정했다.
# 주전 배열이 ["GK","CB","CB","LB","RB","CDM","CM","CAM","LW","RW","ST"]
# 고정이라 실제 분포가 GK 9.1% / CB 18.2%였다 — 포지션을 전혀 안 봤다.
#
# 아래 값은 "그 해 태어난 97~99 선수 중 이 포지션이 차지하는 비율(%)"이다.
# 합이 100이지만 코드는 상대 비율만 쓰므로 굳이 100을 맞출 필요는 없다.
# CB처럼 주전 배열에 두 칸이 있는 포지션은 이 값을 칸 수로 나눠 쓴다
# (12% = CB 전체 몫이고, 칸마다 6%씩).
STAR_POSITION_WEIGHT = {
    "ST": 20.0,
    "CAM": 15.0,
    "CM": 12.0,
    "CB": 12.0,
    "LW": 10.0, "RW": 10.0,
    "CDM": 8.0,
    "LB": 5.0, "RB": 5.0,
    "GK": 3.0,
}
# 위 표에 없는 포지션(주전 배열·벤치 풀에는 안 나오지만 이적/전환으로
# 생길 수 있는 변형)은 성격이 가장 가까운 자리에 맞춘다 — 서열은
# game_engine._BALLON_POSITION_BONUS와 같은 감각으로 둔다.
STAR_POSITION_WEIGHT_FALLBACK = {
    "CF": 16.0, "SS": 14.0,
    "RM": 9.0, "LM": 9.0,
    "RWB": 6.0, "LWB": 6.0,
}
STAR_POSITION_WEIGHT_DEFAULT = 9.0   # 완전히 처음 보는 포지션

# [2026-11-14 검증용 임시 스위치 — 채택 시 스위치 없이 확정 반영, 폐기 시 제거]
# 백업 GK 은퇴 대체 신인(ai_lifecycle._retire_and_replace, 영입 대체 실패 후 신인 생성)에게 명문팀 특혜를 주지 않는다.
# 실측(OFF 4개 월드 10시즌): 명문 S급+1부 GK 은퇴의 ≈100%가 신인 대체이고 그중 2·3번 은퇴가 86%인데, 역할과
# 무관하게 명문 목표 OVR(평균 97.4)·명문 스타 추첨을 받아 대체 신인 잠재력 97+ 64~78% — 월드 생성 직후 명문
# 2·3번 GK는 97+ 0~2%. 켜면 백업 판정(지난 시즌 역할 로테이션·대기·전력외·유망주, 역할 기록이 없으면 은퇴 직전
# 팀 내 GK 순번 2위 이하) GK 은퇴의 대체 신인만:
#   ① 목표 범위 중간~상단 85% 편향 없음(일반 팀처럼 하단~중간) ② 명문 등급 가산(PRESTIGE_LEVEL_OVR_BONUS) 없음
#   ③ 스타 추첨 결과를 일반(None)으로 — 일반 추첨·1.5% 와일드카드는 그대로 ④ 외국인 주전급 하한 끌어올림 없음.
# 구단 전력·정체 가산, 나이 조정·유망주 하한·리그/명문 OVR 하한, 영입 대체 시도, 주전 GK·필드 선수 대체는 그대로.
NEW_GK_BACKUP_REPLACE_ON = False


def star_position_weight(pos) -> float:
    """포지션 -> 97~99 등장 가중치(상대값)."""
    if pos in STAR_POSITION_WEIGHT:
        return STAR_POSITION_WEIGHT[pos]
    return STAR_POSITION_WEIGHT_FALLBACK.get(pos, STAR_POSITION_WEIGHT_DEFAULT)


LEAGUE_GRADE_GOAL_MULT = {
    "SS": 1.00, "S": 0.90, "A": 0.72, "B": 0.58,
    "C": 0.48, "D": 0.40, "E": 0.34, "F": 0.28,
}
COUNTRY_GOAL_ENV_MULT = {
    # Tier 1 — 유럽 최상위 5대리그 (유저 제시표 그대로)
    "잉글랜드": 1.00, "스페인": 1.00, "독일": 0.95, "이탈리아": 0.90, "프랑스": 0.88,
    # Tier 2 — 중고득점 메이저
    "브라질": 0.78, "일본": 0.75,
    # Tier 3 — 중간
    "대한민국": 0.65, "멕시코": 0.65, "미국": 0.65,
    "이집트": 0.60, "모로코": 0.60, "남아프리카공화국": 0.60,
    "알제리": 0.58, "튀니지": 0.58,
    # Tier 4 — 낮음 (기대값만 낮춤 — 변동성은 그대로, 위 주석 참고)
    "베트남": 0.57, "나이지리아": 0.48, "가나": 0.48,
    "세네갈": 0.45, "코트디부아르": 0.48,
}


def get_goal_env_mult(country_name: str, league_grade: str = None) -> float:
    """국가명 -> 리그 득점 환경 배율. 우선순위: 1) COUNTRY_GOAL_ENV_MULT
    명시 등록  2) LEAGUE_GRADE_GOAL_MULT[등급](등급은 get_country_league_
    grade()로 조회, 호출부가 이미 알고 있으면 league_grade로 재사용해
    중복 조회 방지). country_name이 없으면(호출부가 국가 정보를 못 구한
    경우) 안전하게 1.0(무보정)을 반환한다 — 데이터 공백 때문에 엉뚱하게
    낮은 배율이 적용되는 것을 막기 위함."""
    if not country_name:
        return 1.0
    if country_name in COUNTRY_GOAL_ENV_MULT:
        return COUNTRY_GOAL_ENV_MULT[country_name]
    grade = league_grade or get_country_league_grade(country_name)
    return LEAGUE_GRADE_GOAL_MULT.get(grade, 0.45)


# ══════════════════════════════════════════════════════════════
# [2026-09 신설, 신민용 제공 실측표: "COUNTRY_TOP_SCORER_GOALS" —
# 국가별 실제 득점왕 평균 골 수(최근 시즌 실측/추정 기반, FIFA 랭킹이
# 아니라 "리그 득점 환경"을 나타내는 시뮬레이션용 기준값)]
#
# 위 COUNTRY_GOAL_ENV_MULT(16개국만 등록)는 _estimate_ai_season의
# 개인별 "추정치" 단계에만 곱해지는데, 국내 리그 실제 기록(세계기록실에
# 뜨는 값)은 _snapshot_season_ratings에서 이 추정치를 다시
# _apply_team_goal_budget으로 "그 팀이 실제로 넣은 진짜 시즌 골 합계
# (teams.goals_for)"에 맞춰 강제로 재분배한다 — 그런데 이 실제 골
# 합계를 만드는 _gen_score(outcome, diff)는 diff(팀간 OVR차)만 보고
# 국가 정보를 전혀 안 쓴다. 즉 국가별 배율이 "개인 추정치"에만 곱해지고
# 그 추정치는 나중에 팀 실제 총량으로 재조정되면서 지워지므로(같은
# 나라 선수 전원에게 동일 배율을 곱하면 팀 내 상대적 비중은 그대로라
# 재분배 결과에 영향이 없다 — 배율이 한 나라 선수 전체에 균일하게
# 적용되기 때문), 국내 리그 득점왕 실측치엔 사실상 반영되지 않고
# 있었다(신민용 리포트: "득점환경 v1.0 적용 후 대한민국 득점왕이 30골
# 나옴 — 목표는 17골 안팎인데").
#
# 이 표는 그 문제를 고치기 위해 매치 스코어 생성(_gen_score) 자체에
# 국가별 배율을 곱하는 용도다 — get_country_goal_mult() 참고. 기존
# COUNTRY_GOAL_ENV_MULT/get_goal_env_mult는 그대로 유지(국제대회
# 개인추정 등 다른 경로에서 계속 쓰임), 이 표는 완전히 별도 시스템.
COUNTRY_TOP_SCORER_GOALS = {
    "아르헨티나": 20.0,
    "프랑스": 23.0,
    "스페인": 25.0,
    "잉글랜드": 23.0,
    "브라질": 21.0,
    "모로코": 18.0,
    "네덜란드": 24.0,
    "독일": 26.0,
    "포르투갈": 23.0,
    "벨기에": 22.0,
    "멕시코": 19.0,
    "콜롬비아": 18.0,
    "미국": 19.0,
    "이탈리아": 24.0,
    "크로아티아": 19.0,
    "세네갈": 17.0,
    "일본": 20.0,
    "우루과이": 18.0,
    "스위스": 20.0,
    "덴마크": 21.0,
    "오스트리아": 22.0,
    "이란": 19.0,
    "나이지리아": 18.0,
    "호주": 18.0,
    "노르웨이": 25.0,
    "캐나다": 18.0,
    "이집트": 19.0,
    "알제리": 18.0,
    "에콰도르": 19.0,
    "대한민국": 17.0,
    "코트디부아르": 18.0,
    "튀르키예": 22.0,
    "우크라이나": 20.0,
    "러시아": 20.0,
    "폴란드": 22.0,
    "스웨덴": 23.0,
    "파라과이": 18.0,
    "웨일스": 19.0,
    "헝가리": 22.0,
    "파나마": 17.0,
    "스코틀랜드": 22.0,
    "세르비아": 21.0,
    "콩고 민주 공화국": 18.0,
    "체코": 21.0,
    "카메룬": 18.0,
    "슬로바키아": 20.0,
    "그리스": 21.0,
    "베네수엘라": 18.0,
    "칠레": 19.0,
    "페루": 18.0,
    "코스타리카": 18.0,
    "루마니아": 21.0,
    "말리": 18.0,
    "튀니지": 18.0,
    "우즈베키스탄": 19.0,
    "아일랜드": 20.0,
    "슬로베니아": 20.0,
    "카타르": 20.0,
    "사우디아라비아": 21.0,
    "이라크": 18.0,
    "남아프리카공화국": 19.0,
    "부르키나 파소": 17.0,
    "카보베르데": 17.0,
    "보스니아 헤르체고비나": 20.0,
    "가나": 18.0,
    "온두라스": 18.0,
    "알바니아": 19.0,
    "요르단": 17.0,
    "아랍에미리트": 20.0,
    "북마케도니아": 19.0,
    "북아일랜드": 19.0,
    "자메이카": 18.0,
    "조지아": 20.0,
    "아이슬란드": 21.0,
    "핀란드": 22.0,
    "이스라엘": 21.0,
    "볼리비아": 20.0,
    "코소보": 20.0,
    "오만": 19.0,
    "몬테네그로": 20.0,
    "퀴라소": 17.0,
    "기니": 17.0,
    "뉴질랜드": 19.0,
    "시리아": 17.0,
    "가봉": 18.0,
    "불가리아": 21.0,
    "아이티": 17.0,
    "앙골라": 18.0,
    "우간다": 18.0,
    "잠비아": 18.0,
    "중국": 19.0,
    "바레인": 18.0,
    "베냉": 17.0,
    "태국": 20.0,
    "팔레스타인": 17.0,
    "벨라루스": 20.0,
    "과테말라": 18.0,
    "룩셈부르크": 22.0,
    "베트남": 18.0,
    "엘살바도르": 18.0,
    "타지키스탄": 18.0,
    "트리니다드 토바고": 18.0,
    "모잠비크": 17.0,
    "마다가스카르": 17.0,
    "적도 기니": 17.0,
    "키르기스스탄": 18.0,
    "아르메니아": 19.0,
    "코모로": 16.0,
    "케냐": 18.0,
    "리비아": 17.0,
    "카자흐스탄": 19.0,
    "탄자니아": 18.0,
    "모리타니": 16.0,
    "니제르": 16.0,
    "레바논": 17.0,
    "감비아": 17.0,
    "수단": 17.0,
    "인도네시아": 20.0,
    "토고": 17.0,
    "북한": 17.0,
    "나미비아": 17.0,
    "시에라리온": 17.0,
    "페로 제도": 19.0,
    "키프로스": 20.0,
    "수리남": 17.0,
    "아제르바이잔": 19.0,
    "에스토니아": 20.0,
    "르완다": 18.0,
    "말라위": 17.0,
    "짐바브웨": 18.0,
    "니카라과": 18.0,
    "기니비사우": 17.0,
    "쿠웨이트": 19.0,
    "콩고 공화국": 17.0,
    "필리핀": 18.0,
    "말레이시아": 19.0,
    "라트비아": 20.0,
    "인도": 17.0,
    "중앙아프리카공화국": 16.0,
    "라이베리아": 17.0,
    "투르크메니스탄": 18.0,
    "부룬디": 17.0,
    "에티오피아": 18.0,
    "도미니카 공화국": 18.0,
    "예멘": 16.0,
    "레소토": 17.0,
    "보츠와나": 17.0,
    "싱가포르": 21.0,
    "리투아니아": 20.0,
    "가이아나": 17.0,
    "뉴칼레도니아": 18.0,
    "세인트키츠 네비스": 17.0,
    "솔로몬 제도": 18.0,
    "푸에르토리코": 18.0,
    "피지": 18.0,
    "홍콩": 19.0,
    "타히티": 18.0,
    "미얀마": 19.0,
    "몰도바": 19.0,
    "바누아투": 17.0,
    "몰타": 21.0,
    "앤티가 바부다": 17.0,
    "그레나다": 17.0,
    "쿠바": 18.0,
    "에스와티니": 17.0,
    "세인트루시아": 17.0,
    "버뮤다": 18.0,
    "파푸아뉴기니": 18.0,
    "남수단": 16.0,
    "세인트빈센트 그레나딘": 17.0,
    "아프가니스탄": 16.0,
    "안도라": 18.0,
    "몰디브": 20.0,
    "중화 타이베이": 18.0,
    "캄보디아": 19.0,
    "몬트세라트": 17.0,
    "네팔": 18.0,
    "모리셔스": 18.0,
    "바베이도스": 17.0,
    "벨리즈": 17.0,
    "방글라데시": 18.0,
    "도미니카 연방": 17.0,
    "차드": 16.0,
    "에리트레아": 16.0,
    "라오스": 19.0,
    "쿡 제도": 17.0,
    "스리랑카": 18.0,
    "사모아": 18.0,
    "아루바": 17.0,
    "몽골": 19.0,
    "미국령 사모아": 17.0,
    "부탄": 18.0,
    "마카오": 19.0,
    "브루나이": 18.0,
    "상투메 프린시페": 16.0,
    "지부티": 16.0,
    "케이맨 제도": 18.0,
    "파키스탄": 17.0,
    "소말리아": 16.0,
    "통가": 17.0,
    "동티모르": 17.0,
    "지브롤터": 19.0,
    "괌": 18.0,
    "세이셸": 17.0,
    "터크스 케이커스 제도": 17.0,
    "리히텐슈타인": 20.0,
    "바하마": 18.0,
    "미국령 버진아일랜드": 17.0,
    "영국령 버진아일랜드": 17.0,
    "앵귈라": 17.0,
    "산마리노": 18.0,
}

# "득점환경 v1.0"이 EPL(잉글랜드) 실측으로 튜닝된 앵커이므로, 잉글랜드를
# 배율 1.00 기준점으로 고정하고 나머지 국가는 그 대비 상대 배율로 계산한다.
_GOAL_ENV_ANCHOR_COUNTRY = "잉글랜드"
_GOAL_ENV_ANCHOR_GOALS = COUNTRY_TOP_SCORER_GOALS.get(_GOAL_ENV_ANCHOR_COUNTRY, 23.0)


def get_country_goal_mult(country_name: str) -> float:
    """국가명 -> _gen_score()가 실제로 생성하는 매치 스코어에 곱할 배율.
    COUNTRY_TOP_SCORER_GOALS[country] / 앵커(잉글랜드 23골)로 계산 —
    "이 나라 득점왕 평균이 몇 골이어야 하는가"라는 구체적 실측 기준을
    매치 결과 생성 단계까지 직접 전달한다(위 get_goal_env_mult와 달리
    이건 팀 실제 골 합계 자체를 바꾸므로 _apply_team_goal_budget
    재분배를 거쳐도 지워지지 않는다). 등록 안 된 나라는 안전하게
    1.0(무보정)."""
    if not country_name or country_name not in COUNTRY_TOP_SCORER_GOALS:
        return 1.0
    return COUNTRY_TOP_SCORER_GOALS[country_name] / _GOAL_ENV_ANCHOR_GOALS


# [2026-08 신설] 국가별 리그 1부 OVR 오버라이드. COUNTRY_LEAGUE_GRADE(등급
# 문자)는 연봉 배율·연봉 상한·명문팀 보너스 등 다른 시스템과 얽혀 있어서
# 그대로 두고, "1부 리그에 실제로 존재하는 선수 OVR 범위"만 별도로 다시
# 잡고 싶을 때 쓴다 — 등급은 A인데 실제 스쿼드 깊이는 그보다 얕은 나라
# (오일머니로 상위 몇 클럽만 집중 투자되는 리그, 외국인 투자로 리그 전체가
# 부풀려진 나라 등)를 위한 것. tier1에만 적용되고, tier2 이하는 원래
# grade별 OVR_RANGES를 그대로 쓴다(오버라이드 대상 밖).
#
# 카타르 (72, 76): QSL 실측 — 최고 선수 시장가치가 리그 전체에서 약
#   1,200만 유로 수준에서 급격히 400~100만 유로대로 떨어짐(Transfermarkt,
#   2026-08 확인). A등급 표준(82~94)을 적용하기엔 리그 깊이가 얕다.
# 사우디아라비아 (80, 88): SPL 실측 — 상위 4강(알힐랄·알나스르·알이티하드
#   등, PIF가 2023년 지분 인수)과 하위팀(알아크두드 등, 총 스쿼드가치
#   약 595만 유로) 사이 스쿼드 가치 격차가 약 25배로 극단적 상위 집중형
#   (Transfermarkt, 2026-08 확인). 82~94 그대로 적용하면 리그 전체 깊이가
#   과대평가됨 — 등급(A)은 유지하되 범위만 낮춤. [신민용 확정, 잠정값 —
#   추후 UAE/중국까지 비교 검증 후 재확정 여지 있음]
# 미국 (80, 88): MLS는 샐러리캡 구조상 사우디처럼 극단적 상위 집중은
#   아니지만, 유럽 A급 리그(포르투갈 등)와 동일한 82~94를 줄 만큼의
#   리그 전체 깊이는 아니라고 판단 — 사우디와 동일 구간으로 잠정 확정.
#   [신민용 확정, 잠정값 — 두 나라의 투자구조(상위집중형 vs 샐러리캡형)가
#   달라 같은 범위를 쓰는 게 최종적으로 맞는지는 추후 재검토 여지 있음]
# ══════════════════════════════════════════════════════════════
# [2026-09 신설, 신민용 요청] 리그/명문등급별 "절대 최저 OVR"
# ══════════════════════════════════════════════════════════════
# 요청 원문: "유럽 5대 리그 명문팀들은 최고의 선수들을 뽑는 기준으로
# 되어있게 해야돼 — 대기들도 OVR가 90 이상은 되어야지. 그리고 분데스 실제
# 최저 선수 너무 낮아 86정도는 높여줘, 프랑스가 아무리 낮아도 85, 스페인과
# 이탈리아는 87. 명문팀들은 prestige_clubs.py에서 3·2·1 기준으로 3이 가장
# 좋은 선수들을 데리고 오고 2·1 순으로."
#
# ── 왜 별도 표가 필요한가 ────────────────────────────────────
# COUNTRY_LEAGUE_OVR_OVERRIDE의 lo는 실측상 "그 리그의 **평균**"에
# 대응한다(갓 시딩: 잉글랜드 lo92→평균 92.40 / 라리가 91→91.18 /
# J1 78→78.37). 그래서 최저선을 올리려고 lo를 올리면 평균이 같이 올라가
# 목표 평균(잉글랜드92 > 스페인91.5 > 이탈리아91 > 독일90.5 > 프랑스90)
# 위계가 깨진다 — 예: 이탈리아 최저 87을 맞추려고 lo를 89→93으로 올리면
# 평균이 94가 되어 잉글랜드를 추월한다. 최저선은 평균과 **독립된 축**이라
# 별도 표로 둔다.
#
# ── 갓 시딩 실측 (수정 전) ───────────────────────────────────
#     국가      lo   평균    최저   성인최저   90미만
#     잉글랜드   92  92.40    87     87      13.5%
#     스페인     91  91.18    86     87      25.6%
#     이탈리아   89  90.00    83     84      54.2%
#     독일       88  89.11    82     83      59.2%
#     프랑스     87  88.42    81     82      65.8%
# 명문 등급별 스쿼드 최저: 명문3 86 / 명문2 84 / 명문1 84 / 일반 81 —
# 3 > 2 > 1 순서가 사실상 무너져 있었고, 특히 파리 생제르맹(명문3) 벤치가
# [89,89,88,…,86,86,86], 바이에른(명문3)이 최저 86이었다. 원인은 이 두 팀의
# 소속 리그 lo가 낮아서(프랑스 87·독일 88) 명문 등급과 무관하게 그 리그
# 바닥을 따라간 것이다 — 아래 PRESTIGE_OVR_HARD_MIN이 그 연결을 끊는다.
#
# 이 표에 등록된 나라의 **1부**에만 적용된다(다른 리그·하위 부수는 기존
# 동작 그대로). 성장기(만 _AGE_MATURE 미만) 선수는 제외한다 — "아직 다
# 크지 않은 유망주가 팀 하한보다 낮은 것은 버그가 아니라 설계"라는 기존
# 원칙(database.py의 같은 취지 주석)을 그대로 따른다.
# ── 값 형태 ─────────────────────────────────────────────────
#   int                  -> 그 나라 **1부**의 하한
#   {tier: int, ...}     -> 부수별 직접 지정 (없는 부수는 하한 없음)
#
# [2026-09 추가, 신민용 지정] 5대 리그 밖에서도 "그 리그 최저 선수"가
# 실제 수준보다 너무 낮게 나오는 구간을 지정값으로 고정한다. 원문:
# "네덜란드·벨기에는 최소 78, 포르투갈은 최소 80, 스코틀랜드도 lo80으로
# 올리고 최저도 75로 맞춰줘, EFL 챔십은 최저는 82로."
# 5대 리그와 같은 이유(lo-최저 완화폭 -5~-7이 상단에서는 너무 큼)이고,
# 평균축(COUNTRY_LEAGUE_OVR_OVERRIDE의 lo)은 건드리지 않는다 —
# 스코틀랜드만 예외로 lo 자체를 78->80으로 올려달라는 지정이 있었다.
COUNTRY_LEAGUE_OVR_HARD_MIN = {
    # 유럽 5대 리그
    "잉글랜드": {1: 88, 2: 82},   # 2부 = EFL 챔피언십
    "스페인": 87,
    "이탈리아": 87,
    "독일": 86,
    "프랑스": 85,
    # A급 상위 리그
    "포르투갈": 80,
    "네덜란드": 78,
    "벨기에": 78,
    "스코틀랜드": 75,
}

# 위 표에서 명문 하한(PRESTIGE_OVR_HARD_MIN)까지 함께 적용받는 나라.
# [2026-09] 명문 하한(90~92)은 애초에 "5대 리그 명문팀 대기도 90 이상"
# 이라는 요구에서 나온 값이라 5대 리그 전용이다 — 포르투갈·네덜란드처럼
# 새로 등록된 A급 나라에까지 적용하면 그 나라 간판 클럽(포르투/아약스 등)
# 전원이 90+가 되어 리그 평균(83 / 82)을 완전히 깨뜨린다. 그래서 리그
# 하한 등록과 명문 하한 적용을 분리한다.
PRESTIGE_HARD_MIN_COUNTRIES = {
    "잉글랜드", "스페인", "이탈리아", "독일", "프랑스",
}

# 명문 등급(data/prestige_clubs.PRESTIGE_TEAMS의 3/2/1) -> 그 팀 성인
# 선수의 절대 최저 OVR. 위 COUNTRY_LEAGUE_OVR_HARD_MIN에 등록된 나라의
# 1부 팀에만 적용되며, 리그 하한과 둘 중 **높은 쪽**이 그 팀의 하한이 된다.
# "대기들도 90 이상"을 전 등급이 만족하면서 3 > 2 > 1 서열이 보이도록
# 1점 간격으로 둔다.
PRESTIGE_OVR_HARD_MIN = {3: 92, 2: 91, 1: 90}

COUNTRY_LEAGUE_OVR_OVERRIDE = {
    # [2026-08 재조정, 신민용 확정 — 국가별 OVR 분포 밸런스 재조정안]
    # 이전 세션에서 "Big5 상위권을 잉글랜드 최상위와 동등하게" 목적으로
    # 스페인/이탈리아/독일/프랑스 상한을 전부 100으로 올렸었는데, 그 결과
    # 하위권까지 93~94로 뭉치는 반대 문제가 생겼다는 리포트를 받고 재설계.
    # 이번엔 "천장은 적당히(97~98), 대신 나라마다 하한을 세분화"하는
    # 방향으로 13개국을 한 번에 재조정한다. 하한/상한 두 값만 바꾸는
    # 1단계이고, 실제 생성 분포(평균·순위 구간별 평균)는 별도로 측정해
    # 확인한다 — TEAM_ROLE_PROFILE 등 공용 곡선은 이번엔 건드리지 않음
    # (범위만으로 목표 평균이 안 나오는 나라가 확인되면 그때 2차 조정).
    # [2026-09 아시아 재조정, 신민용 확정 — J1(78~85)을 기준점으로 고정하고
    # "순수 실력" 서열 J1 > 사우디 > K1 > UAE > 카타르 > 이란 > J2 > 우즈벡 >
    # 태국 > 중국으로 1부 범위를 J1 아래에 계단식으로 배치. 튜플형 국가는
    # 기존 원칙대로 2부 이하가 1부 이동폭만큼 같이 움직인다(get_ovr_range
    # 델타 전파). 일본은 J2가 승강을 거치며 사우디 1부보다 높아지는
    # 문제(14시즌차 실측 J2 73.7 > 사우디 72.9) 때문에 2부를 직접 지정.]
    "카타르": (70, 77),
    # [2026-09 재조정, 신민용 확정: "사우디는 prestige_clubs.py 소속 팀
    # (알힐랄/알나스르/알이티하드/알아흘리)만 84~88, 나머지 1부는 J리그
    # 상/중/하위권보다 낮게, 2부 이하도 하위권에 맞춰서"] 예전 (83,90)은
    # "사우디 전체"에 걸리는 단일 범위라 빅4와 나머지 14개 클럽이 사실상
    # 구분이 안 됐다(실측: 빅4 84~86 vs 비간판 83~85, 차이 1~2점) — 빅4
    # 전용 보정을 database.py의 GLOBAL_PRESTIGE_STAR_CFG["사우디아라비아"]
    # (min_level=2 이상, 즉 빅4 전원 해당)로 완전히 분리했으므로, 여기
    # 범위는 "빅4를 제외한 나머지 1부"의 실제 수준만 표현하면 된다 —
    # 일본(78,86)보다 확실히 낮게 (68,79)로 낮췄다(헤드리스 재현 250회
    # 평균: 비간판 상위권 73.0/중위권 71.2/하위권 69.5 — 일본 최상위
    # 80.7/중위 79.8/최하위 78.3보다 전 구간에서 낮음). get_ovr_range의
    # tier 델타 전파로 2부(59~70)/3부(51~60)도 이 하한을 따라 자동으로
    # 같이 낮아진다(별도 tier별 지정 불필요). 빅4는 이 범위와 무관하게
    # GLOBAL_PRESTIGE_STAR_CFG의 el_base/extra_bonus로 84~88(헤드리스
    # 재현: 알힐랄 84.0~85.9, 나머지 3팀 82.7~84.8)에 별도로 도달한다.
    # [2026-09 재조정 2차, 신민용 확정: "사우디 리그가 K리그보다 더 세야
    # 한다"] 위 68~79(빅4 제외 1부를 J리그 전 구간보다 낮게)를 76~83으로
    # 올린다 — J1(78~85)보다는 여전히 아래, K1(74~81)보다는 위. 빅4
    # 보정(database.GLOBAL_PRESTIGE_STAR_CFG extra_bonus)도 같이 낮춰
    # 명문팀이 "85까지 가는 느낌"에 맞춘다.
    "사우디아라비아": (76, 83),
    "일본": {1: (78, 85), 2: (68, 74)},   # 3부 이하는 1부 기준 델타 전파(기존과 동일)
    # [2026-08 재조정, 신민용+GPT 교차검토 합의 — Opta 2026 국대랭킹(아르헨\
    # 티나 2위/미국 15위/일본 18위 등)을 "클럽과 국대는 별개 척도"라는 전제\
    # 하에 상대 위계 참고자료로만 사용, 1차 목표 평균(간판 클럽 기준):\
    # 브라질92~93(유지) > 아르헨티나89 > 미국87 > 이집트·모로코86 ≈ 사우디85\
    # > 일본83~84 > 남아공81~82 > 한국75. 아래 값들은 실측(5회 평균)으로\
    # 이 목표에 맞춘 1차 조정치 — GLOBAL_PRESTIGE_STAR_CFG(database.py)와\
    # 함께 작동한다.]
    # [2026-12-16 신민용 확정 — 미국 전력 하향] (81, 91) → (78, 88). 리그 등급(A)은 그대로, MLS 선수 수준만 소폭 낮춤.
    "미국": (78, 88),        # [3차 실측 88.11→소폭 하향] 예전 목표: 간판(LA갤럭시 L2) 평균 87
    # [2026-09 재조정, 신민용 확정 — 실제 세이브(11시즌차) 실측 기준 6개국
    # 목표평균(잉글랜드92/스페인91.5/이탈리아91/독일90.5/프랑스90/포르투갈88)
    # 재조정. 게임 내부 생성함수(_target_ovr/_star_target_ovr 등)를 그대로
    # 불러와 실제 팀명·명문가중치로 성숙 이전(생성 시점) 분포를 헤드리스로
    # 재현하고, "현재 override → 실측 성숙평균" 차이(성장기여분, 국가별
    # +7.3~+8.6)를 역산해 새 override가 각 목표평균에 도달하도록 lo/hi를
    # 그리드서치했다(하한/상한 격차 5 미만은 튀르키예식 압축 재발 방지를
    # 위해 제외). 상한도 전 국가 96~97대로 낮춰 실측 최고치(98~99)를
    # 완화한다 — 정밀 시뮬레이션 기반 추정치이므로, 몇 시즌 더 돌려보고
    # 실측이 어긋나면 재조정 필요.
    "포르투갈": (83, 96),
    # [2026-09 확인, 신민용 요청] 네덜란드/벨기에는 포르투갈 새 목표(88)
    # 아래로 이미 정상 위계(87.3/85.7 실측)를 유지하고 있어 이번엔 손대지
    # 않는다.
    # [2026-10 재조정, 신민용 확정 — 리그 시작 순위 1차(Opta 2026-07 참고, 시작 OVR 순위 기준)]
    # 벨기에 16위 → 10~12위(포르투갈 아래 유지), 에레디비시 12위 → 14~17위, 쉬페르리그 11위
    # → 17~20위, 오스트리아 13위 → 14~18위, 스위스 10위 → 15~19위. 이 표의 하한≈리그 평균이라
    # 범위를 통째로 옮긴다(2부 이하는 델타 전파로 같이 이동). 오스트리아·스위스는 원래 A등급
    # 기본표 + COUNTRY_OVR_ADJ로만 정해져 있었는데, ADJ는 상단(tier_top)만 움직이고 하단
    # (_target_ovr의 effective_lo)은 그대로라 −1~−2로도 지표가 0.1점밖에 안 내려갔다(실측) —
    # 그래서 이 표에 직접 등록한다. 실측(새 월드 2시드): 벨기에 10/10, 에레디비시 13/14,
    # 오스트리아 14/13, 스위스 16/19, 쉬페르리그 18/18(13위 자리는 이 넷과 리가MX 중 하나가
    # 반드시 차지해야 해서 에레디비시·오스트리아가 13위로 나올 수 있다).
    "네덜란드": (81, 93),
    "벨기에": (82, 94),
    # [2026-12-18 신민용 요청 — 유럽 리그 수준 재조정] "일부 리그는 원래보다 높고 어느 리그는 낮다". 원인: 덴마크·체코는
    # 이 표에 없어 A등급 기본(82~94)을 거의 그대로 받았고, 폴란드·노르웨이·크로아티아·그리스·스웨덴은 B등급 기본(72~82)이라
    # A등급과 10점 벌어져 빅5 3부·A국 2부보다도 낮았다. 등급(연봉·스타 규칙·외국인 상한)은 그대로 두고 선수 수준만 옮긴다.
    # B등급 나라는 2부 이하를 예전 값으로 직접 지정해 1부만 오른다(COUNTRY_OVR_ADJ −1 = 유럽 대륙 +1과 상쇄).
    # 같은 이유로 빅4 2부(독일 −2, 스페인 −2~−3, 이탈리아 −2, 프랑스 −2)·3부(−1)도 내렸다 — 독일 2부가 튀르키예 1부보다 높았다.
    # 실측(새 월드 2시드, 1시즌 뒤 유럽 순위): 튀르키예 15→10, 덴마크 12→11, 폴란드 22→12, 스위스 13→14, 노르웨이 27→16·17,
    # 체코 9→16·18, 오스트리아 11→15·17, 독일2 14→15·18, 크로아티아 24→19·20, 스페인2 16→21·22, 그리스 31→21·23.
    # 빅5 1부·챔피언십·포르투갈·벨기에·네덜란드 설정은 그대로.
    "덴마크": (80, 91),
    "오스트리아": (78, 90),
    "스위스": (78, 90),
    "체코": (78, 90),
    "폴란드": {1: (77, 89), 2: (66, 75), 3: (55, 64), 4: (38, 50)},
    "노르웨이": {1: (77, 88), 2: (66, 75), 3: (55, 64), 4: (38, 50)},
    "크로아티아": {1: (75, 87), 2: (66, 75), 3: (55, 64), 4: (38, 50)},
    "그리스": {1: (75, 86), 2: (66, 72), 3: (55, 61), 4: (38, 47)},
    "스웨덴": {1: (74, 84), 2: (66, 73), 3: (55, 62), 4: (38, 48)},
    # [2026-12-24 신민용 확정 — 전 세계 1부 수준 점검, 11개 리그 상향] 러시아·우크라이나·헝가리·이스라엘·루마니아·키프로스·
    # 아제르바이잔·중국·말레이시아·인도네시아·베트남 1부를 올린다. 2부 이하는 러시아·우크라이나·중국·베트남만 예전 값을 직접 지정해 두고, 나머지 7개국은 1부에 연동해 원래 1·2부 격차를 유지한다.
    # 등급·외국인 보유 범위·연봉·COUNTRY_OVR_ADJ는 그대로. 목표 = 시작 시점 1부 선발 평균: 러시아 80.7 / 우크라이나 77.7 /
    # 헝가리 74.3 / 키프로스 72.7 / 이스라엘 72.0 / 루마니아 71.9 / 아제르바이잔 69.7 / 중국 68.7 / 말레이시아 58.8 /
    # 인도네시아 57.9 / 베트남 57.7. 자국 선수도 같이 강해져 국가대표가 오르는 것은 그대로 받아들인다(키프로스·아제르바이잔·
    # 말레이시아가 크게 오름, 나머지는 작음) — 국가대표 쪽 별도 억제 장치는 두지 않는다.
    "러시아": {1: (76, 85), 2: (66, 74), 3: (55, 63), 4: (38, 49)},
    "우크라이나": {1: (73, 83), 2: (66, 74), 3: (55, 63), 4: (38, 49)},
    "헝가리": (70, 80),   # [2026-12-24] 상향, 2부 이하는 1부에 연동(튜플 = 델타 전파) — 위 "러시아" 항목 주석 참고
    "이스라엘": (68, 77),   # [2026-12-24] 상향, 2부 이하는 1부에 연동(튜플 = 델타 전파) — 위 "러시아" 항목 주석 참고
    "루마니아": (67, 77),   # [2026-12-24] 상향, 2부 이하는 1부에 연동(튜플 = 델타 전파) — 위 "러시아" 항목 주석 참고
    "아르헨티나": (84, 93),  # 목표: 간판(리버/보카/인데펜) 평균 89
    "말레이시아": (56, 62),   # [2026-12-24] 상향, 2부 이하는 1부에 연동(튜플 = 델타 전파) — 위 "러시아" 항목 주석 참고
    "베트남": {1: (55, 61), 2: (44, 48), 3: (32, 37), 4: (18, 25)},   # [2026-12-24] 1부만 상향 — 위 "러시아" 항목 주석 참고
    "태국": (66, 72),
    "인도네시아": (55, 61),   # [2026-12-24] 상향, 2부 이하는 1부에 연동(튜플 = 델타 전파) — 위 "러시아" 항목 주석 참고
    "아제르바이잔": (67, 73),   # [2026-12-24] 상향, 2부 이하는 1부에 연동(튜플 = 델타 전파) — 고정하면 1·2부 격차가 23.5점까지 벌어져 원래 폭(약 9점)으로 되돌림
    "키프로스": (71, 76),   # [2026-12-24] 상향, 2부 이하는 1부에 연동(튜플 = 델타 전파) — 고정하면 1·2부 격차가 24점까지 벌어져 원래 폭(약 9점)으로 되돌림
    "벨라루스": (52, 58),
    "룩셈부르크": (53, 59),
    "남아프리카공화국": {1: (65, 82), 2: (56, 70), 3: (45, 59)},  # [3차 실측 83.30→소폭 하향] 목표: 간판(마멜로디) 평균 81~82
    "아랍에미리트": (71, 78),
    "중국": {1: (66, 73), 2: (57, 61), 3: (45, 50), 4: (31, 38)},   # [2026-12-24] 1부만 상향 — 위 "러시아" 항목 주석 참고
    "이란": (69, 76),
    "우즈베키스탄": (67, 73),
    # [2026-09 버그수정, 신민용 리포트: "튀르키예가 스페인·독일·프랑스보다도
    # 세게 나온다" — 실측(1부 평균91.1·최고99·97+비율13.5%)이 스페인(91.1)과
    # 사실상 동률, 독일(89.8)·프랑스(89.4)보다도 높게 나와 목표 위계("포르투갈>
    # 네덜란드>벨기에>아르헨티나=터키")와 완전히 어긋남을 확인] git 히스토리
    # 대조 결과 직전 값은 (83,89)였는데 09-04 커밋에서 (93,94)로 바뀌어 있었다
    # — 하한93·상한94라는 1점짜리 폭 자체가 이례적이라 실수로 보인다. 하한/
    # 상한 모두 직전 값으로 되돌린다(헤드리스 재현 결과 성숙평균 82~86대로
    # 예상 — 네덜란드·벨기에와 비슷하거나 그 아래, 목표 위계에 부합).
    # [2026-10 재조정, 신민용 확정] 시작 순위 11위 → 17~20위 — 위 "네덜란드" 항목 주석 참고.
    # [2026-12-18] 상단만 올린다(87 → 92) — 하위 팀은 그대로 두고 명문·상위 팀이 강해져 유럽 10~15위권으로.
    "튀르키예": (81, 92),
    # [2026-08 신설] 목표: 간판(알 아흘리/자말렉) 평균 86. 일반 이집트
    # 리그 팀들도 이 상한대로 소폭 오르지만, 실제 도약분 대부분은
    # GLOBAL_PRESTIGE_STAR_CFG(prestige_level>=2 전용)가 담당한다.
    "이집트": {1: (68, 87), 2: (60, 74), 3: (50, 64)},  # [3차 실측 87.91→소폭 하향]
    # [2026-08 신설] 목표: 간판(위다드/라자) 평균 86. 이집트와 동일 논리.
    "모로코": {1: (68, 85), 2: (60, 74), 3: (50, 64), 4: (39, 53)},  # [3차 실측 87.42→소폭 하향; 2026-09 신민용 확정 85로 하향]
    # [2026-08 신설, 신민용 요청: "튀니지 1부 OVR 83대로"] 이집트·모로코와
    # 동일 패턴(등급 B + GLOBAL_PRESTIGE_STAR_CFG)으로 처리.
    "튀니지": {1: (66, 86), 2: (59, 73), 3: (48, 62)},  # [1차 실측 81.25→소폭 상향]
    # [2026-08 신설, 신민용 지적: "한국이 지금 70~80인데 75대로 내려야
    # 한다"] 한국은 기존 override가 없어 OVR_RANGES["B"][1](82)+대륙보정
    # 으로 tier_top≈80.5가 잡혀 있었다 — 목표(간판 평균 75, 상위팀
    # 76~79)에 맞춰 상한을 낮춘다.
    # [2026-09 재조정, 신민용 리포트: "K리그 내가 처음 설계했을 때 70~70중반
    # 으로 가야하는데 왜 61까지 떨어진거?"] 위 하향이 과했다. 실측으로
    # 확인한 이 표의 실제 의미는 **lo ≈ 그 리그의 평균 OVR**이다(갓 시딩된
    # 세계 기준: 잉글랜드 lo92→평균 92.40 / 챔피언십 85→85.28 / 라리가
    # 91→91.18 / J1 78→78.37 / 태국 54→54.52 — 개별 선수 최저치는 lo보다
    # 5~6 낮게 나온다). 그런데 한국만 폭이 16(58~74)으로 이례적으로 넓어
    # 그 대응이 깨져 있었고(평균 63.1), 2시즌 진행 후에도 61.8에 머물러
    # B등급 동료(폴란드 72.59 / 크로아티아 72.63 / 노르웨이 72.37 / 호주
    # 71.62)보다 10점 아래, C등급인 칠레(62.94)·파라과이(63.22)·베네수엘라
    # (63.31)보다도 낮았다 — 리그 순위표가 한국을 B등급 31위로 잡아둔 것과
    # 정면으로 모순. lo를 목표 평균(70)에 맞추고 폭도 다른 나라 수준(12)으로
    # 좁힌다. 하위 부수는 신민용이 맞춰둔 기존 부수 간 격차(lo −8/−10/−12,
    # hi −12/−10/−10)를 그대로 유지해 함께 이동한다.
    "대한민국": {1: (74, 81), 2: (62, 70), 3: (52, 60), 4: (40, 50)},   # [2026-09] 1부 70~82→74~81(사우디 아래, J1 기준 재배치)
    # [2026-08 신설, 신민용 지적: "일본도 85대로 내려야 한다" → 이후 GPT
    # 교차검토에서 사우디(85)를 아시아 기준점으로 삼고 일본은 그보다
    # 한 단계 아래(83~84)로 재조정] 기존 override(85,90)가 평균 88.78을
    # 만들고 있었다 — 상한을 낮춰 목표(간판 평균 83~84, 상위팀 84~86)에
    # 맞춘다.
    # [2026-09 재조정, 신민용 확정 — 6개국 목표평균 재설정] 실측(잉글랜드91.3/
    # 스페인91.1/이탈리아90.4/독일89.8/프랑스89.4/포르투갈89.7)이 목표(각각
    # 92/91.5/91/90.5/90/88)와 어긋나 재조정.
    # [2026-09 후속 수정, 신민용 지적: "prestige_clubs.py에 속한 5대리그
    # 명문팀은 최대 99까지는 가능해야 한다"] 위 1차 조정에서 상한(hi)까지
    # 96~97로 낮췄더니 명문팀(레벨3, 스타슬롯에 +3 보너스가 tier_top 위에
    # 얹히는 방식)의 99 도달 여지가 사실상 사라졌다 — 잘못된 접근이었다.
    # 상한은 5개국 전부 99로 되돌리고(이탈리아·독일·프랑스도 기존 98→99로
    # 상향 — "이 5개국은 사실상 동급"이라는 요청 반영), 목표평균은 하한
    # (lo)만으로 맞춘다 — 헤드리스 재현 결과 하한을 국가별로 1점 안팎만
    # 올려도 hi=99 자체가 주는 상승분(스타슬롯 목표가 tier_top에 직접
    # 연동)만으로 목표평균에 근접했다(그리드서치, 성장기여분 국가별
    # +7.3~+8.6 역산 적용). tier2~5는 이번에도 손대지 않음.
    # [2026-10 재조정, 신민용 확정 — 파워랭킹 2단계] 2·3부는 아래 "프랑스" 항목 주석 참고.
    "스페인": {1: (91, 99), 2: (78, 85), 3: (71, 81), 4: (64, 74), 5: (53, 63)},
    # [2026-08 재조정, 신민용 확정: "이탈리아·독일도 잉글랜드·스페인·
    # 프랑스와 같은 95대로 나와야 한다"] 위 star_prestige_bonus S전용
    # +2.0 제거 이후 실측(6회 평균)해보니 이탈리아·독일 레벨3 명문팀만
    # 유독 94.63으로 처지고 있었다 — 원인은 이 표의 tier_top이 이탈리아
    # ·독일만 97이고 잉글랜드·스페인·프랑스는 98이라는 1점 차이 그
    # 자체였다(무작위 편차가 아니라 매 판 동일하게 적용되는 구조적 차이 —
    # worldclass/elite 목표식이 이 tier_top에서 그대로 -1 되므로 재현성
    # 100%). "이 넷을 사실상 동급으로 두자"는 방향에 맞춰 상한을 98로
    # 맞춘다.
    # [2026-08 재조정, 신민용 지적: "스페인 3부(80~90)가 5개국 중 유독
    # 하한이 높다 — 잉글·이탈·독일·프랑스와 나란히 2부 중위권 밑으로
    # 내려와야 한다"] 델타 전파 방식(튜플)은 나라마다 tier1 하한이
    # 미묘히 달라(스페인 89 vs 이탈리아·독일 87) 하위 부수까지 나라별로
    # 정확히 맞추기 어려웠다 — 빅5 5개국은 부수별 값을 직접 지정하는
    # 딕셔너리 형태로 바꿔서, "2부 중위권보다는 낮게, 인접 나라들과는
    # 나란히" 정확히 재현한다. 5개국 모두 이 원칙(그 부수 상한 < 한 단계
    # 위 부수 중위값)을 만족하는지 확인 완료.
    "이탈리아": {1: (89, 99), 2: (77, 85), 3: (70, 80), 4: (63, 73), 5: (52, 62)},   # [2026-10] 2·3부 −2
    "독일": {1: (88, 99), 2: (79, 86), 3: (72, 82), 4: (63, 73), 5: (52, 62)},
    # [2026-10 재조정, 신민용 확정 — 파워랭킹 2단계] 리그 두(2부)는 J1급(세계 24위 안팎)이어야
    # 하는데 (82,90)으로 스페인 2부와 같고 이탈리아·독일 2부보다 1점 높았다 — 9월에 1부 하한만
    # 나라별로 다시 잡을 때 프랑스 1부는 빅5 최저(87)가 됐지만 2~5부는 손대지 않아 예전 값이
    # 남은 것(실측: 1→2부 낙폭 프랑스 7.0 vs 스페인 9.3·이탈리아 9.1·독일 8.4, 2부 지표
    # 82.36으로 빅5 2부 1위). 2부를 4점 내려 J1(78.3)과 나란히 두고, 3부도 "아래 부수 상한 <
    # 위 부수 중위값"(2부 중위 82) 원칙을 지키도록 함께 4점 내린다. 4·5부는 그대로(4부 상한 74
    # < 새 3부 중위 75).
    # 같은 작업에서 빅5 2부 서열을 현실 순서(독일 > 스페인 > 이탈리아 > 프랑스, 1점 간격)로
    # 맞춘다 — 독일 (81,89) 유지, 스페인 (82,90)→(80,88), 이탈리아 (81,89)→(79,87). 높이는
    # "빅5 2부 세계 20~25위, 프랑스 2부≈J1" 목표 기준(이 표의 하한 ≈ 실제 리그 평균이라 하한
    # 81/80/79/78 ≈ 평균 81/80/79/78). 3부도 같은 원칙으로 스페인 (74,84)→(72,82), 이탈리아
    # (73,83)→(71,81) — 독일 3부(73,83)는 새 2부 중위 85보다 이미 낮아 그대로.
    "프랑스": {1: (87, 99), 2: (76, 84), 3: (69, 79), 4: (64, 74), 5: (53, 63)},
    # [2026-09 재조정, 신민용 확정: "브라질 리그를 포르투갈 정도로 내려서
    # A급 최상으로, OVR도 지금보다 좀 내리고"] 브라질이 COUNTRY_LEAGUE_
    # GRADE에서 S급 → A급으로 내려가면서, 이 표도 옛 S급 기준 5부수
    # 직접지정(형태 2) 대신 포르투갈과 똑같은 [형태 1] (하한,상한)
    # 튜플로 바꿨다 — get_ovr_range()가 이 tier1 값과 grade(A) 기본표
    # (OVR_RANGES["A"])의 델타를 하위 부수에도 그대로 전파하므로, 2부
    # 이하도 포르투갈과 같은 상대적 위치로 자연히 낮아진다(예전 2부
    # 79~89 → 델타 전파로 약 77~85권). 하위 부수(에스토두알 2부/3부 등)는
    # OVR_RANGES["A"]가 4부까지만 정의돼 있어, 그보다 깊은 부수는
    # get_ovr_range()의 자동 STEP 감쇠 폴백이 이어서 처리한다(문서 참고).
    # [2026-09 후속 수정, 신민용 지적: "브라질도 혹시 몰라서, 최대치 97로
    # 줄여줘"] 실측 확인 결과 실제로 이미 최고98까지 나오고 있었다(포르투갈과
    # 같은 패턴 — override 상한보다 성장분이 몇 점 더 얹힘). 헤드리스
    # 재현으로 "상한을 어디까지 낮춰야 실측 최고가 97 근처로 내려오는지"
    # 역산 — 94→3(93)로 1점만 낮춰도 시뮬 관측 최고가 97→96으로 내려가는
    # 것을 확인, 실측치가 시뮬보다 대체로 1점가량 더 높게 나오는 경향(위
    # 포르투갈 사례와 동일)까지 감안해 상한을 94→93으로 낮춘다(하한은
    # 그대로 — 평균은 이번 요청 범위 밖).
    "브라질": (86, 93),
    # [2026-09 재조정] 위 "6개국 목표평균 재설정" + 후속수정(상한 99 복원)과
    # 같은 작업 — 잉글랜드도 목표평균 92·상한 99(기존과 동일하게 유지)로
    # 맞춘다. 하한만 91→92로 1점 상향. tier2 이하는 손대지 않음.
    "잉글랜드": {1: (92, 99), 2: (85, 92), 3: (76, 86), 4: (64, 74), 5: (53, 63)},
    "멕시코": (81, 91),  # [신민용 요청: "미국이랑 비슷하게"] 미국(81,91)과 동일하게 맞춤
    # [2026-08 신설, 신민용 요청: "캐나다도 평균 OVR 82쯤으로"]
    # [2026-08 재조정, 신민용 지적: "튜플(60,85) 델타 전파가 2부(54~77)/
    # 3부(43~66)를 20점 넘게 벌려놓는다"] data/leagues.py로 실제 리그
    # 개수 확인(캐나디안 프리미어리그/리그1 캐나다/캐나다 내셔널 아마추어
    # 리그 — 딱 3부까지만 실존, 4부 이상 데이터 없음) 후 부수별 직접
    # 지정으로 전환.
    "캐나다": {1: (60, 85), 2: (55, 69), 3: (46, 58)},
    "스코틀랜드": (80, 89),   # [2026-09 신민용 지정] lo 78->80
}


def get_ovr_range(grade: str, tier: int, country: str = None):
    """등급+tier(+국가) -> (하한, 상한) OVR 범위. country가
    COUNTRY_LEAGUE_OVR_OVERRIDE에 있으면 값 형태에 따라 두 가지로 동작한다:

    [형태 1] (하한,상한) 튜플 — tier1 기준 델타 전파 방식(기존):
      - tier==1: 오버라이드 값을 그대로 사용.
      - tier>=2: [2026-08 버그수정, 신민용 리포트: "K1 OVR을 내렸더니 K2랑
        겹친다(일본도 동일)"] 예전엔 오버라이드가 tier1에만 적용되고
        tier2 이하는 grade 기본표(OVR_RANGES)를 그대로 썼다 — 그래서 tier1을
        내려도 tier2는 안 따라 내려가 두 리그가 겹치거나(심하면 역전)
        되는 문제가 있었다. 이제는 "오버라이드가 grade 기본 tier1 대비
        얼마나 이동했는지(delta)"를 그대로 tier2 이하에도 적용한다 — 1부를
        내리면 하위 리그도 같은 폭만큼 같이 내려가는 자연스러운 피라미드
        구조가 자동으로 유지된다. grade 표에 그 tier가 아예 없으면(예:
        B등급엔 5부가 없음) _tier_top_ovr()과 동일한 STEP 감쇠로 추정한
        기본값에 delta를 적용한다.

    [형태 2] {tier: (하한,상한), ...} 딕셔너리 — 부수별 직접 지정
      (2026-08 신설, 신민용 지적: "빅5는 같은 S/SS 등급 기본표를 공유하는데
      나라마다 1부 하한이 미묘하게 달라서(스페인 89 vs 프랑스 88), 델타
      전파만으로는 나라별 2~5부 목표치를 정확히 재현할 수 없다 — 예를 들어
      스페인·프랑스는 2부 이하 목표가 완전히 같아야 하는데 델타가 서로
      달라서 결과가 미묘하게 갈라짐"). 이런 나라는 tier마다 값을 직접
      박아둔다 — 딕셔너리에 그 tier가 있으면 그 값을 그대로 쓰고, 없는
      tier(예: 6부 이상)만 tier1 값을 기준으로 형태 1과 동일한 델타
      전파로 보완한다.

    오버라이드가 없는 국가/tier는 원래 grade별 OVR_RANGES를 그대로 반환한다."""
    grade_ranges = OVR_RANGES.get(grade, {})
    if country and country in COUNTRY_LEAGUE_OVR_OVERRIDE:
        override = COUNTRY_LEAGUE_OVR_OVERRIDE[country]
        if isinstance(override, dict):
            if tier in override:
                return override[tier]
            o_lo, o_hi = override.get(1, grade_ranges.get(1, (30, 30)))
        else:
            o_lo, o_hi = override
            if tier == 1:
                return (o_lo, o_hi)
        base_t1 = grade_ranges.get(1)
        if base_t1:
            base_tn = grade_ranges.get(tier)
            if base_tn is None and grade_ranges:
                deepest_tier = max(grade_ranges)
                deepest_lo, deepest_hi = grade_ranges[deepest_tier]
                STEP = 8
                extra = tier - deepest_tier
                base_tn = (max(15, deepest_lo - extra * STEP),
                           max(15, deepest_hi - extra * STEP))
            if base_tn:
                delta_lo = o_lo - base_t1[0]
                delta_hi = o_hi - base_t1[1]
                new_lo = max(10, base_tn[0] + delta_lo)
                new_hi = max(new_lo + 4, base_tn[1] + delta_hi)  # 최소 폭 보장(역전 방지)
                return (new_lo, min(100, new_hi))
    return grade_ranges.get(tier)



def get_league_grade(country_name: str, fallback_grade: str = "F") -> str:
    """[구버전 호환용, 신규 코드는 get_country_league_grade() 사용 권장]
    국가명 → 리그 전용 등급. COUNTRY_LEAGUE_GRADE에 없으면 fallback_grade 사용."""
    return COUNTRY_LEAGUE_GRADE.get(country_name, fallback_grade)

# ══════════════════════════════════════════════════════════════
# 특수 연봉 국가 (리그 등급은 동일하나 연봉 구조가 특수한 나라)
# ══════════════════════════════════════════════════════════════
# ── 나라별 연봉 등급 오버라이드 ─────────────────────────────────────────
# 리그 등급(COUNTRY_LEAGUE_GRADE)과 별개로 연봉 산정에 사용할 등급을 지정.
# 오일머니/특수 경제국가에 적용.
SPECIAL_SALARY_COUNTRIES = {
    # SPECIAL 국가: cont_mult 미적용, base_year 등급을 직접 지정.
    # CAP(COUNTRY_SALARY_CAP)으로 실제 상한 제어.
    "사우디아라비아": "A",   # 오일머니. A급 base + CAP 50억
    # 카타르/UAE/중국은 COUNTRY_SALARY_MULT + CAP으로 관리 (일반 경로)
}
LEAGUE_WEALTH_OVERRIDE = SPECIAL_SALARY_COUNTRIES  # 하위호환

# ── 나라별 연봉 배율 ────────────────────────────────────────────────────
# base_year(SS 1부 최고 기준)에서 각 나라 OVR65 평균 주전 목표 연봉이 나오도록 역산.
# 공식: cm = target_OVR65 / (base_year[grade][1] * mult(65))
# mult(65) ≈ 0.763
# 없는 나라 → 1.0 (base_year 그대로, 사실상 미지정)
COUNTRY_SALARY_MULT = {
    # [2026-08 대규모 재조정, 신민용 제공 실측 데이터 기반] 아래 국가군은
    # 유저가 제공한 최신 리그별 최저/평균/최고 연봉표(원화 기준)에 맞춰
    # (실제 _calc_salary 함수로 이진탐색해) mult를 역산했다. 등급
    # (COUNTRY_LEAGUE_GRADE)은 절대 건드리지 않았다 — 신민용 확정: 등급은
    # 팀 실력(OVR)까지 같이 결정하는 값이라, 연봉만 보고 등급을 올리면
    # 실력 판단까지 왜곡되기 때문. 미설정국은 get_country_league_grade()의
    # FIFA랭킹 기반 폴백 등급을 그대로 기준으로 삼았다.
    "가나": 0.1177,  # [2026-08 재조정]
    "그리스": 2.0448,  # [2026-08 재조정]
    "나이지리아": 0.206,  # [2026-08 재조정]
    "남아프리카공화국": 0.5887,  # [2026-08 재조정]
    "네덜란드": 0.1761,
    "노르웨이": 0.6005,  # [2026-08 재조정]
    "대한민국": 0.9737,  # [2026-08 재조정]
    "덴마크": 0.1101,  # [2026-08 재조정]
    "독일": 0.113,
    "라트비아": 0.6414,  # [2026-08 재조정]
    "러시아": 0.257,
    "레바논": 0.1264,  # [2026-08 재조정]
    "루마니아": 0.8831,  # [2026-08 재조정]
    "룩셈부르크": 0.3532,  # [2026-08 재조정]
    "리투아니아": 0.7215,  # [2026-08 재조정]
    "말라위": 0.0257,
    "말레이시아": 0.2,
    "멕시코": 0.1541,
    "모로코": 0.2272,  # [2026-08 재조정]
    "몬테네그로": 0.1895,  # [2026-08 재조정]
    "미국": 0.1321,
    "미얀마": 0.1605,  # [2026-08 재조정]
    "베네수엘라": 0.2944,  # [2026-08 재조정]
    "베트남": 0.1766,  # [2026-08 재조정]
    "벨기에": 0.1321,
    "벨라루스": 0.3532,  # [2026-08 재조정]
    "보스니아 헤르체고비나": 0.3159,  # [2026-08 재조정]
    "볼리비아": 0.4421,  # [2026-08 재조정]
    "북마케도니아": 0.2211,  # [2026-08 재조정]
    "북아일랜드": 0.4421,  # [2026-08 재조정]
    "불가리아": 0.471,  # [2026-08 재조정]
    "브라질": 0.0904,  # [2026-08 재조정]
    "사우디아라비아": 200.0,  # [2026-08 재조정]
    "세네갈": 0.1177,  # [2026-08 재조정]
    "세르비아": 0.4869,  # [2026-08 재조정]
    "스웨덴": 0.4869,  # [2026-08 재조정]
    "스위스": 0.0352,
    "스코틀랜드": 0.2114,  # [2026-08 재조정]
    "스페인": 0.1356,
    "슬로바키아": 0.5298,  # [2026-08 재조정]
    "슬로베니아": 0.4121,  # [2026-08 재조정]
    "싱가포르": 0.3208,  # [2026-08 재조정]
    "아랍에미리트": 2.3548,  # [2026-08 재조정]
    "아르메니아": 0.3159,  # [2026-08 재조정]
    "아르헨티나": 0.1761,  # [2026-08 재조정]
    "아이슬란드": 0.471,  # [2026-08 재조정]
    "아일랜드": 0.2944,  # [2026-08 재조정]
    "아제르바이잔": 0.325,
    "알바니아": 0.2649,  # [2026-08 재조정]
    "알제리": 0.4121,  # [2026-08 재조정]
    "에콰도르": 0.4869,  # [2026-08 재조정]
    "오만": 0.4421,  # [2026-08 재조정]
    "오스트리아": 0.1101,  # [2026-08 재조정]
    "요르단": 0.2526,  # [2026-08 재조정]
    "우간다": 0.0514,
    "우루과이": 0.3895,  # [2026-08 재조정]
    "우즈베키스탄": 0.471,  # [2026-08 재조정]
    "우크라이나": 0.1028,
    "웨일스": 0.2526,  # [2026-08 재조정]
    "이라크": 0.3532,  # [2026-08 재조정]
    "이란": 0.7064,  # [2026-08 재조정]
    "이스라엘": 1.4718,  # [2026-08 재조정]
    "이집트": 0.2597,  # [2026-08 재조정]
    "이탈리아": 0.0904,
    "인도": 0.4009,  # [2026-08 재조정]
    "인도네시아": 0.2355,  # [2026-08 재조정]
    "일본": 0.1541,  # [2026-08 재조정]
    "잉글랜드": 0.2623,
    "자메이카": 0.0257,
    "조지아": 0.2944,  # [2026-08 재조정]
    "중국": 1.4718,  # [2026-08 재조정]
    "체코": 0.0837,  # [2026-08 재조정]
    "칠레": 0.8831,  # [2026-08 재조정]
    "카메룬": 0.1177,  # [2026-08 재조정]
    "카타르": 1.6229,  # [2026-08 재조정]
    "코소보": 0.2526,  # [2026-08 재조정]
    "코스타리카": 0.0186,
    "코트디부아르": 0.1472,  # [2026-08 재조정]
    "콜롬비아": 0.4869,  # [2026-08 재조정]
    "콩고 민주 공화국": 0.1264,  # [2026-08 재조정]
    "크로아티아": 0.0385,
    "키프로스": 0.325,
    "태국": 0.2355,  # [2026-08 재조정]
    "튀니지": 0.2944,  # [2026-08 재조정]
    "튀르키예": 0.7045,  # [2026-08 재조정]
    "파나마": 0.145,
    "파라과이": 0.471,  # [2026-08 재조정]
    "페루": 0.471,  # [2026-08 재조정]
    "포르투갈": 0.1761,
    "폴란드": 0.7465,  # [2026-08 재조정]
    "프랑스": 0.0791,
    "핀란드": 0.471,  # [2026-08 재조정]
    "필리핀": 0.1605,  # [2026-08 재조정]
    "헝가리": 1.354,  # [2026-08 재조정]
    "호주": 0.095,
    "홍콩": 0.2406,  # [2026-08 재조정]
}

# ── 나라별 연봉 상한 (COUNTRY_SALARY_CAP, 천원/년) ──────────────────────
# OVR90+ 극소수 탑 선수에서 걸리도록 설정.
# OVR65~85 구간은 COUNTRY_SALARY_MULT × base_year × mult(ovr)로 자연 증가.
# 공식: cap ≈ base × cont_mult × mult(90) (OVR90 수준에서 cap 도달)
COUNTRY_SALARY_CAP = {
    # [2026-08 대규모 재조정, 신민용 제공 실측 데이터 기반] 유저 제공
    # 데이터의 '최고' 열(리그 내 최고 연봉)을 그대로 캡으로 썼다.
    # (D/E/F 등급 국가는 economy._calc_salary가 이 나라별 캡 적용 자체를
    # 건너뛰므로 — 등급 안전망 캡(_salary_cap_table)으로 대신 제어됨 —
    # 여기 넣지 않았다.)
    "가나": 100000,  # [2026-08 재조정]
    "그리스": 675000,  # [2026-08 배치 재조정] 등급 중앙값 대비 3.8배 과대 — p50 12.3억/p90 15.0억/p99 18.4억대로 재조정
    # (B등급 체급은 유지하되 중앙값만 정상화).  # [2026-08 재조정]
    "나이지리아": 200000,  # [2026-08 재조정]
    "남아프리카공화국": 700000,  # [2026-08 재조정]
    "네덜란드": 2500000,
    "노르웨이": 1500000,  # [2026-08 재조정]
    "대한민국": 2000000,  # [2026-08 재조정]
    "덴마크": 1500000,  # [2026-08 재조정]
    "독일": 120000000,  # [2026-08 재조정, 신민용 지적: "유럽 5대리그에서 연봉 3천억이 찍힌다"] 2,050억 -> 1,200억.
    "라트비아": 200000,
    "러시아": 2000000,
    "레바논": 80000,
    "루마니아": 180000,  # [2026-08 배치 재조정] 등급 중앙값 대비 3.2배 과대 — p50 3.1억/p90 3.5억/p99 4.5억대로 재조정.  # [2026-08 재조정]
    "룩셈부르크": 300000,  # [2026-08 재조정]
    "리투아니아": 250000,
    "말라위": 8000,
    "멕시코": 2500000,
    "모로코": 400000,  # [2026-08 재조정]
    "몬테네그로": 150000,
    "미국": 2000000,
    "미얀마": 70000,
    "베네수엘라": 300000,  # [2026-08 재조정]
    "베트남": 200000,  # [2026-08 재조정]
    "벨기에": 2000000,
    "벨라루스": 300000,  # [2026-08 재조정]
    "보스니아 헤르체고비나": 250000,
    "볼리비아": 500000,
    "북마케도니아": 150000,
    "북아일랜드": 250000,
    "불가리아": 500000,  # [2026-08 재조정]
    "브라질": 15000000,  # [2026-08 재조정]
    "사우디아라비아": 380000000,  # [2026-08 재조정, 신민용 지적] 커브 ceil_sal(312,000,000=3,120억, 호날두 실측)이 이 캡(200억)에 눌려 OVR95든 105든 전부 296억으로 평평했다. 커브 상한(OVR95=3,120억)에 맞춰 올려 "3천억은 사우디에서만 가능"이 실제로 성립하게 한다. 캡 자체는 커브 꼬리(OVR100≈3,620억)를 막지 않으면서 그 이상은 잘라내는 절대 상한(3,800억)으로 둔다.
    "세네갈": 80000,  # [2026-08 재조정]
    "세르비아": 2100000,  # [2026-08 재조정]
    "스웨덴": 900000,  # [2026-08 재조정]
    "스위스": 1000000,
    "스코틀랜드": 5750000,  # [2026-08 재조정]
    "스페인": 120000000,  # [2026-08 재조정, 신민용 지적: "유럽 5대리그에서 연봉 3천억이 찍힌다"] 2,050억 -> 1,200억.
    "슬로바키아": 400000,  # [2026-08 재조정]
    "슬로베니아": 300000,  # [2026-08 재조정]
    "싱가포르": 120000,
    "아랍에미리트": 7000000,  # [2026-10] 3.0억→70억: 1부 핵심 외국인 최고 70억(SALARY_CURVE_OVERRIDE UAE 참고). 2부 이하는 LOWER_TIER_SALARY_CAP UAE 항목으로 예전 상한(3.0억×tier비율) 그대로 유지. [2026-09] 2.9억→3.0억: 1부 최고 목표 3.0억(SALARY_CURVE_OVERRIDE UAE 참고)이 잘리지 않게. [2026-08 배치 재조정, C등급 이상치 스캔+percentile 실측 기반] 등급 중앙값(2.0억)
    # 대비 6.2배로 과대 — p50 2.9억/p90 4.4억/p99 5.5억대로 재조정.  # [2026-08 재조정]
    "아르메니아": 250000,
    "아르헨티나": 8000000,  # [2026-08 재조정]
    "아이슬란드": 300000,  # [2026-08 재조정]
    "아일랜드": 200000,  # [2026-08 재조정]
    "알바니아": 200000,  # [2026-08 재조정]
    "알제리": 400000,  # [2026-08 재조정]
    "에콰도르": 800000,  # [2026-08 재조정]
    "오만": 300000,
    "오스트리아": 1500000,  # [2026-08 재조정]
    "요르단": 150000,
    "우간다": 12000,
    "우루과이": 800000,  # [2026-08 재조정]
    "우즈베키스탄": 500000,  # [2026-08 재조정]
    "우크라이나": 1000000,
    "웨일스": 120000,
    "이라크": 300000,  # [2026-08 재조정]
    "이란": 160000,  # [2026-08 배치 재조정] 등급 중앙값 대비 2.4배 과대 — p50 2.8억/p90 3.4억/p99 4.3억대로 재조정.  # [2026-08 재조정]
    "이스라엘": 225000,  # [2026-08 배치 재조정] 등급 중앙값 대비 4.9배 과대 — p50 3.7억/p90 4.4억/p99 5.1억대로 재조정.  # [2026-08 재조정]
    "이집트": 600000,  # [2026-08 재조정]
    "이탈리아": 120000000,  # [2026-08 재조정, 신민용 지적: "유럽 5대리그에서 연봉 3천억이 찍힌다"] 2,050억 -> 1,200억.
    "인도": 500000,
    "인도네시아": 300000,  # [2026-08 재조정]
    "일본": 2100000,  # [2026-08 재조정, 튀르키예와 같은 방식(percentile 실측 →
    # 배율 테스트 → 목표밴드 대비 확인)으로 조정. p50(OVR86)/p75(OVR88)는
    # 원래 캡보다 raw salary가 낮아 캡 자체가 안 걸리므로 배율과 무관하게
    # 그대로 유지됨 — 조정 대상은 p90 이상(OVR91+)뿐이다. ×0.7 적용 시
    # p90≈94억/p95≈102억/p99≈111억로, 튀르키예 확정치(p90=138/p95=150/
    # p99=163억) 대비 약 65~70% 수준에 안착 — J리그가 튀르키예 Süper Lig
    # 보다 이적시장 지출이 낮은 편이라는 상대적 위상에 부합.
    "잉글랜드": 120000000,  # [2026-08 재조정, 신민용 지적: "유럽 5대리그에서 연봉 3천억이 찍힌다"] 2,050억 -> 1,200억.
    "자메이카": 30000,
    "조지아": 300000,  # [2026-08 재조정]
    "중국": 3000000,  # [2026-08 재조정]
    "체코": 1400000,  # [2026-08 재조정]
    "칠레": 220000,  # [2026-08 배치 재조정] 등급 중앙값 대비 2.4배 과대 — p50 3.2억/p90 3.6억/p99 4.7억대로 재조정.  # [2026-08 재조정]
    "카메룬": 100000,  # [2026-08 재조정]
    "카타르": 660000,  # [2026-08 배치 재조정] 등급 중앙값 대비 2.5배 과대 — p50 11.0억/p90 12.7억/p99 14.9억대로 재조정.  # [2026-08 재조정]
    "코소보": 200000,
    "코스타리카": 100000,
    "코트디부아르": 120000,  # [2026-08 재조정]
    "콜롬비아": 1000000,  # [2026-08 재조정]
    "콩고 민주 공화국": 100000,
    "크로아티아": 400000,
    "태국": 300000,  # [2026-08 재조정]
    "튀니지": 300000,  # [2026-08 재조정]
    "튀르키예": 2700000,  # [2026-08 버그수정, 신민용 리포트: "튀르키예가 잉글랜드보다
    # 연봉이 높다"] 기존 37,500,000(375억)은 같은 A등급 동료 국가
    # (네덜란드/포르투갈 25억, 아르헨티나 80억)보다 5~15배 높게 잘못
    # 입력돼 있었다 — SS등급(잉글랜드 2050억)에 근접할 정도로 relief
    # 배율까지 겹쳐 실측(salary_distribution_probe.py)에서 OVR95+ 구간이
    # 잉글랜드를 역전하는 게 확인됐다.
    # [2026-08 2차 조정] 45억(1차 수정치)으로도 여전히 과했다 — ai_players
    # 실측 percentile 기준 "리그 중앙값 선수(OVR86, p50)"가 187억로 나와
    # 튀르키예 경제력 대비 비현실적이었다(percentile은 잉글랜드와 동일한
    # p50인데 절대값만 과함 — scarcity/희소성 문제가 아니라 기본 캡 자체
    # 문제로 확인). ×0.6(27억)로 재조정 — p50 OVR86≈112억, p90 OVR91≈138억
    # 대까지 완화(salary_distribution_probe.py로 재검증 완료).
    "파라과이": 500000,  # [2026-08 재조정]
    "페루": 500000,  # [2026-08 재조정]
    "포르투갈": 1000000,  # [2026-08 배치 재조정] A등급 중앙값(36.6억) 대비 3.2배 과대 — 독일(51억)/스페인(50억)
    # 대비 전체 선수가 2배 이상 비싼 구조였다. p50 54.2억/p90 66.7억/p99 78.5억대로 재조정
    # (A등급 상위권 리그 체급 유지하되 중앙값만 정상화).
    "폴란드": 1500000,  # [2026-08 재조정]
    "프랑스": 120000000,  # [2026-08 재조정, 신민용 지적: "유럽 5대리그에서 연봉 3천억이 찍힌다"] 2,050억 -> 1,200억.
    "핀란드": 400000,  # [2026-08 재조정]
    "필리핀": 70000,
    "헝가리": 250000,  # [2026-08 배치 재조정] 등급 중앙값 대비 4.0배 과대 — p50 3.8억/p90 4.5억/p99 5.2억대로 재조정.  # [2026-08 재조정]
    "호주": 500000,
    "홍콩": 500000,   # [2026-09] 1억→5억: 특급 외국인/스타 연봉 여지(SALARY_CURVE_OVERRIDE 홍콩 참고)
}

# ══════════════════════════════════════════════════════════════
# tier1 전용 OVR→연봉 앵커 커브 (양극화가 심한 6개 리그)
# ══════════════════════════════════════════════════════════════
# 기존 base_year × _salary_ovr_mult 방식은 나라별로 배율(b)만 다르고
# 곡선 형태(최고:최저 배율비)는 공통이라, 리그마다 실제로 다른
# "최고연봉 : 하위권연봉" 비율(EPL 24배, 라리가 93배, 사우디 100배+ 등)을
# 하나의 곡선으로 동시에 재현할 수 없다.
# 그래서 이 6개 리그만 (하위권 OVR, 하위권 연봉) → (월드클래스 OVR, 최고연봉)
# 두 앵커를 직접 지정하고 그 사이를 지수보간(exponential interpolation)한다.
#   floor_ovr/floor_sal : 그 리그에서 뛸 수 있는 일반적인 하위권/로컬 선수 수준
#   ceil_ovr/ceil_sal   : 월드클래스(이적으로 유입되는 최상급 선수 포함) 최고 수준
# 단위: 천원/년. 실제 2024~2025시즌 최고연봉자 기준 역산.
# [2026-07 재조정, 신민용 지적] "메시가 2,000억을 받은 적 있다"는 예시였을
# 뿐, 실제 의도는 S급 이상 리그라면 어디든 극소수 역대급 선수 앞에서는
# 이 정도(~2,000억) 계약이 나올 수 있다는 뜻이다 — 스페인만의 특례가
# 아니라 S/SS급 5개국 전부의 ceil_sal을 2,000억 선으로 통일했다.
# 반대로 사우디는 "리그 수준 대비 유난히 세게 준다"는 게 핵심 특징이라
# (실제 호날두 실측 3,126억), S/SS급 통일 천장(2,000억)보다 사우디가
# 더 높게 유지된다 — "사우디는 등급(A급)은 유럽 5대리그보다 낮은데도
# 최고 연봉만큼은 그 위"라는 지적하신 특성이 그대로 살아있다.
SALARY_CURVE_OVERRIDE = {
    # [2026-08 신설, 신민용 제공 목표 밴드 기준] 대한민국 K1 — 일반 주전
    # 2~5억 / 핵심 선수 5~10억 / 리그 최고급 10~15억 / 초월적 스타
    # 15~20억대. 기존 base_year["B"][1] + 등급캡/국가캡+relief 조합은
    # 실제 K1 선수 OVR 범위(OVR_RANGES["A"][1]=82~94, 특수 재능은 그
    # 이상)에서 목표 밴드보다 몇 배 높은 값(OVR90=45억 등)을 냈다 —
    # base_year 커브 자체가 유럽 빅리그 기준으로 설계돼 있어 한국처럼
    # 좁은 밴드를 의도한 리그엔 안 맞았다. 다른 6개 양극화 리그와 같은
    # 방식(지수보간)으로 전환해 목표 밴드에 정확히 맞춘다.
    # base_ovr=50(실존 범위 밖 외삽용, 유스/후보급 가정치)~
    # floor_ovr=80(K1 최하위 벤치권 근사)~ceil_ovr=99(초월적 스타 상한).
    # [2026-08 재조정] base_sal을 K2 tier2 캡(75,000천원)보다 낮은 값으로
    # 뒀더니 OVR50~70 구간에서 "K2가 K1보다 비싸다"는 역전이 발생했다
    # (실측 salary_distribution_probe.py로 확인). base_sal을 K2 캡보다
    # 확실히 위(150,000천원=1.5억)로 올려 OVR50부터 항상 K1>K2>K3>K4
    # 순서가 유지되도록 재조정.
    "대한민국":       {"base_ovr": 50, "base_sal":    150_000,
                    "floor_ovr": 80, "floor_sal":    250_000, "ceil_ovr": 99, "ceil_sal": 2_000_000},
    # [2026-09 신설, 신민용 확정 — 홍콩 프리미어리그 실측 참고(현지 일반
    # 선수 월 HK$20,000~50,000, 상위 현지 ~HK$60,000, 상위 외국인 월
    # HK$100,000~150,000+, 과거 스타급 HK$300,000~500,000)] 기존 base_year
    # 커브는 OVR 36~52인 홍콩 1부를 2026년 기준 연 0.08~0.15억(월 70만~
    # 130만 원)으로 계산해 실제 프로리그 수준과 동떨어졌다. OVR은 그대로
    # 두고 연봉만 3앵커 지수보간으로 맞춘다(2026년=경제지수 1.0 기준):
    # 일반 선수 0.3~0.8억 / 상위 현지 0.8~1.2억 / 리그 최상위(상위 외국인)
    # ~3억, 그 위는 OVR당 +3% 꼬리. 국가 상한도 1억→5억(특급 외국인/스타).
    "홍콩":           {"base_ovr": 36, "base_sal":     30_000,
                    "floor_ovr": 45, "floor_sal":     80_000, "ceil_ovr": 52, "ceil_sal":   300_000},
    # [2026-09 신설, 신민용 확정 — 2026년(경제지수 1.0) 기준 1부 연봉 목표
    # 최저/평균/최고: 중국 1.5/2.8/5.5억, 카타르 2.5/4.0/6.5억, UAE 1.3/1.8/
    # 3.0억. 2000년 시작 시점엔 경제지수(0.39)가 곱해져 약 39%로 보인다 —
    # 곡선 자체를 2.56배 하지 않는다(경제지수와 이중 적용 방지).] 앵커는
    # 새 월드 1부 실제 OVR 분포(최저/중앙/최고)에 놓고, 실제 _calc_salary
    # 출력(명문 배율 포함)이 목표에 정확히 맞도록 반복 역산한 값이다.
    # 헤드리스 검증(2026): 중국 1.50/2.80/5.50, 카타르 2.50/4.00/6.50,
    # UAE 1.30/1.80/3.00억. 전직 스타(86~89) 베테랑 연봉은 별도 설계 예정 —
    # 지금은 ceil 위 OVR당 +3% 꼬리 + 국가 상한 그대로.
    "중국":           {"base_ovr": 58, "base_sal":    150_000,
                    "floor_ovr": 65, "floor_sal":    271_421, "ceil_ovr": 74, "ceil_sal":   518_868},
    "카타르":          {"base_ovr": 64, "base_sal":    250_000,
                    "floor_ovr": 70, "floor_sal":    394_117, "ceil_ovr": 79, "ceil_sal":   613_208},
    # [2026-10 재조정, 신민용 확정 — 2026년 UAE 프로리그 실제 연봉 참고:
    # 핵심 외국인 30~70억 / 주력 외국인 15~30억 / 아시아쿼터 10~20억 /
    # 자국 선수 3~10억 / 리그 평균 4~8억(비과세)] 위 9월 값(1.3/1.8/3.0억)은
    # 현실보다 몇 배 낮았다. 사우디·카타르처럼 국적 프리미엄 없이 OVR
    # 곡선만으로 맞춘다. 1차안(63→2.8억/73→8.5억/85→65억)은 OVR84가 55억이라
    # "카타르보다 부유하지만 사우디만큼은 아닌 시장"엔 과해서 2차로 낮췄다
    # (신민용 확정 목표, 비명문 기준): OVR64 2.7 / 68 4.2 / 72 6.5 / 76 11.5 /
    # 78 15.5 / 80 21.5 / 82 29.5 / 84 39.0억 — 실제 출력 오차 ±3% 이내.
    # 그 위는 OVR당 +3% 꼬리(OVR99 명문 ≈ 64억), 국가 상한 70억.
    # 카타르(2.5~6.6억, 고연봉이지만 OVR 위쪽이 평평)는 기준선으로 그대로 둔다.
    # 2027년 1M 세이브 UAE 1부 312명에 2026년 기준 적용 실측: 평균 6.65억,
    # 자국 p10/중앙/p90 2.4/4.7/8.0억, 외국인 중앙/p90/최고 7.6/21.5/24.9억.
    # 2부/3부는 손대지 않음(LOWER_TIER_SALARY_CAP의 UAE 항목 참고).
    # 이적료는 "연봉의 1배 이상" 하한 때문에 OVR83 이하에선 연봉과 같아진다.
    "아랍에미리트":      {"base_ovr": 64, "base_sal":    270_000,
                    "floor_ovr": 72, "floor_sal":    650_000, "ceil_ovr": 84, "ceil_sal": 3_900_000},
    # 호날두(알 나스르) 사례처럼 PIF 지원 4대 클럽 슈퍼스타는 초고액,
    # 그 외 사우디 로컬/하위팀 선수는 유럽 중소리그 수준으로 낮음.
    # [2026-07 수정, 실측 데이터] 호날두(알 나스르) 2025-27 계약 실측 —
    # Capology 기준 연 €208.4M(약 3,126억원) → OVR100. 벤제마(알 힐랄) 연
    # €122.4M(약 1,836억원)은 OVR99 근방에서 곡선상 자연스럽게 나오도록
    # ceil_ovr을 100으로 옮겼다(전엔 99=호날두라서 벤제마 자리가 없었음).
    # [2026-07 재조정, 신민용 실측 순위표 기준] 기존 floor_ovr=77/floor_sal=75만은
    # 사우디 A급 평균 OVR(88 안팎)에서 이미 1,340만(천원)까지 치솟아 스페인·
    # 이탈리아·독일보다도 높은 "연봉 2위"가 나왔다(실측은 5위 — 독일 밑,
    # 프랑스 위). floor_ovr을 90급 근처(오일머니 슈퍼스타 영입이 본격화되는
    # 지점)로 밀어 올리고 floor_sal도 그에 맞춰 상향 — "로컬/준수한 선수는
    # 유럽 중위권 수준, 호날두급 초특급만 로날두 실측(3,126억)에 근접"이라는
    # 원래 의도는 유지하면서, A급 평균 OVR 구간의 연봉만 낮췄다.
    # [2026-08 재조정, 신민용 제공 실측 데이터 반영] base_sal을 150,000→
    # 289,024로 상향 — OVR65(A급 평균 기준 앵커)에서 목표 평균 연봉(8억)이
    # 나오도록 역산. floor/ceil(호날두·벤제마 실측 앵커)은 그대로 유지.
    # [2026-08 재조정, 신민용 지적: "사우디는 애초에 OVR100인 선수가 가지
    # 않는다 — OVR95 정도가 3,120억을 받는 게 맞다"] 호날두 실측 앵커
    # (연 €208.4M ≈ 3,126억)를 OVR100이 아니라 OVR95에 붙인다. 실제로
    # 사우디에 오는 슈퍼스타는 유럽 전성기를 지난 30대 중후반이라 게임
    # OVR로도 90대 중반이 상한선이지, 100짜리가 오지 않는다 — 예전처럼
    # 3,120억을 OVR100에 붙여두면 사우디 리그에서 실제로 나오는 OVR 구간
    # (90대 초중반)의 연봉이 그 앵커에 비해 통째로 저평가됐다.
    # ceil 위(OVR96+)는 위 salary_curve_value의 완만한 꼬리(+3%/OVR)를
    # 타므로 OVR100 ≈ 3,620억 — "100이라고 4천억·5천억을 받진 않는다".
    # floor_ovr도 92 → 88로 내렸다: ceil만 100→95로 당기면 오일머니 구간이
    # 92~95 단 3포인트에 압축돼 OVR 1 차이가 연봉 3.5배가 되는 절벽이 생긴다
    # (OVR94 897억 → OVR95 3,123억). 88~95로 7포인트에 걸쳐 펴서 기울기를
    # 절반 이하로 낮췄다. OVR88 이하(로컬/평범한 영입)는 여전히 유럽 중위권
    # 수준(20~30억대)이라 "사우디 리그 평균 연봉이 유럽 5대리그를 역전"하는
    # 예전 문제도 재발하지 않는다.
    # ceil_sal은 "실측 3,126억 그 자체"가 아니라 그 *직전 값*이다 — 사우디는
    # COUNTRY_FOOTBALL_HEAT가 높아서 prestige_salary_mult가 모든 자국 클럽에
    # 일률적으로 ×1.48을 얹는다(_calc_salary의 _apply_prestige). 211,000,000
    # × 1.48 ≈ 3,123억이라 알 나스르 소속 OVR95가 정확히 호날두 실측에
    # 떨어진다. 여기에 3,126억을 그대로 박아두면 실제 지급액이 4,600억이 된다.
    "사우디아라비아": {"base_ovr": 50, "base_sal": 289_024,
                    "floor_ovr": 88, "floor_sal":  2_000_000, "ceil_ovr": 95, "ceil_sal": 211_000_000},
    # 홀란드(맨시티) 약 505억(£27.3M 실측) — floor_sal(로테이션급)은 실측
    # 그대로 두되, ceil_sal(역대급 최상단)은 아래 S급 통일 천장(2,000억)과
    # 맞춘다. floor_ovr을 S등급(스페인 등)과 같은 도메인(86)으로 맞춰서
    # 예전에 도메인이 달라 생겼던 SS<S 역전 버그도 계속 방지된다.
    # [2026-07 신설] base_sal=40만(4억) — EPL 최하위/유망주급 실측(연 2~5억대,
    #   Capology/FootyStats 하위권 확인) 반영. floor_sal(25억=로테이션급)까지
    #   자연스럽게 상승.
    # [2026-08 재조정, 신민용 지적: "유럽 5대리그에서 연봉이 3천억씩 찍힌다 —
    #  3천억 이상은 사우디 같은 곳에서나 가능한 금액이다(이적료와는 별개로)"]
    #  아래 5대리그의 ceil_sal(OVR100 = 역대급 선수)을 2,000억 → 1,000억으로
    #  내리고, COUNTRY_SALARY_CAP(절대 상한)을 2,050억 → 1,200억으로 맞췄다.
    #  기존 2,000억 앵커는 "메시 바르셀로나 계약 €138M"이었는데, 그건 보너스·
    #  이미지권·사이닝피까지 다 합친 총액이라 순수 연봉 앵커로는 과대했다.
    #  실측 최상위 주급(홀란드 약 500억, 음바페 약 470억) 기준으로 보면
    #  OVR100 = 1,000억도 이미 "역대 최고 대우"에 해당한다.
    #  1,200억 절대 상한은 명문 프리미엄·팀 체급·시대 배율·신급(god) 재능을
    #  전부 곱한 뒤에 씌워진다(economy._calc_salary 참고) — 즉 유럽에서는
    #  어떤 조합으로도 3천억이 나올 수 없고, 3천억대는 사우디
    #  (SALARY_CURVE_OVERRIDE + CAP 모두 3,120억, 호날두 실측)에서만 나온다.
    "잉글랜드":       {"base_ovr": 50, "base_sal":    400_000,
                    "floor_ovr": 90, "floor_sal":  2_500_000, "ceil_ovr": 100, "ceil_sal": 100_000_000},
    # 음바페(레알) 약 467억. 라리가 샐러리캡 제도로 하위권은 3~7억 수준.
    # [2026-07 재조정] 메시가 바르셀로나 시절 실제로 연 €138M(변동분 포함
    # 최대 $168.5M, 약 2,000억원) 계약을 받은 적이 있다(2021년 El Mundo
    # 유출 계약서 확인, 역대 스포츠 최고액 계약으로 알려짐) — 이 실측치를
    # S급 공통 "역대급 선수" 천장의 기준값으로 삼았다.
    "스페인":         {"base_ovr": 50, "base_sal":    270_000,
                    "floor_ovr": 87, "floor_sal":    500_000, "ceil_ovr": 100, "ceil_sal": 100_000_000},
    # 케인(바이에른) 약 370억. 50+1룰로 하위권도 아주 낮진 않음(4~8억).
    # [2026-07 신설] base_sal=28만 — 분데스리가 50+1룰 특성상 하위권도 완전
    #   바닥은 아님. ceil_sal은 S급 통일 천장(1,000억).
    "독일":           {"base_ovr": 50, "base_sal":    280_000,
                    "floor_ovr": 88, "floor_sal":    600_000, "ceil_ovr": 100, "ceil_sal": 100_000_000},
    # 블라호비치(유벤) 약 180억. 유벤/인테르/밀란 외 로테이션은 3~6억.
    # [2026-07 신설] base_sal=12만 — 세리에A는 상위 3강 외 스쿼드 편차가 큼.
    #   ceil_sal은 S급 통일 천장(1,000억).
    "이탈리아":       {"base_ovr": 50, "base_sal":    120_000,
                    "floor_ovr": 87, "floor_sal":    450_000, "ceil_ovr": 100, "ceil_sal": 100_000_000},
    # 뎀벨레/마르키뉴스(PSG) 약 180~220억. PSG 제외 17개 팀은 1.5~3억 수준.
    # [2026-07 신설] base_sal=7만 — 리그앙은 PSG 제외하면 유럽 5대리그 중
    #   가장 편차 큰 축(하위권 매우 낮음). ceil_sal은 S급 통일 천장(1,000억)
    #   — PSG(카타르 자금)라면 역대급 선수에게 이 정도도 가능하다고 봄.
    "프랑스":         {"base_ovr": 50, "base_sal":     70_000,
                    "floor_ovr": 87, "floor_sal":    225_000, "ceil_ovr": 100, "ceil_sal": 100_000_000},
}

def salary_curve_value(country: str, ovr: int) -> int:
    """SALARY_CURVE_OVERRIDE 적용 국가의 tier1 연봉(천원) 계산.
    [2026-07 재설계] base→floor→ceil 세 앵커를 2구간 지수보간으로 잇는다
    (예전엔 floor 밑을 전부 flat 처리해 약한 선수와 로테이션급 선수가
    똑같은 연봉을 받는 문제가 있었다). base_ovr 미만은 base 구간과 같은
    비율로 외삽(완전히 0으로 꺼지진 않되 계속 하락).

    [2026-08 재설계, 신민용 지적: "사우디는 애초에 OVR100인 선수가 가지
    않는다 — OVR95 정도가 3,120억을 받는 게 맞고, 그렇다고 OVR100이
    4천억·5천억을 받는 것도 아니다"] 예전엔 ceil_ovr 초과를 floor~ceil
    구간과 *같은 비율*로 외삽했다. 그 구간은 "로테이션급 → 역대급"을
    잇는 가장 가파른 구간(사우디는 5 OVR에 62배)이라, 그 기울기를 그대로
    연장하면 ceil을 몇 포인트만 넘어도 값이 조 단위로 폭발했다(실제로는
    COUNTRY_SALARY_CAP이 그걸 잘라내면서 ceil 위가 통째로 평평해졌다).
    ceil_ovr은 이미 "이 리그가 줄 수 있는 최고 대우" 지점이므로, 그 위는
    가파른 상승이 아니라 완만한 꼬리(OVR당 +3%)로 잇는다 — 평평해지지도
    않고(이 코드베이스가 반복해서 고쳐온 평탄화 버그 방지), 그렇다고
    ceil의 몇 배로 튀지도 않는다. 나라별로 다르게 하고 싶으면
    SALARY_CURVE_OVERRIDE에 "tail_per_ovr"를 넣으면 된다.
    """
    a = SALARY_CURVE_OVERRIDE.get(country)
    if not a:
        return None
    hi_o, hi_s = a["ceil_ovr"], a["ceil_sal"]
    mid_o, mid_s = a["floor_ovr"], a["floor_sal"]
    if ovr > hi_o:
        return max(0, int(hi_s * (a.get("tail_per_ovr", 1.03) ** (ovr - hi_o))))
    if "base_ovr" in a:
        lo_o, lo_s = a["base_ovr"], a["base_sal"]
        if ovr <= mid_o:
            # base~floor 구간(또는 그 아래로 외삽) — 약한/유망주급에서
            # 로테이션급으로 자연스럽게 상승.
            frac = (ovr - lo_o) / (mid_o - lo_o)
            val = lo_s * (mid_s / lo_s) ** frac
        else:
            frac = (ovr - mid_o) / (hi_o - mid_o)
            val = mid_s * (hi_s / mid_s) ** frac
    else:
        # base_ovr이 없는(하위 호환) 나라는 기존 방식 그대로.
        frac = max(0.0, (ovr - mid_o) / (hi_o - mid_o))
        val = mid_s * (hi_s / mid_s) ** frac
    return max(0, int(val))


# [버그수정] SALARY_CURVE_OVERRIDE는 tier1만 재계산하는데, 2부 이하는 예전
# base_year/등급캡(S=200억) 그대로 남아있어서 "1부 최저(잉글랜드 20억)보다
# 2부가 훨씬 높게(170억+) 나오는" 역전이 발생했다. 실제로도 1부>2부가
# 항상 성립해야 하므로, 이 6개국의 2부 이하에는 별도 낮은 안전캡을 건다.
# ※ 각 나라 tier1 floor_sal(SALARY_CURVE_OVERRIDE)보다 반드시 낮게 잡아야
#   "1부 최저 OVR"과 "2부 최고"가 겹쳐도 역전이 안 생긴다.
# [버그수정 2026-07, 신민용 지적: "SS급 2부에서 OVR100 선수한테 1.2억밖에
# 안 준다"] 이 캡이 원래 '단일 flat값'이라 tier 2/3/4/5를 전부 똑같은
# 값으로 눌렀다 — base_year["SS"][2]*_salary_ovr_mult(100)(=163배)처럼
# OVR이 높으면 uncapped 값이 조 단위까지 치솟는 걸 막으려던 안전망인데,
# 그 안전망 자체가 "tier1 최저보다 낮게"라는 목적에만 맞춰져 있어서 2부
# (챔피언십급 — 세계 최고 리그 바로 아래, 명백히 프로 상위권)와 5부(세미
# 프로급)가 완전히 똑같은 상한을 받는 문제가 있었다. 그 결과 OVR100 같은
# 역대급 선수가 2부에 있어도 5부 선수와 동일한 연봉 상한에 눌려버렸다.
# tier1의 floor_sal(로테이션급 실측 앵커) 대비 비율로 tier별 상한을 다시
# 나눠서, tier2>tier3>tier4>tier5 순서를 지키면서도 각 tier 안에서 OVR
# 차이가 여전히 의미 있게 반영되게 한다(tier1 floor_sal 밑으로는 항상
# 유지 — tier1과의 역전은 그대로 방지).
LOWER_TIER_SALARY_CAP = {
    "잉글랜드":       {2: 1_500_000, 3:   625_000, 4:   250_000, 5:   100_000},
    "스페인":         {2:   300_000, 3:   125_000, 4:    50_000, 5:    20_000},
    "독일":           {2:   360_000, 3:   150_000, 4:    60_000, 5:    24_000},
    "이탈리아":       {2:   270_000, 3:   112_500, 4:    45_000, 5:    18_000},
    "프랑스":         {2:   135_000, 3:    56_250, 4:    22_500, 5:     9_000},
    "사우디아라비아": {2:   450_000, 3:   187_500, 4:    75_000, 5:    30_000},
    # [2026-08 신설] 대한민국 K1이 SALARY_CURVE_OVERRIDE로 전환되면서
    # tier1 최저치가 2.5억(250,000천원)으로 내려갔다 — 기존
    # LOWER_LEAGUE_SALARY_OVERRIDE(K2=701,988천원 등)를 그대로 두면
    # "2부 최저가 1부 최저보다 높다"는 역전이 생긴다. 위 실측(salary_
    # distribution_probe.py)에서 확인된 자연스러운 tier 비율(K1 대비
    # K2 30.3% / K3 13.6% / K4 5.2%)을 새 K1 floor_sal(250,000)에 그대로
    # 적용해 역전 없이 이어지게 한다.
    "대한민국":       {2:    75_000, 3:    34_000, 4:    13_000},
    # [2026-10 신설] UAE 1부 연봉 재조정으로 COUNTRY_SALARY_CAP이 3억→70억이
    # 되면서, 2부 이하에 쓰이던 tier 비율 캡(3억×0.35/0.15/0.06/0.025)이
    # 같이 풀려 2부 평균이 1.27억→3.0억으로 따라 올라가 버렸다. 이번 조정은
    # 1부만 대상이라 2부 이하는 예전 캡 값을 그대로 고정한다(결과 동일).
    "아랍에미리트":   {2:   105_000, 3:    45_000, 4:    18_000, 5:     7_500},
}


# ── 나라×tier 연봉 오버라이드 (base_year 천원/년 직접 지정) ───────────────
# LEAGUE_WEALTH_OVERRIDE가 나라 전체 부유도를 조정한다면,
# 이 테이블은 특정 나라의 특정 부(tier)만 핀포인트로 조정한다.
# _calc_salary에서 wealth 결정 후, 이 테이블이 있으면 base_year를 덮어씀.
#
# base 수치 기준: OVR50 기준 ×0.25 = 실제 월급 (아래 주석은 OVR50 기준 월급)
LOWER_LEAGUE_SALARY_OVERRIDE = {
    # [2026-08 대규모 재조정, 신민용 제공 실측 데이터 기반] tier(부) 값은
    # 유저가 제공한 리그별 평균 연봉표에 실제 _calc_salary로 이진탐색해
    # 정확히 맞춘 base(천원/년)다. 기존 tier4/5 오버라이드가 있던 나라는
    # 그대로 보존했다(이번 데이터는 tier1~3만 제공됨). 단, 사우디아라비아
    # 는 SPECIAL_SALARY_COUNTRIES라 이 테이블 자체가 적용되지 않는다
    # (economy._calc_salary가 is_special이면 override 조회를 건너뜀).
    "가나": {2: 46800, 3: 40084},  # [2026-08 재조정]
    "그리스": {2: 467992, 3: 200416},  # [2026-08 재조정]
    "나이지리아": {2: 70198, 3: 50104},  # [2026-08 재조정]
    "남아프리카공화국": {2: 175498, 3: 100208},  # [2026-08 재조정]
    "네덜란드": {3: 26411, 4: 15898, 5: 4769},
    "노르웨이": {2: 292496, 3: 200416},  # [2026-08 재조정]
    "대한민국": {2: 701988, 3: 400832, 4: 16000},  # [2026-08 재조정]
    "덴마크": {2: 140600, 3: 99368, 4: 13900},  # [2026-08 재조정]
    "독일": {3: 108027, 4: 44019, 5: 31797},
    "라트비아": {2: 87748, 3: 70146},  # [2026-08 재조정]
    "레바논": {2: 46800},  # [2026-08 재조정]
    "루마니아": {2: 292496, 3: 200416},  # [2026-08 재조정]
    "룩셈부르크": {2: 116998, 3: 80166},  # [2026-08 재조정]
    "리투아니아": {2: 105298, 3: 70146},  # [2026-08 재조정]
    "멕시코": {3: 8803, 4: 1987},
    "모로코": {2: 146248, 3: 100208, 4: 5560},  # [2026-08 재조정]
    "몬테네그로": {2: 87748, 3: 70146},  # [2026-08 재조정]
    "미국": {4: 0},
    "미얀마": {2: 35100},  # [2026-08 재조정]
    "베네수엘라": {2: 87748, 3: 70146},  # [2026-08 재조정]
    "베트남": {2: 58500},  # [2026-08 재조정]
    "벨기에": {3: 15733, 4: 9265, 5: 4959},
    "벨라루스": {2: 146248, 3: 100208},  # [2026-08 재조정]
    "보스니아 헤르체고비나": {2: 116998, 3: 100208},  # [2026-08 재조정]
    "볼리비아": {2: 87748, 3: 70146},  # [2026-08 재조정]
    "북마케도니아": {2: 87748, 3: 70146},  # [2026-08 재조정]
    "북아일랜드": {2: 204746, 3: 200416},  # [2026-08 재조정]
    "불가리아": {2: 175498, 3: 120250},  # [2026-08 재조정]
    "브라질": {2: 301286, 3: 231860, 4: 7942, 5: 4959},  # [2026-08 재조정]
    "사우디아라비아": {2: 1, 3: 5000000},  # [2026-08 재조정]
    "세네갈": {2: 46800, 3: 40084, 4: 2366},  # [2026-08 재조정]
    "세르비아": {2: 233996, 3: 150312},  # [2026-08 재조정]
    "스웨덴": {2: 350994, 3: 300624, 4: 11120},  # [2026-08 재조정]
    "스위스": {2: 49000, 3: 23334, 4: 11120},
    # [버그수정] 2부(152652)가 3부(443846)보다 싼 값으로 뒤집혀 있었다 —
    # 이 파일의 다른 84개국은 전부 "부수가 낮을수록 연봉도 낮음"인데
    # 스코틀랜드만 유일하게 역전(신민용 리포트: "2번 강등당한 선수의
    # 재계약 제시액이 200만원까지 떨어졌다" — tier4엔 오버라이드가 아예
    # 없어 그 자체도 매우 낮지만, tier2/3 역전도 같이 원인). tier 키에
    # 값이 서로 바뀌어 들어간 단순 오기로 보고 2↔3 값을 맞바꿔 원래
    # 패턴(2부>3부)으로 복원.
    "스코틀랜드": {2: 443846, 3: 152652},  # [2026-08 재조정, 2026-08 버그수정: tier값 역전 교정]
    "스페인": {3: 40510, 4: 22009, 5: 15898},
    "슬로바키아": {2: 204746, 3: 150312},  # [2026-08 재조정]
    "슬로베니아": {2: 146248, 3: 100208},  # [2026-08 재조정]
    "싱가포르": {2: 46800},  # [2026-08 재조정]
    "아랍에미리트": {2: 467992, 3: 300624},  # [2026-08 재조정]
    "아르메니아": {2: 105298, 3: 70146},  # [2026-08 재조정]
    "아르헨티나": {2: 200858, 3: 165614, 4: 5294, 5: 3967},  # [2026-08 재조정]
    "아이슬란드": {2: 204746, 3: 150312},  # [2026-08 재조정]
    "아일랜드": {2: 116998, 3: 80166},  # [2026-08 재조정]
    "알바니아": {2: 105298, 3: 70146},  # [2026-08 재조정]
    "알제리": {2: 146248, 3: 100208},  # [2026-08 재조정]
    "에콰도르": {2: 233996, 3: 150312},  # [2026-08 재조정]
    "오만": {2: 116998},  # [2026-08 재조정]
    "오스트리아": {2: 140600, 3: 99368, 4: 8340},  # [2026-08 재조정]
    "요르단": {2: 87748},  # [2026-08 재조정]
    "우루과이": {2: 233996, 3: 150312, 4: 2117},  # [2026-08 재조정]
    "우즈베키스탄": {2: 146248, 3: 80166},  # [2026-08 재조정]
    "웨일스": {2: 116998, 3: 80166},  # [2026-08 재조정]
    "이라크": {2: 116998},  # [2026-08 재조정]
    "이란": {2: 175498, 3: 100208, 4: 13000},  # [2026-08 재조정]
    "이스라엘": {2: 350994, 3: 200416},  # [2026-08 재조정]
    "이집트": {2: 116998, 3: 80166},  # [2026-08 재조정]
    "이탈리아": {3: 27006, 4: 13205, 5: 7949},
    "인도": {2: 70198, 3: 50104},  # [2026-08 재조정]
    "인도네시아": {2: 70198},  # [2026-08 재조정]
    "일본": {2: 241030, 3: 132492, 4: 13000},  # [2026-08 재조정]
    "잉글랜드": {3: 202550, 4: 132058, 5: 79494},
    "조지아": {2: 116998, 3: 100208},  # [2026-08 재조정]
    "중국": {2: 350994, 3: 200416},  # [2026-08 재조정]
    "체코": {2: 120514, 3: 82808},  # [2026-08 재조정]
    "칠레": {2: 233996, 3: 150312},  # [2026-08 재조정]
    "카메룬": {2: 46800, 3: 40084},  # [2026-08 재조정]
    "카타르": {2: 467992},  # [2026-08 재조정]
    "코소보": {2: 87748, 3: 70146},  # [2026-08 재조정]
    "코트디부아르": {2: 58500, 3: 50104},  # [2026-08 재조정]
    "콜롬비아": {2: 233996, 3: 150312, 4: 2780},  # [2026-08 재조정]
    "콩고 민주 공화국": {2: 46800, 3: 40084},  # [2026-08 재조정]
    "크로아티아": {2: 19000, 3: 9440, 4: 5294},
    "태국": {2: 70198, 3: 60124},  # [2026-08 재조정]
    "튀니지": {2: 87748, 3: 70146},  # [2026-08 재조정]
    "튀르키예": {2: 301286, 3: 198738},  # [2026-08 재조정]
    "파라과이": {2: 146248, 3: 100208},  # [2026-08 재조정]
    "페루": {2: 116998, 3: 70146},  # [2026-08 재조정]
    "포르투갈": {3: 33014, 4: 23848, 5: 5962},
    "폴란드": {2: 409494, 3: 300624},  # [2026-08 재조정]
    "프랑스": {3: 33758, 4: 19808, 5: 13911},
    "핀란드": {2: 204746, 3: 150312},  # [2026-08 재조정]
    "필리핀": {2: 35100},  # [2026-08 재조정]
    "헝가리": {2: 233996, 3: 150312},  # [2026-08 재조정]
    "홍콩": {2: 250000},  # [2026-09] 40950→250000: 2026년 2부 0.03억→약 0.20억(최저·평균 0.20, 최고 0.21 — 1부 0.79억과 격차 완화, 세미프로 월 170만 원 안팎). 2부 연봉은 등급 상한(약 0.21억)에 걸려 OVR별 차이가 거의 없다. [2026-08 재조정]
}

# ── 나라별 연봉 "바닥값"(실제 최저연봉/평균 실측 기준, 천원/년) ──────────
# [2026-07 신설, 실측 데이터 기반] 위 LOWER_LEAGUE_SALARY_OVERRIDE는 base_year를
# 지정할 뿐이라, calc_ovr 커브가 낮은 OVR 구간에서 워낙 가파르게 깎아내려서
# (예: OVR40~50 구간) 실제 리그의 법적/관행적 최저 대우보다도 한참 낮은 값이
# 나오는 경우가 있었다. 특히 대한민국 K4리그는 대한축구협회 규정상
# 연봉단위 계약 시 법정 최저연봉이 2천만원으로 못박혀 있는데(namu.wiki
# "K4리그/규정" 확인), 기존 계산식은 OVR55에서도 483만원 수준으로 나와
# 법정 최저치의 1/4에도 못 미쳤다. 스페인도 RFEF(3~5부) 각 리그별로
# 실제 계약 관행 최저치가 웹에 보고돼 있다(1부 RFEF 2~3.5만유로,
# 2부 RFEF 월1.2~2.5천유로, 3부 RFEF 월300~800유로 등 — futboljobs.com,
# osdcsports.com 등 확인). 이 값들을 실측 기준으로 별도 "바닥"으로 두고,
# _calc_salary가 계산한 값이 이 바닥보다 낮을 때만 끌어올린다(절대 깎지
# 않음 — 이미 바닥보다 높은 고OVR 선수 연봉엔 전혀 영향 없음).
# [주의] 이 목록은 실측 데이터를 확보한 나라만 우선 채워뒀다 — 나머지
# 나라는 기존 로직(LOWER_LEAGUE_SALARY_OVERRIDE + 등급별 안전 바닥)을
# 그대로 쓴다. 다른 나라도 구체적 실측 근거가 있으면 여기에 추가하면 된다.
LOWER_LEAGUE_SALARY_FLOOR = {
    "대한민국": {
        1: 45_000,   # K리그1: K4 법정최저(2천만원)보다는 확실히 위 — 톱리그 백업 선수도
                     #         세미프로 리그 법정 최저보다는 벌어야 함(안전망 성격)
        2: 35_000,   # K리그2: K3보다 위, K1보다 아래
        3: 25_000,   # K3리그: 세미프로지만 20명+ 연봉계약 의무(나무위키 확인)
        4: 20_000,   # K4리그: 대한축구협회 규정상 법정 최저연봉 2천만원 (실측 확정값)
    },
    "스페인": {
        # 2부(Segunda División) 법정 최저 9.1~9.3만유로/년 (2023~24 협약) ×약1,500원/유로
        2: 137_000,
        # 3부(Primera RFEF) 법정 최저 2~3.5만유로/년(구단 매출 규모별) → 평균값 기준
        3: 45_000,
        # 4부(Segunda RFEF) 공식 최저는 없으나 실보고 월1.2~2.5천유로 평균
        4: 25_000,
        # 5부(Tercera RFEF) 지역리그, 실보고 월300~800유로 평균(완전 무급 구단도 있음 — 이건 평균 기준)
        5: 8_000,
    },
    # [2026-07 신설, 실측 데이터] 나이지리아 NPFL — 2026/27 시즌부터 전 선수
    # 법정 최저월급 2백만나이라(약 22만원×0.9환산 아님, 나이라/원 환율
    # 약 0.9원/나이라 기준 연 약 2,160만원) 시행 확정(2주 전 발표, NSC·NFF
    # 승인). 기존 평균은 월 38~42만나이라(연 약 410~453만원) 수준이었다.
    "나이지리아": {1: 21_600},
}

# ════════════════════════════════════════════════════════════════
# [기능1] 이적 오퍼 맥락 시스템 — 역할 / 감독 관심도 / 구단 야망 / 계약 옵션
# ════════════════════════════════════════════════════════════════

# 오퍼 역할: 입단 후 기대 출전 + 벤치 확률 보정 + 감독관계 초기값 보정
#   bench_mult : 벤치 확률에 곱(주전일수록 낮음)
#   rel_init   : 입단 시 manager_relation 초기값 (주전 보장일수록 높음)
#   ovr_gap_pref : 이 역할이 뜨기 위한 (팀평균OVR - 내OVR) 선호 구간
# [2026-11-16 개편, 신민용 확정 — C] 오퍼·계약 역할 = 그 팀에 입단했을 때의 실제 팀 역할(역할 7단계, formation_logic.
# compute_squad_roles — game_engine.my_offer_role). 오퍼로 나오는 역할은 OFFER_ALLOWED_ROLES뿐이고, 대기·전력외는
# 재계약 등 기존 데이터 호환용 값만 둔다. 옛 역할 이름은 LEGACY_CONTRACT_ROLE로 한 곳에서 대응(normalize_contract_role).
OFFER_ROLES = {
    "핵심":     {"bench_mult": 0.40, "rel_init": 65, "press": 1.25, "desc": "팀의 핵심 선수로 기용"},
    "주전":     {"bench_mult": 0.45, "rel_init": 62, "press": 1.20, "desc": "주전으로 기용"},
    "준주전":   {"bench_mult": 0.85, "rel_init": 52, "press": 1.00, "desc": "주전 바로 다음 자원 — 경쟁을 통한 주전 도전"},
    "로테이션": {"bench_mult": 1.25, "rel_init": 48, "press": 0.85, "desc": "로테이션 자원"},
    "유망주":   {"bench_mult": 1.40, "rel_init": 55, "press": 0.70, "desc": "미래를 보고 육성"},
    "대기":     {"bench_mult": 1.60, "rel_init": 45, "press": 0.75, "desc": "대기 자원"},
    "전력외":   {"bench_mult": 2.00, "rel_init": 42, "press": 0.60, "desc": "전력 외 자원"},
}
OFFER_ALLOWED_ROLES = ("핵심", "주전", "준주전", "로테이션", "유망주")   # 대기·전력외 역할 팀은 오퍼하지 않는다

# ── [2026-11-16 신설, 신민용 확정 — 오퍼 발생 재설계 O-1] ───────────────────────────────────────────────
# 원칙: "선수의 능력은 영입할 이유이지 오퍼를 보장하는 자격이 아니다."
#   ① 관심  : 구단마다 오퍼 창 1회에 한 번, "이 선수를 알고 원하는가"를 확률로 추첨한다(전용 난수 — 해시).
#             OVR은 관심 산식에 들어가지 않는다. 프로 = 노출(활약·명성·국대·리그 근접도), 첫 입단 = 스카우팅(재능·나이).
#   ② 적합성: 팀 평균 하한·정원 만석·역할(대기·전력외면 불가) — OVR은 여기서만 쓴다(역할 계산 = C의 my_offer_role).
#   ③ 연결  : 관심 구단 중 실제 오퍼까지 가는 비율. O-1에서는 에이전트와 무관하게 '없음' 값으로 고정(O-2에서 등급별).
# 고정 개수(첫 입단 16·소속 12)·첫 입단 국내 보장·오퍼 창 확률 게이트(_offer_probability)·OVR 마진 상한·OVR 기반
# 리그 등급대/부수 가중치는 쓰지 않는다. 오퍼가 0개면 창이 뜨지 않는다(무소속 입단 창은 직접 지원만).
O1_REL_BASE = {                 # 프로 선수 — 내 리그와 구단의 관계별 관심 기본값(오퍼 창 1회, 구단 1개)
    "same_league": 0.20,        # 같은 리그
    "same_country_1": 0.10,     # 같은 나라, 부수 차이 1 이하(다른 리그)
    "same_country_2p": 0.04,    # 같은 나라, 부수 차이 2 이상 / 내 국적 나라(지금 리그 나라가 아닐 때)
    "same_continent": 0.004,    # 같은 대륙
    "other": 0.001,             # 다른 대륙
}
# [2026-11-21 신설, 신민용 확정 — 리그 노출도(A)·하위 리그 관심 감소(B)] 리그 수준 = 리그 등급을 부수만큼 한 단계씩
# 내린 값(game_engine._gate_grade_for_tier — 분데스 1부 S, 2부 A, K리그1 C 등). OVR은 쓰지 않는다(관심 = 발견 단계).
# 이 계산에서만 SS(EPL)는 S와 같은 등급으로 본다 — EPL 1부 = 다른 빅리그 1부(S), 챔피언십 = 다른 빅리그 2부(A).
#   A: 내 리그 수준이 SS/S·A·B이면, 나와 같은 수준 이상 리그의 해외 구단(관계 same_continent·other) 관심에 배율.
#   B: 내 리그 수준보다 낮은 리그 구단의 관심은 한 단계 아래마다 ×O1_LOWER_LEVEL_STEP_MULT(모든 관계 — 막지는 않고 빈도만 줄인다).
O1_VIS_MULT = {"SS": 10.0, "S": 10.0, "A": 4.0, "B": 2.0}
O1_VIS_RELS = ("same_continent", "other")
# [2026-11-21 신설, 신민용 확정] 같은 나라(지금 뛰는 리그의 나라 — 국적 나라와 구분) 하위 리그 구단은 B 대신 이 값을
# 한 단계마다 곱한다. 분데스 1부 선수 → 독일 2부 ×0.10, 3부 ×0.01. 같은 리그·다른 나라 하위 리그(B)·A는 그대로.
O1_SAME_COUNTRY_LOWER_STEP_MULT = 0.10
O1_LOWER_LEVEL_STEP_MULT = 0.3   # 2026-11-21 통합 실험 1차 조정(0.5 → 0.3): 시나리오①(OVR90·B) 하위 리그 비중 0.39·0.36 > 0.30 기준
# [2026-11-21 신설, 신민용 확정 — 만석 예외(C)] 26명 고정 리그 만석 팀은 입단 후 역할(my_offer_role — 방출 판단 포함
# 입단 처리와 같은 계산)이 이 역할이면 자리를 비워 제안한다. 기존 "팀 평균 + OFFER_STAR_FULL_BYPASS_GAP" 조건은
# 프로 이적 오퍼에서 폐기(첫 입단 FJ2는 이번 범위 밖이라 기존 조건 그대로).
O1_FULL_BYPASS_ROLES = ("핵심", "주전")
# [2026-12-26 신설, 신민용 확정] 지금 내 리그보다 높은 수준의 리그(_o1_level — 리그 등급·부 기준) 구단은 만석이어도 준주전까지
# 제안한다(같은 수준·하위 리그 구단은 예전처럼 핵심·주전만). 로테이션은 허용하지 않는다. 관심 확률·난수는 그대로 —
# 정원 때문에 떨어지던 구단만 통과한다. 자동 오퍼 생성에만 쓰고 판매 추진 후보는 위 O1_FULL_BYPASS_ROLES 그대로.
# O1_UPPER_SEMI_ON = False면 예전과 100% 동일.
#   ※ 오퍼·입단 기준판의 독립 스위치 3개: O1_FORMAL_ON(초과 오퍼 35% 추첨) · JOIN_SWAP_FIT_ON(외국인 쿼터 맞교환) ·
#     O1_UPPER_SEMI_ON(이것). 서로 참조하지 않으므로 하나씩 켜고 꺼서 원인을 나눠 볼 수 있다.
O1_UPPER_SEMI_ON = True
O1_FULL_BYPASS_ROLES_UP = ("준주전",)
O1_ACT_FLOOR = 0.3              # 활약 A = 0.3 + 0.7 × (0.5·출전비 + 0.5·평점지수)
O1_MIN_MATCHES = 6              # 이번 시즌 이 경기 미만이면 직전 완료 시즌 기록으로 활약을 본다
O1_RATING_BASE, O1_RATING_SPAN = 6.0, 1.5   # 평점지수 = (평점 − 6.0) / 1.5, 0~1
O1_INTL_MULT = ((10, 1.6), (1, 1.3))        # 국대(A매치 누적) — 해외 구단 관심에만 곱한다
# [2026-12 신설, 신민용 확정 — O-1 (가)] 유망주 역할 프로 오퍼는 talent_cap ≥ 그 팀 선발 기준 평균(AI OVR 상위
# 11명 평균) − 이 값일 때만. 첫 입단(FJ2)은 적용하지 않는다.
# ※ 임시 기준: 구단은 실제 잠재력(talent_cap)을 알 수 없다 — 구단별 스카우팅 평가치가 생기면 그 값으로 교체할
#   대상이다. 스카우팅 평가 도입 전까지 "구단이 실제 잠재력을 안다"는 의미로 다른 판정에 확장하지 않는다.
O1_PROSPECT_TALENT_MARGIN = 3
# [2026-12 신설, 신민용 확정 — O-1 (가-2)] 유망주 역할 프로 오퍼는 현재 OVR ≥ 그 팀 선발 기준 평균 − 이 값일 때도 만족해야 한다
# (A·B·C 3인 비교: N12는 정당한 한 단계 위 오퍼를 과하게 줄이고 N18은 차단이 약함 → 15). 리그 단계별 추가 감쇠는 넣지 않는다.
# ※ 소속팀이 있는 선수의 "프로 1군 오퍼" 전용 — 유스(산하)팀 오퍼에는 적용하지 않는다(유스 영입은 재능·나이·성장
#   가능성으로 따로 평가할 별도 시스템). 리그 단계 상승 폭 자체는 제한하지 않는다(별도 이적 현실성 검토 항목).
O1_PROSPECT_OVR_GAP = 15
# [2026-12 신설, 신민용 확정 — O-1 (나)] 내 리그보다 높은 수준 구단의 관심 확률에 활약 배율을 한 단계마다 곱한다
# (두 단계 위 = 제곱). 활약 지수 = 0.5·출전 비율 + 0.5·평점지수(O1_RATING_BASE/SPAN과 같은 식).
# 출전 비율 = 리그 출전 ÷ 이 팀 합류 이후 팀 리그 경기(my_loan.season_play_ratio). 팀 리그 경기가 O1_MIN_MATCHES
# 미만이면 직전 완료 시즌(출전 ÷ 그 리그 시즌 전체 경기, 그 시즌 평점). 기록이 없으면 지수 0.
# 배율: 지수 ≥ HI → 1.0, LO ≤ 지수 < HI → MID_LO에서 1.0까지 직선, 지수 < LO → FLOOR(LO에서 불연속 — 확정값).
# 관심 확률 상한(O1_INTEREST_CAP)을 적용한 뒤 곱한다. 기존 A·B·C 계수와 활약 A 계산은 그대로.
O1_UP_ACT_HI, O1_UP_ACT_LO = 0.6, 0.35
O1_UP_MULT_MID_LO, O1_UP_MULT_FLOOR = 0.3, 0.15
# [2026-11-21 폐기] O1_TRANSFER_REQ_MULT(이적 요청 중 관심 ×1.3) — 이적 요청은 이제 구단이 거절한 오퍼의 재평가 장치라
# 오퍼 관심(발견) 단계에는 관여하지 않는다(아래 TRANSFER_REQ_* 참고). 구단 판매 추진·계약 잔여 배율은 그대로.
O1_FIRST_DOM_BASE = {1: 0.010, 2: 0.020}    # 첫 입단 — 자국 구단(부수별, 3부 이하 0.030)
O1_FIRST_DOM_BASE_LOW = 0.030
O1_FIRST_FOR_BASE = {"same_continent": 0.0003, "other": 0.0001}   # 첫 입단 — 해외 구단
O1_TALENT_CLASS = {"god": "신급", "worldclass": "매우 높음", "superstar": "매우 높음", "topclass": "매우 높음",
                   "elite": "높음", "pro": "높음"}                # 나머지(세미프로 이하) = 일반
O1_TALENT_DOM_MULT = {"일반": 1.0, "높음": 1.5, "매우 높음": 2.5, "신급": 4.0}
O1_TALENT_FOR_MULT = {"일반": 0.0, "높음": 1.0, "매우 높음": 3.0, "신급": 8.0}
O1_PRESTIGE_MULT = {1: 2.0, 2: 4.0, 3: 8.0}    # 명문 1~3등급 — 재능 '매우 높음' 이상의 해외 관심에만
O1_FIRST_AGE_MULT = ((21, 1.0), (24, 0.5))     # 첫 입단 나이 배율(그 이상 0.25)
O1_FIRST_AGE_MULT_OLD = 0.25
O1_INTEREST_CAP = 0.6           # 구단 1개 관심 확률 상한
# [2026-12-25 신설, 신민용 리포트: "오퍼가 같은 게 계속 뜬다 — 현실적으로 바꿀 수 있나"] 거절 기억. 관심 추첨은 창마다 처음부터 다시 해서,
# 방금 거절한 구단도 다음 창(겨울 → 시즌 끝 → 프리시즌, 몇 주~몇 달 뒤)에 같은 확률로 또 왔다. 자동 오퍼 창을 그냥 닫거나 다른 팀을
# 고르면 그 창에 있던 나머지 구단은 "거절당한 구단"으로 남고, 그 뒤 (지난 햇수 미만, 관심 배율)만큼 관심이 줄었다가 돌아온다.
# 막지는 않는다(배율만). 무소속·계약 만료 임박(남은 26주 이하)·구단이 판매 추진·이적 명단 등록 중이면 상황이 달라진 것이라
# 기억을 쓰지 않는다. 협상 결렬 냉각기(offer_refused)는 그대로 따로 돈다. False면 예전과 완전히 같다.
O1_MEMORY_ON = True
O1_MEMORY_MULT = ((1.0, 0.15), (2.0, 0.5))
O1_MEMORY_FREE_WEEKS = 26
# [2026-12-26 확정, 신민용: "4개 초과분 35%"] 공식 제안 수 — 관심·적합성·연결까지 통과한 구단이 O1_FORMAL_FREE곳을 넘으면
# 넘는 몫은 O1_FORMAL_RATE만큼만 실제로 제안한다(소속팀이 있는 선수의 자동 오퍼 창만 — 첫 입단·무소속은 그대로). 누가 제안하는지는
# 추첨이고 반드시 남는 구단은 없다. 에이전트 등급이 높을수록 수준(팀 평균 OVR) 높은 구단이 뽑히기 쉽다: 가장 높은 구단의 추첨 가중치 =
# 가장 낮은 구단의 e^기울기 배. 빠진 구단은 거절로 기억하지 않는다(화면에 뜬 적이 없다). False면 예전과 완전히 같다.
O1_FORMAL_ON = True
O1_FORMAL_FREE = 4
O1_FORMAL_RATE = 0.35
O1_FORMAL_TILT = {"C": 0.7, "B": 1.2, "A": 1.8, "S": 2.5}     # 그 밖의 등급은 0(수준과 무관한 추첨)
# [2026-11-17 신설, 신민용 확정 — O-2] 연결: 관심·적합성을 통과한 구단 중 실제 오퍼까지 가는 비율(에이전트 등급별).
# 국내 = 내 보유 국적 나라 구단, 해외 = 그 밖. C 이상 에이전트는 전문 대륙(agent_continent) 해외 구단에 ×1.5(상한 0.95).
# S는 관심·적합성 통과 팀 중 최고 수준 팀(팀 평균 OVR → 명문 등급 → 높은 부수 → 작은 id)을 반드시 연결한다.
# 에이전트는 관심을 만들지 않는다 — 관심이 없거나 적합성에서 떨어진 구단은 어떤 등급이어도 오퍼가 오지 않는다.
O2_CONN = {
    "없음": (0.50, 0.10), "F": (0.60, 0.20), "E": (0.65, 0.27), "D": (0.70, 0.35),
    "C": (0.80, 0.50), "B": (0.85, 0.65), "A": (0.90, 0.75), "S": (0.95, 0.85),
}                                   # (국내, 해외)
O2_SPECIALTY_GRADES = ("C", "B", "A", "S")
O2_SPECIALTY_MULT = 1.5
O2_CONN_CAP = 0.95
O2_BEST_GUARANTEE_GRADES = ("S",)
O1_DISPLAY_CAP = 16             # 오퍼 창 표시 상한(기존 창 크기 호환) — 원시 통계는 상한 전 값도 남긴다

# ── [2026-11-18 신설, 신민용 확정 — 첫 입단 재설계 FJ2] ──────────────────────────────────────────────────────
# 첫 입단(프로 경력 없음) 오퍼만 바꾼다. 입단 후 오퍼·직접 지원·공통 인지 모델은 이번 범위 밖(그대로).
#   ① 구단 그룹: 모구단 + 그 산하팀은 한 그룹(그룹당 오퍼 최대 1개). 산하팀 자체는 따로 오퍼하지 않는다.
#   ② 계약 형태(나이 = 오퍼 창 시점 나이):
#        · 조기 성인 자격 = 재능 FJ2_EARLY_SENIOR_TALENTS 이고 OVR ≥ FJ2_EARLY_SENIOR_MIN_OVR
#        · 모구단 그룹: 조기 성인 자격이면 1군 계약(실제 역할) — 1군 역할이 대기·전력외면 유스로.
#                      그 밖에 FJ2_YOUTH_MAX_AGE 이하면 유스 계약(산하팀 입단, 역할 유망주 고정), 그보다 많으면 1군 계약.
#                      유스 → 1군 자동 전환은 없다.
#        · 산하팀 없는 구단: 조기 성인 자격이면 1군 계약(실제 역할). 그 밖에 FJ2_PROSPECT_MIN_AGE~FJ2_YOUTH_MAX_AGE세면
#                      유망주 계약(1군, 역할 유망주 고정), FJ2_YOUTH_MAX_AGE 초과면 1군 계약, FJ2_PROSPECT_MIN_AGE 미만이면 오퍼 없음.
#                      [2026-11-18 변경, 신민용 확정] 유망주 계약 = 유스팀 대용 — 15세부터(재능 게이트·목표는 그대로).
#                      나중에 그 구단에 유스팀이 생기면 옮길 수 있게 하는 것은 별도 작업.
#   ③ 적합성(그룹이 오퍼 후보가 되는 조건) — 기존 규칙·값을 그대로 다시 쓴다(새 수치 없음):
#        · 재능 게이트: 재능 상한 ≥ dynamic_talent_gate(직접 지원과 같은 함수) — 실제 입단할 팀(유스는 그 산하팀) 기준.
#        · 팀이 너무 약함 하한: 팀 평균 ≥ 기준 − OFFER_TEAM_FLOOR_DOMESTIC/FOREIGN (유스는 모구단 평균으로 판정).
#          기준 = min(내 OVR, 세계 상위 팀 평균). 자국은 여기에 min(그 나라 최고 팀 평균)을 한 번 더 건다 — 자국 리그보다
#          훨씬 강한 유망주도 자국 최상위 구단의 오퍼는 받을 수 있게(측정: 베트남 엘리트 OVR 75·한국 신급 OVR 97이 자국 0개).
#        · 26명 고정 리그 만석 제외. · 실제 입단할 팀의 역할이 대기·전력외면 제외.
#        · 유스는 산하팀 중 역할이 허용되고 만석이 아닌 가장 높은 단계(부수 작은 순 → 평균 높은 순) 하나에 입단.
#   ④ 자국(내 보유 국적 나라) 오퍼: 구단 확률 = min(1, 목표 / 적합 그룹 수) — 기대 오퍼 = min(목표, 적합 그룹 수).
#   ⑤ 해외 오퍼: 창 1회에 FJ2_FOREIGN_PROB 확률로 최대 1개. 구단은 해외 그룹을 가중치 순(같은 대륙:다른 대륙 =
#      O1_FIRST_FOR_BASE 비율, 재능 '매우 높음' 이상은 명문 배율 O1_PRESTIGE_MULT)으로 뽑아 적합성을 통과한 첫 그룹.
#      나이 제한 없음(17세 차단 없음). 에이전트 영향은 이번 범위에 넣지 않는다.
# False면 예전 O-1 첫 입단과 100% 동일.
FJ2_ON = True
FJ2_TARGET_BY_TALENT = {"god": 4.0, "worldclass": 4.0, "superstar": 4.0, "topclass": 4.0, "elite": 2.5, "pro": 2.5,
                        "semipro": 1.0, "amateur": 1.0, "ordinary": 1.0, "untalented": 1.0}
FJ2_FOREIGN_PROB = {"elite": 0.01, "topclass": 0.03, "superstar": 0.06, "worldclass": 0.10, "god": 0.25}   # [2026-12-20] 10단계
FJ2_EARLY_SENIOR_TALENTS = ("worldclass", "god")
FJ2_EARLY_SENIOR_MIN_OVR = 97
FJ2_PROSPECT_MIN_AGE = 15   # MY_AGE16_RULES가 켜져 있으면 실제 하한은 MY_ADULT_JOIN_MIN_AGE(16)
FJ2_YOUTH_MAX_AGE = 19
FJ2_FIXED_ROLE = "유망주"
# [2026-11-18 신설, 신민용 확정 — 내 선수 유스 계약 유지 나이] 산하팀(AFFILIATE) 소속 내 선수에게도 AI와 같은 연령
# 규칙(YOUTH_MAX_AGE·YOUTH_OVERAGE_MAX·YOUTH_HARD_OUT_AGE)을 적용한다. 나이는 시즌 말 나이 먹기 뒤(다음 시즌 나이).
#   · 23세 이하: 그대로. · 26세 이상: 시즌 말 유스 계약 만료 → 무소속.
#   · 24~25세: 그 산하팀 24~25세 AI와 같은 순서(어린 순 → 잠재력(내 선수는 재능 상한) → OVR)로 줄 세워 예외 자리
#     YOUTH_OVERAGE_MAX개 안이면 잔류(AI 잔류 인원이 그만큼 줄어든다), 밖이면 시즌 말 유스 계약 만료 → 무소속.
#   · 임대로 산하팀에 온 경우·병역 복무 중은 대상 아님(AI도 임대 선수는 대상 아님). 1군 콜업은 별도 작업.
# False면 예전과 100% 동일.
MY_YOUTH_AGE_RULES = True
# [2026-11-19 신설, 신민용 확정 — 내 선수 입단 나이] 성인팀(1군, 리그에 들어가 있는 산하팀)은 16세부터 입단한다.
#   · 13세: 시작만 가능(입단 불가, 개인 훈련). 입단 가능 나이는 여전히 시작 나이+1(my_player.min_join_age)이 하한.
#   · 14~15세: 일반 선수는 입단 불가(입단 창 안 열림). 재능이 뛰어난 선수(MY_EARLY_YOUTH_TALENTS — OVR이 아니라 생성 시
#     재능 등급으로 판정)만 자국 구단의 리그 소속 산하팀 유스 계약 가능 — 1군 계약·유망주 계약·해외 구단은 불가.
#   · 16~19세: 기존 FJ2 그대로(산하팀 유스, 산하팀 없으면 1군 유망주 계약, 조기 성인 자격이면 1군 계약).
#   · 16세 미만은 입단 후 오퍼(타 구단 1군)·직접 지원(자국 산하팀 외)·임대·구단 판매 제안도 막는다.
# AI 선수는 지금도 16세 미만이 생성되지 않아 대상 아님. False면 예전과 100% 동일.
MY_AGE16_RULES = True
MY_ADULT_JOIN_MIN_AGE = 16
MY_EARLY_YOUTH_MIN_AGE = 14
MY_EARLY_YOUTH_TALENTS = ("worldclass", "god")
# [2026-11-18 신설, 신민용 확정 — 산하팀 직접 지원] 직접 지원은 오퍼보다 낮은 곳에 가는 것이 원칙 — 산하팀에도 적용.
#   · 나이: FJ2_YOUTH_MAX_AGE(19)세까지 지원 가능, 20세부터 산하팀 지원 불가(유지 나이 23세·24~25세 예외는 기존 소속
#     선수의 잔류 규칙이지 신규 입단 기준이 아니다).
#   · 자격 = 유스 오퍼 자격(FJ2)과 같다: 모구단은 '팀이 너무 약함' 하한만(자국은 그 나라 최고 팀 평균으로 기준을 건다),
#     산하팀은 재능 게이트·만석·입단 역할(대기·전력외 불가). 하나라도 안 되면 지원은 반드시 거절(시도 횟수 소모 없음).
#   · 자격이 되면 성공 확률은 기존 공식 그대로, 산하팀 기준(실제로 뛸 팀과의 비교). 성공하면 유스 계약(역할 유망주 고정,
#     모구단 명의). · 지금 소속팀(재계약 등)과 산하팀이 아닌 팀은 대상 아님 — 일반 직접 지원은 그대로.
# False면 예전과 100% 동일.
YOUTH_APPLY_RULES = True
# [2026-11-18 신설, 신민용 확정 — 직접 지원 난이도] 직접 지원은 첫 입단 오퍼보다 성공하기 어려워야 한다(구단이 먼저 고르는
# 오퍼와 달리 선수가 문을 두드리는 방식 — 구단이 거절할 수 있다). 평가 요소(OVR·이뤄낸 것·나이·재능·리그 등급·대륙)는
# 그대로 두고 최종 확률만 낮춘다.
#   · 성공 확률 = min(DIRECT_APPLY_CAP, 기존 확률 × DIRECT_APPLY_SCALE) — 화면 표시와 실제 판정이 같은 값.
#     [2026-11-18 변경, 신민용 확정] 배율·상한은 첫 입단 단계에만 — 프로 경력(career_entries 팀 기록)이 없는 무소속 선수
#     (오퍼의 first_join과 같은 판정: 17세가 첫 오퍼를 거절하고 무소속이어도 첫 입단 단계). 커리어 중 FA(계약 만료·방출 등)는
#     기존 확률 그대로(이전 평점·수상·인기도·명성·에이전트가 의미를 갖는다). 같은 구단 1회·산하팀 자격은 둘 다 적용.
#   · 같은 구단은 한 지원 기간(무소속 기간 — 지원 횟수가 0으로 돌아가는 시점마다 새로 시작)에 1번만. 중복 시도는
#     시도 횟수를 쓰지 않고 거절. 전체 횟수(DIRECT_APPLY_MAX 4회)는 그대로.
#   · 직접 지원(실행·지원 화면)에만 적용 — 받은 오퍼의 협상 기회(입단 확률 70/40/15% 구간)는 바꾸지 않는다.
#   · 지원 화면 확률 구간도 같은 배율로 낮춘다(유력 28% / 가능성 있음 16% / 쉽지 않음 6%).
#   · 일반 구단·산하팀 모두 적용(산하팀 나이·재능·역할 자격 검사는 YOUTH_APPLY_RULES 그대로).
# False면 예전과 100% 동일.
DIRECT_APPLY_HARDER = True
DIRECT_APPLY_SCALE = 0.4
DIRECT_APPLY_CAP = 0.40
# [2026-12-06 신설, 신민용 리포트: "팀 입단에 뜬 팀이 OVR 33.1인데 직접 지원하면 44가 유력, 64가 가능성 있음 — 누가 오퍼를 쓰냐"]
# 직접 지원 기준선 — "직접 지원은 오퍼보다 낮은 곳에 가는 것" 원칙을 팀 강도로 건다. 첫 입단 단계(위 배율과 같은 범위)에서만.
#   · 기준선 = max(이번 오퍼 창에서 받은 오퍼 중 가장 강한 팀의 주전 11명 평균, 내 OVR) — 지원 화면 "평균OVR"과 같은 척도.
#     받은 오퍼 = 저장된 오퍼 창의 리그 팀 오퍼(직접 지원 성공 카드·리그 밖 유스 오퍼 제외). 오퍼가 0개면 내 OVR.
#   · 기준선보다 강한 팀: 확률 × 0.5^((팀 − 기준선) ÷ DIRECT_APPLY_CEIL_HALF) — 3 높을 때마다 절반(+6 → ¼, +12 → 1/16),
#     하한 DIRECT_APPLY_CEIL_FLOOR.
#   · 기준선 이하 팀, 커리어 중 FA, 오퍼 협상 확률은 예전 그대로. False면 예전과 100% 동일.
DIRECT_APPLY_CEILING = True
DIRECT_APPLY_CEIL_HALF = 3.0
DIRECT_APPLY_CEIL_FLOOR = 0.005   # 기준선 감쇠 뒤 확률 하한(재능 미달 "사실상 불가능"과 같은 0.5%) — 완전히 0은 아님
# [2026-12-06 신설, 신민용 요청: "직접 지원에 유스 필터 — U-18 같은 유스팀에도 지원"] 리그 밖 가상 유스 직접 지원 확률 계수.
#   raw = 자격선 경계계수 × min(0.95, K × 그 유스팀 안 내 실력 배율(1.0 하위 30% ~ 4.0 최고치 초과)),
#   최종 = min(DIRECT_APPLY_CAP, raw × 범위(국내 1 / 해외 0.3·0.1) × DIRECT_APPLY_SCALE) → 국내 하위 30%선 약 10%, 중앙 15%,
#   상위 25% 25%, 최고치 초과 38%.
YOUTH_DIRECT_APPLY_K = 0.25
O1_K_PRO = 3.2                  # 전체 배율(보정 대상은 이 둘뿐) — 보정 시드 1~30으로 정해 고정(2026-11-17: S2 평균 4.0)
O1_K_FIRST = 0.57                # (2026-11-17 보정: S1 오퍼 0개 창 40%)
# 옛 계약 역할 이름 → 새 이름(세이브 호환 — 읽을 때마다, 그리고 DB 마이그레이션에서 한 번 바꾼다).
LEGACY_CONTRACT_ROLE = {"주전 보장": "주전", "주전 경쟁": "준주전", "유망주 영입": "유망주", "핵심 선수": "핵심"}


def normalize_contract_role(role, default="준주전"):
    """계약·오퍼 역할 이름을 새 7단계 이름으로. 빈 값이면 default."""
    if not role:
        return default
    return LEGACY_CONTRACT_ROLE.get(role, role)

# [2026-08 신설, 신민용+GPT 1차 구현 ③] 계약 역할별 "감독이 기대하는
# 실제 출전 비율"(0~1). game_engine._calc_manager_rel에서 실제 출전
# 비율(팀이 이번 시즌 이미 치른 경기 대비 season_matches)과 비교해 갭이
# 크면 관계에 작은 보정을 준다. OFFER_ROLES와 키를 그대로 공유한다.
ROLE_EXPECTED_PLAYTIME = {     # [2026-11-16] 역할 7단계 출전률(ai_lifecycle._ROLE_PLAY_RATIO 중심값)과 같다
    "핵심": 0.90, "주전": 0.80, "준주전": 0.67, "로테이션": 0.54,
    "대기": 0.28, "전력외": 0.09, "유망주": 0.14,
}

# 감독 관심도: 오퍼 카드에 표시 + 입단 시 감독관계 가산
OFFER_INTEREST = {
    "감독 직접 지명": {"rel_bonus": +12, "weight": 25, "desc": "감독이 당신을 콕 집어 원함"},
    "구단 추천":      {"rel_bonus": +4,  "weight": 45, "desc": "구단이 영입을 추천"},
    "명단 후보":      {"rel_bonus": 0,   "weight": 30, "desc": "영입 후보 명단에 포함"},
}

# 구단 야망: 입단 후 기대치(압박) 결정 → 방출 임계치에 영향
# ══════════════════════════════════════════════════════════════
# [2026-11 국가대표 감독 평가 v2 — 신민용 확정 명세, national_eval.py]
# 예선 단계 목표 + 연말 종합 평가(감독당 한 해 한 번). 끄면(False) 예전처럼 대회 종료마다 평가.
# 배율은 오프라인 재계산(기준선 7시즌) 후보 K1.2/M0.7/H0.5/SQ0.15 — 실런으로 최종 확정 전.
# ══════════════════════════════════════════════════════════════
NAT_EVAL_V2 = True
NAT_V2_MET_P = 0.0125            # 주 평가 달성 시 기본 경질 확률(예전 0.05 × 달성 배율 0.25와 같은 값)
# [2026-11-18 신설, 신민용 확정 — 우승·초과 달성 감독 경질 금지] 그해 주요 대회 목표를 전부 달성했을 때 기본 경질
# 확률을 초과 단계(10점 = 한 단계, 재계약 판정 renew_diff의 exceed와 같은 눈금)에 따라 줄인다:
#   딱 달성 NAT_V2_MET_P(1.25%) / 1단계 초과 그 절반 / 2단계 이상 초과 0 / 그해 주요 대회(월드컵·대륙컵) 우승 0.
#   보호는 그해 평가에만 걸린다 — 다음 해부터는 새 대회 목표로 평소처럼 평가(우승 뒤 부진이 쌓이면 경질 가능).
#   목표 미달이 하나라도 있으면 이 규칙은 쓰지 않는다(기존 미달 경로 그대로). 사례: MG0HS8 1994 월드컵 우승(목표 16강)
#   직후 경질 — 예전엔 초과 정도와 무관하게 1.25%가 걸렸다(10시즌 × 2시드 실측: 목표 달성 후 경질 5건씩).
NAT_V2_MET_P_EXCEED = {0: 1.0, 1: 0.5}   # 초과 단계 → NAT_V2_MET_P 배율(표에 없는 2단계 이상은 0)
NAT_V2_TITLE_NO_SACK = True              # 그해 주요 대회 우승이면 경질 확률 0(같은 해 다른 대회 미달이 있어도)

# [2026-11-19 신설, 신민용 확정 — GK 희귀도 원칙 (가): GK도 필드와 같은 희귀도 체계] 은퇴 대체 신인의 잠재력은
#   max(신인 OVR, 목표 OVR, 잠재력 추첨)이라 신인 경로를 타면 거의 항상 목표 OVR(팀 등급 범위 중간~상단 + 명문 가산)이
#   잠재력이 된다. 필드는 은퇴 자리의 상당수를 기존 선수 영입으로 채워 이 하한을 덜 받지만, GK는 3명 규칙 때문에 판매팀
#   후보가 없어 영입 대체가 0%라 은퇴 자리 전부가 하한을 받았다(2시드 × 3시즌 정밀 계측: 명문 필드 신인 대체 22% / GK 100%,
#   S급 1부 비명문 필드 17% / GK 100%, 그 외 필드 72% / GK 99.8% — 하한이 없으면 명문 신인 잠재력 97+는 GK 1.1%·필드 0.8%로 같다).
#   GK 은퇴 대체 신인만 팀 등급별 확률 GK_RETIRE_FLOOR_P로 목표 OVR 하한을 적용한다(필드와 같은 노출) — 나머지는 하한 없이
#   max(신인 OVR, 잠재력 추첨). 잠재력 추첨 분포·STAR_POSITION_WEIGHT·필드 생성·성장은 그대로. 판정 난수는 선수 id·연도로
#   정해지는 별도 난수라 전역 난수 흐름을 바꾸지 않는다. 끄면 예전과 같다(하한 99 상한은 켜고 끄는 것과 무관하게 항상).
GK_RETIRE_FLOOR_P_ON = True
GK_RETIRE_FLOOR_P = {"명문": 0.22, "S급1부": 0.17, "그외": 0.72}
# [2026-12-21 ② 신민용 확정 (가)] 명문 SS·S 1부 GK 은퇴 대체 신인의 하한 확률만 따로 둔다.
#   0.22는 "명문 필드 은퇴 자리의 22%가 신인으로 채워진다"는 2026-11 실측에 맞춘 값인데, 20시즌 실측으로는 그 비율이 5~7%로
#   줄었다(GK는 85~90%가 신인). 같은 하한 노출 원칙으로 다시 맞추면 약 0.07. 다른 리그 명문 팀은 위 "명문" 0.22 그대로.
#   None이면 끔(예전과 같음). 검증: 새 게임 20시즌 4판(12345·777·2024·31337) — GK 97+/95+ − 필드 +1.5/+2.8/−3.3/+2.8%p.
GK_RETIRE_FLOOR_P_PRESTIGE_TOP = 0.07   # [2026-12-22 신민용 승인 — 켬]
# [2026-12-21 ② 신민용 확정 (가)] 승격 재구성(ai_lifecycle.apply_squad_turnover_after_movement)이 오버라이드 국가
#   (COUNTRY_LEAGUE_OVR_OVERRIDE)에도 대륙·국가 보정을 더해 신인 목표 범위가 이중 보정되던 버그를 다른 신인 경로
#   (은퇴 대체·스쿼드 보충·포지션 맞바꾸기)와 같게 고친다 — 2026-08-30 이중 보정 수정 때 하루 전에 생긴 이 함수만 빠졌다.
#   신인 현재 OVR과 잠재력 하한이 같이 바뀐다(브라질·포르투갈 1부 승격 신인 약 −4~−6, 일본·모로코 +2~+4,
#   승격팀 선수단 평균은 최대 약 0.5). False면 예전과 같다.
PROMO_REBUILD_OVERRIDE_FIX = True   # [2026-12-22 신민용 승인 — 켬]
# [2026-12-23 신민용 채택 — GK 95+ 쏠림 수정 ① 명문팀 GK 신인] SS·S급 1부 명문팀의 GK 은퇴 대체 "신인"은 인원 보충 신인
#   (ai_lifecycle._gen_topup_rows)과 같은 추첨 기준으로 만든다(ai_lifecycle._gk_repl_as_topup): 목표 OVR = 리그 범위 하단~중간
#   (위쪽 85% 추첨·명문 가산·구단 전력 가산 없음), 스타 추첨 = 벤치 기준. 하한 확률 GK_RETIRE_FLOOR_P_PRESTIGE_TOP(0.07)·
#   영입 대체 시도·국적·나이·성장은 그대로. 원래 추첨을 똑같이 소비한 뒤 별도 난수로 능력치만 다시 만들어 게임 난수 순서는 안 바뀐다.
#   아래 값 = 그 신인의 스타 추첨에 명문팀 확률을 쓰는 비율(나머지는 일반 1부팀, 명문 0단계 확률). 추첨은 1명당 1번 그대로다.
#   근거: 명문팀에서 한 해 신인으로 새로 채워지는 비율이 보유 인원 대비 필드 2.0%·GK 6.3%(20시즌 4판) → 2.0/6.3 ≈ 0.32로
#   자리당 명문 스타 추첨 횟수를 필드와 맞춘다.
#   ①+② 검증(20시즌 × 시드 12345·777, 16~20시즌 평균): GK 95+ 32.8 → 14.2/13.8(CB 28.4/34.2), 2·3번 GK 95+ 7.4/6.0 → 1.2/0.0,
#   필드 95+ 113→138/124→131, 명문 주전 GK 평균 94.8/94.9 → 93.2/93.4, 하위 리그 GK 평균 하락 최대 0.13, 오류·무소속·26명 초과 0.
GK_PRESTIGE_STAR_EXPOSURE = 0.32
# [2026-12-23 신민용 채택 — GK 95+ 쏠림 수정 ② 역할 규칙] 명문팀 스카우팅(ai_lifecycle._prestige_scouting)의 GK 영입에만 거절
#   조건 하나를 더한다. 이 스카우팅은 그 포지션 최약체와만 비교해 주전이 95여도 3번 GK 자리에 다른 팀 주전 95를 또 데려왔다.
#   판정 순서: 1) 우리 주전(OVR 1위)보다 높으면 허용 2) 우리 주전 GK_SCOUT_SUCC_AGE세 이상이고 후보가 GK_SCOUT_SUCC_GAP살 이상
#   어리면 허용(후계자) 3) 후보가 자기 팀 2·3번 GK면 허용 4) 나머지(자기 팀 1번)는 차단. 기존 나이·쿼터·판매 판정을 모두 통과한
#   거래에만 적용하고, 막아도 성사 때와 같은 난수를 쓴다. 막힌 만큼 외국인 자리가 남아 뒤이은 필드 영입이 달라질 수 있다(정상).
GK_SCOUT_SUCC_AGE = 30
GK_SCOUT_SUCC_GAP = 5
# [2026-11-19 신설, 신민용 확정 — GK 교환 이적] ai_lifecycle._gk_swap_market 주석 참고.
#   GK 3명 원칙 때문에 GK가 거의 안 움직여(연간 팀 이동률 0.1%) 5대리그 1부 주전 GK 공백이 채워지지 않았다.
#   오프시즌 끝(_gk3_excess_move 직전)에 한 번, 5대리그 1부 GK 약점 팀이 다른 팀 GK와 1:1로 바꾼다(GK 인원 그대로).
#   사는 팀: 1부 · 등급 GK_SWAP_BUYER_GRADES · (주전 필드 10명 평균 − GK_SWAP_EXPECT_MINUS) − 1순위 GK ≥ GK_SWAP_GAP
#   후보: 사는 팀 1순위 GK + GK_SWAP_MIN_UP 이상 · (가) 소속팀 GK 2·3순위(나이 ≤ MAX_AGE_BACKUP, 명문은 90+ GK가
#         PRESTIGE_90_MIN명 이상일 때 그중 최하위 90+만) · (나) 소속팀 1순위(나이 ≤ MAX_AGE_STARTER, 사는 팀 무대가
#         더 높을 때만, 명문 주전은 명문으로만)
#   팀당 오프시즌 1건(사든 팔든), 시즌 GK_SWAP_SEASON_CAP건 상한, 최근 NO_RETURN_YEARS년 안 떠난 팀 복귀·같은 두 팀 재교환 금지.
# [2026-12-07 신민용 승인 — 노장 GK 반대급부 제한] 명문팀 스카우팅(_prestige_scouting)·GK 교환 이적(_gk_swap_market)에서
# 반대급부로 넘어가는 GK가 GK_BACK_OLD_AGE세 이상이고, 받는 팀에 거래로 나가는 GK를 뺀 잔여 GK 중 그 나이 이상이 이미
# 있으면 그 반대급부는 안 된다(젊은 GK를 내주고 노장을 또 받아 노장만 둘이 되는 거래 차단). 다른 적합한 후보가 없으면
# 거래 전체 취소(명문팀 스카우팅 GK는 기존 규칙대로 맞교환이 안 되면 거래 취소). GK 3명 유지·은퇴 로직은 그대로.
GK_BACK_OLD_BLOCK_ON = True
GK_BACK_OLD_AGE = 33
GK_SWAP_ON = True
GK_SWAP_BUYER_GRADES = ("SS", "S")
GK_SWAP_EXPECT_MINUS = 3
GK_SWAP_GAP = 0   # [2026-11-19 신민용 확정] 3 → 0: 실질 조건 "주전 필드 10명 평균 − 1순위 GK ≥ 3"(3일 땐 ≥ 6이라 선발 명단 기준 해당 0칸)
GK_SWAP_MIN_UP = 3
GK_SWAP_MAX_AGE_BACKUP = 34
GK_SWAP_MAX_AGE_STARTER = 32
GK_SWAP_PRESTIGE_90_MIN = 3
GK_SWAP_SEASON_CAP = 60
GK_SWAP_NO_RETURN_YEARS = 3
NAT_V2_BASE = 0.05               # 미달 기본
NAT_V2_K = 1.2                   # 미달 확률 배율
NAT_V2_FINALS_SLOPE = 0.09       # 본선 미달 한 단계(예전 rank 10점 × 0.009와 같은 무게)
NAT_V2_QUAL_SLOPE = 0.15         # 예선 미달 한 단계
NAT_V2_COMPETE_MISS_MULT = 0.5   # 경쟁력 목표국 미달 — 미달로 추가되는 위험만 이 비율(기본 확률은 보존)
NAT_V2_MAJOR_RELIEF = 0.7        # 다른 주요 대회 목표 달성 감면(감면은 전체에서 한 번만, 이게 우선)
NAT_V2_REGION_RELIEF = {"우승": 0.75, "준우승": 0.85, "3위": 0.95, "4위": 0.95, "4강": 0.95}   # 지역컵 최고 성적 하나
NAT_V2_SEVERE_REGION_FLOOR = 0.85   # 본선 진출 목표국의 예선 3단계 미달은 지역컵으로 이보다 덜 줄지 않는다
NAT_V2_GROUP_GOOD = 0.70         # 감면이 없는 예선 미달 — 조 최종 순위가 조 안 전력 순위 이상
NAT_V2_GROUP_BAD = 1.25          # 조 안 전력 순위보다 2계단 이상 아래
NAT_V2_HONEYMOON = 0.5           # 부임 1년 이하(MANAGER_NAT_SACK_HONEYMOON_YEARS)
NAT_V2_REGION_REP_MULT = 0.6     # 지역컵 명성 반영 = 예전 식 × 이 값(주요 대회와 따로 계산)

OFFER_AMBITION = {
    "우승 도전":     {"press": 1.35, "weight": 18, "desc": "리그 우승이 목표"},
    "상위권 도전":   {"press": 1.15, "weight": 30, "desc": "유럽대회 진출권 목표"},
    "중위권 안정":   {"press": 1.00, "weight": 34, "desc": "안정적인 시즌 운영"},
    "강등 회피":     {"press": 0.80, "weight": 18, "desc": "잔류가 최우선"},
    # [2026-11 구단 목표 2단계] 하부 리그 목표 이름(club_goals.LADDER). 압박은 기존 대응 목표와 같게 두고,
    # weight 0이라 근거 없는 오퍼의 가중 랜덤 폴백(뒤에 붙음)에는 뽑히지 않는다 — 기존 뽑기 결과 불변.
    "승격 도전":     {"press": 1.35, "weight": 0, "desc": "승격이 목표"},
    "잔류":         {"press": 0.80, "weight": 0, "desc": "잔류가 최우선"},
    "하위권 탈출":   {"press": 0.80, "weight": 0, "desc": "하위권 탈출이 목표"},
}

# 계약 옵션(보너스): 입단 시 부여, 시즌 정산에 반영(가벼운 보상)
#   appearance_bonus_k : 경기당 출전 보너스(천원)
#   goal_bonus_k       : 골/도움당 보너스(천원)
# 티어/등급이 좋을수록 보너스 규모 ↑
def offer_bonus_by_tier(tier: int):
    base = {1: (40, 120), 2: (18, 55), 3: (6, 20)}.get(tier, (6, 20))
    return {"appearance_bonus_k": base[0], "goal_bonus_k": base[1]}


# ════════════════════════════════════════════════════════════════
# [기능2] 감독 성향 시스템 — 팀(감독)마다 타입 부여, 벤치/관계/방출 보정
# ════════════════════════════════════════════════════════════════
#   bench_mult       : 벤치 확률 곱
#   rel_gain_mult    : 좋은 평점 시 관계 상승 곱
#   rel_loss_mult    : 나쁜 평점 시 관계 하락 곱
#   release_relax    : 방출 임계치 완화(+면 잘 안 자름)
#   stress_mult      : 경기/훈련 스트레스 곱
#   youth_pref_age   : 이 나이 이하면 벤치 확률 추가 완화(유스 중시)
MANAGER_TYPES = {
    "뚝심형":     {"bench_mult": 0.75, "rel_gain_mult": 0.8, "rel_loss_mult": 0.5,
                  "release_relax": +0.15, "stress_mult": 1.0, "youth_pref_age": 0,
                  "desc": "한번 믿으면 부진해도 꾸준히 기용"},
    "성과주의":   {"bench_mult": 1.20, "rel_gain_mult": 1.3, "rel_loss_mult": 1.4,
                  "release_relax": -0.15, "stress_mult": 1.10, "youth_pref_age": 0,
                  "desc": "결과로 모든 걸 판단, 부진하면 가차없이"},
    "유스 중시":  {"bench_mult": 1.0, "rel_gain_mult": 1.1, "rel_loss_mult": 0.9,
                  "release_relax": +0.10, "stress_mult": 0.95, "youth_pref_age": 23,
                  "desc": "어린 유망주를 적극 기용·육성"},
    "베테랑 신뢰": {"bench_mult": 1.0, "rel_gain_mult": 1.0, "rel_loss_mult": 1.0,
                  "release_relax": 0.0, "stress_mult": 0.95, "youth_pref_age": -1,
                  "desc": "경험 많은 선수를 선호"},
    "엄격함":     {"bench_mult": 1.05, "rel_gain_mult": 0.9, "rel_loss_mult": 1.2,
                  "release_relax": -0.05, "stress_mult": 1.20, "youth_pref_age": 0,
                  "desc": "훈련·규율이 혹독해 스트레스가 크다"},
    "온화함":     {"bench_mult": 0.95, "rel_gain_mult": 1.2, "rel_loss_mult": 0.7,
                  "release_relax": +0.10, "stress_mult": 0.85, "youth_pref_age": 0,
                  "desc": "선수를 다독이며 분위기를 중시"},
}
MANAGER_TYPE_LIST = list(MANAGER_TYPES.keys())
# [2026-10 신민용 확정] 대표팀 감독일 때의 관리 성향 **표시명** — 감독 데이터는
# 하나(manager_type)이고 직책에 따라 라벨만 다르게 읽는다(대표팀은 유소년을 직접
# 육성하는 구조가 아니라 "유스 중시"가 어색하다). 대표팀에서의 실제 효과(발탁
# 성향 등)는 스타일 효과 작업 때 따로 붙인다.
MANAGER_TYPE_NT_LABEL = {
    "뚝심형": "주축 고정", "성과주의": "성과 중시", "유스 중시": "세대교체 중시",
    "베테랑 신뢰": "경험 중시", "엄격함": "규율 중시", "온화함": "선수단 융화",
}


def manager_type_label(manager_type, national=False):
    """관리 성향 표시명 — national=True면 대표팀용 이름."""
    if national:
        return MANAGER_TYPE_NT_LABEL.get(manager_type, manager_type or "")
    return manager_type or ""
# 등장 가중치 (현실감: 성과주의/뚝심형이 흔함)
MANAGER_TYPE_WEIGHTS = [22, 24, 12, 12, 15, 15]

# ════════════════════════════════════════════════════════════════
# [2026-09 신설 — 감독 시스템 ①단계] 감독 전술 성향 축
#
# 신민용 지적: "감독에서 성과주의 이런 거 외에도 공격적인 축구, 빌드업
# 관련 이런 현실적인 성격과 그거에 맞는 포메이션 등을 고르게 하는 게 맞지
# 않나?" — 위 MANAGER_TYPES 6종은 전부 **선수 관리 성향**(기용·관계·
# 스트레스)이라 전술 축이 하나도 없었다. 그래서 "성과주의 + 점유 빌드업"과
# "성과주의 + 롱볼"이 구분되지 않고 전부 같은 감독처럼 굴러갔다.
#
# 축은 셋이고 서로 독립이다:
#   style_attack  — 공격/수비 성향. 기존 TACTIC_TENDENCIES를 그대로 쓴다
#                   (팀에 박혀 있던 값을 감독에게 옮기는 것이므로 새 척도를
#                   만들면 안 된다 — 이관 즉시 값이 어긋난다).
#   style_buildup — 빌드업 방식. 점유/짧은 패스 ↔ 직선적/롱볼.
#   style_press   — 수비 라인. 전방 압박 ↔ 미들 블록 ↔ 로우 블록.
#
# [①단계 범위] 이 값들은 **저장만 되고 아무 곳에서도 읽지 않는다**. 경기
# 결과가 바뀌면 안 된다는 것이 ①의 핵심 제약이라(신민용 확정: "①에서는
# 경기 결과가 바뀌면 안 된다는 것. 기존 감독 시스템이 없는 상태에서 갑자기
# 전술이 바뀌면 테스트 범위가 너무 커져"), 전술엔진 연결은 ②단계에서 한다.
#
# 가중치는 "대부분은 중간, 극단은 소수"라는 TACTIC_TENDENCY_WEIGHTS와 같은
# 감각으로 잡았다. ②에서 실측해보고 조정하면 된다 — 아직 아무것도 이 값을
# 읽지 않으므로 그때 다시 뽑아도 부작용이 없다.
# ════════════════════════════════════════════════════════════════
MANAGER_BUILDUP_STYLES = ["POSSESSION", "MIXED", "DIRECT"]
MANAGER_BUILDUP_WEIGHTS = [30, 45, 25]
MANAGER_BUILDUP_KO = {
    "POSSESSION": "점유 빌드업", "MIXED": "혼합", "DIRECT": "직선적 빌드업",
}

MANAGER_PRESS_STYLES = ["HIGH_PRESS", "MID_BLOCK", "LOW_BLOCK"]
MANAGER_PRESS_WEIGHTS = [28, 47, 25]
MANAGER_PRESS_KO = {
    "HIGH_PRESS": "전방 압박", "MID_BLOCK": "미들 블록", "LOW_BLOCK": "로우 블록",
}

# [2026-09 신설, 신민용 요청: "감독이 어떤 전술을 쓰는지 **간단하게** 표시"]
# 좁은 칸(선수 패널 한 줄) 전용 축약 표기. 전체 표기는 위 *_KO를 쓴다 —
# 축약본은 툴팁·상세 화면에서 전체 표기와 같이 보여주는 걸 전제로 한다.
MANAGER_BUILDUP_SHORT_KO = {
    "POSSESSION": "점유", "MIXED": "혼합", "DIRECT": "직선",
}
MANAGER_PRESS_SHORT_KO = {
    "HIGH_PRESS": "전방압박", "MID_BLOCK": "미들블록", "LOW_BLOCK": "로우블록",
}

# 감독 나이 분포 — **세계 최초 생성 시점**의 현직 감독단 기준. 이때는
# 신인부터 노장까지 다 섞여 있어야 하므로 범위가 넓다. 은퇴 선수가 감독이
# 되는 경로(from_player_id)가 생기면 그쪽은 실제 은퇴 나이를 쓰므로 이
# 값과 무관하다.
MANAGER_AGE_MIN = 35
MANAGER_AGE_MAX = 68
# [2026-09 ③-b] 게임이 돌아가는 중에 **새로 데뷔하는** 감독은 위 범위를
# 쓰면 안 된다 — 18%가 62세 이상으로 태어나 한두 시즌 만에 은퇴하고, 그
# 자리를 또 신인으로 메우는 회전문이 생긴다(20시즌 실측: 신인 650 ↔ 은퇴
# 664로 동반 상승, 무직 풀 23명까지 고갈). 데뷔는 젊게 한다.
MANAGER_ROOKIE_AGE_MIN = 34
MANAGER_ROOKIE_AGE_MAX = 48

# ════════════════════════════════════════════════════════════════
# [2026-09 신설 — 감독 시스템 ②단계] 포메이션의 전술 축 속성
#
# 신민용 판단: "DB에 preferred_formations를 JSON 같은 형태로 저장하기보다는
# 감독의 성향으로부터 후보 포메이션을 계산하는 방식이 더 자연스러워."
# 그래서 감독별 선호 목록을 저장하지 않고, 포메이션마다 "이 축에서 어디에
# 있는가"만 정적으로 적어두고 감독 성향과의 거리로 매번 계산한다. 후보
# 목록을 조정하고 싶으면 이 표만 만지면 되고, 11,000여 감독 행을 다시 쓸
# 일이 없다.
#
# 축과 부호는 감독 쪽(MANAGER_*_LEAN)과 같은 방향으로 맞춘다:
#   BUILDUP : +1 = 점유·짧은 패스에 적합 / -1 = 직선적·롱볼에 적합
#   PRESS   : +1 = 전방 압박에 적합      / -1 = 로우 블록에 적합
# 공격/수비 축은 이미 있는 FORMATION_STYLE(±1.5)을 그대로 쓴다 — 새로
# 만들면 기존 tendency_fit 계산과 어긋난다.
#
# 값을 정한 기준: 중원 인원이 많고 삼각형이 잘 서는 모양일수록 점유(+),
# 전방이 평면적이고 뒷공간으로 바로 붙이는 모양일수록 직선(-). 압박은
# 전방 인원과 높은 위치의 압박 삼각형 유무 — 5백 계열은 구조상 내려서기
# 때문에 음수.
# ════════════════════════════════════════════════════════════════
FORMATION_BUILDUP = {
    "4-4-2":      -0.6,   # 평면적인 4-4-2 — 전통적으로 다이렉트
    "4-4-1-1":    -0.3,
    "4-3-3":      +0.8,   # 중원 삼각형 + 윙 — 점유의 기본형
    "4-3-3-ATT":  +0.7,
    "4-1-4-1":    +0.6,   # 앵커 한 명이 빌드업 기점
    "4-2-3-1":    +0.7,
    "4-2-2-2":     0.0,
    "4-3-1-2":    +0.5,
    "4-3-2-1":    +0.6,
    "3-4-3":      +0.2,
    "3-4-2-1":    +0.3,
    "3-4-1-2":    +0.1,
    "3-5-2":      +0.7,   # 중원 5명 — 점유에 유리
    "3-5-1-1":    +0.6,
    "5-3-2":      -0.2,
    "5-4-1":      -0.8,   # 걷어내고 최전방 1명에게 붙이는 모양
    "5-2-3":      -0.6,
    "4-2-4":      -1.0,   # 중원 2명 — 점유 자체가 성립 안 함
    "4-1-2-1-2":  +0.4,
    "4-5-1":      +0.3,
}
if FORMATION_3322:
    FORMATION_BUILDUP["3-3-2-2"] = +0.7      # CM3·CAM2 중앙 삼각형 — 3-5-2와 같은 급
    FORMATION_BUILDUP["3-3-2-2-WB"] = +0.2   # 중앙 CM 1명
if FORMATION_4222W:
    FORMATION_BUILDUP["4-2-2-2-W"] = -0.3    # 측면 크로스형 — 4-4-2(-0.6)보다 볼란치만큼 덜 다이렉트
FORMATION_PRESS = {
    "4-4-2":      +0.4,   # 투톱이 센터백 둘을 나눠 압박
    "4-4-1-1":    +0.2,
    "4-3-3":      +0.9,   # 전방 3인 압박 — 하이프레스의 정석
    "4-3-3-ATT":  +1.0,
    "4-1-4-1":    -0.2,
    "4-2-3-1":    +0.5,
    "4-2-2-2":    +0.6,
    "4-3-1-2":    +0.4,
    "4-3-2-1":    +0.5,
    "3-4-3":      +0.9,
    "3-4-2-1":    +0.6,
    "3-4-1-2":    +0.4,
    "3-5-2":      +0.1,
    "3-5-1-1":    -0.1,
    "5-3-2":      -0.7,
    "5-4-1":      -1.0,   # 구조적으로 내려서는 모양
    "5-2-3":      -0.4,
    "4-2-4":      +0.8,
    "4-1-2-1-2":  +0.2,
    "4-5-1":      -0.5,
}
if FORMATION_3322:
    FORMATION_PRESS["3-3-2-2"] = +0.6      # 투톱 + CAM2 전방 압박 — 4-2-2-2와 같은 급
    FORMATION_PRESS["3-3-2-2-WB"] = +0.4   # 3-4-1-2와 같은 급
if FORMATION_4222W:
    FORMATION_PRESS["4-2-2-2-W"] = +0.4    # 투톱 압박 — 4-4-2와 같은 급

# 감독 성향 → 각 축에서의 목표 위치. FORMATION_* 표와 같은 척도(±1.0).
MANAGER_BUILDUP_LEAN = {"POSSESSION": 1.0, "MIXED": 0.0, "DIRECT": -1.0}
MANAGER_PRESS_LEAN = {"HIGH_PRESS": 1.0, "MID_BLOCK": 0.0, "LOW_BLOCK": -1.0}

# 기존 FORMATION_SCORE_WEIGHTS의 tendency_fit(0.3) 몫을 세 축이 나눠 갖는다.
# 합이 1.0이라 squad_fit 0.6 : 성향 0.3 : random 0.1이라는 전체 균형은
# 그대로다 — 성향 안에서만 배분이 생기는 것이라 ②가 포메이션 선택의
# "성향 비중" 자체를 키우지는 않는다.
MANAGER_STYLE_FIT_WEIGHTS = {"attack": 0.5, "buildup": 0.3, "press": 0.2}

# ════════════════════════════════════════════════════════════════
# [2026-09 신설 — 감독 시스템 ②단계] 전술엔진에 실제로 들어가는 보정
#
# 신민용 설계: "감독 A(성과주의·공격·점유 빌드업·전방 압박)와 감독 B
# (성과주의·공격·직선적 빌드업·중간 블록) 둘 다 공격적인 감독이지만 경기
# 양상이 달라질 수 있어."
#
# 그 "양상 차이"를 만드는 최소 축 두 개만 연결한다. 단위는 전부 **OVR
# 환산치**다 — 전술엔진이 이미 그 단위로 미드필드 우위(/16.0)와 레인
# 퀄리티(/24.0)를 계산하고 있어서, 새 척도를 만들지 않고 그 위에 얹는다.
#
# ── 설계 원칙: 총 득점을 흔들지 않는다 ──────────────────────────
# 각 성향은 **반대 방향 두 항을 동시에** 받는다.
#   점유 빌드업  : 점유율 ↑  /  기회 품질 ↓   (천천히, 많이, 덜 날카롭게)
#   직선적 빌드업: 점유율 ↓  /  기회 품질 ↑   (역습 — 적게, 날카롭게)
#   전방 압박    : 상대 점유 ↓ / 상대 기회 품질 ↑ (뒷공간을 내준다)
#   로우 블록    : 상대 점유 ↑ / 상대 기회 품질 ↓ (내주되 조여둔다)
# 그래서 스타일이 바뀌어도 리그 전체 득점 총량은 거의 그대로이고, 개별
# 경기의 "모양"만 달라진다. 실제로 그런지는 tools/manager_style_qa.py가
# 경기당 득점·점유율 분포를 전후 대조해서 확인한다.
#
# 값이 작아 보이는 건 의도다. 전술엔진 주석의 기존 원칙("큰 값을 주면
# 기존 득점 baseline이 흔들리므로 의도적으로 약하게")을 그대로 따른다 —
# 교체 시 자세 변경(±1.5)과 같은 크기대(帶)에 맞췄다.
# ════════════════════════════════════════════════════════════════
# 내 빌드업이 내 점유율에 주는 보정(미드필드 OVR 환산).
MANAGER_BUILDUP_POSS_EDGE = {"POSSESSION": 2.5, "MIXED": 0.0, "DIRECT": -2.5}
# 내 빌드업이 내 기회 품질에 주는 보정(레인 퀄리티 OVR 환산).
MANAGER_BUILDUP_CHANCE_EDGE = {"POSSESSION": -0.8, "MIXED": 0.0, "DIRECT": 1.2}
# **상대**의 압박 성향이 내 점유율에 주는 보정.
MANAGER_PRESS_OPP_POSS_EDGE = {"HIGH_PRESS": -2.0, "MID_BLOCK": 0.0, "LOW_BLOCK": 1.5}
# **상대**의 압박 성향이 내 기회 품질에 주는 보정.
MANAGER_PRESS_OPP_CHANCE_EDGE = {"HIGH_PRESS": 1.4, "MID_BLOCK": 0.0, "LOW_BLOCK": -1.6}
# [2026-10 신설 — 감독 모드 대비, 자리만] 공격 성향(style_attack) 축. 지금까지 공격
# 성향은 포메이션 선택에만 쓰이고 경기 안에서는 아무 효과가 없었다. 플레이어 감독이
# 고르는 4가지 전술(공격 성향·빌드업·수비 라인·관리 성향) 중 경기 엔진에 연결 자리가
# 없던 축이라 자리만 만든다 — 전부 0이라 결과는 그대로다. 수치를 넣을 때도 위 빌드업/
# 압박과 같은 원칙(반대 방향 두 항을 같이 줘서 리그 총 득점을 흔들지 않는다)을 따른다:
#   내 공격 성향  → 내 기회 품질(+)   /  상대 공격 성향 → 내 기회 품질(+, 뒷공간)
MANAGER_ATTACK_CHANCE_EDGE = {"VERY_ATTACKING": 0.0, "ATTACKING": 0.0, "BALANCED": 0.0,
                              "DEFENSIVE": 0.0, "VERY_DEFENSIVE": 0.0}
MANAGER_ATTACK_OPP_CHANCE_EDGE = {"VERY_ATTACKING": 0.0, "ATTACKING": 0.0, "BALANCED": 0.0,
                                  "DEFENSIVE": 0.0, "VERY_DEFENSIVE": 0.0}

# ════════════════════════════════════════════════════════════════
# [2026-09 신설 — 감독 시스템 ③단계] 부임 / 경질
#
# 신민용 설계: "감독 A → 경질 → 감독 B 부임 → 포메이션 재선택 → 전술
# 스타일 변경 → 선수 기용 변화 → 이적시장 요구 변화. 이렇게 해야 감독
# 교체 자체가 하나의 게임 이벤트가 돼."
#
# 경질 판정의 축은 **구단 목표 대비 성적**이다. 같은 10위라도 우승이
# 목표인 빅클럽이면 경질감이고, 잔류가 목표인 승격팀이면 대성공이다 —
# 순위 절대값이 아니라 "목표 백분위를 얼마나 밑돌았는가"로 잰다.
# ════════════════════════════════════════════════════════════════
# 구단 목표별 "기대 순위 백분위"(0.0=1위, 1.0=최하위). 이 선을 넘어가면
# 넘어간 만큼 경질 확률이 붙는다. _infer_team_ambition이 돌려주는 네 값과
# 키가 정확히 일치해야 한다.
MANAGER_AMBITION_TARGET_PCT = {
    "우승 도전":   0.15,
    "상위권 도전": 0.35,
    "중위권 안정": 0.65,
    "강등 회피":   0.85,
}
# 목표를 달성해도 깔리는 기본 경질 확률(구단 목표가 높을수록 자리가 덜
# 안전하다 — 빅클럽 감독은 잘해도 흔들린다).
MANAGER_SACK_BASE = {
    "우승 도전":   0.10,
    "상위권 도전": 0.07,
    "중위권 안정": 0.05,
    "강등 회피":   0.09,
}
# 목표 백분위를 1.0(리그 전체 폭)만큼 밑돌 때 붙는 추가 확률. 실제로는
# miss가 0.3~0.5 정도가 흔하므로 체감 가산은 0.25~0.45다.
MANAGER_SACK_MISS_SLOPE = 0.90
# 부임 첫 시즌은 웬만하면 안 자른다(허니문). 이 시즌 수 이하면 확률에
# 아래 배수를 곱한다.
MANAGER_SACK_HONEYMOON_YEARS = 1
MANAGER_SACK_HONEYMOON_MULT = 0.25
# 오래 버틴 감독은 신뢰가 쌓여 조금 더 안전하다.
MANAGER_SACK_TENURE_SAFE_YEARS = 5
MANAGER_SACK_TENURE_SAFE_MULT = 0.85
# 확률 상하한 — 아무리 못해도 100%는 아니고, 아무리 잘해도 0%는 아니다.
MANAGER_SACK_MIN = 0.02
MANAGER_SACK_MAX = 0.65

# ════════════════════════════════════════════════════════════════
# [2026-09 신설 — 감독 시스템 ③-b] 감독 직업 시장
#
# 신민용 확정: "경질은 감독 이동의 한 종류일 뿐이어야 해. 감독 이동을
# '경질 시스템'이 아니라 '감독 커리어 이동 시스템'으로 보는 게 맞다."
#
# ── 직장 수준(job_level, 0~100) ─────────────────────────────────
# "이 자리가 얼마나 높은 수준인가". 새 티어 체계를 만들지 않는다 —
# 신민용 지적대로 리그·국가 등급이 이미 있다. 셋을 곱/더해서 하나의
# 숫자로 접는다:
#   1) 리그 등급   constants.get_country_league_grade() — S는 5대 리그,
#                  A는 포르투갈·튀르키예·네덜란드급. 신민용이 말한
#                  Tier 1/2 구분이 이미 이 표다.
#   2) 리그 부수   leagues.tier — 같은 나라라도 1부와 3부는 다른 직장.
#   3) 구단 위상   prestige_clubs.prestige_level() — 같은 EPL이라도
#                  맨시티와 승격팀을 같은 자리로 보면 안 된다.
# ════════════════════════════════════════════════════════════════
# [2026-09 버그수정 — ③-c 작업 중 발견] "SS"가 빠져 있었다. get_country_league_grade는
# 잉글랜드에만 "SS"를 주는데(다른 5대 리그는 "S"), 이 표에 SS가 없어서
# _manager_job_level의 .get(grade, 10.0) 폴백이 걸려 **프리미어리그가 게임에서
# 가장 낮은 자리(10.0, F등급 값)로 평가됐다.** 결과적으로 ③-b에서 잉글랜드
# 클럽은 전부 최하위 직장 취급이라 신인이 맨시티에 자유롭게 데뷔할 수 있었고
# (10.0 ≤ 신인 상한 62), 반대로 아무도 EPL로 "올라가지" 않았다(이직은 자리
# 수준이 올라야 하는데 EPL이 강등으로 보였다). ③-b QA 7종이 전부 통과했는데도
# 안 잡힌 이유는 자리 수준 자체가 일관되게 틀렸기 때문이다.
MANAGER_JOB_LEAGUE_GRADE_LEVEL = {
    "SS": 108.0,   # 잉글랜드 — 5대 리그 중에서도 한 단계 위로 본다
    "S": 100.0, "A": 78.0, "B": 60.0, "C": 45.0, "D": 32.0, "E": 20.0, "F": 10.0,
}
# 자리 수준 상한. 예전엔 100이라 위상 가산점(최대 +15)이 통째로 잘려 스페인
# 1부 빅클럽과 중위팀이 똑같이 100이 됐다. SS×위상3 = 123까지 살려둔다.
MANAGER_JOB_LEVEL_CAP = 130.0
# 부수 배수 — 1부 대비. 표보다 깊은 부수는 마지막 값.
# [2026-10 ⑤ 하향 문제 확정, 신민용 — 6~8부 분리] 예전 [1.0, 0.62, 0.42, 0.30, 0.22]는 5부 이하를
# 전부 0.22로 묶어 잉글랜드 5~8부가 같은 자리 수준(23.8)이었다 — 5부→8부는 "같은 급 이동",
# 3부(45.4)→8부도 수준 차 21.6 < 한 단계(22)라 하향 굴림 1.0으로 통과. 원인은 평판 0이 아니라
# 이 눈금(평판 0의 2부수+ 하락률은 다른 저평판과 같음). 하한·하향 굴림·평판·후보 순서는 그대로
# 두고 배수만 나눴다. 잉글랜드: 5부 23.8 / 6부 18.4 / 7부 14.0 / 8부 10.8.
# 5시즌 × 2시드(같은 시작 세이브, 기준선 대비 합): 3부수+ 하락 8→5, 4부→7·8부 5→3, 3부+→5부↓ 9→5,
# 5부→7·8부 40→16, 5부→6부 75→53. 남은 건 무직 기간 하한 완화(연 −0.07) 경로 — 의도된 것.
# 6~8부 부임 1,096→1,130(재취업 위축 없음), 클럽 공석·이직·신인·무직·전체 감독 능력 그대로.
# 7·8부 감독 능력 약 −3: 해마다 새 부임 차이가 −3 안팎으로 일정(누적 아님) — 예전엔 7·8부
# 감독만 팀 OVR보다 +1/+4 높았고(5~8부가 5부 수준으로 환산), 지금은 −2/+2로 위 부수 흐름에 맞음.
# 타국→5대리그(+브라질) 6부↓ 유입은 약 2배(C~F 리그 1~3부 출신)지만 최종 외국인 비율은 늘지 않음.
# 5부(10.7 하한)→8부(10.8)는 평판 0·무직 0년에도 간신히 통과 — 지금은 막지 않는다.
# 기존 세이브의 무직 감독 최근·최고 수준은 database._migrate_manager_tier_scale_v1이 1회 옮긴다.
MANAGER_JOB_TIER_MULT = [1.0, 0.62, 0.42, 0.30, 0.22, 0.17, 0.13, 0.10]
# 위 6~8부 분리 이전 배수 — 기존 세이브 1회 마이그레이션(옛 눈금 값 판별)에만 쓴다.
MANAGER_JOB_TIER_MULT_LEGACY_V1 = [1.0, 0.62, 0.42, 0.30, 0.22]
# 구단 위상(prestige_level 0~3)이 더하는 가산점.
MANAGER_JOB_PRESTIGE_BONUS = [0.0, 4.0, 9.0, 15.0]

# ── 계약 ────────────────────────────────────────────────────────
# 부임 시 계약 기간(시즌). 직장 수준이 높을수록 길게 준다 — 빅클럽이
# 단기계약을 주는 일은 드물다.
MANAGER_CONTRACT_YEARS_MIN = 2
MANAGER_CONTRACT_YEARS_MAX = 4
# 계약이 끝났을 때 구단이 재계약을 제안할 기본 확률. 목표 대비 성적이
# 좋을수록 올라간다(아래 slope).
MANAGER_RENEW_BASE = 0.55
MANAGER_RENEW_PERF_SLOPE = 0.80      # (목표 백분위 - 실제 백분위)에 곱함
MANAGER_RENEW_MIN = 0.05
MANAGER_RENEW_MAX = 0.95

# ── 자발적 이직 ─────────────────────────────────────────────────
# 신민용 확정: "감독이 잘해서 더 큰 팀으로 올라가는 거지." 현직 감독이
# 더 높은 수준의 공석을 제안받았을 때 수락할 기준.
# 새 자리가 현재 자리보다 이만큼(job_level 차) 높아야 제안 대상이 된다.
MANAGER_MOVE_MIN_GAIN = 8.0
# 그 차이가 클수록 수락 확률이 오른다(차이 30이면 +0.45).
MANAGER_MOVE_ACCEPT_BASE = 0.25
MANAGER_MOVE_ACCEPT_SLOPE = 0.015
MANAGER_MOVE_ACCEPT_MAX = 0.85
# 한 시즌에 자발적 이직으로 팀을 옮길 수 있는 현직 감독 비율 상한 —
# 안 걸면 상위 리그 공석이 생길 때마다 연쇄 이동이 폭주한다.
MANAGER_MOVE_MAX_SHARE = 0.25

# ── 채용 매칭 ───────────────────────────────────────────────────
# 신민용 확정: "처음부터 복잡한 능력치 시스템을 넣기보다 너무 어울리지
# 않는 이직만 방지하는 방식이 좋습니다." 그래서 점수가 아니라 **거리**로
# 본다 — 자리 수준과 감독 경력 수준이 가까울수록 좋은 후보.
# 경력이 자리보다 이만큼 넘게 낮으면 아예 후보에서 뺀다(하위 리그 10위
# 감독이 5대 리그 우승 경쟁팀에 가는 일을 막는다).
MANAGER_HIRE_MAX_UNDERQUALIFIED = 22.0
# 반대로 경력이 자리보다 너무 높으면 구단은 좋아해도 감독이 안 간다 —
# 그 판정은 위 이직 수락 확률이 맡으므로 여기선 후보에서 빼지 않는다.
MANAGER_HIRE_NOISE = 6.0             # 매칭 점수에 섞는 무작위 폭
# 후보 풀에 자리 수준에 맞는 감독이 아무도 없을 때(예: 5대 리그 공석이
# 여러 개 동시에 났는데 그 수준 경력자가 이미 다 취업한 시즌) 구단은
# 신인을 데려오는 게 아니라 **한 단계 아래에서 끌어올린다**. 그 한 번에
# 한해 위 상한을 이만큼 넓힌다. 이걸 안 두면 빅클럽 공석이 신인으로
# 채워진다(실측: 10시즌 동안 5대 리그 1부 데뷔 45명).
MANAGER_HIRE_STRETCH_EXTRA = 18.0
# 공석을 무직 풀에서 채우지 못했을 때 신규 감독을 만든다. 무직 풀이
# 넉넉해도 항상 이 비율만큼은 신인이 들어온다(감독 세대교체).
MANAGER_HIRE_ROOKIE_SHARE = 0.20
# 단, 신인은 아무 자리에나 데뷔하지 못한다 — 신민용 원칙("너무 어울리지
# 않는 이직만 방지")은 채용에도 같이 걸려야 한다. 이 수준 이하 자리는
# 신인 등용이 자유롭고(위 비율 그대로), MAX까지 선형으로 줄어들며,
# MAX를 넘는 자리에는 신인이 데뷔할 수 없다.
#   참고 수준: SS 1부 108 · S 1부 100 · SS 2부 67 · A 1부 78 · B 1부 60
# 즉 신인은 하부 리그나 작은 나라 1부에서 시작하고, 5대 리그·A급 1부는
# 경력자만 간다.
MANAGER_ROOKIE_FULL_LEVEL = 30.0
MANAGER_ROOKIE_MAX_LEVEL = 62.0


# ════════════════════════════════════════════════════════════════
# [2026-09 신설 — 감독 시스템 ③-c] 감독 실적/명성 + 상한/하한
#
# 신민용 확정 사항 그대로:
#   · "career_best_level을 없애기보다는 그 값을 기본적인 '경력 최고점'으로
#     유지하고, 그 위에 실제 실적을 추가하는 방식이 안전해 보여."
#   · "높은 수준의 감독이 갑자기 지나치게 낮은 곳으로 추락하지 않는다."
#     — 절대 하락 금지가 아니라 **추락 방지**다. 한 단계 하락은 정상.
#   · "과거 최고점과 최근 수준을 같이 봐야 한다." — 2010~18 EPL이었다가
#     2019~22 챔피언십, 지금 무직인 감독을 EPL 감독과 같이 취급하면 안 됨.
#
# ── 명성(reputation) 0~100 ──────────────────────────────────────
# 실적을 하나로 접은 값. 우승은 종류별 가중치가 다르고(대륙대회 > 리그 >
# 컵), 자리 수준으로 보정한다 — 하부 리그 10연패와 5대 리그 우승 1회를
# 같게 볼 수 없다. 목표 달성률과 최근 성적(EWMA)이 여기에 더해진다.
MANAGER_REP_TITLE_W = {            # 우승 1회당 기본 점수
    "league": 6.0,                 # 리그 우승
    "cup": 2.5,                    # 국내컵/하부컵/국내슈퍼컵
    "cont": 10.0,                  # 챔스/유로파/컨퍼런스/대륙슈퍼컵/클럽월드컵
    "intl": 12.0,                  # 대표팀 대회(월드컵/대륙컵)
}
# 우승 점수는 그 자리 수준에 비례한다(기준 100). 하부 리그 우승이 EPL
# 우승과 같은 점수를 받으면 명성이 하부 리그 연패로 세탁된다.
MANAGER_REP_TITLE_LEVEL_REF = 100.0
MANAGER_REP_TITLE_LEVEL_FLOOR = 0.25   # 아무리 낮은 자리 우승도 이 비율은 인정
# 목표 달성률 기여 — 달성 1회당 +, 미달 1회당 −. 달성 쪽은 우승과 같은
# 자리 수준 보정을 받는다(3부 팀 목표 달성이 빅클럽 목표 달성과 같은
# 점수면 하부 리그에서 명성을 세탁할 수 있다 — 실측: 하부 10연패 감독
# 명성 40.6 중 16점이 이 항이었다). 미달은 보정하지 않는다 — 어느
# 수준이든 목표를 못 지킨 건 같은 흠이다.
MANAGER_REP_TARGET_HIT = 1.6
MANAGER_REP_TARGET_MISS = 1.1
# 최근 성적 EWMA(−1~+1) 기여. 오래된 실적보다 최근이 중요하다.
MANAGER_REP_RECENT_W = 14.0
MANAGER_REP_RECENT_ALPHA = 0.40    # EWMA 계수(클수록 최근 시즌 비중 큼)
# [2026-10 개정 — 6번 ③-2 성적→평판, 신민용 확정: 교체형] "최근 성적"의 기준을
# 구단 목표(야망) 달성도 → **시즌 시작 당시 실제 경기 전력 대비 순위**로 바꾼다.
#   · 예상 순위 = 시즌 시작 때 저장한 경기 전력(팀 OVR + 명문 보너스 + 포메이션
#     보정 — 감독 능력 보정은 제외, 자기 능력이 자기 기대치에 들어가지 않게)의
#     리그 내 순서. teams.exp_strength(시즌 시작 시 기록, 시즌 중 이적으로 사후에
#     바뀌지 않는다).
#   · 성적 = clamp(((예상 순위 − 실제 순위) / (팀 수 − 1)) / OVER_REF, −1, 1)
#     — 20팀 리그에서 7계단 이상 기대 이상이면 만점. 강팀 예상 1위 → 2위는 −0.15.
#   · 구단 목표는 그대로 경질·재계약·목표 달성/미달 기록에만 쓴다(역할 분리).
#   "target"으로 두면 예전(목표 기준)과 같다 — 기준선 비교용.
MANAGER_REP_PERF_BASIS = "strength"
MANAGER_REP_PERF_OVER_REF = 0.35

# [2026-10 신설 — 6번 ③-3-1 후보 풀 수집 순서, 신민용 확정]
# 감독 시장이 공석마다 후보를 모을 때(무직 24 / 현직 12 정원) 예전엔 **낮은 경력
# 칸부터 위로, 같은 칸은 감독 번호 순**으로 채우다 정원에서 멈췄다 — 평판·근접도와
# 무관하게 잘려서 평판 1위 후보가 풀에 못 들어가는 경우가 상위 자리 92%·중위 87%.
# "near": 자리 수준에 가까운 칸부터 모으고, 같은 거리(5단위 칸)끼리는 평판 높은
# 순(그다음 번호 순)으로 자른다. 근접도가 기본이고 평판은 같은 거리 안에서만
# 가르는 보조다. 정원·점수·상한·능력 적합도·잡음은 그대로(풀 진입 순서만).
# "legacy"면 예전 순서 — 기준선 비교용.
# "mixed"(2026-10 혼합형): 무직 24 = near 18 + 아래에서 끌어올리기 6, 현직 12 = 9 + 3.
#   끌어올리기 슬롯 = 자리 칸보다 낮은 칸의 남은 후보 중 평판 높은 순(모자라면 near로).
#   near 단독은 평판 1위 누락을 없앴지만 고능력·저평판 감독의 상위 이동을 22.7%→14.2%로
#   떨어뜨려서(예전 순서가 우연히 하던 "아래에서 끌어올리기"가 사라짐) 혼합형을 시험.
# [2026-10 확정 — ③-3-1] 6시즌 3안 비교(예전/near/혼합) 결과 혼합 1/4 채택:
# 평판 1위 누락 58%/34%→0%/0%, 과승진 3.98→3.61%, 상위 50 감독 능력 하락 완화.
# "legacy"로 두면 예전 순서.
MANAGER_POOL_ORDER = "mixed"
# [2026-10 ③-3-2] 혼합형 "끌어올리기" 슬롯의 정렬 기준 — "reputation"(평판 순) /
# "recent_perf"(③-2의 전력 대비 성적 EWMA 0.4 — 평판이 낮아도 지금 기대 이상인
# 감독을 포착). 다른 건 그대로(혼합 비율·정원·점수식·상한).
# 6시즌 비교: recent_perf 정렬은 평판 정렬보다 나아지지 않아(고능력·저평판 상위 이동
# 17.9→15.6%, 운 좋은 승진 9.0→8.7%, 차이는 시드 잡음 수준) 평판 정렬 유지.
MANAGER_POOL_PULL_KEY = "reputation"
# [2026-10 ③-3-2' 실험] 클럽 감독 시장 후보 점수에 최근 성적(③-2의 전력 대비 성적
# EWMA, −1~+1) × 이 값을 더한다. 근접도 ≫ 최근 성적 > 평판 순서가 되게(최대 ±W).
# 0이면 예전 점수와 비트 단위로 같다. 이직 상한·근접도·평판 계수는 그대로.
# 6시즌 실험(×8) 결과 미채택: 과승진 3.61→5.5%, 운 좋은 승진 9.0→16.0%, 상위 이동
# 감독의 (능력−원래 팀) +0.21→−0.21 — 최근 성적은 한두 시즌 운이 커서 "잘한 감독"보다
# "운 좋은 감독"을 올렸다. 그래서 0(꺼짐). 실험 재현용으로 스위치만 남긴다.
MANAGER_HIRE_PERF_W = 0.0

# ════════════════════════════════════════════════════════════════
# [2026-10 신설 — 신민용 리포트: "성적이 괜찮아도 갑자기 경질하고 재부임하고"]
# 실측(6시즌): 클럽 경질의 40%가 전력 기대 이상/기대대로 시즌 뒤였고, 대표팀은
# 경질 41건 중 27건(66%)이 같은 나라에 다시 부임했다. 원인 둘:
#  ① 경질 확률의 기본값(클럽 5~10%/시즌, 대표팀 5%/대회)이 목표를 채워도 그대로
#     붙는다 → 목표를 채웠으면 기본값에 이 배율만 남긴다(목표 미달분은 그대로).
#  ② "그 자리에서 방금 나간 감독"을 후보에서 빼는 규칙이 없다 → 경질은 5년,
#     계약 만료는 2년 동안 같은 팀(대표팀은 같은 나라) 후보에서 제외. 이직·은퇴·
#     대표팀 이동 등은 제한 없음.
# ════════════════════════════════════════════════════════════════
MANAGER_SACK_MET_MULT = 0.25
# [2026-10 클럽 경질 확정, 신민용 — 승격·우승하고도 경질되는 문제] 클럽 계약 중 경질 확률만 바꾼다
# (대표팀 national_sack_pressure는 위 MANAGER_SACK_MET_MULT 그대로). 재계약 판정·목표 달성/미달 실적
# 집계·허니문 ×0.25·5년+ ×0.85는 그대로.
#   목표 미달(승격·우승 아님) → base + 미달폭 × 0.90, 최소 MANAGER_SACK_MIN(2%) / 최대 65%
#   목표 달성                → base × TARGET_MET_MULT, 최소 MET_FLOOR(0%)
#   승격                     → 순위 목표와 무관하게 목표 달성으로(경질 판정에서만)
#   리그 우승                → base × CHAMPION_MULT(우승 도전이면 1.0%, 허니문 0.25%)
# 3시즌 × 2시드(같은 시작 세이브, 단계마다 하나씩): ① 달성 시 2% 바닥 제외 — 바닥은 상위권·중위권
# 달성에만 걸려 있었음(우승 도전 0.10×0.25=2.5%는 원래 바닥 위). ② 승격 후 경질 65건 중 38건이
# "승격했지만 순위 백분위 미달"(평균 13.3%) → 2건. ③ 우승 후 경질 29 → 14(평균 0.96% → 0.37%).
# 미달 경질·재취업은 그대로, 전체 경질 약 −2%, 공석 약 −0.5%, 무직 −30~55명.
MANAGER_SACK_TARGET_MET_MULT = 0.25
MANAGER_SACK_MET_FLOOR = 0.0
MANAGER_SACK_PROMOTION_COUNTS_AS_TARGET = True
MANAGER_SACK_CHAMPION_MULT = 0.10
MANAGER_REHIRE_BAN_YEARS = {"sacked": 5, "contract_end": 2, "cond_fail": 5}     # cond_fail = 구단주의 조건 미달 해지(owner_conditions)
# 자리 수준 자체도 명성의 일부 — 큰 팀을 오래 맡은 것 자체가 경력이다.
MANAGER_REP_LEVEL_W = 0.22         # 평균 자리 수준 × 이 값
MANAGER_REP_MAX = 100.0

# ── 상한: 이 감독이 갈 수 있는 최고 수준 ────────────────────────
# 최근 수준(또는 감가된 최고점) + 여유 + 명성 보너스.
# [SLACK은 건드리면 안 되는 값] MANAGER_MOVE_MIN_GAIN(8.0)보다 충분히 커야
# 한다. 세계 최초 시즌엔 전원이 명성 0이라 상한이 정확히 (최근 수준 +
# SLACK)인데, 이게 좁으면 승진 경로가 막힌다. 12로 뒀다가 실측에서
# **이직 216 → 60으로 붕괴**하고, 막힌 상위 공석이 신인 생성으로 떨어져
# 신인이 데뷔 상한을 넘는 자리에 571명 앉았다. 그래서 "한 단계"(=
# MANAGER_STEP_LEVEL 22)로 넓혔다 — 명성 없이도 한 단계 위까지는 노려볼 수
# 있고, 그 위는 명성이 있어야 한다.
MANAGER_CEIL_SLACK = 22.0          # 명성 0이어도 최근 수준보다 이만큼 위까지
MANAGER_CEIL_REP_GAIN = 32.0       # 명성 100이면 상한이 이만큼 더 올라간다
# ── 최상위 자리는 명성이 있어야 간다 ───────────────────────────
# 상한을 한 단계로 넓히면 EPL 중위 감독이 곧바로 빅클럽에 갈 수 있게 된다.
# 척도 전체를 비틀어 막는 대신, "빅클럽은 명장이 간다"를 그대로 규칙으로
# 둔다 — 이 수준을 넘는 자리는 최소 명성을 요구한다.
#   참고: 맨시티 123 · EPL 1부 108 · 라리가 빅클럽 115 · 라리가 1부 100
MANAGER_ELITE_LEVEL = 112.0
MANAGER_ELITE_MIN_REP = 25.0
# 최근 성적이 나쁘면 위 여유분을 깎는다. 이게 없으면 "A급 팀 1시즌 12위"
# 감독도 명성과 무관하게 최근 수준 +12까지 올라갈 수 있어서, ③-c가 실적을
# 반영한다는 말이 무의미해진다(실측: 그 감독의 상한이 100.3 = 라리가 중위).
MANAGER_CEIL_MISS_PENALTY = 14.0
# 최고점 감가 — 최고점을 찍은 지 오래되면 그만큼 덜 인정된다.
MANAGER_BEST_DECAY_START = 3       # 이 시즌이 지난 뒤부터 감가
MANAGER_BEST_DECAY_PER_YEAR = 0.04
MANAGER_BEST_DECAY_FLOOR = 0.55    # 아무리 오래돼도 최고점의 이 비율은 남음

# ── 하한: 이 감독이 떨어질 수 있는 최저 수준 ────────────────────
# 최근 수준에 비례한다. 절대값이 아니라 비율이라야 척도 전체에서 같은
# 의미가 된다(EPL 108 → 48.6 / 대한민국 1부 60 → 27).
#   실측 대조(신민용이 든 사례):
#     EPL 108 → 챔피언십 67 ○ / 포르투갈 1부 78 ○ / 잉글랜드 4부 32 × / 7부 24 ×
MANAGER_FLOOR_RATIO = 0.45
MANAGER_FLOOR_REP_BONUS = 0.10     # 명성 100이면 하한 비율이 이만큼 올라간다
MANAGER_FLOOR_JOBLESS_DROP = 0.07  # 무직 1시즌마다 하한 비율을 이만큼 낮춘다
MANAGER_FLOOR_MIN_RATIO = 0.18     # 아무리 오래 무직이어도 이 아래로는 안 감
# 허용 구간 안에서도 하향 폭이 클수록 확률이 낮다 — 신민용 표 그대로:
#   같은 수준 매우 자연스러움 / 1단계 자연스러움 / 2단계 낮음 / 3단계 매우 낮음
MANAGER_STEP_LEVEL = 22.0          # "한 단계" = 자리 수준 이만큼
MANAGER_STEP_DOWN_MULT = (1.0, 0.85, 0.35, 0.10)   # 0·1·2·3단계 하락
MANAGER_STEP_DOWN_TAIL = 0.04      # 4단계 이상(하한 안쪽이어도) 사실상 희박

# ── 후보 검색 창 ────────────────────────────────────────────────
# 상한 공식상 자리 수준 lv를 감당할 수 있는 감독의 최소 경력은
# lv - (SLACK + REP_GAIN)이다. 버킷 훑는 범위를 이 값에서 뽑는다 —
# 손으로 적은 숫자를 따로 두면 상한 공식을 바꿀 때 같이 안 바뀐다.
MANAGER_CAND_WINDOW = MANAGER_CEIL_SLACK + MANAGER_CEIL_REP_GAIN

# ── ⑤ 클럽 ↔ 대표팀 ────────────────────────────────────────────
# 신민용 확정: "대표팀과 클럽은 같은 티어 축으로 비교하면 안 됨",
# "감독 국적 ≠ 대표팀 국적", "국적은 선호도 정도의 가중치로만".
#
# 대표팀 자리 수준은 **countries.grade**(국대 강도, get_country_grade)로
# 잰다. 클럽 쪽 COUNTRY_LEAGUE_GRADE와는 다른 표다 — 사우디처럼 리그
# 등급과 국대 등급이 갈리는 나라가 있어 섞으면 안 된다.
# 숫자는 클럽 축과 대략 맞춰 둔다(S급 국대 105 ≈ EPL 108): 그래야 한 축
# 위에서 비교하고, 종류를 바꾸는 부임에만 아래 계수를 곱하면 된다.
# [폭이 좁은 이유] 클럽 축을 그대로 쓰면 안 된다. 신민용 사다리는
#   대한민국 → 일본 ◎ / 태국 ○ / 동남아 중위권 ○ / 아프리카 1부 △ / 아프리카 3부 클럽 ×
# 인데, 국대 등급을 클럽처럼 105~14로 펼치면 태국(D)이 38이 되어 하한에
# 걸려 **차단**된다. 대표팀 자리는 약체국이라도 한 나라의 대표팀이라
# 자리의 격 자체는 그렇게까지 벌어지지 않는다 — 그래서 S~F를 105~44로
# 좁게 잡는다. 이러면 태국(58)이 허용되고 아프리카 3부 클럽(≈19)은
# 여전히 차단된다.
MANAGER_NATIONAL_GRADE_LEVEL = {
    "S": 105.0, "A": 88.0, "B": 76.0, "C": 66.0, "D": 58.0, "E": 50.0, "F": 44.0,
}
# 클럽↔대표팀 전환은 장벽이 아니라 확률 차이로 둔다.
MANAGER_KIND_SWITCH_MULT = 0.45
# 자국 대표팀 선호 — 후보 점수에 더하는 **약한** 가산점이다. 필터가 아니다
# (유럽 감독이 다른 나라 대표팀을 맡는 건 자연스러운 커리어).
MANAGER_NAT_PREF_BONUS = 4.0


# ════════════════════════════════════════════════════════════════
# [2026-10 신설 — 6번 감독 능력치 1단계, 신민용 확정]
#   manager_ability   1~100  실제 감독 실력. 눈금은 **팀 OVR과 같은 눈금**
#                            (팀 전력 92 → 감독 90~94가 자연스러운 후보).
#   manager_potential 1~100  숨은 상한 — 성장(3단계)이 여기서 멈춘다.
#   reputation               기존 그대로(외부에서 인정받는 정도 — 능력과 별개).
#   나이는 능력 감쇠에 쓰지 않는다(무직 장기화·장기 목표 미달이 하락 요인 — 3단계).
#   → [2026-10 ④ 개정] 60세부터 노화. 아래 "6번 ④" 블록(MANAGER_GROWTH_*) 참고.
# 목표 분포(강제 인원이 아니라 생성 공식이 자연스럽게 만드는 분포):
#   90+ ≈ 세계 25명 · 95+ ≈ 2~4명 · 85+ ≈ 100~120명 · 80+ ≈ 300~400명
# 팀 OVR을 그대로 쓰면 90+ 팀이 96개라 90+ 감독도 그만큼 나온다 — 그래서
# 상위권만 "순위 → 능력" 기준점으로 눌러 담고, 70 아래는 팀 눈금 그대로 둔다.
# ════════════════════════════════════════════════════════════════
# (현역 감독 전체 중 순위, 그 순위의 능력) — 사이는 로그 순위로 보간.
MANAGER_ABILITY_RANK_ANCHORS = ((1, 98.0), (3, 95.0), (10, 92.0), (25, 89.6),
                                (120, 85.0), (380, 80.0))
MANAGER_ABILITY_IDENTITY_BELOW = 70.0   # 이 아래는 팀 OVR 눈금 그대로
MANAGER_ABILITY_MIN = 20
MANAGER_ABILITY_MAX = 99
# 초기 능력의 재료 — 지금 자리(재직 중이면 그 팀 OVR, 아니면 최근 자리 수준을
# OVR로 환산)와 최고 경력 수준의 가중 합 + 명문 구단·명성·우승 보정 + 잡음.
# (신민용 예: 최고 90 / 최근 74 / 평판 91 → 74~80, 최고 90 / 최근 89 → 88~92)
MANAGER_ABILITY_W_RECENT = 0.75
MANAGER_ABILITY_W_BEST = 0.25
MANAGER_ABILITY_PRESTIGE_BONUS = (0.0, 1.5, 3.5, 6.0)   # 월드클래스는 명문팀에서 시작
MANAGER_ABILITY_REP_SLOPE = 0.04        # (명성 - 50) × 이 값
MANAGER_ABILITY_TITLE_BONUS_MAX = 4.0
MANAGER_ABILITY_JOBLESS_DROP = 0.5      # 무직 1년마다(최대 4년치)
MANAGER_ABILITY_NOISE = 2.5
# 대표팀 감독의 "지금 자리"는 국대 스쿼드 OVR이 아니라 국대 자리 수준(국대 등급)을
# 팀 OVR 눈금으로 환산한 값으로 본다 — 국대 스쿼드 OVR은 전 세계 리그에서 뽑은
# 상위 11명이라 상위 10개국이 95 근처로 몰려 있어서(세네갈 대표팀 감독 91 같은
# 결과), 그대로 쓰면 월드클래스 감독이 대표팀에 몰린다.
# 숨은 상한 — 능력 + |N(0, σ)| × 여유 배율. 젊을수록 성장 여지가 크다(하락이 아니라
# 여지의 차이). 이미 높은 감독일수록 여유를 줄인다 — 90+ 상한은 매우 희소, 95+ 극소수.
MANAGER_POTENTIAL_SIGMA_BY_AGE = ((40, 8.0), (50, 6.0), (60, 3.5), (200, 1.5))
MANAGER_POTENTIAL_TOP_REF = 97.0        # 여유 배율 = (이 값 - 능력) / 20, 0.15~1.0
# ════════════════════════════════════════════════════════════════
# [2026-10 개정 — 6번 ② 신규 감독 능력 분포 · 잠재력 공급, 신민용 확정]
# 시즌 중 데뷔하는 신인 감독. 예전 규칙(첫 팀 OVR −6, 30~80)은 사실상 안 쓰였다 —
# 시즌 시장의 신인은 한 해 400~800명이라 "300명 이상이면 대량 경로" 분기를 타서
# 세계 생성용 순위 변환 공식으로 만들어지고 있었다(실측: 첫 팀 OVR −1.5, 최고 82).
# 이제 신인은 항상 아래 규칙으로 만든다(manager_ability, mode="rookie").
#   능력  = 첫 자리 요구 능력(팀 OVR) + N(OFFSET, SD) + 재능 꼬리(드묾)
#           — 대부분은 첫 자리 근처, 드물게 자리보다 훨씬 높은 "증명 안 된" 감독.
#             자리 수준 상한/평판은 그대로라 높은 능력이 곧장 빅클럽으로 가지 않는다.
#   잠재력 = 능력 + 여유. 대부분은 예전 식(|N(0, σ나이)| × 여유 배율), 소수만
#           "늦게 피는" 꼬리로 크게 벌어진다(예: 68/84, 74/91, 79/95).
#           90 위는 SOFTCAP으로 눌러 95+ 잠재는 극소수로 둔다.
# 목표(시장 한 해 신인 600~800명 기준, 몬테카를로 출발점 — 실측 후 조정):
#   능력 80+ 연 4명 안팎 · 85+ 연 1명 · 90+ 몇 년에 1명
#   잠재 85+ 연 10명 안팎 · 90+ 연 3~4명 · 95+ 몇 년에 1명
# 잠재력은 ④ 성장 단계에서 "성장이 멈추는 곳"으로 쓰인다(지금은 저장만).
# ════════════════════════════════════════════════════════════════
MANAGER_ROOKIE_ABILITY_OFFSET = -2.0
MANAGER_ROOKIE_ABILITY_SD = 2.5
MANAGER_ROOKIE_ABILITY_RANGE = (20, 92)
# 재능 꼬리 — (확률, 가산 최소, 가산 최대). 위에서부터 차례로 누적 확률.
# [2026-10 ② 1차 조정, 신민용 확정] 수재 1.5%→1.0%, 천재 0.2%→0.1% — 능력 90+
# 신인만 확실히 희소하게(목표 연 0.3~0.5명), 80~89는 크게 안 건드린다.
MANAGER_ROOKIE_TALENT_TIERS = ((0.001, 18.0, 28.0),     # 천재
                               (0.010, 10.0, 18.0),     # 수재
                               (0.080, 4.0, 9.0))       # 유망
# 늦게 피는 꼬리 — (확률, 여유 최소, 여유 최대). 안 걸리면 예전 식.
MANAGER_ROOKIE_BLOOM_TIERS = ((0.005, 20.0, 30.0),
                              (0.045, 12.0, 20.0),
                              (0.200, 6.0, 12.0))
# 잠재 90 위는 (잠재 − 90) × 이 배율로 눌러 담는다.
MANAGER_POTENTIAL_SOFTCAP = (90.0, 0.6)

# ════════════════════════════════════════════════════════════════
# [2026-10 신설 — 선수 출신(선출) 감독 전환 최소판, 신민용 확정]
#   은퇴한 AI 선수가 "은퇴"로 끝나지 않고 감독으로 이동한다. 같은 사람이다:
#   managers.from_player_id = ai_players_retired.id(= 선수 코드 AI…의 원본).
#   · 이름은 선수 쪽이 원본 — AI 이름이면 AI 코드, 선수 때 지은 이름이면 그 이름.
#     감독 화면에서 바꾸면 선수 이름 표(ai_player_custom_names)에 써서 두 화면이
#     항상 같다. MG 코드는 감독 표의 고유 번호로만 남는다(검색·툴팁).
#   · 국적·나이는 선수 기록 그대로. 국대 출전 기록이 있으면 국적 변경 불가(선수 규칙).
#   · 능력·잠재력은 ② 신인 규칙 그대로(선수 OVR 미반영 — ⑥에서 결정).
#   신인 감독을 만들 때 이 확률로 "정해진 국적"의 최근 은퇴 선수 중에서 고른다.
#   후보가 없으면 지금처럼 비선출 신인. 나라별 비율·스타 출신 우대 등은 ⑥.
# ════════════════════════════════════════════════════════════════
# [2026-10 ⑥ 확정, 신민용] 선출 신인의 첫 자리 — 그 국적 은퇴 선수 풀에서 무작위가 아니라 선수 시절 최고
# OVR(peak_ovr)이 그 자리 팀 전력에 가까울수록 잘 뽑힌다(가우스 가중 σ, 바닥 FLOOR라 누구나 뽑힐 수는 있음).
# 신인 수·선출 비율·신인 능력 생성식·신인 자리 상한(62)·시장 점수식은 그대로 — 바뀌는 건 "누가 어느 자리로
# 데뷔하나"뿐. 5시즌(12345) 판정: 최고 OVR ↔ 첫 자리 수준 순위상관 0.46 → 0.74(기준선 상관은 나라 간 차이),
# 최고 OVR 상위 10% 출신 첫 자리 수준 23.9 → 32.4·하위 50% 14.6 → 11.8, 신인 수 2,501 → 2,524, 신인 능력 평균
# 44.2 → 44.5(85+ 2 → 3, 90+ 0 → 0), 클럽 시장 그대로. σ를 바꿔 다시 맞추지 않는다(한 번 판정 원칙).
# 0이나 None이면 예전처럼 무작위.
MANAGER_EXPLAYER_PEAK_SIGMA = 8.0
MANAGER_EXPLAYER_PEAK_FLOOR = 0.02
MANAGER_EXPLAYER_SHARE = 0.90     # [2026-10 신민용 수정] 선출 90% · 비선출 10% (예전 0.65)
# [2026-12 신설 — 선출 감독 선수 시절 무대 비율, 신민용 리포트: "너무 하위 리그 감독들이 나오더라"]
#   ⑥ 가중(최고 OVR ≈ 자리 팀 전력)만 쓰면 신인이 데뷔하는 자리(수준 62 이하)가 거의 하위 리그라
#   국가대표·1부 출신은 바닥 가중(0.02)에 묻혀 사실상 못 뽑혔다(3시즌 실측 선출 912명: 국대 0.7% ·
#   1부 20.9% — 그 1부도 대부분 D~F등급 나라 · 2부 26.8% · 3~4부 41.0% · 5부↓ 10.6%, 은퇴 선수
#   전체 분포를 그대로 복사).
#   이제 2단계: ① 이 비율로 "선수 시절 최고 무대" 칸을 먼저 뽑고 ② 그 칸 안에서 ⑥ 가중으로 고른다.
#   칸이 그 국적 풀에 비어 있으면 가까운 칸(같은 거리면 위쪽)으로. 최고 무대 = 국가대표 출전 기록이
#   있으면 국대, 아니면 뛴 리그 중 가장 높은 부(군대 리그 제외, 기록 없으면 5부↓).
#   능력·잠재력·첫 자리 결정은 그대로 — 바뀌는 건 "어떤 은퇴 선수가 감독이 되나"뿐.
#   [2026-12 채택, 신민용 확정] 국대 15% 유지(가) — 작은 나라는 은퇴 국대 자체가 적어 실제 국대
#   비율이 목표보다 낮게 나오는 건 공급 부족으로 인정하고 억지로 맞추지 않는다. 10시즌×2시드(12345/777)
#   실측 선출 감독: 국대 0.8→11.6/11.5 · 1부 22.9/21.7→33.1/32.3 · 2부 ≈30 · 3~4부 ≈39→≈21 ·
#   5부↓ ≈10→≈3.5%. 신인 수·공석·경질·재취업·상위 50 감독 능력은 시드 노이즈 안(±1%), 연도 전환 시간 불변.
#   None이면 예전 동작(칸 없이 ⑥ 가중만).
MANAGER_EXPLAYER_LEVEL_MIX = (0.15, 0.30, 0.30, 0.18, 0.07)   # 국대 · 1부 · 2부 · 3~4부 · 5부↓

# ── [2026-12 신설 — 수석코치 2단계, 신민용 확정] 수석코치 (assistant_coach.py 머리 주석) ──
#   감독 아래 수석 한 명(클럽·성인 대표팀·U-23). 사람은 managers 표(같은 MG 코드), 재임은 team_assistants.
#   수석인 동안 감독 능력·성향은 효과 없음(고정), 코치 능력은 자리 배치에만. 독립 경질 없음.
ASSISTANT_COACH_ENABLED = True
ASSISTANT_SEED_AGE = (34, 55)            # 시작 수석(비선출) 나이 — 새 세계 · 수석이 없는 기존 세이브 1회
ASSISTANT_MGR_ABILITY_SD = 4.0           # 감독 능력(숨김) = 자리 요구 능력 + N(0, 이 값) + 신인 재능 꼬리
ASSISTANT_ABILITY_SD = 6.0               # 예전 코치 능력 식의 폭 — 지금은 난수 소비를 예전과 같게 하려고 한 번 뽑아 버린다(아래 B2)
# [2026-12-18 수석코치 능력 생성 ①② — B2 채택, 신민용 확정] 코치 능력 = N(기대 코치 능력, B2_SD) + 신인 감독 재능 꼬리,
#   88 초과 부분은 절반(99 쌓임 방지). 기대 코치 능력 = 요구 능력(72 이하) / 72 + 초과분 × 0.6. 코치 전용 난수 흐름.
#   U-23 수석의 코치 능력 기준은 U-23 감독 자리 수준(oly_manager.job_level → OVR 눈금). 무직 수석 재취업도 기대 코치
#   능력과 비교. 숨김 감독 능력·잠재력·국적·나이와 기존 난수 소비는 예전과 같다(ASSISTANT_ABILITY_SD는 예전 코치
#   능력 난수를 그대로 한 번 뽑아 버릴 때 쓴다 — 그 뒤 난수 흐름을 예전과 같게). 숨김 감독 능력 생성(③)은 별도 과제.
ASSISTANT_COACH_B2_PIVOT = 72.0                 # 요구 능력이 이 값을 넘는 부분은
ASSISTANT_COACH_B2_SLOPE = 0.6                  # 이 배율만 기대 코치 능력에 반영
ASSISTANT_COACH_B2_SD = 6.0
ASSISTANT_COACH_B2_TOP = (88.0, 0.5)            # 최종 값이 이 값을 넘는 부분 × 이 배율(99 쌓임 방지)

# ── [2026-12-18 신설 — 유스 감독 커리어 1단계, 신민용 확정] 유스 감독 (youth_coach.py 머리 주석) ──
#   가상 유스팀마다 유스 감독. C안: 모구단 명문 등급 1~3은 U-15·U-18·U-21 세 자리, 나머지는 한 자리.
#   [2026-12-19 2단계 채택] 직함은 자리에 고정(한 자리 팀 = 산하팀 있으면 U-18 · 없으면 U-21, 재임 중 직함 승급 없음),
#   윗자리 이동은 유스 감독 시장, 성인 무대는 감독 시장 Y-A·Y-B·Y-C · 수석 충원 Y-D(assistant_coach.MarketCtx).
YOUTH_COACH_ENABLED = True
YOUTH_MULTI_SEAT_MIN_PRESTIGE = 1          # 모구단 명문 등급 이 값 이상 → 세 자리(자리 구조는 처음 정할 때 고정)
YOUTH_STAGE_LEVEL_MULT = {"U21": 0.62, "U18": 0.42, "U15": 0.30}   # 모구단 1군 자리 수준 × (2부·3부·4부 배수)
YOUTH_SEED_AGE = (30, 60)                  # 시작 유스 감독(비선출) 나이
YOUTH_TITLE_MIN_YEARS = 2                  # 유스 감독 시장 이동: 지금 유스 자리 재임 이 햇수 이상
YOUTH_LEAVE_PROB = 0.10                    # 해마다 자리를 떠나 무직이 될 확률(재임 1년 이상)
YOUTH_FREE_REFILL_SHARE = 0.50             # 빈자리: 무직 유스 감독 50 / 신규 50 (시작 유스 감독은 재취업 후보 아님)
YOUTH_NEW_EXPLAYER_SHARE = 0.65            # 신규: 은퇴 선수 65 · 비선출 35 (수석과 같은 비율)
YOUTH_EXPLAYER_AGE = (30, 48)              # 은퇴 선수 유스 감독 나이(1군 신인 감독 34세보다 일찍 시작 가능)
YOUTH_HOME_PICK_PROB = 0.14                # 친정(마지막·가장 오래 뛴 구단 계열) 후보가 있으면 그중에서 고를 확률
                                           # — 10시즌 저장본 단위 시뮬레이션으로 정함(목표 10~20%, 중앙 15%). 실험 중 변경 금지
# [2026-12-18 유스 감독 2단계, 신민용 승인 — 2026-12-19 채택(재시도 2회차 5시즌 3세계 사전 기준 통과), 스위치 없음]
# youth_coach._youth_move_market · assistant_coach.MarketCtx: 직함 고정 · 유스 감독 시장(유스 → 유스) ·
# 성인 무대(Y-A 모구단 유스 → 산하팀 · Y-B U-21 → 자기 1군 — 둘 다 신인 자리에서 수석 내부 승격보다 먼저 심사 ·
# Y-C 다른 구단 신인 감독 · Y-D 자기 모구단 수석). 10시즌 검증은 별도.
YOUTH_MOVE_TRY_PROB = 0.50                 # 공석마다 현직 유스 감독 이동을 먼저 심사할 확률(아니면 1단계 충원)
YOUTH_MOVE_CHAIN_MAX = 5                   # 한 사슬 최대 이동 수 — 이후 공석은 1단계 충원
# 감독 시장 ⑧ 내부 승격(A안 확정 — 시장이 신인 자리로 정한 공석에서만): P = BASE × clamp((감독 능력 − 요구 능력 + FIT[0]) / FIT[1], 0, 1) × 명문 배율
ASSISTANT_PROMO_MIN_YEARS = 2            # 같은 팀 근무(연도 전환 기준) 이 햇수 이상만 판정
ASSISTANT_PROMO_BASE = 0.35
ASSISTANT_PROMO_FIT = (6.0, 8.0)
ASSISTANT_PROMO_PRESTIGE_MULT = (1.0, 0.7, 0.4, 0.2)   # 명성 0·1·2·3
# [2026-12-20 신민용 확정 — 산하팀 감독 → 자기 모구단 1군 내부 승격(드문 경로), 구현·단위 테스트 단계(기본 꺼짐)]
#   산하팀 감독 성장은 바꾸지 않는다(기존 성장 규칙·원래 잠재력 그대로). 5시즌 12런에서 잠재력 개방·모구단 목표·×2 성장이
#   다른 구단 1군 이직을 +23~65% 늘려(S1 불합격) 성장 변경은 전부 뺐다. 목표는 흔한 승격이 아니라 실제로 가끔 생기는 경로.
#   ai_lifecycle._manager_turnover_run: 모구단 1군 공석마다 일반 시장(신인 자리 추첨 포함)보다 먼저 — 그 모구단의 현직
#   산하팀 감독 중 재임 AFF_MGR_PROMO_MIN_YEARS년 이상 · 능력 ≥ 요구 능력 − AFF_MGR_PROMO_GAP인 사람을 먼저 거른 뒤 능력
#   최고 1명(동점은 id 작은 쪽)만 심사. P = BASE × clamp((능력 − 요구 + GAP) / SPAN, 0, 1), 명문 배율 없음. 별도 시드
#   (affpromo:salt:팀:연도) — 기존 공석 난수·전역 난수를 쓰지 않는다. 성공하면 기존 현직 이동과 같은 처리(산하팀 재임 종료
#   'moved' → 그 자리 공석 대기열 → 이동 예산 −1 → 공통 부임 처리), 실패·적격자 없음이면 아무것도 바꾸지 않고 기존 시장 그대로.
#   모의 계산(2002 저장본, 성장 변경 없음, 10년 30회): 내부 승격 약 0.45% — 세계 전체 연 1건 안팎.
#   [2026-12-20 신민용 채택 — 기본 켬] 단위 테스트(끔 = 원본 동일·실패 경로 독립·승격 경로·선발 규칙·저장 무결성) 통과,
#   5시즌 4런 R1 위반 0·내부 승격 3건(A 0·B 1·C 2). S1·S2는 세계 C만 대조군 범위 밖(불합격 기록 유지) — 원인 조사에서
#   승격이 시장 지표를 직접 움직인 증거 없음(첫 승격 해엔 국소 변화뿐, 다음 해부터 세계 전체 경로가 갈라짐) → 원인 불명확한
#   자연 변동으로 분류. 장기 관찰(승격 건수·규칙 위반)은 이후 전체 게임 검증에 포함. 끄면 원본과 완전히 같다.
AFF_MGR_PROMO_ENABLED = True
AFF_MGR_PROMO_MIN_YEARS = 2
AFF_MGR_PROMO_GAP = 3.0
AFF_MGR_PROMO_BASE = 0.35
AFF_MGR_PROMO_SPAN = 8.0
ASSISTANT_ROOKIE_SHARE = 0.60            # 신인 감독 자리 중 수석 출신(다른 팀 현직·무직) — 나머지는 은퇴 선수 직행(선출만)
ASSISTANT_PICK_SIGMA = 8.0               # 수석 고르기: 능력이 자리 요구치에 가까울수록(가우스 폭)
ASSISTANT_MGR_PICK_MAX_GAP = 10.0        # [C안 확정] 다른 팀·무직 수석을 감독으로: |감독 능력 − 자리 요구 능력| ≤ 이 값만 후보(바닥 가중 없음)
ASSISTANT_FOLLOW_PROB = 0.50             # 감독이 옮기면 원래 팀 수석이 따라감(떠나는 쪽 기준)
ASSISTANT_KEEP_PROB = 0.40               # 따라온 수석이 없을 때 새 감독이 기존 수석을 유지(나머지 60%는 교체)
ASSISTANT_FREE_MAX_GAP = 15.0            # 무직 수석 재취업: 코치 능력과 자리 요구치 차이 이 안만
ASSISTANT_FREE_REFILL_SHARE = 0.50       # [B안 확정] 빈 수석 자리: 무직 수석 50 / 신규 진입 50 (무직 후보가 없으면 신규)
#   [D안 확정] 시작 세계에 배치한 비선출 수석(managers.asst_seed=1)은 자리를 잃으면 수석 재취업 후보에서 빠진다
#   (장기 무직 은퇴로 정리). 동행·유지·감독 후보 자격은 그대로. 이후 신규 진입 수석은 50/50 규칙 그대로.
ASSISTANT_NEW_EXPLAYER_SHARE = 0.65      # 신규 수석: 선출(은퇴 선수) 65 · 비선출 35
ASSISTANT_EXPLAYER_LEVEL_MIX = (0.08, 0.27, 0.30, 0.27, 0.08)   # 수석 신규 선출의 선수 시절 무대(국대·1부·2부·3~4부·5부↓)
# 은퇴 후 최소 이만큼 지나야 감독 데뷔(지도자 수업). 나이는 신인 감독 나이
# 범위(MANAGER_ROOKIE_AGE_MIN~MAX)를 그대로 쓴다.
MANAGER_EXPLAYER_MIN_GAP_YEARS = 1

# [2026-10 실험 B — best_level_year] 신인 감독 첫 부임 때 best_level_year=그 해로 기록한다.
# 이직·재취업(hires)·시드·대표팀 부임은 이미 연도를 넣는데, 클럽 신인 첫 부임만 빠져서 첫 자리가
# 커리어 최고인 신인은 best_level_year=0으로 남았다 — 시즌 중 갱신은 최고점보다 "높을 때만"이라
# 영영 안 채워지고, manager_max_level의 최고점 감가(ysb)도 0으로 안 걸렸다(예전 7시즌 실측
# 현역 13,638명 중 2,948명). recent_level은 건드리지 않는다. False = 예전 동작(기준선용,
# 러너 --rookie-best-year-off).
# [2026-10 채택] 10시즌(12345, 연 1프로세스) 사전 기준 전부 통과 — bly=0&최고>0 현역 3,923 → 0,
# 신인 출신 4년+ 재취업 자리 수준 20.28 → 20.11, 상위 50 10년 평균 87.09 → 87.15, 세계 90+ 41.4 → 41.4,
# 클럽 시장(공석·경질·계약 종료·이직·재취업) 전부 ±0.3% 이내, 신인 수·능력·80+·85+ 불변.
MANAGER_ROOKIE_SET_BEST_YEAR = True

# ════════════════════════════════════════════════════════════════
# [2026-10 신설 — 6번 ③-1 감독 능력 → 경기 결과, 신민용 확정 구조]
#   한쪽형: 감독 능력이 팀 OVR(상위 11명 평균 — 능력과 같은 눈금)보다 높을 때만
#   그 초과분에 비례한 보너스, 낮을 때는 아주 작은 감점. 범위 −0.5 ~ +2.
#     · 대칭형((능력−팀 OVR)×k)은 제외 — 시작부터 상위 50 클럽 감독이 팀보다 평균
#       5.6 낮아 강팀 전체에 구조적 감점이 생긴다.
#     · 절대 능력값형(90이면 +1.5)은 제외 — 고능력 감독이 강팀에 몰려 강팀 강화.
#     · 목적: "90이라서 강하다"가 아니라 "75 팀에 90 감독이 와서 기대 이상".
#   리그·국내컵 OVR 곡선을 씌운 **뒤에** 더한다 — 고OVR 구간에서 1.5~1.6배로
#   증폭되지 않게(포메이션 보정은 곡선 앞이라 다르다).
#   적용 범위(1차): AI 리그 + 국내컵·3/4부컵만. 대륙 대항전·대표팀·내 팀 경기는
#   아직 넣지 않는다(내 팀이 끼는 경기는 양쪽 다 0).
#   위 기울기는 A/B 비교 대상(0.07 / 0.10 / 0.13).
# ════════════════════════════════════════════════════════════════
MANAGER_MATCH_BONUS_ENABLED = True
MANAGER_MATCH_BONUS_UP = 0.10        # 능력 > 팀 OVR일 때 1점당
MANAGER_MATCH_BONUS_DOWN = 0.03      # 능력 < 팀 OVR일 때 1점당
MANAGER_MATCH_BONUS_RANGE = (-0.5, 2.0)


# ════════════════════════════════════════════════════════════════
# [2026-11 감독 능력 → 경기 재설계, 신민용 확정] 상대 비교형 — 위 한쪽형을 대체한다.
#   한쪽형의 문제(15시즌 실측): 감독 능력 평균 87 vs 팀 OVR 93이라 빅5 1부 보정이 평균 −0.16,
#   범위 −0.43~+0.23 — 사실상 0. 능력이 결과에 안 나타나니 약한 감독이 경질되지 않고, 노화로
#   능력이 떨어져도 빅클럽 자리를 지켰다(레알 85→78, 도르트문트 80→76).
#   이제: 양 팀 감독 능력 차이 d → 우위 팀에만 MANAGER_REL_POINTS 곡선 값(사이는 선형, 끝 밖은 상한).
#     [2026-11 확정] 10 → 1.0(정상 범위, 1점당 0.1), 20 → 2.5, 30 이상 → 4.5. 90은 5대 리그 중상위권을 맡는
#     명장, 60은 K리그 감독도 쉽지 않은 수준 — 같은 선수단이면 강한 감독 쪽 중립 승률 ≈ 65~68%.
#     빅5 1부 리그 대진에서 감독 차 20 이상은 0.1%(15시즌 실측) — 리그 밸런스는 거의 그대로, 대표팀·컵의
#     극단 대진에서만 크게 작동한다. 한쪽에만 — 격차가 두 배로 벌어지지 않는다.
#   단위 = 팀 전력(선발 11명 OVR) — 리그·컵·대항전·대표팀 곡선 **앞**에서 그 팀 전력에 더한다(예전 한쪽형은
#   곡선 뒤라 고레벨에서 OVR 0.5 정도 값이었다). 체인 엔진은 같은 값을 팀 전력 가산(home_str_add)으로 받는다.
#   감독 능력이 없는(0) 쪽이 있거나 사용자 감독 팀이면 0. 내 팀 경기도 같은 규칙(신민용 확정).
# ════════════════════════════════════════════════════════════════
MANAGER_MATCH_REL = True
MANAGER_REL_PER_POINT = 0.1      # (참고) 차이 10 이내 기울기 — 실제 계산은 아래 MANAGER_REL_POINTS
MANAGER_REL_POINTS = ((0.0, 0.0), (10.0, 1.0), (20.0, 2.5), (30.0, 4.5))
MANAGER_REL_MAX = 4.5


def manager_rel_pair(home_ability, away_ability):
    """(홈 가산, 원정 가산) — 팀 전력 단위, 우위 팀에만. 어느 한쪽 능력이 없으면 (0, 0)."""
    try:
        h = float(home_ability or 0.0)
        a = float(away_ability or 0.0)
    except (TypeError, ValueError):
        return 0.0, 0.0
    if h <= 0.0 or a <= 0.0:
        return 0.0, 0.0
    d = abs(h - a)
    pts = MANAGER_REL_POINTS
    if d >= pts[-1][0]:
        v = pts[-1][1]
    else:
        v = 0.0
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if d <= x1:
                v = y0 + (y1 - y0) * (d - x0) / (x1 - x0)
                break
    v = min(MANAGER_REL_MAX, v)
    return (v, 0.0) if h > a else ((0.0, v) if a > h else (0.0, 0.0))


def manager_match_bonus(ability, team_ovr):
    """감독 능력·팀 OVR → 경기 전력 보정(곡선 뒤에 더하는 값). 능력이 없으면 0."""
    try:
        ab = float(ability or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if ab <= 0.0 or team_ovr is None:
        return 0.0
    g = ab - float(team_ovr)
    v = g * (MANAGER_MATCH_BONUS_UP if g > 0 else MANAGER_MATCH_BONUS_DOWN)
    lo, hi = MANAGER_MATCH_BONUS_RANGE
    return max(lo, min(hi, v))

# ════════════════════════════════════════════════════════════════
# [2026-10 신설 — 6번 ① 감독 시장에 능력 적합도 연결, 신민용 확정]
#   능력 = 실제 감독 실력 / 평판 = 시장에 알려진 정도 / 경력 수준 = 맡아본 자리.
#   셋은 역할이 다르다. 그래서 능력은 기존 후보 점수(경력 수준 차이 + 평판 +
#   국적 + 잡음)에 **보조축**으로만 더한다 — 상한/하한(_manager_job_fit)은 그대로라
#   "능력 91 · 평판 55 · 경력 60"인 젊은 감독이 곧장 빅클럽에 가지 않고(상한에서
#   걸림), "능력 76 · 평판 93 · 경력 90"인 베테랑도 여전히 후보가 된다(감점만).
#   자리 요구 능력(job_ability):
#     · 클럽  = 그 팀 OVR(상위 11명 평균 — 감독 능력과 같은 눈금)
#     · 대표팀 = 국대 등급 자리 수준을 팀 OVR 눈금으로 환산한 값(능력치 생성 때
#               대표팀 감독의 "지금 자리"를 잰 것과 같은 식 — 국대 스쿼드 OVR은
#               상위국이 95 근처로 몰려 있어 쓰지 않는다)
#   (능력 − 요구 능력) → 점수 보정. 사이 값은 선형 보간, 양 끝 밖은 끝값 고정.
#   숫자는 출발점(테스트하며 조정). 경기 결과·능력 성장/하락·관리 성향 효과는
#   이 단계에서 안 건드린다.
# ════════════════════════════════════════════════════════════════
MANAGER_ABILITY_FIT_POINTS = ((-15.0, -8.0), (-10.0, -5.0), (-5.0, -2.0), (0.0, 0.0),
                              (5.0, 2.0), (10.0, 5.0), (15.0, 8.0))
# 기준선 비교용 스위치 — False면 시장 점수가 이 작업 이전과 비트 단위로 같다.
MANAGER_ABILITY_FIT_ENABLED = True

# ════════════════════════════════════════════════════════════════
# [2026-11 감독 시장 재설계, 신민용 확정 — "현재 능력 중심, 경력은 상한"]
#   15시즌 실측: 상위 300 클럽의 능력 65 미만 감독 17명 중 16명이 "경력 최고 수준 100"인 경력자 —
#   큰 자리를 한 번 맡으면 후보 창(경력 수준 칸)에 계속 들어가고, 능력 감점은 −8에서 막혀
#   57과 80이 같았다. 노화로 68→59가 돼도 재계약됐다.
#   ① 능력 적합도 V2 — 아래 표, −15 아래로도 1점당 MANAGER_ABILITY_FIT_LOW_SLOPE씩 계속 감점(상한 없음).
#      위쪽은 완만하게(+6에서 멈춤) — 명장이 작은 자리로 몰리지 않게(하향 폭 규칙도 그대로).
#   ② 상위 자리 하한 — 요구 능력(팀 선발 OVR)이 MANAGER_ABILITY_FLOOR_MIN_REQ 이상인 자리는 요구 능력보다
#      MANAGER_ABILITY_FLOOR_GAP 넘게 낮은 후보를 원칙적으로 뺀다. 클럽: 상한 무시 패스(최후 수단)에서만 허용,
#      그래도 없으면 기존처럼 신인(능력 = 요구 능력 근처). 대표팀: 하한을 넘는 후보가 하나라도 있으면 뺀다.
#   ③ 재계약 — 계약 만료 시 능력이 요구 능력보다 MANAGER_RENEW_ABILITY_GAP 넘게 낮으면 재계약 확률 ×
#      MANAGER_RENEW_LOW_ABILITY_MULT. 최근 성적(recent_perf, −1~+1)이 MANAGER_RENEW_PERF_EXEMPT 이상이면 예외.
#      계약 중 경질 판정은 그대로(능력이 떨어졌다고 즉시 경질하지 않는다).
#   ④ 은퇴 — MANAGER_RETIRE_OLD_AGE세 이상은 나이 은퇴 확률 × MANAGER_RETIRE_OLD_MULT(강제 은퇴가 아니라 확률).
#   경력 최고 수준·명성·우승 기록은 그대로 남는다(상한 검사에 계속 쓰인다).
# ════════════════════════════════════════════════════════════════
MANAGER_ABILITY_FIT_V2 = True
MANAGER_ABILITY_FIT_POINTS_V2 = ((-15.0, -15.0), (-10.0, -9.0), (-5.0, -4.0), (0.0, 0.0),
                                 (5.0, 2.0), (10.0, 4.0), (15.0, 6.0))
MANAGER_ABILITY_FIT_LOW_SLOPE = 1.2
MANAGER_ABILITY_FLOOR_GAP = 15.0
MANAGER_ABILITY_FLOOR_MIN_REQ = 85.0
MANAGER_RENEW_ABILITY_GAP = 10.0
MANAGER_RENEW_LOW_ABILITY_MULT = 0.25
MANAGER_RENEW_PERF_EXEMPT = 0.5
MANAGER_RETIRE_OLD_AGE = 70
MANAGER_RETIRE_OLD_MULT = 1.5


# ════════════════════════════════════════════════════════════════
# [2026-10 신설 — 감독 국적 시장(4·5번), 신민용 확정 구조]
#   ① 자국/외국 비율(나라 그룹 기본값 + 주요국 예외) → ② 디비전 보정
#   → ③ 명문 클럽 보정(+%p, 배율 아님) → 외국인이면
#   ④ 감독 수출력 → ⑤ 언어/지역/역사 연결 → ⑥ 출신국-도착 자리 수준 적합도
#   (⑦ 감독 개인 커리어/평판 적합도는 6번 감독 능력치 때 연결한다)
#
# 원칙(신민용): 국적으로 해외 진출을 **금지하지 않는다**. 수출력·수준 적합도는
# "그 나라 감독이 그 자리에 가는 일이 드물다"는 빈도 보정일 뿐이라 바닥값이
# 있다(0이 아님). 감독 개인이 자리를 감당할 수 있는지는 기존 상한/하한
# (_manager_job_fit — 명성·최고 경력 수준)이 그대로 판정한다.
# 또 자국/외국 판정과 외국인 국적 선택은 **별개의 확률**이다(튜닝 분리).
# 기존 감독의 국적은 건드리지 않는다 — 새로 뽑히는 자리부터 이 규칙을 따른다.
# 숫자는 출발점 초안(실측 후 조정 전제).
# ════════════════════════════════════════════════════════════════

# ① 시장 유형 그룹 → 부수별(1·2·3·4부 이상) 자국 감독 확률
MANAGER_DOMESTIC_GROUP_TIERS = {
    "G1": (0.15, 0.45, 0.75, 0.90),    # 걸프 수입시장 — 돈이 많고 외국인 감독이 기본
    "G2": (0.40, 0.62, 0.82, 0.93),    # 개방형 빅마켓
    "G2A": (0.55, 0.75, 0.90, 0.97),   # 동남아·남아시아 개방형
    "G3": (0.65, 0.80, 0.90, 0.96),    # 혼합형
    "G4": (0.85, 0.93, 0.97, 0.99),    # 자국 감독 강국
    "G5": (0.90, 0.96, 0.99, 1.00),    # 폐쇄형 아시아
    "G6": (0.88, 0.95, 0.98, 0.99),    # 저예산 일반(기본값)
    "G7A": (0.92, 0.99, 1.00, 1.00),   # 아프리카 하위 등급 — 하위 리그는 사실상 100%
    "G7": (1.00, 1.00, 1.00, 1.00),    # 완전 자국
}
MANAGER_MARKET_GROUP = {
    # G1 걸프
    "사우디아라비아": "G1", "카타르": "G1", "아랍에미리트": "G1",
    # G2 개방형 빅마켓
    "잉글랜드": "G2", "벨기에": "G2", "그리스": "G2", "키프로스": "G2",
    "미국": "G2", "캐나다": "G2", "중국": "G2", "멕시코": "G2",
    "쿠웨이트": "G2", "바레인": "G2", "오만": "G2",
    # G2A 동남아·남아시아 개방형
    "태국": "G2A", "베트남": "G2A", "말레이시아": "G2A", "인도네시아": "G2A",
    "싱가포르": "G2A", "인도": "G2A", "홍콩": "G2A", "필리핀": "G2A", "미얀마": "G2A",
    # G3 혼합형
    "독일": "G3", "프랑스": "G3", "네덜란드": "G3", "튀르키예": "G3", "스위스": "G3",
    "오스트리아": "G3", "스코틀랜드": "G3", "덴마크": "G3", "노르웨이": "G3",
    "스웨덴": "G3", "브라질": "G3", "호주": "G3", "일본": "G3", "이집트": "G3",
    "모로코": "G3", "튀니지": "G3", "남아프리카공화국": "G3", "알제리": "G3",
    "이스라엘": "G3", "칠레": "G3", "페루": "G3", "에콰도르": "G3", "콜롬비아": "G3",
    "파라과이": "G3", "볼리비아": "G3", "베네수엘라": "G3", "코스타리카": "G3",
    "온두라스": "G3", "과테말라": "G3", "엘살바도르": "G3", "파나마": "G3",
    "우즈베키스탄": "G3", "이라크": "G3", "요르단": "G3", "레바논": "G3",
    "몰타": "G3", "아일랜드": "G3", "웨일스": "G3", "북아일랜드": "G3",
    # G4 자국 감독 강국
    "스페인": "G4", "이탈리아": "G4", "포르투갈": "G4", "아르헨티나": "G4",
    "우루과이": "G4", "크로아티아": "G4", "세르비아": "G4", "체코": "G4",
    "폴란드": "G4", "러시아": "G4", "우크라이나": "G4", "루마니아": "G4", "헝가리": "G4",
    # G5 폐쇄형 아시아
    "대한민국": "G5", "이란": "G5",
    # G7 완전 자국
    "북한": "G7",
}
# 그룹 기본값보다 더 세밀하게 잡을 나라(부수별 자국 확률 그대로).
# 잉글랜드: 실제 EPL은 잉글랜드 감독이 3분의 1 남짓.
MANAGER_DOMESTIC_COUNTRY_TIERS = {
    "잉글랜드": (0.35, 0.60, 0.80, 0.92),
    "일본": (0.80, 0.90, 0.96, 0.99),
}
# ③ 명문 클럽 보정 — 외국인 확률에 **더하는** %p(배율이 아니다: 기본 70%에
# 1.4배를 하면 98%가 된다). 구단 위상(prestige_level 0~3)별.
MANAGER_FOREIGN_PRESTIGE_ADD = (0.0, 0.04, 0.08, 0.12)
MANAGER_FOREIGN_PROB_MAX = 0.92     # 어떤 자리도 이 이상 외국인 확률을 갖지 않는다


def manager_market_group(country):
    """그 나라 클럽 감독 시장 그룹 — 명시 등록이 없으면 대륙·리그 등급으로."""
    g = MANAGER_MARKET_GROUP.get(country)
    if g:
        return g
    from data.countries import COUNTRY_DATA
    cont = next((x[2] for x in COUNTRY_DATA if x[0] == country), "")
    grade = get_country_league_grade(country) if country else "F"
    if cont == "아프리카" and grade in ("D", "E", "F"):
        return "G7A"
    if cont == "남미":
        return "G3"
    return "G6"


def manager_domestic_prob(country, tier, prestige=0):
    """클럽 자리 하나가 자국 감독을 뽑을 확률(①②③)."""
    row = (MANAGER_DOMESTIC_COUNTRY_TIERS.get(country)
           or MANAGER_DOMESTIC_GROUP_TIERS[manager_market_group(country)])
    try:
        ti = max(1, int(tier or 1))
    except (TypeError, ValueError):
        ti = 1
    dom = row[min(ti, len(row)) - 1]
    if dom >= 1.0:
        return 1.0                      # 완전 자국 시장은 명문 보정도 없다
    try:
        add = MANAGER_FOREIGN_PRESTIGE_ADD[max(0, min(3, int(prestige or 0)))]
    except (TypeError, ValueError):
        add = 0.0
    foreign = min(MANAGER_FOREIGN_PROB_MAX, (1.0 - dom) + add)
    return 1.0 - foreign


# ④ 대표팀 — 자국 감독 확률. 클럽과 다른 시장이다(작은 나라 대표팀은 외국인을
# 많이 쓰고, 강국은 거의 자국). 명시 등록 → 지역 기본값 → 대륙 기본값 순.
MANAGER_NT_DOMESTIC_COUNTRY = {
    "잉글랜드": 0.90, "프랑스": 0.97, "스페인": 0.97, "독일": 0.97, "이탈리아": 0.97,
    "브라질": 0.95, "아르헨티나": 0.97, "포르투갈": 0.90, "네덜란드": 0.92,
    "우루과이": 0.92, "크로아티아": 0.92, "세르비아": 0.90, "벨기에": 0.70,
    "멕시코": 0.50, "미국": 0.70, "캐나다": 0.40,
    "대한민국": 0.55, "일본": 0.85, "이란": 0.50, "중국": 0.40, "북한": 1.00,
    "호주": 0.65, "뉴질랜드": 0.50,
    "모로코": 0.80, "이집트": 0.60, "알제리": 0.70, "튀니지": 0.70,
    "나이지리아": 0.60, "가나": 0.60, "남아프리카공화국": 0.60,
}
MANAGER_NT_DOMESTIC_REGION = {
    "서아시아": 0.25,        # 걸프·중동 — 아래 걸프 3국은 더 낮게(명시 등록)
    "동남아시아": 0.35, "남아시아": 0.40, "중앙아시아": 0.45, "동아시아": 0.50,
    "북아프리카": 0.55, "서아프리카": 0.45, "중앙아프리카": 0.40,
    "동아프리카": 0.50, "남부아프리카": 0.50,
    "남미": 0.60, "북미": 0.45, "오세아니아": 0.40,
}
MANAGER_NT_DOMESTIC_COUNTRY.update({"사우디아라비아": 0.15, "카타르": 0.15,
                                    "아랍에미리트": 0.20})
# 유럽(지역 대회가 없어 COUNTRY_REGION 미배정)은 국대 등급으로.
MANAGER_NT_DOMESTIC_EUROPE_GRADE = {"S": 0.95, "A": 0.85, "B": 0.75, "C": 0.65,
                                    "D": 0.55, "E": 0.55, "F": 0.55}


def manager_nt_domestic_prob(country):
    if country in MANAGER_NT_DOMESTIC_COUNTRY:
        return MANAGER_NT_DOMESTIC_COUNTRY[country]
    reg = COUNTRY_REGION.get(country)
    if reg in MANAGER_NT_DOMESTIC_REGION:
        return MANAGER_NT_DOMESTIC_REGION[reg]
    return MANAGER_NT_DOMESTIC_EUROPE_GRADE.get(get_country_grade(country), 0.6)


# ④ 감독 수출력 — 선수 수출력(EXPORTER_STRENGTH)과 **별개**다(브라질·아프리카는
# 선수를 많이 내보내지만 감독은 적다). "그 나라 감독이 해외로 나가는 빈도"일 뿐
# 금지가 아니다 — 등록 안 된 나라도 리그 등급별 기본값(바닥 0.05)을 갖는다.
MANAGER_EXPORT_STRENGTH = {
    # 1군 — 세계로 수출
    "포르투갈": 3.0, "스페인": 3.0, "이탈리아": 3.0, "독일": 3.0,
    "아르헨티나": 3.0, "네덜란드": 3.0,
    # 2군 — 권역으로 수출
    "세르비아": 1.5, "크로아티아": 1.5, "프랑스": 1.5, "브라질": 1.5,
    "우루과이": 1.5, "벨기에": 1.5, "잉글랜드": 1.5, "오스트리아": 1.5,
    "루마니아": 1.5, "스위스": 1.2, "덴마크": 1.2, "노르웨이": 1.0, "스웨덴": 1.0,
    "튀르키예": 1.0, "일본": 1.0, "콜롬비아": 1.0, "칠레": 0.8,
    # 권역 안에서만 조금씩 — 리그 등급 기본값과 다르게 볼 나라
    "멕시코": 0.6, "스코틀랜드": 0.6, "체코": 0.6, "폴란드": 0.5, "이집트": 0.5,
    "튀니지": 0.5, "모로코": 0.4, "호주": 0.4, "미국": 0.4, "대한민국": 0.3, "이란": 0.3,
    # 돈은 많지만 자국 감독을 거의 내보내지 않는 시장
    "사우디아라비아": 0.1, "중국": 0.1, "카타르": 0.05, "아랍에미리트": 0.05,
}
# 등록 안 된 나라의 기본값. 롱테일(150여 개국)이 합쳐서 수출국을 압도하지 않게
# 낮게 둔다 — 3시즌 실측에서 0.4~0.6으로 두니 몽골 대표팀 ← 나이지리아처럼
# 연결도 없는 나라가 외국인 감독의 3분의 2를 차지했다.
MANAGER_EXPORT_BY_GRADE = {"SS": 1.0, "S": 1.0, "A": 0.35, "B": 0.25, "C": 0.15,
                           "D": 0.06, "E": 0.03, "F": 0.02}

# ⑤ 연결 — 기본 연결(같은 언어 / 같은 지역 / 같은 대륙 중 가장 큰 값)
#   × 특정 경로 보너스(중첩). 언어 하나가 다른 요소를 압도하지 않게 시작값은 낮게.
MANAGER_LINK_LANGUAGE = 2.0
MANAGER_LINK_REGION = 1.6
MANAGER_LINK_CONTINENT = 1.2
# 유럽은 지역 대회가 없어 COUNTRY_REGION이 비어 있다 — 감독 이동용 소권역만 따로.
MANAGER_EURO_SUBREGION = {
    **{n: "발칸" for n in ("세르비아", "크로아티아", "보스니아 헤르체고비나", "몬테네그로",
                           "북마케도니아", "슬로베니아", "코소보", "알바니아", "불가리아")},
    **{n: "북유럽" for n in ("덴마크", "노르웨이", "스웨덴", "핀란드", "아이슬란드", "페로 제도")},
    **{n: "발트" for n in ("에스토니아", "라트비아", "리투아니아")},
    **{n: "베네룩스" for n in ("네덜란드", "벨기에", "룩셈부르크")},
    **{n: "이베리아" for n in ("스페인", "포르투갈", "안도라", "지브롤터")},
    **{n: "영국제도" for n in ("잉글랜드", "스코틀랜드", "웨일스", "북아일랜드", "아일랜드")},
    **{n: "중부유럽" for n in ("독일", "오스트리아", "스위스", "리히텐슈타인", "체코",
                               "슬로바키아", "폴란드", "헝가리")},
    **{n: "동유럽" for n in ("러시아", "우크라이나", "벨라루스", "몰도바", "루마니아")},
    **{n: "코카서스" for n in ("조지아", "아르메니아", "아제르바이잔")},
    **{n: "동지중해" for n in ("그리스", "키프로스", "튀르키예", "이스라엘", "몰타")},
    **{n: "서유럽" for n in ("프랑스", "이탈리아", "산마리노")},
}
# (도착국, 출신국) → 추가 배율. 언어/식민지/전통적 감독 이동 경로만 소수 등록.
MANAGER_TIE_BONUS = {
    ("브라질", "포르투갈"): 1.8, ("앙골라", "포르투갈"): 1.6, ("카보베르데", "포르투갈"): 1.6,
    ("모잠비크", "포르투갈"): 1.6,
    ("사우디아라비아", "포르투갈"): 1.4, ("카타르", "포르투갈"): 1.3,
    ("사우디아라비아", "브라질"): 1.4, ("카타르", "브라질"): 1.4,
    ("아랍에미리트", "브라질"): 1.4, ("일본", "브라질"): 1.6, ("포르투갈", "브라질"): 1.4,
    ("멕시코", "아르헨티나"): 1.6, ("칠레", "아르헨티나"): 1.5, ("파라과이", "아르헨티나"): 1.5,
    ("에콰도르", "아르헨티나"): 1.5, ("페루", "아르헨티나"): 1.5, ("콜롬비아", "아르헨티나"): 1.4,
    ("볼리비아", "아르헨티나"): 1.4, ("코스타리카", "아르헨티나"): 1.3,
    ("멕시코", "우루과이"): 1.4, ("코스타리카", "우루과이"): 1.4, ("과테말라", "우루과이"): 1.3,
    ("오스트리아", "독일"): 1.3, ("스위스", "독일"): 1.3, ("튀르키예", "독일"): 1.3,
    ("독일", "오스트리아"): 1.4, ("독일", "스위스"): 1.3, ("독일", "덴마크"): 1.2,
    ("벨기에", "네덜란드"): 1.4, ("호주", "네덜란드"): 1.3, ("대한민국", "네덜란드"): 1.3,
    ("중국", "세르비아"): 1.4, ("사우디아라비아", "세르비아"): 1.2,
    ("중국", "스페인"): 1.3, ("중국", "포르투갈"): 1.3,
    ("이집트", "포르투갈"): 1.2, ("튀니지", "프랑스"): 1.3, ("모로코", "프랑스"): 1.3,
    ("알제리", "프랑스"): 1.3,
    ("베트남", "대한민국"): 3.0, ("인도네시아", "대한민국"): 3.0, ("태국", "일본"): 1.8,
    ("싱가포르", "일본"): 1.3, ("말레이시아", "대한민국"): 1.5, ("태국", "대한민국"): 1.5,
    ("캄보디아", "대한민국"): 1.5, ("라오스", "대한민국"): 1.5, ("미얀마", "대한민국"): 1.5,
    ("캄보디아", "일본"): 1.5, ("베트남", "일본"): 1.3,
    # 프랑스어권 아프리카 ← 프랑스·벨기에(언어 연결 위에 전통 경로를 한 번 더)
    **{(d, "프랑스"): 1.8 for d in ("세네갈", "코트디부아르", "카메룬", "말리", "부르키나 파소",
                                     "기니", "가봉", "콩고 민주 공화국", "콩고 공화국", "베냉",
                                     "토고", "니제르", "마다가스카르", "코모로", "차드",
                                     "중앙아프리카공화국", "모리타니")},
    ("콩고 민주 공화국", "벨기에"): 1.8, ("르완다", "벨기에"): 1.6, ("부룬디", "벨기에"): 1.6,
    ("미국", "잉글랜드"): 1.3, ("캐나다", "잉글랜드"): 1.3, ("호주", "잉글랜드"): 1.3,
    ("스코틀랜드", "잉글랜드"): 1.3, ("잉글랜드", "스코틀랜드"): 1.3,
    ("그리스", "포르투갈"): 1.2, ("그리스", "스페인"): 1.2, ("키프로스", "그리스"): 1.5,
}

# ⑥ 출신국 감독시장 수준 ↔ 도착 자리 수준. 출신국 수준 = 그 나라 리그 1부 자리
# 수준(감독 수출 강국은 그보다 높게 — 포르투갈 감독이 포르투갈 리그 수준에 묶이지
# 않는다). 자리 수준이 출신국 수준 + 여유보다 높을수록 빈도를 낮춘다. 바닥값이
# 있어서 국적만으로 막히지는 않는다.
MANAGER_SCHOOL_LEVEL_BY_EXPORT = ((3.0, 118.0), (1.5, 100.0), (1.0, 88.0))
MANAGER_LEVEL_FIT_MARGIN = 12.0
MANAGER_LEVEL_FIT_SCALE = 14.0
MANAGER_LEVEL_FIT_FLOOR = 0.02


def manager_export_strength(country):
    if country in MANAGER_EXPORT_STRENGTH:
        return MANAGER_EXPORT_STRENGTH[country]
    return MANAGER_EXPORT_BY_GRADE.get(get_country_league_grade(country) or "F", 0.05)


def manager_school_level(country):
    """그 나라 감독들이 '보통' 감당하는 자리 수준(출신국 감독시장 수준)."""
    base = MANAGER_JOB_LEAGUE_GRADE_LEVEL.get(get_country_league_grade(country) or "F", 10.0)
    ex = manager_export_strength(country)
    for thr, lvl in MANAGER_SCHOOL_LEVEL_BY_EXPORT:
        if ex >= thr:
            return max(base, lvl)
    return base


_MGR_LINK_META = {}


def _manager_link_meta():
    if not _MGR_LINK_META:
        from data.countries import COUNTRY_DATA
        for name, _f, cont, lang, _r in COUNTRY_DATA:
            _MGR_LINK_META[name] = (cont, lang,
                                    MANAGER_REGION_OVERRIDE.get(name)
                                    or COUNTRY_REGION.get(name) or MANAGER_EURO_SUBREGION.get(name))
    return _MGR_LINK_META


def manager_link_weight(dest, src):
    meta = _manager_link_meta()
    d, s = meta.get(dest), meta.get(src)
    base = 1.0
    if d and s:
        if d[1] and d[1] == s[1]:
            base = max(base, MANAGER_LINK_LANGUAGE)
        if d[2] and d[2] == s[2]:
            base = max(base, MANAGER_LINK_REGION)
        if d[0] and d[0] == s[0]:
            base = max(base, MANAGER_LINK_CONTINENT)
    return base * MANAGER_TIE_BONUS.get((dest, src), 1.0)


def manager_level_fit(src, job_level):
    import math
    gap = float(job_level) - (manager_school_level(src) + MANAGER_LEVEL_FIT_MARGIN)
    if gap <= 0:
        return 1.0
    return max(MANAGER_LEVEL_FIT_FLOOR, math.exp(-gap / MANAGER_LEVEL_FIT_SCALE))


def manager_foreign_nat_weight(dest, src, job_level):
    """외국인 감독 국적 가중치 = ④수출력 × ⑤연결 × ⑥수준 적합도.
    (⑦ 개인 커리어 적합도는 6번에서 곱한다.)"""
    if not src or src == dest:
        return 0.0
    return (manager_export_strength(src) * manager_link_weight(dest, src)
            * manager_level_fit(src, job_level))


# [2026-10 4번 보강, 신민용: "대표팀은 클럽보다 훨씬 더 강하게 지역 → 언어 →
# 역사적 연결 → 감독 수출력"] 6시즌 실측에서 작은 대표팀의 외국인 감독이
# 가이아나 ← 코트디부아르, 피지 ← 남아공처럼 나왔다. 원인은 연결도 없고 감독
# 수출국도 아닌 150여 개국의 작은 가중치가 합쳐서 큰 덩어리(작은 대표팀 기준
# 외국인 가중치의 10~20%)가 된 것. 대표팀은 같은 식에 연결 종류별 배율을 더
# 걸고, **연결이 하나도 없는 비수출국**(수출력 1.0 미만)은 거의 빼준다(0은
# 아님 — 국적 금지가 아니다). 연결 없는 감독 수출 강국(스페인·독일 등 → 몽골)은
# 현실에서도 흔한 경로라 그대로 둔다.
MANAGER_NT_LINK_MULT = {"tie": 1.3, "region": 1.8, "lang": 1.4, "cont": 1.0}
MANAGER_NT_UNLINKED_MINOR_MULT = 0.08
# 같은 지역·특정 경로 이웃은 감독 수출국이 아니어도 "그 지역 감독 시장"으로 본다
# — 작은 대표팀은 이웃 나라 감독을 먼저 찾는다(카리브 ← 자메이카·트리니다드 등).
MANAGER_NT_NEIGHBOR_EXPORT_FLOOR = 0.5
# 감독 이동용 지역 보정 — 대륙 배정과 실제 축구 권역이 다른 나라.
MANAGER_REGION_OVERRIDE = {"가이아나": "북미", "수리남": "북미"}


def manager_link_kind(dest, src):
    """연결 종류 — 특정 경로 > 같은 지역 > 같은 언어 > 같은 대륙 > 없음."""
    meta = _manager_link_meta()
    d, s = meta.get(dest), meta.get(src)
    if MANAGER_TIE_BONUS.get((dest, src), 1.0) > 1.0:
        return "tie"
    if not d or not s:
        return "none"
    if d[2] and d[2] == s[2]:
        return "region"
    if d[1] and d[1] == s[1]:
        return "lang"
    if d[0] and d[0] == s[0]:
        return "cont"
    return "none"


def manager_nt_foreign_nat_weight(dest, src, job_level):
    """대표팀 외국인 감독 국적 가중치 — 클럽 식(④⑤⑥)에 대표팀 연결 배율을 더 건다."""
    w = manager_foreign_nat_weight(dest, src, job_level)
    if w <= 0:
        return 0.0
    kind = manager_link_kind(dest, src)
    if kind == "none":
        return w if manager_export_strength(src) >= 1.0 else w * MANAGER_NT_UNLINKED_MINOR_MULT
    ex = manager_export_strength(src)
    if kind in ("region", "tie") and ex < MANAGER_NT_NEIGHBOR_EXPORT_FLOOR:
        w *= MANAGER_NT_NEIGHBOR_EXPORT_FLOOR / ex
    return w * MANAGER_NT_LINK_MULT.get(kind, 1.0)


# ════════════════════════════════════════════════════════════════
# [2026-09 신설 — 감독 시스템 ③-d] 대표팀 감독 시장
#
# 신민용 확정 파이프라인 — 한 번 계산한 값을 아래 단계가 공유한다:
#   national_power_snapshot → national_objective → tournament_result
#   → objective_overachievement → manager_reputation → next-job market
#
# [성능] 이 순서가 중요한 이유는 성능이다. "211개국 × 감독 후보 × 선수
# 계산" 같은 중첩을 피하려면 전력·목표를 대회 시작 시점에 **한 번** 굳혀
# 두고 이후 단계는 읽기만 해야 한다. 실측: 211개국 best-XI OVR 계산 22ms,
# 반면 클럽 감독 시장은 매 시즌 508ms다 — 굳혀두면 사실상 공짜다.
#
# [목표의 근거는 스쿼드 OVR이다, FIFA 등급이 아니다]
# 신민용: "국가의 선수 ovr등을 비교로 해서 정하면 될듯. 한국의 ovr가 전체
# 중 낮은 편이면 16강도 못가는게 당연할 수 있잖아." 이게 맞는 근거인 이유는
# 경기 시뮬(intl_engine._match_outcome)이 쓰는 숫자가 바로 그 스쿼드
# OVR이기 때문이다. 목표를 FIFA 등급 같은 다른 지표로 잡으면 **구조적으로
# 달성 불가능한 목표**가 생기고, 감독은 스쿼드가 약한 죄로 매번 경질된다
# (③에서 자기실현적 목표로 한 번 겪은 함정과 같은 계열).
#
# ── 성적 단계 rank (world_browser와 같은 눈금) ──────────────────
# world_browser._PLACEMENT_RANK / _STAGE_RANK를 그대로 쓴다. 새 눈금을
# 만들면 커리어 화면과 감독 평가가 서로 다른 말을 한다.
MANAGER_NAT_STAGE_RANK = {
    "우승": 100, "준우승": 90, "3위": 80, "4위": 70,
    "4강": 60, "8강": 50, "16강": 40, "32강": 30,
    "조별리그": 20,        # 본선 조별리그 탈락
    "예선탈락": 10,        # 본선 진출 실패
}
# ── 목표 밴드 — 스쿼드 OVR 세계 백분위(0.0=최강) ────────────────
# 실측 기준점(이 세이브): 독일 0.019 · 브라질 0.066 · 일본 0.071 ·
# 나이지리아 0.085 · 사우디 0.185 · 대한민국 0.213 · 태국 0.422 · 중국 0.559.
# 신민용이 든 기준("한국은 16강")에 맞춰 밴드를 잡았다 — 한국 0.213 → 16강.
# 황금세대가 와서 스쿼드 OVR이 올라가면 백분위가 내려가 목표도 올라간다.
MANAGER_NAT_OBJECTIVE_BANDS = (
    (0.03, "우승", 100),        # 세계 상위 3% (~6개국)
    (0.08, "4강", 60),          # ~17위
    (0.15, "8강", 50),          # ~32위
    (0.30, "16강", 40),         # ~63위  ← 대한민국
    (0.55, "본선 진출", 20),     # ~116위 — 본선에 오는 것 자체가 목표
    (1.01, "예선 경쟁력", 10),   # 그 아래 — 예선에서 경쟁하면 된다
)
# ── 대표팀 성적 → 명성 ──────────────────────────────────────────
# intl_engine._REWARD(우승 25 / 준우승 15 / 3위 12 / 4위 9 / 4강 10 /
# 8강 6 / 16강 3 / 32강 2 / 조별탈락 1, 월드컵 아니면 ×0.6)와 눈금을
# 맞춘다. 다만 _REWARD를 직접 키로 쓰지는 않는다 — 그 표의 "4강"·"8강"·
# "16강"·"32강"·"조별리그 탈락" 항목은 호출부가 없는 죽은 키라
# (_record_my_exit에는 우승/준우승/3위/4위만 전달된다) 신뢰할 수 없다.
MANAGER_NAT_RESULT_REP = {
    "우승": 25.0, "준우승": 15.0, "3위": 12.0, "4위": 9.0,
    "4강": 10.0, "8강": 6.0, "16강": 3.0, "32강": 2.0,
    "조별리그": 1.0, "예선탈락": 0.0,
}
MANAGER_NAT_NON_WC_MULT = 0.6        # 월드컵이 아닌 대회는 60%
# 목표 대비 초과/미달 — rank 차 1점당 명성 가감.
MANAGER_NAT_OVER_W = 0.30
MANAGER_NAT_UNDER_W = 0.22
# [약팀 초과 달성 보정] 신민용: "한국(세계 25위) → 4강 같은 성과는 단순히
# '4강 = +X'로 끝내지 말고 예상보다 얼마나 많이 초과했는가를 반영."
# 백분위가 클수록(약팀일수록) 초과분 가중치가 커진다. 한국 0.213이면 ×1.32.
MANAGER_NAT_WEAK_GAIN = 1.5
# 반대로 강팀이 초과 달성해봐야 얻는 게 적다(이미 우승 목표라 초과분이
# 거의 없음) — 별도 상수 없이 구조적으로 그렇게 된다.

# ── 대표팀 계약 ─────────────────────────────────────────────────
# 신민용: "대표팀은 시즌마다 공석 판정하면 안 될 것 같아. 대회 주기 중심."
# 그래서 계약은 시즌이 아니라 **대회 주기**로 센다(월드컵 4년 주기).
# [주기와 맞춰야 한다] 2~4년으로 뒀다가 실측에서 **경질이 0건**이 됐다:
# 대회가 4년 주기라 다음 평가 시점엔 계약이 항상 만료돼 있어서 전원이
# 재계약 협상 경로로 빠지고, 계약 중 경질 경로에 아무도 안 들어왔다.
# 신민용이 든 경질 사례("월드컵 예선 탈락 → 계약기간 남음 → 중도 경질")가
# 구조적으로 불가능해진 것. 대회 주기보다 길게 잡아야 "계약이 남았는데
# 못했다"가 존재한다.
MANAGER_NAT_CONTRACT_YEARS_MIN = 4
MANAGER_NAT_CONTRACT_YEARS_MAX = 7
# [2026-10 실험 C — 대표팀 계약 기간, 신민용 설계 확정] True면:
#   ① 계약 만료 연도 = 그 나라의 다음 평가 연도 중 하나 — 다음 대륙컵(유럽은 네이션스컵과 유로
#      둘 다 대륙컵) 또는 다음 월드컵을 50:50(올해보다 뒤, 그래서 1~4년). 신규·재계약·시드 공통.
#      위 4~7년(MIN/MAX)은 False일 때만 쓴다(기준선).
#   ② 예선 탈락국(_absent)은 계약 마지막 해(contract_until == 올해)에도 경질 판정 경로로 —
#      예전엔 재계약 협상으로 빠져 "예선 탈락 → 계약 종료"가 됐다. 경질 확률식·목표는 그대로.
# 관찰 카운터(national_manager.NAT_OBS)는 스위치와 무관하게 항상 쌓는다(난수 소비 없음).
# 러너 --nat-contract-legacy = False(기준선).
# [2026-10 불채택 — 사전 기준 판정 1회, 10시즌·12345·연 1프로세스] 정식 평가 1,599 → 1,600건 중
# 미달 0 이하 이탈 7.8 → 9.7%(통과), 10~20 17.0 → 25.5%(실패), 30+ 51.0 → 37.3%(실패),
# 전체 10.0 → 12.0%(상대 +19.9%, 실패), 이탈 상한 도달 대회 0 → 1(실패). 계약 중 경질 22·예선 탈락 경질 14·
# 평가 없이 만료 30 → 0은 통과. 판정 기준·수치를 바꿔 재실험하지 않는다 — 꺼 둔다(예전 동작).
# 같이 넣은 예선 탈락 대상 연맹 매핑 수정(national_manager)은 공통 버그 수정이라 유지.
MANAGER_NAT_CONTRACT_EVAL_ALIGN = False
# [2026-10 실험 D — 대표팀 계약 재설계, 신민용 확정] C 불채택 뒤 다시 설계한 안. True면:
#   ① 계약 만료 연도 = 그 나라 평가 연도(다음 대륙컵·월드컵, 유럽은 유로 포함) 중 2~4년 뒤에
#      있는 해. 둘이면 50:50, 하나면 그 해(유럽 외: 짝수 해 부임 2·4년, 홀수 해 부임 3년).
#      2~4년 안에 평가 연도가 없는 나라(대륙 없음)는 2년 뒤 이후 가장 가까운 평가 연도.
#      신규·재계약·시드 공통.
#   ② 계약 만료 재계약 확률 = 아래 단계 차이 표(실제 − 목표, 단계 점수 10점 단위).
#      예전 0.68 + 차이×0.01은 4~7년 계약(판정이 드물 때) 기준이라 짧은 계약에서는 목표를
#      달성한 감독도 만료마다 32%씩 나갔다.
#   C의 ②(마지막 해 예선 탈락은 경질 판정만)는 넣지 않는다. 계약 중 경질 로직은 그대로.
# False = 예전 동작(4~7년, 0.68 식). 러너 --nat-contract-v2-off(init·run 둘 다) = 기준선.
# [2026-10 채택] 5시즌 스크리닝 후 10시즌×2시드(12345·777, 연 1프로세스) 사전 기준 11개 전부 통과 —
# 만료 재계약률 0 구간 65.3 → 86.6%(834건), -10 구간 62.1%, +10 이상 86.8%, 평가 없이 만료 96 → 0,
# 정식 감독 211 유지, 이탈 상한 도달 0 → 0, 계약 중 경질 75·예선 탈락 경질 24, 무직 감독 +3.0%,
# 상위 50 클럽 감독 평균 +0.30, 새 계약 2년 502·3년 113·4년 538.
MANAGER_NAT_CONTRACT_V2 = True
MANAGER_NAT_RENEW_BY_DIFF = {30: 0.95, 20: 0.95, 10: 0.92, 0: 0.85,
                             -10: 0.65, -20: 0.40, -30: 0.20}
# 계약 만료 시 재계약 확률 — 목표 대비 성적이 좋을수록 오른다.
# 계약 만료는 경질이 아니다(신민용 강조): 월드컵 8강 후 계약 만료로
# 물러나는 건 실패가 아니라 정상적인 커리어다.
# [0.55에서 올린 이유] 실측에서 월드컵 한 번에 계약종료 89 + 경질 5가
# 나와 이탈이 211개국 중 94명 = 이탈 상한(0.45)에 딱 붙었다. 상한이
# 붙으면 그건 확률을 재는 게 아니라 상한을 재는 것이다. 자연 이탈률을
# 상한 아래로 내려서 확률이 실제로 작동하게 한다(0.68 → 약 32% 이탈).
MANAGER_NAT_RENEW_BASE = 0.68
MANAGER_NAT_RENEW_SLOPE = 0.010      # rank 차 1점당
MANAGER_NAT_RENEW_MIN = 0.05
MANAGER_NAT_RENEW_MAX = 0.95

# ── 경질 압력 ───────────────────────────────────────────────────
# 신민용 확정: "국가 목표는 감독 개인의 경질 여부와 1:1로 연결하면 안 돼.
# 목표 미달은 경질 압력을 올리는 요소로 두고, 계약 상태·최근 성적·목표
# 미달 정도·감독 reputation을 종합해서 실제 경질을 결정."
# 그래야 강팀이 한 번 8강에서 떨어졌다고 바로 잘리는 시장이 안 생긴다.
MANAGER_NAT_SACK_BASE = 0.05         # 목표를 채웠어도 남는 기본 확률
MANAGER_NAT_SACK_MISS_SLOPE = 0.009  # 미달 rank 1점당
MANAGER_NAT_SACK_REP_RELIEF = 0.25   # 명성 100이면 확률을 이 비율만큼 낮춘다
MANAGER_NAT_SACK_HONEYMOON_YEARS = 1
MANAGER_NAT_SACK_HONEYMOON_MULT = 0.35
MANAGER_NAT_SACK_MIN = 0.01
MANAGER_NAT_SACK_MAX = 0.60
# [2026-10 대표팀 경질 확정, 신민용 — 예선 탈락해도 잘 안 잘리는 문제] 가야 했던 나라(대륙 안 전력
# 순위가 그 대륙 본선 티켓 수 안 — 목표가 "예선 경쟁력"이 아닌 예선 탈락국)의 예선 탈락은 **경질
# 압력 계산에서만** 결과 단계를 이만큼 더 낮게 본다(예선탈락 10 → 0). 목표·평가 기록·명성·최근
# 성적·재계약 확률은 원래 결과(10) 그대로. 원인 분해(5시즌 × 2시드): 기울기·평판·허니문(새 게임
# 첫 2년 착시뿐)·이탈 상한(막힘 0)·평가 제외(1건)가 아니라 "본선 진출"(20) 목표 대비 예선탈락(10)이
# 한 단계(미달 10, 약 14%)라 본선 조별 탈락보다 가볍게 평가된 것. 같은 상태 짝 비교(2002년 이후):
# 가야 했던 예선 탈락 평균 경질 확률 18.5% → 26.8%(본선 조별 탈락·미달 22.9%보다 무겁게, 두 단계
# 35%는 과함). 예선 경쟁력·목표 달성·계약 만료·대표팀 공석·클럽 시장은 그대로.
MANAGER_NAT_QUAL_FAIL_EXTRA = 10

# ── 임시 감독 ───────────────────────────────────────────────────
# 신민용: "새로운 감독을 하나 생성하는 게 아니라 기존 무직 감독을 임시로
# 배정하는 게 좋음. 그리고 임시 감독도 성적을 낼 수 있게."
# 정식 감독을 못 구했을 때만 세우고, 다음 대회 주기에 정식 선임을 다시
# 시도한다. 임시 재임도 national_team_managers에 role='caretaker'로 남아
# 커리어 이력이 된다.
MANAGER_NAT_CARETAKER_CONTRACT = 1   # 임시 감독 계약 기간(년)
# 임시 감독이 성과를 내면 정식 감독 후보 평가에서 가산점을 받는다.
MANAGER_NAT_CARETAKER_PROMOTE_BONUS = 6.0

# 한 대회에 대표팀 감독이 **물러날** 수 있는 국가 비율 상한 — 안 걸면
# 대회가 끝날 때 전 세계 대표팀이 동시에 물갈이된다.
# [주의] 이 상한은 '이탈'에만 걸고 '부임'에는 걸지 않는다. 예전엔 부임
# 쪽에 걸었더니 상한을 넘은 공석이 그대로 방치돼 **감독 없는 대표팀이
# 9개국** 생겼다(대표팀은 언제나 감독이 있어야 한다).
MANAGER_NAT_CHANGE_MAX_SHARE = 0.45


# ── ③-c 순수 함수 ───────────────────────────────────────────────
# database.py(마이그레이션)와 ai_lifecycle.py(시장) 양쪽이 쓴다. 순환
# import를 피하려고 여기 둔다 — 상수와 같은 파일에 있어야 값을 바꿀 때
# 공식도 같이 눈에 들어온다.

def manager_job_level(league_grade, tier, prestige):
    """클럽 자리 수준(1~MANAGER_JOB_LEVEL_CAP) — 리그 등급 × 부수 배수 +
    구단 위상 가산점.

    [왜 여기 있는가] 예전엔 같은 식이 ai_lifecycle._manager_job_level과
    database._migrate_managers._job_level **두 곳**에 복사돼 있었다(순환
    import를 피하려고). 그 복제 때문에 "SS 등급 누락 + 상한 100" 버그를
    두 군데 똑같이 고쳐야 했다 — 한쪽만 고치면 마이그레이션이 계산한
    자리 수준과 시장이 계산한 자리 수준이 갈린다. 상수와 같은 파일의
    순수 함수로 내려서 복제를 없앤다."""
    base = MANAGER_JOB_LEAGUE_GRADE_LEVEL.get(league_grade or "F", 10.0)
    try:
        ti = max(1, int(tier or 1))
    except (TypeError, ValueError):
        ti = 1
    mult = MANAGER_JOB_TIER_MULT[min(ti, len(MANAGER_JOB_TIER_MULT)) - 1]
    try:
        pb = MANAGER_JOB_PRESTIGE_BONUS[max(0, min(3, int(prestige or 0)))]
    except (TypeError, ValueError):
        pb = 0.0
    return max(1.0, min(MANAGER_JOB_LEVEL_CAP, base * mult + pb))


def national_job_level(country_grade):
    """대표팀 자리 수준. 국대 등급(countries.grade / get_country_grade)을
    쓴다 — 클럽 쪽 get_country_league_grade와 혼동하면 안 된다."""
    return MANAGER_NATIONAL_GRADE_LEVEL.get(country_grade or "F", 14.0)


def manager_best_decay(years_since_best):
    """최고점 감가 계수(0.55~1.0). 최고점을 찍은 지 오래된 감독은 그
    최고점을 지금 그대로 인정받지 못한다."""
    try:
        y = int(years_since_best or 0)
    except (TypeError, ValueError):
        y = 0
    if y <= MANAGER_BEST_DECAY_START:
        return 1.0
    return max(MANAGER_BEST_DECAY_FLOOR,
               1.0 - (y - MANAGER_BEST_DECAY_START) * MANAGER_BEST_DECAY_PER_YEAR)


def manager_max_level(career_best, recent_level, reputation, years_since_best=0,
                      recent_perf=0.0):
    """상한 — 이 감독이 현실적으로 갈 수 있는 최고 자리 수준.

    최근 수준과 (감가된) 최고점 중 높은 쪽을 기준으로 여유분과 명성
    보너스를 얹고, 최근 성적이 나쁘면 그만큼 깎는다. 명성 0·성적 보통이면
    최근 수준 +12까지(한 등급 위 정도), 명성 100이면 +44까지 —
    "잘해서 더 큰 팀으로 올라간다"가 이 항이다."""
    base = max(float(recent_level or 0.0),
               float(career_best or 0.0) * manager_best_decay(years_since_best))
    rep = max(0.0, min(MANAGER_REP_MAX, float(reputation or 0.0)))
    rp = max(-1.0, min(1.0, float(recent_perf or 0.0)))
    ceil = (base + MANAGER_CEIL_SLACK
            + MANAGER_CEIL_REP_GAIN * (rep / MANAGER_REP_MAX)
            - MANAGER_CEIL_MISS_PENALTY * max(0.0, -rp))
    # 최상위 자리는 명성 문턱을 따로 넘어야 한다 — 상한이 거기까지
    # 닿더라도 명성이 모자라면 엘리트 문턱 아래로 깎는다.
    if ceil > MANAGER_ELITE_LEVEL and rep < MANAGER_ELITE_MIN_REP:
        return MANAGER_ELITE_LEVEL
    return ceil


def manager_career_floor(recent_level, reputation, jobless_years=0):
    """하한 — 이 감독이 현실적으로 떨어질 수 있는 최저 자리 수준.

    신민용: "높은 수준의 감독이 갑자기 지나치게 낮은 곳으로 추락하지
    않는다." 최근 수준에 비례하되, 무직이 길어지면 낮아지고(오래 놀면
    눈을 낮춘다) 명성이 높으면 덜 내려간다."""
    lv = float(recent_level or 0.0)
    if lv <= 0:
        return 0.0                      # 경력이 없는 신인 — 하한 없음
    rep = max(0.0, min(MANAGER_REP_MAX, float(reputation or 0.0)))
    try:
        jl = max(0, int(jobless_years or 0))
    except (TypeError, ValueError):
        jl = 0
    ratio = (MANAGER_FLOOR_RATIO
             + MANAGER_FLOOR_REP_BONUS * (rep / MANAGER_REP_MAX)
             - MANAGER_FLOOR_JOBLESS_DROP * jl)
    ratio = max(MANAGER_FLOOR_MIN_RATIO, min(1.0, ratio))
    return lv * ratio


def manager_step_down_mult(recent_level, job_level):
    """하향 폭에 따른 수락 확률 계수. 하한 검사를 통과한 뒤에도 "한 단계
    내려가는 건 자연스럽고 세 단계는 드물다"를 반영한다. 같은 수준이거나
    올라가는 자리는 1.0(여기서 깎지 않는다 — 승진 판정은 상한이 맡는다)."""
    drop = float(recent_level or 0.0) - float(job_level or 0.0)
    if drop <= 0:
        return 1.0
    steps = int(drop // MANAGER_STEP_LEVEL)
    if steps < len(MANAGER_STEP_DOWN_MULT):
        return MANAGER_STEP_DOWN_MULT[steps]
    return MANAGER_STEP_DOWN_TAIL


def national_objective_for(world_pct):
    """스쿼드 OVR 세계 백분위(0.0=최강 ~ 1.0=최약) → (목표 이름, 목표 rank).

    ③-d의 출발점. 절대 등급이 아니라 **전력 대비 상대 목표**다 — 신민용:
    "한국의 선수 OVR이 세계 20위 수준이면 16강 목표가 자연스럽고, 황금세대가
    와서 10위권으로 올라가면 목표도 올라갈 수 있음." 백분위를 쓰면 그게
    자동으로 된다."""
    try:
        p = float(world_pct)
    except (TypeError, ValueError):
        p = 1.0
    p = max(0.0, min(1.0, p))
    for edge, name, rank in MANAGER_NAT_OBJECTIVE_BANDS:
        if p <= edge:
            return (name, rank)
    return MANAGER_NAT_OBJECTIVE_BANDS[-1][1], MANAGER_NAT_OBJECTIVE_BANDS[-1][2]


def national_result_rep(result_key, objective_rank, result_rank, world_pct,
                        is_world_cup=True):
    """대표팀 대회 한 번의 성적 → 명성 증감.

    세 갈래를 더한다:
      1) 성적 자체의 값 (MANAGER_NAT_RESULT_REP, 월드컵 아니면 ×0.6)
      2) 목표 대비 초과분 × 약팀 보정 — 약팀의 초과 달성이 더 크게 평가된다
      3) 목표 대비 미달분 (감점, 약팀 보정 없음 — 약팀이라 덜 깎이는 건
         이미 목표 자체가 낮게 잡혀서 반영돼 있다)

    신민용: "브라질로 월드컵 우승과 대한민국으로 월드컵 4강은 둘 다 엄청난
    성과지만 감독 시장에서의 의미는 다르게 계산할 수 있어. 특히 후자는
    감독의 시장 가치가 크게 상승하는 사건." 2)번 항이 그거다."""
    total = MANAGER_NAT_RESULT_REP.get(result_key, 0.0)
    try:
        diff = float(result_rank) - float(objective_rank)
    except (TypeError, ValueError):
        diff = 0.0
    p = max(0.0, min(1.0, float(world_pct or 0.0)))
    if diff >= 0:
        total += diff * MANAGER_NAT_OVER_W * (1.0 + MANAGER_NAT_WEAK_GAIN * p)
    else:
        total += diff * MANAGER_NAT_UNDER_W     # diff<0 이므로 감점
    # [버그수정] 0.6 배율은 **전체**에 걸어야 한다. 예전엔 base에만 걸어서
    # 대륙컵 실패가 월드컵 실패보다 더 아팠다(독일 목표우승→조별탈락이
    # 월드컵 -16.6 vs 대륙컵 -17.0). 대회 비중은 상·하 양방향에 같이
    # 적용되는 게 맞다 — intl_engine._REWARD도 세 항목 전부에 곱한다.
    if not is_world_cup:
        total *= MANAGER_NAT_NON_WC_MULT
    return total


def national_sack_pressure(objective_rank, result_rank, reputation, tenure_years):
    """목표 미달 → **경질 압력**. 이 값이 곧 경질은 아니다.

    신민용 확정: "목표 미달은 경질 압력을 올리는 요소로 두고, 계약 상태·
    최근 성적·목표 미달 정도·감독 reputation 등을 종합해서 실제 경질을
    결정하는 게 좋아. 그래야 강팀이 한 번 8강에서 떨어졌다고 바로 감독이
    잘리는 식의 불안정한 시장이 안 생겨."

    그래서 여기서는 확률만 돌려주고, 계약이 남았는지(계약 만료면 경질이
    아니라 재계약 협상)는 부르는 쪽이 판단한다."""
    try:
        miss = max(0.0, float(objective_rank) - float(result_rank))
    except (TypeError, ValueError):
        miss = 0.0
    # [2026-10] 목표를 채웠으면 기본 압력은 MANAGER_SACK_MET_MULT배만(위 주석 ①).
    prob = (MANAGER_NAT_SACK_BASE * (MANAGER_SACK_MET_MULT if miss <= 0 else 1.0)
            + miss * MANAGER_NAT_SACK_MISS_SLOPE)
    rep = max(0.0, min(MANAGER_REP_MAX, float(reputation or 0.0)))
    prob *= (1.0 - MANAGER_NAT_SACK_REP_RELIEF * (rep / MANAGER_REP_MAX))
    prob = max(MANAGER_NAT_SACK_MIN, min(MANAGER_NAT_SACK_MAX, prob))
    try:
        ty = max(0, int(tenure_years or 0))
    except (TypeError, ValueError):
        ty = 0
    if ty <= MANAGER_NAT_SACK_HONEYMOON_YEARS:
        prob *= MANAGER_NAT_SACK_HONEYMOON_MULT
    return max(MANAGER_NAT_SACK_MIN, min(MANAGER_NAT_SACK_MAX, prob))


def manager_reputation(titles_league=0, titles_cup=0, titles_cont=0, titles_intl=0,
                       avg_level=0.0, target_hit=0, target_miss=0, recent_perf=0.0):
    """실적을 0~100 명성 하나로 접는다.

    신민용 예시대로 "A급 팀 8시즌 리그 우승 2회 + 챔스 4강"과 "A급 팀
    1시즌 12위"가 달라야 한다 — 전자는 우승/목표달성/평균수준이 모두
    붙고, 후자는 목표 미달만 붙는다.

    우승 점수는 자리 수준에 비례한다(기준 100) — 하부 리그 연패로 명성을
    세탁하지 못하게. avg_level이 0이면(경력 없음) 기준 비율만 쓴다."""
    lv = float(avg_level or 0.0)
    scale = max(MANAGER_REP_TITLE_LEVEL_FLOOR, lv / MANAGER_REP_TITLE_LEVEL_REF) if lv > 0 else 1.0
    pts = (MANAGER_REP_TITLE_W["league"] * int(titles_league or 0)
           + MANAGER_REP_TITLE_W["cup"] * int(titles_cup or 0)
           + MANAGER_REP_TITLE_W["cont"] * int(titles_cont or 0)
           + MANAGER_REP_TITLE_W["intl"] * int(titles_intl or 0)) * scale
    pts += MANAGER_REP_TARGET_HIT * int(target_hit or 0) * scale
    pts -= MANAGER_REP_TARGET_MISS * int(target_miss or 0)
    pts += MANAGER_REP_RECENT_W * max(-1.0, min(1.0, float(recent_perf or 0.0)))
    pts += MANAGER_REP_LEVEL_W * lv
    return max(0.0, min(MANAGER_REP_MAX, pts))

# ── 은퇴 ────────────────────────────────────────────────────────
# 신민용 확정: "나이가 많다고 즉시 은퇴시키기보다는 확률적으로."
MANAGER_RETIRE_AGE_START = 62        # 이 나이부터 은퇴 확률이 붙는다
MANAGER_RETIRE_AGE_SLOPE = 0.055     # 한 살마다 +5.5%p
MANAGER_RETIRE_AGE_HARD = 75         # 이 나이를 넘으면 무조건 은퇴
# 장기 실직 — 이 시즌 수만큼 무직이면 은퇴 확률이 붙기 시작한다.
MANAGER_RETIRE_JOBLESS_YEARS = 3
MANAGER_RETIRE_JOBLESS_SLOPE = 0.30  # 그 뒤 한 시즌마다 +30%p

# ════════════════════════════════════════════════════════════════
# [2026-10 신설 — 6번 ④ 감독 능력 성장/하락 + 은퇴 곡선, 신민용 확정]
#   ■ 은퇴(나이) — 60~87세 해저드(살아남은 감독 중 그 해 은퇴할 확률), 88세 강제.
#     능력·평판과 무관, 클럽/대표팀이 같은 함수(manager_retire_prob)를 쓴다.
#     60세 현역 기준 70세 현역 ≈ 59%(예전 16%), 은퇴 평균 ≈ 71.1세(예전 67.0세).
#     장기 실직 은퇴(MANAGER_RETIRE_JOBLESS_*)는 그대로 — ⑤에서 다룬다.
#   ■ 능력 — 시즌이 끝날 때 한 번(_manager_turnover 평가 직후).
#     60세 미만: 성장 = 나이 기본값 × 자리 압력, 잠재력에서 멈춤.
#        자리 압력 = (자리 요구 능력 − 현재 능력) 차이로 정한다 — 자리가 능력보다
#        높으면 성장, 능력이 자리를 따라잡으면 둔화, 더 높은 자리로 옮기면 다시 압력.
#        자리 요구 능력은 시장과 같은 기준(클럽 = 팀 OVR, 대표팀 = 베스트11).
#     60세 이상: 성장 0, 노화만(잠재력이 남아도 다시 크지 않는다).
#     공통: 그 시즌 성적 ±0.5(재직자만), 장기 무직 −0.5(노화와 합산).
#     60세 이상은 합계가 0을 넘지 않는다(성적이 좋아도 순성장 없음).
#     정수 반올림은 확률적(+1.3 → 70% +1 / 30% +2), 난수는 (월드 salt, 감독 id,
#     연도)로 고정 — 같은 시드 재실행이면 결과가 같다. 전역 random 미사용.
#   두 스위치를 끄면 이 작업 이전과 같다(기준선 비교용).
# ════════════════════════════════════════════════════════════════
MANAGER_RETIRE_CURVE = "hazard"          # "hazard"(④) | "legacy"(62세~ +5.5%p, 75세 강제)
MANAGER_RETIRE_HAZARD_HARD = 88          # 이 나이가 되면 무조건 은퇴
MANAGER_RETIRE_HAZARD = {
    60: 0.020, 61: 0.020, 62: 0.025, 63: 0.030, 64: 0.035,
    65: 0.055, 66: 0.065, 67: 0.075, 68: 0.085, 69: 0.095,
    70: 0.120, 71: 0.130, 72: 0.140, 73: 0.150, 74: 0.160,
    75: 0.190, 76: 0.210, 77: 0.230, 78: 0.250, 79: 0.270,
    80: 0.320, 81: 0.350, 82: 0.380, 83: 0.410, 84: 0.440,
    85: 0.500, 86: 0.550, 87: 0.600,
}


def manager_retire_hard_age():
    """강제 은퇴 나이(현재 은퇴 곡선 기준)."""
    if MANAGER_RETIRE_CURVE == "hazard":
        return MANAGER_RETIRE_HAZARD_HARD
    return MANAGER_RETIRE_AGE_HARD


def manager_retire_prob(age):
    """나이 → 그 해 은퇴 확률(클럽·대표팀 공통). 능력·평판 무관."""
    age = int(age)
    if MANAGER_RETIRE_CURVE == "hazard":
        if age >= MANAGER_RETIRE_HAZARD_HARD:
            return 1.0
        p = float(MANAGER_RETIRE_HAZARD.get(age, 0.0))
        if age >= MANAGER_RETIRE_OLD_AGE:      # [2026-11] 70세 이상 은퇴 압력(위 감독 시장 재설계 ④)
            p = min(1.0, p * MANAGER_RETIRE_OLD_MULT)
        return p
    if age >= MANAGER_RETIRE_AGE_HARD:
        return 1.0
    if age > MANAGER_RETIRE_AGE_START:
        return (age - MANAGER_RETIRE_AGE_START) * MANAGER_RETIRE_AGE_SLOPE
    return 0.0


MANAGER_GROWTH_ENABLED = True
MANAGER_GROWTH_AGE_LIMIT = 60            # 이 나이부터 성장 0, 노화만
# (이 나이 미만, 연 기본 성장) — 자리 압력 1.0일 때의 한 해 성장
MANAGER_GROWTH_BASE_BY_AGE = ((45, 1.25), (55, 1.5), (60, 1.0))
# 자리 압력 — (자리 요구 능력 − 현재 능력) → 배율. 사이는 선형, 양 끝 밖은 끝값.
#   자리가 5 이상 높으면 1.0, 같으면 0.5, 능력이 5 이상 높으면 0.15.
MANAGER_GROWTH_PRESSURE_POINTS = ((-5.0, 0.15), (0.0, 0.5), (5.0, 1.0))
# (이 나이 이상, 연 노화) — 위에서부터 첫 번째로 맞는 칸
MANAGER_AGING_BY_AGE = ((80, -3.5), (75, -2.5), (70, -1.5), (65, -0.8), (60, -0.3))
MANAGER_GROWTH_PERF_W = 0.5              # 성적(−1~+1) × 이 값
# [2026-10 신민용 확정] 성적 기준 — "recent" = 누적 최근 성적(managers.recent_perf,
# ③-2의 EWMA 0.4 — 이번 시즌까지 반영된 값)으로 한 해 운을 줄인다. "season" = 그
# 시즌 한 해 성적(④ 첫 구현·10시즌 검증 때의 방식).
MANAGER_GROWTH_PERF_BASIS = "recent"
# [2026-10 ⑤ 계측] True면 클럽 감독 시장이 51~200위 90+ 감독의 상위 50 공석 이동
# 단계(후보 풀/상한/점수/거절/이동)를 세어 stats["mtrace"]에 남긴다. 순수 관찰(결과 불변).
MANAGER_MOVE_TRACE = False
# [2026-10 ⑤-1 실험, 신민용 확정] 상위 자리(자리 수준 MIN_LEVEL 이상 — 지금 세계에서 약
# 상위 100자리, 팀 OVR 상위 50 클럽 전원 포함)의 공석에서만 국적 계획과 별개로 평판
# 높은 순 후보 N명을 더 넣는다. 나머지 판정(이득·예산·상한·하한·점수·수락)은 그대로.
# 10시즌 검증 전까지 기본 꺼짐 — tools/manager_growth_longrun.py --extra로 켠다.
MANAGER_EXTRA_SLOT_ENABLED = False
MANAGER_EXTRA_SLOT_N = 4
MANAGER_EXTRA_SLOT_MIN_LEVEL = 100.0
MANAGER_EXTRA_SLOT_MODE = "foreign"     # "foreign" = ⑤-1 변형(외국인 쪽 공석만) / "all" = 원안
# [2026-10 ⑤-1 판정, 신민용 확정] 추가 칸은 기본 꺼짐으로 확정·보류 — 10시즌 실험에서
# 90+ 이동 효과(2→6건)에 비해 상위 50 외국인 감독 24%→40% 부작용이 컸다.
# [2026-10 ⑤-3 실험] 현직 이직 "실질 이득" = max(자리 수준 이득, K × 팀 OVR 차).
# 10시즌 검증 전까지 기본 꺼짐 — tools/manager_growth_longrun.py --gain으로 켠다.
MANAGER_EFFECTIVE_GAIN_ENABLED = False
MANAGER_EFFECTIVE_GAIN_K = 2.0
# [2026-10 ⑤-3 보완 ①] 실질 이득은 자리 수준 이 값 이상인 공석에만 — 전체 적용(0)은
# 10시즌 실험에서 현직 이동 1,129→3,598(하위 리그 연쇄)로 폐기.
MANAGER_EFFECTIVE_GAIN_MIN_LEVEL = 100.0
# [2026-10 신설, 신민용 리포트: "감독들 왜 처음 만들어질 때 무조건 자기 국가로 가?"]
# 세계 최초 감독(클럽 _migrate_managers · 대표팀 seed_national_managers)에도 감독 시장과
# 같은 자국/외국 규칙(①~⑥)을 적용한다. False면 예전처럼 전원 자국(기준선 비교용).
# 새 게임(세계 생성) 때만 효과가 있다 — 이미 감독이 있는 세이브는 다시 뽑지 않는다.
MANAGER_SEED_FOREIGN_ENABLED = True
# [2026-10 ⑤-2 실험] 무직/현직 후보 정원 비대칭 — 상위 50 공석의 86%가 무직 재취업.
# 자리 수준 MIN_LEVEL 이상인 공석에서만 후보 정원을 무직 24 / 현직 12 → FREE / MOVE로.
# 그 아래 자리는 예전 정원 그대로. 혼합 순서(3/4 근접 + 1/4 끌어올리기)는 정원에 맞춰
# 그대로 나뉜다(18 → 근접 14 + 끌어올리기 4). 점수식·국적·상한/하한은 그대로.
# 5시즌 판정 전까지 기본 꺼짐 — tools/manager_growth_longrun.py --split으로 켠다.
# [2026-10 ⑤-2 판정, 신민용 확정 — 폐기(OFF 유지)] 10시즌 × 2시드: 상위50 현직 부임이
# 첫 5년 30/30%로 올랐다가 뒤 5년 9/19%로 기준선(18/15%)과 같아졌다. 현직을 위로 빼 간
# 만큼 85+ 무직이 쌓여(2010년 24명 vs 기준선 10명) 다시 상위 공석을 가져간다 — 정원은
# 증상이고 원인은 무직 공급/재취업 구조(⑤-4). 재현용으로 스위치만 남긴다.
MANAGER_POOL_SPLIT_ENABLED = False
MANAGER_POOL_SPLIT_MIN_LEVEL = 100.0
MANAGER_POOL_SPLIT_FREE = 18
MANAGER_POOL_SPLIT_MOVE = 18
# [2026-10 ⑤-4 1차 실험, 신민용 확정] 무직 기간에 따라 후보 창(career_best_level 기준)을 완화.
# 실측: 무직 후보는 career_best_level 칸으로 묶이고 후보 창 위 끝이 (공석 + 25)라, 최고 경력보다
# 25(≈1단계) 넘게 낮은 공석에는 후보로조차 안 들어간다 — 무직 기간과 무관. 2010년 85+ 무직은
# 대부분 최고 수준 100~123에서 1~5년째 대기(예: 능력 93, 최고 123, 2005년부터 무직).
# 켜면 무직 후보의 허용 거리 = BASE + STEP × min(MAX_STEPS, 무직연수 // EVERY)
#   0~1년 25 / 2~3년 30 / 4~5년 35 / 6년+ 40 — "최고 경력 − 허용 거리 ≤ 공석"이면 후보.
# 절대 자리 수준이 아니라 최고 경력과 공석 사이 거리만 늘린다. 하한(비율식)·하향 폭 계수·
# 수락·정원·점수식·국적 계획은 그대로. 기본 꺼짐 — --jobless-window로 켠다.
# (예전 ⑤-4 1차 "단계식 하한"은 효과 없음·부작용으로 취소 — 코드 제거)
MANAGER_JOBLESS_WINDOW_ENABLED = False
MANAGER_JOBLESS_WINDOW_BASE = 25.0
MANAGER_JOBLESS_WINDOW_STEP = 5.0
MANAGER_JOBLESS_WINDOW_EVERY = 2
MANAGER_JOBLESS_WINDOW_MAX_STEPS = 3
# [2026-10 ⑤-4 창 완화 판정 — 효과 없음, OFF 유지] 5시즌 × 2시드: 넓힌 창으로 풀에 506/371번
# 들어왔지만 부임 0/2건, 85+ 무직·재취업률 그대로. 계측(85+ 무직 × 적합 공석)으로 막힌 첫 단계를
# 보니 국적 계획 72~77% · 창 8~10% · 풀 정원 7~10% · 점수 1~2% — 국적·창을 통과한 쌍의 79~81%가
# 무직 정원 24에서 잘렸다(최고 경력이 공석보다 높은 무직은 근접 순서에서 항상 뒤).
# [2026-10 ⑤-4 실험, 신민용 확정] 무직 풀 "위에서 내려오기" 예약 칸 — 무직 후보 정원 안에서
# N칸을 career_best_level ≥ 공석 수준인 무직(평판 순)에게 먼저 준다. 능력 조건 없음.
# 끌어올리기 칸(정원 1/4)은 그대로, 근접 칸이 그만큼 준다(24 = 근접 14 + 예약 4 + 끌어올리기 6).
# 국적 계획·창·점수·수락·정원 합계는 그대로. "mixed" 순서에서만. 기본 꺼짐 — --above-slot.
# [2026-10 ⑤-4 위에서 내려오기 판정 — 효과 없음, OFF 유지] 5시즌 × 2시드: 예약 칸으로 새로 풀에
# 든 무직 432/335명(85+는 2/6명), 그중 부임 6/6건(85+ 0/2, 상위50 0). 85+ 무직 15→19 / 19→19.
# 원인: 계측을 다시 쪼개 보니 "풀 정원에서 잘림"으로 보였던 85+ 무직의 68~71%는 반대쪽(대체)
# 국적 계획에만 있어서 그 계획이 아예 안 돌았고, 28~31%는 외국인 자리에서 앞 국적들이 24칸을
# 먼저 채웠다 — 자기 국적 안에서 순서 때문에 잘린 건 1~2%뿐(예약 칸이 고칠 수 있는 부분).
MANAGER_ABOVE_SLOT_ENABLED = False
MANAGER_ABOVE_SLOT_N = 4
# [2026-10 ⑤-4 2차 실험, 신민용 확정] 대표팀 "무직 우선" 완화 — 국대 등급(get_country_grade)이
# 아래 등급인 대표팀 공석에서만 무직과 클럽 현직을 한 후보 풀에서 같은 점수로 비교한다.
# 계기: MG09AS(능력 66, 빌렘 II 경질 직후) → 프랑스 대표팀 — 맞는 무직이 한 명이라도 있으면
# 현직을 아예 안 봐서. 점수·국적 순서·하향 굴림·상한·B급 이하·클럽 시장은 그대로, 현직에
# 별도 수락 확률 없음. 기본 꺼짐 — tools/manager_growth_longrun.py --nt-mixed로 켠다.
# (예전 혼합 방식은 3시즌 신규 부임 36건 중 28건(78%)이 클럽 현직 — 쏠림 여부를 같이 본다.)
# [5시즌 × 2시드 결과 — OFF 유지, 보완 필요] S/A 신규 부임 5/9건 중 현직 1→5 / 3→8(100% / 89%) —
# 평판 ×0.5가 큰 상위 클럽 현직이 거의 다 이긴다(쏠림 기준 실패). 대신 S/A 부임 능력 86.2→88.2 /
# 82.3→88.9, 저능력 무직 부임(능력 54·71) 2→0. 클럽 연쇄 공석 3→8 / 5→10, 클럽 시장 규모 그대로.
# [2026-10 ⑤-4-② 최종 판정, 신민용 확정 — 켬] 혼합 풀 + 등급별 능력 선호(아래 GRADE_FIT) + 현직
# 후보 정원 4(CLUB_CAP) + S/A 하향 굴림 끔(SKIP_DOWN_ROLL)을 한 묶음으로 켠다. 단계별 근거:
#   · 2005년 상태 짝 비교(S 9국·A 14국 × 30회): 혼합 풀만으로는 무리 안 무직 2~3명 대 현직 13~15명
#     머릿수 차로 현직 86%/81%. 정원 K=4(현재 능력 상위)로 "무직 최고 ≥ 현직 최고인데 현직"
#     66/70% → 53/56%(K=6은 효과 미미, K=2는 S/A 80 미만 7%/24%로 실패). 남은 원인은 하향 굴림 —
#     S급 대표팀이 유력 후보 전원에게 "내려가는 자리"(수락 평균 0.45)라 점수 1등이 절반 넘게 빠짐.
#     굴림 끔: S 53% → 25%, S 90+ 58% → 67%, A 80 미만 17% → 13%. A에 남은 "무직이 더 나은데
#     현직"은 전부 능력 차 1~4점(+5 이상 무직이 진 건 S/A 0건) — A ×2.0 기울기 의도대로라 유지.
#   · 5시즌 × 2시드 실게임(기준선 대비, 12345 / 777): S/A 부임 90+ 3/9→7/9 · 0/7→6/7, S급 80대
#     부임 3→0 · 3→0, S/A 80 미만 0, 저능력 무직 부임 6→4 · 5→4, 2005년 S급 현직 평균 89.1→91.2 ·
#     89.4→91.4(80대 4·3명은 남음 — 컷 아님). S/A 부임 현직 14/16(무직 후보가 얇은 구조, B~F는
#     그대로). 상위 50 클럽 90+ 감독 대표팀 이탈 1→6 · 0→3(5년), 그래도 상위 50 클럽 감독 평균
#     87.53→87.54 · 87.50→87.28, 전체 90+ 45→43 · 44→42(클럽↔대표팀 재배치), 클럽 시장 규모 ±0.3%.
#   · 상위 N위 클럽 현직 제외 같은 추가 제한은 하지 않는다. 앞으로는 이탈 자체가 아니라 상위 50
#     클럽 감독 평균·90+ 보유량이 여러 시드에서 누적 하락하는지만 본다.
MANAGER_NT_MIXED_POOL_ENABLED = True
MANAGER_NT_MIXED_POOL_GRADES = ("S", "A")
# 혼합 풀에 넣는 클럽 현직 후보 정원 — 같은 국적 무리 안 현재 능력 상위 K명(0/None = 제한 없음).
MANAGER_NT_MIXED_CLUB_CAP = 4
# True면 혼합 풀(S/A) 공석에서 하향 굴림(내려가는 자리 수락 확률)을 건너뛴다.
MANAGER_NT_MIXED_SKIP_DOWN_ROLL = True
# [2026-10 ⑤-4-② 2차 실험, 신민용 확정] 대표팀 등급별 능력 선호 — 대표팀 후보 점수의 능력
# 적합도 보정(MANAGER_ABILITY_FIT_POINTS, ±8 — 요구 능력 = 국적 베스트11)에 국대 등급별 배율을
# 곱한다. 확률을 기울이는 것이지 능력 컷이 아니다(평판 ×0.5·자리 근접도·잡음 6은 그대로라 S급도
# 87 감독이 94 감독을 이길 수 있다). 국적 확률·③-3 점수 구조는 그대로. 배율은 출발점.
# 판정 때 같이 감시: 90+ 감독의 대표팀 쏠림(클럽에서 사라지는가), S급에도 80대가 남는가.
# 기본 꺼짐 — tools/manager_growth_longrun.py --nt-grade-fit로 켠다.
# [2026-10 판정] 단독으로는 효과 없음 — 5시즌(12345) S/A 부임 평균 87.3→86.5, 2005년 상태 짝 비교에서
# 뽑힌 감독이 바뀐 비율 S 7%·A 10%(무직 우선 + 국적 순서로 승부 무리가 2~3명으로 좁혀진 뒤에야 배율이
# 적용됨). 무리가 큰 2000년 상태에서는 S 90+ 32%→50%로 계산 자체는 정상. 혼합 풀 위에서만 의미가
# 있어 위 MIXED_POOL 묶음과 같이 켠다(배율 S 3.0 / A 2.0 그대로).
MANAGER_NT_GRADE_FIT_ENABLED = True
MANAGER_NT_ABILITY_FIT_MULT_BY_GRADE = {"S": 3.0, "A": 2.0, "B": 1.5, "C": 1.0, "D": 1.0,
                                        "E": 0.6, "F": 0.6}
# [2026-10 감독 시장 ①, 신민용 확정 — 채택] B~F 대표팀 제안의 "기대 수준" 수락.
# 관찰 런(10시즌, 12345): 대표팀→클럽 복귀(85+ 71%)·큰 하향 부임(클럽 0/319)은 정상이었고, 문제는
# 명장이 작은 대표팀 제안을 너무 쉽게 받는 것 — B~F 정식 부임한 무직 85+ 11명 중 8명이 제안 수준 /
# 기대 수준 < 0.70, 능력 90+ 감독이 B~F 대표팀에 매년 1~3명. 원인: B~F 대표팀 점수는 평판×0.5가
# 지배하고, 하향 굴림에서 모두 빠져도 "무직 1순위" 폴백이 맨 앞 무직(=평판 최고 명장)을 그대로 앉힌다.
#   기대 수준 = max(직전 자리 수준, 경력 최고점 × 최고점 감가) × 무직 감가
#   무직 감가 = max(EXPECT_JOBLESS_MIN, 1 − EXPECT_JOBLESS_DROP × 무직 연수) — 오래 놀면 눈을 낮춘다.
#   수락 확률 = 제안 수준 / 기대 수준 비율 구간표(EXPECT_ACCEPT, 위에서부터 첫 문턱).
# 거절은 "그 공석에서 후보가 아님" — 기존 하향 굴림·무직 1순위 폴백은 거절하지 않은 후보 안에서만
# 그대로 돈다(무직이 전원 거절하면 다음 순위 = 클럽 현직 → 반대 국적 쪽 → 임시 감독). S/A(혼합 풀)는
# 대상이 아니다(하향 굴림 끔 결정 유지). 수락 확률이 1.0인 후보는 난수를 쓰지 않는다.
# [2026-10 판정 — 채택] 10시즌 × 시드 12345·777 합산, 사전 기준 그대로(중간 조정 없음):
#   P1 B~F 정식 부임 85+ & 제안/기대<0.70: 14 → 4 (기준 ≤ 4.2) 통과(경계에 가까움)
#   P2 능력 90+ B~F 대표팀 재임 연평균: 1.68 → 0.41 (기준 ≤ 0.84) 통과
#   S1 B~F 임시 감독 비율: 0% → 0% 통과 · S2 대표팀 종료 85+ 클럽 복귀율: 70.0% → 65.7% (≥ 60.0%) 통과
#   S3 B~F 외국인 비율: 68.4% → 70.7% (±5%p) 통과 · S4 상위 50 클럽 감독 평균 능력: 86.80 → 87.11 (±0.5) 통과
#   참고: B~F 정식 부임 평균 능력 71.4 → 69.9(실패 사유 아님 — 사전 합의), 무직 85+ 연평균 13.7 → 13.4.
MANAGER_NT_EXPECT_ENABLED = True
MANAGER_NT_EXPECT_GRADES = ("B", "C", "D", "E", "F")
MANAGER_NT_EXPECT_ACCEPT = ((0.85, 1.0), (0.70, 0.60), (0.55, 0.25), (0.0, 0.05))
MANAGER_NT_EXPECT_JOBLESS_DROP = 0.08
MANAGER_NT_EXPECT_JOBLESS_MIN = 0.60
# [2026-10 감독 시장 D~F 국내 감독 선호, 신민용 확정 설계 — 실험 중, 기본 꺼짐]
# 문제(① 실험군 10시즌 × 2시드): D~F 정식 부임 자국 비율 D 38% / E 8% / F 2%. E/F 자국 감독은
# 자국 하위 리그 경력이라 최근 수준이 낮아(중앙 E 12~13, F 6) 대표팀 후보 자격(최근 수준 ≥ 자리×0.55,
# 상한 검사)에서 먼저 빠진다 — 가산점만으로는 안 된다(읽기 전용 재구성: 자격 있는 자국 후보가 있는
# 나라×연도 D 100% / E 30% / F 11%).
# 켜면 D~F 대표팀(자기 나라)에서만:
#   · [2차 설계] 외국 대표 1명은 예전 외국 쪽 절차 그대로(국적·지역 연결 가중치 순서, 무직 → 클럽
#     현직, ① 수락·하향 굴림·무직 폴백)로 고르고, 자국 대표 1명은 자국 후보(무직 + 자국 클럽 현직
#     한 줄 — 변형 B)에서 같은 수락·굴림·폴백으로 고른 뒤, 두 대표의 점수(잡음 포함, 자국만 가산점)
#     를 비교해 높은 쪽을 선임한다. 한쪽이 없으면 다른 쪽, 둘 다 없으면 임시 감독.
#     (1차 설계 = 한 풀 비교는 외국 국적 순서가 사라져 D에 세계 최상위 무직 명장이 몰렸다 —
#      10시즌 × 2시드: 자국 비율 D 68% · E 92.5% · F 98%, P2 0.41 → 1.86으로 불채택.)
#   · 자국 가산점 = DOMPREF_BONUS[등급](기존 자국 가산점 MANAGER_NAT_PREF_BONUS 4점을 대체).
#   · E/F(DOMPREF_EXEMPT_GRADES)만: 자격(하한 0.55·상·하한 검사)에서 빠진 자국 감독 중 점수 상위
#     DOMPREF_EXEMPT_TOPN명을 후보로 넣는다(자격만 — 선임은 점수·굴림 그대로). 하향 감가 없이 종류
#     전환 배율만 받는다. 다른 나라 대표팀·클럽 시장 자격은 그대로.
# S~C는 대상이 아니다. 꺼져 있으면 예전과 비트 단위로 같다.
# [가산점 확정, 신민용 2026-10] 처음 승인값 18/24/36은 읽기 전용 재구성에서 기존 +4 위에 더한 값으로
# 잘못 계산된 것이라, 실제 구현 코드로 ① 실험군 두 시드의 마지막 해 상태(나라마다 공석 가정, 잡음 15회)
# 를 다시 재서 정했다 — 30/34/50: 12345 상태 D 78% · E 96% · F 92%, 777 상태 D 55% · E 80% · F 91%
# (평균 D ≈ 66% · E ≈ 88% · F ≈ 92%). 시드 차가 커서 사전 계산만으로 통과를 확정하지 않는다.
MANAGER_NT_DOMPREF_ENABLED = True
# [2차 설계 가산점, 신민용 승인 2026-10] 2차 설계 실제 코드로 재측정(① 실험군 두 시드 마지막 해 상태, 나라마다
# 공석 가정 × 잡음 10회): D +7 ≈ 67% / 62% · E +14 ≈ 85% / 81% · F +22 ≈ 96% / 94.5% (12345 / 777).
# 지난 실험에서 실제 10시즌이 이 방식 예상보다 높게 나와(D +2 · E +4.5 · F +6%p) 목표 중앙보다 약간 낮게 겨눴다.
# [2차 설계 10시즌 × 2시드 판정 — E만 실패, 신민용 확정] D 67.9% · E 76.1%(하한 80% 미달) · F 98.0%, 안전 기준
# 전부 통과(S~C −2.7%p, P2 0.41 → 0.77). E에서 외국인이 이긴 11건 중 5건이 점수 차 1점 미만, 5건이 3~5.5점 —
# E +16이면 그 공석 시점 기준 5건이 뒤집혀 ≈ 87%. E만 +16으로 바꾸고 4시드로 재검증한다.
# [E +16 10시즌 × 4시드(12345·777·2024·31337) 판정 — E만 실패] D 62.4% · E 93.7%(상한 92% 초과) · F 96.1%,
# 안전 기준 전부 통과(S~C +1.0%p, 상위 50 클럽 감독 능력 −0.36, P2 0.50 → 0.89).
# [E +14.5 10시즌 × 4시드 판정 — 7개 기준 전부 통과, 신민용 확정 2026-10-09] D 61.1% · E 81.5% · F 99.1%,
# B~F 임시 감독 0% · S~C 외국인 +0.4%p · 상위 50 클럽 감독 능력 −0.11 · P2 0.50 → 0.66.
# 시드별 E는 66.7~91.3%로 흔들림이 크다(시드당 E 정식 부임 21~24건). 추가 조정 없이 이 값으로 확정, 스위치는 OFF 유지.
MANAGER_NT_DOMPREF_BONUS = {"D": 7.0, "E": 14.5, "F": 22.0}
MANAGER_NT_DOMPREF_EXEMPT_GRADES = ("E", "F")
MANAGER_NT_DOMPREF_EXEMPT_TOPN = 5
# [2026-10 감독 시장 ② 관찰 전용] True면 대표팀 부임마다 후보·선임 기록을 national_manager.NT_HIRE_OBS에
# 쌓는다(난수·DB 쓰기 없음 — 결과는 꺼져 있을 때와 같다). 러너 --nt-hire-trace로만 켠다.
MANAGER_NT_HIRE_TRACE = False
# [2026-10 감독 시장 ② — 채택(walk)] S/A 대표팀(혼합 풀)의 클럽 현직 후보가 제안을 받아들이는지.
# 문제(관찰 런 10시즌 × 2시드): S/A 혼합 풀은 현직에 수락 판정이 없고 하향 굴림도 꺼 두어서(⑤-4-②),
# 점수 1등(평판 ×0.5가 큰 빅클럽 현직)이면 지금 자리와 상관없이 대표팀으로 옮긴다.
# 관찰 런 기준선: P1(상위 50 클럽 현직 → 대표팀) 12 / 9건(목표 시드당 1~5), P2 3 + 2건(목표 ≤ 1).
# P1 21건 전부 하향 이동(대표팀 ÷ 클럽 자리 수준 0.77~0.97)이었고, 같은 나라 후보 명단에 하향 빅클럽
# 현직이 평균 1.6~1.8명(최대 10명) 줄지어 있어 한 명씩 확률로 거절해도 다음 빅클럽 현직이 받는다 —
# 그래서 하향 수락은 낮게 잡는다.
# 수락 확률 = 대표팀 자리 수준 ÷ 지금 클럽 자리 수준(team_managers.job_level) 구간표(위에서부터 첫 문턱):
#   ≥1.0(대표팀이 같거나 위) 100% · 0.90~ 10% · 0.80~ 5% · 그 아래 2%
#   예) 스페인(S 105) ← 라리가 빅클럽(115) 0.91 → 10% · 이탈리아(A 88) ← 세리에 빅클럽(115) 0.77 → 2%
# 재임 EARLY_YEARS년 미만(게임 시작 배정 재임 제외)이면 하향 제안(비율 < 1.0)은 거절한다.
# 감독마다 고정 난수(공석·연도·감독 id)로 판정 — vr을 쓰지 않는다. 무직·B~F·클럽 시장은 그대로.
#   None    : 꺼짐(예전과 비트 단위로 같다)
#   "walk"  : 정원(K=4)을 고른 뒤, 차례가 온 현직이 거절하면 다음 후보로(전원 거절 → 무직 폴백 → 반대쪽)
#   "precap": 거절한 현직을 정원 고르기 전에 빼서, 다음 능력 순 현직이 그 칸을 채운다
# [수정안 비교] 두 시드 × 5·10년차 상태 짝 비교(S/A 23개국 × 30회, 네 상태 평균): P1 비율 현행 28.8% →
# walk 9.3% / precap 11.9%, S/A 부임 평균 능력 −1.25 / −1.48, 임시 0·외국인 변화 없음 — precap은 거절한
# 자리를 다른 빅클럽 현직이 채워 P1이 오히려 느는 상태가 있어 walk만 검증.
# [2026-10 채택, 신민용 확정] 10시즌 × 2시드(12345·777, DOMPREF 켬, 관찰 런 대비) 사전 기준 7개 전부 통과
# (S1·S4는 감독 시장 ①과 같은 두 시드 합산 판정):
#   P1 상위 50 클럽 현직 → 대표팀 12 → 5 / 9 → 2(시드별 1~5) · P2 재임 2년 미만(시작 배정 제외) 5 → 0(≤ 1)
#   S1 S/A 정식 부임 평균 능력 88.69 → 87.39(−1.30, ≤ −2) · S2 S/A 임시 감독 0% · S3 상위 50 클럽 감독
#   −0.06(시드별 −0.23 / +0.11) · S4 S/A 외국인 18.2 → 13.2%(−4.97%p, ±5) — 공석별 자국/외국 추첨이 세계
#   분기로 달라진 영향(짝 비교에선 수정안이 외국인 비율을 바꾸지 않음) · S5 B~F 선임(5·10년차 저장본, 관찰·검증
#   런 각 4개, 189개국) 차이 0.
# [알려진 절충점] A급 대표팀 감독 능력이 낮아진다 — 빅클럽 현직이 거절한 자리를 하위 클럽 자국 감독이 받는다.
#   12345: A급 부임 14 → 19건, 평균 능력 88.7 → 83.3(19건 중 9건 83 이하), 777은 S1 +1.27. 짝 비교 예상 A급 약 −1.9.
#   S급은 거의 그대로. 재실험·기준 변경 없이 채택 — 이후 A급 대표팀 감독 수준은 관찰 항목.
MANAGER_NT_CLUB_ACCEPT_MODE = "walk"
MANAGER_NT_CLUB_ACCEPT_TABLE = ((1.0, 1.0), (0.90, 0.10), (0.80, 0.05), (0.0, 0.02))
MANAGER_NT_CLUB_ACCEPT_EARLY_YEARS = 2
MANAGER_GROWTH_JOBLESS_YEARS = 2         # 이만큼 이상 무직이면 "장기 무직"
MANAGER_GROWTH_JOBLESS_DROP = -0.5


# ════════════════════════════════════════════════════════════════
# [기능3] 능동 액션 — 이적 요청 / 재계약 협상
# ════════════════════════════════════════════════════════════════
# [2026-11-21 재설계, 신민용 확정] 이적 요청 = 구단이 판매를 거절한 오퍼에 대한 항의·재요청.
#   · 내가 수락한 오퍼를 원 소속 구단이 거절했을 때만, 그 오퍼 1건에 1번, 같은 오퍼 창 안에서만 가능.
#   · 감독 관계 −TRANSFER_REQUEST_REL_PENALTY. 구단은 거절된 그 오퍼(금액·조건 그대로)를 다시 판정한다 —
#     기존 판매 승인 공식(evaluate_offer_decision)에 최소 요구액 ×배율만 곱한다(비핵심 0.95 / 핵심 0.98, 핵심 =
#     팀 중요도 _my_team_importance_ratio ≥ TRANSFER_REQ_CORE_IMPORTANCE). 같은 구단 3시즌 안 두 번째 요청이면
#     기존 재평가 ×TRANSFER_REQ_REEVAL_MIN_ACCEPT_MULT(0.95)가 추가로 곱해진다. 재평가도 거절이면 잔류.
#   · 오퍼 관심(다른 구단이 나를 발견하는 단계)에는 관여하지 않는다(옛 관심 ×1.3·오퍼 OFF 무시 예외 폐기).
TRANSFER_REQUEST_REL_PENALTY = 25     # 요청 시 감독관계 즉시 하락
TRANSFER_REQ_MULT_NONCORE = 0.95   # 2026-11-21 0.85 → 0.95 (시드 101~160 재평가 승인 96%로 기준 30~70% 초과)
TRANSFER_REQ_MULT_CORE = 0.98      # 2026-11-21 0.93 → 0.98 (같은 측정 44%로 기준 5~30% 초과)
TRANSFER_REQ_CORE_IMPORTANCE = 0.7

# [2026-12 신설, 신민용 확정 — 일반 이적 요청(오퍼 없이)] 위 "거절 오퍼 재요청"과 별개 경로. 오퍼가 없어도 선수가 먼저
# 구단에 이적을 요청하면 구단이 이적 명단 등록을 승인하거나 거절한다.
#   · 시즌 중 언제든, 시즌(연도)당 1회. 거절되면 다음 시즌까지 재요청 불가. 승인·거절 모두 감독 관계
#     −TRANSFER_REQUEST_REL_PENALTY(성격 보정 그대로). 같은 구단 3시즌 안 두 번째 요청부터 기존 보유 의향 재평가
#     (TRANSFER_REQ_REEVAL_*)가 그대로 켜진다 — 거절 오퍼 재요청과 같은 기록(club_sale_intent_json["req"])을 쓴다.
#   · 승인 = 이적 명단 등록. 효과는 요청 뒤 "다음" 이적 시장(OFFER_ZONES 중 요청 주 이후 처음 시작하는 구간) 동안만:
#     ① 다른 구단 관심 ×TRANSFER_LIST_INTEREST_MULT — 구단 판매 추진 배율과 겹치면 곱하지 않고 큰 쪽만
#     ② 오퍼 OFF여도 그 이적 시장엔 오퍼가 온다
#     ③ 원 소속 구단 판매 최소 요구액 ×(비핵심 TRANSFER_REQ_MULT_NONCORE / 핵심 TRANSFER_REQ_MULT_CORE) — 거절 오퍼
#        재요청 배율과 같은 값이고, 둘이 겹쳐도 한 번만 곱한다.
#   · 승인 확률 = 역할별 기본값 + 계약 잔여 보정 + 감독 관계 보정(요청 전 관계) + 반복 요청 보정, 범위 제한.
#     역할은 지금 팀에서의 실제 역할(my_offer_role — 오퍼·시즌 기록과 같은 계산). 반복 요청 보정은 작게 둬서
#     요청을 되풀이해 구단을 쉽게 압박할 수 없게 한다. 판정 난수는 월드 salt·연도·구단·주차로 만든 지역 난수
#     (공용 random 흐름을 건드리지 않음).
TRANSFER_LIST_ENABLED = True
TRANSFER_LIST_INTEREST_MULT = 1.30
TRANSFER_LIST_APPROVE_BY_ROLE = {"핵심": 0.10, "주전": 0.25, "준주전": 0.35, "로테이션": 0.50,
                                 "유망주": 0.40, "대기": 0.75, "전력외": 0.90}
TRANSFER_LIST_APPROVE_DEFAULT = 0.40          # 역할을 못 구하면
TRANSFER_LIST_CONTRACT_BONUS = {0: 0.20, 1: 0.10}   # 계약 잔여 시즌(만료 연도 − 올해) → 가산. 2시즌 이상은 0
TRANSFER_LIST_REL_PER_POINT = 0.004           # (50 − 감독 관계) × 이 값 — 관계 0이면 +0.20, 100이면 −0.20
# [2026-12 차단안] 위 감독 관계는 이적 요청(일반·거절 오퍼 재요청)으로 떨어진 몫을 되돌린 값 — 요청의 대가(관계 하락)를
# 승인 확률 상승으로 돌려받는 순환을 막는다. 실제 관계는 복구하지 않고, 경기·훈련 등 다른 이유의 변화는 반영한다.
# 기록은 입단·방출·입대·제대·감독 교체로 관계가 새로 정해질 때 지운다(임대는 직전 관계를 복원하므로 유지).
TRANSFER_LIST_REPEAT_BONUS = 0.05             # 같은 구단 3시즌 안 두 번째 요청부터(일반·거절 오퍼 요청 합산)
TRANSFER_LIST_PROB_CLAMP = (0.03, 0.95)

# 재계약 협상: 성공 시 연봉 인상 + 계약 연장, 실패 시 감독관계 소폭 하락
#   협상 성공 확률 = base + 평점보정 + 감독관계보정
RENEW_NEGOTIATE = {
    "base_prob": 0.45,
    "rating_per_point": 0.18,   # (평점-6.5) * 이 값
    "rel_per_10": 0.06,         # (관계-50)/10 * 이 값
    "raise_success": (0.12, 0.30),  # 성공 시 연봉 인상폭 범위
    "raise_fail_rel": -8,           # 실패 시 감독관계 변화
    "extend_years": 2,              # 성공 시 연장 연수
}

# ════════════════════════════════════════════════════════════════
# [경기 로그 풍부화] 문구 풀 — 같은 이벤트도 다양한 표현으로 출력
# ════════════════════════════════════════════════════════════════
# 포지션별 긍정/부정 플레이 문구 풀. _pos_events()가 여기서 랜덤 추출한다.
#   기존 3개씩 → 8~12개씩으로 확장해 반복 체감을 줄인다.
#   텍스트만 다양화하는 1단계이므로 평점 영향은 기존 로직(±0.3) 그대로 유지.
MATCH_PHRASES = {
    "GK": (
        ["선방 성공!", "공중볼 장악", "정확한 킥 배급", "1대1 저지!", "빠른 발 빼기",
         "크로스 차단", "침착한 빌드업", "각 좁히기 성공", "위치 선정 완벽", "데드볼 처리 안정"],
        ["포지셔닝 실수로 위기", "펀칭 미스", "킥 부정확", "공중볼 놓침",
         "느린 반응", "백패스 처리 불안", "각 내주며 위기 허용"],
    ),
    "CB": (
        ["태클 성공!", "헤딩 클리어", "인터셉트", "라인 컨트롤 완벽", "몸싸움 압도",
         "위기 차단!", "빌드업 전개", "커버 플레이 일품", "공중볼 제압", "수비 조율 리드"],
        ["마킹 실수", "태클 미스", "헤딩 경합 패배", "라인 붕괴 유발",
         "백패스 실수", "공간 허용", "몸싸움 밀림"],
    ),
    "LB": (
        ["오버랩 침투!", "정확한 크로스", "측면 태클 성공", "공격 가담 활발", "1대1 수비 완벽",
         "라인 백업 안정", "빠른 전환 시발점", "측면 봉쇄"],
        ["역습 허용", "마킹 실수", "크로스 차단 실패", "측면 공간 노출", "오버랩 후 복귀 지연"],
    ),
    "RB": (
        ["오버랩 침투!", "정확한 크로스", "측면 태클 성공", "공격 가담 활발", "1대1 수비 완벽",
         "라인 백업 안정", "빠른 전환 시발점", "측면 봉쇄"],
        ["역습 허용", "마킹 실수", "크로스 차단 실패", "측면 공간 노출", "오버랩 후 복귀 지연"],
    ),
    "CDM": (
        ["볼 차단!", "전진 패스 연결", "수비 라인 보호", "공간 메우기 완벽", "압박 차단",
         "템포 조절 리드", "롱패스 전환 성공", "위치 선정 탁월"],
        ["패스 미스", "포지셔닝 실수", "압박 회피 실패", "공 빼앗김", "커버 지연"],
    ),
    "CM": (
        ["키패스 성공", "드리블 돌파", "공간 침투", "박스투박스 활약", "전환 패스 일품",
         "중원 장악", "전진 드리블", "압박 탈출 성공", "경기 조립 리드"],
        ["턴오버", "패스 미스", "공 소유 실패", "압박에 고전", "중원 장악 실패"],
    ),
    "CAM": (
        ["창의적 스루패스", "드리블 돌파 성공!", "공간 침투", "기회 창출", "전방 연계 일품",
         "킬패스 시도", "수비 라인 붕괴 유도", "공간 발견", "원투 패스 전개"],
        ["찬스 창출 실패", "결정력 부족", "패스 차단당함", "공 소유 빼앗김", "연계 실패"],
    ),
    "LW": (
        ["폭발적 드리블 돌파!", "정확한 크로스", "속도로 측면 제압", "컷인 슈팅 시도", "1대1 돌파 성공",
         "역습 선봉", "측면 헤집기", "백라인 흔들기"],
        ["드리블 실패", "크로스 미스", "수비에 막힘", "오프사이드", "마무리 부정확"],
    ),
    "RW": (
        ["폭발적 드리블 돌파!", "정확한 크로스", "속도로 측면 제압", "컷인 슈팅 시도", "1대1 돌파 성공",
         "역습 선봉", "측면 헤집기", "백라인 흔들기"],
        ["드리블 실패", "크로스 미스", "수비에 막힘", "오프사이드", "마무리 부정확"],
    ),
    "CF": (
        ["공간 침투 성공!", "영리한 연계 플레이", "키패스 배급", "포스트 플레이 안정", "수비 끌어들이기",
         "헤딩 경합 승리", "박스 안 침투", "연계 후 전환"],
        ["빅찬스 미스", "오프사이드", "마무리 실패", "고립", "연계 끊김"],
    ),
    "ST": (
        ["날카로운 공간 침투!", "포스트 플레이 완벽", "위협적 슈팅", "수비 등 뒤 침투", "헤딩 경합 승리",
         "결정적 움직임", "박스 장악", "압박으로 실수 유도"],
        ["빅찬스 미스!", "결정력 부족", "오프사이드", "고립", "슈팅 부정확"],
    ),
}

# 골 상황별 묘사 풀. (분/점수 맥락에 따라 _write_match_log 가 골라 쓴다)
GOAL_PHRASES = {
    "normal":  ["⚽ 침착한 마무리 골!", "⚽ 깔끔한 득점!", "⚽ 골망을 흔들다!",
                "⚽ 정확한 슈팅으로 득점!", "⚽ 결정적 한 방!"],
    "opener":  ["⚽ 선제골을 터뜨리다!", "⚽ 균형을 깨는 선제 득점!", "⚽ 경기 첫 골!"],
    "equalizer":["⚽ 동점골!", "⚽ 경기를 원점으로! 동점 득점", "⚽ 균형을 되돌리는 골!"],
    "winner":  ["⚽ 결승골!! 승리를 결정짓다", "⚽ 천금같은 결승골!", "⚽ 승부를 가르는 골!"],
    "comeback":["⚽ 역전골!! 경기를 뒤집다", "⚽ 짜릿한 역전 득점!", "⚽ 분위기를 가져오는 역전골!"],
    "late":    ["⚽ 종료 직전 극장골!!", "⚽ 버저비터 같은 막판 골!", "⚽ 후반 추가시간 결승골!!"],
}

# 총평 풀 — (평점대, 결과) 조합. _write_match_log 에서 맥락에 맞게 추출.
VERDICT_PHRASES = {
    "great_win":  ["🌟 경기를 지배한 완벽한 활약!", "🌟 팀 승리를 이끈 발군의 플레이!", "🌟 인생 경기를 펼치다!"],
    "great":      ["⭐ 빛나는 개인 활약", "⭐ 경기 내내 위협적이었다", "⭐ 최고의 컨디션"],
    "good_win":   ["👍 승리에 기여한 좋은 경기", "👍 안정적인 활약으로 승리 보탬", "👍 제 몫을 다한 경기"],
    "good":       ["🙂 무난하고 좋은 경기", "🙂 꾸준한 활약", "🙂 안정적인 플레이"],
    "average":    ["😐 평범한 경기", "😐 특별할 것 없는 하루", "😐 무난했던 경기"],
    "poor":       ["😞 아쉬움이 남는 경기", "😞 부진했던 하루", "😞 컨디션이 올라오지 않았다"],
    "terrible":   ["💀 최악의 경기", "💀 잊고 싶은 하루", "💀 경기 내내 헤맸다"],
    "loss_effort":["😤 패했지만 분투한 경기", "😤 패배 속 빛난 투혼", "😤 결과는 아쉬웠던 호투"],
}
# ══════════════════════════════════════════════════════════════
# [2026-07 신설] 컵/챔스/국제대회 결장 사유 한글 라벨.
# get_my_cup_matches/get_my_cl_matches/get_my_intl_matches가 반환하는
# "absence_reason" 필드를 커리어/은퇴창 결과 표시에 "(부상)" 식으로
# 붙이기 위해 ui/career_window.py, ui/retire_window.py가 공유해서 쓴다.
# ══════════════════════════════════════════════════════════════
ABSENCE_REASON_KO = {
    "injury": "부상",
    "suspension": "출전정지",
    "bench": "벤치",
    "red_card": "조기퇴장",
}


def format_result_with_absence(m: dict) -> str:
    """[2026-07 수정, 신민용 요청: "패(부상)/승(퇴장) 이런 표시가 오히려
    방해된다 — 없애줘"] 원래는 결장 사유가 있으면 "패 (부상)" 식으로 붙여서
    보여줬는데, 실전에서는 그냥 결과(승/무/패)만 보는 게 더 깔끔하다는
    피드백을 반영해 결장 사유 표시를 껐다. 함수 자체(와 이걸 호출하는
    career_window.py/retire_window.py 아홉 곳)는 그대로 두고, 여기 한
    곳에서만 결과 문자열을 순수하게 반환하도록 바꿨다 — absence_reason은
    더 이상 표시에 쓰지 않는다."""
    return m.get("result", "")

# ══════════════════════════════════════════════════════════════
# [2026-08 신설, 신민용 리포트: "포메이션엔 AI 73QU로 뜨는데 이적 로그엔
# AI (331454)로 따로 뜬다"] AI 선수 표시 코드 — ai_players.id(전세계
# 유일 PK)를 4자리 36진수(0-9,A-Z)로 바꿔 "AI"+4자(항상 정확히 6자)
# 형식으로 만든다. 예전엔 이 변환이 ui/formation_widget.py 안에만 있어서
# (포메이션 화면 전용), 세이브 전체 기간에 걸친 영구 기록인 이적
# 로그(ai_lifecycle.py)는 "AI (id)"라는 별도 형식을 썼다 — 같은 선수인데
# 화면마다 표시가 달라 헷갈렸다. 여기 하나로 합쳐서 두 곳이 똑같은 코드를
# 쓰게 한다(36**4 = 1,679,616명까지 절대 안 겹침).
# ══════════════════════════════════════════════════════════════
_AI_CODE_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

def ai_player_code(pid) -> str:
    """ai_players.id → "AI"+36진수 코드(최소 4자리, 필요하면 그 이상).
    pid가 없거나 음수(가상/폴백 선수)면 "AI0000".

    [2026-09 버그수정, 신민용 리포트: "80년까지 진행하니 AIUDO0 이 선수가
    2명이 생긴다 — A가 가득 차면 B로 넘어가야 하는 거 아니냐. 같은 코드가
    2개면 새로 생긴 애만 뜨고 처음 있던 애는 안 뜬다"] 예전엔 자릿수를
    **정확히 4로 고정**하고 초과분을 그냥 버렸다(for _ in range(4) 뒤에
    남은 n을 무시) — 36^4 = 1,679,616을 넘는 id부터는 코드가 처음부터
    다시 한 바퀴 돌아서 서로 다른 선수가 같은 코드를 갖게 된다. 세계
    초기 생성이 약 26.9만 명이고 매 시즌 신인이 약 1.9만 명씩 들어오므로
    (실측) 대략 74시즌 근처에서 이 한계를 넘는다 — 리포트의 "80년"과
    정확히 맞아떨어진다. 코드가 겹치면 검색이 id 단건 조회(world_browser.
    _decode_ai_code → WHERE p.id=?)로 가므로 둘 중 하나만 나오는 것도
    같은 원인이다.

    이제 남은 자릿수만큼 계속 올려서 절대 겹치지 않게 한다 — 36^4 미만
    (=기존 세이브의 거의 모든 선수)은 결과가 예전과 100% 동일하고(앞을
    0으로 채운 4자리), 그 위로만 5자리("AI10000")·6자리로 자연스럽게
    늘어난다. 기존에 쓰던 코드가 바뀌지 않으므로 세이브 호환성도 그대로다.
    """
    if pid is None or pid < 0:
        return "AI0000"
    n = int(pid); out = []
    for _ in range(4):
        n, r = divmod(n, 36)
        out.append(_AI_CODE_DIGITS[r])
    while n:                      # 4자리를 넘어가면 자릿수를 늘린다
        n, r = divmod(n, 36)
        out.append(_AI_CODE_DIGITS[r])
    return "AI" + "".join(reversed(out))


def ai_manager_code(mid) -> str:
    """[2026-09 신설, 신민용 확정: "감독은 일단 코드로 저장해야 한다"]
    managers.id → "MG"+36진수 코드. ai_player_code와 같은 규칙(최소 4자리,
    넘치면 자릿수 증가 — 절대 안 겹침)이고 접두어만 다르다. 선수 id와
    감독 id는 둘 다 1부터 시작하는 별개 번호라 숫자가 겹치므로, 같은
    "AI"를 쓰면 AI0001 선수와 AI0001 감독이 생긴다 — 그래서 MG로 나눈다.
    database.assign_manager_codes가 이 값을 managers.name에 그대로 저장한다."""
    try:
        n = int(mid)
    except (TypeError, ValueError):
        return "MG0000"
    if n < 0:
        return "MG0000"
    out = []
    for _ in range(4):
        n, r = divmod(n, 36)
        out.append(_AI_CODE_DIGITS[r])
    while n:
        n, r = divmod(n, 36)
        out.append(_AI_CODE_DIGITS[r])
    return "MG" + "".join(reversed(out))

# ══════════════════════════════════════════════════════════════
# [2026-09 신설, 신민용 리포트: "노화 재설계로 40대에도 OVR이 꽤 높게
# 남는 선수가 나오는 구조가 됐는데, 국가대표 선발이 그냥 OVR 순 정렬이면
# 40대가 여러 명 동시에 뽑히는 이상한 상황이 생길 수 있다"] 실제 확인
# 결과 database.get_country_squad_players()의 선발 정렬 기준이
# "(ap.ovr - ABS(ap.age-27)*0.3) DESC"였다 — 27세 대칭이라 유망주에게도
# 페널티를 먹이면서 정작 40세는 겨우 -3.9점(OVR 5~10점 차이에도 뒤집힘),
# 포지션 구분도 전성기(peak_ovr) 구분도 전혀 없었다.
#
# 신민용이 직접 제시한 설계 원칙을 반영해 재설계:
#   - 33세까지는 페널티 없음("정상") — 34세부터 나이대별로 점점 가팔라짐
#   - 포지션군별 민감도(GK 제일 관대 → CB → 미드 → 윙어/공격수 제일 민감)
#   - "전성기 OVR"이 아주 높은 선수(레전드급)는 페널티를 크게 감면 —
#     "전성기 95 이상이면 예외적으로 30대 후반~40대도 가능" 취지
#   - 절대 컷오프가 아니라 "감점"이라 그 자리 경쟁자가 약하면(선수층이
#     얇은 나라 등) 여전히 뽑힐 수 있음 — 상대적 랭킹은 기존처럼
#     get_country_squad_players의 포지션별 "남은 후보 중 최고 점수" 로직이
#     그대로 담당(자연히 그 나라·그 포지션의 실제 경쟁자 수준이 반영됨).
# ══════════════════════════════════════════════════════════════
INTL_POS_AGE_GROUP = {
    "GK": "gk",
    "CB": "def", "LB": "mid", "RB": "mid",
    "CDM": "mid", "CM": "mid", "CAM": "mid",
    "LW": "att", "RW": "att", "CF": "att", "ST": "att",
}

# 포지션군별 노화 페널티 배율 — 숫자가 클수록 나이에 더 민감(불리).
# GK(가장 오래감) < CB(비교적 오래감) < 미드(평균) < 공격/윙어(스피드
# 의존도 높아 제일 민감).
INTL_AGE_GROUP_MULT = {"gk": 0.5, "def": 0.75, "mid": 1.0, "att": 1.4}


def intl_age_band_penalty(age: int) -> float:
    """나이대별 "기준" 페널티(포지션 배율 곱하기 전, mid 기준으로 설계).
    33세까지 0, 그 이후 구간마다 기울기가 가팔라진다(34~35 약간 불리,
    36~37 상당히 불리, 38~39 매우 불리, 40+ 극단적으로 불리 — 신민용
    확정 구간)."""
    if age <= 33:
        return 0.0
    if age <= 35:
        return (age - 33) * 1.5          # 34~35세: 1.5~3.0
    if age <= 37:
        return 3.0 + (age - 35) * 3.5    # 36~37세: 6.5~10.0
    if age <= 39:
        return 10.0 + (age - 37) * 6.0   # 38~39세: 16.0~22.0
    return 22.0 + (age - 39) * 10.0      # 40세부터: 32.0, 41세 42.0 ...


def intl_peak_relief(peak_ovr: int, age: int) -> float:
    """전성기 OVR이 아주 높은 "레전드"는 노화 페널티를 크게 깎아준다
    (1.0=감면 없음, 낮을수록 많이 감면). 33세 이하거나 전성기 정보가
    없으면 어차피 기준 페널티 자체가 0이라 영향 없음.
    신민용 확정 기준: <90 감면 없음 / 90~94 소폭 / 95~96 중간 / 97~99
    크게 / 100 거의 면제("역사적인 선수라면 40대까지 국대가 나와도
    이상하지 않음")."""
    if age <= 33 or not peak_ovr:
        return 1.0
    if peak_ovr >= 100:
        return 0.15
    if peak_ovr >= 97:
        return 0.30
    if peak_ovr >= 95:
        return 0.55
    if peak_ovr >= 90:
        return 0.80
    return 1.0


def intl_selection_score(ovr, age, position, peak_ovr):
    """국가대표 선발 순위용 점수 — OVR에서 나이·포지션·전성기 기반
    페널티를 뺀다. SQLite 커스텀 함수로 등록되어(database._new_raw_conn
    참고) get_country_squad_players의 ORDER BY에서 직접 쓰인다."""
    ovr = ovr or 0
    age = age or 25
    peak_ovr = peak_ovr or ovr
    grp = INTL_POS_AGE_GROUP.get(position, "mid")
    mult = INTL_AGE_GROUP_MULT.get(grp, 1.0)
    penalty = intl_age_band_penalty(age) * mult * intl_peak_relief(peak_ovr, age)
    return ovr - penalty

# ─── 병역 시스템 / 군데스리가 (2026-10 신설, 신민용 확정) ─────────────
# 설계 요약(상세는 military_service.py 모듈 docstring):
#  - 대상: 국적이 대한민국인 선수(내 선수는 국적 슬롯 중 하나라도 한국).
#  - 매년 새해(1주차)에만 입대, 복무 2년, 평생 1번. 31세가 되는 새해까지
#    안 갔으면 강제 입대.
#  - 군팀은 연봉 0원, 다른 이적/임대/방출 없음 — 팀이 바뀌는 건 승강
#    플레이오프 결과에 따른 진급/강등(선수단 맞교환)뿐.
#  - 파워랭킹/클럽대항전/국대 선발/발롱도르에 반영 안 됨.
#
# [기능 스위치] False면 월드에 "군대" 국가·리그·팀이 생성되지 않고 병역
# 로직도 전혀 돌지 않는다 — 단계별 구현 중 기존 결과를 100% 그대로
# 유지하기 위한 장치. 격리(2단계)·초기 입대(3단계)·새해 처리(4단계)가
# 다 들어간 뒤에 켠다.
# [2026-10] 1~6단계(격리·초기 입대·새해 처리·리그/승강·화면) 검증 완료 후 켬.
# 내 선수 병역(7단계)은 아직 — 켜져 있어도 내 선수는 입대 대상에서 빠진 상태로 진행된다.
MILITARY_ENABLED = True

MILITARY_COUNTRY = "군대"          # LEAGUE_DATA/countries에서 쓰는 가상 국가명
# countries 표에 들어가는 "군대" 행. 대륙은 실제 대륙 이름과 겹치지 않는 값으로
# 둬서 대륙별 로직(대륙컵·대륙 클럽대항전·국적 추첨)에 우연히라도 안 걸리게
# 한다. fifa_rank는 NULL이면 SQLite ASC 정렬에서 맨 앞(=최강국)으로 올라오므로
# 반드시 큰 값. 그래도 격리는 이 값들이 아니라 is_military_* 판정이 책임진다.
MILITARY_COUNTRY_FLAG = "🪖"
MILITARY_COUNTRY_CONTINENT = "군대"
MILITARY_COUNTRY_LANGUAGE = "한국어"
MILITARY_COUNTRY_FIFA_RANK = 999
MILITARY_TARGET_NATIONALITY = "대한민국"
MILITARY_SERVICE_YEARS = 2         # 복무 기간(=계약 2년, 시즌 2개)
MILITARY_FORCED_AGE = 31           # 이 나이가 되는 새해까지 미필이면 강제 입대
MILITARY_PLAYER_OFFER_MIN_AGE = 20 # 내 선수: 이 나이부터 오퍼 창에 군팀 2곳 표시
MILITARY_PLAYER_OFFER_TEAMS = 2
MILITARY_ROSTER_RANGE = (23, 26)   # 군팀 로스터(최소=K리그 최소). 모자라도 보충 생성 안 함
MILITARY_INITIAL_CLUB_CAP = 4      # 게임 시작 시 한 구단에서 동시에 입대시키는 최대 인원
# [2026-10 실측 반영] 2부 8팀 → 10팀(9사단 백마·15사단 승리 추가): 14팀×26=364명(연 182명)으로는
# 12시즌 실측 입대 수요(연 200~230명)를 못 받아 연기가 5→193명까지 쌓였다 → 16팀×26=416명(연 208명).
# [2026-10 신민용 확정] 상반기·하반기에 각각 리그 한 바퀴 이상: 1부 6팀은 반기마다 20경기(총 40),
# 2부 10팀은 반기마다 18경기(총 36). 일정 엔진의 1사이클(=2전)은 "1다리 상반기·2다리 하반기"라
# 1부 8전(4사이클), 2부 4전(2사이클)이 된다.
MILITARY_LEAGUE_MATCHES = {1: 40, 2: 36}
# 일정 엔진의 "맞대결 횟수(legs)" — 일반 리그는 팀 수로 정해지지만(6팀→6전, 10팀→4전)
# 군데스리가는 부수별로 고정한다: 1부 8전(6팀→40경기), 2부 4전(10팀→36경기).
MILITARY_LEGS_BY_TIER = {1: 8, 2: 4}
MILITARY_PLAYOFF_TEAMS = 4         # 2부 상위 4팀 단판 토너먼트(1v4, 2v3 → 결승) → 1부 6위와 단판 승강전
# [2026-10 버그수정 — 신민용 확정 설계값 복원] 내 선수 제대 후 배율: 복무 1년차 시즌의 군데스리가
# 승강전 진급/강등 + 그 시즌 역할 기준(game_engine._my_military_po_swap). v0.23.0에서 이 처리 코드가
# 이 두 상수를 불러오게 들어갔지만 상수 자체가 한 번도 정의된 적이 없어, 내 선수만 승강 맞교환에서
# 빠지고(AI는 정상) 배율도 1.0으로 남았다. 진급·강등이 없으면 1.0(입대 때 값 그대로).
# 내 선수 역할은 _role_from_play_ratio가 주전·로테이션·대기만 돌려주므로 "핵심" 칸은 설계표 그대로
# 두되 지금은 쓰이지 않는다(핵심 판정은 새로 만들지 않음). 대기·전력외는 진급·강등 모두 0.9.
MILITARY_SWAP_FACTOR = {
    "진급": {"핵심": 1.2, "주전": 1.15, "준주전": 1.125, "로테이션": 1.1},     # [2026-11-16] 준주전 = 중간
    "강등": {"핵심": 0.8, "주전": 0.85, "준주전": 0.875, "로테이션": 0.9},
}
MILITARY_SWAP_BENCH_FACTOR = 0.9
MILITARY_CUP_NAME = "국군컵"

# 병역 상태 코드(DB 저장값) → 화면 표시. "" = 병역 대상 아님(한국 국적 아님).
MILITARY_STATUS_NONE = ""
MILITARY_STATUS_UNSERVED = "unserved"
MILITARY_STATUS_SERVING = "serving"
MILITARY_STATUS_SERVED = "served"
MILITARY_STATUS_EXEMPT = "exempt"
MILITARY_STATUS_LABELS = {
    MILITARY_STATUS_UNSERVED: "미필",
    MILITARY_STATUS_SERVING: "복무중",
    MILITARY_STATUS_SERVED: "군필",
    MILITARY_STATUS_EXEMPT: "면제",
}

# 선수 유형별 입대 연령 범위(포함). 매년 현재 소속 리그·역할로 유형을 다시
# 판정하고, 가상 입대 나이를 이 범위(가운데 쪽에 몰리게)에서 뽑는다.
MILITARY_TYPE_AGE_RANGE = {
    "바닥": (20, 22),   # [2026-10 신민용 확정] 군대는 AI·내 선수 모두 20세부터 (19→20)
    "세미": (20, 24),
    "평범": (23, 26),
    "애매함": (24, 28),
    "엘리트": (27, 30),
}
MILITARY_TYPE_ORDER = ("바닥", "세미", "평범", "애매함", "엘리트")
MILITARY_MIN_AGE = 20   # 입대 가능 최소 나이(유형 범위와 별개로 마지막 안전장치)
# 유형 판정: 리그 수준 = 그 리그 소속 선수 평균 OVR(매번 실측). K리그1/2/3 평균을
# 기준선으로 삼아 해외 리그도 같은 잣대로 본다. MARGIN = "그 기준선 수준" 허용폭,
# TOP_GAP = K1보다 이만큼 높으면 "상위 리그(유럽 A급 이상 등)".
#   상위 리그 : 주전·핵심 → 엘리트 / 로테이션 → 애매함 / 그 외 → 평범
#   K1 수준   : 핵심 → 엘리트 / 주전 → 애매함 / 그 외 → 평범
#   K2 수준   : 주전·핵심 → 평범 / 그 외 → 세미
#   K3 수준   : 주전·핵심 → 세미 / 그 외 → 바닥
#   그 아래   : 바닥.   국대 단골은 유형과 무관하게 엘리트 + 30세까지 연기.
MILITARY_LEVEL_MARGIN = 1.0
MILITARY_TOP_LEAGUE_GAP = 4.0
# 국대 단골(최근 N년 안에 본선 대회 최종 명단 1회 이상)은 유형과 무관하게
# 입대를 이 나이까지 미룬다(면제 대회 우승을 노리는 현실 패턴).
MILITARY_NATIONAL_REGULAR_AGE = 30
MILITARY_NATIONAL_REGULAR_WINDOW_YEARS = 2

# 면제: 대회 kind → 한국의 최소 성적. 최종 명단(26인)에 들었으면 출전
# 0경기여도 면제. 친선전(power_eval)은 면제 없음.
#   world=월드컵(준우승 이상) / continent=아시안컵(준우승 이상) / region=동아시안컵(우승)
MILITARY_EXEMPT_RESULT = {"world": "runner_up", "continent": "runner_up", "region": "winner"}

# 내 선수 제대 후 평가절하: 오퍼 수·제안 연봉·이적료 평가에 곱한다.
# 복무 중 출전 비율이 LOW_PLAY 미만이면 더 낮은 배율. 제대 후 공식 경기를
# RECOVERY_MATCHES만큼 뛰면 선형으로 1.0까지 회복. 팀 수준 하향은 따로 안 건다.
MILITARY_DEVALUE = 0.8
MILITARY_DEVALUE_LOW_PLAY = 0.7
MILITARY_LOW_PLAY_RATIO = 0.30
MILITARY_DEVALUE_RECOVERY_MATCHES = 10

# [2026-10 신설, 신민용 확정] 군 복무 일정 — 복무 중엔 일정이 거의 고정이다.
#   · 리그는 토요일, 국군컵은 무조건 수요일. 리그 라운드가 토요일 수보다 많으면(1부 6팀×8전=40 >
#     토요일 36번) 남는 라운드만 국군컵이 없는 주의 수요일에 둔다. 일요일은 휴식.
#   · 평일(월~금)은 "일과"로 잠긴다(훈련 선택 없음). 중간 비시즌 가운데 1주는 "유격",
#     겨울 비시즌 51주는 "혹한기".
#   · 군 리그는 네이션스 A매치 기간과 무관하다(군인은 국가대표에 안 뽑힌다).
#   · 복무 중엔 훈련·휴식으로 바뀌는 능력치가 고정된다(나이로 떨어지는 OVR은 그대로).
MILITARY_LEAGUE_DOW = 5            # 토요일(주 첫날=월요일=0)
MILITARY_MIDWEEK_DOW = 2           # 수요일
MILITARY_GUERRILLA_WEEK = day_to_week((WINTER_OFFER_START_DAY + LEAGUE_SECOND_HALF_START_DAY - 1) // 2)  # 26주
MILITARY_WINTER_DRILL_WEEK = 51
MILITARY_DUTY_WORK = "일과"
MILITARY_DUTY_GUERRILLA = "유격"
MILITARY_DUTY_WINTER = "혹한기"
# 복무 중 하루 일과의 스트레스·신체부담은 이 훈련 강도와 같게(능력치 변화는 없음).
MILITARY_DUTY_LOAD_AS = {MILITARY_DUTY_WORK: "저강도", MILITARY_DUTY_GUERRILLA: "중강도",
                         MILITARY_DUTY_WINTER: "중강도", "휴식": "휴식"}
# [2026-10 신민용 확정] 해외 구단 소속 미필은 구단이 입대를 허락하지 않는다 — 31세 1주차 강제 입대
# 때까지 못 가고, 그때 계약이 해지된다. 그래서 해외 구단과의 계약은 30세 시즌까지만(연장도 그 안에서만).
# AI 해외파도 같다(최대한 늦게 = 31세 강제 입대).
MILITARY_ABROAD_LAST_CONTRACT_AGE = MILITARY_FORCED_AGE - 1   # 30


# ════════════════════════════════════════════════════════════════
# [2026-10 신설, 신민용 확정 — 실험 스위치] 국대 브레이크아웃 영구화
# database._apply_intl_breakout이 선수를 92~96(B급) 등으로 올릴 때 potential_ovr·peak_ovr도
# max(기존, 목표)로 올린다. 꺼져 있으면 예전처럼 현재 OVR만 바뀐다(다음 시즌 성장/노화가
# 옛 잠재력·최고점 쪽으로 되돌림). 인원 상한(B 5 / C 3 / D 2 / E·F 1)은 그대로.
# [2026-10 확정 ON, 신민용] 10시즌 × 2시드: 다음 시즌 유지율 49/54% → 61/71%, 26~29세 평균
# −1.5 → −0.3, B급 나라당 90+ 1.08/1.19 → 1.54/1.58(폭증 없음), 꺼짐 결과는 기존 기준선과 동일.
# ════════════════════════════════════════════════════════════════
INTL_BREAKOUT_PERSIST_ENABLED = True

# ════════════════════════════════════════════════════════════════
# [2026-12 신설, 신민용 확정 — B+C안] 국대 브레이크아웃 = "잠재력만" 올린다.
#   - 대상: 기준선 미만이면서 브레이크아웃 시점 나이 INTL_BREAKOUT_MAX_AGE 이하(다음 시즌 나이 25 이하 =
#     성장기) · 아직 수혜를 받은 적 없는 선수(ai_players.intl_breakout_year=0) · 편집 선수 제외.
#     그중 OVR이 가장 높은 1명.
#   - 변경: potential_ovr = max(기존, 목표) + intl_breakout_year = 그 해. 현재 OVR·스탯·peak_ovr은 그대로,
#     rescale 호출 없음(노장 최고점·OVR 하락 문제도 이 경로에서 사라진다). 실제 성장은 기존 성장 규칙·소속팀 상한.
#   - 정원 계산(가안): "현재 OVR ≥ 기준선" 또는 "수혜자이면서 나이 ≤ INTL_BREAKOUT_RESERVE_AGE·잠재력 ≥ 기준선"
#     (편집 선수·가상 유스 제외). 26세가 되면 잠재력 예약은 나이 조건으로 자동 해제.
#     [나안 폐기 — 10시즌 검증 1시즌차 실측] 수혜 여부 없이 "25세 이하·잠재력 ≥ 기준선"으로 세면 자연 고잠재
#     유망주만으로 B 26/28·C~F 전 나라 정원이 이미 차서 발동 0건이었다.
#   - False면 예전(현재 OVR 즉시 상승 + 위 PERSIST 스위치) 동작과 100% 동일.
# ════════════════════════════════════════════════════════════════
INTL_BREAKOUT_POTENTIAL_ONLY = True
INTL_BREAKOUT_MAX_AGE = 24        # 브레이크아웃 대상 최대 나이(시점 나이)
INTL_BREAKOUT_RESERVE_AGE = 25    # 잠재력만으로 정원 한 자리를 예약하는 최대 나이

# ════════════════════════════════════════════════════════════════
# [2026-10 신설, 신민용 확정] U-23 올림픽 (남자) — 로직은 competition/olympics.py
#   - 2000·2004·2008…(4년 주기, 네이션스 예선 해) 개최. 개최국·자동 진출 없음.
#   - 겨울 휴식기(25~28주): 대륙별 예선 — 월드컵 예선 엔진·날짜 규칙 그대로,
#     대륙별 티켓은 항상 32팀 월드컵 체제(WC_QUAL_32 / WC_QUOTA) 비율.
#   - 연말(45~52주): 본선 — 항상 32팀(8조×4 → 16강 → 8강 → 4강 → 결승·동메달 결정전),
#     월드컵 본선과 같은 일정 규칙(TOURNAMENT_SCHEDULE_RULES["world_cup_32"]).
#   - 자격: 그 해 게임 나이 23세 이하(최소 나이 없음), 복무 중 선수 불가, 와일드카드 없음.
#     23세 이하로 18명·GK 2명을 못 채우면 모자란 자리만 24 → 25 → 26세… 순으로 보충.
#   - 명단 18명(주전 11 + 교체 7, GK 2) + "후보 탈락" 4명. 본선 직전에 명단을 다시 뽑는다.
#   - 기록: 국제대회 기록(국제전·AI 국제대회 기록·국가 기록)에는 남기고, A매치(캡·A매치 골·
#     파워랭킹·국적 고정·감독 평가·발롱 국대 점수)에서는 뺀다.
#   - 끄면(False) 올림픽 대회·표·컬럼 자체가 만들어지지 않아 기존과 결과가 완전히 같다.
# ════════════════════════════════════════════════════════════════
OLYMPICS_ENABLED = True
OLYMPIC_ANCHOR_YEAR = 2000          # 4년 주기 위상(2000·2004·2008…). 시작 연도와 무관하게 이 위상으로 연다.
OLYMPIC_INTERVAL = 4
OLYMPIC_MAX_AGE = 23                # 그 해 게임 나이 상한(최소 나이 없음)
OLYMPIC_NAME = "U-23 올림픽"          # 대회명: "2000 U-23 올림픽", 예선: "2000 U-23 올림픽 유럽 예선"
OLYMPIC_SQUAD_SIZE = 18             # 주전 11 + 교체 7
OLYMPIC_GK = 2
OLYMPIC_RESERVE_CUT = 4             # 후보 탈락 표시 인원
# [2026-10 신설, 신민용 확정 B안] 예외 선발 — 정원표로 18명에서 빠진 선수가 후보 전체 선발 점수 상위
# OLYMPIC_EXCEPTION_TOP위 안이고, 바꿀 교체 선수보다 OLYMPIC_EXCEPTION_MIN_GAP점 이상 높을 때만 교체
# 명단에 넣는다(팀당 최대 OLYMPIC_EXCEPTION_MAX명, GK 제외, 주전은 그대로). 상위 11위·점수차 없음(1차
# 시안)은 211개국 중 180개국에서 명단이 바뀌어 '예외'가 아니었다 — 압도적인 경우만 잡도록 좁혔다.
OLYMPIC_EXCEPTION_TOP = 5
OLYMPIC_EXCEPTION_MIN_GAP = 5.0
OLYMPIC_EXCEPTION_MAX = 2
# 본선 성적 표시 — 메달권은 메달, 나머지는 "8강 탈락" 식(조별리그는 "조별리그 탈락").
OLYMPIC_RESULT_LABEL = {"우승": "금메달", "준우승": "은메달", "3위": "동메달", "4위": "4위",
                        "8강": "8강 탈락", "16강": "16강 탈락"}
# [2026-11 분리, 신민용 확정] 올림픽 대회 위상 = 0.26 독립 고정값(클럽대회 위상표 _CLUB_COMP_WEIGHT와
# 같은 이름 체계). 예전엔 "유럽 컨퍼런스리그 위상(game_engine._CLUB_COMP_WEIGHT[("유럽","ecl")]) × 0.5"로
# 정의돼 있어서, 클럽대회 점수표를 고치면 올림픽 위상도 저절로 따라 움직였다(컨퍼런스 0.52→0.46 조정 때
# 발견). 클럽대회 위상과 국가대표 대회 위상은 별개 설계 결정이라 연결을 끊고 분리 직전 값(0.52 × 0.5)을
# 그대로 고정한다. 쓰이는 곳은 골든보이·코파 트로피 채점의 올림픽 경기 수준(game_engine._ballon_comp_level)
# 하나뿐이다 — 올림픽은 성인 개인상(발롱도르·FIFA 올해의 선수 등)에 들어가지 않는다. 예전 성인 개인상용
# 올림픽 가산 함수와 그 전용 상수(평점 배율 상한·개인상 비율)는 호출부가 없어 2026-11 정리 때 지웠다.
OLYMPIC_COMP_WEIGHT = 0.26
# [2026-10 4단계] 화면 — 글자·테두리 은색, 메인 일정 카드 배경, 아이콘. 로그 상자·다음주 미리보기는
# 테두리·글자만 은색이고 배경은 각 영역의 원래 배경 그대로.
OLYMPIC_UI_COLOR = "#C0C0C0"
OLYMPIC_UI_CARD_BG = "#1f2533"
OLYMPIC_UI_ICON = "🏅"
OLYMPIC_MEDAL_COLOR = {"금메달": "#FFD700", "은메달": "#C0C0C0", "동메달": "#CD7F32"}
OLYMPIC_MEDAL_ICON = {"금메달": "🥇", "은메달": "🥈", "동메달": "🥉"}
# 포메이션별 18명 구성(GK 2 별도). 약어: CB 센터백 / FB 풀백 / WB 윙백 / DM / CM / AM /
# WM 측면 MF / W 윙어 / ST. 백4 기본 DF6·MF6·FW4(4-2-4만 DF6·MF5·FW5), 백3·백5 DF7(CB4 WB3)·MF5·FW4.
# 20개 포메이션 모두 "주전 11 + 교체 7 = 이 표 합계"인지 olympics 모듈 로드(게임 시작) 때 자동 검사한다.
OLYMPIC_SQUAD_TABLE = {
    "4-4-2":     {"CB": 3, "FB": 3, "CM": 3, "WM": 2, "DM": 1, "ST": 3, "W": 1},
    "4-4-1-1":   {"CB": 3, "FB": 3, "CM": 3, "WM": 2, "AM": 1, "ST": 2, "W": 2},
    "4-3-3":     {"CB": 3, "FB": 3, "DM": 2, "CM": 3, "AM": 1, "ST": 2, "W": 2},
    "4-3-3-ATT": {"CB": 3, "FB": 3, "CM": 3, "AM": 2, "DM": 1, "ST": 2, "W": 2},
    "4-1-4-1":   {"CB": 3, "FB": 3, "DM": 1, "CM": 3, "WM": 2, "ST": 2, "W": 2},
    "4-2-3-1":   {"CB": 3, "FB": 3, "DM": 2, "CM": 2, "AM": 2, "ST": 2, "W": 2},
    "4-2-2-2":   {"CB": 3, "FB": 3, "DM": 2, "CM": 2, "AM": 2, "ST": 3, "W": 1},
    "4-3-1-2":   {"CB": 3, "FB": 3, "DM": 2, "CM": 3, "AM": 1, "ST": 3, "W": 1},
    "4-3-2-1":   {"CB": 3, "FB": 3, "DM": 1, "CM": 3, "AM": 2, "ST": 2, "W": 2},
    "4-1-2-1-2": {"CB": 3, "FB": 3, "DM": 1, "CM": 2, "WM": 2, "AM": 1, "ST": 3, "W": 1},
    "4-5-1":     {"CB": 3, "FB": 3, "DM": 1, "CM": 3, "WM": 2, "ST": 2, "W": 2},
    "4-2-4":     {"CB": 3, "FB": 3, "DM": 1, "CM": 3, "AM": 1, "ST": 3, "W": 2},
    "3-4-3":     {"CB": 4, "WB": 3, "DM": 1, "CM": 3, "AM": 1, "ST": 2, "W": 2},
    "3-4-2-1":   {"CB": 4, "WB": 3, "CM": 3, "AM": 2, "ST": 2, "W": 2},
    "3-4-1-2":   {"CB": 4, "WB": 3, "DM": 1, "CM": 3, "AM": 1, "ST": 3, "W": 1},
    "3-5-2":     {"CB": 4, "WB": 3, "DM": 2, "CM": 3, "ST": 3, "W": 1},
    "3-5-1-1":   {"CB": 4, "WB": 3, "DM": 1, "CM": 3, "AM": 1, "ST": 2, "W": 2},
    "5-3-2":     {"CB": 4, "WB": 3, "DM": 2, "CM": 3, "ST": 3, "W": 1},
    "5-4-1":     {"CB": 4, "WB": 3, "CM": 3, "WM": 2, "ST": 2, "W": 2},
    "5-2-3":     {"CB": 4, "WB": 3, "DM": 2, "CM": 3, "ST": 2, "W": 2},
}
# 표 합계 규칙(백4 DF6·MF6·FW4, 백3·백5 DF7·MF5·FW4)의 예외 — 여기 적힌 포메이션만 이 DF·MF·FW
# 합계로 검사한다(CB4·WB3 조건도 안 본다).
# [2026-11-24 신민용 확정] 3-3-2-2 중앙형: 선발 MF 5명이라 백3 규칙(MF5)대로면 MF 교체가 0명 → DF6·MF6·FW4.
OLYMPIC_SQUAD_RULE_EXCEPT = {}
if FORMATION_3322:
    OLYMPIC_SQUAD_TABLE["3-3-2-2"] = {"CB": 4, "WB": 2, "CM": 4, "AM": 2, "ST": 3, "W": 1}
    OLYMPIC_SQUAD_TABLE["3-3-2-2-WB"] = {"CB": 4, "WB": 3, "DM": 1, "CM": 2, "AM": 2, "ST": 3, "W": 1}
    OLYMPIC_SQUAD_RULE_EXCEPT["3-3-2-2"] = (6, 6, 4)
if FORMATION_4222W:
    # 백4 기본 규칙(DF6·MF6·FW4) 그대로. [신민용 확정] 더블 볼란치 교체 자원 확보 — DM3·CM1.
    OLYMPIC_SQUAD_TABLE["4-2-2-2-W"] = {"CB": 3, "FB": 3, "DM": 3, "CM": 1, "WM": 2, "ST": 3, "W": 1}

# ── [2026-10 신설 — U-23 올림픽 2단계] U-23 대표팀 감독 (competition/oly_manager.py) ──
# 성인 대표팀 감독(national_team_managers)과 별개 직책 — 재임은 oly_team_managers에 따로 남고,
# 감독 풀(managers)만 클럽·대표팀과 공유한다(한 감독은 한 자리만: managers.status='u23').
#   · 자리 수준 = 그 나라 대표팀 자리 수준 × 3부 배수(MANAGER_JOB_TIER_MULT[2]) — "3·4부 리그
#     감독과 비슷하거나 조금 위"(S급 나라 U-23 ≈ S급 리그 3부 ≈ 44, C급 나라 ≈ 28).
#   · 자국 감독 확률: S 70% · A 80% · B 90% · C 이하 100%(자국 무직 감독이 없으면 자국 신인을 만든다).
#   · 계약은 항상 다음 올림픽 해까지(2001~2003 부임 → 2004, 올림픽 해 연말 재계약 → 4년 뒤).
#   · 선임·경질·은퇴는 시즌 전환(연말)에만 — 올림픽 해에는 대회가 끝난 연말에만 일어난다.
#   · 올림픽 해 연말: 선수단(U-23) 예상 전력 대비 성과로 평가 → 재계약 또는 교체.
#   · 비올림픽 해: 직전 올림픽에서 목표에 못 미치고도 재계약한 감독만 성적 부진 경질 가능
#     (성인 대표팀 경질 압력 × 아래 배율 — 올림픽 다음 해 0.5, 그다음 0.25, 그다음 0.125).
#   · 승진(성인 대표팀·클럽): 올림픽 평가에서 전력 대비 초과 성과일 때만 후보가 될 확률이 생긴다.
#     목표를 그대로 채우면(우승 후보가 우승해도) 0.3%, 초과 성과 10단계당 +0.4%, 최대 2%.
#     후보가 되면 다음 2년 동안 클럽·성인 대표팀 시장의 후보 명단에 들어가고, 실제 선임은 그
#     시장의 기존 조건(자리 수준 상·하한, 국적 확률, 점수 경쟁)을 그대로 통과해야 하고, 지금 U-23 자리보다
#     OLY_MGR_PROMO_MIN_GAIN 이상 높은 자리만 본다(같은 급·아래 클럽으로 옮기는 건 승진이 아니다).
OLY_MGR_LEVEL_MULT = 0.42
OLY_MGR_DOMESTIC_PROB = {"S": 0.70, "A": 0.80, "B": 0.90}     # 표에 없는 등급(C~F) = 1.0
OLY_MGR_REP_MULT = 0.4                    # 올림픽 성적 → 명성 변화 = 성인 대표팀 식(월드컵 외 대회) × 이 값
OLY_MGR_OFFYEAR_SACK_MULT = (0.5, 0.25, 0.125)
OLY_MGR_PROMO_BASE = 0.003
OLY_MGR_PROMO_PER10 = 0.004
OLY_MGR_PROMO_MAX = 0.02
OLY_MGR_PROMO_YEARS = 2
OLY_MGR_PROMO_MIN_GAIN = 10.0             # 승진 = 지금 U-23 자리 수준보다 이만큼 이상 높은 자리(같은 급 이동은 승진 아님)
OLY_MGR_ROOKIE_AGE = (38, 56)
# [2026-12-18 신민용 확정 — U-23 감독 이동·중립 평가] 10시즌 기준선에서 211개국 중 126개국(60%)이 10년 동안 U-23 감독을
# 한 번도 안 바꿨다. 원인 ① 약팀("경쟁력 확보" 목표를 그대로 달성)·예선 불참국은 성적 정보가 없는데도 목표 달성(차이 0)으로
# 85% 재계약 ② 승진 후보 확률(0.3~2%)이 너무 작아 10년간 후보 0명 → 다른 자리로 갈 통로가 사실상 없음.
#   · 중립 평가(위 두 경우) 재계약 확률 = 아래 값. 실제 성적 평가가 있는 나라(본선국, "2차 예선 진출" 이상 목표를
#     가졌던 예선국)는 성인 대표팀과 같은 표(MANAGER_NAT_RENEW_BY_DIFF) 그대로 — 좋은 성적이면 8·12년 재임 가능.
#   · 재임이 아래 햇수 이상인 U-23 감독은 전원 클럽·성인 대표팀 시장 후보(실제 부임은 그 시장의 기존 조건 —
#     지금 자리보다 OLY_MGR_PROMO_MIN_GAIN 이상 높은 자리, 시장 점수, 국적, 수락 — 을 그대로 통과해야 한다).
#     올림픽 해에는 올림픽이 끝난 뒤에만 성인 대표팀 후보(대회 중 감독 공백 방지).
OLY_MGR_NEUTRAL_RENEW = 0.60
OLY_MGR_MARKET_MIN_TENURE = 2             # 자국 무직 감독이 없을 때 새로 만드는 U-23 감독 나이

# [2026-11-24 신설, 신민용 확정 — (나) 새 포메이션은 C2 full에서만] 1단계·(가) 검증(C2 off): 3-3-2-2·3-3-2-2-WB·4-2-2-2-W는
# 고를 때는 편성 가능해도(수정 A) C2 장부 보충이 없으면 한 시즌 뒤 선발 부족(d1)이 다시 생겼다(2시즌째 P2: 새 포메이션 팀
# 34.6~37.1% vs 기존 포메이션으로 바꾼 팀 15.4~16.0%). C2(공통 수요 장부)가 full이 아니면 위에서 넣은 새 포메이션 3개를
# 모든 표에서 빼고 두 스위치도 False로 둔다 — 결과는 FORMATION_3322 = FORMATION_4222W = False로 둔 판과 모듈 내용까지
# 같다(검증: 두 판의 constants 이름·값 전체 비교). C2 full이면 아무것도 하지 않는다(기존 설정 그대로).
# 주의: C2는 이 파일의 CLUB_LEDGER_MODE 값으로 켜야 한다 — 실행 중에 constants.CLUB_LEDGER_MODE만 바꾸면 이 판정은 이미
# 끝난 뒤라 새 포메이션이 다시 생기지 않는다. 새 포메이션을 다른 표에 추가할 때는 아래 목록에도 넣어야 한다.
# False면 이 블록은 아무것도 하지 않는다(C2와 관계없이 두 스위치대로).
FORMATION_NEW_REQUIRE_C2 = False
if FORMATION_NEW_REQUIRE_C2 and CLUB_LEDGER_MODE != "full":
    for _nf in ("3-3-2-2", "3-3-2-2-WB", "4-2-2-2-W"):
        for _tbl in (FORMATION_SLOTS, FORMATION_STYLE, FORMATION_BUILDUP, FORMATION_PRESS,
                     OLYMPIC_SQUAD_TABLE, OLYMPIC_SQUAD_RULE_EXCEPT):
            _tbl.pop(_nf, None)
    FORMATION_WORLDGEN_EXCLUDE = tuple(f for f in FORMATION_WORLDGEN_EXCLUDE
                                       if f not in ("3-3-2-2", "3-3-2-2-WB", "4-2-2-2-W"))
    FORMATION_3322 = False
    FORMATION_4222W = False
    del _nf, _tbl
# ── [2026-12-04 신설, 신민용 확정 ③ — 내 선수 가상 유스(U-15/U-18/U-21) 소속] ─────────────────────────────────────
# 리그 밖 가상 유스팀(virtual_youth, "모구단 U-18")에 내 선수가 들어가는 흐름. 자세한 규칙은 my_youth.py 머리 주석.
#   · 소속은 current_team_id와 분리한 별도 칸(my_player.vy_*). 연봉·이적료 0, AI 20자리와 별개(21번째).
#   · 단계: U-15(13~15) / U-18(16~18) / U-21(19~21, 산하팀 없는 구단만). U-15는 같은 유스팀 행 안의 단계(팀 신설 없음).
#   · 유스 오퍼 = 관심(T × 범위 × 노출 × 실력 배율 ÷ 그 나라 유스팀 수 — 2026-12-05 변경) → 자격(같은 나이 AI 하위 30%선)
#     → 연결(O-2 그대로, 단 15세 이하 국내 유스는 연결 단계 없음).
#   · 성인 오퍼는 FJ2 그대로 + 유스 노출(관심 단계에만). O-1/N15는 유스 선수에게 쓰지 않는다.
#   · 외부 성인팀으로 가면 마지막 유스 구단에 육성 보상금(재적 연수 × 연령계수 × 영입 팀 1군 연봉 하위 10%) 자동 지급.
MYV_ON = True
MYV_MIN_AGE = 13                 # 유스 입단 하한
MYV_DOMESTIC_ONLY_MAX_AGE = 15   # 이 나이 이하는 국내 유스만(유스 오퍼 일반 경로) — 직접 지원은 MYV_U15_FOREIGN_APPLY_MULT 조건부 해외 가능
MYV_END_AGE = 22                 # 이 나이가 되는 오프시즌에 유스 계약 종료
MYV_U15_MAX, MYV_U18_MAX = 15, 18
MYV_T = 1.675                    # [2026-12-05 2차 보정값] 유스 관심 목표 T — 관심 = T × 범위 × 노출 × 실력 배율 ÷ 그 나라 유스팀 수.
                                 #  보정(월드 1·2 정확 계산): 여유 기준(경계 45~65%·상위25% 0개 ≤5%·평균 ≤5.5) 통과 1.65~1.70의 가운데,
                                 #  원래 합격 기준 통과 구간은 1.35~1.95
MYV_STANDOUT_ANCHORS = ((0.30, 1.0), (0.50, 1.5), (0.75, 2.5), 4.0)   # 유스팀 안 내 위치(백분위, 배율) … 최고치 초과 배율
                                 # (2026-12-05 2차 설계 — 1차 ×1/2/4/6은 상위·경계 격차가 커서 불합격)
MYV_STANDOUT_SMALL_N = ((8, 2.5), (4, 1.5))   # 환산에 쓴 선수 수가 n 미만이면 배율 상한(8명 미만 = 상위 25% 배율, 4명 미만 = 중앙 배율)
MYV_EST_SD = ((15, 8.0), (18, 5.0), (21, 3.0))   # [2026-12-05 실험 — 추정 재능] 나이 상한별 구단 평가 오차 표준편차
MYV_GEN_OVR_A = 0.40            # [2026-12-06 확정] 일반 경로 배율 = 1 + a × (실력 배율 − 1) + (재능 배율 − 1) — 초과분 합(가중 평균 폐기)
MYV_GEN_MULT_CAP = 4.0          # [2026-12-06 확정] 일반 경로 결합 배율 상한(채택본 최대 관심 배율 ×4 유지)
MYV_LINE_RAMP_H = 2.0           # [2026-12-06 확정] 자격선 경계 폭 — 관심 × clip((OVR − 자격선 + h) ÷ 2h, 0, 1): −2 → 0, 자격선 → 0.5, +2 → 1
MYV_GAP_ANCHORS = ((5, 1.0), (15, 1.5), (25, 2.5), (35, 4.0))   # [실험] 추정 재능 − 그 팀 잠재력 중앙값 → 재능 배율
MYV_SCOUT_SD_MULT = {3: 0.5, 4: 0.5}   # [실험] 구단 등급별 스카우트 오차 배율(상위 구단 스카우트는 오차가 작다)
MYV_TALENT_ROUTE_THR = {1: 84, 2: 90, 3: 95, 4: 100}   # [실험] 재능 경로 구단 등급별 추정 재능 문턱
MYV_TALENT_ROUTE_K = 1.5          # [실험] 재능 경로 관심 = K × min(최대, (추정 − 문턱) ÷ 단위) ÷ 그 등급 유스팀 수
MYV_TALENT_ROUTE_STEP = 5.0
MYV_TALENT_ROUTE_WMAX = 4.0
MYV_TALENT_ROUTE_OVR_DELTA = ((15, 20.0), (18, 15.0), (21, 10.0))   # [실험] 재능 경로 현재 OVR 하한 = 그 팀 자격선 − 이 값(나이 상한별)
MYV_SLOPE_RANGE = (1.0, 8.0)     # 유스팀 나이 1살당 OVR 차이(환산 기울기) 범위
MYV_DIRECT_CONTACT_MAX_AGE = 15  # 이 나이 이하 국내 유스 오퍼는 에이전트 연결 단계 없음
MYV_EXPOSURE_E = 0.5             # [임시] 유스 노출 효과 e — 관심 ×(1+e), 성장 작업 뒤 보정
MYV_EXPOSURE_E_YOUTH = 0.05      # [2026-12-05 2차 보정값] 유스 오퍼(오퍼창·대기 중)의 노출 효과 — 성인 오퍼(FJ2)용 MYV_EXPOSURE_E와 분리.
                                 #  T 고정 뒤 여유 기준(상위25% 평균 ≤5.5·0개 ≤5%)을 한 칸 여유를 두고 통과하는 가장 큰 값(0.10까지 통과, 0.15 탈락)
MYV_SCOPE = {"domestic": 1.0, "same_continent": 0.3, "other": 0.1}   # 범위 계수(16세 이상만 해외)
# [2026-12-11 신설, 신민용 확정 — U-15 해외 직접 지원] 15세 이하(MYV_DOMESTIC_ONLY_MAX_AGE 이하)도 해외 유스에 직접 지원할 수
# 있다. 단 16세 이상 해외와 같은 문(해외 스카우트 구단·범위 계수) + 더 엄격한 실력 기준: 그 유스팀 동나이 분포에서
# 중앙(MYV_STANDOUT_ANCHORS 중앙 배율) 이하 0 → 상위 25%(상위 25% 배율) 1까지 완만하게(계단 없이), 그리고 이 배율을 곱한다
# (16세 이상 해외 확률 공식·상한을 적용한 값 × 실력 계수 × 이 배율 — 같은 조건 16세 공식의 50% 이하).
# 유스 오퍼(my_youth._gen)의 13~15세 해외 = 재능 경로만 규칙은 그대로.
MYV_U15_FOREIGN_APPLY_MULT = 0.5
# [2026-12-11 신설, 신민용 확정] 위 배율에 더해 모구단 리그 수준(리그 등급을 부수만큼 내린 값, SS = S)별 배율을 곱한다.
# 해외 스카우트 구단(SS·S 1~2부, A 1부)만 대상이라 실제로 쓰이는 값은 S(= S 1부)와 A(= S 2부·A 1부) 둘. 표에 없으면 1.0.
MYV_U15_FOREIGN_LEVEL_MULT = {"S": 0.5, "A": 1.0}
MYV_ELIG_PCT = 0.30              # 자격: 대상 단계 같은 나이 AI OVR 하위 30%선 이상
MYV_U15_GAIN_FALLBACK = {True: 3.3, False: 5.5}   # 15→16세 평균 상승폭(구단에 자료 없을 때) — 산하팀 있음/없음, 2000 월드 실측
MYV_DISPLAY_CAP = 8              # 유스 오퍼 표시 상한(성인 오퍼 16개와 별도 구역)
# [2026-12-06 신설, 신민용 리포트: "케레타로 U-18인데 모구단이 강등당했는데도 콜업이 안 온다"] 자기 구단 1군 콜업 제안 자격.
#   예전: 18~21세 + 그 구단 유스 최상위 단계(산하팀 없는 구단 U-21 / 있는 구단 U-18)만 — 산하팀 없는 구단의 U-18은 실력과 무관하게
#   콜업이 없었는데, 다른 구단 1군 유망주 오퍼(FJ2)는 16세부터 왔다(자기 구단만 막히는 역전).
#   지금: 단계 무관, 성인팀 입단 나이(MY_ADULT_JOIN_MIN_AGE 16세)부터 — 실력 판정(D: 모구단 상위 11명 평균 −5·포지션 그룹 순위·
#   정원·외국인)은 그대로. False면 예전과 100% 동일.
MYV_CALLUP_ANY_STAGE = True
MYV_CALLUP_MIN_AGE = 16
# [2026-12-06 신설, 신민용 확정: "26명 고정 리그도 자리를 하나 비우고 올라올 수 있게 — 이적시장 시작 때 내보낼 선수를 정하고
# 콜업, 1주차에 콜업하는 시스템이 문제"] 콜업 예약 — 연도 전환 AI 오프시즌(이적시장·정원 정리) 직전에 모구단이 콜업을 결정해
# 내 예약 입단 자리와 같은 장치로 1군 자리를 하나 비워 둔다(my_youth.reserve_callup 주석). 1주차 제안은 D 재판정 없이 뜨고,
# 안 고르면 4주차에 예약을 지우고 빈자리 마감 보충이 채운다. False면 예전(1주차 D 판정만)과 100% 동일.
MYV_CALLUP_RESERVE = True
# [2026-12-26 신설, 신민용 확정] 내가 외국인으로 입단·임대·복귀해 그 팀 쿼터를 넘길 때의 AI 맞교환 상대 고르기.
# 예전엔 "그 나라 국적 중 OVR 최고"를 데려와서 OVR 80 후보가 나가고 96 주전이 공짜로 들어왔다(상대 구단은 에이스를 잃음).
# 이제 같은 포지션 · OVR 차이 GAP 이내 · 역할 한 단계 이내인 선수만 고르고, 양 팀 주전이 바뀌는 교환은 하지 않는다.
# 맞는 선수가 없으면 기존 자국 등록. 내 선수 경로(only_tids) 전용 — AI끼리의 이적·시즌말 정리와 무관. 난수 없음.
# False면 예전과 100% 동일.
JOIN_SWAP_FIT_ON = True
JOIN_SWAP_OVR_GAP = 3            # 나가는 외국인과 들어오는 자국 선수의 OVR 차이 상한(위·아래 모두)
JOIN_SWAP_ROLE_STEP = 1          # 역할 차이 허용 단계(준주전 > 로테이션 > 대기 > 유망주·전력외)
# [2026-12-26 신설, 신민용 확정] 위 맞교환 상대가 없을 때 — 가장 약한 비주전 외국인부터 매각 → 임대를 시도하고, 받을 구단이
# 없거나 비주전 외국인이 없으면 자국 등록으로 마무리한다. 받을 구단 조건은 시즌말 정원 정리(_quota_sale_cleanup)와 같은 함수·
# 같은 기준(선수단 자리·외국인 자리·GK 인원·리그 수준·주전 최저선). 주전·핵심 외국인과 최소 인원 이하의 GK는 팔지 않는다.
# 내 선수 입단·임대·복귀 전용, 난수 없음. JOIN_SWAP_FIT_ON이 꺼져 있으면 쓰이지 않는다. False면 맞교환 → 자국 등록.
JOIN_SALE_ON = True
# [2026-12-26 신설, 신민용 확정 — 감독 계약 2단계] 소유 구단 감독의 조건부 계약(club/owner_conditions.py): 선임·재계약 때 리그·컵 조건을 걸고
# (OR 판정), 45주에 미달이면 45~52주 동안 위약금 없이 해지할 수 있다. 자동 경질은 없다. False면 계약 만료(1단계)까지만 있는 버전과 같다.
OWNER_CONTRACT_COND_ON = True
MYV_WAIT_WINDOWS = 1             # 이동 대기 상태 유지(오퍼 창 수) — 그동안 직전 유스 노출 유지
MYV_EARLY_MIN_SEASONS = 1        # 조기 진급: 지금 단계 최소 재적 시즌
MYV_COMP_AGE_COEF = ((15, 0.5),) # 육성 보상금 연령계수(그 나이 이하 0.5, 그 밖 1.0)
MYV_COMP_PCT = 0.10              # 연간 단위 = 영입 팀 1군 유효 연봉(>0) 하위 10%