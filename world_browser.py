"""
world_browser.py — 세계 리그 검색 + 역대 챔피언스리그/월드컵 기록 조회.

[실시간 전환] 예전엔 이 게임이 675개 리그 중 내 국가 리그만 시즌 종료 로직에서
강제로 일정생성+시뮬됐고, 나머지는 이적 오퍼나 이 검색 화면에서 유저가 직접
열어봐야만 그 자리에서 지연 시뮬됐다(그래서 리그마다 '● 라이브 / ○ 미시뮬'
배지가 따로 있었다). 지금은 game_engine._generate_all_league_schedules가 매
시즌 시작 시 전 세계 모든 리그의 일정을 미리 깔아 두고, 매주 정규 흐름의
_sim_all_ai_matches가 리그 구분 없이 실시간으로 결과를 채운다. 즉 유저가 한
번도 안 열어본 리그도 항상 그 시즌 진행 상황을 그대로 갖고 있다 — '라이브'
여부를 따로 표시하거나 되돌릴 이유가 없어져서 그 배지/리셋 기능은 제거했다.
이 모듈의 검색/조회 함수들은 이제 순수 DB 읽기만 한다.
"""
from database import get_conn
import json
import re
from competition import league_regions   # [2026-12-22] 권역 리그(미국 1부) 동부·서부 순위


# ─────────────────────────────────────────
# 최근 검색 기록 (world_browser_window.py 리그/팀/국가 검색 탭 공용)
# ─────────────────────────────────────────
# [2026-08 신설, 신민용 요청: "검색창 밑에 최근 검색 버튼들이 쌓이면
# 좋겠다"] 여기서는 DB 구조를 크게 건드리지 않는다 — 이미 있는 범용
# key-value 테이블 meta(key,value)를 그대로 재사용해서 kind별로 최근
# 검색어 목록을 JSON 문자열 하나로 저장한다. 새 테이블을 만들지 않으므로
# 기존 세이브에도 그대로(마이그레이션 없이) 적용된다.
_RECENT_SEARCH_MAX = 8


def get_recent_searches(kind: str) -> list:
    """kind: 'league' | 'team' | 'country'. 최근 검색어를 최신순으로 반환."""
    conn = get_conn()
    row = conn.execute("SELECT value FROM meta WHERE key=?",
                        (f"recent_search_{kind}",)).fetchone()
    conn.close()
    if not row or not row["value"]:
        return []
    try:
        items = json.loads(row["value"])
        return items if isinstance(items, list) else []
    except (ValueError, TypeError):
        return []


def add_recent_search(kind: str, query: str):
    """검색어를 kind별 최근 목록 맨 앞에 추가(이미 있으면 앞으로 이동),
    최대 _RECENT_SEARCH_MAX개까지만 보관한다.
    [2026-08 방어코드 추가, 신민용 리포트: "'list' object has no attribute
    'strip'"] 호출부(item.data(role))가 역할(role) 번호 충돌로 문자열이
    아닌 값을 넘기면 여기서 바로 죽었었다 — 호출부 버그(_CLEAN_TEXT_ROLE
    미사용으로 인한 role 충돌)는 따로 고쳤지만, 같은 클래스의 실수가
    다른 탭에서 또 나도 게임이 죽지 않고 조용히 무시되도록 여기서도
    문자열이 아니면 걸러낸다."""
    if not isinstance(query, str):
        return
    query = query.strip()
    if not query:
        return
    items = [q for q in get_recent_searches(kind) if q != query]
    items.insert(0, query)
    items = items[:_RECENT_SEARCH_MAX]
    conn = get_conn()
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)",
                 (f"recent_search_{kind}", json.dumps(items, ensure_ascii=False)))
    conn.commit()
    conn.close()


def clear_recent_searches(kind: str):
    """리그검색/팀검색/국가검색은 서로 독립적으로 쌓이므로, kind 하나만 지운다."""
    conn = get_conn()
    conn.execute("DELETE FROM meta WHERE key=?", (f"recent_search_{kind}",))
    conn.commit()
    conn.close()


# ─────────────────────────────────────────
# 1. 리그 검색 (대륙/국가별 목록)
# ─────────────────────────────────────────
# [2026-10 신설, 신민용 확정] 팀 검색 목록 정렬 — 1순위 리그 등급(SS→F), 2순위 부수(1부→),
# 3순위 대륙(유럽→남미→북미→아시아→아프리카→오세아니아→군대), 4순위 팀 이름(알파벳 → 가나다).
# 앞 순위가 같을 때만 다음 순위를 본다(튜플 비교).
_TEAM_BROWSE_GRADE_ORDER = {g: i for i, g in enumerate(["SS", "S", "A", "B", "C", "D", "E", "F"])}
_TEAM_BROWSE_CONTINENT_ORDER = {c: i for i, c in enumerate(
    ["유럽", "남미", "북미", "아시아", "아프리카", "오세아니아", "군대"])}


def _team_name_sort_key(name):
    """알파벳(라틴 문자·숫자로 시작)이 먼저, 그 다음 한글 가나다순(유니코드 순서가 곧 가나다순)."""
    name = name or ""
    first = name[:1]
    latin = first.isascii() and first.isalnum()
    return (0 if latin else 1, name.casefold())


def team_browse_sort_key(r):
    return (_TEAM_BROWSE_GRADE_ORDER.get(r.get("grade"), 99),
            r.get("tier") or 99,
            _TEAM_BROWSE_CONTINENT_ORDER.get(r.get("continent"), 98),
            _team_name_sort_key(r.get("name")))


def search_teams(name_query=None, continent=None, country_id=None, grade=None, tier=None,
                  limit=40, sort=None, exclude_military=False, youth_only=False):
    """[2026-07 신설] 직접 지원(팀 검색) 화면용 — search_leagues와 달리 팀을
    1건 1행으로 바로 반환한다(리그 단위가 아니라 팀 단위 선택이 필요하므로).
    name_query는 팀명/리그명/국가명 어디에든 매치된다. 팀 평균 OVR도 같이
    계산해서 반환 — 지원 화면에서 "이 팀 수준"을 가늠하는 참고용.
    이 평균 OVR은 캐시된 스냅샷이 아니라 ai_players.ovr(그 팀 선수단의
    현재 값)을 매 호출마다 그대로 집계한 것이라 항상 "지금 시점" 값이다
    (전 시즌 값이 별도로 저장돼 있지 않음).

    [주의] grade는 국가대표 등급(countries.grade)이 아니라 '클럽 리그 등급'
    (constants.get_league_grade)이다 — 잉글랜드처럼 둘이 다른 나라가 있어서
    (국대는 S급이어도 클럽리그는 SS급 단독) SQL의 cn.grade로 바로 필터링할
    수 없다. 전체 국가(200여 개, 부담 없는 크기)를 먼저 조회해 실제 클럽
    등급을 계산한 뒤, 그 등급에 해당하는 country_id만 골라 팀 쿼리에 건다.

    [버그수정 2026-07] 예전엔 "ORDER BY l.tier"로 정렬해서, 검색어 없이
    그냥 훑어볼 땐 1부 팀 수가 워낙 많아 LIMIT(기본 30~40)이 1부만으로
    다 채워지고 3부·5부 같은 하위 리그는 사실상 볼 수가 없었다(현실에선
    선수가 하위리그에 직접 지원하는 일이 흔한데 그게 안 보이는 문제).
    tier 파라미터로 특정 부수를 콕 집어 검색할 수 있게 하고, 기본
    정렬은 tier 우선순위 대신 랜덤으로 바꿔 여러 부수가 고르게 섞여
    나오게 한다.

    [검색어 내 부수 파싱 2026-07] "K리그 3부", "대한민국 3부", 그냥 "3부"처럼
    검색어 안에 "숫자+부" 표현이 섞여 있으면 자동으로 그 숫자를 tier로
    파싱해서 적용하고, 나머지 텍스트만 팀/리그/국가명 매칭에 쓴다.
    tier 파라미터를 별도로 넘긴 경우 그것과 함께(AND) 적용된다.

    [2026-08 신설, 신민용 리포트: "평균OVR 오름차순/내림차순 필터"] sort
    파라미터로 결과 정렬 기준을 고를 수 있다:
      None/"random"(기본) — 기존처럼 무작위 셔플(부수가 고르게 섞여 나옴)
      "ovr_asc"  — 평균OVR 낮은 팀부터
      "ovr_desc" — 평균OVR 높은 팀부터
    정렬을 걸면 LIMIT도 그 정렬 기준으로 상/하위 N팀을 반환한다(무작위
    30팀 중에서 다시 정렬하는 게 아니라, 조건에 맞는 전체 팀 중 실제
    상/하위 N팀). 스쿼드가 비어 avg_ovr이 NULL인 팀(방금 생성돼 아직
    선수가 안 채워졌거나 데이터 이상)은 정렬 방향과 무관하게 항상
    맨 뒤로 보낸다."""
    import re
    from constants import get_league_grade
    conn = get_conn()

    if name_query:
        m = re.search(r"(\d+)\s*부", name_query)
        if m:
            parsed_tier = int(m.group(1))
            tier = parsed_tier if tier is None else tier   # 명시적 tier 인자가 우선
            name_query = (name_query[:m.start()] + name_query[m.end():]).strip() or None

    grade_country_ids = None
    if grade:
        all_c = conn.execute("SELECT id, name, grade FROM countries").fetchall()
        grade_country_ids = [r["id"] for r in all_c if get_league_grade(r["name"], r["grade"]) == grade]
        if not grade_country_ids:
            conn.close()
            return []

    # [2026-12-19] display_name = 구단주가 바꾼 이름(없으면 원래 이름) — name은 원래 이름 그대로 둔다(연봉·명문 판정 등
    # 이름으로 찾는 계산이 이 결과의 name을 쓰는 화면이 있어서). 이름 검색은 바꾼 이름으로도 찾힌다.
    q = ("SELECT t.id, t.name, COALESCE(NULLIF(TRIM(tcn.custom_name), ''), t.name) as display_name, "
         "l.id as league_id, l.name as league_name, l.tier, "
         "cn.id as country_id, cn.name as country, cn.flag as flag, cn.grade as cgrade, "
         "cn.continent as continent, "
         # [2026-08 수정, 신민용 리포트: "입단 화면엔 45.9인데 실제 들어가보면
         # 47로 뜬다"] 벤치 인원 확장(11→18명) 이후 game_engine._team_avg_ovr()은
         # "선발 11명(OVR 상위 11명) 평균"으로 이미 바뀌었는데, 이 지원 화면은
         # 여전히 옛날 방식(스쿼드 전체 AVG(ovr), 벤치 낮은 OVR에 그대로
         # 끌려 내려감)을 쓰고 있어서 두 화면이 서로 다른 숫자를 보여주고
         # 있었다 — "작년 시즌 값"이 아니라 "다른 계산식"이 원인이었다.
         # 같은 상위 11명 기준으로 통일한다(club_strength·명문팀 보너스처럼
         # 매치 시뮬레이션 전용 동적 보정은 여기선 제외 — 이 화면은 "지금
         # 이 팀 스쿼드가 어느 정도 수준인지"를 보여주는 용도라 순수 스쿼드
         # 평균이 맞다).
         + ("NULL as avg_ovr " if sort == "browse" else
            "(SELECT AVG(ovr) FROM (SELECT ovr FROM ai_players WHERE team_id=t.id "
            "ORDER BY ovr DESC LIMIT 11)) as avg_ovr ") +
         "FROM teams t JOIN leagues l ON t.league_id=l.id "
         "JOIN countries cn ON l.country_id=cn.id "
         "LEFT JOIN team_custom_names tcn ON tcn.team_id=t.id WHERE 1=1")
    params = []
    # [2026-10 신민용 확정: "군대는 오직 대한민국 국민만, 오퍼든 입단이든 위에 뜨는 선택지로만
    # 입단 가능"] 직접 지원 화면(apply_window)은 군팀을 아예 목록에서 뺀다 — 입대는 오퍼 창
    # 맨 위 군팀 카드(game_engine.my_player_military_offer_teams)로만 한다. 팀 검색 탭 등
    # 다른 호출부는 기본값(False) 그대로라 예전처럼 군팀도 보인다.
    if exclude_military:
        from constants import MILITARY_COUNTRY
        q += " AND cn.name != ?"; params.append(MILITARY_COUNTRY)
    if continent:
        q += " AND cn.continent=?"; params.append(continent)
    if country_id:
        q += " AND cn.id=?"; params.append(country_id)
    if tier:
        q += " AND l.tier=?"; params.append(tier)
    # [2026-10 신설, 신민용 요청: "팀 검색 필터에 유스 ON/OFF — 켜면 유스팀만"] 유스(산하)팀 판정은
    # 유스 시스템(database.affiliate_parent_map)과 같은 기준: AFFILIATE이면서 모구단이 확인된 팀.
    if youth_only:
        q += " AND t.classification_status='AFFILIATE' AND t.parent_team_id IS NOT NULL"
    if grade_country_ids is not None:
        q += " AND cn.id IN (%s)" % ",".join("?" * len(grade_country_ids))
        params += grade_country_ids
    if name_query:
        like = f"%{name_query}%"
        q += " AND (t.name LIKE ? OR l.name LIKE ? OR cn.name LIKE ? OR tcn.custom_name LIKE ?)"
        params += [like, like, like, like]
        # [2026-08 버그수정, 신민용 리포트: "등급 낮은 팀명은 안 뜬다 —
        # 예: FC 서울"] 이름 검색인데도 아래 RANDOM()+LIMIT 40이 그대로
        # 걸려있었다 — "FC"나 "서울" 같은 흔한 조각이 리그명/국가명에도
        # 우연히 걸리면 매칭 팀 수가 40개를 훌쩍 넘고, RANDOM()이 그중
        # 무작위 40개만 뽑아버려서 정작 찾는 "FC 서울"이 그 표본에 안 뽑히면
        # 통째로 안 보였다(등급 자체는 원인이 아니라, 하위 리그 팀들이
        # 흔한 접두/지명을 많이 써서 더 자주 걸렸을 뿐). 이름 검색일 땐
        # RANDOM() 대신 "정확히 일치 > 접두 일치 > 그 외" 순으로 정렬하고
        # limit도 이름 검색 전용으로 넉넉하게 올린다.
        if sort == "browse":
            q += " LIMIT ?"
            params.append(max(limit, 500))
            rows = [dict(r) for r in conn.execute(q, params).fetchall()]
            conn.close()
            for r in rows:
                r["grade"] = get_league_grade(r["country"], r["cgrade"])
            rows.sort(key=team_browse_sort_key)
            return rows
        q += (" ORDER BY (t.name = ?) DESC, (t.name LIKE ?) DESC, "
              "(avg_ovr IS NULL), t.name")
        params += [name_query, f"{name_query}%"]
        q += " LIMIT ?"
        params.append(max(limit, 500))
        rows = [dict(r) for r in conn.execute(q, params).fetchall()]
        conn.close()
        for r in rows:
            r["grade"] = get_league_grade(r["country"], r["cgrade"])
        return rows

    if sort == "browse":
        rows = [dict(r) for r in conn.execute(q, params).fetchall()]
        conn.close()
        for r in rows:
            r["grade"] = get_league_grade(r["country"], r["cgrade"])
        rows.sort(key=team_browse_sort_key)
        return rows[:limit]
    if sort == "ovr_asc":
        q += " ORDER BY (avg_ovr IS NULL), avg_ovr ASC"
    elif sort == "ovr_desc":
        q += " ORDER BY (avg_ovr IS NULL), avg_ovr DESC"
    else:
        q += " ORDER BY RANDOM()"
    q += " LIMIT ?"
    params.append(limit)
    rows = [dict(r) for r in conn.execute(q, params).fetchall()]
    conn.close()
    for r in rows:
        r["grade"] = get_league_grade(r["country"], r["cgrade"])
    return rows


def search_youth_teams(name_query=None, grade=None, country_id=None, tier=None, sort=None, limit=30,
                       exclude_military=True, age=None, with_ovr=True):
    """[2026-12-06 신설, 신민용 요청: "직접 지원에 유스 필터 — 구단의 B팀이랑 U-18 이런 팀들이 뜨게, 지금 있는 유스팀만"]
    직접 지원 화면 유스 필터용 — 지금 세계에 있는 유스팀만 돌려준다.
      · 리그 소속 산하팀(B·C팀 — classification_status 'AFFILIATE' + 모구단): 그 팀 리그·부수 그대로.
      · 리그 밖 가상 유스(U-15·U-18·U-21 — 'VIRTUAL_YOUTH'): 폐쇄(vy_grace closed=1)된 팀은 빼고, 승강으로 새로 생긴 팀은
        넣는다(월드 생성 때 목록이 아니라 지금 DB 상태). 해체 유예 중인 팀은 남긴다(아직 있음 — 지원은 화면에서 막는다).
        이름은 내 나이로 들어갈 단계("모구단 U-18" 등, my_youth.stage_for_age), 단계가 없으면 "모구단 유스".
        나라·부수·등급은 모구단 기준.
    반환 dict 키는 search_teams와 같다(+ is_virtual, parent_id, parent_name, stage, vy_state).
    name_query는 팀명·모구단명·리그명·국가명 어디든. sort: None(무작위)/"ovr_asc"/"ovr_desc". 읽기 전용."""
    import random as _rnd
    import re
    from constants import get_league_grade
    conn = get_conn()
    try:
        if name_query:
            m = re.search(r"(\d+)\s*부", name_query)
            if m:
                tier = int(m.group(1)) if tier is None else tier
                name_query = (name_query[:m.start()] + name_query[m.end():]).strip() or None
        mil = None
        if exclude_military:
            from constants import MILITARY_COUNTRY
            mil = MILITARY_COUNTRY
        rows = []
        for r in conn.execute(
                "SELECT t.id, t.name, l.id AS league_id, l.name AS league_name, l.tier, cn.id AS country_id, cn.name AS country, "
                "cn.flag AS flag, cn.grade AS cgrade, cn.continent AS continent, pt.id AS parent_id, pt.name AS parent_name "
                "FROM teams t JOIN leagues l ON l.id = t.league_id JOIN countries cn ON cn.id = l.country_id "
                "JOIN teams pt ON pt.id = t.parent_team_id "
                "WHERE t.classification_status = 'AFFILIATE' AND t.parent_team_id IS NOT NULL").fetchall():
            d = dict(r)
            d.update(is_virtual=False, stage=None, vy_state="")
            rows.append(d)
        closed, grace = set(), set()
        try:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vy_grace'").fetchone():
                for vt, cl in conn.execute("SELECT vt_id, closed FROM vy_grace").fetchall():
                    (closed if cl else grace).add(int(vt))
        except Exception:
            pass
        aff_par = {r[0] for r in conn.execute(
            "SELECT DISTINCT parent_team_id FROM teams WHERE classification_status='AFFILIATE' AND parent_team_id>0")}
        stage_fn = None
        if age is not None:
            try:
                from youth.my_youth import stage_for_age as stage_fn
            except Exception:
                stage_fn = None
        for r in conn.execute(
                "SELECT v.id, pt.name AS parent_name, pt.id AS parent_id, l.id AS league_id, l.name AS league_name, l.tier, "
                "cn.id AS country_id, cn.name AS country, cn.flag AS flag, cn.grade AS cgrade, cn.continent AS continent "
                "FROM teams v JOIN teams pt ON pt.id = v.parent_team_id JOIN leagues l ON l.id = pt.league_id "
                "JOIN countries cn ON cn.id = l.country_id WHERE v.classification_status = 'VIRTUAL_YOUTH'").fetchall():
            d = dict(r)
            if d["id"] in closed:
                continue
            stg = stage_fn(int(age), d["parent_id"] in aff_par) if stage_fn else None
            d.update(name=f"{d['parent_name']} {stg or '유스'}", is_virtual=True, stage=stg,
                     vy_state=("grace" if d["id"] in grace else ""))
            rows.append(d)
        gc = {}
        out = []
        q = (name_query or "").lower()
        for d in rows:
            if mil and d["country"] == mil:
                continue
            if country_id and d["country_id"] != country_id:
                continue
            if tier and (d["tier"] or 0) != tier:
                continue
            g = gc.get(d["country"])
            if g is None:
                g = gc[d["country"]] = get_league_grade(d["country"], d["cgrade"])
            d["grade"] = g
            if grade and g != grade:
                continue
            if q and not any(q in (d.get(k) or "").lower() for k in ("name", "parent_name", "league_name", "country")):
                continue
            out.append(d)
        avg = {}
        if with_ovr and out:
            ids = sorted({d["id"] for d in out})
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                avg.update(dict(conn.execute(
                    f"SELECT team_id, AVG(ovr) FROM (SELECT team_id, ovr, ROW_NUMBER() OVER (PARTITION BY team_id "
                    f"ORDER BY ovr DESC) rn FROM ai_players WHERE team_id IN ({','.join('?' * len(part))})) "
                    f"WHERE rn <= 11 GROUP BY team_id", part).fetchall()))
        for d in out:
            d["avg_ovr"] = avg.get(d["id"])
    finally:
        conn.close()
    if name_query:
        nq = name_query
        out.sort(key=lambda d: (d["name"] != nq, not d["name"].startswith(nq), d["avg_ovr"] is None, d["name"]))
        return out[:max(limit, 500)]
    if sort == "ovr_asc":
        out.sort(key=lambda d: (d["avg_ovr"] is None, d["avg_ovr"] or 0, d["id"]))
    elif sort == "ovr_desc":
        out.sort(key=lambda d: (d["avg_ovr"] is None, -(d["avg_ovr"] or 0), d["id"]))
    else:
        _rnd.Random().shuffle(out)   # 화면 둘러보기용 — 게임 공용 random은 쓰지 않는다
    return out[:limit]


# ─────────────────────────────────────────
# 1b. 선수 검색 (세계 축구 기록실 "선수 검색" 탭)
# ─────────────────────────────────────────
# [2026-08 신설] "파워랭킹" 탭 옆에 신설되는 "선수 검색" 탭용. 현재 데이터가
# 있는 현역 AI 선수만 대상으로 한다 — 은퇴 선수는 기존 설계상 은퇴 시
# ai_players 행 자체가 삭제되므로(신민용 확인/의도된 동작) 이 검색에서
# 자연히 제외된다. 시즌별 골/도움/경기수 등 커리어 스탯은 아직 시즌
# 아카이브 테이블이 없어 못 보여준다 — 지금은 "현재 소속팀 + 그 팀의
# 최신 파워랭킹(전체/대륙)"까지만 제공하고, 아카이브 테이블이 생기면
# get_ai_player_detail()에 시즌별 기록을 추가하는 식으로 확장한다.
# [2026-10 주포·부포] 부포 조회(sub_positions.py) — 스위치 OFF면 get()은 항상 None.
from squad.sub_positions import get as _subp_get, enabled as _subp_enabled
from squad.sub_positions import (search_table as _subp_search_table, hist_subs as _subp_hist,   # [2026-11-25 SUB_POS_V2]
                           sub_for_cell as _subp_for_cell, display_subs as _subp_display)
MY_PLAYER_ID = -1  # [2026-08 신설] "선수 검색" 결과에서 my_player(사용자
# 본인 캐릭터)를 가리키는 예약 id. 실제 ai_players.id는 항상 1 이상의
# 양수 autoincrement라 절대 충돌하지 않는다.


def _my_player_search_row():
    """[2026-08 신설, 신민용 요청: "선수 검색에서 내 이름도 떠야해"]
    my_player를 search_ai_players()가 반환하는 AI 선수 dict와 완전히
    같은 키 구성으로 반환한다 — 그래야 리스트 렌더링/상세 조회 등
    AI 선수와 똑같은 코드 경로를 그대로 태울 수 있다. player_id는 항상
    MY_PLAYER_ID(-1) 고정. my_player 세이브 자체가 없으면(비정상 상태)
    None."""
    from constants import get_league_grade
    conn = get_conn()
    row = conn.execute(
        "SELECT mp.name, mp.position, mp.ovr, mp.age, mp.nationality, mp.flag as nat_flag, "
        "mp.foot as foot, "
        "t.id as team_id, t.name as team_name, "
        "l.id as league_id, l.name as league_name, l.tier, "
        "cn.id as country_id, cn.name as country, cn.flag as flag, cn.grade as cgrade "
        "FROM my_player mp "
        "LEFT JOIN teams t ON mp.current_team_id = t.id "
        "LEFT JOIN leagues l ON t.league_id = l.id "
        "LEFT JOIN countries cn ON l.country_id = cn.id "
        "WHERE mp.id=1").fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    d["player_id"] = MY_PLAYER_ID
    d["grade"] = get_league_grade(d["country"], d["cgrade"]) if d.get("country") else None
    return d


def _my_player_matches_filters(d, continent, nat_country_name, country_id, tier, position,
                                min_age, max_age, grade_country_ids, team_id=None, league_id=None,
                                min_career_years=None, max_career_years=None,
                                min_ovr=None, max_ovr=None):
    """my_player 행이 search_ai_players()에 걸린 필터를 통과하는지 검사
    — AI 선수 쪽 SQL WHERE와 정확히 같은 조건을 파이썬으로 재현한다
    (my_player는 딱 한 명이라 SQL에 태울 필요 없이 이렇게 검사하는 게
    더 간단하다)."""
    if continent:
        conn = get_conn()
        nc = conn.execute("SELECT continent FROM countries WHERE name=?",
                           (d.get("nationality"),)).fetchone()
        conn.close()
        if not nc or nc["continent"] != continent:
            return False
    if nat_country_name and d.get("nationality") != nat_country_name:
        return False
    if country_id and d.get("country_id") != country_id:
        return False
    # [2026-08 신설] 위 search_ai_players 본문에 리그 필터(l.id=?)를
    # 새로 추가한 것과 짝을 맞춘다.
    if league_id and d.get("league_id") != league_id:
        return False
    if tier and d.get("tier") != tier:
        return False
    if position and d.get("position") != position and not (
            _subp_enabled() and _subp_get(MY_PLAYER_ID) == position):   # [2026-10 주포·부포]
        return False
    if min_age is not None and (d.get("age") is None or d["age"] < min_age):
        return False
    if max_age is not None and (d.get("age") is None or d["age"] > max_age):
        return False
    # [2026-10 신설, 신민용 요청: "선수 검색 필터에 OVR 이상·이하"] AI 선수 쪽 p.ovr 조건과 같다.
    if min_ovr is not None and (d.get("ovr") is None or d["ovr"] < min_ovr):
        return False
    if max_ovr is not None and (d.get("ovr") is None or d["ovr"] > max_ovr):
        return False
    if grade_country_ids is not None and d.get("country_id") not in grade_country_ids:
        return False
    # [2026-08 신설] my_player는 ai_transfer_log 이력이 없어 "경력 포함"
    # 모드도 현재 소속팀만으로 검사한다(완벽하진 않지만 my_player는 딱
    # 한 명뿐이라 실사용 영향 미미).
    if team_id and d.get("team_id") != team_id:
        return False
    # [2026-08 신설] 경력(년) 필터 — AI 선수는 ai_player_ovr_history를
    # 세지만, my_player는 별도 테이블(my_player_ovr_history, player_id
    # 없이 year만 PK)에 같은 타이밍으로 쌓이므로 그걸 센다.
    if min_career_years is not None or max_career_years is not None:
        conn = get_conn()
        cnt = conn.execute("SELECT COUNT(*) AS c FROM my_player_ovr_history").fetchone()["c"]
        conn.close()
        if min_career_years is not None and cnt < min_career_years:
            return False
        if max_career_years is not None and cnt > max_career_years:
            return False
    return True


def _annotate_natteam(rows):
    """[2026-08 신설, 신민용 요청: "국대를 한 번이라도 뽑힌 선수들은
    은퇴든 현역이든 이름(식별코드)이 파란색으로 뜨게 해줘"] 지금 목록에
    있는 선수 id들 중 intl_squad(대회 내내 고정되는 26인 명단 — 한
    번이라도 그 행이 있다는 건 실제로 대표팀 명단에 뽑힌 적이 있다는
    뜻)에 걸리는 id를 한 번에 조회해 각 행에 has_natteam(bool)을 채워
    넣는다. natteam 필터(아래 search_ai_players의 natteam/natteam_year
    인자)와는 완전히 독립적 — 필터를 전혀 안 걸어도 이 표시는 항상
    계산된다(필터는 "국대만 보기"고, 이건 "누가 국대 출신인지 표시"다).

    [한계] intl_squad는 2026-08에 새로 생긴 테이블이라 그 이전에 이미
    끝났거나 진행 중이던 대회는 기록이 없다 — 그 이후 실제로 명단이
    한 번이라도 조회/시뮬레이션된 선수부터만 정확히 파란색으로 뜬다."""
    if not rows:
        return rows
    ids = [r["player_id"] for r in rows]
    conn = get_conn()
    ph = ",".join("?" * len(ids))
    # [2026-10] "국대 출신"(파란색) 표시는 A매치 명단 기준 — U-23 올림픽 명단은 뺀다(올림픽이 없으면 예전 문장).
    # [2026-10 신민용 요청: "올림픽 출신은 이름을 녹색으로, 단 다른 국제대회도 나갔으면 파란색 우선"]
    # 올림픽(예선·본선) 명단에 든 적이 있으면 has_olympic도 채운다 — 색 우선순위는 화면에서 정한다.
    from competition.olympics import olympic_tournament_ids as _oly_tids
    _oly = _oly_tids(conn)
    _oly_in = ",".join(str(int(i)) for i in sorted(_oly)) if _oly else ""
    _oly_x = f" AND tournament_id NOT IN ({_oly_in})" if _oly else ""
    found = {r["player_id"] for r in conn.execute(
        f"SELECT DISTINCT player_id FROM intl_squad WHERE player_id IN ({ph})" + _oly_x, ids).fetchall()}
    found_oly = set()
    if _oly:
        found_oly = {r["player_id"] for r in conn.execute(
            f"SELECT DISTINCT player_id FROM intl_squad WHERE player_id IN ({ph}) "
            f"AND tournament_id IN ({_oly_in})", ids).fetchall()}
    conn.close()
    for r in rows:
        r["has_natteam"] = r["player_id"] in found
        r["has_olympic"] = r["player_id"] in found_oly
    return rows


def _annotate_career_span(rows):
    """[2026-08 신설, 신민용 요청: "은퇴창 등급 자리에 은퇴 대신 이 선수가
    뛰었던 기간을 표시, 20XX년 은퇴 옆에 은퇴 나이도 표시"] ai_player_ovr_
    history(player_id, year, ovr — 매 시즌 종료 시 한 줄씩 쌓이는 아카이브,
    PK가 (player_id, year)라 한 해당 한 행)를 player_id로 그룹핑해 한 번에
    조회한다 — "2017, 2018, 2019 이렇게 3개 행이 있으면 3년"이라는 경력
    기준(신민용 확정)을 그대로 따른다. _annotate_natteam과 동일한 패턴
    (개별 선수마다 쿼리하지 않고 IN절로 한 번에 묶어 조회)으로, 각 행에
    career_start_year/career_end_year/career_years를 채워 넣는다. 이
    아카이브가 없던 시절부터 있던 구세이브 선수이거나 데뷔 첫 해 시즌
    종료를 아직 한 번도 못 맞은 선수는 기록이 0개일 수 있어 career_years=
    0/start·end=None으로 남는다(호출부가 이 경우를 대비해야 함)."""
    if not rows:
        return rows
    ids = [r["player_id"] for r in rows if r.get("player_id") is not None]
    spans = {}
    if ids:
        conn = get_conn()
        ph = ",".join("?" * len(ids))
        # [2026-09] year 조건을 같이 준다 — PK가 (year, player_id)로 바뀐 뒤
        # player_id 단독 조건은 sqlite_stat1이 있어야만(skip-scan) 빠르다.
        # _hist_year_clause 주석 참고.
        _yc_s, _yp_s = _hist_year_clause(conn)
        for row in conn.execute(
                f"SELECT player_id, MIN(year) AS min_y, MAX(year) AS max_y, COUNT(*) AS cnt "
                f"FROM hist.ai_player_ovr_history WHERE {_yc_s} AND player_id IN ({ph}) "
                f"GROUP BY player_id", (*_yp_s, *ids)).fetchall():
            spans[row["player_id"]] = (row["min_y"], row["max_y"], row["cnt"])
        conn.close()
    for r in rows:
        start_y, end_y, cnt = spans.get(r.get("player_id"), (None, None, 0))
        r["career_start_year"] = start_y
        r["career_end_year"] = end_y
        r["career_years"] = cnt
    return rows


def _natteam_filter_sql(natteam, natteam_year):
    """[2026-08 신설] natteam(국대 유무 필터 켜짐 여부)/natteam_year(특정
    연도, 없으면 '전체 — 어느 연도든 한 번이라도 뽑힌 적') 조합을 SQL
    조건 문자열 + 파라미터로 변환한다. natteam=False면 (조건 없음, [])를
    반환 — search_ai_players/search_retired_ai_players가 공유."""
    if not natteam:
        return "", []
    # [2026-10 신민용 요청: "국가대표 필터를 켰을 때 올림픽도 국대로 쳐야 한다"] 예전엔 U-23
    # 올림픽 명단을 뺐는데, 이제 올림픽(예선·본선) 명단도 국가대표로 센다 — 모든 intl_squad 그대로.
    if natteam_year:
        return (" AND {alias}.id IN (SELECT s.player_id FROM intl_squad s "
                "JOIN intl_tournaments t ON t.id=s.tournament_id WHERE t.year=?)", [natteam_year])
    return (" AND {alias}.id IN (SELECT player_id FROM intl_squad)", [])


def _team_ever_player_ids(conn, team_ids):
    """[2026-08 신설, 2026-08 확장] "이 팀(들)에서 뛴 적이 있는" 선수 id
    집합을 ai_transfer_log에서 구한다. team_ids는 팀 id 하나(int)여도,
    여러 팀 id의 리스트/집합(국가·리그 단위로 팀이 여러 개인 범위)이어도
    된다 — 아래에서 int면 리스트로 감싼다. [성능] ai_transfer_log.
    player_id엔 인덱스가 없고 (from_team_id, to_team_id) 복합 인덱스만
    있다 — 그래서 "선수마다 이 팀 이력이 있는지"를 상관 서브쿼리(EXISTS
    ... WHERE tl.player_id=p.id ...)로 짜면 ai_players 26만 행 x
    ai_transfer_log 9만 행 규모에서 사실상 매 행 풀스캔이 되어 극도로
    느려진다(실측: 3분 넘게 응답 없음). 대신 팀 id(들)로 인덱스를 태워 그
    팀(들)이 관여한 이적 기록만 먼저 뽑고(적은 수), 거기서 나온 player_id
    집합으로 p.id IN (...)을 거는 쪽이 훨씬 빠르다."""
    if isinstance(team_ids, int):
        team_ids = [team_ids]
    team_ids = list(team_ids)
    if not team_ids:
        return set()
    ph = ",".join("?" * len(team_ids))
    # [2026-08 버그수정] 오래된 이적은 ai_transfer_log_archive로 옮겨가
    # 있으므로(database._prune_ai_transfer_log), 이 필터도 원본 테이블만
    # 보면 "5시즌 넘게 이 팀 소속이 없었던" 선수를 놓친다 — 두 테이블을
    # 함께 조회한다.
    # [2026-10 성능, 신민용 리포트: "세계 기록실 필터 쓸 때 렉"] 예전 "from IN (...) OR
    # to IN (...)"은 인덱스가 (from_team_id, to_team_id) 하나뿐이라 to 쪽을 못 타고
    # 보관 표를 통째로 훑었다(22시즌 세이브 1.6초). to 쪽은 "from_team_id IN (모든 팀 id
    # + 0) AND to_team_id IN (...)"로 바꿔 같은 인덱스를 그대로 타게 한다(hist 연도 IN
    # 목록과 같은 기법, 19ms). from이 NULL인 행도 따로 챙긴다 — 결과는 동일.
    _all_from = "SELECT id FROM teams UNION ALL SELECT 0"
    out = set()
    for tbl in ("ai_transfer_log", "ai_transfer_log_archive"):
        rows = conn.execute(
            f"SELECT player_id FROM {tbl} WHERE from_team_id IN ({ph}) "
            f"UNION SELECT player_id FROM {tbl} WHERE from_team_id IN ({_all_from}) AND to_team_id IN ({ph}) "
            f"UNION SELECT player_id FROM {tbl} WHERE from_team_id IS NULL AND to_team_id IN ({ph})",
            team_ids * 3).fetchall()
        out.update(r["player_id"] for r in rows)
    return out


# [2026-11-27 신설, 신민용 요청: "선수 검색 국가(소속리그) 안 외국인 표시 옆에 유스 — 켜면 유스 출신만, 팀 기준 경력
# 포함해서"] 유스 출신 = 경력(지금 소속 + 이적 기록 — 현역·은퇴 모두)에 유스팀(모구단이 있는 팀 — B·C 같은 산하팀과
# U-21 등 가상 유스팀)이 있는 선수. 판정은 "팀 기준: 경력 포함" 토글과 상관없이 늘 경력으로 본다(유스 출신은 대개 지금은
# 유스팀에 없다). 팀을 하나 고르면 그 팀의 유스(그 팀이 유스팀이면 그 팀 자신 + 그 아래 유스팀, 1군이면 그 아래 유스팀
# 전부) 출신만 — 예: 레알 마드리드 + 유스 = 레알 마드리드 유스(카스티야·C·유스) 출신. 팀 필터 자체(지금 소속/경력)는 그대로.
def _vy_join_sql(with_virtual):
    """[2026-12-18 신설, 신민용 리포트: "군대팀 + 경력 포함 + 2000년인데 1명만 뜬다", "레알 마드리드 유스팀은 U-18·C·카스티야"]
    현역 선수 검색의 소속 조인. 리그 밖 가상 유스(U-15·U-18·U-21 — teams.league_id 없음, 세계 약 7.7만 명)에 지금 있는 선수는
    예전엔 리그 조인에 걸려 선수 검색에 한 명도 안 나왔다 — 제대 뒤 U-21로 돌아간 선수(군대팀 경력 검색), 지금 U-18에 있는
    레알 마드리드 유스 선수(유스 필터) 등. 팀을 골랐거나 "유스"를 켰을 때만 그 선수들도 넣는다(LEFT JOIN — 리그·나라 칸은 비고,
    _label_virtual_youth_rows가 팀 칸을 "모구단 U-18"로 바꾼다). 아무 팀도 안 고른 기본 검색은 예전 그대로(성인 팀 선수만)."""
    if with_virtual:
        return ("JOIN teams t ON p.team_id = t.id "
                "LEFT JOIN leagues l ON t.league_id = l.id "
                "LEFT JOIN countries cn ON l.country_id = cn.id ")
    return ("JOIN teams t ON p.team_id = t.id "
            "JOIN leagues l ON t.league_id = l.id "
            "JOIN countries cn ON l.country_id = cn.id ")


def _label_virtual_youth_rows(conn, rows):
    """리그 밖 가상 유스 소속 행 → team_name "모구단 U-18/U-21"(나이 기준, _youth_stage_name), league_name "유스". 읽기 전용."""
    vt = [r.get("team_id") for r in rows if r.get("team_id") and r.get("league_id") is None]
    if not vt:
        return
    labels = _youth_team_labels(conn, vt)
    aff = _youth_aff_parent(list(labels))
    for r in rows:
        lab = labels.get(r.get("team_id")) if r.get("league_id") is None else None
        if lab:
            r["team_name"] = _youth_stage_name(lab[0], r.get("age"), aff.get(r.get("team_id"), False))
            r["league_name"] = "유스"


_VY_TEAMS_SQL = "SELECT id FROM teams WHERE classification_status='VIRTUAL_YOUTH'"


def _youth_team_set_sql(conn, team_id=None):
    """"유스" 필터에 쓸 유스팀 id 목록 SQL(정수 목록 또는 서브쿼리).
    [2026-12-25 신민용 확정] 유스 = 리그 밖 가상 유스(U-18·U-21)만. B·C팀은 성인 리그를 뛰므로 현역이다(2026-12-18 규칙 대체).
    팀을 고르면(1군·B팀 무엇이든) 그 모구단의 U-18·U-21."""
    if not team_id:
        return _VY_TEAMS_SQL
    par = {}
    for tid, pid in conn.execute("SELECT id, parent_team_id FROM teams WHERE parent_team_id IS NOT NULL").fetchall():
        par[tid] = pid
    team_id = int(team_id)
    for _ in range(4):           # 유스팀이면 맨 위 모구단으로 올라간다
        if team_id in par and par[team_id]:
            team_id = int(par[team_id])
        else:
            break
    ys = set()
    frontier = {team_id}
    for _ in range(4):   # 유스 사슬은 많아야 몇 단계
        nxt = {t for t, p in par.items() if p in frontier} - ys
        if not nxt:
            break
        ys |= nxt
        frontier = nxt
    ys &= {r[0] for r in conn.execute(_VY_TEAMS_SQL).fetchall()}
    return ",".join(str(int(t)) for t in sorted(ys)) or "-1"


def _youth_origin_sql(conn, team_id, team_col, id_col):
    """WHERE에 붙일 조건 — (지금/마지막 소속팀이 그 유스팀) 또는 (그 유스팀에서 나간 이적 기록이 있음 — 승격·이적·임대·
    입대 등 유스팀을 떠나는 일은 전부 이적 기록에 from 팀으로 남는다). 유스팀으로 들어온 기록(to 쪽)은 따로 보지 않는다 —
    들어온 선수는 아직 거기 있거나(지금 소속), 거기서 은퇴했거나(마지막 소속), 떠난 기록이 from 쪽에 남아 결과가 같다
    (실측 0명 차이). to 쪽은 색인이 없어 보관 기록 전체를 훑어 40시즌 세이브에서 16초 걸렸다(from 쪽은 색인)."""
    ys = _youth_team_set_sql(conn, team_id)
    parts = [f"SELECT player_id FROM {tbl} WHERE from_team_id IN ({ys})"
             for tbl in ("ai_transfer_log", "ai_transfer_log_archive")]
    return f" AND ({team_col} IN ({ys}) OR {id_col} IN ({' UNION '.join(parts)}))"


_YOUTH_ALUMNI_CACHE = {}


def _youth_alumni(conn):
    """[2026-11-27 성능] 팀을 안 고른 "유스" 필터용 — (유스팀에서 나간 이적 기록이 있는 선수 id 집합, 유스팀 id 집합).
    이적 기록 두 표의 마지막 줄 번호·팀 수가 같으면 다시 만들지 않는다(세이브를 읽으면 비운다). 판정 규칙은
    _youth_origin_sql과 같다(from 쪽 + 지금/마지막 소속은 호출부가 본다)."""
    try:
        key = (conn.execute("SELECT MAX(rowid) FROM ai_transfer_log").fetchone()[0],
               conn.execute("SELECT MAX(rowid) FROM ai_transfer_log_archive").fetchone()[0],
               conn.execute("SELECT COUNT(*), MAX(id) FROM teams").fetchone()[:])
    except Exception:
        key = None
    hit = _YOUTH_ALUMNI_CACHE.get("all")
    if key is not None and hit is not None and hit[0] == key:
        return hit[1]
    ys = {r[0] for r in conn.execute(_VY_TEAMS_SQL).fetchall()}
    alumni = set()
    for tbl in ("ai_transfer_log", "ai_transfer_log_archive"):
        try:
            alumni.update(r[0] for r in conn.execute(
                f"SELECT player_id FROM {tbl} WHERE from_team_id IN ({_VY_TEAMS_SQL})"))
        except Exception:
            pass
    val = (alumni, ys)
    if key is not None:
        _YOUTH_ALUMNI_CACHE["all"] = (key, val)
    return val


def _youth_ids_in_year(conn, team_id, year):
    """[2026-12-25] 그 해 그 구단 U-18·U-21에 있던 선수 — 유스는 시즌 기록이 없어, 그 해 OVR 기록이 있고 성인 시즌 기록은
    없으며 (지금 그 유스에 있거나, 그 해 이후에 그 유스에서 나간) 선수로 판정한다."""
    ys = _youth_team_set_sql(conn, team_id)
    cand = {r[0] for r in conn.execute(f"SELECT id FROM ai_players WHERE team_id IN ({ys})").fetchall()}
    cand |= {r[0] for r in conn.execute(f"SELECT id FROM ai_players_retired WHERE last_team_id IN ({ys})").fetchall()}
    for tbl in ("ai_transfer_log", "ai_transfer_log_archive"):
        cand |= {r[0] for r in conn.execute(
            f"SELECT player_id FROM {tbl} WHERE from_team_id IN ({ys}) AND year>=?", (year,)).fetchall()}
    out, cand = set(), sorted(cand)
    for k in range(0, len(cand), 500):
        part = cand[k:k + 500]
        ph = ",".join("?" * len(part))
        had = {r[0] for r in conn.execute(
            f"SELECT player_id FROM hist.ai_player_ovr_history WHERE year=? AND player_id IN ({ph})", (year, *part))}
        adult = {r[0] for r in conn.execute(
            f"SELECT player_id FROM hist.ai_player_season_stats WHERE year=? AND player_id IN ({ph})", (year, *part))}
        out |= had - adult
    return out


def _fetch_youth_filtered(conn, q, params, want, id_key, team_key):
    """ORDER BY …(LIMIT 없음) 쿼리를 앞에서부터 읽으며 유스 기록(_youth_alumni)이 있는 선수만 want개까지 — 순서는 쿼리 그대로.
    [2026-12-25 성능] 예전 LIMIT/OFFSET 쪽 나눔은 쪽마다 앞부분을 다시 읽었다 — 한 커서로 이어 읽는다."""
    alumni, ys = _youth_alumni(conn)
    out = []
    cur = conn.execute(q, params)
    while len(out) < want:
        rows = cur.fetchmany(4000)
        if not rows:
            break
        for r in rows:
            if r[id_key] in alumni or r[team_key] in ys:
                out.append(r)
                if len(out) >= want:
                    break
    cur.close()
    return out


def _my_player_youth_ok(team_id=None, career=False):
    """내 선수가 "유스" 필터에 드는지 — 지금 가상 유스 소속(career=True면 예전 유스 기록도)."""
    conn = get_conn()
    try:
        ys = _youth_team_set_sql(conn, team_id)
        r = conn.execute(f"SELECT 1 FROM my_player WHERE id=1 AND vy_team_id IN ({ys})").fetchone()
        if r or not career:
            return r is not None
        r = conn.execute(f"SELECT 1 FROM my_youth_history WHERE team_id IN ({ys}) LIMIT 1").fetchone()
        return r is not None
    except Exception:
        return False


def _scope_team_ids(conn, country_id=None, league_id=None, team_id=None):
    """[2026-08 신설, 신민용 리포트: "은퇴 상태에서 국가(소속리그)/리그를
    선택해도(팀까지 구체적으로 고르지 않으면) 전혀 다른 나라 선수가 뜬다"]
    국가(소속리그)/리그/팀 3단계 필터를 팀 id 리스트 하나로 합친다 —
    search_ai_players/search_retired_ai_players가 공유. 가장 구체적인
    조건 하나만 쓰면 되므로 team_id가 있으면 그것만, 없고 league_id가
    있으면 그 리그 소속 팀 전부, 그것도 없고 country_id만 있으면 그
    나라의 모든 리그(부수 불문) 소속 팀 전부를 반환한다. 셋 다 없으면
    None(필터를 아예 안 건다는 뜻 — 매치 0건을 뜻하는 빈 리스트와
    구분해야 해서 None으로 둔다)."""
    if team_id:
        return [team_id]
    if league_id:
        rows = conn.execute("SELECT id FROM teams WHERE league_id=?", (league_id,)).fetchall()
        return [r["id"] for r in rows]
    if country_id:
        rows = conn.execute(
            "SELECT t.id FROM teams t JOIN leagues l ON t.league_id=l.id WHERE l.country_id=?",
            (country_id,)).fetchall()
        return [r["id"] for r in rows]
    return None


# ── [2026-10 성능, 신민용 리포트: "AI 인물 100만 명 넘으니 세계 기록실 딜레이"] ──
# 선수 검색 이름 입력. 예전 조건 "p.name LIKE ? OR p.nationality LIKE ? OR (팀/국가/지정
# 이름 id 목록)"은 앞의 두 LIKE 때문에 인덱스를 못 타 글자마다 표 전체(현역 26만·은퇴
# 27만+)를 읽었다(실측 한 글자 120~165ms, "AI1"처럼 거의 안 걸리는 글자일수록 끝까지 읽음).
# 두 LIKE를 같은 뜻의 "값 목록"으로 바꾼다:
#   · 이름 — 실명 폐지 뒤 이름이 있는 선수는 수백 명뿐이라 빈 이름을 뺀 부분 인덱스만
#     훑어 id를 모은다(database.idx_*_name_nonempty).
#   · 국적 — 국적 값은 국가 이름이라 "국가 표에서 LIKE로 고른 이름 IN (…)"과 같다. 혹시
#     국가 표에 없는 값이 섞여 있으면 그 값들도 따로 LIKE로 걸러 목록에 넣는다(아래 캐시).
#   · (은퇴) 마지막 팀명 — 팀 표의 이름 + 팀 표에 없는 옛 이름(캐시)에서 LIKE로 고른다.
# 결과 집합은 완전히 같고, 각 조건이 인덱스를 탄다. 걸리는 선수가 아주 많으면(예: "FC")
# 예전처럼 OVR 순 인덱스로 위에서부터 읽는 게 빠르므로 개수를 세어 정렬 방식을 고른다.
_NAME_SEARCH_DENSE = 20000
_EXTRA_VALUE_CACHE: dict = {}


def _state_sig(conn):
    try:
        r = conn.execute("SELECT current_year, current_day FROM season_state WHERE id=1").fetchone()
        return (r[0], r[1]) if r else None
    except Exception:
        return None


def _values_outside(conn, table, col, ref_sql):
    """table.col에 있는데 ref_sql(값 목록 SELECT)에는 없는 값들 — 하루(게임 날짜) 단위 캐시.
    값이 바뀌는 건 시즌 진행(새 선수·은퇴)과 국적 편집(국가 이름만 허용)뿐이다."""
    key = (table, col, _state_sig(conn))
    hit = _EXTRA_VALUE_CACHE.get(key)
    if hit is None:
        hit = [r[0] for r in conn.execute(
            f"SELECT DISTINCT {col} FROM {table} WHERE {col} IS NOT NULL AND {col} != '' "
            f"AND {col} NOT IN ({ref_sql})").fetchall()]
        for k in [k for k in _EXTRA_VALUE_CACHE if k[:2] == key[:2]]:
            _EXTRA_VALUE_CACHE.pop(k, None)
        _EXTRA_VALUE_CACHE[key] = hit
    return hit


def _like_filter_py(values, needle):
    """SQLite LIKE '%needle%'와 같은 판정(ASCII만 대소문자 무시)을 파이썬에서."""
    def _fold(x):
        return "".join(ch.lower() if ch.isascii() else ch for ch in x)
    n = _fold(needle)
    return [v for v in values if n in _fold(v)]


def _name_hit_terms(conn, table, alias, needle, team_ids=None, last_team=False):
    """이름 입력 조건을 인덱스를 타는 OR 조건 목록으로 — (조건 문자열 목록, 파라미터)."""
    like = f"%{needle}%"
    terms, params = [], []
    named = [r[0] for r in conn.execute(
        f"SELECT id FROM {table} WHERE name != '' AND name LIKE ?", (like,)).fetchall()]
    nats = [r[0] for r in conn.execute(
        "SELECT name FROM countries WHERE name LIKE ?", (like,)).fetchall()]
    nats += _like_filter_py(_values_outside(conn, table, "nationality", "SELECT name FROM countries"), needle)
    if last_team:
        lts = [r[0] for r in conn.execute(
            "SELECT DISTINCT name FROM teams WHERE name LIKE ?", (like,)).fetchall()]
        lts += _like_filter_py(_values_outside(conn, table, "last_team_name", "SELECT name FROM teams"), needle)
        if lts:
            terms.append(f"{alias}.last_team_name IN (%s)" % ",".join("?" * len(lts))); params += lts
    if team_ids:
        terms.append(f"{alias}.team_id IN (%s)" % ",".join("?" * len(team_ids))); params += list(team_ids)
    if nats:
        terms.append(f"{alias}.nationality IN (%s)" % ",".join("?" * len(nats))); params += nats
    if named:
        terms.append(f"{alias}.id IN (%s)" % ",".join("?" * len(named))); params += named
    return terms, params


def _name_hits_dense(conn, table, alias, terms, params):
    """OR 조건에 걸리는 행이 _NAME_SEARCH_DENSE 이상인가(정렬 방식 선택용)."""
    if not terms:
        return False
    n = conn.execute(
        f"SELECT COUNT(*) FROM (SELECT 1 FROM {table} {alias} WHERE " + " OR ".join(terms)
        + f" LIMIT {_NAME_SEARCH_DENSE})", params).fetchone()[0]
    return n >= _NAME_SEARCH_DENSE


def search_retired_ai_players(name_query=None, continent=None, nat_country_id=None,
                                position=None, min_age=None, max_age=None, limit=200,
                                natteam=False, natteam_year=None, team_id=None,
                                country_id=None, league_id=None, team_mode="current",
                                name_mode="all", custom_named_only=False,
                                min_career_years=None, max_career_years=None,
                                foreign_only=False, managing_only=False,
                                min_ovr=None, max_ovr=None, youth_only=False, only_ids=None):
    """[2026-12-18] only_ids(집합)가 있으면 그 선수만 — 팀 기준 경력 포함 + 연도(search_ai_players의 그 해 그 팀 선수)를
    LIMIT 앞에서 거르려고. 예전엔 LIMIT(전성기 OVR 상위 200명) 뒤에 따로 걸러, 그 해 선수가 상위 200명 밖이면 빠졌다.
    [2026-11-27] youth_only=True면 유스 출신만(_youth_origin_sql — 마지막 소속팀 또는 이적 기록, team_id가 있으면 그 팀 유스).
    [2026-10 신설, 신민용 요청] managing_only=True면 지금 감독으로 일하는(클럽 또는
    대표팀 현직 — managers.status 'club'/'nation', 은퇴 안 함) 은퇴 선수만 남긴다.
    상세 화면의 "소속팀: 🧑‍💼 감독 — …" 표시와 같은 기준이다.

    [2026-08 신설/수정, 신민용 요청: "은퇴한 선수도 차후 검색할 수
    있어야 해" / "필터에 현역·은퇴 버튼"] ai_players_retired(은퇴 스냅샷
    아카이브)에서 검색한다. 등급/부수 필터는 은퇴 선수엔 저장돼 있지 않아
    여전히 적용 대상이 아니다. search_ai_players(status="active")가 club
    필터 없을 때 결과에 섞던 예전 동작은 없앴다 — 이제 "현역"/"은퇴"
    버튼으로 명시적으로 나뉜다(search_ai_players(status="retired")가 이
    함수를 그대로 호출).
    name_query는 완전한 4자리 코드면 id로 단건 조회, 아니면 실명/국적/
    마지막 소속팀명을 SQL LIKE로 직접 매칭(등급/부수 무관하게 정확).
    반환 dict는 team_id 등 소속팀 관련 필드가 전부 None — 호출부(UI)가
    이를 보고 "은퇴했습니다"로 렌더링해야 한다. is_retired=True로 표시.

    [2026-08 버그수정, 신민용 리포트: "국가(소속리그) 대한민국·리그
    K리그1을 선택했는데 은퇴 직전 팀도 K리그1이 아니고 경력에도 K리그1
    팀이 없는 선수가 뜬다"] 이 함수엔 원래 country_id/league_id 자체가
    없어서, "팀"까지 구체적으로 고르지 않으면(리그만 고르고 팀은 "전체")
    그 선택이 통째로 무시되던 게 원인이었다 — team_id와 함께 country_id/
    league_id도 받아 _scope_team_ids로 팀 id 목록으로 합친 뒤 실제로
    필터링한다.
    [2026-08 신설, 신민용 요청: "팀 기준: 경력 포함이 은퇴 검색에도
    적용되게, 꺼져 있으면 마지막 소속팀(은퇴 직전 팀) 기준으로, 켜져
    있으면 경력에 그 팀(들)이 있으면 다 뜨게"] team_mode="current"(기본)
    면 은퇴 시점 마지막 소속팀(r.last_team_id)만 범위 안에 있는지 보고,
    "career"면 ai_transfer_log에 그 범위의 팀이 한 번이라도 등장한
    선수까지 포함한다(마지막 소속팀 자체도 포함되도록 OR로 묶음). 이전엔
    은퇴 검색이 team_id 필터에 한해 무조건 "career" 취급이었는데, 이제
    현역과 똑같이 이 토글을 따른다."""
    conn = get_conn()
    _name_sparse = False    # [2026-10 성능] 이름 입력에 걸린 선수가 적은가(정렬 방식 선택)
    _scope_ids = None

    decoded_pid = _decode_ai_code(name_query) if name_query else None
    # [2026-10 신민용 요청: "은퇴한 선수 OVR은 좌측에 최고점 OVR로"] 목록의 OVR은 전성기
    # OVR(peak_ovr, 없으면 은퇴 시 OVR), 정렬도 그 기준. 은퇴 시 OVR은 final_ovr로 남긴다.
    q = ("SELECT r.id as player_id, r.name, r.position, "
         "MAX(COALESCE(r.peak_ovr,0), COALESCE(r.ovr,0)) as ovr, r.ovr as final_ovr, r.age, "
         "r.nationality as nationality, nc.flag as nat_flag, "
         "r.last_team_id, r.last_team_name, r.retirement_year, "
         "cust.custom_name as custom_name "
         "FROM ai_players_retired r "
         "LEFT JOIN countries nc ON nc.name = r.nationality "
         "LEFT JOIN teams lt ON lt.id = r.last_team_id "
         "LEFT JOIN leagues ll ON ll.id = lt.league_id "
         "LEFT JOIN countries lc ON lc.id = ll.country_id "
         "LEFT JOIN ai_player_custom_names cust ON cust.player_id = r.id "
         "WHERE 1=1")
    params = []
    from youth.virtual_youth import youth_only_retired
    _, _hidden, _vy_last = youth_only_retired(conn)   # [2026-12-25] 유스만 하고 나간 선수(예전 보관분)는 안 보인다
    if _hidden:
        q += f" AND r.id NOT IN ({','.join(str(int(x)) for x in _hidden)})"
    _youth_now = bool(youth_only) and team_mode != "career"   # "유스"만 = 마지막 소속이 유스팀
    if decoded_pid is not None:
        q += " AND r.id=?"; params.append(decoded_pid)
    else:
        if continent:
            q += " AND nc.continent=?"; params.append(continent)
        # [2026-09 신설, 신민용 요청: "국가(소속리그) 상자에 외국인 표시
        # on/off"] search_ai_players(현역)와 동일한 원칙 — 국적이 마지막
        # 소속팀 리그의 국가명과 다른 선수만 남긴다. 은퇴 선수는
        # last_team_id가 "은퇴 직전 마지막 소속팀"이라 그 팀의 리그
        # 국가를 기준으로 판정한다.
        if foreign_only:
            # [2026-10 버그수정, 신민용 리포트: "군대 선수가 다 외국인으로 뜬다"] 군팀 리그의 나라는
            # 가상 국가 "군대"지만 선수는 전원 대한민국 국민 — 자국 선수로 본다(감독 국적과 같은 규칙,
            # military_service.manager_nationality_for).
            q += (" AND (r.nationality IS NULL OR lc.name IS NULL OR r.nationality != "
                  "(CASE WHEN lc.name = ? THEN ? ELSE lc.name END))")
            from constants import MILITARY_COUNTRY as _MC, MILITARY_TARGET_NATIONALITY as _MTN
            params += [_MC, _MTN]
        if nat_country_id:
            nat_row = conn.execute("SELECT name FROM countries WHERE id=?", (nat_country_id,)).fetchone()
            if not nat_row:
                conn.close()
                return []
            q += " AND r.nationality=?"; params.append(nat_row["name"])
        if position:
            if _subp_enabled():   # [2026-10 주포·부포] 부포로도 검색(스위치 OFF면 예전 SQL 그대로)
                q += (" AND (r.position=? OR r.id IN (SELECT player_id FROM " + _subp_search_table() +
                      " WHERE position=?))"); params.extend([position, position])   # [2026-11-25] V2면 새 표
            else:
                q += " AND r.position=?"; params.append(position)
        if min_age is not None:
            q += " AND r.age>=?"; params.append(min_age)
        if max_age is not None:
            q += " AND r.age<=?"; params.append(max_age)
        # [2026-10 신설, 신민용 요청: "OVR 이상·이하 필터"] 은퇴 선수 목록의 OVR 칸과 같은 값
        # (전성기와 은퇴 시점 중 높은 쪽 — 위 SELECT의 ovr)으로 거른다.
        if min_ovr is not None:
            q += " AND MAX(COALESCE(r.peak_ovr,0), COALESCE(r.ovr,0)) >= ?"; params.append(min_ovr)
        if max_ovr is not None:
            q += " AND MAX(COALESCE(r.peak_ovr,0), COALESCE(r.ovr,0)) <= ?"; params.append(max_ovr)
        # [2026-08 신설, 신민용 요청: "선수 검색 필터에 경력(년) 필터도
        # 0~99 기본값으로"] ai_player_ovr_history에 이 선수 id로 쌓인
        # 행 수(=몇 년치 시즌을 뛰었는지, _annotate_career_span과 동일
        # 기준)로 거른다.
        # [2026-09 성능 수정, 감사 5위] 예전엔 이 조건이
        #   (SELECT COUNT(*) FROM hist.ai_player_ovr_history h WHERE h.player_id=r.id)
        # 라는 상관 서브쿼리라서, 후보 행 하나하나마다 히스토리 DB를 다시
        # 세야 했다 — ai_players_retired만 실측 369,238행이고 매년 계속
        # 늘어나므로, 이 필터를 다른 조건 없이 단독으로 걸면 사실상 전수
        # 스캔이었다. 같은 값을 ai_players_retired.career_years 컬럼에
        # 미리 채워두고(database.refresh_career_years — 매 시즌 전환마다
        # 실제 이력 기준으로 재계산) 여기선 인덱스 비교만 한다. 컬럼의
        # 정의가 예전 서브쿼리와 글자 그대로 같으므로 검색 결과는 동일하다.
        if min_career_years is not None:
            q += " AND COALESCE(r.career_years, 0) >= ?"
            params.append(min_career_years)
        if max_career_years is not None:
            q += " AND COALESCE(r.career_years, 0) <= ?"
            params.append(max_career_years)
        if custom_named_only:
            q += " AND cust.custom_name IS NOT NULL AND cust.custom_name != ''"
        # [2026-12-25 성능] 유스 조건은 대상 id를 먼저 뽑아 건다 — 은퇴 표에는 마지막 팀 색인이 없어 전체를 훑었다.
        if _youth_now or (youth_only and team_id):
            if team_id:
                _ys = {r[0] for r in conn.execute(
                    f"SELECT id FROM teams WHERE id IN ({_youth_team_set_sql(conn, team_id)})").fetchall()}
                _yids = {p for p, t in _vy_last.items() if t in _ys}
                if not _youth_now and _ys:   # 경력 포함 — 그 유스에서 나간 선수까지
                    _ph = ",".join(str(int(x)) for x in _ys)
                    for _tbl in ("ai_transfer_log", "ai_transfer_log_archive"):
                        _yids.update(r[0] for r in conn.execute(
                            f"SELECT player_id FROM {_tbl} WHERE from_team_id IN ({_ph})").fetchall())
            else:
                _yids = set(_vy_last)
            if not _yids:
                conn.close()
                return []
            q += f" AND r.id IN ({','.join(str(int(x)) for x in _yids)})"
            _name_sparse = True
        if only_ids is not None:     # [2026-12-18] 그 해 그 팀 선수(팀 기준 경력 포함 + 연도)
            if not only_ids:
                conn.close()
                return []
            q += f" AND r.id IN ({','.join(str(int(x)) for x in only_ids)})"
        if managing_only:
            q += (" AND r.id IN (SELECT from_player_id FROM managers"
                  " WHERE from_player_id IS NOT NULL AND retired=0"
                  " AND status IN ('club','nation'))")
        if name_query:
            needle = name_query.strip()
            if needle:
                like = f"%{needle}%"
                # [2026-08 신설, 신민용 요청: "이름이 팀/국적 등과 겹쳐서
                # 충돌나는게 불편하다"] name_mode="code"(필터가 "이름"일
                # 때)면 이 선수 자신의 식별용 필드(내가 지어준 이름)만
                # 매칭하고, 국적/마지막 소속팀명은 아예 제외한다.
                if name_mode == "code":
                    # [2026-10 성능] 지정 이름 표(작음)에서 먼저 id를 뽑는다 — 결과는 같다.
                    _ids_c = [rr[0] for rr in conn.execute(
                        "SELECT player_id FROM ai_player_custom_names WHERE custom_name LIKE ?",
                        (like,)).fetchall()]
                    q += (" AND r.id IN (%s)" % ",".join("?" * len(_ids_c))) if _ids_c else " AND 0"
                    params += _ids_c
                    _name_sparse = True
                else:
                    # [2026-09 성능수정, 위 search_ai_players의 같은 자리
                    # 주석 참고 — 신민용 리포트 "은퇴 검색도 마찬가지"]
                    # cust.custom_name만 조인된 표의 컬럼이라, 이것 때문에
                    # 은퇴 아카이브 전수를 ai_player_custom_names와 조인한
                    # 뒤에야 LIKE를 평가할 수 있었다. 커스텀 이름은 내가
                    # 직접 지어준 것만 있는 아주 작은 표이므로 먼저 id
                    # 목록으로 뽑아두고, 본 쿼리는 r 자신의 컬럼만 본다
                    # (r.name/r.nationality/r.last_team_name은 원래부터
                    # 같은 표의 컬럼이라 그대로 둔다). 결과는 동일하다.
                    _like_custom = [rr["player_id"] for rr in conn.execute(
                        "SELECT player_id FROM ai_player_custom_names WHERE custom_name LIKE ?",
                        (like,)).fetchall()]
                    # [2026-10 성능] r.name / r.nationality / r.last_team_name LIKE → 같은 뜻의
                    # 값 목록(인덱스) — _name_hit_terms 주석 참고. 결과는 같다.
                    _or, _op = _name_hit_terms(conn, "ai_players_retired", "r", needle, last_team=True)
                    if _like_custom:
                        _or.append("r.id IN (%s)" % ",".join("?" * len(_like_custom)))
                        _op += _like_custom
                    _name_sparse = not _name_hits_dense(conn, "ai_players_retired", "r", _or, _op)
                    q += (" AND (" + " OR ".join(_or) + ")") if _or else " AND 0"
                    params += _op
        _nt_sql, _nt_params = _natteam_filter_sql(natteam, natteam_year)
        if _nt_sql:
            q += _nt_sql.format(alias="r"); params += _nt_params
        # [2026-08 수정, 신민용 리포트: "국가(소속리그)/리그를 골라도 팀을
        # 구체적으로 안 고르면 필터가 통째로 무시된다"] country_id/
        # league_id/team_id를 _scope_team_ids로 팀 id 목록 하나로 합쳐
        # 필터한다(가장 구체적인 것 우선 — team_id > league_id >
        # country_id). 셋 다 없으면 _scope_ids가 None이라 필터 없음.
        # 스코프는 있는데 실제 팀이 0개면(이론상 거의 없지만) 빈 결과로
        # 즉시 반환.
        # [2026-08 수정, 신민용 요청: "경력 포함이 꺼져 있으면 마지막
        # 소속팀(은퇴 직전 팀) 기준, 켜져 있으면 경력에 있으면 다 뜨게"]
        # team_mode="current"(기본)면 r.last_team_id만 보고, "career"면
        # 거기에 더해 ai_transfer_log에 그 범위 팀이 한 번이라도 등장한
        # 선수까지 OR로 포함한다.
        # [2026-12-11 신민용 리포트: "울산 HD FC + 경력 포함 + 유스 + 은퇴로 찾으면 울산 U-21 출신이 안 뜬다"] 팀을 고르고
        # "유스"를 켜면 위 _youth_origin_sql이 이미 "그 팀 유스 출신"으로 좁힌다 — 여기서 팀 범위(마지막 소속/경력에 그
        # 1군이 있어야 함)까지 AND로 걸면 1군에 못 올라가고 다른 팀으로 데뷔한 유스 출신(대부분)이 전부 빠졌다.
        _scope_ids = (None if (youth_only and team_id) else
                      _scope_team_ids(conn, country_id=country_id, league_id=league_id, team_id=team_id))
        if _youth_now and _scope_ids:   # 나라·리그 범위는 그 팀들의 U-18·U-21로 옮겨 본다
            _set = set(_scope_ids)
            _scope_ids = [r[0] for r in conn.execute(
                "SELECT id, parent_team_id FROM teams WHERE classification_status='VIRTUAL_YOUTH'").fetchall()
                if r[1] in _set]
        if _scope_ids is not None:
            if not _scope_ids:
                conn.close()
                return []
            ph = ",".join("?" * len(_scope_ids))
            if team_mode == "career":
                _ever_ids = _team_ever_player_ids(conn, _scope_ids)
                if _ever_ids:
                    ph2 = ",".join("?" * len(_ever_ids))
                    q += f" AND (r.last_team_id IN ({ph}) OR r.id IN ({ph2}))"
                    params += list(_scope_ids) + list(_ever_ids)
                else:
                    q += f" AND r.last_team_id IN ({ph})"; params += list(_scope_ids)
            else:
                q += f" AND r.last_team_id IN ({ph})"; params += list(_scope_ids)
    # [2026-08] 위 search_ai_players와 같은 이유로 동점자 순서를 id로 고정.
    # [2026-10 성능] 정렬은 peak_ovr 인덱스(idx_ai_players_retired_peak_id)를 타게 컬럼
    # 그대로 쓴다 — 은퇴 기록 시점과 최초 백필에서 peak_ovr은 항상 max(peak, ovr)로 채워진다.
    # 단, 팀/리그/국가 범위 필터가 있으면 대상이 적어 인덱스 순회보다 바로 정렬이 빠르다
    # (실측 401ms → 60ms) — "+r.peak_ovr"로 정렬 인덱스만 끈다(순서는 동일).
    # [2026-10 성능] 이름 입력으로 걸린 선수가 적을 때도 같은 이유로 바로 정렬(_name_hits_dense).
    q += (" ORDER BY +r.peak_ovr DESC, r.id"
          if (decoded_pid is None and (_scope_ids is not None or _name_sparse))
          else " ORDER BY r.peak_ovr DESC, r.id")
    if youth_only and not _youth_now and not team_id and decoded_pid is None:
        rows = [dict(row) for row in _fetch_youth_filtered(conn, q, params, limit, "player_id", "last_team_id")]
    else:
        params.append(limit)
        rows = [dict(row) for row in conn.execute(q + " LIMIT ?", params).fetchall()]
    conn.close()
    _annotate_natteam(rows)
    _annotate_career_span(rows)
    # [2026-10 선출 감독] 감독이 된 은퇴 선수 — 목록에 "감독 전향" 표시용(일괄 조회).
    from database import get_player_manager_ids
    _became = get_player_manager_ids([r.get("player_id") or r.get("id") for r in rows])
    for r in rows:
        r["team_id"] = None
        r["team_name"] = None
        r["league_id"] = None
        r["league_name"] = None
        r["tier"] = None
        r["country_id"] = None
        r["country"] = None
        r["flag"] = None
        r["grade"] = None
        r["is_retired"] = True
        r["manager_id"] = _became.get(r.get("player_id") or r.get("id"))
    return rows


def _decode_ai_code(text):
    """[2026-08 신설] constants.ai_player_code(id)의 정확한 역함수 —
    "AI0001"이나 접두 없는 "0001"(대소문자 무관)을 원래 player_id로
    되돌린다. 36진수 알파벳(0-9,A-Z) 밖의 문자가 섞여 있거나 길이가
    범위를 벗어나면 코드가 아니라고 보고 None을 반환한다(팀명/국적
    검색어와 혼동 방지).

    [2026-09 수정] constants.ai_player_code가 36^4를 넘는 id에 대해
    5자리 이상으로 늘어나게 바뀌었다(그 함수 정의부의 코드 중복 버그
    주석 참고) — 여기도 4자 고정 검사를 4~7자 범위로 넓힌다. 4자리
    코드의 해석은 예전과 완전히 동일하다."""
    from constants import _AI_CODE_DIGITS
    s = text.strip().upper()
    if s.startswith("AI"):
        s = s[2:]
    if not (4 <= len(s) <= 7) or any(ch not in _AI_CODE_DIGITS for ch in s):
        return None
    n = 0
    for ch in s:
        n = n * 36 + _AI_CODE_DIGITS.index(ch)
    return n


def search_ai_players(name_query=None, continent=None, country_id=None, nat_country_id=None,
                       grade=None, tier=None, position=None, min_age=None, max_age=None,
                       status="active", limit=200, natteam=False, natteam_year=None,
                       team_id=None, team_mode="current", league_id=None, name_mode="all",
                       custom_named_only=False, min_career_years=None, max_career_years=None,
                       foreign_only=False, team_year=None, managing_only=False,
                       min_ovr=None, max_ovr=None, youth_only=False):
    """[2026-10] managing_only: status="retired"일 때만 쓰인다 — search_retired_ai_players 참고.
    [2026-11-27] youth_only=True면 유스 출신만(_youth_origin_sql 주석 — 팀을 고르면 그 팀 유스 출신).

    [2026-08 수정, 신민용 요청: "국가와 국적을 나눠야 한다, 대륙은
    국적과 연관되어 있게"] 대륙(continent)/국적(nat_country_id)은 이제
    선수의 실제 국적(ai_players.nationality) 기준이고, 국가(country_id)는
    기존처럼 '현재 소속팀이 뛰는 나라'(클럽 리그 기준, search_teams와
    동일 UX) — 둘은 서로 독립적인 필터라 외국인 용병도 정확히 찾을 수
    있다. 등급/부수/포지션은 그대로 소속팀(클럽) 기준. min_age/max_age는
    ai_players.age 범위 필터.

    [2026-08 신설, 신민용 요청: "필터에 현역/은퇴 버튼"] status="active"
    (기본)면 현역만, "retired"면 은퇴 아카이브만 검색한다 — 은퇴 선수는
    소속팀이 없으므로 status="retired"일 땐 등급/부수 필터가 의미 없다
    (자연히 빈 결과가 될 뿐, 따로 막지 않음). my_player는 은퇴 개념이
    없어 status="retired"일 땐 결과에서 제외된다.
    [2026-08 버그수정] country_id/league_id/team_mode는 이제 status와
    무관하게 항상 search_retired_ai_players로도 그대로 넘어간다 —
    예전엔 status="retired"일 때 이 셋을 아예 전달하지 않아 "국가
    (소속리그)/리그"를 골라도 은퇴 검색 결과가 걸러지지 않는 버그가
    있었다(팀을 구체적으로 하나 고를 때만 team_id로 필터됐음).

    [2026-08 수정, 신민용 리포트: "선수 이름을 입력해도 안 뜬다"] 화면에
    실명이 아니라 constants.ai_player_code(id) 코드로 표시되므로("AI"+
    4자리), 검색창에 그 코드를 입력해도 찾을 수 있어야 한다 — 코드는
    id에서 즉석 계산되는 값이라 SQL LIKE로는 못 걸어서, 완전한 4자리
    코드 형태면(_decode_ai_code) SQL에서 p.id=?로 단건 조회하고, 그 외엔
    팀명/국적/리그명/국가명은 SQL LIKE로 직접 필터한 뒤(정확함 — 등급/
    부수와 무관하게 전부 걸림) 코드/실명 매칭만 그 결과에 파이썬으로
    추가 적용한다.

    [2026-08 재수정, 신민용 리포트: "FC 서울 쳤는데 안 뜬다"] 한때 "렉"
    대응으로 후보군을 OVR 상위 4000명까지만 자르고 그 안에서 파이썬
    매칭했었는데, 그러면 팀 검색에서 났던 것과 똑같은 버그(하위리그·
    저OVR 팀/선수가 애초에 후보군에도 안 들어가 검색 자체가 안 됨)가
    똑같이 났다 — 실제 AI 선수 수가 2.6만 명 규모라 이름 검색에 SQL
    LIKE를 직접 거는 게 훨씬 정확하고, 실측상으로도 이 규모에선 느리지
    않다(팀 검색과 동일 판단). 그 컷을 없애고 SQL LIKE 직접 필터로
    되돌렸다.

    [2026-08 신설, 신민용 요청: "이름 검색에서 팀명 등과 충돌나서 불편"]
    name_mode="all"(기본)이면 기존과 동일하게 팀명/국적/리그명/국가명까지
    같이 매칭한다. name_mode="code"("이름" 필터)면 이 선수 자신의 식별용
    필드(내가 지어준 커스텀 이름 + 코드 부분일치)만 매칭하고 팀/국적/
    리그/국가명은 아예 검색 대상에서 빼서, 예를 들어 팀명과 우연히
    겹치는 검색어를 넣어도 그 팀 소속 선수 전체가 쏟아지는 일이 없다.

    [2026-08 신설, 신민용 요청: "내가 이름 바꾼 선수만 보고 싶다 — 다른
    필터랑 같이 켜서 그 안에서만 걸러지게"] custom_named_only=True면
    다른 조건 전부와 AND로 묶여, 내가 커스텀 이름을 지어준 선수(직접
    지정한 이름이 있는 경우)만 남는다. my_player는 이 방식으로 이름을
    지어준 적이 없으므로(rename은 AI 전용) 이 필터가 켜지면 결과에서
    자동으로 빠진다.
    [2026-09 신설, 신민용 요청: "국가(소속리그) 상자 안에 외국인 표시
    on/off를 만들어달라 — 켜면 그 국적이 아니면서 그 리그에서 뛰는
    선수들을 볼 수 있게"] foreign_only=True면 국적(p.nationality)이
    현재 소속팀 리그의 국가명(cn.name)과 다른 선수만 남긴다 —
    country_id를 같이 지정하면 "그 나라 리그에서 뛰는 외국인"이 되고,
    country_id 없이 이것만 켜면 "자국 리그가 아닌 곳에서 뛰는 선수
    전원"이 된다. nat_country_id(국적 필터)와는 독립적 — 둘 다 걸면
    AND로 같이 적용된다.
    """
    from constants import get_league_grade, ai_player_code
    conn = get_conn()

    # [2026-10 신설] 팀 기준 경력 포함 + 연도: 그 해 그 팀 시즌 기록이 있는 선수만.
    _ty_ids = None
    if team_id and team_mode == "career" and team_year:
        _ty_ids = {r[0] for r in conn.execute(
            "SELECT DISTINCT player_id FROM ai_player_season_stats WHERE team_id=? AND year=?",
            (team_id, team_year)).fetchall()}
        # [2026-10 이적생 기록 분리] 그 해 도중 이 팀을 떠난 선수도 이 팀 기록이 있다
        try:
            _ty_ids |= {r[0] for r in conn.execute(
                "SELECT DISTINCT player_id FROM ai_player_season_team_stats WHERE team_id=? AND year=?",
                (team_id, team_year)).fetchall()}
        except Exception:
            pass
        if youth_only:   # [2026-12-25] 그 해 그 구단 유스였던 선수
            _ty_ids = _youth_ids_in_year(conn, team_id, team_year)
    if status == "retired":
        rows = search_retired_ai_players(
            name_query=name_query, continent=continent, nat_country_id=nat_country_id,
            position=position, min_age=min_age, max_age=max_age, limit=limit,
            natteam=natteam, natteam_year=natteam_year, team_id=team_id,
            country_id=country_id, league_id=league_id, team_mode=team_mode,
            name_mode=name_mode, custom_named_only=custom_named_only,
            min_career_years=min_career_years, max_career_years=max_career_years,
            foreign_only=foreign_only, managing_only=managing_only,
            min_ovr=min_ovr, max_ovr=max_ovr, youth_only=youth_only, only_ids=_ty_ids)
        conn.close()
        # [2026-12-18 버그수정, 신민용 리포트: "군대팀 + 경력 포함 + 2000년 → 은퇴로 가니 1명도 안 뜬다"] 예전엔 여기서
        # r.get("id")로 걸렀는데 은퇴 검색 결과의 키는 "player_id"라 늘 0명이었다(그리고 LIMIT 뒤라 상위 200명 밖은 빠짐).
        # 이제 위 only_ids로 쿼리 안에서 거른다.
        return rows

    grade_country_ids = None
    if grade:
        all_c = conn.execute("SELECT id, name, grade FROM countries").fetchall()
        grade_country_ids = [r["id"] for r in all_c if get_league_grade(r["name"], r["grade"]) == grade]
        if not grade_country_ids:
            conn.close()
            return []

    # [2026-08 버그수정, 신민용 리포트: "선수 검색에서 AIQ2I9 이 선수가
    # 분명 있는데 전체로 필터를 다 풀어도 안 뜬다"] 완전한 식별코드를
    # 입력했으면(_decode_ai_code) 그 선수 하나를 id로 직접 찾는 게
    # 맞는데, 예전엔 이 단건 조회를 대륙/국적/국가(소속리그)/등급/부수/
    # 포지션/나이 등 화면에 남아있는 다른 필터 조건과 AND로 합쳐서
    # 실행했다 — 그래서 "국가(소속리그)"를 몰디브로 좁혀둔 채로 정확한
    # 코드를 쳐도, 그 선수의 실제 소속팀이 몰디브가 아니면(이 예시처럼
    # 국적만 몰디브고 소속팀은 다른 나라) 코드가 정확히 일치해도 그
    # 필터에 걸려 통째로 사라졌다. 완전한 코드는 그 자체로 선수를 이미
    # 유일하게 특정하므로 — 은퇴 검색(search_retired_ai_players)이
    # 이미 하고 있던 것과 똑같이 — 다른 필터를 전부 무시하고 id 하나로만
    # 조회한다.
    decoded_pid = _decode_ai_code(name_query) if name_query else None
    if decoded_pid is not None:
        row = conn.execute(
            "SELECT p.id as player_id, p.name, p.position, p.ovr, p.age, "
            "p.nationality as nationality, nc.flag as nat_flag, "
            "t.id as team_id, t.name as team_name, "
            "l.id as league_id, l.name as league_name, l.tier, "
            "cn.id as country_id, cn.name as country, cn.flag as flag, "
            "cn.grade as cgrade, cust.custom_name as custom_name "
            "FROM ai_players p "
            # [2026-12-19, 신민용 요청: 가족 창 "세계 축구 기록실 가기"] 완전한 코드는 그 선수 하나를 특정하므로
            # 리그 밖 가상 유스(U-18·U-21) 소속도 찾는다 — 예전엔 리그 조인에 걸려 빈 결과였다.
            + _vy_join_sql(True) +
            "LEFT JOIN countries nc ON nc.name = p.nationality "
            "LEFT JOIN ai_player_custom_names cust ON cust.player_id = p.id "
            "WHERE p.id=?", (decoded_pid,)).fetchone()
        if not row:
            conn.close()
            return []
        r = dict(row)
        _label_virtual_youth_rows(conn, [r])
        conn.close()
        r["grade"] = get_league_grade(r["country"], r["cgrade"]) if r.get("country") else None
        _annotate_natteam([r])
        return [r]

    q = ("SELECT p.id as player_id, p.name, p.position, p.ovr, p.age, "
         "p.nationality as nationality, nc.flag as nat_flag, "
         "t.id as team_id, t.name as team_name, "
         "l.id as league_id, l.name as league_name, l.tier, "
         "cn.id as country_id, cn.name as country, cn.flag as flag, "
         "cn.grade as cgrade, cust.custom_name as custom_name "
         "FROM ai_players p "
         + _vy_join_sql(True) +   # [2026-12-25 신민용 요청] U-18·U-21 선수도 기본 검색에 나온다
         "LEFT JOIN countries nc ON nc.name = p.nationality "
         "LEFT JOIN ai_player_custom_names cust ON cust.player_id = p.id "
         "WHERE 1=1")
    params = []
    _name_sparse = False    # [2026-10 성능] 이름 입력에 걸린 선수가 적은가(정렬 방식 선택)
    if continent:
        q += " AND nc.continent=?"; params.append(continent)
    nat_country_name = None
    if nat_country_id:
        # [2026-08 신설, 렉 대응] nc.id 대신 p.nationality(텍스트)로 직접
        # 필터한다 — ai_players에 이미 idx_aiplayers_nat_pos_ovr(nationality,
        # position, ovr DESC) 복합 인덱스가 있는데, nc.id로 필터하면 조인을
        # 먼저 계산해야 해서 이 인덱스를 못 쓴다. p.nationality로 직접
        # 걸면(국가 id→이름 1회 조회 후) position/정렬(ovr DESC)까지 이
        # 인덱스 하나로 커버돼 훨씬 빠르다. 아래 my_player 매칭에도 이
        # 이름을 그대로 재사용한다(추가 조회 안 함).
        nat_row = conn.execute("SELECT name FROM countries WHERE id=?", (nat_country_id,)).fetchone()
        if nat_row:
            nat_country_name = nat_row["name"]
            q += " AND p.nationality=?"; params.append(nat_country_name)
        else:
            conn.close()
            return []
    # [2026-10 버그수정, 신민용 리포트: "팀 기준 경력 포함이 군대에서 안 된다"]
    # 팀을 고르면 국가→리그→팀 드롭다운이 국가·리그도 같이 넘기는데, 그 둘은
    # "현재 소속" 조건이라 경력 포함 모드에서 과거 소속 선수(제대한 군인,
    # 다른 리그로 떠난 선수)를 다시 잘라냈다. 경력 모드에서 팀이 정해졌으면
    # 그 팀 자체가 범위이므로 국가/리그/부수 조건은 걸지 않는다.
    # [2026-12-11] 팀 + 유스(그 팀 유스 출신)도 팀 자체가 범위 — 지금 뛰는 나라·리그로 다시 자르지 않는다.
    _career_team = bool(team_id) and (team_mode == "career" or youth_only)
    # [2026-12-25] "유스"만(현재 기준)이면 리그가 없는 팀이라 나라는 유스팀의 나라, 리그·부수는 모구단 것으로 거른다
    _youth_now = bool(youth_only) and team_mode != "career"
    if country_id and not _career_team:
        q += " AND t.country_id=?" if _youth_now else " AND cn.id=?"
        params.append(country_id)
    # [2026-09 신설, 신민용 요청: "국가(소속리그) 상자에 외국인 표시
    # on/off"] 국적(p.nationality)이 지금 뛰는 리그의 국가명(cn.name)과
    # 다른 선수만 남긴다 — country_id로 리그 국가를 좁혔으면 "그 나라
    # 안의 외국인 용병", 안 좁혔으면 "자국 리그가 아닌 곳에서 뛰는 선수
    # 전원"이 된다.
    if foreign_only:
        # [2026-10 버그수정] 군팀(가상 국가 "군대")의 대한민국 선수는 자국 선수 — 위 은퇴 검색과 같은 규칙.
        from constants import MILITARY_COUNTRY as _MC, MILITARY_TARGET_NATIONALITY as _MTN
        _lc = "(SELECT name FROM countries WHERE id=t.country_id)" if _youth_now else "cn.name"
        q += (" AND (p.nationality IS NULL OR p.nationality != "
              f"(CASE WHEN {_lc} = ? THEN ? ELSE {_lc} END))")
        params += [_MC, _MTN]
    # [2026-08 신설, 신민용 리포트 대응] "국가(소속리그)→리그→팀" 3단계
    # 필터 중 리그 단계는 예전엔 실제로 SQL에 걸리지 않았다(팀까지 구체
    # 적으로 골라야만 team_id로 필터됨) — 국가는 위 cn.id=?로 이미
    # 걸리므로 현역에선 크게 티가 안 났을 뿐, 은퇴 검색 버그(국가(소속
    # 리그)/리그 필터가 아예 무시됨) 수정과 함께 여기도 맞춰 리그 자체도
    # 걸리게 한다. team_id처럼 '현재 소속' 기준(l.id=?)이며, country_id와
    # 동일하게 team_mode(경력 포함)와는 무관하다.
    if league_id and not _career_team:
        q += (" AND t.parent_team_id IN (SELECT id FROM teams WHERE league_id=?)" if _youth_now else " AND l.id=?")
        params.append(league_id)
    if tier and not _career_team:
        q += (" AND t.parent_team_id IN (SELECT x.id FROM teams x JOIN leagues y ON y.id=x.league_id WHERE y.tier=?)"
              if _youth_now else " AND l.tier=?")
        params.append(tier)
    if position:
        if _subp_enabled():   # [2026-10 주포·부포] 부포로도 검색(스위치 OFF면 예전 SQL 그대로)
            q += (" AND (p.position=? OR p.id IN (SELECT player_id FROM " + _subp_search_table() +
                  " WHERE position=?))"); params.extend([position, position])   # [2026-11-25] V2면 새 표
        else:
            q += " AND p.position=?"; params.append(position)
    if min_age is not None:
        q += " AND p.age>=?"; params.append(min_age)
    if max_age is not None:
        q += " AND p.age<=?"; params.append(max_age)
    # [2026-10 신설, 신민용 요청: "선수 검색 필터에 OVR 이상·이하"] 목록의 OVR 칸(현재 OVR)과 같은 값.
    if min_ovr is not None:
        q += " AND p.ovr>=?"; params.append(min_ovr)
    if max_ovr is not None:
        q += " AND p.ovr<=?"; params.append(max_ovr)
    # [2026-08 신설, 신민용 요청: "선수 검색 필터에 경력(년) 필터도
    # 0~99 기본값으로"] search_retired_ai_players와 동일한 기준(ai_player_
    # ovr_history에 이 선수 id로 쌓인 행 수 = 뛴 시즌 수)으로 현역 선수도
    # 거른다.
    # [2026-09 성능 수정, 감사 5위] 위 search_retired_ai_players와 같은
    # 이유로 상관 서브쿼리 → 미리 채워둔 ai_players.career_years 컬럼
    # 비교로 교체. 값의 정의가 같아 결과는 동일하다.
    if min_career_years is not None:
        q += " AND COALESCE(p.career_years, 0) >= ?"
        params.append(min_career_years)
    if max_career_years is not None:
        q += " AND COALESCE(p.career_years, 0) <= ?"
        params.append(max_career_years)
    if grade_country_ids is not None:
        q += (" AND %s IN (%s)" % ("t.country_id" if _youth_now else "cn.id",
                                    ",".join("?" * len(grade_country_ids))))
        params += grade_country_ids
    if custom_named_only:
        q += " AND cust.custom_name IS NOT NULL AND cust.custom_name != ''"
    # [2026-08 신설, 신민용 요청: "국가(소속리그)→리그→팀 3단계 필터...
    # 팀 필터는 '현재 소속'과 '경력'을 구분하는 게 좋음... 현역은 기본적
    # 으로 현재 소속팀 기준... 사용자가 경력 포함을 켜면 현역도 과거 팀
    # 경험까지 검색"] team_mode="current"(기본)면 지금 이 팀 소속인
    # 선수만, "career"면 현재 소속이거나(과거) ai_transfer_log에 그
    # team_id가 한 번이라도 등장한 선수까지 포함.
    if team_id and not youth_only:   # [2026-12-11] 팀 + 유스 = 그 팀 유스 출신(아래 _youth_origin_sql) — 1군 경력은 안 따진다
        # [2026-10 성능] t.id=?로 걸면 플래너가 "OVR 순 정렬 인덱스로 26만 명 훑기"를
        # 골랐다(팀 1개 필터에 250ms). p.team_id(인덱스 있음)로 걸고, 경력 포함이면 지금
        # 소속 선수 id까지 합친 id 목록 하나로 PK 조회하게 한다 — 결과는 동일.
        if team_mode == "career":
            _ever_ids = set(_team_ever_player_ids(conn, team_id))
            _ever_ids.update(r[0] for r in conn.execute(
                "SELECT id FROM ai_players WHERE team_id=?", (team_id,)).fetchall())
            if not _ever_ids:
                conn.close()
                return []
            ph = ",".join("?" * len(_ever_ids))
            q += f" AND p.id IN ({ph})"
            params += list(_ever_ids)
        else:
            q += " AND p.team_id=?"; params.append(team_id)
    _nt_sql, _nt_params = _natteam_filter_sql(natteam, natteam_year)
    if _nt_sql:
        q += _nt_sql.format(alias="p"); params += _nt_params
    # 팀 없이 "경력 포함 + 유스" — 쿼리 뒤에서 거른다(_fetch_youth_filtered)
    _youth_post = bool(youth_only and not team_id and not _youth_now)
    if _youth_now:     # [2026-12-25] "유스"만 = 지금 U-18·U-21에 있는 선수
        q += f" AND p.team_id IN ({_youth_team_set_sql(conn, team_id)})"
    elif youth_only and team_id:   # [2026-11-27] 그 팀 유스 기록이 있는 선수
        q += _youth_origin_sql(conn, team_id, "p.team_id", "p.id")

    if name_query:
        needle = name_query.strip()
        if needle:
            like = f"%{needle}%"
            if name_mode == "code":
                # [2026-08 버그수정, 신민용 리포트: "이름 필터로 '뱅'을
                # 검색했는데 전혀 관련없는 선수들이 잔뜩 뜬다"] p.name은
                # 화면 어디에도 안 보이는 내부용 실제 생성 이름(예: "디에고
                # 사이스니스")인데, 여기 포함시켜서 그 숨겨진 이름에 우연히
                # "뱅" 같은 음절이 들어간 선수가 4천 명 넘게 걸렸다 —
                # "이름" 필터는 화면에 실제로 보이는 식별용 필드(내가
                # 지어준 커스텀 이름 + 식별코드)만 매칭해야 하므로 p.name
                # 은 아예 뺀다.
                # [2026-10 성능] 지정 이름 표(작음)에서 먼저 id를 뽑는다 — 결과는 같다.
                _ids_c = [r[0] for r in conn.execute(
                    "SELECT player_id FROM ai_player_custom_names WHERE custom_name LIKE ?",
                    (like,)).fetchall()]
                q += (" AND p.id IN (%s)" % ",".join("?" * len(_ids_c))) if _ids_c else " AND 0"
                params += _ids_c
                _name_sparse = True
            else:
                # [2026-09 성능수정, 신민용 리포트: "60년을 돌린 후 선수
                # 검색에도 딜레이가 있다 — 바로바로 되어야지"] 예전엔 이
                # 6개 LIKE를 그대로 OR로 묶었는데, 그중 4개(t.name/l.name/
                # cn.name/cust.custom_name)가 조인된 표의 컬럼이라 SQLite가
                # "26만 행 전부를 5개 표와 조인한 뒤에야" LIKE를 평가할 수
                # 있었다(실행계획: SCAN p USING idx_aiplayers_ovr_id +
                # SEARCH t/l/cn/nc/cust). 필터 없는 검색이 10ms인데 이름
                # 검색만 611ms였던 이유가 이것이다.
                #
                # 팀/리그/국가/커스텀이름은 전부 "작은 표"다(팀 1.1만,
                # 리그 710, 국가 211, 커스텀이름은 내가 지어준 것만) —
                # 먼저 이 작은 표들에서 일치하는 id 목록을 뽑아두고,
                # 본 쿼리에서는 ai_players 자신의 컬럼(p.team_id/
                # p.nationality/p.id/p.name)으로만 비교한다. 조인 전에
                # 걸러지므로 훨씬 싸다. 결과 집합은 완전히 동일하다
                # (실측 3개 검색어 전부 결과 id 집합 일치 확인).
                #   실측(10시즌 세이브, 현역 26.5만): '김' 611→175ms,
                #   '마드리드' 596→165ms, 'FC'(팀 3,275개 매칭) 8→6ms
                _like_teams = [r["id"] for r in conn.execute(
                    "SELECT t.id FROM teams t JOIN leagues l ON t.league_id=l.id "
                    "JOIN countries cn ON l.country_id=cn.id "
                    "WHERE t.name LIKE ? OR l.name LIKE ? OR cn.name LIKE ?",
                    (like, like, like)).fetchall()]
                # [2026-12-25] 팀 이름으로 찾으면 그 구단의 U-18·U-21 선수도
                _lt = set(_like_teams)
                _like_teams += [r[0] for r in conn.execute(
                    "SELECT id, parent_team_id FROM teams WHERE classification_status='VIRTUAL_YOUTH'").fetchall()
                    if r[1] in _lt]
                _like_nats = [r["name"] for r in conn.execute(
                    "SELECT name FROM countries WHERE name LIKE ?", (like,)).fetchall()]
                _like_custom = [r["player_id"] for r in conn.execute(
                    "SELECT player_id FROM ai_player_custom_names WHERE custom_name LIKE ?",
                    (like,)).fetchall()]
                # [2026-10 성능] p.name / p.nationality LIKE → 같은 뜻의 값 목록(인덱스) —
                # _name_hit_terms 주석 참고. 국가 표 LIKE(_like_nats)는 그 함수가 같이 넣는다.
                _or, _op = _name_hit_terms(conn, "ai_players", "p", needle, team_ids=_like_teams)
                if _like_custom:
                    _or.append("p.id IN (%s)" % ",".join("?" * len(_like_custom)))
                    _op += _like_custom
                _name_sparse = not _name_hits_dense(conn, "ai_players", "p", _or, _op)
                q += (" AND (" + " OR ".join(_or) + ")") if _or else " AND 0"
                params += _op
    # [2026-08 최적화, 동점 처리 명시화] 정렬 기준은 예전 그대로 "OVR
    # 내림차순 상위 N"이지만, 동점(같은 OVR) 선수들 사이의 순서는 여태
    # SQL이 정해주지 않았다 — 실제로는 그때그때 SQLite가 고른 조인 순서에
    # 따라 결정됐고, 그래서 상위 N의 경계선에 동점자가 몰리면 "누가 잘리고
    # 누가 남는지"가 데이터가 쌓이는 대로 슬금슬금 바뀔 수 있었다(같은
    # 조건으로 두 번 검색해도 순서가 달라질 여지). 여기에 p.id를 2차 기준
    # 으로 명시해 항상 같은 결과가 나오게 고정한다(동점이면 먼저 만들어진
    # 선수 우선). ai_players.id는 rowid라 idx_aiplayers_ovr(ovr DESC)가
    # 이미 "OVR 내림차순 → id 오름차순" 순서로 저장돼 있어, 이 2차 기준을
    # 붙여도 인덱스만으로 정렬이 끝난다(추가 비용 0).
    if _ty_ids is not None:
        if not _ty_ids:
            conn.close()
            return []
        q += f" AND p.id IN ({','.join(str(int(x)) for x in _ty_ids)})"
    # [2026-10 성능] 팀 필터가 걸리면 대상이 수십 명뿐이라 OVR 순 인덱스로 26만 명을 훑는
    # 것보다 그 수십 명을 바로 정렬하는 게 훨씬 빠르다(실측 243ms → 0ms). "+p.ovr"은
    # 정렬 순서는 같고 SQLite가 그 인덱스를 정렬용으로 쓰지 않게만 한다.
    # [2026-10 성능] 이름 입력으로 걸린 선수가 적을 때도 같은 이유로 바로 정렬(_name_hits_dense).
    q += (" ORDER BY +p.ovr DESC, p.id" if (team_id or _name_sparse)
          else " ORDER BY p.ovr DESC, p.id")
    _want = limit if not name_query else max(limit, 500)
    if _youth_post:
        rows = [dict(r) for r in _fetch_youth_filtered(conn, q, params, _want, "player_id", "team_id")]
    else:
        params.append(_want)
        rows = [dict(r) for r in conn.execute(q + " LIMIT ?", params).fetchall()]
    _label_virtual_youth_rows(conn, rows)   # [2026-12-18] 리그 밖 유스(U-18·U-21) 소속 — 팀 칸 "모구단 U-18", 리그 칸 "유스"
    conn.close()
    for r in rows:
        r["grade"] = get_league_grade(r["country"], r["cgrade"]) if r.get("country") else None

    if name_query:
        # 위 SQL LIKE로 팀명/국적/리그명/국가명/실명은 이미 정확히 걸러졌다
        # — 여기선 SQL로 못 거는 "코드" 매칭만 추가로 확인한다(코드가
        # 일치하는 선수가 위 LIKE에 안 걸렸을 수 있어 우선순위상 재확인
        # 필요는 없음: 코드 검색은 위 decoded_pid 완전일치 경로가 이미
        # 전담하므로 여기선 부분 코드 문자열 매칭만 보조로 남겨둔다).
        needle = name_query.strip().lower()
        def _match(r):
            code = ai_player_code(r["player_id"]).lower()
            return needle in code
        code_hits = [r for r in rows if needle and _match(r)]
        # 이미 LIKE로 잡힌 결과 + 코드로 추가 매칭된 결과를 합친다(중복 제거).
        seen = {r["player_id"] for r in rows}
        for r in code_hits:
            if r["player_id"] not in seen:
                rows.append(r)
        rows = rows[:limit]

    # [2026-08 신설, 신민용 요청: "선수 검색에서 내 이름도 떠야해 — 다른
    # 선수랑 다르게 이름 입력하면 뜨고 내용은 똑같지"] my_player(사용자
    # 본인)는 AI 선수와 달리 실명이 그대로 표시되므로(코드로 안 가림),
    # 이름을 직접 입력해도 찾아져야 한다 — 다른 AI 선수와 같은 필터
    # 조건(대륙/국적/국가/등급/부수/포지션/나이)을 통과하면 같은 방식으로
    # 결과에 섞는다. grade_country_ids는 이미 위에서 계산해둔 값을
    # 재사용(중복 조회 없음). status="retired"일 땐 애초에 이 함수
    # 상단에서 조기 반환되므로 여기 도달하지 않는다(my_player는 은퇴
    # 개념이 없음).
    # [2026-08 신설] intl_squad는 "나"를 절대 담지 않는 테이블이라(대회
    # 내내 고정되는 건 나머지 동료 25명뿐 — load_my_team 참고) natteam
    # 필터로는 내가 실제 국대 출신인지 정확히 알 수 없다 — 필터가 켜져
    # 있으면 부정확하게 끼워 넣지 않고 그냥 제외한다.
    my_row = _my_player_search_row() if not (natteam or custom_named_only) else None
    if my_row and youth_only and not _my_player_youth_ok(team_id, team_mode == "career"):   # [2026-11-27] 유스
        my_row = None
    _mp_scope = not (youth_only and team_id)   # [2026-12-11] 팀 + 유스면 팀 범위는 위 유스 출신 판정이 맡는다
    if my_row and _my_player_matches_filters(
            my_row, continent=continent, nat_country_name=nat_country_name,
            country_id=country_id if _mp_scope else None, tier=tier if _mp_scope else None, position=position,
            min_age=min_age, max_age=max_age, grade_country_ids=grade_country_ids,
            team_id=team_id if _mp_scope else None, league_id=league_id if _mp_scope else None,
            min_career_years=min_career_years, max_career_years=max_career_years,
            min_ovr=min_ovr, max_ovr=max_ovr):
        if name_query:
            needle = name_query.strip().lower()
            if name_mode == "code":
                # "이름" 필터에서 나(my_player)는 실명이 곧 식별용
                # 필드이므로 팀/국적/리그/국가는 매칭 대상에서 뺀다.
                haystack = [(my_row["name"] or "").lower()]
            else:
                haystack = [(my_row["name"] or "").lower(), (my_row["team_name"] or "").lower(),
                            (my_row["nationality"] or "").lower(), (my_row["league_name"] or "").lower(),
                            (my_row["country"] or "").lower()]
            if any(needle in h for h in haystack):
                rows = [my_row] + rows
        else:
            rows = [my_row] + rows
    _annotate_natteam(rows)
    return rows


def _derive_player_foot(conn, player_id, position, stored):
    """[2026-09 신설, 신민용 요청: "선수 검색 맨 위 포지션과 OVR 사이에
    주발 표시"] 저장된 주발(ai_players.foot)이 있으면 그대로, 없으면
    database.roll_foot로 같은 값을 다시 계산한다. 주발은 (생성 포지션,
    player_id, 월드 foot_salt)만으로 정해지는 결정적 해시이고 AI 선수의
    포지션은 생성 후 바뀌지 않으므로(ai_players.position 고정), 주발
    컬럼이 없는 ai_players_retired(은퇴 아카이브)나 백필 전 선수도 현역
    때와 정확히 같은 값이 나온다. 표시 전용 — DB에 쓰지 않는다."""
    if stored:
        return stored
    try:
        from database import roll_foot, get_foot_salt
        return roll_foot(position, player_id, get_foot_salt(conn))
    except Exception:
        return ""


def _award_player_briefs(conn, player_ids):
    """[2026-10 성능, 신민용 리포트: "개인상·이름 일괄변경이 너무 느리다" — 2082년 세이브 리그전 개인상
    전체 549초] 개인상 표가 수상자마다 get_ai_player_detail(5개 표 조인 + 파워랭킹 조회)을 따로 불렀다
    (한 줄에 SQL 약 21번). 표가 실제로 쓰는 값은 name(나)/custom_name/team_name/nat_flag/nationality
    뿐이라, 그 값만 get_ai_player_detail과 같은 출처·같은 규칙으로 한 번에 읽는다:
      · 현역(ai_players): 현재 소속팀 이름, 국적, 국적 국기, 커스텀 이름
      · 없으면 은퇴(ai_players_retired): 마지막 소속팀 이름, 국적, 국기, 커스텀 이름
      · 나(MY_PLAYER_ID): get_ai_player_detail 그대로(한 명뿐)
      · 둘 다 없으면 빈 dict(예전 get_ai_player_detail(...) or {}와 같음)
    [2026-11-22] position(주포 — 현역은 지금 주포지션, 은퇴는 은퇴 당시)도 같이 읽는다(기록 화면 "주포" 칸).
    반환 {player_id: dict}."""
    out = {}
    ids = sorted({int(p) for p in player_ids if p is not None})
    if MY_PLAYER_ID in ids:
        out[MY_PLAYER_ID] = get_ai_player_detail(MY_PLAYER_ID) or {}
        ids = [p for p in ids if p != MY_PLAYER_ID]
    for k in range(0, len(ids), 500):
        part = ids[k:k + 500]
        ph = ",".join("?" * len(part))
        for r in conn.execute(
                "SELECT p.id, p.nationality, nc.flag AS nat_flag, t.name AS team_name, "
                "cust.custom_name, p.position FROM ai_players p "
                "LEFT JOIN teams t ON p.team_id = t.id "
                "LEFT JOIN countries nc ON nc.name = p.nationality "
                "LEFT JOIN ai_player_custom_names cust ON cust.player_id = p.id "
                f"WHERE p.id IN ({ph})", part).fetchall():
            out[r[0]] = {"nationality": r[1], "nat_flag": r[2], "team_name": r[3], "custom_name": r[4],
                         "position": r[5]}
        miss = [p for p in part if p not in out]
        if miss:
            ph2 = ",".join("?" * len(miss))
            for r in conn.execute(
                    "SELECT r.id, r.nationality, nc.flag AS nat_flag, r.last_team_name, "
                    "cust.custom_name, r.position FROM ai_players_retired r "
                    "LEFT JOIN countries nc ON nc.name = r.nationality "
                    "LEFT JOIN ai_player_custom_names cust ON cust.player_id = r.id "
                    f"WHERE r.id IN ({ph2})", miss).fetchall():
                if r[0] not in out:
                    out[r[0]] = {"nationality": r[1], "nat_flag": r[2], "team_name": r[3], "custom_name": r[4],
                                 "position": r[5]}
    return out


def get_ai_player_detail(player_id):
    """"선수 검색" 탭 우측 상세용. 선수 기본정보 + 현재 소속팀 + 그 팀의
    최신 파워랭킹(전체 순위/대륙 순위, 몇 년도 기준인지 포함)을 반환한다.
    파워랭킹 데이터가 아직 없는 팀(신생 세이브 등)이면 power_rank 계열이
    전부 None — 호출부(UI)가 이 경우 순위 표시를 생략해야 한다. 선수가
    없으면(존재한 적 없는 id 등) None을 반환한다.

    [2026-08 신설] player_id가 MY_PLAYER_ID면 my_player(사용자 본인)를
    가져온다 — AI 선수와 완전히 같은 반환 형태(키 구성)라 호출부가
    분기할 필요가 없다.

    [2026-08 신설, 신민용 요청: "은퇴하면... 얘네도 차후 검색할 수
    있어야 해"] ai_players에서 못 찾으면(은퇴로 이미 빠졌으면) 같은
    id로 ai_players_retired 아카이브를 한 번 더 찾는다 — 반환 dict에
    is_retired=True가 들어가고 team_id는 마지막 소속팀으로 채워지므로
    (아래 참고), 호출부(UI)가 상단엔 "은퇴했습니다" 분기를, 하단
    "소속팀 대회 기록" 박스엔 그 팀의 실제 연도별 기록(은퇴 전 뛰었던
    연도 포함)을 그대로 보여줄 수 있다."""
    from records import power_ranking as pr
    from constants import get_league_grade
    conn = get_conn()
    if player_id == MY_PLAYER_ID:
        d = _my_player_search_row()
        if not d:
            conn.close()
            return None
    else:
        row = conn.execute(
            "SELECT p.id as player_id, p.name, p.position, p.ovr, p.age, "
            "p.nationality as nationality, nc.flag as nat_flag, p.foot as foot, "
            "t.id as team_id, t.name as team_name, "
            "l.id as league_id, l.name as league_name, l.tier, "
            "cn.id as country_id, cn.name as country, cn.flag as flag, "
            "cn.continent as continent, cn.grade as cgrade, "
            "cust.custom_name as custom_name "
            "FROM ai_players p "
            "LEFT JOIN teams t ON p.team_id = t.id "
            "LEFT JOIN leagues l ON t.league_id = l.id "
            "LEFT JOIN countries cn ON l.country_id = cn.id "
            "LEFT JOIN countries nc ON nc.name = p.nationality "
            "LEFT JOIN ai_player_custom_names cust ON cust.player_id = p.id "
            "WHERE p.id=?", (player_id,)).fetchone()
        if not row:
            arow = conn.execute(
                "SELECT r.id as player_id, r.name, r.position, r.ovr, r.age, "
                "r.nationality as nationality, nc.flag as nat_flag, "
                "r.last_team_id, r.last_team_name, r.retirement_year, "
                "cust.custom_name as custom_name "
                "FROM ai_players_retired r LEFT JOIN countries nc ON nc.name = r.nationality "
                "LEFT JOIN ai_player_custom_names cust ON cust.player_id = r.id "
                "WHERE r.id=?", (player_id,)).fetchone()
            if not arow:
                conn.close()
                return None
            d = dict(arow)
            # [2026-08 수정, 신민용 요청: "은퇴해도 이전 커리어는 남아야
            # 한다 — 2000년에 시작해서 2001년에 은퇴했으면 2000년 기록은
            # 있어야지"] 예전엔 여기서 team_id를 통째로 None으로 지워서
            # 우측 "소속팀 대회 기록" 박스 전체가 "은퇴했습니다" 한 줄로
            # 대체돼버렸다 — 그러면 은퇴 전 실제로 뛰었던 연도 기록까지
            # 같이 사라진다. team_id/team_name은 마지막 소속팀으로 채워서
            # 호출부(_show_player_detail)가 평소처럼 _populate_player_team_box
            # 를 그대로 태우게 한다(그 팀의 연도별 기록 + 이 선수가 실제로
            # 있었던 연도만 강조하는 기존 로직 재사용, OVR 체크포인트도
            # 자동으로 같이 살아남음). 국가/리그명 등 세부는 top 정보줄에서
            # is_retired 분기가 이미 "은퇴했습니다"로 대체하므로 여기선
            # 안 채워도 무방.
            d.update(team_id=d.get("last_team_id"), team_name=d.get("last_team_name"),
                      league_id=None, league_name=None, tier=None,
                      country_id=None, country=None, flag=None, grade=None, is_retired=True)
            d["foot"] = _derive_player_foot(conn, player_id, d.get("position"), None)
            # [2026-10 선출 감독] 감독이 된 선수면 그 감독 id와 표시 문구.
            from database import get_player_manager_ids
            d["manager_id"] = get_player_manager_ids([player_id], conn).get(player_id)
            d["manager_job"] = ""
            if d["manager_id"]:
                try:
                    _mr = conn.execute("SELECT retired FROM managers WHERE id=?",
                                       (d["manager_id"],)).fetchone()
                    _mj = _manager_current_job(conn, d["manager_id"], bool(_mr and _mr[0]))
                    # [2026-10 1번] 은퇴 감독은 "은퇴 · 13년 (2000~2012)"(소속 칸 글자만으로는
                    # 은퇴인지 안 보이므로).
                    # [2026-12-16] 은퇴 후 지금 신분이 수석코치인지(화면 문구 "감독" ↔ "수석코치")
                    _ms = conn.execute("SELECT status FROM managers WHERE id=?", (d["manager_id"],)).fetchone()
                    d["manager_is_coach"] = bool(_ms and _ms[0] in ASSISTANT_STATUSES)
                    d["manager_job"] = (_mj["current_job"] if _mj.get("current_kind") == "retired"
                                        else _mj["current_team"])
                except Exception:
                    d["manager_job"] = ""
            d["sub_position"] = _subp_get(player_id)   # [2026-10 주포·부포] 은퇴 선수도 부포 표시
            d["sub_positions"] = _subp_display(player_id, d.get("position"))   # [2026-11-25] [(부포, 종류)] 최대 2개
            conn.close()
            return d
        d = dict(row)
        d["grade"] = get_league_grade(d["country"], d["cgrade"]) if d.get("country") else None
        if d.get("team_id") and d.get("league_id") is None:   # [2026-12-25] 유스 소속 — "모구단 U-18", "(None None부)" 방지
            _label_virtual_youth_rows(conn, [d])
            d["is_youth_team"] = d.get("league_name") == "유스"
        if not d.get("foot"):
            d["foot"] = _derive_player_foot(conn, player_id, d.get("position"), None)
    d["power_ranking_year"] = None
    d["power_rank"] = None
    d["power_rank_continent"] = None
    d["power_rank_country"] = None
    if d.get("team_id"):
        hist = pr.get_team_power_history(conn, d["team_id"])
        if hist:
            ranking_year, rank, crank, ctry_rank = hist[0]  # ORDER BY ranking_year DESC → 최신이 맨 앞
            d["power_ranking_year"] = ranking_year
            d["power_rank"] = rank
            d["power_rank_continent"] = crank
            d["power_rank_country"] = ctry_rank
    d["sub_position"] = _subp_get(player_id)   # [2026-10 주포·부포] 없으면 None
    d["sub_positions"] = _subp_display(player_id, d.get("position"))   # [2026-11-25] [(부포, 종류)] 최대 2개
    conn.close()
    return d


def contract_length_text(years, half=False):
    """[2026-10 신설, 신민용 요청] 계약 기간 표시 — 겨울(시즌 중) 계약이면 "N년 6개월"
    (N이 0이면 "6개월"), 아니면 "N년". 표시할 기간이 없으면 None."""
    if half:
        return f"{years}년 6개월" if years else "6개월"
    return f"{years}년" if years else None


def get_ai_player_salary_history(player_id):
    """[2026-09 신설, 신민용 요청: "이적이면 연봉이 써지는거고... 4년
    계약이면 2000~2003년까진 같은 거니 2000년만 기록하면 되는거니"]
    연봉은 계약이 갱신되는 시점(이적/은퇴대체영입/스카우팅/임대복귀)에만
    바뀌므로, get_ai_player_team_timeline과 완전히 같은 원리로 "그 연도
    이전 가장 최근 기록"을 찾아 쓴다 — 매년 스냅샷을 쌓아둘 필요가 없다.
    ai_transfer_log(salary가 0보다 큰 행만 — fee/is_loan만 있고 salary가
    안 채워진 옛 로그나 예외 상황은 제외)를 반환한다.

    [2026-09 버그수정, 구현 직후 헤드리스 검증 중 자체 발견: "같은 해에
    이적이 두 번 있으면 어느 게 최신인지 순서가 안 맞을 수 있다"]
    get_ai_player_team_timeline의 _eff_year와 똑같은 문제 — year 컬럼은
    겨울 이적시장(is_mid_season=1)은 실제로 일어난 해를 그대로 찍지만,
    연간 오프시즌 이적(is_mid_season=0)은 "그 시즌이 막 끝난 해"를 찍어서
    실제 새 팀 합류는 항상 그 다음 해부터다 — 이 보정(effective year) 없이
    year만으로 정렬하면 오프시즌 이적이 실제로 더 나중인데도 같은 해의
    겨울 이적보다 먼저인 것처럼 뒤섞일 수 있었다. 여기서도 똑같이
    effective year로 정렬해서 get_ai_player_team_timeline과 항상 같은
    순서가 나오게 맞춘다.
    [2026-09 버그수정, 신민용 리포트: "임대는 보통 1~2년인데 3년으로
    뜨고, 실제 임대 기간이랑 달라"] contract_end_year는 임대를 보낸
    "원 소속팀과 맺은 계약"의 만료 연도라 임대 기간과 무관하다 —
    실제 임대 복귀 예정 연도는 ai_transfer_log.loan_return_year(임대
    발효 시점에 함께 기록됨, ai_lifecycle._loan_return2 등)이므로
    같이 실어서 반환하고, 호출부(get_ai_player_career_history)가
    임대 건은 이 값으로 기간을 계산하게 한다.
    반환: [(effective_year, salary, transfer_type, is_loan, fee,
            contract_end_year, loan_return_year), ...] 오름차순."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, year, is_mid_season, salary, transfer_type, is_loan, fee, contract_end_year, "
        "loan_return_year "
        "FROM ai_transfer_log "
        "WHERE player_id=? AND (salary>0 OR transfer_type IN ('입대','진급','강등')) "
        "UNION ALL "
        "SELECT id, year, is_mid_season, salary, transfer_type, is_loan, fee, contract_end_year, "
        "loan_return_year "
        "FROM ai_transfer_log_archive "
        "WHERE player_id=? AND (salary>0 OR transfer_type IN ('입대','진급','강등'))", (player_id, player_id)).fetchall()
    conn.close()
    # [2026-10 버그수정, 신민용 리포트: "B팀·II·U21 선수가 1군으로 올라갈 때
    # 소속이 틀리게 보인다"] 같은 해·같은 시점(같은 오프시즌 등) 기록끼리의
    # 순서를 명시한다 — 예전엔 정렬 키가 연도/겨울여부뿐이라 동점 기록의
    # 순서가 DB가 돌려주는 순서에 맡겨져 있었다. 산하팀 1군 콜업(43~52주)은
    # 언제나 같은 오프시즌의 이적시장(연도전환)보다 먼저 일어나므로 맨 앞에
    # 두고, 나머지는 기록된 순서(id)대로 둔다 — "시즌 끝에 콜업 → 같은
    # 오프시즌에 1군에서 다시 팔림"인 선수가 1군 소속으로 끝나 보이던 경우를
    # 막는다(기존 세이브 보정 기록은 나중에 추가돼 id가 더 크기 때문).
    rows = sorted(rows, key=lambda r: (r["year"] if r["is_mid_season"] else r["year"] + 1,
                                       r["is_mid_season"],
                                       0 if r["transfer_type"] == "1군 콜업" else 1,
                                       r["id"]))
    out = [(r["year"] if r["is_mid_season"] else r["year"] + 1,
            r["salary"], r["transfer_type"], bool(r["is_loan"]), r["fee"],
            r["contract_end_year"], r["is_mid_season"], r["loan_return_year"])
           for r in rows]
    # [2026-09] 8번째 값으로 is_mid_season(0/1)을 덧붙인다 — 계약 기간 표시가
    # 오프시즌 계약(발효=체결연도+1)과 겨울 계약(발효=체결연도)을 구분해야
    # 해서. 기존 7개 값의 순서/의미는 그대로(인덱스 6 = loan_return_year).
    return [(y, s, tt, il, fe, ce, lry, _ms) for (y, s, tt, il, fe, ce, _ms, lry) in out]


def _youth_team_labels(conn, team_ids):
    """[2026-11-26 신설, 신민용 요청: "프로 데뷔 전 유스팀에 있었으면 연도별 기록에 '도르트문트 U-21'로"]
    가상 유스 팀(teams.classification_status='VIRTUAL_YOUTH', 리그 없는 첼시 U-21형) id → (표시 이름 "모구단 U-21", 나라).
    가상 유스 팀이 아닌 id는 결과에 없다(실제 리그를 뛰는 산하팀은 예전 그대로 리그 팀으로 보인다). 읽기 전용."""
    out = {}
    ids = sorted({int(t) for t in team_ids if t})
    if not ids:
        return out
    try:
        for k in range(0, len(ids), 500):
            part = ids[k:k + 500]
            for r in conn.execute(
                    f"""SELECT t.id, t.name, p.name, cn.name FROM teams t
                        LEFT JOIN teams p ON p.id = t.parent_team_id
                        LEFT JOIN countries cn ON cn.id = t.country_id
                        WHERE t.classification_status = 'VIRTUAL_YOUTH' AND t.id IN ({','.join('?' * len(part))})""",
                    part):
                base = r[2] or (r[1][:-3] if (r[1] or "").endswith(" 유스") else (r[1] or "?"))
                out[r[0]] = (f"{base} U-21", r[3])
    except Exception:   # 구세이브(열 없음) 등 — 유스 표시 없이 예전 그대로
        return {}
    return out


def _youth_stage_name(label, age, aff_parent=False):
    """[2026-11-26 신민용 요청: "16세엔 U-18에 있다가 U-21로 바뀌어야 하는데 다 U-21로 뜬다"] 가상 유스 표시 이름
    ("모구단 U-21")을 그 해 나이에 맞게 바꾼다 — 18세 이하 U-18, 19세 이상 U-21(constants.VY_V3_U18_MAX_AGE). 유스 생성 V3
    (VY_GEN_V3)에서 산하팀(B·C팀)이 있는 구단의 유스는 U-18 한 단계뿐이라 나이와 관계없이 U-18. 나이를 모르면 그대로."""
    import constants as _Cw
    base = label[:-5] if (label or "").endswith(" U-21") else label
    if aff_parent and getattr(_Cw, "VY_GEN_V3", False):
        return f"{base} U-18"
    if age is None:
        return label
    return f"{base} U-18" if age <= int(getattr(_Cw, "VY_V3_U18_MAX_AGE", 18)) else f"{base} U-21"


def _youth_aff_parent(team_ids):
    """{가상 유스 팀 id: 모구단에 산하팀(AFFILIATE)이 있는가} — 읽기 전용."""
    out = {}
    ids = sorted({int(t) for t in team_ids if t})
    if not ids:
        return out
    conn = get_conn()
    try:
        for k in range(0, len(ids), 500):
            part = ids[k:k + 500]
            for vt, has in conn.execute(
                    f"""SELECT v.id, EXISTS(SELECT 1 FROM teams a WHERE a.parent_team_id = v.parent_team_id
                                            AND a.classification_status = 'AFFILIATE')
                        FROM teams v WHERE v.id IN ({','.join('?' * len(part))})""", part):
                out[vt] = bool(has)
    except Exception:
        return {}
    finally:
        conn.close()
    return out


def get_ai_player_team_timeline(player_id, current_team_id):
    """[2026-08 신설, 신민용 요청: "소속팀 대회 기록 박스에서 순위가
    아니라 이 선수가 그 해에 실제로 어느 팀 소속이었는지 나와야 한다"]
    선수 검색 탭 우측 "소속팀 대회 기록" 박스가 예전엔 '지금 소속팀의
    전체 연도별 기록'을 그대로 보여줬는데, 그 팀에 이 선수가 실제로
    있었는지 여부와 무관하게 팀 순위만 나열되고 있어 혼란스러웠다 —
    ai_transfer_log(AI끼리의 이적 이벤트 로그, player_id/year/from_team_id/
    to_team_id 저장)를 이용해 연도별로 실제 소속팀을 재구성한다.

    [한계] ai_transfer_log는 "이적이 일어난 시점"만 기록하고 "쭉 한 팀에
    머문 기간"은 따로 저장하지 않으므로 근사치다 — 이적 기록 사이 구간은
    그 이적으로 옮겨간 팀 소속으로 간주하고, 첫 이적 기록 이전 구간은
    그 첫 이적의 원 소속팀(from_team)으로 소급 추정한다. 이적 기록이
    아예 없는 선수(한 번도 안 옮겼거나, 이 로그 신설 이전부터 있던
    선수)는 현재 소속팀 하나로 전체 기간을 채운다.

    반환: [{"start_year": int|None, "end_year": int|None(배타적),
             "team_id": int, "team_name": str}, ...] 연도 오름차순.
    start_year=None은 "그 이전 전체", end_year=None은 "그 이후 전체"."""
    conn = get_conn()
    # [2026-08 버그수정, 신민용 리포트: "은퇴 선수 기록에서 모든 연도가
    # 은퇴 전 마지막 팀 하나로 도배된다"] ai_transfer_log는 database.
    # _prune_ai_transfer_log가 5시즌보다 오래된 행을 ai_transfer_log_
    # archive(같은 컬럼의 슬림 버전)로 옮겨두므로, 두 테이블을 UNION ALL로
    # 합쳐야 오래된 이적까지 포함한 전체 커리어가 재구성된다 — 한쪽만
    # 보면 최근 5시즌 안에 이적하지 않은 선수(사실상 은퇴자 전원)는
    # "이적을 한 번도 안 한 선수"로 오판된다.
    # [2026-10 버그수정, 신민용 리포트: "B팀·II·U21 선수가 1군으로 올라갈 때
    # 소속이 틀리게 보인다"] 같은 해·같은 시점(같은 오프시즌 등) 기록끼리의
    # 순서를 명시한다 — 예전엔 정렬 키가 연도/겨울여부뿐이라 동점 기록의
    # 순서가 DB가 돌려주는 순서에 맡겨져 있었다. 산하팀 1군 콜업(43~52주)은
    # 언제나 같은 오프시즌의 이적시장(연도전환)보다 먼저 일어나므로 맨 앞에
    # 두고, 나머지는 기록된 순서(id)대로 둔다 — "시즌 끝에 콜업 → 같은
    # 오프시즌에 1군에서 다시 팔림"인 선수가 1군 소속으로 끝나 보이던 경우를
    # 막는다(기존 세이브 보정 기록은 나중에 추가돼 id가 더 크기 때문).
    rows = conn.execute(
        "SELECT id, year, from_team_id, to_team_id, player_position, is_mid_season, is_loan, "
        "(transfer_type = '1군 콜업') AS is_callup "
        "FROM ai_transfer_log WHERE player_id=? "
        "UNION ALL "
        "SELECT id, year, from_team_id, to_team_id, player_position, is_mid_season, is_loan, "
        "(transfer_type = '1군 콜업') AS is_callup "
        "FROM ai_transfer_log_archive WHERE player_id=? "
        "ORDER BY year ASC, is_mid_season DESC, is_callup DESC, id ASC",
        (player_id, player_id)).fetchall()
    if not rows:
        name_row = conn.execute("SELECT name FROM teams WHERE id=?", (current_team_id,)).fetchone()
        # [2026-12-25 신민용 요청] 한 번도 안 옮긴 유스 선수 — 유스 표시를 안 해서 연도별 기록이 "기록 없음"이었다
        _yl = _youth_team_labels(conn, [current_team_id])
        conn.close()
        lab = _yl.get(current_team_id)
        return [{"start_year": None, "end_year": None, "team_id": current_team_id,
                 "team_name": lab[0] if lab else (name_row["name"] if name_row else "?"), "position": None,
                 "is_loan": False, "is_youth": bool(lab)}]
    team_ids = {r["from_team_id"] for r in rows} | {r["to_team_id"] for r in rows}
    if current_team_id:
        team_ids.add(current_team_id)
    ph = ",".join("?" * len(team_ids))
    name_by_tid = {r["id"]: r["name"] for r in
                   conn.execute(f"SELECT id, name FROM teams WHERE id IN ({ph})", list(team_ids))}
    # [2026-11-26] 가상 유스(U-21) 구간 — 이름은 "모구단 U-21", 연도별 기록에서 리그 칸 "유스"로 따로 그린다.
    _yl = _youth_team_labels(conn, team_ids)
    for _yt, (_ylabel, _yc) in _yl.items():
        name_by_tid[_yt] = _ylabel
    conn.close()

    # [2026-08 버그수정, 신민용 스크린샷 리포트: "선수 검색에 그 해 이전
    # 팀+새 팀이 같이 뜬다"] ai_transfer_log.year는 두 종류의 이적에서
    # 서로 다른 의미다 — 겨울 이적시장(is_mid_season=1, ai_lifecycle.
    # run_ai_mid_season_transfer)은 그 이적이 실제로 일어난 "그 해"를
    # 그대로 찍지만, 연간 오프시즌 이적(is_mid_season=0, run_ai_offseason)은
    # "그 시즌이 막 끝난 해"를 찍는다(game_engine._end_of_season(p,
    # new_year-1)이 그 값을 그대로 run_ai_offseason에 넘김) — 실제로 새
    # 팀에 합류하는 건 항상 그 다음 해부터인데, 아래 세그먼트 경계가
    # 이 두 종류를 구분 없이 raw year 그대로 썼다. 그 결과 오프시즌
    # 이적으로 옮긴 해(year) 자체가 "새 팀 소속"으로 잘못 잡혀서(원래는
    # 그 해 끝까지 이전 팀 소속이어야 함), 원 소속팀의 진짜 그 해 기록이
    # 통째로 사라지고 새 팀 쪽으로 밀려 들어갔다 — 그 새 팀이 하필 같은
    # 해에 또 겨울 이적시장으로 옮긴 경우, "이전 팀"(원래 그 해를 채워야
    # 했던 팀)과 "새 팀"(오프시즌 이적으로 잘못 당겨진 소속)이 같은
    # 연도에 나란히 뜨는 것처럼 보였다. 실제 발효 연도(effective year)를
    # 이적 종류별로 따로 계산해 세그먼트 경계로 쓴다 — 겨울 이적시장은
    # year 그대로, 오프시즌 이적은 year+1(다음 해부터 새 팀 소속).
    def _eff_year(r):
        return r["year"] if r["is_mid_season"] else r["year"] + 1

    segments = [{"start_year": None, "end_year": _eff_year(rows[0]),
                 "team_id": rows[0]["from_team_id"],
                 "team_name": name_by_tid.get(rows[0]["from_team_id"], "?"),
                 "position": rows[0]["player_position"] or None, "is_loan": False,
                 "is_youth": rows[0]["from_team_id"] in _yl}]
    for i, r in enumerate(rows):
        end = _eff_year(rows[i + 1]) if i + 1 < len(rows) else None
        segments.append({"start_year": _eff_year(r), "end_year": end,
                          "team_id": r["to_team_id"],
                          "team_name": name_by_tid.get(r["to_team_id"], "?"),
                          "position": r["player_position"] or None,
                          "is_loan": bool(r["is_loan"]),
                          "is_youth": r["to_team_id"] in _yl})
    return segments


def is_ai_player_retired(player_id):
    """[2026-10 8번] AI 선수가 은퇴했는가(ai_players_retired에 있고 ai_players엔 없음)."""
    conn = get_conn()
    try:
        if conn.execute("SELECT 1 FROM ai_players WHERE id=?", (int(player_id),)).fetchone():
            return False
        try:
            return bool(conn.execute("SELECT 1 FROM ai_players_retired WHERE id=?",
                                     (int(player_id),)).fetchone())
        except Exception:
            return False
    finally:
        conn.close()


def get_current_game_year():
    """[2026-08 신설, 신민용 요청: "연도 2001(이때 나이) 이렇게도 뜨고"]
    현역 선수의 "그 해 나이"를 역산하려면 지금이 몇 년인지 필요하다 —
    my_player.current_year(세이브 전체가 공유하는 하나의 게임 시계)를
    그대로 쓴다. my_player가 없으면(비정상 상태) None."""
    conn = get_conn()
    row = conn.execute("SELECT current_year FROM my_player WHERE id=1").fetchone()
    conn.close()
    return row["current_year"] if row else None


# [2026-12-05 신설, 신민용 리포트: "U-23 올림픽에 24세가 나온다"] 은퇴 아카이브 나이(ai_players_retired.age)가
# 몇 년도 나이인지 — age_year(오프시즌 나이 +1 뒤 아카이브는 은퇴 연도+1), 없으면(예전 세이브·시즌 중 정리) 은퇴 연도.
# 지난 연도 나이 = age − (이 값 − 그 해). 예전엔 늘 은퇴 연도로 역산해 오프시즌 은퇴·정리 선수가 1살 많게 보였다.
RETIRED_AGE_REF_SQL = "COALESCE(age_year, retirement_year)"


def retired_age_ref_year(player_id, retirement_year):
    """은퇴 선수 한 명의 나이 역산 기준 연도(RETIRED_AGE_REF_SQL과 같은 규칙). 은퇴 연도가 없으면 그대로 돌려준다."""
    if not retirement_year or not isinstance(player_id, int) or player_id <= 0:
        return retirement_year
    conn = get_conn()
    try:
        r = conn.execute("SELECT age_year FROM ai_players_retired WHERE id=?", (player_id,)).fetchone()
    except Exception:
        r = None
    finally:
        conn.close()
    return r[0] if (r and r[0]) else retirement_year


def get_ai_player_career_history(player_id, current_team_id, retirement_year=None, current_age=None):
    """[2026-08 버그수정, 신민용 리포트: "선수 검색 소속팀 대회 기록에
    2000~2009년 리그 우승 5회인데 통산 수상엔 18회로 뜬다 — 팀 검색
    데이터를 그대로 쓰는거 아니냐"] 정확했다 — 이 함수가 생기기 전엔
    호출부(ui/world_browser_window.py._populate_player_team_box)가
    get_team_history(그 선수의 "현재/마지막 소속팀" team_id) 하나만
    불러서 그 팀의 전체 역사(수십 년치, 이 선수가 태어나기도 전인
    해까지 포함)를 그대로 "이 선수의 기록"처럼 보여줬다 — 통산 수상도
    그 팀이 그 선수와 무관한 시기에 딴 트로피까지 전부 합산됐다.

    get_ai_player_team_timeline(연도별 실제 소속팀 재구성)의 각 구간마다
    그 팀의 실제 연도별 성적(get_team_history)에서 그 구간에 해당하는
    연도만 골라 병합한다 — 팀을 옮긴 해는 옮기기 전 팀 기록과 옮긴 후
    팀 기록이 각자 정확한 연도에 붙는다. 통산 수상(awards)도 병합된
    "이 선수가 실제로 그 팀에 있었던 연도"만 다시 집계한다(get_team_
    history와 완전히 동일한 판정 기준 — "[1등]"/"[우승]" 문자열 매칭
    — 을 그대로 재사용해 두 화면의 수상 정의가 어긋나지 않게 한다).

    [2026-08 확장, 신민용 리포트: "50년 돌려보니 나이가 -3, -9 이렇게
    나오는 선수가 있다"] current_age가 있으면 태어나기 전 연도(추정
    출생년도 = 나이 역산 기준연도 - current_age)는 아예 결과에서
    잘라낸다 — 이적 기록이 없는 선수는 팀 재직 시작 연도가 무기한
    과거(start_year=None)로 소급 추정되는데, 그 무기한 소급이 출생보다
    앞선 연도까지 뻗어나가면서 "그 해 나이" 역산이 음수로 나오던
    원인이기도 했다(팀 기록 표시 범위를 출생년도로 자르면 자동으로
    해결된다).

    반환 형식은 get_team_history와 완전히 동일 — {"awards": {...},
    "years": [...]} — 호출부가 그대로 갈아 끼울 수 있다."""
    timeline = get_ai_player_team_timeline(player_id, current_team_id)

    age_ref_year = (retired_age_ref_year(player_id, retirement_year) if retirement_year
                    else get_current_game_year())   # [2026-12-05] 오프시즌 은퇴 나이 기준 연도 보정
    # [2026-08 버그수정, 신민용 리포트: "2004(18세) 밑에 2003/2002가 있는데
    # 거기부터 OVR이 안 찍힌다 — 성장기라 안 되는 거 아니냐"] 실제 원인은
    # 성장/하락과 무관했다 — 바로 아래 earliest_debut_year이 "모든 신인은
    # 16세에 데뷔한다"고 하드코딩 가정하고 있었는데, 실제로는 ai_lifecycle.
    # _AI_NEWBIE_AGE=(16,21)이라 16~21세 중 아무 나이에나 데뷔할 수 있다
    # (최초 게임 생성 시점엔 심지어 16~34세 삼각분포). 18세에 데뷔한
    # 선수도 이 가정 때문에 "2년 전(16세)부터 이미 존재했다"고 잘못
    # 계산되어, 실제로는 존재조차 안 했던 연도의 행이 통째로 만들어지고
    # (당연히 ai_player_ovr_history에도 없으니) OVR이 빈칸으로 보였다.
    # 이제 ai_player_ovr_history에 실제로 남아있는 "이 선수의 가장 이른
    # 기록 연도"(그 선수가 확실히 존재했던 첫 해)를 우선 기준으로 쓰고,
    # 그 기록조차 없는 경우(아카이브 기능 이전부터 있던 구세이브 선수 등)
    # 에만 예전처럼 birth_year+16으로 근사한다.
    conn_h = get_conn()
    _yc_h, _yp_h = _hist_year_clause(conn_h)
    _hist_row = conn_h.execute(
        f"SELECT MIN(year) AS y FROM hist.ai_player_ovr_history WHERE {_yc_h} AND player_id=?",
        (*_yp_h, player_id)).fetchone()
    _earliest_known_year = _hist_row["y"] if _hist_row and _hist_row["y"] is not None else None
    # [2026-10-31 버그수정, 신민용 리포트: "2042년 국제대회에 뛴 선수인데 연도별 기록이 '기록 없음'"]
    # OVR_HIST_SEASON_START=True부터 OVR 이력의 Y년 행은 "Y년 시즌 시작 OVR"이라, 시즌 도중에 생긴
    # 선수(Y년 시즌을 실제로 뛴 선수)는 첫 OVR 행이 Y+1년이다 — 위 값만 하한으로 쓰면 데뷔 시즌 Y가
    # 통째로 잘렸고, Y+1년 리그 경기가 아직 없는 시기엔 표 전체가 "기록 없음"이 됐다.
    # 그 시즌을 실제로 로스터에서 보낸 증거인 시즌 기록(43주차)과 상반기 포지션 스냅샷(29주차)의 첫
    # 연도도 같이 본다. 둘 다 오프시즌에 생긴 신인에겐 그 전 해 행을 만들지 않으므로(43주차 스냅샷·
    # 오프시즌 첫머리 스냅샷 모두 로스터가 바뀌기 전), "가짜 과거 커리어"가 다시 붙지 않는다.
    for _ev_tbl in ("ai_player_season_stats", "ai_player_position_history_half"):
        try:
            _ev_row = conn_h.execute(
                f"SELECT MIN(year) AS y FROM hist.{_ev_tbl} WHERE {_yc_h} AND player_id=?",
                (*_yp_h, player_id)).fetchone()
        except Exception:
            _ev_row = None
        if _ev_row and _ev_row["y"] is not None:
            _earliest_known_year = (_ev_row["y"] if _earliest_known_year is None
                                    else min(_earliest_known_year, _ev_row["y"]))

    # [2026-08 신설, 신민용 리포트: "선수 검색에서 방금 생긴 신인이
    # 생년+16세로 역산한 가짜 과거 커리어(그 팀의 실제 역대 성적이
    # 그대로 붙어버림)를 보여준다"] ovr_history는 시즌전환(오프시즌)
    # 스냅샷 때만 쌓이므로, 이번 시즌에 막 생성된 완전 신인은 위
    # _earliest_known_year가 항상 None이다 — 그러면 무조건 아래 나이
    # 역산 폴백을 타서, "실제로 생성된 연도"보다 훨씬 이른 과거까지
    # 그 팀의 실제 역대 성적이 잘못 붙어버렸다(나이만으론 "이번 시즌에
    # 막 생긴 신인"과 "구세이브라 스냅샷이 없을 뿐인 베테랑"을 구분할
    # 수 없기 때문). ai_players.created_year(선수 생성 시점을 직접
    # 기록, ai_lifecycle의 3개 신인생성 지점+초기 월드시드가 채움 —
    # 0이면 이 필드 신설 이전 구세이브 선수라는 뜻)를 나이 역산과
    # 별개로 조회해, ovr_history가 없을 때 이 값을 우선 하한으로 쓴다.
    _cy_row = conn_h.execute(
        "SELECT created_year FROM ai_players WHERE id=?", (player_id,)).fetchone()
    if not _cy_row or not _cy_row["created_year"]:
        _cy_row = conn_h.execute(
            "SELECT created_year FROM ai_players_retired WHERE id=?", (player_id,)).fetchone()
    _created_year = _cy_row["created_year"] if _cy_row and _cy_row["created_year"] else None
    conn_h.close()

    # [2026-08 버그수정, 신민용 스크린샷 리포트: "22세인데 2000년 기록에
    # 7세/8세/9세로 뛴다"] birth_year(출생년도) 자체로만 잘라내면 "음수
    # 나이"는 막아도 "생후 7년"처럼 태어난 건 맞지만 현실적으로 데뷔할
    # 수 없는 나이는 그대로 통과했다 — 이 게임 신인은 항상 16~21세에
    # 데뷔하므로(_AI_NEWBIE_AGE, ai_lifecycle.py), 출생년도가 아니라
    # "최소 데뷔 나이(16세)에 도달하는 연도"를 잘라내는 기준으로 삼는다.
    birth_year = (age_ref_year - current_age) if (current_age is not None and age_ref_year is not None) else None
    earliest_debut_year = (birth_year + 16) if birth_year is not None else None
    if _earliest_known_year is not None:
        earliest_debut_year = (max(earliest_debut_year, _earliest_known_year)
                                if earliest_debut_year is not None else _earliest_known_year)
    elif _created_year is not None:
        earliest_debut_year = (max(earliest_debut_year, _created_year)
                                if earliest_debut_year is not None else _created_year)

    ceiling = (retirement_year + 1) if retirement_year else ((get_current_game_year() or 9999) + 1)

    # [2026-09 성능, get_team_history 위 캐시 주석 참고] 예전엔 팀마다 그 팀
    # 전체 역사를 계산했다 — 이제 (팀, 연도구간)별로 필요한 연도만 계산한다.
    # 구간 필터 조건은 아래 병합 루프의 `seg_start <= y < seg_end`와 정확히
    # 같아서 병합 결과는 예전과 동일하다.
    _hist_cache = {}
    def _hist_for(tid_, lo=None, hi=None):
        _k = (tid_, lo, hi)
        if _k not in _hist_cache:
            _hist_cache[_k] = (get_team_history(tid_, year_range=(lo, hi)) if tid_
                               else {"awards": {}, "years": []})
        return _hist_cache[_k]

    merged_by_year = {}
    _yaff = _youth_aff_parent([s["team_id"] for s in timeline if s.get("is_youth")])   # [2026-11-26] U-18/U-21 표시
    for seg in timeline:
        seg_start = seg["start_year"]
        seg_end = seg["end_year"] if seg["end_year"] is not None else ceiling
        if earliest_debut_year is not None:
            seg_start = earliest_debut_year if seg_start is None else max(seg_start, earliest_debut_year)
        if seg_start is None:
            seg_start = -1  # 출생년도를 모르면(현역이면서 age 정보 자체가 없는 예외) 자르지 않는다
        if seg.get("is_youth"):
            # [2026-11-26 신민용 요청] 가상 유스(U-21) 시절 — 리그·컵 기록이 없는 팀이라 팀 성적 대신 리그 칸 "유스"
            # 한 줄을 그 해마다 만든다. 시작은 그 선수의 첫 OVR 기록 연도(= 유스에 실제로 있던 첫 시즌, 월드 시작
            # 이전 연도는 기록이 없으므로 만들지 않는다), 끝은 유스를 떠난 해(여름이면 그 해까지, 겨울이면 상반기
            # 줄로 따로 나온다). 첫 OVR 기록을 모르면(earliest_debut_year 없음) 만들지 않는다.
            if seg_start == -1 or _earliest_known_year is None:
                continue
            # [2026-11-26] 유스는 15세부터 있으므로(VY_SA_AGE) 16세 데뷔 하한 대신 15세 하한 — 첫 OVR 기록 연도부터
            _ys0 = max(_earliest_known_year, (birth_year + 15) if birth_year is not None else _earliest_known_year)
            if seg["start_year"] is not None:
                _ys0 = max(_ys0, seg["start_year"])
            for y in range(_ys0, min(seg_end, ceiling)):
                merged_by_year[y] = {
                    "year": y, "league": "유스", "cup": None, "cl": None, "cwc": None, "sc": None, "dsc": None,
                    "league_record": None, "cup_record": None, "cl_record": None, "cwc_record": None,
                    "sc_record": None, "dsc_record": None, "league_champion": False, "cup_champion": False,
                    "cwc_champion": False, "cl_champion": False, "cl_kind": None, "sc_champion": False,
                    "dsc_champion": False, "is_loan": False, "_team_id_for_salary": seg["team_id"],
                    "_is_youth": True,
                    # [2026-11-26] 그 해 나이로 U-18/U-21 — UI가 팀 칸에 이 이름을 쓴다
                    "_youth_team_name": _youth_stage_name(seg["team_name"], (y - birth_year) if birth_year is not None
                                                          else None, _yaff.get(seg["team_id"], False))}
            continue
        team_hist = _hist_for(seg["team_id"], None if seg_start == -1 else seg_start, seg_end)
        for entry in team_hist["years"]:
            y = entry["year"]
            if seg_start <= y < seg_end:
                # [2026-09 신설, 신민용 요청: "세계 축구 기록실에 이제는
                # 임대 이적도 표시하는거지"] entry는 _hist_for가 캐싱해둔
                # 팀 통산 기록 dict를 그대로 참조하므로, 여기서 직접
                # 수정하면 다른 선수/다른 구간이 같은 팀을 참조할 때도
                # 값이 오염된다 — 얕은 복사본에만 is_loan을 얹는다.
                # [2026-09 신설] _team_id_for_salary도 같이 얹는다 — 아래
                # 연봉 즉석추정(_applicable이 비는 연도)이 "이 해에 실제로
                # 뛴 팀"을 알아야 그 팀 등급/tier로 계산할 수 있는데,
                # entry 자체(팀 통산 기록)엔 team_id가 없을 수 있어
                # 이 시점에 확실히 아는 seg["team_id"]를 별도로 심어둔다.
                merged_by_year[y] = dict(entry, is_loan=seg.get("is_loan", False),
                                          _team_id_for_salary=seg["team_id"])

    out = [merged_by_year[y] for y in sorted(merged_by_year.keys(), reverse=True)]

    # [2026-09 신설, 신민용 요청: "그 연도 클릭하면 아래에 연봉이랑
    # 이적인지 임대인지도 뜨게"] "그 연도 이전 가장 최근 기록"을 찾아
    # 연봉/이적종류를 붙인다 — get_ai_player_salary_history 정의부 주석
    # 참고(계약 갱신 시점에만 바뀌므로 매년 스냅샷이 아니다).
    #
    # [2026-09 버그수정, 신민용 스크린샷+기록복사 리포트: "선수가 생겨났을
    # 때(임대 등 초기 커리어) 평점은 있는데 연봉/계약은 빠져있다"] 예전엔
    # "이 선수 커리어 전체에 salary 로그가 하나도 없을 때만" 현재 팀
    # 기준으로 즉석 추정했다 — 그런데 이후에라도 단 한 번이라도 salary가
    # 로그된 이적을 겪은 선수는(현재는 흔함) _salary_hist가 통째로
    # "비어있지 않음" 판정을 받아 이 폴백 자체가 아예 꺼져버렸다. 그 결과
    # "그 선수의 가장 이른 로그보다 더 과거"인 연도(임대 등 초기 커리어)는
    # _applicable이 그 해만 비어도 조용히 연봉 줄이 빠졌다 — 선수 단위가
    # 아니라 "이 연도" 단위로 판단해야 했다. 이제 연도(e)마다 개별적으로
    # _applicable이 비면(=이 연도 이전에 로그된 계약이 하나도 없음) 그
    # 자리에서 "그 해 실제 소속팀 등급/tier + 그 해 OVR"로 즉석 추정한다
    # (DB에 쓰지 않고 표시에만 쓰는 값이라 안전 — 위 최초스쿼드 폴백과
    # 같은 원칙, 적용 범위만 "선수 전체"에서 "그 연도"로 좁혔다).
    _salary_hist = get_ai_player_salary_history(player_id)

    # 연도별 OVR 조회(그 해 즉석추정에 그 해 실제 OVR을 쓰기 위함) — 한
    # 번만 조회해 캐싱, 없는 연도는 아래에서 현재 OVR로 대신한다.
    conn_ovrh = get_conn()
    _yc_o, _yp_o = _hist_year_clause(conn_ovrh)
    _ovr_by_year = {r["year"]: r["ovr"] for r in conn_ovrh.execute(
        f"SELECT year, ovr FROM hist.ai_player_ovr_history WHERE {_yc_o} AND player_id=?",
        (*_yp_o, player_id)).fetchall()}
    _cur_row = conn_ovrh.execute(
        "SELECT ovr, created_year, contract_end_year, "
        "COALESCE(debut_contract_end_year, 0) AS debut_cend FROM ai_players WHERE id=?",
        (player_id,)).fetchone()
    # [2026-10 신설] 첫 계약 만료연도(database ALTER 목록의 debut_contract_end_year
    # 주석 참고). 은퇴 선수는 ai_players에 행이 없으므로 아카이브에서 읽는다.
    _debut_cend = (_cur_row["debut_cend"] if _cur_row else 0) or 0
    if not _cur_row:
        try:
            _rr = conn_ovrh.execute(
                "SELECT COALESCE(debut_contract_end_year, 0) FROM ai_players_retired "
                "WHERE id=?", (player_id,)).fetchone()
            _debut_cend = (_rr[0] if _rr else 0) or 0
        except Exception:   # 구 세이브(컬럼 없음) 등
            _debut_cend = 0
    conn_ovrh.close()
    _cur_ovr_fallback = (_cur_row["ovr"] if _cur_row else None) or None
    # [2026-09 신설, 신민용 리포트: "첫 입단인데 계약년도만 뜨고 계약
    # 기간은 안 뜬다 — 데뷔면 그 계약이 몇 년짜리인지 실제로 알 수
    # 있는 거 아니냐"] 아래 폴백(_applicable이 빈 연도)은 "이 선수가
    # 지금까지 단 한 번도 로그된 계약을 겪은 적이 없다"는 뜻인데, 그
    # 말은 곧 ai_players.contract_end_year가 지금도 데뷔 당시 그대로
    # (한 번도 갱신된 적 없이) 남아있다는 뜻이기도 하다 — 이 값은 이미
    # DB에 실제로 있으므로 "몇 년 계약인지 모른다"고 볼 이유가 없다.
    _cur_contract_end = (_cur_row["contract_end_year"]
                          if _cur_row and _cur_row["contract_end_year"] else None)

    _team_grade_cache: dict = {}

    def _est_salary_for(team_id_, ovr_, year_=None):
        """team_id_ 시점 소속팀 등급/tier + ovr_로 economy._calc_salary 즉석
        계산 — DB 저장 없이 표시 전용(안전, world 생성 타이밍과 무관).
        [2026-10 버그수정, 신민용 리포트: "1990년 시작 세계에서 AI 선수 첫 연봉이 487억인데
        이후 재계약은 60억 — 연도별 연봉이 안 먹은 것 같다"] 예전엔 year를 안 넘겨서
        economy_index가 1.0(2026년 기준)으로 계산됐다 — 로그 없는 구간(최초 생성 선수의
        첫 계약 등)만 2026년 금액으로 보였다. 그 계약이 시작된 해(year_)의 시대 배율로
        계산한다(실제 저장 연봉·이후 재계약/이적 연봉과 같은 기준)."""
        if not team_id_ or not ovr_:
            return 0
        if team_id_ not in _team_grade_cache:
            conn_t = get_conn()
            _team_grade_cache[team_id_] = conn_t.execute(
                """SELECT t.name AS tname, t.current_tier AS tier, cn.name AS cname
                   FROM teams t JOIN leagues l ON t.league_id=l.id
                   JOIN countries cn ON l.country_id=cn.id WHERE t.id=?""",
                (team_id_,)).fetchone()
            conn_t.close()
        _trow = _team_grade_cache[team_id_]
        if not _trow:
            return 0
        from constants import get_country_league_grade
        from economy import _calc_salary
        _grade = get_country_league_grade(_trow["cname"])
        try:
            return _calc_salary(_grade, _trow["tier"], ovr_,
                                 country=_trow["cname"], team_name=_trow["tname"], year=year_)
        except Exception:
            return 0

    # [2026-09 수정, 신민용 리포트: "왜 다 원래대로 돌려뒀어 — (데뷔:N년)
    # 아니라 (계약년도)로 하고 '추정' 말고 이적/입단으로 표시하라고
    # 했잖아"] 예전(오늘 이전) "유스" 라벨을 이번 수정에서 통합하며 실수로
    # "추정"이라는 새 라벨로 뭉뚱그려버렸다 — 원래 요청은 로그가 없는
    # 구간도 실제 로그 데이터처럼 "이적"/"입단"으로 자연스럽게 보이고,
    # 괄호 안은 "데뷔"가 아니라 "계약년도"여야 한다는 것. 로그가 없는
    # "구간"(같은 팀에서 로그 없이 이어지는 연속된 해들)을 통째로 찾아
    # 그 구간이 "언제 시작됐는지"(직전 해에 다른 팀 소속이었으면 그 해가
    # 시작점="이적", 그보다 이전 기록 자체가 없으면="입단") 딱 한 번만
    # 판정해서, 그 구간 안의 모든 해에 똑같이 적용한다 — 실제 로그
    # 데이터도 한 번의 이적 이벤트가 여러 해에 걸쳐 똑같은 라벨로
    # 반복 표시되는 것과 동일한 원칙(위 _applicable 분기 참고).
    _year_to_team = {e["year"]: e.get("_team_id_for_salary") for e in out}

    def _fallback_span_info(y, team_id_):
        span_start = y
        while _year_to_team.get(span_start - 1) == team_id_:
            span_start -= 1
        prev_team = _year_to_team.get(span_start - 1)
        label = "이적" if (prev_team and prev_team != team_id_) else "입단"
        return span_start, label

    def _assign_salary_fields(e, team_id_, y_, is_loan_default=False, strict_before=False):
        """[2026-09 리팩터] 아래 메인 루프가 하던 일을 함수로 빼서, 상반기
        절반(from팀) 줄에도 똑같이 적용할 수 있게 한다 — 예전엔 이 로직이
        메인(하반기) 연도에만 인라인으로 붙어 있어서, 시즌 중 이적한 해의
        "원래(상반기) 팀" 쪽은 salary 관련 키 자체가 통째로 안 채워졌다
        (신민용 리포트: "브라이턴 이때 시작 이적료 이런거 표시도 안 된다").
        strict_before=True면(상반기/원래팀용) 이 연도 자체에 찍힌 로그
        (=이 선수가 그 팀을 "떠나는" 바로 그 이적 기록)는 제외하고 그보다
        진짜 이전 로그만 본다 — 안 그러면 "원래 팀 이야기"에 "새 팀으로
        옮긴 기록"이 섞여버린다."""
        # [2026-10 버그수정, 신민용 리포트: "2004년 리즈로 이적했는데 리즈(상반기) 줄에 이적료·계약이
        # 안 뜬다"] strict_before가 이 연도에 발효된 기록을 전부 뺐다 — 그런데 빼야 하는 건 이 해
        # 도중(겨울)에 원래 팀을 "떠나는" 기록뿐이고, 같은 해 오프시즌에 원래 팀으로 "들어온" 기록
        # (발효연도 = 이 해, 겨울 아님)은 바로 이 상반기 팀 이야기다. 겨울 기록만 뺀다.
        _applicable = ([h for h in _salary_hist
                        if h[0] < y_ or (h[0] == y_ and not (len(h) > 7 and h[7]))] if strict_before
                       else [h for h in _salary_hist if h[0] <= y_])
        if _applicable:
            _latest = _applicable[-1]  # _salary_hist가 연도 오름차순이라 마지막이 최신
            e["salary"] = _latest[1]
            e["salary_transfer_type"] = _latest[2]
            e["salary_is_loan"] = _latest[3]
            e["salary_fee"] = _latest[4]
            # [2026-09 신설, 신민용 요청: "이적/입단 정보를 매년 반복
            # 표시하지 말고 팀이 실제로 바뀐 첫 해에만 보여줘"] _latest[0]은
            # 이 계약/이적이 "발효된 해"(effective_year) 그 자체다 — 지금
            # 보고 있는 연도(y_)가 정확히 그 해와 같을 때만 True. 화면·복사
            # 쪽에서 이 플래그가 False인 해는 💰 연봉/이적종류/이적료 줄
            # 자체를 건너뛴다(같은 계약이 이어지는 동안 매년 똑같은 내용이
            # 반복 표시되던 것을 막기 위함 — 아래 _fallback_span_info 경로도
            # 동일한 원칙으로 span_start와 비교).
            e["salary_is_first_year"] = (y_ == _latest[0])
            _cend = _latest[5]
            # [2026-09 버그수정, 신민용 리포트: "임대는 보통 1~2년으로
            # 가야하는데 3년으로 되어있고 임대 과정에서 갑자기 복귀를
            # 해 — 임대 기간 (계약:3년) 이거랑 실제 임대 기간이랑
            # 달라"] contract_end_year는 원 소속팀과 맺은 진짜 계약의
            # 만료 연도라, 임대로 나간 선수도 이 값을 그대로 쓰면
            # "임대처에서 뛰는 기간"이 아니라 "원 소속팀 계약 전체
            # 기간"이 표시돼버린다(그래서 실제로는 1~2년 만에 복귀하는데
            # 화면엔 3년 등으로 더 길게 뜸) — 게임 로직(실제 임대 기간)
            # 자체는 항상 맞았고 표시만 잘못됐던 것. 임대 건(_latest[3]
            # =is_loan)은 대신 loan_return_year(임대 발효 시점에 함께
            # 기록해둔 실제 복귀 예정 연도, _latest[6])에서 체결
            # 연도(_latest[0])를 뺀 값을 기간으로 쓴다 — 이게 곧 실제
            # 임대 기간(AI_LOAN_DURATION_YEARS=1~2년)과 항상 일치한다.
            # loan_return_year가 없는 옛 기록(이 컬럼 신설 이전 로그)은
            # 정확한 기간을 알 수 없으니 억지로 잘못된 숫자를 보여주지
            # 않도록 None으로 둔다(완전 이적 건은 기존 그대로
            # contract_end_year 기준).
            # [2026-09 재수정, 신민용 리포트: "임대도 입단/이적처럼 (계약: N년)이
            # 떠야 하는데 안 뜬다" + "2026 입단 2년이면 2026·2027만 뛰는 건데
            # 3년으로 뜬다"] 튜플은 (발효연도, 연봉, 종류, is_loan, 이적료,
            # contract_end_year, loan_return_year, is_mid_season) — 직전 수정이
            # 복귀연도를 [7]로 잘못 읽어 임대 기간이 통째로 사라졌었다([6]이
            # 맞다). 기간 = "만료(복귀)연도 - 체결연도"로 통일한다: 오프시즌
            # 계약은 체결연도 = 발효연도-1(2025 겨울 체결 → 2026·2027 두 시즌 →
            # 만료 2027 → 2년), 겨울 이적은 체결연도 = 발효연도(2010 하반기 +
            # 2011·2012 → 만료 2012 → 값 2 = 2년 6개월. 2026-10부터 화면엔 "2년 6개월"로 표시 — salary_contract_half).
            _lry = _latest[6] if len(_latest) > 6 else None
            _mid = bool(len(_latest) > 7 and _latest[7])
            _sign_y = _latest[0] - (0 if _mid else 1)
            # [2026-10 신민용 요청: "중간(겨울)에 이적하면 2년이라 뜨는데 2년 6개월 동안 가는 거면
            # 2년 6개월로"] 겨울 계약은 그 시즌 하반기가 더 붙는다 — 위 계산값(N년)에 6개월을 덧붙여
            # 표시하도록 표시(contract_length_text)에 알린다. 입대·진급·강등은 해당 없음.
            e["salary_contract_half"] = _mid and _latest[2] not in ("입대", "진급", "강등")
            if _latest[2] == "입대":   # [2026-10 병역] 입대는 계약 기간이 아니라 복무 2년
                from constants import MILITARY_SERVICE_YEARS
                e["salary_contract_years"] = MILITARY_SERVICE_YEARS
            elif _latest[2] in ("진급", "강등"):   # 입대 때의 2년이 그대로 이어짐 → 계약 표시 없음
                e["salary_contract_years"] = None
                e["salary_debut_year"] = None
            elif _latest[3]:  # is_loan
                e["salary_contract_years"] = (_lry - _sign_y) if _lry else None
            else:
                e["salary_contract_years"] = (_cend - _sign_y) if _cend else None
            return
        # [2026-09 재수정] 이 연도 이전엔 로그된 계약이 하나도 없다 —
        # 그 해 실제 소속팀·그 해 OVR(없으면 현재 OVR)로 즉석 추정하되,
        # 라벨은 위 _fallback_span_info로 "이적"/"입단" 중 하나로 자연스럽게
        # 표시한다.
        _ovr_y = _ovr_by_year.get(y_) or _cur_ovr_fallback
        _span_start, _label = _fallback_span_info(y_, team_id_)
        # 연봉은 이 구간(계약)이 시작된 해의 시대 배율로 — _est_salary_for 주석 참고
        _est = _est_salary_for(team_id_, _ovr_y, _span_start)
        if not _est:
            return
        e["salary"] = _est
        e["salary_transfer_type"] = _label
        e["salary_is_loan"] = is_loan_default
        e["salary_fee"] = 0
        # [2026-09 신설] 위 "적용 가능한 로그가 있을 때" 분기와 동일한
        # 원칙 — 이 폴백 구간(로그가 아예 없어 즉석 추정하는 구간)에서도
        # span_start(그 구간이 시작된 해)와 같을 때만 첫 해로 표시한다.
        e["salary_is_first_year"] = (y_ == _span_start)
        e["salary_contract_half"] = False   # 로그 없는 구간은 오프시즌 계약으로 본다(겨울 여부를 모름)
        # [2026-09 수정] contract_end_year가 span_start보다 뒤라면(=데뷔
        # 이후 한 번도 안 바뀐 실제 계약 기간) 그 차이를 그대로 "계약:
        # N년"으로 보여준다 — 모르는 게 아니라 이미 DB에 있는 값이므로
        # "계약년도"로 얼버무릴 필요가 없다. 조건을 만족 못하면(계약만료
        # 지난 옛 세이브 등) 예전처럼 데뷔연도만 보여주는 폴백을 그대로 둔다.
        # [2026-09 버그수정, 신민용 리포트: "17세에 8년 계약으로 입단했는데
        # 2025년에 또 연장 4년이 뜬다 — 충돌 아니냐"] 신인(은퇴대체 신규
        # 생성)은 입단 로그 자체가 없어서 이 폴백 구간을 타는데, 여기서
        # "지금" contract_end_year를 썼다 — 그 사이 재계약(연장)이나 이적이
        # 있었으면 그건 나중 계약의 만료연도라 입단 계약이 실제보다 길게
        # (예: 실제 3~5년 → 8년) 보였다. 이 구간 뒤에 로그가 하나라도 있으면
        # 입단 계약은 그 로그가 찍힌 오프시즌(발효연도-1)에 끝난 것이므로
        # 그 해를 만료연도로 쓴다. 뒤 로그가 없을 때만(그 계약이 아직
        # 이어지는 중) 지금 contract_end_year를 쓴다.
        # [2026-10 버그수정, 신민용 리포트: "상파울루랑 계약 1년(2000~2000)인데
        # 보카가 이적료 166억을 주고 4년 계약으로 데려갔다"] 위 "다음 로그
        # 직전 해 = 만료" 추정은 다음 로그가 **재계약(연장)**일 때만 맞다 —
        # 재계약은 계약이 끝난 해에만 일어나기 때문. 다음 로그가 이적·임대·
        # 입대면 계약은 도중에 끊긴 것이라 원래 만료연도와 무관한데도 그 해를
        # 만료로 써서, 계약이 3년 남은 채 팔린 시드 선수가 "(계약: 1년)"으로
        # 보였다(실제 시드 계약은 시작연도+3~5년). 이제 첫 계약 만료연도
        # (debut_contract_end_year)가 기록돼 있으면 그 값을 그대로 쓴다 —
        # 계약 기간은 "몇 년짜리 계약을 맺었나"이지 "그 팀에 몇 년 있었나"가
        # 아니다(로그 분기의 "(계약: N년)"과 같은 정의).
        # 기록이 없는 경우(구 세이브)만 예전 추정을 쓰되, 다음 로그가 연장이
        # 아니면 기간을 알 수 없으므로 지어내지 않고 "(계약년도: N년)"으로 둔다.
        _next_logs = [h for h in _salary_hist if h[0] > _span_start]
        if _debut_cend > 0:   # -1 = 알 수 없음(구 세이브, database._migrate_debut_contract_v1)
            _span_cend = _debut_cend
        elif not _next_logs:
            _span_cend = _cur_contract_end
        else:
            _first_next = min(_next_logs, key=lambda h: h[0])
            _span_cend = (_first_next[0] - 1) if _first_next[2] == "연장" else None
        # 위 로그 분기와 같은 정의 — 기간 = 만료연도 - (첫 시즌 - 1).
        if _span_cend and _span_cend >= _span_start:
            e["salary_contract_years"] = _span_cend - _span_start + 1
        else:
            e["salary_contract_years"] = None
            e["salary_debut_year"] = _span_start

    for e in out:
        _assign_salary_fields(e, e.get("_team_id_for_salary"), e["year"],
                               is_loan_default=bool(e.get("is_loan")))

    # [2026-08 신설, 신민용 요청: "연도별 기록 밑에 평균 평점/골/도움
    # 요약을 얇은 행으로 하나 더 보여달라"] ai_lifecycle._snapshot_season_
    # ratings가 시즌 전환마다 archive해둔 추정치(hist.ai_player_season_stats)
    # 를 연도별로 붙인다 — 이 기능 신설 이전 시즌은 값이 없어(dict에 키
    # 자체가 없음) 자연히 "-"로 표시된다(ovr_checkpoints 등과 동일한
    # 소급 불가 원칙).
    # [2026-09 확장, 신민용 요청: "리그/국내컵/클럽대항전/슈퍼컵/클럽
    # 월드컵 다 평점·골·어시를 다르게 둬야 하는데 그게 안 되어 있다"]
    # 기존 _stat_*(리그 전용, 위 하반기 분리 로직이 그대로 참조하므로
    # 유지)에 더해, 대회별로 나눈 _comp_stats도 같이 붙인다 — 리그는
    # 같은 srow를 재사용하고 국내컵/클럽대항전/슈퍼컵/클럽월드컵은
    # hist.ai_player_season_stats_by_comp에서 조회한다.
    stat_by_year = get_ai_player_season_stats(player_id)
    comp_by_year = get_ai_player_season_stats_by_comp(player_id)
    # [2026-12-18 버그수정, 신민용 리포트: "전역 뒤 유스팀(U-21)에 있던 해에 골·도움 기록이 있다"] 리그 밖 가상 유스는 경기를
    # 치르지 않아 시즌 기록(43주 스냅샷 — 가상 유스 소속은 애초에 빠진다)이 생길 수 없다. 그런데도 유스 줄(_is_youth)에 기록이
    # 붙었다면 그 해 기록은 다른 팀(성인 팀) 것이다 — 기록에 남은 팀(43주 그 해 실제 소속)이 이적 기록으로 잡은 연도 줄과
    # 어긋난 경우다. 이제 유스 줄에는 기록을 붙이지 않고, 그 기록의 팀이 성인 팀이면 그 해 줄을 그 팀 줄(팀 성적 + 기록)로
    # 바꾼다. 어긋난 경우는 원인 추적용으로 콘솔에 한 줄 남긴다(값은 읽기만, 저장 데이터·게임 결과 무관).
    _vt_ids = set()
    try:
        _vt_rows = [s_["team_id"] for s_ in stat_by_year.values() if s_.get("team_id")]
        if _vt_rows:
            _c_vt = get_conn()
            _vt_ids = {r_[0] for r_ in _c_vt.execute(
                f"SELECT id FROM teams WHERE classification_status='VIRTUAL_YOUTH' AND id IN "
                f"({','.join(str(int(t_)) for t_ in set(_vt_rows))})").fetchall()}
            _c_vt.close()
    except Exception:
        _vt_ids = set()
    for _i, e in enumerate(out):
        if not e.get("_is_youth") or e.get("_is_half"):
            continue
        srow = stat_by_year.get(e["year"])
        if not srow:
            continue
        _st_tid = srow.get("team_id")
        if _st_tid and _st_tid not in _vt_ids:
            try:
                _th = get_team_history(_st_tid, year_range=(e["year"], e["year"] + 1))
                _te = next((x for x in _th.get("years", []) if x.get("year") == e["year"]), None)
                _c_nm = get_conn()
                _nmr = _c_nm.execute("SELECT name FROM teams WHERE id=?", (_st_tid,)).fetchone()
                _c_nm.close()
            except Exception:
                _te, _nmr = None, None
            if _te is not None and _nmr:
                _ne = dict(_te)
                _ne["_team_id_for_salary"] = _st_tid
                _ne["_main_team_name"] = _nmr[0]
                _ne["_main_team_id"] = _st_tid
                _ne["_youth_fixed_from"] = e.get("_youth_team_name")
                _assign_salary_fields(_ne, _st_tid, e["year"], is_loan_default=bool(_ne.get("is_loan")))
                out[_i] = _ne
                print(f"[CAREER] 유스 줄 기록 불일치 — 선수 {player_id} {e['year']}년: 이적 기록상 "
                      f"{e.get('_youth_team_name')}, 시즌 기록 팀 {_nmr[0]}({_st_tid}) → 그 팀 줄로 표시")
                continue
        e["_youth_no_stats"] = True
    for e in out:
        srow = stat_by_year.get(e["year"])
        if e.get("_youth_no_stats"):
            srow = None
        comp_stats = {}
        if srow:
            e["_stat_matches"] = srow["matches"]
            e["_stat_goals"] = srow["goals"]
            e["_stat_assists"] = srow["assists"]
            e["_stat_rating"] = srow["rating"]
            comp_stats["league"] = {"matches": srow["matches"], "goals": srow["goals"],
                                     "assists": srow["assists"], "rating": srow["rating"],
                                     "clean_sheets": srow.get("clean_sheets"),
                                     "saves": srow.get("saves"),
                                     "goals_conceded": srow.get("goals_conceded")}
        if not e.get("_youth_no_stats"):
            comp_stats.update(comp_by_year.get(e["year"], {}))
        if comp_stats:
            e["_comp_stats"] = comp_stats

    # get_team_history와 완전히 동일한 판정 기준으로 "이 선수가 실제로
    # 그 팀에 있었던 연도"만 다시 집계.
    awards = {"league": 0, "cup": 0, "cl": 0, "cwc": 0,
              "cl_champions": 0, "el_champions": 0, "ecl_champions": 0, "sc_champions": 0,
              "dsc_champions": 0, "lower_cup_champions": 0, "carabao_champions": 0}
    for e in out:
        if is_league_title_text(e.get("league")):
            awards["league"] += 1
        if e.get("cup") and "[우승]" in e["cup"]:
            awards["cup"] += 1
        if e.get("carabao") and "[우승]" in e["carabao"]:     # [2026-12-14] 카라바오컵
            awards["carabao_champions"] += 1
        # [2026-09 확장, 신민용 요청: "3부/4부 우승도 국내컵 상자 위에
        # 청록색으로 따로 올라가야 한다"] cl_kind=="lower_cup"(3부/4부
        # 국내컵이 "클럽 대항전" 칸을 빌려쓴 경우)은 실제 CL/EL/ECL이
        # 아니므로 awards["cl"]/cl_champions 등에는 안 섞고, 국내컵과
        # 같은 "수상" 박스에 별도 색으로 얹을 전용 카운터(lower_cup_
        # champions)로 뺀다 — 예전엔 이 조건 자체가 카운트에서 통째로
        # 제외돼(elif도 아니고 그냥 무시) 3/4부 우승이 어디에도 안 잡혔다.
        if e.get("cl") and "[우승]" in e["cl"]:
            if e.get("cl_kind") == "lower_cup":
                awards["lower_cup_champions"] += 1
            else:
                awards["cl"] += 1
                if e.get("cl_kind") == "champions":
                    awards["cl_champions"] += 1
                elif e.get("cl_kind") == "europa":
                    awards["el_champions"] += 1
                elif e.get("cl_kind") == "conference":
                    awards["ecl_champions"] += 1
        if e.get("cwc") and "[우승]" in e["cwc"]:
            awards["cwc"] += 1
        if e.get("sc") and "[우승]" in e["sc"]:
            awards["sc_champions"] += 1

    # [2026-09 신설] 국내 슈퍼컵도 같은 판정 기준으로 별도 카운트.
    for e in out:
        if e.get("dsc") and "[우승]" in e["dsc"]:
            awards["dsc_champions"] += 1

    # [2026-08 신설, 상반기/하반기 이적 기록 분리 기능, 신민용 요청:
    # "상반기 20경기를 했을 때 기록이며... 아래엔 상반기, 위엔 하반기가
    # 뜨는거지"] 이 선수가 시즌 도중(겨울 이적시장, ai_transfer_log.
    # is_mid_season=1)에 이적한 해는 원래 한 줄(merged_by_year가 이미
    # "하반기 이후 소속팀"의 그 해 최종 기록을 정확히 골라둔 것)에
    # 더해서, 그 아래에 "상반기까지 있던 원래 팀"의 반기 스냅샷
    # (league_season_standings_half) 한 줄을 추가로 끼워 넣는다 — 국내컵/
    # 챔스/슈퍼컵/클럽월드컵은 "반기" 개념이 없으므로 그 줄에서는 전부
    # 빈 값("-")으로 둔다(리그 성적만 상반기 기준으로 정확히 보여준다).
    conn = get_conn()
    # [2026-08 버그수정] 위 get_ai_player_team_timeline과 같은 이유로
    # ai_transfer_log_archive도 함께 조회해야 오래전 상반기 이적까지
    # 정확히 반영된다.
    mid_rows = conn.execute(
        "SELECT year, from_team_id, player_position, player_role FROM ai_transfer_log "
        "WHERE player_id=? AND is_mid_season=1 "
        "UNION ALL "
        "SELECT year, from_team_id, player_position, player_role FROM ai_transfer_log_archive "
        "WHERE player_id=? AND is_mid_season=1",
        (player_id, player_id)).fetchall()
    mid_by_year = {r["year"]: (r["from_team_id"], r["player_position"], r["player_role"])
                   for r in mid_rows}
    # [2026-10 이적생 기록 분리] 팀별로 나눠 저장된 해는 비례 배분 대신 그 값을 쓴다
    _team_split = get_ai_player_season_team_stats(player_id) if mid_by_year else {}

    # [2026-09 신설, 신민용 요청: "세계 선수 검색에서 상반기/하반기를 다
    # 나눠야 한다 — 상반기엔 주전이었다가 하반기엔 로테이션으로 가는
    # 경우도 떠야 하니까. 상 뜨는 거나 이런 건 어차피 비시즌 이적한
    # 경우랑 같은 원리로 가면 되는 거잖아 — 같은 팀이라도 그 해가 2개
    # 뜨는 거지, 이때 주전 로테 변경이 될 수 있으니"] 바로 위 mid_by_year
    # 분기는 "팀 자체가 바뀐 해"만 다룬다 — 팀은 그대로인데 겨울 이적
    # 시장 전후로 스쿼드 서열(다른 선수 성장/이적 등)이 바뀌어 역할만
    # 바뀐 해는 대상이 아니었다. hist.ai_player_position_history_half
    # (상반기, ai_lifecycle._snapshot_team_lineup_half 신설)와 기존
    # ai_player_position_history(하반기/최종)를 비교해, 팀 변경 없이도
    # 역할이 다른 해를 찾는다 — 이후 처리(비례 배분 등)는 팀이 바뀐
    # 경우와 완전히 같은 _half_season_league_entry를 그대로 재사용한다
    # (team_id만 "바뀐 팀"이 아니라 "그대로인 같은 팀"을 넘길 뿐).
    _half_role_by_year = get_ai_player_role_checkpoints_half(player_id)
    _half_pos_by_year = get_ai_player_position_checkpoints_half(player_id)
    _full_role_by_year = get_ai_player_role_checkpoints(player_id)
    # [2026-11-03 버그수정, 신민용 리포트: "팀 검색에서 상반기엔 주전 라인, 하반기엔 후보 라인인데 선수 검색에선
    # 그 해가 한 줄로만 뜬다 — 이적하면 상/하반기로 나뉘듯 팀이 같아도 역할이 바뀌면 나눠서 표시해야 한다"]
    # 원인: 하반기(메인) 줄 역할은 ai_player_position_history.role인데, 이 값은 "역할은 시즌 시작에 정한다"
    # 원칙(43주차 preserve_role)으로 시즌 시작 값이 그대로 남는다 — 팀 검색 하반기 라인업(43주차 슬롯 재배치)과
    # 달라서, 하반기에 후보로 밀린 선수도 "주전"으로 남아 나눌 해가 거의 안 잡혔다(5시즌 헤드리스 실측: 잔류
    # 선수 중 팀 검색 주전↔후보가 바뀐 해 시즌당 약 3,900건 중 나뉜 해 0~3건).
    # 이제 비교·표시용 하반기 역할은 팀 검색 하반기 라인업(hist.team_season_lineup)에서 그 선수가 실제로 선
    # 자리 기준 역할(_lineup_h2_role)을 쓴다. 게임 판정용 역할(개인상·평점·국대·이적 — ai_player_position_history)은
    # 그대로다.
    _h2_role_by_year = {}
    _cur_year_wb = None
    try:
        _cy = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()
        _cur_year_wb = _cy[0] if _cy else None
    except Exception:
        _cur_year_wb = None
    if _half_role_by_year:
        _same_team_by_year = {}
        for _e0 in out:
            if _e0.get("year") in _half_role_by_year and _e0.get("year") not in mid_by_year:
                _same_team_by_year[_e0["year"]] = _e0.get("_team_id_for_salary")
        for _y0, _t0 in _same_team_by_year.items():
            if _t0:
                _r2 = _lineup_h2_role(conn, _t0, _y0, player_id, _cur_year_wb)
                if _r2:
                    _h2_role_by_year[_y0] = _r2
    _role_diff_years = {
        y for y, h1 in _half_role_by_year.items()
        if h1 and (_h2_role_by_year.get(y) or _full_role_by_year.get(y))
        and h1 != (_h2_role_by_year.get(y) or _full_role_by_year[y])
        and y not in mid_by_year}  # 팀 자체가 바뀐 해는 위쪽 분기가 전담

    if mid_by_year or _role_diff_years:
        final_out = []
        for e in out:
            final_out.append(e)
            y = e["year"]
            from_tid, half_pos, half_role = mid_by_year.get(y, (None, None, None))
            # [2026-09 신설] 팀은 안 바뀌었는데 역할만 바뀐 해 — 반기
            # 팀으로 "그대로인 같은 팀"(from_tid 자리에 현재 팀 id)을
            # 넘긴다는 점만 다르고 그 뒤 흐름은 완전히 동일하다.
            if not from_tid and y in _role_diff_years:
                from_tid = e.get("_team_id_for_salary")
                # 하반기(메인) 줄 역할 표시 — 팀 검색 하반기 라인업 기준(위 _h2_role_by_year 주석 참고)
                if _h2_role_by_year.get(y):
                    e["_h2_role"] = _h2_role_by_year[y]
                half_pos = _half_pos_by_year.get(y)
                half_role = _half_role_by_year.get(y)
            if from_tid:
                # [2026-09 버그수정, 신민용 리포트: "2005년 중간에 이적한
                # AI 선수 — 상반기 팀(알 힐랄 와우) 줄을 클릭해도 아무것도
                # 안 뜨고 하반기 팀(영 스타즈)만 클릭된다"] GK 선방/실점/
                # 클린시트는 top-level _stat_*엔 없고 _comp_stats["league"]
                # 에만 있다 — 아래 _half_season_league_entry가 이 값들까지
                # 비례 배분해 상반기 줄의 _comp_stats를 채우려면 여기서
                # 같이 넘겨줘야 한다(안 그러면 GK 선수만 여전히 빈 칸).
                _lg_comp = (e.get("_comp_stats") or {}).get("league") or {}
                _half_e = _half_season_league_entry(
                    conn, from_tid, y, half_position=half_pos, half_role=half_role,
                    full_stat={"matches": e.get("_stat_matches"), "goals": e.get("_stat_goals"),
                               "assists": e.get("_stat_assists"), "rating": e.get("_stat_rating"),
                               "clean_sheets": _lg_comp.get("clean_sheets"),
                               "saves": _lg_comp.get("saves"),
                               "goals_conceded": _lg_comp.get("goals_conceded")},
                    main_entry=e, full_role=(_h2_role_by_year.get(y) if y in _role_diff_years
                                             else None) or _full_role_by_year.get(y),
                    split=(_team_split.get(y) if y in mid_by_year else None),
                    youth_age=((y - birth_year) if birth_year is not None else None))
                # [2026-09 버그수정, 신민용 리포트: "브라이턴(상반기/원래
                # 팀) 이때 시작·이적료 이런 게 아예 표시가 안 된다"]
                # _half_season_league_entry는 리그 성적만 채우고 salary
                # 관련 키는 아예 안 만들었다 — 위 메인 루프와 똑같은
                # 로직(_assign_salary_fields)을 원래(상반기) 팀·그 해
                # 기준으로 적용한다. strict_before는 "팀 자체가 바뀐 해"만
                # True — 이 해에 찍힌 이적 로그(e["year"], 이미 메인 쪽에
                # 반영됨) 자체를 제외하고 그 이전 기록만 봐야 새 팀 이야기가
                # 원래 팀 줄에 안 섞인다. 팀이 안 바뀐 해(역할만 다름)는
                # 애초에 그 해에 찍힌 이적 로그 자체가 없으므로 이 구분이
                # 필요 없다 — 메인 루프(strict_before 기본값 False)와
                # 동일하게 적용한다.
                _assign_salary_fields(_half_e, from_tid, y,
                                       is_loan_default=False,
                                       strict_before=bool(y in mid_by_year))
                # [2026-11-17 버그수정, 신민용 리포트: "2003년 레알 임대(2년) → 2005년 레알 완전 이적, 2005년에
                # 역할이 바뀌어 두 줄로 나뉘었는데 상반기 줄이 '레알 마드리드 (임대)'로 뜨고 이적·연봉·이적료·계약이
                # 위(하반기) 줄에도 찍힌다"] 역할만 바뀐 해(팀 그대로)는 두 줄이 같은 계약을 공유한다 —
                # ① UI가 이 줄의 임대 여부를 "그 해에 끝나는 구간"(겨울 이적용)이 아니라 "그 해를 포함하는 구간"으로
                # 보도록 표시한다(같은 팀의 직전 임대 구간이 잡히던 원인). ② 이 해에 발효된 계약(오프시즌 이적·재계약)은
                # 시즌 시작부터의 이야기라 아래(상반기) 줄에만 한 번 보여주고 위(하반기) 줄에서는 뺀다.
                if y not in mid_by_year:
                    _half_e["_half_same_team"] = True
                    if _half_e.get("salary_is_first_year") and e.get("salary_is_first_year"):
                        e["salary_is_first_year"] = False
                # [2026-09 신설, 신민용 요청: "챔스/유로파/컨퍼런스는
                # 상반기에 끝나니까 상반기 줄에 기록돼야 한다 — 3부/4부
                # 컵대회는 하반기에 하니 하반기가 맞고, 전체 국내컵(1·2부)
                # 은 시즌 내내 진행되니 이건 건드리지 않는다"] 이미 "내
                # 선수" 쪽(get_my_player_career_history)엔 이 로직이 있고
                # AI 쪽엔 없었다(둘이 쌍둥이 함수인데 한쪽만 고쳐진 채로
                # 남아있던 경우 — 이 파일에서 반복적으로 나온 패턴과 동일).
                # cl_kind가 champions/europa/conference(=챔스/유로파/
                # 컨퍼런스)일 때만 상반기 줄로 옮긴다 — lower_cup(3·4부
                # 국내컵)은 원래도 하반기에 진행되므로 그대로 두고, 일반
                # 국내컵(cup 필드)도 이번 수정 대상에서 제외한다(시즌
                # 내내 진행돼 한쪽 반기로 깔끔하게 못 자름 — 신민용 확인).
                _half_team_hist = _hist_for(from_tid, y, y + 1)
                _half_src = next((h for h in _half_team_hist["years"] if h["year"] == y), None)
                if _half_src and _half_src.get("cl_kind") in ("champions", "europa", "conference"):
                    for _k in ("cl", "cl_record", "cl_champion", "cl_kind"):
                        _half_e[_k] = _half_src.get(_k)
                # [2026-09 버그수정, 신민용 리포트: "레알 마드리드로 겨울
                # 이적한 선수 메인 줄에 레알 마드리드 자체의 챔스 기록
                # ([플레이오프 탈락])이 붙어 나온다 — 실제로 그 선수는
                # 챔스가 이미 끝난 뒤(챔스는 상반기에 끝남)에야 레알로
                # 옮겼으니 그 경기를 하나도 못 뛰었는데도"] 팀 자체가
                # 실제로 바뀐 해(mid_by_year)는, 새 팀(메인 줄) 자신의
                # 그 해 챔스/유로파/컨퍼런스 기록이라도 선수가 그 시점엔
                # 아직 그 팀에 없었으므로 무조건 지운다 — 원 팀(상반기
                # 줄, 바로 위에서 옮겨 붙임)에 그 대회 기록이 있었든
                # 없었든 상관없이(원 팀도 그 대회에 안 나갔다면 상반기
                # 줄도, 메인 줄도 둘 다 그 대회는 "-"가 맞다). 팀은 그대로
                # 인데 역할만 바뀐 해(_role_diff_years)는 반대로, "같은
                # 팀 같은 기록"이 상반기로 옮겨간 경우에만 메인 줄
                # 중복을 지운다(그 팀 자체의 유일한 기록이므로).
                if e.get("cl_kind") in ("champions", "europa", "conference"):
                    if y in mid_by_year:
                        e["cl"] = e["cl_record"] = e["cl_kind"] = None
                        e["cl_champion"] = False
                    elif (y in _role_diff_years and _half_src
                          and _half_src.get("cl_kind") in ("champions", "europa", "conference")):
                        e["cl"] = e["cl_record"] = e["cl_kind"] = None
                        e["cl_champion"] = False
                        # [2026-11-03 버그수정, 신민용 리포트: "챔스·유로파 이름은 아래(상반기) 줄에 뜨는데 평점·골·어시는
                        # 위(하반기) 줄에 남는다"] 대회 이름·성적만 상반기 줄로 옮기고 개인 기록(_comp_stats["cl"])은 메인
                        # 줄에 두고 있었다 — 같이 옮긴다.
                        _mc = e.get("_comp_stats")
                        if _mc and "cl" in _mc:
                            _half_e.setdefault("_comp_stats", {})["cl"] = _mc.pop("cl")
                # [2026-09 버그수정, 신민용 리포트: "하반기에 이적해 챔스를 안
                # 뛰었는데 챔스 뛴 걸로 쳐졌다"] 팀 자체가 바뀐 해는 상반기
                # 대회(클럽 대항전 8~23주차, 국내 슈퍼컵 4주차)의 개인 기록
                # (_comp_stats)도 상반기 줄 것이다 — ai_lifecycle._snapshot_
                # season_ratings가 이제 이 두 대회를 상반기 팀 기준으로 추정해
                # 두므로, 메인(하반기) 줄에 붙어 있던 걸 상반기 줄로 옮긴다.
                # 국내 슈퍼컵 대회 결과도 위 클럽 대항전과 같은 원리로 옮긴다
                # (새 팀의 국내 슈퍼컵은 이 선수가 오기 전 경기).
                if y in mid_by_year:
                    _mc = e.get("_comp_stats")
                    if _mc:
                        for _ck in ("cl", "dsc"):
                            if _ck in _mc:
                                _half_e.setdefault("_comp_stats", {})[_ck] = _mc.pop(_ck)
                    for _k in ("dsc", "dsc_record"):
                        _half_e[_k] = _half_src.get(_k) if _half_src else None
                    _half_e["dsc_champion"] = bool(_half_src and _half_src.get("dsc_champion"))
                    e["dsc"] = e["dsc_record"] = None
                    e["dsc_champion"] = False
                final_out.append(_half_e)
        out = final_out
        # [2026-09 버그수정] 클럽 대항전/국내 슈퍼컵 우승 횟수는 위에서
        # 반기 분리 "전"의 줄로 셌다 — 시즌 중 이적자는 새 팀의 챔스
        # 우승(오기 전 대회)이 통산 수상에 잡히고 원래 팀 우승은 빠졌다.
        # 기록이 상/하반기 줄로 제자리를 찾은 뒤 이 두 종류만 다시 센다
        # (반기 줄엔 리그/국내컵 우승 판정용 값이 없으니 나머지는 그대로).
        for _k in ("cl", "cl_champions", "el_champions", "ecl_champions",
                   "lower_cup_champions", "dsc_champions"):
            awards[_k] = 0
        for e in out:
            if e.get("cl") and "[우승]" in e["cl"]:
                if e.get("cl_kind") == "lower_cup":
                    awards["lower_cup_champions"] += 1
                else:
                    awards["cl"] += 1
                    if e.get("cl_kind") == "champions":
                        awards["cl_champions"] += 1
                    elif e.get("cl_kind") == "europa":
                        awards["el_champions"] += 1
                    elif e.get("cl_kind") == "conference":
                        awards["ecl_champions"] += 1
            if e.get("dsc") and "[우승]" in e["dsc"]:
                awards["dsc_champions"] += 1
    conn.close()

    return {"awards": awards, "years": out}


def _lineup_h2_role(conn, team_id, year, player_id, cur_year=None):
    """[2026-11-03 신설] 팀 검색 하반기 라인업(hist.team_season_lineup — 43주차 슬롯 재배치)에서 이 선수가 그 해
    실제로 선 자리 기준의 역할. 43주차 스냅샷이 라인업에 같이 남긴 role을 그대로 읽고(ai_lifecycle.
    _snapshot_season_positions, preserve_role=True 경로), 그 값이 없는 예전 세이브의 지난 시즌은 같은 라인업
    (주전 11명 + 후보)과 그 해 OVR·나이로 formation_logic.compute_squad_roles를 다시 돌려 구한다.
    진행 중인 올해(43주차 전)는 아직 하반기 라인업이 없으므로 None. 라인업에 이 선수가 없어도 None."""
    try:
        row = conn.execute(
            "SELECT slots_json, bench_json FROM hist.team_season_lineup WHERE year=? AND team_id=?",
            (year, team_id)).fetchone()
    except Exception:
        return None
    if not row:
        return None
    from records import lineup_pack as _lup   # [2026-12-25] 압축본·원문 모두. 못 읽으면 기록을 남기고 []
    slots = _lup.loads(row[0], team_id, year, "slots_json")
    bench = _lup.loads(row[1], team_id, year, "bench_json")
    started = [x.get("id") for x in slots if x.get("id") is not None]
    bench_ids = [x.get("id") for x in bench if x.get("id") is not None]
    if player_id not in started and player_id not in bench_ids:
        return None
    for x in slots + bench:
        if x.get("id") == player_id and x.get("role"):
            return x["role"]
    # 예전 세이브(라인업에 role이 없음) — 끝난 시즌만 다시 계산한다.
    if cur_year is not None and year >= cur_year:
        return None
    ids = [i for i in started + bench_ids if isinstance(i, int) and i > 0]
    if not ids:
        return None
    ph = ",".join("?" * len(ids))
    ovr, pos, age = {}, {}, {}
    try:
        for r in conn.execute(f"SELECT player_id, ovr FROM hist.ai_player_ovr_history "
                              f"WHERE year=? AND player_id IN ({ph})", (year, *ids)):
            ovr[r[0]] = r[1]
        for r in conn.execute(f"SELECT id, position, age FROM ai_players WHERE id IN ({ph})", ids):
            pos[r[0]] = r[1]
            if r[2] is not None and cur_year is not None:
                age[r[0]] = r[2] - (cur_year - year)
        _miss = [i for i in ids if i not in pos]
        if _miss:
            ph2 = ",".join("?" * len(_miss))
            for r in conn.execute(f"SELECT id, position, age, {RETIRED_AGE_REF_SQL} FROM ai_players_retired "
                                  f"WHERE id IN ({ph2})", _miss):
                pos[r[0]] = r[1]
                if r[2] is not None and r[3] is not None:
                    age[r[0]] = r[2] - (r[3] - year)
    except Exception:
        return None
    for x in bench:
        if x.get("id") in ids and x.get("position"):
            pos[x["id"]] = x["position"]
    try:
        from squad.formation_logic import compute_squad_roles
        roles = compute_squad_roles([(i, pos.get(i) or "", ovr.get(i) or 0, age.get(i)) for i in ids],
                                    set(i for i in started if i in ids))
    except Exception:
        return None
    return roles.get(player_id) or None


def _half_season_league_entry(conn, team_id, year, half_position=None, half_role=None,
                                full_stat=None, main_entry=None, full_role=None, split=None, youth_age=None):
    """[2026-08 신설, 상반기/하반기 이적 기록 분리 기능] league_season_
    standings_half(하반기 시작 순간에 떠둔 상반기까지의 순위 스냅샷)에서
    이 팀의 그 해 상반기 성적 한 줄을 만든다. get_team_history의 연도별
    entry와 같은 키 구성을 쓰지만, 리그 칸만 채우고 나머지(국내컵/클럽
    대항전/슈퍼컵/클럽월드컵)는 전부 빈 값 — 이 대회들은 "상반기까지"라는
    개념 자체가 없다(리그처럼 왕복 2다리로 나뉘지 않음).

    [2026-08 신설, 신민용 요청: "이땐 경기 기록이 시즌 총 44경기면 22경기로
    나눠지겠지"] full_stat({"matches","goals","assists","rating"} — 그 해를
    마무리한 하반기 팀 기준 풀시즌 추정치, get_ai_player_career_history가
    hist.ai_player_season_stats에서 미리 조회해 넘겨줌)과 main_entry(그
    풀시즌 추정치가 실려있는 원본 entry dict)를 같이 받으면, 이 팀(상반기
    팀)에서 실제로 치른 경기 수(wins+draws+losses, 아래 조회)만큼 비율로
    골/도움을 쪼개 이 반기 몫으로 붙이고 main_entry에서는 그만큼 빼준다.

    [2026-09 확장, 신민용 요청: "골 어시 평점이든 2개로 나눠지면 상반기
    하반기 나눠서 하는게 맞는거 같은데... 역할로 나누고"] 경기수 비율만
    쓰면 "상반기 로테이션·하반기 주전"처럼 역할 자체가 바뀐 해도 두 줄이
    골/도움을 거의 절반씩 똑같이 나눠 가져 비현실적이었다(발롱도르 등에
    쓰이는 시즌 총합 자체는 절대 안 건드리는 선에서, 세계기록실 "표시"만
    역할 비중을 반영하도록 재설계 — 신민용이 A안으로 확정). formation_logic.
    _ROLE_TIER_WEIGHTS(주전40/로테이션30/대기25/유망주15, "전력외"는 유망주와
    같은 통계적 구간이라 동일 가중치)를 경기수에 곱해 반반기 가중치를
    만든다 — half_role==full_role(역할이 안 바뀐 흔한 이적)이면 가중치가
    똑같이 곱해져 서로 상쇄되므로 기존 "경기수 비율" 그대로 나온다(하위
    호환 100% 유지), 역할이 다를 때만 그 차이만큼 비중이 쏠린다.
    평점은 총합이 아니라 평균이라 그대로 복사해왔었는데, 이제 game_engine.
    _estimate_ai_season과 같은 골·도움 계수(0.02/0.015)로 "그 반기 몫의
    골/도움이 반영된" 평점을 반기별로 따로 계산한다(OVR 기반 기본 평점은
    시즌 내내 거의 고정이라 공유하고, 골/도움 가산분만 반기별로 분리) —
    AI는 선수 개인의 실제 경기 기록이 없어 정확한 반기 값이 아니라
    추정치의 비례 배분이라는 원칙은 그대로다."""
    from squad.formation_logic import _ROLE_TIER_WEIGHTS
    _ROLE_WEIGHT = dict(_ROLE_TIER_WEIGHTS)
    _ROLE_WEIGHT["전력외"] = _ROLE_WEIGHT.get("유망주", 15)  # 유망주와 같은 통계적 구간(나이만 다름)
    # [2026-09 신설] "핵심"은 _ROLE_TIER_WEIGHTS(인원 비율 표)에 없다 —
    # 주전 안에서 따로 뽑히는 세부 역할이라 그 표에 넣으면 티어 경계가
    # 틀어지기 때문이다(formation_logic.compute_squad_roles 참고). 여기에
    # 안 채워두면 아래 _DEFAULT_ROLE_WEIGHT(25, "대기" 수준)로 떨어져서
    # 핵심 선수의 반기 배분이 오히려 가장 불리해진다. 실제 출전률 비
    # (핵심 0.90 : 주전 0.80)를 주전 가중치에 곱한 값으로 둔다.
    _ROLE_WEIGHT["핵심"] = round(_ROLE_WEIGHT.get("주전", 40) * 0.90 / 0.80)
    _ROLE_WEIGHT["준주전"] = round(_ROLE_WEIGHT.get("주전", 40) * 0.67 / 0.80)   # [2026-11-16] 같은 출전률 비 방식
    _DEFAULT_ROLE_WEIGHT = _ROLE_WEIGHT.get("대기", 25)  # 역할 정보가 없을 때(과거 데이터 공백 등) 중간값 폴백
    trow = conn.execute("SELECT name FROM teams WHERE id=?", (team_id,)).fetchone()
    _yl_half = _youth_team_labels(conn, [team_id])   # [2026-11-26] 가상 유스(U-21)에서 시즌 중에 떠난 해의 상반기 줄
    if team_id in _yl_half:
        # [2026-11-26] 그 해 나이로 U-18/U-21(youth_age를 모르면 예전 이름 그대로)
        trow = {"name": _youth_stage_name(_yl_half[team_id][0], youth_age,
                                          _youth_aff_parent([team_id]).get(team_id, False))}
    entry = {"year": year, "league": None, "cup": None, "cl": None, "cwc": None, "sc": None,
             "dsc": None,
             "league_record": None, "cup_record": None, "cl_record": None, "cwc_record": None,
             "sc_record": None, "dsc_record": None, "league_champion": False, "cup_champion": False,
             "cwc_champion": False, "cl_champion": False, "cl_kind": None, "sc_champion": False,
             "dsc_champion": False,
             # [2026-08 신설] 이 두 키는 UI(_populate_player_team_box)가
             # "이 줄은 반기 스냅샷이니 _team_name_for_year(해당 연도의
             # 최종/하반기 소속팀)를 쓰지 말고 여기 적힌 원래(상반기) 팀
             # 이름을 그대로 쓰라"는 신호로 읽는다 — 같은 연도의 두 줄이
             # 서로 다른 팀 소속임을 정확히 구분해서 보여주기 위함.
             "_is_half": True, "_half_team_name": trow["name"] if trow else "?",
             "_half_team_id": team_id,   # [2026-11-03] 소속팀 칸 아래 국가 표시용
             "_half_position": half_position or None,
             # [2026-08 신설, 신민용 리포트: "상반기 팀에 역할이 안 뜬다 —
             # 뜨더라도 하반기 팀이랑 완전히 똑같이 뜨는데 실제로는 상반기
             # 팀에서 후보였다"] ai_transfer_log.player_role(이적 나가기
             # 직전, 그 팀 로스터 기준으로 이적 순간에 계산해둔 값 —
             # ai_lifecycle._transfer_market 참고)을 그대로 싣는다. UI가
             # role_checkpoints(그 해 "최종/하반기" 소속팀 스냅샷 하나뿐)
             # 대신 이 값을 쓰면, 상반기 팀은 상반기 팀 기준 역할을 보여줄
             # 수 있다.
             "_half_role": half_role or None}
    if team_id in _yl_half:
        entry["league"] = "유스"
        entry["_is_youth"] = True
    row = conn.execute(
        "SELECT league_id, season, wins, draws, losses, goals_for, goals_against "
        "FROM league_season_standings_half WHERE team_id=? AND year=?",
        (team_id, year)).fetchone()
    if not row:
        return entry
    entry["league_record"] = f"{row['wins']}승 {row['draws']}무 {row['losses']}패"
    lg = conn.execute("SELECT name, tier FROM leagues WHERE id=?", (row["league_id"],)).fetchone()
    all_half = conn.execute(
        "SELECT team_id, wins, draws, losses, goals_for, goals_against "
        "FROM league_season_standings_half WHERE league_id=? AND year=?",
        (row["league_id"], year)).fetchall()
    ranked = sorted(all_half, key=lambda r: (-(r["wins"] * 3 + r["draws"]),
                                              -(r["goals_for"] - r["goals_against"]), -r["goals_for"]))
    rank = next((i + 1 for i, r in enumerate(ranked) if r["team_id"] == team_id), None)
    if lg and rank:
        _lname, _n = lg["name"], len(ranked)
        if league_regions.config(row["league_id"], conn):      # [2026-12-22] 권역 리그는 권역 순위로
            _rp = league_regions.region_place(row["league_id"], team_id, [
                {"id": r["team_id"], "pts": r["wins"] * 3 + r["draws"], "gd": r["goals_for"] - r["goals_against"],
                 "goals_for": r["goals_for"]} for r in ranked], row["season"], conn)
            if _rp:
                _lname, rank, _n = f"{lg['name']} {_rp[0]}", _rp[1], _rp[2]
        entry["league"] = f"{_lname}({lg['tier']}부) [{rank}등/{_n}팀]  (상반기)"

    # [2026-08 신설, 신민용 요청: "44경기면 22경기로 나눠지겠지", 2026-09
    # 확장: 역할 가중치] 이 팀(상반기)에서 실제로 치른 경기 수(방금 조회한
    # row의 wins+draws+losses)에 역할 가중치를 곱해 비율로 full_stat(하반기
    # 팀 기준 풀시즌 추정치)을 쪼갠다 — half_role==full_role이면 가중치가
    # 상쇄돼 기존 경기수 비율과 동일한 결과가 나온다.
    # [2026-10 신설, 신민용 확정] 팀별로 나눠 저장된 해(hist.ai_player_season_team_stats)는 그 값을 그대로 —
    # 이전 팀 줄 = 이전 팀에서의 기록, 시즌을 마친 팀 줄 = 그 팀에서의 기록(두 줄 합 = 선수 시즌 총기록).
    if split and split.get(1) and split.get(2) and split[1].get("team_id") == team_id:
        _p1, _p2 = split[1], split[2]
        entry["_stat_matches"], entry["_stat_goals"] = _p1["matches"], _p1["goals"]
        entry["_stat_assists"], entry["_stat_rating"] = _p1["assists"], _p1["rating"]
        entry["_comp_stats"] = {"league": {k: _p1.get(k) for k in (
            "matches", "goals", "assists", "rating", "clean_sheets", "saves", "goals_conceded")}}
        if main_entry is not None:
            main_entry["_stat_matches"], main_entry["_stat_goals"] = _p2["matches"], _p2["goals"]
            main_entry["_stat_assists"], main_entry["_stat_rating"] = _p2["assists"], _p2["rating"]
            _m_comp = main_entry.get("_comp_stats")
            if _m_comp and _m_comp.get("league"):
                _m_comp["league"].update({k: _p2.get(k) for k in (
                    "matches", "goals", "assists", "rating", "clean_sheets", "saves", "goals_conceded")})
        return entry
    if full_stat and full_stat.get("matches"):
        half_matches = (row["wins"] or 0) + (row["draws"] or 0) + (row["losses"] or 0)
        full_matches = full_stat["matches"]
        if half_matches > 0 and full_matches > 0:
            _rest_matches = max(0, full_matches - half_matches)
            _half_w = _ROLE_WEIGHT.get(half_role, _DEFAULT_ROLE_WEIGHT) * half_matches
            _rest_w = _ROLE_WEIGHT.get(full_role, _DEFAULT_ROLE_WEIGHT) * _rest_matches
            ratio = min(1.0, _half_w / (_half_w + _rest_w)) if (_half_w + _rest_w) > 0 else 0.0
            half_goals = round((full_stat.get("goals") or 0) * ratio)
            half_assists = round((full_stat.get("assists") or 0) * ratio)
            half_saves = round((full_stat.get("saves") or 0) * ratio)
            half_conceded = round((full_stat.get("goals_conceded") or 0) * ratio)
            half_clean_sheets = round((full_stat.get("clean_sheets") or 0) * ratio)
            # [2026-09 신설] 평점도 반기별로 다르게 — OVR 기반 기본 평점은
            # game_engine._estimate_ai_season의 goals*0.02+assists*0.015
            # 가산분을 역산해 떼어낸 뒤(base), 각 반기 몫의 골/도움으로
            # 다시 가산한다. full_stat에 rating이 없으면(과거 데이터 공백)
            # 기존처럼 그대로 복사하는 폴백을 유지한다.
            _full_rating = full_stat.get("rating")
            if _full_rating is not None:
                _base_rating = (_full_rating - (full_stat.get("goals") or 0) * 0.02
                                 - (full_stat.get("assists") or 0) * 0.015)
                _half_rating = round(_base_rating + half_goals * 0.02 + half_assists * 0.015, 2)
            else:
                _half_rating = _full_rating
            entry["_stat_matches"] = half_matches
            entry["_stat_goals"] = half_goals
            entry["_stat_assists"] = half_assists
            entry["_stat_rating"] = _half_rating
            # [2026-09 버그수정, 신민용 리포트: "세계 축구 기록실에서 2005년
            # 중간 이적한 AI 선수 — 상반기 팀(예: 알 힐랄 와우) 줄을 클릭
            # 해도 아무것도 안 뜨고 하반기 팀(예: 영 스타즈) 줄만 클릭된다"]
            # ui/world_browser_window.py._populate_player_team_box는 그 해가
            # 펼쳐졌을 때 평점/골/도움 요약 박스를 entry["_comp_stats"]가
            # 있어야만 그린다(행 수 사전계산도 실제 렌더링도 이 키 하나로
            # 판정) — 바로 위 _stat_matches 등 top-level 필드는 복사(_player_
            # copy_rows)용으로만 읽히고 화면 렌더링 쪽은 보지 않는다. 그래서
            # 상반기 줄은 펼쳐도 화면엔 빈 칸이고, _comp_stats가 이미 채워져
            # 있던 하반기(메인) 줄만 정상적으로 보였다 — "위(하반기) 팀만
            # 클릭이 된다"로 보인 이유. 여기서도 채워야 실제로 그려진다.
            entry["_comp_stats"] = {"league": {
                "matches": half_matches, "goals": half_goals, "assists": half_assists,
                "rating": _half_rating, "clean_sheets": half_clean_sheets,
                "saves": half_saves, "goals_conceded": half_conceded}}
            if main_entry is not None:
                main_entry["_stat_matches"] = max(0, full_matches - half_matches)
                main_entry["_stat_goals"] = max(0, (full_stat.get("goals") or 0) - half_goals)
                main_entry["_stat_assists"] = max(0, (full_stat.get("assists") or 0) - half_assists)
                # [2026-09 확장] 평점도 위(상반기)와 같은 원리로 반기별
                # 몫(여기선 하반기=전체-상반기)의 골/도움을 반영해 다시
                # 계산한다 — 예전엔 "평균이라 안 나눈다"며 풀시즌 값을
                # 그대로 뒀는데, 그러면 상반기만 역할 반영되고 하반기는
                # 안 바뀐 값(=풀시즌과 동일)으로 남아 부자연스러웠다.
                if _full_rating is not None:
                    main_entry["_stat_rating"] = round(
                        _base_rating + main_entry["_stat_goals"] * 0.02
                        + main_entry["_stat_assists"] * 0.015, 2)
                # [2026-09 버그수정] main_entry["_comp_stats"]["league"]는 이
                # 함수 호출 전에 이미 "그 해 전체(하반기 팀 기준) 풀시즌" 값
                # (get_ai_player_career_history 위쪽 stat_by_year 루프)으로
                # 채워져 있다 — 위에서 상반기 몫을 방금 만든 entry로 옮겼으니
                # 그만큼 여기서도 빼야, 두 줄(상반기+하반기) 합계가 원래
                # 풀시즌 값과 맞고 경기/골/도움이 두 줄에 중복 표시되지
                # 않는다(44경기 시즌이면 상반기 22 + 하반기 22로 정확히
                # 나뉘어야 한다는 신민용 요청과 동일한 원칙).
                _m_comp = main_entry.get("_comp_stats")
                if _m_comp and _m_comp.get("league"):
                    _ml = _m_comp["league"]
                    _ml["matches"] = main_entry["_stat_matches"]
                    _ml["goals"] = main_entry["_stat_goals"]
                    _ml["assists"] = main_entry["_stat_assists"]
                    if _full_rating is not None:
                        _ml["rating"] = main_entry["_stat_rating"]
                    if _ml.get("saves") is not None:
                        _ml["saves"] = max(0, (_ml.get("saves") or 0) - half_saves)
                    if _ml.get("goals_conceded") is not None:
                        _ml["goals_conceded"] = max(0, (_ml.get("goals_conceded") or 0) - half_conceded)
                    if _ml.get("clean_sheets") is not None:
                        _ml["clean_sheets"] = max(0, (_ml.get("clean_sheets") or 0) - half_clean_sheets)
    return entry


def get_ai_player_season_stats(player_id):
    """[2026-08 신설, 신민용 요청: "세계 축구 기록실 연도별 기록 밑에 평균
    평점/골/도움 요약을 얇은 행으로 하나 더 보여달라"] ai_lifecycle.
    _snapshot_season_ratings가 시즌 전환마다 archive해둔 추정치(hist.
    ai_player_season_stats)를 그대로 읽는다 — get_ai_player_ovr_checkpoints
    와 완전히 같은 패턴. 반환: {year: {"matches","goals","assists","rating",
    "team_id"}}. 이 아카이브 신설 이전 시즌은 값이 없으므로(빈 dict)
    호출부가 "-"로 대체 표시해야 한다."""
    conn = get_conn()
    _yc, _yp = _hist_year_clause(conn)
    rows = conn.execute(
        "SELECT year, team_id, matches, goals, assists, rating, clean_sheets, saves, goals_conceded "
        f"FROM hist.ai_player_season_stats WHERE {_yc} AND player_id=? ORDER BY year ASC",
        (*_yp, player_id)).fetchall()
    conn.close()
    return {r["year"]: {"team_id": r["team_id"], "matches": r["matches"],
                         "goals": r["goals"], "assists": r["assists"],
                         "rating": r["rating"], "clean_sheets": r["clean_sheets"],
                         "saves": r["saves"], "goals_conceded": r["goals_conceded"]} for r in rows}


def get_ai_player_season_team_stats(player_id):
    """[2026-10 신설] 시즌 중 이적한 해의 팀별 리그 기록(hist.ai_player_season_team_stats) —
    {year: {1: 이전 팀 몫, 2: 시즌을 마친 팀 몫}}, 각 값은 get_ai_player_season_stats와 같은 키 + team_id.
    이 표가 생기기 전 시즌은 비어 있다(호출부가 예전 비례 배분으로 폴백)."""
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT year, half, team_id, matches, goals, assists, rating, clean_sheets, saves, goals_conceded "
            "FROM hist.ai_player_season_team_stats WHERE player_id=?", (player_id,)).fetchall()
    except Exception:
        rows = []
    conn.close()
    out = {}
    for r in rows:
        out.setdefault(r["year"], {})[r["half"]] = {
            "team_id": r["team_id"], "matches": r["matches"], "goals": r["goals"],
            "assists": r["assists"], "rating": r["rating"], "clean_sheets": r["clean_sheets"],
            "saves": r["saves"], "goals_conceded": r["goals_conceded"]}
    return out


def get_ai_player_season_stats_by_comp(player_id):
    """[2026-09 신설, 신민용 요청: "리그/국내컵/클럽대항전/슈퍼컵/클럽
    월드컵 다 평점·골·어시를 다르게 둬야 한다"] get_ai_player_season_
    stats(리그 전용)의 대회별 버전 — ai_lifecycle._snapshot_season_ratings가
    같이 archive해둔 hist.ai_player_season_stats_by_comp를 그대로 읽는다.
    반환: {year: {competition: {"matches","goals","assists","rating","clean_sheets",
    "saves","goals_conceded"}}}, competition은 'cup'/'cl'/'sc'/'cwc' 중
    그 해 실제로 데이터가 있는 것만."""
    conn = get_conn()
    _yc, _yp = _hist_year_clause(conn)
    rows = conn.execute(
        "SELECT year, competition, matches, goals, assists, rating, clean_sheets, saves, goals_conceded "
        f"FROM hist.ai_player_season_stats_by_comp WHERE {_yc} AND player_id=? ORDER BY year ASC",
        (*_yp, player_id)).fetchall()
    conn.close()
    out = {}
    for r in rows:
        out.setdefault(r["year"], {})[r["competition"]] = {
            "matches": r["matches"], "goals": r["goals"],
            "assists": r["assists"], "rating": r["rating"],
            "clean_sheets": r["clean_sheets"],
            "saves": r["saves"], "goals_conceded": r["goals_conceded"]}
    return out


def get_my_player_season_stats():
    """get_ai_player_season_stats의 my_player 버전 — my_player_season_stats
    (game_engine._end_of_season이 season_* 리셋 직전 실측값을 그대로
    archive)에서 읽는다. 반환: {year: {"matches","goals","assists","rating",
    "team_id"}}."""
    conn = get_conn()
    # [2026-10] GK 기록(선방·실점·클린시트) 컬럼 추가 — 예전 세이브(컬럼 없음)도 버티게 폴백.
    try:
        rows = conn.execute(
            "SELECT year, team_id, matches, goals, assists, rating, saves, goals_conceded, clean_sheets "
            "FROM my_player_season_stats ORDER BY year ASC").fetchall()
    except Exception:
        rows = conn.execute(
            "SELECT year, team_id, matches, goals, assists, rating, NULL AS saves, "
            "NULL AS goals_conceded, NULL AS clean_sheets "
            "FROM my_player_season_stats ORDER BY year ASC").fetchall()
    conn.close()
    return {r["year"]: {"team_id": r["team_id"], "matches": r["matches"],
                         "goals": r["goals"], "assists": r["assists"],
                         "rating": r["rating"], "saves": r["saves"],
                         "goals_conceded": r["goals_conceded"],
                         "clean_sheets": r["clean_sheets"]} for r in rows}


# ═══════════════════════════════════════════════════════════════
# [2026-09 신설] hist 선수 이력 4표의 PK가 (year, player_id...) 선행으로
# 바뀌면서(database._migrate_history_pk_year_first 참고) "WHERE player_id=?"
# 는 더 이상 선행키 조건이 아니다. SQLite는 연도 가짓수가 적을 때
# skip-scan으로 이 패턴을 잘 처리하지만, 그 판단은 sqlite_stat1(ANALYZE
# 결과)에 의존한다 — 통계가 없으면 계획이 SCAN으로 떨어져 선수 한 명
# 조회가 220ms까지 간다(실측). 세계기록실은 선수를 하나씩 열어보는
# 화면이라 그러면 통째로 먹통이 된다.
#
# 그래서 통계에 기대지 않는다. 연도 목록을 직접 넣어 PK 선행 컬럼까지
# 조건을 주면 어떤 상황에서도 PK 탐색이 보장된다(실측 0.013ms).
# 연도 수는 게임 한 판이 아무리 길어도 수십 개라 IN 목록 크기도 문제되지
# 않는다(SQLite 기본 변수 한도 32,766).
_HIST_YEAR_SPAN_CACHE = {}


def _hist_year_clause(conn, col="year"):
    """(SQL 조각, 파라미터 튜플) — 예: ("year IN (?,?,?)", (2000, 2001, 2002)).
    현재 연도를 캐시 키로 써서 한 해에 한 번만 범위를 조회한다."""
    try:
        cur_row = conn.execute(
            "SELECT current_year FROM season_state WHERE id=1").fetchone()
        cur = cur_row[0] if cur_row else None
    except Exception:
        cur = None
    hit = _HIST_YEAR_SPAN_CACHE.get(cur)
    if hit is None:
        lo = hi = None
        try:
            # [2026-10 성능] MIN과 MAX를 한 쿼리로 물으면 SQLite가 인덱스 끝값 최적화를 못
            # 해서 이력 표 전체를 읽는다(54만 명 세이브 1회 약 80ms, 해마다 커짐). 따로 물으면
            # 각각 인덱스 한쪽 끝만 본다 — 값은 같다.
            # [2026-11-27 성능, 신민용 리포트: "기록실 들어갈 때 딜레이"] 실제로는 OVR 이력 기본 키가 (선수, 연도)라
            # 따로 물어도 연도 끝값 조회가 안 되고 표 전체를 읽었다(40시즌 1,400만 줄 1초 — 세이브를 읽은 뒤 첫 선수
            # 상세에서). 범위를 게임 시작 연도·보관 순위표 연도(연도 색인)·현재 연도로 잡는다 — 이력은 시작 연도부터
            # 쌓이고(seed_initial_ovr_history) 끝은 현재 연도(+1 여유) 안이라 예전 범위를 다 덮는다(넓어도 결과는 같다).
            _cands_lo, _cands_hi = [], []
            try:
                from database import get_game_start_year
                _sy = get_game_start_year()
                if _sy is not None:
                    _cands_lo.append(int(_sy))
            except Exception:
                pass
            _lo = conn.execute("SELECT MIN(year) FROM hist.league_season_standings").fetchone()
            _hi = conn.execute("SELECT MAX(year) FROM hist.league_season_standings").fetchone()
            if _lo and _lo[0] is not None:
                _cands_lo.append(int(_lo[0]))
            if _hi and _hi[0] is not None:
                _cands_hi.append(int(_hi[0]) + 1)
            if cur is not None:
                _cands_hi.append(int(cur) + 1)
            if _cands_lo and _cands_hi:
                lo, hi = min(_cands_lo), max(_cands_hi)
        except Exception:
            pass
        if lo is None or hi is None:   # 위 값을 못 구하면 예전 방식(이력 표의 실제 최소·최대)
            try:
                _lo = conn.execute("SELECT MIN(year) FROM hist.ai_player_ovr_history").fetchone()
                _hi = conn.execute("SELECT MAX(year) FROM hist.ai_player_ovr_history").fetchone()
                lo, hi = (_lo[0] if _lo else None), (_hi[0] if _hi else None)
            except Exception:
                pass
        if lo is None or hi is None:
            # 이력이 아직 하나도 없는 새 세이브 — 현재 연도 주변만 훑는다.
            base = cur or 2000
            lo, hi = base - 1, base + 1
        if cur is not None:
            lo, hi = min(lo, cur), max(hi, cur)
        # 스냅샷이 이 조회 뒤에 기록되는 경우까지 감안해 양쪽으로 한 해씩 더.
        hit = tuple(range(lo - 1, hi + 2))
        _HIST_YEAR_SPAN_CACHE.clear()
        _HIST_YEAR_SPAN_CACHE[cur] = hit
    return "%s IN (%s)" % (col, ",".join("?" * len(hit))), hit


def get_ai_player_ovr_checkpoints(player_id):
    """[2026-08 신설, 신민용 요청: "년도별로 선수 OVR도 표시하면 좋을거
    같은데... 그때 뛸 때 OVR을 표시해줘"]

    [2026-08 확장, 신민용 리포트: "선수 검색에서 OVR이 이적 순간에만
    찍히던데, 1년 단위로 그 해 OVR이 다 찍혀있어야 한다"] 이젠 매
    시즌(오프시즌 성장/노화 처리 직후, ai_lifecycle.run_ai_offseason)
    전 선수의 그 해 OVR을 ai_player_ovr_history에 통째로 저장해두므로,
    이적이 없었던 해도 정확한 값을 그대로 보여줄 수 있다 — 더 이상
    ai_transfer_log(이적이 일어난 해만 기록)에 기대지 않는다. 반환:
    {year: ovr}. 이 아카이브가 생기기 전(과거) 세이브를 이어하는
    경우처럼 기록이 아예 없는 선수는 빈 dict."""
    conn = get_conn()
    _yc, _yp = _hist_year_clause(conn)
    rows = conn.execute(
        f"SELECT year, ovr FROM hist.ai_player_ovr_history WHERE {_yc} AND player_id=? "
        "ORDER BY year ASC", (*_yp, player_id)).fetchall()
    conn.close()
    # [2026-10 변경, 신민용 확정] 화면 연도 = 그 해 시즌 시작 OVR(전년도 이력 행) — season_start_ovr_map.
    # 이 함수는 화면 표시(선수 검색 연도별 기록 OVR 칸) 전용이다.
    return season_start_ovr_map({r["year"]: r["ovr"] for r in rows})


def get_ai_player_position_checkpoints(player_id):
    """[2026-08 신설, 신민용 요청: "이 시즌에 얘가 어디 포지션을 갔는지가
    중요한거야"] get_ai_player_ovr_checkpoints와 완전히 같은 패턴 —
    ai_player_position_history(매 시즌 전환마다 ai_lifecycle._snapshot_
    season_positions가 그 시즌 포메이션 기준 실제 슬롯을 기록)에서 그대로
    읽는다. 반환: {year: position}. 이 아카이브 신설 이전 시즌은 여기
    없으므로(빈 dict), 호출부가 기존처럼 ai_transfer_log 기반 등록
    포지션으로 대체 표시해야 한다."""
    conn = get_conn()
    _yc, _yp = _hist_year_clause(conn)
    rows = conn.execute(
        f"SELECT year, position FROM hist.ai_player_position_history WHERE {_yc} AND player_id=? "
        "ORDER BY year ASC", (*_yp, player_id)).fetchall()
    conn.close()
    return {r["year"]: r["position"] for r in rows if r["position"]}


def get_ai_player_role_checkpoints(player_id):
    """[2026-08 신설, 신민용 요청: "소속팀 대회 기록에 그 해 주전/로테이션/
    대기/유망주였는지 연도별로 표시, 위(요약행)의 단일 스냅샷 태그는
    빼고 아래(연도별 기록)로 옮겨라"] get_ai_player_position_checkpoints
    와 완전히 같은 패턴 — ai_player_position_history.role(매 시즌 전환
    마다 ai_lifecycle._snapshot_season_positions가 그 해 실제 로스터
    기준으로 계산해 남김, formation_logic.compute_squad_roles 참고)에서
    그대로 읽는다. 반환: {year: role}. 이 컬럼 신설 이전 시즌은 값이
    없으므로(빈 dict) 호출부가 "-"로 대체 표시해야 한다."""
    conn = get_conn()
    _yc, _yp = _hist_year_clause(conn)
    rows = conn.execute(
        f"SELECT year, role FROM hist.ai_player_position_history WHERE {_yc} AND player_id=? "
        "ORDER BY year ASC", (*_yp, player_id)).fetchall()
    conn.close()
    return {r["year"]: r["role"] for r in rows if r["role"]}


def get_ai_player_position_checkpoints_half(player_id):
    """get_ai_player_position_checkpoints의 "상반기" 버전 — hist.
    ai_player_position_history_half(ai_lifecycle._snapshot_team_lineup_half가
    겨울 이적시장 열리기 직전에 찍는 스냅샷)에서 읽는다. 반환:
    {year: position}. get_ai_player_career_history가 "팀은 안 바뀌었는데
    역할만 바뀐 해" 판정 및 상반기 줄 표시에 쓴다."""
    conn = get_conn()
    _yc, _yp = _hist_year_clause(conn)
    rows = conn.execute(
        f"SELECT year, position FROM hist.ai_player_position_history_half "
        f"WHERE {_yc} AND player_id=? ORDER BY year ASC", (*_yp, player_id)).fetchall()
    conn.close()
    return {r["year"]: r["position"] for r in rows if r["position"]}


def get_ai_player_role_checkpoints_half(player_id):
    """get_ai_player_role_checkpoints의 "상반기" 버전 — 위 get_ai_player_
    position_checkpoints_half와 같은 표에서 role만 읽는다. 반환:
    {year: role}."""
    conn = get_conn()
    _yc, _yp = _hist_year_clause(conn)
    rows = conn.execute(
        f"SELECT year, role FROM hist.ai_player_position_history_half "
        f"WHERE {_yc} AND player_id=? ORDER BY year ASC", (*_yp, player_id)).fetchall()
    conn.close()
    return {r["year"]: r["role"] for r in rows if r["role"]}


def get_my_player_ovr_checkpoints():
    """get_ai_player_ovr_checkpoints의 my_player 버전 — my_player_ovr_history
    (game_engine._end_of_season이 매 시즌전환마다 기록, 세이브 첫 해는
    database.seed_my_player_initial_ovr가 채움)에서 그대로 읽는다.
    반환: {year: ovr}."""
    conn = get_conn()
    rows = conn.execute("SELECT year, ovr FROM my_player_ovr_history ORDER BY year ASC").fetchall()
    conn.close()
    # [2026-10 변경] AI와 같은 기준 — 화면 연도 = 그 해 시즌 시작 OVR(전년도 이력 행).
    return season_start_ovr_map({r["year"]: r["ovr"] for r in rows})


def get_my_player_position_checkpoints():
    """get_ai_player_position_checkpoints의 my_player 버전 — my_player_
    position_history(ai_lifecycle.snapshot_my_player_position이 매
    시즌전환마다 기록)에서 그대로 읽는다. 반환: {year: position}."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT year, position FROM my_player_position_history ORDER BY year ASC").fetchall()
    conn.close()
    return {r["year"]: r["position"] for r in rows if r["position"]}


def get_my_player_role_checkpoints():
    """get_ai_player_role_checkpoints의 my_player 버전 — 같은 테이블의
    role 컬럼에서 읽는다. 반환: {year: role}.
    [2026-10 버그수정, 신민용 리포트: "44경기 중 42경기를 뛰었는데 세계 검색에선 전력외"] 내 선수는
    실제 리그 출전 비율로 역할을 보정해서 돌려준다(ai_lifecycle.my_role_from_play — 주전 70%+/
    로테이션 40~70%/대기 10~40%/10% 미만은 23세 미만 유망주·23세 이상 전력외). 새 시즌은 저장할 때 이미 보정되지만, 예전에 OVR 순위만으로
    저장된 시즌도 바로 맞게 보이도록 읽을 때 한 번 더 건다(이미 보정된 값은 그대로 나온다)."""
    from ai_lifecycle import my_role_from_play
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT year, role FROM my_player_position_history ORDER BY year ASC").fetchall()
        out = {r["year"]: my_role_from_play(conn, r["year"], r["role"]) for r in rows if r["role"]}
        # [2026-10 버그수정, 신민용 리포트: "군 복무한 2001년 역할이 '-'로 빠져 있다"] 역할 스냅샷 줄이 없거나
        # 비어 있어도 그 해 시즌 기록(my_player_season_stats)이 있으면 같은 기준(실제 출전 비율·나이)으로
        # 채운다 — 비율을 못 구하면(팀 경기 5경기 미만 등) 예전처럼 비워 둔다.
        try:
            for (y,) in conn.execute("SELECT year FROM my_player_season_stats ORDER BY year").fetchall():
                if y not in out:
                    _r = my_role_from_play(conn, y, "")
                    if _r:
                        out[y] = _r
        except Exception:
            pass
        return out
    finally:
        conn.close()


# [2026-10 신설, 신민용 리포트: "선수 검색에서 플레이어를 보면 리그만 기록이 뜨고 나머지가
# 안 뜬다"] 내 선수 연도 펼침의 대회별 평점·골·도움(GK 선방·실점). AI는 시즌 추정 요약
# (hist.ai_player_season_stats_by_comp)이 있지만 나는 그런 요약 표가 없어서 리그만 채웠었다.
# 나는 매 경기가 실제로 시뮬레이션돼 각 대회 경기 표에 my_played/my_goals/... 실측이 남으므로
# 그걸 연도·그 경기 당시 내 팀별로 바로 집계한다(대회 키는 AI 요약과 같다 — 클럽 대항전은
# 챔스·유로파·컨퍼런스 합산). 실점은 my_conceded가 있는 표는 그 값, 없는 표는 그 경기 상대 득점.
# (표, 토너먼트 표, 대회 키, 내 팀 식, 실점 식)
_MY_CLUB_COMP_TABLES = (
    ("cup_matches", "cup_tournaments", "cup", "m.my_team_id", None),
    ("cl_matches", "cl_tournaments", "cl", "m.my_team_id", "m.my_conceded"),
    ("el_matches", "el_tournaments", "cl", "m.my_team_id", "m.my_conceded"),
    ("ecl_matches", "ecl_tournaments", "cl", "m.my_team_id", "m.my_conceded"),
    ("sc_matches", "sc_tournaments", "sc", "m.my_team_id", "m.my_conceded"),
    ("cwc_matches", "cwc_tournaments", "cwc", "t.my_team_id", None),
    ("lower_cup_matches", "lower_cup_tournaments", "lower_cup", "m.my_team_id", None),
    ("domestic_sc_matches", "domestic_sc_tournaments", "dsc", "m.my_team_id", "m.my_conceded"),
    # [2026-12-14 신설] 카라바오컵(잉글랜드 리그컵) — 화면은 국내컵 칸 아래에 이어 그린다.
    ("carabao_matches", "carabao_tournaments", "carabao", "m.my_team_id", None),
)


def get_my_club_comp_stats():
    """반환: {year: {team_id: {comp: {"matches","goals","assists","rating","saves","goals_conceded"}}}}.
    team_id 0 = 그 경기 당시 팀이 기록되지 않은 옛 행(호출부가 그 해 마무리 팀 몫으로 본다)."""
    conn = get_conn()
    acc = {}
    try:
        for mt, tt, comp, team_expr, conc_expr in _MY_CLUB_COMP_TABLES:
            if conc_expr is None:
                conc_expr = (f"CASE WHEN m.home_team_id={team_expr} THEN m.away_score "
                             f"WHEN m.away_team_id={team_expr} THEN m.home_score ELSE 0 END")
            try:
                rows = conn.execute(
                    f"""SELECT t.year AS year, COALESCE({team_expr}, 0) AS team_id,
                               COUNT(*) AS n, COALESCE(SUM(m.my_goals),0) AS g,
                               COALESCE(SUM(m.my_assists),0) AS a,
                               COALESCE(SUM(m.my_rating),0) AS rsum,
                               COALESCE(SUM(m.my_saves),0) AS sv,
                               COALESCE(SUM({conc_expr}),0) AS gc
                        FROM {mt} m JOIN {tt} t ON m.tournament_id=t.id
                        WHERE m.my_played=1
                        GROUP BY t.year, COALESCE({team_expr}, 0)""").fetchall()
            except Exception:
                continue    # 옛 세이브에 표/컬럼이 없으면 그 대회만 건너뜀
            for r in rows:
                if not r["n"]:
                    continue
                d = acc.setdefault(r["year"], {}).setdefault(r["team_id"] or 0, {}).setdefault(
                    comp, {"matches": 0, "goals": 0, "assists": 0, "rsum": 0.0,
                           "saves": 0, "goals_conceded": 0})
                d["matches"] += r["n"]
                d["goals"] += r["g"]
                d["assists"] += r["a"]
                d["rsum"] += r["rsum"] or 0.0
                d["saves"] += r["sv"]
                d["goals_conceded"] += r["gc"]
    finally:
        conn.close()
    for _yd in acc.values():
        for _td in _yd.values():
            for _cs in _td.values():
                _cs["rating"] = round(_cs.pop("rsum") / _cs["matches"], 2) if _cs["matches"] else 0.0
    return acc


def _merge_my_comp_stats(dst, src):
    """대회별 요약 dict 합치기(같은 대회가 두 팀 키에 나뉘어 있을 때 — 평점은 경기수 가중)."""
    for comp, cs in (src or {}).items():
        if comp not in dst:
            dst[comp] = dict(cs)
            continue
        d = dst[comp]
        n = d["matches"] + cs["matches"]
        d["rating"] = round((d["rating"] * d["matches"] + cs["rating"] * cs["matches"]) / n, 2) if n else 0.0
        for k in ("matches", "goals", "assists", "saves", "goals_conceded"):
            d[k] = (d.get(k) or 0) + (cs.get(k) or 0)


def get_my_player_career_history():
    """[2026-08 신설, 신민용 리포트: "선수 검색에서 나를 보면 1992년에도
    울산으로 뜨는데 실제 커리어는 광주였다"] get_ai_player_career_history는
    내부적으로 get_ai_player_team_timeline(ai_transfer_log 기반)을 쓰는데,
    ai_transfer_log는 "AI끼리의" 이적만 기록하는 로그라 my_player의 이적은
    거기 전혀 안 남는다 — 그 결과 my_player로 이 파이프라인을 태우면
    "현재 소속팀 하나로 전체 기간을 채운" 완전히 틀린 타임라인이 나왔다
    (모든 과거 연도가 지금 소속팀으로 표시됨).

    career_entries(내가 실제로 재직했던 기간의 원본 — 게임 내 "커리어"
    화면이 이미 정확히 보여주는 바로 그 데이터, start_year/start_week~
    end_year/end_week·팀·리그·그 재직기간 승무패까지 전부 있음)를 직접
    사용해 연도별로 재구성한다. 같은 해에 상/하반기 이적이 있으면(그 해를
    나눠 걸치는 재직 기록이 2개 이상) get_ai_player_career_history가
    AI에 대해 하는 것과 동일한 모양으로 — "하반기"(그 해를 마무리한 팀)
    전체 기록 한 줄 + 그 아래 "상반기"(먼저 있던 팀)의 그 재직 기간 동안
    실제로 쌓인 승무패 요약 한 줄을 추가한다. AI 쪽은 이 상반기 요약을
    league_season_standings_half(반기 스냅샷 테이블)에서 가져오지만,
    my_player는 career_entries 자신의 wins/draws/losses가 이미 정확히
    "그 재직 기간 동안" 값이라 별도 스냅샷 조회 없이 그대로 쓸 수 있다.
    한 번도 팀이 없었던 해(무소속 공백 연도)는 어떤 재직 기록도 그 해를
    걸치지 않으므로 자연히 행 자체가 안 생긴다.

    반환 형식은 get_ai_player_career_history와 완전히 동일 — {"awards":
    {...}, "years": [...]} — _populate_player_team_box가 그대로 쓸 수
    있다. 각 non-half entry에는 그 해의 실제 소속팀 이름을 _main_team_name
    으로 같이 담아, 호출부가 get_ai_player_team_timeline을 다시 거치지
    않고도(내가 여기서 이미 정확히 알고 있으므로) 바로 쓸 수 있게 한다."""
    conn = get_conn()
    # [2026-08 확장, 신민용 요청: "연도별 기록 밑에 평균 평점/골/도움 요약을
    # 얇은 행으로 하나 더"] matches/goals/assists/avg_rating을 추가로 읽는다
    # — 시즌 중 이적한 해의 "상반기(먼저 있던 팀)" 몫은 이 실측 스틴트
    # 값을 그대로 쓴다(아래 prev_st 루프 참고, AI처럼 추정할 필요가 없다 —
    # 나는 매 경기 실제로 시뮬레이션되므로 이 컬럼들이 이미 정확한 실측치).
    # [2026-09 확장, 신민용 리포트: "연봉·계약·이적료가 하나도 안 뜬다"]
    # salary/contract_years/transfer_type/transfer_fee도 같이 읽는다 —
    # 이 스틴트 행 자체가 "그 스틴트 시작 시점의 실제 계약 조건"을 이미
    # 정확히 담고 있어(AI처럼 transfer_log를 별도로 뒤져 추정할 필요 없음).
    stints = [dict(r) for r in conn.execute(
        "SELECT team_id, team_name, league_name, tier, position, start_year, start_week, "
        "end_year, end_week, wins, draws, losses, matches, goals, assists, avg_rating, "
        "salary, contract_years, transfer_type, transfer_fee, saves, goals_against "
        "FROM career_entries ORDER BY start_year ASC, start_week ASC, id ASC").fetchall()]
    # [2026-10 신설, 신민용 리포트: "1995년 김포 FC 1년 임대인데 계약 5년으로 뜬다(부천 계약과 겹침)"]
    # 임대 줄의 contract_years는 원소속팀 계약 기간이다 — 임대 기간은 임대처에서 연속으로 보낸
    # 재직 기록(같은 팀 연속 줄)으로 계산한다. 진행 중인 임대면 예정 복귀 시점(loan_end_year/half).
    try:
        _my_loan = conn.execute("SELECT current_team_id, loan_from_team_id, loan_end_year, loan_end_half "
                                "FROM my_player WHERE id=1").fetchone()
        _my_loan = dict(_my_loan) if _my_loan else {}
    except Exception:
        _my_loan = {}
    conn.close()
    _stint_idx = {id(_s): _i for _i, _s in enumerate(stints)}

    def _my_loan_length(st_):
        """임대 줄(st_)부터 같은 팀 연속 재직 기간 → (년, 6개월 여부). 못 구하면 (None, False)."""
        i0 = _stint_idx.get(id(st_))
        if i0 is None:
            return None, False
        j = i0
        while j + 1 < len(stints) and stints[j + 1]["team_id"] == st_["team_id"]:
            j += 1
        last = stints[j]
        sy, sw = st_["start_year"], (st_.get("start_week") or 1)
        ey, ew = last.get("end_year") or 0, last.get("end_week") or 0
        if j == len(stints) - 1 and (_my_loan.get("loan_from_team_id") or 0) \
                and _my_loan.get("current_team_id") == st_["team_id"] and _my_loan.get("loan_end_year"):
            ey = _my_loan["loan_end_year"]                     # 진행 중 — 예정 복귀 시점까지
            ew = 26 if _my_loan.get("loan_end_half") else 52
        if not ey:
            return None, False
        halves = max(1, round(max(0, (ey - sy) * 52 + (ew - sw)) / 26))
        return halves // 2, bool(halves % 2)

    def _apply_my_contract_display(e_, st_, y_):
        """[2026-10 신민용 요청: "선수 검색에서 나도 AI처럼 입단·임대는 처음 한 해에만 — FC 안양이면 1992년에만
        계약 3년, 1993년엔 기록 안 뜨게 / 임대는 복귀했으면 복귀만"] 계약 줄 표시 규칙.
          · 그 계약이 시작된 해(들어온 경로가 적힌 그 줄의 시작 연도)에만 연봉 줄을 보인다 — 계약이 이어지는
            해의 줄은 들어온 경로가 비어 있다("[기록]"으로 뜨던 줄).
          · 임대: 계약 기간 대신 실제 임대 기간.
          · 임대 복귀: 계약 기간 없이 "[복귀]"만."""
        tt_ = st_.get("transfer_type") or ""
        e_["salary_is_first_year"] = bool(tt_) and y_ == st_["start_year"]
        if tt_ == "임대":
            _ly, _lh = _my_loan_length(st_)
            if _ly is not None:
                e_["salary_contract_years"] = _ly
                e_["salary_contract_half"] = _lh
                e_.pop("salary_debut_year", None)
        elif tt_ in ("임대 복귀", "복귀", "제대"):   # [2026-10] 전역도 원 소속 계약이 이어짐 → 계약 표시 없음
            e_.pop("salary_contract_years", None)
            e_.pop("salary_debut_year", None)
            e_["salary_contract_half"] = False
        elif tt_ == "입대":   # AI와 같은 표시 — 계약 기간이 아니라 복무 2년(원소속 계약 유지 여부와 무관)
            from constants import MILITARY_SERVICE_YEARS
            e_["salary_contract_years"] = MILITARY_SERVICE_YEARS
            e_["salary_contract_half"] = False
            e_.pop("salary_debut_year", None)
        elif tt_ in ("진급", "강등"):   # 입대 때의 2년이 이어짐 → 계약 표시 없음(AI와 같다)
            e_.pop("salary_contract_years", None)
            e_.pop("salary_debut_year", None)
            e_["salary_contract_half"] = False
    # [2026-10] 리그 외 대회(국내컵·클럽 대항전·슈퍼컵 등) 실측 — get_my_club_comp_stats 주석.
    try:
        _my_comp_by_year = get_my_club_comp_stats()
    except Exception:
        _my_comp_by_year = {}
    # "그 해를 마무리한(하반기)" 팀 기준 연도별 실측 요약 — my_player_
    # season_stats(game_engine._end_of_season이 season_* 리셋 직전 archive).
    _my_stat_by_year = get_my_player_season_stats()

    _empty_awards = {"league": 0, "cup": 0, "cl": 0, "cwc": 0,
                      "cl_champions": 0, "el_champions": 0, "ecl_champions": 0, "sc_champions": 0,
                      "dsc_champions": 0, "lower_cup_champions": 0, "carabao_champions": 0}
    # [2026-12-04 ③] 가상 유스 경력(my_youth_history, 조회만) — 프로 재직이 없는 해에만 연도 줄을 더한다(아래 끝).
    try:
        from youth import my_youth as _MYV
        _yrows = _MYV.career_youth_rows()
    except Exception:
        _MYV, _yrows = None, []
    if not stints and not _yrows:
        return {"awards": dict(_empty_awards), "years": []}

    cur_year = get_current_game_year()
    for st in stints:
        if not st["end_year"]:
            # 0 = 아직도 재직 중인(닫히지 않은) 기록 — 지금(현재 게임
            # 연도)까지 걸치는 것으로 취급.
            st["end_year"] = cur_year or st["start_year"]

    by_year = {}
    for st in stints:
        # [2026-08 버그수정, 신민용 리포트: "2001년 이적하면 2002년 시즌
        # 시작할 때 실제로 반영되는데, 이걸 2002년 극초반엔 예전 팀에
        # 있었다고 잘못 인식해서 상/하반기 스플릿이 생긴다"] join_team()
        # 이 실제로 실행되는 시점(reserve_join_transfer로 예약된 이적이
        # "다음 시즌 시작 주차"에 발동)의 연도/주차를 그대로 이전 팀
        # 재직기록의 end_year/end_week로 찍어버려서(game_engine._save_
        # career_entry), 실제로는 그 해에 단 1경기도 안 뛰었는데 그 해도
        # "재직했다"고 겹쳐 잡히는 경계 아티팩트가 있다 — 그 결과 진짜
        # 이적(그 해 안에서 실제로 절반씩 뛴 경우)과 구분이 안 돼서
        # 스크린샷처럼 "0승 0무 0패"짜리 유령 반기 행이 끼어들었다.
        # 이 스틴트의 마지막 해(end_year)가 시작 해(start_year)와
        # 다르면서(=진짜 여러 해를 걸친 재직) 그 해에 실제 기록(승+무+
        # 패)이 하나도 없으면, 그 해는 이 재직 기록이 실제로 걸친 해로
        # 치지 않는다(마지막 해만 잘라내고 나머지는 그대로 유지).
        _end_y = st["end_year"]
        if (_end_y != st["start_year"]
                and not ((st.get("wins") or 0) + (st.get("draws") or 0) + (st.get("losses") or 0))):
            _end_y -= 1
        for y in range(st["start_year"], _end_y + 1):
            by_year.setdefault(y, []).append(st)

    _hist_cache = {}
    def _hist_for(tid_):
        if tid_ not in _hist_cache:
            _hist_cache[tid_] = get_team_history(tid_) if tid_ else {"awards": {}, "years": []}
        return _hist_cache[tid_]

    # [2026-09 신설, 신민용 리포트: "상/하반기 이적한 해엔 챔스/국내컵/
    # 슈퍼컵/클럽월드컵 결과가 하반기 팀 자체 역사를 그대로 갖다 쓰는데,
    # 그게 내가 실제로 등록돼 있던 대회인지는 안 따진다"] _hist_for로 얻는
    # "그 팀 자체의 그 해 성적"은 team_id 하나가 그 대회 entries에 실제로
    # 들어있었는지만 볼 뿐, '나'라는 특정 선수가 그 등록의 주체였는지는
    # 모른다 — 아시아 챔스를 뛰고 시즌 중 아스날로 이적하면, 아스날이
    # (나와 무관하게) 그 해 유럽 챔스에서 낸 자체 성적이 하반기 줄에
    # 그대로 붙어버렸다(내가 뛴 건 아시아 챔스인데). cl/el/ecl/cup/sc/
    # cwc 각 대회 테이블의 my_in=1 행이 정확히 "내가 등록됐던 팀"이므로,
    # 그 team_id와 지금 붙이려는 스틴트의 team_id가 같을 때만 인정한다.
    # [2026-10 버그수정, 신민용 리포트 9번] "등록팀"만으로는 부족했다 —
    # 대회가 내가 떠난 뒤에 열리면 등록은 옛 팀에 남아 있는데 나는 그
    # 경기에 없었다(헤드리스 재현: 도르트문트가 챔스 준우승으로 유럽
    # 슈퍼컵에 나가고 23~24주에 대진이 짜여 등록이 도르트문트로 남았는데,
    # 나는 25주에 밀란으로 떠났고 슈퍼컵은 29주에 열려 도르트문트가 우승
    # → 내 trophy_log엔 없는데 선수 검색엔 "슈퍼컵 우승 1회"). my_result는
    # 각 엔진이 "내 팀의 그 대회 여정이 끝난 순간"(탈락/결승)에, 내가 그
    # 팀에 등록된 채로 그 자리에 있을 때만 적는 값이라(record_my_exit 등),
    # 이게 비어 있지 않은 등록만 "그 대회 결과가 내 것"으로 본다. 3·4부
    # 국내컵은 대회 단위 my_result를 적지 않으므로 등록팀으로만 본다
    # ("lower" — 하반기에만 열려 겨울 이적과 겹치지 않는다).
    _MYRES = "AND COALESCE(my_result,'')!=''"

    def _my_registered_club_comp_teams(year_):
        conn_ = get_conn()
        cl_team = None
        for _tbl in ("cl_tournaments", "el_tournaments", "ecl_tournaments"):
            _r = conn_.execute(
                f"SELECT my_team_id FROM {_tbl} WHERE year=? AND my_in=1 {_MYRES} LIMIT 1",
                (year_,)).fetchone()
            if _r and _r["my_team_id"]:
                cl_team = _r["my_team_id"]
                break
        cup_teams = {_r["my_team_id"] for _r in conn_.execute(
            f"SELECT my_team_id FROM cup_tournaments WHERE year=? AND my_in=1 {_MYRES}",
            (year_,)).fetchall() if _r["my_team_id"]}
        _sc = conn_.execute(
            f"SELECT my_team_id FROM sc_tournaments WHERE year=? AND my_in=1 {_MYRES} LIMIT 1",
            (year_,)).fetchone()
        _dsc = conn_.execute(
            f"SELECT my_team_id FROM domestic_sc_tournaments WHERE year=? AND my_in=1 {_MYRES} LIMIT 1",
            (year_,)).fetchone()
        _cwc = conn_.execute(
            f"SELECT my_team_id FROM cwc_tournaments WHERE year=? AND my_in=1 {_MYRES} LIMIT 1",
            (year_,)).fetchone()
        lower_teams = {_r["my_team_id"] for _r in conn_.execute(
            "SELECT my_team_id FROM lower_cup_tournaments WHERE year=? AND my_in=1",
            (year_,)).fetchall() if _r["my_team_id"]}
        try:   # [2026-12-14] 카라바오컵 — 3·4부컵과 같은 기준(그 해 내가 등록돼 뛴 팀)
            kb_teams = {_r["my_team_id"] for _r in conn_.execute(
                "SELECT my_team_id FROM carabao_tournaments WHERE year=? AND my_in=1",
                (year_,)).fetchall() if _r["my_team_id"]}
        except Exception:
            kb_teams = set()
        conn_.close()
        return {"cl": cl_team, "cup": cup_teams, "lower": lower_teams, "carabao": kb_teams,
                "sc": (_sc["my_team_id"] if _sc and _sc["my_team_id"] else None),
                "dsc": (_dsc["my_team_id"] if _dsc and _dsc["my_team_id"] else None),
                "cwc": (_cwc["my_team_id"] if _cwc and _cwc["my_team_id"] else None)}

    def _club_fields_from(team_id_, year_):
        """team_id_의 team_hist에서 그 해 클럽대항전/국내컵/슈퍼컵/
        클럽월드컵 필드만 뽑아온다(리그는 항상 별도 로직이 따로 처리)."""
        h = _hist_for(team_id_)
        s = next((e for e in h["years"] if e["year"] == year_), None)
        if not s:
            return {}
        return {k: s.get(k) for k in (
            "cup", "cup_record", "cup_champion",
            "cl", "cl_record", "cl_champion", "cl_kind",
            "sc", "sc_record", "sc_champion",
            "dsc", "dsc_record", "dsc_champion",
            "cwc", "cwc_record", "cwc_champion",
            "carabao", "carabao_record", "carabao_champion")}

    _CLUB_FIELD_GROUPS = {
        "cl": ("cl", "cl_record", "cl_champion", "cl_kind"),
        "sc": ("sc", "sc_record", "sc_champion"),
        "dsc": ("dsc", "dsc_record", "dsc_champion"),
        "cwc": ("cwc", "cwc_record", "cwc_champion"),
        "cup": ("cup", "cup_record", "cup_champion"),
        "carabao": ("carabao", "carabao_record", "carabao_champion"),
    }

    def _clear_club_field(e, group):
        for k in _CLUB_FIELD_GROUPS[group]:
            e[k] = None if k != f"{group}_champion" else False


    def _count_trophies(e, awards_):
        if is_league_title_text(e.get("league")):
            awards_["league"] += 1
        if e.get("cup") and "[우승]" in e["cup"]:
            awards_["cup"] += 1
        if e.get("carabao") and "[우승]" in e["carabao"]:     # [2026-12-14] 카라바오컵
            awards_["carabao_champions"] += 1
        # [2026-09 확장] get_ai_player_career_history와 동일 원칙 — 3부/4부
        # 국내컵 우승(cl_kind=="lower_cup")은 cl/cl_champions에 안 섞고
        # 전용 카운터로 뺀다(국내컵 상자 위에 청록색으로 얹기 위함).
        if e.get("cl") and "[우승]" in e["cl"]:
            if e.get("cl_kind") == "lower_cup":
                awards_["lower_cup_champions"] += 1
            else:
                awards_["cl"] += 1
                if e.get("cl_kind") == "champions": awards_["cl_champions"] += 1
                elif e.get("cl_kind") == "europa": awards_["el_champions"] += 1
                elif e.get("cl_kind") == "conference": awards_["ecl_champions"] += 1
        if e.get("cwc") and "[우승]" in e["cwc"]:
            awards_["cwc"] += 1
        if e.get("sc") and "[우승]" in e["sc"]:
            awards_["sc_champions"] += 1
        if e.get("dsc") and "[우승]" in e["dsc"]:
            awards_["dsc_champions"] += 1

    awards = dict(_empty_awards)
    out = []
    for y in sorted(by_year.keys(), reverse=True):
        sts = sorted(by_year[y], key=lambda s: (s["start_year"], s["start_week"] or 0))
        main_st = sts[-1]   # 그 해를 마무리한(=하반기) 재직 기록이 "그 해 대표" 기록
        team_hist = _hist_for(main_st["team_id"])
        src = next((e for e in team_hist["years"] if e["year"] == y), None)
        entry = dict(src) if src else {"year": y, "league": None, "cup": None,
                                        "cl": None, "cwc": None, "sc": None, "dsc": None, "cl_kind": None}
        entry["_main_team_name"] = main_st["team_name"]
        entry["_main_team_id"] = main_st.get("team_id")   # [2026-11-03] 소속팀 칸 아래 국가 표시용
        # [2026-09 신설] 상/하반기 이적이 있었던 해만 등록 여부를 대조한다
        # (이적 없는 해는 main_st가 곧 등록팀이므로 항상 일치 — 굳이
        # 매 연도 추가 쿼리를 돌릴 필요가 없다).
        # [2026-10 버그수정, 신민용 리포트 9번] "재직 기록이 2개 이상인 해"
        # 만으로는 부족했다 — 무소속이다가 시즌 중(예: 겨울 휴식기)에 처음
        # 입단하거나, 시즌 중 방출돼 그 해를 무소속으로 끝내면 그 해 재직
        # 기록은 1개뿐인데도 한 해를 다 걸치지 않는다. 그러면 그 팀의 그 해
        # 기록 전체(내가 오기 전에 끝난 챔스 우승 포함)가 그대로 붙었다
        # (헤드리스 재현: 무소속으로 있다가 25주차에 챔스 우승팀 모나코에
        # 입단 → 선수 검색에 "챔스 우승 1회"). 재직 기록이 그 해 중간에
        # 시작되거나 중간에 끝난 해도 등록 여부를 대조한다.
        _ms0 = main_st
        _partial_year = (
            len(sts) > 1
            or (_ms0["start_year"] == y and (_ms0.get("start_week") or 1) > 1)
            or (_ms0["end_year"] == y and 0 < (_ms0.get("end_week") or 0) < 52))
        _reg = _my_registered_club_comp_teams(y) if _partial_year else None
        if _reg is not None:
            # [2026-10] 3·4부 국내컵(cl_kind "lower_cup")은 "cl" 칸을 빌려
            # 쓸 뿐 챔스가 아니다 — 챔스 등록팀과 비교하면 챔스에 안 나간
            # 해마다 하반기 3·4부 컵 기록이 지워졌다. 자기 등록팀과 비교한다.
            if entry.get("cl") and entry.get("cl_kind") == "lower_cup":
                if main_st["team_id"] not in _reg["lower"]:
                    _clear_club_field(entry, "cl")
            elif entry.get("cl") and _reg["cl"] != main_st["team_id"]:
                _clear_club_field(entry, "cl")
            if entry.get("cup") and main_st["team_id"] not in _reg["cup"]:
                _clear_club_field(entry, "cup")
            if entry.get("carabao") and main_st["team_id"] not in _reg.get("carabao", ()):
                _clear_club_field(entry, "carabao")
            if entry.get("sc") and _reg["sc"] != main_st["team_id"]:
                _clear_club_field(entry, "sc")
            if entry.get("dsc") and _reg["dsc"] != main_st["team_id"]:
                _clear_club_field(entry, "dsc")
            if entry.get("cwc") and _reg["cwc"] != main_st["team_id"]:
                _clear_club_field(entry, "cwc")
        # [2026-08 신설, 신민용 요청: "소속팀일 때 포지션이 뭐였는지도"]
        # my_player는 career_entries에 재직 스틴트마다 포지션이 그대로
        # 있으니(추정 불필요), 그 해를 마무리한(하반기) 스틴트의 값을 쓴다.
        entry["_main_position"] = main_st.get("position") or None
        # [2026-09 신설, 신민용 리포트: "AI는 연봉/계약 정보 뜨는데 나는
        # 이적해도 연봉·계약이 하나도 안 뜬다"] 이전 세션에서 "AI 표시가
        # 목적, 나는 안 넣어도 됨"으로 정리됐던 부분인데, 실제로 화면에서
        # 보니 AI와 나란히 비교하면 내 쪽만 비어 보여 다시 넣기로 함.
        # AI(get_ai_player_career_history)는 ai_transfer_log를 뒤져
        # "그 연도 이전 가장 최근 로그"를 추정해야 하지만, 나는
        # career_entries 스틴트 행 자체에 salary/contract_years/
        # transfer_type/transfer_fee가 이미 정확히 남아있어(그 스틴트가
        # 시작된 시점의 실제 계약 조건) 추정 없이 그대로 쓰면 된다.
        # [2026-09 수정, 신민용 리포트: "임대인데 오퍼로 뜨고 이적료도
        # 완전이적료로 뜬다"] salary_is_loan은 transfer_type=="임대"일
        # 때만 True — _simple_transfer_label 자체는 "임대"가 매핑
        # 테이블에 없어 그대로 "임대"를 반환하지만(원래도 라벨은 맞았음),
        # 이 플래그가 있어야 화면이 "이적료" 대신 "임대료"로 바꿔 보여준다
        # (금액 자체는 game_engine._save_career_entry가 이미 완전
        # 이적료의 10~20%로 계산해 transfer_fee에 넣어둠).
        # [2026-10 버그수정, 신민용 리포트: "군대 갔을 때 입대 0원 (계약: 2년)이 안 뜬다"] 입대·진급·강등은
        # 연봉 0원이라 예전엔 이 줄 자체가 건너뛰어졌다 — AI처럼 0원이어도 채운다.
        if main_st.get("salary") or main_st.get("transfer_type") in ("입대", "진급", "강등"):
            entry["salary"] = main_st.get("salary") or 0
            entry["salary_transfer_type"] = main_st.get("transfer_type")
            entry["salary_is_loan"] = (main_st.get("transfer_type") == "임대")
            entry["salary_fee"] = main_st.get("transfer_fee") or 0
            _main_cyrs = main_st.get("contract_years")
            if _main_cyrs:
                entry["salary_contract_years"] = _main_cyrs
            else:
                entry["salary_debut_year"] = main_st.get("start_year")
        _apply_my_contract_display(entry, main_st, y)   # [2026-10] 첫해만·임대 기간·복귀(위 헬퍼 주석)
        # [2026-08 신설, 신민용 요청: "연도별 기록 밑에 평균 평점/골/도움
        # 요약을"] my_player_season_stats(그 해를 마무리한 팀 기준 실측
        # 요약)에서 그대로 붙인다 — 이 아카이브 신설 이전 시즌은 값이
        # 없으므로(dict에 그 연도 키 자체가 없음) 자연히 "-"로 표시된다.
        _my_stat = _my_stat_by_year.get(y)
        if _my_stat:
            entry["_stat_matches"] = _my_stat["matches"]
            entry["_stat_goals"] = _my_stat["goals"]
            entry["_stat_assists"] = _my_stat["assists"]
            entry["_stat_rating"] = _my_stat["rating"]
            # [2026-09 신설] AI 쪽(get_ai_player_career_history)과 같은
            # _comp_stats 구조를 맞춰준다 — 나는 요청 범위 밖(신민용 확정:
            # "AI 선수 표시가 목적, 나는 굳이 안 넣어도 됨")이라 리그
            # 하나만 채운다. 화면(world_browser_window.py)이 AI/본인을
            # 구분하지 않고 _comp_stats에 있는 대회만 그대로 그리므로,
            # 이렇게만 채워도 리그 박스 하나로 자연스럽게 표시된다.
            # [2026-10 버그수정, 신민용 리포트: "내 선수(GK) 리그 기록이 선방0 실점0 선방률-"]
            # 선방·실점·클린시트도 같이 넘긴다(값이 없는 예전 시즌은 키를 안 넣어 예전과 같다).
            _lg = {"matches": _my_stat["matches"], "goals": _my_stat["goals"],
                   "assists": _my_stat["assists"], "rating": _my_stat["rating"]}
            for _k in ("saves", "goals_conceded", "clean_sheets"):
                if _my_stat.get(_k) is not None:
                    _lg[_k] = _my_stat[_k]
            entry["_comp_stats"] = {"league": _lg}
        # [2026-10 신설, 신민용 리포트: "선수 검색에서 플레이어를 보면 리그만 기록이 뜨고 나머지가
        # 안 뜬다"] 그 해 리그 외 대회 — 그 경기 당시 내 팀이 이 줄(그 해를 마무리한 팀)인 경기만.
        # 팀이 안 남은 옛 행(0)도 이 줄 몫. 상반기 팀 경기는 아래 상반기 줄로 간다.
        _yc = _my_comp_by_year.get(y) or {}
        _main_comp = {}
        _merge_my_comp_stats(_main_comp, _yc.get(main_st["team_id"]))
        if main_st["team_id"]:
            _merge_my_comp_stats(_main_comp, _yc.get(0))
        if _main_comp:
            entry.setdefault("_comp_stats", {}).update(_main_comp)
        out.append(entry)
        _count_trophies(entry, awards)

        for prev_st in reversed(sts[:-1]):
            w = prev_st.get("wins") or 0
            d = prev_st.get("draws") or 0
            l = prev_st.get("losses") or 0
            # [버그수정 2026-08, 신민용 리포트: "2002년 시즌 시작 전 팀(아솔
            # 클라로 누마즈)이 2002년 상반기로 또 뜬다"] 위쪽의 "여러 해를
            # 걸친 스틴트" 유령 방지 로직(_end_y -= 1)은 start_year==end_year
            # (같은 해 안에서 시작·종료된) 스틴트는 애초에 대상으로 보지 않아,
            # game_engine._ensure_career_entry가 예약 이적 실행 대기 중(다음
            # 시즌 시작 전 며칠)에 실수로 만들어버린 "0경기짜리 같은 해 스틴트"
            # 까지는 못 걸렀다(해당 근본 원인은 game_engine.py에서 직접
            # 수정했지만, 이미 그 버그로 오염된 기존 세이브의 career_entries
            # 에는 여전히 이런 0경기 유령 행이 남아있을 수 있다). 실제로 반년
            # 가까이 뛴 재직이라면 무승부만 쌓였더라도 최소 한 경기는 있는 게
            # 정상이므로, 0승0무0패인 반기 요약은 화면에 내보내지 않는다
            # (진짜 있었던 재직 자체는 위 main_st/다른 스틴트에 이미 반영돼
            # 있어 이 필터로 실제 커리어 정보가 사라지지 않는다).
            if not (w + d + l):
                continue
            lg_name = prev_st.get("league_name") or ""
            tier = prev_st.get("tier")
            record = f"{w}승 {d}무 {l}패"
            lg_text = f"{lg_name}({tier}부) 상반기 {record}" if (lg_name and tier) else f"상반기 {record}"
            _half_entry = {"year": y, "league": lg_text, "cup": None, "cl": None,
                        "cwc": None, "sc": None, "cl_kind": None,
                        "_is_half": True, "_half_team_name": prev_st["team_name"],
                        "_half_team_id": prev_st.get("team_id"),   # [2026-11-03] 소속팀 칸 아래 국가 표시용
                        "_half_position": prev_st.get("position") or None}
            # [2026-09 신설, 신민용 리포트: "레알 마드리드로 올 때 연봉·
            # 이적인지도 안 뜨고 전북 현대일 때 연봉·계약도 안 뜬다"]
            # 위 main 쪽과 완전히 같은 이유 — 상반기 스틴트(prev_st) 자신의
            # salary/contract_years/transfer_type/transfer_fee를 그대로 쓴다.
            if prev_st.get("salary") or prev_st.get("transfer_type") in ("입대", "진급", "강등"):   # main과 같은 이유
                _half_entry["salary"] = prev_st.get("salary") or 0
                _half_entry["salary_transfer_type"] = prev_st.get("transfer_type")
                _half_entry["salary_is_loan"] = (prev_st.get("transfer_type") == "임대")
                _half_entry["salary_fee"] = prev_st.get("transfer_fee") or 0
                _half_cyrs = prev_st.get("contract_years")
                if _half_cyrs:
                    _half_entry["salary_contract_years"] = _half_cyrs
                else:
                    _half_entry["salary_debut_year"] = prev_st.get("start_year")
            _apply_my_contract_display(_half_entry, prev_st, y)   # [2026-10] main 줄과 같은 규칙
            # [2026-09 신설, 신민용 리포트: "챔피언스는 상반기에 다 끝나는데
            # 하반기 팀·유럽 대회로 잘못 기록된다"] 국내컵/클럽대항전/
            # 슈퍼컵/클럽월드컵은 예전엔 이 상반기 줄에 절대 안 붙었지만
            # (get_team_history가 "그 팀 자체 역사"만 볼 뿐 반기 개념이
            # 없어서 붙일 방법이 없었음), 실제로는 상반기 안에 다 끝나는
            # 대회(챔스 등)나 상반기에 탈락한 대회는 이 팀(상반기 팀) 몫이다.
            # 위에서 구해둔 _reg(그 해 실제 등록팀)가 이 스틴트의 team_id와
            # 일치하는 대회만, 그 팀 자체 역사(_club_fields_from)에서 정확한
            # 결과(대륙 이름 포함)를 가져와 채운다 — 하반기 쪽(entry)에서는
            # 이미 같은 기준으로 걸러냈으므로 두 줄에 같은 대회가 겹쳐 뜨는
            # 일은 없다.
            _pf = _club_fields_from(prev_st["team_id"], y)
            if _reg["cl"] == prev_st["team_id"]:
                for k in _CLUB_FIELD_GROUPS["cl"]:
                    if _pf.get(k) is not None:
                        _half_entry[k] = _pf[k]
            if prev_st["team_id"] in _reg["cup"]:
                for k in _CLUB_FIELD_GROUPS["cup"]:
                    if _pf.get(k) is not None:
                        _half_entry[k] = _pf[k]
            if _reg["sc"] == prev_st["team_id"]:
                for k in _CLUB_FIELD_GROUPS["sc"]:
                    if _pf.get(k) is not None:
                        _half_entry[k] = _pf[k]
            # [2026-10 버그수정] 국내 슈퍼컵(4주차)은 상반기에 끝나는데 이
            # 상반기 줄에 붙이는 목록에서 빠져 있었다 — 하반기 줄에선 등록팀이
            # 달라 지워지므로, A팀으로 국내 슈퍼컵을 들고 겨울에 떠나면 그
            # 우승이 선수 검색 어디에도 안 남았다.
            if _reg["dsc"] == prev_st["team_id"]:
                for k in _CLUB_FIELD_GROUPS["dsc"]:
                    if _pf.get(k) is not None:
                        _half_entry[k] = _pf[k]
            if _reg["cwc"] == prev_st["team_id"]:
                for k in _CLUB_FIELD_GROUPS["cwc"]:
                    if _pf.get(k) is not None:
                        _half_entry[k] = _pf[k]
            # [2026-08 신설, 신민용 요청: "이땐 경기 기록이... 나눠지겠지"]
            # 나는 이 상반기 재직 기간 동안 실제로 시뮬레이션된 경기 기록이
            # career_entries 자신의 matches/goals/assists/avg_rating에 이미
            # 정확히 남아있다(AI처럼 비례 배분으로 추정할 필요가 없음) —
            # 0경기 유령 스틴트는 위에서 이미 걸렀으므로(if not (w+d+l))
            # matches도 항상 0보다 크다.
            if prev_st.get("matches"):
                _half_entry["_stat_matches"] = prev_st.get("matches")
                _half_entry["_stat_goals"] = prev_st.get("goals") or 0
                _half_entry["_stat_assists"] = prev_st.get("assists") or 0
                _half_entry["_stat_rating"] = prev_st.get("avg_rating") or 0.0
                # [2026-10] 상반기 줄도 펼치면 리그 기록이 보이게(예전엔 _comp_stats가 없어 빈 칸).
                _half_lg = {"matches": prev_st.get("matches"), "goals": prev_st.get("goals") or 0,
                            "assists": prev_st.get("assists") or 0,
                            "rating": prev_st.get("avg_rating") or 0.0}
                if prev_st.get("saves") is not None:
                    _half_lg["saves"] = prev_st.get("saves") or 0
                    _half_lg["goals_conceded"] = prev_st.get("goals_against") or 0
                _half_entry["_comp_stats"] = {"league": _half_lg}
            # [2026-10] 상반기 팀으로 뛴 리그 외 대회(챔스·국내 슈퍼컵 등).
            _half_comp = {}
            _merge_my_comp_stats(_half_comp, (_my_comp_by_year.get(y) or {}).get(prev_st["team_id"]))
            if _half_comp and prev_st["team_id"] != main_st["team_id"]:
                _half_entry.setdefault("_comp_stats", {}).update(_half_comp)
            out.append(_half_entry)
            _count_trophies(_half_entry, awards)
    # [2026-12-04 ③] 유스 연도 줄 — 그 해에 프로 재직 기록이 없을 때만. 기록(출전·골·도움)·연봉 칸은 비운다.
    # 같은 유스팀 안의 진급은 "모구단 U-15 → U-18" 한 이름, 다른 유스팀이면 그 해부터 다른 이름.
    if _yrows:
        try:
            import game_engine as _ge
            _pos = (_ge.get_player() or {}).get("position") or None
        except Exception:
            _pos = None
        _pro_years = set(by_year.keys())
        _yo = []
        for _yr in _yrows:
            for _yy in _MYV.youth_years(_yr, cur_year or _yr["start_year"]):
                if _yy in _pro_years:
                    continue
                _yo.append({"year": _yy, "league": ("유스 (리그 없음)" + (f" · {_yr['kind']}" if _yr.get('kind') else "")), "cup": None, "cl": None,
                            "cwc": None, "sc": None, "dsc": None, "cl_kind": None,
                            "_main_team_name": _yr["team_label"], "_main_team_id": _yr["parent_id"],
                            "_main_position": _pos, "_is_youth": True})
        if _yo:
            out = sorted(out + _yo, key=lambda _e: -(_e.get("year") or 0))   # 안정 정렬 — 같은 해 프로 줄 순서 유지
    return {"awards": awards, "years": out}


def list_continents():
    """존재하는 대륙 목록 (countries.continent 기준, 오세아니아 등 포함)."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT DISTINCT continent FROM countries ORDER BY continent").fetchall()
    conn.close()
    return [r["continent"] for r in rows]


def list_max_tier():
    """[2026-08 신설, 신민용 확정: "10부까지 늘릴 수 있게 설계"] 현재 데이터에
    실제로 존재하는 최고 부수(가장 깊은 tier)를 반환한다. 부수 필터 드롭다운
    (apply_window/world_browser_window의 '부수' 콤보)이 예전엔 range(1,7)로
    1~6부를 하드코딩하고 있었는데, 이러면 나라별 리그 깊이를 나중에
    7~10부로 늘려도 UI에서 그 이상은 아예 선택할 수 없었다 — 이제 실제
    leagues 테이블의 MAX(tier)를 그대로 써서, 데이터가 몇 부까지 있든
    드롭다운이 자동으로 맞춰진다(코드 수정 없이). 데이터가 아예 없으면
    안전하게 6을 기본값으로 폴백."""
    conn = get_conn()
    row = conn.execute("SELECT MAX(tier) AS mt FROM leagues").fetchone()
    conn.close()
    return row["mt"] if row and row["mt"] else 6


def list_countries(continent=None, grade=None, grade_type="league"):
    """대륙/등급으로 필터링한 국가 목록 (등급순 정렬).

    [버그수정 2026-07] grade는 '클럽 리그 등급'(constants.get_league_grade)
    이어야 하는데, 지금까지는 countries.grade(국가대표 등급, FIFA랭킹 기반)를
    그대로 표시/필터링했다. 그래서 국대는 강해도 클럽리그는 약한 나라
    (모로코·나이지리아·이란 등)가 세계기록실에서 실제보다 훨씬 높은 등급으로
    보였다. search_teams()가 이미 올바르게 처리하던 방식과 동일하게 맞춘다 —
    전체 국가를 조회한 뒤 파이썬에서 실제 클럽 등급을 계산해 필터/정렬한다.

    [2026-08 신설, 신민용 요청: "국가 검색 탭 등급 필터는 국가대표 등급으로
    해달라, 리그 등급이랑 별개니까"] grade_type="league"(기본, 리그/팀/컵
    검색 탭이 쓰는 기존 동작 그대로 유지)면 위 2026-07 수정대로 클럽 리그
    등급을 계산해서 쓰고, grade_type="national"이면 그 계산을 건너뛰고
    countries.grade(국가대표 등급, FIFA랭킹 기반) 원본을 그대로 쓴다 —
    "국가 검색" 탭은 국제대회 우승 기록을 보여주는 화면이라 클럽 리그보다
    국가대표 실력이 더 맞는 기준이다(예: 잉글랜드는 클럽 리그도 S급이라
    이전에도 눈에 띄는 차이가 안 보였지만, 국대 전력만 강하고 클럽 리그는
    상대적으로 약한 나라들이 이 필터에서 제자리를 찾게 된다)."""
    from constants import get_league_grade
    conn = get_conn()
    q = "SELECT id, name, flag, grade, continent FROM countries WHERE 1=1"
    params = []
    if continent:
        q += " AND continent=?"; params.append(continent)
    rows = [dict(r) for r in conn.execute(q, params).fetchall()]
    conn.close()
    if grade_type == "league":
        for r in rows:
            r["grade"] = get_league_grade(r["name"], r["grade"])
    # grade_type == "national"이면 SELECT로 이미 가져온 countries.grade
    # 원본을 그대로 둔다(변환 없음).
    if grade:
        rows = [r for r in rows if r["grade"] == grade]
    _order = {g: i for i, g in enumerate(_GRADE_ORDER)}
    rows.sort(key=lambda r: (_order.get(r["grade"], 99), r["name"]))
    return rows


def list_leagues_for_country(country_id):
    """[2026-08 신설, 신민용 요청: "국가(소속리그) 옆에 리그→팀 2단계
    필터를 추가"] 그 나라의 부수(tier)별 리그 목록 — 많아야 6~7개라
    직접 입력 없이 그대로 드롭다운에 채운다. leagues는 나라당 부수마다
    고정된 행이라(팀이 승강해도 leagues 자체는 안 바뀜, teams.league_id
    만 바뀜) 연도 구분이 필요 없다."""
    conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        "SELECT id, name, tier FROM leagues WHERE country_id=? ORDER BY tier",
        (country_id,)).fetchall()]
    conn.close()
    return rows


def list_teams_in_league(league_id):
    """[2026-08 신설] 그 리그(=특정 나라의 특정 부수) 소속 팀 목록.
    [연도 정확성] 이 화면(선수 검색)엔 "몇 년도"를 따로 고르는 기능이
    없다 — 늘 "지금"(이 세이브가 진행 중인 현재 시점)만 본다. teams.
    league_id는 승강 처리 때마다 즉시 갱신되는 컬럼(promotion_playoff_
    engine 등 참고)이라, 그 컬럼을 그대로 조회하는 것 자체가 이미
    "지금(=현재 게임 연도) 이 리그에 있는 팀"이라는 뜻과 정확히 같다 —
    별도 연도 필터나 과거 시즌 스냅샷 테이블이 필요 없다."""
    conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        "SELECT id, name FROM teams WHERE league_id=? ORDER BY name",
        (league_id,)).fetchall()]
    conn.close()
    return rows


def find_team_by_name(name_query):
    """[2026-08 신설, 신민용 요청: "선수 검색 '팀' 옆에 직접입력 칸을
    만들어서, 거기 팀명을 입력하면 앞의 국가(소속리그)/리그가 그 팀이
    지금 있는 곳에 맞춰 자동으로 채워지게"] 팀명 하나로 그 팀이 지금
    (=이 세이브가 진행 중인 현재 시점, list_teams_in_league와 동일 기준
    — teams.league_id는 승강 처리 때 즉시 갱신되므로 별도 연도 처리
    불필요) 속한 국가/리그/팀 id를 한 번에 찾아 돌려준다.

    직접입력 칸이라 타이핑마다(디바운스가 있어도) 호출될 수 있어,
    search_teams()처럼 최대 500행을 끌어와 파이썬에서 다루는 대신 —
    "정확히 일치 > 접두 일치 > 그 외" 순으로 SQL에서 바로 정렬해 1행만
    가져오는 전용 경량 쿼리를 쓴다(팀 수가 많아도 부담이 거의 없다).
    일치하는 팀이 없으면 None."""
    if not name_query:
        return None
    conn = get_conn()
    like = f"%{name_query}%"
    row = conn.execute(
        "SELECT t.id as team_id, t.name as team_name, "
        "l.id as league_id, l.name as league_name, l.tier, "
        "cn.id as country_id, cn.name as country_name "
        "FROM teams t JOIN leagues l ON t.league_id=l.id "
        "JOIN countries cn ON l.country_id=cn.id "
        "WHERE t.name LIKE ? "
        "ORDER BY (t.name = ?) DESC, (t.name LIKE ?) DESC, t.name "
        "LIMIT 1",
        (like, name_query, f"{name_query}%")).fetchone()
    if not row or (row["team_name"] != name_query and _YOUTH_SUFFIX_RE.search(name_query)):
        # [2026-12-11 신민용 리포트: "유스팀 이름을 넣으면 안 뜬다"] 리그 밖 가상 유스(U-15·U-18·U-21 — 저장 이름은
        # "모구단 유스", 리그 없음)는 위 조회(리그 조인)에 안 걸렸다. "모구단 U-18"·"모구단 유스"처럼 치면 그 가상
        # 유스 팀으로 찾는다 — 국가·리그 칸은 모구단 기준.
        vy = _find_virtual_youth_by_name(conn, name_query)
        if vy:
            row = vy
    conn.close()
    return dict(row) if row else None


import re as _re_yv
_YOUTH_SUFFIX_RE = _re_yv.compile(r"\s*(?:U-?\s?(?:15|18|21|23)|유스)\s*$", _re_yv.IGNORECASE)


def _find_virtual_youth_by_name(conn, name_query):
    """"모구단 U-18" / "모구단 유스" → 그 모구단의 가상 유스 팀(find_team_by_name과 같은 키). 없으면 None."""
    base = _YOUTH_SUFFIX_RE.sub("", name_query or "").strip()
    if not base:
        return None
    try:
        r = conn.execute(
            "SELECT v.id as team_id, (pt.name || ' 유스') as team_name, "
            "l.id as league_id, l.name as league_name, l.tier, "
            "cn.id as country_id, cn.name as country_name "
            "FROM teams v JOIN teams pt ON pt.id = v.parent_team_id "
            "JOIN leagues l ON l.id = pt.league_id JOIN countries cn ON cn.id = l.country_id "
            "WHERE v.classification_status = 'VIRTUAL_YOUTH' AND pt.name LIKE ? "
            "ORDER BY (pt.name = ?) DESC, (pt.name LIKE ?) DESC, pt.name LIMIT 1",
            (f"%{base}%", base, f"{base}%")).fetchone()
    except Exception:
        return None
    return dict(r) if r else None


# 국가 등급 고정 순서(강함→약함). DB에 실제 존재하는 값만 걸러서 쓴다.
_GRADE_ORDER = ["SS", "S", "A", "B", "C", "D", "E", "F"]


def list_grades(grade_type="league"):
    """실제 존재하는 등급 목록을 정해진 순서(SS>S>A>...)로 반환.
    [버그수정 2026-07] countries.grade(국대 등급) 원본이 아니라
    get_league_grade()로 계산한 클럽 리그 등급 기준으로 바꿈 — 화면에
    실제로 표시/필터링되는 값과 일치시키기 위함.
    [2026-08 신설] grade_type="national"이면 반대로 countries.grade 원본
    (국가대표 등급) 기준 — list_countries()의 grade_type과 항상 짝 맞춰
    쓴다(필터 드롭다운 목록과 실제 필터링 기준이 다르면 안 되므로)."""
    from constants import get_league_grade
    conn = get_conn()
    rows = conn.execute("SELECT name, grade FROM countries").fetchall()
    conn.close()
    if grade_type == "national":
        existing = {r["grade"] for r in rows if r["grade"]}
    else:
        existing = {get_league_grade(r["name"], r["grade"]) for r in rows}
    return [g for g in _GRADE_ORDER if g in existing]


def search_leagues(continent=None, country_id=None, name_query=None, grade=None, tier=None):
    """조건에 맞는 리그 목록. 이제 모든 리그가 시즌 시작 시 일정을 미리 받고
    매주 실시간으로 결과가 채워지므로, 예전의 '이번 시즌 시뮬 여부(simulated)'
    배지는 더 이상 의미가 없어 반환하지 않는다.

    name_query는 리그명·국가명뿐 아니라 팀명도 매치한다 — 예를 들어 "리버풀"을
    검색하면 리버풀이 뛰고 있는 리그(잉글랜드 프리미어리그)가 검색 결과에
    뜬다. 이때 결과 dict의 "matched_team"에 실제로 일치한 팀명을 담아, 화면에서
    "왜 이 리그가 나왔는지"(팀명 때문인지) 알 수 있게 한다.

    [2026-08 신설, 신민용 요청] tier — 1부~N부로 좁히는 필터. None이면 전체.

    [2026-08 신설, 신민용 요청: "리그 목록에 참가 팀 수도 보여줘"] 반환
    dict마다 "team_count"(그 리그에 소속된 팀 수)를 같이 담아준다.

    [버그수정 2026-07] grade 표시/필터를 countries.grade(국가대표 등급)
    그대로 쓰고 있었는데, 이건 search_teams()의 주석에도 명시돼 있듯 '클럽
    리그 등급'과 다르다(국대는 강해도 클럽리그는 약한 나라가 있음 — 모로코·
    나이지리아·이란 등). search_teams()와 동일하게 get_league_grade()로
    계산한 값을 쓰도록 통일한다.

    [최적화] 팀명 매칭을 리그마다 서브쿼리 2번(매치 팀명 조회 + 존재 여부
    확인)씩 따로 날리던 첫 버전은, 검색창에 한 글자 칠 때마다(textChanged로
    매번 재호출됨) 팀 테이블 전체를 리그 수만큼 반복 스캔해 체감 렉으로
    이어졌다. teams를 LEFT JOIN해서 한 번만 훑고 GROUP BY로 리그당 1행으로
    모으는 방식으로 바꿔 쿼리 1회로 끝낸다.
    """
    from constants import get_league_grade
    conn = get_conn()
    c = conn.cursor()

    # grade 필터는 클럽 리그 등급 기준이라 SQL의 cn.grade로 바로 못 거르고,
    # search_teams()와 동일하게 전체 국가를 먼저 계산해 country_id로 변환한다.
    grade_country_ids = None
    if grade:
        all_c = conn.execute("SELECT id, name, grade FROM countries").fetchall()
        grade_country_ids = [r["id"] for r in all_c if get_league_grade(r["name"], r["grade"]) == grade]
        if not grade_country_ids:
            conn.close()
            return []

    if name_query:
        like = f"%{name_query}%"
        q = ("SELECT l.id, l.name, l.tier, cn.id as country_id, cn.name as country, "
             "cn.flag as flag, cn.grade as cgrade, cn.continent as continent, "
             "MAX(CASE WHEN t.name LIKE ? THEN t.name END) as matched_team, "
             "COUNT(DISTINCT t.id) as team_count "
             "FROM leagues l JOIN countries cn ON l.country_id = cn.id "
             "LEFT JOIN teams t ON t.league_id = l.id WHERE 1=1")
        params = [like]
        if continent:
            q += " AND cn.continent=?"; params.append(continent)
        if country_id:
            q += " AND cn.id=?"; params.append(country_id)
        if tier:
            q += " AND l.tier=?"; params.append(tier)
        if grade_country_ids is not None:
            q += " AND cn.id IN (%s)" % ",".join("?" * len(grade_country_ids))
            params += grade_country_ids
        q += " AND (l.name LIKE ? OR cn.name LIKE ? OR t.name LIKE ?)"
        params += [like, like, like]
        # cn.grade(국대등급) 기준 정렬은 더 이상 의미가 없어 제거 — 클럽 등급
        # 기준 정렬은 아래에서 파이썬으로 다시 한다.
        q += " GROUP BY l.id ORDER BY cn.name, l.tier"
    else:
        # [2026-08 신설, 신민용 요청: "리그 목록에 참가 팀 수도 보여줘"]
        # 팀 수를 리그마다 따로 조회하면 리그 개수만큼 쿼리가 늘어나므로
        # (N+1), name_query 분기와 동일하게 teams를 LEFT JOIN해서 한 번에
        # GROUP BY로 리그당 1행씩 모은다 — 검색어가 없을 때도 매번 이
        # 함수가 다시 불리므로(필터 바뀔 때마다) 여기도 똑같이 최적화해야
        # 체감 렉이 안 생긴다.
        q = ("SELECT l.id, l.name, l.tier, cn.id as country_id, cn.name as country, "
             "cn.flag as flag, cn.grade as cgrade, cn.continent as continent, "
             "COUNT(DISTINCT t.id) as team_count "
             "FROM leagues l JOIN countries cn ON l.country_id = cn.id "
             "LEFT JOIN teams t ON t.league_id = l.id WHERE 1=1")
        params = []
        if continent:
            q += " AND cn.continent=?"; params.append(continent)
        if country_id:
            q += " AND cn.id=?"; params.append(country_id)
        if tier:
            q += " AND l.tier=?"; params.append(tier)
        if grade_country_ids is not None:
            q += " AND cn.id IN (%s)" % ",".join("?" * len(grade_country_ids))
            params += grade_country_ids
        q += " GROUP BY l.id ORDER BY cn.name, l.tier"

    rows = [dict(r) for r in c.execute(q, params).fetchall()]
    conn.close()
    for r in rows:
        r["grade"] = get_league_grade(r["country"], r["cgrade"])
    _order = {g: i for i, g in enumerate(_GRADE_ORDER)}
    rows.sort(key=lambda r: (_order.get(r["grade"], 99), r["country"], r["tier"]))
    return rows


def list_league_tiers():
    """실제 DB에 존재하는 리그 티어(부수) 목록을 오름차순으로 반환 —
    [2026-08 신설, 신민용 요청] 리그 검색 탭에 "1부~N부" 필터를 만들기
    위함. 나라마다 리그 깊이가 달라(4부까지인 나라, 7부까지인 나라 등)
    고정된 상수 대신 실제 존재하는 값만 조회해서 필터 목록을 만든다."""
    conn = get_conn()
    rows = conn.execute("SELECT DISTINCT tier FROM leagues ORDER BY tier").fetchall()
    conn.close()
    return [r["tier"] for r in rows if r["tier"]]


# ─────────────────────────────────────────
# 2. 리그 순위표
# ─────────────────────────────────────────
def get_league_standings_for_browser(league_id, season=None, year=None):
    """이 리그의 이번 시즌 순위표를 반환한다. 모든 리그가 시즌 시작 시 이미
    일정을 받아 매주 실시간으로 채워지므로 평소엔 그냥 바로 조회하면 된다.
    아주 드물게(예: 구버전 세이브 마이그레이션 등) 일정이 비어 있는 리그가
    있으면 안전망으로 그 자리에서 한 번만 생성+시뮬한다.
    """
    from game_engine import (get_state, generate_season_schedule,
                             _sim_league_full, get_league_standings)
    st = get_state()
    if season is None:
        season = st["current_season"] if st else 1
    if year is None:
        year = st["current_year"] if st else 2000

    conn = get_conn()
    # [2026-07 수정] archive_old_seasons()로 과거 시즌이 match_results_archive로
    # 옮겨지므로, 여기서 match_results만 세면 이미 완료·보관된 과거 시즌을
    # "일정이 없다(cnt==0)"고 오판해 그 시즌을 엉뚱하게 재생성/재시뮬레이션
    # 하게 된다 — 두 테이블을 합쳐서 세야 한다.
    cnt = conn.execute(
        """SELECT (SELECT COUNT(*) FROM match_results WHERE league_id=? AND season=?)
                 + (SELECT COUNT(*) FROM match_results_archive WHERE league_id=? AND season=?)
           AS n""",
        (league_id, season, league_id, season)).fetchone()["n"]
    # [2026-08 버그수정, 신민용 리포트: "역대 우승팀이 2000년부터 다 안
    # 나온다"] match_results_archive 압축으로 내 커리어와 무관한 팀들의
    # 원본 경기가 지워진 뒤로는, cnt==0이 "정말 일정이 없다"가 아니라
    # "이미 끝나서 league_season_standings로만 요약돼 있다"는 뜻일 수도
    # 있다 — 그 경우까지 재생성 대상으로 오판하지 않도록 먼저 확인한다.
    if cnt == 0:
        summarized = conn.execute(
            "SELECT 1 FROM league_season_standings WHERE league_id=? AND season=? LIMIT 1",
            (league_id, season)).fetchone()
        cnt = 1 if summarized else 0
    conn.close()

    if cnt == 0:
        generate_season_schedule(league_id, season, year)
        _sim_league_full(league_id, season)

    return get_league_standings(league_id, season=season)


def league_has_lower_tier(league_id):
    """이 리그보다 한 단계 아래 티어가 그 나라에 존재하는지.
    최하위 티어 리그는 애초에 내려갈 곳이 없어 강등 자체가 없다.
    역대 우승팀 표에서 강등팀 목록을 표시할지 판단하는 용도.
    """
    conn = get_conn()
    row = conn.execute("SELECT country_id, tier FROM leagues WHERE id=?",
                        (league_id,)).fetchone()
    if not row:
        conn.close()
        return False
    lower = conn.execute(
        "SELECT 1 FROM leagues WHERE country_id=? AND tier=?",
        (row["country_id"], row["tier"] + 1)).fetchone()
    from competition.league_regions import is_closed      # [2026-12-22] 승강이 없는 경계면 "아래 부 없음"과 같다
    out = bool(lower) and not is_closed(row["country_id"], row["tier"], conn)
    conn.close()
    return out


def league_has_upper_tier(league_id):
    """[2026-08 신설] 이 리그보다 한 단계 위 티어가 그 나라에 존재하는지.
    1부 리그는 애초에 올라갈 곳이 없어 승격 자체가 없다 — league_has_lower_tier
    와 대칭 관계. '최다 순위' 팝업에서 최다 승격팀 열을 보여줄지 판단하는
    용도(1부면 숨김)."""
    conn = get_conn()
    row = conn.execute("SELECT country_id, tier FROM leagues WHERE id=?",
                        (league_id,)).fetchone()
    if not row:
        conn.close()
        return False
    if row["tier"] <= 1:
        conn.close()
        return False
    upper = conn.execute(
        "SELECT 1 FROM leagues WHERE country_id=? AND tier=?",
        (row["country_id"], row["tier"] - 1)).fetchone()
    from competition.league_regions import is_closed
    out = bool(upper) and not is_closed(row["country_id"], row["tier"] - 1, conn)
    conn.close()
    return out


def get_league_champions(league_id, limit=999):
    """이 리그의 시즌별 1~4위 + 실제 승격팀 전체/강등팀 전체 목록.
    실제로 경기가 진행된 시즌만 대상이며(한 번도 경기가 없었던 시즌은 제외),
    새 테이블 없이 match_results를 시즌 단위로 그때그때 집계해서 계산한다
    (승강전 처리와 동일한 방식).최신 시즌부터 최대 limit개.

    [2026-08 수정, 신민용 리포트: "역대 우승팀이 2000년부터 다 안 나온다"]
    limit 기본값을 30 → 999(사실상 전체)로 올렸다. 예전엔 시즌마다 원본
    경기 수백~수천 건을 매번 다시 훑어 집계했어서 30개로 막아뒀는데,
    이제 get_league_standings()가 league_season_standings 요약을 먼저
    보므로 시즌 하나당 비용이 훨씬 가벼워졌다 — 실측: 21시즌 전체 조회에
    0.17초, 체감 렉 없음.

    [2026-07 승강 플레이오프 도입, 재수정] 예전엔 승격/강등 명단을 순위
    위치만으로 재계산했다("하위 N명 = 강등") — 그런데 이제 그 N명 중
    일부는 PO로 결정되므로, 순위가 강등권(또는 PO권)이어도 실제로는
    PO에서 이겨 잔류/승격할 수 있다. 이제는 재계산 대신 promotion_log
    (실제로 확정된 이동만 기록되는 원장)를 그대로 읽는다 — PO가 있든
    없든 promotion_log는 항상 '진짜로 일어난 일'만 담고 있으므로 이
    함수는 PO 존재 여부와 무관하게 항상 정확하다.

    [2026-07 버그수정, 실제 테스트 중 발견] 처음엔 promotion_log.league_name
    문자열로 필터링했는데, "프리메라 디비시온"처럼 여러 나라가 리그 이름을
    그대로 공유하는 경우가 실제로 있어서(아르헨티나/안도라/칠레 등) 다른
    나라의 승강 기록이 섞여 들어오는 걸 실제 세이브로 재현했다. 지금은
    promotion_log.from_league_id/to_league_id(league_id 그대로 저장)로
    필터링해서 이름 충돌과 완전히 무관하게 조회한다.
    """
    from game_engine import get_league_standings
    conn = get_conn()

    lg_row = conn.execute("SELECT tier FROM leagues WHERE id=?", (league_id,)).fetchone()
    my_tier = lg_row["tier"] if lg_row else 0

    # [2026-07 수정] archive_old_seasons()로 과거 시즌이 match_results_archive로
    # 옮겨지므로, 여기서도 두 테이블을 합쳐서 시즌 목록을 뽑아야 예전처럼
    # 모든 완료 시즌이 다 나온다.
    # [2026-08 버그수정, 신민용 리포트: "역대 우승팀이 2000년부터 다 안
    # 나온다"] match_results_archive 압축(내 커리어와 무관한 팀들의 원본
    # 경기 삭제) 이후로는 원본만 보면 시즌 자체가 있었는지조차 알 수 없는
    # 경우가 생겼다 — league_season_standings(압축돼도 절대 안 지워지는
    # 요약)도 함께 봐야 모든 완료 시즌이 예전처럼 다 나온다.
    season_rows = conn.execute(
        """SELECT DISTINCT season, year FROM match_results
           WHERE league_id=? AND home_score>=0
           UNION
           SELECT DISTINCT season, year FROM match_results_archive
           WHERE league_id=? AND home_score>=0
           UNION
           SELECT DISTINCT season, year FROM league_season_standings
           WHERE league_id=?
           ORDER BY season DESC LIMIT ?""",
        (league_id, league_id, league_id, limit)).fetchall()

    out = []
    for sr in season_rows:
        standings = get_league_standings(league_id, season=sr["season"], conn=conn)
        if not standings:
            continue
        n = len(standings)
        rank_of = {s["name"]: i + 1 for i, s in enumerate(standings)}

        # 두 경우 모두 "이 리그(league_id)에서 원래 뛰다가 떠난 팀"이라
        # from_league_id=league_id는 공통이고, to_tier만 위/아래로 갈린다.
        promoted = []
        if my_tier > 1:
            rows_p = conn.execute(
                """SELECT team_name FROM promotion_log
                   WHERE year=? AND from_league_id=? AND to_tier=?""",
                (sr["year"], league_id, my_tier - 1)).fetchall()
            promoted = [{"rank": rank_of.get(r["team_name"], 0), "name": r["team_name"]}
                        for r in rows_p if r["team_name"] in rank_of]
            promoted.sort(key=lambda x: x["rank"])

        relegated = []
        rows_r = conn.execute(
            """SELECT team_name FROM promotion_log
               WHERE year=? AND from_league_id=? AND to_tier=?""",
            (sr["year"], league_id, my_tier + 1)).fetchall()
        relegated = [{"rank": rank_of.get(r["team_name"], 0), "name": r["team_name"]}
                     for r in rows_r if r["team_name"] in rank_of]
        relegated.sort(key=lambda x: x["rank"])

        # [2026-08 신설, 신민용 요청: "역대 우승팀 화면에서 이 리그로
        # 승격해서 온 팀도 팀명이랑 그때(출신 리그) 순위를 같이 보여줘"]
        # promoted/relegated는 "이 리그에서 나간 팀"만 다뤘는데, 이건
        # 반대로 "이 리그로 들어온 팀"이다 — to_league_id/to_tier가
        # 이 리그를 가리키는 promotion_log 행을 찾고, 각 팀의 출신 리그
        # (from_league_id)에서 그 해 몇 등이었는지를 별도로 계산한다.
        # season 번호는 리그마다 다를 수 있어(승강 등으로 리그 생성 시점이
        # 다르면 어긋날 수 있음), 출신 리그·해당 연도 조합으로 실제 season을
        # match_results/아카이브에서 직접 찾아 매칭한다 — GAME_START_YEAR
        # 기반 계산식에 의존하지 않아 더 안전하다.
        #
        # [2026-08 버그수정, 신민용 리포트: "K2 리그 기록실에 K1에서 바로
        # 강등당해 내려온 팀이 승격팀으로 표시된다"] to_league_id=이 리그,
        # to_tier=이 리그 등급 조건만으로는 "이 리그로 들어온 팀 전부"가
        # 잡히는데, 그 안엔 아래 티어에서 진짜 승격해 온 팀(from_tier가
        # 더 큰 수 = 더 하위 리그)뿐 아니라 위 티어에서 강등당해 내려온
        # 팀(from_tier가 더 작은 수 = 더 상위 리그)도 섞여 있었다 — 방향
        # 구분 없이 전부 "승격팀"에 몰아넣은 게 원인. from_tier로 두 방향을
        # 갈라서 promoted_in(아래→위, 진짜 승격)과 relegated_in(위→아래,
        # 강등되어 들어옴)을 분리한다.
        def _incoming_team_info(team_name, src_lid):
            src_rank, src_name = 0, ""
            if src_lid:
                src_season_row = conn.execute(
                    """SELECT season FROM (
                           SELECT season FROM match_results WHERE league_id=? AND year=?
                           UNION
                           SELECT season FROM match_results_archive WHERE league_id=? AND year=?
                           UNION
                           SELECT season FROM league_season_standings WHERE league_id=? AND year=?
                       ) LIMIT 1""",
                    (src_lid, sr["year"], src_lid, sr["year"], src_lid, sr["year"])).fetchone()
                if src_season_row:
                    src_standings = get_league_standings(src_lid, season=src_season_row["season"], conn=conn)
                    for idx, s in enumerate(src_standings):
                        if s["name"] == team_name:
                            src_rank = idx + 1
                            break
                src_lg_row = conn.execute("SELECT name FROM leagues WHERE id=?", (src_lid,)).fetchone()
                src_name = src_lg_row["name"] if src_lg_row else ""
            return {"name": team_name, "from_rank": src_rank, "from_league": src_name}

        rows_in = conn.execute(
            """SELECT team_name, from_league_id, from_tier FROM promotion_log
               WHERE year=? AND to_league_id=? AND to_tier=?""",
            (sr["year"], league_id, my_tier)).fetchall()
        promoted_in = [_incoming_team_info(r["team_name"], r["from_league_id"])
                       for r in rows_in if r["from_tier"] > my_tier]
        relegated_in = [_incoming_team_info(r["team_name"], r["from_league_id"])
                        for r in rows_in if r["from_tier"] < my_tier]
        promoted_in.sort(key=lambda x: (x["from_rank"] == 0, x["from_rank"]))
        relegated_in.sort(key=lambda x: (x["from_rank"] == 0, x["from_rank"]))

        # [2026-10 병역 시스템] 군데스리가는 promotion_log가 없다(팀은 고정, 선수단만
        # 맞교환) — 승강전에서 2부 승자가 이긴 해만 military_po로 채운다. 표시 라벨은
        # 화면에서 "진급"으로 바뀐다.
        try:
            from military_service import get_military_po_rows, get_military_country_id
            _ml = get_military_po_rows(conn, league_id, sr["year"], "promotion") or \
                get_military_po_rows(conn, league_id, sr["year"], "relegation") or []
            _final = next((x for x in _ml if x["stage"] == "승강 플레이오프" and not x["home_won"]), None)
            if _final:
                _rank = {s["name"]: k + 1 for k, s in enumerate(standings)}
                _tier = conn.execute("SELECT tier FROM leagues WHERE id=?", (league_id,)).fetchone()[0]
                if _tier == 1:
                    relegated = [{"rank": _rank.get(_final["home"], n), "name": _final["home"]}]
                    promoted_in = [{"name": _final["away"], "from_rank": 0, "from_league": "사단 군데스리가"}]
                else:
                    promoted = [{"rank": _rank.get(_final["away"], 0), "name": _final["away"]}]
                    relegated_in = [{"name": _final["home"], "from_rank": 0, "from_league": "군데스리가"}]
        except Exception:
            pass
        out.append({
            "season": sr["season"], "year": sr["year"],
            "first":  standings[0]["name"] if n > 0 else "-",
            "second": standings[1]["name"] if n > 1 else "-",
            "third":  standings[2]["name"] if n > 2 else "-",
            "fourth": standings[3]["name"] if n > 3 else "-",  # [2026-07 추가] 3위까지만 기록하던 것을 4위까지 확장
            "promoted": promoted,
            "relegated": relegated,
            "promoted_in": promoted_in,
            "relegated_in": relegated_in,
        })
    conn.close()
    return out


# [2026-08 신설, 신민용 요청: "리그 역대 우승팀 화면에 1등/2등을 가장 많이
# 한 팀 순위를 보여주는 창을 만들어달라" → 이후 "챔스/유로파/컨퍼런스/
# 클럽월드컵/네이션스컵/지역컵/컵대회에도 역대 1~4위를 가장 많이 차지한
# 팀/국가 순위를 보여달라"] 처음엔 리그 전용으로 first/second만 세는
# 함수였는데, 같은 요청이 6개 대회 탭에 더 필요해져서 자리(key) 개수·
# 필드 이름 패턴만 다를 뿐 로직은 완전히 동일한 걸 범용 함수로 뺐다 —
# 클럽 대항전(팀명+국가 분리 필요, name_key_fmt="{key}_name"+country_key_fmt
# ="{key}_country")과 리그/국가대표 대회/국내컵(이름 하나로 충분,
# name_key_fmt="{key}")을 모두 이 함수 하나로 처리한다.
def _rank_leaders_from_rows(rows, keys, name_key_fmt, country_key_fmt=None):
    """rows(대회/시즌별 결과 목록)에서 keys에 지정한 자리(예: "first"/
    "second" 또는 "winner"/"runner_up"/"third"/"fourth")별로 이름을 세어
    많이 나온 순으로 정렬한다.
    반환: {key: [{"name":, "country":(있으면), "count":}, ...]}
    각각 횟수 많은 순(동률이면 이름 가나다순)으로 정렬."""
    from collections import Counter
    counters = {k: Counter() for k in keys}
    for r in rows:
        for k in keys:
            name = r.get(name_key_fmt.format(key=k))
            if not name or name in ("-", "?"):
                continue
            country = r.get(country_key_fmt.format(key=k)) if country_key_fmt else None
            counters[k][(name, country or "")] += 1
    out = {}
    for k in keys:
        out[k] = [{"name": n, "country": (c or None), "count": cnt}
                  for (n, c), cnt in sorted(counters[k].items(), key=lambda x: (-x[1], x[0]))]
    return out


def _promo_relegation_leader_counts(rows):
    """[2026-08 신설, 신민용 요청: "최다 순위에서 4위 옆에 가장 많이
    승격한 팀/가장 많이 강등한 팀도 넣어달라"] get_league_champions()가
    시즌별로 담아주는 promoted/relegated(그 시즌에 실제로 이 리그에서
    나간 팀 '목록')를 전 시즌에 걸쳐 팀명별로 세어 누적 횟수 순으로
    정렬한다.

    1~4위(_rank_leaders_from_rows)와 다른 점: 그쪽은 시즌당 한 자리에
    팀 하나만 들어가는 단일 이름 필드(row["first"] 등)를 세지만, 여기는
    시즌당 승격/강등팀이 여러 명일 수 있는 리스트(row["promoted"] =
    [{"name":...}, ...])를 세야 해서 별도 함수로 뺐다.

    반환: (most_promoted, most_relegated) — 각각 [{"name":, "count":}, ...]
    횟수 많은 순(동률이면 이름 가나다순)."""
    from collections import Counter
    promo_counter = Counter()
    releg_counter = Counter()
    for r in rows:
        for item in r.get("promoted") or []:
            name = item.get("name")
            if name and name not in ("-", "?"):
                promo_counter[name] += 1
        for item in r.get("relegated") or []:
            name = item.get("name")
            if name and name not in ("-", "?"):
                releg_counter[name] += 1
    most_promoted = [{"name": n, "count": cnt}
                      for n, cnt in sorted(promo_counter.items(), key=lambda x: (-x[1], x[0]))]
    most_relegated = [{"name": n, "count": cnt}
                       for n, cnt in sorted(releg_counter.items(), key=lambda x: (-x[1], x[0]))]
    return most_promoted, most_relegated


def get_league_rank_leaders(league_id):
    """이 리그에서 시즌 1~4위를 가장 많이 한 팀 순위, 그리고 가장 많이
    승격/강등한 팀 순위.
    반환: {"first": [...], "second": [...], "third": [...], "fourth": [...],
           "most_promoted": [...], "most_relegated": [...]}
    최상위 리그는 승격 자체가 없어 most_promoted가 항상 빈 리스트이고,
    최하위 리그는 강등 자체가 없어 most_relegated가 항상 빈 리스트다
    (get_league_champions가 애초에 그렇게 채워주므로 여기선 그대로 반영될
    뿐 — 어느 쪽을 화면에 보여줄지는 호출부에서 league_has_lower_tier /
    tier==1 여부로 판단한다)."""
    rows = get_league_champions(league_id)
    out = _rank_leaders_from_rows(rows, ("first", "second", "third", "fourth"), "{key}")
    most_promoted, most_relegated = _promo_relegation_leader_counts(rows)
    out["most_promoted"] = most_promoted
    out["most_relegated"] = most_relegated
    return out



# [실시간 전환] 예전엔 유저가 열어본 리그만 '라이브' 상태였고, 그걸 다시
# '미시뮬'로 되돌리는 reset_league_simulation() / 되돌리기 대상에서 내 리그를
# 제외하는 is_my_league()가 있었다. 지금은 모든 리그가 항상 실시간으로 진행
# 중이라 되돌릴 '시뮬 이전 상태' 자체가 없으므로 두 함수 모두 제거했다.


# ─────────────────────────────────────────
# 3.5. 역대 국내 컵대회 기록 (2026-07 신설)
# ─────────────────────────────────────────
def _get_cup_placements(tournament_id, conn):
    """결승(+3·4위전) cup_matches 결과로 1~4위 team_id를 도출.
    cup_history는 '내 팀'의 결과만 기록하므로, 모든 나라/모든 시즌의
    우승/준우승을 보여주려면 이렇게 경기 결과에서 직접 뽑아야 한다.
    [주의] 대회 하나만 볼 때 쓰는 함수 — 여러 대회를 한꺼번에 나열할 때는
    _batch_cup_placements()를 써서 대회 수만큼 쿼리가 늘어나지 않게 한다."""
    from competition.cup_engine import _winner_of
    fm = conn.execute(
        """SELECT * FROM cup_matches WHERE tournament_id=? AND round_name='결승'
           AND home_score>=0 ORDER BY id DESC LIMIT 1""", (tournament_id,)).fetchone()
    if not fm:
        return None
    fm = dict(fm)
    winner = _winner_of(fm)
    runner_up = fm["away_team_id"] if winner == fm["home_team_id"] else fm["home_team_id"]

    third = fourth = None
    tp = conn.execute(
        """SELECT * FROM cup_matches WHERE tournament_id=? AND round_name='3·4위전'
           AND home_score>=0 ORDER BY id DESC LIMIT 1""", (tournament_id,)).fetchone()
    if tp:
        tp = dict(tp)
        third = _winner_of(tp)
        fourth = tp["away_team_id"] if third == tp["home_team_id"] else tp["home_team_id"]

    return {"winner": winner, "runner_up": runner_up, "third": third, "fourth": fourth}


def _batch_cup_placements(tournament_ids, conn):
    """[2026-07 성능개선] _get_cup_placements를 대회마다 호출하면 대회 하나당
    SELECT 2번(결승/3·4위전)이 나가 목록 조회(최대 30개)마다 최대 60번 왕복이
    발생했다. tournament_id IN 배치 쿼리 1번으로 관련 경기를 전부 가져온 뒤
    파이썬에서 (tournament_id, round_name)별로 묶어 마지막 행(=원래
    'ORDER BY id DESC LIMIT 1'과 동일)만 취한다 — 판정 로직/반환값은
    _get_cup_placements와 완전히 동일, 반환 형태만 {tournament_id: dict}."""
    from competition.cup_engine import _winner_of
    if not tournament_ids:
        return {}
    ph = ",".join("?" * len(tournament_ids))
    rows = conn.execute(
        f"""SELECT * FROM cup_matches WHERE tournament_id IN ({ph})
            AND round_name IN ('결승','3·4위전') AND home_score>=0
            ORDER BY id""", list(tournament_ids)).fetchall()
    # (tournament_id, round_name) -> 마지막(최대 id) 행. id ASC로 정렬해서
    # 순회하며 계속 덮어쓰면 자동으로 "그 그룹의 최대 id 행"만 남는다.
    latest = {}
    for r in rows:
        latest[(r["tournament_id"], r["round_name"])] = dict(r)

    out = {}
    for tid in tournament_ids:
        fm = latest.get((tid, "결승"))
        if not fm:
            continue
        winner = _winner_of(fm)
        runner_up = fm["away_team_id"] if winner == fm["home_team_id"] else fm["home_team_id"]
        third = fourth = None
        tp = latest.get((tid, "3·4위전"))
        if tp:
            third = _winner_of(tp)
            fourth = tp["away_team_id"] if third == tp["home_team_id"] else tp["home_team_id"]
        out[tid] = {"winner": winner, "runner_up": runner_up, "third": third, "fourth": fourth}
    return out


def get_cup_history(country_id, limit=100000):
    """특정 국가의 역대 국내 컵대회(FA컵식) 우승/준우승/3·4위 기록.

    [2026-07 전체 국가 확장] 예전엔 cup_engine이 성능상 '내 팀이 속한 나라'
    한정으로만 컵대회를 생성해서, 실제로 뛰어본 나라만 기록이 쌓이고 나머지는
    항상 빈 목록이었다(신민용 리포트: "컵대회 기록이 다 없다고 뜬다"). 이제
    매 시즌 5주차에 리그가 있는 나라 전부의 컵대회가 생성/진행되므로, 어느
    나라를 검색해도 완료된 시즌부터 기록이 쌓인다.
    """
    conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        """SELECT id, year, name FROM cup_tournaments
           WHERE country_id=? AND status='done'
           ORDER BY year DESC LIMIT ?""", (country_id, limit)).fetchall()]

    placements_by_row = []
    all_tids = set()
    tournament_ids = [r["id"] for r in rows]
    placements_map = _batch_cup_placements(tournament_ids, conn)
    for r in rows:
        pl = placements_map.get(r["id"])
        placements_by_row.append(pl)
        if pl:
            for key in ("winner", "runner_up", "third", "fourth"):
                if pl.get(key):
                    all_tids.add(r["id"])

    # [최적화] 팀명을 시즌×순위(최대 30×4=120회)마다 개별 SELECT 하던 것을,
    # 등장한 대회(tournament_id) 전체의 cup_entries를 1회 IN 쿼리로 미리
    # 읽어 {(tournament_id, team_id): team_name} 캐시로 대체. 팀명은
    # cup_entries에 대회별로 저장되므로(원본과 동일하게) 스코프는 그대로 유지.
    # [2026-07 신설] 같은 캐시에 tier(그 시즌 그 팀의 소속 부수)도 함께 담아
    # UI에서 "팀명 (N부)"로 표시할 수 있게 한다 — cup_entries.tier는 이미
    # 대회 생성 시 저장돼 있던 값이라 추가 조회 없이 같은 쿼리로 딸려온다.
    name_cache = {}
    tier_cache = {}
    if all_tids:
        ph = ",".join("?" * len(all_tids))
        for e in conn.execute(
                f"SELECT tournament_id, team_id, team_name, tier FROM cup_entries "
                f"WHERE tournament_id IN ({ph})", list(all_tids)).fetchall():
            name_cache[(e["tournament_id"], e["team_id"])] = e["team_name"]
            tier_cache[(e["tournament_id"], e["team_id"])] = e["tier"]

    # [2026-08 신설, 신민용 설계 확정: "대회명과 우승 사이에 참여팀 수를
    # 넣자"] 그 시즌 컵대회에 실제로 등록된 전체 참가팀 수(cup_entries
    # 행 수) — 대회 초반에 몇 팀으로 시작했는지 보여주는 규모 지표라서,
    # "왜 이 대회는 16강부터 시작하고 저 대회는 8강부터 시작하는지"가
    # 한눈에 설명된다. 우승/준우승 등과 달리 대회가 있었으면(완료 여부와
    # 무관하게) 항상 구할 수 있으므로 all_tids가 아니라 rows 전체 기준으로
    # 조회한다.
    n_teams_cache = {}
    if tournament_ids:
        ph2 = ",".join("?" * len(tournament_ids))
        for e in conn.execute(
                f"SELECT tournament_id, COUNT(*) AS n FROM cup_entries "
                f"WHERE tournament_id IN ({ph2}) GROUP BY tournament_id",
                tournament_ids).fetchall():
            n_teams_cache[e["tournament_id"]] = e["n"]

    def _nm(tid_, team_id_):
        if not team_id_:
            return "-"
        return name_cache.get((tid_, team_id_), "?")

    def _tier(tid_, team_id_):
        if not team_id_:
            return None
        return tier_cache.get((tid_, team_id_))

    out = []
    for r, pl in zip(rows, placements_by_row):
        if not pl:
            continue
        out.append({
            "id": r["id"],  # [2026-07 추가] 더블클릭 상세보기용 대회 id
            "year": r["year"], "name": r["name"],
            "n_teams": n_teams_cache.get(r["id"], 0),
            "winner": _nm(r["id"], pl["winner"]), "runner_up": _nm(r["id"], pl["runner_up"]),
            "third": _nm(r["id"], pl["third"]), "fourth": _nm(r["id"], pl["fourth"]),
            "winner_tier": _tier(r["id"], pl["winner"]), "runner_up_tier": _tier(r["id"], pl["runner_up"]),
            "third_tier": _tier(r["id"], pl["third"]), "fourth_tier": _tier(r["id"], pl["fourth"]),
        })
    conn.close()
    return out


# [2026-08 신설, 신민용 요청: "컵대회에도 역대 1~4위를 가장 많이 차지한
# 팀 순위를 보여달라"] 국내 컵대회는 한 나라 안에서만 열려서 팀명이
# 그 나라 안에서는 유일하다 — 국가를 따로 붙일 필요가 없어 name_key_fmt
# ="{key}"만으로 충분(get_continental_cup_rank_leaders와 같은 이유).
def get_cup_rank_leaders(country_id):
    rows = get_cup_history(country_id, limit=999999)
    return _rank_leaders_from_rows(rows, ("winner", "runner_up", "third", "fourth"), "{key}")


def get_cup_tournament_detail(tournament_id):
    """[2026-07 신설] 국내 컵대회 한 대회의 라운드별 대진 상세 — 조별리그가
    없는 순수 토너먼트라 챔피언스리그의 knockout 부분과 같은 형식으로만
    반환한다(groups는 항상 빈 dict). world_browser_window.TournamentDetailDialog가
    이미 이 형식(team_based=True)을 그대로 그려줄 수 있어 UI는 재사용한다."""
    conn = get_conn(); c = conn.cursor()
    rows = c.execute(
        """SELECT round_name, round_idx, slot, home_team_id, away_team_id,
                  home_score, away_score, pso_winner, pso_score
           FROM cup_matches WHERE tournament_id=? AND home_score>=0
           ORDER BY round_idx, slot""", (tournament_id,)).fetchall()
    entry_rows = c.execute(
        "SELECT team_id, team_name, tier FROM cup_entries WHERE tournament_id=?",
        (tournament_id,)).fetchall()
    conn.close()
    # [2026-07 신설, 신민용 요청] 팀명 옆에 "(몇부)"를 붙이되, 지금 소속이 아니라
    # 이 컵대회 당시(cup_entries.tier — 참가 시점에 고정 저장돼 이후 강등/
    # 승격과 무관) 티어를 보여준다.
    # [2026-08 버그수정, 신민용 리포트: "대진표에서 팀명 복사하면 (3부)까지
    # 같이 복사된다"] 예전엔 "(N부)"를 team_name 문자열에 미리 구워넣어서
    # (f"{team_name} ({tier}부)") UI가 복사할 때 순수 팀명만 따로 꺼낼 방법이
    # 없었다 — team_name은 순수하게 두고 tier를 별도 필드로 분리해서, UI가
    # 화면 표시는 "팀명 (N부)"로 조합하되 복사는 team_name만 쓸 수 있게 한다
    # (world_browser_window._build_stage_box가 CL/CWC의 country와 동일한
    # 방식으로 tier를 접미사 취급).
    name_by_id = {r["team_id"]: (r["team_name"], r["tier"]) for r in entry_rows}

    by_round = {}
    order = []
    for m in rows:
        key = (m["round_idx"], m["round_name"])
        if key not in by_round:
            by_round[key] = []
            order.append(key)
        _hn, _ht = name_by_id.get(m["home_team_id"], ("?", None))
        _an, _at = name_by_id.get(m["away_team_id"], ("?", None))
        by_round[key].append({
            "home_info": {"team_name": _hn, "tier": _ht,
                          "flag": "", "team_id": m["home_team_id"]},
            "away_info": {"team_name": _an, "tier": _at,
                          "flag": "", "team_id": m["away_team_id"]},
            "home_score": m["home_score"], "away_score": m["away_score"],
            "pso_winner": m["pso_winner"],
        })
    knockout = [{"stage": key[1], "stage_ko": key[1], "matches": by_round[key]} for key in order]
    return {"groups": {}, "knockout": knockout}


def has_cup_data(country_id):
    """이 나라에 생성된 컵대회 기록이 하나라도 있는지(검색 목록 배지용).
    [주의] 국가 목록 전체를 훑을 땐 이 함수를 나라마다 반복 호출하지 말고
    has_cup_data_bulk()를 쓸 것 — 아래 참고."""
    conn = get_conn()
    n = conn.execute(
        "SELECT COUNT(*) AS n FROM cup_tournaments WHERE country_id=?",
        (country_id,)).fetchone()["n"]
    conn.close()
    return n > 0


def has_cup_data_bulk():
    """[2026-08 최적화, 신민용 리포트: "세계기록실도 클릭할 때 렉있어"]
    컵대회 검색 탭이 국가 목록(전 세계 150~200개국)을 그릴 때, 나라마다
    has_cup_data()를 따로 호출해서 SELECT COUNT(*)를 나라 수만큼(N+1) 날리고
    있었다 — 컵대회 기록이 있는 country_id 집합을 통째로 1번의 쿼리로
    가져와서, 호출부는 `cid in result_set`으로 O(1) 판정하면 된다.
    결과(어느 나라가 '기록 있음'으로 뜨는지)는 기존과 완전히 동일하다."""
    conn = get_conn()
    ids = {r["country_id"] for r in conn.execute(
        "SELECT DISTINCT country_id FROM cup_tournaments").fetchall()}
    conn.close()
    return ids


# ─────────────────────────────────────────
# 3.55. 역대 국내 슈퍼컵 기록 (domestic_super_cup_engine 연동, 2026-09 신설)
# get_cup_history/get_cup_rank_leaders/get_cup_tournament_detail/
# has_cup_data_bulk과 같은 패턴이지만, 이 대회는 라운드가 없는 단판(연 1회,
# 참가 2팀뿐)이라 훨씬 단순하다 — 우승/준우승 2개 순위만 있고(3·4위 없음),
# 대진 상세는 "결승"만 있는 1경기짜리 knockout 리스트다.
# ─────────────────────────────────────────
def _format_dsc_result(home_score, away_score, home_team_id, winner_team_id, pso_winner, pso_score):
    """[2026-09 신설, 신민용 요청: "국내 슈퍼컵은 어차피 2팀뿐인데 클릭해서
    보지 말고 우승|몇대몇|준우승으로 바로 표시하고, 승부차기했으면
    승부차기(5:3) 이런식으로"] 단판이라 결승 상세 다이얼로그를 열 필요
    없이 이 한 줄이 곧 전체 결과다 — 승부차기면 그 결과만, 아니면
    우승팀 관점 스코어(우승팀 골 먼저)만 보여준다."""
    if pso_winner:
        pso = (pso_score or "").replace("-", ":")
        # [2026-10] 승부차기 앞에 경기 스코어(무승부)도 같이 — "1:1 (승부차기 5:3)".
        _sc = (f"{home_score}:{away_score} " if (home_score is not None and away_score is not None
                                                 and home_score >= 0 and away_score >= 0) else "")
        return f"{_sc}(승부차기 {pso})" if pso else f"{_sc}(승부차기)"
    if home_score is None or away_score is None or home_score < 0 or away_score < 0:
        return "-"
    if winner_team_id == home_team_id:
        return f"{home_score}:{away_score}"
    return f"{away_score}:{home_score}"


def get_domestic_sc_history(country_id, limit=999):
    conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        """SELECT t.id, t.year, t.name, t.home_team_id, t.away_team_id, t.winner_team_id,
                  m.home_score, m.away_score, m.pso_winner, m.pso_score
           FROM domestic_sc_tournaments t
           LEFT JOIN domestic_sc_matches m ON m.id = (
               SELECT id FROM domestic_sc_matches
               WHERE tournament_id=t.id AND home_score>=0
               ORDER BY id DESC LIMIT 1)
           WHERE t.country_id=? AND t.status='done'
           ORDER BY t.year DESC LIMIT ?""", (country_id, limit)).fetchall()]

    all_tids = {tid for r in rows for tid in (r["home_team_id"], r["away_team_id"]) if tid}
    name_cache = {}
    if all_tids:
        ph = ",".join("?" * len(all_tids))
        for e in conn.execute(
                f"SELECT id, name FROM teams WHERE id IN ({ph})", list(all_tids)).fetchall():
            name_cache[e["id"]] = e["name"]
    conn.close()

    def _nm(team_id_):
        return name_cache.get(team_id_, "?") if team_id_ else "-"

    out = []
    for r in rows:
        winner = r["winner_team_id"]
        if not winner:
            continue
        runner = r["away_team_id"] if winner == r["home_team_id"] else r["home_team_id"]
        out.append({
            "id": r["id"], "year": r["year"], "name": r["name"],
            "winner": _nm(winner), "runner_up": _nm(runner),
            "result": _format_dsc_result(r["home_score"], r["away_score"], r["home_team_id"],
                                          winner, r["pso_winner"], r["pso_score"]),
        })
    return out


def get_domestic_sc_rank_leaders(country_id):
    rows = get_domestic_sc_history(country_id, limit=999999)
    return _rank_leaders_from_rows(rows, ("winner", "runner_up"), "{key}")


def get_domestic_sc_tournament_detail(tournament_id):
    """단판이라 라운드가 하나(결승)뿐 — TournamentDetailDialog가 이미
    그려줄 수 있는 형식(team_based=True, groups는 항상 빈 dict)을 그대로
    재사용한다."""
    conn = get_conn(); c = conn.cursor()
    m = c.execute(
        """SELECT home_team_id, away_team_id, home_score, away_score, pso_winner
           FROM domestic_sc_matches WHERE tournament_id=? AND home_score>=0
           ORDER BY id DESC LIMIT 1""", (tournament_id,)).fetchone()
    conn.close()
    if not m:
        return {"groups": {}, "knockout": []}
    ids = [m["home_team_id"], m["away_team_id"]]
    conn = get_conn()
    ph = ",".join("?" * len(ids))
    name_by_id = {r["id"]: r["name"] for r in conn.execute(
        f"SELECT id, name FROM teams WHERE id IN ({ph})", ids).fetchall()}
    conn.close()
    match = {
        "home_info": {"team_name": name_by_id.get(m["home_team_id"], "?"), "tier": None,
                      "flag": "", "team_id": m["home_team_id"]},
        "away_info": {"team_name": name_by_id.get(m["away_team_id"], "?"), "tier": None,
                      "flag": "", "team_id": m["away_team_id"]},
        "home_score": m["home_score"], "away_score": m["away_score"],
        "pso_winner": m["pso_winner"],
    }
    return {"groups": {}, "knockout": [{"stage": "결승", "stage_ko": "결승", "matches": [match]}]}


def has_domestic_sc_data_bulk():
    """has_cup_data_bulk과 동일한 이유·동일한 패턴."""
    conn = get_conn()
    ids = {r["country_id"] for r in conn.execute(
        "SELECT DISTINCT country_id FROM domestic_sc_tournaments").fetchall()}
    conn.close()
    return ids


# ─────────────────────────────────────────
# 3.6. 역대 3·4부컵 기록 (lower_cup_engine 연동, 2026-09 신설)
# get_cup_history/get_cup_rank_leaders/get_cup_tournament_detail/
# has_cup_data_bulk과 완전히 동일한 패턴 — lower_cup_tournaments/
# lower_cup_entries/lower_cup_matches만 대상 테이블이 다르다.
# [2026-09 해소, 신민용 리포트: "3부/4부는 4강 이후 3/4위전이 없다"]
# lower_cup_engine._advance_lower_cup_round가 이제 4강 패자 2팀으로
# 결승과 같은 주차에 "3·4위전" 매치를 만든다(cup_engine._advance_round의
# is_sf 분기와 동일 원리) — 이 함수는 그 결과를 그대로 읽기만 하면 되므로
# 변경이 필요 없었다. 그 신설 이전에 이미 끝난(status='done') 과거
# 대회는 소급 적용이 안 되므로(그 시절엔 3·4위전 매치 자체가 없었다)
# third/fourth가 여전히 "-"로 뜬다 — ai_player_ovr_history 등과 같은
# 종류의 한계.
# ─────────────────────────────────────────
def _batch_lower_cup_placements(tournament_ids, conn):
    from competition.cup_engine import _winner_of
    if not tournament_ids:
        return {}
    ph = ",".join("?" * len(tournament_ids))
    rows = conn.execute(
        f"""SELECT * FROM lower_cup_matches WHERE tournament_id IN ({ph})
            AND round_name IN ('결승','3·4위전') AND home_score>=0
            ORDER BY id""", list(tournament_ids)).fetchall()
    latest = {}
    for r in rows:
        latest[(r["tournament_id"], r["round_name"])] = dict(r)
    out = {}
    for tid in tournament_ids:
        fm = latest.get((tid, "결승"))
        if not fm:
            continue
        winner = _winner_of(fm)
        runner_up = fm["away_team_id"] if winner == fm["home_team_id"] else fm["home_team_id"]
        third = fourth = None
        tp = latest.get((tid, "3·4위전"))
        if tp:
            third = _winner_of(tp)
            fourth = tp["away_team_id"] if third == tp["home_team_id"] else tp["home_team_id"]
        out[tid] = {"winner": winner, "runner_up": runner_up, "third": third, "fourth": fourth}
    return out


def get_lower_cup_history(country_id, limit=100000):
    """특정 국가의 역대 3·4부컵 우승/준우승/3·4위 기록 — get_cup_history와
    100% 동일한 구조, lower_cup_tournaments/lower_cup_entries만 다르다."""
    conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        """SELECT id, year, name FROM lower_cup_tournaments
           WHERE country_id=? AND status='done'
           ORDER BY year DESC LIMIT ?""", (country_id, limit)).fetchall()]

    placements_by_row = []
    all_tids = set()
    tournament_ids = [r["id"] for r in rows]
    placements_map = _batch_lower_cup_placements(tournament_ids, conn)
    for r in rows:
        pl = placements_map.get(r["id"])
        placements_by_row.append(pl)
        if pl:
            for key in ("winner", "runner_up", "third", "fourth"):
                if pl.get(key):
                    all_tids.add(r["id"])

    name_cache = {}
    tier_cache = {}
    if all_tids:
        ph = ",".join("?" * len(all_tids))
        for e in conn.execute(
                f"SELECT tournament_id, team_id, team_name, tier FROM lower_cup_entries "
                f"WHERE tournament_id IN ({ph})", list(all_tids)).fetchall():
            name_cache[(e["tournament_id"], e["team_id"])] = e["team_name"]
            tier_cache[(e["tournament_id"], e["team_id"])] = e["tier"]

    n_teams_cache = {}
    if tournament_ids:
        ph2 = ",".join("?" * len(tournament_ids))
        for e in conn.execute(
                f"SELECT tournament_id, COUNT(*) AS n FROM lower_cup_entries "
                f"WHERE tournament_id IN ({ph2}) GROUP BY tournament_id",
                tournament_ids).fetchall():
            n_teams_cache[e["tournament_id"]] = e["n"]

    def _nm(tid_, team_id_):
        if not team_id_:
            return "-"
        return name_cache.get((tid_, team_id_), "?")

    def _tier(tid_, team_id_):
        if not team_id_:
            return None
        return tier_cache.get((tid_, team_id_))

    out = []
    for r, pl in zip(rows, placements_by_row):
        if not pl:
            continue
        out.append({
            "id": r["id"],
            "year": r["year"], "name": r["name"],
            "n_teams": n_teams_cache.get(r["id"], 0),
            "winner": _nm(r["id"], pl["winner"]), "runner_up": _nm(r["id"], pl["runner_up"]),
            "third": _nm(r["id"], pl["third"]), "fourth": _nm(r["id"], pl["fourth"]),
            "winner_tier": _tier(r["id"], pl["winner"]), "runner_up_tier": _tier(r["id"], pl["runner_up"]),
            "third_tier": _tier(r["id"], pl["third"]), "fourth_tier": _tier(r["id"], pl["fourth"]),
        })
    conn.close()
    return out


def get_lower_cup_rank_leaders(country_id):
    rows = get_lower_cup_history(country_id, limit=999999)
    return _rank_leaders_from_rows(rows, ("winner", "runner_up", "third", "fourth"), "{key}")


# ─────────────────────────────────────────
# [2026-12-14 신설, 신민용 확정] 카라바오컵(잉글랜드 리그컵) — 세계축구기록실 컵대회 검색 "카라바오컵".
# 3·4위전이 없는 대회라(모든 라운드 단판, 4강 패자 둘) 표는 우승 / 준우승 / 4강 / 4강 — "semi1"/"semi2" 칸.
# 최다 순위는 우승·준우승·4강(두 칸 합산) 세 자리.
# ─────────────────────────────────────────
def _carabao_winner_of(m):
    if m["pso_winner"]:
        return m["pso_winner"]
    return m["home_team_id"] if m["home_score"] > m["away_score"] else m["away_team_id"]


def get_carabao_history(country_id, limit=100000):
    """그 나라(잉글랜드) 역대 카라바오컵 — 끝난 대회만. 반환 행: id, year, name, n_teams, winner, runner_up,
    semi1, semi2 (+ 각 *_tier)."""
    conn = get_conn()
    try:
        rows = [dict(r) for r in conn.execute(
            """SELECT id, year, name, winner_team_id FROM carabao_tournaments
               WHERE country_id=? AND status='done' ORDER BY year DESC LIMIT ?""",
            (country_id, limit)).fetchall()]
    except Exception:
        conn.close()
        return []
    out = []
    for r in rows:
        ents = {e["team_id"]: (e["team_name"], e["tier"]) for e in conn.execute(
            "SELECT team_id, team_name, tier FROM carabao_entries WHERE tournament_id=?", (r["id"],)).fetchall()}
        ko = conn.execute(
            """SELECT round_name, home_team_id, away_team_id, home_score, away_score, pso_winner
               FROM carabao_matches WHERE tournament_id=? AND round_name IN ('결승', '4강') AND home_score>=0
               ORDER BY slot""", (r["id"],)).fetchall()
        final = next((m for m in ko if m["round_name"] == "결승"), None)
        winner = r["winner_team_id"] or (_carabao_winner_of(final) if final else 0)
        runner = 0
        if final:
            runner = final["away_team_id"] if winner == final["home_team_id"] else final["home_team_id"]
        semis = []
        for m in ko:
            if m["round_name"] == "4강":
                w_ = _carabao_winner_of(m)
                semis.append(m["away_team_id"] if w_ == m["home_team_id"] else m["home_team_id"])
        semis += [0] * (2 - len(semis))

        def _nm(t):
            return ents.get(t, ("?", None))[0] if t else "-"

        def _tr(t):
            return ents.get(t, (None, None))[1] if t else None
        out.append({"id": r["id"], "year": r["year"], "name": r["name"], "n_teams": len(ents),
                    "winner": _nm(winner), "runner_up": _nm(runner),
                    "semi1": _nm(semis[0]), "semi2": _nm(semis[1]),
                    "winner_tier": _tr(winner), "runner_up_tier": _tr(runner),
                    "semi1_tier": _tr(semis[0]), "semi2_tier": _tr(semis[1])})
    conn.close()
    return out


def get_carabao_tournament_detail(tournament_id):
    """카라바오컵 한 대회의 라운드별 대진 — get_lower_cup_tournament_detail과 같은 형식."""
    conn = get_conn(); c = conn.cursor()
    rows = c.execute(
        """SELECT round_name, round_idx, slot, home_team_id, away_team_id,
                  home_score, away_score, pso_winner, pso_score
           FROM carabao_matches WHERE tournament_id=? AND home_score>=0
           ORDER BY round_idx, slot""", (tournament_id,)).fetchall()
    name_by_id = {r["team_id"]: (r["team_name"], r["tier"]) for r in c.execute(
        "SELECT team_id, team_name, tier FROM carabao_entries WHERE tournament_id=?", (tournament_id,)).fetchall()}
    conn.close()
    by_round, order = {}, []
    for m in rows:
        key = (m["round_idx"], m["round_name"])
        if key not in by_round:
            by_round[key] = []
            order.append(key)
        _hn, _ht = name_by_id.get(m["home_team_id"], ("?", None))
        _an, _at = name_by_id.get(m["away_team_id"], ("?", None))
        by_round[key].append({
            "home_info": {"team_name": _hn, "tier": _ht, "flag": "", "team_id": m["home_team_id"]},
            "away_info": {"team_name": _an, "tier": _at, "flag": "", "team_id": m["away_team_id"]},
            "home_score": m["home_score"], "away_score": m["away_score"],
            "pso_winner": m["pso_winner"],
        })
    return {"groups": {}, "knockout": [{"stage": k[1], "stage_ko": k[1], "matches": by_round[k]} for k in order]}


# ─────────────────────────────────────────
# [2026-12-22 신설, 신민용 확정: "MLS컵은 카라바오컵이랑 같이 합쳐서 '그 외' 필터로 컵대회 검색에 — 나중에 추가될 대회들도
# 이렇게"] 컵대회 검색 "그 외" — 한 나라에만 있는 특수 대회 목록. **새 대회는 여기 한 줄만 추가하면** 왼쪽 목록·역대 기록·
# 최다 순위·대진 상세가 전부 뜬다. 리그 검색의 시즌 상세에는 넣지 않는다(거기는 순위표와 승강 플레이오프만).
#   history(나라 id) → get_carabao_history와 같은 칸의 행 목록(최신 연도부터) · detail(대회 id) → 대진 상세
# ─────────────────────────────────────────
def _mls_cup_history(country_id):
    from competition import league_regions
    return league_regions.cup_history(country_id)


def _mls_cup_detail(tournament_id):
    from competition import league_regions
    return league_regions.cup_detail(tournament_id)


OTHER_CUPS = [
    {"key": "carabao", "name": "카라바오컵", "country": "잉글랜드", "icon": "🥤", "color": "#008F5E",
     "history": get_carabao_history, "detail": get_carabao_tournament_detail},
    {"key": "mls_cup", "name": "MLS컵", "country": "미국", "icon": "⭐", "color": "#5B9BD5",
     "history": _mls_cup_history, "detail": _mls_cup_detail},
]


def get_other_cup(key):
    return next((oc for oc in OTHER_CUPS if oc["key"] == key), None)


def other_cup_rank_leaders(rows):
    """"그 외" 대회의 우승 / 준우승 / 4강(두 칸 합산) 최다 팀 — rows = 그 대회 history 결과."""
    flat = []
    for r in rows:
        flat.append({"winner": r["winner"], "runner_up": r["runner_up"], "semi": r["semi1"]})
        flat.append({"semi": r["semi2"]})
    return _rank_leaders_from_rows(flat, ("winner", "runner_up", "semi"), "{key}")


def get_lower_cup_tournament_detail(tournament_id):
    """3·4부컵 한 대회의 라운드별 대진 상세 — get_cup_tournament_detail과
    동일 형식(team_based=True로 TournamentDetailDialog가 그대로 재사용)."""
    conn = get_conn(); c = conn.cursor()
    rows = c.execute(
        """SELECT round_name, round_idx, slot, home_team_id, away_team_id,
                  home_score, away_score, pso_winner, pso_score
           FROM lower_cup_matches WHERE tournament_id=? AND home_score>=0
           ORDER BY round_idx, slot""", (tournament_id,)).fetchall()
    entry_rows = c.execute(
        "SELECT team_id, team_name, tier FROM lower_cup_entries WHERE tournament_id=?",
        (tournament_id,)).fetchall()
    conn.close()
    name_by_id = {r["team_id"]: (r["team_name"], r["tier"]) for r in entry_rows}

    by_round = {}
    order = []
    for m in rows:
        key = (m["round_idx"], m["round_name"])
        if key not in by_round:
            by_round[key] = []
            order.append(key)
        _hn, _ht = name_by_id.get(m["home_team_id"], ("?", None))
        _an, _at = name_by_id.get(m["away_team_id"], ("?", None))
        by_round[key].append({
            "home_info": {"team_name": _hn, "tier": _ht,
                          "flag": "", "team_id": m["home_team_id"]},
            "away_info": {"team_name": _an, "tier": _at,
                          "flag": "", "team_id": m["away_team_id"]},
            "home_score": m["home_score"], "away_score": m["away_score"],
            "pso_winner": m["pso_winner"],
        })
    knockout = [{"stage": key[1], "stage_ko": key[1], "matches": by_round[key]} for key in order]
    return {"groups": {}, "knockout": knockout}


def has_lower_cup_data(country_id):
    conn = get_conn()
    n = conn.execute(
        "SELECT COUNT(*) AS n FROM lower_cup_tournaments WHERE country_id=?",
        (country_id,)).fetchone()["n"]
    conn.close()
    return n > 0


def has_lower_cup_data_bulk():
    conn = get_conn()
    ids = {r["country_id"] for r in conn.execute(
        "SELECT DISTINCT country_id FROM lower_cup_tournaments").fetchall()}
    conn.close()
    return ids



# ─────────────────────────────────────────
# 3. 역대 챔피언스리그/유로파리그/컨퍼런스리그 기록
# [2026-08 확장, 신민용 요청: "세계기록실에 역대 유로파/컨퍼런스도"]
# 아래 함수들은 챔스 전용이었던 걸 match_table/tournament_table 매개변수로
# 일반화했다 — el_*/ecl_* 스키마가 cl_*와 완전히 동일하므로 로직은
# 한 글자도 안 바뀐다.
# ─────────────────────────────────────────
# [2026-11-13 신설, 신민용 확정] 챔스·유로파·컨퍼런스는 3·4위전이 없어졌다 — 기록실의 3·4번째 자리는
# "4강 탈락 두 팀"이다. 예전 단판 형식 기록(3·4위전이 있던 해)도 3위·4위를 따로 두지 않고 4강으로 통합한다
# (3·4위전 두 팀 = 4강 패자 두 팀이므로 같은 팀이 나온다). 대륙 슈퍼컵(sc_matches)은 3·4위 그대로.
_SEMIS_MERGE_TABLES = ("cl_matches", "el_matches", "ecl_matches")


def _semi_losers(sf_rows):
    """4강 경기 행(단판 또는 1·2차전)에서 4강 탈락 두 팀(대진 순서대로). 판정은 competition_common.tie_result
    (2차전 합산, 동점이면 2차전 승부차기) — 단판 행(leg=0)은 그 경기 승패 그대로."""
    from competition.competition_common import group_ties, tie_result
    out = []
    for _k, rows in sorted(group_ties(sf_rows).items(), key=lambda kv: (kv[0][1] or 0)):
        res = tie_result(rows)
        if res["loser"]:
            out.append(res["loser"])
    return (out + [None, None])[:2]


def _get_cl_placements(tournament_id, conn, match_table="cl_matches"):
    """결승(F)+3/4위전(TP) 결과로 1~4위 team_id를 도출.
    intl_engine 쪽 _get_placements와 동일한 패턴, team_id(정수) 기준만 다름.
    [주의] 대회 하나만 볼 때 쓰는 함수 — 여러 대회를 한꺼번에 나열할 때는
    _batch_cl_placements()를 써서 대회 수만큼 쿼리가 늘어나지 않게 한다."""
    from competition.champions_engine import _winner_of
    fm = conn.execute(
        f"SELECT * FROM {match_table} WHERE tournament_id=? AND stage='F' "
        f"AND home_score>=0 ORDER BY id DESC LIMIT 1", (tournament_id,)).fetchone()
    if not fm:
        return None
    fm = dict(fm)
    winner = _winner_of(fm)
    runner_up = fm["away_team_id"] if winner == fm["home_team_id"] else fm["home_team_id"]

    third = fourth = None
    if match_table in _SEMIS_MERGE_TABLES:   # [2026-11-13] 3·4위 대신 4강 두 팀
        third, fourth = _semi_losers([dict(r) for r in conn.execute(
            f"SELECT * FROM {match_table} WHERE tournament_id=? AND stage='SF' AND home_score>=0",
            (tournament_id,)).fetchall()])
        return {"winner": winner, "runner_up": runner_up, "third": third, "fourth": fourth}
    tp = conn.execute(
        f"SELECT * FROM {match_table} WHERE tournament_id=? AND stage='TP' "
        f"AND home_score>=0 ORDER BY id DESC LIMIT 1", (tournament_id,)).fetchone()
    if tp:
        tp = dict(tp)
        third = _winner_of(tp)
        fourth = tp["away_team_id"] if third == tp["home_team_id"] else tp["home_team_id"]

    return {"winner": winner, "runner_up": runner_up, "third": third, "fourth": fourth}


def _batch_cl_placements(tournament_ids, conn, match_table="cl_matches"):
    """[2026-07 성능개선] _get_cl_placements의 대회당 SELECT 2번을
    tournament_id IN 배치 쿼리 1번으로 통합 (get_cl_history의 limit=100
    기본값 기준 최대 200회 왕복 → 1회). 판정 로직은 완전히 동일하고
    반환 형태만 {tournament_id: dict}."""
    from competition.champions_engine import _winner_of
    if not tournament_ids:
        return {}
    ph = ",".join("?" * len(tournament_ids))
    _merge = match_table in _SEMIS_MERGE_TABLES   # [2026-11-13] 3·4위 대신 4강 두 팀
    rows = conn.execute(
        f"""SELECT * FROM {match_table} WHERE tournament_id IN ({ph})
            AND stage IN ({"'F','SF'" if _merge else "'F','TP'"}) AND home_score>=0
            ORDER BY id""", list(tournament_ids)).fetchall()
    latest = {}
    sf_by_tid = {}
    for r in rows:
        if r["stage"] == "SF":
            sf_by_tid.setdefault(r["tournament_id"], []).append(dict(r))
            continue
        latest[(r["tournament_id"], r["stage"])] = dict(r)

    out = {}
    for tid in tournament_ids:
        fm = latest.get((tid, "F"))
        if not fm:
            continue
        winner = _winner_of(fm)
        runner_up = fm["away_team_id"] if winner == fm["home_team_id"] else fm["home_team_id"]
        third = fourth = None
        if _merge:
            third, fourth = _semi_losers(sf_by_tid.get(tid, []))
        else:
            tp = latest.get((tid, "TP"))
            if tp:
                third = _winner_of(tp)
                fourth = tp["away_team_id"] if third == tp["home_team_id"] else tp["home_team_id"]
        out[tid] = {"winner": winner, "runner_up": runner_up, "third": third, "fourth": fourth}
    return out


def get_cl_history(continent=None, limit=100000, tournament_table="cl_tournaments",
                    match_table="cl_matches"):
    """완료된 챔피언스리그(또는 tournament_table로 지정한 다른 클럽대항전)
    대회의 연도별 1~4위(팀명+국가+국기) 목록.
    winner_team_id는 대회가 실제로 끝났을 때만 채워지므로(각 엔진의
    finish_tournament 처리 시점), 그 전까지는 표시되지 않음.
    """
    conn = get_conn(); c = conn.cursor()
    q = f"""SELECT t.id, t.year, t.continent, t.name
           FROM {tournament_table} t
           WHERE t.status='done' AND t.winner_team_id != 0"""
    params = []
    if continent:
        q += " AND t.continent=?"; params.append(continent)
    q += " ORDER BY t.year DESC, t.id DESC LIMIT ?"
    params.append(limit)
    rows = [dict(r) for r in c.execute(q, params).fetchall()]

    # 대회별 1~4위 team_id 도출
    placements_by_row = []
    all_tids = set()
    tournament_ids = [r["id"] for r in rows]
    placements_map = _batch_cl_placements(tournament_ids, conn, match_table=match_table)
    for r in rows:
        pl = placements_map.get(r["id"]) or {}
        placements_by_row.append(pl)
        for key in ("winner", "runner_up", "third", "fourth"):
            if pl.get(key):
                all_tids.add(pl[key])

    # [최적화] 팀마다 개별 JOIN 조회 대신, 등장한 team_id 전체를 1회 IN 쿼리로
    # 일괄 조회 (완료 대회 수만큼 팀명 조회 왕복이 늘어나지 않도록).
    team_info = {}
    if all_tids:
        ph = ",".join("?" * len(all_tids))
        for tr in c.execute(
                f"""SELECT tm.id, tm.name, cn.flag, cn.name as country
                    FROM teams tm
                    LEFT JOIN leagues l ON tm.league_id = l.id
                    LEFT JOIN countries cn ON l.country_id = cn.id
                    WHERE tm.id IN ({ph})""", list(all_tids)).fetchall():
            team_info[tr["id"]] = {"name": tr["name"], "flag": tr["flag"] or "",
                                   "country": tr["country"] or ""}
    conn.close()

    for r, pl in zip(rows, placements_by_row):
        for key in ("winner", "runner_up", "third", "fourth"):
            tid = pl.get(key)
            info = team_info.get(tid) if tid else None
            r[f"{key}_name"] = info["name"] if info else ""
            r[f"{key}_flag"] = info["flag"] if info else ""
            r[f"{key}_country"] = info["country"] if info else ""
    return rows


def get_el_history(continent=None, limit=100000):
    """[2026-08 신설] 역대 유로파리그 기록 — get_cl_history를 el_* 테이블로."""
    return get_cl_history(continent=continent, limit=limit,
                           tournament_table="el_tournaments", match_table="el_matches")


def get_ecl_history(continent=None, limit=100000):
    """[2026-08 신설] 역대 컨퍼런스리그 기록 — get_cl_history를 ecl_* 테이블로."""
    return get_cl_history(continent=continent, limit=limit,
                           tournament_table="ecl_tournaments", match_table="ecl_matches")


def get_super_cup_history(continent=None, limit=100000):
    """[2026-08 신설, 10순위] 역대 슈퍼컵 기록 — get_cl_history를 sc_* 테이블로.
    슈퍼컵은 3/4위전이 없어서(총 3경기: 준결승2+결승) third/fourth는 항상
    빈 값으로 나온다 — _batch_cl_placements가 stage='TP' 매치가 없으면
    자동으로 None을 주므로 별도 처리가 필요 없다."""
    return get_cl_history(continent=continent, limit=limit,
                           tournament_table="sc_tournaments", match_table="sc_matches")


# [2026-08 신설, 신민용 요청: "챔스/유로파/컨퍼런스에도 대륙 필터 옆에
# 역대 1~4위를 가장 많이 차지한 팀 순위를 보여달라"] get_cl_history가
# 이미 연도별 1~4위를 팀명+국가까지 채워서 주므로, _rank_leaders_from_rows
# 로 그 결과를 그대로 집계만 하면 된다 — limit은 999999(사실상 전체)로
# 올려서 필터에 걸리는 그 대회 전체 역사를 다 반영한다(화면 표
# get_cl_history의 limit=100과 달리, 순위 집계는 최근 100개로 잘릴
# 이유가 없다).
def get_cl_style_rank_leaders(continent=None, tournament_table="cl_tournaments",
                               match_table="cl_matches"):
    """최다 순위. [2026-11-13 신민용 확정] 챔스·유로파·컨퍼런스는 1위·2위·4강 3칸 — "semi"는 4강 탈락
    횟수(그 해 3·4번째 자리 두 팀 모두, 예전 3·4위 기록 포함). 슈퍼컵은 1~4위 그대로."""
    rows = get_cl_history(continent=continent, limit=999999,
                           tournament_table=tournament_table, match_table=match_table)
    out = _rank_leaders_from_rows(rows, ("winner", "runner_up", "third", "fourth"),
                                   "{key}_name", "{key}_country")
    if match_table in _SEMIS_MERGE_TABLES:
        from collections import Counter
        cnt = Counter()
        for k in ("third", "fourth"):
            for e in out.get(k) or []:
                cnt[(e["name"], e.get("country") or "")] += e["count"]
        out["semi"] = [{"name": n, "country": (c or None), "count": v}
                       for (n, c), v in sorted(cnt.items(), key=lambda x: (-x[1], x[0]))]
    return out


def get_super_cup_rank_leaders(continent=None):
    """[2026-08 수정, 10순위 → 신민용 리포트: "3/4위전 생겼으니 최다 순위도
    1~4위까지 다 떠야 한다"] 3/4위전(TP)이 생겨서 이제 CL/EL/ECL과 완전히
    동일하게 1~4위 전부 의미가 있다 — get_cl_style_rank_leaders와 동일하게
    4자리(winner/runner_up/third/fourth)를 그대로 넘긴다."""
    return get_cl_style_rank_leaders(continent=continent,
                                      tournament_table="sc_tournaments",
                                      match_table="sc_matches")


def get_el_rank_leaders(continent=None):
    return get_cl_style_rank_leaders(continent, "el_tournaments", "el_matches")


def get_ecl_rank_leaders(continent=None):
    return get_cl_style_rank_leaders(continent, "ecl_tournaments", "ecl_matches")


# ─────────────────────────────────────────
# 4. 국가대표 대회(월드컵/대륙컵) 1~4위 조회
# ─────────────────────────────────────────
def _get_placements(tournament_id, conn):
    """결승(F)+3/4위전(TP) 결과로 1~4위 도출. TP가 없던 대회(구버전 데이터 등)는
    3/4위 없이 1/2위만 채워서 반환. 결승이 아직 없으면 None.
    """
    from intl_engine import _winner_of
    fm = conn.execute(
        "SELECT * FROM intl_matches WHERE tournament_id=? AND stage='F' "
        "AND home_score>=0", (tournament_id,)).fetchone()
    if not fm:
        return None
    fm = dict(fm)
    winner = _winner_of(fm)
    runner_up = fm["away"] if winner == fm["home"] else fm["home"]

    third = fourth = None
    tp = conn.execute(
        "SELECT * FROM intl_matches WHERE tournament_id=? AND stage='TP' "
        "AND home_score>=0", (tournament_id,)).fetchone()
    if tp:
        tp = dict(tp)
        third = _winner_of(tp)
        fourth = tp["away"] if third == tp["home"] else tp["home"]

    return {"winner": winner, "runner_up": runner_up, "third": third, "fourth": fourth}


def _batch_placements(tournament_ids, conn):
    """[2026-07 성능개선] _get_placements의 대회당 SELECT 2번을 tournament_id
    IN 배치 쿼리 1번으로 통합 (get_wc_history/get_continental_cup_history의
    limit=100 기본값 기준 최대 200회 왕복 → 1회). _get_placements는 ORDER BY
    없이 fetchone()으로 '첫 매치'를 취했으므로, 여기서도 id 오름차순으로
    순회하며 그룹당 처음 나온 행만 남겨 동일한 결과를 보장한다."""
    from intl_engine import _winner_of
    if not tournament_ids:
        return {}
    ph = ",".join("?" * len(tournament_ids))
    rows = conn.execute(
        f"""SELECT * FROM intl_matches WHERE tournament_id IN ({ph})
            AND stage IN ('F','TP') AND home_score>=0
            ORDER BY id""", list(tournament_ids)).fetchall()
    first = {}
    for r in rows:
        key = (r["tournament_id"], r["stage"])
        if key not in first:
            first[key] = dict(r)

    out = {}
    for tid in tournament_ids:
        fm = first.get((tid, "F"))
        if not fm:
            continue
        winner = _winner_of(fm)
        runner_up = fm["away"] if winner == fm["home"] else fm["home"]
        third = fourth = None
        tp = first.get((tid, "TP"))
        if tp:
            third = _winner_of(tp)
            fourth = tp["away"] if third == tp["home"] else tp["home"]
        out[tid] = {"winner": winner, "runner_up": runner_up, "third": third, "fourth": fourth}
    return out


def _attach_placements_and_flags(rows, conn):
    """intl_tournaments 행 목록에 1~4위 국가명 + 국기를 채워 넣는다.
    [최적화] 국기는 대회마다 개별 조회하지 않고, 전체 대회에서 등장한
    국가명을 모아 1회 IN 쿼리로 일괄 조회한다. [2026-07] 대회별 결승/3·4위전
    조회 자체도 _batch_placements()로 배치 처리해 대회 수만큼 왕복이
    늘어나지 않게 한다."""
    placements_by_row = []
    all_names = set()
    tournament_ids = [r["id"] for r in rows]
    placements_map = _batch_placements(tournament_ids, conn)
    for r in rows:
        pl = placements_map.get(r["id"]) or {}
        placements_by_row.append(pl)
        for key in ("winner", "runner_up", "third", "fourth"):
            if pl.get(key):
                all_names.add(pl[key])

    flag_map = {}
    if all_names:
        ph = ",".join("?" * len(all_names))
        for fr in conn.execute(
                f"SELECT name, flag FROM countries WHERE name IN ({ph})",
                list(all_names)).fetchall():
            flag_map[fr["name"]] = fr["flag"]

    for r, pl in zip(rows, placements_by_row):
        for key in ("winner", "runner_up", "third", "fourth"):
            nat = pl.get(key) or ""
            r[key] = nat
            r[f"{key}_flag"] = flag_map.get(nat, "")
    return rows


# ─────────────────────────────────────────
# 4.5. 역대 개인상(발롱도르/푸스카스) — 2026-09 신설
# ─────────────────────────────────────────
def get_individual_award_years():
    """역대 개인상(발롱도르/푸스카스)이 계산된 연도 목록(최신순) — 세계
    기록실 "역대 개인상" 탭 좌측 연도 목록에 그대로 쓴다."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT DISTINCT year FROM hist.season_individual_awards ORDER BY year DESC"
    ).fetchall()
    conn.close()
    return [r["year"] for r in rows]


def get_season_individual_awards(year, award_type):
    """그 해 award_type('발롱도르' 또는 'FIFA 푸스카스상')의 저장된 순위
    목록 — 선수 이름/팀명/국적까지 채워서 반환한다. player_id가
    MY_PLAYER_ID(-1)면 get_ai_player_detail이 알아서 my_player로 채운다
    (AI와 완전히 같은 반환 형태 — world_browser 기존 관례). 푸스카스상
    행은 goal_event_id로 goal_events를 조회해 "어떤 슛이었는지"
    설명(shot_desc)도 같이 채운다(2026-09 신설, 신민용 요청)."""
    from constants import ai_player_code
    from game_engine import _goal_shot_desc
    conn = get_conn()
    rows = [dict(r) for r in conn.execute(
        """SELECT rank, player_id, team_id, position, total_score,
                  score_trophy, score_rating, score_goals_assists, score_position_adj,
                  goal_event_id, team_name, nationality, nat_flag,
                  -- [2026-09 신설] score_trophy 3분할(과거 시즌 행은 NULL).
                  -- 발롱도르 표의 "트로피" 칸 툴팁이 쓴다.
                  team_trophy, national_trophy, individual_trophy,
                  -- [2026-10] 베스트 11 가변 포메이션(예전 행은 NULL → 화면이 4-3-3에 배치).
                  xi_formation, xi_slot,
                  -- [2026-11] 야신상 표의 선방률 칸 · 발롱도르 새 표의 리그 골·도움 칸
                  stat_saves, stat_goals_conceded, stat_goals, stat_assists
           FROM hist.season_individual_awards
           WHERE year=? AND award_type=? ORDER BY rank""",
        (year, award_type)).fetchall()]

    goal_ids = [r["goal_event_id"] for r in rows if r.get("goal_event_id") is not None]
    goal_map = {}
    if goal_ids:
        qmarks = ",".join("?" * len(goal_ids))
        for grow in conn.execute(
                f"SELECT * FROM goal_events WHERE id IN ({qmarks})", goal_ids).fetchall():
            goal_map[grow["id"]] = grow
    _ctx_map = _goal_desc_map(conn, goal_ids)   # [2026-10] 주차·슛·상대
    _briefs = _award_player_briefs(conn, [r["player_id"] for r in rows])   # [2026-10 성능] 한 번에
    conn.close()

    for r in rows:
        d = _briefs.get(r["player_id"]) or {}
        # [버그수정] ai_players.name(=data/names.py 원본 생성 이름, 예:
        # "가브리엘 페르브뤼헌레안")을 그대로 보여주면 안 된다 — 이
        # 게임의 다른 모든 화면(_show_player_detail 등)은 AI 선수를
        # "커스텀 이름이 있으면 그 이름, 없으면 AI코드(예: AICD8C)"로만
        # 표시하는 규칙을 쓴다. 여기도 완전히 같은 규칙을 따른다(이름은
        # 절대 스냅샷하지 않고 항상 최신 커스텀이름을 즉석 조회 — 이름을
        # 바꾸면 여기도 바로 반영돼야 하므로).
        if r["player_id"] == MY_PLAYER_ID:
            r["name"] = d.get("name") or "나"
        else:
            r["name"] = d.get("custom_name") or ai_player_code(r["player_id"])
        # [2026-09 확장] team_name/nationality/nat_flag는 저장 시점 스냅샷을
        # 우선 쓴다(수상 당시 소속이 정확히 남게) — 마이그레이션 이전 옛
        # 데이터처럼 비어있을 때만 라이브 조회로 폴백.
        r["team_name"] = r.get("team_name") or d.get("team_name") or ""
        r["nat_flag"] = r.get("nat_flag") or d.get("nat_flag") or ""
        r["nationality"] = r.get("nationality") or d.get("nationality") or ""
        gid = r.get("goal_event_id")
        r["shot_desc"] = _goal_shot_desc(goal_map.get(gid)) if gid is not None else ""
        if gid is not None and _ctx_map.get(gid):
            r["shot_desc"] = _ctx_map[gid]
    return rows


def _gerd_muller_joint_rank(year, player_id, fallback_rank):
    """[2026-10-30] (공동 순위, 공동 여부) — gerd_muller_goals에서 읽는다. 기록이 없으면 (저장 rank, False)."""
    if player_id is None:
        return fallback_rank, False
    conn = get_conn()
    try:
        row = conn.execute("SELECT rank FROM gerd_muller_goals WHERE year=? AND player_id=?",
                           (year, player_id)).fetchone()
        if not row:
            return fallback_rank, False
        n = conn.execute("SELECT COUNT(*) FROM gerd_muller_goals WHERE year=? AND rank=?",
                         (year, row[0])).fetchone()[0]
        return row[0], n > 1
    except Exception:
        return fallback_rank, False
    finally:
        conn.close()


def get_gerd_muller_rows(year):
    """[2026-10-30 신설] 게르트 뮐러상 10위까지(공동 순위) — get_season_individual_awards 행에 칸별 골
    (league/cup/cont/intl/total, game_engine._save_gerd_muller_top3가 main.gerd_muller_goals에 저장)을 붙인다."""
    rows = get_season_individual_awards(year, "게르트 뮐러상")
    if not rows:
        return rows

    conn = get_conn()
    try:
        goals = {r[0]: r[1:] for r in conn.execute(
            "SELECT player_id, league, cup, cont, intl, total, rank FROM gerd_muller_goals WHERE year=?",
            (year,)).fetchall()}
    except Exception:
        goals = {}
    finally:
        conn.close()
    for r in rows:
        g = goals.get(r["player_id"])
        if g:
            r["gm_league"], r["gm_cup"], r["gm_cont"], r["gm_intl"], r["gm_total"] = g[:5]
            r["rank"] = g[5]          # 공동 순위(저장 rank는 표시 순서)
        else:
            r["gm_league"] = r["gm_cup"] = r["gm_cont"] = r["gm_intl"] = None
            r["gm_total"] = int(r.get("total_score") or 0)
    _rank_n: dict = {}
    for r in rows:
        _rank_n[r["rank"]] = _rank_n.get(r["rank"], 0) + 1
    for r in rows:
        r["gm_tied"] = _rank_n[r["rank"]] > 1
    return rows


# [2026-09 신설, 신민용 확정: "피파상을 야신상·푸스카스상 옆에 버튼으로
# 붙이고, 누르면 각 상을 누가 받았는지 뜨게"] 세계상 패널 "피파상" 토글이
# 한 번에 보여줄 상 목록 — game_engine._FIFA_POY_AWARD/_CONTINENT_POY와
# 같은 문자열이어야 한다(저장 시 쓰는 award_type 그대로 조회하므로).
# 표시 순서는 FIFA(세계) → 대륙별이며, 대륙은 후보 풀 규모가 큰 순으로 둔다.
WORLD_POTY_AWARD_TYPES = (
    "FIFA 올해의 선수",
    # [2026-09 신설, 신민용 확정: "피파 베스트 11은 개인상 -> 세계상 ->
    # 피파상에서 올해의 선수 아래에 붙는 걸로 해야 해"] 수상자가 11명
    # (rank 1~11)이라 이 목록의 다른 상들과 달리 여러 행이 나온다 —
    # get_season_individual_awards가 rank 순으로 전부 돌려주므로
    # 표시 쪽(_fill_fifa_table)이 같은 상 이름을 첫 행에만 찍는다.
    "FIFA 베스트 11",
    "UEFA 올해의 선수",
    "코메볼 올해의 선수",
    "AFC 올해의 선수",
    "CAF 올해의 선수",
    "콩카카프 올해의 선수",
    "OFC 올해의 선수",
)


# [2026-10 신설, 신민용 요청: "세계상 아래 토글을 야신상 | 푸스카스상 | 올해의 선수 | 골든보이 |
# 베스트 11로 — 올해의 선수 탭엔 FIFA·UEFA·코메볼·AFC·CAF·콩카카프 올해의 선수만"]
# FIFA 베스트 11은 이제 자기 탭(포메이션 그림)으로 옮겨 이 목록에서 뺀다.
WORLD_POTY_ONLY_AWARD_TYPES = (
    "FIFA 올해의 선수", "UEFA 올해의 선수", "코메볼 올해의 선수",
    "AFC 올해의 선수", "CAF 올해의 선수", "콩카카프 올해의 선수",
)


def get_world_poty_awards(year, award_types=None):
    """그 해 FIFA 올해의 선수 + 대륙별 올해의 선수 수상자를 한 목록으로
    반환한다 — 각 행에 어느 상인지(award_type)를 같이 담는다.

    상마다 수상자가 1명(rank=1)뿐이라 상별 조회를 그대로 이어붙이면 된다 —
    이름/팀명/국적 보강은 get_season_individual_awards가 이미 하고 있으므로
    그 로직을 그대로 재사용한다(중복 구현 없음). 그 해 아직 계산되지 않은
    상(예: 후보가 아예 없던 대륙)은 자연스럽게 빠진다."""
    out = []
    for award_type in (award_types or WORLD_POTY_AWARD_TYPES):
        for r in get_season_individual_awards(year, award_type):
            r["award_type"] = award_type
            out.append(r)
    return out


def get_ballon_dor_winner(year):
    """그 해 발롱도르 1위(rank=1) 수상자의 {player_id, name} — "역대
    개인상" 세계상 패널의 연도 목록 옆에 붙는 보조 칸(2026-09 신설,
    신민용 요청: "연도 옆에 그 당시 발롱도르 누가 탔는지 표시")이 쓴다.
    player_id까지 같이 반환해 그 칸을 더블클릭하면 바로 선수 상세로
    이동할 수 있게 한다(다른 개인상 표의 행 클릭과 동일한 관례). 없으면
    None(그 해 아직 계산 전이거나 후보가 아예 없었던 극단적 예외)."""
    from constants import ai_player_code
    conn = get_conn()
    row = conn.execute(
        """SELECT player_id FROM hist.season_individual_awards
           WHERE year=? AND award_type='발롱도르' AND rank=1""", (year,)).fetchone()
    conn.close()
    if not row:
        return None
    pid = row["player_id"]
    d = get_ai_player_detail(pid) or {}
    if pid == MY_PLAYER_ID:
        name = d.get("name") or "나"
    else:
        name = d.get("custom_name") or ai_player_code(pid)
    return {"player_id": pid, "name": name}


def get_ballon_dor_winners_by_year():
    """발롱도르 전용 래퍼 — 실제 구현은 get_world_award_winners_by_year."""
    return get_world_award_winners_by_year("발롱도르")


def get_world_award_winners_by_year(award_type):
    """[2026-09 일반화, 신민용 요청: "세계상 좌측을 년도 | 발롱 | 야신으로"]
    예전 get_ballon_dor_winners_by_year 본문을 award_type 인자로 일반화
    했다(발롱도르/야신상 등 rank=1이 한 명인 세계상 전부 같은 방식).
    아래 원래 설명은 발롱도르 기준 그대로 유효하다.

    [2026-09 성능수정] get_ballon_dor_winner(year)의 배치판 —
    {year: {"player_id": ..., "name": ...}}.

    "역대 개인상" 탭을 열 때 _refresh_ia_year_list가 연도마다
    get_ballon_dor_winner를 불렀는데, 그 함수는 안에서 쿼리 1회 +
    get_ai_player_detail(5-way LEFT JOIN) 1회를 다시 태운다. 즉 탭을 열
    때마다 "연도 수 × 2쿼리(그 중 하나는 무거운 조인)"가 나갔고, 시즌이
    쌓일수록 이 탭이 선형으로 느려졌다 — 사용자가 "게임이 갈수록
    느려진다"고 느끼는 전형적 지점.

    결과가 같은 이유: 원본이 get_ai_player_detail에서 실제로 읽는 값은
    AI면 custom_name 하나, 내 선수(MY_PLAYER_ID)면 name 하나뿐이다
    (그 외 컬럼은 이 화면에서 안 쓴다). 그래서 5-way 조인 대신
    ai_player_custom_names만 한 번에 읽으면 된다. 폴백도 원본과 동일 —
    custom_name이 없거나 선수 자체가 어디에도 없으면(get_ai_player_detail
    이 None → d={} → d.get("custom_name") is None) ai_player_code(pid)로
    떨어지고, 내 선수는 이름이 없으면 "나"가 된다."""
    from constants import ai_player_code
    conn = get_conn()
    rows = conn.execute(
        """SELECT year, player_id FROM hist.season_individual_awards
           WHERE award_type=? AND rank=1""", (award_type,)).fetchall()
    if not rows:
        conn.close()
        return {}
    pids = {r["player_id"] for r in rows if r["player_id"] != MY_PLAYER_ID}
    custom: dict = {}
    _pl = sorted(pids)
    for _i in range(0, len(_pl), 500):      # SQLite 변수 한도 대비 청크
        _part = _pl[_i:_i + 500]
        _ph = ",".join("?" * len(_part))
        for _r in conn.execute(
                f"SELECT player_id, custom_name FROM ai_player_custom_names "
                f"WHERE player_id IN ({_ph})", _part).fetchall():
            custom[_r["player_id"]] = _r["custom_name"]
    my_name = None
    if any(r["player_id"] == MY_PLAYER_ID for r in rows):
        _my = _my_player_search_row() or {}
        my_name = _my.get("name") or "나"
    conn.close()

    out: dict = {}
    for r in rows:
        pid = r["player_id"]
        if pid == MY_PLAYER_ID:
            name = my_name or "나"
        else:
            name = custom.get(pid) or ai_player_code(pid)
        out[r["year"]] = {"player_id": pid, "name": name}
    return out


# [2026-11-22 신설, 신민용 요청: "역대 개인상 맨 윗줄 우측 끝에 기록 버튼 — 역대 발롱·야신상 2회 이상 받은 선수
# 순위(얼마나 많이 받았는지), 세계상 버튼 안에 발롱·야신 표시(나중에 기록 추가 가능)"]
# "기록" 화면의 묶음(버튼) → 그 안에 나란히 보여줄 상 목록. 다른 묶음·상을 붙일 때는 여기만 늘린다.
AWARD_RECORD_GROUPS = (
    ("alltime", "세계", ()),   # [2026-11-22] 세계 역대 순위(A매치 출전·득점·도움 / 모든 경기 통산 득점·도움 — get_world_alltime_records)
    # [2026-11-23 신민용 요청] 세계상은 세 줄 — 발롱 | 야신 / FIFA | UEFA | 코메볼 / AFC | CAF | 콩카카프
    # (OFC는 아시아에 합쳐져 따로 주지 않는다). 상 목록이 튜플의 튜플이면 줄마다 나눠 놓는다.
    ("world", "세계상", (("발롱도르", "야신상"),
                         ("FIFA 올해의 선수", "UEFA 올해의 선수", "코메볼 올해의 선수"),
                         ("AFC 올해의 선수", "CAF 올해의 선수", "콩카카프 올해의 선수"))),
    ("intl", "국제대회", ()),   # [2026-11-27] 국가대표 본선 대회 기록 — 지금은 월드컵(get_intl_cup_records)
    ("club", "클럽 대항전", ()),   # [2026-11-22] 챔스·유로파·컨퍼런스 대륙별 최다 득점·도움(get_club_comp_player_records)
    ("league", "리그", ()),   # [2026-11-22] 리그 개인 기록(나라·부수별 최다 득점·도움 — get_league_player_records)
)
AWARD_RECORD_MIN_WINS = 2   # 이 횟수 이상 1위를 받은 선수만 표시


def _dense_rank_cut(values, top_n):
    """[2026-11-23 신민용 확정 — Dense 순위 표기] 정렬된 값 목록 → (표시 순위 목록, 남길 개수).
    표시 순위는 Dense — 같은 값은 같은 순위, 다음 값은 바로 다음 순위(1, 2, 2, 3 …).
    남기는 줄은 예전 그대로 — 표준 경쟁 순위(1, 2, 2, 4 …)가 top_n 이하인 줄까지(top_n 자리의 동점자는 전부).
    Dense로 "10위"를 세면 기록 종류가 적은 표(게임 초반 등)에서 수천 줄이 될 수 있어 줄 수는 바꾸지 않는다.
    top_n None = 자르지 않음."""
    ranks = []
    prev_v, prev_dense, prev_comp = object(), 0, 0
    for i, v in enumerate(values):
        if v == prev_v:
            dense, comp = prev_dense, prev_comp
        else:
            dense, comp = prev_dense + 1, i + 1
        if top_n is not None and comp > top_n:
            break
        prev_v, prev_dense, prev_comp = v, dense, comp
        ranks.append(dense)
    return ranks, len(ranks)


def _multi_winner_rows(conn, years_by, min_wins, top_n):
    """{선수: [수상 연도 오름차순]} → 다회 수상 표 행. min_wins회 이상만, 많이 받은 순, 횟수가 같으면 그 횟수에 먼저
    도달한 선수(그 횟수째 수상 연도가 이른 선수)가 위(get_award_multi_winners·get_club_poty_multi_winners가 쓰던
    규칙 그대로). 표시 순위는 Dense, 줄 자르기는 _dense_rank_cut(top_n None = 전원).
    반환 [{rank, player_id, name, wins, years, nationality, nat_flag, position, team_name, retired}]."""
    from constants import ai_player_code
    picked = [(pid, ys) for pid, ys in years_by.items() if len(ys) >= min_wins]
    if not picked:
        return []
    picked.sort(key=lambda t: (-len(t[1]), t[1][len(t[1]) - 1], t[1][0], t[0]))
    ranks, n_keep = _dense_rank_cut([len(ys) for _pid, ys in picked], top_n)
    picked = picked[:n_keep]
    pids = [pid for pid, _ys in picked]
    briefs = _award_player_briefs(conn, pids)
    ai_ids = [p for p in pids if p != MY_PLAYER_ID]
    active = set()
    for k in range(0, len(ai_ids), 500):
        part = ai_ids[k:k + 500]
        ph = ",".join("?" * len(part))
        active.update(r[0] for r in conn.execute(f"SELECT id FROM ai_players WHERE id IN ({ph})", part))
    out = []
    for (pid, ys), rank in zip(picked, ranks):
        d = briefs.get(pid) or {}
        if pid == MY_PLAYER_ID:
            name = d.get("name") or "나"
            retired = bool(d.get("is_retired"))
        else:
            name = d.get("custom_name") or ai_player_code(pid)
            retired = pid not in active
        out.append({"rank": rank, "player_id": pid, "name": name, "wins": len(ys), "years": list(ys),
                    "nationality": d.get("nationality") or "", "nat_flag": d.get("nat_flag") or "",
                    "position": d.get("position") or "",
                    "team_name": d.get("team_name") or "", "retired": retired})
    _attach_retired_spans(conn, out)
    return out


def _attach_retired_spans(conn, rows):
    """[2026-12 신설, 신민용 요청: "은퇴한 선수는 현재 소속에 '은퇴'만 뜨는데 1990~2000 (11년) 은퇴처럼 얼마나 뛰었는지"]
    은퇴 선수 행에 "career_span"("1990~2000 (11년)")을 단다 — 기간·연수는 _attach_career_periods와 같은 근거(AI는 OVR
    이력의 첫·마지막 시즌과 시즌 수, 내 선수는 내 OVR 이력). 기록이 없으면 키를 달지 않는다(화면은 예전처럼 "은퇴")."""
    ret = [r for r in rows if r.get("retired")]
    if not ret:
        return
    spans = {}
    ai = sorted({r["player_id"] for r in ret if r["player_id"] != MY_PLAYER_ID})
    try:
        _yc, _yp = _hist_year_clause(conn)
        for k in range(0, len(ai), 400):
            part = ai[k:k + 400]
            ph = ",".join("?" * len(part))
            for pid, lo, hi, n in conn.execute(
                    f"SELECT player_id, MIN(year), MAX(year), COUNT(*) FROM hist.ai_player_ovr_history "
                    f"WHERE {_yc} AND player_id IN ({ph}) GROUP BY player_id", (*_yp, *part)).fetchall():
                spans[pid] = (lo, hi, n)
    except Exception:
        pass
    if any(r["player_id"] == MY_PLAYER_ID for r in ret):
        try:
            r0 = conn.execute("SELECT MIN(year), MAX(year), COUNT(*) FROM my_player_ovr_history").fetchone()
            if r0 and r0[0] is not None:
                spans[MY_PLAYER_ID] = (r0[0], r0[1], r0[2])
        except Exception:
            pass
    for r in ret:
        sp = spans.get(r["player_id"])
        if not sp:
            continue
        lo, hi, n = sp
        r["career_span"] = f"{lo}~{hi} ({n}년)" if lo != hi else f"{lo} ({n}년)"


def _award_year_list_sql(conn):
    """개인상 표에 있는 연도 전부를 SQL IN 목록 글자로("2000,2001,…") — 없으면 None. 최소·최대 연도는 연도 색인 끝값
    조회 두 번(가볍다). 연도를 직접 적어 주면 (연도, 상 이름, 순위) 색인을 연도마다 바로 찾는다 — 통계(ANALYZE)가
    없는 세이브에서도 표 전체를 훑지 않는다."""
    lo = conn.execute("SELECT MIN(year) FROM hist.season_individual_awards").fetchone()[0]
    hi = conn.execute("SELECT MAX(year) FROM hist.season_individual_awards").fetchone()[0]
    if lo is None or hi is None:
        return None
    return ",".join(str(y) for y in range(int(lo), int(hi) + 1))


# [2026-11-23] 다회 수상 표의 줄 자르기 — 예전부터 있던 발롱·야신은 2회 이상 전원(그대로), 새로 넣은 표
# (FIFA·대륙 올해의 선수 등)는 기록 표와 같이 10위까지(RECORD_TOP_N, _dense_rank_cut). 여기 없는 상 = 10위까지.
AWARD_MULTI_UNCUT = ("발롱도르", "야신상")


def get_award_multi_winners_many(award_types, min_wins=AWARD_RECORD_MIN_WINS, top_n=None):
    """[2026-11-23 신설] 여러 상의 다회 수상 순위를 조회 한 번으로 — {상 이름: get_award_multi_winners 형식 행}.
    기록 → 세계상 표 8개(발롱·야신·FIFA·대륙 올해의 선수)를 채울 때 상마다 따로 읽지 않는다. 행 규칙은
    _multi_winner_rows(1위(rank=1)만, 같은 해 중복 없이). top_n None = 상마다 기본값(AWARD_MULTI_UNCUT는 전원,
    나머지는 RECORD_TOP_N), 숫자를 주면 모든 상에 그 값."""
    award_types = list(award_types)
    out = {a: [] for a in award_types}
    if not award_types:
        return out
    conn = get_conn()
    try:
        ys = _award_year_list_sql(conn)
        if ys is None:
            return out
        ph = ",".join("?" * len(award_types))
        by = {a: {} for a in award_types}
        for y, a, pid in conn.execute(
                f"""SELECT DISTINCT year, award_type, player_id FROM hist.season_individual_awards
                    WHERE year IN ({ys}) AND award_type IN ({ph}) AND rank=1 AND player_id IS NOT NULL""",
                award_types).fetchall():
            by[a].setdefault(pid, set()).add(y)
        for a in award_types:
            _tn = top_n if top_n is not None else (None if a in AWARD_MULTI_UNCUT else RECORD_TOP_N)
            out[a] = _multi_winner_rows(conn, {p: sorted(v) for p, v in by[a].items()}, min_wins, _tn)
        return out
    finally:
        conn.close()


# [2026-12-11 신설, 신민용 요청: "발롱·야신 다회 수상 우측에 가장 많이 받은 국가 — 순위 | 국가 | 횟수"]
AWARD_COUNTRY_TABLES = ("발롱도르", "야신상")


def get_award_country_ranks_many(award_types, by="nation"):
    """상마다 수상(1위) 횟수를 수상자 국적별로 합친 국가 순위 — {상 이름: [{rank, nationality, nat_flag, wins, years}]}.
    한 번이라도 받은 나라는 전부(1회 포함). 국적은 다회 수상 표와 같은 출처(_award_player_briefs — 현역은 지금 국적,
    은퇴 선수는 은퇴 당시, 내 선수는 내 국적), 같은 해 같은 상은 한 번만. 순서는 많이 받은 순, 같으면 그 횟수에 먼저
    도달한 나라(다회 수상 표 _multi_winner_rows와 같은 규칙), 표시 순위는 Dense(같은 횟수 = 같은 순위). 읽기 전용.
    by="club"이면 [2026-12-11] 수상 당시 소속 클럽별(이름만, 국가 코드 없이) — 같은 키(nationality = 클럽 이름)."""
    award_types = list(award_types)
    out = {a: [] for a in award_types}
    if not award_types:
        return out
    conn = get_conn()
    try:
        ys = _award_year_list_sql(conn)
        if ys is None:
            return out
        ph = ",".join("?" * len(award_types))
        wins = {a: {} for a in award_types}   # 상 → {(연도, 선수): 수상 당시 소속 팀 id}
        for y, a, pid, tid in conn.execute(
                f"""SELECT year, award_type, player_id, MAX(team_id) FROM hist.season_individual_awards
                    WHERE year IN ({ys}) AND award_type IN ({ph}) AND rank=1 AND player_id IS NOT NULL
                    GROUP BY year, award_type, player_id""",
                award_types).fetchall():
            wins[a][(y, pid)] = tid
        if by == "club":
            # [2026-12-11 신설, 신민용 요청: "국가별 수상 옆 버튼으로 클럽별 수상 순위도"] 수상 당시 소속 클럽(시상 기록의
            # team_id)별로 센다 — 지금 소속이 아니라 그 해 받을 때의 클럽. 이름은 국가 코드 없이 클럽 이름만.
            tids = {t for a in award_types for t in wins[a].values() if t}
            tname = dict(conn.execute(
                f"SELECT id, name FROM teams WHERE id IN ({','.join(str(int(t)) for t in tids) or '0'})").fetchall())
            for a in award_types:
                by_club = {}
                for (y, _pid), t in wins[a].items():
                    by_club.setdefault(tname.get(t) or "무소속", []).append(y)
                picked = [(n, sorted(v)) for n, v in by_club.items()]
                picked.sort(key=lambda t: (-len(t[1]), t[1][-1], t[1][0], t[0]))
                ranks, _n = _dense_rank_cut([len(v) for _n2, v in picked], None)
                out[a] = [{"rank": rk, "nationality": n, "label": n, "nat_flag": "", "wins": len(v), "years": v}
                          for (n, v), rk in zip(picked, ranks)]
            return out
        pids = {pid for a in award_types for (_y, pid) in wins[a]}
        briefs = _award_player_briefs(conn, pids) if pids else {}
        for a in award_types:
            by_nat, flag = {}, {}
            for (y, pid) in wins[a]:
                d = briefs.get(pid) or {}
                nat = d.get("nationality") or "-"
                by_nat.setdefault(nat, []).append(y)
                if d.get("nat_flag") and nat not in flag:
                    flag[nat] = d["nat_flag"]
            picked = [(n, sorted(v)) for n, v in by_nat.items()]
            picked.sort(key=lambda t: (-len(t[1]), t[1][-1], t[1][0], t[0]))
            ranks, _n = _dense_rank_cut([len(v) for _n2, v in picked], None)
            out[a] = [{"rank": rk, "nationality": n, "nat_flag": flag.get(n, ""), "wins": len(v), "years": v}
                      for (n, v), rk in zip(picked, ranks)]
        return out
    finally:
        conn.close()


def get_award_multi_winners(award_type, min_wins=AWARD_RECORD_MIN_WINS, top_n=None):
    """award_type 1위(rank=1)를 min_wins회 이상 받은 선수 순위 — 많이 받은 순. 횟수가 같으면 공동 순위
    ([2026-11-23] 표시는 Dense — 1, 1, 2 …, 줄 자르기는 get_award_multi_winners_many 기본값)이고, 표시 순서는 그 횟수에 먼저 도달한 선수
    (그 횟수째 수상 연도가 이른 선수)가 위.
    이름은 다른 개인상 표와 같은 규칙(내 선수는 내 이름/"나", AI는 커스텀 이름 → 없으면 AI 코드)으로 조회
    시점 최신 값을 쓴다. 국적·소속은 현재 값(은퇴 선수는 retired=True, 소속 칸은 UI가 "은퇴"로 표시).
    position = 주포(현역은 지금 주포지션, 은퇴 선수는 은퇴 당시).
    반환 [{rank, player_id, name, wins, years, nationality, nat_flag, position, team_name, retired}]."""
    return get_award_multi_winners_many([award_type], min_wins, top_n)[award_type]


# [2026-11-23 신설, 신민용 요청] 기록 → 클럽 대항전: 대회 MVP 다회 수상. 클럽 대항전 개인상 이름은
# "{대륙} {대회} MVP"(game_engine._CLUB_COMP_TIER_LABEL과 같은 대회 이름 — 예: "유럽 챔피언스리그 MVP").
CLUB_COMP_MVP_LABEL = {"cl": "챔피언스리그", "el": "유로파리그", "ecl": "컨퍼런스리그"}


def get_club_comp_mvp_multi_winners(continent, comp, min_wins=AWARD_RECORD_MIN_WINS, top_n=None):
    """그 대륙 그 대회(cl 챔피언스 / el 유로파 / ecl 컨퍼런스) MVP를 min_wins회 이상 받은 선수 순위 —
    get_award_multi_winners와 같은 행·순위 규칙, top_n None = 10위까지(RECORD_TOP_N)."""
    label = CLUB_COMP_MVP_LABEL.get(comp)
    if not continent or not label:
        return []
    a = f"{continent} {label} MVP"
    return get_award_multi_winners_many([a], min_wins, RECORD_TOP_N if top_n is None else top_n)[a]


def get_league_mvp_multi_winners(country, tier, min_wins=AWARD_RECORD_MIN_WINS, top_n=None):
    """[2026-11-23 신설, 신민용 요청] 역대 개인상 → 기록 → 리그: 그 나라 tier부 리그 MVP를 min_wins회 이상 받은
    선수 순위(get_award_multi_winners와 같은 행·순위 규칙). 리그 MVP는 리그 개인상(category='league', 그 해 그
    리그 나라·부수, award_kind='MVP')으로 저장된다 — 같은 부수에 리그가 여럿이면 합쳐 센다. (분류, 연도, 나라, 부수)
    색인을 연도마다 바로 찾는다. top_n None = RECORD_TOP_N(10위)."""
    if not country or tier is None:
        return []
    top_n = RECORD_TOP_N if top_n is None else top_n
    conn = get_conn()
    try:
        ys = _award_year_list_sql(conn)
        if ys is None:
            return []
        by = {}
        for y, pid in conn.execute(
                f"""SELECT DISTINCT year, player_id FROM hist.season_individual_awards
                    WHERE category='league' AND year IN ({ys}) AND league_country=? AND league_tier=?
                      AND award_kind='MVP' AND rank=1 AND player_id IS NOT NULL""",
                (country, int(tier))).fetchall():
            by.setdefault(pid, set()).add(y)
        return _multi_winner_rows(conn, {p: sorted(v) for p, v in by.items()}, min_wins, top_n)
    finally:
        conn.close()


# [2026-11-22 신설, 신민용 요청] 선수 기록 순위 — ① 국가 검색 "기록" 버튼: 그 나라 A매치 최다 출전·득점·도움
# ② 역대 개인상 기록 → "리그": 나라·부수별 리그 최다 득점·도움. 둘 다 1~10위(같은 값은 같은 순위, 10위 동점자까지
# 전부 표시 — 그래서 10명보다 많을 수 있다), 값이 0인 선수는 넣지 않는다.
RECORD_TOP_N = 10
LEAGUE_RECORD_DEFAULT_COUNTRIES = ("잉글랜드", "스페인", "프랑스", "이탈리아", "독일", "대한민국")


def _top_threshold(values, top_n):
    """[2026-11-27 성능] top_n번째로 큰 값(자리 기준 — 동점 포함) — 그보다 작은 값은 표준 경쟁 순위가 top_n 밖이라
    잘린다(_dense_rank_cut과 같은 줄). 값이 top_n개 미만이거나 top_n이 None이면 None(자르지 않음). 수십만 개를
    전부 정렬하던 것을 heapq 한 번으로 — 남는 줄·순서는 같다."""
    import heapq
    if top_n is None or len(values) <= top_n:
        return None
    return heapq.nlargest(top_n, values)[-1]


def _record_rank_pick(totals, top_n=RECORD_TOP_N):
    """totals {player_id: 값} → [(순위, player_id, 값)] — 값 내림차순, 순위 top_n 이하만(동점자 포함), 값 0 제외.
    같은 값은 player_id 순(내 선수 MY_PLAYER_ID=-1은 동점 중 맨 위).
    [2026-11-23 신민용 확정] 표시 순위는 Dense(1, 2, 2, 3 …) — 예전 표준 경쟁 순위(1, 2, 2, 4 …)에서 바꿨다. 값·순서·
    남는 줄은 그대로(_dense_rank_cut)."""
    items = [(v, pid) for pid, v in totals.items() if (v or 0) > 0]
    th = _top_threshold([v for v, _p in items], top_n)   # [2026-11-27 성능] 다 정렬하지 않고 top_n번째 값 이상만
    if th is not None:
        items = [t for t in items if t[0] >= th]
    items.sort(key=lambda t: (-t[0], t[1]))
    ranks, n_keep = _dense_rank_cut([v for v, _pid in items], top_n)
    return [(rank, pid, v) for rank, (v, pid) in zip(ranks, items[:n_keep])]


def _record_rank_lists(conn, totals_by_key, top_n=RECORD_TOP_N):
    """{키: totals} → {키: [{rank, player_id, name, value, nationality, nat_flag, position, team_name, retired}]}.
    position = 주포(_award_player_briefs — 현역은 지금 주포지션, 은퇴 선수는 은퇴 당시).
    이름·국적은 개인상 표와 같은 규칙(_award_player_briefs) — 여러 표에 나온 선수를 한 번에 조회한다
    (내 선수 상세 조회도 한 번)."""
    picks = {k: [(r_, pid, v, None) for r_, pid, v in _record_rank_pick(t, top_n)] for k, t in totals_by_key.items()}
    return _record_rows_from_picks(conn, picks)


def _record_rows_from_picks(conn, picks):
    """{키: [(순위, player_id, 값, 덧붙일 칸 dict 또는 None)]} → _record_rank_lists 행 형식(덧붙일 칸은 행에 더한다 —
    단일 시즌 표의 "year"). 여러 표에 나온 선수의 이름·국적·주포를 한 번에 조회한다."""
    from constants import ai_player_code
    pids = sorted({pid for lst in picks.values() for _r, pid, _v, _x in lst})
    briefs = _award_player_briefs(conn, pids) if pids else {}
    ai_ids = [p for p in pids if p != MY_PLAYER_ID]
    active = set()
    for k in range(0, len(ai_ids), 500):
        part = ai_ids[k:k + 500]
        ph = ",".join("?" * len(part))
        active.update(r[0] for r in conn.execute(f"SELECT id FROM ai_players WHERE id IN ({ph})", part))
    # [2026-12-01 신민용 요청: "단일 시즌 최다 등 그 당시 최다를 표시할 때는 주포가 아니라 그 당시 포지션으로"]
    # 연도가 붙은 줄(단일 시즌 표 — 덧붙일 칸에 "year")은 그 해 포지션으로 바꾼다. A매치 단일 대회 줄("_tid")은
    # 그 대회에서 맡은 자리. 그 해 기록이 없으면(아카이브 이전 시즌 등) 예전처럼 주포.
    pos_at = _record_positions_at(conn, picks)
    out = {}
    for key, lst in picks.items():
        rows = []
        for rank, pid, v, extra in lst:
            d = briefs.get(pid) or {}
            if pid == MY_PLAYER_ID:
                name, retired = d.get("name") or "나", bool(d.get("is_retired"))
            else:
                name, retired = d.get("custom_name") or ai_player_code(pid), pid not in active
            row = {"rank": rank, "player_id": pid, "name": name, "value": v,
                   "nationality": d.get("nationality") or "", "nat_flag": d.get("nat_flag") or "",
                   "position": d.get("position") or "",
                   "team_name": d.get("team_name") or "", "retired": retired}
            if extra:
                row.update(extra)
                _pk = _record_pos_key(pid, extra)
                if _pk is not None and pos_at.get(_pk):
                    row["position"] = pos_at[_pk]
                    row["position_at"] = True
            row.pop("_tid", None)
            rows.append(row)
        out[key] = rows
    return out


def _record_pos_key(pid, extra):
    """기록 줄의 "그 당시 포지션" 조회 키 — A매치 단일 대회 줄이면 ("t", 선수, 대회), 연도 줄이면 ("y", 선수, 연도),
    그 외(통산 표)는 None."""
    if not extra:
        return None
    if extra.get("_tid") is not None:
        return ("t", pid, extra["_tid"])
    if extra.get("year") is not None:
        return ("y", pid, extra["year"])
    return None


def _record_positions_at(conn, picks):
    """[2026-12-01] 단일 시즌·단일 대회 기록 줄의 그 당시 포지션 {조회 키: 포지션}.
      · 연도 줄: AI = hist.ai_player_position_history(그 해 시즌 전환 때 찍은 실제 슬롯), 내 선수 =
        my_player_position_history.
      · A매치 단일 대회 줄: AI = intl_squad.slot(주전 자리) → 없으면 소집 당시 포지션, 내 선수 = 그 대회에서
        마지막으로 실제로 뛴 자리(intl_matches.my_position).
    못 찾은 줄은 키가 없다(호출부가 주포를 그대로 쓴다)."""
    keys = set()
    for lst in picks.values():
        for _r, pid, _v, extra in lst:
            k = _record_pos_key(pid, extra)
            if k is not None:
                keys.add(k)
    if not keys:
        return {}
    out = {}
    ai_years = sorted({(p, y) for t, p, y in keys if t == "y" and p != MY_PLAYER_ID})
    for k in range(0, len(ai_years), 400):
        part = ai_years[k:k + 400]
        cond = " OR ".join("(player_id=? AND year=?)" for _ in part)
        params = [v for pair in part for v in pair]
        try:
            for pid, y, pos in conn.execute(
                    f"SELECT player_id, year, position FROM hist.ai_player_position_history WHERE {cond}", params):
                if pos:
                    out[("y", pid, y)] = pos
        except Exception:
            break
    my_years = sorted({y for t, p, y in keys if t == "y" and p == MY_PLAYER_ID})
    if my_years:
        try:
            ph = ",".join("?" * len(my_years))
            for y, pos in conn.execute(
                    f"SELECT year, position FROM my_player_position_history WHERE year IN ({ph})", my_years):
                if pos:
                    out[("y", MY_PLAYER_ID, y)] = pos
        except Exception:
            pass
    ai_t = sorted({(p, t_) for t, p, t_ in keys if t == "t" and p != MY_PLAYER_ID})
    for k in range(0, len(ai_t), 400):
        part = ai_t[k:k + 400]
        cond = " OR ".join("(player_id=? AND tournament_id=?)" for _ in part)
        params = [v for pair in part for v in pair]
        try:
            for pid, tid, slot, pos in conn.execute(
                    f"SELECT player_id, tournament_id, slot, position FROM intl_squad WHERE {cond}", params):
                if slot or pos:
                    out[("t", pid, tid)] = slot or pos
        except Exception:
            break
    my_t = sorted({t_ for t, p, t_ in keys if t == "t" and p == MY_PLAYER_ID})
    for tid in my_t:
        try:
            r = conn.execute("SELECT my_position FROM intl_matches WHERE tournament_id=? AND is_my=1 AND my_played=1 "
                             "AND COALESCE(my_position,'')!='' ORDER BY id DESC LIMIT 1", (tid,)).fetchone()
            if r and r[0]:
                out[("t", MY_PLAYER_ID, tid)] = r[0]
        except Exception:
            pass
    return out


def _record_rank_rows(conn, totals, top_n=RECORD_TOP_N):
    """표 하나짜리 _record_rank_lists."""
    return _record_rank_lists(conn, {0: totals}, top_n)[0]


def _record_stamp(conn):
    """기록 캐시 키 — 지난 시즌 기록이 새로 쌓였는지. 현재 연도·내 시즌 기록 수 + 장부에 더해진 마지막 연도
    (hist.record_applied — 기본 키 (연도, 부분)의 끝값 조회)·국가대표 대회 수(MAX(id))로 판정한다(전부 가벼운 조회).
    [2026-11-27 성능, 신민용 리포트: "기록실·기록 화면 딜레이"] 예전엔 OVR 이력 최대 연도를 봤는데, 그 표는 기본 키가
    (선수, 연도)라 MAX(year)가 끝값 조회가 아니라 표 전체 읽기였다(40시즌 1,400만 줄 1회 0.6초 — 세계 기록 화면이
    네 번 불렀다). 세이브를 새로 읽거나 새 판을 만들면 캐시는 따로 비운다(clear_team_history_cache)."""
    try:
        hy = conn.execute("SELECT MAX(year) FROM hist.record_applied").fetchone()[0]
    except Exception:
        hy = None
    try:
        hy = (hy, conn.execute("SELECT MAX(id) FROM intl_tournaments").fetchone()[0])
    except Exception:
        pass
    try:
        cy = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()
        cy = cy[0] if cy else None
    except Exception:
        cy = None
    try:
        mn = conn.execute("SELECT COUNT(*), MAX(year) FROM my_player_season_stats").fetchone()
        mn = tuple(mn) if mn else None
    except Exception:
        mn = None
    return (hy, cy, mn)


_AMATCH_PAST_CACHE = {}   # (나라 또는 None=세계, 올림픽 포함) → (기록 시점 키, 지난해까지 대회의 {player_id: (출전, 득점, 도움)})
_INTL_PAST_BUNDLE = {}    # [2026-11-27] "w" → (기록 시점 키, 지난해까지 대회 몫 묶음 — _intl_past_bundle)


def _intl_past_bundle(conn, cy, stamp):
    """[2026-11-27 성능, 신민용 리포트: "기록 화면 딜레이"] 세계 기록 화면이 지난해까지 국가대표 기록을 네 번 따로
    훑던 것(A매치 통산·모든 경기 통산·A매치 단일 대회·연도별)을 한 번 읽어 네 가지를 같이 만든다(기록 시점 키로
    캐시). 각 묶음의 규칙은 원래 쿼리와 같다:
      · "amatch"/"all": {선수: (출전, 득점, 도움)} — 출전(appearances)>0인 줄만 더한다(올림픽 제외/포함).
      · "tourn": {(선수, 대회): (득점, 도움)} — 예선·올림픽 제외, 득점 또는 도움이 있는 줄.
      · "year": {(선수, 연도): (득점, 도움)} — 모든 대회, 득점 또는 도움이 있는 줄."""
    hit = _INTL_PAST_BUNDLE.get("w")
    if hit is not None and hit[0] == stamp:
        return hit[1]
    from competition.olympics import olympic_tournament_ids
    oly = olympic_tournament_ids(conn)
    _oly = ",".join(str(int(i)) for i in sorted(oly)) or "-1"
    am, al, tn, yr = {}, {}, {}, {}
    # ① 통산 — 출전>0 줄을 선수별로(올림픽 포함 합 + 올림픽 뺀 합을 한 번에, SQLite 안에서 묶는다)
    for pid, ap, g, a, n2, ap2, g2, a2 in conn.execute(
            f"SELECT player_id, SUM(appearances), SUM(goals), SUM(assists), "
            f"SUM(CASE WHEN tournament_id IN ({_oly}) THEN 0 ELSE 1 END), "
            f"SUM(CASE WHEN tournament_id IN ({_oly}) THEN 0 ELSE appearances END), "
            f"SUM(CASE WHEN tournament_id IN ({_oly}) THEN 0 ELSE goals END), "
            f"SUM(CASE WHEN tournament_id IN ({_oly}) THEN 0 ELSE assists END) "
            f"FROM intl_squad WHERE appearances>0 AND tournament_id IN (SELECT id FROM intl_tournaments WHERE year<?) "
            f"GROUP BY player_id", (cy,)).fetchall():
        al[pid] = (ap or 0, g or 0, a or 0)
        if n2:
            am[pid] = (ap2 or 0, g2 or 0, a2 or 0)
    # ② 단일 대회·연도별 — 득점 또는 도움이 있는 줄만(전체의 일부)
    for pid, tid, y, kind, g, a in conn.execute(
            "SELECT s.player_id, s.tournament_id, t.year, t.kind, s.goals, s.assists FROM intl_squad s "
            "JOIN intl_tournaments t ON t.id = s.tournament_id "
            "WHERE t.year < ? AND (s.goals>0 OR s.assists>0)", (cy,)).fetchall():
        g, a = g or 0, a or 0
        k = (pid, y)
        v = yr.get(k)
        yr[k] = (v[0] + g, v[1] + a) if v else (g, a)
        if tid not in oly and (kind or "") not in _INTL_QUAL_KINDS:
            k = (pid, tid)
            v = tn.get(k)
            tn[k] = (v[0] + g, v[1] + a) if v else (g, a)
    # 원래 쿼리(GROUP BY 선수[, 대회·연도])와 같은 키 순서로
    out = {"amatch": dict(sorted(am.items())), "all": dict(sorted(al.items())),
           "tourn": dict(sorted(tn.items())), "year": dict(sorted(yr.items()))}
    _INTL_PAST_BUNDLE["w"] = (stamp, out)
    return out


def _intl_totals(conn, country=None, include_olympic=False):
    """국가대표 통산 (출전, 득점, 도움) — ({선수: 출전}, {선수: 득점}, {선수: 도움}), 내 선수(MY_PLAYER_ID) 포함.
    country: 그 나라 대표로 뛴 기록만(None이면 전 세계 — 선수별로 모든 나라 기록 합산).
    include_olympic: False = A매치(U-23 올림픽 예선·본선 제외), True = 국가대표 모든 경기.
    출전 = 실제로 뛴 경기(intl_squad.appearances — 선발·교체 투입 모두, 명단에만 있고 안 뛴 경기는 0).
    득점·도움 = 대회가 끝날 때 채워지는 대회별 기록. 내 선수도 같은 시점에 맞춰, 그 대회 AI 기록이 채워진(평점 스냅샷이
    된) 대회만 골·도움을 더한다(출전은 바로).
    [속도] 지난해까지 대회 몫은 (나라, 올림픽) 별로 한 번 읽어 두고(오프시즌에 새 기록이 쌓이면 다시), 올해 대회
    몫만 매번 대회 id로 바로 찾아 더한다(intl_squad 기본 키 앞부분)."""
    from competition.olympics import olympic_tournament_ids
    oly = set() if include_olympic else olympic_tournament_ids(conn)
    _oly_sql = f" AND tournament_id NOT IN ({','.join(str(int(i)) for i in sorted(oly))})" if oly else ""
    _c_sql, _c_arg = (" AND country=?", (country,)) if country is not None else ("", ())
    cy = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()
    cy = cy[0] if cy and cy[0] is not None else 10 ** 9
    stamp = _record_stamp(conn)
    key = (country, bool(include_olympic))
    hit = _AMATCH_PAST_CACHE.get(key)
    if hit is not None and hit[0] == stamp:
        past = hit[1]
    elif country is None:   # [2026-11-27 성능] 세계 범위는 한 번 읽은 묶음에서(같은 규칙)
        past = _intl_past_bundle(conn, cy, stamp)["all" if include_olympic else "amatch"]
        _AMATCH_PAST_CACHE[key] = (stamp, past)
    else:
        past = {}
        for pid, a, g, s_ in conn.execute(
                "SELECT player_id, SUM(appearances), SUM(goals), SUM(assists) FROM intl_squad "
                "WHERE appearances>0" + _c_sql + _oly_sql +
                " AND tournament_id IN (SELECT id FROM intl_tournaments WHERE year<?) GROUP BY player_id",
                (*_c_arg, cy)).fetchall():
            past[pid] = (a or 0, g or 0, s_ or 0)
        _AMATCH_PAST_CACHE[key] = (stamp, past)
    caps = {p: v[0] for p, v in past.items()}
    goals = {p: v[1] for p, v in past.items()}
    assists = {p: v[2] for p, v in past.items()}
    cur_t = [r[0] for r in conn.execute("SELECT id FROM intl_tournaments WHERE year>=?", (cy,)).fetchall()
             if r[0] not in oly]
    for k in range(0, len(cur_t), 500):
        part = cur_t[k:k + 500]
        ph = ",".join("?" * len(part))
        for pid, a, g, s_ in conn.execute(
                f"SELECT player_id, SUM(appearances), SUM(goals), SUM(assists) FROM intl_squad "
                f"WHERE tournament_id IN ({ph}) AND appearances>0{_c_sql} GROUP BY player_id",
                (*part, *_c_arg)).fetchall():
            caps[pid] = caps.get(pid, 0) + (a or 0)
            goals[pid] = goals.get(pid, 0) + (g or 0)
            assists[pid] = assists.get(pid, 0) + (s_ or 0)
    try:
        mine = [r for r in _my_intl_record_rows(conn.cursor())
                if (country is None or r["country"] == country) and r["tournament_id"] not in oly and r["appearances"]]
        if mine:
            _tids = sorted({r["tournament_id"] for r in mine})
            snap = set()
            for k in range(0, len(_tids), 500):
                part = _tids[k:k + 500]
                ph = ",".join("?" * len(part))
                snap.update(r[0] for r in conn.execute(
                    f"SELECT DISTINCT tournament_id FROM intl_squad WHERE tournament_id IN ({ph}) AND rating>0", part))
            for r in mine:
                caps[MY_PLAYER_ID] = caps.get(MY_PLAYER_ID, 0) + r["appearances"]
                if r["tournament_id"] in snap:
                    goals[MY_PLAYER_ID] = goals.get(MY_PLAYER_ID, 0) + (r["goals"] or 0)
                    assists[MY_PLAYER_ID] = assists.get(MY_PLAYER_ID, 0) + (r["assists"] or 0)
    except Exception:
        pass
    return caps, goals, assists


# [2026-11-23 신설, 신민용 확정] 기록 표 선수 줄 아래 "활동 기간 | N년" 줄 — 표에 나온 선수만 계산해 행에
# "period"(글자)·"period_years"(연수)를 덧붙인다(순위·값은 그대로).
#   · 국가대표(A매치 표): 최초 소집 연도 ~ 마지막 소집 연도 — 소집 = 대회 최종 명단(intl_squad, 안 뛰어도 소집),
#     후보 탈락은 소집 아님, U-23 올림픽 제외, 중간 공백은 끊지 않는다, 연수 = 끝 - 처음 + 1. 은퇴 선언 연도와 무관.
#   · 클럽(클럽 기록 표): 그 클럽 소속 연도 — 시즌 기록의 팀(시즌 중 이적한 해는 반기 조각으로 양쪽 팀 모두,
#     임대는 임대 간 팀), 지금 그 팀 소속이면 올해까지 "~현재". 떠났다 돌아오면 구간을 나누고 연수는 소속 연도 수.

def _period_text(years, current=False):
    """정렬된 연도 목록 → "2002~2005, 2007~2009"(연속 구간), current면 마지막 구간 끝을 "현재"로."""
    ys = sorted(set(years))
    if not ys:
        return ""
    runs = [[ys[0], ys[0]]]
    for y in ys[1:]:
        if y == runs[-1][1] + 1:
            runs[-1][1] = y
        else:
            runs.append([y, y])
    parts = []
    for i, (a, b) in enumerate(runs):
        last = i == len(runs) - 1
        if last and current:
            parts.append(f"{a}~현재")
        else:
            parts.append(f"{a}~{b}" if a != b else str(a))
    return ", ".join(parts)


def _intl_call_spans(conn, pids, country=None):
    """{선수: (최초 소집 연도, 마지막 소집 연도)} — A매치(U-23 올림픽 제외) 최종 명단 기준. country None = 모든 나라.
    표에 나온 선수만 읽는다(intl_squad 기본 키의 선수 칸 — 선수 검색 통산 줄과 같은 조회)."""
    from competition.olympics import olympic_tournament_ids
    oly = olympic_tournament_ids(conn)
    tyear = {tid: y for tid, y in conn.execute("SELECT id, year FROM intl_tournaments").fetchall()}
    out = {}

    def _add(pid, y):
        if y is None:
            return
        a, b = out.get(pid, (y, y))
        out[pid] = (min(a, y), max(b, y))
    ai = sorted({int(p) for p in pids if p is not None and p != MY_PLAYER_ID})
    _c_sql, _c_arg = (" AND country=?", (country,)) if country is not None else ("", ())
    for k in range(0, len(ai), 200):
        part = ai[k:k + 200]
        ph = ",".join("?" * len(part))
        for pid, tid in conn.execute(f"SELECT player_id, tournament_id FROM intl_squad "
                                     f"WHERE player_id IN ({ph}){_c_sql}", (*part, *_c_arg)).fetchall():
            if tid not in oly:
                _add(pid, tyear.get(tid))
    if MY_PLAYER_ID in pids:
        try:
            for r in _my_intl_record_rows(conn.cursor()):
                if r["tournament_id"] not in oly and (country is None or r["country"] == country):
                    _add(MY_PLAYER_ID, r["year"])
        except Exception:
            pass
    return out


def _attach_intl_periods(conn, lists, country=None):
    """lists = {키: 표 행 목록} — 각 행에 국가대표 활동 기간(period, period_years)을 단다."""
    pids = {r["player_id"] for lst in lists.values() for r in lst}
    if not pids:
        return
    spans = _intl_call_spans(conn, pids, country)
    for lst in lists.values():
        for r in lst:
            s = spans.get(r["player_id"])
            if s:
                r["period"] = f"{s[0]}~{s[1]}" if s[0] != s[1] else str(s[0])
                r["period_years"] = s[1] - s[0] + 1


def _attach_career_periods(conn, lists):
    """[2026-11-27 신설, 신민용 요청: "역대 최다 득점·도움 전체/클럽에도 A매치처럼 커리어 기간"] 각 행에 선수 커리어
    기간(period: "1986~1990" — 현역이면 "1986~현재")·연수(period_years: 시즌 수 — 선수 검색 "경력(년)"과 같은 기준,
    OVR 이력 줄 수)를 단다. AI는 OVR 이력(선수 id 기본 키 앞부분 + 연도 범위 — _annotate_career_span과 같은 조회),
    내 선수는 내 OVR 이력."""
    pids = {r["player_id"] for lst in lists.values() for r in lst}
    if not pids:
        return
    spans = {}
    ai = sorted(p for p in pids if p != MY_PLAYER_ID)
    if ai:
        _yc, _yp = _hist_year_clause(conn)
        for k in range(0, len(ai), 400):
            part = ai[k:k + 400]
            ph = ",".join("?" * len(part))
            for pid, lo, hi, n in conn.execute(
                    f"SELECT player_id, MIN(year), MAX(year), COUNT(*) FROM hist.ai_player_ovr_history "
                    f"WHERE {_yc} AND player_id IN ({ph}) GROUP BY player_id", (*_yp, *part)).fetchall():
                spans[pid] = (lo, hi, n)
    if MY_PLAYER_ID in pids:
        try:
            r = conn.execute("SELECT MIN(year), MAX(year), COUNT(*) FROM my_player_ovr_history").fetchone()
            if r and r[0] is not None:
                spans[MY_PLAYER_ID] = (r[0], r[1], r[2])
        except Exception:
            pass
    for lst in lists.values():
        for r in lst:
            sp = spans.get(r["player_id"])
            if not sp:
                continue
            lo, hi, n = sp
            cur = not r.get("retired")
            r["period"] = f"{lo}~현재" if cur else (f"{lo}~{hi}" if lo != hi else str(lo))
            r["period_years"] = n


def _club_member_years(conn, team_id, pids):
    """{선수: ([소속 연도…], 지금 소속 여부)} — 그 클럽에 소속됐던 해. 지난 시즌까지는 시즌 기록(시즌을 마친 팀 +
    시즌 중 이적생 반기 조각 — 임대는 임대 간 팀으로 저장된다), 올해는 지금 소속이거나 올해 겨울에 이 팀에서 떠났으면."""
    team_id = int(team_id)
    out = {}
    try:
        _r = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()
        cy = _r[0] if _r and _r[0] is not None else None
    except Exception:
        cy = None
    ai = sorted({int(p) for p in pids if p is not None and p != MY_PLAYER_ID})
    for k in range(0, len(ai), 200):
        part = ai[k:k + 200]
        ph = ",".join("?" * len(part))
        for sql in (f"SELECT player_id, year FROM hist.ai_player_season_stats WHERE player_id IN ({ph}) AND team_id=?",
                    f"SELECT player_id, year FROM hist.ai_player_season_team_stats WHERE team_id=? AND player_id IN ({ph})"):
            args = (*part, team_id) if sql.endswith("team_id=?") else (team_id, *part)
            try:
                for pid, y in conn.execute(sql, args).fetchall():
                    out.setdefault(pid, [set(), False])[0].add(y)
            except Exception:
                pass
        for (pid,) in conn.execute(f"SELECT id FROM ai_players WHERE id IN ({ph}) AND team_id=?",
                                   (*part, team_id)).fetchall():
            e = out.setdefault(pid, [set(), False])
            e[1] = True
            if cy is not None:
                e[0].add(cy)
        if cy is not None:
            try:
                for (pid,) in conn.execute(
                        f"SELECT player_id FROM ai_transfer_log WHERE player_id IN ({ph}) AND year=? "
                        f"AND is_mid_season=1 AND from_team_id=?", (*part, cy, team_id)).fetchall():
                    out.setdefault(pid, [set(), False])[0].add(cy)
            except Exception:
                pass
    if MY_PLAYER_ID in pids:
        ys = {y for y, t, _g, _a in _my_league_season_rows(conn) if t == team_id}
        cur = False
        try:
            r = conn.execute("SELECT current_team_id FROM my_player WHERE id=1").fetchone()
            cur = bool(r and r[0] == team_id)
        except Exception:
            pass
        if cur and cy is not None:
            ys.add(cy)
        if ys:
            out[MY_PLAYER_ID] = [ys, cur]
    return {p: (sorted(v[0]), v[1]) for p, v in out.items() if v[0]}


def _attach_club_periods(conn, team_id, lists):
    pids = {r["player_id"] for lst in lists.values() for r in lst}
    if not pids:
        return
    yrs = _club_member_years(conn, team_id, pids)
    for lst in lists.values():
        for r in lst:
            v = yrs.get(r["player_id"])
            if v:
                r["period"] = _period_text(v[0], current=v[1])
                r["period_years"] = len(v[0])


def get_club_tenure_records(team_id, top_n=RECORD_TOP_N):
    """[2026-11-24 신설, 신민용 요청: 구단 기록 "최다 기간"] 그 구단에 가장 오래 소속된 선수 1~10위(같은 연수는 같은
    순위, 10위 동점자까지) — [{rank, player_id, name, value(연수), …, period, period_years}](_record_rank_lists 형식).
    연수·기간은 선수 줄 아래 기간 줄과 같은 규칙(_club_member_years: 시즌 기록의 팀 + 반기 조각, 임대는 임대 간 팀,
    지금 소속이면 올해까지 "~현재"). 시즌 기록 표는 팀으로 찾을 색인이 없어 전체를 훑지 않고, 그 구단에 있었던 선수
    후보만 모아 선수 id로 찾는다 — 후보 = 그 구단 통산 골·도움 장부 선수 ∪ 지금 선수단 ∪ 그 구단에서 은퇴한 선수 ∪
    그 구단에서 다른 팀으로 나간 이적 기록(보관 기록 포함) ∪ 내 선수. 표시 전용(게임 로직 무관)."""
    from records import record_ledger as _RL
    conn = get_conn()
    try:
        tid = int(team_id)
        cand = set()
        try:
            g, a = _RL.scope_totals(conn, _RL.SCOPE_CLUB, str(tid))
            cand |= set(g) | set(a)
        except Exception:
            pass
        cand |= {r[0] for r in conn.execute("SELECT id FROM ai_players WHERE team_id=?", (tid,)).fetchall()}
        _tn = conn.execute("SELECT name FROM teams WHERE id=?", (tid,)).fetchone()
        if _tn:
            try:
                cand |= {r[0] for r in conn.execute(
                    "SELECT id FROM ai_players_retired WHERE last_team_name=? AND last_team_id=?", (_tn[0], tid)).fetchall()}
            except Exception:
                pass
        for _tbl in ("ai_transfer_log", "ai_transfer_log_archive"):
            try:
                cand |= {r[0] for r in conn.execute(
                    f"SELECT DISTINCT player_id FROM {_tbl} WHERE from_team_id=?", (tid,)).fetchall()}
            except Exception:
                pass
        cand.discard(None)
        cand.add(MY_PLAYER_ID)
        yrs = _club_member_years(conn, tid, cand)
        out = _record_rank_rows(conn, {p: len(v[0]) for p, v in yrs.items()}, top_n)
        for r in out:
            v = yrs.get(r["player_id"])
            if v:
                r["period"] = _period_text(v[0], current=v[1])
                r["period_years"] = len(v[0])
        return out
    finally:
        conn.close()


def get_country_amatch_records(country, top_n=RECORD_TOP_N):
    """그 나라 A매치 개인 기록 — {"caps": [...], "goals": [...], "assists": [...]}(_record_rank_lists 형식, value = 값).
    A매치 범위 = 월드컵·대륙컵·지역컵·네이션스컵 본선과 예선·랭킹 평가전, U-23 올림픽(예선·본선)은 뺀다
    (통산 A매치 출전 get_player_total_intl_appearances와 같은 기준). 그 나라 대표로 뛴 기록만 센다(복수 국적 선수의
    다른 나라 기록은 제외). 집계 규칙은 _intl_totals."""
    conn = get_conn()
    try:
        caps, goals, assists = _intl_totals(conn, country, include_olympic=False)
        out = _record_rank_lists(conn, {"caps": caps, "goals": goals, "assists": assists}, top_n)
        _attach_intl_periods(conn, out, country)   # [2026-11-23] 선수 줄 아래 국가대표 활동 기간
        return out
    finally:
        conn.close()


# [2026-11-22 변경, 신민용 승인] 기록 화면(세계·리그·클럽 대항전)과 팀 검색 "클럽 기록"의 AI 선수 통산은 기록 전용
# 통산 장부(hist.record_totals — record_ledger.py)에서 범위 키로 바로 읽는다. 예전엔 화면을 처음 열 때마다 시즌 기록
# 표 전체를 훑었다(40시즌 1~3초). 내 선수 기록은 본 DB에 있어(시즌·경기 기록) 여기서 바로 더한다.

def _record_part_applied(conn, year, part):
    """장부에 그 해 그 부분(리그 'league' / 대회 'comp:<대회>')이 이미 더해졌는지 — 내 선수 기록을 AI와 같은
    시점까지만 더할 때 쓴다."""
    try:
        return conn.execute("SELECT 1 FROM hist.record_applied WHERE year=? AND part=?",
                            (int(year), part)).fetchone() is not None
    except Exception:
        return False


def _my_club_contribs(conn):
    """[2026-11-24 신설] 내 선수 클럽 기록 조각 [(연도, 팀 id, 골, 도움, 부분)] — 부분 'league' 또는 대회 키
    ('cup'·'cl'·'sc'·'cwc'·'lower_cup'·'dsc' — 통산 장부 부분 이름 'comp:<키>'와 같다). 기록 화면의 내 선수 몫은
    전부 이것으로 센다(세계 통산·단일 시즌·클럽 기록·리그 기록).
    AI와 같은 시점까지만 넣는다 — AI 기록은 그 해 리그·대회 기록을 저장하는 순간(43주, 클럽월드컵은 52주 끝) 장부에
    더해진다. 예전엔 내 선수만 ① 올해 대회 기록을 해가 바뀔 때까지 빼고(43~52주에 AI보다 한 시즌 늦었다) ② 올해 리그는
    시즌 끝 기록(my_player_season_stats)이 해가 바뀔 때 쓰여서 역시 빠졌고 ③ 시즌 중 떠난 팀 몫(career_entries)은
    시즌 도중에도 바로 들어갔다(AI는 43주에야 들어감).
      · 지난 해까지: 전부.
      · 올해: 장부에 그 해 그 부분이 더해졌을 때만(_record_part_applied). 올해 리그의 지금 팀 몫은 아직 시즌 끝 기록이
        없으니 지금 시즌 기록(my_player.season_* — 이적하면 0으로 리셋, 리그 경기만)으로 센다.
    대회 기록에 팀이 안 적힌 옛 경기(team 0)는 그 해 시즌을 마친 팀 몫."""
    out = []
    try:
        _r = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()
        cy = _r[0] if _r and _r[0] is not None else 10 ** 9
    except Exception:
        cy = 10 ** 9
    _ok = {}

    def done(y, part):
        if y < cy:
            return True
        k = (y, part)
        if k not in _ok:
            _ok[k] = _record_part_applied(conn, y, part)
        return _ok[k]

    final = {}
    try:
        for y, t, g, a in conn.execute("SELECT year, team_id, goals, assists FROM my_player_season_stats").fetchall():
            final[y] = t
            if done(y, "league"):
                out.append((y, t, g or 0, a or 0, "league"))
    except Exception:
        return out
    cur_tid = None
    try:
        mp = conn.execute("SELECT current_team_id, season_goals, season_assists, season_matches "
                          "FROM my_player WHERE id=1").fetchone()
        if mp is not None:
            cur_tid = mp[0] or None
            if cy not in final and cur_tid and (mp[3] or 0) > 0 and done(cy, "league"):
                out.append((cy, cur_tid, mp[1] or 0, mp[2] or 0, "league"))
            if cy not in final and cur_tid:
                final[cy] = cur_tid
    except Exception:
        pass
    try:
        for y, t, g, a in conn.execute(
                "SELECT end_year, team_id, goals, assists FROM career_entries "
                "WHERE end_year>0 AND team_id>0 AND COALESCE(matches,0)>0").fetchall():
            if y in final and t != final[y] and done(y, "league"):
                out.append((y, t, g or 0, a or 0, "league"))
    except Exception:
        pass
    try:
        for y, td in get_my_club_comp_stats().items():
            for tid, comps in td.items():
                for comp, cs in comps.items():
                    if done(y, f"comp:{comp}"):
                        out.append((y, tid or final.get(y), cs.get("goals") or 0, cs.get("assists") or 0, comp))
    except Exception:
        pass
    return out


def _my_alltime_club_totals(conn):
    """내 선수 클럽 통산 (골, 도움) — 리그(시즌 중 이적 몫 포함) + 국내컵·클럽 대항전·슈퍼컵·클럽월드컵 등(경기 실측).
    AI 장부와 같은 시점까지(_my_club_contribs)."""
    g = a = 0
    for _y, _t, gg, aa, _k in _my_club_contribs(conn):
        g += gg
        a += aa
    return g, a


def _world_top_with_intl(conn, col, intl, mine, top_n):
    """세계 통산 상위(1~top_n위, 동점 포함) 후보와 정확한 값 {선수: 값} — AI 클럽 통산(장부 세계 범위) + 국가대표
    (intl {선수: 값}) + 내 선수(mine). 장부 상위 k명 ∪ 국가대표 상위 k명만 정확히 더한다 — 후보 밖 선수는
    (장부 k번째 값 + 국가대표 k번째 값) 이하라, 10위 값이 그보다 크면 순위가 정확하다. 아니면 k를 4배로(드묾)."""
    import heapq
    from records import record_ledger as _RL
    k = 40
    while True:
        top = _RL.top_world(conn, col, k)
        ckth = top[-1][1] if len(top) >= k else 0
        _itop = heapq.nlargest(k, intl.items(), key=lambda t: t[1])   # [2026-11-27 성능] 전체 정렬 대신
        ikth = _itop[-1][1] if len(intl) >= k else 0
        cand = {p for p, _v in top}
        cand |= {p for p, _v in _itop}
        cand.discard(MY_PLAYER_ID)
        wv = _RL.world_values(conn, cand)
        ci = 0 if col == "goals" else 1
        tot = {p: (wv.get(p, (0, 0))[ci] or 0) + intl.get(p, 0) for p in cand}
        tot[MY_PLAYER_ID] = mine + intl.get(MY_PLAYER_ID, 0)
        vals = [v for v in tot.values() if v > 0]
        tenth = (heapq.nlargest(top_n, vals)[-1] if len(vals) >= top_n else 0)
        if tenth > ckth + ikth or (len(top) < k and len(intl) < k) or k >= 20000:
            return tot
        k *= 4


# [2026-11-27 성능, 신민용 리포트: "기록실·기록 화면 딜레이"] 세계 기록 화면 순위 캐시 — 순위(선수 id·값·연도)만
# 담고 이름·국적·주포·기간은 열 때마다 다시 붙인다(이름을 바꿔도 바로 보인다). 키 = 기록 시점 키(_record_stamp) +
# 올해 국가대표 대회의 치른 경기 수·끝난 대회 수(출전 수는 경기마다, 골·도움은 대회가 끝날 때 바뀐다). 내 선수 클럽
# 기록은 장부와 같은 시점에만 바뀌어(_my_club_contribs) 기록 시점 키에 들어 있다. 세이브를 읽거나 새 판이면 비운다.
_WORLD_REC_CACHE = {}


def _world_rec_key(conn, top_n):
    try:
        cy = _intl_cur_year(conn)
        tids = [r[0] for r in conn.execute("SELECT id FROM intl_tournaments WHERE year>=?", (cy,)).fetchall()]
        done = played = 0
        if tids:
            ph = ",".join(str(int(t)) for t in tids)
            done = conn.execute(f"SELECT COUNT(*) FROM intl_tournaments WHERE id IN ({ph}) AND status='done'").fetchone()[0]
            played = conn.execute(f"SELECT COUNT(*) FROM intl_matches WHERE tournament_id IN ({ph}) "
                                  f"AND home_score>=0").fetchone()[0]
        return (_record_stamp(conn), len(tids), done, played, top_n)
    except Exception:
        return None


def _world_rec_cached(conn, name, top_n, build):
    """build() → {키: [(순위, 선수, 값, 덧붙일 칸)]}(_record_rows_from_picks 입력) — 같은 키면 저장해 둔 순위를 쓴다."""
    key = _world_rec_key(conn, top_n)
    hit = _WORLD_REC_CACHE.get(name)
    if key is not None and hit is not None and hit[0] == key:
        return hit[1]
    picks = build()
    if key is not None and picks is not None:
        _WORLD_REC_CACHE[name] = (key, picks)
    return picks


def get_world_alltime_records(top_n=RECORD_TOP_N):
    """역대 개인상 → 기록 → "세계": 전 세계 역대 순위(1~10위, 같은 값은 같은 순위, 10위 동점자까지).
    {"caps"/"goals"/"assists": A매치 출전·득점·도움(올림픽 제외, 선수별로 모든 나라 대표 기록 합산),
     "all_goals"/"all_assists": 모든 경기 통산 득점·도움(리그·국내컵·클럽 대항전·슈퍼컵·클럽월드컵·국가대표,
     올림픽 포함), [2026-11-27] "club_goals"/"club_assists": 클럽 통산(국가대표 제외)}. 리그·클럽 대회는 시즌이 끝난 기록까지, 국가대표 골·도움은 대회가 끝난 기록까지.
    AI 클럽 통산은 통산 장부의 세계 범위(색인으로 상위만), 국가대표는 _intl_totals(지난해 몫 캐시)."""
    from records import record_ledger as _RL
    conn = get_conn()
    try:
        _RL.wait_idle()

        def build():
            caps, goals, assists = _intl_totals(conn, None, include_olympic=False)
            _c_all, g_all, a_all = _intl_totals(conn, None, include_olympic=True)
            mg, ma = _my_alltime_club_totals(conn)
            tg = _world_top_with_intl(conn, "goals", g_all, mg, top_n)
            ta = _world_top_with_intl(conn, "assists", a_all, ma, top_n)
            # [2026-11-27 신민용 요청] "클럽" 버튼 — 국가대표를 뺀 클럽 통산(리그 + 모든 클럽 대회)
            cg = _world_top_with_intl(conn, "goals", {}, mg, top_n)
            ca = _world_top_with_intl(conn, "assists", {}, ma, top_n)
            return {k: [(r_, pid, v, None) for r_, pid, v in _record_rank_pick(t, top_n)]
                    for k, t in {"caps": caps, "goals": goals, "assists": assists, "all_goals": tg,
                                 "all_assists": ta, "club_goals": cg, "club_assists": ca}.items()}
        out = _record_rows_from_picks(conn, _world_rec_cached(conn, "alltime", top_n, build))
        # [2026-12 삭제, 신민용 요청] 역대 승부차기 성공·선방 표는 기록실 "세계"에서 뺐다 — 승부차기 기록 자체
        # (shootout_totals, 경기 상세 킥 기록)는 그대로 쌓인다.
        # [2026-11-27 신민용 요청] 전체·클럽 표도 선수 줄 아래 커리어 기간(첫 시즌~마지막 시즌, 현역은 "~현재") | 연수
        _attach_career_periods(conn, {k: out[k] for k in ("all_goals", "all_assists", "club_goals", "club_assists")})
        # [2026-11-23] A매치 세 표만 선수 줄 아래 국가대표 활동 기간(모든 나라 대표 소집 합산)
        _attach_intl_periods(conn, {k: out[k] for k in ("caps", "goals", "assists")}, None)
        return out
    finally:
        conn.close()


def get_world_season_records(top_n=RECORD_TOP_N):
    """[2026-11-24 신설, 신민용 요청] 역대 개인상 → 기록 → "세계": 단일 시즌 최다 득점·도움 —
    {"season_goals": [...], "season_assists": [...]}(_record_rank_lists 행 + "year"). 한 줄 = 선수 한 명의 한 시즌이라
    같은 선수가 여러 번 나올 수 있다. 시즌 기록 = 그 해 리그 + 모든 클럽 대회(국내컵·클럽 대항전·슈퍼컵·클럽월드컵·
    하위컵·국내슈퍼컵), A매치·올림픽 등 국가대표는 뺀다. 시즌 중 이적하면 두 팀 기록을 합친다. 시즌이 끝난 기록까지
    (AI는 통산 장부 단일 시즌 범위 — 부분 색인으로 상위만, 내 선수는 _my_club_contribs). 1~top_n위(Dense 표시,
    top_n 자리 동점까지 — _dense_rank_cut), 같은 기록은 이른 시즌이 위."""
    from records import record_ledger as _RL
    conn = get_conn()
    try:
        if not _RL.season_ready(conn):
            # 예전 세이브를 처음 불러온 직후 — 단일 시즌 기록을 뒤에서 한 번 모으는 중. 기다리지 않고 "모으는 중"으로 둔다.
            return {"season_goals": [], "season_assists": [], "pending": True}
        mine = {}
        for y, _t, g, a, _k in _my_club_contribs(conn):
            m = mine.setdefault(y, [0, 0])
            m[0] += g
            m[1] += a
        picks = {}
        for key, col, ci in (("season_goals", "goals", 0), ("season_assists", "assists", 1)):
            my_e = [(MY_PLAYER_ID, y, v[ci]) for y, v in mine.items() if v[ci] > 0]
            ent = _RL.top_season(conn, col, k=top_n) + my_e
            ent.sort(key=lambda e: -e[2])
            if len(ent) >= top_n:   # top_n번째 값과 같은 기록까지 전부(동점) — 그 값 이상을 색인으로 다시 뽑는다
                ent = _RL.top_season(conn, col, min_value=ent[top_n - 1][2]) + my_e
            ent.sort(key=lambda e: (-e[2], e[1], e[0]))
            ranks, n = _dense_rank_cut([e[2] for e in ent], top_n)
            picks[key] = [(r_, pid, v, {"year": y}) for r_, (pid, y, v) in zip(ranks, ent[:n])]
        out = _record_rows_from_picks(conn, picks)
        return _attach_season_teams(conn, out, _world_season_team_of(conn))
    finally:
        conn.close()


def _world_season_team_of(conn):
    """[2026-11-29 신설, 신민용 요청: "단일 시즌 최다 득점·도움에 그 당시 클럽도"] 세계 단일 시즌(클럽·전체) 표의
    팀 칸 — team_of(선수, 연도) → 그 해 뛴 클럽 [팀 id](시즌 중 이적하면 이적 전·후 둘, 반기 순). 국가대표는 넣지 않는다
    (A매치 표는 팀 칸 없음). 내 선수는 _my_club_contribs의 그 해 팀들."""
    my_teams = {}
    for y, t, _g, _a, _k in _my_club_contribs(conn):
        if t:
            lst = my_teams.setdefault(y, [])
            if t not in lst:
                lst.append(t)

    def team_of(p, y):
        if p == MY_PLAYER_ID:
            return my_teams.get(y, [])
        out = []
        for t, _h in _ai_season_team(conn, p, y):
            if t and t not in out:
                out.append(t)
        return out
    return team_of


# ─── [2026-11-27 신설, 신민용 요청] 세계 기록 "전체 | A매치 | 클럽" 단일 시즌 · 리그·클럽 대항전 단일 시즌 ───────────
# 세계 → 단일 시즌 최다 득점·도움에 버튼 세 개:
#   · 클럽  = 예전 그대로(get_world_season_records — 그 해 리그 + 모든 클럽 대회).
#   · A매치 = 대회 하나(본선형 A매치 대회 — 월드컵·대륙컵·지역컵·랭킹 평가전 등) 동안의 기록. 예선(월드컵·대륙컵
#     예선)과 U-23 올림픽(예선·본선)은 뺀다. 기록 칸은 "2002 월드컵"처럼 연도 + 대회명.
#   · 전체  = 그 해 클럽 기록(위 "클럽") + 그 해 국가대표 모든 경기(예선·올림픽 포함 — 세계 "역대 통산 (전체)"와 같은 범위).
# 국가대표 골·도움은 대회가 끝나 채워진 기록까지(_intl_totals와 같은 규칙, 내 선수도 같다).


def _my_intl_rows_done(conn):
    """내 선수 대회별 국가대표 기록(뛴 대회만) — 골·도움은 그 대회 AI 기록이 채워진(평점 스냅샷이 된) 대회만."""
    try:
        mine = [r for r in _my_intl_record_rows(conn.cursor()) if r["appearances"]]
    except Exception:
        return []
    tids = sorted({r["tournament_id"] for r in mine})
    snap = set()
    for k in range(0, len(tids), 500):
        part = tids[k:k + 500]
        ph = ",".join("?" * len(part))
        snap.update(r[0] for r in conn.execute(
            f"SELECT DISTINCT tournament_id FROM intl_squad WHERE tournament_id IN ({ph}) AND rating>0", part))
    out = []
    for r in mine:
        ok = r["tournament_id"] in snap
        out.append(dict(r, goals=(r["goals"] or 0) if ok else 0, assists=(r["assists"] or 0) if ok else 0))
    return out


def _intl_cur_year(conn):
    r = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()
    return r[0] if r and r[0] is not None else 10 ** 9


def _amatch_tournament_values(conn):
    """A매치 단일 대회 기록 — ({(선수, 대회 id): (골, 도움)}, {대회 id: (연도, 종류, 이름)}). 예선·올림픽 제외,
    골·도움이 하나라도 있는 줄만. 지난해까지 대회 몫은 기록 시점 키로 캐시(_intl_totals와 같은 방식)."""
    from competition.olympics import olympic_tournament_ids
    oly = olympic_tournament_ids(conn)
    cy = _intl_cur_year(conn)
    meta = {r[0]: (r[1], r[2] or "", r[3] or "") for r in conn.execute(
        "SELECT id, year, kind, name FROM intl_tournaments").fetchall()
        if r[0] not in oly and (r[2] or "") not in _INTL_QUAL_KINDS}
    stamp = _record_stamp(conn)
    vals = dict(_intl_past_bundle(conn, cy, stamp)["tourn"])   # [2026-11-27 성능] 지난해까지 몫은 묶음에서
    cur = sorted(t for t, m in meta.items() if m[0] >= cy)
    for k in range(0, len(cur), 500):
        part = cur[k:k + 500]
        ph = ",".join("?" * len(part))
        for pid, tid, g, a in conn.execute(
                f"SELECT player_id, tournament_id, SUM(goals), SUM(assists) FROM intl_squad "
                f"WHERE tournament_id IN ({ph}) AND (goals>0 OR assists>0) GROUP BY player_id, tournament_id",
                part).fetchall():
            vals[(pid, tid)] = (g or 0, a or 0)
    for r in _my_intl_rows_done(conn):
        if r["tournament_id"] in meta and (r["goals"] or r["assists"]):
            g0, a0 = vals.get((MY_PLAYER_ID, r["tournament_id"]), (0, 0))
            vals[(MY_PLAYER_ID, r["tournament_id"])] = (g0 + r["goals"], a0 + r["assists"])
    return vals, meta


def _intl_year_values(conn):
    """국가대표 모든 경기(예선·올림픽 포함)의 연도별 기록 {(선수, 연도): (골, 도움)} — 골·도움이 있는 줄만, 내 선수 포함."""
    cy = _intl_cur_year(conn)
    stamp = _record_stamp(conn)
    vals = dict(_intl_past_bundle(conn, cy, stamp)["year"])   # [2026-11-27 성능] 지난해까지 몫은 묶음에서
    cur = [r[0] for r in conn.execute("SELECT id FROM intl_tournaments WHERE year>=?", (cy,)).fetchall()]
    ty = {r[0]: r[1] for r in conn.execute("SELECT id, year FROM intl_tournaments WHERE year>=?", (cy,)).fetchall()}
    for k in range(0, len(cur), 500):
        part = cur[k:k + 500]
        ph = ",".join("?" * len(part))
        for pid, tid, g, a in conn.execute(
                f"SELECT player_id, tournament_id, SUM(goals), SUM(assists) FROM intl_squad "
                f"WHERE tournament_id IN ({ph}) AND (goals>0 OR assists>0) GROUP BY player_id, tournament_id",
                part).fetchall():
            key = (pid, ty[tid])
            g0, a0 = vals.get(key, (0, 0))
            vals[key] = (g0 + (g or 0), a0 + (a or 0))
    for r in _my_intl_rows_done(conn):
        if r["goals"] or r["assists"]:
            key = (MY_PLAYER_ID, r["year"])
            g0, a0 = vals.get(key, (0, 0))
            vals[key] = (g0 + r["goals"], a0 + r["assists"])
    return vals


def _amatch_record_label(year, kind, name):
    """A매치 단일 대회 기록 칸 — "2002 월드컵"처럼 연도 + 대회명(국가 기록과 같은 대회명 규칙)."""
    try:
        nm = _country_result_name({"kind": kind, "year": year, "name": name})
    except Exception:
        nm = name or ""
    nm = (nm or "").strip()
    return nm if nm.startswith(str(year)) else f"{year} {nm}".strip()


def _club_season_exact(conn, pairs):
    """{(선수, 연도): (골, 도움)} — AI 선수 클럽 단일 시즌 값(장부 'S' 범위와 같은 값). 장부에 남아 있으면 장부(끝난 해는
    상위만 남아 있다), 없으면 기록 표(리그 시즌 기록 + 대회별 기록 — 선수·연도 기본 키로 바로 찾는다)."""
    out = {}
    by_y = {}
    for p, y in pairs:
        if p != MY_PLAYER_ID:
            by_y.setdefault(y, []).append(p)
    for y, ps in by_y.items():
        for k in range(0, len(ps), 500):
            part = ps[k:k + 500]
            ph = ",".join("?" * len(part))
            for p, g, a in conn.execute(
                    f"SELECT player_id, goals, assists FROM hist.record_totals WHERE scope='S' AND skey=? "
                    f"AND player_id IN ({ph})", (str(int(y)), *part)).fetchall():
                out[(p, y)] = (g or 0, a or 0)
    for p, y in pairs:
        if p == MY_PLAYER_ID or (p, y) in out:
            continue
        g = a = 0
        r = conn.execute("SELECT goals, assists FROM hist.ai_player_season_stats WHERE player_id=? AND year=?",
                         (p, y)).fetchone()
        if r:
            g, a = r[0] or 0, r[1] or 0
        r = conn.execute("SELECT SUM(goals), SUM(assists) FROM hist.ai_player_season_stats_by_comp "
                         "WHERE player_id=? AND year=?", (p, y)).fetchone()
        if r:
            g, a = g + (r[0] or 0), a + (r[1] or 0)
        out[(p, y)] = (g, a)
    return out


def _season_cut(ent, top_n, extra_fn):
    """[(선수, 정렬 연도, 값, …)] → [(순위, 선수, 값, 덧붙일 칸)] — 값 내림차순, 같은 값은 이른 시즌·선수 id 순,
    표시 순위 Dense·자르기는 top_n 자리 동점까지(_dense_rank_cut)."""
    ent = [e for e in ent if e[2] > 0]
    th = _top_threshold([e[2] for e in ent], top_n)   # [2026-11-27 성능] top_n번째 값 이상만 정렬
    if th is not None:
        ent = [e for e in ent if e[2] >= th]
    ent.sort(key=lambda e: (-e[2], e[1]) + tuple(e[3:]) + (e[0],))
    ranks, n = _dense_rank_cut([e[2] for e in ent], top_n)
    return [(r_, e[0], e[2], extra_fn(e)) for r_, e in zip(ranks, ent[:n])]


def _world_season_all_entries(conn, ci, mine_club, intl_year, top_n):
    """세계 단일 시즌 "전체"(클럽 + 그 해 국가대표) 후보 [(선수, 연도, 정확한 값)] — 정확한 상위 top_n(동점 포함)을 낸다.
    장부 단일 시즌 범위('S')는 끝난 해(마지막 리그 연도보다 앞선 해)마다 상위 SEASON_KEEP위만 남아 있다(record_ledger).
      · 끝난 해: 남은 줄은 값이 정확하고 몇 천 줄뿐이라 전부 읽는다. 지워진 (선수, 연도)의 클럽 값은 그 해
        SEASON_KEEP번째 값 c30 미만(지워졌다 = 그 해 그보다 큰 줄이 SEASON_KEEP개 있다).
      · 남은 해(정리 전): 줄이 다 있다 — 상위 SEASON_KEEP개 + 국가대표 기록이 있는 선수만 기본 키로 찾는다.
    국가대표 기록만 있는 지워진 (선수, 연도)는 상한 = c30 + 국가대표 값. 정확한 값의 top_n번째 값 T보다 상한이 작으면
    순위에 못 들어 건너뛰고, 아니면 그것만 기록 표에서 정확히 찾는다(대개 몇 개 — 예전엔 국가대표 기록 전부를 하나씩
    찾아 40시즌 세이브에서 4초). 클럽 기록만 있는 지워진 줄은 그 해 남은 SEASON_KEEP줄보다 작아 들어올 수 없다."""
    import heapq
    from records import record_ledger as _RL
    keep = _RL.SEASON_KEEP
    col = "goals" if ci == 0 else "assists"
    idx = "idx_record_totals_s_goals" if ci == 0 else "idx_record_totals_s_assists"
    _RL.wait_idle(season=True)
    try:
        _r = conn.execute("SELECT MAX(year) FROM hist.record_applied WHERE part='league'").fetchone()
        ly = int(_r[0]) if _r and _r[0] is not None else None
    except Exception:
        ly = None
    club = {}                      # (선수, 연도) → 정확한 클럽 값
    per_year = {}
    if ly is not None:
        for p, sk, v in conn.execute(f"SELECT player_id, skey, {col} FROM hist.record_totals "
                                     f"WHERE scope='S' AND skey < ?", (str(ly),)).fetchall():
            y = int(sk)
            club[(p, y)] = v or 0
            per_year.setdefault(y, []).append(v or 0)
    c30 = {}
    for y, vs in per_year.items():
        vs = sorted((v for v in vs if v > 0), reverse=True)
        c30[y] = vs[keep - 1] if len(vs) >= keep else 0
    _open_sql = (f"SELECT player_id, CAST(skey AS INTEGER), {col} FROM hist.record_totals INDEXED BY {idx} "
                 f"WHERE scope='S' AND {col} > 0" + (" AND skey >= ?" if ly is not None else "") +
                 f" ORDER BY {col} DESC LIMIT {keep}")
    for p, y, v in conn.execute(_open_sql, ((str(ly),) if ly is not None else ())).fetchall():
        club[(p, y)] = v or 0
    ub = []                        # (상한, 선수, 연도) — 끝난 해에서 지워진 줄
    open_need = {}
    for (p, y), v in intl_year.items():
        if p == MY_PLAYER_ID or v[ci] <= 0 or (p, y) in club:
            continue
        if ly is not None and y < ly:
            ub.append((c30.get(y, 0) + v[ci], p, y))
        else:
            open_need.setdefault(y, []).append(p)
    for y, ps in open_need.items():   # 남은 해 — 줄이 다 있어 없으면 0
        got = {}
        for k in range(0, len(ps), 500):
            part = ps[k:k + 500]
            ph = ",".join("?" * len(part))
            got.update(conn.execute(f"SELECT player_id, {col} FROM hist.record_totals WHERE scope='S' AND skey=? "
                                    f"AND player_id IN ({ph})", (str(int(y)), *part)).fetchall())
        for p in ps:
            club[(p, y)] = got.get(p) or 0
    tot = {key: v + (intl_year.get(key, (0, 0))[ci] or 0) for key, v in club.items()}
    for y in set(mine_club) | {y for (p, y) in intl_year if p == MY_PLAYER_ID}:
        tot[(MY_PLAYER_ID, y)] = mine_club.get(y, (0, 0))[ci] + intl_year.get((MY_PLAYER_ID, y), (0, 0))[ci]

    def _tenth():
        vals = [v for v in tot.values() if v > 0]
        return heapq.nlargest(top_n, vals)[-1] if len(vals) >= top_n else 0

    ub.sort(key=lambda t: -t[0])
    i = 0
    while i < len(ub):
        t = _tenth()
        if ub[i][0] < t:
            break
        batch = [(p, y) for _u, p, y in ub[i:i + 200] if _u >= t]
        i += 200
        ex = _club_season_exact(conn, batch)
        for key in batch:
            tot[key] = (ex.get(key, (0, 0))[ci] or 0) + (intl_year.get(key, (0, 0))[ci] or 0)
    return [(p, y, v) for (p, y), v in tot.items()]


def get_world_season_records_ex(top_n=RECORD_TOP_N):
    """[2026-11-27 신설, 신민용 요청] 세계 단일 시즌 "전체"·"A매치" 표 — {"season_all_goals", "season_all_assists",
    "season_amatch_goals", "season_amatch_assists"}(_record_rank_lists 행 + "year", A매치는 "year_label"도 —
    "2002 월드컵"). "클럽"은 get_world_season_records. 전체 표는 장부 단일 시즌 채우기가 끝나기 전이면 "pending"."""
    from records import record_ledger as _RL
    conn = get_conn()
    try:
        if _RL.season_ready(conn):
            _RL.wait_idle(season=True)
            picks = _world_rec_cached(conn, "season_ex", top_n, lambda: _world_season_ex_picks(conn, top_n))
            out = _record_rows_from_picks(conn, picks)
        else:
            picks = _world_season_ex_picks(conn, top_n)
            out = _record_rows_from_picks(conn, picks)
            out["pending_all"] = True
        # [2026-11-29 신민용 요청] "전체" 표에 그 당시 클럽 — A매치 표는 국적이 곧 팀이라 뺀다.
        _team_of = _world_season_team_of(conn)
        _attach_season_teams(conn, {k: out[k] for k in ("season_all_goals", "season_all_assists") if k in out},
                             _team_of)
        return out
    finally:
        conn.close()


def _world_season_ex_picks(conn, top_n):
    """get_world_season_records_ex의 순위 계산(이름 붙이기 전) — 장부 단일 시즌 채우기 전이면 전체 표는 빈 목록."""
    from records import record_ledger as _RL
    picks = {}
    tv, meta = _amatch_tournament_values(conn)
    for key, ci in (("season_amatch_goals", 0), ("season_amatch_assists", 1)):
        ent = [(p, meta[t][0], v[ci], t) for (p, t), v in tv.items() if t in meta]
        picks[key] = _season_cut(ent, top_n, lambda e: {"year": e[1], "year_label": _amatch_record_label(*meta[e[3]]),
                                                         "_tid": e[3]})   # [2026-12-01] 그 대회 자리
    pending = not _RL.season_ready(conn)
    if pending:
        picks["season_all_goals"] = picks["season_all_assists"] = []
    else:
        mine = {}
        for y, _t, g, a, _k in _my_club_contribs(conn):
            m = mine.setdefault(y, [0, 0])
            m[0] += g
            m[1] += a
        mine = {y: tuple(v) for y, v in mine.items()}
        iy = _intl_year_values(conn)
        for key, ci in (("season_all_goals", 0), ("season_all_assists", 1)):
            ent = _world_season_all_entries(conn, ci, mine, iy, top_n)
            picks[key] = _season_cut(ent, top_n, lambda e: {"year": e[1]})
    return picks


def _team_names(conn, tids):
    tids = sorted({t for t in tids if t})
    out = {}
    for k in range(0, len(tids), 500):
        part = tids[k:k + 500]
        ph = ",".join("?" * len(part))
        out.update({r[0]: r[1] for r in conn.execute(f"SELECT id, name FROM teams WHERE id IN ({ph})", part)})
    return out


def _attach_season_teams(conn, lists, team_of):
    """단일 시즌 표 행에 "team_at"(그 시즌 그 기록을 낸 팀 이름, 둘이면 " / ")을 붙인다. team_of(선수, 연도) → [팀 id]."""
    want = {}
    for rows in lists.values():
        for r in rows:
            k = (r["player_id"], r.get("year"))
            if k not in want:
                want[k] = team_of(*k)
    names = _team_names(conn, [t for ts in want.values() for t in ts])
    for rows in lists.values():
        for r in rows:
            ts = want.get((r["player_id"], r.get("year"))) or []
            r["team_at"] = " / ".join(names.get(t, "?") for t in ts) or "-"
    return lists


def _ai_season_team(conn, p, y):
    """AI 선수의 그 해 [(팀, 조각 반기)] — 시즌 중 이적생은 반기 조각 팀들(반기 순), 아니면 시즌을 마친 팀 하나."""
    try:
        pcs = conn.execute("SELECT team_id, half FROM hist.ai_player_season_team_stats WHERE year=? AND player_id=? "
                           "ORDER BY half", (y, p)).fetchall()
    except Exception:
        pcs = []
    if pcs:
        return [(r[0], r[1]) for r in pcs]
    r = conn.execute("SELECT team_id FROM hist.ai_player_season_stats WHERE player_id=? AND year=?", (p, y)).fetchone()
    return [(r[0], 0)] if r and r[0] else []


def get_league_season_records(country, tier, top_n=RECORD_TOP_N):
    """[2026-11-27 신설, 신민용 요청] 리그 단일 시즌 최다 득점·도움 — {"season_goals", "season_assists"}
    (_record_rank_lists 행 + "year" + "team_at"). 한 줄 = 선수 한 명의 그 리그 한 시즌. 리그 경기만(국내컵·하위컵·
    클럽 대항전·국가대표 제외 — K리그면 코리아컵 제외), 그 시즌에 실제로 뛴 리그·부수 기준(리그 통산 기록과 같은 귀속 —
    시즌 중 같은 리그 안에서 이적하면 두 팀 합산, 다른 리그로 가면 각 리그에 따로). AI는 장부 리그 단일 시즌 범위,
    내 선수는 시즌·팀별 리그 기록. 팀 칸 = 그 시즌 그 리그에서 뛴 팀."""
    from records import record_ledger as _RL
    conn = get_conn()
    try:
        cid = _league_record_country_id(conn, country)
        if cid is None or tier is None:
            return {"season_goals": [], "season_assists": []}
        if not _RL.season2_ready(conn):
            return {"season_goals": [], "season_assists": [], "pending": True}
        tier = int(tier)
        cells = _RL.top_cells(conn, _RL.SCOPE_LSEASON, f"{cid}:{tier}")
        lt = {lid: (c_, t_) for lid, c_, t_ in conn.execute("SELECT id, country_id, tier FROM leagues").fetchall()}
        mine, my_teams = {}, {}
        for y, t, gg, aa, k in _my_club_contribs(conn):
            if k == "league" and lt.get(_team_year_league_id(conn, t, y)) == (cid, tier):
                m = mine.setdefault(y, [0, 0])
                m[0] += gg
                m[1] += aa
                my_teams.setdefault(y, [])
                if t not in my_teams[y]:
                    my_teams[y].append(t)
        picks = {}
        for key, ci in (("season_goals", 0), ("season_assists", 1)):
            ent = [(p, y, (g, a)[ci]) for p, y, g, a in cells]
            ent += [(MY_PLAYER_ID, y, v[ci]) for y, v in mine.items()]
            picks[key] = _season_cut(ent, top_n, lambda e: {"year": e[1]})
        out = _record_rows_from_picks(conn, picks)

        def team_of(p, y):
            if p == MY_PLAYER_ID:
                return my_teams.get(y, [])
            ts = [t for t, _h in _ai_season_team(conn, p, y)]
            inl = [t for t in ts if lt.get(_team_year_league_id(conn, t, y)) == (cid, tier)]
            return inl or ts[-1:]
        return _attach_season_teams(conn, out, team_of)
    finally:
        conn.close()


def get_club_comp_season_records(continent, comp, top_n=RECORD_TOP_N):
    """[2026-11-27 신설, 신민용 요청] 클럽 대항전(대륙 × 챔피언스/유로파/컨퍼런스) 단일 시즌 최다 득점·도움 —
    {"season_goals", "season_assists"}(_record_rank_lists 행 + "year" + "team_at"). 그 대회 경기만, 대회를 뛴 팀 기준
    (클럽 대항전 통산 기록과 같은 귀속 — 시즌 중 이적생은 이적 전 팀). AI는 장부 클럽 대항전 단일 시즌 범위, 내 선수는
    경기 실측(AI 대회 기록이 저장된 해까지)."""
    from records import record_ledger as _RL
    conn = get_conn()
    try:
        if not _RL.season2_ready(conn):
            return {"season_goals": [], "season_assists": [], "pending": True}
        cells = _RL.top_cells(conn, _RL.SCOPE_XSEASON, f"{continent}:{comp}")
        mine, my_teams = {}, {}
        if comp in _RL.CC_KINDS:
            try:
                cy = _intl_cur_year(conn)
                for y, tid, gg, aa in conn.execute(
                        f"SELECT t.year, m.my_team_id, COALESCE(SUM(m.my_goals),0), COALESCE(SUM(m.my_assists),0) "
                        f"FROM {comp}_matches m JOIN {comp}_tournaments t ON m.tournament_id = t.id "
                        f"WHERE m.my_played = 1 AND t.continent = ? GROUP BY t.year, m.my_team_id",
                        (continent,)).fetchall():
                    if y < cy or _record_part_applied(conn, y, "comp:cl"):
                        m = mine.setdefault(y, [0, 0])
                        m[0] += gg
                        m[1] += aa
                        if tid:
                            my_teams.setdefault(y, [])
                            if tid not in my_teams[y]:
                                my_teams[y].append(tid)
            except Exception:
                pass
        picks = {}
        for key, ci in (("season_goals", 0), ("season_assists", 1)):
            ent = [(p, y, (g, a)[ci]) for p, y, g, a in cells]
            ent += [(MY_PLAYER_ID, y, v[ci]) for y, v in mine.items()]
            picks[key] = _season_cut(ent, top_n, lambda e: {"year": e[1]})
        out = _record_rows_from_picks(conn, picks)

        def team_of(p, y):
            if p == MY_PLAYER_ID:
                return my_teams.get(y, [])
            pcs = _ai_season_team(conn, p, y)
            first = [t for t, h in pcs if h == 1]   # 챔스류는 상반기 대회 — 이적생은 이적 전 팀(장부 귀속과 같다)
            return first or [t for t, _h in pcs][-1:]
        return _attach_season_teams(conn, out, team_of)
    finally:
        conn.close()


# [2026-11-27 신설, 신민용 요청: "기록에 국제대회 버튼 — 안에 지금은 월드컵만, 월드컵 최다 출전·득점·도움 + 단일
# 대회 최다 득점·도움"] 본선만(예선 제외). 대회 종류 키 → intl_tournaments.kind.
# [2026-11-27 추가, 신민용 요청: "각각 네이션스 리그들까지 — 내용은 월드컵이랑 같게"] 대륙별 네이션스컵(국가대표
# 대륙컵 — kind='continent', 대회 이름으로 구분)을 하나씩. 유로(EURO)는 세계기록실에서 지역컵 쪽이라 넣지 않는다
# (list_continental_cup_names와 같다). 키 "nc:<대회 이름>".
INTL_CUP_RECORD_KINDS = (("world", "월드컵"),
                         ("nc:유럽 네이션스컵", "유럽 네이션스컵"), ("nc:남북미 대륙컵", "남북미 대륙컵"),
                         ("nc:아시안컵", "아시안컵"), ("nc:아프리카 네이션스컵", "아프리카 네이션스컵"))


def _intl_cup_tournaments(conn, kind):
    """기록 대회 키 → {대회 id: 연도} — "world"(월드컵 본선) 또는 "nc:<이름>"(그 이름의 대륙 네이션스컵 본선)."""
    if kind.startswith("nc:"):
        rows = conn.execute("SELECT id, year FROM intl_tournaments WHERE kind='continent' AND name=?",
                            (kind[3:],)).fetchall()
    else:
        rows = conn.execute("SELECT id, year FROM intl_tournaments WHERE kind=?", (kind,)).fetchall()
    return {r[0]: r[1] for r in rows}


def get_intl_cup_records(kind="world", top_n=RECORD_TOP_N):
    """국가대표 본선 대회(kind — 지금은 'world' 월드컵) 기록 — {"caps", "goals", "assists"}(통산 — 행에 "count" =
    참여 횟수: 최종 명단에 든 대회 수, 안 뛴 대회 포함) + {"season_goals", "season_assists"}(대회 하나 — 행에 "year").
    국적 칸 = 그 대회에서 뛴 나라(통산 표는 마지막으로 뛴 나라). 출전 = 실제로 뛴 경기(교체 포함), 골·도움은 대회가
    끝나 채워진 기록까지(내 선수도 같은 규칙 — _intl_totals). 1~top_n위(Dense 표시, top_n 자리 동점까지)."""
    conn = get_conn()
    try:
        tinfo = _intl_cup_tournaments(conn, kind)
        caps, goals, assists, cnt, last_c = {}, {}, {}, {}, {}
        single = []   # (선수, 연도, 대회, 골, 도움, 나라)
        tids = sorted(tinfo)
        for k in range(0, len(tids), 500):
            part = tids[k:k + 500]
            ph = ",".join("?" * len(part))
            for tid, pid, ctry, ap, g, a in conn.execute(
                    f"SELECT tournament_id, player_id, country, SUM(appearances), SUM(goals), SUM(assists) FROM intl_squad "
                    f"WHERE tournament_id IN ({ph}) GROUP BY tournament_id, player_id", part).fetchall():
                ap, g, a = ap or 0, g or 0, a or 0
                y = tinfo[tid]
                cnt[pid] = cnt.get(pid, 0) + 1
                if ap > 0:
                    caps[pid] = caps.get(pid, 0) + ap
                    goals[pid] = goals.get(pid, 0) + g
                    assists[pid] = assists.get(pid, 0) + a
                if pid not in last_c or y >= last_c[pid][0]:
                    last_c[pid] = (y, ctry or "")
                if g or a:
                    single.append((pid, y, tid, g, a, ctry or ""))
        try:   # 내 선수 — 뽑힌 대회(my_selected)는 참여, 골·도움은 AI 기록이 채워진 대회만
            mine = [r for r in _my_intl_record_rows(conn.cursor()) if r["tournament_id"] in tinfo]
            done = {r["tournament_id"] for r in _my_intl_rows_done(conn)} if mine else set()
            snap_rows = {r["tournament_id"]: r for r in _my_intl_rows_done(conn)} if mine else {}
            for r in mine:
                tid, y = r["tournament_id"], tinfo[r["tournament_id"]]
                cnt[MY_PLAYER_ID] = cnt.get(MY_PLAYER_ID, 0) + 1
                if r["appearances"]:
                    sr = snap_rows.get(tid) if tid in done else None
                    g, a = (sr["goals"], sr["assists"]) if sr else (0, 0)
                    caps[MY_PLAYER_ID] = caps.get(MY_PLAYER_ID, 0) + r["appearances"]
                    goals[MY_PLAYER_ID] = goals.get(MY_PLAYER_ID, 0) + g
                    assists[MY_PLAYER_ID] = assists.get(MY_PLAYER_ID, 0) + a
                    if g or a:
                        single.append((MY_PLAYER_ID, y, tid, g, a, r["country"] or ""))
                if MY_PLAYER_ID not in last_c or y >= last_c[MY_PLAYER_ID][0]:
                    last_c[MY_PLAYER_ID] = (y, r["country"] or "")
        except Exception:
            pass

        def _x(pid):
            d = {"count": cnt.get(pid, 0)}
            if last_c.get(pid, (0, ""))[1]:
                d["nationality"] = last_c[pid][1]
            return d
        picks = {}
        for key, tot in (("caps", caps), ("goals", goals), ("assists", assists)):
            picks[key] = [(r_, pid, v, _x(pid)) for r_, pid, v in _record_rank_pick(tot, top_n)]
        for key, ci in (("season_goals", 3), ("season_assists", 4)):
            ent = [(e[0], e[1], e[ci], e[2], e[5]) for e in single if e[ci] > 0]
            picks[key] = _season_cut(ent, top_n, lambda e: dict({"year": e[1], "_tid": e[3]},   # [2026-12-01] 그 대회 자리
                                                                **({"nationality": e[4]} if e[4] else {})))
        return _record_rows_from_picks(conn, picks)
    finally:
        conn.close()


def get_player_career_totals(player_id):
    """[2026-11-23 신설, 신민용 요청] 선수 검색 상세 "통산" 한 줄 — {"goals", "assists", "caps", "intl_goals",
    "intl_assists"}. 역대 개인상 → 기록 → 세계 표(get_world_alltime_records)와 같은 기준이라 그 표에 나온 선수는
    숫자가 같다:
      · 통산 득점·도움 = 클럽(리그 + 모든 클럽 대회, 시즌이 끝난 기록까지 — AI는 통산 장부 세계 범위, 내 선수는
        _my_alltime_club_totals) + 국가대표 모든 경기(올림픽 포함, 대회가 끝난 기록까지).
      · A매치 출전·득점·도움 = 올림픽 예선·본선 제외, 실제로 뛴 경기(교체 투입 포함), 여러 나라 대표 기록 합산.
    국가대표 집계 규칙은 _intl_totals와 같다(그 선수 줄만 읽는다 — intl_squad 기본 키의 선수 칸으로 찾는다).
    진행 중인 시즌의 클럽 기록은 넣지 않는다."""
    from competition.olympics import olympic_tournament_ids
    out = {"goals": 0, "assists": 0, "caps": 0, "intl_goals": 0, "intl_assists": 0}
    conn = get_conn()
    try:
        oly = olympic_tournament_ids(conn)
        ig_all = ia_all = 0
        if player_id == MY_PLAYER_ID:
            cg, ca = _my_alltime_club_totals(conn)
            try:
                mine = [r for r in _my_intl_record_rows(conn.cursor()) if r["appearances"]]
                if mine:
                    _tids = sorted({r["tournament_id"] for r in mine})
                    snap = set()
                    for k in range(0, len(_tids), 500):
                        part = _tids[k:k + 500]
                        ph = ",".join("?" * len(part))
                        snap.update(r[0] for r in conn.execute(
                            f"SELECT DISTINCT tournament_id FROM intl_squad WHERE tournament_id IN ({ph}) AND rating>0",
                            part))
                    for r in mine:
                        g_ = (r["goals"] or 0) if r["tournament_id"] in snap else 0
                        a_ = (r["assists"] or 0) if r["tournament_id"] in snap else 0
                        ig_all += g_
                        ia_all += a_
                        if r["tournament_id"] not in oly:
                            out["caps"] += r["appearances"]
                            out["intl_goals"] += g_
                            out["intl_assists"] += a_
            except Exception:
                pass
        else:
            from records import record_ledger as _RL
            _RL.wait_idle()
            cg, ca = _RL.world_values(conn, [player_id]).get(player_id, (0, 0))
            cg, ca = cg or 0, ca or 0
            for tid, a_, g_, s_ in conn.execute(
                    "SELECT tournament_id, appearances, goals, assists FROM intl_squad "
                    "WHERE player_id=? AND appearances>0 AND tournament_id IN (SELECT id FROM intl_tournaments)",
                    (player_id,)).fetchall():
                ig_all += g_ or 0
                ia_all += s_ or 0
                if tid not in oly:
                    out["caps"] += a_ or 0
                    out["intl_goals"] += g_ or 0
                    out["intl_assists"] += s_ or 0
        out["goals"] = cg + ig_all
        out["assists"] = ca + ia_all
        return out
    finally:
        conn.close()


def _league_record_country_id(conn, country):
    """리그 기록 대상 나라 id — 리그가 있는 나라만, 병역(군대) 리그는 별도 리그라 대상이 아니다. 없으면 None."""
    try:
        from military_service import is_military_country
        if is_military_country(country):
            return None
    except Exception:
        pass
    r = conn.execute("SELECT cn.id FROM countries cn WHERE cn.name=? AND EXISTS "
                     "(SELECT 1 FROM leagues l WHERE l.country_id=cn.id)", (country,)).fetchone()
    return r[0] if r else None


def get_league_record_countries():
    """리그 기록 국가 칸 직접 입력용 — 리그가 있는 나라 이름 전체(병역 리그 나라 제외), 기본 6개국이 맨 앞."""
    conn = get_conn()
    try:
        names = [r[0] for r in conn.execute(
            "SELECT cn.name FROM countries cn WHERE EXISTS (SELECT 1 FROM leagues l WHERE l.country_id=cn.id) "
            "ORDER BY cn.name").fetchall()]
    finally:
        conn.close()
    try:
        from military_service import is_military_country
        names = [n for n in names if not is_military_country(n)]
    except Exception:
        pass
    head = [n for n in LEAGUE_RECORD_DEFAULT_COUNTRIES if n in names]
    return head + [n for n in names if n not in head]


def get_league_record_tiers(country):
    """그 나라 리그 부수 목록 [(부수, 리그 이름 묶음)] — 같은 부수에 리그가 여럿이면 이름을 " / "로 묶는다."""
    conn = get_conn()
    try:
        cid = _league_record_country_id(conn, country)
        if cid is None:
            return []
        by = {}
        for name, tier in conn.execute("SELECT name, tier FROM leagues WHERE country_id=? ORDER BY tier, id",
                                       (cid,)).fetchall():
            by.setdefault(tier, []).append(name)
        return [(t, " / ".join(by[t])) for t in sorted(by)]
    finally:
        conn.close()


def _my_league_season_rows(conn):
    """내 선수의 시즌·팀별 리그 기록 [(연도, 팀 id, 골, 도움)] — 시즌을 마친 팀은 my_player_season_stats, 시즌 중에
    떠난 팀은 커리어 기록(career_entries — 떠나는 순간 그 시즌 그 팀 몫을 닫아 둔다, 시즌 끝 팀 행은 같은 시즌 행이라
    빼서 두 번 세지 않는다 — game_engine._season_league_splits와 같은 규칙)."""
    out = []
    final_team = {}
    try:
        for y, t, g, a in conn.execute("SELECT year, team_id, goals, assists FROM my_player_season_stats").fetchall():
            out.append((y, t, g or 0, a or 0))
            final_team[y] = t
    except Exception:
        return out
    try:
        for y, t, g, a in conn.execute(
                "SELECT end_year, team_id, goals, assists FROM career_entries "
                "WHERE end_year>0 AND team_id>0 AND COALESCE(matches,0)>0").fetchall():
            if y in final_team and t != final_team[y]:
                out.append((y, t, g or 0, a or 0))
    except Exception:
        pass
    return out


def _team_year_league_id(conn, team_id, year):
    """그 팀이 그 해 실제로 경기한 리그 id(보관 순위표 → 경기 결과 → 보관 경기 결과 순) — 내 선수 기록용(몇 줄)."""
    try:
        r = conn.execute("SELECT league_id FROM league_season_standings WHERE team_id=? AND year=? LIMIT 1",
                         (team_id, year)).fetchone()
        if r and r[0] is not None:
            return r[0]
    except Exception:
        pass
    for tbl in ("match_results", "match_results_archive"):
        try:
            r = conn.execute(f"SELECT league_id FROM {tbl} WHERE year=? AND (home_team_id=? OR away_team_id=?) LIMIT 1",
                             (year, team_id, team_id)).fetchone()
        except Exception:
            r = None
        if r and r[0] is not None:
            return r[0]
    return None


def get_league_player_records(country, tier, top_n=RECORD_TOP_N):
    """그 나라 tier부 리그 통산 최다 득점·도움 — {"goals": [...], "assists": [...]}(_record_rank_lists 형식).
    기록은 그 시즌에 실제로 뛴 리그에 귀속된다(지금 소속·지금 리그로 다시 나누지 않는다). 시즌 중 이적한 선수는
    팀별로 나뉜 기록으로 뛴 팀의 리그에 각각 넣는다. 리그 경기만(국내컵·클럽 대항전·국가대표 제외), 시즌이 끝나
    기록이 확정된 시즌까지. AI 선수는 통산 장부의 리그 범위('나라id:부수')를 바로 읽고, 내 선수는 시즌·팀별 기록
    (_my_league_season_rows)을 그 팀이 그 해 뛴 리그로 나눠 더한다. 나라가 리그 기록 대상이 아니면(리그 없음·병역
    리그) 빈 결과."""
    from records import record_ledger as _RL
    conn = get_conn()
    try:
        cid = _league_record_country_id(conn, country)
        if cid is None:
            return {"goals": [], "assists": []}
        g, a = _RL.scope_totals(conn, _RL.SCOPE_LEAGUE, f"{cid}:{tier}")
        lt = {lid: (c_, t_) for lid, c_, t_ in conn.execute("SELECT id, country_id, tier FROM leagues").fetchall()}
        mg = ma = 0
        for y, t, gg, aa, _k in _my_club_contribs(conn):   # [2026-11-24] AI 장부와 같은 시점까지
            if _k == "league" and lt.get(_team_year_league_id(conn, t, y)) == (cid, tier):
                mg += gg
                ma += aa
        if mg:
            g[MY_PLAYER_ID] = mg
        if ma:
            a[MY_PLAYER_ID] = ma
        return _record_rank_lists(conn, {"goals": g, "assists": a}, top_n)
    finally:
        conn.close()


# [2026-11-22 신설, 신민용 요청: "역대 개인상 기록에 클럽 대항전 — 챔스·유로파·컨퍼런스, 대륙·대회 필터 두 개,
# 득점왕·도움왕 1~10위"] 역대 개인상 → 기록 → "클럽 대항전". 대륙 하나 × 대회 하나의 통산 최다 득점·도움.
CLUB_COMP_RECORD_CONTINENTS = ("유럽", "아시아", "아프리카", "남미", "북미")
CLUB_COMP_RECORD_KINDS = (("cl", "챔피언스"), ("el", "유로파"), ("ecl", "컨퍼런스"))


def get_club_comp_player_records(continent, comp, top_n=RECORD_TOP_N):
    """continent(대륙) comp('cl' 챔피언스 / 'el' 유로파 / 'ecl' 컨퍼런스) 통산 최다 득점·도움 —
    {"goals": [...], "assists": [...]}(_record_rank_lists 형식, 1~10위·같은 값은 같은 순위·10위 동점자까지).
    그 대회 경기만(리그·국내컵·국가대표 제외), 대회가 끝나 시즌 기록이 저장된 해까지. AI 선수는 통산 장부의
    클럽 대항전 범위('대륙:대회' — 대회를 뛴 팀 기준, 시즌 중 이적생은 이적 전 팀), 내 선수는 경기 실측
    (my_played 경기의 골·도움, AI 대회 기록이 저장된 해까지)."""
    from records import record_ledger as _RL
    conn = get_conn()
    try:
        g, a = _RL.scope_totals(conn, _RL.SCOPE_CC, f"{continent}:{comp}")
        if comp in _RL.CC_KINDS:
            try:
                _r = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()
                cy = _r[0] if _r and _r[0] is not None else 10 ** 9
                mg = ma = 0
                for y, gg, aa in conn.execute(
                        f"SELECT t.year, COALESCE(SUM(m.my_goals),0), COALESCE(SUM(m.my_assists),0) "
                        f"FROM {comp}_matches m JOIN {comp}_tournaments t ON m.tournament_id = t.id "
                        f"WHERE m.my_played = 1 AND t.continent = ? GROUP BY t.year", (continent,)).fetchall():
                    if y < cy or _record_part_applied(conn, y, "comp:cl"):
                        mg += gg
                        ma += aa
                if mg:
                    g[MY_PLAYER_ID] = mg
                if ma:
                    a[MY_PLAYER_ID] = ma
            except Exception:
                pass
        return _record_rank_lists(conn, {"goals": g, "assists": a}, top_n)
    finally:
        conn.close()


# [2026-11-22 신설, 신민용 요청: "팀 검색 → ㅁㅁ 역대 기록 줄 오른쪽 '클럽 기록' — 그 클럽 최다 득점·도움 1~10위,
# 구단 올해의 선수 2회 이상"] 득점·도움 = 그 팀에서 뛴 모든 클럽 공식전(리그·국내컵·클럽 대항전·슈퍼컵·
# 클럽월드컵·하위컵·국내슈퍼컵), 국가대표 제외.
CLUB_POTY_MIN_WINS = 2


def _my_club_team_totals(conn, team_id):
    """내 선수가 그 팀에서 쌓은 클럽 통산 (골, 도움) — 리그(시즌·팀별) + 클럽 대회(경기 실측, 팀이 안 적힌 옛
    경기는 그 해 시즌을 마친 팀 몫 — get_my_club_comp_stats 규칙), 대회는 시즌이 끝난 해까지(세계 통산과 같다)."""
    g = a = 0
    for _y, t, gg, aa, _k in _my_club_contribs(conn):   # [2026-11-24] AI 장부와 같은 시점까지
        if t == team_id:
            g += gg
            a += aa
    return g, a


def get_club_player_records(team_id, top_n=RECORD_TOP_N):
    """그 클럽 통산 최다 득점·도움 — {"goals": [...], "assists": [...]}(_record_rank_lists 형식). AI 선수는 통산
    장부의 클럽 범위(시즌 중 이적생은 리그는 팀별 조각, 상반기 대회(클럽 대항전·국내슈퍼컵)는 이적 전 팀),
    내 선수는 _my_club_team_totals."""
    from records import record_ledger as _RL
    conn = get_conn()
    try:
        g, a = _RL.scope_totals(conn, _RL.SCOPE_CLUB, str(int(team_id)))
        mg, ma = _my_club_team_totals(conn, int(team_id))
        if mg:
            g[MY_PLAYER_ID] = mg
        if ma:
            a[MY_PLAYER_ID] = ma
        out = _record_rank_lists(conn, {"goals": g, "assists": a}, top_n)
        _attach_club_periods(conn, team_id, out)   # [2026-11-23] 선수 줄 아래 이 클럽 소속 기간
        return out
    finally:
        conn.close()


def _club_season_values(conn, team_id, pids, league_out=None):
    """[2026-11-24] {(선수, 연도): [골, 도움]} — AI 선수 pids가 그 클럽에서 쌓은 시즌별 기록(모든 클럽 공식전).
    통산 장부 클럽 범위('C')와 같은 귀속 규칙(record_ledger.compute_from_hist):
      · 리그: 그 해 반기 조각(hist.ai_player_season_team_stats)이 있는 선수는 조각의 팀, 없으면 시즌을 마친 팀.
      · 대회: 상반기 대회(클럽 대항전·국내슈퍼컵 — record_ledger.FIRST_HALF_COMPS)는 이적 전 팀(반기 1 조각),
        나머지 대회는 시즌을 마친 팀.
    그래서 선수별로 연도를 다 더하면 장부의 그 클럽 통산과 같다. 선수 id로만 찾는다(기본 키 앞부분)."""
    from records import record_ledger as _RL
    team_id = int(team_id)
    fh = set(_RL.FIRST_HALF_COMPS)
    out = {}
    ai = sorted({int(p) for p in pids if p is not None and p != MY_PLAYER_ID})
    # [2026-11-27 성능] 반기 조각 표는 기본 키가 (연도, 선수, 팀)이라 "선수 IN (…)"이 500명마다 표 전체 읽기였다.
    # 이 팀 조각만 팀 색인(idx_apsts_team_year)으로 한 번 읽는다 — 결과는 같다: 이 팀 몫 리그 기록은 이 팀 조각뿐이고,
    # 조각이 있는 (선수, 연도)의 상반기 팀은 이 팀 상반기 조각이면 이 팀, 이 팀 하반기 조각이면 다른 팀(한 해 두 조각).
    _OTHER = object()
    team_pcs = {}
    for pid, y, hf, g, a in conn.execute(
            "SELECT player_id, year, half, COALESCE(goals,0), COALESCE(assists,0) "
            "FROM hist.ai_player_season_team_stats WHERE team_id=?", (team_id,)).fetchall():
        team_pcs.setdefault(pid, []).append((y, hf, g, a))
    for k in range(0, len(ai), 500):
        part = ai[k:k + 500]
        ph = ",".join("?" * len(part))
        final, half1, pieced = {}, {}, set()
        for pid, y, t, g, a in conn.execute(
                f"SELECT player_id, year, team_id, COALESCE(goals,0), COALESCE(assists,0) "
                f"FROM hist.ai_player_season_stats WHERE player_id IN ({ph})", part).fetchall():
            final[(pid, y)] = (t, g, a)
        for pid in part:
            for y, hf, g, a in team_pcs.get(pid, ()):
                pieced.add((pid, y))
                if hf == 1:
                    half1[(pid, y)] = team_id
                elif (pid, y) not in half1:
                    half1[(pid, y)] = _OTHER
                v = out.setdefault((pid, y), [0, 0])
                v[0] += g
                v[1] += a
                if league_out is not None and (g or a):   # [2026-11-27] 리그 몫만 따로(구단 기록 "리그" 버튼)
                    lv = league_out.setdefault((pid, y), [0, 0])
                    lv[0] += g
                    lv[1] += a
        for key, (t, g, a) in final.items():
            if key not in pieced and t == team_id:
                v = out.setdefault(key, [0, 0])
                v[0] += g
                v[1] += a
                if league_out is not None and (g or a):
                    lv = league_out.setdefault(key, [0, 0])
                    lv[0] += g
                    lv[1] += a
        for pid, y, comp, g, a in conn.execute(
                f"SELECT player_id, year, competition, COALESCE(goals,0), COALESCE(assists,0) "
                f"FROM hist.ai_player_season_stats_by_comp WHERE player_id IN ({ph})", part).fetchall():
            if not g and not a:
                continue
            ft = final.get((pid, y), (None, 0, 0))[0]
            t = half1.get((pid, y), ft) if comp in fh else ft
            if t == team_id:
                v = out.setdefault((pid, y), [0, 0])
                v[0] += g
                v[1] += a
    return out


def get_club_season_records(team_id, top_n=RECORD_TOP_N):
    """[2026-11-24 신설, 신민용 요청] 구단 기록 → 단일 시즌 최다 득점·도움 — {"season_goals": [...], "season_assists": [...]}
    (_record_rank_lists 행 + "year"). 한 줄 = 선수 한 명의 그 클럽 한 시즌(같은 선수가 여러 번 나올 수 있다).
    값 = 그 시즌 그 클럽 소속으로 뛴 모든 클럽 공식전(리그·국내컵·클럽 대항전·슈퍼컵·클럽월드컵·하위컵·국내슈퍼컵),
    국가대표 제외. 시즌 중 이적하면 그 클럽에서 뛴 몫만(_club_season_values — 구단 최다 득점·도움과 같은 귀속 규칙).
    시즌이 끝난 기록까지. 후보 = 그 클럽 통산 장부에 골·도움이 있는 선수(그 클럽에서 한 골·도움이라도 있어야 값이
    생긴다) — 시즌 기록 표는 팀으로 찾을 색인이 없어 그 선수들만 선수 id로 찾는다. 내 선수는 _my_club_contribs.
    1~top_n위(Dense 표시, top_n 자리 동점까지), 같은 기록은 이른 시즌이 위."""
    from records import record_ledger as _RL
    conn = get_conn()
    try:
        tid = int(team_id)
        g, a = _RL.scope_totals(conn, _RL.SCOPE_CLUB, str(tid))
        lvals = {}   # [2026-11-27 신민용 요청] "리그" 버튼 — 그 시즌 그 클럽 소속 리그 경기 골·도움만
        vals = _club_season_values(conn, tid, set(g) | set(a), league_out=lvals)
        for y, t, gg, aa, _k in _my_club_contribs(conn):
            if t == tid and (gg or aa):
                v = vals.setdefault((MY_PLAYER_ID, y), [0, 0])
                v[0] += gg
                v[1] += aa
                if _k == "league":
                    lv = lvals.setdefault((MY_PLAYER_ID, y), [0, 0])
                    lv[0] += gg
                    lv[1] += aa
        picks = {}
        for key, ci, src in (("season_goals", 0, vals), ("season_assists", 1, vals),
                             ("season_league_goals", 0, lvals), ("season_league_assists", 1, lvals)):
            ent = sorted(((pid, y, v[ci]) for (pid, y), v in src.items() if v[ci] > 0),
                         key=lambda e: (-e[2], e[1], e[0]))
            ranks, n = _dense_rank_cut([e[2] for e in ent], top_n)
            picks[key] = [(r_, pid, v, {"year": y}) for r_, (pid, y, v) in zip(ranks, ent[:n])]
        return _record_rows_from_picks(conn, picks)
    finally:
        conn.close()


def _club_poty_wins(conn, team_id):
    """그 클럽 "구단 올해의 선수" 수상 전부 [(연도, 선수 id, 그 시즌 포지션)] — 연도 오름차순. 팀이 해마다 뛴 리그로 그 해 그
    리그 개인상만 색인으로 찾는다(get_club_poty_multi_winners 설명 참고 — [2026-12-16] 연도별 표와 같이 쓰려고 분리)."""
    lg = {lid: (cn, t_) for lid, cn, t_ in conn.execute(
        "SELECT l.id, cn.name, l.tier FROM leagues l JOIN countries cn ON cn.id = l.country_id").fetchall()}
    seasons = {}
    try:
        for y, lid in conn.execute("SELECT year, league_id FROM league_season_standings WHERE team_id=?",
                                   (team_id,)).fetchall():
            seasons.setdefault(y, lid)
    except Exception:
        pass
    out = []
    for y in sorted(seasons):
        key = lg.get(seasons[y])
        if key is None:
            continue
        for pid, pos in conn.execute(
                """SELECT DISTINCT player_id, position FROM hist.season_individual_awards
                   WHERE category='league' AND year=? AND league_country=? AND league_tier=?
                     AND award_kind='구단 올해의 선수' AND team_id=? AND player_id IS NOT NULL""",
                (y, key[0], key[1], team_id)).fetchall():
            out.append((y, pid, pos))
    return out


def get_club_poty_by_year(team_id):
    """[2026-12-16 신설, 신민용 요청: "구단 기록에 역대 구단 올해의 선수 — 시작 연도부터 연도 | 선수 | 국적 | 포지션"]
    게임 시작 연도 ~ 마지막으로 시상한 시즌까지 해마다 한 줄(오름차순). 포지션은 수상한 그 시즌 포지션(기록이 없으면
    주포). 그 해 수상 기록이 없으면 player_id None인 줄. 시상 기록이 하나도 없으면 [].
    반환 [{year, player_id, name, nationality, position, team_name, retired}]."""
    from constants import ai_player_code
    from database import get_game_start_year
    conn = get_conn()
    try:
        wins = _club_poty_wins(conn, int(team_id))
        if not wins:
            return []
        by = {}
        for y, pid, pos in wins:
            by.setdefault(y, (pid, pos))
        pids = {pid for pid, _p in by.values()}
        briefs = _award_player_briefs(conn, pids)
        ai = [p for p in pids if p != MY_PLAYER_ID]
        active = set()
        for k in range(0, len(ai), 500):
            part = ai[k:k + 500]
            active.update(r[0] for r in conn.execute(
                f"SELECT id FROM ai_players WHERE id IN ({','.join('?' * len(part))})", part))
        out = []
        for y in range(min(int(get_game_start_year()), min(by)), max(by) + 1):
            if y not in by:
                out.append({"year": y, "player_id": None, "name": "-", "nationality": "", "position": "",
                            "team_name": "", "retired": False})
                continue
            pid, pos = by[y]
            d = briefs.get(pid) or {}
            mine = pid == MY_PLAYER_ID
            out.append({"year": y, "player_id": pid,
                        "name": (d.get("name") or "나") if mine else (d.get("custom_name") or ai_player_code(pid)),
                        "nationality": d.get("nationality") or "", "position": pos or d.get("position") or "",
                        "team_name": d.get("team_name") or "",
                        "retired": bool(d.get("is_retired")) if mine else pid not in active})
        return out
    finally:
        conn.close()


def get_club_poty_multi_winners(team_id, min_wins=CLUB_POTY_MIN_WINS, top_n=None):
    """그 클럽 "구단 올해의 선수"를 min_wins회 이상 받은 선수 — 많이 받은 순(같은 횟수는 공동 순위, 그 횟수에 먼저
    도달한 선수가 위 — get_award_multi_winners와 같은 규칙, [2026-11-23] 표시는 Dense, 줄은 예전처럼 전원(top_n None)). 구단 올해의 선수는 리그 개인상으로 저장된다
    (category='league', 그 해 그 리그 나라·부수, team_id = 그 팀). 팀이 해마다 뛴 리그(보관 순위표, 팀 색인)로
    그 해 그 리그 개인상만 색인으로 찾는다 — 개인상 표 전체를 훑지 않는다.
    반환 [{rank, player_id, name, wins, years, nationality, nat_flag, position, team_name, retired}]."""
    conn = get_conn()
    try:
        team_id = int(team_id)
        years_by = {}
        for y, pid, _pos in _club_poty_wins(conn, team_id):
            if y not in years_by.setdefault(pid, []):
                years_by[pid].append(y)
        out = _multi_winner_rows(conn, years_by, min_wins, top_n)
        _attach_club_periods(conn, team_id, {0: out})   # [2026-11-23] 선수 줄 아래 이 클럽 소속 기간(득점·도움 표와 같은 규칙)
        return out
    finally:
        conn.close()



# [2026-09 신설, 신민용 요청: "선수 검색에서 연도를 눌렀을 때 그 아래에
# 한 줄을 더 만들고 거기에 받은 상들을 적는거 어때?"] 선수 검색 탭의
# "연도별 기록"에서 연도를 펼치면(ui.world_browser_window._on_player_
# team_year_clicked) 그 해 리그/컵/CL 스탯 요약 행이 이미 뜨는데,
# 그 해 이 선수가 실제로 받은 개인상(발롱도르/푸스카스/리그·클럽대항전·
# 국제대회 MVP·득점왕·베스트11 등)은 안 뜨고 있었다 — season_individual_
# awards를 player_id 기준으로 한 번에 다 읽어 연도별로 묶어둔다(연도마다
# 따로 쿼리하지 않고 이 선수의 전체 수상 이력을 한 번의 쿼리로 캐싱 —
# _populate_player_team_box가 이미 연도 목록을 한 번에 순회하는 구조라
# 여기서도 한 번만 조회하는 게 자연스럽다).
# [2026-09 신설] game_engine._save_club_comp_award_rows가 월드컵 골든볼을
# rank=1/2/3(골든볼/실버볼/브론즈볼)까지 저장하지만, award_kind/award_type
# 문자열 자체는 세 순위 모두 "골든볼"로 통일해서 저장한다(스키마·기존
# 조회 하위호환 목적 — 자세한 설계 이유는 game_engine._save_club_comp_
# award_rows 주석 참고). 그래서 이 순위→실제 명칭 매핑을 world_browser
# (데이터 레이어)에 단일 소스로 두고, get_player_awards_by_year(이 함수)와
# ui/world_browser_window.py의 "역대 개인상" 표시 둘 다 이걸 그대로
# 가져다 쓴다 — 하나만 고치면 두 곳 다 항상 일치.
WC_BALL_RANK_LABEL = {1: "골든볼", 2: "실버볼", 3: "브론즈볼"}

# [2026-09 신설, 신민용 요청: "발롱 30인/야신 10인/푸스카스 10인 안에 들기만
# 해도 상 이름을 각 색으로, 그 해 연도색도 발롱 > 야신 > 푸스카스 우선순위로
# 바꿔줘 — 발롱 빨강, 야신 #00A86B 에메랄드 그린, 푸스카스 #2196F3 선명한
# 블루, 평소 연도는 금색"] 세계상 3종의 award_kind → (우선순위, 표시색).
# 우선순위 숫자가 작을수록 먼저 표시되고 연도색도 이긴다. 2009년 이전
# 푸스카스상은 "올해의 최고의 골"로 저장되므로 같은 등급으로 묶는다.
# 색 상수를 여기(데이터 레이어) 한 곳에만 두고 UI는 참조만 한다 —
# WC_BALL_RANK_LABEL과 같은 "단일 소스" 원칙.
WORLD_AWARD_STYLE = {
    "발롱도르": (0, "#ff5555"),
    "야신상": (1, "#00A86B"),
    "FIFA 푸스카스상": (2, "#2196F3"),
    "올해의 최고의 골": (2, "#2196F3"),
}
# [2026-09 신설, 신민용 요청: "상을 여러 개 받았을 때 발롱-야신-푸스카스
# 이후 국제대회 상들 - 클럽 대항전 상들 - 컵 대회 상들 - 리그 상들 순서로"]
# season_individual_awards.category → 표시 순서. cup(1부 국내컵) 다음에
# lower_cup(하부리그 컵)을 둔다(둘 다 "컵 대회"). 표에 없는 카테고리가
# 새로 생기면 맨 뒤로 보낸다(표시가 사라지진 않게).
# [2026-10-31 변경, 신민용 요청: "세계상 → 국제대회상 → 클럽 대항전상 → 리그상 → 컵상"]
# 리그상을 컵상 앞으로 옮겼다(예전: 세계 → 국제 → 클럽 → 컵 → 리그).
AWARD_CATEGORY_ORDER = {"world": 0, "intl": 1, "club": 2, "league": 3, "cup": 4, "lower_cup": 5, "carabao": 6}
# [2026-10-31 신설, 같은 요청: "세계상이 끝나면 줄을 바꿔 아래에 국제대회상"] 선수 검색 연도
# 상세 "🏆 상" 칸의 줄 번호 — 같은 번호끼리 한 줄, 번호가 바뀌면 줄바꿈. 1부 컵(cup)과
# 하부리그 컵(lower_cup)은 둘 다 "컵상"이라 같은 줄. 표에 없는 카테고리는 맨 아래 줄.
AWARD_CATEGORY_LINE = {"world": 0, "intl": 1, "club": 2, "league": 3, "cup": 4, "lower_cup": 4,
                       "carabao": 4}   # [2026-12-14] 카라바오컵 개인상도 같은 "컵상" 줄


def _goal_desc_map(conn, gids, with_shot=True):
    """[2026-10 신설, 신민용 요청: "푸스카스상·올해의 골이 내 선수와 달리 간단하게만 뜬다 — 어떤
    팀이랑 했을 때인지, 리그 올해의 골은 어떤 골인지도 떠야 한다"] goal_event_id → "12주차 ·
    오버헤드킥, 초장거리 · vs 아스널" 형태의 설명. 내 선수 상세(game_engine._goal_detail_text)와
    같은 정보(언제·어떤 슛·상대)를 짧게 담는다. 주차·상대가 없는 옛 AI 대표골은 있는 정보만.
    with_shot=False면 슛 설명을 빼고 주차·상대만(표에 슛 설명 칸이 따로 있을 때)."""
    out = {}
    gids = [g for g in dict.fromkeys(gids) if g is not None]
    if not gids:
        return out
    from game_engine import _goal_shot_desc
    for i in range(0, len(gids), 500):
        part = gids[i:i + 500]
        for g in conn.execute(
                f"""SELECT ge.id, ge.week, ge.shot_type, ge.goal_features, ge.opponent_team_id,
                           ot.name AS opp_name
                    FROM goal_events ge LEFT JOIN teams ot ON ot.id = ge.opponent_team_id
                    WHERE ge.id IN ({','.join('?' * len(part))})""", part).fetchall():
            bits = []
            if g["week"]:
                bits.append(f"{g['week']}주차")
            if with_shot:
                sd = _goal_shot_desc(g)
                if sd:
                    bits.append(sd)
            if g["opp_name"]:
                bits.append(f"vs {g['opp_name']}")
            out[g["id"]] = " · ".join(bits)
    return out


def _award_label_with_goal(r, goal_map):
    """_award_row_label + 골 상(올해의 골·푸스카스)이면 "(주차 · 슛 · vs 상대)"를 덧붙인다."""
    label = _award_row_label(r)
    gid = r["goal_event_id"] if "goal_event_id" in r.keys() else None
    desc = goal_map.get(gid) if gid is not None else None
    return f"{label} ({desc})" if desc else label


def _award_row_label(r):
    """season_individual_awards 한 행 → 화면 표시용 라벨.
    [2026-09 분리] get_player_awards_with_year_highlight와 get_player_award_
    groups_by_year가 같은 라벨을 쓰도록 공용화했다 — 한쪽만 고쳐서 두 화면의
    상 이름이 갈라지는 일을 막는다. 분리 전 로직 그대로다."""
    kind = r["award_kind"] or r["award_type"]
    if kind == "게르트 뮐러상":   # [2026-10-30] 공동 순위(gerd_muller_goals.rank) — 저장 rank는 표시 순서일 뿐
        _jr, _tied = _gerd_muller_joint_rank(r["year"], r["player_id"] if "player_id" in r.keys() else None,
                                             r["rank"])
        return f"{r['award_type']} {'공동 ' if _tied else ''}{_jr}위"
    if kind in ("발롱도르", "야신상", "FIFA 푸스카스상", "올해의 최고의 골", "골든보이", "코파 트로피", "게르트 뮐러상"):
        return f"{r['award_type']} {r['rank']}위"
    if kind == "베스트11":
        return f"{r['award_type']}" + (f" ({r['position']})" if r["position"] else "")
    if kind == "골든볼":
        ball_name = WC_BALL_RANK_LABEL.get(r["rank"], kind)
        return f"{(r['competition'] or '').strip()} {ball_name}".strip()
    return r["award_type"]


def get_player_award_groups_by_year(player_id):
    """{year: [(대회명 or None, [상 이름, ...], 줄 번호), ...]} — 연도 상세의 "🏆 상"
    줄을 대회 단위로 묶어 보여주기 위한 형태. 줄 번호(AWARD_CATEGORY_LINE)가 바뀌는
    곳에서 UI가 줄을 바꾼다(세계상 / 국제대회상 / 클럽 대항전상 / 리그상 / 컵상).

    [2026-09 신설, 신민용 리포트: "상 적힌 창이 너무 길어"] 한 해에 여러
    상을 받으면 "프리미어리그 MVP · 프리미어리그 영플레이어 · 프리미어리그
    베스트11 (RW)"처럼 대회명이 그대로 반복돼 줄이 계속 길어진다(FIFA
    올해의 선수·대륙상이 추가되면서 더 심해졌다). 대회명을 한 번만 쓰고
    그 대회에서 받은 상들만 이어붙이면 같은 정보를 훨씬 짧게 담을 수 있다.

    접두어 판정은 문자열 추측이 아니라 저장된 competition 값으로 한다 —
    award_type이 실제로 "{competition} {상 이름}" 형태일 때만 잘라낸다.
    구단 올해의 선수처럼 접두어가 팀명인 상(competition은 리그명)은 자연히
    안 잘리고 단독 항목으로 남는다. 정렬 순서는 get_player_awards_with_
    year_highlight와 완전히 동일하다."""
    conn = get_conn()
    rows = conn.execute(
        """SELECT year, award_type, award_kind, rank, position, team_name, competition, category,
                  goal_event_id, player_id
           FROM hist.season_individual_awards WHERE player_id=? ORDER BY year, rank""",
        (player_id,)).fetchall()
    _gmap = _goal_desc_map(conn, [r["goal_event_id"] for r in rows])
    conn.close()
    by_year = {}
    _last_cat = len(AWARD_CATEGORY_ORDER)
    _last_line = max(AWARD_CATEGORY_LINE.values()) + 1
    for r in rows:
        kind = r["award_kind"] or r["award_type"]
        label = _award_label_with_goal(r, _gmap)
        _style = WORLD_AWARD_STYLE.get(kind)
        sort_key = ((0, _style[0]) if _style is not None
                    else (AWARD_CATEGORY_ORDER.get(r["category"] or "", _last_cat) + 1, 0))
        line = 0 if _style is not None else AWARD_CATEGORY_LINE.get(r["category"] or "", _last_line)
        comp = (r["competition"] or "").strip()
        if comp and label.startswith(comp + " "):
            prefix, suffix = comp, label[len(comp) + 1:]
        else:
            prefix, suffix = None, label
        by_year.setdefault(r["year"], []).append((sort_key, prefix, suffix, line))
    out = {}
    for year, entries in by_year.items():
        groups, index = [], {}
        for _k, prefix, suffix, line in sorted(entries, key=lambda e: e[0]):
            if prefix is None:            # 묶지 않는 상(세계상/구단상 등)
                groups.append((None, [suffix], line))
                continue
            pos = index.get((prefix, line))
            if pos is None:
                index[(prefix, line)] = len(groups)
                groups.append((prefix, [suffix], line))
            else:
                groups[pos][1].append(suffix)
        out[year] = groups
    return out


def get_player_awards_with_year_highlight(player_id):
    """[2026-09 신설] get_player_awards_by_year와 같은 {year: [라벨...]}에
    더해, {year: 표시색} — 그 해 세계상 3종(WORLD_AWARD_STYLE) 중 순위권에
    든 가장 높은 우선순위 상의 색 — 을 함께 돌려준다. 선수 검색 연도 목록이
    한 번의 쿼리로 상 목록과 연도색을 같이 쓰도록(상 목록 함수가 이미 이
    선수 전체 수상 이력을 한 번에 읽으므로 같은 행에서 계산한다).
    반환: (awards_by_year, highlight_color_by_year) — 세계상이 없는 해는
    두 번째 dict에 키가 없다(호출부가 기본 금색으로 폴백)."""
    conn = get_conn()
    rows = conn.execute(
        """SELECT year, award_type, award_kind, rank, position, team_name, competition, category,
                  goal_event_id, player_id
           FROM hist.season_individual_awards WHERE player_id=? ORDER BY year, rank""",
        (player_id,)).fetchall()
    _gmap = _goal_desc_map(conn, [r["goal_event_id"] for r in rows])
    conn.close()
    by_year = {}
    best_world = {}   # year -> (우선순위, 색)
    _last_cat = len(AWARD_CATEGORY_ORDER)
    for r in rows:
        kind = r["award_kind"] or r["award_type"]
        label = _award_label_with_goal(r, _gmap)
        _style = WORLD_AWARD_STYLE.get(kind)
        if _style is not None:
            # 세계상은 카테고리 맨 앞(0) 안에서 다시 발롱→야신→푸스카스.
            sort_key = (0, _style[0])
            _prev = best_world.get(r["year"])
            if _prev is None or _style[0] < _prev[0]:
                best_world[r["year"]] = _style
        else:
            sort_key = (AWARD_CATEGORY_ORDER.get(r["category"] or "", _last_cat) + 1, 0)
        by_year.setdefault(r["year"], []).append((sort_key, label))
    # list.sort는 안정정렬 — 같은 카테고리 안에서는 기존 SQL 순서(rank순) 유지.
    awards = {y: [label for _k, label in sorted(entries, key=lambda e: e[0])]
              for y, entries in by_year.items()}
    return awards, {y: st[1] for y, st in best_world.items()}


def award_label_color(label, default="#ffd700"):
    """상 라벨(get_player_awards_with_year_highlight가 만든 문자열)의 표시색 —
    세계상 3종이면 그 색, 아니면 default(금색). 라벨이 "{award_type} N위"
    형식이고 세계상 award_type은 award_kind와 같은 문자열로 저장되므로
    (game_engine._save_ballon_dor_top30 등) 접두어로 판정한다."""
    for kind, (_prio, color) in WORLD_AWARD_STYLE.items():
        if label.startswith(kind + " "):
            return color
    return default


# [2026-10 21번, 신민용 요청: "2002 월드컵 상세에서 복사하면 2002년 월드컵에서
# 받은 상은 안 떠야 한다 — 월드컵 시즌 전에 끝나는 대회(챔스·리그·컵 등) 상만"]
# 그 해 클럽 시즌(43주차) 이후에 확정되는 상 = cutoff_year 스냅샷에서 빼야 하는 상:
#   · category='intl'  — 국가대항전(월드컵/유로/코파/네이션스컵/지역컵 …), 44~52주차
#   · competition='클럽월드컵' — category는 'club'이지만 국제대회와 같은 44~52주차
#   · category='world' — 발롱도르/야신상/올해의 선수 등, 연도 전환 시점
# 챔스/유로파/컨퍼런스(23주차), 슈퍼컵(29주차), 리그·국내컵은 그대로 둔다.
LATE_SEASON_AWARD_CATEGORIES = ("intl", "world")
LATE_SEASON_AWARD_COMPETITIONS = ("클럽월드컵",)


def get_player_late_award_labels(player_id):
    """{year: set(라벨)} — 위 기준의 "시즌 뒤에 확정되는 상" 라벨만.
    라벨은 get_player_awards_with_year_highlight와 같은 _award_row_label로
    만들어 그쪽 목록에서 그대로 빼낼 수 있다."""
    conn = get_conn()
    rows = conn.execute(
        """SELECT year, award_type, award_kind, rank, position, team_name, competition, category,
                  goal_event_id, player_id
           FROM hist.season_individual_awards
           WHERE player_id=? AND (category IN (?, ?) OR competition IN (?))""",
        (player_id, *LATE_SEASON_AWARD_CATEGORIES, *LATE_SEASON_AWARD_COMPETITIONS)).fetchall()
    _gmap = _goal_desc_map(conn, [r["goal_event_id"] for r in rows])   # 라벨이 위 두 함수와 같아야 뺄 수 있다
    conn.close()
    out = {}
    for r in rows:
        out.setdefault(r["year"], set()).add(_award_label_with_goal(r, _gmap))
    return out


def get_player_awards_by_year(player_id):
    """{year: [표시용 문자열, ...]} — 그 선수가 받은 모든 개인상을 연도별로
    묶어서 반환. 표시 문자열은 award_type(예: "발롱도르", "프리미어리그
    MVP", "유럽 챔피언스리그 도움왕")을 기본으로 쓰되:
      - 발롱도르/푸스카스(세계 단일 순위, category='world')는 순위가
        핵심 정보라 "발롱도르 5위"처럼 rank를 덧붙인다.
      - 베스트11은 자동으로 포지션이 곧 "몇 번째"인 슬롯이라 rank
        숫자 자체는 의미가 없으므로 대신 포지션을 "(ST)"처럼 덧붙인다.
      - [2026-09 버그수정, 신민용 리포트: "구단 올해의 선수가 '프리미어
        리그 구단 올해의 선수 (아스널)'로 뜨는데 이건 리그명이 아니라
        팀명이 붙어야 맞다"] 구단 올해의 선수는 팀마다 rank(1,2,3...)로
        구분되는 서로 다른 팀 상이라 리그명이 아니라 실제 그 상을 받은
        팀명이 접두어여야 한다 — 예전엔 여기서 award_type(그때는 리그명
        접두어로 저장돼 있었음) 뒤에 "(팀명)"을 한 번 더 덧붙이는 방식
        이었는데, game_engine._save_individual_award_rows가 이제 저장
        시점에 이미 "아스널 구단 올해의 선수"처럼 팀명을 접두어로 붙여
        저장하므로(그쪽 주석 참고) 여기서 또 "(팀명)"을 덧붙이면
        "아스널 구단 올해의 선수 (아스널)"처럼 팀명이 중복된다 — 그냥
        award_type 그대로 보여준다(아래 "나머지" 분기와 합쳐짐).
      - [2026-09 신설] 월드컵 골든볼은 award_type/award_kind가 rank
        1/2/3 전부 "골든볼"로 통일 저장돼 있으므로(위 WC_BALL_RANK_LABEL
        주석 참고), rank를 보고 골든볼/실버볼/브론즈볼로 다시 풀어서
        보여준다 — 안 그러면 실버볼·브론즈볼 수상자도 그냥 "월드컵
        골든볼"로 표시돼 버린다.
      - 나머지(MVP/득점왕/도움왕/영플레이어/올해의 수비수/골든글러브/
        구단 올해의 선수 등)는 award_type 그대로 보여준다.
      - [2026-09 버그수정, 신민용 요청: "발롱도르는 빨간색 글자로 뜨며
        맨 앞에 뜨게 해줘"] 예전엔 SQL의 ORDER BY year, rank 순서를
        그대로 append만 했는데, rank는 상마다 별개 채점(예: 리그 MVP
        rank=1, 발롱도르 rank=5)이라 발롱도르가 더 낮은 순위여도 다른
        상보다 먼저 나올 수 있었다 — 한 해에 여러 상을 받았으면
        발롱도르(있다면)를 항상 그 해 목록 맨 앞으로 오도록 별도
        정렬한다(그 외 상들끼리의 상대 순서는 기존 SQL 순서 그대로
        유지 — Python list.sort는 안정정렬이라 동순위 내 순서가
        보존된다). 실제 빨간 글씨 렌더링은 이 함수의 유일한 호출부인
        ui/world_browser_window.py가 담당(라벨이 "발롱도르"로 시작하는
        항목만 색을 입힘 — award_type이 정확히 "발롱도르" 문자열로
        저장되는 건 위 kind 분기와 game_engine._save_ballon_dor_top30이
        보장)."""
    # [2026-09 수정, 위 AWARD_CATEGORY_ORDER/WORLD_AWARD_STYLE 주석 참고]
    # 정렬이 "발롱 → 야신 → 푸스카스 → 국제대회 → 클럽대항전 → 컵 → 리그"로
    # 확장되면서 실제 조회·라벨·정렬은 get_player_awards_with_year_highlight
    # 한 곳에서 한다(선수 검색 복사 텍스트 등 기존 호출부와 화면 순서가
    # 항상 같도록). 이 함수는 하위호환 래퍼로 상 목록만 돌려준다.
    return get_player_awards_with_year_highlight(player_id)[0]


# [2026-09 신설] 클럽 대항전(챔스/유로파/컨퍼런스/클럽월드컵/슈퍼컵) +
# 국제대회(월드컵/대륙컵/지역컵) + 리그전 개인상 — game_engine._compute_
# club_comp_individual_awards/_compute_intl_individual_awards/_compute_
# league_individual_awards가 저장한 행을 읽는다. 발롱도르/푸스카스와
# 같은 season_individual_awards 테이블을 공유하되, category 컬럼
# ('world'/'club'/'intl'/'league')으로 카테고리를 구분한다(award_type
# 텍스트만으로 구분하면 이름이 겹칠 위험이 있어 컬럼으로 명확히 분리 —
# database.py의 category 마이그레이션 참고).
#
# [2026-09 확장, 신민용 리포트: "팀은 안 떠 / 국적 칸도 따로 / 대회명별
# 상별 필터도 있어야 한다"] team_name/nationality/nat_flag는 이제 저장
# 시점 스냅샷(수상 당시 소속 — game_engine._award_identity_snapshot)을
# 우선 쓴다. 옛 세이브(이 마이그레이션 이전에 이미 계산돼 있던 행)는
# 이 컬럼들이 비어있을 수 있어, 그때만 기존처럼 get_ai_player_detail
# 라이브 조회로 폴백한다. award_kind/competition은 UI가 "대회명별/
# 부문별" 필터를 문자열 파싱 없이 바로 걸 수 있도록 award_type과 별개로
# 저장된 컬럼이다.
def _get_category_award_years(category):
    conn = get_conn()
    rows = conn.execute(
        """SELECT DISTINCT year FROM hist.season_individual_awards
           WHERE category=? ORDER BY year DESC""", (category,)).fetchall()
    conn.close()
    return [r["year"] for r in rows]


def get_category_competitions(year, category):
    """그 해 해당 카테고리에 실제로 존재하는 대회명(competition) 목록
    (중복제거·이름순) — "역대 개인상" 탭의 "대회" 필터 드롭다운용."""
    conn = get_conn()
    rows = conn.execute(
        """SELECT DISTINCT competition FROM hist.season_individual_awards
           WHERE year=? AND category=? AND competition IS NOT NULL AND competition != ''
           ORDER BY competition""", (year, category)).fetchall()
    conn.close()
    return [r["competition"] for r in rows]


def get_category_award_kinds(year, category, competition=None):
    """그 해 해당 카테고리(선택적으로 특정 대회 한정)에 존재하는 부문
    (award_kind, 예: MVP/득점왕/베스트11) 목록 — "부문" 필터 드롭다운용."""
    conn = get_conn()
    q = """SELECT DISTINCT award_kind FROM hist.season_individual_awards
           WHERE year=? AND category=? AND award_kind IS NOT NULL AND award_kind != ''"""
    params = [year, category]
    if competition:
        q += " AND competition=?"
        params.append(competition)
    rows = conn.execute(q + " ORDER BY award_kind", params).fetchall()
    conn.close()
    return [r["award_kind"] for r in rows]


def _get_category_awards(year, category, competition=None, award_kind=None,
                          league_country=None, league_tier=None):
    """그 해 해당 카테고리 개인상 전체(대회/부문별로 여러 행) — 선수 이름/
    팀명/국적까지 채워서 반환. competition/award_kind를 주면 그 조건으로
    좁힌다(둘 다 None이면 그 해 전체). league_country/league_tier는
    category='league' 전용 필터축("국가|몇부"). award_type 알파벳(가나다)
    순으로 정렬해 같은 대회는 자연스럽게 모여 보이게 한다(MVP/득점왕이
    이름이 같은 접두어를 공유하므로)."""
    from constants import ai_player_code
    conn = get_conn()
    q = """SELECT award_type, award_kind, competition, rank, player_id, team_id, position,
                  total_score, score_rating, score_goals_assists, stat_goals, stat_assists,
                  stat_saves, stat_goals_conceded,
                  team_name, nationality, nat_flag, league_country, league_tier,
                  -- [2026-09 신설] 리그별 "올해의 골"이 이 경로로 조회되므로
                  -- 골 식별자도 같이 읽어 아래에서 슛 설명을 붙인다.
                  goal_event_id,
                  -- [2026-10] 베스트 11 가변 포메이션(예전 행은 NULL → 화면이 4-3-3에 배치).
                  xi_formation, xi_slot,
                  -- [2026-11-29] 골든글러브 v3.2 행(xi_formation='gg_v3')의 세부 점수 칸(golden_glove.award_fields).
                  team_trophy, national_trophy, individual_trophy, score_trophy, score_position_adj
           FROM hist.season_individual_awards
           WHERE year=? AND category=?"""
    params = [year, category]
    if competition:
        q += " AND competition=?"
        params.append(competition)
    if award_kind:
        q += " AND award_kind=?"
        params.append(award_kind)
    if league_country:
        q += " AND league_country=?"
        params.append(league_country)
    if league_tier:
        q += " AND league_tier=?"
        params.append(league_tier)
    rows = [dict(r) for r in conn.execute(q + " ORDER BY award_type, rank", params).fetchall()]
    _briefs = _award_player_briefs(conn, [r["player_id"] for r in rows])   # [2026-10 성능] 한 번에
    for r in rows:
        d = _briefs.get(r["player_id"]) or {}
        # [2026-09, 신민용 요청: "이름 바꾸면 여기도 바로 반영돼야 한다"]
        # 이름은 절대 스냅샷하지 않고 항상 이 시점 최신 커스텀이름을 즉석
        # 조회한다 — 그래야 "선수 검색"에서 이름을 바꾸는 즉시 여기도
        # 반영된다.
        if r["player_id"] == MY_PLAYER_ID:
            r["name"] = d.get("name") or "나"
        else:
            r["name"] = d.get("custom_name") or ai_player_code(r["player_id"])
        r["team_name"] = r.get("team_name") or d.get("team_name") or ""
        r["nat_flag"] = r.get("nat_flag") or d.get("nat_flag") or ""
        r["nationality"] = r.get("nationality") or d.get("nationality") or ""
    # [2026-09 신설] "올해의 골"처럼 goal_event_id가 있는 행에 슛 설명을
    # 붙인다 — get_season_individual_awards(푸스카스)와 같은 헬퍼
    # (_goal_shot_desc)를 그대로 쓴다. 해당 행이 없으면 추가 조회도 없다.
    _gids = [r["goal_event_id"] for r in rows if r.get("goal_event_id") is not None]
    if _gids:
        from game_engine import _goal_shot_desc
        _qm = ",".join("?" * len(_gids))
        _gmap = {g["id"]: g for g in conn.execute(
            f"SELECT * FROM goal_events WHERE id IN ({_qm})", _gids).fetchall()}
        _ctx = _goal_desc_map(conn, _gids)   # [2026-10] 주차·슛·상대
        for r in rows:
            _gid = r.get("goal_event_id")
            r["shot_desc"] = _goal_shot_desc(_gmap.get(_gid)) if _gid is not None else ""
            if _gid is not None and _ctx.get(_gid):
                r["shot_desc"] = _ctx[_gid]
    return rows


def get_club_comp_award_years():
    """클럽 대항전(챔스/유로파/컨퍼런스/클럽월드컵/슈퍼컵) 개인상이
    계산된 연도 목록(최신순)."""
    return _get_category_award_years("club")


def get_club_comp_award_competitions(year):
    """그 해 클럽 대항전 개인상이 있는 대회명 목록(필터 드롭다운용)."""
    return get_category_competitions(year, "club")


def get_club_comp_award_kinds(year, competition=None):
    """그 해 클럽 대항전 개인상 부문 목록(필터 드롭다운용)."""
    return get_category_award_kinds(year, "club", competition)


def get_club_comp_awards(year, competition=None, award_kind=None):
    """그 해 클럽 대항전 개인상 — competition/award_kind로 좁힐 수 있다."""
    return _get_category_awards(year, "club", competition, award_kind)


def get_intl_award_years():
    """국제대회(월드컵/대륙컵/지역컵) 개인상이 계산된 연도 목록(최신순)."""
    return _get_category_award_years("intl")


def get_intl_award_competitions(year):
    """그 해 국제대회 개인상이 있는 대회명 목록(필터 드롭다운용)."""
    return get_category_competitions(year, "intl")


def get_intl_award_kinds(year, competition=None):
    """그 해 국제대회 개인상 부문 목록(필터 드롭다운용)."""
    return get_category_award_kinds(year, "intl", competition)


def get_intl_awards(year, competition=None, award_kind=None):
    """그 해 국제대회 개인상 — competition/award_kind로 좁힐 수 있다."""
    return _get_category_awards(year, "intl", competition, award_kind)


# [2026-09 신설, 신민용 확정: "리그는 구현이 제대로 안 됨"] game_engine.
# _compute_league_individual_awards가 저장한 category='league' 행을
# 읽는다. "구단 올해의 선수"는 competition이 팀명이 아니라 리그명으로
# 저장되고(팀은 team_name 스냅샷 컬럼으로 구분) rank로 팀을 순서대로
# 나열하므로, award_kind="구단 올해의 선수"로 필터한 뒤 화면에서
# team_name 컬럼으로 어느 팀 상인지 보여주면 된다.
#
# [2026-09 확장, 신민용 요청: "리그 필터는 대회/부문이 아니라 국가|몇부|
# 부문으로 가야 한다"] 클럽 대항전/국제대회는 "대회명" 하나로 필터가
# 충분하지만(대회 수가 적음), 리그는 전세계 모든 국가×모든 부(tier)가
# 대상이라(710개+) 리그명을 그대로 나열하면 필터가 감당이 안 된다 —
# "국가 선택 → 그 국가의 부 선택 → 부문 선택" 2단 캐스케이딩으로
# 바꾼다. league_country/league_tier 컬럼을 그대로 쓴다(리그명=
# competition은 그대로 저장돼 있어 필요하면 여전히 조회 가능).
def get_league_award_years():
    """리그전 개인상이 계산된 연도 목록(최신순)."""
    return _get_category_award_years("league")


def get_league_award_countries(year):
    """그 해 리그전 개인상이 있는 국가명 목록(가나다순) — "국가" 필터
    드롭다운용."""
    conn = get_conn()
    rows = conn.execute(
        """SELECT DISTINCT league_country FROM hist.season_individual_awards
           WHERE year=? AND category='league' AND league_country IS NOT NULL
           ORDER BY league_country""", (year,)).fetchall()
    conn.close()
    return [r["league_country"] for r in rows]


def get_league_award_tiers(year, country):
    """그 해 그 국가에 리그전 개인상이 있는 부(tier) 목록(오름차순, 1=1부)
    — "부" 필터 드롭다운용."""
    conn = get_conn()
    rows = conn.execute(
        """SELECT DISTINCT league_tier FROM hist.season_individual_awards
           WHERE year=? AND category='league' AND league_country=? AND league_tier IS NOT NULL
           ORDER BY league_tier""", (year, country)).fetchall()
    conn.close()
    return [r["league_tier"] for r in rows]


def get_league_award_kinds(year, country=None, tier=None):
    """그 해(선택적으로 국가/부 한정) 리그전 개인상 부문 목록(필터
    드롭다운용)."""
    conn = get_conn()
    q = """SELECT DISTINCT award_kind FROM hist.season_individual_awards
           WHERE year=? AND category='league' AND award_kind IS NOT NULL AND award_kind != ''"""
    params = [year]
    if country:
        q += " AND league_country=?"
        params.append(country)
    if tier:
        q += " AND league_tier=?"
        params.append(tier)
    rows = conn.execute(q + " ORDER BY award_kind", params).fetchall()
    conn.close()
    return [r["award_kind"] for r in rows]


def get_league_awards(year, country=None, tier=None, award_kind=None):
    """그 해 리그전 개인상 — country(국가명)/tier(몇부)/award_kind로
    좁힐 수 있다.

    [2026-11-13 버그수정, 신민용 리포트: "리그전에서 대한민국은 구단 올해의 선수 하나가 따로 위에 있다"]
    award_type 글자순 정렬이라 "구단 올해의 선수"(award_type = "팀명 구단 올해의 선수")가 팀 이름에
    따라 리그 상("K리그1 MVP" 등) 사이사이로 흩어졌다 — "FC 서울"은 "K리그1"보다 앞 글자라 혼자 맨 위로
    갔다. 리그 전체 상은 예전 순서 그대로 먼저, 구단 올해의 선수는 맨 뒤에 팀 이름순으로 모은다."""
    rows = _get_category_awards(
        year, "league", award_kind=award_kind, league_country=country, league_tier=tier)
    rows.sort(key=lambda r: 1 if (r.get("award_kind") == "구단 올해의 선수") else 0)   # 안정 정렬
    return rows


# [2026-09 신설, 신민용 요청: "개인상에 컵 대회도 추가할려고 해 — 컵
# 대회를 누르면 좌측에 년도가 뜨고 그걸 누르면 위에 필터에는 국가 필터
# 그리고 컵/3부4부 선택하는 필터 그리고 상 종류를 나눌거야"]
# game_engine._compute_cup_individual_awards가 저장한 category='cup'
# (국내컵, 1~2부)/category='lower_cup'(3부·4부컵) 행을 읽는다. 두
# 카테고리를 하나의 "컵 대회" 화면에서 상단 토글로만 오가게 하고 싶다는
# 요청이라, 연도 목록은 둘을 합쳐서 보여주고(kind 인자 없이 호출) 그
# 아래 국가/부문 필터는 kind로 좁힌다. 국가는 league_country 컬럼을
# 그대로 재사용(_compute_cup_individual_awards가 저장 시점에 채워둠 —
# 리그 전용으로 지어진 컬럼명이지만 실제로는 범용 "국가 필터" 필드).
def get_cup_award_years():
    """국내컵/3부·4부컵 개인상이 계산된 연도 목록(최신순, 둘 중 하나라도
    있으면 포함)."""
    conn = get_conn()
    rows = conn.execute(
        """SELECT DISTINCT year FROM hist.season_individual_awards
           WHERE category IN ('cup','lower_cup','carabao') ORDER BY year DESC""").fetchall()
    conn.close()
    return [r["year"] for r in rows]


def get_cup_award_countries(year, kind=None):
    """그 해(선택적으로 kind='cup'/'lower_cup' 한정) 컵 개인상이 있는
    국가명 목록(가나다순) — "국가" 필터 드롭다운용."""
    conn = get_conn()
    q = """SELECT DISTINCT league_country FROM hist.season_individual_awards
           WHERE year=? AND category IN ('cup','lower_cup','carabao') AND league_country IS NOT NULL"""
    params = [year]
    if kind:
        q = q.replace("category IN ('cup','lower_cup','carabao')", "category=?")
        params.append(kind)
    rows = conn.execute(q + " ORDER BY league_country", params).fetchall()
    conn.close()
    return [r["league_country"] for r in rows]


def get_cup_award_kinds(year, kind=None, country=None):
    """그 해(선택적으로 kind/country 한정) 컵 개인상 부문(MVP/득점왕/...)
    목록 — "부문" 필터 드롭다운용."""
    conn = get_conn()
    q = """SELECT DISTINCT award_kind FROM hist.season_individual_awards
           WHERE year=? AND category IN ('cup','lower_cup','carabao')
             AND award_kind IS NOT NULL AND award_kind != ''"""
    params = [year]
    if kind:
        q = q.replace("category IN ('cup','lower_cup','carabao')", "category=?")
        params.append(kind)
    if country:
        q += " AND league_country=?"
        params.append(country)
    rows = conn.execute(q + " ORDER BY award_kind", params).fetchall()
    conn.close()
    return [r["award_kind"] for r in rows]


def get_cup_awards(year, kind=None, country=None, award_kind=None):
    """그 해 컵 개인상 — kind('cup'=국내컵/'lower_cup'=3부·4부컵, None이면
    둘 다)/country(국가명)/award_kind로 좁힐 수 있다."""
    conn = get_conn()
    from constants import ai_player_code
    q = """SELECT award_type, award_kind, competition, category, rank, player_id, team_id, position,
                  total_score, score_rating, score_goals_assists, stat_goals, stat_assists,
                  stat_saves, stat_goals_conceded,
                  team_name, nationality, nat_flag, league_country,
                  -- [2026-10] 베스트 11 가변 포메이션(예전 행은 NULL → 화면이 4-3-3에 배치).
                  xi_formation, xi_slot,
                  -- [2026-11-29] 골든글러브 v3.2 행(xi_formation='gg_v3')의 세부 점수 칸(golden_glove.award_fields).
                  team_trophy, national_trophy, individual_trophy, score_trophy, score_position_adj
           FROM hist.season_individual_awards
           WHERE year=? AND category IN ('cup','lower_cup','carabao')"""
    params = [year]
    if kind:
        q = q.replace("category IN ('cup','lower_cup','carabao')", "category=?")
        params.append(kind)
    if country:
        q += " AND league_country=?"
        params.append(country)
    if award_kind:
        q += " AND award_kind=?"
        params.append(award_kind)
    rows = [dict(r) for r in conn.execute(q + " ORDER BY league_country, award_type, rank", params).fetchall()]
    _briefs = _award_player_briefs(conn, [r["player_id"] for r in rows])   # [2026-10 성능] 한 번에
    conn.close()
    for r in rows:
        d = _briefs.get(r["player_id"]) or {}
        if r["player_id"] == MY_PLAYER_ID:
            r["name"] = d.get("name") or "나"
        else:
            r["name"] = d.get("custom_name") or ai_player_code(r["player_id"])
        r["team_name"] = r.get("team_name") or d.get("team_name") or ""
        r["nat_flag"] = r.get("nat_flag") or d.get("nat_flag") or ""
        r["nationality"] = r.get("nationality") or d.get("nationality") or ""
    return rows


def get_wc_history(limit=100000):
    """완료된 월드컵(kind='world') 대회의 연도별 1~4위 목록."""
    conn = get_conn(); c = conn.cursor()
    rows = [dict(r) for r in c.execute(
        """SELECT id, year, name
           FROM intl_tournaments
           WHERE kind='world' AND status='done' AND winner != ''
           ORDER BY year DESC, id DESC LIMIT ?""", (limit,)).fetchall()]
    rows = _attach_placements_and_flags(rows, conn)
    conn.close()
    return rows


# [2026-08 신설, 신민용 요청: "월드컵에도 네이션스컵처럼 역대 1~4위를
# 가장 많이 차지한 국가 순위를 보여달라"] 월드컵은 대회명이 하나뿐이라
# (네이션스컵/지역컵과 달리 여러 이름으로 안 갈림) 별도 필터 없이 전체
# 역사를 그대로 집계한다.
def get_wc_rank_leaders():
    rows = get_wc_history(limit=999999)
    return _rank_leaders_from_rows(rows, ("winner", "runner_up", "third", "fourth"), "{key}")


def get_olympic_history(limit=100000):
    """[2026-10 신설] 완료된 U-23 올림픽 본선(kind='olympic')의 연도별 금·은·동·4위.
    대회 칸은 월드컵("월드컵")처럼 연도 없이 "U-23 올림픽" — 연도 칸과 합쳐 상세 창 제목이
    "2000 U-23 올림픽"이 된다."""
    conn = get_conn(); c = conn.cursor()
    rows = [dict(r) for r in c.execute(
        """SELECT id, year, name
           FROM intl_tournaments
           WHERE kind='olympic' AND status='done' AND winner != ''
           ORDER BY year DESC, id DESC LIMIT ?""", (limit,)).fetchall()]
    rows = _attach_placements_and_flags(rows, conn)
    conn.close()
    return rows


def get_olympic_rank_leaders():
    """[2026-10 신설] 역대 올림픽 금·은·동·4위를 가장 많이 차지한 나라 순위."""
    rows = get_olympic_history(limit=999999)
    return _rank_leaders_from_rows(rows, ("winner", "runner_up", "third", "fourth"), "{key}")


# ─────────────────────────────────────────
# 5. 역대 대륙컵(네이션스컵) 기록
# ─────────────────────────────────────────
def list_continental_cup_names():
    """지금까지 이 세이브에서 실제로 열린 적 있는 대륙컵 이름 목록.
    [변경] 이제 대륙컵은 챔피언스리그처럼 4개 대륙 전부 매 주기 생성되므로
    (intl_engine.start_intl_tournament), 대회가 열릴 시기(4년 주기)가 아직
    안 됐을 때만 이 목록이 비어있다.
    """
    # [2026-10 A매치 탭 개편, 신민용 요청: "유로는 지역컵에서 보이게, 위치만"] 유로(EURO)는
    # 데이터상 kind='continent' 그대로지만 세계기록실에서는 '지역컵' 목록에 표시한다 —
    # 네이션스컵 목록·이력·최다 순위에서는 뺀다(대회 종류·트로피 집계 등 다른 곳은 그대로).
    from constants import EURO_NAME
    conn = get_conn()
    rows = conn.execute(
        "SELECT DISTINCT name FROM intl_tournaments WHERE kind='continent' AND name<>? "
        "ORDER BY name", (EURO_NAME,)).fetchall()
    conn.close()
    return [r["name"] for r in rows]


def get_continental_cup_history(name=None, limit=100000, continent=None):
    """완료된 대륙컵(kind='continent') 대회의 연도별 1~4위 목록.
    name을 주면 그 대회(예: '아시안컵')만, 없으면 전체(여러 대륙 섞여서) 반환.
    [2026-10] 유로(EURO)는 세계기록실에서 지역컵 쪽에 표시하므로 여기서는 제외한다
    (list_continental_cup_names 주석 참고).
    """
    from constants import EURO_NAME
    conn = get_conn(); c = conn.cursor()
    q = ("SELECT id, year, name FROM intl_tournaments "
         "WHERE kind='continent' AND status='done' AND winner != '' AND name<>?")
    params = [EURO_NAME]
    if name:
        q += " AND name=?"; params.append(name)
    if continent:          # [2026-10] 대륙 버튼(유럽/아메리카/아시아/아프리카)
        q += " AND continent=?"; params.append(continent)
    q += " ORDER BY year DESC, id DESC LIMIT ?"
    params.append(limit)
    rows = [dict(r) for r in c.execute(q, params).fetchall()]
    rows = _attach_placements_and_flags(rows, conn)
    conn.close()
    return rows


# [2026-08 신설, 신민용 요청: "네이션스컵에도 필터 옆에 역대 1~4위를 가장
# 많이 차지한 국가 순위를 보여달라"] 국가대표 대회는 참가자 자체가
# 국가라 팀/국가를 분리할 필요가 없다 — name_key_fmt="{key}"만으로 충분
# (country_key_fmt 없음, RankLeadersDialog가 country=None이면 괄호를
# 안 붙인다).
def get_continental_cup_rank_leaders(name=None):
    rows = get_continental_cup_history(name=name, limit=999999)
    return _rank_leaders_from_rows(rows, ("winner", "runner_up", "third", "fourth"), "{key}")


# [2026-08 신설] 3단계 지역컵 — 대륙컵 함수들과 완전히 같은 패턴이다.
# 국가 검색/트로피 집계는 kind로 그룹만 하는 범용 구조라 이미 지역컵도
# 자동으로 잡히지만(get_country_trophy_summary 등), "세계기록실 → 역대
# 지역컵" 탭 전용으로 (1) 지역별 대회명 목록 (2) 특정 지역의 연도별
# 1~4위 이력을 뽑는 함수 두 개만 새로 필요하다.
def list_region_cup_names():
    """지금까지 이 세이브에서 실제로 열린 적 있는 지역컵 이름 목록
    (대회명, 예: 'EAFF E-1 챔피언십') — 왼쪽 목록에 쓴다."""
    # [2026-10] 유로(EURO)도 지역컵 목록에 함께 보여준다(데이터는 kind='continent' 그대로 —
    # list_continental_cup_names 주석 참고). 이름순 정렬은 예전과 같다.
    # [2026-10, 신민용 요청: "좌측에 유로를 맨 위, 바로 아래 코파 아메리카, 나머지는 나열"]
    from constants import EURO_NAME
    conn = get_conn()
    rows = conn.execute(
        "SELECT DISTINCT name FROM intl_tournaments WHERE kind='region' "
        "OR (kind='continent' AND name=?) ORDER BY name", (EURO_NAME,)).fetchall()
    conn.close()
    _top = {EURO_NAME: 0, "코파 아메리카": 1}
    return sorted((r["name"] for r in rows), key=lambda n: (_top.get(n, 2), n))


def get_region_cup_history(name=None, limit=100000):
    """완료된 지역컵(kind='region') 대회의 연도별 1~4위 목록.
    name을 주면 그 대회(예: 'EAFF E-1 챔피언십')만.
    [2026-10] 유로(EURO, kind='continent')도 지역컵 쪽에 함께 표시한다."""
    from constants import EURO_NAME
    conn = get_conn(); c = conn.cursor()
    q = ("SELECT id, year, name FROM intl_tournaments "
         "WHERE (kind='region' OR (kind='continent' AND name=?)) "
         "AND status='done' AND winner != ''")
    params = [EURO_NAME]
    if name:
        q += " AND name=?"; params.append(name)
    q += " ORDER BY year DESC, id DESC LIMIT ?"
    params.append(limit)
    rows = [dict(r) for r in c.execute(q, params).fetchall()]
    rows = _attach_placements_and_flags(rows, conn)
    conn.close()
    return rows


# [2026-08 신설, 신민용 요청: "지역컵에도 역대 1~4위를 가장 많이 차지한
# 국가 순위를 보여달라"] get_continental_cup_rank_leaders와 완전히 같은
# 이유·구조 — 지역컵도 참가자가 국가 자체다.
def get_region_cup_rank_leaders(name=None):
    rows = get_region_cup_history(name=name, limit=999999)
    return _rank_leaders_from_rows(rows, ("winner", "runner_up", "third", "fourth"), "{key}")


# ─────────────────────────────────────────
# 5.5 역대 친선전(랭킹 평가전) — [2026-10 신설, 신민용 요청: "친선전도 세계 축구 기록실에
# 뜨게, A매치 탭 안에서"]
# ─────────────────────────────────────────
# 랭킹 평가전은 해마다 밴드별 대회(kind='power_eval', 16개국 조별리그 → 8강~결승·3/4위전)
# 여러 개와, 16개국이 안 되는 나머지 밴드 하나(kind='power_eval_extra', 단일 조 리그전 —
# 결승이 없음)로 열린다. 결승이 있는 대회는 다른 탭과 같은 _attach_placements_and_flags로,
# 리그전만 있는 '나머지'는 조별 순위(승점→득실차→다득점→국가명)로 1~4위를 채운다.
_FRIENDLY_KINDS = ("power_eval", "power_eval_extra")


def _friendly_sort_key(name):
    """'랭킹 평가전 - 10밴드'가 '2밴드'보다 앞에 오지 않게 밴드 번호순, '나머지'는 맨 뒤."""
    import re
    m = re.search(r"(\d+)\s*밴드", name or "")
    return (0, int(m.group(1)), name) if m else (1, 0, name or "")


def list_friendly_names():
    """지금까지 열린 랭킹 평가전 대회명(밴드) 목록 — 밴드 번호순."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT DISTINCT name FROM intl_tournaments WHERE kind IN (?,?)", _FRIENDLY_KINDS).fetchall()
    conn.close()
    return sorted((r["name"] for r in rows), key=_friendly_sort_key)


def _round_robin_top4(conn, tournament_id):
    """리그전만 있는 대회의 1~4위 — 승점(승3·무1)→득실차→다득점→국가명 순."""
    tab = {}
    for m in conn.execute(
            "SELECT home, away, home_score, away_score FROM intl_matches "
            "WHERE tournament_id=? AND home_score>=0", (tournament_id,)).fetchall():
        for side, gf, ga in ((m["home"], m["home_score"], m["away_score"]),
                             (m["away"], m["away_score"], m["home_score"])):
            if not side:
                continue
            t = tab.setdefault(side, [0, 0, 0])
            t[0] += 3 if gf > ga else (1 if gf == ga else 0)
            t[1] += gf - ga
            t[2] += gf
    order = sorted(tab, key=lambda n: (-tab[n][0], -tab[n][1], -tab[n][2], n))
    keys = ("winner", "runner_up", "third", "fourth")
    return {k: (order[i] if i < len(order) else "") for i, k in enumerate(keys)}


def list_friendly_years():
    """[2026-10, 신민용 요청: "밴드로 펼치면 너무 넓어진다 — '2003년 평가전'처럼 연도로 뜨고,
    클릭하면 1밴드~나머지가 뜨게"] 랭킹 평가전이 열린(완료된 대회가 있는) 연도 — 최신순.
    반환: [{"year":, "count": 그 해 대회(밴드) 수}]"""
    conn = get_conn()
    rows = conn.execute(
        "SELECT year, COUNT(*) AS n FROM intl_tournaments WHERE kind IN (?,?) AND status='done' "
        "GROUP BY year ORDER BY year DESC", _FRIENDLY_KINDS).fetchall()
    conn.close()
    return [{"year": r["year"], "count": r["n"]} for r in rows]


def get_friendly_history(name=None, limit=100000, year=None):
    """완료된 랭킹 평가전의 연도별 1~4위 목록(다른 역대 탭과 같은 행 형식).
    name을 주면 그 밴드만, year를 주면 그 해만."""
    conn = get_conn(); c = conn.cursor()
    q = ("SELECT id, year, name, kind FROM intl_tournaments "
         "WHERE kind IN (?,?) AND status='done'")
    params = list(_FRIENDLY_KINDS)
    if name:
        q += " AND name=?"; params.append(name)
    if year is not None:
        q += " AND year=?"; params.append(int(year))
    q += " ORDER BY year DESC, id DESC LIMIT ?"
    params.append(limit)
    rows = [dict(r) for r in c.execute(q, params).fetchall()]
    rows = _attach_placements_and_flags(rows, conn)
    rr = [r for r in rows if r.get("kind") == "power_eval_extra"]
    if rr:
        fill = {r["id"]: _round_robin_top4(conn, r["id"]) for r in rr}
        names = {n for pl in fill.values() for n in pl.values() if n}
        flags = {}
        if names:
            ph = ",".join("?" * len(names))
            flags = {f["name"]: f["flag"] for f in conn.execute(
                f"SELECT name, flag FROM countries WHERE name IN ({ph})", list(names)).fetchall()}
        for r in rr:
            for k, nat in fill[r["id"]].items():
                r[k] = nat
                r[f"{k}_flag"] = flags.get(nat, "")
    conn.close()
    for r in rows:
        r.pop("kind", None)
    # 같은 해 안에서는 1밴드 → … → 나머지 순으로 보이게 한다(id 역순이면 나머지가 맨 위).
    rows.sort(key=lambda r: (-int(r["year"] or 0), _friendly_sort_key(r["name"])))
    return rows


def get_friendly_rank_leaders(name=None):
    rows = get_friendly_history(name=name, limit=999999)
    return _rank_leaders_from_rows(rows, ("winner", "runner_up", "third", "fourth"), "{key}")


# ─────────────────────────────────────────
# 5.5. 국가 검색 (2026-08 신설, 신민용 확정: "월드컵/대륙컵 우승 기록실")
# ─────────────────────────────────────────
# [설계 원칙] intl_tournaments.winner에 우승국이 이미 문자열로 저장돼
# 있으므로, kind별로 GROUP BY만 하면 국가별 집계가 나온다. 대회 종류가
# 늘어나도(새 kind 값 추가) 이 쿼리들은 코드 수정 없이 자동으로 포함한다
# — 화면 라벨만 constants.INTL_TOURNAMENT_KIND_LABELS에 추가하면 됨.

def _is_euro_cycle_year(year):
    """[2026-08 신설] cont_qual(대륙컵 예선) 대회 하나가 그 해에 어느
    본선(유럽 네이션스컵 vs 유로(EURO))으로 이어지는 예선인지 구분하는
    헬퍼. intl_engine.py의 start_qualifying_if_needed가 cont_qual을
    만드는 조건이 두 가지 서로 다른 해에 걸쳐 있다 — ① 대륙컵 해
    (CONTINENTAL_START_YEAR 주기, 2000/04/08..)엔 '유럽 네이션스컵'
    예선, ② 지역컵/유로 해(REGIONAL_CUP_START_YEAR 주기, 2001/05/09..)엔
    '유로(EURO)' 예선 — 같은 kind='cont_qual'로 저장되지만 실제로는
    완전히 다른 두 대회의 예선이다. 판정식은 intl_engine.py의
    is_euro_cycle 계산과 완전히 동일하게 맞춘다(그쪽이 원본 판정)."""
    # [2026-08 버그수정] 정적 상수 대신, 실제로 선택된 시작 연도 기준으로
    # 매번 재계산한다(intl_engine._tournament_start_years와 동일한 이유).
    from constants import REGIONAL_CUP_INTERVAL
    from intl_engine import _tournament_start_years
    _regional_start = _tournament_start_years()["regional"]
    return (year >= _regional_start
            and (year - _regional_start) % REGIONAL_CUP_INTERVAL == 0)


# [2026-09 신설, 예선 4대륙 확장] intl_tournaments.continent 값 →
# 표시용 유효종류. 남미/북미/북중미/오세아니아가 컬럼에 직접 들어오는
# 레거시 행도 같은 대륙으로 떨어지게 함께 적어둔다(연맹 키와 대륙 키의
# 차이는 intl_engine._conf_key / _cont_key 주석 참고).
_CONT_QUAL_EK = {
    "유럽": "cont_qual_eu",
    "아메리카": "cont_qual_am", "남미": "cont_qual_am",
    "북미": "cont_qual_am", "북중미": "cont_qual_am",
    "아시아": "cont_qual_as", "오세아니아": "cont_qual_as",
    "아프리카": "cont_qual_af",
}


def _effective_kind(kind, name, year=None, continent=None):
    """[2026-08 신설, 신민용 요청: "우승 기록에 유로/대륙컵 필터를 따로
    만들어달라"] DB상 유로(EURO)는 일반 대륙컵과 똑같이 kind='continent'로
    저장된다(intl_engine._create_one_tournament — 이름만 EURO_NAME으로
    다르게 줌, 조편성/선발 로직은 100% 동일하다는 설계 의도). 그래서
    kind 하나만으로는 "이 우승이 유로인지 일반 대륙컵(네이션스컵)인지"
    구분이 안 됐다 — 이름까지 같이 봐서 필터/집계용 "유효 종류"를
    따로 판정한다. world/region은 그대로, continent만 이름으로 갈린다.

    [2026-08 수정, 신민용 리포트: "2000 유럽 네이션스컵 예선이 2000 유로
    예선으로 뜬다 — 이땐 유로가 아니라 유럽 네이션스컵인데"] cont_qual을
    무조건 유로 예선으로 판정했던 게 오판이었다 — _is_euro_cycle_year
    참고: cont_qual은 대륙컵 해(유럽 네이션스컵 예선)와 유로 해(유로
    예선) 두 군데서 다 만들어진다. year가 주어지면 그 해가 어느 주기인지
    실제로 계산해서 판정하고, year를 모르면(우승 집계처럼 GROUP BY로
    year가 없는 호출부) cont_qual은 애초에 우승 개념이 없어서 그런
    호출부에는 나타나지 않으므로 안전하게 원래 kind 그대로 둔다.

    [2026-09 버그수정, 신민용 리포트: "영국령 버진아일랜드는 북미팀인데
    2001 유로 예선이라고 뜬다"] 위 cont_qual 판정은 "지역컵 주기 연도면
    무조건 유로 예선"이었는데, 2026-09에 골드컵(북미) 예선이 같은
    kind='cont_qual'로 추가되면서 북미 대회까지 유로로 잘못 잡혔다.
    대회명은 REGION_CUP_NAME/CONF_CUP_NAME에서 나오므로(intl_engine.
    _create_qual_tournament._qual_full_name) 이름에 지역컵 이름이 들어
    있으면 지역컵 티어 예선으로 판정한다. 골드컵 예선 자체는 폐지됐지만
    (intl_engine.start_qualifying_if_needed 참고) 이미 치른 기존 세이브의
    과거 기록이 남아있으므로 이 판정은 계속 필요하다."""
    from constants import EURO_NAME, REGION_CUP_NAME
    if kind == "continent" and name == EURO_NAME:
        return "euro"
    if kind == "cont_qual":
        if name and any(rn and rn in name for rn in REGION_CUP_NAME.values()):
            return "region_qual"
        # [2026-09 신설, 예선 4대륙 확장] continent 컬럼이 있으면 그걸
        # 그대로 기준으로 삼는다 — 대회명 추측(위 REGION_CUP_NAME 검사
        # 같은 substring 매칭)은 이름을 바꾸는 순간 조용히 틀어지므로,
        # 새로 늘어난 세 대륙은 컬럼으로만 판정한다. 유럽은 같은 대륙에서
        # 주기에 따라 유로 예선 / 유럽 네이션스컵 예선 둘로 갈리므로
        # 기존 _is_euro_cycle_year 판정을 그대로 유지한다.
        _c = _CONT_QUAL_EK.get((continent or "").strip())
        if _c:
            if _c == "cont_qual_eu" and year is not None and _is_euro_cycle_year(year):
                return "euro_qual"
            return _c
        # continent를 모르는 호출부(레거시 행, GROUP BY 집계 등)는
        # 예전 판정 그대로 — 회귀 없음.
        if year is not None and _is_euro_cycle_year(year):
            return "euro_qual"
    return kind


# [2026-08 신설] 필터 콤보에 쓸 "대회 종류" 선택지 — 표시 라벨과 내부
# effective_kind 값 매핑. 순서대로 콤보박스에 나열된다.
COUNTRY_TROPHY_KIND_OPTIONS = [
    ("월드컵", "world"),
    ("유로", "euro"),
    ("대륙컵", "continent"),
    ("지역컵", "region"),
    # [2026-10] ("올림픽", "olympic")은 get_country_trophy_kind_options()가 월드컵 바로 뒤에 넣는다
    # (OLYMPICS_ENABLED를 끄고 올림픽 기록도 없으면 예전 목록 그대로).
]


def olympics_visible():
    """[2026-10] 기록실에 올림픽 메뉴·필터를 보일지 — 스위치가 켜져 있거나, 꺼져 있어도 이미 치른
    올림픽 기록이 남아 있으면 보인다(기록을 숨기지는 않는다). 꺼져 있고 기록도 없으면 예전 화면 그대로."""
    try:
        from competition import olympics as _O
        if _O.enabled():
            return True
        return bool(_O.olympic_tournament_ids())
    except Exception:
        return False


def get_country_trophy_kind_options():
    """[2026-10] COUNTRY_TROPHY_KIND_OPTIONS + 올림픽(월드컵 바로 뒤)."""
    opts = list(COUNTRY_TROPHY_KIND_OPTIONS)
    if olympics_visible():
        opts.insert(1, ("올림픽", "olympic"))
    return opts


# [2026-08 신설] 순위 필터(우승/준우승/3위/4위)에서 쓰는 표시 라벨.
COUNTRY_PLACEMENT_RANK_OPTIONS = [
    ("🥇 우승", 1),
    ("🥈 준우승", 2),
    ("🥉 3위", 3),
    ("4위", 4),
]


def get_all_countries_placement_counts():
    """국가명 → {순위(1~4): 총 횟수} 매핑을 한 번에 집계.
    [2026-08 신설, 신민용 요청: "1등만 필터되는데 1~4등까지 나눠서 필터하고
    싶다"] 기존 get_all_countries_trophy_counts()는 intl_tournaments.winner
    컬럼만 보므로 우승(1위)만 잡힌다 — 준우승/3위/4위는 결승·3·4위전
    매치(F/TP stage)를 직접 봐야 하므로 _batch_placements를 재사용해서
    월드컵/대륙컵/유로/지역컵을 통틀어 전 대회를 한 번에 훑는다.
    [성능] 나라 수(200+)만큼 개별 조회하지 않고, 완료된 전체 대회 목록을
    한 번만 가져와 _batch_placements(이미 배치 쿼리 1회로 처리)에 넘긴다."""
    conn = get_conn()
    tids = [r["id"] for r in conn.execute(
        """SELECT id FROM intl_tournaments
           WHERE status='done' AND winner != ''
             AND kind IN ('world','continent','region','olympic')""").fetchall()]
    placements = _batch_placements(tids, conn)
    conn.close()
    out = {}
    for pl in placements.values():
        for rank, key in ((1, "winner"), (2, "runner_up"), (3, "third"), (4, "fourth")):
            nat = pl.get(key)
            if not nat:
                continue
            out.setdefault(nat, {})[rank] = out.setdefault(nat, {}).get(rank, 0) + 1
    return out


def get_all_countries_trophy_counts():
    """국가명 → [{kind, name, n}, ...] 매핑을 한 번에 집계 — (kind, name)
    조합별로 나눠서, 대회명이 다르면(예: 유로 vs 유럽 네이션스컵) 별도
    항목으로 잡히게 한다.
    [성능] 국가 검색 리스트를 채울 때 국가마다 개별 쿼리하면 국가 수(200+)
    만큼 왕복이 생기므로, GROUP BY 한 번으로 전체를 미리 다 구해둔다."""
    conn = get_conn()
    rows = conn.execute(
        """SELECT winner, kind, name, COUNT(*) as n FROM intl_tournaments
           WHERE status='done' AND winner != '' GROUP BY winner, kind, name""").fetchall()
    conn.close()
    out = {}
    for r in rows:
        out.setdefault(r["winner"], []).append(
            {"kind": r["kind"], "name": r["name"], "n": r["n"],
             "effective_kind": _effective_kind(r["kind"], r["name"])})
    return out


def get_country_trophy_summary(country_name):
    """한 국가의 (kind,name)별 우승 횟수 요약(대회명 그대로 노출 —
    예: "남북미 대륙컵 1회", "유로(EURO) 2회"). 대회명이 대륙/대회
    종류에 따라 고정이라(CONF_CUP_NAME 등) 이름 기준으로 묶어도 항상
    하나의 실제 대회를 가리킨다.
    [2026-08 확장, 신민용 요청: "아시안컵 5회 [1956, 1960, ...]처럼
    우승 연도 목록도 같이 보여달라"] 각 항목에 "years"(우승 연도
    오름차순 리스트)를 추가한다.
    반환: [{"kind":, "name":, "titles":, "label":, "effective_kind":, "years":[...]}, ...]
    우승 많은 순."""
    from constants import INTL_TOURNAMENT_KIND_GLYPHS, INTL_TOURNAMENT_KIND_FALLBACK_LABEL
    conn = get_conn()
    rows = conn.execute(
        """SELECT kind, name, COUNT(*) as titles FROM intl_tournaments
           WHERE status='done' AND winner=? GROUP BY kind, name
           ORDER BY titles DESC""", (country_name,)).fetchall()
    conn.close()
    # 연도 목록은 get_country_title_list(이미 kind/name/year를 그대로 주는
    # 함수)를 한 번만 불러서 (kind,name)별로 묶어 재사용한다 — 쿼리 중복 방지.
    titles = get_country_title_list(country_name, limit=100000)
    years_by_key = {}
    for t in titles:
        years_by_key.setdefault((t["kind"], t["name"]), []).append(t["year"])

    out = []
    for r in rows:
        ek = _effective_kind(r["kind"], r["name"])
        glyph = INTL_TOURNAMENT_KIND_GLYPHS.get(ek, INTL_TOURNAMENT_KIND_FALLBACK_LABEL)
        years = sorted(years_by_key.get((r["kind"], r["name"]), []))
        out.append({"kind": r["kind"], "name": r["name"], "titles": r["titles"],
                    "label": f"{glyph} {r['name']}", "effective_kind": ek,
                    "years": years})
    return out


def get_country_best_non_winning_results(country_name):
    """[2026-08 신설, 신민용 요청: "우승 못한 대회 중 최고 성적 하나를
    골라야 한다 — '가장 최근 기록'이 아니라 대회별 최고 성적을 비교해서
    최고 등급 하나를 선정하는 규칙이 필요"] 이 국가가 "한 번도 우승한
    적 없는" 대회(name 기준 — 우승 경험이 있는 대회는 get_country_
    trophy_summary 쪽에 이미 나오므로 여기서 제외)만 대상으로, 본선
    (예선 wc_qual/cont_qual은 별개 트랙이라 제외) 전체 출전 기록 중
    가장 좋았던 성적을 rank(0~100, get_country_tournament_results 참고)
    기준으로 하나 고른다. "가장 최근"이 아니라 "그 대회에서 낸 역대
    최고 성적"이 기준이므로, 예를 들어 2002년 4강·2018년 16강 탈락이면
    항상 4강(더 높은 rank)이 선택된다 — 그 최고 rank를 실제로 몇 번
    달성했는지(count)와 그 연도들(years)을 같이 담는다.
    반환: [{"kind":, "name":, "effective_kind":, "label":, "result":,
            "count":, "years":[...]}] — rank 높은 순으로 정렬."""
    from constants import INTL_TOURNAMENT_KIND_GLYPHS, INTL_TOURNAMENT_KIND_FALLBACK_LABEL

    # [2026-08 버그수정] get_country_trophy_summary의 "name"은 DB 원본
    # 컬럼값 그대로인데, get_country_tournament_results의 "name"은
    # _country_result_name()을 거쳐 지역컵이면 "(지역명)"이 붙는다
    # (예: "AFF 챔피언십" vs "AFF 챔피언십(동남아시아)") — 이 둘을 그대로
    # (kind,name)으로 비교하면 지역컵은 항상 안 겹쳐서, 우승 경험이 있는
    # 지역컵도 "우승 못한 대회"로 잘못 다시 나온다. 같은 변환을 거쳐서
    # 키를 맞춘다(cont_qual 전용 분기는 trophy_summary에 애초에 kind=
    # 'cont_qual' 행이 없으므로 — 예선엔 winner 개념이 없다 — year는
    # 아무 값이나 넣어도 안전하다).
    won_names = {
        (w["kind"], _country_result_name({"kind": w["kind"], "name": w["name"], "year": None}))
        for w in get_country_trophy_summary(country_name)
    }
    results = get_country_tournament_results(country_name, limit=100000)

    groups = {}
    for r in results:
        if r["kind"] in ("wc_qual", "cont_qual", "oly_qual"):
            continue   # 예선은 별개 트랙 — "본선 최고 성적" 비교 대상 아님
        if r.get("rank", 0) <= 0:
            continue   # "기록 없음" 등 비교 불가능한 성적은 제외
        key = (r["kind"], r["name"])
        if key in won_names:
            continue   # 우승 경험이 있는 대회는 trophy_summary 쪽에서 이미 보여줌
        groups.setdefault(key, []).append(r)

    out = []
    for (kind, name), rows in groups.items():
        best_rank = max(r["rank"] for r in rows)
        best_rows = [r for r in rows if r["rank"] == best_rank]
        years = sorted({r["year"] for r in best_rows})
        sample = best_rows[0]
        ek = sample["effective_kind"]
        glyph = INTL_TOURNAMENT_KIND_GLYPHS.get(ek, INTL_TOURNAMENT_KIND_FALLBACK_LABEL)
        out.append({"kind": kind, "name": name, "effective_kind": ek,
                    "label": f"{glyph} {name}", "result": sample["result"],
                    "count": len(best_rows), "years": years, "_rank": best_rank})
    out.sort(key=lambda x: (-x["_rank"], x["name"]))
    for o in out:
        del o["_rank"]
    return out


def get_country_title_list(country_name, limit=100000):
    """한 국가가 우승한 대회를 연도 최신순으로 나열 — 국가 검색 탭
    상세 패널의 하단 목록용(더블클릭하면 get_intl_tournament_detail로 열림)."""
    conn = get_conn(); c = conn.cursor()
    rows = [dict(r) for r in c.execute(
        """SELECT id, year, kind, name FROM intl_tournaments
           WHERE status='done' AND winner=?
           ORDER BY year DESC, id DESC LIMIT ?""",
        (country_name, limit)).fetchall()]
    conn.close()
    return rows


# 국제대회 토너먼트 스테이지 순서(낮을수록 이른 탈락). F/TP는 스테이지상
# SF보다 뒤지만, 거기 도달한 나라는 항상 placements(우승/준우승/3위/4위)로
# 먼저 잡히므로 이 순서엔 안 넣는다 — F/TP 매치에 이름이 있는데 placements
# 4자리 중 아무 데도 안 걸리는 경우는 정상적으로 없다.
_STAGE_ORDER = ["group", "R32", "R16", "QF", "SF"]
_STAGE_ORDER_IDX = {s: i for i, s in enumerate(_STAGE_ORDER)}

# [2026-08 신설, 신민용 요청: "우승 못한 대회 중 최고 성적 하나를 골라야
# 한다 — '가장 최근'이 아니라 대회별 최고 성적을 비교하는 규칙이 필요"]
# get_country_tournament_results가 주는 tier(0~5)는 "탈락(스테이지 무관)"을
# 전부 1로 뭉뚱그려서, "8강 탈락"과 "16강 탈락" 중 뭐가 더 나은 성적인지
# 구분이 안 된다 — 그 둘을 구분할 수 있는 촘촘한 rank(0~100) 스케일을
# 따로 둔다. 우승(100)만 없을 뿐 나머지는 전부 유일한 값을 가져서,
# "이 대회에서 낸 최고 성적"을 max(rank)로 항상 명확히 고를 수 있다.
_PLACEMENT_RANK = {5: 100, 4: 90, 3: 80, 2: 70}
_STAGE_RANK = {"SF": 60, "QF": 50, "R16": 40, "R32": 30, "group": 20}


def get_country_tournament_results(country_name, limit=100000, only_tids=None):
    """한 국가가 '참가'한 모든 완료된 국제대회의 최종 성적을 연도 최신순으로
    반환 - 우승/준우승/3위/4위는 물론, 그 밑이면 몇강에서 떨어졌는지까지
    (예: "8강 탈락", "조별리그 탈락")를 계산해서 담는다.
    [2026-08 신설, 신민용 리포트: "우승 기록만 있고 몇강 갔는지는 안 보인다"]
    intl_entries(참가 여부) + intl_matches(스테이지) + _batch_placements
    (준우승 이상 4자리)를 조합 - 새 kind가 생겨도 stage 이름 체계만 같으면
    그대로 동작한다."""
    from intl_engine import STAGE_KO
    conn = get_conn(); c = conn.cursor()

    tids = [r["tournament_id"] for r in c.execute(
        "SELECT DISTINCT tournament_id FROM intl_entries WHERE country=?",
        (country_name,)).fetchall()]
    # [2026-10 U-23 올림픽] 예선 명단에 들지 못한(하위 랭킹 컷오프 — 경기 없이 탈락) 올림픽 예선은
    # intl_entries에 이 나라 행이 없다 — "예선 진출 실패" 줄을 따로 만들어 끼운다(예선에서 경기를
    # 치르고 떨어진 "예선 탈락"과 구분). 올림픽 예선이 하나도 없으면 빈 리스트(예전과 같은 결과).
    _oly_cut = _oly_qual_not_entered_rows(c, country_name, set(tids))
    # [2026-10 성능] only_tids: 그 대회들의 결과만 계산한다(get_player_intl_records — 선수 한 명이 뛴 대회만
    # 필요한데 그 나라 82년치 대회를 전부 계산하던 것). 대회마다 결과 계산은 서로 독립이라 같은 대회의
    # 결과는 전체 계산 때와 같다. 올림픽 예선 미참가 줄은 전체 참가 목록으로 판정한 뒤 골라낸다.
    if only_tids is not None:
        _ot = set(only_tids)
        _oly_cut = [r for r in _oly_cut if r.get("id") in _ot]
        tids = [t for t in tids if t in _ot]
    if not tids:
        conn.close()
        return _oly_cut[:limit]
    ph = ",".join("?" * len(tids))
    tours = [dict(r) for r in c.execute(
        f"""SELECT id, year, kind, name, continent FROM intl_tournaments
            WHERE id IN ({ph}) AND status='done'
            ORDER BY year DESC, id DESC LIMIT ?""", tids + [limit]).fetchall()]
    if not tours:
        conn.close()
        return _oly_cut[:limit]
    t_ids = [t["id"] for t in tours]
    placements = _batch_placements(t_ids, conn)

    ph2 = ",".join("?" * len(t_ids))
    # [2026-08] stage뿐 아니라 스코어까지 같이 받아서 대회별 전적(승무패)도
    # 여기서 함께 집계한다 — "결과(몇강 탈락)"와 "상세기록(몇승 몇무 몇패)"을
    # 분리해서 보여달라는 요청 대응.
    match_rows = c.execute(
        f"""SELECT tournament_id, stage, home, away, home_score, away_score
            FROM intl_matches
            WHERE tournament_id IN ({ph2}) AND (home=? OR away=?)
              AND home_score>=0""",
        t_ids + [country_name, country_name]).fetchall()
    stages_by_tid = {}
    record_by_tid = {}
    for r in match_rows:
        tid = r["tournament_id"]
        stages_by_tid.setdefault(tid, set()).add(r["stage"])
        is_home = (r["home"] == country_name)
        my_score = r["home_score"] if is_home else r["away_score"]
        opp_score = r["away_score"] if is_home else r["home_score"]
        rec = record_by_tid.setdefault(tid, {"w": 0, "d": 0, "l": 0})
        if my_score > opp_score:   rec["w"] += 1
        elif my_score < opp_score: rec["l"] += 1
        else:                      rec["d"] += 1

    # [2026-08 신설] 월드컵 예선(wc_qual)은 결승/3·4위전이 없어 _batch_placements로
    # 못 잡는다 — 본선 진출 여부는 qual_results(최종 통과국 명단)로 따로 확인.
    qual_tids = [t["id"] for t in tours if t["kind"] == "wc_qual"]
    qualified_by_tid = {}
    if qual_tids:
        for t in tours:
            if t["kind"] != "wc_qual":
                continue
            qr = c.execute(
                "SELECT 1 FROM qual_results WHERE target_year=? AND kind='world' "
                "AND country=? LIMIT 1", (t["year"], country_name)).fetchone()
            qualified_by_tid[t["id"]] = bool(qr)

    # [2026-08 신설, 신민용 리포트: "유로 예선이 종류=cont_qual 그대로 뜨고
    # 결과가 '기록 없음'으로만 뜬다"] 유로 예선(cont_qual)도 wc_qual과 완전히
    # 같은 성격(결승 없이 '본선 진출 여부'만 의미 있음)인데 이 특수 처리가
    # wc_qual만 잡고 있었다 — qual_results(kind='continent')로 통과 여부를
    # 확인하는 동일한 로직을 cont_qual에도 적용한다.
    # [2026-09 정정] 골드컵(북미) 예선도 cont_qual이지만, 그 결과는
    # intl_engine._save_qual_results에서 kind='region'으로 저장된다
    # (골드컵이 대륙컵이 아니라 지역컵 티어 소속이라서) — 조회도 맞춰준다.
    cont_qual_tids = [t["id"] for t in tours if t["kind"] == "cont_qual"]
    cont_qualified_by_tid = {}
    if cont_qual_tids:
        for t in tours:
            if t["kind"] != "cont_qual":
                continue
            _cont = (t.get("continent") or "").strip() or "유럽"
            if _cont == "북미":
                qr = c.execute(
                    "SELECT 1 FROM qual_results WHERE target_year=? AND kind='region' "
                    "AND continent=? AND country=? LIMIT 1",
                    (t["year"], _cont, country_name)).fetchone()
                cont_qualified_by_tid[t["id"]] = bool(qr)
            else:
                # [2026-10 버그수정, 신민용 리포트: "감독 상세에서 네이션스 예선이 무조건 탈락으로 뜬다"]
                # 4단계(네이션스 2년 주기) 이후 네이션스 예선(짝수 해) 통과국은 qual_results에
                # kind='nations', target_year=다음 해로 저장된다(intl_engine._save_qual_results).
                # 여기만 예전처럼 kind='continent'·같은 해로 찾아서 통과국도 전부 못 찾고
                # "조별리그 탈락"으로 떨어졌다 — 예선 순위 화면이 쓰는 _qual_passed(유로 예선 →
                # 같은 해 continent, 네이션스 예선 → 다음 해 nations, 구세이브는 같은 해 continent)로 통일.
                cont_qualified_by_tid[t["id"]] = country_name in _qual_passed(
                    conn, t["year"], "cont_qual", _cont)

    # [2026-10 U-23 올림픽] 올림픽 예선(oly_qual) 통과 여부 — 월드컵 예선과 같은 방식으로
    # qual_results(kind='olympic')를 본다.
    oly_qualified_by_tid = {}
    for t in tours:
        if t["kind"] != "oly_qual":
            continue
        qr = c.execute(
            "SELECT 1 FROM qual_results WHERE target_year=? AND kind='olympic' "
            "AND country=? LIMIT 1", (t["year"], country_name)).fetchone()
        oly_qualified_by_tid[t["id"]] = bool(qr)

    # [2026-09 신설, 신민용 리포트: "랭킹 평가전 나머지 밴드가 국가 검색에
    # 항상 '조별리그 탈락'으로만 뜬다"] power_eval_extra(라운드로빈만, KO
    # 없음 — 순수하게 승자 개념이 없는 형식)는 아래 범용 분기(stages에서
    # 최고 스테이지를 찾아 "OO 탈락"으로 표시)로는 표현이 안 된다 — 어차피
    # 모든 참가국의 stage가 "group" 하나뿐이라 다 똑같이 "조별리그 탈락"
    # 으로 뭉뚱그려졌었다. 대신 승점(승3/무1/패0)으로 실제 순위를 계산해서
    # "N위 (총 M개국 중)"으로 보여준다.
    pe_extra_tids = [t["id"] for t in tours if t["kind"] == "power_eval_extra"]
    pe_rank_by_tid = {}
    if pe_extra_tids:
        ph3 = ",".join("?" * len(pe_extra_tids))
        pe_rows = c.execute(
            f"""SELECT tournament_id, home, away, home_score, away_score
                FROM intl_matches WHERE tournament_id IN ({ph3}) AND home_score>=0""",
            pe_extra_tids).fetchall()
        pe_pts = {}
        for r in pe_rows:
            tid = r["tournament_id"]
            h, a, hs, asc = r["home"], r["away"], r["home_score"], r["away_score"]
            pe_pts.setdefault((tid, h), 0)
            pe_pts.setdefault((tid, a), 0)
            if hs > asc:
                pe_pts[(tid, h)] += 3
            elif hs < asc:
                pe_pts[(tid, a)] += 3
            else:
                pe_pts[(tid, h)] += 1
                pe_pts[(tid, a)] += 1
        for tid in pe_extra_tids:
            standings = sorted(
                ((cn, pt) for (t_id, cn), pt in pe_pts.items() if t_id == tid),
                key=lambda kv: -kv[1])
            for rank_i, (cn, _pt) in enumerate(standings, start=1):
                if cn == country_name:
                    pe_rank_by_tid[tid] = (rank_i, len(standings))
                    break
    conn.close()

    out = []
    for t in tours:
        pl = placements.get(t["id"], {})
        rec = record_by_tid.get(t["id"], {"w": 0, "d": 0, "l": 0})
        record_str = f"{rec['w']}승 {rec['d']}무 {rec['l']}패"
        rank = 0   # [2026-08 신설] 기본값 — 예선류(wc_qual/cont_qual)는
                   # "본선 최고 성적" 비교 대상이 아니라 항상 0으로 둔다.
        if t["kind"] == "wc_qual":
            # 예선은 우승/준우승 개념이 없다 — "본선 진출" 여부와 탈락 시
            # 어느 라운드(조별리그/플레이오프)에서 떨어졌는지만 의미가 있다.
            if qualified_by_tid.get(t["id"]):
                result, tier = "🎫 본선 진출", 2
            else:
                stages = stages_by_tid.get(t["id"], set())
                if "qual_po" in stages:
                    result, tier = "플레이오프 탈락", 1
                elif "qual_group" in stages:
                    result, tier = "조별리그 탈락", 1
                else:
                    result, tier = "기록 없음", 0
        elif t["kind"] == "cont_qual":
            # [2026-08 신설] 유로 예선도 wc_qual과 동일한 성격 — 본선
            # 진출/탈락만 의미 있다.
            if cont_qualified_by_tid.get(t["id"]):
                result, tier = "🎫 본선 진출", 2
            else:
                stages = stages_by_tid.get(t["id"], set())
                if "qual_group" in stages:
                    result, tier = "조별리그 탈락", 1
                else:
                    result, tier = "기록 없음", 0
        elif t["kind"] == "oly_qual":
            # [2026-10] U-23 올림픽 예선 — 경기를 치르고 떨어지면 "예선 탈락"(진출 실패와 구분).
            if oly_qualified_by_tid.get(t["id"]):
                result, tier = "🎫 본선 진출", 2
            else:
                stages = stages_by_tid.get(t["id"], set())
                if "qual_po" in stages:
                    result, tier = "예선 탈락(PO)", 1
                elif "qual_group" in stages or "qual_group2" in stages:
                    result, tier = "예선 탈락(조별)", 1
                else:
                    result, tier = "예선 탈락", 1
        elif t["kind"] == "power_eval_extra":
            # [2026-09 신설] 라운드로빈만 하는 나머지 밴드 — 승자 개념이
            # 없으므로 승점 순위를 그대로 결과로 보여준다.
            pr = pe_rank_by_tid.get(t["id"])
            if pr:
                rank_i, total = pr
                result, tier = f"{rank_i}위 ({total}개국 중)", (2 if rank_i == 1 else 1)
                rank = max(0, 100 - rank_i)
            else:
                result, tier = "기록 없음", 0
        elif pl.get("winner") == country_name:
            result, tier, rank = ("🥇 금메달" if t["kind"] == "olympic" else "🥇 우승"), 5, _PLACEMENT_RANK[5]
        elif pl.get("runner_up") == country_name:
            result, tier, rank = ("🥈 은메달" if t["kind"] == "olympic" else "🥈 준우승"), 4, _PLACEMENT_RANK[4]
        elif pl.get("third") == country_name:
            result, tier, rank = ("🥉 동메달" if t["kind"] == "olympic" else "🥉 3위"), 3, _PLACEMENT_RANK[3]
        elif pl.get("fourth") == country_name:
            result, tier, rank = "4위", 2, _PLACEMENT_RANK[2]
        else:
            stages = stages_by_tid.get(t["id"], set())
            reached = [s for s in stages if s in _STAGE_ORDER_IDX]
            if reached:
                best = max(reached, key=lambda s: _STAGE_ORDER_IDX[s])
                result, tier = f"{STAGE_KO.get(best, best)} 탈락", 1
                rank = _STAGE_RANK.get(best, 10)
            else:
                result, tier = "기록 없음", 0
        # [2026-08 버그수정, 신민용 리포트: "태국이 예선 조별리그까지 들어갔는데
        # 연도만 뜨고 대회/종류/결과가 통째로 비어있다"] intl_tournaments.name/
        # kind 컬럼엔 NOT NULL 제약이 없어서, 과거 세이브에 섞여 있던 일부
        # 레거시 행은 name이 NULL인 채로 저장돼 있었다 — QTableWidgetItem(None)에
        # PyQt가 예외를 던지면서 그 행의 연도 칸만 채워지고 나머지가 통째로
        # 빈 채로 멈췄다(콘솔에 트레이스백만 조용히 찍히고 앱은 안 죽는 PyQt
        # 특성상 원인이 안 보였음). 여기서 한 번 걸러서 항상 유효한 문자열을
        # 보장한다 — 데이터 자체가 비정상인 레거시 행이라도 화면은 안 깨지게.
        out.append({"id": t["id"], "year": t["year"],
                     "kind": t["kind"] or "?",
                     "effective_kind": _effective_kind(t["kind"] or "", t["name"] or "", t.get("year"),
                                                      t.get("continent")),
                     "name": _country_result_name(t),
                     "result": result, "tier": tier, "rank": rank,
                     "record": record_str,
                     # [2026-08 신설] 이 나라가 이 대회에서 실제로 치른 총
                     # 경기 수(승+무+패) — get_player_intl_records가 이걸
                     # 분모로 써서 "이 선수가 그 팀 전체 경기 중 몇 경기에
                     # 나갔는지"(예: 예선 6경기 중 3경기 → "3/6")를 계산한다.
                     # 대회 규정상의 총 경기 수(예: 월드컵 조별 3경기 고정)가
                     # 아니라 "이 팀이 실제로 거기까지 가며 치른" 경기 수라,
                     # 조별탈락이면 3, 16강에서 탈락이면 3+1=4가 된다.
                     "games": rec["w"] + rec["d"] + rec["l"]})
    if _oly_cut:
        out = sorted(out + _oly_cut, key=lambda x: (x["year"], x["id"]), reverse=True)[:limit]
    return out


def _oly_qual_not_entered_rows(c, country_name, entered_tids):
    """[2026-10 U-23 올림픽] 이 나라가 속한 연맹의 끝난 올림픽 예선 중 예선 명단에 없던(하위 랭킹
    컷오프로 경기 없이 탈락) 대회 → "예선 진출 실패" 줄. 본선 직행은 없으므로(개최국·자동 진출
    없음) 예선 명단에 없으면 곧 진출 실패다. 올림픽 예선이 없으면 빈 리스트."""
    try:
        quals = c.execute(
            "SELECT id, year, kind, name, continent FROM intl_tournaments "
            "WHERE kind='oly_qual' AND status='done'").fetchall()
    except Exception:
        return []
    if not quals:
        return []
    from constants import CONFEDERATIONS
    r = c.execute("SELECT continent FROM countries WHERE name=?", (country_name,)).fetchone()
    cont = (r["continent"] if r else "") or ""
    out = []
    for q in quals:
        if q["id"] in entered_tids:
            continue
        if cont not in CONFEDERATIONS.get(q["continent"] or "", [q["continent"]]):
            continue
        out.append({"id": q["id"], "year": q["year"], "kind": "oly_qual",
                    "effective_kind": "oly_qual", "name": q["name"] or "",
                    "result": "예선 진출 실패", "tier": 0, "rank": 0,
                    "record": "-", "games": 0, "not_entered": True})
    return out


def _my_intl_record_rows(c, limit=100000):
    """[2026-09 신설, 신민용 리포트 21번] my_player의 국가대표 기록을
    intl_squad 행과 **완전히 같은 키 구성**으로 만들어 돌려준다.

    my_player는 intl_squad에 안 들어가므로(그 표는 AI 전용 — 위 호출부
    주석 참고) 별도 경로에서 모은다:
      · 어떤 대회에 뽑혔나 → intl_tournaments.my_selected=1 + my_nat
      · 몇 경기 뛰었나·무슨 포지션이었나·골/도움/평점/선방/실점
        → intl_matches(is_my=1)의 my_* 컬럼 합계
    평점은 "실제로 뛴 경기"만의 평균이다(안 뛴 경기의 0이 섞이면 평균이
    부당하게 내려간다). clean_sheets는 GK로 뛰어 실점 0이었던 경기 수로
    센다 — AI 쪽 intl_squad.clean_sheets와 같은 의미다.
    slot에 그 대회에서 실제로 맡은 포지션을 채워서, 호출부의 "옛 대회 slot
    복원" 경로(resolve_intl_starter_slots, intl_squad의 player_id를 찾는다)를
    타지 않게 한다 — 내 선수는 그 표에 없으므로 그 경로로는 복원이 안 된다.
    """
    rows = []
    for t in c.execute(
            """SELECT id, year, kind, name, my_nat FROM intl_tournaments
               WHERE my_selected=1 AND my_nat IS NOT NULL AND my_nat!=''
               ORDER BY year DESC, id DESC LIMIT ?""", (limit,)).fetchall():
        ms = c.execute(
            """SELECT my_played, my_position, my_goals, my_assists, my_rating,
                      my_saves, my_conceded
               FROM intl_matches WHERE tournament_id=? AND is_my=1
               ORDER BY id""", (t["id"],)).fetchall()
        played = [m for m in ms if m["my_played"]]
        apps = len(played)
        ratings = [m["my_rating"] for m in played if (m["my_rating"] or 0) > 0]
        # 그 대회에서 마지막으로 실제 배정된 포지션(없으면 그 해 아카이브/현재값)
        pos = next((m["my_position"] for m in reversed(played) if m["my_position"]), "")
        if not pos:
            _ph = c.execute(
                "SELECT position FROM my_player_position_history WHERE year=?",
                (t["year"],)).fetchone()
            _me = c.execute("SELECT position FROM my_player WHERE id=1").fetchone()
            pos = (_ph["position"] if _ph else "") or (_me["position"] if _me else "") or ""
        rows.append({
            "tournament_id": t["id"], "country": t["my_nat"],
            "appearances": apps, "position": pos, "slot": pos,
            "starter": 1 if apps > 0 else 0,
            "rating": (sum(ratings) / len(ratings)) if ratings else 0,
            "goals": sum((m["my_goals"] or 0) for m in played),
            "assists": sum((m["my_assists"] or 0) for m in played),
            "clean_sheets": sum(1 for m in played if (m["my_conceded"] or 0) == 0
                                and (m["my_saves"] or 0) > 0),
            "saves": sum((m["my_saves"] or 0) for m in played),
            "goals_conceded": sum((m["my_conceded"] or 0) for m in played),
            "year": t["year"], "kind": t["kind"], "name": t["name"],
        })
    return rows


def get_player_intl_records(player_id, limit=100000):
    """[2026-08 신설, 신민용 요청: "선수 검색에 '예선전 탈락' 같은 개인
    기록도 표시해줘"] intl_squad(대회 내내 고정되는 26인 명단 — 2026-08
    신설, 예선→본선까지 같은 26명이 이어지도록 만든 그 테이블)에 이
    선수가 실제로 뽑혀 있던 대회만 골라 돌려준다. 대회 성적(우승/준우승/
    몇강 탈락/예선 탈락 등) 계산은 get_country_tournament_results와
    완전히 동일한 함수를 그대로 재사용한다 — "국가 검색" 탭에 뜨는
    그 나라 기록과 숫자가 어긋날 일이 없다. 거기에 이 선수 개인이
    그 대회에서 실제로 선발로 뛴 횟수(appearances, intl_squad 컬럼 —
    bump_intl_squad_appearances가 매 경기 시뮬레이션 시점에 올림)만
    얹는다.

    [예전에 이 자리에 있던 기능이 지워졌던 이유, 지금은 해소됨] 예전엔
    "이 선수가 실제로 그 나라 대표팀 명단에 뽑혔는지" 자체를 어디에도
    저장하지 않아서(국가 전체 기록을 선수 개인 기록인 것처럼 잘못
    보여주는 문제로 박스 자체를 없앴었다), intl_squad가 생기기 전까지는
    이 기능을 정확히 만들 방법이 없었다. intl_squad 도입으로 이제
    "이 선수가 실제로 이 대회 26인에 포함됐었는가"가 정확히 기록되므로
    다시 만든다.

    [여전히 남는 한계] intl_squad는 2026-08에 새로 생긴 테이블이라, 그
    이전에 이미 끝났거나 그 시점에 진행 중이던 대회는 이 선수가 그때
    명단에 뽑혔었는지 자체가 기록에 없다 — 그 이후 그 나라 포메이션
    화면을 한 번이라도 열었거나 실제 경기가 시뮬레이션된 대회부터만
    정확하다(호출부 UI가 이 한계를 안내 문구로 같이 보여준다). position도
    같은 이유로 2026-09 신설 이전 대회는 빈 값("-"로 표시) — rating/
    goals/assists와 동일하게 소급 backfill 없음(그 시점 실제 포지션이
    뭐였는지 지금 와서 정확히 복원할 방법이 없어, 지금 포지션으로
    거꾸로 채우면 오히려 틀린 값을 보여줄 위험이 있다)."""
    conn = get_conn(); c = conn.cursor()
    # [2026-09 신설, 신민용 요청: "국가대표 출전 기록에 이 당시 얘 포지션이
    # 뭐였는지도 표시해야 해"] s.position은 이 대회 26인이 처음 확정된
    # 시점의 스냅샷(database.get_or_create_intl_squad 참고) — 선수의
    # "지금" 포지션(ai_players.position, 커리어 내내 바뀔 수 있음) 대신
    # 이걸 쓰므로 옛 대회 기록의 포지션이 나중에 안 바뀐다.
    # [2026-09 버그수정, 신민용 리포트 21번: "플레이어 리그는 선수 검색에서
    # 기록되는데 국제기록이 기록이 안 돼"] 원인: intl_squad는 **AI 선수만**
    # 담는다 — my_player는 그 표에 아예 안 들어가고 별도 경로
    # (intl_tournaments.my_nat/my_selected + intl_matches.my_played)로
    # 관리된다(_my_intl_squad_entry 주석 참고 — 국가 검색 대회 스쿼드 화면에서
    # 정작 본인만 빠져 있던 것과 완전히 같은 원인이다). 그래서 내 선수
    # (MY_PLAYER_ID)로 이 함수를 부르면 squad_rows가 항상 비어서 "국가대표
    # 출전 기록 없음"만 떴다. intl_squad 행과 키 구성이 똑같은 dict를 그
    # 별도 경로에서 만들어 끼워주면, 아래 로직(대회 성적 조회·분모 계산·
    # 진행 중 대회 폴백·화면 렌더링)은 한 줄도 안 바꾸고 그대로 쓰인다.
    if player_id == MY_PLAYER_ID:
        squad_rows = _my_intl_record_rows(c, limit)
    else:
        squad_rows = [dict(r) for r in c.execute(
            """SELECT s.tournament_id, s.country, s.appearances, s.position, s.slot, s.starter,
                      s.rating, s.goals, s.assists, s.clean_sheets, s.saves, s.goals_conceded,
                      t.year, t.kind, t.name
               FROM intl_squad s JOIN intl_tournaments t ON t.id = s.tournament_id
               WHERE s.player_id=?
               ORDER BY t.year DESC, t.id DESC LIMIT ?""",
            (player_id, limit)).fetchall()]
    # [2026-10 신설, 신민용 확정 — "대표팀 후보군"] 소집 경쟁(후보군)에 들었지만
    # 최종 26인에서 빠진 대회 — 국가대표 기록에 "후보탈락" 줄로 같이 보여준다
    # (출전·성적은 "-"). 이미 그 대회 명단에 있으면(정상적으로는 없음) 넣지 않는다.
    cut_rows = []
    if player_id != MY_PLAYER_ID:
        try:
            _in_squad = {(r["tournament_id"], r["country"]) for r in squad_rows}
            cut_rows = [dict(r) for r in c.execute(
                """SELECT p.tournament_id, p.country, p.position, p.bucket, p.rank, p.score,
                          t.year, t.kind, t.name, t.continent
                   FROM intl_callup_pool p JOIN intl_tournaments t ON t.id = p.tournament_id
                   WHERE p.player_id=?
                   ORDER BY t.year DESC, t.id DESC LIMIT ?""",
                (player_id, limit)).fetchall()
                        if (r["tournament_id"], r["country"]) not in _in_squad]
        except Exception:
            cut_rows = []
    # [2026-10 U-23 올림픽] 최종 18명 바로 아래 후보 탈락 4명(oly_reserve_cut — 내 선수는
    # player_id 0). 출전·메달·병역 혜택 없이 "후보탈락" 줄만 남긴다. 표가 없으면(꺼짐) 없음.
    try:
        _in_squad2 = {(r["tournament_id"], r["country"]) for r in squad_rows}
        for r in c.execute(
                """SELECT o.tournament_id, o.country, o.position, o.category, o.rank,
                          t.year, t.kind, t.name, t.continent
                   FROM oly_reserve_cut o JOIN intl_tournaments t ON t.id = o.tournament_id
                   WHERE o.player_id=?
                   ORDER BY t.year DESC, t.id DESC LIMIT ?""",
                (0 if player_id == MY_PLAYER_ID else player_id, limit)).fetchall():
            if (r["tournament_id"], r["country"]) in _in_squad2:
                continue
            d = dict(r)
            d["bucket"], d["oly_reserve"] = d.pop("category"), True
            cut_rows.append(d)
    except Exception:
        pass
    # [2026-10-27 신설, 신민용 확정 — 국가대표 은퇴] 은퇴가 결정된 해에 "연도 | 국가대표 | 국가 | 포지션 |
    # 출전 - | 결과: 국가대표 은퇴" 한 줄(ai_nt_career — 클럽 은퇴 뒤에도 남는다). 포지션은 마지막으로 출전한
    # 대회에서 맡은 자리. 내 선수는 대상이 아니다(은퇴 경로가 따로 있음).
    nt_ret_row = None
    # [2026-12-01 신설, 신민용 요청: "선수 검색에서 플레이어 선수의 국가대표 출전 기록에도 AI처럼 연도 | 국가대표 | 내 국적 |
    # 내 포지션 | 결과: 국가대표 은퇴"] 내 선수는 은퇴를 버튼으로 하고 취소도 할 수 있어 이력(nat_retirement_log)마다
    # 한 줄 — 결과는 "국가대표 은퇴" / "국가대표 은퇴 취소". AI 줄과 같은 키(nt_retired — 출전 칸 "-").
    my_nt_rows = []
    if player_id == MY_PLAYER_ID:
        try:
            from game_engine import my_nat_retirement_rows
            for _k, _ev in enumerate(my_nat_retirement_rows()):
                my_nt_rows.append({"id": 10 ** 12 + _k, "year": _ev["year"], "kind": "nt_retire",
                                   "name": "국가대표", "country": _ev["country"], "result": _ev["result"],
                                   "record": "", "appearances": None, "position": _ev["position"] or None,
                                   "total_games": 0, "nt_retired": True, "nt_retired_age": _ev["age"],
                                   "nt_unretire": _ev["action"] == "은퇴 취소",
                                   "rating": 0, "goals": 0, "assists": 0, "clean_sheets": 0,
                                   "saves": 0, "goals_conceded": 0})
        except Exception:
            my_nt_rows = []
    if player_id != MY_PLAYER_ID:
        try:
            _nr = c.execute("SELECT country, last_position, retired_year, retired_age FROM ai_nt_career "
                            "WHERE player_id=? AND retired_year>0", (player_id,)).fetchone()
            if _nr:
                nt_ret_row = {"id": 10 ** 12, "year": _nr["retired_year"], "kind": "nt_retire",
                              "name": "국가대표", "country": _nr["country"], "result": "국가대표 은퇴",
                              "record": "", "appearances": None, "position": _nr["last_position"] or None,
                              "total_games": 0, "nt_retired": True, "nt_retired_age": _nr["retired_age"],
                              "rating": 0, "goals": 0, "assists": 0, "clean_sheets": 0,
                              "saves": 0, "goals_conceded": 0}
        except Exception:
            nt_ret_row = None
    conn.close()
    if not squad_rows and not cut_rows:
        _only = ([nt_ret_row] if nt_ret_row else []) + my_nt_rows
        _only.sort(key=lambda x: (x["year"], x["id"]), reverse=True)
        return _only

    # [2026-09 신설, 신민용 리포트: "국가 검색 대회 포메이션에선 LW에 있는데
    # 선수 검색에선 CM으로 뜬다"] s.slot(그 대회에서 실제로 맡은 자리)이
    # 아직 안 채워진 옛 대회만 골라 한 번 복원한다 — 대회 하나당 쿼리가
    # 늘어나지 않도록, 필요한 대회 전부를 IN 한 방으로 읽어 나라별로
    # 묶은 뒤 intl_engine에 넘긴다(복원 결과는 그 안에서 저장되므로 이
    # 경로는 선수당·대회당 딱 한 번만 돈다).
    _slot_by_key = {}   # (tournament_id, country) -> {player_id: slot}
    _need = sorted({(r["tournament_id"], r["country"]) for r in squad_rows
                    if r.get("starter") and not (r.get("slot") or "")})
    if _need:
        from intl_engine import resolve_intl_starter_slots
        _tids = sorted({tid for tid, _cn in _need})
        _cn2 = get_conn()
        _ph = ",".join("?" * len(_tids))
        _all = [dict(r) for r in _cn2.execute(
            f"""SELECT tournament_id, country, player_id AS id, position, starter, slot
                FROM intl_squad WHERE tournament_id IN ({_ph})""", _tids).fetchall()]
        _cn2.close()
        _by_key = {}
        for r in _all:
            _by_key.setdefault((r["tournament_id"], r["country"]), []).append(r)
        for key in _need:
            try:
                _slot_by_key[key] = resolve_intl_starter_slots(
                    key[0], key[1], _by_key.get(key, []))
            except Exception:
                _slot_by_key[key] = {}   # 복원 실패해도 표는 떠야 한다

    # 국가별로 모아 get_country_tournament_results를 국가당 한 번만 호출
    # (한 선수가 복수 국적으로 서로 다른 나라 대표팀에 뽑힌 적이 있을 수
    # 있음 — 국가별로 결과 목록이 다르므로 따로 조회).
    countries = {r["country"] for r in squad_rows} | {r["country"] for r in cut_rows}
    results_by_key = {}
    for country in countries:
        _need_t = ({r["tournament_id"] for r in squad_rows if r["country"] == country}
                   | {r["tournament_id"] for r in cut_rows if r["country"] == country})
        for res in get_country_tournament_results(country, limit=limit, only_tids=_need_t):
            results_by_key[(res["id"], country)] = res

    # [2026-08 신설, 신민용 요청: "출전/전체 경기 형식으로 — 여기서 전체
    # 경기는 대회 규정상 경기 수가 아니라 이 팀이 거기까지 가면서 실제로
    # 치른 경기 수(예선 6경기면 3/6, 조별탈락 뒤 16강까지 갔으면 4경기)"]
    # get_country_tournament_results가 이미 계산해 둔 "games"(그 대회에서
    # 그 나라가 실제로 치른 승+무+패 총합)를 분모로 그대로 쓴다. 아직
    # 진행 중이라 그 함수가 못 잡은 대회(status!='done')만 여기서 직접
    # intl_matches를 세어 분모를 구한다.
    conn2 = get_conn(); c2 = conn2.cursor()

    out = []
    for r in squad_rows:
        # [2026-09 신설, 신민용 요청: "국가대표에도 평점이랑 골 어시 이런걸
        # 넣고 싶어"] ai_lifecycle._snapshot_intl_season_ratings가 그 대회
        # 종료 시즌에 한 번 채워둔 값 — 아직 대회가 안 끝났거나(그 시즌
        # 오프시즌 전) 이 기능 신설 이전 대회는 0("-"로 표시, 소급 불가
        # 원칙은 클럽 기록과 동일).
        _stat = {"rating": r.get("rating") or 0, "goals": r.get("goals") or 0,
                 "assists": r.get("assists") or 0, "clean_sheets": r.get("clean_sheets") or 0,
                 "saves": r.get("saves") or 0, "goals_conceded": r.get("goals_conceded") or 0}
        # [2026-09 수정] "이 당시 맡은 포지션"은 주포지션 스냅샷(position)이
        # 아니라 그 대회에서 실제로 배정된 자리(slot)다 — 주포 CM인 선수가
        # 대표팀에선 LW로 뛰는 건 흔하고, 국가 검색의 대회 포메이션 화면도
        # 그 자리를 보여준다. 벤치(배정 자체가 없음)와 복원 불가한 옛
        # 대회만 예전처럼 주포지션 스냅샷으로 폴백한다.
        _slot = (r.get("slot") or "") or _slot_by_key.get(
            (r["tournament_id"], r["country"]), {}).get(player_id, "")
        _position = _slot or r.get("position") or None
        res = results_by_key.get((r["tournament_id"], r["country"]))
        if res:
            out.append({**res, "country": r["country"], "appearances": r["appearances"],
                        "position": _position,
                        "total_games": res.get("games", 0), **_stat})
        else:
            # get_country_tournament_results는 완료된(status='done') 대회만
            # 잡는다 — 아직 진행 중인 대회는 최소 정보만 채워서 보여준다.
            n_games = c2.execute(
                """SELECT COUNT(*) n FROM intl_matches
                   WHERE tournament_id=? AND home_score!=-1 AND (home=? OR away=?)""",
                (r["tournament_id"], r["country"], r["country"])).fetchone()["n"]
            out.append({"id": r["tournament_id"], "year": r["year"],
                        "kind": r["kind"] or "?", "name": r["name"] or "?",
                        "country": r["country"], "result": "진행 중",
                        "record": "", "appearances": r["appearances"], "position": _position,
                        "total_games": n_games, **_stat})
    conn2.close()
    for r in cut_rows:
        res = results_by_key.get((r["tournament_id"], r["country"]))
        _nm = (res.get("name") if res else None) or _country_result_name(r)
        out.append({"id": r["tournament_id"], "year": r["year"], "kind": r["kind"] or "?",
                    "name": _nm, "country": r["country"], "result": "후보탈락",
                    "record": "", "appearances": None, "position": r.get("position") or None,
                    "total_games": 0, "callup_cut": True,
                    "callup_bucket": r.get("bucket"), "callup_rank": r.get("rank"),
                    **({"oly_reserve": True} if r.get("oly_reserve") else {}),   # [2026-10] 올림픽 후보 탈락만 키를 단다
                    "rating": 0, "goals": 0, "assists": 0, "clean_sheets": 0,
                    "saves": 0, "goals_conceded": 0})
    if nt_ret_row:
        out.append(nt_ret_row)   # id 10**12 — 내림차순 정렬에서 그 해 맨 위(그 해 대회가 끝난 뒤 결정)
    out.extend(my_nt_rows)       # [2026-12-01] 내 선수 은퇴·은퇴 취소 — 같은 해 대회 줄보다 위
    out.sort(key=lambda x: (x["year"], x["id"]), reverse=True)
    return out


def get_intl_callup_pool(tournament_id, country_name):
    """[2026-10 신설, 신민용 확정 — "대표팀 후보군"] 이 대회 선발 당시 실제 소집
    경쟁에 들어왔지만 최종 명단에서 빠진 선수(database.intl_callup_pool, 선발 시점
    저장 — 현재 기준 재계산이 아니다). 반환: [(그룹, [선수 dict, ...]), ...] —
    그룹 순서 GK/CB/LB/RB/DM/CM/AM/LW/RW/ST, 그룹 안은 그때 점수 순위.
    선수 dict: id, display_name, position(당시), score, rank, ovr/club(지금, 은퇴면
    마지막 소속), retired."""
    from constants import ai_player_code
    from database import get_ai_player_custom_names
    from intl_engine import INTL_CALLUP_BUCKETS
    conn = get_conn(); c = conn.cursor()
    # [2026-11-15 신민용 요청: "LB 후보 = 주포가 LB인 선수가 아니라 국대에서 그 자리로 쓸 후보"] 선발 그룹별
    # 후보 라인(intl_callup_role_pool)이 있으면 그걸 보여준다 — 그룹 = 실제 선발 경쟁 단위(GK/CB/풀백/중앙
    # 미드/공격형 미드/윙어/스트라이커), 주포가 달라도 그 그룹 경쟁에 들어온 선수 포함. 이 기록이 생기기 전
    # 대회는 예전 표(주포 기준 intl_callup_pool)로.
    _role_mode = False
    rows = []
    try:
        try:
            rows = [dict(r) for r in c.execute(
                "SELECT COALESCE(NULLIF(card, ''), grp) AS bucket, grp, quota, rank, player_id, score, position, "
                "fit, via FROM intl_callup_role_pool WHERE tournament_id=? AND country=? ORDER BY bucket, rank",
                (tournament_id, country_name)).fetchall()]
        except Exception:      # card 칸이 생기기 전 표(같은 날 앞선 버전)
            rows = [dict(r) for r in c.execute(
                "SELECT grp AS bucket, grp, quota, rank, player_id, score, position, fit, via "
                "FROM intl_callup_role_pool WHERE tournament_id=? AND country=? ORDER BY grp, rank",
                (tournament_id, country_name)).fetchall()]
        _role_mode = bool(rows)
    except Exception:
        rows = []
    # [2026-11-29 버그수정, 신민용 리포트: "1990 일본 대표팀 후보 라인을 누르면 플레이어 이름만 뜬다"]
    # 지금 선발기(intl_squad_v4)는 선발 그룹별 후보 라인을 채우지 않는다(후보군은 예전 표 intl_callup_pool에만
    # 저장) — 그런데 내 줄·부상 대체·측면 보정·승계 보충 줄은 따로 들어가서, 그 몇 줄만 있는 표를 "후보 라인
    # 있음"으로 보고 75명 후보군 대신 1명만 보여 줬다. 선발 때 저장된 AI 후보 줄이 하나라도 있을 때만 이 표를
    # 쓰고, 아니면 예전 표로 보여 주며 내 줄(점수 포함)은 그 표의 내 그룹에 끼워 넣는다.
    _PATCH_VIAS = ("injury_fill", "side_fix", "inherit_fill", "me_noscore")
    _my_role_rows = []
    if _role_mode and not any(r["player_id"] != MY_PLAYER_ID and (r.get("via") or "") not in _PATCH_VIAS
                              for r in rows):
        _my_role_rows = [r for r in rows if r["player_id"] == MY_PLAYER_ID]
        rows, _role_mode = [], False
    if not rows:
        try:
            rows = [dict(r) for r in c.execute(
                "SELECT bucket, rank, player_id, score, position FROM intl_callup_pool "
                "WHERE tournament_id=? AND country=? ORDER BY bucket, rank",
                (tournament_id, country_name)).fetchall()]
        except Exception:
            rows = []
    # [2026-11-15 신민용 리포트: "최종 국대 인원엔 플레이어가 있는데 후보 라인엔 없다"] 내 선수(MY_PLAYER_ID)는
    # intl_squad가 아니라 my_player로 관리된다 — 이 대회에 실제로 뽑혔는지는 _my_intl_squad_entry로 본다.
    # 선발 그룹 기록에 내 줄이 있으면 그대로, 없는데 뽑혔으면(예선 후보 라인을 물려받은 본선 등) 내 주포 카드
    # 맨 끝에 점수 없이 붙인다.
    _me_entry = None
    if _role_mode:
        try:
            _me_entry = _my_intl_squad_entry(conn, tournament_id, country_name)
        except Exception:
            _me_entry = None
        if _me_entry and not any(r["player_id"] == MY_PLAYER_ID for r in rows):
            try:
                from intl_engine import _intl_role_card
                from constants import INTL_POSITION_TO_GROUP
                _mp = conn.execute("SELECT position, foot FROM my_player WHERE id=1").fetchone()
                _mpos = (_mp["position"] if _mp else "") or "CM"
                _g = INTL_POSITION_TO_GROUP.get(_mpos) or "CM"
                _card = _intl_role_card(_g, {"position": _mpos, "foot": _mp["foot"] if _mp else ""})
                _rk = 1 + max([r["rank"] for r in rows if r["bucket"] == _card] or [0])
                rows.append({"bucket": _card, "grp": _g, "quota": 0, "rank": _rk, "player_id": MY_PLAYER_ID,
                             "score": None, "position": _mpos, "fit": 1.0, "via": "me_noscore"})
            except Exception:
                pass
    elif rows and not any(r["player_id"] == MY_PLAYER_ID for r in rows):
        # [2026-11-29] 예전 표(주포 기준 그룹)로 보여 줄 때도 내가 이 대회에 뽑혔으면 내 주포 그룹에 넣는다 —
        # 선발 점수가 남아 있으면(내 후보 라인 줄) 그 점수 순서 자리에, 없으면 그 그룹 맨 끝에 점수 없이.
        try:
            _me_entry = _my_intl_squad_entry(conn, tournament_id, country_name)
        except Exception:
            _me_entry = None
        if _me_entry or _my_role_rows:
            from intl_engine import _INTL_CALLUP_BUCKET_OF
            _src = _my_role_rows[0] if _my_role_rows else None
            _mpos = (_src or {}).get("position") or ""
            if not _mpos:
                _mp = conn.execute("SELECT position FROM my_player WHERE id=1").fetchone()
                _mpos = (_mp["position"] if _mp else "") or "CM"
            _b = _INTL_CALLUP_BUCKET_OF.get(_mpos, "CM")
            _sc = (_src or {}).get("score")
            _same = [r for r in rows if r["bucket"] == _b]
            if _sc is not None:
                _rk = 1 + sum(1 for r in _same if (r["score"] or 0) > _sc)
                for r in _same:
                    if r["rank"] >= _rk:
                        r["rank"] += 1
            else:
                _rk = 1 + max([r["rank"] for r in _same] or [0])
            rows.append({"bucket": _b, "rank": _rk, "player_id": MY_PLAYER_ID, "score": _sc,
                         "position": _mpos, "via": "" if _sc is not None else "me_noscore"})
    if not rows:
        conn.close()
        return []
    ids = list(dict.fromkeys(r["player_id"] for r in rows))   # 선발 그룹 모드는 한 선수가 두 그룹에 나올 수 있다
    ph = ",".join("?" * len(ids))
    info = {r["id"]: dict(r) for r in c.execute(
        f"""SELECT ap.id, ap.ovr, t.name AS club FROM ai_players ap
            LEFT JOIN teams t ON t.id = ap.team_id WHERE ap.id IN ({ph})""", ids)}
    _miss = [i for i in ids if i not in info]
    if _miss:
        ph2 = ",".join("?" * len(_miss))
        for r in c.execute(f"SELECT id, ovr, last_team_name AS club FROM ai_players_retired "
                           f"WHERE id IN ({ph2})", _miss):
            d = dict(r); d["retired"] = True
            info[r["id"]] = d
    # [2026-10] 그 대회 최종 명단에 든 선수(이름 금색 표시용 — 화면에 글자로는 안 쓴다).
    _picked = {r[0] for r in conn.execute(
        "SELECT player_id FROM intl_squad WHERE tournament_id=? AND country=?",
        (tournament_id, country_name))}
    # [2026-10] 소속은 지금이 아니라 소집 당시(은퇴 표시도 하지 않는다 — 그때는 현역이었다).
    try:
        _pt = _intl_selection_point(conn, tournament_id, country_name)
        _then = _players_club_at(conn, ids, _pt[0], _pt[1]) if _pt else {}
    except Exception:
        _then = {}
    for _pid, _c in _then.items():
        if _pid in info:
            info[_pid] = dict(info[_pid], club=_c.get("club") or "", retired=False)
        else:
            info[_pid] = {"club": _c.get("club") or ""}
    conn.close()
    names = get_ai_player_custom_names(ids)
    by_b = {}
    _quota = {}
    _grp_of = {}
    for r in rows:
        inf = info.get(r["player_id"], {})
        if _role_mode:
            _quota[r["bucket"]] = r.get("quota") or 0
            _grp_of[r["bucket"]] = r.get("grp") or r["bucket"]
        if r["player_id"] == MY_PLAYER_ID:
            # 내 선수 — 뽑혔는지는 이 대회 실제 발탁, 이름·소속은 그 대회 당시 값(_my_intl_squad_entry).
            by_b.setdefault(r["bucket"], []).append({
                "id": MY_PLAYER_ID, "picked": _me_entry is not None,
                "display_name": (_me_entry or {}).get("display_name") or "나",
                "position": r["position"] or "", "score": r["score"] or 0.0, "rank": r["rank"],
                "fit": r.get("fit"), "via": r.get("via") or "", "ovr": (_me_entry or {}).get("ovr"),
                "club": (_me_entry or {}).get("club") or "", "retired": False, "is_me": True})
            continue
        by_b.setdefault(r["bucket"], []).append({
            "id": r["player_id"], "picked": r["player_id"] in _picked,
            "display_name": names.get(r["player_id"]) or ai_player_code(r["player_id"]),
            "position": r["position"] or "", "score": r["score"] or 0.0, "rank": r["rank"],
            "fit": r.get("fit"), "via": r.get("via") or "",
            "ovr": inf.get("ovr"), "club": inf.get("club") or "", "retired": bool(inf.get("retired"))})
    if _role_mode:
        # [2026-11-15 개정, 신민용 요청] 카드 = 국대에서 쓰는 자리(GK/CB/LB/RB/CDM/CM/CAM/LW/RW/ST). 한 자리가
        # 한 선발 그룹이면 "ST (정원 2)", 좌우·CDM/CM처럼 두 자리가 한 그룹 정원을 나눠 쓰면 뽑힌 수만 "LB (선발 2)"
        # (그룹 정원은 표시하지 않는다 — 신민용 요청).
        out = []
        _keys = [k for k in INTL_CALLUP_ROLE_CARDS if k in by_b] + \
                [k for k in by_b if k not in INTL_CALLUP_ROLE_CARDS]
        for k in _keys:
            lst = sorted(by_b[k], key=lambda x: x["rank"])
            _q = _quota.get(k) or 0
            _g = _grp_of.get(k, k)
            if _g in INTL_CALLUP_SPLIT_GROUPS and k in INTL_CALLUP_ROLE_CARDS:
                _n = sum(1 for x in lst if x["picked"])
                label = f"{k} (선발 {_n})"
            else:
                label = (k if k in INTL_CALLUP_ROLE_CARDS else INTL_CALLUP_ROLE_LABEL.get(k, k)) + \
                        (f" (정원 {_q})" if _q else "")
            out.append((label, lst))
        return out
    return [(b, sorted(by_b[b], key=lambda x: x["rank"])) for b in INTL_CALLUP_BUCKETS if b in by_b]


# [2026-11-15] 선발 그룹별 후보 라인 표시 순서·이름(constants.INTL_POSITION_GROUPS의 그룹 → 국대 자리).
INTL_CALLUP_ROLE_GROUPS = ("GK", "CB", "FB", "CM", "AM", "WG", "ST")
INTL_CALLUP_ROLE_CARDS = ("GK", "CB", "LB", "RB", "CDM", "CM", "CAM", "LW", "RW", "ST")
INTL_CALLUP_SPLIT_GROUPS = ("FB", "CM", "WG")   # 두 자리가 한 그룹 정원을 나눠 쓰는 그룹
INTL_CALLUP_ROLE_LABEL = {"GK": "GK", "CB": "CB", "FB": "LB·RB", "CM": "CDM·CM", "AM": "CAM",
                          "WG": "LW·RW", "ST": "ST·CF"}


def _ovr_hist_is_season_start():
    import constants as _Cov
    return bool(getattr(_Cov, "OVR_HIST_SEASON_START", False))


def _start_ovr_src_year(year, cur_y=None):
    """[2026-10 신설, 신민용 확정: "그 해 OVR = 그 해 시즌 시작 시점 OVR, 전년도 기록이 없는 첫해는 -"]
    화면에 보이는 연도 year의 "시즌 시작 OVR"이 들어 있는 OVR 이력(ai_player_ovr_history/
    my_player_ovr_history)의 기록 연도를 돌려준다.

    이력의 Y년 행은 Y시즌을 마친 뒤(오프시즌 성장·나이+1 직후, ai_lifecycle.run_ai_offseason /
    game_engine._end_of_season) 찍힌다 — 즉 Y+1시즌을 시작할 때의 값이다. 그래서 Y년 시즌 시작
    OVR은 Y−1년 행이다. 예외 하나: 세이브 첫해(시작 연도)가 아직 진행 중이면 시작 연도 행은 게임
    시작 때 깔아 둔 시드(database.seed_initial_ovr_history — 그 해 시즌 시작 값)이고 아직 덮이지
    않았으므로 그대로 쓴다. 첫 시즌이 끝나면 그 행은 오프시즌 값으로 덮여 다음 해 몫이 되고,
    첫해는 전년도 기록이 없어 "-"가 된다.

    [2026-10 constants.OVR_HIST_SEASON_START] 켜져 있으면 이력의 Y년 행 자체가 Y년 시즌 시작 OVR로
    저장되므로(오프시즌 끝에 다음 해 연도로 기록, 시작 연도 시드도 안 덮임) 당겨 읽지 않고 그 해 행을
    그대로 쓴다."""
    year = int(year)
    if _ovr_hist_is_season_start():
        return year
    if cur_y is None:
        cur_y = get_current_game_year()
    try:
        from database import get_game_start_year
        start_y = get_game_start_year()
    except Exception:
        start_y = None
    if start_y is not None and cur_y is not None and year == int(start_y) == int(cur_y):
        return year
    return year - 1


def season_start_ovr_map(rec, cur_y=None):
    """{이력 기록 연도: OVR} → {화면 연도: 그 해 시즌 시작 OVR}. _start_ovr_src_year와 같은 규칙."""
    if not rec:
        return {}
    if _ovr_hist_is_season_start():
        return dict(rec)
    if cur_y is None:
        cur_y = get_current_game_year()
    out = {int(y) + 1: v for y, v in rec.items()}
    if cur_y is not None:
        src = _start_ovr_src_year(cur_y, cur_y)
        if src == cur_y and cur_y in rec:   # 첫해 진행 중 — 시작 연도 시드
            out[cur_y] = rec[cur_y]
    return out


def get_players_year_ovr(player_ids, year):
    """[2026-10 신설, 신민용 리포트: "감독 검색 후보 라인 등에서 지금 OVR이 뜨는데 그 당시 OVR로 —
    2000년 대회면 지금이 2003년이어도 2000년 OVR"] 선수 id 목록 → {id: 그 해 OVR}.
    선수 검색 연도별 기록과 같은 기준을 쓴다 — [2026-10 변경, 신민용 확정] 그 해 "시즌 시작" OVR
    (_start_ovr_src_year: 전년도 이력 행). 그 해 시즌 시작 기록이 없는 선수는, 올해(진행 중인
    시즌)라면 올 시즌 도중 새로 생긴 선수이므로 지금 OVR(현역은 ai_players, 은퇴는 은퇴 스냅샷)로
    대신하고, 지난해라면 값을 넣지 않는다 — 지금 값을 그 당시 값처럼 보여주지 않기 위해서다.
    내 선수(MY_PLAYER_ID)는 my_player_ovr_history(같은 기준)."""
    ids = [int(i) for i in player_ids if i is not None]
    if not ids or year is None:
        return {}
    year = int(year)
    out = {}
    conn = get_conn()
    try:
        cur_y = get_current_game_year()
        src_y = _start_ovr_src_year(year, cur_y)
        ai_ids = [i for i in ids if i != MY_PLAYER_ID and i > 0]
        for k in range(0, len(ai_ids), 500):
            part = ai_ids[k:k + 500]
            ph = ",".join("?" * len(part))
            for r in conn.execute(f"SELECT player_id, ovr FROM hist.ai_player_ovr_history "
                                  f"WHERE year=? AND player_id IN ({ph})", (src_y, *part)):
                out[r["player_id"]] = r["ovr"]
            if year >= cur_y:
                miss = [i for i in part if i not in out]
                if miss:
                    ph2 = ",".join("?" * len(miss))
                    for r in conn.execute(f"SELECT id, ovr FROM ai_players WHERE id IN ({ph2})", miss):
                        out.setdefault(r["id"], r["ovr"])
                    miss = [i for i in miss if i not in out]
                    if miss:
                        ph3 = ",".join("?" * len(miss))
                        for r in conn.execute(f"SELECT id, ovr FROM ai_players_retired "
                                              f"WHERE id IN ({ph3})", miss):
                            out.setdefault(r["id"], r["ovr"])
        if MY_PLAYER_ID in ids:
            try:
                r = conn.execute("SELECT ovr FROM my_player_ovr_history WHERE year=?", (src_y,)).fetchone()
                if r:
                    out[MY_PLAYER_ID] = r["ovr"]
                elif year >= cur_y:
                    r = conn.execute("SELECT ovr FROM my_player WHERE id=1").fetchone()
                    if r:
                        out[MY_PLAYER_ID] = r["ovr"]
            except Exception:
                pass
    finally:
        conn.close()
    return out


# [2026-10 신설, 신민용 리포트: "감독 검색에서 이전 국제대회 최종 인원 팀이 현재 팀으로 뜬다 —
# 뽑혔을 당시 팀으로. OVR·팀뿐 아니라 포메 이런 것도 다 그 당시로(2004년에 2000년을 보면 2000년
# 기록으로)"] 국제대회 명단 화면(감독 검색 최종 인원·후보군·U-23 후보 탈락, 국가 검색 대회 스쿼드)이
# 쓰는 "그 대회 소집 당시" 값. 새 표·새 컬럼 없이 기존 이적 기록(ai_transfer_log + archive — 선수
# 검색 연도별 소속과 같은 근거)으로 재구성하므로 옛 세이브에도 그대로 맞는다.
_INTL_QUAL_KINDS = ("wc_qual", "cont_qual", "oly_qual")


def _intl_selection_point(conn, tournament_id, country_name):
    """(연도, 주차) — 그 대회에서 그 나라 명단이 확정된 시점. 명단은 그 나라 첫 경기 때 뽑히므로
    (database.get_or_create_intl_squad) 첫 경기 주차를 쓰고, 경기 기록이 없으면 대회 종류로
    정한다(예선 = 중간 휴식기 INTL_QUAL_WEEK, 본선 = 소집 주 INTL_CALLUP_WEEK). 대회가 없으면 None."""
    t = conn.execute("SELECT year, kind FROM intl_tournaments WHERE id=?", (tournament_id,)).fetchone()
    if not t or t["year"] is None:
        return None
    wk = None
    try:
        r = conn.execute("SELECT MIN(week) FROM intl_matches WHERE tournament_id=? "
                         "AND (home=? OR away=?) AND week IS NOT NULL",
                         (tournament_id, country_name, country_name)).fetchone()
        wk = r[0] if r else None
    except Exception:
        wk = None
    if not wk:
        from constants import INTL_QUAL_WEEK, INTL_CALLUP_WEEK
        wk = INTL_QUAL_WEEK if (t["kind"] or "") in _INTL_QUAL_KINDS else INTL_CALLUP_WEEK
    return int(t["year"]), int(wk)


def _players_club_at(conn, player_ids, year, week):
    """AI 선수 id 목록 → {id: {"team_id", "club", "club_tier", "club_country"}} — (year, week) 시점 소속.

    이적 발효 시점은 get_ai_player_team_timeline과 같은 규칙: 겨울 이적시장(is_mid_season=1)은 그 해
    후반기 시작 주(SECOND_HALF_START), 오프시즌 이적(is_mid_season=0 — 1군 콜업 포함)은 다음 해
    시작. 그 시점까지 발효된 마지막 이적의 도착 팀, 그 전 이적이 없으면 첫 이적의 출발 팀, 이적 기록이
    아예 없으면 지금 팀(은퇴자는 마지막 팀). 리그 등급·나라는 그 해 리그 순위표(hist.league_season_
    standings)의 리그를 먼저 보고, 없으면 그 팀의 지금 리그.
    [한계] 1군 콜업(43~52주)은 주차가 기록되지 않아 본선 소집(45주)과 순서를 가릴 수 없다 — 선수
    검색 연도별 소속과 같게 다음 해부터로 본다(같은 구단의 산하팀↔1군 차이만 생긴다)."""
    from constants import SECOND_HALF_START
    ids = sorted({int(i) for i in player_ids if i is not None and int(i) > 0})
    if not ids:
        return {}
    target = (int(year), int(week))
    logs = {}
    for k in range(0, len(ids), 400):
        part = ids[k:k + 400]
        ph = ",".join("?" * len(part))
        for tbl in ("ai_transfer_log", "ai_transfer_log_archive"):
            try:
                for r in conn.execute(
                        f"SELECT id, player_id, year, is_mid_season, from_team_id, to_team_id, "
                        f"(transfer_type = '1군 콜업') AS is_callup FROM {tbl} "
                        f"WHERE player_id IN ({ph})", part):
                    logs.setdefault(r["player_id"], []).append(r)
            except Exception:
                pass

    def _eff(r):
        if r["is_mid_season"]:
            return (r["year"], SECOND_HALF_START, 1, r["id"])
        return (r["year"] + 1, 0, 0 if r["is_callup"] else 1, r["id"])

    team_of = {}
    for pid in ids:
        lst = sorted(logs.get(pid, []), key=_eff)
        if not lst:
            continue
        done = [r for r in lst if _eff(r)[:2] <= target]
        team_of[pid] = done[-1]["to_team_id"] if done else lst[0]["from_team_id"]
    miss = [i for i in ids if not team_of.get(i)]
    retired_name = {}
    if miss:
        ph = ",".join("?" * len(miss))
        for r in conn.execute(f"SELECT id, team_id FROM ai_players WHERE id IN ({ph})", miss):
            if r["team_id"]:
                team_of[r["id"]] = r["team_id"]
        miss = [i for i in miss if not team_of.get(i)]
        if miss:
            ph = ",".join("?" * len(miss))
            try:
                for r in conn.execute(f"SELECT id, last_team_id, last_team_name FROM ai_players_retired "
                                      f"WHERE id IN ({ph})", miss):
                    if r["last_team_id"]:
                        team_of[r["id"]] = r["last_team_id"]
                    retired_name[r["id"]] = r["last_team_name"] or ""
            except Exception:
                pass
    tids = sorted({t for t in team_of.values() if t})
    tinfo = {}
    if tids:
        ph = ",".join("?" * len(tids))
        for r in conn.execute(
                f"""SELECT t.id, t.name, l.tier, l.name AS lname, cn.name AS cname FROM teams t
                    LEFT JOIN leagues l ON l.id = t.league_id
                    LEFT JOIN countries cn ON cn.id = l.country_id WHERE t.id IN ({ph})""", tids):
            # [2026-10] club_league — 간단 변경 창 "리그(당시)" 줄(그 해 순위표의 리그가 있으면 그쪽).
            tinfo[r["id"]] = {"club": r["name"] or "", "club_tier": r["tier"], "club_country": r["cname"],
                              "club_league": r["lname"] or ""}
        try:
            for r in conn.execute(
                    f"""SELECT s.team_id, l.tier, l.name AS lname, cn.name AS cname
                        FROM hist.league_season_standings s JOIN leagues l ON l.id = s.league_id
                        LEFT JOIN countries cn ON cn.id = l.country_id
                        WHERE s.year=? AND s.team_id IN ({ph})""", (int(year), *tids)):
                if r["team_id"] in tinfo:
                    tinfo[r["team_id"]].update(club_tier=r["tier"], club_country=r["cname"],
                                               club_league=r["lname"] or "")
        except Exception:
            pass
    out = {}
    for pid in ids:
        tid = team_of.get(pid)
        if tid and tid in tinfo:
            out[pid] = dict(tinfo[tid], team_id=tid)
        elif retired_name.get(pid):
            out[pid] = {"team_id": tid, "club": retired_name[pid], "club_tier": None, "club_country": None}
    # [2026-11-29 신민용 요청] 그때 소속이 가상 유스(리그 없는 "리버풀 유스" 행)면 "리버풀 U-21"처럼 — 규칙은
    # virtual_youth.display_label(U-18/U-21 나눔이 켜져 있으면 그 시점 나이로).
    try:
        from youth import virtual_youth as _vy
        _vset = _vy.vids(conn)
        _yp = [pid for pid, d in out.items() if d.get("team_id") in _vset]
        if _yp:
            _age_then = {}
            import constants as _Cvy
            if getattr(_Cvy, "VY_GEN_V3", False):
                _cy = get_current_game_year()
                ph = ",".join("?" * len(_yp))
                for r in conn.execute(f"SELECT id, age FROM ai_players WHERE id IN ({ph})", _yp):
                    if r["age"] is not None and _cy is not None:
                        _age_then[r["id"]] = int(r["age"]) - max(0, int(_cy) - int(year))
                for r in conn.execute(f"SELECT id, age, {RETIRED_AGE_REF_SQL} AS retirement_year "
                                      f"FROM ai_players_retired WHERE id IN ({ph})", _yp):
                    if r["age"] is not None and r["retirement_year"] is not None and r["id"] not in _age_then:
                        _age_then[r["id"]] = int(r["age"]) - max(0, int(r["retirement_year"]) - int(year))
            for pid in _yp:
                _lb = _vy.display_label(conn, out[pid]["team_id"], _age_then.get(pid))
                if _lb:
                    out[pid] = dict(out[pid], club=_lb)
    except Exception:
        pass
    return out


def _my_club_at_year(conn, year):
    """[2026-11 신설] 내 선수의 그 해 소속(커리어 기록 career_entries — 그 해에 걸친 마지막 재직 기록) →
    {"team_id": None, "club", "club_tier", "club_country", "club_league"} 또는 None. 나라는 그 팀이 속한 리그의
    나라(teams → leagues → countries — 팀 id가 없는 옛 기록이면 None). 예전 두 호출부(국가대표 소집 당시
    소속·대회 명단의 내 선수 줄)가 따로 하던 조회를 합친 것 — 팀 이름·몇 부는 예전과 같은 값."""
    _ce = conn.execute(
        "SELECT team_id, team_name, tier, league_name FROM career_entries "
        "WHERE start_year<=? AND (end_year IS NULL OR end_year=0 OR end_year>=?) "
        "ORDER BY id DESC LIMIT 1", (year, year)).fetchone()
    if not _ce:
        return None
    country = None
    if _ce["team_id"]:
        try:
            _r = conn.execute("SELECT cn.name FROM teams t JOIN leagues l ON l.id = t.league_id "
                              "JOIN countries cn ON cn.id = l.country_id WHERE t.id=?", (_ce["team_id"],)).fetchone()
            country = _r[0] if _r else None
        except Exception:
            country = None
    return {"team_id": None, "club": _ce["team_name"] or "", "club_tier": _ce["tier"],
            "club_country": country, "club_league": _ce["league_name"] or ""}


def get_intl_squad_clubs_at_selection(tournament_id, country_name, player_ids):
    """{선수 id: 소집 당시 소속 dict} — _players_club_at 참고. 내 선수(MY_PLAYER_ID)는 커리어
    기록(career_entries)의 그 해 소속."""
    conn = get_conn()
    try:
        pt = _intl_selection_point(conn, tournament_id, country_name)
        if pt is None:
            return {}
        out = _players_club_at(conn, player_ids, pt[0], pt[1])
        if MY_PLAYER_ID in set(player_ids or []):
            try:
                _me = _my_club_at_year(conn, pt[0])
                if _me:
                    out[MY_PLAYER_ID] = _me
            except Exception:
                pass
        return out
    finally:
        conn.close()


def get_country_year_callup_tournaments(country_name, year):
    """[2026-10 신설] 그 해 이 나라가 26인을 소집한 대회 목록 [(tournament_id, 표시명)] —
    감독 검색 대표팀 줄의 "후보 라인 / 최종 국대 인원" 버튼용(대회 순서 = id 순)."""
    conn = get_conn()
    try:
        rows = [dict(r) for r in conn.execute(
            """SELECT DISTINCT t.id, t.year, t.kind, t.name, t.continent
               FROM intl_squad s JOIN intl_tournaments t ON t.id = s.tournament_id
               WHERE s.country=? AND t.year=? ORDER BY t.id""", (country_name, year)).fetchall()]
    finally:
        conn.close()
    return [(r["id"], _country_result_name(r)) for r in rows
            if r["kind"] not in ("oly_qual", "olympic")]   # [2026-10] 올림픽 명단은 성인 대표팀 소집이 아니다


def get_country_year_olympic_tournaments(country_name, year):
    """[2026-10 신설, 신민용 확정: "올림픽 감독 버튼 — 최종 인원부터"] 그 해 이 나라 U-23 올림픽 명단이
    저장된 대회 목록 [(tournament_id, 표시명)] — 예선(oly_qual)·본선(olympic), id 순. 감독 검색 U-23
    대표팀 줄의 "최종 인원" 버튼용(성인 대표팀 목록 get_country_year_callup_tournaments와 짝)."""
    conn = get_conn()
    try:
        rows = [dict(r) for r in conn.execute(
            """SELECT DISTINCT t.id, t.year, t.kind, t.name, t.continent
               FROM intl_squad s JOIN intl_tournaments t ON t.id = s.tournament_id
               WHERE s.country=? AND t.year=? AND t.kind IN ('oly_qual', 'olympic')
               ORDER BY t.id""", (country_name, year)).fetchall()]
    finally:
        conn.close()
    return [(r["id"], _country_result_name(r)) for r in rows]


def _country_result_name(t):
    """[2026-08 신설, 신민용 리포트: "국가별 기록에 지역컵 대회명만 뜨는데
    어느 지역인지도 같이 보여줘"] 지역컵(kind='region')은 대회명만 봐서는
    무슨 지역인지 바로 안 보인다(예: 'WAFF 챔피언십') — REGION_CUP_NAME을
    거꾸로 뒤져서 "WAFF 챔피언십(서아시아)"처럼 지역명을 괄호로 붙인다.

    [2026-08 수정, 신민용 리포트: "유로 예선인데 대회명이 '2013 유럽
    네이션스컵 예선'으로 뜬다. '유로(EURO) 예선'으로 떠야 한다" → 이후
    "2000 유럽 네이션스컵 예선이 2000 유로 예선으로 잘못 바뀌었다,
    이땐 유로가 아니라 유럽 네이션스컵"] cont_qual은 두 가지 서로 다른
    본선(유럽 네이션스컵/유로(EURO))의 예선을 겸한다 — _is_euro_cycle_year
    로 그 해가 어느 주기인지 실제로 판정해서, 유로 해면 연도 없이
    "유로(EURO) 예선"(본선 "유로(EURO)"와 표기 통일, 연도는 이미 별도
    컬럼에 있음), 대륙컵 해면 원래 저장된 이름("{year} 유럽 네이션스컵
    예선")을 그대로 쓴다. DB에 이미 저장된 과거 기록도(재시뮬레이션
    없이) 이 함수 하나로 즉시 올바르게 보인다."""
    if t["kind"] == "cont_qual" and _is_euro_cycle_year(t["year"]):
        from constants import EURO_NAME
        return f"{EURO_NAME} 예선"
    name = t["name"] or f"{t['year']}년 대회(이름 없음)"
    if t["kind"] == "region":
        from constants import REGION_CUP_NAME
        cup_to_region = {v: k for k, v in REGION_CUP_NAME.items()}
        region = cup_to_region.get(name)
        if region:
            return f"{name}({region})"
    return name


def search_countries(name_query=None, continent=None, grade=None, grade_type="national"):
    """list_countries()에 이름 검색만 얹은 래퍼 — 팀 검색 탭의 search_teams()와
    같은 UX(대륙/등급 필터 + 자유 검색어)를 국가 검색 탭에도 제공하기 위함.
    기존 list_countries() 시그니처/동작은 그대로 둬서 다른 호출부(리그 검색
    탭의 국가 콤보 등)에 영향이 없다.

    [2026-08 신설, 신민용 요청] 이 함수만 grade_type 기본값을 "national"로
    둔다 — search_countries()는 오직 "국가 검색"(국제대회 우승 기록) 탭
    에서만 쓰이는데, 그 화면은 클럽 리그가 아니라 국가대표 실력이 맞는
    기준이라 list_countries()의 기본값(league)과 다르게 오버라이드한다."""
    rows = list_countries(continent=continent, grade=grade, grade_type=grade_type)
    if name_query:
        q = name_query.strip().lower()
        rows = [r for r in rows if q in r["name"].lower()]
    return rows


# ─────────────────────────────────────────
# 6. 대회 상세(조별리그 순위 + 토너먼트 대진) — 월드컵/네이션스컵
# ─────────────────────────────────────────
# [성능] 아래 함수들은 전부 이미 끝난 대회의 intl_matches/cl_matches를
# 그대로 읽기만 한다. 새로 시뮬레이션하는 게 전혀 없으므로(대회당 매치 수는
# 많아야 수십 개 고정) 리그 검색의 지연시뮬과 달리 트리거할 것 자체가 없다
# — 순수 조회라 몇 밀리초 수준.

_INTL_KO_STAGE_ORDER = ["qual_po", "R32", "R16", "QF", "SF", "TP", "F"]


def get_intl_tournament_detail(tournament_id):
    """월드컵/네이션스컵 한 대회의 조별리그 순위표 + 토너먼트(녹아웃) 대진.

    [2026-09 버그수정, 신민용 리포트: "조별리그가 1차/2차 두 단계로 나뉘는
    대회(아시아/북미/아프리카 월드컵 예선 32·48·64강 체제, 아프리카 포함)에서
    세계 축구 기록실을 보면 1차가 통째로 사라지고 2차만 뜬다"] 예전에는 2차
    조("S2-"로 시작)가 존재하면 1차 엔트리를 아예 버리고 2차만 "조별리그"라는
    이름으로 보여줬다(첫 스크린샷처럼 "조별리그" 팝업 안에 S2-A~D 4개 조뿐이고
    1차 A~L조는 통째로 빠짐). 이제 1차는 "groups", 2차는 "groups2"로 각각
    따로 계산해서 둘 다 돌려주고, 호출부(UI)가 "조별리그1"/"조별리그2" 두
    섹션으로 나눠 그릴 수 있게 한다. "advanced_from_stage1"(1차→2차 진출국 —
    2차 엔트리에 이름이 있으면 진출한 것으로 판정)도 같이 담아, 1차 표에서는
    "최종 월드컵 진출"이 아니라 "2차 진출" 기준으로 흰색/회색을 칠하게 한다.
    2단계가 아닌(단일 조별리그) 대회는 예전과 동일하게 groups 하나만 채워지고
    groups2는 빈 dict, advanced_from_stage1은 None으로 남는다."""
    from intl_engine import STAGE_KO
    conn = get_conn(); c = conn.cursor()

    t_row = c.execute(
        "SELECT id, year, kind, continent FROM intl_tournaments WHERE id=?",
        (tournament_id,)).fetchone()

    entries = [dict(r) for r in c.execute(
        "SELECT country, flag, grade, grp FROM intl_entries "
        "WHERE tournament_id=? AND grp != ''", (tournament_id,)).fetchall()]
    # [2026-09] 2단계 예선(북미/아시아/아프리카, wc_qual)은 같은 tournament_id
    # 안에 1차 조("A".."L")와 2차 조("S2-A"..) 엔트리가 함께 들어있다.
    _has_stage2 = any(e["grp"].startswith("S2-") for e in entries)

    # [2026-10 6번, 신민용 요청: "조 이름을 누르면 그 조 경기들이 몇 대 몇이었는지"] 조별 경기
    # 결과 목록 — {조: [{home, away, home_score, away_score}, ...]}(치른 순서). 순위 계산에
    # 이미 읽는 같은 경기들이라 질의를 더 하지 않는다.
    group_matches = {}

    def _build_groups(stage_entries, stage_names):
        groups = {}
        for e in stage_entries:
            groups.setdefault(e["grp"], []).append({
                "country": e["country"], "flag": e["flag"], "grade": e["grade"],
                "wins": 0, "draws": 0, "losses": 0, "gf": 0, "ga": 0})
        idx = {(g, t["country"]): t for g, teams in groups.items() for t in teams}
        placeholders = ",".join("?" * len(stage_names))
        for m in c.execute(
                f"SELECT grp, home, away, home_score, away_score FROM intl_matches "
                f"WHERE tournament_id=? AND stage IN ({placeholders}) AND home_score>=0 "
                f"ORDER BY id",
                (tournament_id, *stage_names)).fetchall():
            h, a = idx.get((m["grp"], m["home"])), idx.get((m["grp"], m["away"]))
            if not h or not a:
                continue
            group_matches.setdefault(m["grp"], []).append(
                {"home": m["home"], "away": m["away"],
                 "home_score": m["home_score"], "away_score": m["away_score"]})
            h["gf"] += m["home_score"]; h["ga"] += m["away_score"]
            a["gf"] += m["away_score"]; a["ga"] += m["home_score"]
            if m["home_score"] > m["away_score"]:   h["wins"] += 1;  a["losses"] += 1
            elif m["home_score"] < m["away_score"]: a["wins"] += 1;  h["losses"] += 1
            else:                                   h["draws"] += 1; a["draws"] += 1
        for teams in groups.values():
            for t in teams:
                t["pts"] = t["wins"] * 3 + t["draws"]
                t["gd"] = t["gf"] - t["ga"]
            teams.sort(key=lambda t: (-t["pts"], -t["gd"], -t["gf"]))
        return groups

    groups2 = {}
    advanced_from_stage1 = None
    if _has_stage2:
        stage1_entries = [e for e in entries if not e["grp"].startswith("S2-")]
        stage2_entries = [e for e in entries if e["grp"].startswith("S2-")]
        groups = _build_groups(stage1_entries, ("qual_group",))
        groups2 = _build_groups(stage2_entries, ("qual_group2",))
        advanced_from_stage1 = {e["country"] for e in stage2_entries}
    else:
        groups = _build_groups(entries, ("group", "qual_group"))

    ko_rows = c.execute(
        "SELECT stage, home, away, home_score, away_score, pso_winner, pso_score "
        "FROM intl_matches WHERE tournament_id=? AND stage NOT IN "
        "('group','qual_group','qual_group2') AND home_score>=0 ORDER BY id",
        (tournament_id,)).fetchall()
    conn.close()

    ko_by_stage = {}
    for m in ko_rows:
        ko_by_stage.setdefault(m["stage"], []).append(dict(m))
    knockout = [{"stage": s, "stage_ko": STAGE_KO.get(s, s), "matches": ko_by_stage[s]}
                for s in _INTL_KO_STAGE_ORDER if s in ko_by_stage]

    # [2026-08 버그수정, 신민용 리포트: "세계 축구 기록실에서 조 2위까지
    # 다 흰색(진출)으로 칠해지는데, 이건 실제로 2위한테 진출 경로가 아예
    # 없는 대회(예: 아시아 월드컵 예선 — 조 1위만 직행, 와일드카드/PO
    # 없음)에서도 똑같이 그런다 — 버그 맞다"] 바로 아래 "대진표 등장
    # 팀 = 진출"이라는 원래 로직은 예선(wc_qual/cont_qual) 중에서도
    # 플레이오프 자체가 없는 체제(조 1위 전원 직행, 2위는 기회 0)에서는
    # knockout이 통째로 비어있어 qualified가 빈 set으로 남고, 그러면
    # world_browser_window._build_groups_grid가 "qualified가 비어있으면
    # 순위<2로 잠정 표시"라는 폴백을 타 버려서 — 이미 완전히 끝난
    # 대회인데도 2위까지 흰색으로 뜬다. 예선은 knockout 등장 여부로
    # 추측하지 않고, intl_engine.get_qual_advance_status(실제 쿼터/
    # 와일드카드/PO 설정을 그대로 재현하는 함수, schedule_window가 쓰는
    # 것과 동일)로 확정된 진출 여부를 직접 계산한다 — 이 함수를 호출하는
    # 시점엔 항상 status='done'인 완료된 예선만 대상이므로(get_country_
    # tournament_results 등 호출부가 이미 done만 필터링) 'direct'/'po_ok'
    # 인 나라만 확정 진출로 본다.
    qualified = set()
    if t_row and t_row["kind"] in ("wc_qual", "cont_qual", "oly_qual"):
        from intl_engine import get_qual_advance_status
        status_map = get_qual_advance_status(dict(t_row))
        qualified = {nat for nat, s in status_map.items() if s in ("direct", "po_ok")}
    elif knockout:
        first_stage_matches = knockout[0]["matches"]
        for m in first_stage_matches:
            if m.get("home"):
                qualified.add(m["home"])
            if m.get("away"):
                qualified.add(m["away"])

    return {"groups": groups, "groups2": groups2, "advanced_from_stage1": advanced_from_stage1,
            "knockout": knockout, "qualified": qualified, "group_matches": group_matches}


def _intl_match_winner_loser(m):
    """토너먼트 경기 dict(home/away/home_score/away_score/pso_winner)에서
    (승자, 패자) 국가명을 돌려준다 — 무승부(연장까지 갔는데도 pso_winner가
    없는 비정상 데이터 등)면 (None, None)."""
    hs, aw = m.get("home_score"), m.get("away_score")
    if hs is None or aw is None:
        return None, None
    if hs > aw:
        return m.get("home"), m.get("away")
    if aw > hs:
        return m.get("away"), m.get("home")
    pso = m.get("pso_winner")
    if pso:
        return pso, (m.get("away") if pso == m.get("home") else m.get("home"))
    return None, None


def get_wc_country_placements(tournament_id):
    """[2026-09 신설, 신민용 요청: "역대 월드컵 창에 참여한 국가들을
    순위별로 위에서 아래로 표시해달라"] get_intl_tournament_detail이 이미
    계산해둔 조별리그/토너먼트 결과를 재료로, 이 대회에 참가한 모든
    국가를 최종 성적 순으로 묶어 반환한다.

    실제 FIFA처럼 1~32위를 전부 딱 갈라내진 않는다(그러려면 이 게임엔
    없는 순위결정전들이 더 필요함) — 대신 실제로 순위를 가르는 경기가
    있는 단계(결승/3·4위전)는 정확히 승자/패자를 가르고, 그 밖의 탈락
    단계(8강/16강/32강/조별리그)는 "공동 N위" 구간으로 묶어 보여준다
    (game_engine.get_team_rank가 이미 쓰는 "공동 N위" 관례와 동일).
    같은 구간 안에서는 조 순위(승점→득실→득점)로 정렬해 보여줄 뿐,
    실제 순위 숫자를 세분해서 매기지 않는다. 조별리그 탈락은 어느
    조였는지("A조 조별리그 탈락" 등)까지 라벨에 남긴다.

    반환: [{"country", "flag", "continent", "placement"(표시용 라벨),
    "rank_order"(정렬 전용, 작을수록 상위)}, ...] — rank_order/country
    순으로 정렬돼 있다. 참가 기록 자체가 없으면 빈 리스트."""
    detail = get_intl_tournament_detail(tournament_id)
    _is_oly_main = get_intl_tournament_kind(tournament_id) == "olympic"   # [2026-10] U-23 올림픽
    groups = detail.get("groups") or {}
    groups2 = detail.get("groups2") or {}
    knockout = detail.get("knockout") or []
    ko_by_stage = {st["stage"]: st["matches"] for st in knockout}

    flag_by_country = {}
    all_countries = set()
    for grp in list(groups.values()) + list(groups2.values()):
        for t in grp:
            all_countries.add(t["country"])
            if t.get("flag"):
                flag_by_country[t["country"]] = t["flag"]
    for st in knockout:
        for m in st["matches"]:
            for side in ("home", "away"):
                nm = m.get(side)
                if nm:
                    all_countries.add(nm)

    # [2026-09 버그수정, 신민용 리포트: "대륙명은 왜 표시를 안 하는지
    # 모르겠는데 애초에 데이터가 다 있잖아"] intl_entries에는 애초에
    # continent 컬럼이 없어(_build_groups가 country/flag/grade만 골라
    # 담음) t.get("continent")가 항상 빈 값이었다 — 대륙 정보는 countries
    # 테이블(국가명→대륙)에 이미 있으므로 거기서 직접 찾는다.
    continent_by_country = {}
    if all_countries:
        conn = get_conn()
        ph = ",".join("?" * len(all_countries))
        for r in conn.execute(
                f"SELECT name, continent FROM countries WHERE name IN ({ph})",
                list(all_countries)).fetchall():
            continent_by_country[r["name"]] = r["continent"]

    placed = {}   # country -> (rank_order, placement_label)

    def _set(country, order, label):
        if country and country not in placed:
            placed[country] = (order, label)

    final_matches = ko_by_stage.get("F") or []
    if final_matches:
        w, l = _intl_match_winner_loser(final_matches[0])
        _set(w, 1, "🥇 금메달" if _is_oly_main else "🥇 우승")
        _set(l, 2, "🥈 은메달" if _is_oly_main else "🥈 준우승")

    tp_matches = ko_by_stage.get("TP") or []
    if tp_matches:
        w, l = _intl_match_winner_loser(tp_matches[0])
        _set(w, 3, "🥉 동메달" if _is_oly_main else "🥉 3위")
        _set(l, 4, "4위")
    else:
        # 3·4위전이 따로 없으면(대회 룰상 생략 등) 준결승 패자 둘을
        # 공동 3위로 묶는다.
        for m in (ko_by_stage.get("SF") or []):
            _, l = _intl_match_winner_loser(m)
            _set(l, 3, "공동 3위")

    # 나머지 라운드는 깊은 라운드부터 처리한다 — 이미 더 깊은 라운드(F/TP/SF)
    # 에서 자리가 정해진 나라는 _set이 조용히 무시하므로, 예를 들어 8강에서
    # 이겨 4강까지 갔다가 거기서 진 나라가 여기서 "8강 탈락"으로 잘못
    # 덮이는 일이 없다.
    _round_rank = [("QF", 5, "8강 탈락"), ("R16", 9, "16강 탈락"),
                   ("R32", 17, "32강 탈락"), ("qual_po", 33, "플레이오프 탈락")]
    for stage, order, label in _round_rank:
        for m in (ko_by_stage.get(stage) or []):
            w, l = _intl_match_winner_loser(m)
            _set(w, order, label)
            _set(l, order, label)

    # 토너먼트에 아예 등장하지 않은(=조별리그 탈락) 나라들 — 조 순위로만
    # 표시 순서를 정한다(2단계 예선이면 2차 조가 최신 성적이므로 우선).
    group_stage_source = groups2 if groups2 else groups
    group_stage_teams = []
    for g, grp in group_stage_source.items():
        for t in grp:
            if t["country"] not in placed:
                group_stage_teams.append((g, t))
    group_stage_teams.sort(key=lambda gt: (-gt[1].get("pts", 0), -gt[1].get("gd", 0), -gt[1].get("gf", 0)))
    # [2026-09 수정, 신민용 요청: "조별리그 탈락도 어떤 조별인지 표시해줘"]
    # 예전엔 표시 라벨이 전부 "조별리그 탈락"으로 같아 몇 조였는지 알 수
    # 없었다 — 그룹 딕셔너리의 키(g, 예: "A")를 같이 들고 있다가
    # "A조 조별리그 탈락"처럼 붙인다(_build_groups_grid가 조 제목에 쓰는
    # f"{g}조"와 같은 표기). 정렬용 rank_order는 여전히 41부터 하나씩
    # 늘려가며 매긴다 — 맨 아래 최종 정렬이 (rank_order, country) 기준
    # 이라 같은 order를 주면 국가명 알파벳 순으로 섞여 위에서 계산한 조
    # 순위(승점 순)가 무의미해지기 때문이다.
    for i, (g, t) in enumerate(group_stage_teams):
        _set(t["country"], 41 + i, f"{g}조 조별리그 탈락")

    result = []
    for country in all_countries:
        order, label = placed.get(country, (99, "-"))
        result.append({"country": country, "flag": flag_by_country.get(country, ""),
                        "continent": continent_by_country.get(country, ""),
                        "placement": label, "rank_order": order})
    result.sort(key=lambda r: (r["rank_order"], r["country"]))
    return result


def get_country_intl_match_log(tournament_id, country_name):
    """[2026-08 신설, 신민용 요청: "국가 검색에서 연도를 클릭하면 그 대회의
    실제 경기 기록(조별리그 몇 대 몇, 16강 상대는 누구였는지 등)이 바로
    아래에 펼쳐지게 해달라"] get_country_tournament_results()가 이미
    계산해두는 "N승 N무 N패" 합계(record)를, 이 국가 관점에서 라운드별
    개별 경기(상대·스코어·승/무/패)로 풀어서 반환한다. 같이 group_standings
    (이 국가가 속한 조의 순위표, get_intl_tournament_detail의 groups 계산과
    동일한 로직을 그 조 하나에만 적용)도 함께 담아 화면이 예시로 보여준
    "조 순위표 + 라운드별 상대전적" 두 부분을 그대로 구성할 수 있게 한다.

    [2026-09 버그수정, 신민용 리포트: "조별리그가 1차/2차 두 단계로 나뉘는
    대회(아시아/북미/아프리카 월드컵 예선 32·48·64강 체제, 아프리카 포함)를
    세계 축구 기록실에서 보면 조별리그1 순위표/조별리그1 결과/조별리그2
    순위표/조별리그2 결과 이렇게 4개로 나뉘어 떠야 하는데 하나로 뭉개져서
    뜬다"] 예전에는 `ORDER BY (grp LIKE 'S2-%') DESC` + fetchone()으로 2차
    조 엔트리가 있으면 1차 조 엔트리를 아예 버리고 하나만 골랐다(2차가
    없으면 1차만 있으니 결과적으로 매번 그룹 하나짜리 dict만 반환) — 그래서
    이 나라가 1차/2차 모두 뛴 대회에서도 순위표는 2차 것 하나만 나왔다.
    이제 이 나라가 속한 조 엔트리를(1차/2차 각각 있으면 둘 다) 전부 모아
    group_standings를 "리스트"로 반환한다(1차가 있으면 [0]이 1차,
    2차까지 있으면 [1]이 2차 — 순서 보장을 위해 fetchall 후 정렬)."""
    from intl_engine import STAGE_KO
    conn = get_conn(); c = conn.cursor()

    grp_rows = [dict(r) for r in c.execute(
        "SELECT grp FROM intl_entries WHERE tournament_id=? AND country=? "
        "AND grp != '' ORDER BY (grp LIKE 'S2-%') ASC",
        (tournament_id, country_name)).fetchall()]
    my_groups = [(r["grp"], "qual_group2" if r["grp"].startswith("S2-") else "qual_group")
                 for r in grp_rows]

    group_standings_list = []
    for my_group, my_group_stage in my_groups:
        entries = [dict(r) for r in c.execute(
            "SELECT country, flag, grade FROM intl_entries "
            "WHERE tournament_id=? AND grp=?", (tournament_id, my_group)).fetchall()]
        table = {e["country"]: {**e, "wins": 0, "draws": 0, "losses": 0, "gf": 0, "ga": 0}
                 for e in entries}
        for m in c.execute(
                "SELECT home, away, home_score, away_score FROM intl_matches "
                "WHERE tournament_id=? AND grp=? AND stage IN ('group', ?) "
                "AND home_score>=0", (tournament_id, my_group, my_group_stage)).fetchall():
            h, a = table.get(m["home"]), table.get(m["away"])
            if not h or not a:
                continue
            h["gf"] += m["home_score"]; h["ga"] += m["away_score"]
            a["gf"] += m["away_score"]; a["ga"] += m["home_score"]
            if m["home_score"] > m["away_score"]:   h["wins"] += 1;  a["losses"] += 1
            elif m["home_score"] < m["away_score"]: a["wins"] += 1;  h["losses"] += 1
            else:                                   h["draws"] += 1; a["draws"] += 1
        rows = list(table.values())
        for t in rows:
            t["pts"] = t["wins"] * 3 + t["draws"]
            t["gd"] = t["gf"] - t["ga"]
        rows.sort(key=lambda t: (-t["pts"], -t["gd"], -t["gf"]))
        group_standings_list.append({"group": my_group, "stage": my_group_stage, "rows": rows})

    conn.close()

    # [2026-08 신설, 신민용 요청: "국가 검색으로 들어온 인라인 조 순위표에도
    # (기존 대회 전체 팝업처럼) 진출/탈락 표시가 있어야 한다"] 조 하나만
    # 놓고 진출 여부를 새로 판정하지 않고, 이미 검증된
    # get_intl_tournament_detail()의 qualified 계산(예선 특수룰까지 처리된)을
    # 그대로 재사용한다 — 전체 대회 기준으로 한 번 계산해서 그중 내 조에
    # 해당하는 이름만 걸러 쓰면 되므로, 로직 중복 없이 항상 일관된다.
    # [2026-09 확장] 1차 조 표는 "최종 월드컵 진출"이 아니라 "2차 진출"
    # 기준으로 흰색/회색을 칠해야 맞다 — get_intl_tournament_detail이
    # 함께 계산해주는 advanced_from_stage1(2차 엔트리에 이름이 있는 나라)을
    # 쓴다. 2차 조 표(또는 애초에 2단계가 아닌 대회의 조 표)는 기존처럼
    # 최종 qualified 기준.
    if group_standings_list:
        full_detail = get_intl_tournament_detail(tournament_id)
        tournament_has_stage2 = bool(full_detail.get("groups2"))
        for gs in group_standings_list:
            if tournament_has_stage2 and gs["stage"] == "qual_group":
                gs["qualified"] = full_detail.get("advanced_from_stage1") or set()
            else:
                gs["qualified"] = full_detail.get("qualified") or set()

    conn = get_conn(); c = conn.cursor()
    match_rows = [dict(r) for r in c.execute(
        "SELECT stage, home, away, home_score, away_score, pso_winner, pso_score "
        "FROM intl_matches WHERE tournament_id=? AND (home=? OR away=?) "
        "AND home_score>=0 ORDER BY id",
        (tournament_id, country_name, country_name)).fetchall()]
    conn.close()

    stage_order = {"group": -2, "qual_group": -2, "qual_group2": -1}
    for i, s in enumerate(_INTL_KO_STAGE_ORDER):
        stage_order[s] = i
    by_stage = {}
    for m in match_rows:
        by_stage.setdefault(m["stage"], []).append(m)

    stages = []
    for stage in sorted(by_stage.keys(), key=lambda s: stage_order.get(s, 99)):
        matches = []
        for m in by_stage[stage]:
            is_home = (m["home"] == country_name)
            opp = m["away"] if is_home else m["home"]
            my_score = m["home_score"] if is_home else m["away_score"]
            opp_score = m["away_score"] if is_home else m["home_score"]
            pso = m.get("pso_winner")
            if my_score > opp_score or (my_score == opp_score and pso == country_name):
                result = "승"
            elif my_score < opp_score or (my_score == opp_score and pso and pso != country_name):
                result = "패"
            else:
                result = "무"
            matches.append({"opponent": opp, "my_score": my_score,
                             "opp_score": opp_score, "result": result,
                             "pso": bool(pso), "pso_score": m.get("pso_score") or ""})
        # [2026-09 버그수정] STAGE_KO는 "qual_group"→"조별리그"(1/2 구분 없음)로만
        # 돼 있다 — 이 나라가 qual_group2(2차)도 뛴 대회에서는 1차를 그냥
        # "조별리그"라고만 부르면 2차("조별리그2")와 구분이 안 된다(2번째
        # 스크린샷에서 1차가 그냥 "조별리그"로, 2차가 라벨 없이 "qual_group2"
        # 원문으로 새는 게 이 증상). 이 나라가 실제로 두 단계 모두 뛴 경우에만
        # 1차를 "조별리그1"로 특별 표기하고, 단일 단계 예선은 기존처럼
        # "조별리그" 그대로 둔다(STAGE_KO에 새로 추가된 "qual_group2"→
        # "조별리그2"는 그대로 자동 적용됨).
        if stage == "qual_group" and "qual_group2" in by_stage:
            stage_ko = "조별리그1"
        else:
            stage_ko = STAGE_KO.get(stage, stage)
        stages.append({"stage": stage, "stage_ko": stage_ko, "matches": matches})

    return {"group_standings": group_standings_list, "stages": stages}


def _my_intl_squad_entry(c, tournament_id, country_name):
    """[2026-09 신설, 신민용 요청: "국가 검색 이후 팀 포메이션 뜨는 것도
    팀 검색에서 그 당시 포메이션처럼 플레이어도 떠야 해"] 국가대표 26인
    풀(intl_squad)은 AI 선수만 담는다 — my_player는 그 표에 아예 안 들어가고
    별도 경로(intl_tournaments.my_nat/my_selected + intl_matches.my_played)로
    관리되기 때문에, 대회 스쿼드 화면에서 정작 본인만 빠져 있었다.

    이 대회에서 내가 이 나라로 실제 선발됐으면(my_selected=1) AI 선수와
    똑같은 키 구성의 dict 하나를 만들어 돌려준다 — id는 팀 검색 연도별
    스쿼드와 동일하게 MY_PLAYER_ID(-1) 예약값이라, 선수 클릭(open_to_player)/
    기록 복사가 그대로 동작하고 이름 일괄변경(id>=0만 대상)에서는 자연히
    빠진다. 선발이 아니거나(미선발·선택대기) my_player가 없으면 None.

    OVR/포지션은 "지금"이 아니라 "그 대회 당시" 값을 쓴다 — 그 해
    아카이브(my_player_ovr_history/my_player_position_history)를 먼저 보고,
    없으면 현재 값으로 폴백한다."""
    trow = c.execute(
        "SELECT year, my_nat, my_selected FROM intl_tournaments WHERE id=?",
        (tournament_id,)).fetchone()
    if not trow or trow["my_selected"] != 1:
        return None
    if (trow["my_nat"] or "") != country_name:
        return None
    me = c.execute(
        "SELECT name, position, ovr, age FROM my_player WHERE id=1").fetchone()
    if not me:
        return None
    year = trow["year"]

    # 그 대회에서 실제로 출전한 경기 수 + 그때 맡은 포지션
    mrows = c.execute(
        "SELECT my_played, my_position FROM intl_matches "
        "WHERE tournament_id=? AND is_my=1", (tournament_id,)).fetchall()
    apps = sum(1 for r in mrows if r["my_played"])
    pos = next((r["my_position"] for r in reversed(mrows)
                if r["my_played"] and r["my_position"]), "")
    if not pos:
        _ph = c.execute(
            "SELECT position FROM my_player_position_history WHERE year=?", (year,)).fetchone()
        pos = (_ph["position"] if _ph else "") or me["position"] or "CM"

    # [2026-10 변경, 신민용 확정] 그 해 시즌 시작 OVR(전년도 이력 행). 기록이 없으면 진행 중인
    # 올해만 지금 값을 쓰고, 지난해는 비운다(지금 값을 그 당시 값처럼 보이지 않게).
    _src_y = _start_ovr_src_year(year)
    _oh = c.execute("SELECT ovr FROM my_player_ovr_history WHERE year=?", (_src_y,)).fetchone()
    _cy_now = get_current_game_year()
    ovr = (_oh["ovr"] if _oh else None) or (
        (me["ovr"] or 0) if (_cy_now is None or year >= _cy_now) else None)

    # 그 해 소속 클럽(커리어 기록 기준) — career_entries는 연도 단일 컬럼이
    # 아니라 start_year~end_year 구간으로 저장되므로 그 구간에 걸치는 항목을
    # 찾는다(end_year=0/NULL은 "아직 진행 중"). 못 찾으면 빈 값으로 두고
    # 화면은 이름만 보여준다(AI 선수 dict와 키 구성만 맞추면 된다).
    club = club_country = club_league = None
    club_tier = None
    _ce = _my_club_at_year(c, year)
    if _ce:
        club = _ce["club"]
        club_tier = _ce["club_tier"]
        club_country = _ce["club_country"]   # [2026-11] 간단 변경 창 "리그(당시)" = 나라 (몇 부)
        club_league = _ce["club_league"]

    _age = me["age"]
    try:   # [2026-10] 나이도 그 대회 당시
        _age = max(15, int(me["age"]) - max(0, int(get_current_game_year()) - int(year)))
    except Exception:
        pass
    return {"id": MY_PLAYER_ID, "name": me["name"], "position": pos,
            "ovr": ovr, "age": _age, "club": club, "club_tier": club_tier,
            "club_country": club_country, "club_league": club_league, "appearances": apps,
            # 실제로 한 경기라도 뛰었으면 주전으로 본다(안 뛰었으면 후보).
            "starter": apps > 0, "display_name": me["name"] or "나"}


def get_intl_formation(tournament_id, country_name, conn=None):
    """[2026-10 신설] 그 대회에서 그 나라 대표팀이 쓴 포메이션 이름(없으면 "").
    intl_formations(그 대회 감독 성향으로 고른 값)를 먼저 보고, 그 표가 생기기
    전 대회는 저장된 주전 자리(intl_squad.slot) 구성과 같은 포메이션을 찾는다."""
    _own = conn is None
    conn = conn or get_conn()
    try:
        try:
            r = conn.execute("SELECT formation FROM intl_formations "
                             "WHERE tournament_id=? AND country=?",
                             (tournament_id, country_name)).fetchone()
        except Exception:
            r = None
        if r and r[0]:
            return r[0]
        try:
            slots = [x[0] for x in conn.execute(
                "SELECT slot FROM intl_squad WHERE tournament_id=? AND country=? "
                "AND starter=1 AND COALESCE(slot,'')<>''", (tournament_id, country_name))]
        except Exception:
            slots = []
        from intl_engine import _formation_from_slots
        return _formation_from_slots(slots) or ""
    finally:
        if _own:
            conn.close()


def get_country_tournament_squad(tournament_id, country_name):
    """[2026-08 신설, 신민용 요청: "국가 검색에서 대회를 클릭하면 그 대회
    당시 이 나라 주전들과 후보들이 떠야 한다"] intl_squad에 이미 저장돼
    있는 이 대회의 26인 풀(intl_engine._pick_intl_starters/database.
    get_or_create_intl_squad가 채워둔 것)을 읽기 전용으로 반환한다 —
    database.get_or_create_intl_squad와 달리 풀이 없으면 새로 뽑지
    않고 그냥 빈 결과를 돌려준다(단순 조회 화면에서 실제 스쿼드를
    새로 만들어버리면 안 되므로).

    [한계] starter 플래그(이번 로테이션 버그수정으로 신설)가 채워지는
    건 그 수정 이후에 처음 소집되는 대회부터다 — 그 이전에 이미 끝난
    대회는 모든 선수의 starter가 0이라 주전/후보를 가를 수 없다. 그런
    경우엔 출전 횟수(appearances) 내림차순 상위 11명을 주전으로 간주해
    표시한다(완전히 정확하진 않지만 실제로 많이 뛴 선수가 주전이었을
    확률이 가장 높다)."""
    from constants import ai_player_code
    from database import get_ai_player_custom_names
    from intl_engine import _INTL_MATCHDAY_STARTER_POS

    conn = get_conn(); c = conn.cursor()
    rows = c.execute(
        "SELECT player_id, appearances, starter, position, slot FROM intl_squad "
        "WHERE tournament_id=? AND country=?",
        (tournament_id, country_name)).fetchall()
    if not rows:
        conn.close()
        return {"starters": [], "bench": [], "approx": False}

    ids = [r["player_id"] for r in rows]
    appear_by_id = {r["player_id"]: r["appearances"] for r in rows}
    starter_by_id = {r["player_id"]: r["starter"] for r in rows}
    # [2026-09 신설, 신민용 리포트: "선수 검색의 국가대표 출전 포지션이
    # 무조건 주포로 뜬다"] 이 화면(대회 포메이션)과 선수 검색이 같은
    # 값을 보여줘야 하므로, 둘 다 intl_squad.slot 하나만 본다 —
    # 예전엔 이 화면만 매번 현재 OVR·현재 포지션으로 다시 배치를
    # 계산해서(그래서 시간이 지나면 같은 옛 대회의 배치가 조용히
    # 바뀌기도 했다) 선수 검색 쪽과 근거 자체가 달랐다.
    try:
        from intl_engine import resolve_intl_starter_slots
        slot_by_id = resolve_intl_starter_slots(
            tournament_id, country_name,
            [{"id": r["player_id"], "position": r["position"],
              "starter": r["starter"], "slot": r["slot"]} for r in rows])
    except Exception:
        slot_by_id = {}
    placeholders = ",".join("?" * len(ids))
    prows = c.execute(
        # [2026-11-29 버그수정, 신민용 리포트: "1992 U-23 잉글랜드 주전이 10명으로 뜬다"] 예전엔 teams→leagues→
        # countries를 INNER JOIN해서, 지금 리그가 없는 팀(가상 유스 — "리버풀 유스" 등, league_id 없음)에 있는
        # 현역 선수가 통째로 빠졌다(은퇴 선수 폴백에도 안 걸림). 팀·리그·나라는 LEFT JOIN으로, 나라는 리그가
        # 없으면 팀 나라로. 화면 소속은 어차피 아래에서 소집 당시 소속으로 바뀐다.
        f"""SELECT ap.id, ap.name, ap.position, ap.ovr, ap.age,
                   t.name AS club, t.current_tier AS club_tier, COALESCE(cn.name, tcn.name) AS club_country,
                   l.name AS club_league
            FROM ai_players ap LEFT JOIN teams t ON ap.team_id=t.id
            LEFT JOIN leagues l ON t.league_id=l.id LEFT JOIN countries cn ON l.country_id=cn.id
            LEFT JOIN countries tcn ON t.country_id=tcn.id
            WHERE ap.id IN ({placeholders})""", ids).fetchall()
    squad = [dict(r) for r in prows]

    # [2026-08 버그수정, 신민용 리포트: "스쿼드 기록 복사를 했을 때 은퇴
    # 선수가 있으면 은퇴 선수도 똑같이 기록 복사를 하는거잖아"] 위 조회는
    # ai_players(현역)만 INNER JOIN한다 — 은퇴 시 ai_players 행 자체가
    # 삭제되는 기존 설계상, 대회 당시엔 뛰었지만 지금 시점엔 이미 은퇴한
    # 선수는 이 JOIN에서 통째로 빠진다. 그러면 화면(주전/후보 목록)에서도
    # 안 보이고, "주전/스쿼드 기록 복사" 버튼에 넘어가는 id 목록에도 애초에
    # 없어 복사가 안 됐다. get_team_season_lineup이 은퇴 선수를 이미
    # ai_players_retired에서 폴백 조회하는 것과 같은 패턴으로, ai_players
    # 조회에서 빠진 나머지 id만 여기서 마저 채운다.
    _found_ids = {r["id"] for r in squad}
    missing_ids = [i for i in ids if i not in _found_ids]
    if missing_ids:
        placeholders2 = ",".join("?" * len(missing_ids))
        rrows = c.execute(
            f"""SELECT id, name, position, ovr, age, last_team_name AS club
                FROM ai_players_retired WHERE id IN ({placeholders2})""", missing_ids).fetchall()
        for r in rrows:
            d = dict(r)
            d["club_tier"] = None
            d["club_country"] = None
            d["club_league"] = None
            squad.append(d)

    # [2026-10 버그수정, 신민용 리포트: "이전 국제대회 최종 인원 팀이 현재 팀으로 뜬다 — 뽑혔을 당시
    # 팀으로. OVR·팀뿐 아니라 포메 이런 것도 다 그 당시로"] 이 화면의 값은 전부 그 대회 당시 기준:
    #   · 소속(club/club_tier/club_country) — 소집 시점 소속(_players_club_at)
    #   · position — 26인 확정 때 찍어 둔 intl_squad.position(비어 있는 아주 옛 대회만 지금 주포)
    #   · ovr — 그 해 OVR(get_players_year_ovr, 기록 없는 선수만 지금 값), age — 그 해 나이
    # 주전 정렬·근사 주전(출전 동률) 판정도 이 값으로 한다.
    _year = _week = None
    try:
        _pt = _intl_selection_point(conn, tournament_id, country_name)
        if _pt:
            _year, _week = _pt
    except Exception:
        _pt = None
    if _pt:
        try:
            _then = _players_club_at(conn, [r["id"] for r in squad], _year, _week)
        except Exception:
            _then = {}
        for r in squad:
            _c = _then.get(r["id"])
            if _c:
                r["club"], r["club_tier"], r["club_country"] = (
                    _c.get("club") or "", _c.get("club_tier"), _c.get("club_country"))
                r["club_league"] = _c.get("club_league")
        _ret_year = {}
        if missing_ids:
            try:
                _ph3 = ",".join("?" * len(missing_ids))
                _ret_year = {r["id"]: r["retirement_year"] for r in c.execute(
                    f"SELECT id, {RETIRED_AGE_REF_SQL} AS retirement_year FROM ai_players_retired "
                    f"WHERE id IN ({_ph3})",
                    missing_ids)}
            except Exception:
                _ret_year = {}
        _cur_y = get_current_game_year()
        for r in squad:
            if r.get("age") is None:
                continue
            _ref = _ret_year.get(r["id"]) if r["id"] in _ret_year else _cur_y
            if _ref:
                r["age"] = max(15, int(r["age"]) - max(0, int(_ref) - int(_year)))
    _snap_pos = {r["player_id"]: (r["position"] or "") for r in rows}
    for r in squad:
        if _snap_pos.get(r["id"]):
            r["position"] = _snap_pos[r["id"]]
    conn.close()
    if _year is not None:
        try:
            _yo = get_players_year_ovr([r["id"] for r in squad], _year)
        except Exception:
            _yo = {}
        # [2026-10 변경, 신민용 확정] 그 해 시즌 시작 OVR이 없는 지난 대회 선수는 지금 OVR을 남기지
        # 않고 비운다(첫해 대회 등 — 화면은 "-"). 진행 중인 올해 대회만 지금 값 그대로.
        _cy_sq = get_current_game_year()
        for r in squad:
            if _yo.get(r["id"]) is not None:
                r["ovr"] = _yo[r["id"]]
            elif _cy_sq is not None and int(_year) < int(_cy_sq) and r["id"] != MY_PLAYER_ID:
                r["ovr"] = None

    custom_names = get_ai_player_custom_names(ids)
    for r in squad:
        r["appearances"] = appear_by_id.get(r["id"], 0)
        r["starter"] = bool(starter_by_id.get(r["id"], 0))
        r["display_name"] = custom_names.get(r["id"]) or ai_player_code(r["id"])
        # slot = 이 대회에서 실제로 맡은 자리(주전만 있음). 벤치와 복원
        # 불가한 옛 대회는 빈 값 — 호출부가 position(주포)으로 폴백한다.
        r["slot"] = slot_by_id.get(r["id"], "")

    # [2026-09 신설] 내가 이 나라로 뽑힌 대회면 나도 스쿼드에 합류시킨다
    # (_my_intl_squad_entry 주석 참고). conn은 위에서 이미 닫혔으므로
    # 잠깐 다시 연다 — 이 화면은 한 번에 한 대회만 조회하는 경로라
    # 추가 연결 1회 비용은 무시할 수준이다.
    _me_entry = None
    _mconn = get_conn()
    try:
        _me_entry = _my_intl_squad_entry(_mconn, tournament_id, country_name)
    except Exception as _e:
        # my_player 표가 없는 등 비정상 상태에서도 화면 자체는 떠야 하므로
        # 삼키되, 원인을 모른 채 "나만 안 뜨는" 상태가 반복되지 않도록
        # 콘솔에는 남긴다.
        print(f"[국가대표 스쿼드 my_player 합류 오류] tid={tournament_id}: {_e}")
        _me_entry = None
    finally:
        _mconn.close()
    if _me_entry is not None:
        squad.append(_me_entry)

    # [2026-10 버그수정, 신민용 리포트: "플레이어가 들어가니 국가대표 선수 다 사라진다"]
    # 주전 기록 유무는 AI 행만 보고 판단한다. 예전엔 나(starter = 한 경기라도 뛰었으면 True)까지
    # 같이 봐서, AI 주전이 기록되지 않은 대회(내가 전 경기를 뛴 대회 — 내 경기 경로가 주전을 안
    # 남기던 버그, intl_engine._record_my_intl_squad로 수정)에서 "주전 기록 있음"으로 오판해
    # 나 혼자만 주전, AI 25명은 전부 후보로 떨어졌다. 이제 그런 대회는 예전 근사 표시와 같이
    # 출전 많은 순(같으면 OVR 높은 순) 11명을 주전으로 본다.
    approx = not any(r["starter"] for r in squad if r.get("id") != MY_PLAYER_ID)
    if approx:
        squad.sort(key=lambda r: (-(r["appearances"] or 0), -(r["ovr"] or 0)))
        starters, bench = squad[:11], squad[11:]
    else:
        starters = [r for r in squad if r["starter"]]
        bench = [r for r in squad if not r["starter"]]
        # [2026-09 신설] 내가 합류하면 주전이 12명이 될 수 있다 — 피치
        # (_StaticPitchView)는 11칸 고정이라 12번째가 화면에서 조용히
        # 사라진다. 내가 실제로 뛴 경기 수만큼 누군가는 안 뛴 것이므로,
        # 출전 횟수가 가장 적은(동률이면 OVR이 낮은) AI 주전부터 후보로
        # 내려 11명을 맞춘다 — 나 자신은 절대 내리지 않는다.
        # [2026-11-13 버그수정, 신민용 리포트: "국대 포메이션이 감독 설명(4-3-2-1·4-3-3·4-3-1-2)과 달리
        # 전부 4-2-1-3으로 뜨고, 포지션(당시)도 국대에서 맡은 자리가 아니다"] AI 주전은 그 대회 포메이션
        # 자리(intl_squad.slot)가 저장돼 있는데 나(이 표에 없는 별도 선수)만 자리가 비어 있었다 — 화면은
        # "주전 전원에 자리가 있을 때만" 저장 배치를 그리므로, 내가 뛴 대회는 늘 고정 임시 배치
        # (_INTL_MATCHDAY_STARTER_POS = 4-3-3-ATT 모양)로 떨어졌다. 실제 경기도 AI 11명 라인업에서
        # 내 포지션에 맞는 자리 하나를 내가 대신 맡는 방식(competition_common.merge_my_slot)이므로,
        # 같은 원칙으로 AI 주전 자리 중 내 포지션에 가장 맞는 자리(같은 등급이면 출전이 적은·OVR이 낮은
        # 쪽 = 나 때문에 빠진 선수)를 내 자리로 하고, 그 선수를 후보로 내린다.
        _me_st = next((r for r in starters if r["id"] == MY_PLAYER_ID), None)
        _ai_slotted = [r for r in starters if r["id"] != MY_PLAYER_ID and (r.get("slot") or "")]
        if (_me_st is not None and not (_me_st.get("slot") or "")
                and _ai_slotted and len(_ai_slotted) == len(starters) - 1):
            from collections import Counter as _Ctr
            from squad.formation_logic import _mismatch_rank
            from constants import FORMATION_SLOTS as _FS
            _my_pos = _me_st.get("position") or "CM"

            def _fit(slot_):
                return -1 if slot_ == _my_pos else _mismatch_rank(_my_pos, slot_)
            # AI 주전이 11명보다 적으면(대회 중 은퇴 등) 포메이션에서 빈 자리를 먼저 쓴다.
            try:
                _fs = _FS.get(get_intl_formation(tournament_id, country_name)) or []
            except Exception:
                _fs = []
            _free = list((_Ctr(_fs) - _Ctr(r["slot"] for r in _ai_slotted)).elements())
            if len(starters) <= 11 and _free:
                _me_st["slot"] = min(_free, key=_fit)
            elif len(starters) > 11:
                _rep = min(_ai_slotted, key=lambda r: (_fit(r["slot"]), (r["appearances"] or 0),
                                                        (r["ovr"] or 0)))
                _me_st["slot"] = _rep["slot"]
                bench = [_rep] + bench
                starters = [r for r in starters if r is not _rep]
        if len(starters) > 11:
            _demote = sorted((r for r in starters if r["id"] != MY_PLAYER_ID),
                              key=lambda r: ((r["appearances"] or 0), (r["ovr"] or 0)))
            _demote_ids = {id(r) for r in _demote[:len(starters) - 11]}
            bench = [r for r in starters if id(r) in _demote_ids] + bench
            starters = [r for r in starters if id(r) not in _demote_ids]

    _pos_order = {pos: i for i, pos in enumerate(dict.fromkeys(_INTL_MATCHDAY_STARTER_POS))}
    starters.sort(key=lambda r: (_pos_order.get(r["position"], 99), -(r["ovr"] or 0)))
    bench.sort(key=lambda r: -(r["appearances"] or 0))

    return {"starters": starters, "bench": bench, "approx": approx}


def get_olympic_reserve_cut(tournament_id, country_name):
    """[2026-10 U-23 올림픽] 그 대회·나라의 후보 탈락 4명(선발 당시 저장, 순위 순).
    반환: [{"id", "display_name", "position", "category", "rank", "ovr", "club", "retired"}] —
    내 선수(player_id 0)는 id=MY_PLAYER_ID. 올림픽 대회가 아니거나 기록이 없으면 []."""
    from constants import ai_player_code
    from database import get_ai_player_custom_names
    conn = get_conn()
    try:
        try:
            rows = [dict(r) for r in conn.execute(
                "SELECT rank, player_id, position, category FROM oly_reserve_cut "
                "WHERE tournament_id=? AND country=? ORDER BY rank", (tournament_id, country_name))]
        except Exception:
            return []
        if not rows:
            return []
        ids = [r["player_id"] for r in rows if r["player_id"]]
        info = {}
        if ids:
            ph = ",".join("?" * len(ids))
            for r in conn.execute(f"SELECT ap.id, ap.ovr, t.name AS club FROM ai_players ap "
                                  f"LEFT JOIN teams t ON t.id = ap.team_id WHERE ap.id IN ({ph})", ids):
                info[r["id"]] = dict(r)
            _miss = [i for i in ids if i not in info]
            if _miss:
                ph2 = ",".join("?" * len(_miss))
                for r in conn.execute(f"SELECT id, ovr, last_team_name AS club FROM ai_players_retired "
                                      f"WHERE id IN ({ph2})", _miss):
                    info[r["id"]] = dict(r, retired=True)
        me = None
        if any(not r["player_id"] for r in rows):
            me = conn.execute("SELECT name, ovr FROM my_player WHERE id=1").fetchone()
        # [2026-10] 소속은 지금이 아니라 선발 당시(은퇴 표시 없음 — 그때는 현역).
        try:
            _pt = _intl_selection_point(conn, tournament_id, country_name)
            _then = _players_club_at(conn, ids, _pt[0], _pt[1]) if (_pt and ids) else {}
        except Exception:
            _pt, _then = None, {}
        for _pid, _c in _then.items():
            info[_pid] = dict(info.get(_pid, {}), club=_c.get("club") or "", retired=False)
        _me_club = ""
        if me is not None and _pt:
            try:
                _ce = conn.execute(
                    "SELECT team_name FROM career_entries "
                    "WHERE start_year<=? AND (end_year IS NULL OR end_year=0 OR end_year>=?) "
                    "ORDER BY id DESC LIMIT 1", (_pt[0], _pt[0])).fetchone()
                _me_club = (_ce["team_name"] if _ce else "") or ""
            except Exception:
                _me_club = ""
    finally:
        conn.close()
    names = get_ai_player_custom_names(ids) if ids else {}
    out = []
    for r in rows:
        pid = r["player_id"]
        if not pid:
            out.append({"id": MY_PLAYER_ID, "display_name": (me["name"] if me else "") or "나",
                        "position": r["position"] or "", "category": r["category"] or "",
                        "rank": r["rank"], "ovr": me["ovr"] if me else None, "club": _me_club,
                        "retired": False})
            continue
        inf = info.get(pid, {})
        out.append({"id": pid, "display_name": names.get(pid) or ai_player_code(pid),
                    "position": r["position"] or "", "category": r["category"] or "",
                    "rank": r["rank"], "ovr": inf.get("ovr"), "club": inf.get("club") or "",
                    "retired": bool(inf.get("retired"))})
    return out


def get_wc_qualifier_summary(wc_year, kind="world"):
    """이 월드컵(연도)의 대륙별 예선 통과국 목록 (qual_results 기반 요약).
    [주의] 조별리그 단위 상세가 아니라 '최종 통과국 명단'까지만 제공한다.
    예선 자체도 intl_matches에 그룹별로 남아있긴 하지만, 본선처럼
    (대회→그룹→경기) 관계가 깔끔히 안 갈라져 있어 상세 재구성 비용 대비
    실익이 적어 요약 수준으로 뒀다.
    """
    conn = get_conn(); c = conn.cursor()
    rows = [dict(r) for r in c.execute(
        "SELECT continent, country, flag, grade FROM qual_results "
        "WHERE target_year=? AND kind=? ORDER BY continent, country",
        (wc_year, kind)).fetchall()]   # [2026-10] kind='olympic'이면 U-23 올림픽 예선 통과국
    conn.close()
    by_conf = {}
    for r in rows:
        by_conf.setdefault(r["continent"] or "기타", []).append(r)
    return by_conf


# [2026-10 신설, 신민용 요청: "예선전도 우측(참가국 순위)에 뜨게 — 예선 통과 국가, 그다음
# 예선 탈락 국가. 플레이오프가 있으면 PO로 통과한 나라는 예선 통과 맨 마지막, PO에서 떨어진
# 나라는 예선 탈락 맨 위"] 본선 대회(월드컵·유로 등) 하나에 딸린 예선 대회들(같은 해 wc_qual /
# 같은 대륙 cont_qual)을 모아 예선 순위를 만든다. 예선이 없는 대회(대륙 네이션스컵·지역컵·친선전)는
# 빈 리스트 — 화면은 이때 예선 순위 버튼 자체를 안 띄운다.
#   순서: 예선 통과(직행) → 예선 통과(PO) → 예선 탈락(PO) → 예선 탈락(2차 조별) →
#         예선 탈락(조별) → 예선 탈락(컷오프 — 하위 랭킹이라 예선 경기 없이 탈락)
#   같은 구간 안: 연맹 순 → 예선 승점 → 득실차 → 다득점 → 국가명.
_QUAL_CONF_ORDER = {"유럽": 0, "남미": 1, "북미": 2, "아시아": 3, "아프리카": 4}


def get_intl_tournament_year(tid):
    """[2026-10 신설] 국제대회 id → 개최 연도(없으면 None). 국가 검색 대회 스쿼드에서 선수를 눌렀을 때
    간단 변경 창의 "OVR(당시)"를 그 대회 연도 기준으로 보여주는 데 쓴다(get_players_year_ovr)."""
    if not tid:
        return None
    conn = get_conn()
    try:
        r = conn.execute("SELECT year FROM intl_tournaments WHERE id=?", (tid,)).fetchone()
        return r["year"] if r else None
    finally:
        conn.close()


def get_intl_tournament_kind(tid):
    """[2026-10] 국제대회 id → kind(없으면 '')."""
    if not tid:
        return ""
    conn = get_conn()
    try:
        r = conn.execute("SELECT kind FROM intl_tournaments WHERE id=?", (tid,)).fetchone()
        return (r["kind"] if r else "") or ""
    finally:
        conn.close()


def _qual_passed(conn, year, kind, continent):
    """[2026-10] 예선 대회(연도·종류·연맹) → 통과국 이름 목록(qual_results, 저장 순서).
    wc_qual → 같은 해 월드컵, oly_qual → 같은 해 올림픽, 유로 예선 → 같은 해 유로,
    네이션스 예선(짝수 해) → 다음 해 본선(구세이브의 같은 해 방식도 받는다)."""
    cont = continent or ""
    if kind == "wc_qual":
        keys = [("world", year)]
    elif kind == "oly_qual":
        keys = [("olympic", year)]
    else:
        ek = _effective_kind(kind, None, year, continent)
        keys = ([("continent", year)] if ek == "euro_qual" else
                [("nations", year + 1), ("continent", year)])
    for k, ty in keys:
        rows = [r["country"] for r in conn.execute(
            "SELECT country FROM qual_results WHERE target_year=? AND kind=? AND "
            "COALESCE(continent,'')=? ORDER BY id", (ty, k, cont))]
        if not rows and k in ("world", "olympic"):
            continue
        if rows:
            return rows
    return []


_QUAL_GROUPS = {
    # 화면 묶음 → (예선 kind, 유효 종류 조건)
    "world": ("wc_qual", None),
    "olympic": ("oly_qual", None),
    "nations": ("cont_qual", ("cont_qual_eu", "cont_qual_am", "cont_qual_as", "cont_qual_af")),
    "euro": ("cont_qual", ("euro_qual",)),
    "region": ("cont_qual", ("region_qual",)),
}
_NATIONS_QUAL_CONT = {"cont_qual_eu": "유럽", "cont_qual_am": "아메리카",
                      "cont_qual_as": "아시아", "cont_qual_af": "아프리카"}


def get_intl_qualifier_history(group, continent=None, cup_name=None, limit=500):
    """[2026-10 신설, 신민용 요청: "국제대회 기록실에 예선전도 표시 — 본선 | 예선전 | 둘 다"]
    group: "world"(월드컵 예선, 대륙별) / "olympic" / "nations"(네이션스컵 예선) /
    "euro"(유로 예선) / "region"(구세이브의 지역컵 예선 — cup_name으로 좁힌다).
    continent: 네이션스 예선 대륙 버튼(유럽/아메리카/아시아/아프리카).
    반환: [{id, year, name(표시용, 연도 뺀 이름), kind, continent, status, is_qual: True,
            target_year, passed: [(나라, 국기)], conf_order}] — 최신 연도 먼저, 같은 해는 연맹 순."""
    from constants import EURO_NAME
    if group not in _QUAL_GROUPS:
        return []
    qkind, eks = _QUAL_GROUPS[group]
    conn = get_conn()
    try:
        flags = {r["name"]: r["flag"] or "" for r in conn.execute("SELECT name, flag FROM countries")}
        out = []
        for r in conn.execute("SELECT id, year, name, kind, continent, status FROM intl_tournaments "
                              "WHERE kind=? ORDER BY year DESC, id", (qkind,)).fetchall():
            ek = _effective_kind(r["kind"], r["name"], r["year"], r["continent"])
            if eks and ek not in eks:
                continue
            if group == "nations" and continent and _NATIONS_QUAL_CONT.get(ek) != continent:
                continue
            if group == "region" and cup_name and cup_name not in (r["name"] or ""):
                continue
            name = r["name"] or ""
            if name.startswith(f"{r['year']} "):
                name = name[len(f"{r['year']} "):]
            target = r["year"]
            if ek == "euro_qual":
                name = f"{EURO_NAME} 예선"      # 저장 이름이 "유럽 네이션스컵 예선"인 세이브도 유로로
            elif group == "nations":
                main = get_intl_main_for_qualifier(r["id"])
                if main:
                    target = conn.execute("SELECT year FROM intl_tournaments WHERE id=?",
                                          (main,)).fetchone()["year"]
                else:
                    target = r["year"] + 1
            passed = (_qual_passed(conn, r["year"], r["kind"], r["continent"])
                      if r["status"] == "done" else [])
            out.append({"id": r["id"], "year": r["year"], "name": name, "kind": r["kind"],
                        "continent": r["continent"] or "", "status": r["status"], "is_qual": True,
                        "target_year": target, "passed": [(c, flags.get(c, "")) for c in passed],
                        "conf_order": _QUAL_CONF_ORDER.get(r["continent"] or "", 9)})
            if limit and len(out) >= limit:
                break
        return out
    finally:
        conn.close()


def merge_finals_and_qualifiers(finals, quals, mode):
    """[2026-10] 본선 | 예선전 | 둘 다 — mode: "main" / "qual" / "both". 최신 연도 먼저, 같은 해는
    본선 → 예선(연맹 순)."""
    rows = (list(finals) if mode in ("main", "both") else []) + \
           (list(quals) if mode in ("qual", "both") else [])
    rows.sort(key=lambda r: (-r["year"], 1 if r.get("is_qual") else 0, r.get("conf_order", 0),
                             r.get("id", 0)))
    return rows


def get_intl_main_for_qualifier(qual_tid):
    """[2026-10] 예선 대회 id → 그 예선이 가리키는 본선 대회 id(아직 본선이 없으면 None).
    wc_qual → 같은 해 월드컵, cont_qual → 같은 해·같은 대륙 대륙컵(유로/유럽 네이션스컵).
    예선이 아닌 대회면 None."""
    conn = get_conn()
    try:
        q = conn.execute("SELECT year, kind, continent FROM intl_tournaments WHERE id=?",
                         (qual_tid,)).fetchone()
        if not q or q["kind"] not in ("wc_qual", "cont_qual", "oly_qual"):
            return None
        if q["kind"] == "oly_qual":   # [2026-10] U-23 올림픽 예선 → 같은 해 올림픽 본선
            r = conn.execute("SELECT id FROM intl_tournaments WHERE year=? AND kind='olympic' "
                             "ORDER BY id LIMIT 1", (q["year"],)).fetchone()
        elif q["kind"] == "wc_qual":
            r = conn.execute("SELECT id FROM intl_tournaments WHERE year=? AND kind='world' "
                             "ORDER BY id LIMIT 1", (q["year"],)).fetchone()
        else:
            # [2026-10 버그수정] 같은 해·같은 대륙 첫 대회를 그냥 집으면 유로 예선(유로 해)이
            # 같은 해 유럽 네이션스컵 본선으로, 네이션스 예선(짝수 해)은 본선(다음 해)을 못 찾았다.
            from constants import EURO_NAME
            ek = _effective_kind(q["kind"], None, q["year"], q["continent"])
            r = None
            if ek == "euro_qual":
                r = conn.execute("SELECT id FROM intl_tournaments WHERE year=? AND kind='continent' "
                                 "AND name=? ORDER BY id LIMIT 1", (q["year"], EURO_NAME)).fetchone()
            elif ek in ("cont_qual_eu", "cont_qual_am", "cont_qual_as", "cont_qual_af"):
                for yy in (q["year"] + 1, q["year"]):
                    r = conn.execute("SELECT id FROM intl_tournaments WHERE year=? AND kind='continent' "
                                     "AND continent=? AND name<>? ORDER BY id LIMIT 1",
                                     (yy, q["continent"], EURO_NAME)).fetchone()
                    if r:
                        break
            if r is None:
                r = conn.execute("SELECT id FROM intl_tournaments WHERE year=? AND kind IN "
                                 "('continent','region') AND continent=? ORDER BY id LIMIT 1",
                                 (q["year"], q["continent"])).fetchone()
        return r["id"] if r else None
    finally:
        conn.close()


def get_intl_qualifier_placements(tournament_id):
    """반환: [{"country", "flag", "continent"(국가 대륙), "placement"(표시 라벨),
    "rank_order", "tid"(그 나라가 뛴 예선 대회 id — 라인업 조회용, 컷오프는 None),
    "confederation"(그 예선의 연맹 — 유럽/아시아/아프리카/남미/북미)}]

    [2026-10 확장, 신민용 리포트: "국가 검색에서 예선전을 열면 우측에 예선 순위가 안 뜬다"]
    tournament_id에 예선 대회(wc_qual/cont_qual)를 넘겨도 된다 — 그때는 그 예선 하나(그 연맹)만
    순위를 만든다. 통과 여부는 본선이 있으면 본선 참가국으로, 본선이 아직 없으면(예선 직후)
    qual_results(예선 통과 기록)로 판정한다."""
    from constants import CONFEDERATIONS
    conn = get_conn()
    try:
        t = conn.execute("SELECT year, kind, continent FROM intl_tournaments WHERE id=?",
                         (tournament_id,)).fetchone()
        if not t:
            return []
        main_override = None
        _oly = t["kind"] in ("oly_qual", "olympic")   # [2026-10] U-23 올림픽
        if t["kind"] in ("wc_qual", "cont_qual", "oly_qual"):
            quals = [{"id": tournament_id, "continent": t["continent"]}]
            _main_tid = get_intl_main_for_qualifier(tournament_id)
            if _main_tid:
                tournament_id = _main_tid
            else:
                main_override = set(_qual_passed(conn, t["year"], t["kind"], t["continent"]))
        elif t["kind"] in ("world", "olympic"):
            quals = conn.execute(
                "SELECT id, continent FROM intl_tournaments WHERE year=? AND kind=? "
                "ORDER BY id", (t["year"], "oly_qual" if _oly else "wc_qual")).fetchall()
        elif t["kind"] in ("continent", "region") and t["continent"]:
            quals = conn.execute(
                "SELECT id, continent FROM intl_tournaments WHERE year=? AND kind='cont_qual' "
                "AND continent=? ORDER BY id", (t["year"], t["continent"])).fetchall()
        else:
            quals = []
        if not quals:
            return []
        if main_override is not None:
            main = main_override
            if not main:
                return []    # 예선이 아직 진행 중이라 통과국이 정해지지 않았다
        else:
            main = {r["country"] for r in conn.execute(
                "SELECT DISTINCT country FROM intl_entries WHERE tournament_id=?", (tournament_id,))}
        info = {r["name"]: (r["flag"] or "", r["continent"] or "") for r in conn.execute(
            "SELECT name, flag, continent FROM countries")}
        out = {}
        for q in quals:
            qid, conf = q["id"], (q["continent"] or "")
            entrants = {r["country"] for r in conn.execute(
                "SELECT DISTINCT country FROM intl_entries WHERE tournament_id=?", (qid,))}
            rec = {c: [0, 0, 0] for c in entrants}      # 승점, 득실차, 다득점(조별 1·2차 합산)
            stage2, po_teams = set(), set()
            for m in conn.execute(
                    "SELECT stage, home, away, home_score, away_score FROM intl_matches "
                    "WHERE tournament_id=? AND home_score>=0", (qid,)):
                if m["stage"] == "qual_po":
                    po_teams.update(x for x in (m["home"], m["away"]) if x)
                    continue
                if m["stage"] == "qual_group2":
                    stage2.update(x for x in (m["home"], m["away"]) if x)
                for side, gf, ga in ((m["home"], m["home_score"], m["away_score"]),
                                     (m["away"], m["away_score"], m["home_score"])):
                    if side in rec:
                        rec[side][0] += 3 if gf > ga else (1 if gf == ga else 0)
                        rec[side][1] += gf - ga
                        rec[side][2] += gf
            for c in entrants:
                if c in main:
                    order, label = (1, "예선 통과(PO)") if c in po_teams else (0, "예선 통과")
                elif c in po_teams:
                    order, label = 2, "예선 탈락(PO)"
                elif stage2 and c in stage2:
                    order, label = 3, "예선 탈락(2차 조별)"
                else:
                    order, label = 4, "예선 탈락(조별)"
                out.setdefault(c, (order, label, conf, rec.get(c, [0, 0, 0]), qid))
            # 같은 연맹인데 예선 명단에 없는 나라 = 하위 컷오프(경기 없이 탈락)
            conts = set(CONFEDERATIONS.get(conf, [conf]))
            for name, (_flag, cont) in info.items():
                if cont in conts and name not in entrants and name not in main:
                    # [2026-10] 올림픽은 "예선 진출 실패"(경기 없이 컷오프)와 "예선 탈락"을 구분해 적는다
                    out.setdefault(name, (5, "예선 진출 실패" if _oly else "예선 탈락(컷오프)",
                                          conf, [0, 0, 0], None))
        rows = []
        for c, (order, label, conf, r, qid) in out.items():
            flag, cont = info.get(c, ("", ""))
            rows.append({"country": c, "flag": flag, "continent": cont, "placement": label,
                         "rank_order": order, "tid": qid,
                         "confederation": conf,      # [2026-10] 그 나라가 치른 예선의 연맹(우측 대륙 버튼 필터용)
                         "_k": (order, _QUAL_CONF_ORDER.get(conf, 9), -r[0], -r[1], -r[2], c)})
        rows.sort(key=lambda x: x["_k"])
        for x in rows:
            x.pop("_k", None)
        return rows
    finally:
        conn.close()


# ─────────────────────────────────────────
# 7. 대회 상세 — 챔피언스리그
# ─────────────────────────────────────────
_CL_KO_STAGE_ORDER = ["PO", "R32", "R16", "QF", "SF", "TP", "F"]


def get_cl_tournament_detail(tournament_id, entry_table="cl_entries",
                              match_table="cl_matches", tournament_table="cl_tournaments"):
    """챔피언스리그(또는 매개변수로 지정한 다른 클럽대항전) 한 대회의 리그
    스테이지 순위표 + 토너먼트(녹아웃) 대진.
    [2026-07 스위스 방식 개편] 조별리그가 없어져서 groups 대신 단일
    league_standings 리스트를 반환한다. 기존 groups 키를 참조하던 옛
    UI가 있다면 빈 dict로라도 동작하도록 groups=[]는 계속 넣어둔다."""
    from competition.champions_engine import STAGE_KO
    conn = get_conn(); c = conn.cursor()

    entries = [dict(r) for r in c.execute(
        f"SELECT team_id, team_name, flag, country, grade, grp FROM {entry_table} "
        f"WHERE tournament_id=?", (tournament_id,)).fetchall()]
    # [2026-12-21] 2024년까지 유럽 대회는 8개 조 조별리그 — 참가팀 행에 grp(조 이름)가 있으면 조별 표로 돌려준다.
    _is_group = any(e.get("grp") for e in entries)
    # [2026-07 신설, 신민용 요청] 리그 스테이지 순위표 색칠(직행/플레이오프)에
    # 대륙별 컷 라인이 필요해서 continent도 같이 조회한다.
    t_row = c.execute(f"SELECT continent FROM {tournament_table} WHERE id=?", (tournament_id,)).fetchone()
    continent = t_row["continent"] if t_row else None
    league_tbl = {e["team_id"]: {
        "team_id": e["team_id"], "name": e["team_name"], "flag": e["flag"],
        "country": e["country"], "grade": e["grade"],
        "wins": 0, "draws": 0, "losses": 0, "gf": 0, "ga": 0} for e in entries}

    group_matches = {}
    for m in c.execute(
            f"SELECT home_team_id, away_team_id, home_score, away_score "
            f"FROM {match_table} WHERE tournament_id=? AND stage='league' "
            f"AND home_score>=0 ORDER BY week, id", (tournament_id,)).fetchall():
        h, a = league_tbl.get(m["home_team_id"]), league_tbl.get(m["away_team_id"])
        if not h or not a:
            continue
        if _is_group:
            _g = next((e["grp"] for e in entries if e["team_id"] == m["home_team_id"]), None) or "?"
            group_matches.setdefault(_g, []).append(
                {"home": h["name"], "away": a["name"],
                 "home_country": h.get("country"), "away_country": a.get("country"),
                 "home_score": m["home_score"], "away_score": m["away_score"]})
        h["gf"] += m["home_score"]; h["ga"] += m["away_score"]
        a["gf"] += m["away_score"]; a["ga"] += m["home_score"]
        if m["home_score"] > m["away_score"]:   h["wins"] += 1;  a["losses"] += 1
        elif m["home_score"] < m["away_score"]: a["wins"] += 1;  h["losses"] += 1
        else:                                   h["draws"] += 1; a["draws"] += 1
    league_standings = list(league_tbl.values())
    for r in league_standings:
        r["pts"] = r["wins"] * 3 + r["draws"]
        r["gd"] = r["gf"] - r["ga"]
    league_standings.sort(key=lambda r: (-r["pts"], -r["gd"], -r["gf"]))

    # [2026-11-13] SELECT * — 홈·원정 2경기 기록(leg/slot/합산)도 같이. 슈퍼컵 표엔 leg가 없어 leg_of가 0으로 읽는다.
    ko_rows = c.execute(
        f"SELECT * FROM {match_table} WHERE tournament_id=? AND "
        f"stage NOT IN ('league') AND home_score>=0 ORDER BY id",
        (tournament_id,)).fetchall()

    # 팀명/국기 매핑 (entries가 이 대회의 전체 출전팀을 이미 담고 있으므로
    # 녹아웃 단계에 나오는 team_id는 항상 여기서 찾아진다)
    team_info = {e["team_id"]: e for e in entries}
    conn.close()

    ko_by_stage = {}
    for m in ko_rows:
        m = dict(m)
        m["home_info"] = team_info.get(m["home_team_id"], {})
        m["away_info"] = team_info.get(m["away_team_id"], {})
        ko_by_stage.setdefault(m["stage"], []).append(m)
    # [2026-11-13] 1·2차전 행은 대진(slot)별로 1차전→2차전 순서로 붙여 둔다(화면이 두 줄씩 묶어 그린다).
    from competition.competition_common import leg_of
    _two_leg = False
    for _s, _ms in ko_by_stage.items():
        for _m in _ms:
            _m["leg"] = leg_of(_m)
            if _m["leg"]:
                _two_leg = True
        if any(_m["leg"] for _m in _ms):
            _ms.sort(key=lambda r: (r.get("slot") or 0, r["leg"], r.get("id") or 0))
    knockout = [{"stage": s, "stage_ko": STAGE_KO.get(s, s), "matches": ko_by_stage[s],
                 "two_leg": any(_m["leg"] for _m in ko_by_stage[s])}
                for s in _CL_KO_STAGE_ORDER if s in ko_by_stage]

    groups, qualified = {}, set()
    if _is_group:
        _grp_of = {e["team_id"]: e.get("grp") or "?" for e in entries}
        for r in league_standings:   # 이미 승점·득실·다득점 순 → 조 안 순서도 그대로
            groups.setdefault(_grp_of.get(r["team_id"], "?"), []).append(r)
        groups = dict(sorted(groups.items()))
        if knockout:
            for _m in knockout[0]["matches"]:
                for _side in ("home_info", "away_info"):
                    _nm = (_m.get(_side) or {}).get("team_name")
                    if _nm:
                        qualified.add(_nm)
        league_standings = []
    return {"groups": groups, "league_standings": league_standings, "knockout": knockout,
            "qualified": qualified, "group_matches": group_matches,
            "continent": continent, "comp_kind": _comp_kind_from_entry_table(entry_table),
            # [2026-11-13] 챔스·유로파·컨퍼런스: 3·4위 대신 4강(예전 기록 포함) / 2경기 형식 대회 여부
            "semis_merge": match_table in _SEMIS_MERGE_TABLES, "two_leg": _two_leg}


def _comp_kind_from_entry_table(entry_table: str) -> str:
    """[2026-08 신설, 신민용 리포트: "역대 기록 상세의 직행/플레이오프
    범례가 유로파/컨퍼런스도 챔스 컷(북남미 1~16/17~48)을 그대로 쓰고
    있다"] get_cl_tournament_detail이 챔스/유로파/컨퍼런스 셋 다 처리
    하는 공용 함수라, entry_table로 실제 어느 대회인지 구분해 UI(world_
    browser_window._build_league_standings_table)에 넘겨준다."""
    return {"cl_entries": "champions", "el_entries": "europa",
            "ecl_entries": "conference"}.get(entry_table, "champions")


def get_el_tournament_detail(tournament_id):
    """[2026-08 신설] 유로파리그 대회 상세 — get_cl_tournament_detail을 el_* 테이블로."""
    return get_cl_tournament_detail(tournament_id, entry_table="el_entries",
                                     match_table="el_matches", tournament_table="el_tournaments")


def get_ecl_tournament_detail(tournament_id):
    """[2026-08 신설] 컨퍼런스리그 대회 상세 — get_cl_tournament_detail을 ecl_* 테이블로."""
    return get_cl_tournament_detail(tournament_id, entry_table="ecl_entries",
                                     match_table="ecl_matches", tournament_table="ecl_tournaments")


def get_super_cup_tournament_detail(tournament_id):
    """[2026-08 신설, 10순위] 슈퍼컵 대회 상세 — get_cl_tournament_detail을
    sc_* 테이블로. 슈퍼컵은 리그 스테이지가 없어서(4팀 다이렉트 토너먼트)
    league_standings는 참가 4팀이 전적 0-0-0인 채로만 나온다 — 화면에서는
    knockout(준결승/3·4위전/결승) 대진표 부분만 의미가 있다."""
    return get_cl_tournament_detail(tournament_id, entry_table="sc_entries",
                                     match_table="sc_matches", tournament_table="sc_tournaments")


# ─────────────────────────────────────────
# 7. 역대 클럽 월드컵 기록 (2026-07 신설)
# ─────────────────────────────────────────
_CWC_KO_STAGE_ORDER = ["R16", "QF", "SF", "TP", "F"]


def _batch_cwc_placements(tournament_ids, conn):
    """get_cl_history의 _batch_cl_placements와 완전히 동일한 패턴 —
    cwc_matches는 cl_matches와 스키마가 같으므로 champions_engine._winner_of를
    그대로 재사용한다."""
    from competition.champions_engine import _winner_of
    if not tournament_ids:
        return {}
    ph = ",".join("?" * len(tournament_ids))
    rows = conn.execute(
        f"""SELECT * FROM cwc_matches WHERE tournament_id IN ({ph})
            AND stage IN ('F','TP') AND home_score>=0
            ORDER BY id""", list(tournament_ids)).fetchall()
    latest = {}
    for r in rows:
        latest[(r["tournament_id"], r["stage"])] = dict(r)

    out = {}
    for tid in tournament_ids:
        fm = latest.get((tid, "F"))
        if not fm:
            continue
        winner = _winner_of(fm)
        runner_up = fm["away_team_id"] if winner == fm["home_team_id"] else fm["home_team_id"]
        third = fourth = None
        tp = latest.get((tid, "TP"))
        if tp:
            third = _winner_of(tp)
            fourth = tp["away_team_id"] if third == tp["home_team_id"] else tp["home_team_id"]
        out[tid] = {"winner": winner, "runner_up": runner_up, "third": third, "fourth": fourth}
    return out


def get_cwc_history(limit=100000):
    """완료된 클럽 월드컵 대회의 연도별 1~4위(팀명+국가) 목록.
    get_cl_history와 완전히 동일한 구조 — 4년에 한 번뿐이라 limit 기본값
    100이면 사실상 게임 전체 기간을 다 담는다."""
    conn = get_conn(); c = conn.cursor()
    rows = [dict(r) for r in c.execute(
        """SELECT t.id, t.year, t.name
           FROM cwc_tournaments t
           WHERE t.status='done' AND t.winner_team_id != 0
           ORDER BY t.year DESC, t.id DESC LIMIT ?""", (limit,)).fetchall()]

    placements_by_row = []
    all_tids = set()
    tournament_ids = [r["id"] for r in rows]
    placements_map = _batch_cwc_placements(tournament_ids, conn)
    for r in rows:
        pl = placements_map.get(r["id"]) or {}
        placements_by_row.append(pl)
        for key in ("winner", "runner_up", "third", "fourth"):
            if pl.get(key):
                all_tids.add(pl[key])

    team_info = {}
    if all_tids:
        ph = ",".join("?" * len(all_tids))
        for tr in c.execute(
                f"""SELECT tm.id, tm.name, cn.flag, cn.name as country
                    FROM teams tm
                    LEFT JOIN leagues l ON tm.league_id = l.id
                    LEFT JOIN countries cn ON l.country_id = cn.id
                    WHERE tm.id IN ({ph})""", list(all_tids)).fetchall():
            team_info[tr["id"]] = {"name": tr["name"], "flag": tr["flag"] or "",
                                   "country": tr["country"] or ""}
    conn.close()

    for r, pl in zip(rows, placements_by_row):
        for key in ("winner", "runner_up", "third", "fourth"):
            tid = pl.get(key)
            info = team_info.get(tid) if tid else None
            r[f"{key}_name"] = info["name"] if info else ""
            r[f"{key}_flag"] = info["flag"] if info else ""
            r[f"{key}_country"] = info["country"] if info else ""
    return rows


# [2026-08 신설, 신민용 요청: "클럽 월드컵에도 역대 1~4위를 가장 많이
# 차지한 팀 순위를 보여달라"] 대륙 필터가 없는 대회라(원래부터 전
# 대륙이 섞여 참가) continent 인자 없이 전체 역사를 그대로 집계한다.
def get_cwc_rank_leaders():
    rows = get_cwc_history(limit=999999)
    return _rank_leaders_from_rows(rows, ("winner", "runner_up", "third", "fourth"),
                                    "{key}_name", "{key}_country")


def get_cwc_tournament_detail(tournament_id):
    """클럽 월드컵 한 대회의 8개조 조별리그 순위표 + 토너먼트(녹아웃) 대진.
    get_cl_tournament_detail과 같은 반환 형태를 쓰되, '리그 스테이지'
    대신 '조별리그'(8조×4팀)이므로 groups 키를 실제로 채워서 반환한다."""
    conn = get_conn(); c = conn.cursor()

    entries = [dict(r) for r in c.execute(
        "SELECT team_id, team_name, country, grp, grade FROM cwc_entries "
        "WHERE tournament_id=?", (tournament_id,)).fetchall()]
    team_info = {e["team_id"]: e for e in entries}

    groups_tbl = {}
    for e in entries:
        g = e["grp"] or "?"
        groups_tbl.setdefault(g, {})[e["team_id"]] = {
            "team_id": e["team_id"], "name": e["team_name"], "flag": "",
            "country": e["country"], "grade": e["grade"],
            "wins": 0, "draws": 0, "losses": 0, "gf": 0, "ga": 0}

    group_matches = {}      # [2026-10 6번] 조별 경기 결과(get_intl_tournament_detail과 같은 형태)
    for m in c.execute(
            "SELECT home_team_id, away_team_id, home_score, away_score "
            "FROM cwc_matches WHERE tournament_id=? AND stage='group' "
            "AND home_score>=0 ORDER BY id", (tournament_id,)).fetchall():
        for g, tbl in groups_tbl.items():
            h, a = tbl.get(m["home_team_id"]), tbl.get(m["away_team_id"])
            if not h or not a:
                continue
            group_matches.setdefault(g, []).append(
                {"home": h["name"], "away": a["name"],
                 "home_country": h.get("country"), "away_country": a.get("country"),
                 "home_score": m["home_score"], "away_score": m["away_score"]})
            h["gf"] += m["home_score"]; h["ga"] += m["away_score"]
            a["gf"] += m["away_score"]; a["ga"] += m["home_score"]
            if m["home_score"] > m["away_score"]:   h["wins"] += 1;  a["losses"] += 1
            elif m["home_score"] < m["away_score"]: a["wins"] += 1;  h["losses"] += 1
            else:                                   h["draws"] += 1; a["draws"] += 1
            break   # 이 매치는 한 조에만 속하므로 찾으면 바로 중단

    groups = {}
    for g, tbl in sorted(groups_tbl.items()):
        rows = list(tbl.values())
        for r in rows:
            r["pts"] = r["wins"] * 3 + r["draws"]
            r["gd"] = r["gf"] - r["ga"]
        rows.sort(key=lambda r: (-r["pts"], -r["gd"], -r["gf"]))
        groups[g] = rows

    ko_rows = c.execute(
        "SELECT stage, home_team_id, away_team_id, home_score, away_score, "
        "pso_winner, pso_score FROM cwc_matches WHERE tournament_id=? AND "
        "stage!='group' AND home_score>=0 ORDER BY id",
        (tournament_id,)).fetchall()
    conn.close()

    _CWC_STAGE_KO = {"R16": "16강", "QF": "8강", "SF": "4강", "F": "결승", "TP": "3/4위전"}
    ko_by_stage = {}
    for m in ko_rows:
        m = dict(m)
        m["home_info"] = team_info.get(m["home_team_id"], {})
        m["away_info"] = team_info.get(m["away_team_id"], {})
        ko_by_stage.setdefault(m["stage"], []).append(m)
    knockout = [{"stage": s, "stage_ko": _CWC_STAGE_KO.get(s, s), "matches": ko_by_stage[s]}
                for s in _CWC_KO_STAGE_ORDER if s in ko_by_stage]

    return {"groups": groups, "league_standings": [], "knockout": knockout,
            "group_matches": group_matches}

def get_po_results(league_id, year, direction="relegation"):
    # [2026-10 병역 시스템] 군데스리가는 별도 표(military_po)에서 읽는다.
    try:
        from military_service import get_military_po_rows
        _mc = get_conn()
        try:
            _mil_rows = get_military_po_rows(_mc, league_id, year, direction)
        finally:
            _mc.close()
        if _mil_rows is not None:
            return _mil_rows
    except Exception:
        pass
    return _get_po_results_regular(league_id, year, direction)


def _get_po_results_regular(league_id, year, direction="relegation"):
    """[2026-07 신설, 확장] 이 리그가 관련된 승강 플레이오프 결과를 그 해
    기준으로 반환한다. direction으로 어느 쪽 경계를 볼지 고른다:
      - "relegation": 이 리그가 위(upper)인 경계 — 강등 플레이오프
        (예: 2부 페이지에서 "2부→3부" 경계)
      - "promotion":  이 리그가 아래(lower)인 경계 — 승급 플레이오프
        (예: 2부 페이지에서 "1부→2부" 경계, 즉 2부팀이 1부로 올라가려는 쪽)
    [2026-07 신민용 확정: "칸을 두 개로 나눠서 좌측엔 승급, 우측엔 강등을
    같이 보여줘야 한다"] 예전엔 upper만 봐서 맨 위/맨 아래 리그가 아닌
    중간 리그(2부/3부 등)는 자기 위쪽 경계(승급 PO)가 아예 안 보였다 —
    같은 화면에 두 방향을 나란히 보여주려면 이 함수를 양방향으로 호출할
    수 있어야 한다.

    시즌 상세(연도 클릭) 화면 하단에 "승강전 어떻게 진행됐는지"를 보여주기
    위한 용도 — po_matches/po_tournaments는 promotion_log와 마찬가지로
    별도 정리 없이 계속 남아있으므로 과거 시즌도 그대로 조회된다.

    홈/원정 각각의 소속 부수(tier)도 함께 반환한다 — 승강 PO는 정의상
    서로 다른 부수 팀끼리 붙으므로("리서(4부) vs UNA(4부)"처럼 같은
    부수로 잘못 보이면 혼란스럽다), 화면에서 "팀명(N부)"로 명확히
    구분해서 보여줄 수 있게 한다."""
    conn = get_conn()
    _match_field = "t.upper_league_id" if direction == "relegation" else "t.lower_league_id"
    rows = conn.execute(
        f"""SELECT m.match_key, m.home_team_id, m.away_team_id,
                  m.home_score, m.away_score, m.pso_score, m.pso_winner, m.is_boundary,
                  t.upper_league_id, t.lower_league_id
           FROM po_matches m JOIN po_tournaments t ON m.tournament_id=t.id
           WHERE t.year=? AND {_match_field}=?
             AND m.home_score!=-1
           ORDER BY m.id""",
        (year, league_id)).fetchall()
    out = []
    _STAGE_KO = {"Q1": "하위리그 예선", "SF1": "준결승", "SF2": "준결승",
                 "LF": "하위리그 결승", "F": "최종 승강전"}
    for r in rows:
        upper_tier = conn.execute("SELECT tier FROM leagues WHERE id=?",
                                   (r["upper_league_id"],)).fetchone()
        lower_tier = conn.execute("SELECT tier FROM leagues WHERE id=?",
                                   (r["lower_league_id"],)).fetchone()
        upper_tier = upper_tier["tier"] if upper_tier else 0
        lower_tier = lower_tier["tier"] if lower_tier else 0
        ht = conn.execute("SELECT name, league_id FROM teams WHERE id=?",
                           (r["home_team_id"],)).fetchone()
        at = conn.execute("SELECT name, league_id FROM teams WHERE id=?",
                           (r["away_team_id"],)).fetchone()
        # [주의] teams.league_id는 이미 PO 결과가 반영된 "현재" 소속이라,
        # PO 시작 시점의 소속(위/아래 어느 쪽 대표였는지)과 다를 수 있다
        # (이겨서 이미 위 리그로 옮겨간 뒤일 수 있음). 그래서 teams.league_id
        # 로 tier를 되짚지 않고, 이 매치가 속한 tournament의 upper/lower_tier
        # 값 자체를 그대로 쓴다 — 다만 예선(Q1/SF/LF)은 양쪽 다 lower 소속
        # 이므로 그 경우엔 둘 다 lower_tier로 표시한다.
        _is_boundary = bool(r["is_boundary"])
        out.append({
            "stage": _STAGE_KO.get(r["match_key"], r["match_key"]),
            "home": ht["name"] if ht else "?", "away": at["name"] if at else "?",
            "home_tier": upper_tier if _is_boundary else lower_tier,
            "away_tier": lower_tier,
            "home_score": r["home_score"], "away_score": r["away_score"],
            "pso_score": r["pso_score"], "is_boundary": _is_boundary,
            "home_won": (r["pso_winner"] == r["home_team_id"]) if r["pso_winner"]
                        else (r["home_score"] > r["away_score"]),
        })
    conn.close()
    return out


# [2026-09 신설, 신민용 리포트: "20년 정도 쌓이면 세계기록실이 묵직하다 /
# 팀·국가 요약 복사도 선수 커리어가 길어질수록 느려진다"] [PERF-WB-TAB] 실측:
# 선수 검색 한 번에 get_ai_player_career_history가 0.13~0.35s, SQL 1,674~3,032회
# — 그 대부분이 get_team_history의 "연도마다 리그/승강/컵/CL·EL·ECL/하부컵/
# 슈퍼컵/클럽월드컵을 각각 조회"하는 연도×대회 N+1이었다. 게다가 선수 커리어는
# 거쳐간 팀마다 그 팀의 "전체 역사"(선수가 오기 전·떠난 뒤 연도까지)를 매번
# 새로 계산했고, 요약 복사는 같은 팀 선수 수십 명에 대해 그걸 반복했다.
#
# 연도별 팀 기록 한 줄(entry)은 그 해(year, season, league_id)와 team_id만으로
# 정해지고, "이미 끝난 해"(현재 게임 연도보다 과거)는 이후 절대 바뀌지 않는다
# (승강·컵·대항전 결과가 전부 확정됨). 그래서 과거 연도 entry만 메모리에
# 캐시한다 — 진행 중인 올해는 매번 새로 계산하므로 경기가 진행돼도 항상 최신.
# 새 게임(reset_game_data)·DB 초기화(init_db) 때는 database.py가 이 캐시를
# 비운다(같은 team_id·연도가 새 게임에서 재사용되므로 필수 — 메모리 교훈 1순위
# "새 게임에 이전 판 데이터가 남는" 패턴과 같은 위험).
# 캐시에서 꺼낼 때는 항상 복사본을 돌려줘서, 호출부가 받은 dict를 고쳐도
# 캐시가 오염되지 않는다.
_TEAM_YEAR_ENTRY_CACHE: dict = {}   # (team_id, year, season, league_id) -> entry dict
# 메모리 상한 — 전 세계 팀×연도를 전부 둘러보는 극단적인 경우에도 캐시가
# 끝없이 커지지 않게, 이 개수를 넘으면 통째로 비우고 다시 쌓는다(한 줄이
# 문자열 몇 개짜리 작은 dict라 5만 개여도 수십 MB 수준).
_TEAM_YEAR_ENTRY_CACHE_MAX = 50000


def clear_team_history_cache():
    """새 게임/DB 초기화 시 database.py가 호출 — 위 캐시 주석 참고."""
    _TEAM_YEAR_ENTRY_CACHE.clear()
    _PO_SIDE_CACHE.clear()
    # [2026-11-22] A매치 기록 캐시도 비운다 — 기록 시점 키(_record_stamp)가 연도·건수라 새 판이 우연히 같은 값이면
    # 이전 판 순위가 보일 수 있다.
    _AMATCH_PAST_CACHE.clear()
    _INTL_PAST_BUNDLE.clear()    # [2026-11-27] 세계 단일 시즌 전체·A매치·통산 국가대표 묶음도 같은 이유
    _WORLD_REC_CACHE.clear()     # [2026-11-27] 세계 기록 순위 캐시
    _YOUTH_ALUMNI_CACHE.clear()  # [2026-11-27] 선수 검색 유스 출신 집합


# [2026-10 18번, 신민용 요청: "승격 플레이오프에 들어갔던 팀은 [승격 플레이오프 탈락](귤색),
# 강등 플레이오프 참가팀은 [강등 플레이오프 생존]"] 연도 → {팀 id: {(위 리그 id, 아래 리그 id)}}.
# 끝난 해의 PO 기록은 바뀌지 않으므로 올해 이전만 캐시한다(새 게임 때 위 함수가 비움).
_PO_SIDE_CACHE: dict = {}

PO_FAIL_TAG = "[승격 플레이오프 탈락]"
PO_SURVIVE_TAG = "[강등 플레이오프 생존]"
# [2026-12-11] 군데스리가 승강전 — 팀은 그대로, 선수단만 이동(military_service.swap_military_rosters).
MIL_RELEG_TAG = "[승강전 패배 · 선수단 {tier}부 강등]"
MIL_PROMO_TAG = "[승강전 승리 · 선수단 {tier}부 진급]"
MIL_TAG_RE = r"\[승강전 (?:승리|패배) · 선수단 \d+부 (?:진급|강등)\]"


def _po_sides_for_year(conn, year):
    year = int(year)
    hit = _PO_SIDE_CACHE.get(year)
    if hit is not None:
        return hit
    out = {}
    try:
        for r in conn.execute(
                """SELECT m.home_team_id, m.away_team_id, t.upper_league_id, t.lower_league_id
                   FROM po_matches m JOIN po_tournaments t ON t.id = m.tournament_id
                   WHERE t.year = ? AND m.home_score != -1""", (year,)).fetchall():
            for tid in (r[0], r[1]):
                if tid:
                    out.setdefault(int(tid), set()).add((r[2], r[3]))
    except Exception:
        return {}
    if year < get_current_game_year():
        _PO_SIDE_CACHE[year] = out
    return out


def get_team_season_result(team_id, year):
    """[2026-11-13 신설, 신민용 요청: "오퍼·입단 카드에 승격만 뜨지 말고 성적도 — 직행이면 파란색 순위, 승강
    플레이오프면 그에 맞게, 강등도"] 그 팀의 그 해 리그 성적 한 줄(get_team_history와 같은 계산·캐시).
    반환 {league_name, league_tier, rank, teams, record, pts, result, dest, champion} 또는 None(기록 없음).
    result: "promo"(직행 승격) / "po_promo"(PO 승격) / "releg"(직행 강등) / "po_releg"(PO 강등) /
    "po_fail"(승격 PO 탈락) / "po_survive"(강등 PO 생존) / "mil_promo"·"mil_releg"(군데스리가 승강전 — 선수단만
    이동, 2026-12-11) / None."""
    try:
        rows = (get_team_history(int(team_id), year_range=(int(year), int(year) + 1)) or {}).get("years") or []
    except Exception:
        return None
    for e in rows:
        if e.get("league_rank"):
            return {"league_name": " ".join(x for x in (e.get("league_name"), e.get("league_region")) if x),
                    "league_tier": e.get("league_tier"),
                    "rank": e.get("league_rank"), "teams": e.get("league_teams"),
                    "record": e.get("league_record"), "pts": e.get("league_pts"),
                    "result": e.get("league_result"), "dest": e.get("league_dest"),
                    "champion": bool(e.get("league_champion"))}
    return None


REGION_TITLE_TAG = "[MLS컵 우승]"      # [2026-12-22] 권역 리그(미국 1부)의 리그 우승 표시 — 권역 1위와 우승은 다르다
_RANK1_TEXT_RE = re.compile(r"\[1등(?:/\d+팀)?\]")
_REGION_TEXT_RE = None


def is_region_league_text(text):
    """리그 칸 글자가 권역 리그("메이저 리그 사커 동부(1부) [1등/15팀]")인가 — 권역 이름은 data/leagues.py LEAGUE_REGIONS."""
    global _REGION_TEXT_RE
    if _REGION_TEXT_RE is None:
        from data.leagues import LEAGUE_REGIONS
        labels = sorted({x for cfg in LEAGUE_REGIONS.values() for x in cfg["labels"]})
        _REGION_TEXT_RE = re.compile(r" (?:%s)\(\d+부\)" % "|".join(map(re.escape, labels)))
    return bool(_REGION_TEXT_RE.search(text or ""))


def is_league_title_text(text):
    """리그 칸 글자가 그 리그 우승(1등)인가 — 통산 수상 집계가 전부 이 함수를 쓴다. 권역 리그는 MLS컵 우승만."""
    t = text or ""
    return REGION_TITLE_TAG in t or bool(_RANK1_TEXT_RE.search(t) and not is_region_league_text(t))


def league_text_color(text, champion=False):
    """[2026-10 18번] 리그 칸 글자색 — 팀 검색·선수 커리어·감독 커리어가 같이 쓴다.
    실제 승격(파랑) > 실제 강등(빨강) > 승격 PO 탈락(귤색) > 강등 PO 생존(연한 빨강) >
    1부 우승(금색) > 그 외. 예전엔 글자에 "승격"/"강등"만 있으면 색을 칠해서, PO 표기가
    생기면 "승격 플레이오프 탈락"이 승격(파랑)으로 잘못 칠해진다 — 실제 이동 표기
    ("…로 승격]" / 진행 중인 올해 "…에서 승격]")로만 판정한다."""
    t = text or ""
    if "로 승격]" in t or "에서 승격]" in t or ("선수단 " in t and "부 진급]" in t):
        return "#4da6ff"
    if "로 강등]" in t or "에서 강등]" in t or ("선수단 " in t and "부 강등]" in t):
        return "#ff5555"
    if PO_FAIL_TAG in t:
        return "#ffa040"
    if PO_SURVIVE_TAG in t:
        return "#ff9e9e"
    if champion:
        return "#ffd700"
    return "#ddd"


def get_team_history(team_id: int, year_range=None):
    """[2026-07 신설] "팀 검색" → 팀 클릭 시 보여줄 연도별 기록.

    [2026-09 성능, 위 _TEAM_YEAR_ENTRY_CACHE 주석 참고] year_range=(lo, hi)를
    넘기면 lo <= year < hi인 연도만 계산한다(lo/hi가 None이면 그쪽은 제한
    없음) — 선수 커리어가 "그 팀에 실제로 있었던 연도"만 필요할 때 쓴다.
    각 연도 entry는 다른 연도와 무관하게 계산되므로, 걸러낸 결과는 전체를
    계산한 뒤 같은 연도만 고른 것과 완전히 같다(awards도 걸러낸 연도 기준).
    생략하면 예전과 똑같이 전체 연도.
    리그 성적(순위+승격/강등 여부), 국내컵 도달 라운드, 챔피언스리그
    도달 스테이지를 연도 내림차순으로 묶어 반환한다.

    감독 이름 등은 아예 추적하는 시스템이 없어서(신민용 확정: 필요 없음)
    안 넣는다 — 순수 "그 해 성적 기록"만.

    [자료 출처] 리그 성적은 match_results(+archive)에서 직접 집계(항상
    정확, 앞서 get_league_champions와 동일한 원칙). 승격/강등 여부는
    promotion_log를 팀 이름+연도로 조회(팀 이름 충돌 가능성은 낮지만
    있을 수 있어 from_league_id로 한 번 더 좁힌다). 컵대회/챔스는
    cup_matches/cl_matches가 전 세계 모든 팀의 경기를 매년 계속
    쌓아두는(삭제 안 함) 원본 데이터라, 그 팀의 마지막 경기 라운드를
    "도달한 곳"으로 역산한다."""
    from game_engine import get_league_standings
    conn = get_conn()

    trow = conn.execute("SELECT name FROM teams WHERE id=?", (team_id,)).fetchone()
    if not trow:
        conn.close()
        return {"awards": {"league": 0, "cup": 0, "cl": 0, "cwc": 0,
                            "cl_champions": 0, "el_champions": 0, "ecl_champions": 0,
                            "sc_champions": 0, "dsc_champions": 0, "lower_cup_champions": 0}, "years": []}
    team_name = trow["name"]

    yr_rows = conn.execute(
        """SELECT DISTINCT season, year, league_id FROM match_results
           WHERE (home_team_id=? OR away_team_id=?) AND home_score>=0
           UNION
           SELECT DISTINCT season, year, league_id FROM match_results_archive
           WHERE (home_team_id=? OR away_team_id=?) AND home_score>=0
           UNION
           SELECT DISTINCT season, year, league_id FROM league_season_standings
           WHERE team_id=?""",
        (team_id, team_id, team_id, team_id, team_id)).fetchall()
    by_year = {}
    for r in yr_rows:
        by_year[(r["year"], r["season"])] = r["league_id"]
    if year_range is not None:
        _lo, _hi = year_range
        by_year = {k: v for k, v in by_year.items()
                   if (_lo is None or k[0] >= _lo) and (_hi is None or k[0] < _hi)}
    # 이미 끝난 해(현재 게임 연도 미만)만 캐시 대상 — 위 캐시 주석 참고.
    _cur_row = conn.execute("SELECT current_year FROM my_player WHERE id=1").fetchone()
    _cache_before_year = _cur_row["current_year"] if _cur_row and _cur_row["current_year"] else None

    _CL_STAGE_KO = {"league": "리그 스테이지", "PO": "플레이오프",
                    "R32": "32강", "R16": "16강", "QF": "8강", "SF": "4강",
                    "F": "결승", "TP": "3/4위전"}
    _CL_STAGE_ORDER = ["league", "PO", "R32", "R16", "QF", "SF", "F"]
    # [2026-08 신설, 신민용 리포트: "팀 검색 이후 기록에 클럽 월드컵 기록이
    # 없는거 같은데?"] 리그/컵/챔스는 있는데 클럽 월드컵만 빠져 있었다 —
    # club_world_cup_engine.py 실제 stage 값(group/SF/TP/F)에 맞춘 매핑.
    _CWC_STAGE_KO = {"group": "조별리그", "R16": "16강", "QF": "8강",
                     "SF": "4강", "TP": "3/4위전", "F": "결승"}
    _CWC_STAGE_ORDER = ["group", "R16", "QF", "SF", "TP", "F"]

    def _cwc_match_winner(m):
        """그 경기의 승자 team_id. 무승부면 PSO 승자, PSO도 없으면 None."""
        if m["home_score"] == m["away_score"]:
            return m["pso_winner"] or None
        return m["home_team_id"] if m["home_score"] > m["away_score"] else m["away_team_id"]

    def _wdl_record(matches, team_id):
        """[2026-08 신설, 신민용 요청: "팀 검색에서 리그뿐 아니라 국내컵/
        챔스/클럽월드컵도 각자 승무패를 보여달라"] 경기 목록(홈/원정/스코어,
        토너먼트면 pso_winner도)을 받아 그 팀 기준 "W승 D무 L패" 문자열을
        만든다. 토너먼트는 무승부면 승부차기로 갈리므로(pso_winner 존재),
        그 경우는 무승부가 아니라 승/패로 센다 — 리그처럼 pso_winner가 없는
        진짜 무승부만 "무"로 집계된다.
        """
        w = d = l = 0
        for m in matches:
            is_home = m["home_team_id"] == team_id
            my_score = m["home_score"] if is_home else m["away_score"]
            opp_score = m["away_score"] if is_home else m["home_score"]
            if my_score > opp_score:
                w += 1
            elif my_score < opp_score:
                l += 1
            else:
                pso_winner = m["pso_winner"] if "pso_winner" in m.keys() else None
                if pso_winner:
                    if pso_winner == team_id:
                        w += 1
                    else:
                        l += 1
                else:
                    d += 1
        return f"{w}승 {d}무 {l}패"

    out = []
    for (year, season), league_id in sorted(by_year.items(), key=lambda x: -x[0][0]):
        _ck = (team_id, year, season, league_id)
        _cacheable = _cache_before_year is not None and year < _cache_before_year
        if _cacheable and _ck in _TEAM_YEAR_ENTRY_CACHE:
            _cached = _TEAM_YEAR_ENTRY_CACHE[_ck]
            if _cached is not None:          # None = "그 해 표시할 기록 없음"도 캐시
                out.append(dict(_cached))
            continue
        entry = {"year": year, "league": None, "cup": None, "cl": None, "cwc": None, "sc": None,
                  "dsc": None,
                  "league_record": None, "cup_record": None, "cl_record": None, "cwc_record": None,
                  "sc_record": None, "dsc_record": None,
                  # [2026-12-14 신설] 카라바오컵(잉글랜드 리그컵) — 국내컵 칸 아래에 이어 표시(화면).
                  "carabao": None, "carabao_record": None, "carabao_champion": False,
                  # [2026-08 신설, 신민용 요청: "우승했으면 원래 챔스 표시색(금색)으로
                  # 하이라이트"] UI가 텍스트("[1등]"/"[우승]")를 다시 파싱하지
                  # 않도록, 여기서 판정한 결과를 명시적 bool로 같이 내려준다.
                  "league_champion": False, "cup_champion": False, "cwc_champion": False,
                  "cl_champion": False, "cl_kind": None, "sc_champion": False, "dsc_champion": False}

        # ── 리그 성적 ──────────────────────────────────────
        lg = conn.execute("SELECT name, tier FROM leagues WHERE id=?", (league_id,)).fetchone()
        standings = get_league_standings(league_id, season=season, conn=conn)
        rank = next((i + 1 for i, s in enumerate(standings) if s["id"] == team_id), None)
        my_row = next((s for s in standings if s["id"] == team_id), None)
        if my_row:
            entry["league_record"] = f"{my_row['wins']}승 {my_row['draws']}무 {my_row['losses']}패"
        if lg and rank:
            move = conn.execute(
                """SELECT pl.to_tier, l2.name as dest_name FROM promotion_log pl
                   JOIN leagues l2 ON pl.to_league_id=l2.id
                   WHERE pl.year=? AND pl.team_name=? AND pl.from_league_id=?""",
                (year, team_name, league_id)).fetchone()
            if not move:
                # [2026-07 버그수정, 신민용 리포트로 발견] 새 게임 시작 시
                # 초기 역사(2000~2006년 등)를 미리 채워 넣는 "시드" 과정이
                # from_league_id/to_league_id가 생기기 전 코드로 만들어진
                # 것이라(실측: promotion_log 9688건 전부 0), 정확 매칭이
                # 안 통한다. 이 경우엔 원산지 리그 이름(league_name, 이
                # 컬럼의 관례상 "떠난" 리그 이름)과 국가(country_id로
                # 리그를 좁혀서)로 대체 매칭한다 — 나라별로 흔히 겹치는
                # 이름("프리메라 디비시온" 등) 문제를 국가로 한 번 더
                # 걸러서 피한다.
                _country_row = conn.execute(
                    "SELECT country_id FROM leagues WHERE id=?", (league_id,)).fetchone()
                _cid = _country_row["country_id"] if _country_row else None
                move = conn.execute(
                    """SELECT pl.to_tier, l2.name as dest_name FROM promotion_log pl
                       JOIN leagues l2 ON l2.country_id=? AND l2.tier=pl.to_tier
                       WHERE pl.year=? AND pl.team_name=? AND pl.from_tier=?
                         AND pl.league_name=?""",
                    (_cid, year, team_name, lg["tier"], lg["name"])).fetchone()
            move_txt = ""
            # [2026-11-13 신설] 화면이 글자를 다시 파싱하지 않도록 구조화한 값도 같이 싣는다 — 오퍼·입단 카드의
            # "지난 시즌 성적"(순위 + 직행/PO 승격·강등 색)이 쓴다. 기존 "league" 글자는 그대로.
            _sides = _po_sides_for_year(conn, year).get(int(team_id)) or ()
            _in_po = bool(_sides)
            entry["league_name"], entry["league_tier"] = lg["name"], lg["tier"]
            entry["league_rank"], entry["league_teams"] = rank, len(standings)
            entry["league_title"] = rank == 1
            _lname, _cup_tag = lg["name"], ""
            # [2026-12-22 신민용: "7/30이 아니라 15팀 — 메이저 리그 사커 동부 / 서부"] 권역 리그는 권역 순위로.
            # 우승(집계·금색)은 권역 1위가 아니라 MLS컵 우승팀.
            _rp = league_regions.region_place(league_id, team_id, standings, season, conn)
            if _rp:
                _lname = f"{lg['name']} {_rp[0]}"
                entry["league_region"] = _rp[0]
                entry["league_rank"], entry["league_teams"] = _rp[1], _rp[2]
                entry["league_title"] = league_regions.champion_id(league_id, season=season, conn=conn) == team_id
                if entry["league_title"]:
                    _cup_tag = "  " + REGION_TITLE_TAG
            entry["league_pts"] = my_row["pts"] if (my_row and "pts" in my_row.keys()) else None
            entry["league_result"] = None
            # [2026-12-11 신민용 리포트: "수도군단 2008 승강전에서 졌는데 [강등 플레이오프 생존]으로 뜬다 — 군대는
            # 팀이 2부로 가는 게 아니라 선수들만 내려간다"] 군데스리가는 팀이 고정이라 promotion_log가 없어, 승강전에
            # 진 1부 팀도 "PO에 나갔는데 부수 그대로" = 생존으로 잡혔다. 최종 승강전 결과로 선수단 이동을 표시한다.
            _mil_fin = None
            if not move and _in_po:
                try:
                    from military_service import is_military_league, military_po_final
                    if is_military_league(conn, league_id):
                        _mil_fin = military_po_final(conn, year)
                except Exception:
                    _mil_fin = None
            if move:
                kind = "승격" if move["to_tier"] < lg["tier"] else "강등"
                move_txt = f"  [{move['dest_name']}({move['to_tier']}부)로 {kind}]"
                entry["league_result"] = (("po_promo" if _in_po else "promo") if kind == "승격"
                                          else ("po_releg" if _in_po else "releg"))
                entry["league_dest"] = move["dest_name"]
            elif _mil_fin and _mil_fin[2] and int(team_id) in (_mil_fin[0], _mil_fin[1]):
                if int(team_id) == _mil_fin[0]:
                    move_txt = "  " + MIL_RELEG_TAG.format(tier=lg["tier"] + 1)
                    entry["league_result"] = "mil_releg"
                else:
                    move_txt = "  " + MIL_PROMO_TAG.format(tier=max(1, lg["tier"] - 1))
                    entry["league_result"] = "mil_promo"
            else:
                # [2026-10 18번] 승강 PO에 나갔지만 부수가 그대로인 팀 — 아래 리그 쪽(승격 도전)
                # 이면 승격 PO 탈락, 위 리그 쪽(강등 위기)이면 강등 PO 생존.
                if any(lo == league_id for _up, lo in _sides):
                    move_txt = f"  {PO_FAIL_TAG}"
                    entry["league_result"] = "po_fail"
                elif any(up == league_id for up, _lo in _sides):
                    move_txt = f"  {PO_SURVIVE_TAG}"
                    entry["league_result"] = "po_survive"
            entry["league"] = (f"{_lname}({lg['tier']}부) [{entry['league_rank']}등/{entry['league_teams']}팀]"
                               f"{_cup_tag}{move_txt}")
            # [2026-08 신설] 1부 우승만 "리그 우승"으로 친다 — 하위 부수
            # 1등은 보통 승격이라 이미 승격색(파란색)이 우선 표시되고,
            # 신민용 확정: "1부에서 1등만 금색".
            entry["league_champion"] = (lg["tier"] == 1 and entry["league_title"])

        # ── 국내컵 도달 라운드 ─────────────────────────────
        # [2026-08 버그수정, 신민용 리포트: "팀 커리어에 결승 이렇게 뜨는데
        # 이거 결승이 아니라 준우승 이런식으로 자세하게 떠야 한다"] 예전엔
        # 결승에서 졌어도 그냥 라운드 이름("결승")만 그대로 보여줘서 우승과
        # 구분이 안 갔다 — 챔스/클럽월드컵 블록은 이미 진작에 "[준우승]"/
        # "[3위]"/"[4위]"로 승패를 구분해서 보여주고 있었는데 컵대회만
        # 빠져 있었다. 같은 패턴(_cwc_match_winner로 승패 판정)으로 통일한다.
        cup_t = conn.execute(
            """SELECT ct.id, ct.name, ct.winner_team_id
               FROM cup_tournaments ct JOIN cup_entries ce ON ce.tournament_id=ct.id
               WHERE ct.year=? AND ce.team_id=?""", (year, team_id)).fetchone()
        if cup_t:
            cup_matches = conn.execute(
                """SELECT round_name, round_idx, home_team_id, away_team_id,
                          home_score, away_score, pso_winner
                   FROM cup_matches
                   WHERE tournament_id=? AND (home_team_id=? OR away_team_id=?)
                     AND home_score!=-1
                   ORDER BY round_idx DESC""",
                (cup_t["id"], team_id, team_id)).fetchall()
            if cup_matches:
                last_m = cup_matches[0]
                last_round = last_m["round_name"]
                if cup_t["winner_team_id"] == team_id:
                    entry["cup"] = f"{cup_t['name']} [우승]"
                    entry["cup_champion"] = True
                elif last_round == "결승":
                    entry["cup"] = f"{cup_t['name']} [준우승]"
                elif last_round == "3·4위전":
                    won_tp = _cwc_match_winner(dict(last_m)) == team_id
                    entry["cup"] = f"{cup_t['name']} [{'3위' if won_tp else '4위'}]"
                else:
                    entry["cup"] = f"{cup_t['name']} [{last_round} 탈락]"
                entry["cup_record"] = _wdl_record(cup_matches, team_id)

        # ── 카라바오컵(잉글랜드 리그컵) 도달 라운드 ── [2026-12-14 신설, 신민용 확정]
        # 국내컵과 같은 판정(우승 / 결승 = 준우승 / 그 밖 = "[라운드 탈락]") — 모든 라운드 단판(무승부면 승부차기).
        # 화면은 국내컵 칸에 FA컵 다음 줄로 쌓는다(감독 표시의 클럽 대항전 + 클럽 월드컵처럼).
        try:
            kb_t = conn.execute(
                """SELECT kt.id, kt.name, kt.winner_team_id
                   FROM carabao_tournaments kt JOIN carabao_entries ke ON ke.tournament_id=kt.id
                   WHERE kt.year=? AND ke.team_id=?""", (year, team_id)).fetchone()
        except Exception:
            kb_t = None     # 옛 세이브에 표가 없으면 건너뜀
        if kb_t:
            kb_matches = conn.execute(
                """SELECT round_name, round_idx, home_team_id, away_team_id,
                          home_score, away_score, pso_winner
                   FROM carabao_matches
                   WHERE tournament_id=? AND (home_team_id=? OR away_team_id=?)
                     AND home_score!=-1
                   ORDER BY round_idx DESC""",
                (kb_t["id"], team_id, team_id)).fetchall()
            if kb_matches:
                _kb_last = kb_matches[0]["round_name"]
                if kb_t["winner_team_id"] == team_id:
                    entry["carabao"] = f"{kb_t['name']} [우승]"
                    entry["carabao_champion"] = True
                elif _kb_last == "결승":
                    entry["carabao"] = f"{kb_t['name']} [준우승]"
                else:
                    entry["carabao"] = f"{kb_t['name']} [{_kb_last} 탈락]"
                entry["carabao_record"] = _wdl_record(kb_matches, team_id)

        # ── 클럽 대항전(챔스/유로파/컨퍼런스) 도달 스테이지 ────────
        # [2026-08 신설, 신민용 확정: "챔피언스리그 칸을 '클럽 대항전'으로
        # 통합하고, 그 해 참가한 대회가 챔스면 파랑/유로파면 주황/컨퍼런스면
        # 초록으로 표시"] 워터폴 구조상 한 해에 한 팀은 셋 중 최대 하나에만
        # 속하므로(같은 나라 리그 순위표에서 챔스/유로파/컨퍼런스 슬롯이
        # 겹치지 않게 위에서부터 떼어감), 세 테이블을 순서대로 확인해
        # 실제로 걸린 것 하나만 채운다.
        for _kind, _tt, _et, _mt in (
                ("champions", "cl_tournaments", "cl_entries", "cl_matches"),
                ("europa", "el_tournaments", "el_entries", "el_matches"),
                ("conference", "ecl_tournaments", "ecl_entries", "ecl_matches")):
            cl_t = conn.execute(
                f"""SELECT clt.id, clt.name, clt.winner_team_id
                   FROM {_tt} clt JOIN {_et} cle ON cle.tournament_id=clt.id
                   WHERE clt.year=? AND cle.team_id=?""", (year, team_id)).fetchone()
            if not cl_t:
                continue
            cl_matches = conn.execute(
                f"""SELECT stage, home_team_id, away_team_id, home_score, away_score, pso_winner
                   FROM {_mt}
                   WHERE tournament_id=? AND (home_team_id=? OR away_team_id=?)
                     AND home_score!=-1""",
                (cl_t["id"], team_id, team_id)).fetchall()
            if not cl_matches:
                continue
            reached = max((m["stage"] for m in cl_matches),
                          key=lambda s: _CL_STAGE_ORDER.index(s) if s in _CL_STAGE_ORDER else -1)
            stage_ko = _CL_STAGE_KO.get(reached, reached)
            if cl_t["winner_team_id"] == team_id:
                entry["cl"] = f"{cl_t['name']} [우승]"
                entry["cl_champion"] = True
            elif reached == "F":
                entry["cl"] = f"{cl_t['name']} [준우승]"
            else:
                entry["cl"] = f"{cl_t['name']} [{stage_ko} 탈락]"
            entry["cl_record"] = _wdl_record(cl_matches, team_id)
            entry["cl_kind"] = _kind   # "champions"/"europa"/"conference" — UI가 색 정할 때 씀
            break

        # ── 3부/4부 국내컵 도달 라운드 ("클럽 대항전" 칸에 편입) ────
        # [2026-09 신설, 신민용 확정: "3부/4부 팀은 어차피 클럽 대항전에
        # 표시가 안되잖아? 자리가 없으니 클럽 대항전에 표시하되, 복사할
        # 때만 텍스트가 '3부/4부 국내컵'이라고 나오게 해야 한다"] 위
        # 챔스/유로파/컨퍼런스 블록과 티어상 절대 겹칠 일이 없으므로
        # (3/4부 팀은 애초에 CL/EL/ECL 진출 자격이 없음) entry["cl"]이
        # 비어있을 때만 채운다 — cup_matches 블록과 완전히 같은 패턴
        # (round_name 컬럼 기준, "결승"/"3·4위전" 특수 판정)이지만 대상
        # 테이블만 lower_cup_*로 바꿨다. cl_kind="lower_cup"으로 표시해
        # UI(world_browser_window.py)가 색(#00A6A6, 청록)과 복사 라벨
        # ("3부/4부 국내컵")을 이 값 하나로 분기한다.
        # [알려진 공백] lower_cup_engine이 아직 3·4위전을 만들지 않아
        # "3·4위전" 케이스는 실질적으로 발생하지 않는다(코드는 방어적으로
        # 남겨둠 — 나중에 3·4위전이 추가되면 자동으로 맞물린다).
        if not entry["cl"]:
            lct = conn.execute(
                """SELECT lct.id, lct.name, lct.winner_team_id
                   FROM lower_cup_tournaments lct JOIN lower_cup_entries lce
                     ON lce.tournament_id=lct.id
                   WHERE lct.year=? AND lce.team_id=?""", (year, team_id)).fetchone()
            if lct:
                lc_matches = conn.execute(
                    """SELECT round_name, round_idx, home_team_id, away_team_id,
                              home_score, away_score, pso_winner
                       FROM lower_cup_matches
                       WHERE tournament_id=? AND (home_team_id=? OR away_team_id=?)
                         AND home_score>=0
                       ORDER BY round_idx DESC""",
                    (lct["id"], team_id, team_id)).fetchall()
                if lc_matches:
                    last_m = lc_matches[0]
                    last_round = last_m["round_name"]
                    if lct["winner_team_id"] == team_id:
                        entry["cl"] = f"{lct['name']} [우승]"
                        entry["cl_champion"] = True
                    elif last_round == "결승":
                        entry["cl"] = f"{lct['name']} [준우승]"
                    elif last_round == "3·4위전":
                        won_tp = _cwc_match_winner(dict(last_m)) == team_id
                        entry["cl"] = f"{lct['name']} [{'3위' if won_tp else '4위'}]"
                    else:
                        entry["cl"] = f"{lct['name']} [{last_round} 탈락]"
                    entry["cl_record"] = _wdl_record(lc_matches, team_id)
                    entry["cl_kind"] = "lower_cup"

        # ── 슈퍼컵 도달 스테이지 (2026-08 신설, 13순위) ──────────
        # [신민용 요청: "팀 검색에 리그/국내컵/클럽대항전/슈퍼컵/클럽월드컵
        # 순서로 슈퍼컵 컬럼을 추가해달라"] CL/EL/ECL 블록과 별개(entry["cl"]
        # 슬롯을 공유하지 않는다 — 같은 해에 챔스 준우승 + 슈퍼컵 참가가
        # 동시에 있을 수 있어서 한 칸에 몰아넣으면 하나가 사라진다).
        # 3/4위전이 있는 대회라 클럽월드컵 블록과 완전히 같은 패턴(TP는
        # 승패로 3위/4위를 직접 가른다).
        sc_t = conn.execute(
            """SELECT sct.id, sct.name, sct.winner_team_id
               FROM sc_tournaments sct JOIN sc_entries sce ON sce.tournament_id=sct.id
               WHERE sct.year=? AND sce.team_id=?""", (year, team_id)).fetchone()
        if sc_t:
            sc_matches = conn.execute(
                """SELECT stage, home_team_id, away_team_id, home_score, away_score, pso_winner
                   FROM sc_matches
                   WHERE tournament_id=? AND (home_team_id=? OR away_team_id=?)
                     AND home_score!=-1""",
                (sc_t["id"], team_id, team_id)).fetchall()
            if sc_matches:
                _SC_STAGE_ORDER = ["SF", "TP", "F"]
                reached = max((m["stage"] for m in sc_matches),
                              key=lambda s: _SC_STAGE_ORDER.index(s) if s in _SC_STAGE_ORDER else -1)
                if sc_t["winner_team_id"] == team_id:
                    entry["sc"] = f"{sc_t['name']} [우승]"
                    entry["sc_champion"] = True
                elif reached == "F":
                    entry["sc"] = f"{sc_t['name']} [준우승]"
                elif reached == "TP":
                    tp = next(m for m in sc_matches if m["stage"] == "TP")
                    won_tp = _cwc_match_winner(tp) == team_id
                    entry["sc"] = f"{sc_t['name']} [{'3위' if won_tp else '4위'}]"
                else:
                    entry["sc"] = f"{sc_t['name']} [4강 탈락]"
                entry["sc_record"] = _wdl_record(sc_matches, team_id)

        # ── 국내 슈퍼컵 (2026-09 신설) ────────────────────────
        # 단판(3/4위전 없음)이라 위 슈퍼컵/클럽월드컵 블록보다 훨씬 단순 —
        # 그 해 그 팀이 참가팀(home/away)이었는지만 확인하면 된다.
        dsc_t = conn.execute(
            """SELECT id, name, home_team_id, away_team_id, winner_team_id
               FROM domestic_sc_tournaments
               WHERE year=? AND (home_team_id=? OR away_team_id=?)""",
            (year, team_id, team_id)).fetchone()
        if dsc_t:
            dsc_m = conn.execute(
                """SELECT home_team_id, away_team_id, home_score, away_score, pso_winner, pso_score
                   FROM domestic_sc_matches WHERE tournament_id=? AND home_score!=-1""",
                (dsc_t["id"],)).fetchone()
            if dsc_m:
                if dsc_t["winner_team_id"] == team_id:
                    entry["dsc"] = f"{dsc_t['name']} [우승]"
                    entry["dsc_champion"] = True
                else:
                    entry["dsc"] = f"{dsc_t['name']} [준우승]"
                # [2026-10 버그수정, 신민용 리포트: "국내 슈퍼컵 승부차기가 몇 대 몇인지 안 뜬다"] 단판이라
                # "0승1무0패" 같은 승무패 대신 그 한 경기 스코어를 이 팀 기준으로 보여준다 — 승부차기면
                # "1:1 · 승부차기 5:3"(이 팀 골 먼저, pso_score는 승자 먼저로 저장돼 있다).
                _mine_h = dsc_m["home_team_id"] == team_id
                _gf = dsc_m["home_score"] if _mine_h else dsc_m["away_score"]
                _ga = dsc_m["away_score"] if _mine_h else dsc_m["home_score"]
                _rec = f"{_gf}:{_ga}"
                if dsc_m["pso_winner"]:
                    _ps = (dsc_m["pso_score"] or "").replace(":", "-").split("-")
                    if len(_ps) == 2 and all(x.strip().isdigit() for x in _ps):
                        _a, _b = int(_ps[0]), int(_ps[1])
                        _hi, _lo = max(_a, _b), min(_a, _b)
                        _won = dsc_m["pso_winner"] == team_id
                        _rec += f" · 승부차기 {_hi}:{_lo}" if _won else f" · 승부차기 {_lo}:{_hi}"
                    else:
                        _rec += " · 승부차기"
                entry["dsc_record"] = _rec

        # ── 클럽 월드컵 도달 스테이지 ─────────────────────────
        # [2026-08 신설, 신민용 리포트: "팀 검색 이후 기록에 클럽 월드컵
        # 기록이 없다"] 챔피언스리그 블록과 완전히 같은 패턴(entries로
        # 그해 출전 여부 확인 → matches로 도달한 가장 깊은 스테이지 역산).
        # 4년 주기 대회라 대부분의 연도엔 cwc_t 자체가 없어서 entry["cwc"]가
        # None으로 남는 게 정상 — UI(world_browser_window.py)도 None이면
        # 그 줄 자체를 안 그린다.
        cwc_t = conn.execute(
            """SELECT cwt.id, cwt.name, cwt.winner_team_id
               FROM cwc_tournaments cwt JOIN cwc_entries cwe ON cwe.tournament_id=cwt.id
               WHERE cwt.year=? AND cwe.team_id=?""", (year, team_id)).fetchone()
        if cwc_t:
            cwc_matches = conn.execute(
                """SELECT stage, home_team_id, away_team_id, home_score, away_score, pso_winner
                   FROM cwc_matches
                   WHERE tournament_id=? AND (home_team_id=? OR away_team_id=?)
                     AND home_score!=-1""",
                (cwc_t["id"], team_id, team_id)).fetchall()
            if cwc_matches:
                reached = max((m["stage"] for m in cwc_matches),
                              key=lambda s: _CWC_STAGE_ORDER.index(s) if s in _CWC_STAGE_ORDER else -1)
                if cwc_t["winner_team_id"] == team_id:
                    entry["cwc"] = f"{cwc_t['name']} [우승]"
                    entry["cwc_champion"] = True
                elif reached == "F":
                    entry["cwc"] = f"{cwc_t['name']} [준우승]"
                elif reached == "TP":
                    # 3/4위전은 다음 스테이지가 없어서(챔스의 'F'처럼) 승패로
                    # 3위/4위를 직접 갈라줘야 의미가 있다.
                    tp = next(m for m in cwc_matches if m["stage"] == "TP")
                    won_tp = _cwc_match_winner(tp) == team_id
                    entry["cwc"] = f"{cwc_t['name']} [{'3위' if won_tp else '4위'}]"
                else:
                    stage_ko = _CWC_STAGE_KO.get(reached, reached)
                    entry["cwc"] = f"{cwc_t['name']} [{stage_ko} 탈락]"
                entry["cwc_record"] = _wdl_record(cwc_matches, team_id)

        if (entry["league"] or entry["cup"] or entry["cl"] or entry["cwc"] or entry["sc"] or entry["dsc"]
                or entry["carabao"]):
            out.append(entry)
        if _cacheable:
            if len(_TEAM_YEAR_ENTRY_CACHE) >= _TEAM_YEAR_ENTRY_CACHE_MAX:
                _TEAM_YEAR_ENTRY_CACHE.clear()
            _TEAM_YEAR_ENTRY_CACHE[_ck] = (
                dict(entry) if (entry["league"] or entry["cup"] or entry["cl"]
                                or entry["cwc"] or entry["sc"] or entry["dsc"] or entry["carabao"]) else None)

    # [2026-09 신설, 신민용 리포트: "시즌 막 시작했을 때 팀 검색 들어가면
    # 리그/승강 정보가 바로 떠야 하는데 그 해 행 자체가 없다"] 위 루프는
    # 실제 경기 기록(또는 완비된 스냅샷)이 있는 연도만 담으므로, 방금
    # 시즌이 시작돼 아직 첫 경기(리그 개막전·국내 슈퍼컵 등)조차 안 열린
    # "진행 중인 올해"는 연도 목록에 아예 안 잡혔다 — 그 결과
    # world_browser_window._show_team_detail이 이 해를 클릭할 방법이 없어서,
    # get_team_season_lineup에 새로 넣은 라이브 로스터 폴백도 실제 화면에선
    # 닿을 길이 없었다. year_range 없이(=팀 검색 화면의 기본 호출) 부를
    # 때만, 진행 중인 올해가 아직 목록에 없으면 리그 이름 + (있다면) 승격/
    # 강등 배지만 담은 "미리보기" 행을 맨 앞에 추가한다 — 순위·전적·컵 등
    # 나머지는 실제로 아무것도 열리지 않았으므로 전부 비워둔다(작년 최종
    # 성적은 이미 그 해 자체 행에 붙어 있으므로 여기서 또 보여줄 필요
    # 없음). year_range가 있는 호출(특정 선수가 실제로 몸담았던 연도만
    # 걸러 쓰는 용도)에는 끼워 넣지 않는다 — 그 용도와 무관한 가짜 연도를
    # 섞으면 안 되므로. 이 행은 캐시에도 안 넣는다(진행 중인 시즌 정보라
    # 매주 바뀔 수 있음).
    if year_range is None and _cache_before_year is not None and \
            not any(e["year"] == _cache_before_year for e in out):
        _cur_team_row = conn.execute(
            """SELECT l.name as lname, l.tier as tier FROM teams t
               JOIN leagues l ON t.league_id=l.id WHERE t.id=?""", (team_id,)).fetchone()
        if _cur_team_row:
            move_txt = ""
            _mv = conn.execute(
                """SELECT from_tier, to_tier, league_name FROM promotion_log
                   WHERE team_name=? AND year=? ORDER BY id DESC LIMIT 1""",
                (team_name, _cache_before_year - 1)).fetchone()
            if _mv:
                kind = "승격" if _mv["to_tier"] < _mv["from_tier"] else "강등"
                move_txt = f"  [{_mv['league_name']}({_mv['from_tier']}부)에서 {kind}]"
            out.insert(0, {
                "year": _cache_before_year,
                "league": f"{_cur_team_row['lname']}({_cur_team_row['tier']}부){move_txt}",
                "cup": None, "cl": None, "cwc": None, "sc": None, "dsc": None,
                "league_record": None, "cup_record": None, "cl_record": None,
                "cwc_record": None, "sc_record": None, "dsc_record": None,
                "league_champion": False, "cup_champion": False, "cwc_champion": False,
                "cl_champion": False, "cl_kind": None, "sc_champion": False,
                "dsc_champion": False,
                # [2026-09 신설] world_browser_window._show_team_detail이 순위
                # 칸을 그릴 때 이 값을 보고 "발표 연도" 오프셋(+1)을 건너뛴다 —
                # 이 해는 아직 안 끝나 "그 해 성적 발표" 자체가 없고, 대신
                # "이 해로 들어서는 시점(=작년 성적 기준)"의 순위를 그대로
                # 보여줘야 하므로 entry["year"] 그 값 자체로 조회해야 한다.
                "is_preview": True,
            })

    conn.close()

    # [2026-08 신설, 신민용 요청: "팀 검색 우측 기록 맨 위에 '수상' 칸을
    # 만들어서 리그/컵/챔스/클럽WC 우승 횟수를 한눈에 보여달라"] 방금
    # 만든 연도별 entry 리스트를 그대로 훑어서 "[1등]"(리그 우승) /
    # "[우승]"(컵·챔스·클럽WC 전부 이 표기 통일) 개수만 세면 된다 —
    # 새 쿼리 없이 문자열만 확인하는 거라 비용이 사실상 0에 가깝다.
    # [2026-08 확장, 신민용 확정: "수상 합계는 챔스/유로파/컨퍼런스를
    # 하나로 합치지 않고 각자 색으로 따로"] 기존 awards["cl"]은 하나로
    # 뭉뚱그렸는데, 이제 cl_kind로 구분해서 champions/europa/conference
    # 우승 횟수를 따로 센다. 기존 awards["cl"](합계)도 하위 호환을 위해
    # 그대로 계산은 해두되(옛 UI가 참조할 수 있으므로), UI는 새 필드
    # (cl_champions/el_champions/ecl_champions)를 우선 쓴다.
    awards = {"league": 0, "cup": 0, "cl": 0, "cwc": 0,
              "cl_champions": 0, "el_champions": 0, "ecl_champions": 0, "sc_champions": 0,
              "dsc_champions": 0, "lower_cup_champions": 0, "carabao_champions": 0}
    # [2026-12-14] 카라바오컵 우승 — 국내컵 상자에 국내컵(보라)·3·4부컵(청록) 옆 #008F5E 숫자로.
    for e in out:
        if e.get("carabao_champion"):
            awards["carabao_champions"] += 1
    # [2026-08 신설, 신민용 요청: "[1등] 뒤에 팀 수도 붙게 해달라"] 위에서
    # entry["league"]가 "[1등]" → "[1등/N팀]"으로 바뀌면서, 고정 문자열
    # 매칭으로는 더 이상 못 찾는다 — 정규식으로 "[1등"으로 시작하는 걸
    # 잡는다(팀 수 붙어있든 없든 상관없이 매칭). league_champion 필드는
    # "1부 우승"만(신민용 확정) 별도로 좁혀놓은 값이라 이 집계(모든 부수의
    # 1등 횟수)와는 의미가 달라 그대로 못 쓴다.
    for e in out:
        if is_league_title_text(e["league"]):
            awards["league"] += 1
        if e["cup"] and "[우승]" in e["cup"]:
            awards["cup"] += 1
        # [2026-09 수정, 신민용 요청: "3부/4부 우승하면 국내컵 상자 위에
        # 청록색으로 1이 추가로 올라가야 한다 — 챔스/유로파/컨퍼런스가
        # 한 상자에 각자 색으로 같이 뜨는 거랑 똑같이"] cl_kind==
        # "lower_cup"(3부/4부 국내컵이 "클럽 대항전" 칸을 빌려쓴 경우)는
        # 실제 CL/EL/ECL이 아니므로 awards["cl"]/cl_champions 등(클럽
        # 대항전 상자가 읽는 값)에는 여전히 안 섞는다 — 대신 전용 카운터
        # (lower_cup_champions)로 빼서, UI가 "국내컵" 상자 쪽에 cup과
        # 나란히 청록색(#00A6A6)으로 얹을 수 있게 한다. [예전엔 이 조건이
        # 그냥 통째로 무시(elif 없이 스킵)라 3/4부 우승이 어느 카운터에도
        # 안 잡혔다.]
        if e["cl"] and "[우승]" in e["cl"]:
            if e.get("cl_kind") == "lower_cup":
                awards["lower_cup_champions"] += 1
            else:
                awards["cl"] += 1
                if e.get("cl_kind") == "champions":
                    awards["cl_champions"] += 1
                elif e.get("cl_kind") == "europa":
                    awards["el_champions"] += 1
                elif e.get("cl_kind") == "conference":
                    awards["ecl_champions"] += 1
        if e["cwc"] and "[우승]" in e["cwc"]:
            awards["cwc"] += 1
        if e["sc"] and "[우승]" in e["sc"]:
            awards["sc_champions"] += 1
        if e["dsc"] and "[우승]" in e["dsc"]:
            awards["dsc_champions"] += 1
    return {"awards": awards, "years": out}


# ════════════════════════════════════════════════════════════════
# [2026-10 신설 — 감독 표시 ①단계] 감독 조회
#
# 신민용 요청: "팀 검색 → 연도 포메이션에서 주전 위에 감독 칸, 클릭하면
# 간단 변경(이름 | 국적 | 스타일)". 이 단계는 **조회/표시만** 한다 — 감독
# 생성·이동·경기 로직은 하나도 건드리지 않는다.
#
# [연도 → 감독 해석 규칙] team_managers.start_year의 뜻이 두 가지로 섞여 있다:
#   - 세계 최초 생성(database._migrate_managers) : start_year = 그 해를 지휘
#   - 시즌 끝 감독 시장(ai_lifecycle._manager_turnover) : start_year = **끝난**
#     해(그 다음 시즌부터 지휘) — _maybe_change_manager도 이 뜻으로 읽는다
# 그래서 start_year로 단순 조회하면 교체가 있던 해에 두 명이 걸리고 후임이
# 잘못 뜬다. 게임 로직을 바꾸지 않고 읽는 쪽에서 푼다:
#   Y년 감독 = Y년에 재임 중이던 행 중 **Y년에 끝난 행**(그 해를 지휘하고
#             떠남)이 있으면 그 행, 없으면 지금도 이어지는 행.
# 대표팀 이동(moved_to_nation)은 시즌 도중 클럽 자리를 비우는데, 그 해는
# 떠난 감독으로 표시한다(그 해 대부분을 지휘했으므로).
# ════════════════════════════════════════════════════════════════
def _pick_tenure_for_year(rows, year):
    """rows: id/start_year/end_year를 가진 재임 행들. 위 규칙으로 Y년 재임 1개."""
    y = int(year)
    cands = [r for r in rows
             if (r["start_year"] or 0) <= y and (r["end_year"] is None or r["end_year"] >= y)]
    if not cands:
        return None
    ended = [r for r in cands if r["end_year"] == y]
    if ended:
        # 같은 해에 끝난 행이 둘이면(시즌 끝에 막 부임했다가 같은 오프시즌에
        # 대표팀으로 떠난 경우 등) 먼저 시작한 쪽이 그 해를 실제로 지휘했다.
        return min(ended, key=lambda r: r["id"])
    return max(cands, key=lambda r: r["id"])


def _manager_years_managed(conn, cur_year):
    """[2026-10 신민용 요청] 감독별 "감독으로 일한 햇수" — {manager_id: 년 수}.

    클럽(team_managers)과 대표팀(national_team_managers)을 **합쳐** 실제로 지휘한
    연도의 합집합 크기다. 예전 "경력" 필터는 managers.seasons_managed(클럽 시장이
    시즌마다 올리는 값)라 대표팀 재임은 하나도 안 셌다.

    연도 판정은 _pick_tenure_for_year와 같은 규칙을 재임 행 단위로 푼 것이다:
    재임 행은 start_year~end_year(재임 중이면 올해)를 지휘하되, 같은 자리(같은 팀 /
    같은 나라 대표팀)의 다른 행이 그 시작 연도에 끝났으면 그 해는 전임자 몫이라
    뺀다(시즌 끝 시장의 start_year는 "끝난 해" — 다음 시즌부터 지휘). 한 해에 클럽과
    대표팀을 같이 걸쳐도(시즌 중 대표팀 이동) 합집합이라 한 번만 센다."""
    return {mid: len(ys) for mid, ys in _manager_year_sets(conn, cur_year).items()}


def _feed_tenure_years(rows, cur_year, years):
    """재임 행 [(id, 자리 키, 감독 id, start_year, end_year)] → years{감독 id: 지휘 연도 set}에
    더한다(_manager_years_managed docstring의 규칙). 자리 키: 클럽 = team_id, 대표팀 = −country_id."""
    ended = {}                                   # (자리, 끝난 해) -> 그 행들의 id
    for r in rows:
        if r[4] is not None:
            ended.setdefault((r[1], int(r[4])), []).append(int(r[0]))
    for rid, slot, mid, sy, ey in rows:
        if sy is None or mid is None:
            continue
        sy = int(sy)
        last = int(ey) if ey is not None else cur_year
        first = sy
        # 같은 자리의 다른 행이 시작 연도에 끝났으면 그 해는 그쪽(먼저 시작한 쪽).
        if any(o != rid and o < rid for o in ended.get((slot, sy), ())):
            first = sy + 1
        if first <= last:
            years.setdefault(int(mid), set()).update(range(first, last + 1))


def _manager_year_sets(conn, cur_year, manager_id=None):
    """{감독 id: 실제로 지휘한 연도 set}(클럽+대표팀 합집합). manager_id를 주면 그 감독이
    맡았던 자리의 재임 행만 읽는다(한 명 조회용 — 결과는 전체 조회와 같다)."""
    cur_year = int(cur_year)
    years = {}
    if manager_id is None:
        _club_sql = "SELECT id, team_id, manager_id, start_year, end_year FROM team_managers"
        _nat_sql = ("SELECT id, -country_id, manager_id, start_year, end_year "
                    "FROM national_team_managers")      # 음수 = 팀 id와 안 겹치는 자리 키
        _args = ()
    else:
        _club_sql = ("SELECT id, team_id, manager_id, start_year, end_year FROM team_managers "
                     "WHERE team_id IN (SELECT team_id FROM team_managers WHERE manager_id=?)")
        _nat_sql = ("SELECT id, -country_id, manager_id, start_year, end_year "
                    "FROM national_team_managers WHERE country_id IN "
                    "(SELECT country_id FROM national_team_managers WHERE manager_id=?)")
        _args = (int(manager_id),)
    for _sql in (_club_sql, _nat_sql):
        try:
            _feed_tenure_years([tuple(r) for r in conn.execute(_sql, _args)], cur_year, years)
        except Exception:
            pass
    if manager_id is not None:
        return {int(manager_id): years.get(int(manager_id), set())}
    return years


def manager_career_span_text(years):
    """[2026-10 1번, 신민용 요청 — 2차: "감독 기간: …은 잘리니 깔끔하게 13년 (2000~2012)"]
    은퇴 감독 소속 칸 — "13년 (2000~2012)". 연수는 은퇴 선수 목록의 "(N년)"과 같은 정의
    (실제로 지휘한 연도 수 — 무직 공백이 있으면 기간보다 짧다). 기록이 없으면 "은퇴"."""
    ys = sorted(years or ())
    if not ys:
        return "은퇴"
    span = f"{ys[0]}~{ys[-1]}" if ys[0] != ys[-1] else f"{ys[0]}"
    return f"{len(ys)}년 ({span})"


def get_team_countries(team_ids=(), team_names=()):
    """[2026-11-03 신설, 신민용 요청: "선수 연도별 기록 소속팀 칸도 감독처럼 아래에 그 팀 국가"] 팀 id → 국가명,
    팀 이름 → 국가명(같은 이름 팀이 여러 나라에 있으면 빠진다 — 호출부는 id를 먼저 쓴다)을 한 번에 돌려준다.
    반환: (by_id, by_name)."""
    by_id, by_name = {}, {}
    ids = sorted({int(i) for i in team_ids if i is not None and int(i) > 0})
    names = sorted({n for n in team_names if n})
    if not ids and not names:
        return by_id, by_name
    conn = get_conn()
    try:
        for k in range(0, len(ids), 500):
            part = ids[k:k + 500]
            for r in conn.execute(
                    f"""SELECT t.id, cn.name FROM teams t JOIN leagues l ON l.id = t.league_id
                        JOIN countries cn ON cn.id = l.country_id
                        WHERE t.id IN ({','.join('?' * len(part))})""", part):
                by_id[r[0]] = r[1]
        _seen = {}
        for k in range(0, len(names), 500):
            part = names[k:k + 500]
            for r in conn.execute(
                    f"""SELECT t.name, cn.name FROM teams t JOIN leagues l ON l.id = t.league_id
                        JOIN countries cn ON cn.id = l.country_id
                        WHERE t.name IN ({','.join('?' * len(part))})""", part):
                _seen.setdefault(r[0], set()).add(r[1])
        by_name = {n: next(iter(cs)) for n, cs in _seen.items() if len(cs) == 1}
        # [2026-11-26] 가상 유스(U-21) 팀은 리그가 없어 위 조회에 안 잡힌다 — 팀의 나라로 채운다.
        _miss = [i for i in ids if i not in by_id]
        if _miss:
            for _yt, (_yn, _yc) in _youth_team_labels(conn, _miss).items():
                if _yc:
                    by_id[_yt] = _yc
    finally:
        conn.close()
    return by_id, by_name


def get_club_comp_continents(keys):
    """[2026-11-23 신설, 신민용 요청: 선수 "기록 복사" 맨 위 우승 기록을 대회 이름별로 — "콩카카프 그랜드 슈퍼컵 (북미)"]
    keys = [(kind, 대회 이름, 연도)] — kind 'champions'/'europa'/'conference'(클럽 대항전) 또는 'sc'(대륙 슈퍼컵).
    반환 {key: 대륙} — 그 해 그 이름 대회 표의 대륙 칸(같은 해 같은 이름이 둘 이상이면 넣지 않는다). 읽기 전용, 몇 줄."""
    tbl = {"champions": "cl_tournaments", "europa": "el_tournaments", "conference": "ecl_tournaments",
           "sc": "sc_tournaments"}
    out = {}
    keys = {k for k in keys if k and k[0] in tbl and k[1]}
    if not keys:
        return out
    conn = get_conn()
    try:
        for kind, t in tbl.items():
            want = sorted({(n, y) for kk, n, y in keys if kk == kind})
            for i in range(0, len(want), 400):
                part = want[i:i + 400]
                found = {}
                try:
                    for n, y, cont in conn.execute(
                            f"SELECT name, year, continent FROM {t} WHERE " +
                            " OR ".join("(name=? AND year=?)" for _ in part),
                            [v for nm_y in part for v in nm_y]).fetchall():
                        found.setdefault((n, y), set()).add(cont)
                except Exception:
                    continue
                for (n, y), conts in found.items():
                    if len(conts) == 1:
                        out[(kind, n, y)] = next(iter(conts))
    finally:
        conn.close()
    return out


def _team_country_name(conn, team_id):
    row = conn.execute(
        """SELECT cn.name FROM teams t JOIN leagues l ON l.id = t.league_id
           JOIN countries cn ON cn.id = l.country_id WHERE t.id = ?""",
        (team_id,)).fetchone()
    return row[0] if row else ""


def _manager_age(birth_year, retired, retired_year, year):
    """[2026-10 신설, 신민용 요청: "은퇴한 감독은 나이 동결"] 감독 나이 = 그 해 − 출생연도,
    단 은퇴 감독은 은퇴한 해(managers.retired_year)에서 멈춘다. 출생연도가 없으면 None."""
    if not birth_year:
        return None
    y = int(year)
    if retired and retired_year:
        y = min(y, int(retired_year))
    return y - int(birth_year)


def get_manager_brief(manager_id, ctx_country=None, year=None, conn=None):
    """감독 한 명의 표시용 요약. 없으면 None.

    display_name : 지정 이름(manager_custom_names) 또는 MG 코드
    style_line   : "공격적 · 점유 · 전방압박 · 성과주의" (공격성향 · 빌드업 ·
                   수비라인 · 관리성향 — 좁은 칸용 축약 표기)
    age          : year(없으면 현재 연도) − 출생연도
    is_foreign   : ctx_country(맡은 팀/대표팀의 나라)가 있으면, 그 나라
                   기준 외국인 감독인가. 저장하지 않고 매번 계산한다(신민용
                   확정: "조회 시 계산"). 군팀은 나라명이 '군대' 계열이라
                   military_service.manager_nationality_for로 대한민국 기준으로
                   바꿔서 비교한다(군팀 감독 생성 규칙과 같은 함수).
    is_national_now : 현직 대표팀 감독인가 — 국적 변경 잠금에 쓴다."""
    from constants import (TACTIC_TENDENCY_KO, MANAGER_BUILDUP_KO, MANAGER_PRESS_KO,
                           MANAGER_BUILDUP_SHORT_KO, MANAGER_PRESS_SHORT_KO,
                           ai_manager_code)
    from database import (get_manager_name_info, is_current_national_manager,
                          get_ai_player_intl_caps)
    if not manager_id:
        return None
    _own = conn is None
    conn = conn or get_conn()
    try:
        row = conn.execute(
            """SELECT id, name, nationality, birth_year, retired, status,
                      style_attack, style_buildup, style_press, manager_type,
                      COALESCE(manager_ability, 0) AS ability,
                      COALESCE(manager_potential, 0) AS potential,
                      retired_year
               FROM managers WHERE id = ?""", (manager_id,)).fetchone()
        if not row:
            return None
        mid = row["id"]
        code = row["name"] or ai_manager_code(mid)
        # [2026-10 선출 감독] 이름은 database.get_manager_name_info 한 곳에서 —
        # 선수 출신이면 선수 이름(지은 이름 또는 AI 코드)이 원본이다.
        _ni = get_manager_name_info([mid], conn).get(mid) or {}
        custom = _ni.get("custom") or ""
        name_fallback = _ni.get("fallback") or code
        from_pid = _ni.get("player_id")
        y = int(year) if year else get_current_game_year()
        by = row["birth_year"] or 0
        nat = row["nationality"] or ""
        is_foreign = False
        if ctx_country:
            try:
                from military_service import manager_nationality_for
                home = manager_nationality_for(ctx_country)
            except Exception:
                home = ctx_country
            is_foreign = bool(nat) and nat != home
        att, bld, prs, mtype = (row["style_attack"] or "", row["style_buildup"] or "",
                                row["style_press"] or "", row["manager_type"] or "")
        parts = [TACTIC_TENDENCY_KO.get(att, ""), MANAGER_BUILDUP_SHORT_KO.get(bld, ""),
                 MANAGER_PRESS_SHORT_KO.get(prs, ""), mtype]
        from constants import manager_type_label
        mtype_nt = manager_type_label(mtype, national=True)
        _is_nat_now = is_current_national_manager(mid, conn)
        # 선수 출신은 국대 출전 기록이 있으면 국적 변경 불가(선수 규칙, 신민용 확정).
        _caps = bool(from_pid) and bool(get_ai_player_intl_caps(from_pid, conn))
        return {
            "id": mid,
            "code": code,
            "display_name": custom or name_fallback,
            "custom_name": custom or "",
            # [2026-10 선출 감독] 지은 이름이 없을 때 보이는 코드(선출이면 AI…,
            # 아니면 MG…) · 선수 id · 국적 잠금 사유("" / "national_now" / "intl_caps")
            "name_fallback": name_fallback,
            "from_player_id": from_pid,
            "nat_lock_reason": ("national_now" if _is_nat_now else
                                "intl_caps" if _caps else ""),
            "nationality": nat,
            "birth_year": by,
            # [2026-10] 은퇴 감독은 은퇴한 해 나이에서 멈춘다(_manager_age)
            "age": _manager_age(by, row["retired"], row["retired_year"], y),
            "retired_year": row["retired_year"],
            "status": row["status"] or "",
            "retired": bool(row["retired"]),
            "style_attack": att, "style_buildup": bld, "style_press": prs,
            "manager_type": mtype,
            "style_attack_ko": TACTIC_TENDENCY_KO.get(att, att),
            "style_buildup_ko": MANAGER_BUILDUP_KO.get(bld, bld),
            "style_press_ko": MANAGER_PRESS_KO.get(prs, prs),
            "style_line": " · ".join(p for p in parts if p),
            # [2026-10] 대표팀 직책일 때의 관리 성향 표시명(데이터는 같은 manager_type)
            "manager_type_nt": mtype_nt,
            "style_line_nt": " · ".join(p for p in (parts[:3] + [mtype_nt]) if p),
            "ctx_country": ctx_country or "",
            "ctx_year": y,
            "is_foreign": is_foreign,
            "is_national_now": _is_nat_now,
            # [2026-10 6번 1단계] 감독 능력치(팀 OVR 눈금) · 숨은 상한(화면엔 안 보임)
            "ability": int(row["ability"] or 0),
            "potential": int(row["potential"] or 0),
        }
    finally:
        if _own:
            conn.close()


def get_team_manager_for_year(team_id, year, conn=None):
    """그 팀의 Y년 감독 요약(get_manager_brief + 재임 정보) 또는 None
    (감독 표가 없는 구세이브, 공석 등). 연도 해석은 위 블록 주석 참고.
    추가 키: tenure_start / tenure_end / end_reason / job_kind='club'."""
    _own = conn is None
    conn = conn or get_conn()
    try:
        try:
            rows = conn.execute(
                """SELECT id, manager_id, start_year, end_year, end_reason
                   FROM team_managers WHERE team_id = ? AND start_year <= ?""",
                (team_id, int(year))).fetchall()
        except Exception:          # 감독 표가 없는 구세이브
            return None
        pick = _pick_tenure_for_year(rows, year)
        if not pick:
            return None
        brief = get_manager_brief(pick["manager_id"], _team_country_name(conn, team_id),
                                  year, conn)
        if brief:
            brief.update(tenure_start=pick["start_year"], tenure_end=pick["end_year"],
                         end_reason=pick["end_reason"] or "", job_kind="club")
        return brief
    finally:
        if _own:
            conn.close()


# ── [2026-12 신설 — 수석코치 3단계 UI] 수석코치 표시용 요약 ─────────────────────────────
# 수석은 managers 표의 사람이라 get_manager_brief를 그대로 쓰고, 표시만 바꾼다:
#   role='assistant' · ability = 코치 능력(assistant_ability — 감독 능력은 감독이 되기 전까지 숨김)
#   · is_explayer(선수 출신 여부). 연도 해석은 감독과 같은 _pick_tenure_for_year 규칙.
def _assistant_brief(conn, manager_id, ctx_country, year, tenure, kind):
    brief = get_manager_brief(manager_id, ctx_country, year, conn)
    if not brief:
        return None
    try:
        r = conn.execute("SELECT COALESCE(assistant_ability, 0) FROM managers WHERE id=?",
                         (manager_id,)).fetchone()
        aab = int(r[0] or 0) if r else 0
    except Exception:
        aab = 0
    brief.pop("potential", None)
    brief.update(role="assistant", ability=aab, is_explayer=bool(brief.get("from_player_id")),
                 tenure_start=tenure["start_year"] if tenure else None,
                 tenure_end=tenure["end_year"] if tenure else None,
                 end_reason=(tenure["end_reason"] or "") if tenure else "",
                 job_kind=kind)
    return brief


def get_assistant_brief(manager_id, ctx_country=None, year=None, kind="club", conn=None):
    """[2026-12-14 신설, 신민용 요청: "수석코치도 클릭하면 감독처럼 세부정보·이름 변경"] 수석코치 한 명의 지금
    표시용 요약(_assistant_brief와 같은 모양 — role='assistant', ability = 코치 능력). 재임 정보는 없다(호출부가
    카드에 있던 값을 얹는다). 없으면 None."""
    if not manager_id:
        return None
    _own = conn is None
    conn = conn or get_conn()
    try:
        return _assistant_brief(conn, manager_id, ctx_country, year, None, kind)
    finally:
        if _own:
            conn.close()


def _assistant_tooltip_line(brief):
    """명단 수석 줄 툴팁 — "수석코치 · 선수 출신 · 코치 능력 71"."""
    b = brief or {}
    return " · ".join(p for p in ("수석코치", "선수 출신" if b.get("is_explayer") else "비선출") if p)


def get_team_assistant_for_year(team_id, year, conn=None):
    """그 팀의 Y년 수석코치 요약 또는 None(수석 표가 없는 세이브·공석)."""
    _own = conn is None
    conn = conn or get_conn()
    try:
        try:
            rows = conn.execute(
                """SELECT id, manager_id, start_year, end_year, end_reason FROM team_assistants
                   WHERE job_kind='club' AND team_id = ? AND start_year <= ?""",
                (team_id, int(year))).fetchall()
        except Exception:
            return None
        pick = _pick_tenure_for_year(rows, year)
        if not pick:
            return None
        return _assistant_brief(conn, pick["manager_id"], _team_country_name(conn, team_id),
                                year, pick, "club")
    finally:
        if _own:
            conn.close()


def get_national_assistant_for_year(country_name, year, kind="nation", conn=None):
    """그 나라 성인 대표팀(kind='nation') / U-23(kind='u23')의 Y년 수석코치 요약 또는 None.
    대표팀 수석은 연도 전환 때 정리·충원되므로(assistant_coach 머리 주석) 연도 규칙으로 찾는다."""
    _own = conn is None
    conn = conn or get_conn()
    try:
        try:
            crow = conn.execute("SELECT id FROM countries WHERE name = ?", (country_name,)).fetchone()
            if not crow:
                return None
            rows = conn.execute(
                """SELECT id, manager_id, start_year, end_year, end_reason FROM team_assistants
                   WHERE job_kind = ? AND country_id = ? AND start_year <= ?""",
                (kind, crow[0], int(year))).fetchall()
        except Exception:
            return None
        pick = _pick_tenure_for_year(rows, year)
        if not pick:
            return None
        return _assistant_brief(conn, pick["manager_id"], country_name, year, pick, kind)
    finally:
        if _own:
            conn.close()


def get_national_assistant_for_tournament(tournament_id, country_name, conn=None):
    """국제대회 한 대회에서 그 나라 대표팀(올림픽이면 U-23)의 수석코치 요약 또는 None — 대회 연도 기준."""
    _own = conn is None
    conn = conn or get_conn()
    try:
        try:
            t = conn.execute("SELECT year, kind FROM intl_tournaments WHERE id = ?",
                             (tournament_id,)).fetchone()
        except Exception:
            return None
        if not t:
            return None
        kind = "u23" if t["kind"] in ("oly_qual", "olympic") else "nation"
        return get_national_assistant_for_year(country_name, int(t["year"]), kind, conn)
    finally:
        if _own:
            conn.close()


def _u23_manager_brief(conn, tournament_id, country_name, year, country_id):
    """[2026-10 U-23 올림픽 2단계] 올림픽 대회에서 그 나라를 맡은 U-23 감독 요약(없으면 None)."""
    try:
        from competition.oly_manager import manager_for_tournament
        mid = manager_for_tournament(tournament_id, country_name, conn)
    except Exception:
        mid = 0
    if not mid:
        return None
    brief = get_manager_brief(mid, country_name, year, conn)
    if brief:
        try:
            ten = conn.execute(
                "SELECT start_year, end_year, end_reason FROM oly_team_managers "
                "WHERE manager_id=? AND country_id=? AND start_year<=? ORDER BY id DESC LIMIT 1",
                (mid, country_id, year)).fetchone()
        except Exception:
            ten = None
        brief.update(tenure_start=ten["start_year"] if ten else None,
                     tenure_end=ten["end_year"] if ten else None,
                     end_reason=(ten["end_reason"] or "") if ten else "",
                     job_kind="u23")
    return brief



def get_national_manager_for_tournament(tournament_id, country_name, conn=None):
    """국제대회 한 대회에서 그 나라 대표팀을 맡은 감독 요약 또는 None.

    대표팀 감독은 **대회가 끝날 때마다** 평가·교체된다(national_manager.
    evaluate_national_tournament) — 같은 해에 대회가 둘이면 연도만으로는 어느
    쪽이 누구였는지 못 가른다. 본선은 대회 시작 때 national_objectives에
    그 시점 감독(manager_id)이 이미 박혀 있으므로 그걸 먼저 쓴다(정확).
    예선 등 그 기록이 없는 대회만 연도 규칙(_pick_tenure_for_year)으로 찾는다."""
    _own = conn is None
    conn = conn or get_conn()
    try:
        try:
            t = conn.execute("SELECT year, kind FROM intl_tournaments WHERE id = ?",
                             (tournament_id,)).fetchone()
            crow = conn.execute("SELECT id FROM countries WHERE name = ?",
                                (country_name,)).fetchone()
        except Exception:
            return None
        if not t or not crow:
            return None
        if t["kind"] in ("oly_qual", "olympic"):
            # [2026-10] U-23 올림픽은 성인 대표팀 감독이 아니라 U-23 감독(competition/oly_manager —
            # 명단을 뽑을 때 intl_formations에 박아 둔 감독, 없으면 그 해 U-23 재임).
            return _u23_manager_brief(conn, tournament_id, country_name, int(t["year"]), crow["id"])
        year, cid = int(t["year"]), crow["id"]
        mid = None
        try:
            r = conn.execute(
                "SELECT manager_id FROM national_objectives "
                "WHERE tournament_id = ? AND country_id = ?", (tournament_id, cid)).fetchone()
            mid = (r[0] if r else 0) or None
        except Exception:
            mid = None
        tenure = None
        try:
            rows = conn.execute(
                """SELECT id, manager_id, start_year, end_year, end_reason
                   FROM national_team_managers WHERE country_id = ? AND start_year <= ?""",
                (cid, year)).fetchall()
        except Exception:
            rows = []
        if mid:
            tenure = next((r for r in sorted(rows, key=lambda r: -r["id"])
                           if r["manager_id"] == mid), None)
        else:
            tenure = _pick_tenure_for_year(rows, year)
            mid = tenure["manager_id"] if tenure else None
        if not mid:
            return None
        brief = get_manager_brief(mid, country_name, year, conn)
        if brief:
            brief.update(tenure_start=tenure["start_year"] if tenure else None,
                         tenure_end=tenure["end_year"] if tenure else None,
                         end_reason=(tenure["end_reason"] or "") if tenure else "",
                         job_kind="nation")
        return brief
    finally:
        if _own:
            conn.close()


# ════════════════════════════════════════════════════════════════
# [2026-10 신설 — 감독 시스템 ②단계] 세계 기록실 "감독 검색" 탭
#
# 신민용 요청: "선수 검색 옆에 감독 검색을 만들어 감독들도 기록되게, 필터는
# 선수 필터와 같은 기능으로. 위에는 이름·국적만, 아래엔 연도별로 어디
# 감독이었고 그 당시 성적". 감독은 1만~수만 명 규모라(선수 26만 명 대비)
# 전부 한 번 읽어 파이썬에서 거른다 — SQL을 필터 조합마다 따로 짜는 것보다
# 단순하고, 연도 해석 규칙(_pick_tenure_for_year)을 SQL로 옮길 필요도 없다.
# ════════════════════════════════════════════════════════════════
MANAGER_END_REASON_KO = {
    "sacked": "경질", "contract_end": "계약 만료", "moved": "이직",
    "cond_fail": "조건 미달 해지",   # [2026-12-26] 구단주가 해지권을 씀(club/owner_conditions.py)
    "moved_to_nation": "대표팀 이동", "retired": "은퇴",
    "promoted": "승진 이동",       # [2026-10] U-23 감독이 클럽·성인 대표팀으로 옮김
}
MANAGER_STATUS_KO = {"club": "클럽", "nation": "대표팀", "free": "무직", "retired": "은퇴",
                     "u23": "U-23 대표팀",   # [2026-10] U-23 올림픽 감독
                     "reserved": "부임 예정",   # [2026-12-22] 구단주가 정해 둔 다음 시즌 감독(owner_manager)
                     "assistant": "코치",   # [2026-12-16] 지도자 검색의 현직 수석코치
                     "youth": "유스"}  # [2026-12-18] 지도자 검색의 현직 유스 감독 — 좌측 상태 칸이 좁아 "유스"만
ASSISTANT_STATUSES = ("assistant", "asst_free", "asst_retired")   # assistant_coach.STATUSES와 같은 값
YOUTH_STATUSES = ("youth", "youth_free", "youth_retired")         # youth_coach.STATUSES와 같은 값
COACH_STATUSES = ASSISTANT_STATUSES + YOUTH_STATUSES


def _youth_tenures(conn, cur_year, manager_id=None):
    """[2026-12-18 유스 감독] 유스 감독 재임(youth_coach_links) → [dict(manager_id, team_id, title, parent, first, last,
    current)]. 연도 규칙은 수석과 같다 — 연도 전환 때 부임하면 다음 해부터, 시작 세계에 배치된 유스 감독(youth_seed)의
    첫 재임만 그 해부터. 직함이 오르면 줄이 나뉜다(같은 해 연도 전환이라 다음 해부터 새 직함)."""
    try:
        from database import get_game_start_year
        gsy = int(get_game_start_year())
    except Exception:
        gsy = None
    sql = ("SELECT l.manager_id, l.team_id, l.title, l.start_year, l.end_year, COALESCE(m.youth_seed, 0), "
           "t.parent_team_id, l.id, l.seat FROM youth_coach_links l JOIN managers m ON m.id = l.manager_id "
           "LEFT JOIN teams t ON t.id = l.team_id ")
    try:
        rows = conn.execute(sql + ("WHERE l.manager_id = ? " if manager_id else "")
                            + "ORDER BY l.manager_id, l.start_year, l.id",
                            (int(manager_id),) if manager_id else ()).fetchall()
    except Exception:
        return []           # 유스 감독 표가 없는 구세이브
    out, prev = [], None
    for mid, tid, title, sy, ey, seed, par, _lid, seat in rows:
        seeded = bool(seed) and mid != prev and sy == gsy
        prev = mid
        out.append({"manager_id": mid, "kind": "youth", "team_id": tid, "title": title or "", "seat": seat or "",
                    "parent": par, "first": sy if seeded else sy + 1,
                    "last": cur_year if ey is None else ey, "current": ey is None, "end_year": ey})
    return out


def get_team_youth_coaches_for_year(team_id, year, conn=None):
    """[2026-12-18 신민용 요청: "수석코치 UI를 유스 감독에도 — 첼시 U-18 감독"] 그 구단(모구단)의 Y년 유스 감독 요약 목록
    (U-21 → U-18 → U-15 순, 한 자리 팀은 그 해 직함 하나). 각 요약은 수석 요약과 같은 모양(role='assistant',
    ability = 코치 능력)에 coach_kind='youth' · title · seat을 얹는다. 없으면 빈 목록."""
    _own = conn is None
    conn = conn or get_conn()
    try:
        try:
            vys = [int(r[0]) for r in conn.execute(
                "SELECT id FROM teams WHERE parent_team_id = ? AND classification_status = 'VIRTUAL_YOUTH'",
                (int(team_id),))]
            if not vys:
                return []
            from database import get_game_start_year
            gsy = int(get_game_start_year())
            rows = conn.execute(
                f"""SELECT l.id, l.manager_id, l.seat, l.title, l.start_year, l.end_year, l.end_reason,
                           COALESCE(m.youth_seed, 0) AS seed,
                           (SELECT MIN(l2.id) FROM youth_coach_links l2 WHERE l2.manager_id = l.manager_id) AS first_id
                    FROM youth_coach_links l JOIN managers m ON m.id = l.manager_id
                    WHERE l.team_id IN ({",".join(str(v) for v in vys)})""").fetchall()
        except Exception:
            return []
        y = int(year)
        best = {}
        for r in rows:
            first = r["start_year"] if (r["seed"] and r["id"] == r["first_id"] and r["start_year"] == gsy) \
                else r["start_year"] + 1
            last = r["end_year"] if r["end_year"] is not None else 10 ** 6
            if not (first <= y <= last):
                continue
            k = r["seat"]
            if k not in best or (r["start_year"], r["id"]) > (best[k]["start_year"], best[k]["id"]):
                best[k] = r
        out = []
        cn = _team_country_name(conn, team_id)
        order = {"U21": 0, "U18": 1, "U15": 2, "ONE": 0}
        for k, r in sorted(best.items(), key=lambda kv: order.get(kv[0], 9)):
            b = _assistant_brief(conn, r["manager_id"], cn, y,
                                 {"start_year": r["start_year"], "end_year": r["end_year"],
                                  "end_reason": r["end_reason"]}, "youth")
            if b:
                b.update(coach_kind="youth", title=r["title"] or "", seat=k)
                out.append(b)
        return out
    finally:
        if _own:
            conn.close()


def youth_row_place(r):
    """유스 감독 줄 자리 이름 — "첼시 U-18 감독"(모구단 이름 + 직함)."""
    return f"{r.get('team_name') or '-'} {r.get('title') or ''} 감독".replace("  ", " ")


def _assistant_tenures(conn, cur_year, manager_id=None):
    """[2026-12-16 신설] 수석코치 재임 전부(manager_id를 주면 그 사람만) → [dict(manager_id, kind, team_id, country_id,
    first, last, current)]. first~last = 실제로 수석으로 일한 해 — 감독 상세 수석 줄(_manager_assistant_rows)과 같은
    규칙: 연도 전환 때 부임하면 다음 해부터, 시작 세계에 배치된 수석(asst_seed)의 첫 재임만 부임한 그 해부터."""
    try:
        from database import get_game_start_year
        gsy = int(get_game_start_year())
    except Exception:
        gsy = None
    sql = ("SELECT a.manager_id, COALESCE(a.job_kind, 'club'), a.team_id, a.country_id, a.start_year, a.end_year, "
           "COALESCE(m.asst_seed, 0) FROM team_assistants a JOIN managers m ON m.id = a.manager_id ")
    try:
        rows = conn.execute(sql + ("WHERE a.manager_id = ? " if manager_id else "")
                            + "ORDER BY a.manager_id, a.start_year, a.id",
                            (int(manager_id),) if manager_id else ()).fetchall()
    except Exception:
        return []           # 수석 표가 없는 구세이브
    out, prev = [], None
    for mid, kind, tid, cid, sy, ey, seed in rows:
        seeded = bool(seed) and mid != prev and sy == gsy
        prev = mid
        out.append({"manager_id": mid, "kind": kind, "team_id": tid, "country_id": cid,
                    "first": sy if seeded else sy + 1, "last": cur_year if ey is None else ey,
                    "current": ey is None})
    return out


def _assistant_year_sets(tenures):
    """_assistant_tenures 결과 → {manager_id: 수석으로 일한 연도 set}."""
    years = {}
    for t in tenures:
        years.setdefault(t["manager_id"], set()).update(range(t["first"], t["last"] + 1))
    return years


def _mgr_home_country(country):
    """외국인 판정 기준 나라 — 군팀 나라는 대한민국으로(get_manager_brief와 동일)."""
    try:
        from military_service import manager_nationality_for
        return manager_nationality_for(country)
    except Exception:
        return country


def search_managers(name_query=None, name_mode="all", continent=None, nat_country_id=None,
                    club_country_id=None, league_id=None, team_id=None, team_mode="current",
                    team_year=None, foreign="all", natteam=False, natteam_year=None,
                    custom_named_only=False, status="active", grade=None,
                    style_attack=None, style_buildup=None, style_press=None,
                    manager_type=None, min_age=None, max_age=None,
                    min_seasons=None, max_seasons=None, limit=300,
                    natteam_country_id=None, player_career=None, role="manager"):
    """감독(지도자) 검색. 필터 의미는 선수 검색(search_ai_players)과 같게 맞췄다:

      continent / nat_country_id : 감독 **국적** 기준
      club_country_id / league_id / team_id : 감독이 맡은 **클럽** 기준
          team_mode="current" — 지금 맡고 있는 클럽만
          team_mode="career"  — 과거에 맡은 적이 있으면 포함. team_year를 주면
                                그 해에 그 클럽을 실제로 지휘한 감독만(연도 해석
                                규칙 _pick_tenure_for_year — 시즌 끝에 막 부임한
                                후임은 그 해 감독이 아니다)
          (리그 필터는 선수 검색과 같이 "지금 그 리그에 있는 팀" 기준)
      foreign : "all" | "home"(자국 감독) | "foreign"(외국인 감독) — 신민용
          확정: 저장하지 않고 조회 시 계산. 비교 대상 나라는 경력+연도 검색이면
          그 해 맡은 팀의 나라, 아니면 지금 맡은 팀/대표팀의 나라. 맡은 곳이
          없는(무직·은퇴) 감독은 판정 대상이 아니라 이 필터를 켜면 빠진다.
      natteam / natteam_year : 대표팀 감독을 한 번이라도(그 해에) 맡은 감독 — U-23 대표팀 포함
      status : "active"(현직 — 클럽·대표팀) | "free"(무직) | "retired" | "all"
      grade : 지금 맡은 클럽 리그의 등급(list_grades와 같은 리그 등급 기준)
      style_* / manager_type : 스타일 4종 일치
      min_age / max_age : 현재 연도 − 출생연도
      min_seasons / max_seasons : 감독으로 일한 햇수(클럽+대표팀, _manager_years_managed)
      role : "manager"(감독만 — 기본, 예전 그대로) | "coach"(지금 신분이 수석코치인 사람만 — 무직·은퇴 수석 포함) |
          "all"(둘 다). [2026-12-16 신민용 요청: "지도자 검색 — 전체 | 감독 | 코치"] 신분은 지금 기준이라 감독이 된
          수석은 감독 쪽이다. 수석은 위 필터들을 수석코치 재임(team_assistants) 기준으로 판정하고(클럽·대표팀·경력·
          외국인), 능력은 코치 능력이다(감독 능력은 감독이 되기 전까지 숨김).
      name_query : name_mode="code"면 MG 코드·지정 이름만, "all"이면 국적·
          현재 팀명·리그명·나라명까지

    반환: dict 목록(id, display_name, code, nationality, age, status,
    job_text, job_country, tier, grade, style_line, is_foreign, has_natteam, role)."""
    from constants import (TACTIC_TENDENCY_KO, MANAGER_BUILDUP_SHORT_KO,
                           MANAGER_PRESS_SHORT_KO, ai_manager_code, get_league_grade)
    conn = get_conn()
    try:
        try:
            conn.execute("SELECT 1 FROM managers LIMIT 1").fetchall()
            # [2026-10 성능] 상태 필터는 아래 순회의 판정(st = 은퇴면 'retired', 아니면 status)과
            # 같은 뜻으로 DB에서 먼저 거른다 — 결과는 같고 정렬·전달할 행만 준다.
            _st_where = {
                # [2026-10] U-23 감독(status 'u23')도 현직 — 올림픽 기록이 있는 세이브에서만 조건에
                # 넣는다(꺼져 있고 기록도 없으면 예전 SQL 그대로).
                "active": ("WHERE COALESCE(m.retired, 0) = 0 AND m.status IN ('club', 'nation', 'u23')"
                           if olympics_visible() else
                           "WHERE COALESCE(m.retired, 0) = 0 AND m.status IN ('club', 'nation')"),
                "free": "WHERE COALESCE(m.retired, 0) = 0 AND m.status = 'free'",
                "retired": "WHERE (COALESCE(m.retired, 0) != 0 OR m.status = 'retired')",
            }.get(status, "")
            # [2026-12 수석코치 1단계] 감독 검색엔 감독만 — 수석코치(은퇴 수석 포함)는 뺀다.
            _st_where = ((_st_where + " AND ") if _st_where else "WHERE ") + \
                "COALESCE(m.status,'') NOT IN ('assistant','asst_free','asst_retired','youth','youth_free','youth_retired')"   # [2026-12-18] 유스 감독도 뺀다
            _ab_sql = "COALESCE(m.manager_ability, 0)"
            if role in ("coach", "youth", "all"):
                # [2026-12-16 신민용 요청] 지도자 검색 — 수석코치도 찾는다(능력 = 코치 능력).
                # [2026-12-18 신민용 요청: "구분에 유스"] 코치 = 수석코치만 · 유스 = 유스 감독만 · 전체 = 둘 다.
                _act = {"coach": ("assistant",), "youth": ("youth",)}.get(role, ("assistant", "youth"))
                _fre = {"coach": ("asst_free",), "youth": ("youth_free",)}.get(role, ("asst_free", "youth_free"))
                _ret = {"coach": ("asst_retired",), "youth": ("youth_retired",)}.get(role, ("asst_retired", "youth_retired"))
                _in = lambda xs: "(" + ",".join("'" + x + "'" for x in xs) + ")"
                _co_where = {
                    "active": f"COALESCE(m.retired, 0) = 0 AND m.status IN {_in(_act)}",
                    "free": f"COALESCE(m.retired, 0) = 0 AND m.status IN {_in(_fre)}",
                    "retired": f"m.status IN {_in(_ret)}",
                }.get(status, f"m.status IN {_in(_act + _fre + _ret)}")
                _st_where = ("WHERE " + _co_where if role in ("coach", "youth") else
                             f"WHERE (({_st_where[len('WHERE '):]}) OR ({_co_where}))")
                _ab_sql = ("CASE WHEN m.status IN ('assistant','asst_free','asst_retired','youth','youth_free','youth_retired') "
                           "THEN COALESCE(m.assistant_ability, 0) ELSE COALESCE(m.manager_ability, 0) END")
            _mgr_sql = (
                """SELECT m.id, m.name, m.nationality, m.birth_year, m.retired, m.status,
                          m.style_attack, m.style_buildup, m.style_press, m.manager_type,
                          COALESCE(m.seasons_managed, 0) AS seasons,
                          COALESCE(m.reputation, 0) AS rep,
                          COALESCE(m.career_best_level, 0) AS best,
                          """ + _ab_sql + """ AS ability,
                          m.from_player_id AS fpid,
                          m.retired_year,
                          cn.custom_name
                   FROM managers m
                   LEFT JOIN manager_custom_names cn ON cn.manager_id = m.id
                   """ + _st_where + """
                   ORDER BY ability DESC, rep DESC, best DESC, m.id""")
            # [2026-10 성능, 신민용 리포트: "100만 명 넘으니 딜레이"] 결과 정렬 기준
            # (능력 → 명성 → 최고 레벨 → id, 아래 _sort와 같은 값·같은 방향)으로 미리 받아 두고,
            # 조건을 통과한 감독이 limit명 차면 아래 순회를 멈춘다 — 예전엔 현직 1.2만 명 전원의
            # 표시용 dict를 만든 뒤 정렬해 300명만 썼다. 반환 목록·순서는 같다.
        except Exception:
            return []       # 감독 표가 없는 구세이브
        cur_year = get_current_game_year()
        countries = {r["id"]: dict(r) for r in conn.execute(
            "SELECT id, name, grade, continent FROM countries").fetchall()}
        cid_by_name = {c["name"]: cid for cid, c in countries.items()}
        # 지금 맡은 클럽
        club_now = {}
        for r in conn.execute(
                """SELECT tm.manager_id, t.id AS tid, t.name AS tname, l.id AS lid,
                          l.name AS lname, l.tier, l.country_id AS cid
                   FROM team_managers tm JOIN teams t ON t.id = tm.team_id
                   JOIN leagues l ON l.id = t.league_id
                   WHERE tm.end_year IS NULL""").fetchall():
            club_now[r["manager_id"]] = dict(r)
        nat_now = {r["manager_id"]: r["country_id"] for r in conn.execute(
            "SELECT manager_id, country_id FROM national_team_managers WHERE end_year IS NULL")}
        nat_ever = {r[0] for r in conn.execute(
            "SELECT DISTINCT manager_id FROM national_team_managers")}
        u23_now = {}       # [2026-10] 현직 U-23 감독 → 나라 id(표가 없으면 빈 값)
        u23_rows = []      # [2026-10 신민용 요청: "올림픽 감독도 대표팀 감독"] U-23 재임 전체
        if olympics_visible():
            try:
                u23_now = {r[0]: r[1] for r in conn.execute(
                    "SELECT manager_id, country_id FROM oly_team_managers WHERE end_year IS NULL")}
                u23_rows = [dict(r) for r in conn.execute(
                    "SELECT country_id, manager_id, start_year, end_year, contract_log "
                    "FROM oly_team_managers").fetchall()]
            except Exception:
                u23_now, u23_rows = {}, []
        # U-23 감독도 대표팀 감독이다 — "대표팀 감독" 필터·이름 색(has_natteam)에 같이 넣는다.
        nat_ever |= {r["manager_id"] for r in u23_rows}

        # [2026-12-16] 수석코치 — 지금 자리 · 대표팀 경력(감독과 같은 모양의 별도 표. 감독이 된 사람은 감독 기록으로만 판정).
        a_club_now, a_nat_now, a_u23_now, a_nat_ever, a_ten = {}, {}, {}, set(), []
        y_ten, y_now = [], {}   # [2026-12-18] 유스 감독 재임 · 지금 자리 {manager_id: (모구단 이름, 직함, 나라)}
        y_club_now = {}         # [2026-12-18] 유스 감독 지금 모구단 정보(소속 필터용)
        if role in ("coach", "youth", "all"):
            a_ten = _assistant_tenures(conn, cur_year)
            y_ten = _youth_tenures(conn, cur_year)
            _ycur = [t for t in y_ten if t["current"]]
            if _ycur:
                _pinfo = {r[0]: (r[1], r[2]) for r in conn.execute(
                    "SELECT t.id, t.name, cn.name FROM teams t LEFT JOIN countries cn ON cn.id = t.country_id")}
                for t in _ycur:
                    _p = _pinfo.get(t["parent"]) or _pinfo.get(t["team_id"]) or ("-", "")
                    y_now[t["manager_id"]] = (_p[0], t["title"], _p[1] or "")
            _tinfo = {r["tid"]: dict(r) for r in conn.execute(
                """SELECT t.id AS tid, t.name AS tname, l.id AS lid, l.name AS lname, l.tier,
                          l.country_id AS cid FROM teams t JOIN leagues l ON l.id = t.league_id""").fetchall()}
            # [2026-12-18 신민용 요청: "소속에 레알 마드리드 하면 유스팀 감독들도 떠야지"] 유스 감독의 소속 필터는
            # 모구단 기준 — 지금 맡은 유스팀의 모구단(리그·나라도 모구단 것).
            for t in _ycur:
                if t["parent"] in _tinfo:
                    y_club_now[t["manager_id"]] = _tinfo[t["parent"]]
            for t in a_ten:
                if t["kind"] != "club":
                    a_nat_ever.add(t["manager_id"])
                if t["current"]:
                    if t["kind"] == "club":
                        if t["team_id"] in _tinfo:
                            a_club_now[t["manager_id"]] = _tinfo[t["team_id"]]
                    else:
                        (a_u23_now if t["kind"] == "u23" else a_nat_now)[t["manager_id"]] = t["country_id"]

        # 경력 기준 클럽 필터 → {manager_id: 그때 맡은 팀의 나라 id}
        career_hit = None
        if team_mode == "career" and (team_id or league_id or club_country_id):
            q = ("SELECT tm.id, tm.team_id, tm.manager_id, tm.start_year, tm.end_year, "
                 "l.country_id AS cid FROM team_managers tm JOIN teams t ON t.id = tm.team_id "
                 "JOIN leagues l ON l.id = t.league_id WHERE 1=1")
            p = []
            if team_id:
                q += " AND tm.team_id = ?"; p.append(team_id)
            elif league_id:
                q += " AND t.league_id = ?"; p.append(league_id)
            elif club_country_id:
                q += " AND l.country_id = ?"; p.append(club_country_id)
            rows = conn.execute(q, p).fetchall()
            career_hit = {}
            if team_year:
                by_team = {}
                for r in rows:
                    by_team.setdefault(r["team_id"], []).append(r)
                for tid_, trows in by_team.items():
                    pick = _pick_tenure_for_year(trows, team_year)
                    if pick:
                        career_hit[pick["manager_id"]] = pick["cid"]
            else:
                for r in rows:
                    career_hit.setdefault(r["manager_id"], r["cid"])
        a_career_hit = None if career_hit is None else {}
        if a_career_hit is not None:
            for t in a_ten:
                _ti = _tinfo.get(t["team_id"]) if t["kind"] == "club" else None
                if not _ti or t["first"] > t["last"]:
                    continue
                if team_year and not (t["first"] <= team_year <= t["last"]):
                    continue
                if ((_ti["tid"] == team_id) if team_id else (_ti["lid"] == league_id) if league_id
                        else (_ti["cid"] == club_country_id)):
                    a_career_hit.setdefault(t["manager_id"], _ti["cid"])

        # [2026-12-18] 유스 감독 경력 기준 소속 필터 — 모구단으로 판정(연도를 주면 그 해 재임만).
        y_career_hit = None if career_hit is None else {}
        if y_career_hit is not None:
            for t in y_ten:
                _ti = _tinfo.get(t["parent"])
                if not _ti or t["first"] > t["last"]:
                    continue
                if team_year and not (t["first"] <= team_year <= t["last"]):
                    continue
                if ((_ti["tid"] == team_id) if team_id else (_ti["lid"] == league_id) if league_id
                        else (_ti["cid"] == club_country_id)):
                    y_career_hit.setdefault(t["manager_id"], _ti["cid"])

        # 대표팀 필터
        nat_hit = None
        a_nat_hit = {t["manager_id"] for t in a_ten
                     if t["kind"] != "club" and t["first"] <= t["last"]
                     and (not natteam_country_id or t["country_id"] == natteam_country_id)
                     and (not natteam_year or t["first"] <= natteam_year <= t["last"])} if natteam else None
        if natteam:
            if natteam_year or natteam_country_id:
                by_c = {}
                for r in conn.execute(
                        "SELECT id, country_id, manager_id, start_year, end_year "
                        "FROM national_team_managers").fetchall():
                    by_c.setdefault(r["country_id"], []).append(r)
                nat_hit = set()
                for _cid, crows in by_c.items():
                    # [2026-10] 특정 나라 대표팀만(신민용 요청: "어느 국가 감독인지")
                    if natteam_country_id and _cid != natteam_country_id:
                        continue
                    # 대표팀은 대회마다 교체될 수 있어 한 해에 둘일 수 있다 —
                    # 그 해에 재임한 적이 있으면 모두 포함한다.
                    for r in crows:
                        if not natteam_year or (r["start_year"] <= natteam_year and (
                                r["end_year"] is None or r["end_year"] >= natteam_year)):
                            nat_hit.add(r["manager_id"])
                # [2026-10] U-23 대표팀 — 연도는 그 해 실제로 지휘했는지로 본다(연말에 막 부임한
                # 감독은 다음 해부터, 처음 심은 올림픽 해 감독은 그 해부터 — oly_manager와 같은 규칙).
                if u23_rows:
                    from competition.oly_manager import _coached_this_year as _u23_coached
                    for r in u23_rows:
                        if natteam_country_id and r["country_id"] != natteam_country_id:
                            continue
                        if natteam_year and not (
                                _u23_coached(r, natteam_year)
                                and (r["end_year"] is None or r["end_year"] >= natteam_year)):
                            continue
                        nat_hit.add(r["manager_id"])
            else:
                nat_hit = set(nat_ever)

        nat_name = countries[nat_country_id]["name"] if nat_country_id in countries else None
        cont_names = ({c["name"] for c in countries.values() if c["continent"] == continent}
                      if continent else None)
        needle = (name_query or "").strip().lower()
        _grade_cache = {}
        _yrs = (_manager_years_managed(conn, cur_year)
                if (min_seasons is not None or max_seasons is not None) else None)
        # [2026-12-16] 수석 — 수석으로 일한 연도(경력 필터·은퇴 수석 기간에만 쓴다)
        _a_years = (_assistant_year_sets(a_ten + y_ten)
                    if (_yrs is not None or status in ("retired", "all")) else {})
        _ret_years = None          # [2026-10 1번] 은퇴 감독 감독 기간 — 처음 필요할 때 계산
        # [2026-10 선출 감독] 선수 출신은 선수 이름이 원본 — 선수 지정 이름을 한 번에.
        from constants import ai_player_code
        # 지정 이름 표는 사용자가 이름을 지은 선수만 있어 작다 — 통째로 읽는다
        # (선출 감독이 수천 명이 되면 IN(...)이 변수 한도를 넘는다).
        # [2026-10] 선출 감독이 있는지 전원을 훑어 확인하지 않고 바로 읽는다(작은 표).
        try:
            _xp_names = {r[0]: r[1] for r in conn.execute(
                "SELECT player_id, custom_name FROM ai_player_custom_names")}
        except Exception:
            _xp_names = {}

        out = []

        def _iter_mgrs():
            # [2026-10 성능] 정렬된 결과를 한 번에 다 가져오지 않고 400줄씩 읽는다 — limit명이
            # 차면 아래에서 멈추므로 나머지 수만 줄은 파이썬 객체로 만들지도 않는다.
            _cur = conn.execute(_mgr_sql)
            while True:
                _chunk = _cur.fetchmany(400)
                if not _chunk:
                    return
                yield from _chunk

        for m in _iter_mgrs():
            mid = m["id"]
            is_coach = (m["status"] or "") in COACH_STATUSES
            st = "retired" if m["retired"] else (m["status"] or "")
            if is_coach and st in ("asst_free", "youth_free"):
                st = "free"
            if status == "active" and st not in ("club", "nation", "u23", "assistant", "youth"):
                continue
            if status == "free" and st != "free":
                continue
            if status == "retired" and st != "retired":
                continue
            nat = m["nationality"] or ""
            if nat_name and nat != nat_name:
                continue
            if cont_names is not None and nat not in cont_names:
                continue
            _fpid = m["fpid"]
            _cust = (_xp_names.get(_fpid) or "") if _fpid else (m["custom_name"] or "")
            if custom_named_only and not _cust:
                continue
            if style_attack and m["style_attack"] != style_attack:
                continue
            if style_buildup and m["style_buildup"] != style_buildup:
                continue
            if style_press and m["style_press"] != style_press:
                continue
            if manager_type and m["manager_type"] != manager_type:
                continue
            age = _manager_age(m["birth_year"], m["retired"], m["retired_year"], cur_year)   # [2026-10] 은퇴 시 동결
            if min_age is not None and (age is None or age < min_age):
                continue
            if max_age is not None and (age is None or age > max_age):
                continue
            # [2026-10] 경력 = 감독으로 일한 햇수(클럽+대표팀). 필터를 쓸 때만 계산한다.
            _ny = None if _yrs is None else (len(_a_years.get(mid, ())) if is_coach else _yrs.get(mid, 0))
            if _yrs is not None and min_seasons is not None and _ny < min_seasons:
                continue
            # [2026-10] 선수 출신(선출) 필터 — from_player_id가 있으면 선출.
            if player_career == "player" and not m["fpid"]:
                continue
            if player_career == "nonplayer" and m["fpid"]:
                continue
            if _yrs is not None and max_seasons is not None and _ny > max_seasons:
                continue
            club = (a_club_now if is_coach else club_now).get(mid)
            nat_cid_now = (a_nat_now if is_coach else nat_now).get(mid)
            u23_cid_now = (a_u23_now if is_coach else u23_now).get(mid)
            # [2026-12-18] 유스 감독은 모구단 기준으로 소속 필터(표시는 아래 "○○ U-18 감독" 그대로)
            _is_youth = (m["status"] or "") in YOUTH_STATUSES
            _club_f = y_club_now.get(mid) if _is_youth else club
            _chit = y_career_hit if _is_youth else (a_career_hit if is_coach else career_hit)
            # 클럽 필터
            if _chit is not None:
                if mid not in _chit:
                    continue
            elif team_mode != "career" or not (team_id or league_id or club_country_id):
                if team_id and (not _club_f or _club_f["tid"] != team_id):
                    continue
                if league_id and (not _club_f or _club_f["lid"] != league_id):
                    continue
                if club_country_id and (not _club_f or _club_f["cid"] != club_country_id):
                    continue
            if nat_hit is not None and mid not in (a_nat_hit if is_coach else nat_hit):
                continue
            # 지금 맡은 곳
            if club:
                job_cname = countries.get(club["cid"], {}).get("name", "")
                job_text = f"{club['tname']}({club['tier']}부)"
                tier = club["tier"]
            elif nat_cid_now:
                job_cname = countries.get(nat_cid_now, {}).get("name", "")
                job_text = f"🌍 {job_cname} 대표팀"
                tier = None
            elif u23_cid_now:
                job_cname = countries.get(u23_cid_now, {}).get("name", "")
                job_text = f"🏅 {job_cname} U-23 대표팀"
                tier = None
            elif is_coach and mid in y_now:
                # [2026-12-18] 현직 유스 감독 — "첼시 U-18 감독"
                job_text = f"{y_now[mid][0]} {y_now[mid][1]} 감독"
                job_cname, tier = y_now[mid][2], None
            else:
                job_cname, tier = "", None
                job_text = "은퇴" if st == "retired" else "무직"
                if _is_youth:
                    # [2026-12-18] 무직·은퇴 유스 감독 — "(코치)"가 아니라 "(유스)"
                    job_text = f"{job_text} (유스)"
                elif is_coach:
                    # [2026-12-16] 수석은 상태 칸이 "무직"·"은퇴"라 감독과 안 갈린다 — 소속 칸에 코치임을 적는다.
                    job_text = (f"코치 {manager_career_span_text(_a_years.get(mid))}"
                                if st == "retired" and _a_years.get(mid) else f"{job_text} (코치)")
                elif st == "retired":
                    # [2026-10 1번] 은퇴 감독은 감독으로 일한 기간까지(연도 집합은 한 번만 계산).
                    if _ret_years is None:
                        _ret_years = _manager_year_sets(conn, cur_year)
                    job_text = manager_career_span_text(_ret_years.get(mid))
            # 등급(지금 맡은 클럽 리그)
            g = None
            if club:
                cname_ = job_cname
                if cname_ not in _grade_cache:
                    _c = countries.get(club["cid"], {})
                    _grade_cache[cname_] = get_league_grade(cname_, _c.get("grade"))
                g = _grade_cache[cname_]
            if grade and g != grade:
                continue
            # 외국인 판정
            ctx_cname = job_cname
            if _chit is not None and team_year:
                ctx_cname = countries.get(_chit.get(mid), {}).get("name", "")
            is_foreign = bool(ctx_cname) and nat != _mgr_home_country(ctx_cname)
            if foreign == "home" and (not ctx_cname or is_foreign):
                continue
            if foreign == "foreign" and not is_foreign:
                continue
            code = m["name"] or ai_manager_code(mid)
            _pcode = ai_player_code(_fpid) if _fpid else ""
            disp = _cust or _pcode or code
            if needle:
                hay = [code.lower(), _cust.lower(), _pcode.lower()]
                if name_mode != "code":
                    hay += [nat.lower(), job_text.lower(),
                            ((club or {}).get("lname") or "").lower(), job_cname.lower()]
                if not any(needle in h for h in hay):
                    continue
            parts = [TACTIC_TENDENCY_KO.get(m["style_attack"], ""),
                     MANAGER_BUILDUP_SHORT_KO.get(m["style_buildup"], ""),
                     MANAGER_PRESS_SHORT_KO.get(m["style_press"], ""), m["manager_type"] or ""]
            out.append({
                "id": mid, "code": code, "display_name": disp,
                "custom_name": _cust, "from_player_id": _fpid,
                "nationality": nat, "age": age, "status": st,
                "ability": int(m["ability"] or 0),
                "status_ko": MANAGER_STATUS_KO.get(st, st),
                "job_text": job_text, "job_country": job_cname, "tier": tier, "grade": g,
                "style_line": " · ".join(x for x in parts if x),
                "is_foreign": is_foreign, "has_natteam": mid in (a_nat_ever if is_coach else nat_ever),
                "role": "coach" if is_coach else "manager",
                # [2026-10, 신민용 요청: "선수 검색처럼 능력치 높은 게 맨 위로"]
                "_sort": (-(m["ability"] or 0), -(m["rep"] or 0), -(m["best"] or 0), mid),
            })
            if limit and len(out) >= limit:
                break       # [2026-10 성능] 이미 정렬 순서로 받으므로 limit명이면 끝
        out.sort(key=lambda r: r["_sort"])   # 순서 보장용(이미 정렬돼 있어 사실상 무비용)
        for r in out:
            r.pop("_sort", None)
        return out[:limit] if limit else out
    finally:
        conn.close()


def _contract_pay(contract_log, salary_log, first_year):
    """[2026-10 감독 연봉] 연도 → (연봉 천원 또는 None, 계약 N년, 시작, 만료). 기록이 없으면 빈 dict."""
    try:
        from manager.manager_salary import contract_salary_by_year
        return contract_salary_by_year(contract_log, salary_log, first_year)
    except Exception:
        return {}


def _contract_notes(log, first_year):
    """[2026-10 신민용 요청: "부임 (몇년)"] 재임 계약 기록("서명:만료;서명:만료…",
    맨 앞 항목 = 부임 계약, ';' 뒤 = 재계약) → (부임 계약 N년 또는 None,
    {재계약이 적용되는 첫 해: N년}).

    서명은 시즌 끝 시장이라 계약은 보통 서명 다음 해부터 만료 해까지다. 다만
    세계 최초 배정처럼 서명한 해부터 지휘한 임기는 그 해부터 센다 — 그래서 부임
    계약은 "실제 첫 지휘 연도(first_year) ~ 만료"로 센다. 기록이 생기기 전의 예전
    임기(앞 항목 없이 ';'로 시작)는 부임 계약을 모른다(None — "부임"만 표시)."""
    parts = (log or "").split(";")
    def _parse(p):
        try:
            s_, u_ = p.split(":")
            return int(s_), int(u_)
        except ValueError:
            return None
    first = _parse(parts[0]) if parts and parts[0] else None
    first_n = (first[1] - int(first_year) + 1) if (first and first[1] >= int(first_year)) else None
    renew = {}
    for p in parts[1:]:
        e = _parse(p)
        if e and e[1] > e[0]:
            renew[e[0] + 1] = e[1] - e[0]
    return first_n, renew


def _manager_current_job(conn, manager_id, retired):
    """감독이 지금 맡은 곳 — get_manager_career(상세·복사)와 은퇴 선수 상세의
    "감독 전향" 표시가 같이 쓴다. 반환 키: current_job(복사 머리말용, 나라 포함) /
    current_team(표의 소속팀 칸) / current_team_name(복사용 팀명) /
    current_team_country / current_kind(club·nation·free·retired)."""
    current = "은퇴" if retired else "무직"
    _span = None
    if retired:
        # [2026-10 1번, 신민용 요청] 은퇴 감독 — 상세 표 소속팀 칸은 "13년 (2000~2012)",
        # 복사 머리말(현재:)은 "은퇴 · 13년 (2000~2012)".
        try:
            _span = manager_career_span_text(
                _manager_year_sets(conn, get_current_game_year(), manager_id).get(int(manager_id)))
        except Exception:
            _span = None
        if _span and _span != "은퇴":
            current = f"은퇴 · {_span}"
    # [2026-10 신민용 요청] 상세 위쪽 표를 선수처럼 "이름 | 국적 | 나이 | 능력 |
    # 소속팀 | 소속팀 국가"로 — 소속팀 칸(표시/복사용 팀명)과 소속팀 국가 칸.
    cur_team, cur_team_name, cur_team_country, cur_kind = (_span or current), "", "", (
        "retired" if retired else "free")
    if not retired:
        try:
            _js = conn.execute("SELECT jobless_since FROM managers WHERE id=?",
                               (manager_id,)).fetchone()
            if _js and _js[0]:
                cur_team = f"무직 ({int(_js[0])}년~)"
        except Exception:
            pass
    cur_club = conn.execute(
        """SELECT t.name AS tname, l.name AS lname, l.tier, cn.name AS cname
           FROM team_managers tm JOIN teams t ON t.id = tm.team_id
           JOIN leagues l ON l.id = t.league_id JOIN countries cn ON cn.id = l.country_id
           WHERE tm.manager_id = ? AND tm.end_year IS NULL
           ORDER BY tm.id DESC LIMIT 1""", (manager_id,)).fetchone()
    if cur_club:
        current = (f"{cur_club['tname']} ({cur_club['lname']} {cur_club['tier']}부, "
                   f"{cur_club['cname']})")
        cur_team = f"{cur_club['tname']} ({cur_club['lname']} {cur_club['tier']}부)"
        cur_team_name, cur_team_country, cur_kind = cur_club["tname"], cur_club["cname"], "club"
    else:
        try:
            cur_nat = conn.execute(
                """SELECT c.name FROM national_team_managers n JOIN countries c
                   ON c.id = n.country_id WHERE n.manager_id = ? AND n.end_year IS NULL
                   ORDER BY n.id DESC LIMIT 1""", (manager_id,)).fetchone()
        except Exception:
            cur_nat = None
        if cur_nat:
            current = f"🌍 {cur_nat[0]} 대표팀"
            cur_team = f"🌍 {cur_nat[0]} 대표팀"
            cur_team_name, cur_team_country, cur_kind = f"{cur_nat[0]} 대표팀", cur_nat[0], "nation"
        else:
            # [2026-10 U-23 올림픽 2단계] U-23 대표팀 감독
            try:
                cur_u = conn.execute(
                    """SELECT c.name FROM oly_team_managers o JOIN countries c
                       ON c.id = o.country_id WHERE o.manager_id = ? AND o.end_year IS NULL
                       ORDER BY o.id DESC LIMIT 1""", (manager_id,)).fetchone()
            except Exception:
                cur_u = None
            if cur_u:
                current = f"🏅 {cur_u[0]} U-23 대표팀"
                cur_team = current
                cur_team_name, cur_team_country, cur_kind = f"{cur_u[0]} U-23 대표팀", cur_u[0], "u23"
    # [2026-12-16] 지금 신분이 수석코치(무직·은퇴 수석 포함) — 예전엔 감독 재임만 봐서 현직 수석도 "무직"이었다.
    try:
        _sr = conn.execute("SELECT status, jobless_since FROM managers WHERE id=?", (manager_id,)).fetchone()
        _ast = (_sr[0] or "") if _sr else ""
    except Exception:
        _ast = ""
    if _ast in YOUTH_STATUSES:
        # [2026-12-18 유스 감독] 지금 신분이 유스 감독(무직·은퇴 포함)
        _ten = _youth_tenures(conn, get_current_game_year(), manager_id)
        _now = next((t for t in _ten if t["current"]), None)
        cur_team_name = cur_team_country = ""
        if _ast == "youth" and _now is not None:
            _c = conn.execute("SELECT t.name, cn.name FROM teams t LEFT JOIN countries cn ON cn.id = t.country_id "
                              "WHERE t.id = ?", (_now["parent"] or _now["team_id"],)).fetchone()
            if _c:
                current = f"{_c[0]} {_now['title']} 감독 ({_c[1] or '-'})"
                cur_team = f"🌱 {_c[0]} {_now['title']} 감독"
                cur_team_name, cur_team_country = f"{_c[0]} {_now['title']}", _c[1] or ""
            cur_kind = "assistant"
        elif _ast == "youth_free":
            current = "무직 (유스 감독)"
            cur_team = f"무직 ({int(_sr[1])}년~)" if _sr[1] else "무직"
            cur_kind = "free"
        else:
            _sp = manager_career_span_text(_assistant_year_sets(_ten).get(int(manager_id)))
            current = "은퇴" + (f" · 유스 감독 {_sp}" if _sp != "은퇴" else " (유스 감독)")
            cur_team, cur_kind = (f"유스 감독 {_sp}" if _sp != "은퇴" else "은퇴"), "retired"
    elif _ast in ASSISTANT_STATUSES:
        _ten = _assistant_tenures(conn, get_current_game_year(), manager_id)
        _now = next((t for t in _ten if t["current"]), None)
        cur_team_name = cur_team_country = ""
        if _ast == "assistant" and _now is not None:
            if _now["kind"] == "club":
                _c = conn.execute(
                    """SELECT t.name, l.name, l.tier, cn.name FROM teams t JOIN leagues l ON l.id = t.league_id
                       JOIN countries cn ON cn.id = l.country_id WHERE t.id = ?""", (_now["team_id"],)).fetchone()
                if _c:
                    current = f"{_c[0]} 수석코치 ({_c[1]} {_c[2]}부, {_c[3]})"
                    cur_team = f"{_c[0]} 수석코치 ({_c[1]} {_c[2]}부)"
                    cur_team_name, cur_team_country = _c[0], _c[3]
            else:
                _c = conn.execute("SELECT name FROM countries WHERE id=?", (_now["country_id"],)).fetchone()
                if _c:
                    _nm = f"{_c[0]} {'U-23 대표팀' if _now['kind'] == 'u23' else '대표팀'}"
                    current = cur_team = f"{'🏅' if _now['kind'] == 'u23' else '🌍'} {_nm} 수석코치"
                    cur_team_name, cur_team_country = _nm, _c[0]
            cur_kind = "assistant"
        elif _ast == "asst_free":
            current = "무직 (수석코치)"
            cur_team = f"무직 ({int(_sr[1])}년~)" if _sr[1] else "무직"
            cur_kind = "free"
        else:
            _sp = manager_career_span_text(_assistant_year_sets(_ten).get(int(manager_id)))
            current = "은퇴" + (f" · 수석코치 {_sp}" if _sp != "은퇴" else " (수석코치)")
            cur_team, cur_kind = (f"수석코치 {_sp}" if _sp != "은퇴" else "은퇴"), "retired"
    return {"current_job": current, "current_team": cur_team,
            "current_team_name": cur_team_name,
            "current_team_country": cur_team_country,
            "current_kind": cur_kind}


def _manager_u23_rows(conn, manager_id, home_nat, cur_year):
    """[2026-10 U-23 올림픽 2단계] 감독 상세 U-23 대표팀 줄. tournaments = [(대회명, 결과, 목표)] —
    올림픽 해에만 있다(본선에 나갔으면 본선만, 못 나갔으면 예선 결과·예선 진출 실패)."""
    try:
        tens = conn.execute(
            """SELECT o.id, o.country_id, o.start_year, o.end_year, o.end_reason,
                      c.name AS cname, COALESCE(o.contract_log, '') AS contract_log,
                      COALESCE(o.salary_log, '') AS salary_log
               FROM oly_team_managers o JOIN countries c ON c.id = o.country_id
               WHERE o.manager_id = ? ORDER BY o.start_year, o.id""", (manager_id,)).fetchall()
    except Exception:
        return []
    if not tens:
        return []
    try:
        objs = {(r[0], int(r[1])): r[2] for r in conn.execute(
            "SELECT country, year, objective FROM oly_objectives WHERE manager_id=?", (manager_id,))}
    except Exception:
        objs = {}
    out, _res_cache = [], {}

    def _tours(cn, y):
        if cn not in _res_cache:
            try:
                _res_cache[cn] = [x for x in get_country_tournament_results(cn, limit=100000)
                                  if (x.get("kind") or "") in ("oly_qual", "olympic")]
            except Exception:
                _res_cache[cn] = []
        lst = [x for x in _res_cache[cn] if int(x.get("year") or 0) == y]
        fin = [x for x in lst if x.get("kind") == "olympic"]
        pick = fin or lst
        obj = objs.get((cn, y), "")
        return [(f"{y} {x['name']}" if x.get("kind") == "olympic" else (x.get("name") or "예선"),
                 x.get("result") or "-", obj) for x in pick]
    for n in tens:
        first_cu = None
        try:
            first_cu = int((n["contract_log"] or "").split(";")[0].split(":")[1])
        except Exception:
            first_cu = None
        _first = n["start_year"] if first_cu == n["start_year"] else n["start_year"] + 1
        _last = n["end_year"] if n["end_year"] is not None else cur_year
        if _first > _last:
            continue
        _end_txt = ("재임 중" if n["end_year"] is None else
                    MANAGER_END_REASON_KO.get(n["end_reason"] or "", n["end_reason"] or "종료"))
        _first_n, _renew_at = _contract_notes(n["contract_log"], _first)
        _pay = _contract_pay(n["contract_log"], n["salary_log"], _first)
        for y in range(_first, _last + 1):
            notes = []
            if y == _first:
                notes.append(f"부임 ({_first_n}년)" if _first_n else "부임")
            elif y in _renew_at:
                notes.append(f"재계약 ({_renew_at[y]}년)")
            if y == _last:
                notes.append(_end_txt)
            t_ = _tours(n["cname"], y)
            out.append({"kind": "u23", "year": y, "country": n["cname"], "tournaments": t_,
                        "pending": not t_, "note": " · ".join(notes),
                        "is_foreign": home_nat != _mgr_home_country(n["cname"]),
                        "contract_pay": _pay.get(y),
                        # [2026-10] 성인 대표팀 줄과 같은 "그 해 끝난 재임" 표시(정렬용).
                        "ended_this_year": n["end_year"] is not None and y == n["end_year"]})
    return out



_ASST_END_REASON_KO = {"followed": "감독 따라 이동", "replaced": "새 감독 부임으로 교체",
                       "promoted": "감독 승격", "hired_manager": "다른 팀 감독 선임", "retired": "은퇴"}


def _manager_assistant_rows(conn, manager_id, home_nat, cur_year):
    """[2026-12 수석코치] 수석코치 재임(team_assistants) → 감독 상세 연도별 줄(kind="assistant").
    지휘 연도 규칙은 감독과 같다 — 연도 전환 때 부임하면(start_year = 끝난 해) 다음 해부터, 시작 세계에
    배치된 수석만 start_year부터. 부임한 그 오프시즌에 바로 떠난 재임은 줄을 만들지 않는다.
    줄 키: year · asst_kind('club'/'nation'/'u23') · team_id/team_name/team_country 또는 country ·
    served(그 해 모신 감독 이름) · note(부임 / 재임 중 / 종료 사유)."""
    out = []
    try:
        ten = conn.execute(
            """SELECT a.id, a.job_kind, a.team_id, a.country_id, a.start_year, a.end_year, a.end_reason,
                      t.name AS tname, tc.name AS tcname, c.name AS cname
               FROM team_assistants a
               LEFT JOIN teams t ON t.id = a.team_id
               LEFT JOIN countries tc ON tc.id = t.country_id
               LEFT JOIN countries c ON c.id = a.country_id
               WHERE a.manager_id = ? ORDER BY a.start_year, a.id""", (manager_id,)).fetchall()
    except Exception:
        return out
    if not ten:
        return out
    try:
        from database import get_game_start_year
        gsy = int(get_game_start_year())
    except Exception:
        gsy = None
    try:
        _r = conn.execute("SELECT COALESCE(asst_seed, 0) FROM managers WHERE id=?", (manager_id,)).fetchone()
        is_seed = bool(_r and _r[0])
    except Exception:
        is_seed = False
    first_link = ten[0]["id"]
    _hist_cache, _tour_cache = {}, {}

    def _team_year(tid, y):
        """[2026-12-18 신민용 요청: "수석 시절 리그/대회 칸에 그 당시 팀 커리어"] 그 해 그 팀 기록(감독 줄과 같은 값)."""
        if tid not in _hist_cache:
            try:
                _hist_cache[tid] = {e["year"]: e for e in get_team_history(tid).get("years", [])}
            except Exception:
                _hist_cache[tid] = {}
        return _hist_cache[tid].get(y, {})

    def _nat_year(cn, kind_, y):
        """그 해 그 나라(성인 대표팀 / U-23) 대회 결과 [(대회명, 결과, "")]."""
        if cn not in _tour_cache:
            try:
                _tour_cache[cn] = get_country_tournament_results(cn)
            except Exception:
                _tour_cache[cn] = []
        oly = ("oly_qual", "olympic")
        return [(x.get("name") or "-", x.get("result") or "-", "") for x in _tour_cache[cn]
                if int(x.get("year") or 0) == y and (((x.get("kind") or "") in oly) == (kind_ == "u23"))]

    for a in ten:
        kind = a["job_kind"] or "club"
        # 시작 세계에 배치된 수석의 첫 재임만 그 해부터(그해를 처음부터 맡음) — 같은 해 연도 전환 때 옮긴 재임은 다음 해부터.
        _seeded = is_seed and a["id"] == first_link and gsy is not None and a["start_year"] == gsy
        first = a["start_year"] if _seeded else a["start_year"] + 1
        last = a["end_year"] if a["end_year"] is not None else cur_year
        if first > last:
            continue
        end_txt = ("재임 중" if a["end_year"] is None
                   else _ASST_END_REASON_KO.get(a["end_reason"] or "", a["end_reason"] or "종료"))
        place_country = a["tcname"] if kind == "club" else a["cname"]
        for y in range(first, last + 1):
            notes = []
            if y == first:
                notes.append("수석코치 부임")
            if y == last:
                notes.append(end_txt)
            served = None
            try:
                m = (get_team_manager_for_year(a["team_id"], y, conn) if kind == "club" else None)
                if kind != "club" and a["cname"]:
                    if kind == "nation":
                        rows_ = conn.execute(
                            """SELECT id, manager_id, start_year, end_year, end_reason
                               FROM national_team_managers WHERE country_id=? AND start_year<=?""",
                            (a["country_id"], y)).fetchall()
                    else:
                        rows_ = conn.execute(
                            """SELECT id, manager_id, start_year, end_year, end_reason
                               FROM oly_team_managers WHERE country_id=? AND start_year<=?""",
                            (a["country_id"], y)).fetchall()
                    pk = _pick_tenure_for_year(rows_, y)
                    m = get_manager_brief(pk["manager_id"], a["cname"], y, conn) if pk else None
                served = (m or {}).get("display_name")
            except Exception:
                served = None
            _e = _team_year(a["team_id"], y) if kind == "club" else {}
            out.append({
                "league": _e.get("league"), "league_record": _e.get("league_record"),
                "cup": _e.get("cup"), "cup_record": _e.get("cup_record"),
                "carabao": _e.get("carabao"), "carabao_record": _e.get("carabao_record"),
                "cl": _e.get("cl"), "cl_record": _e.get("cl_record"), "cl_kind": _e.get("cl_kind"),
                "cwc": _e.get("cwc"), "cwc_record": _e.get("cwc_record"),
                "league_champion": bool(_e.get("league_champion")),
                "tournaments": (_nat_year(a["cname"], kind, y) if (kind != "club" and a["cname"]) else []),
                "kind": "assistant", "asst_kind": kind, "year": y,
                "place_id": a["team_id"] if kind == "club" else a["country_id"], "first": first,   # 연도 펼침 연봉(get_assistant_pay)
                "team_id": a["team_id"] if kind == "club" else None,
                "team_name": a["tname"] if kind == "club" else None,
                "team_country": a["tcname"] if kind == "club" else None,
                "country": a["cname"] if kind != "club" else None,
                "served": served or "",
                "note": " · ".join(notes),
                "is_foreign": bool(place_country) and home_nat != _mgr_home_country(place_country),
                "ended_this_year": a["end_year"] is not None and y == a["end_year"],
            })
    return out


def _manager_youth_rows(conn, manager_id, home_nat, cur_year):
    """[2026-12-18 유스 감독] 유스 감독 재임 → 감독 상세 연도별 줄(kind="youth"). 연도 규칙은 _youth_tenures.
    줄 키: year · team_id(가상 유스팀) · team_name(모구단 이름) · team_country · title · note."""
    out = []
    ten = _youth_tenures(conn, cur_year, manager_id)
    if not ten:
        return out
    info = {r[0]: (r[1], r[2]) for r in conn.execute(
        "SELECT t.id, t.name, cn.name FROM teams t LEFT JOIN countries cn ON cn.id = t.country_id "
        "WHERE t.id IN (%s)" % ",".join(str(int(x)) for x in
                                         {t["parent"] or t["team_id"] for t in ten if (t["parent"] or t["team_id"])}))} \
        if any((t["parent"] or t["team_id"]) for t in ten) else {}
    try:
        reasons = {r[0]: (r[1] or "") for r in conn.execute(
            "SELECT id, end_reason FROM youth_coach_links WHERE manager_id = ?", (manager_id,))}
        lids = [r[0] for r in conn.execute(
            "SELECT id FROM youth_coach_links WHERE manager_id = ? ORDER BY start_year, id", (manager_id,))]
    except Exception:
        reasons, lids = {}, []
    for t, lid in zip(ten, lids):
        if t["first"] > t["last"]:
            continue
        tname, tcn = info.get(t["parent"] or t["team_id"], ("-", ""))
        why = reasons.get(lid, "")
        end_txt = ("재임 중" if t["current"] else _YOUTH_END_REASON_KO.get(why, why or "종료"))
        for y in range(t["first"], t["last"] + 1):
            notes = []
            if y == t["first"]:
                notes.append(f"{t['title']} 감독 부임")
            if y == t["last"]:
                notes.append(end_txt)
            out.append({
                "kind": "youth", "year": y, "team_id": t["team_id"], "team_name": tname,
                "team_country": tcn or "", "title": t["title"], "note": " · ".join(notes),
                "parent_id": t["parent"], "seat": t["seat"], "first": t["first"],      # 연도 펼침 연봉(get_youth_coach_pay)
                "is_foreign": bool(tcn) and home_nat != _mgr_home_country(tcn),
                "ended_this_year": (not t["current"]) and y == t["last"],
            })
    return out


def get_youth_coach_pay(manager_id, r, conn=None):
    """[2026-12-23 신민용 요청: "유스 감독도 연봉이 있으니 연도를 누르면 연봉 표시"] 유스 감독 연도 줄(r — _manager_youth_rows)의
    그 해 (연봉 천원, 계약 N년, 시작, 만료, 실제 계약 여부) — owner_staff.youth_pay_for_year. 모구단을 모르면 None.
    펼친 줄에서만 부른다(목록을 그릴 때는 계산하지 않는다). 읽기 전용·전역 난수 없음."""
    if not r.get("parent_id"):
        return None
    _own = conn is None
    conn = conn or get_conn()
    try:
        from club import owner_staff
        return owner_staff.youth_pay_for_year(conn, int(r["parent_id"]), int(r["team_id"]), r.get("seat") or "ONE",
                                              r.get("title") or "", int(manager_id), int(r["first"]), int(r["year"]))
    except Exception as e:
        print(f"[유스 감독 연봉] 표시 실패(건너뜀): {e}")
        return None
    finally:
        if _own:
            conn.close()


def get_assistant_pay(manager_id, r, conn=None):
    """[2026-12-23 신민용 요청: "수석코치일 때 연봉이 안 뜬다 — 모신 감독 오른쪽에"] 수석 시절 연도 줄(r — _manager_assistant_rows)의
    그 해 (연봉 천원, 계약 N년, 시작, 만료, 실제 계약 여부) 또는 None — owner_staff.assistant_pay_for_year.
    펼친 줄에서만 부른다. 읽기 전용·전역 난수 없음."""
    if not r.get("place_id"):
        return None
    _own = conn is None
    conn = conn or get_conn()
    try:
        from club import owner_staff
        return owner_staff.assistant_pay_for_year(conn, r.get("asst_kind") or "club", int(r["place_id"]), r.get("country") or "",
                                                  int(manager_id), int(r["first"]), int(r["year"]))
    except Exception as e:
        print(f"[수석코치 연봉] 표시 실패(건너뜀): {e}")
        return None
    finally:
        if _own:
            conn.close()


_YOUTH_END_REASON_KO = {"title_up": "직함 승급", "promoted": "윗단계 승급", "left": "떠남",
                        "retired": "은퇴", "closed": "유스팀 폐쇄"}


def assistant_row_place(r):
    """수석 줄 자리 이름 — "그라이프스발트 FC 수석코치" / "독일 대표팀 수석코치" / "독일 U-23 대표팀 수석코치"."""
    k = r.get("asst_kind") or "club"
    if k == "club":
        return f"{r.get('team_name') or '-'} 수석코치"
    return f"{r.get('country') or '-'} {'U-23 대표팀' if k == 'u23' else '대표팀'} 수석코치"


def get_manager_career(manager_id):
    """감독 상세 — 연도별로 어디를 맡았고 그 해 성적이 어땠는지.

    반환: {"brief": get_manager_brief(지금 기준), "rows": [...], "summary": {...}}
    rows는 연도 내림차순이고, 클럽 한 줄 = (그 감독이 실제로 지휘한) 한 해:
        kind="club", year, team_id, team_name, team_country, league, league_record,
        cup, cup_record, cl, cl_record, league_champion, cup_champion,
        cl_champion, note(부임/재임 중/경질 등), is_foreign
    대표팀은 신민용 확정대로 클럽과 한 줄로 합치지 않고 별도 줄:
        kind="nation", year, country, tournament, objective, result, note
        (본선 대회 단위 — national_objectives. 대회가 아직 없던 재임은
        재임 시작 줄 하나만 남긴다)
    "지휘한 해" 판정은 _pick_tenure_for_year와 같다 — 시즌 끝에 부임한
    감독의 start_year(끝난 해)는 지휘 연도에 넣지 않는다."""
    conn = get_conn()
    try:
        brief = get_manager_brief(manager_id, conn=conn)
        if not brief:
            return {"brief": None, "rows": [], "summary": {}}
        cur_year = get_current_game_year()
        tenures = conn.execute(
            """SELECT tm.id, tm.team_id, tm.manager_id, tm.start_year, tm.end_year,
                      tm.end_reason, t.name AS tname, cn.name AS cname,
                      COALESCE(tm.contract_log, '') AS contract_log,
                      COALESCE(tm.salary_log, '') AS salary_log
               FROM team_managers tm JOIN teams t ON t.id = tm.team_id
               JOIN leagues l ON l.id = t.league_id JOIN countries cn ON cn.id = l.country_id
               WHERE tm.manager_id = ? ORDER BY tm.start_year, tm.id""",
            (manager_id,)).fetchall()
        team_rows = {}
        for tid_ in {t["team_id"] for t in tenures}:
            team_rows[tid_] = conn.execute(
                "SELECT id, manager_id, start_year, end_year FROM team_managers "
                "WHERE team_id = ?", (tid_,)).fetchall()
        rows = []
        home_nat = brief["nationality"]
        for t in tenures:
            last = t["end_year"] if t["end_year"] is not None else cur_year
            years = [y for y in range(t["start_year"], last + 1)
                     if (_pick_tenure_for_year(team_rows[t["team_id"]], y) or {"id": None})["id"]
                     == t["id"]]
            if not years:
                continue
            hist = {e["year"]: e for e in get_team_history(
                t["team_id"], year_range=(years[0], years[-1] + 1)).get("years", [])}
            is_foreign = bool(t["cname"]) and home_nat != _mgr_home_country(t["cname"])
            # [2026-10] 계약 기간 — 부임 줄에 "부임 (N년)", 재계약이 시작되는 해 줄에
            # "재계약 (N년)". 기록이 없는 예전 재임은 예전처럼 "부임"만.
            _first_n, _renew_at = _contract_notes(t["contract_log"], years[0])
            _pay = _contract_pay(t["contract_log"], t["salary_log"], years[0])
            # [2026-11-15 신민용 요청] 그 해 구단 목표 — 끝난 시즌은 감독 시장이 남긴 기록(team_season_ambition),
            # 진행 중인 올해는 지금 팀 목표(teams.club_ambition — 지난 시즌 끝에 정해진 올해 목표).
            _amb_by_year = {}
            try:
                for _ar in conn.execute(
                        "SELECT year, ambition, basis FROM team_season_ambition "
                        "WHERE team_id=? AND year BETWEEN ? AND ?",
                        (t["team_id"], years[0], years[-1])):
                    _amb_by_year[int(_ar[0])] = (_ar[1] or "", _ar[2] or "start")
            except Exception:
                pass
            if years[-1] >= cur_year and cur_year not in _amb_by_year:
                try:
                    _ar = conn.execute("SELECT club_ambition FROM teams WHERE id=?",
                                       (t["team_id"],)).fetchone()
                    _cur_amb = ((_ar[0] if _ar else "") or "").strip()
                except Exception:
                    _cur_amb = ""
                _amb_by_year[cur_year] = (_cur_amb, "live" if _cur_amb else "first")
            # [2026-11 구단 목표 2단계, 신민용 요청] 그 해 클럽 대항전 목표 — 기록 없으면 "--".
            try:
                from club import club_goals as _cg_wb
                _cont_by_year = _cg_wb.cont_goal_texts(conn, t["team_id"], years)
            except Exception:
                _cont_by_year = {}
            for y in years:
                e = hist.get(y, {})
                notes = []
                if y == years[0]:
                    notes.append(f"부임 ({_first_n}년)" if _first_n else "부임")
                elif y in _renew_at:
                    notes.append(f"재계약 ({_renew_at[y]}년)")
                if y == years[-1]:
                    if t["end_year"] is None:
                        notes.append("재임 중")
                    else:
                        notes.append(MANAGER_END_REASON_KO.get(t["end_reason"] or "",
                                                               t["end_reason"] or "종료"))
                rows.append({
                    "kind": "club", "year": y, "team_id": t["team_id"],
                    "team_name": t["tname"], "team_country": t["cname"],
                    "league": e.get("league"), "league_record": e.get("league_record"),
                    "cup": e.get("cup"), "cup_record": e.get("cup_record"),
                    # [2026-12-14 신설, 신민용 확정] 카라바오컵 — 국내컵 칸 아래에 이어 표시.
                    "carabao": e.get("carabao"), "carabao_record": e.get("carabao_record"),
                    "carabao_champion": bool(e.get("carabao_champion")),
                    "cl": e.get("cl"), "cl_record": e.get("cl_record"),
                    "cl_kind": e.get("cl_kind"),
                    # [2026-10 12번, 신민용 요청] 클럽 월드컵 — get_team_history가 이미 만드는
                    # 팀 기록(cwc / cwc_record / cwc_champion)을 그대로 싣는다.
                    "cwc": e.get("cwc"), "cwc_record": e.get("cwc_record"),
                    "cwc_champion": bool(e.get("cwc_champion")),
                    "league_champion": bool(e.get("league_champion")),
                    "cup_champion": bool(e.get("cup_champion")),
                    "cl_champion": bool(e.get("cl_champion")),
                    "note": " · ".join(notes), "is_foreign": is_foreign,
                    "contract_pay": _pay.get(y),
                    # [2026-11-15] (목표 문구, basis) — basis: start/derived/live/first. 기록 없으면 None.
                    "club_objective": _amb_by_year.get(y),
                    "club_cont_objective": _cont_by_year.get(y, "--"),   # [2026-11] 클럽 대항전 목표
                    # 이 해에 끝난 재임의 마지막 줄 — 같은 해 시즌 후 부임한 대표팀 줄보다 아래로.
                    "ended_this_year": t["end_year"] is not None and y == t["end_year"],
                })
        # 대표팀
        # [2026-10 재설계, 신민용 확정: "연도별 기록 = 그 시즌에 실제로 지휘한 곳.
        # 대표팀 감독일 때는 그 해에 다른 감독을 할 수 없고, 대표팀에서 경질되면
        # 그 해엔 경질만 뜨고 새 팀은 다음 해부터"] 클럽 줄은 이미 그 규칙
        # (_pick_tenure_for_year — 시즌 끝에 온 후임은 다음 해부터)인데 대표팀 줄만
        # "부임 연도"에 찍혀서, 같은 해에 클럽과 대표팀이 같이 뜨는 꼬임이 생겼다
        # (MG09RK 첼시/스위스, MG09EM 뮌헨/스위스 — 후자는 2001시즌 뒤 스위스에
        # 부임했다가 한 경기도 지휘하기 전에 은퇴).
        #
        # 대표팀 감독 교체는 대회가 끝날 때만 일어나고(national_manager.
        # evaluate_national_tournament), 평가 대상 대회는 전부 리그가 끝난 뒤
        # 오프시즌(46~50주차)에 열린다 — 그래서 대표팀도 클럽과 같은 뜻으로 읽는다:
        #   지휘 연도 = start_year+1 ~ end_year(진행 중이면 올해)
        #   (세계 최초 생성 때 배정된 감독만 start_year부터 — 그해를 처음부터 맡는다)
        # 줄은 대회 단위가 아니라 **지휘한 해마다 한 줄**(클럽 줄과 같은 단위)이고,
        # 그 해 이 감독이 치른 본선 대회(national_objectives)를 그 줄에 모은다.
        # 한 경기도 지휘하기 전에 끝난 재임(부임 직후 은퇴·이직 등)은 대표팀 줄을
        # 만들지 않고, 직전 클럽 줄 비고에 "시즌 후 OO 대표팀 부임 → 지휘 전 은퇴"로 붙인다.
        nat_ten, objs = [], []
        try:
            nat_ten = conn.execute(
                """SELECT n.id, n.country_id, n.start_year, n.end_year, n.end_reason,
                          c.name AS cname, COALESCE(n.contract_log, '') AS contract_log,
                          COALESCE(n.salary_log, '') AS salary_log
                   FROM national_team_managers n JOIN countries c ON c.id = n.country_id
                   WHERE n.manager_id = ? ORDER BY n.start_year, n.id""",
                (manager_id,)).fetchall()
            objs = conn.execute(
                """SELECT o.year, o.country, o.objective, o.result, t.name AS tname, t.id AS tid
                   FROM national_objectives o JOIN intl_tournaments t ON t.id = o.tournament_id
                   WHERE o.manager_id = ? ORDER BY t.year, t.id""", (manager_id,)).fetchall()
        except Exception:
            pass
        try:
            from database import get_game_start_year
            _gsy = int(get_game_start_year())
        except Exception:
            _gsy = None
        try:
            _first_ids = {r[0]: r[1] for r in conn.execute(
                "SELECT country_id, MIN(id) FROM national_team_managers GROUP BY country_id")}
        except Exception:
            _first_ids = {}
        _tours = {}
        _obj_tids = set()
        for o in objs:
            _tours.setdefault((o["country"], int(o["year"])), []).append(
                (o["tname"], o["result"] or "진행 중", o["objective"] or ""))
            _obj_tids.add(o["tid"])
        # [2026-10 신설, 신민용 리포트: "네팔 2000년 아시안컵 예선 조별리그 탈락인데
        # 감독 기록엔 '본선 대회 없음'으로 뜬다"] 위 national_objectives는 본선만
        # 다룬다(예선은 목표 대상이 아니다). 예선 결과는 국가 검색과 같은 함수
        # (get_country_tournament_results)에서 가져와 그 해 줄에 같이 넣는다 —
        # 목표는 없으므로 결과만. 그 해 감독이 누구였는지는 줄을 만드는 쪽(지휘
        # 연도 규칙)이 이미 정했으므로 여기선 나라·연도만 맞추면 된다.
        _QUAL_KINDS = ("wc_qual", "cont_qual")
        # [2026-10 신민용 리포트: "터크스 케이커스 제도 감독이 친선전 나머지를 하는데
        # 대회 없음으로 뜬다"] 랭킹 평가전(친선전 — power_eval / 나머지 밴드
        # power_eval_extra)도 그 해 줄에 넣는다. 목표가 없으므로 결과만.
        _FRIENDLY_KINDS = ("power_eval", "power_eval_extra")
        _MEDAL_STRIP = {"🥇 우승": "우승", "🥈 준우승": "준우승", "🥉 3위": "3위"}
        _QUAL_PASS_STRIP = {"🎫 본선 진출": "본선 진출"}
        _qual_cache = {}

        def _quals_for(cn_, y_):
            if cn_ not in _qual_cache:
                try:
                    _qual_cache[cn_] = [x for x in get_country_tournament_results(cn_)
                                        if (x.get("kind") or "") in _QUAL_KINDS + _FRIENDLY_KINDS
                                        and x.get("id") not in _obj_tids]
                except Exception:
                    _qual_cache[cn_] = []
            # [2026-10] 본선에 나간 해는 본선 결과만 보여주면 된다 — 통과한 예선은
            # 빼고, 예선에서 떨어진 경우에만 그 예선 결과를 남긴다(예선과 본선은
            # 같은 해에 치러진다).
            # [2026-10 버그수정] 단, 네이션스 예선(짝수 해)은 본선이 다음 해라 같은 해 줄에
            # 본선이 없다 — 통과해도 빼지 않고 "본선 진출"로 남긴다(빼면 그 해가 "대회 없음"이 된다).
            from constants import is_nations_qual_year as _nq_year
            _qs = [(x.get("name") or "예선",
                    _QUAL_PASS_STRIP.get(x.get("result") or "", x.get("result") or "-"), "")
                   for x in _qual_cache[cn_] if int(x.get("year") or 0) == y_
                   and (x.get("kind") or "") in _QUAL_KINDS
                   and ("본선 진출" not in (x.get("result") or "")
                        or ((x.get("kind") or "") == "cont_qual" and _nq_year(y_)))]
            _fr = [(x.get("name") or "랭킹 평가전",
                    _MEDAL_STRIP.get(x.get("result") or "", x.get("result") or "-"), "")
                   for x in _qual_cache[cn_] if int(x.get("year") or 0) == y_
                   and (x.get("kind") or "") in _FRIENDLY_KINDS]
            return _qs + _fr
        _used = set()
        _uncoached = {}     # 부임 연도 → (나라, 종료 문구): 지휘 전에 끝난 재임
        for n in nat_ten:
            _initial = (_first_ids.get(n["country_id"]) == n["id"]
                        and _gsy is not None and n["start_year"] == _gsy)
            # [2026-10 신민용 리포트: "2013년 대표팀 줄이 '연봉 기록 없음'이고 클럽 줄 아래에 뜬다"]
            # 시즌 후(같은 해 오프시즌) 부임했어도 그 해 열린 본선을 이 감독이 지휘했으면
            # (national_objectives에 이 감독·나라·부임 연도 기록이 있으면) 부임 연도부터 지휘 연도다.
            # 이때 부임 연도 줄에는 이 감독의 본선만 싣는다 — 그 해 예선·평가전은 부임 전에
            # 치렀을 수 있어 예전처럼 전임 감독의 마지막 줄에 남긴다.
            _coached_first = (not _initial) and (n["cname"], n["start_year"]) in _tours
            _first = n["start_year"] if (_initial or _coached_first) else n["start_year"] + 1
            _last = n["end_year"] if n["end_year"] is not None else cur_year
            _end_txt = ("재임 중" if n["end_year"] is None else
                        MANAGER_END_REASON_KO.get(n["end_reason"] or "", n["end_reason"] or "종료"))
            if _first > _last:
                _uncoached[n["start_year"]] = (n["cname"], _end_txt)
                continue
            # 대표팀 재계약은 대회 평가 직후 — 그 해 안에 서명되므로 다음 해부터 적용.
            _first_n, _renew_at = _contract_notes(n["contract_log"], _first)
            _pay = _contract_pay(n["contract_log"], n["salary_log"], _first)
            for y in range(_first, _last + 1):
                _notes = []
                if y == _first:
                    _notes.append(f"부임 ({_first_n}년)" if _first_n else "부임")
                elif y in _renew_at:
                    _notes.append(f"재계약 ({_renew_at[y]}년)")
                if y == _last:
                    _notes.append(_end_txt)
                _t = (([] if (_coached_first and y == n["start_year"])
                       else _quals_for(n["cname"], y)) + _tours.get((n["cname"], y), []))
                _used.add((n["cname"], y))
                rows.append({
                    "kind": "nation", "year": y, "country": n["cname"],
                    "tournaments": _t,
                    "pending": not _t,
                    "note": " · ".join(_notes),
                    "is_foreign": home_nat != _mgr_home_country(n["cname"]),
                    "contract_pay": _pay.get(y),
                    # [2026-10 버그수정, 신민용 리포트: "아르헨티나 계약 만료 뒤 세네갈을 맡았는데
                    # 2013 두 줄이 반대로 나온다"] 클럽 줄만 있던 "그 해 끝난 재임" 표시를 대표팀
                    # 줄에도 — 같은 해 대표팀→대표팀 이동이면 끝난 쪽이 아래(시간상 먼저)로 간다.
                    "ended_this_year": n["end_year"] is not None and y == n["end_year"],
                })
        # [2026-10 U-23 올림픽 2단계] U-23 대표팀 재임 — 성인 대표팀 줄과 같은 규칙(지휘한 해마다 한 줄,
        # 시즌 끝(연말)에 부임하면 다음 해부터)으로 따로 줄을 만든다(kind="u23"). 예외: 처음 켰을 때
        # 올림픽 해 대회 전에 심은 감독(첫 계약이 그 해까지)은 그 해부터 지휘한다.
        rows += _manager_u23_rows(conn, manager_id, home_nat, cur_year)
        # [2026-12 수석코치, 신민용 요청: "감독이 되면 기록에 어디 수석코치였는지도 표시"] 수석 시절 줄.
        rows += _manager_assistant_rows(conn, manager_id, home_nat, cur_year)
        rows += _manager_youth_rows(conn, manager_id, home_nat, cur_year)   # [2026-12-18] 유스 감독 시절 줄
        # 재임 기록과 연도가 안 맞는 대회(정상 흐름에선 없음)도 버리지 않고 그 해 줄로.
        for (cn_, y_), _t in _tours.items():
            if (cn_, y_) in _used:
                continue
            rows.append({"kind": "nation", "year": y_, "country": cn_, "tournaments": _t,
                         "pending": False, "note": "",
                         "is_foreign": home_nat != _mgr_home_country(cn_)})
        # 클럽 줄 "대표팀 이동" → 행선지(+ 지휘 전에 끝났으면 그 결말까지)
        for r in rows:
            if r["kind"] != "club" or "대표팀 이동" not in (r.get("note") or ""):
                continue
            _dest = next((n["cname"] for n in nat_ten if n["start_year"] == r["year"]), None)
            if not _dest:
                continue
            _txt = f"시즌 후 {_dest} 대표팀 이동"
            if r["year"] in _uncoached:
                _txt = f"시즌 후 {_dest} 대표팀 부임 → 지휘 전 {_uncoached[r['year']][1]}"
            r["note"] = r["note"].replace("대표팀 이동", _txt)
        # 같은 해면 클럽 줄 먼저, 대표팀 줄 다음(신민용 예시 순서). 다만 그 해에 끝난 클럽 재임의
        # 마지막 줄은 맨 아래 — 같은 해 대표팀·U-23 줄은 시즌 후 부임이라 시간상 더 나중이다
        # (목록은 연도 내림차순 = 최근이 위).
        # [2026-10 버그수정] "그 해 끝난 재임"은 클럽만이 아니라 대표팀·U-23 줄도 맨 아래 —
        # 같은 해 대표팀 계약 만료 → 다른 대표팀 부임이면 새 대표팀 줄이 위(시간상 나중)다.
        rows.sort(key=lambda r: (-r["year"],
                                 3 if r.get("ended_this_year")
                                 else {"club": 0, "nation": 1}.get(r["kind"], 2)))
        # [2026-10 신민용 요청: "연도를 누르면 그 당시 전술과 주로 쓴 포메이션"]
        # 클럽 줄마다 그 해 그 팀의 포메이션 — 시즌 스냅샷(hist.team_season_lineup,
        # 은퇴·감독 교체보다 먼저 찍힘 = 그 해 감독의 포메이션) → 상반기 스냅샷 →
        # 진행 중인 올해는 지금 팀 포메이션. 대표팀은 포메이션 기록이 없다.
        _cy = get_current_game_year()
        for r in rows:
            r["formation"] = ""
            if r["kind"] in ("assistant", "youth"):      # [2026-12] 수석·유스 감독 시절 — 1군 포메이션 아님
                r["formations"] = []
                continue
            if r["kind"] != "club":
                # 대표팀 — 그 해 이 나라가 치른 대회(예선 포함)마다 포메이션.
                r["formations"] = []
                try:
                    for _t in conn.execute(
                            """SELECT DISTINCT t.id, t.name, t.kind FROM intl_tournaments t
                               JOIN intl_squad s ON s.tournament_id = t.id
                               WHERE s.country = ? AND t.year = ? ORDER BY t.id""",
                            (r["country"], r["year"])):
                        # [2026-10] 성인 대표팀 줄엔 올림픽 대회를, U-23 줄엔 올림픽 외 대회를 넣지 않는다.
                        if (_t[2] in ("oly_qual", "olympic")) != (r["kind"] == "u23"):
                            continue
                        _f = get_intl_formation(_t[0], r["country"], conn)
                        if _f:
                            r["formations"].append((_t[1], _f))
                except Exception:
                    pass
                continue
            for _tbl in ("hist.team_season_lineup", "hist.team_season_lineup_half"):
                try:
                    _fr = conn.execute(f"SELECT formation FROM {_tbl} WHERE team_id=? AND year=?",
                                       (r["team_id"], r["year"])).fetchone()
                except Exception:
                    _fr = None
                if _fr and _fr[0]:
                    r["formation"] = _fr[0]
                    break
            if not r["formation"] and r["year"] >= _cy:
                _fr = conn.execute("SELECT formation FROM teams WHERE id=?",
                                   (r["team_id"],)).fetchone()
                if _fr and _fr[0]:
                    r["formation"] = _fr[0]
                    r["formation_live"] = True
        club_rows = [r for r in rows if r["kind"] == "club"]
        # 지금 맡은 곳(복사 텍스트 머리말용) — search_managers의 job_text와 같은 기준.
        # [2026-10] 상세 위쪽 표(소속팀 | 소속팀 국가)도 같이 — _manager_current_job.
        brief.update(_manager_current_job(conn, manager_id, brief.get("retired")))
        if brief.get("status") in COACH_STATUSES:
            # [2026-12-16] 지금 신분이 수석코치면 능력 = 코치 능력(감독 능력은 감독이 되기 전까지 숨김) — 명단 팝업과 같다.
            _ab = _assistant_brief(conn, manager_id, None, None, None, "club") or {}
            brief.pop("potential", None)
            brief.update(role="assistant", ability=_ab.get("ability") or 0,
                         is_explayer=bool(brief.get("from_player_id")),
                         coach_kind="youth" if brief.get("status") in YOUTH_STATUSES else "assistant")
        _asst_rows = [r for r in rows if r["kind"] == "assistant"]
        _youth_rows = [r for r in rows if r["kind"] == "youth"]
        summary = {
            "assistant_seasons": len({r["year"] for r in _asst_rows}),   # [2026-12-16] 수석코치로 일한 해 · 자리 수
            "assistant_places": len({(r["asst_kind"], r["team_id"], r["country"]) for r in _asst_rows}),
            "youth_seasons": len({r["year"] for r in _youth_rows}),        # [2026-12-18] 유스 감독으로 일한 해 · 구단 수
            "youth_places": len({r["team_id"] for r in _youth_rows}),
            "seasons": len(club_rows),
            "clubs": len({r["team_id"] for r in club_rows}),
            "league_titles": sum(1 for r in club_rows if r["league_champion"]),
            "cup_titles": sum(1 for r in club_rows if r["cup_champion"]),
            "cl_titles": sum(1 for r in club_rows if r["cl_champion"]),
            "cwc_titles": sum(1 for r in club_rows if r.get("cwc_champion")),   # [12번]
            "carabao_titles": sum(1 for r in club_rows if r.get("carabao_champion")),   # [2026-12-14] 카라바오컵
            # 본선만 센다(예선 줄은 목표가 비어 있다)
            "nation_tournaments": sum(1 for r in rows if r["kind"] == "nation"
                                      for _t in (r.get("tournaments") or []) if _t[2]),
            "nation_seasons": sum(1 for r in rows if r["kind"] == "nation"),
            "u23_seasons": sum(1 for r in rows if r["kind"] == "u23"),   # [2026-10] U-23 대표팀
            # [2026-10 신민용 요청] 승격·강등 횟수 — 리그 칸(get_team_history)의
            # "[○○(N부)로 승격/강등]" 표기를 그대로 센다(표 색과 같은 기준).
            "promotions": sum(1 for r in club_rows if "로 승격]" in (r.get("league") or "")),
            "relegations": sum(1 for r in club_rows if "로 강등]" in (r.get("league") or "")),
        }
        return {"brief": brief, "rows": rows, "summary": summary}
    finally:
        conn.close()


def get_world_population_stats(conn=None):
    """[2026-10 신설, 신민용 요청] 세계축구기록실 맨 위 가운데 인구 표시.
    players : 전체 = 현역 + 유스 + 은퇴. 현역 = 성인 팀(B·C 포함, 복무 중 포함) + 내 선수, 유스 = U-18·U-21,
              은퇴 = ai_players_retired(유스만 하고 나간 선수 제외).
    managers: 전체 = 현직(클럽·대표팀) + 무직 + 은퇴(retired=1).
    population: 선수 전체 + 감독 전체 − 선수 출신 감독(from_player_id가 실제 선수 기록과
              이어진 감독 — 같은 사람이라 한 번만 센다).
    COUNT 몇 번뿐이라 가볍다(시즌 진행이 끝날 때마다 다시 부른다)."""
    _own = conn is None
    conn = conn or get_conn()
    try:
        q = lambda sql: (conn.execute(sql).fetchone() or [0])[0] or 0
        p_active = q("SELECT COUNT(*) FROM ai_players")
        try:
            p_active += q("SELECT COUNT(*) FROM my_player")
        except Exception:
            pass
        try:
            p_retired = q("SELECT COUNT(*) FROM ai_players_retired")
        except Exception:
            p_retired = 0
        m_total = m_active = m_free = m_retired = overlap = 0
        a_total = a_active = a_free = a_retired = 0
        try:
            # [2026-12 수석코치 1단계] 감독 수에서 수석코치(같은 managers 표의 사람)는 뺀다 — 따로 센다.
            r = conn.execute(
                """SELECT COUNT(*),
                          SUM(CASE WHEN COALESCE(retired,0)=1 THEN 1 ELSE 0 END),
                          SUM(CASE WHEN COALESCE(retired,0)=0 AND status='free' THEN 1 ELSE 0 END)
                   FROM managers
                   WHERE COALESCE(status,'') NOT IN ('assistant','asst_free','asst_retired')""").fetchone()
            # [2026-12-18 신민용 요청] 유스 감독은 위 감독 수에 같이 센다(무직 유스 감독 = 무직, 은퇴 = 은퇴).
            m_total, m_retired, m_free = (r[0] or 0), (r[1] or 0), (r[2] or 0)
            m_active = m_total - m_retired - m_free
            try:
                ry = conn.execute(
                    """SELECT SUM(status='youth'), SUM(status='youth_free'), SUM(status='youth_retired')
                       FROM managers WHERE status IN ('youth','youth_free','youth_retired')""").fetchone()
                y_active, y_free, y_retired = (ry[0] or 0), (ry[1] or 0), (ry[2] or 0)
            except Exception:
                y_active = y_free = y_retired = 0
            ra = conn.execute(
                """SELECT SUM(status='assistant'), SUM(status='asst_free'), SUM(status='asst_retired')
                   FROM managers WHERE status IN ('assistant','asst_free','asst_retired')""").fetchone()
            a_active, a_free, a_retired = (ra[0] or 0), (ra[1] or 0), (ra[2] or 0)
            a_total = a_active + a_free + a_retired
            overlap = q("""SELECT COUNT(*) FROM managers m WHERE m.from_player_id IS NOT NULL
                           AND (EXISTS (SELECT 1 FROM ai_players_retired r WHERE r.id = m.from_player_id)
                                OR EXISTS (SELECT 1 FROM ai_players a WHERE a.id = m.from_player_id))""")
        except Exception:
            pass        # 감독 표가 없는 구세이브
        # [2026-11-22 1단계] 가상 유스는 세계 총수(현역)에 포함, 따로도 센다(1군·리그 등록 수에는 원래 안 들어감)
        try:
            from youth import virtual_youth as _vy
            _vv = sorted(_vy.vids(conn))
            p_virtual = q(f"SELECT COUNT(*) FROM ai_players WHERE team_id IN ({','.join(str(int(x)) for x in _vv)})") if _vv else 0
        except Exception:
            p_virtual = 0
        # [2026-12-25 신민용 요청: "현역 + 유스 + 은퇴"] 유스 = 가상 유스(U-18·U-21) 소속(내 선수 포함), B·C팀은 현역
        try:
            p_virtual += q("SELECT COUNT(*) FROM my_player WHERE COALESCE(vy_team_id,0)>0")
        except Exception:
            pass
        p_active -= p_virtual
        try:
            p_retired -= len(_vy.youth_only_retired(conn)[1])
        except Exception:
            pass
        return {
            "players_total": p_active + p_virtual + p_retired, "players_active": p_active,
            "players_retired": p_retired, "players_virtual_youth": p_virtual,
            "managers_total": m_total, "managers_active": m_active,
            "managers_free": m_free, "managers_retired": m_retired,
            "youth_coaches_active": y_active, "youth_coaches_free": y_free,   # [2026-12-18] 감독 수에 포함된 유스 감독
            "youth_coaches_retired": y_retired,
            "player_managers": overlap,
            "assistants_total": a_total, "assistants_active": a_active,
            "assistants_free": a_free, "assistants_retired": a_retired,
            "population": p_active + p_virtual + p_retired + m_total + a_total - overlap,
        }
    finally:
        if _own:
            conn.close()


# [2026-10-31 신설, 신민용 요청: "포메이션 4-3-1-2 글 우측에 GK 몇 명, DF 전체 몇 명·세부 몇 명, MF 전체·세부,
# FW 전체·세부를 표시 — 각 팀 그 해 상반기·하반기마다 다르게"] 그 반기 명단(주전+후보) 당시 포지션 집계
# ([2026-11] 등록 포지션 → 당시 포지션: 주전 = 배치 칸, 후보 = 팀이 요구한 자리).
# 줄 구분은 명단 정렬·판매 보호와 같은 formation_logic._pos_category(GK/DEF/MID/ATK — LW·RW는 FW 줄).
_LINEUP_BREAKDOWN_ORDER = {"GK": ("GK",), "DF": ("CB", "LB", "RB", "LWB", "RWB"),
                           "MF": ("CDM", "CM", "CAM", "LM", "RM"), "FW": ("LW", "RW", "ST", "CF")}


def get_lineup_position_breakdown(starters, bench):
    """get_team_season_lineup의 starters/bench → {"GK": (총원, [(포지션, 인원), ...]), "DF": …, "MF": …, "FW": …}.
    [2026-11 변경, 신민용 요청: "주포로 세는 게 아니라 당시 포지션으로"] 주전은 그 해 배치된 칸(slot — 피치에
    보이는 자리), 후보는 그 해 팀이 요구한 포지션(get_team_season_lineup이 채운 position — 부포로 쓰였으면
    부포)으로 센다. 주전 칸이 비어 있는 옛 기록만 예전처럼 선수 id로 등록 포지션을 찾는다(현역 ai_players →
    은퇴 ai_players_retired 순, 내 선수(-1)는 my_player). 공석(id 없음)은 세지 않는다."""
    import collections
    from squad.formation_logic import _pos_category
    pos_by_id = {}
    need = []
    for b in bench or []:
        if b.get("id") is None:
            continue
        if b.get("position"):
            pos_by_id[b["id"]] = b["position"]
        else:
            need.append(b["id"])
    for s in starters or []:
        if s.get("id") is None:
            continue
        if s.get("slot"):
            pos_by_id[s["id"]] = s["slot"]
        elif s["id"] not in pos_by_id:
            need.append(s["id"])
    if need:
        conn = get_conn()
        try:
            ai = [i for i in set(need) if isinstance(i, int) and i >= 0]
            for tbl in ("ai_players", "ai_players_retired"):
                rest = [i for i in ai if i not in pos_by_id]
                for k in range(0, len(rest), 500):
                    part = rest[k:k + 500]
                    for r in conn.execute(f"SELECT id, position FROM {tbl} WHERE id IN ({','.join('?' * len(part))})",
                                          part).fetchall():
                        pos_by_id[r[0]] = r[1] or ""
            if MY_PLAYER_ID in need:
                r = conn.execute("SELECT position FROM my_player WHERE id=1").fetchone()
                if r:
                    pos_by_id[MY_PLAYER_ID] = r[0] or ""
        finally:
            conn.close()
    ids = [s["id"] for s in (starters or []) if s.get("id") is not None]
    ids += [b["id"] for b in (bench or []) if b.get("id") is not None]
    cnt = collections.Counter(pos_by_id.get(i, "") for i in dict.fromkeys(ids))
    grp_of = {"GK": "GK", "DEF": "DF", "MID": "MF", "ATK": "FW"}
    out = {g: [0, collections.Counter()] for g in ("GK", "DF", "MF", "FW")}
    for p, n in cnt.items():
        if not p:
            continue
        g = grp_of.get(_pos_category(p), "FW")
        out[g][0] += n
        out[g][1][p] += n
    res = {}
    for g, (tot, c) in out.items():
        order = _LINEUP_BREAKDOWN_ORDER[g]
        detail = [(p, c[p]) for p in order if c.get(p)] + sorted((p, n) for p, n in c.items() if p not in order)
        res[g] = (tot, detail)
    return res


def format_lineup_position_breakdown(bd):
    """"GK 3 · DF 9 (CB 5·LB 2·RB 2) · MF 7 (CDM 2·CM 4·CAM 1) · FW 7 (LW 2·RW 2·ST 3)" — GK는 세부 없이 총원만."""
    parts = []
    for g in ("GK", "DF", "MF", "FW"):
        tot, detail = bd.get(g, (0, []))
        if g == "GK" or not detail:
            parts.append(f"{g} {tot}")
        else:
            parts.append(f"{g} {tot} (" + "·".join(f"{p} {n}" for p, n in detail) + ")")
    return " · ".join(parts)


def get_team_season_lineup(team_id: int, year: int, half: bool = False):
    """[2026-08 신설, 신민용 요청: "팀 검색에서 연도를 클릭하면 그 해
    이 팀의 포메이션(이름만, OVR은 필요없음)이 떠야 한다"]
    ai_lifecycle._snapshot_season_positions가 매 시즌 전환마다 팀별로
    저장해둔 hist.team_season_lineup(슬롯별 player_id, 실제 포메이션
    화면과 같은 로직으로 계산됨)을 읽어, 화면에 바로 뿌릴 수 있게
    이름까지 붙여서 반환한다.

    [2026-09 확장, 신민용 요청: "시즌 중 이적한 경우 상반기엔 있었지만
    하반기엔 없는 선수가 포메이션에서 아예 안 보인다 — 상반기/하반기를
    버튼으로 나눠서 보여달라"] half=True면 hist.team_season_lineup_half
    (ai_lifecycle._snapshot_team_lineup_half가 겨울 이적시장 직전에 찍는
    "상반기까지" 스냅샷)를 대신 읽는다. half=False(기본값)는 기존과
    완전히 동일하게 team_season_lineup("그 해를 마무리한(하반기)" 팀
    기준, database.py 스키마 주석 참고)을 읽는다 — 기존 호출부는 아무것도
    안 바꿔도 그대로 동작한다.

    [한계] 이 기능이 신설된 시점 이후에 처음 맞는 시즌 전환부터 쌓인다
    — 그 이전 과거 시즌(예: 2000~2003년처럼 이미 지나간 시즌)은 그 해
    이 팀 로스터가 누구였는지 자체를 지금 있는 어떤 데이터로도 재구성할
    방법이 없어 기록이 없다(ai_player_position_history와 동일한 한계).
    그런 연도는 starters가 빈 리스트로 온다 — 호출부가 "기록 없음"으로
    처리한다. half=True는 여기에 더해 _snapshot_team_lineup_half 신설
    이전 시즌도 같은 이유로 비어 있다(team_season_lineup보다 늦게
    생긴 기능이라 공백 구간이 좀 더 길 수 있다).

    [2026-09 확장, 신민용 요청: "외국인 용병들은 겉부분을 #FF7F00으로
    강조해줘 — 그 당시 기준이니, 이 선수가 나중에 자국으로 돌아가도
    (예: 2002년 한국에서 뛰던 브라질 선수가 2004년 브라질로 복귀) 2002년
    한국 팀 기록에서는 그대로 강조가 남아야 한다"] starters/bench 각
    원소에 "is_foreign"(bool)을 추가한다 — team_id(이 함수가 그리는
    "그 해 그 팀")의 국가와 선수 국적(ai_players/ai_players_retired.
    nationality, 은퇴해도 안 바뀌는 고정 필드)을 비교하므로, 선수의
    현재 소속팀이 어디든 항상 "그 시절 기준"으로 정확하다."""
    from constants import ai_player_code
    from database import get_ai_player_custom_names

    _table = "hist.team_season_lineup_half" if half else "hist.team_season_lineup"
    conn = get_conn()
    row = conn.execute(
        f"SELECT formation, slots_json, bench_json FROM {_table} "
        "WHERE team_id=? AND year=?", (team_id, year)).fetchone()

    _live = False
    if not row:
        # [2026-09 신설, 신민용 리포트: "2001년 1주차처럼 막 시작한 해는
        # 팀 검색에 리그/국내컵 이름은 뜨는데 선수는 하나도 안 보인다 —
        # 이건 시즌 시작 전에 로스터를 미리 보기 위한 기능 아니냐"]
        # 스냅샷(ai_lifecycle._snapshot_season_positions/
        # _snapshot_team_lineup_half)은 그 해 중반(28주차)/끝(연도전환)에만
        # 찍히므로, 방금 시작해 아직 그 시점에 도달 못한 "진행 중인 올해"는
        # 이 함수가 늘 빈 값을 돌려줬다 — 호출부는 그걸 "이 기능이 생기기
        # 전 과거 시즌이라 소급 조회가 안 된다"는, 사실과 정반대(과거가
        # 아니라 오히려 미래/현재라서 없는 것)인 안내로 보여주고 있었다.
        # year가 지금 한창 진행 중인 게임 연도라면, 스냅샷이 없다고 그냥
        # 포기하는 대신 팀의 "지금 이 순간" 실제 로스터로 같은 모양의
        # 포메이션을 즉석에서 구성해 보여준다(ai_lifecycle의 스냅샷 생성과
        # 동일한 _greedy_fill_slots 배정 로직 재사용) — half(상반기/하반기)
        # 구분은 아직 존재하지 않는 시즌이라 의미가 없으므로 어느 쪽을
        # 눌러도 이 라이브 뷰로 통일한다. live=True를 같이 돌려줘서 호출부가
        # "지금 로스터 기준(시즌 진행 중)" 안내문을 따로 띄울 수 있게 한다.
        cur_year_row = conn.execute(
            "SELECT current_year FROM season_state WHERE id=1").fetchone()
        cur_year = cur_year_row["current_year"] if cur_year_row else None
        if cur_year is None or year < cur_year:
            conn.close()
            return {"formation": "", "starters": [], "bench": []}
        _live = True

    if _live:
        from squad.formation_logic import _greedy_fill_slots
        from constants import FORMATION_SLOTS
        _trow = conn.execute("SELECT formation FROM teams WHERE id=?", (team_id,)).fetchone()
        formation_name = (_trow["formation"] if _trow and _trow["formation"] else "4-4-2")
        if formation_name not in FORMATION_SLOTS:
            formation_name = "4-4-2"
        slot_names = FORMATION_SLOTS[formation_name]
        squad_rows = conn.execute(
            "SELECT id, position, ovr, foot, sub_role FROM ai_players WHERE team_id=?",
            (team_id,)).fetchall()
        candidates = [{"id": r["id"], "position": r["position"] or "CM", "ovr": r["ovr"] or 0}
                      for r in squad_rows]
        _me_row = conn.execute(
            "SELECT current_team_id, position, ovr, foot, sub_role FROM my_player WHERE id=1"
        ).fetchone()
        _me_in = bool(_me_row and _me_row["current_team_id"] == team_id)
        if _me_in:
            candidates.append({"id": MY_PLAYER_ID, "position": _me_row["position"] or "CM",
                                "ovr": _me_row["ovr"] or 0})
        # [⑦-c] 통일 스위치가 켜졌으면 경기 전력과 같은 최적 배치(주발 포함) — 꺼져 있으면 예전 그리디.
        from constants import LINEUP_UNIFY_ENABLED as _lu_on
        if _lu_on:
            for _cd, _src in zip(candidates, list(squad_rows) + ([_me_row] if _me_in else [])):
                _cd["foot"] = _src["foot"] or ""
                _cd["sub_role"] = _src["sub_role"] or ""
        from squad.team_plan import club_fill_slots
        placed = club_fill_slots(candidates, slot_names)
        started_ids = {pl["id"] for pl in placed if pl is not None}
        slots = [{"slot": slot_names[i], "id": (pl["id"] if pl else None)}
                 for i, pl in enumerate(placed)]
        bench_slots = [{"id": p["id"], "position": p["position"]}
                       for p in sorted((p for p in candidates if p["id"] not in started_ids),
                                       key=lambda p: -(p["ovr"] or 0))]
        _formation_out = formation_name
    else:
        from records import lineup_pack as _lup   # [2026-12-25] 압축본·원문 모두 읽는다
        slots = _lup.loads(row["slots_json"], team_id, year, "slots_json", half)
        # [2026-08 신설, 신민용 리포트: "팀도 주전 후보가 있는데 왜 안떠?"]
        # ai_lifecycle._snapshot_season_positions가 이제 bench_json도 같이
        # 저장해둔다 — 기존 세이브라 이 컬럼이 비어있는(과거 스냅샷) 행은
        # '[]'로 남아 bench가 그냥 빈 리스트로 온다(starters와 동일한 한계).
        bench_slots = _lup.loads(row["bench_json"], team_id, year, "bench_json", half)
        _formation_out = row["formation"] or ""
    ids = [s["id"] for s in slots if s.get("id") is not None]
    ids += [b["id"] for b in bench_slots if b.get("id") is not None]
    # [2026-09 버그수정, 신민용 리포트: "팀 검색에서 연도를 누르면 내 팀이
    # 뜨는데 거기 플레이어가 들어가 있으면 플레이어가 떠야 하는데 안 뜬다"]
    # ai_lifecycle._snapshot_season_positions가 이제 내 선수도 이 스냅샷에
    # MY_PLAYER_ID(-1)로 같이 담는다 — 아래 존재 확인 쿼리는 ai_players/
    # ai_players_retired만 보므로, 그 예약 id를 그대로 넘기면 "그런 선수
    # 없음"으로 걸러져 화면에서 다시 사라진다. AI id(0 이상)만 조회에
    # 넘기고, 내 선수는 my_player에서 따로 확인한다.
    ai_ids = [i for i in ids if isinstance(i, int) and i >= 0]
    has_me = MY_PLAYER_ID in ids
    # [2026-09 신설, 신민용 요청: "팀 검색 포메이션에서 외국인 용병은
    # 겉부분을 #FF7F00으로 강조해달라 — 그 당시 기준이니, 나중에 이
    # 선수가 자국으로 돌아가도 '그 해 그 팀' 기록엔 그대로 강조가 남아야
    # 한다"] team_id는 이 함수가 그리는 "그 해 그 팀"을 그대로 가리키는
    # 파라미터이지 선수의 현재 소속팀이 아니므로, 이 팀의 국가 하나만
    # 구해서 그 팀 로스터 전원(과거 이 팀에 있었던 선수 포함)에게 동일
    # 기준으로 비교하면 저절로 "그 당시 기준"이 된다 — 선수의 현재
    # team_id를 다시 조회해서 비교하는 식으로 짜면 안 된다(그러면 나중에
    # 자국으로 돌아간 선수는 과거 기록에서도 강조가 사라지는 정확히 그
    # 버그가 난다).
    _team_country_row = conn.execute(
        """SELECT cn.name AS country FROM teams t
           JOIN leagues l ON t.league_id = l.id
           JOIN countries cn ON l.country_id = cn.id
           WHERE t.id=?""", (team_id,)).fetchone()
    team_country = _team_country_row["country"] if _team_country_row else ""
    # [2026-10 버그수정, 신민용 리포트: "군대 보면 선수들이 다 외국인으로 표시된다 — 군대는
    # 포메이션이든 팀 검색이든 다 자국 선수"] 군팀 리그의 나라는 가상 국가 "군대"라 국적(대한민국)과
    # 늘 달랐다. 감독 국적 판정과 같은 규칙으로 "군대"를 대한민국으로 바꿔서 비교한다.
    try:
        from military_service import manager_nationality_for as _home_of
        team_country = _home_of(team_country)
    except Exception:
        pass
    # [버그수정, 신민용 리포트: "선수 이름이 내가 지은 것도 아닌데 왜
    # 저렇게(실제 축구선수 이름처럼) 뜨냐 — AI06H7 이런 코드로 떠야
    # 한다"] ai_players.name(내부용 원본 이름)을 커스텀 이름 다음
    # 폴백으로 잘못 썼다 — 이 게임의 확립된 규칙(formation_widget.py/
    # world_browser_window._show_player_detail 등 전체 화면 공통)은
    # "커스텀 이름 → 없으면 AI 코드"이고 ai_players.name은 애초에 화면에
    # 노출하지 않는다. 여기서는 그 컬럼을 "이 id가 실제로 존재하는지"
    # 확인하는 용도로만 쓰고(은퇴 등으로 사라진 선수는 표시에서 제외),
    # 표시 이름 자체엔 절대 쓰지 않는다.
    known_ids = set()
    nat_by_id = {}
    my_name = ""
    my_is_foreign = False
    if has_me:
        _me = conn.execute(
            "SELECT name, nationality, nationality2, nationality3, nationality4 "
            "FROM my_player WHERE id=1").fetchone()
        if _me:
            known_ids.add(MY_PLAYER_ID)
            my_name = _me["name"] or "나"
            # [2026-09 신설] 나는 귀화 등으로 최대 4개 국적을 가질 수
            # 있다(my_player.nationality~4) — 그 중 하나라도 이 팀의
            # 나라와 같으면 자국 선수로 취급한다.
            _my_nats = {(_me[k] or "") for k in
                        ("nationality", "nationality2", "nationality3", "nationality4")}
            _my_nats.discard("")
            my_is_foreign = bool(team_country) and bool(_my_nats) and team_country not in _my_nats
    if ai_ids:
        ids = ai_ids
        placeholders = ",".join("?" * len(ids))
        # 은퇴한 선수도 있을 수 있으므로 ai_players 먼저, 없으면
        # ai_players_retired에서 존재 확인(get_ai_player_career_history 등
        # 다른 곳과 동일한 관례) — 이름 값 자체는 안 쓴다. 국적(nationality)은
        # 같은 쿼리에서 같이 뽑아둔다(선수 은퇴/이적 여부와 무관하게 국적
        # 자체는 안 바뀌는 고정 필드).
        for r in conn.execute(
                f"SELECT id, nationality FROM ai_players WHERE id IN ({placeholders})",
                ids).fetchall():
            known_ids.add(r["id"])
            nat_by_id[r["id"]] = r["nationality"] or ""
        _missing = [i for i in ids if i not in known_ids]
        if _missing:
            placeholders2 = ",".join("?" * len(_missing))
            for r in conn.execute(
                    f"SELECT id, nationality FROM ai_players_retired WHERE id IN ({placeholders2})",
                    _missing).fetchall():
                known_ids.add(r["id"])
                nat_by_id[r["id"]] = r["nationality"] or ""
    conn.close()

    def _is_foreign(pid):
        if pid == MY_PLAYER_ID:
            return my_is_foreign
        nat = nat_by_id.get(pid, "")
        return bool(team_country) and bool(nat) and nat != team_country

    custom_names = get_ai_player_custom_names(ai_ids) if ai_ids else {}
    starters = []
    for s in slots:
        pid = s.get("id")
        if pid is None:
            starters.append({"slot": s.get("slot", ""), "id": None, "display_name": "(공석)",
                              "is_foreign": False})
            continue
        if pid not in known_ids:
            # 스냅샷 당시엔 있었지만 지금은 어디에도(현역/은퇴 아카이브)
            # 남아있지 않은 극단적 예외 — 조용히 "선수 없음"으로 표시.
            starters.append({"slot": s.get("slot", ""), "id": None, "display_name": "(선수 없음)",
                              "is_foreign": False})
            continue
        display_name = (my_name if pid == MY_PLAYER_ID
                        else (custom_names.get(pid) or ai_player_code(pid)))
        starters.append({"slot": s.get("slot", ""), "id": pid, "display_name": display_name,
                          "is_foreign": _is_foreign(pid), "nationality": nat_by_id.get(pid, "")})

    bench = []
    for b in bench_slots:
        pid = b.get("id")
        if pid is None or pid not in known_ids:
            continue
        display_name = (my_name if pid == MY_PLAYER_ID
                        else (custom_names.get(pid) or ai_player_code(pid)))
        bench.append({"position": b.get("position", ""), "id": pid, "display_name": display_name,
                       "is_foreign": _is_foreign(pid), "nationality": nat_by_id.get(pid, "")})

    # [2026-11 신설, 신민용 요청: "후보도 주전처럼 팀에서 쓰이는 포지션(당시)으로 — 주포 LB·부포 CB인데 팀이 CB로
    # 쓰면 당시 CB"] 후보 position = 그 해 팀이 요구한 자리(_bench_ctx_positions), 등록 포지션은 reg_position에 남긴다.
    try:
        _ctx = _bench_ctx_positions(year, _formation_out, starters, bench)
        for b in bench:
            b["reg_position"] = b.get("position", "")
            if b.get("id") in _ctx:
                b["position"] = _ctx[b["id"]]
    except Exception as _e_ctx:
        print(f"[팀 라인업] 후보 당시 포지션 계산 실패(등록 포지션 그대로 표시): {_e_ctx}")

    # [2026-11] team_country: 이름 일괄변경의 내국인/외국인 범위용(군팀은 이미 대한민국으로 바뀐 값).
    return {"formation": _formation_out, "starters": starters, "bench": bench, "live": _live,
            "team_country": team_country}


def get_slot_effective_ovrs(entries, year, ovr_by_id=None):
    """[2026-11 신설, 신민용 요청: "포지션 때문에 깎인 OVR을 세계 기록실 포메이션에도"] 선발 선수의 그 해 그 자리
    유효 OVR — {선수 id: float}. 메인 화면(ui/formation_widget._effective_ovr)·경기 팀 전력과 같은 함수
    formation_logic._slot_value(포지션 거리 단계 감점 + 부포 경로 + 주발)를 그 해 기준 재료로 부른다.
      · OVR: 그 해 OVR(ovr_by_id — 호출부가 get_players_year_ovr로 이미 구한 값, 없으면 지금 OVR)
      · 주포: ai_players.position(등록 포지션은 바뀌지 않는 값) / 은퇴 선수는 ai_players_retired / 나는 my_player
      · 부포: 그 해에 이미 갖고 있던 것만(gained_year < 그 해 — _bench_ctx_positions와 같은 규칙)
      · 주발·세부역할: 현역·내 선수는 그 값, 은퇴 선수 표엔 없어 빈 값(= 주발 감점 없음)
    entries: [(선수 id, 그 자리 슬롯 이름)]. 계산할 수 없는 선수는 빠진다. 읽기 전용."""
    from squad import formation_logic as _fl
    ents = [(pid, slot) for pid, slot in (entries or []) if isinstance(pid, int) and slot]
    if not ents:
        return {}
    ovr_by_id = ovr_by_id or {}
    ids = sorted({pid for pid, _s in ents})
    ai_ids = [i for i in ids if i >= 0]
    info = {}
    conn = get_conn()
    try:
        for k in range(0, len(ai_ids), 500):
            part = ai_ids[k:k + 500]
            ph = ",".join("?" * len(part))
            for r in conn.execute(f"SELECT id, position, ovr, foot, sub_role FROM ai_players WHERE id IN ({ph})",
                                  part):
                info[r[0]] = (r[1], r[2], r[3] or "", r[4] or "")
            left = [i for i in part if i not in info]
            if left:
                ph2 = ",".join("?" * len(left))
                for r in conn.execute(f"SELECT id, position, ovr FROM ai_players_retired WHERE id IN ({ph2})", left):
                    info[r[0]] = (r[1], r[2], "", "")
        if MY_PLAYER_ID in ids:
            r = conn.execute("SELECT position, ovr, foot, sub_role FROM my_player WHERE id=1").fetchone()
            if r:
                info[MY_PLAYER_ID] = (r[0], r[1], r[2] or "", r[3] or "")
        sub = {}
        if _subp_enabled() and year:
            # [2026-11-25 SUB_POS_V2] 그 해 부포(V2면 부포 순서대로 최대 2개, 아니면 예전 표 1개)
            try:
                sub = _subp_hist(conn, list(ids), year)
            except Exception:
                sub = {}
    finally:
        conn.close()
    out = {}
    for pid, slot in ents:
        row = info.get(pid)
        if not row:
            continue
        ovr = ovr_by_id.get(pid)
        if ovr is None:
            ovr = row[1]
        if not ovr:
            continue
        d = {"position": row[0] or "CM", "ovr": float(ovr), "foot": row[2], "sub_role": row[3]}
        if sub.get(pid):
            d["sub_pos"] = sub[pid][0]
            if len(sub[pid]) > 1:
                d["sub_pos2"] = sub[pid][1]
        try:
            out[pid] = _fl._slot_value(d, slot)
        except Exception:
            continue
    return out


def _bench_ctx_positions(year, formation, starters, bench):
    """[2026-11 신설, 신민용 요청] 후보 선수별 "그 해 팀이 요구한 포지션"(당시 포지션) — {선수 id: 포지션}
    (등록 포지션과 다른 선수만 담는다).

    규칙(게임이 스쿼드 보충에 쓰는 배정과 같은 함수 — squad_targets.held_assign, 선수 1명 = 주포 칸 또는 부포 칸 하나):
      1) 목표 인원 = squad_targets.team_targets(포메이션, 명단 인원, 대체 포메이션 없음).
      2) 주전이 채운 칸(슬롯 → 목표 칸: LM→LW, LWB→LB, ST·CF→FW)을 빼고 남은 목표를 후보에게 배정한다.
      3) 후보가 부포 칸으로 배정되면 부포, 아니면 등록 포지션(주포).
         부포는 그 해에 이미 갖고 있던 것만 센다(gained_year < 그 해 — 오프시즌에 얻어 다음 시즌부터 쓰인다).
      4) [2026-11 신민용 요청: "4-1-4-1에서 LM·RM을 쓰면 LW·RW 후보는 당시 LM·RM"] 그 칸을 이 포메이션이
         다른 이름의 자리로만 쓰면(목표 칸 LW → 포메이션 자리 LM뿐) 그 자리 이름으로 바꾼다 — 주전이 LM
         자리에 서면 LM으로 뜨는 것과 같은 기준. LB→LWB, RB→RWB, ST↔CF도 같다. 포메이션에 그 칸 자리가
         아예 없거나(예: 3-5-2의 LW 후보) 자기 이름 자리가 있으면 그대로 둔다."""
    from squad.squad_targets import (team_targets, held_assign, SLOT_TO_TARGET, REGISTERED_TO_TARGET,
                               TARGET_POSITIONS, _formation)
    from constants import FORMATION_SLOTS
    blist = [b for b in bench if b.get("id") is not None]
    if not blist:
        return {}
    f = _formation(formation or "")
    # 목표 칸 → 이 포메이션이 그 칸에 쓰는 자리 이름들(4-1-4-1: LW → {LM})
    slot_names = {}
    for sl in FORMATION_SLOTS.get(f, ()):
        t = SLOT_TO_TARGET.get(sl)
        if t:
            slot_names.setdefault(t, set()).add(sl)
    sub = {}
    if _subp_enabled() and year:
        ids = [b["id"] for b in blist]
        conn = get_conn()
        try:
            # [2026-11-25 SUB_POS_V2] 1개면 문자열(예전 값), 2개면 튜플 — held_assign이 둘 다 받는다
            sub = {p: (s[0] if len(s) == 1 else s) for p, s in _subp_hist(conn, ids, year).items()}
        except Exception:
            sub = {}
        finally:
            conn.close()
    entries = [((b.get("position") or ""), sub.get(b["id"])) for b in blist]
    if sub:
        real_starters = [x for x in starters if x.get("id") is not None]
        tg = dict(team_targets(f, len(real_starters) + len(blist), ()))
        for x in real_starters:
            t = SLOT_TO_TARGET.get(x.get("slot") or "")
            if t:
                tg[t] = tg.get(t, 0) - 1
        residual = {t: max(0, tg.get(t, 0)) for t in TARGET_POSITIONS}
        _cnt, assign = held_assign(entries, residual, return_assignment=True)
    else:
        assign = [REGISTERED_TO_TARGET.get(reg) for reg, _sp in entries]
    out = {}
    for b, (reg, sp), a in zip(blist, entries, assign):
        label = (_subp_for_cell(sp, a) or reg) if (sp and a and a != REGISTERED_TO_TARGET.get(reg)) else reg
        names = slot_names.get(a) if a else None
        if names and label not in names and len(names) == 1:
            label = next(iter(names))
        if label and label != reg:
            out[b["id"]] = label
    return out


def get_team_live_player_status(team_id, starter_ids):
    """[2026-10 신설, 신민용 리포트: "시즌 시작해서 아직 경기 기록이 없는 해에
    요약 복사를 누르면 팀 기록만 뜨고 선수가 하나도 안 나온다 — 그때는 선수
    OVR·역할·임대 같은 지금 수치라도 떠야 한다"] 아직 스냅샷(시즌 전환/28주차)이
    없는 진행 중인 올해 전용 — 지금 로스터 기준의 역할(formation_logic.
    compute_squad_roles, 스냅샷과 같은 함수)과 임대 원소속팀 이름을 돌려준다.
    starter_ids: get_team_season_lineup(live=True)이 즉석 배치한 주전 id —
    그 화면에 그려진 주전과 "주전/핵심" 판정이 어긋나지 않게 그대로 받는다.
    반환: {"roles": {id: 역할}, "loan_from": {id: 원소속팀 이름}}. DB에 쓰지 않는다."""
    from squad.formation_logic import compute_squad_roles
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT p.id, p.position, p.ovr, p.age, COALESCE(p.on_loan_from_team_id, 0) AS lf, "
            "t.name AS lf_name FROM ai_players p "
            "LEFT JOIN teams t ON t.id = p.on_loan_from_team_id "
            "WHERE p.team_id=?", (team_id,)).fetchall()
        pool = [(r["id"], r["position"], r["ovr"], r["age"]) for r in rows]
        _me = conn.execute(
            "SELECT current_team_id, position, ovr, age FROM my_player WHERE id=1").fetchone()
        if _me and _me["current_team_id"] == team_id:
            pool.append((MY_PLAYER_ID, _me["position"], _me["ovr"], _me["age"]))
    finally:
        conn.close()
    roles = compute_squad_roles(pool, {i for i in (starter_ids or []) if i is not None}) if pool else {}
    loan_from = {r["id"]: (r["lf_name"] or "?") for r in rows if r["lf"]}
    return {"roles": roles, "loan_from": loan_from}


# ═══════════════════════════════════════════════════════════════════
# 팀 연도별 "그 당시 구단이 쓴 금액" 패널 (2026-09 신설, 신민용 요청:
# "팀 검색 -> 연도 -> 포메이션 우측 빈 공간에 그 당시 구단에서 사용한
# 금액을 1열로 표시")
# ═══════════════════════════════════════════════════════════════════
# [반기 매핑 — 실측으로 확정] 헷갈리기 쉬운 지점이라 근거를 남긴다.
# 상반기 스쿼드를 만드는 건 "그 해"가 아니라 "전년도 연말 오프시즌"이고,
# 하반기 스쿼드를 바꾸는 건 "그 해 겨울 창구"다. 실측(2002년 team_id=1):
# 상반기 로스터 22명은 전부 year=2001 is_mid_season=0으로 들어왔고,
# 하반기에만 있는 1명은 year=2002 is_mid_season=1이었다. 그래서
#   상반기(Y) <- ai_transfer_log.year = Y-1 AND is_mid_season = 0
#   하반기(Y) <- ai_transfer_log.year = Y   AND is_mid_season = 1
# my_player(career_entries)는 is_mid_season이 없는 대신 start_week가
# 있어 더 정확하다 — SECOND_HALF_START(32주)를 경계로 같게 가른다.
#
# [새 표를 만들지 않는다] 집계 결과를 캐시 표로 남기면 새 게임 시작 시
# 삭제 목록(database.reset_game_data)에 추가하는 걸 깜빡하는 순간
# 이전 판의 금액이 남는다 — el_*/ecl_*/sc_*/lower_cup_*/domestic_sc_*
# 에서 이미 다섯 번 재발한 패턴이다. 여기서 읽는 ai_transfer_log /
# ai_transfer_log_archive / career_entries / hist.team_season_lineup(_half)
# 은 전부 이미 그 목록에 있으므로, 즉석 계산이면 요건이 구조적으로
# 충족된다.
# [2026-09] "임대 연장"(ai_lifecycle._process_loan_returns)도 제외 — 새 거래가
# 아니라 이미 잡힌 임대가 1년 더 이어지는 기록이라, 넣으면 같은 임대가
# 임대 영입/임대 방출에 매년 한 번씩 중복 집계된다.
_FINANCE_EXCLUDED_TYPES = ("은퇴대체 영입", "임대 연장")   # 시스템 자동 생성 — 이적시장 지출 아님


def _finance_windows(year, mode):
    """(ai 조회창구 목록, my_player 주차범위 목록). 위 반기 매핑 주석 참고."""
    from constants import SECOND_HALF_START
    if mode == "first":
        return [(year - 1, 0)], [(year, 0, SECOND_HALF_START)]
    if mode == "second":
        return [(year, 1)], [(year, SECOND_HALF_START, 10 ** 9)]
    return [(year - 1, 0), (year, 1)], [(year, 0, 10 ** 9)]


def finance_availability(conn, year):
    """어느 반기를 보여줄 수 있는지(신민용 확정: "2001년 3주차면 상반기만
    뜨고 하반기는 아직 진행이 안 되었으니 안 뜬다" / "총합은 2001년 1주차
    기준이면 2000년 확인에만 뜬다")."""
    from constants import SECOND_HALF_START
    row = conn.execute(
        "SELECT current_year, current_week FROM season_state WHERE id=1").fetchone()
    if not row:
        return {"first": False, "second": False, "both": False}
    cy, cw = row["current_year"], row["current_week"] or 1
    return {"first": cy >= year,
            "second": cy > year or (cy == year and cw >= SECOND_HALF_START),
            "both": cy > year}


_FIN_ROWS = None          # finance_rows_cache가 열려 있는 동안의 {"teams", "wins", "rows": {(팀, 창구): [(보관표인가, id, 행)]}}


class finance_rows_cache:
    """[2026-12-23 성능, 신민용 승인] with 안에서는 이 팀들의 그 해(직전 연말 + 겨울) 이적 행을 한 번만 읽어 나눠 쓴다 — 재정 화면 하나를
    그리는 동안 같은 해 이적 기록(수만 줄)을 팀·반기마다 다시 훑던 것을 줄인다. 읽는 내용은 같다. 다른 팀·다른 해는 예전처럼 직접 읽는다."""

    def __init__(self, conn, year, teams):
        self._conn, self._year, self._teams = conn, int(year), sorted({int(t) for t in teams})

    def __enter__(self):
        global _FIN_ROWS
        self._prev, y = _FIN_ROWS, self._year
        ph, rows = ",".join("?" * len(self._teams)), {}
        for old, table, extra in ((0, "ai_transfer_log", "player_ovr, player_age"),
                                  (1, "ai_transfer_log_archive", "NULL AS player_ovr, NULL AS player_age")):
            try:
                got = self._conn.execute(
                    "SELECT id, is_mid_season, player_id, fee, salary, transfer_type, is_loan, from_team_id, to_team_id, year, player_position,"
                    f" {extra} FROM {table} WHERE ((year=? AND is_mid_season=0) OR (year=? AND is_mid_season=1))"
                    f" AND (to_team_id IN ({ph}) OR from_team_id IN ({ph}))", (y - 1, y, *self._teams, *self._teams)).fetchall()
            except Exception:
                if not old:
                    return self           # 본표를 못 읽으면 나눠 쓰지 않는다
                continue                  # 아직 아카이브가 없는 세이브
            for r in got:
                d = dict(r)
                key = (d["year"], d.pop("is_mid_season"))
                item = (old, d.pop("id"), d)
                for t in {d["from_team_id"], d["to_team_id"]}:
                    rows.setdefault((t, key), []).append(item)
        _FIN_ROWS = {"teams": set(self._teams), "wins": {(y - 1, 0), (y, 1)}, "rows": rows}
        return self

    def __exit__(self, *_a):
        global _FIN_ROWS
        _FIN_ROWS = self._prev


def cached_finance_rows(teams, wins):
    """finance_rows_cache가 이 팀·창구를 다 갖고 있으면 그 행들(한 거래는 한 번, 기록 순서대로), 아니면 None."""
    m, wins = _FIN_ROWS, [tuple(w) for w in wins]
    if m is None or not set(teams) <= m["teams"] or not set(wins) <= m["wins"]:
        return None
    got = {i[:2]: i[2] for t in teams for w in wins for i in m["rows"].get((t, w), ())}
    return [dict(got[k]) for k in sorted(got)]


def _finance_ai_rows(conn, team_id, wins):
    """그 창구의 이 팀 관련 AI 이적 행(본표 + 5시즌 초과 아카이브).
    아카이브는 슬림 컬럼이라 player_ovr/player_age가 없다 — 동점 2·3순위가
    비는 것뿐이고 최종 player_id 정렬이 결정성을 보장한다."""
    if not wins:
        return []
    got = cached_finance_rows((team_id,), wins)
    if got is not None:
        return got
    cond = " OR ".join("(year=? AND is_mid_season=?)" for _ in wins)
    params = []
    for y, m in wins:
        params += [y, m]
    cols = ("player_id, fee, salary, transfer_type, is_loan,"
            " from_team_id, to_team_id, year, player_position")
    out = [dict(r) for r in conn.execute(
        f"SELECT {cols}, player_ovr, player_age FROM ai_transfer_log"
        f" WHERE ({cond}) AND (to_team_id=? OR from_team_id=?)",
        (*params, team_id, team_id))]
    try:
        out += [dict(r) for r in conn.execute(
            f"SELECT {cols}, NULL AS player_ovr, NULL AS player_age"
            f" FROM ai_transfer_log_archive"
            f" WHERE ({cond}) AND (to_team_id=? OR from_team_id=?)",
            (*params, team_id, team_id))]
    except Exception:
        pass       # 아직 아카이브가 없는 세이브
    return out


def _finance_my_rows(conn, team_id, year, wranges):
    """my_player의 이 팀 관련 거래(신민용 확정: "이적뿐만 아니라 판매 구매
    최고연봉 최저연봉 등 모든 수치에 플레이어가 들어가야 한다").

    career_entries 한 행은 두 팀에 잡힌다 — transfer_fee는 '그 팀에 들어갈
    때 낸 돈'이므로 들어간 팀에는 영입, 직전 소속팀에는 판매로 기록된다."""
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT id, team_id, salary, transfer_fee, start_year, start_week,"
            " transfer_type, position FROM career_entries"
            " ORDER BY start_year, start_week, id")]
    except Exception:
        return []
    if not rows:
        return []
    me = conn.execute(
        "SELECT ovr, age, current_year FROM my_player WHERE id=1").fetchone()
    my_ovr = me["ovr"] if me else None
    my_age = me["age"] if me else None
    cur_y = me["current_year"] if me else year
    out = []
    for i, r in enumerate(rows):
        if not any(r["start_year"] == wy and wlo <= (r["start_week"] or 0) < whi
                   for wy, wlo, whi in wranges):
            continue
        prev_tid = rows[i - 1]["team_id"] if i > 0 else None
        base = {"player_id": MY_PLAYER_ID, "player_ovr": my_ovr,
                "player_position": r.get("position") or "",
                "player_age": ((my_age - (cur_y - r["start_year"]))
                               if my_age is not None else None),
                "fee": r["transfer_fee"] or 0, "salary": r["salary"] or 0,
                "is_loan": 0, "transfer_type": r["transfer_type"] or "",
                "is_me": True}
        if r["team_id"] == team_id:
            out.append({**base, "side": "in"})
        if prev_tid == team_id:
            out.append({**base, "side": "out", "to_team_id": r["team_id"]})   # [2026-12-06] 유스 수익 ②가 행선지를 본다
    return out


def _finance_pick(rows, key, lowest):
    """동점 규칙(신민용 확정): 금액 -> OVR 높은순 -> 나이 어린순 ->
    player_id 오름차순. 최저를 고를 때도 2~4순위 방향은 그대로다.
    OVR/나이가 없는 행은 뒤로 밀리고, 최종 player_id 정렬 덕에 결과는
    항상 결정적이다."""
    if not rows:
        return None
    BIG = 10 ** 15
    def _sk(r):
        amt = r.get(key) or 0
        ovr, age = r.get("player_ovr"), r.get("player_age")
        pid = r.get("player_id")
        return ((amt if lowest else -amt),
                (-ovr if ovr is not None else BIG),
                (age if age is not None else BIG),
                (pid if pid is not None else BIG))
    return sorted(rows, key=_sk)[0]


def _finance_attach_market_value(conn, team_id, year, entries):
    """[2026-09 신설, 신민용 확정 B안] 각 선수의 그 해 추정 몸값
    (economy.estimate_transfer_fee)을 entries에 붙인다.

    왜 별도 줄인가 — 게임을 막 시작한 시점에는 ai_transfer_log가 0행이라
    "최고 영입/판매"가 실제로 존재하지 않는다(실측: 시작 직후
    ai_transfer_log 0행 / career_entries 0행 / last_transfer_year 전원 0).
    그렇다고 몸값을 "최고 이적료" 칸에 대신 넣으면 같은 칸이 연도마다
    다른 것(실제 지불액 vs 추정 시장가)을 뜻하게 된다. 그래서 신민용
    확정대로 "최고/최저 몸값"을 별도 줄로 두고, 이적료 통계에는 절대
    섞지 않는다.

    estimate_transfer_fee는 난수를 전혀 쓰지 않고(getstate 전후 동일 확인)
    DB도 안 타는 순수 계산이라 월드 진행에 영향이 없다. 팀 단위 상수
    (등급/부수/국가/팀명)는 여기서 한 번만 조회해 전원이 공유한다."""
    if not entries:
        return
    try:
        from economy import estimate_transfer_fee, display_rank_scope
        from constants import get_country_league_grade
    except Exception:
        return
    # [2026-11 성능·격리] 과거 연도 몸값을 구할 때 게임의 세계 순위표를 그 연도로 다시 짓지 않게
    # 화면 전용 범위에서 계산한다(economy.display_rank_scope 주석 참고).
    with display_rank_scope():
        _finance_attach_market_value_inner(conn, team_id, year, entries,
                                           estimate_transfer_fee, get_country_league_grade)


def _finance_attach_market_value_inner(conn, team_id, year, entries,
                                       estimate_transfer_fee, get_country_league_grade):
    # 몸값은 부가 정보다 — 여기서 실패해도 패널의 나머지(영입/판매/연봉)는
    # 그대로 떠야 하므로 조회 실패를 삼키고 조용히 빠진다.
    try:
        row = conn.execute(
            """SELECT t.name AS tname, cn.name AS cname, cn.grade AS ngrade,
                      l.tier AS tier
               FROM teams t JOIN leagues l ON t.league_id = l.id
               JOIN countries cn ON l.country_id = cn.id
               WHERE t.id=?""", (team_id,)).fetchone()
    except Exception:
        return
    if not row:
        return
    try:
        grade = get_country_league_grade(row["cname"], row["ngrade"])
    except Exception:
        grade = row["ngrade"]
    tier, cname, tname = row["tier"] or 1, row["cname"], row["tname"]
    for e in entries:
        ovr = e.get("player_ovr")
        if not ovr:
            continue
        try:
            e["market_value"] = estimate_transfer_fee(
                grade, tier, ovr, country=cname, team_name=tname,
                position=e.get("player_position") or None,
                age=e.get("player_age"), year=year)
        except Exception:
            continue


def _finance_squad_salaries(conn, team_id, year, mode):
    """그 반기 스쿼드 전원의 연봉. 반드시 그 시점 스냅샷(slots_json/
    bench_json의 salary)에서 읽는다 — ai_players.salary는 현재값이라
    과거 연도엔 틀린 값이고, 은퇴한 선수는 애초에 조회조차 안 된다."""
    tables = []
    if mode in ("first", "both"):
        tables.append("hist.team_season_lineup_half")
    if mode in ("second", "both"):
        tables.append("hist.team_season_lineup")
    entries = []
    from records import lineup_pack as _lup   # [2026-12-25] 압축본·원문 모두 읽는다
    for t in tables:
        row = conn.execute(
            f"SELECT slots_json, bench_json FROM {t} WHERE team_id=? AND year=?",
            (team_id, year)).fetchone()
        if not row:
            continue
        for k in ("slots_json", "bench_json"):
            try:
                for x in _lup.loads(row[k], team_id, year, k, t.endswith("_half")):
                    pid = x.get("id")
                    if pid is not None:
                        entries.append({
                            "player_id": pid, "salary": x.get("salary"),
                            # [2026-09 버그수정, 신민용 리포트: "플레이어는
                            # 구단 사용 금액에서 이름이 떠야 하는데 AI0000
                            # 이렇게 뜬다"] is_me를 이적 행(_finance_my_rows)
                            # 에만 달고 연봉 행에는 안 달아서, 최고/최저 연봉이
                            # my_player일 때 화면이 ai_player_code(-1)로
                            # 떨어졌다.
                            "is_me": (pid == MY_PLAYER_ID),
                            # 주전은 slot(그 자리), 후보는 position — 간단 변경
                            # 창이 "이 당시 맡은 포지션"으로 그대로 쓴다.
                            "player_position": x.get("slot") or x.get("position") or ""})
            except Exception:
                continue
    if not entries:
        # [2026-09 버그수정, 신민용 리포트: "처음 게임 시작할 때 최고 연봉은
        # 있을 텐데 그거 안 뜨는 거 같은데 — 최고랑 최저"] 스냅샷은 그 해
        # 중반(28주차)/끝(연도전환)에만 찍히므로, 막 시작한 연도는 아직
        # 아무 행도 없다 — get_team_season_lineup이 같은 상황에서 live=True로
        # "지금 이 순간 로스터"를 즉석 구성해 보여주는 것과 똑같이, 여기서도
        # 현재 로스터의 연봉으로 폴백한다(그 시점이 곧 '지금'이라 현재값이
        # 정확한 값이다). 과거 연도인데 스냅샷이 없는 경우(이 기능 이전
        # 세이브)는 애초에 그 해 로스터를 알 수 없으므로 빈 값 그대로 둔다.
        _cur = conn.execute(
            "SELECT current_year FROM season_state WHERE id=1").fetchone()
        if not _cur or _cur["current_year"] != year:
            return []
        entries = [{"player_id": r["id"], "salary": r["salary"],
                    "player_ovr": r["ovr"], "player_age": r["age"],
                    "player_position": r["position"] or "", "is_me": False}
                   for r in conn.execute(
                       "SELECT id, salary, ovr, age, position FROM ai_players"
                       " WHERE team_id=?", (team_id,))]
        try:
            _me = conn.execute(
                "SELECT ovr, age, salary, current_team_id, position"
                " FROM my_player WHERE id=1").fetchone()
            if _me and _me["current_team_id"] == team_id:
                entries.append({"player_id": MY_PLAYER_ID, "salary": _me["salary"],
                                "player_ovr": _me["ovr"], "player_age": _me["age"],
                                "player_position": _me["position"] or "",
                                "is_me": True})
        except Exception:
            pass
        _finance_attach_market_value(conn, team_id, year, entries)
        return entries
    ovr_by, age_by = {}, {}
    _cur = conn.execute(
        "SELECT current_year FROM season_state WHERE id=1").fetchone()
    cur_y = _cur["current_year"] if _cur else year
    ai_ids = sorted({e["player_id"] for e in entries if e["player_id"] >= 0})
    # [2026-10 변경, 신민용 확정] 그 해 OVR = 그 해 시즌 시작 OVR(전년도 이력 행 — _start_ovr_src_year).
    _src_y = _start_ovr_src_year(year, cur_y)
    for i in range(0, len(ai_ids), 500):        # IN절 500 청크(프로젝트 관례)
        part = ai_ids[i:i + 500]
        ph = ",".join("?" * len(part))
        for r in conn.execute(
                f"SELECT player_id, ovr FROM hist.ai_player_ovr_history"
                f" WHERE year=? AND player_id IN ({ph})", (_src_y, *part)):
            ovr_by[r["player_id"]] = r["ovr"]
        # 나이는 연도별 스냅샷이 없으므로 현재 나이에서 역산한다.
        for r in conn.execute(
                f"SELECT id, age FROM ai_players WHERE id IN ({ph})", part):
            age_by[r["id"]] = r["age"] - (cur_y - year)
        try:
            # 시즌 중 방출된 선수는 ai_players에도 없고 ovr_history도 지워진다
            # (database.py의 history 정리 참고) — 은퇴 스냅샷에 남아 있으면
            # 그 값이라도 쓴다.
            for r in conn.execute(
                    f"SELECT id, age, ovr, {RETIRED_AGE_REF_SQL} AS retirement_year FROM ai_players_retired"
                    f" WHERE id IN ({ph})", part):
                if r["id"] not in age_by:
                    age_by[r["id"]] = r["age"] - ((r["retirement_year"] or year) - year)
                if r["id"] not in ovr_by:
                    ovr_by[r["id"]] = r["ovr"]
        except Exception:
            pass
    me = conn.execute(
        "SELECT ovr, age, current_year FROM my_player WHERE id=1").fetchone()
    if me:
        if year >= cur_y:   # [2026-10] 지난해는 지금 OVR로 대신하지 않는다(위 AI와 같은 기준)
            ovr_by.setdefault(MY_PLAYER_ID, me["ovr"])
        try:
            _r = conn.execute(
                "SELECT ovr FROM my_player_ovr_history WHERE year=?", (_src_y,)).fetchone()
            if _r:
                ovr_by[MY_PLAYER_ID] = _r["ovr"]
        except Exception:
            pass
        age_by.setdefault(MY_PLAYER_ID, me["age"] - (me["current_year"] - year))
    for e in entries:
        e["player_ovr"] = ovr_by.get(e["player_id"])
        e["player_age"] = age_by.get(e["player_id"])
    _finance_attach_market_value(conn, team_id, year, entries)
    return entries


def format_finance_money(v):
    """만원 / 억 / 조 / 경, 소수점 2자리(신민용 확정: "1.42 이렇게 0.01F로").
    내부 저장 단위는 천원이다(economy._calc_salary 주석 참고)."""
    if v is None:
        return "-"
    neg = v < 0
    v = abs(v)
    if v >= 10 ** 13:           # [2026-12-19] 1경 = 10,000,000,000,000천원
        s = f"{v / 10 ** 13:,.2f}경"
    elif v >= 10 ** 9:          # 1조 = 1,000,000,000천원
        s = f"{v / 10 ** 9:.2f}조"
    elif v >= 10 ** 5:          # 1억 = 100,000천원
        s = f"{v / 10 ** 5:.2f}억"
    else:
        s = f"{v / 10:.2f}만원"
    return ("-" + s) if neg else s


def _finance_manager_salary(conn, team_id, year):
    """[2026-11 버그수정, 신민용 리포트: "연봉 지출에 감독도 포함해서 나가야 하는데 감독은
    안 나가는 것 같아"] 그 해 그 팀을 실제로 지휘한 감독의 연봉(천원, 1년치). 없으면 0.

    · "그 해 감독"은 감독 커리어 화면과 같은 _pick_tenure_for_year 규칙 — 시즌 끝 시장에서
      부임한 감독의 start_year(끝난 해)는 전임자 몫이라 한 해에 감독은 정확히 한 명이다.
    · 금액은 manager_salary가 계약 때 남긴 salary_log를 contract_salary_by_year로 읽는다
      (감독 커리어 화면 연봉 칸과 같은 값 — 재계약·승강 조정도 그 해 적용분 그대로).
    · 기록이 없는 예전 임기(salary_log 이전 세이브)는 0 — 추정값을 지어내지 않는다.
    · 읽기 전용·난수 없음 — 월드 진행에 영향 없다."""
    pay = seat_manager_pay(conn, "club", team_id, year)
    return int(pay[0]) if pay and pay[0] else 0


_SEAT_PAY_TABLES = {"club": ("team_managers", "team_id"), "nation": ("national_team_managers", "country_id"),
                    "u23": ("oly_team_managers", "country_id")}


def seat_manager_pay(conn, kind, place_id, year):
    """그 해 그 자리(kind: club = 팀 / nation·u23 = 나라)를 지휘한 감독의 (연봉 천원 또는 None, 계약 N년, 시작, 만료, …) 또는 None —
    감독 커리어 화면 연봉 칸과 같은 값(_contract_pay). 규칙은 _finance_manager_salary 설명 참고. [2026-12-23] 수석코치 연봉(대표팀 포함)도
    같이 쓰려고 그 함수에서 떼어 냈다."""
    tbl, col = _SEAT_PAY_TABLES[kind]
    try:
        rows = conn.execute(
            "SELECT id, manager_id, start_year, end_year,"
            " COALESCE(contract_log,'') AS contract_log, COALESCE(salary_log,'') AS salary_log"
            f" FROM {tbl} WHERE {col}=?", (place_id,)).fetchall()
    except Exception:
        return None
    t = _pick_tenure_for_year(rows, year)
    if not t:
        return None
    try:
        r = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()
        cur_year = int(r[0]) if r else int(year)
    except Exception:
        cur_year = int(year)
    last = t["end_year"] if t["end_year"] is not None else max(cur_year, int(year))
    first = next((y for y in range(t["start_year"], last + 1)
                  if (_pick_tenure_for_year(rows, y) or {"id": None})["id"] == t["id"]), None)
    if first is None:
        return None
    return _contract_pay(t["contract_log"], t["salary_log"], first).get(int(year))


def _finance_youth_sales(conn, team_id, sells, ai_wins, my_wins, year=None):
    """[2026-12-06 신설, 신민용 요청: "이적 시장 및 선수 운영에 유스 수익 — AI 선수도 포함"] 그 기간 이 구단이 유스로 번 돈.
    반환 (금액 합, 건수 — 이적료가 있는 거래만. 유스 외부 데뷔 같은 무상 이동은 수익이 아니라 세지 않는다). 셋을 더한다:
      ① 이 팀(1군)이 판 유스 출신 선수 판매액 — sells(이 팀 완전 이적 판매 행) 중 커리어 첫 이적 기록이 이 구단 유스팀
         (이 팀 아래 산하팀 B·C팀·가상 유스 U-21 등, 이 팀 자신 제외)에서 나간 선수(본표 + 보관표). 내 선수는 유스 기록
         (my_youth_history 모구단)이 이 팀이거나 첫 프로 소속이 이 팀 산하팀이면.
      ② 이 구단 유스팀(B·C팀 등)이 구단 밖으로 판 판매액 — 구단 안 이동(유스 → 산하팀 → 1군)은 빼고, 임대·시스템 자동 기록 제외.
      ③ 내 선수가 이 구단 유스를 떠나 다른 성인팀에 가며 들어온 육성 보상금(my_youth_history.comp_amount).
    ①은 총 판매 안에 이미 들어 있는 내역, ②·③은 이 팀 화면의 총 판매·총수입에는 없는 돈(유스팀 쪽 거래)이다.
    한 거래는 한 구단에만 — 유스 수익은 최상위 구단(모구단이 없는 팀)에만 잡는다. 이 팀 자신이 유스팀·산하팀이면 (0, 0)
    (그 거래는 최상위 구단의 ②로 잡힌다 — 3단 사슬 "C팀 → B팀 → 1군"에서 B팀 화면과 1군 화면에 같은 거래가 두 번 잡히지 않게).
    ②에는 내 선수가 유스팀(B·C팀) 소속일 때 구단 밖으로 팔린 거래도 들어간다(_finance_my_rows).
    월드 생성 때부터 1군에 있던 선수의 "게임 시작 전 유스 이력"은 표시만 하고 저장하지 않으므로 세지 않는다. 읽기 전용·난수 없음."""
    try:
        par = {int(a): int(b) for a, b in conn.execute(
            "SELECT id, parent_team_id FROM teams WHERE parent_team_id IS NOT NULL AND parent_team_id > 0").fetchall()}
    except Exception:
        return 0, 0
    team_id = int(team_id)
    if team_id in par:
        return 0, 0
    ys, frontier = set(), {team_id}
    for _ in range(4):
        nxt = {t for t, pp in par.items() if pp in frontier} - ys - {team_id}
        if not nxt:
            break
        ys |= nxt
        frontier = nxt
    tot = n = 0
    if not ys:
        return 0, 0
    # ① 1군이 판 유스 출신
    ai_ids = sorted({r["player_id"] for r in sells if not r.get("is_me") and r.get("player_id") is not None})
    first_from = {}
    for i in range(0, len(ai_ids), 500):
        part = ai_ids[i:i + 500]
        ph = ",".join("?" * len(part))
        for tbl in ("ai_transfer_log", "ai_transfer_log_archive"):
            try:
                for pid, y, mid, rid, ft in conn.execute(
                        f"SELECT player_id, year, COALESCE(is_mid_season,0), id, from_team_id FROM {tbl} "
                        f"WHERE player_id IN ({ph})", part).fetchall():
                    k = (y or 0, mid or 0, rid or 0)
                    if pid not in first_from or k < first_from[pid][0]:
                        first_from[pid] = (k, ft)
            except Exception:
                pass
    me_youth = None
    for r in sells:
        if r.get("is_me"):
            if me_youth is None:
                me_youth = False
                try:
                    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='my_youth_history'").fetchone():
                        me_youth = conn.execute("SELECT 1 FROM my_youth_history WHERE parent_id=? LIMIT 1",
                                                (team_id,)).fetchone() is not None
                    if not me_youth:
                        r0 = conn.execute("SELECT team_id FROM career_entries WHERE team_id > 0 "
                                          "ORDER BY start_year, start_week, id LIMIT 1").fetchone()
                        me_youth = bool(r0 and r0[0] in ys)
                except Exception:
                    me_youth = False
            hit = me_youth
        else:
            ff = first_from.get(r.get("player_id"))
            hit = bool(ff and ff[1] in ys)
        if hit:
            tot += r.get("fee") or 0
            n += 1 if (r.get("fee") or 0) > 0 else 0
    # ② 유스팀(리그 소속 산하팀 등)이 구단 밖으로 판 판매
    system = ys | {team_id}
    for yt in sorted(ys):
        for r in _finance_ai_rows(conn, yt, ai_wins):
            if (r.get("from_team_id") == yt and r.get("to_team_id") not in system and not r.get("is_loan")
                    and (r.get("transfer_type") or "") not in _FINANCE_EXCLUDED_TYPES):
                tot += r.get("fee") or 0
                n += 1 if (r.get("fee") or 0) > 0 else 0
        if year is not None:
            for r in _finance_my_rows(conn, yt, year, my_wins):
                if (r.get("side") == "out" and r.get("to_team_id") not in system
                        and (r.get("transfer_type") or "") not in _FINANCE_EXCLUDED_TYPES):
                    tot += r.get("fee") or 0
                    n += 1 if (r.get("fee") or 0) > 0 else 0
    # ③ 내 선수 육성 보상금
    try:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='my_youth_history'").fetchone():
            for ey, ew, comp in conn.execute(
                    "SELECT end_year, end_week, comp_amount FROM my_youth_history WHERE parent_id=? AND comp_amount > 0",
                    (team_id,)).fetchall():
                if any(ey == wy and wlo <= (ew or 0) < whi for wy, wlo, whi in my_wins):
                    tot += comp or 0
                    n += 1
    except Exception:
        pass
    return tot, n


def get_team_season_finance(team_id, year, mode="second", conn=None):
    """그 해 그 팀이 쓴 금액. mode: first(상반기)/second(하반기)/both(총합).

    [집계 규칙 — 신민용 확정]
      - 임대(is_loan=1)는 완전이적과 섞지 않고 "임대 영입료/방출료" 별도 2줄
      - 이적료 0원(자유이적)은 총액엔 포함, 최고/최저 비교에선 제외
        ("최저 영입"이 거의 항상 0원으로 고정돼 정보가 없어지므로)
      - "은퇴대체 영입"은 시스템이 은퇴자 자리에 자동 생성하는 신인이라
        실제 이적시장 활동으로 보지 않는다 — 금액 집계에서만 빼고,
        스쿼드/연봉에는 그대로 포함된다(그쪽은 스냅샷이 담당)
      - my_player도 모든 수치에 포함된다(_finance_my_rows 참고)
      - 동점: 금액 -> OVR 높은순 -> 나이 어린순 -> player_id 오름차순
    반환: {줄이름: {"value": 금액} 또는 {"row": 대표행}} + "available".
    """
    if conn is None:
        conn = get_conn()
    ai_wins, my_wins = _finance_windows(year, mode)
    rows = []
    for r in _finance_ai_rows(conn, team_id, ai_wins):
        rows.append({**r, "is_me": False,
                     "side": ("in" if r["to_team_id"] == team_id else "out")})
    rows += _finance_my_rows(conn, team_id, year, my_wins)

    def _sel(side, loan):
        return [r for r in rows
                if r["side"] == side and bool(r.get("is_loan")) == loan
                and (r.get("transfer_type") or "") not in _FINANCE_EXCLUDED_TYPES]

    buys, sells = _sel("in", False), _sel("out", False)
    loan_in, loan_out = _sel("in", True), _sel("out", True)
    paid = [r for r in buys if (r.get("fee") or 0) > 0]
    got = [r for r in sells if (r.get("fee") or 0) > 0]
    _squad = _finance_squad_salaries(conn, team_id, year, mode)
    sal = [e for e in _squad if (e.get("salary") or 0) > 0]
    mkt = [e for e in _squad if (e.get("market_value") or 0) > 0]

    total_in = sum(r.get("fee") or 0 for r in buys)
    total_out = sum(r.get("fee") or 0 for r in sells)
    _youth_out, _youth_n = _finance_youth_sales(conn, team_id, sells, ai_wins, my_wins, year)   # [2026-12-06] 유스로 번 돈
    _loan_in_fee = sum(r.get("fee") or 0 for r in loan_in)
    _loan_out_fee = sum(r.get("fee") or 0 for r in loan_out)

    # [2026-09 신설, 신민용 요청: "지금 총 영입·각 연봉 등이 있는데 전체
    # 사용 금액도 계산이 가능할 것 같은데? [선수들 연봉 + 이적료(임대 포함)
    # - 팔았을 때 가격(임대 포함)] 근데 이건 지출 | 수입 | 순수익 이렇게
    # 나누는 게 좋을 듯"]
    #   총지출 = 그 해 연봉 총액 + 영입 이적료 + 임대 영입료
    #   총수입 = 판매 이적료 + 임대 방출료
    #   순수익 = 총수입 - 총지출  (음수면 그만큼 순지출)
    # 기존 "순이익"(총 판매 - 총 영입)은 이적시장만 본 값이라 그대로 두고,
    # 연봉까지 포함한 이 세 줄을 따로 맨 위에 둔다.
    #
    # [연봉을 어떻게 세나 — 2026-09 재수정, 신민용 리포트: "총합을 누르면
    # ... 상반기 표시로 뜨는 것 같은데"] 1차 구현은 "선수당 한 번(최고
    # 연봉)"으로 셌는데, 그러면 상반기 로스터의 연봉이 더 높을 때
    # 총합 = 상반기가 돼서 총합 버튼을 눌러도 숫자가 안 바뀌는 것처럼
    # 보였다(실측 2001년 맨체스터 시티: 상반기 총지출 3478.05억,
    # 총합도 3478.05억).
    #
    # 연봉은 "그 반기 동안 실제로 나간 인건비"로 센다:
    #   상반기 = 상반기 로스터 연봉합 × 0.5
    #   하반기 = 하반기 로스터 연봉합 × 0.5
    #   총합   = 상반기 + 하반기 (= 그 해 실제 인건비)
    # 이러면 총합이 두 반기의 정확한 합이 되어 "총합 = 상반기 + 하반기"
    # 라는 이 패널의 다른 모든 줄(영입/판매/임대)과 규칙이 같아진다.
    # 선수 한 명이 두 반기에 다 있어도 각 반기 0.5씩이라 두 배가 되지
    # 않고, 겨울에 들어온 선수는 하반기 0.5만 잡히는 것도 실제와 맞는다.
    # (개인 연봉 자체를 보여주는 "최고/최저 연봉" 줄은 연봉 액수 그대로
    #  두는 게 맞으므로 이 반기 환산을 적용하지 않는다.)
    def _half_salary_sum(_m):
        return sum(e.get("salary") or 0
                   for e in _finance_squad_salaries(conn, team_id, year, _m)
                   if (e.get("salary") or 0) > 0)

    if mode == "both":
        _f_sum, _s_sum = _half_salary_sum("first"), _half_salary_sum("second")
        # 한쪽 반기 스냅샷 자체가 없는 해(기능 도입 이전 세이브 등)는
        # 있는 쪽을 1년치로 본다 — 없는 데이터 때문에 절반으로 깎이지
        # 않게 하기 위함.
        if _f_sum and _s_sum:
            total_salary = int(round((_f_sum + _s_sum) * 0.5))
        else:
            total_salary = _f_sum or _s_sum
    else:
        _one = sum(e.get("salary") or 0 for e in sal)
        total_salary = int(round(_one * 0.5))
    # [2026-11 버그수정] 감독 연봉도 인건비 — 선수 연봉과 같은 반기 규칙으로 더한다.
    #   상반기/하반기 = 연봉 × 0.5, 총합 = 1년치.
    # 선수 쪽이 "그 반기 스냅샷이 있을 때만" 잡히므로(아직 안 지난 반기는 0) 감독도
    # 그 반기 로스터 연봉이 잡혔을 때만 더한다 — 지출 줄끼리 기간 기준이 어긋나지 않게.
    # (총합에서 한쪽 반기 스냅샷만 있는 해는 선수 쪽이 그 반기를 1년치로 보므로 감독도 1년치.)
    _mgr_salary_year = _finance_manager_salary(conn, team_id, year)
    if mode == "both":
        _mgr_salary = _mgr_salary_year if total_salary else 0
    else:
        _mgr_salary = int(round(_mgr_salary_year * 0.5)) if sal else 0
    _player_salary = total_salary
    total_salary += _mgr_salary
    _spend = total_salary + total_in + _loan_in_fee
    _income = total_out + _loan_out_fee
    return {
        "year": year, "mode": mode,
        "available": finance_availability(conn, year),
        "총지출": {"value": _spend},
        "총수입": {"value": _income},
        "구단 순수익": {"value": _income - _spend},
        # 건수는 "그 기간에 연봉을 받은 선수 수" — mode="both"는 두 반기
        # 스냅샷을 합쳐 읽으므로 같은 선수가 두 번 세지지 않게 id로 묶는다.
        # [2026-11] 연봉 지출 = 선수 + 감독. 건수도 연봉을 받은 인원(선수 + 감독 1).
        "연봉 지출": {"value": total_salary,
                      "n": len({e.get("player_id") for e in sal}) + (1 if _mgr_salary else 0)},
        # 화면 요약 줄(FINANCE_SUMMARY_SECTIONS)에는 없고, 내역이 필요한 곳(구단 구매 등)용.
        "선수 연봉": {"value": _player_salary},
        "감독 연봉": {"value": _mgr_salary},
        "총 영입": {"value": total_in, "n": len(buys)},
        "총 판매": {"value": total_out, "n": len(sells)},
        "이적 순수익": {"value": total_out - total_in},
        # [2026-12-06 신설] 유스로 번 돈(_finance_youth_sales — 1군이 판 유스 출신 + 유스팀의 구단 밖 판매 + 내 선수 육성
        # 보상금). 참고용 줄 — 총수입·구단 순수익에는 더하지 않는다(① 몫은 총 판매에 이미 있고 ②·③은 유스팀 쪽 돈).
        "유스 수익": {"value": _youth_out, "n": _youth_n},
        "최고 영입": {"row": _finance_pick(paid, "fee", False), "key": "fee"},
        "최고 판매": {"row": _finance_pick(got, "fee", False), "key": "fee"},
        "최고 연봉": {"row": _finance_pick(sal, "salary", False), "key": "salary"},
        "최저 영입": {"row": _finance_pick(paid, "fee", True), "key": "fee"},
        "최저 판매": {"row": _finance_pick(got, "fee", True), "key": "fee"},
        "최저 연봉": {"row": _finance_pick(sal, "salary", True), "key": "salary"},
        # [2026-09 신설 B안] 실제 거래(이적료)와 추정 시장가(몸값)를
        # 구분하기 위한 별도 줄 — 위 영입/판매 집계에는 섞이지 않는다.
        "최고 몸값": {"row": _finance_pick(mkt, "market_value", False),
                      "key": "market_value"},
        "최저 몸값": {"row": _finance_pick(mkt, "market_value", True),
                      "key": "market_value"},
        "임대 영입료": {"value": _loan_in_fee, "n": len(loan_in)},
        "임대 방출료": {"value": _loan_out_fee, "n": len(loan_out)},
    }


# ══════════════════════════════════════════════════════════════
# 재정 표시 구성 (2026-09 재설계, 신민용 확정)
#
# "총지출/총수입/구단 순수익/연봉 지출/총 영입/총 판매/이적 순수익"은
# 더 이상 우측 패널에 같이 두지 않고, 포메이션 라벨과 선수 그림 사이의
# 가로 요약 줄(FINANCE_SUMMARY_SECTIONS)로 옮긴다 — 상위 개념(구단 전체
# 재정)과 하위 개념(선수 거래·연봉)을 시각적으로 분리해서 인과관계가
# 한눈에 보이게 한다는 신민용 확정 설계:
#     구단 전체 재정        총지출 = 연봉 + 영입 이적료 + 임대 영입료
#                           총수입 = 판매 이적료 + 임대 방출료
#                           구단 순수익 = 총수입 - 총지출
#     이적 시장 및 선수 운영 연봉 지출 / 총 영입 / 총 판매
#                           이적 순수익 = 총 판매 - 총 영입
#                           유스 수익(2026-12-06) = 유스로 번 돈(_finance_youth_sales) — 참고용, 총수입엔 안 더함
# (경기장 수익·스폰서십 같은 기타 수입은 이 게임이 아직 집계하지 않으므로
#  총수입은 선수 거래분만으로 이뤄진다.)
#
# 우측 패널(FINANCE_ROW_ORDER)에는 대표 선수 줄과 임대료 내역만 남는다.
FINANCE_SUMMARY_SECTIONS = (
    ("구단 전체 재정", ("총지출", "총수입", "구단 순수익")),
    ("이적 시장 및 선수 운영", ("연봉 지출", "총 영입", "총 판매", "이적 순수익", "유스 수익")),
)

# 부호 표기 규칙(신민용 확정): 지출은 항상 "-", 수입은 부호 없이,
# 순수익류는 음수일 때만 "-"(양수에 "+"를 붙이지 않는다).
#   "minus"=항상 음수로 표기 / "plain"=부호 없음 / "auto"=값의 부호를 따름
FINANCE_SIGN = {
    "총지출": "minus", "연봉 지출": "minus", "총 영입": "minus",
    "임대 영입료": "minus",
    "총수입": "plain", "총 판매": "plain", "임대 방출료": "plain", "유스 수익": "plain",
    "구단 순수익": "auto", "이적 순수익": "auto",
}

FINANCE_ROW_ORDER = ("최고 영입", "최고 판매", "최고 연봉", "최고 몸값",
                     "최저 영입", "최저 판매", "최저 연봉", "최저 몸값",
                     "임대 영입료", "임대 방출료")


def format_finance_signed(name, value):
    """FINANCE_SIGN 규칙에 맞춰 금액 문자열을 만든다. 값 자체는 전부
    양수 크기로 저장돼 있고(순수익류만 부호 있는 값), 표기만 여기서 정한다."""
    if value is None:
        return "-"
    rule = FINANCE_SIGN.get(name, "plain")
    if rule == "minus":
        return ("-" + format_finance_money(abs(value))) if value else format_finance_money(0)
    if rule == "auto":
        return format_finance_money(value)        # 음수면 함수가 "-"를 붙인다
    return format_finance_money(abs(value))