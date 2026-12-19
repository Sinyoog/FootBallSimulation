# -*- coding: utf-8 -*-
"""owner_records.py — [2026-12-19 신설, 신민용 요청] '내 구단' 상자·내 구단 창이 보여줄 기록(읽기 전용).

  · live_standing   : 이번 시즌 리그 순위(현 순위/전체 팀) + 승강 구역(자동 강등·승강 PO·자동 승격) — 실시간.
  · rank_history    : 시즌별 리그 순위(부수·리그명·전적) — 순위 꺾은선 그래프와 시즌 표.
  · trophy_summary  : 역대 우승을 대회 이름별로 묶어 "K리그1 우승 3회 · K리그2 우승 1회"처럼.
  · statement       : 구단주 명세서(구매·매각·예산 투자/지출/회수 ±)와 평가 손익.
게임 상태·난수는 건드리지 않는다. 승강 인원은 순위표 창(standings_window._compute_zone_colors)과 같은 규칙
(game_engine._get_promotion_policy / _get_po_bracket_size)을 그대로 쓴다."""
import sqlite3

import club_owner as CO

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
    lower = conn.execute("SELECT 1 FROM leagues WHERE country_id=? AND tier=?", (country_id, tier + 1)).fetchone()
    if lower:
        pol = _get_promotion_policy(n)
        if rank > n - pol["auto"]:
            return ZONE_RELEG
        if rank > n - pol["auto"] - pol["po"]:
            return ZONE_RELEG_PO
    upper = conn.execute("SELECT id FROM leagues WHERE country_id=? AND tier=?", (country_id, tier - 1)).fetchone()
    if upper:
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
        out.append({"year": e["year"], "league": e.get("league_name") or "", "tier": tier,
                    "rank": int(e["league_rank"]), "total": int(e.get("league_teams") or 0),
                    "record": e.get("league_record") or "", "pts": e.get("league_pts"),
                    "result": e.get("league_result"), "owned": e["year"] in owned_years, "live": live,
                    "above": above})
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
    r = conn.execute("""SELECT cn.name, cn.id, cn.continent FROM teams t JOIN leagues l ON l.id=t.league_id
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
        if e.get("league_rank") == 1 and e.get("league_name"):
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


_KIND_TEXT = {"invest": "구단 예산 투자", "spend": "구단 예산 지출", "withdraw": "구단 예산 회수"}


def statement(team_id, conn=None):
    """구단주 명세서 — 내 재산 기준 ±. [{year, week, item, amount, note}] (오래된 순)와 요약
    {"paid", "invested", "returned", "budget", "value", "pl"}.
      · 구매 −가격 / 매각 +가격 / 예산 투자 −(내 재산 → 구단 예산) / 예산 회수 +(구단 예산 → 내 재산).
      · 예산 지출은 구단 예산 안에서 나간 돈이라 내 재산 ±에는 넣지 않고 비고로만 보인다.
      · 평가 손익 = 지금 가격 + 남은 예산 + 받은 돈 − 낸 돈(지금 소유 중일 때). 판 뒤면 실현 손익."""
    conn = _conn(conn)
    year_now = _state(conn)[0]
    items = []
    paid = returned = invested = 0
    try:
        owns = conn.execute("""SELECT start_year, start_week, end_year, end_week, price_paid, sale_price
                               FROM club_ownership WHERE team_id=? ORDER BY id""", (team_id,)).fetchall()
    except sqlite3.OperationalError:
        owns = []
    for sy, sw, ey, ew, pp, sp in owns:
        items.append({"year": sy, "week": sw, "item": "구단 구매", "amount": -int(pp or 0), "note": ""})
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
        elif kind == "withdraw":
            items.append({"year": y, "week": w, "item": _KIND_TEXT[kind], "amount": abs(amt), "note": note or ""})
            returned += abs(amt)
        else:
            items.append({"year": y, "week": w, "item": _KIND_TEXT.get(kind, kind or "기타"), "amount": None,
                          "note": (f"예산에서 {abs(amt):,}천원" + (f" · {note}" if note else ""))})
    items.sort(key=lambda it: (it["year"] or 0, it["week"] or 0))
    owning = CO.current_ownership(team_id, conn) is not None
    budget = CO.club_budget(team_id, conn) if owning else 0
    value = (CO.club_price(team_id, year_now, conn) or 0) if owning else 0
    pl = value + budget + returned - paid - invested
    return items, {"paid": paid, "invested": invested, "returned": returned, "budget": budget, "value": value,
                   "pl": pl, "owning": owning}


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