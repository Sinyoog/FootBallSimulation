# -*- coding: utf-8 -*-
"""[2026-11-28 신민용 확정 ③ — 유스 사다리 내부 승격 · 폐쇄 유스팀 선수 재배치] 검증용 스위치 기본 OFF.
constants.VY_LADDER_PROMO / constants.VY_CLOSE_RELOCATE 주석 참고. 두 스위치가 꺼져 있으면 이 모듈은 불리지 않는다
(호출부에서 스위치를 먼저 본다 — 원본과 100% 같다).

배경(② 기준선, 시드 1·2 × 6시즌): 23세 이하 C→자기 B 주전급 후보의 74~76%, B→자기 1군 주전급 후보의 47~49%가 위 팀에
빈자리가 있고 들어가면 18위 안인데도 올라가지 못했다 — 23세 이하를 자기 구단 위 단계로 올리는 코드 경로가 없었다(일반
이적시장 영입 판단도 자기 산하팀을 우선하지 않는다). 폐쇄 유스팀 선수는 정리(_purge) 직전 이동 시도가 없어 52~54%가
그대로 지워졌는데, 그중 96.8%는 같은 나라에 받을 수 있는 팀(빈자리·포지션 그룹·팀 최저 OVR 이상)이 있었다.

① 사다리 승격 run_ladder(c, year) — 오프시즌 외국인 정원 정리 뒤, 산하팀 연령 정리·채우기 앞(일반 이적시장 뒤).
   · 순서: 1단계 산하팀(B) → 1군, 2단계(C) → 1단계(B), …, 마지막 유스 → 가장 아래 산하팀(C가 있으면 C만, 없으면 B).
     위에서부터 처리해 위 단계에서 생긴 빈자리를 아래 단계가 채운다. 한 오프시즌에 한 선수는 한 단계만.
   · 대상: 나이 갱신 뒤 23세 이하, GK 제외(이번 단계 범위 한정), 임대 중 제외, 이번 오프시즌에 이미 이동한 선수 제외.
   · 판정(모두 통과): 주전급 = OVR ≥ 받을 팀 OVR 상위 11명 평균 − 5 / 넣으면 받을 팀 OVR 순위 18위 이내(본인 포함) /
     받을 팀 인원 < 등급별 최대 정원 / 포지션 그룹 상한 이하 / 외국인 정원 안. 내 선수가 뛰는 구단·군 팀은 받지 않는다.
   · 같은 받을 팀 후보는 OVR → 잠재력 → id 순. 한 명 넣을 때마다 받을 팀 상태(인원·포지션 그룹·외국인 수·상위 11명
     평균·순위)를 다시 계산. 밀어내기 없음, 연간 할당 없음.
   · 계약: 이적료 0, 연봉 = 받을 팀 기준 _calc_ai_salary(0이면 기존 유스 승격과 같은 하한 _promotion_salary_floor),
     계약 만료 = max(기존, 올해+1). 기록 종류: 유스 사다리 승격(1군)/(B팀)/(C팀).
② 폐쇄 재배치 relocate_closed(cur, vts, ids, year) — virtual_youth.sa_close 안, 정리(_purge) 직전.
   · 받을 팀: 폐쇄되는 유스팀 모구단 나라의 성인 1군 팀(산하팀·가상 유스·군 팀·내 선수 구단 제외).
   · C2 조건: 인원 < 최대 정원 / 포지션 그룹 상한 이하 / 외국인 정원 안 / 넣으면 팀 18위 이내.
   · 나라별로 잠재력 → OVR → id 순으로 한 명씩, 조건을 만족하는 팀 중 가장 높은 부(같으면 상위 11명 평균 높은 팀,
     그다음 팀 id). 한 명마다 받을 팀 상태를 다시 계산. 못 들어간 선수는 호출부가 기존 _purge로 정리.
   · 계약: 이적료 0, 연봉 = 위와 같은 공식, 계약 만료 = 올해 + 기존 신인 공식(random.randint(2, 4)). 기록 종류: 유스팀 폐쇄 이적."""
import collections

import constants as _C

TYPE_FIRST = "유스 사다리 승격(1군)"
TYPE_B = "유스 사다리 승격(B팀)"
TYPE_C = "유스 사다리 승격(C팀)"
TYPE_CLOSE = "유스팀 폐쇄 이적"
STAR_GAP = 5          # 주전급: 받을 팀 OVR 상위 11명 평균 − 이 값 이상
RANK_MAX = 18         # 넣었을 때 팀 안 OVR 순위(본인 포함) 이 값 이내
MAX_AGE = 23
STATS = collections.Counter()   # 계측(동작과 무관)
EVENTS = []                     # (연도, 종류, 선수, 출발 팀, 받은 팀, OVR, 잠재력, 나이, 넣은 뒤 순위, OVR−상위11평균) — 측정 도구용


def _event(e):
    EVENTS.append(e)
    if len(EVENTS) > 200000:   # 긴 세이브에서 계측 목록이 끝없이 커지지 않게
        del EVENTS[:100000]


def ladder_on():
    return bool(getattr(_C, "VY_LADDER_PROMO", False))


def relocate_on():
    return bool(getattr(_C, "VY_CLOSE_RELOCATE", False))


def _cur(c):
    return c.cursor() if hasattr(c, "cursor") and not hasattr(c, "fetchone") else c


# ── 공통: 받을 팀 상태 ────────────────────────────────────────────────────────────────────────────────
class _Team:
    """받을 팀 한 곳의 현재 상태(한 명 넣을 때마다 add로 갱신)."""

    __slots__ = ("tid", "name", "tier", "cname", "cont", "grade", "smax", "ovrs", "grp", "nfor", "qhi")

    def __init__(self, tid, name, tier, cname, cont, roster):
        import ai_lifecycle as _AL
        from constants import get_country_league_grade
        from database import get_foreign_quota_range, is_roster_foreign
        self.tid, self.name, self.tier, self.cname, self.cont = tid, name, (tier or 1), cname, cont
        self.grade = get_country_league_grade(cname)
        self.smax = _AL._squad_min_max(self.grade, self.tier)[1]
        self.ovrs = sorted(((o or 0) for _p, _pos, _n, o in roster), reverse=True)
        self.grp = collections.Counter(_AL._POS_GROUP.get(pos, "FW") for _p, pos, _n, _o in roster)
        self.nfor = sum(1 for _p, _pos, nat, _o in roster if is_roster_foreign(nat, cname))
        self.qhi = get_foreign_quota_range(cname, cont, tier=self.tier)[1]

    def avg11(self):
        top = self.ovrs[:11]
        return (sum(top) / len(top)) if top else None

    def rank_if_added(self, ovr):
        """넣었을 때 팀 안 OVR 순위(본인 포함) — 같은 OVR이면 본인이 앞(좋은 쪽 순위)."""
        return 1 + sum(1 for o in self.ovrs if o > ovr)

    def fits(self, pos, nat, ovr):
        """정원·포지션 그룹·외국인·18위 조건(주전급 −5는 사다리에서만 따로 본다). 통과하면 (순위, OVR−평균)."""
        import ai_lifecycle as _AL
        from database import is_roster_foreign
        if len(self.ovrs) >= self.smax:
            return None
        g = _AL._POS_GROUP.get(pos, "FW")
        if self.grp[g] >= _C.YOUTH_POS_GROUP_CAP.get(g, 99):
            return None
        if is_roster_foreign(nat, self.cname) and (self.qhi is None or self.nfor + 1 > self.qhi):
            return None
        rk = self.rank_if_added(ovr)
        if rk > RANK_MAX:
            return None
        avg = self.avg11()
        return rk, (ovr - avg) if avg is not None else 0.0

    def add(self, pos, nat, ovr):
        import ai_lifecycle as _AL
        from database import is_roster_foreign
        self.ovrs.append(ovr)
        self.ovrs.sort(reverse=True)
        self.grp[_AL._POS_GROUP.get(pos, "FW")] += 1
        if is_roster_foreign(nat, self.cname):
            self.nfor += 1


def _team_rows(cur):
    """{팀 id: (이름, 상태, 모구단, 부수, 나라, 대륙, 리그 있음)} — 가상 유스는 리그가 없어 팀 행 나라를 쓴다."""
    out = {}
    for tid, name, st, par, tier, cn, ct, lid in cur.execute(
            "SELECT t.id, t.name, t.classification_status, t.parent_team_id, t.current_tier, cn.name, cn.continent, "
            "t.league_id FROM teams t LEFT JOIN leagues l ON l.id = t.league_id "
            "LEFT JOIN countries cn ON cn.id = COALESCE(l.country_id, t.country_id)").fetchall():
        out[tid] = (name or "", st or "NORMAL", par, tier, cn, ct, lid is not None)
    return out


def _rosters(cur, tids=None):
    """{팀: [(선수 id, 포지션, 국적, OVR)]}"""
    out = collections.defaultdict(list)
    for pid, tid, pos, nat, ovr in cur.execute(
            "SELECT id, team_id, position, nationality, ovr FROM ai_players").fetchall():
        if tids is None or tid in tids:
            out[tid].append((pid, pos, nat, ovr))
    return out


def _my_team(cur):
    try:
        r = cur.execute("SELECT current_team_id FROM my_player WHERE id=1").fetchone()
        return r[0] if r and r[0] else None
    except Exception:
        return None


def _season(cur):
    try:
        r = cur.execute("SELECT current_season FROM season_state WHERE id=1").fetchone()
        return r[0] if r else 0
    except Exception:
        return 0


def _salary(t, ovr, year):
    import ai_lifecycle as _AL
    sal = _AL._calc_ai_salary(t.grade, t.tier, ovr, t.cname, t.name, t.tid, year)
    if not (sal or 0) > 0:
        sal, _f = _AL._promotion_salary_floor(
            {"grade": t.grade, "tier": t.tier, "cname": t.cname, "tname": t.name}, ovr, t.tid, year, sal)
    return sal


def _ladder_levels(cur, aff, teams):
    """{산하팀: 단계(1=B, 2=C, …)} — ai_lifecycle._affiliate_ladder와 같은 기준(지금 부수 → 직전 오프시즌 단계 → 팀 id)을
    읽기만 해서 계산한다(그 함수는 affiliate_ladder 표를 다시 쓰므로 여기서는 부르지 않는다)."""
    try:
        prev = {int(a): int(b) for a, b in cur.execute("SELECT team_id, level FROM affiliate_ladder").fetchall()}
    except Exception:
        prev = {}
    by_parent = collections.defaultdict(list)
    for ch, pa in aff.items():
        by_parent[pa].append(ch)
    out = {}
    for pa, chs in by_parent.items():
        chs.sort(key=lambda t: ((teams.get(t, (None,) * 4)[3] or 99), prev.get(t, 99), t))
        for i, t in enumerate(chs):
            out[t] = i + 1
    return out


# ── ① 사다리 승격 ─────────────────────────────────────────────────────────────────────────────────────
def run_ladder(c, year):
    """반환 {"b_to_first": n, "c_to_b": n, "youth": n, ...} — 단계별 승격 인원."""
    import ai_lifecycle as _AL
    from youth import virtual_youth as _VY
    import military_service as _MS
    cur = _cur(c)
    res = collections.Counter()
    aff = dict(_AL._youth_aff(cur) or {})
    if not aff:
        return dict(res)
    teams = _team_rows(cur)
    level = _ladder_levels(cur, aff, teams)
    mil = set(_MS.get_military_team_ids(cur.connection if hasattr(cur, "connection") else cur))
    my = _my_team(cur)
    vt_by_parent = {}
    if _VY.standalone():
        closed = _VY.sa_closed(cur)
        for tid, (nm, st, par, tier, cn, ct, has_l) in teams.items():
            if st == _VY.STATUS and par and tid not in closed:
                vt_by_parent[par] = tid
    # 사슬: 모구단 → [단계 1, 단계 2, …]
    chain = collections.defaultdict(list)
    for t, pa in aff.items():
        chain[pa].append(t)
    for pa in chain:
        chain[pa].sort(key=lambda t: level.get(t, 99))
    # 선수(대상 조건은 아래에서): 출발 팀 → [(id, pos, nat, ovr, pot, age, loan, lty, cend, name)]
    src_tids = set(aff) | set(vt_by_parent.values())
    pl = collections.defaultdict(list)
    for r in cur.execute(
            "SELECT id, team_id, position, nationality, ovr, potential_ovr, age, on_loan_from_team_id, "
            "COALESCE(last_transfer_year, 0), COALESCE(contract_end_year, 0), name FROM ai_players").fetchall():
        if r[1] in src_tids:
            pl[r[1]].append(tuple(r))
    rosters = _rosters(cur, set(aff) | set(chain))
    tstate = {}
    gk_extra = {}
    if getattr(_C, "AFF_GK_FIRST", False):
        # [2026-11-28 ③ AFF_GK_FIRST] 산하팀에 GK 선확보 자리만큼 정원을 비워 둔다(youth_paths.gk_reserve)
        from youth import youth_paths as _YP
        gk_extra = _YP.ladder_gk_extra(cur, set(aff), year)

    def team_state(tid):
        if tid not in tstate:
            nm, st, par, tier, cn, ct, has_l = teams[tid]
            tstate[tid] = _Team(tid, nm, tier, cn, ct, rosters.get(tid, []))
            if gk_extra.get(tid):
                tstate[tid].smax -= gk_extra[tid]
        return tstate[tid]

    moved = set()
    upd, logs = [], []
    season = _season(cur)

    def eligible(p):
        pid, _t, pos, nat, ovr, pot, age, loan, lty, cend, name = p
        return (pid not in moved and (age or 0) <= MAX_AGE and pos != "GK" and not loan and lty != year
                and ovr is not None)

    def promote(src, dst, ttype, key):
        if dst in mil or dst == my or dst not in teams or not teams[dst][6]:
            return
        t = team_state(dst)
        cands = sorted((p for p in pl.get(src, []) if eligible(p)),
                       key=lambda p: (-(p[4] or 0), -(p[5] or 0), p[0]))
        for p in cands:
            pid, _t, pos, nat, ovr, pot, age, loan, lty, cend, name = p
            avg = t.avg11()
            if avg is None or ovr < avg - STAR_GAP:
                res[f"{key}|주전급 아님"] += 1
                continue
            fit = t.fits(pos, nat, ovr)
            if fit is None:
                res[f"{key}|조건 미달(정원·포지션·외국인·18위)"] += 1
                continue
            rk, gap = fit
            sal = _salary(t, ovr, year)
            new_cend = max(cend or 0, year + 1)
            upd.append((dst, sal, new_cend, year, pid))
            logs.append((season, year, pid, name or "", pos, age or 0, ovr, src, dst, 0, 0, 0.0, 0.0, ttype, 0, "",
                         0, 0, 0, sal, new_cend))
            t.add(pos, nat, ovr)
            rosters[dst].append((pid, pos, nat, ovr))
            # 나간 팀 상태도 바로 반영(다음 단계에서 그 팀이 받을 팀이 되면 빈자리·평균·순위가 맞아야 한다)
            rosters[src] = [r for r in rosters.get(src, []) if r[0] != pid]
            tstate.pop(src, None)
            moved.add(pid)
            res[key] += 1
            _event((year, ttype, pid, src, dst, ovr, pot, age, rk, round(gap, 2)))

    # 1) 산하팀 단계 순서대로 위로: 단계1 → 1군, 단계2 → 단계1, …
    max_lv = max((len(v) for v in chain.values()), default=0)
    for lv in range(1, max_lv + 1):
        for pa in sorted(chain):
            ch = chain[pa]
            if len(ch) < lv:
                continue
            src = ch[lv - 1]
            dst = pa if lv == 1 else ch[lv - 2]
            if lv == 1:
                promote(src, dst, TYPE_FIRST, "b_to_first")
            else:
                promote(src, dst, TYPE_B if lv == 2 else TYPE_C, "c_to_b" if lv == 2 else f"lv{lv}_up")
    # 2) 유스 → 가장 아래 산하팀(C가 있으면 C만, 없으면 B) — 자리가 없으면 이번 오프시즌엔 이동하지 않는다
    for pa in sorted(vt_by_parent):
        ch = chain.get(pa)
        if not ch:
            continue
        dst = ch[-1]
        promote(vt_by_parent[pa], dst, TYPE_B if len(ch) == 1 else TYPE_C, "youth")
    if upd:
        cur.executemany("UPDATE ai_players SET team_id=?, salary=?, contract_end_year=?, last_transfer_year=? WHERE id=?",
                        upd)
        _insert_logs(cur, logs)
    for k, v in res.items():
        STATS[f"ladder|{k}"] += v
    return dict(res)


def _insert_logs(cur, logs):
    cur.executemany(
        """INSERT INTO ai_transfer_log(
            season, year, player_id, player_name, player_position, player_age, player_ovr,
            from_team_id, to_team_id, from_team_prestige, to_team_prestige,
            from_team_avg_ovr, to_team_avg_ovr, transfer_type, is_mid_season, player_role,
            fee, is_loan, loan_return_year, salary, contract_end_year)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", logs)


# ── ② 폐쇄 유스팀 선수 재배치 ─────────────────────────────────────────────────────────────────────────
def relocate_closed(cur, vts, ids, year):
    """폐쇄되는 유스팀 vts의 선수 ids 중 국내 성인 1군 팀(C2)에 들어간 선수 id 집합을 돌려준다(나머지는 호출부가 정리)."""
    import random
    from youth import virtual_youth as _VY
    import military_service as _MS
    cur = _cur(cur)
    placed = set()
    if not ids:
        return placed
    teams = _team_rows(cur)
    mil = set(_MS.get_military_team_ids(cur.connection if hasattr(cur, "connection") else cur))
    my = _my_team(cur)
    vset = set(vts)
    # 폐쇄 유스팀 → 모구단 나라(모구단 리그 나라, 없으면 유스팀 행 나라)
    country_of_vt = {}
    for vt in vset:
        v = teams.get(vt)
        if not v:
            continue
        pv = teams.get(v[2])
        country_of_vt[vt] = (pv[4], pv[5]) if pv and pv[4] else (v[4], v[5])
    idset = set(ids)
    players = collections.defaultdict(list)
    for pid, tid, pos, nat, ovr, pot, age, name in cur.execute(
            "SELECT id, team_id, position, nationality, ovr, potential_ovr, age, name FROM ai_players").fetchall():
        if pid in idset and tid in vset and tid in country_of_vt:
            players[country_of_vt[tid]].append((pid, tid, pos, nat, ovr or 0, pot, age, name))
    if not players:
        return placed
    want = {k[0] for k in players}
    recv = [tid for tid, (nm, st, par, tier, cn, ct, has_l) in teams.items()
            if has_l and cn in want and st not in ("AFFILIATE", _VY.STATUS) and tid not in mil and tid != my]
    rosters = _rosters(cur, set(recv))
    by_cn = collections.defaultdict(list)
    for tid in recv:
        nm, st, par, tier, cn, ct, has_l = teams[tid]
        by_cn[cn].append(_Team(tid, nm, tier, cn, ct, rosters.get(tid, [])))
    upd, logs = [], []
    season = _season(cur)
    for (cn, ct) in sorted(players, key=lambda k: (k[0] or "")):
        cand_teams = by_cn.get(cn, [])
        for pid, vt, pos, nat, ovr, pot, age, name in sorted(
                players[(cn, ct)], key=lambda p: (-(p[5] or 0), -p[4], p[0])):
            best = None
            for t in cand_teams:
                fit = t.fits(pos, nat, ovr)
                if fit is None:
                    continue
                k = (t.tier, -(t.avg11() or 0), t.tid)
                if best is None or k < best[0]:
                    best = (k, t, fit)
            if best is None:
                STATS["relocate|미배치"] += 1
                continue
            _k, t, (rk, gap) = best
            sal = _salary(t, ovr, year)
            cend = year + random.randint(2, 4)   # 기존 신인 계약 공식(_gen_topup_rows)
            upd.append((t.tid, sal, cend, year, pid))
            logs.append((season, year, pid, name or "", pos, age or 0, ovr, vt, t.tid, 0, 0, 0.0, 0.0, TYPE_CLOSE, 0, "",
                         0, 0, 0, sal, cend))
            t.add(pos, nat, ovr)
            placed.add(pid)
            STATS["relocate|배치"] += 1
            _event((year, TYPE_CLOSE, pid, vt, t.tid, ovr, pot, age, rk, round(gap, 2)))
    if upd:
        cur.executemany("UPDATE ai_players SET team_id=?, salary=?, contract_end_year=?, last_transfer_year=? WHERE id=?",
                        upd)
        _insert_logs(cur, logs)
    return placed