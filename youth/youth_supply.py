"""[2026-11-26 신설, 신민용 요청: "최대한 유스 안에서 데뷔하게 (첼시 유스라도 노르웨이 리그까지 떨어져서라도 데뷔),
정 없으면 유스 없이 새롭게 태어나는 식으로"] 신인 대신 유스 데뷔 — constants.VY_STANDALONE(기본 게임 유스팀) 전용.

은퇴 대체·승강 직후 물갈이·인원 보충·시즌 중 공석 보충은 신인 행(row 튜플)을 모았다가 한꺼번에 INSERT한다.
substitute()는 그 INSERT 직전에 행 목록을 받아, 행마다 같은 자리를 맡을 유스가 있으면 그 유스를 그 팀으로 데뷔시키고
(소속·계약·연봉·이적 기록) 그 행을 목록에서 뺀다. 남은 행만 원래대로 새로 생성된다.

같은 자리 판정(신인 행 기준):
  · 같은 등록 포지션(유스 풀엔 GK가 없어 GK 신인은 늘 새로 생성).
  · OVR = 신인 OVR ± VY_SA_OVR_WIN — 신인으로 들어왔을 선수와 같은 수준이라 팀 전력 설계(리그·명문 하한 등)를 흔들지 않는다.
    강한 구단 유스라도 그 구단 수준에 못 미치면 OVR이 맞는 하위 리그 팀 신인 자리로 데뷔한다.
  · VY_SA_DEBUT_MIN_AGE세 이상, 이번 창구에 막 들어온 유스(last_transfer_year = 올해)는 제외.
찾는 순서(먼저 찾은 단계에서 고른다, 같은 단계 안에서는 나이 많은 순 → OVR이 신인과 가까운 순 → id):
  · 내국인 신인 자리: ① 자기 구단 유스(산하팀이면 모구단 유스) ② 같은 나라 다른 구단 유스
  · 외국인 신인 자리: ③ 같은 대륙 외국 유스 ④ 전 세계 외국 유스  — 내국인·외국인 자리를 바꾸지 않아 외국인 정원 판정은
    신인이 들어왔을 때와 같다. 외국인 완성 전력 신인(23세 초과)은 유스로 대신하지 않는다.
이적 기록: 자기 구단 유스면 "유스 승격(공급원)", 다른 구단 유스면 "유스 외부 데뷔"(이적료 0). 연봉·계약 기간은 그 자리 신인
행에 계산돼 있던 값을 그대로 쓴다.
"""
import bisect
import collections

import constants as _C
from youth import virtual_youth as _VY

STATS = collections.Counter()   # 계측: {"출처|단계": 건수, "miss|출처": 건수}

OWN_TYPE = "유스 승격(공급원)"
EXT_TYPE = "유스 외부 데뷔"

# [2026-11-30 신민용+GPT 확정 — 유스 공급 구조 v3 새 선발(constants.VY_SA_SELECT_V3), B2안]
# 자리 리그 OVR 허용 폭: 하한 − SEL_LO ~ 상한 + (18세 이상 SEL_HI / 16~17세 특급 SEL_HI_U18).
# 6시즌 × 2시드 측정: 상한 +3은 상한을 넘겨 데뷔한 유스가 다음 오프시즌 상위리그 발탁 → S·A급 1부 보충 행 감소 → 95+ 신인 감소.
# 상한 +0만으로는 데뷔 뒤 성장해서 발탁되는 경로가 남아 부족 → 18세 이상은 잠재력 조건(아래)과 함께 쓴다.
SEL_LO = 3
SEL_HI = 0
SEL_HI_U18 = 3


def _pot_ok(ypot, rpot, yage):
    """[B2안] 18세 이상 유스는 그 자리 신인 행 잠재력 이하만(잠재력이 자리 수준보다 높은 유스가 하위 리그에서 자라 위로 발탁되며
    상위 리그 보충 신인을 줄이던 연결 고리 차단). 16~17세 특급은 잠재력 조건 없음(조기 데뷔 경로 보존). 행 잠재력이 없으면 통과."""
    if rpot is None or yage is None or yage < 18:
        return True
    return ypot <= rpot


def _sel_hi(ceil):
    """(검색 창 상한, 18세 이상 상한, 16~17세 상한)."""
    h18 = ceil + SEL_HI
    hu = ceil + SEL_HI_U18
    return max(h18, hu), h18, hu
# 측정 도구 전용 — TRACE를 켜면 새 선발이 처리한 신인 행마다 기록(dict)을 EVENTS에 남긴다. DB·세이브에는 아무것도 쓰지 않는다.
TRACE = False
EVENTS = []


def on():
    return _VY.standalone()


def sel_v3():
    """[2026-11-30] 유스 공급 구조 v3 새 선발(constants.VY_SA_SELECT_V3) — 단독 유스 모드에서만. constants 머리 주석 참고."""
    return on() and bool(getattr(_C, "VY_SA_SELECT_V3", False))


class _Pool:
    """가상 유스(열린 유스팀) 선수 색인 — substitute() 한 번에 한 번 만든다."""

    def __init__(self, cur, year):
        self.year = year
        self.used = set()
        self.own = collections.defaultdict(list)          # 모구단 id → [선수]
        self.dom = collections.defaultdict(list)          # (나라, 포지션) → OVR 정렬
        self.cont = collections.defaultdict(list)         # (대륙, 포지션) → OVR 정렬
        self.world = collections.defaultdict(list)        # 포지션 → OVR 정렬
        self.team = {}
        # [2026-11-26 S4 — constants.VY_V3_DEBUT_GATE] 조기 데뷔 제한: 특급 명단·데뷔할 팀 리그 하한(팀별 캐시)
        self.gate = _VY.v3() and bool(getattr(_C, "VY_V3_DEBUT_GATE", False))
        self.mkt_level = _VY.v3() and bool(getattr(_C, "VY_V3_SUB_MKT_LEVEL", False))
        self.tlevel = {}
        # [2026-11-28 확정 — constants.VY_SA_POT_WIN] 잠재력 조건 폭(신인 행 잠재 ± 이 값, 95+ 자리는 하한 95)
        self.pot_w = int(getattr(_C, "VY_SA_POT_WIN", 3))
        self.special = set()
        self.tfloor = {}
        # [2026-11-30 VY_SA_SELECT_V3] 새 선발 — 16~17세 특급 판정에 특급 명단을 쓴다. 자리 높이는 팀별 캐시.
        self.v3sel = sel_v3()
        self.seat = {}
        self.seat_cap = {}   # [2026-12-20] seat_lo 캐시(팀 → 입구 하한 상한 또는 None)
        self.talent = {}
        if self.v3sel and TRACE:
            try:
                self.talent = {r[0]: r[1] for r in cur.execute("SELECT player_id, tier FROM vy3_talent")}
            except Exception:
                self.talent = {}
        if self.gate or self.v3sel:
            try:
                self.special = {r[0] for r in cur.execute("SELECT player_id FROM vy3_talent WHERE tier=2")}
            except Exception:
                self.special = set()
        closed = _VY.sa_closed(cur)
        vt = {}
        for vid, par, cname, cont in cur.execute(
                "SELECT t.id, t.parent_team_id, cn.name, cn.continent FROM teams t "
                "LEFT JOIN countries cn ON cn.id = t.country_id WHERE t.classification_status=?", (_VY.STATUS,)):
            if vid not in closed:
                vt[vid] = (par, cname, cont)
        self.n = 0
        if not vt:
            return
        amin = int(getattr(_C, "VY_SA_DEBUT_MIN_AGE", 16))
        ids = sorted(vt)
        rows = []
        for k in range(0, len(ids), 500):
            part = ids[k:k + 500]
            ph = ",".join("?" * len(part))
            rows += cur.execute(
                f"SELECT id, team_id, position, ovr, age, nationality, COALESCE(last_transfer_year, 0), potential_ovr "
                f"FROM ai_players WHERE team_id IN ({ph})", part).fetchall()
        held = _VY.hold_ids()   # [2026-11-28] 진로 시장 보류 선수(24세 잠재 85+ 필드)는 신인 대체 후보가 아니다 — 보통은 빈 집합
        for pid, tid, pos, ovr, age, nat, lty, pot in rows:
            if (age or 0) < amin or lty == year or ovr is None or pid in held:
                continue
            par, cname, cont = vt[tid]
            # e[9] = 잠재력(없으면 OVR) — pick의 잠재력 조건에 쓴다
            e = (pid, tid, par, pos, int(ovr), int(age), nat, cname, cont, int(pot if pot is not None else ovr))
            self.own[par].append(e)
            self.dom[(nat, pos)].append(e)
            self.cont[(cont, pos)].append(e)
            self.world[pos].append(e)
            self.n += 1
        for d in (self.dom, self.cont, self.world):
            for k2 in d:
                d[k2].sort(key=lambda e: (e[4], e[0]))
        self.keys = {}
        for name, d in (("dom", self.dom), ("cont", self.cont), ("world", self.world)):
            for k2, lst in d.items():
                self.keys[(name, k2)] = [e[4] for e in lst]

    def team_info(self, cur, tid):
        t = self.team.get(tid)
        if t is None:
            r = cur.execute(
                "SELECT t.parent_team_id, cn.name, cn.continent FROM teams t "
                "LEFT JOIN leagues l ON l.id = t.league_id "
                "LEFT JOIN countries cn ON cn.id = COALESCE(l.country_id, t.country_id) WHERE t.id=?", (tid,)).fetchone()
            t = self.team[tid] = (tuple(r) if r else (None, None, None))
        return t

    def _best(self, cands, ovr, ok, pot):
        best, bk = None, None
        for e in cands:
            if e[0] in self.used or not ok(e):
                continue
            # [2026-11-28 확정] 잠재력 차이 작은 순 → 나이 많은 순 → OVR 근접 → id
            k = (-abs(e[9] - pot), e[5], -abs(e[4] - ovr), -e[0])
            if bk is None or k > bk:
                best, bk = e, k
        return best

    def _window(self, name, d, key, lo, hi):
        lst = d.get(key)
        if not lst:
            return ()
        ks = self.keys[(name, key)]
        return lst[bisect.bisect_left(ks, lo):bisect.bisect_right(ks, hi)]

    def _level(self, cur, tid):
        """팀 tid 리그의 진로 시장 수준 범위 (하한 − LO, min(상한 + HI, 하한 + HI_FLOOR)) — youth_market과 같은 계산."""
        v = self.tlevel.get(tid)
        if v is None:
            from constants import get_country_league_grade, get_ovr_range
            r = cur.execute("SELECT l.tier, cn.name, cn.continent FROM teams t JOIN leagues l ON l.id = t.league_id "
                            "JOIN countries cn ON cn.id = l.country_id WHERE t.id=?", (tid,)).fetchone()
            if not r:
                v = (999, -999)
            else:
                tier, cn, ct = (r[0] or 1), r[1], r[2]
                fl = _VY._v3_floor(cn, ct, tier)
                fl = fl if fl is not None else 40
                rng = get_ovr_range(get_country_league_grade(cn), tier, cn)
                hi = (rng[1] + (0 if cn in _C.COUNTRY_LEAGUE_OVR_OVERRIDE else
                                round(_C.CONTINENT_OVR_BONUS.get(ct, 0) + _C.COUNTRY_OVR_ADJ.get(cn, 0)))) if rng else 55
                hi = hi + int(getattr(_C, "VY_V3_MKT_HI", 3))
                hf = getattr(_C, "VY_V3_MKT_HI_FLOOR", None)
                if hf is not None:
                    hi = min(hi, fl + int(hf))
                if getattr(_C, "VY_V3_MKT_GAP_FILL", False) and tier > 1 and cur.execute(
                        "SELECT 1 FROM leagues l JOIN countries cn ON cn.id = l.country_id WHERE cn.name=? AND l.tier=? LIMIT 1",
                        (cn, tier - 1)).fetchone():
                    fu = _VY._v3_floor(cn, ct, tier - 1)    # [2026-11-27] 진로 시장과 같은 공백 메우기(VY_V3_MKT_GAP_FILL)
                    if fu is not None:
                        cap4 = getattr(_C, "VY_V3_MKT_GAP_FILL_MAX", 4)
                        new = fu - 4 if cap4 is None else min(fu - 4, hi + int(cap4))
                        hi = max(hi, new)
                v = (fl - int(getattr(_C, "VY_V3_MKT_LO", 3)), hi)
            self.tlevel[tid] = v
        return v

    def _gate_fn(self, cur, tid):
        """[2026-11-26 S4] 데뷔할 팀 tid 기준 나이 조건 함수 — 15세 이하 불가, 16~17세 특급 + OVR ≥ 리그 하한 − LO,
        18세 OVR ≥ 리그 하한 − LO, 19세 이상 그대로. 리그 하한은 신인 생성과 같은 보정(virtual_youth._v3_floor)."""
        f = self.tfloor.get(tid)
        if f is None:
            r = cur.execute("SELECT l.tier, cn.name, cn.continent FROM teams t JOIN leagues l ON l.id = t.league_id "
                            "JOIN countries cn ON cn.id = l.country_id WHERE t.id=?", (tid,)).fetchone()
            f = (_VY._v3_floor(r[1], r[2], r[0]) if r else None)
            f = self.tfloor[tid] = (f if f is not None else 40) - int(getattr(_C, "VY_V3_MKT_LO", 3))
        sp = self.special

        def g(e):
            a = e[5]
            if a >= 19:
                return True
            if a <= 15:
                return False
            if a <= 17 and e[0] not in sp:
                return False
            return e[4] >= f
        return g

    def pick(self, cur, tid, pos, ovr, nat, age, pot):
        """신인 행 하나(팀·포지션·OVR·국적·나이·잠재력)를 대신할 유스 → (선수 튜플, 단계) 또는 (None, None).
        [2026-11-28 신민용+GPT 확정 — A±3 + 95엄격] 유스 잠재력이 신인 행 잠재력 pot ± VY_SA_POT_WIN 안일 때만 대체하되,
        pot이 95 이상인 자리는 유스 잠재력 95 ~ pot + VY_SA_POT_WIN만 허용한다. 같은 단계 후보 중 잠재력 차이가 가장 작은
        유스를 먼저 고른다. 근거: 6시즌×2시드 검증(main4) — OVR만 맞추던 대체는 95+ 신인 자리를 92~94 유스가 가져가
        5대리그 1부 잠재 95+ 진입이 신인만 세계의 23~29%로 줄었고, 이 규칙으로 98% / 79%(대조군 103% / 85%) 회복.
        비교한 기준안(90~94 자리 하한 −2 비대칭)은 22세 이상 잠재 90+ 유스 잔류 불합격으로 불채택. 20시즌 검증은 아직 없음."""
        if pos == "GK" or ovr is None:
            return None, None
        bp = int(pot if pot is not None else ovr)   # 잠재력이 비어 있는 행은 OVR을 잠재력으로 본다(유스 쪽 e[9]와 같은 처리)
        pw = self.pot_w
        plo, phi = (95 if bp >= 95 else bp - pw), bp + pw

        def potok(e):
            return plo <= e[9] <= phi
        par, tc, tcont = self.team_info(cur, tid)
        if tc is None:
            return None, None
        gate = self._gate_fn(cur, tid) if self.gate else None
        w = int(getattr(_C, "VY_SA_OVR_WIN", 3))
        lo, hi = int(ovr) - w, int(ovr) + w
        if self.mkt_level:
            # [2026-11-27 신민용+GPT 확정 — VY_V3_SUB_MKT_LEVEL] 진로 시장과 같은 수준 기준(리그 하한 − VY_V3_MKT_LO ~
            # min(리그 상한 + VY_V3_MKT_HI, 리그 하한 + VY_V3_MKT_HI_FLOOR))도 허용 — 신인 목표 ±3과 합친 범위. 같은 선수를
            # 경로마다 다른 기준으로 보던 것(신인보다 강하다는 이유로 탈락)을 없앤다. 포지션·국적·찾는 순서·정원은 그대로.
            flo, fhi = self._level(cur, tid)
            lo, hi = min(lo, flo), max(hi, fhi)
        if nat == tc:
            own = [e for p in {tid, par} if p for e in self.own.get(p, ()) if e[3] == pos and lo <= e[4] <= hi]
            e = self._best(own, ovr, lambda e: e[6] == tc and (gate is None or gate(e)) and potok(e), bp)
            if e is not None:
                return e, "own"
            e = self._best(self._window("dom", self.dom, (tc, pos), lo, hi), ovr,
                           lambda e: (gate is None or gate(e)) and potok(e), bp)
            if e is not None:
                return e, "domestic"
            return None, None
        if (age or 0) > 23:
            return None, None
        e = self._best(self._window("cont", self.cont, (tcont, pos), lo, hi), ovr,
                       lambda e: e[6] != tc and (gate is None or gate(e)) and potok(e), bp)
        if e is not None:
            return e, "continent"
        e = self._best(self._window("world", self.world, pos, lo, hi), ovr,
                       lambda e: e[6] != tc and (gate is None or gate(e)) and potok(e), bp)
        if e is not None:
            return e, "world"
        return None, None


    # ── [2026-11-30 신민용+GPT 확정 — 유스 공급 구조 v3 새 선발(constants.VY_SA_SELECT_V3)] ──────────────────────────────
    def seat_info(self, cur, tid):
        """자리(팀 tid) 높이 → (정렬 키, 리그 하한, 리그 상한, 리그 id). 하한은 신인 생성과 같은 보정(virtual_youth._v3_floor),
        상한은 get_ovr_range 상한 + 같은 대륙·나라 보정(오버라이드 나라는 보정 없음). 정렬 키는 하한 내림차순 → 상한 내림차순
        → 팀 id 오름차순(호출하는 쪽이 마지막에 원래 행 순서를 붙인다). 리그가 없는 팀은 맨 뒤."""
        v = self.seat.get(tid)
        if v is None:
            from constants import get_country_league_grade, get_ovr_range
            r = cur.execute("SELECT l.tier, cn.name, cn.continent, l.id FROM teams t JOIN leagues l ON l.id = t.league_id "
                            "JOIN countries cn ON cn.id = l.country_id WHERE t.id=?", (tid,)).fetchone()
            if not r:
                v = ((1, 0, 0, tid), 40, 55, None)
            else:
                tier, cn, ct = (r[0] or 1), r[1], r[2]
                fl = _VY._v3_floor(cn, ct, tier)
                rng = get_ovr_range(get_country_league_grade(cn), tier, cn)
                if fl is None or not rng:
                    fl, hi = 40, 55
                else:
                    hi = int(rng[1] + (0 if cn in _C.COUNTRY_LEAGUE_OVR_OVERRIDE else
                                       round(_C.CONTINENT_OVR_BONUS.get(ct, 0) + _C.COUNTRY_OVR_ADJ.get(cn, 0))))
                v = ((0, -fl, -hi, tid), fl, hi, r[3])
            self.seat[tid] = v
        return v

    def seat_lo(self, cur, tid, fl):
        """[2026-12-20 신민용 확정] 자리 OVR 하한 = 리그 하한 − SEL_LO. 다만 constants.VY_ENTRY_LO_CAP에 등록된 등급의 1부는
        min(그 값, 등록값) — S·SS급 1부의 유망주 입구를 88로(전력 외 수준). 하한을 낮추기만 하고 올리지는 않는다."""
        lo = fl - SEL_LO
        cap = getattr(_C, "VY_ENTRY_LO_CAP", None)
        if not cap:
            return lo
        v = self.seat_cap.get(tid, False)
        if v is False:
            from constants import get_country_league_grade
            r = cur.execute("SELECT l.tier, cn.name FROM teams t JOIN leagues l ON l.id = t.league_id "
                            "JOIN countries cn ON cn.id = l.country_id WHERE t.id=?", (tid,)).fetchone()
            v = cap.get(get_country_league_grade(r[1])) if (r and (r[0] or 1) == 1) else None
            self.seat_cap[tid] = v
        return lo if v is None else min(lo, int(v))

    def _v3_age_ok(self, e, tc, foreign):
        """나이 자격 — 18세 이상은 그대로. 16~17세(풀에 15세 이하는 없다)는 특급이면서 내국인 자리이고 유스팀 나라가 그 자리
        나라일 때만(국외 판정은 선수 국적이 아니라 유스팀 나라 기준). OVR ≥ 리그 하한 조건은 _v3_ok에서 본다."""
        if e[5] >= 18:
            return True
        return (not foreign) and e[0] in self.special and e[7] == tc

    def _v3_ok(self, e, tc, fl, lo, hi, p95, foreign, h18, hu):
        if not self._v3_age_ok(e, tc, foreign):
            return False
        if not (lo <= e[4] <= hi):
            return False
        if e[4] > (h18 if e[5] >= 18 else hu):   # 나이별 상한(18세 이상 +SEL_HI, 16~17세 +SEL_HI_U18)
            return False
        if e[5] < 18 and e[4] < fl:
            return False
        if p95 and e[9] < 95:
            return False
        return True

    def _best_v3(self, cands, tc, fl, lo, hi, p95, foreign, h18, hu, rpot):
        """자격을 통과한 후보 중 잠재력 높은 순 → 현재 OVR 높은 순 → 나이 많은 순 → 선수 id 작은 순."""
        best, bk = None, None
        for e in cands:
            if e[0] in self.used:
                continue
            if foreign and e[6] == tc:
                continue
            if not self._v3_ok(e, tc, fl, lo, hi, p95, foreign, h18, hu):
                continue
            if getattr(_C, "VY_SEL_POT_CAP", True) and not _pot_ok(e[9], rpot, e[5]):   # 18세 이상 잠재력 조건(B2, constants.VY_SEL_POT_CAP)
                continue
            k = (e[9], e[4], e[5], -e[0])
            if bk is None or k > bk:
                best, bk = e, k
        return best

    def pick_v3(self, cur, tid, pos, ovr, nat, age, pot):
        """신인 행 하나를 대신할 유스 → (선수 튜플, 단계) 또는 (None, None). 단계: own(유스 모구단 = 이 팀 또는 이 팀의 모구단)
        / domestic / continent / world — 기록 종류·계측용일 뿐 고르는 순서에는 영향이 없다(출신 구단 우선 없음).
        포지션은 색인 키라 GK는 GK끼리만 비교한다(지금 유스 풀에는 GK가 없어 GK 행은 늘 신인)."""
        if ovr is None:
            return None, None
        bp = int(pot if pot is not None else ovr)
        p95 = bp >= 95
        par, tc, tcont = self.team_info(cur, tid)
        if tc is None:
            return None, None
        _k, fl, ceil, _lid = self.seat_info(cur, tid)
        hi, h18, hu = _sel_hi(ceil)
        lo = self.seat_lo(cur, tid, fl)
        if nat == tc:
            e = self._best_v3(self._window("dom", self.dom, (tc, pos), lo, hi), tc, fl, lo, hi, p95, False, h18, hu, pot)
            stage = "domestic"
        else:
            if (age or 0) > 23:
                return None, None
            e = self._best_v3(self._window("cont", self.cont, (tcont, pos), lo, hi), tc, fl, lo, hi, p95, True, h18, hu, pot)
            stage = "continent"
            if e is None:
                e = self._best_v3(self._window("world", self.world, pos, lo, hi), tc, fl, lo, hi, p95, True, h18, hu, pot)
                stage = "world"
        if e is None:
            return None, None
        if e[2] is not None and e[2] in (tid, par):
            stage = "own"
        return e, stage

    def why_v3(self, cur, tid, pos, nat, age, pot):
        """[TRACE 전용] 신인으로 남은 자리의 사유 하나 — 포지션 → 외국인 완성 전력 → 국적 → 나이 → OVR → 95+ → 잠재력 → 이미 사용(같은 호출의
        더 높은 자리가 가져감) 순서로 처음 걸린 것. 자격 되는 미사용 후보가 있는데 남았다면 '오류'(0이어야 정상)."""
        par, tc, tcont = self.team_info(cur, tid)
        if tc is None:
            return "리그 없음"
        _k, fl, ceil, _lid = self.seat_info(cur, tid)
        hi, h18, hu = _sel_hi(ceil)
        lo = self.seat_lo(cur, tid, fl)
        foreign = nat != tc
        allp = self.world.get(pos, ())
        if not allp:
            return "포지션"
        if foreign and (age or 0) > 23:
            return "외국인 완성 전력"
        c1 = [e for e in allp if (e[6] != tc) == foreign]
        if not c1:
            return "국적"
        c2 = [e for e in c1 if self._v3_age_ok(e, tc, foreign)]
        if not c2:
            return "나이"
        c3 = [e for e in c2 if lo <= e[4] <= (h18 if e[5] >= 18 else hu) and (e[5] >= 18 or e[4] >= fl)]
        if not c3:
            return "OVR"
        bp = int(pot if pot is not None else 0)
        c4 = [e for e in c3 if bp < 95 or e[9] >= 95]
        if not c4:
            return "95+"
        c4 = [e for e in c4 if not getattr(_C, "VY_SEL_POT_CAP", True) or _pot_ok(e[9], pot, e[5])]
        if not c4:
            return "잠재력"
        if all(e[0] in self.used for e in c4):
            return "이미 사용"
        return "오류"

    def trace_v3(self, cur, year, src, rank, row, npot, e, stage, mid):
        tid = row[0]
        par, tc, tcont = self.team_info(cur, tid)
        _k, fl, ceil, lid = self.seat_info(cur, tid)
        d = {"y": year, "src": src, "mid": bool(mid), "rank": rank, "tid": tid, "lid": lid, "fl": fl, "ceil": ceil,
             "tc": tc, "tcont": tcont, "pos": row[2], "ovr": row[18], "age": row[19], "pot": npot,
             "foreign": row[21] != tc}
        if e is None:
            d["res"] = "new"
            d["why"] = self.why_v3(cur, tid, row[2], row[21], row[19], npot)
        else:
            d.update(res="youth", stage=stage, yid=e[0], yvt=e[1], ypar=e[2], yovr=e[4], yage=e[5], ynat=e[6],
                     ycn=e[7], ycont=e[8], ypot=e[9], ytal=self.talent.get(e[0], 0))
        return d


def substitute(c, year, rows, sal_idx, src, mid=False):
    """신인 행 목록 rows(ai_players INSERT 순서 — 0 team_id, 1 name, 2 position, 3~17 능력치 15개, 18 ovr, 19 age,
    20 sub_role, 21 nationality, 22 true_nationality, 23 contract_end_year, 24 last_transfer_year, 25 created_year,
    그다음 salary·potential_ovr(은퇴 대체는 26 salary, 나머지 경로는 27 salary — sal_idx로 받는다), 마지막 creation_source)
    중 유스로 대신할 수 있는 행은 유스를 데뷔시키고 뺀 목록을 돌려준다. 꺼져 있거나 유스 풀이 비어 있으면 rows 그대로.
    src: 대상 행의 creation_source — 문자열 하나 또는 여러 개(튜플·집합, [2026-11-30] 인원 보충의 squad_topup + pos_swap)."""
    if not rows or not on():
        return rows
    cur = c.cursor() if hasattr(c, "cursor") and not hasattr(c, "fetchone") else c
    pool = _Pool(cur, year)
    if not pool.n:
        return rows
    try:
        _cs = cur.execute("SELECT current_season FROM season_state WHERE id=1").fetchone()
        season = _cs[0] if _cs else 0
    except Exception:
        season = 0
    srcs = {src} if isinstance(src, str) else set(src)
    keep = []
    upd, logs = [], []
    if pool.v3sel:
        _substitute_v3(cur, year, rows, sal_idx, srcs, mid, pool, season, keep, upd, logs)
    for row in (() if pool.v3sel else rows):   # 새 선발이면 위에서 keep·upd·logs를 다 채웠다
        if len(row) < 29 or row[-1] not in srcs:   # 다른 출처(포지션 교체 등)의 행은 그대로
            keep.append(row)
            continue
        tid, pos, ovr, age, nat = row[0], row[2], row[18], row[19], row[21]
        # [2026-11-28 확정] 신인 행 잠재력: 은퇴 대체(sal_idx 26)는 27번 칸, 나머지 경로(sal_idx 27)는 26번 칸
        npot = row[27] if sal_idx == 26 else row[26]
        e, tier = pool.pick(cur, tid, pos, ovr, nat, age, npot)
        if e is None:
            keep.append(row)
            STATS[f"miss|{src}"] += 1
            continue
        pool.used.add(e[0])
        pid, vt, par, ppos, povr, page = e[0], e[1], e[2], e[3], e[4], e[5]
        cend, sal = row[23], row[sal_idx]
        ttype = OWN_TYPE if tier == "own" else EXT_TYPE
        upd.append((tid, cend, year, sal, pid))
        logs.append((season, year, pid, "", ppos, page, povr, vt, tid, 0, 0, 0.0, 0.0, ttype,
                     (1 if mid else 0), "", 0, 0, 0, sal, cend))
        STATS[f"{src}|{tier}"] += 1
    if upd:
        cur.executemany("UPDATE ai_players SET team_id=?, contract_end_year=?, last_transfer_year=?, salary=? "
                        "WHERE id=?", upd)
        cur.executemany("""INSERT INTO ai_transfer_log(
                season, year, player_id, player_name, player_position, player_age, player_ovr,
                from_team_id, to_team_id, from_team_prestige, to_team_prestige,
                from_team_avg_ovr, to_team_avg_ovr, transfer_type, is_mid_season, player_role,
                fee, is_loan, loan_return_year, salary, contract_end_year)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", logs)
    return keep


def _substitute_v3(cur, year, rows, sal_idx, srcs, mid, pool, season, keep, upd, logs):
    """[2026-11-30 VY_SA_SELECT_V3] 새 선발 — 대상 행을 자리 높은 순(seat_info 키 → 원래 행 번호)으로 처리하고, 남은 신인 행은
    원래 순서 그대로 keep에 담는다(신인 INSERT 순서 유지). 데뷔 기록(upd·logs)은 원래 행 순서로 쌓는다. 난수를 쓰지 않는다."""
    cand = [i for i, row in enumerate(rows) if len(row) >= 29 and row[-1] in srcs]
    cand.sort(key=lambda i: (pool.seat_info(cur, rows[i][0])[0], i))
    got = {}
    for rank, i in enumerate(cand):
        row = rows[i]
        npot = row[27] if sal_idx == 26 else row[26]
        e, tier = pool.pick_v3(cur, row[0], row[2], row[18], row[21], row[19], npot)
        if e is not None:
            pool.used.add(e[0])
            got[i] = (e, tier)
            STATS[f"{row[-1]}|{tier}"] += 1
        else:
            STATS[f"miss|{row[-1]}"] += 1
        if TRACE:
            EVENTS.append(pool.trace_v3(cur, year, row[-1], rank, row, npot, e, tier, mid))
    for i, row in enumerate(rows):
        g = got.get(i)
        if g is None:
            keep.append(row)
            continue
        e, tier = g
        tid = row[0]
        pid, vt, ppos, povr, page = e[0], e[1], e[3], e[4], e[5]
        cend, sal = row[23], row[sal_idx]
        ttype = OWN_TYPE if tier == "own" else EXT_TYPE
        upd.append((tid, cend, year, sal, pid))
        logs.append((season, year, pid, "", ppos, page, povr, vt, tid, 0, 0, 0.0, 0.0, ttype,
                     (1 if mid else 0), "", 0, 0, 0, sal, cend))