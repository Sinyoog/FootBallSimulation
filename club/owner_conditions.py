# -*- coding: utf-8 -*-
"""owner_conditions.py — 소유 구단 감독의 조건부 계약(해지권). [2026-12-26 신설 — 감독 계약 2단계, 신민용 확정]

확정 규칙
  · 감독을 선임하거나 직접 재계약할 때 리그 조건 하나와 컵 조건 하나(국내컵 또는 대륙 대회)까지 건다. 자동 재계약에는 조건이 없다.
  · 판정은 OR — 둘 다 걸었으면 하나만 지켜도 달성. 둘 다(하나만 걸었으면 그 하나) 못 지키면 미달.
  · 45주에 한 번 판정한다(컵 41주 · 리그와 자동 승강 43주 · 승강 PO 44주에 모두 끝난다). 시즌마다 따로.
  · 미달 = 경질이 아니라 해지권 — 45~52주에 감독을 바꾸면 감독과 수석코치 위약금이 없다. 안 쓰면 그해로 사라지고 계약은 이어진다.
    자동으로 자르지 않는다. 해지하면 재임 종료 사유가 'cond_fail'(조건 미달 해지)로 경질과 따로 남는다.
  · 계약 마지막 해는 판정하지 않는다(위약금이 원래 없다 — 1단계 owner_manager [계약 만료]). 1단계와는 표도 판정도 따로다.
  · 시즌이 시작된 뒤(그 팀이 한 경기라도 치른 뒤) 부임한 감독은 첫 시즌을 판정하지 않는다.
  · 승강으로 부가 달라진 시즌은 건 리그 조건 대신 그 시즌의 구단 목표(club_goals)로 판정한다. 목표가 없으면 리그 조건은 뺀다.
  · 나가지 못한 컵 조건은 빼고 리그 조건으로 판정한다. 컵 조건만 걸었으면 그 시즌의 구단 목표(리그)로 대신 판정한다.
    그 목표도 없으면 그 시즌은 판정하지 않는다(해지권 없음).
  · 어려운 조건의 대가 — 구단 전력으로 본 기대보다 몇 단계 높은가: 0 이하 없음 · 1 연봉 +10% · 2 연봉 +25% · 3 이상 거절
    (STEP_COST — 초기 실험값). 둘 다 걸면 하나만 지키면 되므로 쉬운 쪽으로 센다.
  · 거절 — 1단계는 감독마다 다르다(ease: 구단 명성·감독 능력과 명성·지금 직장과 계약, 그리고 목표 순위 팀과의 전력 차이), 2단계는 협상 의향(owner_talks.willingness)
    그대로. 거절 여부는 사람·팀·연도마다 고정이고, 2단계를 받아들이는 감독은 1단계도 받아들인다. [2026-12-26 신민용 확정 — 예전 1단계는 100%]
  · 대가는 그 감독 본인의 연봉에만, 계약이 끝날 때까지 — 승강 조정으로 연봉을 새로 정해도 남고(keep_premium), 수석·유스·B군 연봉의
    기준에는 들어가지 않는다(owner_staff.base_salary). 재계약하면 새 계약 연봉에서 다시 정한다(겹쳐 곱하지 않는다).
  · 달성 보너스·자동 연장은 없다(2-B단계).

[구단 기대] 리그 = 시즌 중이면 그 시즌 구단 목표, 아니면 다음 시즌 리그에서 club_goals와 같은 식(시즌 초 전력 teams.exp_strength 순위).
컵 = 그 나라/그 대륙 리그 팀들의 전력 순위(REF_CUP · REF_CONT).

[스위치] constants.OWNER_CONTRACT_COND_ON = False면 화면·판정·위약금 어디에서도 이 파일의 기록을 보지 않는다 — 1단계 버전과 같다.
전역 난수를 쓰지 않는다. 금액 단위는 천원."""
import sqlite3

from club import club_goals as CG

JUDGE_WEEKS = (45, 52)
LEVELS = (3, 2, 1, 0)                                # 리그 조건 — club_goals.LADDER의 자리(3이 가장 어렵다)
CUP_KO = {5: "우승", 4: "결승 진출", 3: "4강 이상", 2: "8강 이상", 1: "16강 이상"}
COMP_KO = {"cup": "국내컵", "cont": "대륙 대회"}
REF_CUP = ((2, 4), (4, 3), (8, 2), (16, 1))          # (전력 순위까지, 기대 단계)
REF_CONT = ((4, 3), (8, 2), (16, 1))
STEP_COST = {0: 1.0, 1: 1.10, 2: 1.25}
# 1단계 조건을 받아들일 확률(ease) — 기준에서 더하고 뺀다
EASE_BASE, EASE_MIN, EASE_MAX = 0.52, 0.05, 0.92
EASE_GAP, EASE_GAP_MAX = 0.09, 6.0                   # 목표 순위 팀보다 전력이 1 모자랄 때마다 뺀다(실패율: 차이 0~2 78% · 2~4 93% · 4 이상 98%)
CUP_RANK = {5: 1, 4: 2, 3: 4, 2: 8, 1: 16}           # 컵 단계를 이루려면 있어야 할 전력 순위
EASE_UP = 0.006                                      # 최근 맡은 구단보다 수준이 1 높은 자리마다(±30까지)
EASE_PRESTIGE = 0.05                                 # 명문 등급 1마다
EASE_ABILITY = 0.014                                 # 이 자리의 기대보다 능력이 1 높을 때마다 빼고 낮으면 더한다(±15까지)
EASE_FAME = 0.004                                    # 명성이 50보다 1 높을 때마다 빼고 낮으면 더한다(±30까지)
EASE_JOB = {"club": -0.24, "nation": -0.24, "coach": -0.04, "assistant": 0.10, "family": 0.10, "rookie": 0.08, "player": 0.04}
EASE_TERM = 0.05                                     # 지금 계약이 한 시즌 더 남아 있을 때마다 뺀다
EASE_JOBLESS = 0.06                                  # 쉬고 있는 1년마다(3년까지)
EASE_TWO = 0.06                                      # 리그와 컵을 둘 다 걸면 길이 둘이라 조금 더 쉽게 받는다
PROMO, RELEG = ("promo", "po_promo", "mil_promo"), ("releg", "po_releg", "mil_releg")

DDL = (
    """CREATE TABLE IF NOT EXISTS club_manager_conds(
        id INTEGER PRIMARY KEY AUTOINCREMENT, team_id INTEGER, manager_id INTEGER, order_id INTEGER, kind TEXT, sign_year INTEGER,
        first_year INTEGER, until INTEGER, tier INTEGER, league_level INTEGER, cup_comp TEXT, cup_level INTEGER,
        mult REAL DEFAULT 1.0, applied INTEGER DEFAULT 1)""",
    """CREATE TABLE IF NOT EXISTS club_manager_cond_results(
        team_id INTEGER, year INTEGER, manager_id INTEGER, cond_id INTEGER, league_ok INTEGER, cup_ok INTEGER, met INTEGER,
        detail TEXT, used INTEGER DEFAULT 0, PRIMARY KEY(team_id, year, manager_id))""",
)
TABLES = ("club_manager_conds", "club_manager_cond_results")
COLS = ("id", "team_id", "manager_id", "order_id", "kind", "sign_year", "first_year", "until", "tier", "league_level", "cup_comp",
        "cup_level", "mult", "applied")


def on():
    import constants
    return bool(getattr(constants, "OWNER_CONTRACT_COND_ON", False))


def create_tables(c):
    for s in DDL:
        c.execute(s)


def _om():
    from club import owner_manager
    return owner_manager


# ════════════════════════════════════════════════════════════════
# 구단 기대와 조건 문구
# ════════════════════════════════════════════════════════════════
def _league(conn, league_id):
    """{"id", "name", "tier", "country_id", "kind", "ctx", "n"} — 구간 크기는 club_goals와 같은 식."""
    r = conn.execute("SELECT id, name, tier, country_id FROM leagues WHERE id=?", (league_id,)).fetchone()
    if not r:
        return None
    kind, upper = CG._league_kinds(conn).get(int(r[0]), ("single", None))
    size = {int(a): int(b) for a, b in conn.execute(
        "SELECT league_id, COUNT(*) FROM teams WHERE league_id IN (?,?) GROUP BY league_id", (r[0], upper or r[0]))}
    n = size.get(int(r[0]), 0)
    return {"id": int(r[0]), "name": r[1], "tier": int(r[2] or 1), "country_id": r[3], "kind": kind, "n": n,
            "ctx": CG.league_bands(kind, n, size.get(upper) if upper else None)}


def _season_goal(conn, team_id, year):
    """그 시즌 구단 목표의 단계(0~3) — 목표가 없으면 None."""
    try:
        r = conn.execute("SELECT ambition, plan_kind FROM team_season_ambition WHERE year=? AND team_id=? AND basis=?",
                         (int(year), int(team_id), CG.PLAN_BASIS)).fetchone()
    except sqlite3.OperationalError:
        return None
    lad = CG.LADDER.get((r[1] if r else "") or "", ())
    return lad.index(r[0]) if r and r[0] in lad else None


def _rank_level(table, rank):
    return next((lv for upto, lv in table if rank and rank <= upto), 0)


def reference(conn, team_id):
    """이 구단에 기대하는 정도 — {"league"(_league), "level", "promo_ok", "cup", "cont", "gap"(조건마다 그 목표 순위 팀보다 모자란 전력)}.
    리그가 없으면(창설 준비 중) None."""
    from data.prestige_clubs import prestige_level
    import constants
    r = conn.execute("""SELECT t.league_id, t.name, cn.name, cn.continent, l.country_id FROM teams t JOIN leagues l ON l.id=t.league_id
                        JOIN countries cn ON cn.id=l.country_id WHERE t.id=?""", (int(team_id),)).fetchone()
    if not r:
        return None
    year, week, _d = _om()._now(conn)
    lg = _league(conn, r[0])
    cls = conn.execute("SELECT COALESCE(classification_status,'NORMAL') FROM teams WHERE id=?", (int(team_id),)).fetchone()[0]
    promo_ok = cls == "NORMAL"
    if cls == "AFFILIATE":                         # 산하팀만 전체 자격표가 필요하다
        rows = conn.execute("""SELECT t.id, t.current_tier, t.classification_status, t.country_id, t.parent_team_id, l.tier AS ltier
                               FROM teams t JOIN leagues l ON l.id=t.league_id ORDER BY t.id""").fetchall()
        promo_ok = bool(CG._promo_ok_map(conn, rows).get(int(team_id), False))
    level = _season_goal(conn, team_id, year) if week < 43 else None        # 43주부터는 다음 시즌 리그 기준
    if level is None:
        order = [int(x[0]) for x in conn.execute(
            "SELECT id FROM teams WHERE league_id=? ORDER BY COALESCE(exp_strength,0) DESC, id", (r[0],))]
        goal, _f = CG.adjust_goal(lg["kind"], CG.base_goal(lg["kind"], lg["ctx"], order.index(int(team_id)) + 1),
                                  prestige_level(r[2], r[1]) or 0, promo_ok, int(getattr(constants, "BIG_CLUB_PRESTIGE_THRESHOLD", 2)))
        level = CG.LADDER[lg["kind"]].index(goal)
    mine = conn.execute("SELECT COALESCE(exp_strength,0) FROM teams WHERE id=?", (int(team_id),)).fetchone()[0]
    q = """SELECT COUNT(*) FROM teams t JOIN leagues l ON l.id=t.league_id JOIN countries cn ON cn.id=l.country_id
           WHERE COALESCE(t.exp_strength,0) > ? AND """
    home = conn.execute(q + "l.country_id=?", (mine, r[4])).fetchone()[0] + 1
    cont = conn.execute(q + "cn.continent=?", (mine, r[3])).fetchone()[0] + 1
    def lack(rows, n):                             # 그 순위 팀보다 모자란 전력(0 이상)
        return max(0.0, float(rows[min(n, len(rows)) - 1][0]) - float(mine)) if rows else 0.0
    q = """SELECT COALESCE(t.exp_strength,0) FROM teams t JOIN leagues l ON l.id=t.league_id JOIN countries cn ON cn.id=l.country_id
           WHERE %s ORDER BY 1 DESC LIMIT 16"""
    top = {"cup": conn.execute(q % "l.country_id=?", (r[4],)).fetchall(), "cont": conn.execute(q % "cn.continent=?", (r[3],)).fetchall()}
    same = conn.execute("SELECT COALESCE(exp_strength,0) FROM teams WHERE league_id=? ORDER BY 1 DESC", (r[0],)).fetchall()
    gap = {(comp, lv): lack(top[comp], n) for comp in top for lv, n in CUP_RANK.items()}
    gap.update({lv: lack(same, CG.target_rank(lg["kind"], lg["ctx"], CG.LADDER[lg["kind"]][lv])) for lv in LEVELS})
    return {"league": lg, "level": level, "promo_ok": promo_ok, "cup": _rank_level(REF_CUP, home), "cont": _rank_level(REF_CONT, cont),
            "gap": gap}


def league_text(lg, level):
    """리그 조건 한 줄 — "4위 이내" · "승격" · "강등 피하기"."""
    if level == 3:
        return "리그 우승" if lg["kind"] in ("top", "single") else "승격"
    if level == 0 and lg["kind"] in ("top", "mid"):
        return "강등 피하기"
    return f"리그 {CG.target_rank(lg['kind'], lg['ctx'], CG.LADDER[lg['kind']][level])}위 이내"


def cup_text(comp, level):
    return f"{COMP_KO[comp]} {CUP_KO[level]}"


def league_options(ref):
    """[(단계, 문구)] 어려운 것부터 — 승격할 수 없는 팀(산하팀)은 승격을 뺀다."""
    lg = ref["league"]
    return [(lv, league_text(lg, lv)) for lv in LEVELS if not (lv == 3 and lg["kind"] in ("mid", "bottom") and not ref["promo_ok"])]


def cup_options():
    return [((comp, lv), cup_text(comp, lv)) for comp in ("cup", "cont") for lv in sorted(CUP_KO, reverse=True)]


def text(cond, lg=None):
    """조건 한 줄 — "리그 4위 이내 또는 국내컵 우승"."""
    out = []
    if cond.get("league") is not None:
        out.append(league_text(lg, cond["league"]))
    if cond.get("cup"):
        out.append(cup_text(*cond["cup"]))
    return " 또는 ".join(out)


# ════════════════════════════════════════════════════════════════
# 계약할 때 — 대가와 판정 시즌
# ════════════════════════════════════════════════════════════════
def started(conn, team_id, year):
    """이번 시즌을 시작했나(이 팀이 한 경기라도 치렀나)."""
    return conn.execute("SELECT 1 FROM match_results WHERE year=? AND home_score>=0 AND (home_team_id=? OR away_team_id=?) LIMIT 1",
                        (int(year), int(team_id), int(team_id))).fetchone() is not None


def ease(source, ability, expected, level, recent_level=None, prestige=0, fame=None, term=0, jobless=0):
    """1단계 어려운 조건을 받아들일 확률 — {"p", "why"(가장 크게 깎은 이유, 없으면 ""), "cut"(그 크기)}. 난수를 쓰지 않는다.
    목표가 얼마나 어려운지(전력 차이)는 조건마다 달라 quote에서 뺀다.
    level·recent_level: 이 구단과 최근 맡은 구단의 수준, fame: 감독 명성(없으면 신인), term: 지금 계약의 남은 시즌, jobless: 쉰 햇수."""
    def lim(v, m):
        return max(-m, min(m, float(v)))
    edge = lim(float(ability or 0) - float(expected), 15)
    parts = [("이 구단이 바라는 수준보다 능력이 높은 감독이라 조건 없이도 갈 곳이 있습니다", -EASE_ABILITY * edge),
             ("명성이 높은 감독이라 성적 조건을 꺼립니다", -EASE_FAME * lim(fame - 50, 30) if fame else 0.0),
             ("최근 맡았던 구단보다 수준이 낮은 자리입니다", EASE_UP * lim(float(level) - float(recent_level), 30) if recent_level else 0.0),
             ("지금 자리가 있어 서두르지 않습니다", EASE_JOB.get(source, 0.0) - EASE_TERM * max(0, min(3, int(term or 0)))),
             ("", EASE_JOBLESS * max(0, min(3, int(jobless or 0)))), ("", EASE_PRESTIGE * float(prestige or 0))]
    low = min(parts, key=lambda x: x[1])
    return {"p": EASE_BASE + sum(v for _t, v in parts), "why": low[0] if low[1] <= -0.05 else "", "cut": max(0.0, -low[1])}


def quote(conn, team_id, cond, years, willing, easy, who, next_year, ref=None):
    """이 조건을 걸면 — {"ok", "reason", "steps", "mult", "first", "until", "judged": [판정하는 시즌]}. 읽기 전용.
    cond = {"league": 단계 또는 None, "cup": (대회, 단계) 또는 None}. years: 계약 기간, next_year: 다음 시즌부터인 계약인가(연말 부임·재계약),
    willing·who: 받아들일 의향과 사람 표시(거절 여부를 고정한다). easy: 그 사람의 ease."""
    from club import owner_talks as OT
    out = {"ok": False, "reason": "", "steps": 0, "mult": 1.0, "first": None, "until": None, "judged": []}
    ref = ref or reference(conn, team_id)
    if not ref:
        return dict(out, reason="리그에 참가한 뒤부터 조건을 걸 수 있습니다")
    year = _om()._now(conn)[0]
    first = year + 1 if next_year or started(conn, team_id, year) else year
    until = year + int(years) - (0 if next_year else 1)
    out.update(first=first, until=until, judged=list(range(first, until)))
    if cond.get("league") is not None and cond["league"] not in [lv for lv, _t in league_options(ref)]:
        return dict(out, reason="이 구단에 걸 수 없는 리그 조건입니다")
    if not out["judged"]:
        return dict(out, reason="판정할 시즌이 없습니다 — 계약 마지막 해와 시즌 중 부임한 첫 시즌은 판정하지 않습니다(기간을 늘려 보세요)")
    steps = [cond["league"] - ref["level"]] if cond.get("league") is not None else []
    if cond.get("cup"):
        steps.append(cond["cup"][1] - ref[cond["cup"][0]])
    st = max(0, min(steps))                          # 하나만 지키면 되므로 쉬운 쪽
    out["steps"] = st
    if st not in STEP_COST:
        return dict(out, reason="이 구단 전력에 비해 너무 어려운 조건이라 받아들이지 않습니다")
    out["mult"] = STEP_COST[st]
    if st >= 1:
        p, why = float(willing), ""
        if st == 1:                                  # 같은 주사위라 2단계를 받는 감독은 1단계도 받는다
            ways = ([(steps[0], ref["gap"][cond["league"]])] if cond.get("league") is not None else []) + (
                [(steps[-1], ref["gap"][tuple(cond["cup"])])] if cond.get("cup") else [])
            hard = EASE_GAP * min(EASE_GAP_MAX, min(g for k, g in ways if k == min(steps)))        # 쉬운 길의 전력 차이
            p = max(p, EASE_MIN, min(EASE_MAX, easy["p"] + (EASE_TWO if len(steps) > 1 else 0.0) - hard))
            why = "이 전력으로는 이루기 어려운 목표라고 봅니다" if hard >= 0.16 and hard >= easy["cut"] else easy["why"]
        if OT._rng("cond_yes", team_id, year, who).random() >= p:
            return dict(out, reason="이 감독은 이만큼 어려운 조건은 받아들이지 않습니다" + (f" — {why}" if why else ""))
    return dict(out, ok=True)


def empty(cond):
    return not cond or (cond.get("league") is None and not cond.get("cup"))


def save(c, team_id, cond, q, kind, year, manager_id=None, order_id=None, applied=1):
    """계약과 함께 저장(커밋은 부른 쪽). 리그 조건은 지금 리그의 부를 같이 적는다 — 승강한 시즌을 가려내려고."""
    tier = c.execute("SELECT l.tier FROM teams t JOIN leagues l ON l.id=t.league_id WHERE t.id=?", (int(team_id),)).fetchone()[0]
    cup = cond.get("cup") or (None, None)
    c.execute("INSERT INTO club_manager_conds(team_id, manager_id, order_id, kind, sign_year, first_year, until, tier, league_level, cup_comp, "
              "cup_level, mult, applied) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (int(team_id), manager_id, order_id, kind, int(year), q["first"], q["until"], tier, cond.get("league"), cup[0], cup[1],
               q["mult"], applied))


def clear_renew(c, team_id, year):
    """올해 고른 "조건 걸고 재계약"의 조건을 지운다(선택을 바꿀 때 — owner_manager.set_plan)."""
    if on():
        c.execute("DELETE FROM club_manager_conds WHERE team_id=? AND kind='renew' AND sign_year=?", (int(team_id), int(year)))


def renew_quote(conn, team_id, cond, ref=None):
    """지금 감독과 조건을 걸고 재계약하면 — quote와 같은 형식."""
    from club import club_owner as CO
    from club import owner_staff as OS
    from club import owner_talks as OT
    OM = _om()
    s = OM._seat(conn, team_id)
    if not s:
        return {"ok": False, "reason": "감독이 없습니다"}
    year = OM._now(conn)[0]
    from data.prestige_clubs import prestige_level
    ab, fame = conn.execute("SELECT COALESCE(manager_ability,0), COALESCE(reputation,0) FROM managers WHERE id=?", (s[1],)).fetchone()
    expected, info = OS._team_req(conn, team_id, year) + OM.ROOKIE_OFFSET, OM._team_info(conn, team_id)
    if not info:
        return {"ok": False, "reason": "리그에 없는 팀"}
    will = OT.willingness(ab, expected)
    easy = ease("renew", ab, expected, info["level"], None, prestige_level(info["country"], info["name"]) or 0, fame)
    return quote(conn, team_id, cond, CO.OWNER_AUTO_RENEW_YEARS, will, easy, f"mgr:{int(s[1])}", True, ref)


def sign_renew(team_id, cond, conn=None):
    """조건을 걸고 재계약 — 1단계의 "재계약" 선택에 조건을 붙인다. {"ok", "reason"}"""
    OM = _om()
    conn, own = OM._with_conn(conn)
    try:
        if not on() or empty(cond):
            return {"ok": False, "reason": "조건이 없습니다"}
        q = renew_quote(conn, team_id, cond)
        if not q["ok"]:
            return q
        r = OM.set_plan(team_id, "renew", conn)
        if not r["ok"]:
            return r
        year = OM._now(conn)[0]
        save(conn, team_id, cond, q, "renew", year, manager_id=int(OM._seat(conn, team_id)[1]), applied=int(q["mult"] == 1.0))
        conn.commit()
        from club import club_owner as CO
        CO._log(f"📜 {OM._team_name(conn, team_id)} 재계약 조건: {text(cond, reference(conn, team_id)['league'])}"
                + (f" (연봉 +{q['mult'] * 100 - 100:.0f}%)" if q["mult"] > 1 else ""), year, OM._now(conn)[1])
        CO.save_soon()
        return dict(q, ok=True)
    finally:
        if own:
            conn.close()


# ════════════════════════════════════════════════════════════════
# 지금 걸려 있는 조건
# ════════════════════════════════════════════════════════════════
def _rows(conn, team_id):
    """이 팀의 조건 기록(최근 것부터) — 연말 부임 계약은 부임한 사람을 예약 기록에서 읽는다."""
    try:
        return [dict(zip(COLS, r)) for r in conn.execute(
            f"""SELECT {', '.join('x.' + k if k != 'manager_id' else 'COALESCE(x.manager_id, o.new_manager_id)' for k in COLS)}
                FROM club_manager_conds x LEFT JOIN club_manager_orders o ON o.id=x.order_id WHERE x.team_id=? ORDER BY x.id DESC""",
            (int(team_id),))]
    except sqlite3.OperationalError:
        return []


def as_cond(x):
    return {"league": x["league_level"], "cup": (x["cup_comp"], int(x["cup_level"])) if x["cup_comp"] else None}


def active(conn, team_id, year, seat=None):
    """지금 감독의 이번 계약에 걸린 조건 — 올해를 판정하지 않더라도 돌려준다(화면용). 없으면 None."""
    s = seat or _om()._seat(conn, team_id)
    if not s:
        return None
    x = next((x for x in _rows(conn, team_id) if x["manager_id"] == int(s[1]) and not (x["kind"] == "renew" and x["sign_year"] >= year)), None)
    return x if x and x["sign_year"] <= year <= x["until"] else None


def pay_mult(conn, team_id, year):
    """그해 이 팀 감독의 연봉에 들어 있는 조건의 대가(배율) — 조건이 없거나 아직 연봉에 넣기 전(재계약 뒤 새해 전)이면 1.0."""
    if not on():
        return 1.0
    x = active(conn, team_id, int(year))
    return float(x["mult"]) if x and x["mult"] and x["applied"] else 1.0


def keep_premium(conn):
    """승강 조정(manager_salary._promotion_adjust — 표시 P·R·L)은 연봉을 새 리그 기준으로 다시 정하면서 조건의 대가를 모른다. 소유 구단에서
    조건 계약 중인 감독만 그 금액에 대가를 한 번 곱하고 표시를 PX·RX·LX로 바꾼다(두 번 곱하지 않는다). AI 구단의 조정은 건드리지 않는다."""
    if not on():
        return
    try:
        teams = [r[0] for r in conn.execute("SELECT DISTINCT team_id FROM club_manager_conds WHERE mult>1 AND applied=1")]
    except sqlite3.OperationalError:
        return
    for t in teams:
        r = conn.execute("""SELECT id, manager_id, COALESCE(contract_log,''), COALESCE(salary_log,'') FROM team_managers WHERE team_id=?
                            AND end_year IS NULL AND COALESCE(job_kind,'club')='club' ORDER BY id DESC LIMIT 1""", (t,)).fetchone()
        if not r:
            continue
        cl, sl = r[2].split(";"), r[3].split(";")
        if len(cl) != len(sl) or not cl[-1] or not sl[-1]:
            continue
        segs, hit = [s.split(":") for s in sl[-1].split("|")], False
        for g in segs[1:]:
            if len(g) < 4 or g[3] not in ("P", "R", "L"):
                continue
            x = active(conn, t, int(g[0]) + 1)
            if x and x["manager_id"] == int(r[1]) and x["applied"] and x["mult"] > 1 and int(cl[-1].split(":")[1]) == int(x["until"]):
                g[1], g[3], hit = str(int(round(int(g[1]) * float(x["mult"])))), g[3] + "X", True
        if hit:
            sl[-1] = "|".join(":".join(g) for g in segs)
            conn.execute("UPDATE team_managers SET salary_log=? WHERE id=?", (";".join(sl), r[0]))


def judged_now(x, contract_until, year):
    """올해 판정하는 계약인가 — 마지막 해와 시즌 중 부임한 첫 시즌은 아니다."""
    return bool(x) and x["first_year"] <= year < min(int(x["until"]), int(contract_until or 0))


def result(conn, team_id, year, manager_id):
    try:
        r = conn.execute("SELECT league_ok, cup_ok, met, detail, used FROM club_manager_cond_results WHERE team_id=? AND year=? AND manager_id=?",
                         (int(team_id), int(year), int(manager_id))).fetchone()
    except sqlite3.OperationalError:
        return None
    return dict(zip(("league_ok", "cup_ok", "met", "detail", "used"), r)) if r else None


def right(conn, team_id, seat=None, clk=None):
    """지금 해지권을 쓸 수 있나 — 스위치가 켜져 있고, 45~52주이고, 올해 판정이 미달이고, 아직 안 썼고, 그 감독이 그대로일 때."""
    if not on():
        return False
    OM = _om()
    year, week, _d = clk or OM._now(conn)
    if not JUDGE_WEEKS[0] <= week <= JUDGE_WEEKS[1]:
        return False
    s = seat or OM._seat(conn, team_id)
    if not s or s[5] or int(s[4]) <= year:
        return False
    r = result(conn, team_id, year, s[1])
    if not r or r["met"] or r["used"]:
        return False
    from club import club_owner as CO
    return int(team_id) in CO.owned_team_ids(conn)


def use(c, team_id, year, manager_id):
    c.execute("UPDATE club_manager_cond_results SET used=1 WHERE team_id=? AND year=? AND manager_id=?", (int(team_id), int(year), int(manager_id)))


# ════════════════════════════════════════════════════════════════
# 판정(45주)
# ════════════════════════════════════════════════════════════════
def league_ok(kind, ctx, level, rank, res, won):
    """리그 조건을 지켰나. res: 승강 결과(world_browser.get_team_season_result), won: 리그 우승인가."""
    if res in PROMO:
        return True
    if res in RELEG:
        return False
    if level == 3:
        return bool(won) if kind in ("top", "single") else False
    if level == 0 and kind in ("top", "mid"):
        return True
    return bool(rank) and rank <= CG.target_rank(kind, ctx, CG.LADDER[kind][level])


def _league_result(conn, team_id, year, x, goal=False):
    """(지켰나 또는 None(판정 제외), 설명). goal: 건 조건 대신 그 시즌 구단 목표로 판정한다(컵에 못 나간 해)."""
    from club import owner_records as OR
    from game_engine import get_league_standings
    st = OR.live_standing(int(team_id), conn)
    if not st or not st.get("played"):
        return None, "리그 기록 없음"
    season = OR._state(conn)[2]
    rank = OR._rank_in(get_league_standings(st["league_id"], season=season, conn=conn), int(team_id))[0]       # 권역 리그도 전체 순위
    lg, level, sub = _league(conn, st["league_id"]), x["league_level"], ""
    if goal:
        level, sub = _season_goal(conn, team_id, year), " — 시즌 목표로 대신 판정"
        if level is None:
            return None, "시즌 목표가 없어 제외"
    elif int(st["tier"]) != int(x["tier"] or 0):
        level, sub = _season_goal(conn, team_id, year), " — 부가 달라져 시즌 목표로 판정"
        if level is None:
            return None, "부가 달라졌고 시즌 목표가 없어 제외"
    ok = league_ok(lg["kind"], lg["ctx"], level, rank, st.get("result"), _om()._won_league(conn, int(team_id), season))
    res = {"promo": " · 승격", "po_promo": " · 승격", "releg": " · 강등", "po_releg": " · 강등"}.get(st.get("result"), "")
    return ok, f"{league_text(lg, level)}{sub}: {st['league']} {rank}위{res} {'달성' if ok else '미달'}"


def cup_stage(conn, team_id, year, comp):
    """그해 도달한 단계(5 우승 · 4 결승 · 3 4강 · 2 8강 · 1 16강 · 0 그 전) — 나가지 않았으면 None."""
    from club import owner_records as OR
    best = None
    for prefix in (("cup",) if comp == "cup" else ("cl", "el", "ecl")):
        for r in OR._comp_rows(conn, int(team_id), prefix, int(year), set(), prefix,
                               OR._team_country(conn, team_id)[1] if comp == "cup" else None, intl=comp != "cup")[0]:
            if r["year"] != int(year):
                continue
            k = r["key"]
            lv = {"champ": 5, "runner": 4, "third": 3, "fourth": 3}.get(r["place"])
            if lv is None:
                lv = ({3: 1, 4: 2, 5: 3, 6: 4}.get(k[0], 0) if comp != "cup" else
                      4 if k[0] == 9 else {-4: 3, -8: 2, -16: 1}.get(k[1], 0) if k[0] == 8 else 0)
            best = lv if best is None else max(best, lv)
    return best


STAGE_KO = {5: "우승", 4: "준우승", 3: "4강", 2: "8강", 1: "16강", 0: "16강 전 탈락"}


def judge(conn, clk):
    """45주부터 — 올해 판정하는 조건을 한 번씩만 판정해 적는다(이미 적은 것은 건너뛴다). 커밋은 부른 쪽. 반환: 새로 판정한 수."""
    year, week, _d = clk
    if not on() or not JUDGE_WEEKS[0] <= week <= JUDGE_WEEKS[1]:
        return 0
    from club import club_owner as CO
    OM = _om()
    n = 0
    for t in sorted(CO.owned_team_ids(conn)):
        s = OM._seat(conn, t)
        if not s or s[5]:
            continue
        x = active(conn, t, year, s)
        if not judged_now(x, s[4], year) or result(conn, t, year, s[1]):
            continue
        l_ok = c_ok = None
        parts = []
        if x["league_level"] is not None:
            l_ok, d = _league_result(conn, t, year, x)
            parts.append(d)
        if x["cup_comp"]:
            lv = cup_stage(conn, t, year, x["cup_comp"])
            c_ok = None if lv is None else lv >= int(x["cup_level"])
            parts.append(f"{cup_text(x['cup_comp'], int(x['cup_level']))}: " + ("참가하지 않아 제외" if lv is None else
                                                                             f"{STAGE_KO[lv]} {'달성' if c_ok else '미달'}"))
            if lv is None and l_ok is None:            # 판정할 것이 남지 않았다 — 그 시즌 구단 목표로 대신
                l_ok, d = _league_result(conn, t, year, x, goal=True)
                parts.append(d)
        got = [v for v in (l_ok, c_ok) if v is not None]
        met = None if not got else int(any(got))
        conn.execute("INSERT OR IGNORE INTO club_manager_cond_results(team_id, year, manager_id, cond_id, league_ok, cup_ok, met, detail) "
                     "VALUES(?,?,?,?,?,?,?,?)", (t, year, int(s[1]), x["id"], None if l_ok is None else int(l_ok),
                                                 None if c_ok is None else int(c_ok), 1 if met is None else met, " / ".join(parts)))
        n += 1
        who = f"{OM._team_name(conn, t)} 감독 {OM._name(conn, s[1])}"
        CO._log(f"📜 {who} 계약 조건 " + ("판정 제외" if met is None else "달성" if met else
                                       f"미달 — {JUDGE_WEEKS[1]}주까지 위약금 없이 해지할 수 있습니다(내 구단 > 운영 > 감독·코치)")
                + f" ({' / '.join(parts)})", year, week)
    return n


def apply_renew_pay(conn, year):
    """새해 1주차(감독 연봉 기록 뒤) — 지난해 조건을 걸고 재계약한 감독의 새 계약 연봉에 대가를 한 번 곱한다. 실제로 재계약된 경우만."""
    if not on():
        return
    for cid, t, mid, mult in conn.execute("SELECT id, team_id, manager_id, mult FROM club_manager_conds WHERE kind='renew' AND applied=0 "
                                          "AND sign_year=?", (int(year) - 1,)).fetchall():
        r = conn.execute("""SELECT id, COALESCE(contract_log,''), COALESCE(salary_log,'') FROM team_managers WHERE team_id=? AND manager_id=?
                            AND end_year IS NULL AND COALESCE(job_kind,'club')='club' ORDER BY id DESC LIMIT 1""", (t, mid)).fetchone()
        if r:
            cl, sl = r[1].split(";"), r[2].split(";")
            if len(cl) != len(sl) or not cl[-1].startswith(f"{int(year) - 1}:") or not sl[-1]:
                continue
            segs = sl[-1].split("|")
            v = segs[0].split(":")                       # 새 계약의 연봉 — 뒤에 승강 조정이 붙어 있으면 그것은 keep_premium이 넣는다
            v[1] = str(int(round(int(v[1]) * float(mult))))
            segs[0] = ":".join(v)
            sl[-1] = "|".join(segs)
            conn.execute("UPDATE team_managers SET salary_log=? WHERE id=?", (";".join(sl), r[0]))
        conn.execute("UPDATE club_manager_conds SET applied=1 WHERE id=?", (cid,))


def on_sell(conn, team_ids):
    """매각 — 그 구단과 B군 감독의 조건을 지운다(되사도 살아나지 않는다). 지난 판정 기록은 남는다."""
    for t in team_ids:
        conn.execute("DELETE FROM club_manager_conds WHERE team_id=?", (int(t),))


# ════════════════════════════════════════════════════════════════
# 화면용
# ════════════════════════════════════════════════════════════════
def next_text(conn, team_id, year):
    """올해 서명해 다음 시즌부터 시작하는 계약(재계약·예약한 새 감독)에 걸린 조건 글 — 없으면 ""."""
    if not on():
        return ""
    x = next((x for x in _rows(conn, team_id) if x["sign_year"] == int(year) and x["first_year"] > int(year)
              and (x["kind"] == "renew" or x["order_id"])), None)
    ref = reference(conn, team_id) if x else None
    return text(as_cond(x), ref["league"]) if ref else ""


def overview(conn, owner):
    """이 구단과 B군 감독에게 걸린 조건 — [{team_id, team, name, text, judged(올해 판정하나), first, until, result, right}]"""
    if not on():
        return []
    from club import club_owner as CO
    OM = _om()
    clk = OM._now(conn)
    owned, out = CO.owned_team_ids(conn), []
    for t in [int(owner)] + list(CO.b_team_ids(owner, conn)):
        s = OM._seat(conn, t) if t in owned else None
        x = active(conn, t, clk[0], s) if s else None
        if not x:
            continue
        r = conn.execute("""SELECT id FROM leagues WHERE tier=? AND country_id=(SELECT l.country_id FROM teams t JOIN leagues l ON l.id=t.league_id
                            WHERE t.id=?)""", (x["tier"], t)).fetchone()
        out.append({"team_id": t, "team": OM._team_name(conn, t), "name": OM._name(conn, s[1]), "text": text(as_cond(x), _league(conn, r[0]) if r else reference(conn, t)["league"]),
                    "judged": judged_now(x, s[4], clk[0]), "first": x["first_year"], "until": min(x["until"], int(s[4])),
                    "result": result(conn, t, clk[0], s[1]), "right": right(conn, t, s, clk) and t not in OM.pending_orders(conn)})
    return out


def rights(conn=None):
    """지금 해지권이 있는 소유 구단 이름 목록(메인 화면 표시용)."""
    if not on():
        return []
    from club import club_owner as CO
    OM = _om()
    conn, own = OM._with_conn(conn)
    try:
        clk = OM._now(conn)
        if not JUDGE_WEEKS[0] <= clk[1] <= JUDGE_WEEKS[1]:
            return []
        wait = OM.pending_orders(conn)
        return [f"{OM._team_name(conn, t)}: {OM._name(conn, OM._seat(conn, t)[1])}" for t in sorted(CO.owned_team_ids(conn))
                if t not in wait and right(conn, t, None, clk)]
    finally:
        if own:
            conn.close()