# -*- coding: utf-8 -*-
"""
[2026-08 신설, 신민용 설계 확정: "챔스/유로파급/컨퍼런스급 3단계 대륙대항전
공통 엔진"]

champions_engine.py(1939줄)의 함수들을 A/B/C 세 그룹으로 나눈 것 중,
A그룹(완전 공통)과 B그룹(로직은 동일하고 테이블명/문자열만 대회마다 다름)을
이 모듈로 옮긴다. C그룹(대륙별 규모·슬롯 등 챔스 전용 규칙)은
champions_engine.py에 그대로 남는다 — continental_qualification.py가
참가팀 선정을 전담하게 되면서 C그룹 중 슬롯 계산 관련 함수들은 아예
삭제 대상이 된다(다음 단계에서 champions_engine.py를 정리할 때 처리).

[리팩터링 원칙 — 매우 중요] 이 모듈의 모든 함수는 champions_engine.py
원본 함수 본문을 그대로 옮기고, 아래 두 가지만 바꿨다:
  1) 테이블명 리터럴("cl_matches" 등) → cfg.xxx_table
  2) 대회명/시상명/momentum 타입 등 문자열 리터럴 → cfg.xxx
그 외의 로직·조건문·계산식·random 호출 순서는 단 한 줄도 안 바꿨다 —
RNG를 쓰는 게임이라 호출 순서가 바뀌면 같은 시드로도 결과가 달라지므로,
"동일 시드 → 동일 결과"를 검증하려면 이 원칙이 지켜져야 한다.

[아직 안 옮긴 것] _award_cl_awards(시상), _cl_team_stage_weights,
get_my_cl_* 조회 함수들은 이번 1차 이동에서 제외했다 — 핵심 대진/경기결과/
우승팀 결정 경로부터 먼저 검증한 뒤(신민용 요청 9개 항목 중 1~6번),
그다음 개인기록/시상(7~9번)을 옮기는 게 안전하다고 판단했다. 지금은
champions_engine.py가 이 부분만 자체 보유 중.
"""
import random
from dataclasses import dataclass

from database import get_conn
import collections
from constants import generate_round_robin, DAYS_PER_WEEK

# [2026-08 신설] PSO(승부차기) 홈팀 승률에 OVR 차이가 반영되는 민감도.
# p_home = 0.5 + clamp(diff * PSO_OVR_COEF, -0.1, 0.1) — resolve_pso 참고.
# 기존 하드코딩값(0.006)을 그대로 기본값으로 옮긴 것뿐, 동작 변화 없음.
PSO_OVR_COEF = 0.010


@dataclass(frozen=True)
class CompetitionConfig:
    """대회 하나를 이 공통 엔진에 연결하는 데 필요한 최소 설정.
    [신민용 지적 반영] 대륙별 참가 규모·직행/PO 컷 같은 복잡한 진출
    규칙은 여기 억지로 넣지 않는다 — 그건 각 대회 엔진(champions_engine.py
    등)이 자기 C그룹 상수/함수로 계산해서, _build_tournament 등을 호출할
    때 이미 확정된 값(entries, games 등)으로 넘겨준다. cfg는 순수하게
    "이 대회의 결과를 어느 테이블에, 어떤 이름으로 저장할지"만 안다."""
    match_table: str
    entry_table: str
    tournament_table: str
    history_table: str
    competition_name_by_continent: dict   # {"유럽": "UEFA 유로파리그", ...}
    award_prefix: str                     # 시상 이름 접두사 (예: "유로파리그")
    momentum_type: str                    # 우승 시 club_momentum 타입명
    stage_ko: dict                        # {"league":"리그 스테이지", "R16":"16강", ...}
    round_weeks: dict                     # {"league_start":9, "PO":18, "R32":19, ...}
    league_weeks: tuple                   # (시작주, 끝주) — CL_LEAGUE_WEEKS와 동일 형태
    end_week: int
    stage_order: list                     # ["R32","R16","QF","SF","F"]
    # [2026-08 신설, 옐로카드 시스템] 이 대회의 출전정지 카운터 필드명.
    # 기본값은 기존 그대로 "cl_suspension"(챔스/유로파/컨퍼런스 공유) —
    # 슈퍼컵만 별도 그룹(super_cup_suspension)이라 SC_CFG가 오버라이드한다.
    suspension_field: str = "cl_suspension"
    # [2026-09 신설, 신민용 확정: "챔스/유로파/컨퍼런스/클럽월드컵은 결승과
    # 3/4위전, 대륙 슈퍼컵은 4강부터 전부 원정 vs 원정"] 이 튜플에 담긴
    # stage 코드의 경기는 sim_ai_match/simulate_my_match가 자동으로
    # match_outcome/resolve_pso를 neutral=True로 호출한다. 기본값은 빈
    # 튜플(아무 stage도 중립 처리 안 함 — 기존 대회 전부 동작 그대로).
    neutral_stages: tuple = ()
    # [2026-10 6번 ③-1 확장] 감독 능력 경기 보정을 이 대회 AI 경기에 넣을지 —
    # 챔스·유로파·컨퍼런스만 True(대륙 슈퍼컵 등은 아직 범위 밖).
    manager_bonus: bool = False
    # [2026-11-13 신설, 신민용 확정] 홈·원정 2경기 토너먼트 — {stage: (1차전 주, 2차전 주)} / 단판은 (주,).
    # None이면 예전 단판 형식(대륙 슈퍼컵 등). 챔스·유로파·컨퍼런스만 채운다. 실제로 2경기로 치르는지는
    # 대회 행의 ko_legs(새로 만드는 대회 = 2)로 판정한다 — is_two_leg() 참고.
    ko_leg_weeks: dict = None


# ─────────────────────────────────────────────
# A그룹 — 완전 공통 (원본과 100% 동일, cfg조차 필요 없음)
# ─────────────────────────────────────────────

# [2026-08 확정, 신민용 요청: "챔스 우승팀이 너무 다양하다 — 42경기 실측
# (코펜하겐/브뢴뷔/에피날/브라운슈바이크 등 9개 우승 트리) → 강팀도 지고
# 있지만 원인의 상당수는 85~95 구간에서 OVR 격차가 최종 승률에 충분히
# 반영되지 않는 것" — 150회×16시즌 몬테카를로로 검증 완료(<85 우승
# 1.0%→0.1%, 85-89 우승 8.8%→3.0%, 부작용 없음 확인)] UEFA/대륙
# 클럽대항전(챔스/유로파/컨퍼런스/클럽월드컵) 매치 확률 계산 직전에만
# 적용하는 비선형 OVR 보정. 85 이하는 그대로 두고 85~100 구간만 벌린다
# ("중" 곡선 — "약" 곡선과 최종 우승 분포가 사실상 동일해서 "중"으로 확정,
# "강" 곡선은 이미 격차가 큰 매치를 과증폭시켜 제외).
#
# ⚠ 중요: 이건 실제 ai_players.ovr/teams.ovr 등 원본 데이터는 전혀 안
# 건드리고, 아래 match_outcome/resolve_pso 호출 시점에만 일시적으로
# 변환한 값을 쓴다 — 연봉·이적시장·선수 성장·리그 순위·club_strength에는
# 영향이 전혀 없다. 리그 경기 확률식(game_engine.py, 별도 상수 0.020)도
# 완전히 별개라 여기서 안 건드린다.
_TOURNAMENT_OVR_CURVE_PTS = [(70, 70), (80, 80), (85, 85), (90, 93), (95, 100), (100, 108)]


# ══════════════════════════════════════════════════════════════
# 대회 경기일 배정 — 리그 일정과 안 겹치는 요일 고르기 (2026-09 신설)
# ══════════════════════════════════════════════════════════════
# [신민용 확정: "컵 대회랑 리그 일정은 절대 겹치면 안돼"] 지금까지
# game_engine._week_intl_cl_day / super_cup_engine._pick_sc_days /
# domestic_super_cup_engine._pick_dsc_day 셋 다 "내 팀(my_tid)이 낀
# 경기만" 리그 일정을 피했다 — 주석에 그 이유("AI 팀끼리는 겹쳐도 화면에
# 보이는 문제가 없고, 매번 이 조회를 하면 성능만 낭비된다")까지 명시돼
# 있었는데, 세계 기록실에서 AI 팀 일정도 그대로 보이므로 그 전제가
# 틀렸다. 3·4부컵은 아예 회피 로직 자체가 없어 전 세계가
# week_to_day(week)+3 한 날에 몰려 있었다.
#
# 실측(6시즌 세이브, 2005시즌, 같은 팀이 같은 날 2경기):
#     3·4부컵 + 리그  2,760건 (영향 팀 2,141)
#     국내슈퍼컵 + 리그   23건
#     대륙슈퍼컵 + 리그    2건
# (국내컵/챔스/유로파/컨퍼런스는 AI 경기에 day를 안 쓰고 주차 단위로만
#  돌아 애초에 "같은 날" 개념이 없다 — 내 팀이 낀 경기만 날짜가 잡히고
#  그쪽은 이미 _week_intl_cl_day가 회피 중이라 대상 밖.)
#
# [gap 규칙의 의미 — 구현 전 확인 완료] 게임의 강제 휴식 규칙은
# ui/center_panel.py 주석대로 "어제 경기 있었으면 오늘 무조건 휴식"
# (경기 다음날 기준, 비대칭)이다. 그런데 경기 두 개(A일·B일, A<B)에
# 이 규칙을 적용하면 B가 A+1일 수 없다는 제약 하나로 귀결되므로,
# "두 경기는 최소 2일 떨어져 있어야 한다"(|A-B| >= 2)와 정확히 같다 —
# 즉 기존 세 함수가 쓰던 대칭 조건(abs(diff) <= 1 회피)이 이미 그
# 규칙의 올바른 표현이고, 여기서도 같은 의미로 gap=2를 쓴다.
#
# [폴백 — 신민용 확정] 조건을 만족하는 날이 하나도 없으면 다음 주로
# 미루지 않고 기존 기본 날짜를 그대로 쓴다. 이 로직의 목적은 "완벽한
# 일정 재편성"이 아니라 "가능한 한 안 겹치게"이고, 주차 경계를 넘기면
# week 기반 일정 생성 구조 자체와 충돌하기 때문이다.
#
# [기존 세이브] 이미 생성된 경기의 day는 건드리지 않는다 — 새로 만드는
# 라운드부터 이 로직이 적용된다.
DEFAULT_MATCH_DAY_GAP = 2


# ── league_day_map (연도, 주차) 캐시 ───────────────────────────
# [2026-09 성능, 신민용 리포트: "32~40주차·28주차 딜레이가 심하다"]
# 이 함수가 읽어오는 건 "그 주차 전세계 리그 일정"이고, 그건 누가 물어도
# 같은 값이다. 그런데 호출부(3·4부컵)는 나라마다(193개 대회) 라운드를
# 만들 때마다 따로 불러서, 한 주 안에 같은 (연도, 주차) 조회가 수백 번
# 반복됐다 — 그리고 그 쿼리 하나하나가 match_results를 idx_mr_year로
# 훑는(그 해 20만 행 전부가 year=? 조건을 만족하므로 사실상 풀스캔)
# 30ms짜리였다. 한 시즌 실측 프로파일링: league_day_map 1,223회 누적
# 27.5초 = 32~40주차 국내컵 버킷(주당 4.5~6.8s)과 28주차 3·4부컵 생성
# (4.7s)의 거의 전부.
#
# 고치는 방법은 두 가지를 같이 쓴다:
#   (1) (연도, 주차범위) 단위로 "팀 필터 없이 그 주 전체"를 한 번만 읽어
#       캐시한다 — 두 번째 호출부터는 DB 왕복이 아예 없다. 반환값은
#       예전과 똑같이 "요청한 team_ids만 들어있는 dict"로 잘라서 준다
#       (호출부가 dict 전체를 훑는 경우에도 동작이 100% 동일하게).
#   (2) 그 한 번의 조회도 INDEXED BY로 idx_mr_week_season(week 선두)을
#       쓰게 한다 — 기본 플래너는 선택도가 전혀 없는 idx_mr_year를 고른다
#       (실측 32ms → 12ms). INDEXED BY는 이 쿼리 하나에만 영향을 주므로
#       다른 쿼리의 실행계획·행 순서는 전혀 안 바뀐다(새 인덱스를 추가해
#       플래너 전체를 흔드는 방식은 그래서 일부러 피했다). 연도전환의
#       벌크 구간에는 이 인덱스가 잠깐 DROP되므로(database.
#       MATCH_RESULTS_INDEXES) 그때는 조용히 평소 쿼리로 폴백한다.
#
# 캐시는 match_results에 쓰기가 한 번이라도 들어오면 통째로 버린다
# (database.set_match_results_write_hook) — 일정 생성/재편성으로 day가
# 바뀌면 바로 다시 읽으므로 값이 낡을 수 없다. 캐시가 비어 있는 동안은
# 훅 자체를 해제해 두어 평소 SQL 핫패스에 비용이 붙지 않는다.
_DAY_MAP_CACHE: dict = {}
_DAY_MAP_HOOK_ON = False
_WEEK_ROWS: dict = {}     # [2026-12-24 성능] (연도, 주) → 그 주 경기 줄. 주마다 3주치를 겹쳐 읽던 것을 한 주씩 한 번만 읽는다

# ── 대회 경기일 세대 카운터 (2026-09 신설) ──────────────────────
# [신민용 리포트 20번] game_engine._week_intl_cl_day는 (주차, 내 팀, 시즌)
# 으로 메모이즈되는데, 이제 리그 일정뿐 아니라 "그 팀의 다른 대회 경기일"
# (3·4부컵/슈퍼컵/클럽월드컵/승강PO/국가대표)까지 피해서 날짜를 고른다 —
# 그 경기일들은 시즌 중에 라운드가 생성될 때마다 새로 생기므로, 시즌 내내
# 고정이던 예전 캐시 키로는 "그 대회 라운드가 아직 없던 시점에 계산된 날"이
# 그대로 굳어버린다(일정창으로 몇 주 앞을 미리 보면 실제로 그렇게 된다).
# 라운드를 만들 때마다 이 카운터를 올리고 캐시 키에 함께 넣어서, 새 경기일이
# 생기면 자동으로 다시 계산되게 한다.
_MATCH_DAY_GEN = [0]


def match_day_generation() -> int:
    """대회 경기일이 새로 쓰인 횟수 — _week_intl_cl_day 캐시 키용."""
    return _MATCH_DAY_GEN[0]


def bump_match_day_generation() -> None:
    """대회 라운드를 생성해 day를 쓴 직후 호출. 세대가 올라가면 예전 키는
    두 번 다시 안 쓰이므로 캐시도 같이 비운다(키가 무한히 쌓이는 것 방지)."""
    _MATCH_DAY_GEN[0] += 1
    try:
        import game_engine
        game_engine._week_intl_cl_day_cache.clear()
    except Exception:
        pass


def invalidate_league_day_map_cache():
    """match_results 쓰기 감지 시 호출 — 캐시를 비우고 훅도 해제한다."""
    global _DAY_MAP_HOOK_ON
    _DAY_MAP_CACHE.clear()
    _WEEK_ROWS.clear()
    if _DAY_MAP_HOOK_ON:
        _DAY_MAP_HOOK_ON = False
        try:
            from database import set_match_results_write_hook
            set_match_results_write_hook(None)
        except Exception:
            pass


def _load_week_day_map(conn, year, weeks):
    """(year, weeks)에 걸린 리그 경기를 팀 필터 없이 통째로 읽어
    {team_id: set(day)}로 만든다. 캐시 미스일 때만 불린다."""
    wph = ",".join("?" * len(weeks))
    tail = (f"""FROM match_results
                WHERE year=? AND week IN ({wph}) AND day IS NOT NULL AND day>0""")
    sql_fast = f"""SELECT home_team_id, away_team_id, day
                   FROM match_results INDEXED BY idx_mr_week_season
                   WHERE year=? AND week=? AND day IS NOT NULL AND day>0"""
    try:
        rows = []
        for w in sorted(set(weeks)):
            wr = _WEEK_ROWS.get((year, w))
            if wr is None:
                if len(_WEEK_ROWS) >= 8:
                    _WEEK_ROWS.clear()
                wr = _WEEK_ROWS[(year, w)] = conn.execute(sql_fast, (year, w)).fetchall()
            rows += wr
    except Exception:
        # 인덱스가 없는 구간(연도전환 벌크)/구형 세이브 — 평소 쿼리로 폴백.
        rows = conn.execute(
            f"SELECT home_team_id, away_team_id, day {tail}", (year, *weeks)).fetchall()
    full: dict = {}
    _get = full.get
    for r in rows:
        h, a, d = r[0], r[1], r[2]
        s = _get(h)
        if s is None:
            s = full[h] = set()
        s.add(d)
        s = _get(a)
        if s is None:
            s = full[a] = set()
        s.add(d)
    return full


def league_day_map(conn, year, week, team_ids, span=1):
    """team_ids가 week 주변(week-span ~ week+span)에 갖고 있는 리그 경기일을
    {team_id: set(day)}로 한 번에 읽어온다.

    같은 (year, week, span)에 대한 반복 호출은 캐시로 처리한다(위 주석 참고)
    — 반환하는 dict의 내용은 예전 구현과 완전히 동일하다."""
    global _DAY_MAP_HOOK_ON
    out: dict = {}
    ids = {t for t in team_ids if t}
    if not ids:
        return out
    weeks = tuple(week + d for d in range(-span, span + 1))
    key = (year, weeks)
    full = _DAY_MAP_CACHE.get(key)
    if full is None:
        if not _DAY_MAP_HOOK_ON:
            _WEEK_ROWS.clear()          # 쓰기 감시가 꺼져 있던 동안의 줄은 믿지 않는다
        full = _load_week_day_map(conn, year, weeks)
        # 캐시는 최근 몇 주치만 들고 있으면 충분하다(호출은 항상 "지금
        # 처리 중인 주차"에 몰린다) — 무한히 쌓이지 않게 상한을 둔다.
        if len(_DAY_MAP_CACHE) >= 4:
            _DAY_MAP_CACHE.clear()
        _DAY_MAP_CACHE[key] = full
        if not _DAY_MAP_HOOK_ON:
            try:
                from database import set_match_results_write_hook
                set_match_results_write_hook(invalidate_league_day_map_cache)
                _DAY_MAP_HOOK_ON = True
            except Exception:
                pass
    _fget = full.get
    for tid in ids:
        s = _fget(tid)
        if s is not None:
            out[tid] = s
    return out


def pick_free_day(week_start, day_map, team_ids, default_day,
                  offsets=(3, 2, 4, 1, 5, 0, 6), gap=DEFAULT_MATCH_DAY_GAP, year=None):
    """week_start(그 주 첫날)부터 offsets 순서로 후보 요일을 시도해,
    team_ids 전원이 기존 리그 경기와 gap일 이상 떨어지는 첫 날을 돌려준다.
    하나도 없으면 default_day(기존 동작과 동일한 기본 날짜)로 폴백한다.

    offsets 기본값은 3(기존 3·4부컵 요일)을 1순위로 두어, 겹치지 않는
    경우에는 지금까지와 같은 날이 그대로 선택되게 한다.

    [2026-09 버그수정, 신민용 리포트 20번 실측] 폴백(default_day)이
    실제로는 "가장 나쁜 선택"이었다. 시즌 중 실측(3·4부컵 5,332경기):
        - gap을 만족하는 날이 아예 없는 경기 668건(12.5%) — 10~12팀
          리그는 다전제(4전)라 한 주에 리그 경기가 2~3개씩 들어가서,
          양 팀 리그 일정을 동시에 피할 수 있는 요일이 실제로 없다.
        - 그 668건이 전부 default_day 하루로 몰렸고, 그 하루가 마침
          어느 한 팀의 리그 경기일이면 **같은 날 2경기**가 됐다
          (실측 346건이 Δ0 = 완전 동일 날짜).
        - 반대로 "gap을 만족하는 날이 있는데도 못 고른" 경기는 0건이었다
          — 즉 위 루프 자체는 이미 최적이고 문제는 폴백뿐이다.
    이제 폴백에서도 남은 후보 중 **가장 멀리 떨어진 날**을 고른다. 같은
    날 2경기(Δ0)는 구조적으로 사라지고(실측 후보 중 Δ>=1인 날이 없는
    경기는 0건), 한 라운드가 특정 하루에 몰리는 현상도 함께 사라진다.
    gap을 만족하는 날이 하나라도 있으면 기존과 100% 동일하게 동작한다
    (offsets 순서대로 첫 번째 날을 그대로 반환)."""
    busy = set()
    for tid in team_ids:
        if tid:
            # [2026-09 버그수정] `busy |= day_map.get(tid, ())`은
            # day_map에 tid가 없을 때 기본값 ()(튜플)이 들어와 TypeError로
            # 죽는다 — set의 |=는 set만 받고 튜플은 안 받는다.
            # (week±span에 리그경기가 없는 팀 / day_map이 {}인 `if year else {}`
            #  경로 둘 다 실제로 터짐) set.update()는 임의 iterable을 받으므로
            # 값이 set이든 튜플이든 동일하게 동작한다(결과 불변).
            busy.update(day_map.get(tid, ()))
    # [2026-10 신설] A매치 기간(constants.AMATCH_CLUB_BLACKOUTS)에 걸리는
    # 후보일은 아예 제외한다 — 금지 구간이 없으면 아무것도 안 걸러져서
    # 기존과 100% 동일하게 동작한다.
    from constants import is_club_blackout_day
    best_dist, best_day = -1, None
    for off in offsets:
        cand = week_start + off
        if is_club_blackout_day(cand, year):   # [2026-10] year 모르면 31~33주 전부 금지(안전)
            continue
        dist = min((abs(cand - d) for d in busy), default=99)
        if dist >= gap:
            return cand
        if dist > best_dist:
            best_dist, best_day = dist, cand
    # gap은 못 맞추지만 최소한 '같은 날'은 아닌 날이 있으면 그 날을 쓴다.
    if best_day is not None and best_dist >= 1:
        return best_day
    if is_club_blackout_day(default_day, year) and best_day is not None:
        return best_day
    # [2026-10] 그 주 후보일이 전부 금지일이면 기본 날짜도 금지일일 수 있다 — 금지 구간 다음 날로.
    from constants import first_open_club_day
    return first_open_club_day(default_day, year)


# ─────────────────────────────────────────────────────────────────────────────
# [2026-10 신설, 신민용 확정: "B 방식 — 국내컵·대륙대항전 AI 경기에도 실제 날짜를
# 확정하고 양 팀 일정을 함께 검증"] (3단계)
#
# 예전엔 국내컵·챔스·유로파·컨퍼런스 AI 경기는 주차만 있고 날짜가 없었다 — 날짜는
# "내 팀"일 때만 game_engine._week_intl_cl_day가 내 팀 일정만 보고 골랐다. 그래서
# 상대 팀의 리그 경기와 붙는 날이 그대로 생겼다(2026-10 실측: 날짜를 양 팀 기준으로
# 고정하면 기존 일정에서도 '국내컵+리그 이틀 연속'이 약 1,000건). 이제 라운드가
# 생길 때 경기마다 날짜를 하나 확정해 저장한다:
#   - 양 팀의 '날짜가 있는 모든 클럽 경기'(리그·국내컵·3·4부컵·챔스·유로파·
#     컨퍼런스·국내슈퍼컵·승강PO·클럽월드컵)와 A매치 금지일을 함께 피한다.
#   - 같은 배치(한 라운드) 안에서는 '가능한 날이 적은 경기'부터 날짜를 준다.
#   - 그 주 안에 양 팀 모두 MIN_MATCH_DAY_GAP을 지킬 날이 없으면 가장 덜 붙는 날
#     (같은 날 2경기는 가능한 한 피함)을 쓰되, 반드시 CLUB_DAY_ASSIGN_LOG에 실패로
#     남긴다 — reason="하한"(리그·슈퍼컵·승강PO 등 고정 일정만으로도 불가능) /
#     "먼저정한컵"(앞선 배치에서 정해진 다른 컵 경기 때문에) / "동시배정"(같은
#     배치 안에서 먼저 정한 경기 때문에).
#   - 라운드를 만드는 쪽(cup_engine·lower_cup_engine·대륙대항전)은 날짜를 비워 두고,
#     game_engine이 주 처리·주 전환 직후 assign_pending_club_cup_days를 불러 같은
#     주의 모든 대회 경기를 한 배치로 배정한다.
# 날짜 결정에 난수를 쓰지 않으므로 대진·경기 결과(난수 소비 순서)는 바뀌지 않는다.
# 끄면(constants.CLUB_CUP_DAY_ASSIGN_ENABLED=False) 예전과 100% 동일하다.
CLUB_DAY_ASSIGN_LOG = []
# [2026-12-12 실험 ②-나 보완, 신민용 승인 — 테스트 사본] 유럽대항전 날짜 여유를 '이번 주 + 다음 주'로 함께 평가.
# 유럽대항전 다음 라운드(2경기면 1·2차전 둘 다)는 직전 주 끝에야 만들어져 한 배치 늦게 날짜를 받는다. 그 전에
# 배정되는 다른 대회 경기가 아무 날이나 먼저 잡으면 그 주나 다음 주(2차전)의 공통 가능일이 사라진다(실측: 18주
# 카라바오컵을 주 마지막 날로 옮겼더니 19주 2차전이 막힘). 그래서 날짜를 고를 수 있는(가능일 2개 이상) 경기는,
# 그 팀에 이번 주·다음 주 유럽대항전 일이 남아 있으면 아래 '필요 경기'들이 쓸 수 있는 날이 가장 많이 남는 날을 고른다:
#   · 상대가 정해진 필요 경기 — 같은 배치에서 아직 날짜 없는 이 팀들의 경기(이번 주), 다음 주에 이미 만들어졌는데
#     날짜가 없는 이 팀들의 경기(유럽대항전 2차전·국내컵 등, 대회 무관). 두 팀 공통 가능일로 센다.
#   · 상대가 아직 없는 필요 경기 — 이 팀이 살아 있는 유럽대항전에서 이번 주·다음 주 경기가 아직 안 만들어진 경우
#     (플레이오프·다음 라운드 추첨 전). 상대 일정을 모르므로 이 팀 혼자의 가능일로만 세고, 상대가 정해진 쪽보다 뒤에 본다.
#   비교 순서: 날이 하나라도 남는 '상대 정해진' 필요 경기 수 → 같은 '상대 없는' 수 → 남는 날 합(정해진 → 없는)
#   → 원래 요일 순서. 이 경기 자체는 언제나 가능일 안에서만 고르므로 이 경기가 새로 실패하지는 않는다.
#   특정 팀·대회를 보호하지 않는다 — 해당 팀들의 필요 경기 전체를 함께 센다.
CLUB_DAY_CONT_LOOKAHEAD = True
# [2026-12-13 실험 ② — 수정 통합본] 카라바오컵 경기의 날짜 배정 시점·우선순위.
#   (가) 카라바오컵 경기가 있는 주 W가 그 해 잉글랜드 국내컵 라운드 주이면, 그 카라바오컵 경기는 'W−1주 끝' 배치(주 전환
#        뒤 현재 주 = W)에서만 날짜를 받는다. 다른 경기는 'W−2주 끝'에 미리 받을 수 있는데(다음 주까지 배정), 그러면
#        국내컵 라운드(직전 라운드가 W−1주에 끝나야 만들어짐)보다 한 배치 먼저 날짜를 잡아 국내컵을 막는다(10시즌 실측:
#        36주 카라바오컵 4강이 FA컵 8강의 유일한 날을 선점). W−1주 끝에는 국내컵이 있든 없든 반드시 배정된다.
#   (나) 같은 배치에서 같은 팀이 국내컵과 카라바오컵을 둘 다 치르면 그 팀의 국내컵 경기를 먼저 배정한다(그 밖의 순서는 그대로).
#        먼저 배정하는 국내컵 경기는 자기 가능일 안에서, 뒤에 남은 같은 팀 카라바오컵 경기가 쓸 수 있는 날이 가장 많이 남는
#        날을 고른다(같으면 원래 요일 순서). [2026-12-13 사전 점검] 첫 가능일만 고르면 FA컵 8강이 4강의 유일한 날을 가져가
#        4강이 실패했다(두 경기를 함께 놓으면 해가 있었음) — 국내컵 우선은 그대로 두고 피할 수 있는 실패만 막는다.
CARABAO_DEFER_TO_DOMESTIC_BATCH = True
CLUB_DAY_BATCH_LOG = []         # 카라바오컵 배치 기록(실험 집계용): 연·주·배정한 시점의 현재 주·같은 배치 국내컵 경기 수
#   (다) [2026-12-13 실험 ②(다)] 같은 배치에서 팀을 공유해 이어진 경기 묶음에 국내컵과 카라바오컵이 함께 있으면, 그 묶음만
#        한꺼번에 탐색해 날짜를 정한다 — 카라바오컵이 아닌 경기는 전부 자기 가능일 안에서 배정(국내컵 우선 유지), 그 안에서
#        카라바오컵 경기를 가장 많이 배정하는 조합, 같으면 원래 요일 순서에 가까운 조합. 해가 없거나 묶음이 커서 탐색 한도를
#        넘으면 예전처럼 순차 배정. [재현] 2004년 36주: FA컵 8강 3경기 + 카라바오컵 4강 2경기가 한 묶음 — 순차 배정은 4강 하나를
#        잃었지만 함께 놓으면 다섯 경기 모두 배정되는 조합이 5개 있었다.
CARABAO_COMPONENT_SEARCH = True
CARABAO_COMPONENT_NODE_LIMIT = 50000
CLUB_DAY_COMPONENT_LOG = []     # 묶음 탐색 기록(실험 집계용)
#   (라) [2026-12-13 카라바오컵 최종 설계 4번, 신민용 확정] 16·18주(카라바오컵 32강·16강 = 유럽대항전 플레이오프·16강 1차전 주)
#        카라바오컵 경기는 그 주 유럽대항전 경기가 만들어지는 배치(15주 끝·17주 끝 — 주 전환 뒤 현재 주 = W)까지 날짜를 미룬다.
#        예전엔 W−2주 끝 배치에서 먼저 날짜를 받아, 한 배치 뒤에 생긴 유럽대항전 경기의 날을 막았다(B안 실측 16·18주 충돌).
#        그 배치에서는 위 (다) 묶음 탐색에 유럽대항전을 넣는다 — 우선순위 국내컵 > 유럽대항전 > 카라바오컵: 카라바오컵이 아닌
#        경기는 전부 자기 가능일 안에서 배정하고, 그 안에서 카라바오컵 경기를 가장 많이 배정하는 조합. 해가 없거나 한도를 넘으면
#        예전처럼 순차 배정. 카라바오컵 참가팀·대진·라운드 주는 바꾸지 않는다(날짜를 정하는 시점·방법만).
CARABAO_EURO_JOINT = True
_EURO_COMPS = ("챔피언스", "유로파", "컨퍼런스")


def _carabao_euro_weeks():
    """카라바오컵 라운드 중 유럽대항전 토너먼트 주와 겹치는 주(32강·16강) — 라운드 주는 carabao_engine 한 곳에서 읽는다."""
    try:
        from competition import carabao_engine as _KE
        return {_KE.CARABAO_WEEK["32강"], _KE.CARABAO_WEEK["16강"]}
    except Exception:
        return set()
_ENG_DOM_WEEKS_CACHE = {}


def _eng_domestic_round_weeks(conn, year):
    """[실험 ②] 그 해 잉글랜드 국내컵 라운드 주 — DB 대진 계획(bracket_plan)이 있으면 그 라운드 주, 없으면 칸 정의
    (cup_bracket_plan.H1_WEEKS_6 + h2_weeks_for_year)."""
    if year in _ENG_DOM_WEEKS_CACHE:
        return _ENG_DOM_WEEKS_CACHE[year]
    wks = set()
    try:
        row = conn.execute("""SELECT t.bracket_plan FROM cup_tournaments t JOIN countries c ON c.id=t.country_id
                              WHERE t.year=? AND c.name='잉글랜드'""", (year,)).fetchone()
        if row and row[0]:
            import json as _json
            wks = {st["week"] for st in _json.loads(row[0])["plan"]["steps"] if st.get("week")}
    except Exception:
        wks = set()
    if not wks:
        try:
            from competition import cup_bracket_plan as _cbp
            wks = set(_cbp.H1_WEEKS_6) | set(_cbp.h2_weeks_for_year(year))
        except Exception:
            wks = set()
        return wks          # 계획이 아직 없을 때의 칸 정의는 캐시하지 않는다(5주 생성 뒤 실제 계획으로 바뀜)
    _ENG_DOM_WEEKS_CACHE[year] = wks
    return wks
CLUB_DAY_LOOKAHEAD_LOG = []     # 규칙 때문에 날짜가 바뀐 경기(실험 집계용)
_LOOKAHEAD_TABLES = (("cl_matches", "cl_entries", "cl_tournaments"), ("el_matches", "el_entries", "el_tournaments"),
                     ("ecl_matches", "ecl_entries", "ecl_tournaments"))

_BUSY_TABLES = (
    ("cup_matches", "cup_tournaments"),
    ("lower_cup_matches", "lower_cup_tournaments"),
    ("cl_matches", "cl_tournaments"),
    ("el_matches", "el_tournaments"),
    ("ecl_matches", "ecl_tournaments"),
    ("domestic_sc_matches", "domestic_sc_tournaments"),
    ("po_matches", "po_tournaments"),
    ("cwc_matches", "cwc_tournaments"),
    # [2026-10 추가, 3단계 점검] 대륙 슈퍼컵(29주) — 빠져 있어서 그 주변 컵 경기 배정이
    # 슈퍼컵 경기일을 못 봤다. 날짜는 super_cup_engine이 정하므로 '고정' 일정으로 본다.
    ("sc_matches", "sc_tournaments"),
    # [2026-12-12 신설] 카라바오컵(잉글랜드 리그컵) — 날짜 확정 대상 컵(아래 only_fixed에서 뺀다).
    ("carabao_matches", "carabao_tournaments"),
)


def club_cup_day_assign_enabled() -> bool:
    import constants as _C
    return bool(getattr(_C, "CLUB_CUP_DAY_ASSIGN_ENABLED", False))


def club_busy_days(conn, year, week, team_ids, span=1, only_fixed=False, exclude=()):
    """team_ids가 week 주변(week-span ~ week+span 주)에 가진 '날짜가 있는 모든 클럽
    경기일'을 {team_id: set(day)}로 돌려준다(리그 + 위 _BUSY_TABLES).
    exclude: 빼고 볼 경기 표 이름(예: 대륙 슈퍼컵이 자기 경기일을 정할 때 "sc_matches")."""
    ids = [t for t in {t for t in team_ids if t}]
    out = {t: set(s) for t, s in league_day_map(conn, year, week, ids, span=span).items()}
    if not ids or not year:
        return out
    idset = set(ids)
    lo = (week - 1 - span) * DAYS_PER_WEEK + 1
    hi = (week + span) * DAYS_PER_WEEK
    for mt, tt in _BUSY_TABLES:
        # only_fixed: 날짜 확정 대상 컵(국내컵·3·4부컵·대륙대항전)은 빼고 '고정' 일정만 —
        # 실패 사유 '하한'(리그 등 고정 일정만으로도 불가능) 판정용.
        if only_fixed and mt in ("cup_matches", "lower_cup_matches", "cl_matches", "el_matches", "ecl_matches",
                                 "carabao_matches"):
            continue
        if mt in exclude:
            continue
        for i in range(0, len(ids), 400):
            chunk = ids[i:i + 400]
            ph = ",".join("?" * len(chunk))
            try:
                rows = conn.execute(
                    f"""SELECT m.home_team_id, m.away_team_id, m.day FROM {mt} m
                        JOIN {tt} t ON t.id = m.tournament_id
                        WHERE t.year=? AND m.day BETWEEN ? AND ?
                          AND (m.home_team_id IN ({ph}) OR m.away_team_id IN ({ph}))""",
                    (year, lo, hi, *chunk, *chunk)).fetchall()
            except Exception:
                rows = []   # 표가 없는 구형 세이브
            for h, a, d in rows:
                if not d:
                    continue
                if h in idset:
                    out.setdefault(h, set()).add(d)
                if a in idset:
                    out.setdefault(a, set()).add(d)
    return out


def _cont_week_set():
    try:
        from competition import champions_engine as _cl
        wks = set(range(_cl.CL_LEAGUE_WEEKS[0], _cl.CL_LEAGUE_WEEKS[1] + 1))
        for _v in _cl.CL_ROUND_LEG_WEEKS.values():
            wks.update(_v)
        return wks
    except Exception:
        return set()


def _lookahead_ctx(conn, year, week, teams):
    """[실험 ②-나 보완] 이 배치 팀들의 '이번 주·다음 주 필요 경기' 재료.
    반환: (pend {team: {주}} — 살아 있는데 그 주 유럽대항전 경기가 아직 없는 팀,
           nxt [(home, away, 주, 유럽대항전 여부)] — 다음 주에 만들어졌는데 날짜 없는 이 팀들의 경기,
           extra {team: set(day)} — 다음 주 평가용으로 W~W+2주 경기일)"""
    cw = _cont_week_set()
    weeks = [w for w in (week, week + 1) if w in cw]
    pend, nxt = {}, []
    if not teams or not year:
        return pend, nxt, {}
    if weeks:
        alive, has = set(), {w: set() for w in weeks}
        for mt, et, tt in _LOOKAHEAD_TABLES:
            try:
                alive.update(r[0] for r in conn.execute(
                    f"""SELECT e.team_id FROM {et} e JOIN {tt} t ON t.id=e.tournament_id
                        WHERE t.year=? AND t.status!='done' AND e.alive=1""", (year,)))
                for h, a, w in conn.execute(
                        f"""SELECT m.home_team_id, m.away_team_id, m.week FROM {mt} m JOIN {tt} t ON t.id=m.tournament_id
                            WHERE t.year=? AND m.week IN ({",".join("?" * len(weeks))})""", (year, *weeks)):
                    has[w].update((h, a))
            except Exception:
                continue
        for t in teams & alive:
            ws_ = {w for w in weeks if t not in has[w]}
            if ws_:
                pend[t] = ws_
    cont_tabs = {mt for mt, _e, _t in _LOOKAHEAD_TABLES}
    for _comp, mt, tt, active in _PENDING_TABLES:
        try:
            for h, a in conn.execute(
                    f"""SELECT m.home_team_id, m.away_team_id FROM {mt} m JOIN {tt} t ON t.id=m.tournament_id
                        WHERE {active} AND t.year=? AND m.week=? AND (m.day IS NULL OR m.day=0) AND m.home_score<0""",
                    (year, week + 1)):
                if h in teams or a in teams:
                    nxt.append((h, a, week + 1, mt in cont_tabs))
        except Exception:
            continue
    ids = set(teams) | {x for h, a, _w, _c in nxt for x in (h, a)}
    extra = club_busy_days(conn, year, week + 1, ids) if (pend or nxt) else {}
    return pend, nxt, extra


# ─────────────────────────────────────────────────────────────────────────────
# [2026-12-13 신설 — 카라바오컵 최종 설계 5번, 신민용 확정] 리그 경기 날짜 조정(전 나라·전 부수 같은 규칙).
#   컵·3·4부컵·유럽대항전·카라바오컵 경기를 그 주 어느 날에 놓아도 양 팀 기존 경기와 2일(MIN_MATCH_DAY_GAP) 간격이 안 될 때만,
#   실패로 처리하기 전에 '그 후보일을 막는 리그 경기 하나'(두 팀 중 한 팀의 경기)를 원래 날짜 ±1·±2·±3일 순서로 옮겨 본다.
#   조건(하나라도 어기면 그 이동은 하지 않는다 — 옮기기 전에 전부 검사하므로 "옮겼다가 되돌리는" 경우가 생기지 않는다):
#     · 대진·홈원정은 그대로(날짜·주 칸만 바꾼다). 원래 날짜 기준 ±3일 이내, 이미 지난 날·오늘 경기는 옮기지 않는다.
#     · 옮긴 날: A매치 금지일 아님, 같은 반기(상반기 리그 시작일~168일 / 197~300일) 안, 리그 시작일 이후.
#     · 그 리그 경기의 두 팀 모두: 옮긴 날이 다른 모든 경기(리그·모든 컵·유럽대항전·슈퍼컵·승강PO, 이 배치에서 방금 정한 날짜
#       포함)와 2일 이상 간격, 그 주 리그 경기 3경기 이하(LEAGUE_MAX_MATCHES_PER_WEEK).
#     · 군 리그(토요일 고정)·시즌 마지막 라운드(그 리그 마지막 날 — 전 구단 동시)는 옮기지 않는다.
#     · 이미 날짜가 정해진 컵·유럽대항전 경기는 건드리지 않는다. 후보일을 막는 경기가 리그 경기 하나가 아니면(컵 경기이거나
#       두 경기 이상) 옮기지 않는다.
#   옮길 수 없으면 억지로 옮기지 않고 예전처럼 실패로 남긴다(CLUB_DAY_ASSIGN_LOG에 shift="불가"). 옮기면 LEAGUE_SHIFT_LOG에
#   (경기, 원래 날짜, 새 날짜, 이유)를 남긴다. 기존에 문제가 없던 경기(가능일이 있는 경기)에서는 절대 동작하지 않는다.
LEAGUE_DAY_SHIFT_ENABLED = True
LEAGUE_SHIFT_MAX = 3
LEAGUE_SHIFT_LOG = []


def init_league_shift_table(c):
    """옮긴 리그 경기의 원래 날짜·현재 날짜·이유(세이브에 남는다). 한 경기를 두 번 옮기더라도 ±3일은 '원래 날짜' 기준이다."""
    c.execute("""CREATE TABLE IF NOT EXISTS league_day_shifts(
        year INTEGER, match_id INTEGER, league_id INTEGER, orig_day INTEGER, cur_day INTEGER,
        n_moves INTEGER DEFAULT 1, reason TEXT DEFAULT '', PRIMARY KEY(year, match_id))""")


def _shift_orig_day(conn, year, mid, d0):
    try:
        r = conn.execute("SELECT orig_day FROM league_day_shifts WHERE year=? AND match_id=?", (year, mid)).fetchone()
    except Exception:
        return d0
    return r[0] if r else d0


def _league_shift_for(conn, year, week, h, a, busy, cand_days, cur_day, pending=None):
    """위 블록 주석. 성공하면 (후보일, 이동 기록 dict)를 돌려주고 DB의 리그 경기 날짜·주를 바꾼다. 실패면 None.

    [2026-12-13 보완, 10시즌 재검증 2001년 바레인 실측] pending = 같은 배치에서 아직 날짜가 없는 다른 경기들
    [(home, away), ...]. 리그 경기를 옮기면 그 리그 경기의 상대 팀(이번 컵 경기와 무관한 팀)이 같은 배치에서
    치러야 할 컵 경기의 유일한 가능일을 빼앗을 수 있다 — 실측: 6535 컵 경기를 위해 6527의 리그 경기를 251→250일로
    옮기자, 6527의 같은 주 국내컵(6534전)이 쓸 수 있던 유일한 날 249일이 막혀 247·248일 이틀 연속이 생겼다.
    그래서 이동 뒤 pending 경기 중 이동한 팀이 낀 경기가 (이동 전엔 가능일이 있었는데) 가능일 0이 되면 그 이동은 하지 않는다."""
    from constants import (MIN_MATCH_DAY_GAP, is_club_blackout_day, CLUB_SEASON_END_DAY, WINTER_OFFER_START_DAY,
                           LEAGUE_SECOND_HALF_START_DAY, LEAGUE_MAX_MATCHES_PER_WEEK, day_to_week)
    # [2026-12-24 성능] 아래 match_results 조회의 +year·+day는 오타가 아니다 — 첫 시즌엔 통계가 없어 SQLite가 연도 인덱스로 그 해
    # 경기 20만 줄을 매번 훑었다. +를 붙이면 그 칸의 인덱스를 안 쓰고 날짜·리그·팀 인덱스로 찾는다(결과는 같다).
    ts = [t for t in (h, a) if t]
    plans = []
    for c in cand_days:
        conf = [(t, x) for t in ts for x in busy.get(t, ()) if abs(c - x) < MIN_MATCH_DAY_GAP]
        days_ = {x for _t, x in conf}
        if len(days_) != 1:
            continue
        x = next(iter(days_))
        rows = conn.execute(
            """SELECT id, league_id, home_team_id, away_team_id, day FROM match_results
               WHERE +year=? AND day=? AND home_score<0 AND (home_team_id IN (%s) OR away_team_id IN (%s))"""
            % (",".join("?" * len(ts)), ",".join("?" * len(ts))), (year, x, *ts, *ts)).fetchall()
        if len(rows) != 1:
            continue                       # 그 날을 막는 게 리그 경기 하나가 아님 — 옮기지 않는다
        # 그 날 막힌 팀이 전부 그 리그 경기의 팀이어야 한다(다른 팀이 같은 날 컵 경기로 막혀 있으면 리그를 옮겨도 안 풀린다)
        if not {t for t, _x in conf} <= {rows[0][2], rows[0][3]}:
            continue
        plans.append((c, rows[0]))
    if not plans:
        return None
    try:
        from military_service import military_legs_for_league as _mil
    except Exception:
        _mil = lambda _l: None
    # 내 팀 경기는 화면에 이미 고정해 둔 일정(하루씩 진행 모드의 7일 묶음 — season_state.locked_sched) 안의 날로/날에서
    # 옮기지 않는다 — 고정된 "경기" 칸과 실제 경기일이 어긋나지 않게. 고정 일정 밖의 날이면 다른 팀과 같은 규칙.
    my_tid, lock_max = 0, 0
    try:
        import json as _json
        st_ = conn.execute("SELECT step_mode, locked_sched FROM season_state WHERE id=1").fetchone()
        if st_ and st_[0] and st_[1]:
            lock_max = max((int(x[0]) for x in _json.loads(st_[1]) if x), default=0)
        r_ = conn.execute("SELECT current_team_id FROM my_player WHERE id=1").fetchone()
        my_tid = (r_[0] or 0) if r_ else 0
    except Exception:
        pass
    for k in range(1, LEAGUE_SHIFT_MAX + 1):
        for c, (mid, lid, p, q, d0) in plans:
            if d0 <= cur_day or _mil(lid):
                continue
            od = _shift_orig_day(conn, year, mid, d0)   # 이미 한 번 옮긴 경기면 처음 날짜 기준으로 ±3일
            _mine = bool(my_tid) and my_tid in (p, q)
            last = conn.execute("SELECT MAX(day) FROM match_results WHERE league_id=? AND +year=?", (lid, year)).fetchone()[0]
            if d0 == last:
                continue                   # 시즌 마지막 라운드(전 구단 동시)
            first = conn.execute("SELECT MIN(day) FROM match_results WHERE league_id=? AND +year=?", (lid, year)).fetchone()[0]
            first_half = d0 < WINTER_OFFER_START_DAY
            lo, hi = (first, WINTER_OFFER_START_DAY - 1) if first_half else (LEAGUE_SECOND_HALF_START_DAY, CLUB_SEASON_END_DAY)
            for nd in (d0 + k, d0 - k):
                if nd <= cur_day or nd < lo or nd > hi or nd >= last or is_club_blackout_day(nd, year):
                    continue
                if abs(nd - od) > LEAGUE_SHIFT_MAX:
                    continue
                if _mine and lock_max and (d0 <= lock_max or nd <= lock_max):
                    continue
                nw = day_to_week(nd)
                pq = (p, q)
                bd = club_busy_days(conn, year, nw, pq, span=1)
                ok = True
                for t in pq:
                    s_ = set(bd.get(t, ())) | set(busy.get(t, ()))
                    s_.discard(d0)
                    if t in ts:
                        s_.add(c)          # 이 배치에서 놓을 컵 경기
                    if any(abs(nd - y) < MIN_MATCH_DAY_GAP for y in s_):
                        ok = False
                        break
                    n_wk = conn.execute(
                        """SELECT COUNT(*) FROM match_results WHERE +year=? AND id<>? AND +day BETWEEN ? AND ?
                           AND (home_team_id=? OR away_team_id=?)""",
                        (year, mid, (nw - 1) * DAYS_PER_WEEK + 1, nw * DAYS_PER_WEEK, t, t)).fetchone()[0]
                    if n_wk + 1 > LEAGUE_MAX_MATCHES_PER_WEEK:
                        ok = False
                        break
                if not ok:
                    continue
                # 컵 경기 후보일 c가 이제 양 팀 모두와 2일 이상 떨어지는가(옮긴 날 포함)
                for t in ts:
                    s_ = set(busy.get(t, ()))
                    s_.discard(d0)
                    if t in pq:
                        s_.add(nd)
                    if any(abs(c - y) < MIN_MATCH_DAY_GAP for y in s_):
                        ok = False
                        break
                if not ok:
                    continue
                # [2026-12-13 보완] 같은 배치의 아직 날짜 없는 경기 중 이동한 팀(또는 이번 컵 팀)이 낀 경기가 가능일을 잃지 않는가
                if pending:
                    def _room(t2s, moved):
                        n_ = 0
                        for c2 in cand_days:
                            good = True
                            for t2 in t2s:
                                b2 = set(busy.get(t2, ()))
                                if moved:
                                    if t2 in pq:
                                        b2.discard(d0)
                                        b2.add(nd)
                                    if t2 in ts:
                                        b2.add(c)
                                if any(abs(c2 - y) < MIN_MATCH_DAY_GAP for y in b2):
                                    good = False
                                    break
                            if good:
                                n_ += 1
                        return n_

                    for h2, a2 in pending:
                        t2s = [t2 for t2 in (h2, a2) if t2]
                        if not (set(t2s) & set(pq)):
                            continue           # 리그 이동과 무관한 경기(이번 컵 팀만 낀 경기는 이동 없이도 c를 잃는다)
                        if _room(t2s, False) > 0 and _room(t2s, True) == 0:
                            ok = False
                            break
                    if not ok:
                        continue
                conn.execute("UPDATE match_results SET day=?, week=? WHERE id=?", (nd, nw, mid))
                try:
                    init_league_shift_table(conn)
                    conn.execute("""INSERT INTO league_day_shifts(year, match_id, league_id, orig_day, cur_day, n_moves, reason)
                                    VALUES(?,?,?,?,?,1,?) ON CONFLICT(year, match_id)
                                    DO UPDATE SET cur_day=excluded.cur_day, n_moves=n_moves+1,
                                                  reason=reason || ' / ' || excluded.reason""",
                                 (year, mid, lid, od, nd, f"{week}주 {h}-{a} 컵 경기 {c}일"))
                except Exception as _e:
                    print("[LEAGUE-SHIFT] 기록 실패(이동은 유지):", _e, flush=True)
                invalidate_league_day_map_cache()
                bump_match_day_generation()
                for t in pq:
                    if t in busy:
                        busy[t].discard(d0)
                        busy[t].add(nd)
                rec = dict(year=year, week=week, match_id=mid, league_id=lid, home=p, away=q, from_day=d0, to_day=nd, orig_day=od,
                           cup_home=h, cup_away=a, cup_day=c)
                LEAGUE_SHIFT_LOG.append(rec)
                return c, rec
    return None


def assign_club_match_days(conn, year, week, pairs, comp, offsets=(2, 5, 3, 4, 1, 6, 0),
                           default_offset=2, comps=None):
    """한 배치(같은 주차 라운드)의 경기 [(home, away), ...]에 날짜를 정해 같은
    순서의 리스트로 돌려준다. 위 블록 주석 참고. offsets는 후보 요일 우선순위
    (국내컵·대륙대항전은 _week_intl_cl_day와 같은 순서, 3·4부컵은 자기 순서)."""
    from constants import MIN_MATCH_DAY_GAP, is_club_blackout_day, CLUB_SEASON_END_DAY
    ws = (week - 1) * DAYS_PER_WEEK + 1
    # 클럽 시즌 마지막 주(43주)의 301일은 시즌 종료일(300일) 뒤라 후보에서 뺀다 —
    # 승강 PO(302일~)가 나중에 생겨도 하루 차이로 붙지 않게(2026-10 실측 1~2건/시즌).
    _last_ok = CLUB_SEASON_END_DAY if week == (CLUB_SEASON_END_DAY - 1) // DAYS_PER_WEEK + 1 else None

    def _unavailable(cand):
        return is_club_blackout_day(cand, year) or (_last_ok is not None and cand > _last_ok)
    teams = {t for p in pairs for t in p if t}
    busy = club_busy_days(conn, year, week, teams)
    before = {t: set(s) for t, s in busy.items()}          # 이 배치 전까지 정해진 모든 경기
    base = club_busy_days(conn, year, week, teams, only_fixed=True)   # 고정 일정만

    def _feasible(h, a, b):
        res = []
        for off in offsets:
            cand = ws + off
            if _unavailable(cand):
                continue
            ok = True
            for t in (h, a):
                if t and any(abs(cand - x) < MIN_MATCH_DAY_GAP for x in b.get(t, ())):
                    ok = False
                    break
            if ok:
                res.append(cand)
        return res

    order = sorted(range(len(pairs)), key=lambda i: (len(_feasible(*pairs[i], busy)), i))
    _blk = {}
    if CARABAO_DEFER_TO_DOMESTIC_BATCH and comps and "카라바오컵" in comps and "국내컵" in comps:
        # [실험 ②(나)] 같은 팀의 국내컵 경기가 같은 배치에 있으면 그 카라바오컵 경기는 그 국내컵 경기들 뒤로(나머지 순서 유지)
        _blk = {i: {j for j in range(len(pairs)) if comps[j] == "국내컵" and ({pairs[j][0], pairs[j][1]} & {pairs[i][0], pairs[i][1]} - {None, 0})}
                for i in range(len(pairs)) if comps[i] == "카라바오컵"}
        _placed, _res, _wait = set(), [], []
        for i in order:
            if _blk.get(i) and not _blk[i] <= _placed:
                _wait.append(i)
            else:
                _res.append(i); _placed.add(i)
            moved = True
            while moved:
                moved = False
                for w_ in list(_wait):
                    if _blk[w_] <= _placed:
                        _wait.remove(w_); _res.append(w_); _placed.add(w_); moved = True
        order = _res + _wait
    _pend, _nxt, _extra = (_lookahead_ctx(conn, year, week, teams) if CLUB_DAY_CONT_LOOKAHEAD else ({}, [], {}))

    def _cand_days(w):
        s0 = (w - 1) * DAYS_PER_WEEK + 1
        return [s0 + off for off in offsets
                if not is_club_blackout_day(s0 + off, year) and s0 + off <= CLUB_SEASON_END_DAY]

    def _days_of(t, tent):
        b = set(busy.get(t, ())) | set(_extra.get(t, ()))
        if t in tent:
            b.add(tent[t])
        return b

    def _avail(ts, w, tent):
        bs = [_days_of(t, tent) for t in ts if t]
        return sum(1 for c in _cand_days(w) if all(abs(c - x) >= MIN_MATCH_DAY_GAP for b in bs for x in b))

    def _lookahead_score(i, h, a, cand):
        """후보일 cand에 이 경기를 놓았을 때 필요 경기들의 남는 날(위 블록 주석의 비교 순서)."""
        tent = {t: cand for t in (h, a) if t}
        known = []
        for j, (h2, a2) in enumerate(pairs):            # 같은 배치에서 아직 날짜 없는 이 팀들의 경기(이번 주)
            if j != i and days[j] is None and ({h2, a2} & {h, a}):
                known.append(_avail((h2, a2), week, tent))
        for h2, a2, w2, _c in _nxt:                       # 다음 주에 만들어졌는데 날짜 없는 이 팀들의 경기
            if {h2, a2} & {h, a}:
                known.append(_avail((h2, a2), w2, tent))
        unknown = [_avail((t,), w2, tent) for t in (h, a) if t in _pend for w2 in sorted(_pend[t])]
        return (sum(1 for x in known if x > 0), sum(1 for x in unknown if x > 0), sum(known), sum(unknown))

    def _has_cont_need(i, h, a):
        if any(t in _pend for t in (h, a)):
            return True
        if any(c and ({h2, a2} & {h, a}) for h2, a2, _w, c in _nxt):
            return True
        _cont = {"챔피언스", "유로파", "컨퍼런스"}
        return bool(comps) and any(j != i and days[j] is None and comps[j] in _cont and ({pairs[j][0], pairs[j][1]} & {h, a})
                                   for j in range(len(pairs)))
    days = [None] * len(pairs)
    # [2026-10 신민용 확정] 군팀끼리의 경기(국군컵)는 무조건 수요일 — 군 리그가 토요일(+국군컵 없는 주
    # 수요일)에만 열리도록 짜여 있어 겹치지 않는다. 군인은 A매치 소집이 없어 금지 기간도 보지 않는다.
    try:
        from military_service import get_military_team_ids
        from constants import MILITARY_MIDWEEK_DOW
        _mil = get_military_team_ids(conn)
    except Exception:
        _mil = frozenset()
    if _mil:
        for i in list(order):
            h, a = pairs[i]
            if h in _mil and a in _mil:
                days[i] = ws + MILITARY_MIDWEEK_DOW
                for t in (h, a):
                    busy.setdefault(t, set()).add(days[i])
        order = [i for i in order if days[i] is None]
    _joint_dom = CARABAO_DEFER_TO_DOMESTIC_BATCH and bool(comps) and "국내컵" in comps
    _joint_euro = (CARABAO_EURO_JOINT and bool(comps) and week in _carabao_euro_weeks()
                   and any(c in _EURO_COMPS for c in comps))   # [4번 (라)] 16·18주 배치만
    if CARABAO_COMPONENT_SEARCH and comps and "카라바오컵" in comps and (_joint_dom or _joint_euro):
        # [실험 ②(다)] 팀을 공유해 이어진 묶음(union-find) 중 국내컵·카라바오컵이 함께 있는 묶음만 동시 탐색
        _par = {}

        def _fd(x):
            _par.setdefault(x, x)
            r = x
            while _par[r] != r:
                r = _par[r]
            return r
        for i in order:
            _par.setdefault(("m", i), ("m", i))
            for t in pairs[i]:
                if t:
                    ra, rb = _fd(("m", i)), _fd(("t", t))
                    if ra != rb:
                        _par[ra] = rb
        _grp = collections.defaultdict(list)
        for i in order:
            _grp[_fd(("m", i))].append(i)
        for _g in _grp.values():
            _has_dom = _joint_dom and any(comps[i] == "국내컵" for i in _g)
            _has_euro = _joint_euro and any(comps[i] in _EURO_COMPS for i in _g)
            if not (any(comps[i] == "카라바오컵" for i in _g) and (_has_dom or _has_euro)):
                continue
            if _has_euro:
                # [4번 (라)] 우선순위 국내컵 > (그 밖의 컵) > 유럽대항전 > 카라바오컵 — 앞 경기부터 자기 가능일의 원래 요일 순서로
                _prio = {"국내컵": 0, "카라바오컵": 3}
                _vars = sorted(_g, key=lambda i: (_prio.get(comps[i], 2 if comps[i] in _EURO_COMPS else 1), order.index(i)))
            else:   # 국내컵 묶음 — 예전 (다)와 같은 순서
                _vars = [i for i in _g if comps[i] != "카라바오컵"] + [i for i in _g if comps[i] == "카라바오컵"]
            _dom = {i: _feasible(*pairs[i], busy) for i in _vars}
            if any(not _dom[i] for i in _vars if comps[i] != "카라바오컵"):
                CLUB_DAY_COMPONENT_LOG.append(dict(year=year, week=week, size=len(_vars), result="국내컵 가능일 없음 — 순차 배정"))
                continue
            _ncb = sum(1 for i in _vars if comps[i] == "카라바오컵")
            _best = [-1, None]; _nodes = [0]; _cur = {}

            def _ok(i, d):
                ti = {pairs[i][0], pairs[i][1]} - {None, 0}
                return all(abs(d - dj) >= MIN_MATCH_DAY_GAP for j, dj in _cur.items()
                           if dj is not None and ({pairs[j][0], pairs[j][1]} & ti))

            def _dfs(k, got):
                _nodes[0] += 1
                if _nodes[0] > CARABAO_COMPONENT_NODE_LIMIT:
                    return
                rem = sum(1 for i in _vars[k:] if comps[i] == "카라바오컵")
                if got + rem <= _best[0]:
                    return
                if k == len(_vars):
                    _best[0], _best[1] = got, dict(_cur)
                    return
                i = _vars[k]
                for d in _dom[i]:
                    if _ok(i, d):
                        _cur[i] = d
                        _dfs(k + 1, got + (comps[i] == "카라바오컵"))
                        del _cur[i]
                        if _best[0] == _ncb:
                            return
                if comps[i] == "카라바오컵":
                    _cur[i] = None
                    _dfs(k + 1, got)
                    del _cur[i]
            _dfs(0, 0)
            if _best[1] is None:
                CLUB_DAY_COMPONENT_LOG.append(dict(year=year, week=week, size=len(_vars), nodes=_nodes[0],
                                                   result="해 없음/탐색 한도 — 순차 배정"))
                continue
            for i, d in _best[1].items():
                if d is not None:
                    days[i] = d
                    for t in pairs[i]:
                        if t:
                            busy.setdefault(t, set()).add(d)
            CLUB_DAY_COMPONENT_LOG.append(dict(year=year, week=week, size=len(_vars), nodes=_nodes[0], carabao=_ncb,
                                               carabao_ok=_best[0], result="동시 탐색",
                                               euro=sum(1 for i in _vars if comps[i] in _EURO_COMPS)))
        order = [i for i in order if days[i] is None]
    for i in order:
        h, a = pairs[i]
        f = _feasible(h, a, busy)
        _deps = ([k for k, bl in _blk.items() if i in bl and days[k] is None]
                 if (CARABAO_DEFER_TO_DOMESTIC_BATCH and comps and comps[i] == "국내컵" and _blk) else [])
        if f and _deps and len(f) > 1:
            # [실험 ②(나)] 같은 팀 카라바오컵 경기가 남아 있으면 그 경기들의 가능일이 가장 많이 남는 날(같으면 원래 순서)
            def _dep_room(c):
                saved = {t: set(busy.get(t, ())) for t in (h, a) if t}
                for t in saved:
                    busy.setdefault(t, set()).add(c)
                r = [len(_feasible(*pairs[k], busy)) for k in _deps]
                for t, b in saved.items():
                    busy[t] = b
                return (sum(1 for x in r if x > 0), sum(r))
            d = max(f, key=lambda c: (_dep_room(c), -f.index(c)))
            if d != f[0]:
                CLUB_DAY_LOOKAHEAD_LOG.append(dict(comp=(comps[i] if comps else comp), year=year, week=week,
                                                   home=h, away=a, day=d, default=f[0], why="국내컵→같은팀카라바오"))
        elif f:
            d = f[0]
            if len(f) > 1 and (_pend or _nxt) and _has_cont_need(i, h, a):
                # [실험 ②-나 보완] 이번 주·다음 주 필요 경기들의 남는 날이 가장 많은 날(같으면 원래 요일 순서)
                d = max(f, key=lambda c: (_lookahead_score(i, h, a, c), -f.index(c)))
                if d != f[0]:
                    CLUB_DAY_LOOKAHEAD_LOG.append(dict(comp=(comps[i] if comps else comp), year=year, week=week,
                                                       home=h, away=a, day=d, default=f[0]))
        else:
            # [5번] 가능일이 없을 때만 — 그 날을 막는 리그 경기 하나를 ±1~3일 옮겨 본다(위 _league_shift_for 주석)
            _sh = None
            if LEAGUE_DAY_SHIFT_ENABLED:
                try:
                    from game_engine import get_state as _gs
                    _cur = (_gs() or {}).get("current_day") or 0
                except Exception:
                    _cur = 0
                _sh = _league_shift_for(conn, year, week, h, a, busy,
                                        [ws + off for off in offsets if not _unavailable(ws + off)], _cur,
                                        pending=[pairs[j] for j in range(len(pairs)) if j != i and days[j] is None])
            if _sh is not None:
                d = _sh[0]
                days[i] = d
                for t in (h, a):
                    if t:
                        busy.setdefault(t, set()).add(d)
                continue
            best_dist, d = -1, None
            for off in offsets:
                cand = ws + off
                if _unavailable(cand):
                    continue
                dist = min((abs(cand - x) for t in (h, a) if t for x in busy.get(t, ())), default=99)
                if dist > best_dist:
                    best_dist, d = dist, cand
            if d is None:
                # [2026-10] 그 주가 통째로 금지일이면 기본 요일도 금지일 — 금지 구간 다음 날로.
                from constants import first_open_club_day
                d = first_open_club_day(ws + default_offset, year)
            CLUB_DAY_ASSIGN_LOG.append(dict(
                comp=(comps[i] if comps else comp), year=year, week=week, day=d, home=h, away=a,
                dist=best_dist, shift=("불가" if LEAGUE_DAY_SHIFT_ENABLED else "꺼짐"),
                reason=("하한" if not _feasible(h, a, base)
                        else ("먼저정한컵" if not _feasible(h, a, before) else "동시배정"))))
        days[i] = d
        for t in (h, a):
            if t:
                busy.setdefault(t, set()).add(d)
    bump_match_day_generation()
    return days


_PENDING_TABLES = (
    ("국내컵", "cup_matches", "cup_tournaments", "t.status='active'"),
    ("3·4부컵", "lower_cup_matches", "lower_cup_tournaments", "t.status='active'"),
    ("챔피언스", "cl_matches", "cl_tournaments", "t.status!='done'"),
    ("유로파", "el_matches", "el_tournaments", "t.status!='done'"),
    ("컨퍼런스", "ecl_matches", "ecl_tournaments", "t.status!='done'"),
    # [2026-12-12 신설] 카라바오컵 — 맨 뒤에 둔다(같은 배치 안 기존 대회 경기들의 순서는 그대로).
    ("카라바오컵", "carabao_matches", "carabao_tournaments", "t.status='active'"),
)


def assign_pending_club_cup_days():
    """[2026-12-13 감쌈, 신민용 확정 — 대륙 슈퍼컵 단판] 컵·대륙대항전 배치(_assign_pending_club_cup_days_core)를 끝낸
    뒤, 같은 배치 범위(현재 주 + 1)에 들어온 단판 대륙 슈퍼컵 경기 날짜를 정한다(super_cup_engine.assign_pending_sc_days —
    같은 주 다른 대회 날짜가 다 정해진 뒤라 리그 이동이 다른 경기 여지를 줄이지 않는다). 반환: 컵·대륙대항전 배정 수(예전과 같음)."""
    n = _assign_pending_club_cup_days_core()
    if club_cup_day_assign_enabled():
        try:
            from competition import super_cup_engine as _SCE
            if _SCE.SC_ONE_MATCH:
                _SCE.assign_pending_sc_days()
        except Exception as e:
            print(f"[SC-DAY] 단판 슈퍼컵 날짜 배정 실패(건너뜀): {e}")
    return n


def _assign_pending_club_cup_days_core():
    """[2026-10 신설, 3단계] 진행 중인 국내컵·3·4부컵·챔스·유로파·컨퍼런스에서
    '날짜가 아직 없는(0/NULL) 미진행 경기'를 모아, 연도·주차별로 대회를 가리지 않고
    한꺼번에 assign_club_match_days로 날짜를 확정·저장한다(측정 C와 같은 방식 —
    같은 주에 국내컵과 3·4부컵을 둘 다 치르는 팀도 한 배치 안에서 '가능한 날이
    적은 경기부터' 정해진다). 라운드를 만드는 쪽은 날짜를 비워 두기만 하고,
    game_engine이 주 처리·주 전환이 끝날 때마다 이 함수를 부른다. 다음 라운드는
    항상 이전 라운드가 끝난 주의 마지막 날에 생기므로(국내컵·3·4부컵 모두),
    그 주 안의 모든 대회 경기가 같은 호출에서 함께 배정된다. 꺼져 있으면 아무것도
    안 한다. 반환: 날짜를 정한 경기 수."""
    if not club_cup_day_assign_enabled():
        return 0
    # 다음 주 경기까지만 확정한다 — 3·4부컵 첫 라운드처럼 몇 주 앞서 만들어진
    # 경기도, 같은 주의 다른 대회 라운드(국내컵 등)가 다 생긴 뒤 한 배치로 묶이게.
    # (모든 다음 라운드는 이전 라운드가 끝난 주의 마지막 날 = 경기 주 직전 주 끝에
    # 생기므로, 주 전환 직후 '현재 주 + 1'까지면 그 주 경기가 전부 모여 있다.)
    try:
        from game_engine import get_state
        _st = get_state() or {}
        horizon = (_st.get("current_year") or 0, (_st.get("current_week") or 0) + 1)
    except Exception:
        horizon = None
    conn = get_conn()
    pending = []
    for comp, mt, tt, active in _PENDING_TABLES:
        try:
            rows = conn.execute(
                f"""SELECT m.id, t.year, m.week, m.home_team_id, m.away_team_id FROM {mt} m
                    JOIN {tt} t ON t.id = m.tournament_id
                    WHERE {active} AND (m.day IS NULL OR m.day=0) AND m.home_score<0
                    ORDER BY m.id""").fetchall()
        except Exception:
            rows = []
        pending.extend((r[1], r[2], comp, mt, r[0], r[3], r[4]) for r in rows)
    if not pending:
        conn.close()
        return 0
    groups = collections.OrderedDict()
    for y, wk, comp, mt, mid, h, a in sorted(pending, key=lambda x: (x[0], x[1])):
        if horizon and horizon[0] and (y, wk) > horizon:
            continue                       # 아직 먼 주 — 다음 호출에서 같은 주 경기와 함께
        if (CARABAO_DEFER_TO_DOMESTIC_BATCH and comp == "카라바오컵" and horizon and horizon[0]
                and (y, wk) == horizon and wk in _eng_domestic_round_weeks(conn, y)):
            continue                       # [실험 ②(가)] 국내컵 라운드 주 — 국내컵 라운드가 생기는 W−1주 끝 배치까지 미룬다
        if (CARABAO_EURO_JOINT and comp == "카라바오컵" and horizon and horizon[0]
                and (y, wk) == horizon and wk in _carabao_euro_weeks()):
            continue                       # [4번 (라)] 16·18주 — 유럽대항전 경기가 생기는 W−1주 끝 배치까지 미룬다
        groups.setdefault((y, wk), []).append((comp, mt, mid, h, a))
    if not groups:
        conn.close()
        return 0
    n = 0
    for (y, wk), ms in groups.items():
        if any(cp == "카라바오컵" for cp, *_r in ms):
            CLUB_DAY_BATCH_LOG.append(dict(year=y, week=wk, at_week=(horizon[1] - 1) if horizon else None,
                                           carabao=sum(1 for cp, *_r in ms if cp == "카라바오컵"),
                                           domestic=sum(1 for cp, *_r in ms if cp == "국내컵")))
        days = assign_club_match_days(conn, y, wk, [(h, a) for _, _, _, h, a in ms], None,
                                      comps=[comp for comp, _, _, _, _ in ms])
        by_table = collections.defaultdict(list)
        for d, (comp, mt, mid, _, _) in zip(days, ms):
            by_table[mt].append((d, mid))
        for mt, upd in by_table.items():
            conn.executemany(f"UPDATE {mt} SET day=? WHERE id=?", upd)
        n += len(ms)
    conn.commit()
    conn.close()
    return n


# ─────────────────────────────────────────────────────────────────────────────
# [2026-09 신설] "나" 슬롯 치환 + 골/어시 합계 정합성 복원
#
# 신민용 리포트: "지금 2대0인데 우측 보면 골이 3개 어시가 3개로 뜨는데?
# 저거 플레이어랑 겹치면 저렇게 되는거 같아" — 정확한 진단이었다.
#
# [원인] tactical_engine은 AI 11명에게 팀 득점(hs)을 정확히 hs개로 쪼개
# 배분한다(_finish_attack에서 골 1개마다 shooter 1명 +1). 그런데 그 22명
# 평점표엔 "나"가 없으므로, 각 엔진은 내 포지션과 같은 슬롯 하나를 찾아
# 내 실제 기록(_player_perf 결과)으로 통째로 덮어써 왔다. 이때 그 자리에
# 있던 AI의 골(g0)은 사라지고 내 골(g1)이 들어오므로,
#     화면 합계 = hs - g0 + g1
# 이 되어 g0 != g1이면 항상 스코어와 안 맞는다. 양방향으로 틀린다 —
#   · 내가 g0보다 많이 넣었으면 합계 > 스코어 (2-0인데 골 3개 ← 리포트 케이스)
#   · 내가 g0보다 적게 넣었으면 합계 < 스코어 (실측: OVR92 ST는 49.5%가 이 쪽)
#
# [수정 방침] 내 기록(g1/a1)은 이미 my_player/시즌 통계에 그대로 들어간
# "공식 기록"이라 여기서 절대 안 건드린다. 대신 나머지 AI 슬롯을 조정해서
# 팀 합계를 실제 스코어에 맞춘다. 불변식 3개를 모두 지킨다:
#   (1) sum(goals[side]) == 그 팀 득점
#   (2) sum(assists[side]) <= 그 팀 득점      (골 1개에 어시 최대 1개)
#   (3) 선수별 assists <= 득점 - 본인 goals   (자기 골에 자기 어시 금지)
# 조정된 슬롯은 평점도 같이 보정한다(tactical_engine._build_player_ratings의
# 실제 계수: 골 0.75 / 어시 0.4 — 골만 줄이고 평점을 그대로 두면 "골 0인데
# 평점 8.5"가 남는다).
#
# [결정론] 이 함수들은 random을 전혀 안 쓴다 — 같은 시드 → 같은 결과가
# 유지돼야 하므로(competition_common 모듈 상단 리팩터링 원칙) 조정 대상
# 선택은 전부 결정적인 정렬로만 한다.
# ─────────────────────────────────────────────────────────────────────────────

# 공격 가담도 순위 — 골을 되돌려줄 때 "누가 넣었을 법한가" 순서.
_ATTACK_RANK = {
    "ST": 0, "CF": 0, "SS": 0, "LW": 1, "RW": 1, "CAM": 2,
    "LM": 3, "RM": 3, "CM": 4, "CDM": 5,
    "LWB": 6, "RWB": 6, "LB": 7, "RB": 7, "CB": 8, "SW": 8, "GK": 9,
}

_RATING_PER_GOAL = 0.75    # tactical_engine._build_player_ratings와 동일
_RATING_PER_ASSIST = 0.4


def _slot_rank(entry):
    if not entry:
        return 99
    if entry.get("is_gk"):
        return 9
    return _ATTACK_RANK.get(entry.get("position") or "", 4)


def _bump_rating(entry, d_goals=0, d_assists=0):
    if not entry or (not d_goals and not d_assists):
        return
    try:
        r = float(entry.get("rating") or 6.3)
    except (TypeError, ValueError):
        r = 6.3
    _r_floor = min(4.0, r)   # [2026-11] 이미 4.0 아래(퇴장)면 그 값이 바닥
    r += d_goals * _RATING_PER_GOAL + d_assists * _RATING_PER_ASSIST
    entry["rating"] = round(max(_r_floor, min(10.0, r)), 1)


def reconcile_side_stats(lst, my_idx, team_score):
    """한 팀 11명 평점 리스트의 골/어시 합계를 team_score에 맞춘다.

    lst      : player_ratings["home"] 또는 ["away"] (빈 슬롯은 None)
    my_idx   : "나"로 치환된 슬롯 인덱스(없으면 None) — 이 슬롯은 안 건드린다
    team_score: 그 팀의 실제 득점

    제자리(in-place) 수정이며 반환값은 없다.
    """
    if not lst:
        return
    try:
        team_score = max(0, int(team_score or 0))
    except (TypeError, ValueError):
        return
    idxs = [i for i, r in enumerate(lst) if r]
    others = [i for i in idxs if i != my_idx]
    if not others:
        return

    def _g(i):
        try:
            return max(0, int(lst[i].get("goals", 0) or 0))
        except (TypeError, ValueError):
            return 0

    def _a(i):
        try:
            return max(0, int(lst[i].get("assists", 0) or 0))
        except (TypeError, ValueError):
            return 0

    # ── (1) 골 합계를 스코어에 정확히 맞춘다
    d = sum(_g(i) for i in idxs) - team_score
    if d > 0:
        # 내가 그 슬롯 AI보다 많이 넣었다 → 그만큼 나머지에서 회수.
        # 많이 넣은 슬롯 → 공격 가담도 낮은 슬롯 순으로 1골씩 깎는다.
        order = sorted(others, key=lambda i: (-_g(i), -_slot_rank(lst[i]), i))
        while d > 0:
            moved = False
            for i in order:
                if d <= 0:
                    break
                if _g(i) > 0:
                    lst[i]["goals"] = _g(i) - 1
                    _bump_rating(lst[i], d_goals=-1)
                    d -= 1
                    moved = True
            if not moved:
                break   # 더 깎을 골이 없다(내 골만으로 스코어 초과 — 이론상 불가)
    elif d < 0:
        # 내가 그 슬롯 AI보다 적게 넣었다 → 남은 골의 주인을 다시 찾아준다.
        # 선발 → 이미 득점한 슬롯 → 공격 가담도 높은 슬롯 → 오래 뛴 선수
        # → OVR 높은 순.
        #
        # [2026-09 수정, 신민용 리포트: "왜 오른쪽엔 AI00RL이 2골 넣었다고
        # 표시돼?"] 예전엔 "이미 득점한 슬롯"이 1순위라, 68분에 교체 투입돼
        # 72분에 한 골 넣은 선수가 17분 골까지 받아 2골이 되곤 했다 — 그
        # 선수는 17분엔 그라운드에 있지도 않았다. 선발과 출전시간을 앞세워
        # "그 시간에 뛰고 있었을 가능성이 높은 선수"에게 먼저 돌린다.
        # (merge_my_slot이 1순위로 '골/어시가 나와 같은 슬롯'을 고르게 된
        #  뒤로는 이 재분배 자체가 잘 일어나지 않는다 — 그래도 남는 경우의
        #  결과를 덜 이상하게 만드는 안전망이다.)
        order = sorted(
            others,
            key=lambda i: (0 if lst[i].get("started", True) else 1,
                           0 if _g(i) > 0 else 1, _slot_rank(lst[i]),
                           -float(lst[i].get("minutes", 90) or 0),
                           -float(lst[i].get("ovr", 50) or 50), i))
        k = 0
        while d < 0:
            i = order[k % len(order)]
            lst[i]["goals"] = _g(i) + 1
            # 골이 슈팅/유효슈팅보다 많아지면 안 되므로 같이 올린다.
            _sh_on = max(int(lst[i].get("shots_on", 0) or 0), _g(i))
            lst[i]["shots_on"] = _sh_on
            lst[i]["shots"] = max(int(lst[i].get("shots", 0) or 0), _sh_on)
            _bump_rating(lst[i], d_goals=1)
            d += 1
            k += 1

    # ── (2)(3) 어시: 골 1개에 최대 1개, 득점자 자신은 그 골의 어시 불가
    for i in others:
        cap = max(0, team_score - _g(i))
        if _a(i) > cap:
            _old = _a(i)
            lst[i]["assists"] = cap
            _bump_rating(lst[i], d_assists=cap - _old)
    d = sum(_a(i) for i in idxs) - team_score
    if d > 0:
        order = sorted(others, key=lambda i: (-_a(i), -_slot_rank(lst[i]), i))
        while d > 0:
            moved = False
            for i in order:
                if d <= 0:
                    break
                if _a(i) > 0:
                    lst[i]["assists"] = _a(i) - 1
                    _bump_rating(lst[i], d_assists=-1)
                    d -= 1
                    moved = True
            if not moved:
                break


def find_my_slot(labels, my_position, starters=None, eligible=None):
    """내 포지션과 같은 슬롯 인덱스(정확 일치 → POSITION_COMPAT 호환 →
    GK 아닌 아무 자리 순). 예전에 각 엔진에 그대로 복붙돼 있던 로직을
    한 곳으로 모은 것 — 동작은 완전히 동일하다.

    [2026-09 교체 시스템 대응] 평점표에 교체 투입 선수까지 들어오면서
    리스트에 같은 라벨이 둘 이상 있을 수 있다. starters(각 항목이 선발인지
    여부)를 받으면 선발 슬롯만 후보로 본다 — "나"는 항상 선발로 뛰므로.

    eligible: starters에 더해 걸 추가 조건(같은 길이의 bool 리스트).
        merge_my_slot이 "교체로 빠지지 않은 선발"을 1순위로 찾을 때 쓴다 —
        자세한 이유는 merge_my_slot 주석 참고.
    """
    def _ok(i):
        if starters is not None and not starters[i]:
            return False
        if eligible is not None and not eligible[i]:
            return False
        return True

    for i, lab in enumerate(labels):
        if lab == my_position and _ok(i):
            return i
    from constants import POSITION_COMPAT
    for want in POSITION_COMPAT.get(my_position, [my_position]):
        for i, lab in enumerate(labels):
            if lab == want and _ok(i):
                return i
    for i, lab in enumerate(labels):
        if lab is not None and lab != "GK" and _ok(i):
            return i
    return None


def augment_team_goal_events(p, is_home, hs, as_, goals, assists, played,
                             events, engine_plog, player_ratings):
    """[2026-09 신설, 신민용 리포트: "경기 상세에서 나만 뜨는 것 같은데
    다른 선수들이 골 넣어도 다 뜨게 해줘"]

    경기 상세의 타임라인에 "내가 골도 어시도 아닌 우리 팀 나머지 득점"을
    실제 득점자 이름과 함께 채워 넣는다.

    이 처리는 원래 game_engine._augment_events_with_names가 하는데, 그
    함수는 _write_match_log(리그 경기 전용) 안에서만 불렸다 — 대회 엔진
    (컵/챔스/유로파/컨퍼런스/클럽월드컵/국내컵/국내슈퍼컵/국제대회/승강
    PO)은 _save_match_detail을 직접 호출하므로 이 단계를 통째로 건너뛰었고,
    그래서 대회 경기 상세 타임라인에는 내 이벤트만 떴다. 여기서 같은
    함수를 재사용해 대회 쪽도 리그와 동일하게 만든다.

    [호출 위치 주의] 반드시 merge_my_slot **이전에** 부를 것.
    득점자 이름은 possession_log의 scorer_id를 player_ratings로 뒤집어
    찾는데, merge_my_slot이 내 슬롯을 덮어쓰고 나면 "내가 맡은 포지션의
    AI"가 리스트에서 사라져 그 선수가 넣은 골의 이름을 못 찾게 된다
    (game_engine이 scorer_ratings라는 치환 전 스냅샷을 따로 두는 것과
    같은 이유 — 여기서는 호출 순서로 같은 효과를 낸다).

    실패해도 경기 저장 자체는 절대 막으면 안 되므로 전부 삼키고 원래
    events를 그대로 돌려준다(리그 쪽과 동일한 방어).
    """
    try:
        if not played or not engine_plog or not player_ratings:
            return events
        from game_engine import _augment_events_with_names
        # c/hid/aid/live_record는 그 함수가 실제로 안 쓰는 레거시 인자다.
        return _augment_events_with_names(
            None, p, is_home, 0, 0, hs, as_, goals, assists, played, events,
            engine_plog=engine_plog, player_ratings=player_ratings)
    except Exception:
        return events


def merge_my_slot(player_ratings, is_home, my_position, my_entry, hs, as_, played=True):
    """player_ratings에서 내 슬롯을 my_entry로 치환하고 양 팀 합계를 복원한다.

    my_entry의 "position"은 치환된 슬롯의 라벨로 덮어쓴다(호출부가 뭘 넣든).
    반환: (side_key, idx) — 치환할 자리를 못 찾았으면 (None, None).

    [주의] 치환이 일어나지 않은 팀(상대팀)도 reconcile을 한 번 통과시킨다 —
    전술엔진 원본은 이미 정합하므로 아무것도 안 바뀌지만, 혹시 엔진 쪽에
    회귀가 생기면 화면에 안 틀린 값이 나가도록 하는 안전망이다.

    ── [2026-09 버그수정, 신민용 리포트: "왜 교체는 2번 되었는데 위에
    교체되었다는건 1명만 표시되어 있어?"] ──────────────────────────
    원인이 바로 이 치환이었다. 예전엔 포지션만 맞으면 아무 선발 슬롯이나
    골랐는데, 하필 **경기 도중 교체로 빠진 선발**의 자리를 고르면 그
    선수의 subbed_out/off_min 키가 my_entry로 통째로 덮어써져 사라졌다.
    그러면 라인업 목록에서 그 선수의 "↓62'" 표시가 증발해, 🔁 교체 섹션엔
    교체가 2건인데 라인업엔 ↓가 1개만 보이는 불일치가 생긴다. 게다가
    교체 섹션은 여전히 그 선수 이름을 부르는데 라인업엔 그 이름이 아예
    없어서 더 이상해 보인다.

    수정: **풀타임을 뛴 선발**을 1순위로 고른다("나"는 교체로 안 빠지므로
    의미상으로도 이쪽이 맞다). 같은 포지션 선발이 전부 교체로 빠진 드문
    경우에만 예전처럼 그 자리를 쓰되, 그때는 그 슬롯의 교체 정보를
    my_entry에 그대로 물려줘서 ↓ 개수만은 어긋나지 않게 한다.

    [트레이드오프 — 실측] 이 우선순위(풀타임 + 득점 무관여) 때문에 "내
    포지션과 정확히 같은 슬롯"을 못 고르는 경우가 생긴다. 우리 팀 득점이
    있는 65건 표본 기준:
        · 득점/어시한 선수를 덮어쓴 경우: 22건 → 0건  (타임라인 불일치 제거)
        · 내 포지션과 정확히 일치한 슬롯: 36건 → 27건 (9건이 호환 포지션으로)
    즉 "화면상 내가 서 있는 칸의 라벨"을 일부 포기하고 "득점 기록의
    정합성"을 얻는 교환이다. 그럼에도 이쪽을 택한 이유:
      · 반대로 하면(정확 포지션 우선) 그 슬롯의 교체 정보를 물려받게 돼
        "나 ↓62'" — 즉 내가 62분에 교체된 것처럼 표시된다. 내 선수는
        실제로 풀타임을 뛰었으므로(_player_perf는 교체를 모델링하지 않음)
        이건 내 기록에 대한 명백한 거짓 표시다.
      · 슬롯 라벨이 호환 포지션으로 바뀌는 건 "팀 라인업 화면에서 내가
        어느 칸에 그려지는가"의 문제일 뿐, 내 개인 기록(my_position 등)은
        _get_field_pos(p)로 따로 저장되므로 영향을 받지 않는다.
      · 반대로 하면(정확 포지션 우선) 신민용이 실제로 본 그 화면이 그대로
        재현된다 — 스트라이커인 내가 득점한 스트라이커 자리를 덮어써서,
        그 골이 68분 교체 투입 선수에게 얹히는 형태.
    정확 포지션 표시를 더 중시한다면 아래 1·2순위 호출의 eligible 인자를
    빼면 예전 동작으로 돌아간다(대신 위 두 버그가 함께 돌아온다).
    """
    if player_ratings is None:
        return None, None
    side_key = "home" if is_home else "away"
    # [2026-10 버그수정, 신민용 요청: "레드카드 받아도 그 경기 내역은 볼 수 있어야 해 — 다만 플레이어가
    # 없을 뿐"] 내가 결장(출전정지·부상·벤치)한 경기는 아무 자리도 나로 바꾸지 않는다 — 그 자리는 실제로
    # 그 AI 선수가 뛰었다. 예전엔 결장해도 평점 0인 "나"가 AI 한 명 자리를 덮어썼다.
    my_list = player_ratings.get(side_key) if played else None
    idx = None
    if my_list:
        labels = [r.get("position") if r else None for r in my_list]
        starters = [bool(r.get("started", True)) if r else False for r in my_list]
        # 교체로 빠지지 않은(=풀타임) 선발만 2순위 후보.
        full_match = [(not bool(r.get("subbed_out"))) if r else False for r in my_list]

        # ── 1순위: 풀타임 + 공격포인트가 내 기록과 정확히 같은 슬롯 ──
        # [2026-09 버그수정, 신민용 리포트: "좌측엔 AI00QI랑 AI00RL가
        # 넣었다고 뜨는데 왜 오른쪽엔 AI00RL이 2골 넣었다고 표시돼?"]
        # 원인: 하필 **득점한 선수**의 자리를 내가 덮어쓰면(내 골은 0),
        # 그 팀 표시 골 합계가 스코어보다 모자라진다. 그러면
        # reconcile_side_stats가 "남은 골의 주인"을 다시 찾아주는데, 그
        # 우선순위가 "이미 득점한 슬롯"이라 68분에 교체 투입된 AI00RL에게
        # 2번째 골이 얹혔다 — 정작 타임라인은(전술엔진 원본 기준) 17분
        # AI00QI, 72분 AI00RL이라 양쪽이 어긋난다. 게다가 17분 골을 68분에
        # 들어온 선수가 넣었다는 말이 되어 시간상으로도 불가능해진다.
        #
        # 애초에 "골/어시가 내 기록과 같은 슬롯"을 고르면 재분배 자체가
        # 일어나지 않는다(d == 0) — 그러면 타임라인과 라인업이 저절로
        # 일치한다. 내가 0골 0어시인 보통의 경우엔 "득점에 관여 안 한
        # 풀타임 선발"을 고르는 것과 같은 뜻이다.
        try:
            _my_g = max(0, int(my_entry.get("goals", 0) or 0))
            _my_a = max(0, int(my_entry.get("assists", 0) or 0))
        except (TypeError, ValueError):
            _my_g = _my_a = 0

        def _same_points(r):
            if not r:
                return False
            try:
                return (int(r.get("goals", 0) or 0) == _my_g
                        and int(r.get("assists", 0) or 0) == _my_a)
            except (TypeError, ValueError):
                return False

        clean = [full_match[i] and _same_points(r) for i, r in enumerate(my_list)]
        idx = find_my_slot(labels, my_position, starters=starters, eligible=clean)
        if idx is None:
            # 2순위 — 같은 골/어시 슬롯이 없으면 풀타임만이라도 지킨다
            # (교체 표시 보존. 이때는 reconcile이 차이를 메운다).
            idx = find_my_slot(labels, my_position, starters=starters, eligible=full_match)
        if idx is None:
            # 3순위 폴백 — 같은 포지션 선발이 전부 교체로 빠진 경우.
            idx = find_my_slot(labels, my_position, starters=starters)
        if idx is not None:
            _old = my_list[idx] or {}
            my_entry = dict(my_entry)
            my_entry["position"] = labels[idx]
            # 폴백으로 "교체된 선발" 자리를 쓰게 됐다면 그 슬롯의 교체
            # 표시(↓분)를 물려받는다 — 안 그러면 위에 적은 개수 불일치가
            # 그대로 남는다. 1순위(풀타임)로 잡혔으면 이 키들은 애초에
            # 없거나 False라 아무것도 안 붙는다.
            for _k in ("started", "subbed_in", "subbed_out", "on_min", "off_min", "minutes"):
                if _k in _old and _k not in my_entry:
                    my_entry[_k] = _old[_k]
            my_list[idx] = my_entry
    reconcile_side_stats(player_ratings.get("home"),
                         idx if is_home else None, hs)
    reconcile_side_stats(player_ratings.get("away"),
                         None if is_home else idx, as_)
    return (side_key, idx) if idx is not None else (None, None)


def _tournament_effective_ovr(ovr: float) -> float:
    """UEFA/대륙 클럽대항전 매치 확률 계산 전용 OVR 변환("중" 곡선).
    _TOURNAMENT_OVR_CURVE_PTS 구간을 선형 보간하고, 표 밖(70 미만/100 초과)은
    가장 가까운 구간의 기울기를 그대로 연장한다."""
    pts = _TOURNAMENT_OVR_CURVE_PTS
    if ovr < pts[0][0]:
        return ovr + (pts[0][1] - pts[0][0])
    if ovr > pts[-1][0]:
        return ovr + (pts[-1][1] - pts[-1][0])
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        if x0 <= ovr <= x1:
            t = (ovr - x0) / (x1 - x0) if x1 > x0 else 0
            return y0 + t * (y1 - y0)
    return ovr


def match_outcome(h_ovr, a_ovr, neutral=False, h_mgr=0.0, a_mgr=0.0):
    """'home'/'draw'/'away' (KO 무승부 → 승부차기).
    champions_engine._match_outcome과 완전히 동일 — 단, 위 비선형 곡선으로
    변환한 effective OVR을 쓴다(원본 공식/계수는 그대로).

    [2026-09 확장, 신민용 확정: "챔스/유로파/컨퍼런스/클럽월드컵은 결승과
    3/4위전, 대륙 슈퍼컵은 4강부터 전부 원정 vs 원정(홈 어드밴티지 없음)"]
    기존 공식은 문서화된 이름과 달리 diff=0이어도 홈 46%/원정 30%로
    비대칭이다(국내 슈퍼컵을 만들 때 이미 확인된 특성) — neutral=True면
    diff=0에서 정확히 hw==aw가 되는 진짜 대칭 공식을 쓴다(기울기 0.022·
    무승부 폭 감소 계수 0.009는 그대로 유지해 이변 확률 감각만 보존).
    호출부는 CompetitionConfig.neutral_stages에 그 경기의 stage가
    들어있는지로 이 플래그를 결정한다(sim_ai_match/simulate_my_match가
    자동으로 계산해서 넘긴다 — 호출자가 매번 판단할 필요 없음)."""
    from constants import MANAGER_MATCH_REL
    if MANAGER_MATCH_REL and (h_mgr or a_mgr):
        # [2026-11 상대 비교형] 감독 가산은 팀 전력 단위 — 곡선 앞에서 더한다.
        h_ovr, a_ovr, h_mgr, a_mgr = h_ovr + h_mgr, a_ovr + a_mgr, 0.0, 0.0
    h_eff = _tournament_effective_ovr(h_ovr)
    a_eff = _tournament_effective_ovr(a_ovr)
    # [2026-10 6번 ③-1 확장] 감독 능력 보정은 대회 곡선 **뒤에** 더한다(리그·국내컵과
    # 같은 원칙·같은 식). 기본 0이라 다른 호출부는 예전과 비트 단위로 같다.
    diff = h_eff - a_eff + (h_mgr - a_mgr)
    if neutral:
        dw = max(0.05, 0.24 - abs(diff) * 0.009)
        half = max(0.0, 1.0 - dw) / 2.0
        hw = max(0.04, min(0.95, half + diff * 0.022))
        aw = max(0.02, min(0.95, half - diff * 0.022))
    else:
        hw = max(0.04, min(0.95, 0.46 + diff * 0.022))
        dw = max(0.05, 0.24 - abs(diff) * 0.009)
        aw = max(0.02, 1.0 - hw - dw)
    tot = hw + dw + aw
    hw, dw, aw = hw / tot, dw / tot, aw / tot
    # [2026-11] 상위 레벨은 공통 상위 표(game_engine._ai_top_probs). 비중립이면 고정 홈 이점.
    from game_engine import _ai_top_blend, _AI_TOP_HOME_FIXED
    hw, dw, aw = _ai_top_blend((hw, dw, aw), h_ovr, a_ovr,
                               (0.0 if neutral else _AI_TOP_HOME_FIXED) + (h_mgr - a_mgr))
    roll = random.random()
    if roll < hw:
        return "home"
    elif roll < hw + dw:
        return "draw"
    return "away"


# ══════════════════════════════════════════════════════════════
# [2026-10 신설, 신민용 리포트: "프리미어리그 강등권 팀이 챔스 우승을 했다 — 확률이 계속
# 역배를 이겨서 그런 것 같다. 챔스든 유로파든 컨퍼런스든 현실은 명문팀만 우승했다"]
# 대륙 클럽대항전 AI 경기(내 팀이 안 낀 경기)의 전력·승부 공식을 리그와 같은 잣대로 맞춘다.
# 예전: 전력 = 대회 시작 때 고정한 "스쿼드 전체 평균 ±2 무작위", 승부 = 1점당 2.2%p의 완만한
# 직선 공식, 명문 보정 없음 → 2002 유럽 챔스 실제 참가팀 3,000회 실측에서 우승의 34%가 선발
# 전력 상위 8팀 밖에서 나왔다(리그는 같은 팀들 사이에 순위가 뚜렷이 갈리는데 — 선발 11명 차이는
# 1위~8위가 2.8점뿐이라, 리그 순위를 가르는 건 공식 D의 기울기와 명문 보너스다).
# 단계별 실측(신민용 확정 순서: ① 베스트 11 → ② 공식 D → ③ 명문):
#   ① 베스트 11만 교체(±2 유지/제거): 상위 8팀 우승 66.7%/67.6% — 거의 그대로
#   ② + 리그 공식 D: 75.1%, 17위 아래 우승 3.5% → 0.7%
#   ③ + 명문 절반(리그 1부 경기와 같은 반영): 84.0%, 0.4%
# 신민용 확정(1번): 챔스 = ③(명문 절반), 유로파·컨퍼런스 = ②(명문 없음 — 넣으면 유로파로
# 떨어진 빅클럽이 56~67%를 독식). 전력 = 실제 AI 선발 11명(포메이션 최적 배치, 포지션 적합도
# 반영 — game_engine._team_avg_ovr의 선발 부분과 같은 값, 클럽 강도 제외). 내 팀이 낀 경기
# (G1/G2 체인 엔진)는 그대로다. 대진 시드(entry ovr)도 그대로.
# 값 = 명문 보너스(PRESTIGE_LEVEL_MATCH_BONUS) 반영 비율. 이 표에 없는 대회(대륙 슈퍼컵 등)와
# CONT_AI_LEAGUE_FORMULA=False면 예전 공식 그대로.
CONT_AI_LEAGUE_FORMULA = True
CONT_AI_PRESTIGE_WEIGHT = {"cl_matches": 0.5, "el_matches": 0.0, "ecl_matches": 0.0,
                           # [2026-11 신민용 확정] 클럽월드컵도 같은 공식(선발 11명 + 리그 공식 D), 명문 없음 —
                           # 대륙이 섞여 있어 명문 등급을 넣으면 비명문 유럽 팀 vs 비유럽 명문에서 약한 쪽이
                           # 가산을 받는다. 예전: 스쿼드 전체 평균 ±2 무작위 + 1점당 2.2%p 직선(약팀 90분 승 ~14%).
                           # club_world_cup_engine._sim_one이 읽는다(sim_ai_match 경로가 아님).
                           "cwc_matches": 0.0,
                           # [2026-11 신민용 확정] 대륙 슈퍼컵도 클럽월드컵과 같은 기준(명문 없음). sim_ai_match 경로.
                           "sc_matches": 0.0}

# [2026-10-30 신설, 신민용 확정 — 대항전 득점환경(리그 나라별 득점왕 기준과 같은 원리)] 클럽 대항전
# 득점왕 기준: 6~8골 일반적 / 9~11골 현실적 / 12~14골 매우 뛰어남 / 15~17골 역사적 / 18골+ 극히 이례적.
# 실측(10시즌 2시드): 대항전 AI 경기는 국가별 득점환경 배율 없이 스코어를 만들어 경기당 3.0~3.5골, 대회별
# 득점왕 중앙 11~16골(컨퍼런스급 15~16골, 15골+ 50~72%). 리그가 나라별 득점왕 기준 골 수로 배율을 정해
# 두듯(constants.get_country_goal_mult), 대회(대륙 × 챔스/유로파/컨퍼런스)마다 득점왕 중앙값 10골이 되는
# 배율을 고정한다 — 기존 경기의 승무패를 그대로 두고 스코어만 다시 뽑아(10회) 산출: 모든 대회에서 득점왕
# 중앙 10골, 15골+ 4% 이하, 18골+ 1% 이하, 경기당 2.1~2.8골. AI끼리 경기의 스코어(_gen_score goal_mult)에만
# 곱한다 — 승패 판정·전력·승부차기·내 팀 경기(체인 엔진)·대륙 슈퍼컵·클럽 월드컵·국내컵·국가대표·리그는 그대로.
# 표에 없는 (대륙, 대회)는 1.0.
# 검증(10시즌 2시드 OFF/ON): 대회별 득점왕 중앙 13→10, 15골+ 33%→1% 안팎, 18골+ 8~11%→0%, 리그 1부 경기당 골
# ±0.1%, 국내컵·하부 리그컵·국내 슈퍼컵·국가대표 ±1% 이내, Traceback 0, 시간 −1~−5% → 채택·확정(스위치 없음).
# 95+ 인원 시즌별 차이가 최대 21(기준 ±20)이었으나 같은 코드끼리(실행 편차로 흐름이 갈라진 대조군)도 최대 21
# 이라 변경 효과로 단정하지 않음(효과가 없다고 증명한 것도 아님). 대항전 경기당 골은 컨퍼런스급 등에서 리그
# 1부 평균보다 약간 낮다(2.1~2.3, 참가팀 소속 리그 수준) — 참고 지표.
CONT_COMP_GOAL_MULT = {
    ("유럽", "cl_matches"): 0.95, ("유럽", "el_matches"): 0.90, ("유럽", "ecl_matches"): 0.65,
    ("남미", "cl_matches"): 0.80, ("남미", "el_matches"): 0.80,
    ("북미", "cl_matches"): 0.75, ("북미", "el_matches"): 0.70, ("북미", "ecl_matches"): 0.65,
    ("아시아", "cl_matches"): 0.90, ("아시아", "el_matches"): 0.80, ("아시아", "ecl_matches"): 0.65,
    ("아프리카", "cl_matches"): 0.85, ("아프리카", "el_matches"): 0.80, ("아프리카", "ecl_matches"): 0.70,
}


_CONT_COMP_GOAL_TABLES = frozenset(k[1] for k in CONT_COMP_GOAL_MULT)


def cont_comp_goal_mult(t, match_table):
    """대항전 AI 경기 스코어 배율 — 위 CONT_COMP_GOAL_MULT 주석 참고. 대상 대회(챔스·유로파·컨퍼런스)가
    아니면 대회 행(t)을 읽지 않고 1.0."""
    if match_table not in _CONT_COMP_GOAL_TABLES:
        return 1.0
    return CONT_COMP_GOAL_MULT.get((t["continent"], match_table), 1.0)


def cont_ai_strength(team_id, prestige_w=0.0, conn=None):
    """대륙 대항전 AI 경기 전력 = 실제 선발 11명 유효 OVR(+ 명문 보너스 × prestige_w).
    game_engine._team_avg_ovr(세션 캐시, 선발 11명 + 클럽 강도 × 가중치 + 명문 보너스)에서
    클럽 강도와 명문 몫을 걷어내고 필요한 만큼만 다시 더한다 — 선발 계산을 두 번 하지 않는다."""
    from game_engine import _team_avg_ovr
    from constants import CLUB_STRENGTH_MATCH_WEIGHT, PRESTIGE_LEVEL_MATCH_BONUS
    from data.prestige_clubs import prestige_level
    _own = conn is None
    if _own:
        conn = get_conn()
    try:
        cur = conn.cursor()
        val = _team_avg_ovr(cur, team_id)
        r = conn.execute("""SELECT t.club_strength AS cs, t.name AS tname, cn.name AS cname
                            FROM teams t JOIN countries cn ON t.country_id = cn.id
                            WHERE t.id=?""", (team_id,)).fetchone()
    finally:
        if _own:
            conn.close()
    if r is None:
        return val
    if r["cs"]:
        val -= r["cs"] * CLUB_STRENGTH_MATCH_WEIGHT
    lvl = prestige_level(r["cname"], r["tname"])
    if lvl:
        val -= (1.0 - prestige_w) * PRESTIGE_LEVEL_MATCH_BONUS.get(lvl, 0.0)
    return val


def cont_strength_rule(cfg, t=None):
    """[2026-11 전력 기준 통일, 신민용 확정] 내 팀 대륙 대항전 경기(체인 엔진)의 팀 전력 가산 규칙 —
    같은 대회 AI 경기(위 cont_ai_strength)와 같은 명문 반영 비율. 표에 없는 대회(대륙 슈퍼컵 등)나
    CONT_AI_LEAGUE_FORMULA=False면 None(가산 없음 — AI 경기도 참가팀 ovr만 쓴다).
    t(대회 행): [2026-11 득점 환경, 신민용 확정] 넘기면 4번째 값으로 그 대회 AI 경기 득점 배율
    (cont_comp_goal_mult — 챔스·유로파·컨퍼런스만)을 붙인다. 체인 엔진이 같은 배율(× 기본 보정)을
    슈팅 xG에 곱한다(tactical_engine.chain_goal_mult) — 리그 배율과 겹치지 않는다."""
    _pw = CONT_AI_PRESTIGE_WEIGHT.get(cfg.match_table) if CONT_AI_LEAGUE_FORMULA else None
    # 3번째 값 = 감독 보정 사용 여부 — 그 대회 AI 경기(sim_ai_match)와 같게 cfg.manager_bonus.
    if _pw is None:
        return None
    rule = ("cont", _pw, bool(getattr(cfg, "manager_bonus", False)))
    if t is not None and cfg.match_table in _CONT_COMP_GOAL_TABLES:
        rule = rule + (cont_comp_goal_mult(t, cfg.match_table),)
    return rule


def cwc_strength_rule():
    """[2026-11] 클럽월드컵 체인 경기(내 경기·참가 대회 AI 경기)의 전력 가산 규칙 — AI 경기
    (club_world_cup_engine._sim_one)와 같은 명문 비율(CONT_AI_PRESTIGE_WEIGHT["cwc_matches"] = 0), 감독 보정 없음."""
    _pw = CONT_AI_PRESTIGE_WEIGHT.get("cwc_matches") if CONT_AI_LEAGUE_FORMULA else None
    return None if _pw is None else ("cont", _pw, False)


def cont_ai_outcome(h_str, a_str, neutral=False, h_mgr=0.0, a_mgr=0.0):
    """리그 공식 D(game_engine._league_win_probs) — 곡선(_league_effective_ovr)은 전력에, 홈 이점
    (리그와 같은 1.5~4.5, 결승 등 중립 경기는 0)과 감독 보정은 곡선 밖에서 더한다."""
    from game_engine import _league_effective_ovr, _league_win_probs, _home_advantage
    from constants import MANAGER_MATCH_REL
    if MANAGER_MATCH_REL and (h_mgr or a_mgr):
        # [2026-11 상대 비교형] 감독 가산은 팀 전력 단위 — 곡선 앞에서 더한다.
        h_str, a_str, h_mgr, a_mgr = h_str + h_mgr, a_str + a_mgr, 0.0, 0.0
    diff = (_league_effective_ovr(h_str) - _league_effective_ovr(a_str)
            + (0.0 if neutral else _home_advantage()) + (h_mgr - a_mgr))
    # [2026-11] 상위 레벨은 공통 상위 표(game_engine._ai_top_probs) — 리그와 같은 diff 그대로.
    hw, dw, _aw = _league_win_probs(diff, max(h_str, a_str))
    roll = random.random()
    if roll < hw:
        return "home"
    if roll < hw + dw:
        return "draw"
    return "away"


def resolve_pso(h_ovr, a_ovr, neutral=False):
    """champions_engine._resolve_pso와 완전히 동일.
    [2026-08 신설, 신민용 요청: "PSO에서 OVR 차이가 승부차기 결과에 지나치게
    약하게 반영된다 — 챔스 이변이 실제보다 너무 잦은 원인 중 하나"] 계수를
    하드코딩 리터럴이 아니라 모듈 상수(PSO_OVR_COEF)로 빼서, A/B 테스트
    스크립트가 함수 코드를 손대지 않고 이 상수만 monkeypatch해서 여러 값을
    비교할 수 있게 한다.
    [2026-08 확정, 신민용 요청] 0.006 → 0.010. 80회×16시즌 A/B(0.006/0.008/
    0.010)로 실측 검증: 0.008은 0.006과 거의 차이 없었고, 0.010에서만
    <85 우승(0.4%→0.1%)·85-89 우승(4.1%→3.0%)·서로다른우승팀(95→88개)이
    부작용(95+ 우승 과다 등) 없이 확실히 더 개선됨을 확인.
    [2026-08 추가] 위 match_outcome과 동일하게, 여기서도 원본 OVR이 아니라
    비선형 변환한 effective OVR로 계산한다(강팀이 PSO에서도 그 우위를
    일관되게 유지하도록).
    [2026-09 확장] neutral=True(결승/3·4위전 등 원정 vs 원정)여도 PSO
    자체는 애초에 홈/원정 구분 없이 순수 OVR 차이만 반영하는 공식이라
    (p_home이 "홈팀이 이길 확률"이라는 이름일 뿐 편향은 없음) 그대로 써도
    되지만, 시그니처는 match_outcome과 맞춰 호출부를 단순하게 둔다.
    """
    h_eff = _tournament_effective_ovr(h_ovr)
    a_eff = _tournament_effective_ovr(a_ovr)
    p_home = 0.5 + max(-0.1, min(0.1, (h_eff - a_eff) * PSO_OVR_COEF))
    winner_home = random.random() < p_home
    score = random.choice(["5-4", "4-3", "4-2", "3-2", "5-3"])
    return winner_home, score


def winner_of(m):
    """champions_engine._winner_of와 완전히 동일."""
    if m["pso_winner"]:
        return m["pso_winner"]
    return m["home_team_id"] if m["home_score"] > m["away_score"] else m["away_team_id"]


# ─────────────────────────────────────────────
# [2026-11-13 신설, 신민용 확정] 홈·원정 2경기 토너먼트(챔스·유로파·컨퍼런스)
#   · 녹아웃 PO~4강은 1·2차전, 결승만 중립 단판, 3·4위전 없음.
#   · 1차전에서는 진출팀을 정하지 않는다(5:0이어도 미정). 2차전이 끝나야 합산으로 정한다.
#   · 합산 동점 → 2차전 연장 → 그래도 동점이면 2차전 승부차기. 원정 다득점 없음.
#   · 경기 행은 경기마다 따로(개별 스코어·개인 기록), 합산·진출팀은 2차전 행의 별도 칸
#     (agg_home_score/agg_away_score/winner_team_id) — 개인 출전·득점 기록이 겹치지 않는다.
#   · leg=0인 행은 예전 단판 기록(또는 리그 스테이지·결승) — 읽는 쪽은 그대로 한 경기로 다룬다.
# ─────────────────────────────────────────────
LEG_KO = {1: "1차전", 2: "2차전"}


def leg_of(m) -> int:
    """경기 행의 leg(0/1/2). 컬럼이 없는 표(슈퍼컵 등)·옛 행은 0."""
    try:
        return int(m["leg"] or 0)
    except (KeyError, IndexError, TypeError, ValueError):
        return 0


def stage_label(stage_text, leg) -> str:
    """"16강" + leg → "16강 1차전" / "16강 2차전" (단판이면 그대로)."""
    leg = int(leg or 0)
    return f"{stage_text} {LEG_KO[leg]}" if leg in LEG_KO else stage_text


def is_two_leg(cfg, t) -> bool:
    """이 대회(t)가 홈·원정 2경기 형식인가 — cfg에 ko_leg_weeks가 있고 대회 행 ko_legs가 2일 때만.
    예전 단판 형식으로 만들어진 대회(ko_legs=1)는 끝까지 예전 규칙으로 읽힌다."""
    if not getattr(cfg, "ko_leg_weeks", None) or not t:
        return False
    try:
        return int(t["ko_legs"] or 1) == 2
    except (KeyError, IndexError, TypeError, ValueError):
        return False


def insert_tie(c, cfg, tid, stage, slot, top, bottom, my_tid, weeks):
    """대진 하나를 경기 행으로 만든다. weeks가 (1차전 주, 2차전 주)면 1차전은 하위 시드(bottom) 홈,
    2차전은 상위 시드(top) 홈. 한 주(결승)면 단판 한 줄(leg=0, 홈=top)."""
    if len(weeks) == 2:
        legs = ((1, weeks[0], bottom, top), (2, weeks[1], top, bottom))
    else:
        legs = ((0, weeks[0], top, bottom),)
    for leg, wk, h, a in legs:
        is_my = 1 if my_tid in (h, a) else 0
        c.execute(f"""INSERT INTO {cfg.match_table}
                     (tournament_id, stage, week, home_team_id, away_team_id,
                      home_score, away_score, is_my, slot, my_team_id, leg)
                     VALUES(?,?,?,?,?,-1,-1,?,?,?,?)""",
                  (tid, stage, wk, h, a, is_my, slot, my_tid if is_my else 0, leg))


def leg1_row(conn, cfg, m):
    """2차전 행 m의 짝인 1차전 행(dict) — 없으면 None."""
    r = conn.execute(
        f"""SELECT * FROM {cfg.match_table} WHERE tournament_id=? AND stage=? AND slot=? AND leg=1
            ORDER BY id LIMIT 1""", (m["tournament_id"], m["stage"], m["slot"])).fetchone()
    return dict(r) if r else None


def agg_before(conn, cfg, m):
    """2차전 경기 m의 홈/원정팀 기준 1차전 스코어(= 2차전 전까지의 합산) — (agg_home, agg_away).
    2차전이 아니거나 1차전 기록이 없으면 (0, 0). 2차전 홈팀 = 1차전 원정팀."""
    if leg_of(m) != 2:
        return 0, 0
    l1 = leg1_row(conn, cfg, m)
    if not l1 or l1["home_score"] is None or l1["home_score"] < 0:
        return 0, 0
    if l1["away_team_id"] == m["home_team_id"]:
        return int(l1["away_score"]), int(l1["home_score"])
    return int(l1["home_score"]), int(l1["away_score"])


def needs_decider(leg, hs, as_, agg=(0, 0)) -> bool:
    """이 경기 뒤에 연장·승부차기로 승자를 가려야 하는가(토너먼트 경기 기준).
    1차전은 늘 False(무승부로 끝난다), 2차전은 합산 동점일 때, 단판은 그 경기 동점일 때."""
    leg = int(leg or 0)
    if leg == 1:
        return False
    if leg == 2:
        return (agg[0] + hs) == (agg[1] + as_)
    return hs == as_


def group_ties(rows):
    """토너먼트 경기 행들을 (stage, slot)별 대진으로 묶는다 — {(stage, slot): [행...]}(leg 순)."""
    out = collections.OrderedDict()
    for m in rows:
        out.setdefault((m["stage"], m["slot"]), []).append(dict(m))
    for k in out:
        out[k].sort(key=lambda r: (leg_of(r), r.get("id") or 0))
    return out


def tie_result(rows):
    """대진 하나(1·2차전 또는 단판)의 결과. 반환 dict:
      team_a/team_b : 2차전 홈팀(=상위 시드)/원정팀 (단판이면 그 경기 홈/원정)
      agg_a/agg_b   : 합산 득점 (단판이면 그 경기 스코어)
      winner/loser  : 진출팀/탈락팀 — 아직 다 안 끝났으면 None
      legs          : 경기 행 목록(leg 순)
    1차전만 끝난 상태에서는 winner가 None이다(1차전으로 승자를 확정하지 않는다)."""
    rows = sorted((dict(r) for r in rows), key=lambda r: (leg_of(r), r.get("id") or 0))
    l1 = next((r for r in rows if leg_of(r) == 1), None)
    l2 = next((r for r in rows if leg_of(r) == 2), None)
    if l2 is None or l1 is None:
        m = rows[-1]
        a, b = m["home_team_id"], m["away_team_id"]
        done = m["home_score"] is not None and m["home_score"] >= 0
        w = winner_of(m) if done else None
        return {"team_a": a, "team_b": b, "agg_a": m["home_score"], "agg_b": m["away_score"],
                "winner": w, "loser": (None if w is None else (b if w == a else a)), "legs": rows}
    a, b = l2["home_team_id"], l2["away_team_id"]
    done1 = l1["home_score"] is not None and l1["home_score"] >= 0
    done2 = l2["home_score"] is not None and l2["home_score"] >= 0
    ga = (l2["home_score"] if done2 else 0) + ((l1["away_score"] if l1["away_team_id"] == a else l1["home_score"]) if done1 else 0)
    gb = (l2["away_score"] if done2 else 0) + ((l1["home_score"] if l1["away_team_id"] == a else l1["away_score"]) if done1 else 0)
    w = None
    if done1 and done2:
        if ga != gb:
            w = a if ga > gb else b
        else:
            w = l2.get("pso_winner") or l2.get("winner_team_id") or None
    return {"team_a": a, "team_b": b, "agg_a": ga, "agg_b": gb,
            "winner": w, "loser": (None if w is None else (b if w == a else a)), "legs": rows}


def finalize_ties(cfg, t, conn=None):
    """두 경기가 다 끝난 대진의 2차전 행에 합산 스코어·진출팀을, 끝난 결승(단판) 행에 우승팀을 적는다.
    1차전 행은 건드리지 않는다(진출팀 미정 = 0). 2경기 형식 대회만 — 예전 기록 행은 그대로 둔다. 멱등."""
    if not is_two_leg(cfg, t):
        return 0
    own = conn is None
    if own:
        conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        f"""SELECT * FROM {cfg.match_table} WHERE tournament_id=? AND stage!='league'
            AND home_score>=0 AND COALESCE(winner_team_id,0)=0 AND leg IN (0,2)""",
        (t["id"],)).fetchall()]
    n = 0
    for m in rows:
        if leg_of(m) == 2:
            ah, aa = agg_before(conn, cfg, m)
            th, ta = ah + m["home_score"], aa + m["away_score"]
            if th != ta:
                w = m["home_team_id"] if th > ta else m["away_team_id"]
            else:
                w = m["pso_winner"] or 0
            conn.execute(f"""UPDATE {cfg.match_table} SET agg_home_score=?, agg_away_score=?,
                             winner_team_id=? WHERE id=?""", (th, ta, w, m["id"]))
        else:
            conn.execute(f"UPDATE {cfg.match_table} SET winner_team_id=? WHERE id=?",
                         (winner_of(m), m["id"]))
        n += 1
    if own:
        conn.commit()
        conn.close()
    return n


# ═════════════════════════════════════════════════════════════════════
# [2026-12-21 신설, 신민용 요청: "챔스가 36팀 리그 스테이지로 돼 있는데 실제로는 24/25부터 그랬던 거다 —
# 2025년 이전에는 4×8 조별리그(경기는 6번)로, 유로파·컨퍼런스도 마찬가지"]
# 유럽 챔피언스리그·유로파리그·컨퍼런스리그는 2024년 대회까지 32팀 8개 조(조당 4팀) 홈·원정 6경기,
# 각 조 1·2위가 16강(플레이오프 없음). 2025년 대회부터는 지금처럼 36팀 리그 스테이지.
# [2026-12-21 신민용 확정: "다른 대륙들도 그렇게 — 남미는 원래 32팀이니 6경기 → 25년 이후 8경기로 경기 수만"]
# 아시아·아프리카·남미·북미도 같은 규칙. 아시아·아프리카는 36→32(정원은 allocate_continental_slots), 남미·북미는
# 원래 32팀이라 정원은 그대로이고 2024년까지 조별리그 6경기 → 2025년부터 32팀 리그 스테이지 8경기(지금 형식).
#   · 판정은 대회를 만들 때 한 번(연도·대륙) — 만들어진 뒤에는 참가팀 행의 grp(조 이름)로 읽는다.
#     그래서 이미 36팀으로 만들어진 대회(패치 전 세이브)는 끝까지 리그 스테이지로 진행된다.
#   · 경기 행은 stage='league' 그대로 쓰고 grp만 채운다 — 순위·탈락·발롱도르 단계 판정·계수 등
#     'league'를 "토너먼트 전 단계"로 읽는 코드가 전부 그대로 맞는다.
#   · 조별리그 6경기는 리그 스테이지 8주(8~15주) 안에 8·9·11·12·14·15주로 편다 — 마감 주(15주)와
#     16강(18·19주)은 리그 스테이지와 같고, 비는 PO 주(16·17주)는 쉬는 주가 된다.
# ═════════════════════════════════════════════════════════════════════
GROUP_FORMAT_ENABLED = True
GROUP_FORMAT_LAST_YEAR = 2024            # 이 해 대회까지 조별리그(2025년부터 리그 스테이지)
GROUP_FORMAT_CONTINENTS = ("유럽", "아시아", "아프리카", "남미", "북미")
GROUP_FORMAT_TEAMS = 32
GROUP_SIZE = 4
GROUP_ADVANCE = 2                        # 조 1·2위 진출
GROUP_MD_WEEKS = (8, 9, 11, 12, 14, 15)  # 1~6차전 주
GROUP_STAGE_KO = "조별리그"
# 조 안 대진 — 앞 3차전, 뒤 3차전은 홈·원정만 바꾼다(팀마다 홈 3·원정 3).
_GROUP_ROUNDS = (((0, 1), (2, 3)), ((3, 0), (1, 2)), ((0, 2), (3, 1)))
_GROUP_LETTERS = "ABCDEFGHIJKLMNOP"


def uses_group_format(year, continent) -> bool:
    """이 연도·대륙 대륙대항전을 새로 만들 때 조별리그 형식인가."""
    if not GROUP_FORMAT_ENABLED or not year:
        return False
    try:
        return int(year) <= GROUP_FORMAT_LAST_YEAR and continent in GROUP_FORMAT_CONTINENTS
    except (TypeError, ValueError):
        return False


_GROUP_T_CACHE: dict = {}


def is_group_tournament(cfg, t) -> bool:
    """이미 만들어진 대회(t: 행 또는 id)가 조별리그 형식인가 — 참가팀 행에 grp가 있으면 조별리그."""
    tid = t["id"] if isinstance(t, dict) or hasattr(t, "keys") else t
    if not tid:
        return False
    key = (cfg.entry_table, int(tid))
    if key in _GROUP_T_CACHE:
        return _GROUP_T_CACHE[key]
    conn = get_conn()
    try:
        r = conn.execute(f"SELECT 1 FROM {cfg.entry_table} WHERE tournament_id=? AND grp IS NOT NULL "
                         f"AND grp<>'' LIMIT 1", (tid,)).fetchone()
    except Exception:
        r = None
    finally:
        conn.close()
    _GROUP_T_CACHE[key] = bool(r)
    return bool(r)


def stage_ko_of(cfg, m, default=""):
    """경기 행 m의 단계 이름 — 조별리그 형식 대회의 'league' 경기(grp 있음)는 "조별리그"."""
    try:
        st = m["stage"]
    except (KeyError, IndexError, TypeError):
        return default
    if st == "league":
        try:
            if m["grp"]:
                return GROUP_STAGE_KO
        except (KeyError, IndexError, TypeError):
            pass
    return cfg.stage_ko.get(st, default)


def draw_groups(entries):
    """entries(전력순 정렬, 길이 = 조 수 × 4)를 포트 4개로 나눠 조 추첨 — 같은 나라는 되도록 다른 조.
    반환: [[entry, entry, entry, entry], ...] (조 순서 = A, B, ...; 조 안 순서 = 포트 순)."""
    n_groups = len(entries) // GROUP_SIZE
    groups = [[] for _ in range(n_groups)]
    for pot_i in range(GROUP_SIZE):
        pot = entries[pot_i * n_groups:(pot_i + 1) * n_groups]
        best, best_c = None, None
        for _try in range(60):
            order = pot[:]
            random.shuffle(order)
            conf = sum(1 for gi, e in enumerate(order)
                       if any(x["country"] == e["country"] for x in groups[gi]))
            if best_c is None or conf < best_c:
                best, best_c = order, conf
            if conf == 0:
                break
        for gi, e in enumerate(best):
            groups[gi].append(e)
    return groups


def group_match_rows(groups):
    """조 추첨 결과 → [(조 이름, 주, 홈 entry, 원정 entry), ...] (조당 6경기 = 홈·원정)."""
    out = []
    for gi, g in enumerate(groups):
        letter = _GROUP_LETTERS[gi]
        for half in (0, 1):
            for rd_i, rd in enumerate(_GROUP_ROUNDS):
                wk = GROUP_MD_WEEKS[half * 3 + rd_i]
                for a, b in rd:
                    h, aw = (g[a], g[b]) if half == 0 else (g[b], g[a])
                    out.append((letter, wk, h, aw))
    return out


def get_group_standings(cfg, tid):
    """조별리그 형식 대회의 조별 순위 — {조: [행...]} (행 형식은 get_league_standings와 같다 + grp)."""
    rows = get_league_standings(cfg, tid)
    out = {}
    for r in rows:   # get_league_standings가 이미 승점·득실·다득점 순으로 정렬해 둔다 → 조 안 순서도 그대로
        out.setdefault(r.get("grp") or "?", []).append(r)
    return dict(sorted(out.items()))


def _draw_group_r16(winners, runners):
    """조 1위(winners: [(조, team_id, country)]) vs 다른 조 2위 — 같은 나라도 되도록 피한다."""
    best, best_c = None, None
    for _try in range(200):
        order = runners[:]
        random.shuffle(order)
        bad = sum(1 for w, r in zip(winners, order) if w[0] == r[0])
        if bad:
            continue
        conf = sum(1 for w, r in zip(winners, order) if w[2] and w[2] == r[2])
        if best_c is None or conf < best_c:
            best, best_c = order, conf
        if conf == 0:
            break
    if best is None:   # 같은 조를 못 피하는 경우는 조가 1개뿐일 때뿐 — 그대로 짝짓는다
        best = runners[:]
    return list(zip(winners, best))


def finalize_group_stage(cfg, t, start_knockout_fn=None):
    """조별리그 마감 — 각 조 1·2위 진출(1위 vs 다른 조 2위, 2차전은 1위 홈), 3·4위 탈락."""
    from game_engine import add_log, get_player
    tid = t["id"]
    groups = get_group_standings(cfg, tid)
    p = get_player()
    my_tid = p.get("current_team_id", 0) if p else 0

    winners, runners, eliminated = [], [], []
    for g, rows in groups.items():
        for i, r in enumerate(rows):
            item = (g, r["team_id"], r.get("country") or "")
            if i == 0:
                winners.append(item)
            elif i < GROUP_ADVANCE:
                runners.append(item)
            else:
                eliminated.append((g, i, r))

    conn = get_conn(); c = conn.cursor()
    for _g, _i, r in eliminated:
        c.execute(f"UPDATE {cfg.entry_table} SET alive=0 WHERE tournament_id=? AND team_id=?",
                  (tid, r["team_id"]))
    pairs = _draw_group_r16(winners, runners)
    first_stage = first_stage_for(len(pairs) * 2)
    _two = is_two_leg(cfg, t)
    for slot, (w, r) in enumerate(pairs):
        if _two:
            insert_tie(c, cfg, tid, first_stage, slot, w[1], r[1], my_tid, cfg.ko_leg_weeks[first_stage])
            continue
        wk = cfg.round_weeks.get(first_stage, cfg.round_weeks["R16"])
        is_my = 1 if my_tid in (w[1], r[1]) else 0
        c.execute(f"""INSERT INTO {cfg.match_table}
                     (tournament_id, stage, week, home_team_id, away_team_id,
                      home_score, away_score, is_my, slot, my_team_id)
                     VALUES(?,?,?,?,?,-1,-1,?,?,?)""",
                  (tid, first_stage, wk, w[1], r[1], is_my, slot, my_tid if is_my else 0))
    c.execute(f"UPDATE {cfg.tournament_table} SET status='ko', first_stage=? WHERE id=?", (first_stage, tid))
    conn.commit()
    conn.close()

    add_log(f"🏆 {t['name']} 조별리그 종료 → 각 조 1·2위 {cfg.stage_ko.get(first_stage, first_stage)} 진출", "event")
    if my_tid:
        mine = next(((g, i, r) for g, i, r in eliminated if r["team_id"] == my_tid), None)
        if mine:
            g, i, r = mine
            record_my_exit(cfg, t, f"조별리그 {g}조 {i + 1}위 ({r['w']}승{r['d']}무{r['l']}패, {r['pts']}점)")


def my_group_view(cfg, t, my_tid):
    """[UI] 조별리그 형식 대회에서 내 팀이 속한 조 순위표 — get_my_league_standings 반환 형식(+group)."""
    groups = get_group_standings(cfg, t["id"])
    for g, rows in groups.items():
        if any(r["team_id"] == my_tid for r in rows):
            return {"standings": rows, "my_team_id": my_tid, "group": g, "format": "group",
                    "direct_cut": GROUP_ADVANCE, "playoff_cut": GROUP_ADVANCE}
    return None


def first_stage_for(n):
    """champions_engine._first_stage_for와 완전히 동일."""
    if n >= 32:
        return "R32"
    if n >= 16:
        return "R16"
    if n >= 8:
        return "QF"
    if n >= 4:
        return "SF"
    return "F"


def league_phase_pairs(entries, games, my_tid):
    """champions_engine._league_phase_pairs와 완전히 동일."""
    n = len(entries)
    best_order, best_conflicts = None, None
    for _try in range(6):
        order = entries[:]
        random.shuffle(order)
        rounds = generate_round_robin(n)[:games]
        conflicts = sum(
            1 for rd in rounds for a, b in rd
            if order[a]["country"] == order[b]["country"])
        if best_conflicts is None or conflicts < best_conflicts:
            best_order, best_conflicts = order, conflicts
        if conflicts == 0:
            break

    rounds = generate_round_robin(n)[:games]
    pairs = []
    for rd_idx, rd in enumerate(rounds):
        for a, b in rd:
            home, away = (best_order[a], best_order[b]) if rd_idx % 2 == 0 \
                         else (best_order[b], best_order[a])
            pairs.append((rd_idx, home, away))
    return pairs


# ─────────────────────────────────────────────
# B그룹 — 로직 동일, cfg로 테이블명/문자열만 주입
# ─────────────────────────────────────────────

_entry_cache: dict = {}


def clear_entry_cache():
    _entry_cache.clear()
    _GROUP_T_CACHE.clear()   # [2026-12-21] 조별리그 형식 판정 캐시도 같이(새 게임에서 대회 id가 다시 쓰일 수 있다)


def entry(cfg, tid, team_id):
    """champions_engine._entry와 동일(테이블명만 cfg)."""
    key = (cfg.match_table, tid, team_id)
    cached = _entry_cache.get(key)
    if cached is not None:
        return cached
    conn = get_conn()
    row = conn.execute(
        f"SELECT * FROM {cfg.entry_table} WHERE tournament_id=? AND team_id=?",
        (tid, team_id)).fetchone()
    conn.close()
    result = dict(row) if row else {"team_name": "?", "flag": "", "ovr": 50}
    _entry_cache[key] = result
    return result


def entry_from(lg, standing_row, cl_rank=1):
    """champions_engine._entry_from과 완전히 동일 — 대회 무관 공용."""
    from game_engine import get_conn as _gc
    tid = standing_row["id"]
    conn = _gc()
    row = conn.execute("SELECT AVG(ovr) AS v FROM ai_players WHERE team_id=?", (tid,)).fetchone()
    conn.close()
    ovr = (row["v"] if row and row["v"] else 50) + random.uniform(-2, 2)
    return {
        "team_id": tid,
        "team_name": standing_row["name"],
        "flag": lg["flag"],
        "country": lg["country"],
        "grade": lg["grade"],
        "ovr": ovr,
        "cl_rank": cl_rank,
    }


def build_tournament(cfg, year, continent, entries, my_tid, team_cap, games):
    """champions_engine._build_tournament과 동일 — team_cap/games는 호출부
    (각 대회 엔진의 C그룹 함수)가 넘겨준다."""
    name = cfg.competition_name_by_continent.get(continent, cfg.award_prefix)

    entries.sort(key=lambda e: e["ovr"], reverse=True)
    # [2026-12-21] 2024년 대회까지 유럽은 32팀 8개 조 조별리그(위 GROUP_FORMAT_* 주석). 조가 2개 이상 안
    # 나오면(참가팀 8팀 미만) 예전처럼 리그 스테이지로 만든다.
    group_fmt = uses_group_format(year, continent)
    if group_fmt:
        n = min(len(entries), team_cap, GROUP_FORMAT_TEAMS)
        n -= n % GROUP_SIZE
        if n // GROUP_SIZE < 2:
            group_fmt = False
    if not group_fmt:
        n = len(entries) - (len(entries) % 2)
        n = min(n, team_cap)
    entries = entries[:n]
    if not group_fmt and n < games + 1:
        return None

    my_in = 1 if (my_tid and any(e["team_id"] == my_tid for e in entries)) else 0
    my_reg_tid = my_tid if my_in else 0

    conn = get_conn()
    c = conn.cursor()
    c.execute(f"""INSERT INTO {cfg.tournament_table}(year, continent, name, status,
                    my_in, my_team_id, my_qualified)
                 VALUES(?,?,?,?,?,?,?)""",
              (year, continent, name, "league", my_in, my_reg_tid, my_in))
    tid = c.lastrowid

    if group_fmt:
        # [2026-12-21] 포트 4개(전력순 8팀씩) 조 추첨 → 조당 홈·원정 6경기. 경기 행은 stage='league' + grp.
        groups = draw_groups(entries)
        grp_of = {e["team_id"]: _GROUP_LETTERS[gi] for gi, g in enumerate(groups) for e in g}
        entry_rows = [(tid, e["team_id"], e["team_name"], e["flag"],
                       e["country"], e["grade"], e["ovr"], grp_of.get(e["team_id"])) for e in entries]
        c.executemany(f"""INSERT INTO {cfg.entry_table}
                             (tournament_id, team_id, team_name, flag, country,
                              grade, ovr, alive, grp)
                             VALUES(?,?,?,?,?,?,?,1,?)""", entry_rows)
        match_rows = []
        for letter, wk, home, away in group_match_rows(groups):
            is_my = 1 if my_tid in (home["team_id"], away["team_id"]) else 0
            match_rows.append((tid, "league", wk, home["team_id"], away["team_id"], is_my,
                               my_tid if is_my else 0, letter))
        c.executemany(f"""INSERT INTO {cfg.match_table}
                                 (tournament_id, stage, week,
                                  home_team_id, away_team_id,
                                  home_score, away_score, is_my, slot, my_team_id, grp)
                                 VALUES(?,?,?,?,?,-1,-1,?,0,?,?)""", match_rows)
        _GROUP_T_CACHE[(cfg.entry_table, int(tid))] = True
    else:
        entry_rows = [(tid, e["team_id"], e["team_name"], e["flag"],
                       e["country"], e["grade"], e["ovr"]) for e in entries]
        c.executemany(f"""INSERT INTO {cfg.entry_table}
                             (tournament_id, team_id, team_name, flag, country,
                              grade, ovr, alive)
                             VALUES(?,?,?,?,?,?,?,1)""", entry_rows)

        w0 = cfg.league_weeks[0]
        match_rows = []
        for rd_idx, home, away in league_phase_pairs(entries, games, my_tid):
            wk = w0 + rd_idx
            is_my = 1 if my_tid in (home["team_id"], away["team_id"]) else 0
            # [2026-09 신설] "그 경기 당시 내 팀"을 경기 행에 같이 박는다 —
            # cup_matches.my_team_id와 완전히 같은 원칙(database.py 주석 참고).
            # 대회 단위 my_team_id는 이적 시 갱신되므로(resync_my_registration)
            # 과거 경기의 홈/원정 판정 기준으로 쓸 수 없다.
            match_rows.append((tid, "league", wk,
                       home["team_id"], away["team_id"], is_my,
                       my_tid if is_my else 0))
        c.executemany(f"""INSERT INTO {cfg.match_table}
                                 (tournament_id, stage, week,
                                  home_team_id, away_team_id,
                                  home_score, away_score, is_my, slot, my_team_id)
                                 VALUES(?,?,?,?,?,-1,-1,?,0,?)""", match_rows)
        _GROUP_T_CACHE[(cfg.entry_table, int(tid))] = False
    c.execute(f"UPDATE {cfg.tournament_table} SET status='league', first_stage='league' WHERE id=?",
              (tid,))
    if getattr(cfg, "ko_leg_weeks", None):
        # [2026-11-13] 새로 만드는 대회는 홈·원정 2경기 형식. 예전 대회 행(ko_legs=1)은 그대로 단판으로 읽힌다.
        c.execute(f"UPDATE {cfg.tournament_table} SET ko_legs=2 WHERE id=?", (tid,))
    conn.commit()
    conn.close()
    return tid


def sim_ai_match(cfg, t, m, my_played=False, conn=None, reason="injury", batch=None, p=None,
                 forced=None):
    """champions_engine._sim_ai_match와 동일(테이블명·로그 접두사만 cfg).

    [2026-08 최적화] p를 넘기면 get_player() 재조회를 생략한다 —
    process_one이 미처리 경기 개수만큼 이 함수를 루프 안에서 부르므로,
    호출부가 이미 조회해둔 p를 그대로 넘기면 그 루프 전체에서 DB 왕복이
    한 번으로 줄어든다."""
    from game_engine import add_log, get_player, _gen_score, _week_intl_cl_day
    if p is None:
        p = get_player()
    he = entry(cfg, t["id"], m["home_team_id"])
    ae = entry(cfg, t["id"], m["away_team_id"])

    # [2026-10 6번 ③-1 확장] 챔스·유로파·컨퍼런스 AI 경기에 감독 능력 보정
    # (리그와 같은 constants.manager_match_bonus, 내 팀 경기는 0). 승부차기는 그대로.
    _hm = _am = 0.0
    if getattr(cfg, "manager_bonus", False):
        from game_engine import _mgr_match_bonus_pair
        _hm, _am = _mgr_match_bonus_pair(None, m["home_team_id"], m["away_team_id"])
    pso_winner, pso_score = 0, ""
    is_ko = (m["stage"] != "league")
    # [2026-11-13] 홈·원정 2경기: 1차전은 연장·승부차기 없이 끝나고, 2차전은 "합산" 동점일 때만 연장→승부차기.
    _leg = leg_of(m)
    _agg = (0, 0)
    if _leg == 2:
        _own_c = conn is None
        _cc = get_conn() if _own_c else conn
        _agg = agg_before(_cc, cfg, m)
        if _own_c:
            _cc.close()
    _et = is_ko and _leg != 1
    _g2 = None
    if forced is None:
        # [G2] 사용자 감독 팀·구단주 구단 경기 → 체인 엔진(controlled_matches). 대상이 아니면 None.
        from match_sim import controlled_matches as _cm
        _g2_neutral = m["stage"] in cfg.neutral_stages
        _g2_t = _cm.target_team_ids()
        if _g2_t and (m["home_team_id"] in _g2_t or m["away_team_id"] in _g2_t):
            from game_engine import _home_advantage
            _g2 = _cm.sim_target_match(
                m["home_team_id"], m["away_team_id"],
                home_adv=(0.0 if _g2_neutral else _home_advantage()), extra_time=_et,
                agg_home=_agg[0], agg_away=_agg[1],
                comp_name=stage_label(f"{t['name']} {stage_ko_of(cfg, m, '')}".strip(), _leg),
                kind={"유로파리그": "europa", "컨퍼런스리그": "conference", "슈퍼컵": "supercup"}.get(
                    cfg.award_prefix, "cl"),
                week=m.get("week"), day=m.get("day"), targets=_g2_t,
                strength_rule=cont_strength_rule(cfg, t))   # [2026-11] 대회별 전력 가산(D) + 득점 배율
        if _cm.covered(cfg.entry_table, cfg.match_table, t["id"]):
            # [2026-10 A안] 내가 참가하는 대회의 AI 경기 — 엔진으로 돌려 실측 기록(controlled_matches.sim_cover_match)
            from game_engine import _home_advantage as _ha_cov
            _g2 = _cm.sim_cover_match(
                m["home_team_id"], m["away_team_id"],
                home_adv=(0.0 if _g2_neutral else _ha_cov()), extra_time=_et,
                agg_home=_agg[0], agg_away=_agg[1],
                comp={"sc_tournaments": "sc", "domestic_sc_tournaments": "dsc"}.get(cfg.tournament_table, "cl"),
                tkey=f"{cfg.tournament_table}:{t['id']}", targets=_g2_t, prior=_g2,
                strength_rule=cont_strength_rule(cfg, t),   # [2026-11] 대회별 전력 가산(D) + 득점 배율
                match_ctx=__import__("squad.team_plan", fromlist=["team_plan"]).match_ctx(
                    ("super_cup" if cfg.match_table == "sc_matches" else "cont"), m["stage"], cfg.match_table,
                    m["id"], m.get("tournament_id"), m.get("day")))   # [2026-12-12 B 확장] AI끼리 엔진 경기 로테이션
        if _g2 is not None:
            forced = (_g2["hs"], _g2["as"])
    if forced is not None:
        # [G1] 내 팀 경기(내가 결장) — 체인 엔진이 낸 스코어(연장 포함)를 그대로 쓴다.
        # 연장 후에도 비기면 승부차기는 예전과 같은 resolve_pso.
        hs, as_ = forced
        if is_ko and needs_decider(_leg, hs, as_, _agg):
            # [2026-11] 승부차기도 경기 전력(아래 AI 경로와 같은 cont_ai_strength) — 참가 명단 ovr는 대진 시드 값.
            _pw_f = CONT_AI_PRESTIGE_WEIGHT.get(cfg.match_table) if CONT_AI_LEAGUE_FORMULA else None
            if _pw_f is not None:
                _ph, _pa = (cont_ai_strength(m["home_team_id"], _pw_f, conn),
                            cont_ai_strength(m["away_team_id"], _pw_f, conn))
            else:
                _ph, _pa = he["ovr"], ae["ovr"]
            from competition import shootout as _so   # [2026-12-01] 승부차기 공통 시스템(킥별)
            win_home, pso_score, _pso_res = _so.resolve_club(
                m["home_team_id"], m["away_team_id"], _ph, _pa, sim=(_g2 or {}).get("sim"),
                comp=cfg.match_table, neutral=(m["stage"] in cfg.neutral_stages), conn=conn)
            pso_winner = m["home_team_id"] if win_home else m["away_team_id"]
            if _g2 is not None:
                _cm.note_pso(_g2, win_home, pso_score, _pso_res)
    else:
        _neutral = m["stage"] in cfg.neutral_stages
        _pw = CONT_AI_PRESTIGE_WEIGHT.get(cfg.match_table) if CONT_AI_LEAGUE_FORMULA else None
        if _pw is not None:
            # [2026-10] 챔스·유로파·컨퍼런스 AI 경기 — 위 CONT_AI_PRESTIGE_WEIGHT 주석.
            h_str = cont_ai_strength(m["home_team_id"], _pw, conn)
            a_str = cont_ai_strength(m["away_team_id"], _pw, conn)
            outcome = cont_ai_outcome(h_str, a_str, neutral=_neutral, h_mgr=_hm, a_mgr=_am)
        else:
            h_str, a_str = he["ovr"], ae["ovr"]
            outcome = match_outcome(h_str, a_str, neutral=_neutral, h_mgr=_hm, a_mgr=_am)
        if outcome == "draw" and is_ko and _leg == 0:
            from competition import shootout as _so   # [2026-12-01] 승부차기 공통 시스템(킥별) — AI 경기는 고정 주전 11명
            win_home, pso_score, _pso_res = _so.resolve_club(m["home_team_id"], m["away_team_id"], h_str, a_str,
                                                             comp=cfg.match_table, neutral=_neutral, conn=conn)
            pso_winner = m["home_team_id"] if win_home else m["away_team_id"]
        _gm = cont_comp_goal_mult(t, cfg.match_table)   # [2026-10-30] 대항전 득점환경(정의부 주석)
        hs, as_ = (_gen_score(outcome, h_str - a_str, goal_mult=_gm, top=(h_str, a_str)) if _gm != 1.0
                   else _gen_score(outcome, h_str - a_str, top=(h_str, a_str)))
        if _leg == 2 and needs_decider(2, hs, as_, _agg):
            # [2026-11-13] 2차전 합산 동점 → 승부차기(AI 확률표 경로는 예전 단판처럼 연장 구간 없이 바로)
            from competition import shootout as _so   # [2026-12-01] 승부차기 공통 시스템(킥별)
            win_home, pso_score, _pso_res = _so.resolve_club(m["home_team_id"], m["away_team_id"], h_str, a_str,
                                                             comp=cfg.match_table, neutral=_neutral, conn=conn)
            pso_winner = m["home_team_id"] if win_home else m["away_team_id"]

    # [2026-10 버그수정] 경기마다 날짜가 미리 정해진 대회(슈퍼컵 sc_matches.day)는 그 날을 그대로 둔다 —
    # 예전엔 내 경기를 "그 주 대회 요일"(_week_intl_cl_day)로 덮어써서, 준결승이 끝나면 준결승 날짜가
    # 바뀌고 그 바뀐 날을 기준으로 결승·3·4위전 날짜가 다시 계산돼 미리 보여준 "(미정)" 날과 어긋났다.
    # day가 0/NULL인 대회(유로파·컨퍼런스)는 예전과 같다.
    day = (m.get("day") or _week_intl_cl_day(m["week"], p or {})) if m["is_my"] else m.get("day")

    _absence = reason if m["is_my"] else None
    _row = (hs, as_, pso_winner, pso_score, day, _absence, m["id"])
    if batch is not None:
        batch.append(_row)
    else:
        _own = conn is None
        if _own:
            conn = get_conn()
        conn.execute(f"""UPDATE {cfg.match_table} SET home_score=?, away_score=?,
                        pso_winner=?, pso_score=?, day=?, my_absence_reason=? WHERE id=?""",
                     _row)
        if _own:
            conn.commit()
            conn.close()

    if m["is_my"]:
        my_tid = p.get("current_team_id", 0) if p else 0
        if my_tid in (m["home_team_id"], m["away_team_id"]):
            stage_ko = stage_label(stage_ko_of(cfg, m, ""), _leg)
            pso_txt = f"  (승부차기 {pso_score})" if pso_winner else ""
            if _leg == 2:   # [2026-11-13] 2차전은 합산 스코어도 같이
                pso_txt = f"  (합계 {_agg[0] + hs}-{_agg[1] + as_})" + pso_txt
            add_log(f"🏆 {t['name']} {stage_ko}  "
                    f"{he['flag']}{he['team_name']} {hs}-{as_} {ae['flag']}{ae['team_name']}{pso_txt}",
                    "match")
            if not my_played:
                _reason_ko = {"injury": "부상", "suspension": "출전정지", "bench": "벤치"}.get(reason, reason)
                add_log(f"   🚑 {_reason_ko}(으)로 {cfg.award_prefix} 경기 결장", "match")


def get_league_standings(cfg, tid):
    """champions_engine.get_cl_league_standings와 동일(테이블명만 cfg)."""
    conn = get_conn()
    entries = [dict(r) for r in conn.execute(
        f"SELECT * FROM {cfg.entry_table} WHERE tournament_id=?", (tid,)).fetchall()]
    matches = [dict(r) for r in conn.execute(
        f"""SELECT * FROM {cfg.match_table} WHERE tournament_id=?
           AND stage='league' AND home_score>=0""", (tid,)).fetchall()]
    conn.close()

    tbl = {e["team_id"]: {"team_id": e["team_id"], "team_name": e["team_name"],
                          "flag": e["flag"], "ovr": e["ovr"],
                          "country": e["country"] if "country" in e.keys() else "",
                          "grp": e.get("grp") or "",   # [2026-12-21] 조별리그 형식 대회의 조 이름(아니면 '')
                          "p": 0, "w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0, "pts": 0}
           for e in entries}
    for m in matches:
        h, a = tbl.get(m["home_team_id"]), tbl.get(m["away_team_id"])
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


def finalize_league_phase(cfg, t, direct_cut, po_pool, playoff_week, start_knockout_fn):
    """champions_engine._finalize_league_phase와 동일 — direct_cut/po_pool/
    playoff_week은 호출부(각 대회 엔진)가 자기 C그룹 상수로 계산해 넘긴다.
    start_knockout_fn: 이 모듈의 start_knockout을 그대로 넘기되, 호출부가
    자기 team_cap 등을 이미 partial로 바인딩해서 넘긴다(순환 의존 회피)."""
    from game_engine import add_log, get_player
    tid = t["id"]
    if is_group_tournament(cfg, t):   # [2026-12-21] 2024년까지 유럽 — 조 1·2위 16강
        finalize_group_stage(cfg, t, start_knockout_fn)
        return

    rows = get_league_standings(cfg, tid)
    direct = rows[:direct_cut]
    playoff_teams = rows[direct_cut:direct_cut + po_pool]
    eliminated = rows[direct_cut + po_pool:]

    p = get_player()
    my_tid = p.get("current_team_id", 0) if p else 0

    conn = get_conn(); c = conn.cursor()
    for r in eliminated:
        c.execute(f"UPDATE {cfg.entry_table} SET alive=0 WHERE tournament_id=? AND team_id=?",
                  (tid, r["team_id"]))

    half = len(playoff_teams) // 2
    seeded, unseeded = playoff_teams[:half], playoff_teams[half:]
    po_pairs = list(zip(seeded, reversed(unseeded)))

    if po_pairs:
        _two = is_two_leg(cfg, t)
        for slot, (home, away) in enumerate(po_pairs):
            if _two:   # [2026-11-13] 홈·원정 2경기(1차전 하위 시드 홈)
                insert_tie(c, cfg, tid, "PO", slot, home["team_id"], away["team_id"], my_tid,
                           cfg.ko_leg_weeks["PO"])
                continue
            is_my = 1 if my_tid in (home["team_id"], away["team_id"]) else 0
            c.execute(f"""INSERT INTO {cfg.match_table}
                         (tournament_id, stage, week, home_team_id, away_team_id,
                          home_score, away_score, is_my, slot, my_team_id)
                         VALUES(?,?,?,?,?,-1,-1,?,?,?)""",
                      (tid, "PO", playoff_week,
                       home["team_id"], away["team_id"], is_my, slot,
                       my_tid if is_my else 0))
        c.execute(f"UPDATE {cfg.tournament_table} SET status='playoff' WHERE id=?", (tid,))
        conn.commit()
        conn.close()
    else:
        conn.commit()
        conn.close()
        start_knockout_fn(t, [r["team_id"] for r in direct])

    add_log(f"🏆 {t['name']} 리그 스테이지 종료 → 1~{direct_cut}위 직행, "
            f"{direct_cut+1}~{direct_cut+po_pool}위 플레이오프", "event")
    if my_tid and any(r["team_id"] == my_tid for r in eliminated):
        my_rank = next((i + 1 for i, r in enumerate(rows) if r["team_id"] == my_tid), 0)
        my_row = next((r for r in rows if r["team_id"] == my_tid), None)
        if my_rank and my_row:
            result_txt = (f"리그 스테이지 {my_rank}위 "
                          f"({my_row['w']}승{my_row['d']}무{my_row['l']}패, {my_row['pts']}점)")
        else:
            result_txt = "리그 스테이지"
        record_my_exit(cfg, t, result_txt)


def finalize_playoff(cfg, t, start_knockout_fn):
    """champions_engine._finalize_playoff와 동일."""
    from game_engine import add_log, get_player
    tid = t["id"]
    conn = get_conn()
    po_matches = [dict(r) for r in conn.execute(
        f"SELECT * FROM {cfg.match_table} WHERE tournament_id=? AND stage='PO' ORDER BY slot",
        (tid,)).fetchall()]
    direct_ids = [r["team_id"] for r in conn.execute(
        f"SELECT team_id FROM {cfg.entry_table} WHERE tournament_id=? AND alive=1", (tid,)).fetchall()]
    conn.close()

    p = get_player()
    my_tid = p.get("current_team_id", 0) if p else 0

    winners, losers = [], []
    if is_two_leg(cfg, t):
        # [2026-11-13] 1·2차전 합산으로 진출팀(2차전이 끝나야 확정)
        finalize_ties(cfg, t)
        _results = [(res["winner"], res["loser"])
                    for res in (tie_result(rows) for rows in group_ties(po_matches).values())]
    else:
        _results = []
        for m in po_matches:
            w = winner_of(m)
            _results.append((w, m["away_team_id"] if w == m["home_team_id"] else m["home_team_id"]))
    conn = get_conn(); c = conn.cursor()
    for w, l in _results:
        winners.append(w)
        losers.append(l)
        c.execute(f"UPDATE {cfg.entry_table} SET alive=0 WHERE tournament_id=? AND team_id=?", (tid, l))
        if my_tid and l == my_tid:
            conn.commit(); conn.close()
            record_my_exit(cfg, t, "플레이오프")
            conn = get_conn(); c = conn.cursor()
    conn.commit(); conn.close()

    po_team_ids = {m["home_team_id"] for m in po_matches} | {m["away_team_id"] for m in po_matches}   # 2경기여도 같은 두 팀
    direct_only = [tid_ for tid_ in direct_ids if tid_ not in po_team_ids]
    qualifiers = direct_only + winners

    add_log(f"🏆 {t['name']} 플레이오프 종료 → {cfg.stage_ko.get(first_stage_for(len(qualifiers)), '')} 진출팀 확정", "event")
    start_knockout_fn(t, qualifiers, direct_ids=direct_only, winner_ids=winners)


def start_knockout(cfg, t, qualifier_ids, round_weeks, direct_ids=None, winner_ids=None):
    """champions_engine._start_knockout과 동일 — round_weeks는 호출부의
    CL_ROUND_WEEKS 상당 딕셔너리를 그대로 넘긴다."""
    from game_engine import get_player
    tid = t["id"]
    conn = get_conn()
    infos = {r["team_id"]: dict(r) for r in conn.execute(
        f"SELECT * FROM {cfg.entry_table} WHERE tournament_id=?", (tid,)).fetchall()}
    conn.close()

    if direct_ids and winner_ids and len(direct_ids) == len(winner_ids):
        d_sorted = sorted(direct_ids, key=lambda tid_: infos.get(tid_, {}).get("ovr", 0), reverse=True)
        w_sorted = sorted(winner_ids, key=lambda tid_: infos.get(tid_, {}).get("ovr", 0))
        pairs = list(zip(d_sorted, w_sorted))
    else:
        ranked = sorted(qualifier_ids, key=lambda tid_: infos.get(tid_, {}).get("ovr", 0), reverse=True)
        half = len(ranked) // 2
        top, bottom = ranked[:half], ranked[half:]
        pairs = list(zip(top, reversed(bottom)))

    first_stage = first_stage_for(len(qualifier_ids))
    next_week = round_weeks.get(first_stage, round_weeks["R16"])

    p = get_player()
    my_tid = p.get("current_team_id", 0) if p else 0

    conn = get_conn(); c = conn.cursor()
    _two = is_two_leg(cfg, t)
    for slot, (home, away) in enumerate(pairs):
        if _two:   # [2026-11-13] 홈·원정 2경기(1차전 하위 시드 홈, 2차전 상위 시드 홈)
            insert_tie(c, cfg, tid, first_stage, slot, home, away, my_tid, cfg.ko_leg_weeks[first_stage])
            continue
        is_my = 1 if my_tid in (home, away) else 0
        c.execute(f"""INSERT INTO {cfg.match_table}
                     (tournament_id, stage, week, home_team_id, away_team_id,
                      home_score, away_score, is_my, slot, my_team_id)
                     VALUES(?,?,?,?,?,-1,-1,?,?,?)""",
                  (tid, first_stage, next_week, home, away, is_my, slot,
                   my_tid if is_my else 0))
    c.execute(f"UPDATE {cfg.tournament_table} SET status='ko', first_stage=? WHERE id=?",
              (first_stage, tid))
    conn.commit()
    conn.close()


def advance_round(cfg, t, cur_stage, next_stage, round_weeks):
    """champions_engine._advance_round와 동일."""
    from game_engine import add_log, get_player
    tid = t["id"]
    conn = get_conn()
    cur = [dict(r) for r in conn.execute(
        f"""SELECT * FROM {cfg.match_table} WHERE tournament_id=? AND stage=?
           ORDER BY slot""", (tid, cur_stage)).fetchall()]
    conn.close()
    if not cur:
        return

    p = get_player()
    my_tid = p.get("current_team_id", 0) if p else 0
    cur_stage_ko = cfg.stage_ko.get(cur_stage, "")
    next_week = round_weeks[next_stage]

    _two = is_two_leg(cfg, t)
    # [2026-11-13] 2경기 형식은 3·4위전이 없다 — 4강 패자도 여기서 바로 탈락("4강") 처리.
    is_sf = (cur_stage == "SF") and not _two

    if _two:
        finalize_ties(cfg, t)
        _results = [(slot, res["winner"], res["loser"])
                    for (_stg, slot), res in ((k, tie_result(v)) for k, v in group_ties(cur).items())]
    else:
        _results = []
        for m in cur:
            w = winner_of(m)
            _results.append((m["slot"], w, m["away_team_id"] if w == m["home_team_id"] else m["home_team_id"]))

    winners = []
    losers  = []
    conn = get_conn()
    c = conn.cursor()
    exit_label = cur_stage_ko
    for _slot, w, loser in _results:
        winners.append((_slot, w))
        if not is_sf:
            c.execute(f"UPDATE {cfg.entry_table} SET alive=0 WHERE tournament_id=? AND team_id=?",
                      (tid, loser))
            if my_tid and loser == my_tid:
                conn.commit(); conn.close()
                record_my_exit(cfg, t, exit_label)
                conn = get_conn(); c = conn.cursor()
        else:
            losers.append(loser)

    winners.sort()
    for slot in range(0, len(winners), 2):
        if slot + 1 >= len(winners):
            break
        home, away = winners[slot][1], winners[slot + 1][1]
        if _two:   # [2026-11-13] 다음 라운드도 홈·원정 2경기(결승만 단판) — 대진 위쪽 팀이 2차전 홈
            insert_tie(c, cfg, tid, next_stage, slot // 2, home, away, my_tid, cfg.ko_leg_weeks[next_stage])
            continue
        is_my = 1 if my_tid in (home, away) else 0
        c.execute(f"""INSERT INTO {cfg.match_table}
                     (tournament_id, stage, week, home_team_id, away_team_id,
                      home_score, away_score, is_my, slot, my_team_id)
                     VALUES(?,?,?,?,?,-1,-1,?,?,?)""",
                  (tid, next_stage, next_week, home, away, is_my, slot // 2,
                   my_tid if is_my else 0))

    if is_sf and len(losers) == 2:
        tp_home, tp_away = losers[0], losers[1]
        tp_week = round_weeks["TP"]
        is_my_tp = 1 if my_tid in (tp_home, tp_away) else 0
        c.execute(f"""INSERT INTO {cfg.match_table}
                     (tournament_id, stage, week, home_team_id, away_team_id,
                      home_score, away_score, is_my, slot, my_team_id)
                     VALUES(?,?,?,?,?,-1,-1,?,999,?)""",
                  (tid, "TP", tp_week, tp_home, tp_away, is_my_tp,
                   my_tid if is_my_tp else 0))
        te_h = entry(cfg, tid, tp_home); te_a = entry(cfg, tid, tp_away)
        add_log(f"🥉 {t['name']} 3/4위전: {te_h['team_name']} vs {te_a['team_name']} ({tp_week}주차)", "event")

    conn.commit()
    conn.close()
    if t["my_in"]:
        conn = get_conn()
        mr = conn.execute(f"SELECT my_result FROM {cfg.tournament_table} WHERE id=?", (tid,)).fetchone()
        conn.close()
        if not (mr and mr["my_result"]):
            add_log(f"🏆 {t['name']} {cur_stage_ko} 종료 → {cfg.stage_ko[next_stage]} 대진 확정", "event")


def finish_tournament(cfg, t, award_fn=None):
    """champions_engine._finish_tournament과 동일. award_fn: 시상 함수(2차
    이동 전까지는 None으로 넘겨 시상 단계만 건너뛸 수 있음)."""
    from game_engine import add_log, get_player
    tid = t["id"]
    conn = get_conn()
    fm = conn.execute(
        f"""SELECT * FROM {cfg.match_table} WHERE tournament_id=? AND stage='F'
           AND home_score>=0 ORDER BY id DESC LIMIT 1""", (tid,)).fetchone()
    tp = conn.execute(
        f"""SELECT * FROM {cfg.match_table} WHERE tournament_id=? AND stage='TP'
           AND home_score>=0 ORDER BY id DESC LIMIT 1""", (tid,)).fetchone()
    conn.close()
    if not fm:
        return
    fm = dict(fm)
    winner = winner_of(fm)
    runner = fm["away_team_id"] if winner == fm["home_team_id"] else fm["home_team_id"]

    third = fourth = None
    if tp:
        tp = dict(tp)
        third  = winner_of(tp)
        fourth = tp["away_team_id"] if third == tp["home_team_id"] else tp["home_team_id"]

    conn = get_conn()
    conn.execute(f"UPDATE {cfg.tournament_table} SET status='done', winner_team_id=? WHERE id=?",
                 (winner, tid))
    conn.execute(f"UPDATE {cfg.entry_table} SET alive=0 WHERE tournament_id=? AND team_id=?",
                 (tid, runner))
    if fourth:
        conn.execute(f"UPDATE {cfg.entry_table} SET alive=0 WHERE tournament_id=? AND team_id=?",
                     (tid, fourth))
    from constants import MOMENTUM_START_BY_TYPE
    conn.execute("UPDATE teams SET momentum_type=?, momentum_seasons_left=? WHERE id=?",
                 (cfg.momentum_type, MOMENTUM_START_BY_TYPE[cfg.momentum_type], winner))
    conn.commit()
    conn.close()

    we = entry(cfg, tid, winner)
    add_log(f"🏆 {t['name']} 우승: {we['flag']}{we['team_name']}!", "event")
    if third:
        te = entry(cfg, tid, third)
        add_log(f"🥉 {t['name']} 3위: {te['flag']}{te['team_name']}", "event")

    p = get_player()
    my_tid = p.get("current_team_id", 0) if p else 0
    # [2026-09 버그수정, 신민용 리포트: "아시아 챔스 뛰고 시즌 중 아스날로
    # 이적했는데, 내가 가기 전에 아스날이 딴 유럽 챔스 우승이 내 발롱도르
    # 점수로 들어온다"] 여기서 my_tid는 "지금 이 순간(대회가 끝난 시점)
    # 내 소속팀"인데, 이걸 그대로 winner/runner/third/fourth와 비교하면
    # 이 대회와 등록 당시(build_tournament 시점) 전혀 무관했던 팀으로
    # 이적한 뒤에도, 마침 그 팀이 이 대회 우승팀이면 "내가 우승했다"고
    # 잘못 기록해버린다 — 실제로 이 대회에서 단 한 경기도 안 뛰었어도.
    # t["my_team_id"](등록 당시 내 팀)가 지금 내 팀과 같을 때만, 즉
    # 시즌 내내(또는 최소한 이 대회 등록 시점부터) 계속 그 팀에 있었을
    # 때만 이 대회 결과를 내 걸로 인정한다 — get_my_champions_matches가
    # 이미 쓰고 있던 "등록 당시 팀과 현재 팀이 같을 때만 내 대회로 본다"
    # 원칙(스케줄 화면)을 결과 기록에도 똑같이 적용.
    if my_tid and t.get("my_in") and t.get("my_team_id") == my_tid:
        if my_tid == winner:
            record_my_exit(cfg, t, "우승")
        elif my_tid == runner:
            record_my_exit(cfg, t, "준우승")
        elif my_tid == third:
            record_my_exit(cfg, t, "3위")
        elif my_tid == fourth:
            record_my_exit(cfg, t, "4위")

    if award_fn:
        award_fn(t, my_tid)


# 결과별 보상(명성/인기/행복) — champions_engine._REWARD와 동일 값을
# 그대로 재사용한다(대회 등급이 달라도 "우승/준우승/..." 보상 체계 자체는
# 공용). champions_engine에 이미 정의돼 있으므로 여기서는 import.
def _get_reward_table():
    from competition.champions_engine import _REWARD
    return _REWARD


def record_my_exit(cfg, t, result):
    """champions_engine._record_my_exit과 동일."""
    from game_engine import add_log, get_player, update_player
    p = get_player()
    if not p:
        return
    my_tid = p.get("current_team_id", 0)

    conn = get_conn()
    conn.execute(f"UPDATE {cfg.tournament_table} SET my_result=? WHERE id=?", (result, t["id"]))
    te = conn.execute(
        f"SELECT team_name, country FROM {cfg.entry_table} WHERE tournament_id=? AND team_id=?",
        (t["id"], my_tid)).fetchone()
    conn.commit()
    conn.close()
    _raw_name = te["team_name"] if te else ""
    team_name = _raw_name

    save_trophy(cfg, t["year"], team_name, t["name"], result)

    conn = get_conn()
    agg = conn.execute(
        f"""SELECT COUNT(*) caps, COALESCE(SUM(my_goals),0) g,
                  COALESCE(SUM(my_assists),0) a, COALESCE(AVG(my_rating),0) r
           FROM {cfg.match_table}
           WHERE tournament_id=? AND my_played=1""", (t["id"],)).fetchone()
    exists = conn.execute(
        f"SELECT id FROM {cfg.history_table} WHERE year=? AND competition=?",
        (t["year"], t["name"])).fetchone()
    if not exists:
        conn.execute(f"""INSERT INTO {cfg.history_table}(year, competition, team_name, result,
                                               goals, assists, caps, rating)
                        VALUES(?,?,?,?,?,?,?,?)""",
                     (t["year"], t["name"], team_name, result,
                      agg["g"], agg["a"], agg["caps"], round(agg["r"], 2)))
    conn.commit()
    conn.close()

    _REWARD = _get_reward_table()
    fame_g, pop_g, hap_g = _REWARD.get(result, (0, 0, 0))
    update_player(
        fame=min(100, p.get("fame", 0) + fame_g),
        popularity=min(100, p.get("popularity", 0) + pop_g),
        happiness=max(0, min(100, p.get("happiness", 50) + hap_g)),
    )

    icon = "🏆" if result == "우승" else "🏅"
    add_log(f"{icon} {t['year']}년 {t['name']} 최종 성적: {result}  "
            f"(명성 +{fame_g}, 인기 +{pop_g})", "event")


def process_one(cfg, t, week, league_end_week, playoff_week, round_weeks, stage_order,
                 finalize_league_phase_fn, finalize_playoff_fn,
                 advance_round_fn, finish_tournament_fn):
    """[2026-08 이동] champions_engine._process_one과 완전히 동일한 로직 —
    단일 대회의 이번 주차 이하 미진행 경기를 AI로 시뮬레이션한 뒤, 그
    주차가 리그 스테이지 마감/플레이오프 마감/토너먼트 라운드 마감이면
    그에 맞는 마무리 함수를 호출한다.

    league_end_week/playoff_week/round_weeks: 호출부(각 대회 엔진)가
    자기 C그룹 상수로 계산해 넘긴다.
    finalize_league_phase_fn 등 4개: 각 엔진의 얇은 위임 함수(_finalize_
    league_phase 등)를 그대로 넘긴다 — cfg가 이미 그 함수들 내부에
    바인딩돼 있으므로 여기서는 t/week만 알면 된다.

    [2026-08 최적화] 이 함수 안에서 미처리 경기 개수만큼 sim_ai_match를
    부르므로, get_player()를 여기서 한 번만 조회해 넘긴다."""
    from game_engine import get_player
    p = get_player()
    conn = get_conn()
    pending = [dict(r) for r in conn.execute(
        f"""SELECT * FROM {cfg.match_table}
           WHERE tournament_id=? AND week<=? AND home_score=-1 ORDER BY id""",
        (t["id"], week)).fetchall()]

    # [2026-11-13] 2차전은 1차전 결과(합산)가 있어야 치를 수 있으므로, 같은 호출에 둘 다 남아 있으면
    # 1차전·단판 경기를 먼저 저장한 뒤 2차전을 돌린다(2경기 형식이 아니면 2차전이 없어 예전과 같다).
    _phases = ([m for m in pending if leg_of(m) != 2], [m for m in pending if leg_of(m) == 2])
    for _ph in _phases:
        _batch = []
        for m in _ph:
            sim_ai_match(cfg, t, m, batch=_batch, p=p)
        if _batch:
            conn.executemany(
                f"""UPDATE {cfg.match_table} SET home_score=?, away_score=?,
                   pso_winner=?, pso_score=?, day=?, my_absence_reason=? WHERE id=?""",
                _batch)
        conn.commit()
    finalize_ties(cfg, t, conn)   # 2차전·결승 행에 합산·진출팀 기록(2경기 형식만)
    conn.commit()
    conn.close()

    if week == league_end_week:
        conn = get_conn()
        remain = conn.execute(
            f"SELECT COUNT(*) AS n FROM {cfg.match_table} WHERE tournament_id=? AND stage='league' AND home_score=-1",
            (t["id"],)).fetchone()["n"]
        conn.close()
        if remain == 0:
            finalize_league_phase_fn(t)
        return

    if week == playoff_week:
        conn = get_conn()
        total = conn.execute(
            f"SELECT COUNT(*) AS n FROM {cfg.match_table} WHERE tournament_id=? AND stage='PO'",
            (t["id"],)).fetchone()["n"]
        remain = conn.execute(
            f"SELECT COUNT(*) AS n FROM {cfg.match_table} WHERE tournament_id=? AND stage='PO' AND home_score=-1",
            (t["id"],)).fetchone()["n"]
        conn.close()
        if total > 0 and remain == 0:
            finalize_playoff_fn(t)
            return
        if total > 0:
            return
        # [2026-11-13] PO가 없는 대회면 같은 주가 32강 마감 주일 수 있다(2경기 형식: 둘 다 16·17주) — 아래로.

    cur_stage = None
    for stg, wk in round_weeks.items():
        if wk == week:
            cur_stage = stg
            break
    if cur_stage is None:
        return

    conn = get_conn()
    total = conn.execute(
        f"SELECT COUNT(*) AS n FROM {cfg.match_table} WHERE tournament_id=? AND stage=?",
        (t["id"], cur_stage)).fetchone()["n"]
    if total == 0:
        conn.close()
        return
    remain = conn.execute(
        f"SELECT COUNT(*) AS n FROM {cfg.match_table} WHERE tournament_id=? AND stage=? AND home_score=-1",
        (t["id"], cur_stage)).fetchone()["n"]
    conn.close()
    if remain > 0:
        return

    if cur_stage == "F":
        conn2 = get_conn()
        tp_remain = conn2.execute(
            f"SELECT COUNT(*) AS n FROM {cfg.match_table} WHERE tournament_id=? AND stage='TP' AND home_score=-1",
            (t["id"],)).fetchone()["n"]
        conn2.close()
        if tp_remain == 0:
            finish_tournament_fn(t)
    elif cur_stage == "TP":
        conn2 = get_conn()
        f_remain = conn2.execute(
            f"SELECT COUNT(*) AS n FROM {cfg.match_table} WHERE tournament_id=? AND stage='F' AND home_score=-1",
            (t["id"],)).fetchone()["n"]
        conn2.close()
        if f_remain == 0:
            finish_tournament_fn(t)
    else:
        nxt = stage_order[stage_order.index(cur_stage) + 1]
        advance_round_fn(t, cur_stage, nxt)


def my_continent(p):
    """[2026-08 이동] champions_engine._my_continent와 완전히 동일 —
    대회 무관 공용(테이블 조회 없음, teams/countries만 봄)."""
    tid = p.get("current_team_id", 0)
    if not tid:
        return None
    from competition.champions_engine import CONTINENT_MAP
    conn = get_conn()
    row = conn.execute(
        """SELECT cn.continent FROM teams t
           JOIN countries cn ON t.country_id = cn.id
           WHERE t.id=?""", (tid,)).fetchone()
    conn.close()
    if not row:
        return None
    return CONTINENT_MAP.get(row["continent"])


def get_tournament(cfg, year, continent):
    """[2026-08 이동] champions_engine.get_cl_tournament과 동일(테이블명만 cfg)."""
    conn = get_conn()
    row = conn.execute(
        f"SELECT * FROM {cfg.tournament_table} WHERE year=? AND continent=? ORDER BY id DESC LIMIT 1",
        (year, continent)).fetchone()
    conn.close()
    return dict(row) if row else None


def my_tournament(cfg, p, year):
    """[2026-08 신설] 내 대륙의 이번 연도 대회(있으면)."""
    cont = my_continent(p)
    if not cont:
        return None
    return get_tournament(cfg, year, cont)


def get_my_match(cfg, week, day=None, p=None, st=None):
    """[2026-08 이동] champions_engine.get_my_cl_match와 완전히 동일."""
    from game_engine import get_player, get_state
    if p is None:
        p = get_player()
    if st is None:
        st = get_state()
    if not p or not st:
        return None
    tid = p.get("current_team_id", 0)
    if not tid:
        return None
    t = my_tournament(cfg, p, st["current_year"])
    if not t or t["status"] == "done":
        return None
    reg_tid = t.get("my_team_id", 0)
    if not reg_tid or reg_tid != tid:
        return None

    conn = get_conn()
    if day is not None:
        m = conn.execute(
            f"""SELECT * FROM {cfg.match_table}
               WHERE tournament_id=? AND week=? AND home_score=-1
                 AND (home_team_id=? OR away_team_id=?) AND (day=? OR day IS NULL OR day=0)""",
            (t["id"], week, tid, tid, day)).fetchone()
    else:
        m = conn.execute(
            f"""SELECT * FROM {cfg.match_table}
               WHERE tournament_id=? AND week=? AND home_score=-1
                 AND (home_team_id=? OR away_team_id=?)""",
            (t["id"], week, tid, tid)).fetchone()
    if not m:
        conn.close()
        return None
    is_home = (m["home_team_id"] == tid)
    opp_id = m["away_team_id"] if is_home else m["home_team_id"]
    oe = conn.execute(
        f"SELECT team_name, flag FROM {cfg.entry_table} WHERE tournament_id=? AND team_id=?",
        (t["id"], opp_id)).fetchone()
    conn.close()
    return {
        "cl": True,
        "match_id": m["id"],
        "tournament_id": t["id"],
        "league_name": t["name"],
        "stage": m["stage"],
        # [2026-11-13] 홈·원정 2경기면 "16강 1차전"/"16강 2차전" — 메인 일정·다음 일정·경기 화면이 이 값을 쓴다.
        "stage_ko": stage_label(stage_ko_of(cfg, m, m["stage"]), leg_of(m)),
        "leg": leg_of(m),
        "grp": m["grp"] if "grp" in m.keys() else "",
        "opp": oe["team_name"] if oe else "?",
        "opp_flag": oe["flag"] if oe else "",
        "is_home": is_home,
        "neutral": m["stage"] in cfg.neutral_stages,   # [2026-11] 중립 경기(결승 등) — 시뮬이 home_adv=0이라 화면에도 홈/원정 대신 "중립"
        "week": week,
    }


def has_my_match_between(cfg, week_from, week_to):
    """[2026-08 이동] champions_engine.has_my_cl_match_between과 동일."""
    for w in range(week_from, week_to + 1):
        if get_my_match(cfg, w):
            return True
    return False


def sim_my_match_as_ai(cfg, week, p, get_my_match_fn, reason="injury", day=None):
    """[2026-08 이동] champions_engine.sim_my_cl_match_as_ai와 완전히 동일 로직."""
    info = get_my_match_fn(week, day=day)
    if not info:
        return
    conn = get_conn()
    t = dict(conn.execute(f"SELECT * FROM {cfg.tournament_table} WHERE id=?",
                          (info["tournament_id"],)).fetchone())
    m = dict(conn.execute(f"SELECT * FROM {cfg.match_table} WHERE id=?",
                          (info["match_id"],)).fetchone())
    conn.close()
    if m["home_score"] != -1:
        return
    # [G1] 내 팀 경기는 내가 결장해도 체인 엔진(나 없이)으로 결과를 낸다.
    from game_engine import _chain_team_score, _home_advantage
    _leg = leg_of(m)
    _agg = (0, 0)
    if _leg == 2:   # [2026-11-13] 2차전은 합산 동점일 때만 연장
        _ca = get_conn()
        _agg = agg_before(_ca, cfg, m)
        _ca.close()
    _cs = _chain_team_score(m["home_team_id"], m["away_team_id"],
                            0.0 if m["stage"] in cfg.neutral_stages else _home_advantage(),
                            extra_time=(m["stage"] != "league" and _leg != 1),
                            agg_home=_agg[0], agg_away=_agg[1],
                            strength_rule=cont_strength_rule(cfg, t),   # + 득점 배율(정의부 주석)
                            match_ctx=__import__("squad.team_plan", fromlist=["team_plan"]).match_ctx(
                                ("super_cup" if cfg.match_table == "sc_matches" else "cont"), m["stage"], cfg.match_table,
                                m["id"], m.get("tournament_id"), m.get("day") or day))   # [2026-12-11 B] 로테이션
    _forced = (_cs["home_score"], _cs["away_score"]) if _cs is not None else None
    sim_ai_match(cfg, t, m, my_played=False, reason=reason, forced=_forced)
    from game_engine import update_player, _calc_manager_rel
    update_player(manager_relation=_calc_manager_rel(p, 0, "", played=False, not_played_penalty=2))
    # [2026-10 신민용 요청] 내가 결장한 이 경기도 경기 상세를 볼 수 있게 — 체인 엔진 기록(나 없음)을 관전 기록으로 저장.
    from match_sim import controlled_matches as _cm_abs
    _kind = {"유로파리그": "europa", "컨퍼런스리그": "conference", "슈퍼컵": "supercup"}.get(cfg.award_prefix, "cup")
    finalize_ties(cfg, t)   # [2026-11-13] 2차전이면 합산·진출팀 기록
    _cm_abs.save_absent_match(_cs, m["home_team_id"], m["away_team_id"], info.get("is_home"),
                              (stage_label(f"{t.get('name') or cfg.award_prefix} {stage_ko_of(cfg, m, '')}", _leg)
                               if _leg else (t.get("name") or cfg.award_prefix)), _kind,
                              week=week, day=m.get("day") or day,
                              reason=reason,
                              real_ctx={"comp": {"sc_tournaments": "sc", "domestic_sc_tournaments": "dsc"}.get(cfg.tournament_table, "cl"),
                                        "tkey": f"{cfg.tournament_table}:{m['tournament_id']}"},
                              neutral=bool(info.get("neutral")))   # [2026-11] 중립 경기면 상세·로그에 "중립"


def simulate_my_match(cfg, week, p, get_my_match_fn, day=None):
    """[2026-08 이동] champions_engine.simulate_my_cl_match와 완전히 동일 로직.

    [설계 결정] 출전정지 카운터는 cl_suspension 컬럼 하나를 챔스/유로파/
    컨퍼런스가 공유한다 — 세 대회는 참가팀이 겹치지 않으므로(워터폴 구조상
    한 팀은 항상 셋 중 하나에만 속함) 한 시즌에 한 선수가 두 대회를 동시에
    뛸 일이 없어 별도 컬럼을 만들 실익이 없다."""
    from game_engine import (add_log, get_player, update_player,
                             _player_perf, _my_result, _update_pop, _gen_score,
                             _save_match_detail, _soft_cap,
                             _check_suspended, _check_bench, _roll_red_card,
                             _apply_red_card_dismissal,
                             _roll_card_events,
                             _week_intl_cl_day, _log_highlight, _min_sortkey)
    from competition.champions_engine import _get_field_pos
    info = get_my_match_fn(week, day=day)
    if not info:
        return
    conn = get_conn()
    t = dict(conn.execute(f"SELECT * FROM {cfg.tournament_table} WHERE id=?",
                          (info["tournament_id"],)).fetchone())
    m = dict(conn.execute(f"SELECT * FROM {cfg.match_table} WHERE id=?",
                          (info["match_id"],)).fetchone())
    conn.close()

    he = entry(cfg, t["id"], m["home_team_id"])
    ae = entry(cfg, t["id"], m["away_team_id"])
    is_home = info["is_home"]
    # [2026-11-13] 홈·원정 2경기 — 1차전은 연장 없음, 2차전은 1차전 스코어(합산)를 엔진에 넘긴다.
    _leg = leg_of(m)
    _agg = (0, 0)
    if _leg == 2:
        _ca = get_conn()
        _agg = agg_before(_ca, cfg, m)
        _ca.close()

    _susp_field = cfg.suspension_field
    if _susp_field == "cl_suspension":
        # [2026-10 대회별 카드 규칙] 유로파·컨퍼런스도 UEFA 클럽 대회 공통 규정(63조와 같은 구조).
        try:
            from competition import card_rules as _cr
            _cr.prepare_club_europe_match(p, f"{cfg.tournament_table}:{t['id']}", m.get("stage"))
        except Exception as _cre:
            print("card_rules 클럽 대항전 경기 준비 오류(예전 규칙으로):", _cre)
    _suspended, _new_susp = _check_suspended(p, field=_susp_field)
    if _suspended:
        update_player(**{_susp_field: _new_susp})
        from game_engine import suspension_log_text as _susp_log_text
        add_log(_susp_log_text(_susp_field, _new_susp),
                "event")

    _my_ovr = p.get("ovr", 40)
    _team_ovr = he["ovr"] if is_home else ae["ovr"]
    _gap = max(0.0, _my_ovr - _team_ovr)
    # [2026-08 신설, 신민용 리포트: "챔스/유로파/컨퍼런스/슈퍼컵도 리그처럼
    # 벤치가 있어야 한다"] 리그와 동일한 _check_bench를 재사용하되, 비교
    # 기준은 이 대회에서 실제로 뛰는 "이 팀"(_team_ovr) — 이미 위에서
    # 홈/원정에 맞게 뽑아둔 값을 그대로 넘긴다. 출전정지면 벤치 확률
    # 계산 자체가 무의미하므로 건너뛴다(우선순위: 징계 > 벤치).
    _benched = (not _suspended) and _check_bench(p, team_avg_ovr=_team_ovr, club_match=True)   # [2026-10 my_loan] 클럽 경기
    _my_started_pre = 0 if (_suspended or _benched) else 1   # [2026-11] 경기 전 선발 여부(교체 출전 구분용)
    if _benched:
        add_log("🪑 교체 명단에서 시작", "event")
    _star = 1.0 + max(0.0, (_my_ovr - 60) / 40.0) ** 1.8 * 3.0
    bonus = _gap * 0.30 * _star + max(0.0, _my_ovr - 50) * 0.08
    bonus = _soft_cap(bonus, 30.0)
    from constants import PERSONALITY_EFFECTS
    _pe = PERSONALITY_EFFECTS.get(p.get("personality", ""), {})
    if "team_win_bonus" in _pe:
        bonus *= (1.0 + _pe["team_win_bonus"])
    bonus = 0.0   # [G1] 캐리 보정 제거(신민용 확정 5) — 내 능력치가 체인 엔진 경합에 직접 들어간다
    h_ovr = he["ovr"] + (bonus if is_home else 0)
    a_ovr = ae["ovr"] + (0 if is_home else bonus)

    # [2026-08 신설, 신민용 요청: "챔피언스리그처럼 다른 국가 팀이랑 하면
    # 라인업 평점이 안 뜬다"] champions_engine.simulate_my_cl_match와 완전히
    # 동일한 패턴 — 유로파/컨퍼런스/슈퍼컵이 이 함수 하나를 공유하므로
    # 여기 한 번만 고치면 세 대회 전부 적용된다.
    # [2026-09 버그수정, 신민용 리포트: "그럼 플레이어가 뛰는 16강은 이제
    # 홈 어드벤티지가 생겼다는거지?"] 예전엔 스테이지 상관없이 항상
    # home_adv=0.0이었다 — "결승/3·4위전만 중립"이라는 이번 설계와 달리
    # 16강 같은 초반 라운드까지 전부 홈 어드벤티지가 없던 상태였던 것
    # (내가 직접 뛰는 경기에 한해서만 — AI끼리는 원래도 match_outcome이
    # 라운드별로 정상 적용됐음). neutral_stages에 없는 라운드는 리그와
    # 똑같이 _home_advantage()(1.5~4.5 랜덤)를 쓰게 고친다.
    from game_engine import _home_advantage
    _neutral_stage = m["stage"] in cfg.neutral_stages
    my_position = p.get("position", "")
    engine_stats = None
    engine_plog = None
    player_ratings = None
    # [2026-09 신설] 정규시간 스코어(연장 결과로 덮어쓰지 않는다) / 연장 진입
    # 여부 / 교체 기록. 전술엔진이 예외로 폴백하면 그대로 None/False로 남고
    # 경기 상세는 예전과 똑같이 동작한다.
    hs90 = as90 = None
    went_et = False
    _subs = {"home": [], "away": []}
    _chain = None
    try:
        from match_sim.tactical_engine import simulate_my_match as _sim_tactical
        from game_engine import _team_formation
        _fconn = get_conn()
        _c = _fconn.cursor()
        home_formation = _team_formation(_c, m["home_team_id"])
        away_formation = _team_formation(_c, m["away_team_id"])
        _fconn.close()
        # [G1] 체인 엔진 — 내 선수가 22명 중 한 명으로 직접 뛴다(벤치면 교체 명단). 캐리 보정 없음.
        from game_engine import _chain_me_spec
        _my_status = "out" if _suspended else ("bench" if _benched else "start")
        sim = _sim_tactical(
            m["home_team_id"], m["away_team_id"], home_formation, away_formation,
            home_adv=(0.0 if _neutral_stage else _home_advantage()),
            extra_time=(m["stage"] != "league" and _leg != 1),
            agg_home=_agg[0], agg_away=_agg[1],
            me=_chain_me_spec(p, is_home, _my_status),
            strength_rule=cont_strength_rule(cfg, t),   # [2026-11 전력 기준 통일] + 득점 배율
            match_ctx=__import__("squad.team_plan", fromlist=["team_plan"]).match_ctx(
                ("super_cup" if cfg.match_table == "sc_matches" else "cont"), m["stage"], cfg.match_table,
                m["id"], m.get("tournament_id"), m.get("day") or day))   # [2026-12-11 B] 로테이션
        _chain = sim
        hs, as_ = sim["home_score"], sim["away_score"]
        hs90, as90 = sim.get("home_score_90", hs), sim.get("away_score_90", as_)
        went_et = bool(sim.get("went_extra_time"))
        _subs = {"home": sim.get("home_subs") or [], "away": sim.get("away_subs") or []}
        engine_stats = {"home": sim["home_stats"], "away": sim["away_stats"]}
        engine_plog = sim["possession_log"]
        player_ratings = {"home": sim.get("home_player_ratings") or [],
                          "away": sim.get("away_player_ratings") or []}
        outcome = "draw" if hs == as_ else ("home" if hs > as_ else "away")
    except Exception as _e_chain:
        from game_engine import _chain_note_error
        _chain_note_error(cfg.award_prefix, _e_chain)
        _chain = None
        engine_stats = engine_plog = player_ratings = None
        outcome = match_outcome(h_ovr, a_ovr, neutral=_neutral_stage)
        hs, as_ = _gen_score(outcome, h_ovr - a_ovr, top=(h_ovr, a_ovr))

    pso_winner, pso_score = 0, ""
    _pso_res = None
    is_ko = (m["stage"] != "league")
    if is_ko and needs_decider(_leg, hs, as_, _agg):   # [2026-11-13] 2차전은 합산 동점일 때
        from competition import shootout as _so   # [2026-12-01] 승부차기 공통 시스템(킥별) — 종료 시점 그라운드 선수(나 포함)
        win_home, pso_score, _pso_res = _so.resolve_club(m["home_team_id"], m["away_team_id"], h_ovr, a_ovr,
                                                         sim=_chain, comp=cfg.match_table, neutral=_neutral_stage)
        pso_winner = m["home_team_id"] if win_home else m["away_team_id"]

    _chain_done = False
    if _chain is not None and not _suspended:
        from game_engine import _chain_me_result
        _cr = _chain_me_result(p, _chain, is_home, _susp_field)
        if _cr["appeared"]:
            _benched = False          # 벤치에서 교체로 들어갔으면 출전
            goals, assists, saves, rating = _cr["goals"], _cr["assists"], _cr["saves"], _cr["rating"]
            events, detail = _cr["events"], _cr["detail"]
            _absence_reason = _cr["red_reason"]
            _yellow_cnt = _cr["yellow"]
            _chain_done = True
        elif not _benched:
            from game_engine import _chain_note_error
            _chain_note_error(cfg.award_prefix, RuntimeError("선발인데 출전 기록 없음"))
    if _chain_done:
        pass
    elif _suspended or _benched:
        goals, assists, saves, rating = 0, 0, 0, 0.0
        events, detail = [], {"shots": 0, "shots_on": 0, "key_passes": 0,
                              "dribbles": 0, "blocks": 0, "pass_acc": 0.0}
        # [2026-08 신설] 벤치는 "결장 사유"가 아니다 — career_window/
        # retire_window가 이미 my_played=0 + absence_reason=NULL을
        # "벤치"로 표시하는 규칙을 쓰고 있으므로(_absence_override 등)
        # 여기서도 그 규칙을 그대로 따른다(출전정지만 사유 문자열을 남김).
        _absence_reason = "suspension" if _suspended else None
        _yellow_cnt = 0
    else:
        _opp_ovr = (ae["ovr"] if is_home else he["ovr"])
        goals, assists, saves, rating, events, detail = _player_perf(
            p, outcome, is_home, hs, as_, opp_ovr=_opp_ovr, is_big_match=True)
        _absence_reason = None
        _dismissed, _card_reason, _yellow_ev, _yellow_cnt = _roll_card_events(p, _susp_field)
        if _dismissed:
            goals, assists, saves, rating, events, detail = _apply_red_card_dismissal(
                p, field=_susp_field, reason=_card_reason)
            _absence_reason = _card_reason
        elif _yellow_ev:
            events = list(events) + _yellow_ev
    if not (_suspended or _benched) and "big_match_rating" in _pe:
        rating = max(min(4.0, rating), min(10.0, round(rating + _pe["big_match_rating"], 1)))   # 이미 4.0 아래(퇴장)면 끌어올리지 않음

    # [2026-08 신설, 신민용 요청] champions_engine과 동일한 "나" 슬롯
    # 바꿔치기 — 전술엔진 로스터엔 "나"가 없으므로 포지션이 같은 슬롯을
    # 찾아 방금 계산된 내 실제 기록으로 덮어쓴다.
    # [2026-09 버그수정, 신민용 리포트: "2대0인데 골이 3개 어시가 3개"]
    # 이제 슬롯 치환 직후 "팀 골 합계 == 실제 스코어"를 복원하는 공용
    # 헬퍼(competition_common.merge_my_slot)로 전 대회를 통일했다 — 자세한
    # 원인/불변식은 그 함수 주석 참고.
    # [2026-09 신설, 신민용 리포트: "다른 선수들이 골 넣어도 다 뜨게 해줘"]
    # 내가 관여 안 한 우리 팀 득점을 실제 득점자 이름과 함께 타임라인에
    # 채운다. 반드시 merge_my_slot 이전 — augment_team_goal_events 주석 참고.
    events = augment_team_goal_events(
        p, is_home, hs, as_, goals, assists, not (_suspended or _benched),
        events, engine_plog, player_ratings)
    if _chain is None:   # [G1] 체인 엔진 경기는 내가 이미 선수 기록줄에 있다(슬롯 바꿔치기 불필요)
        _side_key, _idx = merge_my_slot(
            player_ratings, is_home, my_position,
            {"id": None, "name": p.get("name") or "나",
             "position": None, "ovr": p.get("ovr", 40),
             "goals": goals, "assists": assists,
             "shots": detail.get("shots", 0),
             "shots_on": detail.get("shots_on", 0),
             "saves": saves, "is_gk": (my_position == "GK"),
             "rating": rating, "is_me": True},
            hs, as_, played=not (_suspended or _benched))

    my_result = _my_result(outcome, is_home)
    my_conceded = (as_ if is_home else hs)

    day_val = m.get("day") or _week_intl_cl_day(m["week"], p)   # [2026-10] 위 sim_ai_match와 같은 이유

    conn = get_conn()
    # [2026-09 신설] 기록실용 90분 스코어 — 이 함수는 유로파/컨퍼런스/슈퍼컵
    # 3개 대회(el_matches/ecl_matches/sc_matches)가 공유하므로 여기 한 번
    # 넣으면 셋 다 따라온다. 컬럼/값 정의는 database.py _ET_SCORE_COLS 참고.
    from database import ET_SCORE_SET_SQL, et_score_values
    conn.execute(f"""UPDATE {cfg.match_table} SET home_score=?, away_score=?,
                    {ET_SCORE_SET_SQL},
                    pso_winner=?, pso_score=?,
                    my_played=?, my_position=?,
                    my_saves=?, my_goals=?, my_assists=?, my_rating=?,
                    my_shots=?, my_shots_on=?, my_key_passes=?,
                    my_dribbles=?, my_blocks=?, my_pass_acc=?, my_conceded=?,
                    day=?, my_absence_reason=?, my_yellow_cards=?, my_started=?
                    WHERE id=?""",
                 (hs, as_, *et_score_values(hs90, as90, went_et),
                  pso_winner, pso_score,
                  0 if (_suspended or _benched) else 1, _get_field_pos(p),
                  saves, goals, assists, rating,
                  detail["shots"], detail["shots_on"], detail["key_passes"],
                  detail["dribbles"], detail["blocks"], detail["pass_acc"],
                  my_conceded, day_val, _absence_reason, _yellow_cnt, _my_started_pre, m["id"]))
    conn.commit()
    conn.close()
    finalize_ties(cfg, t)   # [2026-11-13] 2차전이면 합산·진출팀 기록(2경기 형식 대회만)

    update_player(
        total_shots=p.get("total_shots", 0) + detail["shots"],
        total_shots_on=p.get("total_shots_on", 0) + detail["shots_on"],
        total_key_passes=p.get("total_key_passes", 0) + detail["key_passes"],
        total_dribbles=p.get("total_dribbles", 0) + detail["dribbles"],
        total_blocks=p.get("total_blocks", 0) + detail["blocks"],
    )

    _update_pop(p, goals, assists, rating)
    p2 = get_player()
    # [2026-11 통일] 리그와 같은 결과 기반 공식(game_engine.match_stress_gain) — 예전 +20 고정
    from game_engine import match_stress_gain
    ns = min(100, p2["stress"] + match_stress_gain(my_result))
    nh = p2["happiness"]
    if my_result == "win":
        nh = min(100, nh + 4)
    elif my_result == "loss":
        nh = max(0, nh - 4)
    update_player(stress=ns, happiness=nh)

    stage_ko = stage_ko_of(cfg, m, "")
    my_tid = p.get("current_team_id", 0)
    rs = {"win": "승", "draw": "무", "loss": "패"}.get(my_result, "")
    pso_txt = ""
    if pso_winner:
        # [2026-10 신민용 요청] "(무)  (승부차기 5-3 패)" 대신 "승부차기 (5-3) 패배"로 —
        # 결과 칸 자체를 바꾼다(로그 '경기' 필터가 줄 끝 결과 표기로 결과 줄을 찾는다).
        from game_engine import pso_result_text
        pso_txt = pso_result_text(pso_score, pso_winner == my_tid)
        if hs == as_:   # [2026-11-13] 2차전은 이 경기에서 이기고도 합산 동점이라 승부차기일 수 있다
            rs = "무"

    comp_name = stage_label(f"{t['name']} {stage_ko}".strip(), _leg)
    if _leg == 2:   # [2026-11-13] 2차전 결과 줄에 합계 스코어
        pso_txt = f"합계 {_agg[0] + hs}-{_agg[1] + as_}" + (f"  {pso_txt}" if pso_txt else f"  ({rs})")
    home_disp = f"{he['flag']}{he['team_name']}({he.get('country','?')})"
    away_disp = f"{ae['flag']}{ae['team_name']}({ae.get('country','?')})"
    pso = {"won": pso_winner == my_tid, "score": pso_score} if pso_winner else None
    if pso and _pso_res:   # [2026-12-01] 킥별 기록(경기 상세)
        from competition import shootout as _so
        pso.update(_so.detail(_pso_res))
    detail_id = _save_match_detail(
        p, week, comp_name, is_home, home_disp, away_disp,
        hs, as_, my_result, goals, assists, saves, rating,
        events, not (_suspended or _benched), _benched, detail, pso=pso,
        engine_stats=engine_stats, engine_plog=engine_plog, player_ratings=player_ratings,
        match_extra={"score_90": ([hs90, as90] if hs90 is not None else [hs, as_]),
                     "went_extra_time": went_et, "subs": _subs,
                     "neutral": bool(_neutral_stage)},   # [2026-11] 경기 상세 머리글 "(중립)"
        # [2026-10 신설] 이 경기 AI 선수 실측 기록(real_stats)
        real_ctx={"comp": {"sc_tournaments": "sc", "domestic_sc_tournaments": "dsc"}.get(cfg.tournament_table, "cl"), "tkey": f"{cfg.tournament_table}:{m['tournament_id']}", "home": m["home_team_id"], "away": m["away_team_id"]})
    # [2026-08 신설] 이 함수는 유로파/컨퍼런스/슈퍼컵 3개 대회가 공유하므로
    # (europa_engine.py/conference_engine.py/super_cup_engine.py) 헤더
    # 마커의 kind는 고정 리터럴이 아니라 cfg.award_prefix로 구분한다 —
    # ui/log_panel.py가 대회별 상자 색을 고를 때 쓴다.
    _AWARD_PREFIX_TO_KIND = {
        "유로파리그": "europa",
        "컨퍼런스리그": "conference",
        "슈퍼컵": "supercup",
    }
    _kind = _AWARD_PREFIX_TO_KIND.get(cfg.award_prefix, "cup")
    marker = f" [match:{detail_id}:{_kind}]" if detail_id else ""

    add_log("─" * 44, "sep")
    add_log(f"🏆 {comp_name}  {week}주차{marker}", "match")
    add_log(f"   {home_disp} {hs}-{as_} {away_disp}  {pso_txt or f'({rs})'}", "match")
    # [2026-12] 결장(벤치·정지·부상)이면 리그처럼 사유 한 줄 — 예전엔 '평점 0.0 골 0 어시 0'이 찍혔다.
    from game_engine import log_my_match_stat_line as _lmsl
    _lmsl(p, not (_suspended or _benched), _benched, rating, goals, assists, saves, absence_reason=_absence_reason)
    _timed = sorted([(int(e[0]), e[1]) if isinstance(e, tuple) else
                     (random.randint(1, 90), str(e)) for e in events],
                    key=lambda x: _min_sortkey(x[0]))
    hi = _log_highlight(goals, assists, _timed)
    if hi:
        add_log(f"   {hi}", "match")


def get_my_league_standings(cfg, year, direct_cut, playoff_pool):
    """[2026-08 이동] champions_engine.get_my_cl_league_standings와 동일."""
    from game_engine import get_player
    p = get_player()
    if not p or not p.get("current_team_id"):
        return None
    my_tid = p["current_team_id"]
    t = my_tournament(cfg, p, year)
    if not t:
        return None
    if is_group_tournament(cfg, t):   # [2026-12-21] 조별리그 — 내 조 4팀만
        return my_group_view(cfg, t, my_tid)
    rows = get_league_standings(cfg, t["id"])
    if not rows:
        return None
    return {
        "standings": rows, "my_team_id": my_tid,
        "direct_cut": direct_cut,
        "playoff_cut": direct_cut + playoff_pool,
    }


# [2026-11-30 버그수정, 신민용 리포트: "다음 주 일정에 챔스 2차전만 파란색으로 뜨고 1차전은 안 뜬다 — 유로파·컨퍼런스도
# 마찬가지"] 토너먼트 다음 라운드 대진은 이전 라운드 2차전이 있는 주의 마지막 날(process_one → advance_round)에야
# 만들어진다. 다음 라운드 1차전은 항상 그 바로 다음 주라, 이전 라운드 주에 보는 "다음 주 일정"에는 1차전 경기 행이
# 아직 없어 회색으로 비고(2차전은 1차전 주에 이미 행이 있어 정상 표시), 1차전 주가 되어서야 갑자기 생겼다.
# intl/CWC/슈퍼컵의 get_my_pending_stage와 같은 방식으로, 내 팀이 아직 살아 있고 다음 라운드 대진이 안 만들어졌으면
# 그 1차전 주에 "(미정)" 표시용 정보를 돌려준다("pending": True — 화면 표시 전용, 경기 진행 로직은 쓰지 않는다).
# 대상: 2경기 형식 대회의 PO·32강→16강, 16강→8강, 8강→4강, 4강→결승 + PO 기간에 기다리는 직행 팀의 16강.
# 리그 스테이지 마지막 주 → PO/32강/16강은 순위가 끝나야 정해져 대상이 아니다.
_PENDING_KO_NEXT = {"PO": "R16", "R32": "R16", "R16": "QF", "QF": "SF", "SF": "F"}


def get_my_pending_ko_match(cfg, week, day=None, p=None, st=None):
    """내 팀이 week 주에 치를 다음 라운드 1차전(또는 결승)이 아직 안 만들어졌으면 "(미정)" 표시용 dict, 아니면 None."""
    if not getattr(cfg, "ko_leg_weeks", None):
        return None
    from game_engine import get_player, get_state
    if p is None:
        p = get_player()
    if st is None:
        st = get_state()
    if not p or not st:
        return None
    tid = p.get("current_team_id", 0)
    if not tid:
        return None
    t = my_tournament(cfg, p, st["current_year"])
    if not t or t.get("status") not in ("playoff", "ko"):
        return None
    if not t.get("my_team_id") or t["my_team_id"] != tid or not is_two_leg(cfg, t):
        return None
    targets = [s for s in _PENDING_KO_NEXT.values() if cfg.ko_leg_weeks.get(s, (None,))[0] == week]
    if not targets:
        return None
    stage = targets[0]
    conn = get_conn()
    try:
        if conn.execute(f"SELECT 1 FROM {cfg.match_table} WHERE tournament_id=? AND stage=? LIMIT 1",
                        (t["id"], stage)).fetchone():
            return None          # 대진이 이미 있다 — 진출했으면 get_my_match가 실제 경기를 보여준다
        ent = conn.execute(f"SELECT alive FROM {cfg.entry_table} WHERE tournament_id=? AND team_id=?",
                           (t["id"], tid)).fetchone()
        if not ent or not ent["alive"]:
            return None
        prev = [s for s, n in _PENDING_KO_NEXT.items() if n == stage]
        ph = ",".join("?" * len(prev))
        mine = [dict(r) for r in conn.execute(
            f"""SELECT * FROM {cfg.match_table} WHERE tournament_id=? AND stage IN ({ph})
                AND (home_team_id=? OR away_team_id=?)""", (t["id"], *prev, tid, tid)).fetchall()]
    finally:
        conn.close()
    if mine:
        res = tie_result(group_ties(mine)[next(iter(group_ties(mine)))])
        if res["winner"] is not None and res["winner"] != tid:
            return None          # 이번 라운드에서 이미 탈락 확정
    elif not (stage == "R16" and t.get("status") == "playoff"):
        return None              # 직행 대기(PO 기간)가 아니면 이 라운드에 올라올 길이 없다
    leg = 1 if len(cfg.ko_leg_weeks.get(stage, ())) == 2 else 0
    return {
        "pending": True,
        "cl": True,                       # 다음 주 미리보기 칸 색(_match_card_color)이 대회 색으로 뜨게
        "icon": "🏆",                     # 일정 카드 "(미정)" 줄 아이콘 — 실제 대륙대항전 카드와 같은 아이콘
        "tournament_id": t["id"],
        "league_name": t["name"],
        "stage": stage,
        "stage_ko": stage_label(cfg.stage_ko.get(stage, stage), leg),
        "leg": leg,
        "opp": "미정",
        "opp_flag": "",
        "is_home": False,
        "week": week,
    }


def get_my_matches_for_schedule(cfg, year):
    """[2026-08 이동] champions_engine.get_my_champions_matches와 동일."""
    from game_engine import get_player
    p = get_player()
    if not p or not p.get("current_team_id"):
        return []
    t = my_tournament(cfg, p, year)
    if not t or not t.get("my_in"):
        return []
    reg_tid = t.get("my_team_id", 0)
    if not reg_tid or reg_tid != p.get("current_team_id", 0):
        return []

    conn = get_conn()
    entries = {r["team_id"]: dict(r) for r in conn.execute(
        f"SELECT team_id, team_name, flag, country FROM {cfg.entry_table} WHERE tournament_id=?",
        (t["id"],)).fetchall()}
    rows = [dict(r) for r in conn.execute(
        f"SELECT * FROM {cfg.match_table} WHERE tournament_id=? ORDER BY week, slot",
        (t["id"],)).fetchall()]
    conn.close()

    def _name(tid):
        e = entries.get(tid, {})
        return f"{e.get('flag','')}{e.get('team_name','?')}"

    def _league(tid):
        return entries.get(tid, {}).get("country", "")

    out = []
    for m in rows:
        pso_name = ""
        if m["pso_winner"]:
            pso_name = _name(m["pso_winner"])
        out.append({
            "home_id": m["home_team_id"], "away_id": m["away_team_id"],
            "home_name": _name(m["home_team_id"]), "away_name": _name(m["away_team_id"]),
            "home_league": _league(m["home_team_id"]), "away_league": _league(m["away_team_id"]),
            "home_score": m["home_score"], "away_score": m["away_score"],
            "pso_winner": pso_name, "pso_score": m["pso_score"],
            "stage": stage_ko_of(cfg, m, m["stage"]), "week": m["week"],
            "stage_raw": m["stage"], "grp": m["grp"] if "grp" in m.keys() else "",
            # [2026-11-13] 홈·원정 2경기 — 대진표는 (stage_raw, slot)으로 1·2차전을 한 칸으로 묶는다.
            "leg": leg_of(m), "slot": m["slot"],
            "stage_label": stage_label(stage_ko_of(cfg, m, m["stage"]), leg_of(m)),
        })
    return out


def resync_my_registration(cfg, year, p=None):
    """[2026-09 신설, 신민용 리포트: "여름 비시즌에 이적했을 때 컵/대항전
    일정이 이상해진다"] cup_engine.resync_my_cup_registration의 cfg판 —
    챔스/유로파/컨퍼런스가 국내컵과 똑같은 결함을 갖고 있어 같은 방식으로
    표준화한다.

    ■ 결함
    "이 경기가 내 경기냐"의 기준이 두 군데에서 달랐다.
      · 경기 생성 → 그 시점 소속팀으로 is_my를 박는다
      · 경기 진행/조회 → 대회 단위 my_team_id(대회 개막 시점 팀)로 판정
    챔스는 5주차 개막이고 리그페이즈 대진이 그때 전부 한 번에 만들어지므로,
    여름에 이적하면 그 시즌 내내
      · 옛 소속팀 경기가 계속 "내 경기"로 남고
      · 새 소속팀의 대항전 경기는 영원히 직접 뛸 수 없다
    (국내컵과 달리 _process_one이 is_my 필터 없이 전부 AI로 돌리기 때문에
     대회가 멈추지는 않는다 — 그래서 눈에 덜 띄었을 뿐 같은 결함이다.)

    ■ 하는 일 — cup_engine과 동일한 순서
      대회 등록팀 갱신 → 미완료 경기만 is_my/my_team_id 재계산 →
      이미 치른 경기는 절대 수정하지 않음
    반환: 실제로 바뀐 대회가 있었으면 True.
    """
    from game_engine import get_player
    if p is None:
        p = get_player()
    if not p:
        return False
    my_tid = p.get("current_team_id", 0) or 0

    conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        f"SELECT id, my_in, my_team_id, status FROM {cfg.tournament_table} WHERE year=?",
        (year,)).fetchall()]
        # [2026-10 버그수정, 신민용 리포트 9번: "상반기에 A팀으로 챔스
        # 우승 → 겨울 휴식기 이적 → 하반기 B팀이면, 커리어에 B팀 챔스가
        # 들어가거나 A팀 우승이 빠지면 안 된다"] 이미 끝난 대회(status
        # 'done')는 등록팀을 바꾸지 않는다 — 그 대회의 my_team_id/my_in은
        # "대회가 끝났을 때 내가 등록돼 있던 팀"이라는 기록이다. 주간 훅이
        # 매주(대회가 끝난 뒤에도) 이 함수를 부르기 때문에, 예전엔 챔스가
        # 끝난(23주) 뒤 겨울(25~28주)에 이적하면 끝난 챔스의 등록이 새
        # 팀으로 넘어갔다. 헤드리스 재현: 모나코(8강)에서 뛰다 겨울에 밀란
        # 으로 가자 선수 검색 2000년 줄이 밀란의 "4강 탈락"으로 바뀌고
        # 모나코 줄은 비었으며, 반대로 챔스를 안 뛰고 우승팀 모나코에 겨울
        # 합류하면 "챔스 우승 1회"가 생겼다. 내 트로피 기록(trophy_log)은
        # 결승 시점에 이미 맞게 남아 있었지만, 선수 검색 커리어와 발롱도르
        # 트로피 점수가 이 등록값을 읽어서 틀어졌다. 진행 중인 대회는
        # 예전처럼 이적 즉시 새 팀으로 등록을 옮긴다.
    rows = [t for t in rows if t["status"] != "done"]
    if not rows:
        conn.close()
        return False
    # 지금 내 팀이 그 대회 참가팀인 경우에만 "내 대회"로 잡는다 — 국내컵과
    # 달리 대륙대항전은 나라가 아니라 팀 단위 출전이라, 참가 여부를 직접
    # 확인해야 한다(이적한 팀이 그 대회에 아예 없으면 my_in=0).
    entered = set()
    if my_tid:
        entered = {r["tournament_id"] for r in conn.execute(
            f"SELECT tournament_id FROM {cfg.entry_table} WHERE team_id=?",
            (my_tid,)).fetchall()}
    changed = False
    c = conn.cursor()
    for t in rows:
        want = my_tid if (my_tid and t["id"] in entered) else 0
        if (t["my_team_id"] or 0) == want:
            continue
        c.execute(f"UPDATE {cfg.tournament_table} SET my_team_id=?, my_in=? WHERE id=?",
                  (want, 1 if want else 0, t["id"]))
        # want=0이면 home_team_id=0인 행이 없으므로 전부 0으로 떨어진다
        # (= 옛 팀 대회는 전부 AI 진행).
        c.execute(f"""UPDATE {cfg.match_table}
                     SET is_my = (CASE WHEN home_team_id=? OR away_team_id=? THEN 1 ELSE 0 END),
                         my_team_id = (CASE WHEN home_team_id=? OR away_team_id=? THEN ? ELSE 0 END)
                     WHERE tournament_id=? AND home_score=-1""",
                  (want, want, want, want, want, t["id"]))
        changed = True
    if changed:
        conn.commit()
    conn.close()
    return changed


def get_my_matches(cfg):
    """[2026-08 이동] champions_engine.get_my_cl_matches와 동일."""
    conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        f"""SELECT m.*, t.year AS t_year, t.name AS comp, t.my_team_id AS t_my_tid
           FROM {cfg.match_table} m
           JOIN {cfg.tournament_table} t ON m.tournament_id = t.id
           WHERE m.is_my = 1 AND m.home_score >= 0
           ORDER BY t.year, m.week""").fetchall()]
    _tids = {r["tournament_id"] for r in rows}
    names = {}
    if _tids:
        _ph = ",".join("?" * len(_tids))
        names = {(r["tournament_id"], r["team_id"]): (r["team_name"], r["flag"], r["country"])
                 for r in conn.execute(
                     f"SELECT tournament_id, team_id, team_name, flag, country "
                     f"FROM {cfg.entry_table} WHERE tournament_id IN ({_ph})",
                     tuple(_tids)).fetchall()}
    conn.close()

    out = []
    for m in rows:
        # [2026-09 수정] 대회 단위 my_team_id는 이제 이적 시점에 갱신되므로
        # (resync_my_registration) 대회 전체를 대표하지 않는다 — 경기 행에
        # 박아둔 "그 경기 당시 내 팀"을 우선 쓴다. 그 컬럼이 생기기 전에
        # 저장된 옛 행(0)만 예전처럼 대회 값으로 폴백한다.
        my_tid = m.get("my_team_id") or m["t_my_tid"]
        is_home = (m["home_team_id"] == my_tid)
        opp_id = m["away_team_id"] if is_home else m["home_team_id"]
        my_s = m["home_score"] if is_home else m["away_score"]
        op_s = m["away_score"] if is_home else m["home_score"]

        if m["pso_winner"]:
            won = (m["pso_winner"] == (m["home_team_id"] if is_home else m["away_team_id"]))
            result = "승(PSO)" if won else "패(PSO)"
        elif my_s > op_s:
            result = "승"
        elif my_s < op_s:
            result = "패"
        else:
            result = "무"

        my_name, my_flag, _my_country = names.get(
            (m["tournament_id"], m["home_team_id"] if is_home else m["away_team_id"]), ("", "", ""))
        opp_name, opp_flag, opp_country = names.get((m["tournament_id"], opp_id), ("?", "", ""))
        if opp_country:
            opp_name = f"{opp_name}({opp_country})"

        from constants import day_to_iso_date_str, week_to_iso_date_str
        date_str = (day_to_iso_date_str(m["t_year"], m["day"]) if m.get("day")
                    else week_to_iso_date_str(m["t_year"], m["week"]))

        out.append({
            "year": m["t_year"], "week": m["week"], "date": date_str,
            "position": m["my_position"], "team": my_name, "team_flag": my_flag,
            "comp": m["comp"],
            # [2026-11-13] 커리어 경기 목록: "16강 1차전"/"16강 2차전"(예전 단판 기록은 그대로)
            "stage": stage_label(stage_ko_of(cfg, m, m["stage"]), leg_of(m)),
            "opp": opp_name, "opp_flag": opp_flag,
            "goals": m["my_goals"], "assists": m["my_assists"],
            "saves": m["my_saves"], "conceded": op_s,
            "rating": m["my_rating"],
            "shots": m.get("my_shots", 0), "shots_on": m.get("my_shots_on", 0),
            "key_passes": m.get("my_key_passes", 0), "dribbles": m.get("my_dribbles", 0),
            "blocks": m.get("my_blocks", 0), "pass_acc": m.get("my_pass_acc", 0),
            "score": f"{my_s}-{op_s}", "result": result,
            "absence_reason": m.get("my_absence_reason"),
            "my_played": m.get("my_played", 0),
        })
    return out


def save_trophy(cfg, year, team_name, competition, result):
    """champions_engine._save_trophy와 동일(tier=-1로 클럽 국제대회 구분 —
    대회 등급 무관 공용 규칙)."""
    conn = get_conn()
    existing = conn.execute(
        "SELECT id FROM trophy_log WHERE year=? AND competition=?",
        (year, competition)).fetchone()
    if not existing:
        conn.execute("""INSERT INTO trophy_log(year, team_name, league_name, tier, competition)
                        VALUES(?,?,?,-1,?)""", (year, team_name, result, competition))
        conn.commit()
    conn.close()