# -*- coding: utf-8 -*-
"""[2026-12-23 신설, 신민용 확정] 구단 창설 — 매년 1주차에 낮은 부수에 내 구단을 새로 만든다(화면: founding/club_found_window.py).

흐름
  · 창설 해: 1주차에 나라 → 리그 → 이름 → 창설비(취소·환불 없음). 자리만 산 것이라 '창설 준비 중' — teams.league_id는 비어 있고
    참가할 리그는 teams.join_league_id에 둔다. 경기는 없고 감독(과 그 수석코치) 선임만 된다. 감독 후보·연봉·가격처럼 리그가 필요한
    구단주 화면은 COALESCE(league_id, join_league_id)로 읽는다(다른 팀은 join_league_id가 늘 비어 있어 예전과 같다).
  · [2026-12-23 신민용 확정] 감독이 부임한 해의 다음 해에 참가한다 — 1~43주에 뽑으면 바로 부임해 다음 해, 44~52주에 뽑으면 다음 해
    1주에 부임해 그다음 해. 감독이 없으면 몇 해가 지나도 준비 중이고 AI 감독 시장도 감독을 앉히지 않는다. 참가하기 전에는 다른 구단을
    만들 수 없다.
  · 연도 전환: 이적시장·보충·정원·유스 정리가 끝난 뒤 join_all — 감독이 있는 준비 중 구단의 포메이션을 그 감독 성향으로 정하고
    (_set_formation), league_id를 채우고 그 포메이션에 맞춰 선수 23명(GK 3)을 만든다. 유스팀을 둘 수 있는 부수면 유스팀도 만든다.
  · 창설한 적이 없으면 어디서도 난수를 쓰지 않고 아무것도 바꾸지 않는다.
규칙
  · 만들 수 있는 부수: start_tier. 1팀 늘면 팀당 경기 수가 줄어드는 리그(24팀 리그 등)는 언제나 안 된다. 군 리그도 안 된다.
  · 개수: 1년에 1개(앞서 만든 구단이 참가한 뒤), 나라별 2개, 같은 리그 1개. 전체 소유 한도는 없다. 구단을 팔아도 횟수는 돌아오지 않는다. 산 구단은 세지 않는다.
  · 자격 조건은 없다(창설비만). [2026-12-24 신민용 확정] 한국은 3부(K3)부터 — K리그2 창설 예외는 없앴다. 전에 K리그2에 만든 구단은
    그대로 참가한다.
  · 창설비 = 그 리그 최저가 구단 ÷ PRICE_DIV. 매각은 참가한 시즌부터 3시즌이 끝난 뒤, 매각가 = min(지금 가격 ÷ PRICE_DIV,
    창설비 × 지금 가격 ÷ 첫 시즌 시작 가격) — 만들자마자 팔아 남기는 돈이 없게.
선수단
  · 상위 11명 평균이 그 리그 하위 3분의 1 한가운데가 되게 자리마다 목표 OVR을 정하고, 같은 나라 유스(최대 YOUTH_MAX명, 기존 유스 데뷔 규칙) →
    이번에 계약이 끝나 재계약한 같은 나라 다른 구단 후보(그 재계약 대신 온다, 구단마다 1명) → 새 선수 순서로 채운다."""
import bisect
import collections
import random
import zlib

PRICE_DIV = 1.3
NATION_MAX = 2
SALE_LOCK_SEASONS = 3
SQUAD_SIZE, SQUAD_GK = 23, 3
YOUTH_MAX = 10
SOURCE = "founding"             # ai_players.creation_source
BAD_CHARS = set('<>[]{}|"\\/&')

# [신민용 확정 표] 정해 둔 시작 부수. 나머지 나라는 가장 아래 부(그 부가 1팀 늘면 경기 수가 줄어드는 리그면 한 칸 위).
START_TIER = {"잉글랜드": 6, "스페인": 4, "독일": 4, "프랑스": 4, "이탈리아": 5, "대한민국": 3,
              "도미니카 연방": 2}          # 3부가 전부 산하팀이라 표에서 2부부터
# 1부부터 만들 수 있는 나라 — 1부만 남거나 하위 리그를 없앨 예정인 곳(신민용: "저런 것들은 1부도 만들 수 있게")
FROM_TOP = frozenset(("리히텐슈타인", "몬트세라트", "미국령 사모아", "산마리노", "앵귈라", "영국령 버진아일랜드", "지브롤터",
                      "쿡 제도", "터크스 케이커스 제도"))


def create_tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS club_founding(
        team_id INTEGER PRIMARY KEY, country_id INTEGER, league_id INTEGER, name TEXT, year INTEGER, fee INTEGER,
        join_year INTEGER, joined INTEGER DEFAULT 0, price0 INTEGER, ownership_id INTEGER)""")
    if "join_league_id" not in {r[1] for r in c.execute("PRAGMA table_info(teams)")}:
        c.execute("ALTER TABLE teams ADD COLUMN join_league_id INTEGER")


def _row(conn, team_id):
    r = conn.execute("SELECT country_id, league_id, name, year, fee, join_year, joined, price0, ownership_id FROM club_founding "
                     "WHERE team_id=?", (int(team_id),)).fetchone()
    return dict(zip(("country_id", "league_id", "name", "year", "fee", "join_year", "joined", "price0", "ownership_id"), r)) if r else None


def _mine(conn, team_id):
    """창설한 사람이 아직 갖고 있는 구단이면 창설 기록, 아니면 None(팔았다가 다시 산 구단은 보통 구단처럼 다룬다)."""
    from club import club_owner as CO
    f = _row(conn, team_id)
    o = CO.current_ownership(team_id, conn) if f else None
    return f if o and o["id"] == f["ownership_id"] else None


def waiting(conn):
    """아직 리그에 참가하지 않은 창설 구단 id."""
    return {int(r[0]) for r in conn.execute("SELECT team_id FROM club_founding WHERE joined=0")}


def preparing(team_id, conn):
    """창설 준비 중이면 {"league_id", "league", "tier", "country", "manager"(None 없음 · "seated" 부임함 · "next" 다음 해 1주 부임),
    "year"(참가하는 해 — 감독이 없으면 지금 뽑을 때 참가하는 해)}, 아니면 None."""
    r = conn.execute("""SELECT l.id, l.name, l.tier, cn.name FROM club_founding f JOIN leagues l ON l.id=f.league_id
                        JOIN countries cn ON cn.id=l.country_id WHERE f.team_id=? AND f.joined=0""", (int(team_id),)).fetchone()
    if not r:
        return None
    from club import owner_manager as OM
    from constants import CLUB_SEASON_END_DAY
    year, _week, day = OM._now(conn)
    mgr = "seated" if OM._seat(conn, team_id) else "next" if int(team_id) in OM.pending_orders(conn) else None
    late = mgr == "next" or (mgr is None and day > CLUB_SEASON_END_DAY)
    return dict(zip(("league_id", "league", "tier", "country"), r), manager=mgr, year=year + (2 if late else 1))


_LEAGUE_OVR = {}            # (세이브, 월드, 연도, 주, 리그) → league_ovr


def league_ovr(team_id, conn):
    """준비 중 구단이 참가할 리그의 실제 평균 전력(구단마다 상위 11명 평균 OVR → 그 평균) — 선수단이 없는 동안 감독·수석 후보의 기준.
    준비 중이 아니면 None."""
    r = conn.execute("SELECT league_id FROM club_founding WHERE team_id=? AND joined=0", (int(team_id),)).fetchone()
    if not r:
        return None
    import database
    from club import club_owner as CO
    key = (getattr(database, "DB_PATH", ""), database.get_world_salt()) + tuple(CO._clock(conn)) + (int(r[0]),)
    if key not in _LEAGUE_OVR:
        v = []
        for t in _league_clubs(conn, int(r[0])):
            top = [x[0] for x in conn.execute("SELECT ovr FROM ai_players WHERE team_id=? ORDER BY ovr DESC LIMIT 11", (t,))]
            if len(top) == 11:
                v.append(sum(top) / 11)
        if len(_LEAGUE_OVR) > 64:
            _LEAGUE_OVR.clear()
        _LEAGUE_OVR[key] = sum(v) / len(v) if v else None
    return _LEAGUE_OVR[key]


# ════════════════════════════════════════════════════════════════
# 만들 수 있는 리그
# ════════════════════════════════════════════════════════════════
def _fewer_matches(league_id, n):
    """1팀 늘면 팀당 경기 수가 줄어드는가."""
    from game_engine import _league_team_matches
    return _league_team_matches(league_id, n + 1) < _league_team_matches(league_id, n)


def start_tier(country, leagues):
    """그 나라에서 만들 수 있는 가장 높은 부수. leagues {부수: (리그 id, 팀 수)}."""
    if country in FROM_TOP:
        return 1
    if country in START_TIER:
        return START_TIER[country]
    low = max(leagues)
    return low - 1 if low > 1 and _fewer_matches(*leagues[low]) else low


def open_leagues(conn):
    """만들 수 있는 부수의 리그 전부 — [{league_id, league, tier, n, country_id, country, flag, grade, continent, reason}].
    reason: 지금은 못 만드는 이유(개수 제한 — 돈은 quote에서 본다), 없으면 None. 나라 등급 → 이름 → 부수 순."""
    from club import club_owner as CO
    from constants import MILITARY_COUNTRY
    by = collections.defaultdict(dict)
    info = {}
    for lid, lname, tier, cid, cname, flag, ng, cont, n in conn.execute(
            """SELECT l.id, l.name, l.tier, cn.id, cn.name, cn.flag, cn.grade, cn.continent, COUNT(t.id)
               FROM leagues l JOIN countries cn ON cn.id=l.country_id JOIN teams t ON t.league_id=l.id
               WHERE cn.name<>? GROUP BY l.id""", (MILITARY_COUNTRY,)).fetchall():
        by[cname][int(tier)] = (int(lid), int(n))
        info[int(lid)] = {"league_id": int(lid), "league": lname, "tier": int(tier), "n": int(n), "country_id": int(cid),
                          "country": cname, "flag": flag or "", "grade": CO._grade_of(cname, ng), "continent": cont or ""}
    made = conn.execute("SELECT country_id, league_id FROM club_founding").fetchall()
    per_nation, used = collections.Counter(int(r[0]) for r in made), {int(r[1]) for r in made}
    out = []
    for cname, ls in by.items():
        top = start_tier(cname, ls)
        for tier, (lid, n) in ls.items():
            if tier < top or _fewer_matches(lid, n):
                continue
            d = info[lid]
            d["reason"] = ("이 리그에는 이미 만들었음" if lid in used else
                           f"나라마다 {NATION_MAX}개까지" if per_nation[d["country_id"]] >= NATION_MAX else None)
            out.append(d)
    go = {g: i for i, g in enumerate(("SS", "S", "A", "B", "C", "D", "E", "F"))}
    return sorted(out, key=lambda d: (go.get(d["grade"], 99), d["country"], d["tier"]))


# ════════════════════════════════════════════════════════════════
# 돈
# ════════════════════════════════════════════════════════════════
def _league_clubs(conn, league_id):
    """그 리그 구단 id — 산하팀은 빼고, 산하팀뿐인 리그(페로 제도 4부)면 산하팀으로 잰다."""
    rows = conn.execute("SELECT id, COALESCE(parent_team_id,0) FROM teams WHERE league_id=? ORDER BY id", (league_id,)).fetchall()
    return [int(r[0]) for r in rows if not r[1]] or [int(r[0]) for r in rows]


def cost_steps(league_id, conn):
    """(창설비, 지도자 연봉)을 구단 하나씩 나눠 계산하는 생성기 — 화면이 멈추지 않게 조금씩 돌린다. 끝나면 return 값으로 준다.
    창설비(천원) = 그 리그에서 가장 싼 구단 ÷ PRICE_DIV(잴 구단이 없으면 None), 연봉 = 그 리그 구단들의 한 시즌 감독·코치 연봉 평균."""
    from club import club_owner as CO
    from club import owner_staff as OS
    year, clubs = CO._clock(conn)[0], _league_clubs(conn, league_id)
    p, v = [], []
    for t in clubs:
        p.append(CO.club_price(t, year, conn))
        yield
    p = [x for x in p if x]
    for t in clubs:
        v.append(OS.estimate(t, conn))
        yield
    return max(1, int(round(min(p) / PRICE_DIV))) if p else None, int(round(sum(v) / len(v))) if v else 0


def costs(league_id, conn):
    """cost_steps를 한 번에."""
    g = cost_steps(league_id, conn)
    while True:
        try:
            next(g)
        except StopIteration as e:
            return e.value


def quote(league_id, conn, cost=None):
    """고른 리그의 조건 — {"fee", "assets", "staff"(한 시즌 지도자 연봉 평균),
    "reason"(지금 못 만드는 이유, 없으면 None)}. 없는 리그·막힌 리그면 fee가 None일 수 있다.
    cost: 같은 주에 이미 계산한 costs() 결과(다시 계산하지 않는다)."""
    from club import club_owner as CO
    d = next((x for x in open_leagues(conn) if x["league_id"] == int(league_id)), None)
    out = {"fee": None, "assets": CO._assets(conn), "staff": 0, "reason": None}
    if d is None:
        out["reason"] = "구단을 만들 수 없는 리그"
        return out
    fee, staff = cost or costs(league_id, conn)
    out["fee"] = fee
    if fee is None:
        out["reason"] = "창설비 계산 불가"
        return out
    out["staff"] = staff
    why = d["reason"]
    if not why and out["assets"] < fee:
        why = f"재산 부족 ({CO._fmt(fee - out['assets'])} 모자람)"
    out["reason"] = why
    return out


def sale_block(team_id, conn):
    """직접 만든 구단을 아직 못 파는 이유(팔 수 있거나 산 구단이면 None)."""
    from club import club_owner as CO
    f = _mine(conn, team_id)
    if not f:
        return None
    if not f["joined"]:
        return f"리그에 참가하기 전에는 매각 불가 — 참가한 시즌부터 {SALE_LOCK_SEASONS}시즌 뒤에 가능"
    year, week = CO._clock(conn)
    last = f["join_year"] + SALE_LOCK_SEASONS - 1
    if year > last or (year == last and CO.in_owner_window(week)):
        return None
    return f"직접 만든 구단은 참가한 시즌부터 {SALE_LOCK_SEASONS}시즌 뒤에 매각 가능 ({last}년 {CO.OWNER_WINDOW_WEEKS[0]}주부터)"


def sale_price(team_id, year, conn):
    """팔 때 받는 돈 — 산 구단은 지금 가격 그대로(투자로 산 선수만 낮춰 친다 — club_invest.price_cut). 직접 만든 구단은 min(지금 가격 ÷ PRICE_DIV, 창설비 × 지금 가격 ÷ 첫 시즌
    시작 가격), 준비 중이거나 첫 시즌 가격이 아직 없으면 창설비를 넘지 않는다."""
    from club import club_owner as CO
    f = _mine(conn, team_id)
    if f and not f["joined"]:
        return f["fee"]
    now = CO.club_price(team_id, year, conn)
    if now is not None:
        from club import club_invest
        cut = club_invest.price_cut(conn, team_id, year)
        if cut:
            now = max(CO.CLUB_PRICE_FLOOR, now - cut)
    if not f or now is None:
        return now
    grown = f["fee"] * now / f["price0"] if f["price0"] else f["fee"]
    return int(min(now / PRICE_DIV, grown))


# ════════════════════════════════════════════════════════════════
# 창설
# ════════════════════════════════════════════════════════════════
def _norm(s):
    return "".join((s or "").split()).casefold()


def taken_names(conn):
    """이미 쓰는 구단 이름(원래 이름·바꾼 이름, 띄어쓰기와 대소문자 무시)."""
    return {_norm(r[0]) for r in conn.execute("SELECT name FROM teams UNION ALL SELECT custom_name FROM team_custom_names")}


def name_block(name, conn, taken=None):
    """이 이름을 쓸 수 없는 이유(없으면 None). taken: 미리 읽어 둔 taken_names()."""
    from club.club_owner import CLUB_NAME_MAX
    from data.prestige_clubs import PRESTIGE_TEAMS
    n = _norm(name)
    if not n:
        return "구단 이름을 적어야 함"
    if len(" ".join(name.split())) > CLUB_NAME_MAX:
        return f"이름은 {CLUB_NAME_MAX}자까지"
    if any(ch in BAD_CHARS or not ch.isprintable() for ch in name.strip()):
        return "이름에 쓸 수 없는 글자가 있음"
    if n in (taken_names(conn) if taken is None else taken):
        return "다른 구단이 이미 쓰는 이름"
    if any(_norm(x) == n for lv in PRESTIGE_TEAMS.values() for names in lv.values() for x in names):
        return "명문 구단 이름은 쓸 수 없음"
    return None


def found_block(conn):
    """지금 구단을 만들 수 없는 때인 이유(없으면 None) — 앞서 만든 구단이 참가한 뒤, 1주차에만, 1년에 1개."""
    from club import club_owner as CO
    year, week = CO._clock(conn)
    r = conn.execute("SELECT name FROM club_founding WHERE joined=0 ORDER BY year, team_id LIMIT 1").fetchone()
    if r:
        return f"{r[0]} 준비 중 — 리그에 참가한 뒤에 가능"
    if conn.execute("SELECT 1 FROM club_founding WHERE year=? LIMIT 1", (year,)).fetchone():
        return f"올해는 이미 만들었음 — {year + 1}년 1주차부터 다시 가능"
    return None if week == 1 else "1주차에만 만들 수 있음"


def found_club(league_id, name, conn=None, cost=None, save=True):
    """1주차에 구단을 만든다. {"ok", "reason", "team_id", "fee"} — 실패하면 아무것도 바뀌지 않는다.
    cost: 창설 창이 방금 보여 준 costs() 결과. save: False면 부른 쪽이 화면을 그린 뒤 CO.save_soon()을 부른다(저장이 화면을 잠깐 막는다)."""
    from club import club_owner as CO
    from club import owner_staff
    conn, own = CO._with_conn(conn)
    try:
        year, week = CO._clock(conn)
        name = " ".join((name or "").split())
        why = found_block(conn) or name_block(name, conn)
        if why:
            return CO._fail(why)
        q = quote(league_id, conn, cost)
        if q["reason"]:
            return CO._fail(q["reason"])
        fee, lid = q["fee"], int(league_id)
        cid, tier, lname = conn.execute("SELECT country_id, tier, name FROM leagues WHERE id=?", (lid,)).fetchone()
        form = conn.execute("SELECT formation FROM teams WHERE league_id=? GROUP BY formation ORDER BY COUNT(*) DESC, formation LIMIT 1",
                            (lid,)).fetchone()[0]
        c = conn.cursor()
        try:
            c.execute("INSERT INTO teams(league_id, join_league_id, country_id, name, formation, current_tier, tactic_tendency) "
                      "VALUES(NULL,?,?,?,?,?,'BALANCED')", (lid, cid, name, form, tier))
            tid = int(c.lastrowid)
            oid = CO._take_club(conn, tid, year, week, fee)
            c.execute("INSERT INTO club_founding(team_id, country_id, league_id, name, year, fee, join_year, ownership_id) "
                      "VALUES(?,?,?,?,?,?,?,?)", (tid, cid, lid, name, year, fee, year + 1, oid))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        _drop_caches()
        owner_staff.refresh(conn)
        CO._log(f"🏟️ 구단 창설: {name} — {lname}({tier}부), 감독이 부임한 다음 해부터 참가  -{CO._fmt(fee)}", year, week)
        if save:
            CO.save_soon()
        return {"ok": True, "team_id": tid, "fee": fee}
    finally:
        if own:
            conn.close()


def _drop_caches():
    try:
        from database import _clear_world_browser_caches
        _clear_world_browser_caches()
    except Exception as e:
        print(f"[구단 창설] 기록실 캐시 비우기 실패(다음 갱신 때 맞춰짐): {e}")


def weekly(conn, year, week):
    """매주 끝 — 첫 시즌 1주차에 시작 가격(매각가 기준)을 적는다."""
    if int(week) != 1:
        return
    from club import club_owner as CO
    for (tid,) in conn.execute("SELECT team_id FROM club_founding WHERE joined=1 AND join_year=? AND price0 IS NULL", (int(year),)).fetchall():
        conn.execute("UPDATE club_founding SET price0=? WHERE team_id=?", (CO.club_price(tid, int(year), conn), tid))


def drop_all(c):
    """새 게임 — 지난 판에서 만든 구단과 그 유스팀을 지운다(다른 팀 행은 새 판에서도 그대로 쓰인다)."""
    ids = [int(r[0]) for r in c.execute("SELECT team_id FROM club_founding")]
    if not ids:
        return 0
    ph = ",".join("?" * len(ids))
    gone = ids + [int(r[0]) for r in c.execute(f"SELECT id FROM teams WHERE parent_team_id IN ({ph})", ids)]
    ph = ",".join("?" * len(gone))
    for t, col in (("ai_players", "team_id"), ("team_formation_seed", "team_id"), ("teams", "id")):
        c.execute(f"DELETE FROM {t} WHERE {col} IN ({ph})", gone)
    c.execute("DELETE FROM club_founding")
    return len(ids)


# ════════════════════════════════════════════════════════════════
# 연도 전환 — 참가와 선수단
# ════════════════════════════════════════════════════════════════
def new_teams(c, year):
    """year 시즌 뒤 연도 전환에서 막 참가한 구단 id — 감독 시장이 지난 시즌 순위가 없는 이 팀들을 따로 챙길 때."""
    return [int(r[0]) for r in c.execute("SELECT team_id FROM club_founding WHERE joined=1 AND join_year=? ORDER BY team_id",
                                         (int(year) + 1,))]


def _guarded(c, year, what, fn):
    """창설 구단 처리 하나를 실행한다. 실패하면 그 처리만 되돌리고 로그에 남긴 뒤 0을 준다 — 구단 하나의 오류로 전 세계 연도 전환이 끊기지 않게
    (2014년 사고: 옛 virtual_youth.py와 섞여 유스팀 만들기에서 난 오류가 그 뒤 포메이션·OVR 이력 저장까지 전부 멈췄다)."""
    c.execute("SAVEPOINT club_guard")
    try:
        out = fn()
        c.execute("RELEASE club_guard")
        return out
    except Exception as e:
        import traceback
        c.execute("ROLLBACK TO club_guard")
        c.execute("RELEASE club_guard")
        print(f"[구단 창설] {what} 실패(이 처리만 건너뜀): {e}\n{traceback.format_exc()}")
        try:
            from game_engine import _live_debug, add_log
            _live_debug(f"[구단 창설] {year}년 {what} 실패(이 처리만 건너뜀): {e!r}")
            add_log(f"⚠ 창설 구단 {what} 중 오류(이 처리만 건너뜀): {e}", "event", year, 52)
        except Exception:
            pass
        return 0


def join_all(c, year, pre_cend, log_from):
    """_join_all을 오류가 밖으로 나가지 않게 부른다(실패하면 참가 전 상태 그대로 — 내년에 다시 시도)."""
    return _guarded(c, year, "리그 참가", lambda: _join_all(c, year, pre_cend, log_from))


def _join_all(c, year, pre_cend, log_from):
    """year 시즌이 끝난 뒤 — 감독이 있는 준비 중 구단을 리그에 넣고 선수단을 만든다(감독이 없거나 다음 해 1주에 부임하면 준비를 더 한다).
    반환 참가한 구단 수.
    pre_cend {선수 id: 오프시즌 시작 때 계약 만료 연도}, log_from: 이번 오프시즌 이적 기록이 시작되기 전 마지막 번호."""
    rows = c.execute("SELECT team_id, league_id FROM club_founding WHERE joined=0 AND join_year<=? ORDER BY team_id",
                     (int(year) + 1,)).fetchall()
    from club import owner_manager as OM
    done = set()
    for tid, lid in rows:
        seat = OM._seat(c, tid)              # 지금 감독 — 다음 해 1주 부임은 이 뒤(owner_manager.apply_orders)라 아직 없다
        if not seat:
            continue
        c.execute("SAVEPOINT club_join")
        try:
            n = int(c.execute("SELECT COUNT(*) FROM teams WHERE league_id=?", (lid,)).fetchone()[0])
            low = [r[0] or 0.0 for r in c.execute("SELECT club_strength FROM teams WHERE league_id=? ORDER BY club_strength LIMIT ?",
                                                  (lid, max(1, n // 3)))]
            c.execute("UPDATE teams SET league_id=?, join_league_id=NULL, club_strength=? WHERE id=?",
                      (lid, sum(low) / len(low) if low else 0.0, tid))
            _set_formation(c, int(tid), int(seat[1]), int(year))
            _fill_squad(c, int(tid), int(lid), int(year), pre_cend, int(log_from))
            c.execute("UPDATE club_founding SET joined=1, join_year=? WHERE team_id=?", (int(year) + 1, tid))
            c.execute("RELEASE club_join")
            done.add(int(tid))
        except Exception as e:           # 세계는 계속 돌아가고, 이 구단은 준비를 한 해 더 한다
            import traceback
            c.execute("ROLLBACK TO club_join")
            c.execute("RELEASE club_join")
            c.execute("UPDATE club_founding SET join_year=? WHERE team_id=?", (int(year) + 2, tid))
            print(f"[구단 창설] 리그 참가 실패(내년에 다시 시도): {e}\n{traceback.format_exc()}")
    if done:
        from youth import virtual_youth as VY
        # 유스팀을 둘 수 있는 부수면 바로 만든다 — 실패하면 다음 오프시즌의 유스 재평가가 만든다
        _guarded(c, year, "유스팀 만들기", lambda: VY.sa_reeval(c, year, only=done))
        _drop_caches()
    return len(done)


def _set_formation(c, tid, mid, year):
    """선수를 만들기 전에 감독 성향·포메이션 계열로 포메이션을 정한다 — 연도 전환의 포메이션 선택(ai_lifecycle._shuffle_formations)과 같은
    식. 선수가 없어 선수단 적합도는 모든 포메이션이 같다. 다음 해 감독이 이미 정해져 있으면 그 감독으로."""
    import ai_lifecycle as AL
    import constants as C
    from club import owner_manager as OM
    from database import get_world_salt
    from squad import formation_logic as FL
    o = OM.pending_orders(c).get(int(tid))
    mid = int((o or {}).get("new_manager_id") or mid)
    a, b, p = c.execute("SELECT style_attack, style_buildup, style_press FROM managers WHERE id=?", (mid,)).fetchone()
    salt = get_world_salt()
    cur = c.execute("SELECT formation FROM teams WHERE id=?", (tid,)).fetchone()[0]
    form, _p = FL.choose_formation_prepped(
        FL.prep_roster([]), cur, a or "BALANCED", rng=random.Random(zlib.crc32(f"founding_form:{salt}:{tid}:{mid}:{year}".encode())),
        style={"style_attack": a, "style_buildup": b, "style_press": p}, family=AL.manager_formation_family(mid, salt),
        family_bonus=C.MANAGER_FAMILY_SCORE_BONUS)
    c.execute("UPDATE teams SET formation=? WHERE id=?", (form, tid))
    return form


def _league_target(c, lid):
    """(목표, 상한) — 그 리그 팀들의 상위 11명 평균 가운데 하위 3분의 1 한가운데 값과 그 위쪽 경계."""
    squads = collections.defaultdict(list)
    for t, o in c.execute("SELECT a.team_id, a.ovr FROM ai_players a JOIN teams t ON t.id=a.team_id WHERE t.league_id=? "
                          "ORDER BY a.ovr DESC", (lid,)):
        if len(squads[t]) < 11:
            squads[t].append(o)
    v = sorted(sum(x) / len(x) for x in squads.values() if len(x) == 11)
    k = max(1, (len(v) + 1) // 3)          # 새 팀까지 넣은 순위에서 아래 k팀 안에 들려면 v[k-1]을 넘지 않아야 한다
    return v[(k - 1) // 2], v[k - 1]


def _slots(formation):
    """채울 자리 23개 — [(목표 칸, 주전인가)] 주전 11 → 후보. GK는 3명."""
    from squad.squad_depth import starters
    from squad.squad_targets import position_targets
    st = starters(formation)
    n = SQUAD_SIZE - SQUAD_GK
    want = next(t for t in (dict(position_targets(formation, k)) for k in range(n + 1, SQUAD_SIZE + 1))
                if sum(t.values()) - t.get("GK", 0) == n)          # 필드 20명 목표표 + GK 3명
    want["GK"] = SQUAD_GK
    first = [p for p in want for _ in range(min(st.get(p, 0), want[p]))]
    rest = [p for p in want for _ in range(want[p] - min(st.get(p, 0), want[p]))]
    out = [(p, True) for p in first] + [(p, False) for p in rest]
    if len(out) != SQUAD_SIZE or len(first) != 11:
        raise RuntimeError(f"창설 선수단 자리표가 맞지 않음: {formation} {want}")
    return out


def _fill_squad(c, tid, lid, year, pre_cend, log_from):
    import ai_lifecycle as AL
    from constants import SQUAD_TARGET_CF_SHARE, SUB_ROLES, get_country_league_grade
    from database import compute_ai_growth_cap, get_world_salt, roll_potential_ovr
    from squad.squad_depth import CELL
    from youth import youth_supply as YS
    tier, cname, cont, cid = c.execute("SELECT l.tier, cn.name, cn.continent, cn.id FROM leagues l JOIN countries cn ON cn.id=l.country_id "
                                       "WHERE l.id=?", (lid,)).fetchone()
    tname, form = c.execute("SELECT name, formation FROM teams WHERE id=?", (tid,)).fetchone()
    grade = get_country_league_grade(cname)
    cap = compute_ai_growth_cap(grade, tier, cname, cont)
    goal, top = _league_target(c, lid)
    rng = random.Random(zlib.crc32(f"founding:{get_world_salt()}:{tid}:{year}".encode()))
    season = (c.execute("SELECT current_season FROM season_state WHERE id=1").fetchone() or (0,))[0]

    # ── 유스 — 신인 자리에 유스를 데뷔시키는 기존 선발(youth_supply 새 선발) 그대로: 같은 포지션·리그 OVR 범위·나이·순서 ──
    pool = YS._Pool(c, year)
    _k, floor, ceil, _l = pool.seat_info(c, tid)
    y_hi, h18, hu = YS._sel_hi(ceil)
    y_lo = pool.seat_lo(c, tid, floor)

    def pick_youth(pos, want, pot):
        """자리 목표 OVR(want) 근처의 같은 나라 유스 — 없으면 None. pot: 이 자리에 만들 새 선수의 잠재력."""
        lo, hi = max(y_lo, want - 2), min(y_hi, want + 1)
        if not pool.n or lo > hi:
            return None
        e = pool._best_v3(pool._window("dom", pool.dom, (cname, pos), lo, hi), cname, floor, lo, hi, pot >= 95, False, h18, hu, pot)
        if e is None:
            return None
        pool.used.add(e[0])
        return e[4], e[0], e[1], e[3], e[5], None

    # ── 계약이 끝나 재계약한 다른 구단 후보 — 칸별 OVR 순 [(ovr, 선수 id, 지금 팀, 포지션, 나이, 지울 재계약 기록)] ──
    vet = collections.defaultdict(list)
    size, order = collections.Counter(), collections.defaultdict(list)
    for t, pid in c.execute("SELECT a.team_id, a.id FROM ai_players a JOIN teams t ON t.id=a.team_id JOIN leagues l ON l.id=t.league_id "
                            "WHERE l.country_id=? ORDER BY a.ovr DESC, a.id", (cid,)):
        size[t] += 1
        order[t].append(pid)
    main = {p for ps in order.values() for p in ps[:11]}
    tiers = {int(r[0]): r[1] for r in c.execute("SELECT t.id, l.tier FROM teams t JOIN leagues l ON l.id=t.league_id WHERE l.country_id=?", (cid,))}
    for logid, pid, t, pos, ovr, age, mil, ret in c.execute(
            """SELECT g.id, a.id, a.team_id, a.position, a.ovr, a.age, COALESCE(a.military_status,''), COALESCE(a.military_retire_pending,0)
               FROM ai_transfer_log g JOIN ai_players a ON a.id=g.player_id
               WHERE g.id>? AND g.transfer_type='연장' AND g.to_team_id=a.team_id AND a.nationality=?
                 AND COALESCE(a.on_loan_from_team_id,0)=0 ORDER BY a.ovr, a.id""", (log_from, cname)).fetchall():
        if (t in tiers and 0 < pre_cend.get(pid, 0) <= year and pid not in main and pos != "GK" and CELL.get(pos)
                and size[t] > AL._squad_min_max(grade, tiers[t])[0] and mil != "serving" and not ret):
            vet[CELL[pos]].append((ovr, pid, t, pos, age, logid))

    used_t = set()

    def pick_vet(cell, want):
        lst = vet.get(cell) or ()
        best = None
        for e in lst[bisect.bisect_left(lst, (want - 2,)):]:
            if e[0] > want + 1:
                break
            if e[2] not in used_t and (best is None or (abs(e[0] - want), e[1]) < (abs(best[0] - want), best[1])):
                best = e
        if best:
            used_t.add(best[2])          # 구단마다 1명
        return best

    # ── 자리마다 채우기 — 주전은 11명 평균이 goal이 되게 남은 몫을 다시 나눠 잡고, 후보는 주전보다 3~4 낮게 ──
    left, n_first, n_youth, lowest = goal * 11, 11, 0, 99
    moves, rookies = [], []
    seen = collections.Counter()
    for cell, first in _slots(form):
        seen[cell] += 1
        want = left / n_first if first else min(goal, lowest) - (3 if seen[cell] % 2 else 4)
        want = max(15, int(want if first else round(want)))          # 주전은 내림 — 상한(top)을 넘지 않게
        pos = cell if cell != "FW" else ("CF" if rng.random() < SQUAD_TARGET_CF_SHARE else "ST")
        pot = roll_potential_ovr(cap, None)
        e = pick_youth(pos, want, max(want, pot)) if n_youth < YOUTH_MAX else None
        if e:
            n_youth += 1
        else:
            e = pick_vet(cell, want)
        if e:
            moves.append(e)
            ovr = e[0]
        else:
            stats, ovr = _stats_at(AL, pos, want)
            age = AL._roll_newbie_age(tid, cname, cname)
            rookies.append((tid, "", pos) + tuple(stats[k] for k in _STATS) + (
                ovr, age, rng.choice(SUB_ROLES.get(pos, ["기본"])), cname, cname, year + rng.randint(2, 4), year, year,
                max(ovr, pot), AL._calc_ai_salary(grade, tier, ovr, cname, tname, tid, year), SOURCE))
        if first:
            left, n_first, lowest = left - ovr, n_first - 1, min(lowest, ovr)

    for ovr, pid, src, pos, age, logid in moves:
        lo, hi = AL._ai_contract_duration_range(age or 25, ovr=ovr)
        end, pay = year + rng.randint(lo, hi), AL._calc_ai_salary(grade, tier, ovr, cname, tname, tid, year)
        c.execute("UPDATE ai_players SET team_id=?, contract_end_year=?, last_transfer_year=?, salary=? WHERE id=?", (tid, end, year, pay, pid))
        if logid:                       # 옛 구단과의 재계약 대신 왔다
            c.execute("DELETE FROM ai_transfer_log WHERE id=?", (logid,))
        c.execute("""INSERT INTO ai_transfer_log(season, year, player_id, player_name, player_position, player_age, player_ovr,
                     from_team_id, to_team_id, from_team_prestige, to_team_prestige, from_team_avg_ovr, to_team_avg_ovr, transfer_type,
                     is_mid_season, player_role, fee, is_loan, loan_return_year, salary, contract_end_year)
                     VALUES(?,?,?,'',?,?,?,?,?,0,0,0.0,0.0,?,0,'',0,0,0,?,?)""",
                  (season, year, pid, pos, age or 25, ovr, src, tid, AL.FREE_AGENT_TYPE if logid else YS.EXT_TYPE, pay, end))
    for r in rookies:
        AL._ledger_insert_row(c, r)
    best = [r[0] for r in c.execute("SELECT ovr FROM ai_players WHERE team_id=? ORDER BY ovr DESC LIMIT 11", (tid,))]
    if sum(best) / 11 > top + 1e-9:
        print(f"[구단 창설] {tname} 전력 {sum(best) / 11:.2f} — 목표 상한 {top:.2f}를 넘음")
    print(f"[구단 창설] {year + 1}시즌 참가: {tname} — 선수 {len(moves) + len(rookies)}명(유스 {n_youth} · 계약 끝난 후보 "
          f"{len(moves) - n_youth} · 새 선수 {len(rookies)}), 전력 {sum(best) / 11:.1f}")


def refit(c, year):
    """_refit을 오류가 밖으로 나가지 않게 부른다(실패하면 빈 자리는 바로 뒤의 squad_depth.repair가 채운다)."""
    return _guarded(c, year, "빈 자리 맞추기", lambda: _refit(c, year))


def _refit(c, year):
    """연도 전환 끝(자리마다 후보 1명 보장 — squad_depth.repair 바로 앞) — 막 참가한 구단에 빈 자리가 있으면(부포 배정이나, 같은 연도 전환에서
    감독이 은퇴해 포메이션이 바뀐 경우) 새로 만든 선수 가운데 남는 선수의 포지션을 그 자리로 바꾼다(OVR 그대로). 그래야 보정이 선수를 더 만들지 않아 23명으로 시작한다."""
    import ai_lifecycle as AL
    from constants import SUB_ROLES
    from database import assign_missing_feet
    from squad import squad_depth as SD
    from squad import sub_positions as SP
    changed = []
    for tid in new_teams(c, year):
        need = SD.demand(c.execute("SELECT formation FROM teams WHERE id=?", (tid,)).fetchone()[0])
        ps = {int(r[0]): (r[1], r[2], r[3] == SOURCE) for r in c.execute(
            "SELECT id, position, ovr, creation_source FROM ai_players WHERE team_id=?", (tid,))}
        pl = {i: SD.accepts(v[0], SP.entry(i) if SP.active() else None) for i, v in ps.items()}
        while True:
            miss, free = SD.solve(pl, need)
            miss = [x for x in miss if x != "GK"]
            who = min((i for i in free if ps[i][2] and ps[i][0] != "GK"), key=lambda i: (ps[i][1], i), default=None)
            if not miss or who is None:
                break
            pos = "ST" if miss[0] == "FW" else miss[0]
            stats, ovr = _stats_at(AL, pos, ps[who][1])
            c.execute(f"UPDATE ai_players SET position=?, sub_role=?, foot='', ovr=?, {', '.join(k + '=?' for k in _STATS)} WHERE id=?",
                      (pos, random.choice(SUB_ROLES.get(pos, ["기본"])), ovr) + tuple(stats[k] for k in _STATS) + (who,))
            SP.ensure_table(c)
            SP.ensure_v2(c)
            for t in (SP.TABLE, SP.TABLE_V2, SP.TABLE_V2_DONE):         # 바뀐 포지션 기준으로 부포를 다시 받는다
                c.execute(f"DELETE FROM {t} WHERE player_id=?", (who,))
            ps[who], pl[who] = (pos, ovr, False), SD.accepts(pos)
            changed.append(who)
    if changed:
        SP.clear()
        assign_missing_feet(c)
    return len(changed)


_STATS = ("stamina", "speed", "jump", "strength", "shooting", "passing", "dribbling", "tackling", "heading", "positioning", "setpiece",
          "mental", "confidence", "leadership", "concentration")


def _stats_at(AL, pos, want):
    """능력치와 OVR — OVR이 want와 같거나 가장 가까운(낮은 쪽 우선) 것을 고른다."""
    best = None
    for _ in range(60):
        s = AL._gen_stats(pos, want)
        o = AL.calc_ovr(pos, s)
        k = (abs(o - want), o)
        if best is None or k < best[0]:
            best = (k, s, o)
        if o == want:
            break
    return best[1], best[2]