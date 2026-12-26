"""youth_coach.py — 유스 감독 [2026-12-18 신설 — 유스 감독 커리어 1단계, 신민용 확정]

[무엇] 가상 유스팀(teams.classification_status='VIRTUAL_YOUTH', virtual_youth.py)마다 유스 감독 자리.
  · 자리 구조(C안): 모구단 명문 등급 1~3 → U-15·U-18·U-21 세 자리(사람 셋), 나머지 → 한 자리(사람 하나).
    [2026-12-19 2단계 채택] 직함은 자리에 고정 — 세 자리 팀은 자리 이름, 한 자리 팀은 산하팀 있는 구단 U-18 ·
    없는 구단 U-21(재임 중 직함 승급 없음 — 승진은 다른 자리로 옮기는 것). 산하팀 있는 구단은 U-21 자리가 없다.
    자리 구조는 그 가상 유스팀을 처음 볼 때 한 번 정해 youth_seat_plan에
    고정한다(새 세계 = 세계 생성 시점) — 시즌마다 명문 등급이 바뀌어도 자리가 생겼다 사라지지 않는다.
  · 산하팀(리그 팀)은 여기서 다루지 않는다 — 기존 감독·수석이 그대로다.
  · 사람은 managers 표(같은 MG 코드), 상태는 'youth'(현직) · 'youth_free'(무직) · 'youth_retired'(은퇴).
    database.NOT_ASSISTANT_SQL이 이 상태들도 뺀다 — 유스 감독은 일반 무직 감독 풀·감독 능력 성장에 들어가지 않는다.
    [2026-12-19 2단계 채택] 성인 무대로 가는 길은 assistant_coach.MarketCtx가 따로 연다 — Y-A 모구단 유스 →
    산하팀 감독 · Y-B U-21 → 자기 1군(산하팀 없는 구단) · Y-C 다른 구단 신인 감독(수석 후보와 같은 풀) ·
    Y-D 자기 모구단 수석(무직 몫 안에서). 신인 감독 자리에서는 Y-A·Y-B를 수석 내부 승격보다 먼저 심사한다.
  · 재임은 youth_coach_links(자리마다 한 줄 — 자리를 옮기면 줄을 닫고 새로 연다).

[능력] 자리 요구 능력 = 모구단 1군 자리 수준 × 부수 배수(U-21 2부 · U-18 3부 · U-15 4부, 한 자리 팀은 U-18)를
  OVR 눈금으로 바꾼 값(U-23 감독 자리 수준과 같은 방식). 숨김 감독 능력·잠재력 = 신인 감독 식
  (manager_ability._rookie_ability/_rookie_potential — 희소 재능 꼬리), 코치 능력 = 수석 B2 식(assistant_coach).

[충원 순서] 빈자리(자리 수준 높은 순)마다 ⓪ 유스 감독 시장(_youth_move_market — 현직 유스 감독 이동,
  YOUTH_MOVE_TRY_PROB) → 이동이 없으면 ① 무직 유스 감독(같은 국적, 코치 능력이 자리에 맞는 사람 — 시작 유스 감독은 제외)
  ② 은퇴 선수(30~48세, 은퇴 1년 이상, 같은 국적, 아직 지도자가 아닌 사람) — 그 구단(모구단·산하팀 포함)이
  마지막 구단이거나 가장 오래 뛴 구단인 후보가 있으면 YOUTH_HOME_PICK_PROB 확률로 그중에서
  ③ 비선출 신규. 1군 감독·수석의 무직 풀은 쓰지 않는다.

  [2026-12-23] 구단주가 다른 구단 현직 유스 감독과 합의한 예약(owner_staff.arrivals)이 있으면 ⓪ 바로 뒤에 그 사람부터 옮긴다 —
  떠남·은퇴·유스 시장보다 먼저라 다른 데로 가지 않고, 떠난 자리는 같은 시장이 채운다. 예약이 없으면 예전과 비트 단위로 같다.

[언제] 새 세계(database._migrate_youth_coaches — 전부 비선출 시작 유스 감독) · 연도 전환(ai_lifecycle —
  수석 정리 뒤, offseason_pass). [결정성] 전역 random을 쓰지 않는다.
"""
import math
import random
import zlib

import constants as C

STATUSES = ("youth", "youth_free", "youth_retired")
STAGES = ("U15", "U18", "U21")
TITLE = {"U15": "U-15", "U18": "U-18", "U21": "U-21"}
LAST_STATS = {}


def enabled():
    return bool(getattr(C, "YOUTH_COACH_ENABLED", False))


def _r(tag, salt, *key):
    return random.Random(zlib.crc32((tag + ":" + str(salt) + ":" + ":".join(map(str, key))).encode("utf-8")))


def _has_table(conn, name):
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def ensure_tables(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS youth_seat_plan(
        team_id INTEGER PRIMARY KEY, seats INTEGER, prestige INTEGER, created_year INTEGER)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS youth_coach_links(
        id INTEGER PRIMARY KEY AUTOINCREMENT, manager_id INTEGER, team_id INTEGER,
        seat TEXT, title TEXT, start_year INTEGER, end_year INTEGER DEFAULT NULL,
        end_reason TEXT DEFAULT '', job_level REAL DEFAULT NULL, origin TEXT DEFAULT '')""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_youth_links_cur ON youth_coach_links(team_id, end_year)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_youth_links_mgr ON youth_coach_links(manager_id, start_year)")


# ── 자리 ────────────────────────────────────────────────────────────
def closed_teams(conn):
    """폐쇄된 유스팀 id — 강등이 이어져 닫힌 팀은 선수만 비우고 팀 행은 기록용으로 남는다(virtual_youth.sa_close). 다시 열리면 빠진다."""
    if not _has_table(conn, "vy_grace"):
        return set()
    return {int(r[0]) for r in conn.execute("SELECT vt_id FROM vy_grace WHERE closed=1")}


def _vy_teams(conn):
    """가상 유스팀 → (모구단 id, 나라). [2026-12-23 버그수정] 폐쇄된 팀은 뺀다 — 팀 행이 남아 있어 감독이 계속 재임했다.
    빠진 팀의 감독은 offseason_pass ⓪이 자리를 닫고 무직으로 푼다. 다시 열리면 빈자리로 충원된다."""
    gone = closed_teams(conn)
    return {int(r[0]): (int(r[1]), r[2] or "") for r in conn.execute(
        """SELECT t.id, t.parent_team_id, cn.name FROM teams t LEFT JOIN countries cn ON cn.id = t.country_id
           WHERE t.classification_status='VIRTUAL_YOUTH' AND t.parent_team_id IS NOT NULL""") if int(r[0]) not in gone}


def _plan(conn, year, vy):
    """youth_seat_plan을 읽고, 아직 없는 가상 유스팀만 지금 명문 등급으로 정해 넣는다(이후 고정)."""
    plan = {int(r[0]): int(r[1]) for r in conn.execute("SELECT team_id, seats FROM youth_seat_plan")}
    new = [t for t in vy if t not in plan]
    if new:
        from data.prestige_clubs import prestige_level
        names = {int(r[0]): r[1] for r in conn.execute("SELECT id, name FROM teams")}
        rows = []
        for t in sorted(new):
            par, cn = vy[t]
            pr = (prestige_level(cn, names.get(par, "")) or 0) if cn else 0
            n = 3 if int(pr) >= C.YOUTH_MULTI_SEAT_MIN_PRESTIGE else 1
            plan[t] = n
            rows.append((t, n, int(pr), int(year)))
        conn.executemany("INSERT INTO youth_seat_plan(team_id, seats, prestige, created_year) VALUES(?,?,?,?)", rows)
    return plan


# [2026-12-18 신민용 확정: "B팀이 있는 구단은 U-21 감독이 없고 B팀 감독이 그 자리를 대신한다"] 모구단에 산하팀(B·C팀 —
# 리그를 뛰는 AFFILIATE)이 있으면 유스는 U-18까지라(virtual_youth V3: 그런 구단 유스는 15~18세 생성·"U-18" 표시) U-21 유스
# 감독 자리를 두지 않는다. 그 단계는 산하팀 감독(기존 1군 감독 체계, 여기서 다루지 않음)이 맡는다.
#   · 세 자리 팀 → U-15·U-18 두 자리. 한 자리 팀 → 직함이 U-18까지만 오른다(시작 직함도 U-15·U-18 중).
#   · 산하팀 유무는 해마다 지금 상태로 본다(산하팀이 생기거나 없어지면 다음 연도 전환부터 자리가 따라간다).
#   · 기존 세이브의 U-21 자리·직함은 다음 연도 전환(offseason_pass ⓪)에서 정리한다 — 세 자리 팀 U-21 감독은 무직 유스
#     감독, 한 자리 팀 U-21 직함은 같은 사람이 U-18 직함으로 이어 간다. 유스 감독 전용 난수만 쓰고(전역 난수 무관),
#     자리 키가 같은 다른 팀 자리의 난수는 그대로다.
def _aff_parents(conn):
    """산하팀(AFFILIATE)이 있는 모구단 id 집합."""
    return {int(r[0]) for r in conn.execute(
        "SELECT DISTINCT parent_team_id FROM teams WHERE classification_status='AFFILIATE' AND parent_team_id IS NOT NULL")}


def _stages_for(t, vy, aff):
    return ("U15", "U18") if vy[t][0] in aff else STAGES


def _top_title(t, vy, aff):
    """한 자리 팀 직함 상한."""
    return "U-18" if vy[t][0] in aff else "U-21"


def _seat_title(k, vy, aff):
    """[2026-12-19 2단계 채택] 자리에 고정된 직함 — 세 자리 팀은 자리 이름, 한 자리 팀은 산하팀 있으면 U-18 · 없으면 U-21."""
    return _top_title(k[0], vy, aff) if k[1] == "ONE" else TITLE[k[1]]


def _seat_keys(plan, vy, aff=frozenset()):
    out = []
    for t in sorted(vy):
        if plan.get(t) == 3:
            out += [(t, s) for s in _stages_for(t, vy, aff)]
        else:
            out.append((t, "ONE"))
    return out


def _open_links(conn):
    """현직 재임 → {(team_id, seat): dict}."""
    out = {}
    for r in conn.execute(
            """SELECT id, manager_id, team_id, seat, title, start_year FROM youth_coach_links
               WHERE end_year IS NULL ORDER BY id"""):
        out[(int(r[2]), r[3])] = {"link_id": int(r[0]), "manager_id": int(r[1]), "title": r[4],
                                  "start_year": int(r[5] or 0)}
    return out


class _Req:
    """자리 요구 능력 — 모구단 1군 자리 수준 × 부수 배수 → OVR 눈금."""

    def __init__(self, conn):
        from manager import manager_ability as mab
        self.meta = mab._team_meta(conn)
        self.lv2ovr = mab._level_to_ovr_fn(self.meta, mab.team_ovr_map(conn))

    def level(self, parent, seat):
        stage = "U18" if seat == "ONE" else seat
        base = float(self.meta.get(int(parent), ("", 0.0, 0))[1] or 0.0)
        return base * float(C.YOUTH_STAGE_LEVEL_MULT[stage])

    def __call__(self, parent, seat):
        return float(self.lv2ovr(self.level(parent, seat)))


def _make_abilities(rng, crng, req, age, coach_z=None):
    """숨김 감독 능력·잠재력 = 신인 감독 식, 코치 능력 = 수석 B2 식(코치 전용 난수).
    [2026-12 가문 5단계] coach_z(가문 지도자의 지휘 재능)가 있으면 두 재능 꼬리 추첨만 그 재능의 상위 확률로 정한다
    (원래 난수는 같은 자리에서 뽑아 버린다). coach_z가 없으면 예전과 같다."""
    from manager import manager_ability as mab
    from manager import assistant_coach as AC
    if coach_z is None:
        ab = mab._rookie_ability(rng, req)
    else:
        from family.core import rookie_ability_family
        ab = rookie_ability_family(rng, req, coach_z)
    pot = mab._rookie_potential(rng, ab, age)
    raw = crng.gauss(AC.coach_center(req), C.ASSISTANT_COACH_B2_SD)
    if coach_z is None:
        t = mab._pick_tier(crng, C.MANAGER_ROOKIE_TALENT_TIERS)
    else:
        from family.core import pick_tier_family
        t = pick_tier_family(crng, C.MANAGER_ROOKIE_TALENT_TIERS, coach_z)
    if t is not None:
        raw += t
    raw = AC._squeeze(raw, *C.ASSISTANT_COACH_B2_TOP)
    aa = int(max(C.MANAGER_ABILITY_MIN, min(C.MANAGER_ABILITY_MAX, round(raw))))
    return ab, pot, aa


def _insert_people(conn, year, specs):
    """specs: [{key, row, ab, pot, aa, level, title, origin, seed}] → 새 사람 + 재임."""
    if not specs:
        return []
    from database import MANAGER_INSERT_SQL, assign_manager_codes
    base = conn.execute("SELECT COALESCE(MAX(id), 0) FROM managers").fetchone()[0]
    conn.executemany(MANAGER_INSERT_SQL, [s["row"] for s in specs])
    assign_manager_codes(conn)
    ids = [int(r[0]) for r in conn.execute("SELECT id FROM managers WHERE id > ? ORDER BY id", (base,)).fetchall()]
    if len(ids) != len(specs):
        raise RuntimeError(f"유스 감독 생성 id 불일치 {len(ids)} != {len(specs)}")
    conn.executemany(
        """UPDATE managers SET status='youth', contract_until=0, jobless_since=NULL,
                  manager_ability=?, manager_potential=?, assistant_ability=?, youth_seed=? WHERE id=?""",
        [(s["ab"], s["pot"], s["aa"], int(s.get("seed", 0)), ids[i]) for i, s in enumerate(specs)])
    _open(conn, year, [(ids[i], s["key"], s["title"], s["level"], s["origin"]) for i, s in enumerate(specs)])
    return ids


def _open(conn, year, rows):
    """rows: [(manager_id, (team_id, seat), title, level, origin)]"""
    if rows:
        conn.executemany(
            """INSERT INTO youth_coach_links(manager_id, team_id, seat, title, start_year, end_year,
                                             end_reason, job_level, origin)
               VALUES(?,?,?,?,?,NULL,'',?,?)""",
            [(mid, k[0], k[1], title, int(year), lv, origin) for mid, k, title, lv, origin in rows])


def _close(conn, year, rows):
    if rows:
        conn.executemany("UPDATE youth_coach_links SET end_year=?, end_reason=? WHERE id=?",
                         [(int(year), why, lid) for lid, why in rows])


# ── 은퇴 선수 풀 ──────────────────────────────────────────────────────
def _explayer_pool(conn, year):
    """유스 감독이 될 수 있는 은퇴 선수 → (국적별 목록, 친정 색인).
    목록 원소: (선수 id, 출생 연도, 최고 OVR). 친정 색인: 구단 계열 대표 id → {선수 id}.
    친정 = 마지막 구단 · 가장 오래 뛴 구단(같으면 id 작은 쪽) — 그 구단의 모구단·산하팀·가상 유스까지 한 계열."""
    lo, hi = C.YOUTH_EXPLAYER_AGE
    gap = C.MANAGER_EXPLAYER_MIN_GAP_YEARS
    used = {int(r[0]) for r in conn.execute("SELECT from_player_id FROM managers WHERE from_player_id IS NOT NULL")}
    from youth.virtual_youth import youth_only_retired
    used |= youth_only_retired(conn)[0]   # [2026-12-25] 유스만 하고 끝난 선수는 지도자가 되지 않는다
    rows = conn.execute(
        """SELECT id, nationality, age, retirement_year, COALESCE(peak_ovr, ovr, 0), last_team_id
           FROM ai_players_retired WHERE retirement_year BETWEEN ? AND ? ORDER BY id""",
        (year - (hi - 15), year - gap)).fetchall()
    by_nat, last, cand, ryear = {}, {}, {}, {}
    for r in rows:
        pid = int(r[0])
        if pid in used or not r[1] or r[2] is None or r[3] is None:
            continue
        birth = int(r[3]) - int(r[2])
        if not (lo <= year - birth <= hi):
            continue
        cand[pid] = (r[1], birth, int(r[4] or 0))
        ryear[pid] = int(r[3])
        if r[5]:
            last[pid] = int(r[5])
    if not cand:
        return {}, {}
    try:                                   # [가문 5단계] 가문 출신 은퇴 선수 지휘 재능 배율(가족이 없으면 빈 표)
        from family.core import refresh_explayer_mult
        refresh_explayer_mult(conn)
    except Exception:
        pass
    # 가장 오래 뛴 구단 — [2026-12-23 성능] 저장된 경력 요약(ai_lifecycle._explayer_career). 못 쓰면 예전처럼 전부 훑는다.
    try:
        from ai_lifecycle import _explayer_career
        car = _explayer_career(conn, ryear, year)
    except Exception:
        car = None
    top = _top_clubs_full(conn, cand) if car is None else {p: v[0] for p, v in car.items() if v[0]}
    root = _family_root_fn(conn)
    home = {}
    for pid, (nat, birth, pk) in cand.items():
        by_nat.setdefault(nat, []).append((pid, birth, pk))
        clubs = set()
        if pid in last:
            clubs.add(root(last[pid]))
        if pid in top:
            clubs.add(root(top[pid]))
        for c_ in clubs:
            if c_ is not None:
                home.setdefault(c_, set()).add(pid)
    return by_nat, home


def _top_clubs_full(conn, cand):
    """{선수 id: 가장 오래 뛴 구단} — 기록 DB를 통째로 한 번 훑는 예전 방식(현역 시즌 기록, 연도당 한 팀)."""
    try:
        import database as _db
        _db.history_sync_for_read()
    except Exception:
        pass
    cnt = {}
    for p, t in conn.execute("SELECT player_id, team_id FROM hist.ai_player_season_stats"):
        if p in cand and t:
            d = cnt.setdefault(p, {})
            d[t] = d.get(t, 0) + 1
    return {p: min(d.items(), key=lambda x: (-x[1], x[0]))[0] for p, d in cnt.items()}


def _family_root_fn(conn):
    par = {int(r[0]): (int(r[1]) if r[1] else None, r[2] or "") for r in conn.execute(
        "SELECT id, parent_team_id, classification_status FROM teams")}

    def root(t):
        t = int(t)
        p, cs = par.get(t, (None, ""))
        return p if (p and cs in ("AFFILIATE", "VIRTUAL_YOUTH")) else t
    return root


def _take_explayer(pool, home, nat, parent, rng, req, taken):
    """은퇴 선수 하나 — (선수 id, 출생 연도, 친정 여부, 친정 후보가 있었나) 또는 None.
    친정 후보 = 채용 자격(나이·은퇴 기간·국적·미배정)을 모두 통과한 후보 중 그 구단 계열 사람.
    난수: random() 2회 + 고르기 1회."""
    lst = [x for x in pool.get(nat, ()) if x[0] not in taken]
    if not lst:
        return None
    hs = home.get(int(parent), ())
    hl = [x for x in lst if x[0] in hs]
    u_home = rng.random()
    if hl and u_home < C.YOUTH_HOME_PICK_PROB:
        fw = _fam_weights(hl, [1.0] * len(hl))
        if any(w != 1.0 for w in fw):
            # [가문 5단계] 친정 후보 안에 가문 출신이 있으면 지휘 재능 배율 가중(난수 random() 1회 그대로)
            u = rng.random() * sum(fw)
            pick = hl[-1]
            for x, w in zip(hl, fw):
                u -= w
                if u <= 0:
                    pick = x
                    break
        else:
            pick = hl[int(rng.random() * len(hl)) % len(hl)]
        return pick[0], pick[1], True, True
    # 일반 — 선수 시절 최고 OVR이 자리 요구 능력에 가까울수록(감독 직행과 같은 폭)
    sig, flo = C.MANAGER_EXPLAYER_PEAK_SIGMA, C.MANAGER_EXPLAYER_PEAK_FLOOR
    ws = [max(flo, math.exp(-0.5 * ((x[2] - float(req)) / float(sig)) ** 2)) for x in lst]
    ws = _fam_weights(lst, ws)
    u = rng.random() * sum(ws)
    i = len(lst) - 1
    for j, w in enumerate(ws):
        u -= w
        if u <= 0:
            i = j
            break
    return lst[i][0], lst[i][1], (lst[i][0] in hs), bool(hl)


def _fam_weights(lst, ws):
    """[가문 5단계] 가문 출신 은퇴 선수만 지휘 재능 배율을 곱한다 — 가문 출신이 없으면 ws 그대로(같은 객체)."""
    try:
        from family.core import explayer_mult, _EXP_MULT
    except Exception:
        return ws
    if not _EXP_MULT:
        return ws
    return [w * explayer_mult(x[0]) for x, w in zip(lst, ws)]


# ── 새 세계: 시작 유스 감독 ───────────────────────────────────────────
def seed_if_needed(conn, year, verbose=False):
    """가상 유스 자리마다 비선출 시작 유스 감독. 유스 재임 기록이 하나라도 있으면 아무것도 안 한다."""
    if not enabled():
        return 0
    ensure_tables(conn)
    if conn.execute("SELECT 1 FROM youth_coach_links LIMIT 1").fetchone():
        return 0
    from database import build_manager_row, get_world_salt
    from military_service import manager_nationality_for as _mil_nat
    salt = get_world_salt()
    vy = _vy_teams(conn)
    if not vy:
        return 0
    plan = _plan(conn, year, vy)
    aff = _aff_parents(conn)
    req = _Req(conn)
    specs = []
    for key in _seat_keys(plan, vy, aff):
        t, seat = key
        par, cn = vy[t]
        rng = _r("youth_seed", salt, year, t, seat)
        row = build_manager_row(rng, _mil_nat(cn) or cn, year, age_range=tuple(C.YOUTH_SEED_AGE))
        rq = req(par, seat)
        ab, pot, aa = _make_abilities(rng, _r("youth_coach", salt, year, t, seat), rq, int(year) - int(row[2]))
        title = _seat_title(key, vy, aff)    # 직함 고정(한 자리 팀도 무작위 시작 직함 없음)
        specs.append({"key": key, "row": row, "ab": ab, "pot": pot, "aa": aa,
                      "level": req.level(par, seat), "title": title, "origin": "seed", "seed": 1})
    _insert_people(conn, year, specs)
    if verbose:
        print(f"[유스 감독] 시작 유스 감독 {len(specs)}명 생성(비선출, 가상 유스 {len(vy)}팀)")
    return len(specs)


# ── 연도 전환 ───────────────────────────────────────────────────────
def offseason_pass(conn, year, verbose=False):
    st = {"title_up": 0, "left": 0, "retired": 0, "closed": 0, "promoted": 0,
          "refill_free": 0, "new_explayer": 0, "new_explayer_home": 0, "new_nonplayer": 0, "seeded": 0}
    LAST_STATS.clear()
    if not enabled():
        return st
    ensure_tables(conn)
    year = int(year)
    from database import build_manager_row, get_world_salt
    from military_service import manager_nationality_for as _mil_nat
    salt = get_world_salt()
    st["seeded"] = seed_if_needed(conn, year)
    vy = _vy_teams(conn)
    plan = _plan(conn, year, vy)
    aff = _aff_parents(conn)   # [2026-12-18] 산하팀 있는 구단 — U-21 자리·직함 없음(_aff_parents 위 주석)
    keys = set(_seat_keys(plan, vy, aff))
    links = _open_links(conn)
    req = _Req(conn)
    st["b_team_closed"] = st["b_team_title"] = 0
    retitle_inplace = []
    st.update({"to_manager": 0, "to_assistant": 0, "title_fix": 0, "moves": 0, "move_down": 0,
               "move_twice": 0, "chain_max": 0, "chain_moves": 0, "vacant_after": 0})
    # 성인 무대(감독 시장 Y-A·Y-B·Y-C · 수석 충원 Y-D)로 간 유스 감독 — 상태가 이미 바뀌었다
    _stat = {int(r[0]): (r[1] or "") for r in conn.execute(
        """SELECT l.manager_id, m.status FROM youth_coach_links l JOIN managers m ON m.id = l.manager_id
           WHERE l.end_year IS NULL""")}

    from club import owner_staff as _OS                    # 구단주 예약(없으면 빈 값 — 아래가 전부 예전 그대로)
    _own_ids = {o["manager_id"] for o in _OS.arrivals(conn).values()}

    # ⓪ 성인 무대로 간 유스 감독의 자리를 닫는다. 없어진 가상 유스팀 — 자리 닫고 무직. [2026-12-18] 산하팀이 생긴
    #    구단의 U-21 자리도 같은 방식(사유 "b_team"). 한 자리 팀 직함이 자리 직함과 다르면(1단계 세이브) 같은 재임 줄에서 고친다.
    closes, freed = [], []
    for k, lk in list(links.items()):
        if lk["manager_id"] in _own_ids and _stat.get(lk["manager_id"]) in ("youth", _OS.YOUTH_HELD):
            continue                             # 바로 아래에서 새 자리로 옮긴다
        if _stat.get(lk["manager_id"], "youth") != "youth":
            _to = "to_assistant" if _stat.get(lk["manager_id"]) == "assistant" else "to_manager"
            closes.append((lk["link_id"], _to))
            del links[k]
            st[_to] += 1
            continue
        if k not in keys:
            _bt = k[0] in vy and k[1] == "U21"
            closes.append((lk["link_id"], "b_team" if _bt else "closed"))
            freed.append(lk["manager_id"])
            del links[k]
            st["b_team_closed" if _bt else "closed"] += 1
        elif k[1] == "ONE" and lk["title"] != _seat_title(k, vy, aff):
            # 한 자리 팀 직함을 자리 직함으로 — 같은 재임 줄에서 직함만 고친다(재임 시작 연도 유지)
            retitle_inplace.append((_seat_title(k, vy, aff), lk["link_id"]))
            st["title_fix"] += 1
    if retitle_inplace:
        conn.executemany("UPDATE youth_coach_links SET title=? WHERE id=?", retitle_inplace)
    # [2026-12-19 2단계 채택] 한 자리 팀 직함 승급(①)·세 자리 팀 내부 승급(④)은 없앴다 — 직함은 자리에 고정,
    # 윗자리로 가는 것은 ⑤의 유스 감독 시장이 맡는다.
    _close(conn, year, closes)
    if freed:
        conn.executemany("UPDATE managers SET status='youth_free', jobless_since=? WHERE id=?",
                         [(year, a) for a in freed])
    _own_in = _OS.seat_arrivals(conn, year, keys, lambda k: _seat_title(k, vy, aff)) if _own_ids else set()
    st["owner_moves"] = len(_own_in)
    links = _open_links(conn)

    # ② 떠남(재임 1년 이상 · 확률) → 무직. [2026-12-22] 소유 구단에서 계약이 남은 유스 감독은 뺀다(자리마다 난수가 따로라 다른
    #    자리는 그대로, 소유 구단이 없으면 빈 집합). 은퇴·다른 구단 이직은 예전 규칙대로.
    from club.owner_staff import keep_seats
    _own_keep = keep_seats(conn)
    closes, freed = [], []
    for k in sorted(links):
        lk = links[k]
        if year - lk["start_year"] < 1 or k in _own_keep:
            continue
        if _r("youth_leave", salt, year, k[0], k[1]).random() < C.YOUTH_LEAVE_PROB:
            closes.append((lk["link_id"], "left"))
            freed.append(lk["manager_id"])
            st["left"] += 1
    _close(conn, year, closes)
    if freed:
        conn.executemany("UPDATE managers SET status='youth_free', jobless_since=? WHERE id=?",
                         [(year, a) for a in freed])

    # ③ 은퇴 — 감독 나이 곡선 · 장기 무직
    links = _open_links(conn)
    link_of = {lk["manager_id"]: lk["link_id"] for lk in links.values()}
    rets, closes = [], []
    for r in conn.execute(
            """SELECT id, birth_year, status, jobless_since FROM managers
               WHERE retired=0 AND status IN ('youth','youth_free') ORDER BY id"""):
        aid = int(r[0])
        if aid in _own_in:                       # 방금 구단주와 새 계약을 맺고 부임한 사람
            continue
        age = year - int(r[1] or year)
        p = C.manager_retire_prob(age)
        if r[2] == "youth_free" and r[3]:
            jl = year - int(r[3])
            if jl >= C.MANAGER_RETIRE_JOBLESS_YEARS:
                p = max(p, (jl - C.MANAGER_RETIRE_JOBLESS_YEARS + 1) * C.MANAGER_RETIRE_JOBLESS_SLOPE)
        if p > 0 and _r("youth_ret", salt, year, aid).random() < p:
            rets.append(aid)
            if aid in link_of:
                closes.append((link_of[aid], "retired"))
    _close(conn, year, closes)
    if rets:
        conn.executemany("UPDATE managers SET retired=1, status='youth_retired', retired_year=? WHERE id=?",
                         [(year, a) for a in rets])
    st["retired"] = len(rets)

    # ⑤ 빈자리 충원 — 무직 유스 감독 → 은퇴 선수(친정 우선 확률) → 비선출
    # [2026-12-18 유스 감독 2단계 — 2026-12-19 채택] 그 앞에 유스 감독 시장 — 자리 수준 높은 공석부터, 공석마다 YOUTH_MOVE_TRY_PROB로
    # 현직 유스 감독 이동(같은 국적 · 지금 자리 YOUTH_TITLE_MIN_YEARS년 이상 · 지금보다 높은 수준 · 코치 능력 적합)을 먼저
    # 심사한다. 옮긴 사람이 떠난 자리도 같은 시장(사슬 깊이 +1, YOUTH_MOVE_CHAIN_MAX번째부터는 이동 심사 없이 충원). 이동이
    # 없으면 1단계 충원(무직 50 / 신규 50)을 그대로 쓴다(_fill_one — 1단계와 같은 난수·같은 식).
    links = _open_links(conn)
    empty = [k for k in keys if k not in links]
    if empty:
        reqv = {k: req(vy[k[0]][0], k[1]) for k in empty}
        empty.sort(key=lambda k: (-reqv[k], k))
        from manager import assistant_coach as AC
        free_by_nat = {}
        for r in conn.execute(
                """SELECT id, nationality, COALESCE(assistant_ability,0) FROM managers
                   WHERE retired=0 AND status='youth_free' AND COALESCE(youth_seed,0)=0 ORDER BY id"""):
            free_by_nat.setdefault(r[1] or "", []).append((int(r[0]), int(r[2] or 0)))
        fstate = {"pool": None, "home": None}
        taken = set()
        fam_taken = set()
        reuse, specs = [], []

        def _fill_one(k):
            t, seat = k
            par, cn = vy[t]
            nat = _mil_nat(cn) or cn
            rq = reqv[k]
            lv = req.level(par, seat)
            title = _seat_title(k, vy, aff)
            rng = _r("youth_fill", salt, year, t, seat)
            use_free = rng.random() < C.YOUTH_FREE_REFILL_SHARE
            fl = ([x for x in free_by_nat.get(nat, ()) if abs(AC.coach_gap(x[1], rq)) <= C.ASSISTANT_FREE_MAX_GAP]
                  if use_free else [])
            if fl:
                ws = [max(0.02, math.exp(-0.5 * (AC.coach_gap(x[1], rq) / C.ASSISTANT_PICK_SIGMA) ** 2)) for x in fl]
                u = rng.random() * sum(ws)
                pick = fl[-1]
                for x, w in zip(fl, ws):
                    u -= w
                    if u <= 0:
                        pick = x
                        break
                free_by_nat[nat].remove(pick)
                reuse.append((pick[0], k, title, lv, "rehired"))
                st["refill_free"] += 1
                return
            row = build_manager_row(rng, nat, year, age_range=(C.MANAGER_ROOKIE_AGE_MIN, C.MANAGER_ROOKIE_AGE_MAX))
            origin = "nonplayer"
            if rng.random() < C.YOUTH_NEW_EXPLAYER_SHARE:
                if fstate["pool"] is None:
                    fstate["pool"], fstate["home"] = _explayer_pool(conn, year)
                xp = _take_explayer(fstate["pool"], fstate["home"], nat, par, rng, rq, taken)
                if xp is not None:
                    taken.add(xp[0])
                    row = (row[0], row[1], xp[1], row[3], xp[0]) + tuple(row[5:])
                    # 기록(계측): explayer_home = 친정 사람 · explayer_hc = 친정 후보가 있었지만 다른 사람 · explayer = 친정 후보 없음
                    origin = "explayer_home" if xp[2] else ("explayer_hc" if xp[3] else "explayer")
            # [2026-12 가문 5단계] 비선출 신규가 생길 자리에 그 나라 가문 지도자 대기자가 있으면 그 사람이 대신 들어간다
            # (1:1 — 감독 수·자리 순서·게임 난수 그대로). 출생 연도만 그 사람 것으로 바꾼다.
            fam = None
            if origin == "nonplayer":
                try:
                    from family.core import take_youth_coach
                    fam = take_youth_coach(conn, nat, year, fam_taken, rq)   # [2026-12-20] rq = 재능 적합·나라별 상한
                except Exception:
                    fam = None
                if fam is not None:
                    fam_taken.add(fam["id"])
                    row = (row[0], row[1], int(fam["birth_year"])) + tuple(row[3:])
                    st["new_family"] = st.get("new_family", 0) + 1
            st["new_explayer" if origin != "nonplayer" else "new_nonplayer"] += 1
            if origin == "explayer_home":
                st["new_explayer_home"] += 1
            ab, pot, aa = _make_abilities(rng, _r("youth_coach", salt, year, t, seat), rq, year - int(row[2]),
                                          coach_z=(fam.get("coach_z") or 0.0) if fam is not None else None)
            specs.append({"key": k, "row": row, "ab": ab, "pot": pot, "aa": aa, "level": lv,
                          "title": title, "origin": origin, "seed": 0, "family": fam})

        _youth_move_market(conn, year, salt, vy, aff, keys, req, reqv, empty, _fill_one, st)
        if reuse:
            conn.executemany("UPDATE managers SET status='youth', jobless_since=NULL WHERE id=?",
                             [(a,) for a, *_ in reuse])
            _open(conn, year, reuse)
        _new_ids = _insert_people(conn, year, specs)
        _fam_pairs = [(s["family"], _new_ids[i]) for i, s in enumerate(specs) if s.get("family") is not None]
        if _fam_pairs:
            from family.core import link_new_coaches
            link_new_coaches(conn, year, _fam_pairs)
    _now = _open_links(conn)
    st["vacant_after"] = sum(1 for k in keys if k not in _now)
    LAST_STATS.update(st)
    if verbose:
        print(f"[유스 감독] {year}: " + " ".join(f"{k}={v}" for k, v in st.items()))
    return st

# ── [2026-12-18 유스 감독 2단계 — 2026-12-19 채택] 유스 감독 시장 ─────────────────────────────────────
def _youth_move_market(conn, year, salt, vy, aff, keys, req, reqv, empty, fill_one, st):
    """공석(자리 수준 높은 순) → YOUTH_MOVE_TRY_PROB로 현직 이동 심사 → 없으면 fill_one(1단계 충원).
    현직 후보: 같은 국적 · 지금 자리 YOUTH_TITLE_MIN_YEARS년 이상 · 지금 자리 수준 < 공석 수준 · |코치 능력 − 요구치| ≤
    ASSISTANT_FREE_MAX_GAP. 요구치에 가까울수록 잘 뽑힌다(1단계 무직 재취업과 같은 가중). 한 사람은 한 번만 옮긴다.
    옮긴 사람이 떠난 자리는 사슬 깊이 +1로 다시 넣고, 깊이 YOUTH_MOVE_CHAIN_MAX부터는 이동 심사 없이 충원한다."""
    import heapq
    from manager import assistant_coach as AC
    from military_service import manager_nationality_for as _mil_nat
    links = _open_links(conn)
    nat_of = {int(r[0]): (r[1] or "", int(r[2] or 0)) for r in conn.execute(
        "SELECT id, nationality, COALESCE(assistant_ability,0) FROM managers WHERE status='youth' AND retired=0")}
    lv_of = {}

    def _lv(k):
        v = lv_of.get(k)
        if v is None:
            v = lv_of[k] = req.level(vy[k[0]][0], k[1])
        return v
    cur_by_nat = {}
    for k, lk in links.items():
        if k not in keys or lk["manager_id"] not in nat_of:
            continue
        cur_by_nat.setdefault(nat_of[lk["manager_id"]][0], []).append(k)
    moved = set()
    filled = set()
    heap = [(-_lv(k), k, 0) for k in empty]
    heapq.heapify(heap)
    max_chain = int(C.YOUTH_MOVE_CHAIN_MAX)
    while heap:
        _nl, k, depth = heapq.heappop(heap)
        if k in filled or k in links:
            continue
        filled.add(k)
        if k not in reqv:
            reqv[k] = req(vy[k[0]][0], k[1])
        t, seat = k
        nat = _mil_nat(vy[t][1]) or vy[t][1]
        rng = _r("youth_mv", salt, year, t, seat)
        pick = None
        if depth < max_chain and rng.random() < C.YOUTH_MOVE_TRY_PROB:
            rq = reqv[k]
            lvk = _lv(k)
            cands = []
            for ck in cur_by_nat.get(nat, ()):
                lk = links.get(ck)
                if lk is None or lk["manager_id"] in moved or ck == k:
                    continue
                if year - lk["start_year"] < C.YOUTH_TITLE_MIN_YEARS or _lv(ck) >= lvk:
                    continue
                gap = AC.coach_gap(nat_of[lk["manager_id"]][1], rq)
                if abs(gap) > C.ASSISTANT_FREE_MAX_GAP:
                    continue
                cands.append((ck, lk, gap))
            if cands:
                cands.sort(key=lambda x: x[0])
                ws = [max(0.02, math.exp(-0.5 * (g / C.ASSISTANT_PICK_SIGMA) ** 2)) for _c, _l, g in cands]
                u = rng.random() * sum(ws)
                pick = cands[-1]
                for x, w in zip(cands, ws):
                    u -= w
                    if u <= 0:
                        pick = x
                        break
        if pick is None:
            fill_one(k)
            continue
        ck, lk, _g = pick
        mid = lk["manager_id"]
        if mid in moved:
            st["move_twice"] += 1
        if _lv(ck) >= _lv(k):
            st["move_down"] += 1
        moved.add(mid)
        _close(conn, year, [(lk["link_id"], "moved")])
        _open(conn, year, [(mid, k, _seat_title(k, vy, aff), _lv(k), "moved")])
        del links[ck]
        links[k] = {"link_id": None, "manager_id": mid, "title": _seat_title(k, vy, aff), "start_year": year}
        st["moves"] += 1
        st["chain_moves"] += 1 if depth > 0 else 0
        st["chain_max"] = max(st["chain_max"], depth + 1)
        heapq.heappush(heap, (-_lv(ck), ck, depth + 1))