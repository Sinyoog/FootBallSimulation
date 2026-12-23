# -*- coding: utf-8 -*-
"""owner_records.py — [2026-12-19 신설, 신민용 요청] '내 구단' 상자·내 구단 창이 보여줄 기록(읽기 전용).

  · live_standing   : 이번 시즌 리그 순위(현 순위/전체 팀) + 승강 구역(자동 강등·승강 PO·자동 승격) — 실시간.
  · rank_history    : 시즌별 리그 순위(부수·리그명·전적) — 순위 꺾은선 그래프와 시즌 표.
  · trophy_summary  : 역대 우승을 대회 이름별로 묶어 "K리그1 우승 3회 · K리그2 우승 1회"처럼.
  · statement       : 구단주 명세서(구매·매각·예산 투자/지출/회수 ±)와 평가 손익.
  · [2026-12-22] 운영 창용: staff_rows(감독·코치) · live_squad(지금 선수단) · b_team_rows(B군) · recent_transfers(최근 이적).
  · comp_history    : [2026-12-22] 컵·클럽 대항전에서 해마다 어디까지 갔는지 — 순위 기록의 컵/클럽 대항전 필터.
게임 상태·난수는 건드리지 않는다. 승강 인원은 순위표 창(standings_window._compute_zone_colors)과 같은 규칙
(game_engine._get_promotion_policy / _get_po_bracket_size)을 그대로 쓴다."""
import sqlite3

from club import club_owner as CO

ZONE_RELEG = "releg"            # 자동 강등권
ZONE_RELEG_PO = "releg_po"      # 강등 플레이오프권(위태)
ZONE_PROMO = "promo"            # 자동 승격권
ZONE_PROMO_PO = "promo_po"      # 승격 플레이오프권
# [2026-12-19 신민용 확정] 시즌이 끝나 결과가 나오면 순위 위치가 아니라 결과로 색을 정한다 —
#   승격(직행·PO 승격) 파랑 · 강등(직행·PO 강등) 빨강 · PO에 나갔지만 부수 그대로(승격 PO 탈락·강등 PO 생존) 노랑.
ZONE_PROMO_DONE = "promo_done"
ZONE_RELEG_DONE = "releg_done"
ZONE_PO_FAIL = "po_fail"
ZONE_PO_SURVIVE = "po_survive"
ZONE_COLOR = {ZONE_RELEG: "#ff4444", ZONE_RELEG_PO: "#ffdd44", ZONE_PROMO: "#5f8bff", ZONE_PROMO_PO: "#ffdd44",
              ZONE_PROMO_DONE: "#5f8bff", ZONE_RELEG_DONE: "#ff4444", ZONE_PO_FAIL: "#ffdd44",
              ZONE_PO_SURVIVE: "#ffdd44"}
ZONE_TEXT = {ZONE_RELEG: "강등권", ZONE_RELEG_PO: "강등 플레이오프권", ZONE_PROMO: "자동 승격권",
             ZONE_PROMO_PO: "승격 플레이오프권", ZONE_PROMO_DONE: "승격 확정", ZONE_RELEG_DONE: "강등 확정",
             ZONE_PO_FAIL: "승격 플레이오프 탈락", ZONE_PO_SURVIVE: "강등 플레이오프 생존"}
_RESULT_ZONE = {"promo": ZONE_PROMO_DONE, "po_promo": ZONE_PROMO_DONE, "mil_promo": ZONE_PROMO_DONE,
                "releg": ZONE_RELEG_DONE, "po_releg": ZONE_RELEG_DONE, "mil_releg": ZONE_RELEG_DONE,
                "po_fail": ZONE_PO_FAIL, "po_survive": ZONE_PO_SURVIVE}


def _conn(conn):
    if conn is not None:
        return conn
    from database import get_conn
    return get_conn()


def _state(conn):
    r = conn.execute("SELECT current_year, current_week, current_season FROM season_state WHERE id=1").fetchone()
    return (int(r[0]), int(r[1]), int(r[2])) if r else (None, None, None)


def _league_info(conn, lid):
    r = conn.execute("""SELECT l.id, l.name, l.tier, l.country_id, cn.name FROM leagues l
                        JOIN countries cn ON cn.id = l.country_id WHERE l.id=?""", (lid,)).fetchone()
    return {"id": r[0], "name": r[1], "tier": int(r[2] or 1), "country_id": r[3], "country": r[4]} if r else None


def zone_of(conn, country_id, tier, n, rank):
    """그 순위가 승강 구역인가 — 아래 부가 있으면 강등(자동·PO), 위 부가 있으면 승격(자동·PO). 아니면 None."""
    from game_engine import _get_promotion_policy, _get_po_bracket_size
    if not n or not rank:
        return None
    from competition.league_regions import is_closed      # [2026-12-22] 승강이 없는 경계면 그쪽 구역도 없다
    lower = conn.execute("SELECT 1 FROM leagues WHERE country_id=? AND tier=?", (country_id, tier + 1)).fetchone()
    if lower and not is_closed(country_id, tier, conn):
        pol = _get_promotion_policy(n)
        if rank > n - pol["auto"]:
            return ZONE_RELEG
        if rank > n - pol["auto"] - pol["po"]:
            return ZONE_RELEG_PO
    upper = conn.execute("SELECT id FROM leagues WHERE country_id=? AND tier=?", (country_id, tier - 1)).fetchone()
    if upper and not is_closed(country_id, tier - 1, conn):
        up_n = conn.execute("SELECT COUNT(*) FROM teams WHERE league_id=?", (upper[0],)).fetchone()[0]
        pol = _get_promotion_policy(up_n)
        po_n = _get_po_bracket_size(n) if pol["po"] else 0
        if rank <= pol["auto"]:
            return ZONE_PROMO
        if rank <= pol["auto"] + po_n:
            return ZONE_PROMO_PO
    return None


def _rank_in(rows, team_id):
    for i, r in enumerate(rows, start=1):
        if r["id"] == team_id:
            return i, r
    return None, None


def live_standing(team_id, conn=None):
    """이번 시즌 리그 순위 — {league, league_id, tier, country, rank, total, played, w, d, l, pts, gd, zone}.
    시즌 경기가 아직 없으면(개막 전) played 0·zone None. 리그가 없는 팀이면 None."""
    from game_engine import _team_league_id_for_season, get_league_standings
    conn = _conn(conn)
    year, week, season = _state(conn)
    lid = _team_league_id_for_season(conn.cursor(), team_id, season) if season else None
    if lid is None and season:
        # 경기 기록이 이미 요약 표로만 남은 시즌이면 거기서 그 시즌 리그를 찾는다(승강 뒤 teams.league_id는 다음 시즌 리그)
        try:
            r = conn.execute("SELECT league_id FROM league_season_standings WHERE team_id=? AND season=? LIMIT 1",
                             (team_id, season)).fetchone()
            lid = r[0] if r else None
        except sqlite3.OperationalError:
            lid = None
    if lid is None:
        r = conn.execute("SELECT league_id FROM teams WHERE id=?", (team_id,)).fetchone()
        lid = r[0] if r else None
    lg = _league_info(conn, lid) if lid else None
    if not lg:
        return None
    rows = get_league_standings(lid, season=season, conn=conn)
    rank, row = _rank_in(rows, team_id)
    played = (row["wins"] + row["draws"] + row["losses"]) if row else 0
    out = {"league": lg["name"], "league_id": lid, "tier": lg["tier"], "country": lg["country"],
           "rank": rank, "total": len(rows), "played": played,
           "w": row["wins"] if row else 0, "d": row["draws"] if row else 0, "l": row["losses"] if row else 0,
           "pts": row["pts"] if row else 0, "gd": row["gd"] if row else 0, "zone": None, "year": year}
    from competition.league_regions import region_place      # [2026-12-22] 권역 리그(미국 1부)는 권역 순위로 보여준다(승강 구역은 전체 순위)
    rp = region_place(lid, team_id, rows, season, conn)
    if rp:
        out["league"], out["rank"], out["total"] = f"{lg['name']} {rp[0]}", rp[1], rp[2]
    if rank and played > 0:
        out["zone"] = zone_of(conn, lg["country_id"], lg["tier"], len(rows), rank)
        # 리그가 끝났으면 승강 결과(세계 축구 기록실과 같은 판정 — world_browser.get_team_season_result)로 바꾼다.
        # 결과가 아직 없으면(승강 처리·플레이오프 전) 위 순위 구역 그대로.
        if _season_done(conn, team_id, year):
            out["done"] = True
            try:
                import world_browser as wb
                res = (wb.get_team_season_result(team_id, year) or {}).get("result")
            except Exception:
                res = None
            if res in _RESULT_ZONE:
                out["zone"] = _RESULT_ZONE[res]
                out["result"] = res
    return out


def _team_years(team_id):
    """세계 축구 기록실 팀 상세와 같은 연도별 기록(world_browser.get_team_history) — 화면끼리 숫자가 어긋나지 않게
    같은 함수를 그대로 쓴다. 다음 시즌 미리보기 줄(is_preview)은 뺀다."""
    import world_browser as wb
    hist = wb.get_team_history(team_id) or {}
    return [e for e in (hist.get("years") or []) if not e.get("is_preview")]


def _season_done(conn, team_id, year):
    """그 해 리그가 끝났나 — 그 팀 리그 경기 중 안 치른 경기가 없으면 끝(우승 판정은 끝난 시즌만)."""
    r = conn.execute("""SELECT COUNT(*) FROM match_results WHERE year=? AND league_id IS NOT NULL
                        AND (home_team_id=? OR away_team_id=?) AND home_score<0""", (year, team_id, team_id)).fetchone()
    return not (r and r[0])


def rank_history(team_id, conn=None, years=None):
    """시즌별 리그 기록(오래된 해부터) — [{year, league, tier, rank, total, record, pts, result, owned, live, above}].
    result = 승강 결과(promo/po_promo/releg/po_fail/po_survive …, world_browser와 같은 값).
    above = 그 해 같은 나라 위 부수 팀 수 합(전체 피라미드 위치 = above + rank — 그래프 세로축).
    live = 이번 시즌(아직 진행 중인 순위)."""
    conn = _conn(conn)
    year_now = _state(conn)[0]
    years = years if years is not None else _team_years(team_id)
    cid_row = conn.execute("""SELECT l.country_id FROM teams t JOIN leagues l ON l.id=t.league_id
                              WHERE t.id=?""", (team_id,)).fetchone()
    cid = cid_row[0] if cid_row else None
    sizes = {}
    if cid:
        for lid, tier in conn.execute("SELECT id, tier FROM leagues WHERE country_id=?", (cid,)):
            sizes[int(tier)] = conn.execute("SELECT COUNT(*) FROM teams WHERE league_id=?", (lid,)).fetchone()[0]
    owned_years = _owned_years(conn, team_id, year_now)
    out = []
    for e in sorted(years, key=lambda e: e["year"]):
        if not e.get("league_rank"):
            continue
        tier = int(e.get("league_tier") or 1)
        above = sum(int(sizes.get(t) or 0) for t in range(1, tier))
        live = e["year"] == year_now and not _season_done(conn, team_id, e["year"])
        out.append({"year": e["year"], "tier": tier, "title": bool(e.get("league_title", e["league_rank"] == 1)),
                    "league": " ".join(x for x in (e.get("league_name"), e.get("league_region")) if x),
                    "rank": int(e["league_rank"]), "total": int(e.get("league_teams") or 0),
                    "record": e.get("league_record") or "", "pts": e.get("league_pts"),
                    "result": e.get("league_result"), "owned": e["year"] in owned_years, "live": live,
                    "above": above})
    return out


# ── [2026-12-22 신설, 신민용 확정] 순위 기록 필터 — 컵 · 클럽 대항전 ────────────────────────────────
# 세로축 이름은 짧게(예선1 · 1라 · 16강 · 결승 · 우승), 그 대회에 실제로 있는 라운드만. 기록이 없는 해는 비운다(추정하지 않음).
_INTL_STAGE = {"league": (0, "리그"), "group": (0, "조별"), "PO": (1, "PO"), "R32": (2, "32강"), "R16": (3, "16강"),
               "QF": (4, "8강"), "SF": (5, "4강"), "TP": (5, "4강"), "F": (6, "결승")}
_INTL_LONG = {"league": "리그 스테이지", "group": "조별리그", "PO": "플레이오프"}
_FINAL, _CHAMP = "결승", "우승"
CONT_NAME, CWC_NAME = "챔스·유로파·컨퍼런스", "클럽 월드컵"


def round_label(name, intl=False):
    """라운드 이름 → (순서 열쇠, 짧은 이름). 국내컵: 예선 → N라운드 → N강 → 결승. 3·4위전은 4강 칸(결과는 따로 3위/4위로 적는다)."""
    import re
    if intl:
        k, s = _INTL_STAGE.get(name, (0, name or "?"))
        return (k, 0), s
    n = (name or "").replace(" ", "")
    if n == _FINAL:
        return (9, 0), _FINAL
    if n in ("3·4위전", "3/4위전"):
        return (8, -4), "4강"
    m = re.fullmatch(r"(\d+)강", n)
    if m:
        return (8, -int(m.group(1))), n
    m = re.fullmatch(r"예선(\d+)라운드", n)
    if m:
        return (0, int(m.group(1))), f"예선{m.group(1)}"
    m = re.fullmatch(r"(\d+)라운드", n)
    if m:
        return (4, int(m.group(1))), f"{m.group(1)}라"
    return (1, 0), "예비" if n.startswith("예비") else ("예선" if n.startswith("예선") else n)


def _plan_rounds(text):
    """대진 계획에 적힌 라운드 이름(국내컵 bracket_plan · 카라바오컵 plan) — 진행 중이라 아직 안 만든 라운드도 축에 나오게."""
    import json
    try:
        d = json.loads(text or "")
    except ValueError:
        return []
    if isinstance(d.get("sizes"), dict):
        return list(d["sizes"])
    return [s["name"] for s in (d.get("plan") or {}).get("steps") or [] if s.get("name")]


def _comp_rows(conn, team_id, prefix, year_now, owned, kind, country_id=None, plan=None, intl=False):
    """한 대회 종류(표 묶음 prefix_*)에서 이 팀이 나간 해마다 한 줄 — (줄 목록, {순서 열쇠: 짧은 이름}).
    판정은 세계 축구 기록실 팀 기록(world_browser.get_team_history)과 같다: 마지막으로 치른 라운드 = 탈락 라운드, 우승은 대회 우승 팀,
    결승에서 졌으면 준우승, 3·4위전은 승패로 3위/4위. 올해 아직 안 떨어졌으면 live(진행 중)."""
    col = "stage" if intl else "round_name"
    q = f"""SELECT t.id, t.year, t.name, COALESCE(t.winner_team_id, 0), COALESCE(e.alive, 0), {f't.{plan}' if plan else "''"}
            FROM {prefix}_tournaments t JOIN {prefix}_entries e ON e.tournament_id=t.id WHERE e.team_id=?"""
    args = [team_id]
    if country_id:
        q += " AND t.country_id=?"
        args.append(country_id)
    try:
        tours = conn.execute(q + " ORDER BY t.year", args).fetchall()
    except sqlite3.OperationalError:                       # 그 대회가 없던 때의 세이브
        return [], {}
    axis, rows = {}, []
    for tid, year, name, winner, alive, ptxt in tours:
        ms = conn.execute(f"""SELECT {col}, home_team_id, away_team_id, home_score, away_score, pso_winner FROM {prefix}_matches
                               WHERE tournament_id=? AND (home_team_id=? OR away_team_id=?)""", (tid, team_id, team_id)).fetchall()
        played = [m for m in ms if (m[3] if m[3] is not None else -1) >= 0]
        todo = [m for m in ms if m not in played]
        live = year == year_now and not winner and bool(alive or todo)
        seen = played + (todo if live else [])
        if not seen:                                       # 아직 첫 경기 대진도 없음
            continue
        names = {r[0] for r in conn.execute(f"SELECT DISTINCT {col} FROM {prefix}_matches WHERE tournament_id=?", (tid,))}
        for n in list(names) + _plan_rounds(ptxt):
            k, s = round_label(n, intl)
            axis[k] = s
        for n in (("QF", "SF", "F") if intl else ("4강", _FINAL)):
            k, s = round_label(n, intl)
            axis[k] = s
        last = max(seen, key=lambda m: (round_label(m[0], intl)[0], m[0] in ("TP", "3·4위전")))
        key, short = round_label(last[0], intl)
        w = d = l = 0
        for _r, h, _a, hs, as_, pso in played:             # 승부차기는 승/패로(기록실과 같은 규칙)
            mine, opp = (hs, as_) if h == team_id else (as_, hs)
            won = mine > opp or (mine == opp and pso == team_id)
            if won:
                w += 1
            elif mine == opp and not pso:
                d += 1
            else:
                l += 1
        place = None
        if winner == team_id:
            place, result = "champ", "우승"
        elif live:
            result = f"진행 중 ({_INTL_LONG.get(last[0], short) if intl else last[0]})"
        elif short == _FINAL:
            place, result = "runner", "준우승"
        elif last[0] in ("TP", "3·4위전"):
            _r, h, _a, hs, as_, pso = last
            won = (hs > as_) == (h == team_id) if hs != as_ else pso == team_id
            place, result = ("third", "3위") if won else ("fourth", "4위")
        else:
            result = f"{_INTL_LONG.get(last[0], short) if intl else last[0]} 탈락"
        rows.append({"year": int(year), "comp": name, "kind": kind, "key": key, "place": place, "live": live, "result": result,
                     "record": f"{w}승 {d}무 {l}패" if played else "", "owned": year in owned})
    return rows, axis


def comp_history(team_id, conn=None):
    """컵·클럽 대항전 연도별 성적 — 실제로 나간 대회만 [{group("cup"/"club"), key, name, stages:[짧은 이름 …, "우승"], rows}].
    rows = [{year, comp(대회 이름), kind, stage(stages 자리 번호), place(champ/runner/third/fourth/None), live, result, record, owned}].
    한 해에 하나만 나가는 챔스·유로파·컨퍼런스는 한 묶음(kind로 구분), 클럽 월드컵은 따로. 슈퍼컵은 한 경기뿐이라 넣지 않는다."""
    conn = _conn(conn)
    year_now = _state(conn)[0]
    owned = _owned_years(conn, team_id, year_now)
    cid = _team_country(conn, team_id)[1]
    out = []

    def add(group, key, name, parts):
        rows, axis = [], {}
        for r, a in parts:
            rows += r
            axis.update(a)
        if not rows:
            return
        keys = sorted(axis)
        for r in rows:
            r["stage"] = len(keys) if r["place"] == "champ" else keys.index(r.pop("key"))
            r.pop("key", None)
        rows.sort(key=lambda r: r["year"])
        out.append({"group": group, "key": key, "name": name or rows[-1]["comp"], "stages": [axis[k] for k in keys] + [_CHAMP],
                    "rows": rows})
    for prefix, plan in (("cup", "bracket_plan"), ("carabao", "plan"), ("lower_cup", None)):
        part = _comp_rows(conn, team_id, prefix, year_now, owned, prefix, cid, plan)
        if not part[0] and plan:                           # 대진 계획 칸이 없던 세이브
            part = _comp_rows(conn, team_id, prefix, year_now, owned, prefix, cid)
        add("cup", prefix, None, [part])
    add("club", "cont", CONT_NAME, [_comp_rows(conn, team_id, p, year_now, owned, k, intl=True)
                                    for p, k in (("cl", "champions"), ("el", "europa"), ("ecl", "conference"))])
    add("club", "cwc", CWC_NAME, [_comp_rows(conn, team_id, "cwc", year_now, owned, "cwc", intl=True)])
    return out


def _owned_years(conn, team_id, year_now):
    """내가 소유했던 시즌(연도) 집합 — 소유 기간이 걸친 해 전부."""
    ys = set()
    try:
        for sy, ey in conn.execute("SELECT start_year, end_year FROM club_ownership WHERE team_id=?", (team_id,)):
            if sy is None:
                continue
            for y in range(int(sy), int(ey if ey is not None else year_now) + 1):
                ys.add(y)
    except sqlite3.OperationalError:
        pass
    return ys


def _comp_name(text):
    """'FA컵 [우승]' → 'FA컵'."""
    t = (text or "").strip()
    k = t.rfind(" [")
    return t[:k].strip() if k > 0 else t


def _team_country(conn, team_id):
    """(나라 이름, 나라 id, 대륙) — 구단의 나라는 바뀌지 않는다."""
    r = conn.execute("""SELECT cn.name, cn.id, cn.continent FROM teams t
                        JOIN leagues l ON l.id=COALESCE(t.league_id, t.join_league_id)
                        JOIN countries cn ON cn.id=l.country_id WHERE t.id=?""", (team_id,)).fetchone()
    return (r[0], r[1], r[2] or "") if r else ("", None, "")


def _lower_cup_tiers(conn, country_id):
    """3·4부 컵(없는 나라는 2·3부) 참가 부수 — lower_cup_engine과 같은 규칙."""
    try:
        from competition.lower_cup_engine import _pool_tiers_for_country
        t = _pool_tiers_for_country(conn, country_id)
        return tuple(t) if t else None
    except Exception:
        return None


CARABAO_TIERS = (1, 4)       # 카라바오컵 = 잉글랜드 1~4부(competition/carabao_engine 머리 주석)


def trophy_summary(team_id, conn=None, years=None):
    """역대 우승을 대회 이름별로 — [{"title", "where", "count", "years", "kind"}].
      · title = 대회 이름(리그면 리그 이름 — "K리그1", 컵이면 "FA컵"·"카라바오컵" …)
      · where = [2026-12-19 신민용 확정] 대회 국가(부수): 리그 "잉글랜드(1부)" · 전 부수 국내컵 "잉글랜드" ·
        카라바오컵 "잉글랜드(1부/4부)" · 3·4부 컵 "잉글랜드(3부/4부)" · 국내 슈퍼컵 "잉글랜드" ·
        대륙대회·대륙 슈퍼컵 = 대륙 이름("유럽") · 클럽 월드컵 "세계"
    리그 우승 = 그 해 리그 1위(1부만이 아니라 어느 부수든), 끝난 시즌만. 컵·슈퍼컵·대륙대회·클럽 월드컵 = 세계 축구
    기록실 팀 기록의 [우승] 그대로. 순서: 리그(높은 부수부터) → 국내 컵 → 국제대회, 같은 묶음 안에선 많이 딴 순."""
    conn = _conn(conn)
    year_now = _state(conn)[0]
    years = years if years is not None else _team_years(team_id)
    cname, cid, cont = _team_country(conn, team_id)
    groups = {}

    def add(kind, title, where, year, order=0):
        g = groups.setdefault((kind, title), {"title": title, "where": where, "kind": kind, "count": 0,
                                              "years": [], "order": order})
        g["count"] += 1
        g["years"].append(int(year))

    lower = None
    for e in years:
        y = e["year"]
        if e.get("league_title", e.get("league_rank") == 1) and e.get("league_name"):
            if y < year_now or _season_done(conn, team_id, y):
                tier = int(e.get("league_tier") or 9)
                add("league", e["league_name"], f"{cname}({tier}부)", y, tier)
        if e.get("cup_champion") and e.get("cup"):
            add("cup", _comp_name(e["cup"]), cname, y, 1)
        if e.get("carabao_champion") and e.get("carabao"):
            add("cup", _comp_name(e["carabao"]), f"{cname}({CARABAO_TIERS[0]}부/{CARABAO_TIERS[1]}부)", y, 2)
        if e.get("dsc_champion") and e.get("dsc"):
            add("cup", _comp_name(e["dsc"]), cname, y, 4)
        if e.get("cl_champion") and e.get("cl"):
            if e.get("cl_kind") == "lower_cup":
                if lower is None:
                    lower = _lower_cup_tiers(conn, cid) or ()
                where = f"{cname}({lower[0]}부/{lower[1]}부)" if len(lower) == 2 else cname
                add("cup", _comp_name(e["cl"]), where, y, 3)
            else:
                add("intl", _comp_name(e["cl"]), cont or "국제", y, 1)
        if e.get("sc_champion") and e.get("sc"):
            add("intl", _comp_name(e["sc"]), cont or "국제", y, 2)
        if e.get("cwc_champion") and e.get("cwc"):
            add("intl", _comp_name(e["cwc"]), "세계", y, 0)
    kind_rank = {"league": 0, "cup": 1, "intl": 2}
    for g in groups.values():
        g["years"].sort()
    return sorted(groups.values(), key=lambda g: (kind_rank[g["kind"]], g["order"], -g["count"], g["title"]))


def trophy_text(groups, sep=" · "):
    """[{title, count}] → "K리그1 우승 3회 · K리그2 우승 1회"."""
    return sep.join(f"{g['title']} 우승 {g['count']}회" for g in groups)


_KIND_TEXT = {"invest": "구단 예산 투자", "spend": "구단 예산 지출", "withdraw": "구단 예산 회수",
              # [2026-12-22] 개인 자산에서 바로 나간 돈(owner_manager·owner_staff)
              "severance": "감독·코치 위약금", "staff_pay": "감독·코치 연봉",
              # [2026-12-23] 시즌 결산(club_finance) — season은 내 재산에서, 나머지 둘은 구단 예산 안에서 움직인 돈
              "season": "시즌 결산 부담", "season_in": "시즌 결산 흑자", "season_cover": "미지급·적자 메움",
              "fund_out": "이적 투자금으로", "dividend": "구단 배당"}


def statement(team_id, conn=None):
    """구단주 명세서 — 내 재산 기준 ±. [{year, week, item, amount, note}] (오래된 순)와 요약
    {"paid", "invested", "returned", "budget", "value", "pl"}.
      · 구매 −가격 / 매각 +가격 / 예산 투자 −(내 재산 → 구단 예산) / 예산 회수 +(구단 예산 → 내 재산).
      · 예산 지출·시즌 결산 흑자는 구단 예산 안에서 움직인 돈이라 내 재산 ±에는 넣지 않고 비고로만 보인다.
      · 시즌 결산 부담 −(내 재산에서 메운 적자 — club_finance).
      · 평가 손익 = 지금 가격 + 남은 예산 + 받은 돈 − 낸 돈(지금 소유 중일 때). 판 뒤면 실현 손익."""
    conn = _conn(conn)
    year_now = _state(conn)[0]
    items = []
    paid = returned = invested = severance = staff = season = 0
    try:
        owns = conn.execute("""SELECT start_year, start_week, end_year, end_week, price_paid, sale_price,
                                      EXISTS(SELECT 1 FROM club_founding f WHERE f.ownership_id=club_ownership.id)
                               FROM club_ownership WHERE team_id=? ORDER BY id""", (team_id,)).fetchall()
    except sqlite3.OperationalError:
        owns = []
    for sy, sw, ey, ew, pp, sp, made in owns:
        items.append({"year": sy, "week": sw, "item": "구단 창설" if made else "구단 구매", "amount": -int(pp or 0), "note": ""})
        paid += int(pp or 0)
        if ey is not None:
            items.append({"year": ey, "week": ew, "item": "구단 매각", "amount": int(sp or 0), "note": ""})
            returned += int(sp or 0)
    try:
        logs = conn.execute("SELECT year, week, kind, amount, note FROM club_budget_log WHERE team_id=? ORDER BY id",
                            (team_id,)).fetchall()
    except sqlite3.OperationalError:
        logs = []
    for y, w, kind, amt, note in logs:
        amt = int(amt or 0)
        if kind == "invest":
            items.append({"year": y, "week": w, "item": _KIND_TEXT[kind], "amount": -abs(amt), "note": note or ""})
            invested += abs(amt)
        elif kind == "severance":
            items.append({"year": y, "week": w, "item": _KIND_TEXT[kind], "amount": -abs(amt), "note": note or ""})
            severance += abs(amt)
        elif kind == "staff_pay":
            items.append({"year": y, "week": w, "item": _KIND_TEXT[kind], "amount": -abs(amt), "note": note or ""})
            staff += abs(amt)
        elif kind == "season":
            items.append({"year": y, "week": w, "item": _KIND_TEXT[kind], "amount": -abs(amt), "note": note or ""})
            season += abs(amt)
        elif kind == "season_in":
            items.append({"year": y, "week": w, "item": _KIND_TEXT[kind], "amount": None, "note": f"구단 예산으로 {CO._fmt(abs(amt))}"})
        elif kind in ("withdraw", "dividend"):
            items.append({"year": y, "week": w, "item": _KIND_TEXT[kind], "amount": abs(amt), "note": note or ""})
            returned += abs(amt)
        else:
            items.append({"year": y, "week": w, "item": _KIND_TEXT.get(kind, kind or "기타"), "amount": None,
                          "note": (f"예산에서 {abs(amt):,}천원" + (f" · {note}" if note else ""))})
    from club import club_invest                     # [2026-12-23] 이적 투자 — 내 재산에서 넣은 돈 −, 매각 때 돌려받은 돈 +, 영입은 투자금 안에서
    hist = club_invest.history(conn, team_id)
    nm = _player_names(conn, [h[5] for h in hist if h[5]]) if hist else {}
    for y, w, kind, amt, src, pid in hist:
        if kind == "in" and src == "assets":
            items.append({"year": y, "week": w, "item": "이적 투자", "amount": -amt, "note": ""})
            invested += amt
        elif kind == "buy":
            items.append({"year": y, "week": w, "item": "투자 영입", "amount": None, "note": f"투자금에서 {CO._fmt(-amt)} · {nm.get(pid, '?')}"})
        elif kind == "refund":
            items.append({"year": y, "week": w, "item": "이적 투자금 반환", "amount": -amt, "note": ""})
            returned += -amt
    items.sort(key=lambda it: (it["year"] or 0, it["week"] or 0))
    owning = CO.current_ownership(team_id, conn) is not None
    fund = club_invest.balance(team_id, conn) if owning else 0
    budget = CO.club_budget(team_id, conn) if owning else 0
    from founding import club_founding
    value = (club_founding.sale_price(team_id, year_now, conn) or 0) if owning else 0     # 산 구단은 지금 가격, 만든 구단은 매각가
    founded = bool(owns and owns[-1][6])
    pl = value + budget + fund + returned - paid - invested - severance - staff - season
    return items, {"paid": paid, "invested": invested, "returned": returned, "budget": budget, "fund": fund, "value": value,
                   "severance": severance, "staff": staff, "season": season, "pl": pl, "owning": owning, "founded": founded}


# ════════════════════════════════════════════════════════════════
# 명세서 — 선수 거래 세부(한 줄씩) · 선수단(주전 → 후보, 포지션 순)
# ════════════════════════════════════════════════════════════════
POS_ORDER = ("GK", "CB", "LCB", "RCB", "LB", "RB", "LWB", "RWB", "CDM", "DM", "CM", "LCM", "RCM", "CAM", "AM",
             "LM", "RM", "LW", "RW", "CF", "SS", "ST", "LS", "RS")
_POS_RANK = {p: i for i, p in enumerate(POS_ORDER)}


def _pos_key(pos):
    return _POS_RANK.get((pos or "").upper(), len(POS_ORDER))


def _player_names(conn, pids):
    """AI 선수 id → 화면 이름(지은 이름, 없으면 AI 코드), 내 선수 = 내 이름."""
    import world_browser as wb
    from constants import ai_player_code
    from database import get_ai_player_custom_names
    ai = [p for p in pids if isinstance(p, int) and p >= 0]
    names = get_ai_player_custom_names(ai, conn) if ai else {}
    out = {p: names.get(p) or ai_player_code(p) for p in ai}
    if any(p == wb.MY_PLAYER_ID for p in pids):
        r = conn.execute("SELECT name FROM my_player WHERE id=1").fetchone()
        out[wb.MY_PLAYER_ID] = r[0] if r and r[0] else "나"
    return out


def finance_detail_rows(fin, conn=None):
    """[2026-12-19 신민용 확정 "항목 | 이름 | 금액 | 건수 1줄로"] 선수 거래 세부 — world_browser.FINANCE_ROW_ORDER 순서로
    [{item, name, amount, count, negative}]. 합계 줄(임대료 등)은 이름이 비고, 대표 선수 줄(최고 영입 등)은 건수가 빈다."""
    import world_browser as wb
    conn = _conn(conn)
    pids = []
    for n in wb.FINANCE_ROW_ORDER:
        r = (fin.get(n) or {}).get("row")
        if r and r.get("player_id") is not None:
            pids.append(wb.MY_PLAYER_ID if r.get("is_me") else r.get("player_id"))
    names = _player_names(conn, pids)
    out = []
    for n in wb.FINANCE_ROW_ORDER:
        cell = fin.get(n) or {}
        if "value" in cell:
            txt = wb.format_finance_signed(n, cell["value"])
            out.append({"item": n, "name": "", "amount": txt,
                        "count": f"{cell['n']}건" if cell.get("n") is not None else "",
                        "negative": txt.startswith("-"), "zero": not cell["value"]})
            continue
        r = cell.get("row")
        if not r:
            out.append({"item": n, "name": "기록 없음", "amount": "-", "count": "", "negative": False, "zero": True})
            continue
        pid = wb.MY_PLAYER_ID if r.get("is_me") else r.get("player_id")
        out.append({"item": n, "name": names.get(pid, "?"),
                    "amount": wb.format_finance_money(r.get(cell.get("key") or "fee")), "count": "",
                    "negative": False, "zero": not r.get(cell.get("key") or "fee")})
    return out


def _join_fees(conn, team_id, year, pids):
    """그 선수가 이 구단에 들어올 때 낸 이적료 — 그 해까지의 마지막 영입 기록. {pid: (금액 또는 None, 설명)}.
    기록이 없으면(창단 멤버·유스 출신 등) 그 선수는 키가 없다."""
    import world_browser as wb
    out = {}
    ai = [p for p in pids if isinstance(p, int) and p >= 0]
    for tbl in ("ai_transfer_log_archive", "ai_transfer_log"):     # 오래된 표 먼저 → 최신 기록이 덮어쓴다
        for k in range(0, len(ai), 500):
            part = ai[k:k + 500]
            try:
                rows = conn.execute(
                    f"""SELECT player_id, year, is_mid_season, fee, transfer_type, is_loan FROM {tbl}
                        WHERE to_team_id=? AND year<=? AND player_id IN ({','.join('?' * len(part))})
                        ORDER BY year, is_mid_season, id""", (team_id, year, *part)).fetchall()
            except sqlite3.OperationalError:
                rows = conn.execute(
                    f"""SELECT player_id, year, is_mid_season, fee, transfer_type, is_loan FROM {tbl}
                        WHERE to_team_id=? AND year<=? AND player_id IN ({','.join('?' * len(part))})
                        ORDER BY year, is_mid_season""", (team_id, year, *part)).fetchall() \
                    if tbl == "ai_transfer_log" else []
            for pid, y, mid, fee, ttype, loan in rows:
                prev = out.get(pid)
                if prev and prev[2] > (y, mid or 0):
                    continue
                if ttype == "은퇴대체 영입":
                    out[pid] = (None, "신인", (y, mid or 0))
                elif loan:
                    out[pid] = (int(fee or 0), "임대", (y, mid or 0))
                else:
                    out[pid] = (int(fee or 0), ttype or "", (y, mid or 0))
    if any(p == wb.MY_PLAYER_ID for p in pids):
        try:
            r = conn.execute("""SELECT transfer_fee, transfer_type FROM career_entries WHERE team_id=? AND start_year<=?
                                ORDER BY start_year DESC, start_week DESC, id DESC LIMIT 1""", (team_id, year)).fetchone()
            if r:
                out[wb.MY_PLAYER_ID] = (int(r[0] or 0), r[1] or "", (year, 0))
        except sqlite3.OperationalError:
            pass
    return {p: v[:2] for p, v in out.items()}


def squad_rows(team_id, year, mode, conn=None):
    """[2026-12-19 신민용 확정] 명세서 아래 선수단 — 주전(포지션 순) → 후보(포지션 순).
    [{section, pid, name, nat, pos, salary, fee, fee_note, value, only}]
      · salary = 그 기간 연봉: 상반기·하반기 = 그 반기 로스터 연봉 ÷ 2, 전체 = 상반기분 + 하반기분(두 반기 다 있었으면
        1년치, 한 반기만 있었으면 그 반기분만) — 위 '연봉 지출'과 같은 규칙(world_browser.get_team_season_finance).
      · fee = 이 구단에 들어올 때 이적료(그 해까지 마지막 영입 기록), 없으면 None(창단 멤버·유스 등).
      · value = 그 해 추정 몸값(세계 축구 기록실 '최고/최저 몸값'과 같은 값), 없으면 None.
      · only = 전체 보기에서 한 반기에만 있던 선수면 "상반기"/"하반기"."""
    import world_browser as wb
    conn = _conn(conn)
    halves = ("first", "second") if mode == "both" else (mode,)
    lineups, sal = {}, {}
    for h in halves:
        try:
            lineups[h] = wb.get_team_season_lineup(team_id, year, half=(h == "first")) or {}
        except Exception:
            lineups[h] = {}
        try:
            sal[h] = {e["player_id"]: e for e in wb._finance_squad_salaries(conn, team_id, year, h)}
        except Exception:
            sal[h] = {}
    main = "second" if mode == "both" and (lineups.get("second") or {}).get("starters") else halves[0]
    seen, rows = set(), []

    def add(entry, section, pos, only=None):
        pid = entry.get("id")
        if pid is None or pid in seen:
            return
        seen.add(pid)
        salary, value = 0, None
        for h in halves:
            e = sal.get(h, {}).get(pid)
            if e:
                salary += int(round((e.get("salary") or 0) * 0.5))
                if e.get("market_value"):
                    value = e["market_value"]
        if mode == "both" and len([h for h in halves if pid in sal.get(h, {})]) == 1 and \
                not all(sal.get(h) for h in halves):
            # 한쪽 반기 스냅샷 자체가 없는 해(위 '연봉 지출'처럼) — 있는 반기를 1년치로 본다
            salary *= 2
        rows.append({"section": section, "pid": pid, "name": entry.get("display_name") or "",
                     "nat": entry.get("nationality") or "", "pos": pos, "salary": salary, "value": value,
                     "only": only})

    lu = lineups.get(main) or {}
    for e in sorted(lu.get("starters") or [], key=lambda x: _pos_key(x.get("slot"))):
        add(e, "주전", e.get("slot") or e.get("position") or "")
    for e in sorted(lu.get("bench") or [], key=lambda x: _pos_key(x.get("reg_position") or x.get("position"))):
        add(e, "후보", e.get("reg_position") or e.get("position") or "")
    if mode == "both":                       # 다른 반기에만 있던 선수(시즌 중 이적·방출) — 후보 뒤에
        other = "first" if main == "second" else "second"
        olu = lineups.get(other) or {}
        extra = list(olu.get("starters") or []) + list(olu.get("bench") or [])
        for e in sorted(extra, key=lambda x: _pos_key(x.get("slot") or x.get("reg_position") or x.get("position"))):
            add(e, "후보", e.get("slot") or e.get("reg_position") or e.get("position") or "",
                only="상반기" if other == "first" else "하반기")
    fees = _join_fees(conn, team_id, year, [r["pid"] for r in rows])
    for r in rows:
        f = fees.get(r["pid"])
        r["fee"], r["fee_note"] = (f[0], f[1]) if f else (None, "")
    return rows


# ════════════════════════════════════════════════════════════════
# [2026-12-22 신설, 신민용 확정] 구단 운영 창(ui/owner_ops_window.py) — 전부 읽기 전용·난수 없음
# ════════════════════════════════════════════════════════════════
def club_teams(team_id, conn=None):
    """운영 창 선수단 탭에서 고를 팀 — [{id, name, kind, league}] 1군 → B군(부수 높은 순) → 유스.
    kind: "first" / "b" / "youth"."""
    conn = _conn(conn)
    out = []

    def add(tid, kind, name=None):
        r = conn.execute("SELECT t.name, l.name, l.tier FROM teams t LEFT JOIN leagues l ON l.id=t.league_id "
                         "WHERE t.id=?", (tid,)).fetchone()
        if r:
            out.append({"id": int(tid), "name": name or r[0], "kind": kind,
                        "league": f"{r[1]} ({r[2]}부)" if r[1] else "-"})
    add(team_id, "first", CO.display_team_name(team_id, "", conn) or None)
    for b in CO.b_team_ids(team_id, conn):
        add(b, "b")
    for (vid,) in conn.execute("SELECT id FROM teams WHERE parent_team_id=? AND classification_status='VIRTUAL_YOUTH' "
                               "ORDER BY id", (team_id,)).fetchall():
        add(vid, "youth")
    return out


def youth_stages(team_id, conn=None):
    """[2026-12-22 신민용 확정] 유스 선수단을 보여 줄 단계 — [(이름, 최소 나이, 최대 나이)] 높은 단계부터. 유스는 저장된 팀이 구단마다
    하나뿐이라 지금 나이로 화면에서만 나눈다(자료는 그대로 — 해가 바뀌어 나이가 오르면 저절로 다음 단계로 보인다).
      · U-15 자리가 있는 구단: U-15(15세까지) · U-18(16~18세) · U-21(19세 이상)
      · 유스 감독이 한 명뿐인 구단: U-15가 없으므로 U-18(18세까지) · U-21(19세 이상)
      · B군이 있는 구단: U-21이 없으므로 U-18이 맨 위(그 위 나이도 U-18)"""
    import constants as C
    from club import owner_staff as OS
    conn = _conn(conn)
    has15 = any(s["seat"] == "U15" for s in OS.youth_seats(conn, team_id))
    b = conn.execute("SELECT 1 FROM teams WHERE classification_status='AFFILIATE' AND parent_team_id=? LIMIT 1",
                     (team_id,)).fetchone()
    top = 999
    out = [] if b else [("U-21", C.MYV_U18_MAX + 1, top)]
    out.append(("U-18", C.MYV_U15_MAX + 1 if has15 else 0, top if b else C.MYV_U18_MAX))
    if has15:
        out.append(("U-15", 0, C.MYV_U15_MAX))
    return out


def _open_link(conn, table, team_id):
    """지금 재임 중인 줄(manager_id, start_year) — 표가 없는 구세이브·공석이면 None."""
    try:
        return conn.execute(f"SELECT manager_id, start_year FROM {table} WHERE team_id=? AND end_year IS NULL "
                            "AND COALESCE(job_kind,'club')='club' ORDER BY id DESC LIMIT 1", (team_id,)).fetchone()
    except sqlite3.OperationalError:
        return None


def staff_rows(team_id, conn=None):
    """감독·코치 — [{team, job, name, nat, age, ability, style, since, until, salary}] 1군 → B군 → 유스 순.
      · 감독 연봉은 그 해 연봉(명세서 '연봉 지출'에 들어가는 값과 같다). 계약은 만료 연도.
      · 수석코치·유스 감독의 연봉·계약은 owner_staff(소유 구단만) — 아직 계약이 없으면 None.
      · 유스 줄은 지금 앉아 있는 사람이고 seat(자리)·team_id(가상 유스팀)로 교체 창을 연다."""
    import world_browser as wb
    conn = _conn(conn)
    year = _state(conn)[0]
    out = []

    from club import owner_staff as OS
    from club import owner_manager
    clk = owner_manager._now(conn)

    def add(team, job, b, since, until=None, salary=None, coach=False, team_id_=None, nxt=None, seat=None):
        out.append({"team": team, "team_id": team_id_, "job": job, "name": (b or {}).get("display_name") or "공석",
                    "nat": (b or {}).get("nationality") or "", "age": (b or {}).get("age"),
                    "ability": (b or {}).get("ability") or None, "style": "" if coach else (b or {}).get("style_line") or "",
                    "since": since, "until": until, "salary": salary, "vacant": not b, "next": nxt, "seat": seat})
    teams = club_teams(team_id, conn)
    orders = owner_manager.pending_orders(conn)       # 다음 감독이 정해진 팀 — 감독 줄의 next
    for t in [x for x in teams if x["kind"] != "youth"]:
        lk = _open_link(conn, "team_managers", t["id"])
        b = wb.get_manager_brief(lk[0], None, year, conn) if lk else None
        until = salary = None
        if lk:
            r = conn.execute("SELECT contract_until FROM managers WHERE id=?", (lk[0],)).fetchone()
            until = int(r[0]) if r and r[0] else None
            salary = wb._finance_manager_salary(conn, t["id"], year) or None
        o = orders.get(t["id"])
        nxt = None
        if o:                                        # 은퇴를 앞둔 선수는 부임 전이라 감독 행이 없다 — 선수 이름으로
            nxt = _player_names(conn, [o["player_id"]]).get(o["player_id"]) if o.get("player_id") else \
                (wb.get_manager_brief(o["new_manager_id"], None, year, conn) or {}).get("display_name")
        add(t["name"], "감독", b, lk[1] if lk else None, until, salary, team_id_=t["id"], nxt=nxt)
        lk = _open_link(conn, "team_assistants", t["id"])
        b = wb.get_assistant_brief(lk[0], None, year, "club", conn) if lk else None
        nxt = None
        if o and o.get("asst_keep") is not None:       # 다음 감독과 같이 정해 둔 수석(남으면 지금 사람 그대로)
            nid = None if o["asst_keep"] else o.get("new_asst_id")
            nxt = (wb.get_assistant_brief(nid, None, year, "club", conn) or {}).get("display_name") if nid else None
        add(t["name"], "수석코치", b, lk[1] if lk else None, *(OS.coach_terms(conn, t["id"], "assistant", clk) if b else ()),
            coach=True, team_id_=t["id"], nxt=nxt)
    base = teams[0]["name"] if teams else ""
    promised = OS.promised(conn)
    for s in OS.youth_seats(conn, team_id):
        b = wb.get_assistant_brief(s["manager_id"], None, year, "youth", conn) if s["manager_id"] else None
        add(f"{base} 유스", f"{s['title']} 감독", b, s["first_year"],
            *(OS.coach_terms(conn, s["team_id"], s["seat"], clk) if b else ()), coach=True, team_id_=s["team_id"], seat=s["seat"],
            nxt="수석코치로 이동" if s["manager_id"] in promised else None)
    return out


def live_squad(team_id, conn=None, ages=None):
    """지금 이 순간의 선수단 — 주전(포지션 순) → 후보(OVR 순). 주전 11명은 경기 전력과 같은 최적 배치
    (team_plan.club_fill_slots), 역할은 세계 축구 기록실과 같은 formation_logic.compute_squad_roles.
    [{pid, name, nat, age, pos, slot, role, ovr, salary, value, until, loan_from}] — 몸값은 구단 가격과 같은 계산(이번 부수 기준).
    ages=(최소, 최대)면 유스 한 단계만 — 경기를 뛰지 않는 팀이라 주전·역할 없이 포지션 순서로."""
    import world_browser as wb
    from constants import FORMATION_SLOTS
    from economy import display_rank_scope, estimate_transfer_fee
    from squad.formation_logic import compute_squad_roles
    from squad.team_plan import club_fill_slots
    conn = _conn(conn)
    year = _state(conn)[0]
    rows = [dict(zip(("id", "position", "ovr", "age", "foot", "sub_role", "nationality", "salary", "until", "lf"), r))
            for r in conn.execute("""SELECT id, position, ovr, age, foot, sub_role, nationality, salary, contract_end_year,
                                            COALESCE(on_loan_from_team_id, 0) FROM ai_players WHERE team_id=?""", (team_id,))]
    me = conn.execute("SELECT position, ovr, age, foot, sub_role, nationality, salary, contract_end_year FROM my_player "
                      "WHERE id=1 AND current_team_id=?", (team_id,)).fetchone()
    if me:
        rows.append(dict(zip(("id", "position", "ovr", "age", "foot", "sub_role", "nationality", "salary", "until", "lf"),
                             (wb.MY_PLAYER_ID, *me, 0))))
    if ages:
        rows = [p for p in rows if ages[0] <= (p["age"] or 0) <= ages[1]]
    if not rows:
        return []
    slot_of, roles = {}, {}
    if not ages:
        r = conn.execute("SELECT formation FROM teams WHERE id=?", (team_id,)).fetchone()
        slots = FORMATION_SLOTS.get(r[0] if r else "") or FORMATION_SLOTS["4-4-2"]
        placed = club_fill_slots([{"id": p["id"], "position": p["position"] or "CM", "ovr": p["ovr"] or 0,
                                   "foot": p["foot"] or "", "sub_role": p["sub_role"] or ""} for p in rows], slots)
        slot_of = {pl["id"]: slots[i] for i, pl in enumerate(placed) if pl}
        roles = compute_squad_roles([(p["id"], p["position"], p["ovr"], p["age"]) for p in rows], set(slot_of))
    names = _player_names(conn, [p["id"] for p in rows])
    lf = {p["lf"] for p in rows if p["lf"]}
    lf_names = {int(a): b for a, b in conn.execute(
        f"SELECT id, name FROM teams WHERE id IN ({','.join('?' * len(lf))})", sorted(lf))} if lf else {}
    t = CO._team_row(conn, team_id)          # 가상 유스팀은 리그가 없어 None — 몸값 칸은 비운다
    out = []
    with display_rank_scope():
        for p in rows:
            v = None
            if t and p["ovr"]:
                v = int(estimate_transfer_fee(CO._grade_of(t["cname"], t["ngrade"]), t["tier"] or 1, p["ovr"],
                                              country=t["cname"], team_name=t["tname"], position=p["position"] or None,
                                              age=p["age"], year=year) or 0)
            out.append({"pid": p["id"], "name": names.get(p["id"], "?"), "nat": p["nationality"] or "", "age": p["age"],
                        "pos": p["position"] or "", "slot": slot_of.get(p["id"]), "role": roles.get(p["id"]) or "",
                        "ovr": p["ovr"], "salary": int(p["salary"] or 0), "value": v, "until": p["until"] or None,
                        "loan_from": lf_names.get(p["lf"], "")})
    if ages:
        return sorted(out, key=lambda x: (_pos_key(x["pos"]), -(x["ovr"] or 0), x["pid"]))
    return sorted(out, key=lambda x: (x["slot"] is None, _pos_key(x["slot"]) if x["slot"] else 0, -(x["ovr"] or 0), x["pid"]))


def b_team_rows(team_id, conn=None):
    """B군 — [{id, name, league, rank, total, played, n, part}]. part = 구단 가격에 들어간 그 팀 몫."""
    conn = _conn(conn)
    parts = {b["id"]: b["part"] for b in (CO.club_price_parts(team_id, None, conn) or {}).get("b_teams", [])}
    out = []
    for t in club_teams(team_id, conn):
        if t["kind"] != "b":
            continue
        try:
            st = live_standing(t["id"], conn) or {}
        except Exception as e:
            print(f"[구단주] B군 순위 읽기 오류({t['id']}): {e}")
            st = {}
        n = conn.execute("SELECT COUNT(*) FROM ai_players WHERE team_id=?", (t["id"],)).fetchone()[0]
        out.append({"id": t["id"], "name": t["name"], "league": t["league"], "rank": st.get("rank"),
                    "total": st.get("total"), "played": st.get("played") or 0, "n": n, "part": parts.get(t["id"], 0)})
    return out


def transfer_label(typ, inn, loan, fee, same_club=False, own_group=False, until=None):
    """[2026-12-22 신민용 확정] 이적 기록 한 줄의 (구분, 방식).
      영입 = 다른 구단에서 옴 · 매각 = 이적료를 받고 보냄 · 방출 = 이적료 없이 내보냄(계약 해지·자유계약) · 연장 = 재계약 ·
      임대 = 보냄/받음/복귀. 이 다섯에 맞지 않는 것: 교환 = 이적료 없이 선수끼리 맞바꿔 나감 · 승격/이동 = 우리 유스·B군과 오감 ·
      병역 = 입대/제대."""
    typ = typ or ""
    if typ == "연장" or same_club:
        return "연장", f"{until}년까지" if until else "재계약"
    if typ in ("입대", "제대", "진급", "강등"):
        return "병역", typ
    if typ == "임대 복귀":
        return "임대", "임대 복귀"
    if loan:
        base = typ.replace("임대", "").strip()
        return "임대", f"{base} 임대 {'받음' if inn else '보냄'}".strip()
    typ = {"완전 이적": "임대 후 완전 이적", "정원 정리 매각": "정원 정리 이적"}.get(typ, typ)      # 받는 쪽에서 봐도 맞는 말로
    if own_group:
        return ("승격" if inn else "이동"), typ
    if inn:
        return "영입", typ
    if fee > 0:
        return "매각", typ
    if "교환" in typ or "반대급부" in typ:
        return "교환", typ
    return "방출", typ


def recent_transfers(team_id, conn=None, years=2, limit=40):
    """최근 이적 — [{when, in, dir(구분 — transfer_label), name, pos, ovr, other, fee, type(방식)}] 최근부터.
    세계 축구 기록실 구단 재정과 같은 표·같은 제외 규칙(은퇴 대체·임대 연장은 거래가 아님)."""
    import world_browser as wb
    conn = _conn(conn)
    year = _state(conn)[0]
    if not year:
        return []
    ex = tuple(wb._FINANCE_EXCLUDED_TYPES)
    rows = conn.execute(
        f"""SELECT x.year, x.is_mid_season, x.player_id, x.player_position, x.player_ovr, x.from_team_id, x.to_team_id,
                   x.fee, x.is_loan, x.transfer_type, f.name, t.name, x.contract_end_year
            FROM ai_transfer_log x LEFT JOIN teams f ON f.id=x.from_team_id LEFT JOIN teams t ON t.id=x.to_team_id
            WHERE (x.from_team_id=? OR x.to_team_id=?) AND x.year>=? AND COALESCE(x.transfer_type,'') NOT IN
                  ({','.join('?' * len(ex))}) ORDER BY x.year DESC, x.is_mid_season ASC, x.id DESC LIMIT ?""",
        (team_id, team_id, year - years + 1, *ex, int(limit))).fetchall()
    names = _player_names(conn, [r[2] for r in rows])
    own = {int(r[0]) for r in conn.execute("SELECT id FROM teams WHERE parent_team_id=?", (team_id,))}      # 우리 유스·B군
    out = []
    for y, mid, pid, pos, ovr, frm, to, fee, loan, typ, fn, tn, until in rows:
        inn, same = to == team_id, frm == to
        kind, how = transfer_label(typ, inn, loan, int(fee or 0), same, (frm if inn else to) in own, until)
        out.append({"when": f"{y} {'겨울' if mid else '오프시즌'}", "in": inn, "dir": kind,
                    "name": names.get(pid, "?"), "pos": pos or "", "ovr": ovr,
                    "other": "-" if same else (fn if inn else tn) or "-", "fee": int(fee or 0), "type": how})
    return out


def _coach_year_pay(conn, team_id, year):
    """{(manager_id): year 시즌 연봉} — 소유 구단 코치 계약(owner_staff). 계약을 만들기 전 해·소유하지 않은 구단은 비어 있다."""
    from club import owner_staff as OS
    out = {}
    try:
        for mid, sign, until, log in conn.execute("SELECT manager_id, sign_year, until, pay_log FROM club_staff_contracts "
                                                  "WHERE owner_id=? AND sign_year<=? ORDER BY id", (team_id, year)):
            if until >= year:
                out[int(mid)] = OS._salary_in(log, year)
        for mid, sal in conn.execute("SELECT manager_id, salary FROM club_staff_pay WHERE owner_id=? AND year=? AND seat<>'manager'",
                                     (team_id, year)):
            if mid:
                out[int(mid)] = int(sal)
    except sqlite3.OperationalError:
        pass
    return out


def finance_staff_rows(team_id, year, fin, conn=None, mode="both"):
    """명세서 감독·코치 줄 — [{job, name, amount}]. 그 해 1군 감독(연봉 = 명세서 '감독 연봉' 그대로)·수석코치·유스 감독.
    수석·유스 감독은 소유한 뒤의 계약 연봉(반기는 절반) — 그 전 해는 기록이 없어 None."""
    import world_browser as wb
    conn = _conn(conn)
    pay = _coach_year_pay(conn, team_id, year)

    def coach(b):
        v = pay.get(int(b["id"])) if b and b.get("id") else None
        return None if v is None else (v if mode == "both" else int(round(v * 0.5)))
    m = wb.get_team_manager_for_year(team_id, year, conn)
    a = wb.get_team_assistant_for_year(team_id, year, conn)
    out = [{"job": "감독", "name": (m or {}).get("display_name") or "공석",
            "amount": (fin.get("감독 연봉") or {}).get("value") or None},
           {"job": "수석코치", "name": (a or {}).get("display_name") or "공석", "amount": coach(a)}]
    for b in wb.get_team_youth_coaches_for_year(team_id, year, conn):
        out.append({"job": f"{b.get('title') or '유스'} 감독", "name": b.get("display_name") or "?", "amount": coach(b)})
    return out


def finance_years(team_id, conn=None):
    """명세서에서 고를 연도(최근부터) — 리그 기록이 있는 해 + 올해."""
    conn = _conn(conn)
    now = _state(conn)[0]
    try:
        ys = {int(r[0]) for r in conn.execute("SELECT DISTINCT year FROM league_season_standings WHERE team_id=?", (team_id,))
              if r[0] is not None}
    except sqlite3.OperationalError:
        ys = set()
    return sorted(ys | ({now} if now else set()), reverse=True)