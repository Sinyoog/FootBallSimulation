# -*- coding: utf-8 -*-
"""[2026-12-19 신설, 신민용 확정 — 가문(자녀) 시스템 1단계] family/core.py (가족 관련 파일은 전부 family/ 폴더)
플레이어의 자녀·후손이 결혼하고 아이를 낳으며 여러 세대로 이어지는 가문 기록.

1단계 범위: 데이터 표(database.init_db) · 후손 결혼/임신/출산 판정 · 선수 재능·지휘 재능 상속 · 국적·배우자 생성.
  (플레이어 결혼·출산 시도 버튼·출산 페널티 = 2단계, 16세 선수 진입·U-15 = 3단계, 진로 = 5단계, 여자 이름 = 6단계)

원칙
  - 가문 구성원에게서 이어지는 자녀만 가문에 등록한다. 배우자는 가문 밖 사람(행을 만들지 않음) — 자녀의 다른
    부모로서 재능·국적 상속에만 참여한다.
  - 모든 판정은 전용 난수(가문 키 + 가족 ID + 연도 + 용도)를 쓴다. AI 세계 난수(random 전역)를 쓰지 않고,
    AI 표(ai_players 등)를 건드리지 않는다 → 출생~16세 진입 전까지 AI 세계 결과는 원본과 같다.
  - 같은 판정을 다시 실행해도(재실행·불러오기) 결과가 같고, 같은 아이가 두 번 생기지 않는다
    (판정: last_tick_year, 출생: UNIQUE(born_preg_id, born_order) + 임신 delivered 표시를 한 트랜잭션에서).

시간표(후손): 매년 1주차 = 결혼·임신 판정, 성공하면 그해 41주차 출산, 출산 다음 해 판정 건너뜀, 그다음 해 재개.
  _advance_week가 4주씩 건너뛰어 1주차·41주차를 정확히 안 밟아도, 연도 판정은 "그해 아직 안 했으면",
  출산은 "예정 (연도, 주)가 지났으면" 처리해서 늦게라도 정확히 한 번 일어난다(예정 주차는 항상 명목값 41).
"""
import math
import random
import zlib
from statistics import NormalDist

# ── 확정 수치 ───────────────────────────────────────────────────────────────────────────────────────────
TARGET_DIST = (0.15, 0.25, 0.30, 0.20, 0.10)      # 목표 자녀 수 0~4명(후손, 태어날 때 1회)  [2026-12-19: 20/30/30/13/7 → 15/25/30/20/10]
NEVER_MARRY_SHARE_OF_ZERO = 0.60                  # 목표 0명 중 평생 미혼 60% / 결혼했지만 자녀 없음 40%
MARRY_AGE_BANDS = ((20, 24, 0.15), (25, 29, 0.40), (30, 34, 0.30), (35, 39, 0.12), (40, 45, 0.03))
PREG_PROB = ((19, 0.0), (34, 0.85), (39, 0.75), (42, 0.45), (45, 0.15), (49, 0.03))   # 임신하는 사람 나이 상한별
PREG_LAST_AGE = 49                                # 이 나이를 넘으면 새 임신 판정 없음
TWIN_P = 0.01
SON_P = 0.70                                      # 아들:딸 70:30 (모든 세대)
MAX_CHILDREN = 4
JUDGE_WEEK = 1                                    # 연간 판정 주차(플레이어·후손 공통)
BIRTH_WEEK = 41                                   # 1주차 판정 + 40주
# [2026-12-19 확정] 재능은 가문 쪽 부모 한 명만 본다(배우자 재능 없음).
# 선수 재능: 자녀 z = 0.4 × 가문 쪽 부모 z + √0.84 × N(0,1) → 부모와 상관 0.4, 분산 1
#   (예전 식 0.8 × (부모 z 합)/2 + √0.68 × N에서 배우자 z가 N(0,1)이었던 것과 분포가 같다)
FOOT_B = 0.4
FOOT_NOISE = math.sqrt(1.0 - FOOT_B * FOOT_B)
# 지휘 재능: (0.1/√2) × 가문 쪽 부모 축구 z + √0.995 × N(0,1) (예전 식에서 배우자 몫을 무작위로 합친 것과 같은 분포)
COACH_K = 0.1
COACH_B = COACH_K / math.sqrt(2.0)
COACH_NOISE = math.sqrt(1.0 - COACH_B * COACH_B)
# 배우자 국적: 같은 국적 75% / 사는 나라 20%(해외일 때만 — 아니면 같은 국적에 합침) / 같은 대륙 다른 나라 5%
# [2026-12-19 변경] 배우자 국적은 사는 나라 중심 — 해외 거주(사는 나라가 내 국적 아님): 사는 나라 60 · 내 국적 35 ·
# 사는 나라와 같은 대륙 다른 나라 5 / 국적 나라 거주: 그 나라 95 · 같은 대륙 다른 나라 5 (예전 같은 국적 75 · 사는 나라 20 · 대륙 5)
SPOUSE_NAT_ABROAD_RES = 0.60
SPOUSE_NAT_ABROAD_OWN = 0.35
SPOUSE_NAT_HOME = 0.95
# [2026-12-19 신설] 사는 나라(따로 저장) — 은퇴·무소속이 될 때 그 나라에 남을 확률, 일반인·관계자가 결혼할 때 배우자 나라로 옮길 확률
SETTLE_STAY_SPOUSE_P = 0.80     # 배우자가 그 나라 사람
SETTLE_STAY_P = 0.40            # 그 밖
MARRY_MOVE_P = 0.30
SPOUSE_MIN_AGE = 20                               # 배우자 나이 범위를 써도 결혼할 때 20세 미만이 되지 않게
# [2026-12-19 확정] 배우자 나이 차이(띠별 확률, 최소, 최대) — 가까운 차이가 흔하고 13살 이상은 드물게.
SPOUSE_GAP_BANDS = ((0.60, 0, 3), (0.28, 4, 7), (0.10, 8, 12), (0.02, 13, 20))
SPOUSE_MAN_OLDER_P = 0.60                         # 남자 쪽이 나이가 많을 확률(나머지는 여자 쪽이 많음)
SPOUSE_CAND_MIN, SPOUSE_CAND_MAX = 3, 5           # 플레이어 결혼 후보 수

# 고정 분위표 — AI 16~20세 잠재력(99 상한) 누적 분포, 2000년 새 세계(11.2만 명)에서 한 번 뽑아 고정.
# POT_CDF[v-1] = P(잠재력 ≤ v). 매번 DB를 훑지 않고, 결과가 세이브와 무관하게 재현된다.
POT_CDF = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 9e-06, 0.000473, 0.003838,
           0.005454, 0.007391, 0.010015, 0.016433, 0.027992, 0.040408, 0.052405, 0.063982, 0.076104, 0.08628,
           0.096857, 0.111362, 0.218761, 0.238122, 0.254947, 0.272184, 0.288215, 0.30247, 0.317296, 0.334889,
           0.356384, 0.382278, 0.405897, 0.426837, 0.445698, 0.466353, 0.483322, 0.50029, 0.51733, 0.535057,
           0.552508, 0.569423, 0.584383, 0.601441, 0.619373, 0.638404, 0.657059, 0.680035, 0.701538, 0.720881,
           0.738358, 0.755621, 0.77009, 0.782632, 0.794664, 0.807803, 0.822031, 0.835206, 0.848033, 0.862029,
           0.876338, 0.889022, 0.900706, 0.910659, 0.920111, 0.929457, 0.936544, 0.943221, 0.949889, 0.955378,
           0.961109, 0.966358, 0.971365, 0.975462, 0.978577, 0.981425, 0.983549, 0.986031, 0.98845, 0.990538,
           0.992109, 0.993609, 0.994725, 0.995698, 0.99684, 0.997313, 0.998081, 0.998893, 0.999491, 0.999732,
           0.99992, 1.0)

_ND = NormalDist()
_U_EPS = 1e-5


# ── 스키마 ──────────────────────────────────────────────────────────────────────────────────────────────
def create_tables(c):
    """database.init_db가 부른다(본 DB). 가족 표 4개 — 구성원(사람 1명 = 1행, 배우자는 행 없음)·임신·사건·키."""
    c.execute("""CREATE TABLE IF NOT EXISTS family_members(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lineage_parent_id INTEGER, generation INTEGER DEFAULT 0, is_player INTEGER DEFAULT 0, twin_of INTEGER,
        sex TEXT, birth_year INTEGER, birth_week INTEGER, given_name TEXT, surname TEXT,
        nat1 TEXT, nat2 TEXT, rep_nat TEXT,
        football_z REAL, coach_z REAL, potential INTEGER,
        ai_player_id INTEGER, manager_id INTEGER, career_status TEXT, job_label TEXT,
        u15_team_id INTEGER, u15_year INTEGER,
        target_children INTEGER, marry_type TEXT, plan_marry_age INTEGER, married_year INTEGER,
        spouse_given TEXT, spouse_surname TEXT, spouse_nat TEXT, spouse_birth_year INTEGER, spouse_z REAL,
        stop_births INTEGER DEFAULT 0, last_attempt_year INTEGER, skip_judge_year INTEGER,
        births_closed INTEGER DEFAULT 0, last_tick_year INTEGER,
        born_preg_id INTEGER, born_order INTEGER,
        initial_talent_cap INTEGER, birth_penalty_total INTEGER DEFAULT 0, created_year INTEGER,
        UNIQUE(born_preg_id, born_order))""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_family_members_parent ON family_members(lineage_parent_id)")
    c.execute("""CREATE TABLE IF NOT EXISTS family_pregnancies(
        id INTEGER PRIMARY KEY AUTOINCREMENT, member_id INTEGER, conceived_year INTEGER, count INTEGER,
        due_year INTEGER, due_week INTEGER, delivered INTEGER DEFAULT 0, penalty_applied INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS family_events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, year INTEGER, week INTEGER, member_id INTEGER,
        kind TEXT, detail TEXT DEFAULT '')""")
    c.execute("CREATE TABLE IF NOT EXISTS family_meta(k TEXT PRIMARY KEY, v INTEGER)")
    # [5단계] 사용자 지정 이름(선수·감독으로 연결되기 전 가족 — 연결되면 기존 이름 표가 원본)
    cols = {r[1] for r in c.execute("PRAGMA table_info(family_members)").fetchall()}
    if "custom_name" not in cols:
        c.execute("ALTER TABLE family_members ADD COLUMN custom_name TEXT")
    # [2026-12-19] 사는 나라(따로 저장) — res_src: club(활동 중 소속팀 나라) / settled(은퇴·무소속 뒤 정착) /
    #   fixed(22세 진로 때 부모 나라로 고정) / moved(결혼하며 배우자 나라로 옮김). 비어 있으면 부모를 따라간다.
    for col in ("res_country TEXT", "res_src TEXT"):
        if col.split()[0] not in cols:
            c.execute(f"ALTER TABLE family_members ADD COLUMN {col}")


# ── 순수 계산 ───────────────────────────────────────────────────────────────────────────────────────────
def _table_z(v):
    """분위표 중간 순위의 z(1~99)."""
    lo = POT_CDF[v - 2] if v >= 2 else 0.0
    u = (lo + POT_CDF[v - 1]) / 2.0
    return _ND.inv_cdf(min(1 - _U_EPS, max(_U_EPS, u)))


# [2026-12-19 확정 — C안·D안] 재능 꼬리: 94 이하는 분위표 그대로(표본 충분), 95 이상은 94에서 끊김 없이 이어지는
# 직선으로 99를 설계 기준점 z 3.82(자녀 90+ 14.7%·95+ 6.85%)에 맞춘다 — 꼭대기 몇 명의 표본 숫자에 기대지 않는다.
# 100~105(플레이어 '신' 등급 전용 눈금)는 같은 기울기의 절반으로 계속 올린다(105 → z 4.41, 자녀 90+ 21.4%).
TAIL_FROM = 94
Z99_ANCHOR = 3.82
TAIL_ABOVE99_RATIO = 0.5
CAP_MAX = 105
_Z_TAIL_BASE = _table_z(TAIL_FROM)
TAIL_SLOPE = (Z99_ANCHOR - _Z_TAIL_BASE) / (99 - TAIL_FROM)


def talent_cap_to_z(cap):
    """플레이어 처음 talent_cap(28~105) → 재능 z. 94 이하 = AI 잠재력 분위표의 중간 순위,
    95~99 = 94에서 이어지는 직선(99 = 3.82), 100~105 = 그 기울기의 절반. 재능이 오를수록 z가 늘 커진다."""
    v = max(1, min(CAP_MAX, int(cap or 1)))
    if v <= TAIL_FROM:
        return _table_z(v)
    if v <= 99:
        return _Z_TAIL_BASE + TAIL_SLOPE * (v - TAIL_FROM)
    return Z99_ANCHOR + TAIL_SLOPE * TAIL_ABOVE99_RATIO * (v - 99)


def z_to_potential(z):
    """재능 z → 잠재력(1~99). 분위표에서 누적 확률이 처음 u 이상이 되는 값."""
    u = _ND.cdf(z)
    for i, c in enumerate(POT_CDF):
        if c >= u:
            return i + 1
    return 99


def child_football_z(z_parent, rng):
    """자녀 선수 재능 — 가문 쪽 부모 한 명(플레이어·아들 집안 = 아빠, 딸 집안 = 엄마)만 본다."""
    return FOOT_B * z_parent + FOOT_NOISE * rng.gauss(0.0, 1.0)


def child_coach_z(z_parent, rng):
    """자녀 지휘 재능 — 가문 쪽 부모의 축구 재능 z만 약하게 반영."""
    return COACH_B * z_parent + COACH_NOISE * rng.gauss(0.0, 1.0)


def preg_prob(age):
    if age is None or age > PREG_LAST_AGE:
        return 0.0
    for hi, p in PREG_PROB:
        if age <= hi:
            return p
    return 0.0


def draw_life_plan(rng):
    """태어날 때 한 번: (목표 자녀 수, 결혼 형태, 결혼 예정 나이). 결혼 형태 none/childless/family."""
    u = rng.random()
    acc, target = 0.0, len(TARGET_DIST) - 1
    for k, p in enumerate(TARGET_DIST):
        acc += p
        if u < acc:
            target = k
            break
    if target == 0:
        mtype = "none" if rng.random() < NEVER_MARRY_SHARE_OF_ZERO else "childless"
    else:
        rng.random()   # 분기와 무관하게 난수 개수 고정
        mtype = "family"
    u = rng.random()
    acc, band = 0.0, MARRY_AGE_BANDS[-1]
    for b in MARRY_AGE_BANDS:
        acc += b[2]
        if u < acc:
            band = b
            break
    age = rng.randint(band[0], band[1])
    return target, mtype, (None if mtype == "none" else age)


def make_rng(key, *parts):
    return random.Random(zlib.crc32("|".join(str(x) for x in (key,) + parts).encode("utf-8")))


# ── 이름 ────────────────────────────────────────────────────────────────────────────────────────────────
def _lang(nat):
    try:
        import pitch_names
        return pitch_names._lang_of(nat)
    except Exception:
        return ""


def _family_first(nat):
    try:
        import pitch_names
        return _lang(nat) in pitch_names._FAMILY_FIRST_LANGS
    except Exception:
        return False


def split_name(full, nat=""):
    """전체 이름 → (성씨, 이름). 한 덩어리(한국·중국식) = 첫 글자 성씨, 띄어쓰기 있으면 언어별 성·이름 순서."""
    s = (full or "").strip()
    if not s:
        return "", ""
    toks = s.split()
    if len(toks) == 1:
        return s[:1], s[1:]
    if _family_first(nat) or _lang(nat) == "한국어":   # [5단계] 한국어는 띄어 써도 앞이 성
        return toks[0], " ".join(toks[1:])
    return toks[-1], " ".join(toks[:-1])


def compose_name(surname, given, nat=""):
    """성씨 + 이름 → 표시 이름. 이름이 없으면(여자 이름 데이터 전) None."""
    if not given:
        return None
    if not surname:
        return given
    if " " not in given and _lang(nat) in ("한국어", "중국어", "광둥어"):
        return surname + given
    if _family_first(nat):
        return f"{surname} {given}"
    return f"{given} {surname}"


def pick_given_name(nat, sex, rng):
    """국적 이름 목록에서 이름(성 제외) 하나. 여자 이름은 6단계에서 넣는 family/names_female.py에서만 —
    없으면 None(다른 나라 이름으로 메우지 않음). 난수는 항상 1개 소비."""
    u = rng.random()
    pool = None
    if sex == "F":
        try:
            from family.names_female import FEMALE_NAME_DATA
            pool = FEMALE_NAME_DATA.get(nat)
        except Exception:
            pool = None
        if not pool:
            return None
        return pool[int(u * len(pool)) % len(pool)]
    try:
        from data.names import NAME_DATA
        pool = NAME_DATA.get(nat)
    except Exception:
        pool = None
    if not pool:
        return None
    return split_name(pool[int(u * len(pool)) % len(pool)], nat)[1] or None


def pick_surname(nat, rng):
    u = rng.random()
    try:
        from data.names import NAME_DATA
        pool = NAME_DATA.get(nat)
    except Exception:
        pool = None
    if not pool:
        return ""
    return split_name(pool[int(u * len(pool)) % len(pool)], nat)[0]


# ── DB 도우미 ──────────────────────────────────────────────────────────────────────────────────────────
def _conn(conn=None):
    if conn is not None:
        return conn
    from database import get_conn
    return get_conn()


def _row(conn, sql, args=()):
    r = conn.execute(sql, args).fetchone()
    return dict(r) if r is not None and hasattr(r, "keys") else r


def _rows(conn, sql, args=()):
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def family_key(conn):
    r = conn.execute("SELECT v FROM family_meta WHERE k='key'").fetchone()
    return int(r[0]) if r is not None else None


def _event(conn, year, week, member_id, kind, detail=""):
    conn.execute("INSERT INTO family_events(year, week, member_id, kind, detail) VALUES(?,?,?,?,?)",
                 (year, week, member_id, kind, detail))


def held_nats(conn, m):
    """구성원의 보유 국적 목록(중복 없이, 순서 유지). 플레이어는 my_player의 국적 1~4(귀화 포함)."""
    if m.get("is_player"):
        r = _row(conn, "SELECT nationality, nationality2, nationality3, nationality4 FROM my_player WHERE id=1")
        vals = list(r.values()) if isinstance(r, dict) else list(r or ())
    else:
        vals = [m.get("nat1"), m.get("nat2")]
    out = []
    for v in vals:
        if v and v not in out:
            out.append(v)
    return out


def _mil(name):
    """군팀 가상 국가 "군대" → 대한민국(사는 나라·국적 계산용)."""
    try:
        from military_service import manager_nationality_for
        return manager_nationality_for(name)
    except Exception:
        return name


def _team_country_raw(conn, tid):
    r = conn.execute("SELECT cn.name FROM teams t JOIN countries cn ON cn.id=t.country_id WHERE t.id=?",
                     (tid,)).fetchone() if tid else None
    return r[0] if r and r[0] else None


def _active_country_raw(conn, m):
    """지금 활동 중인 소속 나라(군팀이면 "군대" 그대로) — 플레이어 소속팀 / AI 선수 소속팀 / 감독·코치 소속팀·대표팀.
    활동 중이 아니면 None."""
    try:
        if m.get("is_player"):
            r = conn.execute("SELECT current_team_id FROM my_player WHERE id=1").fetchone()
            return _team_country_raw(conn, r[0] if r else None)
        if m.get("manager_id"):
            tid, nation = _manager_place(conn, m["manager_id"])
            if tid:
                return _team_country_raw(conn, tid)
            return nation
        if m.get("ai_player_id"):
            r = conn.execute("SELECT team_id FROM ai_players WHERE id=?", (m["ai_player_id"],)).fetchone()
            return _team_country_raw(conn, r[0] if r else None)
    except Exception:
        return None
    return None


def _manager_place(conn, mid):
    """감독·코치 행 → (소속팀 id, 대표팀 나라) — 현직이 아니면 (None, None). _manager_info와 같은 표를 보되 표시 문자열 없이."""
    r = conn.execute("SELECT status, retired FROM managers WHERE id=?", (mid,)).fetchone()
    if not r or r[1]:
        return None, None
    st = r[0] or ""
    if st == "club":
        x = conn.execute("SELECT team_id FROM team_managers WHERE manager_id=? AND end_year IS NULL "
                         "ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        return (x[0] if x else None), None
    if st == "nation":
        x = conn.execute("SELECT country_id FROM national_team_managers WHERE manager_id=? AND end_year IS NULL "
                         "ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        return None, (_country_name(conn, x[0]) or None) if x else None
    if st == "youth":
        x = conn.execute("SELECT team_id FROM youth_coach_links WHERE manager_id=? AND end_year IS NULL "
                         "ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        return (x[0] if x else None), None
    if st == "assistant":
        x = conn.execute("SELECT job_kind, team_id, country_id FROM team_assistants WHERE manager_id=? "
                         "AND end_year IS NULL ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        if x:
            return ((None, _country_name(conn, x[2]) or None) if (x[0] or "club") == "nation" else (x[1], None))
    return None, None


def family_player_ids(conn):
    """[2026-12-19] 가족 표에 연결된 AI 선수 id 집합(모든 세대) — 국가 등급별 90+ 정원에서 빼는 데 쓴다."""
    try:
        return {r[0] for r in conn.execute("SELECT ai_player_id FROM family_members WHERE ai_player_id IS NOT NULL")}
    except Exception:
        return set()


def in_military(conn, m):
    """군팀 소속(복무 중)인가."""
    try:
        from military_service import is_military_country
        return is_military_country(_active_country_raw(conn, m))
    except Exception:
        return False


def residence(conn, m):
    """[2026-12-19 재설계] 사는 나라: 활동 중이면 소속 나라(군팀 → 대한민국) → 저장된 사는 나라(정착·고정·이사) →
    (플레이어) 거주국 → 22세 전·진로 전이면 가문 쪽 부모의 사는 나라 → 대표 국적 → 첫 보유 국적."""
    act = _active_country_raw(conn, m)
    if act:
        return _mil(act)
    if m.get("res_country"):
        return m["res_country"]
    try:
        if m.get("is_player"):
            r = _row(conn, "SELECT residency_country FROM my_player WHERE id=1")
            if r and r.get("residency_country"):
                return _mil(r["residency_country"])
        elif m.get("lineage_parent_id"):
            par = _row(conn, "SELECT * FROM family_members WHERE id=?", (m["lineage_parent_id"],))
            if par:
                return residence(conn, par)
    except Exception:
        pass
    hn = held_nats(conn, m)
    return m.get("rep_nat") or (hn[0] if hn else "")


def own_nat(conn, m):
    """내 국적 하나 — 고른 대표 국적 → (보유 국적이면) 사는 나라 → 첫 보유 국적."""
    hn = held_nats(conn, m)
    if m.get("rep_nat") in hn:
        return m["rep_nat"]
    res = residence(conn, m)
    if res in hn:
        return res
    return hn[0] if hn else (m.get("rep_nat") or "")


ADULT_FIXED_STATUSES = ("civilian", "staff", "coach_wait", "coach_missed")


def refresh_residence(conn, year, key):
    """[2026-12-19] 1년에 한 번(1주차, 결혼 판정 전) 사는 나라 저장값 맞추기 — 가족 전용 난수만.
    · 활동 중 → 소속 나라로 저장(club)
    · 활동하다 소속이 없어짐(은퇴·무소속) → 정착 판정 한 번: 배우자가 그 나라 사람이면 80%, 아니면 40% 남고,
      아니면 대표 국적 나라로(그 나라가 지금 나라와 같으면 그대로)
    · 22세 이상 일반인·관계자·지도자 지망인데 저장값이 없으면(기존 세이브) 지금 부모 나라로 고정
    · 기존 세이브의 은퇴 선수·지도자로 저장값이 없으면 대표 국적 나라"""
    r = conn.execute("SELECT v FROM family_meta WHERE k='res_year'").fetchone()
    if r and int(r[0]) >= year:
        return
    rows = _rows(conn, """SELECT * FROM family_members WHERE is_player=0
                          AND (ai_player_id IS NOT NULL OR manager_id IS NOT NULL
                               OR (res_src IS NULL AND ? - birth_year >= ?)) ORDER BY id""", (year, CAREER_AGE))
    for m in rows:
        act = _active_country_raw(conn, m)
        if act:
            c = _mil(act)
            if m.get("res_country") != c or m.get("res_src") != "club":
                conn.execute("UPDATE family_members SET res_country=?, res_src='club' WHERE id=?", (c, m["id"]))
            continue
        hn = held_nats(conn, m)
        home = m.get("rep_nat") if m.get("rep_nat") in hn else (hn[0] if hn else (m.get("rep_nat") or ""))
        if m.get("res_src") == "club":
            last = m.get("res_country") or home
            u = make_rng(key, "settle", m["id"], year).random()
            p = SETTLE_STAY_SPOUSE_P if (m.get("spouse_nat") and m.get("spouse_nat") == last) else SETTLE_STAY_P
            new = last if (u < p or not home) else home
            conn.execute("UPDATE family_members SET res_country=?, res_src='settled' WHERE id=?", (new, m["id"]))
            _event(conn, year, JUDGE_WEEK, m["id"], "settle", f"{last}->{new}")
        elif m.get("res_src") is None:
            if m.get("ai_player_id") or m.get("manager_id"):
                conn.execute("UPDATE family_members SET res_country=?, res_src='settled' WHERE id=?", (home, m["id"]))
            elif (m.get("career_status") or "") in ADULT_FIXED_STATUSES:
                fix_residence(conn, m)
    conn.execute("INSERT OR REPLACE INTO family_meta(k, v) VALUES('res_year', ?)", (year,))


def fix_residence(conn, m):
    """22세 진로가 정해질 때 — 지금 부모의 사는 나라를 내 사는 나라로 고정(이미 저장값이 있으면 그대로)."""
    if m.get("res_src"):
        return
    par = _row(conn, "SELECT * FROM family_members WHERE id=?", (m["lineage_parent_id"],)) \
        if m.get("lineage_parent_id") else None
    c = residence(conn, par) if par else residence(conn, m)
    conn.execute("UPDATE family_members SET res_country=?, res_src='fixed' WHERE id=?", (c, m["id"]))


def marriage_move(conn, m, year, key):
    """[2026-12-19] 활동 중이 아닌 후손(일반인·관계자 등)이 결혼할 때 배우자가 다른 나라 사람이면 30% 배우자 나라로 옮긴다."""
    m = _row(conn, "SELECT * FROM family_members WHERE id=?", (m["id"],))
    u = make_rng(key, "move", m["id"]).random()
    if m.get("is_player") or m.get("ai_player_id") or m.get("manager_id"):
        return
    sp = m.get("spouse_nat")
    try:
        from military_service import is_military_country
        if is_military_country(sp):
            return
    except Exception:
        pass
    if sp and sp != residence(conn, m) and u < MARRY_MOVE_P:
        conn.execute("UPDATE family_members SET res_country=?, res_src='moved' WHERE id=?", (sp, m["id"]))
        _event(conn, year, JUDGE_WEEK, m["id"], "move", sp)


def _continent_of(conn, nat):
    try:
        r = conn.execute("SELECT continent FROM countries WHERE name=?", (nat,)).fetchone()
        return r[0] if r else None
    except Exception:
        return None


def spouse_nationality(conn, m, u, pick_u):
    """[2026-12-19 변경] u: 분기 난수, pick_u: 같은 대륙 다른 나라 고르기 난수(항상 둘 다 받는다).
    해외 거주(사는 나라가 내 국적 아님): 사는 나라 60 · 내 국적 35 · 사는 나라와 같은 대륙 다른 나라 5.
    국적 나라 거주: 그 나라 95 · 같은 대륙 다른 나라 5."""
    hn = held_nats(conn, m)
    res = residence(conn, m)
    own = own_nat(conn, m)
    if res and res not in hn:
        if u < SPOUSE_NAT_ABROAD_RES:
            return res
        if u < SPOUSE_NAT_ABROAD_RES + SPOUSE_NAT_ABROAD_OWN:
            return own or res
        base = res
    else:
        base = res if (res and res in hn) else own
        if u < SPOUSE_NAT_HOME:
            return base
    cont = _continent_of(conn, base)
    if cont:
        try:
            from constants import MILITARY_COUNTRY as _MC
        except Exception:
            _MC = "군대"
        try:
            pool = [r[0] for r in conn.execute(
                "SELECT name FROM countries WHERE continent=? ORDER BY id", (cont,)).fetchall()
                if r[0] not in hn and r[0] != base and r[0] != _MC]
        except Exception:
            pool = []
        if pool:
            return pool[int(pick_u * len(pool)) % len(pool)]
    return base


def draw_spouse_birth_year(rng, member_by, member_sex, year):
    """배우자 출생 연도 — 나이 차이 띠(SPOUSE_GAP_BANDS)에서 차이를, SPOUSE_MAN_OLDER_P로 누가 많은지를 뽑는다.
    결혼하는 해에 배우자가 20세 미만이면 다시 뽑고(최대 8번), 그래도 안 되면 20세로 맞춘다."""
    sp_by = None
    for _ in range(8):
        u, uw = rng.random(), rng.random()
        acc, lo, hi = 0.0, 0, 3
        for p, a, b in SPOUSE_GAP_BANDS:
            acc += p
            lo, hi = a, b
            if u < acc:
                break
        gap = lo + int(uw * (hi - lo + 1)) % (hi - lo + 1)
        man_older = rng.random() < SPOUSE_MAN_OLDER_P
        # 구성원이 남자면 배우자는 여자: 남자가 많으면 배우자가 늦게 태어남(+gap)
        if member_sex == "M":
            sp_by = member_by + (gap if man_older else -gap)
        else:
            sp_by = member_by + (-gap if man_older else gap)
        if year - sp_by >= SPOUSE_MIN_AGE:
            return sp_by
    return min(sp_by, year - SPOUSE_MIN_AGE)


def make_spouse(conn, m, year, key, week=JUDGE_WEEK, nat=None, birth_year=None, given=None, surname=None):
    """결혼할 때 한 번 — 배우자 항목(국적·출생 연도·숨은 축구 재능, 이름·성씨는 플레이어가 직접 넣은 경우만).
    가족 행은 만들지 않는다. nat·birth_year·given·surname을 넘기면 그 값을 쓰고 나머지는 규칙대로.
    [5단계] 이름은 자동으로 짓지 않는다. 난수는 넘긴 값과 무관하게 같은 개수를 뽑는다."""
    rng = make_rng(key, "spouse", m["id"])
    u_nat, u_pick = rng.random(), rng.random()
    nat = nat or spouse_nationality(conn, m, u_nat, u_pick)
    sp_by = draw_spouse_birth_year(rng, int(m["birth_year"]), m["sex"], year)
    if birth_year is not None:
        sp_by = int(birth_year)
    # [2026-12-19] 재능은 가문 쪽 부모만 보므로 배우자 숨은 재능은 만들지 않는다(spouse_z = NULL)
    conn.execute("""UPDATE family_members SET married_year=?, spouse_given=?, spouse_surname=?, spouse_nat=?,
                    spouse_birth_year=?, spouse_z=NULL WHERE id=?""",
                 (year, given, surname, nat, sp_by, m["id"]))
    _event(conn, year, week, m["id"], "marriage", nat)


def pregnant_birth_year(m):
    """임신하는 사람의 출생 연도 — 남자 구성원(플레이어·아들)은 배우자, 딸은 본인."""
    return m.get("spouse_birth_year") if m["sex"] == "M" else m["birth_year"]


def _counts(conn, mid):
    born = conn.execute("SELECT COUNT(*) FROM family_members WHERE lineage_parent_id=?", (mid,)).fetchone()[0]
    pend = conn.execute("SELECT COALESCE(SUM(count),0) FROM family_pregnancies WHERE member_id=? AND delivered=0",
                        (mid,)).fetchone()[0]
    return int(born), int(pend)


def remaining_slots(conn, m):
    """남은 자리 = 목표(플레이어는 4) − 태어난 수 − 임신 중인 수."""
    born, pend = _counts(conn, m["id"])
    cap = MAX_CHILDREN if m.get("is_player") else int(m.get("target_children") or 0)
    return max(0, cap - born - pend)


def judge_pregnancy(conn, m, year, key):
    """임신 판정 한 번(1주차). 성공하면 임신 행을 만들고 (아이 수) 반환, 실패면 0.
    쌍둥이는 성공했을 때만 의미가 있지만 난수는 항상 뽑아 흐름을 고정한다."""
    rng = make_rng(key, "preg", m["id"], year)
    u_preg, u_twin = rng.random(), rng.random()
    pby = pregnant_birth_year(m)
    age = (year - pby) if pby is not None else None
    if u_preg >= preg_prob(age):
        return 0
    rem = remaining_slots(conn, m)
    if rem <= 0:
        return 0
    n = 2 if (u_twin < TWIN_P and rem >= 2) else 1
    conn.execute("""INSERT INTO family_pregnancies(member_id, conceived_year, count, due_year, due_week, delivered)
                    VALUES(?,?,?,?,?,0)""", (m["id"], year, n, year, BIRTH_WEEK))
    _event(conn, year, JUDGE_WEEK, m["id"], "pregnancy", str(n))
    return n


def _child_nats(conn, m, rng):
    """보유 국적: 가문 쪽 부모 보유 국적에서 1개 + 배우자 국적 1개(같으면 1개). 대표 국적은 나중에 정함."""
    hn = held_nats(conn, m)
    u = rng.random()
    a = hn[int(u * len(hn)) % len(hn)] if hn else (m.get("spouse_nat") or "")
    b = m.get("spouse_nat") or ""
    return a, (b if b and b != a else None)


def deliver(conn, preg, year, week, key):
    """출산 — 아이마다 성별·재능·국적·이름·인생 계획을 정해 가족 행을 만든다. 한 번만(고유키 + delivered)."""
    m = _row(conn, "SELECT * FROM family_members WHERE id=?", (preg["member_id"],))
    if m is None:
        conn.execute("UPDATE family_pregnancies SET delivered=1 WHERE id=?", (preg["id"],))
        return []
    z_member = m.get("football_z") or 0.0
    surname = m.get("surname") if m["sex"] == "M" else (m.get("spouse_surname") or "")
    made = []
    for order in range(1, int(preg["count"]) + 1):
        rng = make_rng(key, "birth", preg["id"], order)
        sex = "M" if rng.random() < SON_P else "F"
        fz = child_football_z(z_member, rng)
        cz = child_coach_z(z_member, rng)
        n1, n2 = _child_nats(conn, m, rng)
        rng.random()          # [5단계] 이름은 자동으로 짓지 않는다(코드 표시) — 예전 이름 추첨 자리, 난수 개수 유지
        given = None
        target, mtype, mage = draw_life_plan(rng)
        cur = conn.execute("""INSERT OR IGNORE INTO family_members(
                lineage_parent_id, generation, is_player, sex, birth_year, birth_week, given_name, surname,
                nat1, nat2, football_z, coach_z, career_status, target_children, marry_type, plan_marry_age,
                born_preg_id, born_order, created_year)
            VALUES(?,?,0,?,?,?,?,?,?,?,?,?,'child',?,?,?,?,?,?)""",
            (m["id"], int(m.get("generation") or 0) + 1, sex, year, BIRTH_WEEK, given, surname,
             n1, n2, fz, cz, target, mtype, mage, preg["id"], order, year))
        if cur.rowcount:
            cid = conn.execute("SELECT id FROM family_members WHERE born_preg_id=? AND born_order=?",
                               (preg["id"], order)).fetchone()[0]
            made.append(cid)
            _event(conn, year, week, cid, "birth", f"{sex}|parent={m['id']}")
    if len(made) == 2:
        conn.execute("UPDATE family_members SET twin_of=? WHERE id=?", (made[1], made[0]))
        conn.execute("UPDATE family_members SET twin_of=? WHERE id=?", (made[0], made[1]))
    # [2단계] 플레이어 출산 페널티 — 출산 처리와 같은 트랜잭션, 임신마다 한 번(penalty_applied)
    if m.get("is_player") and not preg.get("penalty_applied"):
        apply_birth_penalty(conn, int(preg["count"]), year, week)
        conn.execute("UPDATE family_pregnancies SET penalty_applied=1 WHERE id=?", (preg["id"],))
        conn.execute("UPDATE family_members SET birth_penalty_total=COALESCE(birth_penalty_total,0)+? WHERE id=?",
                     (int(preg["count"]), m["id"]))
    conn.execute("UPDATE family_pregnancies SET delivered=1 WHERE id=?", (preg["id"],))
    conn.execute("UPDATE family_members SET skip_judge_year=? WHERE id=?", (int(preg["conceived_year"]) + 1, m["id"]))
    return made


# ── 연간 처리(후손) ─────────────────────────────────────────────────────────────────────────────────────
def year_tick_member(conn, m, year, key):
    """후손 한 명의 그해 1주차 처리: 결혼 → 임신 판정. 플레이어는 여기서 처리하지 않는다(2단계 버튼)."""
    age = year - int(m["birth_year"])
    mtype = m.get("marry_type") or "none"
    if mtype in ("childless", "family") and m.get("married_year") is None \
            and m.get("plan_marry_age") is not None and age >= int(m["plan_marry_age"]) \
            and not in_military(conn, m):                 # [2026-12-19] 군 복무 중에는 결혼을 미룬다(제대 뒤 첫 1주차)
        make_spouse(conn, m, year, key)
        marriage_move(conn, m, year, key)
        m = _row(conn, "SELECT * FROM family_members WHERE id=?", (m["id"],))
    if (mtype == "family" and m.get("married_year") is not None and int(m["married_year"]) < year
            and not m.get("births_closed") and m.get("skip_judge_year") != year):
        pend = conn.execute("SELECT COUNT(*) FROM family_pregnancies WHERE member_id=? AND delivered=0",
                            (m["id"],)).fetchone()[0]
        if not pend:
            pby = pregnant_birth_year(m)
            if remaining_slots(conn, m) <= 0:
                conn.execute("UPDATE family_members SET births_closed=1 WHERE id=?", (m["id"],))
                _event(conn, year, JUDGE_WEEK, m["id"], "births_end", "target")
            elif pby is not None and year - pby > PREG_LAST_AGE:
                conn.execute("UPDATE family_members SET births_closed=1 WHERE id=?", (m["id"],))
                _event(conn, year, JUDGE_WEEK, m["id"], "births_end", "age")
            else:
                judge_pregnancy(conn, m, year, key)
    conn.execute("UPDATE family_members SET last_tick_year=? WHERE id=?", (year, m["id"]))


def deliver_due(conn, year, week, key):
    due = _rows(conn, """SELECT * FROM family_pregnancies WHERE delivered=0
                         AND (due_year < ? OR (due_year = ? AND due_week <= ?)) ORDER BY id""", (year, year, week))
    out = []
    for p in due:   # 늦게 처리돼도 아이의 출생 연도·주는 예정값(명목 41주차) 그대로
        out += deliver(conn, p, int(p["due_year"]), int(p["due_week"]), key)
    return out


def on_week(year, week, conn=None):
    """_advance_week가 새 주에 들어설 때마다 부른다. 할 일이 없으면 바로 끝난다(행 0~수십 개)."""
    conn = _conn(conn)
    try:
        has = conn.execute("SELECT 1 FROM family_members LIMIT 1").fetchone()
    except Exception:
        return
    if not has:
        return
    key = family_key(conn)
    if key is None:
        return
    deliver_due(conn, year, week, key)
    if week >= JUDGE_WEEK:
        # [5단계] 선수·감독 연결과 경력 상태 맞추기, 22세가 되는 딸·선수 미진입 아들 진로 판정(한 번)
        try:
            sync_links(conn)
        except Exception:
            pass
        if week == JUDGE_WEEK:
            refresh_residence(conn, year, key)            # [2026-12-19] 사는 나라 저장값(정착·고정) — 결혼 판정 전
        from constants import MANAGER_ROOKIE_AGE_MAX as _RK_MAX
        for r in conn.execute("SELECT id FROM family_members WHERE career_status='coach_wait' AND manager_id IS NULL "
                              "AND ? - birth_year > ?", (year, _RK_MAX)).fetchall():
            conn.execute("UPDATE family_members SET career_status='coach_missed', job_label=? WHERE id=?",
                         (COACH_MISSED_LABEL, r[0]))
            _event(conn, year, JUDGE_WEEK, r[0], "coach_missed", "")
        for m in _rows(conn, """SELECT * FROM family_members WHERE is_player=0 AND ai_player_id IS NULL
                                AND manager_id IS NULL AND COALESCE(career_status,'child') IN ('child','not_entered')
                                AND ? - birth_year >= ? ORDER BY id""", (year, CAREER_AGE)):
            judge_career(conn, m, year, key)
        # [3단계] 13세가 되는 아들 — U-15 표기 판정(한 번)
        for m in _rows(conn, """SELECT * FROM family_members WHERE is_player=0 AND sex='M' AND u15_year IS NULL
                                AND ? - birth_year = ? ORDER BY id""", (year, U15_AGE)):
            judge_u15(conn, m, year, key)
        # 할 일이 남은 후손만(결혼 전이거나, 자녀를 둘 부부인데 출산이 안 끝난 경우) — 나머지는 다시 볼 필요가 없다.
        for m in _rows(conn, """SELECT * FROM family_members WHERE is_player=0
                                AND COALESCE(last_tick_year, 0) < ?
                                AND marry_type IN ('childless', 'family')
                                AND (married_year IS NULL OR (marry_type='family' AND COALESCE(births_closed,0)=0))
                                ORDER BY id""", (year,)):
            year_tick_member(conn, m, year, key)
    conn.commit()


# ── 3단계: 13세 U-15 표기 · 16세 선수 진입(유스 신인 1:1 대체) ─────────────────────────────────────────────
U15_AGE = 13
ENTRY_AGE = 16
ENTRY_LAST_AGE = 17           # 진입 판정은 통과했는데 그해 자리가 없으면 다음 해(17세)까지 한 번 더 찾는다
U15_PROB = ((70, 0.45), (55, 0.25), (45, 0.10), (0, 0.02))      # 초기값 — 잠재력 하한별
ENTRY_PROB = ((70, 0.85), (55, 0.50), (45, 0.20), (0, 0.05))    # 초기값
# [2026-12-19 변경] 유스 입단은 세계의 모든 유스팀이 후보 — 잠재력 적합도(그 구단 유스 재능 범위 안인 팀만, 없으면
# 가장 가까운 팀) × 나라 가중. 나라 가중은 겹치면 가장 큰 것 하나만: 부모 소속 구단 나라(또는 직접 고른 대표 국적) 5 /
# 아빠·엄마 국적 나라 4 / 사는 나라 2 / 그 밖 1. (예전: 보유 국적 나라만 + 부모 구단 유스 ×5)
CW_PARENT_CLUB = 5.0
CW_PARENT_NAT = 4.0
CW_RESIDENCE = 2.0
FIT_MIN = 0.05                # club_fit이 이 값 이상 = 그 구단 유스 재능 범위(±3) 안
# [2026-12-19 확정] 나라 먼저 → 그 나라 안에서 구단. 국내권 = 위 가중치가 붙는 나라(부모 소속 구단 나라·아빠 엄마 국적·
# 사는 나라·대표 국적). 해외를 고를 확률(잠재력 하한별) — 입단 판정·자리 조건은 그대로, 나라 고르기에만 쓴다.
ABROAD_P = ((80, 0.45), (65, 0.25), (0, 0.10))
ABROAD_WORLD_POT = 75         # 이 잠재력 미만은 해외도 국내권과 같은 대륙만
# [2026-12-19 신설] 유스에 못 간 아들(18~21세) — 해마다 성인 하부 리그 진입 판정, 은퇴 대체 신인 1명과 1:1로 바꾼다.
SENIOR_AGE_MIN = 18
SENIOR_AGE_MAX = 21
SENIOR_PROB = ((55, 0.25), (45, 0.12), (0, 0.03))   # 초기값 — 잠재력 하한별 연간 확률
SENIOR_MAX_TIER = 7


def prob_by_pot(table, pot):
    for lo, p in table:
        if pot >= lo:
            return p
    return 0.0


def child_potential(m):
    return z_to_potential(m.get("football_z") or 0.0)


def candidate_countries(conn, m):
    """유스로 갈 나라 순서: 사는 나라가 보유 국적에 있으면 그 나라 먼저, 그다음 나머지 보유 국적."""
    hn = held_nats(conn, m)
    res = residence(conn, m)
    first = m.get("rep_nat") if m.get("rep_nat") in hn else (res if res in hn else None)   # [2026-12-19] 고른 대표 국적 먼저
    out = ([first] if first else []) + [x for x in hn if x != first]
    return out, res


def _active_youth(cur):
    """{유스팀 id: (모구단 id, 나라, 대륙, 유스 부수)} — 유예·폐쇄 중인 팀 제외."""
    try:
        import virtual_youth as _VY
        closed = set(_VY._sa_state(cur))
    except Exception:
        closed = set()
    out = {}
    try:
        for vt, par, cname, cont, vtier in cur.execute(
                "SELECT t.id, t.parent_team_id, cn.name, cn.continent, t.current_tier FROM teams t "
                "JOIN countries cn ON cn.id = t.country_id WHERE t.classification_status='VIRTUAL_YOUTH' ORDER BY t.id"):
            if vt not in closed:
                out[int(vt)] = (par, cname, cont, vtier)
    except Exception:
        return {}
    return out


def club_fit(cur, vt, info, pot):
    """잠재력 pot이 그 구단 유스 재능 범위(일반·우수·특급, virtual_youth._v3_club — 난수 없음)에 얼마나 맞나.
    범위 안(±3)이면 그 단계 비율을 더하고, 어디에도 안 맞으면 가장 가까운 범위까지 거리로 작은 값."""
    import virtual_youth as _VY
    try:
        club = _VY._v3_club(cur, vt, info[3], info[1], info[2])
    except Exception:
        return 1.0
    split = tuple(getattr(__import__("constants"), "VY_V3_POT_SPLIT", (0.75, 0.20, 0.05)))
    w, dist = 0.0, 99
    for k, (lo, hi) in enumerate(club["bands"]):
        if lo - 3 <= pot <= hi + 3:
            w += split[k] if k < len(split) else 0.05
        dist = min(dist, max(0, lo - pot, pot - hi))
    return w if w > 0 else 0.01 / (1 + dist)


def country_weights(conn, m):
    """유스 입단 나라 가중 {나라: 가중} — 겹치면 가장 큰 것 하나만(목록에 없는 나라는 1)."""
    par = _row(conn, "SELECT * FROM family_members WHERE id=?", (m.get("lineage_parent_id"),)) \
        if m.get("lineage_parent_id") else None
    w = {}

    def put(c, v):
        if c and v > w.get(c, 1.0):
            w[c] = v
    put(residence(conn, m), CW_RESIDENCE)
    if par:
        for c in held_nats(conn, par) + [par.get("spouse_nat")]:
            put(c, CW_PARENT_NAT)
        pc = _active_country_raw(conn, par)
        put(_mil(pc) if pc else None, CW_PARENT_CLUB)
    if m.get("rep_nat") in held_nats(conn, m):        # 직접 고른(또는 이미 정해진) 대표 국적
        put(m["rep_nat"], CW_PARENT_CLUB)
    return w


def pick_youth_team(cur, m, pot, cands, youth, u, prefer=None, cw=None):
    """[2026-12-19 확정] 후보 유스팀 중 하나 — prefer(U-15 구단)가 후보면 그 팀. 아니면 두 단계:
    ① 나라: 잠재력이 맞는(club_fit ≥ FIT_MIN) 팀이 있는 나라만. 국내권(cw에 있는 나라, 가중 = cw)과 해외(가중 = 그 나라
       맞는 팀들의 적합도 합, 잠재력 75 미만은 국내권과 같은 대륙만) 중 해외를 ABROAD_P 확률로 고른다. 한쪽에 후보가
       없으면 다른 쪽(국내권이 없으면 해외 — 같은 대륙에도 없으면 세계 전체). 어디에도 맞는 팀이 없으면 가장 가까운 팀 전체.
    ② 구단: 그 나라의 맞는 팀 중 적합도 비율.
    u 하나에서 전용 난수 3개(해외 여부·나라·구단)를 만든다."""
    if prefer and prefer in cands:
        return prefer
    if not cands:
        return None
    import random as _r
    rr = _r.Random(int(u * (1 << 53)))
    u_ab, u_cn, u_cl = rr.random(), rr.random(), rr.random()
    cw = cw or {}

    def wpick(items, x):
        tot = sum(w for _k, w in items)
        x *= tot
        for k, w in items:
            x -= w
            if x < 0:
                return k
        return items[-1][0]

    fits = {vt: club_fit(cur, vt, youth[vt], pot) for vt in sorted(cands)}
    by_c = {}
    for vt, f in fits.items():
        if f >= FIT_MIN:
            by_c.setdefault(youth[vt][1], []).append((vt, f))
    if not by_c:                                          # 어디에도 맞는 팀이 없음 → 가장 가까운 팀
        return wpick(sorted(fits.items()), u_cl)
    _cx = cur.connection if hasattr(cur, "connection") else cur
    conts = {x for x in (_continent_of(_cx, c) for c in cw) if x}
    home = [(c, cw[c]) for c in sorted(by_c) if c in cw]
    abroad_all = [(c, sum(f for _v, f in by_c[c])) for c in sorted(by_c) if c not in cw]
    if pot < ABROAD_WORLD_POT:
        abroad = [(c, w) for c, w in abroad_all
                  if youth[by_c[c][0][0]][2] in conts]
    else:
        abroad = abroad_all
    if home and abroad:
        pool = abroad if u_ab < prob_by_pot(ABROAD_P, pot) else home
    elif home:
        pool = home
    else:
        pool = abroad or abroad_all
    country = wpick(pool, u_cn)
    return wpick(by_c[country], u_cl)


def judge_u15(conn, m, year, key):
    """13세가 되는 해 1주차 — U-15 소속 표기만(AI 선수 행을 만들지 않음). 아들만."""
    rng = make_rng(key, "u15", m["id"])
    u_in, u_pick = rng.random(), rng.random()
    pot = child_potential(m)
    conn.execute("UPDATE family_members SET potential=? WHERE id=?", (pot, m["id"]))
    if u_in >= prob_by_pot(U15_PROB, pot):
        conn.execute("UPDATE family_members SET u15_year=-1 WHERE id=?", (m["id"],))
        return None
    cur = conn.cursor() if hasattr(conn, "cursor") else conn
    youth = _active_youth(cur)
    vt = pick_youth_team(cur, m, pot, set(youth), youth, u_pick, cw=country_weights(conn, m))   # [2026-12-19] 세계 전체
    if vt is None:
        conn.execute("UPDATE family_members SET u15_year=-1 WHERE id=?", (m["id"],))
        return None
    conn.execute("UPDATE family_members SET u15_team_id=?, u15_year=? WHERE id=?", (vt, year, m["id"]))
    _event(conn, year, JUDGE_WEEK, m["id"], "u15", str(vt))
    return vt


def youth_entry(cur, year, first_new_id):
    """[virtual_youth.sa_intake 끝에서 호출] 이번 오프시즌(year = 끝난 시즌)에 새로 만든 15세 유스 신인 중 하나를
    그 자리에서 가문 아들로 바꾼다 — 행을 새로 만들지도 지우지도 않으므로 세계 인원 불변. 아들이 없거나 판정에서
    떨어지면 아무것도 바꾸지 않는다. 전용 난수만 쓴다(게임 난수 무소비). 반환: 바꾼 인원."""
    conn = cur.connection if hasattr(cur, "connection") else cur
    try:
        if not conn.execute("SELECT 1 FROM family_members WHERE is_player=0 LIMIT 1").fetchone():
            return 0
    except Exception:
        return 0
    key = family_key(conn)
    season = year + 1                                     # 새 시즌(나이는 이미 새 시즌 나이)
    sons = _rows(conn, """SELECT * FROM family_members WHERE is_player=0 AND sex='M' AND ai_player_id IS NULL
                          AND COALESCE(career_status,'child') IN ('child','entry_wait')
                          AND ? - birth_year BETWEEN ? AND ? ORDER BY birth_year, id""",
                 (season, ENTRY_AGE, ENTRY_LAST_AGE))
    if not sons:
        return 0
    new_rows = _rows(conn, """SELECT id, team_id, ovr, age, potential_ovr FROM ai_players
                              WHERE id >= ? AND creation_source='virtual_youth' ORDER BY id""", (first_new_id,))
    youth = _active_youth(cur)
    free = {}
    for r in new_rows:
        if r["team_id"] in youth:
            free.setdefault(r["team_id"], []).append(r)
    done = 0
    for m in sons:
        age = season - int(m["birth_year"])
        rng = make_rng(key, "entry", m["id"])
        u_in, u_pick = rng.random(), rng.random()
        pot = child_potential(m)
        if m.get("career_status") != "entry_wait":
            if u_in >= prob_by_pot(ENTRY_PROB, pot):
                conn.execute("UPDATE family_members SET career_status='not_entered', potential=? WHERE id=?",
                             (pot, m["id"]))
                _event(conn, season, 0, m["id"], "entry_fail", str(pot))
                continue
        # [2026-12-19] 세계의 모든 유스팀(이번 신인 자리가 남은 팀) — 적합도 × 나라 가중
        cands = {v for v in free if free[v]}
        vt = pick_youth_team(cur, m, pot, cands, youth, u_pick, prefer=m.get("u15_team_id"),
                             cw=country_weights(conn, m))
        nat = None
        if vt:
            hn = held_nats(conn, m)
            cn = youth[vt][1]
            nat = cn if cn in hn else own_nat(conn, m)
        if vt is None:
            st = "entry_wait" if age < ENTRY_LAST_AGE else "not_entered"
            conn.execute("UPDATE family_members SET career_status=?, potential=? WHERE id=?", (st, pot, m["id"]))
            _event(conn, season, 0, m["id"], "entry_no_slot", st)
            continue
        row = free[vt].pop(0)
        new_pot = max(int(row["ovr"] or 0) + 1, pot)
        conn.execute("""UPDATE ai_players SET age=?, potential_ovr=?, nationality=?, true_nationality=?
                        WHERE id=?""", (age, min(99, new_pot), nat, nat, row["id"]))
        # [2026-12-19] 이름 = 사용자가 지은 이름, 없으면 가족 코드(FAMILY01) — AI 코드로 바뀌지 않게
        conn.execute("INSERT OR REPLACE INTO ai_player_custom_names(player_id, custom_name) VALUES(?,?)",
                     (row["id"], default_name(conn, m)))
        conn.execute("""UPDATE family_members SET ai_player_id=?, career_status='youth', rep_nat=?, potential=?
                        WHERE id=?""", (row["id"], nat, pot, m["id"]))
        _event(conn, season, 0, m["id"], "youth_entry",
               f"vt={vt}|pid={row['id']}|replaced_age={row['age']}|replaced_pot={row['potential_ovr']}|pot={new_pot}")
        done += 1
    return done


def senior_entry(cur, year):
    """[2026-12-19 신설 — ai_lifecycle.run_ai_offseason, 유스 개편 pre_market 뒤에서 호출] 유스에 못 간 18~21세 아들이
    성인 하부 리그로 — 이번 오프시즌 은퇴 대체 신인(retire_repl, created_year=year) 한 명을 그 자리에서 가문 아들로 바꾼다
    (행을 새로 만들거나 지우지 않으므로 세계 인원 불변). 나라: 사는 나라 → 보유 국적 나라(내 국적 먼저). 부수: 그 나라
    맨 아래(최대 7부)부터 위로, 잠재력이 그 부수 신인 잠재력 중앙값 이상이면 한 칸씩 올라간다. 외국인 자리면 원래 외국인
    신인만 바꾼다(쿼터 불변). 군팀·가상 유스·내 소속팀 제외. 전용 난수만. 반환: 바꾼 인원."""
    conn = cur.connection if hasattr(cur, "connection") else cur
    try:
        if not conn.execute("SELECT 1 FROM family_members WHERE is_player=0 LIMIT 1").fetchone():
            return 0
    except Exception:
        return 0
    key = family_key(conn)
    season = year + 1
    sons = _rows(conn, """SELECT * FROM family_members WHERE is_player=0 AND sex='M' AND ai_player_id IS NULL
                          AND manager_id IS NULL AND COALESCE(career_status,'child') IN ('child','not_entered')
                          AND ? - birth_year BETWEEN ? AND ? ORDER BY birth_year, id""",
                 (season, SENIOR_AGE_MIN, SENIOR_AGE_MAX))
    if not sons:
        return 0
    try:
        from constants import MILITARY_COUNTRY as _MC
    except Exception:
        _MC = "군대"
    r = conn.execute("SELECT current_team_id FROM my_player WHERE id=1").fetchone()
    my_team = r[0] if r else None
    linked = {x[0] for x in conn.execute("SELECT ai_player_id FROM family_members WHERE ai_player_id IS NOT NULL")}
    rows = _rows(conn, """SELECT p.id, p.team_id, p.ovr, p.age, p.potential_ovr, p.nationality,
                                 COALESCE(p.quota_local_country,'') AS qlc, t.current_tier AS tier, cn.name AS country
                          FROM ai_players p JOIN teams t ON t.id=p.team_id JOIN countries cn ON cn.id=t.country_id
                          WHERE p.creation_source='retire_repl' AND p.created_year=?
                          AND COALESCE(t.classification_status,'')!='VIRTUAL_YOUTH' ORDER BY p.id""", (year,))
    by_c = {}
    for x in rows:
        if x["country"] == _MC or x["team_id"] == my_team or x["id"] in linked or not x["tier"] \
                or int(x["tier"]) > SENIOR_MAX_TIER:
            continue
        by_c.setdefault(x["country"], []).append(x)
    taken = set()
    done = 0
    for m in sons:
        age = season - int(m["birth_year"])
        rng = make_rng(key, "senior", m["id"], season)
        u_in, _u_pick = rng.random(), rng.random()
        pot = child_potential(m)
        if u_in >= prob_by_pot(SENIOR_PROB, pot):
            continue
        hn = held_nats(conn, m)
        mine = own_nat(conn, m)
        order = []
        for c in [residence(conn, m), mine] + hn:
            if c and c not in order:
                order.append(c)
        pick, nat = None, None
        for c in order:
            local = c in hn
            pool = [x for x in by_c.get(c, []) if x["id"] not in taken
                    and (local or (x["qlc"] or x["nationality"]) != c)]
            if not pool:
                continue
            allt = by_c[c]
            tiers = sorted({int(x["tier"]) for x in pool}, reverse=True)      # 맨 아래부터
            T = tiers[0]
            for t in tiers[1:]:
                pots = sorted(int(x["potential_ovr"] or 0) for x in allt if int(x["tier"]) == t)
                if pots and pot >= pots[len(pots) // 2]:
                    T = t
                else:
                    break
            cand = sorted((x for x in pool if int(x["tier"]) == T),
                          key=lambda x: (abs(int(x["potential_ovr"] or 0) - pot), x["id"]))
            pick, nat = cand[0], (c if local else mine)
            break
        if pick is None:
            continue
        taken.add(pick["id"])
        new_pot = max(int(pick["ovr"] or 0) + 1, pot)
        conn.execute("""UPDATE ai_players SET age=?, potential_ovr=?, nationality=?, true_nationality=?,
                        quota_local_country='' WHERE id=?""", (age, min(99, new_pot), nat, nat, pick["id"]))
        conn.execute("INSERT OR REPLACE INTO ai_player_custom_names(player_id, custom_name) VALUES(?,?)",
                     (pick["id"], default_name(conn, m)))        # [2026-12-19] 없으면 가족 코드(FAMILY01)
        conn.execute("""UPDATE family_members SET ai_player_id=?, career_status='player',
                        rep_nat=?, potential=? WHERE id=?""", (pick["id"], nat, pot, m["id"]))
        _event(conn, season, 0, m["id"], "senior_entry",
               f"pid={pick['id']}|team={pick['team_id']}|country={pick['country']}|tier={pick['tier']}|"
               f"replaced_age={pick['age']}|replaced_pot={pick['potential_ovr']}|pot={new_pot}")
        done += 1
    return done


# ── 5단계: 22세 진로 · 유스 감독 진입(비선출 신규 1:1 대체) · 선수 은퇴 후 지도자 가산 · 연결 동기화 ─────────────
CAREER_AGE = 22
COACH_BASE_P = 0.233          # 지휘 재능 배율 적용 후 평균 약 20%
COACH_MULT = ((0.99, 2.5), (0.90, 1.5), (0.50, 1.0), (0.0, 0.6))   # 지휘 재능 백분위 하한별
STAFF_P = 0.10                # 구단 관계자(이름표만)
STAFF_LABEL = "구단 관계자"
CIVIL_LABEL = "일반인"
COACH_MISSED_LABEL = "지도자 지망(미임용)"
YOUTH_COACH_MIN_AGE = 26      # [2026-12-19 확정] 가문 지도자 유스 감독 첫 진입 하한(일반 AI 비선출 신규는 34세 그대로)
MANAGER_MIN_AGE = 30          # [2026-12-19 확정] 가문 출신 1군 감독 승격 하한(만 나이 = 연도 − 출생 연도)


def coach_mult(coach_z):
    u = _ND.cdf(coach_z or 0.0)
    for lo, k in COACH_MULT:
        if u >= lo:
            return k
    return 1.0


def judge_career(conn, m, year, key):
    """22세가 되는 해 1주차 — 딸·선수 미진입 아들. 지도자(유스 감독 대기) / 구단 관계자 / 일반인. 대표 국적도 이때."""
    rng = make_rng(key, "career", m["id"])
    u = rng.random()
    order, _res = candidate_countries(conn, m)          # 사는 나라가 보유 국적이면 그 나라, 아니면 첫 보유 국적
    rep_nat = m.get("rep_nat") or (order[0] if order else m.get("nat1"))
    pc = min(0.95, COACH_BASE_P * coach_mult(m.get("coach_z")))
    if u < pc:
        st, label = "coach_wait", None
    elif u < pc + STAFF_P:
        st, label = "staff", STAFF_LABEL
    else:
        st, label = "civilian", CIVIL_LABEL
    conn.execute("UPDATE family_members SET career_status=?, job_label=?, rep_nat=? WHERE id=?",
                 (st, label, rep_nat, m["id"]))
    fix_residence(conn, m)                                # [2026-12-19] 이때 부모의 사는 나라로 고정
    _event(conn, year, JUDGE_WEEK, m["id"], "career", st)


def take_youth_coach(conn, nat, year, taken=None):
    """[youth_coach._fill_one — 비선출 신규를 만들 자리에서 호출] 그 나라 유스 감독 자리에 들어갈 가문 지도자 대기자
    (대표 국적이 그 나라, 나이 YOUTH_COACH_MIN_AGE~신인 감독 상한)를 한 명 돌려준다(가장 나이 많은 사람부터 — 기다린 순). 없으면 None.
    이 자리는 원래 비선출 신규가 생기는 자리라 감독 수는 그대로다(1:1 대체). 게임 난수를 쓰지 않는다."""
    from constants import MANAGER_ROOKIE_AGE_MAX
    try:
        rows = _rows(conn, """SELECT * FROM family_members WHERE career_status='coach_wait' AND rep_nat=?
                              AND manager_id IS NULL AND ? - birth_year BETWEEN ? AND ?
                              ORDER BY birth_year, id""", (nat, int(year), YOUTH_COACH_MIN_AGE, MANAGER_ROOKIE_AGE_MAX))
    except Exception:
        return None
    for m in rows:
        if taken is None or m["id"] not in taken:
            return m
    return None


def rookie_ability_family(rng, req, coach_z):
    """manager_ability._rookie_ability와 같은 식 — 재능 꼬리 추첨(천재·수재·유망)에 넣는 난수만 지휘 재능 z의
    상위 확률(1 − Φ(z))로 바꾼다. 원래 난수는 같은 자리에서 한 번 뽑아 버린다."""
    from constants import (MANAGER_ROOKIE_ABILITY_RANGE, MANAGER_ROOKIE_ABILITY_OFFSET, MANAGER_ROOKIE_ABILITY_SD,
                           MANAGER_ROOKIE_TALENT_TIERS)
    lo, hi = MANAGER_ROOKIE_ABILITY_RANGE
    v = float(req) + rng.gauss(MANAGER_ROOKIE_ABILITY_OFFSET, MANAGER_ROOKIE_ABILITY_SD)
    rng.random()
    x = 1.0 - _ND.cdf(coach_z or 0.0)
    acc = 0.0
    for p, a, b in MANAGER_ROOKIE_TALENT_TIERS:
        acc += p
        if x < acc:
            v += rng.uniform(a, b)
            break
    return int(max(lo, min(hi, round(v))))


def pick_tier_family(rng, tiers, coach_z):
    """manager_ability._pick_tier와 같은 난수 자리(random 1회 + 걸리면 uniform 1회) — 뽑는 칸만 지휘 재능으로."""
    rng.random()
    x = 1.0 - _ND.cdf(coach_z or 0.0)
    acc = 0.0
    for p, lo, hi in tiers:
        acc += p
        if x < acc:
            return rng.uniform(lo, hi)
    return None


def young_family_managers(conn, year):
    """[assistant_coach.MarketCtx] 가문 출신 지도자(감독 행) 중 이번 시장 연도에 만 30세 미만인 감독 id 집합 —
    1군 감독 승격(수석 내부 승격·유스 내부 승격·다른 구단 신인 자리) 후보에서 뺀다. 가족이 없으면 빈 집합."""
    try:
        return {int(r[0]) for r in conn.execute(
            """SELECT m.id FROM family_members f JOIN managers m ON m.id=f.manager_id
               WHERE f.is_player=0 AND ? - m.birth_year < ?""", (int(year), MANAGER_MIN_AGE))}
    except Exception:
        return set()


def link_new_coaches(conn, year, pairs):
    """pairs: [(가족 행, 새 감독 id)] — 가족 쪽에 감독 id·상태를 기록하고, 이름(지정 이름 또는 가족 코드)을 감독 이름 표로 옮긴다."""
    for m, mid in pairs:
        conn.execute("UPDATE family_members SET manager_id=?, career_status='coach' WHERE id=?", (mid, m["id"]))
        conn.execute("""INSERT INTO manager_custom_names(manager_id, custom_name) VALUES(?,?)
                        ON CONFLICT(manager_id) DO UPDATE SET custom_name=excluded.custom_name""",
                     (mid, default_name(conn, m)))               # [2026-12-19] 없으면 가족 코드(FAMILY01)
        _event(conn, int(year) + 1, 0, m["id"], "coach_entry", str(mid))


_EXP_MULT = {}


def refresh_explayer_mult(conn):
    """[은퇴 선수 풀을 만들 때 호출 — ai_lifecycle·youth_coach의 _explayer_pool] 가문 출신 선수 id → 지휘 재능 배율
    (coach_mult 표: 상위 1% ×2.5 · 1~10% ×1.5 · 10~50% ×1.0 · 하위 50% ×0.6). 가족이 없으면 빈 표."""
    _EXP_MULT.clear()
    try:
        for r in conn.execute("SELECT ai_player_id, coach_z FROM family_members WHERE ai_player_id IS NOT NULL"):
            _EXP_MULT[int(r[0])] = coach_mult(r[1])
    except Exception:
        pass


def explayer_mult(pid):
    """은퇴 선수 감독·유스 감독 뽑기 가중치에 곱하는 값 — 가문 출신이 아니면 1.0(곱해도 값·난수 소비 그대로)."""
    return _EXP_MULT.get(int(pid), 1.0) if _EXP_MULT else 1.0


def sync_links(conn):
    """선수 출신 감독 연결·경력 상태 맞추기 — managers.from_player_id는 감독 행에 계속 남으므로(은퇴 선수 기록이
    정리돼도) 언제든 다시 연결할 수 있다. 상태: youth(가상 유스) / player / retired_player / coach."""
    conn.execute("""UPDATE family_members SET manager_id=(SELECT id FROM managers m
                    WHERE m.from_player_id=family_members.ai_player_id ORDER BY m.id LIMIT 1)
                    WHERE manager_id IS NULL AND ai_player_id IS NOT NULL
                    AND EXISTS(SELECT 1 FROM managers m WHERE m.from_player_id=family_members.ai_player_id)""")
    conn.execute("UPDATE family_members SET career_status='coach' WHERE manager_id IS NOT NULL "
                 "AND COALESCE(career_status,'')!='coach'")
    fill_family_names(conn)              # [2026-12-19] 이름 표가 비어 있으면 가족 코드(FAMILY01)
    for r in _rows(conn, """SELECT f.id, f.career_status, p.team_id, t.classification_status FROM family_members f
                            LEFT JOIN ai_players p ON p.id=f.ai_player_id LEFT JOIN teams t ON t.id=p.team_id
                            WHERE f.ai_player_id IS NOT NULL AND f.manager_id IS NULL"""):
        if r["team_id"] is None:
            st = ("retired_player" if conn.execute("SELECT 1 FROM ai_players WHERE id=(SELECT ai_player_id FROM "
                                                   "family_members WHERE id=?)", (r["id"],)).fetchone() is None
                  else "free_agent")
        else:
            st = "youth" if r["classification_status"] == "VIRTUAL_YOUTH" else "player"
        if st != r["career_status"]:
            conn.execute("UPDATE family_members SET career_status=? WHERE id=?", (st, r["id"]))


# ── 플레이어(2단계): 결혼·출산 시도·그만 낳기·출산 페널티 ───────────────────────────────────────────────
# 버튼 UI는 사양을 받은 뒤 만든다 — 지금은 아래 함수들이 테스트용 임시 진입점이다.
BIRTH_PENALTY_PER_CHILD = 1     # 아이 1명마다 −1(쌍둥이 −2, 최대 −4) — talent_cap·스탯별 천장·현재 스탯 공통
STAT_FLOOR = 1.0
PLAYER_MARRY_MIN_AGE = 20


def apply_birth_penalty(conn, n, year, week, recalc=None):
    """출산 페널티(아이 n명). 현재 스탯·천장은 소수 유지(둘째 자리 반올림), talent_cap은 정수, OVR은 부상 감소와 같은
    재계산 식·상한. 처음 talent_cap(family_members.initial_talent_cap)과 재능 z는 건드리지 않는다.
    deliver()가 출산과 같은 트랜잭션에서 임신당 한 번만 부른다."""
    from constants import ALL_STATS
    p = _row(conn, "SELECT * FROM my_player WHERE id=1")
    if not p:
        return None
    d = BIRTH_PENALTY_PER_CHILD * int(n)
    upd = {}
    for s in ALL_STATS:
        if p.get(s) is not None:
            upd[s] = round(max(STAT_FLOOR, float(p[s]) - d), 2)
        if p.get(s + "_max") is not None:
            upd[s + "_max"] = round(max(STAT_FLOOR, float(p[s + "_max"]) - d), 2)
    old_cap = int(p.get("talent_cap") or 1)
    upd["talent_cap"] = max(1, old_cap - d)
    if recalc is None:
        from game_engine import _injury_recalc_ovr as recalc
    p2 = dict(p)
    p2.update(upd)
    upd["ovr"] = int(recalc(p2, {s: upd[s] for s in ALL_STATS if s in upd}))
    conn.execute("UPDATE my_player SET " + ",".join(f"{k}=?" for k in upd) + " WHERE id=1", list(upd.values()))
    rid = conn.execute("SELECT id FROM family_members WHERE is_player=1").fetchone()
    _event(conn, year, week, rid[0] if rid else None, "birth_penalty",
           f"-{d}|talent_cap {old_cap}->{upd['talent_cap']}|ovr {p.get('ovr')}->{upd['ovr']}")
    return upd


def _now(conn):
    try:
        r = conn.execute("SELECT current_year, current_week FROM season_state WHERE id=1").fetchone()
        if r:
            return int(r[0]), int(r[1])
    except Exception:
        pass
    r = conn.execute("SELECT current_year, current_week FROM my_player WHERE id=1").fetchone()
    return int(r[0]), int(r[1])


def can_afford_child(conn, m):
    """[자리만] 나중에 양육비를 넣으면 여기서 돈이 모자라면 False — 지금은 항상 통과."""
    return True


def _player_root(conn):
    ensure_player_root(conn)
    return _row(conn, "SELECT * FROM family_members WHERE is_player=1")


def player_birth_status(conn=None):
    """지금 출산 시도가 가능한지와 이유. reason: ok / not_married / not_week1 / already_tried /
    pregnant / stopped / full / too_old / money / no_player"""
    conn = _conn(conn)
    m = _player_root(conn)
    if not m:
        return {"ok": False, "reason": "no_player"}
    year, week = _now(conn)
    out = {"ok": False, "year": year, "week": week, "remaining": remaining_slots(conn, m)}
    pby = pregnant_birth_year(m)
    pend = conn.execute("SELECT COUNT(*) FROM family_pregnancies WHERE member_id=? AND delivered=0",
                        (m["id"],)).fetchone()[0]
    if m.get("married_year") is None:
        out["reason"] = "not_married"
    elif m.get("stop_births"):                            # [2026-12-19 확정] 결혼한 그 주(1주차)에 바로 시도 가능
        out["reason"] = "stopped"
    elif pend:
        out["reason"] = "pregnant"
    elif out["remaining"] <= 0:
        out["reason"] = "full"
    elif pby is not None and year - pby > PREG_LAST_AGE:
        out["reason"] = "too_old"
    # [2026-12-19 신민용 요청] 플레이어는 출산 다음 해 쉬는 규칙 없음 — 4명까지 매년 1주차에 원하는 만큼 시도
    # (후손 자동 출산의 "다음 해 건너뜀"은 그대로)
    elif m.get("last_attempt_year") == year:
        out["reason"] = "already_tried"
    elif week != JUDGE_WEEK:
        out["reason"] = "not_week1"
    elif not can_afford_child(conn, m):
        out["reason"] = "money"
    else:
        out["ok"], out["reason"] = True, "ok"
    return out


def player_marry_status(conn=None):
    """[6단계] 지금 결혼할 수 있는지와 이유(쓰기 없음) — player_marry가 같은 판정을 쓴다(규칙은 한 곳).
    reason: ok / no_player / already_married / too_young / military / not_week1"""
    conn = _conn(conn)
    m = _row(conn, "SELECT * FROM family_members WHERE is_player=1")
    if not m:
        return {"ok": False, "reason": "no_player"}
    if m.get("married_year") is not None:
        return {"ok": False, "reason": "already_married"}
    r = conn.execute("SELECT age FROM my_player WHERE id=1").fetchone()
    age = r[0] if r else None
    if age is None or int(age) < PLAYER_MARRY_MIN_AGE:
        return {"ok": False, "reason": "too_young", "age": age}
    if in_military(conn, m):                              # [2026-12-19] 군 복무 중에는 결혼할 수 없다
        return {"ok": False, "reason": "military", "age": age}
    _y, wk = _now(conn)
    if wk != JUDGE_WEEK:                                  # [2026-12-19 확정] 결혼은 매년 1주차에만
        return {"ok": False, "reason": "not_week1", "age": age}
    return {"ok": True, "reason": "ok", "age": age}


def player_marry(conn=None, spouse_nat=None, spouse_birth_year=None, spouse_given=None, spouse_surname=None):
    """플레이어 결혼(20세 이후, 한 번). 넘긴 항목은 그 값으로, 안 넘긴 항목은 후손과 같은 규칙으로 정한다."""
    conn = _conn(conn)
    m = _player_root(conn)
    if not m:
        return {"ok": False, "reason": "no_player"}
    st = player_marry_status(conn)
    if not st["ok"]:
        return {"ok": False, "reason": st["reason"]}
    year, week = _now(conn)
    make_spouse(conn, m, year, family_key(conn), week, nat=spouse_nat, birth_year=spouse_birth_year,
                given=spouse_given, surname=spouse_surname)
    conn.commit()
    return {"ok": True, "year": year, **{k: v for k, v in _row(conn, """SELECT spouse_given, spouse_surname, spouse_nat,
            spouse_birth_year FROM family_members WHERE id=?""", (m["id"],)).items()}}


def _league_nat(conn, m):
    """플레이어가 지금 뛰는 리그(소속팀)의 나라 — 군팀이면 대한민국. 팀이 없으면 사는 나라."""
    try:
        r = conn.execute("""SELECT cn.name FROM my_player p JOIN teams t ON t.id=p.current_team_id
                            JOIN countries cn ON cn.id=t.country_id WHERE p.id=1""").fetchone()
        if r and r[0]:
            return _mil(r[0])
    except Exception:
        pass
    return residence(conn, m)


def player_spouse_candidates(conn=None, reroll=False):
    """[2026-12-19 확정] 결혼 후보 3~5명 — 나이(플레이어와의 나이 차이 띠)와 국적(배우자 국적 규칙)을 후보마다 뽑는다.
    후보 중 적어도 1명은 내 국적, 적어도 1명은 지금 뛰는 리그 나라 국적(내 국적과 다를 때). 가족 전용 난수 —
    같은 해·같은 회차면 다시 열어도 같은 후보, "새로운 배우자 찾기"(reroll=True)면 회차를 올려 새로 뽑는다.
    반환: {ok, reason, candidates:[{nat, birth_year, age, fertile_until}]}"""
    conn = _conn(conn)
    st = player_marry_status(conn)
    if not st["ok"]:
        return {"ok": False, "reason": st["reason"], "candidates": []}
    m = _row(conn, "SELECT * FROM family_members WHERE is_player=1")
    key = family_key(conn)
    year, _w = _now(conn)
    r = conn.execute("SELECT v FROM family_meta WHERE k='cand_seq'").fetchone()
    seq = int(r[0]) if r else 0
    if reroll:
        seq += 1
        conn.execute("INSERT OR REPLACE INTO family_meta(k, v) VALUES('cand_seq', ?)", (seq,))
        conn.commit()
    rng = make_rng(key, "cand", year, seq)
    n = SPOUSE_CAND_MIN + int(rng.random() * (SPOUSE_CAND_MAX - SPOUSE_CAND_MIN + 1)) % (SPOUSE_CAND_MAX - SPOUSE_CAND_MIN + 1)
    cands = []
    for _ in range(n):
        u_nat, u_pick = rng.random(), rng.random()
        nat = spouse_nationality(conn, m, u_nat, u_pick)
        by = draw_spouse_birth_year(rng, int(m["birth_year"]), "M", year)
        cands.append({"nat": nat, "birth_year": by})
    hn = held_nats(conn, m)
    mine = hn[0] if hn else ""
    league = _league_nat(conn, m)
    must = [x for x in dict.fromkeys([mine, league]) if x]
    free = list(range(n))
    for need in must:                                     # 빠진 국적은 무작위 자리 하나를 그 국적으로 바꾼다
        have = [i for i, c in enumerate(cands) if c["nat"] == need]
        if have:
            for i in have[:1]:
                if i in free:
                    free.remove(i)
            continue
        if not free:
            break
        i = free.pop(int(rng.random() * len(free)) % len(free))
        cands[i]["nat"] = need
    for c in cands:
        c["age"] = year - c["birth_year"]
        c["fertile_until"] = c["birth_year"] + PREG_LAST_AGE
    return {"ok": True, "reason": "ok", "candidates": cands, "year": year, "seq": seq, "mine": mine, "league": league}


def set_rep_nat(member_id, nat, conn=None):
    """[2026-12-19 확정] 대표 국적 직접 고르기 — 아직 선수·감독이 아닌 후손만, 보유 국적 안에서.
    고르면 16세 유스 입단 때 그 나라 유스를 먼저 찾는다(candidate_countries). 반환 True/False.
    [2026-12-19 신민용 요청: "선택한 걸 한 번 더 누르면 취소"] nat=None(또는 빈 값) = 대표 국적 비우기(대표 미정) —
    그러면 예전처럼 사는 나라·보유 국적 순서로 찾는다."""
    conn = _conn(conn)
    m = _row(conn, "SELECT * FROM family_members WHERE id=?", (member_id,))
    if not m or m.get("is_player") or m.get("ai_player_id") or m.get("manager_id"):
        return False
    nat = nat or None
    if nat is not None and nat not in held_nats(conn, m):
        return False
    if nat == m.get("rep_nat"):
        return False                      # 바뀐 게 없다
    conn.execute("UPDATE family_members SET rep_nat=? WHERE id=?", (nat, member_id))
    y, w = _now(conn)
    _event(conn, y, w, member_id, "rep_nat", nat or "")
    conn.commit()
    return True


def rep_nat_choosable(conn, m):
    """대표 국적을 직접 고를 수 있나 — 선수·감독이 아니고 보유 국적이 2개 이상."""
    return (not m.get("is_player") and not m.get("ai_player_id") and not m.get("manager_id")
            and len(held_nats(conn, m)) >= 2)


def player_try_birth(conn=None):
    """1주차 출산 시도 1회. 결과는 전용 난수(가문 키 + 연도)라 불러오기 후 다시 눌러도 같다."""
    conn = _conn(conn)
    st = player_birth_status(conn)
    if not st["ok"]:
        return st
    m = _player_root(conn)
    conn.execute("UPDATE family_members SET last_attempt_year=? WHERE id=?", (st["year"], m["id"]))
    n = judge_pregnancy(conn, m, st["year"], family_key(conn))
    conn.commit()
    if not n:
        return {"ok": True, "result": "fail", "year": st["year"]}
    return {"ok": True, "result": "pregnant", "count": n, "due_year": st["year"], "due_week": BIRTH_WEEK}


def player_set_stop_births(on=True, conn=None):
    """그만 낳기(플레이어 바로 아래 자녀에만 해당 — 후손 출산과 무관)."""
    conn = _conn(conn)
    m = _player_root(conn)
    if not m:
        return False
    conn.execute("UPDATE family_members SET stop_births=? WHERE id=?", (1 if on else 0, m["id"]))
    conn.commit()
    return True


# ── 6단계: 메인 화면 가족 상자용 읽기 전용 조회 ────────────────────────────────────────────────────────
GEN_LABELS = {1: "자녀", 2: "손주", 3: "증손", 4: "고손"}


def _kids_sorted(rows):
    return sorted(rows, key=lambda r: (int(r["birth_year"] or 0), int(r.get("birth_week") or 0),
                                       int(r.get("born_order") or 0), int(r["id"])))


def tree_for_ui(conn=None, max_depth=2):
    """[6단계] 가족 상자에 그릴 자료 — 쓰기·난수 없음(뿌리가 없으면 만들지 않고 None).
    반환: {root: {id, name, married, spouse_nat, spouse_age, age},
           children: [{id, name, sex, twin, children: [...]}]  (max_depth 세대까지, 출생 순서·쌍둥이 순서),
           counts: {상대 세대: 인원} (1 = 자녀, 2 = 손주, 3 = 증손 …, 깊이 제한 없이 전부),
           pregnancy: {due_year, due_week, count} 또는 None (플레이어 쪽)}"""
    conn = _conn(conn)
    try:
        root = _row(conn, "SELECT * FROM family_members WHERE is_player=1")
    except Exception:
        return None
    if not root:
        return None
    year, _w = _now(conn)
    rows = _rows(conn, "SELECT id, lineage_parent_id, generation, sex, birth_year, birth_week, born_order, born_preg_id, "
                       "custom_name, ai_player_id, manager_id, is_player FROM family_members WHERE is_player=0")
    kids = {}
    for r in rows:
        kids.setdefault(r["lineage_parent_id"], []).append(r)
    counts = {}
    stack = [(root["id"], 0)]
    seen = {root["id"]}
    while stack:                                          # 뿌리 아래 후손만 세대별로 센다(깊이 제한 없음)
        pid, d = stack.pop()
        for k in kids.get(pid, ()):
            if k["id"] in seen:
                continue
            seen.add(k["id"])
            counts[d + 1] = counts.get(d + 1, 0) + 1
            stack.append((k["id"], d + 1))

    def node(r, d):
        sib = kids.get(r["lineage_parent_id"], ())
        twin = sum(1 for x in sib if x.get("born_preg_id") and x["born_preg_id"] == r.get("born_preg_id")) > 1
        out = {"id": r["id"], "name": display_name(r, conn), "sex": r["sex"], "twin": twin,
               "birth_year": r["birth_year"], "age": year - int(r["birth_year"] or year), "children": []}
        if d < max_depth:
            out["children"] = [node(k, d + 1) for k in _kids_sorted(kids.get(r["id"], ()))]
        return out
    age = conn.execute("SELECT age FROM my_player WHERE id=1").fetchone()
    pr = conn.execute("SELECT due_year, due_week, count FROM family_pregnancies WHERE member_id=? AND delivered=0 "
                      "ORDER BY id LIMIT 1", (root["id"],)).fetchone()
    return {
        "root": {"id": root["id"], "name": display_name(root, conn), "married": root.get("married_year") is not None,
                 "spouse_nat": root.get("spouse_nat"),
                 "spouse_age": (year - int(root["spouse_birth_year"])) if root.get("spouse_birth_year") else None,
                 "age": age[0] if age else None, "stop_births": bool(root.get("stop_births"))},
        "children": [node(k, 1) for k in _kids_sorted(kids.get(root["id"], ()))],
        "counts": counts,
        "pregnancy": ({"due_year": int(pr[0]), "due_week": int(pr[1]), "count": int(pr[2])} if pr else None),
    }


def counts_summary(counts, from_gen=2):
    """세대별 인원 요약 문구 — from_gen 세대부터("손주 3명 · 증손 1명"). 4대 아래는 "고손 이하"로 묶는다."""
    parts, deep = [], 0
    for g in sorted(counts):
        if g < from_gen:
            continue
        if g >= 4:
            deep += counts[g]
        else:
            parts.append(f"{GEN_LABELS[g]} {counts[g]}명")
    if deep:
        parts.append(f"고손 이하 {deep}명")
    return " · ".join(parts)


# ── 7단계: 가족 창용 읽기 전용 조회 ────────────────────────────────────────────────────────────────
CAREER_LABELS = {"entry_wait": "유스 입단 대기", "not_entered": "유스 미진입", "coach_wait": "지도자 준비",
                 "staff": STAFF_LABEL, "civilian": CIVIL_LABEL, "coach_missed": COACH_MISSED_LABEL}
COACH_STATUSES = ("youth", "youth_free", "youth_retired", "assistant", "asst_free", "asst_retired")


def _youth_name(conn, tid, raw, age=None, u15=False):
    """[2026-12-19 신민용 리포트: "소속이 토트넘 홋스퍼 U-18도 아니고 '토트넘 홋스퍼 유스'로 써져 있다"] 리그 밖 가상 유스의
    저장 이름("모구단 유스")을 세계 축구 기록실과 같은 표시 이름으로 — U-15 표기 가족은 "모구단 U-15", 선수는
    virtual_youth.display_label(나이 기준 U-18/U-21, 산하팀 있는 구단은 U-18). 표시만 바꾸고 팀 행은 건드리지 않는다."""
    try:
        if u15:
            p = conn.execute("SELECT p.name FROM teams t JOIN teams p ON p.id=t.parent_team_id WHERE t.id=?",
                             (tid,)).fetchone()
            if p and p[0]:
                return f"{p[0]} U-15"
        else:
            from virtual_youth import display_label
            lab = display_label(conn, tid, age)
            if lab:
                return lab
    except Exception:
        pass
    return raw


def _team_line(conn, tid, cache, age=None, u15=False):
    """팀 id → "팀 · 나라 · N부"(유스팀은 "모구단 U-18 · 나라 · 유스"). 없으면 None."""
    if not tid:
        return None
    ck = (tid, age, u15)
    if ck in cache:
        return cache[ck]
    r = conn.execute("""SELECT t.name, cn.name, l.tier, t.classification_status FROM teams t
                        LEFT JOIN countries cn ON cn.id=t.country_id LEFT JOIN leagues l ON l.id=t.league_id
                        WHERE t.id=?""", (tid,)).fetchone()
    if not r:
        cache[ck] = None
        return None
    youth = (r[3] or "") == "VIRTUAL_YOUTH"
    lvl = "유스" if youth else (f"{int(r[2])}부" if r[2] else "")
    name = _youth_name(conn, tid, r[0], age, u15) if youth else r[0]
    cache[ck] = " · ".join(x for x in (name, r[1], lvl) if x)
    return cache[ck]


def _team_parts(conn, tid, cache, age=None, u15=False):
    """팀 id → (팀 이름, "나라 N부" / "나라 유스"). 없으면 (None, None) — 가계도 칸용."""
    if not tid:
        return None, None
    k = ("parts", tid, age, u15)
    if k not in cache:
        r = conn.execute("""SELECT t.name, cn.name, l.tier, t.classification_status FROM teams t
                            LEFT JOIN countries cn ON cn.id=t.country_id LEFT JOIN leagues l ON l.id=t.league_id
                            WHERE t.id=?""", (tid,)).fetchone()
        if not r:
            cache[k] = (None, None)
        else:
            youth = (r[3] or "") == "VIRTUAL_YOUTH"
            lvl = "유스" if youth else (f"{int(r[2])}부" if r[2] else "")
            name = _youth_name(conn, tid, r[0], age, u15) if youth else r[0]
            cache[k] = (name, " ".join(x for x in (r[1], lvl) if x) or None)
    return cache[k]


def _country_name(conn, cid):
    r = conn.execute("SELECT name FROM countries WHERE id=?", (cid,)).fetchone() if cid else None
    return r[0] if r else ""


def _manager_info(conn, mid, tcache):
    """감독 행 → (능력 이름, 능력, 직함, 소속 줄, 국적, 나이 기준 출생 연도). 기록실 규칙 그대로:
    유스 감독·수석(현직·무직·은퇴 모두)은 코치 능력, 그 밖은 감독 능력."""
    m = _row(conn, "SELECT * FROM managers WHERE id=?", (mid,))
    if not m:
        return None
    st = m.get("status") or ""
    coach = st in COACH_STATUSES
    ab_name, ab = ("코치 능력", int(m.get("assistant_ability") or 0)) if coach else \
        ("감독 능력", int(m.get("manager_ability") or 0))
    role, team = "", None
    tid, nation = None, None
    if m.get("retired"):
        role = "은퇴한 " + ("유스 감독" if st.startswith("youth") else "수석코치" if coach else "감독")
    elif st == "club":
        r = conn.execute("SELECT team_id FROM team_managers WHERE manager_id=? AND end_year IS NULL "
                         "ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        role, team = "감독", (_team_line(conn, r[0], tcache) if r else None)
        tid = r[0] if r else None
    elif st == "nation":
        r = conn.execute("SELECT country_id FROM national_team_managers WHERE manager_id=? AND end_year IS NULL "
                         "ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        role, team = "대표팀 감독", (f"{_country_name(conn, r[0])} 대표팀" if r else None)
        nation = _country_name(conn, r[0]) if r else None
    elif st == "youth":
        r = conn.execute("SELECT team_id, title FROM youth_coach_links WHERE manager_id=? AND end_year IS NULL "
                         "ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        role = f"유스 감독({r[1]})" if r and r[1] else "유스 감독"
        team = _team_line(conn, r[0], tcache) if r else None
        tid = r[0] if r else None
    elif st == "assistant":
        r = conn.execute("SELECT job_kind, team_id, country_id FROM team_assistants WHERE manager_id=? "
                         "AND end_year IS NULL ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
        role = "수석코치"
        if r:
            team = (f"{_country_name(conn, r[2])} 대표팀" if (r[0] or "club") == "nation"
                    else _team_line(conn, r[1], tcache))
            if (r[0] or "club") == "nation":
                nation = _country_name(conn, r[2])
            else:
                tid = r[1]
    else:
        role = {"free": "무직 감독", "youth_free": "무직 유스 감독", "asst_free": "무직 수석코치"}.get(st, "지도자")
    kind = "은퇴" if m.get("retired") else ("코치" if coach else "감독")
    return {"ability_name": ab_name, "ability": ab, "role": role, "team": team, "nat": m.get("nationality") or "",
            "birth_year": m.get("birth_year"), "coach": coach, "kind": kind, "team_id": tid, "nation": nation}


def members_for_window(conn=None):
    """[7단계] 가족 창 카드 자료 — 쓰기·난수 없음(뿌리가 없으면 None). 순서 = 세대 → 출생(연·주) → 쌍둥이 순서.
    한 사람: {id, gen, name, sex, is_player, twin, age, nat, ability_name, ability, role, team, status,
             parent_id, parent_name, spouse, children:[이름], rename: 'ai'/'manager'/'family'/None,
             ai_player_id, manager_id, from_player_id}"""
    conn = _conn(conn)
    root = _row(conn, "SELECT * FROM family_members WHERE is_player=1")
    if not root:
        return None
    year, _w = _now(conn)
    rows = _rows(conn, "SELECT * FROM family_members")
    byid = {r["id"]: r for r in rows}
    kids = {}
    for r in rows:
        if not r["is_player"]:
            kids.setdefault(r["lineage_parent_id"], []).append(r)
    gen = {root["id"]: 0}
    order = [root]
    frontier = [root]
    while frontier:                                       # 뿌리 아래로만(세대 = 뿌리에서의 거리)
        nxt = []
        for p in frontier:
            for k in kids.get(p["id"], ()):
                if k["id"] not in gen:
                    gen[k["id"]] = gen[p["id"]] + 1
                    nxt.append(k)
        frontier = nxt
        order += nxt
    order = [root] + sorted((r for r in order if not r["is_player"]),
                            key=lambda r: (gen[r["id"]], int(r["birth_year"] or 0), int(r.get("birth_week") or 0),
                                           int(r.get("born_order") or 0), int(r["id"])))
    names = {r["id"]: display_name(r, conn) for r in order}
    tcache = {}
    out = []
    for r in order:
        sib = kids.get(r["lineage_parent_id"], ()) if not r["is_player"] else ()
        twin = bool(r.get("born_preg_id")) and sum(1 for x in sib if x.get("born_preg_id") == r["born_preg_id"]) > 1
        d = {"id": r["id"], "gen": gen[r["id"]], "name": names[r["id"]], "sex": r["sex"], "is_player": bool(r["is_player"]),
             "twin": twin, "age": year - int(r["birth_year"] or year), "nat": "", "ability_name": None, "ability": None,
             "role": "", "team": None, "status": "", "rename": None,
             "ai_player_id": r.get("ai_player_id"), "manager_id": r.get("manager_id"), "from_player_id": None,
             "parent_id": r["lineage_parent_id"] if not r["is_player"] else None,
             "parent_name": names.get(r["lineage_parent_id"]) if not r["is_player"] else None,
             "children": [names[k["id"]] for k in _kids_sorted(kids.get(r["id"], ())) if k["id"] in names],
             "spouse": None, "held_nats": [], "rep_nat": None, "nat_choosable": False,
             "kind": "", "team_name": None, "team_loc": None}
        if r.get("married_year") is not None:
            sa = (year - int(r["spouse_birth_year"])) if r.get("spouse_birth_year") else None
            d["spouse"] = f"{r.get('spouse_nat') or '?'}" + (f", {sa}세" if sa is not None else "")
        if r["is_player"]:
            p = _row(conn, "SELECT age, ovr, nationality, nationality2, nationality3, nationality4, current_team_id "
                           "FROM my_player WHERE id=1") or {}
            d["age"] = p.get("age") if p.get("age") is not None else d["age"]
            d["nat"] = " · ".join(x for x in (p.get("nationality"), p.get("nationality2"), p.get("nationality3"),
                                              p.get("nationality4")) if x)
            d["ability_name"], d["ability"] = "OVR", p.get("ovr")
            d["role"] = "선수(플레이어)"
            d["team"] = _team_line(conn, p.get("current_team_id"), tcache) or "무소속"
            d["kind"] = "선수"
            d["team_name"], d["team_loc"] = _team_parts(conn, p.get("current_team_id"), tcache)
        elif r.get("manager_id"):
            mi = _manager_info(conn, r["manager_id"], tcache)
            if mi:
                d.update(nat=mi["nat"], ability_name=mi["ability_name"], ability=mi["ability"], role=mi["role"],
                         team=mi["team"] or "소속 없음", kind=mi["kind"])
                if mi["team_id"]:
                    d["team_name"], d["team_loc"] = _team_parts(conn, mi["team_id"], tcache)
                elif mi["nation"]:
                    d["team_name"], d["team_loc"] = f"{mi['nation']} 대표팀", "국가대표"
                d["rename"] = "manager"
                d["from_player_id"] = r.get("ai_player_id")
        elif r.get("ai_player_id"):
            a = _row(conn, "SELECT age, ovr, nationality, team_id FROM ai_players WHERE id=?", (r["ai_player_id"],))
            if a:
                d.update(age=a["age"], nat=a["nationality"] or "", ability_name="OVR", ability=a["ovr"])
                tl = _team_line(conn, a["team_id"], tcache, age=a["age"])
                youth = bool(tl and tl.endswith("유스"))
                d["role"] = "유스 선수" if youth else ("선수" if a["team_id"] else "무소속 선수")
                d["team"] = tl or "무소속"
                d["kind"] = "선수"
                d["team_name"], d["team_loc"] = _team_parts(conn, a["team_id"], tcache, age=a["age"])
            else:
                z = _row(conn, "SELECT ovr, nationality, last_team_name, retirement_year FROM ai_players_retired "
                               "WHERE id=?", (r["ai_player_id"],))
                if z:
                    d.update(nat=z["nationality"] or "", ability_name="은퇴 당시 OVR", ability=z["ovr"],
                             role=f"은퇴한 선수({z['retirement_year']}년)", team=z["last_team_name"] or "",
                             kind="은퇴")
            d["rename"] = "ai"
        else:
            st = r.get("career_status") or "child"
            if st in CAREER_LABELS:
                d["status"] = r.get("job_label") or CAREER_LABELS[st]
            elif r.get("u15_team_id") and d["age"] < ENTRY_AGE:
                d["status"] = "U-15"
                d["team"] = _team_line(conn, r["u15_team_id"], tcache, u15=True)
            else:
                d["status"] = "어린이" if d["age"] < U15_AGE else "학생"
            d["role"] = d["status"]
            d["kind"] = d["status"]
            if d["status"] == "U-15" and r.get("u15_team_id"):
                d["team_name"], d["team_loc"] = _team_parts(conn, r["u15_team_id"], tcache, u15=True)
            hn = held_nats(conn, r)
            d["held_nats"] = hn
            d["rep_nat"] = r.get("rep_nat")
            d["nat_choosable"] = rep_nat_choosable(conn, r)
            if len(hn) >= 2:
                d["nat"] = " · ".join(hn) + (f" (대표: {r['rep_nat']})" if r.get("rep_nat") else " (대표 미정)")
            else:
                d["nat"] = r.get("rep_nat") or (hn[0] if hn else "")
            d["rename"] = "family"
        out.append(d)
    return out


# ── 플레이어 뿌리 ──────────────────────────────────────────────────────────────────────────────────────
def sync_root_z(conn, r=None):
    """[2026-12-19 확정] 기존 세이브 호환 — 플레이어 재능 z를 저장된 처음 재능(initial_talent_cap, 그대로 둠)으로
    지금 변환식에 맞춰 다시 계산한다. 값이 같으면 아무것도 쓰지 않는다(몇 번 불러도 결과 같음). 이미 태어난 자녀는
    건드리지 않는다 — 앞으로 태어날 자녀부터 새 값이 쓰인다. 반환: 바꿨으면 True."""
    if r is None:
        r = conn.execute("SELECT id, football_z, initial_talent_cap FROM family_members WHERE is_player=1").fetchone()
    if r is None or r[2] is None:
        return False
    z = talent_cap_to_z(int(r[2]))
    if r[1] is not None and abs(float(r[1]) - z) < 1e-12:
        return False
    conn.execute("UPDATE family_members SET football_z=? WHERE id=?", (z, r[0]))
    try:
        y, w = _now(conn)
    except Exception:
        y, w = None, None
    _event(conn, y, w, r[0], "z_recalc", f"{r[1]}->{z}")
    return True


def ensure_player_root(conn=None, year=None):
    """플레이어(가문 뿌리) 행이 없으면 만든다 — 새 게임 create_player 직후(처음 talent_cap 고정)와,
    표가 생기기 전 세이브를 처음 불러왔을 때(그때의 talent_cap을 처음 값으로 씀 — 배포 전 세이브 한정 근사)."""
    conn = _conn(conn)
    r = conn.execute("SELECT id, football_z, initial_talent_cap FROM family_members WHERE is_player=1").fetchone()
    if r is not None:
        sync_root_z(conn, r)
        fill_family_names(conn)          # [2026-12-19] 예전 세이브의 이름 없는 가문 선수·감독 → FAMILY01
        return r[0]
    p = _row(conn, "SELECT name, nationality, birth_year, talent_cap, current_year FROM my_player WHERE id=1")
    if not p:
        return None
    p = dict(p) if not isinstance(p, dict) else p
    surname, given = split_name(p.get("name") or "", p.get("nationality") or "")
    cap = int(p.get("talent_cap") or 1)
    key = zlib.crc32(f"family|{p.get('name')}|{p.get('birth_year')}|{cap}|{p.get('current_year')}".encode("utf-8"))
    conn.execute("INSERT OR REPLACE INTO family_meta(k, v) VALUES('key', ?)", (int(key),))
    conn.execute("""INSERT INTO family_members(lineage_parent_id, generation, is_player, sex, birth_year, birth_week,
                    given_name, surname, nat1, football_z, career_status, initial_talent_cap, created_year)
                    VALUES(NULL, 0, 1, 'M', ?, 1, ?, ?, ?, ?, 'player', ?, ?)""",
                 (p.get("birth_year"), given, surname, p.get("nationality"), talent_cap_to_z(cap), cap,
                  year or p.get("current_year")))
    return conn.execute("SELECT id FROM family_members WHERE is_player=1").fetchone()[0]


FAMILY_CODE_PREFIX = "FAMILY"


def family_no(conn, mid):
    """가족 번호(1부터) — 플레이어(가문 뿌리)를 뺀 가족 행을 태어난(만들어진) 순서로 센 번호. 가족 행은 지우지 않으므로
    한 번 정해진 번호는 바뀌지 않는다."""
    r = conn.execute("SELECT COUNT(*) FROM family_members WHERE is_player=0 AND id<=?", (int(mid),)).fetchone()
    return max(1, int((r[0] if r else 0) or 0))


def family_code(mid, conn=None):
    """[2026-12-19 신민용 확정: "가족 이름은 FAMILY01 식으로, 99를 넘으면 자릿수를 늘려도 된다"] 가족 기본 이름 —
    "FAMILY" + 두 자리 번호(FAMILY01 … FAMILY99 → FAMILY100 …). 예전 "FM"+36진수 코드를 대신한다.
    선수·감독이 된 뒤에도 사용자가 이름을 짓지 않았으면 이 이름이 그대로 이어진다(AI 코드로 바뀌지 않는다)."""
    conn = _conn(conn)
    return f"{FAMILY_CODE_PREFIX}{family_no(conn, mid):02d}"


def default_name(conn, m):
    """선수·감독으로 연결될 때 이름 표에 넣을 이름 — 사용자가 지은 이름, 없으면 가족 코드(FAMILY01)."""
    return (m.get("custom_name") or "").strip() or family_code(m["id"], conn)


def fill_family_names(conn=None):
    """[2026-12-19] 선수·감독으로 연결됐는데 이름 표에 이름이 없는 가족(예전 세이브 — 그때는 AI 코드로 떴다)에게
    가족 코드(FAMILY01)를 넣는다. 사용자가 지은 이름은 건드리지 않는다. 선출 감독은 선수 이름 표가 원본이라 선수
    쪽만 채운다(감독 화면도 그 이름을 쓴다). 반환: 채운 인원."""
    conn = _conn(conn)
    n = 0
    try:
        rows = _rows(conn, """SELECT f.* FROM family_members f WHERE f.is_player=0 AND f.ai_player_id IS NOT NULL
                              AND NOT EXISTS(SELECT 1 FROM ai_player_custom_names c
                                             WHERE c.player_id=f.ai_player_id AND TRIM(COALESCE(c.custom_name,''))!='')""")
        for m in rows:
            conn.execute("INSERT OR REPLACE INTO ai_player_custom_names(player_id, custom_name) VALUES(?,?)",
                         (int(m["ai_player_id"]), default_name(conn, m)))
            n += 1
        rows = _rows(conn, """SELECT f.* FROM family_members f JOIN managers mg ON mg.id=f.manager_id
                              WHERE f.is_player=0 AND f.ai_player_id IS NULL AND COALESCE(mg.from_player_id,0)=0
                              AND NOT EXISTS(SELECT 1 FROM manager_custom_names c
                                             WHERE c.manager_id=f.manager_id AND TRIM(COALESCE(c.custom_name,''))!='')""")
        for m in rows:
            conn.execute("""INSERT INTO manager_custom_names(manager_id, custom_name) VALUES(?,?)
                            ON CONFLICT(manager_id) DO UPDATE SET custom_name=excluded.custom_name""",
                         (int(m["manager_id"]), default_name(conn, m)))
            n += 1
    except Exception:
        return n
    return n


def display_name(m, conn=None):
    """[5단계 신민용 확정: "자식들 이름도 AI처럼, 내가 바꿀 수 있게"] 플레이어 = 내 선수 이름.
    그 밖 = 지정 이름(선수면 ai_player_custom_names, 감독이면 manager_custom_names, 연결 전이면 가족 표)
    → 없으면 가족 코드(FAMILY01). [2026-12-19] 선수·감독이 돼도 AI 코드·MG 코드로 바뀌지 않는다."""
    conn = _conn(conn)
    if m.get("is_player"):
        r = conn.execute("SELECT name FROM my_player WHERE id=1").fetchone()
        return r[0] if r else ""
    if m.get("ai_player_id"):
        r = conn.execute("SELECT custom_name FROM ai_player_custom_names WHERE player_id=?",
                         (m["ai_player_id"],)).fetchone()
        return r[0] if r and (r[0] or "").strip() else family_code(m["id"], conn)
    if m.get("manager_id"):
        r = conn.execute("SELECT custom_name FROM manager_custom_names WHERE manager_id=?",
                         (m["manager_id"],)).fetchone()
        return r[0] if r and (r[0] or "").strip() else family_code(m["id"], conn)
    return m.get("custom_name") or family_code(m["id"], conn)


def rename_member(member_id, name, conn=None):
    """가문 창·임시 진입점에서 이름 바꾸기 — 선수·감독으로 연결돼 있으면 기존 이름 표(세계 축구 기록실과 같은 곳)에
    쓰고, 연결 전이면 가족 표에 쓴다(나중에 선수·감독이 될 때 그 이름이 따라간다). 빈 값 = 가족 코드(FAMILY01)로 되돌림."""
    conn = _conn(conn)
    m = _row(conn, "SELECT * FROM family_members WHERE id=?", (member_id,))
    if not m or m.get("is_player"):
        return False
    name = (name or "").strip()
    import database as _db
    if m.get("ai_player_id"):
        _db.set_ai_player_custom_name(int(m["ai_player_id"]), name, conn)
    elif m.get("manager_id"):
        _db.set_manager_custom_name(int(m["manager_id"]), name, conn)
    conn.execute("UPDATE family_members SET custom_name=? WHERE id=?", (name or None, member_id))
    conn.commit()
    return True