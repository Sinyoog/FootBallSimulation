# -*- coding: utf-8 -*-
"""[2026-12-19] 가문 시스템 통합 검증 v2 판정 — 세계 유스 입단·성인 하부 리그 진입·사는 나라 반영 코드.
tools/run_family_world.py 결과 8개(대조·실험 × 시드 4개)를 읽는다. 합격 기준은 실행 전에 고정(이 파일) — 결과를 본 뒤 바꾸지 않는다.
(이전 4런 판정 tools/eval_family_world.py와 그 불합격 기록은 그대로 둔다.)
사용: python3 tools/eval_family_world_v2.py DIR   (DIR 안의 ctl_<seed>.json · exp_<seed>.json, 시드 12345~12348)

기준
 1 오류: Traceback 0 · 가족 훅 오류 줄 0 · (실험군) 가족 주입이 전역 난수를 안 건드림
 2 1:1: 유스 입단(생성 인원 = 인원 증가, 후손 입단 ≤ 생성) · 유스 감독(증가 = 새로 만든 사람, 가문 ≤ 비선출 신규) ·
        성인 하부 리그 진입(호출 앞뒤 선수 수 같음, 바꾼 행은 모두 그 오프시즌 은퇴 대체 신인, 기록 수 = 바꾼 수)
 3 연결 무결성: 문제 0
 4 유스 입단 후손 대 비교군(같은 나이·포지션·잠재력 ±3·유스팀 나라 리그 등급) — 후손이 눈에 띄게 유리하면 불합격(지난 기준 그대로)
 5 규칙: 유스 입단 16~17세 · 하부 리그 진입 18~21세·7부 이하 · 지도자 유스 진입 26세 이상 · 30세 전 1군 감독 없음 ·
        잠재력 75 미만은 해외 유스라도 국내권과 같은 대륙
 6 세계 지표 4개(mgr_free·n95·mgr_youth_free·vy_born_senior): 시드마다 d = 시즌 3~5 평균(실험 − 대조),
   d̄ = 4개 평균, SE_d = SD_d(n−1)/√4, 합격 |d̄| ≤ max(3.18·SE_d, 대조군 시즌 3~5 평균의 1%, 3).
   나머지 세계 지표는 같은 계산을 참고로만(판정 없음). 대조군 시드끼리 편차(σ_C)도 참고로만."""
import collections
import json
import math
import os
import statistics as st
import sys

SEEDS = (12345, 12346, 12347, 12348)
JUDGED = ["mgr_free", "n95", "mgr_youth_free", "vy_born_senior"]
REF_KEYS = ["players", "n90", "vy_players", "retired_players", "managers_total", "mgr_club", "mgr_nation",
            "mgr_assistant", "mgr_youth", "mgr_asst_free", "mgr_retired", "mgr_u23", "nt_career_rows"]
SEASON_IDX = (2, 3, 4)          # 시즌 3~5
T3 = 3.18                       # 자유도 3, 95%
TOP_GRADES = ("SS", "S")
MIN_N = 5


def load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def outcome(states):
    first_age = None
    for s in states:
        if s.get("where") == "senior" and first_age is None:
            first_age = s.get("age")
    last = states[-1] if states else {}
    t1 = last.get("where") == "senior" and last.get("tier") == 1
    return first_age is not None, first_age, t1, t1 and last.get("grade") in TOP_GRADES


def family_vs_cmp(exp):
    fam, cmp_ = [], []
    for fid, g in exp.get("cmp_groups", {}).items():
        son = exp["track"]["sons"].get(fid)
        if not son or not g["cmp_ids"]:
            continue
        fam.append(outcome([s for s in son["seasons"] if s.get("ai")]))
        outs = [outcome(exp["cmp_track"].get(str(pid), [])) for pid in g["cmp_ids"]]
        if outs:
            cmp_.append((sum(o[0] for o in outs) / len(outs), [o[1] for o in outs if o[1] is not None],
                         sum(o[2] for o in outs) / len(outs), sum(o[3] for o in outs) / len(outs)))
    n = len(fam)
    if n < MIN_N or not cmp_:
        return {"표본": (n, None, None, "표본 부족")}
    res = {}
    for name, k in (("성인팀 승격률", 0), ("마지막 1부 비율", 2), ("상위 등급(SS·S) 1부 비율", 3)):
        pf = sum(1 for o in fam if o[k]) / n
        pc = st.fmean(c[k if k else 0] for c in cmp_)
        lim = pc + 2 * math.sqrt(max(pc * (1 - pc), 1e-9) / n) + 1 / n
        res[name] = (round(pf, 3), round(pc, 3), round(lim, 3), "합격" if pf <= lim else "불합격")
    fa = [o[1] for o in fam if o[1] is not None]
    ca = [a for c in cmp_ for a in c[1]]
    if len(fa) >= MIN_N and len(ca) >= 2:
        mf, mc, sd = st.fmean(fa), st.fmean(ca), st.pstdev(ca)
        lim = mc - 2 * sd / math.sqrt(len(fa)) - 0.5
        res["첫 성인팀 나이"] = (round(mf, 2), round(mc, 2), round(lim, 2), "합격" if mf >= lim else "불합격")
    else:
        res["첫 성인팀 나이"] = (len(fa), None, None, "표본 부족")
    res["표본"] = (n, len(cmp_), None, "")
    return res


def s35(r, key):
    return st.fmean(r["seasons"][i].get(key, 0) for i in SEASON_IDX)


def main(d):
    runs = {(a, s): load(os.path.join(d, f"{a}_{s}.json")) for a in ("ctl", "exp") for s in SEEDS}
    fails = []
    print("== 1. 오류·가족 훅 예외")
    for (a, s), r in sorted(runs.items()):
        ok = r["traceback_count"] == 0 and not r["family_error_lines"] and len(r["seasons"]) >= 5
        if a == "exp":
            ok &= bool(r.get("inject_global_random_untouched"))
        print(f"  {a} {s}: 시즌 {len(r['seasons'])} · Traceback {r['traceback_count']} · 가족 오류 {len(r['family_error_lines'])}"
              + (f" · 주입 전역 난수 무소비 {r.get('inject_global_random_untouched')}" if a == "exp" else "")
              + ("" if ok else "  ← 불합격"))
        if not ok:
            fails.append(f"1 {a} {s}")
    print("== 2. 1:1 유지")
    for (a, s), r in sorted(runs.items()):
        bad = [x for x in r["intake"] if x["delta"] != x["made"] or x["family_entries"] > x["made"]]
        bad += [x for x in r["youth_coach"] if x["added"] != x["new_explayer"] + x["new_nonplayer"] + x["seeded"]
                or x["new_family"] > x["new_nonplayer"]]
        bad += [x for x in r.get("senior", []) if x["delta"] != 0 or x["done"] != len(x["rows"])
                or not all(y["was_retire_repl"] for y in x["rows"])]
        fi = sum(x["family_entries"] for x in r["intake"])
        fy = sum(x["new_family"] for x in r["youth_coach"])
        fs = sum(x["done"] for x in r.get("senior", []))
        print(f"  {a} {s}: 유스 입단 {len(r['intake'])}회 · 유스 감독 {len(r['youth_coach'])}회 · 하부 리그 {len(r.get('senior', []))}회"
              f" · 위반 {len(bad)}" + (f" · 후손 유스 {fi} · 하부 리그 {fs} · 가문 유스 감독 {fy}" if a == "exp" else ""))
        if bad:
            fails.append(f"2 {a} {s}")
    print("== 3. 연결 무결성(실험군)")
    for s in SEEDS:
        r = runs[("exp", s)]
        print(f"  {s}: 문제 {len(r['link_bad'])} {r['link_bad'][:3]} · 가족 {r['family_count']}명")
        if r["link_bad"]:
            fails.append(f"3 {s}")
    print("== 4. 유스 입단 후손 대 비교군")
    for s in SEEDS:
        for k, v in family_vs_cmp(runs[("exp", s)]).items():
            print(f"  {s} {k}: 후손 {v[0]} · 비교군 {v[1]} · 한계 {v[2]} · {v[3]}")
            if v[3] == "불합격":
                fails.append(f"4 {s} {k}")
    print("== 5. 규칙")
    for s in SEEDS:
        r = runs[("exp", s)]
        bad = []
        for y in r.get("youth_where", []):
            if y["age"] not in (16, 17):
                bad.append(("유스 입단 나이", y["member"], y["age"]))
            if y["abroad"] and (y["pot"] or 0) < 75 and y["continent"] not in y["home_continents"]:
                bad.append(("75 미만 다른 대륙", y["member"], y["country"], y["home"]))
        for x in r.get("senior", []):
            for y in x["rows"]:
                if not (18 <= y["age"] <= 21) or not (1 <= y["tier"] <= 7) or y["row_age"] != y["age"]:
                    bad.append(("하부 리그", y["member"], y["age"], y["tier"]))
        for kid, k in r["track"]["coaches"].items():
            for x in k["seasons"]:
                if x.get("mgr") and x.get("mbirth") is not None:
                    if x.get("ystart") is not None and x["ystart"] - k["birth_year"] < 26:
                        bad.append(("유스 진입 나이", kid))
                    if x.get("mstatus") in ("club", "nation") and x["year"] - x["mbirth"] < 30:
                        bad.append(("30세 전 감독", kid))
        print(f"  {s}: 위반 {len(set(map(str, bad)))} {bad[:3]}")
        if bad:
            fails.append(f"5 {s}")
    print("== 6. 세계 지표(시즌 3~5 평균, 시드 4개) — |d̄| ≤ max(3.18·SE_d, 대조군 평균 1%, 3)")
    print("  지표 | d(12345, 12346, 12347, 12348) | d̄ | SE_d | 한계 | 대조군 평균 | σ_C(참고) | 판정")
    for key in JUDGED + REF_KEYS:
        ds = [s35(runs[("exp", s)], key) - s35(runs[("ctl", s)], key) for s in SEEDS]
        cs = [s35(runs[("ctl", s)], key) for s in SEEDS]
        db, se = st.fmean(ds), st.stdev(ds) / 2
        cm = st.fmean(cs)
        lim = max(T3 * se, 0.01 * abs(cm), 3)
        judged = key in JUDGED
        verdict = ("합격" if abs(db) <= lim else "불합격") if judged else "참고"
        print(f"  {key} | {', '.join(f'{x:+.1f}' for x in ds)} | {db:+.1f} | {se:.1f} | {lim:.1f} | {cm:.0f} | "
              f"{st.stdev(cs):.1f} | {verdict}")
        if judged and verdict == "불합격":
            fails.append(f"6 {key}")
    print("== 서술(판정 없음)")
    for s in SEEDS:
        r = runs[("exp", s)]
        yw = r.get("youth_where", [])
        ab = [y for y in yw if y["abroad"]]
        sen = [y for x in r.get("senior", []) for y in x["rows"]]
        print(f"  {s} 유스 입단 {len(yw)}명(해외 {len(ab)}: {[(y['pot'], y['country']) for y in ab]}) · "
              f"하부 리그 {len(sen)}명 {[(y['country'], y['tier'], y['age']) for y in sen]}")
        last = collections.Counter((t["seasons"][-1].get("where") or t["seasons"][-1].get("status"))
                                   for t in r["track"]["sons"].values() if t["seasons"])
        ent = sum(1 for k in r["track"]["coaches"].values() if any(x.get("mgr") for x in k["seasons"]))
        print(f"  {s} 아들 40명 마지막 상태 {dict(last)} · 지도자 대기 20명 중 유스 감독 진입 {ent}")
    print("\n결과:", "합격" if not fails else "불합격 — " + " / ".join(fails))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))