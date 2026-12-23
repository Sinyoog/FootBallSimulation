# -*- coding: utf-8 -*-
"""form_rule.py — 부진한 선수를 감독이 덜 쓰는 규칙(폼 기용)의 공통 계산과 저장. [2026-12-18 신설, 신민용 요청]

쓰는 곳 세 군데가 같은 계산을 쓴다 — 수치는 constants(MY_FORM_* · MANAGER_FORM_* · NAT_FORM_*) 한 곳.
  · 본 게임 클럽   team_plan.rotation_lineup / rotation_my_start_lineup — 내가 참가하는 대회의 AI 선수(내 경기 + AI끼리)
                   내 선수 본인은 예전부터 있던 game_engine.my_form_bench_add(수치·골키퍼 보정 공유)
  · 본 게임 국대   intl_engine.simulate_my_match / _sim_ai_match — 내가 뽑힌 본선·내 예선 경기
  · 게임 모드      mode/form.py

[클럽] 리그·국내컵·챔스류·슈퍼컵·클럽월드컵·승강 PO를 한 줄로 이어서 본다 — 챔스에서 부진하면 리그 출전도 줄고, 한 대회만
  부진하고 다른 대회에서 잘하면 서로 상쇄된다(감독이 선수를 한 사람으로 평가한다). 경기 수로 세므로 챔스 경기가 적다는 이유로
  챔스 평점이 더 크게 반영되지 않는다. 팀의 최근 6경기 안 출전이 3경기 미만이면 판정하지 않는다(복귀 경로).
[국가대표] 어지간하면 주전 그대로 — 그 대회에서 3경기 이상, 동료 평균보다 0.8 이상 낮을 때만(NAT_FORM_BENCH_ADD).
[평점 보정] 골키퍼는 평점이 원래 동료보다 0.16~0.33 낮게 나와 MY_FORM_GK_BASE만큼 올려 비교하고, 30분 미만 교체 출전은
  평점이 0.4~0.7 낮게 나와 폼에서 뺀다(실측: 게임 모드 리그 3개).
[저장] form_log — 엔진으로 치른 경기의 팀별 폼 차이(real_stats.record가 부른다). 팀마다 최근 FORM_KEEP경기만 남긴다.
난수: 확률 판정은 호출부가 준 글자 키의 해시로 한다 — 공용 난수를 쓰지 않는다.
"""
import hashlib
import json

ME = "me"                  # 기록 속 내 선수 키
FORM_KEEP = 8              # 팀당 남기는 최근 경기 수(판정은 MY_FORM_TEAM_WINDOW = 6)
FORM_MAX_DROP = 10         # 대체 선수가 이보다 더 떨어지면 바꾸지 않는다
FORM_MAX_OUT = 3           # 한 경기에 부진으로 빼는 최대 인원(본 게임)


# ─────────────────────────── 계산 ───────────────────────────
def match_diffs(lines):
    """한 팀의 한 경기 선수 줄 → {선수 id: 내 평점 − 같은 경기 우리 팀 선발(나 제외) 평균}. 폼에 세는 출전만."""
    from constants import MY_FORM_GK_BASE, MY_FORM_MIN_MINUTES
    st = [(x["id"], x["rating"]) for x in lines if x["started"] and x["rating"]]
    out = {}
    for x in lines:
        if not x["rating"] or not (x["started"] or (x["minutes"] or 0) >= MY_FORM_MIN_MINUTES):
            continue
        mates = [r for i, r in st if i != x["id"]]
        if mates:
            out[x["id"]] = x["rating"] - sum(mates) / len(mates) + (MY_FORM_GK_BASE if x["is_gk"] else 0.0)
    return out


def form_of(history, pid, nat=False):
    """(선발 제외 확률 가산, 폼 차이 또는 None). history = 그 팀의 경기별 match_diffs(오래된 것부터)."""
    from constants import (MY_FORM_BENCH_ADD, MY_FORM_MAX_APPS, MY_FORM_MIN_APPS, MY_FORM_TEAM_WINDOW,
                           NAT_FORM_BENCH_ADD)
    d = [m[pid] for m in reversed(history[-MY_FORM_TEAM_WINDOW:]) if pid in m]
    if len(d) < MY_FORM_MIN_APPS:
        return 0.0, None
    use = d[:MY_FORM_MAX_APPS]
    gap = sum(use) / len(use)
    for thr, add in (NAT_FORM_BENCH_ADD if nat else MY_FORM_BENCH_ADD):
        if gap <= thr + 1e-9:
            return float(add), gap
    return 0.0, gap


def bench_prob(p, mates_ovr, manager_type, add):
    """AI 선발의 제외 확률 — game_engine.my_bench_prob_parts에서 내 선수에게만 있는 것(감독 관계·예약 이적·임대)을 뺀 식,
    역할은 주전. add = form_of의 가산(0이면 0 — 부진하지 않은 선수에게는 아무 확률도 걸지 않는다)."""
    if add <= 0:
        return 0.0
    from constants import BENCH_BY_GAP, MANAGER_TYPES, OFFER_ROLES
    from game_engine import my_form_manager_mult
    age = int(p.get("age") or 25)
    gap = mates_ovr - float(p.get("ovr") or 0)
    base = next((pr for thr, pr in BENCH_BY_GAP if gap <= thr), 0.90) * OFFER_ROLES["주전"]["bench_mult"]
    mt = MANAGER_TYPES.get(manager_type or "")
    if mt:
        base *= mt["bench_mult"]
        yp = mt.get("youth_pref_age", 0)
        if yp > 0 and age <= yp:
            base *= 0.75
        elif yp == -1 and age <= 22:
            base *= 1.15
    return min(0.95, base + add * my_form_manager_mult({"manager_type": manager_type, "age": age}))


def mates_ovr(lineup, me):
    v = [float(q.get("ovr") or 0) for q in lineup if q and q.get("id") != me.get("id")]
    return sum(v) / len(v) if v else float(me.get("ovr") or 0)


def _u(key):
    return int.from_bytes(hashlib.md5(key.encode("utf-8")).digest()[:8], "big") / 2.0 ** 64


def _is_ai(q):
    return isinstance(q.get("id"), int) and q["id"] >= 0


def pick_out(xi, slots, spare, history, manager_type, key, nat=False, reserved=()):
    """본 게임 — 부진으로 뺄 선발 [(빠지는 선수, 대신할 후보, 자리)]. 더 부진한 선수부터, 최대 FORM_MAX_OUT명.
    xi·slots: 기본 선발과 자리. spare: 선발 밖에서 쓸 수 있는 선수. reserved: 이미 쉬기로 한 선발 id(로테이션 — 그 자리를
    채울 후보를 먼저 하나씩 빼 둔다). 그 자리에서 유효 적합도 차이가 FORM_MAX_DROP 이내이고 부진하지 않은 후보가 있을 때만
    뺀다(골키퍼 자리는 골키퍼만). 내 선수는 대상이 아니다."""
    if not history:
        return []
    from squad import formation_logic as _fl
    pairs = [(q, s) for q, s in zip(xi, slots) if q]
    cand = []
    for q, s in pairs:
        if not _is_ai(q) or q["id"] in reserved:
            continue
        add, gap = form_of(history, q["id"], nat)
        if add > 0:
            cand.append((gap, q["id"], q, s, add))
    if not cand:
        return []
    pool = [b for b in spare if b and _is_ai(b) and form_of(history, b["id"], nat)[0] <= 0]

    def _best(s):
        ok = [b for b in pool if (b.get("position") == "GK") == (s == "GK")]
        return max(ok, key=lambda b: (_fl._slot_value(b, s), -b["id"])) if ok else None
    for q, s in pairs:
        if q.get("id") in reserved:
            b = _best(s)
            if b is not None:
                pool.remove(b)
    cand.sort(key=lambda x: (x[0], x[1]))
    out = []
    for _gap, pid, q, s, add in cand:
        if len(out) >= FORM_MAX_OUT:
            break
        if _u(f"form|{key}|{pid}") >= bench_prob(q, mates_ovr(xi, q), manager_type, add):
            continue
        b = _best(s)
        if b is None or _fl._slot_value(q, s) - _fl._slot_value(b, s) > FORM_MAX_DROP:
            continue
        pool.remove(b)
        out.append((q, b, s))
    return out


# ─────────────────────────── 저장 ───────────────────────────
def migrations():
    return ["CREATE TABLE IF NOT EXISTS form_log(id INTEGER PRIMARY KEY AUTOINCREMENT, team_key TEXT, year INTEGER, "
            "diffs TEXT)",
            "CREATE INDEX IF NOT EXISTS idx_form_log_team ON form_log(team_key, id)"]


def team_key(comp, tkey, team):
    """클럽 = 팀 id(모든 클럽 대회 통합), 국가대표 = 대회 + 나라(대회마다 따로 — 명단이 대회마다 다르다)."""
    return f"{tkey}|{team}" if comp == "intl" else str(team)


def _line(e):
    me = e.get("is_me") or e.get("id") == -1
    try:
        rt = float(e.get("rating") or 0.0)
    except (TypeError, ValueError):
        rt = 0.0
    mins = e.get("minutes")
    started = e.get("started")
    return {"id": ME if me else e.get("id"), "rating": rt, "minutes": 90 if mins is None else mins,
            "started": bool(started) if started is not None else True, "is_gk": bool(e.get("is_gk"))}


def log_match(conn, comp, tkey, team, ratings, year):
    """경기 하나(한 팀) 기록 — real_stats.record가 부른다. 커밋은 호출부."""
    lines = [_line(e) for e in ratings if e and (e.get("id") is not None or e.get("is_me"))]
    d = {str(k): round(v, 3) for k, v in match_diffs(lines).items()}
    if not d:
        return
    k = team_key(comp, tkey, team)
    ids = [r[0] for r in conn.execute("SELECT id FROM form_log WHERE team_key=? ORDER BY id DESC", (k,)).fetchall()]
    if not ids:                                   # 팀이 처음 나올 때만 지난 시즌 기록 정리
        conn.execute("DELETE FROM form_log WHERE year < ?", (year,))
    elif len(ids) >= FORM_KEEP:
        conn.execute("DELETE FROM form_log WHERE team_key=? AND id<=?", (k, ids[FORM_KEEP - 1]))
    conn.execute("INSERT INTO form_log(team_key, year, diffs) VALUES(?,?,?)", (k, year, json.dumps(d)))


def history(conn, key, year=None):
    """그 팀의 최근 경기별 폼 차이(오래된 것부터) — [{선수 id(int) 또는 ME: 차이}]. year가 있으면 그 시즌 경기만."""
    try:
        rows = conn.execute("SELECT year, diffs FROM form_log WHERE team_key=? ORDER BY id DESC LIMIT ?",
                            (key, FORM_KEEP)).fetchall()
    except Exception:
        return []
    return [{(k if k == ME else int(k)): v for k, v in json.loads(r[1]).items()}
            for r in reversed(rows) if year is None or r[0] == year]


# ─────────────────────────── 경기 상세 문구 ───────────────────────────
_NOTES = {}                # (홈 키, 원정 키) → {"home": [빠진 선수 이름], "away": ...} — 내 경기 저장 때 꺼내 쓴다


def name_of(q):
    """경기 엔진이 라인업 평점에 쓰는 것과 같은 이름 — 바꾼 이름이 있으면 그 이름, 없으면 선수 코드(로스터 줄에는 이름이 없다)."""
    try:
        from constants import ai_player_code
        from database import get_ai_player_custom_names
        return get_ai_player_custom_names([q["id"]]).get(q["id"]) or ai_player_code(q["id"])
    except Exception:
        return q.get("name") or ""


def note(home, away, sides):
    _NOTES.clear()
    if any(sides.values()):
        _NOTES[(str(home), str(away))] = sides


def pop_note(home, away):
    return _NOTES.pop((str(home), str(away)), None)