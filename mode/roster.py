# -*- coding: utf-8 -*-
"""게임 모드 — 역대 선수단 복원. [2026-12-12 신설, 신민용 확정]

"2005 아스날" = hist.team_season_lineup(2005, 아스날)의 선발 11명·후보 + 그 선수들의 2005년 세부 능력치
(hist.team_season_player_stats — 팀 스냅샷과 같은 순간에 저장, database.py 표 주석 참고).
"2006 월드컵 브라질" = intl_squad(그 대회, 브라질) 26인 + intl_formations(포메이션·감독) + 그 해 능력치.

능력치 출처(선수마다 exact 표시):
  1) 그 해 스냅샷이 있으면 그대로(exact=True).
  2) 없으면(이 저장 기능 이전 시즌 등) 그 해 OVR(ai_player_ovr_history)에 맞춰 복원 — 현역은 지금 능력치를
     같은 폭으로 옮기고, 은퇴 선수는 포지션 무관 균일형(모든 능력치 = OVR)에서 OVR을 맞춘다(exact=False).

DB는 읽기만 한다. 선수 dict는 경기 엔진(chain_engine)이 읽는 키(능력치 15개·ovr·age·position)를 그대로 갖는다.
"""

from constants import FORMATION_SLOTS, ai_player_code
from database import ALL_STATS, calc_ovr
from records import lineup_pack as _lup   # [2026-12-25] 팀 라인업 기록(압축본·원문 모두) 읽기

# ai_lifecycle.STAT_SNAP_FIELDS / stat_snap_decode와 같은 규칙(그쪽을 바꾸면 여기도) — ai_lifecycle(1.8만 줄)을
# 화면에서 굳이 불러오지 않으려고 따로 둔다.
STAT_FIELDS = ("ovr", "age") + tuple(ALL_STATS)
MY_ID = -1


def decode_stats(st):
    return dict(zip(STAT_FIELDS, (ord(ch) - 1 for ch in st)))


def _conn():
    from database import get_conn
    return get_conn()


def _chunks(seq, n=500):
    seq = list(seq)
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def _current_year(conn):
    try:
        r = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()
        return int(r[0]) if r and r[0] else None
    except Exception:
        return None


def _fit_ovr(position, stats, target):
    """능력치 전체를 같은 폭으로 옮겨 calc_ovr(position) == target 근처로 맞춘다(개성 유지)."""
    from database import _lift_stats_to_ovr, _lower_stats_to_ovr
    o = calc_ovr(position, stats)
    if o < target:
        stats, o = _lift_stats_to_ovr(position, stats, o, target)
    elif o > target:
        stats, o = _lower_stats_to_ovr(position, stats, o, target)
    return stats


def player_info(conn, ids, year):
    """{선수 id: 선수 dict} — 그 해 능력치·이름·등록 포지션·국적. 내 선수는 id -1."""
    ids = [i for i in dict.fromkeys(ids) if i is not None]
    real = [i for i in ids if i >= 0]
    snap, active, retired, ovr_h = {}, {}, {}, {}
    _cols = "id, position, nationality, foot, age, ovr, " + ", ".join(ALL_STATS)
    for ch in _chunks(real):
        ph = ",".join("?" * len(ch))
        try:
            for pid, st in conn.execute(
                    f"SELECT player_id, st FROM hist.team_season_player_stats WHERE year=? AND player_id IN ({ph})",
                    (year, *ch)):
                if st:
                    snap[pid] = decode_stats(st)
        except Exception:
            pass   # 저장 기능 이전 세이브 — 표 자체가 없을 수 있다
        for r in conn.execute(f"SELECT {_cols} FROM ai_players WHERE id IN ({ph})", ch):
            active[r[0]] = r
        for r in conn.execute(f"SELECT id, position, nationality, ovr, age, retirement_year "
                              f"FROM ai_players_retired WHERE id IN ({ph})", ch):
            retired[r[0]] = r
        for pid, o in conn.execute(f"SELECT player_id, ovr FROM hist.ai_player_ovr_history "
                                   f"WHERE year=? AND player_id IN ({ph})", (year, *ch)):
            ovr_h[pid] = o
    try:
        from database import get_ai_player_custom_names
        custom = get_ai_player_custom_names(real, conn) if real else {}
    except Exception:
        custom = {}
    cur_year = _current_year(conn) or year
    out = {}
    for pid in real:
        a, rt = active.get(pid), retired.get(pid)
        if a is not None:
            pos, nat, foot = a[1] or "CM", a[2] or "", a[3] or ""
        elif rt is not None:
            pos, nat, foot = rt[1] or "CM", rt[2] or "", ""
        else:
            continue   # 어디에도 없는 선수(손상된 기록) — 빼고 진행
        d = {"src_id": pid, "name": custom.get(pid) or ai_player_code(pid), "position": pos,
             "nationality": nat, "foot": foot}
        s = snap.get(pid)
        if s is not None:
            d.update(s)
            d["exact"] = True
        else:
            o = ovr_h.get(pid) or (a[5] if a is not None else rt[3]) or 50
            if a is not None:
                stats = {k: a[6 + i] or 50 for i, k in enumerate(ALL_STATS)}
                age = (a[4] or 25) - (cur_year - year)
            else:
                stats = {k: o for k in ALL_STATS}
                age = (rt[4] or 30) - ((rt[5] or year) - year)
            stats = _fit_ovr(pos, stats, o)
            d.update(stats)
            d["ovr"], d["age"], d["exact"] = o, max(15, age), False
        out[pid] = d
    if MY_ID in ids:
        try:
            r = conn.execute(f"SELECT name, position, nationality, foot, age, ovr, {', '.join(ALL_STATS)} "
                             "FROM my_player WHERE id=1").fetchone()
        except Exception:
            r = None
        if r:
            d = {"src_id": MY_ID, "name": r[0] or "나", "position": r[1] or "CM", "nationality": r[2] or "",
                 "foot": r[3] or ""}
            try:
                st = conn.execute("SELECT st FROM hist.team_season_player_stats WHERE year=? AND player_id=?",
                                  (year, MY_ID)).fetchone()
            except Exception:
                st = None
            if st and st[0]:
                d.update(decode_stats(st[0]))
                d["exact"] = True
            else:
                d.update({k: r[6 + i] or 40 for i, k in enumerate(ALL_STATS)})
                d["ovr"], d["age"], d["exact"] = r[5] or 40, r[4] or 20, False
            out[MY_ID] = d
    return out


def _style_for(conn, manager_id):
    if not manager_id:
        return None
    try:
        r = conn.execute("SELECT style_attack, style_buildup, style_press, manager_type FROM managers WHERE id=?",
                         (manager_id,)).fetchone()
    except Exception:
        return None
    if not r:
        return None
    return {"style_attack": r[0], "style_buildup": r[1], "style_press": r[2], "manager_type": r[3]}


def _club_manager_id(conn, team_id, year):
    """그 해 그 팀을 실제로 지휘한 감독. [2026-12-18 버그수정] 예전엔 시작 연도가 가장 늦은 재임을 골라서, 시즌 끝에
    감독이 바뀐 해는 후임(다음 시즌부터 지휘)의 전술 성향이 들어갔다 — 화면에 뜨는 감독과 같은 규칙
    (world_browser._pick_tenure_for_year: 그 해에 끝난 재임이 있으면 그쪽)으로 맞춘다."""
    try:
        rows = conn.execute("SELECT id, manager_id, start_year, end_year FROM team_managers "
                            "WHERE team_id=? AND start_year<=? AND (end_year IS NULL OR end_year>=?)",
                            (team_id, year, year)).fetchall()
    except Exception:
        return None
    ended = [r for r in rows if r[3] == year]
    r = min(ended, key=lambda x: x[0]) if ended else max(rows, key=lambda x: x[0], default=None)
    return r[1] if r else None


def _finish(entry):
    """선발 평균 OVR·복원 비율 등 요약값."""
    lu = [p for p in entry["lineup"] if p]
    entry["ovr11"] = round(sum(p["ovr"] for p in lu) / len(lu), 1) if lu else 0.0
    allp = lu + entry["bench"]
    entry["approx"] = sum(1 for p in allp if not p.get("exact"))
    entry["size"] = len(allp)
    return entry


# ─────────────────────────── 클럽 ───────────────────────────

def club_seasons(team_id, conn=None):
    """고를 수 있는 연도 — [{"year", "halves": [1, 2] 또는 [2], "exact": 그 해 능력치 스냅샷 있음}] 최근 연도부터."""
    own = conn is None
    conn = conn or _conn()
    try:
        full = {r[0] for r in conn.execute("SELECT year FROM hist.team_season_lineup WHERE team_id=?", (team_id,))}
        half = {r[0] for r in conn.execute("SELECT year FROM hist.team_season_lineup_half WHERE team_id=?",
                                           (team_id,))}
        out = []
        for y in sorted(full | half, reverse=True):
            try:
                ex = conn.execute("SELECT 1 FROM hist.team_season_player_stats WHERE year=? LIMIT 1",
                                  (y,)).fetchone() is not None
            except Exception:
                ex = False
            out.append({"year": y, "halves": [h for h in (1, 2) if (y in half if h == 1 else y in full)],
                        "exact": ex})
        return out
    finally:
        if own:
            conn.close()


def club_entry(team_id, year, half=2, conn=None):
    """그 해 그 팀 선수단. half=2: 시즌 끝(하반기) 스냅샷, 1: 상반기(겨울 이적시장 직전) 스냅샷.
    상반기 선수단도 능력치는 그 해 스냅샷(시즌 끝 기준)을 쓴다 — 시즌 중 능력치 변화는 작다."""
    own = conn is None
    conn = conn or _conn()
    try:
        tbl = "team_season_lineup" if half == 2 else "team_season_lineup_half"
        r = conn.execute(f"SELECT formation, slots_json, bench_json FROM hist.{tbl} WHERE team_id=? AND year=?",
                         (team_id, year)).fetchone()
        if not r:
            return None
        formation = r[0] or "4-4-2"
        slots = _lup.loads(r[1], team_id, year, "slots_json", half != 2)
        bench = _lup.loads(r[2], team_id, year, "bench_json", half != 2)
        info = player_info(conn, [s.get("id") for s in slots] + [b.get("id") for b in bench], year)
        lineup = []
        for s in slots:
            p = info.get(s.get("id"))
            lineup.append(dict(p, slot=s.get("slot")) if p else None)
        bench_p = sorted((dict(info[b["id"]]) for b in bench if b.get("id") in info),
                         key=lambda p: -p["ovr"])
        t = conn.execute("SELECT t.name, c.flag, c.name FROM teams t LEFT JOIN countries c ON c.id=t.country_id "
                         "WHERE t.id=?", (team_id,)).fetchone()
        name = (t[0] if t else "") or f"팀{team_id}"
        return _finish({
            "key": f"club:{team_id}:{year}:{half}", "kind": "club", "team_id": team_id, "year": year,
            "half": half, "name": name, "flag": (t[1] if t else "") or "", "country": (t[2] if t else "") or "",
            "label": f"{year} {name}" + (" (상반기)" if half == 1 else ""),
            "formation": formation, "lineup": lineup, "bench": bench_p,
            "style": _style_for(conn, _club_manager_id(conn, team_id, year))})
    finally:
        if own:
            conn.close()


# ─────────────────────────── 국가대표 ───────────────────────────

# 대회 종류 표시(intl_tournaments.kind)
NAT_KIND_LABEL = {"world": "월드컵", "continent": "대륙컵", "region": "지역컵", "nations": "네이션스",
                  "olympic": "올림픽", "wc_qual": "월드컵 예선", "cont_qual": "대륙컵 예선", "oly_qual": "올림픽 예선",
                  "power_eval": "평가전"}


def nat_tournaments(country, conn=None, finals_only=True):
    """그 나라 명단이 남아 있는 대회 — [{"tournament_id", "year", "name", "kind"}] 최근부터.
    finals_only: 예선·평가전 제외(본선만)."""
    own = conn is None
    conn = conn or _conn()
    try:
        rows = conn.execute(
            """SELECT t.id, t.year, t.name, t.kind FROM intl_tournaments t
               WHERE EXISTS (SELECT 1 FROM intl_squad s WHERE s.tournament_id=t.id AND s.country=?)
               ORDER BY t.year DESC, t.id DESC""", (country,)).fetchall()
        out = [{"tournament_id": r[0], "year": r[1], "name": r[2] or "", "kind": r[3] or ""} for r in rows]
        if finals_only:
            out = [d for d in out if d["kind"] not in ("wc_qual", "cont_qual", "oly_qual", "power_eval")]
        return out
    finally:
        if own:
            conn.close()


def nat_entry(tournament_id, country, conn=None):
    """그 대회 그 나라 명단(26인). 선발은 저장된 자리(intl_squad.slot)가 있으면 그대로, 없으면 클럽과 같은
    배치 함수(team_plan.club_fill_slots)로 그 해 OVR 기준 11명을 고른다."""
    own = conn is None
    conn = conn or _conn()
    try:
        t = conn.execute("SELECT year, name, kind FROM intl_tournaments WHERE id=?", (tournament_id,)).fetchone()
        if not t:
            return None
        year = t[0]
        rows = conn.execute("SELECT player_id, position, starter, slot FROM intl_squad "
                            "WHERE tournament_id=? AND country=?", (tournament_id, country)).fetchall()
        if not rows:
            return None
        f = conn.execute("SELECT formation, manager_id FROM intl_formations WHERE tournament_id=? AND country=?",
                         (tournament_id, country)).fetchone()
        formation = (f[0] if f and f[0] in FORMATION_SLOTS else None) or "4-3-3"
        info = player_info(conn, [r[0] for r in rows], year)
        squad = []
        for pid, pos, _starter, _slot in rows:
            p = info.get(pid)
            if p is None:
                continue
            p = dict(p)
            if pos:
                p["position"] = pos   # 소집 당시 포지션
            squad.append(p)
        slots = FORMATION_SLOTS[formation]
        lineup = pick_lineup(squad, slots)
        used = {id(p) for p in lineup if p}
        bench = sorted((p for p in squad if id(p) not in used), key=lambda p: -p["ovr"])
        c = conn.execute("SELECT flag FROM countries WHERE name=?", (country,)).fetchone()
        kind = NAT_KIND_LABEL.get(t[2] or "") or ("평가전" if (t[2] or "").startswith("power_eval") else (t[2] or ""))
        return _finish({
            "key": f"nat:{tournament_id}:{country}", "kind": "nat", "country": country, "year": year,
            "tournament_id": tournament_id, "tournament": t[1] or "", "name": country, "flag": (c[0] if c else "") or "",
            "label": f"{year} {country}" + (f" ({kind})" if kind and kind != "월드컵" else ""),
            "formation": formation, "lineup": lineup, "bench": bench,
            "style": _style_for(conn, f[1] if f else None)})
    finally:
        if own:
            conn.close()


def pick_lineup(squad, slots):
    """선수 목록 → 슬롯 순서 선발 11명(빈 자리 None). 게임의 클럽 배치 함수를 그대로 쓴다."""
    from squad.team_plan import club_fill_slots
    cands = [{"id": i, "position": p["position"], "ovr": p["ovr"], "foot": p.get("foot") or "", "sub_role": "",
              "_p": p} for i, p in enumerate(squad)]
    placed = club_fill_slots(cands, list(slots))
    # 배치 결과는 후보 dict(사본일 수도 있음) — 원본 선수 dict(_p)로 되돌려 돌려준다(호출부가 id()로 구분)
    res = [c["_p"] if c is not None else None for c in placed]
    for i, p in enumerate(res):
        if p is not None:
            p["slot"] = slots[i]
    return res


# ─────────────────────────── 검색(팀 추가 화면) ───────────────────────────

def search(text, year, conn=None):
    """팀 추가 화면 — 이름을 정확히 입력하고 연도를 넣으면 그 해 고를 수 있는 선수단을 돌려준다(전 세계 팀 1만여 개를
    미리 펼쳐 보여주지 않아 가볍다 — 신민용 확정 방식).
    반환: {"items": [후보 dict], "hints": [안내 문구], "suggest": [비슷한 이름]}
      후보 dict: {"kind": "club"/"nat", "entry": club_entry/nat_entry 결과, "text": 표시 문구,
                 "tag": 구분(시즌 전체·상반기·현재 시즌 / 대회명), "country": 국가, "flag": 국기}
    이름이 정확히 맞는 팀·국가가 없으면 이름에 그 글자가 들어간 팀·국가를 몇 개 suggest로 돌려준다."""
    text = (text or "").strip()
    own = conn is None
    conn = conn or _conn()
    try:
        out = {"items": [], "hints": [], "suggest": []}
        if not text:
            return out
        cur_year = _current_year(conn)
        teams = conn.execute("SELECT t.id, t.name, c.name FROM teams t LEFT JOIN countries c ON c.id=t.country_id "
                             "WHERE t.name=? ORDER BY t.id", (text,)).fetchall()
        nat = conn.execute("SELECT name FROM countries WHERE name=?", (text,)).fetchone()
        for tid, tname, tcountry in teams:
            seasons = club_seasons(tid, conn)
            years = [s["year"] for s in seasons]
            where = f"{tname}({tcountry})" if tcountry else tname
            if not years:
                out["hints"].append(f"{where}: 저장된 시즌 기록이 없습니다")
                continue
            if year is None:
                out["hints"].append(f"{where}: 있는 연도 {min(years)}~{max(years)}")
                continue
            s = next((x for x in seasons if x["year"] == year), None)
            if s is None:
                out["hints"].append(f"{where}: {year}년 기록이 없습니다 — 있는 연도 {min(years)}~{max(years)}")
                continue
            for half in (2, 1):
                if half not in s["halves"]:
                    continue
                e = club_entry(tid, year, half, conn)
                if not e:
                    continue
                tag = "시즌 전체(하반기)" if half == 2 else "상반기"
                if year == cur_year:
                    tag = "현재 시즌(시즌 시작 명단)" if half == 2 else tag
                out["items"].append({"kind": "club", "entry": e, "tag": tag, "country": tcountry or "",
                                     "flag": e.get("flag") or "", "text":
                                     f"{e['label']}  ·  {tcountry or ''}  ·  {tag}  ·  {e['formation']}  ·  "
                                     f"선발 OVR {e['ovr11']}" + (f"  ·  복원 {e['approx']}명" if e["approx"] else "")})
        if nat:
            # [2026-12-12 신민용 요청: "예선 탈락한 나라·친선전(평가전) 국가대표도 나와야"] 본선만이 아니라 그 나라
            # 명단이 남아 있는 대회 전부(월드컵·대륙컵 예선, 평가전 포함). 본선을 먼저 보여 준다.
            ts = nat_tournaments(nat[0], conn, finals_only=False)
            _qual = ("wc_qual", "cont_qual", "oly_qual")
            ts.sort(key=lambda t: (-t["year"], 2 if t["kind"].startswith("power_eval") else (1 if t["kind"] in _qual else 0),
                                   -t["tournament_id"]))
            years = sorted({t["year"] for t in ts})
            if not years:
                out["hints"].append(f"{nat[0]} 국가대표: 저장된 대회 명단이 없습니다")
            elif year is None:
                out["hints"].append(f"{nat[0]} 국가대표: 있는 연도 {min(years)}~{max(years)}")
            else:
                hit = [t for t in ts if t["year"] == year]
                if not hit:
                    out["hints"].append(f"{nat[0]} 국가대표: {year}년 대회 명단이 없습니다 — 있는 연도 "
                                        + ", ".join(map(str, years[-12:])))
                for t in hit:
                    e = nat_entry(t["tournament_id"], nat[0], conn)
                    if e:
                        out["items"].append({"kind": "nat", "entry": e, "tag": t["name"], "country": nat[0],
                                             "flag": e.get("flag") or "", "text":
                                             f"{year} {nat[0]}  ·  {t['name']}  ·  {e['formation']}  ·  "
                                             f"선발 OVR {e['ovr11']}" + (f"  ·  복원 {e['approx']}명" if e["approx"] else "")})
        if not teams and not nat:
            like = f"%{text}%"
            names = [r[0] for r in conn.execute("SELECT name FROM countries WHERE name LIKE ? ORDER BY name LIMIT 4",
                                                (like,))]
            # [2026-12-18] 가상 유스팀(리그 없음 — "○○ 유스")은 비슷한 이름에서 뺀다. 늘 1군과 같이 떠서 후보가 하나로
            # 좁혀지지 않았다(하나면 화면이 자동 완성). 정확한 이름을 넣으면 예전처럼 찾는다.
            names += [r[0] for r in conn.execute(
                "SELECT DISTINCT name FROM teams WHERE name LIKE ? AND league_id IS NOT NULL "
                "ORDER BY length(name), name LIMIT 10", (like,))]
            out["suggest"] = names
            out["hints"].append(f"'{text}' 이름이 정확히 같은 팀·국가가 없습니다" + (" — 비슷한 이름:" if names else ""))
        return out
    finally:
        if own:
            conn.close()

# ─────────────────────────── 전체 추가(리그·대회 단위) ───────────────────────────
# [2026-12-12 신설, 신민용 요청: "'2001 프리미어리그'·'2006 월드컵'처럼 리그나 대회를 넣으면 그때 있던 라인업이
# 자동으로 들어가게"] 리그 = 그 해 그 리그 소속 팀 전부(시즌 끝 순위 기록, 진행 중인 올해는 지금 소속),
# 국가대표 대회 = 그 대회 본선 명단이 있는 나라 전부, 클럽 대항전(챔스·유로파·컨퍼런스·클럽월드컵) = 그 해 참가팀 전부.

_CLUB_COMPS = (("cl", "cl_tournaments", "cl_entries"), ("el", "el_tournaments", "el_entries"),
               ("ecl", "ecl_tournaments", "ecl_entries"), ("cwc", "cwc_tournaments", "cwc_entries"))
_QUAL_KINDS = ("wc_qual", "cont_qual", "oly_qual", "power_eval")


def _bulk_targets(conn, text, year):
    """이름이 맞는 리그·대회 후보 — [{"kind": "league"/"intl"/"club_comp", "id", "name", "where", ...}].
    정확히 같은 이름이 있으면 그것만, 없으면 이름에 글자가 들어간 것."""
    exact, part = [], []
    like = f"%{text}%"
    for lid, nm, cn in conn.execute(
            "SELECT l.id, l.name, c.name FROM leagues l LEFT JOIN countries c ON c.id=l.country_id "
            "WHERE l.name LIKE ? ORDER BY l.tier, l.id", (like,)):
        d = {"kind": "league", "id": lid, "name": nm, "where": cn or ""}
        (exact if nm == text else part).append(d)
    want_qual = any(k in text for k in ("예선", "평가전"))
    for tid, nm, kind in conn.execute("SELECT id, name, kind FROM intl_tournaments WHERE year=? AND name LIKE ? "
                                      "ORDER BY id", (year, like)):
        if kind in _QUAL_KINDS and not want_qual:
            continue
        d = {"kind": "intl", "id": tid, "name": nm or "", "where": NAT_KIND_LABEL.get(kind or "", kind or "")}
        (exact if nm == text else part).append(d)
    for key, ttbl, etbl in _CLUB_COMPS:
        try:
            rows = conn.execute(f"SELECT id, name FROM {ttbl} WHERE year=? AND name LIKE ? ORDER BY id",
                                (year, like)).fetchall()
        except Exception:
            continue
        for tid, nm in rows:
            d = {"kind": "club_comp", "id": tid, "name": nm or "", "where": "", "etbl": etbl}
            (exact if nm == text else part).append(d)
    return exact or part


def bulk_search(text, year, conn=None):
    """반환: {"items": [search()와 같은 후보 dict], "hints": [안내], "suggest": [비슷한 이름], "title": 제목}."""
    text = (text or "").strip()
    own = conn is None
    conn = conn or _conn()
    try:
        out = {"items": [], "hints": [], "suggest": [], "title": ""}
        if not text:
            return out
        if year is None:
            out["hints"].append("연도를 넣어 주세요 (예: 2005 / 프리미어리그)")
            return out
        tg = _bulk_targets(conn, text, year)
        names = list(dict.fromkeys(t["name"] for t in tg))
        if not tg:
            out["hints"].append(f"{year}년 '{text}' 리그·대회를 찾지 못했습니다")
            return out
        if len(names) > 1:
            out["suggest"] = names[:12]
            out["hints"].append(f"'{text}' 이름이 들어간 리그·대회가 여러 개입니다 — 하나를 골라 주세요:")
            return out
        t = tg[0]
        if len(tg) > 1:
            out["hints"].append(f"같은 이름 {len(tg)}개 — 첫 번째({t['where'] or t['name']})로 넣습니다")
        cur_year = _current_year(conn)
        if t["kind"] == "league":
            tids = [r[0] for r in conn.execute(
                "SELECT DISTINCT team_id FROM hist.league_season_standings WHERE league_id=? AND year=?",
                (t["id"], year))]
            if not tids:
                tids = [r[0] for r in conn.execute(
                    "SELECT DISTINCT team_id FROM hist.league_season_standings_half WHERE league_id=? AND year=?",
                    (t["id"], year))] if _has_table(conn, "hist", "league_season_standings_half") else []
            if not tids and year == cur_year:
                tids = [r[0] for r in conn.execute("SELECT id FROM teams WHERE league_id=? ORDER BY id", (t["id"],))]
            miss = 0
            for tid in tids:
                e = club_entry(tid, year, 2, conn) or club_entry(tid, year, 1, conn)
                if not e:
                    miss += 1
                    continue
                out["items"].append(_club_item(e, cur_year))
            out["title"] = f"{year} {t['name']}" + (f"({t['where']})" if t["where"] else "")
            if miss:
                out["hints"].append(f"{miss}팀은 그 해 선수단 기록이 없어 뺐습니다")
        elif t["kind"] == "intl":
            for (country,) in conn.execute("SELECT DISTINCT country FROM intl_squad WHERE tournament_id=? "
                                           "ORDER BY country", (t["id"],)).fetchall():
                e = nat_entry(t["id"], country, conn)
                if e:
                    out["items"].append({"kind": "nat", "entry": e, "tag": t["name"], "country": country,
                                         "flag": e.get("flag") or "", "text": e["label"]})
            out["title"] = f"{year} {t['name']}"
        else:
            tids = list(dict.fromkeys(r[0] for r in conn.execute(
                f"SELECT team_id FROM {t['etbl']} WHERE tournament_id=? AND team_id IS NOT NULL ORDER BY rowid",
                (t["id"],))))
            miss = 0
            for tid in tids:
                e = club_entry(tid, year, 2, conn) or club_entry(tid, year, 1, conn)
                if not e:
                    miss += 1
                    continue
                out["items"].append(_club_item(e, cur_year))
            out["title"] = f"{year} {t['name']}"
            if miss:
                out["hints"].append(f"{miss}팀은 그 해 선수단 기록이 없어 뺐습니다")
        if not out["items"]:
            out["hints"].append(f"{out['title']}: 넣을 수 있는 선수단 기록이 없습니다")
        return out
    finally:
        if own:
            conn.close()


# ─────────────────────────── 베스트 11 팀 ───────────────────────────
# [2026-12-18 신설, 신민용 요청: "단일·전체 사이에 '베스트' — K리그 2011을 넣으면 2011 K리그 베스트 11이 스쿼드인 팀.
# 감독·수석코치는 그 해 그 리그 우승팀(월드컵 등 국제대회·챔스는 그 대회 우승팀), 교체 선수는 없음"]
# 명단·포메이션·자리 = 세계 기록실 역대 개인상의 그 대회 "베스트11"(hist.season_individual_awards) 그대로, 능력치 =
# 그 해 능력치. 참가팀 entry는 kind "best", 우승팀은 entry["champion"](match.entry_staff_info가 감독·수석을 여기서 찾음).

_CLUB_COMP_LABEL = {"cl_entries": "챔피언스리그", "el_entries": "유로파리그", "ecl_entries": "컨퍼런스리그"}


def _best_rows(conn, t, year):
    """그 리그·대회의 그 해 베스트11 행 [(선수 id, 포지션, 포메이션, 자리)] — 순위 순. 없으면 []."""
    if t["kind"] == "league":
        r = conn.execute("SELECT c.name, l.tier FROM leagues l JOIN countries c ON c.id=l.country_id WHERE l.id=?",
                         (t["id"],)).fetchone()
        if not r:
            return []
        where, args = "category='league' AND league_country=? AND league_tier=?", (r[0], r[1])
    elif t["kind"] == "intl":
        where, args = "category='intl' AND competition=?", (t["name"],)
    elif t["etbl"] == "cwc_entries":
        where, args = "category='club' AND competition='클럽월드컵'", ()
    else:
        ttbl = t["etbl"].replace("_entries", "_tournaments")
        r = conn.execute(f"SELECT continent FROM {ttbl} WHERE id=?", (t["id"],)).fetchone()
        lab = _CLUB_COMP_LABEL[t["etbl"]]
        where, args = "category='club' AND competition=?", (f"{r[0]} {lab}" if r and r[0] else lab,)
    try:
        return conn.execute("SELECT player_id, position, xi_formation, xi_slot, team_id FROM hist.season_individual_awards "
                            f"WHERE year=? AND award_kind='베스트11' AND {where} ORDER BY rank, id",
                            (year, *args)).fetchall()
    except Exception:
        return []


def _best_champion(conn, t, year):
    """그 리그·대회 우승팀 — entry_staff_info가 읽는 모양(+ "label" 표시 이름) 또는 None(기록 없음)."""
    if t["kind"] == "intl":
        r = conn.execute("SELECT winner FROM intl_tournaments WHERE id=?", (t["id"],)).fetchone()
        return ({"kind": "nat", "tournament_id": t["id"], "country": r[0], "label": r[0]} if r and r[0] else None)
    if t["kind"] == "league":
        r = conn.execute("SELECT season FROM hist.league_season_standings WHERE league_id=? AND year=? LIMIT 1",
                         (t["id"], year)).fetchone()
        if not r:
            return None
        from game_engine import get_league_standings     # 세계 기록실 역대 우승팀과 같은 순위 규칙
        st = get_league_standings(t["id"], season=r[0], conn=conn)
        tid = st[0]["id"] if st else None
    else:
        r = conn.execute(f"SELECT winner_team_id FROM {t['etbl'].replace('_entries', '_tournaments')} WHERE id=?",
                         (t["id"],)).fetchone()
        tid = r[0] if r else None
    if not tid:
        return None
    r = conn.execute("SELECT name FROM teams WHERE id=?", (tid,)).fetchone()
    return {"kind": "club", "team_id": tid, "year": year, "label": (r[0] if r else "") or f"팀{tid}"}


def best_entry(conn, t, year, rows=None):
    """베스트 11 참가팀 entry(_bulk_targets 원소 t) 또는 None(11명이 다 안 나오는 기록)."""
    rows = _best_rows(conn, t, year) if rows is None else rows
    info = player_info(conn, [r[0] for r in rows], year)
    squad, seats = [], []
    tnames = {}
    for r in rows:                       # [2026-12-18] 수상 당시 소속팀(명단 "당시 팀" 칸·경기 기록 복사)
        if len(r) > 4 and r[4] and r[4] not in tnames:
            t_ = conn.execute("SELECT name FROM teams WHERE id=?", (r[4],)).fetchone()
            tnames[r[4]] = (t_[0] if t_ else "") or ""
    for r in rows:
        pid, pos, slot = r[0], r[1], r[3]
        p = info.get(pid)
        if p is None:
            continue
        p = dict(p)
        if pos:
            p["position"] = pos          # 그 시즌(그 대회) 포지션
        if len(r) > 4 and tnames.get(r[4]):
            p["club_then"] = tnames[r[4]]
        squad.append(p)
        seats.append(slot)
    if len(squad) != 11:
        return None
    forms = {r[2] for r in rows}
    formation = next(iter(forms)) if len(forms) == 1 else None
    lineup = None
    if formation in FORMATION_SLOTS and all(seats):
        slots = list(FORMATION_SLOTS[formation])
        lineup = [None] * len(slots)
        for p, s in zip(squad, seats):
            i = next((k for k, x in enumerate(slots) if x == s and lineup[k] is None), None)
            if i is None:
                lineup = None
                break
            lineup[i] = dict(p, slot=s)
    if lineup is None:                   # 포메이션·자리를 저장하기 전의 기록 — 4-3-3에 배치(기록실 화면과 같은 기본)
        formation = "4-3-3"
        lineup = pick_lineup(squad, FORMATION_SLOTS[formation])
        if any(p is None for p in lineup):
            return None
    champ = _best_champion(conn, t, year)
    mid = None
    if champ is not None:
        from mode.match import entry_staff_info
        mid = (entry_staff_info(champ)["manager"] or {}).get("id")
    flag = ""
    if t["kind"] == "league":
        r = conn.execute("SELECT c.flag FROM leagues l JOIN countries c ON c.id=l.country_id WHERE l.id=?",
                         (t["id"],)).fetchone()
        flag = (r[0] if r else "") or ""
    name = f"{t['name']} 베스트 11"
    return _finish({"key": f"best:{t.get('etbl') or t['kind']}:{t['id']}:{year}", "kind": "best", "year": year,
                    "name": name, "flag": flag, "country": t["where"] if t["kind"] == "league" else "",
                    "label": f"{year} {name}", "formation": formation, "lineup": lineup, "bench": [],
                    "champion": champ, "style": _style_for(conn, mid)})


def best_search(text, year, conn=None):
    """[2026-12-18 신설] "베스트" 줄 — 리그·대회 이름 + 연도 → 그 해 베스트 11 팀.
    반환: {"items": [search()와 같은 후보 dict], "hints": [안내], "suggest": [비슷한 이름], "name": 맞춘 이름}."""
    text = (text or "").strip()
    own = conn is None
    conn = conn or _conn()
    try:
        out = {"items": [], "hints": [], "suggest": [], "name": ""}
        if not text:
            return out
        if year is None:
            out["hints"].append("연도를 넣어 주세요 (예: 2011 / K리그1)")
            return out
        found = _bulk_targets(conn, text, year)
        if not found:
            out["hints"].append(f"{year}년 '{text}' 리그·대회를 찾지 못했습니다")
            return out
        tg = [(t, r) for t in found for r in [_best_rows(conn, t, year)] if r]
        if not tg:
            out["hints"].append(f"{year}년 {found[0]['name']} 베스트 11 기록이 없습니다"
                                + (" — 시즌이 끝나야 정해집니다" if year == _current_year(conn) else ""))
            return out
        names = list(dict.fromkeys(t["name"] for t, _r in tg))
        if len(names) > 1:
            out["suggest"] = names[:12]
            out["hints"].append(f"'{text}' 이름이 들어간 리그·대회가 여러 개입니다 — 하나를 골라 주세요:")
            return out
        out["name"] = names[0]
        for t, rows in tg[:20]:
            e = best_entry(conn, t, year, rows)
            if e is None:
                out["hints"].append(f"{year} {t['name']}: 베스트 11 기록이 11명이 아니라 팀을 만들 수 없습니다")
                continue
            champ = (e["champion"] or {}).get("label")
            tag = f"감독: 우승팀 {champ}" if champ else "우승팀 감독 기록 없음"
            out["items"].append({"kind": "best", "entry": e, "tag": tag, "country": t["where"] or "",
                                 "flag": e["flag"], "text": e["label"]})
        return out
    finally:
        if own:
            conn.close()


def _has_table(conn, schema, name):
    try:
        return conn.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name=?",
                            (name,)).fetchone() is not None
    except Exception:
        return False


def _club_item(e, cur_year):
    tag = "시즌 전체(하반기)" if e["half"] == 2 else "상반기"
    if e["year"] == cur_year and e["half"] == 2:
        tag = "현재 시즌(시즌 시작 명단)"
    return {"kind": "club", "entry": e, "tag": tag, "country": e.get("country") or "",
            "flag": e.get("flag") or "", "text": e["label"]}


def refresh_people(entries, conn=None):
    """[2026-12-12, 2026-12-18 국적·감독 추가 — 신민용 리포트: "기록실에서 국적을 바꿔도 게임 모드는 그대로라 빼고 다시
    넣어야 한다"] 저장해 둔 참가팀(entries)·나만의 팀의 선수 이름·국적과 나만의 팀 감독 이름을 지금 값으로 맞춘다 — 창을
    닫아 둔 사이 바꾼 것도 다시 열면 반영된다. 국적은 팀을 새로 넣을 때(player_info)와 같은 칸을 읽는다.
    능력치·OVR·나이·포지션은 "그 해 기록"이라 건드리지 않는다(진행 중인 대회의 결과도 그대로). 바뀐 칸 수를 돌려준다."""
    people = [p for e in entries for p in list(e.get("lineup") or []) + list(e.get("bench") or [])
              if p and isinstance(p.get("src_id"), int) and p["src_id"] >= 0]
    mgrs = [m for m in (e.get("manager") for e in entries) if isinstance(m, dict) and m.get("kind") == "real" and m.get("id")]
    ids = sorted({p["src_id"] for p in people})
    if not ids and not mgrs:
        return 0
    own = conn is None
    conn = conn or _conn()
    custom, nat, minfo = None, {}, {}
    try:
        from database import get_ai_player_custom_names, get_manager_name_info
        if ids:
            try:
                custom = get_ai_player_custom_names(ids, conn) or {}
            except Exception as e:
                print(f"[게임 모드] 이름 조회 실패(저장된 이름 유지): {e}", flush=True)
            for tbl in ("ai_players_retired", "ai_players"):      # 양쪽에 있으면 현역 값(player_info와 같은 순서)
                for ch in _chunks(ids):
                    nat.update((r[0], r[1] or "") for r in conn.execute(
                        f"SELECT id, nationality FROM {tbl} WHERE id IN ({','.join('?' * len(ch))})", ch))
        if mgrs:
            minfo = get_manager_name_info(sorted({m["id"] for m in mgrs}), conn)
    finally:
        if own:
            conn.close()
    n = 0
    for p in people:
        pid = p["src_id"]
        if custom is not None:
            nm = custom.get(pid) or ai_player_code(pid)
            if p.get("name") != nm:
                p["name"] = nm
                n += 1
        if pid in nat and p.get("nationality") != nat[pid]:      # 기록이 없어진 선수는 저장된 값 유지
            p["nationality"] = nat[pid]
            n += 1
    for m in mgrs:
        d = minfo.get(m["id"])
        nm = (d["custom"] or d["fallback"]) if d else None
        if nm and m.get("name") != nm:
            m["name"] = nm
            n += 1
    return n


def then_clubs(entry, conn=None):
    """[2026-12-18 신민용 요청: "베스트 11 명단에 그 당시 팀"] 선수마다 연도가 같지 않은 팀(베스트 11·나만의 팀)의
    {실제 선수 id: 그 해 소속팀 이름}. 선수 dict의 club_then을 먼저 쓰고, 없으면(예전에 넣어 둔 팀) 그 해 시즌 기록으로
    찾는다. 그 밖의 팀은 None(칸을 안 보인다)."""
    if entry.get("kind") not in ("best", "custom"):
        return None
    ps = [p for p in list(entry.get("lineup") or []) + list(entry.get("bench") or [])
          if p and isinstance(p.get("src_id"), int)]
    out = {p["src_id"]: p["club_then"] for p in ps if p.get("club_then")}
    need = {}
    for p in ps:
        if p["src_id"] not in out and p["src_id"] >= 0:
            y = p.get("year") or entry.get("year")
            if y:
                need.setdefault(int(y), []).append(p["src_id"])
    if need:
        own = conn is None
        conn = conn or _conn()
        try:
            from mode.custom_team import _then
            for y, ids in need.items():
                out.update({k: v for k, v in _then(conn, ids, y)[1].items() if v})
        except Exception as e:
            print(f"[게임 모드] 당시 팀 조회 실패(빈 칸): {e}", flush=True)
        finally:
            if own:
                conn.close()
    return out


# ─────────────────────────── 명단 창 — 후보 당시 포지션 ───────────────────────────

def bench_positions_then(entry, conn=None):
    """[2026-12-13 신설, 신민용 요청: "명단에 주포보다 그 당시 포지션 — 후보는 자리가 안 뜨니"] 후보 선수별 그 해 당시
    포지션 {실제 선수 id: 포지션}. 표시 전용(경기 엔진이 쓰는 선수 dict의 position은 건드리지 않는다).
      · 등록 포지션(그 해): 클럽 = 그 해 팀 스냅샷의 후보 기록(hist.team_season_lineup[_half].bench_json — 스냅샷 시점
        포지션), 국가대표 = 소집 당시 포지션(nat_entry가 이미 넣어 둔 position).
      · 그다음 세계 기록실 팀 포메이션과 같은 규칙(world_browser._bench_ctx_positions — 팀이 요구한 자리, 예: LM·RM
        포메이션의 LW 후보 → LM, 그 해 부포 칸 배정)으로 바꾼다.
    선발은 자리(slot)가 곧 당시 포지션이라 여기서 다루지 않는다."""
    bench = [p for p in (entry.get("bench") or []) if p and isinstance(p.get("src_id"), int)]
    if not bench:
        return {}
    reg = {p["src_id"]: (p.get("position") or "") for p in bench}
    if entry.get("kind") == "custom":        # [2026-12-18] 나만의 팀 — 선수마다 연도가 달라 이미 그 해 포지션이 들어 있다
        return reg
    if entry.get("kind") == "club":
        own = conn is None
        conn = conn or _conn()
        try:
            tbl = "team_season_lineup" if entry.get("half", 2) == 2 else "team_season_lineup_half"
            r = conn.execute(f"SELECT bench_json FROM hist.{tbl} WHERE team_id=? AND year=?",
                             (entry["team_id"], entry["year"])).fetchone()
            for b in _lup.loads(r[0] if r else None, entry["team_id"], entry["year"], "bench_json", tbl.endswith("_half")):
                if b.get("id") in reg and b.get("position"):
                    reg[b["id"]] = b["position"]
        except Exception:
            pass
        finally:
            if own:
                conn.close()
    out = dict(reg)
    try:
        import world_browser as wb
        starters = [{"id": p.get("src_id"), "slot": p.get("slot")} for p in (entry.get("lineup") or [])
                    if p and isinstance(p.get("src_id"), int)]
        ctx = wb._bench_ctx_positions(entry.get("year"), entry.get("formation"), starters,
                                      [{"id": i, "position": pos} for i, pos in reg.items()])
        out.update({k: v for k, v in (ctx or {}).items() if v})
    except Exception as e:
        print(f"[게임 모드] 후보 당시 포지션 계산 실패(등록 포지션으로): {e}", flush=True)
    return out