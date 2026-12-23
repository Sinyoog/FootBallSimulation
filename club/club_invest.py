# -*- coding: utf-8 -*-
"""club_invest.py — 구단주 이적 투자. [2026-12-23 신설, 신민용 확정]

구단주가 넣은 투자금으로 감독이 연말에 약한 자리를 추가로 보강한다. 기존 이적시장(ai_lifecycle)은 막지도 바꾸지도 않는다.
투자 — 45~52주, 내 재산 또는 구단 예산(시즌 흑자)에서. 한 시즌에 구단 비용(선수·감독·코치 연봉 + 운영비, 내 선수 연봉은 뺌 — 방금 끝난 시즌)의
  20%까지, 쌓아 두는 돈은 40%까지. 일반 구단 예산과 따로 두어 적자를 메우는 데 쓰이지 않는다. 안 쓴 돈은 다음 시즌으로 넘어가고, 구단을 팔면 돌려받는다.
영입(run_all) — 연도 전환에서 이적시장·감독 시장·포메이션이 모두 정해진 뒤. 한 시즌에 성사된 것만 2명까지.
  · 선발 가운데 약한 자리부터, 그 선수보다 UP 이상 낫고 OVR이 [영입 전 선발 평균 + CAP] 이하인 같은 포지션 선수. 골키퍼는 대상이 아니다.
  · 같은 포지션의 후보 1명이 상대 구단으로 간다(양쪽 인원 그대로). 그 선수가 동의할 때만 — 새 팀에서 포지션 순번이 지금보다 나빠지지 않고 리그 등급이
    2단계 넘게 떨어지지 않아야 한다. 내 가족·임대 선수·올해 온 선수는 보내지 않는다. 안 되면 다른 후보 → 다른 영입 대상 → 다음 자리 순.
  · 외국인 정원·노장·리그 설계 상한·우리보다 강한 리그에서는 못 데려오는 규칙·자리마다 후보 1명은 기존 규칙(함수) 그대로. 내 다른 구단과는 거래하지 않는다.
  · 난수를 쓰지 않는다(계약 기간은 해시) — 투자하지 않으면 아무것도 읽거나 쓰지 않는 것과 같다.
돈 — 투자금·선수 이동·이적 기록·투자 기록은 SAVEPOINT 하나로 묶어, 하나라도 실패하면 전부 되돌린다.
  투자금으로 낸 이적료는 시즌 결산의 산 돈에 넣지 않는다(club_finance). 그 선수를 되판 돈은 결산에 한 번만, 따로 보이게 넣는다.
  구단을 팔 때 투자로 산 선수는 몸값의 2배가 아니라 몸값과 낸 이적료 중 낮은 금액으로 친다(price_cut — founding/club_founding.sale_price).
저장 — 아래 표 3개는 처음 투자할 때 만든다. 표가 없는 세이브는 예전과 완전히 같다. 금액 단위는 천원."""
import collections
import zlib

SEASON_CAP, TOTAL_CAP, MAX_SIGN = 0.20, 0.40, 2
CAP, UP = 3, 3
MAX_GRADE_DROP = 2
TYPE, TYPE_BACK = "투자 영입", "투자 영입(반대급부)"
TABLES = ("club_transfer_fund", "club_transfer_fund_log", "club_transfer_fund_players")
DDL = (
    "CREATE TABLE IF NOT EXISTS club_transfer_fund(team_id INTEGER PRIMARY KEY, balance INTEGER DEFAULT 0)",
    """CREATE TABLE IF NOT EXISTS club_transfer_fund_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT, team_id INTEGER, year INTEGER, week INTEGER,
        kind TEXT, amount INTEGER, source TEXT DEFAULT '', player_id INTEGER)""",      # kind: in(넣음) · buy(영입) · refund(매각 반환)
    """CREATE TABLE IF NOT EXISTS club_transfer_fund_players(
        id INTEGER PRIMARY KEY AUTOINCREMENT, team_id INTEGER, year INTEGER, player_id INTEGER, position TEXT, ovr INTEGER,
        fee INTEGER, log_id INTEGER, old_id INTEGER, old_ovr INTEGER, out_id INTEGER, xi_before REAL, xi_after REAL,
        open INTEGER DEFAULT 1)""",                                                      # open: 이 구단을 판 뒤에는 0
)


# ════════════════════════════════════════════════════════════════
# 저장
# ════════════════════════════════════════════════════════════════
def ready(conn):
    """투자한 적이 있는 세이브인가(표가 있는가)."""
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLES[0],)).fetchone() is not None


def reset(c):
    """새 게임 — 표가 있을 때만 비운다(투자한 적 없는 세이브에는 표가 없다)."""
    if ready(c):
        for t in TABLES:
            c.execute(f"DELETE FROM {t}")


def balance(team_id, conn):
    if not ready(conn):
        return 0
    r = conn.execute("SELECT balance FROM club_transfer_fund WHERE team_id=?", (int(team_id),)).fetchone()
    return int(r[0]) if r else 0


def _move(conn, team_id, delta, kind, year, week, source="", player_id=None):
    """투자금을 늘리거나 줄이고 기록한다. 모자라면 예외(묶음 전체가 되돌아간다)."""
    conn.execute("INSERT OR IGNORE INTO club_transfer_fund(team_id, balance) VALUES(?, 0)", (team_id,))
    if conn.execute("UPDATE club_transfer_fund SET balance = balance + ? WHERE team_id=? AND balance + ? >= 0",
                    (int(delta), team_id, int(delta))).rowcount != 1:
        raise ValueError("투자금 부족")
    conn.execute("INSERT INTO club_transfer_fund_log(team_id, year, week, kind, amount, source, player_id) VALUES(?,?,?,?,?,?,?)",
                 (team_id, year, week, kind, int(delta), source, player_id))


class _Bundle:
    """SAVEPOINT 하나 — 안에서 예외가 나면 그 안에서 한 일을 전부 되돌리고 예외를 그대로 올린다."""

    def __init__(self, conn, name):
        self.c, self.n = conn, name

    def __enter__(self):
        self.c.execute(f"SAVEPOINT {self.n}")

    def __exit__(self, typ, *_a):
        if typ is not None:
            self.c.execute(f"ROLLBACK TO {self.n}")
        self.c.execute(f"RELEASE {self.n}")
        return False


# ════════════════════════════════════════════════════════════════
# 투자
# ════════════════════════════════════════════════════════════════
def season_cost(conn, team_id, year):
    """한도의 기준 — 그 시즌 구단 비용(내 선수 연봉 제외). 리그에 참가한 시즌이 없으면 None."""
    from club import club_finance
    d = club_finance.record(conn, int(team_id), int(year))
    return d["cost"] - d["me"] if d and d.get("scale") is not None else None


def limits(team_id, conn):
    """{"ok", "reason", "cost", "season_cap", "used", "total_cap", "balance", "room"(지금 더 넣을 수 있는 돈), "assets", "budget"}."""
    from club import club_owner as CO
    tid, (year, week) = int(team_id), CO._clock(conn)
    out = {"ok": False, "reason": "", "cost": 0, "season_cap": 0, "used": 0, "total_cap": 0, "room": 0, "balance": balance(tid, conn),
           "assets": CO._assets(conn), "budget": CO.club_budget(tid, conn)}
    if not CO.current_ownership(tid, conn):
        return dict(out, reason="소유한 구단이 아님")
    cost = season_cost(conn, tid, year)
    if not cost:
        return dict(out, reason="리그에 참가해 첫 시즌을 마친 뒤부터 투자 가능")
    if ready(conn):
        out["used"] = int(conn.execute("SELECT COALESCE(SUM(amount),0) FROM club_transfer_fund_log WHERE team_id=? AND year=? AND kind='in'",
                                       (tid, year)).fetchone()[0])
    out.update(cost=int(cost), season_cap=int(cost * SEASON_CAP), total_cap=int(cost * TOTAL_CAP))
    out["room"] = max(0, min(out["season_cap"] - out["used"], out["total_cap"] - out["balance"]))
    if not CO.in_owner_window(week):
        return dict(out, reason=f"이적 투자는 {CO.OWNER_WINDOW_WEEKS[0]}~{CO.OWNER_WINDOW_WEEKS[1]}주에만 가능")
    if not out["room"]:
        return dict(out, reason="이번 시즌 한도를 다 채움" if out["used"] >= out["season_cap"] else "쌓아 둘 수 있는 한도를 다 채움")
    return dict(out, ok=True)


def invest(team_id, amount, source="assets", conn=None):
    """투자금을 넣는다. source: "assets"(내 재산) · "budget"(구단 예산). 도중에 오류가 나면 아무것도 바뀌지 않는다."""
    from club import club_owner as CO
    conn, own = CO._with_conn(conn)
    try:
        tid, amount = int(team_id), int(amount)
        if amount <= 0:
            return CO._fail("금액은 0보다 커야 함")
        lim = limits(tid, conn)
        if not lim["ok"]:
            return CO._fail(lim["reason"])
        if amount > lim["room"]:
            return CO._fail(f"한도 초과 — 지금은 {CO._fmt(lim['room'])}까지", room=lim["room"])
        if amount > lim["assets" if source == "assets" else "budget"]:
            return CO._fail("자산 부족" if source == "assets" else "구단 예산 부족")
        year, week = CO._clock(conn)
        try:
            with _Bundle(conn, "fund_in"):
                for s in DDL:
                    conn.execute(s)
                if source == "assets":
                    if conn.execute("UPDATE my_player SET total_assets = total_assets - ? WHERE id=1 AND total_assets >= ?",
                                    (amount, amount)).rowcount != 1:
                        raise ValueError("자산 부족")
                else:
                    CO._budget_add(conn, tid, -amount, "fund_out", "이적 투자금으로 옮김", year, week)
                _move(conn, tid, amount, "in", year, week, source)
        except Exception as e:
            print(f"[이적 투자] 실패 — 아무것도 바뀌지 않음: {e!r}")
            return CO._fail(f"오류로 취소했습니다(돈은 그대로): {e}")
        conn.commit()
        bal = balance(tid, conn)
        CO._log(f"💼 이적 투자  -{CO._fmt(amount)}  ({'내 재산' if source == 'assets' else '구단 예산'} · 투자금 잔액 {CO._fmt(bal)})", year, week)
        CO.save_soon()
        return {"ok": True, "balance": bal, "room": lim["room"] - amount}
    finally:
        if own:
            conn.close()


# ════════════════════════════════════════════════════════════════
# 연말 추가 영입
# ════════════════════════════════════════════════════════════════
def agrees(rank_now, rank_new, grade_drop):
    """내보낼 선수가 이적에 동의하는가."""
    return rank_new <= rank_now and grade_drop <= MAX_GRADE_DROP


class _World:
    """이 단계에서 쓰는 팀·명단 조회 — 처음 필요할 때 읽고, 영입이 확정되면 그만큼만 고친다."""

    def __init__(self, c, year):
        import ai_lifecycle as AL
        import military_service as MS
        from club import club_finance as FIN
        from club import club_owner as CO
        from constants import get_country_league_grade, get_ovr_range
        from economy import LEAGUE_GRADE_RANK
        from founding import club_founding as CF
        from squad import squad_depth as SD
        from squad import sub_positions as SP
        from squad import team_plan as TP
        from youth import virtual_youth as VY
        self.c, self.year, self.AL, self.SD, self.SP = c, int(year), AL, SD, SP
        self.team = {}
        for t, name, form, tier, cn, cont in c.execute(
                "SELECT t.id, t.name, t.formation, t.current_tier, n.name, n.continent FROM teams t JOIN leagues l ON l.id=t.league_id "
                "JOIN countries n ON n.id=l.country_id").fetchall():
            g, tier = get_country_league_grade(cn), tier or 1
            rng = get_ovr_range(g, tier, cn)
            self.team[int(t)] = {"name": name, "form": SD.fm(form), "tier": tier, "cn": cn, "cont": cont, "grade": g,
                                 "rank": LEAGUE_GRADE_RANK.get(g, 1), "ceil": rng[1] if rng else 43}
        self.closed = set(MS.get_military_team_ids(c)) | set(VY.vids(c)) | set(TP.user_team_ids()) | set(CF.new_teams(c, year))
        for t in CO.owned_team_ids(c, with_b=False):            # 내 구단끼리(B군·유스 포함)는 거래하지 않는다
            self.closed |= FIN._family(c, t)
        self.kin = set()
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='family_members'").fetchone():
            self.kin = {int(r[0]) for r in c.execute("SELECT ai_player_id FROM family_members WHERE ai_player_id IS NOT NULL")}
        self.me = c.execute("SELECT current_team_id, position, ovr FROM my_player WHERE id=1").fetchone()
        _now, self.can_take, self.note = AL._build_foreign_quota_gate(c)
        self.vet = AL._VetFitDB(c, year)
        self._squad, self._pool = {}, {}

    def _row(self, r):
        s = self.SP.entry(r[0]) if self.SP.active() else None
        s = tuple(s) if isinstance(s, (list, tuple)) else s
        return {"id": int(r[0]), "team": int(r[1]), "pos": r[2], "ovr": r[3] or 0, "age": r[4] or 25, "loan": bool(r[5]),
                "moved": r[6] or 0, "nat": r[7] or "", "name": r[8] or "", "sub": s}

    _COLS = "id, team_id, position, ovr, age, on_loan_from_team_id, last_transfer_year, nationality, name"

    def squad(self, t):
        if t not in self._squad:
            self._squad[t] = [self._row(r) for r in self.c.execute(f"SELECT {self._COLS} FROM ai_players WHERE team_id=? ORDER BY id", (t,)).fetchall()]
        return self._squad[t]

    def pool(self, pos):
        """그 포지션의 영입 가능한 선수(OVR 높은 순 → 어린 순)."""
        if pos not in self._pool:
            self._pool[pos] = [p for p in map(self._row, self.c.execute(
                f"SELECT {self._COLS} FROM ai_players WHERE position=? AND team_id IS NOT NULL AND COALESCE(on_loan_from_team_id,0)=0 "
                "ORDER BY ovr DESC, age, id", (pos,)).fetchall())
                if p["team"] in self.team and p["team"] not in self.closed and p["id"] not in self.kin and p["moved"] < self.year]
        return self._pool[pos]

    def lineup(self, t, squad):
        """실제 경기와 같은 방식으로 뽑은 선발 [선수 id(내 선수는 -1)]과 평균 OVR."""
        from constants import FORMATION_SLOTS
        from squad.team_plan import club_fill_slots
        cand = [{"id": p["id"], "position": p["pos"], "ovr": p["ovr"], **self._subs(p["sub"])} for p in squad]
        if self.me and self.me[0] == t:
            cand.append({"id": -1, "position": self.me[1], "ovr": self.me[2] or 0})
        got = [x for x in club_fill_slots(cand, FORMATION_SLOTS[self.team[t]["form"]]) if x]
        return [x["id"] for x in got], sum(x["ovr"] for x in got) / max(1, len(got))

    @staticmethod
    def _subs(s):
        if not s:
            return {}
        return {"sub_pos": s[0], "sub_pos2": s[1]} if isinstance(s, tuple) else {"sub_pos": s}

    def holes(self, t, squad):
        """후보까지 채우지 못한 자리 수(squad_depth와 같은 기준)."""
        pl = {p["id"]: self.SD.accepts(p["pos"], p["sub"]) for p in squad}
        if self.me and self.me[0] == t:
            pl[-1] = self.SD.accepts(self.me[1])
        return len(self.SD.solve(pl, self.SD.demand(self.team[t]["form"]))[0])

    def fee(self, p, t):
        from economy import estimate_transfer_fee
        m = self.team[t]
        return int(estimate_transfer_fee(m["grade"], m["tier"], p["ovr"], country=m["cn"], position=p["pos"], year=self.year, player_id=p["id"]) or 0)

    def fits(self, p, src, dst, out_id):
        """기존 이적 규칙 — 리그 설계 상한·노장. (외국인 정원은 두 선수를 같이 보므로 따로)"""
        return (not self.AL._dst_ceiling_excluded(p["ovr"], self.team[dst]["ceil"])
                and self.vet.ok(p["age"], p["ovr"], p["pos"], dst, (out_id,), pid=p["id"]) and not self.vet.eu_blocked(p["age"], p["nat"], src, dst))

    def swapped(self, p, o):
        """두 선수가 자리를 바꾼 뒤의 (p가 간 팀, o가 간 팀) 명단."""
        a, b = o["team"], p["team"]
        return ([x for x in self.squad(a) if x["id"] != o["id"]] + [dict(p, team=a)],
                [x for x in self.squad(b) if x["id"] != p["id"]] + [dict(o, team=b)])


def _find(w, tid, money, cap, taken):
    """살 선수 하나 — {"p"(영입), "o"(내보냄), "fee", "weak"} 또는 None. taken: 이번에 이미 옮긴 선수."""
    squad, m = w.squad(tid), w.team[tid]
    xi, _avg = w.lineup(tid, squad)
    by = {p["id"]: p for p in squad}
    weak = sorted((by[i] for i in xi if i in by and by[i]["pos"] != "GK"), key=lambda p: (p["ovr"], p["id"]))      # 내 선수 자리는 건드리지 않는다
    holes, tried = w.holes(tid, squad), set()
    for s in weak:
        if (s["pos"], s["ovr"]) in tried:
            continue
        tried.add((s["pos"], s["ovr"]))
        bench0 = sorted((p for p in squad if p["pos"] == s["pos"] and not p["loan"] and p["id"] not in w.kin and p["moved"] < w.year
                         and p["id"] not in taken), key=lambda p: (p["ovr"], p["id"]))
        if not bench0:
            continue
        for p in w.pool(s["pos"]):
            if p["ovr"] > cap:
                continue
            if p["ovr"] < s["ovr"] + UP:
                break
            src = w.team[p["team"]]
            if p["id"] in taken or src["rank"] > m["rank"]:
                continue
            fee = w.fee(p, tid)
            if fee <= 0 or fee > money:
                continue
            new_xi = set(w.lineup(tid, squad + [dict(p, team=tid)])[0])
            if p["id"] not in new_xi:
                continue
            for o in bench0:
                if o["id"] in new_xi:                # 새 선수가 온 뒤에도 선발인 선수는 보내지 않는다
                    continue
                there = [x for x in w.squad(p["team"]) if x["pos"] == o["pos"] and x["id"] != p["id"]]
                now = 1 + sum(x["ovr"] > o["ovr"] for x in squad if x["pos"] == o["pos"])
                if not agrees(now, 1 + sum(x["ovr"] > o["ovr"] for x in there), m["rank"] - src["rank"]):
                    continue
                if not (w.can_take(tid, p["nat"], o["nat"]) and w.can_take(p["team"], o["nat"], p["nat"])):
                    continue
                if not (w.fits(p, p["team"], tid, o["id"]) and w.fits(o, tid, p["team"], p["id"])):
                    continue
                a, b = w.swapped(p, o)
                if w.holes(tid, a) > holes or w.holes(p["team"], b) > w.holes(p["team"], w.squad(p["team"])):
                    continue
                return {"p": p, "o": o, "fee": fee, "weak": s}
    return None


def _transfer(w, season, p, dst, ttype, fee):
    """선수 한 명을 옮기고 이적 기록을 남긴다. 반환 기록 번호."""
    c, y, m = w.c, w.year, w.team[dst]
    sal = w.AL._calc_ai_salary(m["grade"], m["tier"], p["ovr"], m["cn"], m["name"], dst, y)
    lo, hi = w.AL._ai_contract_duration_range(p["age"], ovr=p["ovr"])
    end = y + lo + zlib.crc32(f"invest-c:{p['id']}:{y}".encode()) % (hi - lo + 1)
    if c.execute("UPDATE ai_players SET team_id=?, contract_end_year=?, last_transfer_year=?, salary=? WHERE id=? AND team_id=?",
                 (dst, end, y, sal, p["id"], p["team"])).rowcount != 1:
        raise ValueError(f"선수 {p['id']} 이동 실패")
    return c.execute("INSERT INTO ai_transfer_log(season, year, player_id, player_name, player_position, player_age, player_ovr, from_team_id, "
                     "to_team_id, from_team_prestige, to_team_prestige, from_team_avg_ovr, to_team_avg_ovr, transfer_type, is_mid_season, "
                     "player_role, fee, is_loan, loan_return_year, salary, contract_end_year) VALUES(?,?,?,?,?,?,?,?,?,0,0,0.0,0.0,?,0,'',?,0,0,?,?)",
                     (season, y, p["id"], p["name"], p["pos"], p["age"], p["ovr"], p["team"], dst, ttype, fee, sal, end)).lastrowid


def _sign(w, tid, d):
    """영입 하나를 확정한다 — 두 선수 이동·기록·투자금을 한 묶음으로. 실패하면 전부 되돌아가고 예외가 올라간다."""
    from military_service import clamp_abroad_unserved_contracts
    c, p, o = w.c, d["p"], d["o"]
    season = c.execute("SELECT current_season FROM season_state WHERE id=1").fetchone()[0]
    before = w.lineup(tid, w.squad(tid))[1]
    a, b = w.swapped(p, o)
    with _Bundle(c, "fund_buy"):
        _move(c, tid, -d["fee"], "buy", w.year, 52, "", p["id"])
        log = _transfer(w, season, p, tid, TYPE, d["fee"])
        _transfer(w, season, o, p["team"], TYPE_BACK, 0)
        c.execute("INSERT INTO club_transfer_fund_players(team_id, year, player_id, position, ovr, fee, log_id, old_id, old_ovr, out_id, xi_before, "
                  "xi_after) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (tid, w.year, p["id"], p["pos"], p["ovr"], d["fee"], log, d["weak"]["id"],
                                                               d["weak"]["ovr"], o["id"], before, w.lineup(tid, a)[1]))
        if "대한민국" in (p["nat"], o["nat"]):            # 해외 구단 미필 선수의 계약 상한(기존 규칙)
            clamp_abroad_unserved_contracts(c, w.year + 1)
    src = p["team"]                                       # 여기부터는 확정된 뒤 — 메모리의 명단·정원을 맞춘다
    w.note(tid, p["nat"], o["nat"])
    w.note(src, o["nat"], p["nat"])
    w._squad[tid], w._squad[src] = [dict(x, moved=w.year if x["id"] == p["id"] else x["moved"]) for x in a], b
    for v in w._pool.values():
        v[:] = [x for x in v if x["id"] not in (p["id"], o["id"])]


def run_all(c, year):
    """투자금이 있는 내 구단마다 추가 영입. 반환 알림 문구 목록 — 투자한 적이 없으면 빈 목록(조회 한 번)."""
    if not ready(c):
        return []
    from club import club_owner as CO
    from club import owner_records as OR
    fund = {int(t): int(b) for t, b in c.execute("SELECT team_id, balance FROM club_transfer_fund WHERE balance>0").fetchall()}
    teams = sorted(t for t in CO.owned_team_ids(c, with_b=False) if t in fund)
    if not teams:
        return []
    w, news = _World(c, year), []
    for tid in teams:
        if tid not in w.team:                             # 리그에 없는 구단(준비 중) — 투자금은 그대로 남는다
            continue
        name, done, err = CO.display_team_name(tid, w.team[tid]["name"], c), [], ""
        n = int(c.execute("SELECT COUNT(*) FROM club_transfer_fund_players WHERE team_id=? AND year=?", (tid, int(year))).fetchone()[0])
        try:
            cap = w.lineup(tid, w.squad(tid))[1] + CAP     # 영입 전 선발 평균으로 고정 — 두 번째 영입도 같은 기준
            while n + len(done) < MAX_SIGN:
                d = _find(w, tid, balance(tid, c), cap, {i for x in done for i in (x["p"]["id"], x["o"]["id"])})
                if d is None:
                    break
                _sign(w, tid, d)
                done.append(d)
        except Exception as e:
            import traceback
            err = " · 오류가 나서 남은 영입은 취소(투자금 그대로)"
            print(f"[이적 투자] {year}년 {tid} 영입 취소: {e!r}\n{traceback.format_exc()}")
        nm = OR._player_names(c, [d[k]["id"] for d in done for k in ("p", "o")])
        for d in done:
            news.append(f"💼 투자 영입: {name} ← {nm[d['p']['id']]}({d['p']['pos']}, {w.team[d['p']['team']]['name']})  이적료 {CO._fmt(d['fee'])}"
                        f" · {nm[d['o']['id']]}({d['o']['pos']})은 동의하고 상대 구단으로")
        if err or not done:
            news.append(f"💼 {name}: " + ("조건에 맞는 선수를 찾지 못했습니다" if not done and not err else f"투자 영입 {len(done)}명") + err
                        + f" · 투자금 {CO._fmt(balance(tid, c))}은 다음 시즌으로 넘어갑니다")
    return news


# ════════════════════════════════════════════════════════════════
# 재정·매각 연결
# ════════════════════════════════════════════════════════════════
def players(conn, team_id, only_open=True):
    """투자로 산 선수 기록 [dict](오래된 순)."""
    if not ready(conn):
        return []
    q = "id, year, player_id, position, ovr, fee, log_id, old_id, old_ovr, out_id, xi_before, xi_after, open"
    return [dict(zip(q.split(", "), r)) for r in conn.execute(
        f"SELECT {q} FROM club_transfer_fund_players WHERE team_id=?" + (" AND open=1" if only_open else "") + " ORDER BY id", (int(team_id),)).fetchall()]


def _left_at(conn, fam, pid, log_id):
    """그 영입 뒤 처음으로 이 구단 묶음을 (임대가 아니게) 떠난 이적 기록 번호 — 아직 우리 선수면 None."""
    ph = ",".join("?" * len(fam))
    ids = [r[0] for t in ("ai_transfer_log", "ai_transfer_log_archive") for r in conn.execute(
        f"SELECT MIN(id) FROM {t} WHERE player_id=? AND id>? AND COALESCE(is_loan,0)=0 AND from_team_id IN ({ph}) AND to_team_id NOT IN ({ph}) "
        "AND COALESCE(transfer_type,'') NOT LIKE '임대%'", (pid, log_id, *fam, *fam)) if r[0] is not None]
    return min(ids) if ids else None


def sold(conn, team_id, fam, deals):
    """이적 손익(club_finance.transfers)의 거래 가운데 투자로 산 선수를 되판 것 {"inv_sold", "n_inv"} — 없으면 {}."""
    mine = collections.defaultdict(list)
    for r in players(conn, team_id):
        mine[r["player_id"]].append(r["log_id"])
    n = v = 0
    for i, pid, _src, _dst, fee, loan, inn in deals:
        if pid in mine and not inn and not loan and any(_left_at(conn, fam, pid, g) == i for g in mine[pid]):
            n, v = n + 1, v + fee
    return {"inv_sold": v, "n_inv": n} if n else {}


def price_cut(conn, team_id, year):
    """구단을 팔 때 구단 가격에서 뺄 돈 — 투자로 산 선수가 아직 있으면 [몸값 × 2] 대신 [몸값과 낸 이적료 중 낮은 금액]으로 치게."""
    rows = players(conn, team_id)
    if not rows:
        return 0
    from club import club_finance as FIN
    from club import club_owner as CO
    from economy import display_rank_scope
    fam, cut = FIN._family(conn, team_id), 0.0
    with display_rank_scope():
        for r in rows:
            p = conn.execute("SELECT team_id, ovr, age, position FROM ai_players WHERE id=?", (r["player_id"],)).fetchone()
            if not p or p[0] not in fam or _left_at(conn, fam, r["player_id"], r["log_id"]) is not None:
                continue
            t = CO._team_row(conn, p[0])
            if not t or (p[0] != int(team_id) and p[0] not in CO.b_team_ids(team_id, conn)):
                continue                                   # 유스팀에 있으면 구단 가격에 들어 있지 않다
            tiers = CO._played_tiers(conn, t["id"], t["tier"], year)
            g = CO._grade_of(t["cname"], t["ngrade"])
            v = sum(CO._squad_value([(p[1], p[2], p[3])], g, k, t["cname"], t["tname"], year) for k in tiers) / len(tiers)
            cut += v * CO.CLUB_PRICE_MULT - min(v, r["fee"])
    return int(-(-cut // 1))


def on_sell(conn, team_id, clk):
    """구단 매각 — 안 쓴 투자금을 돌려줄 금액으로 내준다(재산에 더하는 것은 sell_club). 투자 영입 기록은 닫는다."""
    if not ready(conn):
        return 0
    v = balance(team_id, conn)
    if v:
        _move(conn, int(team_id), -v, "refund", clk[0], clk[1])
    conn.execute("UPDATE club_transfer_fund_players SET open=0 WHERE team_id=?", (int(team_id),))
    return v


def history(conn, team_id):
    """[(연도, 주, 종류, 금액, 출처, 선수 id)] — 명세서용."""
    if not ready(conn):
        return []
    return [tuple(r) for r in conn.execute("SELECT year, week, kind, amount, source, player_id FROM club_transfer_fund_log WHERE team_id=? ORDER BY id",
                                           (int(team_id),))]