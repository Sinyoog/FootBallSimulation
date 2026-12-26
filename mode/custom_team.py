# -*- coding: utf-8 -*-
"""게임 모드 — 나만의 팀 만들기. [2026-12-18 신설, 신민용 확정]

연도가 서로 다른 선수("2011 AI10210")를 주전·후보로 모아 팀을 만들고 저장해 두었다가, 대회의 "+ 팀 추가 → 내 팀"으로
넣는다. 화면은 ui/game_team_maker.py, 저장 파일은 store.py(game_mode_teams.json).

팀 dict: {"id", "rev"(저장할 때마다 +1), "name", "formation", "lineup": [포메이션 슬롯 순서 선수 또는 None],
          "bench": [선수], "manager": {"kind": "real", "id", "year", "name"} / {"kind": "virtual", "name"} / None,
          "style": {"style_attack", "style_buildup", "style_press", "manager_type"}}
선수 dict는 roster.player_info와 같고 "year"(고른 해)·"club_then"(그 해 소속팀 이름, 표시용)만 더 있다. 능력치까지 통째로
들어 있어 저장한 뒤 게임을 더 진행해도 바뀌지 않는다(이름·국적만 지금 값으로 다시 맞춘다 — roster.refresh_people).

규칙
  · 대회에는 to_entry()가 만든 사본이 들어간다 — 만든 팀을 고쳐도 이미 넣은 대회(진행 중 포함)는 그대로다.
  · 같은 사람은 연도가 달라도 한 팀에 한 번만(경기 상세가 실제 선수 id로 기록을 묶는다). 다른 팀끼리는 된다.
  · 포지션은 그 해 포지션(hist.ai_player_position_history), 선발 OVR은 자리 적합도를 반영한 값(경기 전력과 같은 함수).
  · 후보가 한 명도 없으면 베스트 11 팀처럼 경고 누적·출전정지가 없다(competition.Team.no_ban).
[2026-12-25] 그 해 팀 그대로 붙이기 — paste_options(연도, 팀)로 후보(하반기·상반기 명단 / 그 해 국가대표 대회)를 찾고 from_entry로
그 해 포메이션·주전 자리·후보·감독·전술을 통째로 담은 새 팀을 만든다.
게임 DB는 읽기만 한다.
"""
import copy
import re

from constants import FORMATION_SLOTS
from mode import roster as R
from records import lineup_pack as _lup   # [2026-12-25] 팀 라인업 기록(압축본·원문 모두) 읽기

MAX_BENCH = 15
MAX_NAME = 30             # 팀 이름 길이(화면 입력칸과 같은 값)
STYLE_KEYS = ("style_attack", "style_buildup", "style_press", "manager_type")
DEFAULT_STYLE = {"style_attack": "BALANCED", "style_buildup": "MIXED", "style_press": "MID_BLOCK",
                 "manager_type": "뚝심형"}


# ─────────────────────────── 선수 찾기 ───────────────────────────

def split_query(text, year=None):
    """"2011 AI10210" → ("AI10210", 2011). 연도 칸에 값이 있으면 그쪽이 우선."""
    text = " ".join((text or "").split())
    m = re.match(r"^((?:19|20|21|22)\d\d)\s+(.+)$", text)
    if m:
        return m.group(2), (year if year is not None else int(m.group(1)))
    return text, year


def _player_ids(conn, text):
    """이름(지은 이름 또는 AI 코드) → 선수 id 목록. 정확히 같은 이름이 있으면 그 사람들만, 없으면 글자가 들어간 사람들."""
    ids = []
    r = conn.execute("SELECT name FROM my_player WHERE id=1").fetchone()
    if r and r[0] and r[0] == text:
        ids.append(R.MY_ID)
    ids += [x[0] for x in conn.execute("SELECT player_id FROM ai_player_custom_names WHERE custom_name=? "
                                       "ORDER BY player_id LIMIT 60", (text,))]
    if text.upper().startswith("AI"):
        from world_browser import _decode_ai_code
        pid = _decode_ai_code(text)
        if pid is not None:
            ids.append(pid)
    if not ids:
        like = _like(text)
        ids = [x[0] for x in conn.execute("SELECT player_id FROM ai_player_custom_names WHERE custom_name LIKE ? "
                                          "ESCAPE '\\' ORDER BY length(custom_name), custom_name LIMIT 60", (like,))]
        if r and r[0] and text in r[0]:
            ids.insert(0, R.MY_ID)
    return list(dict.fromkeys(ids))


def _years(conn, pid):
    if pid == R.MY_ID:
        try:
            ys = {x[0] for x in conn.execute("SELECT year FROM hist.team_season_player_stats WHERE player_id=?", (pid,))}
        except Exception:
            ys = set()
        cur = R._current_year(conn)
        return sorted(ys | ({cur} if cur else set()))
    return [x[0] for x in conn.execute("SELECT year FROM hist.ai_player_ovr_history WHERE player_id=? ORDER BY year",
                                       (pid,))]


def _then(conn, ids, year):
    """({id: 그 해 포지션}, {id: 그 해 소속팀 이름})"""
    pos, team = {}, {}
    real = [i for i in ids if i >= 0]
    cur = R._current_year(conn)
    for ch in R._chunks(real):
        ph = ",".join("?" * len(ch))
        for i, p in conn.execute(f"SELECT player_id, position FROM hist.ai_player_position_history WHERE year=? "
                                 f"AND player_id IN ({ph})", (year, *ch)):
            if p:
                pos[i] = p
        for i, nm in conn.execute(f"SELECT s.player_id, t.name FROM hist.ai_player_season_stats s JOIN teams t "
                                  f"ON t.id=s.team_id WHERE s.year=? AND s.player_id IN ({ph})", (year, *ch)):
            team[i] = nm
        if year == cur:
            for i, nm in conn.execute(f"SELECT p.id, t.name FROM ai_players p JOIN teams t ON t.id=p.team_id "
                                      f"WHERE p.id IN ({ph})", ch):
                team[i] = nm
    return pos, team


def get_players(ids, year, conn=None):
    """그 해 선수 dict 목록(그 해 기록이 없는 사람은 빠진다)."""
    own = conn is None
    conn = conn or R._conn()
    try:
        info = R.player_info(conn, ids, year)
        pos, team = _then(conn, list(info), year)
        out = []
        for i in ids:
            p = info.get(i)
            if p is None:
                continue
            p = dict(p, year=year, club_then=team.get(i, ""))
            if pos.get(i):
                p["position"] = pos[i]
            out.append(p)
        return out
    finally:
        if own:
            conn.close()


# [2026-12-18 추가, 신민용 요청: "이름만 말고 그 당시 팀·포지션으로도"] 연도 + 당시 팀/국가대표, 포지션, 국적으로도 찾는다.
POSITIONS = ("GK", "CB", "LB", "RB", "LWB", "RWB", "CDM", "CM", "CAM", "LM", "RM", "LW", "RW", "CF", "ST")
MAX_FOUND = 100


def _like(text):
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def find_group(conn, text):
    """당시 팀 칸 → ({"teams": [(id, 이름, 국가)], "country": 국가명 또는 ""}, 비슷한 이름 목록). 정확히 같은 이름이 없고
    비슷한 이름이 하나뿐이면 그 이름으로 맞춘다."""
    for _ in range(2):
        teams = conn.execute("SELECT t.id, t.name, c.name FROM teams t LEFT JOIN countries c ON c.id=t.country_id "
                             "WHERE t.name=? ORDER BY t.id", (text,)).fetchall()
        nat = conn.execute("SELECT name FROM countries WHERE name=?", (text,)).fetchone()
        if teams or nat:
            return {"teams": [tuple(t) for t in teams], "country": nat[0] if nat else "", "name": text}, []
        names = [r[0] for r in conn.execute("SELECT name FROM countries WHERE name LIKE ? ESCAPE '\\' ORDER BY name LIMIT 4",
                                            (_like(text),))]
        names += [r[0] for r in conn.execute(
            "SELECT DISTINCT name FROM teams WHERE name LIKE ? ESCAPE '\\' AND league_id IS NOT NULL "
            "ORDER BY length(name), name LIMIT 8", (_like(text),))]
        names = list(dict.fromkeys(names))
        if len(names) != 1:
            return None, names
        text = names[0]
    return None, []


def _group_years(conn, g):
    ys = set()
    for tid, _n, _c in g["teams"]:
        ys |= {r[0] for r in conn.execute("SELECT year FROM hist.team_season_lineup WHERE team_id=?", (tid,))}
    if g["country"]:
        ys |= {r[0] for r in conn.execute("SELECT DISTINCT t.year FROM intl_tournaments t WHERE EXISTS (SELECT 1 FROM "
                                          "intl_squad s WHERE s.tournament_id=t.id AND s.country=?)", (g["country"],))}
    return sorted(ys)


def _group_ids(conn, g, year):
    """그 해 그 팀 선수단(상반기·하반기 명단 모두) / 그 해 대회에 나간 그 나라 명단의 선수 id."""
    ids = []
    for tid, _n, _c in g["teams"]:
        for tbl in ("team_season_lineup", "team_season_lineup_half"):
            r = conn.execute(f"SELECT slots_json, bench_json FROM hist.{tbl} WHERE team_id=? AND year=?", (tid, year)).fetchone()
            for col, js in zip(("slots_json", "bench_json"), r or ()):
                ids += [x.get("id") for x in _lup.loads(js, tid, year, col, tbl.endswith("_half"))]
    if g["country"]:
        ids += [r[0] for r in conn.execute("SELECT s.player_id FROM intl_squad s JOIN intl_tournaments t ON t.id=s.tournament_id "
                                           "WHERE t.year=? AND s.country=?", (year, g["country"]))]
    return [i for i in dict.fromkeys(ids) if isinstance(i, int) and (i >= 0 or i == R.MY_ID)]


def _world_ids(conn, year, pos, nat):
    """그 해 전 세계 선수 중 포지션·국적이 맞는 사람 — OVR 높은 순 MAX_FOUND명."""
    joins = cond = ""
    args = []
    if nat:
        joins += " LEFT JOIN ai_players a ON a.id=s.player_id LEFT JOIN ai_players_retired r ON r.id=s.player_id"
        cond += " AND COALESCE(a.nationality, r.nationality)=?"
    if pos:
        joins += (" CROSS JOIN hist.ai_player_position_history p ON p.player_id=s.player_id AND p.year=s.year")
        cond += " AND p.position=?"
    args = [x for x in (nat, pos) if x]
    try:
        # 능력치 문자열(st)의 첫 글자가 OVR이라 그대로 정렬하면 OVR 순이다(roster.decode_stats)
        ids = [r[0] for r in conn.execute(f"SELECT s.player_id FROM hist.team_season_player_stats s{joins} WHERE s.year=?{cond} "
                                          f"ORDER BY s.st DESC, s.player_id LIMIT {MAX_FOUND}", (year, *args))]
    except Exception:
        ids = []
    if ids or conn.execute("SELECT 1 FROM hist.team_season_lineup WHERE year=? LIMIT 1", (year,)).fetchone() is None:
        return ids
    # 능력치 저장 기능 이전 연도 — 그 해 팀 명단에서 모은다
    allids = set()
    for t, a, b in conn.execute("SELECT team_id, slots_json, bench_json FROM hist.team_season_lineup WHERE year=?", (year,)):
        allids.update(x.get("id") for x in _lup.loads(a, t, year, "slots_json") + _lup.loads(b, t, year, "bench_json"))
    got = []
    for ch in R._chunks(i for i in allids if isinstance(i, int) and i >= 0):
        ph = ",".join("?" * len(ch))
        got += conn.execute(f"SELECT s.player_id, s.ovr FROM hist.ai_player_ovr_history s{joins} "
                            f"WHERE s.year=?{cond} AND s.player_id IN ({ph})", (year, *args, *ch)).fetchall()
    got.sort(key=lambda r: (-(r[1] or 0), r[0]))
    return [r[0] for r in got[:MAX_FOUND]]


def _span(ys):
    return f"{ys[0]}~{ys[-1]}" if ys[0] != ys[-1] else f"{ys[0]}"


def search_players(text, year, conn=None, team="", pos="", nat=""):
    """이름(text)·당시 팀 또는 국가대표(team)·포지션(pos)·국적(nat) 중 넣은 것을 모두 만족하는 그 해 선수.
    반환: {"items": [선수 dict, OVR 순], "hints": [안내], "suggest": [비슷한 팀 이름], "team": 맞춘 팀 이름}."""
    text, year = split_query(text, year)
    team, nat = " ".join((team or "").split()), " ".join((nat or "").split())
    out = {"items": [], "hints": [], "suggest": [], "name": text, "year": year, "team": team}
    if not (text or team or pos or nat):
        out["hints"].append("이름·당시 팀·포지션·국적 중 하나 이상을 넣어 주세요 (예: 2011 AI10210 / 2001 + 아스널 / 2001 + ST)")
        return out
    own = conn is None
    conn = conn or R._conn()
    try:
        if nat:
            c = [r[0] for r in conn.execute("SELECT name FROM countries WHERE name=?", (nat,))] or \
                [r[0] for r in conn.execute("SELECT name FROM countries WHERE name LIKE ? ESCAPE '\\' LIMIT 8", (_like(nat),))]
            if len(c) != 1:
                out["hints"].append(f"'{nat}' 국적을 찾지 못했습니다" + (": " + ", ".join(c) if c else ""))
                return out
            nat = c[0]
        g = None
        if team:
            g, out["suggest"] = find_group(conn, team)
            if g is None:
                out["hints"].append(f"'{team}' 이름이 정확히 같은 팀·국가가 없습니다" + (" — 비슷한 이름:" if out["suggest"] else ""))
                return out
            out["team"] = g["name"]
        if text:
            ids = _player_ids(conn, text)
            ys = {i: _years(conn, i) for i in ids}
            ids = [i for i in ids if ys[i]]
            if not ids:
                out["hints"].append(f"'{text}' 선수를 찾지 못했습니다 — 지은 이름이나 AI 코드로 찾아 주세요")
                return out
            span = _span(sorted({y for i in ids for y in ys[i]}))
            if year is None:
                out["hints"].append(f"{text}" + (f" 외 {len(ids) - 1}명" if len(ids) > 1 else "")
                                    + f": 있는 연도 {span} — 연도를 넣어 주세요")
                return out
            ids = [i for i in ids if year in ys[i]]
            if not ids:
                out["hints"].append(f"{text}: {year}년 기록이 없습니다 — 있는 연도 {span}")
                return out
            if g:
                mates = set(_group_ids(conn, g, year))
                ids = [i for i in ids if i in mates]
        elif g:
            ys = _group_years(conn, g)
            if not ys:
                out["hints"].append(f"{g['name']}: 저장된 명단이 없습니다")
                return out
            if year is None or year not in ys:
                out["hints"].append(f"{g['name']}: " + ("연도를 넣어 주세요" if year is None else f"{year}년 명단이 없습니다")
                                    + f" — 있는 연도 {_span(ys)}")
                return out
            ids = _group_ids(conn, g, year)
        else:
            if year is None:
                out["hints"].append("연도를 넣어 주세요")
                return out
            ids = _world_ids(conn, year, pos, nat)
        items = get_players(ids, year, conn)
        items = [p for p in items if (not pos or p["position"] == pos) and (not nat or p.get("nationality") == nat)]
        out["items"] = sorted(items, key=lambda p: (-p["ovr"], p["src_id"]))
        n = len(items)
        if not n:
            out["hints"].append("조건에 맞는 선수가 없습니다")
        else:
            out["hints"].append(f"{n}명 찾음" + (f" (OVR 상위 {MAX_FOUND}명까지만 표시)" if n >= MAX_FOUND and not (text or g) else "")
                                + (f" · 같은 이름 팀 {len(g['teams'])}개의 선수가 함께 나옵니다" if g and len(g["teams"]) > 1 else ""))
        return out
    finally:
        if own:
            conn.close()


# ─────────────────────────── 감독 찾기 ───────────────────────────

def manager_formation(manager_id, year, conn):
    """그 감독이 그 해 맡은 팀(클럽 우선, 없으면 대표팀)의 포메이션과 팀 이름 — (포메이션, 팀 이름) 또는 (None, "")."""
    rows = conn.execute("SELECT DISTINCT team_id FROM team_managers WHERE manager_id=? AND start_year<=? AND "
                        "(end_year IS NULL OR end_year>=?) AND team_id IS NOT NULL", (manager_id, year, year)).fetchall()
    for (tid,) in rows:
        if len(rows) > 1 and R._club_manager_id(conn, tid, year) != manager_id:
            continue                         # 시즌 끝에 부임해 그 해는 지휘하지 않은 팀
        r = conn.execute("SELECT formation FROM hist.team_season_lineup WHERE team_id=? AND year=?", (tid, year)).fetchone()
        if r and r[0] in FORMATION_SLOTS:
            t = conn.execute("SELECT name FROM teams WHERE id=?", (tid,)).fetchone()
            return r[0], (t[0] if t else "")
    r = conn.execute("SELECT f.formation, f.country FROM intl_formations f JOIN intl_tournaments t ON t.id=f.tournament_id "
                     "WHERE f.manager_id=? AND t.year=? ORDER BY t.id DESC LIMIT 1", (manager_id, year)).fetchone()
    if r and r[0] in FORMATION_SLOTS:
        return r[0], f"{r[1]} 국가대표"
    return None, ""


def _manager_last_year(conn, mid):
    cur = R._current_year(conn) or 0
    ys = [cur if e is None else e for t in ("team_managers", "national_team_managers")
          for (e,) in conn.execute(f"SELECT end_year FROM {t} WHERE manager_id=?", (mid,))]
    return max(ys) if ys else cur


def search_managers(text, year, conn=None, team=""):
    """이름(text)이나 당시 팀·국가대표(team)로 찾는다. 반환: {"items": [{"id", "name", "nationality", "age", "style",
    "formation", "team", "year"}], "hints": [], "suggest": [비슷한 팀 이름], "team": 맞춘 팀 이름}.
    이름만 넣고 연도를 비우면 마지막으로 지휘한 해."""
    text, year = split_query(text, year)
    team = " ".join((team or "").split())
    out = {"items": [], "hints": [], "suggest": [], "name": text, "year": year, "team": team}
    if not text and not team:
        out["hints"].append("감독 이름이나 당시 팀을 입력해 주세요 (예: 2011 MG0IDT / 2011 + 아스널)")
        return out
    import world_browser as wb
    own = conn is None
    conn = conn or R._conn()
    try:
        of_team = None                            # {감독 id: (팀 이름, 포메이션)} — 그 해 그 팀을 실제로 지휘한 감독
        if team:
            g, out["suggest"] = find_group(conn, team)
            if g is None:
                out["hints"].append(f"'{team}' 이름이 정확히 같은 팀·국가가 없습니다" + (" — 비슷한 이름:" if out["suggest"] else ""))
                return out
            out["team"] = g["name"]
            ys = _group_years(conn, g)
            if year is None or year not in ys:
                out["hints"].append(f"{g['name']}: " + ("연도를 넣어 주세요" if year is None else f"{year}년 기록이 없습니다")
                                    + (f" — 있는 연도 {_span(ys)}" if ys else ""))
                return out
            of_team = {}
            for tid, nm, cn in g["teams"]:
                mid = R._club_manager_id(conn, tid, year)
                r = conn.execute("SELECT formation FROM hist.team_season_lineup WHERE team_id=? AND year=?", (tid, year)).fetchone()
                if mid:
                    of_team.setdefault(mid, (nm + (f"({cn})" if len(g["teams"]) > 1 and cn else ""),
                                             r[0] if r and r[0] in FORMATION_SLOTS else None))
            if g["country"]:
                for mid, f in conn.execute("SELECT f.manager_id, f.formation FROM intl_formations f JOIN intl_tournaments t ON "
                                           "t.id=f.tournament_id WHERE t.year=? AND f.country=? AND f.manager_id>0 "
                                           "ORDER BY t.id DESC", (year, g["country"])):
                    of_team.setdefault(mid, (f"{g['country']} 국가대표", f if f in FORMATION_SLOTS else None))
        if text:
            briefs = wb.search_managers(name_query=text, status="all", limit=20)
            if of_team is not None:
                briefs = [b for b in briefs if b["id"] in of_team]
        else:
            briefs = [b for b in (wb.get_manager_brief(mid, None, year, conn) for mid in of_team) if b]
        for b in briefs:
            mid = b["id"]
            y = year or _manager_last_year(conn, mid)
            tm, form = of_team[mid] if of_team is not None else manager_formation(mid, y, conn)[::-1]
            out["items"].append({"id": mid, "name": b.get("display_name") or b.get("code") or "", "year": y,
                                 "nationality": b.get("nationality") or "", "age": b.get("age"),
                                 "style": R._style_for(conn, mid) or dict(DEFAULT_STYLE), "formation": form, "team": tm})
        out["hints"].append(f"감독 {len(out['items'])}명 찾음" if out["items"] else "조건에 맞는 감독을 찾지 못했습니다")
        return out
    finally:
        if own:
            conn.close()


# ─────────────────────────── 그 해 팀 그대로 붙이기 ───────────────────────────
# [2026-12-25 신설, 신민용 요청: "그 연도 팀 검색하고 그대로 붙이기 하면 선수·감독 세팅이 그 당시로"]

def paste_options(year, team, conn=None):
    """연도 + 팀(또는 국가) 이름 → 붙일 수 있는 선수단 후보 [{"entry": 참가팀 entry, "text": 고르는 칸 문구}].
    클럽 = 그 해 하반기(시즌 끝)·상반기 명단, 국가 = 그 해 그 나라 명단이 남은 대회 전부. 대회 "팀 추가" 검색과 같은 함수(R.search)라
    거기서 넣는 팀과 내용이 같다."""
    team = " ".join((team or "").split())
    if not team or year is None:
        return []
    own = conn is None
    conn = conn or R._conn()
    try:
        items = R.search(team, year, conn)["items"]
    finally:
        if own:
            conn.close()
    dup = len({(x["kind"], x["country"]) for x in items}) > 1          # 같은 이름의 다른 나라 팀이 섞여 있으면 나라도 적는다
    return [{"entry": x["entry"], "text": (f"{x['country']} · " if dup and x["country"] else "") + x["tag"]
             + f" · {x['entry']['formation']}"} for x in items]


def _seat(entry, formation, players):
    """그 해 선발(entry["lineup"])을 포메이션 자리 순서로 — 자리 이름이 같은 칸부터, 남는 선수는 남는 칸에."""
    sl = list(FORMATION_SLOTS[formation])
    left = [(p.get("slot"), players[p["src_id"]]) for p in entry["lineup"] if p and p.get("src_id") in players]
    out = [None] * len(sl)
    for exact in (True, False):
        for i, s in enumerate(sl):
            if out[i] is None:
                k = next((k for k, (ps, _p) in enumerate(left) if ps == s or not exact), None)
                if k is not None:
                    out[i] = dict(left.pop(k)[1], slot=s)
    return out


def from_entry(entry, conn=None):
    """그 해 선수단(R.club_entry / R.nat_entry) → 나만의 팀(새 팀, 저장 전). 반환 (팀, 후보 정원을 넘어 빠진 선수 목록).
    포메이션·주전 자리·후보·감독·전술은 그 해 그대로이고, 능력치·나이·포지션도 선수 찾기로 하나씩 넣을 때와 같은 그 해 값이다."""
    from mode.match import entry_staff_info
    year = int(entry["year"])
    raw = [p for p in list(entry["lineup"]) + list(entry["bench"]) if p]
    own = conn is None
    conn = conn or R._conn()
    try:
        then = {p["src_id"]: p for p in get_players([p["src_id"] for p in raw], year, conn)}
        m = entry_staff_info(entry).get("manager") or {}
        style = R._style_for(conn, m.get("id"))          # 화면에 뜨는 그 감독의 성향(감독 찾기로 고를 때와 같은 값)
    finally:
        if own:
            conn.close()
    players = {}
    for q in raw:
        t = then.get(q["src_id"]) or {}
        p = {k: v for k, v in q.items() if k != "slot"}
        club = entry.get("kind") == "club"
        # 클럽 = 붙이는 그 팀 / 국가대표 = 그 해 소속 클럽. 포지션은 클럽 = 그 해 포지션, 국가대표 = 소집 당시 포지션(entry에 이미 있음)
        p.update(year=year, club_then=entry["name"] if club else (t.get("club_then") or ""))
        if club and t.get("position"):
            p["position"] = t["position"]
        players[p["src_id"]] = p
    team = new_team()
    f = entry.get("formation")
    team["formation"] = f if f in FORMATION_SLOTS else team["formation"]
    team["name"] = (entry.get("label") or f"{year} {entry['name']}")[:MAX_NAME]
    team["lineup"] = _seat(entry, team["formation"], players)
    used = {p["src_id"] for p in team["lineup"] if p}
    rest = sorted((p for i, p in players.items() if i not in used), key=lambda p: -p["ovr"])
    # 후보 정원 — 골키퍼 후보 한 명은 꼭 남기고 나머지는 OVR 순
    gk = next((p for p in rest if p["position"] == "GK"), None)
    keep = ([gk] if gk else []) + [p for p in rest if p is not gk][:MAX_BENCH - (1 if gk else 0)]
    kept = {p["src_id"] for p in keep}
    team["bench"] = sorted(keep, key=lambda p: -p["ovr"])
    if m.get("id"):
        team["manager"] = {"kind": "real", "id": m["id"], "year": year, "name": m.get("display_name") or ""}
        team["style"] = dict(style or DEFAULT_STYLE)
    return team, [p for p in rest if p["src_id"] not in kept]


# ─────────────────────────── 팀 편집 ───────────────────────────

def new_team():
    return {"id": None, "rev": 0, "name": "", "formation": "4-3-3", "lineup": [None] * 11, "bench": [],
            "manager": None, "style": dict(DEFAULT_STYLE)}


def slots_of(team):
    return list(FORMATION_SLOTS[team["formation"]])


def players_of(team):
    return [p for p in team["lineup"] if p] + list(team["bench"])


def fit_ovr(p, slot):
    """그 자리에 섰을 때의 OVR — 경기 전력·AI 선발과 같은 함수(포지션 거리·주발 감점)."""
    from squad.formation_logic import _slot_value
    return int(round(_slot_value(p, slot)))


def has_player(team, src_id):
    return any(p.get("src_id") == src_id for p in players_of(team))


def add_player(team, p, slot_idx=None, bench=False):
    """선수를 넣는다. slot_idx: 그 자리(있던 선수는 후보로), bench: 후보로, 둘 다 없으면 빈 자리 중 가장 잘 맞는 자리.
    반환: 오류 문구 또는 ""."""
    if has_player(team, p["src_id"]):
        return f"{p['name']} 선수는 이미 이 팀에 있습니다(연도가 달라도 한 번만 넣을 수 있습니다)"
    p = copy.deepcopy(p)
    if bench:
        if len(team["bench"]) >= MAX_BENCH:
            return f"후보는 최대 {MAX_BENCH}명입니다"
        _to_bench(team, p)
        return ""
    sl = slots_of(team)
    if slot_idx is None:
        free = [i for i, q in enumerate(team["lineup"]) if q is None]
        gk = p.get("position") == "GK"
        free = [i for i in free if (sl[i] == "GK") == gk] or ([] if gk else free)
        free = [i for i in free if sl[i] != "GK" or gk]
        if not free:
            return ("골키퍼 자리가 이미 찼습니다" if gk else "주전 빈 자리가 없습니다") + " — 바꿀 자리를 먼저 고르거나 후보로 넣어 주세요"
        slot_idx = max(free, key=lambda i: (fit_ovr(p, sl[i]), -i))
    old = team["lineup"][slot_idx]
    if old is not None:
        if len(team["bench"]) >= MAX_BENCH:
            return f"후보가 가득 차({MAX_BENCH}명) 그 자리 선수를 내릴 수 없습니다"
        _to_bench(team, old)
    team["lineup"][slot_idx] = dict(p, slot=sl[slot_idx])
    return ""


def _to_bench(team, p):
    p = {k: v for k, v in p.items() if k != "slot"}
    team["bench"].append(p)
    team["bench"].sort(key=lambda q: -q["ovr"])


def _ref(team, ref):
    kind, i = ref
    return team["lineup"][i] if kind == "L" else team["bench"][i]


def remove_player(team, ref):
    """ref: ("L", 슬롯 번호) 또는 ("B", 후보 번호)."""
    if ref[0] == "L":
        team["lineup"][ref[1]] = None
    else:
        team["bench"].pop(ref[1])


def swap(team, a, b):
    """두 자리(주전↔주전, 주전↔후보)를 바꾼다. 빈 주전 자리도 된다(후보를 올리거나 주전을 옮긴다)."""
    if a == b or (a[0] == "B" and b[0] == "B"):
        return
    if a[0] == "B":
        a, b = b, a
    sl = slots_of(team)
    pa, pb = _ref(team, a), _ref(team, b)
    if b[0] == "L":
        team["lineup"][a[1]] = dict(pb, slot=sl[a[1]]) if pb else None
        team["lineup"][b[1]] = dict(pa, slot=sl[b[1]]) if pa else None
        return
    team["bench"].pop(b[1])
    team["lineup"][a[1]] = dict(pb, slot=sl[a[1]])
    if pa:
        _to_bench(team, pa)


def _arrange(team, pool):
    """pool 선수로 주전을 다시 배치(게임의 AI 선발 배치 함수). 못 선 선수 목록을 돌려준다."""
    sl = slots_of(team)
    pool = [{k: v for k, v in p.items() if k != "slot"} for p in pool]
    placed = R.pick_lineup(pool, sl) if pool else [None] * len(sl)
    used = {id(p) for p in placed if p}
    team["lineup"] = [dict(p, slot=sl[i]) if p else None for i, p in enumerate(placed)]
    return [p for p in pool if id(p) not in used]


def set_formation(team, formation):
    """포메이션 변경 — 지금 주전을 새 자리에 다시 앉힌다(후보는 그대로). 맞는 자리가 없는 선수는 빈 자리에 둔다."""
    cur = [p for p in team["lineup"] if p]
    team["formation"] = formation
    for p in _arrange(team, cur):
        sl = slots_of(team)
        free = [i for i, q in enumerate(team["lineup"]) if q is None and (sl[i] == "GK") == (p.get("position") == "GK")]
        if free:
            i = max(free, key=lambda k: fit_ovr(p, sl[k]))
            team["lineup"][i] = dict(p, slot=sl[i])
        else:
            _to_bench(team, p)


def auto_place(team):
    """주전·후보 전원 중에서 가장 좋은 11명을 다시 배치하고 나머지는 후보로."""
    rest = _arrange(team, players_of(team))
    team["bench"] = []
    for p in rest:
        _to_bench(team, p)


# ─────────────────────────── 점검·저장·참가팀 ───────────────────────────

def ovr11(team):
    v = [fit_ovr(p, s) for p, s in zip(team["lineup"], slots_of(team)) if p]
    return round(sum(v) / len(v), 1) if v else 0.0


def n_starters(team):
    return sum(1 for p in team["lineup"] if p)


def complete(team):
    return n_starters(team) == 11


def warnings(team):
    """저장은 되지만 알려 줄 것."""
    out = []
    if not complete(team):
        out.append(f"주전 {n_starters(team)}/11명 — 11명을 채워야 대회에 넣을 수 있습니다")
    if not team["bench"]:
        out.append("후보 없음 — 교체 없이 뛰고 경고 누적·출전정지도 없습니다")
    elif not any(p.get("position") == "GK" for p in team["bench"]):
        out.append("골키퍼 후보 없음 — 골키퍼가 출전정지되면 필드 선수가 골문을 지킵니다")
    if len(team["bench"]) > MAX_BENCH:
        out.append(f"후보가 {len(team['bench'])}명입니다 — 최대 {MAX_BENCH}명까지 저장할 수 있습니다")
    return out


def save_into(teams, team):
    """목록(teams)에 저장 — 같은 id는 바꾸고 rev를 올린다. 새 팀은 id를 만든다. 저장된 사본을 돌려준다."""
    t = copy.deepcopy(team)
    if not t.get("id"):
        used = {int(x["id"][1:]) for x in teams if re.fullmatch(r"t\d+", str(x.get("id")))}
        t["id"] = f"t{max(used, default=0) + 1}"
        t["rev"] = 0
    t["rev"] = int(t.get("rev") or 0) + 1
    i = next((k for k, x in enumerate(teams) if x["id"] == t["id"]), None)
    if i is None:
        teams.append(t)
    else:
        teams[i] = t
    return copy.deepcopy(t)


def copy_name(teams, name):
    """복사본 이름 — "이름 (2)"처럼 안 겹치게."""
    base = re.sub(r" \(\d+\)$", "", name)
    names = {t["name"] for t in teams}
    k = 2
    while f"{base} ({k})" in names:
        k += 1
    return f"{base} ({k})"


def to_entry(team):
    """저장한 팀 → 대회 참가팀 entry(사본). 11명이 안 되면 ValueError."""
    if not complete(team):
        raise ValueError(f"{team['name']}: 주전이 11명이 아닙니다")
    t = copy.deepcopy(team)
    allp = players_of(t)
    return {"key": f"custom:{t['id']}:{t['rev']}", "kind": "custom", "custom_id": t["id"], "year": "", "name": t["name"],
            "flag": "", "country": "", "label": t["name"], "formation": t["formation"], "lineup": t["lineup"],
            "bench": t["bench"], "style": t["style"], "manager": t["manager"], "ovr11": ovr11(t),
            "approx": sum(1 for p in allp if not p.get("exact")), "size": len(allp)}


def staff_info(entry):
    """명단·경기 기록용 감독(수석코치는 없음) — match.entry_staff_info가 부른다."""
    m = entry.get("manager") or {}
    if m.get("kind") == "real":
        import world_browser as wb
        b = wb.get_manager_brief(m["id"], None, m.get("year"))
        return {"manager": b or {"display_name": m.get("name") or ""}, "assistant": None}
    if m.get("kind") == "virtual":
        return {"manager": {"display_name": m.get("name") or "가상 감독"}, "assistant": None}
    return {"manager": None, "assistant": None}