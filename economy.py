"""economy.py - 게임 경제 계층: 연봉·시장가치(이적료 추정치) 계산.

[2026-07 신설, 신민용 요청: "OVR/연봉/계약금 관련 코드를 game_engine에
계속 얹는 것보다 따로 빼는 게 낫지 않냐"] 기존엔 game_engine.py(수천 줄)
안에 있던 연봉/시장가치 계산 로직을 여기로 분리했다.

분리 기준:
  - OVR '생성'(스쿼드 만들 때 1회성, ai_players 테이블 쓰기 필요)은
    database.py에 그대로 남긴다 — DB 커서와 강하게 묶여 있어서 떼면 오히려
    복잡해짐.
  - 연봉/시장가치 '계산'은 (grade, tier, ovr, country, team_name)만 있으면
    되는 순수 함수라 여기로 분리 — DB 의존성 없음, 어디서든 가볍게
    import해서 테스트 가능.

game_engine.py는 이 모듈에서 필요한 함수를 import해서 그대로 쓴다
(호출부 시그니처는 전혀 안 바뀜).
"""
from youth import virtual_youth as _VY   # [2026-11-22 1단계] 가상 유스 공통 판정

# [2026-08 신설, 신민용 확정: "재능이 신급인 선수만 국가별 상한을 뚫는
# 초월적 스타 연봉이 나와야 한다"] _calc_salary(talent_tier="god")에서만
# 쓰이는 my_player 전용 프리미엄. 이적료 쪽 명성 배율(PRESTIGE_LEVEL_FEE_
# MULT) 튜닝 때와 같은 이유로 보수적인 값에서 시작 — 국가별 상한(예:
# 잉글랜드 COUNTRY_SALARY_CAP≈2,050억)을 명확히 뚫고 나가되, 과하게
# 터지지 않는 선. 필요시 이 값만 조정하면 된다.
GOD_TIER_SALARY_MULT = 1.6


# [2026-09 성능, 신민용 50년 로그 후속: 이적시장 6.1초 최적화] economy_index는
# 연도만 받는 순수 함수인데(상수 앵커 사이 선형 보간) 이적시장 한 번에
# 9.4만 회 호출된다. 연도별로 결과가 고정이라 그대로 캐시한다 — 같은 float을
# 돌려주므로 계산 결과는 비트 단위로 같다.
_ECONOMY_INDEX_MEMO = {}


# [실험 v2.1] 실제 축구 경제 지수 — 연봉(5대 리그 연봉 총액)과 이적료(5대 리그 이적 지출)를 분리.
# 게임 연도 Y = 달력연도 Y(이적 창 1월·여름). 값마다 (지수, 구분): 관측·계산·보간·추정·정규화 기준.
# 2026 = 정규화 기준(관측 아님). 2027~2040 미래: 연봉 연 2.5%, 이적료 연 1.5%. 2040 이후는 정책 미정 → 2040 값 유지.
WAGE_INDEX_V21 = {1986: (0.0354, '추정'), 1987: (0.0400, '추정'), 1988: (0.0452, '추정'), 1989: (0.0511, '추정'), 1990: (0.0577, '추정'), 1991: (0.0652, '추정'), 1992: (0.0737, '추정'), 1993: (0.0811, '계산'), 1994: (0.0869, '보간'), 1995: (0.0931, '보간'), 1996: (0.0997, '보간'), 1997: (0.1140, '계산'), 1998: (0.1389, '보간'), 1999: (0.1693, '보간'), 2000: (0.2064, '보간'), 2001: (0.2334, '계산'), 2002: (0.2450, '보간'), 2003: (0.2572, '보간'), 2004: (0.2669, '계산'), 2005: (0.2739, '보간'), 2006: (0.2811, '보간'), 2007: (0.3120, '계산'), 2008: (0.3523, '계산'), 2009: (0.3771, '관측'), 2010: (0.3952, '계산'), 2011: (0.4111, '관측'), 2012: (0.4371, '보간'), 2013: (0.4647, '보간'), 2014: (0.5025, '계산'), 2015: (0.5518, '관측'), 2016: (0.6050, '보간'), 2017: (0.6635, '보간'), 2018: (0.7276, '보간'), 2019: (0.7640, '계산'), 2020: (0.7922, '계산'), 2021: (0.8470, '보간'), 2022: (0.8969, '관측'), 2023: (0.9256, '계산'), 2024: (0.9504, '관측'), 2025: (0.9780, '추정'), 2026: (1.0000, '정규화 기준')}
FEE_INDEX_V21 = {1986: (0.0128, '추정'), 1987: (0.0143, '추정'), 1988: (0.0160, '추정'), 1989: (0.0179, '추정'), 1990: (0.0201, '추정'), 1991: (0.0225, '추정'), 1992: (0.0252, '추정'), 1993: (0.0282, '추정'), 1994: (0.0316, '계산'), 1995: (0.0412, '보간'), 1996: (0.0563, '보간'), 1997: (0.0768, '보간'), 1998: (0.1048, '보간'), 1999: (0.1311, '계산'), 2000: (0.1514, '보간'), 2001: (0.1730, '보간'), 2002: (0.1354, '보간'), 2003: (0.1355, '보간'), 2004: (0.1555, '보간'), 2005: (0.1586, '계산'), 2006: (0.1897, '보간'), 2007: (0.2424, '보간'), 2008: (0.3098, '보간'), 2009: (0.2716, '보간'), 2010: (0.1948, '관측'), 2011: (0.2949, '관측'), 2012: (0.2469, '관측'), 2013: (0.3429, '관측'), 2014: (0.3668, '관측'), 2015: (0.4864, '관측'), 2016: (0.5348, '관측'), 2017: (0.7659, '관측'), 2018: (0.7334, '관측'), 2019: (0.8364, '관측'), 2020: (0.6344, '보간'), 2021: (0.4811, '계산'), 2022: (0.7831, '관측'), 2023: (0.8690, '계산'), 2024: (0.7705, '추정'), 2025: (0.9852, '계산'), 2026: (1.0000, '정규화 기준')}
WAGE_FUTURE_GROWTH = 0.025
FEE_FUTURE_GROWTH = 0.015
INDEX_POLICY_END_YEAR = 2040


def _index_lookup(table, growth, year):
    y = int(year)
    if y < 1986:
        y = 1986
    if y in table:
        return table[y][0]
    y = min(y, INDEX_POLICY_END_YEAR)
    return table[2026][0] * (1 + growth) ** (y - 2026)


def wage_index(year) -> float:
    """[실험 v2.1] 연봉 시대 배율."""
    return _index_lookup(WAGE_INDEX_V21, WAGE_FUTURE_GROWTH, year)


def fee_index(year) -> float:
    """[실험 v2.1] 이적 시장(총액) 시대 배율 — 선수별 이적료엔 fee_era_mult로 가격대별 β를 거쳐 적용."""
    return _index_lookup(FEE_INDEX_V21, FEE_FUTURE_GROWTH, year)


FEE_BETA_MID_EOK = 800.0     # 이 값(2026년 기준 가격, 억원) 이하는 β=1.0 — 평균 이적료는 총액과 같은 속도로 성장
FEE_BETA_TOP_EOK = 2400.0    # 이 값 이상은 β=0.4 — 최고가 거래는 총액 지수의 약 0.4제곱만큼만 움직임
FEE_BETA_TOP = 0.4


def fee_beta(price_2026_eok: float) -> float:
    """[실험 v2.1] 가격대별 β — 2026년 기준 가격(억원)에 따라 1.0(≤800) → 로그 직선 → 0.4(≥2400).
    β는 최종 이적료가 아니라 시대 지수에 거는 지수다: 시대 배율 = fee_index(year) ** β."""
    import math
    v = float(price_2026_eok or 0)
    if v <= FEE_BETA_MID_EOK:
        return 1.0
    if v >= FEE_BETA_TOP_EOK:
        return FEE_BETA_TOP
    t = math.log(v / FEE_BETA_MID_EOK) / math.log(FEE_BETA_TOP_EOK / FEE_BETA_MID_EOK)
    return 1.0 - t * (1.0 - FEE_BETA_TOP)


def fee_era_mult(year, price_2026_eok: float) -> float:
    if year is None:
        return 1.0
    return fee_index(year) ** fee_beta(price_2026_eok)


# ───────────────────────── [실험 2차] B-보정: 세계 순위 기반 선수 가치 ─────────────────────────
# 1~100위: Transfermarkt 시장가치 기준점 6개(관측), 100위 아래: 8개 리그 총액·K리그 1위/50위로 역산한 꼬리(계산).
# 값은 €m, 게임 내부 환율 €1 = 1,600원(€1m = 16억). GK는 별도 분포(관측 3점 + GK 958명 평균 €2.9m로 역산한 꼬리),
# 101위 아래 GK는 기존 공식 × 연결 배율 s_gk(소수 OVR 보간으로 연도 간 연속).
# 적용: 그 구매 구단 기준 기존 2026 가격 × [순위 가치 ÷ 5대 리그 1부 최고 구매가(같은 OVR·포지션)].
#   → 리그·구매 구단 계수와 나이·계약 계수는 기존 공식 그대로 남고, 최고 구매 구단에서의 값 = 순위 가치.
# β(시대 배율 지수): 필드 1~4위 0.60, 4~1000위 로그 직선(0.60→1.00), 1000위 이하 1.0. GK는 1~4위 0.20, 4~101위 순위 선형(→1.00),
#   101위 이하 1.0 — [2026-12-07] 아래 RANK_GK_BETA_TOP 주석 참고(예전 GK β 1.0 고정은 폐기).
#   [2026-11-29 신민용 승인, 5시드 검증 합격(사전 등록 기준 v1)] 예전 "1~10위 0.4, 10~100위 로그, 100위~ 1.0"은 β가 10~100위
#   좁은 구간에서 한꺼번에 바뀌어, 옛 연도(지수<1)에서 OVR 95→98이 단계마다 ×2.1~2.4로 튀었다(2002년 1위 1,766억 — 당시 세계
#   기록 약 1,240억보다 큼). 구간을 1000위까지 넓혀 ×1.7 안팎으로 고르게; 2026년(지수 1)·1000위 밖(OVR 90 이하) 가격은 그대로.
FX_KRW_PER_EUR = 1600
EOK_PER_EURM = FX_KRW_PER_EUR * 1_000_000 / 100_000_000
RANK_FIELD_POINTS = [(1, 220.0), (4, 180.0), (10, 130.0), (22, 100.0), (50, 70.0), (100, 50.0),
                     (300, 25.1274), (1000, 15.9653), (3000, 9.3671), (10000, 1.4677), (30000, 0.2839), (100000, 0.0479)]
RANK_GK_POINTS = [(1, 45.0), (4, 40.0), (10, 28.0)]
RANK_GK_TAIL_SLOPE = -0.7425788
RANK_GK_LINK = 101
RANK_TABLE = {"key": "unset"}
RANK_STATS = {"builds": 0, "errors": 0, "no_rating": 0}
_E_BEST_CACHE = {}


def _loglog_points(points, r, tail_slope=None):
    import math
    r = max(1.0, float(r))
    if r <= points[0][0]:
        return points[0][1]
    for (r1, v1), (r2, v2) in zip(points, points[1:]):
        if r <= r2:
            t = math.log(r / r1) / math.log(r2 / r1)
            return math.exp(math.log(v1) + t * (math.log(v2) - math.log(v1)))
    (ra, va), (rb, vb) = points[-2], points[-1]
    s = tail_slope if tail_slope is not None else math.log(vb / va) / math.log(rb / ra)
    return vb * (r / rb) ** s


def rank_value_eurm(rank, is_gk):
    if is_gk:
        return _loglog_points(RANK_GK_POINTS, rank, RANK_GK_TAIL_SLOPE)
    return _loglog_points(RANK_FIELD_POINTS, rank)


# [2026-12-07 신민용 확정 — GK 시대 β] GK 순위 1~4위 β = RANK_GK_BETA_TOP, 4~RANK_GK_LINK(101)위에서 1.0까지 순위에 선형
# (β = 0.20 + 0.80 × (r − 4) / 97), 101위부터 1.0. 로그 증가는 옛 연도 4→10위 낙차가 54%(필드 36%)로 커서 선형으로 확정
# (선형 36% — 필드 상위권 기울기와 같다). 예전엔 GK β가 전부 1.0이라(β 보완 전 규칙 "100위 밖 1.0" 기준) 옛 연도 할인을 GK만 그대로 다 받아
# 2000년 GK 1위가 109억(필드 1위 1,134억의 0.10배)이었다. 증가 구간 끝을 필드처럼 1000위가 아니라 GK 연결 지점(101위)에
# 맞춘 이유: 102위부터는 기존 공식(β 1.0)이라 1000위로 두면 2000년 101→102위가 47% 뚝 떨어진다(101위로 두면 1%).
# GK 기준값(RANK_GK_POINTS)·필드 β·연도 지수는 그대로 — 2026년 가격은 바뀌지 않는다.
RANK_GK_BETA_TOP = 0.20


def rank_beta(rank, is_gk):
    import math
    if is_gk:
        if rank <= 4:
            return RANK_GK_BETA_TOP
        if rank >= RANK_GK_LINK:
            return 1.0
        return RANK_GK_BETA_TOP + (1.0 - RANK_GK_BETA_TOP) * (rank - 4.0) / (RANK_GK_LINK - 4.0)
    if rank <= 4:
        return 0.60
    if rank >= 1000:
        return 1.0
    return 0.60 + 0.40 * math.log(rank / 4.0) / math.log(1000 / 4.0)


def _big5_buyers():
    from database import get_conn
    c = get_conn()
    try:
        return [(r[0], r[1], r[2]) for r in c.execute(
            """SELECT cn.name, cn.grade, t.name FROM teams t JOIN leagues l ON t.league_id=l.id
               JOIN countries cn ON l.country_id=cn.id
               WHERE l.tier=1 AND cn.name IN ('잉글랜드','스페인','이탈리아','독일','프랑스')""").fetchall()]
    finally:
        c.close()


def _e_best(ovr, position, key):
    k = (key, ovr, position)
    v = _E_BEST_CACHE.get(k)
    if v is None:
        buyers = RANK_TABLE.get("buyers") or []
        v = max((estimate_transfer_fee(g, 1, ovr, country=cn, team_name=tn, position=position, _raw_2026=True)
                 for cn, g, tn in buyers), default=0.0)
        _E_BEST_CACHE[k] = v
    return v


def _build_rank_table(year):
    import math
    from database import get_conn
    c = get_conn()
    try:
        try:
            rows = c.execute("""SELECT p.id, p.ovr, p.position, p.potential_ovr, s.rating FROM ai_players p
                LEFT JOIN hist.ai_player_season_stats s ON s.player_id=p.id AND s.year=?
                WHERE p.team_id>0""" + _VY.and_not_vp(c, "p.team_id"), ((year or 0) - 1,)).fetchall()   # [2026-11-22 1단계] 가상 유스 제외
        except Exception:
            RANK_STATS["no_rating"] += 1
            rows = [(r[0], r[1], r[2], r[3], None) for r in c.execute(
                "SELECT id, ovr, position, potential_ovr FROM ai_players WHERE team_id>0"
                + _VY.and_not_vp(c, "team_id")).fetchall()]   # [2026-11-22 1단계] 가상 유스 제외
    finally:
        c.close()
    T = {"key": year, "rank_of": {}, "block": {}, "above": {}, "buyers": _big5_buyers()}
    for gk in (False, True):
        pool = [r for r in rows if (r[2] == "GK") == gk]
        # 같은 OVR 안 순서: 지난 시즌 평점 → 잠재력 → id
        pool.sort(key=lambda r: (-(r[1] or 0), -(r[4] or 0.0), -(r[3] or r[1] or 0), r[0]))
        for i, r in enumerate(pool, 1):
            T["rank_of"][r[0]] = (i, r[1], gk)
            b = T["block"].get((gk, r[1]))
            T["block"][(gk, r[1])] = (i, i) if b is None else (b[0], i)
        T[("n", gk)] = len(pool)
        if not gk:
            # [실험 3차] 포지션 계수 정규화: 세계 상위 2,000명(필드)의 기존 포지션 계수 평균
            top = pool[:2000]
            T["pos_pbar"] = (sum(POSITION_MARKET_MULT.get(r[2], 1.0) for r in top) / len(top)) if top else 1.0
    _install_rank_table(T, year)


def _install_rank_table(T, year):
    """완성된 순위표 T를 RANK_TABLE로 올리고 GK 연결 배율(s_gk)을 계산한다 — 전체 빌드와
    화면용 경량 빌드(_build_rank_table_light)가 같이 쓴다(s_gk는 OVR 묶음 표만 읽는다)."""
    import math
    _E_BEST_CACHE.clear()
    RANK_TABLE.clear(); RANK_TABLE.update(T)
    # GK 연결 배율: 101위가 속한 OVR 묶음 안 위치로 소수 OVR → 기존 최고 구매가 로그 보간
    s_gk = None
    if T["rank_of"]:
        # 전체 빌드(게임 진행 경로) — 예전 코드 그대로: 101위 GK의 OVR을 순위 정렬에서 읽는다.
        gk_pool_ovr = sorted(((v[0], v[1]) for v in T["rank_of"].values() if v[2]), key=lambda x: x[0])
        oK = gk_pool_ovr[RANK_GK_LINK - 1][1] if len(gk_pool_ovr) >= RANK_GK_LINK else None
    else:
        # [2026-11] 화면용 경량 빌드엔 rank_of가 없다 — 101위를 담은 OVR 묶음에서 읽는다
        # (경량 빌드는 OVR이 전부 정수일 때만 쓰므로 묶음 구간이 겹치지 않아 같은 값이다).
        oK = None
        if T.get(("n", True), 0) >= RANK_GK_LINK:
            oK = next((o for (g, o), (f, l) in T["block"].items()
                       if g and f <= RANK_GK_LINK <= l), None)
    if oK is not None:
        first, last = T["block"][(True, oK)]
        o_eff = oK - 0.5 + (last - RANK_GK_LINK + 0.5) / (last - first + 1)
        lo = math.floor(o_eff); t = o_eff - lo
        e_lo = _e_best(lo, "GK", year); e_hi = _e_best(lo + 1, "GK", year) or e_lo
        if e_lo > 0 and e_hi > 0:
            e_eff = math.exp(math.log(e_lo) * (1 - t) + math.log(e_hi) * t)
            s_gk = rank_value_eurm(RANK_GK_LINK, True) * EOK_PER_EURM / e_eff
    RANK_TABLE["s_gk"] = s_gk
    RANK_STATS["builds"] += 1


def _build_rank_table_light(year):
    """[2026-11 신설, 화면 전용] 선수별 순위(rank_of) 없이 OVR 묶음·포지션 정규화·GK 연결 배율만
    만든다 — player_id 없이 부르는 화면 표시(재정 패널 '최고/최저 몸값', 구단 가격)에는 이것만 쓰인다.
    전체 빌드는 27만 명을 평점과 조인·정렬해 약 1초가 걸리지만, 이건 OVR별 인원 집계 +
    상위 2,000명 경계 묶음만 읽는다. 결과(block / ("n",gk) / pos_pbar / s_gk)는 전체 빌드와 같다:
      · block: 정렬 1순위가 OVR이므로 OVR별 인원을 높은 OVR부터 누적하면 같은 구간이 나온다.
      · pos_pbar: 상위 2,000명을 전체 빌드와 같은 정렬 키로 SQL에서 뽑아 같은 순서로 더한다.
    OVR이 비었거나(NULL) 0 이하인 선수가 있으면(전체 빌드에선 0과 섞여 묶음이 겹칠 수 있음) 전체 빌드로 넘긴다."""
    from database import get_conn
    c = get_conn()
    try:
        # OVR별 인원은 연도와 무관(지금 세계 상태만 본다) — 화면 범위 안에선 게임 시계가 바뀌기 전까지 재사용.
        # '+team_id'는 team_id 인덱스를 쓰지 않게 하는 SQLite 문법이다 — team_id>0은 거의 전원이라
        # 인덱스로 27만 번 찾아가는 것보다 표를 한 번 훑는 게 빠르다(실측 약 200ms → 130ms).
        counts = _DISPLAY.get("counts") if _DISPLAY["depth"] else None
        if counts is None:
            counts = [tuple(r) for r in c.execute(
                "SELECT COALESCE(position,'')='GK', ovr, COUNT(*) FROM ai_players WHERE +team_id>0 "
                + _VY.and_not_vp(c, "team_id") + " GROUP BY 1, 2").fetchall()]   # [2026-11-22 1단계] 가상 유스 제외
            if _DISPLAY["depth"]:
                _DISPLAY["counts"] = counts
        if any(r[1] is None or r[1] <= 0 for r in counts):
            c.close(); c = None
            return _build_rank_table(year)
        T = {"key": year, "rank_of": {}, "block": {}, "above": {}, "buyers": _big5_buyers(), "light": True}
        for gk in (False, True):
            i = 0
            for o, n in sorted(((r[1], r[2]) for r in counts if bool(r[0]) == gk), key=lambda x: -x[0]):
                T["block"][(gk, o)] = (i + 1, i + n)
                i += n
            T[("n", gk)] = i
        # 상위 2,000명(필드) — 경계 OVR 이상만 평점과 조인해 전체 빌드와 같은 키로 정렬
        cut, acc = None, 0
        for o, n in sorted(((r[1], r[2]) for r in counts if not r[0]), key=lambda x: -x[0]):
            acc += n; cut = o
            if acc >= 2000:
                break
        top = []
        if cut is not None:
            _sql = """SELECT p.position FROM ai_players p {join}
                WHERE +p.team_id>0 """ + _VY.and_not_vp(c, "p.team_id") + """ AND COALESCE(p.position,'')<>'GK' AND p.ovr>=?
                ORDER BY p.ovr DESC, {rat} DESC, COALESCE(NULLIF(p.potential_ovr,0), p.ovr) DESC, p.id
                LIMIT 2000"""
            try:
                top = [r[0] for r in c.execute(_sql.format(
                    join="LEFT JOIN hist.ai_player_season_stats s ON s.player_id=p.id AND s.year=?",
                    rat="COALESCE(s.rating,0.0)"), ((year or 0) - 1, cut)).fetchall()]
            except Exception:
                RANK_STATS["no_rating"] += 1
                top = [r[0] for r in c.execute(_sql.format(join="", rat="0.0"), (cut,)).fetchall()]
        T["pos_pbar"] = (sum(POSITION_MARKET_MULT.get(p, 1.0) for p in top) / len(top)) if top else 1.0
    finally:
        if c is not None:
            c.close()
    _install_rank_table(T, year)


# ───────── [2026-11 신설] 화면 표시용 순위표 격리 ─────────
# 신민용 리포트: "세계 축구 기록실 → 팀 검색 → 역대 기록 연도 클릭(포메이션 보기)에서 딜레이".
# 원인: 재정 패널의 '최고/최저 몸값'이 그 해(year=과거 연도)로 estimate_transfer_fee를 불러,
# 연도 1개만 담는 RANK_TABLE을 그 연도로 다시 지었다(27만 명 조인·정렬 ≈ 1초, 연도 바꿀 때마다).
# 더 큰 문제: 그 재빌드가 게임 진행이 쓰던 순위표를 덮어써서, 다음 게임 쪽 이적료 계산이 그 시점 DB로
# 순위표를 새로 지었다 — 기록실을 보기만 해도 이후 이적료(=진행 결과)가 달라질 수 있었다.
# 해결: 화면 호출은 display_rank_scope() 안에서 부른다.
#   · 들어갈 때 게임 순위표를 통째로 보관하고, 나올 때 그대로 되돌린다(RANK_STATS 계측값도) —
#     게임 진행 경로는 화면을 몇 번 열든 열지 않은 것과 같다.
#   · 안에서 다른 연도가 필요하면 경량 빌드 + 연도별 캐시(게임 시계가 바뀌면 비움, 최대 _DISPLAY_MAX개).
#   · 게임 순위표가 이미 있는 연도는 그걸 그대로 쓴다(화면 값 = 게임이 쓰는 값).
_DISPLAY = {"depth": 0, "stamp": None, "cache": {}, "counts": None}
_DISPLAY_MAX = 6


def _game_clock_stamp():
    try:
        from database import get_conn
        c = get_conn()
        try:
            r = c.execute("SELECT current_year, current_week, current_day FROM season_state WHERE id=1").fetchone()
            return tuple(r) if r else None
        finally:
            c.close()
    except Exception:
        return None


class display_rank_scope:
    """with display_rank_scope(): ...  — 화면 표시용 estimate_transfer_fee 호출을 감싼다(중첩 가능)."""

    def __enter__(self):
        d = _DISPLAY
        d["depth"] += 1
        if d["depth"] > 1:
            return self
        stamp = _game_clock_stamp()
        if stamp != d["stamp"] or stamp is None:
            d["cache"].clear()
            d["counts"] = None
            d["stamp"] = stamp
        self._saved = (dict(RANK_TABLE), dict(_E_BEST_CACHE), dict(RANK_STATS))
        k = RANK_TABLE.get("key")
        if k != "unset" and "block" in RANK_TABLE:
            d["cache"][k] = self._saved[:2]          # 게임 순위표 연도는 그것을 그대로 쓴다
        return self

    def __exit__(self, *exc):
        d = _DISPLAY
        d["depth"] -= 1
        if d["depth"] > 0:
            return False
        k = RANK_TABLE.get("key")
        if "block" in RANK_TABLE and (k != self._saved[0].get("key") or k in d["cache"]):
            d["cache"][k] = (dict(RANK_TABLE), dict(_E_BEST_CACHE))
            while len(d["cache"]) > _DISPLAY_MAX:
                d["cache"].pop(next(iter(d["cache"])))
        T, E, S = self._saved
        RANK_TABLE.clear(); RANK_TABLE.update(T)
        _E_BEST_CACHE.clear(); _E_BEST_CACHE.update(E)
        RANK_STATS.clear(); RANK_STATS.update(S)
        return False


def _ensure_rank_table(year, player_id):
    """rank_adjust 앞단 — 게임 경로(화면 범위 밖)는 예전과 똑같이 연도가 다를 때만 전체 빌드."""
    if not _DISPLAY["depth"]:
        if RANK_TABLE.get("key") != year:
            _build_rank_table(year)
        return
    need_full = player_id is not None
    if RANK_TABLE.get("key") == year and not (need_full and RANK_TABLE.get("light")):
        return
    # 지금 올라가 있는 연도 표를 내리기 전에, 그동안 _e_best가 채운 값까지 캐시에 넣어 둔다.
    _cur = RANK_TABLE.get("key")
    if _cur in _DISPLAY["cache"] and "block" in RANK_TABLE:
        _DISPLAY["cache"][_cur] = (dict(RANK_TABLE), dict(_E_BEST_CACHE))
    hit = _DISPLAY["cache"].get(year)
    if hit and not (need_full and hit[0].get("light")):
        RANK_TABLE.clear(); RANK_TABLE.update(hit[0])
        _E_BEST_CACHE.clear(); _E_BEST_CACHE.update(hit[1])
        return
    if need_full:
        _build_rank_table(year)
    else:
        _build_rank_table_light(year)
    _DISPLAY["cache"][year] = (dict(RANK_TABLE), dict(_E_BEST_CACHE))


def _midrank(gk, ovr):
    b = RANK_TABLE["block"].get((gk, ovr))
    if b:
        return (b[0] + b[1]) / 2.0
    # 그 OVR이 세계에 없으면 그보다 높은 OVR 인원 + 1위(묶음 맨 위)로 본다
    above = sum(last - first + 1 for (g, o), (first, last) in RANK_TABLE["block"].items() if g == gk and o > ovr)
    return above + 1.0


def rank_adjust(ovr, position, player_id, year):
    """{'mult', 'beta', 'rank', 'value_eok'} — 기존 2026 가격에 곱할 순위 배율."""
    _ensure_rank_table(year, player_id)
    gk = (position == "GK")
    info = RANK_TABLE["rank_of"].get(player_id) if player_id is not None else None
    rank = info[0] if (info and info[1] == ovr and info[2] == gk) else _midrank(gk, ovr)
    if gk and rank > RANK_GK_LINK:
        s = RANK_TABLE.get("s_gk")
        if s is None:
            return None
        # 연결 지점(101위)과 같은 OVR 묶음의 나머지 선수가 101위 값보다 비싸지지 않게 상한(같은 해 안 연속성).
        eb = _e_best(ovr, position, year)
        if eb:
            s = min(s, rank_value_eurm(RANK_GK_LINK, True) * EOK_PER_EURM / eb)
        return {"mult": s, "beta": 1.0, "rank": rank, "value_eok": None}
    eb = _e_best(ovr, position, year)
    if not eb:
        return None
    v = rank_value_eurm(rank, gk) * EOK_PER_EURM
    if not gk:
        # [실험 3차] 포지션 계수 복원 — 같은 순위면 기존 포지션 계수 비율만큼 차이(상위 2,000명 평균으로 정규화)
        v *= POSITION_MARKET_MULT.get(position, 1.0) / (RANK_TABLE.get("pos_pbar") or 1.0)
    return {"mult": v / eb, "beta": rank_beta(rank, gk), "rank": rank, "value_eok": v}


FEE_TRACE = None   # [실험 v2.1] 리스트를 넣으면 estimate_transfer_fee가 산출 경로를 기록한다(실험 계측 전용)


def economy_index(year: int) -> float:
    """[실험 v2.1] 연봉 계열이 쓰는 시대 배율 = wage_index. 이적료는 estimate_transfer_fee가 fee_era_mult를 쓴다."""
    _v = _ECONOMY_INDEX_MEMO.get(year)
    if _v is not None:
        return _v
    _v = _ECONOMY_INDEX_MEMO[year] = wage_index(year)
    return _v


def _economy_index_uncached(year: int) -> float:
    """[2026-07 신설, 신민용+GPT 다회 검토 확정, v4] 시대별 경제 배율.
    지금까지 연봉·시장가치 앵커는 전부 "2026년 축구 경제" 기준으로 잡혀
    있었는데, 게임은 2001년부터 시작해서 2040년대까지 진행된다 — 즉
    2001년에도 2026년 수준의 거액(OVR97=연봉 550억/이적료 6000억 등)이
    그대로 나오는 시대착오가 있었다. 연도별 배율로 시대감을 반영한다.

    앵커(2001=0.48은 2차 검토에서 0.40→0.48로 상향 확정 — "갈락티코 시대
    (지단·호나우두·피구·베컴)도 지금보단 적었을 뿐 상당한 금액을 받았다"는
    근거. OVR97 EPL 기준 550억×0.48≈264억로 "당대 최고 선수" 느낌).
    2026=1.00(현재 앵커 그대로 나오는 기준점). 구간 사이는 선형 보간 —
    현실은 점프·정체가 반복되지만(2008 금융위기/2017 네이마르 등),
    게임에서는 예측 가능한 성장 곡선이 플레이어 경험상 더 낫다는 결론
    (3차 검토에서도 재확인).

    [2026-08 확장, 신민용+GPT 검토 확정] PLAYER_START_YEAR_MIN=1986까지
    커스텀 시작 연도를 허용하는데, 이전엔 가장 이른 앵커가 2001이라
    `year<=2001`이 전부 2001과 똑같은 0.48로 뭉개졌다(1986년에 시작해도
    "지단 시대" 이적료가 그대로 나오는 시대착오). 그 시절 실제 세계기록급
    이적료를 2001년 지단(£45.6M)과 같은 방식으로 비율화해서 역산 —
    1990 바조(£8M)→0.09, 1996 시어러(£15M)→0.16, 2000 피구(£37M)→0.39,
    1986(마라도나 시대 직후, 아직 완만)→0.07. 2000→2001 구간이 유독
    가파른 건 실제로도 그 시기(피구·지단 연속 이적, 보스만 판결 이후
    자금 유입)에 이적시장이 실제로 급팽창했던 시대상을 반영한다."""
    anchors = [
        (1986, 0.07), (1990, 0.09), (1996, 0.16), (2000, 0.39),
        (2001, 0.48), (2005, 0.50), (2010, 0.65), (2015, 0.82),
        (2020, 0.95), (2026, 1.00), (2035, 1.20), (2040, 1.35),
    ]
    if year <= anchors[0][0]:
        return anchors[0][1]   # 1986 이전 정책은 추후 별도 확정(현재 게임 허용범위 밖)
    if year >= anchors[-1][0]:
        return anchors[-1][1]   # 2040 이후 정책은 추후 별도 확정
    for (y1, v1), (y2, v2) in zip(anchors, anchors[1:]):
        if y1 <= year <= y2:
            t = (year - y1) / (y2 - y1)
            return v1 + (v2 - v1) * t
    return anchors[-1][1]


def _apply_soft_cap(multiplier: float, threshold: float = 1.5, damp: float = 0.3) -> float:
    """[2026-07 신설, v4; 2026-08 재조정] 이적료 복합배율(리그×포지션×명문×
    계약×나이×잠재력)이 전부 곱연산이라, 조건이 몰리면(SS급+명문팀+ST+21세
    이하+계약5년+큰 잠재력 gap) 개별 배율의 의도보다 훨씬 커지는 문제가
    있었다 — 앵커에서 2800억으로 잡아놔도 최종 5000억대까지 튀는 식.
    threshold를 넘는 초과분에만 damp 비율을 적용해 극단값만 눌러준다
    (평범한 선수는 threshold 밑이라 전혀 영향 없음).
    [2026-08 재조정, 신민용+GPT 검토 확정] 실측 결과 OVR97/SS급/ST/24세/
    계약4년처럼 "흔한 우수 매물" 조합만으로도 combined_mult가 1.76~2.20까지
    나와서, 기존 1.6/0.4로는 여전히 최종값이 4600억~9200억까지 튀었다
    (네이마르 실제 역대 최고 이적료 3550억을 이미 넘김). threshold를
    1.6→1.5로, damp를 0.4→0.3(초과분 압축을 더 강하게)로 조정 — "기본값을
    낮추기보다 초과분 압축률을 높인다"는 방향으로, 평범~우수 선수 구간은
    그대로 두고 극단적으로 조건이 몰린 경우만 더 세게 눌린다."""
    if multiplier <= threshold:
        return multiplier
    return threshold + (multiplier - threshold) * damp


def _base_market_value_eok(ovr: int) -> float:
    """OVR → 기본 시장가치(억원), 연봉과 완전히 독립된 축.
    [2026-07 재설계, 신민용 지적: "연봉×배수 구조면 사우디처럼 연봉만 높은
    리그의 시장가치까지 같이 폭증한다 — 호날두(연봉 높음/시장가치 낮음)
    vs 야말(연봉 낮음/시장가치 높음)처럼 둘은 다른 축이어야 한다"]
    실력만으로 결정되는 기본가치를 구간별 앵커 포인트로 고정하고, 구간
    안에서는 지수보간한다. 리그 재정력은 이 값에 ±20~30%만 얹는다
    (아래 _market_value_league_mult).

    [2026-08 재조정, 신민용+GPT 검토 확정, v5] 실측 현실 이적료(2017~2023
    역대 상위권: 네이마르 3550억/음바페 2880억/펠릭스·엔조·라이스·그리즈만·
    그릴리시·루카쿠·포그바 1680~2320억)를 OVR 대응 기준점으로 다시 잡았다.
    "역대 최고 이적료급 선수 = OVR100"이라는 원칙 아래, 90~100 구간을
    OVR90=500억(리그 정상급/빅클럽 주전) ~ OVR100=4500억(게임 내 유일급)
    으로 재설정 — 소프트캡(threshold=1.5/damp=0.3)과 함께 적용했을 때
    "평범한 월드클래스는 1000~2500억, 역대급은 3000~4500억, 극단적으로
    조건이 몰린 역사적 이벤트만 최대 ~5000억"이 되도록 역산했다. 90 미만
    구간(대중적인 선수층)은 기존 곡선을 그대로 유지 — 이번 재조정은
    "최상위권이 현실보다 과하게 부풀던" 문제만 겨냥한다.
    """
    anchors = [
        (40, 0.02), (60, 0.1), (70, 3), (75, 8), (80, 20),
        (82, 35), (85, 80), (88, 200), (90, 500), (92, 900),
        (94, 1500), (95, 1860), (96, 2300), (97, 2760), (98, 3300),
        (99, 3850), (100, 4500),
    ]
    if ovr <= anchors[0][0]:
        return anchors[0][1]
    if ovr >= anchors[-1][0]:
        return anchors[-1][1]
    for (o1, v1), (o2, v2) in zip(anchors, anchors[1:]):
        if o1 <= ovr <= o2:
            t = (ovr - o1) / (o2 - o1)
            # 로그보간 — 구간 안에서도 위로 갈수록 급격히 커지는 곡률 유지
            import math
            lv1, lv2 = math.log(max(v1, 0.001)), math.log(max(v2, 0.001))
            return math.exp(lv1 + (lv2 - lv1) * t)
    return anchors[-1][1]


# [2026-07 신설] 리그 재정력은 시장가치에 20~30%만 반영(연봉만큼 크게
# 흔들지 않음). 등급별 기본값 + 나라별 역보정(오일머니 리그처럼 "연봉은
# 높아도 시장가치는 오히려 낮아야 하는" 예외 케이스).
# [2026-07 v4 재조정] SS 1.20→1.15로 하향 — 소프트캡 신설과 별개로,
# 개별 배율 자체도 조금씩 낮춰서 극단값 도달을 더 어렵게 한다는 취지.
MARKET_VALUE_GRADE_MULT = {
    "SS": 1.15, "S": 1.05, "A": 0.90, "B": 0.70,
    "C": 0.50, "D": 0.35, "E": 0.25, "F": 0.15,
}
MARKET_VALUE_COUNTRY_MULT = {
    # [2026-07 재조정, 신민용 지적: "사우디가 전부 ×0.55면 '기존 스타
    # 이적'과 '22살 유망주 영입'을 구분 못 한다 — 알힐랄이 젊은 브라질
    # 유망주를 700억에 사 오는 경우도 있는데, 국적만으로 저평가되는
    # 셈"] 0.55(전체 역보정) → 0.8로 완화. 나이별 세분화(노장 0.55 /
    # 유망주 1.0)는 ai_players에 나이 컬럼이 생겨야 가능해 5.2절 과제로
    # 남긴다 — 지금은 그 중간값으로 절충.
    "사우디아라비아": 0.8,
    "카타르":        0.8,
    "아랍에미리트":  0.8,
    "브라질":        1.15,   # 유망주 생산·유럽 진출 전 단계 시장이 강함
}


# [2026-07 신설, 신민용 지적: "같은 OVR90이어도 ST가 CB보다 비싼 게
# 현실"] 포지션별 시장가치 배수. position 인자가 없으면(하위호환) 1.0.
POSITION_MARKET_MULT = {
    # [2026-07 재조정, 신민용 지적: "반다이크·그바르디올·루벤 디아스처럼
    # 최근 시장에서 CB도 공격수 못지않게 비싸다 — GK 0.75는 너무 FM식"]
    "ST": 1.15, "CF": 1.15, "LW": 1.10, "RW": 1.10,
    # [2026-07 v4 재조정] 시장가치 앵커 근거로 인용한 실측 사례(엔조
    # 페르난데스 약 1800억, 카이세도 약 2000억)가 둘 다 CDM인데 정작
    # 배율은 CM과 같은 1.00(평균)이었다 — 근거 데이터와 배율표가 안 맞는
    # 모순. 최근 시장에서 CDM이 확실히 비싸졌다는 지적도 반영해 CAM
    # 근처로 상향.
    "CAM": 1.10, "CM": 1.00, "CDM": 1.08,
    "LB": 0.95, "RB": 0.95, "LWB": 0.95, "RWB": 0.95,
    "CB": 1.05, "GK": 0.85,
}


def _market_value_league_mult(grade: str, country: str = None) -> float:
    base = MARKET_VALUE_GRADE_MULT.get(grade, 0.5)
    if country and country in MARKET_VALUE_COUNTRY_MULT:
        return MARKET_VALUE_COUNTRY_MULT[country]
    return base


def _market_value_prestige_mult(country: str = None, team_name: str = None,
                                 tier: int = 1) -> float:
    """[2026-08 재설계, 신민용 확정: "prestige_clubs.py 안 팀만 프리미엄
    받던 구조(48개국 중 9개국만 적용) → 명문 등급(prestige_level) 기반으로
    전환"] 예전엔 국가별 하드코딩 배수 하나로 이적료·연봉을 똑같이
    올렸는데, 이제 이적료는 data.prestige_clubs.prestige_fee_mult()가
    "레벨(1/2/3) × 국가 열기(약하게, 가중치 0.2)"로 계산한다 — 레벨 구분이
    없던 예전과 달리 세계적 초명문(레벨3)과 전통 강호(레벨1)가 다른
    프리미엄을 받고, 잉글랜드/스페인/독일/이탈리아/프랑스처럼 예전엔
    프리미엄이 0이었던 나라의 명문팀도 이제 레벨 기반 기본 프리미엄을
    받는다."""
    if not (team_name and country):
        return 1.0
    from data.prestige_clubs import prestige_fee_mult
    return prestige_fee_mult(country, team_name)


def _get_club_strength(team_id) -> float:
    """[2026-08 신설, STEP3: club_strength 경제 연결] team_id로 그 팀의
    현재 club_strength(동적 팀 체급, [-10,12] 범위, game_engine의 강등
    스노우볼 방지/momentum 시스템과 동일한 값)를 조회한다. economy.py는
    원래 DB 의존 없는 순수 함수 모음이지만, 바로 아래 _team_rank_status_mult
    가 이미 team_id로 DB를 조회하는 선례가 있어 같은 패턴(지연 import,
    실패 시 중립값 반환)을 따른다."""
    if not team_id:
        return 0.0
    try:
        from database import get_conn
        conn = get_conn()
        row = conn.execute("SELECT club_strength FROM teams WHERE id=?", (team_id,)).fetchone()
        conn.close()
        return (row["club_strength"] or 0.0) if row else 0.0
    except Exception:
        return 0.0


def _club_strength_fee_mult(team_id) -> float:
    """[2026-08 신설] 이적료에 얹는 팀 체급 보정 — "역사는 없지만 지금
    강한 팀"도 영입 경쟁력이 있어야 한다는 설계 의도(신민용 확정). club_
    strength[-10,12]를 0~1로 정규화해 0.90(최약)~1.15(최강) 범위로 매핑.
    경제 스노우볼 우려(강팀→비싼 영입→더 강해짐)에 대한 안전장치: club_
    strength는 실제 순위 성적으로만 갱신되지 돈을 쓴다고 오르지 않으므로
    ("돈→영입→성적→club_strength" 한 단계를 항상 거치고, 그 사이 매 시즌
    0.85배 감쇠가 걸림) 이 배율 자체가 순환을 직접 만들지 않는다. 처음엔
    좁은 범위로 시작 — 필요시 폭만 조정하면 됨."""
    cs = _get_club_strength(team_id)
    norm = max(0.0, min(1.0, (cs + 10) / 22))
    return 0.90 + norm * 0.25


def _club_strength_salary_mult(team_id) -> float:
    """[2026-08 신설] 연봉에 얹는 팀 체급 보정 — 이적료보다 좁은 범위
    (0.95~1.10)로, "지금 강팀이라고 연봉을 확 더 주진 않는다"는 설계
    의도(이적료=지불 의사, 연봉=선수 협상력이라는 역할 분리와 동일한
    원칙)."""
    cs = _get_club_strength(team_id)
    norm = max(0.0, min(1.0, (cs + 10) / 22))
    return 0.95 + norm * 0.15


def _team_rank_status_mult(team_id, tier: int = 1, season=None) -> float:
    """[2026-09 최적화 래퍼] 계산 본체는 _team_rank_status_mult_uncached.

    이 함수는 이적시장 한 번에 4,438회 불리는데, 매번 teams SELECT +
    get_league_standings(순위표 재집계)를 새로 돈다(cProfile 실측: 누적
    2.0s로 이적시장 시간의 상당 부분). 결과는 (team_id, tier, season)
    만으로 결정되지만 순위표는 경기가 치러지면 바뀌는 '가변' 데이터라
    프로세스 수명 캐시는 위험하다 — 그래서 경기가 단 한 경기도 치러지지
    않는 구간(이적시장 루프)에서만 호출부가 begin_fee_batch() /
    end_fee_batch()로 명시적으로 열고 닫는 캐시를 쓴다. 배치 밖에서는
    캐시가 아예 비활성이라 예전과 100% 동일하게 매번 새로 계산한다.
    본체는 순수 조회라 같은 입력이면 같은 값이 나오므로, 배치 구간
    안에서 캐시를 써도 반환값이 달라지지 않는다."""
    if not _FEE_BATCH["on"]:
        return _team_rank_status_mult_uncached(team_id, tier, season)
    _ck = (team_id, tier, season)
    _rank_cache = _FEE_BATCH["rank"]
    _v = _rank_cache.get(_ck)
    if _v is None:
        _v = _team_rank_status_mult_uncached(team_id, tier, season)
        _rank_cache[_ck] = _v
    return _v


# ── [2026-09 최적화] 이적료 산정 배치 구간 ───────────────────────────
# ai_lifecycle._transfer_market 처럼 "그 구간 동안 경기 결과·팀 순위가
# 절대 바뀌지 않는" 루프가 begin/end로 감싸면, 그 안에서만 순위표 조회
# 결과를 재사용한다. 반드시 try/finally로 짝을 맞춰 닫아야 한다 —
# 안 닫으면 다음 주차 경기 결과가 반영 안 된 옛 순위가 계속 쓰인다.
_FEE_BATCH = {"on": False, "rank": {}}


def begin_fee_batch():
    _FEE_BATCH["rank"].clear()
    _FEE_BATCH["on"] = True


def end_fee_batch():
    _FEE_BATCH["on"] = False
    _FEE_BATCH["rank"].clear()


# 위 _fee_affordability_cap이 쓰는 순수 함수 메모(프로세스 수명 캐시로
# 안전한 이유는 그 호출부 주석 참고).
_TOP_SALARY_CACHE: dict = {}


def _team_rank_status_mult_uncached(team_id, tier: int = 1, season=None) -> float:
    """[2026-07 신설] "같은 등급이라도 그 리그 안에서 상위권/하위권이면
    협상력이 다르다"는 지적 — 구단 재정 시스템은 안 만들고, 이미 있는
    "현재 리그 순위"만 가볍게 반영한다(±5% 이내). 명문팀 리스트 밖의
    일반 팀들 사이에서도 "리그 상위권팀 vs 하위권팀" 차이를 조금
    만들어준다. 순위를 못 구하면(팀ID 없음, 시즌 초반 등) 중립(1.0).

    [주의] teams.wins/draws/losses는 예전에 스케줄 재생성 버그로 부풀던
    캐시 컬럼이라 여기서 직접 안 쓰고, 이미 match_results 기준으로
    정확하게 재계산해주는 get_league_standings()를 그대로 재사용한다."""
    if not team_id or tier != 1:
        return 1.0
    try:
        from game_engine import get_league_standings
        from database import get_conn
        conn = get_conn()
        row = conn.execute("SELECT league_id FROM teams WHERE id=?", (team_id,)).fetchone()
        if not row:
            conn.close()
            return 1.0
        league_id = row["league_id"]
        conn.close()
        standings = get_league_standings(league_id, season=season)
        if not standings or len(standings) < 4:
            return 1.0
        rank = next((i for i, t in enumerate(standings) if t.get("id") == team_id), None)
        if rank is None:
            return 1.0
        pct = rank / max(1, len(standings) - 1)   # 0=1위, 1=꼴찌
        if pct <= 0.20:
            return 1.05
        if pct >= 0.80:
            return 0.97
        return 1.0
    except Exception:
        return 1.0


CONTRACT_MULT = {0: 0.6, 1: 0.75, 2: 0.9, 3: 1.0, 4: 1.1}
CONTRACT_MULT_5PLUS = 1.2


def _contract_mult(contract_remaining_years) -> float:
    """[11차 설계] 계약기간 계수 — "선수 실력 보정"이 아니라 "판매
    협상력 보정"이다. None(모름/AI 선수 등 데이터 없음)이면 1.0(중립).
    0년(진짜 계약만료/FA)은 estimate_transfer_fee()에서 exit_type으로
    먼저 걸러지므로 여기까지 오면 "계약 중이지만 얼마 안 남음"으로
    취급한다."""
    if contract_remaining_years is None:
        return 1.0
    if contract_remaining_years >= 5:
        return CONTRACT_MULT_5PLUS
    return CONTRACT_MULT.get(max(0, int(contract_remaining_years)), 1.0)


def _age_mult(age) -> float:
    """나이 계수 — "영향도 캡" 방식(순수 곱연산 폭주 방지). None이면 1.0."""
    if age is None:
        return 1.0
    if age <= 21:
        raw = 1.75
    elif age <= 25:
        raw = 1.35
    elif age <= 29:
        raw = 1.0
    elif age <= 33:
        raw = 0.8
    else:
        raw = 0.5
    return 1.0 + (raw - 1.0) * 0.5   # 영향력을 절반으로 완화


def potential_mult(current_ovr, talent_cap) -> float:
    """잠재력 계수 — talent_cap(전성기 최대 OVR, 기존 필드 재사용)과
    현재 OVR의 gap이 클수록(=아직 다 안 큰 유망주일수록) 프리미엄이
    붙는다. gap에 current_ovr 비례 가중치(quality)를 곱해서, "현재
    OVR70·gap25"인 선수가 "현재 OVR85·gap10"인 완성형 선수보다
    비싸지는 역전을 완화한다.

    [2026-07 v4 재조정] 나이 배율과 잠재력 배율이 둘 다 "아직 안 큰
    유망주"에게 겹쳐 붙어서 중복 반영되는 느낌이 있다는 지적 — 계수를
    0.03→0.015로 절반 낮춘다(예: OVR90·gap10이면 기존 +27% → 현재 +13%
    수준으로 완화).
    """
    if not talent_cap or talent_cap <= current_ovr:
        return 1.0
    gap = talent_cap - current_ovr
    quality = current_ovr / 100.0
    return 1.0 + gap * 0.015 * quality


def _form_fee_mult(form_score) -> float:
    """[2026-08 신설, 15-2-G → 2026-08 15-5 폐기 예정] calc_season_form_
    score()의 form_score(0~1)를 이적료 배율(0.85~1.10)로 직접 변환하던
    구 방식. 실제 호출부(game_engine.py) 어디에서도 form_score를 넘기지
    않아 사실상 미사용 상태였다 — 15-5에서 effective_ovr 기반 비율
    방식(_fee_form_mult)으로 대체한다. 하위 호환을 위해 함수 자체는
    남겨두되 estimate_transfer_fee 내부에서는 더 이상 호출하지 않는다.
    """
    if form_score is None:
        return 1.0
    form_score = max(0.0, min(1.0, form_score))
    anchors = [(0.00, 0.85), (0.40, 0.94), (0.50, 1.00), (0.65, 1.05), (0.80, 1.10)]
    if form_score <= anchors[0][0]:
        return anchors[0][1]
    if form_score >= anchors[-1][0]:
        return anchors[-1][1]
    for (x1, y1), (x2, y2) in zip(anchors, anchors[1:]):
        if x1 <= form_score <= x2:
            frac = (form_score - x1) / (x2 - x1)
            return y1 + (y2 - y1) * frac
    return 1.0


def _fee_form_mult(ovr, effective_ovr) -> float:
    """[2026-08 신설, 15-5] 이적료의 폼/시장가치 보정 — 연봉(_calc_offer_
    salary)과 같은 원칙(effective_ovr로 원본 OVR을 직접 대체하지 않고,
    기존 이적료 곡선에서 두 값의 비율만 뽑아 보정계수로 재사용)을
    따르되, 감쇠폭은 독립적으로 정한다(신민용+GPT 확정 — 연봉의
    sqrt+0.70을 그대로 복붙하지 않음).

    실측 결과 이적료 곡선(_base_market_value_eok)은 OVR80~89 구간에서
    연봉 곡선보다 훨씬 가파르다(10 OVR 차이로 20억→500억, 25배) — 이
    구간에서 raw ratio를 그대로 쓰면 심한 부진 한 시즌만으로 이적료가
    -73%까지 빠지는 등 비현실적으로 요동친다. sqrt로는 충분히 완충되지
    않아(같은 구간 -47~-49%) 세제곱근(ratio**(1/3))을 쓴다 — 가장 가파른
    구간(OVR80~89)에서 최대 감쇠(form=0.0, effective_ovr -5)를 줘도
    -38.7%로 수렴해 하한(0.60, 최대 -40%)에 거의 안 걸린다. 반대로
    OVR100 근접 구간은 곡선이 상단에서 평평해져(100 이상 전부 4500억
    고정) ratio 자체가 1에 가까워, 별도 상단 케어 없이도 "메시급 선수가
    한 시즌 부진했다고 헐값에 풀리는" 문제가 재현되지 않는다(104 OVR,
    최대 감쇠 기준 실측 -2.6%).

    effective_ovr가 ovr보다 크거나 같으면(폼 보정 없음, 예: FA/첫 입단)
    1.0을 반환한다."""
    if effective_ovr is None or effective_ovr >= ovr:
        return 1.0
    base = _base_market_value_eok(ovr)
    if base <= 0:
        return 1.0
    adj = _base_market_value_eok(effective_ovr)
    ratio = adj / base
    return max(0.60, min(1.0, ratio ** (1 / 3)))


# [2026-08 신설, 15-3-B] tier별 "이적료 = 구단 최고연봉 지불여력 × N배" 배수.
# 처음부터 확정값이 아니라 10~30배 후보군 중 시뮬레이션으로 고른 값 —
# 아래 calibration 참고. tier가 낮을수록(하위리그) 배수도 낮게 — 하위
# 리그는 애초에 "거액 이적" 개념 자체가 약하다는 설계 의도.
FEE_TO_SALARY_MULT = {1: 5, 2: 4, 3: 3, 4: 2}


def _fee_affordability_cap(country, tier, team_name, team_id, year,
                            strength_mult=None) -> float:
    """[2026-08 신설, 15-3-B] "이 구단이 일반적으로 감당할 수 있는 이적료의
    상한"(억원) — "이 가격에 반드시 살 수 있다"가 아니라 지불여력의 대략적
    상한선. 이미 검증된 연봉 캡 인프라(_calc_salary의 COUNTRY_SALARY_CAP/
    SALARY_CURVE_OVERRIDE/LOWER_TIER_SALARY_CAP)에서 "이 구단이 최상급
    선수(OVR99)에게 낼 수 있는 최고 연봉"을 구해, 그 금액의 N배(tier별
    FEE_TO_SALARY_MULT)를 이적료 상한으로 삼는다 — 새로운 200개국 이적료
    테이블을 또 만들지 않고 기존에 검증된 국가별 경제력 서열을 그대로
    재사용한다.

    [중요] team_name은 일부러 안 넘긴다 — _calc_salary가 team_name을 받으면
    명문팀 프리미엄(prestige_salary_mult)까지 곱해버리는데, estimate_
    transfer_fee의 raw_fee 쪽에서 이미 prestige_mult(1.664 등)를 곱하고
    있어서 여기서 또 곱하면 이중 반영된다(GPT 지적 사항). 국가×tier
    경제력만 반영하고, club_strength만 별도로 좁게(0.9~1.15) 얹는다.

    strength_mult: [2026-08 성능수정, 프로파일링으로 확인] 호출부
    (estimate_transfer_fee)가 이미 자기 raw_fee 계산에 쓰려고
    _club_strength_fee_mult(team_id)를 한 번 구해두는데, 이 함수가
    그 값을 안 받고 또 스스로 구하면 같은 이적료 추정 1건마다
    teams 테이블 SELECT가 2번씩 나갔다(둘 다 완전히 같은 team_id,
    같은 값). 미리 계산해둔 값을 넘겨받으면 그대로 재사용하고,
    안 넘기면(하위호환) 예전처럼 직접 구한다 — 결과값은 항상 동일."""
    from constants import get_league_grade
    wealth = get_league_grade(country, "F") if country else "F"
    # [2026-09 최적화] 이 _calc_salary 호출은 (wealth, tier, country, year)
    # 네 값만으로 결정되는 순수 함수다 — team_name/team_id를 일부러 안
    # 넘기므로(위 docstring) 명문팀·구단체급 보정이 끼어들 여지가 없고,
    # _calc_salary 자체도 random/DB를 전혀 안 쓴다(ast 확인). 그런데
    # 이적시장 한 번에 98,341회 호출되며 매번 같은 값을 다시 계산하고
    # 있었다(cProfile: 누적 1.5s). 순수 함수이므로 프로세스 수명 동안
    # 캐시해도 값이 달라질 수 없다 — 상수 테이블은 런타임에 안 바뀌고
    # year는 키에 포함돼 있다.
    _fk = (wealth, tier, country, year)
    top_salary_thousand = _TOP_SALARY_CACHE.get(_fk)
    if top_salary_thousand is None:
        top_salary_thousand = _calc_salary(wealth, tier, 99, country=country,
                                            team_name=None, year=year, team_id=None)
        _TOP_SALARY_CACHE[_fk] = top_salary_thousand
    top_salary_eok = top_salary_thousand / 100_000
    mult = FEE_TO_SALARY_MULT.get(tier, FEE_TO_SALARY_MULT.get(4, 8))
    cap = top_salary_eok * mult
    # club_strength만 좁게 반영(prestige 중복 방지, 위 docstring 참고)
    if strength_mult is None:
        strength_mult = _club_strength_fee_mult(team_id) if team_id else 1.0
    cap *= strength_mult
    return cap


def _apply_fee_affordability(raw_fee_eok, affordability_cap_eok,
                              hard_cap_mult=1.6, damp=0.35, tail_damp=0.03) -> float:
    """[2026-08 신설, 15-3-B] raw_fee(억원)가 구단 지불여력(affordability_
    cap)을 넘으면 초과분만 압축한다(2단계: soft compression + tail damp).
    affordability 이내면 그대로, 초과분은 damp(35%)만 반영.

    [2026-08 재조정, 신민용 리포트: "K4/K2 하위 구단은 OVR70이든 90이든
    이적료가 완전히 똑같다"] 원래는 hard_cap_mult(1.6)에서 min()으로 완전히
    잘라냈는데, 이러면 K4처럼 affordability_cap 자체가 작은 구단은 어느
    OVR을 넣어도 그 상한에 눌려붙어 OVR 구분이 통째로 사라졌다 — 예전에
    salary 쪽 `_cap_relief_mult`에서 겪었던 것과 완전히 같은 계열의
    평탄화 버그. 같은 해법 적용: hard_cap_mult 지점에서 완전히 멈추지
    않고, 그 이후로도 아주 완만하게(tail_damp=3%) 계속 증가시켜서 OVR
    정보가 특정 구간부터 사라지는 일이 없게 한다(비싸지긴 하지만 절대
    평평해지지 않음).
    """
    if affordability_cap_eok <= 0:
        return raw_fee_eok
    ratio = raw_fee_eok / affordability_cap_eok
    if ratio <= 1.0:
        return raw_fee_eok
    # damp 구간(1.0~hard_cap_mult)이 끝나는 지점의 raw ratio를 역산 —
    # 그 지점까진 기존과 동일한 공식, 그 이후는 tail_damp로 이어붙인다.
    ratio_at_hardcap = 1.0 + (hard_cap_mult - 1.0) / damp
    if ratio <= ratio_at_hardcap:
        compressed_ratio = 1.0 + (ratio - 1.0) * damp
    else:
        compressed_ratio = hard_cap_mult + (ratio - ratio_at_hardcap) * tail_damp
    return affordability_cap_eok * compressed_ratio


def estimate_transfer_fee(grade, tier, ovr, country=None, team_name=None,
                          position=None, exit_type=None, age=None,
                          talent_cap=None, contract_remaining_years=None,
                          year=None, team_id=None, season=None, debug=False,
                          form_score=None, effective_ovr=None, player_id=None, _raw_2026=False, _memo=None):
    """선수 시장가치(이적료 추정치, 천원 단위).

    exit_type: [11차 신설] "계약만료"면 진짜 FA — 다른 계수 계산 없이
      즉시 0을 반환한다(3.11/3.13절). "6개월 남음"과 "진짜 계약 끝남"을
      contract_remaining_years 숫자만으로 구분하면 위험해서, 이 판정을
      계산의 가장 첫 단계로 명시적으로 분리했다.
    age, talent_cap, contract_remaining_years: [11차 신설] 없으면(None,
      AI 선수 등) 전부 중립(1.0)으로 하위호환. my_player는 이미
      age/talent_cap/contract_end_year 필드가 다 있어 바로 연결 가능.
    year: [2026-07 v4 신설] 게임 내 현재 연도 — economy_index(year)로
      시대별 배율을 곱한다. None이면(하위호환) 1.0(2026년 기준, 배율
      없음)으로 취급 — 호출부가 아직 year를 안 넘기는 경우에도 기존과
      동일하게 동작.
    team_id, season: [2026-07 v7 신설, 신민용 지적: "같은 등급 안에서도
      팀별 위상 차이가 있어야 한다"] 있으면 _team_rank_status_mult로
      "그 리그 안에서 상위권/하위권인지"를 가볍게(±5%) 반영한다. 없으면
      (AI 선수 등 기존 호출부) 중립(1.0)으로 하위호환.
    effective_ovr: [2026-08 신설, 15-5] game_engine.calc_effective_ovr()
      로 구한 "시장 평가용 OVR". 있으면 _fee_form_mult()로 이적료를
      보정한다 — 폼/부상으로 낮아진 시장가치를 반영. None이면(하위호환)
      보정 없음. form_score는 15-5 이전 방식의 잔재 파라미터로, 현재는
      넘겨도 무시된다(effective_ovr로 대체됨 — _form_fee_mult는 더 이상
      호출하지 않음).
    """
    if exit_type == "계약만료":
        return 0

    # [2026-12-22 성능 — 결과 동일] 아래 덩어리(2026년 기준 가격)는 선수 개인과 무관하게 (등급·부수·OVR·나라·포지션)만으로
    # 정해진다 — 이적시장이 넘긴 _memo(시장 한 번만 쓰는 dict)가 있으면 같은 조건은 한 번만 계산한다. 선수별 순위
    # 보정(rank_adjust)과 시대 배율은 예전처럼 선수마다 계산한다. 팀·나이·계약 등을 넘긴 호출은 재사용하지 않는다.
    _bk = _bv = None
    if (_memo is not None and not debug and team_name is None and team_id is None and age is None and talent_cap is None
            and contract_remaining_years is None and effective_ovr is None):
        _bk = (grade, tier, ovr, country, position)
        _bv = _memo.get(_bk)
    if _bv is not None:
        val_eok, _afford_cap, _pre_cap_2026 = _bv
    else:
        base_eok = _base_market_value_eok(ovr)
        league_mult = _market_value_league_mult(grade, country)
        pos_mult = POSITION_MARKET_MULT.get(position, 1.0) if position else 1.0
        prestige_mult = _market_value_prestige_mult(country, team_name, tier)
        rank_mult = _team_rank_status_mult(team_id, tier, season) if team_id else 1.0
        # [2026-08 신설, STEP3] club_strength(현재 팀 체급) — 명문 리스트와
        # 무관하게 "지금 강한 팀"이면 영입 경쟁력이 올라간다. 팀 이름 있는
        # 명문팀 프리미엄(prestige_mult)과는 독립된 축.
        strength_mult = _club_strength_fee_mult(team_id) if team_id else 1.0
        c_mult = _contract_mult(contract_remaining_years)
        a_mult = _age_mult(age)
        p_mult = potential_mult(ovr, talent_cap)

        # [2026-07 v4 신설] 리그×포지션×명문×계약×나이×잠재력이 전부 곱연산이라
        # 조건이 몰리면(SS급+명문팀+ST+21세 이하+계약5년+큰 잠재력 gap) 개별
        # 배율의 의도보다 훨씬 커지는 문제가 있었다 — 앵커에서 2800억으로
        # 잡아놔도 최종 5000억대까지 튀는 식. 결합배율에 소프트캡을 적용해
        # 평범한 선수는 그대로, 극단적으로 조건이 겹친 경우만 완화한다.
        combined_mult = (league_mult * pos_mult * prestige_mult * rank_mult
                         * strength_mult * c_mult * a_mult * p_mult)
        capped_mult = _apply_soft_cap(combined_mult)

        val_eok = base_eok * capped_mult
        # [2026-08 재설계, 15-5] 이번 시즌 활약 보정 — form_score 직접매핑
        # 방식(_form_fee_mult, 하위호환용으로 남겨두되 더 이상 호출 안 함)
        # 대신 effective_ovr 기반 비율 방식(_fee_form_mult)으로 전환. 하드캡/
        # tier 감쇠보다 먼저(원래 가치를 기준으로 보정) 적용한다.
        val_eok *= _fee_form_mult(ovr, effective_ovr)
        # [2026-08 신설, 15-3-B] 구단 지불여력 압축 — raw_fee가 그 구단이 감당
        # 가능한 상한(_fee_affordability_cap)을 넘으면 초과분만 압축한다.
        # OVR90 선수의 글로벌 시장가(500억)가 K1 중하위팀에도 그대로
        # 노출되던 문제(15-3-A 감사로 확인)를 여기서 막는다. HARD_FEE_CAP_EOK
        # (전세계 공통 절대상한 5000억)보다 먼저 적용 — 구단별 상한이 country
        # 무관 절대상한보다 훨씬 좁은 게 정상이라 순서는 결과에 큰 영향 없지만,
        # "구단 사정으로 먼저 걸러지고, 그래도 남은 극단치만 절대상한이 받는다"
        # 는 의미상 순서를 이렇게 둔다.
        if country and tier:
            # [2026-08 성능수정] strength_mult는 위에서 이미 구해뒀다 — 그대로
            # 넘겨서 _fee_affordability_cap 내부의 중복 DB 조회를 없앤다
            # (반환값은 기존과 동일).
            # [실험 v2.1] 상한도 2026년 기준 가격으로(연도 None = 시대 배율 1.0) — 예전엔 그해 연봉(경제지수
            # 반영)으로 상한을 만든 뒤 마지막에 경제지수를 또 곱해 최상위 거래가 지수 제곱만큼 깎였다.
            _afford_cap = _fee_affordability_cap(country, tier, team_name, team_id, None,
                                                  strength_mult=strength_mult)
            _pre_cap_2026 = val_eok
            val_eok = _apply_fee_affordability(val_eok, _afford_cap)
        else:
            _afford_cap = None
            _pre_cap_2026 = val_eok
        # [2026-08 신설, 신민용+GPT 검토 확정] 소프트캡을 통과해도 극단적으로
        # 조건이 몰리면(명문+고club_strength+어린나이+큰잠재력+긴계약이 전부
        # 겹치는 등) 여전히 크게 튈 수 있어서, "2026년 기준" 절대 상한을 하나
        # 더 둔다 — 역대급 이적이라도 현실 역대 최고 이적료(네이마르 3550억)를
        # 과하게 넘지 않는 선(5000억)에서 멈춘다. 이 캡은 시대 배율
        # (economy_index) 적용 *전* 값에 걸므로, 미래 연도(예: 2040)는 경제
        # 성장분만큼 실제 표시 상한도 자연히 따라 올라간다.
        HARD_FEE_CAP_EOK = 5000
        val_eok = min(val_eok, HARD_FEE_CAP_EOK)
        if tier and tier >= 2:
            val_eok *= max(0.15, 0.55 ** (tier - 1))  # 2부 0.55x, 3부 0.30x ...
        if _bk is not None:
            _memo[_bk] = (val_eok, _afford_cap, _pre_cap_2026)

    # [2026-07 v4 신설] 시대 배율 — 게임은 2001년부터 시작하는데 위 앵커는
    # 전부 2026년 기준이라, 시대감을 살리기 위해 곱한다. 연봉과 동일하게
    # 지수 없이 그대로 적용(2차 검토에서 ^0.8 지수를 시도했으나 2003년
    # 값이 여전히 과하다는 3차 검토를 반영해 1.0으로 통일 — v4 문서 참고).
    # [실험 v2.1] 시대 배율은 여기서 단 한 번 — 2026년 기준 가격(상한·절대상한·하부 리그 배율까지 반영한
    # 값)에 fee_index(year) ** β(가격대). 이후 상한을 다시 걸지 않는다.
    if _raw_2026:
        return val_eok          # [실험 2차] 순위 보정 전 기존 2026 가격(억) — _e_best 계산용
    # [실험 2차] B-보정: 세계 순위 가치로 맞춘다(그 구매 구단 기준 가격 × 순위 가치 ÷ 최고 구매가).
    _rk = None
    try:
        _rk = rank_adjust(ovr, position, player_id, year)
    except Exception:
        RANK_STATS["errors"] += 1
    if _rk is not None:
        val_eok *= _rk["mult"]
        _beta = _rk["beta"]
    else:
        RANK_STATS["errors"] += 1
        _beta = 1.0
    _price_2026 = val_eok
    eidx = (fee_index(year) ** _beta) if year is not None else 1.0
    val_eok *= eidx

    final = int(val_eok * 100_000)  # 억원 -> 천원 단위(_calc_salary와 통일)

    # [2026-07 v6 재조정, 신민용+GPT 검토: "C급 하위권은 연봉 1.126억인데
    # 이적료가 0.132억(연봉의 12%)밖에 안 된다 — 계약 3년 남은 27세면
    # 최소 연봉의 절반 정도는 나오는 게 현실적이다"] 이적료는 원래
    # OVR·등급·역할·계약기간만으로 계산해 연봉과 완전히 독립적인 축으로
    # 설계했는데, C/D급 하위권에서는 그 결과가 "등록비" 수준까지 떨어져
    # 부자연스러웠다. C/D급에 한해 "이적료 최저선 = 연봉의 일정 비율"을
    # 하한으로만 걸어준다(다른 등급은 원래도 이 정도로 낮게 안 떨어지므로
    # 영향 없음). 참고용 연봉은 같은 조건으로 _calc_salary를 내부에서
    # 한 번 더 불러 구한다 — 두 축의 "독립적 계산" 설계 원칙은 그대로
    # 유지하면서, 결과가 비상식적으로 벌어질 때만 안전망으로 개입한다.
    #
    # [2026-09 재확장, 신민용 리포트: "연봉이 3천만원인 선수가 자국 선수일
    # 때 이적료가 100만원 이런 수준까지도 나오던데 이건 말이 안 된다 —
    # 연봉의 1~10배로 나와야 할텐데"] C/D급 하한(25~40%)조차 못 미치는
    # 사례(연봉의 3%)가 나왔다 — C/D 이외 등급(특히 E/F, 향후 등록될
    # 하위권)엔 이 안전망 자체가 아예 없었기 때문. "등급마다 다른 낮은
    # 비율"을 등급별로 하나씩 늘려가는 대신, 모든 등급에 공통으로 "이적료
    # 최저선 = 연봉의 1배"를 건다 — 신민용이 말한 1~10배 범위의 하한과
    # 정확히 일치시킨 것. 위쪽(고배율)은 원래 배율 공식(리그·명문·나이·
    # 잠재력 등)이 자연스럽게 몇 배~수십 배까지 그대로 만들어내므로 별도
    # 상한은 두지 않는다 — 이 안전망은 어디까지나 "비정상적으로 낮게
    # 떨어지는" 하단만 막는다.
    _MIN_FEE_RATIO_OF_SALARY = 1.0
    _sk = ("salary", grade, tier, ovr, country, year) if _bk is not None else None
    ref_salary = _memo.get(_sk) if _sk is not None else None
    if ref_salary is None:
        ref_salary = _calc_salary(grade, tier, ovr, country, team_name, year=year)
        if _sk is not None:
            _memo[_sk] = ref_salary
    fee_floor = int(ref_salary * _MIN_FEE_RATIO_OF_SALARY)
    _floored = final < fee_floor
    if final < fee_floor:
        final = fee_floor
    if FEE_TRACE is not None:
        FEE_TRACE.append((year, ovr, round(_pre_cap_2026, 3), (round(_afford_cap, 3) if _afford_cap else None),
                          round(_price_2026, 3), round(_beta, 4), round(eidx, 5), final, int(_floored),
                          (_rk["rank"] if _rk else None), (round(_rk["mult"], 5) if _rk else None)))

    if debug:
        return {"fee": final, "debug": {
            "base_eok": base_eok, "league_mult": league_mult,
            "position_mult": pos_mult, "prestige_mult": prestige_mult,
            "contract_mult": c_mult, "age_mult": a_mult,
            "potential_mult": p_mult, "rank_mult": rank_mult, "strength_mult": strength_mult,
            "combined_mult": combined_mult,
            "effective_ovr": effective_ovr, "form_mult": _fee_form_mult(ovr, effective_ovr),
            "affordability_cap": _fee_affordability_cap(country, tier, team_name, team_id, year, strength_mult=strength_mult) if country and tier else None,
            "capped_mult": capped_mult, "economy_index": eidx,
            "pre_cap_2026_eok": _pre_cap_2026, "afford_cap_2026_eok": _afford_cap,
            "price_2026_eok": _price_2026, "beta": _beta, "era_mult": eidx, "floored": _floored,
            "rank": (_rk["rank"] if _rk else None), "rank_mult": (_rk["mult"] if _rk else None),
            "rank_value_eok": (_rk["value_eok"] if _rk else None),
        }}
    return final



def _salary_ovr_mult(ovr: int) -> float:
    """OVR → 연봉 배수. 4구간 piecewise.

    구간별 특성:
      OVR40~79: 완만한 상승 (0.08 → 2.00)
      OVR80~89: 가파른 가속 (2.00 → 16.00, 에이스 프리미엄)
      OVR90~92: 완충 (16.00 → 40.00)
      OVR93~99: 급격 (40.00 → 141.60, 월드클래스)

    SS 1부(base 19,996,093천원) 기준:
      OVR82 → 45억/년 (평균)
      OVR87 → 155억/년
      OVR90 → 320억/년
      OVR93 → 800억/년
      OVR99 → 2831억/년 (CAP 3000억)
    """
    if ovr < 80:
        t = max(0.0, (ovr - 40) / 40.0)
        return 0.08 + t ** 2.2 * 1.92        # 40→79: 0.08 → 2.00
    elif ovr < 90:
        t = (ovr - 80) / 10.0
        return 2.0 + t ** 2.5 * 14.0         # 80→89: 2.00 → 16.00
    elif ovr < 93:
        t = (ovr - 90) / 3.0
        return 16.0 + t ** 1.5 * 24.0        # 90→92: 16.00 → 40.00
    else:
        t = (ovr - 93) / 6.0
        return 40.0 + t ** 1.2 * 101.6       # 93→99: 40.00 → 141.60


def _salary_ovr_adj(ovr: int, grade: str, tier: int) -> float:
    """하위 호환 래퍼 — _salary_ovr_mult 위임."""
    return _salary_ovr_mult(ovr)

def _salary_cap_table():
    """등급별 연봉 상한(천원) 테이블. _calc_salary와 _clamp_salary_to_cap이
    같은 값을 쓰도록 한 곳에만 정의해 둔다."""
    return {
        "SS": 50_000_000, "S": 20_000_000, "A": 5_000_000, "B": 1_000_000,
        # [2026-08 재조정, 신민용 제공 실측 데이터 반영] D/E 등급 천장이
        # 각각 5,000만원/2,000만원으로 너무 낮아서, 이번에 반영한 신규
        # 데이터의 D/E급 국가 중 목표 평균연봉이 이 천장보다 높은 나라들
        # (예: 북아일랜드/볼리비아/오만 7,000만원, 리투아니아 5,000만원)이
        # 전부 이 등급 천장에 눌려 있었다. 최댓값 기준으로 여유 있게 상향.
        # [2026-08 재조정, 신민용 제공 실측 데이터 반영] D등급 천장을 tier2/3
        # 목표치(북아일랜드 tier3 2,000만원 등)까지 커버하도록 재상향.
        "C": 450_000, "D": 150_000, "E": 60_000, "F": 10_000,
    }


def _tier_scaled_country_cap(country_cap, tier):
    """[버그수정 2026-07, 신민용 지적: "K1이랑 K2가 둘 다 30억으로 고정"]
    COUNTRY_SALARY_CAP은 나라별 flat 값 하나뿐이라 tier를 전혀 구분하지
    않았다 — 그래서 대한민국처럼 COUNTRY_SALARY_CAP만 있고
    LOWER_TIER_SALARY_CAP은 없는 나라는 K1(1부)이든 K2(2부)든 OVR이 충분히
    높으면 똑같은 상한(30억)에 눌렸다. tier1 대비 비율로 낮춰서 부가
    내려갈수록 확실히 낮아지게 한다(LOWER_TIER_SALARY_CAP이 6개국에
    쓰는 비율과 동일한 스케일)."""
    if tier <= 1 or country_cap <= 0:
        return country_cap
    ratio = {2: 0.35, 3: 0.15, 4: 0.06, 5: 0.025}.get(tier, 0.01)
    return max(1, int(country_cap * ratio))


def _cap_relief_mult(ovr) -> float:
    """[2026-07 신설, 신민용 지적: "브라질이 OVR88 이상 전부 30억으로
    고정 — 네이마르급도 그냥 준수한 선수랑 연봉이 똑같아진다"]
    COUNTRY_SALARY_CAP은 나라 전체에 적용되는 평평한 고정 상한이라, 실측
    앵커 곡선이 없는 나라(6개국 제외 전부)는 재능 등급이 아무리 올라가도
    상한을 넘는 순간부터 연봉이 안 오르는 구조적 결함이 있었다.

    [2026-08 재설계, 신민용 리포트: "K1/K2/K3 OVR65~80대가 전부 같은
    연봉으로 평평하다"] 원래는 OVR<=80을 relief=1.0(캡을 안 풀어줌)으로
    고정한 하드 문턱이었다 — raw salary가 그 구간 안에서 캡을 넘는
    순간부터(캡이 낮은 국가/tier일수록 더 낮은 OVR에서 넘음) OVR80까지
    쭉 평평해지는 게 이 하드 문턱 자체의 구조적 결함이었다(K1은 캡이
    높아서 안 보였을 뿐, K2/K3처럼 캡이 낮은 곳에서는 OVR65~80 전체가
    평평해짐). 문턱을 없애고 OVR 전 구간에서 완만하게 계속 증가하는
    연속함수로 바꾼다 — cap×relief(ovr)가 항상 ovr에 대해 강한 증가함수가
    되므로, raw가 어느 지점에서 캡을 넘어가든 그 이후로도 캡 자체가
    계속 올라가서 평평한 구간이 원천적으로 생기지 않는다.
    평범~프로 구간(OVR40대~70대)은 완만하게, 엘리트(80~94)·월드클래스
    (95+)로 갈수록 더 가파르게 풀어주는 볼록(convex) 곡선은 기존 설계
    의도를 그대로 유지한다(그냥 계단이 아니라 매끄럽게 이어질 뿐).
    """
    if ovr is None:
        return 1.0
    ovr = max(40, min(105, ovr))
    t = (ovr - 40) / (105 - 40)   # 0.0(OVR40) ~ 1.0(OVR105+)
    return 1.0 + (t ** 3) * 5.0    # OVR40: 1.0배 ~ OVR105: 6.0배, 항상 매끄럽게 증가


def _clamp_salary_to_cap(sal, wealth, country=None, tier=1, is_special=False, ovr=None, talent_tier=None, year=None):
    """[버그수정 2026-07, 신민용 지적] 등급/국가별 연봉 상한 최종 안전망.

    _calc_salary는 자기 내부에서만 캡을 체크하는데, 재계약 협상 성공
    (_negotiate_renew_contract: old_salary * (1+raise_pct))이나 승격 연봉
    인상(old_salary * mult, 최대 2.00배)처럼 '이미 확정된 old_salary'에
    배율만 곱해 새 연봉을 만드는 경로는 _calc_salary를 아예 거치지 않아서
    등급 캡이 통째로 새고 있었다 — 예: D등급(캡 5천만)이어도 재계약을 몇 번
    성공하거나(회당 +12~30%, 재클램프 없이 계속 복리로 누적) 승격 인상이
    한 번(최대 2.00배)만 걸려도 5천만 → 1억 넘게 쉽게 뚫림.
    이 함수를 old_salary*배율 계산 직후에 반드시 한 번 더 거치게 해서,
    어느 경로로 연봉이 바뀌든 등급 최고 상한을 넘지 못하게 한다.

    [버그수정 2026-07 #2, 신민용 지적: "프랑스가 다 200억으로 고정"] 이
    함수가 등급 범용 캡(_salary_cap_table, S=200억)을 country_cap 유무와
    무관하게 무조건 먼저 적용하고 있었다 — 근데 프랑스/스페인/독일/
    이탈리아/잉글랜드는 COUNTRY_SALARY_CAP이 그 범용 캡보다 훨씬 높게
    (2,050억) 따로 설계돼 있다("역대급 선수는 S급 이상 어디든 ~2,000억
    가능"). _calc_salary 본문(tier1 커브 국가 조기 반환 분기)은 이걸 제대로
    지키는데, 이 clamp 함수는 그 우선순위를 무시하고 낮은 범용 캡으로 먼저
    눌러버려서 오퍼 화면에 뜨는 실제 금액이 항상 200억으로 뭉개졌다 —
    country_cap이 있으면 그걸 우선(더 낮은 범용 캡을 추가로 덧씌우지 않음),
    없을 때만 범용 캡을 쓰도록 순서를 맞춘다.

    [버그수정 2026-07 #3, 신민용 지적: "브라질 OVR88+ 전부 30억 고정"]
    ovr 인자가 주어지면 _cap_relief_mult로 엘리트/월드클래스 구간의 상한을
    완화한다. 기본값 None → 기존 호출부는 하위호환(완화 없음).

    talent_tier: [2026-08 신설] "god"면 등급 캡(_salary_cap_table)은
      뚫도록 둔다 — _calc_salary가 GOD_TIER_SALARY_MULT로 이미 뚫어놓은
      값을 호출부가 안전망 삼아 다시 클램프하면서 도로 눌러버리는 걸
      막기 위함(재계약/이적 오퍼 경로 다수가 두 함수를 순서대로 부른다).
      [2026-08 재수정, 신민용 지적: "유럽 5대리그 연봉이 3천억"] 예전엔
      god이면 이 함수를 통째로 통과(return sal)시켰는데, 그러면 재계약
      인상(old_salary×1.3)이나 승격 인상(×2.0)이 아무 상한 없이 복리로
      누적되는 경로가 열렸다. 이제 국가 캡(COUNTRY_SALARY_CAP)과 하위
      tier 캡은 god이어도 그대로 적용한다 — 국가 캡은 "그 리그에서 나올
      수 있는 최고 연봉"이라 신급 재능이라도 리그를 안 옮기면 넘을 수
      없는 값이기 때문.

    year: [2026-08 신설] 주어지면 캡에 economy_index(year)를 곱한다.
      캡 값 자체가 2026년 기준 앵커라, 안 곱하면 2040년대 재계약이
      2026년 캡에 눌려 오히려 연봉이 깎이는 역전이 생긴다.
      None이면 1.0(하위호환)."""
    from constants import (COUNTRY_SALARY_CAP, LOWER_TIER_SALARY_CAP,
                           SALARY_CURVE_OVERRIDE)
    eidx = economy_index(year) if year is not None else 1.0
    # [2026-08 버그수정, 신민용 지적: "유럽 5대리그에서 연봉 3천억이 찍힌다"]
    # _cap_relief_mult는 "실측 앵커 곡선이 없는 나라"의 평평한 캡이 엘리트
    # 구간을 뭉개는 걸 푸는 장치다(브라질 OVR88+ 전부 30억 고정 수정).
    # 그런데 SALARY_CURVE_OVERRIDE가 있는 tier1 리그(잉글랜드/스페인/독일/
    # 이탈리아/프랑스/사우디/대한민국)는 커브 자체가 이미 OVR별 progression을
    # 갖고 있어 평탄화가 애초에 생기지 않는다 — 여기까지 relief를 곱하면
    # (OVR100에서 4.93배) 잉글랜드 캡이 1조까지 열려서, 재계약/승격 인상이
    # 반복될수록 연봉이 사실상 무한히 불어났다(이게 3천억의 주범).
    # 커브 리그 tier1은 relief 없이 캡을 곧 절대 상한으로 쓴다.
    _curve_tier1 = (tier == 1 and country in SALARY_CURVE_OVERRIDE)
    relief = 1.0 if _curve_tier1 else _cap_relief_mult(ovr)
    country_cap = COUNTRY_SALARY_CAP.get(country, 0) if (country and not is_special) else 0
    if country_cap > 0:
        sal = min(sal, max(1, int(_tier_scaled_country_cap(country_cap, tier) * relief * eidx)))
    elif talent_tier != "god":
        # 국가 캡이 없는 나라에서만 등급 캡으로 폴백 — god은 이 등급 캡을
        # 뚫는다(위 talent_tier 설명 참고).
        cap = _tier_scaled_country_cap(_salary_cap_table().get(wealth, 0), tier)
        if cap > 0:
            sal = min(sal, max(1, int(cap * relief * eidx)))
    if country and not is_special and tier >= 2:
        _lt = LOWER_TIER_SALARY_CAP.get(country, {})
        if _lt:
            lt_cap = _lt.get(tier, _lt[max(_lt.keys())])
            if lt_cap > 0:
                sal = min(sal, max(1, int(lt_cap * relief * eidx)))
    return max(0, int(sal))


# [2026-07 v4 신설, 신민용 지적: "하드 플로어를 쓰니 슬로바키아=우간다=
# 볼리비아가 전부 같은 값이 돼버린다 — 국가 차이가 사라진다"] 처음엔
# max(b, 고정값) 방식으로 했는데, D/E/F급 국가 대부분의 cont_mult가
# 워낙 작아서(0.01~0.08대) 거의 다 같은 플로어에 눌려 국가 간 순위가
# 사라졌다. 고정 바닥 대신 "곱연산 부스트"로 바꿔 순위는 그대로 두고
# 절대 스케일만 올린다 — 목표(신민용 제시: D급 OVR53~63이 0.08~0.30억
# 근방)에 맞춰 역산한 배율(34배)을 D/E/F 공통으로 적용.
_LOW_GRADE_SCALE_BOOST = {"D": 34.0, "E": 34.0, "F": 34.0}


def _calc_salary(grade, tier, ovr, country=None, team_name=None, year=None, team_id=None, talent_tier=None):
    """연봉 계산 (천원 단위).
    wealth 결정 우선순위:
      1) SPECIAL_SALARY_COUNTRIES — 특수 연봉 국가 (사우디/카타르/UAE)
      2) COUNTRY_LEAGUE_GRADE    — 리그 전용 등급 (국대 등급과 분리)
      3) grade 파라미터           — fallback
    나라별 연봉 배율(COUNTRY_SALARY_MULT) 추가 적용:
      같은 등급 내에서도 나라마다 재정 수준이 달라 연봉 차이 반영.
      단, SPECIAL_SALARY_COUNTRIES(사우디 등)는 배율 적용 제외.

    team_name: [2026-07 신설] 주어지면 그 팀이 명문팀(prestige_clubs.py)인지
      확인해서 prestige_salary_mult를 최종적으로 곱한다. OVR 팀간 격차는
      건드리지 않고 "이 팀 소속이면 확실히 더 번다"는 연봉만의 프리미엄.
      기본값 None → 기존 호출부는 전부 하위호환(프리미엄 없음).
    year: [2026-07 v4 신설] 게임 내 현재 연도 — economy_index(year)로
      시대별 배율을 곱한다. None이면(하위호환) 1.0으로 취급.
    team_id: [2026-08 신설, STEP3] 있으면 club_strength(현재 팀 체급)로
      좁은 범위(0.95~1.10)의 연봉 보정을 추가로 곱한다. 기본값 None →
      기존 호출부는 하위호환(보정 없음).
    talent_tier: [2026-08 신설, 신민용 확정: "신급 재능이면 국가별 상한을
      뚫는 초월적 스타 연봉이 나와야 한다"] my_player 전용 파라미터 —
      ai_lifecycle.py는 이 함수를 아예 호출하지 않으므로(AI 선수 급여는
      별도 경로) 완전히 하위호환이다. "god"(신 등급)일 때만 이 함수
      내부의 등급별/국가별 모든 상한(_salary_cap_table, COUNTRY_SALARY_CAP,
      LOWER_TIER_SALARY_CAP)을 통과한 최종값에 GOD_TIER_SALARY_MULT를
      추가로 곱해 뚫고 나간다. worldclass 이하 등급은 이미 talent_cap으로
      OVR 자체가 99 이하로 묶여 있어(TALENT_TIERS 참고) 자연히 그 상한
      근처에서 그치므로, 여기서 별도로 더 누를 필요는 없다.
    """
    eidx = economy_index(year) if year is not None else 1.0
    from constants import (LOWER_LEAGUE_SALARY_OVERRIDE, SPECIAL_SALARY_COUNTRIES,
                           get_league_grade, SALARY_CURVE_OVERRIDE, salary_curve_value,
                           COUNTRY_SALARY_CAP)
    strength_mult = _club_strength_salary_mult(team_id) if team_id else 1.0

    def _apply_prestige(sal):
        # [2026-08 재설계] 국가 하드코딩 배수 → prestige_level 기반
        # (data.prestige_clubs.prestige_salary_mult) 전환. 연봉은 이적료보다
        # 레벨 배율 자체가 약하다(레벨3 기준 1.12 vs 1.25) — "명문에서
        # 뛰는 것 자체가 선수에게 가치"라 연봉 프리미엄은 낮게 유지한다는
        # 설계 의도.
        if team_name and country:
            from data.prestige_clubs import prestige_salary_mult
            return int(sal * prestige_salary_mult(country, team_name))
        return sal

    # [양극화 리그 특례] tier1 + 앵커커브 적용국은 base_year/mult 대신
    # (하위권 OVR→하위권 연봉)~(월드클래스 OVR→최고연봉) 지수보간 곡선을 그대로 사용.
    # 국대등급(grade)과 무관하게 국가명 자체로 판정하므로 SPECIAL 여부와도 독립적.
    if tier == 1 and country in SALARY_CURVE_OVERRIDE:
        sal = salary_curve_value(country, ovr)
        # [2026-08 버그수정, 신민용 지적: "유럽 5대리그에서 연봉이 3천억씩
        # 찍힌다 — 3천억 이상은 사우디 같은 곳에서나 가능하다"] 국가 캡을
        # 배율을 곱하기 *전에* 씌우고 있었다 — 그래서 캡이 사실상 캡이
        # 아니었다. 캡(2,050억)을 통과한 뒤 명문 프리미엄(×1.12·열기) ×
        # 팀 체급(×1.10) × 경제지수(2040년 ×1.35) × god(×1.6)이 차례로
        # 곱해져서 최종 4,959억까지 나왔다. 캡은 "이 리그에서 나올 수 있는
        # 최고 연봉"이라는 뜻이므로, 모든 배율을 다 곱한 *최종값*에
        # 씌워야 한다. 단 캡 값 자체는 2026년 기준 앵커라서 시대 배율
        # (economy_index)만은 캡에도 같이 적용한다 — 안 그러면 2040년대
        # 최상위 구간이 2026년 캡에 통째로 눌려 평평해진다.
        # [2026-11-17 확정, 신민용 승인 — 연봉 0 절삭 수정] 경제지수를 곱한 뒤 정수로 바꾸면 하위 리그의 1~2천원 연봉이 0으로 잘렸다(10시즌 원본 3시드 vs 수정 5시드 검증: 절삭 0건, 연봉 0 비율 9.1%→6.6%, AI 거래·연봉 지표 대조군 범위 안). 지수 곱하기 전 값이 양수면 최소 1천원을 남긴다.
        _pre_idx = _apply_prestige(sal) * strength_mult
        _final = max(0, int(_pre_idx * eidx))
        if _final == 0 and _pre_idx > 0:
            _final = 1
        # [2026-08 신설] god 등급 전용 프리미엄 — 아래 일반 분기와 동일한
        # 로직(_calc_salary docstring의 talent_tier 설명 참고).
        if talent_tier == "god":
            _final = int(_final * GOD_TIER_SALARY_MULT)
        cap = COUNTRY_SALARY_CAP.get(country, 0)
        if cap > 0:
            _final = min(_final, max(1, int(cap * eidx)))
        return _final

    is_special = country and country in SPECIAL_SALARY_COUNTRIES
    if country:
        if is_special:
            wealth = SPECIAL_SALARY_COUNTRIES[country]
        else:
            wealth = get_league_grade(country, grade)
    else:
        wealth = grade


    base_year = {
        # 천원/년. SS 1부 기준, 각 등급 OVR65 평균 주전 목표 연봉으로 역산된 base.
        # 나라별 실제 연봉은 COUNTRY_SALARY_MULT로 조정.
        # tier 비율: 1부=1.0 / 2부≈0.316 / 3부 이하는 LOWER_LEAGUE_OVERRIDE로 관리.
        "SS":{1:19_996_093, 2:6_318_572, 3:2_025_506, 4:1_650_731, 5:1_324_913},
        "S": {1:11_603_489, 2:3_666_703, 3:1_180_000, 4:   77_216, 5:   61_990},
        "A": {1: 2_977_645, 2:  941_397, 3:   45_853, 4:   26_498},
        "B": {1: 1_020_507, 2:  322_480, 3:   19_445, 4:    9_266},
        "C": {1:   562_640, 2:  177_794, 3:    9_936, 4:    6_573},
        "D": {1:    15_425, 2:    4_874, 3:    3_122},
        "E": {1:     6_076, 2:    1_920, 3:    1_234},
        "F": {1:     5_560, 2:    1_757, 3:      605},
    }
    # 등급별 연봉 상한 (천원/년) — 나라별 COUNTRY_SALARY_CAP이 실제 상한 역할.
    # 이 값은 COUNTRY_SALARY_CAP 없는 나라의 최종 안전망.
    # [2026-07] _clamp_salary_to_cap과 값이 어긋나지 않도록 공용 테이블 사용.
    _salary_cap = _salary_cap_table()
    b = base_year.get(wealth, {}).get(tier, 100)

    # 나라×tier 오버라이드 (2부 이하)
    # [버그수정] LOWER_LEAGUE_SALARY_OVERRIDE는 이미 나라별 절대 base값이므로
    #   override 사용 시 cont_mult를 적용하지 않는다.
    #   (기존: override에도 cont_mult 재적용 → K3 의도 150만이 31만으로 축소되는 버그)
    # [버그수정] 원래 tier>=3만 override 대상이라 2부는 항상 base_year×cont_mult
    #   수식으로만 계산됐다. cont_mult가 아주 작은 나라(이란/세네갈/모로코/
    #   스웨덴/덴마크 등)는 이 수식값이 override로 지정된 3부 절대값보다도
    #   낮아져 "2부가 3부보다 싼" 역전이 발생했다. tier==2도 override 대상에
    #   포함시켜, 해당 국가엔 3부보다 확실히 높은 2부 절대값을 지정해 둔다.
    _used_override = False
    if country and tier >= 2:
        _ov = LOWER_LEAGUE_SALARY_OVERRIDE.get(country, {})\
            if not is_special else {}
        if tier in _ov:
            b = _ov[tier]
            _used_override = True

    if b == 0:
        return 0

    # 나라별 연봉 배율: override를 사용하지 않은 경우에만 적용
    # (override는 이미 나라별 절대값 — cont_mult 중복 적용 방지)
    # [2026-07 버그 수정] 나라별 개별 배율(COUNTRY_SALARY_MULT)이 없는
    # 나라는 전부 1.0(=유럽과 동일 재정)으로 처리되고 있었다 — 대륙별
    # 배율(CONTINENT_SALARY_MULT)이 정의만 되고 실제로는 어디서도 안 쓰였기
    # 때문. get_country_salary_mult()가 그 폴백을 실제로 적용한다(나라별
    # 지정 → 없으면 대륙별 배율 → 그것도 없으면 1.0).
    if not is_special and country and not _used_override:
        from constants import get_country_salary_mult
        cont_mult = get_country_salary_mult(country)
        b = int(b * cont_mult)

    if b == 0:
        return 0

    # [2026-07 v4 버그수정, 신민용 지적: "D~F급은 OVR53이든 63이든 경제적
    # 가치가 거의 같다 — 선수 성장→가치 상승 루프가 끊긴다"] D/E/F급은
    # base_year 자체가 워낙 작은데(예: D급 15,425천원) 여기에 국가 배율
    # (많은 나라가 0.01~0.08 수준)까지 곱하면 b가 거의 0에 수렴해서,
    # `_salary_ovr_mult` 곡선이 아무리 정교해도 최종값이 커질 여지가
    # 없었다(곱셈이라 base가 작으면 커브 모양은 그대로여도 절대값이
    # 전부 눌린다). 바닥값을 OVR 비례로 바꾼 것만으론 부족했던 이유가
    # 이거다 — tier1 한정으로 등급별 "유효 최소 base"를 둬서 국가 배율이
    # 아무리 작아도 커브가 실제로 펼쳐질 최소한의 여지를 보장한다.
    # (D=40,000천원 → OVR53~63 연봉 0.10~0.26억, 신민용이 제시한 목표치
    # 0.08~0.30억과 근접하도록 역산 — E/F는 기존 base_year 비율(D 대비
    # E≈0.39배, F≈0.36배)을 그대로 유지해 등급 간 순서는 보존한다.)
    if tier == 1 and wealth in _LOW_GRADE_SCALE_BOOST:
        b = int(b * _LOW_GRADE_SCALE_BOOST[wealth])

    sal = int(b * _salary_ovr_adj(ovr, wealth, tier))
    if wealth == "F" and tier >= 3 and ovr < 38:
        return 0
    # [버그수정] 최저임금 바닥값이 예전엔 tier>=4에 고정 50으로만 적용돼,
    #   3부 계산값이 50 미만인 저평가 국가(말라위/볼리비아 등)에서
    #   "3부<4부" 역전이 났다. 그렇다고 3부도 그냥 50으로 맞추면 이번엔
    #   2부 계산값이 그 50보다 낮은 국가(말레이시아/태국/불가리아 등 저배율국)
    #   에서 "2부<3부(바닥50)" 역전이 새로 생긴다.
    #   → 바닥값 자체를 티어가 낮을수록(숫자가 작을수록) 커지도록 계단식으로
    #     주어 바닥값끼리도 항상 2부>3부>4부>5부 순서가 유지되게 한다.
    # [2026-07 v4 버그수정, 신민용 지적: "E/F급은 OVR33이든 53이든 전부
    # 15만원으로 똑같이 눌린다 — 이건 가난한 리그를 표현한 게 아니라
    # 연봉 함수가 계단화된 것"] 고정 바닥값(예: tier1=150천원)에 걸리면
    # OVR 정보가 통째로 사라졌다 — E/F급은 base_year 자체가 워낙 작아서
    # 거의 항상 이 바닥에 눌렸다. 바닥값을 고정치가 아니라 OVR에 비례하는
    # 값으로 바꾼다(기준 OVR=50 — 이 근방에서 기존 고정 바닥값과 거의
    # 같아지도록 캘리브레이션돼 있어 기존 밸런스와 자연스럽게 이어짐).
    # 티어 간 순서(2부>3부>4부>5부)는 모든 티어에 같은 비율을 곱하므로
    # 그대로 유지된다.
    _floor_by_tier = {1: 150, 2: 110, 3: 80, 4: 60, 5: 50}
    _floor_ref_ovr = 50
    _floor_base = _floor_by_tier.get(tier, 0)
    if _floor_base and b > 0:
        _floor = max(1, int(_floor_base * (ovr / _floor_ref_ovr)))
        if sal < _floor:
            sal = _floor

    # [2026-07 v5 재설계, 신민용+GPT 여러 차례 검토 후 확정: "Floor를
    # max(raw, floor)로 하면 F급처럼 raw가 워낙 작은 등급에서 국가/OVR
    # 차이가 전부 사라진다 — floor를 max가 아니라 가산(+)으로 바꿔야
    # 최저생계는 보장하면서 차이도 살아남는다"] E/F급 tier1에 한해
    # "최저생활보장액"을 max가 아니라 덧셈으로 준다. D급은 이미 기존
    # _LOW_GRADE_SCALE_BOOST만으로 충분히 자연스러운 값이 나오고 있어서
    # (신민용 확인: "슬로바키아는 이미 괜찮다, 괜히 건드리지 마라")
    # 건드리지 않는다 — E/F만 대상.
    _livelihood_addend = {"E": 5_000, "F": 2_000}  # 천원, economy_index 적용 전 기준
    if tier == 1 and wealth in _livelihood_addend:
        sal = sal + _livelihood_addend[wealth]

    # 등급별 연봉 상한 적용
    # [버그수정 2026-07, 신민용 지적: "프랑스뿐 아니라 다른 나라도 다
    # 문제 있을 것 같다"] 실측으로 전체 97개국 스캔해보니, COUNTRY_SALARY_CAP이
    # 없어서 이 범용 등급 캡(_salary_cap[wealth])으로 떨어지는 나라는 전부
    # (68개 국가×OVR 조합 확인) 1부·2부가 OVR95~100에서 완전히 같은 값으로
    # 뭉개지고 있었다 — 이 캡도 tier를 구분 안 했기 때문. 국가별 캡과 동일한
    # 비율로 tier 스케일을 적용한다.
    #
    # [2026-08 버그수정, 신민용 리포트: "K1 OVR70~80이 전부 10.7~12.6억으로
    # 평평하다"] 범용 등급 캡과 국가별 캡(COUNTRY_SALARY_CAP)을 순서대로
    # min()에 넣고 있었는데, 이러면 둘 중 더 낮은 쪽이 항상 이긴다. 대한민국은
    # wealth="B"라 범용 캡이 10억(tier1)인데, COUNTRY_SALARY_CAP은 20억으로
    # 더 높게 잡혀 있다 — 즉 범용 캡이 국가별 캡보다 먼저/무조건 적용되면서
    # 국가별로 더 관대하게 설정해둔 값이 무의미해지고, OVR 60~80대(범용 캡
    # 10억을 넘는 구간)가 전부 같은 값으로 뭉개졌다. 이건 _clamp_salary_to_cap()
    # 에서 이미 한 번 고친 것과 완전히 같은 클래스의 버그다(위 #2 버그수정
    # 주석 "국가별 캡과 동일한 비율" 참고) — 거기선 "country_cap이 있으면
    # 그걸 우선(범용 캡을 추가로 덧씌우지 않음)"으로 고쳤는데, 정작 원본인
    # 이 함수(_calc_salary)에는 그 우선순위가 반영되지 않았다. 동일한
    # 우선순위 규칙을 여기도 적용한다: 국가별 캡이 있으면 그것만 쓰고,
    # 없을 때만(또는 D/E/F처럼 국가별 캡 적용 대상이 아닐 때만) 범용 등급
    # 캡으로 폴백한다.
    # [2026-07 v4 버그수정] D/E/F급은 새로 넣은 _LOW_GRADE_SCALE_BOOST가
    # 이미 그 등급에 맞는 스케일을 보장하는데, 여기에 옛날에(base가 훨씬
    # 작았을 때) 잡아둔 국가별 소액 캡(예: 우간다 12,000천원=0.12억)까지
    # 겹치면 방금 살려낸 OVR 곡선이 다시 그 캡에서 눌려버린다 — D/E/F는
    # 이 국가별 캡 적용에서 제외한다(등급 캡 자체는 그대로 유지, 스케일
    # 제어는 최소 base 쪽으로 일원화).
    _country_cap_applicable = bool(country) and not is_special and wealth not in ("D", "E", "F")
    _country_cap_val = 0
    if _country_cap_applicable:
        from constants import COUNTRY_SALARY_CAP
        _country_cap_val = COUNTRY_SALARY_CAP.get(country, 0)

    _applied_cap = 0   # [2026-08 신설] 실제로 적용된 상한(천원) — 함수 끝에서 최종값 재클램프에 재사용
    if _country_cap_val > 0:
        # 국가별 캡이 있으면 그것만 적용 — 더 낮은 범용 등급 캡을 추가로
        # 덧씌우지 않는다(_clamp_salary_to_cap과 동일한 우선순위).
        _applied_cap = int(_tier_scaled_country_cap(_country_cap_val, tier) * _cap_relief_mult(ovr))
        sal = min(sal, _applied_cap)
    else:
        # [버그수정 2026-07, 신민용 지적: "K1이랑 K2가 둘 다 30억으로 고정"]
        #   이 캡이 tier를 구분 안 해서, LOWER_TIER_SALARY_CAP이 따로 없는
        #   나라(대한민국 등 대부분)는 1부든 2부든 OVR만 높으면 똑같은 국가
        #   상한에 눌렸다. tier별로 비율을 낮춰 적용한다.
        # [버그수정 2026-07 #2, 신민용 지적: "브라질이 OVR88 이상 전부 30억으로
        #   고정 — 네이마르급도 그냥 준수한 선수랑 똑같아진다"] 이 캡도 OVR을
        #   전혀 구분 안 해서, 실측 앵커 곡선이 없는 나라(6개국 제외 전부)는
        #   엘리트 이상 구간이 통째로 평평해지고 있었다. _cap_relief_mult로
        #   엘리트(81~94)·월드클래스(95+) 구간만 상한을 단계적으로 풀어준다.
        cap = _tier_scaled_country_cap(_salary_cap.get(wealth, 0), tier)
        if cap > 0:
            _applied_cap = int(cap * _cap_relief_mult(ovr))
            sal = min(sal, _applied_cap)
    # [버그수정] 양극화 리그(SALARY_CURVE_OVERRIDE 적용국)는 tier1만 재계산돼서
    #   COUNTRY_SALARY_CAP이 tier1 기준 안전망(예: 잉글랜드 550억)으로 상향됐다.
    #   그 캡이 2부 이하에도 그대로 적용되면 "1부보다 2부가 더 비싼" 역전이
    #   생기므로, tier>=2는 별도의 낮은 캡(LOWER_TIER_SALARY_CAP)으로 다시 누른다.
    if country and tier >= 2:
        from constants import LOWER_TIER_SALARY_CAP
        # [버그수정 2026-07] 예전엔 나라별 flat 값 하나를 tier 2~5 전부에
        # 똑같이 적용해서, 2부(챔피언십급)와 5부(세미프로급)가 동일한
        # 상한을 받았다 — 이제 tier별로 나뉜 값을 쓰고, 5부보다 더 깊은
        # tier(예: 6부)가 있으면 가장 낮은(가장 아래 tier) 값으로 폴백한다.
        _lt = LOWER_TIER_SALARY_CAP.get(country, {})
        if _lt:
            lt_cap = _lt.get(tier, _lt[max(_lt.keys())])
            if lt_cap > 0:
                # [2026-08 버그수정, 신민용 리포트: "잉글랜드 2부 OVR70~100이
                # 전부 15억으로 평평하다"] 이 캡만 유일하게 _cap_relief_mult
                # (엘리트/월드클래스 구간 완화, 위 두 캡엔 이미 적용돼 있음)가
                # 빠져 있었다 — 과거 "브라질 OVR88+ 전부 30억 고정" 등 같은
                # 증상을 여러 번 고치면서 이 지점만 누락된 것으로 보인다.
                # 다른 두 캡과 동일한 패턴으로 맞춘다.
                _lt_applied = int(lt_cap * _cap_relief_mult(ovr))
                _applied_cap = _lt_applied if _applied_cap <= 0 else min(_applied_cap, _lt_applied)
                sal = min(sal, _lt_applied)
    # [2026-08 신설, 신민용 확정: "재능이 신급인 선수만 국가별 상한을
    # 뚫는 초월적 스타 연봉이 나와야 한다"] 위 모든 등급별/국가별 상한을
    # 이미 다 통과한 최종값에, god 등급일 때만 추가 프리미엄을 곱한다.
    # my_player가 아니면(talent_tier=None, AI 선수 경로는 이 함수 자체를
    # 안 부름) 전혀 영향 없음 — 완전히 하위호환.
    # [2026-11-17 확정, 신민용 승인 — 연봉 0 절삭 수정] 경제지수를 곱한 뒤 정수로 바꾸면 하위 리그의 1~2천원 연봉이 0으로 잘렸다(10시즌 원본 3시드 vs 수정 5시드 검증: 절삭 0건, 연봉 0 비율 9.1%→6.6%, AI 거래·연봉 지표 대조군 범위 안). 지수 곱하기 전 값이 양수면 최소 1천원을 남긴다.
    _pre_idx = _apply_prestige(sal) * strength_mult
    _final = max(0, int(_pre_idx * eidx))
    if _final == 0 and _pre_idx > 0:
        _final = 1
    if talent_tier == "god":
        _final = int(_final * GOD_TIER_SALARY_MULT)
    # [2026-08 버그수정, 신민용 지적: "연봉 3천억"] 위 커브 분기와 같은
    # 문제 — 캡을 다 씌운 뒤에 명문/팀체급/god 배율이 곱해져서 캡을 그냥
    # 넘어가고 있었다. 방금 실제로 적용한 상한(_applied_cap: 국가캡 또는
    # 등급캡, relief·tier 스케일까지 반영된 값)에 시대 배율만 곱해서
    # 최종값에 한 번 더 씌운다. relief를 그대로 물려받으므로 브라질
    # OVR88+ 평탄화 같은 기존 수정 사항은 깨지지 않는다.
    if _applied_cap > 0:
        _final = min(_final, max(1, int(_applied_cap * eidx)))
    return _final


# ══════════════════════════════════════════════════════════════
# [2026-10 신설, 신민용 확정] 내 선수 전용 연봉 곡선(B단계) + 실적 검증도
# ══════════════════════════════════════════════════════════════
# 문제(신민용 리포트): "커리어도 없는 17세가 OVR만 보고 연봉 390억·이적료 1,400억". 기존
# _calc_salary는 OVR·리그·구단만 보고 나이·실적은 보지 않았다(+신급 ×1.6). 내 선수의 새 계약
# 연봉만 아래 규칙으로 계산한다 — AI 연봉·이적료(_calc_salary/estimate_transfer_fee)와 이미
# 맺은 계약은 그대로다.
#
# 계산 순서(고정):
#   1) 리그 기준 연봉 B_L(OVR, V) — 나이·검증도·구단·경제지수 적용 전, 2026년 기준
#      · 5대 리그 1부: 새 곡선(MY_SALARY_CURVE_EOK, 구간 사이 지수보간) × 리그 배율
#      · 사용자 보정 리그 1부(SALARY_CURVE_OVERRIDE 중 5대 리그 제외 — 사우디·카타르·UAE·
#        중국·K리그·홍콩): 기존 곡선 유지. 기존 곡선이 초봉 상한(MY_SALARY_ROOKIE_CAP_EOK)을
#        넘는 칸만 초봉 상한 + (기존 − 초봉 상한) × min(V,1)² (V=1이면 기존 곡선 그대로)
#      · 그 외 1부(미국 포함): 기존 곡선, 단 같은 OVR 리그1 수준(새 곡선 × 0.55) 상한
#      · 2부 이하: 기존 곡선, 단 바로 위 부 B_L의 60% 상한
#      "기존 곡선" = _calc_salary + _clamp_salary_to_cap(실제 오퍼 경로와 같은 국가·하위 부
#      상한), 구단 정보·경제지수 없이.
#   2) × 나이 배율(B안: 26세 이하는 배율 + (1−배율)×min(V,1)) × 검증 배율(0.20+0.80V)
#      × 구단 배율(명문 × 체급) × 경제지수 × 폼 × 랜덤(호출부)
#   3) 최종 상한 = B_L × 경제지수 × 1.16 × (그 나라 구단 배율 최대 — 축구 열기 반영)
#   4) 2부 이하: 같은 선수의 위 부 기준 지급액(구단 1.0·랜덤 없음)의 60%
#   5) 국가·하위 부 절대 상한(_clamp_salary_to_cap, 경제지수 반영) — 겹치면 낮은 쪽
# 경제지수·구단 배율은 각각 정확히 한 번만 곱한다.
MY_SALARY_CURVE_EOK = ((50, 3.0), (60, 6.0), (70, 12.0), (80, 24.0), (88, 48.0),
                       (90, 96.0), (93, 352.0), (96, 500.0))
MY_SALARY_TOP5_MULT = {"잉글랜드": 1.0, "스페인": 0.9, "독일": 0.8, "이탈리아": 0.75, "프랑스": 0.55}
MY_SALARY_ROOKIE_CAP_EOK = ((80, 24.0), (90, 96.0), (95, 300.0), (96, 500.0))
MY_SALARY_NON_TOP5_CAP_MULT = 0.55      # 5대 리그 밖 일반 1부: 같은 OVR 리그1 수준까지
MY_SALARY_LOWER_TIER_RATIO = 0.6        # 2부 이하: 바로 위 부의 60%까지
MY_SALARY_AGE_TABLE = ((20, 0.55), (23, 0.88), (26, 1.0), (30, 1.05), (33, 0.78), (36, 0.5))
MY_SALARY_AGE_RELIEF_MAX_AGE = 26       # 이 나이까지만 나이 감액을 검증도만큼 풀어준다(B안)
MY_VERIFICATION_MAX = 1.2
MY_SALARY_STRENGTH_MAX = 1.10           # _club_strength_salary_mult 최대
MY_FEE_VERIFY_FLOOR = 0.20              # 이적료 검증(증명) 배율 0.20+0.80×min(V,1)
# [2026-11-29 신민용 확정 — 출신 리그 기준 이적료 1단계] 0.35→0.20. 일반 오퍼에만 곱하던 출신 리그 할인
# (seller_origin_dampen_mult)을 없애고, 약한 리그 불이익은 V(시즌 점수에 리그 강도 L² 포함) 하나로만 반영한다.
# 0.20이면 할인을 빼도 예전 가격 수준이 거의 유지된다(2002 바이에른 OVR 99: 말라위 출신 252→274억, 한국 597→617억,
# 잉글랜드 그대로). 내 선수 5개 경로(오퍼·정원 정리·판매 추진 대체·판매 추진 강제·임대 후 완전 영입)가 이 배율 하나를 쓴다.


def _my_geo_interp(anchors, x):
    """앵커(OVR, 억) 사이 지수보간 — 첫 앵커 아래는 OVR 10당 절반, 마지막 앵커 위는 평평."""
    o0, v0 = anchors[0]
    if x <= o0:
        return v0 * 2 ** ((x - o0) / 10.0)
    if x >= anchors[-1][0]:
        return anchors[-1][1]
    for (o1, v1), (o2, v2) in zip(anchors, anchors[1:]):
        if o1 <= x <= o2:
            return v1 * (v2 / v1) ** ((x - o1) / (o2 - o1))
    return anchors[-1][1]


def my_salary_curve_eok(ovr):
    return _my_geo_interp(MY_SALARY_CURVE_EOK, ovr)


def my_rookie_cap_eok(ovr):
    return _my_geo_interp(MY_SALARY_ROOKIE_CAP_EOK, ovr)


def _my_salary_calibrated_countries():
    from constants import SALARY_CURVE_OVERRIDE
    return {k for k in SALARY_CURVE_OVERRIDE if k not in MY_SALARY_TOP5_MULT}


def _my_old_league_salary(wealth, tier, ovr, country):
    """기존 리그 곡선(천원, 2026년 기준) — 실제 오퍼 경로와 같은 _calc_salary + 상한, 구단·경제지수 없이."""
    v = _calc_salary(wealth, tier, ovr, country=country, year=None)
    return _clamp_salary_to_cap(v, wealth, country, tier, ovr=ovr, year=None)


def my_league_base_salary(wealth, tier, ovr, country, V=1.0):
    """리그 기준 연봉 B_L(천원, 2026년 기준) — 나이·검증도·구단·경제지수 적용 전."""
    m = max(0.0, min(1.0, V or 0.0))
    if (tier or 1) <= 1:
        if country in MY_SALARY_TOP5_MULT:
            return int(my_salary_curve_eok(ovr) * 100_000 * MY_SALARY_TOP5_MULT[country])
        v = _my_old_league_salary(wealth, 1, ovr, country)
        if country in _my_salary_calibrated_countries():
            r = int(my_rookie_cap_eok(ovr) * 100_000)
            return int(r + (v - r) * m * m) if v > r else int(v)
        return int(min(v, my_salary_curve_eok(ovr) * 100_000 * MY_SALARY_NON_TOP5_CAP_MULT))
    up = my_league_base_salary(wealth, tier - 1, ovr, country, V)
    return int(min(_my_old_league_salary(wealth, tier, ovr, country), up * MY_SALARY_LOWER_TIER_RATIO))


def my_age_salary_mult(age, V):
    a = age if age is not None else 26
    t = MY_SALARY_AGE_TABLE
    if a <= t[0][0]:
        am = t[0][1]
    elif a >= t[-1][0]:
        am = t[-1][1]
    else:
        am = t[-1][1]
        for (a1, m1), (a2, m2) in zip(t, t[1:]):
            if a1 <= a <= a2:
                am = m1 + (m2 - m1) * (a - a1) / (a2 - a1)
                break
    if a <= MY_SALARY_AGE_RELIEF_MAX_AGE and am < 1.0:
        am = am + (1.0 - am) * max(0.0, min(1.0, V or 0.0))
    return am


def my_verification_salary_mult(V):
    return 0.20 + 0.80 * max(0.0, min(MY_VERIFICATION_MAX, V or 0.0))


def my_club_mult_cap(country):
    """그 나라 구단 배율(명문 × 체급)의 최대값 — 축구 열기 반영. 열기 기본값 나라는 1.12×1.10=1.232."""
    from data.prestige_clubs import (PRESTIGE_LEVEL_SALARY_MULT, COUNTRY_FOOTBALL_HEAT,
                                     COUNTRY_FOOTBALL_HEAT_DEFAULT, COUNTRY_HEAT_SALARY_WEIGHT)
    heat = COUNTRY_FOOTBALL_HEAT.get(country, COUNTRY_FOOTBALL_HEAT_DEFAULT)
    return (max(PRESTIGE_LEVEL_SALARY_MULT.values()) * (1 + (heat - 1) * COUNTRY_HEAT_SALARY_WEIGHT)
            * MY_SALARY_STRENGTH_MAX)


def my_contract_salary(wealth, tier, ovr, country, team_name=None, team_id=None, year=None,
                       age=None, V=0.0, eff_ovr=None, adj_mult=1.0):
    """내 선수 새 계약 연봉(천원). adj_mult = 호출부의 랜덤 변동·평점 가감(상한 적용 전에 곱함)."""
    if not country:
        return _calc_salary(wealth, tier, ovr, year=year)
    V = max(0.0, min(MY_VERIFICATION_MAX, V or 0.0))
    b = my_league_base_salary(wealth, tier, ovr, country, V)
    if b <= 0:
        return 0
    form = 1.0
    if eff_ovr is not None and eff_ovr < ovr:
        be = my_league_base_salary(wealth, tier, int(round(eff_ovr)) if not isinstance(eff_ovr, int) else eff_ovr,
                                   country, V)
        form = max(0.70, min(1.0, (be / b) ** 0.5))
    am = my_age_salary_mult(age, V)
    vm = my_verification_salary_mult(V)
    club = 1.0
    if team_name:
        from data.prestige_clubs import prestige_salary_mult
        club *= prestige_salary_mult(country, team_name)
    if team_id:
        club *= _club_strength_salary_mult(team_id)
    eidx = economy_index(year) if year is not None else 1.0
    sal = b * am * vm * club * eidx * form * adj_mult
    sal = min(sal, b * eidx * my_verification_salary_mult(MY_VERIFICATION_MAX) * my_club_mult_cap(country))
    if (tier or 1) >= 2:
        up = my_league_base_salary(wealth, tier - 1, ovr, country, V)
        sal = min(sal, up * am * vm * eidx * form * MY_SALARY_LOWER_TIER_RATIO)
    sal = _clamp_salary_to_cap(int(sal), wealth, country, tier, ovr=ovr, year=year)
    return max(0, int(sal))


def my_transfer_fee(base_fee, age, V):
    """내 선수 이적료 검증도 반영 — 나이 프리미엄(배율>1인 부분)은 min(V,1)만큼만 인정하고,
    전체에 0.35+0.65×min(V,1)을 곱한다. 항상 현행 이적료 이하. 새 연봉 하한은 호출부가 건다
    (최종 이적료 = max(이 값, 그 오퍼의 새 연봉))."""
    if not base_fee:
        return base_fee
    m = max(0.0, min(1.0, V or 0.0))
    am = _age_mult(age)
    f = float(base_fee)
    if am > 1.0:
        f = f / am * (1.0 + (am - 1.0) * m)
    f *= MY_FEE_VERIFY_FLOOR + (1.0 - MY_FEE_VERIFY_FLOOR) * m
    return int(f)


# ══════════════════════════════════════════════════════════════
# 이적 협상 시스템 (2026-07 신설, 신민용+GPT 다회 설계 확정)
# ══════════════════════════════════════════════════════════════
# 오퍼가 뜨면 무조건 이적 가능했던 예전 구조 대신, 3단계 판단을 거친다:
#   1) 강제판매 체크 — 제안액이 시장가 대비 압도적이면 구단도 못 막는다.
#   2) 최소수용금액 체크 — 구단이 팔고 싶어하는 최소 조건(가산식+clamp).
#   3) 거절 누적 — 반복 거절되면 선수 불만이 쌓여 다음 최소수용금액이
#      완화된다(3시즌 지나면 자연 감쇠).
# 오퍼 자체의 제안액도 시장가 그대로가 아니라 프리미엄(매수팀-내팀 등급
# 격차 기반 랜덤)이 붙는다 — 안 그러면 강제판매가 발동할 상황 자체가
# 생기지 않는다(제안액이 항상 시장가와 정확히 같았으므로).

LEAGUE_GRADE_RANK = {"F": 1, "E": 2, "D": 3, "C": 4, "B": 5, "A": 6, "S": 7, "SS": 8}


def seller_origin_dampen_mult(buyer_grade: str, seller_grade: str) -> float:
    """[2026-07 신설, 신민용 리포트: "K리그에서 판매한 이적료가 너무
    크다"] 지금까지 오퍼의 기준가(_base_fee, estimate_transfer_fee 결과)는
    오직 '사는 팀'의 리그 등급만으로 계산됐다 — 정작 지금 선수가 뛰고
    있는 리그(파는 쪽) 수준은 최종 제안액에 붙는 프리미엄
    (offer_premium_mult)에서만 간접적으로 쓰이고, 정작 min_accept의
    기준이 되는 base_fee 자체엔 전혀 반영되지 않았다. 그 결과 K리그(C급)
    소속 선수라도 SS급 빅클럽이 관심을 보이면 기준가부터 SS급 선수와
    똑같이 잡혀서(그 위에 오퍼 프리미엄까지 더해짐) 비현실적으로 큰
    액수가 나왔다.

    현실에서는 하위 리그 출신은 실력이 같아도 '검증이 덜 됐다'는 할인이
    들어간다 — 매수팀 등급이 지금 뛰는 리그보다 높을수록(격차가 클수록)
    기준가 자체를 낮춘다. 격차가 없거나 오히려 하향/동급 이적이면 할인
    없음(1.0) — 이미 검증된 무대라 깎을 이유가 없다. 상한을 60%로 둬서
    아무리 격차가 커도 '재능 자체'의 가치는 남게 한다(완전히 무시되진
    않음 — 묻지마 영입 프리미엄이 이 위에 그대로 곱해져 극단적 이적도
    여전히 가능).
    """
    gap = LEAGUE_GRADE_RANK.get(buyer_grade, 4) - LEAGUE_GRADE_RANK.get(seller_grade, 4)
    if gap <= 0:
        return 1.0
    return max(0.60, 1.0 - gap * 0.08)


def offer_premium_mult(buyer_grade: str, my_grade: str) -> float:
    """매수팀 등급이 내 팀보다 얼마나 높은지(gap)에 따라 오퍼 제안액에
    붙는 프리미엄 배율. 같은 급끼리는 정상 협상 범위(0.9~1.1)에 머물고,
    격차가 3단계 이상 벌어지면(예: D급 선수에게 SS급 팀이 관심) 낮은
    확률로 훨씬 큰 프리미엄이 튄다 — "하위 리그 원석을 빅클럽이 묻지마
    영입"하는 드문 케이스를 표현한다."""
    import random
    gap = LEAGUE_GRADE_RANK.get(buyer_grade, 4) - LEAGUE_GRADE_RANK.get(my_grade, 4)
    if gap <= 0:
        return random.uniform(0.9, 1.1)
    if gap <= 2:
        return random.uniform(1.0, 1.5)
    roll = random.random()
    if roll < 0.02:
        return random.uniform(2.0, 5.0)
    if roll < 0.10:
        return random.uniform(1.2, 2.0)
    return random.uniform(1.0, 1.3)


# 등급별 강제판매 기본 배수 — "이 정도 배수면 아무리 안 팔고 싶어도
# 어쩔 수 없다"는 기준. 빅리그일수록 자금 여유가 있어 쉽게 안 팔고
# (배수가 큼), 하위 리그일수록 구단 규모상 거액을 거절하기 어렵다
# (배수가 작음).
FORCED_SALE_BASE_MULT = {
    "SS": 2.75, "S": 2.5, "A": 2.2, "B": 2.0, "C": 1.8, "D": 1.5, "E": 1.4, "F": 1.4,
}


def forced_sale_threshold_mult(buyer_grade: str, my_grade: str) -> float:
    """강제판매 기준 배수 — 시장가의 몇 배 이상 제안하면 구단이 거절
    못 하는지. 기본값은 파는 쪽(my_grade) 리그 등급으로 정하고, 사는
    쪽(buyer_grade)이 훨씬 강한 리그면(격차 3단계 이상) 기준을 낮춰서
    (더 쉽게 발동) "명문팀 제안은 그 자체로 거절하기 어렵다"를 반영—
    반대로 사는 쪽이 같거나 약한 리그면 기준을 높여서(더 어렵게 발동)
    "동급/하위 리그의 거액 제안은 의심스러워 쉽게 안 넘어간다"를 반영."""
    base = FORCED_SALE_BASE_MULT.get(my_grade, 2.0)
    gap = LEAGUE_GRADE_RANK.get(buyer_grade, 4) - LEAGUE_GRADE_RANK.get(my_grade, 4)
    if gap >= 3:
        adj = 0.8
    elif gap <= -1:
        adj = 1.2
    else:
        adj = 1.0
    return base * adj