# -*- coding: utf-8 -*-
"""club_prize.py — 대륙 대회·국내컵 상금. [2026-12-23 신설, 신민용 확정]

기준 — 챔스 참가비 = 그 대륙 상위 5개국 1부 리그의 기준 구단 비용 평균 × 4%. 그해 구단 비용을 그대로 쓰므로 물가를 따로 곱하지 않는다
  (1986~2025년 40시즌 세이브로 확인 — 구단 비용에 대한 비율이 40년 내내 같다).
챔스급 — 참가비를 100으로 보고 리그전 승·무와 오른 단계마다 더한다(STEPS). 유럽과 그 밖의 대륙은 단계별 비율만 다르다.
유로파급 30% · 컨퍼런스급 15%. 대륙 슈퍼컵은 챔스 참가비의 15%(출전) + 5%(우승).
클럽 월드컵 — 유럽 챔스 참가비를 100으로 본다(CWC). 46~49주에 열려 다음 시즌 결산에 넣고, 그 전에 구단을 팔면 매각할 때 정산한다
  (club_finance.sell_transfers). 대회가 끝난 뒤에 산 구단은 받지 않는다.
한도 — 한 시즌에 받는 위 상금의 합계는 그 구단 비용(내 선수 연봉은 뺌)의 50%까지.
국내컵 [같은 날 추가 확정] — 우승 상금 = 그 나라 1부 리그의 기준 구단 비용 × 2%. 최종 성적으로 한 번만 받는다(LADDER · EARLY, 예선은 없음).
  하부 리그 컵은 그 컵에 나오는 가장 높은 부수의 비용으로 같은 방식, 카라바오컵은 국내컵의 10%. 한 시즌 국내 대회 합계는 구단 비용의 20%까지 —
  대륙 대회 한도와는 따로 센다. 산하팀(B군)이 받은 몫은 모구단 결산에 넣지 않는다.
지급 — 내 구단의 44주 결산(club_finance)에만 실제로 들어간다. 다른 구단은 세계 축구 기록실에 표시만 한다. 리그 우승·국내 슈퍼컵 상금은 없다
  (리그 순위는 결산의 성적 보정에 이미 들어 있다). 읽기 전용 · 난수 없음 · 저장하는 것 없음."""
import statistics

FEE = 0.04
TOP = 5
CAP = 0.50
LEVEL = (("cl", 1.0), ("el", 0.30), ("ecl", 0.15))
STEPS = {"유럽": {"fee": 100, "win": 11, "draw": 4, "R16": 55, "QF": 65, "SF": 75, "F": 95, "W": 35},
         None: {"fee": 100, "win": 10, "draw": 3, "R16": 25, "QF": 40, "SF": 60, "F": 200, "W": 300}}
SUPER = (0.15, 0.05)
CWC = {"win": 9, "draw": 4.5, "R16": 33, "QF": 57, "SF": 91, "F": 130, "W": 44}
CWC_FEE, CWC_FEE_OTHER = {"유럽": 110, "남미": 66}, 42
CWC_LAST_WEEK = 49
DOMESTIC, DOMESTIC_CAP, CARABAO = 0.02, 0.20, 0.10
LADDER = {"결승": 0.50, "3·4위전": 0.25, "4강": 0.25, "8강": 0.12, "16강": 0.06}      # 우승 = 1
EARLY = (0.03, 0.015, 0.005)     # 위 단계보다 앞선 본선 라운드 — 바로 앞, 그 앞, 더 앞
KO = (("R16", "16강"), ("QF", "8강"), ("SF", "4강"), ("F", "결승"))
_CAND = 12                       # 상위 5개국을 고를 때 끝까지 계산해 볼 나라 수(선수 연봉 + 운영비로 먼저 추린다)
_MEMO = {}


# ════════════════════════════════════════════════════════════════
# 기준 금액
# ════════════════════════════════════════════════════════════════
def _now(conn):
    return tuple(int(x or 0) for x in conn.execute("SELECT current_year, current_season FROM season_state WHERE id=1").fetchone())


def _stamp(conn, year, live):
    """기억해 둔 기준 금액을 다시 써도 되는지 — 올해는 세이브가 조금이라도 바뀌면, 지난해는 그 해 순위표가 다르면(다른 판) 다시 계산한다."""
    if live:
        import database
        return database._main_mark()
    return tuple(conn.execute("SELECT COUNT(*), SUM(goals_for), SUM(team_id * wins) FROM hist.league_season_standings WHERE year=?",
                              (year,)).fetchone())


def base_fee(conn, continent, year):
    """그 대륙 그 해 챔스 참가비(천원)."""
    now, season = _now(conn)
    year, live = int(year), int(year) == now
    stamp = _stamp(conn, year, live)
    hit = _MEMO.get((continent, year))
    if hit and stamp is not None and hit[0] == stamp:
        return hit[1]
    lids = [int(r[0]) for r in conn.execute(
        "SELECT MIN(l.id) FROM leagues l JOIN countries x ON x.id=l.country_id WHERE l.tier=1 AND x.continent=? GROUP BY x.id ORDER BY 1",
        (continent,))]
    v = FEE * statistics.mean(sorted(_league_costs(conn, lids, year, season if live else None), reverse=True)[:TOP] or [0])
    _MEMO[(continent, year)] = (stamp, v)
    return v


def league_cost(conn, country_id, tier, year):
    """그 나라 그 부수 리그의 그 해 기준 구단 비용(천원). 리그나 기록이 없으면 0."""
    now, season = _now(conn)
    year, live = int(year), int(year) == now
    stamp, key = _stamp(conn, year, live), (int(country_id), int(tier), year)
    hit = _MEMO.get(key)
    if hit and stamp is not None and hit[0] == stamp:
        return hit[1]
    lid = conn.execute("SELECT MIN(id) FROM leagues WHERE country_id=? AND tier=?", (country_id, tier)).fetchone()[0]
    v = (_league_costs(conn, [int(lid)], year, season if live else None) or [0])[0] if lid else 0
    _MEMO[key] = (stamp, v)
    return v


def _league_costs(conn, lids, year, season):
    """그 리그들의 기준 구단 비용(club_finance.league의 "cost"와 같은 식) — 많으면 비싼 쪽 _CAND곳만. 감독·코치 연봉은 기록실과 같은 어림값.
    season: 올해면 지금 시즌 번호(지금 명단과 올해 뛰는 리그로), 지난해면 None(그 해 기록으로)."""
    from club import club_finance as FIN
    if not lids:
        return []
    ph, teams = ",".join("?" * len(lids)), {}
    if season is None:
        rows = conn.execute(f"SELECT league_id, team_id FROM hist.league_season_standings WHERE year=? AND league_id IN ({ph})", (year, *lids))
    else:
        rows = conn.execute(f"SELECT DISTINCT league_id, home_team_id FROM match_results WHERE season=? AND league_id IN ({ph})", (season, *lids))
    for lid, t in rows.fetchall():
        teams.setdefault(int(lid), []).append(int(t))
    up = {int(a): int(b) for a, b in conn.execute("SELECT id, parent_team_id FROM teams WHERE COALESCE(parent_team_id,0)>0")}
    main = {lid: [t for t in sorted(ts) if t not in up] or sorted(ts) for lid, ts in teams.items()}
    kids = {t: [] for ts in main.values() for t in ts}
    for k, p in up.items():
        if p in kids:
            kids[p].append(k)
    if not kids:
        return []
    ids = [*kids, *(k for v in kids.values() for k in v)]
    if season is None:
        pay = {t: v[2] for t, v in FIN._year_pay(conn, ids, year).items()}
        staff_of = lambda ts: FIN._year_staff(conn, ts, {t: kids[t] for t in ts}, pay, year)
    else:
        pay = {int(t): int(v or 0) for t, v in conn.execute(
            f"SELECT team_id, SUM(salary) FROM ai_players WHERE team_id IN ({','.join('?' * len(ids))}) GROUP BY team_id", ids)}
        staff_of = FIN._now_staff(conn, year)
    squad = {t: sum(pay.get(k, 0) for k in [t] + kids[t]) for t in kids}
    opex = {lid: FIN._opex_base(conn, lid, year) * FIN._era_share(year) for lid in main}   # 상금 상한은 시대 지수 운영비 — 운영비 물가 보정은 상금에 넣지 않는다
    cand = sorted(main, key=lambda lid: (-(statistics.median(squad[t] for t in main[lid]) + opex[lid]), lid))[:_CAND]
    out = []
    for lid in cand:
        staff = staff_of(main[lid])
        w = [squad[t] + staff[t] for t in main[lid]]
        med = statistics.median(w)
        out.append(statistics.median(x + opex[lid] * FIN._scale(x, med) for x in w))
    return out


# ════════════════════════════════════════════════════════════════
# 한 구단이 번 상금
# ════════════════════════════════════════════════════════════════
def _league_points(rows, team, stage, steps):
    """리그전(조별리그) 승·무 점수 — 끝난 경기만."""
    p = 0
    for s, h, a, x, y in rows:
        if s == stage and x is not None and y is not None and x >= 0 and y >= 0:
            mine, other = (x, y) if h == team else (y, x)
            p += steps["win"] if mine > other else steps["draw"] if mine == other else 0
    return p


def _run(conn, table, tid, team, won, stage, fee, steps):
    """(점수, 성적) — 지금까지 오른 단계까지."""
    rows = conn.execute(f"SELECT stage, home_team_id, away_team_id, home_score, away_score FROM {table} "
                        "WHERE tournament_id=? AND (home_team_id=? OR away_team_id=?)", (tid, team, team)).fetchall()
    p, last = fee + _league_points(rows, team, stage, steps), "조별리그" if stage == "group" else "리그전"
    seen = {r[0] for r in rows}
    for key, name in KO:
        if key in seen:
            p, last = p + steps[key], name
    if won:
        return p + steps["W"], "우승"
    return p, last


def continental(conn, team, year):
    """그 해 대륙 대회에서 (지금까지) 번 상금 [{"name", "result", "amount"(천원)}]."""
    team, out = int(team), []
    for p, k in LEVEL:
        for tid, ct, name, win in conn.execute(
                f"SELECT t.id, t.continent, t.name, t.winner_team_id FROM {p}_tournaments t JOIN {p}_entries e ON e.tournament_id=t.id "
                "WHERE t.year=? AND e.team_id=? ORDER BY t.id", (year, team)).fetchall():
            steps = STEPS.get(ct) or STEPS[None]
            pts, res = _run(conn, f"{p}_matches", tid, team, win == team, "league", steps["fee"], steps)
            out.append({"name": name, "result": res, "amount": int(round(base_fee(conn, ct, year) * k * pts / 100))})
    for ct, name, win in conn.execute(
            "SELECT DISTINCT t.continent, t.name, t.winner_team_id FROM sc_tournaments t JOIN sc_matches m ON m.tournament_id=t.id "
            "WHERE t.year=? AND (m.home_team_id=? OR m.away_team_id=?)", (year, team, team)).fetchall():
        won = win == team
        out.append({"name": name, "result": "우승" if won else "출전",
                    "amount": int(round(base_fee(conn, ct, year) * (SUPER[0] + (SUPER[1] if won else 0))))})
    return out


def club_world_cup(conn, team, year):
    """year년 클럽 월드컵(46~49주)에서 (지금까지) 번 상금 — 다음 시즌 결산에 들어간다. 안 나갔으면 []."""
    team, out = int(team), []
    for tid, name, win, ct in conn.execute(
            "SELECT t.id, t.name, t.winner_team_id, e.continent FROM cwc_tournaments t JOIN cwc_entries e ON e.tournament_id=t.id "
            "WHERE t.year=? AND e.team_id=? ORDER BY t.id", (year, team)).fetchall():
        pts, res = _run(conn, "cwc_matches", tid, team, win == team, "group", CWC_FEE.get(ct, CWC_FEE_OTHER), CWC)
        out.append({"name": f"{year}년 {name}", "result": res, "amount": int(round(base_fee(conn, "유럽", year) * pts / 100))})
    return out


def domestic(conn, team, year):
    """그 해 국내컵·하부 리그 컵·카라바오컵에서 (지금까지) 번 상금 [{"name", "result", "amount"}] — 최종 성적으로 한 번만."""
    team, out = int(team), []
    for p, basis, rate in (("cup", "NULL", 1.0), ("lower_cup", "t.tier_basis", 1.0), ("carabao", "NULL", CARABAO)):
        for tid, cid, name, win, status, tiers in conn.execute(
                f"SELECT t.id, t.country_id, t.name, t.winner_team_id, t.status, {basis} FROM {p}_tournaments t "
                f"JOIN {p}_entries e ON e.tournament_id=t.id WHERE t.year=? AND e.team_id=? ORDER BY t.id", (year, team)).fetchall():
            part, res = _cup_result(conn, f"{p}_matches", tid, team, win == team, status == "done")
            if part:
                tier = int(str(tiers).split("+")[0]) if tiers else 1
                out.append({"name": name, "result": res,
                            "amount": int(round(league_cost(conn, cid, tier, year) * DOMESTIC * rate * part))})
    return out


def _cup_result(conn, table, tid, team, won, done):
    """(우승 상금에 대한 비율, 성적). 예선에서 떨어졌으면 (0, "")."""
    if won:
        return 1.0, "우승"
    mine = conn.execute(f"SELECT round_idx, round_name FROM {table} WHERE tournament_id=? AND (home_team_id=? OR away_team_id=?)",
                        (tid, team, team)).fetchall()
    late = [(LADDER[n], n) for _i, n in mine if n in LADDER]
    if late:
        v, n = max(late)
        return v, ("준우승" if done else n) if n == "결승" else "4강" if n == "3·4위전" else n
    early = [(i, n) for i, n in mine if not n.startswith("예")]                 # 예선 · 예비 라운드 · 예선 플레이오프는 상금 없음
    if not early:
        return 0, ""
    rounds = conn.execute(f"SELECT DISTINCT round_idx, round_name FROM {table} WHERE tournament_id=?", (tid,)).fetchall()
    order = sorted({i for i, n in rounds if n not in LADDER and not n.startswith("예")}, reverse=True)
    idx, name = max(early)
    if not any(n in LADDER for _i, n in rounds):        # 아직 16강 대진이 안 나왔다 — 몇 라운드 앞인지 모르므로 가장 적은 금액으로 본다
        return EARLY[-1], name
    return EARLY[min(order.index(idx), len(EARLY) - 1)], name


def _capped(items, cost, cap=CAP):
    raw = sum(i["amount"] for i in items)
    return {"items": items, "raw": raw, "total": min(raw, int(max(0, cost) * cap))}


def season_prize(conn, team, year, cost, bought=None):
    """그 시즌 결산에 들어갈 상금 {"items", "raw"(한도 전), "total"(한도 뒤), "home": 그 가운데 국내 대회 {"raw", "total"}} — 올해 대륙 대회 +
    지난해 말 클럽 월드컵(한도 50%), 올해 국내컵(한도 20%, 따로 센다).
    cost: 구단 비용(내 선수 연봉 제외). bought: 내 구단이면 (산 해, 산 주) — 클럽 월드컵이 끝난 뒤에 샀으면 그 상금은 뺀다."""
    year = int(year)
    items = continental(conn, team, year)
    if _had_cwc(year - 1, bought):
        items += club_world_cup(conn, team, year - 1)
    out, home = _capped(items, cost), _capped(domestic(conn, team, year), cost, DOMESTIC_CAP)
    return {"items": out["items"] + home["items"], "raw": out["raw"] + home["raw"], "total": out["total"] + home["total"],
            "home": {"raw": home["raw"], "total": home["total"]}}


def _had_cwc(year, bought):
    return bought is None or (int(bought[0]), int(bought[1])) < (int(year), CWC_LAST_WEEK)


def pending_cwc(conn, team, year, cost, bought):
    """아직 결산하지 않은 year년 클럽 월드컵 상금 — 구단을 팔 때 정산할 돈(한도는 마지막으로 결산한 시즌의 비용으로)."""
    return _capped(club_world_cup(conn, team, year), cost)["total"] if _had_cwc(year, bought) else 0