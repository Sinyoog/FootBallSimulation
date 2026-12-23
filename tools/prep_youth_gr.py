"""[2026-12-04 유스 흐름 1시즌 통합 검증] 해외 유스 시작 월드 — 한국 18세 ST를 그리스 AEK 아테네 U-18에 둔다.
구단 고정(2026-12-04 사용자 승인 — 스페인 1부 26/26 만석, AD 알코르콘 외국인 정원 탈락으로 변경): 그리스 1부 AEK 아테네 U-18
(레기아 바르샤바 시드 2 외국인 정원 탈락 → 두 시드 모두 콜업 D 통과한 유럽 구단 중 리그 등급 최상위·1군 평균 최고, 사용자 승인).
선수 OVR은 그 1군 상위 11명 평균(반올림)에 맞추고, 1군 콜업 D(my_youth.d_check — 정원·포지션 그룹·외국인·평균−5·그룹 순위)를
그대로 판정한다(완화 없음).
없으면 "NO_CLUB"을 출력하고 월드를 만들지 않는다.
유스 재적 기간 vy_tenure=2.0(16세부터 2시즌 있었던 것으로) — 외부 성인 입단 때 육성 보상금이 0이 아닌 값으로 계산되게.
사용: PYTHONHASHSEED=0 python3 prep_youth_es.py <코드> <시드> <출력폴더>"""
import sys, os, shutil, random
CODE, SEED, OUT = sys.argv[1], int(sys.argv[2]), sys.argv[3]
sys.path.insert(0, CODE); os.makedirs(OUT, exist_ok=True); os.chdir(OUT)
shutil.copy(os.path.join(CODE, "DB", "game.db"), "world.db")
import database; database.DB_PATH = os.path.abspath("world.db"); database.init_db()
random.seed(SEED)
import game_engine as ge
from youth import my_youth as MYV
import ai_lifecycle as AL
from constants import GAME_START_YEAR, ALL_STATS, get_country_league_grade
database.reset_game_data(start_year=GAME_START_YEAR)
kor = database.get_conn().execute("SELECT name, flag FROM countries WHERE name='대한민국'").fetchone()
ge.create_player(name="Youth GR", position="ST", sub_role="", nationality=kor["name"], flag=kor["flag"],
                 talent_tier="elite", start_age=18)
c = database.get_conn(); cur = c.cursor()
vts = MYV.youth_teams(cur)
cands = sorted((t["parent"], vt, t) for vt, t in vts.items()
               if t["country"] == "그리스" and t["pname"] == "AEK 아테네" and t["aff"] and not t["closed"] and not t["grace"])
print("후보 구단", len(cands))
pick = None
for par, vt, t in cands:
    n = cur.execute("SELECT COUNT(*) FROM ai_players WHERE team_id=?", (par,)).fetchone()[0]
    grade = get_country_league_grade(t["country"], t["cgrade"])
    mx = AL._squad_min_max(grade, t["tier"])[1]
    top = [r[0] for r in cur.execute("SELECT ovr FROM ai_players WHERE team_id=? ORDER BY ovr DESC LIMIT 11", (par,))]
    tgt = round(sum(top) / len(top))
    p = ge.get_player()
    for v in range(1, 100):
        if ge.recalc_ovr(dict(p, **{s: v for s in ALL_STATS})) >= tgt:
            break
    pp = dict(p, age=18, **{s: v for s in ALL_STATS}); pp["ovr"] = ge.recalc_ovr(pp)
    ok, why = MYV.d_check(cur, par, pp)
    print(f"  {t['pname']} 1군 {n}/{mx} 상위11평균 {tgt} → OVR {pp['ovr']} D {ok} {why or ''}")
    if n < mx and ok and pick is None:
        pick = (par, vt, t, v)
if pick is None:
    print("NO_CLUB"); sys.exit(3)
par, vt, t, v = pick
offer = MYV._youth_offer_dict(t, "U-18", False, 0)
MYV.join_youth(offer)
ge.update_player(age=18, vy_stage="U-18", vy_tenure=2.0, **{s: v for s in ALL_STATS})
ge.update_player(ovr=ge.recalc_ovr(ge.get_player()))
p = ge.get_player()
print("prep_youth_gr", SEED, "youth", offer["team_name"], "parent", t["pname"], "age", p["age"], "ovr", p["ovr"],
      "vy", p.get("vy_team_id"), "tenure", p.get("vy_tenure"), "week", ge.get_state()["current_week"])
database.wait_for_pending_flush(timeout=600); database.history_drain(); database.flush_to_disk(final=True)