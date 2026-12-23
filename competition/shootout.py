# -*- coding: utf-8 -*-
"""[2026-12-01 신설, 신민용 확정] 승부차기 공통 시스템 — 모든 대회(리그 PO·국내컵·하위컵·국내 슈퍼컵·
챔스류·슈퍼컵·클럽월드컵·국가대표·군 리그 PO)의 승부차기가 이 한 곳을 쓴다. 내 경기와 AI 경기 규칙이 같다.

예전: 대회마다 "OVR 차이로 ±10% 동전 던지기 + 점수는 5개 문자열 중 무작위"(파일마다 계수 0.006/0.010),
킥·키커·GK 기록 없음.

킥 하나하나 = 그 키커 vs 상대 GK.
  키커 능력 = 세트피스 45% + 슈팅 30% + 침착(자신감·집중 평균) 25%   — OVR이 아니라 실제 킥 관련 능력치
  GK 능력   = 위치선정 50% + 집중 30% + 점프 20%                      — 경기 중 PK 선방(chain_engine.gkq)과 같은 조합
  성공률 = 아래 PSO_CURVE(키커 능력 − GK 능력), 점 사이는 직선, ±20 밖은 같은 기울기로 이어가되 60%~88%.
  실패하면 선방 또는 실축(골대 밖·골대) — 상대 GK가 키커보다 나을수록 선방 비중이 크다.

진행(국제 규정):
  · 선축은 동전 던지기. 1~5번은 번갈아 차고, 남은 킥으로 따라잡을 수 없으면 그 자리에서 끝난다.
  · 6번부터 서든데스 — 양 팀이 한 번씩 찬 뒤에만 판정(언제나 같은 횟수).
  · 키커는 경기 종료 때 그라운드에 있던 선수만(교체돼 나간 선수·퇴장 선수 제외). 킥 능력 순(높은 순)으로 차고,
    GK는 마지막. 모두 한 번씩 찬 뒤에는 첫 번째 키커부터 같은 순서로 다시 돈다.
  · 퇴장으로 인원이 다르면 많은 쪽이 인원을 맞춘다 — 그 팀에서 킥 능력이 가장 낮은 필드 선수부터 뺀다(GK는 골문).
  · 명단: 경기 엔진으로 돈 경기는 엔진이 넘긴 종료 시점 그라운드 선수(sim["home_on_pitch"]), 공식 계산 경기는
    고정 주전 11명 — 클럽은 그 팀 GK 중 OVR 최고 1명 + 필드 OVR 상위 10명(한 번의 조회 — 포메이션 배치까지 하는
    team_plan.build_team_plan은 한 팀 2.6ms라 시즌 4천 경기면 10초가 넘었다), 국가대표는
    intl_engine._intl_tactical_lineup(대표팀 주전).
  · 점수 표기는 예전과 같은 "승자-패자"(예: "4-3", 서든데스면 "7-6").

기록: 킥별 결과는 그 경기 상세(내 경기·관전 경기 payload["pso"]["kicks"])에만, 선수별 통산은 shootout_totals
(선수 한 줄: 찬 수·성공·GK로 상대한 킥·선방) — 내 커리어(승부차기 성공·실축, GK 선방)·세계 기록실(역대 승부차기
성공·선방). 일반 득점과는 별개다. 한 시즌 승부차기가 4천 경기 넘게(대부분 국내컵·하위컵) 나와서 킥 한 줄씩 남기면
50시즌에 200만 줄이 넘는다 — 통산만 남긴다.
명단을 만들 수 없으면(선수 부족 등) 예전 OVR 방식(competition_common.resolve_pso)으로 결과만 낸다(기록 없음).
"""
import random

MY_PLAYER_ID = -1

# (키커 능력 − GK 능력, 성공률) — 신민용 확정 초기 기준
PSO_CURVE = ((-20, 0.67), (-15, 0.69), (-10, 0.71), (-5, 0.73), (0, 0.75),
             (5, 0.77), (10, 0.78), (15, 0.80), (20, 0.82))
PSO_RATE_MIN, PSO_RATE_MAX = 0.60, 0.88
PSO_SAVE_SHARE = 0.65          # 실패 중 선방 비중(차이 0일 때)
PSO_SAVE_SHARE_K = 0.005       # GK가 1 나을 때마다 +0.5%p (0.45~0.85)

_STAT_KEYS = ("setpiece", "shooting", "confidence", "concentration", "positioning", "jump")


def _g(p, k):
    try:
        return float(p.get(k) or 0)
    except (TypeError, ValueError):
        return 0.0


def kicker_ability(p):
    return _g(p, "setpiece") * 0.45 + _g(p, "shooting") * 0.30 + \
        (_g(p, "confidence") + _g(p, "concentration")) * 0.5 * 0.25


def gk_ability(p):
    return _g(p, "positioning") * 0.5 + _g(p, "concentration") * 0.3 + _g(p, "jump") * 0.2


def kick_rate(diff):
    pts = PSO_CURVE
    if diff <= pts[0][0]:
        (x0, y0), (x1, y1) = pts[0], pts[1]
        v = y0 + (diff - x0) * (y1 - y0) / (x1 - x0)
    elif diff >= pts[-1][0]:
        (x0, y0), (x1, y1) = pts[-2], pts[-1]
        v = y1 + (diff - x1) * (y1 - y0) / (x1 - x0)
    else:
        v = pts[0][1]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if x0 <= diff <= x1:
                v = y0 + (diff - x0) * (y1 - y0) / (x1 - x0)
                break
    return max(PSO_RATE_MIN, min(PSO_RATE_MAX, v))


def _slim(p, slot):
    d = {k: p.get(k) for k in _STAT_KEYS}
    d["id"], d["name"], d["slot"] = p.get("id"), p.get("name") or "", slot
    return d


def side_from_lineup(lineup, labels):
    """(라인업 선수 dict 목록, 포메이션 슬롯 라벨) → 승부차기 명단(가벼운 dict, slot 포함)."""
    out = []
    for i, p in enumerate(lineup or []):
        if p:
            out.append(_slim(p, labels[i] if labels and i < len(labels) else (p.get("position") or "")))
    return out


def side_from_sim(sim, side):
    """체인 엔진 결과 → 종료 시점 그라운드 선수 명단. 없으면 None."""
    if not sim:
        return None
    v = sim.get(side + "_on_pitch")
    return list(v) if v else None


def _order(players):
    """키커 순서와 GK. GK = slot이 'GK'인 선수(없으면 GK 능력이 가장 높은 선수)."""
    gk = next((p for p in players if p.get("slot") == "GK"), None)
    if gk is None and players:
        gk = max(players, key=gk_ability)
    field = sorted((p for p in players if p is not gk), key=lambda p: (-kicker_ability(p), str(p.get("id"))))
    return field, gk


def run(home, away, rng=None):
    """home/away: 승부차기 명단(side_from_*). 반환 dict:
    winner_home, score("승자-패자"), home_goals, away_goals, first("home"/"away"),
    kicks=[{n, side, id, name, gk_id, gk_name, res("goal"/"saved"/"missed")}]."""
    r = rng or random
    hf, hgk = _order(home)
    af, agk = _order(away)
    # 퇴장 등으로 인원이 다르면 많은 쪽이 킥 능력 낮은 필드 선수부터 빼서 맞춘다
    nh, na = len(hf) + (1 if hgk else 0), len(af) + (1 if agk else 0)
    if nh > na:
        hf = hf[:max(0, len(hf) - (nh - na))]
    elif na > nh:
        af = af[:max(0, len(af) - (na - nh))]
    hq = hf + ([hgk] if hgk else [])
    aq = af + ([agk] if agk else [])
    if not hq or not aq:
        raise ValueError("빈 명단")
    first = "home" if r.random() < 0.5 else "away"
    order = (("home", hq, agk), ("away", aq, hgk)) if first == "home" else (("away", aq, hgk), ("home", hq, agk))
    goals = {"home": 0, "away": 0}
    taken = {"home": 0, "away": 0}
    kicks = []

    def kick(side, q, gk):
        k = q[taken[side] % len(q)]
        taken[side] += 1
        ka = kicker_ability(k)
        ga = gk_ability(gk) if gk else 0.0
        if r.random() < kick_rate(ka - ga):
            res = "goal"
            goals[side] += 1
        else:
            share = max(0.45, min(0.85, PSO_SAVE_SHARE + PSO_SAVE_SHARE_K * (ga - ka)))
            res = "saved" if (gk and r.random() < share) else "missed"
        kicks.append({"n": taken[side], "side": side, "id": k.get("id"), "name": k.get("name") or "",
                      "gk_id": gk.get("id") if gk else None, "gk_name": (gk.get("name") or "") if gk else "",
                      "res": res})

    def decided_in_regulation():
        rem_h, rem_a = 5 - taken["home"], 5 - taken["away"]
        return goals["home"] > goals["away"] + rem_a or goals["away"] > goals["home"] + rem_h

    done = False
    for _i in range(5):
        for side, q, gk in order:
            kick(side, q, gk)
            if decided_in_regulation():
                done = True
                break
        if done:
            break
    if not done and goals["home"] == goals["away"]:
        while True:
            for side, q, gk in order:
                kick(side, q, gk)
            if goals["home"] != goals["away"]:
                break
    hg, ag = goals["home"], goals["away"]
    win_home = hg > ag
    return {"winner_home": win_home, "score": f"{max(hg, ag)}-{min(hg, ag)}", "home_goals": hg, "away_goals": ag,
            "first": first, "kicks": kicks}


# ─────────────────────────── 기록 ───────────────────────────

def create_schema(c):
    c.execute("""CREATE TABLE IF NOT EXISTS shootout_totals(
        player_id INTEGER PRIMARY KEY,
        taken INTEGER DEFAULT 0, goals INTEGER DEFAULT 0,
        gk_faced INTEGER DEFAULT 0, gk_saves INTEGER DEFAULT 0)""")


def _record(res, comp=None, home_key=None, away_key=None, year=None):
    """선수별 통산에 더한다(키커: 찬 수·성공, GK: 상대한 킥·선방)."""
    try:
        from database import get_conn
        acc = {}
        for k in res["kicks"]:
            if k.get("id") is not None:
                a = acc.setdefault(k["id"], [0, 0, 0, 0])
                a[0] += 1
                a[1] += k["res"] == "goal"
            if k.get("gk_id") is not None:
                a = acc.setdefault(k["gk_id"], [0, 0, 0, 0])
                a[2] += 1
                a[3] += k["res"] == "saved"
        if acc:
            get_conn().executemany(
                "INSERT INTO shootout_totals(player_id, taken, goals, gk_faced, gk_saves) VALUES(?,?,?,?,?) "
                "ON CONFLICT(player_id) DO UPDATE SET taken=taken+excluded.taken, goals=goals+excluded.goals, "
                "gk_faced=gk_faced+excluded.gk_faced, gk_saves=gk_saves+excluded.gk_saves",
                [(pid, *v) for pid, v in acc.items()])
    except Exception as e:   # 기록 실패가 경기 진행을 막지 않게
        try:
            from game_engine import _chain_note_error
            _chain_note_error("shootout-record", e)
        except Exception:
            pass


def _fill_names(res):
    """AI 선수 이름은 화면 표시명(커스텀 이름, 없으면 constants.ai_player_code) — 경기 평점표와 같은 규칙.
    내 선수(id −1)는 명단에 실린 이름 그대로."""
    ids = sorted({x for k in res["kicks"] for x in (k["id"], k["gk_id"]) if x is not None and x != MY_PLAYER_ID})
    try:
        from database import get_ai_player_custom_names
        custom = get_ai_player_custom_names(ids) if ids else {}
    except Exception:
        custom = {}
    from constants import ai_player_code

    def nm(pid, cur):
        if pid is None:
            return cur or ""
        if pid == MY_PLAYER_ID:
            return cur or "나"
        return custom.get(pid) or ai_player_code(pid)
    for k in res["kicks"]:
        k["name"] = nm(k["id"], k["name"])
        k["gk_name"] = nm(k["gk_id"], k["gk_name"])


def _fallback(h_ovr, a_ovr, neutral):
    from competition.competition_common import resolve_pso
    w, s = resolve_pso(h_ovr or 0, a_ovr or 0, neutral=neutral)
    return w, s, None


# ─────────────────────────── 대회별 진입점 ───────────────────────────

def club_side(team_id, conn=None):
    """공식 계산 경기용 클럽 고정 주전 11명 — GK 중 OVR 최고 1명 + 필드 OVR 상위 10명(위 머리말)."""
    from database import get_conn
    rows = (conn or get_conn()).execute(
        "SELECT id, position, ovr, " + ", ".join(_STAT_KEYS) + " FROM ai_players WHERE team_id=? "
        "ORDER BY ovr DESC, id", (team_id,)).fetchall()
    gk, field = None, []
    for r in rows:
        d = {"id": r[0], "name": "", "slot": "GK" if r[1] == "GK" else (r[1] or "")}
        d.update({k: r[3 + i] for i, k in enumerate(_STAT_KEYS)})
        if r[1] == "GK":
            if gk is None:
                gk = d
        elif len(field) < 10:
            field.append(d)
        if gk is not None and len(field) >= 10:
            break
    return ([gk] if gk else []) + field


def nat_side(tid, nat, ovr):
    """공식 계산 경기용 국가대표 고정 주전 11명."""
    import intl_engine as ie
    from constants import FORMATION_SLOTS
    lu, f = ie._intl_tactical_lineup(tid, nat, ovr)
    if not lu:
        return None
    return side_from_lineup(lu, FORMATION_SLOTS.get(f) or [])


def _ok(side):
    return side and len(side) >= 7


def resolve_club(home_id, away_id, h_ovr=None, a_ovr=None, *, sim=None, comp="", neutral=False,
                 conn=None, year=None):
    """클럽 경기 승부차기 → (winner_home, score, res). res는 킥 기록(명단을 못 만들면 None — 예전 OVR 방식)."""
    try:
        hs_ = side_from_sim(sim, "home") or club_side(home_id, conn)
        as_ = side_from_sim(sim, "away") or club_side(away_id, conn)
        if not (_ok(hs_) and _ok(as_)):
            raise ValueError("명단 부족")
        res = run(hs_, as_)
        _fill_names(res)
    except Exception:
        return _fallback(h_ovr, a_ovr, neutral)
    _record(res, comp, home_id, away_id, year)
    return res["winner_home"], res["score"], res


def resolve_nat(tid, home, away, h_ovr=None, a_ovr=None, *, sim=None, comp="intl", neutral=True, year=None):
    """국가대표 경기 승부차기 → (winner_home, score, res)."""
    try:
        hs_ = side_from_sim(sim, "home") or nat_side(tid, home, h_ovr)
        as_ = side_from_sim(sim, "away") or nat_side(tid, away, a_ovr)
        if not (_ok(hs_) and _ok(as_)):
            raise ValueError("명단 부족")
        res = run(hs_, as_)
        _fill_names(res)
    except Exception:
        return _fallback(h_ovr, a_ovr, neutral)
    _record(res, comp, home, away, year)
    return res["winner_home"], res["score"], res


def detail(res):
    """경기 상세 payload["pso"]에 덧붙일 킥 목록(홈/원정 기준 그대로)."""
    if not res:
        return None
    return {"first": res["first"], "home_goals": res["home_goals"], "away_goals": res["away_goals"],
            "kicks": [{"n": k["n"], "side": k["side"], "id": k["id"], "name": k["name"],
                       "gk_name": k["gk_name"], "res": k["res"]} for k in res["kicks"]]}


# ─────────────────────────── 조회 ───────────────────────────

def player_totals(conn, player_id):
    """선수 한 명의 승부차기 통산 — {"taken", "goals", "missed"(선방+실축), "gk_faced", "gk_saves"}."""
    r = conn.execute("SELECT taken, goals, gk_faced, gk_saves FROM shootout_totals WHERE player_id=?",
                     (player_id,)).fetchone()
    taken, goals, faced, saves = (tuple(r) if r else (0, 0, 0, 0))
    return {"taken": taken or 0, "goals": goals or 0, "missed": (taken or 0) - (goals or 0),
            "gk_faced": faced or 0, "gk_saves": saves or 0}


def world_totals(conn):
    """세계 기록실용 {"goals": {player_id: 성공}, "saves": {player_id: 선방}}."""
    goals, saves = {}, {}
    for pid, g, s in conn.execute("SELECT player_id, goals, gk_saves FROM shootout_totals "
                                  "WHERE goals > 0 OR gk_saves > 0"):
        if g:
            goals[pid] = g
        if s:
            saves[pid] = s
    return {"goals": goals, "saves": saves}