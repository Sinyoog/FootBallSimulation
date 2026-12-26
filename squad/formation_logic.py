"""
formation_logic.py — 포메이션 슬롯 배정 순수 로직 (Qt 의존성 없음)

[2026-08 신설, 신민용 요청: "이 시즌에 얘가 어디 포지션을 갔는지가
중요한거야"] _pos_category/_best_slot_for_player/_greedy_fill_slots는
원래 ui/formation_widget.py에 있었다 — 화면(포메이션 탭)에서 선수를
슬롯에 배정할 때만 쓰던 순수 계산 함수였다. 그런데 ai_lifecycle.py
(매 시즌 전환 때 도는 백엔드 생애주기 로직, headless_runner.py 등
GUI 없는 헤드리스 실행에서도 계속 도는 코드)가 "그 시즌 실제로 어느
슬롯을 맡았는지" 스냅샷을 남기려면 이 알고리즘이 필요해졌다.

ui.formation_widget에서 바로 import하면 그 모듈 맨 위의
`from PyQt6.QtWidgets import ...`가 딸려 들어와서, PyQt6이 없는(또는
디스플레이가 없는) 순수 헤드리스 환경에서 ai_lifecycle.py를 import하는
것만으로 죽어버린다 — headless_runner.py/qa_runs 등 여러 무인 테스트
스크립트가 지금까지 UI 의존성이 전혀 없었는데 이걸 깨뜨리게 된다.

그래서 이 세 함수를 Qt 의존성이 전혀 없는 이 파일로 옮기고,
ui/formation_widget.py와 ai_lifecycle.py 둘 다 여기서 import해서 쓴다
— 로직은 완전히 동일(화면에 뜨는 배정과 시즌 스냅샷 배정이 항상
같은 알고리즘을 쓰므로 서로 다른 결과가 나올 일이 없다), 위치만
공용 모듈로 옮긴 것.

═══════════════════════════════════════════════════════════════
[2026-09 성능 재작성, 신민용 리포트: "52주차→1주차 렉"]

계산식·판정 순서·랜덤 소비는 하나도 바꾸지 않고, "같은 값을 매번 다시
구하던 것"만 표로 접었다. 실측 근거:

  · _shuffle_formations 한 번에 formation_fit_penalty가 76,392회 호출되고
    (팀 11,393개 중 30%가 포메이션 20개를 전부 평가), 그 안에서
    _find_compat_slot 1,749,348회 / dict.get 10,548,433회가 돌았다.
  · 진짜 원인은 dict.get 자체가 아니라 세 가지 반복이었다:
      (1) 같은 팀의 로스터를 포메이션마다 20번씩 다시 정렬
      (2) 후보×슬롯×단계마다 dict에서 position/ovr을 다시 꺼냄
      (3) compat.index()로 슬롯 11개를 매번 선형 탐색
    (3)의 "이 포지션이 이 슬롯 구성에서 선호하는 슬롯 순서"는 (슬롯구성,
    포지션)만의 순수 함수 — 20×15 = 300칸짜리 표면 끝난다.

검증: 전 팀(11,393) × 전 포메이션(20) = 227,860건의 formation_fit_penalty
값을 기존 구현과 대조해 불일치 0. _shuffle_formations 전체를 같은 seed로
돌려 (팀ID, 최종 포메이션, formation_fit_bonus)까지 완전 일치.
핵심 루프 2.68s → 0.74s(×3.6).
═══════════════════════════════════════════════════════════════
"""
from constants import (POSITION_COMPAT, POSITION_MISMATCH_PENALTY,
                        FOOT_SIDED_SLOTS, FOOT_INVERTED_SLOTS, FOOT_BOTH,
                        FOOT_MISMATCH_PENALTY, FOOT_INVERTED_BONUS,
                        FOOT_BENCH_SWAP, FOOT_LEFT, FOOT_RIGHT)


# [2026-08 최적화] 아래 _pos_category는 시즌 전환 한 번에 350만 회 넘게
# 호출된다(이적 판매후보 포지션그룹 집계 + 포메이션 슬롯 배정). 원래는
# 호출마다 문자열을 튜플 3개와 차례로 대조했는데, 값 자체는 포지션
# 문자열만의 순수 함수라 그냥 표로 만들어두면 조회 한 번으로 끝난다.
# 표에 없는 포지션이 전부 "ATK"로 떨어지는 것도 예전 동작 그대로다.
_POS_CATEGORY = {"GK": "GK"}
for _p in ("CB", "LB", "RB", "LWB", "RWB", "SW"):
    _POS_CATEGORY[_p] = "DEF"
for _p in ("CDM", "CM", "CAM", "LM", "RM", "DM", "AM"):
    _POS_CATEGORY[_p] = "MID"
del _p
_POS_CATEGORY_GET = _POS_CATEGORY.get   # 뜨거운 루프에서 속성 조회까지 줄이려고 미리 바인딩


def _pos_category(pos):
    return _POS_CATEGORY_GET(pos, "ATK")


# [2026-10-30 신설, 신민용 요청: "주전이든 후보든 위에서부터 GK - DF - MF - FW 순으로, 같은 줄이면 OVR 높은
# 순, OVR도 같으면 랜덤"] 메인 화면 포메이션 명단(ui/formation_widget._starter_sort_key)과 세계 축구 기록실
# 포메이션 창 명단(ui/world_browser_window._build_squad_roster_panel)이 같이 쓰는 정렬 기준. 줄은 화면에
# 찍힌 포지션 글자로 가른다(_pos_category: GK / DF = CB·LB·RB·LWB·RWB / MF = CDM·CM·CAM·LM·RM / FW = ST·CF·
# LW·RW). OVR이 같으면 선수 id에서 나온 고정 난수로 섞는다 — 화면을 다시 그릴 때마다 순서가 바뀌지 않게
# 하고, 게임 난수(random)는 건드리지 않는다. 포지션을 모르는 줄('-'·빈 값)과 OVR을 모르는 선수는 맨 뒤.
_ROSTER_LINE_ORDER = {"GK": 0, "DEF": 1, "MID": 2, "ATK": 3}


def roster_line_sort_key(pos, ovr, pid):
    import zlib
    line = _ROSTER_LINE_ORDER[_pos_category(pos)] if pos and pos != "-" else 4
    return (line, -(ovr if isinstance(ovr, (int, float)) else -1),
            zlib.crc32(str(pid).encode()) if pid is not None else 0)


# ─────────────────────────────────────────────
# [2026-09 성능] 슬롯 배정 사전계산 표
# ─────────────────────────────────────────────
# pref     : {포지션: [슬롯인덱스 ...]} — (rank, 인덱스) 오름차순
# catslots : {카테고리: [슬롯인덱스 ...]} — 인덱스 오름차순
#
# 원본 _find_compat_slot은 rank가 가장 작은 슬롯을 고르고, 동점이면
# 인덱스가 작은 쪽을 골랐다(`if r < best_rank` 엄격 부등호 + enumerate
# 순서). 그래서 (rank, 인덱스)로 정렬해두고 "그 순서대로 훑다가 처음
# 만나는 빈 슬롯"을 집으면 결과가 정확히 같다. 카테고리 폴백
# (_find_category_slot)도 인덱스 오름차순으로 처음 만나는 빈 슬롯을
# 골랐으므로 같은 방식으로 미리 묶는다.
#
# 캐시 키는 호출부가 주는 값(포메이션 이름이면 그걸 그대로, 아니면
# tuple(slots))이다 — 슬롯 리스트 내용이 같으면 표도 같다.
_SLOT_TABLES: dict = {}


def _slot_tables(slots_key, slots):
    t = _SLOT_TABLES.get(slots_key)
    if t is None:
        pref = {}
        for pos, compat in POSITION_COMPAT.items():
            order = []
            for i, sp in enumerate(slots):
                if sp in compat:
                    order.append((compat.index(sp), i))
            order.sort()
            pref[pos] = [i for _r, i in order]
        cats = {}
        for i, sp in enumerate(slots):
            cats.setdefault(_POS_CATEGORY_GET(sp, "ATK"), []).append(i)
        t = (pref, cats)
        _SLOT_TABLES[slots_key] = t
    return t


def _pref_for(pref, slots, pos):
    """POSITION_COMPAT에 없는 포지션까지 처리한다 — 원본의
    `POSITION_COMPAT.get(pos, [pos])` 폴백(자기 이름과 같은 슬롯만 매치)과
    동일한 결과를 만들어 표에 채워 넣는다."""
    order = pref.get(pos)
    if order is None:
        order = [i for i, sp in enumerate(slots) if sp == pos]
        pref[pos] = order
    return order


# ── [2026-10 신설 — 주포·부포, sub_positions.py 참고] ─────────────────────
from constants import SUB_POS_RANK   # [2026-10] 부포 = OVR −1 (constants.SUB_POS_OVR_COST 주석 참고)


def _sub_mult_pen(ovr, main=None, slot=None):
    from subpos import sub_positions as _sp
    return _sp.sub_mult_penalty(ovr, POSITION_MISMATCH_PENALTY[1], main, slot)   # [2026-11-25] main·slot은 B안에서만


def _is_sub_slot(sub, slot):
    """[2026-11-25 SUB_POS_V2] 부포 값(문자열 또는 (부포1, 부포2))에 slot이 있는가 — 문자열이면 예전 sub == slot."""
    if sub.__class__ is tuple:
        return slot in sub
    return sub == slot


def _dict_sub(pl):
    """[2026-11-25 SUB_POS_V2] 선수 dict의 부포 값 — "sub_pos2"가 있으면 튜플, 아니면 "sub_pos"(예전 값 그대로)."""
    s2 = pl.get("sub_pos2")
    if s2:
        return (pl.get("sub_pos"), s2)
    return pl.get("sub_pos")

# 부포(선수 dict의 "sub_pos", prep 묶음의 세 번째 값)가 있는 선수만 아래 경로를 탄다. 부포가 없으면
# 모든 함수가 예전 값을 그대로 돌려준다 — 스위치 OFF·부포 0명이면 기존 경로 100%.
_PREF_SUB_CACHE: dict = {}


def _pref_sub(slots_key, slots, pos, sub):
    """부포 보유자의 슬롯 선호 순서 — 부포 슬롯을 순위 SUB_POS_RANK로 넣은 (순위, 인덱스) 오름차순.
    [2026-10] 부포 = OVR −1이라 주포 슬롯(0)이 먼저, 호환 2순위(1)보다는 부포가 먼저."""
    key = (slots_key, pos, sub)
    order = _PREF_SUB_CACHE.get(key)
    if order is None:
        compat = POSITION_COMPAT.get(pos, [pos])
        tmp = []
        for i, sp in enumerate(slots):
            if _is_sub_slot(sub, sp):           # [2026-11-25 SUB_POS_V2] 부포 2개면 둘 다
                tmp.append((SUB_POS_RANK, i))   # [2026-10] 부포 = OVR −1 → 주포(0)와 2순위(1) 사이
            elif sp in compat:
                tmp.append((compat.index(sp), i))
        tmp.sort()
        order = [i for _r, i in tmp]
        _PREF_SUB_CACHE[key] = order
    return order


def slot_rank(pl, slot_pos):
    """선수 dict 기준 미스매치 순위 — 부포 슬롯이면 SUB_POS_RANK, 아니면 기존 _mismatch_rank(주포, 슬롯)."""
    sub = pl.get("sub_pos")
    if (sub and sub == slot_pos) or (pl.get("sub_pos2") and pl.get("sub_pos2") == slot_pos):
        return SUB_POS_RANK
    return _mismatch_rank(pl.get("position") or "CM", slot_pos)


def _value_swap_pass(slot_filled, slots_only, value_fn, pos_of, has_sub, cap_fn=None):
    """[2026-10 신설 — 주포·부포 ③ 맞교환 보정] 순차 배정이 끝난 뒤, 배치된 두 선수의 슬롯을 맞바꿔
    유효값 합이 **엄격히** 커질 때만 바꾼다(주포·부포 여부로는 가산하지 않는다).
      · 대상 쌍: 두 선수 중 적어도 한 명이 부포 보유자(has_sub)인 쌍만 — 이 보정은 "부포 선수가
        순차 배정 때문에 전문 선수 자리를 먼저 차지해 생긴 손해"를 바로잡는 용도다. 부포가 없는
        선수끼리의 배치는 예전 순차 배정 그대로 둔다(그 경로는 이 기능 범위 밖).
      · 한 라운드 안에서 여러 교환을 허용한다 — 슬롯 쌍 (i, j), i < j를 인덱스 순으로 훑으며 교환할
        때마다 합이 즉시 엄격히 오르므로, 같은 쌍을 되돌리거나 순환하는 일은 생길 수 없다(되돌리면
        합이 줄어든다).
      · GK 슬롯·GK 선수는 교환 대상이 아니다(GK↔필드 경계 불변).
      · 교환이 없는 라운드가 나오거나 3라운드에 닿으면 끝난다(주발 맞교환과 같은 상한).
    value_fn(선수, 슬롯) → 유효값, pos_of(선수) → 등록 포지션, has_sub(선수) → 부포 보유 여부.
    cap_fn(선수) → 그 선수가 어떤 슬롯에서든 낼 수 있는 유효값 상한(선택). 주면 두 선수가 모두 이미
    상한에 있는 쌍은 건너뛴다 — 교환해도 합이 오를 수 없으므로 결과는 같고 계산만 준다(포메이션
    적합도 경로: 유효값 = OVR × (1 − 미스매치) ≤ OVR).
    교환 횟수를 돌려준다(테스트용)."""
    n = len(slots_only)
    idx = [i for i in range(n)
           if slot_filled[i] is not None
           and _POS_CATEGORY_GET(slots_only[i], "ATK") != "GK"
           and _POS_CATEGORY_GET(pos_of(slot_filled[i]), "ATK") != "GK"]
    m = len(idx)
    P = [slot_filled[i] for i in idx]          # k번째 대상 슬롯의 선수(교환 때 같이 바뀐다)
    S = [slots_only[i] for i in idx]           # k번째 대상 슬롯 이름(고정)
    H = [bool(has_sub(p)) for p in P]          # 그 선수의 부포 보유 여부(선수와 같이 움직인다)
    if not any(H):
        return 0
    C = [cap_fn(p) for p in P] if cap_fn is not None else None
    _vc = {}

    def _v(p, s):
        k = (id(p), s)
        r = _vc.get(k)
        if r is None:
            r = value_fn(p, s)
            _vc[k] = r
        return r

    V = [_v(P[k], S[k]) for k in range(m)]    # 현재 자리의 유효값(교환 때 갱신)
    # 상한에 닿은 선수(C가 있을 때만) — 두 선수가 모두 상한이면 교환해도 합이 오를 수 없다.
    T = [V[k] >= C[k] - 1e-12 for k in range(m)] if C is not None else [False] * m
    swaps = 0
    for _round in range(3):
        if all(T):
            break                               # 전원이 상한 — 어떤 교환도 합을 못 올린다
        moved = False
        for a in range(m):
            for b in range(a + 1, m):
                if not (H[a] or H[b]) or (T[a] and T[b]) or S[a] == S[b]:
                    continue
                pa, pb = P[a], P[b]
                na, nb = _v(pa, S[b]), _v(pb, S[a])
                if na + nb > V[a] + V[b] + 1e-9:
                    P[a], P[b] = pb, pa
                    H[a], H[b] = H[b], H[a]
                    V[a], V[b] = nb, na
                    if C is not None:
                        C[a], C[b] = C[b], C[a]
                        T[a], T[b] = V[a] >= C[a] - 1e-12, V[b] >= C[b] - 1e-12
                    slot_filled[idx[a]], slot_filled[idx[b]] = pb, pa
                    swaps += 1
                    moved = True
        if not moved:
            break
    return swaps


# [2026-12-21 성능 — 결과 동일, 신민용 요청 "1년 진행 딜레이" 1순위: 부포 맞교환 보정]
# 포메이션 적합도(formation_fit_penalty_prepped)의 부포 경로는 포메이션 하나를 볼 때마다 _value_swap_pass를 새로 돌리며
# (선수, 슬롯) 값을 value_fn → _pen → _mismatch_penalty / _sub_mult_pen 순으로 다시 계산했다 — 팀당 포메이션 23개,
# 1년 52만 번. 이 값은 선수 묶음 (주포, OVR, 부포)와 슬롯 이름만으로 정해지는 순수 함수라(설정 상수가 같으면),
# 묶음별로 한 번 구한 (미스매치, 유효값)을 모듈 전체에서 재사용한다. 계산식은 예전 _pen·value_fn 그대로다.
# 맞교환 순서·비교식·상한 건너뛰기도 _value_swap_pass와 한 줄씩 같다(_fit_swap_pass) — 값을 꺼내는 곳만 다르다.
# 설정(부포 감점·미스매치 표·V2·B안)이 바뀌면 통째로 버린다(_fit_rows의 서명 검사).
_FIT_ROWS: dict = {}            # 선수 묶음 (주포, OVR, 부포) → {슬롯: (미스매치, OVR × (1 − 미스매치))}
_FIT_SIG = [None]


def _fit_rows():
    import constants as _C
    sig = (getattr(_C, "SUB_POSITIONS_ENABLED", False), _C.SUB_POS_OVR_COST, POSITION_MISMATCH_PENALTY[1],
           getattr(_C, "SUB_POS_V2", False), getattr(_C, "SUB_POS_COST_MODE", "A"),
           id(getattr(_C, "SUB_POS_COST_B", None)), id(getattr(_C, "POSITION_TIER_PCT", None)))
    if sig != _FIT_SIG[0]:
        _FIT_ROWS.clear()
        _FIT_SIG[0] = sig
    return _FIT_ROWS


def _fit_cell(pl, slot_pos, row):
    """예전 formation_fit_penalty_prepped의 _pen(pl, slot_pos)와 value_fn(pl[1] × (1 − _pen))을 그대로 계산해 row에 넣는다."""
    _s = pl[2] if len(pl) > 2 else None
    pen = (_sub_mult_pen(pl[1], pl[0], slot_pos) if (_s and _is_sub_slot(_s, slot_pos))
           else _mismatch_penalty(pl[0], slot_pos))
    v = row[slot_pos] = (pen, pl[1] * (1.0 - pen))
    return v


def _fit_swap_pass(slot_filled, slots_only, rows):
    """_value_swap_pass(slot_filled, slots_only, value_fn=OVR × (1 − _pen), pos_of=pl[0],
    has_sub=len(pl) > 2 and bool(pl[2]), cap_fn=pl[1])와 같은 일을 한다 — 값만 rows(묶음별 표)에서 꺼낸다."""
    _cat = _POS_CATEGORY_GET
    n = len(slots_only)
    idx = [i for i in range(n)
           if slot_filled[i] is not None
           and _cat(slots_only[i], "ATK") != "GK"
           and _cat(slot_filled[i][0], "ATK") != "GK"]
    m = len(idx)
    P = [slot_filled[i] for i in idx]
    S = [slots_only[i] for i in idx]
    H = [len(p) > 2 and bool(p[2]) for p in P]
    if not any(H):
        return 0
    R = []
    for p in P:
        r = rows.get(p)
        if r is None:
            r = rows[p] = {}
        R.append(r)
    C = [p[1] for p in P]
    V = []
    for k in range(m):
        x = R[k].get(S[k])
        if x is None:
            x = _fit_cell(P[k], S[k], R[k])
        V.append(x[1])
    T = [V[k] >= C[k] - 1e-12 for k in range(m)]
    swaps = 0
    for _round in range(3):
        if all(T):
            break
        moved = False
        for a in range(m):
            for b in range(a + 1, m):
                if not (H[a] or H[b]) or (T[a] and T[b]) or S[a] == S[b]:
                    continue
                pa, pb = P[a], P[b]
                ra, rb = R[a], R[b]
                x = ra.get(S[b])
                if x is None:
                    x = _fit_cell(pa, S[b], ra)
                y = rb.get(S[a])
                if y is None:
                    y = _fit_cell(pb, S[a], rb)
                na, nb = x[1], y[1]
                if na + nb > V[a] + V[b] + 1e-9:
                    P[a], P[b] = pb, pa
                    R[a], R[b] = rb, ra
                    H[a], H[b] = H[b], H[a]
                    V[a], V[b] = nb, na
                    C[a], C[b] = C[b], C[a]
                    T[a], T[b] = V[a] >= C[a] - 1e-12, V[b] >= C[b] - 1e-12
                    slot_filled[idx[a]], slot_filled[idx[b]] = pb, pa
                    swaps += 1
                    moved = True
        if not moved:
            break
    return swaps


def _any_sub_dict(slot_filled):
    for p in slot_filled:
        if p is not None and p.get("sub_pos"):
            return True
    return False


# (선수 주포지션, 슬롯 포지션) → POSITION_MISMATCH_PENALTY 값.
# 조합 수가 유한(포지션 종류 × 슬롯 포지션 종류)이라 한 번 구하면 끝난다.
_MISMATCH_PENALTY_CACHE: dict = {}
_PENALTY_LAST_IDX = len(POSITION_MISMATCH_PENALTY) - 1


def _best_slot_for_player(primary_pos, slots):
    """주요 포지션에서 포메이션 슬롯 중 가장 자연스러운 슬롯 인덱스 반환.
    POSITION_COMPAT 우선순위 리스트 기준: 앞에 있는 슬롯일수록 높은 우선순위.
    반환: (slot_index, field_pos, mismatch_rank)
      mismatch_rank=0: 완벽 매치 / 1: 2순위 / 2: 3순위 ...
    [주의] '나(me)' 한 명의 슬롯을 결정할 때만 쓴다. 여러 후보를 한꺼번에
    슬롯에 채울 때는(AI 11명 등) 아래 _greedy_fill_slots를 쓴다 — 이
    함수의 최종 폴백(호환/카테고리 매치가 전혀 없을 때 slots[0]을 그냥
    반환)은 후보가 하나뿐일 때는 무해하지만, 여러 명을 순서대로 돌리면서
    쓰면 포지션이 몰린(예: GK 2명) 잉여 후보가 엉뚱한 자리를 가로채고
    그 여파로 뒤 후보들이 줄줄이 밀리는 문제가 있었다(2026-08 버그수정,
    신민용 리포트: "RB 의 주포가 GK로 뜨고 ST가 CB으로 간다").

    [2026-09] 호출 빈도가 낮은(내 선수 1명 전용) 함수라 최적화 대상이
    아니다 — 예전 구현 그대로 둔다.
    """
    compat = POSITION_COMPAT.get(primary_pos, [primary_pos])
    # 이미 할당된 슬롯 제외 없이 최적 슬롯만 찾음 (호출 시 이미 할당된 슬롯 제외 처리)
    best_idx, best_rank = 0, 999
    for si, slot_pos in enumerate(slots):
        if slot_pos in compat:
            rank = compat.index(slot_pos)
            if rank < best_rank:
                best_rank = rank
                best_idx = si
    if best_rank == 999:
        # 호환 없으면 카테고리로 fallback
        my_cat = _pos_category(primary_pos)
        for si, slot_pos in enumerate(slots):
            if _pos_category(slot_pos) == my_cat:
                return si, slot_pos, 4
        return 0, slots[0] if slots else primary_pos, 4
    return best_idx, slots[best_idx], best_rank


def _greedy_fill_slots(candidates, slots_only):
    """여러 후보 선수를 포메이션 슬롯(slots_only, 원본 순서)에 배정한다.
    각 배정된 선수 dict에 원본 슬롯 인덱스를 "_slot_idx"로 태깅하고,
    slots_only와 같은 길이의 리스트(빈 자리는 None)를 반환한다.

    [2026-08 버그수정, 신민용 리포트: "상대팀 포메이션에서 RB 의 주포가
    GK로 뜨고 ST가 CB으로 가며 GK는 클릭해도 스탯이 안 떠"] 예전엔 후보
    전원을 OVR 내림차순으로 한 번에 훑으면서, 각자 차례가 오면 그 자리에서
    바로 "정확한 포지션 매치 → 카테고리 매치 → 그냥 첫 빈 슬롯" 순으로
    즉시 확정지었다. 그런데 스쿼드에 같은 포지션이 몰려있으면(예: GK가
    상위 OVR 11명 안에 2명 다 들어옴) 두 번째 GK는 정확한 매치도 카테고리
    매치도 없다(GK 슬롯은 하나뿐이고 이미 찼으므로) — 그래서 "그냥 첫
    빈 슬롯"으로 강제 확정되는데, 하필 그 자리가 아직 자기 차례가 안 온
    진짜 RB 선수의 자리였다. 그러면 진짜 RB 선수는 이후 순서에서 밀려나
    엉뚱한 자리(ST 등)로 떠밀리고, 그 자리에 있던 선수도 또 밀리는 식으로
    연쇄 오배치가 일어난다. 또한 진짜 GK 슬롯 자체가 다른 잉여 선수에게
    가로채여 아예 안 채워지는 경우도 있었다(클릭해도 스탯 안 뜨는 원인).

    이제 3단계로 나눠서, 포지션이 정확히/카테고리로 맞는 선수가 항상
    먼저 자기 자리를 차지하게 하고, 그렇게도 안 맞는 잉여 선수만 맨
    마지막에 진짜 남는 자리로 보낸다:
      1) 정확한 포지션 호환(POSITION_COMPAT) 매치만 전원 시도
      2) 1)에서 못 찾은 선수만 카테고리(GK/DEF/MID/ATK) 매치 시도
      3) 그래도 남은 선수만 마지막 수단으로 아무 빈 슬롯에 순서대로

    [2026-09 성능] 3단계 판정 자체와 배정 결과는 그대로 두고, 슬롯 탐색만
    _slot_tables의 사전계산 표를 쓴다(파일 상단 주석 참고).
    """
    n = len(slots_only)
    slot_filled = [None] * n
    # [2026-09] 후보 dict에 "role_age"가 실려 있을 때만 나이 보정을
    # 적용한다(role_age_penalty 주석 참고). 이 키를 안 싣는 기존 호출부
    # (UI 포메이션 화면, intl_engine의 국가대표 소집 — 그쪽은 이미 자체
    # 나이 보정을 ovr에 녹여 넣는다)는 예전과 100% 동일하게 동작한다.
    remaining = sorted(
        candidates,
        key=lambda x: -((x.get("ovr", 0) or 0) - role_age_penalty(x.get("role_age"))))
    pref, catslots = _slot_tables(tuple(slots_only), slots_only)

    # 1) 정확한 포지션 호환(POSITION_COMPAT) 매치
    # [2026-10 주포·부포] 부포 보유자만 부포 슬롯을 순위 SUB_POS_RANK로 넣은 개인 선호 순서를 쓴다.
    _slots_key = tuple(slots_only)
    still_left = []
    for pl in remaining:
        got = -1
        _sub = _dict_sub(pl)       # [2026-11-25 SUB_POS_V2] 부포 2개면 튜플
        for i in (_pref_sub(_slots_key, slots_only, pl.get("position", "CM"), _sub) if _sub
                  else _pref_for(pref, slots_only, pl.get("position", "CM"))):
            if slot_filled[i] is None:
                got = i
                break
        if got >= 0:
            slot_filled[got] = pl
            pl["_slot_idx"] = got
        else:
            still_left.append(pl)

    # 2) 카테고리(GK/DEF/MID/ATK) 매치
    remaining = still_left
    still_left = []
    for pl in remaining:
        got = -1
        for i in catslots.get(_POS_CATEGORY_GET(pl.get("position", "CM"), "ATK"), ()):
            if slot_filled[i] is None:
                got = i
                break
        if got >= 0:
            slot_filled[got] = pl
            pl["_slot_idx"] = got
        else:
            still_left.append(pl)

    # 3) 진짜 마지막 수단 — 위 두 단계로도 못 채운 선수는 남은 빈 슬롯에 순서대로.
    #
    # [2026-09 버그수정, 신민용 리포트: "키퍼가 CM/ST로 뛴다 — 키퍼는
    # 키퍼로 가야지"] 이 함수를 "팀 로스터 전체"(시즌 포지션 스냅샷 등)에
    # 대고 부르면, GK 슬롯은 이미 1순위 GK가 차지해서 2번째·3번째 GK는
    # 1)/2)단계 모두 실패하고 여기로 넘어온다 — 예전엔 그냥 "순서대로
    # 아무 빈 슬롯"이라, OVR 높은 후보 순서상 그 GK가 하필 비어있는
    # ST/CB 등 슬롯을 다른(진짜 그 자리가 필요한) 후보보다 먼저 가로챌
    # 수 있었다(실측: 헤드리스 검증에서 GK 포지션 선수 52,222건 중 109건이
    # ST/CB/RB 등으로 잘못 기록됨을 확인). GK↔비GK 경계만큼은 이 마지막
    # 수단에서도 절대 안 넘도록, GK후보는 GK슬롯끼리·비GK후보는 비GK슬롯
    # 끼리 먼저 순서대로 채우고, 그래도 남는 진짜 예외(포메이션에 GK
    # 슬롯이 없는 등 사실상 불가능한 경우)만 기존처럼 아무 자리에나 채운다
    # — "어떤 슬롯도 방치하지 않는다"는 기존 계약은 그대로 유지한다.
    if still_left:
        open_idx = [i for i in range(n) if slot_filled[i] is None]
        gk_open = [i for i in open_idx if _POS_CATEGORY_GET(slots_only[i], "ATK") == "GK"]
        other_open = [i for i in open_idx if _POS_CATEGORY_GET(slots_only[i], "ATK") != "GK"]
        gk_left = [pl for pl in still_left
                   if _POS_CATEGORY_GET(pl.get("position", "CM"), "ATK") == "GK"]
        other_left = [pl for pl in still_left
                      if _POS_CATEGORY_GET(pl.get("position", "CM"), "ATK") != "GK"]
        for i, pl in zip(gk_open, gk_left):
            slot_filled[i] = pl
            pl["_slot_idx"] = i
        for i, pl in zip(other_open, other_left):
            slot_filled[i] = pl
            pl["_slot_idx"] = i
        # 여기서 끝 — 예전엔 이 아래에 "그래도 남으면 진짜 아무 자리에나"
        # 라는 완전 무경계 폴백이 하나 더 있었는데, 그게 있으면 위에서
        # gk_open이 이미 바닥나(=GK 슬롯이 이미 다 찼음) 못 들어간 2군
        # GK가 바로 이 무경계 폴백을 타고 ST 등으로 새 나갔다(실제로
        # 처음 이 수정을 넣고 헤드리스로 재현했을 때 그대로 재현됨). GK
        # 슬롯이 없으면 남는 GK 후보는 그냥 베스트11에서 빠지는 게
        # 맞다(2군/3군 골키퍼가 벤치에 남는 건 정상이지 스트라이커로
        # 뛰는 게 정상이 아니다) — 반대로 GK 슬롯에 채울 GK 후보가
        # 없으면(로스터에 GK가 아예 없는 극단적 예외) 그 슬롯은 빈 채로
        # 남긴다. 어느 쪽도 GK 경계를 넘어서까지 "일단 채우고 본다"는
        # 대상이 아니다.

    # [2026-10 주포·부포 ③ 맞교환 보정] 부포 보유자가 배치돼 있을 때만 — 순차 배정 때문에 부포 선수가
    # 전문 선수 자리를 먼저 차지해 생긴 손해를, 유효값 합이 엄격히 오르는 맞교환으로만 바로잡는다.
    if _any_sub_dict(slot_filled):
        _value_swap_pass(slot_filled, slots_only, _slot_value,
                         lambda p: p.get("position") or "CM", lambda p: bool(p.get("sub_pos")))
        for _i, _p in enumerate(slot_filled):
            if _p is not None:
                _p["_slot_idx"] = _i

    # [2026-09 신설] 주발 보정 — 배정이 끝난 뒤 좌우 슬롯의 반대발만
    # "포지션 rank 합을 나쁘게 만들지 않는" 교환으로 바로잡는다.
    # 파라미터가 0이면 즉시 반환해 완전 무동작(_foot_swap_pass 주석 참고).
    _foot_swap_pass(slot_filled, slots_only, candidates)
    _order_cb_by_foot(slot_filled, slots_only)

    return slot_filled


# ─────────────────────────────────────────────
# [2026-09 신설, 신민용+GPT 협업: "DF가 부족하다고 LB만 계속 영입하면
# 안 된다 — CB/LB/RB 각각 실제로 부족한 포지션만 봐야 한다"]
# ─────────────────────────────────────────────
# database.roll_bench_position()은 그룹(GK/DF/MF/FW)만 가중치로 뽑고 그
# 안의 구체 포지션은 균등 무작위라, 팀 현재 구성과 완전히 무관하게
# 굴러간다 — 그 결과 "LB 4명 RB 0명" 같은 팀이 실제로 나올 수 있었다
# (실측: database.roll_bench_position이 그룹 안에서 random.choice로
# CB/LB/RB를 매번 독립 추첨 — 이미 몇 명인지 전혀 안 봄).
#
# 이 표는 "한 팀이 최소한 이 정도는 갖춰야 하는" 포지션별 필수 슬롯
# 목표치다(주전 11명이 이미 GK1/CB2/LB1/RB1/CDM1/CM1/CAM1/LW1/RW1/ST1을
# 채우므로, 이 표는 그 위에 GK·CM 백업까지 포함한 "합계" 기준선). 합
# 13자리 — 등급별 스쿼드 목표치(22~28명)에서 이 13자리를 먼저 채우고,
# 남는 자리는 기존 roll_bench_position()으로 그룹 비율만 지켜 자유롭게
# 채운다(신민용 표현: "필수 슬롯 채우고 남은 자리는 전술/랜덤/유망주로").
_SLOT_TARGETS = [
    ("GK", 2), ("CB", 2), ("LB", 1), ("RB", 1),
    ("CDM", 1), ("CM", 2), ("CAM", 1),
    ("LW", 1), ("RW", 1), ("ST", 1),
]
# [2026-09 신설, 신민용+GPT 협업: "_transfer_market이 포지션을 안 보고
# 사고팔아 팀 편중이 심하다"] compute_slot_deficiencies와 같은 표를
# O(1) 목표치 조회용으로도 쓴다 — 아래 두 가중치 함수, 그리고
# ai_lifecycle._transfer_market의 포지션 카운트 캐시가 참조한다.
_SLOT_TARGET_MAP = dict(_SLOT_TARGETS)


def position_demand_weight(count, target):
    """[2026-09 신설, 신민용+GPT 협업: "GK 0명인데 일반적인 선호도보다
    우선해야 한다", "CB 7명인데 또 사는 상황과 GK 1명뿐인 상황은 완전히
    다르게 취급해야 한다"] _transfer_market의 목적지(매수) 선택 가중치에
    곱하는 함수 — count(그 팀의 그 포지션 현재 인원)가 target(_SLOT_
    TARGETS 기준 목표치) 대비 부족할수록 최대 4배까지 끌어당기고
    (count=0이면 항상 4.0 — target 크기와 무관하게 "완전히 없음"은 가장
    강한 신호), 과잉일수록 완만하게 억제한다(0에 수렴은 하지 않음 —
    아주 좋은 조건이면 그래도 성사될 여지는 남겨둔다. 완전 차단은
    formation_logic._greedy_fill_slots의 GK 경계 같은 별개 안전장치가
    필요할 때만 쓴다).

    target이 0 이하(=_SLOT_TARGETS에 없는 포지션 — LM/RM/DM/AM/SW/LWB/
    RWB/CF 등)면 이 기능 적용 범위 밖이라 항상 중립(1.0)을 돌려준다 —
    compute_slot_deficiencies와 완전히 같은 범위."""
    if target <= 0:
        return 1.0
    if count < target:
        return 1.0 + 3.0 * (target - count) / target
    excess = count - target
    return 1.0 / (1.0 + 1.5 * excess / target)


def position_sell_weight(count, target):
    """position_demand_weight의 매도(sell) 쪽 짝 — [2026-09 신설, 신민용
    리포트: "매수만 막으면 CB 8명인 팀이 계속 CB를 들고 있으면서 다른
    포지션을 못 사는 문제가 생긴다"] mover(누가 팔리는가) 선정 가중치에
    곱해서, 과잉 포지션 선수는 더 잘 팔리고 부족하거나 딱 맞는 포지션
    선수는 덜 팔리게(보호) 만든다. target 범위는 position_demand_weight와
    동일(_SLOT_TARGETS 10개 핵심 포지션만, 그 외는 중립 1.0).

    [주의] "팔면 그 포지션 그룹이 0명이 되는" 절대 보호(마지막 GK 등)는
    이 함수보다 앞서 이미 별도로 처리된다(_do_one_transfer_cached의
    eligible 필터, _pos_category 그룹 기준) — 이 함수는 그 필터를 통과한
    후보들 사이의 상대적 판매 확률만 조정한다."""
    if target <= 0:
        return 1.0
    if count <= target:
        return max(0.3, count / target) if count > 0 else 0.3
    excess = count - target
    return 1.0 + 1.0 * excess / target


def compute_slot_deficiencies(current_positions):
    """current_positions(그 팀 현재 로스터의 position 문자열 리스트)를
    보고, _SLOT_TARGETS 대비 실제로 부족한 포지션만 [(position, 부족한
    인원수), ...] 형태로 반환한다(부족분이 없으면 빈 리스트).

    POSITION_COMPAT를 그대로 활용해 "완전히 같은 포지션이 아니어도
    커버 가능한 선수"를 먼저 소진시킨다 — 예를 들어 LB 목표가 1이고
    로스터에 순수 LB는 없지만 CB가 있다면(POSITION_COMPAT["LB"]에 CB가
    포함) 그 CB 한 명으로 LB 슬롯이 채워진 것으로 본다. 같은 선수가
    여러 슬롯에 중복으로 카운트되지 않도록, 한 번 배정에 쓰인 선수는
    로스터 사본(remaining)에서 즉시 제거한다.

    슬롯 처리 순서는 "이 포지션을 커버할 수 있는 포지션 종류가 적은
    순"(GK=자기 자신뿐이라 최우선, LW/RW처럼 대체 폭이 넓은 자리는
    나중)이다 — 대체 폭이 넓은 자리를 먼저 처리하면 정작 대체 불가능한
    자리(GK 등)가 필요한 선수를 그 넓은 자리가 먼저 채가 버릴 수 있다."""
    remaining = list(current_positions)
    deficiencies = []
    order = sorted(_SLOT_TARGETS,
                    key=lambda t: len(POSITION_COMPAT.get(t[0], [t[0]])))
    for pos, target in order:
        compat = POSITION_COMPAT.get(pos, [pos])
        # [2026-09 버그수정, 자체 검증 중 발견: "CB만 4명인 로스터에서
        # LB/RB가 둘 다 부족하다고 나오는데, CB 2명은 이미 CB 목표를
        # 채웠으니 나머지 2명은 LB/RB 쪽으로 넘어가야 맞다"] 정확히 같은
        # 포지션이라고 무조건 다 소진시키면 목표(target)를 넘는 surplus
        # 까지 여기서 다 없어져 버려서, 뒤에 처리되는 다른 포지션이 그
        # surplus를 POSITION_COMPAT로 이어받을 기회 자체가 사라진다 —
        # 정확한 매치는 딱 target개수까지만 소진하고 나머지는 remaining에
        # 그대로 둬야, surplus CB가 LB/RB 부족분을 실제로 메울 수 있다.
        exact_idx = [i for i, p in enumerate(remaining) if p == pos][:target]
        for i in sorted(exact_idx, reverse=True):
            del remaining[i]
        have = len(exact_idx)
        if have < target:
            need = target - have
            comp_idx = []
            for i, p in enumerate(remaining):
                if p in compat:
                    comp_idx.append(i)
                    if len(comp_idx) >= need:
                        break
            for i in sorted(comp_idx, reverse=True):
                del remaining[i]
            have += len(comp_idx)
        if have < target:
            deficiencies.append((pos, target - have))
    return deficiencies


# ─────────────────────────────────────────────
# [2026-08 신설, 신민용 요청: "선수 검색 소속팀 대회 기록에 그 해 이
# 선수가 주전/로테이션/대기/유망주 중 뭐였는지 연도별로 보여달라"]
# ─────────────────────────────────────────────
# 경기당 출전율(%)로 나누고 싶어했지만 AI 선수는 경기별 출전 기록을 안
# 남긴다(전세계 매주 수천 경기 × AI 2.6만 명을 다 기록하면 저장·연산
# 비용이 감당 안 됨) — 대신 "그 시즌 이 팀 로스터 안에서 OVR 순위가
# 몇 번째인가"로 근사한다. 비중은 주전 40% : 로테이션 30% : 대기 25% :
# 유망주 15%(신민용이 준 구간의 중앙값, 정규화 전 합 110 → 아래서 총합
# 으로 나눠 정확히 100%가 되게 함).
# [2026-08 수정, 신민용 요청: "마지막 구간(유망주 및 전력외)은 나이로
# 갈라야 한다"] 마지막 구간에 걸린 선수만 나이로 한 번 더 갈라 19세
# 이하만 "유망주"를 유지하고, 20세 이상은 "전력외"로 표시한다(이 게임
# 성장곡선이 25세까지 계속 크므로 — ai_lifecycle._AI_PEAK_START — 19세면
# 아직 성장 초반이라 "재원"이 맞고, 20세부턴 낮은 OVR이 "아직 안 커서"
# 보다 "지금 실력이 이 정도"에 더 가깝다고 봄). [2026-09 수정, 신민용
# 확정: "20살부터는 전력외라 뜨게 해달라"] 원래는 "대기"(3번째 구간)와
# 합쳐서 표시했는데, 발롱도르 참가도 설계 논의 중 "20~40% 구간(꾸준한
# 백업)"과 "사실상 전력외"는 성격이 다르다는 지적으로 별도 라벨을 신설—
# _ROLE_TIER_WEIGHTS의 "대기"는 이제 3번째 구간 전용이고, 이 마지막
# 구간의 성인 몫은 항상 "전력외"로 확정 분리된다.
#
# ai_lifecycle._snapshot_season_positions(매 시즌 전환마다 팀별 로스터를
# 이미 훑고 있음)가 그 자리에서 이 함수로 같이 계산해 ai_player_
# position_history.role에 영구히 남긴다 — 매번 다시 계산하지 않고
# "그 해 실제 로스터 기준"으로 한 번만 계산해 고정하는 것이 핵심(지금
# 로스터로 과거 연도를 되짚어 계산하면 그 사이 이적으로 로스터 자체가
# 달라져 있어 부정확함).
_ROLE_TIER_WEIGHTS = [("주전", 40), ("로테이션", 30), ("대기", 25), ("유망주", 15)]
# [2026-11-16 신설, 신민용 확정 — 역할 7단계] 선발 11명 밖 선수의 구간: 준주전 30%(팀 전체 인원 기준, 포지션 그룹에
# 비례 배분), 나머지 70%는 팀 전체 기준 로테이션 30 : 대기 25 : 유망주 15(유망주는 19세 이하만 — 아니면 전력외).
# 선발 11명은 예전 그대로 핵심·주전. 선발 정보가 없는 경로(군팀 등 started_ids 없음)는 예전 _ROLE_TIER_WEIGHTS 그대로.
_ROLE_NONXI_WEIGHTS = [("준주전", 30), ("로테이션", 30), ("대기", 25), ("유망주", 15)]
_SEMI_STARTER_SHARE = 0.30      # 선발 밖 인원 중 준주전 비율(팀 전체 기준, compute_squad_roles ③)
_ROLE_YOUNG_MAX_AGE = 19


# ─────────────────────────────────────────────
# [2026-09 신설, 신민용 확정: "39세 OVR78보다 24세 OVR76을 아주 조금
# 우선하게 하면 39세는 자연스럽게 로테이션으로 내려가고, 출전 감소 →
# 생산량 감소 → 다음 시즌 가치 감소 → 이적/방출/은퇴로 연결된다"]
# 역할·뎁스 산정 **전용** 나이 보정.
#
# [왜 여기에 두는가] 경기 엔진(match_sim.match_flow._select_lineup)에는
# 이미 _lineup_age_penalty가 있지만 그건 22세 이하만 깎는 단방향이고,
# 무엇보다 전세계 AI 경기는 선수 단위로 시뮬레이션되지 않는다
# (game_engine._sim_all_ai_matches는 팀 평균 OVR로 스코어만 만든다).
# 그래서 노장 보정은 경기 쪽이 아니라 "시즌 역할을 정하는" 이 쪽에
# 들어가야 실제로 효과가 있다 — 신민용 확정 사항.
#
# 곡선은 의도적으로 완만하다. OVR 78/39세(→70)가 OVR 76/24세(→76)에게
# 밀리는 정도이지, 노장을 스쿼드에서 지워버리는 크기가 아니다 —
# 진짜 월드클래스 노장(OVR 90대)은 여전히 주전으로 남는다.
_ROLE_AGE_PENALTY = {
    16: 5, 17: 5, 18: 4, 19: 3, 20: 2, 21: 1,
    32: 1, 33: 2, 34: 3, 35: 4, 36: 5, 37: 6, 38: 7, 39: 8,
}
_ROLE_AGE_PENALTY_OLD_MAX = 10   # 40세 이상 상한


def role_age_penalty(age):
    """역할/뎁스 산정에서 이 나이가 깎이는 "실질 경쟁력" 점수.
    None(나이 모름)이면 0 — 보정 없이 기존과 100% 동일하게 동작한다.
    22~31세는 0(전성기 구간)."""
    if age is None:
        return 0
    if age >= 40:
        return _ROLE_AGE_PENALTY_OLD_MAX
    return _ROLE_AGE_PENALTY.get(age, 0)


# [2026-09 재설계, 신민용 리포트: "인테르 밀란이 GK 96/89 둘 다 있는데
# 공격/미드필더에 90대가 몰려서 스쿼드 전체 OVR 등수로는 GK가 '주전'
# 컷(상위 ~36.4%=40/110)에 아예 못 든다"] 예전 compute_squad_roles는
# 포지션 구분 없이 스쿼드 전체를 OVR 하나로 줄세워 등수만 봤다 — 그런데
# 실제 베스트11 슬롯 배정(_greedy_fill_slots)은 포지션을 정확히 지키므로
# "실제로 그 자리에서 뛰는 선수"와 "주전이라고 표시되는 선수"가 어긋날
# 수 있었다. 포지션별 인원이 적을수록(GK가 최소 보장 2명이라 가장 취약)
# 그리고 다른 포지션에 고OVR 선수가 몰릴수록 더 쉽게 어긋난다.
#
# 이제 "주전" 여부는 percentile을 계산하지 않고 started_ids(그 호출부가
# 이미 _greedy_fill_slots로 구해둔 실제 슬롯 배정 결과)를 그대로 따른다
# — 정의상 100% 정확하고 별도 계산도 필요 없다. 나머지(로테이션/대기/
# 유망주/전력외) 등급만 포지션 카테고리(GK/DEF/MID/ATK, 이 파일의
# _pos_category와 동일 기준)로 나눠 그 그룹 안에서만 계산한다 — 그래야
# GK 백업이 미드필더/공격수 뎁스와 뒤섞여 손해보지 않는다. 그룹 인원이
# 적어(예: GK 백업 1~2명) percentile 자체가 무의미해지는 구간은 OVR
# 내림차순 등수를 그대로 티어에 매핑한다(1등=로테이션, 2등=대기, 이후는
# 전부 대기/유망주·전력외) — "GK 2명은 굳이 비율 계산하면 안 된다"는
# 지적을 그대로 반영.
#
# started_ids를 아직 못 구한 소규모 호출부(예: 시즌 중 이적 로그용
# "나가기 직전 역할" 계산 — 그 시점엔 formation/슬롯 배정을 다시 하지
# 않음)를 위해, started_ids를 안 넘기면 "주전" 등급까지 포함해 카테고리별
# percentile(기존 전체 비중 40/30/25/15)로 추정하는 폴백을 유지한다 —
# 이 폴백도 최소한 카테고리 간 OVR 크로스 오염(스쿼드 전체 대비 GK 등수)은
# 없앤다.
# [2026-09 신설, 신민용 확정: "핵심은 별도 역할이 아니라 주전 안에서
# 상위 핵심층 — 팀의 핵심 축 2~4명 정도가 자연스럽고 3명이 가장 적당,
# 4명부터는 핵심이라는 의미가 희석된다"] 주전(베스트11) 안에서 몇 명을
# "핵심"으로 세분할지. 주전 수가 적은 팀(스쿼드가 얇거나 포메이션 슬롯을
# 다 못 채운 팀)까지 3명을 고정하면 핵심 비중이 과해지므로 단계를 둔다.
_CORE_COUNT_BY_STARTERS = ((11, 3), (8, 2))   # (주전 수 하한, 핵심 인원)
_CORE_COUNT_MIN = 1                            # 7명 이하 → 1명


def _core_count(n_starters):
    for _lo, _n in _CORE_COUNT_BY_STARTERS:
        if n_starters >= _lo:
            return _n
    return _CORE_COUNT_MIN if n_starters >= 1 else 0


def compute_squad_roles(pool, started_ids=None):
    """pool: [(id, position, ovr, age), ...] — 한 팀 로스터 전체(주전+후보
    다 포함, 보통 22~25명). started_ids: 그 팀 베스트11 실제 슬롯 배정
    결과(_greedy_fill_slots)에서 뽑은 선수 id 집합 — 있으면 그 안의
    선수는 "주전"으로 확정하고, 그중 상위 몇 명은 "핵심"으로 세분한다.
    반환: {id: role_label}.

    [2026-09 신설] "핵심"은 주전의 상위 티어가 아니라 **주전 내부의 세부
    역할**이다(신민용 확정). 포지션군과 무관하게 베스트11 전체에서
    OVR − role_age_penalty(나이) 상위 N명을 뽑는다 — "반드시 포지션별로
    1명씩일 필요는 없다"는 원안 그대로다. GK를 미리 제외하거나 제한하는
    규칙은 일부러 넣지 않았다: 먼저 실제 포지션 분포를 측정하고 판단한다."""
    if not pool:
        return {}
    by_cat = {}
    for pid, pos, ovr, age in pool:
        by_cat.setdefault(_pos_category(pos or ""), []).append((pid, ovr, age))

    result = {}
    if started_ids:
        for pid in started_ids:
            result[pid] = "주전"
        # 핵심 선정 — 위 docstring 참고. 나이 보정은 티어 정렬(_assign)과
        # 완전히 같은 축을 쓴다.
        _n_core = _core_count(len(started_ids))
        if _n_core > 0:
            _starters = [(pid, ovr, age) for pid, pos, ovr, age in pool
                         if pid in started_ids]
            # [2026-11-16 버그수정] 동점 순서: id끼리 비교하되 내 선수("__ME__", 문자열)와 AI(정수)가 동점이면
            # 비교가 TypeError로 죽었다(내 역할 기록·오퍼 역할 계산 실패) — 종류(정수 먼저) → id 순. AI끼리 순서는 그대로.
            _starters.sort(key=lambda t: (-((t[1] or 0) - role_age_penalty(t[2])), isinstance(t[0], str), t[0]))
            for _pid_c, _o_c, _a_c in _starters[:_n_core]:
                result[_pid_c] = "핵심"

    def _assign(members, weights):
        total_w = sum(w for _label, w in weights)
        # [2026-09] members = (pid, ovr, age) — 위 _greedy_fill_slots와
        # 같은 나이 보정을 써야 "XI에 든 사람 = 주전"과 "그 아래 티어
        # 순서"가 같은 축에서 매겨진다.
        ordered = sorted(members, key=lambda t: -((t[1] or 0) - role_age_penalty(t[2])))
        n = len(ordered)
        for idx, (pid, _ovr, age) in enumerate(ordered):
            if n <= len(weights):
                # 인원이 적어 percentile이 의미 없는 구간 — 등수를 그대로
                # 티어에 매핑한다(1등=weights[0], 2등=weights[1], ...
                # 인원이 티어 수보다 적으면 마지막 남는 등수는 최하위 티어로).
                label = weights[min(idx, len(weights) - 1)][0]
            else:
                frac = (idx + 1) / n
                running = 0
                label = weights[-1][0]
                for lb, w in weights:
                    running += w
                    if frac <= running / total_w:
                        label = lb
                        break
            if label == "유망주" and not (age is not None and age <= _ROLE_YOUNG_MAX_AGE):
                label = "전력외"
            result[pid] = label

    if not started_ids:
        for _cat, members in by_cat.items():
            _assign(members, _ROLE_TIER_WEIGHTS)
        return result

    # [2026-11-16 신설, 신민용 확정 — 역할 7단계 ③] 선발 11명 밖 선수:
    #   1) 준주전 인원 K = 팀 전체 선발 밖 인원의 30%(반올림).
    #   2) K를 포지션 그룹(_pos_category) 인원에 비례해 나눈다 — 계통 반올림(아래 주석). 그룹 합 = K로 정확히 맞는다.
    #   3) 각 그룹에서 나이 보정 OVR(아래 _assign과 같은 축) 상위부터 준주전.
    #   4) 나머지는 팀 전체 한 줄로 로테이션 30 : 대기 25 : 유망주 15(유망주는 19세 이하만, 아니면 전력외 — _assign).
    # 예전처럼 포지션 그룹마다 따로 구간을 나누면 그룹이 2~4명뿐이라(선발 밖 선수의 69%) 등수 그대로 구간이 매겨져
    # 작은 그룹 선수가 거의 전부 한 칸씩 위 역할로 올라갔다(단위 테스트에서 확인).
    _eff = lambda t: (t[1] or 0) - role_age_penalty(t[2])
    _groups = {}
    for _cat, members in by_cat.items():
        rest = [(pid, ovr, age) for pid, ovr, age in members if pid not in started_ids]
        if rest:
            _groups[_cat] = sorted(rest, key=lambda t: -_eff(t))     # 안정 정렬 — _assign과 같은 순서
    _n_all = sum(len(v) for v in _groups.values())
    if _n_all == 0:
        return result
    _k_semi = int(_n_all * _SEMI_STARTER_SHARE + 0.5)
    # 그룹 배분 = 계통 반올림(systematic rounding) — 그룹 이름 순으로 정확 비례 몫(K × 그룹 인원 / 선발 밖 인원)을
    # 누적하고, 0~1 사이 오프셋 u를 더해 정수 경계를 넘는 수만큼 그 그룹 자리로 준다. 합계는 항상 정확히 K이고,
    # u가 팀마다 고르게 퍼지면 그룹별 기대 자리 = 정확 비례 몫이라 특정 포지션으로 쏠리지 않는다. u는 난수가 아니라
    # 선발 11명 id로 만든 결정적 값이다(같은 로스터면 늘 같은 결과, 전역 난수 미소비).
    # [단위 테스트] 정수 몫 + 최대 나머지·생-라게는 둘 다 GK(선발 밖 대개 2명 → 몫 0.6 안팎)를 거의 늘 1자리로 올려
    # GK 준주전이 정확 비례보다 +40~53% 많았다 — 팀마다 같은 몫이 반복되면 결정적 반올림은 한쪽으로만 치우친다.
    _names = sorted(_groups)
    _h = 0
    for _x in sorted(int(x) for x in started_ids if isinstance(x, int)):
        _h = (_h * 1000003 + _x) & 0xFFFFFFFF
    _u = ((_h * 2654435761) & 0xFFFFFFFF) / 4294967296.0
    _quota = {}
    _cum = 0
    _prev = 0
    for g in _names:
        _cum += _k_semi * len(_groups[g])                    # 누적 몫 × 선발 밖 인원(정수)
        _edge = int(_cum / _n_all + _u) if _cum < _k_semi * _n_all else _k_semi
        _quota[g] = min(len(_groups[g]), _edge - _prev)
        _prev = _edge
    _semi_ids = set()
    for g, v in _groups.items():
        for pid, _o, _a in v[:_quota[g]]:
            result[pid] = "준주전"
            _semi_ids.add(pid)
    _rest_all = [t for v in _groups.values() for t in v if t[0] not in _semi_ids]
    _assign(_rest_all, _ROLE_NONXI_WEIGHTS[1:])
    return result


# ─────────────────────────────────────────────
# [2026-08 신설, 신민용 확정: "포메이션 20개 확장 + 스쿼드 적합도 시스템"]
# 팀 로스터가 특정 포메이션 슬롯 구성에 얼마나 잘 맞는지를 계산한다.
# ai_lifecycle._update_formations_and_fit()(시즌 전환 시 모든 팀의
# 포메이션 재검토/formation_fit_bonus 캐시 갱신)과 game_engine._formation_
# bias()(경기 시뮬 보정, 캐시된 값만 읽음)가 이 모듈의 함수를 공용으로
# 쓴다 — Qt 의존성 없는 이 파일에 두는 이유는 파일 맨 위 docstring과
# 동일(헤드리스 환경에서도 import 가능해야 함).
# ─────────────────────────────────────────────
_MISMATCH_RANK_CACHE: dict = {}


def _mismatch_rank(player_pos, slot_pos):
    """_best_slot_for_player와 동일한 우선순위 규칙으로 (선수 주포지션,
    배정된 슬롯) 한 쌍의 미스매치 등급을 구한다. 0=완벽 매치, 값이
    클수록 어색한 배치 — POSITION_MISMATCH_PENALTY 인덱스로 그대로 쓴다.

    [2026-09 성능, 신민용 리포트: "28주차/43주차 스냅샷이 오래 걸린다"]
    포지션 문자열 두 개만의 순수 함수인데(조합 수는 20×20 남짓으로 유한),
    팀 스쿼드 역할 계산(_greedy_fill_slots/_foot_swap_pass)이 전세계 1만
    1천 팀을 돌 때마다 호출된다 — 한 번의 스냅샷에서만 254만 회 호출됐다
    (실측 프로파일링). 아래 _mismatch_penalty/foot_fit_mult와 완전히 같은
    방식으로 메모이즈한다(POSITION_COMPAT는 상수라 값이 변할 일이 없어
    결과는 항상 동일)."""
    key = (player_pos, slot_pos)
    v = _MISMATCH_RANK_CACHE.get(key)
    if v is None:
        compat = POSITION_COMPAT.get(player_pos, [player_pos])
        if slot_pos in compat:
            v = compat.index(slot_pos)
        elif _pos_category(player_pos) == _pos_category(slot_pos):
            v = 4   # 카테고리만 일치 — _best_slot_for_player의 카테고리 폴백과 동일 등급
        else:
            v = 4   # 완전 폴백도 동일 등급(POSITION_MISMATCH_PENALTY 마지막 값 재사용)
        _MISMATCH_RANK_CACHE[key] = v
    return v


def _mismatch_penalty(player_pos, slot_pos):
    """[2026-09 성능] _mismatch_rank 결과를 POSITION_MISMATCH_PENALTY 값까지
    바로 뽑아 메모이즈한다. 예전 formation_fit_penalty가 슬롯마다 하던
    `idx = min(rank, len(POSITION_MISMATCH_PENALTY)-1)`까지 포함한 값이라
    결과가 완전히 동일하다."""
    key = (player_pos, slot_pos)
    v = _MISMATCH_PENALTY_CACHE.get(key)
    if v is None:
        rank = _mismatch_rank(player_pos, slot_pos)
        v = POSITION_MISMATCH_PENALTY[rank if rank < _PENALTY_LAST_IDX else _PENALTY_LAST_IDX]
        _MISMATCH_PENALTY_CACHE[key] = v
    return v


# ── 주발 적합도 ─────────────────────────────────────────────
# [2026-09 신설, 신민용 확정] 포지션 미스매치와 "완전히 별개의 축"이다.
#   유효 적합도 = OVR × (1 - 포지션 미스매치) × 주발 배율
# 두 축을 합치지 않는 이유: "LB 슬롯에 RB 선수"와 "LB 슬롯에 오른발 LB"는
# 서로 다른 현상이고, 신체특징 '다재다능'(mismatch_immune)은 앞쪽만
# 면역이다. 주발 축의 면역은 '양발'이 맡는다.
#
# 규칙(constants.FOOT_SIDED_SLOTS / FOOT_INVERTED_SLOTS):
#   LB·LWB 슬롯 + 오른발 / RB·RWB 슬롯 + 왼발  → 페널티
#   양발, 또는 foot='' (구세이브)               → 항상 1.0 (면제)
#   LW·RW·LM·RM 슬롯 + 반대발                  → 페널티 없음(정상)
#     └ 그중 sub_role이 "인버티드"면            → 소폭 보너스
#   중앙/GK 슬롯                                → 주발 무관
_FOOT_FIT_CACHE: dict = {}


def foot_fit_mult(slot_pos, foot, sub_role=""):
    """(슬롯 포지션, 주발, 세부역할) → 유효 적합도에 곱할 배율.
    조합 수가 유한해서 한 번 구하면 끝난다(_mismatch_penalty와 같은 방식)."""
    key = (slot_pos, foot, sub_role)
    v = _FOOT_FIT_CACHE.get(key)
    if v is None:
        v = _calc_foot_fit(slot_pos, foot, sub_role)
        _FOOT_FIT_CACHE[key] = v
    return v


def _calc_foot_fit(slot_pos, foot, sub_role):
    if not foot or foot == FOOT_BOTH:
        return 1.0                      # 양발 / 미배정 → 면제
    want = FOOT_SIDED_SLOTS.get(slot_pos)
    if want is not None:
        # [2026-10 5번 ③, constants.FOOT_PENALTY_V2_ENABLED] 켜져 있으면 FOOT_MISMATCH_PENALTY_V2(10%).
        return 1.0 if foot == want else (1.0 - _FOOT_PEN[0])
    inv = FOOT_INVERTED_SLOTS.get(slot_pos)
    if inv is not None and foot != inv and sub_role == "인버티드":
        return 1.0 + FOOT_INVERTED_BONUS
    return 1.0


_TIER_PEN_CACHE: dict = {}


def _tier_penalty(player_pos, slot_pos):
    """[2026-10 5번 ①, constants.POSITION_TIER_PENALTY_ENABLED] 포지션 거리 단계 감점(양방향 같은 값).
    GK가 끼면 예전 _mismatch_penalty 그대로(최적 배치에서 GK↔필드는 따로 사실상 금지)."""
    key = (player_pos, slot_pos)
    v = _TIER_PEN_CACHE.get(key)
    if v is None:
        import constants as _C
        pct = _C.POSITION_TIER_PCT
        a, b = player_pos, slot_pos
        if a == b:
            v = pct[0]
        elif a == "GK" or b == "GK":
            v = _mismatch_penalty(a, b)
        else:
            pair = {(a, b), (b, a)}
            if pair & set(_C.POSITION_TIER1_PAIRS):
                v = pct[1]
            elif pair & set(_C.POSITION_TIER2_PAIRS):
                v = pct[2]
            elif pair & set(_C.POSITION_TIER_SAME_FLANK):
                v = pct[3]
            elif ((a in _C.POSITION_TIER_DEF_LINE and b in _C.POSITION_TIER_ATT_LINE)
                  or (b in _C.POSITION_TIER_DEF_LINE and a in _C.POSITION_TIER_ATT_LINE)):
                v = pct[4]
            else:
                v = pct[3]
        _TIER_PEN_CACHE[key] = v
    return v


def _slot_value(pl, slot_pos):
    """그 선수를 그 슬롯에 뒀을 때의 유효 적합도.
    [2026-10 주포·부포] 부포 슬롯이면 OVR −1에 해당하는 미스매치(주발 배율은 그대로).
    [2026-10 5번 ①] POSITION_TIER_PENALTY_ENABLED면 포지션 거리 단계 감점 + 부포 경로(주포 경로와 부포
    경로 중 높은 값) — constants 주석 참고. 끄면 예전과 100% 같다."""
    if pl.get("my_skill"):               # [2026-12-25] 내 선수 부포 숙련도(subpos/my_subpos.py) — AI 선수에는 이 키가 없다
        return _my_slot_value(pl, slot_pos)
    pos = pl.get("position") or "CM"
    _sub = pl.get("sub_pos")
    _sub2 = pl.get("sub_pos2")
    _ovr = pl.get("ovr") or 0
    _foot = foot_fit_mult(slot_pos, pl.get("foot") or "", pl.get("sub_role") or "")
    if _sub2:
        # [2026-11-25 SUB_POS_V2] 부포 2개 — 부포마다 따로 계산해 가장 높은 값. 부포 자리 자체면 그 부포 값(부포 1개와 같은 규칙),
        # 아니면 주포 경로와 각 부포 경로(부포 OVR − 감점에서 그 자리까지의 거리 감점) 중 최대.
        _subs = (_sub, _sub2) if _sub else (_sub2,)
        if _TIER_ON[0]:
            for _s in _subs:
                if _s == slot_pos:
                    return _ovr * (1.0 - _sub_mult_pen(_ovr, pos, _s)) * _foot
            v = _ovr * (1.0 - _tier_penalty(pos, slot_pos))
            if slot_pos != "GK":
                from subpos import sub_positions as _sp_v
                for _s in _subs:
                    if _s != "GK":
                        v = max(v, (_ovr - _sp_v.sub_cost(pos, _s)) * (1.0 - _tier_penalty(_s, slot_pos)))
            return v * _foot
        for _s in _subs:
            if _s == slot_pos:
                return _ovr * (1.0 - _sub_mult_pen(_ovr, pos, _s)) * _foot
        return _ovr * (1.0 - _mismatch_penalty(pos, slot_pos)) * _foot
    if _TIER_ON[0]:
        if _sub and _sub == slot_pos:
            return _ovr * (1.0 - _sub_mult_pen(_ovr, pos, _sub)) * _foot
        v = _ovr * (1.0 - _tier_penalty(pos, slot_pos))
        if _sub and _sub != "GK" and slot_pos != "GK":
            from subpos import sub_positions as _sp_v
            v = max(v, (_ovr - _sp_v.sub_cost(pos, _sub)) * (1.0 - _tier_penalty(_sub, slot_pos)))
        return v * _foot
    return (_ovr
            * (1.0 - (_sub_mult_pen(_ovr, pos, _sub) if (_sub and _sub == slot_pos)
                      else _mismatch_penalty(pos, slot_pos)))
            * _foot)


def _my_slot_value(pl, slot_pos):
    """[2026-12-25 신설, 신민용 확정] 내 선수의 그 자리 유효 적합도 — 숙련도 0이면 부포가 없을 때, 100이면 부포일 때(위
    _slot_value의 부포 규칙)와 같은 값이고 그 사이는 직선이다. 부포(익히는 자리)가 여럿이면 가장 높은 값."""
    from subpos.my_subpos import effective
    from subpos import sub_positions as _sp_v
    pos = pl.get("position") or "CM"
    _ovr = pl.get("ovr") or 0
    _pen = _tier_penalty(pos, slot_pos) if _TIER_ON[0] else _mismatch_penalty(pos, slot_pos)
    main_v = best = _ovr * (1.0 - _pen)
    for _s, _k in pl["my_skill"]:
        if _s == slot_pos:
            full = _ovr * (1.0 - _sub_mult_pen(_ovr, pos, _s))
        elif _TIER_ON[0] and slot_pos != "GK" and _s != "GK":
            full = (_ovr - _sp_v.sub_cost(pos, _s)) * (1.0 - _tier_penalty(_s, slot_pos))
        else:
            continue
        best = max(best, effective(main_v, full, _k))
    return best * foot_fit_mult(slot_pos, pl.get("foot") or "", pl.get("sub_role") or "")


# 스위치 값은 모듈 로딩 때 한 번 읽는다(핫루프). 테스트·러너가 constants를 바꾼 뒤엔 refresh_tier_switch().
_TIER_ON = [False]
_FOOT_PEN = [FOOT_MISMATCH_PENALTY]


# [2026-11 성능 2차] _slot_value 재사용 — 전 팀 선발 배치(team_plan.optimal_lineup_slots)가 한 번 돌 때마다
# 팀당 "슬롯 11개 × 선수 약 25명"으로 _slot_value를 부른다(전 세계 한 바퀴 약 300만 번, 1년에 다섯 바퀴 이상).
# _slot_value의 답은 선수의 다섯 값(포지션·부포·OVR·주발·세부역할)과 슬롯 이름만으로 정해지므로, 그 여섯 값이
# 같으면 예전에 구한 값을 그대로 쓴다. 값 자체는 아래 slot_value_by_key가 _slot_value를 그대로 불러서 구한다
# (식을 따로 베껴 두지 않는다 — 식이 바뀌면 같이 바뀐다).
#   · 선수 키: slot_value_key(pl) — _slot_value가 읽는 필드 전부, 읽는 방식(기본값)도 같다.
#   · 설정이 바뀌면(스위치·감점 상수) 통째로 버린다: refresh_tier_switch()와 slot_value_memo()의 서명 검사.
_SLOT_VALUE_MEMO: dict = {}      # (선수 키, 슬롯) → _slot_value
_SLOT_KEY_INTERN: dict = {}      # 선수 키 → 같은 내용의 대표 튜플(배치 재사용 키의 메모리를 줄인다)
_SLOT_VALUE_SIG = [None]


def slot_value_key(pl):
    """_slot_value(pl, 슬롯)가 선수 dict에서 읽는 값 전부. 이 키가 같은 두 선수는 어느 슬롯에서든 값이 같다."""
    k = (pl.get("position") or "CM", pl.get("sub_pos"), pl.get("ovr") or 0,
         pl.get("foot") or "", pl.get("sub_role") or "", pl.get("sub_pos2"))   # [2026-11-25] 두 번째 부포
    _ms = pl.get("my_skill")
    if _ms:
        k += (_ms,)                      # [2026-12-25] 내 선수만 — 부포 숙련도
    return _SLOT_KEY_INTERN.setdefault(k, k)


def slot_value_memo():
    """(선수 키, 슬롯) → 값 dict. 설정이 지난번과 다르면 비워서 돌려준다(True = 방금 비웠다)."""
    import constants as _C
    sig = (_TIER_ON[0], _FOOT_PEN[0], _C.SUB_POS_OVR_COST, POSITION_MISMATCH_PENALTY[1],
           getattr(_C, "POSITION_TIER_PCT", None),
           getattr(_C, "SUB_POS_V2", False), getattr(_C, "SUB_POS_COST_MODE", "A"))   # [2026-11-25 SUB_POS_V2]
    if sig != _SLOT_VALUE_SIG[0]:
        _SLOT_VALUE_MEMO.clear()
        _SLOT_KEY_INTERN.clear()
        _SLOT_VALUE_SIG[0] = sig
        return _SLOT_VALUE_MEMO, True
    return _SLOT_VALUE_MEMO, False


def slot_value_by_key(k, slot_pos):
    """선수 키로 _slot_value를 그대로 계산한다(재사용 값이 없을 때만 불린다)."""
    return _slot_value({"position": k[0], "sub_pos": k[1], "ovr": k[2], "foot": k[3], "sub_role": k[4],
                        "sub_pos2": k[5], "my_skill": (k[6] if len(k) > 6 else None)}, slot_pos)


def refresh_tier_switch():
    import constants as _C
    _TIER_ON[0] = bool(getattr(_C, "POSITION_TIER_PENALTY_ENABLED", False))
    _TIER_PEN_CACHE.clear()
    # [2026-10 5번 ③] 풀백·윙백 자리 반대발 감점 — 스위치가 꺼져 있으면 예전 FOOT_MISMATCH_PENALTY 그대로.
    _FOOT_PEN[0] = (_C.FOOT_MISMATCH_PENALTY_V2 if getattr(_C, "FOOT_PENALTY_V2_ENABLED", False)
                    else FOOT_MISMATCH_PENALTY)
    _FOOT_FIT_CACHE.clear()
    _SLOT_VALUE_MEMO.clear()        # [2026-11 성능 2차] 스위치가 바뀌면 _slot_value 값도 달라진다
    _SLOT_KEY_INTERN.clear()
    _SLOT_VALUE_SIG[0] = None


refresh_tier_switch()


def _foot_bench_swap(slot_filled, slots_only, candidates):
    """[2026-09 신설, D단계 실험 — constants.FOOT_BENCH_SWAP] 좌우 슬롯의
    선발을 벤치 후보와 교체한다. 위 _foot_swap_pass가 이미 뽑힌 11명
    안에서만 자리를 바꾸는 것과 달리, 여기서는 선발 11명 자체가
    재구성된다 — "OVR 90 오른발 LB를 빼고 OVR 60 왼발 LB를 넣을
    것인가"라는 실력과 주발의 트레이드오프가 여기서 처음 생긴다.

    교체 조건은 두 가지뿐이다:
      - 포지션 적합도(rank)가 나빠지지 않을 것
      - 그 슬롯의 유효 적합도가 실제로 좋아질 것
    유효 적합도가 OVR x (1-포지션미스매치) x 주발배율이므로, 얼마나
    큰 OVR 차이까지 뒤집히는지는 FOOT_MISMATCH_PENALTY가 정한다."""
    placed = {id(p) for p in slot_filled if p is not None}
    pool = [c for c in candidates if id(c) not in placed]
    if not pool:
        return 0
    swaps = 0
    for i in range(len(slots_only)):
        si = slots_only[i]
        if si not in FOOT_SIDED_SLOTS and si not in FOOT_INVERTED_SLOTS:
            continue
        a = slot_filled[i]
        if a is None:
            continue
        if _POS_CATEGORY_GET(si, "ATK") == "GK":
            continue
        base_rank = slot_rank(a, si)          # [2026-10 주포·부포] 부포 슬롯이면 SUB_POS_RANK
        best, best_v = None, _slot_value(a, si)
        for q in pool:
            pq = q.get("position") or "CM"
            if _POS_CATEGORY_GET(pq, "ATK") == "GK":
                continue
            if slot_rank(q, si) > base_rank:
                continue        # 포지션 적합도를 깎으면서까지 발을 맞추지 않는다
            v = _slot_value(q, si)
            if v > best_v + 1e-9:
                best, best_v = q, v
        if best is not None:
            slot_filled[i] = best
            best["_slot_idx"] = i
            a.pop("_slot_idx", None)
            pool.remove(best)
            pool.append(a)
            swaps += 1
    return swaps


def _foot_swap_pass(slot_filled, slots_only, candidates=None):
    """[2026-09 신설] _greedy_fill_slots의 배정이 끝난 뒤, 좌우 슬롯의
    반대발 배정만 교환으로 바로잡는다.

    [왜 배정 단계가 아니라 사후 교환인가] 실측 결과 좌우 슬롯 반대발
    배정 5,362건 중 절반 이상이 "같은 포지션에 발 맞는 대체자가 팀에
    있는데 OVR 내림차순 그리디가 반대발 쪽을 먼저 집은" 경우였다.
    그런데 이건 항상 발 맞는 쪽으로 고정하면 안 된다 — OVR 90 오른발
    LB와 OVR 60 왼발 LB라면 90이 맞다. 즉 이 선택은 페널티 크기를
    알아야만 판단할 수 있어서, 유효 적합도 비교로만 풀린다.
    한편 _greedy_fill_slots의 3단계 구조 자체는 예전 실제 버그들
    (GK가 ST 슬롯을 가로채는 연쇄 오배치 등)을 고치며 만들어진 것이라
    건드리지 않는다 — 그래서 3단계는 그대로 두고, 그 결과에 대고
    "포지션 rank 합을 나쁘게 만들지 않는 교환"만 얹는다.

    파라미터가 둘 다 0이면 즉시 반환하므로 완전 무동작이 된다
    (같은 월드 A/B의 OFF 기준선이 이 조기 반환 하나로 만들어진다)."""
    if FOOT_MISMATCH_PENALTY <= 0 and FOOT_INVERTED_BONUS <= 0:
        return
    n = len(slots_only)
    sided = [i for i in range(n)
             if slots_only[i] in FOOT_SIDED_SLOTS or slots_only[i] in FOOT_INVERTED_SLOTS]
    if not sided:
        return
    _rank = slot_rank                   # [2026-10 주포·부포] 선수 dict 기준(부포 슬롯 0) — 부포 없으면 예전과 같음
    for _round in range(3):             # 연쇄 개선용 소수 반복(보통 1회로 끝)
        moved = False
        for i in sided:
            a = slot_filled[i]
            if a is None:
                continue
            si = slots_only[i]
            for j in range(n):
                if j == i:
                    continue
                b = slot_filled[j]
                if b is None:
                    continue
                sj = slots_only[j]
                # GK 경계는 어떤 경우에도 넘지 않는다(_greedy_fill_slots의
                # 3단계 마지막 수단이 지키는 것과 같은 불변식).
                if (_POS_CATEGORY_GET(si, "ATK") == "GK"
                        or _POS_CATEGORY_GET(sj, "ATK") == "GK"
                        or _POS_CATEGORY_GET(a.get("position") or "CM", "ATK") == "GK"
                        or _POS_CATEGORY_GET(b.get("position") or "CM", "ATK") == "GK"):
                    continue
                # 포지션 적합도(rank) 합이 나빠지는 교환은 금지 —
                # 주발이 포지션 판정 구조를 뒤집지 않는다는 원칙.
                if (_rank(a, sj) + _rank(b, si)) > (_rank(a, si) + _rank(b, sj)):
                    continue
                if (_slot_value(a, sj) + _slot_value(b, si)
                        > _slot_value(a, si) + _slot_value(b, sj) + 1e-9):
                    slot_filled[i], slot_filled[j] = b, a
                    a["_slot_idx"], b["_slot_idx"] = j, i
                    moved = True
                    a = slot_filled[i]
                    if a is None:
                        break
                    si = slots_only[i]
        if not moved:
            break
    if FOOT_BENCH_SWAP and candidates:
        # [D단계 실험] 벤치까지 열면 선발 11명 자체가 재구성된다.
        if _foot_bench_swap(slot_filled, slots_only, candidates):
            _foot_swap_pass(slot_filled, slots_only, None)   # 자리 재정렬만 1회


# [2026-10 신설, 신민용 확정 표: "LCB 왼발 / RCB 오른발"] 게임 포지션엔
# LCB/RCB 구분 없이 CB 하나뿐이고, 포메이션 화면은 같은 줄의 CB 슬롯을
# 슬롯 순서(=slots_only 인덱스 오름차순)대로 왼쪽부터 그린다
# (ui/formation_widget._pos_x_order가 CB끼리는 같은 값이라 안정 정렬).
# 그래서 CB 슬롯에 들어간 선수끼리만 왼발 → 양발/미배정 → 오른발 순으로
# 자리를 바꿔, 왼발 CB가 왼쪽 CB 자리에 서게 한다. 같은 "CB" 슬롯끼리의
# 교환이라 포지션 적합도·유효 적합도·선발 명단은 전혀 바뀌지 않는다.
# 주발 보정이 꺼진 기준선(두 파라미터 0)에서는 _foot_swap_pass와 똑같이
# 무동작이다.
_CB_FOOT_ORDER = {FOOT_LEFT: 0, FOOT_RIGHT: 2}


def _order_cb_by_foot(slot_filled, slots_only):
    if FOOT_MISMATCH_PENALTY <= 0 and FOOT_INVERTED_BONUS <= 0:
        return
    idxs = [i for i in range(len(slots_only))
            if slots_only[i] == "CB" and slot_filled[i] is not None]
    if len(idxs) < 2:
        return
    players = [slot_filled[i] for i in idxs]
    ordered = sorted(players, key=lambda pl: _CB_FOOT_ORDER.get(pl.get("foot") or "", 1))
    if ordered == players:
        return
    for i, pl in zip(idxs, ordered):
        slot_filled[i] = pl
        pl["_slot_idx"] = i


def prep_roster(roster):
    """[2026-09 성능 신설] 한 팀 로스터를 "OVR 내림차순 (포지션, OVR) 튜플
    리스트"로 한 번만 접어둔다.

    choose_formation은 같은 로스터에 대해 포메이션 20개를 평가하는데,
    예전엔 그 20번이 전부 로스터를 다시 정렬하고 dict에서 position/ovr을
    다시 꺼내고 있었다 — 정렬 결과도 꺼내는 값도 매번 완전히 동일하다.

    반환값은 formation_fit_penalty_prepped/choose_formation_prepped에
    그대로 넘긴다. 정렬 키(-ovr)와 안정 정렬 성질이 _greedy_fill_slots의
    것과 같으므로 배정 순서도 동일하다."""
    ordered = sorted(roster, key=lambda x: -(x.get("ovr", 0) or 0))
    # [2026-10 주포·부포] 세 번째 값 = 부포(없으면 None). 앞 두 값과 정렬은 예전 그대로다.
    return [(p.get("position", "CM"), (p.get("ovr", 0) or 0), _dict_sub(p)) for p in ordered]   # [2026-11-25] 2개면 튜플


def formation_fit_penalty_prepped(prepped, slots_key, slots):
    """prep_roster() 결과를 받는 formation_fit_penalty. slots_key는 표
    캐시 키(포메이션 이름을 그대로 쓰면 된다). 값은 formation_fit_penalty와
    완전히 동일하다 — 배정 3단계도 _greedy_fill_slots와 같은 순서다."""
    if not prepped or not slots:
        return 0.0
    pref, catslots = _slot_tables(slots_key, slots)
    n = len(slots)
    filled = [None] * n

    # 1) 정확한 포지션 호환 매치
    # [2026-10 주포·부포] 부포 보유자(묶음 세 번째 값)만 개인 선호 순서. 예전 2개짜리 묶음도 그대로 받는다.
    # [2026-12-21 성능 — 결과 동일] 슬롯 n개가 다 차면 남은 선수(벤치)는 1·2·3단계 어디서도 빈 슬롯을 못 찾으므로
    # 거기서 멈춘다. _has_sub는 벤치 선수 때문에만 True가 되면 결과가 같다 — 맞교환은 배치된 선수 중 부포 보유자가
    # 없으면 아무것도 안 하고(_fit_swap_pass), 부포 없는 선수의 미스매치는 두 경로가 같은 _mismatch_penalty다.
    _has_sub = False
    left = []
    nfill = 0
    for pl in prepped:
        got = -1
        _sub = pl[2] if len(pl) > 2 else None
        if _sub:
            _has_sub = True
        for i in (_pref_sub(slots_key, slots, pl[0], _sub) if _sub
                  else _pref_for(pref, slots, pl[0])):
            if filled[i] is None:
                got = i
                break
        if got >= 0:
            filled[got] = pl
            nfill += 1
            if nfill == n:
                break
        else:
            left.append(pl)

    if left and nfill < n:
        # 2) 카테고리 매치
        left2 = []
        for pl in left:
            got = -1
            for i in catslots.get(_POS_CATEGORY_GET(pl[0], "ATK"), ()):
                if filled[i] is None:
                    got = i
                    break
            if got >= 0:
                filled[got] = pl
            else:
                left2.append(pl)
        # 3) 남은 빈 슬롯에 순서대로
        if left2:
            it = iter(left2)
            for i in range(n):
                if filled[i] is None:
                    pl = next(it, None)
                    if pl is None:
                        break
                    filled[i] = pl

    total_ovr = 0.0
    weighted_penalty = 0.0
    _mp = _mismatch_penalty
    if _has_sub:
        # [2026-10 주포·부포] 부포 슬롯은 OVR −1에 해당하는 미스매치. 맞교환 보정은 이 경로의 목적함수
        # (OVR × (1 − 미스매치), 주발 없음)로 따로 돈다 — 실제 경기 배치(_slot_value)와 독립.
        # [2026-12-21 성능 — 결과 동일] 값은 묶음별 표(_fit_rows)에서 — 위 _FIT_ROWS 주석.
        _rows = _fit_rows()
        _fit_swap_pass(filled, slots, _rows)
        for slot_pos, pl in zip(slots, filled):
            if pl is None:
                continue
            ovr = pl[1]
            r = _rows.get(pl)
            if r is None:
                r = _rows[pl] = {}
            x = r.get(slot_pos)
            if x is None:
                x = _fit_cell(pl, slot_pos, r)
            weighted_penalty += ovr * x[0]
            total_ovr += ovr
    else:
        for slot_pos, pl in zip(slots, filled):
            if pl is None:
                continue
            ovr = pl[1]
            weighted_penalty += ovr * _mp(pl[0], slot_pos)
            total_ovr += ovr
    if total_ovr <= 0:
        return 0.0
    return weighted_penalty / total_ovr


def formation_fit_penalty(roster, slots):
    """roster: [{'position': pos, 'ovr': ovr}, ...] (스쿼드 전체, 보통
    20~25명 — 상위 OVR 11명이 자연스럽게 주전으로 뽑힌다. _greedy_fill_
    slots와 동일한 알고리즘이라 "이 시즌 실제 주전 슬롯 배정"과 항상
    같은 기준으로 계산된다).
    slots: FORMATION_SLOTS[formation] (길이 11).
    반환: OVR 가중 평균 미스매치 페널티(0.0~0.15, POSITION_MISMATCH_
    PENALTY 범위 그대로) — 낮을수록 이 스쿼드가 이 포메이션에 잘 맞는다.

    [2026-09] 같은 로스터로 여러 포메이션을 평가할 때는 prep_roster() +
    formation_fit_penalty_prepped()를 쓰는 쪽이 훨씬 싸다(정렬 1회).
    이 함수는 그 조합의 얇은 래퍼로 남겨 기존 호출부(intl_engine 등)를
    그대로 지원한다."""
    if not roster or not slots:
        return 0.0
    return formation_fit_penalty_prepped(prep_roster(roster), tuple(slots), slots)


def formation_fit_norm(avg_penalty, max_penalty=0.15):
    """formation_fit_penalty() 결과(0~0.15)를 여러 포메이션 후보를 서로
    비교하는 선택 로직용으로 0~1 정규화한다 — 낮은 페널티일수록 1에
    가깝다(스쿼드가 잘 맞는 포메이션일수록 점수가 높다)."""
    if max_penalty <= 0:
        return 1.0
    return max(0.0, min(1.0, 1.0 - avg_penalty / max_penalty))


def formation_fit_bonus(avg_penalty):
    """[2026-08 신설, 신민용 확정: "포메이션 적합도는 선수 능력치를 직접
    올리는 게 아니라 팀 전술 효율 보정으로만 쓴다"] formation_fit_penalty()
    결과를 경기 시뮬레이션(game_engine._formation_bias)에 더해지는
    ±constants.SQUAD_FORMATION_FIT_MAX 범위의 보너스로 변환한다.
    SQUAD_FORMATION_FIT_BASELINE_PENALTY(평균적인 어긋남 정도)보다 덜
    어긋나면 +, 더 어긋나면 - — 실력차(OVR)를 뒤집을 정도로 크지 않게
    club_strength/prestige 재조정 때와 같은 원칙으로 상한을 걸었다."""
    from constants import (SQUAD_FORMATION_FIT_MAX,
                           SQUAD_FORMATION_FIT_BASELINE_PENALTY,
                           SQUAD_FORMATION_FIT_PENALTY_SPAN)
    raw = (SQUAD_FORMATION_FIT_BASELINE_PENALTY - avg_penalty) / SQUAD_FORMATION_FIT_PENALTY_SPAN
    return max(-SQUAD_FORMATION_FIT_MAX,
               min(SQUAD_FORMATION_FIT_MAX, raw * SQUAD_FORMATION_FIT_MAX))


def manager_style_fit(formation_name, style_attack=None, style_buildup=None,
                      style_press=None, tendency=None):
    """[2026-09 신설 — 감독 시스템 ②단계] 감독 성향과 이 포메이션의 궁합
    (0.0~1.0). 신민용 확정 방식대로 후보 목록을 DB에 저장하지 않고 매번
    성향에서 계산한다.

    세 축을 각각 "성향 목표 위치"와 "포메이션 위치"의 거리로 재고,
    MANAGER_STYLE_FIT_WEIGHTS로 가중 평균한다. 축별 척도가 다르므로
    정규화 분모도 다르다 — 공격 축은 FORMATION_STYLE이 ±1.5, 성향
    (TACTIC_TENDENCY_LEAN)도 ±1.5라 최대 거리 3.0이고, 빌드업/압박 축은
    양쪽 다 ±1.0이라 최대 거리 2.0이다.

    style_attack이 None이면 tendency(기존 TACTIC_TENDENCIES 문자열)로
    폴백한다 — 감독이 아직 없는 팀·구세이브를 위한 하위호환 경로이며,
    이 경우 빌드업/압박 축은 중립(MIXED/MID_BLOCK)으로 본다. 그러면
    결과가 기존 tendency_fit과 같아지도록 가중치가 맞춰져 있지는 않지만,
    중립 축은 모든 포메이션에서 비슷한 값을 주므로 순위에 거의 영향이
    없다(아래 호환성 주석 참고)."""
    from constants import (FORMATION_STYLE, FORMATION_BUILDUP, FORMATION_PRESS,
                           TACTIC_TENDENCY_LEAN, MANAGER_BUILDUP_LEAN,
                           MANAGER_PRESS_LEAN, MANAGER_STYLE_FIT_WEIGHTS)
    atk_key = style_attack or tendency or "BALANCED"
    lean_atk = TACTIC_TENDENCY_LEAN.get(atk_key, 0.0)
    lean_bld = MANAGER_BUILDUP_LEAN.get(style_buildup or "MIXED", 0.0)
    lean_prs = MANAGER_PRESS_LEAN.get(style_press or "MID_BLOCK", 0.0)

    fit_atk = max(0.0, 1.0 - abs(lean_atk - FORMATION_STYLE.get(formation_name, 0.0)) / 3.0)
    fit_bld = max(0.0, 1.0 - abs(lean_bld - FORMATION_BUILDUP.get(formation_name, 0.0)) / 2.0)
    fit_prs = max(0.0, 1.0 - abs(lean_prs - FORMATION_PRESS.get(formation_name, 0.0)) / 2.0)
    w = MANAGER_STYLE_FIT_WEIGHTS
    return w["attack"] * fit_atk + w["buildup"] * fit_bld + w["press"] * fit_prs


def formation_back_family(name):
    """[2026-10 확정] 포메이션 계열 — CB 슬롯 2개면 "back4", 3개면 "back3"(3백·5백)."""
    from constants import FORMATION_SLOTS
    slots = FORMATION_SLOTS.get(name) or []
    return "back3" if slots.count("CB") >= 3 else "back4"


def alt_formations(prepped, current_formation, tendency, style=None, family=None,
                   family_bonus=0.0, k=8):
    """[2026-10-30 2차, 신민용 승인] 대체 포메이션 — choose_formation_prepped와 같은 점수식
    (선수단 적합도·감독 성향 가중치·계열 가산)에서 무작위 몫만 기댓값(0.5)으로 고정해 순위를 매긴
    상위 k개(현재 포메이션 제외). 난수를 쓰지 않는다. 반환: 튜플(점수 높은 순)."""
    from constants import FORMATION_SLOTS, FORMATION_SCORE_WEIGHTS
    w = FORMATION_SCORE_WEIGHTS
    _sa = (style or {}).get("style_attack")
    _sb = (style or {}).get("style_buildup")
    _sp = (style or {}).get("style_press")
    scored = []
    for name, slots in FORMATION_SLOTS.items():
        sf = formation_fit_norm(formation_fit_penalty_prepped(prepped, name, slots))
        tf = manager_style_fit(name, style_attack=_sa, style_buildup=_sb, style_press=_sp,
                               tendency=tendency)
        score = w["squad_fit"] * sf + w["tendency_fit"] * tf + w["random"] * 0.5
        if family is not None and formation_back_family(name) == family:
            score += family_bonus
        scored.append((score, name))
    scored.sort(key=lambda t: -t[0])
    return tuple(n for _s, n in scored if n != current_formation)[:k]


def choose_formation_prepped(prepped, current_formation, tendency, rng=None,
                             style=None, family=None, family_bonus=0.0, allowed=None):
    """prep_roster() 결과를 받는 choose_formation. 점수 계산·정렬·후보
    선정·랜덤 소비 순서가 choose_formation과 완전히 동일하다 — 포메이션
    하나당 _rng.random()을 정확히 한 번씩, FORMATION_SLOTS 순서대로
    소비하고 마지막에 _rng.choices를 한 번 부른다.

    [2026-09 확장 — 감독 시스템 ②단계] style을 넘기면 성향 점수를 감독
    3축(manager_style_fit)으로 계산한다. 안 넘기면 예전처럼 tendency 한
    축만 본다 — **난수 소비 패턴은 양쪽이 완전히 동일**하다(점수 값만
    달라진다). 이건 의도적이다: 이 게임은 같은 시드에서 같은 결과가
    나오는 것을 QA로 검증하는데, 난수 호출 횟수가 경로마다 달라지면
    그 뒤 모든 것이 밀린다.

    style: {"style_attack":..., "style_buildup":..., "style_press":...}
           (database.get_team_manager()가 돌려주는 행을 그대로 넣어도 된다)
    family/family_bonus: [2026-10 확정] 감독 포메이션 계열("back4"/"back3")과
           그 계열 포메이션에 더할 점수. None이면 가산 없음(대표팀).
           점수 값만 바뀌고 난수 소비 패턴은 그대로다.
    allowed: [2026-10-30 2차] None이 아니면 이 집합에 든 포메이션만 후보(점수·난수 소비는 20개
           전부 그대로 계산한 뒤 거른다). 남는 후보가 없으면 현재 포메이션을 그대로 돌려준다
           (빈 칸이 있는 포메이션을 고르지 않는다). None이면 예전과 같다.
    """
    import random as _random
    from constants import (FORMATION_SLOTS, FORMATION_SCORE_WEIGHTS,
                           FORMATION_CANDIDATE_TOP_N)
    _rng = rng or _random
    w = FORMATION_SCORE_WEIGHTS
    _w_squad, _w_tend, _w_rand = w["squad_fit"], w["tendency_fit"], w["random"]
    _sa = (style or {}).get("style_attack")
    _sb = (style or {}).get("style_buildup")
    _sp = (style or {}).get("style_press")
    _rand = _rng.random
    scored = []
    for name, slots in FORMATION_SLOTS.items():
        penalty = formation_fit_penalty_prepped(prepped, name, slots)
        squad_fit = formation_fit_norm(penalty)
        tendency_fit = manager_style_fit(name, style_attack=_sa, style_buildup=_sb,
                                         style_press=_sp, tendency=tendency)
        score = (_w_squad * squad_fit + _w_tend * tendency_fit
                 + _w_rand * _rand())
        if family is not None and formation_back_family(name) == family:
            score += family_bonus
        scored.append((score, name, penalty))
    scored.sort(key=lambda t: -t[0])
    if allowed is not None:
        scored = [t for t in scored if t[1] in allowed]
        if not scored:
            _cur = current_formation if current_formation in FORMATION_SLOTS else "4-4-2"
            return _cur, formation_fit_penalty_prepped(prepped, _cur, FORMATION_SLOTS[_cur])
    top = scored[:FORMATION_CANDIDATE_TOP_N] or scored
    weights = [max(0.01, s) for s, _n, _p in top]
    chosen_score, chosen_name, chosen_penalty = _rng.choices(top, weights)[0]
    return chosen_name, chosen_penalty


def formation_candidate_set(prepped, current_formation, tendency, style=None, family=None, family_bonus=0.0,
                            allowed=None):
    """[2026-11 신설, 신민용 확정 — 노장 이적 규칙 1 "최종 포메이션 후보"] 오프시즌 끝(_shuffle_formations)에
    이 팀이 쓸 포메이션 후보 — 현재 포메이션(재검토에 안 걸리면 유지) ∪ choose_formation_prepped의 상위
    FORMATION_CANDIDATE_TOP_N 후보(랜덤 항을 기댓값으로 둔 점수 순 = 결정론 점수 순). 랜덤 항 때문에 상위 N에
    "들 수도 있는" 포메이션까지 넣으면 팀당 평균 13.8개(20개 중)가 돼, 가장 불리한 후보 기준 판정이 사실상
    "하나라도 주전 미만이면 거절"이 된다(신민용: 지나치게 보수적이라 쓰지 않음) — 그래서 게임의 후보 정의
    (상위 N) 그대로 쓴다. 점수 계산은 choose_formation_prepped와 같고 **난수를 쓰지 않는다**."""
    from constants import (FORMATION_SLOTS, FORMATION_SCORE_WEIGHTS,
                           FORMATION_CANDIDATE_TOP_N)
    w = FORMATION_SCORE_WEIGHTS
    _w_squad, _w_tend, _w_rand = w["squad_fit"], w["tendency_fit"], w["random"]
    _sa = (style or {}).get("style_attack")
    _sb = (style or {}).get("style_buildup")
    _sp = (style or {}).get("style_press")
    det = []
    for name, slots in FORMATION_SLOTS.items():
        if allowed is not None and name not in allowed:
            continue
        penalty = formation_fit_penalty_prepped(prepped, name, slots)
        score = (_w_squad * formation_fit_norm(penalty)
                 + _w_tend * manager_style_fit(name, style_attack=_sa, style_buildup=_sb,
                                               style_press=_sp, tendency=tendency))
        if family is not None and formation_back_family(name) == family:
            score += family_bonus
        det.append((score, name))
    cur = current_formation if current_formation in FORMATION_SLOTS else "4-4-2"
    out = {cur}
    if det:
        det.sort(key=lambda t: (-t[0], t[1]))
        out.update(name for _sc, name in det[:FORMATION_CANDIDATE_TOP_N])
    return out


def choose_formation(roster, current_formation, tendency, rng=None, style=None):
    """[2026-08 신설, 신민용 확정: "score = squad_fit(60%) + tendency_fit(30%)
    + random(10%), 상위 몇 개 후보 중 가중 랜덤"] 시즌 전환 시 포메이션을
    재검토하는 팀에 대해 호출한다(재검토 여부 자체는 constants.
    FORMATION_REEVAL_PROB로 호출부에서 먼저 굴린다 — 이 함수는 "재검토
    한다면 무엇을 고를지"만 담당).
    roster: [{'position':pos,'ovr':ovr}, ...] 그 팀 스쿼드 전체.
    current_formation: 지금 쓰고 있는 포메이션(동점 시 유지 성향에 참고 가능,
    현재는 후보 풀에 포함만 시키고 특별 가중치는 안 둠).
    tendency: constants.TACTIC_TENDENCIES 중 하나.
    반환: (선택된 포메이션 이름, 그 포메이션의 formation_fit_penalty 값)
    — 후자는 호출부가 formation_fit_bonus() 캐싱에 바로 재사용한다."""
    return choose_formation_prepped(prep_roster(roster), current_formation, tendency,
                                     rng=rng, style=style)

# ─────────────────────────────────────────────
# 화면 배치용 행(밴드) 계산 (2026-09 신설)
# ─────────────────────────────────────────────
# [신민용 리포트 26번: "팀 검색 좌측엔 포메이션이 4-4-1-1이라 뜨는데 그림은
# 4-2-3-1 모양이다 — CAM 1명이 앞에 있고 뒤에 중앙 2명이 좌우로 있고 공격
# 3명. 포메이션 표시가 오류가 있네"]
#
# 원인: 피치에 원을 그릴 때 행을 "포지션 라벨"만 보고 나눴다
# (ui/formation_widget.py의 _row_key — CDM/CM→MID, CAM/LM/RM→MID2,
#  나머지(LW/RW/ST)→ATK). 그런데 같은 포지션 라벨이 포메이션에 따라 다른
# 밴드에 속한다:
#   4-3-3   : LW·RW는 ST와 함께 최전방 3명  → ATK가 맞다
#   4-2-3-1 : LW·RW는 CAM과 같은 "3" 밴드   → ATK가 틀리다(ST만 최전방)
# 라벨만으로는 이 둘을 구분할 수 없으므로, 라벨 기반 분류로는 어떤 값을
# 넣어도 항상 일부 포메이션이 틀린다.
#
# 실측(20개 포메이션 전수 대조): 13개가 자기 이름과 다른 모양으로 그려졌다.
#   4-4-1-1 → [4,2,3,1] (신민용님이 본 화면)   4-2-3-1 → [4,2,1,3]
#   4-4-2   → [4,2,2,2]                        3-5-2   → [5,3,2]
#   4-5-1   → [4,3,2,1]                        5-4-1   → [5,2,2,1]
#   3-4-3 · 3-4-1-2 · 3-4-2-1 · 3-5-1-1 · 4-1-2-1-2 · 4-1-4-1 · 4-3-3-ATT
#
# 해결: 포메이션 "이름"이 이미 밴드 구성을 정확히 담고 있으므로(4-2-3-1 =
# 4명/2명/3명/1명), 이름의 숫자로 슬롯 리스트를 순서대로 잘라 밴드를
# 만든다. FORMATION_SLOTS의 모든 값은 이미 뒤(수비)→앞(공격) 순서로
# 밴드별로 모여 있고 숫자 합이 정확히 10(=GK 제외)임을 20개 전부 확인했다.
#   4-2-3-1 → CB+CB+LB+RB | CDM+CDM | LW+CAM+RW | ST
#   3-5-2   → CB+CB+CB | LWB+CDM+CM+CM+RWB | ST+ST
# 이러면 "이름과 그림이 다를" 가능성이 구조적으로 사라진다(그림이 이름에서
# 파생되므로).
#
# 이름을 신뢰할 수 없는 경우(FORMATION_SLOTS에 없는 이름, 국제대회 스쿼드
# 처럼 slots를 직접 넘기는 경로, 숫자 합이 슬롯 수와 안 맞는 경우)엔 예전
# 라벨 기반 분류로 그대로 폴백한다 — 동작이 나빠지지 않는다.

_FALLBACK_ROW_DEF = ("DEF", ("CB", "LB", "RB", "LWB", "RWB", "SW"))
_FALLBACK_ROW_MID = ("MID", ("CDM", "CM", "DM"))
_FALLBACK_ROW_MID2 = ("MID2", ("CAM", "LM", "RM"))


def _fallback_row_key(pos):
    """예전(2026-09 이전) 라벨 기반 행 분류 — 폴백 전용."""
    if pos == "GK":
        return "GK"
    if pos in _FALLBACK_ROW_DEF[1]:
        return "DEF"
    if pos in _FALLBACK_ROW_MID[1]:
        return "MID"
    if pos in _FALLBACK_ROW_MID2[1]:
        return "MID2"
    return "ATK"


_FALLBACK_ROW_PRIORITY = {"ATK": 0, "MID2": 1, "MID": 2, "DEF": 3, "GK": 4}


def formation_row_bands(formation, slots):
    """슬롯을 화면 행(밴드)으로 묶어 **뒤(GK)→앞(공격)** 순서로 돌려준다.

    반환: [[(slot_idx, pos), ...], ...]  — 첫 행이 GK, 마지막 행이 최전방.
    slot_idx는 원본 slots 리스트에서의 인덱스(선수 매칭에 반드시 이 값을
    써야 한다 — 화면 순서와 원본 순서는 다르다).

    formation이 FORMATION_SLOTS의 이름이고 slots가 그 포메이션의 슬롯
    리스트와 정확히 같으면 이름의 숫자로 밴드를 나눈다(위 주석 참고).
    [2026-10 버그수정, 신민용 리포트: "2002 월드컵 국가 포메이션이 4-1-2-1-2라고
    적혀 있는데 그림은 LM·CAM·RM이 한 줄인 4-1-3-2다"] 국제대회 스쿼드는 슬롯
    구성은 그 포메이션과 같지만 순서가 저장된 주전 순서라 "정확히 같다" 조건에
    걸리지 않아 라벨 기반 폴백(LM·RM·CAM = 같은 줄)으로 빠졌다. 구성(개수)이
    같으면 포메이션 정의에서 라벨별 밴드를 읽어 그대로 나눈다 — 20개 포메이션
    모두 같은 라벨이 두 밴드에 걸치지 않으므로(전수 확인) 라벨만으로 밴드가
    하나로 정해진다. 구성이 다르면 예전 라벨 기반 분류로 폴백한다.
    """
    from collections import Counter
    from constants import FORMATION_SLOTS
    slots = list(slots or [])
    if not slots:
        return []

    canon = FORMATION_SLOTS.get(formation)
    if canon is not None and (list(canon) == slots or Counter(canon) == Counter(slots)):
        import re as _re
        nums = [int(x) for x in _re.findall(r"\d+", str(formation))]
        canon_rest = [p for p in canon if p != "GK"]
        if nums and sum(nums) == len(canon_rest):
            # 포메이션 정의(뒤→앞 순서)를 숫자대로 잘라 라벨 → 밴드 번호를 만든다.
            band_of = {}
            ambiguous = False
            cur = 0
            for bi, n in enumerate(nums):
                for p in canon_rest[cur:cur + n]:
                    if band_of.setdefault(p, bi) != bi:
                        ambiguous = True
                cur += n
            if not ambiguous:
                gk = [(i, p) for i, p in enumerate(slots) if p == "GK"]
                rest_bands = [[] for _ in nums]
                for i, p in enumerate(slots):
                    if p != "GK":
                        rest_bands[band_of[p]].append((i, p))
                bands = ([gk] if gk else []) + rest_bands
                return [b for b in bands if b]

    # ── 폴백: 예전 라벨 기반 분류 ──
    rows, order = {}, []
    for idx, pos in enumerate(slots):
        k = _fallback_row_key(pos)
        if k not in rows:
            rows[k] = []
            order.append(k)
        rows[k].append((idx, pos))
    # 예전 코드는 ATK가 먼저(위)였다 — 여기는 GK부터(뒤) 순서로 통일해서
    # 돌려주므로 우선순위를 역순으로 정렬한다(호출부가 뒤집을 필요 없음).
    order.sort(key=lambda k: -_FALLBACK_ROW_PRIORITY.get(k, 2))
    return [rows[k] for k in order]