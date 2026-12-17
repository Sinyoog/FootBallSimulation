# -*- coding: utf-8 -*-
"""
super_cup_engine.py — 대륙별 슈퍼컵 (2026-08 신설, 10순위)

[신민용 확정 설계]
대륙        대회명
아시아      AFC 그랜드 슈퍼컵
유럽        UEFA 슈퍼컵 플러스
아프리카    CAF 슈퍼컵 프리미어
남북미      APF 그랜드 슈퍼컵

연 1회, 대륙별 참가 4팀 = 그 대륙 그 해의:
  1) 챔피언스(대륙 최상위 클럽대항전) 우승팀
  2) 챔피언스 준우승팀
  3) 유로파급(2단계) 클럽대항전 우승팀
  4) 컨퍼런스급(3단계) 클럽대항전 우승팀

[2026-08 수정, 신민용 리포트: "4강에서 이긴 애들은 1/2위(결승)로, 진
애들은 3/4위전으로 가서 1234등이 다 정해져야 한다"] 처음엔 "총 3경기
(준결승2+결승, 3/4위전 없음)"로 설계했는데, 그러면 준결승에서 진 두
팀을 3위/4위로 구분할 방법이 없다(둘 다 그냥 "4강 탈락"으로 묶임).
1~4위를 전부 확정하려면 3/4위전이 있어야 하므로, CL/EL/ECL이 이미
쓰고 있는 competition_common.start_knockout/advance_round/
finish_tournament(SF 스테이지에서 진 두 팀을 자동으로 3/4위전에 배정)를
그대로 재사용한다 — 이 프레임워크가 "1~4위 전부 확정"을 이미 정확하게
검증된 방식으로 처리해준다. 총 경기 수는 4경기(준결승1/준결승2/
3·4위전/결승)로 CL 방식과 동일해졌다.

경기 스케줄: 한 주 안에서 Day1(준결승1+준결승2) → Day6(3·4위전+결승).
[신민용 원안(Day1/Day3/Day6)에서 준결승 두 경기를 같은 날(Day1)로
합쳤다 — start_knockout이 준결승 두 경기를 한 번에 만들기 때문에
day를 다르게 주려면 생성 직후 별도 UPDATE가 한 번 더 필요한데, 그정도
차이는 "한 주 안에 끝난다"는 원래 취지에 영향이 없어 단순화했다.]

[season_id 설계 결정 — 2026-09 재환원(2차), 신민용 확정]
한 번은 "전 시즌 우승팀이 다음 시즌 초반(프리시즌)에 붙는다"(실제 UEFA
슈퍼컵과 같은 타이밍)는 방향으로 바꿨었는데(아래 "중간 설계" 참고),
신민용이 실제 플레이 중 발견: "이 게임은 상반기(8~23주)에 챔스/유로파/
컨퍼런스가 다 끝나고 하반기(SECOND_HALF_START)가 시작하는 구조인데,
그럼 그 상반기 결과를 가지고 하반기에 그 팀들이 슈퍼컵 하는 게 맞지
않나?"는 지적으로 원래(최초) 설계로 다시 되돌렸다. 즉:
  - "year년 슈퍼컵"은 그 해(year) 자신의 챔스 우승/준우승 + 유로파
    우승 + 컨퍼런스 우승 4팀을 쓰고, 그 해 하반기가 시작하는
    SC_START_WEEK(=constants.SECOND_HALF_START)에 연다 — 셋 다
    CL/EL/ECL_END_WEEK(23주)에 끝나므로 SECOND_HALF_START(현재 29주)
    시점엔 항상 그 해 우승팀이 확정돼 있다.
  - 이러면 "전년도 우승팀 team_id가 승강/재편으로 사라질 수 있다"는
    팀 존속성 문제 자체가 사라지고(그 해 안에서 다 끝남), "게임 시작
    연도라 전년도 데이터가 없다"는 부트스트랩 문제도 마찬가지로
    사라진다(그 해 자신의 대회 결과만 쓰므로 1번째 시즌도 예외 없음).
    그래서 "전년도 데이터 없을 때 대륙 OVR 상위 4팀으로 대신한다"던
    부트스트랩 폴백은 더 이상 필요 없어 완전히 삭제했다(부트스트랩이
    "유럽은 한 나라가 OVR 상위를 여럿 차지하기 쉽다"는 성질과 맞물려
    슈퍼컵에 같은 나라 팀끼리 붙는 부작용을 냈던 것도 자연히 해소).

[중간 설계, 참고용 — 위 재환원으로 대체됨]
"전 시즌 우승팀 + 다음 시즌 초반" 방식이었다. year년 슈퍼컵이
(year-1)년 챔스/유로파/컨퍼런스 우승팀을 쓰고 프리시즌(SC_START_WEEK=2)
에 열렸다 — 전년도 데이터가 없으면(주로 게임 시작 연도) 그 대륙 팀
OVR 상위 4팀을 대신 시드로 쓰는 부트스트랩(_bootstrap_top_ovr_seeds)이
있었다.

[최초 설계 근거, 참고용]
같은 해 안에서 다 끝나는 방식을 골랐던 원래 이유: (1) 팀이 다음
시즌에도 여전히 존재/식별 가능해야 한다는 보장이 없었고, (2) 게임
시작 연도 부트스트랩 문제 자체가 없어지며, (3) 별도 season_id 없이
기존 'year' 컬럼을 그대로 재사용할 수 있어서였다 — 이번 재환원으로
그대로 다시 유효해졌다.

[내가 경기를 안 뛰어도 기록이 남아야 한다] sim_ai_match/finish_tournament/
record_my_exit는 CL/EL/ECL과 완전히 같은 공용 함수라, 내 팀이 참가하지
않는 슈퍼컵도 다른 대회들과 동일하게 매 시즌 자동으로 끝까지 진행되고
sc_tournaments/sc_history/trophy_log에 그대로 기록이 남는다 — 이건
"AI끼리 진행되는 대회는 자동 시뮬"이라는 이 게임의 기존 원칙을 그대로
따른 것뿐, 슈퍼컵만 특별히 다르게 동작하지 않는다.

[구현 범위] club_world_cup_engine.py와 동일한 전례를 따른다 — 내 팀이
슈퍼컵에 진출해도 지금은 인터랙티브 뷰어 연동 없이 AI전과 동일하게
OVR 기반으로 자동 시뮬레이션된다(로그/보상/momentum/개인기록 집계는
정상 반영). 실제 조작 가능한 경기로 만들려면 match_flow.py 쪽 작업이
별도로 필요하다.
"""
from database import get_conn
from constants import week_to_day, day_to_week, SECOND_HALF_START
from competition.competition_common import (
    CompetitionConfig, entry, sim_ai_match, winner_of,
    start_knockout, advance_round, finish_tournament,
    get_tournament, clear_entry_cache, league_day_map, pick_free_day,
    bump_match_day_generation,
    club_cup_day_assign_enabled, club_busy_days, CLUB_DAY_ASSIGN_LOG,
)
from competition.champions_engine import CHAMPIONS_CFG
from competition.europa_engine import EUROPA_CFG
from competition.conference_engine import CONFERENCE_CFG

SUPER_CUP_NAME = {
    "아시아": "AFC 그랜드 슈퍼컵",
    "유럽": "UEFA 슈퍼컵 플러스",
    "아프리카": "CAF 슈퍼컵 프리미어",
    "남미": "코메볼 그랜드 슈퍼컵",
    "북미": "콩카카프 그랜드 슈퍼컵",
}

# [2026-09 재환원(2차), 신민용 확정: "상반기에 챔스/유로파 다 끝나고
# 하반기 시작할 때 슈퍼컵이 열리니까, 그 상반기 결과로 하반기에 슈퍼컵
# 하는 게 맞다"] "전년도 우승팀 + 다음 시즌 프리시즌"(SC_START_WEEK=2)
# 이었던 중간 설계를 되돌려, 다시 "그 해 자신의 챔스/유로파/컨퍼런스
# 결과 + 하반기 시작"으로 돌아왔다. 하드코딩된 주차 대신
# constants.SECOND_HALF_START를 그대로 쓴다 — 이러면 나중에 그 상수가
# 다시 조정돼도(휴식기 길이 변경 등) 여기를 따로 안 고쳐도 자동으로
# 맞는 주차를 따라간다. CL/EL/ECL은 대륙 불문 전부 CL_END_WEEK=
# EL_END_WEEK=ECL_END_WEEK=23주차에 끝나므로, SECOND_HALF_START(현재
# 29주차)엔 항상 그 해 우승팀이 이미 확정돼 있다(첫 시즌도 예외 없음
# — "전년도 데이터가 없다"는 부트스트랩 문제 자체가 안 생긴다).
SC_START_WEEK = SECOND_HALF_START
SC_STAGE_KO = {"SF": "4강", "F": "결승", "TP": "3/4위전"}
# [2026-08 수정, 11순위] "준결승"/"3·4위전" 대신 champions_engine.STAGE_KO와
# 완전히 같은 표기("4강"/"3/4위전")로 맞췄다 — schedule_window.py의
# 대진표(BracketWidget) 정렬용 stage_order 딕셔너리가 정확히 이 문자열

# ("4강","결승","3/4위전")을 키로 쓰기 때문에, 다르게 쓰면 슈퍼컵 대진표만
# 정렬이 깨진다.
# [버그수정] competition_common.start_knockout이 first_stage="SF"일 때도
# 폴백 기본값 표현식 round_weeks["R16"]을 항상 먼저 평가한다(dict.get의
# 두 번째 인자는 호출 전에 무조건 계산되는 파이썬 특성) — SF 하나만
# 있으면 존재하지도 않는 "R16" 키를 찾다가 KeyError가 난다. 실제로 안
# 쓰더라도 KeyError 방지용으로 R32/R16/QF까지 전부 채워둔다.
SC_ROUND_WEEKS = {"R32": SC_START_WEEK, "R16": SC_START_WEEK, "QF": SC_START_WEEK,
                   "SF": SC_START_WEEK, "F": SC_START_WEEK, "TP": SC_START_WEEK}

SC_CFG = CompetitionConfig(
    match_table="sc_matches",
    entry_table="sc_entries",
    tournament_table="sc_tournaments",
    history_table="sc_history",
    competition_name_by_continent=SUPER_CUP_NAME,
    award_prefix="슈퍼컵",
    momentum_type="super_cup_champion",
    stage_ko=SC_STAGE_KO,
    round_weeks=SC_ROUND_WEEKS,
    league_weeks=(SC_START_WEEK, SC_START_WEEK),
    end_week=SC_START_WEEK,
    stage_order=["SF", "F"],
    # [2026-08 신설, 옐로카드 시스템] 슈퍼컵은 카드 누적 그룹상 유럽대항전
    # (챔스/유로파/컨퍼런스)과 별개다 — 지금까지는 competition_common.
    # simulate_my_match의 기본값(cl_suspension)을 그대로 물려받아 셋과
    # 같은 카운터를 썼는데(버그), 이제 전용 필드로 분리한다.
    suspension_field="super_cup_suspension",
    # [2026-09 신설, 신민용 확정: "대륙 슈퍼컵은 4강부터 원정 vs 원정"]
    # 슈퍼컵은 애초에 4강(SF)에서 시작하는 작은 토너먼트라 "4강부터"가
    # 곧 "이 대회 전 경기"다 — SF/F/TP 전부 중립.
    neutral_stages=("SF", "F", "TP"),
)

_CONTINENTS = ("유럽", "아시아", "아프리카", "남미", "북미")
_SF_DAY = week_to_day(SC_START_WEEK)          # Day1 — 준결승 2경기
_FINAL_DAY = _SF_DAY + 5                       # Day6 — 3·4위전 + 결승

# [2026-12-13 신설, 신민용 확정: "대륙 슈퍼컵 유로파랑 챔스 우승 2팀만 1대1 단판으로"] 대륙 슈퍼컵을 4팀(4강·결승·
# 3/4위전)에서 **챔스 우승팀 vs 유로파 우승팀 단판 1경기(결승, 중립)**로 바꾼다. 이유: 4팀 형식은 29주(197~203일)
# 한 주 안에 준결승 → 2일 뒤 결승/3·4위전을 넣어야 해서, 리그 경기가 주 중간에 있는 팀은 규칙(경기 간격 2일)상
# 어떤 날짜로도 풀 수 없는 경우가 시즌마다 생겼다(10시즌 × 2시드 실측: 이틀 연속 91건, 해결 불가 50팀).
# 단판 1경기는 7개 후보일 중 두 팀 모두 2일 간격인 날 하나만 있으면 되고, 없으면 리그 경기 하나를 ±1~3일 옮긴다
# (competition_common._league_shift_for — 같은 안전 규칙). 같은 실측 일정으로 정적 판정: 100경기 중 73경기는 바로,
# 27경기는 리그 1경기 이동으로 가능, 불가 0.
# 날짜는 대회를 만들 때(챔스·유로파가 끝난 23주 무렵) 정하지 않고, 29주 컵·대륙대항전 날짜가 정해지는 배치
# (competition_common.assign_pending_club_cup_days — 28주 시작) 바로 뒤에 정한다(assign_pending_sc_days). 일찍
# 정하면서 리그를 옮기면 아직 날짜가 없는 다른 컵 경기의 여지를 줄여 다른 팀에 새 충돌이 생긴다(5번 작업 때
# 준결승 이동을 막은 것과 같은 이유). False면 예전 4팀 형식 그대로. 이미 만들어진 예전 4팀 대회는 끝까지 예전대로 진행된다.
SC_ONE_MATCH = True
_SC_ONE_OFFSETS = (5, 6, 4, 3, 2, 1, 0)        # 1순위 = 예전 결승 기본일(offset 5), 그다음 늦은 쪽 → 이른 쪽


def _pick_sc_days(team_ids, year, conn=None):
    """[2026-08 버그수정, 신민용 리포트: "슈퍼컵이 경기가 진행됐다고는
    뜨는데 일정엔 안 보인다 — 리그랑 겹치면서 그러는 것 같다"] 원래
    SF/결승 요일(_SF_DAY=그 주 1일차="일요일", _FINAL_DAY=+5일="금요일")은
    고정값이라 국내리그와 실제로 같은 날 겹칠 수 있었다 — 특히 SF 요일
    (일요일)은 game_engine._week_intl_cl_day(챔스/유로파/컨퍼런스/국내컵이
    쓰는 국내리그 안 겹치는 요일 자동선택, 화→금→수→목→월→토→일 순으로
    시도)가 정확히 "다른 요일이 전부 겹쳐야만 겨우 고르는 최후순위"로
    다루는 요일이다 — 그만큼 국내리그가 자주 놓이는 요일이라는 뜻인데,
    슈퍼컵 SF는 하필 그 요일에 못박혀 있었다. 같은 팀이 같은 날 국내리그
    경기와 슈퍼컵 경기를 동시에 갖는 데이터 자체가 잘못이므로(화면
    표시뿐 아니라 실제로도 한 팀이 하루에 두 경기를 뛰는 셈), _week_
    intl_cl_day와 같은 원리(주변 주차 국내 경기일과 하루 이내로는 안
    겹치게)로 "SF/결승 요일 조합" 후보 중 국내 경기와 안 겹치는 조합을
    고른다. 후보는 (기존 기본값인 일+금) 다음으로 (월+토) 단 두 개뿐이다
    — 결승이 SF보다 5일 뒤여야 한다는 설계(한 주 안에서 Day1→Day6)를
    지키면서 그 주(week_start~+6) 안에 들어가려면 SF는 0 또는 1 오프셋
    (그래야 SF+5가 6을 넘지 않음)만 가능하기 때문이다. 둘 다 겹치면
    (극히 드문 경우) 기존 기본값을 그대로 쓴다 — 이전과 다를 바 없는
    상황이니 나빠지진 않는다. 내 팀이 이 대회에 참가하지 않으면(my_tid=0,
    AI끼리만 진행되는 나머지 3개 대륙) 국내 일정을 조회할 필요가 아예
    없어 기본값을 그대로 쓴다 — AI 팀끼리는 겹쳐도 화면에 보이는 문제가
    없고, 매번 이 조회를 하면 성능만 낭비된다."""
    # [2026-09 버그수정, 신민용 확정: "컵 대회랑 리그 일정은 절대 겹치면
    # 안돼"] 예전엔 my_tid(내 팀) 하나만 기준으로 봤고, 내 팀이 이 대회에
    # 없으면 조회 자체를 건너뛰어 AI 대회는 항상 기본 요일에 고정됐다 —
    # 위 docstring이 "같은 팀이 같은 날 두 경기를 갖는 데이터 자체가
    # 잘못"이라고 적어둔 그 문제가 AI 팀에는 그대로 남아 있었다.
    # 이제 참가 팀 전원을 기준으로 본다. 판정 규칙(하루 이내 회피)과
    # 후보 조합((0,5)/(1,6)), 폴백(둘 다 겹치면 기본값)은 그대로다.
    #
    # [결정성] 이 함수는 SF 생성 때와 결승 요일 재계산 때 두 번 불리는데,
    # 두 호출에 같은 team_ids(그 대회 sc_entries 전원)를 넘겨야 같은 날이
    # 다시 나온다 — 호출부가 그렇게 맞춰서 넘긴다.
    # [2026-09 버그수정, 신민용 리포트 20번 실측] 후보 조합 2개가 둘 다
    # 걸리면 예전엔 기본값(_SF_DAY, _FINAL_DAY)으로 폴백했는데, 그 기본값이
    # 애초에 "국내리그가 가장 자주 놓이는 요일"이라 폴백이 곧 충돌이었다 —
    # 실측(3시즌 헤드리스): 대륙슈퍼컵 48경기 중 8건이 리그와 하루 이내로
    # 붙고 그중 4건이 **같은 날**이었다. 이제 두 조합 중 "리그 경기와 가장
    # 멀리 떨어진 쪽"을 고른다(competition_common.pick_free_day와 동일한
    # 원칙). 조건을 만족하는 조합이 있으면 기존과 100% 동일하게 동작한다.
    from constants import MIN_MATCH_DAY_GAP
    _c = conn or get_conn()
    day_map = league_day_map(_c, year, SC_START_WEEK, team_ids)
    busy = set()
    for _t in team_ids:
        busy |= day_map.get(_t, set())

    def _dist(cand):
        return min((abs(cand - dd) for dd in busy), default=99)

    week_start = _SF_DAY
    _best, _best_pair = -1, None
    for sf_off, f_off in ((0, 5), (1, 6)):
        sf_cand, f_cand = week_start + sf_off, week_start + f_off
        score = min(_dist(sf_cand), _dist(f_cand))
        if score >= MIN_MATCH_DAY_GAP:
            return sf_cand, f_cand
        if score > _best:
            _best, _best_pair = score, (sf_cand, f_cand)
    # 둘 다 gap을 못 맞추면 최소한 '같은 날'이 아닌 조합을 고른다.
    if _best_pair is not None and _best >= 1:
        return _best_pair
    return _SF_DAY, _FINAL_DAY

# [2026-08 최적화, club_world_cup_engine.py와 동일한 이유] 이 주차 이하로
# 처리할 슈퍼컵 대회가 하나도 없는 날엔 DB 조회 없이 바로 빠지는 캐시.
_sc_has_active_cache = None


def _invalidate_sc_active_cache():
    global _sc_has_active_cache
    _sc_has_active_cache = None


# ─────────────────────────────────────────────
# 참가팀 확정 (챔스/유로파/컨퍼런스 3개 대회가 전부 끝난 뒤)
# ─────────────────────────────────────────────

def _finalist_pair(match_table, tournament_id):
    """그 대회 결승(F) 매치에서 (우승팀, 준우승팀) team_id를 뽑는다.
    결승이 아직 없거나 안 끝났으면 (None, None)."""
    conn = get_conn()
    m = conn.execute(
        f"""SELECT * FROM {match_table} WHERE tournament_id=? AND stage='F'
           AND home_score>=0 ORDER BY id DESC LIMIT 1""", (tournament_id,)).fetchone()
    conn.close()
    if not m:
        return None, None
    m = dict(m)
    winner = winner_of(m)
    runner_up = m["away_team_id"] if winner == m["home_team_id"] else m["home_team_id"]
    return winner, runner_up


def _set_match_days(tid, stage, day):
    """start_knockout/advance_round는 week만 채우고 day는 안 채운다
    (기본 0) — 이 대회는 day 기반 스케줄(Day1/Day6)을 쓰므로, 생성
    직후 그 스테이지의 매치들에 day를 일괄로 채워 넣는다."""
    conn = get_conn()
    conn.execute("UPDATE sc_matches SET day=? WHERE tournament_id=? AND stage=?",
                 (day, tid, stage))
    conn.commit()
    conn.close()


# ── [2026-09 신설] 경기별 날짜 배정 ────────────────────────────
# [신민용 리포트 20번] "7/20에 리그 경기가 있고 7/21에 슈퍼컵 결승이 잡힌다"
# — 실측으로 정확히 재현됐다(201일=7/20 리그 → 202일=7/21 대륙슈퍼컵, 2002
# 시즌 5개 팀). _pick_sc_days는 (a) 후보 조합이 (0,5)/(1,6) 둘뿐이고 (b)
# 참가 4팀의 리그 경기일을 **합집합**으로 봐서, 네 팀 중 누구라도 그 요일에
# 리그가 있으면 그 조합이 막힌다. 실측(2002년 4개 대륙): 4팀 합집합 기준으로
# 조합을 6개까지 늘려봐도 유럽은 gap 1조차 가능한 조합이 하나도 없었다.
#
# 그런데 준결승 2경기는 서로 다른 팀끼리 하는 경기다 — 같은 날일 이유가
# 전혀 없다. 경기마다 **그 경기 두 팀만** 기준으로 날짜를 고르면 실측상
# 모든 경기가 최소 gap 1, 대부분 gap 2 이상을 확보할 수 있다(2002년
# 유럽 SF1 offset0 거리4 / SF2 offset0 거리5 등).
# 그래서 스테이지 일괄 배정을 경기별 배정으로 바꾼다:
#   준결승 : 주 앞쪽(offset 0~2)에서 그 경기 두 팀 기준 최선의 날
#   결승/3·4위전 : 두 준결승 중 늦은 날로부터 _SC_SF_TO_FINAL_MIN일 이후
#     범위에서, 그 경기 두 팀 기준 최선의 날(기존 기본값 offset 5를 1순위로
#     둬서 안 겹치는 경우엔 지금까지와 같은 날이 그대로 선택된다)
# 폴백도 pick_free_day와 같은 원칙 — gap을 못 맞추면 '가장 먼 날'을 쓴다
# (같은 날 2경기는 구조적으로 사라진다).
from constants import MIN_MATCH_DAY_GAP as _SC_MIN_GAP

_SC_SF_TO_FINAL_MIN = _SC_MIN_GAP   # 준결승 → 결승 최소 간격
# [2026-09 재조정, 신민용 리포트 20번: "7/16 슈퍼컵 → 7/20 리그 → 7/21 슈퍼컵
# 결승. 7/18일에 슈퍼컵 결승을 해도 되는 거고 7/19 휴식한 후 20일에 리그를
# 하니"] 이 값이 3이었는데, 그게 곧 문제였다 — 준결승이 그 주 첫날(197일=
# 7/16)에 열리면 결승 후보가 200일(7/19) 이후로만 제한돼서, 실측상 휴식일이
# 확보되는 199~201일(offset 2~4) 후보가 통째로 잘려나갔다. 실측(2002시즌
# 아프리카): 결승의 요일별 확보 거리가 [0,0,1,2,2,1,0]인데 offset 3·4(200·
# 201일)가 유일하게 거리 2를 주는 날인데도 _min_off=5에 걸려 202일(거리 1,
# =리그 다음날)로 떨어졌다. 신민용님이 직접 짚어주신 대로 "준결승 다음
# 이틀 뒤 결승"도 휴식일이 하루 확보되므로 문제가 없다 — 그래서 최소
# 간격을 게임 공통 휴식 기준(MIN_MATCH_DAY_GAP=2)과 같게 맞춘다.


def _sc_busy(conn, year, team_ids, only_fixed=False):
    """[2026-10 3단계 점검] 슈퍼컵 경기일을 고를 때 피할 날. 클럽 컵 날짜 확정
    (constants.CLUB_CUP_DAY_ASSIGN_ENABLED)이 켜져 있으면 리그뿐 아니라 이미 날짜가
    정해진 모든 클럽 경기(국내컵·3·4부컵·대륙대항전·국내 슈퍼컵 등)를 본다 — 꺼져
    있으면 예전 그대로 리그만 본다. 슈퍼컵 자기 경기(sc_matches)는 빼고 본다
    (준결승→결승 간격은 _final_offsets가 따로 보장)."""
    if club_cup_day_assign_enabled():
        day_map = club_busy_days(conn, year, SC_START_WEEK, team_ids, only_fixed=only_fixed,
                                 exclude=("sc_matches",))
    else:
        day_map = league_day_map(conn, year, SC_START_WEEK, team_ids)
    busy = set()
    for t in team_ids:
        if t:
            busy.update(day_map.get(t, ()))
    return busy


def _sc_log_if_short(conn, year, home, away, day, offsets):
    """[2026-10 3단계 점검] 정해진 슈퍼컵 경기일이 양 팀 다른 클럽 경기와 2일 미만이면
    competition_common.CLUB_DAY_ASSIGN_LOG에 실패로 남긴다(조용히 붙지 않게).
    사유: 하한 = 후보 요일 전부가 고정 일정(리그·국내 슈퍼컵·승강PO·클럽월드컵)만으로도
    막힘 / 먼저정한컵 = 이미 날짜가 정해진 컵·대륙대항전 경기 때문에 막힘."""
    if not club_cup_day_assign_enabled():
        return
    from constants import MIN_MATCH_DAY_GAP
    busy = _sc_busy(conn, year, (home, away))
    dist = min((abs(day - d) for d in busy), default=99)
    if dist >= MIN_MATCH_DAY_GAP:
        return
    fixed = _sc_busy(conn, year, (home, away), only_fixed=True)
    lb = all(min((abs(_SF_DAY + o - d) for d in fixed), default=99) < MIN_MATCH_DAY_GAP for o in offsets)
    CLUB_DAY_ASSIGN_LOG.append(dict(comp="대륙슈퍼컵", year=year, week=SC_START_WEEK, day=day,
                                    home=home, away=away, dist=dist,
                                    reason="하한" if lb else "먼저정한컵"))


def _pick_one_sc_day(conn, year, team_ids, offsets, allow_shift=False):
    """그 경기 두 팀만 기준으로 offsets 순서대로 날짜를 고른다.
    [2026-12-13 카라바오컵 최종 설계 5번] allow_shift=True(실제 배정할 때만)이고 2일 간격 날이 없으면, 실패로 두기 전에
    competition_common._league_shift_for(리그 경기 날짜 ±1~3일 조정 — 같은 안전 규칙)로 그 날을 막는 리그 경기 하나를
    옮겨 본다. 화면용 예약일 조회(_my_reserved_next_day)는 DB를 바꾸지 않도록 allow_shift=False 그대로."""
    from constants import MIN_MATCH_DAY_GAP
    busy = _sc_busy(conn, year, team_ids)
    best, best_day = -1, None
    for off in offsets:
        cand = _SF_DAY + off
        dist = min((abs(cand - d) for d in busy), default=99)
        if dist >= MIN_MATCH_DAY_GAP:
            return cand
        if dist > best:
            best, best_day = dist, cand
    if allow_shift:
        from competition import competition_common as _CC
        if _CC.LEAGUE_DAY_SHIFT_ENABLED:
            try:
                from game_engine import get_state as _gs
                _cur = (_gs() or {}).get("current_day") or 0
            except Exception:
                _cur = 0
            _bm = club_busy_days(conn, year, SC_START_WEEK, team_ids, exclude=("sc_matches",))
            _busy = {t: set(_bm.get(t, ())) for t in team_ids if t}
            _sh = _CC._league_shift_for(conn, year, SC_START_WEEK, team_ids[0], team_ids[1] if len(team_ids) > 1 else None,
                                        _busy, [_SF_DAY + off for off in offsets], _cur)
            if _sh is not None:
                return _sh[0]
    return best_day if best_day is not None else _SF_DAY + offsets[0]


def _assign_sc_sf_days(tid, year):
    """준결승 2경기의 날짜를 경기별로 배정."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, home_team_id, away_team_id FROM sc_matches "
        "WHERE tournament_id=? AND stage='SF'", (tid,)).fetchall()
    for r in rows:
        day = _pick_one_sc_day(conn, year, (r["home_team_id"], r["away_team_id"]),
                               (0, 1, 2), allow_shift=False)
        _sc_log_if_short(conn, year, r["home_team_id"], r["away_team_id"], day, (0, 1, 2))
        conn.execute("UPDATE sc_matches SET day=? WHERE id=?", (day, r["id"]))
    conn.commit()
    conn.close()


def _final_offsets(conn, tid):
    """결승·3·4위전 후보 offset(준결승 이후 최소 간격 보장) — _assign_sc_final_days와
    _my_reserved_next_day가 같은 후보를 쓰도록 한 곳에 둔다."""
    sf_max = conn.execute(
        "SELECT MAX(day) FROM sc_matches WHERE tournament_id=? AND stage='SF'",
        (tid,)).fetchone()[0] or _SF_DAY
    _min_off = max(_SC_SF_TO_FINAL_MIN, (sf_max - _SF_DAY) + _SC_SF_TO_FINAL_MIN)
    # 기존 기본값(offset 5 = _FINAL_DAY)을 1순위로 두고, 그다음 늦은 쪽 →
    # 이른 쪽. offset 2까지 열어야 "준결승 197 + 결승 199(7/18)" 같은
    # 조합이 후보에 들어온다(위 _SC_SF_TO_FINAL_MIN 주석 참고).
    return [o for o in (5, 6, 4, 3, 2) if o >= _min_off] or [6]


def _my_reserved_next_day(conn, tid, year, my_tid):
    """[2026-10 버그수정, 신민용 리포트: "슈퍼컵 결승 일정이 표시가 안 되어 있다가 4강이 끝나면 갑자기
    생긴다 — 월드컵 8강(미정)처럼 미리 일정표에 있어야 하고, 리그 경기·리그 경기 다음 휴식과 겹치면
    안 된다"] 내 팀의 다음 경기(결승 또는 3·4위전 — 준결승 결과에 따라 둘 중 하나)를 대회가 만들어질
    때부터 고정해 둔 날. 상대가 아직 정해지지 않았으므로 내 팀의 리그 일정만 기준으로 고른다(리그
    경기일과 MIN_MATCH_DAY_GAP 이상 = 같은 날도, 리그 다음날 휴식도 아님). 리그 일정과 준결승 날짜는
    대회 중에 바뀌지 않으므로 몇 번을 다시 불러도 같은 날이 나온다 — 미리 보여준 "(미정)" 날짜와 실제
    결승/3·4위전 날짜가 항상 같다."""
    return _pick_one_sc_day(conn, year, (my_tid,), _final_offsets(conn, tid))


def _assign_sc_final_days(tid, year):
    """결승·3·4위전 날짜를 경기별로 배정(준결승 이후 최소 간격 보장).
    [2026-10] 내 팀이 낀 경기는 _my_reserved_next_day(대회 시작부터 "(미정)"으로 보여준 날)를 그대로 쓴다."""
    conn = get_conn()
    offsets = _final_offsets(conn, tid)
    _t = conn.execute("SELECT my_in, my_team_id FROM sc_tournaments WHERE id=?", (tid,)).fetchone()
    my_tid = (_t["my_team_id"] or 0) if (_t and _t["my_in"]) else 0
    reserved = _my_reserved_next_day(conn, tid, year, my_tid) if my_tid else None
    for stage in ("F", "TP"):
        for r in conn.execute(
                "SELECT id, home_team_id, away_team_id FROM sc_matches "
                "WHERE tournament_id=? AND stage=?", (tid, stage)).fetchall():
            if reserved is not None and my_tid in (r["home_team_id"], r["away_team_id"]):
                day = reserved
            else:
                day = _pick_one_sc_day(conn, year, (r["home_team_id"], r["away_team_id"]),
                                       offsets, allow_shift=True)
            _sc_log_if_short(conn, year, r["home_team_id"], r["away_team_id"], day, offsets)
            conn.execute("UPDATE sc_matches SET day=? WHERE id=?", (day, r["id"]))
    conn.commit()
    conn.close()


def _season_finalists(year, continent):
    """그 해(year) 그 대륙 챔스/유로파/컨퍼런스가 전부 status='done'이면
    4팀 시드(dict 리스트, team_id/role/team_name/flag/country/grade/ovr)를
    반환 — 셋 중 하나라도 없거나 안 끝났거나, 우승/준우승팀을 특정할
    수 없거나(예: 결승이 비정상 종료), 팀이 겹치면(정상적으론 안 겹치지만
    승강/재편으로 team_id가 꼬인 극단적 예외) None을 반환해 호출부(
    _build_super_cup)가 그 해 그 대륙 슈퍼컵 생성을 조용히 건너뛰게 한다
    (다음 날 다시 확인 — CL/EL/ECL이 전부 CL_END_WEEK=23주차에 끝나고
    슈퍼컵은 SC_START_WEEK=SECOND_HALF_START(29주차)에 열리므로, 정상
    적인 경우 이 시점엔 이미 셋 다 끝나 있다)."""
    cl_t = get_tournament(CHAMPIONS_CFG, year, continent)
    el_t = get_tournament(EUROPA_CFG, year, continent)
    # [2026-10 버그수정, 신민용 리포트: "남미 슈퍼컵이 없다"] 남미는 컨퍼런스리그를 아예 열지
    # 않는다(continental_qualification.CONFERENCE_TEAM_CAP 남미 0 — 실제 CONMEBOL처럼 대회 2개).
    # 그런데 여기서 컨퍼런스 우승팀을 필수로 요구해서 남미 슈퍼컵이 매년 조용히 건너뛰어졌다.
    # 컨퍼런스를 열지 않는 대륙은 네 번째 팀을 유로파 준우승팀으로 한다(신민용 확정 — 챔스 1·2위
    # + 유로파 1·2위, 4팀 대회 형식 그대로).
    if SC_ONE_MATCH:
        return _season_two_champions(year, continent)
    from competition.continental_qualification import CONFERENCE_TEAM_CAP
    no_conference = CONFERENCE_TEAM_CAP.get(continent, 1) <= 0
    ecl_t = None if no_conference else get_tournament(CONFERENCE_CFG, year, continent)
    if not (cl_t and el_t and (ecl_t or no_conference)):
        return None
    if not (cl_t["status"] == "done" and el_t["status"] == "done"
            and (no_conference or ecl_t["status"] == "done")):
        return None

    cl_champion, cl_runner_up = _finalist_pair("cl_matches", cl_t["id"])
    el_champion = el_t["winner_team_id"] or None
    if no_conference:
        # 결승 상대 = 유로파 우승팀이 아닌 쪽(결승이 두 경기여도 우승팀 기준으로 고른다).
        _f_win, _f_run = _finalist_pair("el_matches", el_t["id"])
        fourth = ({_f_win, _f_run} - {el_champion, None}).pop() if el_champion in (_f_win, _f_run) else None
        fourth_row = (fourth, "el_runner_up", EUROPA_CFG, el_t["id"])
    else:
        fourth = ecl_t["winner_team_id"] or None
        fourth_row = (fourth, "ecl_champion", CONFERENCE_CFG, ecl_t["id"])
    if not (cl_champion and cl_runner_up and el_champion and fourth):
        return None

    raw = [
        (cl_champion, "cl_champion", CHAMPIONS_CFG, cl_t["id"]),
        (cl_runner_up, "cl_runner_up", CHAMPIONS_CFG, cl_t["id"]),
        (el_champion, "el_champion", EUROPA_CFG, el_t["id"]),
        fourth_row,
    ]
    if len({r[0] for r in raw}) != 4:
        return None

    seeds = []
    for team_id, role, src_cfg, src_tid in raw:
        src = entry(src_cfg, src_tid, team_id)
        seeds.append({
            "team_id": team_id, "role": role,
            "team_name": src.get("team_name", "?"), "flag": src.get("flag", ""),
            "country": src.get("country", ""), "grade": src.get("grade", ""),
            "ovr": src.get("ovr", 50),
        })
    return seeds


def _season_two_champions(year, continent):
    """[2026-12-13 신설, SC_ONE_MATCH] 그 해 그 대륙 챔스 우승팀 + 유로파 우승팀 2팀 시드. 두 대회가 끝나야 하고(컨퍼런스는
    보지 않는다 — 남미처럼 컨퍼런스가 없는 대륙도 같은 규칙), 우승팀을 특정할 수 없거나 두 팀이 같으면 None
    (_season_finalists와 같은 처리 — 그 해 그 대륙 슈퍼컵을 조용히 건너뛴다)."""
    cl_t = get_tournament(CHAMPIONS_CFG, year, continent)
    el_t = get_tournament(EUROPA_CFG, year, continent)
    if not (cl_t and el_t and cl_t["status"] == "done" and el_t["status"] == "done"):
        return None
    cl_champion, _ = _finalist_pair("cl_matches", cl_t["id"])
    el_champion = el_t["winner_team_id"] or None
    if not (cl_champion and el_champion) or cl_champion == el_champion:
        return None
    seeds = []
    for team_id, role, src_cfg, src_tid in ((cl_champion, "cl_champion", CHAMPIONS_CFG, cl_t["id"]),
                                             (el_champion, "el_champion", EUROPA_CFG, el_t["id"])):
        src = entry(src_cfg, src_tid, team_id)
        seeds.append({
            "team_id": team_id, "role": role,
            "team_name": src.get("team_name", "?"), "flag": src.get("flag", ""),
            "country": src.get("country", ""), "grade": src.get("grade", ""),
            "ovr": src.get("ovr", 50),
        })
    return seeds


def _assign_sc_one_day(tid, year):
    """[2026-12-13 신설, SC_ONE_MATCH] 단판 1경기의 날짜 — 그 경기 두 팀 기준으로 29주 7개 후보일(_SC_ONE_OFFSETS 순)
    중 2일 간격인 날, 없으면 리그 경기 하나를 ±1~3일 옮겨서(allow_shift), 그래도 없으면 가장 먼 날(실패 기록)."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, home_team_id, away_team_id FROM sc_matches "
        "WHERE tournament_id=? AND stage='F' AND home_score<0 AND (day IS NULL OR day=0)", (tid,)).fetchall()
    for r in rows:
        day = _pick_one_sc_day(conn, year, (r["home_team_id"], r["away_team_id"]), _SC_ONE_OFFSETS, allow_shift=True)
        _sc_log_if_short(conn, year, r["home_team_id"], r["away_team_id"], day, _SC_ONE_OFFSETS)
        conn.execute("UPDATE sc_matches SET day=? WHERE id=?", (day, r["id"]))
    conn.commit()
    conn.close()
    return len(rows)


def assign_pending_sc_days(horizon=None):
    """[2026-12-13 신설, SC_ONE_MATCH] 날짜가 아직 없는 단판 슈퍼컵 경기를, 그 주(29주)가 배치 범위(horizon = (연도,
    현재 주+1))에 들어오면 정한다 — competition_common.assign_pending_club_cup_days가 같은 주 컵·대륙대항전 배치를
    끝낸 직후 부른다. horizon이 None이면 현재 상태로 계산. 반환: 날짜를 정한 경기 수."""
    if horizon is None:
        try:
            from game_engine import get_state
            _st = get_state() or {}
            horizon = (_st.get("current_year") or 0, (_st.get("current_week") or 0) + 1)
        except Exception:
            return 0
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT DISTINCT t.id, t.year FROM sc_matches m JOIN sc_tournaments t ON t.id=m.tournament_id
               WHERE t.status!='done' AND m.stage='F' AND m.home_score<0 AND (m.day IS NULL OR m.day=0)
                 AND NOT EXISTS (SELECT 1 FROM sc_matches s WHERE s.tournament_id=t.id AND s.stage='SF')
                 AND (t.year < ? OR (t.year = ? AND m.week <= ?))""",
            (horizon[0], horizon[0], horizon[1])).fetchall()
    except Exception:
        rows = []
    conn.close()
    n = 0
    for r in rows:
        n += _assign_sc_one_day(r["id"], r["year"])
    if n:
        bump_match_day_generation()
        _invalidate_sc_active_cache()
    return n


def _build_super_cup(year, continent):
    """그 해(year) 그 대륙 슈퍼컵을 만든다. 참가 4팀은 그 해(year) 자신의
    챔스 우승/준우승 + 유로파 우승 + 컨퍼런스 우승(_season_finalists) —
    상반기(8~23주)에 끝난 그 해 대회 결과를 그대로 그 해 하반기 시작
    (SC_START_WEEK=SECOND_HALF_START)에 여는 슈퍼컵에 쓴다. 셋 중
    하나라도 아직 안 끝났거나(비정상적으로 지연된 경우) 우승/준우승팀이
    겹치는 등 예외면 그 해 그 대륙 슈퍼컵 생성을 조용히 건너뛴다(다음 날
    다시 시도)."""
    if get_tournament(SC_CFG, year, continent):
        return   # 이미 생성됨

    seeds = _season_finalists(year, continent)
    if not seeds:
        return

    name = SUPER_CUP_NAME.get(continent, "슈퍼컵")
    from game_engine import get_player, get_state
    p = get_player()
    my_tid = p.get("current_team_id", 0) if p else 0
    my_in = 1 if any(s["team_id"] == my_tid for s in seeds) else 0
    _st = get_state()
    _cur_season = _st["current_season"] if _st else 1

    conn = get_conn(); c = conn.cursor()
    c.execute("""INSERT INTO sc_tournaments(year, continent, name, status,
                    my_in, my_team_id, my_qualified)
                 VALUES(?,?,?,?,?,?,?)""",
              (year, continent, name, "sf", my_in, my_tid if my_in else 0, my_in))
    tid = c.lastrowid

    entry_rows = [(tid, s["team_id"], s["team_name"], s["flag"], s["country"],
                   s["grade"], s["ovr"], s["role"]) for s in seeds]
    c.executemany("""INSERT INTO sc_entries
                        (tournament_id, team_id, team_name, flag, country,
                         grade, ovr, alive, seed_role)
                     VALUES(?,?,?,?,?,?,?,1,?)""", entry_rows)
    conn.commit()
    conn.close()
    clear_entry_cache()

    # 준결승 대진 — start_knockout(CL/EL/ECL과 동일한 공용 로직)이 4팀을
    # OVR 기준으로 1v4/2v3으로 짝짓는다.
    t = get_tournament(SC_CFG, year, continent)
    start_knockout(SC_CFG, t, [s["team_id"] for s in seeds], SC_ROUND_WEEKS)
    if len(seeds) == 2:
        # [2026-12-13, SC_ONE_MATCH] 2팀이면 start_knockout이 곧바로 결승(F) 1경기를 만든다(first_stage_for(2)="F",
        # 중립). 날짜는 지금 정하지 않는다 — 29주 배치(assign_pending_sc_days) 때 정한다. 이미 그 주가 배치 범위면
        # (예외적으로 늦게 만들어진 경우) 바로 정한다.
        assign_pending_sc_days()
        bump_match_day_generation()
        _invalidate_sc_active_cache()
        from game_engine import add_log
        add_log(f"🏆 {year}년 {name} 대진 확정: "
                f"{seeds[0].get('flag','')}{seeds[0].get('team_name','?')} vs "
                f"{seeds[1].get('flag','')}{seeds[1].get('team_name','?')} "
                f"({SC_STAGE_KO['F']} 단판, {SC_START_WEEK}주차)", "event")
        return
    # [2026-09] 준결승 2경기를 경기별로 날짜 배정(_assign_sc_sf_days 주석 참고).
    _assign_sc_sf_days(tid, year)
    # 경기일이 새로 생겼으니 _week_intl_cl_day 캐시 무효화
    # (competition_common.match_day_generation 주석 참고).
    bump_match_day_generation()
    # [2026-08 버그수정, 신민용 리포트: "챔스는 기록이 남는데 슈퍼컵은
    # 1년 다 돌려도 대회만 생기고 경기가 하나도 시뮬 안 된다"] 대회를
    # 실제로 만들 때마다 캐시를 무효화해서, 다음 호출이 다시 DB를
    # 확인하게 한다(안 그러면 "처리할 대회가 없다"로 캐시된 채 방금
    # 만든 준결승 경기를 영원히 시뮬레이션 안 함).
    _invalidate_sc_active_cache()

    from game_engine import add_log
    add_log(f"🏆 {year}년 {name} 참가팀 확정: "
            f"{seeds[0].get('flag','')}{seeds[0].get('team_name','?')} "
            f"외 3팀 ({SC_STAGE_KO['SF']} {day_to_week(_SF_DAY)}주차)", "event")


def get_my_super_cup_matches(year):
    """[2026-08 신설, 11순위] 경기 일정 화면(schedule_window.py)이 쓰는
    공용 함수 — CL/EL/ECL의 get_my_champions_matches/get_my_europa_matches/
    get_my_conference_matches와 이름 패턴만 다르고 완전히 같은 방식으로
    competition_common.get_my_matches_for_schedule(SC_CFG, year)를 그대로
    부른다.
    [2026-10] 결승·3·4위전이 아직 만들어지기 전(준결승 진행 중)엔 두 경기를 "미정"으로 미리 보여준다
    (월드컵 토너먼트가 미래 라운드를 미정으로 보여주는 것과 같은 모양)."""
    from competition.competition_common import get_my_matches_for_schedule
    out = get_my_matches_for_schedule(SC_CFG, year)
    if out and not any(m.get("stage_raw") in ("F", "TP") for m in out):
        wk = out[0].get("week")
        for stg in ("F", "TP"):
            out.append({"home_id": 0, "away_id": 0, "home_name": "미정", "away_name": "미정",
                        "home_league": "", "away_league": "", "home_score": -1, "away_score": -1,
                        "pso_winner": "", "pso_score": "", "stage": SC_STAGE_KO[stg], "week": wk,
                        "stage_raw": stg, "grp": "", "pending": True})
    return out


def get_my_pending_stage(week, day=None, p=None, st=None):
    """[2026-10 신설 — 버그수정, 신민용 리포트] 내 팀이 이 해 슈퍼컵에 나가 있고 결승·3·4위전이 아직
    만들어지기 전이면, 내 다음 경기 날(_my_reserved_next_day)에 "(미정)" 표시용 정보를 돌려준다
    (intl_engine/club_world_cup_engine.get_my_pending_stage와 같은 형식 — "pending": True는 화면
    표시 전용이라 경기 진행 로직은 이 값을 경기로 쓰지 않는다). 준결승에서 지면 3·4위전, 이기면
    결승이라 이 슈퍼컵에선 준결승 뒤에도 내 경기가 하나 더 있다 — 실제 경기가 만들어지면
    get_my_super_cup_match가 그 경기를 같은 날로 돌려준다."""
    from game_engine import get_player, get_state
    if p is None:
        p = get_player()
    if st is None:
        st = get_state()
    if not p or not st or day is None:
        return None
    my_tid = p.get("current_team_id", 0)
    if not my_tid:
        return None
    conn = get_conn()
    try:
        t = conn.execute(
            "SELECT * FROM sc_tournaments WHERE year=? AND my_in=1 AND my_team_id=? AND status!='done'",
            (st["current_year"], my_tid)).fetchone()
        if not t:
            return None
        if conn.execute("SELECT 1 FROM sc_matches WHERE tournament_id=? AND stage IN ('F','TP') LIMIT 1",
                        (t["id"],)).fetchone():
            return None          # 이미 실제 결승·3·4위전이 있다 — get_my_super_cup_match가 보여준다
        if _my_reserved_next_day(conn, t["id"], st["current_year"], my_tid) != day:
            return None
    finally:
        conn.close()
    return {
        "pending": True,
        "cl_kind": "super_cup",
        "icon": "🏆",
        "tournament_id": t["id"],
        "league_name": t["name"],
        "stage": "F",
        "stage_ko": "결승·3/4위전",
        "week": week,
    }


def get_my_super_cup_match(week, day=None, p=None, st=None):
    """[2026-08 신설, 11순위] center_panel.py가 "이번 주 내 일정"을 확인할
    때 쓰는 함수 — CL/EL/ECL의 get_my_cl_match/get_my_el_match/
    get_my_ecl_match와 동일한 반환 형식(competition_common.get_my_match가
    이미 그 형식으로 준다)."""
    from competition.competition_common import get_my_match
    return get_my_match(SC_CFG, week, day=day, p=p, st=st)


def has_my_super_cup_match_between(week_from, week_to):
    """[2026-08 신설, 11순위] center_panel._check_match가 "이번 주에 내
    경기가 있는지"를 확인할 때 쓴다 — 클럽월드컵 등과 동일한 패턴."""
    from competition.competition_common import has_my_match_between
    return has_my_match_between(SC_CFG, week_from, week_to)


def simulate_my_super_cup_match(week, p, day=None):
    """[2026-08 신설, 11순위] 내가 슈퍼컵에 참가했을 때(연 1회, 4팀 중
    하나일 때만) 그 경기를 처리한다. club_world_cup_engine.py와 동일한
    전례를 따라, 지금은 인터랙티브 뷰어 없이 AI전과 동일한 OVR 기반
    자동 시뮬레이션이다(개인 기록·명성·momentum은 정상 반영) — 진짜
    조작 가능한 경기로 만들려면 match_flow.py 쪽 작업이 별도로 필요하다."""
    from competition.competition_common import simulate_my_match
    simulate_my_match(SC_CFG, week, p, get_my_super_cup_match, day=day)


def sim_my_super_cup_match_as_ai(week, p, reason="injury", day=None):
    """[2026-08 신설, 11순위] 부상/출전정지 등으로 내가 못 뛸 때(AI로 대신
    처리) — CL/EL/ECL과 동일한 패턴."""
    from competition.competition_common import sim_my_match_as_ai
    sim_my_match_as_ai(SC_CFG, week, p, get_my_super_cup_match, reason=reason, day=day)


def get_my_sc_matches():
    """[2026-08 신설, 14순위] career_window.py/retire_window.py가 쓰는
    "내 슈퍼컵 개인기록 전체" 조회 — CL/EL/ECL의 get_my_cl_matches/
    get_my_el_matches/get_my_ecl_matches와 이름 패턴만 다르고 완전히
    같은 방식으로 competition_common.get_my_matches(SC_CFG)를 그대로
    부른다."""
    from competition.competition_common import get_my_matches
    return get_my_matches(SC_CFG)


def _ensure_all_continents(year):
    for cont in _CONTINENTS:
        _build_super_cup(year, cont)


# ─────────────────────────────────────────────
# 진행 (준결승 → 3·4위전+결승 → 종료)
# ─────────────────────────────────────────────

def process_super_cup_week(week, day=None):
    """게임 진행 루프(매일 호출)에서 호출 — 그 해 4개 대륙 슈퍼컵을 각각
    확인한다. club_world_cup_engine.process_cwc_week와 동일한 캐시/day
    기반 처리 패턴(그날까지 온 미완료 경기만 멱등하게 시뮬).

    [2026-08 수정] 준결승→(3·4위전+결승) 전환과 최종 집계는 competition_
    common.advance_round/finish_tournament(CL과 완전히 동일한 검증된
    로직)에 그대로 맡긴다 — 이 함수는 "이번 주까지 온 미완료 경기를
    시뮬레이션하고, 스테이지가 끝났으면 다음 단계로 넘긴다"는 오케스트
    레이션만 담당한다."""
    global _sc_has_active_cache
    from game_engine import get_state
    st = get_state()
    if not st:
        return
    year = st["current_year"]

    # 이 해에 아직 안 만들어진 대륙 슈퍼컵이 있으면 만들어본다(3개 대회가
    # 전부 끝났을 때만 실제로 생성됨 — 그 전엔 조용히 아무 일도 안 함).
    _ensure_all_continents(year)

    if _sc_has_active_cache is False:
        return
    conn = get_conn()
    if _sc_has_active_cache is not True:
        pending = conn.execute(
            "SELECT 1 FROM sc_tournaments WHERE status!='done' LIMIT 1").fetchone()
        if not pending:
            _sc_has_active_cache = False
            conn.close()
            return
        _sc_has_active_cache = True

    tours = [dict(r) for r in conn.execute(
        "SELECT * FROM sc_tournaments WHERE status!='done'").fetchall()]
    conn.close()
    if not tours:
        return

    from game_engine import get_player
    p = get_player()
    # [2026-12-13, SC_ONE_MATCH 안전장치] 정상이라면 28주 배치에서 이미 날짜가 정해져 있다. 혹시 날짜 없이 경기 주에
    # 들어왔으면(배치를 거치지 않은 경로) 시뮬 전에 지금 정한다 — 날짜 0인 경기를 그 주 첫날 바로 치르지 않게.
    if week >= SC_START_WEEK - 1:
        assign_pending_sc_days((year, week + 1))
    for t in tours:
        conn = get_conn()
        if day is not None:
            matches = [dict(r) for r in conn.execute(
                """SELECT * FROM sc_matches WHERE tournament_id=? AND home_score=-1
                   AND ((day IS NOT NULL AND day>0 AND day<=?) OR
                        ((day IS NULL OR day=0) AND week<=?))
                   ORDER BY id""", (t["id"], day, week)).fetchall()]
        else:
            matches = [dict(r) for r in conn.execute(
                """SELECT * FROM sc_matches WHERE tournament_id=? AND week<=?
                   AND home_score=-1 ORDER BY id""", (t["id"], week)).fetchall()]
        conn.close()
        if matches:
            conn = get_conn()
            for m in matches:
                sim_ai_match(SC_CFG, t, m, conn=conn, p=p)
            conn.commit()
            conn.close()

        # 이번에 뭘 처리했든 안 했든, 스테이지 전환 조건은 매번 다시 검사한다
        # (예: 어제 이미 준결승이 끝났는데 결승 생성이 아직 안 됐을 수 있음).
        conn = get_conn()
        sf = [dict(r) for r in conn.execute(
            "SELECT * FROM sc_matches WHERE tournament_id=? AND stage='SF' ORDER BY slot",
            (t["id"],)).fetchall()]
        f_exists = conn.execute(
            "SELECT 1 FROM sc_matches WHERE tournament_id=? AND stage='F' LIMIT 1",
            (t["id"],)).fetchone()
        conn.close()

        if sf and all(m["home_score"] >= 0 for m in sf) and not f_exists:
            advance_round(SC_CFG, t, "SF", "F", SC_ROUND_WEEKS)
            # [2026-09 재설계] 결승·3·4위전 날짜를 경기별로 배정한다 — 이
            # 시점엔 결승 진출 두 팀이 확정돼 있으므로, 참가 4팀 합집합이
            # 아니라 실제 그 경기 두 팀의 리그 일정만 피하면 된다
            # (_assign_sc_final_days 주석 참고). 배정 결과는 sc_matches.day에
            # 그대로 저장되므로, 예전처럼 "매번 다시 계산해도 같은 값이
            # 나와야 한다"는 결정성 제약 자체가 필요 없어졌다.
            _assign_sc_final_days(t["id"], t["year"])
            bump_match_day_generation()   # [2026-09] 위와 동일
            _invalidate_sc_active_cache()   # 새로 생긴 경기가 있으니 캐시 갱신
            continue

        if f_exists:
            # [2026-10 버그수정, 신민용 리포트: "슈퍼컵이 3/4위전을 안 할 때가
            # 있다 — 2000 AFC 그랜드 슈퍼컵/UEFA 슈퍼컵 플러스 3·4위 '-'"]
            # 예전엔 "결승이 끝났으면" 바로 대회를 닫았다. 결승과 3·4위전이
            # 같은 날(Day6)이던 시절엔 둘이 같은 호출에서 함께 끝나 문제가
            # 없었는데, 2026-09에 리그 일정과 안 겹치게 **경기마다** 날짜를
            # 따로 고르도록(_assign_sc_final_days) 바꾸면서 3·4위전이 결승보다
            # 늦은 날로 잡히는 경우가 생겼다 — 그러면 결승 날 status='done'이
            # 되고, 위 tours 조회(status!='done')에서 빠져 3·4위전은 영영
            # 시뮬되지 않았다(3시즌 실측: 12개 대회 중 5개, 5개 전부 "3·4위전
            # 날짜 > 결승 날짜"). 챔스(champions_engine)·클럽월드컵과 같은
            # 조건으로 맞춘다 — 결승과 3·4위전이 **둘 다** 끝나야 닫는다
            # (3·4위전이 아예 없으면 결승만으로 닫는다).
            conn = get_conn()
            f_done = conn.execute(
                "SELECT 1 FROM sc_matches WHERE tournament_id=? AND stage='F' "
                "AND home_score>=0 LIMIT 1", (t["id"],)).fetchone()
            tp_pending = conn.execute(
                "SELECT 1 FROM sc_matches WHERE tournament_id=? AND stage='TP' "
                "AND home_score<0 LIMIT 1", (t["id"],)).fetchone()
            conn.close()
            if f_done and not tp_pending:
                finish_tournament(SC_CFG, t, award_fn=None)
                _invalidate_sc_active_cache()