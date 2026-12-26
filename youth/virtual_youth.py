"""[2026-11-22 클럽 선수단 운영 개편 1단계] 가상 유스 + 공급원 공통 판정 — 이 파일 한 곳에서만 판정한다.

가상 유스 = 유스 구성 계획 대상 클럽(5대 리그 1~4부 · A등급 1~2부 · B등급 이하 1부) 중 실제 산하팀이 없는 클럽에
월드 생성 시점에 한 번 붙이는 "리그 밖 팀 행"(teams.classification_status='VIRTUAL_YOUTH', league_id=NULL,
parent_team_id=모구단, country_id=모구단 나라). 선수는 일반 ai_players 행이며 1군 인원·장부·리그·시장·경기·연봉에서
빠진다(경로별 포함·제외는 ④-a 기준 문서). 공급원은 구단당 하나 — 실제 산하팀이 있으면 산하팀, 없으면 가상 유스.

다른 모듈은 SQL 조건을 직접 쓰지 말고 아래 함수만 쓴다:
  · vids(c)                    가상 팀 id 집합(없으면 빈 집합 — 스위치 OFF 월드는 항상 빈 집합)
  · and_not_vp(c, col)         " AND {col} NOT IN (가상 팀)" — 가상 팀이 없으면 "" (SQL이 원본과 글자까지 같음)
  · where_not_vp(c, col)       " WHERE {col} NOT IN (가상 팀)" — 가상 팀이 없으면 ""
  · and_not_vt(c, alias)       teams 조회용 " AND {alias}classification_status != 'VIRTUAL_YOUTH'" — 없으면 ""
  · where_not_vt(c, alias)     teams 조회용 WHERE 버전
  · is_virtual(c, tid) / drop_rows(c, rows, key)  파이썬 쪽 거르기
"""
import collections
import random

import constants as _C

STATUS = "VIRTUAL_YOUTH"
K = 4                         # 가상 유스 풀 최대 인원(정기 입단은 부족분만)
MAX_AGE = 23                  # 승격 후보 최대 나이 — 24세 이상 미승격자는 정리
PROMO_LIMIT = 2               # 모구단별 연간 승격 한도(여름+겨울 합산, 공급원 종류 무관)
PROMO_TYPES = ("유스 승격(공급원)", "유스 승격(보충)")   # 한도에 세는 이적 기록 종류
BIG5 = ("잉글랜드", "스페인", "독일", "프랑스", "이탈리아")
NAME_SUFFIX = " 유스"
STATS = collections.Counter()  # 계측(측정 도구가 읽는다)
SAL_FLOOR_LOG = []   # [2026-11-22 S6] 승격 연봉 하한이 적용된 건(리그·OVR·계약) — ai_lifecycle._promotion_salary_floor

_SQL_VT = f"(SELECT id FROM teams WHERE classification_status='{STATUS}')"


def stage1():
    """1단계 묶음 스위치 — 공통 수요 장부 full 모드에서만."""
    return bool(getattr(_C, "CLUB_SUPPLY_V2", False)) and getattr(_C, "CLUB_LEDGER_MODE", "off") == "full"


def standalone():
    """[2026-11-26 VY_STANDALONE] C2 없이(기본 게임) 가상 유스를 쓰는 모드 — C2(stage1)가 켜져 있으면 기존 1단계 규칙이
    그대로라 이 모드는 꺼진 것으로 본다. stage1()에 묶인 C2 전용 동작(26명 상한·실제 유스팀 26명 맞추기 등)은 켜지 않는다."""
    return bool(getattr(_C, "VY_STANDALONE", False)) and not stage1()


def active():
    """가상 유스 풀 관리(월드 생성·입단·24세 정리)를 하는가 — 1단계(C2) 또는 단독 모드."""
    return stage1() or standalone()


def sa_limit(cname, grade):
    """[2026-11-26 신민용 확정] 단독 모드 유스팀 보유 범위 — S(SS 포함) 1~4부 · A 1~3부 · B 1~2부 · C 이하 1부."""
    g = (grade or "").upper()
    return 4 if g in ("SS", "S") else 3 if g == "A" else 2 if g == "B" else 1


def _cur(c):
    return c.cursor() if hasattr(c, "cursor") and not hasattr(c, "fetchone") else c


def vids(c):
    """가상 팀 id 집합. 행이 없으면 빈 frozenset."""
    try:
        return frozenset(r[0] for r in _cur(c).execute(
            "SELECT id FROM teams WHERE classification_status=?", (STATUS,)).fetchall())
    except Exception:
        return frozenset()


_FAST = {"key": None, "ids": frozenset()}


def vids_fast(c=None):
    """vids의 캐시판 — 팀 표의 (최대 id, 행 수)가 같으면 다시 읽지 않는다(신인 1명마다 부르는 경로용)."""
    if c is None:
        from database import get_conn
        c = get_conn()
    cur = _cur(c)
    try:
        key = tuple(cur.execute("SELECT MAX(id), COUNT(*) FROM teams").fetchone())
    except Exception:
        return frozenset()
    if key != _FAST["key"]:
        _FAST["key"], _FAST["ids"] = key, vids(cur)
    return _FAST["ids"]


def any_virtual(c):
    try:
        return _cur(c).execute("SELECT 1 FROM teams WHERE classification_status=? LIMIT 1", (STATUS,)).fetchone() is not None
    except Exception:
        return False


def and_not_vp(c, col):
    return f" AND {col} NOT IN {_SQL_VT}" if any_virtual(c) else ""


def where_not_vp(c, col):
    return f" WHERE {col} NOT IN {_SQL_VT}" if any_virtual(c) else ""


def and_not_vt(c, alias=""):
    return f" AND {alias}classification_status != '{STATUS}'" if any_virtual(c) else ""


def where_not_vt(c, alias=""):
    return f" WHERE {alias}classification_status != '{STATUS}'" if any_virtual(c) else ""


def team_cap_union_sql(c):
    """성장 상한(team_cap) 조회에 가상 팀 행을 붙이는 UNION — 열 순서 (tid, tier, cname, continent)."""
    if not any_virtual(c):
        return ""
    return (f" UNION ALL SELECT t.id AS tid, t.current_tier AS tier, cn.name AS cname, cn.continent AS continent "
            f"FROM teams t JOIN countries cn ON cn.id = t.country_id WHERE t.classification_status='{STATUS}'")


def tier_sql(alias_t="t", alias_l="l"):
    """국대 후보 부수: 리그 부수, 리그가 없는 가상 유스 팀이면 그 팀 부수(가상 리그 수준). 가상 팀이 없으면 l.tier 그대로."""
    return f"COALESCE({alias_l}.tier, CASE WHEN {alias_t}.classification_status='{STATUS}' THEN {alias_t}.current_tier END)"


_NT_JOIN = "JOIN leagues l ON t.league_id=l.id JOIN countries cn ON l.country_id=cn.id"
_NT_JOIN_V = "LEFT JOIN leagues l ON t.league_id=l.id JOIN countries cn ON cn.id = COALESCE(l.country_id, t.country_id)"


def nt_join(c=None):
    """국가대표 후보·명단 조회의 팀→리그→나라 조인. 가상 팀이 있으면 리그 없는 가상 유스 팀도 남기는 LEFT 조인
    (나라는 팀의 나라, 부수는 teams.current_tier = 가상 리그 수준). 가상 팀이 없으면 원래 글자 그대로."""
    if c is None:
        from database import get_conn
        c = get_conn()
    return _NT_JOIN_V if any_virtual(c) else _NT_JOIN


def is_virtual(c, tid, _v=None):
    return tid in (_v if _v is not None else vids(c))


def display_label(c, tid, age=None):
    """[2026-11-29 신설, 신민용 요청: "리버풀 유스 대신 리버풀 U-21처럼"] 가상 유스 팀의 화면 표시 이름 — "모구단 U-21"
    (또는 U-18). 가상 유스가 아니면 None(호출부는 원래 팀 이름 그대로).
      · 지금 유스(VY_GEN_V3 OFF): 한 풀(나이 VY_SA_AGE, 첼시 U-21형) → 항상 "U-21".
      · VY_GEN_V3 ON: 같은 유스팀 행 안을 나이로 나눈다 — 산하팀(B·C팀)이 있는 구단은 U-18만, 없는 구단은 18세 이하 U-18,
        19세 이상 U-21. age(그 시점 나이)를 모르면 None(원래 이름).
    팀 행 이름(teams.name)은 바꾸지 않는다 — 표시만."""
    if not tid:
        return None
    cur = _cur(c)
    try:
        r = cur.execute("SELECT t.classification_status, t.parent_team_id, p.name FROM teams t "
                        "LEFT JOIN teams p ON p.id = t.parent_team_id WHERE t.id=?", (tid,)).fetchone()
    except Exception:
        return None
    if not r or r[0] != STATUS or not r[2]:
        return None
    if not getattr(_C, "VY_GEN_V3", False):
        return f"{r[2]} U-21"
    try:
        has_aff = cur.execute("SELECT 1 FROM teams WHERE parent_team_id=? AND classification_status='AFFILIATE' "
                              "LIMIT 1", (r[1],)).fetchone() is not None
    except Exception:
        has_aff = False
    if has_aff:
        return f"{r[2]} U-18"
    if age is None:
        return None
    return f"{r[2]} {'U-18' if int(age) <= 18 else 'U-21'}"


def mil_virtual(c, tid):
    """[병역] tid가 가상 유스 팀이면 True(가상 팀이 없으면 항상 False — OFF 동일).
    입대: 계약·연봉 0을 유지한 채 복귀처 = 그 가상 팀(임대 형식), 빈자리 복제 없음(풀은 intake가 채운다).
    제대: 나이와 관계없이 그 가상 팀으로 복귀(연봉·계약 0) — 같은 오프시즌 뒤 24세 정리(cleanup)가
    24세 이상을 아카이브/삭제한다(기준 문서 3장: 제대 때 23세 이하면 풀 복귀, 24세 이상이면 24세 정리 규칙)."""
    return bool(tid) and tid in vids_fast(c)


def drop_rows(c, rows, key="team_id"):
    """rows(sqlite Row/dict/tuple 인덱스)에서 가상 팀 소속 행을 뺀다. 가상 팀이 없으면 그대로 반환."""
    v = vids(c)
    if not v:
        return rows
    if isinstance(key, int):
        return [r for r in rows if r[key] not in v]
    return [r for r in rows if r[key] not in v]


def parent_map(c):
    """{가상 팀 id: 모구단 id}"""
    try:
        return {int(a): int(b) for a, b in _cur(c).execute(
            "SELECT id, parent_team_id FROM teams WHERE classification_status=?", (STATUS,)).fetchall()}
    except Exception:
        return {}


def promo_counts(c, year):
    """{모구단 id: 그 해 공급원 승격 수} — 이적 기록에서 센다(여름·겨울 합산, 세이브에 남아 창구를 넘어 유지)."""
    out = collections.Counter()
    ph = ",".join("?" * len(PROMO_TYPES))
    try:
        for t, n in _cur(c).execute(
                f"SELECT to_team_id, COUNT(*) FROM ai_transfer_log WHERE year=? AND transfer_type IN ({ph}) "
                f"GROUP BY to_team_id", (year, *PROMO_TYPES)).fetchall():
            out[t] = n
    except Exception:
        pass
    return out


# ── 월드 생성 ────────────────────────────────────────────────────────────
def compute_targets(c):
    """유스 구성 계획 대상(5대 리그 1~4부 · A등급 1~2부 · B등급 이하 1부) 중 실제 산하팀이 없는 클럽.
    월드 생성 시점 기준. 반환 [(모구단 id, 이름, 포메이션, 부수, 나라 id, 나라, 대륙)]."""
    from constants import get_country_league_grade
    import military_service as _MS
    cur = _cur(c)
    mil = set(_MS.get_military_team_ids(cur.connection if hasattr(cur, "connection") else cur))
    has_aff = {r[0] for r in cur.execute(
        "SELECT DISTINCT parent_team_id FROM teams WHERE classification_status='AFFILIATE' "
        "AND parent_team_id IS NOT NULL").fetchall()}
    out = []
    gc = {}
    for tid, name, f, tier, cid, cname, cont, status in cur.execute(
            "SELECT t.id, t.name, t.formation, l.tier, cn.id, cn.name, cn.continent, t.classification_status "
            "FROM teams t JOIN leagues l ON t.league_id=l.id JOIN countries cn ON l.country_id=cn.id "
            "ORDER BY t.id").fetchall():
        # [2026-11-26 신민용 확정] 단독 모드에서는 B팀(산하팀)이 있는 클럽도 U-21을 둔다 — U-21 → B팀 → 1군 사다리.
        if status in ("AFFILIATE", STATUS) or tid in mil or (tid in has_aff and not standalone()):
            continue
        g = gc.get(cname)
        if g is None:
            g = gc[cname] = get_country_league_grade(cname)
        lim = sa_limit(cname, g) if standalone() else (4 if cname in BIG5 else (2 if g == "A" else 1))
        if (tier or 1) <= lim:
            out.append((tid, name, f, tier or 1, cid, cname, cont))
    return out


def drop_world(c):
    """이전 판의 가상 팀·선수를 지운다(새 게임). 반환 지운 팀 수."""
    cur = _cur(c)
    v = sorted(vids(cur))
    if not v:
        return 0
    ph = ",".join("?" * len(v))
    cur.execute(f"DELETE FROM ai_players WHERE team_id IN ({ph})", v)
    cur.execute(f"DELETE FROM teams WHERE id IN ({ph})", v)
    return len(v)


def _vtier_map(cur):
    return {cid: mx for cid, mx in cur.execute("SELECT country_id, MAX(tier) FROM leagues GROUP BY country_id").fetchall()}


def build_world(c, year):
    """새 월드: 대상 클럽마다 가상 팀 행 1개 + 선수 K명(필드만, 모구단 나라 국적, 계약·연봉 0). 반환 (팀 수, 선수 수)."""
    if not active():
        return 0, 0
    cur = _cur(c)
    drop_world(cur)
    targets = compute_targets(cur)
    vt_max = _vtier_map(cur)
    made = []
    for pid, name, f, tier, cid, cname, cont in targets:
        vtier = min(tier + 1, vt_max.get(cid) or tier)
        cur.execute("INSERT INTO teams(league_id, country_id, name, formation, current_tier, classification_status, "
                    "parent_team_id) VALUES(NULL,?,?,?,?,?,?)", (cid, name + NAME_SUFFIX, f, vtier, STATUS, pid))
        made.append((cur.lastrowid, pid, name, f, vtier, cname, cont))
    n = 0
    ctx = _gen_ctx(cur)
    if standalone():
        # [2026-11-26 VY_STANDALONE] 클럽마다 VY_SA_POOL명(생성 나이 VY_SA_AGE) — 첫 오프시즌부터 데뷔 후보(lty = 시작 연도 − 1)
        for vt, pid, name, f, vtier, cname, cont in made:
            n += _sa_fill(cur, ctx, vt, name, f, vtier, cname, cont, year, [], lty=year - 1, mode="world")
        if v3():
            _v3_project(cur, year, "world")
        STATS["world_teams"] = len(made)
        STATS["world_players"] = n
        return len(made), n
    for vt, pid, name, f, vtier, cname, cont in made:
        # 월드 생성 선수는 첫 오프시즌부터 승격 후보(last_transfer_year = 시작 연도 − 1). 정기 입단 선수는 그 해 창구 제외.
        n += _fill_pool(cur, ctx, vt, pid, name, f, vtier, cname, cont, year, [], lty=year - 1)
    if v2():
        n += _v2_world_extra(cur, ctx, made, year)
    STATS["world_teams"] = len(made)
    STATS["world_players"] = n
    return len(made), n


# ── [2026-11-25 VY_POOL_V2] 인원 상한 없는 풀 ─────────────────────────────
_SEQ = []


def v2():
    return stage1() and bool(getattr(_C, "VY_POOL_V2", False))


def _ratio():
    from squad import club_ledger as _CL
    r = dict(getattr(_C, "VY_POOL_V2_RATIO", {}) or {})
    return [(c, float(r.get(c, 0.0))) for c in _CL.FIELD]


def _seq():
    """목표 비율 순환표(100칸) — 앞에서부터 누적 생성 수가 목표 비율에 가장 가깝게(최대 잔여, 같으면 칸 순서). 난수 없음."""
    if not _SEQ:
        rr = _ratio()
        cnt = collections.Counter()
        for _ in range(100):
            n = sum(cnt.values()) + 1
            best = max(rr, key=lambda x: (x[1] * n - cnt[x[0]], -[c for c, _w in rr].index(x[0])))[0]
            _SEQ.append(best)
            cnt[best] += 1
    return _SEQ


def _phase(vt):
    import zlib
    return zlib.crc32(f"vyseq|{int(vt)}".encode("utf-8")) % len(_seq())


def v2_intake_cells(vt, year, n):
    """그 해 입단 n명의 칸 — 팀마다 다른 시작 위치에서 순환표를 차례로(연도마다 n칸씩 앞으로)."""
    from database import get_game_start_year
    s = _seq()
    k0 = _phase(vt) + (int(year) - int(get_game_start_year())) * n
    return [s[(k0 + j) % len(s)] for j in range(n)]


def _v2_world_extra(cur, ctx, made, year):
    """새 월드: 기존 K명 생성 뒤 VY_POOL_V2_WORLD명까지 — 전체 구성이 목표 비율에 가장 가깝게(같으면 팀별 순환 위치),
    별도 난수(팀 id 기반)로 만들고 전역 난수 상태는 되돌린다(가상 유스 밖 월드 생성 결과를 바꾸지 않게)."""
    from squad import club_ledger as _CL
    tgt = int(getattr(_C, "VY_POOL_V2_WORLD", 16))
    rr = _ratio()
    order = [c for c, _w in rr]
    st = random.getstate()
    n = 0
    try:
        for vt, pid, name, f, vtier, cname, cont in made:
            ros = [(a, b, o) for a, b, o in cur.execute(
                "SELECT id, position, ovr FROM ai_players WHERE team_id=? ORDER BY id", (vt,)).fetchall()]
            need = tgt - len(ros)
            if need <= 0:
                continue
            cnt = collections.Counter(_CL.cells_of(p, None)[0] for _i, p, _o in ros)
            ph = _phase(vt)
            cells = []
            for j in range(need):
                m = sum(cnt.values()) + 1
                gaps = {c: w * m - cnt[c] for c, w in rr}
                best = max(gaps.values())
                tied = [c for c in order if abs(gaps[c] - best) < 1e-9]
                c = tied[(ph + j) % len(tied)]
                cells.append(c)
                cnt[c] += 1
            import zlib
            random.seed(zlib.crc32(f"vyworld|{int(vt)}|{int(year)}".encode("utf-8")))
            n += _fill_cells(cur, ctx, vt, name, f, vtier, cname, cont, year, ros, cells, lty=year - 1)
        STATS["v2_world_extra"] += n
    finally:
        random.setstate(st)
    return n


def _gen_ctx(cur):
    import ai_lifecycle as _AL
    return {"names": _AL._build_name_cache(cur)}


def _pool_cells(formation, have_cells, k):
    """풀에 넣을 필드 칸 k개 — 모구단 포메이션 목표표(26명) 필드 비율에 가장 모자란 칸부터(같으면 칸 순서). 난수 없음."""
    from squad import club_ledger as _CL
    tg = _CL.table(formation, 26)
    field = [x for x in _CL.FIELD if tg.get(x, 0) > 0]
    tot = float(sum(tg[x] for x in field)) or 1.0
    cnt = collections.Counter(have_cells)
    out = []
    for _ in range(k):
        n = sum(cnt.values()) + 1
        best = max(field, key=lambda x: (tg[x] / tot - cnt[x] / n, -_CL.CELLS.index(x)))
        out.append(best)
        cnt[best] += 1
    return out


def _fill_pool(cur, ctx, vt, parent, pname, f, vtier, cname, cont, year, roster, lty=None):
    """가상 팀 vt를 K명까지 채운다(신인 생성 공식 _gen_topup_rows — 칸 고정·국적 모구단 나라·계약/연봉 0)."""
    from squad import club_ledger as _CL
    need = K - len(roster)
    if need <= 0:
        return 0
    have = [_CL.cells_of(p, None)[0] for _pid, p, _o in roster]
    cells = _pool_cells(f, [x for x in have if x], need)
    return _fill_cells(cur, ctx, vt, pname, f, vtier, cname, cont, year, roster, cells, lty)


def _fill_cells(cur, ctx, vt, pname, f, vtier, cname, cont, year, roster, cells, lty=None, ages=None):
    """정해진 칸 목록대로 가상 팀 vt에 선수를 만든다(_fill_pool 본문 — 칸 선택만 분리). 반환 생성 인원.
    ages: [2026-11-26 VY_STANDALONE] (최소, 최대) 생성 나이 — 주면 선수마다 그 범위에서 뽑아 생성 공식에 넘긴다."""
    import ai_lifecycle as _AL
    from constants import get_country_league_grade, COUNTRY_LEAGUE_OVR_OVERRIDE
    g = get_country_league_grade(cname)
    made = 0
    ros = list(roster)
    for cell in cells:
        rows = _AL._gen_topup_rows(cur, vt, vtier, cname, cont, pname, g, 1, {vt: ros}, ctx["names"], year,
                                   cname in COUNTRY_LEAGUE_OVR_OVERRIDE, foreign_ct0=999, src_tag="virtual_youth",
                                   formation=f, held_positions=[(p, None) for _i, p, _o in ros], force_cell=cell,
                                   age_override=(random.randint(*ages) if ages else None))
        if not rows:
            STATS["gen_fail"] += 1
            continue
        r = list(rows[0])
        if r[2] == "GK":          # 방어: 풀에는 GK를 두지 않는다
            STATS["gen_gk_skip"] += 1
            continue
        r[21] = cname             # nationality
        r[22] = cname             # true_nationality
        r[23] = 0                 # contract_end_year — 승격 전 계약 없음
        r[24] = year if lty is None else lty   # last_transfer_year
        r[27] = 0                 # salary — 승격 전 0
        nid = _AL._ledger_insert_row(cur, tuple(r))
        ros.append((nid, r[2], r[18]))
        made += 1
    return made


# ── 오프시즌 ────────────────────────────────────────────────────────────
def intake(c, year):
    """정기 입단: 가상 팀마다 K명까지(부족분만). 반환 생성 인원."""
    cur = _cur(c)
    v = parent_map(cur)
    if not v:
        return 0
    ph = ",".join("?" * len(v))
    roster = collections.defaultdict(list)
    for pid, tid, pos, ovr in cur.execute(
            f"SELECT id, team_id, position, ovr FROM ai_players WHERE team_id IN ({ph}) ORDER BY id", sorted(v)).fetchall():
        roster[tid].append((pid, pos, ovr))
    info = {r[0]: r for r in cur.execute(
        f"SELECT t.id, p.name, p.formation, t.current_tier, cn.name, cn.continent FROM teams t "
        f"JOIN teams p ON p.id = t.parent_team_id JOIN countries cn ON cn.id = t.country_id "
        f"WHERE t.id IN ({ph})", sorted(v)).fetchall()}
    ctx = _gen_ctx(cur)
    n = 0
    if v2():
        # [2026-11-25 VY_POOL_V2] 인원 상한·빈자리 보충 없이 해마다 고정 인원, 칸은 순환표
        k = int(getattr(_C, "VY_POOL_V2_INTAKE", 4))
        for vt in sorted(v):
            r = info.get(vt)
            if r is None:
                continue
            n += _fill_cells(cur, ctx, vt, r[1], r[2], r[3], r[4], r[5], year, roster[vt], v2_intake_cells(vt, year, k))
        STATS["intake"] += n
        STATS["v2_intake"] += n
        return n
    for vt in sorted(v):
        r = info.get(vt)
        if r is None or len(roster[vt]) >= K:
            continue
        n += _fill_pool(cur, ctx, vt, v[vt], r[1], r[2], r[3], r[4], r[5], year, roster[vt])
    STATS["intake"] += n
    return n


# 보존 판정 11가지(기준 문서 3장) — (테이블, 열)
_KEEP_TABLES = (("intl_squad", "player_id"), ("ai_nt_career", "player_id"), ("oly_squad_roles", "player_id"),
                ("oly_military_benefit", "player_id"), ("goal_events", "player_id"),
                ("hist.season_individual_awards", "player_id"), ("hist.ai_player_season_stats_by_comp", "player_id"),
                ("real_match_stats", "player_id"), ("ai_transfer_log", "player_id"),
                ("managers", "from_player_id"), ("injury_history", "player_id"),
                # [2026-12-01] 승부차기 통산(세계 기록실 역대 승부차기 표가 이 선수를 가리킨다)
                ("shootout_totals", "player_id"))
# 완전 삭제 때 같이 지우는 참조(기준 문서 2·3장)
_DEL_TABLES = (("ai_player_custom_names", "player_id"), ("ai_player_sub_positions", "player_id"),
               # [2026-11-25 SUB_POS_V2] 새 부포 표·생성 판정 완료 표(V2를 켠 적 없는 세이브엔 표가 없어 무동작)
               ("ai_player_sub_positions_v2", "player_id"), ("ai_player_sub_innate_done", "player_id"),
               ("intl_callup_pool", "player_id"), ("intl_callup_role_pool", "player_id"),
               ("oly_reserve_cut", "player_id"), ("ai_player_realstat_season", "player_id"),
               ("hist.ai_player_ovr_history", "player_id"), ("hist.ai_player_position_history", "player_id"),
               ("hist.ai_player_position_history_half", "player_id"), ("hist.ai_player_season_stats", "player_id"),
               ("hist.ai_player_season_team_stats", "player_id"))
# [2026-12-25] 유스 전용 선수는 이적 기록(유스↔유스)·부상 기록이 있어도 완전 삭제하므로 _purge에서 같이 지운다
_PURGE_EXTRA = (("ai_transfer_log", "player_id"), ("ai_transfer_log_archive", "player_id"),
                ("injury_history", "player_id"))


# ── [2026-12-25 신민용 요청: "유스만 하고 나가면 없어지는 걸로, 감독으로 태어날 이유도 없다"] 유스 전용 선수 ──────
# 유스 전용 = 가상 유스(U-18·U-21) 밖의 팀 기록이 한 번도 없는 선수(성인 팀 이적 기록·시즌 기록 없음). B·C팀은 성인 리그를
# 뛰므로 성인 경력이다. 화면에 남는 기록(국대·올림픽·수상·골 등)이 있거나 가족·이름 지어준 선수는 은퇴 기록으로는 남긴다.
_VISIBLE_SKIP = ("ai_transfer_log", "injury_history")


def adult_record_ids(cur, ids):
    """ids 중 성인 팀(가상 유스가 아닌 팀) 기록이 있는 선수."""
    v = vids(cur)
    ids, out = list(ids), set()
    for k in range(0, len(ids), 500):
        part = ids[k:k + 500]
        ph = ",".join("?" * len(part))
        for tbl, cols in (("ai_transfer_log", ("from_team_id", "to_team_id")),
                          ("ai_transfer_log_archive", ("from_team_id", "to_team_id")),
                          ("hist.ai_player_season_stats", ("team_id",)),
                          ("hist.ai_player_season_team_stats", ("team_id",))):
            try:
                for r in cur.execute(f"SELECT player_id, {', '.join(cols)} FROM {tbl} WHERE player_id IN ({ph})",
                                     part).fetchall():
                    if any(t and t > 0 and t not in v for t in tuple(r)[1:]):
                        out.add(r[0])
            except Exception:
                pass
    return out


def visible_record_ids(cur, ids):
    """유스 전용이어도 은퇴 기록으로 남길 선수 — 화면에 보이는 기록·가족·지정 이름."""
    ids, out = list(ids), set()
    for t, col in _KEEP_TABLES + (("ai_player_custom_names", "player_id"),):
        if t not in _VISIBLE_SKIP:
            out |= _ids_in(cur, t, col, ids)
    try:
        from family.core import family_player_ids
        out |= family_player_ids(cur) & set(ids)
    except Exception:
        pass
    return out


_YO_CACHE = {}


def youth_only_retired(c):
    """(은퇴 선수 중 유스 전용 전체, 그중 화면에서 숨길 사람, {마지막 소속이 유스인 은퇴 선수 id: 그 팀}) — 은퇴 표가
    바뀔 때만 다시 계산한다. 읽기 전용.
    전체는 감독·코치 후보에서 빼고, 숨길 사람(남길 사유 없음 — 이 규칙 전에 보관된 선수)은 검색·인구수에서 뺀다."""
    cur = _cur(c)
    try:
        import database as _db
        n = tuple(cur.execute("SELECT COUNT(*), MAX(rowid) FROM ai_players_retired").fetchone())
        key = (_db.DB_PATH, _db.get_world_salt(), n)
    except Exception:
        key = None
    if key is not None and _YO_CACHE.get("key") == key:
        return _YO_CACHE["val"]
    try:
        last = {r[0]: r[1] for r in cur.execute(
            "SELECT id, last_team_id FROM ai_players_retired WHERE last_team_id IN "
            "(SELECT id FROM teams WHERE classification_status=?)", (STATUS,)).fetchall()}
        ids = list(last)
    except Exception:
        return frozenset(), frozenset(), {}
    yo = set(ids) - adult_record_ids(cur, ids)
    val = (frozenset(yo), frozenset(yo - visible_record_ids(cur, sorted(yo))), last)
    if key is not None:
        _YO_CACHE.update(key=key, val=val)
    return val


def _ids_in(cur, table, col, ids):
    out = set()
    for k in range(0, len(ids), 500):
        part = ids[k:k + 500]
        ph = ",".join("?" * len(part))
        try:
            out.update(r[0] for r in cur.execute(f"SELECT DISTINCT {col} FROM {table} WHERE {col} IN ({ph})", part))
        except Exception:
            pass
    return out


# ── [2026-11-28 재설계, 신민용 확정 — V2 성인 진로 시장 보류(constants.VY_SA_CAREER_MKT)] ─────────────────────────
# 24세 정리 때 잠재 85+ 필드 유스만 지우지 않고 보류한다 → 1차 인원 보충은 보류 선수를 신인 대체 후보에서 빼고 돌고
# (youth_supply._Pool) → 그 뒤 youth_career.run이 남은 빈자리로 배치하고, 못 찾은 보류 선수를 바로 정리한다(hold_purge).
# 보류 목록은 한 오프시즌 안에서만 쓴다 — 오프시즌 시작(hold_reset)·진로 시장 끝·유스팀 폐쇄 직전에 비운다.
CAREER_POT_MIN = 85
_SA_HOLD = set()      # 이번 오프시즌 진로 시장 대상(보류 중인 24세 잠재 85+ 필드 유스) id


def career_hold_on():
    """진로 시장 보류를 쓰는가 — 스위치가 켜져 있고, 기본 게임 유스팀(단독 모드)이며, V3가 꺼져 있을 때만."""
    return bool(getattr(_C, "VY_SA_CAREER_MKT", False)) and standalone() and not v3()


def hold_ids():
    """보류 중인 선수 id 집합(읽기 전용으로 쓸 것)."""
    return _SA_HOLD


def hold_reset():
    """보류 목록 비우기 — 오프시즌 시작 때. 남은 선수는 다음 24세 정리가 기존 규칙대로 지운다."""
    _SA_HOLD.clear()


def hold_purge(c, year):
    """보류 선수 중 아직 유스팀에 남은 선수(진로 시장 미배치)를 기존 24세 정리와 같은 방식으로 지우고 보류 목록을 비운다.
    보류가 비어 있으면 아무것도 안 한다. 반환 (삭제, 아카이브)."""
    if not _SA_HOLD:
        return 0, 0
    cur = _cur(c)
    v = vids(cur)
    hold = sorted(_SA_HOLD)
    _SA_HOLD.clear()
    if not v:
        return 0, 0
    left = []
    for k in range(0, len(hold), 500):
        part = hold[k:k + 500]
        pp = ",".join("?" * len(part))
        left += [r[0] for r in cur.execute(f"SELECT id, team_id FROM ai_players WHERE id IN ({pp})", part).fetchall()
                 if r[1] in v]
    STATS["career_hold_purged"] += len(left)
    return _purge(cur, sorted(left), year)


def cleanup(c, year):
    """24세 이상 미승격 가상 유스 정리 — 보존 기록이 있으면 은퇴 아카이브, 없으면 참조까지 완전 삭제(한 SAVEPOINT).
    자유 이적 등록·대체 신인 없음. 반환 (삭제, 아카이브).
    [2026-11-28] 진로 시장 보류가 켜져 있으면(career_hold_on) 잠재 85+ 필드 유스는 지우지 않고 보류 목록에 넣는다."""
    cur = _cur(c)
    if getattr(_C, "VY_CAREER_MARKET_B", False):
        career_market_b(cur, year)   # [2026-12-15 진로 시장 B] 정리 전에 성인 팀 빈자리로 먼저 보낸다
    v = vids(cur)
    if not v:
        return 0, 0
    ph = ",".join("?" * len(v))
    rows = cur.execute(
        f"SELECT id, position, potential_ovr FROM ai_players WHERE team_id IN ({ph}) AND age > ? ORDER BY id",
        (*sorted(v), MAX_AGE)).fetchall()
    if career_hold_on():
        held = [r[0] for r in rows if r[1] != "GK" and (r[2] or 0) >= CAREER_POT_MIN]
        _SA_HOLD.update(held)
        STATS["career_hold"] += len(held)
        ids = [r[0] for r in rows if r[0] not in _SA_HOLD]
    else:
        ids = [r[0] for r in rows]
    return _purge(cur, ids, year)


# [2026-12-15 신민용 확정] 24세 유스 진로 시장 B — constants.VY_CAREER_MARKET_B 주석 참고. 난수를 쓰지 않는다.
_CMB_NEIGH = {"유럽": ("아시아", "아프리카"), "아프리카": ("아시아",), "아시아": ("유럽", "오세아니아"),
              "오세아니아": ("아시아",), "북미": ("남미",), "남미": ("북미",)}
CMB_STATS = collections.Counter()


def career_market_b(cur, year):
    """24세 이상 미승격 필드 유스(정리 대상)를 성인 리그 팀 빈자리로 배치. 반환: 배치 인원."""
    from collections import Counter, defaultdict
    from squad import club_ledger as CL
    from constants import get_country_league_grade, get_ovr_range
    from database import get_foreign_quota_range, is_roster_foreign
    from military_service import drop_military_teams
    from data.countries import COUNTRY_DATA
    from ai_lifecycle import _calc_ai_salary
    v = vids(cur)
    if not v:
        return 0
    ph = ",".join("?" * len(v))
    par = {r[0]: r[1] for r in cur.execute("SELECT id, parent_team_id FROM teams WHERE id IN (%s)" % ph,
                                           tuple(sorted(v))).fetchall()}
    # [2026-12-20] age는 이적 기록(player_age)용으로만 더 읽는다 — 정렬·배치 판정에는 쓰지 않는다.
    ys = cur.execute(f"SELECT id, team_id, ovr, position, sub_role, nationality, age FROM ai_players WHERE team_id IN ({ph}) "
                     "AND age > ? AND position != 'GK' ORDER BY ovr DESC, id", (*sorted(v), MAX_AGE)).fetchall()
    if not ys:
        return 0
    cont_of = {n: c for n, _f, c, _l, _r in COUNTRY_DATA}
    rows = cur.execute("SELECT t.id, t.name, t.formation, l.tier, cn.name, cn.continent, COALESCE(t.classification_status,'') "
                       "FROM teams t JOIN leagues l ON l.id=t.league_id JOIN countries cn ON cn.id=l.country_id").fetchall()
    rows = drop_military_teams(cur, rows, 0)
    # 사용자 감독 구단·내 선수 소속 구단은 목적지에서 뺀다(다른 유스 경로와 같은 원칙)
    skip = set()
    try:
        from squad import team_plan as _tp
        skip |= set(_tp.user_team_ids(getattr(cur, "connection", None)))
    except Exception:
        pass
    try:
        r = cur.execute("SELECT current_team_id FROM my_player WHERE id=1").fetchone()
        if r and r[0]:
            skip.add(r[0])
    except Exception:
        pass
    T = {}
    for tid, tname, f, tier, cn, cont, cls in rows:
        if cls == "AFFILIATE" or tid in skip:
            continue
        g = get_country_league_grade(cn)
        rg = get_ovr_range(g, tier, cn)
        if not rg:
            continue
        lo, hi = rg
        _q_lo, q_hi = get_foreign_quota_range(cn, cont, tier=tier)
        T[tid] = dict(name=tname, cn=cn, tier=tier, g=g, floor=lo, lo=lo - 3, hi=min(hi + 3, lo + 5),
                      tgt=CL.table(f or "4-4-2", 26), n=0, cell=Counter(), got=0, fq=0, quota=q_hi)
    for tid, pos, sub, nat in cur.execute("SELECT team_id, position, sub_role, nationality FROM ai_players"):
        t = T.get(tid)
        if t is None:
            continue
        t["n"] += 1
        t["cell"][CL.cells_of(pos, sub)[0]] += 1
        if nat and is_roster_foreign(nat, t["cn"]):
            t["fq"] += 1
    order = lambda lst: sorted(lst, key=lambda tid: (-T[tid]["hi"], tid))
    # [2026-12-21 성능 — 결과 동일] 이미 26명인 팀은 이 함수 안에서 인원이 줄지 않으므로(늘기만 한다) ok()를 절대
    # 통과하지 못한다 — 처음부터 탐색 목록에서 뺀다. 남은 팀의 순서는 그대로라 고르는 팀도 그대로다.
    by_cn = defaultdict(list)
    for tid, t in T.items():
        if t["n"] < 26:
            by_cn[t["cn"]].append(tid)
    by_cn = {k: order(x) for k, x in by_cn.items()}
    allt = order([tid for tid, t in T.items() if t["n"] < 26])
    # [2026-12-21 성능 — 결과 동일] 해외 탐색 3단계 목록은 선수의 대륙(hc)만으로 정해진다(allt·팀 나라는 함수 안에서
    # 바뀌지 않음) — 예전엔 선수마다 전 세계 팀을 세 번 훑어 새로 만들었다. 대륙별로 한 번만 만든다.
    _stage_cache = {}
    _EMPTY = []
    # [2026-12-21 성능 — 결과 동일] ok()는 t["lo"] <= ovr <= t["hi"]를 요구한다. t["lo"] = 리그 하한−3, t["hi"] =
    # min(상한+3, 리그 하한+5) ≤ t["lo"]+8 이라, t["hi"]가 ovr+8보다 크면 t["lo"] > ovr로 반드시 떨어지고 t["hi"] < ovr
    # 이면 당연히 떨어진다. 목록은 (-hi, id) 순이므로 t["hi"]가 [ovr, ovr+8]인 연속 구간만 훑어도 처음 통과하는 팀이
    # 같다(구간 밖 팀은 ok()가 늘 거짓, ok·qok는 부수 효과 없음).
    import bisect as _bs
    _keys = {}
    _BAND = 8   # = (리그 하한+5) − (리그 하한−3)

    def _band(lst, o):
        k = _keys.get(id(lst))
        if k is None:
            k = _keys[id(lst)] = (lst, [-T[x]["hi"] for x in lst])
        k = k[1]
        return lst[_bs.bisect_left(k, -(o + _BAND)):_bs.bisect_right(k, -o)]
    upd = []
    logs = []   # [2026-12-20] 이적 기록 — 아래 함수 끝 주석 참고
    for pid, vt, ovr, pos, sub, nat, age in ys:
        cell = CL.cells_of(pos, sub)[0]
        ptid = par.get(vt)

        def ok(tid):
            t = T[tid]
            return (tid != ptid and t["lo"] <= ovr <= t["hi"] and t["n"] < 26 and t["got"] < 2
                    and t["cell"][cell] < t["tgt"].get(cell, 0))

        def qok(tid):
            t = T[tid]
            if ovr < t["floor"]:   # 해외는 목적지 리그 하한 이상
                return False
            return not (t["quota"] is not None and is_roster_foreign(nat, t["cn"]) and t["fq"] + 1 > t["quota"])

        dst = next((tid for tid in _band(by_cn.get(nat, _EMPTY), ovr) if ok(tid)), None)
        dom = dst is not None
        if dst is None:
            hc = cont_of.get(nat, "")
            stages = _stage_cache.get(hc)
            if stages is None:
                nb = _CMB_NEIGH.get(hc, ())
                stages = _stage_cache[hc] = (
                    [x for x in allt if cont_of.get(T[x]["cn"]) == hc],
                    [x for x in allt if cont_of.get(T[x]["cn"]) in nb],
                    [x for x in allt if cont_of.get(T[x]["cn"]) != hc and cont_of.get(T[x]["cn"]) not in nb])
            for st in stages:
                for tid in _band(st, ovr):
                    if T[tid]["cn"] == nat or not ok(tid) or not qok(tid):
                        continue
                    dst = tid
                    break
                if dst is not None:
                    break
        if dst is None:
            CMB_STATS["unplaced"] += 1
            continue
        t = T[dst]
        t["n"] += 1
        t["cell"][cell] += 1
        t["got"] += 1
        if not dom and is_roster_foreign(nat, t["cn"]):
            t["fq"] += 1
        sal = _calc_ai_salary(t["g"], t["tier"], ovr, t["cn"], t["name"], dst, year)
        upd.append((dst, year + 2, year, sal, pid))
        logs.append((pid, pos, age or 0, ovr, vt, dst, sal, year + 2))
        CMB_STATS["placed_dom" if dom else "placed_abroad"] += 1
    if upd:
        cur.executemany("UPDATE ai_players SET team_id=?, contract_end_year=?, last_transfer_year=?, salary=?, "
                        "on_loan_from_team_id=0 WHERE id=?", upd)
        _cmb_log(cur, year, logs)
    return len(upd)


# [2026-12-20 버그수정, 신민용 리포트: "역할도 안 뜨고 연도 눌러도 아무것도 안 뜬다"(다비트 시몬스프치)] 진로 시장 B는
# 소속만 바꾸고 이적 기록을 남기지 않았다 — 유스에서 나가는 다른 경로(유스 승격·외부 데뷔·콜업·진로 시장)는 전부 남긴다.
# 선수 검색 연도표(world_browser.get_ai_player_team_timeline)는 이적 기록으로 그 해 소속을 되짚으므로, 기록이 없으면
# 유스 기간(역할·경기 기록 없음)이 다음 기록의 "보낸 팀"(= 진로 시장 B로 간 성인 팀) 1군 기간처럼 보이고 그 팀 성적까지 붙었다.
# 보낸 팀 = 가상 유스 팀, 받는 팀 = 새 팀, 오프시즌 기록(is_mid_season=0, 화면은 다음 해부터 새 팀). 이적료 0.
# 기록 종류는 따로 둔다 — "유스 외부 데뷔"를 그대로 쓰면 그 종류를 세는 게임 로직(youth_reform.fresh_ids 조기 은퇴 보호 등)
# 이 진로 시장 B 선수까지 세게 되어 결과가 바뀐다. 이 종류를 읽는 게임 로직은 없다(기록·표시 전용).
CMB_TYPE = "유스 진로 이적"


def _cmb_log(cur, year, logs):
    """진로 시장 B 배치 기록 — logs: [(선수 id, 포지션, 나이, OVR, 유스 팀, 새 팀, 연봉, 계약 만료)]."""
    if not logs:
        return
    try:
        _cs = cur.execute("SELECT current_season FROM season_state WHERE id=1").fetchone()
        season = _cs[0] if _cs else 0
    except Exception:
        season = 0
    cur.executemany(
        """INSERT INTO ai_transfer_log(
            season, year, player_id, player_name, player_position, player_age, player_ovr,
            from_team_id, to_team_id, from_team_prestige, to_team_prestige,
            from_team_avg_ovr, to_team_avg_ovr, transfer_type, is_mid_season, player_role,
            fee, is_loan, loan_return_year, salary, contract_end_year)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        [(season, year, pid, "", pos, age, ovr, vt, dst, 0, 0, 0.0, 0.0, CMB_TYPE, 0, "", 0, 0, 0, sal, cend)
         for pid, pos, age, ovr, vt, dst, sal, cend in logs])


# ── [2026-12-20 유스 우선 공급 9-B — 실험 복사본] 19~23세 매년 진로 배치 ─────────────────────────────────────────
# constants.VY_9B_PLACE(기본 끔)일 때만. 오프시즌 인원 보충(2차)·전 세계 외국인 정원 보정 뒤, exit95 앞에서 한 번.
# 신인 자리 대체는 "자리가 생길 때"만 유스를 쓰므로, 자리가 없어도 정원에 여유가 있는 팀으로 유스팀 19~23세 필드 선수를
# 배치한다. 순서: 자기 구단 B·C팀(최소 인원 미달 팀 먼저, 그다음 높은 리그 순) → 국내 → 같은 대륙 → 인접 대륙 → 세계.
# 목적지 조건(진로 시장 B와 같은 틀, OVR 범위만 신인 자리 대체와 같은 보정):
#   · 하한 = virtual_youth._v3_floor(보정 리그 하한) − 3, S·SS급 1부는 min(그 값, VY_ENTRY_LO_CAP) — 신인 자리 대체와 같은 입구
#   · 상한 = min(보정 리그 상한 + 3, 보정 리그 하한 + 5) — 진로 시장 B 공식(보정값으로)
#   · 정원: 그 팀 등급 최대 인원(_squad_min_max, 최대 26) − VY_9B_HEADROOM 미만(한 자리 여유) / 포메이션 목표 칸 미달 / 팀당 시즌 2명
#   · 해외: OVR ≥ 목적지 보정 리그 하한, 외국인 정원 / 잠재력 상한 없음 / 모구단 1군·다른 구단 B·C팀·군팀·사용자 구단 제외
# 이동: 계약 연도 +2, 연봉 _calc_ai_salary, last_transfer_year = 올해(같은 오프시즌 다른 경로에서 빠짐), 임대 해제,
# 이적 기록은 진로 시장 B와 같은 종류("유스 진로 이적")로 남긴다(선수 검색 연도표용 — 이 종류를 읽는 게임 로직 없음).
# 난수를 쓰지 않는다. 반환: 배치 목록 [(선수 id, 유스팀, 목적지, 단계, OVR, 잠재력, 나이)] — 계측용.
CMB9_STATS = collections.Counter()


def career_place_9b(cur, year):
    from collections import Counter, defaultdict
    from squad import club_ledger as CL
    from constants import get_country_league_grade, get_ovr_range
    from database import get_foreign_quota_range, is_roster_foreign
    from military_service import drop_military_teams
    from data.countries import COUNTRY_DATA
    from ai_lifecycle import _calc_ai_salary, _squad_min_max
    v = vids(cur)
    if not v:
        return []
    a_lo, a_hi = getattr(_C, "VY_9B_AGES", (19, 23))
    cap = getattr(_C, "VY_ENTRY_LO_CAP", None) or {}
    room = int(getattr(_C, "VY_9B_HEADROOM", 1))   # [2026-12-20] 최대 인원 − room명까지만 채운다(한 자리 여유)
    ph = ",".join("?" * len(v))
    par = {r[0]: r[1] for r in cur.execute("SELECT id, parent_team_id FROM teams WHERE id IN (%s)" % ph,
                                           tuple(sorted(v))).fetchall()}
    ys = cur.execute(f"SELECT id, team_id, ovr, position, sub_role, nationality, potential_ovr, age FROM ai_players "
                     f"WHERE team_id IN ({ph}) AND age BETWEEN ? AND ? AND position != 'GK' AND ovr IS NOT NULL "
                     "AND COALESCE(on_loan_from_team_id, 0) = 0 AND COALESCE(last_transfer_year, 0) != ? "
                     "ORDER BY ovr DESC, id", (*sorted(v), a_lo, a_hi, year)).fetchall()
    if not ys:
        return []
    cont_of = {n: c for n, _f, c, _l, _r in COUNTRY_DATA}
    rows = cur.execute("SELECT t.id, t.name, t.formation, l.tier, cn.name, cn.continent, COALESCE(t.classification_status,''), "
                       "t.parent_team_id FROM teams t JOIN leagues l ON l.id=t.league_id "
                       "JOIN countries cn ON cn.id=l.country_id").fetchall()
    rows = drop_military_teams(cur, rows, 0)
    skip = set()
    try:
        from squad import team_plan as _tp
        skip |= set(_tp.user_team_ids(getattr(cur, "connection", None)))
    except Exception:
        pass
    try:
        r = cur.execute("SELECT current_team_id FROM my_player WHERE id=1").fetchone()
        if r and r[0]:
            skip.add(r[0])
    except Exception:
        pass
    T = {}
    aff_of = defaultdict(list)
    for tid, tname, f, tier, cn, cont, cls, ptid in rows:
        if tid in skip or cls == "VIRTUAL_YOUTH":
            continue
        g = get_country_league_grade(cn)
        rg = get_ovr_range(g, tier, cn)
        fl = _v3_floor(cn, cont, tier)
        if not rg or fl is None:
            continue
        ceil = int(rg[1] + (0 if cn in _C.COUNTRY_LEAGUE_OVR_OVERRIDE else
                            round(_C.CONTINENT_OVR_BONUS.get(cont, 0) + _C.COUNTRY_OVR_ADJ.get(cn, 0))))
        lo = fl - 3
        if (tier or 1) == 1 and g in cap:
            lo = min(lo, int(cap[g]))
        smin, smax = _squad_min_max(g, tier)
        _q_lo, q_hi = get_foreign_quota_range(cn, cont, tier=tier)
        T[tid] = dict(name=tname, cn=cn, tier=tier, g=g, floor=fl, lo=lo, hi=min(ceil + 3, fl + 5),
                      smin=smin, smax=min(26, smax), aff=(cls == "AFFILIATE"),
                      tgt=CL.table(f or "4-4-2", 26), n=0, cell=Counter(), got=0, fq=0, quota=q_hi)
        if cls == "AFFILIATE" and ptid:
            aff_of[ptid].append(tid)
    for tid, pos, sub, nat in cur.execute("SELECT team_id, position, sub_role, nationality FROM ai_players"):
        t = T.get(tid)
        if t is None:
            continue
        t["n"] += 1
        t["cell"][CL.cells_of(pos, sub)[0]] += 1
        if nat and is_roster_foreign(nat, t["cn"]):
            t["fq"] += 1
    adult = [tid for tid in T if not T[tid]["aff"]]
    order = lambda lst: sorted(lst, key=lambda tid: (-T[tid]["hi"], tid))
    by_cn = defaultdict(list)
    for tid in adult:
        by_cn[T[tid]["cn"]].append(tid)
    by_cn = {k: order(x) for k, x in by_cn.items()}
    allt = order(adult)
    upd, out = [], []
    logs9 = []   # 이적 기록 — 진로 시장 B와 같은 종류(CMB_TYPE "유스 진로 이적", 기록·표시 전용)
    # [2026-12-20 속도 최적화 — 결과 동일] (1) 대륙별 단계 목록(같은 대륙·인접·그 밖)을 선수마다 새로 만들지 않고 한 번만 만든다.
    # (2) 실패 기억: 탐색 중 팀 상태(인원·칸·받은 수·외국인 수)는 늘기만 하므로 한 번 못 받은 팀은 이번 호출에서 다시 받지
    # 못한다. 같은 (OVR, 포메이션 칸, 국적) 선수가 국내·해외 탐색에서 실패하면, 그 뒤 같은 키 선수에게 남는 후보는 앞선
    # 실패 선수들의 모구단 1군(그 선수에게만 제외됐던 팀) 뿐이다 — 그 팀들만 원래 순서로 다시 확인한다.
    stage_cache = {}

    def _stages(hc, ovr_):
        # (3) OVR 창 미리 거르기: ok()는 리그 OVR 창(lo~hi) 밖 팀을 늘 거절하므로, 창 안 팀만 남긴 목록(순서 그대로)을 쓴다
        v_ = stage_cache.get((hc, ovr_))
        if v_ is None:
            nb_ = _CMB_NEIGH.get(hc, ())
            w_ = [x for x in allt if T[x]["lo"] <= ovr_ <= T[x]["hi"]]
            v_ = stage_cache[(hc, ovr_)] = (("continent", [x for x in w_ if cont_of.get(T[x]["cn"]) == hc]),
                                            ("neighbor", [x for x in w_ if cont_of.get(T[x]["cn"]) in nb_]),
                                            ("world", [x for x in w_ if cont_of.get(T[x]["cn"]) != hc and cont_of.get(T[x]["cn"]) not in nb_]))
        return v_

    dom_cache = {}

    def _dom(nat_, ovr_):
        v_ = dom_cache.get((nat_, ovr_))
        if v_ is None:
            v_ = dom_cache[(nat_, ovr_)] = [x for x in by_cn.get(nat_, []) if T[x]["lo"] <= ovr_ <= T[x]["hi"]]
        return v_

    alive = {}       # [2026-12-24 성능] (목록, 칸) → 아직 그 칸을 받을 수 있는 팀(순서 그대로)

    def _first(k_, lst, cell_, pred):
        """lst에서 순서대로 처음 받아 주는 팀(없으면 None). 팀 상태(인원·받은 수·칸)는 늘기만 하므로 이 칸을 못 받게 된 팀은
        다시 받지 못한다 — 지나가며 목록에서 뺀다(순서 그대로)."""
        a_ = alive.get((k_, cell_), lst)
        keep = []
        for i, x in enumerate(a_):
            t = T[x]
            if t["got"] >= 2 or t["n"] >= t["smax"] - room or t["cell"][cell_] >= t["tgt"].get(cell_, 0):
                continue
            if pred(x):
                if len(keep) != i:
                    alive[(k_, cell_)] = keep + a_[i:]
                return x
            keep.append(x)
        alive[(k_, cell_)] = keep
        return None

    fail_memo = {}   # (ovr, 칸, 국적) → 아직 받을 수 있을지도 모르는 팀(앞선 실패 선수들의 모구단 1군) 집합
    for pid, vt, ovr, pos, sub, nat, pot, age in ys:
        cell = CL.cells_of(pos, sub)[0]
        ptid = par.get(vt)

        def ok(tid):
            t = T[tid]
            return (tid != ptid and t["lo"] <= ovr <= t["hi"] and t["n"] < t["smax"] - room and t["got"] < 2
                    and t["cell"][cell] < t["tgt"].get(cell, 0))

        def qok(tid):
            t = T[tid]
            if not (nat and is_roster_foreign(nat, t["cn"])):
                return True
            if ovr < t["floor"]:   # 해외는 목적지 리그 하한 이상
                return False
            return not (t["quota"] is not None and t["fq"] + 1 > t["quota"])

        dst, stage = None, None
        own = sorted(aff_of.get(ptid, ()), key=lambda tid: (T[tid]["n"] >= T[tid]["smin"], -T[tid]["hi"], tid))
        for tid in own:
            if ok(tid) and qok(tid):
                dst, stage = tid, "own_bc"
                break
        if dst is None:
            key = (ovr, cell, nat)
            hc = cont_of.get(nat, "")
            cand = fail_memo.get(key)
            if cand is None:
                dst = _first(("domestic", nat, ovr), _dom(nat, ovr), cell, lambda x: x != ptid)
                stage = "domestic" if dst is not None else None
                if dst is None:
                    for name_, st in _stages(hc, ovr):
                        dst = _first((name_, hc, ovr), st, cell, lambda x: x != ptid and T[x]["cn"] != nat and qok(x))
                        if dst is not None:
                            stage = name_
                            break
                if dst is None:
                    fail_memo[key] = {ptid} if ptid is not None else set()
            else:
                # 원래 탐색 순서(국내 목록 → 같은 대륙 → 인접 → 그 밖, 각 목록은 상한 높은 순 → 팀 id)대로 후보만 확인
                if cand:
                    for tid in _dom(nat, ovr):
                        if tid in cand and ok(tid):
                            dst, stage = tid, "domestic"
                            break
                    if dst is None:
                        for name_, st in _stages(hc, ovr):
                            for tid in st:
                                if tid not in cand or T[tid]["cn"] == nat or not ok(tid) or not qok(tid):
                                    continue
                                dst, stage = tid, name_
                                break
                            if dst is not None:
                                break
                if dst is None:
                    fail_memo[key] = cand & ({ptid} if ptid is not None else set())
        if dst is None:
            CMB9_STATS["unplaced"] += 1
            continue
        t = T[dst]
        t["n"] += 1
        t["cell"][cell] += 1
        t["got"] += 1
        if nat and is_roster_foreign(nat, t["cn"]):
            t["fq"] += 1
        sal = _calc_ai_salary(t["g"], t["tier"], ovr, t["cn"], t["name"], dst, year)
        upd.append((dst, year + 2, year, sal, pid))
        out.append((pid, vt, dst, stage, ovr, pot, age))
        logs9.append((pid, pos, age or 0, ovr, vt, dst, sal, year + 2))
        CMB9_STATS[f"placed_{stage}"] += 1
    if upd:
        cur.executemany("UPDATE ai_players SET team_id=?, contract_end_year=?, last_transfer_year=?, salary=?, "
                        "on_loan_from_team_id=0 WHERE id=?", upd)
        _cmb_log(cur, year, logs9)
    return out


def _purge(cur, ids, year):
    """[2026-11-26 cleanup에서 분리] 유스 선수 정리 — 보존 기록이 있으면 은퇴 아카이브, 없으면 참조까지 완전 삭제
    (한 SAVEPOINT). 24세 정리와 단독 모드 유스팀 폐쇄가 같이 쓴다. 반환 (삭제, 아카이브)."""
    if not ids:
        return 0, 0
    # [2026-12-22 신민용 요청] 유스에서 정리되는 가족 선수는 성인 팀으로 — 자리를 내준 성인 선수는 유스 정리(참조 삭제)가 아니라 은퇴 기록으로
    import ai_lifecycle as _AL_f
    _cut = _AL_f._fam_rescue(cur, ids, year)
    if set(_cut) != set(ids):
        _vic = sorted(set(_cut) - set(ids))
        _AL_f._archive_forced_out_players(cur, _vic, year)
        cur.executemany("DELETE FROM ai_players WHERE id=?", [(i,) for i in _vic])
        ids = [i for i in ids if i in set(_cut)]
        if not ids:
            return 0, 0
    try:
        from database import history_sync_for_read
        history_sync_for_read()
    except Exception:
        pass
    keep = set()
    for t, col in _KEEP_TABLES:
        hit = _ids_in(cur, t, col, ids)
        if hit:
            STATS[f"archive_reason|{t}"] += len(hit)
        keep |= hit
    # [2026-12-25] 유스 전용 선수는 남길 사유(화면 기록·가족·지정 이름)가 있을 때만 은퇴 기록으로, 아니면 완전 삭제
    keep = (keep - (set(ids) - adult_record_ids(cur, ids))) | visible_record_ids(cur, ids)
    arch = [i for i in ids if i in keep]
    dele = [i for i in ids if i not in keep]
    cur.execute("SAVEPOINT vy_cleanup")
    try:
        if arch:
            import ai_lifecycle as _AL
            _AL._archive_forced_out_players(cur, arch, year)
        for k in range(0, len(dele), 500):
            part = dele[k:k + 500]
            pp = ",".join("?" * len(part))
            from records import past_records as _past
            _past.stash_delete(cur, part)      # [2026-12-25] 보관표는 기록 DB에 있다 — 저장 전에 꺼지면 되살릴 사본
            for t, col in _DEL_TABLES + _PURGE_EXTRA:
                try:
                    n0 = cur.execute(f"DELETE FROM {t} WHERE {col} IN ({pp})", part).rowcount
                    if n0 and n0 > 0:
                        STATS[f"del_ref|{t}"] += n0
                except Exception:
                    pass
        for k in range(0, len(ids), 500):
            part = ids[k:k + 500]
            pp = ",".join("?" * len(part))
            cur.execute(f"DELETE FROM ai_players WHERE id IN ({pp})", part)
        cur.execute("RELEASE vy_cleanup")
    except Exception:
        cur.execute("ROLLBACK TO vy_cleanup")
        cur.execute("RELEASE vy_cleanup")
        raise
    STATS["deleted"] += len(dele)
    STATS["archived"] += len(arch)
    return len(dele), len(arch)



# ── [2026-11-26 VY_STANDALONE] 기본 게임(C2 끔) 유스팀 — 보유 자격 재평가·입단·폐쇄 ─────────────────────────────
# 상태 표 vy_grace(vt_id, since_year, closed): 자격을 잃은 해(since_year)부터 유예, VY_SA_GRACE시즌이 지나도 못 되찾으면
# 폐쇄(closed=1 — 팀 행은 classification_status 그대로 두어 모든 "가상 유스 제외" 조회가 계속 이 팀을 빼게 하고, 기록 화면의
# "모구단 U-21" 표시도 유지). 자격을 되찾으면 유예 취소(행 삭제), 폐쇄된 팀이면 다시 열어 VY_SA_POOL명을 채운다.
_SA_CLOSING = set()   # 이번 오프시즌 끝에 닫을 유스팀(재평가가 정하고 sa_close가 닫는다 — 그 사이 신인 공급은 계속 쓴다)


def _sa_table(cur):
    cur.execute("CREATE TABLE IF NOT EXISTS vy_grace(vt_id INTEGER PRIMARY KEY, since_year INTEGER NOT NULL, "
                "closed INTEGER NOT NULL DEFAULT 0)")


def _sa_state(cur):
    """{유스팀 id: (since_year, closed)}"""
    _sa_table(cur)
    return {int(a): (int(b), int(cl)) for a, b, cl in cur.execute("SELECT vt_id, since_year, closed FROM vy_grace")}


def sa_closed(c):
    """폐쇄된 유스팀 id 집합(단독 모드)."""
    try:
        return {v for v, (_s, cl) in _sa_state(_cur(c)).items() if cl}
    except Exception:
        return set()


def _sa_fill(cur, ctx, vt, pname, f, vtier, cname, cont, year, roster, lty=None, mode="intake"):
    """유스팀 vt를 VY_SA_POOL명까지 채운다 — 칸은 모구단 포메이션 목표 비율에 가장 모자란 칸부터, 나이 VY_SA_AGE.
    mode: "intake"(정기 입단) / "world"(월드 생성) / "create"(새로 만들거나 다시 연 유스팀) — VY_GEN_V3에서만 쓴다."""
    if v3():
        return _v3_fill(cur, ctx, vt, pname, f, vtier, cname, cont, year, roster, lty, mode)
    from squad import club_ledger as _CL
    need = int(getattr(_C, "VY_SA_POOL", 20)) - len(roster)
    if need <= 0:
        return 0
    have = [_CL.cells_of(p, None)[0] for _pid, p, _o in roster]
    cells = _pool_cells(f, [x for x in have if x], need)
    return _fill_cells(cur, ctx, vt, pname, f, vtier, cname, cont, year, roster, cells, lty,
                       ages=tuple(getattr(_C, "VY_SA_AGE", (15, 21))))


def sa_reeval(c, year, only=None):
    """오프시즌 시작 — 보유 자격 재평가. 새 자격 → 바로 생성(또는 폐쇄 팀 재개) 후 VY_SA_POOL명, 자격 상실 → 유예 시작,
    유예 VY_SA_GRACE시즌 경과 → 이번 오프시즌 끝에 폐쇄 예약, 자격 회복 → 유예 취소. 열린 유스팀의 가상 부수(current_tier)는
    모구단 현재 부수 + 1로 맞춘다. 반환 집계 dict.
    only: [2026-12-23 구단 창설] 이 모구단들의 새 유스팀만 만든다(오프시즌 끝에 막 참가한 구단 — 다른 팀은 건드리지 않는다)."""
    res = collections.Counter()
    if not standalone():
        return dict(res)
    cur = _cur(c)
    st = _sa_state(cur)
    grace_n = int(getattr(_C, "VY_SA_GRACE", 2))
    elig = {t[0]: t for t in compute_targets(cur)}
    pm = parent_map(cur)
    open_by_parent, closed_by_parent = {}, {}
    for vt, par in pm.items():
        (closed_by_parent if st.get(vt, (0, 0))[1] else open_by_parent)[par] = vt
    vt_max = _vtier_map(cur)
    if only is not None:
        elig = {k: v for k, v in elig.items() if k in only}
    else:
        _SA_CLOSING.clear()
    for par, vt in sorted(open_by_parent.items()) if only is None else ():
        if par in elig:
            if vt in st:
                cur.execute("DELETE FROM vy_grace WHERE vt_id=?", (vt,))
                res["grace_cancel"] += 1
            _pid, _n, _f, tier, cid, _cn, _co = elig[par]
            cur.execute("UPDATE teams SET current_tier=? WHERE id=?", (min(tier + 1, vt_max.get(cid) or tier), vt))
        elif vt not in st:
            cur.execute("INSERT INTO vy_grace(vt_id, since_year, closed) VALUES(?,?,0)", (vt, year))
            res["grace_start"] += 1
        elif year - st[vt][0] >= grace_n:
            _SA_CLOSING.add(vt)
            res["closing"] += 1
        else:
            res["grace_keep"] += 1
    ctx = None
    for par, (pid, name, f, tier, cid, cname, cont) in sorted(elig.items()):
        if par in open_by_parent:
            continue
        vtier = min(tier + 1, vt_max.get(cid) or tier)
        if par in closed_by_parent:
            vt = closed_by_parent[par]
            cur.execute("UPDATE teams SET formation=?, current_tier=? WHERE id=?", (f, vtier, vt))
            cur.execute("DELETE FROM vy_grace WHERE vt_id=?", (vt,))
            res["reopen"] += 1
        else:
            cur.execute("INSERT INTO teams(league_id, country_id, name, formation, current_tier, classification_status, "
                        "parent_team_id) VALUES(NULL,?,?,?,?,?,?)", (cid, name + NAME_SUFFIX, f, vtier, STATUS, pid))
            vt = cur.lastrowid
            res["create"] += 1
        if ctx is None:
            ctx = _gen_ctx(cur)
        # 이번에 생긴 유스는 이번 창구에서는 데뷔하지 않는다(정기 입단과 같은 기준 — last_transfer_year = 올해)
        res["create_players"] += _sa_fill(cur, ctx, vt, name, f, vtier, cname, cont, year, [], lty=year, mode="create")
    if v3():
        _v3_project(cur, year, "create")
    _FAST["key"] = None
    for k, v in res.items():
        STATS[f"sa_{k}"] += v
    return dict(res)


def sa_close(c, year):
    """오프시즌 끝 — 재평가가 폐쇄 예약한 유스팀을 닫는다(남은 선수 정리, 팀 행은 남김). 반환 (팀 수, 삭제, 아카이브)."""
    if not standalone() or not _SA_CLOSING:
        _SA_CLOSING.clear()
        return 0, 0, 0
    cur = _cur(c)
    _sa_table(cur)
    vts = sorted(_SA_CLOSING)
    ph = ",".join("?" * len(vts))
    ids = [r[0] for r in cur.execute(f"SELECT id FROM ai_players WHERE team_id IN ({ph}) ORDER BY id", vts).fetchall()]
    d, a = _purge(cur, ids, year)
    cur.executemany("UPDATE vy_grace SET closed=1 WHERE vt_id=?", [(v,) for v in vts])
    _SA_CLOSING.clear()
    STATS["sa_closed"] += len(vts)
    return len(vts), d, a


def sa_intake(c, year):
    """오프시즌 끝 — 유예·폐쇄 중이 아닌 유스팀을 VY_SA_POOL명까지 채운다(생성 나이 VY_SA_AGE). 반환 생성 인원."""
    if not standalone():
        return 0
    cur = _cur(c)
    st = _sa_state(cur)
    v = {vt: par for vt, par in parent_map(cur).items() if vt not in st}
    if not v:
        return 0
    ph = ",".join("?" * len(v))
    roster = collections.defaultdict(list)
    for pid, tid, pos, ovr in cur.execute(
            f"SELECT id, team_id, position, ovr FROM ai_players WHERE team_id IN ({ph}) ORDER BY id", sorted(v)).fetchall():
        roster[tid].append((pid, pos, ovr))
    info = {r[0]: r for r in cur.execute(
        f"SELECT t.id, p.name, p.formation, t.current_tier, cn.name, cn.continent FROM teams t "
        f"JOIN teams p ON p.id = t.parent_team_id JOIN countries cn ON cn.id = t.country_id "
        f"WHERE t.id IN ({ph})", sorted(v)).fetchall()}
    ctx = _gen_ctx(cur)
    n = 0
    _fam_first = cur.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM ai_players").fetchone()[0]   # [2026-12-19 가문] 읽기만
    for vt in sorted(v):
        r = info.get(vt)
        if r is None:
            continue
        n += _sa_fill(cur, ctx, vt, r[1], r[2], r[3], r[4], r[5], year, roster[vt], lty=year)
    STATS["sa_intake"] += n
    # [2026-12-19 가문 시스템 3단계] 방금 만든 15세 유스 신인 중 하나를 그 자리에서 16세가 되는 가문 아들로 바꾼다
    # (행 추가·삭제 없음 = 인원 불변). 아들이 없으면 아무것도 안 하고, 게임 난수를 쓰지 않는다. 실패하면 이번 대체만 취소.
    try:
        import family as _family
        cur.execute("SAVEPOINT family_youth_entry")
        try:
            _family.youth_entry(cur, year, _fam_first)
            cur.execute("RELEASE SAVEPOINT family_youth_entry")
        except Exception as _fe:
            cur.execute("ROLLBACK TO SAVEPOINT family_youth_entry")
            cur.execute("RELEASE SAVEPOINT family_youth_entry")
            print(f"[FAMILY] 유스 진입 처리 실패(이번 대체 취소): {_fe}")
    except Exception as _fe2:
        print(f"[FAMILY] 유스 진입 훅 오류(건너뜀): {_fe2}")
    return n

# ── [2026-11-26 VY_GEN_V3 — 신민용 확정 S1] 유스 생성 V3: U-18/U-21 분리, 15세 생성, 현재 OVR과 잠재력 분리 ──────────
# constants.VY_GEN_V3 정의부 주석 참고. 성장 공식·데뷔(youth_supply)·24세 정리·유예·폐쇄는 바꾸지 않는다.
_V3_PLAN = []          # 월드 생성·새 유스팀 생성 뒤 성장 적용할 (선수 id, 적용 연수)
_V3_ROW_STATS = ("stamina", "speed", "jump", "strength", "shooting", "passing", "dribbling", "tackling", "heading",
                 "positioning", "setpiece", "mental", "confidence", "leadership", "concentration")   # INSERT 행 3~17 순서
V3_LOG = collections.Counter()   # 계측(동작과 무관)


def v3():
    return standalone() and bool(getattr(_C, "VY_GEN_V3", False))


def _v3_key(cur):
    """월드 고유 키 — 처음 쓸 때 팀 id·포메이션으로 만들어 저장(게임 난수를 쓰지 않는다). 이후 같은 값."""
    import zlib
    cur.execute("CREATE TABLE IF NOT EXISTS vy3_meta(k TEXT PRIMARY KEY, v INTEGER NOT NULL)")
    r = cur.execute("SELECT v FROM vy3_meta WHERE k='world_key'").fetchone()
    if r is not None:
        return int(r[0])
    h = 0
    for tid, f in cur.execute("SELECT id, COALESCE(formation, '') FROM teams ORDER BY id").fetchall():
        h = zlib.crc32(f"{tid}:{f};".encode(), h)
    cur.execute("INSERT INTO vy3_meta(k, v) VALUES('world_key', ?)", (int(h),))
    return int(h)


def _v3_rare_roll(cur, year, vt, seq, g, vtier, cname, cont, pname, pos):
    """[VY_V3_RARE95] 원본 유스 생성(_gen_topup_rows)과 같은 잠재력 추첨 한 번 → (잠재력, 종류).
    시드 = (월드 키, 연도, 유스팀, 생성 순번) — 들어갈 때 random 상태(V3 전용 구간 포함)를 보관하고 나올 때 되돌린다."""
    import zlib
    from ai_lifecycle import _prestige_star_prob
    from database import split_star_prob_by_position, compute_ai_growth_cap, roll_potential_ovr
    from data.prestige_clubs import prestige_level
    st = random.getstate()
    try:
        random.seed(zlib.crc32(f"{_v3_key(cur)}|rare95|{int(year)}|{int(vt)}|{int(seq)}".encode("utf-8")))
        pw, pe = _prestige_star_prob(g, prestige_level(cname, pname))
        pw, pe = split_star_prob_by_position(pw, pe, pos, "bench")
        u = random.random()
        kind = "worldclass" if u < pw else ("elite" if u < pw + pe else None)
        cap = compute_ai_growth_cap(g, vtier, cname, cont)
        return int(roll_potential_ovr(cap, kind)), (kind or "wildcard")
    finally:
        random.setstate(st)


class _v3_rng:
    """유스 V3 전용 난수 구간 — 들어갈 때 게임 random 상태를 보관하고 (월드 키, 태그)로 시드, 나올 때 되돌린다.
    그 안에서 쓰는 random·(random에서 시드를 받는) numpy 난수는 게임 난수 흐름을 소비하지 않는다."""

    def __init__(self, cur, *tag):
        import zlib
        self.seed = zlib.crc32("|".join(map(str, (_v3_key(cur),) + tag)).encode())

    def __enter__(self):
        self.state = random.getstate()
        random.seed(self.seed)
        return random

    def __exit__(self, *exc):
        random.setstate(self.state)
        return False


def _v3_floor(cname, cont, tier):
    """리그 OVR 하한 — 신인 생성(_gen_topup_rows)과 같은 대륙·나라 보정(오버라이드 나라는 보정 없음). 표에 없으면 None."""
    from constants import (get_country_league_grade, get_ovr_range, CONTINENT_OVR_BONUS, COUNTRY_OVR_ADJ,
                           COUNTRY_LEAGUE_OVR_OVERRIDE)
    rng = get_ovr_range(get_country_league_grade(cname), tier or 1, cname)
    if not rng:
        return None
    lo = rng[0]
    if cname not in COUNTRY_LEAGUE_OVR_OVERRIDE:
        lo += round(CONTINENT_OVR_BONUS.get(cont, 0) + COUNTRY_OVR_ADJ.get(cname, 0))
    return int(lo)


def _v3_median(cur, tid, fb):
    o = sorted(r[0] for r in cur.execute("SELECT ovr FROM ai_players WHERE team_id=? AND ovr IS NOT NULL", (tid,)))
    if not o:
        return int(fb)
    m = len(o) // 2
    return int(round(o[m] if len(o) % 2 else (o[m - 1] + o[m]) / 2.0))


def _v3_club(cur, vt, vtier, cname, cont):
    """유스팀 vt의 생성 기준 — 산하팀 여부, 15세 현재 OVR 중앙, 잠재력 3단계 범위. 난수 없음."""
    par = cur.execute("SELECT parent_team_id FROM teams WHERE id=?", (vt,)).fetchone()[0]
    r = cur.execute("SELECT l.tier FROM teams t JOIN leagues l ON l.id = t.league_id WHERE t.id=?", (par,)).fetchone()
    ptier = int(r[0]) if r and r[0] else max(1, int(vtier or 2) - 1)
    affs = cur.execute(
        "SELECT t.id, l.tier, cn.name, cn.continent FROM teams t JOIN leagues l ON l.id = t.league_id "
        "JOIN countries cn ON cn.id = l.country_id WHERE t.classification_status='AFFILIATE' AND t.parent_team_id=? "
        "ORDER BY l.tier, t.id", (par,)).fetchall()
    f1 = _v3_floor(cname, cont, ptier) or 40
    m1 = _v3_median(cur, par, f1 + 1)
    if affs:
        low, top = affs[-1], affs[0]
        fl = _v3_floor(low[2], low[3], low[1]) or 40
        ml = _v3_median(cur, low[0], fl + 1)
        fb = _v3_floor(top[2], top[3], top[1]) or 40
        mb = _v3_median(cur, top[0], fb + 1)
        center = fl - int(getattr(_C, "VY_V3_OFF_AFF", 11))
        if low[0] == top[0]:
            # [2026-11-26 신민용 확정] 산하팀이 하나뿐(가장 아래 = B팀)이면 일반·우수가 같은 팀을 가리키므로 도달 수준으로
            # 나눈다 — 일반 B팀 하한−6 ~ B팀 하한, 우수 B팀 하한−2 ~ B팀 중앙값+3(B·C팀 둘 다 있는 구단은 기존 범위).
            bands = ((fb - 6, fb), (fb - 2, mb + 3), (f1 - 3, m1))
        else:
            bands = ((fl - 2, ml + 3), (fb - 2, mb + 3), (f1 - 3, m1))
    else:
        fy = _v3_floor(cname, cont, vtier) or 40
        center = fy - int(getattr(_C, "VY_V3_OFF_NOAFF", 12))
        bands = ((fy, fy + 4), (fy + 4, max(fy + 4, f1)), (f1 - 3, max(f1 - 3, m1)))
    if affs and getattr(_C, "VY_V3_PARENT_FLOOR", False):
        # [2026-12-20 10-A] 모구단 한 부 아래 리그 하한(fy)을 최소 기준으로 보장 — constants.VY_V3_PARENT_FLOOR 주석 참고
        fy = _v3_floor(cname, cont, vtier) or 40
        center = max(center, fy - int(getattr(_C, "VY_V3_OFF_NOAFF", 12)))
        b0, b1, b2 = bands
        bands = ((max(b0[0], fy), max(b0[1], fy + 4)), (max(b1[0], fy + 4), max(b1[1], f1)), b2)
    if getattr(_C, "VY_V3_POT_NORMAL_LOW", False):
        # [2026-11-26 A안, 신민용+GPT 확정] 일반 유스(75%) 잠재력을 구단의 가장 아래 팀 수준이 보장되지 않게 낮춘다 —
        # 산하팀 있는 구단 '가장 아래 산하팀 하한 −10 ~ 하한 +2'(B팀만 있으면 B팀 기준), 없는 구단은 기존 범위를 8 내림.
        # 빅클럽 일반 유스가 모두 C팀 수준까지 커서 자리가 모자라고, 남는 유스가 진로 시장으로 하위 리그에 그 리그보다
        # 강하게 들어가던 문제(S6 실측: 강한 나라 하위 리그 데뷔 OVR 하한 +10~12, 잠재>성장 상한 33~59%) 대응.
        # 우수·특급 범위와 15세 현재 OVR 생성은 그대로.
        lo_off = int(getattr(_C, "VY_V3_NORMAL_LO", 10))
        hi_off = int(getattr(_C, "VY_V3_NORMAL_HI", 2))
        if affs:
            base = fl if low[0] != top[0] else fb
            nb = (base - lo_off, base + hi_off)
        else:
            sh = int(getattr(_C, "VY_V3_NORMAL_NOAFF_SHIFT", 8))
            nb = (bands[0][0] - sh, bands[0][1] - sh)
        bands = (nb,) + tuple(bands[1:])
    bands = tuple((int(min(99, a)), int(min(99, max(a, b)))) for a, b in bands)
    return {"par": par, "aff": bool(affs), "center": int(center), "bands": bands}


def _v3_spread(lo, hi, k):
    """lo~hi 나이를 k명에게 고르게(난수 없음)."""
    if k <= 0:
        return []
    w = hi - lo + 1
    return sorted(lo + (i % w) for i in range(k))


def _v3_make(cur, ctx, vt, pname, f, vtier, cname, cont, year, roster, cells, ages, lty, club):
    """칸·나이 목록대로 15세 유스를 만든다(신인 생성 공식으로 포지션·부역할 등을 정하고 능력치·OVR·잠재력만 V3 기준으로
    바꾼다). 반환 [(선수 id, 성장 적용 연수)]. 호출 쪽이 _v3_rng 안에서 부른다."""
    import ai_lifecycle as _AL
    from database import calc_ovr
    from constants import get_country_league_grade, COUNTRY_LEAGUE_OVR_OVERRIDE
    g = get_country_league_grade(cname)
    e = int(getattr(_C, "VY_V3_ENTRY_AGE", 15))
    sd = float(getattr(_C, "VY_V3_OVR_SD", 4))
    split = tuple(getattr(_C, "VY_V3_POT_SPLIT", (0.75, 0.20, 0.05)))
    c0 = club["center"]
    ros = list(roster)
    out = []
    for cell, age in zip(cells, ages):
        rows = _AL._gen_topup_rows(cur, vt, vtier, cname, cont, pname, g, 1, {vt: ros}, ctx["names"], year,
                                   cname in COUNTRY_LEAGUE_OVR_OVERRIDE, foreign_ct0=999, src_tag="virtual_youth",
                                   formation=f, held_positions=[(p, None) for _i, p, _o in ros], force_cell=cell,
                                   age_override=e)
        if not rows:
            STATS["gen_fail"] += 1
            continue
        r = list(rows[0])
        if r[2] == "GK":
            STATS["gen_gk_skip"] += 1
            continue
        pos = r[2]
        tgt = int(round(random.gauss(c0, sd)))
        tgt = max(15, max(int(c0 - 2 * sd), min(int(c0 + 2 * sd), tgt)))
        stats = _AL._gen_stats(pos, tgt)
        ovr = calc_ovr(pos, stats)
        for _try in range(3):                 # 능력치 역산의 OVR 오차(보통 +1~3)를 목표로 되돌린다
            if abs(ovr - tgt) <= 1:
                break
            stats = _AL._gen_stats(pos, max(10, tgt - (ovr - tgt)))
            ovr = calc_ovr(pos, stats)
        u = random.random()
        k = 0 if u < split[0] else (1 if u < split[0] + split[1] else 2)
        lo, hi = club["bands"][k]
        sampled = random.randint(lo, hi)
        pot = min(99, max(sampled, ovr + 1))
        gap = int(getattr(_C, "VY_V3_NORMAL_MIN_GAP", 3)) if getattr(_C, "VY_V3_POT_NORMAL_LOW", False) else 0
        if k == 0 and gap > 0 and pot < ovr + gap:
            # [2026-11-27 A안 보정] 일반 유스 최소 성장 여지 — 난수 추가 소비 없음. 보정된 선수는 따로 기록(검증용:
            # 추첨값·범위 상한 대비 얼마나 올렸는지)
            pot = min(99, ovr + gap)
            cur.execute("CREATE TABLE IF NOT EXISTS vy3_pot_lift(player_id INTEGER PRIMARY KEY, sampled INTEGER, "
                        "band_hi INTEGER, ovr15 INTEGER)")
            V3_LOG["pot_lift"] += 1
            lift = (sampled, hi, ovr)
        else:
            lift = None
        rare = None
        if getattr(_C, "VY_V3_RARE95", False):
            # [2026-11-30 VY_V3_RARE95] 원본 추첨 결과가 95 이상일 때만 반영 — constants 정의부 주석 참고
            rp, rk = _v3_rare_roll(cur, year, vt, len(ros), g, vtier, cname, cont, pname, pos)
            if rp >= 95 and rp > pot:
                rare = (pot, rp, rk)
                pot = rp
        for j, sname in enumerate(_V3_ROW_STATS):
            r[3 + j] = stats[sname]
        r[18] = ovr
        r[19] = e
        r[21] = cname
        r[22] = cname
        r[23] = 0
        r[24] = year if lty is None else lty
        r[26] = pot
        r[27] = 0
        nid = _AL._ledger_insert_row(cur, tuple(r))
        # [2026-11-26 S4] 잠재력 단계 기록(0 일반 · 1 우수 · 2 특급) — 조기 데뷔 판단용, 현재 OVR과 별개
        cur.execute("CREATE TABLE IF NOT EXISTS vy3_talent(player_id INTEGER PRIMARY KEY, tier INTEGER NOT NULL)")
        cur.execute("INSERT OR REPLACE INTO vy3_talent(player_id, tier) VALUES(?,?)", (nid, k))
        if lift:
            cur.execute("INSERT OR REPLACE INTO vy3_pot_lift(player_id, sampled, band_hi, ovr15) VALUES(?,?,?,?)", (nid,) + lift)
        if rare:
            cur.execute("CREATE TABLE IF NOT EXISTS vy3_rare95(player_id INTEGER PRIMARY KEY, v3_pot INTEGER, pot INTEGER, "
                        "kind TEXT, year INTEGER, vt INTEGER)")
            cur.execute("INSERT OR REPLACE INTO vy3_rare95 VALUES(?,?,?,?,?,?)", (nid,) + rare + (year, vt))
            V3_LOG["rare95"] += 1
        ros.append((nid, pos, ovr))
        out.append((nid, max(0, int(age) - e)))
        V3_LOG[f"pot_{('normal', 'good', 'special')[k]}"] += 1
    return out


def _v3_fill(cur, ctx, vt, pname, f, vtier, cname, cont, year, roster, lty, mode):
    """VY_GEN_V3 입단·생성. intake: 15세만, 산하팀 있는 구단 20 − 인원, 없는 구단 min(10 − U-18, 20 − 인원) — 정원은 목표일
    뿐 채울 의무가 아니고 넘기지 않는다. world/create(빈 팀): 나이를 고르게 나눠 만든 뒤 _v3_project가 성장 적용."""
    from squad import club_ledger as _CL
    pool_aff = int(getattr(_C, "VY_SA_POOL", 20))
    pool_noaff = int(getattr(_C, "VY_V3_NOAFF_POOL", pool_aff))
    split_n = int(getattr(_C, "VY_V3_SPLIT_TARGET", 10))
    u18 = int(getattr(_C, "VY_V3_U18_MAX_AGE", 18))
    e = int(getattr(_C, "VY_V3_ENTRY_AGE", 15))
    with _v3_rng(cur, mode, year, vt):
        club = _v3_club(cur, vt, vtier, cname, cont)
        pool = pool_aff if club["aff"] else pool_noaff
        ages_now = [int(a or 0) for (a,) in cur.execute("SELECT age FROM ai_players WHERE team_id=?", (vt,)).fetchall()]
        n = len(ages_now)
        n18 = sum(1 for a in ages_now if a <= u18)
        if mode == "intake":
            need = (pool - n) if club["aff"] else min(split_n - n18, pool - n)
            ages = [e] * max(0, need)
        elif club["aff"]:
            ages = _v3_spread(e, u18, pool - n)
        else:
            k18 = max(0, min(split_n - n18, pool - n))
            ages = _v3_spread(e, u18, k18) + _v3_spread(u18 + 1, 21, max(0, pool - n - k18))
        if not ages:
            V3_LOG[f"{mode}_none"] += 1
            return 0
        have = [_CL.cells_of(p, None)[0] for _pid, p, _o in roster]
        cells = _pool_cells(f, [x for x in have if x], len(ages))
        made = _v3_make(cur, ctx, vt, pname, f, vtier, cname, cont, year, roster, cells, ages, lty, club)
    V3_LOG[f"{mode}_players"] += len(made)
    V3_LOG[f"{mode}_{'aff' if club['aff'] else 'noaff'}_teams"] += 1
    if mode != "intake":
        _V3_PLAN.extend(made)
    return len(made)


def _v3_project(cur, year, tag):
    """_V3_PLAN의 선수에게 기존 성장 공식(_age_and_progress_np — 나이 +1과 성장)을 적용 연수만큼 반복한다. 팀 상한은
    _age_and_progress와 같은 함수(_growth_team_caps)로 구한다. 별도 난수 구간. 반환 대상 인원."""
    import sqlite3
    import ai_lifecycle as _AL
    plan = [(p, k) for p, k in _V3_PLAN if k > 0]
    _V3_PLAN.clear()
    if not plan:
        return 0
    conn = cur.connection
    rc = conn.cursor()
    rc.row_factory = sqlite3.Row
    with _v3_rng(cur, "grow", tag, year):
        team_cap = _AL._growth_team_caps(rc)
        for step in range(1, max(k for _p, k in plan) + 1):
            ids = sorted(p for p, k in plan if k >= step)
            tc = conn.cursor()
            tc.row_factory = None
            rows = []
            for i in range(0, len(ids), 900):
                part = ids[i:i + 900]
                rows += tc.execute(_AL._AGE_PROGRESS_SQL + f" WHERE id IN ({','.join('?' * len(part))})",
                                   part).fetchall()
            rows.sort(key=lambda x: x[0])
            if _AL._HAS_NUMPY:
                _AL._age_and_progress_np(cur, rows, team_cap, 46)
            else:
                _AL._age_and_progress_py(cur, rows, team_cap, 46)
    V3_LOG[f"project_{tag}"] += len(plan)
    return len(plan)