"""[2026-12-04 오퍼 창 난수 분리 검증] 유스 소속 16세 시작 월드 만들기(prep_world.py의 유스판).
같은 시작 월드에서 유스 노출 효과만 켜고/끄고(BOT_MYV_E) 돌려 성인 카드 수만 달라지게 하려는 용도.

사용: PYTHONHASHSEED=0 python3 prep_youth.py <코드폴더> <시드> <출력폴더> [선수 이름]
  · 선수 이름은 오퍼 관심 해시 키에 들어간다 — 노출 효과 켬/끔에서 성인 카드 수가 실제로 달라지는 이름을 고정해 쓴다
    (2026-12-04 검증: "Youth Bot 59" — 시드 1·2 월드 모두 노출 켬 5장 / 끔 1장).
  · 한국 국적 16세 ST, 재능 elite, 에이전트 없음.
  · 2000년 1주차에 K리그1 팀 중 모구단 팀 평균이 중간인 구단의 가상 유스(U-18)에 입단(join_youth) — 오퍼 창은 열지 않는다.
    (국내 유스라야 노출 효과가 국내 1·2부 성인 관심에 걸려 성인 카드 수가 달라진다.)
"""
import sys, os, shutil, random
CODE, SEED, OUT = sys.argv[1], int(sys.argv[2]), sys.argv[3]
NAME = sys.argv[4] if len(sys.argv) > 4 else "Youth Bot"
sys.path.insert(0, CODE); os.makedirs(OUT, exist_ok=True); os.chdir(OUT)
shutil.copy(os.path.join(CODE, "DB", "game.db"), "world.db")
import database; database.DB_PATH = os.path.abspath("world.db"); database.init_db()
random.seed(SEED)
import game_engine as ge
from youth import my_youth as MYV
from constants import GAME_START_YEAR
database.reset_game_data(start_year=GAME_START_YEAR)
kor = database.get_conn().execute("SELECT name, flag FROM countries WHERE name='대한민국'").fetchone()
ge.create_player(name=NAME, position="ST", sub_role="", nationality=kor["name"], flag=kor["flag"],
                 talent_tier="elite", start_age=16)
c = database.get_conn()
cur = c.cursor()
vts = MYV.youth_teams(cur)
cands = []
for vt, t in vts.items():
    if t["country"] == "대한민국" and t["tier"] == 1 and not t["closed"] and not t["grace"]:
        avg = cur.execute("SELECT AVG(ovr) FROM ai_players WHERE team_id=?", (t["parent"],)).fetchone()[0] or 0
        cands.append((avg, vt, t))
cands.sort(key=lambda x: (x[0], x[1]))
avg, vt, t = cands[len(cands) // 2]
stage = MYV.stage_for_age(16, t["aff"])
offer = MYV._youth_offer_dict(t, stage, True, 0)
ok = MYV.join_youth(offer)
p = ge.get_player()
print("prep_youth", SEED, "youth", offer["team_name"], "ok", ok, "age", p["age"], "ovr", p["ovr"], "vy", p.get("vy_team_id"),
      "week", ge.get_state()["current_week"])
database.wait_for_pending_flush(timeout=600); database.history_drain(); database.flush_to_disk(final=True)