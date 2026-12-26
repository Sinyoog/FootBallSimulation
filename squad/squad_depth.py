# -*- coding: utf-8 -*-
"""squad_depth.py — 자리마다 후보 최소 1명(선수단 깊이 보장). [2026-12-18 신설, 신민용 확정]

신민용: "전체 로스터에 RW가 1명뿐인 팀이 있다 — 적어도 포지션마다 후보 1명은 있어야 한다. GK 2명과 최소 후보 1명."
원인(실측): 새 월드는 자리별 후보가 거의 다 있는데, 1시즌 뒤 약 80% 팀에서 어느 자리의 후보가 비었다 — 이적시장이 파는 팀의
자리별 인원을 보지 않고, 시즌 끝 포메이션 재검토는 선발 11명만 확인해서다. 예전에 이 문제를 풀려고 만든 공통 수요 장부
(club_ledger, CLUB_LEDGER_MODE)는 유스팀 체계(VY_STANDALONE)와 함께 쓸 수 없어 꺼져 있다 — 켜지 않고 이 규칙만 따로 지킨다.

[기준] 팀 포메이션의 선발 11칸 + 선발에 있는 자리마다 후보 1명(GK는 합계 2명).
  · LM·LW는 같은 칸, RM·RW / LB·LWB / RB·RWB / ST·CF도 같은 칸.
  · CM 칸에는 CM·CDM·CAM, CDM 칸에는 CDM·CM, CAM 칸에는 CAM·CM이 들어간다.
  · 주포·부포 모두 인정하되 선수 1명은 한 칸만 채운다(최대 배정). 내 선수도 1명으로 센다.
[지키는 방법]
  ① 이적시장(free_ids): 팔아도 기준이 안 깨지는 포지션 선수가 있으면 그 안에서 고른다. 없으면 예전처럼 고른다(이적 건수 유지).
     목적지는 그 포지션이 모자란 팀이 먼저다(need_by_cell — 인원 1명 적은 팀과 같은 우선순위).
  ② 마지막 보정(repair): 시즌 끝 포메이션이 정해진 뒤, 겨울 이적시장 뒤. 남은 빈칸을
     가. 맞교환 — 같은 리그 → 같은 나라 한 부 차이 안. OVR 차이 SWAP_OVR 이내인 비주전끼리 1:1, 상대 팀 빈칸이 늘지 않을 때만.
     나. 신인 1명 — 맞교환 상대가 없을 때. 정원(26명)이 찬 팀은 남는 후보 1명을 같은 나라 인원이 적은 팀으로 먼저 보낸다.
     다. 정원이 찼는데 보낼 곳도 없으면(주로 빅5 1부) 같은 나라 OVR 차이 SWAP_OVR_WIDE까지 → 올해 옮긴 선수도 포함 → 같은 대륙 같은 부수로
         넓혀 맞교환.
  ③ 새 게임: 월드 생성 끝에 빈 후보 자리를 신인으로 채운다(투톱 팀 일부가 ST 후보 없이 시작했다).
  ④ 내 입단·복귀로 정원이 넘쳐 방출할 때(release_ids): OVR 낮은 순이되 자리별 후보가 남는 선수부터.
GK 이동은 GK 3명 정책(ai_lifecycle)이 맡는다 — 여기서는 GK를 옮기지 않는다. 군팀·가상 유스팀·사용자 감독 팀은 대상이 아니다.
맞교환·정원 정리 선택은 난수를 쓰지 않는다(계약 기간도 해시). 신인 생성만 기존 공식의 난수를 쓴다.
"""
import collections
import functools
import zlib

from constants import FORMATION_SLOTS

CELL = {"GK": "GK", "CB": "CB", "LB": "LB", "LWB": "LB", "RB": "RB", "RWB": "RB", "CDM": "CDM", "CM": "CM",
        "CAM": "CAM", "LM": "LW", "LW": "LW", "RM": "RW", "RW": "RW", "ST": "FW", "CF": "FW"}
ACCEPT = {"CDM": ("CDM", "CM"), "CM": ("CM", "CDM", "CAM"), "CAM": ("CAM", "CM")}   # 선수 칸 → 채울 수 있는 칸
MID = ("CDM", "CM", "CAM")
SWAP_OVR = 4                # 맞교환 두 선수의 OVR 차이 상한
SWAP_OVR_WIDE = 8           # 마지막(다) 맞교환의 상한
MAX_AGE = 34                # 맞교환·정리 대상 나이 상한(노장 이적 규칙은 이적시장이 맡는다)
SQUAD_CAP = 26
YOUTH_AGE = 23              # 산하팀끼리 맞교환은 둘 다 이 나이 이하
SWAP_TYPE = "포지션 보강 교환"
SWAP_TYPE_BACK = "포지션 보강 교환(반대급부)"
MOVE_TYPE = "자유 이적"
STATS = collections.Counter()       # 마지막 repair 결과(기록용)


def fm(f):
    return f if f in FORMATION_SLOTS else "4-4-2"


@functools.lru_cache(maxsize=None)
def starters(f):
    return dict(collections.Counter(CELL[x] for x in FORMATION_SLOTS[fm(f)]))


@functools.lru_cache(maxsize=None)
def demand(f):
    """{칸: 선발 수 + 후보 1}."""
    return {c: n + 1 for c, n in starters(f).items()}


@functools.lru_cache(maxsize=None)
def accepts(pos, sub=None):
    """그 선수가 채울 수 있는 칸(주포 먼저)."""
    out = []
    for p in (pos,) + (sub if isinstance(sub, tuple) else (sub,)):
        c = CELL.get(p) if p else None
        for x in (ACCEPT.get(c, (c,)) if c else ()):
            if x not in out:
                out.append(x)
    return tuple(out)


def solve(pl, need):
    """pl {선수 id: 채울 수 있는 칸}, need {칸: 인원} → (못 채운 칸 목록, 빼도 빈칸이 안 느는 선수 id 집합). 최대 배정."""
    at = {c: [] for c in need}
    unused = []

    def put(i, seen):
        for c in pl[i]:
            if c not in need or c in seen:
                continue
            seen.add(c)
            if len(at[c]) < need[c]:
                at[c].append(i)
                return True
            for j in list(at[c]):
                if put(j, seen):
                    at[c].remove(j)
                    at[c].append(i)
                    return True
        return False
    for i in sorted(pl, key=lambda i: (len(pl[i]), i)):
        if not put(i, set()):
            unused.append(i)
    miss = [c for c in need for _ in range(need[c] - len(at[c]))]
    free, queue, seen = set(unused), list(unused), set()
    while queue:                                     # 남는 선수가 대신 설 수 있는 칸의 선수도 빼도 된다(연쇄)
        for c in pl[queue.pop()]:
            if c in need and c not in seen:
                seen.add(c)
                for j in at[c]:
                    if j not in free:
                        free.add(j)
                        queue.append(j)
    return miss, free


def free_ids(players, formation):
    """[이적시장용 빠른 판정] 팔아도 기준이 안 깨지는 선수 id 집합 — 주포만 센다(부포까지 보는 정확한 판정은 repair)."""
    need = demand(formation)
    cnt = collections.Counter(CELL.get(p["position"]) for p in players)
    ok = {c for c in ("CB", "LB", "RB", "LW", "RW", "FW") if cnt[c] > need.get(c, 0)}
    ok.add("GK")                                     # GK는 GK 3명 정책이 판매를 막는다
    n, d = {c: cnt[c] for c in MID}, {c: need.get(c, 0) for c in MID}
    if sum(n.values()) > sum(d.values()):
        for c in MID:
            n[c] -= 1
            if n[c] >= 0 and n["CDM"] + n["CM"] >= d["CDM"] and n["CAM"] + n["CM"] >= d["CAM"]:
                ok.add(c)
            n[c] += 1
    return {p["id"] for p in players if CELL.get(p["position"]) in ok}


def need_by_cell():
    """[이적시장 목적지용] {칸: {포메이션: 선발 + 후보 1명}} — 그 칸 인원이 이보다 적은 팀이 먼저 데려간다."""
    out = collections.defaultdict(dict)
    for f in FORMATION_SLOTS:
        for cell, n in demand(f).items():
            if cell != "GK":
                out[cell][f] = n
    return dict(out)


def _u(key):
    return (zlib.crc32(key.encode("utf-8")) & 0xFFFFFFFF) / 4294967296.0


def release_ids(c, team_id, rows, n):
    """[내 입단·복귀로 정원이 넘칠 때] 방출할 AI n명 — rows(방출 우선순서: OVR 낮은 순)에서 빼도 자리별 후보가 남는 선수부터.
    나도 내 포지션 1명으로 센다(이미 뛰는 선수가 내 포지션이면 그 선수가 후보가 된다). 그런 선수가 모자라면 예전 순서대로."""
    from squad import sub_positions as SP
    r = c.execute("SELECT formation FROM teams WHERE id=?", (team_id,)).fetchone()
    need = demand(fm(r[0] if r else None))
    pl = {x["id"]: accepts(x["position"], (tuple(s) if isinstance(s, (list, tuple)) else s))
          for x in rows for s in [SP.entry(x["id"]) if SP.active() else None]}
    me = c.execute("SELECT position FROM my_player WHERE id=1").fetchone()
    if me and me[0]:
        pl[-1] = accepts(me[0])
    out = []
    order = [x["id"] for x in rows]
    while len(out) < n:
        free = solve(pl, need)[1]
        pick = next((i for i in order if i in free and i not in out), None)
        if pick is None:
            pick = next(i for i in order if i not in out)
        out.append(pick)
        pl.pop(pick)
    return out


def repair(c, year, mid=False, new_only=False):
    """마지막 보정(머리 주석 ②). new_only: 새 월드 생성 직후 — 이적 없이 신인만(정원이 찬 팀은 건너뛴다). 반환: {"swap": 맞교환, "move": 정원 정리 이동, "new": 신인, "left": 남은 빈칸}."""
    import ai_lifecycle as AL
    import military_service as MS
    from squad import sub_positions as SP
    from squad import team_plan as TP
    from youth import virtual_youth as VY
    from constants import get_country_league_grade, COUNTRY_LEAGUE_OVR_OVERRIDE
    from database import get_foreign_quota_range, is_roster_foreign, my_roster_foreign_team
    from economy import estimate_transfer_fee
    STATS.clear()
    skip = set(MS.get_military_team_ids(c)) | set(VY.vids(c)) | set(TP.user_team_ids())
    from founding import club_founding
    skip |= set(club_founding.new_teams(c, year))        # [2026-12-23 구단 창설] 막 참가한 구단은 참가하는 그 오프시즌만 뺀다(겨울·다음 오프시즌부터는 똑같이)
    T = {}
    for r in c.execute(
            "SELECT t.id, t.name, t.formation, t.league_id, l.country_id, t.current_tier, n.name, n.continent, "
            "t.classification_status='AFFILIATE' AND t.parent_team_id IS NOT NULL "
            "FROM teams t JOIN leagues l ON l.id=t.league_id JOIN countries n ON n.id=l.country_id").fetchall():
        if r[0] not in skip:
            T[r[0]] = {"name": r[1], "f": fm(r[2]), "lid": r[3], "cid": r[4], "tier": r[5] or 1, "cn": r[6],
                       "cont": r[7], "aff": bool(r[8])}
    P, R = {}, {t: {} for t in T}
    for r in c.execute("SELECT id, team_id, position, ovr, age, on_loan_from_team_id, last_transfer_year, nationality, "
                       "contract_end_year, name FROM ai_players WHERE team_id IS NOT NULL ORDER BY id").fetchall():
        if r[1] in R:
            s = SP.entry(r[0]) if SP.active() else None
            P[r[0]] = {"pos": r[2], "sub": tuple(s) if isinstance(s, (list, tuple)) else s, "ovr": r[3] or 0,
                       "age": r[4] or 25, "fix": bool(r[5]), "moved": r[6] == year, "nat": r[7], "cend": r[8], "name": r[9] or ""}
            R[r[1]][r[0]] = accepts(r[2], P[r[0]]["sub"])
    me = c.execute("SELECT current_team_id, position FROM my_player WHERE id=1").fetchone()
    mine = me[0] if me and me[0] in R else None
    if mine:
        P[-1] = {"pos": me[1], "sub": None, "ovr": 99, "age": 25, "fix": True, "moved": True, "nat": T[mine]["cn"], "cend": 0, "name": ""}
        R[mine][-1] = accepts(me[1])
    # [2026-12-26 버그수정, 신민용 확정] 내 선수도 외국인 한 자리로 센다(다른 쿼터 경로와 같은 기준). 빠져 있어서 내가 외국인인
    # 팀이 시즌말 정리로 상한을 맞춘 뒤 여기서 외국인을 한 명 더 받아 새 시즌에도 상한 +1이 됐다.
    _my_f = my_roster_foreign_team(c)
    Q = {}
    for t, m in T.items():
        m["qhi"] = get_foreign_quota_range(m["cn"], m["cont"], tier=m["tier"])[1]
        m["fct"] = sum(1 for i in R[t] if i > 0 and is_roster_foreign(P[i]["nat"], m["cn"])) + (1 if t == _my_f else 0)
        Q[t] = solve(R[t], demand(m["f"]))
    STATS["before"] = sum(1 for t in T if Q[t][0])
    STATS["before_cells"] = sum(len(Q[t][0]) for t in T)

    loose = [False]                  # 다. 단계만 True — 올해 옮긴 선수도 내보낼 수 있다

    def spare(t):
        """내보내도 되는 선수 — 빼도 빈칸이 안 늘고, 자기 칸 주전이 아니고, GK·임대·올해 옮긴 선수가 아닌 선수."""
        rank = collections.defaultdict(list)
        for i in R[t]:
            rank[CELL.get(P[i]["pos"])].append((-P[i]["ovr"], i))
        s, top = starters(T[t]["f"]), set()
        for cell, v in rank.items():
            top.update(i for _o, i in sorted(v)[:s.get(cell, 0)])
        return [i for i in Q[t][1] if i not in top and P[i]["pos"] != "GK" and not P[i]["fix"]
                and (loose[0] or not P[i]["moved"]) and P[i]["age"] <= MAX_AGE]

    def foreign(i, t):
        return 1 if is_roster_foreign(P[i]["nat"], T[t]["cn"]) else 0

    def quota_ok(t, come, go=None):
        d = foreign(come, t) - (foreign(go, t) if go is not None else 0)
        return d <= 0 or T[t]["qhi"] is None or T[t]["fct"] + d <= T[t]["qhi"]

    season = c.execute("SELECT current_season FROM season_state WHERE id=1").fetchone()
    season = season[0] if season else 0
    upd, log = [], []

    def transfer(i, a, b, ttype, fee=0):
        """a → b 이동을 메모리·DB 목록에 반영."""
        mb, p = T[b], P[i]
        g = get_country_league_grade(mb["cn"])
        sal = AL._calc_ai_salary(g, mb["tier"], p["ovr"], mb["cn"], mb["name"], b, year)
        lo, hi = AL._ai_contract_duration_range(p["age"], ovr=p["ovr"])
        cend = year + lo + int(_u(f"depth-c:{i}:{year}") * (hi - lo + 1))
        upd.append((b, cend, year, sal, i))
        log.append((season, year, i, p["name"], p["pos"], p["age"], p["ovr"], a, b, 0, 0, 0.0, 0.0, ttype,
                    1 if mid else 0, "", fee, 0, 0, sal, cend))
        T[a]["fct"] -= foreign(i, a)
        T[b]["fct"] += foreign(i, b)
        R[b][i] = R[a].pop(i)
        p["fix"] = True

    def fee_of(i, b):
        return estimate_transfer_fee(get_country_league_grade(T[b]["cn"]), T[b]["tier"], P[i]["ovr"], country=T[b]["cn"],
                                     position=P[i]["pos"], year=year, player_id=i) or 0

    def swaps(scope, gap, only=None):
        """가·다. 맞교환 — only가 있으면 그 팀들의 빈칸만."""
        groups = collections.defaultdict(list)
        for t in sorted(T):
            groups[(T[t]["aff"], T[t][scope])].append(t)
        for (aff, _k), ts in sorted(groups.items()):
            if len(ts) < 2 or not any(Q[t][0] for t in ts if only is None or t in only):
                continue
            sp = {t: spare(t) for t in ts}
            idx = collections.defaultdict(set)       # 채울 수 있는 칸 → {(팀, 선수)}

            def reg(t, on):
                for i in sp[t]:
                    for x in R[t][i]:
                        (idx[x].add if on else idx[x].discard)((t, i))
            for t in ts:
                reg(t, True)
            for a in ts:
                while Q[a][0] and (only is None or a in only):
                    best = None
                    for x in dict.fromkeys(Q[a][0]):
                        for b, i in idx[x]:
                            if b == a or abs(T[a]["tier"] - T[b]["tier"]) > (0 if scope == "cont" else 1):
                                continue
                            for j in sp[a]:
                                dd = abs(P[i]["ovr"] - P[j]["ovr"])
                                if dd > gap or (aff and max(P[i]["age"], P[j]["age"]) > YOUTH_AGE):
                                    continue
                                # 상대 팀도 빈칸을 채우는 교환 → OVR 차이 작은 교환 → 그 칸이 주포인 선수 → id 순
                                k = (0 if any(y in Q[b][0] for y in R[a][j]) else 1, dd, R[b][i][0] != x, i, j)
                                if (best is None or k < best[0]) and quota_ok(a, i, j) and quota_ok(b, j, i):
                                    best = (k, b, i, j)
                    if best is None:
                        break
                    _k2, b, i, j = best
                    na = {**{y: v for y, v in R[a].items() if y != j}, i: R[b][i]}
                    nb = {**{y: v for y, v in R[b].items() if y != i}, j: R[a][j]}
                    qa, qb = solve(na, demand(T[a]["f"])), solve(nb, demand(T[b]["f"]))
                    if len(qa[0]) >= len(Q[a][0]) or len(qb[0]) > len(Q[b][0]):
                        reg(b, False)                # 둘 다 빼면 어긋나는 드문 경우 — 이 후보만 버린다
                        sp[b].remove(i)
                        reg(b, True)
                        STATS["swap_reject"] += 1
                        continue
                    reg(a, False)
                    reg(b, False)
                    fi, fj = fee_of(i, a), fee_of(j, b)
                    transfer(i, b, a, SWAP_TYPE, max(0, int(fi) - int(fj)))
                    transfer(j, a, b, SWAP_TYPE_BACK)
                    Q[a], Q[b] = qa, qb
                    sp[a], sp[b] = spare(a), spare(b)
                    reg(a, True)
                    reg(b, True)
                    STATS["swap"] += 1

    if not new_only:
        swaps("lid", SWAP_OVR)
        swaps("cid", SWAP_OVR)
    # 나. 신인(정원이 찬 팀은 남는 후보 1명을 먼저 보낸다)
    rows = []
    name_cache = None
    small = collections.defaultdict(list)
    for t in T:
        if not T[t]["aff"]:
            small[T[t]["cid"]].append(t)
    for a in sorted(T):
        m = T[a]
        for x in list(Q[a][0]):
            if x not in Q[a][0] or x == "GK":
                continue
            if len(R[a]) >= SQUAD_CAP:
                if new_only:
                    continue
                best = None
                for j in sorted(spare(a), key=lambda i: (P[i]["ovr"], i)):
                    for b in small[m["cid"]]:
                        if b == a or len(R[b]) >= SQUAD_CAP - 1 or not quota_ok(b, j):
                            continue
                        avg = sum(P[i]["ovr"] for i in R[b]) / max(1, len(R[b]))
                        k = (abs(avg - P[j]["ovr"]), len(R[b]), b)
                        if best is None or k < best[0]:
                            best = (k, b, j)
                    if best:
                        break
                if best is None or best[0][0] > 8:
                    STATS["full_no_move"] += 1
                    continue
                transfer(best[2], a, best[1], MOVE_TYPE)
                for t in (a, best[1]):
                    Q[t] = solve(R[t], demand(T[t]["f"]))
                STATS["move"] += 1
            if name_cache is None:
                name_cache = AL._build_name_cache(c)
            g = get_country_league_grade(m["cn"])
            live = [(i, P[i]["pos"], P[i]["ovr"]) for i in sorted(R[a]) if i > 0]
            got = AL._gen_topup_rows(c, a, m["tier"], m["cn"], m["cont"], m["name"], g, 1, {a: live}, name_cache, year,
                                     m["cn"] in COUNTRY_LEAGUE_OVR_OVERRIDE, foreign_ct0=max(0, m["fct"]),
                                     src_tag="squad_depth", formation=m["f"],
                                     held_positions=[(P[i]["pos"], P[i]["sub"]) for i in sorted(R[a]) if i > 0], force_cell=x)
            if not got or x not in accepts(got[0][2]):
                STATS["new_fail"] += 1
                continue
            rows.append(got[0])
            nid = -1000 - len(rows)                  # 임시 id(이 함수 안에서만)
            P[nid] = {"pos": got[0][2], "sub": None, "ovr": got[0][18], "age": got[0][19], "fix": True, "moved": True, "nat": got[0][21],
                      "cend": 0, "name": ""}
            R[a][nid] = accepts(got[0][2])
            m["fct"] += foreign(nid, a)
            Q[a] = solve(R[a], demand(m["f"]))
            STATS["new"] += 1
    full = {a for a in T if Q[a][0] and len(R[a]) >= SQUAD_CAP}
    if full and not new_only:
        swaps("cid", SWAP_OVR_WIDE, full)
        loose[0] = True
        swaps("cid", SWAP_OVR_WIDE, full)
        swaps("cont", SWAP_OVR, full)
    if upd:
        c.executemany("UPDATE ai_players SET team_id=?, contract_end_year=?, last_transfer_year=?, salary=? WHERE id=?", upd)
        c.executemany("INSERT INTO ai_transfer_log(season, year, player_id, player_name, player_position, player_age, "
                      "player_ovr, from_team_id, to_team_id, from_team_prestige, to_team_prestige, from_team_avg_ovr, "
                      "to_team_avg_ovr, transfer_type, is_mid_season, player_role, fee, is_loan, loan_return_year, "
                      "salary, contract_end_year) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", log)
    for r in rows:
        AL._ledger_insert_row(c, r)
    if rows:
        from database import assign_missing_feet
        assign_missing_feet(c)
    STATS["left"] = sum(1 for t in T if Q[t][0])
    STATS["left_cells"] = sum(len(Q[t][0]) for t in T)
    return dict(STATS)