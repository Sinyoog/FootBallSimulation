"""[2026-11-28 신설, 신민용+GPT 확정 — V2 성인 진로 시장, 검증용 스위치 constants.VY_SA_CAREER_MKT(기본 OFF)]
기본 게임(V2 유스팀, VY_STANDALONE)에서 24세 정리 직전, 잠재력 85+ 유스에게 실력에 맞는 성인 구단을 찾아 준다.

배경(① 조사): 기본 게임에서 유스가 성인 무대로 가는 길은 신인 자리 대체(youth_supply) 하나뿐이고(이적시장·스카우팅·
시즌 중 이적에서 유스는 빠져 있음), 24세가 되면 잠재력·OVR과 무관하게 정리된다. 정리되는 잠재 85+ 중 받아 줄 수준의
구단이 없는 선수는 0명이었다 — 수요 부족이 아니라 통로 부족.

[2026-11-28 재설계, 신민용 확정 — ① 재조사·③ 기준 확정] 처음 구현(인원 보충 앞)은 26명 고정 팀의 빈자리 — 곧 인원 보충
신인이 들어갈 자리 — 를 먼저 차지해 22세 이하 유스 데뷔를 직접 줄였다(④ 본 실행 B1 불합격). 이제 순서를 고정한다:
  ① 은퇴 대체·산하팀 처리 → ② 24세 정리(잠재 85+ 필드만 보류 — virtual_youth.cleanup, 나머지는 기존대로 정리)
  → ③ 1차 인원 보충(보류 선수는 신인 대체 후보에서 제외 — youth_supply._Pool) → ④ 이 진로 시장(남은 빈자리만)
  → ⑤ 못 찾은 보류 선수 즉시 정리(virtual_youth.hold_purge) → ⑥ 국대 브레이크아웃 이후 오프시즌 처리.
시점: ai_lifecycle.run_ai_offseason의 1차 _rebalance_squad_sizes 바로 뒤.
대상: 24세 정리가 보류한 선수(가상 유스팀 소속, 나이 > virtual_youth.MAX_AGE, 잠재력 85+, GK 제외). 폐쇄된 유스팀은 제외.
      순서: 잠재력 높은 순 → OVR 높은 순 → id 작은 순(난수 없음).
구단 탐색(선수 한 명씩): ① 모구단 1군 → ② 국내(유스 국적 나라) 다른 구단 → ③ 같은 대륙 → ④ 세계.
      각 지역 안에서 정확한 포지션 칸 빈자리 → (없으면) 같은 포지션군(수비·미드·공격) 칸 빈자리.
      같은 단계 안에서는 상위 11번째 OVR이 높은 팀 → 팀 id 작은 순.
받는 팀 조건: 빈자리(인원 < 리그 최대 정원, 그 칸 인원 < 포메이션 목표 — youth_market과 같은 판정) · 수준(그 팀 OVR 상위
      11명 중 최저 − 6 ≤ 유스 OVR ≤ 그 값 + 3) · 외국인 정원(유스 국적 ≠ 그 팀 나라면 현재 외국인 + 1 ≤ 리그 상한, 신인 자리의
      내·외국인 표시는 보지 않음) · 팀당 이번 오프시즌 1명.
      제외: 군 팀, 산하팀(B팀 포함 — 모구단 B팀도 이번 단계 제외), 유스팀, 사용자 감독 구단, 내 선수 소속 구단,
      26명 고정 팀 전체(남는 자리는 강팀 오퍼 빈자리·내 예약 자리뿐), 내 예약 목적지 팀.
밀어내기 없음 — 유스 본인 말고는 어떤 선수의 소속·계약도 바꾸지 않는다.
계약: 이적료 0, 연봉 = 기존 AI 연봉 공식 + 승격 연봉 하한(youth_market과 같음), 기간 = 기존 나이·OVR 범위 공식.
      기간 추첨만 (월드 salt, 연도, 선수 id)로 시드한 전용 random.Random 인스턴스를 쓴다 — 전역 random을 건드리지 않는다.
기록: 모구단 1군 "유스 승격(1군)", 다른 구단 "유스 외부 데뷔". 못 찾은 선수는 이 함수 끝에서 24세 정리와 같은 방식으로 지운다.
"""
import collections
import random
import zlib

import constants as _C
from youth import virtual_youth as _VY

TYPE_FIRST = "유스 승격(1군)"
TYPE_EXT = "유스 외부 데뷔"
POT_MIN = _VY.CAREER_POT_MIN   # 85 — 보류 조건과 같은 값
LVL_LO = 6        # 상위 11명 최저 − LVL_LO 이상
LVL_HI = 3        # 상위 11명 최저 + LVL_HI 이하
TEAM_CAP = 1      # 팀당 한 오프시즌
STATS = collections.Counter()   # 계측(측정 도구가 읽는다)
EVENTS = []                     # 배치·실패 기록(측정 도구가 읽고 비운다)


def on():
    """스위치가 켜져 있고, 기본 게임 유스팀(V2 단독 모드)이며, V3가 꺼져 있을 때만(V3에는 S5 진로 시장이 따로 있다).
    24세 정리의 보류(virtual_youth.career_hold_on)와 같은 조건."""
    return _VY.career_hold_on()


def contract_rng(salt, year, pid):
    """계약 기간 추첨용 전용 난수 — (월드 salt, 연도, 선수 id)의 순수 함수. 전역 random 상태와 완전히 분리."""
    return random.Random(zlib.crc32(f"youth_career|{int(salt)}|{int(year)}|{int(pid)}".encode()))


def run(c, year):
    """1차 인원 보충 직후 호출 — 보류 선수 배치 → 못 찾은 보류 선수 즉시 정리. 꺼져 있으면 아무것도 안 함."""
    if not on():
        return {}
    cur = _VY._cur(c)
    try:
        res = _run(cur, year)
    finally:
        d, a = _VY.hold_purge(cur, year)   # 미배치 보류 선수 정리(국대 브레이크아웃 등 뒤 단계 전에) — 보류 목록도 비운다
    STATS["purged_unplaced"] += d + a
    if res is not None:
        res["purged_unplaced"] = d + a
    return res


def _run(cur, year):
    import ai_lifecycle as _AL
    from squad import club_ledger as _CL
    from database import is_roster_foreign, get_foreign_quota_range, get_world_salt
    from constants import get_country_league_grade
    res = collections.Counter()

    # ── 대상 유스: 24세 정리가 보류한 선수(virtual_youth.hold_ids — 가상 유스팀 소속, 나이 > MAX_AGE, 잠재력 85+, 필드)
    #    중 아직 폐쇄 안 된 유스팀에 남은 선수 ──
    closed = _VY.sa_closed(cur)
    pm = {vt: par for vt, par in _VY.parent_map(cur).items() if vt not in closed}
    hold = sorted(_VY.hold_ids())
    if not pm or not hold:
        return dict(res)
    cand = []
    for k in range(0, len(hold), 500):
        part = hold[k:k + 500]
        pp = ",".join("?" * len(part))
        cand += [r for r in cur.execute(
            f"SELECT id, team_id, position, nationality, ovr, potential_ovr, age FROM ai_players WHERE id IN ({pp})",
            part).fetchall()
                 if r[1] in pm and (r[6] or 0) > _VY.MAX_AGE and (r[5] or 0) >= POT_MIN and r[2] != "GK"]
    cand = sorted(cand, key=lambda r: (-(r[5] or 0), -(r[4] or 0), r[0]))
    res["candidates"] = len(cand)
    if not cand:
        return dict(res)

    # ── 받을 수 있는 성인 팀 ──
    mil = set()
    try:
        import military_service as _MS
        mil = set(_MS.get_military_team_ids(cur.connection if hasattr(cur, "connection") else cur))
    except Exception:
        pass
    me = None
    try:
        r = cur.execute("SELECT current_team_id FROM my_player WHERE id=1").fetchone()
        me = r[0] if r and r[0] else None
    except Exception:
        pass
    try:
        from squad import team_plan as _TP
        utm = set(_TP.user_control(cur.connection if hasattr(cur, "connection") else None))
    except Exception:
        utm = set()
    # [2026-11-28 재설계] 1차 인원 보충 뒤라 남은 빈자리만 쓴다. 26명 고정 팀(_is_fixed26)은 보충이 늘 목표(26, 강팀 오퍼
    # 빈자리·내 예약이면 25)까지 채우므로 남는 자리는 예약 자리뿐 — 팀째 뺀다. 내 예약 목적지 팀도 뺀다.
    dest = set()
    try:
        dest = set(_AL._pending_dest_team_ids(cur))
    except Exception:
        pass
    meta = {}
    gc = {}
    for tid, tier, cn, ct, tname, f, cls in cur.execute(
            """SELECT t.id, l.tier, cn.name, cn.continent, t.name, t.formation, t.classification_status
               FROM teams t JOIN leagues l ON t.league_id = l.id JOIN countries cn ON l.country_id = cn.id
               ORDER BY t.id""").fetchall():
        if cn not in gc:
            gc[cn] = get_country_league_grade(cn)
        tier = tier or 1
        excl = (tid in mil or cls in ("AFFILIATE", _VY.STATUS) or tid in utm or tid == me or tid in dest
                or _AL._is_fixed26(gc[cn], tier))
        smax = _AL._squad_min_max(gc[cn], tier)[1]
        meta[tid] = dict(cname=cn, cont=ct, grade=gc[cn], tier=tier, tname=tname, f=f, excl=excl,
                         qhi=get_foreign_quota_range(cn, ct, tier=tier)[1], smax=smax, tg=_CL.table(f, smax))
    by_team = collections.defaultdict(list)
    for r in cur.execute("SELECT team_id, position, nationality, ovr FROM ai_players WHERE team_id IS NOT NULL"):
        if r[0] in meta:
            by_team[r[0]].append(r)
    size = {t: len(by_team.get(t, ())) for t in meta}
    if me in size:
        size[me] += 1
    curf = {t: sum(1 for r in by_team.get(t, ()) if is_roster_foreign(r[2], meta[t]["cname"])) for t in meta}
    cnt = {t: collections.Counter(_CL.cells_of(r[1], None)[0] for r in by_team.get(t, ())) for t in meta}
    s11 = {}
    for t in meta:
        o = sorted(((r[3] or 0) for r in by_team.get(t, ())), reverse=True)
        s11[t] = o[min(10, len(o) - 1)] if o else 0
    inbound = collections.Counter()
    cs = cur.execute("SELECT current_season FROM season_state WHERE id=1").fetchone()
    season = cs[0] if cs else 0
    salt = get_world_salt()

    # 지역별 후보 팀(제외 팀 빼고), 같은 단계 안 순서 = 상위 11번째 OVR 높은 순 → id
    order = sorted((t for t in meta if not meta[t]["excl"]), key=lambda t: (-s11[t], t))
    by_cn = collections.defaultdict(list)
    by_ct = collections.defaultdict(list)
    for t in order:
        by_cn[meta[t]["cname"]].append(t)
        by_ct[meta[t]["cont"]].append(t)
    cont_of = {}
    for name, ct in cur.execute("SELECT name, continent FROM countries").fetchall():
        cont_of[name] = ct
    group_of = lambda cell: _AL._POS_GROUP.get(cell, "FW")
    field_cells = [x for x in _CL.FIELD if x != "GK"]

    def why_not(t, cell, o, nat):
        """팀 t의 칸 cell에 유스(OVR o, 국적 nat)를 받을 수 없는 이유 — 받을 수 있으면 None."""
        m = meta[t]
        if inbound[t] >= TEAM_CAP:
            return "cap"
        if not (size[t] < m["smax"] and cnt[t][cell] < m["tg"].get(cell, 0)):
            return "vac"
        if not (s11[t] - LVL_LO <= o <= s11[t] + LVL_HI):
            return "lvl"
        if is_roster_foreign(nat, m["cname"]) and (m["qhi"] is None or curf[t] + 1 > m["qhi"]):
            return "quota"
        return None

    def find(teams, cells, o, nat, miss):
        for t in teams:
            for cell in cells:
                w = why_not(t, cell, o, nat)
                if w is None:
                    return t, cell
                miss[w] += 1
        return None

    for pid, vt, pos, nat, ovr, pot, age in cand:
        o = int(ovr or 0)
        par = pm.get(vt)
        cell = _CL.cells_of(pos, None)[0]
        if cell is None or cell == "GK":
            res["skip_cell"] += 1
            continue
        gcells = [x for x in field_cells if x != cell and group_of(x) == group_of(cell)]
        nat = nat or (meta[par]["cname"] if par in meta else "")
        cont = cont_of.get(nat) or (meta[par]["cont"] if par in meta else None)
        regions = []
        if par in meta and not meta[par]["excl"]:
            regions.append(("own", [par]))
        regions.append(("dom", [t for t in by_cn.get(nat, ()) if t != par]))
        regions.append(("cont", [t for t in by_ct.get(cont, ()) if meta[t]["cname"] != nat and t != par]))
        regions.append(("world", [t for t in order if meta[t]["cont"] != cont and meta[t]["cname"] != nat and t != par]))
        miss = collections.Counter()
        hit = None
        for region, teams in regions:
            h = find(teams, [cell], o, nat, miss)
            how = "cell"
            if h is None and gcells:
                h = find(teams, gcells, o, nat, miss)
                how = "group"
            if h is not None:
                hit = (region, h[0], h[1], how)
                break
        if hit is None:
            res["unplaced"] += 1
            STATS["unplaced"] += 1
            EVENTS.append(dict(y=year, pid=pid, age=age, ovr=o, pot=pot, vt=vt, par=par, placed=False,
                               miss=dict(miss)))
            continue
        region, t, gcell, how = hit
        m = meta[t]
        sal = _AL._calc_ai_salary(m["grade"], m["tier"], o, m["cname"], m["tname"], t, year)
        sal, _fl = _AL._promotion_salary_floor(m, o, t, year, sal)
        lo_c, hi_c = _AL._ai_contract_duration_range(age or 24, ovr=o)
        cend = year + contract_rng(salt, year, pid).randint(lo_c, hi_c)
        ttype = TYPE_FIRST if region == "own" else TYPE_EXT
        cur.execute("UPDATE ai_players SET team_id=?, contract_end_year=?, last_transfer_year=?, salary=? WHERE id=?",
                    (t, cend, year, sal, pid))
        cur.execute("""INSERT INTO ai_transfer_log(
                season, year, player_id, player_name, player_position, player_age, player_ovr,
                from_team_id, to_team_id, from_team_prestige, to_team_prestige,
                from_team_avg_ovr, to_team_avg_ovr, transfer_type, is_mid_season, player_role,
                fee, is_loan, loan_return_year, salary, contract_end_year)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (season, year, pid, "", pos, age, o, vt, t, 0, 0, 0.0, 0.0, ttype, 0, "", 0, 0, 0, sal, cend))
        foreign = is_roster_foreign(nat, m["cname"])
        a11 = sorted(((r[3] or 0) for r in by_team.get(t, ())), reverse=True)[:11]
        size[t] += 1
        cnt[t][gcell] += 1
        if foreign:
            curf[t] += 1
        inbound[t] += 1
        by_team[t].append((t, pos, nat, o))
        o11 = sorted(((r[3] or 0) for r in by_team[t]), reverse=True)
        s11_before = s11[t]
        s11[t] = o11[min(10, len(o11) - 1)]
        res[f"in|{region}|{how}"] += 1
        STATS[f"in|{region}|{how}"] += 1
        EVENTS.append(dict(y=year, pid=pid, age=age, ovr=o, pot=pot, vt=vt, par=par, placed=True, tid=t,
                           tier=m["tier"], cname=m["cname"], region=region, how=how, cell=gcell, foreign=foreign,
                           s11=s11_before, a11=(sum(a11) / len(a11) if a11 else 0), ttype=ttype, sal=sal, cend=cend))
    return dict(res)