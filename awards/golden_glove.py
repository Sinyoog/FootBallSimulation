"""[2026-11-29 신설, 신민용 확정 — 골든글러브 v3.2] 골든글러브 전용 채점 — 순수 계산 모듈(DB·난수 없음).
게임(game_engine·competition/olympics.py)과 오프라인 측정 도구가 이 모듈 하나를 같이 쓴다 — 같은 식이 두 곳에 있지 않게.
데이터 수집(대회별 GK 기록·팀 경기·상대·진출 단계)은 호출부가 맡고, 이 모듈은 모은 값만 받아 자격·점수·순위를 정한다.

엔진 구조(ai_lifecycle._gk_align_team): AI GK의 실점·클린시트는 팀의 그 대회 실제 결과를 출전 수대로 나눈 값(팀 수비 기록)이고,
선방률만 GK 개인 값(그 대회 상대 공격진 대비 OVR 기대치 + 운)이다. AI GK 평점은 사실상 OVR이라 비중을 낮게 둔다.

[확정 공식 v3.2 — 32시즌 오프라인 측정 G1~G5 통과(criteria_gg_v3·v3_1·v3_2)]
  대상 대회 종류(kind): league · cup(국내컵) · lower_cup(하위컵) · club(챔스·유로파·컨퍼런스) · cwc(클럽월드컵) ·
                        intl(월드컵·대륙컵·지역컵) · olympic(U-23 올림픽). 대륙·국내 슈퍼컵은 골든글러브 없음.
  자격  리그 = 리그 경기 50% 이상.
        그 외 = 녹아웃 16강 이상 진출(16강·8강·4강·3위·4위·준우승·우승 — 조별·리그페이즈·플레이오프·32강 이전 탈락 제외,
               16강 라운드가 없는 16팀 이하 녹아웃 국내컵·하위컵은 전원 통과)
               + 출전 max(2, min(3, P)) 경기 이상(P = 그 팀이 그 대회에서 최대한 치를 수 있었던 경기 = 팀 경기 + 남은 녹아웃 경기)
               + 자기 팀 그 대회 경기 50% 이상.
  점수(리그 9.5 / 그 외 10.0 — 같은 대회 안에서만 비교)
    선방 4.0   같은 대회 자격 GK 평균 m_c 대비 상대 비교 — 환경 보정 선방률(실제 − (실제 상대 기대 − 표준 상대 92.5 기대),
               그 GK OVR로)을 m_c 쪽으로 슈팅 k개 축소(리그 150, 그 외 60), band(축소 − m_c, −6%p → 0, +6%p → 1).
               m_c = 자격 GK 슈팅 가중 평균(자격 GK 3명 미만이면 시즌·종류 평균).
    실점 2.0   경기당 실점(경기 k개 축소 — 리그 8, 그 외 3, 시즌·종류 평균 쪽) ÷ g, band(2.1 → 0, 0.8 → 1)
    클린시트 2.0  클린시트율(같은 축소) × g, band(0.12 → 0, 0.50 → 1)
               g = 상대 강도 = clamp(1 + (상대 공격진 평균 − 92.5)/32.5, 0.7, 1.2), 리그는 1.
    평점 0.5   band(6.0 → 0, 7.5 → 1)
    출전       리그 1.0 × band(출전 비율 70% → 0, 100% → 1) / 그 외 0.75 × band(50% → 0, 100% → 1)
    진출 단계 0.75 (리그 외) × 단계표(야신상 CUP/CONT/INTL_STAGE) × 출전 비율
  순위  개인 점수(진출 단계 뺀 합) 순서 → 인접 두 후보 중 아래 후보의 총점이 더 높고 개인 점수 차 0.10 미만일 때만 교체를
        반복(정확히 0.10이면 안 바꿈) — 개인 점수가 0.10 이상 앞선 GK는 단계로 역전되지 않는다. 동점: 축소 선방률 →
        경기당 실점 → 선수 번호. 실점 0은 실제 0(예전 '0 = 기록 없음' 처리 버그 없음).
  시즌·종류 평균(실점·클린시트 축소 목표)은 같은 묶음(GROUP)의 자격 GK 전원 — 호출부가 그 해 같은 종류 대회를 한 번에 넘긴다.
"""
from awards import yashin_award as _Y

ROW_FORMAT = "gg_v3"            # 저장 행 표시(season_individual_awards.xi_formation) — 세계 기록실 'GG v3.2'
DISPLAY_TAG = "GG v3.2"

W_SAVE, W_GC, W_CS, W_RATING = 4.0, 2.0, 2.0, 0.5
W_PART_LEAGUE, W_PART_OTHER, W_STAGE = 1.0, 0.75, 0.75
G_LOW, G_HIGH, STD_ATT, ATT_SPAN = 0.7, 1.2, 92.5, 32.5
K_SHOTS = {"league": 150}
K_SHOTS_OTHER = 60
K_M = {"league": 8}
K_M_OTHER = 3
MIN_APPS, MIN_APPS_FLOOR = 3, 2
REL_BAND = 0.06
CONTEST_X = 0.10
KO16 = frozenset({"16강", "8강", "4강", "3위", "4위", "준우승", "우승"})
REMAIN = {"우승": 0, "준우승": 0, "3위": 0, "4위": 0, "4강": 1, "8강": 2, "16강": 3}
STAGE_TABLE = {"cup": _Y.CUP_STAGE, "lower_cup": _Y.CUP_STAGE, "club": _Y.CONT_STAGE, "cwc": _Y.CONT_STAGE,
               "intl": _Y.INTL_STAGE, "olympic": _Y.INTL_STAGE,
               "carabao": _Y.CUP_STAGE}     # [2026-12-14] 카라바오컵 — 국내컵과 같은 단계표, 자기 묶음
GROUP = {"league": "league", "cup": "cup", "lower_cup": "lower_cup", "club": "club", "cwc": "club",
         "intl": "intl", "olympic": "olympic", "carabao": "carabao"}
KINDS = tuple(GROUP)
_DEFAULT_MEANS = (0.75, 1.3, 0.3)


def _r9(v):
    return round(v, 9)


def prepare_entry(e):
    """e(제자리): 필수 키 pid, team, apps(그 대회 출전), team_m(자기 팀 그 대회 경기 수 — 리그는 풀시즌 경기 수),
    sv(선방), gc(실점), cs(클린시트), rating, ovr(GK 시즌 OVR), opp_att(상대 공격진 값 목록 — AI는 팀이 그 대회에서
    만난 상대, 내 선수는 내가 뛴 경기 상대), stage(진출 단계 라벨 — 리그는 None). 파생값을 채운다."""
    oa = [a for a in (e.get("opp_att") or ()) if a is not None]
    e["att_mean"] = (sum(oa) / len(oa)) if oa else None
    e["shift"] = _Y.env_shift(e.get("ovr") or 70, [(1, oa)]) if oa else 0.0
    sv, gc, apps = (e.get("sv") or 0), (e.get("gc") or 0), (e.get("apps") or 0)
    shots = sv + gc
    e["shots"] = shots
    e["raw_rate"] = (sv / shots) if shots > 0 else None
    e["std"] = (e["raw_rate"] - e["shift"]) if e["raw_rate"] is not None else None
    e["gcpm"] = gc / apps if apps else None
    e["csr"] = (e.get("cs") or 0) / apps if apps else None
    e["share"] = min(1.0, apps / float(e.get("team_m") or 1))
    return e


def small_cup(comp):
    """16강 라운드가 없는 16팀 이하 녹아웃 국내컵·하위컵 — 참가팀 전원이 '최종 16팀 안'."""
    if comp.get("kind") not in ("cup", "lower_cup", "carabao") or comp.get("has_r16"):
        return False
    n = comp.get("n_teams")
    if n is None:
        n = len({e["team"] for e in comp.get("ents") or ()})
    return n <= 16


def min_apps(e):
    rem = REMAIN.get(e.get("stage"))
    if rem is None:
        return MIN_APPS
    return max(MIN_APPS_FLOOR, min(MIN_APPS, (e.get("team_m") or 0) + rem))


def why_ineligible(comp, e):
    """자격이 없으면 사유 문자열, 있으면 None."""
    apps, tm = (e.get("apps") or 0), (e.get("team_m") or 0)
    if comp["kind"] == "league":
        return None if apps >= 0.5 * tm else "리그 경기 50% 미만"
    if e.get("stage") not in KO16 and not small_cup(comp):
        return f"16강(녹아웃) 전 탈락({e.get('stage') or '그 전'})"
    mn = min_apps(e)
    if apps < mn:
        return f"출전 {apps}경기 < {mn}"
    if apps < 0.5 * tm:
        return f"팀 경기 50% 미만({apps}/{tm})"
    return None


def _wm(lst):
    s = sum(w for _v, w in lst)
    return (sum(v * w for v, w in lst) / s) if s else 0.0


def group_means(comps):
    """{묶음: (선방 평균, 경기당 실점 평균, 클린시트율 평균)} — 자격 GK(출전 가중). prepare_entry·elig가 끝난 entry 기준."""
    acc = {}
    for comp in comps:
        g = GROUP[comp["kind"]]
        for e in comp["ents"]:
            if not e.get("_gg_elig"):
                continue
            a = acc.setdefault(g, [0.0, 0.0, [], []])
            if e["std"] is not None and e["shots"]:
                a[0] += e["std"] * e["shots"]
                a[1] += e["shots"]
            a[2].append((e["gcpm"], e["apps"]))
            a[3].append((e["csr"], e["apps"]))
    return {g: ((a[0] / a[1]) if a[1] else 0.75, _wm(a[2]), _wm(a[3])) for g, a in acc.items()}


def parts_of(comp, e):
    """(항목 점수 dict, 개인 점수, 총점, g) — prepare/shrink가 끝난 entry."""
    lg = comp["kind"] == "league"
    g = 1.0
    if not lg and e["att_mean"] is not None:
        g = max(G_LOW, min(G_HIGH, 1.0 + (e["att_mean"] - STD_ATT) / ATT_SPAN))
    p = {"save": W_SAVE * _Y.band(e["_gg_shrunk"] - comp["_gg_m_c"], -REL_BAND, REL_BAND),
         "gc": W_GC * _Y.band(e["_gg_gc_s"] / g, 2.1, 0.8),
         "cs": W_CS * _Y.band(e["_gg_cs_s"] * g, 0.12, 0.50),
         "rating": W_RATING * _Y.band(e.get("rating") or 0.0, 6.0, 7.5),
         "part": (W_PART_LEAGUE * _Y.band(e["share"], 0.70, 1.0)) if lg else (W_PART_OTHER * _Y.band(e["share"], 0.5, 1.0)),
         "stage": 0.0 if lg else W_STAGE * STAGE_TABLE[comp["kind"]].get(e.get("stage"), 0.0) * e["share"]}
    tot = sum(p.values())
    return p, tot - p["stage"], tot, g


def contest_order(rows, x=CONTEST_X):
    """rows: 개인 점수 순 [총점, 개인 점수, ...] — 제자리 근접 경쟁 정렬."""
    moved = True
    while moved:
        moved = False
        for i in range(len(rows) - 1):
            a, b = rows[i], rows[i + 1]
            if _r9(b[0]) > _r9(a[0]) and _r9(a[1] - b[1]) < _r9(x):
                rows[i], rows[i + 1] = b, a
                moved = True
    return rows


def select(comps, means=None):
    """comps: [{"key": 대회 식별자, "kind": 종류, "has_r16": bool(국내컵·하위컵), "n_teams": 참가팀 수(선택),
                "ents": [entry, ...]}] — 그 해 같은 묶음 대회를 한꺼번에.
    반환 {key: [{"entry", "total", "personal", "parts", "g", "personal_rank"}, ...]} — 수상 순서(0번 = 수상자, 자격 GK만).
    means를 주면 묶음 평균으로 그 값을 쓴다(없는 묶음은 계산)."""
    for comp in comps:
        for e in comp["ents"]:
            if "shots" not in e:
                prepare_entry(e)
            e["_gg_why"] = why_ineligible(comp, e)
            e["_gg_elig"] = e["_gg_why"] is None
    gm = group_means(comps)
    if means:
        gm.update(means)
    out = {}
    for comp in comps:
        g = GROUP[comp["kind"]]
        m_sv, m_gc, m_cs = gm.get(g, _DEFAULT_MEANS)
        ks = K_SHOTS.get(g, K_SHOTS_OTHER)
        km = K_M.get(g, K_M_OTHER)
        el = [e for e in comp["ents"] if e["_gg_elig"] and e["std"] is not None and e["shots"]]
        m_c = (sum(e["std"] * e["shots"] for e in el) / sum(e["shots"] for e in el)) if len(el) >= 3 else m_sv
        comp["_gg_m_c"] = m_c
        rows = []
        for e in comp["ents"]:
            e["_gg_shrunk"] = m_c if (e["std"] is None or not e["shots"]) else (e["std"] * e["shots"] + m_c * ks) / (e["shots"] + ks)
            e["_gg_gc_s"] = (((e["gcpm"] or 0) * e["apps"] + m_gc * km) / (e["apps"] + km)) if e["apps"] else m_gc
            e["_gg_cs_s"] = (((e["csr"] or 0) * e["apps"] + m_cs * km) / (e["apps"] + km)) if e["apps"] else m_cs
            if not e["_gg_elig"]:
                continue
            p, pers, tot, gg = parts_of(comp, e)
            rows.append([tot, pers, p, gg, e, 0])
        rows.sort(key=lambda t: (-_r9(t[1]), -t[4]["_gg_shrunk"],
                                 t[4]["gcpm"] if t[4]["gcpm"] is not None else 99, t[4]["pid"]))
        for i, t in enumerate(rows):
            t[5] = i + 1
        contest_order(rows)
        out[comp["key"]] = [{"entry": t[4], "total": t[0], "personal": t[1], "parts": t[2], "g": t[3],
                             "personal_rank": t[5]} for t in rows]
    return out


def award_fields(res):
    """저장 행 칸(season_individual_awards) — 수상자 결과 하나(select의 0번)를 행 형식으로.
    total_score = 총점, score_rating = 대회 평점(표의 '평점' 칸 의미 유지), xi_formation = ROW_FORMAT,
    세부 점수: team_trophy = 선방, national_trophy = 실점, individual_trophy = 클린시트, score_position_adj = 출전,
    score_trophy = 진출 단계, score_goals_assists = 평점 점수(골·도움은 GK에 의미 없음 — 이 형식에서만)."""
    p = res["parts"]
    return {"total_score": round(res["total"], 4), "team_trophy": round(p["save"], 4), "national_trophy": round(p["gc"], 4),
            "individual_trophy": round(p["cs"], 4), "score_position_adj": round(p["part"], 4),
            "score_trophy": round(p["stage"], 4), "score_goals_assists": round(p["rating"], 4),
            "xi_formation": ROW_FORMAT}