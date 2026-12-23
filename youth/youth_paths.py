# -*- coding: utf-8 -*-
"""[2026-11-28 신민용 확정 ③ — 유스 재능·진로 묶음] 검증용 스위치 기본 OFF(자기 유스 조기 콜업 run_own_callup만
2026-11-29 채택 — 스위치 없이 오프시즌마다 실행). 나머지 기능은 스위치가 꺼져 있으면 불리지 않는다.

constants의 VY_TALENT_V2 · VY_SCOUT_YOUTH · UPWARD_DEST_GATE · AFF_GK_FIRST 정의부 주석 참고.

공통 — 목적지 경쟁력 D(dest_ok): 실제로 선수를 받는 팀 자체의 선수단 기준.
   · 받을 팀 OVR 상위 11명 평균(본인 제외) − D_GAP 이상
   · 같은 포지션 그룹(GK/DF/MF/FW) 안 순위(본인 포함)가 D_GROUP_RANK 이내(GK 2 · DF 5 · MF 5 · FW 4)
   · 받을 팀 인원 < 등급별 최대 정원 / 포지션 그룹 상한(YOUTH_POS_GROUP_CAP) 이하 / 외국인 정원 안
   부포지션은 선수 자료에 없어 주포지션 그룹으로만 본다.

(가) 재능 생성 youth_potential — virtual_youth._fill_cells가 만든 유스 행의 잠재력만 대체한다(현재 OVR 생성은 그대로).
   · 기준점 A = 모구단 선수 OVR 상위 11명 평균(11명 미만이면 전원 평균), 생성 시점. 모구단 선수가 없으면 원래 잠재력 유지.
   · 구간(잠재력 − A): 일반 A−21~A−11 / 유망주 A−10~A−6 / 핵심 재목 A−5~A−1 / 초특급 A~A+4(0쪽 가중 40·25·17·11·7).
   · 구간 확률은 (나라 등급 묶음, 명문 등급) 12조합 표 TALENT_BANDS, 상위 꼬리는 TALENT_TAIL — 당첨되면 구간 결과를 버리고
     95~99를 TAIL_WEIGHTS로 뽑는다(대체 방식). 잠재력은 현재 OVR 이상, 99 이하.
   · 난수: 선수마다 (월드 키, 연도, 유스팀, 순번, 칸, 모드)로 시드한 전용 random.Random — 게임 random 흐름을 쓰지 않는다.

① 자기 유스 조기 콜업 run_own_callup(c, year) — 오프시즌, 잠재력 발굴 스카우팅 직전(외부 영입보다 먼저).
   · 대상: 열린 유스팀의 17~21세 필드 유스(임대 중·이번 오프시즌 이동 제외), 잠재력 ≥ A − 5(핵심 재목 이상).
   · 받을 팀: 모구단 1군(리그 팀, 군 팀·내 선수 구단 제외), D 통과(빈자리 포함). 모구단당 1년 최대 CALLUP_MAX명.
   · 순서: 잠재력 → OVR → id. 이적료 0, 연봉 = 받을 팀 공식(youth_ladder._salary), 계약 만료 = 올해 + 3(난수 없음).
     기록 종류: 유스 조기 콜업.

GK 우선 수급 — gk_reserve(gk_now, prev_short): GK 3명+ → 0 / 2명 → 직전 오프시즌 끝에도 3명 미만이면 1, 아니면 0(GK 2명
   한 시즌 허용 정책 그대로) / 1명 이하 → 3 − 현재. 사다리 유스→산하팀·C→B 단계는 이만큼 정원을 비워 두고
   (youth_ladder가 호출), 산하팀 영입 직후 aff_gk_fill이 GK를 먼저 채운다(받을 팀 최대 정원 안에서만)."""
import collections
import random
import zlib

import constants as _C

TYPE_CALLUP = "유스 조기 콜업"
TYPE_SCOUT = "유스 발굴 스카우팅"
D_GAP = 5
D_GROUP_RANK = {"GK": 2, "DF": 5, "MF": 5, "FW": 4}
CALLUP_MIN_AGE, CALLUP_MAX_AGE = 17, 23   # [2026-11-29 채택] 21 → 23 — 고재능 자기 유스가 22세 전후 경쟁선에 닿는 실측 반영
CALLUP_GAP = 5          # 잠재력 ≥ A − 이 값(핵심 재목 이상)
CALLUP_MAX = 2          # 모구단당 1년
TALENT_BANDS = {        # (나라 등급 묶음, 명문 묶음 3/2(1·2급)/0(비명문)) → 일반·유망주·핵심 재목·초특급(%)
    ("SS·S", 3): (15, 40, 38, 7), ("SS·S", 2): (20, 45, 30, 5), ("SS·S", 0): (50, 34, 13, 3),
    ("A", 3): (30, 35, 28, 7), ("A", 2): (45, 33, 18, 4), ("A", 0): (55, 32, 10, 3),
    ("B", 3): (45, 33, 18, 4), ("B", 2): (52, 30, 15, 3), ("B", 0): (62, 28, 8, 2),
    ("C~F", 3): (52, 30, 15, 3), ("C~F", 2): (58, 28, 12, 2), ("C~F", 0): (62, 30, 6, 2)}
TALENT_TAIL = {         # 상위 꼬리 확률(%)
    ("SS·S", 3): 0.80, ("SS·S", 2): 0.50, ("SS·S", 0): 0.12,
    ("A", 3): 0.40, ("A", 2): 0.30, ("A", 0): 0.08,
    ("B", 3): 0.25, ("B", 2): 0.15, ("B", 0): 0.05,
    ("C~F", 3): 0.15, ("C~F", 2): 0.10, ("C~F", 0): 0.03}
TAIL_VALUES, TAIL_WEIGHTS = (95, 96, 97, 98, 99), (50, 27, 14, 6, 3)
TOP_OFFSETS, TOP_WEIGHTS = (0, 1, 2, 3, 4), (40, 25, 17, 11, 7)
STATS = collections.Counter()   # 계측(동작과 무관)
EVENTS = []                     # (연도, 종류, 선수, 출발 팀, 받은 팀, OVR, 잠재력, 나이, 그룹 순위, OVR−상위11평균)


def _on(name):
    return bool(getattr(_C, name, False))



def _event(e):
    EVENTS.append(e)
    if len(EVENTS) > 200000:
        del EVENTS[:100000]


def _cur(c):
    return c.cursor() if hasattr(c, "cursor") and not hasattr(c, "fetchone") else c


def grade_group(grade):
    return "SS·S" if grade in ("SS", "S") else "A" if grade == "A" else "B" if grade == "B" else "C~F"


def prestige_group(level):
    return 3 if level == 3 else 2 if level in (1, 2) else 0


# ── 목적지 경쟁력 D ─────────────────────────────────────────────────────────────────────────────────────
class _DTeam:
    __slots__ = ("tid", "cname", "smax", "qhi", "ovrs", "grp", "n", "nfor")

    def __init__(self, tid, cname, cont, tier, roster):
        import ai_lifecycle as _AL
        from constants import get_country_league_grade
        from database import get_foreign_quota_range, is_roster_foreign
        self.tid, self.cname = tid, cname
        g = get_country_league_grade(cname)
        self.smax = _AL._squad_min_max(g, tier or 1)[1]
        self.qhi = get_foreign_quota_range(cname, cont, tier=tier or 1)[1]
        self.ovrs = sorted(((o or 0) for _pos, _nat, o in roster), reverse=True)
        self.grp = collections.defaultdict(list)
        for pos, _nat, o in roster:
            self.grp[_AL._POS_GROUP.get(pos, "FW")].append(o or 0)
        for k in self.grp:
            self.grp[k].sort(reverse=True)
        self.n = len(roster)
        self.nfor = sum(1 for _pos, nat, _o in roster if is_roster_foreign(nat, cname))


class DGate:
    """팀별 상태를 한 번 읽어 두고 D를 판정한다. add/remove로 이동을 반영."""

    def __init__(self, cur, rosters=None, meta=None):
        self.cur = _cur(cur)
        self._roster = rosters
        self._meta = meta
        self.t = {}
        self.extra = collections.Counter()   # 받을 팀별 이번 단계 정원 감산(GK 선확보)

    def _load(self):
        if self._roster is None:
            r = collections.defaultdict(list)
            for tid, pos, nat, ovr in self.cur.execute(
                    "SELECT team_id, position, nationality, ovr FROM ai_players").fetchall():
                r[tid].append((pos, nat, ovr))
            self._roster = r
        if self._meta is None:
            self._meta = {tid: (cn, ct, tier) for tid, cn, ct, tier in self.cur.execute(
                "SELECT t.id, cn.name, cn.continent, t.current_tier FROM teams t JOIN leagues l ON l.id = t.league_id "
                "JOIN countries cn ON cn.id = l.country_id").fetchall()}

    def state(self, tid):
        if tid not in self.t:
            self._load()
            m = self._meta.get(tid)
            self.t[tid] = None if m is None else _DTeam(tid, m[0], m[1], m[2], self._roster.get(tid, []))
        return self.t[tid]

    def check(self, tid, pos, nat, ovr):
        """통과하면 (그룹 순위, OVR − 상위11평균), 아니면 (None, 실패 사유)."""
        import ai_lifecycle as _AL
        from database import is_roster_foreign
        s = self.state(tid)
        if s is None:
            return None, "받을 팀 아님"
        if s.n >= s.smax - self.extra.get(tid, 0):
            return None, "정원"
        g = _AL._POS_GROUP.get(pos, "FW")
        grp = s.grp.get(g, [])
        if len(grp) >= _C.YOUTH_POS_GROUP_CAP.get(g, 99):
            return None, "포지션 그룹 상한"
        if is_roster_foreign(nat, s.cname) and (s.qhi is None or s.nfor + 1 > s.qhi):
            return None, "외국인 정원"
        top = s.ovrs[:11]
        avg = (sum(top) / len(top)) if top else None
        if avg is not None and ovr < avg - D_GAP:
            return None, "주전 평균 −5 미만"
        rk = 1 + sum(1 for o in grp if o > ovr)
        if rk > D_GROUP_RANK.get(g, 5):
            return None, "포지션 그룹 순위"
        return (rk, (ovr - avg) if avg is not None else 0.0), None

    def ok(self, tid, pos, nat, ovr):
        return self.check(tid, pos, nat, ovr)[0] is not None

    def add(self, tid, pos, nat, ovr):
        import ai_lifecycle as _AL
        from database import is_roster_foreign
        s = self.state(tid)
        if s is None:
            return
        o = ovr or 0
        s.ovrs.append(o)
        s.ovrs.sort(reverse=True)
        lst = s.grp[_AL._POS_GROUP.get(pos, "FW")]
        lst.append(o)
        lst.sort(reverse=True)
        s.n += 1
        if is_roster_foreign(nat, s.cname):
            s.nfor += 1

    def remove(self, tid, pos, nat, ovr):
        import ai_lifecycle as _AL
        from database import is_roster_foreign
        s = self.t.get(tid)
        if s is None:
            return
        o = ovr or 0
        if o in s.ovrs:
            s.ovrs.remove(o)
        lst = s.grp.get(_AL._POS_GROUP.get(pos, "FW"))
        if lst and o in lst:
            lst.remove(o)
        s.n = max(0, s.n - 1)
        if is_roster_foreign(nat, s.cname):
            s.nfor = max(0, s.nfor - 1)


# ── (가) 재능 생성 ──────────────────────────────────────────────────────────────────────────────────────
def draw_potential(rng, A, key, ovr):
    """전용 난수 rng로 잠재력 하나 — 구간 추첨 후 상위 꼬리(당첨 시 대체). 반환 (잠재력, 구간 이름)."""
    w = TALENT_BANDS[key]
    u = rng.random() * 100.0
    if u < w[0]:
        p, band = A - 11 - rng.randint(0, 10), "일반"
    elif u < w[0] + w[1]:
        p, band = A - rng.randint(6, 10), "유망주"
    elif u < w[0] + w[1] + w[2]:
        p, band = A - rng.randint(1, 5), "핵심 재목"
    else:
        p, band = A + rng.choices(TOP_OFFSETS, TOP_WEIGHTS)[0], "초특급"
    if rng.random() * 100.0 < TALENT_TAIL[key]:
        p, band = rng.choices(TAIL_VALUES, TAIL_WEIGHTS)[0], "상위 꼬리"
    return max(int(ovr or 0), min(99, int(round(p)))), band


def parent_anchor(cur, parent_id):
    """모구단 OVR 상위 11명 평균(11명 미만이면 전원 평균). 선수가 없으면 None."""
    o = sorted((r[0] or 0 for r in cur.execute("SELECT ovr FROM ai_players WHERE team_id=?", (parent_id,))),
               reverse=True)[:11]
    return (sum(o) / len(o)) if o else None


def youth_potential(cur, ctx, vt, pname, cname, year, seq, cell, mode, ovr, base_pot):
    """유스팀 vt에 지금 만드는 선수의 새 잠재력(모구단이 없거나 선수가 없으면 base_pot 그대로). ctx는 호출 한 번 동안 캐시."""
    from constants import get_country_league_grade
    from data.prestige_clubs import prestige_level
    from youth import virtual_youth as _VY
    cache = ctx.setdefault("_yp", {})
    info = cache.get(vt)
    if info is None:
        r = cur.execute("SELECT parent_team_id FROM teams WHERE id=?", (vt,)).fetchone()
        par = r[0] if r else None
        A = parent_anchor(cur, par) if par else None
        key = (grade_group(get_country_league_grade(cname)), prestige_group(prestige_level(cname, pname)))
        info = cache[vt] = (A, key)
    A, key = info
    if A is None:
        STATS["talent|모구단 없음(원래 잠재력)"] += 1
        return base_pot
    wk = cache.get("_wkey")
    if wk is None:
        wk = cache["_wkey"] = _VY._v3_key(cur)
    rng = random.Random(zlib.crc32(f"{wk}|{year}|{vt}|{seq}|{cell}|{mode}".encode()))
    p, band = draw_potential(rng, A, key, ovr)
    STATS[f"talent|{key[0]}·{key[1]}|{band}"] += 1
    return p


# ── GK 우선 수급 ────────────────────────────────────────────────────────────────────────────────────────
def gk_reserve(gk_now, prev_short):
    if gk_now >= 3:
        return 0
    if gk_now == 2:
        return 1 if prev_short else 0
    return 3 - gk_now


def aff_gk_plan(cur, year):
    """{산하팀: (만들 GK 수, (이름, 부수, 나라, 대륙, 등급))} — 필요량 gk_reserve와 최대 정원까지 남은 자리 중 작은 값."""
    import ai_lifecycle as _AL
    from constants import get_country_league_grade
    aff = dict(_AL._youth_aff(cur) or {})
    if not aff:
        return {}
    prev = _AL._gk_short_prev_teams(cur, year)
    size, gk = collections.Counter(), collections.Counter()
    for tid, pos in cur.execute("SELECT team_id, position FROM ai_players").fetchall():
        if tid in aff:
            size[tid] += 1
            if pos == "GK":
                gk[tid] += 1
    rows = cur.execute(
        "SELECT t.id, t.name, t.current_tier, cn.name, cn.continent FROM teams t JOIN leagues l ON l.id = t.league_id "
        "JOIN countries cn ON cn.id = l.country_id").fetchall()
    need = {}
    for tid, nm, tier, cn, ct in rows:
        if tid not in aff:
            continue
        g = get_country_league_grade(cn)
        room = _AL._squad_min_max(g, tier or 1)[1] - size[tid]
        n = min(gk_reserve(gk[tid], tid in prev), max(0, room))
        if n > 0:
            need[tid] = (n, (nm, tier, cn, ct, g))
    return need


def aff_gk_fill(c, year):
    """산하팀 영입 직후 — GK 필요량(gk_reserve)만큼 GK를 만든다(받을 팀 최대 정원 안). 반환 생성 인원."""
    import ai_lifecycle as _AL
    from constants import COUNTRY_LEAGUE_OVR_OVERRIDE
    cur = _cur(c)
    plan = aff_gk_plan(cur, year)
    if not plan:
        return 0
    need = {t: v[0] for t, v in plan.items()}
    meta = {t: v[1] for t, v in plan.items()}
    _form, _owned, roster_by_team = _AL._squad_target_inputs(cur, with_roster=True)
    names = _AL._build_name_cache(cur)
    new_rows = []
    for tid in sorted(need):
        nm, tier, cn, ct, g = meta[tid]
        for _ in range(need[tid]):
            rr = _AL._gen_topup_rows(cur, tid, tier, cn, ct, nm, g, 1, roster_by_team, names, year,
                                     cn in COUNTRY_LEAGUE_OVR_OVERRIDE, foreign_ct0=999, src_tag="aff_gk_first",
                                     formation=_form.get(tid), held_positions=_owned.get(tid, []), force_cell="GK")
            for r in rr:
                if r[2] != "GK":
                    STATS["gk_fill|GK 아닌 행 버림"] += 1
                    continue
                new_rows.append(r)
                roster_by_team.setdefault(tid, []).append((-len(new_rows), "GK", r[18]))
    if new_rows:
        cur.executemany("""INSERT INTO ai_players
            (team_id,name,position,stamina,speed,jump,strength,shooting,passing,
             dribbling,tackling,heading,positioning,setpiece,
             mental,confidence,leadership,concentration,ovr,age,sub_role,nationality,
             true_nationality,contract_end_year,last_transfer_year,created_year,potential_ovr,
             salary,creation_source)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", new_rows)
    STATS["gk_fill|생성"] += len(new_rows)
    STATS["gk_fill|대상 팀"] += len(need)
    return len(new_rows)


def ladder_gk_extra(cur, aff_tids, year):
    """사다리가 산하팀에 비워 둘 정원 {산하팀: GK 선확보 수} — 이번 오프시즌 연령 정리 뒤에도 남을 GK(23세 이하)만 센다."""
    prev = __import__("ai_lifecycle")._gk_short_prev_teams(cur, year)
    keep = collections.Counter()
    for tid, pos, age in cur.execute("SELECT team_id, position, age FROM ai_players WHERE position='GK'").fetchall():
        if tid in aff_tids and (age or 0) <= int(getattr(_C, "YOUTH_MAX_AGE", 23)):
            keep[tid] += 1
    return {t: gk_reserve(keep[t], t in prev) for t in aff_tids}


# ── ① 자기 유스 조기 콜업 ──────────────────────────────────────────────────────────────────────────────
def _own_vt_map(cur):
    """자기 유스 승격 대상 유스팀 {가상 유스팀 id: 모구단 id} — 열린 가상 유스팀, 모구단이 리그 소속 성인팀(산하팀·유스팀 아님),
    군팀·내 팀 제외. (teams, vt_of) 반환. 기존 run_own_callup 조건 그대로."""
    from youth import virtual_youth as _VY
    import military_service as _MS
    from youth import youth_ladder as _YL
    teams = _YL._team_rows(cur)
    closed = _VY.sa_closed(cur)
    mil = set(_MS.get_military_team_ids(cur.connection if hasattr(cur, "connection") else cur))
    my = _YL._my_team(cur)
    vt_of = {}
    for tid, (nm, st, par, tier, cn, ct, has_l) in teams.items():
        if st == _VY.STATUS and par and tid not in closed:
            pv = teams.get(par)
            if pv and pv[6] and pv[1] not in ("AFFILIATE", _VY.STATUS) and par not in mil and par != my:
                vt_of[tid] = par
    return teams, vt_of


def run_own_callup(c, year):
    """반환 {"callup": n, 실패 사유: n}."""
    import ai_lifecycle as _AL
    from youth import virtual_youth as _VY
    import military_service as _MS
    from youth import youth_ladder as _YL
    cur = _cur(c)
    res = collections.Counter()
    if not _VY.standalone():
        return dict(res)
    teams, vt_of = _own_vt_map(cur)
    if not vt_of:
        return dict(res)
    youth = collections.defaultdict(list)
    for r in cur.execute(
            "SELECT id, team_id, position, nationality, ovr, potential_ovr, age, on_loan_from_team_id, "
            "COALESCE(last_transfer_year, 0), COALESCE(contract_end_year, 0), name FROM ai_players").fetchall():
        if r[1] in vt_of:
            youth[r[1]].append(tuple(r))
    gate = DGate(cur)
    season = _YL._season(cur)
    upd, logs = [], []
    # [2026-11-29 채택] 상한은 모구단 단위(그 구단 가상 유스팀이 여럿이어도 합산), 이 오프시즌 호출 안에서만 센다
    # — 프로세스에 남는 상태가 없어 저장 불러오기 뒤 같은 해를 다시 진행해도 결과가 같다.
    used = collections.Counter()
    for vt in sorted(vt_of):
        par = vt_of[vt]
        A = parent_anchor(cur, par)
        if A is None:
            continue
        cands = [p for p in youth.get(vt, []) if p[2] != "GK" and p[4] is not None and not p[7] and p[8] != year
                 and CALLUP_MIN_AGE <= (p[6] or 0) <= CALLUP_MAX_AGE]
        res["후보(나이·필드)"] += len(cands)
        cands = [p for p in cands if (p[5] or 0) >= A - CALLUP_GAP]
        res["재능 조건 통과"] += len(cands)
        cands.sort(key=lambda p: (-(p[5] or 0), -(p[4] or 0), p[0]))
        for p in cands:
            if used[par] >= CALLUP_MAX:
                res["모구단 연 상한"] += 1
                break
            pid, _t, pos, nat, ovr, pot, age, _loan, _lty, cend, name = p
            fit, why = gate.check(par, pos, nat, ovr)
            if fit is None:
                res[f"D 실패: {why}"] += 1
                continue
            rk, gap = fit
            nm, st, _pp, tier, cn, ct, _h = teams[par]
            t = _YL._Team(par, nm, tier, cn, ct, [])
            sal = _YL._salary(t, ovr, year)
            new_cend = max(cend or 0, year + 3)
            upd.append((par, sal, new_cend, year, pid))
            logs.append((season, year, pid, name or "", pos, age or 0, ovr, vt, par, 0, 0, 0.0, 0.0, TYPE_CALLUP, 0, "",
                         0, 0, 0, sal, new_cend))
            gate.add(par, pos, nat, ovr)
            used[par] += 1
            res["callup"] += 1
            _event((year, TYPE_CALLUP, pid, vt, par, ovr, pot, age, rk, round(gap, 2)))
    if upd:
        cur.executemany("UPDATE ai_players SET team_id=?, salary=?, contract_end_year=?, last_transfer_year=? WHERE id=?",
                        upd)
        _YL._insert_logs(cur, logs)
    for k, v in res.items():
        STATS[f"callup|{k}"] += v
    return dict(res)


# ── ④ 95+ 유스 외부 진출 run_exit95 [2026-12-01 실험 — 스위치 VY_EXIT95, 기본 OFF] ─────────────────────────────────
TYPE_EXIT = "유스 외부 진출"
EXIT_MIN_AGE = 18          # 대상 나이(오프시즌 나이 증가 뒤)
EXIT_WAIT_AGE = 17         # 대기 기록 시작 나이(자기 1군 조기 콜업 나이와 같음)
EXIT_MIN_POT = 95
EXIT_WORST_TIER = {"SS": 4, "S": 4, "A": 3, "B": 2}   # 최악 데뷔선 = 모구단 나라 등급의 유스 보유 마지막 부수(그 밖 등급 1부)
EXIT_WAIT_TABLE = "vy_exit_wait"


def _exit_own_system(teams, par, aff_of=None):
    """모구단과 그 산하팀(B·C, 두 단계까지) — 외부 진출 목적지에서 뺀다(자기 구단 승격은 B2·조기 콜업 몫).
    aff_of({모팀: [산하팀]})를 주면 전체 팀을 다시 훑지 않는다(결과 같음)."""
    if aff_of is None:
        aff_of = collections.defaultdict(list)
        for t, v in teams.items():
            if v[1] == "AFFILIATE":
                aff_of[v[2]].append(t)
    own = {par}
    for _ in range(2):
        own |= {a for t in list(own) for a in aff_of.get(t, ())}
    return own


def run_exit95(c, year):
    """오프시즌 B2 선발(1·2차 인원 보충)과 전 세계 외국인 정원 보정이 모두 끝난 뒤. 반환 {"이동": n, ...}.
    · 대상: 열린 유스팀의 18세+ 잠재 95+ 필드 유스(임대 중·이번 오프시즌 이동 제외) 중 대기 기록(vy_exit_wait)의 첫 해 ≤ 올해 − 1
      — 대기 기록은 이 함수가 해마다 끝에 "17세+ 잠재 95+ 필드로 아직 유스에 남은 선수"를 처음 본 해로 남긴다(기존 세이브 첫해는
      기록이 비어 있어 대상 0명). 유스를 떠난 선수의 기록은 지운다.
    · 목적지: 리그 소속 성인 팀(산하팀 포함) — 군팀·내 구단·사용자 운영 구단·내 예약 목적지·26명 고정 팀(강팀 오퍼 빈자리 보호)·
      자기 모구단 체계(모구단·그 산하팀) 제외, D 통과, 목적지 팀당 연 1명(그해 이 기록 종류의 이적 기록으로도 확인).
    · 고르기: 1순위 성장 상한 ≥ 지금 유스팀 상한 → 없으면 보완(상한 ≥ 최악 데뷔선). 각 단계에서 모구단 나라 팀 중 상한 최고,
      없으면 해외 중 상한 최고(같으면 팀 id 작은 쪽). 처리 순서: 잠재력 → OVR → id. 난수 없음.
    · 이동: 이적료 0, 연봉 = 받을 팀 공식(youth_ladder._salary), 계약 만료 = max(기존, 올해 + 3), last_transfer_year = 올해,
      기록 종류: 유스 외부 진출."""
    import ai_lifecycle as _AL
    from youth import virtual_youth as _VY
    from youth import youth_ladder as _YL
    from constants import get_country_league_grade
    from database import compute_ai_growth_cap
    cur = _cur(c)
    res = collections.Counter()
    if not _on("VY_EXIT95") or not _VY.standalone():
        return dict(res)
    cur.execute(f"CREATE TABLE IF NOT EXISTS {EXIT_WAIT_TABLE}(player_id INTEGER PRIMARY KEY, first_year INTEGER NOT NULL)")
    teams, vt_of = _own_vt_map(cur)
    if not vt_of:
        return dict(res)
    wait = dict(cur.execute(f"SELECT player_id, first_year FROM {EXIT_WAIT_TABLE}").fetchall())
    pool = []   # 17세+ 잠재 95+ 필드 유스(대기 기록 대상)
    for r in cur.execute(
            "SELECT id, team_id, position, nationality, ovr, potential_ovr, age, on_loan_from_team_id, "
            "COALESCE(last_transfer_year, 0), COALESCE(contract_end_year, 0), name FROM ai_players "
            "WHERE potential_ovr >= ? AND age >= ? AND position <> 'GK' ORDER BY id", (EXIT_MIN_POT, EXIT_WAIT_AGE)).fetchall():
        if r[1] in vt_of and r[4] is not None:
            pool.append(tuple(r))
    gc, capc = {}, {}

    def grade(cn):
        if cn not in gc:
            gc[cn] = get_country_league_grade(cn)
        return gc[cn]

    def cap(cn, ct, tier):
        k = (cn, ct, tier or 1)
        if k not in capc:
            capc[k] = compute_ai_growth_cap(grade(cn), tier or 1, cn, ct)
        return capc[k]

    cands = []
    for p in pool:
        pid, vt, pos, nat, ovr, pot, age, loan, lty, cend, name = p
        if (age or 0) < EXIT_MIN_AGE or loan or lty == year:
            continue
        res["후보(18세+·95+·필드)"] += 1
        fy = wait.get(pid)
        if fy is None or fy > year - 1:
            res["대기 1년 미만"] += 1
            continue
        cands.append(p)
    moved = set()
    if cands:
        import military_service as _MS
        mil = set(_MS.get_military_team_ids(cur.connection if hasattr(cur, "connection") else cur))
        me = _YL._my_team(cur)
        try:
            from squad import team_plan as _TP
            utm = set(_TP.user_control(cur.connection if hasattr(cur, "connection") else None))
        except Exception:
            utm = set()
        try:
            pend = set(_AL._pending_dest_team_ids(cur))
        except Exception:
            pend = set()
        dest, dcap = [], {}
        for tid in sorted(teams):
            nm, st, par, tier, cn, ct, has_l = teams[tid]
            if not has_l or st == _VY.STATUS or tid in mil or tid == me or tid in utm or tid in pend:
                continue
            if _AL._is_fixed26(grade(cn), tier or 1):
                continue
            dest.append(tid)
            dcap[tid] = cap(cn, ct, tier)
        used = {r[0] for r in cur.execute("SELECT to_team_id FROM ai_transfer_log WHERE year=? AND transfer_type=?",
                                          (year, TYPE_EXIT)).fetchall()}
        gate = DGate(cur)
        season = _YL._season(cur)
        upd, logs = [], []
        aff_of = collections.defaultdict(list)
        for t, v in teams.items():
            if v[1] == "AFFILIATE":
                aff_of[v[2]].append(t)
        cands.sort(key=lambda p: (-(p[5] or 0), -(p[4] or 0), p[0]))
        for p in cands:
            pid, vt, pos, nat, ovr, pot, age, _loan, _lty, cend, name = p
            par = vt_of[vt]
            _vn, _vs, _vp, vtier, vcn, vct, _vh = teams[vt]
            vcap = cap(vcn, vct, vtier)
            _pn, _ps, _pp, _ptier, pcn, pct, _ph = teams[par]
            floor = cap(pcn, pct, EXIT_WORST_TIER.get(grade(pcn), 1))
            own = _exit_own_system(teams, par, aff_of)
            # [성능] 1순위·보완 둘 다 상한 ≥ min(유스팀 상한, 최악 데뷔선)인 팀만 쓰므로 그 팀만 D 판정(결과 같음)
            need_lo = min(vcap, floor)
            okd = [t for t in dest if dcap[t] >= need_lo and t not in own and t not in used and gate.ok(t, pos, nat, ovr)]
            pick, lvl = None, None
            for lvl, need in (("1순위", vcap), ("보완", floor)):
                pl = [t for t in okd if dcap[t] >= need]
                if pl:
                    same = [t for t in pl if teams[t][4] == pcn]
                    pick = max(same or pl, key=lambda t: (dcap[t], -t))
                    break
            if pick is None:
                # 못 간 사유 계측은 예전과 같게 — 상한과 무관하게 D를 통과하는 팀이 있었는지 전체를 본다(드묾)
                anyd = any(t not in own and t not in used and gate.ok(t, pos, nat, ovr) for t in dest)
                res["못 감: 받을 팀 없음" if not anyd else "못 감: 상한·최악 데뷔선 미달"] += 1
                continue
            fit, _w = gate.check(pick, pos, nat, ovr)
            rk, gap = fit
            nm, st, _pp2, tier, cn, ct, _h = teams[pick]
            sal = _YL._salary(_YL._Team(pick, nm, tier, cn, ct, []), ovr, year)
            new_cend = max(cend or 0, year + 3)
            upd.append((pick, sal, new_cend, year, pid))
            logs.append((season, year, pid, name or "", pos, age or 0, ovr, vt, pick, 0, 0, 0.0, 0.0, TYPE_EXIT, 0, "",
                         0, 0, 0, sal, new_cend))
            gate.add(pick, pos, nat, ovr)
            used.add(pick)
            moved.add(pid)
            res["이동"] += 1
            res[f"이동({lvl})"] += 1
            res["이동(해외)"] += cn != pcn
            res["이동(산하팀)"] += st == "AFFILIATE"
            _event((year, TYPE_EXIT, pid, vt, pick, ovr, pot, age, rk, round(gap, 2)))
        if upd:
            cur.executemany("UPDATE ai_players SET team_id=?, salary=?, contract_end_year=?, last_transfer_year=? WHERE id=?",
                            upd)
            _YL._insert_logs(cur, logs)
    # 대기 기록 정리: 아직 유스에 남은 17세+ 잠재 95+ 필드만 남기고(처음 본 해 유지), 새로 본 선수는 올해로 추가
    keep = {p[0] for p in pool if p[0] not in moved}
    stale = [(pid,) for pid in wait if pid not in keep]
    new = [(pid, year) for pid in sorted(keep) if pid not in wait]
    if stale:
        cur.executemany(f"DELETE FROM {EXIT_WAIT_TABLE} WHERE player_id=?", stale)
    if new:
        cur.executemany(f"INSERT OR IGNORE INTO {EXIT_WAIT_TABLE}(player_id, first_year) VALUES(?, ?)", new)
    res["대기 기록 추가"] += len(new)
    res["대기 기록 삭제"] += len(stale)
    for k, v in res.items():
        STATS[f"exit95|{k}"] += v
    return dict(res)