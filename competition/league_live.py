# -*- coding: utf-8 -*-
"""[2026-12-01 신설, 신민용 확정 — A안 + 시즌 기록 일치] 내 리그 실시간 득점·도움 기록.

배경: AI끼리 리그 경기는 공식 계산이라 스코어만 나오고 득점자가 없다. AI 선수의 시즌 골·도움은 43주차에
포지션·팀 강도로 한꺼번에 추정한다(ai_lifecycle._snapshot_season_ratings). 그래서 시즌 중에는 리그 득점 순위를
보여 줄 수 없었다.

규칙(내가 뛰는 리그만 — 다른 리그는 예전 43주차 추정 그대로):
  · 내 팀 경기: 경기 엔진의 실제 득점·도움(real_stats, comp "league") — 여기서는 건드리지 않는다.
  · AI끼리 경기: 공식 계산으로 스코어가 나오면 그 팀 골 수만큼 득점자를, 골마다 도움 여부와 도움자를 뽑아
    league_live_stats에 쌓는다. 득점 합계 = 그 팀 골 수(정확히), 도움 ≤ 골, 도움자 ≠ 득점자.
    사용자 감독·구단주 팀 경기처럼 엔진으로 돈 AI 경기는 엔진 기록을 그대로 쌓는다(sim 넘김).
    같은 경기를 두 번 쌓지 않는다 — 내 팀 경기는 이 경로를 아예 타지 않는다.
  · 득점자·도움자 비중 = 43주차 추정과 같은 기준: 그 주 주전 11명(자리 = 포메이션 슬롯, 1)·교체 명단(0.6)·
    나머지 선수(0.35)에 포지션별 기대치(constants.EST_POS_GOAL/ASSIST) + 세부 역할 배율 + 팀 강도항, 시즌 컨디션
    배율(추정의 _tailed_season_mult — 선수·연도로 고정)을 곱한다. 골당 도움 확률 0.93(전 세계 추정 기록의 도움/골
    비율). 출전 비중·도움 비중 지수는 아래 상수 주석(다른 리그 추정 기록 모양에 맞춘 값).
  · 난수는 경기마다 따로(match_id 시드) — 게임 전체 난수 흐름은 바뀌지 않는다.
  · 시즌 끝(43주차 기록 저장)에 ai_lifecycle._blend_real_rows가 리그 기록의 골·도움을 "내 경기 실측 + 이 표 +
    (기록 안 된 경기 몫만) 추정"으로 합친다 — 시즌을 처음부터 이 리그에서 뛰었으면 추정 몫이 0이라 실시간 순위와
    득점왕·도움왕·기록실이 같은 숫자가 된다. 출전·평점·무실점 등은 예전 방식 그대로.
"""
import json
import random

MY_PLAYER_ID = -1
# 아래 넷은 같은 해 다른 1부 리그(16~22팀, 43주차 추정 40개)의 기록 모양에 맞춘 값 — 득점 1위 몫 2.51%(추정 2.54),
# 상위 10명 몫 18.2%(17.9), 도움 1위 1.57%(1.57), 도움 상위 10명 11.3%(11.4), 도움/골 0.93(0.93).
# 처음 값(교체 0.25·나머지 0·도움 그대로)은 득점 1위 몫 3.3%·도움 상위 10명 16%로 추정 리그보다 몰렸다.
BENCH_PLAY_W = 0.6       # 교체 명단 출전 비중(주전 = 1)
REST_PLAY_W = 0.35       # 명단 밖 선수(로테이션·대기) 출전 비중
ASSIST_W_POW = 0.8       # 도움 비중을 조금 고르게(추정 기록의 도움 분포가 골보다 넓다)
ASSIST_P = 0.93          # 골당 도움 확률 — 전 세계 추정 기록의 도움/골 비율(None이면 팀 비중으로)
ASSIST_P_MAX = 0.95


def create_schema(c):
    c.execute("""CREATE TABLE IF NOT EXISTS league_live_stats(
        player_id INTEGER, year INTEGER, league_id INTEGER, team_id INTEGER,
        goals INTEGER DEFAULT 0, assists INTEGER DEFAULT 0,
        PRIMARY KEY(player_id, year, team_id)) WITHOUT ROWID""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_lls_league ON league_live_stats(year, league_id)")
    c.execute("""CREATE TABLE IF NOT EXISTS league_live_teams(
        year INTEGER, team_id INTEGER, league_id INTEGER, matches INTEGER DEFAULT 0,
        PRIMARY KEY(year, team_id)) WITHOUT ROWID""")
    # [2026-12 신설] 시즌 중 AI 선수 능력치 변화 기록(소급 기록의 경기 당시 능력치 복원용) — stat_change_log 참고
    c.execute("""CREATE TABLE IF NOT EXISTS league_live_statlog(
        seq INTEGER PRIMARY KEY AUTOINCREMENT, year INTEGER, week INTEGER, batch_done INTEGER DEFAULT 0,
        player_id INTEGER, before_json TEXT)""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_lls_statlog_year ON league_live_statlog(year)")


# ─────────────────────────── 시즌 중 능력치 변화 기록 ───────────────────────────
# [2026-12 신설, 신민용 확정 — 소급 기록의 경기 당시 능력치 복원] AI끼리 리그 경기 득점자 배분은 그 주 AI 리그
# 일괄 처리(game_engine._sim_all_ai_matches — 그 주 마지막 날, 그날 국제대회 처리 다음) 때의 선수 상태로 정해진다.
# 시즌 중 AI 선수 능력치가 바뀌는 경로(국대 브레이크아웃 — database.rescale_ai_player_to_target_ovr로 능력치를
# 평행이동, 쉬움 난이도 OVR 편집도 같은 함수)가 생기면, 27주 소급 때 그 이전 경기를 바뀐 능력치로 배분하게 된다.
# 그래서 능력치가 바뀌기 직전의 선수 행 전체(능력치·OVR·최고점 포함)를 여기에 남긴다 — 발생 로직은 그대로,
# 기록만 덧붙인다(난수 없음). 소급 때 경기 주차가 변화 시점보다 앞이면 바뀌기 전 값으로 배분한다.
#   · batch_done: 변화가 일어난 그 주의 AI 리그 일괄 처리가 이미 끝났는가. 끝나기 전 변화면 그 주 경기부터
#     바뀐 값(실시간 기록도 그 주 경기를 바뀐 값으로 배분한다), 끝난 뒤 변화면 다음 주 경기부터 바뀐 값.
AI_BATCH_DONE = [None]     # (연도, 주차) — game_engine._sim_all_ai_matches가 끝날 때 적는다(메모리)


def stat_change_log(conn, player_id):
    """rescale_ai_player_to_target_ovr가 능력치를 바꾸기 직전에 부른다 — 바뀌기 전 선수 행 전체를 남긴다.
    실패해도 호출부를 막지 않는다. 지난해 이전 기록은 지운다(소급은 올해 경기만 본다)."""
    try:
        st = conn.execute("SELECT current_year, current_week FROM season_state WHERE id=1").fetchone()
        row = conn.execute("SELECT * FROM ai_players WHERE id=?", (player_id,)).fetchone()
        if not st or not row:
            return
        y, w = int(st[0]), int(st[1])
        cols = [d[0] for d in conn.execute("SELECT * FROM ai_players LIMIT 0").description]
        before = {k: row[i] for i, k in enumerate(cols)}
        conn.execute("DELETE FROM league_live_statlog WHERE year<?", (y,))
        conn.execute("INSERT INTO league_live_statlog(year, week, batch_done, player_id, before_json) "
                     "VALUES(?,?,?,?,?)", (y, w, 1 if AI_BATCH_DONE[0] == (y, w) else 0, int(player_id),
                                           json.dumps(before, ensure_ascii=False)))
    except Exception as e:
        print("[LEAGUE-LIVE] 능력치 변화 기록 실패(소급 복원 없이 진행):", e)


def _load_statlog(c, year):
    try:
        return [{"seq": r[0], "week": r[1], "batch_done": r[2], "pid": r[3], "before": json.loads(r[4])}
                for r in c.execute("SELECT seq, week, batch_done, player_id, before_json FROM league_live_statlog "
                                   "WHERE year=? ORDER BY seq", (year,)).fetchall()]
    except Exception:
        return []


def _overrides_for_week(log, week):
    """그 주 AI 리그 일괄 처리 때의 선수 상태 — {선수: 그때 행(dict)}, 캐시 키. 변화가 그 주 처리 '전'(앞 주차,
    또는 같은 주 batch_done=0)이면 이미 반영된 것, 아니면 아직 — 아직 반영 안 된 첫 변화의 '바뀌기 전 행'이 그때 값."""
    ov, key = {}, []
    for e in log:
        applied = week > e["week"] or (week == e["week"] and not e["batch_done"])
        if not applied and e["pid"] not in ov:
            ov[e["pid"]] = e["before"]
            key.append(e["seq"])
    return ov, tuple(key)


# ─────────────────────────── 득점자 비중 ───────────────────────────

_W_CACHE = {}   # (team_id, year, week) → [(pid, gw, aw)]


def clear_cache():
    _W_CACHE.clear()


def _season_form(pid, year):
    from game_engine import _tailed_season_mult
    return _tailed_season_mult(random.Random(f"llform:{pid}:{year}").random())


def team_weights(c, team_id, week, year, league_avg):
    """그 주 그 팀 선수별 (선수 id, 골 비중, 도움 비중)."""
    key = (team_id, year, week)
    hit = _W_CACHE.get(key)
    if hit is not None:
        return hit
    out = _compute_team_weights(c, team_id, year, league_avg)
    _W_CACHE[key] = out
    if len(_W_CACHE) > 4000:
        _W_CACHE.clear()
    return out


def _compute_team_weights(c, team_id, year, league_avg, overrides=None):
    """team_weights의 계산 본체(캐시 없이) — 지금 선수단·OVR·포메이션 기준. 난수 없음(build_team_plan·시즌 컨디션
    배율 모두 난수를 쓰지 않거나 선수·연도 고정 시드). [2026-12] 소급 기록(prepare_backfill)이 캐시를 건드리지 않고
    쓰려고 떼어 냈다 — 계산은 예전 team_weights 그대로."""
    from squad.team_plan import build_team_plan
    from game_engine import (_team_formation, _SUB_ROLE_MATCH_MOD, _POS_TEAM_STRENGTH_COEF,
                             _DEFAULT_TEAM_STRENGTH_COEF)
    from constants import FORMATION_SLOTS, EST_POS_GOAL, EST_POS_ASSIST
    f = _team_formation(c if hasattr(c, "fetchone") else c.cursor(), team_id)   # 커서를 받는 함수
    ov = None
    if overrides:
        _ids = {r[0] for r in c.execute("SELECT id FROM ai_players WHERE team_id=?", (team_id,)).fetchall()}
        ov = {pid: overrides[pid] for pid in _ids if pid in overrides} or None
    if ov:
        hp = _plan_with_overrides(team_id, f, ov)
    else:
        hp = build_team_plan(team_id, f)
    labels = FORMATION_SLOTS.get(hp.get("formation") or f) or []
    lineup = hp.get("lineup") or []
    bench = hp.get("bench") or []
    ovrs = [p.get("ovr") or 0 for p in lineup + bench if p]
    team_avg = (sum(ovrs) / len(ovrs)) if ovrs else league_avg
    d = team_avg - league_avg
    out = []
    for grp, play_w in ((lineup, 1.0), (bench, BENCH_PLAY_W)):
        for i, p in enumerate(grp):
            if not p or p.get("id") is None:
                continue
            pos = (labels[i] if (play_w == 1.0 and i < len(labels)) else None) or p.get("position") or "CM"
            m = _SUB_ROLE_MATCH_MOD.get((pos, p.get("sub_role") or ""))
            gd, ad = _POS_TEAM_STRENGTH_COEF.get(pos, _DEFAULT_TEAM_STRENGTH_COEF)
            g = max(0.0, EST_POS_GOAL.get(pos, 1) + d * gd) * (m.get("g_mult", 1.0) if m else 1.0)
            a = max(0.0, EST_POS_ASSIST.get(pos, 1) + d * ad) * (m.get("a_mult", 1.0) if m else 1.0)
            form = _season_form(p["id"], year)
            out.append((p["id"], g * play_w * form, (a * play_w * form) ** ASSIST_W_POW))
    if REST_PLAY_W > 0:
        seen = {x[0] for x in out}
        for pid, pos, sub in c.execute("SELECT id, position, sub_role FROM ai_players WHERE team_id=?", (team_id,)).fetchall():
            if pid in seen:
                continue
            if ov and pid in ov:
                pos, sub = ov[pid].get("position", pos), ov[pid].get("sub_role", sub)
            m = _SUB_ROLE_MATCH_MOD.get((pos, sub or ""))
            gd, ad = _POS_TEAM_STRENGTH_COEF.get(pos, _DEFAULT_TEAM_STRENGTH_COEF)
            g = max(0.0, EST_POS_GOAL.get(pos, 1) + d * gd) * (m.get("g_mult", 1.0) if m else 1.0)
            a = max(0.0, EST_POS_ASSIST.get(pos, 1) + d * ad) * (m.get("a_mult", 1.0) if m else 1.0)
            form = _season_form(pid, year)
            out.append((pid, g * REST_PLAY_W * form, (a * REST_PLAY_W * form) ** ASSIST_W_POW))
    return out


def _plan_with_overrides(team_id, formation, ov):
    """build_team_plan과 같은 선발·교체 명단을, ov(선수 id → 그때 행) 값으로 바꾼 선수단에서 뽑는다(DB는 안 건드림).
    AI 팀 = 최적 배치(team_plan.ai_lineup) + select_bench와 같은 규칙, 사용자 선발이 저장된 팀 = 그 11명(OVR과
    무관하게 정해진다) 그대로에 값만 바꾼다. ⑦ 스위치가 꺼져 있으면(예전 _select_lineup — DB를 직접 읽음) 선발은
    지금 값으로 뽑고 값만 바꾼다."""
    from squad.team_plan import build_team_plan, team_controller, get_user_plan, CONTROLLER_USER, optimal_lineup
    from match_sim.match_flow import _fetch_roster, select_bench
    from constants import PLAN_STRENGTH_ENABLED

    def _patch(lst):
        for pl in lst or []:
            if pl and pl.get("id") in ov:
                pl.update(ov[pl["id"]])
        return lst
    ctrl = team_controller(team_id)
    up = get_user_plan(team_id) if ctrl == CONTROLLER_USER else None
    if (up and up.get("lineup_ids")) or not PLAN_STRENGTH_ENABLED:
        hp = build_team_plan(team_id, formation)
        _patch(hp.get("lineup")); _patch(hp.get("bench"))
        return hp
    roster = _patch(_fetch_roster(team_id))
    lineup = optimal_lineup(roster, formation)
    return {"team_id": team_id, "formation": formation, "lineup": lineup,
            "bench": select_bench(team_id, lineup, roster=roster)}


def _pick(rng, items, w_idx, exclude=None):
    tot = sum(x[w_idx] for x in items if x[0] != exclude)
    if tot <= 0:
        return None
    r = rng.random() * tot
    for x in items:
        if x[0] == exclude:
            continue
        r -= x[w_idx]
        if r <= 0:
            return x[0]
    return items[-1][0] if items[-1][0] != exclude else None


def allocate_side(rng, weights, goals):
    """골 수 → {선수: [골, 도움]}. 득점 합계 = goals, 도움 ≤ goals, 도움자 ≠ 득점자."""
    acc = {}
    if goals <= 0 or not weights:
        return acc
    sg = sum(x[1] for x in weights)
    sa = sum(x[2] for x in weights)
    p_ast = ASSIST_P if ASSIST_P is not None else min(ASSIST_P_MAX, (sa / sg) if sg > 0 else 0.0)
    for _ in range(goals):
        s = _pick(rng, weights, 1)
        if s is None:
            continue
        acc.setdefault(s, [0, 0])[0] += 1
        if rng.random() < p_ast:
            a = _pick(rng, weights, 2, exclude=s)
            if a is not None:
                acc.setdefault(a, [0, 0])[1] += 1
    return acc


# ─────────────────────────── 기록 ───────────────────────────

def _league_avg(c, league_id, year, week):
    key = ("lg", league_id, year, week)
    hit = _W_CACHE.get(key)
    if hit is None:
        hit = _W_CACHE[key] = _compute_league_avg(c, league_id)
    return hit


def _compute_league_avg(c, league_id, overrides=None):
    if overrides:
        # [2026-12] 그때 값으로 바꾼 리그 평균 — SQLite AVG(정수 합 ÷ 개수)와 같은 계산을 정수 합으로 한다
        rows = c.execute("SELECT ap.id, ap.ovr FROM ai_players ap JOIN teams t ON ap.team_id=t.id "
                         "WHERE t.league_id=?", (league_id,)).fetchall()
        hit = [r for r in rows if r[0] in overrides]
        if hit:
            vals = [overrides[r[0]].get("ovr", r[1]) if r[0] in overrides else r[1] for r in rows]
            vals = [v for v in vals if v is not None]
            return (sum(vals) / len(vals)) if vals else 50.0
    r = c.execute("SELECT AVG(ap.ovr) FROM ai_players ap JOIN teams t ON ap.team_id=t.id "
                  "WHERE t.league_id=?", (league_id,)).fetchone()
    return r[0] if r and r[0] is not None else 50.0


def _write(c, year, league_id, team_id, acc):
    if acc:
        c.executemany(
            "INSERT INTO league_live_stats(player_id, year, league_id, team_id, goals, assists) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(player_id, year, team_id) DO UPDATE SET goals=goals+excluded.goals, "
            "assists=assists+excluded.assists",
            [(pid, year, league_id, team_id, v[0], v[1]) for pid, v in acc.items()])
    c.execute("INSERT INTO league_live_teams(year, team_id, league_id, matches) VALUES(?,?,?,1) "
              "ON CONFLICT(year, team_id) DO UPDATE SET matches=matches+1", (year, team_id, league_id))


def record_ai_match(c, match_id, year, week, league_id, home_id, away_id, hs, as_, sim=None):
    """AI끼리 리그 경기 하나. sim(엔진 결과)이 있으면 그 선수별 골·도움을, 없으면 배분."""
    try:
        if sim is not None:
            for side, tid in (("home", home_id), ("away", away_id)):
                acc = {}
                for e in sim.get(side + "_player_ratings") or []:
                    if not e or e.get("is_me"):
                        continue
                    pid = e.get("id")
                    if not isinstance(pid, int) or pid < 0:
                        continue
                    g, a = int(e.get("goals") or 0), int(e.get("assists") or 0)
                    if g or a:
                        acc[pid] = [g, a]
                _write(c, year, league_id, tid, acc)
            return
        rng = random.Random(f"llm:{match_id}")
        la = _league_avg(c, league_id, year, week)
        for tid, goals in ((home_id, hs), (away_id, as_)):
            acc = allocate_side(rng, team_weights(c, tid, week, year, la), int(goals or 0))
            _write(c, year, league_id, tid, acc)
    except Exception as e:   # 기록 실패가 경기 진행을 막지 않게
        try:
            from game_engine import _chain_note_error
            _chain_note_error("league-live", e)
        except Exception:
            pass


# ─────────────────────────── 시즌 중 리그 이동 소급 ───────────────────────────
# [2026-12 신설, 신민용 승인] 27주(겨울 이동 시점)에 임대·이적·임대 복귀로 내 리그가 바뀌면, 새 리그는 그때까지
# AI끼리 경기의 득점자·도움자 기록이 없다(실시간 기록은 그날 내 리그만). 그대로 두면 새 리그 순위표엔 하반기 골만
# 보이고 시즌 끝 득점왕(빠진 몫은 추정치)과도 숫자가 어긋난다. 그래서 이동 직후, 새 리그에서 이미 치른 경기를
# 실시간 기록과 같은 규칙(record_ai_match의 배분 — 같은 경기 id 시드, 같은 순서 홈→원정)으로 한 번에 쌓는다.
#   · 선수단 기준: 이동 처리(내 합류로 인한 방출·외국인 쿼터 정리) 전, 28주 겨울 이적시장 전 — prepare_backfill을
#     이동 처리 전에 불러 배분을 메모리에만 만들어 두고, 실제로 그 리그로 옮겼을 때만 apply_backfill로 쓴다.
#   · 중복 방지: 그 리그에 올해 기록이 하나라도 있으면 소급하지 않는다(시즌 중 리그가 바뀌는 시점은 27주 한 번뿐이라
#     정상 경로에선 새 리그 기록은 0건이다).
#   · 난수: 경기마다 random.Random(f"llm:{경기 id}") — 게임 전역 난수는 쓰지 않는다.
def league_has_records(c, league_id, year):
    try:
        return c.execute("SELECT 1 FROM league_live_teams WHERE year=? AND league_id=? LIMIT 1",
                         (year, league_id)).fetchone() is not None
    except Exception:
        return True      # 확인할 수 없으면 쓰지 않는 쪽(중복 방지 우선)


def prepare_backfill(c, league_id, year):
    """그 리그 올해 이미 치른 경기의 득점자·도움자 배분을 메모리에만 만든다(DB 쓰기 없음). 소급할 게 없으면 None.
    반환: {"league_id", "year", "matches": 경기 수, "writes": [(팀 id, {선수: [골, 도움]}), …](경기·홈→원정 순)}."""
    if not league_id or not year or league_has_records(c, league_id, year):
        return None
    rows = c.execute("SELECT id, week, home_team_id, away_team_id, home_score, away_score FROM match_results "
                     "WHERE league_id=? AND year=? AND home_score>=0 AND away_score>=0 ORDER BY id",
                     (league_id, year)).fetchall()
    if not rows:
        return None
    # [2026-12] 경기 당시 능력치 복원 — 그 경기 주차의 AI 리그 일괄 처리 때 상태(_overrides_for_week)로 배분한다.
    log = _load_statlog(c, year)
    lacache, wcache = {}, {}
    writes = []
    for mid, wk, hid, aid, hs, as_ in rows:
        ov, okey = _overrides_for_week(log, wk) if log else ({}, ())
        la = lacache.get(okey)
        if la is None:
            la = lacache[okey] = _compute_league_avg(c, league_id, ov or None)
        rng = random.Random(f"llm:{mid}")
        for tid, goals in ((hid, hs), (aid, as_)):
            w = wcache.get((tid, okey))
            if w is None:
                w = wcache[(tid, okey)] = _compute_team_weights(c, tid, year, la, overrides=ov or None)
            writes.append((tid, allocate_side(rng, w, int(goals or 0))))
    return {"league_id": league_id, "year": year, "matches": len(rows), "writes": writes}


def apply_backfill(c, prep):
    """prepare_backfill 결과를 기록 표 두 개(league_live_stats·league_live_teams)에 쓴다. 그 사이 기록이 생겼으면
    (중복 방지) 쓰지 않는다. 반환: 쓴 경기 수."""
    if not prep or league_has_records(c, prep["league_id"], prep["year"]):
        return 0
    for tid, acc in prep["writes"]:
        _write(c, prep["year"], prep["league_id"], tid, acc)
    return prep["matches"]


def load_by_team(c, year):
    """{player_id: {team_key(str): {"goals","assists"}}} — ai_lifecycle._blend_real_rows용."""
    out = {}
    try:
        for pid, tid, g, a in c.execute("SELECT player_id, team_id, goals, assists FROM league_live_stats "
                                        "WHERE year=?", (year,)):
            out.setdefault(pid, {})[str(tid)] = {"goals": g or 0, "assists": a or 0}
    except Exception:
        pass
    return out


def team_counts(c, year):
    try:
        return {str(t): n or 0 for t, n in c.execute("SELECT team_id, matches FROM league_live_teams WHERE year=?",
                                                       (year,))}
    except Exception:
        return {}


# ─────────────────────────── 순위표 ───────────────────────────

def cut_rank_groups(items, top_n=10):
    """[2026-12-04 신민용 확정] 순위 묶음 자르기 — items = 기록 내림차순 (값, 선수 id). 표시 순위는 Dense(1, 2, 2, 3 …).
    앞 순위까지 누적 인원이 top_n 미만일 때만 다음 순위 묶음을 통째로 넣는다(동점자는 나누지 않는다):
      1위 2명·2위 5명·3위 8명 → 2+5 = 7명 < 10이라 3위 묶음까지 15명 / 1위 5명·2위 5명·3위 2명 → 10명이 찼으니 2위까지.
    예전(2026-12-01)엔 Dense 순위 번호가 top_n 이하인 선수 전부라 동점이 많으면 수십 명이 떴다. 반환 [(순위, 값, id)]."""
    out, rank, prev = [], 0, None
    for val, pid in items:
        if val != prev:
            if len(out) >= top_n:
                break
            rank += 1
            prev = val
        out.append((rank, val, pid))
    return out


def ranking(c, league_id, year, top_n=10):
    """그 리그 이번 시즌 득점·도움 순위 — {"goals": [...], "assists": [...]}, 행 = {rank, player_id, name,
    team_name, value, is_me, nationality, flag, position}. 같은 기록은 같은 순위(1, 2, 2, 3 …), 줄은 cut_rank_groups —
    앞 순위까지 누적 top_n명 미만일 때만 다음 순위 묶음 전체를 넣는다(2026-12-04 변경).
    AI = 내 팀 경기 실측(real_match_stats, 이 리그 팀 몫) + AI끼리 경기(league_live_stats). 내 선수 = 이번 시즌 리그 기록."""
    # 이번 시즌 그 리그에서 실제로 뛴 팀(43주 승강 반영 뒤에도 그 시즌 리그 기준) — 경기 결과로 찾는다.
    tids = set()
    for tbl in ("match_results", "match_results_archive"):
        try:
            for h, a in c.execute(f"SELECT home_team_id, away_team_id FROM {tbl} WHERE league_id=? AND year=?",
                                  (league_id, year)):
                tids.add(h); tids.add(a)
        except Exception:
            pass
        if tids:
            break
    if not tids:
        tids = {r[0] for r in c.execute("SELECT id FROM teams WHERE league_id=?", (league_id,))}
    teams = {}
    _tl = sorted(tids)
    for k in range(0, len(_tl), 500):
        part = _tl[k:k + 500]
        teams.update({r[0]: r[1] for r in c.execute(
            f"SELECT id, name FROM teams WHERE id IN ({','.join('?' * len(part))})", part)})
    tot = {}       # pid → [골, 도움, 팀 id]

    def add(pid, tid, g, a):
        t = tot.setdefault(pid, [0, 0, tid])
        t[0] += g or 0
        t[1] += a or 0
        t[2] = tid
    for pid, tid, g, a in c.execute("SELECT player_id, team_id, goals, assists FROM league_live_stats "
                                    "WHERE year=? AND league_id=?", (year, league_id)):
        add(pid, tid, g, a)
    if teams:
        keys = [str(t) for t in teams]
        ph = ",".join("?" * len(keys))
        for pid, tk, g, a in c.execute(
                f"SELECT player_id, team_key, SUM(goals), SUM(assists) FROM real_match_stats WHERE comp='league' "
                f"AND year=? AND team_key IN ({ph}) GROUP BY player_id, team_key", [year] + keys):
            try:
                add(pid, int(tk), g, a)
            except (TypeError, ValueError):
                pass
    my_name = None
    my_nat = my_flag = my_pos = ""
    try:
        p = c.execute("SELECT name, current_team_id, season_goals, season_assists, nationality, flag, position "
                      "FROM my_player WHERE id=1").fetchone()
        if p and p[1] in teams:
            my_name = p[0]
            my_nat, my_flag, my_pos = p[4] or "", p[5] or "", p[6] or ""
            tot[MY_PLAYER_ID] = [p[2] or 0, p[3] or 0, p[1]]
    except Exception:
        pass
    ids = [pid for pid in tot if pid != MY_PLAYER_ID]
    try:
        from database import get_ai_player_custom_names
        custom = get_ai_player_custom_names(ids) if ids else {}
    except Exception:
        custom = {}
    from constants import ai_player_code
    out = {}
    picked = {}
    for key, idx in (("goals", 0), ("assists", 1)):
        items = sorted(((v[idx], pid) for pid, v in tot.items() if v[idx] > 0),
                       key=lambda t: (-t[0], t[1] != MY_PLAYER_ID, t[1]))
        rows = []
        for rank, val, pid in cut_rank_groups(items, top_n):
            rows.append({"rank": rank, "player_id": pid, "value": val, "is_me": pid == MY_PLAYER_ID,
                         "name": (my_name or "나") if pid == MY_PLAYER_ID else (custom.get(pid) or ai_player_code(pid)),
                         "team_name": teams.get(tot[pid][2], "")})
            picked[pid] = True
        out[key] = rows
    # [2026-12 신설] 국적·포지션 칸 — AI는 ai_players(지금 값), 은퇴 등으로 없으면 은퇴 아카이브, 그래도 없으면 빈칸.
    info = {}
    _ids = [pid for pid in picked if pid != MY_PLAYER_ID]
    for k in range(0, len(_ids), 500):
        part = _ids[k:k + 500]
        ph = ",".join("?" * len(part))
        for tbl in ("ai_players", "ai_players_retired"):
            try:
                for pid, nat, pos in c.execute(
                        f"SELECT id, nationality, position FROM {tbl} WHERE id IN ({ph})", part):
                    info.setdefault(pid, (nat or "", pos or ""))
            except Exception:
                pass
    flags = {}
    try:
        flags = {r[0]: r[1] or "" for r in c.execute("SELECT name, flag FROM countries")}
    except Exception:
        pass
    for rows in out.values():
        for r in rows:
            if r["is_me"]:
                nat, flg, pos = my_nat, my_flag or flags.get(my_nat, ""), my_pos
            else:
                nat, pos = info.get(r["player_id"], ("", ""))
                flg = flags.get(nat, "")
            r["nationality"], r["flag"], r["position"] = nat, flg, pos
    return out