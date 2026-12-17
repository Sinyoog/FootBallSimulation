# competition/cup_plan.py
# [2026-10 신설, 신민용 확정: "리그 중간(후반기) A매치 기간 — 1안 A"]
# 시즌 시작 시점(리그 일정을 짜기 직전)에 나라별 "컵 계획"을 미리 계산한다.
#   - 국내컵(cup_engine): 후반기 라운드 주, 실제로 참가하는 부수
#   - 3·4부컵(lower_cup_engine): 라운드 주, 참가 부수(3+4 또는 2+3)
# 리그 일정 생성기(game_engine._build_league_schedule_rows)가 이 계획을 보고
# "그 리그가 실제로 참가하는 컵의 라운드 주"에만 리그 경기를 덜 넣는다
# (constants.LEAGUE_CUP_RELIEF_*). 컵 대진은 리그 일정보다 늦게(국내컵 5주차,
# 3·4부컵 하반기 개막) 만들어지므로, 리그 일정을 짤 때는 아직 실제 컵이 없다 —
# 그래서 cup_engine/lower_cup_engine의 대진 인원 계산을 경기 결과 없이 그대로
# 따라가서 미리 구한다(한 경기 = 한 팀 탈락이라 라운드 수·주차는 인원 수만으로
# 정해진다).
#
# 쓰는 정보는 시즌 시작 시점에 이미 확정된 것뿐이다: 나라별 부수 목록, 부수별
# 팀 수, 컵 설정 상수. 1부 중 챔스 참가팀(국내컵 "1b" 늦은 합류 물결)은 8주차
# 챔스 추첨 전엔 모르므로 0으로 둔다 — 2026-10 실측(212개국 × 시드 2 × 3시즌,
# 실제 런과 전 항목 비교)에서 이 값은 라운드 주·참가 부수에 영향이 없었다
# (표준 강수로 수렴하는 부전승 구조 때문).
import collections

from database import get_conn

# [2026-12-12 개편] 국내컵은 competition/cup_bracket_plan의 대진 계획으로 주차·참가 부수를 바로 읽는다
# (실제 진행과 같은 함수·같은 입력). 국군컵만 아래 예전 인원 계산(_legacy_dom)을 그대로 따라간다.


def _week_of(rc):
    """cup_engine._start_next_round의 라운드 → 주차 규칙 그대로."""
    from competition import cup_engine as CE
    pool = CE.CUP_ROUND_WEEKS_POOL
    if rc < len(pool):
        return pool[rc]
    w = min(52, pool[-1] + (rc - (len(pool) - 1)))
    if CE.INTL_QUAL_WEEK <= w <= CE._CUP_BREAK_END_WEEK:
        w = CE._CUP_BREAK_END_WEEK + 1
    return w


def _planned_dom(cid, year, season, conn):
    """대진 계획 → (주차 목록, 참가 부수, {주: 그 주까지 합류한 부수})."""
    from competition import cup_engine as CE
    from competition import cup_bracket_plan as BP
    counts, cl = CE.country_cup_inputs(cid, year, season, conn=conn)
    if sum(counts.values()) < 2:
        return [], set(), {}
    plan = BP.make_plan(counts, len(cl), year)   # [2026-12-12] 실제 진행(cup_engine)과 같은 연도별 주차
    dom_w, dom_wt, entered, carry = [], {}, set(), set()
    for st in plan["steps"]:
        entered |= carry
        carry = set()
        if st["kind"] == "token":
            if st["new"] - st["late"] > 0:
                entered |= set(st["tiers"])
            if st["late"]:
                carry = set(st["tiers"])
        if st["play"] and st["week"]:
            dom_w.append(st["week"])
            dom_wt.setdefault(st["week"], set()).update(entered)
    if plan["direct_all"]:
        for w in dom_w:
            dom_wt[w] = set(counts)
    return dom_w, set(counts), dom_wt


def predict_cup_plan(season=None, year=None):
    """{str(country_id): {"dom_weeks": [...], "dom_tiers": [...],
                         "low_weeks": [...], "low_tiers": [...]}}
    dom_weeks는 후반기(29주 이상) 라운드 주만 담는다(전반기 5~7주 라운드는
    리그 배치 완화 대상이 아님)."""
    from competition import cup_engine as CE
    from competition import lower_cup_engine as LE
    conn = get_conn()
    rows = conn.execute("SELECT l.id, l.country_id, l.tier, COUNT(t.id) FROM leagues l "
                        "LEFT JOIN teams t ON t.league_id=l.id GROUP BY l.id").fetchall()
    cname = {r[0]: r[1] for r in conn.execute("SELECT id, name FROM countries").fetchall()}
    conn.close()

    tier_count = collections.defaultdict(collections.Counter)
    first_lg = {}   # (cid, tier) -> (league_id, 팀 수) — 3·4부컵은 부수마다 첫 리그 하나만 쓴다
    for lid, cid, tier, n in rows:
        if n:
            tier_count[cid][tier] += n
        k = (cid, tier)
        if k not in first_lg or lid < first_lg[k][0]:
            first_lg[k] = (lid, n)

    if year is None or season is None:
        from game_engine import get_state
        _st = get_state() or {}
        year = _st["current_year"] if year is None else year
        season = _st["current_season"] if season is None else season
    _conn = get_conn()
    plan = {}
    for cid, tc in tier_count.items():
        if cname.get(cid, "") not in CE.LEGACY_CUP_COUNTRIES:
            dom_w, dom_t, dom_wt = _planned_dom(cid, year, season, _conn)
        else:
            dom_w, dom_t, dom_wt = _legacy_dom(cid, tc, cname, CE)
        _low = _lower_plan(cid, tc, first_lg, CE, LE)
        plan[str(cid)] = {"dom_weeks": sorted({w for w in dom_w if w >= 29}), "dom_tiers": sorted(dom_t),
                          "dom_weeks_h1": sorted({w for w in dom_w if w < 29}),
                          "dom_week_tiers": {str(k): sorted(v) for k, v in dom_wt.items()},
                          "low_weeks": _low[0], "low_tiers": _low[1]}
    _conn.close()
    # [2026-12-12 신설, 신민용 확정] 카라바오컵 라운드 주 — 잉글랜드 리그 완화(주 → 그 주에 뛰는 부수:
    # 6주 4부 · 8주 2~4부 · 14주 1~4부 · 16·18주 1·2부 · 42주 1~4부, 35·36주는 FA컵 완화로 충분). 주차·부수는 carabao_engine 한 곳에서 읽는다
    # (실제 진행과 같은 정의). 국내컵 완화 항목은 건드리지 않는다.
    from competition import carabao_engine as KE
    for cid, tc in tier_count.items():
        if cname.get(cid) == KE.CARABAO_COUNTRY and str(cid) in plan \
                and all(tc.get(t) for t in KE.CARABAO_RELIEF_TIERS):
            plan[str(cid)]["carabao_week_tiers"] = {str(w): list(ts) for w, ts in KE.CARABAO_RELIEF_WEEK_TIERS.items()}
            # [2026-12-13 실험 B안(나)] 부수·주별 가중치 표(game_engine._league_cup_week_weights가 읽는다)
            plan[str(cid)]["carabao_week_weights"] = {str(w): {str(t): float(v) for t, v in tw.items()}
                                                      for w, tw in KE.CARABAO_RELIEF_WEIGHTS.items()}
    # [2026-12-13 최종 설계 3번] 나라·부수·주별 추가 가중치(constants.LEAGUE_EXTRA_WEEK_WEIGHTS) — 부수 → {주: 가중치}
    from constants import LEAGUE_EXTRA_WEEK_WEIGHTS as _XW
    for cid in tier_count:
        _x = _XW.get(cname.get(cid))
        if _x and str(cid) in plan:
            plan[str(cid)]["extra_week_weights"] = {str(t): {str(w): float(v) for w, v in wv.items()}
                                                    for t, wv in _x.items()}
    return plan


def _legacy_dom(cid, tc, cname, CE):
    """예전 방식(국군컵) — cup_engine._start_next_round_legacy 인원 계산 그대로."""
    mx = min(CE.CUP_ABSOLUTE_MAX_TIER,
             CE.CUP_MAX_TIER_BY_COUNTRY.get(cname.get(cid, ""), CE.DEFAULT_CUP_MAX_TIER))
    tiers = [t for t in sorted(tc, reverse=True) if t <= mx]
    dom_w, dom_t = [], set()
    entered, dom_wt = set(), {}   # [2026-10 L1e] 라운드 주마다 그때까지 합류한 부수
    if tiers:
        queue = [str(t) for t in tiers if t != 1] + (["1a", "1b"] if 1 in tiers else [])
        size = {tok: (tc[int(tok)] if tok not in ("1a", "1b") else (tc.get(1, 0) if tok == "1a" else 0))
                for tok in queue}
        std = (CE._cup_target_bracket_size(sum(size.values()), cap=CE.CUP_STANDARD_BRACKET_CAP)
               or CE.CUP_STANDARD_BRACKET_CAP)
        survivors, rc, q = 0, 0, list(queue)
        for _guard in range(60):
            tok = q.pop(0) if q else None
            new = size[tok] if tok else 0
            if tok and new:
                dom_t.add(int(tok[0]))
                entered.add(int(tok[0]))
            pool_n = survivors + new
            if pool_n < 2:
                break
            if tok is None:
                m = (pool_n - CE._cup_bye_count(pool_n, cap=std)) // 2
            else:
                margin = pool_n + sum(size[t] for t in q) - std
                m = 0 if margin <= 0 else min(pool_n // 2, max(1, max(0, margin - len(q))))
            if m == 0:
                survivors = pool_n          # 경기 없는 라운드는 주를 소비하지 않음
                continue
            dom_w.append(_week_of(rc))
            dom_wt.setdefault(_week_of(rc), set()).update(entered)
            rc += 1
            survivors = pool_n - m          # 한 경기 = 한 팀 탈락
    return dom_w, dom_t, dom_wt


def _lower_plan(cid, tc, first_lg, CE, LE):
    # ── 3·4부컵: start_lower_cup + 라운드 진행 규칙 ──
    ts = set(tc)
    lt = (3, 4) if 4 in ts else ((2, 3) if 3 in ts else None)
    low_w, low_t = [], []
    if lt:
        n = sum(first_lg.get((cid, t), (0, 0))[1] for t in lt)
        if n >= 8:
            T = CE._cup_target_bracket_size(n, cap=LE.LOWER_CUP_BRACKET_CAP)
            bye = CE._cup_bye_count(n, cap=LE.LOWER_CUP_BRACKET_CAP)
            pool_w, w = LE.LOWER_CUP_ROUND_WEEKS_POOL, None
            if LE.lower_cup_split_enabled():
                # [2026-10 L1e] 분할 모드: lower_cup_engine._split_week 규칙 그대로
                prev = None
                if bye:
                    prev = LE._split_week(n, is_po=True)
                    low_w.append(prev)
                s = T
                while s >= 2:
                    prev = LE._split_week(s, prev_week=prev)
                    low_w.append(prev)
                    s //= 2
            else:
                for i in range((1 if bye else 0) + (T.bit_length() - 1)):
                    w = pool_w[i] if i < len(pool_w) else w + 2
                    low_w.append(w)
            low_t = list(lt)
    # [2026-12] 상반기 국내컵 주와 같은 기준으로 비교할 수 있게 정렬
    return sorted(low_w), low_t