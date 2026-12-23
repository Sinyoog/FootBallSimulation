# -*- coding: utf-8 -*-
"""게임 모드 — 대회 형식·일정·순위·녹아웃·개인상. [2026-12-12 신설, 신민용 확정]

모드(MODE_PRESETS) — 모든 모드에서 클럽과 국가대표를 섞을 수 있다(2026-12-12 신민용 확정).
  friendly   1대1 친선전 — 단판(무승부 허용 또는 연장+승부차기, 장소 중립·첫 번째 팀 홈·두 번째 팀 홈) 또는
             홈·원정 2경기(1차전·2차전 — 1차전 홈을 고른다, 합산 동점이면 2차전 연장 → 승부차기,
             원정 다득점 없음). [2026-12-14 신민용 요청]
  league     리그 — 8~30팀(2026-12-21부터 홀수도 — 라운드마다 1팀 휴식), 홈·원정 2회전(기본) 또는 1회전. 승점 3-1-0.
  cup        컵(토너먼트) — 4~300팀(2026-12-21 200 → 300). 선발 OVR 순으로 상위 절반 시드는 본선(2의 거듭제곱)에 바로, 나머지는
             예선 라운드부터(OVR 낮은 팀이 먼저) — cup_plan. 단판(기본) 또는 2레그, 결승 중립.
  champions  챔피언스리그 — 32팀 또는 36팀(champions_plan):
               32팀 = 남미(코파 리베르타도레스) 방식: 4팀×8조 홈·원정 → 조 1·2위 16강 → 토너먼트 2레그
                      또는 [2026-12-21 신민용 요청] 유럽 2024 이전(UEFA 4×8) 방식 — 옵션 "32팀 형식"(cl32):
                      조별리그는 같고, 16강은 조 1위 vs 다른 조 2위 추첨(같은 나라 피함, 2차전 조 1위 홈),
                      카드는 UEFA 규정(3장째 정지·이후 2장마다·8강 종료 소멸)
               36팀 = 유럽 등 나머지 방식(본 게임 챔스와 같은 2024~ UEFA): 리그 스테이지 8경기 →
                      1~8위 직행 / 9~24위 플레이오프(2레그) / 25위~ 탈락 → 16강부터 2레그
             3·4위전·결승은 중립 단판.
  worldcup   월드컵 — 4·8·10·12·16·24·32·48·64팀, 팀 수마다 그 규모의 실제 국제대회 방식(worldcup_plan).
             조별리그 1회전 → 녹아웃 단판(연장·승부차기). 전 경기 중립. 3·4위전은 그 대회 방식대로.

진행 단위(신민용 확정): "1라운드" = 모든 팀이 1경기씩 치르는 것.
  [2026-12-12 신민용 요청] 다음 라운드의 대진은 그 라운드를 치르기 전에 미리 보인다 — 대회를 만들자마자 조 추첨·
  순위표(0경기)가, 조별리그 마지막 경기가 끝나자마자 진출·탈락과 토너먼트 대진(점수 없이)이 보인다. 흐름 제너레이터가
  라운드마다 _SETUP(대진만 짜 둔 상태)을 먼저 내고, step()은 라운드를 치른 뒤 다음 _SETUP까지 미리 진행해 둔다.
  난수 소비 순서는 그대로라 결과는 예전과 같다.
  리그·리그 스테이지·조별리그는 매치데이 하나, 토너먼트는 한 단계(2레그면 1차전·2차전이 각각 1라운드),
  3·4위전과 결승은 각각 1라운드. step()이 1라운드, run()이 끝까지(한번에 결과 보기).
  진행 중에도 순위표(table / groups)·대진(rounds)·득점·도움 순위(leaders)는 그 시점 값으로 볼 수 있고,
  개인상(awards)은 대회가 끝났을 때만 만든다.

카드·징계 [2026-12-12 신민용 확정 — "게임 모드 안에서 열린 대회는 그 대회 규칙으로, 따로 저장"]:
  모든 모드에서 경기 중엔 실제처럼 퇴장한다(수적 열세 — 1대1 친선전 포함, 2026-12-12 변경). 1대1 친선전은 단판이라
  출전정지가 없고, 그 밖의 모드는 경고 누적·출전정지를 이 대회 안에서만
  센다(본 게임 선수 카드와 섞이지 않음 — "같은 팀으로 다시"·새 대회는 0부터, 저장·복원은 같은 시드 재진행이라 그대로).
  규칙은 본 게임 card_rules의 공식 규정 표를 그대로 쓴다(card_rule_for):
    리그·컵            본 게임 리그·국내컵과 같은 기준 — 5장째 정지 후 0(5·10·15…)
    챔스 36팀          UEFA 63조 — 3장째 정지, 이후 2장마다(5·7…), 8강 종료 때 경고 소멸
    챔스 32팀(남미)    공식 규정 미확인 — 본 게임 미확인 대회와 같은 예전 기준(5장, 대회 중 소멸 없음)
    월드컵 모드        형식마다 그 실제 대회 규정(월드컵 2026·유로·네이션스리그·코파 아메리카 등),
                       월드컵 1998~2022 형식은 FIFA 2010~ 관행(2장, 8강 종료 때 소멸), 미확인(AFF)은 예전 기준
  퇴장(다이렉트·경고 2회 모두): 다음 1경기 정지. 경고 2회 퇴장의 그 경기 경고 2장은 누적에 안 넣는다(FIFA 징계규정).
  같은 경기에서 누적 정지와 퇴장 정지가 겹치면 더한다. 정지는 그 팀의 이 대회 다음 경기(들)에서 소화하고,
  빠진 선발 자리는 후보 중 그 자리에 맞는 선수로 채운다(match.side_view). 탈락하면 남은 정지는 사라진다.
  [2026-12-18 신민용 요청] 부진 기용: 최근 폼이 팀 평균보다 낮은 선발(골키퍼 포함)을 감독이 성향에 따라 덜 쓴다 —
  mode/form.py(본 게임 내 선수 폼 관리와 같은 수치). 모든 모드에 적용되고, 이 대회 경기만 본다.
  [2026-12-18] 베스트 11 팀(roster.best_entry — 후보가 없는 11명)은 경기 중 퇴장만 적용하고 경고 누적·출전정지는
  매기지 않는다 — 대신 뛸 선수가 없어 10명(GK면 골키퍼 없이)으로 시작하게 되기 때문.

순위 결정: 승점 → 득실차 → 다득점 → 승자승(동률 팀끼리 승점·득실·다득점) → 승수 → 추첨.
녹아웃 2레그: 합산 득점 → (원정 다득점 없음 — 현행 UEFA 규정) → 2차전 연장 → 승부차기. 1차전은 하위 시드 홈.

난수: 대회 전용 random.Random(seed) 하나에서 추첨·대진·경기 시드·홈 이점을 차례로 뽑는다 — 1라운드씩 진행하든
한 번에 진행하든 결과가 같다.
"""
import random

from mode import form as gm_form
from mode import match as gm_match
from mode.match import play, player_lines, goal_events

STAGE_NAME = {2: "결승", 4: "4강", 8: "8강", 16: "16강", 32: "32강", 64: "64강", 128: "128강"}
_SETUP = object()                     # 흐름 제너레이터: "다음 라운드 대진 준비 완료(아직 안 치름)"
MIN_TEAMS, MAX_TEAMS = 8, 30          # 리그
CUP_MIN, CUP_MAX = 4, 300             # 컵 — [2026-12-13] 100 → 200, [2026-12-21 신민용 요청] 200 → 300(예선 라운드는 cup_plan이 팀 수에 맞춰 늘린다)
CL32_FORMATS = (("copa", "남미 — 코파 리베르타도레스"), ("uefa", "유럽 — UEFA 챔피언스리그 2024 이전 (4×8 조별리그)"))
CHAMPIONS_SIZES = (32, 36)
WORLDCUP_SIZES = (4, 8, 10, 12, 16, 24, 32, 48, 64)


def count_rule(mode):
    """모드별 팀 수 규칙(화면 안내 문구)."""
    if mode == "friendly":
        return "2팀"
    if mode == "league":
        return f"{MIN_TEAMS}~{MAX_TEAMS}팀(홀수면 라운드마다 1팀 휴식)"
    if mode == "cup":
        return f"{CUP_MIN}~{CUP_MAX}팀(홀수도 가능)"
    if mode == "champions":
        return "32팀(남미 방식 또는 유럽 2024 이전 방식) 또는 36팀(유럽 등 나머지 방식)"
    return " · ".join(str(x) for x in WORLDCUP_SIZES) + "팀"


def max_teams(mode):
    return {"friendly": 2, "league": MAX_TEAMS, "cup": CUP_MAX, "champions": max(CHAMPIONS_SIZES),
            "worldcup": max(WORLDCUP_SIZES)}[mode]


def check_count(mode, n):
    """(가능 여부, 안내 문구)."""
    if mode == "friendly":
        return n == 2, ("" if n == 2 else "2팀을 넣어 주세요")
    if mode == "league":
        if n < MIN_TEAMS:
            return False, f"{MIN_TEAMS - n}팀 더 필요합니다"
        if n > MAX_TEAMS:
            return False, f"최대 {MAX_TEAMS}팀입니다"
        # [2026-12-21 신민용 요청] 홀수도 연다 — round_robin이 쉬는 자리(None)를 넣어 라운드마다 1팀이 쉰다.
        return True, ""
    if mode == "cup":
        if n < CUP_MIN:
            return False, f"{CUP_MIN - n}팀 더 필요합니다"
        if n > CUP_MAX:
            return False, f"최대 {CUP_MAX}팀입니다"
        return True, ""
    sizes = CHAMPIONS_SIZES if mode == "champions" else WORLDCUP_SIZES
    if n in sizes:
        return True, ""
    up = [x for x in sizes if x > n]
    down = [x for x in sizes if x < n]
    parts = []
    if up:
        parts.append(f"{up[0] - n}팀 더 넣으면 {up[0]}팀")
    if down:
        parts.append(f"{n - down[-1]}팀 빼면 {down[-1]}팀")
    return False, f"{n}팀으로는 열 수 없습니다 — " + " / ".join(parts)


# [2026-12-12 신민용 확정: "월드컵은 4·8·10·12·16·24·32·48·64팀 — 각 국제대회를 할 수 있는 것"]
# 팀 수마다 그 규모의 실제 국제대회 방식 하나. sizes=[] 이면 조별리그 없이 바로 토너먼트.
_WC_FORMATS = {
    4:  ("네이션스리그 파이널스", [], 2, 0, 4, True),
    8:  ("유로 1984~1992", [4, 4], 2, 0, 4, False),
    10: ("AFF 챔피언십", [5, 5], 2, 0, 4, False),
    12: ("코파 아메리카 1993~2015", [4] * 3, 2, 2, 8, True),
    16: ("유로 1996~2012 · 아시안컵 2004~2015", [4] * 4, 2, 0, 8, False),
    24: ("유로 2016~ · 아시안컵 2019~ · 아프리카 네이션스컵", [4] * 6, 2, 4, 16, False),
    32: ("월드컵 1998~2022", [4] * 8, 2, 0, 16, True),
    48: ("월드컵 2026~", [4] * 12, 2, 8, 32, True),
    64: ("월드컵 64팀(확대안)", [4] * 16, 2, 0, 32, True),
}


def _plan_label(sizes, direct, extra, ko):
    if not sizes:
        return f"조별리그 없음 → {STAGE_NAME.get(ko, str(ko) + '강')}"
    G = len(sizes)
    size_txt = f"{sizes[0]}팀×{G}조"
    adv = "조 1·2위" if direct == 2 else "조 1위"
    if extra:
        adv += f" + {direct + 1}위 중 상위 {extra}팀"
    return f"{size_txt} → {adv} → {STAGE_NAME.get(ko, str(ko) + '강')}"


def worldcup_plan(n):
    f = _WC_FORMATS.get(n)
    if f is None:
        return None
    name, sizes, direct, extra, ko, third = f
    return {"id": f"wc:{n}", "kind": "groups", "tournament": name, "sizes": list(sizes), "direct": direct,
            "extra": extra, "ko": ko, "third_place": third, "double": False,
            "label": f"{name} 방식 — {_plan_label(sizes, direct, extra, ko)}"
                     + (" · 3·4위전" if third else "")}


def champions_plan(n, cl32=None):
    """[2026-12-12 신민용 확정] 32팀 = 남미 챔스 방식, 36팀 = 나머지(유럽 등) 챔스 방식.
    [2026-12-21 신민용 요청] 32팀은 cl32="uefa"면 유럽 2024 이전(UEFA 4×8) 방식 — 조별리그 구성은 남미와 같고,
    16강 추첨(draw16)·카드 규정만 다르다. 값이 없으면(예전 저장 대회 포함) 남미 방식."""
    if n == 32 and cl32 == "uefa":
        return {"id": "cl:32u", "kind": "groups", "tournament": "UEFA 챔피언스리그 (2024 이전)", "sizes": [4] * 8,
                "direct": 2, "extra": 0, "ko": 16, "double": True, "draw16": True,
                "label": "UEFA 챔피언스리그 2024 이전 방식 — 4팀×8조 홈·원정 → 조 1·2위 → 16강 추첨"
                         "(조 1위 vs 다른 조 2위, 같은 나라 피함) (토너먼트 홈·원정)"}
    if n == 32:
        return {"id": "cl:32", "kind": "groups", "tournament": "코파 리베르타도레스", "sizes": [4] * 8,
                "direct": 2, "extra": 0, "ko": 16, "double": True,
                "label": "코파 리베르타도레스 방식 — 4팀×8조 홈·원정 → 조 1·2위 → 16강 (토너먼트 홈·원정)"}
    if n == 36:
        p = dict(league_stage_plans(36)[0])
        p.update({"kind": "league_stage", "tournament": "UEFA 챔피언스리그",
                  "label": "UEFA 챔피언스리그 방식 — " + p["label"]})
        return p
    return None


def cup_plan(n):
    """[2026-12-12 신민용 확정: "컵 대회는 OVR 순으로 예선전부터 치르는 느낌 — 100팀까지"]
    [2026-12-13 신민용 요청: "200팀까지 — 늘어날수록 예선전이 늘어나게"] 상한만 200으로(CUP_MAX). 아래 규칙이 그대로
    예선 라운드 수를 늘린다(예: 100팀 = 예선 2라운드 → 64강, 129~192팀 = 예선 1라운드 → 128강,
    193~200팀 = 예선 2라운드 → 128강).
    선발 OVR 순위로 나눈다.
      본선 M = n 이하 가장 큰 2의 거듭제곱. n == M이면 예선 없이 본선만.
      그 밖: 상위 M/2팀 = 시드(본선 직행), 나머지 q팀이 예선으로 M/2자리를 다툰다.
        P = q 이하 가장 큰 2의 거듭제곱. q != P면 예선 1라운드는 하위 2(q-P)팀만(나머지 예선팀은 다음 라운드에
        합류) — 이후 예선 라운드는 전원 경기로 반씩 줄여 M/2명이 남을 때까지.
      본선 1회전은 시드 대 예선 통과팀(시드끼리 안 만남), 시드는 OVR 순 대진표 자리(1·2번 시드는 결승에서만).
    부전승 없음."""
    M = 1
    while M * 2 <= n:
        M *= 2
    if M == n:
        return {"main": M, "seeds": M, "qual": [], "label": f"{STAGE_NAME.get(M, str(M) + '강')}부터 (예선 없음)"}
    seeds = M // 2
    q = n - seeds
    P = 1
    while P * 2 <= q:
        P *= 2
    rounds = []                      # [(그 라운드 경기 인원, 그 라운드에 새로 합류하는 팀 수)]
    if q != P:
        rounds.append((2 * (q - P), 2 * (q - P)))
        pool, new = P, q - 2 * (q - P)
    else:
        pool, new = q, q
    while pool > seeds:
        rounds.append((pool, new))
        new = 0
        pool //= 2
    stage = STAGE_NAME.get(M, str(M) + "강")
    txt = " → ".join(f"예선 {i + 1}라운드 {p}팀" for i, (p, _j) in enumerate(rounds))
    return {"main": M, "seeds": seeds, "qual": rounds,
            "label": f"OVR 상위 {seeds}팀 {stage} 직행 · 하위 {q}팀 예선({txt}) → {stage}"}

MODE_PRESETS = {
    "friendly":  {"label": "1대1 친선전"},
    "league":    {"label": "리그", "double": True, "home_adv": True},
    "cup":       {"label": "컵 (토너먼트)", "legs": 1, "third_place": False, "neutral_all": False},
    # [2026-12-12 신민용 확정] 챔스는 3·4위전 없음(4강 탈락 = "4강"), 월드컵 모드는 팀 수와 관계없이 3·4위전.
    "champions": {"label": "챔피언스리그", "legs": 2, "third_place": False, "neutral_all": False},
    "worldcup":  {"label": "월드컵", "group_double": False, "legs": 1, "third_place": True,
                  "neutral_all": True},
}


# ─────────────────────────── 카드 규칙 ───────────────────────────
from competition import card_rules as _CR

RULE_LEAGUE = _CR._r("리그·국내컵 (본 게임과 같은 기준: 5장째 정지 후 0)", first=5, step=5)
RULE_WC_2010 = _CR._r("월드컵 1998~2022 형식 (2010~ FIFA: 2장, 8강 종료 때 소멸)", resets=(_CR.PH_SF_ON,))
_UNVERIFIED = _CR._r("공식 규정 미확인 — 본 게임 미확인 대회와 같은 예전 기준(5장, 대회 중 소멸 없음)",
                     first=5, step=5, verified=False)
_WC_RULES = {4: _CR.RULE_NL, 8: _CR.RULE_EURO, 10: _UNVERIFIED, 12: _CR.RULE_COPA, 16: _CR.RULE_EURO,
             24: _CR.RULE_EURO, 32: RULE_WC_2010, 48: _CR.RULE_WC, 64: _CR.RULE_WC}


def card_rule_for(mode, n, opt=None):
    """모드·팀 수 → 카드 규칙 dict(card_rules._r 모양) 또는 None(1대1 — 단판이라 출전정지 없음, 퇴장은 적용).
    opt: 대회 설정 — 챔스 32팀 유럽 방식(cl32="uefa")이면 UEFA 규정."""
    if mode == "friendly":
        return None
    if mode in ("league", "cup"):
        return RULE_LEAGUE
    if mode == "champions":
        if n == 32 and (opt or {}).get("cl32") == "uefa":
            return _CR.RULE_UEFA_CLUB          # [2026-12-21] 2018~2024 UEFA도 63조 같은 규정(3장·이후 2장마다·8강 종료 소멸)
        return _CR.RULE_UEFA_CLUB if n == 36 else _UNVERIFIED
    return _WC_RULES.get(n, _UNVERIFIED)


def rule_text(rule):
    """화면 안내 문구 — "2장째 정지, 이후 2장마다 · 8강 종료 때 경고 소멸 · 퇴장 = 다음 1경기 정지"."""
    if rule is None:
        return "퇴장은 경기 중 적용(단판이라 출전정지 없음)"
    f, st = rule["first"], rule["step"]
    acc = f"경고 {f}장째 정지" + (f", 이후 {st}장마다" if st else "")
    rs = []
    if _CR.PH_KO_TO_QF in rule["resets"]:
        rs.append("조별리그 종료")
    if _CR.PH_SF_ON in rule["resets"]:
        rs.append("8강 종료")
    return f"{rule['name']} — {acc}" + (f" · {'·'.join(rs)} 때 경고 소멸" if rs else "") + \
        " · 퇴장 = 다음 1경기 정지(경기 중엔 실제 퇴장)"


def stage_phase(stage):
    """게임 모드 단계 이름 → card_rules 단계 순번(초기화 경계)."""
    s = stage or ""
    if s.startswith(("4강", "결승", "3·4위전")):
        return _CR.PH_SF_ON
    if s.startswith("플레이오프") or s.endswith("강"):
        return _CR.PH_KO_TO_QF
    return _CR.PH_GROUP


def home_adv_value(rng):
    """본 게임 리그 홈 이점과 같은 범위(game_engine._home_advantage: 1.5~4.5)."""
    return rng.uniform(1.5, 4.5)


# ─────────────────────────── 참가팀 ───────────────────────────

class Team:
    """대회 참가팀 하나. entry(roster.club_entry/nat_entry 결과)의 선수 dict를 복사해 대회 안에서 고유한 음수 id를
    붙인다 — 같은 선수가 "2005 아스날"·"2009 맨시티"에 둘 다 있어도 서로 다른 선수로 집계된다(음수 id라 경기
    엔진이 이름을 dict의 name 그대로 쓴다)."""

    def __init__(self, idx, entry):
        self.idx = idx
        self.entry = entry
        self.key = entry["key"]
        self.label = entry["label"]
        self.name = entry["name"]
        self.flag = entry.get("flag") or ""
        self.formation = entry["formation"]
        self.style = entry.get("style")
        self.ovr11 = entry.get("ovr11") or 0.0
        # 후보 없는 팀(베스트 11, 후보를 안 넣은 나만의 팀) — 경고 누적·출전정지 없음
        self.no_ban = entry.get("kind") == "best" or (entry.get("kind") == "custom" and not entry["bench"])
        self.prem = 1.0
        self.players = {}
        base = -(1000 + idx * 1000)
        k = 0

        def _cp(p):
            nonlocal k
            q = dict(p)
            k += 1
            q["id"] = base - k
            self.players[q["id"]] = q
            return q
        self.lineup = [_cp(p) if p else None for p in entry["lineup"]]
        self.bench = [_cp(p) for p in entry["bench"]]


# ─────────────────────────── 형식 ───────────────────────────

def _split_sizes(n, g):
    """n팀을 g개 조로 — 크기 차이 1 이하, 큰 조가 앞."""
    q, r = divmod(n, g)
    return [q + 1] * r + [q] * (g - r)


def group_plans(n):
    """n팀에 맞는 조별리그 → 녹아웃 형식 목록(추천 순). 각 항목:
    {"id", "sizes": [조별 팀 수], "direct": 조당 직행 수, "extra": 다음 순위 중 추가 진출 수, "ko": 녹아웃 팀 수, "label"}"""
    out = []
    for G in range(2, n // 3 + 1):
        sizes = _split_sizes(n, G)
        if min(sizes) < 3 or max(sizes) > 6:
            continue
        for direct in (2, 1):
            for Q in (4, 8, 16, 32):
                if Q >= n:
                    continue
                extra = Q - direct * G
                if extra < 0 or extra >= G:
                    continue
                if extra and direct + 1 > min(sizes):
                    continue
                if direct >= min(sizes):
                    continue
                out.append({"sizes": sizes, "direct": direct, "extra": extra, "ko": Q})
    for p in out:
        G = len(p["sizes"])
        equal = len(set(p["sizes"])) == 1
        size_txt = (f"{p['sizes'][0]}팀×{G}조" if equal else
                    " + ".join(f"{s}팀×{p['sizes'].count(s)}조" for s in sorted(set(p["sizes"]), reverse=True)))
        adv = "조 1·2위" if p["direct"] == 2 else "조 1위"
        if p["extra"]:
            adv += f" + {p['direct'] + 1}위 중 상위 {p['extra']}팀"
        p["label"] = f"{size_txt} → {adv} → {STAGE_NAME.get(p['ko'], str(p['ko']) + '강')}"
        p["id"] = f"g:{'-'.join(map(str, p['sizes']))}/{p['direct']}/{p['extra']}/{p['ko']}"
        # 추천 순: 같은 크기 조 → 4팀 조 → 추가 진출 없음 → 녹아웃 큰 쪽
        p["_rank"] = (0 if equal else 1, abs(p["sizes"][0] - 4), 1 if p["extra"] else 0, -p["ko"])
    out.sort(key=lambda p: p["_rank"])
    # 같은 크기 조로 나눌 수 있으면 크기가 다른 조 형식은 빼고 보여 준다(22·26팀처럼 안 나뉠 때만 남는다)
    if any(len(set(p["sizes"])) == 1 for p in out):
        out = [p for p in out if len(set(p["sizes"])) == 1]
    for p in out:
        p.pop("_rank", None)
    return out


def league_stage_plans(n):
    """챔스 리그 스테이지 형식 목록(첫 항목 = 기본값). 본 게임 챔스(36팀: 8경기, 1~8위 직행, 9~24위 플레이오프 →
    16강)의 비율을 팀 수에 맞춰 줄인 것. 각 항목:
    {"id", "games": 팀당 경기, "direct": 직행 인원, "playoff": 플레이오프 인원, "ko": 토너먼트 팀 수, "label"}
    토너먼트 팀 수 = 직행 + 플레이오프/2. 플레이오프 밖(직행+플레이오프 다음 순위)은 탈락."""
    games = min(8, n - 1)
    out = []
    for Q in (16, 8, 4):
        for D in (Q // 2, Q, 0):
            P = 2 * (Q - D)
            if D + P > n or Q >= n or (D == 0 and P == 0):
                continue
            out.append({"games": games, "direct": D, "playoff": P, "ko": Q})
    if n >= 24:
        default = (16, 8)
    elif n >= 12:
        default = (8, 4)
    else:
        default = (4, 2)
    out.sort(key=lambda p: (0 if (p["ko"], p["direct"]) == default else 1, -p["ko"], -p["direct"]))
    seen, res = set(), []
    for p in out:
        k = (p["ko"], p["direct"])
        if k in seen:
            continue
        seen.add(k)
        parts = []
        if p["direct"]:
            parts.append(f"1~{p['direct']}위 직행")
        if p["playoff"]:
            parts.append(f"{p['direct'] + 1}~{p['direct'] + p['playoff']}위 플레이오프")
        out_from = p["direct"] + p["playoff"] + 1
        if out_from <= n:
            parts.append(f"{out_from}위~ 탈락")
        p["label"] = f"리그 스테이지 {p['games']}경기 → " + ", ".join(parts) + \
            f" → {STAGE_NAME.get(p['ko'], str(p['ko']) + '강')}"
        p["id"] = f"ls:{p['games']}/{p['direct']}/{p['playoff']}/{p['ko']}"
        res.append(p)
    return res


def round_robin(ids, double, rng=None):
    """원형 방식 일정 — [라운드: [(홈, 원정), ...]]. 홀수면 쉬는 팀(None)을 넣는다. double이면 2회전(홈·원정 반대)."""
    ids = list(ids)
    if rng is not None:
        rng.shuffle(ids)
    if len(ids) % 2:
        ids.append(None)
    n = len(ids)
    rounds = []
    arr = ids[:]
    for r in range(n - 1):
        pairs = []
        for i in range(n // 2):
            a, b = arr[i], arr[n - 1 - i]
            if a is None or b is None:
                continue
            # 고정 팀(arr[0])은 라운드마다 홈·원정을 번갈아, 나머지는 위치로 번갈아 — 홈 경기 수를 고르게
            if i == 0:
                pairs.append((a, b) if r % 2 == 0 else (b, a))
            else:
                pairs.append((a, b) if (i + r) % 2 == 0 else (b, a))
        rounds.append(pairs)
        arr = [arr[0]] + [arr[-1]] + arr[1:-1]
    if double:
        rounds = rounds + [[(b, a) for a, b in rd] for rd in rounds]
    return rounds


def _bracket_order(n):
    """시드 대진 순서(1-based) — n=8: [1, 8, 4, 5, 2, 7, 3, 6]. 1·2번 시드는 결승에서만 만난다."""
    order = [1]
    while len(order) < n:
        m = len(order) * 2
        order = [x for s in order for x in (s, m + 1 - s)]
    return order


def league_cycles(opt):
    """리그 회전 수 — 1(1회전) · 2(홈·원정 1번씩) · 4(홈·원정 2번씩, [2026-12-18 신민용 요청]).
    설정값 "double": False / True / 4 (예전 저장은 True·False뿐이라 그대로 읽힌다)."""
    v = opt.get("double", True)
    return 4 if v == 4 else (2 if v else 1)


CYCLE_LABEL = {1: "1회전", 2: "홈·원정 1번씩", 4: "홈·원정 2번씩"}


# ─────────────────────────── 대회 ───────────────────────────

class Competition:
    def __init__(self, mode, entries, options=None, seed=None, form=True):
        """form: True = 지금 규칙. 예전에 저장된 대회를 그때 결과 그대로 되살릴 때만 다른 값을 넘긴다 —
        False = 부진 기용(2026-12-18) 전, "v3" = 국가대표 팀에도 클럽 기준을 쓰던 첫 판, "v4" = 경기 규칙 2판
        (2026-12-18 좌우·자책골·부상/하프타임 교체·PK) 전. True가 아니면 모두 예전 경기 규칙으로 돈다."""
        if mode not in MODE_PRESETS:
            raise ValueError(f"알 수 없는 모드: {mode}")
        keys = [e["key"] for e in entries]
        if len(set(keys)) != len(keys):
            raise ValueError("같은 팀(같은 연도)이 두 번 들어갔습니다")
        n = len(entries)
        ok, msg = check_count(mode, n)
        if not ok:
            raise ValueError(f"{count_rule(mode)} — {msg}")
        self.mode = mode
        self.init_options = dict(options or {})   # [2026-12-12] 저장·복원용(만들 때 받은 설정 그대로)
        self.opt = dict(MODE_PRESETS[mode])
        self.opt.update(options or {})
        # [2026-12-12] 월드컵·챔스 형식은 팀 수로 정해진다(고르는 칸 없음). 테스트용으로 plan을 넘기면 그대로 쓴다.
        if mode == "worldcup" and not self.opt.get("plan"):
            self.opt["plan"] = worldcup_plan(n)
        if mode == "champions" and not self.opt.get("plan"):
            self.opt["plan"] = champions_plan(n, self.opt.get("cl32"))
        plan = self.opt.get("plan")
        if plan is not None:
            plan.setdefault("kind", "league_stage" if "games" in plan else "groups")
            if mode == "worldcup":
                self.opt["third_place"] = True     # [2026-12-12] 월드컵 모드는 항상 3·4위전
            if plan["kind"] == "groups":
                self.opt["group_double"] = bool(plan.get("double", self.opt.get("group_double")))
        if mode == "cup":
            self.opt["cup_plan"] = cup_plan(n)
        self.seed = seed if seed is not None else random.SystemRandom().randrange(1 << 31)
        self.rng = random.Random(self.seed)
        self.teams = [Team(i, e) for i, e in enumerate(entries)]
        ref = sum(t.ovr11 for t in self.teams) / len(self.teams)
        for t in self.teams:
            t.prem = gm_match.prem_scale(t.ovr11, ref)
        self.matches = []          # 치른 경기(순서대로)
        self.round_log = []        # [(라운드 이름, [경기 번호])] — "1라운드 진행" 단위
        self.stats = {}            # 선수 id → 누적 기록
        self.table = None          # 리그·리그 스테이지 순위표(진행 중에도 그 시점 값)
        self.groups = []           # 월드컵 조별 [{"name", "teams": [idx], "table": [...]}]
        self.rounds = []           # 녹아웃 [{"stage", "ties": [...]}] — 진행 중인 단계도 들어 있다
        self.phase = ""            # 지금 단계 이름(표시용)
        self.champion = self.runner_up = None
        self.final_ranks = {}      # 팀 idx → 최종 순위 구간(1, 2, 3, 4, 8, ..., n = 첫 단계 탈락)
        self.eliminated = set()    # 지금까지 탈락한 팀(우측 참가팀 목록 회색 표시용)
        self.stage_out = set()     # 그중 리그 스테이지·조별리그에서 탈락한 팀
        self.awards = {}
        # [2026-12-12] 카드·징계(이 대회 안에서만) — 위 머리 주석
        self.card_rule = card_rule_for(mode, n, self.opt)
        if mode == "friendly" and self.friendly_setup()[0] == 2:
            # [2026-12-14] 1차전·2차전 친선전 — 실제 2레그처럼 1차전 퇴장은 2차전 출전정지(경고 누적은 2경기라 해당 없음)
            self.card_rule = RULE_LEAGUE
        self.yellows = {}          # 선수(대회 안 id) → 지금 누적 경고(소멸 단계에서 0)
        self.susp = {}             # 선수 → 남은 정지 경기 수
        self.card_events = []      # [(경기 번호, 선수 id, 종류, 내용)] — 정지 발생·소멸·소화 기록(화면용)
        self._card_phase = None
        self.form_on = bool(form)
        self.form_v = 5 if form is True else ({"v4": 4, "v3": 3}.get(form, 3) if form else 2)      # 저장 판 번호(ui/game_mode_window card_v)
        self.form_hist = {}        # 팀 idx → 최근 경기별 {선수 id: 폼 차이}(mode/form.match_diffs)
        self.done = False
        self._cur_round = []
        self._complete = False     # 마지막 라운드의 마무리(우승팀 등)까지 끝났는지 — 마지막 yield 직전에 켠다
        self.steps = 0             # step() 횟수 — 저장·복원(같은 시드로 이만큼 다시 진행)용
        self._gen = self._flow()
        self._prime()              # 첫 라운드 대진(조 추첨·순위표 0경기·첫 대진표)까지 미리

    # ── 진행 ──
    def step(self):
        """1라운드 진행. 반환: 방금 치른 라운드 이름(끝났으면 None).
        치른 뒤 다음 라운드 대진까지 미리 짜 둔다(_prime) — 진출·탈락과 다음 대진이 진행 전에 보인다."""
        if self.done:
            return None
        self.steps += 1
        self._cur_round = []
        label = self._advance()
        if self._cur_round:
            self.round_log.append((label or "", list(self._cur_round)))
        if label is None or self._complete:
            self._finish()
        else:
            self._prime()
        return label

    def _advance(self):
        """제너레이터를 다음 "치른 라운드"까지 — 중간의 _SETUP은 건너뛴다. 끝나면 None."""
        while True:
            try:
                label = next(self._gen)
            except StopIteration:
                return None
            if label is not _SETUP:
                return label

    def _prime(self):
        """다음 라운드 대진 준비(_SETUP)까지만 진행 — 경기는 치르지 않는다."""
        if self.done:
            return
        try:
            x = next(self._gen)
        except StopIteration:
            self._finish()
            return
        if x is not _SETUP:      # 흐름상 생기지 않지만, 생기면 치른 라운드로 기록
            if self._cur_round:
                self.round_log.append((x, list(self._cur_round)))
                self._cur_round = []
            if self._complete:
                self._finish()

    def run(self, progress_cb=None):
        """끝까지(한번에 결과 보기). progress_cb(치른 경기 수, 전체 예상 경기 수)."""
        total = self.estimate_matches()
        while not self.done:
            self.step()
            if progress_cb:
                progress_cb(len(self.matches), total)
        return self

    def _finish(self):
        if self.done:
            return
        self._compute_awards()
        self.done = True
        self.phase = "종료"

    def last_round(self):
        """(라운드 이름, [경기 기록]) — 방금 진행한 라운드."""
        if not self.round_log:
            return None, []
        label, nos = self.round_log[-1]
        return label, [self.matches[n - 1] for n in nos]

    def estimate_matches(self):
        n = len(self.teams)
        if self.mode == "friendly":
            return self.friendly_setup()[0]
        if self.mode == "league":
            return n * (n - 1) // 2 * league_cycles(self.opt)
        legs = int(self.opt.get("legs", 1))

        def ko_count(q):
            c = 0
            while q > 1:
                c += (q // 2) * (1 if q == 2 else legs)
                q //= 2
            return c + (1 if self.opt.get("third_place") and self._ko_size() >= 4 else 0)
        if self.mode == "cup":
            cp = self.opt["cup_plan"]
            return sum(p // 2 for p, _j in cp["qual"]) * legs + ko_count(cp["main"])
        plan = self.opt["plan"]
        if plan["kind"] == "league_stage":
            return n * plan["games"] // 2 + plan["playoff"] // 2 * legs + ko_count(plan["ko"])
        rr = sum(s * (s - 1) // 2 for s in plan["sizes"]) * (2 if self.opt.get("group_double") else 1)
        return rr + ko_count(plan["ko"])

    def total_rounds(self):
        """리그 전체 라운드 수(그 밖의 모드는 None — 단계 이름으로 표시)."""
        if self.mode != "league":
            return None
        n = len(self.teams)
        return (n - 1 if n % 2 == 0 else n) * league_cycles(self.opt)   # [2026-12-21] 홀수 = 라운드마다 1팀 휴식 → n라운드

    def _ko_size(self):
        if self.mode == "cup":
            return self.opt["cup_plan"]["main"]
        plan = self.opt.get("plan")
        return plan["ko"] if plan else 0

    # ── 경기 한 판 ──
    def _play(self, h, a, stage, *, neutral=False, extra_time=False, shootout=False, agg=(0, 0), leg=0,
              group=None, round_no=None):
        th, ta = self.teams[h], self.teams[a]
        seed = self.rng.getrandbits(31)
        adv = 0.0 if neutral else home_adv_value(self.rng)
        self._card_phase_enter(stage)
        out_h = sorted(pid for pid in th.players if self.susp.get(pid, 0) > 0)
        out_a = sorted(pid for pid in ta.players if self.susp.get(pid, 0) > 0)
        fh = self._form_swaps(th, out_h, seed)
        fa = self._form_swaps(ta, out_a, seed)
        sim, pso = play(gm_match.side_view(th, out_h, fh), gm_match.side_view(ta, out_a, fa), seed, home_adv=adv,
                        extra_time=extra_time, agg_home=agg[0], agg_away=agg[1],
                        home_prem=th.prem, away_prem=ta.prem, shootout_if_level=shootout,
                        legacy=self.form_v < 5)
        rec = {"no": len(self.matches) + 1, "stage": stage, "group": group, "round": round_no, "leg": leg,
               "home": h, "away": a, "seed": seed, "home_adv": adv, "neutral": neutral,
               "extra_time": extra_time, "shootout": shootout, "agg": tuple(agg),
               "hs": sim["home_score"], "as": sim["away_score"],
               "hs90": sim.get("home_score_90", sim["home_score"]),
               "as90": sim.get("away_score_90", sim["away_score"]),
               "et": bool(sim.get("went_extra_time")),
               "pso": (pso["score"] if pso else None), "pso_home_win": (pso["winner_home"] if pso else None),
               "goals": goal_events(sim), "cards": self._cards(sim), "out_home": out_h, "out_away": out_a}
        if fh:
            rec["form_home"] = fh
        if fa:
            rec["form_away"] = fa
        self._accumulate(rec, sim)
        self._apply_cards(rec, out_h + out_a)
        self.matches.append(rec)
        self._cur_round.append(rec["no"])
        return rec

    def _form_swaps(self, team, out_ids, seed):
        if not self.form_on:
            return []
        return gm_form.pick_swaps(gm_match.side_view(team, out_ids), self.form_hist.get(team.idx) or [], seed,
                                  self._form_nat(team))

    def _form_nat(self, team):
        """국가대표 팀은 "아주 못할 때만" 기준(form_rule — 본 게임 국가대표와 같다)."""
        return self.form_v >= 4 and team.entry.get("kind") == "nat"

    def form_status(self, pid):
        """화면용 — 지금 부진 판정인 선발의 {"gap", "prob"}(그 밖은 None)."""
        t = next((t for t in self.teams if pid in t.players), None)
        if t is None or not self.form_on:
            return None
        return gm_form.status(t, self.form_hist.get(t.idx) or [], pid, self._form_nat(t))

    @staticmethod
    def _cards(sim):
        out = []
        from match_sim.tactical_engine import timeline_minute
        for r in sim.get("possession_log") or []:
            if r.get("outcome") in ("yellow", "red"):
                out.append((timeline_minute(r.get("min", 0)), r.get("team"), r.get("player_id"), r["outcome"]))
        return out

    # ── 카드·징계 ──
    def _card_phase_enter(self, stage):
        """단계가 바뀌어 규칙의 소멸 경계를 넘으면 누적 경고를 0으로(이미 걸린 정지는 그대로)."""
        rule = self.card_rule
        if rule is None:
            return
        ph = stage_phase(stage)
        old = self._card_phase
        self._card_phase = ph if old is None else max(old, ph)
        if old is not None and ph > old and any(old < b <= ph for b in rule["resets"]):
            if any(self.yellows.values()):
                self.card_events.append((len(self.matches) + 1, None, "reset", f"{stage} — 누적 경고 소멸"))
            self.yellows = {}

    def _apply_cards(self, rec, served):
        """경기 뒤: 이번 경기에서 정지를 소화한 선수는 1 줄이고, 이번 경기 카드로 누적·정지를 매긴다."""
        rule = self.card_rule
        if rule is None:
            return
        no = rec["no"]
        for pid in served:
            if self.susp.get(pid, 0) > 0:
                self.susp[pid] -= 1
                self.card_events.append((no, pid, "served", "출전정지 소화"))
        per = {}
        for _mn, _side, pid, kind in rec["cards"]:
            if pid is None:
                continue
            d = per.setdefault(pid, {"y": 0, "r": 0})
            d["y" if kind == "yellow" else "r"] += 1
        for pid, d in per.items():
            if any(self.teams[t].no_ban and pid in self.teams[t].players for t in (rec["home"], rec["away"])):
                continue
            ban = 0
            why = []
            second_yellow = d["r"] and d["y"] >= 2
            add_y = 0 if second_yellow else d["y"]
            for _ in range(add_y):
                self.yellows[pid] = self.yellows.get(pid, 0) + 1
                if _CR.suspends_at(rule, self.yellows[pid]):
                    ban += 1
                    why.append(f"경고 누적 {self.yellows[pid]}장")
            if d["r"]:
                ban += 1
                why.append("경고 2회 퇴장" if second_yellow else "퇴장")
            if ban:
                self.susp[pid] = self.susp.get(pid, 0) + ban
                self.card_events.append((no, pid, "ban", f"{' + '.join(why)} → 다음 {ban}경기 출전정지"))

    def card_table(self):
        """화면용 — 지금 누적 경고가 있거나 정지 중인 선수, 이 대회 받은 카드 합계."""
        rows = []
        ids = set(k for k, v in self.yellows.items() if v) | set(k for k, v in self.susp.items() if v)
        ids |= {s["id"] for s in self.stats.values() if s["yellow"] or s["red"]}
        for pid in ids:
            t = next((t for t in self.teams if pid in t.players), None)
            if t is None:
                continue
            p = t.players[pid]
            st = self.stats.get(pid) or {}
            rows.append({"id": pid, "team": t.idx, "name": p["name"], "position": p.get("position", ""),
                         "acc": self.yellows.get(pid, 0), "susp": self.susp.get(pid, 0),
                         "yellow": st.get("yellow", 0), "red": st.get("red", 0),
                         "alive": t.idx not in self.eliminated})
        rows.sort(key=lambda r: (-r["susp"], -r["acc"], -r["red"], -r["yellow"], r["name"]))
        return rows

    def _accumulate(self, rec, sim):
        for side, tidx, gf, ga in (("home", rec["home"], rec["hs"], rec["as"]),
                                   ("away", rec["away"], rec["as"], rec["hs"])):
            team = self.teams[tidx]
            lines = player_lines(sim, side)
            if self.form_on:
                self.form_hist[tidx] = (self.form_hist.get(tidx) or [])[-9:] + [gm_form.match_diffs(lines)]
            for ln in lines:
                p = team.players.get(ln["id"])
                if p is None:
                    continue
                s = self.stats.get(ln["id"])
                if s is None:
                    s = self.stats[ln["id"]] = {
                        "id": ln["id"], "team": tidx, "name": p["name"], "position": p["position"],
                        "age": p.get("age"), "ovr": p.get("ovr"), "nationality": p.get("nationality", ""),
                        "src_id": p.get("src_id"), "apps": 0, "starts": 0, "minutes": 0, "goals": 0,
                        "assists": 0, "rating_sum": 0.0, "saves": 0, "clean_sheets": 0, "conceded": 0,
                        "def_cs": 0, "gk_apps": 0, "yellow": 0, "red": 0, "saves_all": 0, "conceded_all": 0,
                        **dict.fromkeys(gm_match.SHOW_KEYS, 0)}
                s["apps"] += 1
                s["starts"] += 1 if ln["started"] else 0
                s["minutes"] += ln["minutes"]
                s["goals"] += ln["goals"]
                s["assists"] += ln["assists"]
                s["rating_sum"] += ln["rating"]
                s["yellow"] += ln["yellow"]
                s["red"] += ln["red"]
                for _k in gm_match.SHOW_KEYS:          # [2026-12-18] 명단 창 표시 전용
                    s[_k] += ln[_k]
                if ln["is_gk"]:
                    # [2026-12-13] 명단 창 "선방" 칸 — 뛴 시간과 상관없이 GK로 뛴 경기의 선방 전부(아래 saves는 개인상용,
                    # 60분 이상 뛴 경기만)
                    s["saves_all"] = s.get("saves_all", 0) + ln["saves"]
                    # [2026-12-14] 명단 창 "선방률" — 같은 범위(GK로 뛴 경기 전부)의 실점(그 GK가 서 있을 때)
                    s["conceded_all"] = s.get("conceded_all", 0) + ln.get("conceded", 0)
                if ga == 0 and ln["minutes"] >= 60:
                    s["def_cs"] += 1        # [2026-12-16] 올해의 수비수 표 "무실점" 칸(60분 이상 뛴 팀 무실점 경기)
                if ln["is_gk"] and ln["minutes"] >= 60:
                    s["gk_apps"] += 1
                    s["saves"] += ln["saves"]
                    s["conceded"] += ga
                    if ga == 0:
                        s["clean_sheets"] += 1

    # ── 순위표 ──
    def _rows(self, ids, recs):
        rows = {i: {"team": i, "p": 0, "w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0, "pts": 0} for i in ids}
        for m in recs:
            h, a, hs, as_ = m["home"], m["away"], m["hs"], m["as"]
            if h not in rows or a not in rows:
                continue
            for t, f, g in ((h, hs, as_), (a, as_, hs)):
                r = rows[t]
                r["p"] += 1
                r["gf"] += f
                r["ga"] += g
                if f > g:
                    r["w"] += 1
                    r["pts"] += 3
                elif f == g:
                    r["d"] += 1
                    r["pts"] += 1
                else:
                    r["l"] += 1
        for r in rows.values():
            r["gd"] = r["gf"] - r["ga"]
        return rows

    def rank(self, ids, recs, lots=None):
        """순위 — 승점 → 득실차 → 다득점 → 승자승(승점·득실·다득점) → 승수 → 추첨(lots: 팀 → 추첨값, 대회 시작 때
        한 번 뽑아 고정 — 진행 중 순위표를 몇 번 다시 계산해도 난수 흐름이 바뀌지 않게)."""
        rows = self._rows(ids, recs)
        lots = lots or self._lots

        def base(i):
            r = rows[i]
            return (r["pts"], r["gd"], r["gf"])
        groups = {}
        for i in ids:
            groups.setdefault(base(i), []).append(i)
        order = []
        for k in sorted(groups, reverse=True):
            tied = groups[k]
            if len(tied) > 1:
                sub = self._rows(tied, recs)
                tied.sort(key=lambda i: (sub[i]["pts"], sub[i]["gd"], sub[i]["gf"], rows[i]["w"], lots[i]),
                          reverse=True)
            order.extend(tied)
        out = []
        for pos, i in enumerate(order, 1):
            r = dict(rows[i])
            r["pos"] = pos
            out.append(r)
        return out

    # ── 지난 라운드 순위표(화면용) ──
    def table_rounds(self):
        """[2026-12-16 신민용 요청: "현 시점 순위표만 볼 수 있는데 라운드별로 순위가 어땠는지도"] 지금까지 치른 순위표
        라운드 번호(1, 2, …) — 리그 라운드 · 챔스 리그 스테이지 차전 · 조별리그 차전. 토너먼트 경기는 라운드 번호가 없다."""
        return sorted({m["round"] for m in self.matches if m["round"]})

    def table_at(self, rno):
        """rno라운드까지 치른 시점의 순위표(리그·리그 스테이지) — 그때 화면에 떴던 표와 같다(같은 계산·같은 추첨값).
        저장해 두지 않고 치른 경기에서 다시 센다. 난수를 쓰지 않아 대회 결과에는 영향이 없다."""
        return self.rank(list(range(len(self.teams))),
                         [m for m in self.matches if m["round"] and m["round"] <= rno])

    def recent_form(self, rno=None, n=5):
        """[2026-12-18 신민용 요청: "순위표 우측 끝에 최근 5경기"] 순위표 경기(라운드 번호가 있는 리그·리그 스테이지·조별리그
        경기)만으로 팀마다 최근 n경기 결과 {팀 idx: ["승"/"무"/"패", ...]} — 오래된 것부터. rno가 있으면 그 라운드까지.
        치른 경기에서 다시 세기만 한다(난수·결과 무관)."""
        out = {}
        for m in sorted(self.matches, key=lambda m: m["no"]):
            if not m.get("round") or (rno is not None and m["round"] > rno):
                continue
            for t, f, g in ((m["home"], m["hs"], m["as"]), (m["away"], m["as"], m["hs"])):
                out.setdefault(t, []).append("승" if f > g else ("무" if f == g else "패"))
        return {t: v[-n:] for t, v in out.items()}

    def group_table_at(self, gi, rno):
        """조별리그 gi번째 조의 rno차전까지 순위표."""
        return self.rank(self.groups[gi]["teams"],
                         [m for m in self.matches if m["group"] == gi and m["round"] and m["round"] <= rno])

    # ── 대회 흐름(제너레이터 — yield 하나 = 1라운드) ──
    def _flow(self):
        self._lots = {i: self.rng.random() for i in range(len(self.teams))}
        if self.mode == "friendly":
            yield from self._flow_friendly()
        elif self.mode == "league":
            yield from self._flow_league()
        elif self.mode == "cup":
            yield from self._flow_cup()
        elif self.mode == "champions" and self.opt["plan"]["kind"] == "league_stage":
            yield from self._flow_champions()
        else:
            yield from self._flow_groups()

    def friendly_setup(self):
        """[2026-12-14 신민용 요청] 1대1 친선전 설정 — (경기 수 1/2, 장소, 1차전 홈 팀 idx).
        장소(단판): "neutral" 중립 · "home0" 첫 번째 팀 홈 · "home1" 두 번째 팀 홈.
        예전 저장(opt "neutral": True/False — 중립 / 첫 번째 팀 홈)도 그대로 읽는다."""
        legs = 2 if int(self.opt.get("legs", 1) or 1) == 2 else 1
        venue = self.opt.get("venue")
        if venue not in ("neutral", "home0", "home1"):
            venue = "neutral" if bool(self.opt.get("neutral", True)) else "home0"
        first = 1 if int(self.opt.get("first_home", 0) or 0) == 1 else 0
        return legs, venue, first

    def _flow_friendly(self):
        legs, venue, first = self.friendly_setup()
        if legs == 2:
            yield from self._flow_friendly_two_legs(first)
            return
        self.phase = "친선전"
        yield _SETUP
        decide = self.opt.get("decider", "draw") == "et_pso"
        h, a = (1, 0) if venue == "home1" else (0, 1)
        rec = self._play(h, a, "친선전", neutral=(venue == "neutral"), extra_time=decide, shootout=decide)
        w = self._winner(rec)
        if w is not None:
            self.champion, self.runner_up = w, 1 - w
            self.final_ranks = {w: 1, 1 - w: 2}
        self._complete = True
        yield "친선전"

    def _flow_friendly_two_legs(self, first):
        """[2026-12-14 신민용 요청] 1대1 친선전 1차전·2차전 — 녹아웃 2레그(_play_ties)와 같은 규칙:
        1차전은 first 팀 홈(무승부로 끝), 2차전은 상대 홈 — 합산 득점(원정 다득점 없음) → 동점이면 2차전
        연장 → 승부차기. 1차전·2차전이 각각 1라운드(round_log 두 줄)."""
        other = 1 - first
        self.phase = "친선전 1차전"
        yield _SETUP
        r1 = self._play(first, other, "친선전", leg=1)
        yield "친선전 1차전"
        self.phase = "친선전 2차전"
        yield _SETUP
        agg = (r1["as"], r1["hs"])          # 2차전 홈(= 1차전 원정) 기준 1차전까지 득점
        r2 = self._play(other, first, "친선전", leg=2, extra_time=True, shootout=True, agg=agg)
        w = self._winner(r2, agg=agg)       # 합산 동점이면 승부차기까지 가므로 항상 승자가 있다
        if w is not None:
            self.champion, self.runner_up = w, 1 - w
            self.final_ranks = {w: 1, 1 - w: 2}
        self._complete = True
        yield "친선전 2차전"

    def _flow_league(self):
        ids = list(range(len(self.teams)))
        cyc = league_cycles(self.opt)
        sched = round_robin(ids, cyc >= 2, self.rng)
        if cyc == 4:
            sched = sched + sched          # 홈·원정 2번씩 — 같은 일정을 한 번 더
        use_home = bool(self.opt.get("home_adv", True))
        self.table = self.rank(ids, [])
        for rno, rd in enumerate(sched, 1):
            self.phase = f"{rno}라운드"
            yield _SETUP
            for h, a in rd:
                self._play(h, a, f"{rno}라운드", neutral=not use_home, round_no=rno)
            self.table = self.rank(ids, self.matches)
            if rno == len(sched):
                self.champion = self.table[0]["team"]
                self.runner_up = self.table[1]["team"]
                self.final_ranks = {r["team"]: r["pos"] for r in self.table}
                self._complete = True
            yield f"{rno}라운드"

    def _flow_champions(self):
        """리그 스테이지(팀마다 서로 다른 상대와 K경기 — 원형 방식 일정의 앞 K라운드) → 플레이오프 → 토너먼트."""
        plan = self.opt["plan"]
        n = len(self.teams)
        ids = list(range(n))
        sched = round_robin(ids, False, self.rng)[:plan["games"]]
        self.table = self.rank(ids, [])
        for rno, rd in enumerate(sched, 1):
            self.phase = f"리그 스테이지 {rno}차전"
            yield _SETUP
            for h, a in rd:
                self._play(h, a, f"리그 스테이지 {rno}차전", round_no=rno)
            self.table = self.rank(ids, self.matches)
            yield f"리그 스테이지 {rno}차전"
        order = [r["team"] for r in self.table]
        D, P, Q = plan["direct"], plan["playoff"], plan["ko"]
        for t in order[D + P:]:
            self.final_ranks[t] = n
            self.eliminated.add(t)
            self.stage_out.add(t)
        seed_team = {s + 1: order[s] for s in range(D)}
        if P:
            po = order[D:D + P]
            ties = [self._new_tie("플레이오프", po[i], po[P - 1 - i]) for i in range(P // 2)]
            self.rounds.append({"stage": "플레이오프", "ties": ties})
            yield from self._play_ties(ties, "플레이오프", legs=int(self.opt.get("legs", 2)), neutral=False,
                                       final=False, loser_rank=D + P)
            for i, t in enumerate(ties):
                seed_team[D + i + 1] = t["winner"]
        slots = [seed_team[s] for s in _bracket_order(Q)]
        yield from self._flow_knockout(slots)

    def _flow_cup(self):
        """cup_plan 그대로 — 예선(OVR 하위부터) → 본선(시드 대 예선 통과팀). 부전승 없음."""
        cp = self.opt["cup_plan"]
        n = len(self.teams)
        legs = int(self.opt.get("legs", 1))
        by_str = sorted(range(n), key=lambda i: (-self.teams[i].ovr11, self._lots[i]))
        seeds = by_str[:cp["seeds"]]
        quals = by_str[cp["seeds"]:]            # OVR 높은 순 — 하위(뒤쪽)부터 먼저 예선을 치른다
        winners = []
        waiting = list(quals)
        for rno, (pool_n, _new) in enumerate(cp["qual"], 1):
            stage = f"예선 {rno}라운드"
            if rno == 1 and pool_n < len(quals):
                pool = waiting[len(waiting) - pool_n:]      # 하위 pool_n팀만
                waiting = waiting[:len(waiting) - pool_n]
            else:
                pool = winners + waiting
                waiting = []
            self.rng.shuffle(pool)
            ties = [self._new_tie(stage, pool[i], pool[i + 1]) for i in range(0, len(pool), 2)]
            self.rounds.append({"stage": stage, "ties": ties})
            yield from self._play_ties(ties, stage, legs=legs, neutral=bool(self.opt.get("neutral_all")),
                                       final=False, loser_rank=n)
            winners = [t["winner"] for t in ties]
        q_in = winners + waiting
        M = cp["main"]
        if not cp["qual"]:
            # 예선 없음 — OVR 순 시드 대진표(1·2번 시드는 결승에서만)
            seed_team = {s + 1: seeds[s] for s in range(M)}
            slots = [seed_team[s] for s in _bracket_order(M)]
        else:
            self.rng.shuffle(q_in)
            half = M // 2
            order = _bracket_order(half)            # 시드끼리의 대진표 자리
            slots = []
            for k, sd in enumerate(order):
                slots += [seeds[sd - 1], q_in[k]]
        yield from self._flow_knockout(slots)

    def _flow_groups(self):
        plan = self.opt["plan"]
        n = len(self.teams)
        sizes = plan["sizes"]
        G = len(sizes)
        if not sizes:
            # 조별리그 없는 형식(네이션스리그 파이널스) — 추첨으로 바로 토너먼트
            order = list(range(n))
            self.rng.shuffle(order)
            yield from self._flow_knockout(order)
            return
        # 포트 추첨: 선발 평균 OVR 순으로 G팀씩 포트 → 포트마다 섞어 조에 하나씩
        by_str = sorted(range(n), key=lambda i: (-self.teams[i].ovr11, i))
        groups = [[] for _ in range(G)]
        k = 0
        while k < n:
            pot = by_str[k:k + G]
            self.rng.shuffle(pot)
            slots = [g for g in range(G) if len(groups[g]) < sizes[g]]
            for t, g in zip(pot, slots):
                groups[g].append(t)
            k += len(pot)
        names = "ABCDEFGHIJKLMNOP"
        double = bool(self.opt.get("group_double"))
        neutral = bool(self.opt.get("neutral_all"))
        self.groups = [{"name": f"{names[gi]}조", "teams": g, "table": self.rank(g, [])}
                       for gi, g in enumerate(groups)]
        scheds = [round_robin(g, double, None) for g in groups]
        nrounds = max(len(s) for s in scheds)
        for rno in range(nrounds):
            self.phase = f"조별리그 {rno + 1}차전"
            yield _SETUP
            for gi, s in enumerate(scheds):
                if rno < len(s):
                    for h, a in s[rno]:
                        self._play(h, a, f"조별리그 {names[gi]}조 {rno + 1}차전", neutral=neutral,
                                   group=gi, round_no=rno + 1)
            for gi, gr in enumerate(self.groups):
                gr["table"] = self.rank(gr["teams"], [m for m in self.matches if m["group"] == gi])
            yield f"조별리그 {rno + 1}차전"
        # 진출팀
        direct = plan["direct"]
        quals, extras = [], []   # (조 순위, 조 idx, 팀 idx, 비교키)
        for gi, gr in enumerate(self.groups):
            for r in gr["table"]:
                key = (r["pts"] / max(1, r["p"]), r["gd"] / max(1, r["p"]), r["gf"] / max(1, r["p"]),
                       self._lots[r["team"]])
                if r["pos"] <= direct:
                    quals.append((r["pos"], gi, r["team"], key))
                elif r["pos"] == direct + 1 and plan["extra"]:
                    extras.append((r["pos"], gi, r["team"], key))
                else:
                    self.final_ranks[r["team"]] = n
                    self.eliminated.add(r["team"])
                    self.stage_out.add(r["team"])
        extras.sort(key=lambda x: x[3], reverse=True)
        for x in extras[plan["extra"]:]:
            self.final_ranks[x[2]] = n
            self.eliminated.add(x[2])
            self.stage_out.add(x[2])
        quals += extras[:plan["extra"]]
        yield from self._flow_knockout(self._seed_from_groups(quals, plan))

    def _seed_from_groups(self, quals, plan):
        """조별 진출팀 → 녹아웃 대진 순서.
        조 1·2위만 진출 + 조 수 짝수: 전통 방식(A1-B2, C1-D2, … | B1-A2, D1-C2, …) — 같은 조 두 팀은 반대편.
        그 밖: 조 순위·성적으로 1~Q 시드를 매기고 시드 대진(1-Q, 2-(Q-1) …), 첫 판 같은 조 대결은 옆 대진과 바꿔 피한다."""
        Q = plan["ko"]
        G = len(plan["sizes"])
        if plan.get("draw16") and plan["direct"] == 2 and not plan["extra"] and Q == 2 * G:
            return self._draw_r16_uefa(quals)
        if plan["direct"] == 2 and not plan["extra"] and G % 2 == 0 and Q == 2 * G:
            first = {gi: t for pos, gi, t, _k in quals if pos == 1}
            second = {gi: t for pos, gi, t, _k in quals if pos == 2}
            top, bottom = [], []
            for gi in range(0, G, 2):
                top += [first[gi], second[gi + 1]]
                bottom += [first[gi + 1], second[gi]]
            return top + bottom
        ranked = sorted(quals, key=lambda q: (q[0], -q[3][0], -q[3][1], -q[3][2], -q[3][3]))
        seed_team = {s + 1: q[2] for s, q in enumerate(ranked)}
        group_of = {q[2]: q[1] for q in ranked}
        order = _bracket_order(Q)
        slots = [seed_team[s] for s in order]
        for i in range(0, Q, 2):
            if group_of[slots[i]] == group_of[slots[i + 1]]:
                for j in list(range(i + 2, Q, 2)) + list(range(0, i, 2)):
                    if (group_of[slots[j + 1]] != group_of[slots[i]]
                            and group_of[slots[i + 1]] != group_of[slots[j]]):
                        slots[i + 1], slots[j + 1] = slots[j + 1], slots[i + 1]
                        break
        return slots

    def _draw_r16_uefa(self, quals):
        """[2026-12-21] UEFA 2024 이전 16강 추첨 — 조 1위 vs 다른 조 2위(같은 조 금지), 같은 나라는 되도록 피한다.
        대진 자리(8강 이후 대진)도 추첨으로 섞는다. 조 1위가 상위 시드(2차전 홈)."""
        first = [(gi, t) for pos, gi, t, _k in quals if pos == 1]
        second = [(gi, t) for pos, gi, t, _k in quals if pos == 2]
        first.sort(); second.sort()

        def cty(t):
            return (self.teams[t].entry.get("country") or "") if 0 <= t < len(self.teams) else ""
        best, best_c = None, None
        for _try in range(300):
            order = second[:]
            self.rng.shuffle(order)
            if any(f[0] == s[0] for f, s in zip(first, order)):
                continue
            conf = sum(1 for f, s in zip(first, order) if cty(f[1]) and cty(f[1]) == cty(s[1]))
            if best_c is None or conf < best_c:
                best, best_c = order, conf
            if conf == 0:
                break
        if best is None:          # 같은 조를 못 피하는 일은 없지만(조 2개 이상) 안전하게 — 한 칸씩 밀어 짝짓는다
            best = second[1:] + second[:1]
        ties = [(f[1], s[1]) for f, s in zip(first, best)]
        self.rng.shuffle(ties)
        return [x for tie in ties for x in tie]

    # ── 녹아웃 ──
    @staticmethod
    def _new_tie(stage, x, y):
        """x = 상위 시드(2레그면 2차전 홈, 단판이면 홈). y가 None이면 부전승."""
        return {"stage": stage, "home": x, "away": y, "winner": x if y is None else None, "loser": None,
                "bye": y is None, "legs": [], "agg": None, "pso": None}

    def _winner(self, rec, agg=(0, 0)):
        """단판·2차전 기록의 승자 idx(무승부 허용 경기의 무승부는 None). agg: 1차전까지 (이 경기 홈, 원정) 득점."""
        h = rec["hs"] + agg[0]
        a = rec["as"] + agg[1]
        if h > a:
            return rec["home"]
        if a > h:
            return rec["away"]
        if rec["pso"]:
            return rec["home"] if rec["pso_home_win"] else rec["away"]
        return None

    def _play_ties(self, ties, stage, *, legs, neutral, final, loser_rank, on_done=None):
        """한 단계의 대진 전부. 2레그면 1차전 전부 → yield → 2차전 전부 → yield, 단판이면 한 번에 → yield."""
        active = [t for t in ties if not t["bye"]]
        self.phase = f"{stage} 1차전" if (legs == 2 and not final) else stage
        yield _SETUP
        if legs == 2 and not final:
            for t in active:
                r1 = self._play(t["away"], t["home"], stage, leg=1)
                t["legs"].append(r1["no"])
                t["agg"] = (r1["as"], r1["hs"])
            yield f"{stage} 1차전"
            self.phase = f"{stage} 2차전"
            yield _SETUP
            for t in active:
                r1 = self.matches[t["legs"][0] - 1]
                agg = (r1["as"], r1["hs"])
                r2 = self._play(t["home"], t["away"], stage, leg=2, extra_time=True, shootout=True, agg=agg)
                t["legs"].append(r2["no"])
                t["agg"] = (agg[0] + r2["hs"], agg[1] + r2["as"])
                t["pso"] = r2["pso"]
                t["winner"] = self._winner(r2, agg=agg)
            label = f"{stage} 2차전"
        else:
            for t in active:
                r = self._play(t["home"], t["away"], stage, neutral=neutral, extra_time=True, shootout=True)
                t["legs"].append(r["no"])
                t["agg"] = (r["hs"], r["as"])
                t["pso"] = r["pso"]
                t["winner"] = self._winner(r)
            label = stage
        for t in active:
            t["loser"] = t["away"] if t["winner"] == t["home"] else t["home"]
            self.final_ranks[t["loser"]] = loser_rank
            self.eliminated.add(t["loser"])
        if on_done:
            on_done()
        yield label

    def _flow_knockout(self, slots):
        """slots: 대진 순서대로 팀 idx(부전승 자리는 None) — 길이는 2의 거듭제곱. 결승까지."""
        legs = int(self.opt.get("legs", 1))
        neutral_all = bool(self.opt.get("neutral_all"))
        cur = slots
        semi_losers = []
        while len(cur) > 1:
            size = len(cur)
            stage = STAGE_NAME.get(size, f"{size}강")
            final = size == 2
            ties = []
            for i in range(0, size, 2):
                x, y = cur[i], cur[i + 1]
                if x is None:
                    x, y = y, None
                ties.append(self._new_tie(stage, x, y))
            if final and self.opt.get("third_place") and len(semi_losers) == 2:
                # 3·4위전과 결승 대진을 함께 보여 준다(3·4위전 → 결승 순으로 치른다)
                t3 = self._new_tie("3·4위전", semi_losers[0], semi_losers[1])
                self.rounds.append({"stage": "3·4위전", "ties": [t3]})
                self.rounds.append({"stage": stage, "ties": ties})
                yield from self._play_ties([t3], "3·4위전", legs=1, neutral=True, final=True, loser_rank=4,
                                           on_done=lambda t3=t3: self.final_ranks.__setitem__(t3["winner"], 3))
            else:
                self.rounds.append({"stage": stage, "ties": ties})
            yield from self._play_ties(ties, stage, legs=legs, neutral=neutral_all or final, final=final,
                                       loser_rank=size if size > 2 else 2,
                                       on_done=(lambda t=ties[0]: self._set_champion(t)) if final else None)
            if size == 4:
                semi_losers = [t["loser"] for t in ties if t["loser"] is not None]
            cur = [t["winner"] for t in ties]

    def _set_champion(self, final_tie):
        """결승이 끝난 순간(마지막 라운드 yield 직전) — 우승·준우승 확정."""
        self.champion = final_tie["winner"]
        self.runner_up = final_tie["loser"]
        self.final_ranks[self.champion] = 1
        self.final_ranks[self.runner_up] = 2
        self._complete = True

    # ── 우측 참가팀 목록 순서(진행 중에도) ──
    def team_order(self):
        """[2026-12-12 신민용 요청] 우측 참가팀 목록 — [(팀 idx, "#" 칸 글자)], 위에서부터.
        남아 있는 팀이 위, 탈락 팀은 멀리 간 순서대로 아래(같은 단계 탈락은 리그 스테이지·조 순위 → OVR 순).
        "#": 리그 = 지금 순위(실시간) · 리그 스테이지 진행 중 = 지금 순위 · 조별리그 진행 중 = 조+순위(A1) ·
        탈락 = 떨어진 단계(조별리그·리그 스테이지 GS, 챔스 플레이오프 PO, 컵 예선 Q1·Q2…, 컵 본선 16강 전
        라운드 P1·P2…, 16강부터 16·8·4) · 3·4위전 3·4 · 결승 1·2 · 아직 남은 토너먼트 팀은 빈칸."""
        n = len(self.teams)
        if self.mode == "friendly":
            return [(i, str(i + 1)) for i in range(n)]
        if self.mode == "league":
            order = [r["team"] for r in self.table] if self.table else list(range(n))
            return [(t, str(k)) for k, t in enumerate(order, 1)]
        # 같은 단계 안 순서: 리그 스테이지 순위 / 조 순위(→ 승점·득실·다득점 → 조 순서) / OVR
        if self.table:
            pos = {r["team"]: r["pos"] for r in self.table}
            bkey = {t: (pos.get(t, n),) for t in range(n)}
        elif self.groups:
            bkey = {}
            for gi, g in enumerate(self.groups):
                for r in g["table"]:
                    bkey[r["team"]] = (r["pos"], -r["pts"], -r["gd"], -r["gf"], gi)
            for t in range(n):
                bkey.setdefault(t, (n,))
        else:
            bkey = {}
        for t in range(n):
            bkey[t] = bkey.get(t, ()) + (-self.teams[t].ovr11, t)
        main = [rd for rd in self.rounds if rd["stage"] != "3·4위전"
                and rd["stage"] != "플레이오프" and not rd["stage"].startswith("예선")]
        main_no = {id(rd): k for k, rd in enumerate(main, 1)}
        size_of = {v: k for k, v in STAGE_NAME.items()}
        lab, depth = {}, {}
        for ri, rd in enumerate(self.rounds):
            st = rd["stage"]
            for t in rd["ties"]:
                if t.get("loser") is None:
                    continue
                if st == "플레이오프":
                    lb = "PO"
                elif st.startswith("예선"):
                    lb = "Q" + "".join(ch for ch in st if ch.isdigit())
                elif st == "3·4위전":
                    lab[t["winner"]], depth[t["winner"]] = "3", (ri, 1)
                    lb = "4"
                else:
                    size = size_of.get(st) or int("".join(ch for ch in st if ch.isdigit()) or 0)
                    if size == 2:
                        lab[t["winner"]], depth[t["winner"]] = "1", (ri, 1)
                        lb = "2"
                    elif self.mode == "cup" and size > 16:
                        lb = f"P{main_no.get(id(rd), 1)}"
                    else:
                        lb = str(size)
                lab[t["loser"]], depth[t["loser"]] = lb, (ri, 0)
        for t in self.stage_out:
            if t not in lab:
                lab[t], depth[t] = "GS", (-1, 0)
        in_stage = not self.rounds and (self.table is not None or bool(self.groups))
        alive = [t for t in range(n) if t not in lab]
        alive.sort(key=lambda t: bkey[t])
        out = []
        for t in alive:
            if in_stage and self.table:
                out.append((t, str(bkey[t][0])))
            elif in_stage and self.groups:
                gi = bkey[t][4] if len(bkey[t]) > 4 else 0
                out.append((t, f"{self.groups[gi]['name'][:1]}{bkey[t][0]}"))
            else:
                out.append((t, ""))
        gone = sorted(lab, key=lambda t: (-depth[t][0], -depth[t][1], bkey[t]))
        return out + [(t, lab[t]) for t in gone]

    # ── 득점·도움 순위(진행 중에도) ──
    def player_table(self):
        out = []
        for s in self.stats.values():
            d = dict(s)
            d["rating"] = round(s["rating_sum"] / s["apps"], 2) if s["apps"] else 0.0
            d["team_label"] = self.teams[s["team"]].label
            out.append(d)
        return out

    def leaders(self, n=10):
        rows = self.player_table()
        return {"goals": sorted(rows, key=lambda r: (-r["goals"], -r["assists"], r["minutes"], r["name"]))[:n],
                "assists": sorted(rows, key=lambda r: (-r["assists"], -r["goals"], r["minutes"], r["name"]))[:n]}

    # ── 개인상(끝났을 때만) ──
    def _team_bonus(self, tidx):
        """팀 성적 가산(MVP·골든볼·베스트11 점수) — 우승 +0.15, 준우승 +0.08, 4강 +0.04."""
        r = self.final_ranks.get(tidx)
        if r == 1:
            return 0.15
        if r == 2:
            return 0.08
        if r in (3, 4):
            return 0.04
        return 0.0

    def _compute_awards(self):
        rows = self.player_table()
        if not rows:
            return
        team_min = {}
        for m in self.matches:
            for t in (m["home"], m["away"]):
                team_min[t] = team_min.get(t, 0) + (120 if m["et"] else 90)
        for r in rows:
            r["share"] = r["minutes"] / max(1, team_min.get(r["team"], 1))
            r["score"] = r["rating"] + self._team_bonus(r["team"])
        a = self.leaders()
        a = {"top_scorers": a["goals"], "top_assists": a["assists"]}
        # 최소 출전 — 팀 경기 시간의 절반(1대1은 제한 없음)
        need = 0.0 if self.mode == "friendly" else 0.5
        elig = [r for r in rows if r["share"] >= need]
        a["mvp"] = sorted(elig, key=lambda r: (-r["score"], -r["minutes"], r["name"]))[:5]
        gks = [r for r in elig if r["gk_apps"] > 0 and r["position"] == "GK"]
        a["golden_glove"] = sorted(gks, key=lambda r: (-r["clean_sheets"], r["conceded"] / max(1, r["gk_apps"]),
                                                      -r["rating"], r["name"]))[:5]
        # [2026-12-16 신민용 요청: "수비수 관련 상이 없다"] 올해의 수비수 — 등록 포지션이 수비수인 선수 중 MVP·베스트11과
        # 같은 점수(평균 평점 + 팀 성적 가산) 순, 점수가 같으면 무실점 경기가 많은 쪽. 최소 출전도 같다(절반).
        dfs = [r for r in elig if r["position"] in self._DF_POS]
        a["defender"] = sorted(dfs, key=lambda r: (-r["score"], -r["def_cs"], -r["minutes"], r["name"]))[:5]
        young = [r for r in rows if (r.get("age") or 99) <= 21 and r["share"] >= (0.3 if need else 0.0)]
        a["young"] = sorted(young, key=lambda r: (-r["score"], -r["minutes"], r["name"]))[:5]
        a["best_xi"] = self._best_xi(elig)
        a["best_xi_formation"] = self._xi_formation or "4-3-3"
        self.awards = a

    _DF_POS = ("CB", "LB", "RB", "LWB", "RWB")
    _XI_GROUPS = (("GK", ("GK",), 1), ("LB", ("LB", "LWB"), 1), ("CB", ("CB",), 2), ("RB", ("RB", "RWB"), 1),
                  ("MF", ("CDM", "CM", "CAM", "LM", "RM"), 3), ("LW", ("LW",), 1), ("ST", ("ST", "CF"), 1),
                  ("RW", ("RW",), 1))
    _XI_FALLBACK = {"LB": ("CB", "RB", "RWB"), "RB": ("CB", "LB", "LWB"), "CB": ("LB", "RB", "CDM"),
                    "MF": ("CAM", "LW", "RW"), "LW": ("LM", "RW", "CAM", "ST"), "RW": ("RM", "LW", "CAM", "ST"),
                    "ST": ("CF", "LW", "RW", "CAM"), "GK": ()}

    # [2026-12-18 신민용 요청: "게임 모드 베스트 11이 무조건 4-3-3으로 뜨는 거 아니지?"] 예전엔 4-3-3 고정이었다.
    # 이제 본 게임 대회 베스트 11과 같은 가변 포메이션 선정(game_engine._select_best_xi — 9개 포메이션 중 자리 값 합계가
    # 가장 큰 것, 제자리가 아니면 POSITION_COMPAT 인접 자리만·감점, 그룹 인원 GK 1/DF 3~5/MF 2~6/FW 1~3)을 쓴다.
    # 자리 값 = 본 게임처럼 자리 종류(GK·CB·풀백·중앙 MF·측면 MF·공격형 MF·윙어·공격수)별 상위 후보 점수 평균·표준편차로
    # 정규화한 값(best_xi_award.slot_value) — 평점이 높게 나오는 공격 자리 쪽으로 포메이션이 쏠리지 않게.
    # 선수 점수(평균 평점 + 팀 성적 가산)와 후보(절반 이상 출전)는 그대로. 채울 수 있는 포메이션이 없으면(짧은 대회·후보 부족)
    # 예전 4-3-3 그룹 방식으로 돌아간다. 대회 결과·난수와 무관한 표시용 계산이다.
    _XI_CLASS_TOP = 10
    _XI_SD_FLOOR = 0.15      # 평점 단위(본 게임 0.5는 OVR 단위) — 후보가 비슷한 종류에서 차이가 과장되지 않게

    def _best_xi(self, elig):
        """베스트 11 — [(dict(행, xi_slot=자리)), ...] GK → DF → MF → FW 순. self._xi_formation에 포메이션을 남긴다."""
        pool = sorted(elig, key=lambda r: (-r["score"], -r["minutes"], r["name"]))
        self._xi_formation = None
        try:
            from awards import best_xi_award as _BX
            from game_engine import _select_best_xi
            by, byg = {}, {}
            for r in pool:
                k = _BX.pclass(r["position"])
                if k:
                    by.setdefault(k, []).append(r["score"])
                    byg.setdefault(_BX.group(r["position"]), []).append(r["score"])

            def _ms(v):
                top = sorted(v, reverse=True)[:self._XI_CLASS_TOP]
                mu = sum(top) / len(top)
                sd = (sum((t - mu) ** 2 for t in top) / len(top)) ** 0.5
                return mu, max(sd, self._XI_SD_FLOOR)
            stg = {g: _ms(v) for g, v in byg.items()}
            stats = {k: (_ms(v) if len(v) >= 3 else stg[_BX._GROUP[k]]) for k, v in by.items()}
            cands = [r for r in pool if _BX.group(r["position"])]
            form, picks = _select_best_xi(
                cands, lambda r: r["score"], pos_of=lambda r: r["position"],
                slot_value=lambda r, s, p: _BX.slot_value(r["score"], p, s, stats))
        except Exception as _e:
            print(f"[GAME-MODE] 베스트 11 포메이션 선정 실패(4-3-3 사용): {_e}")
            form, picks = None, []
        if form:
            self._xi_formation = form
            return [dict(r, xi_slot=slot) for slot, r in picks]
        return self._best_xi_433(pool)

    def _best_xi_433(self, pool):
        """예전 4-3-3 그룹 방식 — 가변 포메이션으로 11자리를 못 채울 때만."""
        used = set()
        xi = []
        for slot, poss, cnt in self._XI_GROUPS:
            got = 0
            for tier in (poss, self._XI_FALLBACK.get(slot, ())):
                for r in pool:
                    if got >= cnt:
                        break
                    if r["id"] in used or r["position"] not in tier:
                        continue
                    used.add(r["id"])
                    xi.append(dict(r, xi_slot=slot))
                    got += 1
            for _ in range(cnt - got):
                xi.append({"xi_slot": slot, "name": "-", "id": None})
        return xi

    # ── 경기 상세 다시 만들기 ──
    def replay(self, match_no):
        """그 경기를 같은 시드로 다시 돌려 (sim, pso)를 돌려준다 — 저장한 결과와 같아야 한다."""
        rec = self.matches[match_no - 1]
        th, ta = self.teams[rec["home"]], self.teams[rec["away"]]
        return play(gm_match.side_view(th, rec.get("out_home"), rec.get("form_home") or ()),
                    gm_match.side_view(ta, rec.get("out_away"), rec.get("form_away") or ()),
                    rec["seed"], home_adv=rec["home_adv"], extra_time=rec["extra_time"],
                    agg_home=rec["agg"][0], agg_away=rec["agg"][1], home_prem=th.prem, away_prem=ta.prem,
                    shootout_if_level=rec["shootout"], legacy=self.form_v < 5)