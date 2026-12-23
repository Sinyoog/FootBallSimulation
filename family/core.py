# -*- coding: utf-8 -*-
"""[2026-12-19 신설, 신민용 확정 — 가문(자녀) 시스템 1단계] family/core.py (가족 관련 파일은 전부 family/ 폴더)
플레이어의 자녀·후손이 결혼하고 아이를 낳으며 여러 세대로 이어지는 가문 기록.

1단계 범위: 데이터 표(database.init_db) · 후손 결혼/임신/출산 판정 · 선수 재능·지휘 재능 상속 · 국적·배우자 생성.
  (플레이어 결혼·출산 시도 버튼·출산 페널티 = 2단계, 16세 선수 진입·U-15 = 3단계, 진로 = 5단계, 여자 이름 = 6단계)

원칙
  - 가문 구성원에게서 이어지는 자녀만 가문에 등록한다. 배우자는 가문 밖 사람(행을 만들지 않음) — 자녀의 다른
    부모로서 재능·국적 상속에만 참여한다.
  - 모든 판정은 전용 난수(가문 키 + 가족 ID + 연도 + 용도)를 쓴다. AI 세계 난수(random 전역)를 쓰지 않고,
    AI 표(ai_players 등)를 건드리지 않는다 → 출생~16세 진입 전까지 AI 세계 결과는 원본과 같다.
  - 같은 판정을 다시 실행해도(재실행·불러오기) 결과가 같고, 같은 아이가 두 번 생기지 않는다
    (판정: last_tick_year, 출생: UNIQUE(born_preg_id, born_order) + 임신 delivered 표시를 한 트랜잭션에서).

시간표(후손): 매년 1주차 = 결혼·임신 판정, 성공하면 그해 41주차 출산, 출산 다음 해 판정 건너뜀, 그다음 해 재개.
  _advance_week가 4주씩 건너뛰어 1주차·41주차를 정확히 안 밟아도, 연도 판정은 "그해 아직 안 했으면",
  출산은 "예정 (연도, 주)가 지났으면" 처리해서 늦게라도 정확히 한 번 일어난다(예정 주차는 항상 명목값 41).
"""
import math
import random
import zlib
from statistics import NormalDist

# ── 확정 수치 ───────────────────────────────────────────────────────────────────────────────────────────
# [2026-12-20 신민용 요청: 자녀 최대 4명 → 5명] 예전 4명 10%를 4명 6% · 5명 4%로 나눔(평균 1.85 → 1.89명 — 인구 증가 거의 그대로)
TARGET_DIST = (0.15, 0.25, 0.30, 0.20, 0.06, 0.04)   # 목표 자녀 수 0~5명(후손, 태어날 때 1회)  [2026-12-19: 20/30/30/13/7 → 15/25/30/20/10]
NEVER_MARRY_SHARE_OF_ZERO = 0.60                  # 목표 0명 중 평생 미혼 60% / 결혼했지만 자녀 없음 40%
# [2026-12-20 신민용 요청 — 축구선수 결혼 나이 기준] 초혼 평균 약 26.8세, 24~29세 65%(25~28세 집중), 21~23세 낮은 확률,
#   30~34세도 자연스럽게, 35세 이상은 낮게. (예전: 20~24 15 · 25~29 40 · 30~34 30 · 35~39 12 · 40~45 3 — 평균 약 30세)
#   결혼 시기는 OVR·명성과 무관하게 태어날 때 한 번 독립적으로 뽑는다(draw_life_plan).
MARRY_AGE_BANDS = ((18, 20, 0.02), (21, 23, 0.14), (24, 26, 0.34), (27, 29, 0.31), (30, 32, 0.12),
                   (33, 35, 0.05), (36, 40, 0.02))
MARRY_AGE_VERSION = 2                             # 기존 세이브의 미혼 후손 결혼 예정 나이를 새 분포로 한 번 다시 뽑는 표시
PREG_PROB = ((19, 0.0), (34, 0.85), (39, 0.75), (42, 0.45), (45, 0.15), (49, 0.03))   # 임신하는 사람 나이 상한별
PREG_LAST_AGE = 49                                # 이 나이를 넘으면 새 임신 판정 없음
TWIN_P = 0.01
SON_P = 0.90                                      # 아들:딸 90:10 (모든 세대)  [2026-12-20 신민용 요청: 70:30 → 90:10]
MAX_CHILDREN = 5                                  # [2026-12-20 신민용 요청: 4 → 5] 플레이어 자녀 상한(후손은 목표 자녀 수)
                                                  # [2026-12-22 신민용 요청] 쌍둥이는 1명으로 센다(remaining_slots)
JUDGE_WEEK = 1                                    # 연간 판정 주차(플레이어·후손 공통)
BIRTH_WEEK = 41                                   # 1주차 판정 + 40주
# [2026-12-19 확정] 재능은 가문 쪽 부모 한 명만 본다(배우자 재능 없음). [2026-12-23] 단 그 부모가 자기 부모보다 재능이 낮으면
#   둘의 평균(inherit_z — 손자부터).
# 선수 재능: 자녀 z = 0.4 × 가문 쪽 부모 z + √0.84 × N(0,1) → 부모와 상관 0.4, 분산 1
#   (예전 식 0.8 × (부모 z 합)/2 + √0.68 × N에서 배우자 z가 N(0,1)이었던 것과 분포가 같다)
# [2026-12-21 신민용 확정] 0.4 → 0.6 — 명문 가문의 재능이 손주 대까지 남게(재능 95 부모·자녀 5명이면 높은 순 중앙값
#   96·93·88·81·73, 손주 중앙값 73). 잡음도 같이 줄어 분산은 1 그대로 — 세계 전체 재능 분포는 안 바뀐다.
FOOT_B = 0.6
FOOT_NOISE = math.sqrt(1.0 - FOOT_B * FOOT_B)
# 지휘 재능: [2026-12-21 신민용 확정] 예전 "(0.1/√2) × 가문 쪽 부모 축구 z"(부모 재능 0.07만 반영 — 재능 높은 집안 자녀도
#   지휘 재능은 평범)에서 "0.4 × 자기 타고난 축구 z + √0.84 × N(0,1)"로. 현재 OVR이 아니라 출생 때 정해진 자기 축구 재능 —
#   선수로 덜 컸어도 지도자 가능성은 남고, 딸도 같은 규칙. 부모 축구 재능은 자기 축구 재능을 거쳐 0.6 × 0.4 = 0.24만큼 닿는다.
#   분산 1 그대로라 축구 재능이 평범한 사람의 지휘 재능 분포는 예전과 같다. 이미 태어난 가족·가문 밖 AI 감독은 그대로.
COACH_R = 0.4
COACH_NOISE = math.sqrt(1.0 - COACH_R * COACH_R)
# 배우자 국적: 같은 국적 75% / 사는 나라 20%(해외일 때만 — 아니면 같은 국적에 합침) / 같은 대륙 다른 나라 5%
# [2026-12-19 변경] 배우자 국적은 사는 나라 중심 — 해외 거주(사는 나라가 내 국적 아님): 사는 나라 60 · 내 국적 35 ·
# 사는 나라와 같은 대륙 다른 나라 5 / 국적 나라 거주: 그 나라 95 · 같은 대륙 다른 나라 5 (예전 같은 국적 75 · 사는 나라 20 · 대륙 5)
SPOUSE_NAT_ABROAD_RES = 0.60          # (2026-12-20부터 안 씀 — 아래 SPOUSE_NAT_MIX_*로 교체, 옛 테스트·기록용으로만 남김)
SPOUSE_NAT_ABROAD_OWN = 0.35
SPOUSE_NAT_HOME = 0.95
# [2026-12-20 신민용 확정 (다) — 후손 배우자 국적 다양화] 칸별 비율(합 1). 칸이 비면(다른 보유 국적 없음·예전 리그 나라
#   없음·후보 나라 없음) 그 몫은 기본 칸(해외 거주 = 사는 나라, 국적 나라 거주 = 그 나라)으로 간다.
#   other = 다른 보유 국적(어머니·아버지 쪽 — 내 국적·사는 나라 말고), past = 예전에 뛰었던(일했던) 리그 나라
#   (선수 이적 기록·감독·수석·유스 감독 소속 나라 — 지금 사는 나라·내 국적 말고), cont = 같은 대륙 다른 나라
#   (같은 지역 ×3 · 큰 나라 가중), far = 먼 나라(기준 나라 대륙이 아닌 곳 전부 — _far_pool. [2026-12-23] 예전엔 유럽·북미·남미만).
SPOUSE_NAT_MIX_ABROAD = (("res", 0.45), ("own", 0.25), ("other", 0.10), ("past", 0.08), ("cont", 0.08), ("far", 0.04))
SPOUSE_NAT_MIX_HOME = (("res", 0.75), ("other", 0.08), ("past", 0.07), ("cont", 0.07), ("far", 0.03))
# [2026-12-19 신설] 사는 나라(따로 저장) — 은퇴·무소속이 될 때 그 나라에 남을 확률, 일반인·관계자가 결혼할 때 배우자 나라로 옮길 확률
SETTLE_STAY_SPOUSE_P = 0.80     # 배우자가 그 나라 사람
SETTLE_STAY_P = 0.40            # 그 밖
MARRY_MOVE_P = 0.30
SPOUSE_MIN_AGE = 18                               # 배우자가 결혼할 때 18세 미만이 되지 않게 [2026-12-20: 20 → 18 — 18~20세 결혼 허용]
# [2026-12-20 신민용 요청 — 게임용 추천 분포] 배우자 나이 차이 = 배우자 출생 연도 − 구성원 출생 연도(+면 배우자가 연하).
#   (확률, 최소, 최대): 5살 이상 연상 5 · 2~4살 연상 10 · 1살 연상 10 · 동갑 15 · 1~2살 연하 25 · 3~4살 연하 20 ·
#   5~7살 연하 10 · 8살 이상 연하 5 → 배우자가 평균 약 1.4살 어림(동갑~4살 연하 60%, 연상 25%).
#   표는 축구선수(아들·플레이어) 기준이라 딸은 부호를 뒤집는다(남편이 동갑~4살 연상 중심).
#   (예전: 차이 0~3 60 · 4~7 28 · 8~12 10 · 13~20 2, 남자 연상 60%)
SPOUSE_AGE_DIFF_BANDS = ((0.05, -10, -5), (0.10, -4, -2), (0.10, -1, -1), (0.15, 0, 0),
                         (0.25, 1, 2), (0.20, 3, 4), (0.10, 5, 7), (0.05, 8, 12))
SPOUSE_CAND_MIN, SPOUSE_CAND_MAX = 3, 5           # 플레이어 결혼 후보 수(2026-12-20부터 자리 순서로 정해짐 — spouse_candidate_nats)

# 고정 분위표 — AI 16~20세 잠재력(99 상한) 누적 분포, 2000년 새 세계(11.2만 명)에서 한 번 뽑아 고정.
# POT_CDF[v-1] = P(잠재력 ≤ v). 매번 DB를 훑지 않고, 결과가 세이브와 무관하게 재현된다.
POT_CDF = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 9e-06, 0.000473, 0.003838,
           0.005454, 0.007391, 0.010015, 0.016433, 0.027992, 0.040408, 0.052405, 0.063982, 0.076104, 0.08628,
           0.096857, 0.111362, 0.218761, 0.238122, 0.254947, 0.272184, 0.288215, 0.30247, 0.317296, 0.334889,
           0.356384, 0.382278, 0.405897, 0.426837, 0.445698, 0.466353, 0.483322, 0.50029, 0.51733, 0.535057,
           0.552508, 0.569423, 0.584383, 0.601441, 0.619373, 0.638404, 0.657059, 0.680035, 0.701538, 0.720881,
           0.738358, 0.755621, 0.77009, 0.782632, 0.794664, 0.807803, 0.822031, 0.835206, 0.848033, 0.862029,
           0.876338, 0.889022, 0.900706, 0.910659, 0.920111, 0.929457, 0.936544, 0.943221, 0.949889, 0.955378,
           0.961109, 0.966358, 0.971365, 0.975462, 0.978577, 0.981425, 0.983549, 0.986031, 0.98845, 0.990538,
           0.992109, 0.993609, 0.994725, 0.995698, 0.99684, 0.997313, 0.998081, 0.998893, 0.999491, 0.999732,
           0.99992, 1.0)

_ND = NormalDist()
_U_EPS = 1e-5


# ── 스키마 ──────────────────────────────────────────────────────────────────────────────────────────────
def create_tables(c):
    """database.init_db가 부른다(본 DB). 가족 표 4개 — 구성원(사람 1명 = 1행, 배우자는 행 없음)·임신·사건·키."""
    c.execute("""CREATE TABLE IF NOT EXISTS family_members(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lineage_parent_id INTEGER, generation INTEGER DEFAULT 0, is_player INTEGER DEFAULT 0, twin_of INTEGER,
        sex TEXT, birth_year INTEGER, birth_week INTEGER, given_name TEXT, surname TEXT,
        nat1 TEXT, nat2 TEXT, rep_nat TEXT,
        football_z REAL, coach_z REAL, potential INTEGER,
        ai_player_id INTEGER, manager_id INTEGER, career_status TEXT, job_label TEXT,
        u15_team_id INTEGER, u15_year INTEGER,
        target_children INTEGER, marry_type TEXT, plan_marry_age INTEGER, married_year INTEGER,
        spouse_given TEXT, spouse_surname TEXT, spouse_nat TEXT, spouse_birth_year INTEGER, spouse_z REAL,
        stop_births INTEGER DEFAULT 0, last_attempt_year INTEGER, skip_judge_year INTEGER,
        births_closed INTEGER DEFAULT 0, last_tick_year INTEGER,
        born_preg_id INTEGER, born_order INTEGER,
        initial_talent_cap INTEGER, birth_penalty_total INTEGER DEFAULT 0, created_year INTEGER,
        UNIQUE(born_preg_id, born_order))""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_family_members_parent ON family_members(lineage_parent_id)")
    c.execute("""CREATE TABLE IF NOT EXISTS family_pregnancies(
        id INTEGER PRIMARY KEY AUTOINCREMENT, member_id INTEGER, conceived_year INTEGER, count INTEGER,
        due_year INTEGER, due_week INTEGER, delivered INTEGER DEFAULT 0, penalty_applied INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS family_events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, year INTEGER, week INTEGER, member_id INTEGER,
        kind TEXT, detail TEXT DEFAULT '')""")
    c.execute("CREATE TABLE IF NOT EXISTS family_meta(k TEXT PRIMARY KEY, v INTEGER)")
    # [2026-12-20] 가문 지도자 몫 3년 묶음 누적 — 오프시즌·나라별 비선출 신규 자리 수와 가문이 받은 수
    c.execute("""CREATE TABLE IF NOT EXISTS family_coach_quota(year INTEGER, nat TEXT, seats INTEGER, taken INTEGER,
                 PRIMARY KEY(year, nat))""")
    # [5단계] 사용자 지정 이름(선수·감독으로 연결되기 전 가족 — 연결되면 기존 이름 표가 원본)
    cols = {r[1] for r in c.execute("PRAGMA table_info(family_members)").fetchall()}
    if "custom_name" not in cols:
        c.execute("ALTER TABLE family_members ADD COLUMN custom_name TEXT")
    # [2026-12-20] 플레이어 축구 DNA 기준(보정 후 한계, dna_cap) — 새 게임 때 처음 재능·포지션으로 한 번 정해 고정.
    #   출산 페널티·노화로 재능이 내려가도 그대로. 기존 세이브는 비어 있다가 sync_root_z가 한 번 채운다.
    if "initial_dna_cap" not in cols:
        c.execute("ALTER TABLE family_members ADD COLUMN initial_dna_cap INTEGER")
    # [2026-12-19] 사는 나라(따로 저장) — res_src: club(활동 중 소속팀 나라) / settled(은퇴·무소속 뒤 정착) /
    #   fixed(22세 진로 때 부모 나라로 고정) / moved(결혼하며 배우자 나라로 옮김). 비어 있으면 부모를 따라간다.
    for col in ("res_country TEXT", "res_src TEXT"):
        if col.split()[0] not in cols:
            c.execute(f"ALTER TABLE family_members ADD COLUMN {col}")
    # [2026-12-20] 대표 국적을 사용자가 직접 골랐는가(국가대표 국적 추첨 +5는 이때만). 기존 세이브: 선수·감독이 되기 전
    #   후손의 대표 국적은 가족 창에서 직접 고른 것뿐이었으므로 그 사람들만 1로 채운다.
    if "rep_nat_user" not in cols:
        c.execute("ALTER TABLE family_members ADD COLUMN rep_nat_user INTEGER DEFAULT 0")
        c.execute("""UPDATE family_members SET rep_nat_user=1 WHERE is_player=0 AND COALESCE(rep_nat,'')!=''
                     AND ai_player_id IS NULL AND manager_id IS NULL
                     AND COALESCE(career_status,'child') IN ('child','entry_wait','not_entered')""")


# ── 순수 계산 ───────────────────────────────────────────────────────────────────────────────────────────
def _table_z(v):
    """분위표 중간 순위의 z(1~99)."""
    lo = POT_CDF[v - 2] if v >= 2 else 0.0
    u = (lo + POT_CDF[v - 1]) / 2.0
    return _ND.inv_cdf(min(1 - _U_EPS, max(_U_EPS, u)))


# [2026-12-19 확정 — C안·D안] 재능 꼬리: 94 이하는 분위표 그대로(표본 충분), 95 이상은 94에서 끊김 없이 이어지는
# 직선으로 99를 설계 기준점 z 3.82(자녀 90+ 14.7%·95+ 6.85%)에 맞춘다 — 꼭대기 몇 명의 표본 숫자에 기대지 않는다.
# 100~105(플레이어 '신' 등급 전용 눈금)는 같은 기울기의 절반으로 계속 올린다(105 → z 4.41, 자녀 90+ 21.4%).
# [2026-12-20 확정, 신민용] DNA 기준이 '보정 후 한계'(dna_cap — 처음 재능 + 포지션 보정)로 바뀌어 105를 넘을 수 있다.
#   105에서 자르면 신 등급끼리 DNA 차이가 사라지므로, 같은 절반 기울기를 117(105 + 주특기 12, 스탯 한계가 가질 수 있는
#   가장 큰 보정)까지 그대로 잇는다(111 → z 5.0). 1~105 눈금은 그대로다.
TAIL_FROM = 94
Z99_ANCHOR = 3.82
TAIL_ABOVE99_RATIO = 0.5
CAP_MAX = 117
_Z_TAIL_BASE = _table_z(TAIL_FROM)
TAIL_SLOPE = (Z99_ANCHOR - _Z_TAIL_BASE) / (99 - TAIL_FROM)


def talent_cap_to_z(cap):
    """재능 눈금(1~117) → 재능 z. 94 이하 = AI 잠재력 분위표의 중간 순위, 95~99 = 94에서 이어지는 직선(99 = 3.82),
    100~117 = 그 기울기의 절반(105 = 4.41, 111 = 5.0, 117 = 5.6). 값이 오를수록 z가 늘 커진다. 플레이어 뿌리는
    처음 talent_cap이 아니라 dna_cap(보정 후 한계)을 넣는다."""
    v = max(1, min(CAP_MAX, int(cap or 1)))
    if v <= TAIL_FROM:
        return _table_z(v)
    if v <= 99:
        return _Z_TAIL_BASE + TAIL_SLOPE * (v - TAIL_FROM)
    return Z99_ANCHOR + TAIL_SLOPE * TAIL_ABOVE99_RATIO * (v - 99)


def dna_cap(position, talent_cap):
    """[2026-12-20 확정, 신민용 — (나-1)안] 자녀에게 물려주는 축구 DNA 기준 = 플레이어의 '보정 후 한계'.
    스탯마다 다른 돌파 한계(game_engine.stat_break_cap: 주특기 재능+12 / 평범 +2 / 약점 −6)를 포지션 OVR 가중치로
    평균한 값 — 모든 스탯이 한계까지 올랐을 때의 OVR과 같은 뜻이다. 체형은 사용자가 고르지 않는 추첨이라 그 운은
    빼고, 그 포지션의 체형 등장 확률(BODY_TYPE_WEIGHTS_BY_POS)로 체형별 값을 가중 평균한다(체형별 반올림 없이
    한 번만 반올림). 포지션 차이(재능 약 3, CF 가장 낮고 GK 가장 높음)는 남는다. 대략 처음 재능 + 4~7.
    포지션을 모르면 calc_ovr처럼 CM으로 본다. 난수 없음."""
    from database import WEIGHTS
    from constants import BODY_TYPE_NAMES, BODY_TYPE_WEIGHTS_BY_POS
    from game_engine import stat_break_cap
    pos = position if position in WEIGHTS else "CM"
    w = WEIGHTS[pos]
    wsum = float(sum(w.values()))
    bw = BODY_TYPE_WEIGHTS_BY_POS.get(pos, [25] * len(BODY_TYPE_NAMES))
    bsum = float(sum(bw))
    tc = int(talent_cap or 1)
    total = 0.0
    for body, pb in zip(BODY_TYPE_NAMES, bw):
        lim = sum(stat_break_cap(pos, body, st, tc) * wt for st, wt in w.items()) / wsum
        total += lim * pb / bsum
    return int(round(total))


def _player_position(conn):
    """플레이어(my_player)의 포지션 — 표나 칸이 없으면(테스트 DB 등) None."""
    try:
        p = _row(conn, "SELECT * FROM my_player WHERE id=1")
    except Exception:
        return None
    if not p:
        return None
    p = dict(p) if not isinstance(p, dict) else p
    return p.get("position")


def z_to_potential(z):
    """재능 z → 잠재력(1~99). 분위표에서 누적 확률이 처음 u 이상이 되는 값."""
    u = _ND.cdf(z)
    for i, c in enumerate(POT_CDF):
        if c >= u:
            return i + 1
    return 99


# [2026-12-23 신민용 요청 — 손자 재능] 후손이 아이를 낳을 때, 그 부모(후손)의 재능이 자기 가문 쪽 부모보다 낮으면 둘의 재능 눈금
#   (한계 OVR)을 평균한 값을 부모 재능으로 쓴다. 예: 플레이어 110(처음 재능 105 CM의 보정 후 한계)·자식 60 → 85짜리 부모로 보고
#   손자를 뽑는다(예전: 60만 봄 → 손자 중앙값 55, 20%가 40 이하). 자식이 같거나 높으면 예전처럼 자식만 본다.
#   모든 세대에 같은 규칙 — 증손자는 손자와 자식(손자의 부모)을 비교한다. 플레이어의 자식은 그대로(위 세대가 없음).
#   z가 아니라 재능 눈금으로 평균한다(z 평균은 110·60이 94가 돼 너무 높다). 난수를 쓰지 않아 아이의 추첨 순서는 예전과 같다.
_CAP_NODES = [(v, talent_cap_to_z(v)) for v in range(1, CAP_MAX + 1)]
_CAP_NODES = [n for i, n in enumerate(_CAP_NODES) if i + 1 == len(_CAP_NODES) or n[1] < _CAP_NODES[i + 1][1]]


def _interp(x, pts):
    """(x, y) 점들을 잇는 꺾은선 값 — 범위 밖은 끝값."""
    if x <= pts[0][0]:
        return pts[0][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pts[-1][1]


def z_to_cap(z):
    """talent_cap_to_z의 역 — 재능 z → 재능 눈금(소수, 최대 117)."""
    return _interp(z, [(b, a) for a, b in _CAP_NODES])


def inherit_z(z_member, z_upper):
    """아이에게 물려줄 재능 z — z_member: 아이의 가문 쪽 부모, z_upper: 그 부모의 가문 쪽 부모(없으면 None)."""
    if z_upper is None or z_member >= z_upper:
        return z_member
    return _interp((z_to_cap(z_member) + z_to_cap(z_upper)) / 2.0, _CAP_NODES)


def child_football_z(z_parent, rng):
    """자녀 선수 재능 — 가문 쪽 부모 한 명(플레이어·아들 집안 = 아빠, 딸 집안 = 엄마)만 본다."""
    return FOOT_B * z_parent + FOOT_NOISE * rng.gauss(0.0, 1.0)


def child_coach_z(z_own_football, rng):
    """자녀 지휘 재능 — [2026-12-21] 그 아이 자신의 타고난 축구 재능 z(child_football_z 결과)에 COACH_R만큼 연동."""
    return COACH_R * z_own_football + COACH_NOISE * rng.gauss(0.0, 1.0)


def preg_prob(age):
    if age is None or age > PREG_LAST_AGE:
        return 0.0
    for hi, p in PREG_PROB:
        if age <= hi:
            return p
    return 0.0


def draw_life_plan(rng):
    """태어날 때 한 번: (목표 자녀 수, 결혼 형태, 결혼 예정 나이). 결혼 형태 none/childless/family."""
    u = rng.random()
    acc, target = 0.0, len(TARGET_DIST) - 1
    for k, p in enumerate(TARGET_DIST):
        acc += p
        if u < acc:
            target = k
            break
    if target == 0:
        mtype = "none" if rng.random() < NEVER_MARRY_SHARE_OF_ZERO else "childless"
    else:
        rng.random()   # 분기와 무관하게 난수 개수 고정
        mtype = "family"
    age = draw_marry_age(rng)
    return target, mtype, (None if mtype == "none" else age)


def draw_marry_age(rng):
    """결혼 예정 나이 한 번(random 1회 + randint 1회) — MARRY_AGE_BANDS 띠를 고르고 띠 안에서 고르게."""
    u = rng.random()
    acc, band = 0.0, MARRY_AGE_BANDS[-1]
    for b in MARRY_AGE_BANDS:
        acc += b[2]
        if u < acc:
            band = b
            break
    return rng.randint(band[0], band[1])


def migrate_marry_age(conn, key):
    """[2026-12-20] 기존 세이브 한 번 — 아직 결혼하지 않은(결혼할 계획이 있는) 후손의 결혼 예정 나이를 새 분포
    (MARRY_AGE_BANDS)로 다시 뽑는다. 가족 전용 난수(가문 키 + 'mage2' + 가족 ID)만 쓰고, 결혼 여부·목표 자녀 수는
    그대로. 새 예정 나이가 지금 나이보다 어리면 다음 1주차 판정에서 결혼한다. family_meta 'mage_ver'로 한 번만."""
    r = conn.execute("SELECT v FROM family_meta WHERE k='mage_ver'").fetchone()
    if r and int(r[0]) >= MARRY_AGE_VERSION:
        return 0
    n = 0
    for fid, in conn.execute("""SELECT id FROM family_members WHERE is_player=0 AND married_year IS NULL
                                AND marry_type IN ('childless', 'family') ORDER BY id""").fetchall():
        conn.execute("UPDATE family_members SET plan_marry_age=? WHERE id=?",
                     (draw_marry_age(make_rng(key, "mage2", fid)), fid))
        n += 1
    conn.execute("INSERT OR REPLACE INTO family_meta(k, v) VALUES('mage_ver', ?)", (MARRY_AGE_VERSION,))
    return n


def make_rng(key, *parts):
    return random.Random(zlib.crc32("|".join(str(x) for x in (key,) + parts).encode("utf-8")))


# ── 이름 ────────────────────────────────────────────────────────────────────────────────────────────────
def _lang(nat):
    try:
        import pitch_names
        return pitch_names._lang_of(nat)
    except Exception:
        return ""


def _family_first(nat):
    try:
        import pitch_names
        return _lang(nat) in pitch_names._FAMILY_FIRST_LANGS
    except Exception:
        return False


def split_name(full, nat=""):
    """전체 이름 → (성씨, 이름). 한 덩어리(한국·중국식) = 첫 글자 성씨, 띄어쓰기 있으면 언어별 성·이름 순서."""
    s = (full or "").strip()
    if not s:
        return "", ""
    toks = s.split()
    if len(toks) == 1:
        return s[:1], s[1:]
    if _family_first(nat) or _lang(nat) == "한국어":   # [5단계] 한국어는 띄어 써도 앞이 성
        return toks[0], " ".join(toks[1:])
    return toks[-1], " ".join(toks[:-1])


def compose_name(surname, given, nat=""):
    """성씨 + 이름 → 표시 이름. 이름이 없으면(여자 이름 데이터 전) None."""
    if not given:
        return None
    if not surname:
        return given
    if " " not in given and _lang(nat) in ("한국어", "중국어", "광둥어"):
        return surname + given
    if _family_first(nat):
        return f"{surname} {given}"
    return f"{given} {surname}"


def pick_given_name(nat, sex, rng):
    """국적 이름 목록에서 이름(성 제외) 하나. 여자 이름은 6단계에서 넣는 family/names_female.py에서만 —
    없으면 None(다른 나라 이름으로 메우지 않음). 난수는 항상 1개 소비."""
    u = rng.random()
    pool = None
    if sex == "F":
        try:
            from family.names_female import FEMALE_NAME_DATA
            pool = FEMALE_NAME_DATA.get(nat)
        except Exception:
            pool = None
        if not pool:
            return None
        return pool[int(u * len(pool)) % len(pool)]
    try:
        from data.names import NAME_DATA
        pool = NAME_DATA.get(nat)
    except Exception:
        pool = None
    if not pool:
        return None
    return split_name(pool[int(u * len(pool)) % len(pool)], nat)[1] or None


def pick_surname(nat, rng):
    u = rng.random()
    try:
        from data.names import NAME_DATA
        pool = NAME_DATA.get(nat)
    except Exception:
        pool = None
    if not pool:
        return ""
    return split_name(pool[int(u * len(pool)) % len(pool)], nat)[0]


# ── DB 도우미 ──────────────────────────────────────────────────────────────────────────────────────────
def _conn(conn=None):
    if conn is not None:
        return conn
    from database import get_conn
    return get_conn()


def _row(conn, sql, args=()):
    r = conn.execute(sql, args).fetchone()
    return dict(r) if r is not None and hasattr(r, "keys") else r


def _rows(conn, sql, args=()):
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def family_key(conn):
    r = conn.execute("SELECT v FROM family_meta WHERE k='key'").fetchone()
    return int(r[0]) if r is not None else None


def _event(conn, year, week, member_id, kind, detail=""):
    conn.execute("INSERT INTO family_events(year, week, member_id, kind, detail) VALUES(?,?,?,?,?)",
                 (year, week, member_id, kind, detail))


def held_nats(conn, m):
    """구성원의 보유 국적 목록(중복 없이, 순서 유지). 플레이어는 my_player의 국적 1~4(귀화 포함)."""
    if m.get("is_player"):
        r = _row(conn, "SELECT nationality, nationality2, nationality3, nationality4 FROM my_player WHERE id=1")
        vals = list(r.values()) if isinstance(r, dict) else list(r or ())
    else:
        vals = [m.get("nat1"), m.get("nat2")]
    out = []
    for v in vals:
        if v and v not in out:
            out.append(v)
    return out


def _mil(name):
    """군팀 가상 국가 "군대" → 대한민국(사는 나라·국적 계산용)."""
    try:
        from military_service import manager_nationality_for
        return manager_nationality_for(name)
    except Exception:
        return name


def _team_country_raw(conn, tid):
    r = conn.execute("SELECT cn.name FROM teams t JOIN countries cn ON cn.id=t.country_id WHERE t.id=?",
                     (tid,)).fetchone() if tid else None
    return r[0] if r and r[0] else None


def _active_country_raw(conn, m):
    """지금 활동 중인 소속 나라(군팀이면 "군대" 그대로) — 플레이어 소속팀 / AI 선수 소속팀 / 감독·코치 소속팀·대표팀.
    활동 중이 아니면 None."""
    try:
        if m.get("is_player"):
            r = conn.execute("SELECT current_team_id FROM my_player WHERE id=1").fetchone()
            return _team_country_raw(conn, r[0] if r else None)
        if m.get("manager_id"):
            tid, nation = _manager_place(conn, m["manager_id"])
            if tid:
                return _team_country_raw(conn, tid)
            return nation
        if m.get("ai_player_id"):
            r = conn.execute("SELECT team_id FROM ai_players WHERE id=?", (m["ai_player_id"],)).fetchone()
            return _team_country_raw(conn, r[0] if r else None)
    except Exception:
        return None
    return None


def _manager_place(conn, mid):
    """감독·코치 행 → (소속팀 id, 대표팀 나라) — 현직이 아니면 (None, None). _manager_info와 같은 표를 보되 표시 문자열 없이."""
    r = conn.execute("SELECT status, retired FROM managers WHERE id=?", (mid,)).fetchone()
    if not r or r[1]:
        return None, None
    st = r[0] or ""
    if st == "club":
        x = conn.execute("SELECT team_id FROM team_managers WHERE manager_id=? AND end_year IS NULL "
                         "ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        return (x[0] if x else None), None
    if st == "nation":
        x = conn.execute("SELECT country_id FROM national_team_managers WHERE manager_id=? AND end_year IS NULL "
                         "ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        return None, (_country_name(conn, x[0]) or None) if x else None
    if st == "youth":
        x = conn.execute("SELECT team_id FROM youth_coach_links WHERE manager_id=? AND end_year IS NULL "
                         "ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        return (x[0] if x else None), None
    if st == "assistant":
        x = conn.execute("SELECT job_kind, team_id, country_id FROM team_assistants WHERE manager_id=? "
                         "AND end_year IS NULL ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        if x:
            return ((None, _country_name(conn, x[2]) or None) if (x[0] or "club") == "nation" else (x[1], None))
    return None, None


def family_player_ids(conn):
    """[2026-12-19] 가족 표에 연결된 AI 선수 id 집합(모든 세대) — 국가 등급별 90+ 정원에서 빼는 데 쓴다."""
    try:
        return {r[0] for r in conn.execute("SELECT ai_player_id FROM family_members WHERE ai_player_id IS NOT NULL")}
    except Exception:
        return set()


# ── [2026-12-22 신민용 요청: "자식들이 너무 빨리 은퇴한다"] 가족 선수의 이른 은퇴 막기 ──────────────────────────────
#   원인은 둘이었다: ① 18세부터 매년 도는 은퇴 추첨(약한 나라 하부 리그는 30세 전 누적 약 43%) ② 정원 초과·유스 정리·
#   승강 물갈이로 밀려난 선수는 나이와 상관없이 바로 "은퇴"로 지워진다(1시즌 실측: 사라진 선수의 72%가 30세 미만).
#   ① 추첨: 29세 전에는 은퇴하지 않고, 29~34세는 확률 절반, 35세부터는 다른 선수와 같다(처음 32세 → 신민용 요청으로 29세).
#   ② 밀려남: 35세 전이면 은퇴 대신 실력에 맞는 다른 팀으로 옮긴다 — 그 팀의 같은 포지션에서 가장 약한 선수와 자리를 바꾸므로
#      (그 선수가 대신 나간다) 세계 인원·팀 인원은 그대로다. 가족 선수가 없으면 아무 일도 하지 않는다(난수도 안 쓴다).
FAMILY_RETIRE_MIN_AGE = 29
FAMILY_RETIRE_HALF_UNTIL = 34
FAMILY_CUT_KEEP_AGE = 35


def retire_mult(age):
    """가족 선수의 은퇴 추첨 확률 배율."""
    a = int(age or 0)
    return 0.0 if a < FAMILY_RETIRE_MIN_AGE else 0.5 if a <= FAMILY_RETIRE_HALF_UNTIL else 1.0


def rescue_from_cut(cur, ids, year):
    """팀에서 밀려나 지워질 선수 id 목록 → 실제로 지울 목록. 35세 전 가족 선수는 다른 팀으로 옮기고 목록에서 뺀 뒤,
    자리를 내준 선수(그 팀 같은 포지션 최약체)를 대신 넣는다. 아카이브·삭제는 호출부가 하던 대로."""
    ids = list(ids)
    fam = sorted(family_player_ids(cur) & set(ids))
    if not fam:
        return ids
    from constants import MILITARY_COUNTRY
    from database import is_roster_foreign
    allfam = family_player_ids(cur)
    r = cur.execute("SELECT current_team_id FROM my_player WHERE id=1").fetchone()
    banned = {r[0]} if r and r[0] else set()
    try:
        from squad import team_plan as _TP
        banned |= set(_TP.user_control(cur))
    except Exception:
        pass
    st = cur.execute("SELECT current_season FROM season_state WHERE id=1").fetchone()
    season = st[0] if st else 0
    gone, out = set(ids), [i for i in ids if i not in fam]
    for pid in fam:
        p = cur.execute("SELECT id, team_id, position, age, ovr, nationality, salary FROM ai_players WHERE id=?",
                        (pid,)).fetchone()
        if p is None or int(p[3] or 0) >= FAMILY_CUT_KEEP_AGE:
            out.append(pid)
            continue
        src, pos, age, ovr, nat = p[1], p[2], int(p[3] or 0), int(p[4] or 0), p[5] or ""
        home = cur.execute("SELECT cn.name, t.classification_status FROM teams t JOIN countries cn ON cn.id=t.country_id "
                           "WHERE t.id=?", (src,)).fetchone()
        ltype = "유스 진로 이적" if home and home[1] == "VIRTUAL_YOUTH" else "자유 이적"   # 유스 이탈 기록은 virtual_youth.CMB_TYPE과 같게
        order = [c for c in dict.fromkeys([nat, home[0] if home else None]) if c and c != MILITARY_COUNTRY]
        hit = None
        for country in order + [None]:                    # 국적 나라 → 지금 뛰는 나라 → 그 밖의 나라
            q = """SELECT v.id, v.team_id, v.ovr, v.nationality, cn.name, a.avg_ovr, t.current_tier
                   FROM ai_players v JOIN teams t ON t.id=v.team_id JOIN countries cn ON cn.id=t.country_id
                   JOIN (SELECT team_id, AVG(ovr) AS avg_ovr FROM ai_players GROUP BY team_id) a ON a.team_id=v.team_id
                   WHERE v.position=? AND COALESCE(v.on_loan_from_team_id,0)=0 AND v.ovr<=?
                   AND COALESCE(t.classification_status,'NORMAL')='NORMAL' AND cn.name!=? AND a.avg_ovr<=?"""
            args = [pos, ovr, MILITARY_COUNTRY, ovr + 3]
            if country:
                q += " AND cn.name=?"
                args.append(country)
            q += " ORDER BY a.avg_ovr DESC, v.ovr, v.id" + ("" if country else " LIMIT 400")
            for v in cur.execute(q, args).fetchall():
                if v[0] in gone or v[0] in allfam or v[1] == src or v[1] in banned:
                    continue
                if is_roster_foreign(nat, v[4]) and not is_roster_foreign(v[3], v[4]):
                    continue                              # 외국인 자리 수가 늘지 않게(외국인끼리만 맞바꿈)
                hit = v
                break
            if hit:
                break
        if hit is None:                                   # 이보다 약한 자리가 없으면 국적 나라 맨 아래 팀의 최약체와
            for v in cur.execute("""SELECT v.id, v.team_id, v.ovr, v.nationality, cn.name, 0, t.current_tier
                                    FROM ai_players v JOIN teams t ON t.id=v.team_id JOIN countries cn ON cn.id=t.country_id
                                    WHERE v.position=? AND cn.name=? AND COALESCE(v.on_loan_from_team_id,0)=0
                                    AND COALESCE(t.classification_status,'NORMAL')='NORMAL'
                                    ORDER BY v.ovr, v.id LIMIT 200""", (pos, nat)).fetchall():
                if v[0] not in gone and v[0] not in allfam and v[1] != src and v[1] not in banned:
                    hit = v
                    break
        if hit is None:
            out.append(pid)
            continue
        from ai_lifecycle import _calc_ai_salary
        from constants import get_country_league_grade
        vid, dst = hit[0], hit[1]
        tname = cur.execute("SELECT name FROM teams WHERE id=?", (dst,)).fetchone()[0]
        sal = _calc_ai_salary(get_country_league_grade(hit[4]), hit[6] or 1, ovr, hit[4], tname, dst, year)
        cend = int(year) + 2
        cur.execute("""UPDATE ai_players SET team_id=?, salary=?, contract_end_year=?, last_transfer_year=?,
                       on_loan_from_team_id=0, loan_return_year=0 WHERE id=?""", (dst, sal, cend, year, pid))
        cur.execute("""INSERT INTO ai_transfer_log(
                season, year, player_id, player_name, player_position, player_age, player_ovr,
                from_team_id, to_team_id, from_team_prestige, to_team_prestige,
                from_team_avg_ovr, to_team_avg_ovr, transfer_type, is_mid_season, player_role,
                fee, is_loan, loan_return_year, salary, contract_end_year)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (season, year, pid, "", pos, age, ovr, src, dst, 0, 0, 0.0, 0.0, ltype, 0, "", 0, 0, 0, sal, cend))
        gone.add(vid)
        out.append(vid)
    return out


def in_military(conn, m):
    """군팀 소속(복무 중)인가."""
    try:
        from military_service import is_military_country
        return is_military_country(_active_country_raw(conn, m))
    except Exception:
        return False


def residence(conn, m):
    """[2026-12-19 재설계] 사는 나라: 활동 중이면 소속 나라(군팀 → 대한민국) → 저장된 사는 나라(정착·고정·이사) →
    (플레이어) 거주국 → 22세 전·진로 전이면 가문 쪽 부모의 사는 나라 → 대표 국적 → 첫 보유 국적."""
    act = _active_country_raw(conn, m)
    if act:
        return _mil(act)
    if m.get("res_country"):
        return m["res_country"]
    try:
        if m.get("is_player"):
            r = _row(conn, "SELECT residency_country FROM my_player WHERE id=1")
            if r and r.get("residency_country"):
                return _mil(r["residency_country"])
        elif m.get("lineage_parent_id"):
            par = _row(conn, "SELECT * FROM family_members WHERE id=?", (m["lineage_parent_id"],))
            if par:
                return residence(conn, par)
    except Exception:
        pass
    hn = held_nats(conn, m)
    return m.get("rep_nat") or (hn[0] if hn else "")


def own_nat(conn, m):
    """내 국적 하나 — 고른 대표 국적 → (보유 국적이면) 사는 나라 → 첫 보유 국적."""
    hn = held_nats(conn, m)
    if m.get("rep_nat") in hn:
        return m["rep_nat"]
    res = residence(conn, m)
    if res in hn:
        return res
    return hn[0] if hn else (m.get("rep_nat") or "")


ADULT_FIXED_STATUSES = ("civilian", "staff", "coach_wait", "coach_missed")


def refresh_residence(conn, year, key):
    """[2026-12-19] 1년에 한 번(1주차, 결혼 판정 전) 사는 나라 저장값 맞추기 — 가족 전용 난수만.
    · 활동 중 → 소속 나라로 저장(club)
    · 활동하다 소속이 없어짐(은퇴·무소속) → 정착 판정 한 번: 배우자가 그 나라 사람이면 80%, 아니면 40% 남고,
      아니면 대표 국적 나라로(그 나라가 지금 나라와 같으면 그대로)
    · 22세 이상 일반인·관계자·지도자 지망인데 저장값이 없으면(기존 세이브) 지금 부모 나라로 고정
    · 기존 세이브의 은퇴 선수·지도자로 저장값이 없으면 대표 국적 나라"""
    r = conn.execute("SELECT v FROM family_meta WHERE k='res_year'").fetchone()
    if r and int(r[0]) >= year:
        return
    rows = _rows(conn, """SELECT * FROM family_members WHERE is_player=0
                          AND (ai_player_id IS NOT NULL OR manager_id IS NOT NULL
                               OR (res_src IS NULL AND ? - birth_year >= ?)) ORDER BY id""", (year, CAREER_AGE))
    for m in rows:
        act = _active_country_raw(conn, m)
        if act:
            c = _mil(act)
            if m.get("res_country") != c or m.get("res_src") != "club":
                conn.execute("UPDATE family_members SET res_country=?, res_src='club' WHERE id=?", (c, m["id"]))
            continue
        hn = held_nats(conn, m)
        home = m.get("rep_nat") if m.get("rep_nat") in hn else (hn[0] if hn else (m.get("rep_nat") or ""))
        if m.get("res_src") == "club":
            last = m.get("res_country") or home
            u = make_rng(key, "settle", m["id"], year).random()
            p = SETTLE_STAY_SPOUSE_P if (m.get("spouse_nat") and m.get("spouse_nat") == last) else SETTLE_STAY_P
            new = last if (u < p or not home) else home
            conn.execute("UPDATE family_members SET res_country=?, res_src='settled' WHERE id=?", (new, m["id"]))
            _event(conn, year, JUDGE_WEEK, m["id"], "settle", f"{last}->{new}")
        elif m.get("res_src") is None:
            if m.get("ai_player_id") or m.get("manager_id"):
                conn.execute("UPDATE family_members SET res_country=?, res_src='settled' WHERE id=?", (home, m["id"]))
            elif (m.get("career_status") or "") in ADULT_FIXED_STATUSES:
                fix_residence(conn, m)
    conn.execute("INSERT OR REPLACE INTO family_meta(k, v) VALUES('res_year', ?)", (year,))


def fix_residence(conn, m):
    """22세 진로가 정해질 때 — 지금 부모의 사는 나라를 내 사는 나라로 고정(이미 저장값이 있으면 그대로)."""
    if m.get("res_src"):
        return
    par = _row(conn, "SELECT * FROM family_members WHERE id=?", (m["lineage_parent_id"],)) \
        if m.get("lineage_parent_id") else None
    c = residence(conn, par) if par else residence(conn, m)
    conn.execute("UPDATE family_members SET res_country=?, res_src='fixed' WHERE id=?", (c, m["id"]))


def marriage_move(conn, m, year, key):
    """[2026-12-19] 활동 중이 아닌 후손(일반인·관계자 등)이 결혼할 때 배우자가 다른 나라 사람이면 30% 배우자 나라로 옮긴다."""
    m = _row(conn, "SELECT * FROM family_members WHERE id=?", (m["id"],))
    u = make_rng(key, "move", m["id"]).random()
    if m.get("is_player") or m.get("ai_player_id") or m.get("manager_id"):
        return
    sp = m.get("spouse_nat")
    try:
        from military_service import is_military_country
        if is_military_country(sp):
            return
    except Exception:
        pass
    if sp and sp != residence(conn, m) and u < MARRY_MOVE_P:
        conn.execute("UPDATE family_members SET res_country=?, res_src='moved' WHERE id=?", (sp, m["id"]))
        _event(conn, year, JUDGE_WEEK, m["id"], "move", sp)


def _continent_of(conn, nat):
    try:
        r = conn.execute("SELECT continent FROM countries WHERE name=?", (nat,)).fetchone()
        return r[0] if r else None
    except Exception:
        return None


def past_league_countries(conn, m):
    """[2026-12-20] 예전에 뛰었던(일했던) 리그 나라 — 선수 이적 기록(보관분 포함)의 출발·도착 팀 나라와 감독·수석·
    유스 감독으로 있었던 팀 나라(군팀 → 대한민국). 순서 = 처음 나온 순, 중복 없음. 없으면 []."""
    out = []

    def add(name):
        if name:
            n = _mil(name)
            if n and n not in out:
                out.append(n)
    pid, mid = m.get("ai_player_id"), m.get("manager_id")
    if pid:
        for tbl in ("ai_transfer_log_archive", "ai_transfer_log"):
            try:
                for a, b in conn.execute(f"SELECT from_team_id, to_team_id FROM {tbl} WHERE player_id=? ORDER BY year, id",
                                         (int(pid),)).fetchall():
                    add(_team_country_raw(conn, a)); add(_team_country_raw(conn, b))
            except Exception:
                pass
    if mid:
        for sql in ("SELECT team_id FROM team_managers WHERE manager_id=? ORDER BY id",
                    "SELECT team_id FROM youth_coach_links WHERE manager_id=? ORDER BY id",
                    "SELECT team_id FROM team_assistants WHERE manager_id=? AND COALESCE(job_kind,'club')='club' ORDER BY id"):
            try:
                for (t,) in conn.execute(sql, (int(mid),)).fetchall():
                    add(_team_country_raw(conn, t))
            except Exception:
                pass
    return out


def spouse_nationality(conn, m, u, pick_u):
    """[2026-12-20 (다) 개편] u: 칸 고르기 난수, pick_u: 칸 안에서 나라 고르기 난수(항상 둘 다 받는다).
    해외 거주(사는 나라가 보유 국적 아님): 사는 나라 45 · 내 국적 25 · 다른 보유 국적 10 · 예전 리그 나라 8 ·
      같은 대륙 다른 나라 8 · 먼 나라 4.
    국적 나라 거주: 그 나라 75 · 다른 보유 국적 8 · 예전 리그 나라 7 · 같은 대륙 다른 나라 7 · 먼 나라 3.
    빈 칸의 몫은 기본 칸(사는 나라 / 그 나라)으로. 군대는 나오지 않는다."""
    hn = held_nats(conn, m)
    res = residence(conn, m)
    own = own_nat(conn, m)
    abroad = bool(res and res not in hn)
    base = res if (res and (abroad or res in hn)) else own
    mix = SPOUSE_NAT_MIX_ABROAD if abroad else SPOUSE_NAT_MIX_HOME
    acc, kind = 0.0, mix[0][0]
    for k, p in mix:
        acc += p
        if u < acc:
            kind = k
            break
    if kind == "res":
        return base
    if kind == "own":
        return own or base
    if kind == "other":
        pool = [x for x in hn if x not in (own, base)]
        return pool[int(pick_u * len(pool)) % len(pool)] if pool else base
    if kind == "past":
        pool = [x for x in past_league_countries(conn, m) if x not in (own, base)]
        return pool[int(pick_u * len(pool)) % len(pool)] if pool else base
    meta = _country_meta(conn)
    bm = meta.get(base)
    if kind == "cont":
        if not bm:
            return base
        pool = [(n, (SPOUSE_CAND_REGION_W if (bm[2] and v[2] == bm[2]) else 1.0) * _rank_w(v[1]))
                for n, v in meta.items() if v[0] == bm[0] and n not in hn and n != base]
    else:
        pool = _far_pool(meta, base, set(hn) | {base})
    return _weighted_country(pool, pick_u) or base


def draw_spouse_age_diff(rng, member_sex):
    """배우자 나이 차이 한 번(난수 2개) — 배우자 출생 연도 − 구성원 출생 연도(+면 배우자가 연하).
    SPOUSE_AGE_DIFF_BANDS는 아들·플레이어 기준, 딸이면 부호를 뒤집는다."""
    u, uw = rng.random(), rng.random()
    acc, lo, hi = 0.0, 0, 0
    for p, a, b in SPOUSE_AGE_DIFF_BANDS:
        acc += p
        lo, hi = a, b
        if u < acc:
            break
    d = lo + int(uw * (hi - lo + 1)) % (hi - lo + 1)
    return d if member_sex == "M" else -d


def draw_spouse_birth_year(rng, member_by, member_sex, year):
    """배우자 출생 연도 — 나이 차이 표(SPOUSE_AGE_DIFF_BANDS)에서 뽑는다.
    결혼하는 해에 배우자가 18세 미만이면 다시 뽑고(최대 8번), 그래도 안 되면 18세로 맞춘다."""
    sp_by = None
    for _ in range(8):
        sp_by = member_by + draw_spouse_age_diff(rng, member_sex)
        if year - sp_by >= SPOUSE_MIN_AGE:
            return sp_by
    return min(sp_by, year - SPOUSE_MIN_AGE)


def make_spouse(conn, m, year, key, week=JUDGE_WEEK, nat=None, birth_year=None, given=None, surname=None):
    """결혼할 때 한 번 — 배우자 항목(국적·출생 연도·숨은 축구 재능, 이름·성씨는 플레이어가 직접 넣은 경우만).
    가족 행은 만들지 않는다. nat·birth_year·given·surname을 넘기면 그 값을 쓰고 나머지는 규칙대로.
    [5단계] 이름은 자동으로 짓지 않는다. 난수는 넘긴 값과 무관하게 같은 개수를 뽑는다."""
    rng = make_rng(key, "spouse", m["id"])
    u_nat, u_pick = rng.random(), rng.random()
    nat = nat or spouse_nationality(conn, m, u_nat, u_pick)
    sp_by = draw_spouse_birth_year(rng, int(m["birth_year"]), m["sex"], year)
    if birth_year is not None:
        sp_by = int(birth_year)
    # [2026-12-19] 재능은 가문 쪽 부모만 보므로 배우자 숨은 재능은 만들지 않는다(spouse_z = NULL)
    conn.execute("""UPDATE family_members SET married_year=?, spouse_given=?, spouse_surname=?, spouse_nat=?,
                    spouse_birth_year=?, spouse_z=NULL WHERE id=?""",
                 (year, given, surname, nat, sp_by, m["id"]))
    _event(conn, year, week, m["id"], "marriage", nat)


def pregnant_birth_year(m):
    """임신하는 사람의 출생 연도 — 남자 구성원(플레이어·아들)은 배우자, 딸은 본인."""
    return m.get("spouse_birth_year") if m["sex"] == "M" else m["birth_year"]


def _counts(conn, mid):
    """(태어난 수, 임신 중인 수) — 자리 계산용이라 쌍둥이는 1명으로 센다(같은 임신에서 태어난 아이들 = 한 자리)."""
    born = conn.execute("""SELECT COUNT(DISTINCT born_preg_id) + COALESCE(SUM(born_preg_id IS NULL), 0)
                           FROM family_members WHERE lineage_parent_id=?""", (mid,)).fetchone()[0]
    pend = conn.execute("SELECT COUNT(*) FROM family_pregnancies WHERE member_id=? AND delivered=0",
                        (mid,)).fetchone()[0]
    return int(born), int(pend)


def remaining_slots(conn, m):
    """남은 자리 = 목표(플레이어는 MAX_CHILDREN) − 태어난 수 − 임신 중인 수. 쌍둥이는 1명으로 센다."""
    born, pend = _counts(conn, m["id"])
    cap = MAX_CHILDREN if m.get("is_player") else int(m.get("target_children") or 0)
    return max(0, cap - born - pend)


def judge_pregnancy(conn, m, year, key):
    """임신 판정 한 번(1주차). 성공하면 임신 행을 만들고 (아이 수) 반환, 실패면 0.
    쌍둥이는 성공했을 때만 의미가 있지만 난수는 항상 뽑아 흐름을 고정한다."""
    rng = make_rng(key, "preg", m["id"], year)
    u_preg, u_twin = rng.random(), rng.random()
    pby = pregnant_birth_year(m)
    age = (year - pby) if pby is not None else None
    if u_preg >= preg_prob(age):
        return 0
    rem = remaining_slots(conn, m)
    if rem <= 0:
        return 0
    # [2026-12-22 신민용 요청] 쌍둥이는 1명으로 세므로 몇 번째 출산이든 쌍둥이가 나올 수 있고 자리도 하나만 쓴다
    #   (예전: 마지막 출산이 쌍둥이일 때만 상한보다 1명 많았고, 그 전의 쌍둥이는 자리를 둘 썼다).
    n = 2 if u_twin < TWIN_P else 1
    conn.execute("""INSERT INTO family_pregnancies(member_id, conceived_year, count, due_year, due_week, delivered)
                    VALUES(?,?,?,?,?,0)""", (m["id"], year, n, year, BIRTH_WEEK))
    _event(conn, year, JUDGE_WEEK, m["id"], "pregnancy", str(n))
    return n


def _child_nats(conn, m, rng):
    """보유 국적(최대 2개, 대표 국적은 나중에 정함).
    [2026-12-20 신민용 요청 — 조지아+튀르키예 부모 × 조지아 배우자 → 아이도 조지아+튀르키예] 부모 둘이 가진 국적을 합쳐
    2개 이하면 전부 물려받는다(예전: 가문 쪽 부모 국적 중 무작위 1개 + 배우자 국적 → 둘이 겹치면 1개만 남았다).
    합쳐 3개 이상이면 예전처럼 가문 쪽 부모 국적 중 무작위 1개 + 배우자 국적.
    첫 국적(nat1) = 양쪽 부모 중 더 많이 가진 나라(혈통이 겹치는 쪽 — 같으면 무작위로 뽑힌 가문 쪽 국적). 첫 국적은
    대표 국적이 정해지기 전 기본값(own_nat의 마지막 대안)으로 쓰인다. 난수는 예전과 같이 1개."""
    hn = held_nats(conn, m)
    u = rng.random()
    sp = m.get("spouse_nat") or ""
    a = hn[int(u * len(hn)) % len(hn)] if hn else sp
    union = list(dict.fromkeys([x for x in hn + [sp] if x]))
    if len(union) <= 2:
        cnt = {x: (x in hn) + (x == sp) for x in union}
        first = max(union, key=lambda x: (cnt[x], x == a))
        rest = [x for x in union if x != first]
        return first, (rest[0] if rest else None)
    return a, (sp if sp and sp != a else None)


def migrate_child_nats(conn):
    """[2026-12-20] 기존 세이브 한 번 — 국적이 1개뿐인 후손 중, 가문 쪽 부모의 보유 국적과 그 배우자 국적을 합쳐 2개인데
    1개만 받은 사람에게 빠진 국적을 nat2로 채운다(가족 기록 = 법적 국적만. 이미 선수·감독이면 세계 기록의 국적은 그대로).
    난수 없음. family_meta 'nat_fix'로 한 번만. 부모부터 차례로(세대 순) 고친다."""
    r = conn.execute("SELECT v FROM family_meta WHERE k='nat_fix'").fetchone()
    if r and int(r[0]) >= 1:
        return 0
    n = 0
    rows = _rows(conn, """SELECT k.id, k.nat1, k.lineage_parent_id FROM family_members k
                          WHERE k.is_player=0 AND COALESCE(k.nat2,'')='' ORDER BY k.generation, k.id""")
    for k in rows:
        par = _row(conn, "SELECT * FROM family_members WHERE id=?", (k["lineage_parent_id"],)) \
            if k.get("lineage_parent_id") else None
        if not par:
            continue
        union = list(dict.fromkeys([x for x in held_nats(conn, par) + [par.get("spouse_nat") or ""] if x]))
        if len(union) == 2 and k.get("nat1") in union:
            other = [x for x in union if x != k["nat1"]][0]
            conn.execute("UPDATE family_members SET nat2=? WHERE id=?", (other, k["id"]))
            n += 1
    conn.execute("INSERT OR REPLACE INTO family_meta(k, v) VALUES('nat_fix', 1)")
    return n


def deliver(conn, preg, year, week, key):
    """출산 — 아이마다 성별·재능·국적·이름·인생 계획을 정해 가족 행을 만든다. 한 번만(고유키 + delivered)."""
    m = _row(conn, "SELECT * FROM family_members WHERE id=?", (preg["member_id"],))
    if m is None:
        conn.execute("UPDATE family_pregnancies SET delivered=1 WHERE id=?", (preg["id"],))
        return []
    up = _row(conn, "SELECT football_z FROM family_members WHERE id=?", (m["lineage_parent_id"],)) \
        if m.get("lineage_parent_id") else None
    z_member = inherit_z(m.get("football_z") or 0.0, up["football_z"] if up else None)
    surname = m.get("surname") if m["sex"] == "M" else (m.get("spouse_surname") or "")
    made = []
    for order in range(1, int(preg["count"]) + 1):
        rng = make_rng(key, "birth", preg["id"], order)
        sex = "M" if rng.random() < SON_P else "F"
        fz = child_football_z(z_member, rng)
        cz = child_coach_z(fz, rng)        # [2026-12-21] 부모 z가 아니라 이 아이의 축구 z — 난수 개수·순서는 예전과 같다
        n1, n2 = _child_nats(conn, m, rng)
        rng.random()          # [5단계] 이름은 자동으로 짓지 않는다(코드 표시) — 예전 이름 추첨 자리, 난수 개수 유지
        given = None
        target, mtype, mage = draw_life_plan(rng)
        cur = conn.execute("""INSERT OR IGNORE INTO family_members(
                lineage_parent_id, generation, is_player, sex, birth_year, birth_week, given_name, surname,
                nat1, nat2, football_z, coach_z, career_status, target_children, marry_type, plan_marry_age,
                born_preg_id, born_order, created_year)
            VALUES(?,?,0,?,?,?,?,?,?,?,?,?,'child',?,?,?,?,?,?)""",
            (m["id"], int(m.get("generation") or 0) + 1, sex, year, BIRTH_WEEK, given, surname,
             n1, n2, fz, cz, target, mtype, mage, preg["id"], order, year))
        if cur.rowcount:
            cid = conn.execute("SELECT id FROM family_members WHERE born_preg_id=? AND born_order=?",
                               (preg["id"], order)).fetchone()[0]
            made.append(cid)
            _event(conn, year, week, cid, "birth", f"{sex}|parent={m['id']}")
    if len(made) == 2:
        conn.execute("UPDATE family_members SET twin_of=? WHERE id=?", (made[1], made[0]))
        conn.execute("UPDATE family_members SET twin_of=? WHERE id=?", (made[0], made[1]))
    # [2단계] 플레이어 출산 페널티 — 출산 처리와 같은 트랜잭션, 임신마다 한 번(penalty_applied)
    if m.get("is_player") and not preg.get("penalty_applied"):
        apply_birth_penalty(conn, int(preg["count"]), year, week)
        conn.execute("UPDATE family_pregnancies SET penalty_applied=1 WHERE id=?", (preg["id"],))
        conn.execute("UPDATE family_members SET birth_penalty_total=COALESCE(birth_penalty_total,0)+? WHERE id=?",
                     (int(preg["count"]), m["id"]))
    conn.execute("UPDATE family_pregnancies SET delivered=1 WHERE id=?", (preg["id"],))
    conn.execute("UPDATE family_members SET skip_judge_year=? WHERE id=?", (int(preg["conceived_year"]) + 1, m["id"]))
    return made


# ── 연간 처리(후손) ─────────────────────────────────────────────────────────────────────────────────────
def year_tick_member(conn, m, year, key):
    """후손 한 명의 그해 1주차 처리: 결혼 → 임신 판정. 플레이어는 여기서 처리하지 않는다(2단계 버튼)."""
    age = year - int(m["birth_year"])
    mtype = m.get("marry_type") or "none"
    if mtype in ("childless", "family") and m.get("married_year") is None \
            and m.get("plan_marry_age") is not None and age >= int(m["plan_marry_age"]) \
            and not in_military(conn, m):                 # [2026-12-19] 군 복무 중에는 결혼을 미룬다(제대 뒤 첫 1주차)
        make_spouse(conn, m, year, key)
        marriage_move(conn, m, year, key)
        m = _row(conn, "SELECT * FROM family_members WHERE id=?", (m["id"],))
    if (mtype == "family" and m.get("married_year") is not None and int(m["married_year"]) < year
            and not m.get("births_closed") and m.get("skip_judge_year") != year):
        pend = conn.execute("SELECT COUNT(*) FROM family_pregnancies WHERE member_id=? AND delivered=0",
                            (m["id"],)).fetchone()[0]
        if not pend:
            pby = pregnant_birth_year(m)
            if remaining_slots(conn, m) <= 0:
                conn.execute("UPDATE family_members SET births_closed=1 WHERE id=?", (m["id"],))
                _event(conn, year, JUDGE_WEEK, m["id"], "births_end", "target")
            elif pby is not None and year - pby > PREG_LAST_AGE:
                conn.execute("UPDATE family_members SET births_closed=1 WHERE id=?", (m["id"],))
                _event(conn, year, JUDGE_WEEK, m["id"], "births_end", "age")
            else:
                judge_pregnancy(conn, m, year, key)
    conn.execute("UPDATE family_members SET last_tick_year=? WHERE id=?", (year, m["id"]))


def deliver_due(conn, year, week, key):
    due = _rows(conn, """SELECT * FROM family_pregnancies WHERE delivered=0
                         AND (due_year < ? OR (due_year = ? AND due_week <= ?)) ORDER BY id""", (year, year, week))
    out = []
    for p in due:   # 늦게 처리돼도 아이의 출생 연도·주는 예정값(명목 41주차) 그대로
        out += deliver(conn, p, int(p["due_year"]), int(p["due_week"]), key)
    return out


def on_week(year, week, conn=None):
    """_advance_week가 새 주에 들어설 때마다 부른다. 할 일이 없으면 바로 끝난다(행 0~수십 개)."""
    conn = _conn(conn)
    try:
        has = conn.execute("SELECT 1 FROM family_members LIMIT 1").fetchone()
    except Exception:
        return
    if not has:
        return
    key = family_key(conn)
    if key is None:
        return
    deliver_due(conn, year, week, key)
    if week >= JUDGE_WEEK:
        # [5단계] 선수·감독 연결과 경력 상태 맞추기, 22세가 되는 딸·선수 미진입 아들 진로 판정(한 번)
        try:
            sync_links(conn)
        except Exception:
            pass
        if week == JUDGE_WEEK:
            refresh_residence(conn, year, key)            # [2026-12-19] 사는 나라 저장값(정착·고정) — 결혼 판정 전
        from constants import MANAGER_ROOKIE_AGE_MAX as _RK_MAX
        for r in conn.execute("SELECT id FROM family_members WHERE career_status='coach_wait' AND manager_id IS NULL "
                              "AND ? - birth_year > ?", (year, _RK_MAX)).fetchall():
            conn.execute("UPDATE family_members SET career_status='coach_missed', job_label=? WHERE id=?",
                         (COACH_MISSED_LABEL, r[0]))
            _event(conn, year, JUDGE_WEEK, r[0], "coach_missed", "")
        for m in _rows(conn, """SELECT * FROM family_members WHERE is_player=0 AND ai_player_id IS NULL
                                AND manager_id IS NULL AND COALESCE(career_status,'child') IN ('child','not_entered')
                                AND ? - birth_year >= ? ORDER BY id""", (year, CAREER_AGE)):
            judge_career(conn, m, year, key)
        # [3단계] 13세가 되는 아들 — U-15 표기 판정(한 번)
        for m in _rows(conn, """SELECT * FROM family_members WHERE is_player=0 AND sex='M' AND u15_year IS NULL
                                AND ? - birth_year = ? ORDER BY id""", (year, U15_AGE)):
            judge_u15(conn, m, year, key)
        migrate_marry_age(conn, key)                      # [2026-12-20] 기존 세이브 미혼 후손 결혼 예정 나이(한 번)
        migrate_child_nats(conn)                          # [2026-12-20] 기존 세이브 빠진 이중국적 채우기(한 번)
        # 할 일이 남은 후손만(결혼 전이거나, 자녀를 둘 부부인데 출산이 안 끝난 경우) — 나머지는 다시 볼 필요가 없다.
        for m in _rows(conn, """SELECT * FROM family_members WHERE is_player=0
                                AND COALESCE(last_tick_year, 0) < ?
                                AND marry_type IN ('childless', 'family')
                                AND (married_year IS NULL OR (marry_type='family' AND COALESCE(births_closed,0)=0))
                                ORDER BY id""", (year,)):
            year_tick_member(conn, m, year, key)
    conn.commit()


# ── 3단계: 13세 U-15 표기 · 16세 선수 진입(유스 신인 1:1 대체) ─────────────────────────────────────────────
U15_AGE = 13
ENTRY_AGE = 16
ENTRY_LAST_AGE = 17           # 진입 판정은 통과했는데 그해 자리가 없으면 다음 해(17세)까지 한 번 더 찾는다
U15_PROB = ((70, 0.45), (55, 0.25), (45, 0.10), (0, 0.02))      # 초기값 — 잠재력 하한별
ENTRY_PROB = ((70, 0.85), (55, 0.50), (45, 0.20), (0, 0.05))    # 초기값
# [2026-12-19 변경] 유스 입단은 세계의 모든 유스팀이 후보 — 잠재력 적합도(그 구단 유스 재능 범위 안인 팀만, 없으면
# 가장 가까운 팀) × 나라 가중. 나라 가중은 겹치면 가장 큰 것 하나만: 부모 소속 구단 나라(또는 직접 고른 대표 국적) 5 /
# 아빠·엄마 국적 나라 4 / 사는 나라 2 / 그 밖 1. (예전: 보유 국적 나라만 + 부모 구단 유스 ×5)
CW_PARENT_CLUB = 5.0
CW_PARENT_NAT = 4.0
CW_RESIDENCE = 2.0
FIT_MIN = 0.05                # club_fit이 이 값 이상 = 그 구단 유스 재능 범위(±3) 안
# [2026-12-19 확정] 나라 먼저 → 그 나라 안에서 구단. 국내권 = 위 가중치가 붙는 나라(부모 소속 구단 나라·아빠 엄마 국적·
# 사는 나라·대표 국적). 해외를 고를 확률(잠재력 하한별) — 입단 판정·자리 조건은 그대로, 나라 고르기에만 쓴다.
ABROAD_P = ((80, 0.45), (65, 0.25), (0, 0.10))
ABROAD_WORLD_POT = 75         # 이 잠재력 미만은 해외도 국내권과 같은 대륙만
# [2026-12-19 신설] 유스에 못 간 아들(18~21세) — 해마다 성인 하부 리그 진입 판정, 은퇴 대체 신인 1명과 1:1로 바꾼다.
SENIOR_AGE_MIN = 18
SENIOR_AGE_MAX = 21
SENIOR_PROB = ((55, 0.25), (45, 0.12), (0, 0.03))   # 초기값 — 잠재력 하한별 연간 확률
SENIOR_MAX_TIER = 7


def prob_by_pot(table, pot):
    for lo, p in table:
        if pot >= lo:
            return p
    return 0.0


def child_potential(m):
    return z_to_potential(m.get("football_z") or 0.0)


def candidate_countries(conn, m):
    """유스로 갈 나라 순서: 사는 나라가 보유 국적에 있으면 그 나라 먼저, 그다음 나머지 보유 국적."""
    hn = held_nats(conn, m)
    res = residence(conn, m)
    first = m.get("rep_nat") if m.get("rep_nat") in hn else (res if res in hn else None)   # [2026-12-19] 고른 대표 국적 먼저
    out = ([first] if first else []) + [x for x in hn if x != first]
    return out, res


def _active_youth(cur):
    """{유스팀 id: (모구단 id, 나라, 대륙, 유스 부수)} — 유예·폐쇄 중인 팀 제외."""
    try:
        from youth import virtual_youth as _VY
        closed = set(_VY._sa_state(cur))
    except Exception:
        closed = set()
    out = {}
    try:
        for vt, par, cname, cont, vtier in cur.execute(
                "SELECT t.id, t.parent_team_id, cn.name, cn.continent, t.current_tier FROM teams t "
                "JOIN countries cn ON cn.id = t.country_id WHERE t.classification_status='VIRTUAL_YOUTH' ORDER BY t.id"):
            if vt not in closed:
                out[int(vt)] = (par, cname, cont, vtier)
    except Exception:
        return {}
    return out


def club_fit(cur, vt, info, pot):
    """잠재력 pot이 그 구단 유스 재능 범위(일반·우수·특급, virtual_youth._v3_club — 난수 없음)에 얼마나 맞나.
    범위 안(±3)이면 그 단계 비율을 더하고, 어디에도 안 맞으면 가장 가까운 범위까지 거리로 작은 값."""
    from youth import virtual_youth as _VY
    try:
        club = _VY._v3_club(cur, vt, info[3], info[1], info[2])
    except Exception:
        return 1.0
    split = tuple(getattr(__import__("constants"), "VY_V3_POT_SPLIT", (0.75, 0.20, 0.05)))
    w, dist = 0.0, 99
    for k, (lo, hi) in enumerate(club["bands"]):
        if lo - 3 <= pot <= hi + 3:
            w += split[k] if k < len(split) else 0.05
        dist = min(dist, max(0, lo - pot, pot - hi))
    return w if w > 0 else 0.01 / (1 + dist)


def country_weights(conn, m):
    """유스 입단 나라 가중 {나라: 가중} — 겹치면 가장 큰 것 하나만(목록에 없는 나라는 1)."""
    par = _row(conn, "SELECT * FROM family_members WHERE id=?", (m.get("lineage_parent_id"),)) \
        if m.get("lineage_parent_id") else None
    w = {}

    def put(c, v):
        if c and v > w.get(c, 1.0):
            w[c] = v
    put(residence(conn, m), CW_RESIDENCE)
    if par:
        for c in held_nats(conn, par) + [par.get("spouse_nat")]:
            put(c, CW_PARENT_NAT)
        pc = _active_country_raw(conn, par)
        put(_mil(pc) if pc else None, CW_PARENT_CLUB)
    if m.get("rep_nat") in held_nats(conn, m):        # 직접 고른(또는 이미 정해진) 대표 국적
        put(m["rep_nat"], CW_PARENT_CLUB)
    return w


def pick_youth_team(cur, m, pot, cands, youth, u, prefer=None, cw=None):
    """[2026-12-19 확정] 후보 유스팀 중 하나 — prefer(U-15 구단)가 후보면 그 팀. 아니면 두 단계:
    ① 나라: 잠재력이 맞는(club_fit ≥ FIT_MIN) 팀이 있는 나라만. 국내권(cw에 있는 나라, 가중 = cw)과 해외(가중 = 그 나라
       맞는 팀들의 적합도 합, 잠재력 75 미만은 국내권과 같은 대륙만) 중 해외를 ABROAD_P 확률로 고른다. 한쪽에 후보가
       없으면 다른 쪽(국내권이 없으면 해외 — 같은 대륙에도 없으면 세계 전체). 어디에도 맞는 팀이 없으면 가장 가까운 팀 전체.
    ② 구단: 그 나라의 맞는 팀 중 적합도 비율.
    u 하나에서 전용 난수 3개(해외 여부·나라·구단)를 만든다."""
    if prefer and prefer in cands:
        return prefer
    if not cands:
        return None
    import random as _r
    rr = _r.Random(int(u * (1 << 53)))
    u_ab, u_cn, u_cl = rr.random(), rr.random(), rr.random()
    cw = cw or {}

    def wpick(items, x):
        tot = sum(w for _k, w in items)
        x *= tot
        for k, w in items:
            x -= w
            if x < 0:
                return k
        return items[-1][0]

    fits = {vt: club_fit(cur, vt, youth[vt], pot) for vt in sorted(cands)}
    by_c = {}
    for vt, f in fits.items():
        if f >= FIT_MIN:
            by_c.setdefault(youth[vt][1], []).append((vt, f))
    if not by_c:                                          # 어디에도 맞는 팀이 없음 → 가장 가까운 팀
        return wpick(sorted(fits.items()), u_cl)
    _cx = cur.connection if hasattr(cur, "connection") else cur
    conts = {x for x in (_continent_of(_cx, c) for c in cw) if x}
    home = [(c, cw[c]) for c in sorted(by_c) if c in cw]
    abroad_all = [(c, sum(f for _v, f in by_c[c])) for c in sorted(by_c) if c not in cw]
    if pot < ABROAD_WORLD_POT:
        abroad = [(c, w) for c, w in abroad_all
                  if youth[by_c[c][0][0]][2] in conts]
    else:
        abroad = abroad_all
    if home and abroad:
        pool = abroad if u_ab < prob_by_pot(ABROAD_P, pot) else home
    elif home:
        pool = home
    else:
        pool = abroad or abroad_all
    country = wpick(pool, u_cn)
    return wpick(by_c[country], u_cl)


def judge_u15(conn, m, year, key):
    """13세가 되는 해 1주차 — U-15 소속 표기만(AI 선수 행을 만들지 않음). 아들만."""
    rng = make_rng(key, "u15", m["id"])
    u_in, u_pick = rng.random(), rng.random()
    pot = child_potential(m)
    conn.execute("UPDATE family_members SET potential=? WHERE id=?", (pot, m["id"]))
    if u_in >= prob_by_pot(U15_PROB, pot):
        conn.execute("UPDATE family_members SET u15_year=-1 WHERE id=?", (m["id"],))
        return None
    cur = conn.cursor() if hasattr(conn, "cursor") else conn
    youth = _active_youth(cur)
    vt = pick_youth_team(cur, m, pot, set(youth), youth, u_pick, cw=country_weights(conn, m))   # [2026-12-19] 세계 전체
    if vt is None:
        conn.execute("UPDATE family_members SET u15_year=-1 WHERE id=?", (m["id"],))
        return None
    conn.execute("UPDATE family_members SET u15_team_id=?, u15_year=? WHERE id=?", (vt, year, m["id"]))
    _event(conn, year, JUDGE_WEEK, m["id"], "u15", str(vt))
    return vt


# ── [2026-12-20 신민용 확정] 국가대표 국적 고르기 — 선수가 되는 순간(유스 입단 / 유스 없이 성인 하부 리그 첫 진입) 한 번 ──
# 후보 = 실제 보유 국적만. 나라마다 점수를 더해 점수 비율로 뽑는다(가족 전용 난수 — 세계 난수 무관). 정해지면 평생 유지
# (세계 기록의 선수 국적 = 국가대표 나라; 이적·이사로 바뀌지 않고, 다시 진입 판정을 해도 처음 고른 나라를 쓴다).
#   직접 고른 대표 국적(가족 창에서 사용자가 고른 경우만) +5 · 들어간 팀 나라(유스팀 / 성인 하부 리그 첫 팀) +3 ·
#   사는 나라 +2 · 혈통: 부모마다 그 국적을 가졌으면 +1(가문 쪽 부모의 보유 국적 · 다른 쪽 부모 = 배우자 국적 —
#   조부모는 부모에게 국적이 이어졌을 때만 간접 반영) ·
#   대표팀 경쟁력(잠재력 기준, 나라마다 따로 판정): 후보 중 가장 강한 대표팀에서도 주전급(잠재력 ≥ 그 나라 선수 상위 11명
#   평균 OVR) +2 / 그보다 약한 대표팀에서 뽑힐 만함(잠재력 ≥ 그 나라 23번째 선수 OVR) +1.
NT_PICK_W = {"user": 5.0, "team": 3.0, "res": 2.0, "parent": 1.0, "strong": 2.0, "weak": 1.0}
NT_STARTERS, NT_SQUAD = 11, 23


def _nt_levels(conn, nat):
    """그 나라 대표팀 수준 — (상위 11명 평균 OVR, 23번째 OVR). 선수가 모자라면 있는 만큼(없으면 0)."""
    try:
        ovrs = [int(r[0] or 0) for r in conn.execute(
            "SELECT ovr FROM ai_players WHERE nationality=? ORDER BY ovr DESC LIMIT ?", (nat, NT_SQUAD))]
    except Exception:
        ovrs = []
    if not ovrs:
        return 0.0, 0
    st = ovrs[:NT_STARTERS]
    return sum(st) / len(st), (ovrs[NT_SQUAD - 1] if len(ovrs) >= NT_SQUAD else ovrs[-1])


def nt_nat_scores(conn, m, team_country=None, pot=None):
    """국가대표 국적 후보별 (점수, 항목 내역) — {나라: (점수, {항목: 점수})}. 보유 국적이 없으면 {}."""
    hn = held_nats(conn, m)
    if not hn:
        return {}
    res = residence(conn, m)
    par = _row(conn, "SELECT * FROM family_members WHERE id=?", (m.get("lineage_parent_id"),)) \
        if m.get("lineage_parent_id") else None
    par_nats = set(held_nats(conn, par)) if par else set()
    other_parent = (par.get("spouse_nat") or "") if par else ""
    levels = {n: _nt_levels(conn, n) for n in hn} if (pot is not None and len(hn) > 1) else {}
    strongest = max(hn, key=lambda n: (levels[n][0], -hn.index(n))) if levels else None
    out = {}
    for n in hn:
        parts = {}
        if int(m.get("rep_nat_user") or 0) and m.get("rep_nat") == n:
            parts["user"] = NT_PICK_W["user"]
        if team_country and _mil(team_country) == n:
            parts["team"] = NT_PICK_W["team"]
        if res == n:
            parts["res"] = NT_PICK_W["res"]
        pc = (n in par_nats) + (other_parent == n)
        if pc:
            parts["parent"] = NT_PICK_W["parent"] * pc
        if levels:
            avg11, sq = levels[n]
            if n == strongest and avg11 > 0 and pot >= avg11:
                parts["strong"] = NT_PICK_W["strong"]
            elif n != strongest and sq > 0 and pot >= sq:
                parts["weak"] = NT_PICK_W["weak"]
        out[n] = (sum(parts.values()), parts)
    return out


def pick_nt_nationality(conn, m, key, team_country=None, pot=None, year=None):
    """국가대표 국적 하나 — 이미 정했으면(사건 기록 'nt_nat') 그 나라 그대로(재추첨 없음). 후보가 하나면 그 나라.
    점수가 모두 0이면 첫 보유 국적. 정하면 사건 기록을 남긴다. 반환: 나라 이름(보유 국적이 없으면 own_nat)."""
    r = conn.execute("SELECT detail FROM family_events WHERE member_id=? AND kind='nt_nat' ORDER BY id DESC LIMIT 1",
                     (m["id"],)).fetchone()
    hn = held_nats(conn, m)
    if r and r[0] and r[0] in hn:
        return r[0]
    if not hn:
        return own_nat(conn, m)
    if len(hn) == 1:
        nat = hn[0]
    else:
        sc = nt_nat_scores(conn, m, team_country, pot)
        tot = sum(v[0] for v in sc.values())
        if tot <= 0:
            nat = hn[0]
        else:
            x = make_rng(key, "ntnat", m["id"]).random() * tot
            nat = hn[-1]
            for n in hn:
                x -= sc[n][0]
                if x < 0:
                    nat = n
                    break
    if year is None:
        try:
            year = _now(conn)[0]
        except Exception:
            year = 0
    _event(conn, year, 0, m["id"], "nt_nat", nat)
    return nat


def youth_entry(cur, year, first_new_id):
    """[virtual_youth.sa_intake 끝에서 호출] 이번 오프시즌(year = 끝난 시즌)에 새로 만든 15세 유스 신인 중 하나를
    그 자리에서 가문 아들로 바꾼다 — 행을 새로 만들지도 지우지도 않으므로 세계 인원 불변. 아들이 없거나 판정에서
    떨어지면 아무것도 바꾸지 않는다. 전용 난수만 쓴다(게임 난수 무소비). 반환: 바꾼 인원."""
    conn = cur.connection if hasattr(cur, "connection") else cur
    try:
        if not conn.execute("SELECT 1 FROM family_members WHERE is_player=0 LIMIT 1").fetchone():
            return 0
    except Exception:
        return 0
    key = family_key(conn)
    season = year + 1                                     # 새 시즌(나이는 이미 새 시즌 나이)
    sons = _rows(conn, """SELECT * FROM family_members WHERE is_player=0 AND sex='M' AND ai_player_id IS NULL
                          AND COALESCE(career_status,'child') IN ('child','entry_wait')
                          AND ? - birth_year BETWEEN ? AND ? ORDER BY birth_year, id""",
                 (season, ENTRY_AGE, ENTRY_LAST_AGE))
    if not sons:
        return 0
    new_rows = _rows(conn, """SELECT id, team_id, ovr, age, potential_ovr FROM ai_players
                              WHERE id >= ? AND creation_source='virtual_youth' ORDER BY id""", (first_new_id,))
    youth = _active_youth(cur)
    free = {}
    for r in new_rows:
        if r["team_id"] in youth:
            free.setdefault(r["team_id"], []).append(r)
    done = 0
    for m in sons:
        age = season - int(m["birth_year"])
        rng = make_rng(key, "entry", m["id"])
        u_in, u_pick = rng.random(), rng.random()
        pot = child_potential(m)
        if m.get("career_status") != "entry_wait":
            if u_in >= prob_by_pot(ENTRY_PROB, pot):
                conn.execute("UPDATE family_members SET career_status='not_entered', potential=? WHERE id=?",
                             (pot, m["id"]))
                _event(conn, season, 0, m["id"], "entry_fail", str(pot))
                continue
        # [2026-12-19] 세계의 모든 유스팀(이번 신인 자리가 남은 팀) — 적합도 × 나라 가중
        cands = {v for v in free if free[v]}
        vt = pick_youth_team(cur, m, pot, cands, youth, u_pick, prefer=m.get("u15_team_id"),
                             cw=country_weights(conn, m))
        nat = None
        if vt:
            # [2026-12-20] 국가대표 국적 = 점수 비율 추첨(들어간 유스팀 나라 +3 등) — pick_nt_nationality
            nat = pick_nt_nationality(conn, m, key, team_country=youth[vt][1], pot=pot, year=season)
        if vt is None:
            st = "entry_wait" if age < ENTRY_LAST_AGE else "not_entered"
            conn.execute("UPDATE family_members SET career_status=?, potential=? WHERE id=?", (st, pot, m["id"]))
            _event(conn, season, 0, m["id"], "entry_no_slot", st)
            continue
        row = free[vt].pop(0)
        new_pot = max(int(row["ovr"] or 0) + 1, pot)
        conn.execute("""UPDATE ai_players SET age=?, potential_ovr=?, nationality=?, true_nationality=?
                        WHERE id=?""", (age, min(99, new_pot), nat, nat, row["id"]))
        # [2026-12-19] 이름 = 사용자가 지은 이름, 없으면 가족 코드(FAMILY01) — AI 코드로 바뀌지 않게
        conn.execute("INSERT OR REPLACE INTO ai_player_custom_names(player_id, custom_name) VALUES(?,?)",
                     (row["id"], default_name(conn, m)))
        conn.execute("""UPDATE family_members SET ai_player_id=?, career_status='youth', rep_nat=?, potential=?
                        WHERE id=?""", (row["id"], nat, pot, m["id"]))
        _event(conn, season, 0, m["id"], "youth_entry",
               f"vt={vt}|pid={row['id']}|replaced_age={row['age']}|replaced_pot={row['potential_ovr']}|pot={new_pot}")
        done += 1
    return done


def senior_entry(cur, year):
    """[2026-12-19 신설 — ai_lifecycle.run_ai_offseason, 유스 개편 pre_market 뒤에서 호출] 유스에 못 간 18~21세 아들이
    성인 하부 리그로 — 이번 오프시즌 은퇴 대체 신인(retire_repl, created_year=year) 한 명을 그 자리에서 가문 아들로 바꾼다
    (행을 새로 만들거나 지우지 않으므로 세계 인원 불변). 나라: 사는 나라 → 보유 국적 나라(내 국적 먼저). 부수: 그 나라
    맨 아래(최대 7부)부터 위로, 잠재력이 그 부수 신인 잠재력 중앙값 이상이면 한 칸씩 올라간다. 외국인 자리면 원래 외국인
    신인만 바꾼다(쿼터 불변). 군팀·가상 유스·내 소속팀 제외. 전용 난수만. 반환: 바꾼 인원."""
    conn = cur.connection if hasattr(cur, "connection") else cur
    try:
        if not conn.execute("SELECT 1 FROM family_members WHERE is_player=0 LIMIT 1").fetchone():
            return 0
    except Exception:
        return 0
    key = family_key(conn)
    season = year + 1
    sons = _rows(conn, """SELECT * FROM family_members WHERE is_player=0 AND sex='M' AND ai_player_id IS NULL
                          AND manager_id IS NULL AND COALESCE(career_status,'child') IN ('child','not_entered')
                          AND ? - birth_year BETWEEN ? AND ? ORDER BY birth_year, id""",
                 (season, SENIOR_AGE_MIN, SENIOR_AGE_MAX))
    if not sons:
        return 0
    try:
        from constants import MILITARY_COUNTRY as _MC
    except Exception:
        _MC = "군대"
    r = conn.execute("SELECT current_team_id FROM my_player WHERE id=1").fetchone()
    my_team = r[0] if r else None
    linked = {x[0] for x in conn.execute("SELECT ai_player_id FROM family_members WHERE ai_player_id IS NOT NULL")}
    rows = _rows(conn, """SELECT p.id, p.team_id, p.ovr, p.age, p.potential_ovr, p.nationality,
                                 COALESCE(p.quota_local_country,'') AS qlc, t.current_tier AS tier, cn.name AS country
                          FROM ai_players p JOIN teams t ON t.id=p.team_id JOIN countries cn ON cn.id=t.country_id
                          WHERE p.creation_source='retire_repl' AND p.created_year=?
                          AND COALESCE(t.classification_status,'')!='VIRTUAL_YOUTH' ORDER BY p.id""", (year,))
    by_c = {}
    for x in rows:
        if x["country"] == _MC or x["team_id"] == my_team or x["id"] in linked or not x["tier"] \
                or int(x["tier"]) > SENIOR_MAX_TIER:
            continue
        by_c.setdefault(x["country"], []).append(x)
    taken = set()
    done = 0
    for m in sons:
        age = season - int(m["birth_year"])
        rng = make_rng(key, "senior", m["id"], season)
        u_in, _u_pick = rng.random(), rng.random()
        pot = child_potential(m)
        if u_in >= prob_by_pot(SENIOR_PROB, pot):
            continue
        hn = held_nats(conn, m)
        mine = own_nat(conn, m)
        order = []
        for c in [residence(conn, m), mine] + hn:
            if c and c not in order:
                order.append(c)
        pick, nat = None, None
        for c in order:
            local = c in hn
            pool = [x for x in by_c.get(c, []) if x["id"] not in taken
                    and (local or (x["qlc"] or x["nationality"]) != c)]
            if not pool:
                continue
            allt = by_c[c]
            tiers = sorted({int(x["tier"]) for x in pool}, reverse=True)      # 맨 아래부터
            T = tiers[0]
            for t in tiers[1:]:
                pots = sorted(int(x["potential_ovr"] or 0) for x in allt if int(x["tier"]) == t)
                if pots and pot >= pots[len(pots) // 2]:
                    T = t
                else:
                    break
            cand = sorted((x for x in pool if int(x["tier"]) == T),
                          key=lambda x: (abs(int(x["potential_ovr"] or 0) - pot), x["id"]))
            pick, nat = cand[0], pick_nt_nationality(conn, m, key, team_country=c, pot=pot, year=season)   # [2026-12-20] 점수 비율 추첨
            break
        if pick is None:
            continue
        taken.add(pick["id"])
        new_pot = max(int(pick["ovr"] or 0) + 1, pot)
        conn.execute("""UPDATE ai_players SET age=?, potential_ovr=?, nationality=?, true_nationality=?,
                        quota_local_country='' WHERE id=?""", (age, min(99, new_pot), nat, nat, pick["id"]))
        conn.execute("INSERT OR REPLACE INTO ai_player_custom_names(player_id, custom_name) VALUES(?,?)",
                     (pick["id"], default_name(conn, m)))        # [2026-12-19] 없으면 가족 코드(FAMILY01)
        conn.execute("""UPDATE family_members SET ai_player_id=?, career_status='player',
                        rep_nat=?, potential=? WHERE id=?""", (pick["id"], nat, pot, m["id"]))
        _event(conn, season, 0, m["id"], "senior_entry",
               f"pid={pick['id']}|team={pick['team_id']}|country={pick['country']}|tier={pick['tier']}|"
               f"replaced_age={pick['age']}|replaced_pot={pick['potential_ovr']}|pot={new_pot}")
        done += 1
    return done


# ── 5단계: 22세 진로 · 유스 감독 진입(비선출 신규 1:1 대체) · 선수 은퇴 후 지도자 가산 · 연결 동기화 ─────────────
CAREER_AGE = 22
# [2026-12-20 신민용 요청: "축구에 감독이든 선수든 안 할 확률을 1%로"] 22세 진로 = 지도자 99% / 축구 밖 1%
#   (축구 밖 1% = 구단 관계자 0.5 · 일반인 0.5). 예전: 지도자 23.3% × 지휘 재능 배율(평균 약 20%) · 관계자 10% · 일반인 나머지.
#   지휘 재능 배율(COACH_MULT)은 이제 진로 확률에 쓰지 않는다 — 은퇴 선수 지도자 가중(explayer_mult)에만 쓴다.
CAREER_NONFOOT_P = 0.01
STAFF_SHARE_OF_NONFOOT = 0.5
COACH_MULT = ((0.99, 2.5), (0.90, 1.5), (0.50, 1.0), (0.0, 0.6))   # 지휘 재능 백분위 하한별
STAFF_LABEL = "구단 관계자"
CIVIL_LABEL = "일반인"
COACH_MISSED_LABEL = "지도자 지망(미임용)"
YOUTH_COACH_MIN_AGE = 26      # [2026-12-19 확정] 가문 지도자 유스 감독 첫 진입 하한(일반 AI 비선출 신규는 34세 그대로)
MANAGER_MIN_AGE = 30          # [2026-12-19 확정] 가문 출신 1군 감독 승격 하한(만 나이 = 연도 − 출생 연도)


def coach_mult(coach_z):
    u = _ND.cdf(coach_z or 0.0)
    for lo, k in COACH_MULT:
        if u >= lo:
            return k
    return 1.0


def judge_career(conn, m, year, key):
    """22세가 되는 해 1주차 — 딸·선수 미진입 아들. 지도자(유스 감독 대기) / 구단 관계자 / 일반인. 대표 국적도 이때."""
    rng = make_rng(key, "career", m["id"])
    u = rng.random()
    order, _res = candidate_countries(conn, m)          # 사는 나라가 보유 국적이면 그 나라, 아니면 첫 보유 국적
    rep_nat = m.get("rep_nat") or (order[0] if order else m.get("nat1"))
    pc = 1.0 - CAREER_NONFOOT_P
    if u < pc:
        st, label = "coach_wait", None
    elif u < pc + CAREER_NONFOOT_P * STAFF_SHARE_OF_NONFOOT:
        st, label = "staff", STAFF_LABEL
    else:
        st, label = "civilian", CIVIL_LABEL
    conn.execute("UPDATE family_members SET career_status=?, job_label=?, rep_nat=? WHERE id=?",
                 (st, label, rep_nat, m["id"]))
    fix_residence(conn, m)                                # [2026-12-19] 이때 부모의 사는 나라로 고정
    _event(conn, year, JUDGE_WEEK, m["id"], "career", st)


# [2026-12-20 신민용 확정 — 가문 지도자 진입 경로 2개] 선수 경력 없는 가문 지도자 대기자는 유스 감독(26세~)과 수석코치(28세~)
# 두 곳의 "비선출 신규" 자리에 1:1로 들어간다(감독·수석·유스 감독 수 그대로 — 그 자리에 원래 생길 사람을 대신할 뿐).
# 1군 감독 직행은 없다(비선출은 수석 경력을 거쳐 감독 후보, 30세부터 — MANAGER_MIN_AGE, 지휘 재능 상위 10% 28세·1% 26세 —
# FAMILY_EARLY_MANAGER_AGE). 안전장치 두 가지:
#   ① 재능에 맞는 첫 자리 — 지휘 재능 백분위를 지금 현직 코치(수석·유스 감독) 코치 능력 분포에 대 본 '기대 코치 능력'이
#      그 자리 기대 코치 능력보다 FAMILY_COACH_FIT_GAP(무직 수석 재취업과 같은 15) 넘게 낮으면 그 자리는 못 받는다
#      (낮은 자리는 받을 수 있다 — 보통 재능은 하위 리그·유스에서 시작, 상위 재능만 처음부터 높은 자리).
#   ② 나라별 상한 — 한 오프시즌에 그 나라 비선출 신규 자리(유스 감독 + 수석 합산)의 절반(내림)까지만 가문에 준다.
#      자리는 수석 → 유스 순서로 하나씩 생기므로 "지금까지 본 자리 수 × 0.5(내림)"을 넘지 않게 그때그때 막는다
#      → 최종 가문 수 ≤ 합계 × 0.5(내림)이 항상 지켜진다(앞쪽 자리에서는 조금 더 보수적).
ASSISTANT_COACH_MIN_AGE = 28
FAMILY_COACH_CAP_SHARE = 0.5
FAMILY_COACH_FIT_GAP = 15.0
# [2026-12-20 신민용 확정 (다)] ① 보유 국적 나라 자리 — 대표 국적 나라만이 아니라 보유 국적(아버지 쪽·어머니 쪽) 어느 나라의
#   비선출 신규 자리에도 들어갈 수 있다(그 나라 국적 보유자 — 감독 행 국적 = 그 나라). 같은 오프시즌에 한 사람은 한 자리만.
#   대표 국적 나라 자리에서는 대표 국적이 그 나라인 사람이 먼저, 그다음 기다린 순(나이 많은 순).
# ② 가문 몫 3년 단위 누적 — 3년 묶음(연도 // 3 — 예: 2040~2042) 안에서 못 쓴 몫은 다음 해로 넘어가고, 묶음이 끝나면 정산
#   (새 묶음은 0부터). 그 나라 가문 몫 = (이번 묶음에서 지금까지 본 비선출 신규 자리 합계 × 0.5, 내림) − 이번 묶음 앞 해들에
#   가문이 받은 수 → 작은 나라도 3년에 한 번쯤은 자리가 생기고, 어느 묶음도 가문 ≤ 50%.
#   몫이 있어도 재능에 맞는 대기자가 없으면 채용하지 않는다(몫은 실제로 채용한 나라에서만 줄어든다). 연도별 기록 =
#   family_coach_quota 표(같은 연도를 다시 처리하면 그해 기록을 지우고 처음부터).
FAMILY_COACH_CAP_YEARS = 3
_COACH_CAP = {"key": None, "nat": {}, "pool": None, "prev": None, "cleared": False}


def coach_cap_reset(year=None):
    """[assistant_coach.offseason_pass 맨 앞] 이번 오프시즌 나라별 상한 계산을 처음부터 — 같은 연도를 다시 처리해도 같게."""
    _COACH_CAP["key"] = None if year is None else int(year)
    _COACH_CAP["nat"] = {}
    _COACH_CAP["pool"] = None
    _COACH_CAP["prev"] = None
    _COACH_CAP["cleared"] = False


def _cap_state(year, conn=None):
    if _COACH_CAP["key"] != int(year):
        coach_cap_reset(year)
    if conn is not None and not _COACH_CAP["cleared"]:
        _COACH_CAP["cleared"] = True
        try:                                              # 이번 연도(와 그 뒤 — 예전 세이브로 돌아간 경우) 기록은 새로
            conn.execute("DELETE FROM family_coach_quota WHERE year >= ? OR year < ?", (int(year), int(year) - 10))
        except Exception:
            pass
    return _COACH_CAP


def coach_quota_block_start(year):
    """3년 묶음의 첫 해(연도 // 3 × 3) — 2040·2041·2042 → 2040."""
    return int(year) // FAMILY_COACH_CAP_YEARS * FAMILY_COACH_CAP_YEARS


def _prev_quota(conn, st, nat, year):
    """이번 3년 묶음에서 올해 앞 해들의 (자리 합계, 가문이 받은 수) — 묶음 첫 해이거나 기록이 없으면 (0, 0)."""
    if st.get("prev") is None:
        st["prev"] = {}
        if conn is not None and int(year) > coach_quota_block_start(year):
            try:
                for n, a, b in conn.execute("""SELECT nat, SUM(seats), SUM(taken) FROM family_coach_quota
                                               WHERE year BETWEEN ? AND ? GROUP BY nat""",
                                            (coach_quota_block_start(year), int(year) - 1)):
                    st["prev"][n] = (int(a or 0), int(b or 0))
            except Exception:
                pass
    return st["prev"].get(nat, (0, 0))


def _save_quota(conn, year, nat, cnt):
    if conn is None:
        return
    try:
        conn.execute("INSERT OR REPLACE INTO family_coach_quota(year, nat, seats, taken) VALUES(?,?,?,?)",
                     (int(year), nat, int(cnt[0]), int(cnt[1])))
    except Exception:
        pass


def family_coach_allowance(conn, nat, year, st=None):
    """지금 그 나라 가문 몫(이번 오프시즌에 지금까지 본 자리 기준) — 이번 3년 묶음 누적 자리 × 0.5(내림) − 묶음 앞 해들에 받은 수."""
    st = st if st is not None else _cap_state(year, conn)
    cnt = st["nat"].get(nat, [0, 0])
    ps, pt = _prev_quota(conn, st, nat, year)
    return int((ps + cnt[0]) * FAMILY_COACH_CAP_SHARE) - pt


def expected_coach_ability(conn, coach_z, st=None):
    """지휘 재능 z → 기대 코치 능력 = 현직 코치(수석·유스 감독) 코치 능력 분포에서 같은 백분위의 값."""
    st = st if st is not None else {"pool": None}
    if st.get("pool") is None:
        try:
            st["pool"] = sorted(int(r[0] or 0) for r in conn.execute(
                "SELECT assistant_ability FROM managers WHERE retired=0 AND status IN ('assistant','youth')"))
        except Exception:
            st["pool"] = []
    pool = st["pool"]
    if not pool:
        return None
    u = _ND.cdf(coach_z or 0.0)
    return pool[min(len(pool) - 1, max(0, int(u * len(pool))))]


def coach_fits(conn, m, req, st=None):
    """① 재능에 맞는 자리인가 — 자리 기대 코치 능력(assistant_coach.coach_center(req)) − 기대 코치 능력 ≤ 15."""
    if req is None:
        return True
    e = expected_coach_ability(conn, m.get("coach_z"), st)
    if e is None:
        return True
    from manager.assistant_coach import coach_center
    return coach_center(req) - e <= FAMILY_COACH_FIT_GAP


def _take_family_coach(conn, nat, year, taken, min_age, req):
    """비선출 신규 자리 하나 — 몫 계산에 이 자리를 세고, 들어갈 수 있는 대기자(그 나라 국적 보유·나이 min_age~신인 감독
    상한·재능 적합)를 대표 국적이 그 나라인 사람 먼저, 그다음 가장 나이 많은 사람부터(기다린 순) 한 명 돌려준다.
    없거나 몫(3년 묶음 누적 50%)에 걸리면 None. 게임 난수를 쓰지 않는다."""
    from constants import MANAGER_ROOKIE_AGE_MAX
    st = _cap_state(year, conn)
    cnt = st["nat"].setdefault(nat, [0, 0])           # [이번 오프시즌 그 나라 비선출 신규 자리 수, 가문이 받은 수]
    cnt[0] += 1
    _save_quota(conn, year, nat, cnt)
    if cnt[1] + 1 > family_coach_allowance(conn, nat, year, st):
        return None
    try:
        rows = _rows(conn, """SELECT * FROM family_members WHERE career_status='coach_wait' AND (nat1=? OR nat2=?)
                              AND manager_id IS NULL AND ? - birth_year BETWEEN ? AND ?
                              ORDER BY CASE WHEN rep_nat=? THEN 0 ELSE 1 END, birth_year, id""",
                     (nat, nat, int(year), int(min_age), MANAGER_ROOKIE_AGE_MAX, nat))
    except Exception:
        return None
    for m in rows:
        if (taken is None or m["id"] not in taken) and coach_fits(conn, m, req, st):
            cnt[1] += 1
            _save_quota(conn, year, nat, cnt)
            return m
    return None


def take_youth_coach(conn, nat, year, taken=None, req=None):
    """[youth_coach._fill_one — 비선출 신규를 만들 자리에서 호출] 그 나라 유스 감독 자리에 들어갈 가문 지도자 대기자
    (YOUTH_COACH_MIN_AGE~신인 감독 상한) 한 명 또는 None. 1:1 대체 — 감독 수 그대로. req = 그 자리 요구 능력(재능 적합)."""
    return _take_family_coach(conn, nat, year, taken, YOUTH_COACH_MIN_AGE, req)


def take_assistant_coach(conn, nat, year, taken=None, req=None):
    """[2026-12-20 신설 — assistant_coach 빈 수석 자리의 비선출 신규에서 호출, 클럽 수석 자리만] 가문 지도자 대기자
    (ASSISTANT_COACH_MIN_AGE~신인 감독 상한) 한 명 또는 None. 1:1 대체 — 수석 수 그대로. req = 그 자리 코치 능력 기준."""
    return _take_family_coach(conn, nat, year, taken, ASSISTANT_COACH_MIN_AGE, req)


def count_coach_slot(nat, year, conn=None):
    """가문이 받을 수 없는 비선출 신규 자리(대표팀·U-23 수석)도 나라별 합계에는 센다(몫 = 유스 + 수석 전체의 절반).
    conn을 넘기면 3년 묶음 누적 기록에도 남긴다."""
    st = _cap_state(year, conn)
    cnt = st["nat"].setdefault(nat, [0, 0])
    cnt[0] += 1
    _save_quota(conn, year, nat, cnt)


def rookie_ability_family(rng, req, coach_z):
    """manager_ability._rookie_ability와 같은 식 — 재능 꼬리 추첨(천재·수재·유망)에 넣는 난수만 지휘 재능 z의
    상위 확률(1 − Φ(z))로 바꾼다. 원래 난수는 같은 자리에서 한 번 뽑아 버린다."""
    from constants import (MANAGER_ROOKIE_ABILITY_RANGE, MANAGER_ROOKIE_ABILITY_OFFSET, MANAGER_ROOKIE_ABILITY_SD,
                           MANAGER_ROOKIE_TALENT_TIERS)
    lo, hi = MANAGER_ROOKIE_ABILITY_RANGE
    v = float(req) + rng.gauss(MANAGER_ROOKIE_ABILITY_OFFSET, MANAGER_ROOKIE_ABILITY_SD)
    rng.random()
    x = 1.0 - _ND.cdf(coach_z or 0.0)
    acc = 0.0
    for p, a, b in MANAGER_ROOKIE_TALENT_TIERS:
        acc += p
        if x < acc:
            v += rng.uniform(a, b)
            break
    return int(max(lo, min(hi, round(v))))


def pick_tier_family(rng, tiers, coach_z):
    """manager_ability._pick_tier와 같은 난수 자리(random 1회 + 걸리면 uniform 1회) — 뽑는 칸만 지휘 재능으로."""
    rng.random()
    x = 1.0 - _ND.cdf(coach_z or 0.0)
    acc = 0.0
    for p, lo, hi in tiers:
        acc += p
        if x < acc:
            return rng.uniform(lo, hi)
    return None


# [2026-12-20 신민용 요청: "30세 전에도 딸이 뛰어나면 감독을 할 수는 있게 — 5부·7부 같은 곳에서도"] 지휘 재능이 뛰어난
#   가문 지도자는 30세 전에도 1군 감독 후보가 된다. (지휘 재능 백분위 하한, 1군 감독이 될 수 있는 나이) — 위에서부터 첫 칸.
#   상위 1% → 26세 · 상위 10% → 28세 · 나머지 30세(MANAGER_MIN_AGE). 리그 등급 제한은 따로 두지 않는다 — 승격·선임 경로가
#   이미 감독 능력 ↔ 자리 요구 능력으로 맞추므로(다른 구단 신인 자리는 ±10) 능력에 맞는 부(5부·7부 등)에서 시작한다.
#   1군 감독 직행 금지는 그대로(유스 감독·수석을 거친 사람만 이 경로들의 후보).
FAMILY_EARLY_MANAGER_AGE = ((0.99, 26), (0.90, 28))


def family_manager_min_age(coach_z):
    """지휘 재능 z → 1군 감독이 될 수 있는 최소 나이(만 나이 = 연도 − 출생 연도)."""
    u = _ND.cdf(coach_z or 0.0)
    for lo, age in FAMILY_EARLY_MANAGER_AGE:
        if u >= lo:
            return age
    return MANAGER_MIN_AGE


def young_family_managers(conn, year):
    """[assistant_coach.MarketCtx] 가문 출신 지도자(감독 행) 중 이번 시장 연도에 아직 1군 감독이 될 수 없는 나이
    (family_manager_min_age — 보통 30세, 지휘 재능 상위 10% 28세·상위 1% 26세)인 감독 id 집합 —
    1군 감독 승격(수석 내부 승격·유스 내부 승격·다른 구단 신인 자리) 후보에서 뺀다. 가족이 없으면 빈 집합."""
    try:
        return {int(r[0]) for r in conn.execute(
            """SELECT m.id, m.birth_year, f.coach_z FROM family_members f JOIN managers m ON m.id=f.manager_id
               WHERE f.is_player=0 AND ? - m.birth_year < ?""", (int(year), MANAGER_MIN_AGE))
            if int(year) - int(r[1]) < family_manager_min_age(r[2])}
    except Exception:
        return set()


def link_new_coaches(conn, year, pairs):
    """pairs: [(가족 행, 새 감독 id)] — 가족 쪽에 감독 id·상태를 기록하고, 이름(지정 이름 또는 가족 코드)을 감독 이름 표로 옮긴다."""
    for m, mid in pairs:
        conn.execute("UPDATE family_members SET manager_id=?, career_status='coach' WHERE id=?", (mid, m["id"]))
        # [2026-12-20] 보유 국적 나라 자리로 들어갔으면 대표 국적도 그 나라로(감독 행 국적 = 그 자리 나라)
        conn.execute("""UPDATE family_members SET rep_nat=COALESCE((SELECT x.nationality FROM managers x WHERE x.id=?
                        AND x.nationality IN (family_members.nat1, family_members.nat2)), rep_nat) WHERE id=?""",
                     (mid, m["id"]))
        conn.execute("""INSERT INTO manager_custom_names(manager_id, custom_name) VALUES(?,?)
                        ON CONFLICT(manager_id) DO UPDATE SET custom_name=excluded.custom_name""",
                     (mid, default_name(conn, m)))               # [2026-12-19] 없으면 가족 코드(FAMILY01)
        _event(conn, int(year) + 1, 0, m["id"], "coach_entry", str(mid))


_EXP_MULT = {}


def refresh_explayer_mult(conn):
    """[은퇴 선수 풀을 만들 때 호출 — ai_lifecycle·youth_coach의 _explayer_pool] 가문 출신 선수 id → 지휘 재능 배율
    (coach_mult 표: 상위 1% ×2.5 · 1~10% ×1.5 · 10~50% ×1.0 · 하위 50% ×0.6). 가족이 없으면 빈 표."""
    _EXP_MULT.clear()
    try:
        for r in conn.execute("SELECT ai_player_id, coach_z FROM family_members WHERE ai_player_id IS NOT NULL"):
            _EXP_MULT[int(r[0])] = coach_mult(r[1])
    except Exception:
        pass


def explayer_mult(pid):
    """은퇴 선수 감독·유스 감독 뽑기 가중치에 곱하는 값 — 가문 출신이 아니면 1.0(곱해도 값·난수 소비 그대로)."""
    return _EXP_MULT.get(int(pid), 1.0) if _EXP_MULT else 1.0


def _meta_get(conn, k):
    r = conn.execute("SELECT v FROM family_meta WHERE k=?", (k,)).fetchone()
    return None if r is None or r[0] is None else int(r[0])


def _link_managers(conn):
    """[2026-12-20 성능 — 신민용 요청 "딜레이 최적화"] 선수 출신 감독 연결 — 가족 선수(감독 연결 전)마다
    managers.from_player_id가 그 선수인 감독 중 id가 가장 작은 사람을 연결한다(예전 UPDATE … ORDER BY m.id LIMIT 1과
    같은 결과). 예전 식은 매주 가족 선수 한 명마다 감독 표(색인 없음, 2.7만 행+)를 두 번씩 훑어 가족이 커질수록
    느려졌다(가족 선수 30명 ≈ 주당 26ms). 지금은
      · 찾을 선수 묶음이 지난번과 같으면 지난번에 본 감독 id(mgr_hi) 뒤에 새로 생긴 감독만 본다(기본키 범위 — 거의 0ms).
        from_player_id는 감독 행을 만들 때만 정해지고 바뀌지 않으며 감독 행은 지우지 않으므로 빠지는 연결이 없다.
      · 묶음이 바뀌었거나(새 가족 선수·연결 완료) 처음·다른 가문·감독 수가 줄었으면 한 번에 전부 훑는다(IN 목록 1회).
    본 범위는 family_meta(mgr_hi · mgr_sig · mgr_key)에 둔다 — 세이브와 같이 저장되므로 불러와도 맞다."""
    want = {}
    for fid, ai in conn.execute("SELECT id, ai_player_id FROM family_members WHERE manager_id IS NULL "
                                "AND ai_player_id IS NOT NULL ORDER BY id").fetchall():
        want.setdefault(int(ai), []).append(int(fid))
    top = int(conn.execute("SELECT COALESCE(MAX(id), 0) FROM managers").fetchone()[0] or 0)

    def sig_of(ids):
        return zlib.crc32(",".join(str(x) for x in sorted(ids)).encode("ascii"))
    key = family_key(conn) or 0
    hi, old_sig, old_key = _meta_get(conn, "mgr_hi"), _meta_get(conn, "mgr_sig"), _meta_get(conn, "mgr_key")
    full = hi is None or old_key != key or old_sig != sig_of(want) or hi > top
    lo = 0 if full else hi
    if want and top > lo:
        ids = list(want)
        found = {}
        for k in range(0, len(ids), 500):
            part = ids[k:k + 500]
            for fp, mid in conn.execute(f"SELECT from_player_id, MIN(id) FROM managers WHERE id > ? AND from_player_id "
                                        f"IN ({','.join('?' * len(part))}) GROUP BY from_player_id", [lo] + part):
                found[int(fp)] = int(mid)
        for ai, mid in found.items():
            for fid in want.pop(ai, ()):
                conn.execute("UPDATE family_members SET manager_id=? WHERE id=? AND manager_id IS NULL", (mid, fid))
    new = {"mgr_hi": top, "mgr_sig": sig_of(want), "mgr_key": key}
    old = {"mgr_hi": hi, "mgr_sig": old_sig, "mgr_key": old_key}
    for k, v in new.items():
        if old[k] != v:
            conn.execute("INSERT OR REPLACE INTO family_meta(k, v) VALUES(?, ?)", (k, int(v)))


def sync_links(conn):
    """선수 출신 감독 연결·경력 상태 맞추기 — managers.from_player_id는 감독 행에 계속 남으므로(은퇴 선수 기록이
    정리돼도) 언제든 다시 연결할 수 있다. 상태: youth(가상 유스) / player / retired_player / coach."""
    _link_managers(conn)
    conn.execute("UPDATE family_members SET career_status='coach' WHERE manager_id IS NOT NULL "
                 "AND COALESCE(career_status,'')!='coach'")
    fill_family_names(conn)              # [2026-12-19] 이름 표가 비어 있으면 가족 코드(FAMILY01)
    for r in _rows(conn, """SELECT f.id, f.career_status, p.team_id, t.classification_status FROM family_members f
                            LEFT JOIN ai_players p ON p.id=f.ai_player_id LEFT JOIN teams t ON t.id=p.team_id
                            WHERE f.ai_player_id IS NOT NULL AND f.manager_id IS NULL"""):
        if r["team_id"] is None:
            st = ("retired_player" if conn.execute("SELECT 1 FROM ai_players WHERE id=(SELECT ai_player_id FROM "
                                                   "family_members WHERE id=?)", (r["id"],)).fetchone() is None
                  else "free_agent")
        else:
            st = "youth" if r["classification_status"] == "VIRTUAL_YOUTH" else "player"
        if st != r["career_status"]:
            conn.execute("UPDATE family_members SET career_status=? WHERE id=?", (st, r["id"]))


# ── 플레이어(2단계): 결혼·출산 시도·그만 낳기·출산 페널티 ───────────────────────────────────────────────
# 버튼 UI는 사양을 받은 뒤 만든다 — 지금은 아래 함수들이 테스트용 임시 진입점이다.
BIRTH_PENALTY_PER_CHILD = 1     # 아이 1명마다 −1(쌍둥이 −2 — 자리는 1명으로 세도 페널티는 아이 수대로) — talent_cap·스탯별 천장·현재 스탯 공통
STAT_FLOOR = 1.0
PLAYER_MARRY_MIN_AGE = 20


def apply_birth_penalty(conn, n, year, week, recalc=None):
    """출산 페널티(아이 n명). 현재 스탯·천장은 소수 유지(둘째 자리 반올림), talent_cap은 정수, OVR은 부상 감소와 같은
    재계산 식·상한. 처음 talent_cap(family_members.initial_talent_cap)과 재능 z는 건드리지 않는다.
    deliver()가 출산과 같은 트랜잭션에서 임신당 한 번만 부른다."""
    from constants import ALL_STATS
    p = _row(conn, "SELECT * FROM my_player WHERE id=1")
    if not p:
        return None
    d = BIRTH_PENALTY_PER_CHILD * int(n)
    upd = {}
    for s in ALL_STATS:
        if p.get(s) is not None:
            upd[s] = round(max(STAT_FLOOR, float(p[s]) - d), 2)
        if p.get(s + "_max") is not None:
            upd[s + "_max"] = round(max(STAT_FLOOR, float(p[s + "_max"]) - d), 2)
    old_cap = int(p.get("talent_cap") or 1)
    upd["talent_cap"] = max(1, old_cap - d)
    if recalc is None:
        from game_engine import _injury_recalc_ovr as recalc
    p2 = dict(p)
    p2.update(upd)
    upd["ovr"] = int(recalc(p2, {s: upd[s] for s in ALL_STATS if s in upd}))
    conn.execute("UPDATE my_player SET " + ",".join(f"{k}=?" for k in upd) + " WHERE id=1", list(upd.values()))
    rid = conn.execute("SELECT id FROM family_members WHERE is_player=1").fetchone()
    _event(conn, year, week, rid[0] if rid else None, "birth_penalty",
           f"-{d}|talent_cap {old_cap}->{upd['talent_cap']}|ovr {p.get('ovr')}->{upd['ovr']}")
    return upd


def _now(conn):
    try:
        r = conn.execute("SELECT current_year, current_week FROM season_state WHERE id=1").fetchone()
        if r:
            return int(r[0]), int(r[1])
    except Exception:
        pass
    r = conn.execute("SELECT current_year, current_week FROM my_player WHERE id=1").fetchone()
    return int(r[0]), int(r[1])


def can_afford_child(conn, m):
    """[자리만] 나중에 양육비를 넣으면 여기서 돈이 모자라면 False — 지금은 항상 통과."""
    return True


def _player_root(conn):
    ensure_player_root(conn)
    return _row(conn, "SELECT * FROM family_members WHERE is_player=1")


def player_birth_status(conn=None):
    """지금 출산 시도가 가능한지와 이유. reason: ok / not_married / not_week1 / already_tried /
    pregnant / stopped / full / too_old / money / no_player"""
    conn = _conn(conn)
    m = _player_root(conn)
    if not m:
        return {"ok": False, "reason": "no_player"}
    year, week = _now(conn)
    out = {"ok": False, "year": year, "week": week, "remaining": remaining_slots(conn, m)}
    pby = pregnant_birth_year(m)
    pend = conn.execute("SELECT COUNT(*) FROM family_pregnancies WHERE member_id=? AND delivered=0",
                        (m["id"],)).fetchone()[0]
    if m.get("married_year") is None:
        out["reason"] = "not_married"
    elif m.get("stop_births"):                            # [2026-12-19 확정] 결혼한 그 주(1주차)에 바로 시도 가능
        out["reason"] = "stopped"
    elif pend:
        out["reason"] = "pregnant"
    elif out["remaining"] <= 0:
        out["reason"] = "full"
    elif pby is not None and year - pby > PREG_LAST_AGE:
        out["reason"] = "too_old"
    # [2026-12-19 신민용 요청] 플레이어는 출산 다음 해 쉬는 규칙 없음 — 상한(MAX_CHILDREN)까지 매년 1주차에 원하는 만큼 시도
    # (후손 자동 출산의 "다음 해 건너뜀"은 그대로)
    elif m.get("last_attempt_year") == year:
        out["reason"] = "already_tried"
    elif week != JUDGE_WEEK:
        out["reason"] = "not_week1"
    elif not can_afford_child(conn, m):
        out["reason"] = "money"
    else:
        out["ok"], out["reason"] = True, "ok"
    return out


def player_marry_status(conn=None):
    """[6단계] 지금 결혼할 수 있는지와 이유(쓰기 없음) — player_marry가 같은 판정을 쓴다(규칙은 한 곳).
    reason: ok / no_player / already_married / too_young / military / not_week1"""
    conn = _conn(conn)
    m = _row(conn, "SELECT * FROM family_members WHERE is_player=1")
    if not m:
        return {"ok": False, "reason": "no_player"}
    if m.get("married_year") is not None:
        return {"ok": False, "reason": "already_married"}
    r = conn.execute("SELECT age FROM my_player WHERE id=1").fetchone()
    age = r[0] if r else None
    if age is None or int(age) < PLAYER_MARRY_MIN_AGE:
        return {"ok": False, "reason": "too_young", "age": age}
    if in_military(conn, m):                              # [2026-12-19] 군 복무 중에는 결혼할 수 없다
        return {"ok": False, "reason": "military", "age": age}
    _y, wk = _now(conn)
    if wk != JUDGE_WEEK:                                  # [2026-12-19 확정] 결혼은 매년 1주차에만
        return {"ok": False, "reason": "not_week1", "age": age}
    return {"ok": True, "reason": "ok", "age": age}


def player_marry(conn=None, spouse_nat=None, spouse_birth_year=None, spouse_given=None, spouse_surname=None):
    """플레이어 결혼(20세 이후, 한 번). 넘긴 항목은 그 값으로, 안 넘긴 항목은 후손과 같은 규칙으로 정한다."""
    conn = _conn(conn)
    m = _player_root(conn)
    if not m:
        return {"ok": False, "reason": "no_player"}
    st = player_marry_status(conn)
    if not st["ok"]:
        return {"ok": False, "reason": st["reason"]}
    year, week = _now(conn)
    make_spouse(conn, m, year, family_key(conn), week, nat=spouse_nat, birth_year=spouse_birth_year,
                given=spouse_given, surname=spouse_surname)
    conn.commit()
    return {"ok": True, "year": year, **{k: v for k, v in _row(conn, """SELECT spouse_given, spouse_surname, spouse_nat,
            spouse_birth_year FROM family_members WHERE id=?""", (m["id"],)).items()}}


def _league_nat(conn, m):
    """플레이어가 지금 뛰는 리그(소속팀)의 나라 — 군팀이면 대한민국. 팀이 없으면 사는 나라."""
    try:
        r = conn.execute("""SELECT cn.name FROM my_player p JOIN teams t ON t.id=p.current_team_id
                            JOIN countries cn ON cn.id=t.country_id WHERE p.id=1""").fetchone()
        if r and r[0]:
            return _mil(r[0])
    except Exception:
        pass
    return residence(conn, m)


# [2026-12-20 신민용 요청 — 결혼 후보 국적을 더 다양하게] 후보 자리 순서:
#   ① 내 고향(내 국적) ② 지금 뛰는 리그 나라(소속팀이 없거나 내 고향과 같으면 이 자리 없음) ③ 내 고향 한 명 더
#   ④ 대륙 주변국(내 고향과 같은 대륙 다른 나라 — 같은 지역(동아시아·이베리아 등) ×3, 큰 나라(FIFA 순위 높을수록)가 잘 나옴)
#   ⑤ 상황에 따라 먼 나라(내 고향 대륙이 아닌 곳 전부) — 후보를 열 때마다 50%.
#   → 후보 3~5명(리그 자리 없음 + 먼 나라 없음 = 3명). 나이는 후보마다 SPOUSE_AGE_DIFF_BANDS.
SPOUSE_CAND_FAR_P = 0.50
# [2026-12-23 신민용 요청 — "유럽인일 때 아시아·아프리카가 아예 안 뜬다. 베트남 사람이 잉글랜드 사람을 만나기는 어려워도 반대는 쉬울 것"]
#   예전엔 먼 나라가 유럽·북미·남미뿐이라 유럽인에게 아시아·아프리카가 나올 수 없었고, 베트남인에게는 오히려 강국 위주로 나왔다.
#   ① 대륙마다 몫을 정하고(내 대륙은 빠짐) ② 대륙 안에서는 FIFA 순위가 높을수록 조금 더(아주 작은 나라 F급은 ×0.3)
#   ③ 나라 등급(countries.grade S~F)이 내 나라보다 한 단계 위까지는 그대로, 두 단계 위부터 한 단계마다 절반. 같거나 낮은 쪽은 감점 없음
#   (예: 베트남 D → 잉글랜드 S는 1/8, 잉글랜드 → 베트남은 그대로).
SPOUSE_FAR_CONT_W = {"유럽": 30, "아시아": 27, "아프리카": 22, "남미": 22, "북미": 20, "오세아니아": 5}
SPOUSE_FAR_UP_FREE, SPOUSE_FAR_UP_K = 1, 0.5
SPOUSE_FAR_TINY_W = 0.3
_GRADE_STEP = {g: i for i, g in enumerate("SABCDEF")}
SPOUSE_CAND_REGION_W = 3.0
SPOUSE_CAND_RANK_K = 30.0                         # 나라 가중 = (K / (K + FIFA 순위))² — 1위 0.94 · 30위 0.25 · 100위 0.05 · 200위 0.02


def _country_meta(conn):
    """나라 이름 → (대륙, FIFA 순위, 지역, 등급) — 지역은 constants의 지역컵·유럽 소권역 표(없으면 None). 군대 제외."""
    try:
        from constants import MILITARY_COUNTRY as _MC
    except Exception:
        _MC = "군대"
    try:
        from constants import COUNTRY_REGION, MANAGER_EURO_SUBREGION, MANAGER_REGION_OVERRIDE
    except Exception:
        COUNTRY_REGION, MANAGER_EURO_SUBREGION, MANAGER_REGION_OVERRIDE = {}, {}, {}
    out = {}
    try:
        rows = conn.execute("SELECT name, continent, fifa_rank, grade FROM countries ORDER BY id").fetchall()
    except Exception:
        try:                                             # 순위 칸이 없는 표(테스트용 작은 표)면 모두 200위로
            rows = [(r[0], r[1], None, None) for r in conn.execute("SELECT name, continent FROM countries ORDER BY id")]
        except Exception:
            rows = []
    for name, cont, rank, grade in rows:
        if not name or name == _MC:
            continue
        reg = MANAGER_REGION_OVERRIDE.get(name) or COUNTRY_REGION.get(name) or MANAGER_EURO_SUBREGION.get(name)
        out[name] = (cont, int(rank) if rank else 200, reg, grade)
    return out


def _far_pool(meta, home, skip):
    """먼 나라 후보 [(나라, 가중)] — SPOUSE_FAR_CONT_W 위 주석. home: 기준 나라(내 국적 또는 사는 나라), skip: 빼는 나라들."""
    hm = meta.get(home)
    by = {}
    for n, v in meta.items():
        if n not in skip and v[0] in SPOUSE_FAR_CONT_W and v[0] != (hm[0] if hm else None):
            w = _rank_w(v[1]) ** 0.75 * (SPOUSE_FAR_TINY_W if v[3] == "F" else 1.0)
            by.setdefault(v[0], []).append((n, w, v[3]))
    hg = _GRADE_STEP.get(hm[3]) if hm else None
    out = []
    for cont, lst in by.items():
        tot = sum(w for _n, w, _g in lst)
        for n, w, g in lst:
            up = hg - _GRADE_STEP[g] - SPOUSE_FAR_UP_FREE if (hg is not None and g in _GRADE_STEP) else 0
            out.append((n, SPOUSE_FAR_CONT_W[cont] * w / tot * SPOUSE_FAR_UP_K ** max(0, up)))
    return out


def _weighted_country(pool, u):
    """[(나라, 가중)] 에서 u(0~1)로 하나. 비었으면 None."""
    tot = sum(w for _n, w in pool)
    if tot <= 0:
        return None
    x = u * tot
    for n, w in pool:
        x -= w
        if x < 0:
            return n
    return pool[-1][0]


def _rank_w(rank):
    return (SPOUSE_CAND_RANK_K / (SPOUSE_CAND_RANK_K + max(1, int(rank)))) ** 2


def spouse_candidate_nats(conn, mine, league, u_far, u_nb, u_fp, meta=None):
    """결혼 후보 국적 자리 목록 [(국적, 자리 종류)] — 자리 종류 home / league / neighbor / far. 난수 3개는 항상 받는다."""
    meta = meta if meta is not None else _country_meta(conn)
    slots = [(mine, "home")]
    if league and league != mine:
        slots.append((league, "league"))
    slots.append((mine, "home"))
    used = {mine, league}
    home = meta.get(mine)
    if home:
        cont, _rk, reg, _g = home
        pool = [(n, (SPOUSE_CAND_REGION_W if (reg and v[2] == reg) else 1.0) * _rank_w(v[1]))
                for n, v in meta.items() if v[0] == cont and n not in used]
        nb = _weighted_country(pool, u_nb)
        if nb:
            slots.append((nb, "neighbor"))
            used.add(nb)
    if u_far < SPOUSE_CAND_FAR_P:
        far = _weighted_country(_far_pool(meta, mine, used), u_fp)
        if far:
            slots.append((far, "far"))
    return [s for s in slots if s[0]]


def player_spouse_candidates(conn=None, reroll=False):
    """[2026-12-19 확정 · 2026-12-20 국적 자리 개편] 결혼 후보 3~5명 — 국적은 자리 순서(spouse_candidate_nats:
    내 고향 · 지금 뛰는 리그 나라 · 내 고향 · 대륙 주변국 · 상황에 따라 먼 나라), 나이는 후보마다 나이 차이 표.
    가족 전용 난수 — 같은 해·같은 회차면 다시 열어도 같은 후보, "새로운 배우자 찾기"(reroll=True)면 회차를 올려 새로 뽑는다.
    반환: {ok, reason, candidates:[{nat, slot, birth_year, age, fertile_until}]}"""
    conn = _conn(conn)
    st = player_marry_status(conn)
    if not st["ok"]:
        return {"ok": False, "reason": st["reason"], "candidates": []}
    m = _row(conn, "SELECT * FROM family_members WHERE is_player=1")
    key = family_key(conn)
    year, _w = _now(conn)
    r = conn.execute("SELECT v FROM family_meta WHERE k='cand_seq'").fetchone()
    seq = int(r[0]) if r else 0
    if reroll:
        seq += 1
        conn.execute("INSERT OR REPLACE INTO family_meta(k, v) VALUES('cand_seq', ?)", (seq,))
        conn.commit()
    rng = make_rng(key, "cand", year, seq)
    hn = held_nats(conn, m)
    mine = hn[0] if hn else (m.get("nat1") or "")
    league = _league_nat(conn, m)
    try:
        r = conn.execute("SELECT current_team_id FROM my_player WHERE id=1").fetchone()
        has_team = bool(r and r[0])
    except Exception:
        has_team = False
    u_far, u_nb, u_fp = rng.random(), rng.random(), rng.random()
    slots = spouse_candidate_nats(conn, mine, league if has_team else None, u_far, u_nb, u_fp)
    cands = []
    for nat, slot in slots:
        by = draw_spouse_birth_year(rng, int(m["birth_year"]), m.get("sex") or "M", year)
        cands.append({"nat": nat, "slot": slot, "birth_year": by, "age": year - by,
                      "fertile_until": by + PREG_LAST_AGE})
    return {"ok": True, "reason": "ok", "candidates": cands, "year": year, "seq": seq, "mine": mine,
            "league": league if has_team else None}


def set_rep_nat(member_id, nat, conn=None):
    """[2026-12-19 확정] 대표 국적 직접 고르기 — 아직 선수·감독이 아닌 후손만, 보유 국적 안에서.
    고르면 16세 유스 입단 때 그 나라 유스를 먼저 찾는다(candidate_countries). 반환 True/False.
    [2026-12-19 신민용 요청: "선택한 걸 한 번 더 누르면 취소"] nat=None(또는 빈 값) = 대표 국적 비우기(대표 미정) —
    그러면 예전처럼 사는 나라·보유 국적 순서로 찾는다."""
    conn = _conn(conn)
    m = _row(conn, "SELECT * FROM family_members WHERE id=?", (member_id,))
    if not m or m.get("is_player") or m.get("ai_player_id") or m.get("manager_id"):
        return False
    nat = nat or None
    if nat is not None and nat not in held_nats(conn, m):
        return False
    if nat == m.get("rep_nat"):
        return False                      # 바뀐 게 없다
    conn.execute("UPDATE family_members SET rep_nat=?, rep_nat_user=? WHERE id=?", (nat, 1 if nat else 0, member_id))
    y, w = _now(conn)
    _event(conn, y, w, member_id, "rep_nat", nat or "")
    conn.commit()
    return True


def rep_nat_choosable(conn, m):
    """대표 국적을 직접 고를 수 있나 — 선수·감독이 아니고 보유 국적이 2개 이상."""
    return (not m.get("is_player") and not m.get("ai_player_id") and not m.get("manager_id")
            and len(held_nats(conn, m)) >= 2)


def player_try_birth(conn=None):
    """1주차 출산 시도 1회. 결과는 전용 난수(가문 키 + 연도)라 불러오기 후 다시 눌러도 같다."""
    conn = _conn(conn)
    st = player_birth_status(conn)
    if not st["ok"]:
        return st
    m = _player_root(conn)
    conn.execute("UPDATE family_members SET last_attempt_year=? WHERE id=?", (st["year"], m["id"]))
    n = judge_pregnancy(conn, m, st["year"], family_key(conn))
    conn.commit()
    if not n:
        return {"ok": True, "result": "fail", "year": st["year"]}
    return {"ok": True, "result": "pregnant", "count": n, "due_year": st["year"], "due_week": BIRTH_WEEK}


def player_set_stop_births(on=True, conn=None):
    """그만 낳기(플레이어 바로 아래 자녀에만 해당 — 후손 출산과 무관)."""
    conn = _conn(conn)
    m = _player_root(conn)
    if not m:
        return False
    conn.execute("UPDATE family_members SET stop_births=? WHERE id=?", (1 if on else 0, m["id"]))
    conn.commit()
    return True


# ── 6단계: 메인 화면 가족 상자용 읽기 전용 조회 ────────────────────────────────────────────────────────
GEN_LABELS = {1: "자녀", 2: "손주", 3: "증손", 4: "고손"}


def _kids_sorted(rows):
    return sorted(rows, key=lambda r: (int(r["birth_year"] or 0), int(r.get("birth_week") or 0),
                                       int(r.get("born_order") or 0), int(r["id"])))


def tree_for_ui(conn=None, max_depth=2):
    """[6단계] 가족 상자에 그릴 자료 — 쓰기·난수 없음(뿌리가 없으면 만들지 않고 None).
    반환: {root: {id, name, married, spouse_nat, spouse_age, age},
           children: [{id, name, sex, twin, children: [...]}]  (max_depth 세대까지, 출생 순서·쌍둥이 순서),
           counts: {상대 세대: 인원} (1 = 자녀, 2 = 손주, 3 = 증손 …, 깊이 제한 없이 전부),
           pregnancy: {due_year, due_week, count} 또는 None (플레이어 쪽)}"""
    conn = _conn(conn)
    try:
        root = _row(conn, "SELECT * FROM family_members WHERE is_player=1")
    except Exception:
        return None
    if not root:
        return None
    year, _w = _now(conn)
    rows = _rows(conn, "SELECT id, lineage_parent_id, generation, sex, birth_year, birth_week, born_order, born_preg_id, "
                       "custom_name, ai_player_id, manager_id, is_player FROM family_members WHERE is_player=0")
    kids = {}
    for r in rows:
        kids.setdefault(r["lineage_parent_id"], []).append(r)
    counts = {}
    stack = [(root["id"], 0)]
    seen = {root["id"]}
    while stack:                                          # 뿌리 아래 후손만 세대별로 센다(깊이 제한 없음)
        pid, d = stack.pop()
        for k in kids.get(pid, ()):
            if k["id"] in seen:
                continue
            seen.add(k["id"])
            counts[d + 1] = counts.get(d + 1, 0) + 1
            stack.append((k["id"], d + 1))

    def node(r, d):
        sib = kids.get(r["lineage_parent_id"], ())
        twin = sum(1 for x in sib if x.get("born_preg_id") and x["born_preg_id"] == r.get("born_preg_id")) > 1
        out = {"id": r["id"], "name": display_name(r, conn), "sex": r["sex"], "twin": twin,
               "birth_year": r["birth_year"], "age": year - int(r["birth_year"] or year), "children": []}
        if d < max_depth:
            out["children"] = [node(k, d + 1) for k in _kids_sorted(kids.get(r["id"], ()))]
        return out
    age = conn.execute("SELECT age FROM my_player WHERE id=1").fetchone()
    pr = conn.execute("SELECT due_year, due_week, count FROM family_pregnancies WHERE member_id=? AND delivered=0 "
                      "ORDER BY id LIMIT 1", (root["id"],)).fetchone()
    return {
        "root": {"id": root["id"], "name": display_name(root, conn), "married": root.get("married_year") is not None,
                 "spouse_nat": root.get("spouse_nat"),
                 "spouse_age": (year - int(root["spouse_birth_year"])) if root.get("spouse_birth_year") else None,
                 "age": age[0] if age else None, "stop_births": bool(root.get("stop_births"))},
        "children": [node(k, 1) for k in _kids_sorted(kids.get(root["id"], ()))],
        "counts": counts,
        "pregnancy": ({"due_year": int(pr[0]), "due_week": int(pr[1]), "count": int(pr[2])} if pr else None),
    }


def counts_summary(counts, from_gen=2):
    """세대별 인원 요약 문구 — from_gen 세대부터("손주 3명 · 증손 1명"). 4대 아래는 "고손 이하"로 묶는다."""
    parts, deep = [], 0
    for g in sorted(counts):
        if g < from_gen:
            continue
        if g >= 4:
            deep += counts[g]
        else:
            parts.append(f"{GEN_LABELS[g]} {counts[g]}명")
    if deep:
        parts.append(f"고손 이하 {deep}명")
    return " · ".join(parts)


# ── 7단계: 가족 창용 읽기 전용 조회 ────────────────────────────────────────────────────────────────
CAREER_LABELS = {"entry_wait": "유스 입단 대기", "not_entered": "유스 미진입", "coach_wait": "지도자 준비",
                 "staff": STAFF_LABEL, "civilian": CIVIL_LABEL, "coach_missed": COACH_MISSED_LABEL}
COACH_STATUSES = ("youth", "youth_free", "youth_retired", "assistant", "asst_free", "asst_retired")


def _youth_name(conn, tid, raw, age=None, u15=False):
    """[2026-12-19 신민용 리포트: "소속이 토트넘 홋스퍼 U-18도 아니고 '토트넘 홋스퍼 유스'로 써져 있다"] 리그 밖 가상 유스의
    저장 이름("모구단 유스")을 세계 축구 기록실과 같은 표시 이름으로 — U-15 표기 가족은 "모구단 U-15", 선수는
    virtual_youth.display_label(나이 기준 U-18/U-21, 산하팀 있는 구단은 U-18). 표시만 바꾸고 팀 행은 건드리지 않는다."""
    try:
        if u15:
            p = conn.execute("SELECT p.name FROM teams t JOIN teams p ON p.id=t.parent_team_id WHERE t.id=?",
                             (tid,)).fetchone()
            if p and p[0]:
                return f"{p[0]} U-15"
        else:
            from youth.virtual_youth import display_label
            lab = display_label(conn, tid, age)
            if lab:
                return lab
    except Exception:
        pass
    return raw


def _team_line(conn, tid, cache, age=None, u15=False):
    """팀 id → "팀 · 나라 · N부"(유스팀은 "모구단 U-18 · 나라 · 유스"). 없으면 None."""
    if not tid:
        return None
    ck = (tid, age, u15)
    if ck in cache:
        return cache[ck]
    r = conn.execute("""SELECT t.name, cn.name, l.tier, t.classification_status FROM teams t
                        LEFT JOIN countries cn ON cn.id=t.country_id LEFT JOIN leagues l ON l.id=t.league_id
                        WHERE t.id=?""", (tid,)).fetchone()
    if not r:
        cache[ck] = None
        return None
    youth = (r[3] or "") == "VIRTUAL_YOUTH"
    lvl = "유스" if youth else (f"{int(r[2])}부" if r[2] else "")
    name = _youth_name(conn, tid, r[0], age, u15) if youth else r[0]
    cache[ck] = " · ".join(x for x in (name, r[1], lvl) if x)
    return cache[ck]


def _team_parts(conn, tid, cache, age=None, u15=False):
    """팀 id → (팀 이름, "나라 N부" / "나라 유스"). 없으면 (None, None) — 가계도 칸용."""
    if not tid:
        return None, None
    k = ("parts", tid, age, u15)
    if k not in cache:
        r = conn.execute("""SELECT t.name, cn.name, l.tier, t.classification_status FROM teams t
                            LEFT JOIN countries cn ON cn.id=t.country_id LEFT JOIN leagues l ON l.id=t.league_id
                            WHERE t.id=?""", (tid,)).fetchone()
        if not r:
            cache[k] = (None, None)
        else:
            youth = (r[3] or "") == "VIRTUAL_YOUTH"
            lvl = "유스" if youth else (f"{int(r[2])}부" if r[2] else "")
            name = _youth_name(conn, tid, r[0], age, u15) if youth else r[0]
            cache[k] = (name, " ".join(x for x in (r[1], lvl) if x) or None)
    return cache[k]


def _country_name(conn, cid):
    r = conn.execute("SELECT name FROM countries WHERE id=?", (cid,)).fetchone() if cid else None
    return r[0] if r else ""


def _manager_info(conn, mid, tcache):
    """감독 행 → (능력 이름, 능력, 직함, 소속 줄, 국적, 나이 기준 출생 연도). 기록실 규칙 그대로:
    유스 감독·수석(현직·무직·은퇴 모두)은 코치 능력, 그 밖은 감독 능력."""
    m = _row(conn, "SELECT * FROM managers WHERE id=?", (mid,))
    if not m:
        return None
    st = m.get("status") or ""
    coach = st in COACH_STATUSES
    ab_name, ab = ("코치 능력", int(m.get("assistant_ability") or 0)) if coach else \
        ("감독 능력", int(m.get("manager_ability") or 0))
    role, team = "", None
    tid, nation = None, None
    if m.get("retired"):
        role = "은퇴한 " + ("유스 감독" if st.startswith("youth") else "수석코치" if coach else "감독")
    elif st == "club":
        r = conn.execute("SELECT team_id FROM team_managers WHERE manager_id=? AND end_year IS NULL "
                         "ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        role, team = "감독", (_team_line(conn, r[0], tcache) if r else None)
        tid = r[0] if r else None
    elif st == "nation":
        r = conn.execute("SELECT country_id FROM national_team_managers WHERE manager_id=? AND end_year IS NULL "
                         "ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        role, team = "대표팀 감독", (f"{_country_name(conn, r[0])} 대표팀" if r else None)
        nation = _country_name(conn, r[0]) if r else None
    elif st == "youth":
        r = conn.execute("SELECT team_id, title FROM youth_coach_links WHERE manager_id=? AND end_year IS NULL "
                         "ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        role = f"유스 감독({r[1]})" if r and r[1] else "유스 감독"
        team = _team_line(conn, r[0], tcache) if r else None
        tid = r[0] if r else None
    elif st == "assistant":
        r = conn.execute("SELECT job_kind, team_id, country_id FROM team_assistants WHERE manager_id=? "
                         "AND end_year IS NULL ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        role = "수석코치"
        if r:
            team = (f"{_country_name(conn, r[2])} 대표팀" if (r[0] or "club") == "nation"
                    else _team_line(conn, r[1], tcache))
            if (r[0] or "club") == "nation":
                nation = _country_name(conn, r[2])
            else:
                tid = r[1]
    else:
        role = {"free": "무직 감독", "youth_free": "무직 유스 감독", "asst_free": "무직 수석코치"}.get(st, "지도자")
    kind = "은퇴" if m.get("retired") else ("코치" if coach else "감독")
    return {"ability_name": ab_name, "ability": ab, "role": role, "team": team, "nat": m.get("nationality") or "",
            "birth_year": m.get("birth_year"), "coach": coach, "kind": kind, "team_id": tid, "nation": nation}


def members_for_window(conn=None):
    """[7단계] 가족 창 카드 자료 — 쓰기·난수 없음(뿌리가 없으면 None). 순서 = 세대 → 출생(연·주) → 쌍둥이 순서.
    한 사람: {id, gen, name, sex, is_player, twin, age, nat, ability_name, ability, role, team, status,
             parent_id, parent_name, spouse("나이 · 국적" 또는 None), spouse_age, spouse_nat, children:[이름],
             rename: 'ai'/'manager'/'family'/None,
             ai_player_id, manager_id, from_player_id}"""
    conn = _conn(conn)
    root = _row(conn, "SELECT * FROM family_members WHERE is_player=1")
    if not root:
        return None
    year, _w = _now(conn)
    rows = _rows(conn, "SELECT * FROM family_members")
    byid = {r["id"]: r for r in rows}
    kids = {}
    for r in rows:
        if not r["is_player"]:
            kids.setdefault(r["lineage_parent_id"], []).append(r)
    gen = {root["id"]: 0}
    order = [root]
    frontier = [root]
    while frontier:                                       # 뿌리 아래로만(세대 = 뿌리에서의 거리)
        nxt = []
        for p in frontier:
            for k in kids.get(p["id"], ()):
                if k["id"] not in gen:
                    gen[k["id"]] = gen[p["id"]] + 1
                    nxt.append(k)
        frontier = nxt
        order += nxt
    order = [root] + sorted((r for r in order if not r["is_player"]),
                            key=lambda r: (gen[r["id"]], int(r["birth_year"] or 0), int(r.get("birth_week") or 0),
                                           int(r.get("born_order") or 0), int(r["id"])))
    names = {r["id"]: display_name(r, conn) for r in order}
    tcache = {}
    cst = {"pool": None}      # [2026-12-21] 감독 재능 = expected_coach_ability(현직 코치 능력 분포) — 분포는 한 번만 읽는다
    out = []
    for r in order:
        sib = kids.get(r["lineage_parent_id"], ()) if not r["is_player"] else ()
        twin = bool(r.get("born_preg_id")) and sum(1 for x in sib if x.get("born_preg_id") == r["born_preg_id"]) > 1
        d = {"id": r["id"], "gen": gen[r["id"]], "name": names[r["id"]], "sex": r["sex"], "is_player": bool(r["is_player"]),
             "twin": twin, "age": year - int(r["birth_year"] or year), "nat": "", "ability_name": None, "ability": None,
             "role": "", "team": None, "status": "", "rename": None,
             "ai_player_id": r.get("ai_player_id"), "manager_id": r.get("manager_id"), "from_player_id": None,
             "parent_id": r["lineage_parent_id"] if not r["is_player"] else None,
             "parent_name": names.get(r["lineage_parent_id"]) if not r["is_player"] else None,
             "children": [names[k["id"]] for k in _kids_sorted(kids.get(r["id"], ())) if k["id"] in names],
             "spouse": None, "spouse_age": None, "spouse_nat": None, "held_nats": [], "rep_nat": None, "nat_choosable": False,
             "kind": "", "team_name": None, "team_loc": None,
             "limit": None,   # [2026-12-21] 한계 OVR(선수 잠재력) — 아직 선수가 아니면 재능 z로 계산, 현역 AI 선수면 potential_ovr
             "coach_talent": None}   # [2026-12-21] 감독 재능(기대 코치 능력) — 딸·지도자 진로 아들·은퇴 선수
        if r.get("married_year") is not None:
            # [2026-12-20 신민용 요청] 배우자 = "나이 · 국적"(가계도 칸 이름 바로 아래 · 오른쪽 표 이름과 관계 사이)
            sa = (year - int(r["spouse_birth_year"])) if r.get("spouse_birth_year") else None
            d["spouse_age"], d["spouse_nat"] = sa, (r.get("spouse_nat") or None)
            d["spouse"] = " · ".join(x for x in ((f"{sa}세" if sa is not None else None), r.get("spouse_nat")) if x) \
                or "있음"
        if r["is_player"]:
            p = _row(conn, "SELECT * FROM my_player WHERE id=1") or {}
            d["age"] = p.get("age") if p.get("age") is not None else d["age"]
            d["nat"] = " · ".join(x for x in (p.get("nationality"), p.get("nationality2"), p.get("nationality3"),
                                              p.get("nationality4")) if x)
            d["ability_name"], d["ability"] = "OVR", p.get("ovr")
            d["role"] = "선수(플레이어)"
            d["team"] = _team_line(conn, p.get("current_team_id"), tcache) or "무소속"
            d["kind"] = "선수"
            d["team_name"], d["team_loc"] = _team_parts(conn, p.get("current_team_id"), tcache)
            if int(p.get("pro_retired") or 0):           # [2026-12-20] 프로 은퇴 — 가계도 분류 "프로 은퇴"
                d["role"] = f"프로 은퇴({p.get('pro_retired_year')}년)"
                d["kind"] = "프로 은퇴"
                d["team"] = f"없음 (마지막 소속 {p.get('pro_retired_team')})" if p.get("pro_retired_team") else "없음"
                d["team_name"], d["team_loc"] = None, None
        elif r.get("manager_id"):
            mi = _manager_info(conn, r["manager_id"], tcache)
            if mi:
                d.update(nat=mi["nat"], ability_name=mi["ability_name"], ability=mi["ability"], role=mi["role"],
                         team=mi["team"] or "소속 없음", kind=mi["kind"])
                if mi["team_id"]:
                    d["team_name"], d["team_loc"] = _team_parts(conn, mi["team_id"], tcache)
                elif mi["nation"]:
                    d["team_name"], d["team_loc"] = f"{mi['nation']} 대표팀", "국가대표"
                d["rename"] = "manager"
                d["from_player_id"] = r.get("ai_player_id")
        elif r.get("ai_player_id"):
            a = _row(conn, "SELECT age, ovr, potential_ovr, nationality, team_id FROM ai_players WHERE id=?",
                     (r["ai_player_id"],))
            if a:
                d.update(age=a["age"], nat=a["nationality"] or "", ability_name="OVR", ability=a["ovr"],
                         limit=a["potential_ovr"])
                tl = _team_line(conn, a["team_id"], tcache, age=a["age"])
                youth = bool(tl and tl.endswith("유스"))
                d["role"] = "유스 선수" if youth else ("선수" if a["team_id"] else "무소속 선수")
                d["team"] = tl or "무소속"
                d["kind"] = "선수"
                d["team_name"], d["team_loc"] = _team_parts(conn, a["team_id"], tcache, age=a["age"])
            else:
                z = _row(conn, "SELECT ovr, nationality, age, retirement_year FROM ai_players_retired "
                               "WHERE id=?", (r["ai_player_id"],))
                if z:
                    d.update(nat=z["nationality"] or "", ability_name="은퇴 당시 OVR", ability=z["ovr"],
                             # [2026-12-22 신민용 요청] "2031 은퇴 (34세)" — 은퇴 당시 나이. 소속은 비운다. 지도자가 되면
                             # 위 manager_id 분기로 가므로 이 줄은 사라지고 직함·소속이 나온다.
                             role=f"{z['retirement_year']} 은퇴" + (f" ({z['age']}세)" if z["age"] else ""), team="없음",
                             kind="은퇴")
                    # [2026-12-21 신민용 요청] 은퇴하면 감독 재능을 보여준다(아직 지도자가 아닐 때 — 지도자면 위 감독 칸)
                    d["coach_talent"] = expected_coach_ability(conn, r.get("coach_z"), cst)
            d["rename"] = "ai"
        else:
            st = r.get("career_status") or "child"
            if st in CAREER_LABELS:
                d["status"] = r.get("job_label") or CAREER_LABELS[st]
            elif r.get("u15_team_id") and d["age"] < ENTRY_AGE:
                d["status"] = "U-15"
                d["team"] = _team_line(conn, r["u15_team_id"], tcache, u15=True)
            else:
                d["status"] = "어린이" if d["age"] < U15_AGE else "학생"
            d["role"] = d["status"]
            d["kind"] = d["status"]
            # [2026-12-21] 아직 선수가 아닌 가족 — 아들(선수 진로가 남은 동안)은 한계 OVR(유스·성인 입단 때 쓰는 잠재력
            #   child_potential과 같은 값), 딸과 지도자·일반 진로로 정해진 아들(지도자 준비·스태프·일반인 등)은 감독 재능.
            if r["sex"] == "M" and (r.get("career_status") or "child") in ("child", "entry_wait", "not_entered"):
                d["limit"] = child_potential(r)
            else:
                d["coach_talent"] = expected_coach_ability(conn, r.get("coach_z"), cst)
            if d["status"] == "U-15" and r.get("u15_team_id"):
                d["team_name"], d["team_loc"] = _team_parts(conn, r["u15_team_id"], tcache, u15=True)
            hn = held_nats(conn, r)
            d["held_nats"] = hn
            d["rep_nat"] = r.get("rep_nat")
            d["nat_choosable"] = rep_nat_choosable(conn, r)
            if len(hn) >= 2:
                d["nat"] = " · ".join(hn) + (f" (대표: {r['rep_nat']})" if r.get("rep_nat") else " (대표 미정)")
            else:
                d["nat"] = r.get("rep_nat") or (hn[0] if hn else "")
            d["rename"] = "family"
        out.append(d)
    return out


# ── 플레이어 뿌리 ──────────────────────────────────────────────────────────────────────────────────────
def sync_root_z(conn, r=None):
    """[2026-12-19 확정] 기존 세이브 호환 — 플레이어 재능 z를 저장된 DNA 기준으로 지금 변환식에 맞춰 다시 계산한다.
    [2026-12-20] 기준이 처음 재능(initial_talent_cap)에서 보정 후 한계(initial_dna_cap)로 바뀌었다. initial_dna_cap이
    비어 있는 기존 세이브는 처음 재능 + 지금 포지션으로 한 번 채운다(포지션은 새 게임 뒤 바뀌지 않고 dna_cap은 결정론이라
    새 게임 때 값과 같다). 값이 같으면 아무것도 쓰지 않는다(몇 번 불러도 결과 같음). 이미 태어난 자녀는 건드리지
    않는다 — 앞으로 태어날 자녀부터 새 값이 쓰인다. 반환: 바꿨으면 True."""
    if r is None:
        r = conn.execute("SELECT id, football_z, initial_talent_cap, initial_dna_cap FROM family_members "
                         "WHERE is_player=1").fetchone()
    if r is None or r[2] is None:
        return False
    dna = r[3]
    filled = False
    if dna is None:
        dna = dna_cap(_player_position(conn), int(r[2]))
        conn.execute("UPDATE family_members SET initial_dna_cap=? WHERE id=?", (dna, r[0]))
        filled = True
    z = talent_cap_to_z(int(dna))
    if r[1] is not None and abs(float(r[1]) - z) < 1e-12:
        return filled
    conn.execute("UPDATE family_members SET football_z=? WHERE id=?", (z, r[0]))
    try:
        y, w = _now(conn)
    except Exception:
        y, w = None, None
    _event(conn, y, w, r[0], "z_recalc", f"{r[1]}->{z}")
    return True


def ensure_player_root(conn=None, year=None):
    """플레이어(가문 뿌리) 행이 없으면 만든다 — 새 게임 create_player 직후(처음 talent_cap과 DNA 기준 고정)와,
    표가 생기기 전 세이브를 처음 불러왔을 때(그때의 talent_cap을 처음 값으로 씀 — 배포 전 세이브 한정 근사).
    [2026-12-20] 재능 z = talent_cap_to_z(dna_cap(포지션, 처음 talent_cap)) — 보정 후 한계 기준."""
    conn = _conn(conn)
    r = conn.execute("SELECT id, football_z, initial_talent_cap, initial_dna_cap FROM family_members "
                     "WHERE is_player=1").fetchone()
    if r is not None:
        sync_root_z(conn, r)
        fill_family_names(conn)          # [2026-12-19] 예전 세이브의 이름 없는 가문 선수·감독 → FAMILY01
        return r[0]
    p = _row(conn, "SELECT name, nationality, birth_year, talent_cap, current_year FROM my_player WHERE id=1")
    if not p:
        return None
    p = dict(p) if not isinstance(p, dict) else p
    surname, given = split_name(p.get("name") or "", p.get("nationality") or "")
    cap = int(p.get("talent_cap") or 1)
    dna = dna_cap(_player_position(conn), cap)
    key = zlib.crc32(f"family|{p.get('name')}|{p.get('birth_year')}|{cap}|{p.get('current_year')}".encode("utf-8"))
    conn.execute("INSERT OR REPLACE INTO family_meta(k, v) VALUES('key', ?)", (int(key),))
    conn.execute("""INSERT INTO family_members(lineage_parent_id, generation, is_player, sex, birth_year, birth_week,
                    given_name, surname, nat1, football_z, career_status, initial_talent_cap, initial_dna_cap,
                    created_year)
                    VALUES(NULL, 0, 1, 'M', ?, 1, ?, ?, ?, ?, 'player', ?, ?, ?)""",
                 (p.get("birth_year"), given, surname, p.get("nationality"), talent_cap_to_z(dna), cap, dna,
                  year or p.get("current_year")))
    return conn.execute("SELECT id FROM family_members WHERE is_player=1").fetchone()[0]


FAMILY_CODE_PREFIX = "FAMILY"


def family_no(conn, mid):
    """가족 번호(1부터) — 플레이어(가문 뿌리)를 뺀 가족 행을 태어난(만들어진) 순서로 센 번호. 가족 행은 지우지 않으므로
    한 번 정해진 번호는 바뀌지 않는다."""
    r = conn.execute("SELECT COUNT(*) FROM family_members WHERE is_player=0 AND id<=?", (int(mid),)).fetchone()
    return max(1, int((r[0] if r else 0) or 0))


def family_code(mid, conn=None):
    """[2026-12-19 신민용 확정: "가족 이름은 FAMILY01 식으로, 99를 넘으면 자릿수를 늘려도 된다"] 가족 기본 이름 —
    "FAMILY" + 두 자리 번호(FAMILY01 … FAMILY99 → FAMILY100 …). 예전 "FM"+36진수 코드를 대신한다.
    선수·감독이 된 뒤에도 사용자가 이름을 짓지 않았으면 이 이름이 그대로 이어진다(AI 코드로 바뀌지 않는다)."""
    conn = _conn(conn)
    return f"{FAMILY_CODE_PREFIX}{family_no(conn, mid):02d}"


def default_name(conn, m):
    """선수·감독으로 연결될 때 이름 표에 넣을 이름 — 사용자가 지은 이름, 없으면 가족 코드(FAMILY01)."""
    return (m.get("custom_name") or "").strip() or family_code(m["id"], conn)


def fill_family_names(conn=None):
    """[2026-12-19] 선수·감독으로 연결됐는데 이름 표에 이름이 없는 가족(예전 세이브 — 그때는 AI 코드로 떴다)에게
    가족 코드(FAMILY01)를 넣는다. 사용자가 지은 이름은 건드리지 않는다. 선출 감독은 선수 이름 표가 원본이라 선수
    쪽만 채운다(감독 화면도 그 이름을 쓴다). 반환: 채운 인원."""
    conn = _conn(conn)
    n = 0
    try:
        rows = _rows(conn, """SELECT f.* FROM family_members f WHERE f.is_player=0 AND f.ai_player_id IS NOT NULL
                              AND NOT EXISTS(SELECT 1 FROM ai_player_custom_names c
                                             WHERE c.player_id=f.ai_player_id AND TRIM(COALESCE(c.custom_name,''))!='')""")
        for m in rows:
            conn.execute("INSERT OR REPLACE INTO ai_player_custom_names(player_id, custom_name) VALUES(?,?)",
                         (int(m["ai_player_id"]), default_name(conn, m)))
            n += 1
        rows = _rows(conn, """SELECT f.* FROM family_members f JOIN managers mg ON mg.id=f.manager_id
                              WHERE f.is_player=0 AND f.ai_player_id IS NULL AND COALESCE(mg.from_player_id,0)=0
                              AND NOT EXISTS(SELECT 1 FROM manager_custom_names c
                                             WHERE c.manager_id=f.manager_id AND TRIM(COALESCE(c.custom_name,''))!='')""")
        for m in rows:
            conn.execute("""INSERT INTO manager_custom_names(manager_id, custom_name) VALUES(?,?)
                            ON CONFLICT(manager_id) DO UPDATE SET custom_name=excluded.custom_name""",
                         (int(m["manager_id"]), default_name(conn, m)))
            n += 1
    except Exception:
        return n
    return n


def display_name(m, conn=None):
    """[5단계 신민용 확정: "자식들 이름도 AI처럼, 내가 바꿀 수 있게"] 플레이어 = 내 선수 이름.
    그 밖 = 지정 이름(선수면 ai_player_custom_names, 감독이면 manager_custom_names, 연결 전이면 가족 표)
    → 없으면 가족 코드(FAMILY01). [2026-12-19] 선수·감독이 돼도 AI 코드·MG 코드로 바뀌지 않는다."""
    conn = _conn(conn)
    if m.get("is_player"):
        r = conn.execute("SELECT name FROM my_player WHERE id=1").fetchone()
        return r[0] if r else ""
    if m.get("ai_player_id"):
        r = conn.execute("SELECT custom_name FROM ai_player_custom_names WHERE player_id=?",
                         (m["ai_player_id"],)).fetchone()
        return r[0] if r and (r[0] or "").strip() else family_code(m["id"], conn)
    if m.get("manager_id"):
        r = conn.execute("SELECT custom_name FROM manager_custom_names WHERE manager_id=?",
                         (m["manager_id"],)).fetchone()
        return r[0] if r and (r[0] or "").strip() else family_code(m["id"], conn)
    return m.get("custom_name") or family_code(m["id"], conn)


def rename_member(member_id, name, conn=None):
    """가문 창·임시 진입점에서 이름 바꾸기 — 선수·감독으로 연결돼 있으면 기존 이름 표(세계 축구 기록실과 같은 곳)에
    쓰고, 연결 전이면 가족 표에 쓴다(나중에 선수·감독이 될 때 그 이름이 따라간다). 빈 값 = 가족 코드(FAMILY01)로 되돌림."""
    conn = _conn(conn)
    m = _row(conn, "SELECT * FROM family_members WHERE id=?", (member_id,))
    if not m or m.get("is_player"):
        return False
    name = (name or "").strip()
    import database as _db
    if m.get("ai_player_id"):
        _db.set_ai_player_custom_name(int(m["ai_player_id"]), name, conn)
    elif m.get("manager_id"):
        _db.set_manager_custom_name(int(m["manager_id"]), name, conn)
    conn.execute("UPDATE family_members SET custom_name=? WHERE id=?", (name or None, member_id))
    conn.commit()
    return True