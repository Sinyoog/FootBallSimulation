"""assistant_coach.py — 수석코치 [2026-12 신설 — 수석코치 2단계(생성·승격), 신민용 확정]

[무엇] 감독 아래 수석코치 한 명(클럽 · 성인 대표팀 · U-23 대표팀). 사람은 managers 표에 있고
(status 'assistant' 현직 · 'asst_free' 무직 · 'asst_retired' 은퇴, 감독과 같은 MG 코드), 재임은
team_assistants 표에 있다(database.py 주석). 감독이 되면 같은 행의 status만 바뀐다 — ID·from_player_id·
국적·나이·감독 능력·전술 성향·관리 성향이 그대로 이어진다.

[수석인 동안은 아무 효과가 없다] 감독 능력(숨김)·전술 3축·관리 성향은 생성 때 받아 두지만 경기·성장에
쓰이지 않고(manager_ability 성장·감쇠에서 빠짐), 코치 능력(assistant_ability)은 어느 자리에 가는지
고를 때만 쓴다.

[언제 도는가] 연도 전환 한 번.
  · 감독 시장 안(ai_lifecycle._manager_turnover_run) — MarketCtx
      ⑧ 공석: 기존 순서(현직 이직 → 무직) 그대로. 시장이 신인 자리로 정한 공석에서만(A안) 그 팀 수석
      내부 승격 판정(근무 2년 이상 · 감독 능력 vs 자리 요구 능력 · 명문 배율) → 안 되면 수석 출신 60 /
      은퇴 선수 직행 40(다른 팀 수석은 감독 능력이 자리 요구치 ±10 안만 — C안).
  · 감독 시장 뒤(ai_lifecycle.run_ai_offseason) — offseason_pass
      ① 감독이 된 수석의 수석 재임 닫기 ② 감독이 바뀐 자리의 수석 정리(동행 50% → 없으면 유지 40 /
      교체 60) ③ 은퇴(감독 나이 곡선 · 장기 무직) ④ 빈 수석 자리 채우기(무직 수석 50 / 신규 50 — B안,
      무직 후보가 없으면 신규. 시작 비선출 수석(asst_seed)은 재취업 후보 아님 — D안. 신규: 선출 65 /
      비선출 35, 선출은 수석용 선수 시절 비율).
  · 대표팀·U-23 감독은 대회 평가 때(연중) 바뀐다 — 그 자리의 수석 정리·충원은 그해 연도 전환에 한다.
    대표팀 수석의 내부 승격은 이번 단계에 없다(대표팀 감독 시장은 손대지 않음).

[결정성] 전역 random을 쓰지 않는다 — (태그, salt, 연도, 대상)에서 파생한 random.Random만.
"""
import math
import random
import zlib

import constants as C

STATUSES = ("assistant", "asst_free", "asst_retired")
LAST_STATS = {}


def enabled():
    return bool(getattr(C, "ASSISTANT_COACH_ENABLED", False))


def _r(tag, salt, *key):
    return random.Random(zlib.crc32((tag + ":" + str(salt) + ":" + ":".join(map(str, key))).encode("utf-8")))


def _clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def _weighted(rng, items, weights):
    u = rng.random() * sum(weights)
    for it, w in zip(items, weights):
        u -= w
        if u <= 0:
            return it
    return items[-1]


def _closeness(v, target, sigma):
    return max(0.02, math.exp(-0.5 * ((float(v) - float(target)) / float(sigma)) ** 2))


def _has_table(conn, name):
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


# ── 능력 생성 ────────────────────────────────────────────────────────
def _squeeze(x, top, k):
    return top + (x - top) * k if x > top else x


def coach_center(req):
    """[2026-12-18 ① B2] 그 자리의 기대 코치 능력 — 요구 능력 72 이하는 그대로, 넘는 부분은 0.6배.
    무직 수석 재취업 판정도 이 값과 비교한다."""
    r = float(req)
    p = C.ASSISTANT_COACH_B2_PIVOT
    return r if r <= p else p + (r - p) * C.ASSISTANT_COACH_B2_SLOPE


def coach_gap(aa, req):
    """무직 수석의 코치 능력과 그 자리 기대 코치 능력의 거리."""
    return float(aa) - coach_center(req)


def _make_abilities(rng, req, age, coach_req=None, crng=None, coach_z=None):
    """감독 능력(숨김) = 자리 요구 능력 기준 + 개인 편차 + 드문 재능 꼬리(신인 감독과 같은 표),
    잠재력 = 신인 감독 잠재력 식, 코치 능력 = 기대 코치 능력 기준 별도 추첨.
    [2026-12-18 ①② B2 채택] 코치 능력 = N(기대 코치 능력, B2_SD) + 재능 꼬리, 88 초과 절반(코치 전용 난수 crng).
    rng에서는 예전 코치 능력 난수를 그대로 한 번 뽑아 버린다 — 감독 능력·잠재력과 그 뒤 난수가 예전과 같다.
    coach_req = 코치 능력 기준(U-23 수석만 다름), crng가 없으면(외부 호출) rng에서 이어 뽑는다.
    [2026-12-20 가문] coach_z(가문 지도자의 지휘 재능)가 있으면 두 재능 꼬리 추첨만 그 재능의 상위 확률로 정한다
    (유스 감독 가문 경로와 같은 방식 — family.core.pick_tier_family). 없으면 예전과 같다."""
    from manager import manager_ability as mab
    lo, hi = C.MANAGER_ROOKIE_ABILITY_RANGE
    v = float(req) + rng.gauss(0.0, C.ASSISTANT_MGR_ABILITY_SD)
    if coach_z is None:
        t = mab._pick_tier(rng, C.MANAGER_ROOKIE_TALENT_TIERS)
    else:
        from family.core import pick_tier_family
        t = pick_tier_family(rng, C.MANAGER_ROOKIE_TALENT_TIERS, coach_z)
    if t is not None:
        v += t
    ab = int(max(lo, min(hi, round(v))))
    pot = mab._rookie_potential(rng, ab, age)
    cq = float(req if coach_req is None else coach_req)
    rng.gauss(cq, C.ASSISTANT_ABILITY_SD)             # 예전 코치 능력 난수 — 소비량을 예전과 같게(값은 안 씀)
    cr = crng if crng is not None else rng
    raw = cr.gauss(coach_center(cq), C.ASSISTANT_COACH_B2_SD)
    if coach_z is None:
        t2 = mab._pick_tier(cr, C.MANAGER_ROOKIE_TALENT_TIERS)
    else:
        from family.core import pick_tier_family
        t2 = pick_tier_family(cr, C.MANAGER_ROOKIE_TALENT_TIERS, coach_z)
    if t2 is not None:
        raw += t2
    raw = _squeeze(raw, *C.ASSISTANT_COACH_B2_TOP)
    aa = int(_clamp(round(raw), C.MANAGER_ABILITY_MIN, C.MANAGER_ABILITY_MAX))
    return ab, pot, aa


# ── 자리 ────────────────────────────────────────────────────────────
def _seats(conn):
    """감독이 있는 자리 → {(kind, key): dict(country, nat, manager_id, job_level, start_year)}."""
    from military_service import manager_nationality_for as _mil_nat
    out = {}
    for r in conn.execute(
            """SELECT tm.team_id, tm.manager_id, COALESCE(tm.job_level, 0), tm.start_year, cn.name
               FROM team_managers tm JOIN teams t ON t.id = tm.team_id
               LEFT JOIN countries cn ON cn.id = t.country_id
               WHERE tm.end_year IS NULL AND COALESCE(tm.job_kind,'club')='club'"""):
        country = r[4] or ""
        out[("club", int(r[0]))] = {"country": country, "nat": _mil_nat(country) or country,
                                     "manager_id": int(r[1]), "job_level": float(r[2] or 0),
                                     "start_year": r[3]}
    for kind, tbl in (("nation", "national_team_managers"), ("u23", "oly_team_managers")):
        if not _has_table(conn, tbl):
            continue
        for r in conn.execute(
                f"""SELECT n.country_id, n.manager_id, COALESCE(n.job_level, 0), n.start_year, c.name
                    FROM {tbl} n JOIN countries c ON c.id = n.country_id
                    WHERE n.end_year IS NULL"""):
            out[(kind, int(r[0]))] = {"country": r[4] or "", "nat": r[4] or "",
                                      "manager_id": int(r[1]), "job_level": float(r[2] or 0),
                                      "start_year": r[3]}
    return out


def _seat_key_of_link(r):
    kind = r["job_kind"] or "club"
    return (kind, int(r["team_id"] if kind == "club" else r["country_id"]))


def _open_links(conn):
    """현직 수석 재임 → {(kind, key): dict(link_id, manager_id, start_year)}."""
    out = {}
    for r in conn.execute(
            """SELECT id, manager_id, job_kind, team_id, country_id, start_year, under_manager_id
               FROM team_assistants WHERE end_year IS NULL ORDER BY id"""):
        out[_seat_key_of_link(r)] = {"link_id": int(r["id"]), "manager_id": int(r["manager_id"]),
                                     "start_year": int(r["start_year"] or 0),
                                     "under": int(r["under_manager_id"]) if r["under_manager_id"] else None}
    return out


class _Req:
    """자리 요구 능력(감독 시장 JobAbility와 같은 눈금 — 팀 상위 11명 OVR / 국적 베스트11)."""

    def __init__(self, conn):
        from manager import manager_ability as mab
        self.ja = mab.JobAbility(conn)

    def __call__(self, seat_key, seat):
        kind, key = seat_key
        if kind == "club":
            return float(self.ja.club(key, seat.get("job_level")))
        return float(self.ja.nation(seat.get("country") or ""))

    def coach(self, seat_key, seat):
        """[2026-12-18 ②] 코치 능력 기준 — U-23 수석만 U-23 감독 자리 수준(OVR 눈금), 나머지는 위와 같다.
        숨김 감독 능력은 계속 __call__ 값을 쓴다(③ 범위 밖)."""
        if seat_key[0] == "u23":
            from competition.oly_manager import job_level as _oly_lv
            return float(self.ja._lv2ovr(_oly_lv(seat.get("country") or "")))
        return self(seat_key, seat)


def _crng(salt, year, seat_key):
    return _r("asst_coach", salt, year, seat_key[0], seat_key[1])


# ── 새 수석 만들기 (묶음) ──────────────────────────────────────────────
def _insert_new(conn, year, specs):
    """specs: [{seat_key, seat, row(9-튜플), ab, pot, aa, job_level}] → 새 id 목록(같은 순서)."""
    if not specs:
        return []
    from database import MANAGER_INSERT_SQL, assign_manager_codes
    base = conn.execute("SELECT COALESCE(MAX(id), 0) FROM managers").fetchone()[0]
    conn.executemany(MANAGER_INSERT_SQL, [s["row"] for s in specs])
    assign_manager_codes(conn)
    ids = [int(r[0]) for r in conn.execute(
        "SELECT id FROM managers WHERE id > ? ORDER BY id", (base,)).fetchall()]
    if len(ids) != len(specs):
        raise RuntimeError(f"수석 생성 id 불일치 {len(ids)} != {len(specs)}")
    conn.executemany(
        """UPDATE managers SET status='assistant', contract_until=0, jobless_since=NULL,
                  manager_ability=?, manager_potential=?, assistant_ability=? WHERE id=?""",
        [(s["ab"], s["pot"], s["aa"], ids[i]) for i, s in enumerate(specs)])
    _open(conn, year, [(ids[i], s["seat_key"], s["job_level"], s["under"]) for i, s in enumerate(specs)])
    return ids


def _open(conn, year, rows):
    """rows: [(manager_id, (kind, key), job_level, 모시는 감독 id)] → 수석 재임 시작."""
    if not rows:
        return
    conn.executemany(
        """INSERT INTO team_assistants(manager_id, job_kind, team_id, country_id, start_year,
                                       end_year, end_reason, job_level, under_manager_id)
           VALUES(?,?,?,?,?,NULL,'',?,?)""",
        [(mid, k[0], k[1] if k[0] == "club" else None, None if k[0] == "club" else k[1],
          year, lv, under) for mid, k, lv, under in rows])


def _close(conn, year, rows):
    """rows: [(link_id, reason)]"""
    if rows:
        conn.executemany("UPDATE team_assistants SET end_year=?, end_reason=? WHERE id=?",
                         [(year, why, lid) for lid, why in rows])


# ── 시작 수석 (새 세계 · 수석이 없는 기존 세이브 1회) ───────────────────
def seed_if_needed(conn, year, verbose=False):
    """감독이 있는 모든 자리에 비선출 수석을 하나씩. 수석 재임 기록이 하나라도 있으면 아무것도 안 한다."""
    if not enabled() or not _has_table(conn, "team_assistants"):
        return 0
    if conn.execute("SELECT 1 FROM team_assistants LIMIT 1").fetchone():
        return 0
    from database import build_manager_row, get_world_salt
    salt = get_world_salt()
    seats = _seats(conn)
    if not seats:
        return 0
    req = _Req(conn)
    specs = []
    for sk in sorted(seats):
        seat = seats[sk]
        rng = _r("asst_seed", salt, year, sk[0], sk[1])
        row = build_manager_row(rng, seat["nat"], year, age_range=tuple(C.ASSISTANT_SEED_AGE))
        age = int(year) - int(row[2])
        ab, pot, aa = _make_abilities(rng, req(sk, seat), age, req.coach(sk, seat), _crng(salt, year, sk))
        specs.append({"seat_key": sk, "row": row, "ab": ab, "pot": pot, "aa": aa,
                      "job_level": seat["job_level"], "under": seat["manager_id"]})
    ids = _insert_new(conn, year, specs)
    conn.executemany("UPDATE managers SET asst_seed=1 WHERE id=?", [(i,) for i in ids])
    if verbose:
        print(f"[수석코치] 시작 수석 {len(specs)}명 생성(비선출)")
    return len(specs)


# ── 감독 시장 안: 내부 승격 · 수석 출신 신인 감독 ──────────────────────────
class MarketCtx:
    """클럽 감독 시장 한 번 동안 쓰는 수석 정보(읽기 전용 + 이번 시장에서 감독이 된 수석 집합)."""

    def __init__(self, conn, year, salt):
        self.year = int(year)
        self.salt = salt
        self.taken = set()
        self.club_seat = {}         # team_id -> (aid, start_year)
        self.info = {}              # aid -> (manager_ability, nationality, own club team_id or None)
        self.by_nat = {}            # nationality -> [aid] (현직 + 무직, id순)
        self.stats = {"promoted": 0, "promo_checked": 0, "hired_elsewhere": 0,
                      "direct_explayer": 0, "rookie_np_fallback": 0}
        links = {}
        for r in conn.execute(
                """SELECT manager_id, job_kind, team_id, start_year FROM team_assistants
                   WHERE end_year IS NULL"""):
            links[int(r[0])] = r
        for r in conn.execute(
                """SELECT id, nationality, COALESCE(manager_ability,0), status FROM managers
                   WHERE retired=0 AND status IN ('assistant','asst_free') ORDER BY id"""):
            aid = int(r[0])
            lk = links.get(aid)
            own = int(lk[2]) if (lk is not None and (lk[1] or "club") == "club" and lk[2] is not None) else None
            if r[3] == "assistant" and lk is None:
                continue                    # 재임이 없는 현직 표시 — 후보에서 뺀다(방어)
            self.info[aid] = (int(r[2] or 0), r[1] or "", own)
            self.by_nat.setdefault(r[1] or "", []).append(aid)
            if own is not None:
                self.club_seat[own] = (aid, int(lk[3] or 0))
        # [2026-12-18 유스 감독 2단계, 신민용 승인 — 2026-12-19 채택] 유스 감독도 신인 감독 자리 후보 —
        #   Y-A 모구단 유스 감독 → 자기 B·C팀(산하팀) 신인 자리 · Y-B 산하팀 없는 구단의 U-21 감독 → 자기 1군 신인 자리
        #   (둘 다 수석 내부 승격과 같은 판정식 — 2026-12-19 재시도 2부터 수석보다 먼저 심사) · Y-C 현직·무직 유스 감독 → 다른 구단 신인 자리(수석과 같은
        #   후보 풀 — 국적·요구치 ±ASSISTANT_MGR_PICK_MAX_GAP 규칙 그대로, 수석 출신 60 / 은퇴 선수 40 비율도 그대로).
        #   판정에는 유스 감독의 숨김 감독 능력(생성값 그대로)을 쓴다. 무직 유스 감독 중 시작 유스 감독(youth_seed)은 1단계
        #   재취업 규칙처럼 뺀다. 유스 감독 기능(YOUTH_COACH_ENABLED)이 꺼져 있으면 아무것도 넣지 않는다.
        self.youth = set()
        self.youth_by_parent = {}   # 모구단 id -> [(aid, 직함, 재임 시작 연도)]
        self.team_info = {}         # team_id -> (classification_status, parent_team_id)
        self.aff_parents = set()
        self.notes = []             # 측정용 — 신인 자리 임명 출처 [(team_id, 출처, aid 또는 None)]
        from youth import youth_coach as _YC
        self.youth_on = _YC.enabled()   # [2026-12-19 유스 감독 2단계 채택] 유스 감독 기능이 켜져 있으면 항상
        if self.youth_on:
            for r in conn.execute("SELECT id, classification_status, parent_team_id FROM teams"):
                self.team_info[int(r[0])] = (r[1] or "", int(r[2]) if r[2] else None)
                if (r[1] or "") == "AFFILIATE" and r[2]:
                    self.aff_parents.add(int(r[2]))
            for r in conn.execute(
                    """SELECT l.manager_id, l.team_id, l.title, l.start_year, m.nationality, COALESCE(m.manager_ability,0)
                       FROM youth_coach_links l JOIN managers m ON m.id = l.manager_id
                       WHERE l.end_year IS NULL AND m.status='youth' AND m.retired=0 ORDER BY l.manager_id"""):
                aid = int(r[0])
                par = self.team_info.get(int(r[1]), ("", None))[1]
                self.youth.add(aid)
                self.info[aid] = (int(r[5] or 0), r[4] or "", par)
                self.by_nat.setdefault(r[4] or "", []).append(aid)
                if par is not None:
                    self.youth_by_parent.setdefault(par, []).append((aid, r[2] or "", int(r[3] or 0)))
            for r in conn.execute(
                    """SELECT id, nationality, COALESCE(manager_ability,0) FROM managers
                       WHERE retired=0 AND status='youth_free' AND COALESCE(youth_seed,0)=0 ORDER BY id"""):
                aid = int(r[0])
                self.youth.add(aid)
                self.info[aid] = (int(r[2] or 0), r[1] or "", None)
                self.by_nat.setdefault(r[1] or "", []).append(aid)
            self.stats.update({"youth_promo_aff": 0, "youth_promo_main": 0, "youth_promo_checked": 0,
                               "youth_hired_elsewhere": 0})
        # [2026-12-19 가문 5단계] 가문 출신 유스 감독·수석은 만 30세가 되기 전에는 1군 감독이 되지 않는다(가문 출신만 —
        # 일반 AI 규칙 그대로). 가족이 없으면 빈 집합이라 아래 판정·난수가 예전과 같다.
        try:
            from family.core import young_family_managers
            self.fam_young = young_family_managers(conn, self.year)
        except Exception:
            self.fam_young = set()

    def try_promote(self, team_id, req, prestige):
        """그 팀 수석 내부 승격 — 승격하면 수석 manager_id, 아니면 None."""
        got = self.club_seat.get(int(team_id))
        if not got:
            return None
        aid, sy = got
        if aid in self.taken or self.year - sy < C.ASSISTANT_PROMO_MIN_YEARS:
            return None
        if aid in self.fam_young:           # [가문] 30세 전 1군 감독 승격 없음
            return None
        self.stats["promo_checked"] += 1
        ab = self.info[aid][0]
        off, span = C.ASSISTANT_PROMO_FIT
        fit = _clamp((ab - float(req) + off) / span, 0.0, 1.0)
        mults = C.ASSISTANT_PROMO_PRESTIGE_MULT
        p = C.ASSISTANT_PROMO_BASE * fit * mults[int(_clamp(int(prestige or 0), 0, len(mults) - 1))]
        if p > 0 and _r("asst_promo", self.salt, self.year, team_id).random() < p:
            self.taken.add(aid)
            self.stats["promoted"] += 1
            return aid
        return None

    def try_youth_promote(self, team_id, req, prestige):
        """[2026-12-19 채택] Y-A·Y-B 유스 감독 내부 승격 — 신인 감독 자리에서 수석 내부 승격보다 먼저 심사한다(ai_lifecycle) — 승격하면 그 유스 감독 manager_id, 아니면 None.
        Y-A: 공석이 산하팀(B·C팀)이면 모구단 유스 감독 전원(직함 무관). Y-B: 공석이 산하팀 없는 구단 1군이면 그 구단 U-21 감독.
        조건·확률은 수석 내부 승격(try_promote)과 같은 식 — 지금 유스 자리 ASSISTANT_PROMO_MIN_YEARS년 이상, 감독 능력 vs
        요구 능력 적합도 × 명문 배율. 후보가 여럿이면 감독 능력이 가장 높은 사람 한 명만 판정한다."""
        if not self.youth_on:
            return None
        cs, par = self.team_info.get(int(team_id), ("", None))
        if cs == "AFFILIATE" and par is not None:
            kind, cands = "aff", self.youth_by_parent.get(par, ())
        elif cs != "AFFILIATE" and int(team_id) not in self.aff_parents:
            kind, cands = "main", [x for x in self.youth_by_parent.get(int(team_id), ()) if x[1] == "U-21"]
        else:
            return None
        cands = [x for x in cands if x[0] not in self.taken and self.year - x[2] >= C.ASSISTANT_PROMO_MIN_YEARS]
        if self.fam_young:                  # [가문] 30세 전 1군 감독 승격 없음(가족이 없으면 목록 그대로)
            cands = [x for x in cands if x[0] not in self.fam_young]
        if not cands:
            return None
        aid = max(cands, key=lambda x: (self.info[x[0]][0], -x[0]))[0]
        self.stats["youth_promo_checked"] += 1
        off, span = C.ASSISTANT_PROMO_FIT
        fit = _clamp((self.info[aid][0] - float(req) + off) / span, 0.0, 1.0)
        mults = C.ASSISTANT_PROMO_PRESTIGE_MULT
        p = C.ASSISTANT_PROMO_BASE * fit * mults[int(_clamp(int(prestige or 0), 0, len(mults) - 1))]
        if p > 0 and _r("youth_promo_mgr", self.salt, self.year, team_id).random() < p:
            self.taken.add(aid)
            self.stats["youth_promo_" + kind] += 1
            return aid
        return None

    def note(self, team_id, source, aid=None):
        """측정용 기록만(판정·난수 무관)."""
        if self.youth_on:
            self.notes.append((int(team_id), source, aid))

    def route_is_assistant(self, team_id):
        return _r("asst_route", self.salt, self.year, team_id).random() < C.ASSISTANT_ROOKIE_SHARE

    def take_for_manager(self, nationality, req, exclude_team):
        """다른 팀 현직 수석·무직 수석 중 그 국적에서 감독 능력이 자리 요구치에 가까울수록 잘 뽑힌다."""
        # [C안 확정] 감독 능력이 자리 요구치 ±ASSISTANT_MGR_PICK_MAX_GAP 안인 수석만(바닥 가중 없음) —
        # 빅클럽 수석이 하위 신인 자리로 감독 데뷔하지 않는다. 없으면 None → 은퇴 선수 직행으로.
        gap = C.ASSISTANT_MGR_PICK_MAX_GAP
        cands = [a for a in self.by_nat.get(nationality or "", ())
                 if a not in self.taken and self.info[a][2] != exclude_team
                 and abs(self.info[a][0] - float(req)) <= gap and a not in self.fam_young]
        if not cands:
            return None
        ws = [math.exp(-0.5 * ((self.info[a][0] - float(req)) / C.ASSISTANT_PICK_SIGMA) ** 2) for a in cands]
        aid = _weighted(_r("asst_take", self.salt, self.year, exclude_team), cands, ws)
        self.taken.add(aid)
        self.stats["youth_hired_elsewhere" if aid in self.youth else "hired_elsewhere"] += 1
        self.stats["hired_max_gap10x"] = max(self.stats.get("hired_max_gap10x", 0),
                                             int(round(abs(self.info[aid][0] - float(req)) * 10)))
        return aid


# ── 감독 시장 뒤: 정리 · 은퇴 · 충원 ────────────────────────────────────
def offseason_pass(conn, year, verbose=False):
    """감독 시장(클럽)이 끝난 뒤 한 번. 반환: 통계 dict."""
    st = {"closed_promoted": 0, "closed_hired": 0, "followed": 0, "kept": 0, "replaced": 0,
          "retired": 0, "refill_free": 0, "new_explayer": 0, "new_nonplayer": 0, "seeded": 0}
    LAST_STATS.clear()
    if not enabled() or not _has_table(conn, "team_assistants"):
        return st
    year = int(year)
    from database import build_manager_row, get_world_salt
    salt = get_world_salt()
    try:                                              # [2026-12-20 가문] 이번 오프시즌 나라별 가문 상한(수석 + 유스 합산) 새로
        from family.core import coach_cap_reset
        coach_cap_reset(year)
    except Exception:
        pass
    st["seeded"] = seed_if_needed(conn, year)
    seats = _seats(conn)

    # ① 감독이 된 수석 — 수석 재임 닫기
    mstat = {int(r[0]): (r[1] or "") for r in conn.execute(
        """SELECT m.id, m.status FROM team_assistants a JOIN managers m ON m.id = a.manager_id
           WHERE a.end_year IS NULL""")}
    links = _open_links(conn)
    promoted_at = {}                     # seat_key -> manager_id (자기 팀 승격)
    closes = []
    for sk, lk in list(links.items()):
        s = mstat.get(lk["manager_id"], "")
        if s == "assistant":
            continue
        own = seats.get(sk)
        if own and own["manager_id"] == lk["manager_id"]:
            closes.append((lk["link_id"], "promoted"))
            promoted_at[sk] = lk["manager_id"]
            st["closed_promoted"] += 1
        else:
            closes.append((lk["link_id"], "hired_manager"))
            st["closed_hired"] += 1
        del links[sk]
    _close(conn, year, closes)

    # ② 감독이 바뀐 자리(수석이 모시는 감독 ≠ 자리의 현직 감독) — 동행(떠나는 쪽 50%: 새 감독을 모시던
    #    수석이 다른 자리에 있으면) → 따라온 수석이 없으면 기존 수석 유지 40 / 교체 60. 연도와 무관하게
    #    "모시는 감독"으로 판정하므로 시작 세계·연중 대표팀 교체도 같은 규칙이다.
    changed = sorted(sk for sk, lk in links.items()
                     if sk in seats and lk["under"] != seats[sk]["manager_id"])
    # 감독이 새로 온 자리 전체(수석이 비어 있는 자리 포함 — 동행 도착지가 될 수 있다)
    dests = sorted(set(changed) | {sk for sk in seats if sk not in links and sk not in promoted_at})
    serving = {}                         # 감독 id -> [(수석 자리, link)] (그 감독을 모시던 수석)
    for sk, lk in links.items():
        if lk["under"] is not None:
            serving.setdefault(lk["under"], []).append((sk, lk))
    follow_to = {}                       # 도착 자리 -> (수석 id, 떠나는 자리)
    leaving = set()
    for dk in dests:
        mid = seats[dk]["manager_id"]
        for sk, lk in sorted(serving.get(mid, ())):
            if sk == dk or lk["manager_id"] in leaving:
                continue
            if _r("asst_follow", salt, year, mid).random() < C.ASSISTANT_FOLLOW_PROB:
                follow_to[dk] = (lk["manager_id"], sk)
                leaving.add(lk["manager_id"])
            break                        # 모시던 수석은 한 명 — 첫 자리만 판정
    closes, opens, freed, keep_upd = [], [], [], []
    for dk in changed:
        cur = links[dk]
        if cur["manager_id"] in leaving:
            continue                     # 자기 감독을 따라 떠난다 — 아래에서 닫음
        if dk in follow_to:
            closes.append((cur["link_id"], "replaced"))
            freed.append(cur["manager_id"])
            st["replaced"] += 1
        elif _r("asst_keep", salt, year, dk[0], dk[1]).random() < C.ASSISTANT_KEEP_PROB:
            keep_upd.append((seats[dk]["manager_id"], cur["link_id"]))
            st["kept"] += 1
        else:
            closes.append((cur["link_id"], "replaced"))
            freed.append(cur["manager_id"])
            st["replaced"] += 1
    for dk, (aid, sk) in sorted(follow_to.items()):
        closes.append((links[sk]["link_id"], "followed"))
        opens.append((aid, dk, seats[dk]["job_level"], seats[dk]["manager_id"]))
        st["followed"] += 1
    _close(conn, year, closes)
    if freed:
        conn.executemany("UPDATE managers SET status='asst_free', jobless_since=? WHERE id=?",
                         [(year, a) for a in freed])
    if keep_upd:
        conn.executemany("UPDATE team_assistants SET under_manager_id=? WHERE id=?", keep_upd)
    _open(conn, year, opens)

    # ③ 은퇴 — 감독과 같은 나이 곡선 · 장기 무직(선출/비선출 구분 없음)
    links = _open_links(conn)
    link_of = {lk["manager_id"]: lk["link_id"] for lk in links.values()}
    rets, closes = [], []
    for r in conn.execute(
            """SELECT id, birth_year, status, jobless_since FROM managers
               WHERE retired=0 AND status IN ('assistant','asst_free') ORDER BY id"""):
        aid = int(r[0])
        age = year - int(r[1] or year)
        p = C.manager_retire_prob(age)
        if r[2] == "asst_free" and r[3]:
            jl = year - int(r[3])
            if jl >= C.MANAGER_RETIRE_JOBLESS_YEARS:
                p = max(p, (jl - C.MANAGER_RETIRE_JOBLESS_YEARS + 1) * C.MANAGER_RETIRE_JOBLESS_SLOPE)
        if p > 0 and _r("asst_ret", salt, year, aid).random() < p:
            rets.append(aid)
            if aid in link_of:
                closes.append((link_of[aid], "retired"))
    _close(conn, year, closes)
    if rets:
        conn.executemany("UPDATE managers SET retired=1, status='asst_retired', retired_year=? WHERE id=?",
                         [(year, a) for a in rets])
    st["retired"] = len(rets)

    # ④ 빈 수석 자리 채우기 — 무직 수석(같은 국적, 코치 능력이 자리에 맞는 사람) → 신규
    links = _open_links(conn)
    empty = [sk for sk in seats if sk not in links]
    if empty:
        req = _Req(conn)
        reqv = {sk: req(sk, seats[sk]) for sk in empty}
        coachv = {sk: req.coach(sk, seats[sk]) for sk in empty}
        empty.sort(key=lambda sk: (-reqv[sk], sk))
        free_by_nat = {}
        for r in conn.execute(
                """SELECT id, nationality, COALESCE(assistant_ability,0) FROM managers
                   WHERE retired=0 AND status='asst_free' AND COALESCE(asst_seed,0)=0 ORDER BY id"""):
            free_by_nat.setdefault(r[1] or "", []).append((int(r[0]), int(r[2] or 0)))
        # [2026-12-18 유스 감독 2단계 Y-D, 신민용 승인 — 재시도 1회차 수정, 2026-12-19 채택] "무직 수석" 몫(ASSISTANT_FREE_REFILL_SHARE) 안에서,
        # 유스 감독은 **자기 모구단의 클럽 수석 빈자리에만** 후보로 더한다(같은 국적 · 코치 능력 ±ASSISTANT_FREE_MAX_GAP · 요구치에
        # 가까울수록 잘 뽑힘 — 다른 후보와 같은 규칙·같은 값). 처음 안(같은 국적 유스 감독 전원)은 무직 50% 몫을 거의 다 차지해
        # 불합격(3시즌 스모크). 후보: 현직 유스 감독(지금 유스팀의 모구단) · 시작 유스 감독이 아닌 무직 유스 감독(마지막 유스팀의
        # 모구단). 한 사람은 한 자리 후보로만 쓰인다(뽑히면 목록에서 빠짐). 현직이 뽑히면 상태가 'assistant'로 바뀌고 유스 재임은
        # 바로 뒤 유스 감독 처리(youth_coach ⓪)가 닫는다 — 그 유스 빈자리는 같은 오프시즌 유스 시장에서 채운다.
        from youth import youth_coach as _YC
        _yd = set()
        _y_home = {}     # 모구단 id -> [(id, 코치 능력, 국적)]
        if _YC.enabled():   # [2026-12-19 2단계 채택 — 스위치 제거]
            _par = {int(r[0]): r[1] for r in conn.execute(
                "SELECT id, parent_team_id FROM teams WHERE classification_status='VIRTUAL_YOUTH'")}
            _last = {}
            for r in conn.execute(
                    """SELECT l.manager_id, l.team_id, COALESCE(m.assistant_ability,0), m.nationality, m.status
                       FROM youth_coach_links l JOIN managers m ON m.id = l.manager_id
                       WHERE m.retired=0 AND (m.status='youth' AND l.end_year IS NULL
                             OR m.status='youth_free' AND COALESCE(m.youth_seed,0)=0)
                       ORDER BY l.manager_id, l.start_year, l.id"""):
                _last[int(r[0])] = (r[1], int(r[2] or 0), r[3] or "")     # 무직은 마지막(가장 늦은) 유스 재임
            for aid, (vt, aa, nat) in sorted(_last.items()):
                home = _par.get(int(vt))
                if home:
                    _y_home.setdefault(int(home), []).append((aid, aa, nat))
                    _yd.add(aid)
            st["refill_youth"] = 0
        reuse, specs = [], []
        xp_pool = None
        fam_taken = set()
        import ai_lifecycle as AL
        for sk in empty:
            seat = seats[sk]
            rq = reqv[sk]
            nat = seat["nat"]
            rng = _r("asst_fill", salt, year, sk[0], sk[1])
            # [B안 확정] 무직 수석은 절반만 — 나머지는 신규 진입(비선출 시작 수석이 오래 순환하지 않게).
            use_free = rng.random() < C.ASSISTANT_FREE_REFILL_SHARE
            # [2026-12-18 ①] 코치 능력과 "그 자리의 기대 코치 능력"의 거리(coach_gap).
            cq = coachv[sk]
            fl = ([x for x in free_by_nat.get(nat, ()) if abs(coach_gap(x[1], cq)) <= C.ASSISTANT_FREE_MAX_GAP]
                  if use_free else [])
            if use_free and _y_home and sk[0] == "club":   # [Y-D] 자기 모구단 유스 감독만 더한다
                fl += [(a_, aa_) for a_, aa_, n_ in _y_home.get(int(sk[1]), ())
                       if n_ == nat and abs(coach_gap(aa_, cq)) <= C.ASSISTANT_FREE_MAX_GAP]
            if fl:
                pick = _weighted(rng, fl, [_closeness(coach_gap(x[1], cq), 0.0, C.ASSISTANT_PICK_SIGMA)
                                           for x in fl])
                if pick[0] in _yd:
                    _y_home[int(sk[1])] = [x for x in _y_home.get(int(sk[1]), ()) if x[0] != pick[0]]
                else:
                    free_by_nat[nat].remove(pick)
                reuse.append((pick[0], sk, seat["job_level"], seat["manager_id"]))
                st["refill_youth" if pick[0] in _yd else "refill_free"] += 1
                continue
            row = build_manager_row(rng, nat, year,
                                    age_range=(C.MANAGER_ROOKIE_AGE_MIN, C.MANAGER_ROOKIE_AGE_MAX))
            nonplayer = True
            if rng.random() < C.ASSISTANT_NEW_EXPLAYER_SHARE:
                if xp_pool is None:
                    xp_pool = AL._explayer_pool(conn, year)
                xp = AL._take_explayer(xp_pool, nat, rng, target=rq, share=1.0,
                                       mix=C.ASSISTANT_EXPLAYER_LEVEL_MIX)
                if xp is not None:
                    row = (row[0], row[1], xp[1], row[3], xp[0]) + tuple(row[5:])
                    st["new_explayer"] += 1
                    nonplayer = False
                else:
                    st["new_nonplayer"] += 1
            else:
                st["new_nonplayer"] += 1
            # [2026-12-20 가문 — 신민용 확정] 비선출 신규가 생길 클럽 수석 자리에 그 나라 가문 지도자 대기자(28세 이상 ·
            # 재능에 맞는 자리 · 나라별 유스 + 수석 합산 절반 상한)가 있으면 그 사람이 대신 들어간다(1:1 — 수석 수·자리 순서·
            # 게임 난수 그대로, 출생 연도·재능 꼬리만 그 사람 것). 대표팀·U-23 수석 자리는 가문이 받지 않고 합계에만 센다.
            fam = None
            if nonplayer:
                try:
                    from family import core as _FAM
                    if sk[0] == "club":
                        fam = _FAM.take_assistant_coach(conn, nat, year, fam_taken, cq)
                    else:
                        _FAM.count_coach_slot(nat, year, conn)   # [2026-12-20] 3년 누적 기록
                except Exception:
                    fam = None
                if fam is not None:
                    fam_taken.add(fam["id"])
                    row = (row[0], row[1], int(fam["birth_year"])) + tuple(row[3:])
                    st["new_family"] = st.get("new_family", 0) + 1
            age = year - int(row[2])
            ab, pot, aa = _make_abilities(rng, rq, age, cq, _crng(salt, year, sk),
                                          coach_z=(fam.get("coach_z") or 0.0) if fam is not None else None)
            specs.append({"seat_key": sk, "row": row, "ab": ab, "pot": pot, "aa": aa,
                          "job_level": seat["job_level"], "under": seat["manager_id"], "family": fam})
        if reuse:
            conn.executemany("UPDATE managers SET status='assistant', jobless_since=NULL WHERE id=?",
                             [(a,) for a, _k, _l, _u in reuse])
            _open(conn, year, reuse)
        _new_ids = _insert_new(conn, year, specs)
        _fam_pairs = [(s["family"], _new_ids[i]) for i, s in enumerate(specs) if s.get("family") is not None]
        if _fam_pairs:
            from family.core import link_new_coaches
            link_new_coaches(conn, year, _fam_pairs)
    LAST_STATS.update(st)
    if verbose:
        print(f"[수석코치] {year}: " + " ".join(f"{k}={v}" for k, v in st.items()))
    return st