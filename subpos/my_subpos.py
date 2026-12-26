# -*- coding: utf-8 -*-
"""my_subpos.py — 내 선수(플레이어) 전용 부포 숙련도·실제 출전 자리 기록·기용 희망.

[2026-12-25 신설, 신민용 확정] AI 부포(subpos/sub_positions.py)는 예전 방식 그대로 두고, 내 선수만 이 모듈을 쓴다.
  · 익힐 자리(목표)를 직접 1개 고른다. 고를 수 있는 자리는 AI와 같은 조건(sub_positions.eligible — 거리 T1~T2, 주발).
  · 숙련도 0~100. 오르는 길은 둘뿐이다.
      훈련  "포지션 훈련" 1회 T1 +0.9 / T2 +0.6 — 한 주(1~52주차)에 2회까지만 인정, 70에서 멈춘다.
      출전  그 자리에서 실제로 뛴 90분당 T1 +1.5 / T2 +1.1(뛴 시간 비례, 한 경기 최대 90분) — 주간 상한 없음, 100까지.
    목표도 부포도 아닌 자리에서 뛴 것은 기록만 남고 숙련도는 오르지 않는다. 숙련도는 떨어지지 않는다.
  · 70 = 부포 등록(최대 2개). 이미 2개면 목표를 고를 때 정한 부포와 교체한다(새 자리가 70이 되는 순간).
  · 감점은 숙련도에 비례해 직선으로 준다: 0 = 부포 없음과 같은 값, 100 = 부포(OVR −1)와 같은 값(effective).
  · 기용 희망(부포 1개 이상일 때): 주포만 / 부포도 가능 / 부포 우선. 최종 결정은 감독 — 부포 자리에 세웠을 때의 선발 11명
    전력 합이 주포 자리에 세웠을 때보다 낮아지는 폭이 허용치(가능 0, 우선 3.0) 안일 때만 그 자리에 선다(choose_slot).
  · 국가대표 선발은 숙련도 100인 부포만 인정한다(sub_positions.my_sub).
  · 예전 세이브의 내 부포(2시즌 연속 기록으로 얻은 것)는 숙련도 100으로 옮긴다(처음 읽을 때 한 번).

저장(main DB — 팀이 아니라 선수 기준이라 이적·임대·무소속·시즌 전환과 무관하게 남는다. 새 게임 때 비운다):
  my_sub_skill(position PK, skill, slot_order, year) — slot_order 1·2 = 등록된 부포, NULL = 익히는 중
  my_sub_state(id=1, target, replace_pos, pref, week_key, week_count)
  my_slot_log(year, position, matches, starts, minutes) — 실제로 뛴 자리(클럽·국가대표, 경기 엔진 기록)
첫 부포는 예전 표(ai_player_sub_positions, player_id −1)에도 같이 적어 예전 조회 경로가 그대로 읽게 한다.
난수를 쓰지 않는다.
"""
from constants import (MY_SUB_REGISTER, MY_SUB_MAX, MY_SUB_TRAIN_GAIN, MY_SUB_MATCH_GAIN, MY_SUB_TRAIN_PER_WEEK,
                       MY_SUB_SLOTS, MY_SUB_PREFER_LOSS)

PREF_MAIN, PREF_ALLOW, PREF_PREFER = "main", "allow", "prefer"
PREF_LABEL = {PREF_MAIN: "주포만", PREF_ALLOW: "부포도 가능", PREF_PREFER: "부포 우선"}
TRAIN_TYPE = "포지션훈련"
_EPS = 1e-9
_S = None        # 메모리 상태 {"skill": {자리: [숙련도, 순서, 연도]}, "target", "replace", "pref", "wk", "wn"}


# ── 저장·조회 ─────────────────────────────────────────────────────────
def ensure(c):
    c.execute("CREATE TABLE IF NOT EXISTS my_sub_skill(position TEXT PRIMARY KEY, skill REAL NOT NULL, "
              "slot_order INTEGER, year INTEGER)")
    c.execute("CREATE TABLE IF NOT EXISTS my_sub_state(id INTEGER PRIMARY KEY, target TEXT DEFAULT '', "
              "replace_pos TEXT DEFAULT '', pref TEXT DEFAULT 'main', week_key INTEGER DEFAULT 0, "
              "week_count INTEGER DEFAULT 0)")
    c.execute("CREATE TABLE IF NOT EXISTS my_slot_log(year INTEGER, position TEXT, matches INTEGER DEFAULT 0, "
              "starts INTEGER DEFAULT 0, minutes INTEGER DEFAULT 0, PRIMARY KEY(year, position))")


def reset(c):
    """새 게임 — 전부 비운다(reset_game_data → sub_positions.reset_v2에서 부른다)."""
    for t in ("my_sub_skill", "my_sub_state", "my_slot_log"):
        try:
            c.execute(f"DELETE FROM {t}")
        except Exception:
            pass
    clear()


def clear():
    global _S
    _S = None


def _conn():
    from database import get_conn
    return get_conn()


def _legacy(c):
    """예전 방식으로 얻은 내 부포 [(자리, 얻은 연도)] — V2 표(부포 2개)가 켜져 있으면 그쪽, 아니면 예전 표."""
    from subpos import sub_positions as _sp
    if _sp.v2():
        q = f"SELECT position, obtained_year FROM {_sp.TABLE_V2} WHERE player_id=? ORDER BY slot_order"
    else:
        q = f"SELECT position, gained_year FROM {_sp.TABLE} WHERE player_id=?"
    try:
        return [(r[0], int(r[1] or 0)) for r in c.execute(q, (_sp.MY_ID,)).fetchall()][:MY_SUB_SLOTS]
    except Exception:
        return []


def _state():
    global _S
    if _S is not None:
        return _S
    conn = _conn()
    try:
        c = conn.cursor()
        ensure(c)
        row = c.execute("SELECT target, replace_pos, pref, week_key, week_count FROM my_sub_state WHERE id=1").fetchone()
        if row is None:
            if not c.execute("SELECT 1 FROM my_player WHERE id=1").fetchone():      # 아직 내 선수가 없다(새 게임 만드는 중)
                return {"skill": {}, "target": "", "replace": "", "pref": PREF_MAIN, "wk": 0, "wn": 0}
            for k, (pos, y) in enumerate(_legacy(c), 1):                            # 기존 세이브 → 숙련도 100
                c.execute("INSERT OR IGNORE INTO my_sub_skill(position, skill, slot_order, year) VALUES(?,?,?,?)",
                          (pos, MY_SUB_MAX, k, y))
            c.execute("INSERT INTO my_sub_state(id) VALUES(1)")
            conn.commit()
            row = ("", "", PREF_MAIN, 0, 0)
        skill = {r[0]: [float(r[1]), r[2], r[3]] for r in c.execute(
            "SELECT position, skill, slot_order, year FROM my_sub_skill").fetchall()}
        _S = {"skill": skill, "target": row[0] or "", "replace": row[1] or "", "pref": row[2] or PREF_MAIN,
              "wk": int(row[3] or 0), "wn": int(row[4] or 0)}
        return _S
    finally:
        conn.close()


def _save(s):
    """상태 전체를 저장하고, 첫 부포를 예전 표에도 맞춘다."""
    from subpos import sub_positions as _sp
    conn = _conn()
    try:
        c = conn.cursor()
        c.execute("DELETE FROM my_sub_skill")
        c.executemany("INSERT INTO my_sub_skill(position, skill, slot_order, year) VALUES(?,?,?,?)",
                      [(p, v[0], v[1], v[2]) for p, v in sorted(s["skill"].items())])
        c.execute("INSERT OR REPLACE INTO my_sub_state(id, target, replace_pos, pref, week_key, week_count) "
                  "VALUES(1,?,?,?,?,?)", (s["target"], s["replace"], s["pref"], s["wk"], s["wn"]))
        subs = _owned(s)
        old = c.execute(f"SELECT position FROM {_sp.TABLE} WHERE player_id=?", (_sp.MY_ID,)).fetchone()
        first = subs[0] if subs else None
        changed = (old[0] if old else None) != first
        if changed:
            c.execute(f"DELETE FROM {_sp.TABLE} WHERE player_id=?", (_sp.MY_ID,))
            if first:
                c.execute(f"INSERT INTO {_sp.TABLE}(player_id, position, gained_year) VALUES(?,?,?)",
                          (_sp.MY_ID, first, int(s["skill"][first][2] or 0)))
        conn.commit()
    finally:
        conn.close()
    if changed:
        _sp.clear()       # 예전 조회 캐시(선수 → 부포)를 다시 읽게 한다(이 모듈 상태도 같이 비워진다)


def _owned(s):
    return tuple(p for _k, p in sorted((v[1], p) for p, v in s["skill"].items() if v[1]))


def subs():
    """등록된 부포(숙련도 70 이상) — 등록 순서."""
    return _owned(_state())


def skill_of(pos):
    v = _state()["skill"].get(pos)
    return v[0] if v else 0.0


def target():
    return _state()["target"]


def pref():
    s = _state()
    return s["pref"] if _owned(s) else PREF_MAIN


def complete_sub():
    """숙련도 100인 첫 부포(없으면 None) — 국가대표 선발용."""
    s = _state()
    return next((p for p in _owned(s) if s["skill"][p][0] >= MY_SUB_MAX), None)


def info():
    s = _state()
    return {"skill": {p: v[0] for p, v in s["skill"].items()}, "subs": _owned(s), "target": s["target"],
            "replace": s["replace"], "pref": s["pref"] if _owned(s) else PREF_MAIN, "week_key": s["wk"],
            "week_count": s["wn"]}


# ── 선택(화면에서 부른다) ─────────────────────────────────────────────
def options(main, foot):
    """고를 수 있는 자리 [(자리, 거리 단계 1·2)] — 가까운 자리부터."""
    from constants import FORMATION_SLOTS
    from subpos import sub_positions as _sp
    slots = sorted({x for v in FORMATION_SLOTS.values() for x in v})
    out = [(x, _sp._tier_of(main, x)) for x in slots if _sp.eligible(main, x, foot or "")]
    return sorted(out, key=lambda t: (t[1], t[0]))


def set_target(p, pos, replace=""):
    """익힐 자리를 정한다(빈 문자열 = 취소). 부포가 이미 2개인데 새 자리면 바꿀 부포(replace)가 필요하다. 반환 (성공, 안내)."""
    s = _state()
    if not pos:
        s["target"] = s["replace"] = ""
        _save(s)
        return True, "목표 자리를 비웠습니다."
    if pos not in dict(options(p.get("position") or "CM", p.get("foot") or "")) and pos not in s["skill"]:
        return False, f"{pos}은(는) 주포에서 익힐 수 없는 자리입니다."
    own = _owned(s)
    if pos not in own and len(own) >= MY_SUB_SLOTS:
        if replace not in own:
            return False, "부포가 이미 2개입니다. 새 자리와 바꿀 부포를 골라 주세요."
    else:
        replace = ""
    s["target"], s["replace"] = pos, replace
    _save(s)
    return True, f"목표 자리: {pos}" + (f" (70이 되면 {replace}와 교체)" if replace else "")


def set_pref(v):
    s = _state()
    if v not in PREF_LABEL:
        return False, "알 수 없는 선택입니다."
    if v != PREF_MAIN and not _owned(s):
        return False, "숙련도 70 이상인 부포가 있어야 고를 수 있습니다."
    s["pref"] = v
    _save(s)
    return True, f"기용 희망: {PREF_LABEL[v]}"


# ── 숙련도 상승 ───────────────────────────────────────────────────────
def _tier(main, pos):
    from subpos import sub_positions as _sp
    t = _sp._tier_of(main, pos)
    return t if t in (1, 2) else 2        # 예전 규칙으로 얻은 먼 자리도 T2로 본다


def _add(s, pos, gain, cap, year):
    """숙련도를 올리고, 70을 넘으면 부포로 등록한다. 반환 (전, 후, 등록 안내 또는 '')."""
    v = s["skill"].setdefault(pos, [0.0, None, int(year or 0)])
    old = v[0]
    v[0] = max(old, min(cap, round(old + gain, 4)))
    msg = ""
    if v[1] is None and v[0] >= MY_SUB_REGISTER - _EPS:
        own = _owned(s)
        if len(own) < MY_SUB_SLOTS:
            used = {x[1] for x in s["skill"].values() if x[1]}
            v[1] = min(k for k in range(1, MY_SUB_SLOTS + 1) if k not in used)
            msg = f"🎓 {pos} 부포 등록! (숙련도 {v[0]:.1f})"
        elif s["replace"] in own:
            v[1] = s["skill"].pop(s["replace"])[1]
            msg = f"🎓 {pos} 부포 등록! ({s['replace']}와 교체)"
            s["replace"] = ""
        if v[1] is not None:
            v[2] = int(year or 0)
    return old, v[0], msg


def _year():
    from subpos import sub_positions as _sp
    conn = _conn()
    try:
        return _sp.cur_year(conn)
    finally:
        conn.close()


def on_training(p, week, year=None):
    """"포지션 훈련" 하루. 반환 로그 줄 목록."""
    s = _state()
    pos = s["target"]
    if not pos:
        return ["   익힐 자리가 없습니다 — '🎯 포지션' 창에서 목표 자리를 골라 주세요"]
    cur = s["skill"].get(pos, [0.0])[0]
    if cur >= MY_SUB_REGISTER - _EPS:
        return [f"   {pos} 숙련도 {cur:.1f} — 70부터는 실제 출전으로만 오릅니다"]
    y = _year() if year is None else year
    key = int(y) * 100 + int(week or 0)
    n = s["wn"] if s["wk"] == key else 0
    if n >= MY_SUB_TRAIN_PER_WEEK:
        return [f"   {pos} 숙련도 {cur:.1f} — 이번 주 인정 횟수({MY_SUB_TRAIN_PER_WEEK}회)를 다 채웠습니다"]
    old, new, msg = _add(s, pos, MY_SUB_TRAIN_GAIN[_tier(p.get("position") or "CM", pos)], MY_SUB_REGISTER, y)
    s["wk"], s["wn"] = key, n + 1
    _save(s)
    return [f"   {pos} 숙련도 {old:.1f} → {new:.1f}"] + ([f"   {msg}"] if msg else [])


def on_match(p, slot, minutes, started, year=None):
    """실제로 출전한 경기 1개(경기 엔진이 기록한 자리·시간). 반환 로그 줄 목록(숙련도 변화가 없으면 [])."""
    if not slot:
        return []
    mins = max(0, min(90, int(minutes or 0)))
    y = _year() if year is None else year
    s = _state()
    conn = _conn()
    try:
        c = conn.cursor()
        ensure(c)
        c.execute("INSERT INTO my_slot_log(year, position, matches, starts, minutes) VALUES(?,?,1,?,?) "
                  "ON CONFLICT(year, position) DO UPDATE SET matches=matches+1, starts=starts+excluded.starts, "
                  "minutes=minutes+excluded.minutes", (int(y), slot, 1 if started else 0, mins))
        conn.commit()
    finally:
        conn.close()
    main = p.get("position") or "CM"
    if mins <= 0 or slot == main or slot == "GK" or (slot != s["target"] and slot not in _owned(s)):
        return []
    if s["skill"].get(slot, [0.0])[0] >= MY_SUB_MAX - _EPS:
        return []
    old, new, msg = _add(s, slot, MY_SUB_MATCH_GAIN[_tier(main, slot)] * mins / 90.0, MY_SUB_MAX, y)
    _save(s)
    return [f"🎯 {slot} 출전 {mins}분 — 숙련도 {old:.1f} → {new:.1f}"] + ([msg] if msg else [])


def slot_log(year):
    """그 해 실제로 뛴 자리 [(자리, 경기, 선발, 분)] — 많이 뛴 순."""
    conn = _conn()
    try:
        return [tuple(r) for r in conn.execute(
            "SELECT position, matches, starts, minutes FROM my_slot_log WHERE year=? ORDER BY minutes DESC, position",
            (int(year),)).fetchall()]
    except Exception:
        return []
    finally:
        conn.close()


def season_position(c, year, main):
    """[2026-12-25 신설, 신민용 확정] 그 해 대표 포지션 = 실제로 가장 오래 뛴 자리(분). 같으면 주포 우선(주포가 없으면 경기 수
    많은 쪽). 연도별 포지션 기록과 개인상 심사가 쓴다 — 선수의 주포·부포와는 별개다(여기서는 읽기만 한다).
    출전 기록이 없거나, 기록이 그 해 리그 출전의 절반에 못 미치면(이 기능이 들어온 첫 시즌처럼 앞쪽 경기가 기록에 없는
    경우 — 뒤쪽 몇 경기로 시즌을 잘못 대표하지 않게) None."""
    try:
        rows = [tuple(r) for r in c.execute(
            "SELECT position, matches, minutes FROM my_slot_log WHERE year=? AND matches>0", (int(year),)).fetchall()]
    except Exception:
        return None
    if not rows:
        return None
    lg = c.execute("SELECT matches FROM my_player_season_stats WHERE year=?", (int(year),)).fetchone()
    if lg is None:       # 아직 시즌 중 — 지금까지의 리그 출전 수로 본다
        lg = c.execute("SELECT mp.season_matches FROM my_player mp JOIN season_state s ON s.id=1 "
                       "WHERE mp.id=1 AND s.current_year=?", (int(year),)).fetchone()
    if lg and sum(r[1] for r in rows) * 2 < (lg[0] or 0):
        return None
    top = max(r[2] for r in rows)
    best = [r for r in rows if r[2] == top]
    if any(r[0] == main for r in best):
        return main
    return min(best, key=lambda r: (-r[1], r[0]))[0]


# ── 경기·배치에서 읽는 값 ─────────────────────────────────────────────
def apply(d, with_pref=False):
    """내 선수 dict에 부포·숙련도(with_pref면 기용 희망도)를 싣는다. 아무것도 없으면 아무 키도 붙지 않는다(예전과 같은 값)."""
    for k in ("sub_pos", "sub_pos2", "my_skill", "my_pref"):
        d.pop(k, None)
    s = _state()
    own = _owned(s)
    if own:
        d["sub_pos"] = own[0]
        if len(own) > 1:
            d["sub_pos2"] = own[1]
    sk = tuple(sorted((p, round(v[0], 4)) for p, v in s["skill"].items() if v[0] > 0))
    if sk:
        d["my_skill"] = sk
    if with_pref and own and s["pref"] != PREF_MAIN:
        d["my_pref"] = (s["pref"], own)
    return d


def effective(main_v, full_v, skill):
    """숙련도에 따른 그 자리 값 — 부포가 없을 때 값(main_v)에서 부포일 때 값(full_v)까지 직선."""
    if skill >= MY_SUB_MAX or full_v <= main_v:
        return max(main_v, full_v)
    return main_v + (full_v - main_v) * skill / MY_SUB_MAX


def choose_slot(ai, slots, me, cur, fill, value):
    """기용 희망 반영 — cur = (선발 11명, 내 자리, 강제 여부)는 지금 규칙의 배치. 등록된 부포 자리에 세운 배치 중 전력 합이
    가장 높은 것이 지금 배치보다 허용치 안으로만 낮으면 그 배치를 돌려준다. 아니면 cur 그대로.
    fill(선수들, 자리들) = 나머지 10자리를 채우는 함수, value(선수, 자리) = 그 자리 유효 OVR."""
    pf = me.get("my_pref")
    placed, idx, _forced = cur
    if not pf or idx is None or slots[idx] in pf[1]:
        return cur
    spots = [j for j, x in enumerate(slots) if x in pf[1]]
    if not spots:
        return cur
    base = sum(value(q, x) for q, x in zip(placed, slots) if q is not None)
    best = None
    for j in spots:
        rs = [x for k, x in enumerate(slots) if k != j]
        rest = fill(ai, rs)
        sc = sum(value(q, x) for q, x in zip(rest, rs) if q is not None) + value(me, slots[j])
        if best is None or sc > best[0] + _EPS:
            best = (sc, j, list(rest))
    ok = best[0] >= base - (MY_SUB_PREFER_LOSS if pf[0] == PREF_PREFER else 0.0) - _EPS
    if ok:
        out = list(best[2])
        out.insert(best[1], me)
    else:
        out = list(placed)
    for q in ai:                       # 앞선 배치 호출이 남긴 자리 표시를 최종 배치 기준으로 다시 붙인다
        q.pop("_slot_idx", None)
    for k, q in enumerate(out):
        if q is not None:
            q["_slot_idx"] = k
    return (out, best[1], False) if ok else cur