# competition/cup_bracket_plan.py
# [2026-12-12 신설, 신민용 확정: "국내컵 A-2 + 2부 15주 제한"]
# 국내컵 대진 계획 — 부수별 팀 수와 챔스 참가팀 수만으로 라운드별 인원·늦은 합류·부전승·이름·주차를 미리 정한다.
# DB를 보지 않는 순수 계산이라 cup_engine(실제 진행)과 cup_plan(리그 일정용 예측)이 같은 결과를 쓴다.
#
# 확정 규칙
#   합류 순서(토큰): 5부 이하 부수별 → 3·4부(함께) → 2부 → 1부 챔스 미참가(1a) → 1부 챔스 참가(1b)
#   1. 합류 라운드에선 그 라운드 인원 전원 경기. 인원을 맞추려면 그 라운드에 합류할 부수의 일부·전부가
#      바로 다음 라운드에 합류한다(같은 부수 안 무작위 — 엔진이 뽑는다). 한 부수에서 늦출 팀 수 상한 없음(A-2).
#   2. 2부는 늦추지 않는다 — 1부 합류 라운드(하반기)로 밀리지 않고 상반기(늦어도 15주)에 전원 합류.
#   3. 마지막 합류 부수(보통 챔스팀)는 일부·전부가 16강(표준 강수)에 바로 합류할 수 있다.
#   4. 부전승은 마지막 수단 — 늦은 합류만으로 표준 강수에 못 맞출 때만 쓴다(1단계 계산 실패 시 2단계).
#      누구에게 줄지는 엔진이 정한다(상위 부수부터, 같은 부수 안 무작위).
#   5. 참가팀 수 = 표준 강수(16·8·4·2)인 소국은 처음부터 그 강수로 시작.
#   6. 추가 라운드 없음.
# 고르는 기준(사전식): 표준 강수 정확히 도달 → 가중 비용 최소
#   가중 비용 = 20×부전승 + 늦춘 팀 수 + 5×(16강 전 1부끼리 기대 경기) + 10×(16강 직행 일반 1부)
#   1부끼리 기대 경기는 "1부는 하위 부수와 먼저 짝" 대진에서 1부가 하위 부수를 0.8 확률로 이긴다고 보고 센다
#   (2026-12 1시즌 실측: 2부 상대 74%, 3부 91~93%). 결과(경기 결과)와 무관하게 인원은 계획대로 정해진다 —
#   한 경기 = 한 팀 탈락이므로.
# 같은 입력이면 항상 같은 계획(난수 없음). 구성별 캐시.

# [2026-12-12 확정, 신민용: "B안"] 1부 합류 전 라운드(상반기) 주차 — 라운드 수에 따라 칸을 고른다.
#   5개 이하: 5·7·9·12·15주(앞에서부터) — 연속 주 없음
#   6개(잉글랜드): 5·6·8·10·12·15주(2026-12-12 변경 — 아래 H1_WEEKS_6 주석). 예전 B안은 5·7·9·11·12·15주
# 2부는 어느 쪽이든 15주 이내. 이전 칸(5·6·7·9·12·15)은 리그가 촘촘한 6~8부 팀이 5·6·7주 연속 컵 주를 만나
# 날짜를 못 잡는 경우가 있었다(2026-12 1시즌 실측 2회 각 1건).
# [2026-12-12 변경, 신민용 승인: "잉글랜드 상반기 5·6·8·10·12·15주"] 6개(잉글랜드)는 5·7·9·11·12·15 →
# 5·6·8·10·12·15. 10시즌 검증에서 7주 예선(7·8부) 날짜 배정 실패가 나왔다 — 재현 계산상 7주를 쓰는 배치는 모두
# 7주 앞뒤 리그 경기와 겹쳐 실패. 국내컵은 5주차에 들어설 때 생기므로(game_engine) 첫 라운드는 5주보다 앞설 수
# 없다(4주로 잡았다가 2시즌 실측에서 2년째 대회가 멈춤 — 2026-12-12). 앞 4칸(5·6·8·10주)은 5~8부만 뛰는 예선이라
# 3·4부컵 주(10·13주)와 팀이 겹치지 않고, 3·4부가 합류하는 12주·2부가 합류하는 15주는 그대로다.
# 이 주차(잉글랜드 상반기 + 아래 짝수 해 하반기 33주)는 2026-12-12 10시즌 검증(시드 777·2026, 5부 이하 날짜 배정
# 실패 0건) 후 채택 — 스위치 없이 확정.
CUP_OPEN_WEEK = 5                               # 국내컵이 생성되는 주(game_engine 5주차 진입) — 모든 라운드 주는 이 주 이상
H1_WEEKS_UPTO5 = [5, 7, 9, 12, 15]
H1_WEEKS_6 = [5, 6, 8, 10, 12, 15]
H1_WEEKS = sorted(set(H1_WEEKS_UPTO5) | set(H1_WEEKS_6))   # 쓸 수 있는 상반기 칸 전체(검사용)
SMALL_WEEKS = [5, 6, 7]                         # 소국 예외(처음부터 16강·8강…) — 예전 국내컵과 같은 5·6·7주
H2_WEEKS = [30, 34, 35, 36, 38, 40, 42]         # 1부 합류 뒤 라운드(하반기) — 기본(연도 모를 때·홀수 해)
H2_BREAK_SLOT = 1                               # H2_WEEKS에서 A매치 기간 바로 뒤 칸(34주)의 자리


def h2_weeks_for_year(year=None):
    """[2026-12-12 변경, 신민용 승인: "짝수 해 하반기 30·33·35·36·38·40·42주"] 하반기 둘째 칸은 그 해 A매치
    기간(constants.club_blackouts_for_year) 바로 다음 주로 — 홀수 해(31~33주)는 34주 그대로, 짝수 해(31~32주)는
    33주. 짝수 해에 34주를 쓰면 33주에 리그가 다시 열려 34주 컵 경기가 33·35주 리그 경기 사이에 끼어 날짜를 못 잡는
    경우가 있었다(10시즌 검증 34주 실패 2건, 재현 계산으로 확인). 연도를 모르거나 A매치 기간이 없으면 기본값."""
    weeks = list(H2_WEEKS)
    if year is None:
        return weeks
    try:
        from constants import club_blackouts_for_year, day_to_week
        bl = club_blackouts_for_year(year)
    except Exception:
        return weeks
    if not bl:
        return weeks
    after = max(day_to_week(e) for _s, e in bl) + 1
    if weeks[H2_BREAK_SLOT - 1] < after < weeks[H2_BREAK_SLOT + 1]:
        weeks[H2_BREAK_SLOT] = after
    return weeks
STD_NAME = {2: "결승", 4: "4강", 8: "8강", 16: "16강", 32: "32강", 64: "64강"}
STD_CAP = 16
QUAL_MIN_TIER = 5

_W_BYE, _W_F11, _W_DIRECT_A = 20.0, 5.0, 10.0
_P1WIN = 0.8
_XB_PASSES = (0, 8, 64)                         # 라운드당 추가 부전승(짝 단위) 상한 — 앞 단계에서 못 맞출 때만 다음 단계
_CACHE = {}


def std_of(n):
    p = 1
    while p * 2 <= n and p * 2 <= STD_CAP:
        p *= 2
    return p


def make_tokens(tier_counts, n_cl):
    """tier_counts {부수: 팀 수}(참가 부수만), n_cl = 1부 중 챔스 참가팀 수 →
    [(토큰, 인원, 종류, [부수들])] 종류: L(2부 이하) / A(1부 챔스X) / B(1부 챔스)."""
    s = {t: n for t, n in tier_counts.items() if n}
    q = [(str(t), s[t], "L", [t]) for t in sorted(s, reverse=True) if t >= QUAL_MIN_TIER]
    mid = [t for t in (4, 3) if s.get(t)]
    if mid:
        q.append(("+".join(map(str, mid)), sum(s[t] for t in mid), "L", mid))
    if s.get(2):
        q.append(("2", s[2], "L", [2]))
    if s.get(1):
        b = min(n_cl, s[1])
        if s[1] - b:
            q.append(("1a", s[1] - b, "A", [1]))
        if b:
            q.append(("1b", b, "B", [1]))
    return q


def _play(P, n1, extra=0):
    """P명 중 (P%2 + 2·extra)명 부전승(1부 우선 — 엔진의 상위 부수 우선과 같은 방향), 나머지 경기.
    반환: (부전승, 1부끼리 기대 경기, 승자(=다음 라운드 인원), 1부 생존 기대)."""
    bye = P % 2 + 2 * extra
    b1 = min(bye, int(round(n1)))
    n1e, nle = n1 - b1, (P - bye) - (n1 - b1)
    cross = min(n1e, nle)
    f11 = max(0.0, (n1e - cross) / 2)
    return bye, f11, (P - bye) // 2 + bye, b1 + cross * _P1WIN + f11


def _search(q, std, xb):
    states = {(0, 0, 0): (0.0, [])}   # (승자, 승자 중 1부×10, 이월 1부×1000+이월 수) → (비용, 경로)
    for r, (tok, J, kind, _tiers) in enumerate(q):
        last = r == len(q) - 1
        dmax = 0 if (tok == "2" and not last) else J
        nxt = {}
        for (C, n1c10, carry), (wc, path) in states.items():
            cn1, cnum = divmod(carry, 1000)
            for d in range(dmax + 1):
                for x in range(xb + 1):
                    P = C + cnum + J - d
                    if x and P % 2 + 2 * x > P:
                        continue
                    n1 = n1c10 / 10 + cn1 + (J - d if kind != "L" else 0)
                    if P == 0:
                        if x:
                            continue
                        bye, f11, win, s1 = 0, 0.0, 0, 0.0
                    elif P == 1:
                        if x:
                            continue
                        bye, f11, win, s1 = 1, 0.0, 1, min(1.0, n1)
                    else:
                        bye, f11, win, s1 = _play(P, n1, x)
                    cost = wc + _W_BYE * bye + d + _W_F11 * f11 + (_W_DIRECT_A * d if (last and kind == "A") else 0)
                    key = (win, round(s1 * 10), (d if kind != "L" else 0) * 1000 + d)
                    if key not in nxt or cost < nxt[key][0]:
                        nxt[key] = (cost, path + [(r, d, P, bye)])
        states = nxt
    best = None
    for (C, n1c10, carry), (wc, path) in states.items():
        cn1, cnum = divmod(carry, 1000)
        P, n1, cost, ko = C + cnum, n1c10 / 10 + cn1, wc, []
        while P > std:
            bye, f, w, s1 = _play(P, n1)
            ko.append((P, bye))
            cost += _W_BYE * bye + _W_F11 * f
            P, n1 = w, s1
        key = (int(P != std), cost)
        if best is None or key < best[0]:
            best = (key, path, ko)
    return best


def make_plan(tier_counts, n_cl, year=None):
    """대진 계획. 반환 dict:
      N, std, direct_all(소국 예외), bye_total, late_total,
      소국 예외(direct_all): 토큰 단계 없이 첫 std 단계에 전원 합류(엔진이 처리).
    steps: [{"kind": "token"|"ko"|"std", "tok", "tiers", "new"(그 토큰 인원), "late"(다음 라운드로 미룬 수),
               "play"(그 라운드 인원, 0이면 경기 없는 단계), "bye", "name", "week", "half": 1|2}]
    토큰 단계의 play = 직전 승자 + 직전에 미룬 팀 + (new - late). ko/std 단계의 play = 그 라운드 인원.
    마지막 토큰에서 미룬 팀은 첫 ko/std 단계에 합류.
    year: 하반기 주차를 그 해 A매치 기간에 맞춘다(h2_weeks_for_year). 대진(인원·늦은 합류·부전승)은 연도와 무관."""
    h2_weeks = h2_weeks_for_year(year)
    key = (tuple(sorted(tier_counts.items())), int(n_cl), tuple(h2_weeks))
    if key in _CACHE:
        return _CACHE[key]
    q = make_tokens(tier_counts, n_cl)
    N = sum(x[1] for x in q)
    std = std_of(N)
    steps = []
    if N == std or N < 2:
        path, ko, direct_all = [], [], True
    else:
        for xb in _XB_PASSES:
            best = _search(q, std, xb)
            if not best[0][0]:
                break
        (_miss, _cost), path, ko = best
        direct_all = False
    h1 = h2 = qual = main = 0
    # 상반기(1부 합류 전) 라운드 수 → 칸 목록
    n_h1 = sum(1 for (r, d, P, bye) in path if q[r][2] == "L" and P and (P - bye) // 2 > 0)
    h1_weeks = SMALL_WEEKS if direct_all else (H1_WEEKS_UPTO5 if n_h1 <= len(H1_WEEKS_UPTO5) else H1_WEEKS_6)

    def wk(half):
        nonlocal h1, h2
        if half == 1:
            w = h1_weeks[h1] if h1 < len(h1_weeks) else h1_weeks[-1] + (h1 - len(h1_weeks) + 1)
            h1 += 1
        else:
            w = h2_weeks[h2] if h2 < len(h2_weeks) else h2_weeks[-1] + (h2 - len(h2_weeks) + 1)
            h2 += 1
        return w
    for (r, d, P, bye) in path:
        tok, J, kind, tiers = q[r]
        if P and (P - bye) // 2 == 0:
            # 그 라운드 인원 전원이 부전승 = 경기 없는 단계(팀은 그대로 다음 단계로) — 이름·주차 없음
            P, bye = 0, 0
        st = {"kind": "token", "tok": tok, "tiers": tiers, "new": J, "late": d, "play": P, "bye": bye,
              "name": None, "week": None, "half": 1 if kind == "L" else 2}
        if P:
            if kind == "L" and min(tiers) >= QUAL_MIN_TIER:
                qual += 1
                st["name"] = f"예선 {qual}라운드"
            else:
                main += 1
                st["name"] = f"{main}라운드"
            st["week"] = wk(st["half"])
        steps.append(st)
    for (P, bye) in ko:
        main += 1
        steps.append({"kind": "ko", "tok": None, "tiers": [], "new": 0, "late": 0, "play": P, "bye": bye,
                      "name": STD_NAME.get(P) if (P & (P - 1)) == 0 and P in STD_NAME else f"{main}라운드",
                      "week": wk(2), "half": 2})
    s = std
    while s >= 2:
        if direct_all:
            # 소국 예외 — 2부가 상반기에 합류해야 하므로 예전처럼 5·6·7주, 결승만 하반기 첫 칸
            half = 1 if s > 2 else 2
        else:
            half = 2
        steps.append({"kind": "std", "tok": None, "tiers": [], "new": 0, "late": 0, "play": s, "bye": 0,
                      "name": STD_NAME[s], "week": wk(half), "half": half})
        s //= 2
    plan = {"N": N, "std": std, "direct_all": direct_all, "n_cl": int(n_cl),
            "tier_counts": {str(k): v for k, v in sorted(tier_counts.items())},
            "bye_total": sum(x["bye"] for x in steps), "late_total": sum(x["late"] for x in steps),
            "qual_rounds": qual, "steps": steps}
    _CACHE[key] = plan
    return plan