# league_regions.py — 권역(동부·서부) 리그: 권역 배정 · 34경기 일정 · MLS컵 플레이오프
#
# [2026-12-22 신설, 신민용 확정: "동부·서부 둘 다 같은 미국 1부"]
#   · 리그는 leagues 표 한 줄 그대로다 → 오퍼(같은 리그 판정)·연봉·이적·승강 코드는 손대지 않는다.
#   · 어느 나라 몇 부가 권역 리그인지와 팀 위치는 data/leagues.py LEAGUE_REGIONS.
#   · 권역 배정: 매 시즌 일정을 만들 때 그 리그 팀을 동 → 서로 줄 세워 반씩(15·15) → league_team_regions에 저장.
#   · 일정(팀당 34경기): 같은 권역 홈·원정 28 + 다른 권역 6(상대 6팀 모두 다름, 홈 3·원정 3). 정규 시즌은 REG_END_DAY(37주)에 끝난다.
#   · MLS컵 플레이오프(38~43주): 권역별 상위 9팀. 와일드카드(8위-9위) 단판 → 1라운드 3전 2선승(1·3차전 상위 시드 홈)
#     → 권역 준결승 → 권역 결승 → MLS컵(정규 시즌 성적 좋은 쪽 홈). 1라운드는 연장 없이 바로 승부차기, 나머지는 연장 후 승부차기.
#     경기는 승강 PO와 같은 표(po_tournaments·po_matches)에 넣어 내 경기·일정 충돌 회피·경기 상세를 그대로 쓴다.
#     승강 PO와 섞이지 않게 rule_id = MLS_RULE_ID, 리그 id 칸은 0(어느 리그인지는 league_playoffs 표).
#   · 최종 순위: 플레이오프가 끝나면 MLS컵 우승팀이 1위, 나머지는 정규 시즌 순위 그대로(champion_first).
#     "1위 = 우승"으로 보는 곳(우승 기록·슈퍼컵·개인상·파워랭킹)이 전부 이 순위를 쓴다.
#   · 클럽 대항전 출전권: MLS컵 우승팀 → 권역 1위끼리 → 2위끼리 …(qualification_order).
import json
import random

MLS_RULE_ID = "MLS_CUP"
COMP_LABEL = "MLS컵 플레이오프"
GAMES_PER_TEAM = 34
H1_ROUNDS = 23            # 34라운드 중 상반기에 치르는 라운드(24팀 왕복 리그의 상반기 23라운드와 같은 밀도)
REG_END_DAY = 259         # 정규 시즌 마지막 날 = 37주 끝
PLAYOFF_START_WEEK = 37   # 이 주 마지막 날(정규 시즌이 다 끝났으면) 대진을 만든다
SEEDS_PER_REGION = 9

# 라운드별 경기일 창(하한, 상한). 창 안에서 양 팀 다른 경기(국내컵 등)와 2일 이상 떨어진 날을 고른다.
_WINDOWS = {"WC": (261, 264), ("R1", 1): (266, 269), ("R1", 2): (271, 274), ("R1", 3): (276, 279),
            "CSF": (281, 285), "CF": (288, 292), "CUP": (295, 299)}
STAGE_KO = {"WC": "와일드카드", "R1": "1라운드", "CSF": "권역 준결승", "CF": "권역 결승", "CUP": "MLS컵 결승"}
STAGE_ORDER = {"와일드카드": 0, "1라운드": 1, "권역 준결승": 2, "권역 결승": 3, "MLS컵 결승": 4}
# 1라운드 대진(시드 번호, 0 = 와일드카드 승자). 이웃한 두 대진의 승자끼리 권역 준결승에서 만난다.
_R1_PAIRS = ((1, 0), (4, 5), (2, 7), (3, 6))

DAY_LOG = []              # 2일 간격을 못 지킨 플레이오프 경기 기록(검증용)
_CFG_CACHE = {}
_CLOSED_CACHE = {}


# ── 설정·표 ───────────────────────────────────────────────────────────────────────────────────────────
def ensure_tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS league_team_regions(
        league_id INTEGER, season INTEGER, team_id INTEGER, region INTEGER,
        PRIMARY KEY(league_id, season, team_id))""")
    c.execute("""CREATE TABLE IF NOT EXISTS league_playoffs(
        league_id INTEGER, season INTEGER, year INTEGER, tournament_id INTEGER,
        seeds TEXT DEFAULT '{}', champion_id INTEGER DEFAULT 0, runner_up_id INTEGER DEFAULT 0,
        PRIMARY KEY(league_id, season))""")


def _conn():
    from database import get_conn
    return get_conn()


def configs(conn=None):
    """{league_id: 설정} — 권역을 쓰는 리그. 리그 id는 세이브마다 같은 순서로 만들어지지만 DB 파일별로 한 번씩만 읽는다."""
    import database as _db
    key = getattr(_db, "DB_PATH", None)
    hit = _CFG_CACHE.get(key)
    if hit is not None:
        return hit
    from data.leagues import LEAGUE_REGIONS
    conn = conn or _conn()
    out = {}
    for cname, cfg in LEAGUE_REGIONS.items():
        for tier, t in cfg["tiers"].items():
            for r in conn.execute("SELECT l.id FROM leagues l JOIN countries cn ON cn.id=l.country_id "
                                  "WHERE cn.name=? AND l.tier=?", (cname, tier)).fetchall():
                out[int(r[0])] = dict(t, labels=cfg["labels"], position=cfg["position"])
    if out:                       # 리그를 만들기 전(새 세이브 준비 중)이면 비어 있으니 기억하지 않는다
        _CFG_CACHE[key] = out
    return out


def config(league_id, conn=None):
    try:
        return configs(conn).get(int(league_id or 0))
    except Exception:
        return None


def closed_boundaries(conn=None):
    """{(country_id, 위쪽 부수)} — 승강이 없는 경계(data/leagues.py LEAGUE_CLOSED). DB 파일별로 한 번만 읽는다."""
    import database as _db
    key = getattr(_db, "DB_PATH", None)
    hit = _CLOSED_CACHE.get(key)
    if hit is not None:
        return hit
    from data.leagues import LEAGUE_CLOSED
    own = conn is None
    conn = conn or _conn()
    try:
        ids = {r[1]: int(r[0]) for r in conn.execute("SELECT id, name FROM countries").fetchall()}
    finally:
        if own:
            conn.close()
    out = frozenset((ids[n], int(t)) for n, tiers in LEAGUE_CLOSED.items() if n in ids for t in tiers)
    if ids:                       # 나라 표를 만들기 전이면 기억하지 않는다
        _CLOSED_CACHE[key] = out
    return out


def is_closed(country_id, upper_tier, conn=None):
    """그 나라의 upper_tier부와 (upper_tier+1)부 사이에 승강이 없는가."""
    return (country_id, upper_tier) in closed_boundaries(conn)


def full_matches(league_id, n):
    """권역 일정을 쓰는 리그면 팀당 정규 시즌 경기 수(34), 아니면 None(기존 공식 사용)."""
    cfg = config(league_id)
    return GAMES_PER_TEAM if cfg and int(n) == cfg["teams"] else None


# ── 권역 배정 ─────────────────────────────────────────────────────────────────────────────────────────
def split_regions(cfg, teams):
    """teams = [(팀 id, 이름)] → {팀 id: 0(동)·1(서)}. 동 → 서로 줄 세워 반씩."""
    pos = cfg["position"]
    vals = sorted(pos.values())
    mid = vals[len(vals) // 2]                       # 위치 자료에 없는 이름이면 가운데로 본다
    order = sorted(teams, key=lambda t: (-pos.get(t[1], mid), t[0]))
    half = (len(order) + 1) // 2
    return {tid: (0 if i < half else 1) for i, (tid, _n) in enumerate(order)}


def regions_of(league_id, season, conn=None):
    """그 시즌 권역 {팀 id: 0·1}. 권역 일정으로 치르지 않은 시즌이면 {}."""
    if not config(league_id, conn):
        return {}
    try:
        return {int(r[0]): int(r[1]) for r in (conn or _conn()).execute(
            "SELECT team_id, region FROM league_team_regions WHERE league_id=? AND season=?", (league_id, season))}
    except Exception:
        return {}


def region_label(league_id, region):
    cfg = config(league_id)
    return cfg["labels"][region] if cfg and region in (0, 1) else ""


def assign_regions(conn, league_id, season, tids):
    """일정을 만들기 직전에 부른다. 이미 같은 팀 구성으로 정해져 있으면 그대로."""
    cfg = config(league_id, conn)
    cur = regions_of(league_id, season, conn)
    if set(cur) == set(tids):
        return cur
    ph = ",".join("?" * len(tids))
    teams = [(int(r[0]), r[1]) for r in conn.execute(f"SELECT id, name FROM teams WHERE id IN ({ph})", list(tids))]
    out = split_regions(cfg, teams)
    conn.execute("DELETE FROM league_team_regions WHERE league_id=? AND season=?", (league_id, season))
    conn.executemany("INSERT INTO league_team_regions(league_id, season, team_id, region) VALUES(?,?,?,?)",
                     [(league_id, season, t, r) for t, r in out.items()])
    return out


# ── 34경기 일정 ───────────────────────────────────────────────────────────────────────────────────────
def conference_rounds(half=15):
    """자리 번호(0~14 동부, 15~29 서부) 기준 34라운드 [[(홈, 원정), ...15경기], ...]. 모든 팀이 매 라운드 한 경기.
    권역 안 15팀 풀리그는 라운드마다 한 팀이 쉬므로, 동부에서 쉬는 팀과 서부에서 쉬는 팀을 붙인다(30라운드에 팀당 2경기) +
    권역 간 라운드 4개 = 권역 간 6경기."""
    from constants import generate_round_robin
    base = [[(h, a) for h, a in r if h < half and a < half] for r in generate_round_robin(half)]
    bye = [(set(range(half)) - {x for m in r for x in m}).pop() for r in base]
    # 홈·원정: 상대마다 1차전 홈을 (차이가 홀수면 앞 번호) 규칙으로 정해 팀별 홈 수가 고르게, 2차전은 반대
    def _side(h, a):
        lo, hi = min(h, a), max(h, a)
        return (lo, hi) if (hi - lo) % 2 else (hi, lo)
    out = []
    for leg in (0, 1):
        for i, r in enumerate(base):
            j = (i + (half // 2 if leg else 0)) % half
            ms = []
            for off, src in ((0, r), (half, base[j])):
                for h, a in src:
                    x, y = _side(h, a)
                    ms.append((x + off, y + off) if not leg else (y + off, x + off))
            e, w = bye[i], bye[j] + half
            ms.append((e, w) if not leg else (w, e))
            out.append(ms)
    used = {(min(m), max(m)) for r in out for m in r if (m[0] < half) != (m[1] < half)}
    cross = []
    for k in range(4):
        s = next(s for s in range(half) if all((i, (i + s) % half + half) not in used for i in range(half)))
        rd = [(i, (i + s) % half + half) for i in range(half)]
        used.update(rd)
        cross.append(rd if k % 2 == 0 else [(b, a) for a, b in rd])
    # 권역 간 라운드 4개를 시즌에 고르게(7·15번째는 상반기, 26·31번째는 하반기) — 마지막 라운드는 권역 안 경기
    for at, rd in zip((6, 14, 25, 30), cross):
        out.insert(at, rd)
    return out


def schedule_plan(league_id, n):
    """일정 생성에 쓰는 묶음(권역 리그가 아니면 None): rounds, split(상반기 라운드 수), end_day."""
    if full_matches(league_id, n) is None:
        return None
    return {"rounds": conference_rounds(n // 2), "split": H1_ROUNDS, "end_day": REG_END_DAY}


def plan_windows(plan, windows, week_weights, year):
    """시즌 창(가상일)의 하반기 끝을 정규 시즌 마지막 날로 당긴다."""
    from constants import club_virtual_day
    end = club_virtual_day(plan["end_day"], week_weights, year)
    return [(a, b, c, min(d, end)) for a, b, c, d in windows]


def order_tids(league_id, season, tids):
    """팀을 자리 번호 순서로(앞 절반 동부, 뒤 절반 서부). 권역 안 자리는 시즌마다 섞는다 — 전용 난수라 다른 추첨에 영향 없음."""
    reg = assign_regions(_conn(), league_id, season, tids)
    rng = random.Random(f"regions:{league_id}:{season}")
    out = []
    for g in (0, 1):
        side = sorted(t for t in tids if reg[t] == g)
        rng.shuffle(side)
        out += side
    return out


# ── 최종 순위(MLS컵 우승팀 = 1위) ─────────────────────────────────────────────────────────────────────
def champion_id(league_id, season=None, year=None, conn=None):
    """그 시즌(또는 연도) 플레이오프 우승팀 id. 권역 리그가 아니거나 아직 안 정해졌으면 None."""
    if not config(league_id, conn):
        return None
    col, val = ("season", season) if season is not None else ("year", year)
    try:
        r = (conn or _conn()).execute(f"SELECT champion_id FROM league_playoffs WHERE league_id=? AND {col}=?",
                                      (league_id, val)).fetchone()
    except Exception:
        return None
    return int(r[0]) if r and r[0] else None


def champion_first(league_id, rows, key, season=None, year=None, conn=None):
    """순위 순으로 정렬된 rows에서 우승팀을 맨 앞으로(나머지 순서 그대로). key(행) = 팀 id."""
    ch = champion_id(league_id, season=season, year=year, conn=conn)
    if not ch:
        return rows
    i = next((i for i, r in enumerate(rows) if key(r) == ch), 0)
    return rows if i == 0 else [rows[i], *rows[:i], *rows[i + 1:]]


def qualification_order(league_id, rows, season, conn=None):
    """[2026-12-22 신민용 확정] 클럽 대항전 출전권을 주는 순서 — 권역 리그 전용, 아니면 rows 그대로.
    MLS컵 우승팀 → 권역 1위끼리 → 2위끼리 → 3위끼리 …(같은 등수끼리는 승점 → 득실 → 득점이 좋은 팀 먼저).
    우승팀이 권역 순위로도 자격이 있으면 그 자리는 다음 순서 팀에게 간다(권역 등수를 다시 매기지는 않는다).
    시즌 중(우승팀 미정)이면 권역 1위부터. 1년차(season<1)는 가상 순위(rows 순서)를 권역으로 나눠 같은 순서로."""
    cfg = config(league_id, conn)
    if not cfg:
        return rows
    if season < 1:
        srt, reg = list(rows), split_regions(cfg, [(r["id"], r["name"]) for r in rows])
    else:
        srt, reg = sorted(rows, key=lambda r: (-r["pts"], -r["gd"], -r["goals_for"])), regions_of(league_id, season, conn)
    if not reg:                   # 권역 없이 치른 예전 시즌
        return rows
    seen, place = {}, {}
    for r in srt:
        g = reg.get(r["id"])
        seen[g] = place[r["id"]] = seen.get(g, 0) + 1
    ch = champion_id(league_id, season=season, conn=conn)
    return sorted(srt, key=lambda r: (r["id"] != ch, place[r["id"]]))     # 안정 정렬 — 같은 등수는 성적순


def champion_undecided(league_id, season, conn=None):
    """권역 일정으로 치르는 시즌인데 MLS컵 우승팀이 아직 안 정해졌는가 — 이때 정규 시즌 1위를 우승으로 치지 않는다."""
    return bool(regions_of(league_id, season, conn)) and champion_id(league_id, season=season, conn=conn) is None


def region_tables(league_id, rows, season, conn=None):
    """화면용: 순위표 행을 권역별 정규 시즌 순위(승점 → 득실 → 득점)로 나눈다 → [(권역 이름, 행들), ...]. 권역 시즌이 아니면 []."""
    reg = regions_of(league_id, season, conn)
    if not reg:
        return []
    srt = sorted(rows, key=lambda r: (-r["pts"], -r["gd"], -r["goals_for"]))
    return [(region_label(league_id, g), [r for r in srt if reg.get(r["id"]) == g]) for g in (0, 1)]


def region_place(league_id, team_id, rows, season, conn=None):
    """화면용: 그 팀의 권역 순위 (권역 이름, 순위, 권역 팀 수, 공동 순위인가). 권역 시즌이 아니거나 그 팀이 없으면 None."""
    for nm, rs in region_tables(league_id, rows, season, conn):
        for i, r in enumerate(rs):
            if r["id"] == team_id:
                k = lambda x: (x["pts"], x["gd"], x["goals_for"])
                return nm, i + 1, len(rs), bool(i and k(rs[i - 1]) == k(r))
    return None


# ── MLS컵 플레이오프 ──────────────────────────────────────────────────────────────────────────────────
def _key(stage, region, slot=0, game=1):
    return f"{stage}|{region}|{slot}|{game}"


def parse_key(match_key):
    """"R1|0|2|3" → ("R1", 권역 0, 대진 2, 3차전). 플레이오프 경기 키가 아니면 None."""
    p = str(match_key or "").split("|")
    return (p[0], int(p[1]), int(p[2]), int(p[3])) if len(p) == 4 else None


def stage_label(match_key, labels=("동부", "서부")):
    k = parse_key(match_key)
    if not k:
        return None
    st, reg, _slot, game = k
    if st == "CUP":
        return STAGE_KO[st]
    if st in ("CSF", "CF"):
        return f"{labels[reg]} {'준결승' if st == 'CSF' else '결승'}"
    return f"{labels[reg]} {STAGE_KO[st]}" + (f" {game}차전" if st == "R1" else "")


def is_playoff(conn, tournament_id):
    r = conn.execute("SELECT rule_id FROM po_tournaments WHERE id=?", (tournament_id,)).fetchone()
    return bool(r) and r[0] == MLS_RULE_ID


def comp_label(conn, tournament_id):
    return COMP_LABEL if is_playoff(conn, tournament_id) else "승강 플레이오프"


def history_label(info):
    """커리어 기록(po_history.competition)용 — "MLS컵 1라운드 2차전" 등. 승강 플레이오프면 빈칸."""
    if info.get("league_name") != COMP_LABEL:
        return ""
    s = info.get("stage_ko") or ""
    for g in ("동부 ", "서부 "):
        s = s.replace(g, "" if "라운드" in s or "와일드" in s else "권역 ")
    return s if s.startswith("MLS컵") else f"MLS컵 {s}"


def has_extra_time(match_key):
    """1라운드(3전 2선승)만 연장 없이 바로 승부차기."""
    k = parse_key(match_key)
    return not (k and k[0] == "R1")


def _pick_day(conn, year, window, teams, after, tag):
    """창 안에서 두 팀의 다른 경기와 2일 이상 떨어진 가장 이른 날(3일 이상이면 우선). 없으면 가장 덜 붙는 날 + 기록."""
    from constants import MIN_MATCH_DAY_GAP, day_to_week, is_club_blackout_day
    from competition.competition_common import club_busy_days
    after = min(after, 297)                          # 시즌 마감(300일) 전날까지
    lo = max(window[0], after + 2)
    hi = max(window[1], lo)
    busy = club_busy_days(conn, year, day_to_week((lo + hi) // 2), teams, span=1)
    days = set().union(*busy.values()) if busy else set()
    best = None
    for d in range(lo, hi + 1):
        if is_club_blackout_day(d, year):
            continue
        gap = min([abs(d - x) for x in days] or [9])
        s = (-min(gap, 3), d)
        if best is None or s < best[0]:
            best = (s, d, gap)
    d, gap = (best[1], best[2]) if best else (lo, 0)
    if gap < MIN_MATCH_DAY_GAP:
        DAY_LOG.append((year, tag, d, gap, tuple(teams)))
    return d


def _add_match(conn, po, stage, region, slot, game, home, away, after):
    k = _key(stage, region, slot, game)
    w = _WINDOWS.get((stage, game)) or _WINDOWS[stage]
    d = _pick_day(conn, po["year"], w, (home, away), after, k)
    my = conn.execute("SELECT my_team_id FROM po_tournaments WHERE id=?", (po["tournament_id"],)).fetchone()
    mt = my[0] if my else 0
    conn.execute("""INSERT INTO po_matches(tournament_id, match_key, day, home_team_id, away_team_id, is_boundary, is_my)
                    VALUES(?,?,?,?,?,0,?)""",
                 (po["tournament_id"], k, d, home, away, 1 if mt and mt in (home, away) else 0))
    return d


def start_if_ready(week, day, season, year):
    """매주 마지막 날 리그 경기 처리 직후 호출 — 정규 시즌이 끝난 권역 리그의 플레이오프를 만든다(한 시즌 한 번)."""
    if week < PLAYOFF_START_WEEK:
        return
    conn = _conn()
    for lid, cfg in configs(conn).items():
        reg = regions_of(lid, season, conn)
        if len(reg) != cfg["teams"]:
            continue
        if conn.execute("SELECT 1 FROM league_playoffs WHERE league_id=? AND season=?", (lid, season)).fetchone():
            continue
        n, left = conn.execute("SELECT COUNT(*), SUM(home_score<0) FROM match_results WHERE league_id=? AND season=?",
                               (lid, season)).fetchone()
        if not n or left:
            continue
        _start(conn, lid, season, year, reg, day)
    conn.commit()


def _start(conn, lid, season, year, reg, day):
    from game_engine import get_league_standings, get_player, add_log
    rows = get_league_standings(lid, season=season, conn=conn)
    overall = [int(r["id"]) for r in rows]
    seeds = {str(g): [t for t in overall if reg.get(t) == g][:SEEDS_PER_REGION] for g in (0, 1)}
    seeds["overall"] = overall
    p = get_player() or {}
    my = int(p.get("current_team_id") or 0)
    mine = my if my in seeds["0"] + seeds["1"] else 0
    tid = conn.execute("""INSERT INTO po_tournaments(year, upper_league_id, lower_league_id, rule_id, status, my_in, my_team_id)
                          VALUES(?,0,0,?,'pending',?,?)""", (year, MLS_RULE_ID, 1 if mine else 0, mine)).lastrowid
    conn.execute("INSERT INTO league_playoffs(league_id, season, year, tournament_id, seeds) VALUES(?,?,?,?,?)",
                 (lid, season, year, tid, json.dumps(seeds)))
    po = {"league_id": lid, "season": season, "year": year, "tournament_id": tid}
    for g in (0, 1):
        s = seeds[str(g)]
        _add_match(conn, po, "WC", g, 0, 1, s[7], s[8], day)
        for slot, (a, b) in enumerate(_R1_PAIRS):
            if b:
                _first_round(conn, po, g, slot, s[a - 1], s[b - 1], day)
    if my in reg:
        r = next(i for i, t in enumerate([t for t in overall if reg[t] == reg[my]], 1) if t == my)
        lab = region_label(lid, reg[my])
        add_log(f"⚖ {year}년 정규 시즌 종료 — {lab} {r}위 · 전체 {overall.index(my) + 1}위  |  "
                + (f"{COMP_LABEL} 진출" if mine else f"{COMP_LABEL} 진출 실패"), "event", year, week_of(day))


def week_of(day):
    from constants import day_to_week
    return day_to_week(day)


def _first_round(conn, po, g, slot, hi, lo, after):
    d1 = _add_match(conn, po, "R1", g, slot, 1, hi, lo, after)
    _add_match(conn, po, "R1", g, slot, 2, lo, hi, d1)


def step(day):
    """process_po_week가 매일 끝에 부른다 — 끝난 경기에 따라 다음 경기를 만들고, 결승이 끝나면 우승팀을 확정한다."""
    from competition.promotion_playoff_engine import _winner_of
    conn = _conn()
    pos = [dict(r) for r in conn.execute(
        "SELECT p.* FROM league_playoffs p JOIN po_tournaments t ON t.id=p.tournament_id "
        "WHERE p.champion_id=0 AND t.status!='done'").fetchall()]
    for po in pos:
        ms = {m["match_key"]: dict(m) for m in conn.execute(
            "SELECT * FROM po_matches WHERE tournament_id=?", (po["tournament_id"],)).fetchall()}
        seeds = json.loads(po["seeds"])
        rank = {t: i for i, t in enumerate(seeds["overall"])}

        def win(*k):
            m = ms.get(_key(*k))
            return _winner_of(m) if m and m["home_score"] >= 0 else None

        def day_of(*k):
            m = ms.get(_key(*k))
            return m["day"] if m else 0

        def add(stage, g, slot, a, b, after, by_region=True):
            order = [t for t in seeds[str(g)]] if by_region else None
            h, w = sorted((a, b), key=(order.index if order else rank.get))
            _add_match(conn, po, stage, g, slot, 1, h, w, max(after, day))

        for g in (0, 1):
            s = seeds[str(g)]
            wc = win("WC", g)
            if wc and _key("R1", g, 0, 1) not in ms:
                _first_round(conn, po, g, 0, s[0], wc, max(day_of("WC", g), day))
            r1 = []
            for slot in range(4):
                w1, w2, w3 = (win("R1", g, slot, n) for n in (1, 2, 3))
                if w1 and w2 and w1 != w2 and _key("R1", g, slot, 3) not in ms:
                    m1 = ms[_key("R1", g, slot, 1)]
                    _add_match(conn, po, "R1", g, slot, 3, m1["home_team_id"], m1["away_team_id"],
                               max(day_of("R1", g, slot, 2), day))
                r1.append(w1 if w1 and w1 == w2 else w3)
            for slot in (0, 1):
                a, b = r1[slot * 2], r1[slot * 2 + 1]
                if a and b and _key("CSF", g, slot) not in ms:
                    add("CSF", g, slot, a, b, day)
            a, b = win("CSF", g, 0), win("CSF", g, 1)
            if a and b and _key("CF", g) not in ms:
                add("CF", g, 0, a, b, day)
        a, b = win("CF", 0), win("CF", 1)
        if a and b and _key("CUP", 0) not in ms:
            add("CUP", 0, 0, a, b, day, by_region=False)
        ch = win("CUP", 0)
        if ch:
            _finish(conn, po, ms[_key("CUP", 0)], ch, day)
    conn.commit()


def _finish(conn, po, final, champ, day):
    ru = final["away_team_id"] if champ == final["home_team_id"] else final["home_team_id"]
    conn.execute("UPDATE league_playoffs SET champion_id=?, runner_up_id=? WHERE league_id=? AND season=?",
                 (champ, ru, po["league_id"], po["season"]))
    conn.execute("UPDATE po_tournaments SET status='done' WHERE id=?", (po["tournament_id"],))
    from game_engine import get_player, add_log
    my = int((get_player() or {}).get("current_team_id") or 0)
    if my and my in regions_of(po["league_id"], po["season"], conn):
        nm = conn.execute("SELECT name FROM teams WHERE id=?", (champ,)).fetchone()
        add_log(f"🏆 {po['year']}년 MLS컵 우승: {nm[0] if nm else '?'}", "event", po["year"], week_of(day))


def finish_all(week, day):
    """시즌 마감(300일) 직전 안전망 — 날짜가 밀려 아직 안 끝난 플레이오프가 있으면 여기서 끝까지 치른다."""
    from competition.promotion_playoff_engine import process_po_week
    for _ in range(12):
        r = _conn().execute("SELECT 1 FROM league_playoffs p JOIN po_tournaments t ON t.id=p.tournament_id "
                            "WHERE p.champion_id=0 AND t.status!='done' LIMIT 1").fetchone()
        if not r:
            return
        process_po_week(week, day=9999)


def bracket_matches(conn, tournament_id, my_team_id=0):
    """일정 창 대진표용 — ui.bracket_widget.build_rounds_from_matches 형식. 1라운드(3전 2선승)는 대진 하나로 묶어 승수로 보여준다.
    아직 안 만들어진 대진은 "미정"."""
    from competition.promotion_playoff_engine import _winner_of
    ms = {m["match_key"]: dict(m) for m in conn.execute(
        "SELECT * FROM po_matches WHERE tournament_id=?", (tournament_id,)).fetchall()}
    r = conn.execute("SELECT seeds FROM league_playoffs WHERE tournament_id=?", (tournament_id,)).fetchone()
    seeds = json.loads(r[0]) if r else {}
    names = {t[0]: t[1] for t in conn.execute("SELECT id, name FROM teams")}
    out = []

    def row(stage, week, h, a, hs, as_, win, pso=""):
        out.append({"stage": stage, "week": week, "home": names.get(h, "미정"), "away": names.get(a, "미정"),
                    "home_flag": "", "away_flag": "", "hs": hs, "as_": as_, "winner": names.get(win, "") if win else "",
                    "pso": pso, "my_side": "home" if h and h == my_team_id else "away" if a and a == my_team_id else None})

    def single(stage, name, g, slot=0):
        m = ms.get(_key(stage, g, slot))
        wk = week_of((_WINDOWS[stage][0]))
        if not m:
            return row(name, wk, 0, 0, -1, -1, 0)
        done = m["home_score"] >= 0
        row(name, week_of(m["day"]), m["home_team_id"], m["away_team_id"], m["home_score"] if done else -1,
            m["away_score"] if done else -1, _winner_of(m) if done else 0, m["pso_score"] if m["pso_winner"] else "")

    for g in (0, 1):
        single("WC", "와일드카드", g)
    for g in (0, 1):
        for slot, (hi, _lo) in enumerate(_R1_PAIRS):
            gs = [ms[k] for k in (_key("R1", g, slot, n) for n in (1, 2, 3)) if k in ms]
            top = (seeds.get(str(g)) or [0] * 9)[hi - 1]
            if not gs:
                row("1라운드", week_of(_WINDOWS[("R1", 1)][0]), top, 0, -1, -1, 0)
                continue
            h, a = gs[0]["home_team_id"], gs[0]["away_team_id"]
            won = [_winner_of(m) for m in gs if m["home_score"] >= 0]
            wh, wa = won.count(h), won.count(a)
            row("1라운드", week_of(gs[0]["day"]), h, a, wh if won else -1, wa if won else -1,
                h if wh == 2 else a if wa == 2 else 0)
    for g in (0, 1):
        for slot in (0, 1):
            single("CSF", "권역 준결승", g, slot)
    for g in (0, 1):
        single("CF", "권역 결승", g)
    single("CUP", "MLS컵 결승", 0)
    return out


# ── 화면용 조회 — 세계 축구 기록실 컵대회 검색 "그 외" (world_browser.OTHER_CUPS) ─────────────────────────────
CUP_NAME = "MLS컵"


def cup_history(country_id):
    """[2026-12-22 신민용 확정: "MLS컵은 카라바오컵이랑 같이 컵대회 검색 그 외에"] 우승팀이 정해진 MLS컵 — 최신 연도부터.
    반환 행은 world_browser.get_carabao_history와 같은 칸(3·4위전이 없어 권역 결승에서 진 두 팀이 4강, 전부 1부라 부수 없음)."""
    from competition.promotion_playoff_engine import _winner_of
    conn = _conn()
    try:
        lids = [r[0] for r in conn.execute("SELECT id FROM leagues WHERE country_id=?", (country_id,)) if config(r[0], conn)]
        out = []
        for lid in lids:
            for tid, year, seeds, ch, ru in conn.execute(
                    "SELECT tournament_id, year, seeds, champion_id, runner_up_id FROM league_playoffs "
                    "WHERE league_id=? AND champion_id>0", (lid,)).fetchall():
                semis = []
                for m in conn.execute("SELECT * FROM po_matches WHERE tournament_id=? AND match_key LIKE 'CF|%' "
                                      "AND home_score>=0 ORDER BY match_key", (tid,)).fetchall():
                    m = dict(m)
                    semis.append(m["away_team_id"] if _winner_of(m) == m["home_team_id"] else m["home_team_id"])
                sd = json.loads(seeds or "{}")
                ids = [ch, ru, *(semis + [0, 0])[:2]]
                nm = {t[0]: t[1] for t in conn.execute(
                    f"SELECT id, name FROM teams WHERE id IN ({','.join('?' * len(ids))})", ids)}
                w, r2, s1, s2 = (nm.get(t, "?") if t else "-" for t in ids)
                out.append({"id": tid, "year": year, "name": CUP_NAME,
                            "n_teams": sum(len(sd.get(g) or []) for g in ("0", "1")),
                            "winner": w, "runner_up": r2, "semi1": s1, "semi2": s2})
        return sorted(out, key=lambda r: -r["year"])
    except Exception:         # 플레이오프 표가 아직 없는 세이브
        return []
    finally:
        conn.close()


# 순위표 "MLS컵" 칸 — 그 팀이 진 라운드(1라운드는 16팀, 준결승은 8팀, 권역 결승은 4팀이 뛴다)
_OUT_KO = {"WC": "와일드카드", "R1": "16강", "CSF": "8강", "CF": "4강", "CUP": "준우승"}


def cup_results(league_id, season):
    """[2026-12-22 신민용 요청: "MLS컵 나갔으면 순위표에 표시해주면"] {팀 id: "우승"·"준우승"·"4강"·"8강"·"16강"·"와일드카드"}.
    진출했는데 아직 안 떨어진 팀은 "진행 중". 못 나간 팀은 없음. 권역 리그가 아니거나 플레이오프 전이면 {}."""
    if not config(league_id):
        return {}
    from competition.promotion_playoff_engine import _winner_of
    conn = _conn()
    try:
        r = conn.execute("SELECT tournament_id, seeds, champion_id FROM league_playoffs WHERE league_id=? AND season=?",
                         (league_id, season)).fetchone()
        if not r:
            return {}
        ms = [dict(m) for m in conn.execute("SELECT * FROM po_matches WHERE tournament_id=? AND home_score>=0", (r[0],))]
    except Exception:
        return {}
    finally:
        conn.close()
    sd = json.loads(r[1] or "{}")
    out = {t: "진행 중" for g in ("0", "1") for t in (sd.get(g) or [])}
    need = {"R1": 2}                               # 1라운드만 3전 2선승 — 나머지는 한 번 지면 끝
    lost = {}
    for m in ms:
        st = parse_key(m["match_key"])[0]
        w = _winner_of(m)
        loser = m["away_team_id"] if w == m["home_team_id"] else m["home_team_id"]
        lost[(st, loser)] = lost.get((st, loser), 0) + 1
    for (st, t), n in lost.items():
        if n >= need.get(st, 1):
            out[t] = _OUT_KO[st]
    if r[2]:
        out[r[2]] = "우승"
    return out


def cup_detail(tournament_id):
    """MLS컵 한 대회의 라운드별 대진(치른 경기만) — ui TournamentDetailDialog 형식. note = 권역·몇 차전."""
    conn = _conn()
    try:
        r = conn.execute("SELECT league_id FROM league_playoffs WHERE tournament_id=?", (tournament_id,)).fetchone()
        labels = (config(r[0], conn) or {}).get("labels", ("동부", "서부")) if r else ("동부", "서부")
        ms = [dict(m) for m in conn.execute(
            "SELECT * FROM po_matches WHERE tournament_id=? AND home_score>=0", (tournament_id,)).fetchall()]
        names = {t[0]: t[1] for t in conn.execute("SELECT id, name FROM teams")} if ms else {}
    finally:
        conn.close()
    ko = []
    for st, title in STAGE_KO.items():        # 와일드카드 → 1라운드 → 권역 준결승 → 권역 결승 → MLS컵 결승
        rows = []
        for m in sorted((m for m in ms if parse_key(m["match_key"])[0] == st), key=lambda m: parse_key(m["match_key"])[1:]):
            _s, reg, _slot, game = parse_key(m["match_key"])
            rows.append({"home_info": {"team_name": names.get(m["home_team_id"], "?"), "flag": "", "team_id": m["home_team_id"]},
                         "away_info": {"team_name": names.get(m["away_team_id"], "?"), "flag": "", "team_id": m["away_team_id"]},
                         "home_score": m["home_score"], "away_score": m["away_score"],
                         "pso_winner": m["pso_winner"], "pso_score": m["pso_score"] or "",
                         "note": "" if st == "CUP" else labels[reg] + (f" {game}차전" if st == "R1" else "")})
        if rows:
            ko.append({"stage": st, "stage_ko": title + (" (3전 2선승)" if st == "R1" else ""), "matches": rows})
    return {"groups": {}, "knockout": ko}