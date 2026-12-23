# -*- coding: utf-8 -*-
"""[2026-11-28 ③ 노장 정리 시스템 — 2026-11-29 채택(스위치 없이 기본 동작)] 33세 이상 재계약·출구 A·1:1 대체.

R1  33세 이상 계약 만료 AI 선수(내 팀·임대 중·군팀 제외)의 재계약을 이적시장 **앞**에서 판정한다(pre_market).
    확률 = VET_RENEW_TABLE[나이대][역할] × 기존 리그 수준 미달 배율(_SHORTFALL_RENEW_PTS).
    역할 = 직전 시즌 게임 역할(ai_player_position_history: 핵심·주전·준주전·로테이션·대기·전력외·유망주, 없으면 대기).
    젊은 대체자 = 같은 포지션 그룹(GK·DF·MF·FW) 1군에 VET_RENEW_YOUNG_MAX_AGE 이하·OVR ≥ 노장 − VET_RENEW_YOUNG_GAP.
    그룹 순위 안 = 그 그룹 OVR 순위 ≤ VET_RENEW_GROUP_RANK. 난수는 전용 RNG(월드 키·연도·선수 id) — 게임 RNG를 쓰지 않는다.
    재계약: 연봉·기간은 기존 공식(_calc_ai_salary·_ai_contract_duration_range, 기간 추첨만 전용 RNG), 기록 '연장'.
R2  거절 = 그해 이적시장 매물 후보에서 빠지지 않게 한다(_transfer_market이 refused_at으로 팀별 추가 시도를 돈다 — 이적
    성사는 기존 행선지 조건 그대로). 시장 뒤(post_market): 이적한 선수는 기록 종류를 '계약 만료 이적'으로 바꾼다.
    못 간 선수는 35세+ 은퇴, 33~34세 1년 연장(기존 미판매 연장과 같은 처리).
R3  출구 A 은퇴는 _retire_and_replace(force_ids=…)로 처리 — 일반 은퇴와 같은 아카이브·삭제·대체(명문 대체 영입·신인·유스
    대체 단계)를 그대로 쓴다. 은퇴자 → 대체자 연결은 EVENTS에 남긴다(검증 V8).
"""
import collections
import random
import zlib

import constants as _C

TYPE_FA = "계약 만료 이적"
ROLE_CAT = {0: "핵심", 1: "주전", 2: "준주전", 3: "로테", 4: "대기", 5: "대기", 6: "로테"}
STATS = collections.Counter()
EVENTS = []          # 검증용: dict(year, pid, team, pos, age, ovr, role, p, decision, outcome, repl)
_STATE = {"year": None, "refused": {}, "decided": set()}


def _cur(c):
    return c.cursor() if hasattr(c, "cursor") and not hasattr(c, "fetchone") else c


def _ageband(a):
    return "33~34" if a <= 34 else "35~36" if a <= 36 else "37+"


def renew_prob(age, role, has_young, in_rank, shortfall_mult=1.0):
    """R1 재계약 확률(표 × 리그 미달 배율)."""
    t = _C.VET_RENEW_TABLE[_ageband(age)]
    if role == "핵심":
        p = t["핵심"]
    elif role == "주전":
        p = t["주전"]
    elif role == "준주전":
        p = t["준주전"][0 if has_young else 1]
    elif role == "로테":
        p = t["로테"][0 if has_young else 1]
    else:
        p = t["대기"][0] if has_young else (t["대기"][1] if in_rank else t["대기"][2])
    return p * shortfall_mult


def _rng(wk, year, pid, tag):
    return random.Random(zlib.crc32(f"{wk}|{year}|{pid}|{tag}".encode()))


def decided(year):
    return _STATE["decided"] if _STATE["year"] == year else set()


def refused_at(year, src, team_players):
    """_transfer_market용 — src 팀에 아직 남아 있는 이번 오프시즌 거절 선수 id."""
    if _STATE["year"] != year or not _STATE["refused"]:
        return set()
    ref = _STATE["refused"]
    return {p["id"] for p in team_players.get(src, ()) if ref.get(p["id"], (None,))[0] == src}


def pre_market(c, year, my_team_id=None):
    """R1 — 이적시장 직전. 반환 {"재계약": n, "거절": n}."""
    import ai_lifecycle as _AL
    from youth import virtual_youth as _VY
    from constants import get_country_league_grade, get_ovr_range, AI_CONTRACT_RENEWAL_DURATION_YEARS
    cur = _cur(c)
    _STATE.update(year=year, refused={}, decided=set())
    _AL._VET_FIT_FORCE_PIDS = None   # [2026-11-29 재시도 2회차] 이전 오프시즌 값이 남아 있어도 여기서 먼저 비운다
    min_age = int(_C.VET_RENEW_MIN_AGE)
    rows = cur.execute(
        "SELECT id, name, position, age, ovr, team_id, salary FROM ai_players "
        "WHERE contract_end_year <= ? AND contract_end_year > 0 AND on_loan_from_team_id = 0 AND age >= ?",
        (year, min_age)).fetchall()
    if not rows:
        return {"재계약": 0, "거절": 0}
    # 팀 정보 — 기존 재계약(_process_contract_renewals)과 같은 조회·군팀 제외. 가상 유스팀은 33세+가 없어 따로 거르지 않는다.
    team_rows = c.execute(
        """SELECT t.id, t.name, t.current_tier AS tier, cn.name AS cname FROM teams t
           JOIN leagues l ON t.league_id=l.id JOIN countries cn ON l.country_id=cn.id""").fetchall()
    team_rows = _AL._drop_mil_teams(c, team_rows, "id")
    tinfo = {t["id"]: (t["cname"], t["name"], t["tier"] or 1) for t in team_rows}
    vp = set()
    role_ix = _AL._load_role_index(c, year)
    ros = collections.defaultdict(list)
    for pid, tid, pos, age, ovr in cur.execute("SELECT id, team_id, position, age, ovr FROM ai_players").fetchall():
        ros[tid].append((pid, _AL._POS_GROUP.get(pos, "FW"), age or 0, ovr or 0))
    wk = _VY._v3_key(cur)
    gcache = {}
    upd, logs = [], []
    try:
        cs = cur.execute("SELECT current_season FROM season_state WHERE id=1").fetchone()
        season = cs[0] if cs else year
    except Exception:
        season = year
    young_max = int(_C.VET_RENEW_YOUNG_MAX_AGE)
    young_gap = int(_C.VET_RENEW_YOUNG_GAP)
    lim = _C.VET_RENEW_GROUP_RANK
    n_ok = n_ref = 0
    for r in rows:
        pid, nm, pos, age, ovr, tid, sal = r[0], r[1], r[2], r[3] or 0, r[4] or 0, r[5], r[6]
        if tid is None or tid == my_team_id or tid not in tinfo or tid in vp:
            continue
        cname, tname, tier = tinfo[tid]
        if cname not in gcache:
            gcache[cname] = get_country_league_grade(cname)
        grade = gcache[cname]
        g = _AL._POS_GROUP.get(pos, "FW")
        same = [x for x in ros.get(tid, ()) if x[0] != pid and x[1] == g]
        has_young = any(x[2] <= young_max and x[3] >= ovr - young_gap for x in same)
        rank = 1 + sum(1 for x in same if x[3] > ovr)
        in_rank = rank <= lim.get(g, 5)
        role = ROLE_CAT.get(role_ix.get(pid), "대기")
        sf = _AL._league_shortfall(ovr, grade, tier, cname)
        sm = _AL._interp_pts(_AL._SHORTFALL_RENEW_PTS, sf) if sf > 0.0 else 1.0
        p = renew_prob(age, role, has_young, in_rank, sm)
        rg = _rng(wk, year, pid, "vetrenew")
        _STATE["decided"].add(pid)
        ev = dict(year=year, pid=pid, team=tid, pos=pos, age=age, ovr=ovr, role=role, young=has_young,
                  in_rank=in_rank, p=round(p, 4))
        if rg.random() < p:
            rng_ = get_ovr_range(grade, tier, cname)
            ceil_ = rng_[1] if rng_ else 43
            lo, hi = _AL._ai_contract_duration_range(age, ovr, ceil_, default=AI_CONTRACT_RENEWAL_DURATION_YEARS)
            cend = year + rg.randint(lo, hi)
            new_sal = _AL._calc_ai_salary(grade, tier, ovr, cname, tname, tid, year)
            upd.append((cend, new_sal, pid))
            logs.append((season, year, pid, nm, pos, age, ovr, tid, tid, 0, 0, 0.0, 0.0, "연장", 0, "", 0, 0, 0,
                         new_sal, cend))
            ev["decision"] = "재계약"
            n_ok += 1
            STATS[f"재계약|{_ageband(age)}|{role}"] += 1
        else:
            _STATE["refused"][pid] = (tid, age, pos, ovr)
            ev["decision"] = "거절"
            n_ref += 1
            STATS[f"거절|{_ageband(age)}|{role}"] += 1
        EVENTS.append(ev)
    if upd:
        cur.executemany("UPDATE ai_players SET contract_end_year=?, salary=? WHERE id=?", upd)
    if logs:
        cur.executemany(
            """INSERT INTO ai_transfer_log(
                season, year, player_id, player_name, player_position, player_age, player_ovr,
                from_team_id, to_team_id, from_team_prestige, to_team_prestige,
                from_team_avg_ovr, to_team_avg_ovr, transfer_type, is_mid_season, player_role,
                fee, is_loan, loan_return_year, salary, contract_end_year)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", logs)
    STATS["pre|대상"] += n_ok + n_ref
    # [2026-11-29 재시도 2회차] 이번 오프시즌 거절 노장(33세+)만 — 받는 팀과 관계없이 규칙 1을 33세부터(post_market 끝에 비움)
    _AL._VET_FIT_FORCE_PIDS = frozenset(pid for pid, v in _STATE["refused"].items() if (v[1] or 0) >= min_age) or None
    return {"재계약": n_ok, "거절": n_ref}


def post_market(c, year):
    """R2·R3 — 재계약 처리(_process_contract_renewals) 직후. 반환 결과별 인원(본문 _post_market_body).
    [2026-11-29 재시도 2회차] 끝나면(정상·예외·조기 반환 모두) 거절 노장 규칙 1 집합을 비운다."""
    import ai_lifecycle as _AL
    try:
        return _post_market_body(c, year)
    finally:
        _AL._VET_FIT_FORCE_PIDS = None


def _post_market_body(c, year):
    import ai_lifecycle as _AL
    cur = _cur(c)
    out = collections.Counter()
    if _STATE["year"] != year or not _STATE["refused"]:
        return out
    ref = _STATE["refused"]
    evs = {e["pid"]: e for e in EVENTS if e["year"] == year and e.get("decision") == "거절"}
    now = {r[0]: (r[1], r[2], r[3]) for r in cur.execute(
        f"SELECT id, team_id, contract_end_year, age FROM ai_players WHERE id IN ({','.join('?' * len(ref))})",
        tuple(ref)).fetchall()}
    moved, retire, stay = [], [], []
    for pid, (tid, age, pos, ovr) in ref.items():
        e = evs.get(pid, {})
        if pid not in now:
            e["outcome"] = "명단 없음"
            out["명단 없음"] += 1
            continue
        t1, cend, age1 = now[pid]
        if t1 != tid:
            moved.append(pid)
            e["outcome"] = "이적"
            e["to"] = t1
            out["이적"] += 1
        elif (age1 or age) >= 35:
            retire.append(pid)
            e["outcome"] = "은퇴"
            out["은퇴"] += 1
        else:
            stay.append(pid)
            e["outcome"] = "1년 연장"
            out["1년 연장"] += 1
    if moved:
        cur.executemany(
            "UPDATE ai_transfer_log SET transfer_type=? WHERE id=(SELECT MAX(id) FROM ai_transfer_log "
            "WHERE player_id=? AND year=? AND is_mid_season=0 AND from_team_id=? AND to_team_id!=from_team_id)",
            [(TYPE_FA, pid, year, ref[pid][0]) for pid in moved])
    if stay:
        try:
            cs = cur.execute("SELECT current_season FROM season_state WHERE id=1").fetchone()
            season = cs[0] if cs else year
        except Exception:
            season = year
        rows = {r[0]: r for r in cur.execute(
            f"SELECT id, name, position, age, ovr, team_id, salary FROM ai_players WHERE id IN ({','.join('?' * len(stay))})",
            tuple(stay)).fetchall()}
        cur.executemany("UPDATE ai_players SET contract_end_year=? WHERE id=?", [(year + 1, p) for p in stay])
        cur.executemany(
            """INSERT INTO ai_transfer_log(
                season, year, player_id, player_name, player_position, player_age, player_ovr,
                from_team_id, to_team_id, from_team_prestige, to_team_prestige,
                from_team_avg_ovr, to_team_avg_ovr, transfer_type, is_mid_season, player_role,
                fee, is_loan, loan_return_year, salary, contract_end_year)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [(season, year, p, rows[p][1], rows[p][2], rows[p][3] or 0, rows[p][4] or 0, rows[p][5], rows[p][5],
              0, 0, 0.0, 0.0, "연장", 0, "", 0, 0, 0, rows[p][6] or 0, year + 1) for p in stay if p in rows])
    if retire:
        id0 = cur.execute("SELECT COALESCE(MAX(id), 0) FROM ai_players").fetchone()[0]
        lg0 = cur.execute("SELECT COALESCE(MAX(id), 0) FROM ai_transfer_log").fetchone()[0]
        n = _AL._retire_and_replace(c, year, None, force_ids=frozenset(retire))
        out["은퇴 처리"] += n or 0
        _link_replacements(cur, year, retire, ref, evs, id0, lg0)
    for k, v in out.items():
        STATS[f"post|{k}"] += v
    return out


def _link_replacements(cur, year, retire, ref, evs, id0, lg0):
    """R3 검증 — 은퇴자(팀·포지션)마다 대체자 1명을 찾아 EVENTS에 잇는다.
    대체자 후보: 그 팀에 새로 생긴 행(creation_source='retire_repl', id > id0)·그 팀으로 온 은퇴대체 영입·유스 대체(공급원/외부 데뷔)."""
    new_rows = collections.defaultdict(list)
    for pid, tid, pos in cur.execute(
            "SELECT id, team_id, position FROM ai_players WHERE id > ? AND creation_source='retire_repl'", (id0,)).fetchall():
        new_rows[tid].append((pid, pos, "신인"))
    for pid, to, pos, ty in cur.execute(
            "SELECT player_id, to_team_id, player_position, transfer_type FROM ai_transfer_log WHERE id > ? AND year=? "
            "AND transfer_type IN ('은퇴대체 영입','유스 승격(공급원)','유스 외부 데뷔')", (lg0, year)).fetchall():
        new_rows[to].append((pid, pos, ty))
    used = set()
    for pid in retire:
        tid, age, pos, ovr = ref[pid]
        e = evs.get(pid, {})
        cands = [x for x in new_rows.get(tid, ()) if x[0] not in used]
        pick = next((x for x in cands if x[1] == pos), None) or (cands[0] if cands else None)
        if pick is None:
            e["repl"] = None
            STATS["R3|대체 없음"] += 1
            continue
        used.add(pick[0])
        e["repl"] = pick[0]
        e["repl_pos"] = pick[1]
        e["repl_kind"] = pick[2]
        STATS[f"R3|{pick[2]}"] += 1
        STATS["R3|같은 포지션" if pick[1] == pos else "R3|다른 포지션"] += 1