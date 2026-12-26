# -*- coding: utf-8 -*-
"""club_finance.py — 소유 구단의 시즌 결산: 인건비 + 운영비 − 구단 수입. [2026-12-23 신설, 신민용 확정 "보통"안]

적용 — 내가 가진 구단만(산 구단·만든 구단). AI 구단은 읽기만 하고 아무것도 바꾸지 않는다. 난수를 쓰지 않는다. 금액은 천원.
비용
  · 인건비 = 1군·B군·유스 선수 연봉 + 감독·코치 연봉(owner_staff) + 내 선수 연봉(내 구단에서 뛸 때).
    선수 연봉은 재정 화면과 같은 방식: 상반기 명단 연봉의 절반 + 결산 때 명단 연봉의 절반.
  · 운영비 = 36억 × (그 리그 감독 평균 연봉(2026년 기준값) ÷ 1억)^0.8 × 운영비 물가 × 규모 배율
    운영비 물가 [2026-12-25 신민용 확정] = 일반 물가(미국 CPI 흐름, 2026=1)와 선수 연봉 시대 지수 중 큰 값 — 선수 연봉은 시대 지수 그대로.
    규모 배율 = √(우리 인건비 ÷ 리그 인건비 중앙값), 0.6~2.0배. 두 인건비 모두 지금 명단의 선수·감독·코치 연봉이고 내 선수는 뺀다.
수입 — 비율 = 1부 95% · 2부 75% · 3부 이하 60%(그 리그의 보통 구단이 비용의 몇 %를 버는가). 기준 비용 = 리그 구단 (인건비 + 운영비)의 중앙값
  · 리그 배분금 = 비율 × 30% × 기준 비용(모든 구단 같은 금액)
  · 스폰서·관중 = 비율 × 70% × 우리 비용(내 선수 연봉은 뺀다 — 내 연봉을 올려 구단 수입을 늘리지 못하게)
  · 성적 보정   = 비율 × 기준 비용 × (1위 +10% ~ 꼴찌 −10%, 순위에 따라 고르게)
  · 운영비 인상분 [2026-12-25 신민용 확정]: 위 세 수입은 운영비를 선수 연봉 시대 지수로 잡았을 때의 값으로 계산하고, 그 구단 운영비가 물가 때문에
    커진 금액(새 운영비 − 시대 지수 운영비)을 스폰서·관중에 그대로 더한다 — 운영비는 현실 물가로 보이되 구단주 부담은 규모·순위·연도와 상관없이
    같다(상금 상한·배당 기준·이적 투자 한도는 새 비용을 따른다). 2026년부터는 두 운영비가 같다.
이적 손익 [2026-12-23 신민용 확정 1단계] — 그 시즌에 확정된 거래의 이적료로 판 돈 − 산 돈을 결산에 넣는다(위 비율·규모 계산과는 무관).
  · 시즌의 범위 = 지난 결산 뒤 ~ 이번 결산 — 직전 연말 이적과 겨울 이적. 이적 기록(ai_transfer_log)과 내 선수 경력(career_entries)의 번호로
    어디까지 셌는지 적어 두므로(club_staff_payroll.tr — 번호는 재사용되지 않는다) 같은 거래를 두 번 세지 않는다.
  · 이적료가 적힌 구단 사이 거래만. 1군·B군·유스끼리 옮긴 것은 뺀다. 임대료는 이적료로 한 번 적힌 금액 그대로(임대 연장은 0원), 분할 지급은 없다.
  · 구단을 산 때 이미 끝난 이적(club_ownership.log_from 이전)과 이 기능을 처음 켜기 전의 이적은 세지 않는다. 이적 판단에는 관여하지 않는다.
  · 1주차에 팔면 아직 결산하지 않은 연말 이적 손익을 매각 때 정산한다(sell_transfers).
대회 상금 [2026-12-23 신민용 확정] — 올해 대륙 대회(챔스·유로파·컨퍼런스급, 대륙 슈퍼컵)와 지난해 말 클럽 월드컵 상금을 결산에 더한다. 금액과
  50% 한도는 club_prize.py. 위 수입·비율 계산과는 무관하다. 클럽 월드컵(46~49주) 상금을 받기 전에 구단을 팔면 이적 손익과 함께 정산한다.
결산 — 리그가 끝난 직후(44주차로 넘어갈 때, owner_staff.settle) 한 해 한 번. 그 시즌에 실제로 뛴 리그와 최종 순위를 쓴다(승강은 이미
  처리돼 teams.league_id는 다음 시즌 리그다). 구단 매매는 1주·45~52주에만 되므로 그 시즌을 운영한 구단주가 정확히 한 번 낸다.
  · 적자: 구단 예산 → 내 재산 → 모자라면 미지급금(매주 먼저 빠지고, 구단을 팔면 매각 대금에서 뺀다). 선수를 강제로 팔지 않는다.
  · 흑자: 구단 예산에 넣고, 밀린 미지급금이 있으면 거기서 먼저 갚는다. 다른 구단으로 옮기지 않는다.
  · 배당 [2026-12-23 신민용 확정]: 흑자로 끝난 결산에서 미지급금까지 다 갚은 뒤, 구단 예산이 그 시즌 비용(내 선수 연봉 제외)의 50%를 넘으면 넘은
    만큼만 내 재산으로 옮긴다(dividend). 적자이거나 비용을 알 수 없으면 없다. 이적 투자금(club_invest)은 따로 보관하는 돈이라 세지 않는다.
  · 창설 준비 중인 구단은 리그가 없어 감독·코치 연봉만 낸다.
  · 감독·코치 연봉은 이 결산 비용에 한 번만 들어간다. 이 기능 전에 시작한 시즌(merged 0)은 예전처럼 감독·코치 연봉만 내고, 그때까지의
    미지급금과 상환 기록은 그대로 남아 새 미지급금과 함께 오래된 해부터 갚는다.
세계 축구 기록실 [2026-12-23 신민용 확정] — record: 내가 결산한 해는 저장된 결산, 그 밖의 구단·연도는 표시용 계산(past: 지난 시즌을 남은
  기록으로 다시 계산 / 올해는 지금 순위 기준 예상). 어느 것도 저장하지 않고 다른 규칙에 쓰지 않는다.
저장 — club_staff_payroll(구단·연도마다 한 줄, owner_staff)에 merged(새 결산 대상) · fin(내역 JSON) · fin_due(적자) · fin_paid(낸 돈)."""
import json
import statistics

OPEX_BASE, OPEX_EXP = 36.0, 0.8            # 억 원(2026년)
SCALE = (0.6, 2.0)
RATIO, RATIO_LOW = {1: 0.95, 2: 0.75}, 0.60
SHARE, COMMERCIAL, MERIT = 0.30, 0.70, 0.10
# 일반 물가(미국 소비자물가 흐름, 2026=1, 대략값) — 사이 연도는 직선으로, 1986년 앞은 첫 값
PRICE_POINTS = ((1986, 0.33), (1995, 0.46), (2001, 0.54), (2010, 0.66), (2020, 0.78), (2026, 1.0))
BUDGET_CAP = 0.50                          # 구단 예산에 쌓아 두는 상한(그 시즌 비용 대비) — 넘으면 배당
_EOK = 100_000
COLS = (("merged", "INTEGER DEFAULT 0"), ("fin", "TEXT"), ("fin_due", "INTEGER DEFAULT 0"), ("fin_paid", "INTEGER DEFAULT 0"),
        ("tr", "TEXT"))                    # 이적 손익을 센 범위 {"from": [이적 기록 번호, 내 경력 번호], "to": 결산한 곳까지 또는 없음}


def create_columns(c):
    have = {r[1] for r in c.execute("PRAGMA table_info(club_staff_payroll)")}
    for name, typ in COLS:
        if name not in have:
            c.execute(f"ALTER TABLE club_staff_payroll ADD COLUMN {name} {typ}")


def ratio(tier):
    return RATIO.get(int(tier), RATIO_LOW)


def price_index(year):
    """운영비에 쓰는 물가 — 일반 물가와 선수 연봉 시대 지수 중 큰 값(2026년 뒤는 시대 지수를 따라 오른다)."""
    from economy import economy_index
    y, p = int(year), PRICE_POINTS
    v = p[0][1] if y <= p[0][0] else p[-1][1]
    for (a, x), (b, z) in zip(p, p[1:]):
        if a < y <= b:
            v = x + (z - x) * (y - a) / (b - a)
    return max(v, economy_index(y))


def _era_share(year):
    """운영비 가운데 선수 연봉 시대 지수만큼의 몫(0~1) — 수입은 이 몫의 운영비로 계산하고 나머지는 그대로 더한다."""
    from economy import economy_index
    return economy_index(year) / price_index(year)


def _era_cost(wages, teams, base, med, year):
    """(시대 지수 운영비, 그때의 기준 비용) — 수입 계산용."""
    old = base * _era_share(year)
    return old, statistics.median(wages[t] + old * _scale(wages[t], med) for t in teams)


# ════════════════════════════════════════════════════════════════
# 리그 기준값
# ════════════════════════════════════════════════════════════════
def _opex_base(conn, lid, year):
    """규모 배율 1인 구단의 운영비. 감독 연봉 식이 기억해 두는 리그 기준값(_BASE_CACHE)은 건드리지 않는다(owner_staff.salary_quote와 같은 이유)."""
    from manager import manager_salary as MS
    tier, country = conn.execute("SELECT l.tier, cn.name FROM leagues l JOIN countries cn ON cn.id=l.country_id WHERE l.id=?", (lid,)).fetchone()
    kept = MS._BASE_CACHE
    MS._BASE_CACHE = {}
    try:
        avg = MS.league_base(conn, lid, tier, country, year, memo={})[1]
    finally:
        MS._BASE_CACHE = kept
    return OPEX_BASE * float(avg) ** OPEX_EXP * price_index(year) * _EOK


def _wages(conn, teams, year, staff=None):
    """{구단: 지금 명단 기준 한 시즌 인건비} — 1군·B군·유스 선수 + 감독·코치, 내 선수는 뺀다(ai_players에 없다).
    staff: 감독·코치 연봉을 이미 어림해 뒀으면 {구단: 연봉}(기록실 표시용)."""
    from club import owner_staff as OS
    teams = [int(t) for t in teams]
    ph = ",".join("?" * len(teams))
    pay = {int(r[0]): int(r[1] or 0) for r in conn.execute(
        f"""SELECT CASE WHEN COALESCE(t.parent_team_id,0)>0 AND t.parent_team_id IN ({ph}) THEN t.parent_team_id ELSE t.id END o, SUM(a.salary)
            FROM teams t JOIN ai_players a ON a.team_id=t.id WHERE t.id IN ({ph}) OR t.parent_team_id IN ({ph}) GROUP BY o""", teams * 3)}
    return {t: pay.get(t, 0) + int(OS.estimate(t, conn, year) if staff is None else staff[t]) for t in teams}


def _scale(wage, med):
    return max(SCALE[0], min(SCALE[1], (wage / med) ** 0.5)) if med > 0 else 1.0


def league(conn, lid, year, teams=None, staff_of=None):
    """그 리그의 기준값 — {"id", "name", "country", "tier", "opex"(배율 1), "wage"(인건비 중앙값), "cost"(기준 비용), "wages"}.
    teams: 그 시즌에 뛴 구단(없으면 지금 소속). 산하팀은 빼고, 산하팀뿐인 리그면 산하팀으로 잰다.
    staff_of(구단들) → {구단: 감독·코치 연봉}: 어림값을 쓸 때(기록실 표시용)."""
    ids = [int(t) for t in teams] if teams else [int(r[0]) for r in conn.execute("SELECT id FROM teams WHERE league_id=? ORDER BY id", (lid,))]
    if not ids:
        return None
    main = [int(r[0]) for r in conn.execute(
        f"SELECT id FROM teams WHERE COALESCE(parent_team_id,0)=0 AND id IN ({','.join('?' * len(ids))}) ORDER BY id", ids)] or ids
    name, tier, country = conn.execute("SELECT l.name, l.tier, cn.name FROM leagues l JOIN countries cn ON cn.id=l.country_id WHERE l.id=?",
                                       (lid,)).fetchone()
    w = _wages(conn, main, year, staff_of(main) if staff_of else None)
    med, base = statistics.median(w.values()), _opex_base(conn, lid, year)
    old, old_cost = _era_cost(w, w, base, med, year)
    return {"id": int(lid), "name": name, "country": country, "tier": int(tier), "opex": base, "wage": med, "wages": w,
            "cost": statistics.median(x + base * _scale(x, med) for x in w.values()), "era_opex": old, "era_cost": old_cost}


# ════════════════════════════════════════════════════════════════
# 한 구단의 결산
# ════════════════════════════════════════════════════════════════
def _my_pay(conn, team_ids):
    r = conn.execute("SELECT current_team_id, salary FROM my_player WHERE id=1").fetchone()
    return int(r[1] or 0) if r and r[0] in team_ids else 0


def _player_pay(conn, owner, year):
    """(선수 연봉, 내 선수 연봉) — 상반기 명단(재정 화면과 같은 기록)의 절반 + 지금 명단의 절반. 상반기 기록이 없으면 지금 명단."""
    import world_browser as wb
    ids = [int(owner)] + [int(r[0]) for r in conn.execute("SELECT id FROM teams WHERE parent_team_id=? ORDER BY id", (owner,))]
    tot = mine = 0.0
    for t in ids:
        now = int(conn.execute("SELECT COALESCE(SUM(salary),0) FROM ai_players WHERE team_id=?", (t,)).fetchone()[0])
        me = _my_pay(conn, (t,))
        old = wb._finance_squad_salaries(conn, t, year, "first")
        if old:
            tot += (sum(int(e.get("salary") or 0) for e in old if not e.get("is_me")) + now) / 2
            mine += (sum(int(e.get("salary") or 0) for e in old if e.get("is_me")) + me) / 2
        else:
            tot, mine = tot + now, mine + me
    return int(round(tot)), int(round(mine))


def compute(players, me, staff, lg, wage, place):
    """결산 내역(dict, 천원). lg None이면 리그에 없는 구단(창설 준비 중) — 비용만. wage: 규모 배율에 쓰는 인건비, place: 1위 +1 ~ 꼴찌 −1."""
    d = {"players": int(players), "me": int(me), "staff": int(staff), "scale": None, "opex": 0, "share": 0, "commercial": 0, "merit": 0}
    if lg:
        k, r = _scale(wage, lg["wage"]), ratio(lg["tier"])
        d.update(scale=round(k, 4), opex=int(round(lg["opex"] * k)), league=lg["name"], tier=lg["tier"], country=lg["country"], ratio=r)
        era = int(round(lg["era_opex"] * k))                # 시대 지수로 잡은 운영비 — 인상분(opex − era)은 수입에 그대로 더한다
        d["share"] = int(round(r * SHARE * lg["era_cost"]))
        d["commercial"] = int(round(r * COMMERCIAL * (d["players"] + d["staff"] + era))) + d["opex"] - era
        d["merit"] = int(round(r * MERIT * place * lg["era_cost"]))
    d["cost"] = d["players"] + d["me"] + d["staff"] + d["opex"]
    d["income"] = d["share"] + d["commercial"] + d["merit"]
    d["net"] = d["cost"] - d["income"]              # + 구단주 부담 / − 흑자
    return d


def _place(rank, total):
    return 1.0 - 2.0 * (rank - 1) / (total - 1) if rank and total and total > 1 else 0.0


# ════════════════════════════════════════════════════════════════
# 이적 손익
# ════════════════════════════════════════════════════════════════
def log_mark(conn):
    """지금까지의 마지막 [이적 기록 번호, 내 선수 경력 번호]."""
    return [int(conn.execute(f"SELECT COALESCE(MAX(id), 0) FROM {t}").fetchone()[0]) for t in ("ai_transfer_log", "career_entries")]


def _family(conn, owner):
    """이 구단 묶음 — 1군과 그 아래 B군·유스팀 전부(닫힌 유스팀 포함)."""
    out, todo = {int(owner)}, [int(owner)]
    while todo:
        kids = [int(r[0]) for r in conn.execute(f"SELECT id FROM teams WHERE parent_team_id IN ({','.join('?' * len(todo))})", todo)]
        todo = [k for k in kids if k not in out]
        out.update(todo)
    return out


def _sum_deals(deals):
    """[(번호, 선수(내 선수는 None), 보낸 팀, 받은 팀, 이적료, 임대인가, 들어왔나)] → 손익 dict. 대표 거래는 임대가 아닌 가장 큰 것."""
    d = {"sold": 0, "bought": 0, "n_sold": 0, "n_bought": 0, "top_sold": None, "top_bought": None}
    for _i, pid, src, dst, fee, loan, inn in deals:
        k = "bought" if inn else "sold"
        d[k] += fee
        d["n_" + k] += 1
        if not loan and (d["top_" + k] is None or fee > d["top_" + k]["fee"]):
            d["top_" + k] = {"pid": pid, "team": src if inn else dst, "fee": fee}
    return d


def _ai_deals(conn, fam, where, args, table="ai_transfer_log"):
    ph = ",".join("?" * len(fam))
    ids = sorted(fam)
    # 구단주 투자금으로 낸 이적료(club_invest.TYPE)는 이미 투자금에서 나갔다 — 산 돈에 넣지 않는다
    rows = conn.execute(f"""SELECT id, player_id, from_team_id, to_team_id, fee, COALESCE(is_loan,0) FROM {table}
                            WHERE (from_team_id IN ({ph}) OR to_team_id IN ({ph})) AND fee>0 AND {where}
                            AND NOT (to_team_id IN ({ph}) AND COALESCE(transfer_type,'')='투자 영입') ORDER BY id""",
                        (*ids, *ids, *args, *ids)).fetchall()
    return [(int(r[0]), int(r[1]), int(r[2]), int(r[3]), int(r[4]), bool(r[5]), r[3] in fam) for r in rows
            if r[2] and r[3] and (r[2] in fam) != (r[3] in fam)]


def _my_deals(conn, fam, pick):
    """내 선수의 거래 가운데 pick(경력 번호, 연도, 주차)인 것 — 경력 줄의 이적료는 그 팀에 들어갈 때 낸 돈, 보낸 팀은 바로 앞 줄의
    팀(world_browser._finance_my_rows와 같은 규칙)."""
    out, prev = [], None
    for i, team, fee, typ, y, w in conn.execute(
            "SELECT id, team_id, COALESCE(transfer_fee,0), COALESCE(transfer_type,''), start_year, COALESCE(start_week,0) FROM career_entries "
            "ORDER BY start_year, start_week, id").fetchall():
        if pick(i, y, w) and fee > 0 and prev and team and (prev in fam) != (team in fam):
            out.append((int(i), None, int(prev), int(team), int(fee), typ == "임대", team in fam))
        prev = team
    return out


def transfers(conn, owner, since, until=None):
    """since(그 번호까지는 이미 셈) 뒤 ~ until(없으면 지금)의 이적 손익 — 이 구단 묶음의 안팎이 바뀌고 이적료가 적힌 거래만."""
    fam = _family(conn, owner)
    until = until or log_mark(conn)
    ai = _ai_deals(conn, fam, "id>? AND id<=?", (since[0], until[0]))
    from club import club_invest
    return dict(_sum_deals(ai + _my_deals(conn, fam, lambda i, _y, _w: since[1] < i <= until[1])),
                **club_invest.sold(conn, owner, fam, ai))          # 투자로 산 선수를 되판 몫(sold에 이미 들어 있음) — 있을 때만


def last_transfers(team_id, conn):
    """아직 내 것이 아닌 구단의 지난 시즌(직전 연말 + 겨울) 이적 손익 — (연도, 손익 dict). 구매 확인 창용."""
    from club import owner_manager as OM
    from club import owner_staff as OS
    clk = OM._now(conn)
    y = clk[0] if OS._over(clk) else clk[0] - 1
    return y, _sum_deals(_ai_deals(conn, _family(conn, team_id), "((year=? AND is_mid_season=0) OR (year=? AND is_mid_season=1))", (y - 1, y)))


def year_transfers(conn, team_id, year):
    """그 시즌(직전 연말 + 겨울) 이적 손익 — 연도로 찾는다(오래된 해는 보관표). 세계 축구 기록실 표시용."""
    fam, y = _family(conn, team_id), int(year)
    import world_browser as wb
    rows = wb.cached_finance_rows(fam, ((y - 1, 0), (y, 1)))          # 화면이 이미 읽어 둔 것이 있으면 그것으로(내용은 같다)
    if rows is None:
        win, args = "((year=? AND is_mid_season=0) OR (year=? AND is_mid_season=1))", (y - 1, y)
        deals = _ai_deals(conn, fam, win, args) + _ai_deals(conn, fam, win, args, "ai_transfer_log_archive")
    else:
        deals = [(0, int(r["player_id"]), int(r["from_team_id"]), int(r["to_team_id"]), int(r["fee"]), bool(r["is_loan"]), r["to_team_id"] in fam)
                 for r in rows if (r["fee"] or 0) > 0 and r["from_team_id"] and r["to_team_id"]
                 and (r["from_team_id"] in fam) != (r["to_team_id"] in fam)
                 and not (r["to_team_id"] in fam and r.get("transfer_type") == "투자 영입")]
    return _sum_deals(deals + _my_deals(conn, fam, lambda _i, a, w: (a == y and w < 44) or (a == y - 1 and w >= 44)))


def _tr(conn, owner, year):
    r = conn.execute("SELECT tr FROM club_staff_payroll WHERE owner_id=? AND year=?", (owner, int(year))).fetchone()
    return json.loads(r[0]) if r and r[0] else None


def _set_tr(conn, owner, year, tr):
    conn.execute("UPDATE club_staff_payroll SET tr=? WHERE owner_id=? AND year=?", (json.dumps(tr), owner, int(year)))


def open_transfers(conn, owner, year):
    """이 해 장부가 이적 손익을 어디서부터 셀지 정한다(이미 정했으면 그대로) — 지난 결산이 센 곳, 구단을 산 때 가운데 뒤쪽.
    둘 다 없으면(이 기능을 처음 켠 해) 지금부터. 이미 결산이 끝난 해의 장부면 끝도 같은 곳으로 닫아 다음 시즌이 이어서 센다."""
    if _tr(conn, owner, year):
        return
    from club import club_owner as CO
    before = _tr(conn, owner, int(year) - 1)
    bought = (CO.current_ownership(owner, conn) or {}).get("log_from")
    marks = ([before["to"]] if before and before.get("to") else []) + ([json.loads(bought)] if bought else [])
    start = [max(m[i] for m in marks) for i in (0, 1)] if marks else log_mark(conn)
    done = conn.execute("SELECT due FROM club_staff_payroll WHERE owner_id=? AND year=?", (owner, int(year))).fetchone()[0] is not None
    _set_tr(conn, owner, year, {"from": start, "to": start if done else None})


def close_transfers(conn, owner, year):
    """시즌 결산 — 여기까지 셌다고 적는다."""
    tr = _tr(conn, owner, year)
    if tr and not tr.get("to"):
        _set_tr(conn, owner, year, dict(tr, to=log_mark(conn)))


def _add_transfers(conn, owner, year, d):
    tr = _tr(conn, owner, year)
    if tr:
        d["tr"] = transfers(conn, owner, tr["from"], tr.get("to"))
        d["transfer"] = d["tr"]["sold"] - d["tr"]["bought"]
        d["net"] -= d["transfer"]
    return d


def _add_prize(conn, team_id, year, d, bought=None):
    """대회 상금을 더한다 — d["prize"](내역), d["award"](금액). 리그가 없는 구단(창설 준비 중)은 상금도 없다."""
    if d["scale"] is not None:
        from club import club_prize
        d["prize"] = club_prize.season_prize(conn, team_id, year, d["cost"] - d["me"], bought)
        d["award"] = d["prize"]["total"]
        d["net"] -= d["award"]
    return d


def _bought(conn, owner):
    from club import club_owner as CO
    o = CO.current_ownership(owner, conn)
    return (o["start_year"], o["start_week"]) if o else None


def _pending_cwc(conn, owner):
    """아직 결산하지 않은 클럽 월드컵 상금 — 마지막으로 결산한 시즌의 연말 대회(결산 전인 새 시즌이면 그 전해 대회)."""
    r = conn.execute("SELECT year, due, COALESCE(merged,0) FROM club_staff_payroll WHERE owner_id=? ORDER BY year DESC LIMIT 1", (owner,)).fetchone()
    if not r or (r[1] is None and not r[2]):
        return 0
    fin = conn.execute("SELECT fin FROM club_staff_payroll WHERE owner_id=? AND fin IS NOT NULL ORDER BY year DESC LIMIT 1", (owner,)).fetchone()
    if not fin:
        return 0
    from club import club_prize
    d = json.loads(fin[0])
    return club_prize.pending_cwc(conn, owner, int(r[0]) - (1 if r[1] is None else 0), d["cost"] - d["me"], _bought(conn, owner))


def pending(conn, owner):
    """지난 결산 뒤 아직 결산하지 않은 이적 손익(1주차면 직전 연말 이적)과 클럽 월드컵 상금 — 지금 팔면 정산할 돈."""
    return _pending_transfers(conn, owner) + _pending_cwc(conn, owner)


def _pending_transfers(conn, owner):
    r = conn.execute("SELECT year, due, COALESCE(merged,0) FROM club_staff_payroll WHERE owner_id=? ORDER BY year DESC LIMIT 1", (owner,)).fetchone()
    tr = _tr(conn, owner, r[0]) if r else None
    if not tr or (r[1] is None and not r[2]):       # 예전 방식으로 끝낼 시즌은 이적 손익을 결산하지 않는다
        return 0
    t = transfers(conn, owner, tr.get("to") or tr["from"])
    return t["sold"] - t["bought"]


def sell_transfers(conn, owner, clk):
    """매각 — 지난 결산 뒤의 이적 손익(1주차 매각이면 직전 연말 이적)과 클럽 월드컵 상금을 정산한다. 남으면 구단 예산에 넣고(매각하며 돌려받는다), 모자라면 구단 예산에서
    먼저 빼고 남은 금액을 돌려준다(매각 대금에서 뺀다). 반환 (손익, 매각 대금에서 뺄 돈)."""
    from club import club_owner as CO
    v = pending(conn, owner)
    note = "매각 전 이적 손익" + (" · 클럽 월드컵 상금" if _pending_cwc(conn, owner) else "")
    if v > 0:
        CO._budget_add(conn, owner, v, "season_in", note, clk[0], clk[1])
    if v >= 0:
        return v, 0
    cover = min(max(0, CO.club_budget(owner, conn)), -v)
    if cover:
        CO._budget_add(conn, owner, -cover, "season_cover", note, clk[0], clk[1])
    if -v > cover:
        conn.execute("INSERT INTO club_budget_log(team_id, year, week, kind, amount, note) VALUES(?,?,?,?,?,?)",
                     (owner, clk[0], clk[1], "season", v + cover, note))
    return v, -v - cover


def season(conn, owner, year, staff=None, staff_of=None):
    """올해 결산(또는 지금까지의 예상) — 그 시즌에 뛰는 리그와 지금 순위로. staff: 확정된 감독·코치 연봉(없으면 지금 사람들 기준).
    staff_of: 내 구단이 아닌 구단의 표시용 예상 — 리그 전체의 감독·코치 연봉을 이 함수의 어림값으로 쓴다(record)."""
    from game_engine import _team_league_id_for_season, get_league_standings
    from club import owner_staff as OS
    owner = int(owner)
    ssn = conn.execute("SELECT current_season FROM season_state WHERE id=1").fetchone()[0]
    lid = _team_league_id_for_season(conn.cursor(), owner, ssn)
    played = lid is not None
    if not played:
        lid = conn.execute("SELECT league_id FROM teams WHERE id=?", (owner,)).fetchone()[0]
    players, me = _player_pay(conn, owner, year)
    if staff is None:
        staff = staff_of([owner])[owner] if staff_of else OS.estimate(owner, conn, year)
    if lid is None:
        return _add_transfers(conn, owner, year, compute(players, me, staff, None, 0, 0))
    rows = get_league_standings(lid, season=ssn, conn=conn) if played else []
    lg = league(conn, lid, year, [r["id"] for r in rows] or None, staff_of)
    rank = next((i for i, r in enumerate(rows, 1) if r["id"] == owner), None)
    if not any(r["wins"] + r["draws"] + r["losses"] for r in rows):
        rank = None                                 # 개막 전 — 중간 순위로 본다
    wage = lg["wages"].get(owner)
    d = compute(players, me, staff, lg, _wages(conn, [owner], year, staff_of([owner]) if staff_of else None)[owner] if wage is None else wage, _place(rank, len(rows)))
    d.update(rank=rank, teams=len(rows) or None)
    return _add_prize(conn, owner, year, _add_transfers(conn, owner, year, d), None if staff_of else _bought(conn, owner))


def outlook(team_id, conn):
    """사면 한 시즌에 낼 돈(예상) — 지금 명단, 다음에 뛸 리그, 중간 순위 기준. 구매 확인 창용."""
    from club import owner_manager as OM
    from club import owner_staff as OS
    year = OS.pay_year(OM._now(conn))
    lid = conn.execute("SELECT league_id FROM teams WHERE id=?", (int(team_id),)).fetchone()[0]
    lg = league(conn, lid, year)
    w = lg["wages"].get(int(team_id)) or _wages(conn, [team_id], year)[int(team_id)]
    staff = int(OS.estimate(team_id, conn, year))
    return compute(w - staff, 0, staff, lg, w, 0)


def league_outlook(league_id, conn):
    """그 리그의 보통 구단이 한 시즌에 낼 돈(예상). 창설 창용."""
    from club import owner_manager as OM
    from club import owner_staff as OS
    lg = league(conn, int(league_id), OS.pay_year(OM._now(conn)))
    return int(round(lg["era_cost"] * (1.0 - ratio(lg["tier"])))) if lg else None


# ════════════════════════════════════════════════════════════════
# 장부
# ════════════════════════════════════════════════════════════════
def starts_merged(conn, owner, year, week):
    """이 해 장부를 새 결산으로 열까 — 시즌 처음부터 가진 구단만. 시즌 중에 이 기능이 처음 켜진 해는 예전 방식(감독·코치 연봉만)으로 끝낸다."""
    if int(week) == 1:
        return True
    from club import club_owner as CO
    o = CO.current_ownership(owner, conn)
    if o and (int(o["start_year"]), int(o["start_week"])) == (int(year), 1):
        return True
    return conn.execute("SELECT 1 FROM club_staff_payroll WHERE owner_id=? AND year=?", (owner, int(year) - 1)).fetchone() is not None


def close(conn, owner, clk, staff):
    """시즌 결산을 적는다(내는 것은 owner_staff.settle이 이어서). 흑자면 구단 예산에 넣는다. 반환 내역."""
    from club import club_owner as CO
    close_transfers(conn, owner, clk[0])
    d = season(conn, owner, clk[0], staff)
    conn.execute("UPDATE club_staff_payroll SET fin=?, fin_due=?, fin_paid=0 WHERE owner_id=? AND year=?",
                 (json.dumps(d, ensure_ascii=False), max(0, d["net"]), owner, clk[0]))
    if d["net"] < 0:
        CO._budget_add(conn, owner, -d["net"], "season_in", f"{clk[0]}시즌 흑자", clk[0], clk[1])
    return d


def dividend(conn, owner, clk, d):
    """결산 d로 미지급금까지 갚은 뒤 — 구단 예산에서 상한을 넘은 금액을 내 재산으로 옮기고 그 금액을 돌려준다(없으면 0). 한 해 한 번.
    예산·재산·기록을 한 묶음으로 처리해, 오류가 나면 모두 되돌리고 배당하지 않는다(결산은 그대로 끝난다)."""
    from club import club_owner as CO
    from club import owner_staff as OS
    if not d or d["net"] >= 0 or d.get("scale") is None or d["cost"] - d["me"] <= 0:
        return 0
    v = CO.club_budget(owner, conn) - int((d["cost"] - d["me"]) * BUDGET_CAP)
    if v <= 0 or debts(conn, owner) or OS.debts(conn, owner) or _dividend_of(conn, owner, clk[0]):
        return 0
    conn.execute("SAVEPOINT club_dividend")
    try:
        CO._budget_add(conn, owner, -v, "dividend", f"{clk[0]}시즌 배당", clk[0], clk[1])
        if conn.execute("UPDATE my_player SET total_assets = total_assets + ? WHERE id=1", (v,)).rowcount != 1:
            raise ValueError("내 재산을 찾지 못함")
    except Exception as e:
        conn.execute("ROLLBACK TO club_dividend")
        print(f"[구단 재정] {clk[0]}년 {owner} 배당 취소(예산 그대로): {e!r}")
        v = 0
    conn.execute("RELEASE club_dividend")
    return v


def _dividend_of(conn, owner, year):
    return -int(conn.execute("SELECT COALESCE(SUM(amount),0) FROM club_budget_log WHERE team_id=? AND year=? AND kind='dividend'",
                             (owner, int(year))).fetchone()[0])


def debts(conn, owner):
    """새 결산의 미지급 [(연도, 남은 금액)] 오래된 해부터."""
    return [(int(y), int(a - b)) for y, a, b in conn.execute(
        "SELECT year, fin_due, fin_paid FROM club_staff_payroll WHERE owner_id=? AND COALESCE(fin_due,0)>COALESCE(fin_paid,0) ORDER BY year",
        (owner,))]


def book(conn, owner, year, pay, clk, source):
    """결산 적자를 갚는다 — source: "budget"(구단 예산) · "assets"(내 재산) · "sale"(매각 대금에서 뺌)."""
    from club import club_owner as CO
    note = f"{year}시즌 결산"
    if source == "budget":
        CO._budget_add(conn, owner, -pay, "season_cover", note, clk[0], clk[1])
    else:
        if source == "assets":
            conn.execute("UPDATE my_player SET total_assets = total_assets - ? WHERE id=1", (pay,))
        conn.execute("INSERT INTO club_budget_log(team_id, year, week, kind, amount, note) VALUES(?,?,?,?,?,?)",
                     (owner, clk[0], clk[1], "season", -pay, note))
    conn.execute("UPDATE club_staff_payroll SET fin_paid = COALESCE(fin_paid,0) + ? WHERE owner_id=? AND year=?", (pay, owner, year))


def view(conn, owner, year):
    """재정 화면용 — 결산 내역에 {"settled", "due", "paid", "from_budget"(적자 중 구단 예산으로 낸 돈)}를 더해 준다. 새 결산 대상이
    아닌 해(예전 방식·소유 전)면 None. 아직 결산 전이면 지금 순위 기준 예상."""
    r = conn.execute("SELECT due, COALESCE(merged,0), fin, COALESCE(fin_due,0), COALESCE(fin_paid,0) FROM club_staff_payroll "
                     "WHERE owner_id=? AND year=?", (owner, year)).fetchone()
    if not r or not r[1]:
        return None
    if r[2]:
        used = conn.execute("SELECT COALESCE(-SUM(amount),0) FROM club_budget_log WHERE team_id=? AND kind='season_cover' AND note=?",
                            (owner, f"{year}시즌 결산")).fetchone()[0]
        div = _dividend_of(conn, owner, year)
        return dict(json.loads(r[2]), settled=True, due=int(r[3]), paid=int(r[4]), from_budget=int(used), **({"dividend": div} if div else {}))
    now = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()[0]
    if r[0] is not None or int(year) != int(now):
        return None
    return dict(season(conn, owner, year), settled=False, due=0, paid=0, from_budget=0)


# ════════════════════════════════════════════════════════════════
# 세계 축구 기록실 — 모든 구단의 연도별 재정(표시용, 읽기 전용)
# ════════════════════════════════════════════════════════════════
def _with_year_transfers(conn, team_id, year, d):
    d["tr"] = year_transfers(conn, team_id, year)
    d["transfer"] = d["tr"]["sold"] - d["tr"]["bought"]
    d["net"] -= d["transfer"]
    return d


def _year_pay(conn, teams, year):
    """{팀: (AI 선수 연봉, 내 선수 연봉, 하반기 AI 선수 연봉)} — 그 해 상·하반기 명단 기록의 평균(한쪽만 있으면 그쪽). 기록이 없는 팀은 없다."""
    from world_browser import MY_PLAYER_ID
    from records import lineup_pack as _lup   # [2026-12-25] 압축본·원문 모두 읽는다
    half = []
    for table in ("team_season_lineup_half", "team_season_lineup"):
        got = {}
        for t, a, b in conn.execute(f"SELECT team_id, slots_json, bench_json FROM hist.{table} WHERE year=? AND team_id IN "
                                    f"({','.join('?' * len(teams))})", (year, *teams)):
            ai = me = 0
            for x in _lup.loads(a, t, year, "slots_json", table.endswith("_half")) + _lup.loads(b, t, year, "bench_json", table.endswith("_half")):
                if x.get("id") == MY_PLAYER_ID:
                    me += int(x.get("salary") or 0)
                elif x.get("id") is not None:
                    ai += int(x.get("salary") or 0)
            if ai or me:
                got[int(t)] = (ai, me)
        half.append(got)
    out = {}
    for t in set(half[0]) | set(half[1]):
        a, b = half[0].get(t) or half[1][t], half[1].get(t) or half[0][t]
        out[t] = (int(round((a[0] + b[0]) / 2)), int(round((a[1] + b[1]) / 2)), b[0])
    return out


def _year_staff(conn, teams, kids, squads, year):
    """{팀: 그 해 감독·코치 연봉} — 감독은 연봉 기록 그대로(기록이 없으면 이 리그 가운데 값), 코치는 과거 연봉 기록이 없어 감독 연봉에 대한 기본
    비율(owner_staff)로 어림한다. squads: 그 해 성인 명단이 있는 팀(B군)."""
    import world_browser as wb
    from club import owner_staff as OS
    pay = {t: wb._finance_manager_salary(conn, t, year) for t in teams}
    med = statistics.median([v for v in pay.values() if v] or [0])
    yth = {}
    under = {k: t for t, v in kids.items() for k in v}
    if under:
        for team, seat, title in conn.execute(
                f"SELECT team_id, seat, COALESCE(MAX(title),'') FROM youth_coach_links WHERE team_id IN ({','.join('?' * len(under))}) "
                "AND start_year<=? AND (end_year IS NULL OR end_year>=?) GROUP BY team_id, seat", (*under, year, year)):
            yth.setdefault(under[int(team)], []).append(OS.RATE_YOUTH.get(title, OS.RATE_YOUTH["U-18"]))
    out = {}
    for t in teams:
        m = pay[t] or med
        out[t] = int(round(m * (1 + OS.RATE_ASSISTANT + sum(yth.get(t, ())))
                           + sum(wb._finance_manager_salary(conn, k, year) * (1 + OS.RATE_B_ASSISTANT) for k in kids[t] if k in squads)))
    return out


def _now_staff(conn, year):
    """올해 다른 구단의 감독·코치 연봉 어림(지난 시즌 다시 계산과 같은 방식) — 유스 코치의 능력 보정까지 하면 나라마다 0.3~0.7초가 걸리는데
    총액의 1%도 안 되는 항목이라, 표시용 예상에는 기본 비율만 쓴다. 내 구단의 예상과 결산은 이것을 쓰지 않는다."""
    def staff_of(teams):
        kids, squads = {int(t): [] for t in teams}, set()
        for k, p, kind in conn.execute("SELECT id, parent_team_id, COALESCE(classification_status,'') FROM teams WHERE parent_team_id IN "
                                       f"({','.join('?' * len(kids))})", tuple(kids)):
            kids[int(p)].append(int(k))
            if kind != "VIRTUAL_YOUTH":
                squads.add(int(k))
        return _year_staff(conn, list(kids), kids, squads, year)
    return staff_of


def past(conn, team_id, year):
    """지난 시즌 결산을 남은 기록(반기 명단 연봉·감독 연봉·최종 순위·이적료)으로 다시 계산한다. 그 해 리그·명단 기록이 없으면 None."""
    from game_engine import get_league_standings
    team_id, year = int(team_id), int(year)
    r = conn.execute("SELECT league_id, season FROM hist.league_season_standings WHERE team_id=? AND year=? LIMIT 1", (team_id, year)).fetchone()
    if not r:
        return None
    lid, rows = int(r[0]), get_league_standings(r[0], season=r[1], conn=conn)
    ids = [int(x["id"]) for x in rows]
    up = {int(a): int(b) for a, b in conn.execute("SELECT id, parent_team_id FROM teams WHERE COALESCE(parent_team_id,0)>0")}
    main = [t for t in ids if t not in up] or ids
    calc = main if team_id in main else main + [team_id]
    kids = {t: [] for t in calc}
    for k, p in up.items():
        if p in kids:
            kids[p].append(k)
    pay = _year_pay(conn, calc + [k for v in kids.values() for k in v], year)
    if team_id not in pay:
        return None
    staff = _year_staff(conn, calc, kids, pay, year)
    total = {t: [sum(pay[k][i] for k in [t] + kids[t] if k in pay) for i in range(3)] for t in calc}
    wages = {t: total[t][2] + staff[t] for t in calc}
    base, med = _opex_base(conn, lid, year), statistics.median(wages[t] for t in main)
    name, tier, country = conn.execute("SELECT l.name, l.tier, cn.name FROM leagues l JOIN countries cn ON cn.id=l.country_id WHERE l.id=?",
                                       (lid,)).fetchone()
    lg = {"name": name, "country": country, "tier": int(tier), "opex": base, "wage": med,
          "cost": statistics.median(wages[t] + base * _scale(wages[t], med) for t in main)}
    lg["era_opex"], lg["era_cost"] = _era_cost(wages, main, base, med, year)
    rank = ids.index(team_id) + 1
    d = compute(total[team_id][0], total[team_id][1], staff[team_id], lg, wages[team_id], _place(rank, len(ids)))
    d.update(rank=rank, teams=len(ids))
    return _add_prize(conn, team_id, year, _with_year_transfers(conn, team_id, year, d))


def record(conn, team_id, year):
    """기록실에 보여줄 그 구단 그 해 재정 — 결산 내역에 "kind"를 붙인다: "mine"(내가 소유한 시즌의 결산 — settled면 확정, 아니면 예상) ·
    "expected"(올해, 예상) · "past"(지난 시즌을 다시 계산). 보여줄 기록이 없으면 None. 아무것도 저장하지 않는다."""
    from club import club_owner as CO
    r = conn.execute("SELECT fin FROM club_staff_payroll WHERE owner_id=? AND year=?", (team_id, year)).fetchone()
    if r and (r[0] or CO.current_ownership(team_id, conn)):
        d = view(conn, team_id, year)
        if d:
            return dict(d, kind="mine")
    now = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()[0]
    if int(year) != int(now):
        d = past(conn, team_id, year)
        return dict(d, kind="past") if d else None
    d = season(conn, team_id, year, staff_of=_now_staff(conn, year))
    if d["scale"] is None:
        return None
    if "tr" not in d:
        _with_year_transfers(conn, team_id, year, d)
    return dict(d, kind="expected")