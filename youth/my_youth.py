# -*- coding: utf-8 -*-
"""[2026-12-04 신설, 신민용 확정 ③] 내 선수 가상 유스(리그 밖 "모구단 U-15/U-18/U-21") 소속 흐름.

constants.MYV_* 참고. AI 유스(virtual_youth·youth_paths·youth_supply·youth_market)의 생성·정원·진로·정리·폐쇄는
건드리지 않는다 — 내 선수는 ai_players에 없고(21번째 자리), 소속은 my_player.vy_* 칸에만 있다.

상태(my_player)
  vy_team_id          소속 가상 유스팀(0 = 없음). current_team_id와 동시에 0이 아닌 일은 없다.
  vy_stage            "U-15" / "U-18" / "U-21"
  vy_since_year       지금 유스 구단 입단 연도
  vy_stage_since_year 지금 단계 시작 연도(조기 진급 최소 재적 판정)
  vy_tenure           지금 유스 구단 재적 기간(연령계수 반영 연수 합) — 보상금 계산. 구단이 바뀌면 0부터
  vy_aff_ok           산하팀 승격 심사 통과(산하팀 있는 구단) — 다음 오퍼 창에 "자기 구단 산하팀" 제안
  vy_wait_parent      유스 이동 대기: 직전 유스의 모구단(노출 유지용). 0 = 대기 아님
  vy_wait_year        대기 시작 연도(그다음 오퍼 창 1개 동안 유지, 그다음 연도 전환에 해제)
기록: my_youth_history(유스 구단별 한 줄 — 입단·이탈·사유·보상금, stage_log = 단계가 바뀐 시즌). 표시는 시즌마다 한 줄.

단계
  · 자연 진급: 16세 U-15→U-18, 19세 U-18→U-21(산하팀 없는 구단). 단계가 바뀌는 시점에만 방출 심사.
  · 19세, 산하팀 있는 구단: 가장 아래 산하팀 D 심사 — 통과하면 남아서 다음 창에 산하팀 계약 제안(기존 FJ2 유스 계약
    방식), 실패하면 계약 종료 → 이동 대기. 20세 이상이면 종료.
  · 조기 진급(한 단계, 1년 1회, 내부 승격): U-15→U-18 14~15세 / U-18→U-21 17~18세(산하팀 있는 구단은 산하팀 D 심사
    → 다음 창 제안). 조건 = 지금 단계 MYV_EARLY_MIN_SEASONS 이상 재적 + OVR ≥ 상위 단계 AI 중앙값 + 상위 단계
    같은 포지션 그룹 순위 ≤ 모구단 포메이션의 그 그룹 선발 인원.
  · 1군 콜업(18~21세, 그 구단 유스 최상위 단계 — 산하팀 없는 구단 U-21 / 산하팀 있는 구단 U-18 — [2026-12-06] MYV_CALLUP_ANY_STAGE면
    단계 무관·MYV_CALLUP_MIN_AGE(16)세부터): youth_paths.DGate(모구단
    상위 11명 평균 −5·그룹 순위·정원/그룹 상한/외국인) — 잠재력 조건 없음. 다음 창에 "자기 구단 프로 계약" 제안(이적료 0).
    유스 소속 중에는 모구단(1군·산하팀)이 일반 첫 입단 오퍼(FJ2) 후보에서 빠진다 — 자기 구단 이동은 이 제안으로만.
  · 22세: 유스 계약 종료 → 이동 대기.
  · 폐쇄(vy_grace closed): 소속 종료 → 이동 대기. 모구단 산하팀 D를 통과하면 대기 창에 산하팀 계약 제안.
유스 오퍼(프리시즌 1주차 — 유스 소속 중엔 자동 오퍼 창, 무소속·이동 대기면 팀 입단 창)
  관심 = min(1, MYV_T × 범위(국내 1.0 / 같은 대륙 0.3 / 다른 대륙 0.1, 해외는 16세 이상 + 보내는 구단 모구단 리그가 SS·S
  1~2부 또는 A 1부) × 노출(유스 소속·대기 중, 대상 모구단 수준 ≤ 내 유스 모구단 수준 + 1단계면 ×(1+e)) × 실력 배율
  (standout_mult — 그 유스팀 안 내 위치) ÷ N(그 나라에서 오퍼할 수 있는 유스팀 수)). [2026-12-05 변경 — 예전 MYV_K 고정]
  자격 = 내 OVR ≥ 대상 단계 같은 나이 AI OVR 하위 30%선(13~14세는 15세 선 − (15−나이)×그 구단 15→16세 평균 상승폭).
  연결 = O-2 그대로(에이전트 등급 국내/해외 연결률, C 이상 전문 대륙 ×1.5 상한 0.95, S는 최고 수준 구단 보장).
  단 15세 이하 국내 유스는 연결 단계 없음(MYV_DIRECT_CONTACT_MAX_AGE — 유스 스카우트 직접 접촉). [2026-12-05]
  유예·폐쇄 중 유스팀은 오퍼하지 않는다. 난수는 해시(_o1_u)만.
육성 보상금(외부 성인팀으로 갈 때만, 자동 지급·거절 없음·난수 없음)
  = 마지막 유스 구단 재적 기간(13~15세 시즌 ×0.5, 16~21세 ×1.0) × 영입 팀 1군 유효 연봉(>0) 하위 10% 값.
  유효 연봉이 없으면 0. 유스 간 이동·자기 구단 1군·자기 산하팀은 0.
"""
import collections

import constants as _C

STAGES = ("U-15", "U-18", "U-21")
# [2026-12-06] 소속 유스팀이 폐쇄(vy_grace closed)되어 끝난 기록의 이탈 사유. 예전 세이브의 "유스팀 폐쇄"도 같은 뜻(표시는 둘 다 "유스팀 해체").
EXIT_DISBAND = "유스팀 해체"
STATS = collections.Counter()      # 계측(동작과 무관)
_LAST_STATS = {}

_COLS = (("vy_team_id", "INTEGER DEFAULT 0"), ("vy_stage", "TEXT DEFAULT ''"),
         ("vy_since_year", "INTEGER DEFAULT 0"), ("vy_stage_since_year", "INTEGER DEFAULT 0"),
         ("vy_tenure", "REAL DEFAULT 0"), ("vy_aff_ok", "INTEGER DEFAULT 0"),
         ("vy_wait_parent", "INTEGER DEFAULT 0"), ("vy_wait_year", "INTEGER DEFAULT 0"),
         # [2026-12-06] 콜업 예약 — 이적시장 전(연도 전환 AI 오프시즌 직전)에 모구단이 콜업을 결정한 시즌과 구단(reserve_callup)
         ("vy_callup_team", "INTEGER DEFAULT 0"), ("vy_callup_year", "INTEGER DEFAULT 0"))


def on():
    return bool(getattr(_C, "MYV_ON", False))


# ── 스키마 ──────────────────────────────────────────────────────────────────────────────────────────────────────
def ensure_schema(conn):
    have = {r[1] for r in conn.execute("PRAGMA table_info(my_player)")}
    for col, decl in _COLS:
        if col not in have:
            conn.execute(f"ALTER TABLE my_player ADD COLUMN {col} {decl}")
    conn.execute("""CREATE TABLE IF NOT EXISTS my_youth_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT, team_id INTEGER, parent_id INTEGER, stage TEXT,
        start_year INTEGER, start_week INTEGER, start_age INTEGER,
        end_year INTEGER DEFAULT 0, end_week INTEGER DEFAULT 0, exit_type TEXT DEFAULT '',
        tenure REAL DEFAULT 0, comp_amount INTEGER DEFAULT 0, dest_team_id INTEGER DEFAULT 0, cur_stage TEXT DEFAULT '')""")
    _hcols = {r[1] for r in conn.execute("PRAGMA table_info(my_youth_history)")}
    if "cur_stage" not in _hcols:
        conn.execute("ALTER TABLE my_youth_history ADD COLUMN cur_stage TEXT DEFAULT ''")
    if "stage_log" not in _hcols:
        # [2026-12-04 신민용 요청: "유스 기록도 리그 기록처럼 1년 단위로"] 단계가 바뀐 시즌 기록 — "연도:단계:종류;" 이어 붙임
        # (종류 natural = 진급, early = 조기 진급). 이 칸이 생기기 전 기록은 표시할 때 나이로 추정한다.
        conn.execute("ALTER TABLE my_youth_history ADD COLUMN stage_log TEXT DEFAULT ''")


# ── 공통 조회 ─────────────────────────────────────────────────────────────────────────────────────────────────────
def member(p):
    return bool((p or {}).get("vy_team_id"))


def waiting(p, year=None):
    p = p or {}
    if not p.get("vy_wait_parent"):
        return False
    return True if year is None else (p.get("vy_wait_year") or 0) >= year - int(getattr(_C, "MYV_WAIT_WINDOWS", 1))


def stage_for_age(age, aff):
    if age <= _C.MYV_U15_MAX:
        return "U-15"
    if age <= _C.MYV_U18_MAX:
        return "U-18"
    if age < _C.MYV_END_AGE and not aff:
        return "U-21"
    return None


def _stage_ages(stage):
    return {"U-15": (0, _C.MYV_U15_MAX), "U-18": (_C.MYV_U15_MAX + 1, _C.MYV_U18_MAX),
            "U-21": (_C.MYV_U18_MAX + 1, _C.MYV_END_AGE - 1)}[stage]


def _next_stage(stage):
    i = STAGES.index(stage)
    return STAGES[i + 1] if i + 1 < len(STAGES) else None


def _level(country, cgrade, tier):
    """O-1 _o1_level과 같은 리그 수준 순번(SS·S=같은 등급 → 부수만큼 내림, 작을수록 높음)."""
    import game_engine as ge
    from constants import get_country_league_grade
    lg = get_country_league_grade(country, cgrade)
    g = ge._gate_grade_for_tier("S" if lg == "SS" else lg, tier or 1)
    order = ge._GATE_GRADE_ORDER
    return order.index(g) if g in order else len(order) - 1


def _scouts_abroad(country, cgrade, tier):
    """해외 유스 관심을 보낼 수 있는 구단 — 보내는 구단(모구단) 리그가 SS·S 1~2부 또는 A 1부."""
    from constants import get_country_league_grade
    lg = get_country_league_grade(country, cgrade)
    return (lg in ("SS", "S") and (tier or 9) <= 2) or (lg == "A" and (tier or 9) <= 1)


def youth_teams(cur):
    """{유스팀 id: dict} — 모든 가상 유스팀과 모구단 정보, 산하팀 유무, 유예·폐쇄 상태."""
    from youth import virtual_youth as _VY
    aff_par = {r[0] for r in cur.execute(
        "SELECT DISTINCT parent_team_id FROM teams WHERE classification_status='AFFILIATE' AND parent_team_id>0")}
    grace = {}
    try:   # 조회만 — vy_grace가 아직 없으면(유예·폐쇄가 한 번도 없었던 월드) 만들지 않고 빈 상태로 본다
        if cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vy_grace'").fetchone():
            grace = {int(a): (int(b), int(cl)) for a, b, cl in cur.execute("SELECT vt_id, since_year, closed FROM vy_grace")}
    except Exception:
        grace = {}
    out = {}
    for (vt, par, pname, form, tier, cname, cont, cgrade) in cur.execute(
            "SELECT v.id, v.parent_team_id, p.name, p.formation, l.tier, cn.name, cn.continent, cn.grade "
            "FROM teams v JOIN teams p ON p.id = v.parent_team_id JOIN leagues l ON l.id = p.league_id "
            "JOIN countries cn ON cn.id = l.country_id WHERE v.classification_status = ?", (_VY.STATUS,)):
        g = grace.get(vt)
        out[vt] = dict(vt=vt, parent=par, pname=pname, formation=form or "4-4-2", tier=tier, country=cname,
                       cont=cont, cgrade=cgrade, aff=par in aff_par,
                       closed=bool(g and g[1]), grace=bool(g and not g[1]))
    return out


def _pool(cur, vt):
    return [(int(a or 0), pos, int(o or 0)) for a, pos, o in cur.execute(
        "SELECT age, position, ovr FROM ai_players WHERE team_id=?", (vt,))]


def _pools(cur, vt_ids):
    """여러 유스팀의 선수(나이, 포지션, OVR) — 한 번에(500개씩). {팀 id: [...]}"""
    out = {}
    ids = sorted(set(vt_ids))
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        for tid, a, pos, o in cur.execute(
                f"SELECT team_id, age, position, ovr FROM ai_players WHERE team_id IN ({','.join('?' * len(part))})", part):
            out.setdefault(tid, []).append((int(a or 0), pos, int(o or 0)))
    return out


def _age_slope(pool, aff):
    """그 유스팀 안의 '나이 1살당 OVR 차이'(나이-OVR 단순회귀 기울기, MYV_SLOPE_RANGE로 제한). 나이가 한 가지뿐이거나
    기울기가 0 이하면 계산 불가 → 기존 기본값(MYV_U15_GAIN_FALLBACK). 국가·모구단 자료는 쓰지 않는다."""
    pts = [(a, o) for a, _p, o in pool if a > 0]
    lo, hi = _C.MYV_SLOPE_RANGE
    if len({a for a, _o in pts}) >= 2:
        mx = sum(a for a, _o in pts) / len(pts)
        my = sum(o for _a, o in pts) / len(pts)
        den = sum((a - mx) ** 2 for a, _o in pts)
        b = sum((a - mx) * (o - my) for a, o in pts) / den
        if b > 0:
            return min(hi, max(lo, b))
    return _C.MYV_U15_GAIN_FALLBACK[bool(aff)]


def standout_mult(pool, age, aff, ovr):
    """[2026-12-05 신설, 신민용 승인] 유스 관심 실력 배율 — 그 유스팀 선수 전원의 OVR을 그 팀 나이 기울기로 내 나이 기준으로
    환산한 분포에서 내 위치. 하위 30% 선 → 중앙 → 상위 25% → 최고치 초과 배율은 MYV_STANDOUT_ANCHORS(사이는 직선). 표본(환산에 쓴
    선수 수)이 MYV_STANDOUT_SMALL_N 미만이면 상한을 낮춘다(8명 미만 = 상위 25% 배율까지, 4명 미만 = 중앙 배율까지). 반환 (배율, 표본 수)."""
    g = _age_slope(pool, aff)
    v = sorted(o - (a - age) * g for a, _p, o in pool if a > 0)
    n = len(v)
    if n == 0:
        return 1.0, 0
    (q1, m1), (q2, m2), (q3, m3), m_top = _C.MYV_STANDOUT_ANCHORS
    a1, a2, a3, top = _p30(v, q1), _p30(v, q2), _p30(v, q3), v[-1]
    if ovr > top:
        m = m_top
    elif ovr >= a3:
        m = m3 + (m_top - m3) * ((ovr - a3) / (top - a3) if top > a3 else 1.0)
    elif ovr >= a2:
        m = m2 + (m3 - m2) * ((ovr - a2) / (a3 - a2) if a3 > a2 else 1.0)
    elif ovr >= a1:
        m = m1 + (m2 - m1) * ((ovr - a1) / (a2 - a1) if a2 > a1 else 1.0)
    else:
        m = m1
    for n_min, cap in _C.MYV_STANDOUT_SMALL_N:
        if n < n_min:
            m = min(m, cap)
    return m, n


def _potentials(cur, vt_ids):
    """여러 유스팀 AI 선수의 잠재력(potential_ovr > 0) — {팀 id: [...]}. 추정 재능 비교 기준."""
    out = {}
    ids = sorted(set(vt_ids))
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        for tid, pv in cur.execute(
                f"SELECT team_id, potential_ovr FROM ai_players WHERE team_id IN ({','.join('?' * len(part))})", part):
            if pv and pv > 0:
                out.setdefault(tid, []).append(int(pv))
    return out


def est_sd(age):
    """[2026-12-05 실험 — 추정 재능] 나이별 구단 평가 오차 표준편차(MYV_EST_SD: 13~15세 8, 16~18세 5, 19~21세 3)."""
    for a_max, sd in _C.MYV_EST_SD:
        if age <= a_max:
            return sd
    return _C.MYV_EST_SD[-1][1]


def est_talent(p, vt, year, age, ovr, salt=None, sd_mult=1.0):
    """[2026-12-05 실험 — 추정 재능] 유스팀 vt가 보는 내 재능 = 실제 재능 한계 + 오차(표준편차 est_sd). 오차는 전용 해시
    (월드 소금·선수·유스팀·연도)의 정규분포 값이라 같은 해에는 늘 같고 구단마다 다르며, 공용 random을 쓰지 않는다.
    현재 OVR 미만·105 초과는 자른다. sd_mult = 그 구단 스카우트 수준(등급 3·4 = MYV_SCOUT_SD_MULT, 오차가 작다).
    반환 (추정값, 자르기 전 오차 — sd_mult 적용 전)."""
    import math
    import game_engine as ge
    if salt is None:
        from database import get_world_salt
        salt = get_world_salt()
    cap = (p or {}).get("talent_cap") or ovr
    key = (salt, "myv_est", ge.rng_name(p), year, vt)   # [2026-12-21] 이름을 바꿔도 같은 열쇠(game_engine.rng_name)
    u1 = max(ge._o1_u(*key, 1), 1e-12)
    u2 = ge._o1_u(*key, 2)
    err = est_sd(age) * math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
    return min(105.0, max(float(ovr), cap + err * sd_mult)), err


def gen_mult(mo, mt):
    """[2026-12-06 확정, 신민용 승인] 유스 일반 경로 결합 배율 = min(상한, 1 + a × (실력 배율 − 1) + (재능 배율 − 1)).
    가중 평균과 달리 한쪽이 뛰어나면 다른 쪽이 평범해도 희석되지 않는다. a = MYV_GEN_OVR_A(0.40), 상한 = MYV_GEN_MULT_CAP(4)."""
    return min(_C.MYV_GEN_MULT_CAP, 1.0 + _C.MYV_GEN_OVR_A * (mo - 1.0) + (mt - 1.0))


def line_ramp(d):
    """[2026-12-06 확정, 신민용 승인] 자격선 경계계수 — d = 현재 OVR − 그 팀 자격선. clip((d + h) ÷ 2h, 0, 1), h = MYV_LINE_RAMP_H(2).
    자격선 −h 이하 0, 자격선 0.5, +h 이상 1 — 통과 팀 하나가 늘거나 줄 때 관심이 계단처럼 뛰지 않게."""
    h = _C.MYV_LINE_RAMP_H
    if h <= 0:
        return 1.0 if d >= 0 else 0.0
    return min(1.0, max(0.0, (d + h) / (2.0 * h)))


def gap_mult(gap):
    """[2026-12-05 재능 실험 2차] 일반 경로 재능 배율 — 추정 재능 − 그 유스팀 AI 잠재력 중앙값(MYV_GAP_ANCHORS, 사이는 직선)."""
    pts = _C.MYV_GAP_ANCHORS
    if gap <= pts[0][0]:
        return pts[0][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if gap <= x1:
            return y0 + (y1 - y0) * (gap - x0) / (x1 - x0)
    return pts[-1][1]


def route_ovr_delta(age):
    """재능 경로 현재 OVR 하한 폭(그 팀 자격선 − 이 값) — MYV_TALENT_ROUTE_OVR_DELTA."""
    for a_max, d in _C.MYV_TALENT_ROUTE_OVR_DELTA:
        if age <= a_max:
            return d
    return _C.MYV_TALENT_ROUTE_OVR_DELTA[-1][1]


def club_classes(cur, teams):
    """[2026-12-05 재능 실험 2차] 재능 경로 구단 등급 {유스팀 id: 0~4} — 모구단 리그 등급(SS·S 동급)·부수·명문 등급·리그 안 위치
    (1군 상위 11명 평균 OVR 3등분: 0 상위·1 중위·2 하위, 산하팀·가상 유스 제외). 0 = 재능 경로 없음.
    4 = S급 1부 최상위 명문(명문 3) / 3 = S급 1부 상·중위권 또는 명문 1~2 / 2 = A급 1부 상위권·명문, S급 1부 하위권, S급 2부
    / 1 = B급 1부 상위권, A급 1부 나머지."""
    from constants import get_country_league_grade
    from data.prestige_clubs import prestige_level
    pre = {}
    for t in teams:
        lg = get_country_league_grade(t["country"], t["cgrade"])
        if lg in ("SS", "S", "A", "B") and (t["tier"] or 9) <= 2:
            pre[t["vt"]] = (lg, t["tier"], t)
    if not pre:
        return {}
    pars = sorted({t["parent"] for _lg, _ti, t in pre.values()})
    lid = {}
    for i in range(0, len(pars), 500):
        part = pars[i:i + 500]
        lid.update(dict(cur.execute(f"SELECT id, league_id FROM teams WHERE id IN ({','.join('?' * len(part))})", part)))
    lids = sorted({v for v in lid.values() if v is not None})
    members = collections.defaultdict(list)
    for i in range(0, len(lids), 500):
        part = lids[i:i + 500]
        for tid, l in cur.execute(
                f"SELECT id, league_id FROM teams WHERE league_id IN ({','.join('?' * len(part))}) "
                f"AND COALESCE(classification_status,'') NOT IN ('AFFILIATE','VIRTUAL_YOUTH')", part):
            members[l].append(tid)
    allt = sorted({x for v in members.values() for x in v} | set(pars))
    avg = {}
    for i in range(0, len(allt), 500):
        part = allt[i:i + 500]
        avg.update(dict(cur.execute(
            f"SELECT team_id, AVG(ovr) FROM (SELECT team_id, ovr, ROW_NUMBER() OVER (PARTITION BY team_id ORDER BY ovr DESC) rn "
            f"FROM ai_players WHERE team_id IN ({','.join('?' * len(part))})) WHERE rn <= 11 GROUP BY team_id", part)))
    out = {}
    for vt, (lg, tier, t) in pre.items():
        ids = members.get(lid.get(t["parent"]), []) or [t["parent"]]
        mine = avg.get(t["parent"]) or 0
        rank = sum(1 for x in ids if (avg.get(x) or 0) > mine)
        th = 0 if rank < len(ids) / 3 else (1 if rank < 2 * len(ids) / 3 else 2)
        pr = prestige_level(t["country"], t["pname"])
        S = lg in ("SS", "S")
        c = 0
        if S and tier == 1 and pr == 3:
            c = 4
        elif S and tier == 1 and (th in (0, 1) or pr in (1, 2)):
            c = 3
        elif (lg == "A" and tier == 1 and (th == 0 or pr > 0)) or (S and tier == 1 and th == 2) or (S and tier == 2):
            c = 2
        elif (lg == "B" and tier == 1 and th == 0) or (lg == "A" and tier == 1):
            c = 1
        if c:
            out[vt] = c
    return out


def _p30(vals, pct=None):
    if not vals:
        return None
    pct = _C.MYV_ELIG_PCT if pct is None else pct
    v = sorted(vals)
    x = pct * (len(v) - 1)
    lo = int(x)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (x - lo)


def _median(vals):
    return _p30(vals, 0.5)


def same_age_line(pool, age, aff):
    """같은 나이 AI OVR 하위 30%선. 13~14세는 15세 선 − (15 − 나이) × 그 구단 15→16세 평균 상승폭. 판단 불가면 None."""
    if age >= 15:
        return _p30([o for a, _p, o in pool if a == age])
    b15 = [o for a, _p, o in pool if a == 15]
    base = _p30(b15)
    if base is None:
        return None
    b16 = [o for a, _p, o in pool if a == 16]
    gain = (sum(b16) / len(b16) - sum(b15) / len(b15)) if b16 else 0.0
    if gain <= 0:
        gain = _C.MYV_U15_GAIN_FALLBACK[bool(aff)]
    return base - (15 - age) * gain


def _group(pos):
    import ai_lifecycle as _AL
    return _AL._POS_GROUP.get(pos, "FW")


def group_starters(formation, grp):
    nums = [int(x) for x in str(formation or "").split("-") if x.isdigit()]
    if len(nums) < 2:
        nums = [4, 4, 2]
    return {"GK": 1, "DF": nums[0], "MF": sum(nums[1:-1]), "FW": nums[-1]}.get(grp, 2)


def _stage_pool(pool, stage):
    lo, hi = _stage_ages(stage)
    return [x for x in pool if lo <= x[0] <= hi]


def _group_rank(spool, grp, ovr):
    grp_o = [o for _a, pos, o in spool if _group(pos) == grp]
    return 1 + sum(1 for o in grp_o if o > ovr), len(grp_o) + 1


def _cur():
    from database import get_conn
    conn = get_conn()
    ensure_schema(conn)
    return conn


def _hist_open(conn, vt, par, stage, year, week, age):
    # stage = 입단 당시 단계(그대로 보존), cur_stage = 지금 단계(진급하면 바뀐다)
    conn.execute("INSERT INTO my_youth_history(team_id, parent_id, stage, cur_stage, start_year, start_week, start_age) "
                 "VALUES (?,?,?,?,?,?,?)", (vt, par, stage, stage, year, week, age))


def _hist_close(conn, vt, year, week, exit_type, tenure, comp=0, dest=0):
    r = conn.execute("SELECT id FROM my_youth_history WHERE team_id=? AND end_year=0 ORDER BY id DESC LIMIT 1",
                     (vt,)).fetchone()
    if r:
        conn.execute("UPDATE my_youth_history SET end_year=?, end_week=?, exit_type=?, tenure=?, comp_amount=?, "
                     "dest_team_id=? WHERE id=?", (year, week, exit_type, tenure, comp, dest, r[0]))


def _hist_stage(conn, vt, stage, since_year=None, kind=""):
    """지금 단계를 바꾸고, 그 단계가 시작되는 시즌(since_year)·종류(natural/early)를 stage_log에 남긴다."""
    if since_year:
        conn.execute("UPDATE my_youth_history SET cur_stage=?, stage_log=COALESCE(stage_log, '') || ? "
                     "WHERE team_id=? AND end_year=0", (stage, f"{int(since_year)}:{stage}:{kind};", vt))
    else:
        conn.execute("UPDATE my_youth_history SET cur_stage=? WHERE team_id=? AND end_year=0", (stage, vt))


# ── 노출 효과 ─────────────────────────────────────────────────────────────────────────────────────────────────────
def exposure_level(p, cur=None):
    """유스 소속(또는 이동 대기) 중이면 그 유스 모구단의 리그 수준 순번, 아니면 None."""
    if not on():
        return None
    p = p or {}
    par = 0
    if p.get("vy_team_id"):
        own = cur or _cur()
        try:
            r = own.execute("SELECT parent_team_id FROM teams WHERE id=?", (p["vy_team_id"],)).fetchone()
            par = r[0] if r else 0
        finally:
            if cur is None:
                own.close()
    elif waiting(p, p.get("current_year")):
        par = p.get("vy_wait_parent") or 0
    if not par:
        return None
    own = cur or _cur()
    try:
        r = own.execute("SELECT l.tier, cn.name, cn.grade FROM teams t JOIN leagues l ON l.id=t.league_id "
                        "JOIN countries cn ON cn.id=l.country_id WHERE t.id=?", (par,)).fetchone()
    finally:
        if cur is None:
            own.close()
    return _level(r[1], r[2], r[0]) if r else None


def exposure_mult(xlevel, target_level, e=None):
    """노출 배율 — 대상 구단 수준이 내 유스 모구단 수준보다 한 단계 아래 이상이면 ×(1+e).
    e 기본값 = MYV_EXPOSURE_E(성인 오퍼 FJ2 쪽). [2026-12-05] 유스 오퍼는 따로 MYV_EXPOSURE_E_YOUTH를 넘긴다(입단창·오퍼창 분리)."""
    if xlevel is None or target_level is None:
        return 1.0
    e = _C.MYV_EXPOSURE_E if e is None else e
    return 1.0 + e if target_level <= xlevel + 1 else 1.0


# ── 유스 오퍼 ─────────────────────────────────────────────────────────────────────────────────────────────────────
def youth_offer_age_ok(p):
    p = p or {}
    if not on() or p.get("current_team_id"):
        return False
    age = p.get("age") or 0
    return _C.MYV_MIN_AGE <= age < _C.MYV_END_AGE


def generate_youth_offers(p=None, adult=None):
    """유스 오퍼 + 자기 구단 제안(콜업·산하팀). 전역 random 미사용(해시만). 반환: 오퍼 dict 목록(표시 상한 적용)."""
    try:                                  # [2026-12-20] 프로 은퇴 뒤에는 유스 제안이 없다
        import game_engine as _ge_r
        if _ge_r.is_pro_retired(p):
            return []
    except Exception:
        pass
    import random
    st = random.getstate()
    try:
        return _gen(p, adult)
    finally:
        random.setstate(st)


def _gen(p=None, adult=None):
    import game_engine as ge
    from constants import O2_CONN, O2_SPECIALTY_GRADES, O2_SPECIALTY_MULT, O2_CONN_CAP, O2_BEST_GUARANTEE_GRADES
    from constants import AGENT_NONE, MILITARY_STATUS_SERVING
    from database import get_world_salt
    p = p or ge.get_player()
    stt = dict(eligible_player=False, interest_sum=0.0, interested=0, fail_closed=0, fail_stage=0, fail_line=0,
               fail_elig=0, feasible=0, connected=0, own=[], shown=0, pre_cap=0, ids=[], pi_by_vt={})
    _LAST_STATS.clear()
    _LAST_STATS.update(stt)
    if not p or not youth_offer_age_ok(p) or (p.get("military_status") or "") == MILITARY_STATUS_SERVING:
        return []
    if not ge._apply_reference_is_rookie():
        return []        # 프로 경력 선수는 유스 오퍼 대상 아님(기존 프로 경로)
    stt["eligible_player"] = True
    conn = _cur()
    try:
        cur = conn.cursor()
        age = p.get("age") or 0
        ovr = p.get("ovr") or 0
        nats = {p.get(k) for k in ("nationality", "nationality2", "nationality3", "nationality4") if p.get(k)}
        my_cont = ge.get_country_continent(p.get("nationality", ""))
        vts = youth_teams(cur)
        xlv = exposure_level(p, cur)
        st_g = ge.get_state() or {}
        wkey = ge.offer_window_key(st_g.get("current_year"), st_g.get("current_week")) \
            or f"{st_g.get('current_year')}:{st_g.get('current_week')}"
        dkey = (get_world_salt(), wkey, "myv", ge.rng_name(p), p.get("current_year") or 0)   # [2026-12-21] 이름 변경과 무관
        own_vt = p.get("vy_team_id") or 0
        feas = []
        # [2026-12-05 변경, 신민용 승인 — 유스 관심 정규화·실력 배율] 관심 P = min(1, T × 범위 × 노출 × 실력 배율 ÷ N).
        #   N = 그 나라에서 나에게 오퍼할 수 있는 유스팀 수(범위 통과·유예/폐쇄 아님·내 나이 단계 있음·내 유스팀 제외) —
        #   나라마다 유스팀 수(감비아 16 ~ 스페인 118)가 달라도 기대 관심 수가 T 근처가 되게(FJ2 "목표 ÷ 적격 그룹 수"와 같은 방식).
        #   실력 배율 = 그 유스팀 안에서 내 위치(standout_mult). 자격선(하위 30%) 판정은 예전 그대로.
        #   유예·폐쇄·단계 없음 팀은 관심 추첨 전에 뺀다(예전에도 오퍼는 못 했다). 관심·연결 난수 키는 예전과 같다.
        # [2026-12-05 재능 실험 2차, 신민용 승인] 경로 둘:
        #   ① 일반 경로 — 범위(국내 / 16세+ 해외 스카우트 구단)·연결 규칙은 합격본 그대로.
        #      [2026-12-06 확정] 배율 = gen_mult(현재 OVR 배율 standout_mult, 재능 배율 gap_mult) — 초과분 합·상한 4.
        #      자격선은 경계 폭(line_ramp): 자격선 −2 → 관심 0, 자격선 → 50%, +2 이상 → 100%.
        #   ② 재능 경로 — 구단 등급(club_classes)별 문턱(84/90/95/100)을 추정 재능이 넘고 현재 OVR ≥ 그 팀 자격선 − 폭이면
        #      관심 = K × min(최대, (추정 − 문턱) ÷ 단위) ÷ 그 등급 유스팀 수. 나라·나이 범위 제한 없음(13~15세 해외는 이 경로만),
        #      에이전트 연결 단계 없음.
        #   구단마다 추정 재능은 하나(두 경로 공통, 등급 3·4는 스카우트 오차 MYV_SCOUT_SD_MULT). 구단당 오퍼는 최대 1개.
        allc = []
        for vt in sorted(vts):
            t = vts[vt]
            if vt == own_vt:
                continue
            if t["closed"] or t["grace"]:
                stt["fail_closed"] += 1
                continue
            stage = stage_for_age(age, t["aff"])
            if stage is None:
                stt["fail_stage"] += 1
                continue
            dom = t["country"] in nats
            if dom:
                scope = _C.MYV_SCOPE["domestic"]
            elif age > _C.MYV_DOMESTIC_ONLY_MAX_AGE and _scouts_abroad(t["country"], t["cgrade"], t["tier"]):
                scope = _C.MYV_SCOPE["same_continent" if t["cont"] == my_cont else "other"]
            else:
                scope = None
            allc.append((t, dom, scope, stage))
        n_by_country = collections.Counter(t["country"] for t, _d, sc, _s in allc if sc is not None)
        cls = club_classes(cur, [t for t, *_r in allc])
        n_by_cls = collections.Counter(cls.values())
        use = [x for x in allc if x[2] is not None or cls.get(x[0]["vt"])]
        pools = _pools(cur, [t["vt"] for t, *_r in use])
        pots = _potentials(cur, [t["vt"] for t, *_r in use])
        from database import get_world_salt as _gws
        _salt = _gws()
        _yr = p.get("current_year") or 0
        _delta = route_ovr_delta(age)
        talent_hits = set()
        for t, dom, scope, stage in use:
            vt = t["vt"]
            pool = pools.get(vt, [])
            line = same_age_line(pool, age, t["aff"])
            c = cls.get(vt, 0)
            est = None
            ramp = line_ramp(ovr - line) if line is not None else 0.0
            if line is not None and ((scope is not None and ramp > 0) or (c and ovr >= line - _delta)):
                est, _err = est_talent(p, vt, _yr, age, ovr, _salt, _C.MYV_SCOUT_SD_MULT.get(c, 1.0))
            lv = _level(t["country"], t["cgrade"], t["tier"])
            # ② 재능 경로
            if c and est is not None and ovr >= line - _delta and est >= _C.MYV_TALENT_ROUTE_THR[c]:
                w = min(_C.MYV_TALENT_ROUTE_WMAX, (est - _C.MYV_TALENT_ROUTE_THR[c]) / _C.MYV_TALENT_ROUTE_STEP)
                pt = min(1.0, _C.MYV_TALENT_ROUTE_K * w / n_by_cls[c])
                stt["talent_sum"] = stt.get("talent_sum", 0.0) + pt
                if ge._o1_u(*dkey, "tal", vt) < pt:
                    talent_hits.add(vt)
                    stt["talent_hits"] = stt.get("talent_hits", 0) + 1
            # ① 일반 경로
            if scope is None:
                if vt in talent_hits:
                    feas.append((t, dom, stage, lv))
                continue
            if line is None or ramp <= 0:
                # 자격선 없음 / 자격선 − 경계 폭 이하 — 일반 경로 관심 없음(재능 경로 오퍼는 그대로)
                stt["fail_line" if line is None else "fail_elig"] += 1
                stt["pi_by_vt"][vt] = 0.0
                if vt in talent_hits:
                    feas.append((t, dom, stage, lv))
                continue
            pv = pots.get(vt) or []
            mt = gap_mult(est - _median(sorted(pv))) if pv else 1.0
            mo, _n = standout_mult(pool, age, t["aff"], ovr)
            pi = min(1.0, _C.MYV_T * scope * exposure_mult(xlv, lv, _C.MYV_EXPOSURE_E_YOUTH) * gen_mult(mo, mt)
                     / n_by_country[t["country"]]) * ramp
            stt["interest_sum"] += pi
            stt["pi_by_vt"][vt] = pi
            if ge._o1_u(*dkey, "int", vt) >= pi:
                if vt in talent_hits:
                    feas.append((t, dom, stage, lv))
                continue
            stt["interested"] += 1
            stt["feasible"] += 1
            feas.append((t, dom, stage, lv))
        # 연결(O-2)
        ag = p.get("agent_grade", AGENT_NONE)
        ag = ag if ag in O2_CONN else AGENT_NONE
        r_dom, r_for = O2_CONN[ag]
        ag_cont = (p.get("agent_continent") or "") if ag in O2_SPECIALTY_GRADES else ""
        best = None
        if ag in O2_BEST_GUARANTEE_GRADES and feas:
            avg = {}
            for t, *_r in feas:
                r = cur.execute("SELECT AVG(ovr) FROM ai_players WHERE team_id=?", (t["parent"],)).fetchone()
                avg[t["vt"]] = r[0] or 0.0
            best = min(feas, key=lambda x: (x[3], -avg[x[0]["vt"]], x[0]["vt"]))[0]["vt"]
        offers = []
        for t, dom, stage, lv in feas:
            if t["vt"] in talent_hits:
                rate = 1.0   # [2026-12-05] 재능 경로 = 구단 스카우트가 직접 발견 — 에이전트 연결 단계 없음
            elif dom and age <= _C.MYV_DIRECT_CONTACT_MAX_AGE:
                rate = 1.0   # [2026-12-05] 15세 이하 국내 유스는 구단 유스 스카우트가 직접 접촉 — 에이전트 연결 단계 없음
            elif dom:
                rate = r_dom
            elif ag_cont and t["cont"] == ag_cont:
                rate = min(O2_CONN_CAP, r_for * O2_SPECIALTY_MULT)
            else:
                rate = r_for
            if rate < 1.0 and t["vt"] != best and ge._o1_u(*dkey, "conn", t["vt"]) >= rate:
                continue
            stt["connected"] += 1
            o = None
            # [2026-12-05] 산하팀 있는 구단: 가장 아래 산하팀(C 등) 입단 자격(D 기준)이면 그 산하팀 유스 계약으로, 아니면 U-15/U-18.
            #   16세 미만은 기존 규칙(재능이 뛰어난 선수의 자국 구단 산하팀만)대로.
            if t["aff"] and (age >= _C.MY_ADULT_JOIN_MIN_AGE or (dom and ge.my_is_early_youth_talent(p))):
                a = _lowest_affiliate(cur, t["parent"])
                if a and d_check(cur, a, p)[0]:
                    o = _aff_offer(p, cur, a, t, dom, lv)
            offers.append(o or _youth_offer_dict(t, stage, dom, lv))
        if adult:
            # [2026-12-05] 성인 오퍼 구역에 같은 구단(모구단 1군·산하팀) 오퍼가 있으면 유스 구역에서 뺀다 — 구단당 1개.
            adult_par = _club_parents(cur, adult)
            offers = [o for o in offers if o.get("youth_parent_id") not in adult_par]
        offers.sort(key=lambda o: (o["_myv_level"], -o["parent_avg"], o["team_id"]))
        stt["pre_cap"] = len(offers)
        offers = offers[:int(_C.MYV_DISPLAY_CAP)]
        own = _own_proposals(p, cur, vts)
        stt["own"] = [o["contract_kind"] for o in own]
        stt["shown"] = len(offers)
        stt["ids"] = [o["team_id"] for o in offers]
        _LAST_STATS.update(stt)
        return own + offers
    finally:
        conn.close()


def auto_window_due(p, week):
    """[2026-12-04 신민용 확정 — 유스 흐름 A] 유스 소속 선수의 자동 오퍼 창을 띄울 주인가 — 가상 유스 소속(프로 소속 없음)이고
    프리시즌 오퍼 구간(1주차). 이동 대기·무소속은 해당 없음(그때는 팀 입단 버튼으로)."""
    import game_engine as ge
    p = p or {}
    return bool(on() and member(p) and not p.get("current_team_id") and ge.preseason_offer_open(week))


def auto_window_offers(p=None, external=True):
    """유스 소속 선수의 자동 오퍼 창 목록 — ① 자기 구단 제안(1군 콜업·산하팀 승격) ② 성인 구단 오퍼(FJ2 + 유스 노출)
    ③ 다른 유스팀 오퍼, 이 순서. external=False(오퍼 ON/OFF가 꺼짐)면 ①만 — 자기 구단 제안은 설정과 무관하게 뜬다.
    생성 함수들은 공용 random을 쓰지 않는다(상태 저장·복원·해시)."""
    import game_engine as ge
    if not external:
        return [o for o in generate_youth_offers(p) if o.get("_zone") == "vy_own"]
    adult = list(ge.generate_offers(force=True))
    yo = generate_youth_offers(p, adult=adult)   # 유스 생성은 공용 random을 저장·복원 — 성인 오퍼를 먼저 만들어도 결과 같음
    own = [o for o in yo if o.get("_zone") == "vy_own"]
    other = [o for o in yo if o.get("_zone") == "vyouth"]
    return own + adult + other


def _youth_offer_dict(t, stage, dom, lv):
    from database import get_conn
    conn = get_conn()
    try:
        r = conn.execute("SELECT AVG(ovr) FROM ai_players WHERE team_id=?", (t["parent"],)).fetchone()
        flag = conn.execute("SELECT flag FROM countries WHERE name=?", (t["country"],)).fetchone()
        lname = conn.execute("SELECT l.name FROM teams p JOIN leagues l ON l.id=p.league_id WHERE p.id=?",
                             (t["parent"],)).fetchone()
    finally:
        conn.close()
    return dict(team_id=t["vt"], team_name=f"{t['pname']} {stage}", league_id=0,
                league_name=(lname[0] if lname else ""), tier=t["tier"], country=t["country"],
                flag=(flag[0] if flag else ""), grade="", salary=0, transfer_fee=0, role="유스",
                contract_kind="vyouth", vy_stage=stage, youth_parent_id=t["parent"], youth_parent_name=t["pname"],
                _zone="vyouth", join_prob=1.0, team_avg_ovr=None, parent_avg=float(r[0] or 0.0),
                _myv_level=lv, no_negotiation=True, contract_years=0, domestic=dom)


def _club_parents(cur, offers):
    """오퍼 목록의 구단(모구단 id) 집합 — 산하팀이면 모구단, 유스 계약이면 youth_parent_id, 그 밖은 팀 자신."""
    out = set()
    ids = []
    for o in offers or []:
        if o.get("youth_parent_id"):
            out.add(o["youth_parent_id"])
        if o.get("team_id"):
            ids.append(o["team_id"])
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        for tid, par, cl in cur.execute(f"SELECT id, parent_team_id, classification_status FROM teams "
                                        f"WHERE id IN ({','.join('?' * len(part))})", part):
            out.add(par if (cl == "AFFILIATE" and par) else tid)
    return out


def _aff_offer(p, cur, aff_id, t, dom, lv):
    """[2026-12-05] 다른 구단의 가장 아래 산하팀 유스 계약 오퍼(유스 구역) — 자기 구단 산하팀 제안(_own_proposals)과 같은 계약 방식."""
    import game_engine as ge
    from constants import get_league_grade
    r = cur.execute("SELECT t.id, t.name, l.id AS lid, l.name AS lname, l.tier, cn.name AS country, cn.flag, cn.grade "
                    "FROM teams t JOIN leagues l ON l.id=t.league_id JOIN countries cn ON cn.id=l.country_id "
                    "WHERE t.id=?", (aff_id,)).fetchone()
    if r is None:
        return None
    rd = dict(zip(("id", "name", "lid", "lname", "tier", "country", "flag", "grade"), tuple(r)))
    wg = get_league_grade(rd["country"], rd["grade"])
    sal = ge._calc_offer_salary(p, wg, rd["tier"], p.get("ovr") or 0, rd["country"], rd["name"],
                                year=p.get("current_year"), team_id=aff_id, talent_tier=p.get("talent_tier"),
                                rand_range=(1.0, 1.0))
    o = ge._build_offer(rd, wg, rd["tier"], sal, role=getattr(_C, "FJ2_FIXED_ROLE", "유망주"))
    pa = cur.execute("SELECT AVG(ovr) FROM ai_players WHERE team_id=?", (t["parent"],)).fetchone()
    o.update(transfer_fee=0, _zone="vyouth", contract_kind="youth", youth_parent_id=t["parent"],
             youth_parent_name=t["pname"], _myv_level=lv, parent_avg=float(pa[0] or 0.0), domestic=dom,
             myv_kind="aff_external")
    return o


def _lowest_affiliate(cur, parent):
    r = cur.execute("SELECT t.id FROM teams t JOIN leagues l ON l.id=t.league_id WHERE t.parent_team_id=? "
                    "AND t.classification_status='AFFILIATE' ORDER BY l.tier DESC, t.id LIMIT 1", (parent,)).fetchone()
    return r[0] if r else None


def d_check(cur, team_id, p):
    """youth_paths D 기준(정원·포지션 그룹 상한·외국인·상위 11명 평균 −5·그룹 순위). 반환 (통과, 사유)."""
    from youth import youth_paths as _YP
    fit, why = _YP.DGate(cur).check(team_id, p.get("position") or "ST", p.get("nationality") or "",
                                    p.get("ovr") or 0)
    return fit is not None, why


def _own_proposals(p, cur, vts):
    """자기 구단 제안: 산하팀 계약(vy_aff_ok 또는 폐쇄 대기 중 모구단 산하팀 D 통과) / 1군 콜업(18~21세, 그 구단 유스 최상위 단계, D)."""
    import game_engine as ge
    from constants import get_league_grade
    out = []
    age = p.get("age") or 0
    rows = {}

    def _row(tid):
        if tid not in rows:
            rows[tid] = cur.execute(
                "SELECT t.id, t.name, l.id AS lid, l.name AS lname, l.tier, cn.name AS country, cn.flag, cn.grade "
                "FROM teams t JOIN leagues l ON l.id=t.league_id JOIN countries cn ON cn.id=l.country_id "
                "WHERE t.id=?", (tid,)).fetchone()
        return rows[tid]

    def _mk(tid, kind, parent_name=None, parent_id=None):
        r = _row(tid)
        if r is None:
            return None
        cols = ("id", "name", "lid", "lname", "tier", "country", "flag", "grade")
        rd = dict(zip(cols, tuple(r)))
        wg = get_league_grade(rd["country"], rd["grade"])
        if kind == "vy_aff":
            role = getattr(_C, "FJ2_FIXED_ROLE", "유망주")
        else:
            role = ge.my_offer_role(tid, p)
            if role not in _C.OFFER_ALLOWED_ROLES:
                return None
        sal = ge._calc_offer_salary(p, wg, rd["tier"], p.get("ovr") or 0, rd["country"], rd["name"],
                                    year=p.get("current_year"), team_id=tid, talent_tier=p.get("talent_tier"),
                                    rand_range=(1.0, 1.0))
        o = ge._build_offer(rd, wg, rd["tier"], sal, role=role)
        o["transfer_fee"] = 0
        o["_zone"] = "vy_own"
        o["contract_kind"] = "youth" if kind == "vy_aff" else "senior"
        o["myv_kind"] = kind
        if kind == "vy_aff":
            o["youth_parent_id"] = parent_id
            o["youth_parent_name"] = parent_name
        return o

    vt = p.get("vy_team_id") or 0
    if vt and vt in vts:
        t = vts[vt]
        # [2026-12-06] 이적시장 전에 모구단이 콜업을 결정해 자리를 비워 둔 시즌이면(reserve_callup) 실력 판정 D를 다시 하지 않는다
        # — 1주차엔 시장이 끝나 영입 선수로 주전 평균·포지션 순위가 바뀌었을 수 있지만, 구단 결정은 이미 내려졌다.
        _reserved = (bool(p.get("vy_callup_team")) and p.get("vy_callup_team") == t["parent"]
                     and (p.get("vy_callup_year") or 0) == (p.get("current_year") or 0))
        if t["aff"] and p.get("vy_aff_ok"):
            a = _lowest_affiliate(cur, t["parent"])
            if a and d_check(cur, a, p)[0]:
                o = _mk(a, "vy_aff", t["pname"], t["parent"])
                if o:
                    out.append(o)
        # [2026-12-04 신민용 확정 — 유스 흐름 B] 1군 콜업 제안: 18~21세, 그 구단 유스의 가장 위 단계에 있을 때, 모구단 1군 D 통과.
        #   산하팀 없는 구단 = U-21 단계(예전과 같음), 산하팀 있는 구단 = U-18 단계(그 구단은 U-21이 없고 산하팀이 그 역할).
        #   산하팀 승격 제안(위)과 함께 올 수 있다 — 자동 승격 아님, 선수가 고른다.
        # [2026-12-06 신민용 리포트: "케레타로 U-18인데 모구단이 강등당했는데도 콜업이 안 온다 — 오퍼에선 다른 1부 구단 얘기까지
        #   나오는데"] 산하팀 없는 구단은 U-21만 콜업 대상이라 U-18은 실력과 무관하게 콜업이 없었다(다른 구단 1군 유망주 오퍼는
        #   16세부터 오는데 자기 구단만 막힘). MYV_CALLUP_ANY_STAGE면 단계와 무관하게 MYV_CALLUP_MIN_AGE세부터 — 실력 판정(D)은 그대로.
        _top = "U-18" if t["aff"] else "U-21"
        _cu_min = int(getattr(_C, "MYV_CALLUP_MIN_AGE", 18))
        _stage_ok = bool(p.get("vy_stage")) if getattr(_C, "MYV_CALLUP_ANY_STAGE", False) else p.get("vy_stage") == _top
        if _stage_ok and _cu_min <= age < _C.MYV_END_AGE:
            if _reserved or d_check(cur, t["parent"], p)[0]:
                o = _mk(t["parent"], "vy_callup")
                if o:
                    out.append(o)
    elif waiting(p, p.get("current_year")) and age <= getattr(_C, "FJ2_YOUTH_MAX_AGE", 19):
        par = p.get("vy_wait_parent")
        a = _lowest_affiliate(cur, par)
        if a and d_check(cur, a, p)[0]:
            pn = cur.execute("SELECT name FROM teams WHERE id=?", (par,)).fetchone()
            o = _mk(a, "vy_aff", pn[0] if pn else "", par)
            if o:
                out.append(o)
    return out


# ── 입단·이탈 ─────────────────────────────────────────────────────────────────────────────────────────────────────
def join_youth(offer):
    """유스 오퍼 수락 — 소속을 바꾼다(이적료·연봉 0). 이전 유스는 '유스 이적'으로 닫는다(보상금 없음)."""
    import game_engine as ge
    p = ge.get_player()
    if not p or p.get("current_team_id") or offer.get("contract_kind") != "vyouth":
        return False
    st = ge.get_state() or {}
    year, week = st.get("current_year") or p.get("current_year"), st.get("current_week") or 1
    vt = offer["team_id"]
    conn = _cur()
    try:
        old = p.get("vy_team_id") or 0
        if old:
            _hist_close(conn, old, year, week, "유스 이적", p.get("vy_tenure") or 0.0, 0, vt)
        _hist_open(conn, vt, offer.get("youth_parent_id"), offer.get("vy_stage"), year, week, p.get("age") or 0)
        conn.commit()
    finally:
        conn.close()
    ge.update_player(vy_team_id=vt, vy_stage=offer.get("vy_stage"), vy_since_year=year, vy_stage_since_year=year,
                     vy_tenure=0.0, vy_aff_ok=0, vy_wait_parent=0, vy_wait_year=0, salary=0,
                     vy_callup_team=0, vy_callup_year=0)
    ge.add_log(f"🧒 {offer.get('team_name')} 입단 — 유스 계약(무급).  {year}년 ({p.get('age')}세)", "event",
               year, week)
    STATS["join"] += 1
    return True


def compensation(conn, buyer_team_id, tenure):
    """육성 보상금 = 재적 기간(연령계수 반영) × 영입 팀 1군 유효 연봉(>0) 하위 10% 값. 유효 값이 없으면 0."""
    if not tenure or tenure <= 0:
        return 0, None
    sal = sorted(int(s) for (s,) in conn.execute(
        "SELECT salary FROM ai_players WHERE team_id=? AND salary IS NOT NULL AND salary>0", (buyer_team_id,)))
    if not sal:
        return 0, None
    k = max(0, int(_C.MYV_COMP_PCT * len(sal) + 0.999999) - 1)   # 하위 10% 값(가장 가까운 순위)
    unit = sal[min(k, len(sal) - 1)]
    if unit <= 0:
        return 0, None
    return int(round(tenure * unit)), unit


def _own_system(conn, parent, team_id):
    if not parent:
        return False
    if team_id == parent:
        return True
    r = conn.execute("SELECT parent_team_id, classification_status FROM teams WHERE id=?", (team_id,)).fetchone()
    return bool(r and r[1] == "AFFILIATE" and r[0] == parent)


def on_leave_for_team(p, team_id, year, week, reason="성인팀 입단"):
    """성인팀(리그 팀·산하팀·군팀) 입단 직전 — 유스 소속·대기를 정리하고 외부 구단이면 보상금을 기록한다.
    반환: (보상금, 연간 단위) 또는 None(유스와 무관)."""
    if not on() or not p:
        return None
    vt = p.get("vy_team_id") or 0
    if not vt and not p.get("vy_wait_parent"):
        return None
    import game_engine as ge
    conn = _cur()
    comp = unit = 0
    try:
        if vt:
            r = conn.execute("SELECT parent_team_id FROM teams WHERE id=?", (vt,)).fetchone()
            par = r[0] if r else 0
            own = _own_system(conn, par, team_id)
            if not own:
                comp, unit = compensation(conn, team_id, p.get("vy_tenure") or 0.0)
            _hist_close(conn, vt, year, week, "자기 구단 승격" if own else reason, p.get("vy_tenure") or 0.0,
                        comp or 0, team_id)
            conn.commit()
    finally:
        conn.close()
    ge.update_player(vy_team_id=0, vy_stage="", vy_since_year=0, vy_stage_since_year=0, vy_tenure=0.0,
                     vy_aff_ok=0, vy_wait_parent=0, vy_wait_year=0, vy_callup_team=0, vy_callup_year=0)
    if vt and comp:
        _fm = ge.fmt_money
        ge.add_log(f"💶 육성 보상금 {_fm(comp)} — 유스 구단에 자동 지급(재적 {p.get('vy_tenure') or 0:.1f}년 기준)",
                   "event", year, week)
        STATS["comp_paid"] += 1
    return (comp or 0, unit)


# ── 연도 전환(나이 먹기 뒤) ─────────────────────────────────────────────────────────────────────────────────────
def _age_coef(age):
    for a, k in getattr(_C, "MYV_COMP_AGE_COEF", ()):
        if age <= a:
            return k
    return 1.0


def year_end(p, year):
    """시즌 말(나이 먹기 뒤, AI 오프시즌 정리·유스팀 폐쇄 뒤) 내 선수 유스 처리. 반환: 사건 목록(계측용)."""
    import game_engine as ge
    ev = []
    if not on() or not p:
        return ev
    # 이동 대기 만료(대기 창 1개가 지남)
    if p.get("vy_wait_parent") and not waiting(p, year + 1):
        ge.update_player(vy_wait_parent=0, vy_wait_year=0)
        ev.append("wait_expired")
        p = ge.get_player() or p
    vt = p.get("vy_team_id") or 0
    if not vt:
        return ev
    if p.get("current_team_id"):     # 방어: 프로 소속과 동시에 있을 수 없다
        on_leave_for_team(p, p["current_team_id"], year, 52, "프로 소속")
        ev.append("guard_pro")
        return ev
    age = p.get("age") or 0          # 다음 시즌 나이
    conn = _cur()
    try:
        cur = conn.cursor()
        vts = youth_teams(cur)
        t = vts.get(vt)
        tenure = (p.get("vy_tenure") or 0.0) + _age_coef(age - 1)
        upd = dict(vy_tenure=tenure)

        def _end(exit_type):
            _hist_close(conn, vt, year, 52, exit_type, tenure)
            conn.commit()
            par = t["parent"] if t else 0
            ge.update_player(vy_team_id=0, vy_stage="", vy_since_year=0, vy_stage_since_year=0, vy_tenure=0.0,
                             vy_aff_ok=0, vy_wait_parent=par, vy_wait_year=year, vy_callup_team=0, vy_callup_year=0)
            if exit_type == EXIT_DISBAND:
                # [2026-12-06 신민용 요청: "방출당한 것처럼 새해 1주차에 팀이 사라져 있고, 표시는 유스팀 해체"]
                _nm = f"{t['pname']} {p.get('vy_stage') or ''}".strip() if t else "소속 유스팀"
                ge.add_log(f"🏚 {_nm} 유스팀 해체 — 소속이 사라졌습니다(방출과 같음). 유스 이동 대기.  "
                           f"{year}년 ({age}세)", "event", year, 52)
            else:
                ge.add_log(f"📋 유스 계약 종료({exit_type}) — 유스 이동 대기.  {year}년 ({age}세)", "event", year, 52)
            STATS[f"end|{exit_type}"] += 1
            ev.append(f"end:{exit_type}")

        if t is None or t["closed"]:
            _end(EXIT_DISBAND)
            return ev
        if age >= _C.MYV_END_AGE:
            _end("나이 만료")
            return ev
        stage = p.get("vy_stage") or stage_for_age(age - 1, t["aff"]) or "U-18"
        pool = _pool(cur, vt)
        ovr = p.get("ovr") or 0
        grp = _group(p.get("position") or "ST")
        natural = stage_for_age(age, t["aff"])
        # 산하팀 있는 구단 19세 이상: 산하팀 승격 심사(19세만), 20세 이상 종료
        if t["aff"] and natural is None:
            if age == _C.MYV_U18_MAX + 1 and not p.get("vy_aff_ok"):
                a = _lowest_affiliate(cur, t["parent"])
                ok = bool(a) and d_check(cur, a, p)[0]
                if ok:
                    upd["vy_aff_ok"] = 1
                    ev.append("aff_review_pass")
                    STATS["aff_review_pass"] += 1
                else:
                    _end("산하팀 승격 심사 탈락")
                    return ev
            elif age > _C.MYV_U18_MAX + 1:
                _end("나이 만료")
                return ev
        elif natural is not None and STAGES.index(natural) > STAGES.index(stage):
            # 자연 진급 — 단계가 바뀌는 시점의 방출 심사
            spool = _stage_pool(pool, natural)
            rk, n = _group_rank(spool, grp, ovr)
            line = same_age_line(pool, age, t["aff"])
            if rk > n / 2.0 and line is not None and ovr < line:
                _end("방출")
                return ev
            upd.update(vy_stage=natural, vy_stage_since_year=year + 1)
            _hist_stage(conn, vt, natural, year + 1, "natural")
            ev.append(f"promote:{natural}")
            STATS[f"promote|{natural}"] += 1
        else:
            # 조기 진급(한 단계)
            seasons = (year + 1) - (p.get("vy_stage_since_year") or year + 1)
            if seasons >= _C.MYV_EARLY_MIN_SEASONS:
                if stage == "U-15" and 14 <= age <= 15:
                    if early_ok(pool, "U-18", t["formation"], grp, ovr):
                        upd.update(vy_stage="U-18", vy_stage_since_year=year + 1)
                        _hist_stage(conn, vt, "U-18", year + 1, "early")
                        ev.append("early:U-18")
                        STATS["early|U-18"] += 1
                elif stage == "U-18" and 17 <= age <= 18:
                    if t["aff"]:
                        a = _lowest_affiliate(cur, t["parent"])
                        if a and d_check(cur, a, p)[0] and not p.get("vy_aff_ok"):
                            upd["vy_aff_ok"] = 1
                            ev.append("early:aff")
                            STATS["early|aff"] += 1
                    elif early_ok(pool, "U-21", t["formation"], grp, ovr):
                        upd.update(vy_stage="U-21", vy_stage_since_year=year + 1)
                        _hist_stage(conn, vt, "U-21", year + 1, "early")
                        ev.append("early:U-21")
                        STATS["early|U-21"] += 1
        conn.commit()
    finally:
        conn.close()
    ge.update_player(**upd)
    return ev


# ── [2026-12-06 신설, 신민용 확정: "26명 고정 리그도 자리를 하나 비우고 올라올 수 있게 — 이적시장 시작 때 내보낼 선수를
#    정하고 콜업, 1주차에 콜업하는 시스템이 문제"] 콜업 예약(constants.MYV_CALLUP_RESERVE) ──────────────────────────────
# 연도 전환(나이 먹기 뒤, AI 오프시즌 = 이적시장·정원 정리 직전)에 모구단이 콜업 여부를 결정한다. 1주차엔 AI 시장이 끝나
# 26명 고정 팀이 꽉 차 있어 실력과 무관하게 "정원"으로 영구 탈락했다.
#   · 판정 = 1주차 콜업과 같은 D(주전 11명 평균 −5·포지션 그룹 순위·그룹 상한·외국인)에서 정원과 내 포지션 그룹 상한만
#     "한 명 내보낼 수 있음"으로 본다(26명 고정 팀은 그룹도 꽉 차 있어 정원만 풀면 "포지션 그룹 상한"으로 또 막혔다).
#   · 통과하면 예약(vy_callup_team·vy_callup_year = 다음 시즌) → AI 오프시즌이 내 예약 입단 자리와 같은 장치로 모구단 정원을
#     하나 비워 둔다(ai_lifecycle._pending_dest_team_ids — 넘치면 기존 정원 정리 규칙). 1주차 오퍼 창에 콜업 제안(D 재판정 없음).
#   · 고르지 않으면 4주차에 예약을 지우고, 26명 고정 팀이면 기존 4주차 빈자리 마감 보충이 그 자리를 채운다.
def reserve_callup(p, year):
    """연도 전환 AI 오프시즌 직전 호출(p = 나이 먹은 뒤). 반환 예약한 모구단 id 또는 0. 난수 없음."""
    import game_engine as ge
    from constants import MILITARY_STATUS_SERVING
    if not p or not on() or not getattr(_C, "MYV_CALLUP_RESERVE", False):
        return 0
    res = 0
    vt = p.get("vy_team_id") or 0
    age = int(p.get("age") or 0)
    if (vt and not p.get("current_team_id") and (p.get("military_status") or "") != MILITARY_STATUS_SERVING
            and getattr(_C, "MYV_CALLUP_ANY_STAGE", False)
            and int(getattr(_C, "MYV_CALLUP_MIN_AGE", 18)) <= age < _C.MYV_END_AGE):
        conn = _cur()
        try:
            cur = conn.cursor()
            t = youth_teams(cur).get(vt)
            if t is not None and not t["closed"]:
                from youth import youth_paths as _YP
                g = _YP.DGate(cur)
                s = g.state(t["parent"])
                if s is not None:
                    if s.n >= s.smax:
                        s.n = s.smax - 1          # 이적시장에서 자리 하나를 비울 수 있다
                    # 포지션 그룹이 상한이면 그 그룹 최저 OVR 선수를 내보낼 수 있다(실제 정리는 ai_lifecycle._rebalance_squad_sizes가
                    # 이 구단에서 내 포지션 그룹 최저 OVR 선수를 먼저 고른다)
                    import ai_lifecycle as _AL
                    _gk = _AL._POS_GROUP.get(p.get("position") or "ST", "FW")
                    _gl = s.grp.get(_gk, [])
                    if _gl and len(_gl) >= _C.YOUTH_POS_GROUP_CAP.get(_gk, 99):
                        _gl.pop()                 # 내림차순 목록 — 맨 끝이 최저 OVR
                    if g.check(t["parent"], p.get("position") or "ST", p.get("nationality") or "", p.get("ovr") or 0)[0] is not None:
                        res = t["parent"]
                        if res:
                            ge.add_log(f"📣 {t['pname']} 1군 콜업 결정 — 이적시장에서 1군 자리를 하나 비워 둡니다. "
                                       f"프리시즌 1주차 오퍼 창에서 수락할 수 있습니다.  {year}년", "event", year, 52)
                            STATS["callup_reserve"] += 1
        finally:
            conn.close()
    ge.update_player(vy_callup_team=res, vy_callup_year=(year + 1) if res else 0)
    return res


def clear_callup_reserve():
    """4주차(프리시즌 오퍼 창이 끝난 뒤) — 쓰지 않은 콜업 예약을 지운다. 빈자리는 4주차 빈자리 마감 보충이 채운다."""
    import game_engine as ge
    p = ge.get_player() or {}
    if p.get("vy_callup_team"):
        ge.update_player(vy_callup_team=0, vy_callup_year=0)
        STATS["callup_reserve_unused"] += 1


def early_ok(pool, upper, formation, grp, ovr):
    """조기 진급 경쟁력·기용 여건: OVR ≥ 상위 단계 AI 중앙값, 상위 단계 같은 그룹 순위 ≤ 그 그룹 선발 인원."""
    up = _stage_pool(pool, upper)
    med = _median([o for _a, _p, o in up])
    if med is None or ovr < med:
        return False
    rk, _n = _group_rank(up, grp, ovr)
    return rk <= group_starters(formation, grp)


def display_name(p):
    """화면 표시용 "모구단 U-18" — 소속이 없으면 None."""
    vt = (p or {}).get("vy_team_id") or 0
    if not vt:
        return None
    from database import get_conn
    conn = get_conn()
    try:
        r = conn.execute("SELECT p.name FROM teams t JOIN teams p ON p.id=t.parent_team_id WHERE t.id=?",
                         (vt,)).fetchone()
    finally:
        conn.close()
    return f"{r[0]} {p.get('vy_stage') or ''}".strip() if r else None


# ── 오퍼 창 생성 난수(화면 OfferWindow·검증 봇·테스트 공용) ─────────────────────────────────────────────────────
YOUTH_ZONES = ("vyouth", "vy_own")


def youth_section(offer):
    return (offer or {}).get("_zone") in YOUTH_ZONES


# [2026-12-04] 오퍼 창 카드 난수(협상 횟수·제시 계약 기간)는 offer_rng 모듈로 옮겼다 — 성인·유스 카드 모두
# 카드 전용 random.Random(시드)을 쓰고 게임 공용 random은 쓰지 않는다(예전 _isolated·rolls_attempts·rolls_years 제거).


# ── 커리어 표시(커리어 창·세계 기록실·은퇴 화면 공용, 조회 전용) ─────────────────────────────────────────────────
# my_youth_history를 읽기만 한다. career_entries에는 넣지 않는다(프로 경력이 아니므로 FJ2·O-1 판정과 무관하게 둔다).
_EXIT_LABEL = {"유스 이적": "유스 이적", "성인팀 입단": "프로 입단", "프로 소속": "프로 입단", "자기 구단 승격": "자기 구단 승격",
               "나이 만료": "유스 계약 종료(나이)", "유스팀 폐쇄": "유스팀 해체", "유스팀 해체": "유스팀 해체",
               "방출": "유스 방출",
               "산하팀 승격 심사 탈락": "산하팀 승격 심사 탈락", "입대": "입대"}
_NATURAL_MIN_AGE = {"U-18": _C.MYV_U15_MAX + 1, "U-21": _C.MYV_U18_MAX + 1}


def _stage_timeline(stg, cstg, sy, last_season, birth, log, cur_since=None):
    """[(시작 시즌, 단계, 종류)] — 입단 단계부터 시간순. 종류: "" = 입단 단계, "natural" = 진급, "early" = 조기 진급.
    stage_log가 있으면 그대로 쓰고, 없으면(이 칸 이전 기록) 자연 진급 나이로 추정한다 — 지금 소속 줄의 마지막 단계는
    my_player.vy_stage_since_year(cur_since)를 쓴다."""
    tl = [(sy, stg, "")]
    if log:
        for part in log.split(";"):
            bits = part.split(":")
            if len(bits) >= 2 and bits[0].strip().isdigit():
                tl.append((int(bits[0]), bits[1], bits[2] if len(bits) > 2 else ""))
        tl.sort(key=lambda x: x[0])
        return tl
    if stg == cstg or stg not in STAGES or cstg not in STAGES:
        return tl
    path = list(STAGES[STAGES.index(stg) + 1:STAGES.index(cstg) + 1])
    prev = sy
    for k, s_ in enumerate(path):
        nat = _NATURAL_MIN_AGE.get(s_)
        if k == len(path) - 1 and cur_since:
            y = cur_since
        elif birth and nat:
            y = birth + nat
        else:
            y = last_season
        # 단계마다 최소 한 시즌, 입단 다음 시즌부터, 마지막 단계는 마지막 시즌 안에 보이도록
        y = max(prev + 1, min(y, last_season - (len(path) - 1 - k)))
        kind = "early" if (birth and nat and (y - birth) < nat) else "natural"
        tl.append((y, s_, kind))
        prev = y
    return tl


def career_youth_rows(conn=None, p=None):
    """유스 경력 줄 목록(시간순) — [2026-12-04 신민용 요청: "리그 기록처럼 1년 단위로"] 시즌마다 한 줄.
    예) 2001-01-01 ~ 2001-12-31 14세 OO FC U-15 / 2002-01-01 ~ 2002-12-31 15세 OO FC U-18 · 조기 진급.
    입단 시즌 줄에 입단(유스 이적) 표시, 단계가 바뀐 시즌 줄에 진급·조기 진급 표시, 마지막 시즌 줄에 이탈 사유·보상금.
    이동 대기 중이면 마지막에 대기 줄 하나. 각 줄: start_year/start_week/end_year(진행 중 0)/end_week, team_label,
    stage_label, country, kind(이적 칸 문구), exit_type, exit_year(원래 이탈 연도), dest_team_id, comp, is_current, is_wait."""
    import game_engine as ge
    own = conn is None
    if own:
        from database import get_conn
        conn = get_conn()
    try:
        p = p or ge.get_player() or {}
        try:
            have = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='my_youth_history'").fetchone()
        except Exception:
            have = None
        if not have:
            return []
        cols = {r[1] for r in conn.execute("PRAGMA table_info(my_youth_history)")}
        cur_col = "h.cur_stage" if "cur_stage" in cols else "h.stage"
        log_col = "h.stage_log" if "stage_log" in cols else "''"
        rows = conn.execute(
            f"SELECT h.team_id, h.parent_id, h.stage, {cur_col}, h.start_year, h.start_week, h.start_age, h.end_year, "
            f"h.end_week, h.exit_type, h.tenure, h.comp_amount, h.dest_team_id, pt.name, cn.flag, cn.name, dt.name, {log_col} "
            "FROM my_youth_history h LEFT JOIN teams pt ON pt.id = h.parent_id "
            "LEFT JOIN leagues l ON l.id = pt.league_id LEFT JOIN countries cn ON cn.id = l.country_id "
            "LEFT JOIN teams dt ON dt.id = h.dest_team_id ORDER BY h.start_year, h.start_week, h.id").fetchall()
        st = ge.get_state() or {}
        cur_year = st.get("current_year") or p.get("current_year") or 0
        out = []
        prev_exit = None
        for (vt, par, stg, cstg, sy, sw, sage, ey, ew, ext, ten, comp, dest, pname, flag, cname, dname, slog) in rows:
            stg = stg or ""
            cstg = cstg or stg
            birth = (sy - sage) if (sy and sage) else (p.get("birth_year") or None)
            last_season = (ey if (ey and (ew or 0) > 1) else (ey - 1 if ey else cur_year))
            last_season = max(last_season or sy, sy)
            cur_since = (p.get("vy_stage_since_year") or None) if (not ey and p.get("vy_team_id") == vt) else None
            tl = _stage_timeline(stg, cstg, sy, last_season, birth, slog or "", cur_since)
            country = f"{flag} {cname}" if cname else ""
            kind_in = "유스 이적" if prev_exit == "유스 이적" else "유스 입단"
            if ey:
                lab = _EXIT_LABEL.get(ext or "", ext or "종료")
                if ext in ("성인팀 입단", "프로 소속", "자기 구단 승격", "유스 이적") and dname:
                    lab += f"({dname})"
            for yr in range(sy, last_season + 1):
                cur_t = [t_ for t_ in tl if t_[0] <= yr] or [tl[0]]
                stage_y = cur_t[-1][1]
                parts = []
                if yr == sy:
                    parts.append(kind_in)
                for (ty, ts, tk) in tl[1:]:
                    if ty == yr:
                        parts.append("조기 진급" if tk == "early" else "진급")
                is_last = yr == last_season
                if is_last and ey:
                    parts.append(f"→ {lab}")
                elif is_last:
                    parts.append("현재 소속")
                if is_last and not ey:
                    e_year, e_week = 0, 0
                elif is_last and ey == yr and (ew or 0) > 1:
                    e_year, e_week = yr, ew
                else:
                    e_year, e_week = yr, 52
                out.append(dict(start_year=yr, start_week=(sw or 1) if yr == sy else 1, end_year=e_year, end_week=e_week,
                                team_id=vt, parent_id=par, team_label=f"{pname or '?'} {stage_y}".strip(),
                                stage=stage_y, cur_stage=stage_y, stage_label=stage_y, country=country,
                                kind=" · ".join(parts).replace(" · →", " →"),
                                exit_type=(ext or "") if (is_last and ey) else "",
                                exit_year=(ey or 0) if is_last else 0,
                                dest_team_id=(dest or 0) if is_last else 0, comp=int(comp or 0) if is_last else 0,
                                tenure=float(ten or 0.0) if is_last else 0.0,
                                is_current=bool(is_last and not ey), is_wait=False, birth_year=birth))
            prev_exit = ext
        if p.get("vy_wait_parent") and not p.get("vy_team_id") and not p.get("current_team_id"):
            wy = (p.get("vy_wait_year") or cur_year) + 1
            out.append(dict(start_year=wy, start_week=1, end_year=0, end_week=0, team_id=0,
                            parent_id=p.get("vy_wait_parent"), team_label="유스 이동 대기", stage="", cur_stage="",
                            stage_label="", country="", kind="유스 이동 대기 · 프리시즌 1주차 팀 입단 창",
                            exit_type="", exit_year=0, dest_team_id=0, comp=0, tenure=0.0, is_current=True, is_wait=True,
                            birth_year=p.get("birth_year")))
        return out
    finally:
        if own:
            conn.close()


def youth_rows_in_year(rows, year):
    """연도 필터 — 그 해에 걸친 유스 줄만(진행 중이면 지금까지)."""
    if year is None:
        return list(rows)
    out = []
    for y in rows:
        if y.get("is_wait"):
            ey = 9999
        elif y["end_year"]:
            ey = y["end_year"] if (y["end_week"] or 0) > 1 else y["end_year"] - 1   # 프리시즌 1주차에 떠났으면 그 해는 제외
        else:
            ey = 9999
        if y["start_year"] <= year <= max(ey, y["start_year"]):
            out.append(y)
    return out


def youth_years(y, cur_year):
    """세계 기록실 연도 줄용 — 이 유스 줄이 실제로 걸친 시즌들(프리시즌 1주차에 떠났으면 그 해는 제외)."""
    if y.get("is_wait"):
        return []
    last = (y["end_year"] if (y["end_year"] and (y["end_week"] or 0) > 1)
            else (y["end_year"] - 1 if y["end_year"] else cur_year))
    return list(range(y["start_year"], last + 1))


def merge_order(pro_rows, youth_rows):
    """프로 줄 순서는 그대로 두고 유스 줄을 시작 시점 기준으로 끼워 넣는다. 반환 [("pro", i) / ("youth", k)]."""
    out = [("pro", i) for i in range(len(pro_rows))]
    for k, y in enumerate(youth_rows):
        key = (y["start_year"] or 0, y["start_week"] or 1)
        pos = len(out)
        if not y.get("is_wait"):
            for j, (kind, i) in enumerate(out):
                if kind == "pro":
                    e = pro_rows[i]
                    if (e.get("start_year") or 0, e.get("start_week") or 1) > key:
                        pos = j
                        break
        out.insert(pos, ("youth", k))
    return out


def comp_note(pro_entry, youth_rows):
    """프로 줄(career_entries)에 붙일 육성 보상금 문구 — 그 팀으로 떠난 유스 줄의 보상금(있을 때만). 표시 전용."""
    import game_engine as ge
    for y in youth_rows:
        if (y.get("comp") and y.get("dest_team_id") and y["dest_team_id"] == pro_entry.get("team_id")
                and (y.get("exit_year") or y["end_year"]) == pro_entry.get("start_year")):
            return f"육성 보상금 {ge.fmt_money(y['comp'])}"
    return ""


def youth_row_values(y, cols, position, cur_year):
    """커리어 표(팀 이력) 한 줄 값 — 출전·기록 칸은 모두 "—"."""
    from constants import week_to_iso_date_str, week_to_iso_date_str_end
    sy, sw, ey, ew = y["start_year"], y["start_week"] or 1, y["end_year"], y["end_week"] or 0
    start_str = week_to_iso_date_str(sy, sw) if sy else ""
    if not ey:
        period = f"{start_str} ~ 현재"
    else:
        period = f"{start_str} ~ {week_to_iso_date_str_end(ey, 52 if ew >= 50 else max(1, ew))}"
    b = y.get("birth_year")
    if b and sy:
        a0, a1 = sy - b, (ey or cur_year) - b
        age = f"{a0}세" if a0 == a1 else f"{a0}~{a1}세"
    else:
        age = "—"
    val = {"기간": period, "나이": age, "포지션": position or "—", "국가": y.get("country") or "—",
           "리그": "유스 (리그 없음)" if not y.get("is_wait") else "—", "팀명": y["team_label"],
           "연봉": "무급" if not y.get("is_wait") else "—", "계약": "유스 계약" if not y.get("is_wait") else "—",
           "이적": y["kind"] or "—"}
    return [val.get(cn, "—") for cn in cols]