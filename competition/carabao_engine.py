# competition/carabao_engine.py
# [2026-12-12 신설, 신민용 확정] 잉글랜드 리그컵 "카라바오컵"(1~4부 92팀) 전용 엔진.
# 국내컵(cup_engine, FA컵식)·3·4부컵(lower_cup_engine)과 완전히 별개의 대회 — 표도 따로(carabao_*) 쓴다.
# 3·4부컵 표를 같이 쓰면 "그 나라 그 해 대회 하나"를 가정한 조회(내 경기 찾기 등)가 엉뚱한 대회를 집고
# 우승 기록이 3·4부컵으로 섞이기 때문(2026-12-12 결정).
#
# ── 확정 규칙(2026-12-12) ───────────────────────────────────────
#   예비 라운드(6주) 4팀 단판 → 1라운드(8주) 70팀 → 2라운드(14주) 46팀 → 32강(16주) → 16강(18주)
#   → 8강(23주) → 4강(36주, FA컵 8강 주, 단판) → 결승(41주, 중립 단판). 3·4위전 없음.
#   [2026-12-13 실험 B안(나), 신민용 승인 — 테스트 사본] 결승 42주 → 41주(FA컵 결승 40주 다음 주). 리그 완화를
#   부수·주별 가중치로 바꿨다(아래 CARABAO_RELIEF_WEIGHTS). 이전 완화(전 부수 같은 가중치 0.5)는 밀려난 리그 라운드가
#   FA컵 주로 들어가 원본 달력에 없던 FA컵 날짜 부족을 만들었다(상반기: 6·8·14주 → 12주 3·4부 / 하반기: 42주
#   1~4부 → 30·35·36·38주와 카라바오 4강 36주). 홀수·짝수 해 달력 전수 계산으로 고른 값.
#   [2026-12-12 실험 — 8강 23주, 테스트 사본] 8강을 35주(FA컵 16강 주)에 두면 리그·FA컵 16강·카라바오컵 8강을 같은 주에
#   치르는 1부 팀이 리그일 사이에 2일 간격을 지킬 날이 모자랐다(실측 + 동시 배정 탐색으로 '날짜 자체가 없음' 확인).
#   23주는 상반기(챔스 4강 2차전 주)라 FA컵이 없고, 재현 분석 세 시즌에서 새 실패 0건이었다. 리그 완화는 더하지 않는다.
#   [2026-12-12 채택안] 4강 홈·원정 2경기(39·41주)와 8강 37주를 버리고 위 주차로 옮겼다 — 하반기 리그 완화 주가
#   늘면서 잉글랜드 리그가 FA컵 주로 밀려 5부 이하 FA컵 날짜 배정이 실패했기 때문(1시즌 실측 불합격).
#   · 2라운드 합류: 프리미어리그(1부) 유럽대항전 미출전 팀. 32강 합류: 유럽대항전(챔스·유로파·컨퍼런스) 출전 팀.
#   · 유럽 출전 수 E가 9가 아니면: E ≤ 9 → 2부 2×(9−E)팀이 2라운드 직행(직행 순서: PL 강등팀 → 직전 챔피언십
#     순위 → 기록 없으면 OVR). E ≥ 10 → 유럽 미출전 PL 2×(E−9)팀이 1라운드부터(승격팀 → 직전 순위 낮은 순).
#     어느 쪽이든 32강 = 32팀이 된다(2라운드 = 64−2E팀).
#   · 예비 라운드 4팀: 이번 시즌 4부 중 5부에서 올라온 팀 + 부족분만큼 직전 4부 하위 팀(첫 시즌은 4부 OVR 하위 4팀).
#   · 권역 없이 라운드마다 전체 추첨(홈 = 먼저 뽑힌 팀). 예비~2라운드는 라운드명, 32강부터 강수명.
#   · 생성: 5주차 진입 때 국내컵과 함께(유럽 출전팀은 8주에 정해지므로 국내컵과 같은 방식으로 미리 계산 —
#     predict_euro_team_ids). 날짜는 국내컵·3·4부컵과 같은 배치 배정(competition_common.assign_pending_club_cup_days).
#   · 리그 일정 완화(cup_plan.predict_cup_plan이 CARABAO_RELIEF_WEEK_TIERS를 읽는다 — 주차 정의는 아래
#     CARABAO_RELIEF_WEEK_TIERS 하나뿐): 그 주에 카라바오컵을 치르는 잉글랜드 부수 전체(탈락 여부 무관) —
#     6주 4부 · 8주 2~4부 · 14주 1~4부 · 16·18주 1·2부 · 42주 1~4부. 35·36주는 넣지 않는다(FA컵 완화가 1~8부
#     [2026-12-13 실험 B안(나)] 위 주·부수는 CARABAO_RELIEF_WEIGHTS로 바뀌었다(14주 4부 없음, 결승 41주 1·2·4부).
#     전체에 이미 걸려 있다). [2026-12-12 채택안] 16·18주는 3·4부를 빼고 1·2부만(실제 대진·리그 일정 함수 평가).
#   · 연장: 결승만 연장 후 승부차기. 그 밖의 무승부(4강 포함)는 바로 승부차기(내 경기·AI 같음).

import json
import random
from database import get_conn
from competition.cup_engine import (
    _match_outcome, _winner_of, is_neutral_round, cup_home_adv,
)
from constants import week_to_day
from competition.competition_common import (league_day_map, pick_free_day,
                                            bump_match_day_generation,
                                            club_cup_day_assign_enabled)

CARABAO_COUNTRY = "잉글랜드"
CARABAO_NAME = "카라바오컵"
CARABAO_MAX_TIER = 4
# 라운드 이름 → 주 (엔진과 리그 일정 예측이 같이 읽는 유일한 정의)
CARABAO_ROUNDS = (
    ("예비 라운드", 6), ("1라운드", 8), ("2라운드", 14), ("32강", 16), ("16강", 18),
    ("8강", 23), ("4강", 36), ("결승", 41),
)
CARABAO_WEEK = dict(CARABAO_ROUNDS)
_ROUND_NAMES = [n for n, _w in CARABAO_ROUNDS]
CARABAO_RELIEF_TIERS = tuple(range(1, CARABAO_MAX_TIER + 1))
# 리그 일정 완화: 주 → 그 주에 리그를 완화하는 잉글랜드 부수([2026-12-12 채택안, 신민용 확정]).
#   예비 라운드 4부 · 1라운드 2~4부(1부는 유럽 출전 10팀 이상일 때만 1라운드라 넣지 않는다) · 2라운드 1~4부 ·
#   32강·16강 1·2부만 · 결승 1~4부. 4강(36주)은 FA컵 완화가 이미 1~8부 전체에 걸려 있어 넣지 않는다.
#   [실험 — 8강 23주] 8강(23주)도 넣지 않는다(재현 분석에서 완화 없이 두 팀 공통 가능일이 충분)
#   — 그래서 라운드 주에서 자동으로 만들지 않고 직접 적는다.
# [2026-12-13 실험 B안(나), 신민용 승인 — 테스트 사본] 주 → {부수: 리그 완화 가중치}. 가중치는 그 주를 가상 달력에서
#   하루 = 가중치만큼만 센다(작을수록 그 주 리그가 덜 들어감). 리그 일정 조건을 못 맞추면 엔진이 공통 단계값(wd)까지만
#   올린다(game_engine._league_cup_week_weights: max(표 값, wd)). 부수별로 따로 둔 이유:
#   - 4부 8주 0.65·14주 없음: 0.5·0.5면 4부 라운드가 12주로 밀려 12주에 리그 2경기인 4부 팀이 생기고 FA컵 12주
#     (3~5부) 대진 일부가 날짜를 잃었다. 이 값이면 FA컵 8·10·12·15주와 카라바오 6~18주 날짜 부족이 모두 0.
#   - 결승 41주 1부 0.5·2부 0.65·4부 0.8, 3부 없음: 결승은 실측 20경기 모두 1부끼리. 1~4부 전체 0.5면 하반기
#     라운드가 35~38주로 당겨졌다. 4부 0.8은 2부 완화로 FA컵 40주가 나빠지는 것을 상쇄한다.
# [2026-12-13 최종 설계 3번, 신민용 확정] 1부 14·16·18주 0.1(1부 15일 개막과 함께 — 유럽 토너먼트 주 1부 리그 밀도를
#   낮춘다), 3부 14주 0.35(13·15주 0.35는 카라바오 주가 아니라 constants.LEAGUE_EXTRA_WEEK_WEIGHTS). 나머지는 (나) 그대로.
#   적용 = 표 값에서 시작해 리그 조건을 못 맞출 때마다 공통 단계값과 같은 폭(LEAGUE_CUP_RELIEF_STEP)으로 올린다
#   (game_engine._league_cup_week_weights — 예전 max(표 값, 공통 단계값)은 0.1을 0.5로 덮어 써서 바꿨다).
CARABAO_RELIEF_WEIGHTS = {
    CARABAO_WEEK["예비 라운드"]: {4: 0.5},
    CARABAO_WEEK["1라운드"]: {2: 0.5, 3: 0.5, 4: 0.65},
    CARABAO_WEEK["2라운드"]: {1: 0.1, 2: 0.5, 3: 0.35},
    CARABAO_WEEK["32강"]: {1: 0.1, 2: 0.5},
    CARABAO_WEEK["16강"]: {1: 0.1, 2: 0.5},
    CARABAO_WEEK["결승"]: {1: 0.5, 2: 0.65, 4: 0.8},
}
# 예전 이름 호환(주 → 완화하는 부수) — 가중치 표에서 만든다.
CARABAO_RELIEF_WEEK_TIERS = {w: tuple(sorted(ts)) for w, ts in CARABAO_RELIEF_WEIGHTS.items()}
EURO_FULL = 9          # 유럽 출전 9팀이면 실제 대회 그대로(1라운드 70 · 2라운드 46)
PRELIM_TEAMS = 4
_ROUND_DAY_OFFSET = 2  # 날짜 배정이 꺼져 있을 때의 기본 요일(국내컵과 같은 순서의 첫 후보)


# ── 표 ─────────────────────────────────────────────────────────
def init_carabao_tables(c):
    """database.init_db에서 호출. 3·4부컵 표와 같은 컬럼 이름(is_my/my_played/my_goals … my_team_id, 연장
    스코어)을 써서 이후 화면 단계가 같은 패턴으로 읽을 수 있게 한다."""
    c.execute("""CREATE TABLE IF NOT EXISTS carabao_tournaments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, country_id INTEGER, name TEXT,
        status TEXT DEFAULT 'active',
        round_counter INTEGER DEFAULT 0,
        plan TEXT DEFAULT NULL,
        winner_team_id INTEGER DEFAULT 0,
        my_in INTEGER DEFAULT 0, my_result TEXT DEFAULT '',
        my_team_id INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS carabao_entries(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tournament_id INTEGER, team_id INTEGER, team_name TEXT,
        tier INTEGER, ovr REAL, entry_round TEXT, euro INTEGER DEFAULT 0,
        seed_rank INTEGER DEFAULT 0, alive INTEGER DEFAULT 1)""")
    from database import _ET_SCORE_DDL
    c.execute(f"""CREATE TABLE IF NOT EXISTS carabao_matches(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tournament_id INTEGER, round_name TEXT, round_idx INTEGER, week INTEGER, day INTEGER,
        home_team_id INTEGER, away_team_id INTEGER,
        home_score INTEGER DEFAULT -1, away_score INTEGER DEFAULT -1,
        pso_winner INTEGER DEFAULT 0, pso_score TEXT DEFAULT '',
        is_my INTEGER DEFAULT 0, slot INTEGER DEFAULT 0,
        my_played INTEGER DEFAULT 0, my_goals INTEGER DEFAULT 0,
        my_assists INTEGER DEFAULT 0, my_saves INTEGER DEFAULT 0,
        my_rating REAL DEFAULT 0,
        my_team_id INTEGER DEFAULT 0,
        {_ET_SCORE_DDL})""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_carabao_matches_tid_week ON carabao_matches(tournament_id, week)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_carabao_entries_tid ON carabao_entries(tournament_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_carabao_tournaments_year ON carabao_tournaments(year)")
    c.execute("""CREATE TABLE IF NOT EXISTS carabao_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, country_id INTEGER, team_name TEXT, result TEXT,
        goals INTEGER DEFAULT 0, assists INTEGER DEFAULT 0,
        caps INTEGER DEFAULT 0, rating REAL DEFAULT 0)""")


# ── 유럽 출전팀 예측(국내컵 predict_cl_team_ids와 같은 입력·같은 규칙, 유로파·컨퍼런스 포함) ──
_EURO_PRED_CACHE: dict = {}


def predict_euro_team_ids(year, season):
    """이 해 유럽 대륙 챔스·유로파·컨퍼런스 참가팀(team_id 집합) — 8주 continental_qualification.
    start_all_continental_competitions와 같은 입력(직전 시즌, allocate_continental_slots, 대회별 4팀 미만이면
    그 대회 없음). 카라바오컵은 5주에 열리므로 미리 센다. 시즌 전환 때 invalidate_caches가 비운다."""
    key = (year, season)
    if key in _EURO_PRED_CACHE:
        return _EURO_PRED_CACHE[key]
    out = set()
    prev = season - 1
    if prev >= 0:
        from competition import continental_qualification as _cq
        try:
            alloc = _cq.allocate_continental_slots("유럽", prev, year)
            for comp in ("champions", "europa", "conference"):
                if len(alloc.get(comp) or []) >= 4:
                    out.update(e["team_id"] for e in alloc[comp])
        except Exception as e:
            print(f"[CARABAO] 유럽 출전팀 예측 실패: {e}", flush=True)
    _EURO_PRED_CACHE[key] = out
    return out


_entry_cache: dict = {}


def invalidate_caches():
    _EURO_PRED_CACHE.clear()
    _entry_cache.clear()


# ── 참가팀·대진 계획 ─────────────────────────────────────────────
def england_country_id(conn=None):
    own = conn is None
    conn = conn or get_conn()
    try:
        r = conn.execute("SELECT id FROM countries WHERE name=?", (CARABAO_COUNTRY,)).fetchone()
        return r[0] if r else None
    finally:
        if own:
            conn.close()


def build_plan(tiers, euro_ids, keys, ovr):
    """참가 구성(난수 없음 — 같은 입력이면 같은 결과).
    tiers: {부수: [team_id...]}, euro_ids: 유럽 출전 1부 팀, keys: {team_id: (직전 부수, 직전 순위)},
    ovr: {team_id: 평균 OVR}. 각 부수 안 '강한 순' = (직전 부수, 직전 순위) 오름차순 → OVR 높은 순 → id.
    반환 dict: entry {team_id: 합류 라운드}, E, d(2부 2라운드 직행 수), k(1부 1라운드 투입 수), sizes {라운드: 팀 수}."""
    def strong_first(ids):
        return sorted(ids, key=lambda t: (keys.get(t, (99, 9999)), -ovr.get(t, 0.0), t))
    t1 = strong_first(tiers.get(1, []))
    t2 = strong_first(tiers.get(2, []))
    t3 = strong_first(tiers.get(3, []))
    t4 = strong_first(tiers.get(4, []))
    euro = [t for t in t1 if t in euro_ids]
    non_euro = [t for t in t1 if t not in euro_ids]
    E = len(euro)
    d = min(len(t2), 2 * (EURO_FULL - E)) if E <= EURO_FULL else 0
    k = min(len(non_euro), 2 * (E - EURO_FULL)) if E > EURO_FULL else 0
    n_pre = min(PRELIM_TEAMS, len(t4)) // 2 * 2
    entry = {}
    for t in (t4[len(t4) - n_pre:] if n_pre else []):
        entry[t] = "예비 라운드"
    for t in t4[:len(t4) - n_pre] + t3 + t2[d:]:
        entry[t] = "1라운드"
    k_teams = non_euro[len(non_euro) - k:] if k else []
    for t in k_teams:
        entry[t] = "1라운드"
    for t in t2[:d] + [x for x in non_euro if x not in set(k_teams)]:
        entry[t] = "2라운드"
    for t in euro:
        entry[t] = "32강"
    # 라운드별 팀 수(홀수면 그 라운드에서 한 팀 부전승 — 표준 92팀 구성에선 생기지 않는다)
    sizes, carry = {}, 0
    for name in ("예비 라운드", "1라운드", "2라운드", "32강"):
        n = carry + sum(1 for v in entry.values() if v == name)
        sizes[name] = n
        carry = (n + 1) // 2 if n else 0
    for name in ("16강", "8강", "4강"):
        sizes[name] = carry
        carry = (carry + 1) // 2
    sizes["결승"] = carry
    return {"entry": entry, "E": E, "d": d, "k": k, "sizes": sizes}


def start_carabao_cup(year, season):
    """5주차 진입 때 game_engine이 국내컵 생성 바로 다음에 부른다(중복 생성 방지). 반환: 만든 대회 수(0/1)."""
    from game_engine import get_player, add_log, _team_avg_ovr
    from competition.cup_engine import _my_country_id
    from competition.lower_cup_engine import _prev_season_seed_keys
    conn = get_conn()
    c = conn.cursor()
    cid = england_country_id(conn)
    if not cid or c.execute("SELECT 1 FROM carabao_tournaments WHERE year=? AND country_id=?",
                            (year, cid)).fetchone():
        conn.close()
        return 0
    rows = c.execute("""SELECT t.id, t.name, l.tier FROM teams t JOIN leagues l ON t.league_id=l.id
                        WHERE l.country_id=? AND l.tier<=? ORDER BY t.id""", (cid, CARABAO_MAX_TIER)).fetchall()
    tiers, names = {}, {}
    for tid_, nm, tier in rows:
        tiers.setdefault(tier, []).append(tid_)
        names[tid_] = nm
    if sum(len(v) for v in tiers.values()) < 8 or any(not tiers.get(t) for t in CARABAO_RELIEF_TIERS):
        conn.close()
        return 0
    ovr = {t: _team_avg_ovr(c, t) for t in names}
    keys = _prev_season_seed_keys(c, cid, season)
    euro_ids = predict_euro_team_ids(year, season) & set(tiers.get(1, []))
    plan = build_plan(tiers, euro_ids, keys, ovr)
    p = get_player()
    my_cid = _my_country_id(p) if p else None
    my_tid = (p.get("current_team_id", 0) or 0) if (p and my_cid == cid) else 0
    my_in = 1 if (my_tid and my_tid in plan["entry"]) else 0
    tier_of = {t: tr for tr, ids in tiers.items() for t in ids}
    order = {t: i for i, t in enumerate(sorted(plan["entry"], key=lambda t: (tier_of[t], keys.get(t, (99, 9999)),
                                                                               -ovr[t], t)))}
    plan_json = {"E": plan["E"], "d": plan["d"], "k": plan["k"], "sizes": plan["sizes"],
                 "weeks": CARABAO_WEEK, "euro_ids": sorted(euro_ids), "first_season": not keys}
    c.execute("""INSERT INTO carabao_tournaments(year, country_id, name, status, round_counter, plan,
                 my_in, my_team_id) VALUES(?,?,?,?,?,?,?,?)""",
              (year, cid, CARABAO_NAME, "active", 0, json.dumps(plan_json, ensure_ascii=False),
               my_in, my_tid if my_in else 0))
    tid = c.lastrowid
    c.executemany("""INSERT INTO carabao_entries(tournament_id, team_id, team_name, tier, ovr, entry_round,
                     euro, seed_rank, alive) VALUES(?,?,?,?,?,?,?,?,1)""",
                  [(tid, t, names[t], tier_of[t], ovr[t], rd, 1 if t in euro_ids else 0, order[t])
                   for t, rd in sorted(plan["entry"].items(), key=lambda kv: order[kv[0]])])
    pool = [t for t, rd in plan["entry"].items() if rd == "예비 라운드"]
    pool.sort(key=lambda t: order[t])
    _create_round(c, tid, year, 0, pool, my_tid if my_in else None)
    conn.commit()
    conn.close()
    if my_cid == cid:
        add_log(f"🏆 {year}년 {CARABAO_NAME} 개막 — 잉글랜드 1~4부 {len(plan['entry'])}팀 "
                f"(유럽대항전 출전 {plan['E']}팀은 32강부터)", "event")
    return 1


def _insert_match(c, tid, year, ridx, rname, week, h, a, slot, my_team_id, day_default):
    if year and club_cup_day_assign_enabled():
        day = 0     # 주 처리 뒤 assign_pending_club_cup_days가 같은 주 다른 대회 경기와 함께 배정
    else:
        day = pick_free_day(week_to_day(week), league_day_map(c, year, week, [h, a]), (h, a), day_default)
    is_my = 1 if (my_team_id and my_team_id in (h, a)) else 0
    c.execute("""INSERT INTO carabao_matches(tournament_id, round_name, round_idx, week, day,
                 home_team_id, away_team_id, is_my, slot, my_team_id)
                 VALUES(?,?,?,?,?,?,?,?,?,?)""",
              (tid, rname, ridx, week, day, h, a, is_my, slot, my_team_id if is_my else 0))


def _create_round(c, tid, year, ridx, pool, my_team_id):
    """라운드 ridx(CARABAO_ROUNDS 순번) 대진 — 전체 추첨(홈 = 먼저 뽑힌 팀). 인원이 홀수면 마지막에 남은
    한 팀이 부전승(경기 없이 alive 유지). 모든 라운드 단판."""
    rname, week = CARABAO_ROUNDS[ridx]
    day_default = week_to_day(week) + _ROUND_DAY_OFFSET
    draw = list(pool)
    random.shuffle(draw)
    for i in range(0, len(draw) - 1, 2):
        _insert_match(c, tid, year, ridx, rname, week, draw[i], draw[i + 1], i // 2, my_team_id, day_default)
    if len(draw) % 2:
        print(f"[CARABAO] {rname}: 인원 홀수({len(draw)}) — team_id={draw[-1]} 부전승", flush=True)
    c.execute("UPDATE carabao_tournaments SET round_counter=? WHERE id=?", (ridx, tid))
    bump_match_day_generation()


# ── 주간 처리 ───────────────────────────────────────────────────
def resync_my_carabao_registration(p=None, year=None):
    """이적으로 소속팀이 바뀌면 진행 중인 대회의 내 등록팀·미진행 경기 is_my를 맞춘다(3·4부컵과 같은 해법)."""
    from game_engine import get_player, get_state
    if p is None:
        p = get_player()
    if not p:
        return False
    if year is None:
        st = get_state()
        if not st:
            return False
        year = st["current_year"]
    my_tid = p.get("current_team_id", 0) or 0
    conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        "SELECT id, my_in, my_team_id, status FROM carabao_tournaments WHERE year=? AND status!='done'",
        (year,)).fetchall()]
    if not rows:
        conn.close()
        return False
    entered = set()
    if my_tid:
        entered = {r[0] for r in conn.execute(
            "SELECT tournament_id FROM carabao_entries WHERE team_id=? AND alive=1", (my_tid,)).fetchall()}
    changed = False
    c = conn.cursor()
    for t in rows:
        want = my_tid if (my_tid and t["id"] in entered) else 0
        if (t["my_team_id"] or 0) == want:
            continue
        c.execute("UPDATE carabao_tournaments SET my_team_id=?, my_in=? WHERE id=?",
                  (want, 1 if want else 0, t["id"]))
        c.execute("""UPDATE carabao_matches
                     SET is_my = (CASE WHEN home_team_id=? OR away_team_id=? THEN 1 ELSE 0 END),
                         my_team_id = (CASE WHEN home_team_id=? OR away_team_id=? THEN ? ELSE 0 END)
                     WHERE tournament_id=? AND home_score=-1""",
                  (want, want, want, want, want, t["id"]))
        changed = True
    if changed:
        conn.commit()
    conn.close()
    return changed


def process_carabao_week(week):
    """그 주 마지막 날 game_engine이 국내컵·3·4부컵 처리 다음에 부른다 — 내 경기(is_my)가 아닌 미진행 경기를
    AI로 치르고, 라운드가 끝났으면 다음 라운드를 만든다."""
    try:
        resync_my_carabao_registration()
    except Exception as _e:
        print("[CARABAO] resync 실패(건너뜀):", _e, flush=True)
    from game_engine import get_player
    _p = get_player()
    _my_tid_now = _p.get("current_team_id", 0) if _p else 0
    conn = get_conn()
    c = conn.cursor()
    tids = [r[0] for r in c.execute("SELECT id FROM carabao_tournaments WHERE status='active' ORDER BY id")]
    for tid in tids:
        reg = c.execute("SELECT my_team_id FROM carabao_tournaments WHERE id=?", (tid,)).fetchone()[0] or 0
        rows = c.execute("""SELECT * FROM carabao_matches WHERE tournament_id=? AND week=? AND home_score=-1
                            ORDER BY id""", (tid, week)).fetchall()
        cols = [d[0] for d in c.description] if rows else []
        for row in rows:
            m = dict(zip(cols, row))
            if m["is_my"]:
                h, a = m["home_team_id"], m["away_team_id"]
                if (reg and reg in (h, a)) or (_my_tid_now and _my_tid_now in (h, a)):
                    continue        # 내 경기 — 별도 훅(simulate_my_carabao_match / as_ai)이 처리
                print(f"[CARABAO-ORPHAN] match_id={m['id']} week={week} — AI로 진행", flush=True)
            _sim_ai_match(c, m)
        _advance_round(c, tid, week)
    conn.commit()
    conn.close()


def _team_ovr(c, team_id):
    from game_engine import _team_avg_ovr
    return _team_avg_ovr(c, team_id)


def _g2_cn(c, m):
    return f"{CARABAO_NAME} {m.get('round_name') or ''}".strip()


def _sim_ai_match(c, m, forced=None):
    """AI 경기 하나(단판). 무승부면 승부차기 — 결승만 연장 뒤."""
    h_ovr = _team_ovr(c, m["home_team_id"])
    a_ovr = _team_ovr(c, m["away_team_id"])
    from game_engine import _mgr_match_bonus_pair
    _hm, _am = _mgr_match_bonus_pair(c, m["home_team_id"], m["away_team_id"])
    _g2 = None
    _cm = None
    et = m.get("round_name") == "결승"     # 결승만 연장(그 밖은 무승부면 바로 승부차기)
    if forced is None:
        from match_sim import controlled_matches as _cm
        _g2_t = _cm.target_team_ids()
        if _g2_t and (m["home_team_id"] in _g2_t or m["away_team_id"] in _g2_t):
            _g2 = _cm.sim_target_match(m["home_team_id"], m["away_team_id"], home_adv=cup_home_adv(m.get("round_name")),
                                       extra_time=et,
                                       comp_name=_g2_cn(c, m), kind="carabao", week=m.get("week"), day=m.get("day"),
                                       targets=_g2_t, strength_rule="cup")
        if _cm.covered("carabao_entries", "carabao_matches", m["tournament_id"]):
            _g2 = _cm.sim_cover_match(m["home_team_id"], m["away_team_id"], home_adv=cup_home_adv(m.get("round_name")),
                                      extra_time=et,
                                      comp="carabao", tkey=f"carabao:{m['tournament_id']}", targets=_g2_t, prior=_g2,
                                      strength_rule="cup",
                                      match_ctx=__import__("squad.team_plan", fromlist=["team_plan"]).match_ctx(
                                          "cup", m.get("round_name"), "carabao_matches", m["id"],
                                          m.get("tournament_id"), m.get("day")))
        if _g2 is not None:
            forced = (_g2["hs"], _g2["as"])
    outcome = None if forced is not None else _match_outcome(h_ovr, a_ovr, _hm, _am,
                                                             neutral=is_neutral_round(m.get("round_name")))
    if forced is not None:
        hs, as_ = forced
    elif outcome == "home":
        hs, as_ = random.choice([1, 2, 2, 3]), random.randint(0, 1)
    elif outcome == "away":
        hs, as_ = random.randint(0, 1), random.choice([1, 2, 2, 3])
    else:
        hs = as_ = random.choice([0, 1, 1, 2])
    pso_winner, pso_score = 0, ""
    if hs == as_:
        from competition import shootout as _so
        winner_home, score, _pso_res = _so.resolve_club(m["home_team_id"], m["away_team_id"], h_ovr, a_ovr,
                                                        sim=(_g2 or {}).get("sim"), comp="carabao")
        pso_winner = m["home_team_id"] if winner_home else m["away_team_id"]
        pso_score = score
        if _g2 is not None and _cm is not None:
            _cm.note_pso(_g2, winner_home, score, _pso_res)
    c.execute("UPDATE carabao_matches SET home_score=?, away_score=?, pso_winner=?, pso_score=? WHERE id=?",
              (hs, as_, pso_winner, pso_score, m["id"]))
    _mark_loser(c, m, hs, as_, pso_winner)


def _mark_loser(c, m, hs, as_, pso_winner):
    """진 팀 alive=0(모든 라운드 단판)."""
    if pso_winner:
        loser = m["away_team_id"] if pso_winner == m["home_team_id"] else m["home_team_id"]
    else:
        loser = m["away_team_id"] if hs > as_ else m["home_team_id"]
    c.execute("UPDATE carabao_entries SET alive=0 WHERE tournament_id=? AND team_id=?", (m["tournament_id"], loser))


def tie_winner(c, m):
    """끝난 경기의 진출 팀 id(단판 — 동점이면 승부차기 승자)."""
    return _winner_of(m)


def _advance_round(c, tid, week):
    """이번 주 이 대회 경기가 모두 끝났으면 다음 라운드(또는 우승 확정)를 만든다. 다음 라운드는 직전 라운드
    승자(+ 그 라운드 합류 팀) 전체 추첨. 내 경기가 아직이면(-1) 기다린다."""
    if c.execute("SELECT COUNT(*) FROM carabao_matches WHERE tournament_id=? AND week=? AND home_score=-1",
                 (tid, week)).fetchone()[0]:
        return
    _r = c.execute("SELECT * FROM carabao_tournaments WHERE id=?", (tid,)).fetchone()
    t = dict(zip([d[0] for d in c.description], _r))
    if t["status"] == "done":
        return
    ridx = t["round_counter"]
    if CARABAO_ROUNDS[ridx][1] != week:
        return          # 이 주는 이 대회 라운드 주가 아님
    rname = CARABAO_ROUNDS[ridx][0]
    my_tid = t["my_team_id"] if t["my_in"] else None
    alive = [r[0] for r in c.execute(
        "SELECT team_id FROM carabao_entries WHERE tournament_id=? AND alive=1 ORDER BY seed_rank", (tid,))]
    if rname == "결승":
        winner = alive[0] if len(alive) == 1 else 0
        c.execute("UPDATE carabao_tournaments SET status='done', winner_team_id=? WHERE id=?", (winner, tid))
        if t["my_in"] or t["my_team_id"]:
            from game_engine import add_log
            nm = c.execute("SELECT team_name FROM carabao_entries WHERE tournament_id=? AND team_id=?",
                           (tid, winner)).fetchone()
            add_log(f"🏆 {t['year']}년 {CARABAO_NAME} 우승: {nm[0] if nm else '?'}", "event")
        return
    nxt = ridx + 1
    joining = {"예비 라운드": "1라운드", "1라운드": "2라운드", "2라운드": "32강"}.get(rname)
    # 다음 라운드에 나갈 팀 = 지금 살아 있는 팀 중 아직 합류 전인 팀(다음 라운드 합류 팀 제외) + 그 합류 팀
    later = {"1라운드": ("2라운드", "32강"), "2라운드": ("32강",), "32강": ()}
    if joining:
        skip = set(later.get(joining, ()))
        rows = c.execute("SELECT team_id, entry_round FROM carabao_entries WHERE tournament_id=? AND alive=1 "
                         "ORDER BY seed_rank", (tid,)).fetchall()
        pool = [tm for tm, er in rows if er not in skip]
    else:
        pool = alive
    _create_round(c, tid, t["year"], nxt, pool, my_tid)


# ══════════════════════════════════════════════════════════════
# ── 내 팀 경기 연결 (get_my_*/simulate_my_*) — 3·4부컵(lower_cup_engine)과 같은 구조 ──
# game_engine.advance_days의 경기 날 분기가 이 함수들을 부른다(detail.get("carabao") 또는 get_my_carabao_match).
# 화면(메인 화면 경기 카드·일정 창·커리어 창)은 2단계에서 연결한다.
# ══════════════════════════════════════════════════════════════

def _entry(tid, team_id):
    _key = (tid, team_id)
    _cached = _entry_cache.get(_key)
    if _cached is not None:
        return _cached
    conn = get_conn()
    r = conn.execute("SELECT * FROM carabao_entries WHERE tournament_id=? AND team_id=?",
                      (tid, team_id)).fetchone()
    conn.close()
    result = dict(r) if r else {"team_name": "?", "ovr": 60, "tier": None}
    if r:
        _entry_cache[_key] = result
    return result


def _my_carabao_tournament(p, year):
    from competition.cup_engine import _my_country_id
    cid = _my_country_id(p)
    if not cid:
        return None
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM carabao_tournaments WHERE year=? AND country_id=?",
        (year, cid)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_my_carabao_match(week, day=None, p=None, st=None):
    """이번 주차(또는 특정 day)에 내가 뛸 카라바오컵 경기가 있으면 dict, 없으면 None — 3·4부컵
    get_my_lower_cup_match와 같은 규약(반환 dict의 "carabao": True로 advance_days가 이 대회로 인식)."""
    from game_engine import get_player, get_state
    if p is None:
        p = get_player()
    if st is None:
        st = get_state()
    if not p or not st:
        return None
    tid = p.get("current_team_id", 0)
    if not tid:
        return None
    t = _my_carabao_tournament(p, st["current_year"])
    if not t or t["status"] == "done":
        return None
    reg_tid = t.get("my_team_id", 0)
    if not reg_tid or reg_tid != tid:
        return None

    conn = get_conn()
    if day is not None:
        m = conn.execute(
            """SELECT * FROM carabao_matches
               WHERE tournament_id=? AND week=? AND home_score=-1
                 AND (home_team_id=? OR away_team_id=?) AND day=?""",
            (t["id"], week, tid, tid, day)).fetchone()
    else:
        m = conn.execute(
            """SELECT * FROM carabao_matches
               WHERE tournament_id=? AND week=? AND home_score=-1
                 AND (home_team_id=? OR away_team_id=?)""",
            (t["id"], week, tid, tid)).fetchone()
    if not m:
        conn.close()
        return None
    is_home = (m["home_team_id"] == tid)
    opp_id = m["away_team_id"] if is_home else m["home_team_id"]
    oe = conn.execute(
        "SELECT team_name, tier FROM carabao_entries WHERE tournament_id=? AND team_id=?",
        (t["id"], opp_id)).fetchone()
    conn.close()
    return {
        "carabao": True,
        "match_id": m["id"],
        "tournament_id": t["id"],
        "opp_tier": oe["tier"] if oe else None,
        "league_name": t["name"],
        "round_name": m["round_name"],
        "opp": oe["team_name"] if oe else "?",
        "is_home": is_home,
        "neutral": is_neutral_round(m["round_name"]),   # 결승 — 화면에 "중립"
        "week": week,
    }


def get_my_carabao_matches():
    """내가 실제 출전한 카라바오컵 경기 목록(시간순) — cup_engine.get_my_cup_matches와
    100% 동일한 필드 셰이프(연도/기간/대회/라운드/상대/골/어시/선방/실점/평점/
    스코어/결과/결장사유/my_played) — career_window._cup_tab/retire_window.
    _cup_table가 그대로 재사용 가능하도록 맞췄다."""
    conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        """SELECT m.*, t.year AS t_year, t.name AS comp, t.my_team_id AS t_my_tid
           FROM carabao_matches m
           JOIN carabao_tournaments t ON m.tournament_id = t.id
           WHERE m.is_my = 1 AND m.home_score >= 0
           ORDER BY t.year, m.week""").fetchall()]

    tids = {m["tournament_id"] for m in rows}
    entries = {}
    if tids:
        ph = ",".join("?" * len(tids))
        for r in conn.execute(
                f"SELECT * FROM carabao_entries WHERE tournament_id IN ({ph})",
                tuple(tids)).fetchall():
            entries[(r["tournament_id"], r["team_id"])] = dict(r)
    conn.close()

    def _entry_lookup(tid, team_id):
        return entries.get((tid, team_id), {"team_name": "?", "ovr": 60})

    out = []
    for m in rows:
        # [2026-09 수정] 경기 행의 "그 경기 당시 내 팀" 우선, 없으면(옛 행)
        # 대회 값으로 폴백 — cup_engine.get_my_cup_matches와 동일.
        my_tid = m.get("my_team_id") or m["t_my_tid"]
        he = _entry_lookup(m["tournament_id"], m["home_team_id"])
        ae = _entry_lookup(m["tournament_id"], m["away_team_id"])
        is_home = (m["home_team_id"] == my_tid)
        opp = ae if is_home else he
        my_s = m["home_score"] if is_home else m["away_score"]
        op_s = m["away_score"] if is_home else m["home_score"]

        if m["pso_winner"]:
            won = (m["pso_winner"] == (m["home_team_id"] if is_home else m["away_team_id"]))
            result = "승(PSO)" if won else "패(PSO)"
        elif my_s > op_s:
            result = "승"
        elif my_s < op_s:
            result = "패"
        else:
            result = "무"

        from constants import day_to_iso_date_str, week_to_iso_date_str
        date_str = (day_to_iso_date_str(m["t_year"], m["day"]) if m.get("day")
                    else week_to_iso_date_str(m["t_year"], m["week"]))

        out.append({
            "year": m["t_year"], "week": m["week"], "date": date_str,
            "comp": m["comp"], "stage": m["round_name"],
            "opp": opp.get("team_name", "?"), "opp_tier": opp.get("tier"),
            "goals": m["my_goals"], "assists": m["my_assists"],
            "saves": m["my_saves"], "conceded": op_s,
            "rating": m["my_rating"],
            "score": f"{my_s}-{op_s}", "result": result,
            "absence_reason": m.get("my_absence_reason"),
            "my_played": m.get("my_played", 0),
        })
    return out


def sim_my_carabao_match_as_ai(week, p, reason="injury", day=None):
    """부상 등으로 내가 못 뛸 때 내 카라바오컵 경기를 AI끼리(내 보너스 없이)
    시뮬레이션 — cup_engine.sim_my_cup_match_as_ai와 동일 패턴."""
    info = get_my_carabao_match(week, day=day)
    if not info:
        return
    conn = get_conn()
    t = dict(conn.execute("SELECT * FROM carabao_tournaments WHERE id=?",
                          (info["tournament_id"],)).fetchone())
    m = dict(conn.execute("SELECT * FROM carabao_matches WHERE id=?",
                          (info["match_id"],)).fetchone())
    conn.close()
    # [G1] 내 팀 경기는 내가 결장해도 체인 엔진(나 없이)으로 결과를 낸다. 연장 후 동점이면 승부차기는 예전 공식.
    if m["home_score"] != -1:
        return  # 이미 처리됨(멱등)
    from game_engine import _chain_team_score
    from squad.team_plan import match_ctx as _mctx
    _cs = _chain_team_score(m["home_team_id"], m["away_team_id"], cup_home_adv(m.get("round_name")),
                            extra_time=m.get("round_name") == "결승",
                            strength_rule="cup",   # [2026-11] 결승·3·4위전만 중립   # [2026-11 전력 기준 통일]
                            match_ctx=_mctx("cup", m.get("round_name"), "carabao_matches", m["id"],
                                            m.get("tournament_id"), m.get("day") or day))   # [2026-12-11 B] 로테이션
    _sim_ai_match(get_conn().cursor(), m,
                            forced=((_cs["home_score"], _cs["away_score"]) if _cs is not None else None))
    get_conn().commit()
    from game_engine import update_player, _calc_manager_rel
    update_player(manager_relation=_calc_manager_rel(p, 0, "", played=False, not_played_penalty=2))
    # [2026-10 신민용 요청] 내가 결장한 이 경기도 경기 상세를 볼 수 있게 — 체인 엔진 기록(나 없음)을 관전 기록으로 저장.
    from match_sim import controlled_matches as _cm_abs
    _cm_abs.save_absent_match(_cs, m["home_team_id"], m["away_team_id"], info.get("is_home"),
                              t.get("name") or CARABAO_NAME, "carabao", week=week, day=m.get("day") or day,
                              reason=reason, real_ctx={"comp": "carabao", "tkey": f"carabao:{m['tournament_id']}"},
                              neutral=bool(info.get("neutral")))   # [2026-11] 중립 경기면 상세·로그에 "중립"
    _advance_after_my_match(t["id"], week)


def _advance_after_my_match(tournament_id, week):
    """내 경기가 방금 결과가 났으니, 같은 주 나머지(AI끼리) 경기까지 마저
    처리하고 라운드를 진행시킨다 — process_carabao_week가 is_my=1은
    건너뛰므로, 내 경기 쪽(simulate_my_carabao_match/AI대체)이 직접
    이 마무리를 불러줘야 한다."""
    conn = get_conn(); c = conn.cursor()
    remaining = c.execute(
        """SELECT * FROM carabao_matches
           WHERE tournament_id=? AND week=? AND home_score=-1 AND is_my=0""",
        (tournament_id, week)).fetchall()
    cols = [d[0] for d in c.description] if remaining else []
    for row in remaining:
        _sim_ai_match(c, dict(zip(cols, row)))
    _advance_round(c, tournament_id, week)
    conn.commit(); conn.close()


def simulate_my_carabao_match(week, p, day=None):
    """내가 출전하는 카라바오컵 경기 — 3·4부컵 simulate_my_lower_cup_match와 같은 흐름(전술엔진·카드·출전정지·
    벤치·경기 상세 저장). 출전정지 카운터는 국내컵·3·4부컵과 같은 cup_suspension을 쓴다. 결승만 연장 후 승부차기,
    그 밖의 무승부(4강 포함)는 바로 승부차기. 로그 마커는 ":carabao"."""
    from game_engine import (add_log, get_player, update_player,
                             _player_perf, _my_result, _update_pop, _gen_score,
                             _save_match_detail, _soft_cap,
                             _check_suspended, _check_bench, _roll_red_card,
                             _apply_red_card_dismissal,
                             _roll_card_events, _day_label)
    from constants import PERSONALITY_EFFECTS
    info = get_my_carabao_match(week, day=day)
    if not info:
        return
    conn = get_conn()
    t = dict(conn.execute("SELECT * FROM carabao_tournaments WHERE id=?",
                          (info["tournament_id"],)).fetchone())
    m = dict(conn.execute("SELECT * FROM carabao_matches WHERE id=?",
                          (info["match_id"],)).fetchone())
    conn.close()

    he = _entry(t["id"], m["home_team_id"])
    ae = _entry(t["id"], m["away_team_id"])
    is_home = info["is_home"]

    # 출전정지 체크 — [설계 메모] cup_suspension 필드를 국내컵과 공유(파일
    # 상단 설계 메모 참고).
    _suspended, _new_susp = _check_suspended(p, field="cup_suspension")
    if _suspended:
        update_player(cup_suspension=_new_susp)
        from game_engine import suspension_log_text as _susp_log_text
        add_log(_susp_log_text("cup_suspension", _new_susp),
                "event")

    _my_ovr = p.get("ovr", 40)
    _team_ovr = he["ovr"] if is_home else ae["ovr"]
    _gap = max(0.0, _my_ovr - _team_ovr)
    _benched = (not _suspended) and _check_bench(p, team_avg_ovr=_team_ovr, club_match=True)   # [2026-10 my_loan] 클럽 경기
    if _benched:
        add_log("🪑 교체 명단에서 시작", "event")
    _star = 1.0 + max(0.0, (_my_ovr - 60) / 40.0) ** 1.8 * 3.0
    bonus = _gap * 0.30 * _star + max(0.0, _my_ovr - 50) * 0.08
    bonus = _soft_cap(bonus, 30.0)
    _pe = PERSONALITY_EFFECTS.get(p.get("personality", ""), {})
    if "team_win_bonus" in _pe:
        bonus *= (1.0 + _pe["team_win_bonus"])
    bonus = 0.0   # [G1] 캐리 보정 제거(신민용 확정 5) — 내 능력치가 체인 엔진 경합에 직접 들어간다
    h_ovr = he["ovr"] + (bonus if is_home else 0)
    a_ovr = ae["ovr"] + (0 if is_home else bonus)

    my_position = p.get("position", "")
    engine_stats = None
    engine_plog = None
    player_ratings = None
    # [2026-09 신설] 정규시간 스코어(연장 결과로 덮어쓰지 않는다) / 연장 진입
    # 여부 / 교체 기록. 전술엔진이 예외로 폴백하면 그대로 None/False로 남고
    # 경기 상세는 예전과 똑같이 동작한다.
    hs90 = as90 = None
    went_et = False
    _subs = {"home": [], "away": []}
    _chain = None
    try:
        from match_sim.tactical_engine import simulate_my_match
        from game_engine import _team_formation, _chain_me_spec
        _fconn = get_conn()
        _c = _fconn.cursor()
        home_formation = _team_formation(_c, m["home_team_id"])
        away_formation = _team_formation(_c, m["away_team_id"])
        _fconn.close()
        sim = simulate_my_match(
            m["home_team_id"], m["away_team_id"], home_formation, away_formation,
            home_adv=cup_home_adv(m.get("round_name")),   # [2026-11] 결승·3·4위전만 중립, 그 전 라운드는 홈 이점
            extra_time=m.get("round_name") == "결승",
            me=_chain_me_spec(p, is_home, "out" if _suspended else ("bench" if _benched else "start")),
            strength_rule="cup",   # [2026-11 전력 기준 통일] AI 경기와 같은 전력
            match_ctx=__import__("squad.team_plan", fromlist=["team_plan"]).match_ctx("cup", m.get("round_name"), "carabao_matches", m["id"],
                                                        m.get("tournament_id"), m.get("day") or day))   # [2026-12-11 B]
        hs, as_ = sim["home_score"], sim["away_score"]
        hs90, as90 = sim.get("home_score_90", hs), sim.get("away_score_90", as_)
        went_et = bool(sim.get("went_extra_time"))
        _subs = {"home": sim.get("home_subs") or [], "away": sim.get("away_subs") or []}
        engine_stats = {"home": sim["home_stats"], "away": sim["away_stats"]}
        engine_plog = sim["possession_log"]
        player_ratings = {"home": sim.get("home_player_ratings") or [],
                          "away": sim.get("away_player_ratings") or []}
        outcome = "draw" if hs == as_ else ("home" if hs > as_ else "away")
        _chain = sim
    except Exception as _e_chain:
        from game_engine import _chain_note_error
        _chain_note_error(__name__, _e_chain)
        _chain = None
        engine_stats = engine_plog = player_ratings = None
        outcome = _match_outcome(h_ovr, a_ovr, neutral=is_neutral_round(m.get("round_name")))
        hs, as_ = _gen_score(outcome, h_ovr - a_ovr, allow_extreme=True, top=(h_ovr, a_ovr))

    pso_winner, pso_score = 0, ""
    _pso_res = None
    if hs == as_:
        from competition import shootout as _so   # [2026-12-01] 승부차기 공통 시스템(킥별) — 종료 시점 그라운드 선수(나 포함)
        win_home, pso_score, _pso_res = _so.resolve_club(m["home_team_id"], m["away_team_id"], h_ovr, a_ovr,
                                                         sim=_chain, comp="carabao")
        pso_winner = m["home_team_id"] if win_home else m["away_team_id"]

    _chain_done = False
    if _chain is not None and not _suspended:
        # [G1] 내 기록은 체인 엔진이 실제로 기록한 사건 그대로(카드 카운터도 여기서 반영).
        from game_engine import _chain_me_result
        _cr = _chain_me_result(p, _chain, is_home, "cup_suspension")
        if _cr["appeared"]:
            _benched = False          # 벤치에서 교체로 들어갔으면 출전
            goals, assists, saves, rating = _cr["goals"], _cr["assists"], _cr["saves"], _cr["rating"]
            events, detail = _cr["events"], _cr["detail"]
            _absence_reason = _cr["red_reason"]
            _yellow_cnt = _cr["yellow"]
            _chain_done = True
        elif not _benched:
            from game_engine import _chain_note_error
            _chain_note_error(__name__, RuntimeError("선발인데 출전 기록 없음"))
    if _chain_done:
        pass
    elif _suspended or _benched:
        goals, assists, saves, rating = 0, 0, 0, 0.0
        events, detail = [], {"shots": 0, "shots_on": 0, "key_passes": 0,
                              "dribbles": 0, "blocks": 0, "pass_acc": 0.0}
        _absence_reason = "suspension" if _suspended else None
        _yellow_cnt = 0
    else:
        _opp_ovr = (ae["ovr"] if is_home else he["ovr"])
        goals, assists, saves, rating, events, detail = _player_perf(
            p, outcome, is_home, hs, as_, opp_ovr=_opp_ovr,
            is_big_match=(m.get("round_name") == "결승"))
        _absence_reason = None
        _dismissed, _card_reason, _yellow_ev, _yellow_cnt = _roll_card_events(p, "cup_suspension")
        if _dismissed:
            goals, assists, saves, rating, events, detail = _apply_red_card_dismissal(
                p, field="cup_suspension", reason=_card_reason)
            _absence_reason = _card_reason
        elif _yellow_ev:
            events = list(events) + _yellow_ev
    if not (_suspended or _benched) and "cup_rating" in _pe:
        rating = max(min(4.0, rating), min(10.0, round(rating + _pe["cup_rating"], 1)))   # 이미 4.0 아래(퇴장)면 끌어올리지 않음
    if m.get("round_name") == "결승" and not (_suspended or _benched) and "big_match_rating" in _pe:
        rating = max(min(4.0, rating), min(10.0, round(rating + _pe["big_match_rating"], 1)))   # 이미 4.0 아래(퇴장)면 끌어올리지 않음

    # [2026-09 버그수정, 신민용 리포트: "2대0인데 골이 3개 어시가 3개"]
    # 이제 슬롯 치환 직후 "팀 골 합계 == 실제 스코어"를 복원하는 공용
    # 헬퍼(competition_common.merge_my_slot)로 전 대회를 통일했다 — 자세한
    # 원인/불변식은 그 함수 주석 참고.
    # [2026-09 신설, 신민용 리포트: "경기 상세에서 나만 뜨는 것 같은데
    # 다른 선수들이 골 넣어도 다 뜨게 해줘"] 내가 관여 안 한 우리 팀 득점을
    # 실제 득점자 이름과 함께 타임라인에 채운다. 반드시 merge_my_slot
    # **이전에** 불러야 한다 — 이유는 augment_team_goal_events 주석 참고.
    from competition.competition_common import (merge_my_slot,
                                                augment_team_goal_events)
    events = augment_team_goal_events(
        p, is_home, hs, as_, goals, assists, not (_suspended or _benched),
        events, engine_plog, player_ratings)
    _side_key, _idx = None, None
    if _chain is None:   # [G1] 체인 엔진 경기는 내가 이미 선수 기록줄에 있다
        _side_key, _idx = merge_my_slot(
            player_ratings, is_home, my_position,
            {"id": None, "name": p.get("name") or "나",
             "position": None, "ovr": p.get("ovr", 40),
             "goals": goals, "assists": assists,
             "shots": detail.get("shots", 0),
             "shots_on": detail.get("shots_on", 0),
             "saves": saves, "is_gk": (my_position == "GK"),
             "rating": rating, "is_me": True},
            hs, as_, played=not (_suspended or _benched))

    my_result = _my_result(outcome, is_home)

    if day is None:
        from game_engine import _week_intl_cl_day
        day = _week_intl_cl_day(week, p)

    conn = get_conn()
    # [2026-09 신설] 기록실용 90분 스코어 — database.py _ET_SCORE_COLS 참고.
    from database import ET_SCORE_SET_SQL, et_score_values
    conn.execute(f"""UPDATE carabao_matches SET home_score=?, away_score=?,
                    {ET_SCORE_SET_SQL},
                    pso_winner=?, pso_score=?, my_played=?,
                    my_saves=?, my_goals=?, my_assists=?, my_rating=?, day=?
                    WHERE id=?""",
                 (hs, as_, *et_score_values(hs90, as90, went_et),
                  pso_winner, pso_score, 0 if (_suspended or _benched) else 1,
                  saves, goals, assists, rating, day, m["id"]))
    # [버그수정, 테스트 중 발견] _sim_ai_match는 패자를 alive=0으로
    # 표시하는데, 이 함수(내 팀 경기)는 그걸 빼먹어서 내가 진 경기 이후에도
    # 내 팀이 계속 다음 라운드에 남아있는 버그가 있었다 — 여기서도 동일하게
    # 패자를 탈락 처리한다.
    _mark_loser(conn.cursor(), m, hs, as_, pso_winner)
    conn.commit()
    conn.close()

    _update_pop(p, goals, assists, rating)
    p2 = get_player()
    # [2026-11 통일] 리그와 같은 결과 기반 공식(game_engine.match_stress_gain) — 예전 +20 고정
    from game_engine import match_stress_gain
    ns = min(100, p2["stress"] + match_stress_gain(my_result))
    nh = p2["happiness"]
    if my_result == "win":
        nh = min(100, nh + 4)
    elif my_result == "loss":
        nh = max(0, nh - 4)
    update_player(stress=ns, happiness=nh)

    rs = {"win": "승", "draw": "무", "loss": "패"}.get(my_result, "")
    pso_txt = ""
    my_tid = p.get("current_team_id", 0)
    if pso_winner:
        # [2026-10 신민용 요청] "(무)  (승부차기 5-3 패)" 대신 "승부차기 (5-3) 패배"로 —
        # 결과 칸 자체를 바꾼다(로그 '경기' 필터가 줄 끝 결과 표기로 결과 줄을 찾는다).
        from game_engine import pso_result_text
        pso_txt = pso_result_text(pso_score, pso_winner == my_tid)
        rs = "무"

    comp_name = f"{t['name']} {m['round_name']}".strip()
    home_disp = he["team_name"]
    away_disp = ae["team_name"]
    pso = {"won": pso_winner == my_tid, "score": pso_score} if pso_winner else None
    if pso and _pso_res:   # [2026-12-01] 킥별 기록(경기 상세)
        from competition import shootout as _so
        pso.update(_so.detail(_pso_res))
    detail_id = _save_match_detail(
        p, week, comp_name, is_home, home_disp, away_disp,
        hs, as_, my_result, goals, assists, saves, rating,
        events, not (_suspended or _benched), _benched, detail, pso=pso,
        engine_stats=engine_stats, engine_plog=engine_plog, player_ratings=player_ratings,
        match_extra={"score_90": ([hs90, as90] if hs90 is not None else [hs, as_]),
                     "went_extra_time": went_et, "subs": _subs,
                     "neutral": bool(is_neutral_round(m.get("round_name")))},   # [2026-11] 경기 상세 머리글 "(중립)"
        # [2026-10 신설] 이 경기 AI 선수 실측 기록(real_stats)
        real_ctx={"comp": "carabao", "tkey": f"carabao:{m['tournament_id']}", "home": m["home_team_id"], "away": m["away_team_id"]})
    marker = f" [match:{detail_id}:carabao]" if detail_id else ""

    add_log("─" * 44, "sep")
    add_log(f"🏆 {comp_name}  {_day_label(week, day)}{marker}", "match")
    add_log(f"   {home_disp} {hs}-{as_} {away_disp}  {pso_txt or f'({rs})'}", "match")
    # [2026-12] 결장(벤치·정지·부상)이면 리그처럼 사유 한 줄 — 예전엔 '평점 0.0 골 0 어시 0'이 찍혔다.
    from game_engine import log_my_match_stat_line as _lmsl
    _lmsl(p, not (_suspended or _benched), _benched, rating, goals, assists, saves, absence_reason=_absence_reason)

    _advance_after_my_match(t["id"], week)