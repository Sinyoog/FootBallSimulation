"""match_sim/match_events.py — 경기 상세용 사건 정리 [2026-12-18 신설, 신민용 확정 "1단계"]

저장된 경기 기록(payload: possession_log · player_ratings · subs · team_stats_detail)만 읽어서
  · 선수별 통계(누가 몇 분에 슈팅·파울·오프사이드…) — 전체 / 전반 / 후반 / 연장
  · 전체 사건 목록(파울→카드, PK 반칙→키커→결과, 코너→슈팅을 한 줄로 연결)
을 만든다. 난수·DB·Qt를 쓰지 않는다. 저장돼 있지 않은 값은 만들지 않는다(키커·파울 이유가 없는 예전 경기는 비워 둔다).
화면(경기 통계·전체 사건)과 복사가 같은 결과를 쓴다 — 계산은 요청할 때 한 번만(build_cached).
"""
from match_sim.tactical_engine import timeline_minute, TIMELINE_ET1_BASE, TIMELINE_ET2_BASE
from match_sim.match_recorder import FOUL_WHY

MY_ID = -1
ALL, H1, H2, ET = "all", "h1", "h2", "et"
PHASE_LABEL = {ALL: "전체", H1: "전반", H2: "후반", ET: "연장"}
OPP_TEAM = "\x01"            # 사건 문구 속 "상대 팀 이름" 자리 — 팀 이름을 아는 화면 쪽이 바꿔 넣는다
SHOTS = ("goal", "save", "shot_off", "blocked")

# (키, 이름) — 선수별 기록이 있는 통계. 화면 순서.
PLAYER_STATS = (("shots", "슈팅"), ("shots_on", "유효 슈팅"), ("corners", "코너킥"), ("fouls", "파울"),
                ("offsides", "오프사이드"), ("yellow_cards", "옐로카드"), ("red_cards", "레드카드"), ("saves", "세이브"),
                ("own_goals", "자책골"))         # 자책골은 있는 경기에만 줄이 나온다(stat_rows)
SUB_REASON = {"injury": "부상", "halftime": "하프타임", "booked": "경고 관리", "attack": "공격 강화", "defend": "수비 강화",
              "tired": "체력"}

# [2026-12-18 신민용 리포트: "교체를 공격 강화라고 표시했는데 실제로는 CB를 CB로 교체"] 엔진의 교체 이유 "attack"/"defend"는
# "지고 있는 60분 이후 / 이기고 있는 75분 이후"라는 상황만 뜻한다 — 들어온 선수는 늘 나간 선수의 자리(slot)에 그대로 서고
# 포메이션은 바뀌지 않는다. 그래서 그 자리에 가장 잘 맞는 같은 포지션 후보가 들어오면 전술적으로는 아무것도 바뀌지 않은
# 교체다. 화면에서는 들어온 선수의 등록 포지션(in_pos — 2026-12-18부터 교체 기록에 남김)이 그 자리보다 실제로 앞(공격) /
# 뒤(수비)일 때만 "공격 강화"/"수비 강화"라고 쓰고, 아니면 "같은 역할 교체"로 쓴다. in_pos가 없는 예전 경기는 예전 문구.
_THIRD_RANK = {"DEF": 0, "MID": 1, "ATT": 2}


def _pos_rank(pos):
    from match_sim.tactical_engine import _POS_XY, _third_of
    xy = _POS_XY.get(pos or "")
    return None if xy is None else _THIRD_RANK[_third_of(xy[0])]


def sub_reason_key(s):
    """교체 기록(dict — reason·slot·in_pos) → 화면에 쓸 이유 키. "attack"/"defend"가 실제 공격·수비 강화가 아니면 "same_role"."""
    reason = s.get("reason")
    if reason not in ("attack", "defend") or not s.get("in_pos"):
        return reason
    a, b = _pos_rank(s.get("in_pos")), _pos_rank(s.get("slot") or s.get("out_pos"))
    if a is None or b is None:
        return reason
    if (reason == "attack" and a > b) or (reason == "defend" and a < b):
        return reason
    return "same_role"


SUB_REASON_SHOWN = dict(SUB_REASON, same_role="같은 역할 교체")


# ── 시간 ──────────────────────────────────────────────────
def _clock_minute(r):
    """엔진 시계(half, sec) → 내부 분(정수). 없으면 None."""
    h, s = r.get("half"), r.get("sec")
    if h is None or s is None:
        return None
    k = int(float(s) // 60)
    return {1: min(45, 1 + k), 2: (46 + k if k < 45 else min(96, 46 + k)),
            3: min(112, 97 + k), 4: min(127, 113 + k)}.get(h)


def minute_code(r):
    """기록 → 타임라인 분 코드. 내 개인 사건과 합쳐진 기록(text 있음)은 min이 이미 분 코드로 바뀌어 있거나 다른
    분으로 옮겨졌을 수 있어(tactical_engine.merge_personal_events) 엔진 시계로 되돌린다."""
    m = int(float(r.get("min") or 0))
    if r.get("text") is not None:
        c = _clock_minute(r)
        if c is not None and abs(c - m) > 1:
            return timeline_minute(c)
        if m >= TIMELINE_ET1_BASE:
            return m
    return timeline_minute(m)


def phase_of(r):
    h = r.get("half")
    if h in (1, 2):
        return H1 if h == 1 else H2
    if h in (3, 4):
        return ET
    c = minute_code(r)
    return ET if c >= TIMELINE_ET1_BASE else (H1 if c <= 45 else H2)


def fmt(code):
    """분 코드 → "43" / "90+2" / "105"."""
    if code >= TIMELINE_ET2_BASE:
        return str(code - TIMELINE_ET2_BASE)
    if code >= TIMELINE_ET1_BASE:
        return str(code - TIMELINE_ET1_BASE)
    return f"90+{code - 90}" if 91 <= code <= 100 else str(code)


def _order(plog):
    """시간순 기록. 엔진 시계가 있으면 그 순서(합쳐진 기록의 min이 바뀌어도 원래 순서 유지)."""
    rs = [r for r in plog if isinstance(r, dict)]
    if rs and all(r.get("half") is not None and r.get("sec") is not None for r in rs):
        return sorted(rs, key=lambda r: (r["half"], r["sec"]))
    return sorted(rs, key=lambda r: float(r.get("min") or 0))


# ── 이름·사용 가능 여부 ───────────────────────────────────
def name_map(payload):
    names = {}
    pr = payload.get("player_ratings") or {}
    for side in ("home", "away"):
        for e in (pr.get(side) or []):
            if e and e.get("id") is not None and e.get("name"):
                names[e["id"]] = e["name"]
    for sd in ((payload.get("subs") or {}).values()):
        for s_ in (sd or []):
            for k in ("out", "in"):
                if s_.get(f"{k}_id") is not None and s_.get(f"{k}_name"):
                    names.setdefault(s_[f"{k}_id"], s_[f"{k}_name"])
    return names


def usable(data, payload, names):
    """선수별로 풀어 쓸 수 있는 기록인가 — 실제 엔진 기록(선수 id 있음)이고 골 수가 스코어와 같을 때만.
    통계 숫자에서 거꾸로 채운 기록(match_flow)·내 골이 다른 선수 이름으로 찍힌 옛 기록은 쓰지 않는다."""
    plog = payload.get("possession_log") or []
    sc = {"home": 0, "away": 0}
    has_id = False
    for r in plog:
        if not isinstance(r, dict):
            continue
        o = r.get("outcome")
        if o == "goal":
            if r.get("scorer_id") is None or r.get("team") not in sc:
                return False
            sc[r["team"]] += 1
            has_id = True
        elif o in SHOTS:
            if r.get("shooter_id") is None:
                return False
            has_id = True
    if not has_id:
        return False
    if sc["home"] != int(data.get("home_score") or 0) or sc["away"] != int(data.get("away_score") or 0):
        return False
    return not (payload.get("played", True) and MY_ID not in names)


# ── 연결(파울→카드, PK 반칙→키커) ──────────────────────────
def links(rs):
    """시간순 기록 → ({id(카드 기록): 파울 기록}, {id(PK 슈팅): 파울 기록}). 한 번 훑기만 한다."""
    card, pk = {}, {}
    last = None                              # 바로 앞 파울(사이에 카드만 있을 때)
    wait = {"home": [], "away": []}          # 아직 키커가 안 찬 PK — 공격 팀별
    for r in rs:
        o = r.get("outcome")
        if o == "foul":
            last = r
            if r.get("pk"):
                wait["away" if r.get("team") == "home" else "home"].append(r)
        elif o in ("yellow", "red"):
            if last is not None and last.get("player_id") == r.get("player_id") and last.get("team") == r.get("team"):
                card[id(r)] = last
        else:
            last = None
            if o in SHOTS and r.get("kind") == "pk" and wait.get(r.get("team")):
                pk[id(r)] = wait[r["team"]].pop(0)
    return card, pk


def foul_reason(f, prev=None):
    """파울 이유 문구 — 저장된 why. 예전 경기는 엔진이 파울 바로 앞에 남긴 경합 기록이 같은 두 선수일 때만."""
    why = FOUL_WHY.get(f.get("why"))
    if why is None and prev and prev.get("outcome") == "buildup" and \
            (prev.get("half"), prev.get("sec")) == (f.get("half"), f.get("sec")) and f.get("sec") is not None:
        who = {f.get("player_id"), f.get("victim_id")}
        if prev.get("def_action") == "foul" and {prev.get("actor_id"), prev.get("def_actor_id")} == who:
            why = FOUL_WHY["dribble"] if prev.get("action") == "dribble" else FOUL_WHY["tackle"]
        elif prev.get("aerial") and {prev["aerial"].get("att_id"), prev["aerial"].get("def_id")} == who:
            why = FOUL_WHY["aerial"]
    if why and f.get("dogso"):
        why += "·득점 기회 저지"
    return why or ""


def reasons(rs):
    """{id(파울 기록): 이유 문구}"""
    out, prev = {}, None
    for r in rs:
        if r.get("outcome") == "foul":
            out[id(r)] = foul_reason(r, prev)
        prev = r
    return out


# ── 본체 ──────────────────────────────────────────────────
_HEAD = {"header": "헤더", "corner_header": "헤더", "long": "중거리", "far": "중거리", "rebound": "리바운드"}


def _shooter(r):
    """슈팅한 선수 — 자책골이면 scorer_id가 수비 선수라 shooter_id를 본다."""
    return r.get("scorer_id") if r["outcome"] == "goal" and not r.get("own_goal") else r.get("shooter_id")


def _shot_head(r):
    if r.get("kind") == "pk":
        return "PK"
    if r.get("kind") == "fk":
        return "프리킥"
    return _HEAD.get(r.get("ctx"), "")


def build(data):
    """경기 dict → 사건·통계 묶음. 선수별로 풀 수 없는 경기는 {"ok": False, "halves": ...}."""
    payload = data.get("payload") or {}
    out = {"ok": False, "stats": {}, "events": [], "phases": [], "halves": _halves(payload)}
    names = name_map(payload)
    if not usable(data, payload, names):
        return out
    if MY_ID not in names:
        names[MY_ID] = "나"
    rs = _order(payload.get("possession_log") or [])
    card_f, pk_f = links(rs)
    why = reasons(rs)
    # [2026-12-18] 교체 기록(자리·들어온 선수 포지션) — 사건 줄의 교체 이유 표시용(sub_reason_key)
    sub_of = {(sd, s_.get("in_id"), s_.get("out_id")): s_ for sd, lst in ((payload.get("subs") or {}).items())
              for s_ in (lst or []) if isinstance(s_, dict)}

    def nm(i):
        return names.get(i) or "?"

    stats = {ph: {k: {"home": [], "away": []} for k, _l in PLAYER_STATS} for ph in (ALL, H1, H2, ET)}

    def add(key, side, pid, r, note=""):
        """선수별 기록 한 건. pid None = 선수가 저장돼 있지 않음(예전 경기의 코너)."""
        it = (minute_code(r), pid, nm(pid) if pid is not None else None, note)
        stats[ALL][key][side].append(it)
        stats[phase_of(r)][key][side].append(it)

    cards_of = {}                 # id(파울) → [카드 기록]
    for r in rs:
        if id(r) in card_f:
            cards_of.setdefault(id(card_f[id(r)]), []).append(r)
    two_y = {(r.get("team"), r.get("player_id")) for r in rs
             if r.get("outcome") == "red" and r.get("reason") == "second_yellow"}
    pk_shot = {id(f): s for s in rs if id(s) in pk_f for f in (pk_f[id(s)],)}
    corner_shot, cur = {}, None   # 코너 → 이어진 첫 슈팅
    for r in rs:
        if r.get("outcome") == "corner":
            cur = r
        elif cur is not None and r.get("outcome") in SHOTS:
            if r.get("kind") == "corner" and r.get("team") == cur.get("team"):
                corner_shot[id(cur)] = r
            cur = None
    used = {id(s) for s in corner_shot.values()} | set(pk_f) | set(card_f)

    score = {"home": 0, "away": 0}
    ncard, after = {}, {}         # 골 기록 → 그 골이 들어간 뒤 스코어
    for r in rs:
        if r.get("outcome") == "goal":
            score[r["team"]] += 1
            after[id(r)] = f"[{score['home']}-{score['away']}]"

    def result(r):
        """슈팅 결과 문구."""
        o = r["outcome"]
        if o == "goal" and r.get("own_goal"):
            return f"{nm(r.get('scorer_id'))} 맞고 자책골 {after[id(r)]}"
        if o == "goal":
            a = r.get("assist_id")
            return "골" + (f" (도움: {nm(a)})" if a is not None else "") + f" {after[id(r)]}"
        if o == "save":
            if r.get("blocker_id") is not None:
                return f"막힘 ({nm(r['blocker_id'])})"
            return "선방" + (f" ({nm(r['gk_id'])})" if r.get("gk_id") is not None else "")
        if o == "blocked":
            return "막힘" + (f" ({nm(r['blocker_id'])})" if r.get("blocker_id") is not None else "")
        return "빗나감"

    def foul_note(f):
        """"→ 당한 선수 (이유·PK 허용)" """
        vt = f"→ {nm(f['victim_id'])}" if f.get("victim_id") is not None else ""
        w = "·".join(x for x in (why.get(id(f)) or "", "PK 허용" if f.get("pk") else "") if x)
        return f"{vt} ({w})".strip() if w else vt

    def card_txt(c):
        key = (c.get("team"), c.get("player_id"))
        if c["outcome"] == "red":
            return "🟥 퇴장" + (" (경고 2회)" if c.get("reason") == "second_yellow" else "")
        ncard[key] = ncard.get(key, 0) + 1
        return "" if (ncard[key] >= 2 and key in two_y) else "🟨 경고"     # 두 번째 경고는 퇴장이 대신 말한다

    events = []                   # (분 코드, 구간, 팀, 문구, 강조)

    def ev(r, side, text, strong=""):
        events.append((minute_code(r), phase_of(r), side, text, strong))

    for r in rs:
        o, t = r.get("outcome"), r.get("team")
        if t not in ("home", "away"):
            continue
        opp = "away" if t == "home" else "home"
        if o in SHOTS:
            sid = _shooter(r)
            og = bool(r.get("own_goal"))
            head = _shot_head(r)
            short = {"goal": "골", "save": "막힘" if r.get("blocker_id") is not None else "선방",
                     "blocked": "막힘", "shot_off": "빗나감"}[o]
            if og:
                short = "수비 맞고 자책골"
                add("own_goals", opp, r.get("scorer_id"), r, f"{nm(sid)} 슈팅")
            note = f"{head} {short}".strip()
            add("shots", t, sid, r, note)
            if o in ("goal", "save") and not og:
                add("shots_on", t, sid, r, note)
            if o == "save" and r.get("gk_id") is not None:
                add("saves", opp, r["gk_id"], r, nm(sid) + (" PK" if r.get("kind") == "pk" else ""))
            if id(r) not in used:
                h = f"{head} " if head else ""
                if og:
                    ev(r, t, f"🔴 자책골 — {nm(r.get('scorer_id'))} ({OPP_TEAM}) · {nm(sid)} {h}슈팅이 맞고 들어감 {after[id(r)]}",
                       "goal")
                elif o == "goal":
                    ev(r, t, f"⚽ {h}골 — {nm(sid)}" + result(r)[1:], "goal")
                else:
                    ev(r, t, f"👟 {h}슈팅 — {nm(sid)} → {result(r)}")
        elif o == "corner":
            k = r.get("taker_id")
            add("corners", t, k, r, "짧은 코너" if r.get("short") else "")
            txt = "🚩 코너킥" + (f" — {nm(k)}" if k is not None else "") + (" (짧게)" if r.get("short") else "")
            s = corner_shot.get(id(r))
            if s is not None:
                sid = _shooter(s)
                h = _shot_head(s) or "슈팅"
                txt += f" → {nm(sid)} {h} → {result(s)}"
            ev(r, t, txt, "goal" if s is not None and s["outcome"] == "goal" else "")
        elif o == "foul":
            w = why.get(id(r)) or ""
            cs = cards_of.get(id(r)) or []
            ctx = [card_txt(c) for c in cs]
            ctx = [c for c in ctx if c]
            vt = nm(r["victim_id"]) if r.get("victim_id") is not None else ""
            add("fouls", t, r.get("player_id"), r, foul_note(r))
            txt = ("🎯 PK 반칙" if r.get("pk") else "✋ 파울") + f" — {nm(r.get('player_id'))}" + \
                (f" → {vt}" if vt else "") + (f" ({w})" if w else "")
            for c in ctx:
                txt += f" → {c}"
            strong = "red" if any(c["outcome"] == "red" for c in cs) else ("yellow" if ctx else "")
            s = pk_shot.get(id(r))
            if s is not None:
                sid = _shooter(s)
                m1 = minute_code(s)
                txt += f" → 키커 {nm(sid)} ({OPP_TEAM}" + (f", {fmt(m1)}'" if m1 != minute_code(r) else "") + f") → {result(s)}"
                if s["outcome"] == "goal":
                    strong = "goal"
            ev(r, t, txt, strong)
        elif o == "offside":
            add("offsides", t, r.get("player_id"), r)
            ev(r, t, f"🚫 오프사이드 — {nm(r.get('player_id'))}")
        elif o in ("yellow", "red"):
            f = card_f.get(id(r))
            note = foul_note(f) if f is not None else ""
            if o == "red" and r.get("reason") == "second_yellow":
                note = f"경고 2회 {note}".strip()
            add("yellow_cards" if o == "yellow" else "red_cards", t, r.get("player_id"), r, note)
            if f is None:
                c = card_txt(r)
                if c:
                    ev(r, t, f"{c} — {nm(r.get('player_id'))}", o)
        elif o == "sub":
            _s = sub_of.get((r.get("team"), r.get("in_id"), r.get("out_id")))
            w = SUB_REASON_SHOWN.get(sub_reason_key(dict(_s or {}, reason=r.get("reason"))))
            ev(r, t, f"🔄 교체{f'({w})' if w else ''} — OUT {nm(r.get('out_id'))} → IN {nm(r.get('in_id'))}", "sub")
    out["ok"] = True
    out["stats"] = stats
    out["events"] = events
    has_et = bool(payload.get("went_extra_time")) or any(e[1] == ET for e in events)
    out["phases"] = [ALL, H1, H2] + ([ET] if has_et else [])
    return out


def build_cached(data):
    """같은 경기 창에서는 한 번만 계산한다(구간 전환·펼치기·복사가 같은 결과를 쓴다)."""
    b = data.get("_match_events")
    if b is None:
        b = data["_match_events"] = build(data)
    return b


def _halves(payload):
    """구간별 점유율·패스 성공률 {구간: {"poss": (홈, 원정), "pass_acc": (홈, 원정)}} — 저장돼 있을 때만."""
    d = payload.get("team_stats_detail") or {}
    hs, as_ = (d.get("home") or {}).get("halves"), (d.get("away") or {}).get("halves")
    if not hs or not as_:
        d = payload.get("half_stats") or {}
        hs, as_ = d.get("home"), d.get("away")
    if not hs or not as_:
        return {}

    def tot(rows, hset, i):
        return sum(float(r[i]) for r in rows if r[0] in hset)
    out = {}
    for ph, hset in ((H1, (1,)), (H2, (2,)), (ET, (3, 4))):
        a, b = tot(hs, hset, 1), tot(as_, hset, 1)
        if a + b <= 0:
            continue
        # 저장은 실제 값, 표시는 전체 점유율과 같은 30~70% 한도(game_engine._derive_match_stats) — 전체 70%인데 전반·후반은
        # 둘 다 75%로 나오는 모순을 막는다.
        hp = max(30, min(70, int(round(100.0 * a / (a + b)))))
        pa = []
        for rows in (hs, as_):
            n = tot(rows, hset, 2)
            pa.append(tot(rows, hset, 3) / n if n else None)
        out[ph] = {"poss": (hp, 100 - hp), "pass_acc": tuple(pa)}
    return out


def by_player(items):
    """[(분, id, 이름, 설명)] → [(이름 또는 None, id, [(분, 설명)…])] — 많이 한 선수부터, 같으면 먼저 한 선수부터."""
    g = {}
    for m, pid, n, note in items:
        g.setdefault(pid, (n, pid, []))[2].append((m, note))
    return sorted(g.values(), key=lambda x: -len(x[2]))     # sort는 안정적 — 첫 사건 순서 유지


def player_line(n, recs):
    """"김민수 3회 — 12' 골 / 34' 선방 / 67' 빗나감" """
    body = " / ".join(f"{fmt(m)}'" + (f" {note}" if note else "") for m, note in recs)
    return f"{n or '선수 기록 없음'} {len(recs)}회 — {body}"


def stat_rows(data, phase=ALL):
    """화면·복사 공용 통계 줄 [(키, 이름, 홈 값, 원정 값)]. 없는 값은 "-"(만들지 않는다)."""
    b = build_cached(data)
    ts = (data.get("payload") or {}).get("team_stats") or {}
    h, a = ts.get("home") or {}, ts.get("away") or {}

    def pct(v):
        return "-" if v is None else f"{float(v) * 100:.0f}%"
    if phase == ALL:
        poss = (f"{h.get('poss', 0)}%", f"{a.get('poss', 0)}%")
        pas = (pct(h.get("pass_acc", 0)), pct(a.get("pass_acc", 0)))
    else:
        hv = b["halves"].get(phase)
        poss = tuple(f"{v}%" for v in hv["poss"]) if hv else ("-", "-")
        pas = tuple(pct(v) for v in hv["pass_acc"]) if hv else ("-", "-")
    rows = [("poss", "점유율") + poss]
    for k, lab in PLAYER_STATS:
        if k == "own_goals" and not (b["ok"] and any(b["stats"][ALL][k].values())):
            continue
        if b["ok"]:
            rows.append((k, lab, len(b["stats"][phase][k]["home"]), len(b["stats"][phase][k]["away"])))
        elif phase == ALL:
            rows.append((k, lab, h.get(k, 0), a.get(k, 0)))
        else:
            rows.append((k, lab, "-", "-"))
        if k == "fouls":
            rows.append(("pass_acc", "패스 성공률") + pas)
    return rows


_STAT_TITLE = {ALL: "경기 통계", H1: "전반 통계", H2: "후반 통계", ET: "연장 통계"}


def phase_text(data, phase, home, away):
    """복사용 — 그 구간 통계 줄. 저장돼 있지 않은 값("-")은 줄을 뺀다."""
    return [f"[{_STAT_TITLE[phase]}]  {home} - {away}"] + \
        [f"  {lab}: {hv} - {av}" for _k, lab, hv, av in stat_rows(data, phase) if hv != "-"]


def players_text(data, home, away):
    """복사용 — 선수별 기록(경기 통계 창에서 항목을 펼쳤을 때와 같은 자료)."""
    b = build_cached(data)
    if not b["ok"]:
        return ["(선수별·전후반 기록이 저장되지 않은 경기)"]
    L = ["", "[선수별 기록]"]
    for k, lab in PLAYER_STATS:
        sd = b["stats"][ALL][k]
        if not sd["home"] and not sd["away"]:
            continue
        L.append(f"- {lab}")
        for side, tn in (("home", home), ("away", away)):
            if sd[side]:
                L.append(f"  {tn}")
                L.extend(f"    {player_line(n, recs)}" for n, _pid, recs in by_player(sd[side]))
    return L