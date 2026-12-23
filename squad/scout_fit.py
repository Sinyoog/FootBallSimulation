"""[2026-12-04 신설, 신민용 확정 — 명문팀 스카우팅·잠재력 발굴 양측 전력 보호(③단계 설계안)]

명문팀 스카우팅(ai_lifecycle._prestige_scouting)·잠재력 발굴(_prestige_potential_scouting)이 함께 쓰는
"선발 전력 기준" 판정 모음. 거래 경로·후보 범위·이적료·연봉은 각 함수가 그대로 정하고, 이 모듈은
아래 판정만 한다.

  · 선발 11명 — 게임과 같은 경로(_snapshot_season_positions와 같은 후보 구성 → team_plan.club_fill_slots,
    부포 부착 포함). 부포·포지션 거리 감점이 실제 배치에 그대로 반영된다.
  · 취약 칸 — 선발 11칸의 실제 배치 값(formation_logic._slot_value, 감점 반영)이 11칸 평균보다
    SCOUT_FIT_NEED_GAP 이상 낮은 칸 중 가장 약한 3칸(포지션 다양성은 강제하지 않는다).
  · 사는 팀 실효성(명문팀 스카우팅만) — 영입 후 실제 선발 진입, 들어간 칸(같은 이름 칸 묶음)에 취약 칸이 있고,
    그 묶음의 가장 약한 기존 주전 OVR + SCOUT_FIT_MIN_UP 이상, 선발 평균 상승, 이번 단계에서 이미 데려온 선수 선발 유지.
  · 파는 팀 보호(두 경로) — 이번 단계 시작 시점 대비 선발 평균 하락 < SCOUT_FIT_SELL_DROP_MAX,
    주전을 내주는 맞교환이면 받는 선수가 선발에 들어갈 것, 이번 단계에서 선발 조건으로 받은 선수 선발 유지.
    이적료만 받는 거래도 같은 하락 상한만 본다(다른 선수가 선발로 올라와 손실이 작으면 허용).
  · 반복 거래·원소속팀 복귀 — 최근 SCOUT_FIT_NO_RETURN_Y년(올해 포함) 안에 스카우팅·잠재력 발굴·GK 교환으로
    거래한 두 팀은 다시 거래하지 않고, 선수는 최근 그 기간 안에 있었던 팀으로 가지 않는다.
  · [2026-12-05 신민용 확정 — 10시즌 A 위반(유벤투스 CAM 보강 CM 93 → 같은 단계 CM 95 판매 뒤 CM으로 이동) 수정]
    목표 칸 보호 — 선발 조건으로 들어온 선수(스카우팅 영입·주전을 내준 맞교환에서 받은 선수)는 들어간 칸 묶음 이름을
    "목표 칸"으로 오프시즌 공유 기록(_SEASON)에 남긴다. 이후 그 팀의 판매(스카우팅·잠재력 발굴 두 경로)·영입은
    실제 배치 함수(제약 없음) 결과에서 그 선수가 목표 칸 묶음에 그대로 있을 때만 허용한다.
    누적 판매 손실 — 판매팀 기준 선수단 = 현재 선수단 + 이번 오프시즌(두 경로) 그 팀이 판 선수 전부 복원,
    거래 후 선수단과의 선발 평균 차이 < SCOUT_FIT_SELL_DROP_MAX (단계 시작 대비 기존 검사와 함께 둘 다 통과).
    기록 생명주기 — 명문팀 스카우팅 시작 때 season_open(새로 만듦) → 잠재력 발굴까지 유지 → season_close(닫음).
    열린 기록은 (연도, DB 파일, 월드 소금)이 같을 때만 쓰고, 아니면 빈 기록(새 게임·불러오기·재진입에 섞이지 않게).
  · [2026-12-05 신민용 확정 — 1시즌 B 불합격(최종 선발 실패 5.45%, 원인 전부 오프시즌 끝 포메이션 재선택) 수정]
    포메이션 재선택 보호 — 잠재력 발굴 끝에서 목표 칸 기록 사본(season_snapshot)을 떠서 run_ai_offseason이 지역 변수로
    _shuffle_formations에 넘긴다. 재검토하는 팀에 보호 대상이 있으면 FormGuard가 보호 선수를 목표 칸 묶음 밖으로 밀어내는
    포메이션을 후보에서 뺀다(점수식·상위 5개·가중 랜덤·난수 소비 그대로, 다 빠지면 현재 포메이션 유지).

난수를 쓰지 않는다(판정만). DB는 읽기만 하고, 거래 반영은 호출부가 commit()으로 메모리 상태만 갱신한다.
"""
import constants as _C
from squad import formation_logic as _fl
from constants import FORMATION_SLOTS
from squad.team_plan import club_fill_slots as _fill
from squad.sub_positions import attach as _subp_attach, get_all as _subp_get_all

MY_ID = -1
TIER1_MAX = 0.03     # "감점 없음 또는 T1(3%)" — POSITION_TIER_PCT[1]

PAIR_TYPES = ("명문팀 스카우팅", "명문팀 스카우팅(반대급부)",
              "잠재력 발굴 스카우팅", "잠재력 발굴 스카우팅(반대급부)",
              "GK 교환 이적", "GK 교환 이적(반대급부)")

# 단계별 탈락 사유 집계(측정 러너가 읽는다 — 판정에는 쓰지 않는다)
LOG = {}

# 오프시즌 공유 기록(명문팀 스카우팅 → 잠재력 발굴). sigs: {팀: {선수: {"label", "start_min", "why"}}},
# sold: {팀: {선수: 판매 직전 선수 dict}}. season_open/season_close 사이에서만 열린다.
_SEASON = {"key": None, "open": False, "sigs": {}, "sold": {}}


def _season_key(year):
    import database as _db
    try:
        salt = _db.get_world_salt()
    except Exception:
        salt = None
    return (int(year), str(getattr(_db, "DB_PATH", "")), salt)


def season_open(year):
    """오프시즌 공유 기록을 새로 만든다(이전 기록은 버린다). 명문팀 스카우팅 시작 때 부른다."""
    _SEASON.update(key=_season_key(year), open=True, sigs={}, sold={})
    return _SEASON


def season_get(year):
    """지금 오프시즌의 열린 기록 — 열려 있지 않거나 연도·DB·월드가 다르면 공유하지 않는 빈 기록."""
    if _SEASON["open"] and _SEASON["key"] == _season_key(year):
        return _SEASON
    return {"key": None, "open": False, "sigs": {}, "sold": {}}


def season_close():
    """잠재력 발굴이 끝나면 닫는다 — 다음 단계·다음 시즌에 기록이 남지 않게."""
    _SEASON.update(key=None, open=False, sigs={}, sold={})


def season_snapshot(year):
    """[2026-12-05 신민용 확정 — 포메이션 재선택 보호] 잠재력 발굴이 끝난 시점의 목표 칸 기록 사본
    {"key": 기록 키, "sigs": {팀: {선수: 목표 칸 이름}}}. 열린 기록이 없거나 키가 다르면 빈 사본(보호 없음).
    호출부(run_ai_offseason)가 지역 변수로만 들고 있다가 _shuffle_formations에 넘기고 끝나면 버린다 — 공유 기록은
    지금처럼 바로 닫는다(사이 단계에 열린 기록이 보이지 않게)."""
    s = season_get(year)
    if not s["open"]:
        return {"key": None, "sigs": {}}
    sigs = {int(t): {int(p): r["label"] for p, r in d.items()} for t, d in s["sigs"].items() if d}
    return {"key": s["key"], "sigs": sigs}


def snapshot_valid(snap, year):
    """사본이 이 오프시즌(연도·DB 파일·월드 소금)의 것이고 보호 대상이 있나 — 아니면 보호 없이 재선택한다."""
    return bool(snap) and bool(snap.get("sigs")) and snap.get("key") is not None and snap["key"] == _season_key(year)


# 포메이션 재선택 보호 집계(측정 러너가 읽는다 — 판정에는 쓰지 않는다). _shuffle_formations 호출마다 새로 시작.
FORM_LOG = {}


def form_log_reset():
    FORM_LOG.clear()
    FORM_LOG.update(teams={}, errors=[])


class FormGuard:
    """[2026-12-05 신민용 확정 — 포메이션 재선택 보호(가)] 오프시즌 끝 포메이션 재선택(_shuffle_formations)에서
    이번 오프시즌 보호 대상 영입 선수(목표 칸 기록이 있는 선수)를 목표 칸 묶음 밖으로 밀어내는 포메이션을 후보에서 뺀다.

      · 배치 — 기록할 때와 같은 경로(FitCtx와 같은 후보 구성 → team_plan.club_fill_slots, 부포·주발 반영, 내 선수 포함).
      · 칸 묶음 — 기록된 칸 이름 그대로(주포지션으로 다시 계산하지 않는다). LM으로 기록된 선수가 LW 칸에 서면 위반.
      · 한 팀 보호 대상이 여럿이면 한 번의 배치에서 전원이 각자 칸 묶음에 있어야 허용.
      · 재선택 직전 현재 포메이션에서 이미 칸 묶음을 벗어난 선수(사이 단계에서 밀려남)·팀을 떠난 선수는 조건에서 빼고 센다.
    난수를 쓰지 않는다. DB는 읽기만 한다."""

    def __init__(self, c, snap):
        self.sigs = (snap or {}).get("sigs") or {}
        self.fit = FitCtx(c, 0, load_recent=False) if self.sigs else None
        if "teams" in FORM_LOG:
            FORM_LOG["sig_teams"] = len(self.sigs)
            FORM_LOG["sig_players"] = sum(len(v) for v in self.sigs.values())

    def has(self, tid):
        return bool(self.sigs.get(tid))

    def allowed(self, tid, cur, base):
        """base(재선택 후보 이름 집합) 중 허용 포메이션 집합과 정보. 조건 대상이 없으면 base 그대로."""
        rec = self.sigs.get(tid) or {}
        fit = self.fit
        pl = fit.players(tid)
        x_cur = fit.xi_form(tid, cur)
        act, pre_off, gone = {}, [], []
        for pid, lab in rec.items():
            if pid not in pl:
                gone.append(pid)
                continue
            k = x_cur.slot_of(pid)
            if k is None or x_cur.slots[k] != lab:
                pre_off.append(pid)
                continue
            act[pid] = lab
        info = {"cur": cur, "n_base": len(base), "act": len(act), "pre_off": pre_off, "gone": gone, "excluded": []}
        if not act:
            return set(base), info
        ok = set()
        for f in sorted(base):
            x = fit.xi_form(tid, f)
            good = True
            for pid, lab in act.items():
                k = x.slot_of(pid)
                if k is None or x.slots[k] != lab:
                    good = False
                    break
            if good:
                ok.add(f)
        info["excluded"] = sorted(set(base) - ok)
        return ok, info


def _log(key, n=1):
    LOG[key] = LOG.get(key, 0) + n


def need_gap():
    return float(getattr(_C, "SCOUT_FIT_NEED_GAP", 2.0))


def min_up():
    return int(getattr(_C, "SCOUT_FIT_MIN_UP", 3))


def try_k():
    return int(getattr(_C, "SCOUT_FIT_TRY_K", 3))


def sell_drop_max():
    return float(getattr(_C, "SCOUT_FIT_SELL_DROP_MAX", 0.5))


def no_return_y():
    return int(getattr(_C, "SCOUT_FIT_NO_RETURN_Y", 3))


def slot_ok_for(pos, subs, slot):
    """등록 포지션 pos(부포 subs)인 선수가 slot 칸에 감점 없이 또는 T1 이내로 설 수 있나."""
    if slot == "GK" or pos == "GK":
        return pos == slot
    if _fl._tier_penalty(pos, slot) <= TIER1_MAX:
        return True
    for s in subs or ():
        if s and s != "GK" and (s == slot or _fl._tier_penalty(s, slot) <= TIER1_MAX):
            return True
    return False


class XI:
    __slots__ = ("slots", "occ", "ids", "avg", "vals")

    def __init__(self, slots, placed):
        self.slots = list(slots)
        self.occ = []       # 칸별 (선수 id, OVR) — 빈 칸은 (None, 0)
        self.vals = []      # 칸별 실제 배치 값(감점 반영) — 빈 칸 0
        for k, pl in enumerate(placed):
            if pl is None:
                self.occ.append((None, 0))
                self.vals.append(0.0)
            else:
                self.occ.append((pl["id"], pl.get("ovr") or 0))
                self.vals.append(_fl._slot_value(pl, self.slots[k]))
        self.ids = {i for i, _ in self.occ if i is not None}
        ov = [o for i, o in self.occ if i is not None]
        self.avg = (sum(ov) / len(ov)) if ov else 0.0

    def slot_of(self, pid):
        for k, (i, _) in enumerate(self.occ):
            if i == pid:
                return k
        return None


class FitCtx:
    """한 번의 단계(함수 호출) 동안 쓰는 팀 선수단·선발 상태. 팀 선수단은 필요할 때 팀 단위로 읽는다."""

    def __init__(self, c, year, load_recent=True, season=None):
        self.c = c
        self.year = year
        # 오프시즌 공유 기록(목표 칸·판매 선수). None이면 이 판정 객체 안에서만 쓰는 빈 기록(판매팀 대체 영입 등).
        self.season = season if season is not None else {"key": None, "open": False, "sigs": {}, "sold": {}}
        self._lazy_recent = not load_recent
        self.form = {r[0]: (r[1] or "4-4-2") for r in c.execute("SELECT id, formation FROM teams").fetchall()}
        self.roster = {}      # tid -> {pid: dict}   (현재 상태)
        self.orig = {}        # tid -> {pid: dict}   (단계 시작 상태)
        self._xi = {}         # tid -> XI (현재 선수단)
        self._xi0 = {}        # tid -> XI (단계 시작)
        self.protect = {}     # tid -> 이번 단계에서 선발 조건으로 들어온 선수 id 집합
        self.me = None
        try:
            r = c.execute("SELECT current_team_id, position, ovr, age, foot, sub_role FROM my_player WHERE id=1").fetchone()
            if r and r[0]:
                self.me = {"id": MY_ID, "team_id": r[0], "position": r[1] or "CM", "ovr": r[2] or 0,
                           "age": r[3], "foot": r[4] or "", "sub_role": r[5] or "",
                           "on_loan_from_team_id": None, "nationality": "", "name": "", "contract_end_year": None}
        except Exception:
            self.me = None
        ny = no_return_y()
        self.pairs = set()
        self.recent = {}
        if not load_recent:
            return
        try:
            for pid, ft, tt, ty in c.execute(
                    "SELECT player_id, from_team_id, to_team_id, transfer_type FROM ai_transfer_log WHERE year>=?",
                    (year - ny,)).fetchall():
                s = self.recent.setdefault(pid, set())
                if ft is not None:
                    s.add(ft)
                if tt is not None:
                    s.add(tt)
                if ty in PAIR_TYPES and ft is not None and tt is not None and ft != tt:
                    self.pairs.add(frozenset((ft, tt)))
        except Exception:
            pass

    # ── 선수단 ───────────────────────────────────────────────────────
    def _load(self, tid):
        if tid in self.roster:
            return
        d = {}
        for r in self.c.execute(
                "SELECT id, team_id, position, ovr, age, foot, sub_role, on_loan_from_team_id, nationality, name, "
                "contract_end_year FROM ai_players WHERE team_id=?", (tid,)).fetchall():
            d[r[0]] = {"id": r[0], "team_id": r[1], "position": r[2], "ovr": r[3] or 0, "age": r[4],
                       "foot": r[5] or "", "sub_role": r[6] or "", "on_loan_from_team_id": r[7],
                       "nationality": r[8] or "", "name": r[9] or "", "contract_end_year": r[10]}
        if self.me is not None and self.me["team_id"] == tid:
            d[MY_ID] = dict(self.me)
        self.roster[tid] = d
        self.orig[tid] = dict(d)

    def players(self, tid):
        self._load(tid)
        return self.roster[tid]

    def _calc(self, players, tid):
        slots = FORMATION_SLOTS.get(self.form.get(tid) or "4-4-2", FORMATION_SLOTS["4-4-2"])
        cands = [{"id": p["id"], "position": p["position"], "ovr": p["ovr"], "salary": None,
                  "foot": p["foot"], "sub_role": p["sub_role"], "role_age": p["age"]} for p in players]
        _subp_attach(cands)
        return XI(slots, _fill(cands, slots))

    def xi(self, tid, add=(), remove=()):
        """현재 선수단(add 추가·remove 제외)의 선발. 변경 없으면 캐시."""
        self._load(tid)
        if not add and not remove:
            x = self._xi.get(tid)
            if x is None:
                x = self._xi[tid] = self._calc(list(self.roster[tid].values()), tid)
            return x
        rm = set(remove)
        pl = [p for pid, p in self.roster[tid].items() if pid not in rm] + list(add)
        return self._calc(pl, tid)

    def xi0(self, tid):
        """단계 시작 시점 선발(판매 손실·주전 판정 기준)."""
        self._load(tid)
        x = self._xi0.get(tid)
        if x is None:
            x = self._xi0[tid] = self._calc(list(self.orig[tid].values()), tid)
        return x

    def xi_form(self, tid, fname):
        """[2026-12-05 포메이션 재선택 보호] 현재 선수단을 fname 포메이션으로 배치한 선발(_calc와 같은 후보 구성).
        fname이 표에 없으면 게임처럼 4-4-2."""
        self._load(tid)
        slots = FORMATION_SLOTS.get(fname) or FORMATION_SLOTS["4-4-2"]
        cands = [{"id": p["id"], "position": p["position"], "ovr": p["ovr"], "salary": None,
                  "foot": p["foot"], "sub_role": p["sub_role"], "role_age": p["age"]}
                 for p in self.roster[tid].values()]
        _subp_attach(cands)
        return XI(slots, _fill(cands, slots))

    def pos_count(self, tid, pos):
        return sum(1 for p in self.players(tid).values() if p["position"] == pos)

    # ── 취약 칸 ──────────────────────────────────────────────────────
    def weak_slots(self, tid):
        """[(격차, 칸 index)] — 격차 ≤ −NEED_GAP 인 칸 중 약한 순 최대 3칸."""
        x = self.xi(tid)
        if not x.vals:
            return []
        m = sum(x.vals) / len(x.vals)
        ng = need_gap()
        lst = sorted((v - m, k) for k, v in enumerate(x.vals) if v - m <= -ng)
        return lst[:3]

    # ── 반복·복귀 ────────────────────────────────────────────────────
    def pair_blocked(self, a, b):
        return frozenset((a, b)) in self.pairs

    def return_blocked(self, pid, dst):
        if self._lazy_recent and pid not in self.recent:
            # 지연 로드(판매팀 대체 영입처럼 몇 명만 확인하는 단계) — 같은 기간·같은 정의를 선수 하나씩 읽는다
            s_ = self.recent.setdefault(pid, set())
            for ft, tt in self.c.execute("SELECT from_team_id, to_team_id FROM ai_transfer_log "
                                         "WHERE player_id=? AND year>=?", (pid, self.year - no_return_y())).fetchall():
                if ft is not None:
                    s_.add(ft)
                if tt is not None:
                    s_.add(tt)
        return dst in self.recent.get(pid, ())

    # ── 사는 팀 실효성(명문팀 스카우팅) ───────────────────────────────
    def place_check(self, tid, cand, weak_ks):
        """[2026-12-05 (가-1) 신민용 승인] 영입 후 실제 최적 선발 배치 확인 — buyer_ok의 첫 두 조건 그 자체(buyer_ok도 이 함수를
        부른다). 명문팀 스카우팅은 추첨 전 사전 필터로도 쓴다(통과 후보도 buyer_ok 전체를 다시 거친다). 난수 미사용·읽기만.
        반환 (현재 XI, 영입 후 XI, 영입 선수 칸|None, 그 칸 이름 묶음|None, 사유|None)."""
        x0 = self.xi(tid)
        nx = self.xi(tid, add=[cand])
        k = nx.slot_of(cand["id"])
        if k is None:
            return x0, nx, None, None, "buyer_not_start"
        # 같은 이름의 칸(CB 두 자리 등)은 배치 함수가 어느 번호에 넣을지 임의로 정한다 — 칸 번호가 아니라
        # 칸 이름 묶음으로 본다: 그 묶음에 취약 칸이 있어야 하고, 비교 대상은 그 묶음의 가장 약한 기존 주전.
        grp = [j for j, sl in enumerate(x0.slots) if sl == nx.slots[k]]
        if not any(j in weak_ks for j in grp):
            return x0, nx, k, grp, "buyer_not_weak_slot"
        return x0, nx, k, grp, None

    def buyer_ok(self, tid, cand, weak_ks):
        """cand(dict: id/position/ovr/age/foot/sub_role)를 영입했을 때(반대급부는 비주전이라 선발 불변)
        조건을 모두 만족하면 영입 후 XI, 아니면 (None, 사유)."""
        x0, nx, k, grp, why = self.place_check(tid, cand, weak_ks)
        if why is not None:
            return None, why
        if (cand["ovr"] or 0) < min((x0.occ[j][1] or 0) for j in grp) + min_up():
            return None, "buyer_min_up"
        # [2026-12-04 재시도 2회차 A 수정] 단계 시작 시점의 같은 칸 묶음 최약 주전 +MIN_UP도 넘어야 한다 — 같은 단계에서
        # 먼저 주전을 판 뒤 그보다 약한 선수로 메우는 영입을 막는다(파는 쪽 하락 판정과 같은 "단계 시작 기준").
        xs = self.xi0(tid)
        grp0 = [j for j, sl in enumerate(xs.slots) if sl == nx.slots[k]]
        if grp0 and (cand["ovr"] or 0) < min((xs.occ[j][1] or 0) for j in grp0) + min_up():
            return None, "buyer_min_up_start"
        if nx.avg <= x0.avg:
            return None, "buyer_no_gain"
        if not self.protect.get(tid, set()) <= nx.ids:
            return None, "buyer_displace_signing"
        if not self.targets_kept(tid, nx):
            return None, "buyer_moves_signing"
        return nx, None

    # ── 목표 칸 보호·누적 판매 손실 ──────────────────────────────────
    def targets_kept(self, tid, nx):
        """이번 오프시즌 tid에 선발 조건으로 들어온 선수가 nx(실제 배치 결과)에서 모두 목표 칸 묶음에 있나."""
        for pid, rec in (self.season["sigs"].get(tid) or {}).items():
            if pid not in self.players(tid):
                continue        # (판매로 나간 선수는 보호 대상 아님 — 보호 선수는 판매 자체가 막히므로 실제로는 없다)
            k = nx.slot_of(pid)
            if k is None or nx.slots[k] != rec["label"]:
                return False
        return True

    def restored_xi(self, s):
        """누적 판매 손실 기준 — 현재 선수단 + 이번 오프시즌 s가 판 선수 전부 복원한 선발."""
        sold = [p for pid, p in (self.season["sold"].get(s) or {}).items() if pid not in self.players(s)]
        return self.xi(s, add=sold) if sold else self.xi(s)

    # ── 파는 팀 보호(두 경로) ─────────────────────────────────────────
    def seller_ok(self, s, out_id, back=None):
        """s가 out_id를 내보내고 back(dict|None)을 받을 때. 반환 (거래 후 XI|None, 사유)."""
        x0 = self.xi0(s)
        nx = self.xi(s, add=[back] if back is not None else (), remove=(out_id,))
        if x0.avg - nx.avg >= sell_drop_max():
            return None, "seller_drop"
        if back is not None and out_id in x0.ids and back["id"] not in nx.ids:
            return None, "seller_starter_to_bench"
        if not self.protect.get(s, set()) <= nx.ids:
            return None, "seller_displace_protected"
        if not self.targets_kept(s, nx):
            return None, "seller_moves_signing"
        if self.restored_xi(s).avg - nx.avg >= sell_drop_max():
            return None, "seller_drop_cum"
        return nx, None

    def bench_backs(self, tid, pos, used_ids):
        """반대급부 후보 — 사는 팀 비주전 중 같은 등록 포지션, 임대·이번 단계 이동 선수 제외."""
        x = self.xi(tid)
        return [p for pid, p in self.players(tid).items()
                if pid > 0 and p["position"] == pos and pid not in x.ids
                and not p["on_loan_from_team_id"] and pid not in used_ids]

    # ── 반영 ─────────────────────────────────────────────────────────
    def commit(self, buyer, seller, cand, back=None, protect_cand=False, protect_back=False):
        """거래를 메모리 상태에 반영(DB는 호출부가 쓴다). cand·back은 dict(id/position/ovr/age/foot/sub_role...)."""
        self._load(buyer)
        self._load(seller)
        cd = dict(cand)
        cd["team_id"] = buyer
        _sold = self.season["sold"]
        _prev = self.roster[seller].get(cd["id"])
        _sold.setdefault(seller, {})[cd["id"]] = dict(_prev) if _prev is not None else dict(cd, team_id=seller)
        self.roster[seller].pop(cd["id"], None)
        self.roster[buyer][cd["id"]] = cd
        if back is not None:
            bd = dict(back)
            bd["team_id"] = seller
            _prevb = self.roster[buyer].get(bd["id"])
            _sold.setdefault(buyer, {})[bd["id"]] = dict(_prevb) if _prevb is not None else dict(bd, team_id=buyer)
            self.roster[buyer].pop(bd["id"], None)
            self.roster[seller][bd["id"]] = bd
            self.recent.setdefault(bd["id"], set()).update((buyer, seller))
            if protect_back:
                self.protect.setdefault(seller, set()).add(bd["id"])
        if protect_cand:
            self.protect.setdefault(buyer, set()).add(cd["id"])
        self.recent.setdefault(cd["id"], set()).update((buyer, seller))
        self.pairs.add(frozenset((buyer, seller)))
        self._xi.pop(buyer, None)
        self._xi.pop(seller, None)
        # 목표 칸 기록 — 선발 조건으로 들어온 선수가 거래 직후 실제 배치에서 들어간 칸 묶음(같은 선수 id는 덮어쓴다)
        if protect_cand:
            self._note_target(buyer, cd["id"], "scout")
        if back is not None and protect_back:
            self._note_target(seller, back["id"], "swap_back")

    def _note_target(self, tid, pid, why):
        x = self.xi(tid)
        k = x.slot_of(pid)
        if k is None:
            return
        lab = x.slots[k]
        x0 = self.xi0(tid)
        grp0 = [j for j, sl in enumerate(x0.slots) if sl == lab]
        start_min = min((x0.occ[j][1] or 0) for j in grp0) if grp0 else None
        for t_, d_ in self.season["sigs"].items():      # 같은 선수 중복 기록 방지(다른 팀 기록에 남아 있으면 지운다)
            if t_ != tid:
                d_.pop(pid, None)
        self.season["sigs"].setdefault(tid, {})[pid] = {"label": lab, "start_min": start_min, "why": why}


def as_fit_player(row, ctx=None):
    """pools·squad 행(sqlite Row/dict) → 판정용 dict. foot·sub_role이 없으면 ctx 선수단에서 채운다."""
    keys = row.keys() if hasattr(row, "keys") else row
    d = {"id": row["id"], "position": row["position"], "ovr": row["ovr"] or 0, "age": row["age"],
         "nationality": (row["nationality"] if "nationality" in keys else "") or "",
         "name": (row["name"] if "name" in keys else "") or "",
         "on_loan_from_team_id": row["on_loan_from_team_id"] if "on_loan_from_team_id" in keys else None,
         "contract_end_year": row["contract_end_year"] if "contract_end_year" in keys else None,
         "foot": (row["foot"] if "foot" in keys else "") or "",
         "sub_role": (row["sub_role"] if "sub_role" in keys else "") or ""}
    if ctx is not None and ("foot" not in keys):
        tid = row["team_id"]
        p = ctx.players(tid).get(d["id"]) if tid is not None else None
        if p is not None:
            d["foot"] = p["foot"]
            d["sub_role"] = p["sub_role"]
            d["contract_end_year"] = p["contract_end_year"]
    return d


def all_subs():
    """{선수 id: 부포 튜플} — subs_of(pid)와 같은 값을 한 번에(부포가 없는 선수는 빠진다)."""
    try:
        from squad import sub_positions as _sp
        if not _sp.enabled():
            return {}
        if _sp.v2():
            return dict(_sp._load_all())
        return {p_: (s_,) for p_, s_ in _sp._load().items() if s_}
    except Exception:
        return {}


def subs_of(pid):
    try:
        return _subp_get_all(pid)
    except Exception:
        return ()