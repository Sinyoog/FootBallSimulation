"""
champions_engine.py - 클럽 대륙 챔피언스리그 엔진

대륙별로 독립된 클럽 토너먼트 4개를 운영한다 (국가대표 대회와 별개).
  유럽 챔피언스리그 / 아시아 챔피언스리그 /
  아프리카 챔피언스리그 / 북남미 챔피언스리그

각 대륙 '안의' 클럽끼리만 붙는다 (아시안컵·아프리카컵의 클럽판).
출전팀: 그 대륙 소속 국가들의 직전 시즌 순위표 상위팀에서 대륙별 정원만큼
선발 (CL_TEAMS_BY_CONTINENT - 유럽/북남미 36팀, 아시아/아프리카 18팀).
  - 각국 1부 리그 1위는 무조건 출전
  - 정원이 안 차면 클럽 리그 등급(COUNTRY_LEAGUE_GRADE) 높은 나라의
    2위 이하로 채움 (국가대표 grade가 아니라 클럽 리그 grade 기준)

[2026-07 스위스 방식 전면 개편] 기존 '8조×4팀 조별리그(3경기)+토너먼트'를
실제 2024~ UEFA 챔피언스리그와 같은 '단일 리그 스테이지 + 플레이오프'
구조로 바꿨다. 대륙마다 참가 규모가 달라(36팀/18팀) 세부 수치는
CL_LEAGUE_GAMES_BY_CONTINENT / CL_DIRECT_CUT_BY_CONTINENT /
CL_PLAYOFF_POOL_BY_CONTINENT 세 딕셔너리로 대륙별로 관리한다(유럽/북남미는
실제 UEFA 수치 그대로, 아시아/아프리카는 참가 규모가 정확히 절반이라
경기 수·컷도 절반으로 축소해 같은 비율을 유지).

진행 시점 (유럽/북남미 기준 - 아시아/아프리카는 리그 스테이지가 4경기라
그만큼 주차가 앞당겨진다. 실제 진행 여부는 대회별 참가 규모로 매주 자동 판정):
  8주: 추첨 + 출전팀 확정
  9~16주: 리그 스테이지 (팀마다 서로 다른 8팀과 1경기씩, 총 8경기)
  17주: 플레이오프 (9~24위가 맞붙어 남은 16강 8자리를 놓고 단판 승부)
  18주: 16강 (1~8위 직행팀 + 플레이오프 승자 8팀)
  19주: 8강   20주: 4강   21주: 결승 + 3/4위전
  (아시아/아프리카는 참가 규모가 절반이라 1~4위 직행/5~12위 플레이오프/
   13~18위 광탈로 축소되고, 그만큼 빨리 끝나 8강부터 시작한다)

[2026-12-21 신민용 요청] 2024년 대회까지 전 대륙(챔스·유로파·컨퍼런스)은 32팀 8개 조(조당 4팀)
홈·원정 6경기 조별리그 → 각 조 1·2위 16강(플레이오프 없음). 2025년 대회부터 지금의 리그 스테이지
(유럽·아시아·아프리카 36팀, 남미·북미 32팀 8경기).
형식 판정·조 추첨·조별 마감은 competition_common.GROUP_FORMAT_* / finalize_group_stage, 정원(32)은
continental_qualification.allocate_continental_slots가 정한다.

[알려진 단순화] 실제 UEFA 스위스 방식은 세부 실력 밴드로 대진을 짜고
(각 팀이 밴드별로 정해진 수만큼 상대) 플레이오프/16강도 2경기 홈+원정
합산이지만, 이 엔진은 기존 조별리그 방식과 마찬가지로 단판 승부 구조를
그대로 따르고 대진은 전력순 시드 배정(강한 팀일수록 약한 상대와 겹치지
않도록 순환)으로 단순화했다. 두 팀이 리그 스테이지에서 같은 나라 소속일
경우를 최대한 피하는 시도는 하지만(조별리그 때와 같은 재시도 방식),
8경기 전부를 국가 중복 없이 배정하는 것까지는 보장하지 않는다.

내 팀이 출전하면 내 팀 경기만 내가 출전(개인기록 반영),
나머지 대진은 AI끼리 자동 시뮬한다.
"""

import random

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
        # [2026-10 주포·부포] 내 부포 슬롯은 순위 SUB_POS_RANK(부포 = OVR −1, 클럽 대항전 = 클럽 범위)
        from subpos import sub_positions as _subp
        _my_sub = _subp.my_entry()      # [2026-11-25 SUB_POS_V2] 2개면 튜플
        if _my_sub:
            return _subp.best_slot(primary, _my_sub, slots)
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

from constants import GRADE_TEAM_OVR  # 참고용(미사용 가능)
from constants import get_country_league_grade  # 클럽 대항전 슬롯 계산용(국가대표 grade와 분리, [2026-08] resolver 통일)
from constants import generate_round_robin  # 리그 스테이지 대진(원형법) 생성용

# ── 대회 일정 (주차) - 2026-09 상반기로 재환원, 신민용 확정 ─────────────
# [2026-09 재조정 → 재환원, 신민용 확정] 한때 "챔스는 하반기(28주 이후)에
# 시작 — 여러 경기를 진행해서 볼 수 있으니"로 옮겼었는데, 곧바로 신민용이
# "현실 챔스는 가을에 시작해서 이듬해 봄(결승)에 끝나는 25-26 방식인데
# 이 게임은 25 하나로 압축했다 — 그럼 상반기가 맞지 않나?"라고 재검토
# 요청. 결론(신민용 확정): 슈퍼컵 로직(전년도 우승팀, 시즌 초반 개최)은
# 상/하반기 어느 쪽이든 "그 해 안에 챔스가 끝나기만 하면" 동일하게 잘
# 작동하므로 슈퍼컵 때문에 하반기로 갈 필요는 애초에 없었다. 반면 한 해로
# 압축했을 때 "이 해의 챔피언"을 정하는 결승(제일 상징적인 부분)이
# 상반기(봄 느낌)에 오는 쪽이 하반기(그룹스테이지=가을 느낌에 결승까지
# 욱여넣는 쪽)보다 더 자연스럽다 — 그래서 원래 설계(상반기, 8~23주)로
# 되돌린다. europa_engine.py/conference_engine.py는 이 파일의 상수를 그대로
# 참조(EL_START_WEEK=_cl.CL_START_WEEK 등)하므로 따로 안 고쳐도 자동으로
# 같이 되돌아간다. 국내컵(cup_engine.CUP_ROUND_WEEKS_POOL)의 "1부 합류
# 라운드"도 다시 비게 되는 하반기(30주~)로 되돌려야 한다.
#
# 스위스 방식 개편 당시 설계 그대로: 8주(draw)~23주(결승)가 상반기 안에
# 있다 — 리그 스테이지 9~17주(최대 9경기), 18주 플레이오프, 19~23주
# 토너먼트(32강은 남미/북미만). 국내컵은 이 구간(8~23주)을 피해 뒤(30주~)
# 로 밀려 있다.
#
# [2026-11-13 개편, 신민용 확정 — 홈·원정 2경기] 토너먼트(녹아웃 PO~4강)를 1·2차전으로 치르고 결승만
# 중립 단판, 3·4위전 폐지. 9주가 필요해 일정을 1주 앞당긴다(실측: 새로 생기는 일정 충돌 없음 —
# 대항전 팀 한 주 최다 경기 3경기 그대로, 결승 24주는 국대 예선(25주)·겨울 오퍼(25~26주) 앞).
#   추첨 7 · 리그 스테이지 8~15 · PO 16·17 · 16강 18·19 · 8강 20·21 · 4강 22·23 · 결승 24
CL_START_WEEK = 7             # 추첨 (직전 시즌 최종 순위 기준)
CL_LEAGUE_WEEKS = (8, 15)     # 리그 스테이지 구간(8경기 = 8~15주)
# 라운드별 경기 주차 — 2개면 (1차전, 2차전), 1개면 단판. 32강은 지금 규모(직행 8 + PO 승자 8 = 16팀)
# 에서는 생기지 않지만, 생기면 PO 자리(16·17주)를 쓴다(PO와 32강은 한 대회에 같이 열리지 않는다).
CL_ROUND_LEG_WEEKS = {
    "PO":  (16, 17),
    "R32": (16, 17),
    "R16": (18, 19),
    "QF":  (20, 21),
    "SF":  (22, 23),
    "F":   (24,),
}
CL_PLAYOFF_WEEK = CL_ROUND_LEG_WEEKS["PO"][-1]   # PO가 끝나는 주(2차전) — 16강 진출팀 확정
# 라운드가 "끝나는" 주(마지막 경기 주) — process_one이 이 주에 라운드를 마감한다.
CL_ROUND_WEEKS = {s: w[-1] for s, w in CL_ROUND_LEG_WEEKS.items() if s != "PO"}
CL_END_WEEK = CL_ROUND_LEG_WEEKS["F"][-1]

CL_TEAMS = 36                # 기본(유럽) 리그 스테이지 참가 규모

# [2026-07 신민용 요청] 대륙별 참가 규모 재조정 — 원래는 "유럽/북남미 36,
# 아시아/아프리카 18(정확히 절반)"이었는데, 아시아·아프리카도 유럽과
# 동일한 36으로 올리고, 북남미는 대륙 통합 규모가 가장 크다는 점을 반영해
# 48로 확대했다. 아시아/아프리카는 이제 유럽과 완전히 같은 구조(경기 수·
# 컷 라인 전부 그대로 재사용)라 별도 설계가 필요 없다.
# [2026-09 개편, 신민용 확정: "월드컵/챔스에서 남미 북미를 나눌려고 해"]
# "북남미"(48팀 통합) → 남미(12개국)/북미(33개국) 개별 대륙으로 분리하며,
# 규모는 "3개 대회(챔스/유로파/컨퍼런스) × 32팀"을 기본 틀로 잡는다(신민용
# 확정) — 옛 북남미 48팀 통합 규모보다 둘 합(64)이 커지지만, 국가 수 격차가
# 큰 두 대륙(남미 12개국 vs 북미 33개국)을 억지로 한 규모에 맞추지 않고
# 각자 유럽/아시아/아프리카(36팀)에 준하는 독자 규모를 갖는 쪽을 택했다.
CL_TEAMS_BY_CONTINENT = {"유럽": 36, "남미": 32, "북미": 32, "아시아": 36, "아프리카": 36}

# 팀마다 리그 스테이지에서 치르는 경기 수(서로 다른 상대와 1경기씩).
# [2026-09 개편] 남미/북미(32팀)는 유럽/아시아/아프리카(36팀)와 규모가
# 비슷해 옛 북남미(48팀) 전용 9경기 특례를 없애고 표준 8경기를 그대로 쓴다.
CL_LEAGUE_GAMES_BY_CONTINENT = {"유럽": 8, "남미": 8, "북미": 8, "아시아": 8, "아프리카": 8}

# 리그 스테이지 순위 1~N위: 플레이오프 없이 바로 다음 토너먼트 라운드 직행.
CL_DIRECT_CUT_BY_CONTINENT = {"유럽": 8, "남미": 8, "북미": 8, "아시아": 8, "아프리카": 8}

# 리그 스테이지 순위 (직행 다음순위)~(직행+이 값)위: 플레이오프 대상.
# 이 인원의 절반이 플레이오프를 통과해 직행팀과 합류한다.
# [2026-09 개편] 남미/북미도 32팀 규모로 유럽/아시아/아프리카(36팀)와
# 표준 포맷을 공유한다 — 직행 8 + 플레이오프 16(→8명 통과) = 16강(16팀),
# 나머지(남미/북미는 25~32위 8팀)는 리그 스테이지에서 광탈(유럽 등과 동일
# 원칙 — 옛 북남미 48팀 특례였던 "전원 최소 플레이오프 기회" 보장은 규모가
# 줄면서 더 이상 유지하지 않는다).
CL_PLAYOFF_POOL_BY_CONTINENT = {"유럽": 16, "남미": 16, "북미": 16, "아시아": 16, "아프리카": 16}

def _cl_team_cap(continent: str) -> int:
    return CL_TEAMS_BY_CONTINENT.get(continent, CL_TEAMS)

def _cl_league_games(continent: str) -> int:
    return CL_LEAGUE_GAMES_BY_CONTINENT.get(continent, 8)

def _cl_direct_cut(continent: str) -> int:
    return CL_DIRECT_CUT_BY_CONTINENT.get(continent, 8)

def _cl_playoff_pool(continent: str) -> int:
    return CL_PLAYOFF_POOL_BY_CONTINENT.get(continent, 16)

# [2026-07 개편] 나라별 챔스 출전 슬롯 수 - 실제 UEFA처럼 리그 등급이 높을수록
# 한 나라에서 여러 팀이 동시에 나간다(1위만 나가던 방식 폐지).
#   SS등급(EPL 단독): 5장  S등급(빅리그): 4장  A등급: 3장  B등급: 2장  C~F등급: 1장
# 대륙별로 이 슬롯을 다 더하면 그 대륙 본선 정원(_cl_team_cap)을 훌쩍 넘는데
# (유럽만 봐도 최대 100장 안팎), 등급 높은 나라부터 순서대로 슬롯을 채워가다
# 정원에서 끊는다 - 마지막 나라는 남은 자리만큼만 받을 수도 있다.
#
# [버그 수정] 예전엔 이 슬롯을 country.grade(국가대표 FIFA 랭킹 기준 등급)로
# 계산했다 - 그런데 이건 '국가대표 전력'이지 '그 나라 클럽 리그 수준'이 아니다.
# 예: 모로코는 국가대표 세계 랭킹은 최상위권(FIFA 랭킹 기준 grade=S)이지만,
# 모로코 자국 리그 자체는 유럽 빅리그에 비할 바가 못 된다(선수 대부분이
# 해외파). 그 결과 실제로는 클럽 리그 인프라가 약한 아프리카 국가가 유럽
# 빅리그와 동급(S, 4장)의 챔스 슬롯을 받는 왜곡이 있었다. 클럽 대항전은
# 클럽 리그 수준(COUNTRY_LEAGUE_GRADE, get_league_grade())으로 슬롯을
# 정해야 한다 - 그 표에는 아프리카 최고가 B등급(모로코/나이지리아/이집트/
# 남아공)까지만 있어서 S등급 국가가 없는 대륙이 실제로 존재하게 된다.
# [2026-07 재조정, 신민용 지적: "챔스가 유럽만 등급 하나로 뭉뚱그려져서
# 스페인/프랑스가 똑같이 4장 받는 게 이상하다"] 등급(SS/S/A/B...) 단일
# 기준 대신, 실제 UEFA 계수 기반 접근 슬롯에 가까운 국가별 오버라이드를
# 우선 적용한다. 지정 안 된 나라는 그대로 등급 기본값(CL_SLOTS_BY_GRADE)
# 으로 폴백 — COUNTRY_OVR_ADJ/COUNTRY_SALARY_MULT와 같은 패턴.
CL_SLOTS_BY_GRADE = {"SS": 5, "S": 4, "A": 3, "B": 2, "C": 1, "D": 1, "E": 1, "F": 1}
CL_SLOTS_OVERRIDE = {
    # 최상위 (5장) — 잉글랜드는 이미 SS급이라 등급 기본값(5)과 동일하지만
    # 명시적으로 같이 적어 "최상위 그룹"이라는 의도를 코드에서도 드러낸다.
    "잉글랜드": 5, "스페인": 5, "이탈리아": 5, "독일": 5,
    # 상위 (3장)
    "프랑스": 3,
    # 중상위 (2장)
    "네덜란드": 2, "포르투갈": 2, "벨기에": 2,
    # 중위 (1장, 그래도 본선 직행)
    "튀르키예": 1, "오스트리아": 1, "스위스": 1, "덴마크": 1, "체코": 1,
    # 나머지 국가는 CL_SLOTS_BY_GRADE 등급 기본값으로 폴백
    # (하위권은 예선을 거쳐 1장 정도 배정되는 셈 — 별도 예선 시스템은
    # 미구현이라 지금은 "직행 1장"으로 동일하게 처리됨)
}

# ══════════════════════════════════════════════════════════════
# [2026-07 신설, 신민용 확정] 국가별 챔스 슬롯 동적 배정 — "덴마크=항상
# 1팀"처럼 영구 고정이 아니라, 그 대륙에서 최근 몇 시즌 챔스 성적이
# 좋은 나라일수록 슬롯이 자연스럽게 늘어나고 부진하면 줄어드는 구조.
# 실제 UEFA 계수 제도를 흉내낸 것 — 클럽월드컵(club_world_cup.py)의
# "4시즌 누적 점수제"와 완전히 같은 채점 함수(_team_stage_points)를
# 그대로 재사용해서, 대회당 아니라 "국가" 단위로 합산한 게 계수다.
#
# 데이터가 부족한 게임 초반(그 대륙에서 실측 챔스 시즌이 몇 번 안 쌓였을
# 때)엔 위 CL_SLOTS_OVERRIDE(유럽) / 등급 기본값(그 외 대륙)을 "시드값"
# 으로 그대로 쓰고, 시즌이 쌓이면서 자동으로 실측 계수 기반으로 넘어간다
# — 별도 전환 스위치 없이, "실측 데이터가 min개 이상 있으면 그걸 우선
# 사용"이라는 규칙 하나로 자연스럽게 전환됨.
CL_COEFF_SEASONS = 5      # 계수 산정에 쓰는 롤링 시즌 수 (실제 UEFA와 동일)
CL_COEFF_MIN_COUNTRIES = 6  # 이만큼 국가가 랭킹에 잡혀야 "데이터 충분"으로 보고 실측 사용


def _slots_from_rank(continent: str, rank_idx: int) -> int:
    """국가 순위(0-based, 계수 1위=0)를 슬롯 수로 변환.
    [2026-07 재조정, 신민용 확정] 4개 대륙 밴드를 각각 다르게 잡는다 —
    유럽/아시아/아프리카는 참가 규모(36개국)는 같아도 실제 상위권 쏠림
    정도가 다르고(유럽이 가장 쏠림), 북남미는 참가 규모 자체가 48개로
    더 크다(+남미 강호 쏠림도 반영해 한 단계 더 후하게).
    [2026-09 개편, 신민용 확정: "남미 북미를 나눌려고 해"] "북남미"
    단일 밴드를 남미/북미로 분리한다.
      남미(12개국, 정원 32): 브라질/아르헨티나급 쏠림이 강해 1위에게
      가장 후하게(5장) 준다 — 12개국뿐이라 하위권도 최소 1장은 받는다.
      북미(33개국, 정원 32): 미국/멕시코급 소수를 제외하면 국내 리그
      인프라 격차가 크다 — 19위 밖은 챔스 슬롯 없이 유로파/컨퍼런스만
      노리는 구조(실제 CONCACAF와 비슷하게 "챔스=강국 무대, 컨퍼런스=
      약소국도 도전 가능"이 되도록 상위 쏠림을 아시아/아프리카보다 세게)."""
    if continent == "남미":
        if rank_idx < 1:  return 5   # 1위
        if rank_idx < 3:  return 4   # 2~3위
        if rank_idx < 6:  return 3   # 4~6위
        if rank_idx < 10: return 2   # 7~10위
        return 1                     # 11~12위
    if continent == "북미":
        if rank_idx < 1:  return 5   # 1위
        if rank_idx < 3:  return 3   # 2~3위
        if rank_idx < 8:  return 2   # 4~8위
        if rank_idx < 18: return 1   # 9~18위
        return 0                     # 19위~ (챔스 슬롯 없음 — 유로파/컨퍼런스로)
    if continent == "아시아":
        if rank_idx < 2:  return 4   # 1~2위
        if rank_idx < 5:  return 3   # 3~5위
        if rank_idx < 10: return 2   # 6~10위
        return 1                     # 11위~
    if continent == "아프리카":
        if rank_idx < 2:  return 3   # 1~2위
        if rank_idx < 6:  return 2   # 3~6위
        return 1                     # 7위~
    # 유럽 (기본값) — 기존 그대로
    if rank_idx < 2:  return 5   # 1~2위
    if rank_idx < 4:  return 4   # 3~4위
    if rank_idx < 6:  return 3   # 5~6위
    if rank_idx < 10: return 2   # 7~10위
    return 1                     # 11위~


def _country_coefficients(conn, continent: str, upto_year: int, n_seasons: int = CL_COEFF_SEASONS):
    """continent(챔스 키: 유럽/아시아/아프리카/북남미)의 최근 n_seasons년치
    챔스 성적을 국가 단위로 합산한 계수 랭킹. [(country, pts), ...] 내림차순.
    [2026-07 성능수정] 팀별 개별 쿼리(N+1) 대신 대회당 1회 배치 조회로
    바꿔서, 매년 8주차마다 도는 이 함수가 리그 수가 많아질수록(실측
    664개 리그) 느려지던 문제를 없앴다."""
    from competition.club_world_cup import _batch_team_stage_points
    years = list(range(upto_year - n_seasons, upto_year))
    if not years:
        return []
    ph = ",".join("?" * len(years))
    tournaments = conn.execute(
        f"SELECT id, winner_team_id FROM cl_tournaments WHERE continent=? AND year IN ({ph})",
        (continent, *years)).fetchall()
    scores: dict = {}
    for t in tournaments:
        entries = conn.execute(
            "SELECT team_id, country FROM cl_entries WHERE tournament_id=?", (t["id"],)).fetchall()
        stage_pts = _batch_team_stage_points(conn, t["id"], t["winner_team_id"])
        for e in entries:
            pts = stage_pts.get(e["team_id"], 0)
            scores[e["country"]] = scores.get(e["country"], 0) + pts
    return sorted(scores.items(), key=lambda kv: -kv[1])


def get_cl_slots(country: str, grade: str, continent: str = None, year: int = None,
                  rank_idx: int = None) -> int:
    """나라별 챔스 슬롯 수. continent+year가 주어지면 최근 5시즌 실측
    계수로 동적 산정을 우선 시도하고, 데이터가 아직 부족하면(게임 초반)
    시드값(CL_SLOTS_OVERRIDE → 등급 기본값 순)으로 폴백한다.
    continent/year를 안 넘기면(하위호환) 예전처럼 시드값만 바로 반환.

    [2026-09 버그수정, 신민용 리포트: "남미 챔스가 시작 연도에 20팀만
    참가한다"] CL_SLOTS_OVERRIDE는 유럽 국가만 등록돼 있고(잉글랜드/
    스페인/...), 등급 기본값(CL_SLOTS_BY_GRADE, SS=5~F=1)도 국가당
    최대 5장뿐이라 — 첫 시즌(아직 계수 기록이 하나도 없어 위 실측
    분기를 못 타는 시점)엔 남미 12개국이 전부 이 폴백을 타는데, 이
    폴백 총합이 32장(정원)에 구조적으로 못 미친다(등급 기본값만으론
    12개국 다 합쳐도 32 근처도 안 나옴 — 실측: 20장). 북미(33개국)는
    국가 수가 많아 같은 폴백으로도 우연히 32를 넘겨서 문제가 안
    드러났을 뿐. rank_idx가 주어지고(호출부가 그 대륙 국가 순위를 이미
    알고 있는 경우) continent가 남미면, 계수 실측이 아직 없어도
    _slots_from_rank의 남미 전용 커브(등급순으로 매긴 rank_idx 기준,
    총합 정확히 32)를 그대로 써서 첫 시즌부터 정원을 채운다."""
    if continent and year:
        conn = get_conn()
        ranking = _country_coefficients(conn, continent, year)
        conn.close()
        if len(ranking) >= CL_COEFF_MIN_COUNTRIES:
            rank_map = {c: i for i, (c, _) in enumerate(ranking)}
            if country in rank_map:
                return _slots_from_rank(continent, rank_map[country])
            # 랭킹엔 없지만(최근 5시즌 챔스에 한 번도 못 나간 나라) 데이터
            # 자체는 충분한 상황 — 시드값이 있으면 그걸, 없으면 최하위(1장).
        elif continent == "남미" and rank_idx is not None:
            return _slots_from_rank(continent, rank_idx)
    if country in CL_SLOTS_OVERRIDE:
        return CL_SLOTS_OVERRIDE[country]
    return CL_SLOTS_BY_GRADE.get(grade, 1)

# ── entry 캐시 ─────────────────────────────────────
# [2026-08 리팩터링] competition_common.py로 이동(_entry_cache 자체도
# 그쪽으로 옮겼다 — 키에 match_table이 포함돼 있어 대회별로 안전하게
# 공유된다). 여기서는 이름 호환을 위해 얇게 위임만 한다.
def _clear_entry_cache():
    from competition.competition_common import clear_entry_cache
    clear_entry_cache()

STAGE_KO = {"league": "리그 스테이지", "PO": "플레이오프",   # TP: 예전 단판 형식 기록 표시용
            "R32": "32강", "R16": "16강", "QF": "8강", "SF": "4강", "F": "결승", "TP": "3/4위전"}
# 토너먼트 라운드 진행 순서 (플레이오프 다음부터)
# [2026-07] R32 추가 — 북남미(48팀)만 여기서 시작하고 다른 대륙은
# _first_stage_for()가 애초에 "R16"부터 반환하므로 R32 단계 자체를 건너뛴다.
_STAGE_ORDER = ["R32", "R16", "QF", "SF", "F"]

# 대륙 그룹핑: 게임 내 continent 값 → 챔스 대륙 키
#   오세아니아 → 아시아 편입, 북미/남미는 각자 독립 대륙(2026-09 개편,
#   신민용 확정: "남미 북미를 나눌려고 해" — 예전엔 "북남미"로 통합했었다).
CONTINENT_MAP = {
    "유럽": "유럽",
    "아시아": "아시아",
    "오세아니아": "아시아",
    "아프리카": "아프리카",
    "북미": "북미",
    "남미": "남미",
    "북중미": "북미",  # 하위호환
}
# 대회 이름
CL_CUP_NAME = {
    "유럽": "유럽 챔피언스리그",
    "아시아": "아시아 챔피언스리그",
    "아프리카": "아프리카 챔피언스리그",
    "남미": "남미 챔피언스리그",
    "북미": "북미 챔피언스리그",
    "북남미": "북미 챔피언스리그",  # 하위호환(옛 세이브 표기)
}

# [2026-08 신설] competition_common.py 공용 엔진에 연결하는 설정.
# 여기 정의된 값들은 리팩터링 전 CL_CUP_NAME/STAGE_KO/CL_ROUND_WEEKS/
# CL_LEAGUE_WEEKS/CL_END_WEEK/_STAGE_ORDER와 완전히 동일한 값을 그대로
# 참조한다(값 복제가 아니라 같은 객체를 담아서, 나중에 위 상수들이
# 바뀌면 cfg도 자동으로 같이 바뀜).
from competition.competition_common import CompetitionConfig, stage_ko_of   # [2026-12-21] 조별리그 단계 이름
CHAMPIONS_CFG = CompetitionConfig(
    match_table="cl_matches",
    entry_table="cl_entries",
    tournament_table="cl_tournaments",
    history_table="cl_history",
    competition_name_by_continent=CL_CUP_NAME,
    award_prefix="챔피언스리그",
    momentum_type="ucl_champion",
    stage_ko=STAGE_KO,
    round_weeks=CL_ROUND_WEEKS,
    league_weeks=CL_LEAGUE_WEEKS,
    end_week=CL_END_WEEK,
    stage_order=_STAGE_ORDER,
    # [2026-09 신설, 신민용 확정: "챔스/유로파/컨퍼런스/클럽월드컵은 결승과
    # 3/4위전을 홈 어드밴티지 없이 원정 vs 원정으로"] EUROPA_CFG/
    # CONFERENCE_CFG도 이 값을 그대로 물려받는다(둘 다 STAGE_KO/
    # _STAGE_ORDER처럼 이 모듈 값을 재사용).
    neutral_stages=("F", "TP"),
    manager_bonus=True,   # [2026-10 6번 ③-1 확장] 감독 능력 경기 보정
    ko_leg_weeks=CL_ROUND_LEG_WEEKS,   # [2026-11-13] 홈·원정 2경기 토너먼트
)

# 결과별 보상 (명성, 인기, 행복도) - 클럽 대회는 국가대표보다 약간 낮게
_REWARD = {
    "우승":         (18, 12, 16),
    "준우승":       (11,  7,  8),
    "3위":          ( 9,  5,  6),
    "4위":          ( 6,  3,  4),
    "4강":          ( 7,  4,  5),  # 3/4위전 없는 경우 호환
    "8강":          ( 4,  3,  3),
    "16강":         ( 2,  2,  1),
    "플레이오프":    ( 1,  1,  0),  # 직행 실패, 플레이오프에서 탈락
    "리그 스테이지": ( 1,  0, -1),  # 리그 스테이지에서 컷(광탈)
    "16강 탈락":     ( 2,  2,  1),
    "8강 탈락":      ( 4,  3,  3),
    "4강 탈락":      ( 7,  4,  5),
}

# ─────────────────────────────────────────────
# 조회 헬퍼
# ─────────────────────────────────────────────

def get_cl_tournament(year, continent):
    """해당 연도+대륙의 챔스 row (없으면 None)."""
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM cl_tournaments WHERE year=? AND continent=? ORDER BY id DESC LIMIT 1",
        (year, continent)).fetchone()
    conn.close()
    return dict(row) if row else None


def _my_continent(p):
    """내 소속팀이 속한 대륙(챔스 키). 팀 없으면 None."""
    tid = p.get("current_team_id", 0)
    if not tid:
        return None
    conn = get_conn()
    row = conn.execute(
        """SELECT cn.continent FROM teams t
           JOIN countries cn ON t.country_id = cn.id
           WHERE t.id=?""", (tid,)).fetchone()
    conn.close()
    if not row:
        return None
    return CONTINENT_MAP.get(row["continent"])


def _my_cl_tournament(p, year):
    """내 대륙의 이번 연도 챔스 (있으면). 내 팀이 출전했는지와 무관."""
    cont = _my_continent(p)
    if not cont:
        return None
    return get_cl_tournament(year, cont)


def get_my_cl_match(week, day=None, p=None, st=None):
    """이번 주차(또는 특정 day)에 내가 뛸 챔스 경기가 있으면 dict, 없으면 None.

    [2026-07 최적화, 신민용 리포트: "일 단위 전환 후 전체적으로 렉"] p를
    넘기면 get_player() 재조회를 생략한다 — center_panel의 하루 셀
    새로고침이 하루당 여러 번 이런 조회 함수를 부르는데, 그때마다
    새로 get_player()를 하는 게 누적 지연의 큰 비중을 차지했다."""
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
    t = _my_cl_tournament(p, st["current_year"])
    if not t or t["status"] == "done":
        return None
    # 출전 자격 체크: 대회 생성(41주) 당시 등록된 내 팀과 현재 팀이 같아야 한다.
    #   시즌 중 다른 팀으로 이적한 경우(등록 마감 후 합류)는 그 시즌 챔스에 못 뛴다.
    reg_tid = t.get("my_team_id", 0)
    if not reg_tid or reg_tid != tid:
        return None

    conn = get_conn()
    if day is not None:
        m = conn.execute(
            """SELECT * FROM cl_matches
               WHERE tournament_id=? AND week=? AND home_score=-1
                 AND (home_team_id=? OR away_team_id=?) AND (day=? OR day IS NULL OR day=0)""",
            (t["id"], week, tid, tid, day)).fetchone()
    else:
        m = conn.execute(
            """SELECT * FROM cl_matches
               WHERE tournament_id=? AND week=? AND home_score=-1
                 AND (home_team_id=? OR away_team_id=?)""",
            (t["id"], week, tid, tid)).fetchone()
    if not m:
        conn.close()
        return None
    is_home = (m["home_team_id"] == tid)
    opp_id = m["away_team_id"] if is_home else m["home_team_id"]
    oe = conn.execute(
        "SELECT team_name, flag FROM cl_entries WHERE tournament_id=? AND team_id=?",
        (t["id"], opp_id)).fetchone()
    conn.close()
    return {
        "cl": True,                       # 클럽 챔스 경기 표시 플래그
        "match_id": m["id"],
        "tournament_id": t["id"],
        "league_name": t["name"],         # 대회명 (UI 호환 위해 league_name 키 사용)
        "stage": m["stage"],
        # [2026-11-13] 홈·원정 2경기면 "16강 1차전"/"16강 2차전"
        "stage_ko": _stage_label(stage_ko_of(CHAMPIONS_CFG, m, m["stage"]), _leg_of(m)),
        "leg": _leg_of(m),
        "grp": m["grp"] if "grp" in m.keys() else "",
        "opp": oe["team_name"] if oe else "?",
        "opp_flag": oe["flag"] if oe else "",
        "is_home": is_home,
        "neutral": m["stage"] in CHAMPIONS_CFG.neutral_stages,   # [2026-11] 중립 경기(결승 등) — 시뮬이 home_adv=0이라 화면에도 홈/원정 대신 "중립"
        "week": week,
    }


def has_my_cl_match_between(week_from, week_to):
    """주차 범위 내 내 챔스 경기 존재 여부 (센터패널 표시용)."""
    for w in range(week_from, week_to + 1):
        if get_my_cl_match(w):
            return True
    return False


# ─────────────────────────────────────────────
# 대회 생성 (41주차 진입 시)
# ─────────────────────────────────────────────

def start_champions_league(year, season):
    """CL_START_WEEK(8주차) 진입 시 호출. 4개 대륙 챔스를 모두 생성.

    [2026-07] season은 '이번 시즌'(막 시작해서 아직 진행 중) 값이 넘어온다.
    출전팀은 직전 시즌(season-1)의 '이미 확정된 최종 순위'로 뽑아야 하므로
    (이번 시즌은 이제 막 8주차라 순위표가 완성돼 있지 않음), 실제 조회는
    prev_season = season-1 기준으로 한다. season-1이 없으면(첫 시즌) 스킵.
    """
    from game_engine import add_log, get_player
    import time
    _t0 = time.perf_counter()
    p = get_player()
    if not p:
        return
    prev_season = season - 1
    # [2026-07 재설계, 신민용 확정] 예전엔 "직전 시즌이 없으면(1년차) 챔스
    # 자체를 생략"했는데, 이러면 게임 초반 몇 년간 챔스/이 게임의 클럽월드컵
    # 등 국제 클럽대항전 역사가 통째로 비어버린다. 플레이어는 MIN_INTL_CALLUP_AGE
    # (17세) 나이 제한 때문에 1년차(16세)엔 애초에 국대에 못 뽑히므로 "가짜
    # 시즌 도중 내가 소집되는" 위험은 이미 구조적으로 차단돼 있다 — 그래서
    # 1년차도 그냥 정상 진행하고, 없는 "직전 시즌 순위"만 team_strength 기반
    # 추정 순위로 대체한다(_select_entries 내부의 _pseudo_season_standings
    # 참고). prev_season이 음수로 내려가는 건 이론상 불가능하지만 방어적으로만 막는다.
    if prev_season < 0:
        return

    # 이미 만들어졌으면(어느 대륙이든) 중복 생성 방지
    if get_cl_tournament(year, "유럽"):
        return

    _clear_entry_cache()   # 새 시즌 대회 → 이전 캐시 무효화

    my_cont = _my_continent(p)
    my_tid = p.get("current_team_id", 0)

    for cont in ("유럽", "아시아", "아프리카", "남미", "북미"):
        entries = _select_entries(cont, prev_season, year)
        if len(entries) < 4:
            continue  # 출전팀 부족하면 그 대륙 대회 생략
        _build_tournament(year, cont, entries, my_tid if cont == my_cont else 0)
    print(f"[PERF] 챔스 5대륙 생성(슬롯 계산 포함) {time.perf_counter()-_t0:.2f}s")

    # ── 내 대회 안내 로그 (출전 자격 = 직전 시즌 내 리그 순위가 배정 슬롯 안) ──
    if my_cont and my_tid:
        t = get_cl_tournament(year, my_cont)
        if t:
            # 출전 자격 판정: 내 팀이 직전 시즌 '내 1부 리그'에서 CL 슬롯 안에 들었는가?
            qualified = _is_my_team_cl_qualified(p, my_tid, prev_season, year)
            conn = get_conn()
            mine = conn.execute(
                "SELECT 1 FROM cl_entries WHERE tournament_id=? AND team_id=?",
                (t["id"], my_tid)).fetchone()
            conn.close()

            if mine:
                # 본선 진출 (자격도 당연히 있음)
                conn = get_conn()
                conn.execute("UPDATE cl_tournaments SET my_qualified=1 WHERE id=?",
                             (t["id"],))
                conn.commit(); conn.close()
                add_log("─" * 44, "sep")
                add_log(f"🏆 {year}년 {t['name']} 개막!  내 팀 본선 진출!",
                        "event", year, CL_START_WEEK)
                add_log(f"   리그 스테이지 {CL_LEAGUE_WEEKS[0]}주차부터 시작",
                        "event", year, CL_START_WEEK)
            elif qualified:
                # 슬롯 안(자격)인데 32팀 컷 등으로 본선엔 못 들어감 → '본선 진출 실패'
                conn = get_conn()
                conn.execute("UPDATE cl_tournaments SET my_qualified=1 WHERE id=?",
                             (t["id"],))
                trow = conn.execute("SELECT name FROM teams WHERE id=?",
                                    (my_tid,)).fetchone()
                conn.commit(); conn.close()
                team_name = trow["name"] if trow else ""
                _save_trophy(year, team_name, t["name"], "본선 진출 실패")
                add_log("─" * 44, "sep")
                add_log(f"🏆 {year}년 {t['name']}  챔스 출전권 확보했지만 본선 진출 실패",
                        "event", year, CL_START_WEEK)
            # else: 슬롯 밖(자격 없음) → 챔스와 무관, 아무것도 안 뜸 (침묵)


def _pseudo_season_standings(league_id):
    """[2026-07 신설] 1년차(직전 시즌 자체가 없음)에 챔스 출전팀을 뽑아야
    할 때 쓰는 가상 순위표. get_league_standings(season=0)은 실제 경기가
    하나도 없어서 그 리그 소속팀을 전부 0승0무0패로 반환하는데, 이러면
    정렬 기준(pts/gd/득점)이 전부 동률이라 사실상 team_id 순서 같은
    의미 없는 순서로 챔스 출전팀이 뽑힌다. 대신 팀 평균 OVR(=선수 생성 때
    이미 확정된 team_strength의 결과물)로 정렬해서, '한 시즌 뛰었다면
    이런 순서로 끝났을 것'이라는 그럴듯한 가상 순위를 만든다."""
    conn = get_conn()
    rows = conn.execute(
        """SELECT t.id AS id, t.name AS name, AVG(a.ovr) AS avg_ovr
           FROM teams t LEFT JOIN ai_players a ON a.team_id = t.id
           WHERE t.league_id=? GROUP BY t.id""", (league_id,)).fetchall()
    conn.close()
    ranked = sorted(
        [{"id": r["id"], "name": r["name"], "wins": 0, "draws": 0, "losses": 0,
          "goals_for": 0, "goals_against": 0, "pts": 0, "gd": 0}
         for r in rows],
        key=lambda r: -(next(x["avg_ovr"] for x in rows if x["id"] == r["id"]) or 0))
    return ranked


def _standings_or_pseudo(league_id, season):
    """season<1(1년차, 참고할 직전 시즌 자체가 없음)이면 가상 순위,
    아니면 실제 순위표. _select_entries/_is_my_team_cl_qualified 공용."""
    from game_engine import get_league_standings
    from competition.league_regions import qualification_order   # [2026-12-22] 권역 리그(미국 1부)는 출전권 순서가 따로 있다
    rows = _pseudo_season_standings(league_id) if season < 1 else get_league_standings(league_id, season=season)
    return qualification_order(league_id, rows, season)


def _is_my_team_cl_qualified(p, my_tid, season, year=None):
    """내 팀이 그 시즌 '내 1부 리그'에서 CL 슬롯(CL_SLOTS_BY_GRADE) 안에 드는지
    — 챔스 출전 자격 판정. 챔스는 1부(tier=1) 리그 소속만 자격이 있고,
    그 나라 등급에 따라 1~4위까지도 출전할 수 있다(2부 이하는 자격 없음)."""
    if not my_tid:
        return False
    conn = get_conn()
    row = conn.execute(
        "SELECT league_id FROM teams WHERE id=?", (my_tid,)).fetchone()
    if not row:
        conn.close()
        return False
    lid = row["league_id"]
    lg_row = conn.execute(
        """SELECT l.tier AS tier, cn.name AS country, cn.continent AS continent FROM leagues l
           JOIN countries cn ON l.country_id = cn.id WHERE l.id=?""", (lid,)).fetchone()
    conn.close()
    # 1부가 아니면 챔스 자격 없음 (2부 1위는 승격 대상일 뿐)
    if not lg_row or lg_row["tier"] != 1:
        return False
    # [버그 수정] 국가대표 grade가 아니라 클럽 리그 grade로 슬롯 수를 정한다.
    league_grade = get_country_league_grade(lg_row["country"])
    cl_cont = CONTINENT_MAP.get(lg_row["continent"])
    slots = get_cl_slots(lg_row["country"], league_grade, cl_cont, year)
    standings = _standings_or_pseudo(lid, season)
    if not standings:
        return False
    my_rank = next((i for i, r in enumerate(standings, start=1) if r["id"] == my_tid), None)
    return my_rank is not None and my_rank <= slots


def _select_entries(continent, season, year=None):
    """대륙 소속 각 1부 리그에서, 나라 등급별 슬롯 수(CL_SLOTS_BY_GRADE)만큼
    순위표 상위팀을 뽑는다 (대륙별 정원은 _cl_team_cap — 36 또는 48).

    규칙:
      - 나라 등급이 높을수록(S~F) 한 나라에서 나가는 팀 수가 많음 (최대 4장)
      - 등급 높은 나라부터 순서대로 슬롯을 소진, 정원에서 컷
        (마지막 나라는 남은 자리만큼만 받을 수 있음 — 부분 배정)
      - 각 나라 안에서는 '직전 시즌 최종 순위' 상위팀부터 배정된 슬롯 수만큼
    반환: [{team_id, team_name, flag, ovr, grade, country, cl_rank}, ...] (최대 32)
    cl_rank: 그 나라 안에서 몇 위로 출전했는지 (1=리그 우승팀, 2=2위 ...)
    """
    from game_engine import get_league_standings

    game_conts = [gc for gc, ck in CONTINENT_MAP.items() if ck == continent]
    cap = _cl_team_cap(continent)

    conn = get_conn()
    placeholders = ",".join("?" * len(game_conts))
    leagues = conn.execute(
        f"""SELECT l.id AS lid, cn.name AS country, cn.flag AS flag, cn.grade AS grade
            FROM leagues l JOIN countries cn ON l.country_id = cn.id
            WHERE l.tier = 1 AND cn.continent IN ({placeholders})""",
        game_conts).fetchall()
    leagues = [dict(r) for r in leagues]
    conn.close()

    # [버그 수정] 슬롯/정렬 기준을 국가대표 grade(cn.grade)가 아니라 클럽 리그
    # grade(COUNTRY_LEAGUE_GRADE)로 바꾼다. r["grade"]는 아래에서 그대로
    # league_grade로 덮어써서, _entry_from()이 만드는 entry의 "grade" 필드도
    # (화면에 노출되는 값도) 클럽 리그 등급을 가리키게 통일한다.
    for lg in leagues:
        lg["grade"] = get_country_league_grade(lg["country"])

    # 등급 높은 나라 우선 (정원 초과 시 컷 기준 + 슬롯 배정 우선순위)
    grade_rank = {"SS": 8, "S": 7, "A": 6, "B": 5, "C": 4, "D": 3, "E": 2, "F": 1}
    leagues.sort(key=lambda r: -grade_rank.get(r["grade"], 0))

    picked = []
    for lg in leagues:
        remaining = cap - len(picked)
        if remaining <= 0:
            break
        slots = min(get_cl_slots(lg["country"], lg["grade"], continent, year), remaining)
        rows = _standings_or_pseudo(lg["lid"], season)
        if not rows:
            continue
        for rank, row in enumerate(rows[:slots], start=1):
            picked.append(_entry_from(lg, row, cl_rank=rank))
        if len(picked) >= cap:
            break
    return picked[:cap]


def _entry_from(lg, standing_row, cl_rank=1):
    """[2026-08 리팩터링] competition_common.entry_from으로 이동
    (완전 동일 로직) — 위임만."""
    from competition.competition_common import entry_from
    return entry_from(lg, standing_row, cl_rank)


def _league_phase_pairs(entries, games, my_tid):
    """[2026-08 리팩터링] competition_common.league_phase_pairs로 이동
    (완전 동일 로직) — 위임만."""
    from competition.competition_common import league_phase_pairs
    return league_phase_pairs(entries, games, my_tid)


def _build_tournament(year, continent, entries, my_tid):
    """[2026-08 리팩터링] competition_common.build_tournament으로 이동
    (완전 동일 로직) — team_cap/games만 챔스 전용 C그룹 함수로 계산해 넘긴다."""
    from competition.competition_common import build_tournament
    build_tournament(CHAMPIONS_CFG, year, continent, entries, my_tid,
                      team_cap=_cl_team_cap(continent), games=_cl_league_games(continent))


def _first_stage_for(n):
    """[2026-08 리팩터링] competition_common.first_stage_for로 이동
    (완전 동일 로직) — 위임만."""
    from competition.competition_common import first_stage_for
    return first_stage_for(n)


# ─────────────────────────────────────────────
# 주차 처리 (advance_4weeks에서 매주 호출)
# ─────────────────────────────────────────────

def process_cl_week(week):
    """이번 주차의 남은 챔스 경기(AI) 시뮬 + 라운드 진행 (모든 대륙)."""
    from game_engine import get_state
    st = get_state()
    if not st:
        return
    year = st["current_year"]
    # [2026-09 신설] 시즌 중 이적으로 소속팀이 바뀌었으면 먼저 대회 등록을
    # 맞춘다 — 챔스는 5주차 개막에 리그페이즈 대진을 한 번에 다 만들어두므로,
    # 이게 없으면 여름 이적 후 새 소속팀 챔스를 시즌 내내 직접 못 뛴다
    # (competition_common.resync_my_registration 주석 참고).
    try:
        from competition.competition_common import resync_my_registration
        resync_my_registration(CHAMPIONS_CFG, year)
    except Exception as _e:
        print("[CL] resync_my_registration 실패(건너뜀):", _e, flush=True)

    for cont in ("유럽", "아시아", "아프리카", "남미", "북미"):
        t = get_cl_tournament(year, cont)
        if not t or t["status"] == "done":
            continue
        _process_one(t, week)


def _process_one(t, week):
    """단일 대회: 이번 주차 이하 미진행 경기 AI 시뮬 → 라운드/스테이지 마감.

    [2026-11-13] 유로파·컨퍼런스가 쓰는 competition_common.process_one과 본문이 완전히 같던 복사본이라,
    홈·원정 2경기 처리(1차전 먼저 저장 → 2차전, 합산·진출팀 기록)를 한 곳에서 관리하도록 위임한다."""
    from competition.competition_common import process_one
    league_end_week = CL_LEAGUE_WEEKS[0] + _cl_league_games(t["continent"]) - 1
    process_one(CHAMPIONS_CFG, t, week, league_end_week, CL_PLAYOFF_WEEK, CL_ROUND_WEEKS, _STAGE_ORDER,
                _finalize_league_phase, _finalize_playoff, _advance_round, _finish_tournament)


# ─────────────────────────────────────────────
# 경기 시뮬 (AI)
# ─────────────────────────────────────────────

def _entry(tid, team_id):
    """[2026-08 리팩터링] competition_common.entry로 이동
    (완전 동일 로직) — 위임만."""
    from competition.competition_common import entry
    return entry(CHAMPIONS_CFG, tid, team_id)


def _match_outcome(h_ovr, a_ovr, neutral=False):
    """[2026-08 리팩터링] competition_common.match_outcome으로 이동
    (완전 동일 로직) — 위임만."""
    from competition.competition_common import match_outcome
    return match_outcome(h_ovr, a_ovr, neutral=neutral)


def _resolve_pso(h_ovr, a_ovr, neutral=False):
    """[2026-08 리팩터링] competition_common.resolve_pso로 이동
    (완전 동일 로직) — 위임만."""
    from competition.competition_common import resolve_pso
    return resolve_pso(h_ovr, a_ovr, neutral=neutral)


def _cont_rule(cfg, t=None):
    """[2026-11 전력 기준 통일] 내 팀 경기 전력 가산 규칙 — competition_common.cont_strength_rule.
    t(대회 행)를 넘기면 그 대회 득점 배율까지 붙는다([2026-11 득점 환경])."""
    from competition.competition_common import cont_strength_rule
    return cont_strength_rule(cfg, t)


def _sim_ai_match(t, m, my_played=False, conn=None, reason="injury", batch=None, forced=None):
    """[2026-08 리팩터링] competition_common.sim_ai_match로 이동
    (완전 동일 로직) — 위임만. forced: [G1] 내 팀 경기 체인 엔진 스코어(내가 결장)."""
    from competition.competition_common import sim_ai_match
    sim_ai_match(CHAMPIONS_CFG, t, m, my_played=my_played, conn=conn, reason=reason, batch=batch,
                 forced=forced)


def _leg_of(m):
    """[2026-11-13] 경기 행의 leg(0 단판/1 1차전/2 2차전) — competition_common.leg_of."""
    from competition.competition_common import leg_of
    return leg_of(m)


def _stage_label(stage_text, leg):
    """[2026-11-13] "16강" → "16강 1차전" 등 — competition_common.stage_label."""
    from competition.competition_common import stage_label
    return stage_label(stage_text, leg)


def _winner_of(m):
    """[2026-08 리팩터링] competition_common.winner_of로 이동
    (완전 동일 로직) — 위임만."""
    from competition.competition_common import winner_of
    return winner_of(m)


# ─────────────────────────────────────────────
# 내 경기 시뮬
# ─────────────────────────────────────────────

def sim_my_cl_match_as_ai(week, p, reason="injury", day=None):
    """[2026-07 신설, 버그수정] 부상 등으로 내가 못 뛸 때 내 챔스 경기를
    AI끼리 시뮬레이션 — cup_engine.sim_my_cup_match_as_ai와 동일한 이유로
    신설(이게 없으면 그 경기가 영원히 미완료로 남아 대회 진행이 멈춘다).

    [2026-07 버그수정, 신민용 리포트: "부상으로 경기 못 나갔는데 감독관계가
    그대로다"] game_engine._sim_my_team_match_as_ai와 동일한 이유로,
    이 챔스 AI-대체 경로도 결장 페널티(manager_relation -1)를 적용한다."""
    info = get_my_cl_match(week, day=day)
    if not info:
        return
    conn = get_conn()
    t = dict(conn.execute("SELECT * FROM cl_tournaments WHERE id=?",
                          (info["tournament_id"],)).fetchone())
    m = dict(conn.execute("SELECT * FROM cl_matches WHERE id=?",
                          (info["match_id"],)).fetchone())
    conn.close()
    # [G1] 내 팀 경기는 내가 결장해도 체인 엔진(나 없이)으로 결과를 낸다. 연장 후 동점이면 승부차기는 예전 공식.
    if m["home_score"] != -1:
        return  # 이미 처리됨(멱등)
    from game_engine import _chain_team_score, _home_advantage
    from competition.competition_common import agg_before, finalize_ties
    _leg = _leg_of(m)
    _agg = (0, 0)
    if _leg == 2:   # [2026-11-13] 2차전은 합산 동점일 때만 연장
        _ca = get_conn()
        _agg = agg_before(_ca, CHAMPIONS_CFG, m)
        _ca.close()
    _cs = _chain_team_score(m["home_team_id"], m["away_team_id"],
                            0.0 if m["stage"] in CHAMPIONS_CFG.neutral_stages else _home_advantage(),
                            extra_time=(m["stage"] != "league" and _leg != 1),
                            agg_home=_agg[0], agg_away=_agg[1],
                            strength_rule=_cont_rule(CHAMPIONS_CFG, t),
                            match_ctx=__import__("squad.team_plan", fromlist=["team_plan"]).match_ctx("cont", m["stage"], "cl_matches", m["id"],
                                                                        m.get("tournament_id"), m.get("day") or day))   # [2026-12-11 B]
    _sim_ai_match(t, m, my_played=False, reason=reason,
                  forced=((_cs["home_score"], _cs["away_score"]) if _cs is not None else None))
    from game_engine import update_player, _calc_manager_rel
    update_player(manager_relation=_calc_manager_rel(p, 0, "", played=False, not_played_penalty=2))
    # [2026-10 신민용 요청] 내가 결장한 이 경기도 경기 상세를 볼 수 있게 — 체인 엔진 기록(나 없음)을 관전 기록으로 저장.
    from match_sim import controlled_matches as _cm_abs
    finalize_ties(CHAMPIONS_CFG, t)   # [2026-11-13] 2차전이면 합산·진출팀 기록
    _cm_abs.save_absent_match(_cs, m["home_team_id"], m["away_team_id"], info.get("is_home"),
                              (_stage_label(f"{t.get('name') or '챔피언스리그'} {stage_ko_of(CHAMPIONS_CFG, m, '')}", _leg)
                               if _leg else (t.get("name") or "챔피언스리그")), "cl",
                              week=week, day=m.get("day") or day,
                              reason=reason,
                              neutral=bool(info.get("neutral")))   # [2026-11] 중립 경기면 상세·로그에 "중립"


def simulate_my_cl_match(week, p, day=None):
    """내가 출전하는 챔스 경기."""
    from game_engine import (add_log, get_player, update_player,
                             _player_perf, _my_result, _update_pop, _gen_score,
                             _save_match_detail, _soft_cap,
                             _check_suspended, _check_bench, _roll_red_card,
                             _apply_red_card_dismissal,
                             _roll_card_events)
    info = get_my_cl_match(week, day=day)
    if not info:
        return
    conn = get_conn()
    t = dict(conn.execute("SELECT * FROM cl_tournaments WHERE id=?",
                          (info["tournament_id"],)).fetchone())
    m = dict(conn.execute("SELECT * FROM cl_matches WHERE id=?",
                          (info["match_id"],)).fetchone())
    conn.close()

    he = _entry(t["id"], m["home_team_id"])
    ae = _entry(t["id"], m["away_team_id"])
    is_home = info["is_home"]
    # [2026-11-13] 홈·원정 2경기 — 1차전은 연장 없음, 2차전은 1차전 스코어(합산)를 엔진에 넘긴다.
    from competition.competition_common import agg_before, needs_decider, finalize_ties
    _leg = _leg_of(m)
    _agg = (0, 0)
    if _leg == 2:
        _ca = get_conn()
        _agg = agg_before(_ca, CHAMPIONS_CFG, m)
        _ca.close()

    # [2026-10 대회별 카드 규칙] UEFA 63조 — 3장(이후 홀수)째 정지, 8강 종료 후 누적 소멸.
    try:
        from competition import card_rules as _cr
        _cr.prepare_club_europe_match(p, f"cl_tournaments:{t['id']}", m.get("stage"))
    except Exception as _cre:
        print("card_rules 챔스 경기 준비 오류(예전 규칙으로):", _cre)
    # [2026-07 신설] 출전정지 체크 — 퇴장 다음 경기는 강제 결장.
    _suspended, _new_susp = _check_suspended(p, field="cl_suspension")
    if _suspended:
        update_player(cl_suspension=_new_susp)
        from game_engine import suspension_log_text as _susp_log_text
        add_log(_susp_log_text("cl_suspension", _new_susp),
                "event")

    # 내 출전 보너스 (클럽 리그 경기와 동일: 격차 기반 에이스 영향력)
    # [2026-07 통일] 예전엔 리그(game_engine._simulate_match)만 "OVR가
    # 높을수록 같은 격차라도 더 크게 반영"하는 볼록 가속 + 소프트캡을 쓰고
    # 챔스는 선형+하드컷(14.0)이라, 월드클래스 선수가 챔스에서 팀을 끌어
    # 올리는 정도가 리그보다 오히려 약하게 나오는 불일치가 있었다. 리그와
    # 완전히 동일한 공식으로 맞춘다.
    _my_ovr = p.get("ovr", 40)
    _team_ovr = he["ovr"] if is_home else ae["ovr"]
    _gap = max(0.0, _my_ovr - _team_ovr)
    # [2026-08 신설, 신민용 리포트: "챔스도 리그처럼 벤치가 있어야 한다"]
    # 리그(game_engine._check_bench)와 동일 로직 재사용, 비교 기준만 이
    # 경기의 팀 OVR(_team_ovr)로 넘긴다. 출전정지면 벤치 확률은 무의미
    # 하므로 건너뛴다(우선순위: 징계 > 벤치).
    _benched = (not _suspended) and _check_bench(p, team_avg_ovr=_team_ovr, club_match=True)   # [2026-10 my_loan] 클럽 경기
    _my_started_pre = 0 if (_suspended or _benched) else 1   # [2026-11] 경기 전 선발 여부(교체 출전 구분용)
    if _benched:
        add_log("🪑 교체 명단에서 시작", "event")
    _star = 1.0 + max(0.0, (_my_ovr - 60) / 40.0) ** 1.8 * 3.0
    bonus = _gap * 0.30 * _star + max(0.0, _my_ovr - 50) * 0.08
    bonus = _soft_cap(bonus, 30.0)
    # [2026-07 신설] '리더십' 성격의 team_win_bonus 연결 (정의만 돼있고 실제
    # 경기엔 미연결 상태였음) — 캐리 보너스에 작은 배율만 얹는다.
    from constants import PERSONALITY_EFFECTS
    _pe = PERSONALITY_EFFECTS.get(p.get("personality", ""), {})
    if "team_win_bonus" in _pe:
        bonus *= (1.0 + _pe["team_win_bonus"])
    bonus = 0.0   # [G1] 캐리 보정 제거(신민용 확정 5) — 내 능력치가 체인 엔진 경합에 직접 들어간다
    h_ovr = he["ovr"] + (bonus if is_home else 0)
    a_ovr = ae["ovr"] + (0 if is_home else bonus)

    # [2026-08 신설, 신민용 요청: "챔피언스리그처럼 다른 국가 팀이랑 하면
    # 라인업 평점이 안 뜬다"] 리그(game_engine._simulate_match)와 동일한
    # 원칙 — "내가 직접 보는 경기"만 실제 포메이션 매치업(match_sim.
    # tactical_engine)으로 정교하게 돌리고, 실패하면 예전 방식(팀 OVR
    # 차이 확률표)으로 조용히 폴백한다. 챔스 상대는 실제 다른 나라
    # ai_players 로스터라(entry()가 진짜 teams 행에서 뽑음) 리그와 완전히
    # 같은 방식으로 로스터/포메이션을 가져올 수 있다.
    # [2026-09 버그수정, 신민용 리포트: "그럼 플레이어가 뛰는 16강은 이제
    # 홈 어드벤티지가 생겼다는거지?"] 예전엔 스테이지 상관없이 항상
    # home_adv=0.0이었다 — "결승/3·4위전만 중립"이라는 이번 설계와 달리
    # 16강 등 초반 라운드까지 내가 직접 뛰는 경기는 전부 홈 어드벤티지가
    # 없던 상태였다(AI끼리는 원래도 라운드별로 정상 적용됐음). neutral_
    # stages(F/TP)에 없는 라운드는 리그와 동일하게 _home_advantage()
    # (1.5~4.5 랜덤)를 쓰게 고친다.
    from game_engine import _home_advantage
    _neutral_stage = m["stage"] in CHAMPIONS_CFG.neutral_stages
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
        from match_sim.tactical_engine import simulate_my_match
        from game_engine import _team_formation, _chain_me_spec
        _fconn = get_conn()
        _c = _fconn.cursor()
        home_formation = _team_formation(_c, m["home_team_id"])
        away_formation = _team_formation(_c, m["away_team_id"])
        _fconn.close()
        sim = simulate_my_match(
            m["home_team_id"], m["away_team_id"], home_formation, away_formation,
            home_adv=(0.0 if _neutral_stage else _home_advantage()),
            extra_time=(m["stage"] != "league" and _leg != 1),
            agg_home=_agg[0], agg_away=_agg[1],
            me=_chain_me_spec(p, is_home, "out" if _suspended else ("bench" if _benched else "start")),
            strength_rule=_cont_rule(CHAMPIONS_CFG, t),   # [2026-11 전력 기준 통일] + 득점 배율
            match_ctx=__import__("squad.team_plan", fromlist=["team_plan"]).match_ctx("cont", m["stage"], "cl_matches", m["id"],
                                                        m.get("tournament_id"), m.get("day") or day))   # [2026-12-11 B]
        hs, as_ = sim["home_score"], sim["away_score"]
        hs90, as90 = sim.get("home_score_90", hs), sim.get("away_score_90", as_)
        went_et = bool(sim.get("went_extra_time"))
        _subs = {"home": sim.get("home_subs") or [], "away": sim.get("away_subs") or []}
        engine_stats = {"home": sim["home_stats"], "away": sim["away_stats"]}
        engine_plog = sim["possession_log"]
        player_ratings = {"home": sim.get("home_player_ratings") or [],
                          "away": sim.get("away_player_ratings") or []}
        outcome = "draw" if hs == as_ else ("home" if hs > as_ else "away")
        _chain = sim
    except Exception as _e_chain:
        from game_engine import _chain_note_error
        _chain_note_error(__name__, _e_chain)
        _chain = None
        engine_stats = engine_plog = player_ratings = None
        outcome = _match_outcome(h_ovr, a_ovr, neutral=_neutral_stage)
        hs, as_ = _gen_score(outcome, h_ovr - a_ovr, top=(h_ovr, a_ovr))

    pso_winner, pso_score = 0, ""
    _pso_res = None
    is_ko = (m["stage"] != "league")  # [2026-07 버그 수정] 조별리그->리그 스테이지 개편 후 남아있던 옛 스테이지명 비교
    if is_ko and needs_decider(_leg, hs, as_, _agg):   # [2026-11-13] 2차전은 합산 동점일 때
        from competition import shootout as _so   # [2026-12-01] 승부차기 공통 시스템(킥별) — 종료 시점 그라운드 선수(나 포함)
        win_home, pso_score, _pso_res = _so.resolve_club(m["home_team_id"], m["away_team_id"], h_ovr, a_ovr,
                                                         sim=_chain, comp="cl_matches", neutral=_neutral_stage)
        pso_winner = m["home_team_id"] if win_home else m["away_team_id"]

    _chain_done = False
    if _chain is not None and not _suspended:
        # [G1] 내 기록은 체인 엔진이 실제로 기록한 사건 그대로(카드 카운터도 여기서 반영).
        from game_engine import _chain_me_result
        _cr = _chain_me_result(p, _chain, is_home, "cl_suspension")
        if _cr["appeared"]:
            _benched = False          # 벤치에서 교체로 들어갔으면 출전
            goals, assists, saves, rating = _cr["goals"], _cr["assists"], _cr["saves"], _cr["rating"]
            events, detail = _cr["events"], _cr["detail"]
            _absence_reason = _cr["red_reason"]
            _yellow_cnt = _cr["yellow"]
            _chain_done = True
        elif not _benched:
            from game_engine import _chain_note_error
            _chain_note_error(__name__, RuntimeError("선발인데 출전 기록 없음"))
    if _chain_done:
        pass
    elif _suspended or _benched:
        goals, assists, saves, rating = 0, 0, 0, 0.0
        events, detail = [], {"shots": 0, "shots_on": 0, "key_passes": 0,
                              "dribbles": 0, "blocks": 0, "pass_acc": 0.0}
        _absence_reason = "suspension" if _suspended else None
        _yellow_cnt = 0
    else:
        _opp_ovr = (ae["ovr"] if is_home else he["ovr"])
        goals, assists, saves, rating, events, detail = _player_perf(
            p, outcome, is_home, hs, as_, opp_ovr=_opp_ovr, is_big_match=True)
        _absence_reason = None
        _yellow_cnt = 0
        # [2026-07 신설 → 2026-08 확장(옐로카드)] 카드 판정.
        _dismissed, _card_reason, _yellow_ev, _yellow_cnt = _roll_card_events(p, "cl_suspension")
        if _dismissed:
            goals, assists, saves, rating, events, detail = _apply_red_card_dismissal(
                p, field="cl_suspension", reason=_card_reason)
            _absence_reason = _card_reason
        elif _yellow_ev:
            events = list(events) + _yellow_ev
    # [2026-07 신설] '소심함' 성격의 big_match_rating 연결 — 챔피언스리그는
    # 대회 자체가 빅매치 성격이라(국내컵과 달리 결승 한정이 아니라) 모든
    # 경기에 적용한다.
    if not (_suspended or _benched) and "big_match_rating" in _pe:
        rating = max(min(4.0, rating), min(10.0, round(rating + _pe["big_match_rating"], 1)))   # 이미 4.0 아래(퇴장)면 끌어올리지 않음

    # [2026-08 신설, 신민용 요청: "챔스도 라인업 평점이 떠야지"]
    # game_engine._simulate_match과 완전히 동일한 패턴 — 전술엔진이 뽑은
    # 22명 중 "나"는 애초에 없으므로(그 로스터는 ai_players뿐), 내
    # 포지션과 라벨이 같은 슬롯을 찾아 방금 계산된 내 실제 기록으로
    # 바꿔치기한다(_find_my_slot과 동일한 우선순위).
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
        p, is_home, hs, as_, goals, assists, not (_suspended or _benched),
        events, engine_plog, player_ratings)
    _side_key, _idx = None, None
    if _chain is None:   # [G1] 체인 엔진 경기는 내가 이미 선수 기록줄에 있다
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

    # [2026-07 신설] 실제 진행 날짜 저장 (커리어/은퇴창 표시용).
    from game_engine import _week_intl_cl_day
    day = _week_intl_cl_day(m["week"], p)

    conn = get_conn()
    # [2026-09 신설] 기록실이 읽는 cl_matches에도 90분 스코어를 남긴다 —
    # 여태 detail_json(경기 상세)에만 있어서 기록실에선 연장 포함 최종
    # 스코어만 보였다. 컬럼/값 정의는 database.py _ET_SCORE_COLS 참고.
    from database import ET_SCORE_SET_SQL, et_score_values
    conn.execute(f"""UPDATE cl_matches SET home_score=?, away_score=?,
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
                  my_conceded, day, _absence_reason, _yellow_cnt, _my_started_pre, m["id"]))
    conn.commit()
    conn.close()
    finalize_ties(CHAMPIONS_CFG, t)   # [2026-11-13] 2차전이면 합산·진출팀 기록

    # [세부 지표] 통산(total_*)에도 누적 → 커리어 통합 통계에 챔스 경기 반영
    update_player(
        total_shots=p.get("total_shots", 0) + detail["shots"],
        total_shots_on=p.get("total_shots_on", 0) + detail["shots_on"],
        total_key_passes=p.get("total_key_passes", 0) + detail["key_passes"],
        total_dribbles=p.get("total_dribbles", 0) + detail["dribbles"],
        total_blocks=p.get("total_blocks", 0) + detail["blocks"],
    )

    # 인기/스트레스/행복
    _update_pop(p, goals, assists, rating)
    p2 = get_player()
    # [2026-07 조정, 신민용 지적: "경기 스트레스가 고강도 훈련만큼은 돼야
    # 하지 않나"] 리그/컵과 동일 원칙으로 상향.
    # [2026-11 통일] 리그와 같은 결과 기반 공식(game_engine.match_stress_gain) — 예전 +20 고정
    from game_engine import match_stress_gain
    ns = min(100, p2["stress"] + match_stress_gain(my_result))
    nh = p2["happiness"]
    if my_result == "win":
        nh = min(100, nh + 4)
    elif my_result == "loss":
        nh = max(0, nh - 4)
    update_player(stress=ns, happiness=nh)

    # ── 로그 (리그전과 동일하게: 헤더 클릭 → 상세 창) ──
    stage_ko = stage_ko_of(CHAMPIONS_CFG, m, "")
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

    comp_name = _stage_label(f"{t['name']} {stage_ko}".strip(), _leg)
    if _leg == 2:   # [2026-11-13] 2차전 결과 줄에 합계 스코어
        pso_txt = f"합계 {_agg[0] + hs}-{_agg[1] + as_}" + (f"  {pso_txt}" if pso_txt else f"  ({rs})")
    # [2026-07 신민용 요청] 챔피언스리그는 국제대회라 팀명만으론 어느 나라
    # 소속인지 안 보여서, 팀명 옆에 (국가)를 붙인다.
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
        real_ctx={"comp": "cl", "tkey": f"cl_tournaments:{m['tournament_id']}", "home": m["home_team_id"], "away": m["away_team_id"]})
    marker = f" [match:{detail_id}:cl]" if detail_id else ""

    add_log("─" * 44, "sep")
    add_log(f"🏆 {comp_name}  {week}주차{marker}", "match")
    add_log(f"   {home_disp} {hs}-{as_} {away_disp}  {pso_txt or f'({rs})'}", "match")
    # [2026-12] 결장(벤치·정지·부상)이면 리그처럼 사유 한 줄 — 예전엔 '평점 0.0 골 0 어시 0'이 찍혔다.
    from game_engine import log_my_match_stat_line as _lmsl
    _lmsl(p, not (_suspended or _benched), _benched, rating, goals, assists, saves, absence_reason=_absence_reason)
    from game_engine import _log_highlight, _min_sortkey
    _timed = sorted([(int(e[0]), e[1]) if isinstance(e, tuple) else
                     (random.randint(1, 90), str(e)) for e in events],
                    key=lambda x: _min_sortkey(x[0]))
    hi = _log_highlight(goals, assists, _timed)
    if hi:
        add_log(f"   {hi}", "match")


# ─────────────────────────────────────────────
# 라운드 진행
# ─────────────────────────────────────────────

def get_cl_league_standings(tid):
    """[2026-08 리팩터링] competition_common.get_league_standings으로 이동
    (완전 동일 로직) — 위임만."""
    from competition.competition_common import get_league_standings
    return get_league_standings(CHAMPIONS_CFG, tid)


def _finalize_league_phase(t):
    """[2026-08 리팩터링] competition_common.finalize_league_phase로 이동
    (완전 동일 로직) — direct_cut/po_pool/playoff_week만 챔스 전용 C그룹
    함수·상수로 계산해 넘긴다. start_knockout_fn은 순환 없이 _start_knockout
    자체를 그대로 넘긴다(모듈 레벨 함수라 문제 없음)."""
    from competition.competition_common import finalize_league_phase
    cont = t["continent"]
    finalize_league_phase(CHAMPIONS_CFG, t, _cl_direct_cut(cont), _cl_playoff_pool(cont),
                           CL_PLAYOFF_WEEK, _start_knockout)


def _finalize_playoff(t):
    """[2026-08 리팩터링] competition_common.finalize_playoff로 이동
    (완전 동일 로직) — 위임만."""
    from competition.competition_common import finalize_playoff
    finalize_playoff(CHAMPIONS_CFG, t, _start_knockout)


def _start_knockout(t, qualifier_ids, direct_ids=None, winner_ids=None):
    """[2026-08 리팩터링] competition_common.start_knockout으로 이동
    (완전 동일 로직) — 위임만."""
    from competition.competition_common import start_knockout
    start_knockout(CHAMPIONS_CFG, t, qualifier_ids, CL_ROUND_WEEKS,
                   direct_ids=direct_ids, winner_ids=winner_ids)


def _advance_round(t, cur_stage, next_stage):
    """[2026-08 리팩터링] competition_common.advance_round로 이동
    (완전 동일 로직) — 위임만."""
    from competition.competition_common import advance_round
    advance_round(CHAMPIONS_CFG, t, cur_stage, next_stage, CL_ROUND_WEEKS)


def _cl_team_stage_weights(conn, tid):
    """[2026-07 신설, 설계문서 v2 6절에서 발견한 공백 메움] 국가대표 대회
    (`intl_engine._intl_country_stage_weights`)와 클럽월드컵
    (`club_world_cup_engine._cwc_team_stage_weights`)은 이미 진출 라운드
    가중치를 개인상에 반영하고 있는데, 정작 챔피언스리그(가장 자주 열리는
    대회)만 이 가중치가 빠져 있었다 — 조별(리그 스테이지) 탈락 선수와
    우승 선수가 개인 스탯만 같으면 챔스 시즌MVP를 동률로 다퉜다는 뜻이다.
    이 함수는 그 공백을 메운다. 챔스 스테이지 구성(리그 스테이지→플레이오프
    →32강(북남미만)→16강→8강→4강→결승/3·4위전)에 맞춰 조별(리그 스테이지)만
    =0.70, 플레이오프=0.75, 32강=0.80, 16강=0.85, 8강=0.90, 4강(3/4위전
    포함)=0.96, 준우승=0.99, 우승=1.00으로 둔다."""
    t = conn.execute("SELECT winner_team_id FROM cl_tournaments WHERE id=?", (tid,)).fetchone()
    winner_tid = t["winner_team_id"] if t else 0
    _ORDER = {"PO": 0, "R32": 1, "R16": 2, "QF": 3, "SF": 4}
    _TIER_W = {0: 0.75, 1: 0.80, 2: 0.85, 3: 0.90, 4: 0.96}
    furthest = {}
    runner_up_tid = None
    for m in conn.execute(
            "SELECT stage, home_team_id, away_team_id FROM cl_matches "
            "WHERE tournament_id=? AND stage!='league' AND home_score>=0", (tid,)).fetchall():
        stg = m["stage"]
        if stg == "F":
            loser = m["away_team_id"] if m["home_team_id"] == winner_tid else m["home_team_id"]
            runner_up_tid = loser
            continue
        if stg == "TP":
            for side_tid in (m["home_team_id"], m["away_team_id"]):
                furthest[side_tid] = max(furthest.get(side_tid, -1), _ORDER["SF"])
            continue
        if stg not in _ORDER:
            continue
        idx = _ORDER[stg]
        for side_tid in (m["home_team_id"], m["away_team_id"]):
            furthest[side_tid] = max(furthest.get(side_tid, -1), idx)

    def _weight(team_id):
        if team_id == winner_tid:
            return 1.00
        if team_id == runner_up_tid:
            return 0.99
        return _TIER_W.get(furthest.get(team_id, -1), 0.70)
    return _weight


def _award_cl_awards(t, my_tid, mode="finish"):
    """[2026-07 확장, 신민용 확정] 챔스 득점왕/시즌MVP/베스트11/영플레이어/
    골든글러브. 내 팀이 조기탈락해도(4강까지 못 가도) 대회 전체 기준으로
    별개 판정한다.
    [2026-07 추가 확장, 설계문서 v2 반영] 진출 라운드 가중치
    (_cl_team_stage_weights)를 드디어 적용하고, 결승·준결승 빅게임 보너스
    (가산, 상한 있음)를 추가하고, 영플레이어 나이컷을 UEFA 실제 기준
    (23세 이하)으로 올리고, 골든글러브에 세이브율·평균실점 품질 게이트를
    추가한다."""
    from game_engine import (get_player, add_log, _estimate_ai_season, _estimate_ai_clean_sheets,
                             _position_award_score, _evaluate_extra_awards,
                             _cap_additive_bonus, _gk_quality_ok,
                             ATTACK_POS, GK_POS, DF_POS, MF_POS)
    tid = t["id"]
    conn = get_conn()
    my_row = conn.execute(
        """SELECT COUNT(*) n, COALESCE(SUM(my_goals),0) g, COALESCE(SUM(my_assists),0) a,
                  COALESCE(AVG(my_rating),0) r, COALESCE(SUM(my_saves),0) sv,
                  COALESCE(SUM(my_conceded),0) gc
           FROM cl_matches WHERE tournament_id=? AND my_played=1""", (tid,)).fetchone()
    if not my_row or my_row["n"] == 0:
        conn.close()
        return
    n_games = max(1, my_row["n"])
    p = get_player()
    from game_engine import _my_award_position      # [2026-12-25] 심사 포지션 = 그 해 실제로 뛴 자리
    my_pos = _my_award_position(conn, t["year"], p.get("position", "ST")) if p else "ST"
    my_ovr = p.get("ovr", 60) if p else 60
    my_age = p.get("age", 25) if p else 25
    my_cs = conn.execute(
        """SELECT COUNT(*) c FROM cl_matches WHERE tournament_id=? AND my_played=1
           AND ((home_team_id=? AND away_score=0) OR (away_team_id=? AND home_score=0))""",
        (tid, my_tid, my_tid)).fetchone()["c"]

    pool = [{"position": my_pos, "goals": my_row["g"], "assists": my_row["a"], "rating": my_row["r"],
             "ovr": my_ovr, "cs": my_cs, "age": my_age, "is_mine": True, "team_id": my_tid}]

    entries = conn.execute(
        "SELECT team_id FROM cl_entries WHERE tournament_id=?", (tid,)).fetchall()
    # [2026-10 버그수정] LM·RM도 개인상 후보(game_engine.AWARD_MF_POS 주석 참고)
    ALL_POS = GK_POS + DF_POS + MF_POS + ATTACK_POS + ("LM", "RM")
    ph = ",".join("?" * len(ALL_POS))
    # [2026-08 최적화, 신민용 요청] 참가팀 수(최대 36개)만큼 ai_players를
    # 팀별로 개별 조회하던 N+1 쿼리를 team_id IN (...) 배치 조회 1회로
    # 합쳤다.
    # ⚠ 주의: _estimate_ai_season/_estimate_ai_clean_sheets 내부에서
    # random.uniform()으로 RNG를 소비하므로, 선수 순회 순서가 바뀌면 같은
    # seed라도 이후 뽑히는 난수값이 달라져 결과가 어긋난다. 그래서 순서를
    # 원본과 동일하게 유지하는 게 핵심이다:
    #   - 팀 순회 순서: 아래 for문에서 여전히 entries(원본 리스트) 순서
    #     그대로 순회 → 배치 쿼리의 결과 정렬과 무관하게 보존됨
    #   - 팀 내부 선수 순서: id(=rowid, INTEGER PRIMARY KEY AUTOINCREMENT)
    #     오름차순으로 명시 정렬 → 원래 "WHERE team_id=?" 단건 쿼리가
    #     ORDER BY 없이도 idx_aiplayers_team 인덱스 스캔상 rowid 오름차순으로
    #     반환되던 것과 동일한 순서를 보장(구두 스캔 순서에 암묵적으로
    #     의존하던 것을 명시적 ORDER BY로 바꿔 오히려 더 안전해짐 — 과거
    #     ORDER BY 누락으로 인한 비결정성 버그 이력과 같은 종류의 리스크를
    #     사전 차단)
    other_team_ids = [e["team_id"] for e in entries if e["team_id"] != my_tid]
    players_by_team = {}
    if other_team_ids:
        tph = ",".join("?" * len(other_team_ids))
        rows = conn.execute(
            f"""SELECT id, team_id, ovr, position, sub_role, age FROM ai_players
                WHERE team_id IN ({tph}) AND position IN ({ph})
                ORDER BY team_id, id""",
            (*other_team_ids, *ALL_POS)).fetchall()
        for r in rows:
            players_by_team.setdefault(r["team_id"], []).append(r)
    for e in entries:
        if e["team_id"] == my_tid:
            continue
        for r in players_by_team.get(e["team_id"], []):
            g, a, rt = _estimate_ai_season(r["ovr"], r["position"], 80, 80, r["sub_role"],
                                           full_season_matches=n_games)
            cs = _estimate_ai_clean_sheets(r["position"], r["ovr"], 80, 80, n_games) if r["position"] in GK_POS else 0
            pool.append({"position": r["position"], "goals": g, "assists": a, "rating": rt,
                        "ovr": r["ovr"], "cs": cs, "age": r["age"] or 25, "is_mine": False,
                        "team_id": e["team_id"], "pid": r["id"]})
    # [2026-10 신설, 신민용 확정] 대회상도 실측 기록으로 — 상대 팀 후보는 나와 붙은 경기만 실측으로 합치고,
    # 우리 팀 AI 선수(예전엔 후보에서 빠져 있었다)는 실측 기록으로 후보에 넣는다(real_stats.apply_to_award_pool).
    # 추정치 난수 소비 순서는 위 루프 그대로다.
    try:
        from match_sim import real_stats as _rs
        pool = _rs.apply_to_award_pool(conn, pool, "cl", f"cl_tournaments:{tid}", "cl_matches", tid, my_tid,
                                       GK_POS, ALL_POS)
    except Exception as _rse:
        print("real_stats 대회상 합산 오류(추정치 유지):", _rse)

    _stage_w = _cl_team_stage_weights(conn, tid)
    my_base_score = _position_award_score(my_pos, my_row["g"], my_row["a"], my_row["r"], my_ovr, my_cs)
    my_score = my_base_score * _stage_w(my_tid)

    # [2026-07 신설] 빅게임 보너스 — 결승/준결승/3·4위전 경기의 "실제" 기록만
    # 따로 골라 계산한 값을 가산한다(고정 숫자 아님). 우승하지 못해도 그
    # 무대에서 결정적으로 잘한 선수는 여전히 후보가 될 수 있게 하되, 상한
    # (기준 점수의 10%)을 넘지 못하므로 이 보너스 하나로 MVP가 뒤집히진 않는다.
    # AI 후보는 스테이지별 개인 기록을 추정하지 않으므로(추정치는 대회 전체
    # 뭉뚱그린 값) 이 보너스는 실제 경기별 기록이 있는 내 선수에게만 계산되고,
    # AI 쪽엔 계산 자체가 불가능하다는 점을 감안해 상한을 두었다.
    _bg = conn.execute(
        """SELECT COUNT(*) n, COALESCE(AVG(my_rating),0) r, COALESCE(SUM(my_goals),0) g,
                  COALESCE(SUM(my_assists),0) a
           FROM cl_matches WHERE tournament_id=? AND my_played=1 AND stage IN ('SF','F','TP')""",
        (tid,)).fetchone()
    if _bg and _bg["n"] > 0:
        _raw_bonus = (_bg["r"] - 6.0) * 1.2 + (_bg["g"] + _bg["a"]) * 0.8
        my_score += _cap_additive_bonus(_raw_bonus, my_base_score, cap_ratio=0.10)

    others = [x for x in pool if not x["is_mine"]]
    best_ai_scorer_g = max((x["goals"] for x in others), default=-1)
    best_ai_mvp_score = max((_position_award_score(x["position"], x["goals"], x["assists"],
                                                    x["rating"], x["ovr"], x["cs"]) * _stage_w(x["team_id"])
                             for x in others), default=-1)
    year = t["year"]
    awards = []
    if my_row["g"] > 0 and my_row["g"] >= best_ai_scorer_g:
        awards.append(("챔피언스리그 득점왕", f"{my_row['g']}골"))
    if my_score >= best_ai_mvp_score:
        awards.append(("챔피언스리그 시즌MVP", f"{year} {t['name']} MVP"))
    # [2026-10 신민용 확정: "내 선수 수상 판정을 명단 기준으로 통일"] 내 챔스 베스트 11은 대회 종료
    # 때 정하지 않는다 — 시즌 종료 때 세계기록실 명단(game_engine._compute_club_comp_individual_awards)에
    # 내가 들었으면 같은 이름("챔피언스리그 베스트11")으로 경력에 넣는다. mode="best11_only"는 시즌
    # 중 은퇴처럼 명단이 끝내 안 만들어지는 경우에만 쓰는 예전 판정(game_engine.
    # _settle_my_cl_best11_early) — 그때는 베스트11만 넣고 나머지 상은 이미 들어가 있으므로 건너뛴다.
    for label in _evaluate_extra_awards(pool, my_pos, my_age, weight_fn=lambda x: _stage_w(x["team_id"]),
                                         young_age_cutoff=23, include_best11=(mode == "best11_only")):
        awards.append((f"챔피언스리그 {label}", f"{year} {t['name']} {label}"))
    if (my_pos in GK_POS and my_cs >= 2
            and _gk_quality_ok(my_row["sv"], my_row["gc"], n_games, n_games, min_play_ratio=0.0)):
        gk_group = [x for x in pool if x["position"] in GK_POS]
        best_gk = max(gk_group, key=lambda x: x["cs"]) if gk_group else None
        if best_gk and best_gk["is_mine"]:
            awards.append(("챔피언스리그 골든글러브", f"{my_cs} 클린시트"))

    # [2026-11 신민용 확정: "내 선수 경력 수상을 세계 기록실 명단과 통일"] 시즌MVP·영플레이어·득점왕·골든글러브도
    # 베스트 11처럼
    # 시즌 종료 때 세계기록실 명단으로 정한다(game_engine._compute_club_comp_individual_awards →
    # _my_club_list_awards) — 대회 종료 판정("finish")에서는 빼고, 명단이 끝내 안 만들어지는 시즌 중
    # 은퇴(mode="best11_only", game_engine._settle_my_cl_best11_early)에서만 예전 판정으로 넣는다.
    # (득점왕·골든글러브는 위 판정이 AI 득점·무실점을 추정치로 비교해 명단(실제 기록)과 어긋났다.)
    _list_kinds = ("챔피언스리그 베스트11", "챔피언스리그 시즌MVP", "챔피언스리그 영플레이어",
                   "챔피언스리그 득점왕", "챔피언스리그 골든글러브")
    if mode == "best11_only":
        # [2026-11-29 신민용 확정] 골든글러브는 은퇴 시점에도 명단과 같은 v3.2로 정한다(game_engine.
        # _settle_my_club_cup_early) — 예전 판정(클린시트 최다)으로는 주지 않는다.
        awards = [a for a in awards if a[0] in _list_kinds and a[0] != "챔피언스리그 골든글러브"
                  and not conn.execute("SELECT 1 FROM awards WHERE year=? AND award_type=? AND league_name=? "
                                       "AND is_mine=1", (year, a[0], t["name"])).fetchone()]
    else:
        awards = [a for a in awards if a[0] not in _list_kinds]
    for atype, detail in awards:
        add_log(f"🏅 {atype} 수상! ({detail})", "event")
        conn.execute(
            "INSERT INTO awards(year,award_type,league_name,detail,is_mine) VALUES(?,?,?,?,1)",
            (year, atype, t["name"], detail))
    if awards:
        conn.commit()
    conn.close()


def _finish_tournament(t):
    """[2026-08 리팩터링] competition_common.finish_tournament으로 이동
    (완전 동일 로직) — 시상 함수(_award_cl_awards)만 그대로 넘겨서 이전과
    동일하게 결승 종료 시 호출되게 한다."""
    from competition.competition_common import finish_tournament
    finish_tournament(CHAMPIONS_CFG, t, award_fn=_award_cl_awards)


# ─────────────────────────────────────────────
# 내 결과 확정 + 보상
# ─────────────────────────────────────────────

def _record_my_exit(t, result):
    """[2026-08 리팩터링] competition_common.record_my_exit으로 이동
    (완전 동일 로직) — 위임만."""
    from competition.competition_common import record_my_exit
    record_my_exit(CHAMPIONS_CFG, t, result)


def _save_trophy(year, team_name, competition, result):
    """[2026-08 리팩터링] competition_common.save_trophy로 이동
    (완전 동일 로직) — 위임만."""
    from competition.competition_common import save_trophy
    save_trophy(CHAMPIONS_CFG, year, team_name, competition, result)


# ─────────────────────────────────────────────
# 챔스 이력 조회 (커리어창 / 은퇴창 공용)
# ─────────────────────────────────────────────

def get_my_cl_all_groups(year):
    """[2026-07 폐기 예정] 스위스 방식 개편으로 '조'가 없어졌다. 예전
    UI(ui/schedule_window.py의 조별리그 표시)와의 하위 호환을 위해 함수
    자체는 남겨두되 항상 None을 반환한다 — 호출부는 get_my_cl_league_standings로
    교체됐다."""
    return None


def get_my_cl_group_info(year):
    """[2026-07 폐기 예정] 위와 동일한 이유로 항상 None. ui/center_panel.py의
    '경기 없는 주차에도 조별리그 context 유지' 분기가 이 함수를 호출하는데,
    None을 반환하면 그 분기는 조용히 건너뛴다(에러 없음) — 리그 스테이지는
    매 주차 실제 경기가 있어서 애초에 그 분기가 필요한 상황 자체가 크게
    줄었다."""
    return None


def get_my_cl_league_standings(year):
    """[UI용/2026-07 신설] 내 대륙 챔스의 리그 스테이지 전체 순위표.
    반환: {"standings": [...], "my_team_id": tid, "direct_cut": N, "playoff_cut": N}
    또는 None (대회가 없거나 아직 리그 스테이지 매치가 없을 때)."""
    from game_engine import get_player
    p = get_player()
    if not p or not p.get("current_team_id"):
        return None
    my_tid = p["current_team_id"]
    t = _my_cl_tournament(p, year)
    if not t:
        return None
    from competition.competition_common import is_group_tournament, my_group_view
    if is_group_tournament(CHAMPIONS_CFG, t):   # [2026-12-21] 2024년까지 유럽 조별리그 — 내 조 4팀만
        return my_group_view(CHAMPIONS_CFG, t, my_tid)
    rows = get_cl_league_standings(t["id"])
    if not rows:
        return None
    cont = t["continent"]
    return {
        "standings": rows, "my_team_id": my_tid,
        "direct_cut": _cl_direct_cut(cont),
        "playoff_cut": _cl_direct_cut(cont) + _cl_playoff_pool(cont),
    }


def get_my_champions_matches(year):
    """[일정 탭용] 내 팀이 출전한 그 해 챔스의 전체 대진 목록.

    schedule_window의 챔피언스리그 탭이 기대하는 형식으로 반환:
      home_id, away_id, home_name, away_name, home_league, away_league,
      home_score, away_score, pso_winner, pso_score, stage(한글), week
    내 팀이 그 대회에 없으면 빈 리스트.
    """
    from game_engine import get_player
    p = get_player()
    if not p or not p.get("current_team_id"):
        return []
    t = _my_cl_tournament(p, year)
    if not t or not t.get("my_in"):
        return []
    # 출전 자격: 등록 당시 팀과 현재 팀이 같을 때만 '내 대회'로 본다.
    #   시즌 중 이적해 들어온 팀의 챔스는 일정에 띄우지 않는다.
    reg_tid = t.get("my_team_id", 0)
    if not reg_tid or reg_tid != p.get("current_team_id", 0):
        return []

    conn = get_conn()
    entries = {r["team_id"]: dict(r) for r in conn.execute(
        "SELECT team_id, team_name, flag, country FROM cl_entries WHERE tournament_id=?",
        (t["id"],)).fetchall()}
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM cl_matches WHERE tournament_id=? ORDER BY week, slot",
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
            "stage": stage_ko_of(CHAMPIONS_CFG, m, m["stage"]), "week": m["week"],
            "stage_raw": m["stage"], "grp": m["grp"] if "grp" in m.keys() else "",
            # [2026-11-13] 홈·원정 2경기 — 대진표는 (stage_raw, slot)으로 1·2차전을 한 칸으로 묶는다.
            "leg": _leg_of(m), "slot": m["slot"],
            "stage_label": _stage_label(stage_ko_of(CHAMPIONS_CFG, m, m["stage"]), _leg_of(m)),
        })
    return out


def get_my_cl_matches():
    """내가 실제 출전한 챔스 경기 목록 (시간순).
    [2026-07 수정, 신민용 요청] 결장(부상/출전정지) 경기도 포함 —
    "(부상)"/"(출전정지)" 표시를 위해 my_absence_reason을 함께 싣는다."""
    conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        """SELECT m.*, t.year AS t_year, t.name AS comp, t.my_team_id AS t_my_tid
           FROM cl_matches m
           JOIN cl_tournaments t ON m.tournament_id = t.id
           -- [2026-07 재수정, 신민용 지적: "다친 게 아니라 그냥
           -- 벤치라 안 뛴 경기도 있는데 그건 빠진다"] my_played=1
           -- 이거나 absence_reason이 있는 것만 걸렀더니, "건강한데
           -- 로테이션으로 그냥 안 뛴" 경기(my_played=0이면서
           -- absence_reason도 NULL)가 통째로 빠졌다 — 그 팀 소속으로
           -- 치러진 경기는 전부 보여주고(결과가 난 것만), 뛰었는지
           -- 안 뛰었는지는 화면에서 my_played/absence_reason으로
           -- 구분한다.
           WHERE m.is_my = 1 AND m.home_score >= 0
           ORDER BY t.year, m.week""").fetchall()]
    # [2026-08 성능 수정, 신민용 리포트: "재능 좋은 선수로 오래 뛰면
    # 은퇴/커리어창이 심하게 렉걸린다"] 예전엔 cl_entries(세계 전체 챔스
    # 참가팀 이력) 전체를 매번 통째로 로드했다 — 내 경기가 걸쳐있는
    # tournament_id만 걸러서 필요한 만큼만 가져온다.
    _tids = {r["tournament_id"] for r in rows}
    names = {}
    if _tids:
        _ph = ",".join("?" * len(_tids))
        names = {(r["tournament_id"], r["team_id"]): (r["team_name"], r["flag"], r["country"])
                 for r in conn.execute(
                     f"SELECT tournament_id, team_id, team_name, flag, country "
                     f"FROM cl_entries WHERE tournament_id IN ({_ph})",
                     tuple(_tids)).fetchall()}
    conn.close()

    out = []

    for m in rows:
        # [2026-07 버그수정, 신민용 리포트: "옛날 경기의 상대가 그때 내 팀
        # 이름으로 뜬다(자기자신과 붙은 것처럼 보임)"] 예전엔 "현재" 소속팀
        # (p.get("current_team_id"))으로 그 경기 당시 내가 홈/원정 중 어느
        # 쪽이었는지를 판정했다 — 그 이후 이적을 한 번이라도 하면 현재 팀ID가
        # 그 경기의 홈/원정 둘 중 어느 쪽과도 안 맞아떨어지게 되고, 그러면
        # is_home이 무조건 False로 잡혀서 "그 경기 당시 내 팀"이 오히려
        # 상대팀으로 표시되고(홈이었던 경우), 스코어/승패까지 뒤집혀
        # 나왔다. cl_tournaments.my_team_id는 그 대회가 시작될 때 이미
        # "그 시점 내 팀"으로 고정 저장돼 있으므로, 그걸 그대로 쓴다 —
        # 이적을 몇 번을 하든 과거 기록은 항상 그 당시 팀 기준으로 정확하다.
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
        # [2026-07 신민용 요청] 챔스는 국제대회라 팀명만으론 어느 나라 팀인지
        # 안 보여서, 상대 팀명 옆에 (국가)를 붙인다.
        if opp_country:
            opp_name = f"{opp_name}({opp_country})"

        from constants import day_to_iso_date_str, week_to_iso_date_str
        date_str = (day_to_iso_date_str(m["t_year"], m["day"]) if m.get("day")
                    else week_to_iso_date_str(m["t_year"], m["week"]))

        out.append({
            "year": m["t_year"], "week": m["week"], "date": date_str,
            "position": m["my_position"], "team": my_name, "team_flag": my_flag,
            "comp": m["comp"],
            # [2026-11-13] 커리어 경기 목록: "16강 1차전"/"16강 2차전"(예전 단판 기록은 그대로 "16강")
            "stage": _stage_label(stage_ko_of(CHAMPIONS_CFG, m, m["stage"]), _leg_of(m)),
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

def get_my_pending_cl_stage(week, day=None, p=None, st=None):
    """[2026-11-30 버그수정] 다음 라운드 1차전이 아직 안 만들어졌을 때 "(미정)" 표시 — competition_common.get_my_pending_ko_match."""
    from competition.competition_common import get_my_pending_ko_match
    return get_my_pending_ko_match(CHAMPIONS_CFG, week, day=day, p=p, st=st)