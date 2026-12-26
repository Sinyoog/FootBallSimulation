"""
database.py - 전체 SQLite 기반. JSON 없음.
"""
import sqlite3, os, sys, random, time, threading, math
import contextlib as _contextlib
import gc as _gc
from data.countries import COUNTRY_DATA
from data.leagues import LEAGUE_DATA
from military_service import military_migrations, invalidate_military_cache, military_enabled   # [2026-10] 병역 시스템 1단계(컬럼 정의·군팀 판정 캐시)
from data.names import NAME_DATA
from records import lineup_pack as _lineup_pack   # [2026-12-25] 팀 라인업 기록 압축
# [버그수정 2026-07] OVR_RANGES가 database.py와 constants.py에 각각 따로
# 정의돼 있었고 값도 서로 어긋나 있었다(예: S등급 tier1이 database=88~95,
# constants=85~96로 서로 다름). 게다가 둘 다 SS/S의 5부·6부가 빠져 있어서,
# 새로 추가한 부수의 선수 OVR이 엉뚱하게(예: 6부인데 1부와 비슷한 수치로)
# 생성되는 버그로 이어졌다. constants.py를 유일한 원본으로 삼아 여기서는
# 그대로 가져다 쓴다 — 더 이상 두 곳을 따로 수정할 필요가 없다.
from constants import OVR_RANGES, get_ovr_range
from constants import (COUNTRY_LEAGUE_OVR_HARD_MIN, PRESTIGE_OVR_HARD_MIN,
                       PRESTIGE_HARD_MIN_COUNTRIES)
from constants import AGE_OVR_FRACTION_MATURE_AGE, roll_age_ovr_fraction
import constants as _C_seed_age   # [2026-10] SEED_AGE_EQUILIBRIUM 스위치를 실행 시점에 읽는다(테스트에서 끌 수 있게)
from constants import seed_age_eq_bucket, roll_seed_age
# [2026-08 최적화] 아래 심볼들은 원래 _generate_team_players / _gen_ai_stats /
# _generate_all_ai_players 안에서 매 팀·매 선수마다(최대 11만+회) 함수 내부
# import로 다시 불러오고 있었다. sys.modules 캐시 덕에 모듈 재실행은 없지만,
# "함수 호출 → import 문 실행 → 속성 바인딩"이 호출 수만큼 반복되는 것 자체가
# 순수 오버헤드다. 신규 게임 생성(세계 선수단 최초 생성, 약 11.5만 명) 시
# 실측 결과 이 호출 오버헤드만으로 약 1초가 소요됨을 확인 — 여기로 한 번만
# 끌어올려서 없앤다. (동작은 완전히 동일, 그냥 매번 다시 안 할 뿐)
from constants import (BODY_TYPE_NAMES, BODY_TYPE_WEIGHTS_BY_POS, BODY_TYPES,
                       CONTINENT_OVR_BONUS, COUNTRY_OVR_ADJ, SUB_ROLES, get_country_league_grade,
                       COUNTRY_LEAGUE_OVR_OVERRIDE)
from data.prestige_clubs import is_prestige, PRESTIGE_OVR_BONUS, prestige_weight, weighted_team_order, prestige_level

# [PyInstaller 대응] __file__ 기준 경로는 패키징 후 문제가 된다:
#   - onefile: __file__이 실행마다 새로 생기는 임시폴더(sys._MEIPASS)를 가리켜서,
#     거기 저장한 game.db가 앱 종료 시 임시폴더와 함께 삭제됨 → "저장 안 됨".
#   - onedir: __file__이 설치 폴더(Program Files 등)를 가리켜서 쓰기 권한이 없을 수 있음.
# sys.frozen이면 실행 파일(exe) 옆 폴더를 쓴다 — onefile/onedir 모두 exe 위치는
# 영구적이고 보통 쓰기 가능한 위치(사용자가 압축 푼 폴더 등)이기 때문.
if getattr(sys, "frozen", False):
    _APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    _APP_DIR = os.path.dirname(os.path.abspath(__file__))

# [2026-12-19] 세이브 파일을 프로젝트(또는 exe) 폴더 바로 밑이 아니라 DB/ 폴더에 모은다.
# history.db(_history_db_path)·WAL/SHM·PK 이전 백업·게임 모드 JSON(mode/store.py)은 전부
# DB_PATH를 기준으로 경로를 계산하므로 이 한 줄만 바꾸면 같이 DB/로 간다.
# 파일 내용은 건드리지 않는다 — 경로만 바뀐다(세이브 안에 파일 경로를 저장하는 곳 없음).
DB_DIR = os.path.join(_APP_DIR, "DB")
DB_PATH = os.path.join(DB_DIR, "game.db")


def _migrate_saves_to_db_dir():
    """[2026-12-19] 예전 위치(_APP_DIR 바로 밑)의 세이브 파일을 DB/로 1회 옮긴다.

    - 묶음 단위로 옮긴다: game.db와 그 -wal/-shm은 반드시 같이 움직여야 한다
      (-wal에만 있고 아직 본 파일에 반영 안 된 커밋이 있을 수 있음). 묶음 중간에
      실패하면(Windows에서 다른 프로그램이 파일을 잡고 있는 경우 등) 그 묶음에서
      이미 옮긴 것을 원래 자리로 되돌린다.
    - DB/에 같은 묶음의 본 파일이 이미 있으면 그 묶음은 건드리지 않는다(덮어쓰기 금지).
    - os.replace(같은 디스크 안 이름 변경)라 바이트 하나 바뀌지 않는다.
    """
    import glob as _glob
    try:
        os.makedirs(DB_DIR, exist_ok=True)
    except OSError as _e:
        print(f"[세이브 이전] DB 폴더 생성 실패: {_e}", flush=True)
        return
    _bak = sorted(os.path.basename(p) for p in
                  _glob.glob(os.path.join(_APP_DIR, "game.history.db.pre_pk_migration.bak*")))
    groups = [
        ["game.db", "game.db-wal", "game.db-shm"],
        ["game.history.db", "game.history.db-wal", "game.history.db-shm"],
        _bak,
        ["game_mode_state.json"],
        ["game_mode_presets.json"],
        ["game_mode_teams.json"],
    ]
    for names in groups:
        olds = [n for n in names if os.path.exists(os.path.join(_APP_DIR, n))]
        if not olds:
            continue
        clash = [n for n in olds if os.path.exists(os.path.join(DB_DIR, n))]
        if clash or os.path.exists(os.path.join(DB_DIR, names[0])):
            print(f"[세이브 이전] DB 폴더에 이미 있어 건너뜀(예전 위치 파일 그대로 둠): {olds}", flush=True)
            continue
        moved = []
        try:
            for n in olds:
                os.replace(os.path.join(_APP_DIR, n), os.path.join(DB_DIR, n))
                moved.append(n)
        except OSError as _e:
            for n in reversed(moved):
                try:
                    os.replace(os.path.join(DB_DIR, n), os.path.join(_APP_DIR, n))
                except OSError:
                    pass
            print(f"[세이브 이전] 이동 실패, 원위치({olds}): {_e}", flush=True)
            continue
        print(f"[세이브 이전] DB 폴더로 이동: {olds}", flush=True)


_migrate_saves_to_db_dir()


# ══════════════════════════════════════════════════════════════════
# [2026-09 신설] 연장 스코어 분리 — 기록실이 읽는 대회 경기 테이블
#
# 신민용 확정: "match_details.detail_json에는 이미 score_90 /
# went_extra_time / subs가 들어갔으니 이건 유지. 하지만 기록실이 직접
# 읽는 10개 테이블에는 아직 연장 관련 컬럼이 없어서 기록실에서는 최종
# 스코어만 보이는 상태. 각 테이블에 90분 종료 스코어와 최종 스코어를
# 구분할 수 있는 구조를 넣는 게 맞음. 그리고 ALTER TABLE 마이그레이션과
# 각 엔진의 CREATE TABLE IF NOT EXISTS를 같은 작업에서 맞춘다."
#
# ── 왜 상수 하나로 묶었는가 ──────────────────────────────────────
# 이 프로젝트에서 hist.* PK 불일치로 한 번 겪은 함정이 정확히 이것이다:
# 새 DB를 만드는 CREATE TABLE과 기존 DB를 따라잡는 ALTER TABLE이 서로
# 다른 곳에 손으로 적혀 있으면, 한쪽만 고친 채 몇 달이 지나고 나서야
# "새 게임에서는 되는데 기존 세이브에서는 안 된다"(혹은 그 반대)로
# 터진다. 그래서 컬럼 정의를 여기 한 곳에만 두고,
#   · CREATE TABLE  → _ET_SCORE_DDL을 f-string으로 끼워넣고
#   · ALTER TABLE   → 같은 정의에서 자동 생성하고
#   · verify_et_score_columns() → 두 경로가 실제로 같은 결과를 냈는지
#     init_db 끝에서 매번 검사한다
# 이렇게 "두 곳"을 애초에 만들지 않는다. 테이블을 새로 추가할 때도
# 아래 튜플에 이름만 넣으면 마이그레이션·검증이 자동으로 따라온다.
#
# ── 컬럼 의미와 하위호환 ────────────────────────────────────────
#   home_score_90 / away_score_90 : 90분 종료 시점 스코어. 연장 득점으로
#       절대 덮어쓰지 않는다. -1 = 미기록.
#   went_extra_time : 연장에 실제로 들어갔는지(0/1).
#
# -1/0 기본값이 곧 하위호환 장치다. 아래 세 경우가 모두 "최종 스코어만
# 보여주면 되는" 같은 상태로 자연스럽게 수렴한다:
#   (a) 이 컬럼이 생기기 전에 치른 기존 세이브의 과거 경기
#   (b) 연장이 없는 경기(리그, 조별리그, 무승부가 아닌 단판 KO)
#   (c) AI끼리 경기 — _gen_score 확률표로 결과만 뽑으므로 "연장 30분"에
#       대응하는 시뮬레이션 구간이 없다. 지금은 무승부 → 바로 승부차기
#       (기존 동작 유지)이고 정의상 score_90 == 최종 스코어다. 여기에
#       연장을 넣으려면 "연장에서 골이 더 날 확률"을 정규시간과 다른
#       별도 모델로 만들어야 해서, 설계가 필요한 항목으로 분리했다.
# 따라서 화면 쪽 판정은 항상 "went_extra_time이 1이고 home_score_90이
# 0 이상일 때만 정규시간 스코어를 따로 보여준다"로 통일한다.
# ══════════════════════════════════════════════════════════════════
_ET_SCORE_COLS = (
    ("home_score_90",   "INTEGER DEFAULT -1"),
    ("away_score_90",   "INTEGER DEFAULT -1"),
    ("went_extra_time", "INTEGER DEFAULT 0"),
)
# CREATE TABLE 안에 그대로 끼워넣는 DDL 조각(끝에 쉼표 없음 — 항상 맨 뒤).
_ET_SCORE_DDL = ",\n        ".join(f"{_n} {_t}" for _n, _t in _ET_SCORE_COLS)

# 기록실이 직접 읽는 대회 경기 테이블 10개. 신민용이 지정한 목록
# (cup / cl / el / ecl / cwc / lower_cup / sc / domestic_sc / intl / po)
# 그대로다. lower_cup_matches만 CREATE가 competition/lower_cup_engine.py에
# 있지만(그 파일이 자기 테이블을 만든다), 마이그레이션과 검증은 여기서
# 같이 책임진다 — 빠뜨리기 쉬운 바로 그 한 개라서 더욱 그렇다.
ET_SCORE_MATCH_TABLES = (
    "intl_matches",
    "cl_matches",
    "el_matches",
    "ecl_matches",
    "cwc_matches",
    "sc_matches",
    "cup_matches",
    "domestic_sc_matches",
    "lower_cup_matches",
    "po_matches",
)


# 각 엔진의 UPDATE에 그대로 끼워 쓰는 SET 조각. et_score_values()가 돌려주는
# 3-튜플과 컬럼 순서가 항상 같아야 하므로 둘을 붙여 둔다.
ET_SCORE_SET_SQL = "home_score_90=?, away_score_90=?, went_extra_time=?"


def et_score_values(hs90, as90, went_et):
    """ET_SCORE_SET_SQL에 바인딩할 3-튜플.

    전술엔진이 예외로 폴백하면 호출부의 hs90/as90는 None으로 남는다 —
    그 경우 -1(미기록)로 떨어뜨려서, 화면 쪽이 "구 데이터 / 연장 없음 /
    AI 경기"와 완전히 같은 경로로 처리되게 한다(파일 상단 하위호환 규칙).
    연장에 들어갔는데 90분 스코어가 없는 상태는 만들지 않는다."""
    if hs90 is None or as90 is None:
        return (-1, -1, 0)
    return (int(hs90), int(as90), 1 if went_et else 0)


# ════════════════════════════════════════════════════════════════
# [2026-11-13 신설, 신민용 확정 — 클럽 대항전 홈·원정 2경기] 챔스·유로파·컨퍼런스 토너먼트(결승 제외)를
# 1·2차전으로 치른다. 컬럼 의미:
#   {cl,el,ecl}_matches.leg            : 0 = 단판(과거 기록·리그 스테이지·결승), 1 = 1차전, 2 = 2차전
#   {cl,el,ecl}_matches.agg_home_score : 2차전 행에만 — 이 경기 홈팀 기준 1·2차전 합산 득점(-1 = 미정)
#   {cl,el,ecl}_matches.agg_away_score : 같은 기준, 원정팀 합산 득점
#   {cl,el,ecl}_matches.winner_team_id : 진출(우승)팀 — 2차전·결승에만. 1차전은 승자를 정하지 않으므로 늘 0
#   {cl,el,ecl}_tournaments.ko_legs    : 1 = 예전 단판 형식, 2 = 홈·원정 2경기 형식(새로 만드는 대회)
# 경기별 득점·출전 기록은 경기 행 그대로(1차전·2차전 각각) — 합산은 별도 칸이라 개인 기록이 겹치지 않는다.
# 기본값(0/-1/0/1)이 곧 하위호환 — 이 컬럼이 생기기 전 기록은 전부 "단판 형식"으로 읽힌다.
# ════════════════════════════════════════════════════════════════
TWO_LEG_MATCH_TABLES = ("cl_matches", "el_matches", "ecl_matches")
TWO_LEG_TOURNAMENT_TABLES = ("cl_tournaments", "el_tournaments", "ecl_tournaments")
_TWO_LEG_MATCH_COLS = (
    ("leg", "INTEGER DEFAULT 0"),
    ("agg_home_score", "INTEGER DEFAULT -1"),
    ("agg_away_score", "INTEGER DEFAULT -1"),
    ("winner_team_id", "INTEGER DEFAULT 0"),
)


def two_leg_migrations():
    return ([f"ALTER TABLE {_t} ADD COLUMN {_n} {_d}"
             for _t in TWO_LEG_MATCH_TABLES for _n, _d in _TWO_LEG_MATCH_COLS]
            + [f"ALTER TABLE {_t} ADD COLUMN ko_legs INTEGER DEFAULT 1" for _t in TWO_LEG_TOURNAMENT_TABLES])


def et_score_migrations():
    """ET 스코어 컬럼 ALTER TABLE 문 목록 — CREATE TABLE과 같은 정의
    (_ET_SCORE_COLS)에서 생성하므로 둘이 어긋날 수 없다."""
    return [f"ALTER TABLE {_tbl} ADD COLUMN {_n} {_t}"
            for _tbl in ET_SCORE_MATCH_TABLES
            for _n, _t in _ET_SCORE_COLS]


# ════════════════════════════════════════════════════════════════
# [2026-09 신설 — 감독 시스템 ③-c] 감독 실적/명성 컬럼
#
# 신민용 확정: "career_best_level을 없애기보다는 그 값을 기본적인 '경력
# 최고점'으로 유지하고, 그 위에 실제 실적을 추가하는 방식이 안전해 보여."
# 그대로 따른다 — career_best_level(③-b)은 손대지 않고 위에 얹는다.
#
# [왜 누적인가] 사후에 다시 계산할 수가 없다. AI 클럽의 경기 행은
# _summarize_and_prune_archive가 아카이빙 때 지우고(그 팀이 career_entries에
# 없으면), 리그 우승은 애초에 어디에도 기록되지 않는다(trophy_log는
# 플레이어 소속팀만 넣는다). 그래서 실적은 **발생한 시즌에 감독 행에
# 누적**하는 것이 유일한 방법이다.
#
#   reputation      : 0~100 종합 명성. 시장의 상한을 끌어올리는 값.
#   recent_level    : 가장 최근에 맡은 자리의 수준. 하한의 기준이다 —
#                     "과거 최고점"과 "최근 수준"은 따로 봐야 한다
#                     (신민용: 2010~18 EPL → 2019~22 챔피언십 → 무직인
#                     감독을 지금도 EPL 감독과 같이 취급하면 안 됨).
#   career_floor    : 현실적으로 떨어질 수 있는 최저 수준. 잉글랜드 1부
#                     감독이 7부로 순간이동하는 걸 막는다.
#   best_level_year : career_best_level을 찍은 연도. 지금과의 격차가
#                     명성을 깎는다(time_since_high_level).
#   seasons_managed / level_sum : 맡은 시즌 수와 자리 수준 합 →
#                     평균 팀 수준(level_sum/seasons_managed).
#   titles_league/cup/cont/intl : 우승 횟수를 종류별로. cont는 대륙대회
#                     (챔스/유로파/컨퍼런스/슈퍼컵/클럽월드컵), intl은
#                     대표팀 대회.
#   target_hit / target_miss : 구단 목표 달성/미달 횟수 → 목표 달성률.
#   recent_perf     : 최근 성적 EWMA(-1~+1, 목표 대비). 단일 시즌
#                     운에 흔들리지 않게 지수이동평균으로 둔다.
_MANAGER_REP_COLS = (
    ("reputation",      "REAL DEFAULT 0"),
    ("recent_level",    "REAL DEFAULT 0"),
    ("career_floor",    "REAL DEFAULT 0"),
    ("best_level_year", "INTEGER DEFAULT 0"),
    ("seasons_managed", "INTEGER DEFAULT 0"),
    ("level_sum",       "REAL DEFAULT 0"),
    ("titles_league",   "INTEGER DEFAULT 0"),
    ("titles_cup",      "INTEGER DEFAULT 0"),
    ("titles_cont",     "INTEGER DEFAULT 0"),
    ("titles_intl",     "INTEGER DEFAULT 0"),
    ("target_hit",      "INTEGER DEFAULT 0"),
    ("target_miss",     "INTEGER DEFAULT 0"),
    ("recent_perf",     "REAL DEFAULT 0"),
    # [2026-10 6번 1단계] 감독 능력치(팀 OVR 눈금) · 숨은 상한 — manager_ability.py
    ("manager_ability",   "INTEGER DEFAULT 0"),
    ("manager_potential", "INTEGER DEFAULT 0"),
)
# 재임 1건(team_managers)에도 그 임기의 결과를 남긴다 — 감독 커리어 화면이
# "어느 팀에서 몇 위 했고 무엇을 우승했나"를 보여줄 수 있어야 이력이
# 이야기가 된다(신민용: "team_managers가 진짜 감독 커리어 이력으로 기능함").
_TENURE_RESULT_COLS = (
    ("job_level",  "REAL DEFAULT 0"),      # 부임 당시 자리 수준
    ("titles",     "INTEGER DEFAULT 0"),   # 이 임기에 딴 우승 수
    ("best_rank",  "INTEGER DEFAULT 0"),   # 이 임기 최고 리그 순위
    # [2026-10 신민용 요청: "부임 (몇년)"] 이 임기의 계약 기록 — "서명연도:만료연도"를
    # ';'로 이어 붙인다(첫 항목 = 부임 계약, 이후 = 재계약). 서명은 시즌 끝 시장이라
    # 계약 기간 N년 = 만료연도 − 서명연도(다음 시즌부터 N시즌).
    ("contract_log", "TEXT DEFAULT ''"),
    # [2026-10 감독 연봉] contract_log와 같은 순서의 "서명연도:연봉(천원)" — manager_salary.reconcile이 채운다.
    ("salary_log", "TEXT DEFAULT ''"),
)


# ════════════════════════════════════════════════════════════════
# [2026-09 신설 — 감독 시스템 ③-d] 대표팀 감독
#
# 신민용 확정: "teams를 가짜로 만들어 감독 시장을 억지로 통합하는 것보다
# 대표팀 감독 재임 이력을 별도로 두고 managers의 동일 인물이 양쪽 경력을
# 공유하도록 하는 게 장기적으로 훨씬 깔끔해."
#
# 그래서 대표팀은 teams에 행을 만들지 않는다. 대표팀은 애초에 country
# TEXT로만 존재하고(intl_matches.home/away가 국가명 문자열이다) 상시
# 스쿼드도 없어서(intl_squad는 tournament_id 키) 클럽과 데이터 구조가
# 다르다. 감독 **풀**은 managers 하나를 공유하고, 재임 이력만 갈라둔다.
#
#   national_team_managers : 대표팀 재임 이력. team_managers와 같은 모양
#       (start_year/end_year/end_reason)에 role(정식/임시)과 계약을 더한다.
#   national_objectives   : 대회 시작 시점에 굳힌 국가 전력·목표 스냅샷.
#       대회 도중 선수 OVR이 변해도 목표는 안 바뀐다(신민용 강조).
#       대회가 끝나면 같은 행에 결과를 채운다 — 목표와 결과가 한 행에
#       있어야 "무엇을 기대했고 무엇을 했나"가 나중에도 검증 가능하다.
#
# [team_managers.job_kind / country_id] ③-b에서 대표팀 확장용으로 넣어둔
# 컬럼이다. 신민용이 별도 표를 택했으므로 지금은 쓰지 않는다 — 기본값
# 'club'/NULL로 남아 클럽 시장에만 쓰인다. 지우지 않는 이유는 (1) SQLite
# 컬럼 삭제가 구버전에서 번거롭고 (2) 기본값이라 무해하며 (3) 클럽 시장의
# 조회가 이미 job_kind='club'으로 필터하고 있어서다.
_NAT_MGR_COLS = (
    ("id",             "INTEGER PRIMARY KEY AUTOINCREMENT"),
    ("country_id",     "INTEGER"),
    ("manager_id",     "INTEGER"),
    ("start_year",     "INTEGER"),
    ("end_year",       "INTEGER DEFAULT NULL"),   # NULL = 현직
    # contract_end / sacked / resigned / caretaker_end / retired
    ("end_reason",     "TEXT DEFAULT ''"),
    ("role",           "TEXT DEFAULT 'full'"),    # full / caretaker
    ("contract_until", "INTEGER DEFAULT 0"),
    ("job_level",      "REAL DEFAULT 0"),         # 부임 당시 대표팀 자리 수준
    ("tournaments",    "INTEGER DEFAULT 0"),      # 치른 메이저 대회 수
    ("best_rank",      "INTEGER DEFAULT 0"),      # 이 임기 최고 성적 rank
    ("contract_log",   "TEXT DEFAULT ''"),        # [2026-10] 클럽과 같은 형식(서명:만료;…)
    ("salary_log",     "TEXT DEFAULT ''"),        # [2026-10 감독 연봉] contract_log와 같은 순서(서명:연봉천원;…)
)
_NAT_OBJ_COLS = (
    ("id",             "INTEGER PRIMARY KEY AUTOINCREMENT"),
    ("tournament_id",  "INTEGER"),
    ("year",           "INTEGER"),
    ("country",        "TEXT"),
    ("country_id",     "INTEGER DEFAULT 0"),
    ("squad_ovr",      "REAL DEFAULT 0"),
    ("world_pct",      "REAL DEFAULT 1"),         # 0.0=최강 ~ 1.0=최약
    ("objective",      "TEXT DEFAULT ''"),
    ("objective_rank", "INTEGER DEFAULT 0"),
    ("result",         "TEXT DEFAULT ''"),
    ("result_rank",    "INTEGER DEFAULT -1"),     # -1 = 아직 미평가
    ("manager_id",     "INTEGER DEFAULT 0"),
)


def _ddl(cols):
    return ",\n        ".join(f"{_n} {_t}" for _n, _t in cols)


def _club_goal_migrations():
    """[2026-11 구단 목표 2단계] 시즌 시작 목표 산정 근거 칸·대륙대회 목표 표·기존 평가 입력 칸(club_goals.py)."""
    try:
        from club import club_goals
        return club_goals.club_goal_migrations()
    except Exception:
        return []


def _nat_eval_migrations():
    """[2026-11 국가대표 평가 v2] 예선 목표 표(national_eval.py)."""
    try:
        from manager import national_eval
        return national_eval.migrations()
    except Exception:
        return []


def _real_stats_migrations():
    """[2026-10 신설] 내 경기 AI 선수 실측 기록 표(real_stats)."""
    try:
        from match_sim import real_stats
        return real_stats.migrations()
    except Exception:
        return []


def _card_rule_migrations():
    """[2026-10 대회별 카드 규칙] 국가대표 대회 묶음별 카드 카운터 컬럼(card_rules.NEW_FAMILIES)."""
    try:
        from competition import card_rules
        return card_rules.migrations()
    except Exception:
        return []


def national_manager_migrations():
    """③-d 표는 CREATE만으로 충분하지만(신규 표라 기존 세이브에도 CREATE
    IF NOT EXISTS가 그대로 듣는다), 나중에 컬럼을 더할 때 이 목록에만
    추가하면 되도록 함수를 둔다. 지금은 빈 목록."""
    return []


def verify_national_manager_tables(conn):
    """③-d 표/컬럼이 다 생겼는지 확인 — 누락 (표, 컬럼) 목록을 돌려준다."""
    missing = []
    for _tbl, _cols in (("national_team_managers", _NAT_MGR_COLS),
                        ("national_objectives", _NAT_OBJ_COLS)):
        try:
            rows = conn.execute(f"PRAGMA table_info({_tbl})").fetchall()
        except sqlite3.OperationalError:
            missing.append((_tbl, "*"))
            continue
        if not rows:
            missing.append((_tbl, "*"))
            continue
        have = {r[1] for r in rows}
        for _n, _t in _cols:
            if _n not in have:
                missing.append((_tbl, _n))
    return missing


def manager_rep_migrations():
    """③-c 감독 실적/명성 컬럼 ALTER 목록 — 정의(_MANAGER_REP_COLS /
    _TENURE_RESULT_COLS) 한 곳에서 생성하므로 손으로 적은 목록과 달리
    "여기 넣고 저기 빠뜨림"이 구조적으로 불가능하다."""
    return ([f"ALTER TABLE managers ADD COLUMN {_n} {_t}"
             for _n, _t in _MANAGER_REP_COLS]
            + [f"ALTER TABLE team_managers ADD COLUMN {_n} {_t}"
               for _n, _t in _TENURE_RESULT_COLS])


def verify_manager_rep_columns(conn):
    """③-c 컬럼이 실제로 다 붙었는지 검사 — 누락 (테이블, 컬럼) 목록을
    돌려준다. 표 자체가 없으면 검사 대상이 아니다(감독 표가 없는 구세이브)."""
    missing = []
    for _tbl, _cols in (("managers", _MANAGER_REP_COLS),
                        ("team_managers", _TENURE_RESULT_COLS)):
        try:
            rows = conn.execute(f"PRAGMA table_info({_tbl})").fetchall()
        except sqlite3.OperationalError:
            continue
        if not rows:
            continue
        have = {r[1] for r in rows}
        for _n, _t in _cols:
            if _n not in have:
                missing.append((_tbl, _n))
    return missing


def verify_et_score_columns(conn):
    """CREATE 경로(새 DB)와 ALTER 경로(기존 DB)가 실제로 같은 결과를
    냈는지 검사한다. 누락된 (테이블, 컬럼) 목록을 돌려준다 — 정상이면
    빈 리스트. init_db 끝에서 호출해 조용히 어긋난 상태로 굴러가는 걸
    막는다(테이블 자체가 아직 없는 경우는 누락이 아니다 — 국내컵처럼
    나라별로 지연 생성되는 표가 있기 때문)."""
    missing = []
    for _tbl in ET_SCORE_MATCH_TABLES:
        try:
            rows = conn.execute(f"PRAGMA table_info({_tbl})").fetchall()
        except sqlite3.OperationalError:
            continue
        if not rows:
            continue   # 테이블 미생성 — 검사 대상 아님
        have = {r[1] for r in rows}
        for _n, _t in _ET_SCORE_COLS:
            if _n not in have:
                missing.append((_tbl, _n))
    return missing


def _history_db_path():
    """[2026-08 신설, DB 분리] ai_player_ovr_history/ai_player_position_history
    (선수 전원 × 매 시즌, 세이브에서 가장 큰 두 표 — 실측 22년 세이브
    기준 237MB)를 game.db의 'main' 스키마가 아니라 이 경로의 별도 파일에
    'hist'로 ATTACH해서 보관한다. 목적: (1) load_from_disk()/flush_to_disk()
    가 Connection.backup()으로 'main' 스키마만 복사하므로(기본 동작,
    ATTACH된 스키마는 안 건드림 — 직접 재현해 확인함), 이 두 표를 main에서
    빼면 그만큼 매 시즌전환 자동저장(flush_to_disk_async)이 가벼워진다
    (실측: 같은 세이브로 pages=1000 청크 backup 재현 시 2.70s → 0.54s).
    (2) 게임 진행에 필요 없는(선수 검색 화면에서만 조회하는) 데이터가
    매번 인메모리 라이브 DB에 통째로 올라갈 이유가 없어진다.

    고정 상수로 안 두고 함수로 만든 이유: extended_ab_test.py/headless_
    runner.py/qa_custom_run.py/rng_probe.py/run_ab_test.py/wb_audit_run.py
    가 실행 중에 database.DB_PATH를 서로 다른 테스트용 세이브 경로로
    바꿔치기한다(QA 병렬 실행) — DB_PATH 기준 고정 경로로 안 만들면 이
    스크립트들이 전부 같은 history.db 하나를 공유해 테스트끼리 데이터가
    섞인다. 항상 '그 순간의' DB_PATH를 기준으로 계산해 game.db와 항상
    짝을 맞춘다."""
    base, _ext = os.path.splitext(DB_PATH)
    return base + ".history.db"

# ── [최적화] 인메모리 라이브 DB + 디스크 백업 ──────────────────────
# 실측 결과, 게임 진행 중(주간 tick·시즌종료 등)의 SQLite 비용 대부분이
# "매 commit마다 디스크에 fsync"하는 데서 나왔다(디스크 대비 인메모리가
# 주간 tick 2.5~3배, 팀 수를 늘린 시나리오에서는 절감폭이 더 커짐).
# 그래서 실행 중엔 인메모리 DB(SQLite 공유캐시 :memory:)를 실제 라이브 DB로
# 쓰고, DB_PATH(game.db)는 "세이브 파일"로만 쓴다.
#   - 시작 시: game.db가 있으면 그 내용을 인메모리로 복사(load_from_disk)
#   - 진행 중: 4주(한 달)마다 자동저장으로 인메모리 → game.db 백업(flush_to_disk)
#   - 종료 시: main_window closeEvent에서 마지막으로 한 번 더 flush_to_disk
# 문제가 생기면 아래 플래그 하나만 False로 내리면 기존 "디스크 파일 직결" 방식으로
# 즉시 되돌아간다(그 외 코드/쿼리는 전부 그대로 재사용됨).
USE_MEMORY_DB = True
_MEM_URI = "file:footballsim_live_db?mode=memory&cache=shared"
# 공유캐시 인메모리 DB는 "열려있는 커넥션이 0개가 되는 순간" 통째로 사라진다.
# 그래서 앱 생명주기 내내 살아있는 앵커 커넥션을 하나 별도로 붙잡아둔다
# (풀 커넥션이 reset_conn_pool() 등으로 닫혔다 다시 열려도 데이터가 안 날아가게).
_mem_anchor = None

def _ensure_mem_anchor():
    global _mem_anchor
    if USE_MEMORY_DB and _mem_anchor is None:
        _mem_anchor = sqlite3.connect(_MEM_URI, uri=True, timeout=30)

# ── 커넥션 풀(단일 영속 커넥션 재사용) ────────────────────────────
# 이 게임은 단일 스레드(UI 메인 스레드)에서만 DB를 쓰고, 커넥션을 함수 밖으로
# 넘기지 않는다(모두 함수 내부에서 열고 닫음). 따라서 매 get_conn()마다
# sqlite3.connect + close 하던 것을, 커넥션 하나를 만들어 계속 재사용한다.
#   - 프로파일 결과 connect/close/commit 오버헤드가 전체 실행시간의 ~90%였다.
#   - 반환 커넥션의 close()는 no-op으로 감싼다 → 기존 코드의 conn.close()
#     호출 73곳을 한 줄도 안 고치고 그대로 두면서, 실제로는 닫지 않게 한다.
#   - commit/execute/cursor 등은 실제 커넥션에 그대로 위임된다.
_pool_conn = None

# [2026-07 버그 수정, 3차] "not an error" / "cannot commit - no transaction is
# active" 크래시가 계속 재발했다. 1차 수정(flush_to_disk 커밋 흡수), 2차
# 수정(flush_to_disk를 별도 스냅샷 커넥션으로 분리)까지 했는데도 계속
# 나는 걸 보면, 원인이 backup() 하나가 아니라 더 근본적이다 — 이 게임은
# 무거운 처리(시즌 전환 등)를 QThread 워커에서 돌리고, UI 쪽에서
# "워커가 도는 동안 메인 스레드는 DB를 안 건드린다"는 규칙을 지키려고
# 팝업 타이머 몇 개를 수동으로 멈추는 식으로 방어해왔다 — 근데 그 목록에
# 없는 타이머/콜백이 하나라도 있으면(혹은 앞으로 새로 추가되면) 그 순간
# 풀 커넥션에 진짜 동시 접근이 생기고, 파이썬 sqlite3 모듈의 암묵적
# 트랜잭션 추적이 두 스레드 사이에서 꼬여버린다.
# 게다가 기존 래퍼는 close()만 감쌌지 cursor()는 진짜 커넥션의 원본
# Cursor를 그대로 반환했다 — 이 코드베이스 전역에서 흔히 쓰는
# "c = conn.cursor(); c.execute(...)" 패턴은 그 원본 커서로 바로
# 들어가서, 커넥션 래퍼에 방어 로직을 아무리 추가해도 다 우회됐다.
# 그래서 이번엔: (1) 커서도 래핑해서 우회를 막고, (2) execute/executemany/
# commit 전부 "일시적 스레드 경합"으로 보이는 특정 오류 시그니처만 아주
# 짧게 쉬었다 재시도하게 했다(진짜 다른 오류는 그대로 위로 올림 — 조용히
# 삼키지 않음). 근본적으로 스레드 경합 자체를 원천 차단하는 게 아니라
# '재발했을 때 자동으로 회복'하는 방어망이라, 위 UI 쪽 타이머 정지 로직은
# 그대로 유지하는 게 맞다(이건 마지막 안전망).
_TRANSIENT_SQLITE_ERRORS = ("not an error", "no transaction is active",
                            "cannot start a transaction within a transaction",
                            "abort due to rollback")

# [2026-07 버그 수정, 4차 — 근본 원인 차단] 지금까지의 3차례 수정은 전부
# "재발했을 때 감지해서 재시도/흡수"하는 사후 대응이었다(위 3차 수정 설명
# 참고). 그런데 사후 대응만으로는 UI 쪽에서 타이머를 하나라도 빠뜨리면
# 다시 재발할 수 있는 구조였다 — 실제로 world_browser_window(세계기록실)의
# 검색 디바운스 타이머가 이 방어 목록(center_panel._toggle_popup_timers)에서
# 빠져 있었고, 워커 스레드가 advance_days()로 DB를 쓰는 동안 그 창이 열려
# 있으면 검색창 타이핑 250ms 뒤 디바운스가 같은 풀 커넥션으로 SELECT를 던져
# 정확히 이 크래시 시그니처("not an error" 등)를 재현할 수 있었다(별도로
# 수정함). 근본 원인은 "풀 커넥션 하나(_pool_conn)를 두 스레드가 정말로
# 동시에 건드릴 수 있다"는 사실 자체다 — check_same_thread=False는 파이썬이
# 그 접근을 막지 않는다는 뜻일 뿐, 여러 스레드의 동시 호출을 자동으로
# 직렬화해주는 게 아니다. 그래서 이 락(RLock) 하나로 풀 커넥션에 대한 모든
# 진입점(execute/executemany/executescript/commit/cursor + fetch류)을 실제로
# 상호배제한다 — "UI 쪽에서 실수로 안 막았다"는 전제에 기대지 않고, DB 계층
# 자체가 스스로를 보호하게 한다. 두 스레드가 겹쳐도 이제 한쪽이 아주 짧게
# 대기할 뿐 데이터는 항상 정확하다(경합 자체가 사라지므로, 위 재시도 로직은
# 진짜 예외적인 상황에서만 쓰이는 마지막 안전망으로 남는다 — 그대로 유지).
_pool_lock = threading.RLock()

# [2026-09 신설, 진단용 — 신민용 리포트: 첫해 52→1주차 87초 중 발롱도르
# 저장(SQL 거의 없음)이 32초로 찍힘] 연산 자체로는 설명이 안 되는 시간이라,
# "다른 스레드(UI 타이머 등)가 풀 커넥션 락을 쥐고 있어서 기다린 시간"과
# "hist 비동기 writer를 기다린 시간"을 따로 누적한다. 락이 비어 있으면
# (정상 경로) 비차단 획득 한 번으로 끝나 추가 비용이 사실상 없다.
# 누적값은 game_engine의 [PERF] 연도전환 로그가 읽고 0으로 되돌린다.
# 스레드별로 따로 센다 — 전역 하나로 세면 UI 스레드가 "게임 진행 스레드를
# 기다린 시간"까지 섞여 들어가 게임 진행 쪽 대기가 부풀려진다(헤드리스
# 경합 재현 테스트에서 실제로 그렇게 나와 수정).
_perf_lock_wait_by_thread = {}


def _perf_wait_slot():
    _k = threading.get_ident()
    d = _perf_lock_wait_by_thread.get(_k)
    if d is None:
        d = _perf_lock_wait_by_thread[_k] = {"s": 0.0, "n": 0, "drain_s": 0.0}
    return d


def perf_wait_snapshot(reset=True):
    """호출한 스레드 자신의 누적 대기(풀커넥션 락/hist writer)."""
    d = _perf_wait_slot()
    snap = dict(d)
    if reset:
        d["s"] = 0.0
        d["n"] = 0
        d["drain_s"] = 0.0
    return snap


# [2026-09 성능, 신민용 50년 로그: "25·26주차와 46주차 국제대회 처리가 해마다
# 늘어난다"(1.4s→17.8s, 0.5s→16.4s)] 대표팀 선발이 후보들의 통산 A매치
# 출전수를 나라·포지션군마다 물어서(한 해 생성에 1,477회 실측) 매번
# intl_squad 전체를 훑는다 — PK가 (tournament_id, country, player_id)라
# player_id만으로는 스킵스캔/전체 SCAN이 되고, (대회,나라) 프리픽스가 대회마다
# 211개씩 영구히 쌓여 비용이 연수에 비례한다(50년 규모 실측: 한 번 73.9ms →
# 1,477회면 100초대). player_id 인덱스를 추가하면 다른 조회의 계획까지
# 뒤집혀 결과가 바뀌었으므로(위 인덱스 목록 주석), 계획은 그대로 두고
# "선발이 몰리는 구간 동안만" 전체 합계를 한 번 읽어 재사용한다.
# intl_squad에 쓰기(INSERT/UPDATE/DELETE)가 한 번이라도 들어오면 즉시
# 버리므로(아래 _maybe_invalidate_sql_caches) 출전수가 늘어난 뒤에는 다시
# 읽는다. 캐시가 비어 있는 평소에는 검사 자체가 첫 줄에서 끝난다.
_INTL_APPS_TOTAL_CACHE = None
# 쓰기가 "합계를 바꾸지 않는다"는 걸 호출부가 아는 구간에서만 켠다
# (set_intl_squad의 INSERT는 appearances=0으로만 넣으므로 합계 불변).
_INTL_APPS_SUPPRESS = False
_SQL_WRITE_HEADS = ("I", "U", "D", "R", "i", "u", "d", "r")


def invalidate_intl_apps_cache():
    global _INTL_APPS_TOTAL_CACHE
    _INTL_APPS_TOTAL_CACHE = None


# [2026-09 성능, 신민용 리포트: "28·43·52주차 딜레이가 심하다"]
# ── 대량 생성 구간 동안 순환 GC 일시 정지 ────────────────────
# 시즌 전환/스냅샷 구간은 전세계 선수 26만 명 × 여러 패스를 파이썬 객체로
# 만들었다 지운다 — 한 번 호출에 수백만 개의 임시 튜플/딕셔너리가 생긴다.
# 그런데 이 게임은 진행 중 상시로 붙들고 있는 객체(팀/선수 캐시, 대회 표,
# 순위 캐시 등)가 이미 수백만 개라, CPython의 세대별 GC가 "새 객체가 일정
# 개수 쌓일 때마다" 자동 수집을 돌 때마다 **그 거대한 상주 힙 전체**를
# 훑는다. 즉 임시 객체를 많이 만들수록 GC가 자주 돌고, 한 번 돌 때마다
# 게임 전체 힙 크기에 비례한 비용이 붙는 구조다(실측: _snapshot_season_
# ratings 한 번에 9.25s → GC만 멈춰도 7.01s).
#
# 이 임시 객체들은 거의 전부 참조 카운트만으로 즉시 회수되는 것들(리스트·
# 튜플·딕셔너리, 순환 참조 없음)이라, 이 구간에서 순환 GC를 멈춰도 메모리가
# 새지 않는다 — 구간이 끝나면 원래 상태로 되돌리고, 그 뒤 첫 자동 수집이
# 남은 순환 쓰레기를 평소대로 정리한다. 예외가 나도 finally로 반드시 복구한다.
#
# [주의] 결과에는 아무 영향이 없다(GC는 계산에 관여하지 않음) — 순수하게
# "언제 메모리를 훑느냐"만 바뀐다.
@_contextlib.contextmanager
def bulk_phase():
    """대량 객체 생성 구간을 감싼다 — 그 동안 순환 GC를 멈춘다."""
    _was = _gc.isenabled()
    if _was:
        _gc.disable()
    try:
        yield
    finally:
        if _was:
            _gc.enable()


# [2026-09 성능, 신민용 리포트: "32~40주차(국내컵)·28주차에 딜레이가 심하다"]
# competition_common.league_day_map이 "이 주차에 이 팀들이 리그 경기를 언제
# 갖고 있나"를 match_results에서 읽는데, 3·4부컵은 나라마다(193개) 라운드마다
# 이 함수를 따로 불러서 같은 주차 같은 조회가 한 주에 수백 번 반복됐다
# (실측 프로파일링: 한 시즌 league_day_map 1,223회 · 누적 27.5초 — 32~40주차
# 국내컵 버킷과 28주차 3·4부컵 생성 시간의 거의 전부). 그 결과는 "그 주
# 리그 일정"이라 한 주 안에서는 어느 나라가 물어도 같은 값이므로,
# competition_common이 (연도, 주차) 단위로 한 번만 읽어 캐시한다.
# 그 캐시는 match_results에 쓰기가 들어오면 즉시 버려야 하므로(일정 생성/
# 재편성 등) 여기서 훅으로 알려준다 — 훅은 캐시가 실제로 차 있는 동안에만
# 등록돼 있어(competition_common이 직접 등록/해제) 평소 핫패스 비용은 0이다.
_MR_WRITE_HOOK = None


def set_match_results_write_hook(fn):
    """match_results에 쓰기가 감지되면 호출할 콜백 등록(None이면 해제)."""
    global _MR_WRITE_HOOK
    _MR_WRITE_HOOK = fn


# [2026-11 성능] hist.ai_player_season_stats "쓰기 세대" — 국가대표 선발 지표(intl_engine)가 이 표를
# 나라마다 통째로 훑던 것을 한 번 훑은 결과로 재사용할 때, 표가 바뀌었는지 알아내는 용도다. 이 표에
# 쓰는 길은 (1) 기록 DB 쓰기 큐(history_enqueue) (2) 풀 커넥션으로 직접 실행하는 SQL 두 가지뿐이라
# 두 곳에서 세대를 올린다. 감시는 재사용 값이 실제로 만들어져 있는 동안에만 켜져(_APSS_WATCH) 평소
# 핫패스 비용은 불리언 검사 하나다. 표 이름 부분일치(…_by_comp 포함)로 넉넉히 버린다 — 더 자주
# 다시 훑을 뿐 결과는 같다.
_APSS_GEN = 0
_APSS_WATCH = False


def apss_generation(watch=False):
    """hist.ai_player_season_stats 쓰기 세대. watch=True면 다음 쓰기부터 세대가 오르게 감시를 켠다."""
    global _APSS_WATCH
    if watch:
        _APSS_WATCH = True
    return _APSS_GEN


def _apss_bump():
    global _APSS_GEN, _APSS_WATCH
    _APSS_GEN += 1
    _APSS_WATCH = False


# [2026-11 성능] ai_players "쓰기 세대" — 위 _APSS_GEN과 같은 방식. 감독 시장 한 번 안에서 같은 "팀
# 상위 11명 평균 OVR" 집계(manager_ability.team_ovr_map)를 4번 다시 계산하던 것을 재사용할 때, 그 사이
# 선수 표가 바뀌었는지 알아내는 용도다. 표 이름 부분일치(ai_players_retired 등 포함)로 넉넉히 올린다 —
# 더 자주 다시 계산할 뿐 결과는 같다. 감시는 재사용 값이 있는 동안에만 켜진다.
# [2026-12-22 성능] 국가대표 은퇴 표(ai_nt_career) 쓰기에도 올린다 — 국가 전력(get_country_best_xi_ovr)이 은퇴자를 빼고
# 세기 때문이다. 래퍼를 안 거치는 생 연결(cursor.connection)로 ai_players를 고치는 곳은 _aip_bump()를 직접 부른다.
_AIP_GEN = 0
_AIP_WATCH = False


def aip_generation(watch=False):
    """ai_players 쓰기 세대. watch=True면 다음 쓰기부터 세대가 오르게 감시를 켠다."""
    global _AIP_WATCH
    if watch:
        _AIP_WATCH = True
    return _AIP_GEN


def _aip_bump():
    global _AIP_GEN, _AIP_WATCH
    _AIP_GEN += 1
    _AIP_WATCH = False


# [2026-12-22 성능] 시즌 역할 표(hist.ai_player_position_history) "쓰기 세대" — ai_lifecycle._load_role_index 재사용용.
# 이 표는 기록 쓰기 스레드가 뒤에서 채우므로 진행 스레드의 SQL만 봐서는 바뀐 것을 알 수 없다. 그래서 세 가지를 함께 본다:
#   ① 큐에 넣은 기록 작업 번호(_history_seq_counter)  ② 그 작업이 전부 저장까지 끝났는지  ③ 진행 스레드가 직접 쓴 횟수.
# 저장이 하나라도 안 끝났으면 None — 호출부는 재사용도 저장도 하지 않고 예전처럼 매번 읽는다.
_ROLE_TBL_GEN = 0
_ROLE_TBL_WATCH = False


def role_table_state():
    global _ROLE_TBL_WATCH
    _ROLE_TBL_WATCH = True
    with _history_seq_lock:
        seq = _history_seq_counter
    with _history_metrics_lock:
        done = _history_last_completed_seq
    if _history_worker_dead or done < seq:
        return None
    return seq, _ROLE_TBL_GEN


def role_table_unwatch():
    global _ROLE_TBL_WATCH
    _ROLE_TBL_WATCH = False


def _maybe_invalidate_sql_caches(sql):
    global _ROLE_TBL_GEN
    if _ROLE_TBL_WATCH and isinstance(sql, str) and "ai_player_position_history" in sql:
        _hr = sql.lstrip()[:1]
        if _hr in _SQL_WRITE_HEADS or _hr in ("C", "c", "A", "a"):
            _ROLE_TBL_GEN += 1
    if _AIP_WATCH and isinstance(sql, str) and ("ai_players" in sql or "ai_nt_career" in sql):
        _hp = sql.lstrip()[:1]
        if _hp in _SQL_WRITE_HEADS or _hp in ("C", "c", "A", "a"):     # 쓰기·표 구조 변경
            _aip_bump()
    if _APSS_WATCH and isinstance(sql, str) and "ai_player_season_stats" in sql:
        _ha = sql.lstrip()[:1]
        if _ha in _SQL_WRITE_HEADS or _ha in ("C", "c", "A", "a"):     # 쓰기·표 구조 변경
            _apss_bump()
    if _MR_WRITE_HOOK is not None and isinstance(sql, str):
        _h = sql[:1]
        if _h in (" ", "\n", "\t", "\r"):
            _h = sql.lstrip()[:1]
        if (_h in _SQL_WRITE_HEADS and "match_results" in sql
                and not sql.startswith("UPDATE match_results SET home_score=?,away_score=? WHERE id=?")):
            # [2026-12-24 성능] 점수만 적는 문장은 경기 날짜·팀을 안 바꾼다 — 일정 캐시를 그대로 둔다
            try:
                _MR_WRITE_HOOK()
            except Exception:
                pass
    if _INTL_APPS_TOTAL_CACHE is None or _INTL_APPS_SUPPRESS:
        return                      # 이미 무효(또는 호출부가 직접 갱신) — 핫패스는 여기서 끝
    if not isinstance(sql, str):
        return
    head = sql[:1]
    if head in (" ", "\n", "\t", "\r"):
        sql = sql.lstrip()
        head = sql[:1]
    if head in _SQL_WRITE_HEADS and "intl_squad" in sql:
        # 합계를 바꿀 수 있는 쓰기만 캐시를 버린다 — 선발/슬롯 표시
        # (UPDATE ... SET starter=, slot=)처럼 appearances를 안 건드리는
        # 쓰기는 나라마다 돌기 때문에, 이것까지 버리면 다음 나라가 다시
        # 전체를 훑게 된다. DELETE는 행이 사라지므로 항상 버린다.
        if head in ("D", "d") or "appearances" in sql:
            invalidate_intl_apps_cache()


def _retry_sqlite_op(fn, *args, **kwargs):
    last_err = None
    for attempt in range(4):
        try:
            if not _pool_lock.acquire(blocking=False):
                _tw = time.perf_counter()
                _pool_lock.acquire()
                _d = _perf_wait_slot()
                _d["s"] += time.perf_counter() - _tw
                _d["n"] += 1
            try:
                return fn(*args, **kwargs)
            finally:
                _pool_lock.release()
        except sqlite3.OperationalError as e:
            # [2026-08 버그수정, 신민용 리포트: "abort due to ROLLBACK로 크래시
            # 났다"] _TRANSIENT_SQLITE_ERRORS의 "abort due to rollback"이 전부
            # 소문자인데, SQLite가 실제로 던지는 메시지는 "abort due to
            # ROLLBACK"(SQL 키워드는 대문자로 남음)이다. 아래 `sig in msg`는
            # 대소문자를 구분하는 부분 문자열 비교라 이 시그니처가 단 한 번도
            # 안 걸렸고, 그 결과 이 함수가 지키려던 바로 그 케이스가 재시도
            # 없이 그대로 위로 튀어(raise) 크래시로 이어졌다 — 방어 코드가
            # 정작 자신이 막으려던 오류를 못 잡은 셈. 양쪽을 소문자로 맞춰
            # 비교해서 SQLite 버전/빌드별 대소문자 차이에도 안전하게 한다.
            msg = str(e).lower()
            if any(sig in msg for sig in _TRANSIENT_SQLITE_ERRORS):
                last_err = e
                time.sleep(0.03 * (attempt + 1))
                continue
            raise
    raise last_err


_STEP_STATE_SQL = "UPDATE season_state SET step_mode=?"


def _step_state_same(cur, sql, args=()):
    """하루씩 진행 상태(season_state의 step_mode …)를 지금 값 그대로 다시 쓰려는 문장인가."""
    try:
        cols = [p.split("=")[0].strip() for p in sql[len("UPDATE season_state SET "):].split(" WHERE ")[0].split(",")]
        if not sql.endswith(" WHERE id=1") or len(cols) != len(args):
            return False
        r = _retry_sqlite_op(object.__getattribute__(cur, "_real").execute,
                             f"SELECT {','.join(cols)} FROM season_state WHERE id=1").fetchone()
        return r is not None and all(type(x) is type(y) and x == y for x, y in zip(tuple(r), args))
    except (sqlite3.Error, ValueError):
        return False


class _PooledCursor:
    """sqlite3.Cursor 래퍼 — execute류에 재시도 방어를 건다.
    conn.cursor()가 이 래퍼를 반환해야 위 방어가 실제로 적용된다
    (원본 커서를 그대로 돌려주면 다 우회됨)."""
    __slots__ = ("_real",)
    def __init__(self, real):
        object.__setattr__(self, "_real", real)
    def execute(self, *a, **kw):
        if a:
            _maybe_invalidate_sql_caches(a[0])
            if a[0].startswith(_STEP_STATE_SQL) and _step_state_same(self, *a):
                return self         # [2026-12-22] 화면을 열 때마다 같은 값을 다시 쓰던 것 — 쓰지 않아야 "안 바뀐 세이브"를 안다
        _retry_sqlite_op(object.__getattribute__(self, "_real").execute, *a, **kw)
        return self
    def executemany(self, *a, **kw):
        if a:
            _maybe_invalidate_sql_caches(a[0])
        _retry_sqlite_op(object.__getattribute__(self, "_real").executemany, *a, **kw)
        return self
    def executescript(self, *a, **kw):
        invalidate_intl_apps_cache()
        if _APSS_WATCH:
            _apss_bump()        # [2026-11 성능] 스크립트는 내용을 개별 판정할 수 없어 무조건 버린다
        if _AIP_WATCH:
            _aip_bump()
        # [2026-09] 스크립트는 통째로 실행돼 내용을 개별 판정할 수 없으니
        # match_results 쪽 캐시(league_day_map)도 무조건 버린다.
        if _MR_WRITE_HOOK is not None:
            try:
                _MR_WRITE_HOOK()
            except Exception:
                pass
        _retry_sqlite_op(object.__getattribute__(self, "_real").executescript, *a, **kw)
        return self
    # [2026-07 4차 수정] execute()는 락을 걸어도, 그 뒤에 이어지는
    # fetchone/fetchmany/fetchall(SELECT 결과를 실제로 SQLite에서 끌어오는
    # 단계)이 락 밖에서 돌면 "execute 끝~fetch 시작" 사이의 틈으로 다른
    # 스레드가 끼어들 수 있다. fetch류도 같은 락으로 감싸 그 틈을 없앤다.
    # [2026-07 5차 수정, 신민용 리포트: "abort due to ROLLBACK으로
    # standings_window에서 크래시났다"] fetch류는 지금까지 락만 걸고
    # _retry_sqlite_op(재시도)는 안 타고 있었다 — execute/executemany/
    # executescript는 이미 재시도 방어가 있는데, 그 뒤에 이어지는 fetch
    # 단계만 방어가 없어서, 워커 스레드가 롤백하는 바로 그 타이밍에 UI
    # 타이머의 fetchall()이 걸리면 재시도 없이 그대로 크래시로 이어졌다.
    # 이제 fetch류도 execute류와 동일하게 _retry_sqlite_op를 타게 한다.
    def fetchone(self, *a, **kw):
        return _retry_sqlite_op(object.__getattribute__(self, "_real").fetchone, *a, **kw)
    def fetchmany(self, *a, **kw):
        return _retry_sqlite_op(object.__getattribute__(self, "_real").fetchmany, *a, **kw)
    def fetchall(self, *a, **kw):
        return _retry_sqlite_op(object.__getattribute__(self, "_real").fetchall, *a, **kw)
    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, "_real"), name)
    def __iter__(self):
        # 반복도 fetch와 같은 이유로 락 안에서 완전히 리스트로 뽑아둔 뒤 반환
        # (지연 반복으로 락 밖에서 한 행씩 끌어오면 그 사이 다른 스레드가
        #  같은 커넥션에 끼어들 여지가 생긴다).
        with _pool_lock:
            return iter(list(object.__getattribute__(self, "_real")))
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False


class _PooledConn:
    """sqlite3.Connection 래퍼. close()는 무력화(재사용), execute/executemany/
    commit/cursor는 재시도 방어를 씌워서 위임."""
    __slots__ = ("_real",)
    def __init__(self, real):
        object.__setattr__(self, "_real", real)
    def close(self):
        # 풀 커넥션은 닫지 않는다(재사용). 트랜잭션 정리는 commit이 담당.
        pass
    def cursor(self, *a, **kw):
        real = object.__getattribute__(self, "_real")
        real_c = _retry_sqlite_op(real.cursor, *a, **kw)
        return _PooledCursor(real_c)
    def execute(self, *a, **kw):
        real = object.__getattribute__(self, "_real")
        if a:
            _maybe_invalidate_sql_caches(a[0])
        real_c = _retry_sqlite_op(real.execute, *a, **kw)
        return _PooledCursor(real_c)
    def executemany(self, *a, **kw):
        real = object.__getattribute__(self, "_real")
        if a:
            _maybe_invalidate_sql_caches(a[0])
        real_c = _retry_sqlite_op(real.executemany, *a, **kw)
        return _PooledCursor(real_c)
    def commit(self):
        real = object.__getattribute__(self, "_real")
        try:
            _retry_sqlite_op(real.commit)
        except sqlite3.OperationalError as e:
            if "no transaction is active" in str(e):
                return  # 이미 커밋된 것과 같은 상태 — 조용히 통과(데이터 손실 아님)
            raise
    # [2026-09 버그수정, 정적감사: "rollback/executescript만 래핑에서 빠져
    # 있었다"] 이 클래스는 execute/executemany/commit/cursor만 감싸고 있어서,
    # 정의되지 않은 rollback()은 __getattr__를 타고 생 커넥션으로 그대로
    # 흘러가 _pool_lock 밖에서 실행됐다 — 그런데 롤백은 그 커넥션의 pending
    # statement를 전부 리셋해버리므로, 다른 스레드가 execute~fetch 사이에
    # 있을 때 끼어들면 정확히 예전에 두 번 고쳤던 "abort due to ROLLBACK"
    # 크래시 시그니처가 된다(호출부: game_engine 개인수상 오류경로 5곳,
    # main.py 1곳). 가장 위험한 연산이 유일하게 무방비였던 셈이라 execute류와
    # 동일하게 락+재시도를 씌운다. executescript도 커서 래퍼에는 있는데
    # 커넥션 래퍼에만 빠져 있어 같이 맞춘다(캐시 무효화 포함).
    def rollback(self):
        real = object.__getattribute__(self, "_real")
        try:
            _retry_sqlite_op(real.rollback)
        except sqlite3.OperationalError as e:
            if "no transaction is active" in str(e):
                return  # 되돌릴 트랜잭션이 없음 — 이미 정리된 상태와 동일
            raise
    def executescript(self, *a, **kw):
        real = object.__getattribute__(self, "_real")
        invalidate_intl_apps_cache()
        if _AIP_WATCH:
            _aip_bump()         # [2026-11 성능] 스크립트는 내용을 개별 판정할 수 없어 무조건 올린다
        real_c = _retry_sqlite_op(real.executescript, *a, **kw)
        return _PooledCursor(real_c)
    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, "_real"), name)
    def __setattr__(self, name, value):
        setattr(object.__getattribute__(self, "_real"), name, value)
    # with 문 호환(혹시 쓰는 곳 대비): 진입/이탈 시 닫지 않음
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False

# [2026-09 신설, 성능 감사: "hist DB의 mmap 캡이 곧 넘친다"] PRAGMA
# mmap_size에 넣을 값을 DB 파일의 실제 크기에서 계산한다.
#
# 왜 고정 상수가 아니라 함수인가: 이 게임의 DB는 '한 번 만들어지고 끝'이
# 아니라 시즌이 갈수록 계속 커진다(history.db 실측: 15시즌 388MB, 연 +26MB).
# 고정 캡을 쓰면 언젠가 반드시 그 캡을 넘고, 넘는 순간 그 DB 조회 전체가
# mmap에서 일반 read()로 떨어지며 성능이 계단식으로 꺾인다. 파일 크기의
# 1.5배(다음 몇 시즌치 증가분까지 미리 확보)를 잡되,
#   - 최소 _MMAP_FLOOR(512MB): 지금까지의 동작을 절대 후퇴시키지 않기 위한 하한.
#     (파일이 아직 작아도 캐시 정책이 예전보다 나빠지는 일은 없게 한다)
#   - 최대 _MMAP_CAP(4GB): mmap은 '주소공간'만 예약할 뿐 물리 메모리를
#     실제로 점유하진 않지만(리눅스/윈도우 공통, 실제 상주는 접근한
#     페이지만), 그래도 무한정 키울 이유는 없으므로 상한을 둔다.
# 32비트 파이썬에서는 주소공간 자체가 좁아 큰 mmap이 실패할 수 있으므로
# sys.maxsize로 감지해 1GB로 제한한다. (mmap_size는 SQLite가 실패해도
# 조용히 일반 I/O로 폴백하는 '힌트'라 최악의 경우에도 안전하다.)
_MMAP_FLOOR = 512 * 1024 * 1024
_MMAP_CAP = 4 * 1024 * 1024 * 1024


def _calc_mmap_size(path: str) -> int:
    cap = _MMAP_CAP if sys.maxsize > 2 ** 32 else 1024 * 1024 * 1024
    try:
        size = os.path.getsize(path)
    except OSError:
        # 아직 파일이 없는 신규 세이브 — 하한값으로 시작한다.
        return min(_MMAP_FLOOR, cap)
    want = int(size * 1.5)
    return max(_MMAP_FLOOR, min(want, cap))


def _new_raw_conn():
    if USE_MEMORY_DB:
        _ensure_mem_anchor()
        # [백그라운드 처리 대비] check_same_thread=False: 시즌 전환처럼 무거운
        # 처리를 UI 메인 스레드가 아닌 QThread 워커에서 돌리기 위해 필요.
        # SQLite 자체는 (기본 빌드 기준) 스레드 간 커넥션 공유가 안전하지만,
        # 파이썬 sqlite3 모듈이 기본적으로 이를 막아둔 것뿐이라 이 플래그로 해제한다.
        # [전제] 이 앱은 '한 번에 한 스레드만 쓴다'(워커가 도는 동안 메인 스레드는
        # 진행 버튼이 비활성화돼 DB에 접근하지 않음) — 진짜 동시 쓰기는 없음을
        # UI 쪽에서 보장해야 한다. 여러 스레드가 동시에 write 하면 안전하지 않다.
        conn = sqlite3.connect(_MEM_URI, uri=True, timeout=30, check_same_thread=False)
    else:
        conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    # synchronous=NORMAL 은 연결별 설정. WAL(영구 설정)과 함께 매 commit fsync를
    # 생략해 commit 비용을 크게 줄인다. WAL+NORMAL 은 SQLite 공식 권장 조합.
    # (인메모리 DB는 애초에 디스크 fsync 자체가 없어 이 설정이 사실상 no-op이지만
    #  디스크 모드로 되돌렸을 때도 그대로 맞게 유지해둔다.)
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA synchronous=NORMAL")
    # [스케일 대비] 팀/경기 수가 늘어나도(20팀+ 리그, 일 단위 일정 등) 페이지 캐시를
    # 넉넉히 잡아 디스크 I/O를 줄인다. 파일 포맷과 무관한 연결별 설정이라 안전하게
    # 언제든 조절 가능. mmap은 읽기 위주 쿼리(리그 브라우저, 역대 기록 등)에 유리.
    # [2026-07 재조정, 신민용 리포트: "연도전환이 갈수록 느려진다"] match_results_archive는
    # 삭제 없이 매년 계속 쌓이기만 하는 테이블이라(수십 시즌 누적 시 DB 파일 자체가
    # 수백MB~GB 단위로 커짐), 예전 16MB 캐시/128MB mmap으로는 갈수록 캐시에 안 담기는
    # 비중이 늘어나 디스크 I/O가 계속 증가했다(연도전환 로그의 "아카이브이동"/
    # "완비판정조회" 단계가 해마다 조금씩 느려지던 원인 중 하나). 캐시/mmap을
    # 4배로 늘려 더 오래 캐시에 남아있게 한다.
    # [2026-09 신설, 진단용] 15년 장기실측(time_probe_longrun.py)에서
    # cl_matches/el_matches/ecl_matches/sc_matches/cup_matches/cwc_matches/
    # lower_cup_matches — 리그의 match_results와 달리 이 7개는 정리(prune)가
    # 없어 매년 계속 쌓이기만 함 — 를 읽는 "WHERE tournament_id=?" 쿼리
    # (인덱스 있음, 격리된 벤치마크로는 인덱스를 잘 타는 것도 확인함)가
    # 대상 토너먼트/경기 수는 15년 내내 그대로인데도 조회시간만 0.047s→
    # 0.466s(약 10배)로 늘었다. 같은 함수 안의 순수 파이썬 루프는 15년
    # 내내 평평했다(0.186~0.202s) — 즉 계산량이 아니라 "그 인덱스 페이지가
    # 캐시에 있느냐"의 문제일 가능성이 가장 높다. 바로 위 2026-07 주석과
    # 똑같은 병이지만 그때는 match_results_archive 하나였고 지금은 hist.db
    # (15년새 512MB→1,621MB)까지 커진 상태에서 이 7개 표가 정리 없이
    # 추가로 계속 쌓이는 중이라, 그때 늘려둔 64MB로도 다시 부족해진
    # 것으로 보인다. 순수 실험— 이 한 줄만 바꾸는 거라 로직/데이터는
    # 전혀 안 건드리며, time_probe_longrun.py로 재실측해서 SQL조회 성장
    # 곡선이 완만해지는지 확인한 뒤에만 유지/추가 조정한다(안 통하면
    # 그냥 되돌리면 그만).
    conn.execute("PRAGMA cache_size=-262144")   # 실험: 64MB → 256MB
    conn.execute("PRAGMA temp_store=MEMORY")   # 정렬/임시 테이블을 메모리에서 처리
    # [2026-09 수정, 성능 감사: "mmap 캡이 곧 넘친다"] 예전엔 여기 512MB
    # 고정값(PRAGMA mmap_size=536870912)이 박혀 있었다. 그런데 실측 세이브
    # (15시즌 경과)의 history.db가 이미 388MB이고 연간 약 26MB씩 늘어나므로,
    # 게임 내 시간으로 4~5년만 더 지나면 이 512MB 캡을 넘어선다 — 넘어서는
    # 순간부터 히스토리 조회(선수 검색·커리어 화면)가 mmap 구간 밖으로
    # 밀려나 일반 디스크 I/O로 전환되면서, 완만한 저하가 아니라 '절벽'처럼
    # 갑자기 느려진다. 고정 상수 대신 실제 파일 크기에 맞춰 동적으로 잡아
    # 그 절벽 자체를 없앤다(_calc_mmap_size 참고). mmap_size는 파일 포맷과
    # 무관한 연결별 읽기 성능 파라미터라 값이 바뀌어도 데이터/로직/결과에
    # 영향이 전혀 없다.
    conn.execute("PRAGMA mmap_size=%d" % _calc_mmap_size(DB_PATH))
    # [2026-08 신설, DB 분리] 선수 이력 2표(ai_player_ovr_history/
    # ai_player_position_history)가 사는 별도 파일을 이 연결에 'hist'로
    # 붙인다 — _history_db_path() 참고. ATTACH는 커넥션 단위라, 이
    # 함수가 만드는 라이브 커넥션(get_conn()의 유일한 실제 커넥션)에서
    # 딱 한 번만 붙이면 이후 모든 쿼리(get_conn()을 거치는 전부)가
    # hist.테이블명으로 접근 가능해진다. 파일이 없으면 SQLite가 처음
    # 쓰기 시점에 알아서 새로 만든다(신규 세이브와 동일하게 동작).
    # [주의] flush_to_disk()/load_from_disk()가 쓰는 별도의 '스냅샷
    # 전용' 커넥션(_pool_conn과 절대 안 섞이게 일부러 분리해둔 것)은
    # Connection.backup()만 호출하고 사용자 쿼리를 절대 안 돌리므로
    # hist를 붙일 필요가 없다 — 그리고 backup()은 인자를 안 주면
    # 'main' 스키마만 복사해 hist는 자동으로 제외된다(직접 재현해
    # 확인함) — 그래서 이 두 표가 이제 자동저장/시작로딩 복사 대상에서
    # 자연스럽게 빠진다.
    conn.execute("ATTACH DATABASE ? AS hist", (_history_db_path(),))
    # [2026-09 신설, 성능 감사] mmap_size는 '스키마별' 설정이라(PRAGMA
    # schema.mmap_size), main에 걸어둔 값이 나중에 ATTACH된 hist에까지
    # 확실히 적용된다는 보장이 없다. 그런데 정작 이 게임에서 가장 크고
    # 가장 읽기 위주인 파일은 main(game.db)이 아니라 hist(history.db,
    # ai_player_ovr_history/ai_player_position_history/ai_player_season_stats
    # — 실측 388MB, 427만행×2)다. hist에 명시적으로, 그리고 그 파일의
    # 실제 크기에 맞춰 걸어준다.
    try:
        conn.execute("PRAGMA hist.mmap_size=%d" % _calc_mmap_size(_history_db_path()))
    except sqlite3.OperationalError:
        pass
    # [2026-09 신설, 성능 감사 후속] 위 mmap_size와 완전히 같은 함정이
    # cache_size/synchronous/journal_mode에도 있었다 — 이 셋도 전부
    # '스키마별' 설정이라 위에서 스키마 없이 건 PRAGMA는 main에만 걸린다.
    # 그런데 main은 USE_MEMORY_DB=True면 인메모리라 페이지 캐시도 저널도
    # fsync도 아무 의미가 없고, 정작 실제 디스크 파일이자 매 시즌 전환의
    # 무거운 쓰기가 전부 몰리는 hist(history.db)는 SQLite 기본값 그대로
    # 방치돼 있었다 — 실측: cache 2MB, journal_mode=delete, synchronous=2
    # (FULL). 즉 커밋마다 롤백 저널을 만들고 fsync까지 하고 있었다.
    # 아래 init_db 끝의 WAL 설정 블록이 이걸 못 잡은 이유도 같다 — 그
    # 블록은 if not USE_MEMORY_DB 안이라 인메모리 모드에선 통째로 스킵된다.
    #
    # 셋 다 파일 포맷·데이터·로직과 무관한 성능 파라미터이고, main에 이미
    # 적용 중인 것과 같은 값(WAL+NORMAL은 SQLite 공식 권장 조합)을 hist에도
    # 똑같이 걸어줄 뿐이다. 저장되는 기록의 내용은 전혀 달라지지 않는다.
    try:
        conn.execute("PRAGMA hist.cache_size=-262144")   # [2026-09 실험, 위 main과
        # 같은 이유] 256MB — hist.db가 main보다 훨씬 크고(15년 실측
        # 512MB→1,621MB) 더 빨리 자라는 쪽이라, _collect_all_league_
        # candidates의 hist SCAN(개인수상산정, 기존에 이미 "25~30시즌
        # 넘으면 역전" 예측해둔 그 문제)에도 같은 방향으로 도움이 될
        # 가능성이 있어 함께 올려서 실험한다.
        conn.execute("PRAGMA hist.synchronous=NORMAL")
    except sqlite3.OperationalError:
        pass
    # journal_mode만은 환경(네트워크 드라이브·OneDrive 동기화 폴더 등)에
    # 따라 WAL 전환이 거부될 수 있다 — 실패해도 기존 delete 저널로 그대로
    # 정상 동작하므로 조용히 넘어간다. history.db는 파일 단위로 복사·이동
    # 하는 경로가 전혀 없어(ATTACH해서 제자리에서만 쓴다 — flush_to_disk/
    # load_from_disk의 backup()은 main 스키마 전용) -wal/-shm 동반 파일이
    # 생겨도 세이브 취급에 문제가 없다.
    try:
        conn.execute("PRAGMA hist.journal_mode=WAL")
    except sqlite3.OperationalError:
        pass
    # [2026-09 신설, 신민용 리포트: "국대 선발이 그냥 OVR순이면 노화 재설계
    # 이후 40대가 여러 명 뽑히는 이상한 상황이 생길 수 있다"] 포지션군·
    # 나이대·전성기(peak_ovr) 기반 선발 점수(constants.intl_selection_score)를
    # SQL에서 직접 ORDER BY로 쓸 수 있도록 커스텀 함수로 등록한다 —
    # get_country_squad_players() 참고. 커넥션마다(=풀에 딱 하나뿐인 라이브
    # 커넥션 기준 1회) 등록하면 이후 모든 쿼리에서 재사용 가능.
    try:
        from constants import intl_selection_score as _intl_score_fn
        conn.create_function("intl_score", 4, _intl_score_fn, deterministic=True)
    except (sqlite3.OperationalError, sqlite3.NotSupportedError):
        pass  # 아주 오래된 sqlite3(3.8 미만 등) 환경 방어 — 실패해도 폴백 없이 그냥 스킵
    return conn

# [2026-08 신설, 신민용 리포트: "1986년으로 시작하면 국제대회가 하나도 안
# 열린다"] GAME_START_YEAR가 새 선수 생성 화면에서 선택 가능해졌는데,
# intl_engine.py는 WC_START_YEAR 등을 constants.py가 "임포트되는 그 순간"의
# GAME_START_YEAR(하드코딩된 기본값 2000)로 한 번 계산해서 고정값으로 갖고
# 있었다 — 실제로 플레이어가 1986년을 선택해도 이 계산엔 전혀 반영이 안 돼,
# 대회 개최년도 판정이 계속 "2000년 기준"으로만 이뤄졌다. 실제로 선택한
# 시작연도를 meta 테이블에 저장해두고, intl_engine.py가 매번 이 값을 기준으로
# 대회 시작년도를 다시 계산하게 한다. 세션당 1번만 DB에서 읽고 이후엔
# 캐시(_game_start_year_cache)로 재사용 — 메타 조회를 매주 반복하지 않는다.
_game_start_year_cache = None


def get_game_start_year():
    """실제로 이번 세이브가 선택한 시작 연도(meta.game_start_year). 없으면
    (예: 이 패치 이전 세이브) constants.GAME_START_YEAR로 폴백한다."""
    global _game_start_year_cache
    if _game_start_year_cache is not None:
        return _game_start_year_cache
    conn = get_conn()
    row = conn.execute("SELECT value FROM meta WHERE key='game_start_year'").fetchone()
    if row and row["value"]:
        try:
            _game_start_year_cache = int(row["value"])
            return _game_start_year_cache
        except (TypeError, ValueError):
            pass
    from constants import GAME_START_YEAR
    _game_start_year_cache = GAME_START_YEAR
    return _game_start_year_cache


def set_game_start_year(year: int):
    """새 선수 생성 시(create_player) 실제 선택된 시작 연도를 영구 저장하고
    캐시를 갱신한다."""
    global _game_start_year_cache
    conn = get_conn()
    conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('game_start_year', ?)",
                 (str(year),))
    conn.commit()
    _game_start_year_cache = year


_world_salt_cache = None


def get_world_salt():
    """[2026-09 신설, NumPy 난수 결정화] 이 세이브(월드) 고유의 32비트 salt.

    game_engine._make_season_estimate_rng이 파생 시드를 만들 때 섞어 쓴다 —
    salt가 없으면 서로 다른 세이브가 같은 연도·같은 대회에서 똑같은 난수열을
    받게 되므로, 월드마다 한 번 정해서 meta에 박아둔다. meta는 이미 key/value
    표라 새 행 하나면 되고 스키마 변경이 없다(get_game_start_year과 같은 패턴).

    [중요] 이 값은 반드시 '세이브 내용의 순수 함수'여야 한다. os 엔트로피나
    시각으로 만들면 같은 세이브를 두 번 돌릴 때마다 값이 달라져서, 이 수정이
    없애려는 비결정성을 그대로 되살린다. 그래서 아래 _derive_world_salt는
    DB에 이미 있는 값만 읽어 crc32로 접는다 — 같은 세이브 사본이면 몇 번을
    계산해도 같은 값이 나온다. 한 번 계산하면 meta에 저장되므로 그 뒤로는
    로스터가 바뀌어도 값이 고정된다(언제 처음 계산했는지가 이후에 영향을
    주지 않는다).

    구세이브(이 키가 없는 세이브)도 같은 경로로 처음 읽힐 때 확정된다.
    월드 간 유일성은 초기 로스터(무작위 생성)에서 나온다."""
    global _world_salt_cache
    if _world_salt_cache is not None:
        return _world_salt_cache
    conn = get_conn()
    row = conn.execute("SELECT value FROM meta WHERE key='world_salt'").fetchone()
    if row and row["value"]:
        try:
            _world_salt_cache = int(row["value"]) & 0xFFFFFFFF
            return _world_salt_cache
        except (TypeError, ValueError):
            pass
    salt = _derive_world_salt(conn)
    conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('world_salt', ?)",
                 (str(salt),))
    conn.commit()
    _world_salt_cache = salt
    return salt


def _derive_world_salt(conn):
    """세이브 내용만으로 32비트 salt를 만든다(엔트로피·시각 사용 금지 —
    get_world_salt 주석 참고). 시작 연도 + 내 선수 신원 + ai_players 앞
    500명의 (id, 이름, OVR)을 이어붙여 crc32로 접는다. 선수 생성은 월드마다
    무작위라 이 지문이 월드를 가른다. game_engine._make_goal_seed이 내장
    hash() 대신 crc32를 쓰는 것과 같은 이유로(PYTHONHASHSEED 무관) crc32다."""
    import zlib
    parts = [f"start={get_game_start_year()}"]
    try:
        r = conn.execute(
            "SELECT name, birth_year, nationality FROM my_player LIMIT 1").fetchone()
        if r:
            parts.append(f"me={r['name']}|{r['birth_year']}|{r['nationality']}")
    except Exception:
        pass
    try:
        for r in conn.execute(
                "SELECT id, name, ovr FROM ai_players ORDER BY id LIMIT 500"):
            parts.append(f"{r['id']}|{r['name']}|{r['ovr']}")
    except Exception:
        pass
    return zlib.crc32("\x1f".join(parts).encode("utf-8")) & 0xFFFFFFFF


def seed_initial_ovr_history(year):
    """[2026-08 신설, 신민용 리포트: "선수 검색 소속팀 대회 기록에 OVR이
    2000/2001/2002년 다 비어있다 — 기록되는 경우도 있고 안 되는 경우도
    있다"] ai_player_ovr_history는 지금까지 매 시즌 종료(ai_lifecycle.
    run_ai_offseason)에서만 채워졌다 — 그런데 그 세이브의 첫 해(게임
    시작 연도, 시즌 전환이 한 번도 일어나기 전)는 채워 넣을 계기 자체가
    없어서 항상 영구히 빈칸이었다(모든 선수, 매 세이브 공통 — "기록되는
    해가 있고 안 되는 해가 있다"던 현상의 절반은 이거였다. 나머지 절반은
    은퇴 대체로 시즌 중 새로 태어난 신인의 데뷔 연도가 archive 안 되던
    별도 버그 — ai_lifecycle.run_ai_offseason에서 함께 수정).

    실제 게임 시작(캐릭터 생성 완료, game_engine.set_game_start_year 직후)
    시점에 이미 생성돼 있는 전세계 ai_players를 그 시작 연도로 한 번
    아카이브해서 이 빈틈을 메운다 — game_engine.py가 set_game_start_year
    바로 다음에 호출한다."""
    conn = get_conn()
    rows = conn.execute("SELECT id, ovr FROM ai_players").fetchall()
    if rows:
        conn.executemany(
            "INSERT OR REPLACE INTO hist.ai_player_ovr_history(player_id, year, ovr) VALUES (?,?,?)",
            [(r["id"], year, r["ovr"]) for r in rows])
        update_ai_best_ovr(conn)
        conn.commit()
        # [2026-09 신설] 시작 연도 이력을 방금 깔았으므로 career_years도
        # 같이 맞춰둔다(전원 1년) — 안 하면 새 세이브 첫 해 동안만 경력
        # 필터가 0으로 보인다.
        refresh_career_years(conn)
        # [2026-09 신설, 신민용 리포트: "새 선수 생성할 때 멈춘다"의 후속]
        # hist 4표는 PK가 (year, player_id)라, player_id만으로 거는 조회는
        # SQLite가 skip-scan을 골라야 빠르고 그 판단은 sqlite_stat1에
        # 의존한다. 그런데 마이그레이션은 세이브 생성 직후(표가 비어 있을
        # 때) 돌아서 통계 행이 아예 안 생긴다 — 새 세이브에서 이력이 처음
        # 채워지는 지점이 바로 여기이므로, 이 순간 한 번 통계를 만들어준다
        # (실측 0.05초). 이건 어디까지나 보조 장치다: 이 프로젝트의 조회는
        # 전부 연도 조건을 명시하거나 GROUP BY 한 번으로 바꿔놔서 통계가
        # 없어도 느려지지 않는다(refresh_career_years 주석 참고).
        try:
            conn.execute("ANALYZE hist")
            conn.commit()
        except sqlite3.OperationalError:
            pass


def refresh_career_years(conn=None, retirement_year=None) -> float:
    """[2026-09 신설, 성능 감사 5위] ai_players / ai_players_retired 의
    career_years 컬럼을 hist.ai_player_ovr_history 기준으로 다시 계산한다.

    값의 정의는 world_browser._annotate_career_span / 기존 "경력(년)" 필터와
    글자 그대로 같다 — "ai_player_ovr_history에 이 선수 id로 쌓인 행 수"
    (PK가 (player_id, year)라 한 해당 한 행 = 뛴 시즌 수). 그래서 이 컬럼을
    쓰도록 필터를 바꿔도 검색 결과는 100% 동일하다.

    왜 '증가 카운터'가 아니라 '재계산'인가: 이력 INSERT가 세 군데
    (ai_lifecycle.run_ai_offseason의 시즌 아카이브 / 같은 함수의 신규 선수
    아카이브 / database.seed_initial_ovr_history)에서 INSERT OR REPLACE로
    일어나는데, REPLACE는 이미 있는 (player_id, year) 행을 덮어쓸 뿐 행 수를
    늘리지 않는다 — 단순히 +1 하는 카운터로 두면 같은 해를 두 번 기록하는
    경로(여러 해를 한 번에 진행하다 중간 예외로 재시도되는 경우 등)에서
    조용히 어긋난다. 매 시즌 한 번, 실제 이력을 기준으로 다시 세면 어긋날
    여지 자체가 없고(자가 치유), 비용도 (player_id, year) PK 인덱스의 범위
    스캔 × 선수 수라 시즌 전환 전체에 비하면 미미하다.

    retirement_year를 주면 ai_players_retired는 그 해에 은퇴한 선수만
    갱신한다 — 은퇴 후에는 이력이 더 쌓이지 않으므로 과거 은퇴자를 매번
    다시 셀 이유가 없다. None이면 은퇴 선수 전체를 재계산한다(최초 백필용).
    반환값은 소요 시간(초) — [PERF] 로그용."""
    _t0 = time.perf_counter()
    own = conn is None
    if own:
        conn = get_conn()
    c = conn.cursor()
    try:
        # [2026-09 재작성, 신민용 리포트: "새 선수 생성할 때 멈춘다"]
        # 예전엔 선수 한 명당 상관 서브쿼리를 하나씩 돌렸다:
        #     UPDATE ai_players SET career_years =
        #       (SELECT COUNT(*) FROM hist.ai_player_ovr_history h
        #        WHERE h.player_id = ai_players.id)
        # PK가 (player_id, year)일 때는 그 서브쿼리가 인덱스 탐색이라
        # 빨랐지만, PK를 (year, player_id)로 바꾼 뒤로는 player_id가
        # 선행키가 아니라서 SQLite가 skip-scan을 쓸 수 있어야만 빠르다 —
        # 그런데 skip-scan은 sqlite_stat1(ANALYZE 결과)이 있어야 선택되고,
        # 새 세이브는 표가 비어 있을 때 ANALYZE가 도는 바람에 통계가
        # 비어 있다. 그 상태에서는 서브쿼리 하나하나가 전체 스캔이 되어
        # 26만 명 × 26만 행 = 사실상 무한 정지가 됐다.
        #
        # 통계에 기대지 않도록 아예 형태를 바꾼다: 이력을 GROUP BY로 한 번만
        # 훑어 선수별 개수를 만든 뒤 그대로 써 넣는다. 스캔이 선수 수만큼이
        # 아니라 딱 한 번이므로 PK 순서와 통계 유무에 전혀 영향받지 않고,
        # 예전 스키마에서도 이쪽이 더 빠르다.
        # [2026-09 버그수정, 96차] OVR 이력은 이제 비동기 writer 큐로 쓰인다
        # (run_ai_offseason이 바로 직전에 "이번 시즌 신규 선수 데뷔연도" 행을
        # history_enqueue하고 곧장 이 함수를 부른다). 여기서 기다리지 않으면
        # 워커가 아직 못 쓴 행이 COUNT에서 빠져, 타이밍에 따라 신인 경력이
        # 0년으로 남는 경합이 있었다(멀티코어일수록 잘 드러남). 읽기 전에 큐를
        # 비워 항상 같은 결과가 나오게 한다.
        try:
            history_sync_for_read()   # [2026-11-01 비동기 기록 경합 수정] 커밋 + 대기(예전 history_drain)
        except Exception as _e:
            print(f"[PERF] refresh_career_years: history_drain 실패(계속 진행): {_e}")
        counts = c.execute(
            "SELECT player_id, COUNT(*) FROM hist.ai_player_ovr_history "
            "GROUP BY player_id").fetchall()
        count_by_pid = {r[0]: r[1] for r in counts}
        # [2026-09 성능, 96차] 예전엔 (1) 전원을 0으로 한 번 쓰고 (2) 전원을
        # 다시 실제 값으로 썼다 — career_years에 인덱스가 걸려 있어 26만 행을
        # 두 번씩 인덱스까지 고쳐 쓰는 셈이었다. 은퇴 선수 쪽은 "올해 은퇴자만"
        # 갱신한다면서 역대 전 선수 수(매년 +1.5만)만큼 executemany를 돌렸다.
        # 최종 값의 정의(= 이력 행 수, 없으면 0)는 그대로 두고, 현재 값과
        # 다른 행만, 대상 행만 쓴다 — 결과 테이블 상태는 예전과 완전히 같다.
        _upd = [(count_by_pid.get(r[0], 0), r[0]) for r in c.execute(
            "SELECT id, career_years FROM ai_players").fetchall()
            if (r[1] or 0) != count_by_pid.get(r[0], 0) or r[1] is None]
        if _upd:
            c.executemany("UPDATE ai_players SET career_years=? WHERE id=?", _upd)
        if retirement_year is None:
            _rq = c.execute("SELECT id, career_years FROM ai_players_retired").fetchall()
        else:
            _rq = c.execute("SELECT id, career_years FROM ai_players_retired "
                            "WHERE retirement_year = ?", (retirement_year,)).fetchall()
        _upd_r = [(count_by_pid.get(r[0], 0), r[0]) for r in _rq
                  if (r[1] or 0) != count_by_pid.get(r[0], 0) or r[1] is None]
        if _upd_r:
            c.executemany("UPDATE ai_players_retired SET career_years=? WHERE id=?", _upd_r)
        conn.commit()
    except sqlite3.OperationalError as e:
        # 컬럼이 아직 없는 아주 오래된 세이브 등 — 검색 필터 쪽에 폴백이
        # 있으므로 게임 진행 자체를 막지는 않는다.
        print(f"[PERF] refresh_career_years 건너뜀: {e}")
    return time.perf_counter() - _t0


# [2026-09 신설, 성능 감사 5위] 기존 세이브 1회성 백필 — 위 ALTER TABLE로
# 컬럼만 생기면 전부 0이라, 그대로 두면 "경력 0~99년" 기본 필터가 갑자기
# 아무도 안 걸리는 것처럼 보인다. init_db()에서 세이브당 딱 한 번 전수
# 재계산해 채운다(그 뒤엔 매 시즌 전환의 refresh_career_years가 유지).
def _migrate_managers():
    """[2026-09 신설 — 감독 시스템 ①단계] 감독이 아직 없는 팀마다 현재
    감독을 하나씩 만들어 team_managers로 연결하고, teams.tactic_tendency를
    그 감독의 style_attack으로 이관한다.

    ── 멱등성 ────────────────────────────────────────────────────
    "현재 감독(end_year IS NULL)이 없는 팀"만 처리한다. 매 init_db마다
    호출되지만 두 번째부터는 대상이 0건이라 사실상 공짜다. 새로 승격/
    창단되어 나중에 들어온 팀도 자동으로 다음 실행 때 감독을 갖는다.

    ── 결정성: 전역 random을 절대 건드리지 않는다 ────────────────
    이 게임은 "같은 세이브 + 같은 시드 → 같은 결과"를 QA로 검증한다
    (tools/verify_determinism.py). 마이그레이션이 전역 random을 한 번이라도
    소비하면 그 뒤 모든 경기의 난수열이 통째로 밀려서, ①단계의 절대 조건인
    "경기 결과 불변"이 즉시 깨진다. 그래서 여기서는 random 모듈을 쓰지 않고
    random.Random 인스턴스를 팀마다 새로 만들어 쓴다 — 전역 상태와 완전히
    분리되고, 시드가 (월드 salt, team_id)의 순수 함수라 같은 세이브를 몇 번
    돌려도 같은 감독이 나온다.

    ── 이관 규칙 ────────────────────────────────────────────────
      style_attack  ← teams.tactic_tendency 를 **그대로** 복사(척도 동일).
                      tactic_tendency가 비어있는 구세이브 행만 BALANCED.
      style_buildup ← 새 축이라 원본이 없다. 가중 랜덤(상수 참고).
      style_press   ← 같음.
      manager_type  ← 내 소속팀이면 my_player.manager_type을 그대로 써서
                      기존 감독과 동일 인물이 되게 한다(안 그러면 ②에서
                      읽는 쪽을 옮기는 순간 내 팀 감독 성향이 바뀐다).
                      그 외 팀은 MANAGER_TYPE_WEIGHTS 가중 랜덤.
      start_year    ← 현재 시즌. 실제 부임 시점을 알 방법이 없으므로
                      "이 세이브에서 감독 이력이 시작된 해"로 잡는다.
    """
    from constants import (TACTIC_TENDENCIES, MANAGER_TYPE_LIST,
                           MANAGER_CONTRACT_YEARS_MAX, get_country_league_grade,
                           manager_job_level, manager_career_floor,
                           manager_domestic_prob, manager_foreign_nat_weight)
    from data.prestige_clubs import prestige_level
    import zlib

    def _job_level(country, tier, tname):
        """constants.manager_job_level에 그대로 위임한다. 예전엔 같은 식을
        여기 복사해 뒀는데(ai_lifecycle을 import하면 순환), 그 복제 때문에
        SS 등급 누락 버그를 두 곳에 똑같이 고쳐야 했다."""
        return manager_job_level(
            get_country_league_grade(country or ""), tier,
            prestige_level(country, tname) if country else 0)

    conn = get_conn()
    try:
        todo = conn.execute(
            """SELECT t.id, t.name, t.tactic_tendency, c.name AS country,
                      lg.tier AS tier
               FROM teams t
               LEFT JOIN countries c ON c.id = t.country_id
               LEFT JOIN leagues lg ON lg.id = t.league_id
               WHERE NOT EXISTS (SELECT 1 FROM team_managers tm
                                 WHERE tm.team_id = t.id AND tm.end_year IS NULL)
                 AND t.join_league_id IS NULL""" + _VY_and_not_vt(conn)     # [2026-12-23] 창설 준비 중 구단은 구단주가 뽑는다
            + " ORDER BY t.id").fetchall()   # [2026-11-22 1단계] 가상 유스 팀엔 감독 없음
        if not todo:
            return 0

        _t0 = time.time()
        # [2026-09 버그수정] season_state가 비어 있는 경로가 실제로 있다 —
        # 새 게임 생성(reset_game_data → init_db)은 월드(teams)는 남긴 채
        # season_state를 비운 상태로 여기를 지나간다. 그때 이 줄이 처음
        # 평가되면서 예전 코드는 GAME_START_YEAR를 모듈 스코프에서 찾다가
        # NameError로 죽었다(이 파일은 그 상수를 함수 안에서 지역 import
        # 한다). 같은 파일의 정식 접근자를 쓴다 — 세이브가 고른 시작 연도를
        # 존중하고, 없으면 constants 기본값으로 폴백하므로 예외가 안 난다.
        row = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()
        if row and row["current_year"]:
            year = int(row["current_year"])
        else:
            year = get_game_start_year()
        salt = get_world_salt()

        # 내 팀 감독은 기존 my_player.manager_type을 그대로 승계한다.
        my_tid, my_mtype = 0, ""
        try:
            mp = conn.execute(
                "SELECT current_team_id, manager_type FROM my_player LIMIT 1").fetchone()
            if mp:
                my_tid = int(mp["current_team_id"] or 0)
                my_mtype = (mp["manager_type"] or "").strip()
        except sqlite3.OperationalError:
            pass

        _valid_attack = set(TACTIC_TENDENCIES)
        mgr_rows, link_rows, init_extras = [], [], []
        _nat_cache = {}
        for r in todo:
            tid = int(r["id"])
            # 팀마다 독립된 RNG — 전역 random은 건드리지 않는다.
            rng = random.Random(zlib.crc32(f"mgr:{salt}:{tid}".encode("utf-8")))

            # ①의 핵심: 기존 팀 전술 성향을 그대로 감독에게 옮긴다.
            attack = (r["tactic_tendency"] or "").strip()
            if attack not in _valid_attack:
                attack = "BALANCED"
            # 내 팀이면 기존 my_player.manager_type을 승계.
            mtype = my_mtype if (tid == my_tid and my_mtype in MANAGER_TYPE_LIST) else None
            # [2026-10] 군팀 감독은 국적을 "군대"가 아니라 대한민국으로.
            # [2026-10 감독 국적 — 세계 최초 생성] 감독 시장과 같은 자국/외국 규칙.
            _jl = _job_level(r["country"], r["tier"], r["name"])
            _pr = prestige_level(r["country"], r["name"]) if r["country"] else 0
            _nat = seed_manager_nationality(
                conn, r["country"], _jl, salt, f"club:{tid}",
                manager_domestic_prob(r["country"], r["tier"], _pr),
                manager_foreign_nat_weight, _nat_cache)
            mgr_rows.append(build_manager_row(
                rng, _nat, year, style_attack=attack, manager_type=mtype))
            # [2026-09 — ③-b] 계약·경력 초기값. 계약 만료 연도를 흩어두지
            # 않으면 첫 시즌 전환에 **전원이 동시에 계약 만료**가 되어 감독
            # 시장이 한 해에 통째로 뒤집힌다.
            init_extras.append((year + rng.randint(1, MANAGER_CONTRACT_YEARS_MAX), _jl))
            link_rows.append(tid)

        cur = conn.cursor()
        # executemany는 lastrowid를 보장하지 않는다(파이썬 버전에 따라 None).
        # 그래서 배치 직전의 MAX(id)를 기억해뒀다가, 삽입 후 "그보다 큰 id"를
        # 순서대로 다시 읽어 팀과 짝짓는다 — 역산보다 확실하고, 중간에 다른
        # INSERT가 끼어들었더라도 실제 값으로 맞춰진다.
        base_id = cur.execute(
            "SELECT COALESCE(MAX(id), 0) FROM managers").fetchone()[0]
        cur.executemany(MANAGER_INSERT_SQL, mgr_rows)
        assign_manager_codes(cur)   # [2026-09] 감독 코드(MG…) 백필
        new_ids = [r[0] for r in cur.execute(
            "SELECT id FROM managers WHERE id > ? ORDER BY id", (base_id,)).fetchall()]
        if len(new_ids) != len(link_rows):
            conn.rollback()
            print(f"[MIGRATE] 감독 이관 중단 — 생성 {len(new_ids)}명 vs 팀 "
                  f"{len(link_rows)}개 불일치")
            return 0
        cur.executemany(
            """INSERT INTO team_managers(team_id, manager_id, start_year, end_year,
                                          job_kind, country_id, job_level, contract_log)
               VALUES(?,?,?,NULL,'club',NULL,?,?)""",
            [(tid, new_ids[i], year, init_extras[i][1],
              f"{year}:{int(init_extras[i][0] or 0)}" if init_extras[i][0] else "")
             for i, tid in enumerate(link_rows)])
        # [2026-09 — ③-c] recent_level/best_level_year도 같이 심는다. 안 심으면
        # 세계 최초 시즌에 전원이 recent_level=0이라 하한이 0이 되고, 첫
        # 시장에서 5대 리그 감독이 하부 리그로 떨어지는 게 허용돼버린다.
        # reputation은 0에서 시작해 실적으로 쌓는다(가짜 실적을 심지 않는다).
        cur.executemany(
            "UPDATE managers SET contract_until=?, status='club', "
            "career_best_level=?, clubs_managed=1, recent_level=?, "
            "best_level_year=?, career_floor=? WHERE id=?",
            [(init_extras[i][0], init_extras[i][1], init_extras[i][1],
              year, manager_career_floor(init_extras[i][1], 0.0, 0),
              new_ids[i])
             for i in range(len(new_ids))])
        conn.commit()
        print(f"[MIGRATE] 감독 생성 {len(mgr_rows)}명 / 팀 연결 완료 "
              f"{time.time() - _t0:.2f}s")
        return len(mgr_rows)
    except sqlite3.OperationalError as e:
        # 구세이브에 countries/season_state가 아직 없는 등 예외적 상황 —
        # 감독은 ①단계에서 아무도 안 읽으므로 실패해도 게임은 그대로 돈다.
        print(f"[MIGRATE] 감독 이관 건너뜀: {e}")
        return 0
    finally:
        conn.close()


def _migrate_national_managers():
    """[2026-09 신설 — ③-d] 대표팀 감독이 없는 나라에 초기 감독을 심는다.
    실제 로직은 national_manager.seed_national_managers에 있고, 여기서는
    init_db 순서에 끼워 넣기만 한다(클럽 쪽 _migrate_managers와 같은 위치).
    감독 표가 없는 구세이브에서도 조용히 넘어간다."""
    try:
        from manager import national_manager
        return national_manager.seed_national_managers()
    except Exception as e:
        print(f"[MIGRATE] 대표팀 감독 시드 건너뜀: {e}")
        return 0


def _migrate_national_manager_ability_v2():
    """[2026-10 신설 — 대표팀 감독 능력 기준을 클럽과 통일, 신민용 확정] 1회성.

    예전엔 대표팀 감독 능력을 "국대 등급 자리 수준"을 팀 OVR 눈금으로 환산한 값
    (F급 ≈ 70대) 기준으로 만들었는데, 실제 F급 대표팀 베스트11은 45~53이라 같은
    식(감독 능력 vs 베스트11)으로 경기 보정을 넣으면 약소국 전체가 일괄 +1.75를
    받는다. 이제 기준은 클럽처럼 "그 나라 베스트11 평균"이다.

    현직 대표팀 감독의 능력을 **기존 자리와의 관계를 유지한 채** 새 기준으로 옮긴다:
        새 능력 = 기존 능력 − 기존 기준값(등급 환산) + 새 기준값(베스트11)
    숨은 상한(잠재력)도 같은 폭만큼 옮긴다(여유 폭 유지). 능력이 아직 없는
    감독(구세이브 첫 실행)은 건너뛴다 — 뒤이은 _migrate_manager_abilities가 새
    기준으로 바로 만든다(그래서 init_db에서 반드시 그보다 먼저 호출).
    새 게임은 reset_game_data가 새 기준으로 만든 뒤 이 키를 찍어 다시 돌지 않는다."""
    conn = get_conn()
    try:
        c = conn.cursor()
        if c.execute("SELECT value FROM meta WHERE key='mgr_nat_ability_v2'").fetchone():
            return 0
        from manager import manager_ability as _mab
        from constants import (national_job_level, get_country_grade,
                               MANAGER_ABILITY_MIN, MANAGER_ABILITY_MAX)
        rows = c.execute(
            """SELECT m.id, c.name, COALESCE(m.manager_ability, 0),
                      COALESCE(m.manager_potential, 0)
               FROM national_team_managers n
               JOIN countries c ON c.id = n.country_id
               JOIN managers m ON m.id = n.manager_id
               WHERE n.end_year IS NULL AND COALESCE(m.manager_ability, 0) > 0
               ORDER BY m.id""").fetchall()
        ups, deltas = [], []
        if rows:
            lv2ovr = _mab._level_to_ovr_fn(_mab._team_meta(c), _mab.team_ovr_map(c))
            for mid, cn, ab, pot in rows:
                new_req = get_country_best_xi_ovr(cn, min_count=8)
                if new_req is None:
                    continue
                old_req = lv2ovr(national_job_level(get_country_grade(cn)))
                d = float(new_req) - float(old_req)
                na = int(max(MANAGER_ABILITY_MIN, min(MANAGER_ABILITY_MAX, round(ab + d))))
                npot = int(max(na, min(MANAGER_ABILITY_MAX, round((pot or ab) + d))))
                ups.append((na, npot, mid))
                deltas.append(na - ab)
        if ups:
            c.executemany("UPDATE managers SET manager_ability=?, manager_potential=? WHERE id=?", ups)
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('mgr_nat_ability_v2','1')")
        conn.commit()
        if ups:
            print(f"[MIGRATE] 대표팀 감독 능력 기준 통일: {len(ups)}명 재산정 "
                  f"(변화 평균 {sum(deltas) / len(deltas):+.1f}, 최소 {min(deltas):+d}, "
                  f"최대 {max(deltas):+d})")
        return len(ups)
    except Exception as e:
        print(f"[MIGRATE] 대표팀 감독 능력 기준 통일 건너뜀: {e}")
        return 0
    finally:
        conn.close()


def _migrate_manager_tier_scale_v1():
    """[2026-10 ⑤ 하향 문제 — 부수 배수 6~8부 분리, 신민용 확정] 1회성.

    constants.MANAGER_JOB_TIER_MULT가 5부 이하 일괄 0.22에서 6~8부 0.17/0.13/0.10으로 나뉘었다.
    기존 세이브의 **무직 감독**(status='free', 은퇴 아님)만 recent_level·career_best_level을 새
    눈금으로 옮긴다. 현직은 다음 시즌 정산이 지금 직장 수준으로 recent_level을 다시 쓰므로 그대로
    두고, 과거 재임 기록(team_managers.job_level)·은퇴 감독도 건드리지 않는다.

    재임 하나의 새 수준 판정(옛 값을 비율로 곱하지 않는다):
      · 기록된 job_level이 옛 "5부 이하 공통 값"(그 팀 나라 등급·명문 기준)이 아니면 1~4부 자리라
        두 눈금이 같다 → 그대로.
      · 옛 공통 값이거나 기록이 없으면(신인 첫 재임): 그 팀이 **지금도 5부 이하**면 지금 부수로
        새 수준을 계산한다. 지금 4부 이상(그 뒤 승격)이면 당시 부수를 알 수 없다 → 옛 값 보존
        (기록 없는 재임은 '판정 불가').
      · 대표팀 재임은 눈금이 안 바뀌었으니 그대로.
    recent_level: 마지막 직장이 클럽이고, 저장값이 그 재임의 옛 값과 같을 때만 새 값으로.
    career_best_level: 저장값이 재임들 옛 값의 최고와 같고 판정 불가 재임이 없을 때만 새 최고로.
    최고 재임이 바뀌면 best_level_year도 그 재임의 마지막 해로. 두 값은 절대 올라가지 않는다.
    career_floor(저장값 — 판정에는 안 쓰이고 런타임에 manager_career_floor로 다시 잰다)는 새
    recent_level로 다시 계산해 둔다. 새 게임은 reset_game_data가 이 키를 찍어 다시 돌지 않는다."""
    conn = get_conn()
    try:
        c = conn.cursor()
        if c.execute("SELECT value FROM meta WHERE key='mgr_tier_scale_v1'").fetchone():
            return 0
        import constants as _C
        from constants import get_country_league_grade, manager_career_floor
        from data.prestige_clubs import prestige_level

        def _lv(grade, tier, pr, mult):
            base = _C.MANAGER_JOB_LEAGUE_GRADE_LEVEL.get(grade or "F", 10.0)
            ti = max(1, int(tier or 1))
            m = mult[min(ti, len(mult)) - 1]
            pb = _C.MANAGER_JOB_PRESTIGE_BONUS[max(0, min(3, int(pr or 0)))]
            return max(1.0, min(_C.MANAGER_JOB_LEVEL_CAP, base * m + pb))

        old_mult = list(_C.MANAGER_JOB_TIER_MULT_LEGACY_V1)
        new_mult = list(_C.MANAGER_JOB_TIER_MULT)
        teams = {}
        for tid, tname, cn, tier in c.execute(
                """SELECT t.id, t.name, cn.name, lg.tier FROM teams t
                   LEFT JOIN countries cn ON cn.id = t.country_id
                   LEFT JOIN leagues lg ON lg.id = t.league_id"""):
            g = get_country_league_grade(cn or "")
            pr = (prestige_level(cn, tname) or 0) if cn else 0
            teams[int(tid)] = (int(tier or 0), _lv(g, 5, pr, old_mult), g, pr)

        free = {int(r[0]): r for r in c.execute(
            """SELECT id, recent_level, career_best_level, best_level_year, reputation
               FROM managers WHERE retired=0 AND status='free'""")}
        if not free:
            c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('mgr_tier_scale_v1','1')")
            conn.commit()
            return 0
        jobs = {}
        for mid, tid, sy, ey, jl in c.execute(
                """SELECT manager_id, team_id, start_year, end_year, job_level FROM team_managers
                   WHERE job_kind='club' ORDER BY manager_id, start_year, id"""):
            if int(mid) in free:
                jobs.setdefault(int(mid), []).append(("club", tid, sy, ey, jl))
        for mid, sy, ey, jl in c.execute(
                "SELECT manager_id, start_year, end_year, job_level FROM national_team_managers"):
            if int(mid) in free:
                jobs.setdefault(int(mid), []).append(("nation", None, sy, ey, jl))

        def _resolve(j):
            """(옛 값, 새 값) — 판정 불가면 새 값 None."""
            kind, tid, _sy, _ey, jl = j
            rec = float(jl or 0.0)
            if kind == "nation":
                return rec, rec
            t = teams.get(int(tid))
            if t is None:
                return rec, (rec if rec > 0 else None)
            tier_now, old_low, g, pr = t
            if rec > 0 and abs(rec - old_low) > 0.05:
                return rec, rec                         # 1~4부 자리 — 눈금 같음
            if tier_now >= 5:
                return (rec if rec > 0 else old_low), _lv(g, tier_now, pr, new_mult)
            return (rec, rec) if rec > 0 else (old_low, None)   # 그 뒤 승격 — 당시 부수 모름

        ups, n_recent, n_best, drops = [], 0, 0, []
        for mid, r in free.items():
            js = jobs.get(mid)
            if not js:
                continue
            res = [_resolve(j) for j in js]
            recent, best, by = float(r[1] or 0.0), float(r[2] or 0.0), r[3]
            new_recent, new_best, new_by = recent, best, by
            # 마지막 직장 = 가장 늦게 끝난(같으면 늦게 시작한) 재임
            last = max(range(len(js)), key=lambda i: (js[i][3] or 0, js[i][2] or 0, i))
            o, n = res[last]
            if js[last][0] == "club" and n is not None and abs(recent - o) < 0.05 and n < recent - 1e-9:
                new_recent = n
            if all(n is not None for _o, n in res):
                old_max = max(o for o, _n in res)
                if abs(best - old_max) < 0.05:
                    nb_i = max(range(len(res)), key=lambda i: (res[i][1], i))
                    nb = res[nb_i][1]
                    if nb < best - 1e-9:
                        new_best = min(best, max(nb, new_recent))
                        ob_i = max(range(len(res)), key=lambda i: (res[i][0], i))
                        if nb_i != ob_i:
                            new_by = js[nb_i][3] or js[nb_i][2] or by
            if new_recent != recent or new_best != best:
                n_recent += new_recent != recent
                n_best += new_best != best
                drops.append(recent - new_recent)
                ups.append((new_recent, new_best, new_by,
                            manager_career_floor(new_recent, float(r[4] or 0.0), 0), mid))
        if ups:
            c.executemany("""UPDATE managers SET recent_level=?, career_best_level=?,
                                    best_level_year=?, career_floor=? WHERE id=?""", ups)
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('mgr_tier_scale_v1','1')")
        conn.commit()
        if ups:
            _d = [x for x in drops if x > 0]
            print(f"[MIGRATE] 감독 부수 눈금(6~8부 분리): 무직 {len(free)}명 중 {len(ups)}명 "
                  f"(최근 수준 {n_recent} · 최고 수준 {n_best})"
                  + (f", 최근 수준 하락 평균 {sum(_d) / len(_d):.1f}" if _d else ""))
        return len(ups)
    except Exception as e:
        print(f"[MIGRATE] 감독 부수 눈금 옮기기 건너뜀: {e}")
        return 0
    finally:
        conn.close()


def _migrate_assistants():
    """[2026-12 신설 — 수석코치 2단계] 새 세계(감독 생성·능력 채움 직후)와 수석이 없는 기존 세이브에
    감독이 있는 자리(클럽·대표팀·U-23)마다 비선출 수석 1명. 이미 수석 기록이 있으면 아무것도 안 한다.
    반드시 _migrate_manager_abilities 뒤 — 수석은 능력을 갖고 태어나서 감독 능력 일괄 채움(대량 순위
    변환)에 끼지 않는다."""
    conn = get_conn()
    try:
        from manager import assistant_coach
        if not assistant_coach.enabled():
            return 0
        r = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()
        year = int(r[0]) if (r and r[0]) else int(get_game_start_year())
        n = assistant_coach.seed_if_needed(conn, year, verbose=True)
        conn.commit()
        return n
    except Exception as e:
        print(f"[MIGRATE] 수석코치 시작 생성 건너뜀: {e}")
        return 0
    finally:
        conn.close()


def _migrate_youth_coaches():
    """[2026-12-18 신설 — 유스 감독 1단계] 새 세계와 유스 감독이 없는 세이브에 가상 유스 자리마다 비선출 시작
    유스 감독. 이미 유스 재임 기록이 있으면 아무것도 안 한다. _migrate_assistants 바로 뒤."""
    conn = get_conn()
    try:
        from youth import youth_coach
        if not youth_coach.enabled():
            return 0
        r = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()
        year = int(r[0]) if (r and r[0]) else int(get_game_start_year())
        n = youth_coach.seed_if_needed(conn, year, verbose=True)
        conn.commit()
        return n
    except Exception as e:
        print(f"[MIGRATE] 유스 감독 시작 생성 건너뜀: {e}")
        return 0
    finally:
        conn.close()


def _migrate_orphan_assistants():
    """[2026-12 버그 수정] 새 게임 시작(reset_game_data)이 감독을 지우고 다시 만들면서 수석 재임
    (team_assistants)은 남겨, 재임이 managers에 없는 사람을 가리키는 세이브가 생겼다 — 그 시즌은 모든
    팀 수석이 공석으로 보인다. 그런 행만 지운다(사람이 없으니 표시·승격·동행 어디에도 쓰일 수 없다).
    전부 지워져 표가 비면 바로 뒤 _migrate_assistants가 현재 연도 기준으로 시작 수석을 다시 심는다.
    이미 첫 오프시즌을 지난 세이브는 그때 빈자리 충원으로 수석이 채워졌으므로 지난 시즌 공석 기록만 남는다."""
    conn = get_conn()
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='team_assistants'").fetchone():
            return 0
        n = conn.execute(
            """DELETE FROM team_assistants
               WHERE manager_id NOT IN (SELECT id FROM managers)""").rowcount
        conn.commit()
        if n:
            print(f"[MIGRATE] 주인 없는 수석 재임 {n}건 정리")
        return n
    except Exception as e:
        print(f"[MIGRATE] 수석 재임 정리 건너뜀: {e}")
        return 0
    finally:
        conn.close()


def _migrate_manager_abilities():
    """[2026-10 신설 — 6번 감독 능력치 1단계] 능력치가 비어 있는 감독을 채운다.
    새 게임이면 시작 시점 자리로 직접 생성하고, 기존 세이브 첫 실행이면 이미
    쌓인 커리어(최근·최고 자리 수준, 명성, 우승)를 역산한다 — 기존 감독을 무작위로
    다시 뽑지 않는다. 두 번째 실행부터는 대상이 0명이라 공짜다."""
    conn = get_conn()
    try:
        from manager import manager_ability
        n = manager_ability.assign_missing_manager_abilities(conn, verbose=True)
        conn.commit()
        return n
    except Exception as e:
        print(f"[MIGRATE] 감독 능력치 건너뜀: {e}")
        return 0
    finally:
        conn.close()


def build_manager_row(rng, country, year, style_attack=None, manager_type=None,
                      age_range=None):
    """감독 한 명의 속성을 만들어 (name, nationality, birth_year, retired,
    from_player_id, style_attack, style_buildup, style_press, manager_type)
    9-튜플로 돌려준다 — managers INSERT 컬럼 순서 그대로.

    [2026-09 — ①과 ③이 같은 함수를 쓴다] ①의 이관과 ③의 신규 부임이
    각자 감독을 만들면 두 경로의 분포가 슬금슬금 갈라진다. 생성 규칙은
    여기 한 곳에만 둔다.

    rng: **반드시 random.Random 인스턴스**를 넘길 것. 전역 random을 쓰면
        이 게임의 결정성 보장(같은 세이브+같은 시드 → 같은 결과)이 깨진다
        — 자세한 이유는 _migrate_managers 주석 참고.
    style_attack: 지정하면 그 값을 쓴다(①의 tactic_tendency 이관). None이면
        새로 뽑는다(③의 신규 부임 — 감독이 바뀌면 팀 전술 철학도 바뀐다).
    manager_type: 지정하면 그 값을 쓴다(내 팀 감독 승계). None이면 새로 뽑는다.
    age_range: (최소, 최대) 나이. None이면 세계 최초 생성용 넓은 범위
        (MANAGER_AGE_MIN~MAX). 게임 도중 **데뷔하는** 신인은 ③-b의
        MANAGER_ROOKIE_AGE_MIN~MAX를 넘긴다 — 안 그러면 62세 신인이
        태어나 바로 은퇴하는 회전문이 생긴다(constants 쪽 주석 참고).
        rng 소비량은 범위와 무관하게 randint 1회로 같으므로, 기존 호출부
        (①의 이관·마이그레이션)의 결정성은 그대로다.
    """
    from constants import (TACTIC_TENDENCIES, TACTIC_TENDENCY_WEIGHTS,
                           MANAGER_TYPE_LIST, MANAGER_TYPE_WEIGHTS,
                           MANAGER_BUILDUP_STYLES, MANAGER_BUILDUP_WEIGHTS,
                           MANAGER_PRESS_STYLES, MANAGER_PRESS_WEIGHTS,
                           MANAGER_AGE_MIN, MANAGER_AGE_MAX)
    country = (country or "").strip()
    if style_attack not in set(TACTIC_TENDENCIES):
        style_attack = rng.choices(TACTIC_TENDENCIES, weights=TACTIC_TENDENCY_WEIGHTS)[0]
    buildup = rng.choices(MANAGER_BUILDUP_STYLES, weights=MANAGER_BUILDUP_WEIGHTS)[0]
    press = rng.choices(MANAGER_PRESS_STYLES, weights=MANAGER_PRESS_WEIGHTS)[0]
    if manager_type not in set(MANAGER_TYPE_LIST):
        manager_type = rng.choices(MANAGER_TYPE_LIST, weights=MANAGER_TYPE_WEIGHTS)[0]
    # [2026-09 변경, 신민용 확정: "감독은 코드로 저장"] 국적별 이름 풀에서
    # 이름을 뽑던 것을 없앴다 — 이름 칸은 비워 INSERT하고, 각 생성 지점이
    # 삽입 직후 assign_manager_codes로 "MG"+36진수 코드(id 기반)를 채운다.
    # id가 AUTOINCREMENT라 INSERT 전에는 코드를 알 수 없다(주발 백필과 같은 구조).
    name = ""
    a_lo, a_hi = age_range or (MANAGER_AGE_MIN, MANAGER_AGE_MAX)
    birth = int(year) - rng.randint(int(a_lo), int(a_hi))
    return (name, country, birth, 0, None, style_attack, buildup, press, manager_type)


def assign_manager_codes(c, only_blank=True) -> int:
    """[2026-09 신설, 신민용 확정: "감독은 코드로 저장해야 한다"]
    managers.name을 constants.ai_manager_code(id)로 채운다. 반환: 바꾼 행 수.

    only_blank=True(기본): 이름이 빈 행만 — 생성 지점 4곳(database 이관,
        national_manager 2곳, ai_lifecycle 신규 부임)이 INSERT 직후 부른다.
    only_blank=False: 코드와 다른 이름은 전부 — init_db가 매 실행 부르며
        예전 세이브의 실명 감독을 코드로 옮긴다(이미 코드면 쓰기 0건).
    감독 이름에 기대는 로직은 없다(표시·툴팁 전용, 조회는 전부 id)."""
    from constants import ai_manager_code
    if only_blank:
        rows = c.execute("SELECT id, name FROM managers WHERE name IS NULL OR name=''").fetchall()
    else:
        rows = c.execute("SELECT id, name FROM managers").fetchall()
    ups = []
    for r in rows:
        _code = ai_manager_code(r[0])
        if r[1] != _code:
            ups.append((_code, r[0]))
    if ups:
        c.executemany("UPDATE managers SET name=? WHERE id=?", ups)
    return len(ups)


def _mil_mgr_nat(country):
    from military_service import manager_nationality_for
    return manager_nationality_for(country)


def seed_manager_nationality(conn, country, job_level, salt, key, p_dom, weight_fn, cache):
    """[2026-10 신설, 신민용 리포트: "감독들 왜 처음 만들어질 때 무조건 자기 국가로 가?"]
    세계 최초 감독(클럽·대표팀)의 국적. 예전엔 전원 자국이라 2000년 외국인 감독이
    0%(목표 SS 1부 68%·A 1부 40% 등)에서 시작해 5시즌 뒤에도 목표에 못 미쳤다.
    감독 시장과 같은 규칙을 그대로 쓴다 — p_dom(자국 확률, ①②③)으로 자국/외국을 먼저
    정하고, 외국이면 weight_fn(dest, src, 자리 수준)(④⑤⑥ 가중치)으로 국적을 뽑는다.

    난수는 감독 속성용 rng와 **별개**(key별 crc32 시드)라 국적 말고 다른 속성(스타일·
    나이 등)은 예전과 같다. 군팀·완전 자국 시장(p_dom ≥ 1)은 항상 자국.
    constants.MANAGER_SEED_FOREIGN_ENABLED가 False면 예전처럼 전원 자국."""
    import zlib
    from constants import MANAGER_SEED_FOREIGN_ENABLED, MILITARY_COUNTRY
    home = _mil_mgr_nat(country)
    if (not MANAGER_SEED_FOREIGN_ENABLED or country == MILITARY_COUNTRY
            or p_dom >= 1.0):
        return home
    nr = random.Random(zlib.crc32(f"mgrnat:{salt}:{key}".encode("utf-8")))
    if nr.random() < p_dom:
        return home
    names = cache.get("_names")
    if names is None:
        names = sorted(r[0] for r in conn.execute("SELECT name FROM countries").fetchall()
                       if r[0] and r[0] != MILITARY_COUNTRY)
        cache["_names"] = names
    ck = (country, int(float(job_level or 0) // 10))
    wl = cache.get(ck)
    if wl is None:
        wl = [(n, weight_fn(country, n, float(job_level or 0))) for n in names
              if n != home and n != country]
        wl = [(n, w) for n, w in wl if w > 0]
        cache[ck] = wl
    if not wl:
        return home
    tot = sum(w for _n, w in wl)
    x = nr.random() * tot
    for n, w in wl:
        x -= w
        if x <= 0:
            return n
    return wl[-1][0]


# [2026-12 신설 — 수석코치 1단계] 수석코치도 managers 표의 사람이다(같은 MG 코드·같은 ID 체계).
# 이 상태들은 "감독"이 아니다 — 감독을 뜻하는 질의(시장 후보·은퇴·능력 성장·인구 집계 등)는
# NOT_ASSISTANT_SQL로 뺀다. 기존 상태('club'·'free'·'nation'·'u23'·'retired')를 양(+)으로 거르는
# 질의는 원래 이 상태들을 안 잡으므로 손댈 필요가 없다.
ASSISTANT_STATUSES = ("assistant", "asst_free", "asst_retired")
# [2026-12-18 유스 감독 1단계] 유스 감독('youth'·'youth_free'·'youth_retired')도 감독이 아니다 — 같은 조각으로 뺀다.
YOUTH_STATUSES = ("youth", "youth_free", "youth_retired")
_ASST_IN = "('assistant','asst_free','asst_retired','youth','youth_free','youth_retired')"


def not_assistant_sql(alias=""):
    """감독만 남기는 WHERE 조각. alias='m.' 처럼 점까지 넘긴다."""
    return f"COALESCE({alias}status,'') NOT IN {_ASST_IN}"


NOT_ASSISTANT_SQL = not_assistant_sql()


MANAGER_INSERT_SQL = """INSERT INTO managers(name, nationality, birth_year, retired,
                                              from_player_id, style_attack, style_buildup,
                                              style_press, manager_type)
                        VALUES(?,?,?,?,?,?,?,?,?)"""


def get_team_manager(team_id, conn=None):
    """그 팀의 현재 감독 행(dict) 또는 None.

    ①단계에서는 UI/디버그 조회용이다 — 경기 로직은 아직 이 함수를 쓰지
    않는다(쓰는 순간 ①의 "결과 불변" 조건이 깨진다). ②단계에서 전술엔진이
    teams.tactic_tendency 대신 이쪽을 읽게 된다."""
    _own = conn is None
    if _own:
        conn = get_conn()
    try:
        row = conn.execute(
            """SELECT m.*, tm.start_year
               FROM team_managers tm JOIN managers m ON m.id = tm.manager_id
               WHERE tm.team_id = ? AND tm.end_year IS NULL
               ORDER BY tm.start_year DESC LIMIT 1""", (team_id,)).fetchone()
        return dict(row) if row else None
    except sqlite3.OperationalError:
        return None
    finally:
        if _own:
            conn.close()


def _migrate_backfill_career_years():
    conn = get_conn(); c = conn.cursor()
    try:
        done = c.execute(
            "SELECT value FROM meta WHERE key='career_years_backfill_v1'").fetchone()
    except sqlite3.OperationalError:
        return
    if done and done["value"] == "1":
        return
    _t = refresh_career_years(conn, retirement_year=None)
    c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('career_years_backfill_v1','1')")
    conn.commit()
    print(f"[MIGRATE] career_years 백필 완료 {_t:.2f}s")


# [2026-09 신설, 신민용 리포트: "대회 필터에 월드컵이나 유로 같은 게 안
# 보인다"] award_kind/competition 컬럼을 season_individual_awards에
# 새로 추가하면서, 그 이전에 이미 계산돼 저장된 개인상 행(기존 세이브)은
# 이 두 컬럼이 비어있다 — "대회" 필터 드롭다운은 이 컬럼을 직접
# SELECT DISTINCT하므로, 비어있으면 그 대회가 필터 목록에서 통째로 빠져
# 보였다(값 자체는 award_type 문자열 안에 그대로 있는데도). award_type
# 에서 역파싱해 한 번만 채워 넣는다(세이브당 1회, meta 플래그로 완료
# 체크 — career_years_backfill_v1과 동일 패턴).
_AWARD_KIND_SUFFIXES = (
    # 긴 접미어부터 먼저 검사해야 "MVP"가 "구단 올해의 선수" 등 안에서
    # 잘못 먼저 매치되는 일이 없다(실제로는 공백 경계로 나뉘어 있어
    # 겹칠 일은 없지만, 순서를 명확히 하기 위해 긴 것부터 나열).
    "구단 올해의 선수", "올해의 수비수", "영플레이어", "베스트11",
    "골든글러브", "도움왕", "득점왕", "MVP",
)


def _split_award_type_for_backfill(award_type, category):
    """award_type("{대회명} {부문}" 형식) → (competition, award_kind)로
    역파싱. category='world'(발롱도르/FIFA 푸스카스상 등 세계 고유상)는
    대회명 개념이 없으므로 competition=None, award_kind=award_type 그대로."""
    if category == 'world':
        return None, award_type
    for kind in _AWARD_KIND_SUFFIXES:
        if award_type == kind:
            return None, kind
        suffix = " " + kind
        if award_type.endswith(suffix):
            return award_type[: -len(suffix)].strip() or None, kind
    return None, award_type


def _migrate_backfill_award_kind_competition():
    conn = get_conn(); c = conn.cursor()
    try:
        done = c.execute(
            "SELECT value FROM meta WHERE key='award_kind_backfill_v1'").fetchone()
    except sqlite3.OperationalError:
        return
    if done and done["value"] == "1":
        return
    try:
        rows = c.execute(
            """SELECT id, award_type, category FROM hist.season_individual_awards
               WHERE award_kind IS NULL OR award_kind=''""").fetchall()
    except sqlite3.OperationalError:
        return  # 이 마이그레이션보다 먼저 실행돼야 할 컬럼 추가 자체가 아직 없는 아주 옛 세이브
    for r in rows:
        comp, kind = _split_award_type_for_backfill(r["award_type"], r["category"] or "world")
        c.execute(
            "UPDATE hist.season_individual_awards SET award_kind=?, competition=? WHERE id=?",
            (kind, comp, r["id"]))
    c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('award_kind_backfill_v1','1')")
    conn.commit()
    print(f"[MIGRATE] 개인상 award_kind/competition 백필 완료 ({len(rows)}행)")


# [2026-09 신설] game_engine._NATION_CONF와 값이 동일한 대륙→연맹 매핑을
# 여기 그대로 복제해 둔다 — database.py에서 game_engine을 import하면
# 순환참조가 생기므로(game_engine이 database를 import) 공유할 수 없다.
# game_engine._NATION_CONF를 나중에 고치면 이쪽도 같이 맞춰야 한다.
_INTL_CONTINENT_CONF_MAP = {
    "유럽": "유럽", "남미": "아메리카", "북미": "아메리카", "북중미": "아메리카",
    "아시아": "아시아", "오세아니아": "아시아", "아프리카": "아프리카",
}


_SIA_UNIQUE_INDEX = "uq_sia_year_type_rank_country"


def _migrate_sia_unique_country():
    """[2026-11 신설, 신민용 확정 A안: "화면 대회명은 그대로, DB에서 상을 구분·저장하는 기준만
    바꾼다"] 개인상 표(hist.season_individual_awards)의 중복 판정을
    표 제약 UNIQUE(year, award_type, rank) → 유니크 인덱스
    (year, award_type, rank, IFNULL(league_country,''))로 바꾼다.

    ── 왜 ────────────────────────────────────────────────────
    award_type은 "대회명 상이름"(예: "프리메라 디비시온 MVP")이라 나라가 다른데 이름이 같은
    대회(프리메라 디비시온 6개국·리가 1 3개국·쿠프 데 리그 16개국 등)는 INSERT OR IGNORE가
    먼저 들어온 나라 것만 남기고 나머지 상을 조용히 버렸다. 실측(10시즌×2시드): 리그 1부 5.2%·
    2부 이하 10.2%·하부컵 27.5% 대회의 상이 통째로 빠졌다. 같은 나라 안에서 이름이 겹치는
    리그는 없고(실측 0), 리그·국내컵·하부컵 행은 이미 league_country를 저장한다 —
    클럽 대항전·국가대표·세계상은 league_country가 NULL이라 IFNULL('')로 예전과 똑같이 판정된다.
    "먼저 들어온 행이 이긴다"(재계산 중복 방지·FIFO 기록 순서)는 그대로다.

    ── 무엇을 하나 ───────────────────────────────────────────
    SQLite는 표 제약을 지울 수 없어서 표를 다시 만든다: 같은 컬럼(id 포함)으로 새 표 → 전 행 복사
    → 행 수 + 양방향 EXCEPT 대조 → 원본 DROP → RENAME → 기존 보조 인덱스 재생성 →
    AUTOINCREMENT 순번 유지 → 새 유니크 인덱스. 전부 SAVEPOINT 하나 안에서 하므로 중간에
    실패하면 원본이 그대로 남는다(예전 제약 그대로 동작, 다음 실행에 재시도).
    예전 제약이 없는 표(새 세이브 — CREATE에서 뺐다)는 인덱스만 만든다. 이미 끝난 세이브는
    sqlite_master 조회 두 번으로 끝난다. 버려졌던 지난 시즌 상은 애초에 계산 결과가 저장되지
    않았으므로 되살리지 못한다 — 고친 뒤 시즌부터 전부 저장된다."""
    import re as _re
    import time as _t_mig
    conn = get_conn()
    c = conn.cursor()
    try:
        tbl = c.execute("SELECT 1 FROM hist.sqlite_master WHERE type='table' "
                        "AND name='season_individual_awards'").fetchone()
    except sqlite3.OperationalError:
        return
    if not tbl:
        return
    info = list(c.execute("PRAGMA hist.table_info(season_individual_awards)"))
    if "league_country" not in [r["name"] for r in info]:
        print("[MIGRATE-SIA] league_country 컬럼이 없어 건너뜀")
        return
    has_old = c.execute(
        "SELECT 1 FROM hist.sqlite_master WHERE type='index' AND tbl_name='season_individual_awards' "
        "AND name LIKE 'sqlite_autoindex_season_individual_awards%'").fetchone() is not None
    uq_sql = (f"CREATE UNIQUE INDEX IF NOT EXISTS hist.{_SIA_UNIQUE_INDEX} ON season_individual_awards("
              "year, award_type, rank, IFNULL(league_country, ''))")
    if not has_old:
        # [2026-11-13] 잠깐 배포됐던 "공동 득점왕·도움왕" 인덱스(…_v2)가 있으면 — 공동 1위 대신 동률 순위 규칙
        # (득점왕: 골→도움→평점 등)으로 바꿔 한 명만 받게 됐다 — 그 사이 저장된 공동 1위 줄은 먼저 들어온
        # 줄만 남기고 지운 뒤 예전 인덱스로 되돌린다.
        if c.execute("SELECT 1 FROM hist.sqlite_master WHERE type='index' AND name=?",
                     (_SIA_UNIQUE_INDEX + "_v2",)).fetchone():
            c.execute("""DELETE FROM hist.season_individual_awards WHERE id NOT IN (
                         SELECT MIN(id) FROM hist.season_individual_awards
                         GROUP BY year, award_type, rank, IFNULL(league_country, ''))""")
            c.execute(f"DROP INDEX IF EXISTS hist.{_SIA_UNIQUE_INDEX}_v2")
            conn.commit()
        if not c.execute("SELECT 1 FROM hist.sqlite_master WHERE type='index' AND name=?",
                         (_SIA_UNIQUE_INDEX,)).fetchone():
            c.execute(uq_sql)
            conn.commit()
        return

    _t0 = _t_mig.perf_counter()
    cols = [r["name"] for r in info]
    defs = []
    for r in info:
        if r["name"] == "id":
            defs.append("id INTEGER PRIMARY KEY AUTOINCREMENT")
            continue
        d = f"{r['name']} {r['type'] or ''}".strip()
        if r["notnull"]:
            d += " NOT NULL"
        if r["dflt_value"] is not None:
            d += f" DEFAULT {r['dflt_value']}"
        defs.append(d)
    idx_sqls = [r["sql"] for r in c.execute(
        "SELECT sql FROM hist.sqlite_master WHERE type='index' AND tbl_name='season_individual_awards' "
        "AND sql IS NOT NULL")]
    seq_row = c.execute("SELECT seq FROM hist.sqlite_sequence WHERE name='season_individual_awards'").fetchone()
    old_seq = seq_row["seq"] if seq_row else None
    collist = ", ".join(cols)
    tmp = "_sia_uq_mig"
    conn.commit()
    c.execute("SAVEPOINT sia_uq_mig")
    try:
        c.execute(f"DROP TABLE IF EXISTS hist.{tmp}")
        c.execute(f"CREATE TABLE hist.{tmp}({', '.join(defs)})")
        c.execute(f"INSERT INTO hist.{tmp}({collist}) SELECT {collist} FROM hist.season_individual_awards ORDER BY id")
        n_old = c.execute("SELECT COUNT(*) FROM hist.season_individual_awards").fetchone()[0]
        n_new = c.execute(f"SELECT COUNT(*) FROM hist.{tmp}").fetchone()[0]
        miss = c.execute(f"SELECT COUNT(*) FROM (SELECT {collist} FROM hist.season_individual_awards "
                         f"EXCEPT SELECT {collist} FROM hist.{tmp})").fetchone()[0]
        extra = c.execute(f"SELECT COUNT(*) FROM (SELECT {collist} FROM hist.{tmp} "
                          f"EXCEPT SELECT {collist} FROM hist.season_individual_awards)").fetchone()[0]
        if n_old != n_new or miss or extra:
            raise RuntimeError(f"대조 실패: 행수 {n_old}→{n_new}, 누락 {miss}, 초과 {extra}")
        c.execute("DROP TABLE hist.season_individual_awards")
        c.execute(f"ALTER TABLE hist.{tmp} RENAME TO season_individual_awards")
        for s in idx_sqls:
            # sqlite_master의 sql은 스키마 이름·IF NOT EXISTS 없이 저장된다 — hist.를 붙여 다시 만든다.
            s2 = _re.sub(r"(?is)^\s*CREATE\s+(UNIQUE\s+)?INDEX\s+(IF\s+NOT\s+EXISTS\s+)?(hist\.)?",
                         lambda m: f"CREATE {m.group(1) or ''}INDEX IF NOT EXISTS hist.", s, count=1)
            c.execute(s2)
        if old_seq is not None:
            if c.execute("SELECT 1 FROM hist.sqlite_sequence WHERE name='season_individual_awards'").fetchone():
                c.execute("UPDATE hist.sqlite_sequence SET seq=MAX(seq, ?) WHERE name='season_individual_awards'",
                          (old_seq,))
            else:
                c.execute("INSERT INTO hist.sqlite_sequence(name, seq) VALUES('season_individual_awards', ?)",
                          (old_seq,))
        c.execute(uq_sql)
        c.execute("RELEASE sia_uq_mig")
        conn.commit()
    except Exception as e:
        try:
            c.execute("ROLLBACK TO sia_uq_mig")
            c.execute("RELEASE sia_uq_mig")
            conn.commit()
        except sqlite3.Error:
            pass
        print(f"[MIGRATE-SIA] 건너뜀(원본 그대로, 다음 실행에 재시도): {e}")
        return
    print(f"[MIGRATE-SIA] 개인상 표 재구축 완료 {n_new:,}행 (중복 판정에 나라 포함, 전 행 대조 통과) "
          f"{_t_mig.perf_counter() - _t0:.2f}s")


def _migrate_backfill_intl_continent():
    """[2026-09 신설, 신민용 리포트: "AFCON 우승한 세네갈 선수가 발롱도르
    트로피 0점" — 원인 규명 결과 intl_engine._create_one_tournament()이
    대륙컵(kind='continent') 생성 시 continent 컬럼을 빼먹고 저장해온
    버그였음(코드 자체는 이미 수정 완료). 그런데 이미 진행된 세이브에는
    그 버그 상태로 저장된 과거 대회 행이 남아있어(continent=''), 코드만
    고쳐서는 "앞으로 새로 열리는 대회"만 정상화되고 과거 기록은 그대로
    비어있다 — 이 1회성 백필로 기존 행을 채운다.

    대회 하나는 항상 같은 연맹(confederation) 소속 국가들끼리만 열리므로,
    intl_entries에서 그 대회의 참가국 아무거나 하나를 가져와 countries.
    continent(원본 대륙: 유럽/남미/북미/북중미/아시아/오세아니아/아프리카)를
    역조회한 뒤, 위 _INTL_CONTINENT_CONF_MAP(game_engine._NATION_CONF와
    동일 값)을 거쳐 4연맹(유럽/아메리카/아시아/아프리카) 값으로 저장한다.

    idempotent: continent가 이미 채워진 행은 WHERE절에서 애초에 제외되므로
    몇 번을 다시 실행해도 안전하다(이미 백필된 세이브에서 재실행해도
    변경 없음 — 신민용 요청사항)."""
    conn = get_conn(); c = conn.cursor()
    try:
        done = c.execute(
            "SELECT value FROM meta WHERE key='intl_continent_backfill_v1'").fetchone()
    except sqlite3.OperationalError:
        return
    if done and done["value"] == "1":
        return
    try:
        rows = c.execute(
            """SELECT id FROM intl_tournaments
               WHERE kind='continent' AND (continent IS NULL OR continent='')"""
        ).fetchall()
    except sqlite3.OperationalError:
        return  # continent 컬럼 자체가 아직 없는 아주 옛 세이브(이 마이그레이션보다 먼저 컬럼 추가 필요)
    fixed = 0
    for r in rows:
        tid = r["id"]
        entry = c.execute(
            "SELECT country FROM intl_entries WHERE tournament_id=? LIMIT 1", (tid,)).fetchone()
        if not entry:
            continue
        crow = c.execute(
            "SELECT continent FROM countries WHERE name=?", (entry["country"],)).fetchone()
        conf = _INTL_CONTINENT_CONF_MAP.get(crow["continent"]) if crow else None
        if not conf:
            continue
        c.execute("UPDATE intl_tournaments SET continent=? WHERE id=?", (conf, tid))
        fixed += 1
    c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('intl_continent_backfill_v1','1')")
    conn.commit()
    print(f"[MIGRATE] intl_tournaments.continent 백필 완료 ({fixed}/{len(rows)}건)")


def seed_my_player_initial_ovr(year, ovr):
    """[2026-08 신설] seed_initial_ovr_history의 my_player 버전 —
    세이브 첫 해(시즌 전환이 한 번도 없었던 시점)는 record_my_player_
    ovr_snapshot(game_engine._end_of_season 안에서 매 시즌 전환마다
    호출)이 아직 한 번도 안 돌았으므로, 캐릭터 생성 직후 한 번 이
    함수로 시작 연도 OVR을 남겨둔다."""
    conn = get_conn()
    conn.execute("INSERT OR REPLACE INTO my_player_ovr_history(year, ovr) VALUES (?,?)",
                 (year, ovr))
    conn.commit()


def record_my_player_ovr_snapshot(year, ovr):
    """[2026-08 신설] ai_player_ovr_history를 아카이브하는 매 시즌전환
    시점(game_engine._end_of_season, ai_lifecycle.run_ai_offseason 직후)
    에 my_player의 OVR도 같은 타이밍으로 한 줄 남긴다. year는 그 해
    한 번만 있으므로(PRIMARY KEY) 같은 해 여러 번 호출돼도 마지막 값만
    남는다(INSERT OR REPLACE)."""
    conn = get_conn()
    conn.execute("INSERT OR REPLACE INTO my_player_ovr_history(year, ovr) VALUES (?,?)",
                 (year, ovr))
    conn.commit()


def get_conn():
    global _pool_conn, _pool_gen
    if _pool_conn is None:
        _pool_conn = _PooledConn(_new_raw_conn())
        _pool_gen += 1
    return _pool_conn

def reset_conn_pool():
    """DB 파일이 교체되는 경우(세이브 로드/삭제 등) 풀 커넥션을 폐기.
    [주의] 인메모리 모드에선 이걸 호출해도 _mem_anchor가 살아있는 한
    데이터는 사라지지 않는다(풀 커넥션만 새로 열릴 뿐, 공유캐시라 같은
    인메모리 DB를 다시 가리킨다)."""
    global _pool_conn
    if _pool_conn is not None:
        try:
            object.__getattribute__(_pool_conn, "_real").close()
        except Exception:
            pass
        _pool_conn = None

def _clear_load_caches():
    """세이브를 새로 읽거나 새 판을 만들 때 반드시 버려야 하는 메모리 캐시(load_from_disk에서 분리 —
    새 게임은 디스크를 다시 읽지 않아도 이건 비워야 한다, reset_game_data 참고)."""
    invalidate_intl_apps_cache()   # [2026-09] intl_squad 합계 캐시(새 DB/초기화 시 반드시 버린다)
    invalidate_military_cache()    # [2026-10] 군팀 id 캐시(team_id가 새 판에서 재사용되므로 반드시 버린다)
    try:
        from competition.competition_common import invalidate_league_day_map_cache as _dm_ld
        _dm_ld()                   # [2026-12-24] 주별 리그 일정 캐시(다른 세이브의 일정이 남지 않게)
    except Exception:
        pass
    try:
        from competition import league_live as _ll_cc
        _ll_cc.clear_cache()       # [2026-12-01] 주별 득점자 비중 캐시(팀 id가 세이브마다 다르다)
        _ll_cc.AI_BATCH_DONE[0] = None   # [2026-12] 이 주 AI 리그 처리 완료 표시도 세이브마다 새로
    except Exception:
        pass
    try:
        from manager import manager_salary as _msal_ld
        _msal_ld.clear_cache()     # [2026-10 감독 연봉] 리그 기준값 캐시(league_id가 판마다 재사용된다)
    except Exception:
        pass
    try:
        from squad import sub_positions as _subp_ld
        _subp_ld.clear()           # [2026-10 주포·부포] 부포 캐시(다른 세이브를 읽으면 다시 읽는다)
    except Exception:
        pass


# ─── 안 바뀐 세이브 알아보기 · 기록 DB와의 짝 표시 ──────────────────
# [2026-12-22 신설, 신민용 승인: "50년쯤 되면 껐다 켜는데 너무 오래 걸린다"] 두 가지를 필요할 때만 한다.
#   ① 저장 — 마지막으로 디스크에 쓴 뒤 본 DB가 바뀐 적이 없으면 다시 쓰지 않는다. 판단은 SQLite가 세는 값으로 한다(_main_mark):
#      total_changes(이 연결이 고친 행 수 — 값이 같은 UPDATE·기록 DB 쓰기까지 센다) · schema_version(표 구조) · data_version(다른
#      연결의 쓰기) · 연결 세대. 하나라도 다르거나 트랜잭션이 열려 있으면 "바뀜"이다 — 틀리는 방향은 늘 "한 번 더 저장"뿐이다.
#   ② 켤 때 미래 기록 검사(_repair_future_hist_data) — 연도로 찾을 수 없는 표를 통째로 읽어 해가 쌓일수록 느리다. 정상 종료할 때
#      본 DB(meta 'hist_link')와 기록 DB(hist.save_link)에 같은 무작위 짝 표시를 남기고, 켤 때 둘이 같으면 그 표들만 건너뛴다.
#      켜자마자 기록 DB 쪽 표시를 지우므로, 게임 도중 꺼지면(정전·강제 종료) 표시가 없어 예전처럼 전부 검사한다. 세이브 파일
#      하나만 옛것으로 바꿔 놓아도 짝이 달라 전부 검사한다.
_pool_gen = 0
_clean_mark = None           # 디스크 파일과 내용이 같을 때의 _main_mark()
_disk_link = None            # (디스크 본 DB에 적힌 짝 표시, 그 파일의 저장 순번)


def _main_mark():
    """본 DB가 바뀌었는지 비교할 표시. 커밋 안 된 변경이 있으면 None(= 바뀐 것으로 본다)."""
    if not USE_MEMORY_DB:
        return None
    conn = get_conn()
    real = object.__getattribute__(conn, "_real")
    with _pool_lock:
        n = real.total_changes
        if real.in_transaction:
            return None
        return (_pool_gen, n, real.execute("PRAGMA main.schema_version").fetchone()[0],
                real.execute("PRAGMA main.data_version").fetchone()[0])


def main_changed():
    """마지막으로 디스크에서 읽거나 디스크에 쓴 뒤 본 DB가 바뀌었나. 모르면 True."""
    return _clean_mark is None or _main_mark() != _clean_mark


def _read_link(conn, sql):
    try:
        r = conn.execute(sql).fetchone()
        return r[0] if r and r[0] else None
    except sqlite3.Error:
        return None


def _hist_pages(conn):
    """기록 DB가 지금 쓰는 페이지 수(즉시 읽힌다). 짝 표시를 남기지 않는 예전 코드로 시즌을 넘긴 뒤 꺼진 경우를 알아본다."""
    return (conn.execute("PRAGMA hist.page_count").fetchone()[0]
            - conn.execute("PRAGMA hist.freelist_count").fetchone()[0])


def save_session():
    """창을 닫을 때의 마지막 저장 — 진행 중인 자동저장과 기록 큐를 마저 비운 뒤, 바뀐 것이 있을 때만 본 DB를 쓴다.
    반환: 썼으면 True, 바뀐 것이 없어 건너뛰었으면 False. 기록 저장이 실패한 상태면 예외(본 DB가 기록보다 앞서지 않게)."""
    global _disk_link
    if not USE_MEMORY_DB:
        return False
    # 커밋을 빠뜨린 변경이 남아 있으면 먼저 커밋한다 — 열어 둔 채로는 메모리 DB 백업이 잠금이 풀리기를 끝없이 기다려
    # 창이 닫히지 않는다(예전 코드도 같았다). 게임 중이라면 다음 커밋 때 함께 확정됐을 변경이다.
    conn = get_conn()
    if object.__getattribute__(conn, "_real").in_transaction:
        conn.commit()
    wait_for_pending_flush()
    history_drain()
    # 짝 표시는 그것을 적은 파일에서만 유효하다 — 그 뒤 자동저장이 있었으면 새 표시로 다시 쓴다
    linked = _disk_link is not None and _disk_link[1] == _save_written_seq
    if linked and not main_changed():
        return False
    link = None
    if _main_mark() is not None:             # 열린 트랜잭션이 있으면 예전처럼 저장만
        link = os.urandom(8).hex()
        conn = get_conn()
        conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('hist_link', ?)", (link,))
        conn.commit()
    flush_to_disk(final=True)
    _disk_link = (link, _save_written_seq) if link else None
    return True


def end_session():
    """프로그램이 정말 끝날 때 한 번(main.py) — 아직이면 저장하고, 기록 DB에 짝 표시를 남긴다(위 주석 ②)."""
    if not USE_MEMORY_DB:
        return
    save_session()
    if _disk_link is None or _disk_link[1] != _save_written_seq or main_changed():
        return
    conn = get_conn()
    conn.execute("CREATE TABLE IF NOT EXISTS hist.save_link(id INTEGER PRIMARY KEY, link TEXT)")
    conn.execute("INSERT OR REPLACE INTO hist.save_link(id, link) VALUES(1, ?)", (_disk_link[0] + ":0000000000",))
    conn.commit()
    conn.execute("UPDATE hist.save_link SET link=? WHERE id=1", (f"{_disk_link[0]}:{_hist_pages(conn):010d}",))
    conn.commit()


# ─── 켜기 전 세이브 확인 ───────────────────────────────────────────
# [2026-12-23 신설, 신민용 승인] 망가진 세이브를 조용히 새로 만들지 않는다. 예전엔 game.db가 0바이트면 새 세계를 만들어 덮어썼고, 기록
# 파일이 없으면 빈 기록으로 시작했다. main.py가 DB를 열기 전에 부르며, 읽기 전용이라 어떤 파일도 고치지 않는다.
# game.db가 아예 없는 것은 정상이다(첫 실행·일부러 지우고 새로 시작). 파일 중간만 깨진 것은 여기서 못 찾는다(전체를 읽어야 안다).
def _open_ro(path):
    from pathlib import Path
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=1)


def _file_problem(path):
    """SQLite 파일 머리와 길이만 보고 문제를 찾는다(파일 크기와 상관없이 즉시). 괜찮으면 None."""
    size = os.path.getsize(path)
    if size == 0:
        return "파일이 비어 있습니다(0바이트)."
    with open(path, "rb") as f:
        h = f.read(100)
    if len(h) < 100 or h[:16] != b"SQLite format 3\x00":
        return "파일 앞부분이 손상됐습니다."
    page = int.from_bytes(h[16:18], "big")
    page = 65536 if page == 1 else page
    wal = path + "-wal"
    if (h[24:28] == h[92:96] and size < int.from_bytes(h[28:32], "big") * page
            and not (os.path.exists(wal) and os.path.getsize(wal))):
        return "파일이 중간에서 잘렸습니다."
    return None


def check_save():
    """켜도 되는 세이브인가 — 문제가 있으면 (파일 경로, 이유), 없으면 None. 잠긴 기록 파일은 history_locked()가 따로 본다."""
    if not os.path.exists(DB_PATH):
        return None
    hist = _history_db_path()
    path = DB_PATH
    try:
        why = _file_problem(path)
        if why:
            return path, why
        conn = _open_ro(path)
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            meta = dict(conn.execute("SELECT key, value FROM meta WHERE key IN ('seeded', 'history_db_split_v1')")
                        .fetchall()) if "meta" in tables else {}
        finally:
            conn.close()
        if "seeded" not in meta:
            return path, "세이브 내용이 없습니다(게임 세계 정보를 찾을 수 없음)."
        path = hist
        if not os.path.exists(hist):        # 기록을 따로 떼기 전의 아주 옛 세이브는 없는 게 정상 — 켤 때 옮겨 만든다
            return (hist, "기록 파일이 없습니다.") if meta.get("history_db_split_v1") == "1" else None
        why = _file_problem(hist)
        if why:
            return hist, why
        conn = _open_ro(hist)
        try:
            conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
        finally:
            conn.close()
    except sqlite3.OperationalError as e:
        if "locked" in str(e) or "busy" in str(e):
            return None                     # 기다려 볼 문제 — history_locked()
        return path, f"파일을 열 수 없습니다({e})."
    except sqlite3.DatabaseError as e:
        return path, f"파일이 손상됐습니다({e})."
    except OSError as e:
        return path, f"파일을 읽을 수 없습니다({e})."
    return None


def history_locked():
    """다른 프로그램(덜 꺼진 게임 등)이 기록 파일을 쓰는 중인가. 쓰기 권한만 잡아 보고 바로 놓는다 — 내용은 안 바뀐다."""
    path = _history_db_path()
    if not os.path.exists(DB_PATH) or not os.path.exists(path):
        return False
    conn = None
    try:
        conn = sqlite3.connect(path, timeout=0.2, isolation_level=None)
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("ROLLBACK")
        return False
    except sqlite3.OperationalError as e:
        return "locked" in str(e) or "busy" in str(e)
    finally:
        if conn is not None:
            conn.close()


def load_from_disk() -> bool:
    """게임 시작 시 1회: DB_PATH(game.db)에 기존 세이브가 있으면 그 내용을
    라이브 인메모리 DB로 통째로 복사한다(SQLite backup API 사용).
    세이브 파일이 없으면(첫 실행) 아무 것도 안 하고 False를 반환 —
    이 경우 init_db()가 빈 인메모리 DB에 새 스키마를 만든다.
    디스크 직결 모드(USE_MEMORY_DB=False)에서는 항상 False(불필요)."""
    _clear_load_caches()
    _apss_bump()        # [2026-11 성능] 다른 세이브를 읽으면 기록 DB 내용이 통째로 바뀐다 — 재사용 값 폐기
    _aip_bump()
    global _clean_mark, _disk_link
    _clean_mark = _disk_link = None
    if not USE_MEMORY_DB or not os.path.exists(DB_PATH):
        return False
    _ensure_mem_anchor()
    src = sqlite3.connect(DB_PATH, timeout=30)
    try:
        dst_pooled = get_conn()
        dst_real = object.__getattribute__(dst_pooled, "_real")
        # [2026-12-22] 정상 종료한 짝인지 보고(위 '짝 표시' 주석), 이제부터 기록 DB가 바뀔 수 있으니 표시를 지운다
        link = _read_link(src, "SELECT value FROM meta WHERE key='hist_link'")
        hlink = _read_link(dst_real, "SELECT link FROM hist.save_link WHERE id=1")
        paired = link is not None and hlink is not None and hlink == f"{link}:{_hist_pages(dst_real):010d}"
        if hlink:
            dst_pooled.execute("DELETE FROM hist.save_link")
            dst_pooled.commit()
        src.backup(dst_real)   # game.db → 인메모리로 전체 복사
        _clean_mark = _main_mark()
        _disk_link = (link, _save_written_seq) if link else None
        # [2026-09 신설, 신민용 리포트: "발롱도르가 아직 안 끝난 시즌의
        # 트로피(챔스 우승 등)를 이미 알고 있다 — season_state는 51주차인데
        # season_individual_awards엔 그 해 30명이 이미 계산돼 있다"] main
        # (game.db)은 이 함수처럼 오토세이브 시점으로만 롤백되는데, hist
        # (game.history.db)는 ATTACH된 실제 디스크 파일이라 매 커밋이 즉시
        # 영구 반영되고 이 백업/복원 대상에서 원래부터 빠져 있다(바로 위
        # 주석 참고). 그래서 "연도전환 처리(hist에 발롱도르 등을 커밋) →
        # 몇 주 더 진행 → 다음 오토세이브 전에 비정상 종료"가 일어나면,
        # 방금 복원된 main은 이전 주차로 돌아왔는데 hist에는 그보다 미래의
        # 시즌 스탯·개인상이 그대로 남아 모순이 생긴다.
        # _compute_season_individual_awards는 "그 연도 행이 하나라도
        # 있으면 그 연도는 영구 스킵"하는 멱등성 체크라, 한 번 이렇게
        # 어긋나면 해당 연도는 트로피가 다 확정된 뒤에도 절대 재계산되지
        # 않고 옛 스냅샷 값에 영구히 고정된다(실제로 챔스 우승 트로피가
        # 통째로 누락된 발롱도르 결과로 확인됨).
        # main이 방금 이 함수로 복원된 "그 시점"을 기준으로, hist에 그
        # 시점보다 미래(현재 진행 중이거나 아직 시작도 안 한 연도)의
        # 기록이 남아있으면 지워서 main/hist를 같은 시점으로 다시 맞춘다
        # — 근본 수정(hist를 스냅샷 대상에 포함시키는 것)은 저장 구조
        # 자체를 바꿔야 해서 더 큰 작업이므로, 이번엔 로드 시점 자가 복구로
        # 대응한다.
        _repair_future_hist_data(dst_pooled, paired)
        from records import past_records as _past
        _past.on_load(dst_pooled)      # [2026-12-25] 기록 DB로 옮긴 지난 기록도 본 DB 시점에 맞춘다
        return True
    finally:
        src.close()


# [2026-09 신설] load_from_disk()가 main을 복원한 직후 hist와의 시점
# 불일치를 감지·복구할 때 지울 대상 표 — year 컬럼을 가진 hist 표 전부.
# team_power_rankings는 컬럼명이 ranking_year/evaluation_year로 다르고
# 발롱도르/야신상 계산과 무관한 별개 서브시스템(파워랭킹)이라 이번 복구
# 범위에서 의도적으로 제외한다(_get_team_trophy_bonus 등 트로피 계산
# 경로가 이 표를 전혀 참조하지 않음을 확인함).
_HIST_YEAR_TABLES_FOR_REPAIR = (
    "ai_player_season_stats", "ai_player_season_stats_by_comp", "ai_player_season_team_stats",
    "ai_player_ovr_history", "ai_player_position_history",
    "ai_player_position_history_half", "season_individual_awards",
    "league_season_standings", "league_season_standings_half",
    "team_season_lineup", "team_season_lineup_half", "team_b_history",
    "team_season_player_stats",   # [2026-12-12] team_season_lineup과 같은 순간에 쓰인다 — 같은 규칙
)


# 현재 연도 행이 그 해 도중에 정상적으로 기록되는 표 → (기록되는 날, 그 날을
# 처리한 직후의 current_week 최소값). main의 season_state가 "그 날을 이미
# 처리했다"고 말할 때만 현재 연도 행이 정당하다. 여기 없는 표는 연도전환
# 때만 그 해(=직전 연도) 행이 생기므로 예전 규칙(year >= current_year 삭제)
# 그대로 둔다.
#   - 196일(28주차 마지막 날): _advance_week가 28→29주로 넘어가며 하반기
#     진입 스냅샷을 찍는다 → 처리 후 current_day=197, current_week=29.
#   - 300일(CLUB_SEASON_END_DAY, 43주차 안): 시즌 스탯·하반기 포메이션/
#     포지션 스냅샷 → 처리 후 current_day=301, current_week=43.
# 주차까지 같이 보는 이유: 연도전환 직후 강제저장(_advance_week 안의
# flush_to_disk_async)은 season_state가 이미 새 연도·1주차로 바뀐 뒤,
# current_day는 아직 옛 값(364)인 순간을 저장할 수 있다. 날짜만 보면 그
# 세이브에서 "새 연도의 미래 스냅샷"을 정당하다고 오판해 남기게 된다.
_HIST_CURRENT_YEAR_SNAPSHOT_DAY = {
    "league_season_standings_half": (196, 29),
    "team_season_lineup_half": (196, 29),
    "ai_player_position_history_half": (196, 29),
    "ai_player_season_stats": (300, 43),
    "ai_player_season_stats_by_comp": (300, 43),
    "ai_player_season_team_stats": (300, 43),
    "team_season_lineup": (300, 43),
    "ai_player_position_history": (300, 43),
    "team_season_player_stats": (300, 43),   # [2026-12-12] team_season_lineup과 같음
}


# [2026-10 버그수정 — 재시작하면 결과가 달라지던 원인] 연도전환(_end_of_season → run_ai_offseason)
# 때 다음 시즌 역할을 _snapshot_season_positions(c, year + 1)로 미리 쓴다(2026-09 "역할은 시즌
# 시작에 정해진다"). 그래서 이 두 표에는 새 연도(= main의 current_year) 행이 전환 직후부터
# 정당하게 있다 — 그 시즌 내내 이적/잔류/은퇴 판단이 이 역할을 읽는다. 그런데 아래 복구는
# 이 표들의 현재 연도 행을 "43주차(300일) 스냅샷 전이면 미래 기록"으로 보고 전부 지웠다
# → 시즌 도중(300일 전)에 저장·불러오기를 하면 그 시즌 역할이 통째로 사라져 세계가 갈라졌다.
# 실측(시드 12345, 2시즌): 1년차 말 세이브에서 이어 돌리면 2년차가 안 끊긴 런과 달랐고
# (2002년 감독 12,392 vs 12,365), 이 삭제만 끄면 안 끊긴 런과 history·스냅샷이 완전히 같았다.
# season_state의 연도 갱신은 _end_of_season이 끝난 뒤라(_advance_week), main이 이미 그 연도면
# 전환분은 반드시 정당하다. 그래서 이 표들은 300일 전에도 미래 연도(year > current_year)만
# 지운다. 300일 뒤의 "연도전환분" 추가 삭제(아래)는 그대로 — 그건 그 해 말 전환(다음 해로
# 넘어가는 중) 기록이라 성격이 다르다.
_HIST_TRANSITION_WRITES_CURRENT_YEAR = frozenset({
    "ai_player_position_history", "team_season_lineup",
    "team_season_player_stats",   # [2026-12-12] team_season_lineup과 같은 순간(다음 시즌 스냅샷)에 쓰인다
})


# [2026-11-22] 기록 화면 통산 장부(record_ledger)의 원본 표 — 아래 복구가 이 표의 행을 지우면 장부도 무효로 보고
# 불러오기 끝(init_db → record_ledger.ensure_valid)에 기록 표에서 다시 만든다(이미 더한 시즌이 지워졌으므로).
_RECORD_LEDGER_SOURCES = ("ai_player_season_stats", "ai_player_season_stats_by_comp", "ai_player_season_team_stats")


def _record_ledger_mark_dirty():
    from records import record_ledger
    record_ledger.mark_dirty()


# 기본키가 (선수, 연도) 순서라 연도로 찾으려면 표를 통째로 읽는 표 — 본 DB와 짝이 맞는 정상 종료 세이브면 검사를 건너뛴다.
_HIST_FULL_SCAN_TABLES = frozenset({
    "ai_player_season_stats", "ai_player_season_stats_by_comp", "ai_player_ovr_history",
    "ai_player_position_history", "ai_player_position_history_half",
})


def _repair_future_hist_data(conn, paired=False):
    """load_from_disk() 직후(=main이 막 복원된 시점) 매번 호출된다. main의
    season_state.current_year보다 같거나 큰 연도의 hist 기록은 main 기준
    "아직 시작도 안 했거나 진행 중이라 완결 처리가 안 됐어야 할" 연도이므로
    존재 자체가 모순이다 — 이 함수가 그런 행을 전부 지워 main/hist를 같은
    시점으로 되맞춘다(위 load_from_disk() 주석의 시나리오 참고).
    paired: 정상 종료로 두 파일의 시점이 같다고 확인됨 — 통째로 읽어야 하는 표(_HIST_FULL_SCAN_TABLES)는 건너뛴다.
    season_state가 아직 없는 완전 신규 세이브(첫 실행)에서는 조용히 스킵."""
    try:
        row = conn.execute("SELECT current_year, current_day, current_week FROM season_state WHERE id=1").fetchone()
    except sqlite3.OperationalError:
        return
    if not row or row["current_year"] is None:
        return
    cutoff_year = row["current_year"]
    cur_day = row["current_day"] or 1
    cur_week = row["current_week"] or 1
    removed_any = False
    # [2026-10 기록 보존 수정 — E-1] 시작 연도의 OVR 이력은 seed_initial_ovr_history가 게임 시작
    # 순간 정상적으로 쓴 기록이다(첫 해 OVR 칸이 비던 버그 수정분). 그런데 아래 규칙은 이 표의
    # 현재 연도 행을 "미래"로 보고 지워서, 첫 시즌 도중 불러오면 26.9만 행이 사라졌다 — 연도전환
    # 때 다시 쓰이지만 군 복무 중·시즌 중 빠진 선수는 그 해 칸이 영구히 비었다(기록실 표시 전용,
    # 게임 로직은 시즌 중 이 표를 읽지 않음). 현재 연도가 시작 연도일 때만 그 해 행을 남긴다 —
    # 다음 연도 이후 행은 예전처럼 지운다. A2의 두 표 예외(_HIST_TRANSITION_WRITES_CURRENT_YEAR)와 별개.
    try:
        _sy_row = conn.execute("SELECT value FROM meta WHERE key='game_start_year'").fetchone()
        _start_year = int(_sy_row[0]) if (_sy_row and _sy_row[0]) else None
    except (sqlite3.OperationalError, TypeError, ValueError):
        _start_year = None
    # [2026-11 버그수정 — 국제대회 개인상이 불러오기 때 지워지던 문제] U-23 올림픽 개인상은 연도전환이
    # 아니라 본선이 끝나는 즉시(competition/olympics.compute_awards) season_individual_awards에 그 해
    # 행으로 저장되고, 연말 개인상 계산(_compute_intl_individual_awards)은 올림픽을 다시 계산하지 않는다.
    # 그런데 아래 규칙은 이 표의 현재 연도 행을 전부 "미래 기록"으로 지워서, 본선이 끝난 뒤 연도전환 전에
    # 저장·불러오기를 하면 그 해 올림픽 개인상이 영구히 사라졌다(실측: 2000년 358일 세이브 → 18행 삭제).
    # main이 "그 대회는 끝났다(status='done')"고 말하는 올림픽의 개인상만 정당한 현재 연도 행으로 남긴다.
    # 그 밖의 현재 연도 행(연말에 계산되는 상)은 예전처럼 지운다.
    try:
        _oly_done = [r[0] for r in conn.execute(
            "SELECT name FROM main.intl_tournaments WHERE year=? AND kind='olympic' AND status='done'",
            (cutoff_year,)).fetchall()]
    except sqlite3.OperationalError:
        _oly_done = []   # 올림픽 이전 세이브 — 예전 규칙 그대로
    for tbl in _HIST_YEAR_TABLES_FOR_REPAIR:
        if paired and tbl in _HIST_FULL_SCAN_TABLES:
            continue
        if tbl == "season_individual_awards" and _oly_done:
            try:
                _ph = ",".join("?" * len(_oly_done))
                cur = conn.execute(
                    f"""DELETE FROM hist.season_individual_awards
                        WHERE year > ? OR (year = ? AND NOT (category = 'intl' AND competition IN ({_ph})))""",
                    (cutoff_year, cutoff_year, *_oly_done))
                if cur.rowcount:
                    removed_any = True
                    print(f"[HIST-REPAIR] hist.{tbl}: year>={cutoff_year} {cur.rowcount}행 삭제"
                          f"(끝난 올림픽 개인상은 보존 — main/hist 시점 불일치 복구)")
            except sqlite3.OperationalError:
                pass
            continue
        # [2026-09 버그수정, 96차 — 헤드리스 세이브를 불러오다 발견] 이 복구는
        # "hist의 현재 연도 행 = 아직 안 끝난 해의 미래 기록"이라는 전제로
        # 만들어졌는데, 그 뒤 스냅샷 타이밍이 현재 연도 도중으로 옮겨졌다
        # (상반기 포메이션/순위 = 28주차 196일, 시즌 스탯·하반기 포메이션·
        # 포지션 = 43주차 300일 — 63~65차). 그래서 29주차 이후에 저장하고 다시
        # 불러오면 이미 정상적으로 찍힌 그 해 상반기 스냅샷이, 44주차 이후면
        # 그 해 시즌 스탯까지 통째로 지워졌다(그 해 발롱도르 후보 0명 등 —
        # 스냅샷 시점은 이미 지나서 다시 찍히지도 않는다). 표마다 "현재 연도
        # 행이 정당하게 존재할 수 있는 날짜"를 두고, main이 그 날을 이미
        # 처리했으면(current_day는 '다음에 처리할 날' — 처리 후 +1) 현재 연도
        # 행은 남긴다. 미래 연도(year > current_year)는 예전처럼 항상 지운다.
        _legit = _HIST_CURRENT_YEAR_SNAPSHOT_DAY.get(tbl)
        try:
            _past_snap = (_legit is not None and cur_day > _legit[0] and cur_week >= _legit[1])
            if _past_snap or tbl in _HIST_TRANSITION_WRITES_CURRENT_YEAR:
                _op = ">"
            else:
                _op = ">="
            if tbl == "ai_player_ovr_history" and _start_year is not None and cutoff_year == _start_year:
                _op = ">"   # E-1: 시작 연도 시드 보존(위 주석)
            # [2026-10 OVR_HIST_SEASON_START] 켜져 있으면 OVR 이력의 올해 행은 연도전환 때 쓴 "올해 시즌
            # 시작 OVR"이라 정당하다(_HIST_TRANSITION_WRITES_CURRENT_YEAR 두 표와 같은 성격) — 미래
            # 연도만 지운다.
            if tbl == "ai_player_ovr_history":
                import constants as _Cov
                if getattr(_Cov, "OVR_HIST_SEASON_START", False):
                    _op = ">"
            cur = conn.execute(f"DELETE FROM hist.{tbl} WHERE year {_op} ?", (cutoff_year,))
            if cur.rowcount:
                removed_any = True
                if tbl in _RECORD_LEDGER_SOURCES:
                    _record_ledger_mark_dirty()
                print(f"[HIST-REPAIR] hist.{tbl}: year{_op}{cutoff_year} {cur.rowcount}행 삭제"
                      f"(main/hist 시점 불일치 복구 — load_from_disk 참고)")
            if _past_snap:
                # 현재 연도 행을 남기는 표라도, 그중 "연도전환 때만" 추가로 쓰이는
                # 행은 43주차 스냅샷이 아니라 main보다 미래(전환 도중 종료된 판)의
                # 기록이다 — 정확히 그 행만 지운다(나머지 43주차 행은 보존).
                #   - ai_player_position_history: 전환 때 _snapshot_season_positions
                #     (only_missing=True)가 "신규 선수"분을 보충한다. 43주차 스냅샷은
                #     같은 순간 시즌 스탯도 같이 쓰므로, 같은 해 시즌 스탯 행이 없는
                #     포지션 행 = 전환 때 쓰인 행이다(실측: 정상 세이브 0행, 전환 후
                #     세이브 23,499행 — 이 조건과 정확히 일치).
                #   - ai_player_season_stats_by_comp의 'cwc': 클럽월드컵만 연도전환
                #     시점(_end_of_season)에 스냅샷한다(43주차 호출은 cwc 제외).
                _extra = None
                if tbl == "ai_player_position_history":
                    _extra = conn.execute(
                        """DELETE FROM hist.ai_player_position_history
                           WHERE year = ? AND NOT EXISTS (
                               SELECT 1 FROM hist.ai_player_season_stats s
                               WHERE s.year = hist.ai_player_position_history.year
                                 AND s.player_id = hist.ai_player_position_history.player_id)""",
                        (cutoff_year,))
                elif tbl == "ai_player_season_stats_by_comp":
                    _extra = conn.execute(
                        "DELETE FROM hist.ai_player_season_stats_by_comp WHERE year = ? AND competition = 'cwc'",
                        (cutoff_year,))
                if _extra is not None and _extra.rowcount:
                    removed_any = True
                    if tbl in _RECORD_LEDGER_SOURCES:
                        _record_ledger_mark_dirty()
                    print(f"[HIST-REPAIR] hist.{tbl}: {cutoff_year}년 연도전환분 {_extra.rowcount}행 삭제"
                          f"(전환 도중 종료된 판의 기록 — 43주차 스냅샷분은 보존)")
        except sqlite3.OperationalError:
            continue  # 이 세이브 버전엔 없는 표/컬럼일 수 있음 — 안전하게 건너뜀
    if removed_any:
        conn.commit()

def _retry_on_windows_lock(func, *args, attempts=8, base_delay=0.2):
    """[2026-08 버그 수정, "게임 세계 생성 직후 PermissionError [WinError 5]"]
    Windows에서는 방금 만든/막 다 쓴 파일을 백신 실시간 검사나 OneDrive
    "바탕화면 폴더 백업"(요즘 Windows 기본 활성화가 흔함) 같은 다른 프로세스가
    아주 짧게(수백 ms~수 초) 붙잡는 경우가 있다 — 이 게임 로직엔 버그가
    없어도 os.remove/os.replace가 그 틈에 걸리면 "액세스가 거부되었습니다"로
    실패한다. 실제로 사용자 리포트도 "같은 명령을 다시 실행하면 사라진다"였는데,
    이는 그 사이 다른 프로세스의 잠금이 풀렸다는 뜻 — 즉 코드가 아니라 타이밍
    문제. macOS/Linux에는 이런 제약이 없어 PermissionError가 안 남는다.
    해결: 실패해도 곧바로 포기하지 않고 짧게 기다렸다 재시도한다(지수 백오프).
    특히 최초 실행 직후의 flush_to_disk()는 세계 전체(11만+ 선수) 데이터라
    파일이 커서 스캔이 오래 걸릴 수 있으므로 여유 있게 재시도한다. 그래도
    끝내 실패하면(다른 이유일 수 있으니) 마지막 예외를 그대로 올린다 —
    조용히 삼키면 저장 자체가 안 됐는데 사용자가 모르게 되므로 안 된다."""
    delay = base_delay
    for i in range(attempts):
        try:
            return func(*args)
        except PermissionError:
            if i == attempts - 1:
                raise
            time.sleep(delay)
            delay = min(delay * 1.6, 2.0)


def flush_to_disk(final=False):
    """라이브 인메모리 DB 내용을 game.db 파일로 백업한다(자동저장·종료 시 호출).
    임시파일에 먼저 백업한 뒤 os.replace로 원자적 치환 — 백업 도중 앱이
    죽어도 기존 세이브 파일은 손상되지 않는다.
    디스크 직결 모드에서는 이미 매 commit이 곧 저장이므로 아무 것도 안 함.

    [2026-09 신설, 신민용 리포트: "들어갈 때랑 끌 때 데이터가 많으면 시간이
    걸린다(30년 vs 5년)"] final=True(앱 종료 시 마지막 저장 전용)면 아래
    pages=1000/sleep=0.005 청크 백업 대신 한 번에 통째로 backup한다. 그
    청크+sleep은 "게임 진행용 풀 커넥션(_pool_conn)과 동시에 공유 캐시
    DB에 접근하는 상황"(주기적 자동저장 중에도 화면이 계속 움직이는 경우)
    에만 의미가 있는 설계인데, closeEvent의 마지막 flush_to_disk()는
    wait_for_pending_flush()로 진행 중이던 비동기 자동저장까지 이미 다
    끝낸 뒤 호출되고, 그 시점 이후로는 앱이 닫히는 중이라 game_engine이
    같은 DB에 새로 쓰기/읽기를 걸 일이 없다 — 즉 잠금을 짧게 풀어줘야 할
    "동시 접근자"가 이 순간엔 존재하지 않는다. 그런데도 기존 코드는 종료
    시에도 항상 청크 경로를 탔고, sleep=0.005는 청크 하나당 고정
    오버헤드라 총 시간이 (전체 페이지수/1000)×0.005초만큼 세이브 크기에
    비례해 누적된다 — 30년치 대용량 세이브에서 5년치보다 종료가 눈에
    띄게 느린 원인 중 하나. final=True일 때 pages=-1(기본값, 한 번의
    step)로 이 누적 sleep을 없앤다 — 백업 결과물(tmp_path 최종 내용)은
    청크 경로와 완전히 동일하고, 원자적 치환(os.replace)도 그대로다.
    자동저장(flush_to_disk_async)은 지금처럼 계속 청크 경로를 쓴다(거긴
    실제로 게임이 계속 진행 중이라 잠금 분할이 여전히 필요하다).

    [2026-07 버그 수정, 2차] "cannot commit - no transaction is active" /
    "not an error" 크래시가 반복됐다.
    원인: _pool_conn은 앱 생명주기 내내 재사용되는 단일 실제 커넥션인데,
    sqlite3.Connection.backup()을 그 커넥션 위에서 직접 호출하면 파이썬의
    암묵적 트랜잭션 추적(BEGIN을 언제 실행했는지 기억하는 내부 상태)이
    backup()의 C-레벨 API 경로를 거치면서 틀어졌다. 1차 수정(backup 직후
    바로 commit해서 착각 상태를 지우는 방식)으로 commit() 크래시는
    없앴지만, 그 다음 execute() 자체가 "not an error"로 터지는 변종이
    또 나왔다 — 즉 이 커넥션을 backup()에 한 번이라도 관여시키는 이상
    상태 오염 가능성 자체가 근본적으로 남아있었다.
    진짜 수정: 애초에 게임 진행용 풀 커넥션(_pool_conn)을 backup()에
    아예 관여시키지 않는다. 인메모리 DB가 공유 캐시 모드
    (cache=shared)라서, 같은 URI로 새 커넥션을 하나 더 열면 그 커넥션도
    똑같은 라이브 데이터를 그대로 볼 수 있다 — 그 '별도 스냅샷 커넥션'
    으로만 backup()을 수행하고 끝나면 바로 닫아버리면, 게임 진행용
    풀 커넥션의 트랜잭션 상태는 이 함수 실행 전후로 단 1비트도 안 바뀐다.
    """
    if not USE_MEMORY_DB:
        return
    _ensure_mem_anchor()
    # [2026-11 성능] 같은 임시 파일(.tmp)을 두 저장이 동시에 쓰지 않게 직렬화한다(아래
    # _flush_to_disk_via_memory_copy 주석). 이 경로는 "지금 상태"를 읽어 바로 쓰므로 순번을 여기서 받는다.
    with _disk_write_lock:
        _seq = _next_save_seq()
        _mark = _main_mark()                 # 읽기 시작 전의 표시 — 그 뒤 바뀐 것은 다음에 "바뀜"으로 잡힌다
        _flush_to_disk_locked(final)
        _mark_save_written(_seq, _mark)


def _flush_to_disk_locked(final):
    tmp_path = DB_PATH + ".tmp"
    if os.path.exists(tmp_path):
        _retry_on_windows_lock(os.remove, tmp_path)
    # 게임 진행용 풀 커넥션(_pool_conn)은 절대 안 건드린다 — 공유 캐시
    # URI로 새 스냅샷 커넥션을 열어서 그걸로만 backup 하고 바로 닫는다.
    src_snapshot = sqlite3.connect(_MEM_URI, uri=True, timeout=30)
    dst = sqlite3.connect(tmp_path, timeout=30)
    try:
        # [2026-08 성능수정, 프로파일링으로 확인: "3주차에 47초 멈춤"]
        # backup(dst)를 인자 없이 부르면 pages=-1(기본값) — SQLite가
        # 전체 DB를 단 한 번의 step으로 통째로 복사하며, 그 한 번의
        # step이 끝날 때까지 소스(공유 캐시 인메모리 DB)에 대한 잠금을
        # 계속 쥐고 있는다. 이 백업은 백그라운드 스레드(flush_to_disk_async)
        # 에서 실행되는데, 그 사이에도 게임 진행용 풀 커넥션(_pool_conn)이
        # 계속 같은 공유 캐시 DB에 읽기/쓰기를 시도하므로 — 세이브가
        # 커질수록(수백MB) 이 '한 번의 step'이 오래 걸리고, 그동안 메인
        # 스레드의 평범한 SELECT/UPDATE 하나가 수십 초씩 막히는 현상이
        # 실측됐다(예: SELECT * FROM my_player WHERE id=1 한 줄이 47초).
        # pages=N(작은 양수)과 sleep을 주면 SQLite가 내부적으로 N페이지씩
        # 나눠 복사하면서 각 조각 사이마다 잠금을 짧게 풀어준다(공식 문서가
        # "살아있는 DB를 백업할 때" 권장하는 방식 그대로) — 그 틈새로 메인
        # 스레드가 자기 쿼리를 정상적으로 끼워 넣을 수 있게 된다. 결과물
        # (tmp_path에 최종적으로 만들어지는 파일 내용)은 완전히 동일한
        # 전체 스냅샷이고, 그 다음의 os.replace() 원자적 치환도 그대로다 —
        # 바뀌는 건 "복사가 스레드 하나를 얼마나 오래 막느냐"뿐, 세이브
        # 내용이나 게임 로직에는 전혀 영향이 없다.
        if final:
            src_snapshot.backup(dst)
        else:
            src_snapshot.backup(dst, pages=1000, sleep=0.005)
    finally:
        dst.close()
        src_snapshot.close()
    _retry_on_windows_lock(os.replace, tmp_path, DB_PATH)


# [2026-11 성능, 신민용 리포트: "1년 돌리는 게 너무 오래 걸리고 데이터가 쌓일수록 더 걸린다"]
# 자동저장(비동기)이 끝날 때까지 메인 쪽 DB 조회가 통째로 멈추던 문제(34시즌 세이브에서 4주마다 약 5초,
# 1년 13회 = 약 65초 — 로그의 [진행 총계] 밖 빈 구간).
#   · 원인: 저장 스레드가 "라이브 메모리 DB → 디스크 파일"을 직접 복사하는 동안 소스(공유 캐시 메모리 DB)를
#     계속 쥐고 있었다. pages=1000/sleep=0.005 청크 백업은 조각 사이에 양보하려는 의도였지만 실측상 그렇게
#     동작하지 않는다 — 파이썬 backup()의 sleep은 "잠금 충돌이 났을 때"만 쉬고 조각 사이에는 쉬지 않아서
#     저장 스레드가 곧바로 다음 조각을 집는다(실측: 400MB 복사 내내 메인 스레드 조회 1건이 끝까지 대기).
#     조각 사이에 실제로 쉬게 고치는 방법은 쓸 수 없다 — 메모리 DB는 백업 도중 다른 커밋이 끼면 SQLite가
#     백업을 처음부터 다시 시작하므로, 게임이 진행 중이면 저장이 끝나지 않는다.
#   · 수정: 자동저장만 두 단계로 나눈다. ① 라이브 메모리 DB → 저장 스레드 전용 메모리 사본(메모리끼리라
#     디스크 속도와 무관하게 짧다 — 이 동안만 게임이 기다린다) ② 그 사본 → 디스크 파일(.tmp) → 원자적
#     치환. ②는 게임이 쓰는 DB를 전혀 건드리지 않아 게임이 그대로 진행된다.
#   · 저장되는 내용은 예전과 같은 "한 시점의 전체 스냅샷"이다(커밋 중간 상태는 백업 API가 거부·재시도).
#     종료 시 마지막 저장(final=True)·동기 저장 경로는 그대로다.
#   · 메모리: ②가 끝날 때까지 본 DB 크기만큼 더 쓴다. 사본을 못 만들면(메모리 부족 등) 예전 방식으로 저장.
#   · 순서 보장: 디스크 쓰기는 _disk_write_lock으로 한 번에 하나만. 각 저장은 "소스를 읽기 시작한 순서"대로
#     순번을 받고, 더 새 저장이 이미 디스크에 반영됐으면 낡은 사본은 쓰지 않는다(종료 직전 마지막 저장이
#     뒤늦게 끝난 자동저장 사본에 덮이는 일을 막는다).
_disk_write_lock = threading.Lock()
_save_seq_lock = threading.Lock()
_save_seq = 0            # 소스를 읽기 시작한 순서
_save_written_seq = 0    # 디스크에 반영된 가장 최근 순번


def _next_save_seq():
    global _save_seq
    with _save_seq_lock:
        _save_seq += 1
        return _save_seq


def _mark_save_written(seq, mark=None):
    global _save_written_seq, _clean_mark
    with _save_seq_lock:
        if seq > _save_written_seq:
            _save_written_seq = seq
            _clean_mark = mark


def _flush_to_disk_via_memory_copy():
    """자동저장 전용 — 위 주석의 두 단계 저장. 실패하면 예외를 그대로 올린다(호출부가 예전 방식으로 대체)."""
    if not USE_MEMORY_DB:
        return
    _ensure_mem_anchor()
    snap = sqlite3.connect(":memory:", timeout=30, check_same_thread=False)
    try:
        seq = _next_save_seq()
        mark = _main_mark()
        src = sqlite3.connect(_MEM_URI, uri=True, timeout=30)
        try:
            src.backup(snap, sleep=0.005)      # ① 한 번에 통째로(메모리 → 메모리)
        finally:
            src.close()
        with _disk_write_lock:                 # ② 사본 → 디스크. 게임 DB와 무관
            if seq < _save_written_seq:
                return                         # 더 새 저장이 이미 디스크에 있다
            tmp_path = DB_PATH + ".tmp"
            if os.path.exists(tmp_path):
                _retry_on_windows_lock(os.remove, tmp_path)
            dst = sqlite3.connect(tmp_path, timeout=30)
            try:
                snap.backup(dst)
            finally:
                dst.close()
            _retry_on_windows_lock(os.replace, tmp_path, DB_PATH)
            _mark_save_written(seq, mark)
    finally:
        snap.close()


# [2026-08 신설, 신민용 리포트: "진행 버튼 누를 때 4주마다 한 번씩 0.7~1초
# 멈춘다"] [PERF-DAY] 계측으로 확인됨 — flush_to_disk()는 전체 DB를
# 디스크에 backup하는 진짜 I/O라서, 게임 진행 흐름(advance_days) 안에서
# 동기로 부르면 그 시간만큼 화면이 그대로 멈춘다. 위 docstring에도
# 적혀있듯 이 백업은 이미 게임 진행용 풀 커넥션(_pool_conn)과 완전히
# 분리된 별도 스냅샷 커넥션만 건드리도록 설계돼 있다 — 그래서 백그라운드
# 스레드에서 돌려도 게임 진행 커넥션과 절대 충돌하지 않는다. 저장
# 자체(내용·주기·안전성)는 완전히 동일하게 유지하고, "어느 스레드에서
# 도느냐"만 바꾼다.
_flush_thread: "threading.Thread | None" = None
_flush_thread_lock = threading.Lock()


def flush_to_disk_async():
    """flush_to_disk()를 백그라운드 스레드에서 실행 — 게임 진행(advance_days)
    중 주기적 자동저장에 쓴다. 이미 백업이 진행 중이면(정상적으로는 겹칠
    일이 거의 없지만 안전하게) 이번 호출은 조용히 건너뛴다 — 다음
    자동저장 주기(몇 주 뒤)에 다시 시도되고, 앱 종료 시 closeEvent가
    항상 wait_for_pending_flush() + 동기 flush_to_disk()로 최종 저장을
    보장하므로 데이터 유실은 없다."""
    global _flush_thread
    if not USE_MEMORY_DB:
        return
    with _flush_thread_lock:
        if _flush_thread is not None and _flush_thread.is_alive():
            return  # 이미 진행 중 — 건너뜀
        def _worker():
            try:
                # [2026-09 신설, 히스토리 writer 불변식 5] main을 디스크에
                # 쓰기 "전"에 반드시 먼저 hist 큐를 비운다 — "main.db의
                # 이번 저장 시점엔 그 시점에 필요한 hist도 반드시 이미
                # 있다"를 지키기 위함. drain이 실패하면(워커 오류) 이번
                # 자동저장은 통째로 건너뛴다 — main만 먼저 저장해버리면
                # main이 hist보다 앞서가는, 원래 막으려던 그 상태가
                # 그대로 재현되기 때문이다. 다음 자동저장 주기(4주 뒤)에
                # 다시 시도된다 — 이 스레드는 main 백업 스레드와 별개라
                # 서로를 기다리는 순환 의존 없이 한 방향(hist→main)으로만
                # 기다린다.
                history_drain()
                try:
                    _flush_to_disk_via_memory_copy()     # [2026-11 성능] 게임을 막는 시간을 메모리 복사로 줄임
                except Exception as _e2:
                    _history_log(f"[AUTOSAVE] 메모리 사본 저장 실패 — 예전 방식으로 저장합니다: {_e2!r}")
                    flush_to_disk()
            except Exception as _e:
                _history_log(f"[AUTOSAVE] 이번 자동저장을 건너뜁니다: {_e!r}")
        _flush_thread = threading.Thread(target=_worker, daemon=True,
                                         name="flush_to_disk_async")
        _flush_thread.start()


def wait_for_pending_flush(timeout=10):
    """[2026-08 신설] 앱 종료 등 '저장이 반드시 끝나야 하는' 시점에 호출 —
    진행 중인 비동기 백업 스레드가 있으면 끝날 때까지 기다린다. 이후
    호출부가 마지막으로 동기 flush_to_disk()를 한 번 더 부르면, 그 사이
    바뀐 최신 상태까지 확실히 저장된다."""
    global _flush_thread
    t = _flush_thread
    if t is not None and t.is_alive():
        t.join(timeout=timeout)


# ─── 히스토리 비동기 writer ──────────────────────────────────────
# [2026-09 신설, 84차+이번 세션에서 진단한 "스냅샷INSERT" commit 지연
#  (15년 세이브 기준 0.1s→1.5~1.6s, 계속 성장하는 구조) 해결책 — 신민용+GPT
#  합의 설계]
#
# 반드시 지켜야 하는 불변식:
#  1. hist.db에 "게임 진행 중" INSERT/UPDATE/DELETE/COMMIT하는 코드는 이
#     워커(_history_worker_loop) 하나뿐이다. 다른 곳에서 hist.<표>에 직접
#     execute()하지 않는다 — 그래야 hist.db(WAL)의 동시 writer가 항상
#     1개로 고정되어 락 경합 자체가 생기지 않는다(로드 시 1회성 마이그레이션/
#     _repair_future_hist_data는 게임 진행 중이 아니라 로드 시점 전용이라
#     예외 — 워커 시작 전에 끝나므로 겹치지 않는다).
#  2. 각 호출부는 "그 순간(메인 스레드) 이미 완성된 행 목록"만 넘긴다.
#     워커는 절대 현재 DB 상태를 다시 읽어 과거 스냅샷을 재구성하지 않는다
#     — 순수하게 넘겨받은 kind(=SQL)+행을 그대로 재생만 한다.
#  3. FIFO 순서를 절대 보존한다. season_individual_awards는 INSERT OR
#     IGNORE라 "먼저 들어온 행이 이긴다"는 순서의존 로직이 이미 있다
#     (game_engine._save_individual_award_rows 주석 참고) — 워커가 임의로
#     재정렬하거나 종류별로 묶어 처리하지 않는다.
#  4. 표별 기존 SQL(REPLACE/IGNORE)을 그대로 유지한다 — 호출부는 kind
#     문자열만 넘기고 실제 SQL은 아래 _HISTORY_TASK_SQL에서만 고른다.
#     임의 SQL이 큐를 통해 실행될 길은 없다.
#  5. 오토세이브/종료 직전엔 반드시 먼저 history_drain()한다 — "main.db의
#     특정 저장 시점엔 그 시점에 필요한 hist도 반드시 이미 있다"는
#     불변식을 지키기 위함(flush_to_disk_async/ui.main_window.closeEvent
#     참고). drain이 실패하면 그 저장 자체를 건너뛴다.
#  6. 워커 예외는 절대 삼키지 않는다 — history_drain()이 그대로 재전파해서
#     호출부(오토세이브/종료)가 "이번 저장은 건너뛴다"로 판단하게 한다.
#  7. _repair_future_hist_data는 수정 없이 그대로 안전망으로 둔다.
#
# task 경계는 함수 단위가 아니라 "기존 코드가 실제로 hist에 쓰던 그 순간"
# 단위다 — 예를 들어 위치 스냅샷 하나가 team_season_lineup과 ai_player_
# position_history 두 종류를 만들면, 그 두 executemany가 각각 별개 task로
# (그 순서 그대로) 큐에 들어간다.
import queue as _queue

_HISTORY_TASK_SQL = {
    "ai_player_ovr_history":
        "INSERT OR REPLACE INTO ai_player_ovr_history(player_id, year, ovr) VALUES (?,?,?)",
    "ai_player_position_history":
        "INSERT OR REPLACE INTO ai_player_position_history(player_id, year, position, role) VALUES (?,?,?,?)",
    "team_season_lineup":
        "INSERT OR REPLACE INTO team_season_lineup"
        "(team_id, year, formation, slots_json, bench_json) VALUES (?,?,?,?,?)",
    "ai_player_position_history_half":
        "INSERT OR REPLACE INTO ai_player_position_history_half(player_id, year, position, role) VALUES (?,?,?,?)",
    "team_season_player_stats":   # [2026-12-12 게임 모드] team_season_lineup과 같은 순간·같은 큐
        "INSERT OR REPLACE INTO team_season_player_stats(year, player_id, st) VALUES (?,?,?)",
    "team_season_lineup_half":
        "INSERT OR REPLACE INTO team_season_lineup_half"
        "(team_id, year, formation, slots_json, bench_json) VALUES (?,?,?,?,?)",
    "ai_player_season_stats":
        "INSERT OR REPLACE INTO ai_player_season_stats"
        "(player_id, year, team_id, matches, goals, assists, rating, clean_sheets, saves, goals_conceded, starts_est) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
    "ai_player_season_team_stats":
        "INSERT OR REPLACE INTO ai_player_season_team_stats"
        "(player_id, year, team_id, half, matches, goals, assists, rating, clean_sheets, saves, goals_conceded) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
    "ai_player_season_stats_by_comp":
        "INSERT OR REPLACE INTO ai_player_season_stats_by_comp"
        "(player_id, year, competition, matches, goals, assists, rating, clean_sheets, saves, goals_conceded) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
    "season_individual_awards":
        """INSERT OR IGNORE INTO season_individual_awards(
                year, award_type, rank, player_id, team_id, position, total_score,
                score_trophy, score_rating, score_goals_assists, score_position_adj, goal_event_id,
                category, team_name, nationality, nat_flag, award_kind, competition,
                league_country, league_tier, stat_goals, stat_assists, stat_saves, stat_goals_conceded,
                team_trophy, national_trophy, individual_trophy, xi_formation, xi_slot)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
}
# [주의] 위 SQL은 워커 전용 커넥션이 hist.db 파일을 'main' 스키마로 직접
# 여는 것이므로 "hist." 접두어가 없다 — 메인 커넥션의 hist.<표>(ATTACH된
# 이름)와 워커 커넥션의 <표>(그 파일을 직접 연 이름)는 물리적으로 완전히
# 같은 파일·같은 표를 가리킨다.


class HistoryTask:
    __slots__ = ("seq", "kind", "rows")
    def __init__(self, seq, kind, rows):
        self.seq = seq
        self.kind = kind
        self.rows = rows


_history_queue: "_queue.Queue" = _queue.Queue()
_history_seq_lock = threading.Lock()
_history_seq_counter = 0
_history_worker_thread: "threading.Thread | None" = None
_history_worker_start_lock = threading.Lock()
_history_worker_error: "Exception | None" = None
_history_worker_dead = False
_history_metrics_lock = threading.Lock()
_history_pending = 0            # 큐에 남아있는(아직 커밋 안 된) task 수
_history_max_pending_seen = 0   # 지금까지 관측된 최대 backlog — 워커가
                                 # 게임 진행 속도를 따라가는지 진단용
_history_last_completed_seq = 0


def _history_log(msg):
    """ai_lifecycle._perf_log와 동일한 목적(콘솔+live_sim.log) — database.py는
    game_engine을 최상단에서 import할 수 없어(순환 import) 지연 import로
    같은 패턴을 재사용한다."""
    print(msg)
    try:
        from game_engine import _live_debug
        _live_debug(msg)
    except Exception:
        pass


# ── [2026-11-22 신설, 신민용 승인] 뒤쪽(낮은 우선순위) 기록 작업 ───────────────────────────────────
# 기록 화면 통산 장부(record_ledger)처럼 게임이 다시 읽지 않는 쓰기는 위 FIFO 큐에 넣지 않는다 — 넣으면 게임이
# 기록 표를 읽기 직전 동기화(history_sync_for_read)가 그것까지 기다린다(실측: 43주 스냅샷 직후 국가대표 선발 동기화가
# 장부 합산 약 4.5초를 그대로 기다림). 같은 쓰기 스레드가 FIFO 큐가 비어 있을 때만 한 단계씩(짧은 트랜잭션 하나)
# 처리하고, 게임 기록 작업이 들어오면 그 단계가 끝나는 대로 게임 작업을 먼저 한다. 그래서:
#   · 게임 쪽 동기화(history_drain(main_only=True))는 뒤쪽 작업을 기다리지 않는다 — 기다려도 한 단계(짧다)뿐.
#   · 저장·종료·새 게임(history_drain() 기본값)은 뒤쪽 작업까지 다 끝난 뒤에 main을 저장한다 — "main이 기록 DB보다
#     앞서지 않는다"(불변식 5)가 장부에도 그대로 성립한다.
#   · 쓰기 스레드는 하나뿐이라 두 작업이 같은 파일을 동시에 쓰는 일은 없다. 게임 결과(표 내용·난수)는 이 작업과
#     무관하다 — 게임 로직은 장부 표를 읽지 않는다.
# 작업 = (kind, rows) → 쓰기 스레드가 _HISTORY_BG_JOB_FACTORY[kind](conn, rows) 생성기를 만들어 next()마다 커밋.
import collections as _collections

_HISTORY_WAKE = "__wake__"
_history_bg_jobs = _collections.deque()   # [kind, rows, 생성기 또는 None]
_history_bg_idle = threading.Event()
_history_bg_idle.set()
HISTORY_BG_WAIT_STATS = {"waits": 0, "seconds": 0.0, "callers": [], "main_join_during_bg": 0, "main_join_during_bg_s": 0.0}   # 진단용 — 저장 등이 뒤쪽 작업을 실제로 기다린 횟수·시간


def _history_bg_factory(kind):
    if kind == "record_ledger":
        from records import record_ledger
        return record_ledger.bg_job
    raise ValueError(f"알 수 없는 뒤쪽 기록 작업: {kind!r}")


def _history_bg_step(conn):
    """쓰기 스레드 전용 — 맨 앞 뒤쪽 작업을 한 단계 진행하고 커밋. 실패하면 그 작업만 버린다(롤백) —
    장부에 남은 진행 중 표시가 다음 불러오기 때 재구축을 일으킨다(record_ledger.ensure_valid)."""
    job = _history_bg_jobs[0]
    try:
        if job[2] is None:
            job[2] = _history_bg_factory(job[0])(conn, job[1])
        try:
            next(job[2])
            conn.commit()
            return
        except StopIteration:
            conn.commit()
    except Exception as e:
        _history_log(f"[HIST-WORKER] 뒤쪽 작업 {job[0]} 실패(이 작업만 건너뜀): {e!r}")
        try:
            conn.rollback()
        except Exception:
            pass
    _history_bg_jobs.popleft()
    if not _history_bg_jobs:
        _history_bg_idle.set()


def history_enqueue_background(kind, rows):
    """뒤쪽 기록 작업 추가(위 주석) — 즉시 반환. rows는 이 순간 내용으로 고정한다."""
    _history_bg_factory(kind)   # 알 수 없는 kind면 여기서 바로 알린다
    _history_bg_idle.clear()
    _history_bg_jobs.append([kind, tuple(rows), None])
    global _history_pending, _history_max_pending_seen
    with _history_metrics_lock:
        _history_pending += 1
        _history_max_pending_seen = max(_history_max_pending_seen, _history_pending)
    _ensure_history_worker_started()
    _history_queue.put(HistoryTask(0, _HISTORY_WAKE, ()))   # 큐에서 잠든 쓰기 스레드를 깨운다


# [2026-12 성능, 1차 패치 database.py 부분 복구] 기록 쓰기를 한 행씩(executemany) 넣지 않고 여러 행을 한 문장
# (INSERT ... VALUES (...),(...),...)으로 넣는다. 한 행씩 넣으면 26만 행을 쓰는 동안 이 스레드가 행마다 GIL을 잡았다
# 놓기를 반복해, 진행 스레드의 큰 SELECT가 몇 배 느려졌다(43주차 실측: 선수 27만 명 조회 0.43초 → 3.25초, 리스케일
# 2.9만 명 조회 0.29초 → 2.5초).
# [결과 동일] SQLite는 여러 행 VALUES를 앞에서부터 한 행씩, 행마다 같은 충돌 처리(OR REPLACE / OR IGNORE)로 넣는다 —
# 같은 문장 안에서 같은 키가 겹쳐도 한 행씩 넣은 것과 같다(REPLACE는 나중 행, IGNORE는 먼저 행이 남는다). 행 순서도
# 그대로 넘긴다. 바인딩 변수 상한(SQLITE_LIMIT_VARIABLE_NUMBER — 빌드에 따라 999 또는 32766)을 넘지 않게 나눈다.
# 열 수가 안 맞는 행이 섞여 있거나 문장 모양을 못 알아보면 예전처럼 executemany(그 경우 오류도 예전과 같다).
_HISTORY_MULTI_ROWS = 200
_HISTORY_MULTI_CACHE: dict = {}     # (kind, 행 수) -> 문장


def _history_var_limit(conn):
    try:
        return int(conn.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER))
    except Exception:
        return 999


def _history_exec_rows(conn, kind, sql, rows):
    k = sql.rfind("VALUES")
    tail = sql[k + 6:] if k >= 0 else ""
    ncols = tail.count("?")
    if k < 0 or ncols <= 0 or tail.strip().replace(" ", "") != "(" + ",".join("?" * ncols) + ")":
        conn.executemany(sql, rows)
        return
    rows = rows if isinstance(rows, (list, tuple)) else list(rows)
    if any(len(r) != ncols for r in rows):
        conn.executemany(sql, rows)
        return
    per = max(1, min(_HISTORY_MULTI_ROWS, _history_var_limit(conn) // ncols))
    head = sql[:k] + "VALUES "
    grp = "(" + ",".join("?" * ncols) + ")"
    for i in range(0, len(rows), per):
        chunk = rows[i:i + per]
        n = len(chunk)
        stmt = _HISTORY_MULTI_CACHE.get((kind, n))
        if stmt is None:
            stmt = _HISTORY_MULTI_CACHE[(kind, n)] = head + ",".join([grp] * n)
        params = []
        for r in chunk:
            params.extend(r)
        conn.execute(stmt, params)


def _history_worker_loop():
    global _history_worker_error, _history_worker_dead, _history_last_completed_seq, _history_pending
    conn = sqlite3.connect(_history_db_path(), timeout=30)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.OperationalError:
        pass
    try:
        while True:
            if _history_bg_jobs and not _history_worker_dead:
                # [2026-11-22] 뒤쪽(낮은 우선순위) 작업 — 게임 기록 작업이 없을 때만 한 단계씩(아래 주석)
                try:
                    task = _history_queue.get_nowait()
                except _queue.Empty:
                    _history_bg_step(conn)
                    continue
            else:
                task = _history_queue.get()
            try:
                if task is None:   # shutdown 신호(현재 미사용, 확장 대비)
                    break
                if _history_worker_dead:
                    # 이미 죽은 상태에서 들어온 task — 순서를 보존할 수
                    # 없으므로 실행하지 않고 그대로 흘려보낸다(다음
                    # history_drain()이 이 상태를 알려준다 — 불변식 6).
                    continue
                try:
                    if task.kind == _HISTORY_WAKE:
                        continue   # 뒤쪽 작업 깨우기 신호(아래 history_enqueue_background) — 할 일 없음
                    sql = _HISTORY_TASK_SQL[task.kind]
                    if task.rows:
                        # [2026-12-25] 팀 라인업 두 표는 여기서 압축해 넣는다 — 게임 스레드는 기다리지 않는다(records/lineup_pack.py)
                        _rows = _lineup_pack.pack_rows(task.rows) if task.kind in _lineup_pack.TABLES else task.rows
                        _history_exec_rows(conn, task.kind, sql, _rows)
                    conn.commit()
                    with _history_metrics_lock:
                        _history_last_completed_seq = task.seq
                except Exception as e:
                    _history_log(f"[HIST-WORKER] seq={task.seq} kind={task.kind} 실패: {e!r}")
                    _history_worker_error = e
                    _history_worker_dead = True
            finally:
                with _history_metrics_lock:
                    _history_pending = max(0, _history_pending - 1)
                _history_queue.task_done()
    finally:
        conn.close()


def _ensure_history_worker_started():
    global _history_worker_thread
    with _history_worker_start_lock:
        if _history_worker_thread is not None and _history_worker_thread.is_alive():
            return
        _history_worker_thread = threading.Thread(
            target=_history_worker_loop, daemon=True, name="history_writer")
        _history_worker_thread.start()


def history_enqueue(kind, rows):
    """게임 진행 중 hist 표에 쓸, 이미 완성된 행 목록을 큐에 넘긴다 —
    여기서는 DB에 아무것도 쓰지 않고 즉시 반환한다(불변식 2). 실제 커밋은
    단일 워커 스레드가 FIFO 순서 그대로 담당한다(불변식 1, 3).
    kind는 반드시 _HISTORY_TASK_SQL에 등록된 문자열이어야 한다."""
    if kind not in _HISTORY_TASK_SQL:
        raise ValueError(f"알 수 없는 history task kind: {kind!r}")
    if _history_worker_dead:
        # 이전 실패가 아직 history_drain()으로 확인되지 않은 상태 — 여기서
        # 조용히 계속 쌓이게 두면 순서 보장이 깨진 채로 게임만 진행되므로
        # 즉시 알린다(불변식 6).
        raise RuntimeError(
            "history writer가 이전 오류로 중단된 상태입니다 — history_drain()으로 "
            "먼저 오류를 확인해야 합니다") from _history_worker_error
    rows = tuple(rows)   # 호출부가 이후 원본 리스트를 재사용/변경해도
                          # 안전하도록 이 시점 내용으로 스냅샷 고정(불변식 2)
    if _APSS_WATCH and "ai_player_season_stats" in kind:
        _apss_bump()        # [2026-11 성능] 위 _APSS_GEN 주석 — 큐로 들어오는 쓰기
    global _history_seq_counter, _history_pending, _history_max_pending_seen
    with _history_seq_lock:
        _history_seq_counter += 1
        seq = _history_seq_counter
    with _history_metrics_lock:
        _history_pending += 1
        _history_max_pending_seen = max(_history_max_pending_seen, _history_pending)
    _ensure_history_worker_started()
    _history_queue.put(HistoryTask(seq, kind, rows))


def history_drain(main_only=False):
    """지금까지 enqueue된 모든 history task가 실제로 hist.db에 커밋될
    때까지 기다린다(큐가 비어 있으면 즉시 반환). 워커가 그 사이 실패했다면
    (불변식 6) 그 예외를 그대로 다시 던진다 — 호출부(오토세이브/종료)는
    이걸 받아 "이번 저장은 건너뛴다"로 처리해야 한다.
    두 곳에서 필수로 호출한다: (1) main을 디스크에 쓰기 직전(flush_to_disk_
    async/종료) — main이 hist보다 앞서지 않게(불변식 5), (2) 게임 로직이
    "방금 큐에 넣은 hist 데이터"를 같은 시즌 안에서 다시 읽어야 할 때
    (예: 발롱도르 계산 직전 — hist read-after-write 의존성)."""
    _td = time.perf_counter()
    _bg_active = bool(_history_bg_jobs)
    _history_queue.join()
    _perf_wait_slot()["drain_s"] += time.perf_counter() - _td
    if _bg_active:   # 진단 — 뒤쪽 작업이 진행 중일 때의 게임 쪽 대기(게임 기록 작업 몫까지 포함한 상한)
        HISTORY_BG_WAIT_STATS["main_join_during_bg"] += 1
        HISTORY_BG_WAIT_STATS["main_join_during_bg_s"] += time.perf_counter() - _td
    if _history_worker_dead:
        raise RuntimeError("history writer 실패 — hist.db 저장이 중단됐습니다") from _history_worker_error
    # [2026-11-22] main_only=False(기본 — 저장·종료·새 게임 등)면 뒤쪽 작업(장부)까지 끝날 때까지 기다린다.
    # 게임이 기록 표를 다시 읽기 직전 동기화(history_sync_for_read)만 main_only=True — 게임은 장부를 읽지 않는다.
    if not main_only and not _history_bg_idle.is_set():
        _tb = time.perf_counter()
        while not _history_bg_idle.wait(0.05):
            if _history_worker_dead:
                raise RuntimeError("history writer 실패 — hist.db 저장이 중단됐습니다") from _history_worker_error
            _ensure_history_worker_started()
        _history_queue.join()
        _w = time.perf_counter() - _tb
        HISTORY_BG_WAIT_STATS["waits"] += 1
        HISTORY_BG_WAIT_STATS["seconds"] += _w
        if _w > 0.05:
            try:
                _f = sys._getframe(1)
                HISTORY_BG_WAIT_STATS["callers"].append((f"{os.path.basename(_f.f_code.co_filename)}:{_f.f_code.co_name}:{_f.f_lineno}", round(_w, 3)))
                del HISTORY_BG_WAIT_STATS["callers"][:-20]
            except Exception:
                pass


# [2026-11-01 신설, 신민용 승인 — 비동기 기록 DB 경합 수정]
# 시뮬레이션이 history_writer가 쓰는 표(_HISTORY_TASK_SQL의 9종)를 다시 읽어 판단에 쓰기 직전에 부른다.
# 예전엔 history_drain()만 부르거나(일부) 아예 안 불러서, 실행 속도(CPU 경합)에 따라 같은 시드도 결과가 갈렸다
# — 실측: 원본 코드 1시즌 해시가 단독 실행 db58bbcf… / 동시 실행 153a6df…, 기록 쓰기를 1초 늦추면 153a6df…,
# 즉시 쓰게 하면 31b6907…. 순서:
#   ① 본 연결의 진행 중 트랜잭션 커밋 — 열린 트랜잭션이 이미 hist를 읽었으면 그 시점 스냅샷이 끝까지 유지돼
#      drain 뒤에도 새 기록이 안 보이고, 본 연결이 hist에 직접 쓴 것이 있으면(_compute_season_individual_awards의
#      DELETE) 그 잠금 때문에 워커가 막힌다(drain만 하면 교착 → 워커 30초 시간초과로 중단, 실측).
#   ② 기록 큐 완료 대기(history_drain).
#   ③ 반환 뒤 호출부가 조회 → 판단·난수 소비.
# 중복 대기 방지: 마지막 동기화 이후 새로 큐에 들어간 기록이 없으면(enqueue 순번 그대로) 커밋도 대기도 하지 않는다.
# 커밋은 데이터 내용·난수·기록 순서를 바꾸지 않는다(트랜잭션 경계만 바뀐다).
_history_synced_seq = 0
HISTORY_READ_SYNC_STATS = {"calls": 0, "synced": 0, "skipped": 0, "commits": 0, "wait_s": 0.0, "max_backlog": 0}


def history_sync_for_read():
    """비동기 기록 표를 읽기 직전 동기화(위 주석). 반환: 실제로 동기화했으면 True, 생략했으면 False."""
    global _history_synced_seq
    st = HISTORY_READ_SYNC_STATS
    st["calls"] += 1
    with _history_seq_lock:
        seq = _history_seq_counter
    if seq == _history_synced_seq:
        st["skipped"] += 1
        return False
    with _history_metrics_lock:
        if _history_pending > st["max_backlog"]:
            st["max_backlog"] = _history_pending
    conn = get_conn()
    if getattr(conn, "in_transaction", False):
        conn.commit()
        st["commits"] += 1
    _t0 = time.perf_counter()
    history_drain(main_only=True)   # [2026-11-22] 게임이 읽는 기록 표만 — 뒤쪽 작업(장부)은 기다리지 않는다
    st["wait_s"] += time.perf_counter() - _t0
    _history_synced_seq = seq
    st["synced"] += 1
    return True


def history_backlog():
    """진단용 — 현재 큐에 남은 task 수, 지금까지 관측된 최대 backlog, 마지막
    완료 task의 seq. 평소엔 0~1을 오가는 게 정상이고, 시즌이 지날수록
    꾸준히 늘어난다면(예: 10주차 4 → 20주차 37 → 30주차 152) 워커가 게임
    진행 속도를 못 따라가고 있다는 뜻 — [PERF-HIST-Q] 등으로 로그에 찍어
    확인한다."""
    with _history_metrics_lock:
        return {"pending": _history_pending,
                "max_pending": _history_max_pending_seen,
                "last_completed_seq": _history_last_completed_seq}


# ─── 스키마 ───────────────────────────────────────────────────
def _clear_world_browser_caches():
    """[2026-09 신설, world_browser._TEAM_YEAR_ENTRY_CACHE 주석 참고] 세계기록실
    데이터 계층이 들고 있는 "끝난 해 팀 기록" 메모리 캐시를 비운다. 새 게임은
    team_id·연도를 그대로 재사용하므로 안 비우면 이전 판 기록이 보인다.
    world_browser를 아직 한 번도 import하지 않았으면(캐시 자체가 없음) 아무것도
    안 한다 — 여기서 새로 import하지 않아 순환 import·로딩 비용이 없다."""
    _wb = sys.modules.get("world_browser")
    if _wb is not None and hasattr(_wb, "clear_team_history_cache"):
        _wb.clear_team_history_cache()


def init_db(load=True):
    """load: [2026-10] False면 디스크 세이브를 메모리로 다시 읽지 않고 스키마·마이그레이션만 점검한다 —
    새 게임(reset_game_data)은 곧 다 지울 데이터를 디스크에서 다시 읽을 이유가 없었다(2082년 세이브 3.4초).
    앱 시작 등 나머지 호출은 기본값(True) 그대로."""
    from competition.olympics import migrations as _oly_migrations   # [2026-10] U-23 올림픽
    from constants import GAME_START_YEAR, PLAYER_START_AGE
    _clear_world_browser_caches()
    # [최적화] 인메모리 모드: 기존 세이브(game.db)가 있으면 먼저 인메모리로
    # 통째로 복사해온다. 그 뒤 CREATE TABLE IF NOT EXISTS들은 전부 멱등이라
    # 이미 로드된 데이터를 건드리지 않고 안전하게 지나간다.
    if load:
        load_from_disk()
    else:
        _clear_load_caches()
    conn = get_conn(); c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS countries(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT, flag TEXT, continent TEXT, language TEXT,
        fifa_rank INTEGER DEFAULT 100, grade TEXT DEFAULT 'F')""")
    c.execute("""CREATE TABLE IF NOT EXISTS leagues(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        country_id INTEGER, tier INTEGER, name TEXT,
        FOREIGN KEY(country_id) REFERENCES countries(id))""")
    c.execute("""CREATE TABLE IF NOT EXISTS teams(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        league_id INTEGER, country_id INTEGER, name TEXT,
        formation TEXT DEFAULT '4-4-2', current_tier INTEGER,
        wins INTEGER DEFAULT 0, draws INTEGER DEFAULT 0,
        losses INTEGER DEFAULT 0, goals_for INTEGER DEFAULT 0,
        goals_against INTEGER DEFAULT 0,
        classification_status TEXT NOT NULL DEFAULT 'NORMAL',
        parent_team_id INTEGER,
        review_reason TEXT,
        FOREIGN KEY(league_id) REFERENCES leagues(id))""")
    # [2026-08 버그수정, 신민용 리포트: "no such column: parent_team_id"]
    # CREATE TABLE IF NOT EXISTS는 teams가 이미 있는 기존 세이브(산하팀
    # 컬럼 추가 이전에 생성된 DB)에서는 아무것도 안 하고 넘어간다 — 그런데
    # 바로 아래 CREATE INDEX는 무조건 실행돼서, 새 컬럼이 없는 기존 DB에서
    # "no such column" 에러로 죽었다. 인덱스를 걸기 전에 컬럼 존재 여부를
    # 직접 확인하고, 없으면 ALTER TABLE로 추가해 새 DB/기존 DB 양쪽 모두
    # 안전하게 만든다(재실행해도 안전 — 이미 있으면 건너뜀).
    _existing_team_cols = {row[1] for row in c.execute("PRAGMA table_info(teams)").fetchall()}
    if "classification_status" not in _existing_team_cols:
        c.execute("ALTER TABLE teams ADD COLUMN classification_status TEXT NOT NULL DEFAULT 'NORMAL'")
    if "parent_team_id" not in _existing_team_cols:
        c.execute("ALTER TABLE teams ADD COLUMN parent_team_id INTEGER")
    if "review_reason" not in _existing_team_cols:
        c.execute("ALTER TABLE teams ADD COLUMN review_reason TEXT")
    if "join_league_id" not in _existing_team_cols:      # [2026-12-23 구단 창설] 준비 중 구단이 다음 시즌 참가할 리그(다른 팀은 늘 NULL)
        c.execute("ALTER TABLE teams ADD COLUMN join_league_id INTEGER")

    c.execute("CREATE INDEX IF NOT EXISTS idx_teams_parent_team_id ON teams(parent_team_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_teams_classification_status ON teams(classification_status)")
    c.execute("""CREATE TABLE IF NOT EXISTS player_names(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        country_id INTEGER, name TEXT,
        FOREIGN KEY(country_id) REFERENCES countries(id))""")
    c.execute("""CREATE TABLE IF NOT EXISTS ai_players(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        team_id INTEGER, name TEXT, position TEXT,
        stamina INTEGER DEFAULT 50, speed INTEGER DEFAULT 50,
        jump INTEGER DEFAULT 50, strength INTEGER DEFAULT 50,
        shooting INTEGER DEFAULT 50,
        passing INTEGER DEFAULT 50, dribbling INTEGER DEFAULT 50,
        tackling INTEGER DEFAULT 50, heading INTEGER DEFAULT 50,
        positioning INTEGER DEFAULT 50, setpiece INTEGER DEFAULT 50,
        mental INTEGER DEFAULT 50, confidence INTEGER DEFAULT 50,
        leadership INTEGER DEFAULT 50, concentration INTEGER DEFAULT 50,
        ovr INTEGER DEFAULT 50, nationality TEXT DEFAULT '',
        career_years INTEGER DEFAULT 0,
        creation_source TEXT DEFAULT '',
        FOREIGN KEY(team_id) REFERENCES teams(id))""")
    # [2026-08 신설, "명문팀 lifecycle 조사" 요청] AI끼리의 이적을 기록하는
    # 로그 — 지금까지는 ai_players.last_transfer_year만 남아서 "언제"는
    # 알아도 "어디서 어디로, 어떤 OVR로, 명문도 몇 등급끼리" 오갔는지는
    # 전혀 추적이 안 됐다. 레알 마드리드 스쿼드가 1998년 95.64 → 2008년
    # 86.08로 떨어진 원인이 영입 부족인지 핵심선수 유출인지 구분하려면
    # 이 로그가 반드시 필요하다(GPT 분석 합의). 이 시점부터 새로 발생하는
    # 이적만 쌓이며, 과거 이적은 소급 기록되지 않는다.
    c.execute("""CREATE TABLE IF NOT EXISTS ai_transfer_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        season INTEGER, year INTEGER, player_id INTEGER,
        player_name TEXT DEFAULT '', player_position TEXT DEFAULT '',
        player_age INTEGER DEFAULT 0, player_ovr INTEGER DEFAULT 0,
        from_team_id INTEGER, to_team_id INTEGER,
        from_team_prestige INTEGER DEFAULT 0, to_team_prestige INTEGER DEFAULT 0,
        from_team_avg_ovr REAL DEFAULT 0, to_team_avg_ovr REAL DEFAULT 0,
        transfer_type TEXT DEFAULT '',
        is_mid_season INTEGER DEFAULT 0,
        player_role TEXT DEFAULT '')""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_ai_transfer_log_year
        ON ai_transfer_log(year)""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_ai_transfer_log_teams
        ON ai_transfer_log(from_team_id, to_team_id)""")
    # [2026-08 성능수정, 렉 조사] ai_transfer_log에 player_id 인덱스가
    # 없어서 world_browser.get_ai_player_team_timeline 등의
    # "WHERE player_id=?" 조회가 매번 테이블 전체(실측 46만 행)를
    # SCAN했다(EXPLAIN QUERY PLAN으로 확인) — 선수 검색에서 선수 하나
    # 클릭할 때마다 이 풀스캔이 발생해 세이브가 오래될수록(행이 계속
    # 쌓일수록) 점점 느려지는 구조였다. 인덱스 추가로 SEARCH(인덱스 사용)로
    # 바뀐다.
    c.execute("""CREATE INDEX IF NOT EXISTS idx_ai_transfer_log_player
        ON ai_transfer_log(player_id)""")

    # [2026-08 버그수정, 신민용 리포트: "은퇴 선수 기록에서 모든 연도가
    # 은퇴 전 마지막 팀 하나로 도배된다"] world_browser.get_ai_player_
    # team_timeline이 선수의 연도별 실제 소속팀을 재구성할 때 이
    # ai_transfer_log를 근거로 쓰는데, 바로 아래 _prune_ai_transfer_log가
    # "이 테이블을 SELECT하는 곳이 코드베이스에 단 한 곳도 없다"는(그
    # 당시엔 사실이었던) 전제로 5시즌보다 오래된 행을 그냥 DELETE해왔다.
    # 그 전제가 이후 world_browser의 커리어 기록 기능이 생기면서 깨졌고,
    # 결과적으로 최근 5시즌 안에 이적하지 않은 모든 선수(사실상 은퇴한
    # 선수 전원 + 오래 눌러앉은 활성 선수)는 로그가 텅 비어 "이적을 한
    # 번도 안 한 선수"로 오판되어 전체 커리어가 현재/마지막 소속팀 하나로
    # 잘못 채워졌다. 원본 테이블의 무거운 디버그 전용 컬럼(player_name/
    # age/ovr, prestige, avg_ovr, transfer_type — 코드베이스 전체에서
    # SELECT하는 곳이 실제로 없음, ai_lifecycle.py의 INSERT만 존재)은
    # 굳이 영구 보존할 필요가 없으므로, 그 컬럼들만 뺀 슬림한 테이블에
    # 옮겨 담아 "화면에 필요한 최소 정보"는 영구 보존하면서 DB 용량
    # 증가는 억제한다(단순 무한 보존은 신민용이 실측한 "50시즌에 152만
    # 행" 문제를 다시 불러온다).
    # [2026-12-25] 기록 DB로 옮긴 세이브에서는 만들지 않는다 — 본 DB에 빈 표가 생기면 옛 이적 기록이 가려진다(records/past_records.py)
    from records import past_records as _past
    if not _past.is_split(c):
        c.execute("""CREATE TABLE IF NOT EXISTS ai_transfer_log_archive(
            id INTEGER PRIMARY KEY,
            season INTEGER, year INTEGER, player_id INTEGER,
            from_team_id INTEGER, to_team_id INTEGER,
            player_position TEXT DEFAULT '', player_role TEXT DEFAULT '',
            is_mid_season INTEGER DEFAULT 0)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_ai_transfer_log_archive_player
            ON ai_transfer_log_archive(player_id)""")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_ai_transfer_log_archive_teams
            ON ai_transfer_log_archive(from_team_id, to_team_id)""")

    # [2026-08 신설, 신민용 요청: "선수 검색에서 OVR이 이적 순간에만
    # 찍히던데, 1년 단위로 그 해 OVR이 다 찍혀있어야 한다"] 매 시즌
    # (오프시즌 성장/노화 처리 직후) 그 해 시점의 모든 활성 선수 OVR을
    # 한 번에 저장한다 — ai_transfer_log(이적이 일어난 해만)와 달리
    # 이적 여부와 무관하게 매년 전원 기록. player_id+year 복합 PK라
    # 같은 해 두 번 저장돼도 덮어쓰기(INSERT OR REPLACE)만 하면 된다.
    # [2026-08 최적화] WITHOUT ROWID — 이 표는 (player_id, year) 복합 PK로만
    # 읽고 쓰는 순수 키-값 아카이브인데, 일반(rowid) 테이블이면 SQLite가
    # "데이터 B-tree(rowid 기준)" + "PK 유니크 인덱스" 두 개를 따로 유지한다
    # (실측: 데이터 4.5MB에 자동 인덱스가 4.7MB — 정확히 2배 저장·2배 쓰기).
    # WITHOUT ROWID는 PK 자체를 데이터 저장 순서로 쓰므로 인덱스가 사라져
    # 저장공간·INSERT OR REPLACE 비용이 둘 다 절반이 된다. 조회/쿼리 문법은
    # 완전히 동일하며(이 표에 rowid를 쓰는 코드는 없음) 결과도 동일하다.
    # 기존 세이브는 아래 _migrate_history_tables()가 같은 형태로 재구축한다.
    # [2026-08 신설, DB 분리] 신규 세이브는 이제 애초에 hist(별도 파일
    # history.db, _history_db_path() 참고) 스키마에 생성한다 — 기존
    # 세이브(main에 이미 있던 세이브)는 아래 _migrate_history_db_split()이
    # main→hist로 1회 이전한다.
    c.execute("""CREATE TABLE IF NOT EXISTS hist.ai_player_ovr_history(
        player_id INTEGER, year INTEGER, ovr INTEGER,
        PRIMARY KEY(player_id, year)) WITHOUT ROWID""")

    # [2026-08 신설, 신민용 요청: "이 시즌에 얘가 어디 포지션을 갔는지가
    # 중요한거야"] 등록 포지션(ai_players.position, 변하지 않는 "주포")과
    # 별개로, 그 시즌 실제로 그 팀 포메이션에서 어느 자리를 맡았는지(예:
    # 주포 CB인데 그 시즌 스쿼드 사정상 LB로 뛴 경우)를 시즌마다 스냅샷
    # 떠서 남긴다 — ai_player_ovr_history와 완전히 같은 타이밍(매 시즌
    # 전환, ai_lifecycle.run_ai_offseason)에 같이 기록된다. 한계는
    # ai_player_ovr_history와 동일 — 이 기능 신설 이후 시즌만 정확하고,
    # 그 이전 과거 시즌은 소급 적용이 안 된다(월드 브라우저 쪽에서
    # 이 기록이 없는 연도는 기존처럼 이적 시점 등록 포지션으로 대체 표시).
    # [2026-08 최적화] 위 ai_player_ovr_history와 같은 이유로 WITHOUT ROWID.
    # 이 표는 전세계 선수 전원 × 매 시즌이라 세이브에서 가장 큰 표가 되기
    # 쉬워서(실측 세이브: 데이터 129MB + 자동 인덱스 106MB) 효과가 가장 크다.
    c.execute("""CREATE TABLE IF NOT EXISTS hist.ai_player_position_history(
        player_id INTEGER, year INTEGER, position TEXT, role TEXT DEFAULT '',
        PRIMARY KEY(player_id, year)) WITHOUT ROWID""")

    # [2026-08 신설, 신민용 요청: "팀 검색에서 연도를 클릭하면 그 해
    # 이 팀의 포메이션(주전 11명)이 떠야 한다"] ai_lifecycle.
    # _snapshot_season_positions가 시즌 전환마다 팀별로 이미 계산하는
    # 베스트11 슬롯 배정(_greedy_fill_slots, formation_logic.py — 실제
    # 포메이션 화면과 같은 로직)을, 선수 단위(ai_player_position_history)
    # 로만 남기고 버리던 것을 팀 단위로도 같이 저장한다. 팀당 1행이라
    # (선수 단위인 ai_player_position_history보다 행 수가 훨씬 적음)
    # 추가 저장 비용은 미미하고, 계산 자체는 이미 하고 있던 걸 재사용
    # 하므로 추가 연산 비용도 없다. slots_json: [{"slot":"GK","id":123},
    # ...] 형태로 슬롯 순서(formation_logic.FORMATION_SLOTS[formation])를
    # 그대로 보존 — 같은 포지션 라벨(CB 두 명 등)이 있어도 순서로 구분된다.
    # [한계] ai_player_position_history와 동일 — 이 기능 신설 이후
    # 시즌만 정확하고, 그 이전 과거 시즌은 소급 적용이 안 된다(그 해
    # 이 팀 로스터가 누구였는지 자체를 지금 어떤 데이터로도 재구성할
    # 방법이 없음 — ai_transfer_log도 이 기능들 신설 이후 이적만 기록).
    # [2026-09 스키마 변경, _migrate_lineup_tables_rowid 주석 참고]
    # WITHOUT ROWID + PRIMARY KEY(team_id, year)였다 — 한 행이 평균 1,090
    # 바이트라 인덱스 B-tree의 지역 페이로드 한계(≈1,002바이트)를 살짝
    # 넘어서, 행마다 오버플로 페이지 하나(4,096바이트)를 통째로 더 쓰며
    # 실데이터 대비 약 4배로 비대해졌다(실측: 12.9MB 데이터 → 50.3MB).
    # rowid 표로 두면 같은 행이 리프 페이지에 그대로 들어가고(max_local
    # 4,061바이트), PK가 하던 조회·INSERT OR REPLACE 충돌 판정은 아래
    # UNIQUE INDEX(year, team_id)가 그대로 대신한다. year를 앞에 둔 이유는
    # _repair_future_hist_data()의 "WHERE year > ?" 삭제까지 인덱스를
    # 타게 하려는 것(_migrate_history_pk_year_first와 같은 목적).
    c.execute("""CREATE TABLE IF NOT EXISTS hist.team_season_lineup(
        team_id INTEGER, year INTEGER, formation TEXT DEFAULT '',
        slots_json TEXT DEFAULT '[]', bench_json TEXT DEFAULT '[]')""")
    c.execute("""CREATE UNIQUE INDEX IF NOT EXISTS hist.idx_team_season_lineup_year_team
        ON team_season_lineup(year, team_id)""")

    # [2026-09 신설, 신민용 요청: "시즌 중간에 이적한 경우 상반기엔 있었지만
    # 하반기엔 없는 선수가 팀 검색 포메이션에서 아예 안 보인다 — 팀 검색을
    # 열었을 때 상반기/하반기 포메이션을 버튼으로 나눠서 보여달라"] 위
    # team_season_lineup은 바로 위 주석대로 "그 해를 마무리한(하반기) 팀"
    # 기준 스냅샷 하나뿐이라, 겨울 이적시장으로 그 팀을 떠난 선수는 그 해
    # 그 팀 포메이션 어디에도 나타나지 않았다(반대로 그 해 도중 합류한
    # 선수만 보임). ai_lifecycle._snapshot_team_lineup_half가 겨울
    # 이적시장(run_ai_mid_season_transfer)이 열리기 "직전"(그 시점
    # ap.team_id는 상반기까지 실제로 뛴 팀)에 딱 하나 더 찍어 여기에
    # 저장한다 — team_season_lineup(사실상 하반기)과 별도 표라 기존
    # 화면·로직엔 전혀 영향이 없다. 스키마·한계는 team_season_lineup과
    # 동일(이 기능 신설 이전 과거 시즌은 소급 불가).
    # 스키마·이유는 바로 위 team_season_lineup과 완전히 동일.
    c.execute("""CREATE TABLE IF NOT EXISTS hist.team_season_lineup_half(
        team_id INTEGER, year INTEGER, formation TEXT DEFAULT '',
        slots_json TEXT DEFAULT '[]', bench_json TEXT DEFAULT '[]')""")
    c.execute("""CREATE UNIQUE INDEX IF NOT EXISTS hist.idx_team_season_lineup_half_year_team
        ON team_season_lineup_half(year, team_id)""")
    # [2026-12-12 신설, 신민용 확정 — 게임 모드(역대 팀 대회)] 위 team_season_lineup(그 해 팀 스냅샷)에
    # 들어간 선수들의 "그 순간" 세부 능력치. ai_players에는 현재 값만 있고(노화는 신체 능력치부터 깎이는 등
    # 고르게 변하지 않아 현재 값을 옮겨서는 과거 능력치를 복원할 수 없다), 은퇴하면 OVR·포지션만 남는다.
    # team_season_lineup을 쓰는 바로 그 순간(ai_lifecycle._snapshot_season_positions의 팀 스냅샷)에 같이 쓴다 —
    # 그래서 타이밍·연도 귀속·불러오기 복구 규칙도 team_season_lineup과 완전히 같다(_HIST_* 목록 참고).
    # st = (ovr, age, ALL_STATS 15개 순서) 17개 값을 chr(값+1)로 바꾼 17글자 문자열(인코딩·디코딩은
    # ai_lifecycle.stat_snap_encode/stat_snap_decode). 내 선수는 id -1(_MY_LINEUP_ID).
    # PK를 (year, player_id)로 둔 이유: 한 해 행이 B-tree 끝에 붙기만 해서 해가 쌓여도 쓰기 시간이 그대로다
    # (선수 먼저면 해마다 전 선수 자리에 끼워 넣느라 점점 느려진다 — 실측 20년 0.20s→0.47s vs 0.21s→0.22s).
    # 게임 로직은 이 표를 읽지 않는다(기록 전용 — 게임 모드만 읽음).
    c.execute("""CREATE TABLE IF NOT EXISTS hist.team_season_player_stats(
        year INTEGER, player_id INTEGER, st TEXT,
        PRIMARY KEY(year, player_id)) WITHOUT ROWID""")

    # [2026-09 신설, 신민용 요청: "세계 선수 검색에서 상반기/하반기를 다
    # 나눠야 한다 — 상반기엔 주전이었다가 하반기엔 로테이션으로 가는
    # 경우도 떠야 하니까. 같은 팀이라도 그 해가 2번 뜨는 거지"]
    # ai_player_position_history.role은 그 해 "최종/하반기" 로스터
    # 기준 딱 한 번만 스냅샷된다(_snapshot_season_positions, 시즌
    # 전환 시점) — 팀을 안 옮긴 선수라도 겨울 이적시장 전후로 스쿼드
    # 서열(다른 선수의 성장/이적 등)이 바뀌면 역할이 바뀔 수 있는데,
    # 그 상반기 쪽 역할을 담아둘 곳이 없었다. team_season_lineup_half와
    # 완전히 같은 타이밍(겨울 이적시장 열리기 "직전")에
    # ai_lifecycle._snapshot_team_lineup_half가 이제 역할도 같이
    # 계산해 여기 저장한다 — world_browser.get_ai_player_career_history가
    # 이 표의 역할과 ai_player_position_history의 역할을 비교해서,
    # 팀은 그대로인데 역할만 바뀐 해도 (기존의 "시즌 중 이적한 해"와
    # 동일한 방식으로) 상반기/하반기 두 줄로 나눠 보여준다. 스키마·
    # 한계는 ai_player_position_history와 동일(이 기능 신설 이전
    # 과거 시즌은 소급 불가).
    c.execute("""CREATE TABLE IF NOT EXISTS hist.ai_player_position_history_half(
        player_id INTEGER, year INTEGER, position TEXT, role TEXT DEFAULT '',
        PRIMARY KEY(player_id, year)) WITHOUT ROWID""")

    # [2026-08 신설, 신민용 요청: "세계 축구 기록실 연도별 기록 밑에
    # 그 해 평균 평점/골/도움 같은 간단한 요약을 한 줄 더 보여달라
    # (얇은 행으로)"] AI 선수는 개별 경기를 실제로 시뮬레이션하지
    # 않으므로(세계 전역 수십만 명을 매 경기 계산하는 건 불가능 —
    # match_sim.tactical_engine은 오직 '내 리그 경기' 하나만 이렇게
    # 정교하게 돈다) 실제 기록이 아니라 game_engine._estimate_ai_season
    # (포지션/OVR/팀 강도 기반 통계 추정 — 베스트11·발롱도르 후보
    # 산정에도 이미 쓰이는 그 공식)을 시즌 전환마다 한 번씩 돌려 그
    # 결과를 여기 archive한다(ai_lifecycle._snapshot_season_ratings,
    # ai_player_ovr_history/ai_player_position_history와 완전히 같은
    # 타이밍 — 은퇴/이적으로 로스터가 바뀌기 전).
    # team_id는 "그 해를 마무리한(하반기) 팀" 기준 — 시즌 중 이적한
    # 해는 world_browser.get_ai_player_career_history가 이 풀시즌
    # 추정치를 경기수 비율로 쪼개서 상반기 팀 몫을 근사한다(실제
    # 선수별 경기 기록이 없어 정확한 반기 값이 아니라 추정치의 비례
    # 배분 — 신민용 확인: "44경기면 22경기로 나눠지겠지").
    # [한계] ai_player_ovr_history와 동일 — 이 기능 신설 이후 시즌만
    # 정확하고, 그 이전 과거 시즌은 소급 적용이 안 된다.
    c.execute("""CREATE TABLE IF NOT EXISTS hist.ai_player_season_stats(
        player_id INTEGER, year INTEGER, team_id INTEGER,
        matches INTEGER, goals INTEGER, assists INTEGER, rating REAL,
        PRIMARY KEY(player_id, year)) WITHOUT ROWID""")

    # [2026-09 신설, 신민용 요청: "리그/국내컵/클럽대항전/슈퍼컵/클럽월드컵
    # 다 평점·골·어시를 다르게 둬야 하는데 그게 안 되어 있다"] 위
    # ai_player_season_stats는 그 해 "리그" 성적만 담는 표였는데(리그가
    # 아닌 대회는 아예 별도 컬럼·표가 없었음) — 국내컵/클럽대항전(CL·EL·
    # ECL 통합)/슈퍼컵/클럽월드컵 4개 대회의 추정치를 별도로 담는 표.
    # 리그는 이미 위 표에 있으므로 여기 competition 값에서 제외하고
    # 'cup'/'cl'/'sc'/'cwc' 4종만 쓴다(world_browser.py가 이미 팀 단위
    # 진출기록 문구를 만들 때 쓰는 competition 구분과 동일한 이름).
    # 한 선수가 한 해에 여러 대회에 나갔을 수 있어(예: 국내컵+챔스 동시
    # 진행) player_id 하나가 이 표에 최대 4행을 가질 수 있다 — PK에
    # competition을 포함시킨 이유. 팀이 그 해 그 대회 자체에 안 나갔으면
    # 행 자체가 안 생긴다(자세한 계산 근거는 ai_lifecycle._snapshot_
    # season_ratings 참고).
    # [2026-10 신설, 신민용 확정: "중간에 떠난 애들 기록은 그대로 팀에 남는 게 맞다"] 시즌 중(겨울
    # 이적시장, ai_transfer_log.is_mid_season=1) 팀을 옮긴 선수의 리그 기록을 팀별로 나눈 표 —
    # 이적생만 행이 생긴다(half 1 = 이적 전 팀, 2 = 시즌을 마친 팀). 위 ai_player_season_stats는
    # 그대로 "선수 개인의 그 시즌 총기록"(두 행의 합, team_id = 시즌을 마친 팀)이다. 팀 기준 집계·
    # 세계기록실 상반기/하반기 줄은 이 표가 있으면 이 표를 쓴다(없는 예전 시즌은 예전 비례 배분).
    c.execute("""CREATE TABLE IF NOT EXISTS hist.ai_player_season_team_stats(
        player_id INTEGER, year INTEGER, team_id INTEGER, half INTEGER,
        matches INTEGER, goals INTEGER, assists INTEGER, rating REAL,
        clean_sheets INTEGER DEFAULT 0, saves INTEGER DEFAULT 0, goals_conceded INTEGER DEFAULT 0,
        PRIMARY KEY(year, player_id, team_id)) WITHOUT ROWID""")
    c.execute("""CREATE INDEX IF NOT EXISTS hist.idx_apsts_team_year
               ON ai_player_season_team_stats(team_id, year)""")
    c.execute("""CREATE TABLE IF NOT EXISTS hist.ai_player_season_stats_by_comp(
        player_id INTEGER, year INTEGER, competition TEXT,
        matches INTEGER, goals INTEGER, assists INTEGER, rating REAL,
        PRIMARY KEY(player_id, year, competition)) WITHOUT ROWID""")
    # [2026-11-22 신설, 신민용 승인] 기록 화면 전용 통산 장부(record_ledger.py 머리 주석) — 게임 로직은 읽지 않는다.
    from records import record_ledger as _rl_schema
    _rl_schema.create_schema(c)

    # [2026-09 신설, 신민용 요청: "발롱도르 등 개인상도 AI 선수들끼리(그리고
    # 나 자신도 같은 기준으로) 세계 단위로 계산해서 세계기록실에서 보고
    # 싶다"] 그 해 발롱도르 Top30 / FIFA 푸스카스상 Top10을 담는 표 —
    # player_id는 ai_players.id 또는 world_browser.MY_PLAYER_ID(-1, 내
    # 선수도 같은 파이프라인으로 채점해 순위를 매기므로). 설계 문서
    # design_ballon_dor.md 참고. score_* 컬럼들은 표에 그대로 컬럼으로
    # 노출할 세부 점수 breakdown(트로피/평점/생산성/포지션보정) — 후보
    # 게이트(등급/국제무대 증명)는 이 표에 안 남고 game_engine.py의
    # _get_ballon_candidates가 계산 시점에만 걸러낸다.
    # 중복 INSERT 안전망(1차 방어는 game_engine._compute_season_individual_awards의
    # award_type별 완료 체크)은 [2026-11] 표 제약이 아니라 유니크 인덱스
    # (year, award_type, rank, IFNULL(league_country,''))다 — 아래
    # _migrate_sia_unique_country()가 만든다(league_country 컬럼이 ALTER로 붙은 뒤라야
    # 만들 수 있어서 여기 CREATE에는 넣지 않는다). 예전 표 제약 UNIQUE(year, award_type,
    # rank)는 나라가 달라도 대회명이 같으면(프리메라 디비시온·리가 1·쿠프 데 리그 등)
    # 먼저 저장된 나라 것만 남기고 나머지 상을 조용히 버렸다(신민용 확정 A안).
    c.execute("""CREATE TABLE IF NOT EXISTS hist.season_individual_awards(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER NOT NULL,
        award_type TEXT NOT NULL,
        rank INTEGER NOT NULL,
        player_id INTEGER NOT NULL,
        team_id INTEGER,
        position TEXT,
        total_score REAL,
        score_trophy REAL,
        team_trophy REAL,
        national_trophy REAL,
        individual_trophy REAL,
        score_rating REAL,
        score_goals_assists REAL,
        score_position_adj REAL,
        goal_event_id INTEGER,
        category TEXT DEFAULT 'world')""")
    c.execute("""CREATE INDEX IF NOT EXISTS hist.idx_sia_year_award
               ON season_individual_awards(year, award_type, rank)""")
    c.execute("""CREATE INDEX IF NOT EXISTS hist.idx_sia_player
               ON season_individual_awards(player_id)""")

    # [2026-08 신설, 신민용 리포트: "선수 검색에서 나(my_player)를 보면
    # OVR이 하나도 안 찍혀있다"] ai_player_ovr_history와 완전히 같은
    # 목적이지만 my_player 전용(세이브당 my_player가 하나뿐이라
    # player_id 없이 year만 PK) — game_engine._end_of_season이 AI OVR을
    # 아카이브하는 바로 그 시점에 내 OVR도 같이 한 줄 남긴다("시즌 시작
    # 시점" 기준, ai_player_ovr_history와 동일한 타이밍).
    c.execute("""CREATE TABLE IF NOT EXISTS my_player_ovr_history(
        year INTEGER PRIMARY KEY, ovr INTEGER)""")

    # [2026-08 신설] ai_player_season_stats의 my_player 버전 — 다만 나는
    # AI와 달리 실제 경기를 매번 시뮬레이션하므로(match_sim.tactical_engine)
    # 추정이 아니라 그 시즌 끝나기 직전(리셋 전) my_player.season_matches/
    # season_goals/season_assists/season_rating_sum·cnt 실측값을 그대로
    # 한 줄 archive한다(game_engine._end_of_season, season_* 리셋 직전).
    # 시즌 중 이적한 해는 이미 career_entries가 정확한 상/하반기 실측치를
    # (matches/goals/assists/avg_rating 컬럼에) 갖고 있으므로, 그 반기
    # 몫은 이 표가 아니라 career_entries에서 바로 가져다 쓴다(world_browser.
    # get_my_player_career_history 참고) — 이 표는 "그 해를 마무리한(또는
    # 이적 없이 쭉 있었던) 팀" 기준 그 해 실적만 담당.
    # [2026-12-04 신설 ③] 내 선수 가상 유스 소속 기록(유스 구단별 한 줄 — 입단·이탈·사유·육성 보상금). my_youth.py.
    c.execute("""CREATE TABLE IF NOT EXISTS my_youth_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT, team_id INTEGER, parent_id INTEGER, stage TEXT,
        start_year INTEGER, start_week INTEGER, start_age INTEGER,
        end_year INTEGER DEFAULT 0, end_week INTEGER DEFAULT 0, exit_type TEXT DEFAULT '',
        tenure REAL DEFAULT 0, comp_amount INTEGER DEFAULT 0, dest_team_id INTEGER DEFAULT 0, cur_stage TEXT DEFAULT '')""")
    # [2026-12-19 신설, 가문 시스템 1단계] 가문 표 4개(구성원·임신·사건·키) — 스키마는 family/core.py create_tables에.
    # 본 DB(main)에 둔다 — 자동저장 때 세계와 함께 저장·복구되어 기록 DB와 어긋나지 않는다. reset_game_data 목록에도 있음.
    from family.core import create_tables as _family_create_tables
    _family_create_tables(c)
    c.execute("""CREATE TABLE IF NOT EXISTS my_player_season_stats(
        year INTEGER PRIMARY KEY, team_id INTEGER,
        matches INTEGER, goals INTEGER, assists INTEGER, rating REAL)""")

    # [2026-08 신설, 신민용 요청: "세계 축구 기록실 선수 검색에서 AI는
    # 연도별 주전/로테이션/대기/유망주가 뜨는데 왜 나(my_player)는 안
    # 뜨냐 — 나도 판수 대비 출전 기록은 이미 저장되잖아"] ai_player_
    # position_history와 완전히 같은 목적이지만 my_player 전용
    # (my_player_ovr_history와 동일하게 player_id 없이 year만 PK —
    # 세이브당 my_player가 하나뿐이므로). 실제 계산(팀 로스터 안에서
    # 베스트11에 들었는지)은 ai_lifecycle.snapshot_my_player_position()이
    # 담당 — 여기 스키마는 그 결과를 담는 그릇일 뿐이다.
    c.execute("""CREATE TABLE IF NOT EXISTS my_player_position_history(
        year INTEGER PRIMARY KEY, position TEXT, role TEXT DEFAULT '')""")

    # [2026-08 신설, 신민용 요청: "선수가 은퇴하면 소속팀에 '은퇴했습니다'
    # 라고 뜨고... 얘네도 차후 검색할 수 있어야 해"] 예전엔 은퇴 시
    # ai_players 행이 그냥 삭제돼서(의도된 동작 — ai_player_code가
    # id를 코드로 그대로 쓰는데 id를 재활용하면 코드가 선수의 영구적인
    # 정체성이 아니게 되는 문제 때문) "세계 축구 기록실 선수 검색"에서
    # 은�퇴한 선수를 다시 찾을 방법이 없었다. id는 삭제해도 재사용 안
    # 되므로(AUTOINCREMENT), 은퇴 직전 스냅샷(마지막 OVR/나이/포지션/
    # 국적/마지막 소속팀)을 이 아카이브 테이블에 같은 id로 옮겨 담아둔다
    # — ai_player_code(id)가 그대로 이 아카이브 행을 가리키므로, 은퇴
    # 전후로 같은 코드가 계속 같은 선수를 가리킨다(원래 의도했던 "코드는
    # 선수의 영구적 정체성"이 이제 진짜로 성립한다).
    c.execute("""CREATE TABLE IF NOT EXISTS ai_players_retired(
        id INTEGER PRIMARY KEY,
        name TEXT, position TEXT, ovr INTEGER, age INTEGER, nationality TEXT,
        last_team_id INTEGER, last_team_name TEXT DEFAULT '',
        retirement_year INTEGER,
        career_years INTEGER DEFAULT 0)""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_ai_players_retired_nat
        ON ai_players_retired(nationality, position)""")
    # [2026-10 성능, 신민용 리포트: "AI 인물 100만 명 넘으니 세계 기록실 딜레이"] 선수 검색의
    # 이름 입력 — "LIKE '%…%'"는 인덱스를 못 타서 글자를 칠 때마다 은퇴 아카이브 전체를 읽었다.
    # 검색어가 든 팀명은 팀 표에서 먼저 찾고 last_team_name IN (…)으로 집으려면 이 인덱스가,
    # 이름이 있는 선수(실명 폐지 뒤엔 수백 명)만 훑으려면 빈 이름을 뺀 부분 인덱스가 필요하다
    # (world_browser._name_hit_terms 참고). 아래 ai_players 부분 인덱스도 같은 이유.
    c.execute("""CREATE INDEX IF NOT EXISTS idx_ai_players_retired_last_team_name
        ON ai_players_retired(last_team_name)""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_ai_players_retired_name_nonempty
        ON ai_players_retired(name) WHERE name != ''""")

    # [2026-08 신설, 신민용 요청: "선수 검색에서 AICD8C 이렇게 뜨는 이
    # 식별코드로 뜨는 선수의 이름을 내가 직접 입력할 수 있게 해달라 —
    # 이러면 포메이션에도 선수 검색에도 내가 지은 이름으로 뜨지만
    # AICD8C 코드로도 계속 검색은 가능해야 한다"] ai_players.id(=
    # ai_player_code의 원본, 은퇴 후에도 ai_players_retired가 같은 id를
    # 그대로 유지)를 그대로 키로 써서 현역/은퇴 여부와 무관하게 하나의
    # 표로 커버한다. custom_name이 없는 선수는 이 표에 행 자체가 없고
    # (그러면 화면은 기존처럼 ai_player_code(id)로 폴백), 있는 선수만
    # 이 표에 행이 생긴다 — "이름을 안 바꾸면 원래 코드 그대로"가
    # 자연스럽게 보장된다.
    c.execute("""CREATE TABLE IF NOT EXISTS ai_player_custom_names(
        player_id INTEGER PRIMARY KEY,
        custom_name TEXT NOT NULL)""")
    # [2026-10 신설 — 감독 표시 ①단계, 신민용 확정: "간단 변경에서 감독 이름
    # 변경 가능, MG 코드는 변경 불가"] 선수의 ai_player_custom_names와 같은
    # 구조. managers.name에는 MG 코드(assign_manager_codes)가 그대로 남고,
    # 사용자가 지어준 이름만 여기 둔다 — 행이 없으면 화면은 MG 코드로 폴백.
    # 선수 id와 감독 id는 둘 다 1부터 시작하는 별개 번호라 표를 나눈다.
    c.execute("""CREATE TABLE IF NOT EXISTS manager_custom_names(
        manager_id INTEGER PRIMARY KEY,
        custom_name TEXT NOT NULL)""")

    # [2026-08 신설, 부상 시스템 확장 4단계 — GPT 검토 확정 스키마]
    # 부상 이력 — 커리어/은퇴 창 표시 + 재발(다음 단계) 판정용. history_id를
    # 별도 PK로 두는 이유: 같은 선수가 같은 injury_id(부상 종류)를 여러 번
    # 겪을 수 있어서 injury_id 자체는 고유키가 될 수 없음.
    # expected_days(부상 풀이 가진 원래 예상 회복기간) vs actual_days(실제
    # 결장일)를 분리 — 지금은 항상 같지만(재활 등으로 앞당기는 시스템이
    # 아직 없음), 나중에 그런 시스템이 생겨도 스키마를 안 바꿔도 되게.
    # return_date/actual_days는 NULL 허용 — 부상 중인 선수는 아직 복귀 전.
    c.execute("""CREATE TABLE IF NOT EXISTS injury_history(
        history_id INTEGER PRIMARY KEY AUTOINCREMENT,
        player_id INTEGER NOT NULL,
        injury_id TEXT, body_part TEXT, tier TEXT,
        start_date TEXT, expected_days INTEGER, expected_return_date TEXT,
        return_date TEXT, actual_days INTEGER,
        was_recurrence INTEGER DEFAULT 0)""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_injury_history_player
        ON injury_history(player_id)""")
    c.execute(f"""CREATE TABLE IF NOT EXISTS my_player(
        id INTEGER PRIMARY KEY,
        name TEXT, nationality TEXT, flag TEXT,
        age INTEGER DEFAULT 16, birth_year INTEGER DEFAULT {GAME_START_YEAR - PLAYER_START_AGE},
        position TEXT DEFAULT 'CM', sub_role TEXT DEFAULT '박스투박스',
        personality TEXT DEFAULT '성실함', height INTEGER DEFAULT 175,
        weight INTEGER DEFAULT 70, peak_age INTEGER DEFAULT 25,
        difficulty TEXT DEFAULT 'easy',
        fame INTEGER DEFAULT 0, popularity INTEGER DEFAULT 0,
        fans INTEGER DEFAULT 0, agent_grade TEXT DEFAULT '없음',
        salary INTEGER DEFAULT 0, total_assets INTEGER DEFAULT 0,
        stress INTEGER DEFAULT 10, happiness INTEGER DEFAULT 10,
        injury_load INTEGER DEFAULT 0,
        slump INTEGER DEFAULT 0, injured INTEGER DEFAULT 0,
        injury_weeks INTEGER DEFAULT 0, injury_type TEXT DEFAULT '',
        current_team_id INTEGER DEFAULT 0,
        current_league_id INTEGER DEFAULT 0,
        loan_from_team_id INTEGER DEFAULT 0,
        loan_from_league_id INTEGER DEFAULT 0,
        loan_from_tier INTEGER DEFAULT 0,
        loan_end_year INTEGER DEFAULT 0,
        manager_relation INTEGER DEFAULT 50,
        current_year INTEGER DEFAULT {GAME_START_YEAR},
        current_week INTEGER DEFAULT 1,
        current_season INTEGER DEFAULT 1,
        total_matches INTEGER DEFAULT 0, total_goals INTEGER DEFAULT 0,
        total_assists INTEGER DEFAULT 0, total_seasons INTEGER DEFAULT 0,
        season_matches INTEGER DEFAULT 0, season_goals INTEGER DEFAULT 0,
        season_assists INTEGER DEFAULT 0, season_saves INTEGER DEFAULT 0,
        season_rating_sum REAL DEFAULT 0, season_rating_cnt INTEGER DEFAULT 0,
        season_injury_matches_missed INTEGER DEFAULT 0,
        season_suspension_matches_missed INTEGER DEFAULT 0,
        season_bench_matches_missed INTEGER DEFAULT 0,
        language TEXT DEFAULT 'ko',
        stamina INTEGER DEFAULT 40, stamina_max INTEGER DEFAULT 75,
        speed INTEGER DEFAULT 40, speed_max INTEGER DEFAULT 75,
        jump INTEGER DEFAULT 40, jump_max INTEGER DEFAULT 75,
        strength INTEGER DEFAULT 40, strength_max INTEGER DEFAULT 75,
        shooting INTEGER DEFAULT 40, shooting_max INTEGER DEFAULT 75,
        passing INTEGER DEFAULT 40, passing_max INTEGER DEFAULT 75,
        dribbling INTEGER DEFAULT 40, dribbling_max INTEGER DEFAULT 75,
        tackling INTEGER DEFAULT 40, tackling_max INTEGER DEFAULT 75,
        heading INTEGER DEFAULT 40, heading_max INTEGER DEFAULT 75,
        positioning INTEGER DEFAULT 40, positioning_max INTEGER DEFAULT 75,
        setpiece INTEGER DEFAULT 40, setpiece_max INTEGER DEFAULT 75,
        mental INTEGER DEFAULT 40, mental_max INTEGER DEFAULT 75,
        confidence INTEGER DEFAULT 40, confidence_max INTEGER DEFAULT 75,
        leadership INTEGER DEFAULT 40, leadership_max INTEGER DEFAULT 75,
        concentration INTEGER DEFAULT 40, concentration_max INTEGER DEFAULT 75,
        ovr INTEGER DEFAULT 40)""")
    c.execute("""CREATE TABLE IF NOT EXISTS career_entries(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        age INTEGER, position TEXT DEFAULT '', team_name TEXT, league_name TEXT, tier INTEGER,
        salary INTEGER, start_year INTEGER, start_week INTEGER,
        end_year INTEGER DEFAULT 0, end_week INTEGER DEFAULT 0,
        matches INTEGER DEFAULT 0, goals INTEGER DEFAULT 0,
        assists INTEGER DEFAULT 0, saves INTEGER DEFAULT 0,
        goals_against INTEGER DEFAULT 0,
        avg_rating REAL DEFAULT 0,
        team_rank INTEGER DEFAULT 0,
        wins INTEGER DEFAULT 0, draws INTEGER DEFAULT 0, losses INTEGER DEFAULT 0,
        transfer_fee INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS promotion_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, team_name TEXT, from_tier INTEGER,
        to_tier INTEGER, league_name TEXT)""")
    # [2026-09 신설, 신민용 요청: "국대 발탁 자동거절 옆에 국대 은퇴 버튼 —
    # 누르면 커리어 성적에 국대 은퇴가 뜨고, 다시 끄면 은퇴 취소가 뜨게"]
    # 국가대표 은퇴/복귀를 누른 시점마다 한 줄씩 쌓는 이력 테이블. action은
    # '은퇴' 또는 '은퇴 취소'만 들어간다 — 실제 은퇴처럼 되돌릴 수 없게
    # 만들면 재미없다는 신민용 판단에 따라 몇 번이든 번복 가능하고, 그
    # 번복 이력 전체가 그대로 커리어 기록(career_window._intl_tab)에
    # 남는다. [참고: 이 표는 나중에 스토리 생성 기능(story_generator.py)이
    # "은퇴했다가 복귀한 선수" 같은 서사를 만들 때 참고할 좋은 원재료가
    # 될 수 있다 — 지금 당장 연결하는 건 아니고 기록만 남겨둔다.]
    c.execute("""CREATE TABLE IF NOT EXISTS nat_retirement_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, week INTEGER, action TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS trophy_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, team_name TEXT, league_name TEXT,
        tier INTEGER, competition TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS awards(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER,
        award_type TEXT,
        league_name TEXT,
        detail TEXT,
        is_mine INTEGER DEFAULT 1)""")
    # [2026-08 신설, 골 시상 시스템] 골 "자체"의 기록(누가/언제/어디서/어떤
    # 슛/몇 점)과 그 골이 받은 "상"(awards)을 완전히 분리한다 — 같은 골이
    # 원더골 태그 + 리그 올해의 골 + 대회 최고의 골 + 푸스카스상을 동시에
    # 가질 수 있는 구조를 자연스럽게 지원하기 위함(설계문서 v4 참고).
    # is_pseudo: AI가 시즌말에 역산 생성한 "잠재 골"인지(1) 실제 발생한
    # 골인지(0) 구분 — 절대 섞어서 통계 내면 안 됨(예: "내 원더골 개수"
    # 조회엔 pseudo가 절대 포함되면 안 되지만, "푸스카스 후보 풀"에는 포함).
    c.execute("""CREATE TABLE IF NOT EXISTS goal_events(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER NOT NULL,
        week INTEGER DEFAULT 0,
        round TEXT DEFAULT '',
        player_id INTEGER,
        team_id INTEGER,
        opponent_team_id INTEGER,
        competition_type TEXT NOT NULL,
        competition_id INTEGER,
        league_id INTEGER,
        league_name TEXT DEFAULT '',
        shot_type TEXT NOT NULL,
        goal_features TEXT DEFAULT '[]',
        shot_score INTEGER NOT NULL,
        context_score REAL NOT NULL,
        final_score REAL NOT NULL,
        is_wonder_goal INTEGER DEFAULT 0,
        is_mine INTEGER DEFAULT 0,
        is_pseudo INTEGER DEFAULT 0)""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_goal_events_year_score
        ON goal_events(year, final_score DESC)""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_goal_events_player_year
        ON goal_events(player_id, year)""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_goal_events_scope
        ON goal_events(year, competition_type, competition_id)""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_goal_events_mine
        ON goal_events(is_mine)""")

    # [2026-09 신설, 신민용 리포트: "AI 선수 시즌 골이 팀 실제 득점 합계랑
    # 안 맞는다 — 내 경기(내 리그 매치)는 누가 넣었는지 tactical_engine이
    # 실제로 알고 있는데 왜 시즌 기록엔 반영이 안 되냐"] 내 팀이 뛰는
    # 경기는 tactical_engine이 양쪽 22명 전원(나를 대신한 슬롯 제외)의
    # 실제 골/도움을 possession_log(scorer_id)로 정확히 알고 있다 — 지금
    # 까지는 이게 경기 로그 표시(scorer_ratings)용으로만 쓰이고 시즌
    # 통계 아카이브(ai_lifecycle._snapshot_season_ratings)엔 반영이
    # 안 됐다. 이 표는 "이번 해, 내 경기에서 실제로 관측된" 골/도움/
    # 출전수를 선수별로 누적해뒀다가, 시즌 전환 시 _estimate_ai_season
    # (순수 추정)과 블렌딩할 때 쓴다 — 남은(나와 안 겹친) 경기수만큼만
    # 추정을 더하는 식. season_state가 매 시즌 초기화하듯 이 표도 그 해
    # 몫을 다 쓰고 나면 비운다(연도 넘어 계속 누적되는 표가 아님).
    c.execute("""CREATE TABLE IF NOT EXISTS ai_player_realstat_season(
        player_id INTEGER, year INTEGER,
        goals INTEGER DEFAULT 0, assists INTEGER DEFAULT 0, matches INTEGER DEFAULT 0,
        PRIMARY KEY(player_id, year)) WITHOUT ROWID""")

    c.execute(f"""CREATE TABLE IF NOT EXISTS game_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        entry TEXT, log_type TEXT DEFAULT 'normal',
        year INTEGER DEFAULT {GAME_START_YEAR}, week INTEGER DEFAULT 1)""")
    c.execute("""CREATE TABLE IF NOT EXISTS match_results(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        league_id INTEGER, week INTEGER,
        home_team_id INTEGER, away_team_id INTEGER,
        home_score INTEGER DEFAULT -1, away_score INTEGER DEFAULT -1,
        season INTEGER, year INTEGER)""")
    # [2026-07 신설, 성능] 시즌 전환(52→1주) 시마다 match_results가 시즌당
    # ~17만 행씩 영구히 쌓여서(지우는 로직이 없었음), 시즌이 쌓일수록 다음
    # 시즌 일정 INSERT 비용이 계속 늘어나는 문제가 있었다(6개 인덱스 갱신
    # 비용이 테이블 크기에 비례). 완료된 과거 시즌은 이 아카이브 테이블로
    # 옮기고 match_results는 '진행 중인 이번 시즌'만 유지한다 — world_browser의
    # 역대 순위/우승팀 조회는 두 테이블을 함께 보도록 수정했으므로(get_league_
    # standings 등) 화면에 보이는 결과는 완전히 동일하다. 스키마는 match_results
    # 와 동일(신설 테이블이라 day 컬럼도 처음부터 포함).
    c.execute("""CREATE TABLE IF NOT EXISTS match_results_archive(
        id INTEGER PRIMARY KEY,
        league_id INTEGER, week INTEGER,
        home_team_id INTEGER, away_team_id INTEGER,
        home_score INTEGER DEFAULT -1, away_score INTEGER DEFAULT -1,
        season INTEGER, year INTEGER, day INTEGER)""")
    # [2026-08 신설, 신민용 리포트: "20년대는 렉 때문에 플레이가 거의
    # 불가능"] match_results_archive가 시즌이 쌓일수록 무한정 커지는 게
    # (실측: 21시즌차 세이브에서 346만 행, 인덱스 포함 195MB — 전체
    # game.db의 70%) 자동저장(flush_to_disk, DB 전체 백업) 지연의 직접
    # 원인이었다. world_browser의 "역대 순위표" 조회는 사실 팀별 승/무/
    # 패/득실만 있으면 되고 경기 하나하나의 스코어는 안 보여준다 — 그래서
    # 시즌이 아카이브로 넘어갈 때 이 요약을 미리 계산해 여기 저장해두고,
    # 원본 경기 행은 (내 커리어의 "출전 X/Y" 분모 계산처럼 실제로 날짜
    # 단위 원본이 필요한 소수의 케이스만 남기고) 정리한다 — 자세한 정리
    # 로직은 database.py의 _summarize_and_prune_archive 참고.
    # [2026-09 DB 분리 2차, 성능 감사 1위 "해가 갈수록 자동저장/로딩이
    # 느려진다"] 이 표는 시즌마다 (리그×팀) 만큼 한 번 쌓이고 그 뒤로는
    # 절대 안 바뀌는 순수 과거 기록인데(_summarize_and_prune_archive가
    # 시즌 요약을 여기 한 번 INSERT하고 끝), 여태 main(game.db)에 살면서
    # 매년 약 10,700행씩 영구히 불어나고 있었다(실측 15시즌 170,895행).
    # game.db는 게임 실행 중 통째로 인메모리에 상주하고 4주마다
    # flush_to_disk()가 그 전체를 디스크로 백업하며 시작 시
    # load_from_disk()도 전체를 복사하므로, main에 있는 한 이 표의 증가는
    # 자동저장 시간·로딩 시간·메모리 사용량·주기 VACUUM 비용에 그대로
    # 영구 가산된다. ai_player_ovr_history 때와 완전히 같은 상황이라
    # (그때 실측: 청크 backup 2.70s → 0.54s) 같은 해법을 그대로 쓴다 —
    # hist(별도 파일 history.db)로 옮기면 backup() 대상('main' 스키마)에서
    # 자연스럽게 빠진다.
    #
    # [중요] 데이터를 지우는 게 아니라 '옮기는' 것이라 역대 기록 화면에
    # 보이는 내용은 단 한 줄도 안 바뀐다. 그리고 SQLite는 스키마 접두어가
    # 없는 테이블 이름을 main → 붙은 DB 순서로 찾아 해석하므로, 이 표를
    # main에서 빼고 hist에만 두면 기존 SELECT/INSERT 문(전부 무자격 이름)은
    # 한 글자도 안 고쳐도 그대로 hist를 가리킨다(직접 재현해 확인함 —
    # main 테이블과의 JOIN, AUTOINCREMENT id 연속성, 인덱스 사용까지 동일).
    # 기존 세이브는 아래 _migrate_history_db_split_v2()가 1회 이전한다.
    c.execute("""CREATE TABLE IF NOT EXISTS hist.league_season_standings(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        league_id INTEGER, season INTEGER, year INTEGER, team_id INTEGER,
        wins INTEGER DEFAULT 0, draws INTEGER DEFAULT 0, losses INTEGER DEFAULT 0,
        goals_for INTEGER DEFAULT 0, goals_against INTEGER DEFAULT 0)""")
    c.execute("""CREATE INDEX IF NOT EXISTS hist.idx_lss_league_season
               ON league_season_standings(league_id, season)""")
    c.execute("""CREATE UNIQUE INDEX IF NOT EXISTS hist.idx_lss_unique
               ON league_season_standings(league_id, season, team_id)""")
    # [2026-08 신설, 상반기/하반기 이적 기록 분리 기능] 하반기 시작
    # 주차(SECOND_HALF_START)에 진입하는 순간, 그때까지(=상반기) 치른
    # 경기만 반영된 순위표를 스냅샷으로 남겨둔다 — league_season_standings
    # 와 완전히 같은 구조지만 "그 시즌 중간 시점" 값이라는 점만 다르다.
    # 시즌이 끝나면 원본 match_results가 결국 요약/압축되어 상반기 시점
    # 상태를 나중에 복원할 방법이 없어지므로, 그 순간에 미리 떠서
    # 별도 보관해야 한다.
    # [2026-09 DB 분리 2차] 위 league_season_standings와 완전히 같은 이유·
    # 같은 규모(실측 170,895행, 매년 +약 10,700)로 같이 hist로 옮긴다.
    c.execute("""CREATE TABLE IF NOT EXISTS hist.league_season_standings_half(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        league_id INTEGER, season INTEGER, year INTEGER, team_id INTEGER,
        wins INTEGER DEFAULT 0, draws INTEGER DEFAULT 0, losses INTEGER DEFAULT 0,
        goals_for INTEGER DEFAULT 0, goals_against INTEGER DEFAULT 0)""")
    c.execute("""CREATE INDEX IF NOT EXISTS hist.idx_lssh_league_season
               ON league_season_standings_half(league_id, season)""")
    c.execute("""CREATE UNIQUE INDEX IF NOT EXISTS hist.idx_lssh_unique
               ON league_season_standings_half(league_id, season, team_id)""")
    # 경기 상세(클릭 시 펼쳐보는 데이터)를 JSON으로 보관.
    #   game_log 의 헤더 줄에 <a href="match:{id}"> 앵커로 연결된다.
    #   detail_json 안에 전/후반 이벤트·평점·세부지표·총평이 모두 들어간다.
    c.execute("""CREATE TABLE IF NOT EXISTS match_details(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, week INTEGER, season INTEGER,
        league_name TEXT, is_home INTEGER,
        home_name TEXT, away_name TEXT,
        home_score INTEGER, away_score INTEGER,
        result TEXT, rating REAL,
        goals INTEGER, assists INTEGER, saves INTEGER,
        detail_json TEXT)""")
    c.execute(f"""CREATE TABLE IF NOT EXISTS season_state(
        id INTEGER PRIMARY KEY,
        current_year INTEGER DEFAULT {GAME_START_YEAR},
        current_week INTEGER DEFAULT 1,
        current_season INTEGER DEFAULT 1,
        phase TEXT DEFAULT 'preseason')""")
    c.execute("""CREATE TABLE IF NOT EXISTS intl_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, competition TEXT, team_name TEXT,
        result TEXT, goals INTEGER DEFAULT 0, assists INTEGER DEFAULT 0)""")
    # [2026-07 신설, 국가대표 OVR 재설계 — 신민용+GPT 검토] 국가별 "세대
    # 계수"를 저장하는 테이블. 밴드(하/중/상)만으로는 매 호출마다 완전
    # 독립적으로 난수를 뽑기 때문에, 같은 나라가 올해 하한 근처였다가
    # 내년에 바로 상한 근처로 튀는 비현실적인 롤러코스터가 나올 수 있다.
    # 이 계수(0.97~1.03)가 8~12년 주기로 천천히 목표치를 향해 이동하면서
    # 밴드 값에 곱해져, "국가는 안 바뀌지만 세대는 바뀐다"는 느낌을 만든다.
    c.execute("""CREATE TABLE IF NOT EXISTS nat_generation(
        country TEXT PRIMARY KEY,
        coef REAL DEFAULT 1.0,
        target REAL DEFAULT 1.0,
        cycle_start_year INTEGER DEFAULT 0,
        cycle_len INTEGER DEFAULT 10,
        last_year INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS intl_tournaments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, kind TEXT, name TEXT,
        status TEXT DEFAULT 'group', winner TEXT DEFAULT '',
        my_selected INTEGER DEFAULT 0, my_result TEXT DEFAULT '')""")
    c.execute("""CREATE TABLE IF NOT EXISTS intl_entries(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tournament_id INTEGER, country TEXT, flag TEXT, grade TEXT,
        ovr REAL, grp TEXT, pot INTEGER, alive INTEGER DEFAULT 1,
        is_my INTEGER DEFAULT 0, continent TEXT DEFAULT '')""")
    # [2026-12-01] 승부차기 선수별 통산(shootout.py — 커리어·세계 기록실)
    from competition import shootout as _so_schema
    _so_schema.create_schema(c)
    # [2026-12-01] 내 리그 실시간 득점·도움(league_live.py — 리그 순위표 옆 순위, 시즌 기록 일치)
    from competition import league_live as _ll_schema
    _ll_schema.create_schema(c)
    c.execute(f"""CREATE TABLE IF NOT EXISTS intl_matches(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tournament_id INTEGER, stage TEXT, grp TEXT DEFAULT '',
        week INTEGER, home TEXT, away TEXT,
        home_score INTEGER DEFAULT -1, away_score INTEGER DEFAULT -1,
        pso_winner TEXT DEFAULT '', pso_score TEXT DEFAULT '',
        is_my INTEGER DEFAULT 0, slot INTEGER DEFAULT 0,
        my_played INTEGER DEFAULT 0, my_nat TEXT DEFAULT '',
        my_position TEXT DEFAULT '', my_saves INTEGER DEFAULT 0,
        my_goals INTEGER DEFAULT 0, my_assists INTEGER DEFAULT 0,
        my_rating REAL DEFAULT 0,
        -- [2026-09 신설] 연장 스코어 분리 — 정의/이유는 파일 상단
        -- _ET_SCORE_COLS 주석 참고(여기 직접 적지 않는다).
        {_ET_SCORE_DDL})""")
    # [2026-08 신설, 신민용 요청: "예선전 때 뽑은 애들 그대로 본선까지
    # 가는거야 — 지금은 경기할 때마다 국대 26명이 매번 새로 뽑힌다"]
    # 그 대회(tournament_id)에서 그 나라(country)가 한 번 선발한 26인을
    # 대회 끝날 때까지 고정해서 저장 — 조별리그든 토너먼트든, 어느
    # 라운드에서 다시 만나도 항상 이 표에서 먼저 찾는다(없을 때만 새로
    # 뽑아서 여기 저장). appearances는 "이 대회에서 실제 경기에 나선
    # 횟수"(스쿼드에 뽑힌 것과는 별개 — 실제 그 경기 라인업에 포함될
    # 때만 +1). 월드컵뿐 아니라 tournament_id 기반이라 모든 국제대회
    # (유로/AFCON/지역컵 등)에 공통으로 적용된다.
    c.execute("""CREATE TABLE IF NOT EXISTS intl_squad(
        tournament_id INTEGER, country TEXT, player_id INTEGER,
        appearances INTEGER DEFAULT 0, starter INTEGER DEFAULT 0,
        PRIMARY KEY(tournament_id, country, player_id))""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_intl_squad_lookup
        ON intl_squad(tournament_id, country)""")
    # [2026-10 신설, 신민용 확정 — "대표팀 후보군"] 26인을 뽑던 그 순간 실제 선발
    # 경쟁(그룹별 숏리스트 → 선발 점수)에 들어왔지만 최종 명단에서 빠진 선수.
    # 표시 그룹(bucket: GK/CB/LB/RB/DM/CM/AM/LW/RW/ST)마다 점수 상위
    # INTL_CALLUP_POOL_PER_BUCKET명만 남긴다. 나중에 OVR·폼이 바뀌어도 "그 대회
    # 당시" 후보군이 그대로 남도록 선발 시점에 저장한다(현재 기준 재계산 아님).
    # [이름 주의] 표 이름에 "intl_squad"가 들어가면 database의 쓰기 훅(통산 출전
    # 캐시 무효화)이 매번 걸린다 — 그래서 intl_callup_pool.
    c.execute("""CREATE TABLE IF NOT EXISTS intl_callup_pool(
        tournament_id INTEGER, country TEXT, bucket TEXT, rank INTEGER,
        player_id INTEGER, score REAL DEFAULT 0, position TEXT DEFAULT '',
        PRIMARY KEY(tournament_id, country, player_id))""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_intl_callup_pool_player
        ON intl_callup_pool(player_id)""")
    # [2026-11-15 신설, 신민용 요청: "후보 라인의 LB 후보는 주포가 아니라 국대에서 그 자리로 쓸 후보"] 선발 그룹
    # (GK/CB/FB/CM/AM/WG/ST)별 후보 라인 — 표시 전용(감독 검색 후보 라인). 한 선수가 여러 그룹 경쟁에 들어갈
    # 수 있어(예: CB가 CB 그룹과 FB 그룹) 키에 grp가 들어간다. 위 intl_callup_pool(주포 기준, 부상 대체 소집·
    # 후보탈락 기록이 읽는 표)은 그대로 둔다. fit = 그 그룹 포지션 적합도, via = 'backfill'(정원 보충) 또는 ''.
    c.execute("""CREATE TABLE IF NOT EXISTS intl_callup_role_pool(
        tournament_id INTEGER, country TEXT, grp TEXT, quota INTEGER DEFAULT 0, rank INTEGER,
        player_id INTEGER, score REAL DEFAULT 0, position TEXT DEFAULT '', fit REAL DEFAULT 1,
        picked INTEGER DEFAULT 0, via TEXT DEFAULT '',
        PRIMARY KEY(tournament_id, country, grp, player_id))""")
    # [2026-11-15 개정] 카드 = 국대에서 쓰는 자리(LB/RB, CDM/CM, LW/RW 분리) — 이 칸이 비어 있는 행은 그룹 카드로 표시.
    try:
        c.execute("ALTER TABLE intl_callup_role_pool ADD COLUMN card TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass
    # [2026-10-27 신설, 신민용 확정 — 국가대표 은퇴] AI 선수의 국가대표 출전 경력 요약 + 국대 은퇴 기록.
    # 연도 전환 때 ai_lifecycle._nt_retirement_pass가 그 해 실제 출전(intl_squad.appearances > 0 — A매치·
    # 예선·평가전·올림픽 모두)으로 갱신하고, 미출전 연수(올해 − last_app_year)와 나이로 은퇴를 판정한다.
    # country = 마지막으로 출전한 나라(대표팀 국적), last_position = 그 마지막 출전 대회에서 맡은 자리.
    # retired_year > 0이면 국대 은퇴(그 해 결정) — 이후 대표팀·올림픽 선발 후보에서 빠진다.
    # 클럽 은퇴(ai_players_retired)로 선수가 사라져도 이 행은 남는다(선수 검색 국가대표 기록 표시용).
    c.execute("""CREATE TABLE IF NOT EXISTS ai_nt_career(
        player_id INTEGER PRIMARY KEY, country TEXT DEFAULT '',
        first_app_year INTEGER DEFAULT 0, last_app_year INTEGER DEFAULT 0,
        last_tournament_id INTEGER DEFAULT 0, last_position TEXT DEFAULT '',
        retired_year INTEGER DEFAULT 0, retired_age INTEGER DEFAULT 0)""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_ai_nt_career_ret
        ON ai_nt_career(country, retired_year)""")
    # [2026-10 신설] 대표팀 포메이션 — (대회, 나라)당 한 번, 그 대회 감독의 성향으로
    # 고른 값(intl_engine._intl_formation_for). manager_id는 그때 감독(기록용).
    c.execute("""CREATE TABLE IF NOT EXISTS intl_formations(
        tournament_id INTEGER, country TEXT, formation TEXT, manager_id INTEGER DEFAULT 0,
        PRIMARY KEY(tournament_id, country))""")
    c.execute("""CREATE TABLE IF NOT EXISTS qual_results(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        target_year INTEGER, kind TEXT, continent TEXT DEFAULT '',
        country TEXT, flag TEXT, grade TEXT, ovr REAL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS meta(
        key TEXT PRIMARY KEY, value TEXT)""")
    # ── 클럽 대륙 챔피언스리그 (champions_engine) ──
    c.execute("""CREATE TABLE IF NOT EXISTS cl_tournaments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, continent TEXT, name TEXT,
        status TEXT DEFAULT 'ko', first_stage TEXT DEFAULT 'R32',
        winner_team_id INTEGER DEFAULT 0,
        my_in INTEGER DEFAULT 0, my_result TEXT DEFAULT '',
        my_team_id INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS cl_entries(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tournament_id INTEGER, team_id INTEGER, team_name TEXT,
        flag TEXT, country TEXT, grade TEXT, ovr REAL,
        alive INTEGER DEFAULT 1)""")
    c.execute(f"""CREATE TABLE IF NOT EXISTS cl_matches(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tournament_id INTEGER, stage TEXT, week INTEGER,
        home_team_id INTEGER, away_team_id INTEGER,
        home_score INTEGER DEFAULT -1, away_score INTEGER DEFAULT -1,
        pso_winner INTEGER DEFAULT 0, pso_score TEXT DEFAULT '',
        is_my INTEGER DEFAULT 0, slot INTEGER DEFAULT 0,
        my_played INTEGER DEFAULT 0, my_position TEXT DEFAULT '',
        my_saves INTEGER DEFAULT 0, my_goals INTEGER DEFAULT 0,
        my_assists INTEGER DEFAULT 0, my_rating REAL DEFAULT 0,
        -- [2026-09 신설] "그 경기 당시 내 팀" — 위 cup_matches.my_team_id
        -- 주석과 같은 이유. 대회 단위 my_team_id는 이적 시 갱신된다.
        my_team_id INTEGER DEFAULT 0,
        -- [2026-09 신설] 연장 스코어 분리 — 파일 상단 _ET_SCORE_COLS 참고.
        {_ET_SCORE_DDL})""")
    # 챔스 대회별 내 성적 (월드컵 intl_history와 동일 구조: 몇강/우승/탈락 + 활약)
    c.execute("""CREATE TABLE IF NOT EXISTS cl_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, competition TEXT, team_name TEXT, result TEXT,
        goals INTEGER DEFAULT 0, assists INTEGER DEFAULT 0,
        caps INTEGER DEFAULT 0, rating REAL DEFAULT 0)""")
    # ── 유로파급/컨퍼런스급 대륙대항전 (2026-08 신설) ──
    # cl_tournaments/cl_entries/cl_matches/cl_history와 완전히 동일한
    # 최종 스키마(그동안의 ALTER TABLE 이력까지 전부 반영된 형태)를
    # el_*(유로파급)/ecl_*(컨퍼런스급) 두 세트로 그대로 복제한다 —
    # competition_common.py가 테이블명만 cfg로 받아 똑같은 쿼리를 쓰므로,
    # 컬럼 구성이 cl_*와 정확히 같아야 한다.
    for _prefix in ("el", "ecl"):
        c.execute(f"""CREATE TABLE IF NOT EXISTS {_prefix}_tournaments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            year INTEGER, continent TEXT, name TEXT,
            status TEXT DEFAULT 'ko', first_stage TEXT DEFAULT 'R32',
            winner_team_id INTEGER DEFAULT 0,
            my_in INTEGER DEFAULT 0, my_result TEXT DEFAULT '',
            my_team_id INTEGER DEFAULT 0, my_qualified INTEGER DEFAULT 0)""")
        c.execute(f"""CREATE TABLE IF NOT EXISTS {_prefix}_entries(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tournament_id INTEGER, team_id INTEGER, team_name TEXT,
            flag TEXT, country TEXT, grade TEXT, ovr REAL,
            alive INTEGER DEFAULT 1, grp TEXT DEFAULT '')""")
        c.execute(f"""CREATE TABLE IF NOT EXISTS {_prefix}_matches(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tournament_id INTEGER, stage TEXT, week INTEGER,
            home_team_id INTEGER, away_team_id INTEGER,
            home_score INTEGER DEFAULT -1, away_score INTEGER DEFAULT -1,
            pso_winner INTEGER DEFAULT 0, pso_score TEXT DEFAULT '',
            is_my INTEGER DEFAULT 0, slot INTEGER DEFAULT 0,
            my_played INTEGER DEFAULT 0, my_position TEXT DEFAULT '',
            my_saves INTEGER DEFAULT 0, my_goals INTEGER DEFAULT 0,
            my_assists INTEGER DEFAULT 0, my_rating REAL DEFAULT 0,
            my_shots INTEGER DEFAULT 0, my_shots_on INTEGER DEFAULT 0,
            my_key_passes INTEGER DEFAULT 0, my_dribbles INTEGER DEFAULT 0,
            my_blocks INTEGER DEFAULT 0, my_pass_acc REAL DEFAULT 0,
            my_conceded INTEGER DEFAULT 0, grp TEXT DEFAULT '',
            day INTEGER DEFAULT 0, my_absence_reason TEXT DEFAULT NULL,
            -- [2026-09 신설] "그 경기 당시 내 팀" — cl_matches와 동일.
            my_team_id INTEGER DEFAULT 0,
            -- [2026-09 신설] 연장 스코어 분리 — 파일 상단 _ET_SCORE_COLS 참고.
            {_ET_SCORE_DDL})""")
        c.execute(f"""CREATE TABLE IF NOT EXISTS {_prefix}_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            year INTEGER, competition TEXT, team_name TEXT, result TEXT,
            goals INTEGER DEFAULT 0, assists INTEGER DEFAULT 0,
            caps INTEGER DEFAULT 0, rating REAL DEFAULT 0)""")
    # ── 클럽 월드컵 (club_world_cup_engine, 2026-07 신설) ──
    # cl_tournaments/cl_entries/cl_matches와 동일한 구조를 그대로 따른다
    # (다른 화면/함수들이 그 패턴에 익숙하므로 재사용성을 최대화하기 위함).
    # winner_team_id는 대회 하나(그 해 클럽월드컵 전체, 대륙별 아님)의 우승팀.
    c.execute("""CREATE TABLE IF NOT EXISTS cwc_tournaments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, name TEXT DEFAULT '클럽 월드컵',
        status TEXT DEFAULT 'group', winner_team_id INTEGER DEFAULT 0,
        my_in INTEGER DEFAULT 0, my_result TEXT DEFAULT '',
        my_team_id INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS cwc_entries(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tournament_id INTEGER, team_id INTEGER, team_name TEXT,
        flag TEXT, country TEXT, continent TEXT, grp TEXT DEFAULT '',
        grade TEXT, ovr REAL, alive INTEGER DEFAULT 1)""")
    c.execute(f"""CREATE TABLE IF NOT EXISTS cwc_matches(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tournament_id INTEGER, stage TEXT, week INTEGER,
        home_team_id INTEGER, away_team_id INTEGER,
        home_score INTEGER DEFAULT -1, away_score INTEGER DEFAULT -1,
        pso_winner INTEGER DEFAULT 0, pso_score TEXT DEFAULT '',
        is_my INTEGER DEFAULT 0, slot INTEGER DEFAULT 0,
        my_played INTEGER DEFAULT 0, my_position TEXT DEFAULT '',
        my_saves INTEGER DEFAULT 0, my_goals INTEGER DEFAULT 0,
        my_assists INTEGER DEFAULT 0, my_rating REAL DEFAULT 0,
        my_absence_reason TEXT DEFAULT NULL,
        -- [2026-09 신설] 연장 스코어 분리 — 파일 상단 _ET_SCORE_COLS 참고.
        {_ET_SCORE_DDL})""")
    # ── 슈퍼컵 (super_cup_engine, 2026-08 신설) ──
    # [10순위] 대륙별 연 1회, 참가 4팀(챔스 우승/준우승 + 유로파급 우승 +
    # 컨퍼런스급 우승) → 준결승 2경기 + 결승 1경기(3/4위전 없음, 총 3경기).
    # el_matches/ecl_matches와 동일한 최종 컬럼 구성(day/my_absence_reason
    # 등 그동안의 ALTER TABLE 이력까지 이미 반영된 형태)을 새 테이블에
    # 처음부터 넣는다 — sim_ai_match 등 competition_common.py의 공용
    # 함수들이 이 컬럼들을 그대로 기대하므로, 나중에 마이그레이션으로
    # 따라잡을 필요 없이 애초에 맞춰서 만든다.
    # entries에만 있는 seed_role(cl_champion/cl_runner_up/el_champion/
    # ecl_champion)은 "이 팀이 왜 여기 있는지"를 기록해 상세 화면·복사
    # 기능에서 참가 자격을 보여줄 때 쓴다.
    c.execute("""CREATE TABLE IF NOT EXISTS sc_tournaments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, continent TEXT, name TEXT,
        status TEXT DEFAULT 'sf', first_stage TEXT DEFAULT 'SF',
        winner_team_id INTEGER DEFAULT 0,
        my_in INTEGER DEFAULT 0, my_result TEXT DEFAULT '',
        my_team_id INTEGER DEFAULT 0, my_qualified INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS sc_entries(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tournament_id INTEGER, team_id INTEGER, team_name TEXT,
        flag TEXT, country TEXT, grade TEXT, ovr REAL,
        alive INTEGER DEFAULT 1, seed_role TEXT DEFAULT '')""")
    c.execute(f"""CREATE TABLE IF NOT EXISTS sc_matches(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tournament_id INTEGER, stage TEXT, week INTEGER,
        home_team_id INTEGER, away_team_id INTEGER,
        home_score INTEGER DEFAULT -1, away_score INTEGER DEFAULT -1,
        pso_winner INTEGER DEFAULT 0, pso_score TEXT DEFAULT '',
        is_my INTEGER DEFAULT 0, slot INTEGER DEFAULT 0,
        my_played INTEGER DEFAULT 0, my_position TEXT DEFAULT '',
        my_saves INTEGER DEFAULT 0, my_goals INTEGER DEFAULT 0,
        my_assists INTEGER DEFAULT 0, my_rating REAL DEFAULT 0,
        my_shots INTEGER DEFAULT 0, my_shots_on INTEGER DEFAULT 0,
        my_key_passes INTEGER DEFAULT 0, my_dribbles INTEGER DEFAULT 0,
        my_blocks INTEGER DEFAULT 0, my_pass_acc REAL DEFAULT 0,
        my_conceded INTEGER DEFAULT 0, grp TEXT DEFAULT '',
        day INTEGER DEFAULT 0, my_absence_reason TEXT DEFAULT NULL,
        -- [2026-09 신설] "그 경기 당시 내 팀" — cl_matches와 동일.
        -- sc_matches도 competition_common의 공용 INSERT 경로를 쓰므로
        -- 컬럼 구성이 cl_*와 정확히 같아야 한다.
        my_team_id INTEGER DEFAULT 0,
        -- [2026-09 신설] 연장 스코어 분리 — 파일 상단 _ET_SCORE_COLS 참고.
        {_ET_SCORE_DDL})""")
    c.execute("""CREATE TABLE IF NOT EXISTS sc_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, competition TEXT, team_name TEXT, result TEXT,
        goals INTEGER DEFAULT 0, assists INTEGER DEFAULT 0,
        caps INTEGER DEFAULT 0, rating REAL DEFAULT 0)""")
    # 토너먼트(무승부는 즉시 승부차기). 선수 소속 국가 하나에 대해서만
    # 지연 생성한다(전 세계 100개국 넘는 나라마다 만들면 성능 부담이
    # 크고 의미도 없음 — 챔스가 '내 대륙', 월드컵이 '내 국가대표'로
    # 범위를 좁힌 것과 같은 원칙).
    c.execute("""CREATE TABLE IF NOT EXISTS cup_tournaments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, country_id INTEGER, name TEXT,
        status TEXT DEFAULT 'active',
        total_rounds INTEGER DEFAULT 0,
        round_counter INTEGER DEFAULT 0,
        pending_tiers TEXT DEFAULT '',
        has_qualifying INTEGER DEFAULT 0,
        winner_team_id INTEGER DEFAULT 0,
        my_in INTEGER DEFAULT 0, my_result TEXT DEFAULT '',
        my_team_id INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS cup_entries(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tournament_id INTEGER, team_id INTEGER, team_name TEXT,
        tier INTEGER, ovr REAL, alive INTEGER DEFAULT 1)""")
    c.execute(f"""CREATE TABLE IF NOT EXISTS cup_matches(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tournament_id INTEGER, round_name TEXT, round_idx INTEGER, week INTEGER,
        home_team_id INTEGER, away_team_id INTEGER,
        home_score INTEGER DEFAULT -1, away_score INTEGER DEFAULT -1,
        pso_winner INTEGER DEFAULT 0, pso_score TEXT DEFAULT '',
        is_my INTEGER DEFAULT 0, slot INTEGER DEFAULT 0,
        my_played INTEGER DEFAULT 0, my_goals INTEGER DEFAULT 0,
        my_assists INTEGER DEFAULT 0, my_saves INTEGER DEFAULT 0,
        my_rating REAL DEFAULT 0,
        -- [2026-09 신설, 신민용 리포트: "여름 비시즌에 이적하면 컵 일정이
        -- 8월에서 멈춘다"] 이 경기가 "내 경기"일 때 그 당시 내 소속팀.
        -- 예전엔 cup_tournaments.my_team_id 하나(대회 시작 시점 고정)로
        -- 대회 전체를 대표했는데, 이적 후에도 새 팀 컵경기를 직접 뛰게
        -- 하려면 그 값이 시즌 중에 바뀌어야 한다. 그러면 이적 전에 이미
        -- 치른 경기까지 새 팀 기준으로 홈/원정이 뒤바뀌어 표시되는
        -- (2026-07에 한 번 고쳤던) 버그가 되살아난다. 경기 행 자체에
        -- "그때 내 팀"을 박아두면 과거 기록은 영원히 안 흔들린다.
        my_team_id INTEGER DEFAULT 0,
        -- [2026-09 신설] 연장 스코어 분리 — 파일 상단 _ET_SCORE_COLS 참고.
        {_ET_SCORE_DDL})""")
    c.execute("""CREATE TABLE IF NOT EXISTS cup_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, team_name TEXT, result TEXT,
        goals INTEGER DEFAULT 0, assists INTEGER DEFAULT 0,
        caps INTEGER DEFAULT 0, rating REAL DEFAULT 0)""")
    # [2026-09 신설] 3부/4부 국내컵(lower_cup_engine) — cup_tournaments/
    # cup_entries/cup_matches/cup_history와 완전히 같은 원칙, 테이블만 분리.
    from competition.lower_cup_engine import init_lower_cup_tables
    init_lower_cup_tables(c)
    # [2026-12-12 신설] 카라바오컵(잉글랜드 리그컵) 전용 표 — competition/carabao_engine.py
    from competition.carabao_engine import init_carabao_tables
    init_carabao_tables(c)
    # [2026-12-13 신설 — 카라바오컵 최종 설계 5번] 리그 경기 날짜 조정 기록(원래 날짜 보존 — ±3일은 원래 날짜 기준)
    from competition.competition_common import init_league_shift_table
    init_league_shift_table(c)
    from competition.league_regions import ensure_tables as _lg_region_tables   # [2026-12-22 권역 리그] 권역·MLS컵 플레이오프 표
    _lg_region_tables(c)
    # [2026-09 신설] 국내 슈퍼컵(domestic_super_cup_engine) — 대륙 슈퍼컵
    # (sc_*)과 별개로, 그 나라 1부 리그 우승팀 vs 국내컵 우승팀(단판,
    # 4주차)이 붙는 대회. 토너먼트가 아니라 매년 1경기뿐이라 sc_*보다
    # 훨씬 단순한 구조지만, career_window/retire_window·world_browser가
    # 이미 쓰는 competition_common.get_my_matches/save_trophy류 공용
    # 함수를 그대로 재사용할 수 있도록 cl_matches/sc_matches와 같은
    # 컬럼 구성(my_goals/my_shots 등)을 그대로 맞춘다("stage" 컬럼은
    # 실제로는 항상 'F' 하나뿐이지만 같은 이유로 남겨둔다).
    c.execute("""CREATE TABLE IF NOT EXISTS domestic_sc_tournaments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, country_id INTEGER, name TEXT,
        status TEXT DEFAULT 'active',
        home_team_id INTEGER DEFAULT 0, away_team_id INTEGER DEFAULT 0,
        winner_team_id INTEGER DEFAULT 0,
        my_in INTEGER DEFAULT 0, my_result TEXT DEFAULT '',
        my_team_id INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS domestic_sc_entries(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tournament_id INTEGER, team_id INTEGER, team_name TEXT,
        flag TEXT, country TEXT, grade TEXT, ovr REAL)""")
    c.execute(f"""CREATE TABLE IF NOT EXISTS domestic_sc_matches(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tournament_id INTEGER, stage TEXT DEFAULT 'F', week INTEGER, day INTEGER DEFAULT 0,
        home_team_id INTEGER, away_team_id INTEGER,
        home_score INTEGER DEFAULT -1, away_score INTEGER DEFAULT -1,
        pso_winner INTEGER DEFAULT 0, pso_score TEXT DEFAULT '',
        is_my INTEGER DEFAULT 0, my_team_id INTEGER DEFAULT 0,
        my_played INTEGER DEFAULT 0, my_position TEXT DEFAULT '',
        my_saves INTEGER DEFAULT 0, my_goals INTEGER DEFAULT 0,
        my_assists INTEGER DEFAULT 0, my_rating REAL DEFAULT 0,
        my_shots INTEGER DEFAULT 0, my_shots_on INTEGER DEFAULT 0,
        my_key_passes INTEGER DEFAULT 0, my_dribbles INTEGER DEFAULT 0,
        my_blocks INTEGER DEFAULT 0, my_pass_acc REAL DEFAULT 0,
        my_conceded INTEGER DEFAULT 0, my_yellow_cards INTEGER DEFAULT 0,
        my_absence_reason TEXT DEFAULT NULL,
        -- [2026-09 신설] 연장 스코어 분리 — 파일 상단 _ET_SCORE_COLS 참고.
        {_ET_SCORE_DDL})""")
    c.execute("""CREATE TABLE IF NOT EXISTS domestic_sc_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, competition TEXT, team_name TEXT, result TEXT,
        goals INTEGER DEFAULT 0, assists INTEGER DEFAULT 0,
        caps INTEGER DEFAULT 0, rating REAL DEFAULT 0)""")
    # ── 승강 플레이오프 (promotion_playoff_engine) ──────────────────
    # [2026-07 신설] _process_promotion_relegation이 43주에 순위를 확정할 때,
    # PO 대상(po_count 자리)에 걸린 팀은 즉시 이동시키지 않고 여기에
    # "보류" 상태로 적어둔다 — 자동 이동분(auto_count)은 기존처럼 그 자리에서
    # 바로 teams.league_id를 바꾸고 promotion_log에 남긴다. PO 대상 팀은
    # 44주(PLAYOFF_WEEK) 진입 시 promotion_playoff_engine.start_promotion_
    # playoffs()가 이 테이블을 읽어 실제 대진을 만들고, PO 결과가 나온 뒤에야
    # teams.league_id/promotion_log에 반영된다(그때 이 테이블에서 소비돼
    # 지워짐).
    c.execute("""CREATE TABLE IF NOT EXISTS po_pending_slots(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, upper_league_id INTEGER, lower_league_id INTEGER,
        rule_id TEXT, side TEXT, offset_idx INTEGER,
        team_id INTEGER, team_name TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS po_tournaments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, upper_league_id INTEGER, lower_league_id INTEGER,
        rule_id TEXT, status TEXT DEFAULT 'pending',
        my_in INTEGER DEFAULT 0, my_team_id INTEGER DEFAULT 0)""")
    c.execute(f"""CREATE TABLE IF NOT EXISTS po_matches(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tournament_id INTEGER, match_key TEXT, day INTEGER,
        home_team_id INTEGER DEFAULT 0, away_team_id INTEGER DEFAULT 0,
        home_score INTEGER DEFAULT -1, away_score INTEGER DEFAULT -1,
        pso_winner INTEGER DEFAULT 0, pso_score TEXT DEFAULT '',
        is_boundary INTEGER DEFAULT 0, finalized INTEGER DEFAULT 0,
        is_my INTEGER DEFAULT 0, my_played INTEGER DEFAULT 0,
        my_position TEXT DEFAULT '', my_saves INTEGER DEFAULT 0,
        my_goals INTEGER DEFAULT 0, my_assists INTEGER DEFAULT 0,
        my_rating REAL DEFAULT 0,
        -- [2026-09 신설] 연장 스코어 분리 — 파일 상단 _ET_SCORE_COLS 참고.
        {_ET_SCORE_DDL})""")
    # 커리어/은퇴창에서 "국제전"과 같은 톤으로 개인 PO 경기 기록을 보여주기
    # 위한 요약 테이블(get_my_intl_matches와 동일한 목적 — po_matches는
    # 대회 데이터라 지워질 수 있지만 이 표는 커리어 기록으로 영구 보존).
    c.execute("""CREATE TABLE IF NOT EXISTS po_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER, team_name TEXT, opp_name TEXT, result TEXT,
        goals INTEGER DEFAULT 0, assists INTEGER DEFAULT 0,
        rating REAL DEFAULT 0)""")
    # 오퍼 거절 기록 (기존 코드가 참조하나 생성 누락되어 있던 테이블)
    # ══════════════════════════════════════════════════════════════
    # [2026-09 신설 — 감독 시스템 ①단계] managers / team_managers
    #
    # 신민용 확정 순서: ① 테이블 + 기존 값 이관(경기 결과 불변) →
    # ② 스타일을 전술엔진에 연결 + 포메이션 자동 선택 → ③ 부임/경질.
    # 여기는 ①만 한다.
    #
    # ── 왜 감독을 별도 표로 빼는가 ────────────────────────────────
    # 지금까지 감독은 my_player.manager_type 한 칸이 전부였다 — 즉 "내
    # 팀의 현재 감독 성향"이라는 값 하나만 있고, 팀에 귀속된 감독이라는
    # 개념 자체가 없었다. 그래서 (a) AI 팀은 감독이 없고, (b) 감독이
    # 바뀌어도 팀 전술(teams.tactic_tendency)은 그대로였다. 실제로
    # tactic_tendency 주석에도 "감독 시스템이 따로 생기기 전까지는 시즌마다
    # 안 바뀜"이라고 적혀 있다 — 그 '따로 생기는' 시점이 지금이다.
    #
    # ── ①단계의 절대 조건: 경기 결과가 바뀌지 않는다 ─────────────
    # 신민용 확정: "①에서는 경기 결과가 바뀌면 안 된다. 기존 감독 시스템이
    # 없는 상태에서 갑자기 전술이 바뀌면 테스트 범위가 너무 커져."
    # 그래서 이 단계에서 이 두 표는 **쓰기만 하고 아무도 읽지 않는다**.
    # teams.tactic_tendency / teams.formation은 그대로 남아 계속 쓰이며,
    # managers.style_attack은 그 값의 복사본일 뿐이다. ②에서 읽는 쪽을
    # 감독으로 옮길 때 비로소 teams 쪽이 파생값이 된다.
    #
    # 그 조건을 지키려면 이관이 **전역 random 상태를 건드리면 안 된다** —
    # 이 게임은 같은 시드에서 같은 결과가 나오는 것을 QA로 검증하고 있어서
    # (tools/verify_determinism.py), 마이그레이션이 random을 한 번이라도
    # 소비하면 그 뒤 모든 경기의 난수열이 밀린다. _migrate_managers는
    # random.Random 인스턴스를 따로 만들어 쓴다(아래 참고).
    #
    # ── preferred_formations를 컬럼으로 두지 않는 이유 ────────────
    # 신민용 판단: "DB에 preferred_formations를 JSON 같은 형태로 저장하기
    # 보다는 감독의 성향으로부터 후보 포메이션을 계산하는 방식이 더
    # 자연스러워." 동의한다 — 저장해두면 성향을 바꿔도 후보가 안 따라오고,
    # 후보 목록을 조정할 때마다 11,000여 행을 전부 다시 써야 한다. ②에서
    # (style_attack, style_buildup, style_press) → 후보 포메이션을 계산하는
    # 순수 함수를 두고, 실제 선택은 거기에 선수단 구성·formation_fit_bonus·
    # 상황을 더해 결정한다.
    #
    # ── from_player_id ────────────────────────────────────────────
    # 지금은 항상 NULL이다. 먼 미래에 "선수 은퇴 → 감독 커리어" 기능을
    # 만들 때 그 선수 id를 넣으면 선수 경력·국적·은퇴 시점·선수 시절
    # 소속팀과 감독 경력이 그대로 이어진다. 지금 컬럼 한 칸만 잡아두면
    # 그때 표를 다시 뜯을 일이 없다(신민용 찬성).
    # ══════════════════════════════════════════════════════════════
    c.execute("""CREATE TABLE IF NOT EXISTS managers(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT, nationality TEXT, birth_year INTEGER,
        retired INTEGER DEFAULT 0,
        -- 먼 미래의 "은퇴 선수 → 감독" 전환용. ①단계에선 항상 NULL.
        from_player_id INTEGER DEFAULT NULL,
        -- 전술 3축. style_attack은 TACTIC_TENDENCIES와 같은 척도를 쓴다
        -- (teams.tactic_tendency를 그대로 옮겨 담는 값이라 반드시 동일 척도).
        style_attack TEXT DEFAULT 'BALANCED',
        style_buildup TEXT DEFAULT 'MIXED',
        style_press TEXT DEFAULT 'MID_BLOCK',
        -- 선수 관리 성향(기존 MANAGER_TYPES 6종) — 전술 축과 독립이다.
        manager_type TEXT DEFAULT '뚝심형')""")
    # [2026-09 신설] 예전 세이브의 실명 감독을 코드(MG…)로 — 이미 전부
    # 코드면 SELECT 한 번(감독 수만 행)으로 끝나고 쓰기는 0건이다.
    assign_manager_codes(c, only_blank=False)
    c.execute("""CREATE TABLE IF NOT EXISTS team_managers(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        team_id INTEGER, manager_id INTEGER,
        start_year INTEGER, end_year INTEGER DEFAULT NULL)""")
    # 현재 감독 조회(end_year IS NULL)가 가장 잦은 질의라 그 형태로 건다.
    c.execute("""CREATE INDEX IF NOT EXISTS idx_team_managers_current
                 ON team_managers(team_id, end_year)""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_team_managers_manager
                 ON team_managers(manager_id, start_year)""")
    # [2026-12 신설 — 수석코치 1단계, 신민용 확정] 수석코치 재임 기록. 사람은 managers 표에 그대로 있고
    # (status 'assistant'·'asst_free'·'asst_retired', 감독과 같은 MG 코드), 재임만 이 표에 둔다 — 감독
    # 기록 표(team_managers)를 223곳이 읽으므로 거기 섞으면 감독 검색·연봉·대표팀 후보·인구 집계가 전부
    # 오염된다. 승격하면 같은 managers 행의 status만 감독 쪽으로 바뀌어 ID·from_player_id·능력이 유지된다.
    #   job_kind: 'club'(team_id) · 'nation'(country_id, 성인 대표팀) · 'u23'(country_id, 올림픽 대표팀)
    #   under_manager_id: 지금 모시는 감독 — 자리의 현직 감독과 다르면 "감독이 바뀐 자리"다(연도 전환 정리 기준).
    #   job_level: 부임 때 그 자리 수준(기록용) · end_reason: 'followed'(감독 따라감) · 'replaced'(새 감독이
    #   데려온 수석에게 밀림) · 'promoted'(감독 승격) · 'hired_manager'(다른 팀 감독) · 'retired'
    c.execute("""CREATE TABLE IF NOT EXISTS team_assistants(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        manager_id INTEGER, job_kind TEXT DEFAULT 'club',
        team_id INTEGER DEFAULT NULL, country_id INTEGER DEFAULT NULL,
        start_year INTEGER, end_year INTEGER DEFAULT NULL,
        end_reason TEXT DEFAULT '', job_level REAL DEFAULT NULL,
        under_manager_id INTEGER DEFAULT NULL)""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_team_asst_current
                 ON team_assistants(team_id, end_year)""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_team_asst_country
                 ON team_assistants(country_id, job_kind, end_year)""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_team_asst_manager
                 ON team_assistants(manager_id, start_year)""")
    # [2026-12-18 유스 감독 1단계] 유스 감독 재임·자리 구조(youth_coach.ensure_tables — 정의는 그 파일 한 곳).
    from youth import youth_coach as _yc_schema
    _yc_schema.ensure_tables(c)
    # [2026-09 신설 — ③-d] 대표팀 감독 재임 이력 + 목표 스냅샷.
    # 정의는 파일 상단 _NAT_MGR_COLS / _NAT_OBJ_COLS 한 곳에만 있다.
    c.execute(f"""CREATE TABLE IF NOT EXISTS national_team_managers(
        {_ddl(_NAT_MGR_COLS)})""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_nat_mgr_current
                 ON national_team_managers(country_id, end_year)""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_nat_mgr_manager
                 ON national_team_managers(manager_id, start_year)""")
    c.execute(f"""CREATE TABLE IF NOT EXISTS national_objectives(
        {_ddl(_NAT_OBJ_COLS)})""")
    c.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_nat_obj_unique
                 ON national_objectives(tournament_id, country)""")
    c.execute("""CREATE INDEX IF NOT EXISTS idx_nat_obj_year
                 ON national_objectives(year, country)""")
    # [2026-11-15 신설, 신민용 요청: "감독 검색 연도 펼침에 그 당시 구단이 목표했던 내용"] 시즌별 구단 목표
    # 기록. teams.club_ambition은 시즌 끝마다 다음 시즌 목표로 덮어써져 지난 시즌 목표가 남지 않았다 —
    # 감독 시장(ai_lifecycle._manager_turnover_run)이 그 시즌 경질 판정에 쓴 목표를 (연도, 팀)으로 남긴다.
    # basis: 'start' = 시즌 시작 때 정해져 있던 목표 / 'derived' = 시작 목표가 비어(새 게임 첫 시즌) 시즌
    # 결과로 산정한 목표. 읽기 전용 기록이라 게임 진행 결과에는 영향이 없다.
    c.execute("""CREATE TABLE IF NOT EXISTS team_season_ambition(
        year INTEGER, team_id INTEGER, ambition TEXT DEFAULT '', basis TEXT DEFAULT 'start',
        PRIMARY KEY(year, team_id))""")
    c.execute("""CREATE TABLE IF NOT EXISTS offer_refused(
        team_id INTEGER, year INTEGER)""")
    # [2026-10 신설 — 감독 모드 대비 최소 조치] 사용자 감독 팀의 선발/벤치 선택.
    # 포메이션은 teams.formation, 전술 4축은 사용자 감독의 managers 행에 있으므로
    # 여기엔 선수 선택만 둔다(중복 저장 없음 — team_plan.py 머리 주석 참고).
    # team_id가 새 게임에서도 재사용되므로 reset_game_data 삭제 목록에 같이 넣었다.
    c.execute("""CREATE TABLE IF NOT EXISTS user_team_plans(
        team_id INTEGER PRIMARY KEY,
        lineup_json TEXT DEFAULT '[]',
        bench_json TEXT DEFAULT '[]')""")
    # [2026-10 신설 — 구단 구매 기본 세팅] 구단 소유·구단 예산·예산 기록(club_owner.py 머리 주석).
    # team_id 재사용 함정 때문에 reset_game_data 삭제 목록에도 같이 넣었다.
    from club import club_owner as _club_owner
    _club_owner.create_tables(c)
    # [G2 — 2026-10] 사용자 감독 팀·구단주 구단 경기의 관전 기록(controlled_matches.py 머리 주석).
    # match_details(내 경기 전용)와 분리 — 새 게임 삭제 목록에도 넣었다.
    from match_sim import controlled_matches as _cm
    _cm.create_tables(c)
    # 마이그레이션: 컬럼 추가
    for migration in [
        "ALTER TABLE career_entries ADD COLUMN position TEXT DEFAULT ''",
        # [신규] 포제션 로그(match_flow.generate_possession_log 결과)를 담을
        # 컬럼. 경기당 한 번 통째로 쓰고 통째로 읽는 구조화 데이터라서,
        # detail_json과 같은 성격 — JSON 텍스트 컬럼 하나면 충분하고,
        # 별도 정규화 테이블보다 이 쪽이 쓰기/읽기 비용이 훨씬 적다.
        # 은퇴 후 새 게임 시작 시 reset_game_data()가 match_details 테이블을
        # DELETE FROM으로 통째로 비우므로, 이 컬럼도 별도 처리 없이 자동으로
        # 같이 삭제된다(새 테이블로 만들었다면 저 리스트에 수동으로 추가하는
        # 걸 깜빡할 위험이 있었다).
        "ALTER TABLE match_details ADD COLUMN possession_log TEXT DEFAULT ''",
        # [신규] 그 경기에 실제로 뛴 것으로 간주할 11명(포메이션 슬롯 순서)의
        # 최소 스탯 스냅샷. possession_log와 같은 이유로 컬럼 하나면 충분
        # (경기당 한 번 통째로 쓰고 통째로 읽음). reset_game_data()가
        # match_details를 통째로 지우므로 이것도 자동으로 같이 삭제된다.
        "ALTER TABLE match_details ADD COLUMN lineup_stats TEXT DEFAULT ''",
        # [2026-08 신설, 신민용 요청: "경기 시뮬레이션에 다른 선수들 OVR·
        # 스탯도 반영하고, 경기 상세에서 22명 전원 평점을 보여달라"]
        # tactical_engine.simulate_tactical_match이 만드는 22명(양팀
        # 11명씩) 개인 기록+평점 JSON — {"home":[...], "away":[...]}.
        # 지금은 리그 경기(내가 직접 뛰는 "내 경기")만 실제 값이 채워지고
        # (전술 엔진을 쓰는 유일한 대회), 그 외 대회(챔스/컵/국제대회 등)는
        # 빈 dict로 남아 match_detail_dialog.py가 라인업+평점 섹션을
        # 자동으로 생략한다.
        "ALTER TABLE match_details ADD COLUMN player_ratings TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN field_pos TEXT DEFAULT ''",   # 배치 포지션
        "ALTER TABLE my_player ADD COLUMN mismatch_rank INTEGER DEFAULT 0", # 포지션 불일치 단계
        "ALTER TABLE career_entries ADD COLUMN saves INTEGER DEFAULT 0",
        "ALTER TABLE career_entries ADD COLUMN goals_against INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_goals_against INTEGER DEFAULT 0",
        "ALTER TABLE intl_history ADD COLUMN competition TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN total_saves INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN total_goals_against INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN total_earnings INTEGER DEFAULT 0",  # 이슈10
        # ── [세부 지표] 포지션별 활약을 보여줄 경기 누적 스탯 ──────────
        #   shots=슈팅, shots_on=유효슈팅, key_passes=기회창출(키패스),
        #   dribbles=드리블 성공, pass_acc_sum/pass_acc_cnt=패스성공률 누적(평균용),
        #   blocks=차단(태클+인터셉트). season_=이번 시즌, total_=통산.
        "ALTER TABLE my_player ADD COLUMN season_shots INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_shots_on INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_key_passes INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_dribbles INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_blocks INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_pass_acc_sum REAL DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_pass_acc_cnt INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN total_shots INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN total_shots_on INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN total_key_passes INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN total_dribbles INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN total_blocks INTEGER DEFAULT 0",
        # career_entries: 시즌(팀별) 단위 세부 지표 + 패스성공률(저장 시점 평균)
        "ALTER TABLE career_entries ADD COLUMN shots INTEGER DEFAULT 0",
        "ALTER TABLE career_entries ADD COLUMN shots_on INTEGER DEFAULT 0",
        "ALTER TABLE career_entries ADD COLUMN key_passes INTEGER DEFAULT 0",
        "ALTER TABLE career_entries ADD COLUMN dribbles INTEGER DEFAULT 0",
        "ALTER TABLE career_entries ADD COLUMN blocks INTEGER DEFAULT 0",
        "ALTER TABLE career_entries ADD COLUMN pass_acc REAL DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN contract_years INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN contract_end_year INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN first_half_rating REAL DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN current_tier INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN _contract_renew_offer INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN _contract_renew_years INTEGER DEFAULT 0",
        # [에이전트] 실제 계약한 에이전트의 수수료율 (같은 등급도 개별 차등).
        #  0이면 미설정 → AGENT_FEE_RATE[grade] 기본값 사용 (구버전 호환).
        "ALTER TABLE my_player ADD COLUMN agent_fee_rate REAL DEFAULT 0",
        # [2026-08 신설, 난이도 시스템] 캐릭터 생성 시 한 번만 정해지고
        # 이후 변경 불가. 'easy'/'normal'/'hard' 3단계 — 기본값은 반드시
        # 'easy'로 둬서(신민용 확정) 이 컬럼이 없던 구버전 세이브가 마이그레이션
        # 되어도 자동으로 하위호환(기존과 동일하게 전부 공개)된다.
        "ALTER TABLE my_player ADD COLUMN difficulty TEXT DEFAULT 'easy'",
        "ALTER TABLE career_entries ADD COLUMN contract_years INTEGER DEFAULT 0",
        "ALTER TABLE career_entries ADD COLUMN transfer_type TEXT DEFAULT '입단'",
        # [2026-07 신설] 이적료(transfer_fee) — transfer_type/exit_type(어떻게
        # 왔는지)과는 별개 축(얼마에 왔는지). FA(계약만료)면 자연스럽게 0.
        # 과거 특정 거래 시점의 값을 그대로 고정 저장한다(현재 시장가치처럼
        # 매번 재계산하지 않음 — 나중에 OVR이 바뀌어도 그때 값 그대로 유지).
        "ALTER TABLE career_entries ADD COLUMN transfer_fee INTEGER DEFAULT 0",
        # [2026-07 신설, 신민용 지적: "임대(1년)/임대 종료(1년) 표기가
        # 상대팀을 안 보여줘서 어느 팀으로 임대 갔는지/어디로 복귀했는지
        # 알 수 없다"] exit_type='임대'인 행(원소속팀에서 떠나는 행)엔
        # 임대 '보낸 곳' 팀명을, exit_type='임대 종료'인 행(임대처에서
        # 떠나는 행)엔 '복귀할' 원소속팀명을 저장해 UI가 팀명을 함께
        # 보여줄 수 있게 한다.
        "ALTER TABLE career_entries ADD COLUMN loan_partner_team TEXT DEFAULT ''",
        "ALTER TABLE career_entries ADD COLUMN clean_sheets INTEGER DEFAULT 0",
        "ALTER TABLE career_entries ADD COLUMN team_id INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN intl_caps INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN intl_goals INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN _contract_renew_early INTEGER DEFAULT 0",   # [2026-10-30] 조기 재계약 제안
        "ALTER TABLE my_player ADD COLUMN intl_assists INTEGER DEFAULT 0",
        "ALTER TABLE intl_matches ADD COLUMN my_goals INTEGER DEFAULT 0",
        "ALTER TABLE intl_matches ADD COLUMN my_assists INTEGER DEFAULT 0",
        "ALTER TABLE intl_matches ADD COLUMN my_rating REAL DEFAULT 0",
        "ALTER TABLE intl_matches ADD COLUMN my_played INTEGER DEFAULT 0",
        "ALTER TABLE intl_matches ADD COLUMN my_nat TEXT DEFAULT ''",
        "ALTER TABLE intl_matches ADD COLUMN my_position TEXT DEFAULT ''",
        "ALTER TABLE intl_matches ADD COLUMN my_saves INTEGER DEFAULT 0",
        "ALTER TABLE intl_history ADD COLUMN caps INTEGER DEFAULT 0",
        "ALTER TABLE intl_history ADD COLUMN rating REAL DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN talent_cap INTEGER DEFAULT 88",
        "ALTER TABLE my_player ADD COLUMN talent_tier TEXT DEFAULT 'normal'",
        # [기능1] 이적 오퍼 맥락 — 입단 시 확정된 계약 조건 저장
        "ALTER TABLE my_player ADD COLUMN contract_role TEXT DEFAULT '준주전'",   # [2026-11-16 C] 옛 기본값 '주전 경쟁' → 새 이름
        "ALTER TABLE my_player ADD COLUMN club_ambition TEXT DEFAULT '중위권 안정'",
        "ALTER TABLE my_player ADD COLUMN appearance_bonus_k INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN goal_bonus_k INTEGER DEFAULT 0",
        # [기능2] 감독 성향 — 현재 소속팀 감독 타입
        "ALTER TABLE my_player ADD COLUMN manager_type TEXT DEFAULT '베테랑 신뢰'",
        # [기능3] 능동 액션 — 이적 요청 플래그(다음 오퍼 창에 반영)
        "ALTER TABLE my_player ADD COLUMN transfer_requested INTEGER DEFAULT 0",
        # [커리어 보강] 각 소속의 역할·감독성향·구단야망 기록 → AI 요약 서사 재료
        "ALTER TABLE career_entries ADD COLUMN contract_role TEXT DEFAULT ''",
        # [2026-11-16 C] 옛 계약 역할 이름 → 역할 7단계(constants.LEGACY_CONTRACT_ROLE와 같은 대응, 멱등)
        "UPDATE my_player SET contract_role = CASE contract_role WHEN '주전 보장' THEN '주전' "
        "WHEN '주전 경쟁' THEN '준주전' WHEN '유망주 영입' THEN '유망주' WHEN '핵심 선수' THEN '핵심' "
        "ELSE contract_role END WHERE contract_role IN ('주전 보장','주전 경쟁','유망주 영입','핵심 선수')",
        "UPDATE career_entries SET contract_role = CASE contract_role WHEN '주전 보장' THEN '주전' "
        "WHEN '주전 경쟁' THEN '준주전' WHEN '유망주 영입' THEN '유망주' WHEN '핵심 선수' THEN '핵심' "
        "ELSE contract_role END WHERE contract_role IN ('주전 보장','주전 경쟁','유망주 영입','핵심 선수')",
        "ALTER TABLE career_entries ADD COLUMN manager_type TEXT DEFAULT ''",
        "ALTER TABLE career_entries ADD COLUMN club_ambition TEXT DEFAULT ''",
        # [나간 경로] 그 팀에서 어떻게 떠났는지: ''(재직중/정상) / '팔림' / '방출' / '이적' / '계약만료'
        "ALTER TABLE career_entries ADD COLUMN exit_type TEXT DEFAULT ''",
        # [신체 특징] 성격과 별개의 신체 특성 (부상체질/강철체질/신체천재 등)
        "ALTER TABLE my_player ADD COLUMN physical_trait TEXT DEFAULT '무난함'",
        # [복수국적] 두 번째 국적/국기, 그리고 A매치 출전으로 '고정'된 대표팀.
        #  nationality2='' 이면 단일국적(기존과 동일 동작).
        #  intl_committed='' 이면 아직 어느 대표팀에도 묶이지 않아 자유 선택 가능.
        "ALTER TABLE my_player ADD COLUMN nationality2 TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN flag2 TEXT DEFAULT ''",
        # [복수국적 확장] 세 번째 국적까지 지원 (최대 3개).
        "ALTER TABLE my_player ADD COLUMN nationality3 TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN flag3 TEXT DEFAULT ''",
        # [복수국적 확장 2026-07] 네 번째 국적까지 지원 (최대 4개).
        # 시작 국적(1개, 무작위 부여 없음) + 귀화로 최대 3개까지 추가 가능.
        "ALTER TABLE my_player ADD COLUMN nationality4 TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN flag4 TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN intl_committed TEXT DEFAULT ''",
        # [귀화] 같은 나라에서 누적 거주 연수 추적. constants.
        #  NATURALIZE_MIN_TIER1_YEARS(기본 2)시즌을 채우면 그 나라 귀화
        #  국적 획득 자격(21세 이전 + 본선 미경험 조건과 함께).
        #  [2026-09 수정] 이 주석은 "3년"이라고 적혀 있었지만 실제 코드는
        #  줄곧 2년을 봤다 — 상수로 뽑으면서 실제 값에 맞춰 바로잡았다.
        #  residency_country: 현재 거주 중인 리그의 소속 국가
        #  residency_years:   그 나라 **1부**에서 채운 시즌 수
        #    (2026-09, 요청 32번 — 2부 이하 시즌은 안 세고 값을 유지하며,
        #     나라가 바뀌면 리셋. 자세한 규칙은 game_engine.
        #     _update_residency_and_naturalization 주석 참고)
        "ALTER TABLE my_player ADD COLUMN residency_country TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN residency_years INTEGER DEFAULT 0",
        # [귀화 2026-09, 신민용 요청 32번: "국적 기준을 그 나라 1부 리그로
        #  하는 게 맞다. 다만 1부 2부 팀이 왔다갔다 하니까, 팀이 2부로
        #  강등당한 후 뛰면 그건 카운터를 안 치는 거야"]
        #  season_played_tier: "직전 시즌에 실제로 뛴 리그의 부수".
        #  왜 별도 컬럼이 필요한가 — 귀화 판정(_update_residency_and_
        #  naturalization)은 연도 전환(52→1주) 때 도는데, 승강 확정
        #  (_process_promotion_relegation)은 그보다 한참 앞선 43주차
        #  (CLUB_SEASON_END_DAY)에 이미 끝나서 teams.league_id/current_tier와
        #  my_player.current_tier를 **다음 시즌 값**으로 바꿔놓는다. 그래서
        #  판정 시점에 현재 부수를 읽으면 "1부에서 한 시즌 다 뛰고 강등된
        #  선수"가 2부로 보이고(카운트 누락), 반대로 "2부에서 뛰고 승격한
        #  선수"는 1부로 보인다(부당 카운트). 승강이 값을 덮어쓰기 직전에
        #  _snapshot_player_season_tier()가 여기에 찍어둔 값을 쓴다.
        #  0 = 알 수 없음(구버전 세이브의 첫 연도 전환 / 무소속) →
        #  그 해는 예전처럼 현재 부수로 폴백해 판정한다.
        "ALTER TABLE my_player ADD COLUMN season_played_tier INTEGER DEFAULT 0",
        # [귀화] 이미 귀화로 획득한 국적 목록(쉼표구분) — 중복 획득 방지용
        "ALTER TABLE my_player ADD COLUMN naturalized_nats TEXT DEFAULT ''",
        # [cap-tie] A대표 '본선' 무대를 밟았는지. 본선 출전 시 1 → 국적 영구고정.
        #  예선만 뛴 것은 0 유지(예선은 cap-tie 아님, 현실 FIFA 규칙).
        "ALTER TABLE my_player ADD COLUMN intl_capped INTEGER DEFAULT 0",
        # [출생국적] 태어난 고향 국적(=1차 국적). 귀화/대표선택과 무관하게 절대 불변.
        #  은퇴 AI요약에서 '디에고 코스타: 브라질 출생→스페인 대표'처럼 출생지를 보존.
        "ALTER TABLE my_player ADD COLUMN origin_nat TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN origin_flag TEXT DEFAULT ''",
        # [국적 연혁] 국적 취득/대표선택 이력 JSON(list of dict).
        #  각 항목: {"type": "birth|naturalize|commit", "nat","flag","year","week"}
        #  - birth     : 출생 시 보유 국적 (시작국적 + 시작 복수국적)
        #  - naturalize: 귀화로 새 국적 획득
        #  - commit    : 평생 뛸 대표 국적 확정
        "ALTER TABLE my_player ADD COLUMN nat_history TEXT DEFAULT ''",
        # [복수국적] 이 대회에서 내가 '어느 나라로' 뛰는지. ''=미정/해당없음.
        # my_selected=3 은 '둘 다 진출 → 대표팀 선택 대기' 상태를 뜻한다.
        "ALTER TABLE intl_tournaments ADD COLUMN my_nat TEXT DEFAULT ''",
        # [선택 우선] 21세 이하 미고정 선수가 '선발은 통과했지만 아직 본인이
        #  대표 출전을 고르지 않은' 후보 국적들(CSV). 선택창은 이 목록으로 띄운다.
        #  → 선택을 먼저 받고, 그 다음에 예선 통과/탈락 결과를 공개하기 위함.
        "ALTER TABLE intl_tournaments ADD COLUMN cand_nats TEXT DEFAULT ''",
        # [챔스 출전자격 고정] 대회 생성(41주) 시점의 내 소속팀 ID.
        #  시즌 중 다른 팀으로 이적하면 current_team_id와 달라지므로,
        #  이 값과 비교해 '등록 마감 후 합류'는 그 시즌 챔스에 못 뛰게 한다.
        "ALTER TABLE cl_tournaments ADD COLUMN my_team_id INTEGER DEFAULT 0",
        # [신체 아키타입] 체형 유형 + 몸싸움(strength) 스탯
        "ALTER TABLE my_player ADD COLUMN body_type TEXT DEFAULT '인간 발전기형'",
        "ALTER TABLE my_player ADD COLUMN strength INTEGER DEFAULT 50",
        "ALTER TABLE my_player ADD COLUMN strength_max INTEGER DEFAULT 75",
        "ALTER TABLE ai_players ADD COLUMN strength INTEGER DEFAULT 50",
        # [세부 지표] 국제전·챔스 경기에도 클럽과 동일한 활약 수치를 기록.
        #   shots/shots_on/key_passes/dribbles/blocks/pass_acc
        "ALTER TABLE intl_matches ADD COLUMN my_shots INTEGER DEFAULT 0",
        "ALTER TABLE intl_matches ADD COLUMN my_shots_on INTEGER DEFAULT 0",
        "ALTER TABLE intl_matches ADD COLUMN my_key_passes INTEGER DEFAULT 0",
        "ALTER TABLE intl_matches ADD COLUMN my_dribbles INTEGER DEFAULT 0",
        "ALTER TABLE intl_matches ADD COLUMN my_blocks INTEGER DEFAULT 0",
        "ALTER TABLE intl_matches ADD COLUMN my_pass_acc REAL DEFAULT 0",
        "ALTER TABLE intl_matches ADD COLUMN my_conceded INTEGER DEFAULT 0",
        "ALTER TABLE cl_matches ADD COLUMN my_shots INTEGER DEFAULT 0",
        "ALTER TABLE cl_matches ADD COLUMN my_shots_on INTEGER DEFAULT 0",
        "ALTER TABLE cl_matches ADD COLUMN my_key_passes INTEGER DEFAULT 0",
        "ALTER TABLE cl_matches ADD COLUMN my_dribbles INTEGER DEFAULT 0",
        "ALTER TABLE cl_matches ADD COLUMN my_blocks INTEGER DEFAULT 0",
        "ALTER TABLE cl_matches ADD COLUMN my_pass_acc REAL DEFAULT 0",
        "ALTER TABLE cl_matches ADD COLUMN my_conceded INTEGER DEFAULT 0",
        # [2026-07 신설, 신민용 요청: "전체 이력에 슈팅/드리블도 채워달라"]
        # cl_matches/intl_matches는 이미 세부 지표를 저장하고 있었는데,
        # cup_matches/cwc_matches는 _player_perf가 detail을 계산까지는
        # 해놓고 저장을 안 하고 있었다(버려지고 있었음) — 나머지 둘도
        # 동일하게 컬럼을 맞춰서 cup_engine.py/club_world_cup_engine.py가
        # 저장할 수 있게 한다.
        "ALTER TABLE cup_matches ADD COLUMN my_shots INTEGER DEFAULT 0",
        "ALTER TABLE cup_matches ADD COLUMN my_shots_on INTEGER DEFAULT 0",
        "ALTER TABLE cup_matches ADD COLUMN my_key_passes INTEGER DEFAULT 0",
        "ALTER TABLE cup_matches ADD COLUMN my_dribbles INTEGER DEFAULT 0",
        "ALTER TABLE cup_matches ADD COLUMN my_blocks INTEGER DEFAULT 0",
        "ALTER TABLE cup_matches ADD COLUMN my_pass_acc REAL DEFAULT 0",
        "ALTER TABLE cwc_matches ADD COLUMN my_shots INTEGER DEFAULT 0",
        "ALTER TABLE cwc_matches ADD COLUMN my_shots_on INTEGER DEFAULT 0",
        "ALTER TABLE cwc_matches ADD COLUMN my_key_passes INTEGER DEFAULT 0",
        "ALTER TABLE cwc_matches ADD COLUMN my_dribbles INTEGER DEFAULT 0",
        "ALTER TABLE cwc_matches ADD COLUMN my_blocks INTEGER DEFAULT 0",
        "ALTER TABLE cwc_matches ADD COLUMN my_pass_acc REAL DEFAULT 0",
        # [2026-07 버그수정, 신민용 리포트: "클럽월드컵 경기 일정 여니
        # 'no such column: grp' 에러"] cl_matches엔 grp 컬럼이 있는데
        # cwc_matches엔 애초에 빠져있었다 — club_world_cup_engine.py의
        # get_cwc_group_standings/_group_standings, ui/schedule_window.py의
        # _make_cwc_tab이 이미 cwc_matches.grp를 조회하고 있었는데(다른
        # 대회처럼 조 배정 정보가 매치 테이블에도 있을 거라 가정하고 작성),
        # 정작 테이블에 그 컬럼 자체가 없었다.
        "ALTER TABLE cwc_matches ADD COLUMN grp TEXT DEFAULT ''",
        # [챔스 조별리그] 그룹 라벨(A~H). 토너먼트 경기는 ''.
        "ALTER TABLE cl_matches ADD COLUMN grp TEXT DEFAULT ''",
        # [챔스 조별] entries에 조 배정 저장.
        "ALTER TABLE cl_entries ADD COLUMN grp TEXT DEFAULT ''",
        # [챔스 진출권] 내가 그 해 리그 1위로 '출전 자격'을 얻었는지(1) 아닌지(0).
        #  자격이 없으면(2위 이하) 그 대회와 무관 → '본선 진출 실패'도 안 뜬다.
        "ALTER TABLE cl_tournaments ADD COLUMN my_qualified INTEGER DEFAULT 0",
        # [노화] 전성기(peak) 시점의 각 스탯 _max 스냅샷 JSON. 노화 하한선(floor)
        #  계산의 기준값. 노화가 처음 시작될 때 1회 기록되며 이후 불변.
        #  ''(빈값)이면 아직 스냅샷 전(전성기 이전).
        "ALTER TABLE my_player ADD COLUMN aging_peak_max TEXT DEFAULT ''",
        # [2026-08 신설, 신민용 확정] 훈련 gain 진행률(%) 감속 커브의 기준선.
        # 스탯별 '커리어 시작값' 스냅샷을 JSON({"stamina":42,...} 형태)으로
        # 1회 저장하고 이후 절대 변경하지 않는다(aging_peak_max와 같은
        # 패턴 - 매일 다시 계산/조회하지 않고, 생성 시 한 번 박아두고
        # 끝까지 그대로 참조). ''(빈 값)이면 이 기능 추가 이전 세이브라
        # 아직 스냅샷 전 - game_engine._ensure_stat_start가 최초 훈련 시
        # 현재값으로 1회 채워 넣는다.
        "ALTER TABLE my_player ADD COLUMN stat_start TEXT DEFAULT ''",
        # [UI 진행 상태 영속화] 메인 화면의 1주/4주 모드, 진행 중인 묶음 위치,
        #  고정된 4주 일정, 4개 콤보(훈련) 선택값을 세이브에 저장한다.
        #  → 나갔다 들어와도 화면이 그대로 복원되어 일정/모드가 어긋나지 않음.
        #  step_mode   : 0=4주씩, 1=1주씩
        #  step_idx    : 1주씩 모드에서 현재 묶음 진행 위치(0~3)
        #  locked_sched: 1주씩 진행 중 고정된 4주 일정 JSON (없으면 '')
        #  week_combos : 4개 주차 콤보의 선택값 JSON 리스트 (없으면 '')
        "ALTER TABLE season_state ADD COLUMN step_mode INTEGER DEFAULT 0",
        "ALTER TABLE season_state ADD COLUMN step_idx INTEGER DEFAULT 0",
        "ALTER TABLE season_state ADD COLUMN locked_sched TEXT DEFAULT ''",
        "ALTER TABLE season_state ADD COLUMN week_combos TEXT DEFAULT ''",
        # [AI 선수 생애] 나이 컬럼. 시즌 종료 시 +1 되며 성장/노화/은퇴의 기준.
        #  기존 세이브엔 없으므로 추가 후 NULL인 행은 _ensure_ai_ages()가 랜덤 채움.
        "ALTER TABLE ai_players ADD COLUMN age INTEGER DEFAULT 0",
        # [2026-07 신설, 신민용+GPT 검토: "계약 잔여기간 반영하면 현실성이
        # 크게 오른다 + 방금 이적한 선수는 최소 1시즌은 다시 안 나가야
        # 한다"] AI 선수는 지금까지 계약이라는 개념 자체가 없었다 —
        # 일괄 백필(5.9만 명 대상 대량 UPDATE) 대신, 이적/은퇴대체로 새로
        # 합류하는 시점에 지연 할당(lazy-init)한다. 기존 선수는 0(미설정)
        # 으로 남는데, 이건 "중립(대략 2~3년 남은 것처럼 취급)"으로 처리
        # 한다 — 그래서 대량 백필이 없어도 안전하다.
        "ALTER TABLE ai_players ADD COLUMN contract_end_year INTEGER DEFAULT 0",
        "ALTER TABLE ai_players ADD COLUMN last_transfer_year INTEGER DEFAULT 0",
        # [2026-09 신설, 신민용 요청: "이적 종류(이적/임대)도 구분하고, 이적이면
        # 연봉도 계산되고 이적료도 있어야 한다"] AI 선수는 지금까지 연봉이라는
        # 개념 자체가 없었고, 이적도 전부 "즉시 완전이적"으로만 처리됐다.
        # salary는 economy._calc_salary()로 계산해 채운다(신규 생성/이적 시점에
        # lazy-init — contract_end_year와 같은 방식, 5.9만 명 일괄 백필 없음).
        # on_loan_from_team_id는 0이면 임대가 아니라는 뜻, 0이 아니면 그 값이
        # "원 소속팀"이고 team_id는 현재 뛰고 있는 임대처 팀 — loan_return_year가
        # 되면 team_id를 다시 on_loan_from_team_id로 되돌리고 둘 다 초기화한다
        # (ai_lifecycle._process_loan_returns).
        "ALTER TABLE ai_players ADD COLUMN salary INTEGER DEFAULT 0",
        "ALTER TABLE ai_players ADD COLUMN on_loan_from_team_id INTEGER DEFAULT 0",
        "ALTER TABLE ai_players ADD COLUMN loan_return_year INTEGER DEFAULT 0",
        # [버그수정, 신민용 리포트: 선수 검색 상세창에서 "sqlite3.OperationalError:
        # no such column: created_year"] ai_lifecycle.py의 은퇴대체 INSERT는
        # 처음부터 ai_players.created_year(선수 생성 연도, world_browser.py가
        # 커리어 데뷔 연도 추정에 사용)를 같이 써왔는데, 정작 이 컬럼을 만드는
        # ALTER TABLE 마이그레이션이 빠져 있었다 — 조용히 실패하는 게 아니라
        # 컬럼 자체가 없어 그 INSERT부터 예외였을 자리라 사실상 죽은 코드였고,
        # world_browser가 그 컬럼을 SELECT하는 순간에야 드러난 것.
        "ALTER TABLE ai_players ADD COLUMN created_year INTEGER DEFAULT 0",
        # [2026-09 신설, 신민용 요청 — "생성 함수 하나하나에 출처 태그를 박아서
        # 추적하는 게 제일 빠름"] 이 선수가 **왜** 태어났는지를 남긴다.
        # created_year는 "언제"만 알려줘서, 시즌 중 신규 생성 선수가 리그
        # 하한 미달일 때 어느 경로에서 나온 건지 추측밖에 할 수 없었다.
        # 값은 database.CREATION_SOURCES 참고(seed/retire_repl/offer_vacancy/
        # squad_topup/pos_swap/promo_rebuild). 빈 문자열 = 이 컬럼이 생기기
        # 전에 만들어진 기존 세이브의 선수(=출처 불명, 추적 대상 아님).
        "ALTER TABLE ai_players ADD COLUMN creation_source TEXT DEFAULT ''",
        "ALTER TABLE ai_players_retired ADD COLUMN creation_source TEXT DEFAULT ''",
        # 위와 같은 이유 — world_browser.get_ai_player_career_history가
        # ai_players에 없으면(이미 은퇴) ai_players_retired에서 같은 컬럼을
        # 폴백 조회하는데, 이 테이블엔 애초에 이 컬럼 자체가 없었다.
        "ALTER TABLE ai_players_retired ADD COLUMN created_year INTEGER DEFAULT 0",
        # [2026-10 신설, 신민용 요청: "은퇴 선수는 좌측에 최고점 OVR로" / "은퇴하면 한국
        # 선수 면제·군필이 안 뜬다"] 은퇴 순간 ai_players 행이 지워지면서 전성기 OVR과
        # 병역 상태가 같이 사라졌다 — 아카이브 시점에 두 값을 같이 남긴다
        # (fill_retired_extra_fields 참고, 기존 은퇴자는 _migrate_backfill_retired_peak_military).
        "ALTER TABLE ai_players_retired ADD COLUMN peak_ovr INTEGER DEFAULT 0",
        "ALTER TABLE ai_players_retired ADD COLUMN military_status TEXT DEFAULT ''",
        # [2026-10 신설, 신민용 리포트: "상파울루랑 계약 1년인데 보카가 이적료를
        # 주고 샀다"] 실제로는 시작 계약이 2003~2005년 만료(시드 = 시작연도+3~5)라
        # 이적료는 정상이었고, 틀린 건 화면의 "(계약: 1년)"이었다. 게임 시작 때
        # 생성된 선수(시드/병역 빈자리 채움)와 은퇴대체 신인 등은 "입단" 로그가
        # 없는데, 첫 이적·입대 순간 contract_end_year가 새 계약으로 덮여서 첫
        # 계약의 만료연도가 어디에도 안 남았다 — 그래서 world_browser가 "다음
        # 기록 직전 해에 끝났다"고 추정해 1년으로 보였다. 첫 계약 만료연도를
        # 여기 한 번만 기록하고 이후 절대 안 바꾼다(아래 trg_ai_debut_contract_*
        # 트리거가 채움). 0 = 아직 계약이 없음/알 수 없음(구 세이브).
        "ALTER TABLE ai_players ADD COLUMN debut_contract_end_year INTEGER DEFAULT 0",
        "ALTER TABLE ai_players_retired ADD COLUMN debut_contract_end_year INTEGER DEFAULT 0",
        # [세부역할 2026-07] AI 선수도 세부역할(SUB_ROLES)을 갖도록 컬럼 추가.
        #  기존엔 이 컬럼 자체가 없어서 sub_role은 내 선수(my_player)에만
        #  있었다 — 세부역할별 매치 가중치(_SUB_ROLE_MATCH_MOD)를 AI 시즌
        #  추정(_estimate_ai_season)에도 적용하려면 AI도 값이 있어야 한다.
        #  기존 세이브의 빈 값은 _ensure_ai_sub_roles()가 포지션에 맞는
        #  값으로 한 번에 채운다.
        "ALTER TABLE ai_players ADD COLUMN sub_role TEXT DEFAULT ''",
        # [예선] 예선에서 선택해 뛴 나라. 본선 해에 이 나라로 자동 출전(cap-tie 전).
        #  예선 시작 시 리셋되어, 21세 이하면 다음 예선 때 다른 나라 선택 가능.
        "ALTER TABLE my_player ADD COLUMN qual_pledged_nat TEXT DEFAULT ''",
        # [예선 대륙] 예선 대회(wc_qual)가 어느 대륙(연맹)의 예선인지 저장.
        "ALTER TABLE intl_tournaments ADD COLUMN continent TEXT DEFAULT ''",
        # [예선 entries] 내 국적 포함 여부 + 소속 대륙
        "ALTER TABLE intl_entries ADD COLUMN is_my INTEGER DEFAULT 0",
        "ALTER TABLE intl_entries ADD COLUMN continent TEXT DEFAULT ''",
        # [일 단위 캘린더] 팀 수가 리그마다 8~30(짝수)로 달라지면서 라운드 수도
        # 달라져, 이제 각 라운드가 정확히 무슨 '일자'인지 별도로 저장한다.
        # week 컬럼은 그대로 두고(day로부터 항상 역산 가능하게 유지 —
        # constants.day_to_week 참고) 이 컬럼은 순수 추가 정보다. 기존
        # week 기반 쿼리(예: _sim_all_ai_matches)는 전혀 손대지 않아도
        # 계속 정상 동작한다. 기존 세이브의 과거 경기는 NULL로 남아도 무방
        # (day는 표시/간격 계산용이라 이미 끝난 경기엔 의미 없음).
        "ALTER TABLE match_results ADD COLUMN day INTEGER",
        # [오퍼 토글] 재직 중 자동 이적 오퍼 팝업을 끌 수 있는 스위치.
        #  기본값 1(활성) → 기존 세이브도 지금까지와 동일하게 오퍼가 뜬다.
        #  0이어도 '팀 입단'(무소속 강제 입단)과 '이적 요청' 중인 경우는 영향 없음.
        "ALTER TABLE my_player ADD COLUMN offers_enabled INTEGER DEFAULT 1",
        # [전성기 OVR] 커리어 통산 최고 OVR. game_engine.update_player()가 ovr을
        #  갱신할 때마다 자동으로 함께 갱신된다(역대 최고치만 남도록 max 적용).
        #  은퇴 화면 등에서 '최종 OVR'(노쇠로 하락한 값) 대신 전성기 기록을 보여주기 위함.
        "ALTER TABLE my_player ADD COLUMN peak_ovr INTEGER DEFAULT 0",
        # [일 단위 진행] 진행의 실제 기준값. 1~364 (년중 일자, DAYS_PER_WEEK=7 기준).
        #   current_week/current_year는 계속 이 값에서 파생돼 함께 갱신되므로
        #   (advance_days 참고), 기존 수백 곳의 'current_week'/'WHERE week=?'
        #   참조 코드는 전혀 손대지 않아도 계속 정상 동작한다.
        "ALTER TABLE my_player ADD COLUMN current_day INTEGER DEFAULT 1",
        "ALTER TABLE season_state ADD COLUMN current_day INTEGER DEFAULT 1",
        # [2026-07 추가] 부상 세부 명칭 — injury_type(경미/중간/심각 등급)과
        #  별개로, "왼쪽 햄스트링 부분 파열" 같은 구체적 부상명을 저장한다.
        #  등급별로 여러 구체 부상이 있고 회복 기간도 그 안에서 갈리므로
        #  등급 컬럼은 그대로 두고 이름만 추가 — 기존 injury_type을 읽는
        #  코드가 없어서 안전하게 병행 가능.
        "ALTER TABLE my_player ADD COLUMN injury_detail TEXT DEFAULT ''",
        # [2026-07 추가] 국제전/챔스/컵대회 경기의 '실제 진행 날짜'.
        #   이 세 대회는 원래 week 컬럼만 있고, 커리어/은퇴창 등에 표시할 땐
        #   그때그때 '내 현재 소속팀 기준으로' 요일을 재계산했다(_week_intl_cl_day) —
        #   그런데 그건 그 경기가 실제로 열린 시점이 아니라 '지금 시점 기준
        #   추정'이라, 과거 시즌 기록에 적용하면 시즌/소속팀이 달라져 엉뚱한
        #   날짜가 나올 수 있었다(신민용 지적: 커리어/은퇴창 기간이 정확한
        #   날짜로 안 뜸). 이제 경기가 실제로 시뮬레이션되는 순간(그 시점의
        #   진짜 소속팀·시즌 기준)에 날짜를 한 번 계산해서 이 컬럼에 그대로
        #   저장한다 — 이후 조회는 재계산 없이 저장된 값을 그대로 쓴다.
        #   기존 세이브의 과거 경기는 0으로 남으며, 표시할 땐 week 기반
        #   추정치로 안전하게 폴백한다.
        "ALTER TABLE intl_matches ADD COLUMN day INTEGER DEFAULT 0",
        "ALTER TABLE cl_matches ADD COLUMN day INTEGER DEFAULT 0",
        "ALTER TABLE cup_matches ADD COLUMN day INTEGER DEFAULT 0",
        # [2026-07 신설] 직접 지원(팀 검색 후 지원하기) 시도 횟수. 무소속
        # 기간(첫 입단/계약종료·방출 후) 동안 최대 4회 — 팀에 재입단하면
        # 다음에 다시 무소속이 될 때(계약종료/방출) 0으로 리셋된다.
        "ALTER TABLE my_player ADD COLUMN apply_attempts_used INTEGER DEFAULT 0",
        # [2026-07 버그 수정] 3/4위전 유무 불일치 — 그 라운드에 들어온 팀 수가
        # 딱 4(=이름 "4강")일 때만 3/4위전을 만들었는데, 부전승 등으로 3팀이나
        # 5팀이 들어와도 결승 진출자 2명을 정하는 라운드인 건 똑같다. 라운드
        # 이름 대신 이 값(그 라운드에 실제로 들어온 팀 수, 부전승 포함)으로
        # "결승 직전 라운드인지"를 구조적으로 판별한다.
        "ALTER TABLE cup_matches ADD COLUMN pool_entering INTEGER DEFAULT 0",
        # [2026-07 신설] 퇴장(레드카드) → 다음 경기 출전정지 시스템.
        # 0이면 정상, N(>=1)이면 앞으로 내 경기 N번을 강제로 결장한다
        # (경기가 진행될 때마다 1씩 차감). '폭력적' 성격의 red_card_chance
        # 효과를 실제로 반영하기 위해 신설.
        "ALTER TABLE my_player ADD COLUMN red_card_suspension INTEGER DEFAULT 0",
        # [2026-07 신설, 신민용 확정] AI 선수 국적 시스템 — 지금까지
        # ai_players는 team_id(소속 클럽)만 있고 국적이 없었다. 국가대표
        # 스쿼드를 실제 선수로 선발하려면(월드컵 골든볼 등) 국적이 필요.
        "ALTER TABLE ai_players ADD COLUMN nationality TEXT DEFAULT ''",
        # [2026-09 신설, 성능 감사 5위] world_browser의 "경력(년)" 필터가
        # 여태 후보 행마다 상관 서브쿼리
        #   (SELECT COUNT(*) FROM hist.ai_player_ovr_history WHERE player_id=?)
        # 를 실행했다 — ai_players_retired만 실측 369,238행이고 매년 계속
        # 늘어나므로, 이 필터를 다른 조건 없이 단독으로 걸면 사실상 전수
        # 스캔 비용이었다. 어차피 시즌 전환 때 ai_player_ovr_history에 한
        # 줄씩 쌓는 그 시점에 이 컬럼도 같이 갱신해두면(refresh_career_years),
        # 검색은 인덱스 비교 한 번으로 끝난다. 값의 정의는 기존 필터와
        # 정확히 동일 — "ai_player_ovr_history에 이 선수 id로 쌓인 행 수".
        "ALTER TABLE ai_players ADD COLUMN career_years INTEGER DEFAULT 0",
        "ALTER TABLE ai_players_retired ADD COLUMN career_years INTEGER DEFAULT 0",
        # [2026-12-05 신설, 신민용 리포트: "U-23 올림픽에 24세가 나온다"] 아카이브의 age가 "몇 년도 나이"인지.
        # 오프시즌(나이 +1 뒤)에 은퇴·정리된 선수는 age가 은퇴 연도+1의 나이인데, 화면들은 은퇴 연도의 나이로 보고
        # 지난 연도 나이를 역산해 1살 많게 보였다(2000 올림픽 23세 → 24세). fill_retired_extra_fields가 meta
        # 'ai_age_year'(지금 ai_players.age가 몇 년도 나이인지)로 채운다. NULL(예전 세이브·첫해) = 은퇴 연도.
        "ALTER TABLE ai_players_retired ADD COLUMN age_year INTEGER",
        # [2026-07 버그수정, 신민용 리포트: "챔스 출전정지가 다음 리그경기에서
        # 소진되고, 정작 다음 챔스 경기는 뛸 수 있게 됨"] 예전엔 대회 구분 없이
        # red_card_suspension 카운터 하나를 리그/챔스/컵/국제전/클럽월드컵이
        # 전부 같이 썼다 — 그래서 어느 대회에서 받은 퇴장이든 "다음에 열리는
        # 아무 경기"에서 소진돼버렸다. 월드컵처럼 4년에 한 번 열리는 대회는
        # 특히 심각(퇴장당해도 사실상 다음 클럽경기 한 번만 쉬면 그만이었음).
        # 대회별로 카운터를 완전히 분리한다.
        "ALTER TABLE my_player ADD COLUMN cl_suspension INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN cup_suspension INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN intl_suspension INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN cwc_suspension INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN po_suspension INTEGER DEFAULT 0",
        # [2026-07 버그수정, 신민용 리포트: "승강 플레이오프 중 부상당했는데
        # 다른 대회처럼 (부상) 표시로도 기록이 안 남는다"] sim_my_po_match_as_ai
        # (부상 등으로 AI가 대신 뛸 때)가 po_history에 아예 아무것도 안
        # 남기고 있었다 — cup_matches.my_absence_reason과 동일한 목적의
        # 컬럼을 po_history(승강 PO는 커리어 영구 기록용 테이블)에 추가한다.
        "ALTER TABLE po_history ADD COLUMN absence_reason TEXT DEFAULT NULL",
        # [2026-08 추가, 신민용 리포트: "승강 플레이오프는 골/어시/평점/결과만
        # 뜨고 챔스·국제전처럼 슈팅/유효/기회창출/드리블(GK는 선방/실점)이
        # 안 뜬다"] po_history가 애초에 그 값을 저장할 컬럼 자체가 없었다
        # (goals/assists/rating뿐). cl_matches/intl_matches와 동일한 필드셋을
        # po_history에도 추가하고, simulate_my_po_match에서 _player_perf가
        # 이미 계산해두고 있던 detail(shots/shots_on/key_passes/dribbles/
        # blocks/pass_acc)과 saves/conceded를 그대로 채워 넣는다.
        "ALTER TABLE po_history ADD COLUMN shots INTEGER DEFAULT 0",
        "ALTER TABLE po_history ADD COLUMN shots_on INTEGER DEFAULT 0",
        "ALTER TABLE po_history ADD COLUMN key_passes INTEGER DEFAULT 0",
        "ALTER TABLE po_history ADD COLUMN dribbles INTEGER DEFAULT 0",
        "ALTER TABLE po_history ADD COLUMN blocks INTEGER DEFAULT 0",
        "ALTER TABLE po_history ADD COLUMN pass_acc REAL DEFAULT 0",
        "ALTER TABLE po_history ADD COLUMN saves INTEGER DEFAULT 0",
        "ALTER TABLE po_history ADD COLUMN conceded INTEGER DEFAULT 0",
        "ALTER TABLE po_history ADD COLUMN score TEXT DEFAULT ''",
        # [2026-08 버그수정, 신민용 리포트: "유로파/CWC/승강플옵/컨퍼런스 경기별
        # 기록에 그 경기 당시 포지션이 안 남는다"] cl_matches/el_matches/
        # ecl_matches/cwc_matches는 애초부터 my_position 컬럼이 있었는데
        # po_history(승강 PO 커리어 영구 기록용 테이블)만 이 컬럼 자체가
        # 없었다 — simulate_my_po_match에서 골/어시/평점 등은 다 저장하면서
        # 그 경기 당시 무슨 포지션으로 뛰었는지는 아예 저장할 곳이 없었다.
        "ALTER TABLE po_history ADD COLUMN position TEXT DEFAULT ''",
        # [2026-08 신설, 신민용 리포트: "시즌 중 이적하면 시즌 스탯이 0으로
        # 리셋돼서 이적 전 활약이 시상 계산에서 통째로 사라진다"] season_*는
        # join_team()에서 이적할 때마다 0으로 리셋된다(새 팀 "이번 시즌"
        # UI 표시용으로는 맞는 동작) — 그런데 _process_awards가 그 값을
        # 그대로 갖다 써서, 시즌 대부분을 뛴 원래 팀의 기록이 사라지고
        # 이적한 지 얼마 안 된 새 팀 기록(대개 최소 출전 기준도 못 채움)만
        # 남는 문제가 있었다. award_*는 이적해도 리셋되지 않고 진짜 시즌
        # 종료(_end_of_season) 시점에만 리셋되는 별도 누적치 — 시상 계산
        # 전용이다.
        "ALTER TABLE my_player ADD COLUMN award_matches INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN award_goals INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN award_assists INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN award_saves INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN award_goals_against INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN award_rating_sum REAL DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN award_rating_cnt INTEGER DEFAULT 0",
        # [2026-07 버그수정, 승강 플레이오프 도입 중 발견 — 신민용 세션]
        # promotion_log.league_name만으로는 어느 리그인지 특정할 수 없다
        # ("프리메라 디비시온"처럼 나라마다 이름이 겹치는 리그가 실제로
        # 여러 개 존재 — 아르헨티나/안도라/칠레 등). world_browser.
        # get_league_champions()가 이름 문자열로 promotion_log를 조회하면
        # 다른 나라의 승강 기록이 섞여 들어오는 버그가 있었다. league_id를
        # 직접 남겨서 이름 충돌과 무관하게 정확히 조회할 수 있게 한다.
        "ALTER TABLE promotion_log ADD COLUMN from_league_id INTEGER DEFAULT 0",
        "ALTER TABLE promotion_log ADD COLUMN to_league_id INTEGER DEFAULT 0",
        # [2026-08 신설, 신민용 리포트: "승격팀 강등팀 겹치는데?" 진단 중
        # 발견] promotion_log가 team_name만 저장해서, 이름이 같은 서로
        # 다른 팀(동명이팀 — 이 게임엔 흔함, 실측 230종류)이 같은 해에
        # 각각 승격/강등하면 "같은 팀이 승격+강등 둘 다"로 오판하게 됐다.
        # team_id를 추가해 이후로는 이름이 아니라 팀 자체로 정확히 추적한다.
        "ALTER TABLE promotion_log ADD COLUMN team_id INTEGER DEFAULT 0",
        # [2026-07 신설] 컵대회/챔스/국제대회에서 내가 결장한 이유(부상/출전정지
        # 등)를 기록 — 신민용 요청: 커리어 세부 기록·은퇴창·AI 요약에
        # "(부상)"/"(출전정지)" 식으로 표시하기 위함. NULL이면 정상 출전.
        "ALTER TABLE cl_matches ADD COLUMN my_absence_reason TEXT DEFAULT NULL",
        "ALTER TABLE cup_matches ADD COLUMN my_absence_reason TEXT DEFAULT NULL",
        "ALTER TABLE intl_matches ADD COLUMN my_absence_reason TEXT DEFAULT NULL",
        # [2026-08 신설, 신민용 설계 확정: "국내컵 단계적 합류 구조 재설계"]
        # 5부가 존재하는 나라만 "예선"(5부 단독) 단계를 갖고, 그 아래
        # "1라운드"부터는 다시 1부터 번호를 매긴다 — has_qualifying=1이면
        # 화면에 보이는 라운드 번호 계산에서 예선 1개 라운드분을 뺀다
        # (cup_engine._start_next_round 참고).
        "ALTER TABLE cup_tournaments ADD COLUMN has_qualifying INTEGER DEFAULT 0",
        # [2026-07 버그수정] cwc_matches는 CREATE TABLE에 처음부터 이 컬럼을
        # 넣어놨지만, 이미 그 전 버전으로 한 번이라도 게임을 실행해서
        # cwc_matches 테이블이 컬럼 없이 먼저 만들어진 세이브(CREATE TABLE
        # IF NOT EXISTS라 기존 테이블은 안 바뀜)를 위한 마이그레이션.
        "ALTER TABLE cwc_matches ADD COLUMN my_absence_reason TEXT DEFAULT NULL",
        # [2026-07 신설, 신민용 요청] 임대(Loan) 시스템 — 원소속팀 계약(연봉/
        # 계약년수)은 그대로 둔 채 다른 팀에서 뛰는 기간을 추적하기 위한 필드.
        # loan_from_team_id=0이면 임대 아님(평소 상태).
        "ALTER TABLE my_player ADD COLUMN loan_from_team_id INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN loan_from_league_id INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN loan_from_tier INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN loan_end_year INTEGER DEFAULT 0",
        # [2026-07 신설, 신민용 요청] 오퍼/입단 창 상태 영속화 — 예전엔
        # generate_offers()가 매번 완전히 새로 랜덤 생성돼서, 결정을 내리기
        # 전에 게임을 껐다 켜면(또는 창이 열린 채로 종료됐다 재실행하면)
        # 오퍼 목록이 통째로 새로 뽑혔다(직접 지원으로 확정한 팀도 사라짐).
        # 이러면 오히려 "맘에 드는 오퍼 나올 때까지 재접속"이 가능해지는
        # 셈이라, 오퍼가 처음 생성되는 시점에 이 컬럼에 JSON으로 저장해두고
        # 결정(입단 완료/전부 결렬)이 나기 전까지는 껐다 켜도 항상 같은
        # 오퍼 목록이 그대로 다시 뜨게 한다. 결정이 나면 빈 문자열로 비운다.
        "ALTER TABLE my_player ADD COLUMN pending_offer_state TEXT DEFAULT ''",
        # [2026-07 신설, 신민용+GPT 다회 설계 확정: 이적 강제판매/최소수용금액
        # 시스템] 거절 누적 카운터 — 3시즌 이상 지난 거절은 자연 감쇠시켜야
        # 해서(무한 누적 방지), "마지막 거절 연도"도 같이 저장해 매번 그
        # 차이를 계산한다.
        "ALTER TABLE my_player ADD COLUMN transfer_rejection_count INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN transfer_rejection_last_year INTEGER DEFAULT 0",
        # [2026-07 신설, 신민용+GPT 다회 설계 확정: "구단 판매 추진" 시스템]
        # 오퍼 ON/OFF는 이미 있던 offers_enabled 필드를 그대로 쓴다(처음에
        # receive_transfer_offers를 새로 만들었다가, 기존 토글이 있다는
        # 걸 나중에 발견해서 제거하고 통합함). 판매추진 ON/OFF만 새 필드.
        "ALTER TABLE my_player ADD COLUMN allow_club_sale_push INTEGER DEFAULT 1",
        # [2026-08 신설, 신민용 요청: "국대 발탁 자동 거절 버튼"] 켜두면
        # 대표팀 발탁 제안 팝업(Yes/No 창) 자체를 띄우지 않고 자동으로
        # 거절 처리한다(intl_engine.decline_national_team과 동일한 경로 —
        # 커리어 기록에도 정상적으로 '발탁 거절'로 남는다). 기본값 0(꺼짐)
        # → 기존 세이브는 지금까지와 동일하게 팝업이 뜬다.
        "ALTER TABLE my_player ADD COLUMN auto_decline_callup INTEGER DEFAULT 0",
        # [2026-09 신설, 신민용 요청: "국대 발탁 자동거절 옆에 국대 은퇴
        # 버튼"] ON이면 국가대표에서 은퇴한 상태 — auto_decline_callup과
        # 동일한 경로(ui/center_panel.py의 발탁 대기 처리부)에서 함께
        # 검사해 대기 중인 발탁 제안을 전부 자동 거절한다. auto_decline_
        # callup과 별도 필드로 둔 이유: 이건 "발탁 팝업이 귀찮아서 끔"이
        # 아니라 "국가대표를 그만두겠다는 선언"이라 커리어 기록(위
        # nat_retirement_log)에 남고, 은퇴/복귀 이력 자체가 의미를 갖는다.
        "ALTER TABLE my_player ADD COLUMN nat_retired INTEGER DEFAULT 0",
        # [2026-12-20 신설, 신민용 요청] 프로 은퇴(게임은 계속) — 되돌릴 수 없음. 연도·주차·마지막 소속 팀 이름.
        "ALTER TABLE my_player ADD COLUMN pro_retired INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN pro_retired_year INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN pro_retired_week INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN pro_retired_team TEXT DEFAULT ''",
        # 판매추진 상태 — 시작일/마지막오퍼일/이 기간 전용 거절횟수(일반
        # transfer_rejection_count와 의미가 달라 분리)/종료판정용 저점수
        # 연속주차 카운터.
        "ALTER TABLE my_player ADD COLUMN sale_push_active INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN sale_push_start_year INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN sale_push_start_week INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN sale_push_last_offer_year INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN sale_push_refused_count INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN sale_push_low_score_weeks INTEGER DEFAULT 0",
        # [2026-07 신설, 신민용 리포트: "맨체스터 유나이티드가 오퍼를
        # 3461억 → 3343억으로 오히려 낮춰서 다시 제안한다 — 무슨 논리냐"]
        # 예전엔 오퍼 금액(offer_premium_mult)이 매번 완전히 새로 랜덤
        # 굴려져서, 같은 팀이 두 번째로 관심을 보일 때도 이전 제안액과
        # 전혀 무관하게(심지어 더 낮게) 나올 수 있었다 — 실제 이적 협상은
        # 거절당하면 보통 같거나 더 올려서 재접촉하지 낮춰 부르지 않는다.
        # 팀별 마지막 제안액을 기억해뒀다가, 같은 팀이 다시 제안할 때
        # 그 금액 밑으로는 안 내려가게 한다(game_engine._build_offer 참고).
        "ALTER TABLE my_player ADD COLUMN offer_history_json TEXT DEFAULT '{}'",
        # [2026-07 신설, 국제대회 일 단위 전환 Phase 1]
        # intl_matches/cl_matches/cup_matches는 이미 위쪽(862번 줄 부근)
        # 마이그레이션에서 day 컬럼이 DEFAULT 0으로 추가돼 있다 — 단,
        # 그건 "내 경기"의 표시용 날짜만 채우는 용도였고(_really_mine일
        # 때만 _week_intl_cl_day() 결과 저장, 그 외 AI-vs-AI 경기는 전부
        # 0으로 남음) 이번 국제대회 일정 시스템 전환 목적과는 다르다.
        # cwc_matches만 그 마이그레이션 대상에서 빠져 있었으므로 여기서
        # 추가한다 — 다른 셋과 동일하게 nullable로, 아직 NOT NULL 걸지 않음.
        # (Phase 1.5에서 기존 intl/cl/cup의 "0=미계산" 센티널을 NULL로
        # 재해석하고, Phase 2 생성기가 모든 경기에 실제 day를 채우는
        # 순서를 반드시 지킨다 — day 값 범위가 1~364라 0은 항상 무효값이므로
        # 0→NULL 재해석은 데이터 손실 없이 안전하다.)
        "ALTER TABLE cwc_matches ADD COLUMN day INTEGER",
        # [2026-08 신설, 신민용 확정: 동적 팀 강도(club_strength) 시스템]
        # "명문팀 = 영원히 명문"인 정적 하드코딩(data/prestige_clubs.py)
        # 대신, 시즌 성적에 따라 오르내리는 값을 팀마다 따로 저장한다.
        # 경기 계산에서만 쓰이고(_team_avg_ovr) DB에 저장된 개별 선수
        # OVR·화면 표시는 건드리지 않는다 — PRESTIGE_MATCH_BONUS와 같은
        # 성격의 '경기 시뮬 전용 보너스'인데, 고정값이 아니라 실제 성과로
        # 누적/쇠퇴한다는 점만 다르다. 초기값은 new_game 시 프레스티지
        # 등급으로 시딩(claude_seed_club_strength 참고), 이후 시즌마다
        # update_club_strength_after_season()이 갱신한다.
        "ALTER TABLE teams ADD COLUMN club_strength REAL DEFAULT 0",
        # [2026-10 6번 ③-2] 시즌 시작 당시 경기 전력(감독 보정 제외)과 그 연도 —
        # 감독 평판의 "전력 대비 순위" 예상 순위 기준(game_engine.
        # _snapshot_expected_strength). 새 게임은 teams가 새로 만들어져 비어 시작한다.
        "ALTER TABLE teams ADD COLUMN exp_strength REAL",
        "ALTER TABLE teams ADD COLUMN exp_strength_year INTEGER",
        # [2026-08 신설, 신민용 확정: club_momentum 시스템] 강등 직후/국제대회
        # 우승 직후처럼 "이번 이벤트로 팀 체급이 갑자기 흔들리거나 급등하지
        # 않게" 완충하는 범용 장치. momentum_type이 어떤 스케줄
        # (constants.MOMENTUM_SCHEDULES)을 쓸지 정하고, momentum_seasons_left가
        # 카운트다운(매 시즌 1씩 감소, 0이면 스케줄 종료 → 정상 감쇠로 복귀).
        # 이벤트가 겹치면 가장 최근 이벤트가 이전 것을 덮어쓴다(단순화).
        "ALTER TABLE teams ADD COLUMN momentum_type TEXT DEFAULT ''",
        "ALTER TABLE teams ADD COLUMN momentum_seasons_left INTEGER DEFAULT 0",
        # [2026-08 v3.3 신설, 신민용+검토 확정: "연속 강등 가속 방지"]
        # 직전 시즌에도 강등당했는지를 추적해서, 연속으로 떨어지는 팀에게
        # 더 강한 회복 모멘텀을 준다(_process_promotion_relegation 참고).
        # 강등되면 +1, 강등을 면하면(잔류/승격) 0으로 리셋.
        "ALTER TABLE teams ADD COLUMN relegation_streak INTEGER DEFAULT 0",
        # [2026-09 신설, 신민용 확정: "중위권 정체 탈출" momentum] 명문팀
        # (prestige_level>=BIG_CLUB_PRESTIGE_THRESHOLD)이 강등은 안 당했지만
        # 몇 시즌째 중위권(순위 백분위 STAGNATION_TRIGGER_PCT 초과)에 머무는지
        # 세는 카운터 — relegation_streak과 같은 패턴이지만 판정 대상이
        # "강등"이 아니라 "중위권 정체"라는 점만 다르다. 1~4위 정도로
        # 복귀하면 0으로 리셋, 5~8위권이면 유지, 9위 이하면 +1
        # (game_engine.py _process_promotion_relegation 참고).
        "ALTER TABLE teams ADD COLUMN stagnation_streak INTEGER DEFAULT 0",
        # [2026-08 신설, 신민용 확정: 포메이션 20개 확장 + 전술 성향 시스템]
        # tactic_tendency: 팀 생성 시 1회 가중 랜덤 배정되는 장기 전술 철학
        # (VERY_ATTACKING~VERY_DEFENSIVE, constants.TACTIC_TENDENCIES 참고) —
        # club_ambition(시즌마다 성적 보고 갱신되는 단기 목표)과 달리 감독
        # 시스템이 따로 생기기 전까지는 안 바뀐다. formation_fit_bonus: 그
        # 시즌 실제 로스터가 현재 포메이션에 얼마나 맞는지(formation_logic.
        # formation_fit_bonus 계산 결과, ±SQUAD_FORMATION_FIT_MAX)를 매
        # 시즌 캐싱해둔 값 — 매치 시뮬 때마다 재계산하지 않고 이 컬럼을
        # 바로 읽는다(_formation_bias, game_engine.py 참고).
        "ALTER TABLE teams ADD COLUMN tactic_tendency TEXT DEFAULT 'BALANCED'",
        "ALTER TABLE teams ADD COLUMN formation_fit_bonus REAL DEFAULT 0",
        # [2026-08 v3.3 신설, 신민용 지적: "재계약 여부가 이번 시즌 OVR
        # 스냅샷 하나로만 기계적으로 결정된다 — 근속·과거 기여도도 봐야
        # 한다"] 이 클럽에서 연속으로 뛴 시즌 수. join_team()에서 새 팀
        # 합류 시 1로 리셋되고, _end_of_season에서 계약이 끊기지 않고
        # 그대로 남아있으면 +1(game_engine.py 참고).
        "ALTER TABLE my_player ADD COLUMN club_tenure_seasons INTEGER DEFAULT 1",
        # [2026-08 신설, 신민용 요청: "레드카드 기록 추가"] 레드카드(퇴장)는
        # 이미 경기별로 발생은 하지만(_roll_red_card/_apply_red_card_dismissal),
        # 누적 횟수를 어디에도 세어두지 않았다 — 커리어/은퇴창에 "전체 M회
        # (그중 리그 N회)"로 보여주기 위해 두 카운터를 추가한다.
        # total_red_cards_league: 리그 경기에서만 받은 누적 퇴장 횟수
        #   (career_entries.red_cards로 시즌/재직 단위로도 스냅샷됨 — 아래
        #   career_entries 마이그레이션 참고).
        # total_red_cards_all: 리그+컵+챔스+클럽월드컵+국가대표+승강PO를
        #   전부 합친 커리어 통산 퇴장 횟수 ("전체 기록" 표시용).
        "ALTER TABLE my_player ADD COLUMN total_red_cards_league INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN total_red_cards_all INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_red_cards_league INTEGER DEFAULT 0",
        # [2026-08 신설, 신민용 요청: "새 선수 생성 때 시작 연도/나이를 고를
        # 수 있게 — 입단은 무조건 선택한 나이+1부터"] MIN_JOIN_AGE가 그동안
        # 전역 고정 상수(17)라 모든 선수에게 똑같이 적용됐는데, 시작 나이가
        # 선택 가능해지면 선수마다 "입단 가능 나이"가 달라져야 한다(14세
        # 시작이면 15세부터, 28세 시작이면 29세부터). 이 값을 선수별로
        # 저장해서 ui/center_panel.py가 전역 상수 대신 이걸 쓰게 한다.
        # 기본값 17은 기존 상수(PLAYER_START_AGE 16 + 1)와 완전히 동일 —
        # 옛 세이브를 불러와도 동작이 안 바뀐다.
        "ALTER TABLE my_player ADD COLUMN min_join_age INTEGER DEFAULT 17",
        # career_entries(팀 재직 기간별 리그 기록)에도 같은 패턴(saves,
        # clean_sheets 등)으로 그 재직 기간 동안의 리그 레드카드 수를 남긴다.
        "ALTER TABLE career_entries ADD COLUMN red_cards INTEGER DEFAULT 0",
        # [2026-08 신설, 옐로카드 시스템] red_cards와 동일 패턴 — 재직
        # 기간 동안의 리그 전용 옐로카드 누적(season_yellow_league)을
        # 재직 종료/갱신 시점에 스냅샷.
        "ALTER TABLE career_entries ADD COLUMN yellow_cards INTEGER DEFAULT 0",
        # 대회별 개인 경기 기록에 "이 경기에서 옐로카드를 몇 장 받았는지"
        # (0/1/2) 저장 — my_absence_reason만으로는 "그냥 옐로 1장 받고
        # 계속 뛴 경기"를 구분할 수 없어서(퇴장이 아니라 결장 사유 자체가
        # 없음) 별도 컬럼 신설. '전체 이력' 탭(get_full_history_extras_
        # for_period)의 기간별 옐로 합산에 쓰인다.
        "ALTER TABLE cl_matches ADD COLUMN my_yellow_cards INTEGER DEFAULT 0",
        "ALTER TABLE el_matches ADD COLUMN my_yellow_cards INTEGER DEFAULT 0",
        "ALTER TABLE ecl_matches ADD COLUMN my_yellow_cards INTEGER DEFAULT 0",
        "ALTER TABLE cup_matches ADD COLUMN my_yellow_cards INTEGER DEFAULT 0",
        # [2026-09 신설] 위 CREATE TABLE의 my_team_id 주석 참고 — 기존
        # 세이브에도 같은 컬럼을 붙인다. 기본값 0이면 cup_engine이
        # cup_tournaments.my_team_id로 폴백하므로 기존 기록은 그대로 보인다.
        "ALTER TABLE cup_matches ADD COLUMN my_team_id INTEGER DEFAULT 0",
        # [2026-09 신설] 챔스/유로파/컨퍼런스도 국내컵과 완전히 같은 결함이
        # 있었다 — 대회 시작 시점 팀으로 is_my를 박아두고 대회 단위
        # my_team_id로 판정해서, 여름 이적 후에는 새 소속팀의 대륙대항전을
        # 시즌 내내 직접 뛸 수 없었다(챔스는 5주차 개막이라 여름 이적에
        # 그대로 노출). 같은 방식으로 경기 행에 "그때 내 팀"을 박는다.
        "ALTER TABLE cl_matches ADD COLUMN my_team_id INTEGER DEFAULT 0",
        "ALTER TABLE el_matches ADD COLUMN my_team_id INTEGER DEFAULT 0",
        "ALTER TABLE ecl_matches ADD COLUMN my_team_id INTEGER DEFAULT 0",
        # sc_matches도 competition_common의 공용 INSERT를 타므로 같이 맞춘다.
        "ALTER TABLE sc_matches ADD COLUMN my_team_id INTEGER DEFAULT 0",
        "ALTER TABLE sc_matches ADD COLUMN my_yellow_cards INTEGER DEFAULT 0",
        "ALTER TABLE cwc_matches ADD COLUMN my_yellow_cards INTEGER DEFAULT 0",
        "ALTER TABLE intl_matches ADD COLUMN my_yellow_cards INTEGER DEFAULT 0",
        # [2026-08 신설, 신민용 요청: "승강PO도 팀 이력에는 아니더라도
        # 전체 이력에는 포함되어야지"] po_matches는 슛/드리블 등 세부
        # 스탯 컬럼 자체가 원래 없는 얕은 테이블이라(위 설계 코멘트 참고)
        # 다른 6개 대회 테이블과 동일한 컬럼 세트를 맞출 순 없지만, 카드
        # 기록만은 동일 패턴으로 추가해 get_full_history_extras_for_period가
        # PO도 집계할 수 있게 한다.
        "ALTER TABLE po_matches ADD COLUMN my_absence_reason TEXT DEFAULT NULL",
        "ALTER TABLE po_matches ADD COLUMN my_yellow_cards INTEGER DEFAULT 0",
        "ALTER TABLE po_history ADD COLUMN competition TEXT DEFAULT ''",   # [2026-12-22 권역 리그] "MLS컵 1라운드" 등(빈칸 = 승강 PO)
        # [2026-08 신설, 신민용 설계 확정: "컵대회 본선은 실제 참가 가능
        # 팀 수 기준으로 통일한다"] 예전엔 "합류할 티어가 다 떨어진 시점에
        # 마침 몇 팀이 남아있는가"로 표준 강수(8/16/32/64강)가 정해졌다 —
        # 그런데 그 "마침 남은 인원"은 그 전까지 각 예선 라운드에서 그냥
        # 절반씩 걸러낸 결과일 뿐이라, 전체 참가 가능 팀 수(모든 참가
        # 티어 합계)가 충분히 많아도(예: 대한민국 4~5부까지 합쳐 수십 팀)
        # 마지막에 우연히 16 밑으로 떨어지면 8강부터 시작해버렸다. 이제
        # 대회 개막 시점에 "이 대회에 총 몇 팀이 참가할 것인가"(모든
        # 참가 티어의 팀 수 합계)를 미리 계산해 여기 저장하고, 그 값을
        # 기준으로 표준 강수(_cup_bye_count의 cap)를 한 번 정해서
        # 예선 라운드 내내 그 강수로 수렴시킨다(cup_engine.py 참고) —
        # "마지막에 몇 명 남았는지"가 아니라 "원래 몇 팀이 있었는지"로
        # 강수가 정해지게 한다.
        "ALTER TABLE cup_tournaments ADD COLUMN standard_bracket_size INTEGER DEFAULT 0",
        # [2026-12-12 신설, 신민용 확정: "국내컵 A-2 대진"] 대진 계획(competition/cup_bracket_plan.make_plan
        # 결과 + 그 해 챔스 참가팀 id)과 진행 상태({"pos": 다음 단계, "waiting": 한 라운드 늦게 들어올 팀}).
        # NULL이면 예전 방식(국군컵·업데이트 전에 시작된 대회).
        "ALTER TABLE cup_tournaments ADD COLUMN bracket_plan TEXT DEFAULT NULL",
        "ALTER TABLE cup_tournaments ADD COLUMN bracket_state TEXT DEFAULT NULL",
        # [2026-08 신설, 골 시상 시스템] awards에 골 이벤트 연결 + 표시용
        # 캐시(week/match_info) — goal_events와 조인 안 하고 상 목록 화면을
        # 바로 그리기 위한 캐시(league_season_standings와 같은 사전계산
        # 철학). goal_event_id는 골 관련 상(원더골 계열)에서만 채워지고,
        # 발롱도르/득점왕 등 기존 상들은 0으로 그대로 남는다.
        "ALTER TABLE awards ADD COLUMN goal_event_id INTEGER DEFAULT 0",
        "ALTER TABLE awards ADD COLUMN week INTEGER DEFAULT 0",
        "ALTER TABLE awards ADD COLUMN match_info TEXT DEFAULT ''",
        # [2026-08 신설, 시즌 성적 기반 이적시장 평가 15-2-A] 결장 사유별
        # 시즌 누적 카운터 3개 — 부상/징계/벤치를 하나로 뭉쳐 세던 것을
        # 분리한다. 각각 의미가 다르다(부상=가용성 리스크, 징계=규율
        # 리스크, 벤치=전력외 판정용). _simulate_match()에서 매 경기
        # 결장 사유 판정 시(이미 _suspended/benched/injured 세 플래그로
        # 구분돼 있음) 누적하고, 시즌 시작 시 0으로 초기화한다.
        "ALTER TABLE my_player ADD COLUMN season_injury_matches_missed INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_suspension_matches_missed INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_bench_matches_missed INTEGER DEFAULT 0",
        # [2026-08 신설, 신민용 리포트: "에이전트 창을 열 때마다 후보가
        # 바뀌는 게 비현실적이다 — 비시즌 갱신 전까지는 같은 후보가
        # 유지돼야 한다"] 에이전트 오퍼 풀을 JSON으로 저장해두고, 갱신
        # 시즌(agent_offer_season)이 현재 시즌과 같으면 저장된 풀을 그대로
        # 재사용한다. 입단을 나갔다 다시 들어와도(계약만료→FA→재입단) 같은
        # 시즌 안이면 동일한 풀이 유지되고, 비시즌(오프시즌) 전환 시점에만
        # 새로 생성한다.
        "ALTER TABLE my_player ADD COLUMN agent_offer_pool_json TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN agent_offer_season INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN agent_offer_year INTEGER DEFAULT 0",
        # [2026-08 신설] 선택한 에이전트의 전문 대륙 — 그 대륙 소속 팀
        # 오퍼/입단 판정에 소폭 보너스를 준다(agent_window._select에서
        # 함께 저장).
        "ALTER TABLE my_player ADD COLUMN agent_continent TEXT DEFAULT ''",
        # [2026-08 신설, 2단계: 판매 압박 지표 분리, 신민용+GPT 검토 확정]
        # sale_push_refused_count는 "이번 판매추진 사이클 내" 카운터라
        # 사이클이 끝나면 0으로 리셋된다 — 반면 club_sale_pressure는
        # 사이클을 넘나들며 누적되는 "구단이 이 선수를 계속 거부당한
        # 것에 대해 얼마나 인내심을 잃었는가" 장기 지표. 둘을 하나의
        # 변수에 욱여넣으면 사이클 종료 시 리셋할 때 장기 압박까지 같이
        # 날아가버리는 문제가 생기므로 분리한다.
        "ALTER TABLE my_player ADD COLUMN club_sale_pressure INTEGER DEFAULT 0",
        # [2026-08 신설, 3단계: 판매추진 전용 UI + 예약이적, 신민용+GPT
        # 검토 확정] 판매추진은 이제 "구단이 판매안을 만들어 플레이어에게
        # 승인 요청하는" 완전히 별도 거래 형태 — 기존 pending_offer_state
        # (OfferWindow 전용 스키마)를 재활용하지 않고 독립 필드로 관리.
        "ALTER TABLE my_player ADD COLUMN sale_push_proposal_json TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN sale_push_next_proposal_year INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN sale_push_next_proposal_week INTEGER DEFAULT 0",
        # 수락 시 즉시 이적하지 않고 "예약" 상태로 저장 — 다음 비시즌
        # 전환 시점(_end_of_season)에 실제 이적을 실행한다.
        "ALTER TABLE my_player ADD COLUMN pending_sale_transfer_json TEXT DEFAULT ''",
        # [2026-08 신설, 신민용 요청: "클럽월드컵 도중 소속이 바뀌면 오류날
        # 수 있다 — 입단/오퍟 수락도 시즌 시작 순간(상반기 4주차/하반기
        # 시작 주차)에 실제로 반영되게 하자"] pending_sale_transfer_json과
        # 완전히 동일한 "예약 이적" 패턴 — 오퍟/입단을 수락해도 join_team()을
        # 즉시 부르지 않고 여기에 저장해뒀다가, _advance_week가 다음
        # 시즌구간 시작 주차에 진입하는 순간 실행한다. 같은 필드를 덮어쓰는
        # 구조라 그 사이 더 좋은 오퍟를 새로 수락하면 자연히 "가장 마지막
        # 선택"으로 교체된다.
        "ALTER TABLE my_player ADD COLUMN pending_join_transfer_json TEXT DEFAULT ''",
        # [2026-08 신설, 옐로카드 시스템] 레드카드와 동일한 "대회별 결장
        # 카운터" 패턴을 슈퍼컵/월드컵예선에도 추가 — 지금까지 슈퍼컵은
        # cl_suspension을 챔스/유로파/컨퍼런스와 그대로 같이 썼고(참가팀이
        # 안 겹친다는 가정이 슈퍼컵엔 안 맞음), 월드컵예선은 intl_suspension을
        # 본선과 같이 써서 "예선 마지막 경기 퇴장이 본선 첫 경기 결장으로
        # 이어지는" 버그가 있었다 — 둘 다 분리.
        "ALTER TABLE my_player ADD COLUMN super_cup_suspension INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN wc_qual_suspension INTEGER DEFAULT 0",
        # [2026-09 신설] 국내 슈퍼컵 전용 출전정지 카운터 — cl_suspension을
        # 챔스/유로파/컨퍼런스가 같이 쓰다 슈퍼컵만 따로 뺀 것과 동일한
        # 이유(super_cup_suspension 위 주석 참고)로 처음부터 전용 필드.
        "ALTER TABLE my_player ADD COLUMN domestic_sc_suspension INTEGER DEFAULT 0",
        # 대회 그룹별 "시즌(또는 대회 사이클) 누적 경고" — 5장 도달 시
        # 위 결장 카운터 필드를 1로 세팅하고 0으로 리셋한다. 클럽 계열
        # (league/cup/europe/super_cup/cwc/po)은 매 시즌 리셋, 국가대표
        # 계열(wc_qual/intl)은 "대회 사이클 종료" 시점에 리셋한다(연도
        # 기준 리셋이 아님 — intl_engine.py의 예선→본선 전환 지점 참고).
        "ALTER TABLE my_player ADD COLUMN season_yellow_league INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_yellow_cup INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_yellow_europe INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_yellow_super_cup INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_yellow_cwc INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_yellow_wc_qual INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_yellow_intl INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN season_yellow_po INTEGER DEFAULT 0",
        # [2026-08 버그수정, 신민용 리포트: "팀 이력에 옐로카드가 갑자기
        # 0이 됐다(8월인데 시즌 리셋도 아닌데)"] 원인: season_yellow_*를
        # "이번 시즌 총 받은 옐로 수"(표시용)와 "5장 채우면 다음경기
        # 결장+0리셋"(징계 판정용 진행 카운터) 두 용도로 같이 썼다 —
        # 5장 채워서 정지가 걸리는 순간 표시값까지 같이 0으로 날아갔다.
        # season_yellow_*는 이제 "표시 전용"(카드 받을 때마다 계속
        # 누적, 시즌 끝날 때만 리셋)으로 남기고, 5장 문턱 판정은 아래
        # 별도 진행 카운터(yellow_susp_progress_*)로 분리한다 — 이
        # 필드만 5장 도달 시 0으로 리셋된다.
        "ALTER TABLE my_player ADD COLUMN yellow_susp_progress_league INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN yellow_susp_progress_cup INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN yellow_susp_progress_europe INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN yellow_susp_progress_super_cup INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN yellow_susp_progress_cwc INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN yellow_susp_progress_wc_qual INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN yellow_susp_progress_intl INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN yellow_susp_progress_po INTEGER DEFAULT 0",
        # 통산(커리어) 누적 — total_red_cards_all/total_red_cards_league와
        # 동일 패턴. 2차 옐로(경고누적 퇴장)도 여기엔 정상적으로 +1씩
        # 반영된다(시즌 누적 징계 카운터에만 안 얹을 뿐).
        "ALTER TABLE my_player ADD COLUMN total_yellow_all INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN total_yellow_league INTEGER DEFAULT 0",
        # [2026-08 신설, 부상 시스템 확장] 부상 부위를 이름 문자열에서 추측하지
        # 않고 실제로 저장한다 — injury_detail(부상명)/injury_type(등급)과
        # 별개 축. 값은 신체 실루엣 zone 키(예: 'l_knee', 'neck', 'r_hand')
        # 그대로 저장해 ui/player_panel.py가 그대로 갖다 쓸 수 있게 한다.
        "ALTER TABLE my_player ADD COLUMN injury_body_part TEXT DEFAULT ''",
        # [2026-08 신설, 부상 시스템 확장 2단계] 신체 부담(injury_load) —
        # 스트레스와 같은 원리(0~100)로 훈련/경기로 쌓이고 휴식으로
        # 줄어들지만, 스트레스보다 천천히 빠지는 별개의 장기 누적 축.
        # game_engine._process_training/_simulate_match 참고.
        "ALTER TABLE my_player ADD COLUMN injury_load INTEGER DEFAULT 0",
        # [2026-08 신설, 상반기/하반기 이적 기록 분리 기능] 이 이적이
        # 시즌 도중(하반기 시작 직전 겨울 이적시장)에 일어난 것인지,
        # 아니면 기존처럼 시즌 완전히 끝난 뒤(오프시즌) 일어난 것인지
        # 구분하는 플래그. get_ai_player_career_history가 이 값을 보고
        # "그 해 기록을 상반기/하반기 두 줄로 쪼갤지"를 판단한다.
        "ALTER TABLE ai_transfer_log ADD COLUMN is_mid_season INTEGER DEFAULT 0",
        # [2026-08 신설, 신민용 요청: "선수 검색 소속팀 대회 기록에 그 해
        # 주전/로테이션/대기/유망주였는지 연도별로 표시"] ai_player_
        # position_history는 이미 매 시즌 전환마다 팀별 로스터를 훑고
        # 있으므로(ai_lifecycle._snapshot_season_positions), 그 자리에서
        # 같이 계산해 이 컬럼에 남긴다(formation_logic.compute_squad_roles
        # 참고). 이 컬럼 신설 이전 과거 시즌은 당연히 빈 문자열 — 세계
        # 브라우저 쪽에서 "-"로 대체 표시한다.
        "ALTER TABLE ai_player_position_history ADD COLUMN role TEXT DEFAULT ''",
        # [2026-08 신설, 신민용 리포트: "중간 이적한 해에 상반기 팀(예:
        # 대전중구 독수리FC)에 역할(주전/로테이션 등)이 안 뜬다 — 뜨더라도
        # 하반기 팀이랑 똑같이 뜨는거 같던데, 실제로는 상반기 팀에서
        # 후보였다"] ai_transfer_log.player_position(이적 시점 스냅샷)과
        # 완전히 같은 패턴 — "이적 나가기 직전, 그 팀 로스터 기준" 역할을
        # 이적 순간에 한 번 계산해 같이 남긴다. world_browser.py의 반기
        # 표시(_half_season_league_entry)가 이 값을 쓰면, 상/하반기 두
        # 줄이 각자 그 시점 소속팀 기준으로 다른 역할을 보여줄 수 있다
        # (year 하나로만 찾는 ai_player_position_history.role은 그 해
        # "최종/하반기" 소속팀 스냅샷 하나뿐이라 상반기 팀엔 못 쓴다).
        "ALTER TABLE ai_transfer_log ADD COLUMN player_role TEXT DEFAULT ''",
        # [2026-09 신설, 위 ai_players.salary/on_loan_from_team_id와 같은 요청]
        # fee: 표시용으로만 쓰던 estimate_transfer_fee() 결과를 이제 실제로
        # 로그 행마다 저장한다(예전엔 즉석 계산 후 버려짐 — _estimate_ai_
        # transfer_fee_display 주석 참고). is_loan=1이면 임대 이적이고,
        # loan_return_year에 복귀 예정 연도가 들어간다(0이면 완전이적이라
        # 복귀 없음).
        "ALTER TABLE ai_transfer_log ADD COLUMN fee INTEGER DEFAULT 0",
        "ALTER TABLE ai_transfer_log ADD COLUMN is_loan INTEGER DEFAULT 0",
        "ALTER TABLE ai_transfer_log ADD COLUMN loan_return_year INTEGER DEFAULT 0",
        # [2026-09 신설] 위와 같은 이유로 5시즌 지나 archive로 옮겨간 오래된
        # 이적 기록도 임대 여부는 남아있어야 "세계 축구 기록실"에서 옛날
        # 임대 이력도 계속 표시할 수 있다(_prune_ai_transfer_log가 이관할 때
        # 같이 옮김).
        "ALTER TABLE ai_transfer_log_archive ADD COLUMN is_loan INTEGER DEFAULT 0",
        # [2026-09 버그수정, 신민용 리포트 "임대 기간이랑 실제 임대
        # 기간이랑 달라"를 고치던 중 헤드리스 검증에서 자체 발견]
        # loan_return_year는 바로 위 ai_transfer_log에만 추가되고 이
        # archive 짝이 빠져 있었다 — is_loan/salary/transfer_type/fee/
        # contract_end_year는 전부 위아래로 쌍을 이뤄 추가됐는데
        # loan_return_year만 짝 없이 혼자 추가된 것(반복되어온 "새 컬럼
        # 추가시 archive 짝 깜빡함" 패턴과 동일 유형). 이 상태에서
        # world_browser.get_ai_player_salary_history가 두 표를 UNION
        # ALL로 합쳐 loan_return_year까지 같이 읽게 되면, archive
        # 테이블엔 그 컬럼 자체가 없어 "5시즌 지나 이관된 로그가 하나라도
        # 있는 모든 선수"(임대 여부 무관)에서 SQL 자체가 에러난다 —
        # 실제 게임에 매우 큰 영향을 주는 회귀라 여기서 같이 막는다.
        "ALTER TABLE ai_transfer_log_archive ADD COLUMN loan_return_year INTEGER DEFAULT 0",
        # [2026-09 신설, 신민용 요청: "이적이면 연봉이 써지는거고... 4년
        # 계약이면 2000~2003년까진 같은 거니 2000년만 기록하면 되는거니"]
        # 연도별 스냅샷이 아니라(계약은 갱신/이적 시점에만 바뀌므로 그럴
        # 필요가 없음) 이적/은퇴대체영입/스카우팅/임대복귀/신인생성처럼
        # "그 시점에 새 연봉이 정해지는 이벤트"마다 그 값을 여기 같이
        # 남겨서, 특정 연도의 연봉은 "그 연도 이전 가장 최근 기록"으로
        # 재구성한다(팀 소속 재구성과 완전히 같은 원리).
        "ALTER TABLE ai_transfer_log ADD COLUMN salary INTEGER DEFAULT 0",
        "ALTER TABLE ai_transfer_log_archive ADD COLUMN salary INTEGER DEFAULT 0",
        # [2026-09 신설] 위 salary와 같은 이유 — archive로 넘어간 오래된
        # 기록도 "이적/임대/은퇴대체영입/명문팀스카우팅" 종류 문구가
        # 남아있어야 세계 축구 기록실에서 옛날 기록도 종류를 표시할 수
        # 있다.
        "ALTER TABLE ai_transfer_log_archive ADD COLUMN transfer_type TEXT DEFAULT ''",
        # [2026-09 신설] 위 salary/transfer_type과 같은 이유 — archive로
        # 넘어간 오래된 기록도 이적료가 남아있어야 세계 축구 기록실에서
        # 옛날 기록의 이적료도 표시할 수 있다.
        "ALTER TABLE ai_transfer_log_archive ADD COLUMN fee INTEGER DEFAULT 0",
        # [2026-09 신설, 신민용 요청: "계약을 언제부터 했냐가 아니라 몇년치
        # 했냐인건데... 기간이 늘어나면 연장 이런식으로"] 계약 "기간"(몇
        # 년짜리 계약)을 보여주려면 그 계약이 끝나는 해(contract_end_year)
        # 도 그 시점 로그에 같이 남아있어야 duration=contract_end_year-
        # 계약연도로 계산할 수 있다 — 지금까지는 ai_players.contract_end_
        # year(현재값 하나)만 있어서 과거 계약의 기간은 알 방법이 없었다.
        "ALTER TABLE ai_transfer_log ADD COLUMN contract_end_year INTEGER DEFAULT 0",
        "ALTER TABLE ai_transfer_log_archive ADD COLUMN contract_end_year INTEGER DEFAULT 0",
        # [2026-08 신설, 신민용+GPT 1차 구현 ④] "감독 개인 취향" —
        # manager_type(성향 유형)과는 별개로, 같은 유형이어도 감독마다
        # 이 선수를 보는 시선이 조금씩 달라지게 하는 5개 축. -1.0~+1.0,
        # 0에 가까울수록 평범한 취향. 선수 개인 성격이 아니라 "현재
        # 감독의 개인적 선호"이므로 join_team/_maybe_change_manager 등
        # manager_type을 새로 뽑는 시점마다 이 값도 같이 새로 뽑는다
        # (game_engine._roll_manager_preferences 참고) — 감독이 바뀌면
        # 이 선수에 대한 평가 기준 자체가 바뀌는 게 의도된 설계다.
        "ALTER TABLE my_player ADD COLUMN mgr_pref_youth REAL DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN mgr_pref_star REAL DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN mgr_pref_workrate REAL DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN mgr_pref_versatility REAL DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN mgr_pref_biggame REAL DEFAULT 0",
        # [2026-08 신설, 재계약 협상 밸런스 조정] 협상을 "시도"한(성공/실패
        # 무관) 시즌 번호를 저장 — negotiate_renewal()이 같은 시즌엔 재시도를
        # 막는 데 사용(시즌당 1회 제한). 0이면 아직 이번 세이브에서 한 번도
        # 협상하지 않은 상태(current_season은 1부터 시작하므로 항상 구분됨).
        "ALTER TABLE my_player ADD COLUMN renewal_negotiated_season INTEGER DEFAULT 0",
        # [2026-09 신설, 신민용 요청: "경기 전날 고강도 훈련을 하면 경기
        # 부상 확률을 높여줘"] 바로 전날에 무슨 훈련을 했는지 알아야
        # _simulate_match가 그 정보를 보고 경기 부상 확률에 반영할 수
        # 있는데, 지금까지는 그날그날 훈련 종류를 다음날까지 남겨두는
        # 값이 전혀 없었다 — 매 훈련(_process_training)이 끝날 때마다
        # 이번 훈련 종류로 갱신하고, 경기가 있는 날엔 그 경기 시뮬레이션
        # (_simulate_match)이 "어제 값"으로 그대로 읽은 뒤 다시 빈 값으로
        # 리셋한다(그날은 훈련이 아니라 경기였으므로).
        "ALTER TABLE my_player ADD COLUMN last_training_type TEXT DEFAULT ''",
        # [2026-08 버그수정, 신민용 리포트: "2006 월드컵 출전기록이 이상하게
        # 흩어진다 — 주전 골키퍼도 3연속 못 뛰고 2/3, 1/3, 0/3으로 갈린다"]
        # 원인: intl_engine._pick_intl_starters가 매 경기 'OVR-출전횟수×1.0'
        # 점수로 포지션별 선발을 처음부터 다시 뽑고 있었다 — AI 26인 풀은
        # (내 선수와 달리) 부상/출전정지 개념이 아예 없는데도 이미 뛴
        # 횟수만으로 페널티를 매겨, 같은 포지션 후보끼리 OVR이 2~3점만
        # 차이나도(백업 GK가 흔히 그렇다) 한두 경기 만에 순위가 뒤집혔다.
        # 그 결과 실제 대표팀이면 대회 내내 거의 고정인 주전(특히 GK)이
        # 게임에선 매 경기 바뀌며 출전 기록이 인위적으로 분산됐다.
        # 수정: 대회에서 처음 소집되는 시점에 포지션별 최적 11명을 딱
        # 한 번 뽑아 이 컬럼(starter=1)으로 고정하고, 이후 이 대회의 모든
        # 경기는 매번 다시 경쟁시키지 않고 이 표시를 그대로 따른다 —
        # 실제 대표팀처럼 대회 내내 같은 주전이 유지된다.
        "ALTER TABLE intl_squad ADD COLUMN starter INTEGER DEFAULT 0",
        # [2026-08 신설, 신민용 리포트: "팀도 주전 후보가 있는데 왜 안떠?"]
        # team_season_lineup은 원래 그 해 주전 11자리(slots_json)만 저장했다
        # — ai_lifecycle._snapshot_season_positions가 그 해 로스터 중 포메이션에
        # 못 들어간 나머지(후보)도 이제 이 컬럼에 함께 저장한다. CREATE TABLE
        # 쪽엔 이미 bench_json을 넣어뒀지만, 기존 세이브는 테이블이 이미 만들어져
        # 있어 CREATE TABLE IF NOT EXISTS가 컬럼을 추가해주지 않으므로 별도
        # 마이그레이션이 필요하다.
        "ALTER TABLE hist.team_season_lineup ADD COLUMN bench_json TEXT DEFAULT '[]'",
        # [2026-09 신설, 신민용 요청: "GK들은 골 어시보단 선방률 이런걸로
        # 표시해야 하잖아"] 이미 있는 클린시트(무실점 경기) 추정 로직
        # (game_engine._estimate_ai_clean_sheets)을 GK 대회별 요약에도
        # 같이 저장한다 — 실제 슈팅/선방 횟수를 시뮬레이션하진 않으므로
        # "선방률"이라는 정밀한 수치까지는 못 만들지만, 클린시트 수가
        # GK 성적을 보여주는 가장 가까운 기존 지표다.
        "ALTER TABLE hist.ai_player_season_stats_by_comp ADD COLUMN clean_sheets INTEGER DEFAULT 0",
        "ALTER TABLE hist.ai_player_season_stats ADD COLUMN clean_sheets INTEGER DEFAULT 0",
        # [2026-09 신설, 신민용 요청: "노화가 너무 후해 — 나이별 목표
        # OVR표를 만들고 그 목표까지 떨어지게 해줘"] 예전 노화(ai_lifecycle.
        # _age_and_progress)는 "나이 들수록 스탯 하락 '횟수'만 조금씩
        # 늘리는" 방식이라 목표치가 아예 없었다(실측: 28세95→40세 84~87,
        # 사용자 목표 72~76과 15점 이상 차이). 이제 "이 선수의 전성기(29세)
        # OVR 대비 나이별 목표 하락률"로 계산하려면 그 기준점(전성기 OVR)이
        # 있어야 한다 — 매 시즌 현재값 기준으로 누적 계산하면 반올림 오차가
        # 누적되고 팀 이적 등으로 기준이 흔들릴 수 있어서, 노화 시작 시점의
        # OVR을 이 컬럼에 한 번 고정해두고 그 이후 모든 나이의 목표 OVR을
        # 항상 이 값 기준으로 계산한다(ai_lifecycle._AGING_DECLINE_SCHEDULE
        # 참고).
        "ALTER TABLE ai_players ADD COLUMN peak_ovr INTEGER DEFAULT 0",
        # [2026-10 신설, 신민용 리포트: "은퇴 목록 OVR이 100 넘게 뜬다 — 이 선수 최대치는
        # 97인데"] peak_ovr은 이름과 달리 "실제로 찍은 최고 OVR"이 아니라 노화 곡선의
        # 기준점이다 — 시드 생성 때 목표치로 미리 심어두거나(101까지 나옴), 국대
        # 브레이크아웃·편집으로 30세+ 선수의 목표치(현재 OVR보다 높음)가 들어간다.
        # 은퇴 목록의 "최고 OVR"은 경력표(hist.ai_player_ovr_history)와 같은 기준이어야
        # 하므로 매 시즌 OVR 기록 시점에 실제 OVR의 최댓값을 이 컬럼에 따로 쌓는다.
        "ALTER TABLE ai_players ADD COLUMN best_ovr INTEGER DEFAULT 0",
        # [2026-09 신설, 신민용 요청: "국가대표에도 평점이랑 골 어시 이런걸
        # 넣고 싶어"] intl_squad는 지금까지 appearances(출전 횟수)만
        # 있었다 — 클럽 시즌기록(hist.ai_player_season_stats)과 같은
        # 방식(game_engine._estimate_ai_season/_estimate_ai_clean_sheets로
        # 즉석 추정, 실제 개별경기 시뮬레이션은 안 함)으로 대회별 평점/
        # 골/어시/클린시트도 저장한다(ai_lifecycle._snapshot_intl_season_
        # ratings 참고, run_ai_offseason에서 매 시즌 호출).
        "ALTER TABLE intl_squad ADD COLUMN rating REAL DEFAULT 0",
        "ALTER TABLE intl_squad ADD COLUMN goals INTEGER DEFAULT 0",
        "ALTER TABLE intl_squad ADD COLUMN assists INTEGER DEFAULT 0",
        "ALTER TABLE intl_squad ADD COLUMN clean_sheets INTEGER DEFAULT 0",
        # [2026-09 신설, 신민용 요청: "클린시트 말고 선방:14 실점:1
        # 선방률:93.5% 이런식으로 떠야한다"] game_engine._estimate_ai_gk_
        # saves로 GK의 선방/실점을 추정해 저장한다(선방률은 표시 시점에
        # saves/(saves+goals_conceded)로 계산 — 저장된 값끼리 항상 정확히
        # 맞물리게). 클럽 시즌기록 2종+국가대표(intl_squad) 전부 동일.
        "ALTER TABLE hist.ai_player_season_stats ADD COLUMN saves INTEGER DEFAULT 0",
        # [2026-11-16 신설, 신민용 확정] 선발 수 **추정치**(출전 수 × 역할별 선발 비율) — 경기마다 기록한 값이 아니다.
        # 내 선수 실측 선발 수(my_player.season_league_starts)와 출처를 구분하려고 이름에 _est를 붙인다.
        "ALTER TABLE hist.ai_player_season_stats ADD COLUMN starts_est INTEGER DEFAULT NULL",
        "ALTER TABLE hist.ai_player_season_stats ADD COLUMN goals_conceded INTEGER DEFAULT 0",
        "ALTER TABLE hist.ai_player_season_stats_by_comp ADD COLUMN saves INTEGER DEFAULT 0",
        "ALTER TABLE hist.ai_player_season_stats_by_comp ADD COLUMN goals_conceded INTEGER DEFAULT 0",
        "ALTER TABLE intl_squad ADD COLUMN saves INTEGER DEFAULT 0",
        "ALTER TABLE intl_squad ADD COLUMN goals_conceded INTEGER DEFAULT 0",
        # [2026-09 신설, 신민용 요청: "국제대회 클럽 대항전 리그전도 만들라고
        # 했잖아"] season_individual_awards가 처음엔 발롱도르/푸스카스만
        # 담을 계획이라 이 컬럼이 없었다 — 이제 클럽 대항전/국제대회(그리고
        # 곧 리그전) 개인상도 같은 표에 같이 저장하면서, "이 행이 세계상/
        # 클럽대항전/국제대회/리그전 중 어디 카테고리인지"를 구분할 값이
        # 필요해졌다. 기존 값은 전부 발롱도르/푸스카스였으므로 기본값
        # 'world'로 채우면 과거 저장분도 그대로 맞는다.
        "ALTER TABLE hist.season_individual_awards ADD COLUMN category TEXT DEFAULT 'world'",
        # [2026-09 신설, 신민용 리포트: "팀은 안 떠, 국적 칸도 따로 만들고
        # 상 종류/대회명별 필터도 있어야 한다"] 예전엔 "선수 검색"과 완전히
        # 같은 화면(get_ai_player_detail)을 매번 다시 조회해서 팀명/국적을
        # 채웠는데, 그 조회가 "지금 이 순간의 소속팀"이라 이후 이적하면
        # 수상 당시 팀과 달라지고(세계기록실 취지에 안 맞음), 무소속으로
        # 잠깐 걸치는 시점이면 통째로 빈 문자열이 될 수 있었다 — 저장
        # 시점에 팀명/국적/국기를 스냅샷으로 같이 남겨서 이후 무슨 일이
        # 있어도 항상 채워져 있게 한다(단, 표시 "이름"은 여전히 그때그때
        # 최신 커스텀이름을 즉석 조회 — 이름은 스냅샷하면 안 된다, 사용자가
        # 나중에 이름을 바꾸면 과거 수상 기록에도 바로 반영돼야 하므로).
        # award_kind(부문: MVP/득점왕/도움왕/베스트11/영플레이어/올해의
        # 수비수/구단 올해의 선수/발롱도르/FIFA 푸스카스상)와 competition
        # (대회/리그명, 세계상은 NULL)은 UI 필터(대회명별/부문별)가 문자열
        # 파싱 없이 바로 쓸 수 있도록 award_type과 별개로 분리 저장한다.
        "ALTER TABLE hist.season_individual_awards ADD COLUMN team_name TEXT",
        "ALTER TABLE hist.season_individual_awards ADD COLUMN nationality TEXT",
        "ALTER TABLE hist.season_individual_awards ADD COLUMN nat_flag TEXT",
        "ALTER TABLE hist.season_individual_awards ADD COLUMN award_kind TEXT",
        "ALTER TABLE hist.season_individual_awards ADD COLUMN competition TEXT",
        # [2026-09 신설, 신민용 요청: "리그 필터는 대회/부문이 아니라 국가|
        # 몇부|부문으로, 골/도움도 따로 표시해야 한다"] 리그전 전용 필터축
        # (국가/부)과, 순수 생산력 수치(골/도움을 합산값 하나로만 남기지
        # 않고 각각)를 별도 컬럼으로 저장한다 — league_country/league_tier는
        # category='league'가 아닌 행에서는 항상 NULL.
        "ALTER TABLE hist.season_individual_awards ADD COLUMN league_country TEXT",
        "ALTER TABLE hist.season_individual_awards ADD COLUMN league_tier INTEGER",
        "ALTER TABLE hist.season_individual_awards ADD COLUMN stat_goals INTEGER",
        "ALTER TABLE hist.season_individual_awards ADD COLUMN stat_assists INTEGER",
        # [2026-09 신설, 신민용 요청: "키퍼는 선방 실점 이렇게 해서 보내고"]
        # 골든글러브(GK 최다 클린시트) 등 키퍼 전용 개인상 표시용.
        "ALTER TABLE hist.season_individual_awards ADD COLUMN stat_saves INTEGER",
        "ALTER TABLE hist.season_individual_awards ADD COLUMN stat_goals_conceded INTEGER",
        # [2026-09 신설, 신민용 리포트: "아시아 슈퍼컵 올해의 수비수 + ACL
        # 베스트11 + 킹컵 베스트11 정도로 발롱도르 30위에 드는 건 이상하다"]
        # 기존 score_trophy 한 칸에 (클럽 트로피 + 국가대표 성과 + 개인상
        # 가산점) 세 가지가 합쳐져 있어서, 화면만 보고는 어느 쪽이 점수를
        # 부풀렸는지 가릴 수 없었다. 원인을 추측하지 않고 숫자로 보려면
        # 분해가 필요하다.
        #
        # score_trophy(기존 컬럼)는 값과 의미를 그대로 보존한다 — 과거
        # 시즌 행과 기존 조회 코드가 하나도 안 깨진다. 아래 세 컬럼은
        # 신규 시즌부터만 채워지고 과거 시즌은 NULL로 남는다.
        # 신규 시즌 불변식: score_trophy = team + national + individual
        # (반올림 오차 ±0.01 이내. 상한(_TROPHY_SCORE_CAP)에 걸린 경우
        #  세 성분을 비례 축소해 이 항등식을 유지한다.)
        "ALTER TABLE hist.season_individual_awards ADD COLUMN team_trophy REAL",
        "ALTER TABLE hist.season_individual_awards ADD COLUMN national_trophy REAL",
        "ALTER TABLE hist.season_individual_awards ADD COLUMN individual_trophy REAL",
        # [2026-10 신설, 신민용 확정: 베스트 11 가변 포메이션] 베스트 11 행의 포메이션(예 "4-4-2")과
        # 그 선수가 선 자리(예 "LM"). 예전 세이브의 베스트 11·다른 상은 NULL — 화면은 NULL이면
        # 예전처럼 4-3-3에 배치한다.
        "ALTER TABLE hist.season_individual_awards ADD COLUMN xi_formation TEXT",
        "ALTER TABLE hist.season_individual_awards ADD COLUMN xi_slot TEXT",
        # [2026-09 신설, 신민용 리포트: "OVR 한도에 사용자가 변경한 경우는
        # 예외처리 했나?"] "쉬움 난이도 — 한계 스탯(OVR) 조정" 창(ui/
        # formation_widget.py.open_ovr_edit_dialog)으로 사용자가 직접
        # 조정한 선수는, 그 뒤 ai_lifecycle._enforce_intl_breakout_caps
        # (등급별 90+ 인원 상한 강제)나 database._apply_intl_breakout
        # (반대로 낮은 확률로 자동 승격)이 손대면 안 된다 — 사용자가 명시
        # 조정한 값을 시스템이 조용히 되돌리거나 덮어쓰면 "내가 바꿨는데
        # 왜 원래대로 돌아갔지" 하는 혼란만 준다. 이 컬럼이 1이면 두
        # 자동 장치 다 그 선수를 건너뛴다 — rescale_ai_player_to_target_
        # ovr(player_id, target_ovr, conn=None, user_initiated=False)가
        # user_initiated=True로 불릴 때만 여기에 1을 찍는다(그 함수를
        # 자동 장치들도 재사용하므로, 인자로 명시적으로 구분).
        "ALTER TABLE ai_players ADD COLUMN ovr_user_locked INTEGER DEFAULT 0",
        # [2026-10 신설, 신민용 확정] 쉬움 모드 편집 "직전" OVR — 처음 편집할 때 한 번만 저장하고
        # 다시 편집해도 덮어쓰지 않는다(70 → 100 → 95 → 80이어도 70). 나라별 90+/95+ 자리
        # 계산은 편집한 선수를 min(이 값, 현재 OVR)으로 센다 — CAP_COUNT_OVR_SQL 참고.
        # NULL + ovr_user_locked=1(이 컬럼 생기기 전에 편집된 기존 세이브)은 원래 값을 알 수
        # 없으므로 자리 계산에서 제외(0으로 셈).
        "ALTER TABLE ai_players ADD COLUMN edited_original_ovr INTEGER",
        # [2026-09 신설, 위 compute_ai_growth_cap/roll_potential_ovr 정의부
        # 주석 참고] AI 선수 개인별 "전성기 도달 가능 상한". 0이면 아직
        # 배정 전(구버전 세이브)이라는 뜻 — 아래 백필 UPDATE와
        # ai_lifecycle._age_and_progress(potential_ovr<=0이면 team_cap을
        # 그대로 쓰는 하위호환 분기)가 이 상태를 처리한다.
        "ALTER TABLE ai_players ADD COLUMN potential_ovr INTEGER DEFAULT 0",
        # [2026-09 신설, 신민용 리포트: "외국인 용병 쿼터 초과시 국적을
        # 강제로 자국으로 바꾸는 로직(_enforce_foreign_quota_worldwide/
        # _enforce_foreign_quota_on_join)이 국가대표 선발에도 영향을 줘서
        # 독일 대표팀에 스페인 선수가 나온다"] 저 두 함수는 "선수를 지우지
        # 않고 국적만 자국으로 전환"해 클럽 쿼터를 맞추는데, 국가대표
        # 선발(get_country_squad_players 등)이 그 결과(nationality)를
        # 그대로 믿다 보니 클럽 쿼터용 편법 전환이 국대 자격까지 오염시켰다.
        # 선수 생성 시점(4개 경로: 월드시드+은퇴대체+보충2곳)에 한 번만
        # 정해지고 이후 절대 안 바뀌는 "진짜 국적"을 이 컬럼에 따로
        # 보존한다 — nationality는 클럽 쿼터 전환용으로 계속 바뀔 수 있지만,
        # 국가대표 선발/평균OVR 계산은 이제 true_nationality만 본다.
        "ALTER TABLE ai_players ADD COLUMN true_nationality TEXT DEFAULT ''",
        # [2026-09 신설, 신민용 리포트: "국적이랑 나가는 국가랑 다를 때가
        # 있어 — 아르헨티나 사람이 가나(콩고)로 나간다"] true_nationality
        # 도입(위)은 국가대표 선발만 진짜 국적으로 옮긴 땜질이었고, 화면·
        # 기록·발롱도르 국가 가산점 등 나머지 전부는 여전히 쿼터 전환으로
        # 덮어써진 nationality를 봤다 — 그래서 "국적: 🇦🇷 아르헨티나"로
        # 뜨는 선수가 콩고 민주 공화국 대표로 출전하는 모순이 생겼다.
        # 구조 자체를 뒤집는다: nationality는 이제 "절대 안 바뀌는 진짜
        # 국적"(= true_nationality와 항상 같은 값)이고, 클럽 외국인 쿼터를
        # 맞추기 위한 "이 나라 리그에선 자국 선수로 등록" 표시는 이
        # 컬럼(나라 이름, 기본 '')에 따로 둔다. 쿼터 외국인 판정은
        # is_quota_foreign(nationality, quota_local_country, 리그 나라) —
        # 다른 나라로 이적하면 그 나라 기준으론 자연히 다시 외국인이고,
        # 원래 등록된 나라로 돌아오면 다시 자국 선수 취급이다(플래그를
        # 이적마다 지웠다 켰다 할 필요가 없다).
        "ALTER TABLE ai_players ADD COLUMN quota_local_country TEXT DEFAULT ''",
        "CREATE INDEX IF NOT EXISTS hist.idx_sia_league_country ON season_individual_awards(category, year, league_country, league_tier)",
        "CREATE INDEX IF NOT EXISTS hist.idx_sia_category_year ON season_individual_awards(category, year)",
        # [2026-09 신설, 신민용 요청: "국가대표 출전 기록에 대회/국가/출전/
        # 결과/성적만 뜨는데 여기에 이 당시 얘 포지션이 뭐였는지도 표시해야
        # 해 — 국대에서 뛰는 포지션이 있잖아"] intl_squad는 지금까지 그
        # 선수가 이 대회 26인에 뽑혔었다는 사실과 출전 횟수만 담고 있어서,
        # 화면에 포지션을 보여주려면 매번 ai_players.position(선수의 "지금"
        # 포지션 — 커리어 내내 CM→CAM→CF처럼 바뀔 수 있음)을 다시 조회할
        # 수밖에 없었다 — 그러면 2010년 당시 CM으로 뛰었던 대표팀 기록이,
        # 지금 그 선수가 CF로 바뀌었다는 이유로 "2010년에도 CF였다"처럼
        # 잘못 보였을 것이다. 26인이 이번 대회에서 "처음" 확정되는 시점
        # (get_or_create_intl_squad)에 그때의 ap.position을 그대로 스냅샷
        # 찍어 저장해둔다 — 선수 커리어가 이후 어떻게 바뀌든 이 대회 기록의
        # 포지션은 그때 그대로 남는다.
        "ALTER TABLE intl_squad ADD COLUMN position TEXT DEFAULT ''",
        # [2026-09 신설, 신민용 리포트: "선수 검색에 뜨는 국가대표 출전
        # 포지션이 무조건 주포로 뜬다 — 국가 검색 대회 포메이션에선 LW에
        # 있는데 선수 검색에선 CM으로 뜬다"] 바로 위 position 컬럼은 26인이
        # 확정되던 시점의 ap.position(= 그 선수의 "주포지션") 스냅샷이라,
        # "대표팀에서 실제로 어느 자리를 맡았는가"와는 다른 값이다(주포 CM인
        # 선수가 대표팀에선 LW로 뛰는 건 흔하다). 주전 11명이 확정되는
        # 시점(intl_engine._pick_intl_starters)에 그 선수가 배정된 포메이션
        # 슬롯을 여기 따로 남긴다 — 벤치는 배정 자체가 없으므로 빈 값이고,
        # 그 경우 화면은 예전처럼 position(주포) 스냅샷으로 폴백한다.
        # [2026-09 신설, 신민용 확정: "주발을 설계해둘려고 — 이 주발에 따라
        # 월드컵이나 팀에서 포지션 배정될 때 되는거야"] 선수 주발.
        # '왼발'/'오른발'/'양발' 중 하나. 빈 문자열은 아직 배정되지 않은
        # 상태로, 구세이브 호환을 위해 이 경우 주발 관련 보정을 전부 0으로
        # 처리한다(constants.FOOT_* / formation_logic 참고).
        # salary와 달리 시간이 지나도 변하지 않는 값이라 시즌 스냅샷
        # 테이블(team_season_lineup 등)에 따로 보존하지 않는다.
        # ai_players_seed는 아래 컬럼 동기화 루프가 자동으로 따라온다.
        "ALTER TABLE ai_players ADD COLUMN foot TEXT DEFAULT ''",
        # [2026-12 신설, 신민용 확정 — 국대 브레이크아웃 B+C안 정원 (가)] 잠재력만 받은 브레이크아웃 수혜 연도
        # (0 = 수혜 없음). 정원 예약은 이 표시가 있는 선수만 — 자연 고잠재 유망주는 예약하지 않는다
        # (10시즌 검증 1시즌차 실측: 잠재력 기준으로 세면 B~F 거의 전 나라가 정원이 이미 차서 발동 0건).
        # 기존 세이브는 0으로 열린다(= 예전 세이브엔 잠재력 예약자가 없음).
        "ALTER TABLE ai_players ADD COLUMN intl_breakout_year INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN foot TEXT DEFAULT ''",
        # [2026-10 신설, 신민용 확정] 임대 후 완전 이적(내 선수) — 임대처 제안
        # (수락/거절 대기), 수락해 둔 예약(시즌 종료 때 실행), 그 시즌에 이미
        # 판정했는지(시즌당 1회). 판매추진(sale_push_*)과 같은 독립 필드 패턴.
        "ALTER TABLE my_player ADD COLUMN loan_buy_proposal_json TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN pending_loan_buy_json TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN loan_buy_checked_year INTEGER DEFAULT 0",
        # [2026-10 신설, 신민용 확정] 내 선수 임대(my_loan.py) — 6개월 단위 복귀(반기 1=29주,
        # 2=시즌 끝, 0=기존 임대), 새 임대 표식(합류 시점·임대처), 구단 임대 제안·임대 희망·
        # 임대 예약(JSON), 같은 두 구단 누적 기간 기록, 정리 목적 거부 보정, 임대 불만
        # (기존 transfer_rejection_count와 별개), 구단 추진 판정 중복 방지 키.
        "ALTER TABLE my_player ADD COLUMN loan_end_half INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN loan_start_year INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN loan_start_week INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN loan_start_tid INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN club_loan_proposal_json TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN loan_wish_json TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN pending_loan_json TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN loan_history_json TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN loan_refused_year INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN loan_refused_tid INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN loan_wish_denied_season INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN loan_wish_denial_streak INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN loan_frustration_year INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN club_loan_push_last INTEGER DEFAULT 0",
        # [2026-12-22 버그수정] 22주에 정한 겨울 임대 후보의 연도(my_loan._club_push_check, MY_LOAN_TWO_STEP) — 이 칸이 없어
        # 22주 기록이 오류로 끝나고, 25주 재평가는 후보가 없다고 보고 늘 그냥 지나가 상반기 임대 추진이 한 번도 안 됐다.
        "ALTER TABLE my_player ADD COLUMN club_loan_candidate INTEGER DEFAULT 0",
        # [2026-10 신설, 신민용 확정] 임대추진 ON/OFF 토글(판매추진 토글과 같은 "알림만 숨김"
        # 방식) — OFF면 구단 임대 제안은 그대로 만들어지되 창 없이 자동 거부된다.
        "ALTER TABLE my_player ADD COLUMN allow_club_loan_push INTEGER DEFAULT 1",
        # [2026-10 신설, 신민용 확정 — 육성 판정 ③] 이번 시즌 리그 선발 출전 수(교체 출전 제외).
        # 육성 판정의 선발 비율 = 리그 선발 경기 수 ÷ 그 기간 팀 리그 경기 수. 시즌·이적 때 0.
        "ALTER TABLE my_player ADD COLUMN season_league_starts INTEGER DEFAULT 0",
        # [2026-11 신설, 신민용 요청: "커리어 팀 이력·전체 이력 출전을 25/30(선발 22)로"] 선발 출전 수.
        # career_entries.league_starts = 그 재직 기간 리그 선발 수(season_league_starts 스냅샷).
        # {대회}_matches.my_started = 그 경기에 선발로 나갔으면 1, 교체 출전·결장이면 0.
        # DEFAULT 없음(NULL) — 이 컬럼이 생기기 전 기록은 "선발 수를 모름"이라 화면에서 선발 표기를 뺀다.
        "ALTER TABLE career_entries ADD COLUMN league_starts INTEGER",
        # [2026-12-22 권역 리그] 미국 1부 등에서 뛴 줄의 팀 순위 글자("동부 7위/15팀"). team_rank(전체 순위)는 판정용으로 그대로.
        "ALTER TABLE career_entries ADD COLUMN rank_label TEXT DEFAULT ''",
        "ALTER TABLE cup_matches ADD COLUMN my_started INTEGER",
        "ALTER TABLE cl_matches ADD COLUMN my_started INTEGER",
        "ALTER TABLE el_matches ADD COLUMN my_started INTEGER",
        "ALTER TABLE ecl_matches ADD COLUMN my_started INTEGER",
        "ALTER TABLE sc_matches ADD COLUMN my_started INTEGER",
        "ALTER TABLE cwc_matches ADD COLUMN my_started INTEGER",
        "ALTER TABLE po_matches ADD COLUMN my_started INTEGER",
        "ALTER TABLE intl_matches ADD COLUMN my_started INTEGER",
        # [2026-10 신설, 신민용 확정 — D(나)] 임대 직전 원 소속팀 감독 관계(−1 = 저장 안 됨,
        # 기존 세이브·옛 임대). 29주 복귀·시즌 끝 복귀 때 이 값으로 복원한다.
        "ALTER TABLE my_player ADD COLUMN loan_parent_relation INTEGER DEFAULT -1",
        # [2026-11-21 버그수정] 구단 매각 의향 기록(game_engine._club_sale_intent — 이적 요청 재평가·고가 매각 검토 창).
        # 2026-11-20 기능에서 읽고 쓰기만 하고 컬럼을 안 만들어서, 이적 요청·고가 매각 기록 저장 때 "no such column"으로 죽었다.
        "ALTER TABLE my_player ADD COLUMN club_sale_intent_json TEXT DEFAULT ''",
        # [2026-12-04 신설, 신민용 확정 ③] 내 선수 가상 유스(U-15/U-18/U-21) 소속 — my_youth.py 머리 주석 참고.
        "ALTER TABLE my_player ADD COLUMN vy_team_id INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN vy_stage TEXT DEFAULT ''",
        "ALTER TABLE my_player ADD COLUMN vy_since_year INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN vy_stage_since_year INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN vy_tenure REAL DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN vy_aff_ok INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN vy_wait_parent INTEGER DEFAULT 0",
        "ALTER TABLE my_player ADD COLUMN vy_wait_year INTEGER DEFAULT 0",
        # [2026-12-21 신설, 신민용 요청: 플레이어 이름 변경] 처음 바꾸기 전 이름 — 이름을 열쇠로 쓰는 난수(오퍼·유스 관심
        # ·매각 추진·유스 재능 추정)가 이름을 바꿔도 그대로이게(game_engine.rng_name). 비어 있으면 지금 이름을 쓴다.
        "ALTER TABLE my_player ADD COLUMN seed_name TEXT DEFAULT ''",
        "ALTER TABLE intl_squad ADD COLUMN slot TEXT DEFAULT ''",
        # [2026-09 신설 — 감독 시스템 ③단계] 구단 목표를 팀에 저장한다.
        # 여태 my_player.club_ambition 한 칸뿐이라 "내 팀의 목표"만 존재했고,
        # AI 팀은 목표가 없어서 경질 판정의 기준을 세울 수 없었다(같은 10위도
        # 우승이 목표면 경질감, 잔류가 목표면 대성공이다). 매 시즌 전환 때
        # ai_lifecycle._manager_turnover가 리그 순위로 다시 계산해 채운다.
        "ALTER TABLE teams ADD COLUMN club_ambition TEXT DEFAULT ''",
        # ── [2026-09 신설 — 감독 시스템 ③-b] 감독 직업 시장 ──────────
        # 신민용 확정: "경질은 감독 이동의 한 종류일 뿐이어야 해." ③까지는
        # 이동 사유가 경질 하나뿐이라 감독이 계속 잘리기만 하고 아무도
        # 다른 팀으로 못 갔다(실측: 6시즌 뒤 13,320명 전원이 재임 이력 1건,
        # 즉 두 번째 팀을 맡은 감독이 0명). 계약·상태·경력을 갖춰서
        # 계약 종료 / 경질 / 자발적 이직 / 재계약 네 갈래로 나눈다.
        #
        #   contract_until : 계약 만료 연도. 이 해가 지나면 재계약 협상.
        #   status         : 'club'(재직) / 'free'(무직) / 'retired'(은퇴).
        #                    대표팀 감독을 넣을 때 'nation'이 여기 붙는다.
        #   jobless_since  : 무직이 된 연도 — 장기 실직 은퇴 판정에 쓴다.
        #   career_best_level : 지금까지 맡아본 자리 중 가장 높은 직장
        #                    수준(0~100). "실적 점수"가 아니라 **경력**이다 —
        #                    우승/승률 기반 명성 시스템은 ③-c로 미뤘다
        #                    (신민용 확정: "감독 실적 시스템은 일단 뒤로").
        #   clubs_managed  : 거쳐간 팀 수. 경력의 폭을 나타낸다.
        "ALTER TABLE managers ADD COLUMN contract_until INTEGER DEFAULT 0",
        "ALTER TABLE managers ADD COLUMN status TEXT DEFAULT 'club'",
        "ALTER TABLE managers ADD COLUMN jobless_since INTEGER DEFAULT NULL",
        "ALTER TABLE managers ADD COLUMN career_best_level REAL DEFAULT 0",
        "ALTER TABLE managers ADD COLUMN clubs_managed INTEGER DEFAULT 0",
        # [2026-10 신설, 신민용 요청: "은퇴한 감독은 나이 동결 — 이러다 100살 넘는 사람도
        # 나온다"] 은퇴한 시즌. 나이는 출생연도로 계산하므로(year − birth_year) 은퇴 감독은
        # min(그 해, retired_year) 기준으로 센다(world_browser._manager_age). 기존 세이브의
        # 은퇴 감독은 아래 백필로 마지막 지휘/무직 연도에서 채운다.
        "ALTER TABLE managers ADD COLUMN retired_year INTEGER DEFAULT NULL",
        # [2026-10 신설 — 감독 모드 대비 최소 조치] 1 = 사용자(플레이어) 감독. AI 감독
        # 시장·대표팀 후보·포메이션 재검토가 이 감독/팀을 건드리지 않는다(team_plan.py).
        # 지금은 모든 행이 0이라 어떤 로직도 달라지지 않는다.
        "ALTER TABLE managers ADD COLUMN is_user INTEGER DEFAULT 0",
        # 이탈 사유 — 커리어 화면에서 "경질/계약 만료/이적"을 구분해 보여줄
        # 수 있어야 감독 커리어가 이야기가 된다.
        "ALTER TABLE team_managers ADD COLUMN end_reason TEXT DEFAULT ''",
        # [대표팀 확장 훅] 지금은 전부 'club'이다. 대표팀 감독을 넣을 때
        # job_kind='nation' + country_id로 같은 표를 그대로 쓰면 되므로,
        # 그때 마이그레이션을 다시 돌릴 필요가 없다(신민용 확정: "처음부터
        # 클럽/대표팀 감독을 모두 포함하는 감독 직업 시장의 기반으로 설계").
        "ALTER TABLE team_managers ADD COLUMN job_kind TEXT DEFAULT 'club'",
        "ALTER TABLE team_managers ADD COLUMN country_id INTEGER DEFAULT NULL",
        # [2026-10] 대표팀 재임 계약 기록(_NAT_MGR_COLS와 같은 정의 — 새 표는 CREATE로,
        # 기존 세이브는 이 ALTER로). 클럽 쪽은 manager_rep_migrations가 붙인다.
        "ALTER TABLE national_team_managers ADD COLUMN contract_log TEXT DEFAULT ''",
        # [2026-10 감독 연봉] 재임별 연봉 기록(manager_salary.py) — 클럽 쪽은 _TENURE_RESULT_COLS로 붙는다.
        "ALTER TABLE national_team_managers ADD COLUMN salary_log TEXT DEFAULT ''",
        # [2026-10 버그수정, 신민용 리포트: "선수 검색에서 내 선수(GK) 리그 기록이 선방0 실점0으로
        # 뜨고, 골든글러브 같은 개인상 표에도 선방·실점이 0으로 찍힌다"] 내 선수 시즌 요약에 GK 기록
        # 컬럼이 아예 없었다. NULL = 기록 없음(이 컬럼 생기기 전 시즌 — 아래 백필이 채운다).
        "ALTER TABLE my_player_season_stats ADD COLUMN saves INTEGER",
        "ALTER TABLE my_player_season_stats ADD COLUMN goals_conceded INTEGER",
        "ALTER TABLE my_player_season_stats ADD COLUMN clean_sheets INTEGER",
    # [2026-09 신설 — ③-c] 감독 실적/명성. 정의는 파일 상단
    # _MANAGER_REP_COLS / _TENURE_RESULT_COLS 한 곳에만 있다.
    ] + manager_rep_migrations() + [
    # [2026-09 신설] 연장 스코어 컬럼 10개 테이블 × 3컬럼. 위 CREATE TABLE들과
    # 같은 정의(_ET_SCORE_COLS)에서 생성되므로 손으로 적은 ALTER와 달리
    # "CREATE엔 넣었는데 ALTER엔 안 넣었다"가 구조적으로 불가능하다 —
    # 파일 상단 주석 참고. lower_cup_matches도 이 목록에 포함된다(CREATE만
    # competition/lower_cup_engine.py에 있고, 그 표는 이 루프보다 먼저
    # init_lower_cup_tables로 만들어져 있어 ALTER가 정상 적용된다).
    # [2026-10 신설] 병역 시스템 컬럼(ai_players 6개 + my_player 8개). 정의는
    # military_service.MILITARY_*_COLS 한 곳에만 있다.
    # [2026-10 신설] U-23 올림픽 표·컬럼(competition/olympics.py) — OLYMPICS_ENABLED가 꺼져 있으면
    # 빈 목록이라 스키마가 하나도 안 바뀐다.
    # [2026-12 신설] 수석코치 1단계 — 코치 능력(감독 능력과 독립). 감독 행은 전부 0으로 남는다.
    "ALTER TABLE managers ADD COLUMN assistant_ability INTEGER DEFAULT 0",
    "ALTER TABLE team_assistants ADD COLUMN under_manager_id INTEGER DEFAULT NULL",
    # [2026-12 D안] 시작 세계에 배치한 비선출 수석 표시(1) — 자리를 잃으면 수석 재취업 후보에서 빠진다.
    "ALTER TABLE managers ADD COLUMN asst_seed INTEGER DEFAULT 0",
    # [2026-12-18 유스 감독 1단계] 시작 세계에 배치한 비선출 유스 감독 표시(1) — 무직이 되면 재취업 후보에서 빠진다.
    "ALTER TABLE managers ADD COLUMN youth_seed INTEGER DEFAULT 0",
    ] + et_score_migrations() + two_leg_migrations() + military_migrations() + _oly_migrations() + _card_rule_migrations() + _real_stats_migrations() + _club_goal_migrations() + _nat_eval_migrations():
        # [정리] bare except → sqlite3.OperationalError로 좁힘.
        # (ALTER TABLE 재실행 시 "duplicate column" 등 예상된 실패만 무시하고,
        #  그 외 진짜 버그로 인한 예외는 숨기지 않는다. 동작은 기존과 동일.)
        try: c.execute(migration)
        except sqlite3.OperationalError: pass
    # [2026-10 이적생 기록 분리] 실측 표에 팀 칸 추가(예전 모양이면 행 보존한 채 옮김, 멱등)
    try:
        from match_sim import real_stats as _rs_up
        _rs_up.upgrade(conn)
    except Exception as _e_up:
        print(f"[real_stats] upgrade 실패(건너뜀): {_e_up}")
    # [2026-10] 위 3컬럼이 비어 있는 지난 시즌을 career_entries(그 해·그 팀 스틴트의 실측 선방/실점/
    # 클린시트)로 채운다. my_player_season_stats는 "그 해를 마무리한 팀" 기준이라 같은 team_id·같은
    # 해에 시작하고 끝난 스틴트만 쓴다(여러 해에 걸친 스틴트는 해별로 못 나누므로 NULL로 둔다).
    # 표가 작고(해당 행만) 멱등이라 매 로드 실행해도 비용이 없다.
    _mpss_backfilled = 0
    try:
        _mpss_cur = c.execute("""UPDATE my_player_season_stats SET
                saves = (SELECT ce.saves FROM career_entries ce
                          WHERE ce.team_id = my_player_season_stats.team_id
                            AND ce.start_year = my_player_season_stats.year
                            AND ce.end_year = my_player_season_stats.year
                          ORDER BY ce.id DESC LIMIT 1),
                goals_conceded = (SELECT ce.goals_against FROM career_entries ce
                          WHERE ce.team_id = my_player_season_stats.team_id
                            AND ce.start_year = my_player_season_stats.year
                            AND ce.end_year = my_player_season_stats.year
                          ORDER BY ce.id DESC LIMIT 1),
                clean_sheets = (SELECT ce.clean_sheets FROM career_entries ce
                          WHERE ce.team_id = my_player_season_stats.team_id
                            AND ce.start_year = my_player_season_stats.year
                            AND ce.end_year = my_player_season_stats.year
                          ORDER BY ce.id DESC LIMIT 1)
             WHERE saves IS NULL""")
        _mpss_backfilled = getattr(_mpss_cur, "rowcount", 0) or 0
    except sqlite3.OperationalError:
        pass
    # 같은 원인으로 이미 저장된 리그 개인상(골든글러브 등) 내 선수 행의 선방·실점이 0/0으로 남아
    # 있다 — 그 해·그 팀 시즌 요약 값으로 채운다. GK가 리그 시즌 내내 선방 0·실점 0일 수는 없으므로
    # 0/0인 행만 대상(이미 채워진 행·다른 대회 행은 안 건드림, 멱등). 위 백필이 실제로 행을 건드린
    # 로드(패치 후 첫 로드)에서만 돈다 — 개인상 표 전체를 매 로드 훑지 않게.
    try:
        if _mpss_backfilled > 0:
          c.execute("""UPDATE hist.season_individual_awards SET
                stat_saves = (SELECT m.saves FROM my_player_season_stats m
                               WHERE m.year = hist.season_individual_awards.year
                                 AND m.team_id = hist.season_individual_awards.team_id),
                stat_goals_conceded = (SELECT m.goals_conceded FROM my_player_season_stats m
                               WHERE m.year = hist.season_individual_awards.year
                                 AND m.team_id = hist.season_individual_awards.team_id)
             WHERE player_id = -1 AND category = 'league' AND position = 'GK'
               AND COALESCE(stat_saves, 0) = 0 AND COALESCE(stat_goals_conceded, 0) = 0
               AND EXISTS (SELECT 1 FROM my_player_season_stats m
                            WHERE m.year = hist.season_individual_awards.year
                              AND m.team_id = hist.season_individual_awards.team_id
                              AND m.saves IS NOT NULL)""")
    except sqlite3.OperationalError:
        pass
    # [2026-10] 사용자 감독 조회(team_plan.user_control)용 부분 인덱스 — is_user=1 행만
    # 담기 때문에 다른 질의의 실행 계획에는 쓰일 수 없다(WHERE is_user=1을 함의하는
    # 질의만 사용 가능) — 인덱스 추가로 조인 순서·난수 순서가 바뀌는 함정(교훈 20) 없음.
    try:
        c.execute("CREATE INDEX IF NOT EXISTS idx_managers_is_user "
                  "ON managers(is_user) WHERE is_user=1")
    except sqlite3.OperationalError:
        pass

    # [2026-09 신설, 위 peak_ovr 컬럼 주석 참고] 기존 세이브에 이미 있던
    # (이 컬럼 추가 이전부터 존재하던) 노화기(29세 초과) AI 선수는
    # peak_ovr이 0으로 비어있다 — 진짜 전성기 값을 소급 재구성할 방법이
    # 없으므로(그 시점 스탯을 저장해두지 않았음), 최선의 근사치로 "현재
    # ovr"을 전성기 기준점으로 삼는다(이미 어느 정도 늙은 상태이므로 실제
    # 전성기보다는 약간 낮게 잡히는 보수적 근사 — 하지만 이 시점부터는
    # 목표곡선이 정확하게 적용된다). peak_ovr>0인 행은 이미 처리된
    # 것이므로 건드리지 않음(멱등 — 매번 실행해도 안전).
    # [2026-09 신설, 위 potential_ovr 컬럼 주석 참고] 기존 세이브의 선수는
    # potential_ovr이 0(미배정)이다 — 원래 어떤 star_kind로 생성됐는지
    # 소급할 방법이 없으므로, 최선의 근사치로 "지금 OVR + 여유폭"을 잠재력
    # 하한으로 잡는다(이미 그만큼 컸다는 사실 자체가 최소한 그 정도 재능이라는
    # 증거이므로). ai_lifecycle._age_and_progress도 potential_ovr<=0인
    # 행은(이 백필이 아직 안 닿은 극히 드문 경우) team_cap을 그대로 써서
    # 하위호환을 이중으로 보장한다.
    try:
        c.execute(
            "UPDATE ai_players SET potential_ovr = MIN(99, ovr + 3) "
            "WHERE potential_ovr IS NULL OR potential_ovr = 0")
    except sqlite3.OperationalError:
        pass
    try:
        c.execute(
            "UPDATE ai_players SET peak_ovr = ovr WHERE (peak_ovr IS NULL OR peak_ovr = 0) AND age > 29")
    except sqlite3.OperationalError:
        pass

    # [2026-09 신설, 위 true_nationality 컬럼 주석 참고] 기존 세이브는
    # true_nationality가 방금 ''(기본값)로 추가됐다 — 지금 시점의 nationality
    # 값을 "진짜 국적"의 최선의 근사치로 한 번만 복사해둔다(이 컬럼 자체가
    # 이미 클럽 쿼터 전환으로 오염돼 있었을 수 있지만, 소급 복구할 방법이
    # 없으므로 이 시점 이후로는 더 이상 오염되지 않는다는 것만 보장한다).
    # true_nationality가 이미 채워진 행(이 마이그레이션 이후 새로 생성된
    # 선수)은 건드리지 않음 — 멱등, 매번 실행해도 안전.
    try:
        c.execute(
            "UPDATE ai_players SET true_nationality = nationality "
            "WHERE (true_nationality IS NULL OR true_nationality = '') AND nationality != ''")
    except sqlite3.OperationalError:
        pass

    # [2026-10 신설, 위 managers.retired_year 컬럼 주석 참고] 이 컬럼 전에 은퇴한 감독 —
    # 실제 은퇴 연도 기록이 없어서 "마지막으로 확실히 현역이던 해"(클럽·대표팀 마지막
    # 종료 연도, 무직 시작 연도 중 가장 늦은 해)로 채운다. 아무 기록도 없으면 지금 연도.
    # 한 번 채우면 WHERE에 다시 안 걸린다 — 매번 실행해도 안전.
    try:
        c.execute(
            """UPDATE managers SET retired_year = COALESCE(
                   (SELECT MAX(y) FROM (
                        SELECT MAX(end_year) AS y FROM team_managers WHERE manager_id = managers.id
                        UNION ALL
                        SELECT MAX(end_year) FROM national_team_managers WHERE manager_id = managers.id
                        UNION ALL
                        SELECT managers.jobless_since)),
                   (SELECT current_year FROM season_state LIMIT 1))
               WHERE retired = 1 AND retired_year IS NULL""")
    except sqlite3.OperationalError:
        pass

    # [2026-09 신설, 위 quota_local_country 컬럼 주석 참고] 기존 세이브에서
    # 쿼터 전환으로 nationality가 덮어써진 선수(= nationality와 true_
    # nationality가 어긋난 선수)는, 덮어써졌던 값(그 리그 나라)을
    # quota_local_country로 옮기고 nationality는 진짜 국적으로 되돌린다.
    # SQLite UPDATE의 SET 우변은 전부 "갱신 전" 행 값으로 계산되므로 한
    # 문장에서 두 컬럼을 맞바꿔도 안전하다. 한 번 돌고 나면 두 컬럼이
    # 같아져 WHERE에 더는 안 걸린다 — 멱등, 매번 실행해도 안전.
    # (한계: true_nationality 컬럼이 생기기 "전"에 이미 전환됐던 선수는
    # 그 컬럼 자체가 전환된 값으로 백필돼 있어 소급 복구가 불가능하다.)
    try:
        c.execute(
            "UPDATE ai_players SET quota_local_country = nationality, nationality = true_nationality "
            "WHERE true_nationality IS NOT NULL AND true_nationality != '' "
            "AND nationality != true_nationality")
    except sqlite3.OperationalError:
        pass
    # 개인상 기록(hist.season_individual_awards)은 수상 시점 국적을
    # 스냅샷으로 들고 있어서, 쿼터 전환된 국적으로 찍힌 과거 수상도
    # 같이 되돌린다. "스냅샷 국적 == 그 선수의 quota_local_country이고
    # 지금 진짜 국적과 다른" 행만 — 즉 정확히 쿼터 전환 흔적만 고친다
    # (사용자가 쉬움 난이도에서 국적을 직접 바꾼 경우의 옛 스냅샷은 이
    # 조건에 안 걸려 그대로 남는다). 멱등.
    try:
        c.execute(
            """UPDATE hist.season_individual_awards
               SET nationality = (SELECT ap.nationality FROM ai_players ap
                                  WHERE ap.id = season_individual_awards.player_id),
                   nat_flag = COALESCE((SELECT cn.flag FROM ai_players ap
                                        JOIN countries cn ON cn.name = ap.nationality
                                        WHERE ap.id = season_individual_awards.player_id), nat_flag)
               WHERE player_id > 0
                 -- [2026-10 성능] 대상 선수(쿼터 전환 흔적이 있을 수 있는 선수)의 수상 행만 본다 — 예전엔
                 -- 매 시작마다 수상 기록 전체(2082년 세이브 수백만 행)를 훑어 1초 넘게 걸렸다. 아래 EXISTS와
                 -- 같은 조건의 일부라 결과는 같다(선수 번호 인덱스 idx_sia_player를 탄다).
                 AND player_id IN (SELECT ap.id FROM ai_players ap
                                   WHERE ap.quota_local_country != ''
                                     AND ap.nationality != ap.quota_local_country)
                 AND EXISTS (
                   SELECT 1 FROM ai_players ap
                   WHERE ap.id = season_individual_awards.player_id
                     AND ap.quota_local_country != ''
                     AND season_individual_awards.nationality = ap.quota_local_country
                     AND ap.nationality != ap.quota_local_country)""")
    except sqlite3.OperationalError:
        pass

    # [2026-07 신설, 국제대회 일 단위 전환 Phase 1.5] intl_matches/cl_matches/
    # cup_matches의 day는 기존에 "내 경기가 아니면 0"으로 채워져 있었다
    # (AI vs AI 경기가 한 라운드에 수백~수천 건이라 _week_intl_cl_day() 호출
    # 자체를 스킵하는 성능 최적화였음 — intl_engine.py/champions_engine.py/
    # cup_engine.py의 _sim_ai_match 계열 함수 참고). 0은 day 범위(1~364)에서
    # 항상 무효값이라 "0번째 날"과 "미계산"을 구분 못 하는 센티널로 오용되고
    # 있었던 셈이다. 위 세 함수는 이제 0 대신 None을 쓰도록 고쳐서 앞으로는
    # 이 문제가 재발하지 않지만, 기존에 이미 저장된 행들은 여전히 0으로
    # 남아있으므로 여기서 한 번 NULL로 재해석한다. day=0인 행이 이미 없으면
    # UPDATE 0행이라 사실상 무비용 — 매번 실행해도 안전(멱등).
    for _tbl in ("intl_matches", "cl_matches", "cup_matches"):
        try:
            c.execute(f"UPDATE {_tbl} SET day = NULL WHERE day = 0")
        except sqlite3.OperationalError:
            pass

    # [일 단위 진행 전환] 기존 세이브는 current_day가 이번에 막 1로 추가됐을 뿐
    #   실제 진행 상황(current_week)과 안 맞을 수 있다 — current_week 그대로인데
    #   current_day만 1이면 '연초로 되돌아간 것'처럼 보이므로, 한 번만
    #   current_week 기준으로 역산해 맞춰준다((week-1)*7+1 = 그 주 첫째 날).
    #   이후로는 advance_days()가 current_day를 진짜 기준으로 계속 갱신하므로
    #   이 보정은 최초 1회만 의미 있다(멱등: 이미 맞으면 그대로 둠).
    for _tbl in ("my_player", "season_state"):
        try:
            c.execute(f"""UPDATE {_tbl} SET current_day = (current_week - 1) * 7 + 1
                          WHERE (current_day IS NULL OR current_day <= 1) AND current_day IS NOT (current_week - 1) * 7 + 1""")
        except Exception:
            pass
    # season_state.current_day가 방금 바뀌었을 수 있으므로 get_state() 캐시를
    # 비운다(초기화 시점이라 보통 비어있지만, 방어적으로).
    try:
        import game_engine
        game_engine._invalidate_state_cache()
    except Exception:
        pass

    # ── [버그수정] ai_players 스냅샷 테이블 (새 게임 리셋용) ──────────────
    # reset_game_data()가 teams(리그/tier)는 원본으로 되돌리면서 ai_players는
    # 안 건드려서, "새 게임"을 눌러도 이전 플레이에서 은퇴/성장으로 변형된
    # AI선수 5.9만 명이 그대로 남는 문제가 있었다(teams.league_id 리셋 안 되던
    # 버그와 같은 유형 — 리셋 함수가 "일부만" 리셋). 최초 시딩 직후 상태를
    # ai_players_seed에 스냅샷해두고, 새 게임 시 거기서 벌크 복원한다
    # (재생성 대신 순수 테이블 복사라 개별 INSERT/RANDOM() 쿼리 비용이 없음).
    # ai_players에 나중에 컬럼이 추가되는 마이그레이션이 있을 수 있으므로,
    # ai_players_seed는 고정 스키마로 안 박고 매번 ai_players 컬럼 구성에
    # 맞춰 동적으로 동기화한다.
    # [2026-10 신설 — 주포·부포, sub_positions.py] 부포 표(main). 현재 상태 데이터라 ai_players와
    # 같이 오토세이브·롤백돼야 해서 hist가 아니라 main에 둔다. 새 게임 때 reset_game_data가 비운다.
    try:
        from squad import sub_positions as _subp
        _subp.ensure_table(c)
        _subp.clear()
        # [2026-11-25 SUB_POS_V2] 켜져 있을 때만 새 표를 만들고, 처음이면 예전 부포를 옮긴 뒤(부포 1) 생성 판정이
        # 안 된 선수에게 생성 부포를 빈 자리에만 넣는다(기존 세이브 일회성 변환). 꺼져 있으면 아무것도 안 한다.
        if _subp.v2():
            _subp.ensure_v2(c)
            _subp.grant_innate_now(c, "load")
    except Exception as _e_subp:
        print(f"[SUB-POS] 부포 표 준비 실패: {_e_subp}")
    c.execute("CREATE TABLE IF NOT EXISTS ai_players_seed(id INTEGER PRIMARY KEY)")
    ai_cols = [r["name"] for r in c.execute("PRAGMA table_info(ai_players)").fetchall()]
    seed_cols = {r["name"] for r in c.execute("PRAGMA table_info(ai_players_seed)").fetchall()}
    for col in ai_cols:
        if col not in seed_cols:
            try: c.execute(f"ALTER TABLE ai_players_seed ADD COLUMN {col}")
            except sqlite3.OperationalError: pass

    _create_debut_contract_triggers(c)

    # ── [버그수정] teams.formation 스냅샷 테이블 (새 게임 리셋용) ─────────
    # _shuffle_formations()(ai_lifecycle.py)가 시즌마다 팀의 ~20%를 랜덤하게
    # 포메이션 변경하는데, reset_game_data()가 이를 안 건드려서 은퇴 후 새
    # 게임을 해도 직전 플레이 말미의 포메이션이 그대로 남아있던 문제가 있었다
    # (ai_players_seed와 같은 유형의 "리셋 함수가 일부만 리셋" 버그).
    # 최초 시딩 직후(변형되기 전) 상태를 여기 스냅샷해두고, 새 게임 시 여기서
    # 복원한다.
    c.execute("""CREATE TABLE IF NOT EXISTS team_formation_seed(
        team_id INTEGER PRIMARY KEY, formation TEXT)""")

    # [전성기 OVR 보정] 기존 세이브는 peak_ovr 컬럼이 방금 0으로 추가됐거나,
    #  아직 한 번도 update_player(ovr=...)가 안 불려서 현재 ovr보다 낮을 수 있다.
    #  현재 ovr을 하한으로 보정 (peak_ovr < ovr 인 경우만) — 매 시작마다 실행되지만
    #  조건에 안 걸리면 UPDATE 0행이라 사실상 무비용.
    try:
        c.execute("UPDATE my_player SET peak_ovr = ovr WHERE peak_ovr < ovr")
    except sqlite3.OperationalError: pass

    # ─── 성능 인덱스 ───────────────────────────────────────────
    # 매 주차 진행 시 AI 경기 시뮬·순위 집계가 ai_players / match_results를
    # team_id·week·league_id 조건으로 수없이 조회한다. 인덱스가 없으면
    # 매 호출이 전체 테이블 풀스캔(ai_players 2.6만행)이라 한 달 진행에
    # 수천 ms가 걸린다. 아래 인덱스로 호출당 비용을 O(N)→O(log N)로 낮춘다.
    for idx in [
        "CREATE INDEX IF NOT EXISTS idx_aiplayers_team   ON ai_players(team_id)",
        # [2026-07 신설, 신민용 리포트: "49~50주에 렉이 6~7초씩 걸린다"]
        # get_country_squad_players._fill()이 "WHERE nationality=? AND
        # position=? ORDER BY ovr DESC LIMIT 1" 쿼리를 국가당 포지션 수(최대
        # 11개)만큼, 그것도 국적 태그/자국리그/대륙 3단계로 최대 33번까지
        # 반복한다. 이 조합 인덱스가 없어서 매번 ai_players 전체(10만+ 행)를
        # 스캔+정렬하고 있었다 — cProfile로 실측한 결과 쿼리 1개당 평균
        # 24ms, 국제대회 예선 마감 주차(20개국 동시 처리)에 417개 쿼리가
        # 몰려 10초 이상 걸리는 게 확인됨. 이 인덱스로 조건에 맞는 행만
        # 바로 찾아 정렬 없이(ovr DESC를 인덱스 순서로 커버) 가져온다.
        "CREATE INDEX IF NOT EXISTS idx_aiplayers_nat_pos_ovr ON ai_players(nationality, position, ovr DESC)",
        # [2026-09 신설, 위 true_nationality 컬럼 주석 참고] get_country_
        # squad_players._fill()/get_country_avg_squad_ovr._fill() 1단계가
        # 이제 nationality 대신 true_nationality로 필터한다 — 위
        # idx_aiplayers_nat_pos_ovr과 동일한 이유(조합 인덱스 없으면 매번
        # 전체 스캔)로 짝이 되는 인덱스도 그대로 필요하다.
        "CREATE INDEX IF NOT EXISTS idx_aiplayers_truenat_pos_ovr ON ai_players(true_nationality, position, ovr DESC)",
        # [2026-10 성능] 이름이 있는 선수만 담는 부분 인덱스 — 위 idx_ai_players_retired_name_nonempty 참고.
        "CREATE INDEX IF NOT EXISTS idx_aiplayers_name_nonempty ON ai_players(name) WHERE name != ''",
        # [2026-08 신설, 신민용 요청: "세계 축구 기록실 선수 검색이 느리다"]
        # world_browser.search_ai_players()는 어떤 필터 조합이든 마지막에
        # 항상 "ORDER BY p.ovr DESC LIMIT N"으로 끝난다. ovr 단독 인덱스가
        # 없어서 SQLite가 매 검색마다 ai_players 26만 행 전체를 teams/leagues/
        # countries와 조인한 뒤 임시 B-tree로 통째로 정렬하고 있었다
        # (EXPLAIN QUERY PLAN: "USE TEMP B-TREE FOR ORDER BY"). 이 인덱스가
        # 있으면 OVR 높은 순으로 인덱스를 훑다가 LIMIT만큼 채우면 즉시
        # 멈추므로 정렬 자체가 사라진다 — 실측 152ms→2ms(약 70배), 경력(년)
        # 필터를 켠 경우(상관 서브쿼리 2개)는 411ms→2ms. 쓰기 쪽 부담은
        # 이미 있는 idx_aiplayers_nat_pos_ovr에 ovr이 포함돼 있어 성격이
        # 같고, 실측상 시즌전환 UPDATE 26만 건에서 유의미한 차이 없음.
        # id를 2번째 컬럼으로 같이 넣는 이유: 검색 쿼리의 정렬을
        # "ORDER BY p.ovr DESC, p.id"로 명시했기 때문(동점자 순서를 고정해
        # 같은 조건이면 항상 같은 목록이 나오게 함 — world_browser.py 주석
        # 참고). ovr 단독 인덱스로는 SQLite가 이 2차 기준을 인덱스로 못
        # 풀어서 다시 임시 정렬로 되돌아간다(실측 확인).
        "CREATE INDEX IF NOT EXISTS idx_aiplayers_ovr_id ON ai_players(ovr DESC, id)",
        # 은퇴 선수 검색(search_retired_ai_players)도 같은 형태로
        # "ORDER BY r.ovr DESC, r.id LIMIT ?"로 끝나므로 같은 인덱스를 준다.
        "CREATE INDEX IF NOT EXISTS idx_ai_players_retired_ovr_id ON ai_players_retired(ovr DESC, id)",
        # [2026-10] 은퇴 선수 목록은 최고 OVR(peak_ovr) 순 — 위와 같은 이유로 id까지.
        "CREATE INDEX IF NOT EXISTS idx_ai_players_retired_peak_id ON ai_players_retired(peak_ovr DESC, id)",
        # [2026-10 성능] 선수 검색의 "LEFT JOIN countries nc ON nc.name = p.nationality"가
        # 은퇴/국가대표 조합에서 행마다 국가 표를 훑었다(자동 인덱스를 못 만드는 계획일 때). → 그때 넣은 idx_countries_name은
        # 아래에서 지운다. [2026-12-22] 켤 때마다 만들었다 지우던 것을 만들지 않게 함(안 바뀐 세이브인데 바뀐 것으로 보였다).
        # [2026-09 신설, 성능 감사 5위] career_years 필터용. 이 필터를 단독
        # 으로 걸었을 때 전수 스캔 대신 범위 스캔으로 끝나게 한다.
        "CREATE INDEX IF NOT EXISTS idx_ai_players_career_years ON ai_players(career_years)",
        "CREATE INDEX IF NOT EXISTS idx_ai_players_retired_career_years ON ai_players_retired(career_years)",
        "CREATE INDEX IF NOT EXISTS idx_mr_week_season   ON match_results(week, season)",
        "CREATE INDEX IF NOT EXISTS idx_mr_league_season ON match_results(league_id, season)",
        "CREATE INDEX IF NOT EXISTS idx_mr_day_season    ON match_results(day, season)",
        "CREATE INDEX IF NOT EXISTS idx_teams_league     ON teams(league_id)",
        "CREATE INDEX IF NOT EXISTS idx_leagues_country  ON leagues(country_id)",
        # intl/cl 경기 조회: tournament_id+week 복합 (매 주차 process_*_week 호출마다 사용)
        "CREATE INDEX IF NOT EXISTS idx_intl_matches_tid_week ON intl_matches(tournament_id, week)",
        "CREATE INDEX IF NOT EXISTS idx_intl_entries_tid      ON intl_entries(tournament_id)",
        "CREATE INDEX IF NOT EXISTS idx_intl_matches_my ON intl_matches(is_my)",
        "CREATE INDEX IF NOT EXISTS idx_cl_matches_tid_week   ON cl_matches(tournament_id, week)",
        "CREATE INDEX IF NOT EXISTS idx_cl_entries_tid        ON cl_entries(tournament_id)",
        "CREATE INDEX IF NOT EXISTS idx_cl_matches_my ON cl_matches(is_my)",
        # [2026-08 추가, 신민용 리포트: "1년씩 돌리는데 전보다 느려졌다"]
        # el_*(유로파급)/ecl_*(컨퍼런스급)는 cl_*와 완전히 동일한 스키마로
        # 복제됐고 competition_common.py가 cl_*와 똑같은 쿼리 패턴(tournament_id+week
        # 조회, tournament_id+team_id 조회, is_my=1 조회)을 그대로 쓰는데,
        # 정작 위 cl_matches/cl_entries 인덱스 3개가 el_/ecl_ 쪽엔 하나도
        # 안 만들어져 있었다 — 챔스만 있던 시절엔 안 보이던 문제가, 유로파/
        # 컨퍼런스로 범위가 넓어지면서(같은 코드 경로가 3배로 호출되는데
        # 그중 2/3는 인덱스가 없는 채로) 누적된 것으로 보인다.
        "CREATE INDEX IF NOT EXISTS idx_el_matches_tid_week   ON el_matches(tournament_id, week)",
        "CREATE INDEX IF NOT EXISTS idx_el_entries_tid        ON el_entries(tournament_id)",
        "CREATE INDEX IF NOT EXISTS idx_el_matches_my ON el_matches(is_my)",
        "CREATE INDEX IF NOT EXISTS idx_ecl_matches_tid_week  ON ecl_matches(tournament_id, week)",
        "CREATE INDEX IF NOT EXISTS idx_ecl_entries_tid       ON ecl_entries(tournament_id)",
        "CREATE INDEX IF NOT EXISTS idx_ecl_matches_my ON ecl_matches(is_my)",
        # [2026-08 신설, 10순위 슈퍼컵 — 위 el_/ecl_ 인덱스 누락 버그를
        # 처음부터 반복하지 않으려고 sc_*도 처음부터 같이 만든다.
        "CREATE INDEX IF NOT EXISTS idx_sc_matches_tid_week   ON sc_matches(tournament_id, week)",
        "CREATE INDEX IF NOT EXISTS idx_sc_entries_tid        ON sc_entries(tournament_id)",
        "CREATE INDEX IF NOT EXISTS idx_sc_matches_my ON sc_matches(is_my)",
        "CREATE INDEX IF NOT EXISTS idx_cup_matches_tid_week  ON cup_matches(tournament_id, week)",
        "CREATE INDEX IF NOT EXISTS idx_cup_entries_tid       ON cup_entries(tournament_id)",
        # [2026-08 추가, 신민용 리포트: "재능 좋은 선수로 오래 뛰면 은퇴/
        # 커리어창이 심하게 렉걸린다"] get_my_cl/cup/cwc/intl_matches()가
        # "WHERE is_my=1"로 각 대회 매치 테이블을 조회하는데 is_my 컬럼에
        # 인덱스가 없어 매번 테이블 전체(월드 전체 누적, cup_matches만도
        # 12시즌 만에 12만행+)를 풀스캔했다 — 이 테이블들은 match_results와
        # 달리 시즌마다 정리되지 않고 세이브 시작부터 계속 쌓이므로, 커리어가
        # 길어질수록(=재능이 좋아 오래 뛸수록) 이 풀스캔 비용이 계속 커지는
        # 구조였다. is_my는 선택도가 극히 높은 컬럼(수십만 행 중 내 경기
        # 수백 건)이라 단일 컬럼 인덱스만으로 SEARCH로 전환됨을 확인.
        "CREATE INDEX IF NOT EXISTS idx_cup_matches_my  ON cup_matches(is_my)",
        # get_my_cup_matches()에서 홈/원정 엔트리를 tournament_id+team_id로
        # 매번 개별 조회하는데(N+1), 기존엔 tournament_id만 인덱스가 있어
        # team_id 매칭은 그 안에서 선형탐색이었다 — 복합 인덱스로 완전
        # 인덱스 매칭이 되게 한다.
        "CREATE INDEX IF NOT EXISTS idx_cup_entries_tid_team  ON cup_entries(tournament_id, team_id)",
        # _calc_clean_sheets: season+home_score 로 미완료 경기 필터링
        "CREATE INDEX IF NOT EXISTS idx_mr_season_score ON match_results(season, home_score)",
        # match_results: home/away team_id 조회 (클린시트, 팀 경기 조회)
        "CREATE INDEX IF NOT EXISTS idx_mr_home_team ON match_results(home_team_id, season)",
        "CREATE INDEX IF NOT EXISTS idx_mr_away_team ON match_results(away_team_id, season)",

        # [2026-07 추가, 신민용 리포트: "연도전환이 갈수록 느려진다"]
        # _generate_all_league_schedules()의 "완비판정조회" 단계가
        # "SELECT league_id, COUNT(*) FROM match_results_archive WHERE
        # season=? GROUP BY league_id"로 순수 season 단일 조건 조회를 하는데,
        # 위 idx_mra_league_season은 league_id가 선두 컬럼이라 이 조회엔
        # 못 쓰이고 매번 아카이브 테이블 전체를 풀스캔했다 — 아카이브가
        # 매년 커지므로 이 단계가 해마다 계속 느려지는 원인이었다.
        # season을 선두로 둔 인덱스를 추가해 O(전체 아카이브) → O(log N)로.
        "CREATE INDEX IF NOT EXISTS idx_mra_season ON match_results_archive(season, league_id)",
        # [2026-08 추가, 프로파일링으로 확인: "52주차 이적시장이 갈수록
        # 느려진다"] ai_lifecycle._transfer_market()이 승격/강등 판정을
        # 위해 매 시즌(연말 + 겨울 이적시장, 연 2회) "SELECT ... FROM
        # match_results WHERE year=? ... UNION ALL SELECT ... FROM
        # match_results_archive WHERE year=?"를 실행하는데, 두 테이블 다
        # year 단독 인덱스가 없어(기존 인덱스는 전부 season/league_id가
        # 선두라 이 조건엔 못 쓰임) 매번 테이블 전체를 풀스캔했다.
        # match_results_archive는 시즌이 쌓일수록 계속 커지는 테이블이라
        # (다른 "갈수록 느려진다" 인덱스들과 같은 패턴) 이 스캔 비용도
        # 매년 커진다. 단일 컬럼 인덱스라 같은 year값을 가진 행들 사이의
        # 순서는 항상 rowid 오름차순으로 유지된다(SQLite가 동일 키를
        # rowid로 재정렬해 저장) — 즉 인덱스가 없을 때의 풀스캔 순서와
        # 완전히 동일해서, 이 순서에 의존하는 그 함수의 팀 분류 로직
        # (rank_pct_by_team 등)에 결과 차이를 전혀 만들지 않는다.
        "CREATE INDEX IF NOT EXISTS idx_mr_year ON match_results(year)",
        "CREATE INDEX IF NOT EXISTS idx_mra_year ON match_results_archive(year)",
        # [2026-07 추가, 신민용 리포트: "월드컵/대륙컵 등 열릴 때 렉이 심하다"]
        # cup_tournaments/intl_tournaments/cwc_tournaments엔 인덱스가 아예
        # 하나도 없었다. cup_engine.get_cup_tournament()의 "SELECT * FROM
        # cup_tournaments WHERE year=? AND country_id=?"가 매 시즌 나라마다
        # (최대 209개국) 호출되는데, 인덱스가 없어 매번 테이블 전체를
        # 풀스캔했다 — cup_tournaments는 시즌마다 국가 수만큼 계속 쌓이는
        # 테이블(실측 9시즌차에 이미 1,881행)이라, 이 풀스캔 비용이 매
        # 시즌 계속 커지는 구조였다(신민용 리포트의 "갈수록 렉이 심해진다"
        # 와 정확히 일치). intl_tournaments/cwc_tournaments도 같은 문제라
        # 함께 인덱스를 추가한다.
        "CREATE INDEX IF NOT EXISTS idx_cup_tournaments_year_country ON cup_tournaments(year, country_id)",
        "CREATE INDEX IF NOT EXISTS idx_cup_tournaments_status ON cup_tournaments(status)",
        "CREATE INDEX IF NOT EXISTS idx_intl_tournaments_year ON intl_tournaments(year)",
        "CREATE INDEX IF NOT EXISTS idx_cwc_tournaments_year ON cwc_tournaments(year)",
        "CREATE INDEX IF NOT EXISTS idx_cwc_matches_tid_week ON cwc_matches(tournament_id, week)",
        "CREATE INDEX IF NOT EXISTS idx_cwc_entries_tid ON cwc_entries(tournament_id)",
        "CREATE INDEX IF NOT EXISTS idx_cwc_matches_my ON cwc_matches(is_my)",
        # trophy_log: 승강제 처리(_process_promotion_relegation) 안에서
        # "WHERE year=? AND team_name=? AND tier=?"로 우승 중복 체크를 함 —
        # 작은 테이블이지만 저비용으로 미리 인덱싱.
        "CREATE INDEX IF NOT EXISTS idx_trophy_log_year_team ON trophy_log(year, team_name)",
        # [2026-08 신설, 신민용 리포트: "50살까지 하니(35시즌+) 렉걸린다"]
        # 실측(EXPLAIN QUERY PLAN)으로 확인된 풀스캔 3건 — 이 세 테이블은
        # 시즌마다 계속 불어나기만 하고(promotion_log 49,550행/35시즌,
        # po_matches 64,680행/35시즌, cup_matches 368,865행/35시즌) 인덱스가
        # 하나도 없어서, 매 조회가 테이블 전체를 훑었다. 시즌이 쌓일수록
        # 정확히 이 스캔 비용만큼 매년 조금씩 더 느려지는 구조.
        #   - promotion_log: _infer_ambition_from_last_season 등에서
        #     "WHERE team_name=? AND year=?"로 팀마다(이적시장 처리 중
        #     최대 10,000+ 팀) 조회 — 실측 50회 0.176s(인덱스 없음) →
        #     0.0005s(인덱스 후), 약 360배.
        "CREATE INDEX IF NOT EXISTS idx_promotion_log_team_year ON promotion_log(team_name, year)",
        #   - po_matches: process_po_week가 매주 활성 토너먼트마다(로그
        #     기준 400개 이상) "WHERE tournament_id IN (...)"로 조회 —
        #     실측 50회 0.123s → 0.0009s, 약 130배.
        "CREATE INDEX IF NOT EXISTS idx_po_matches_tournament ON po_matches(tournament_id)",
        # [2026-08 추가] po_tournaments만 위 cup/intl/cwc_tournaments와 달리
        # 인덱스가 하나도 없었다. process_po_week가 advance_days의 daily hook
        # 에서 "44주만"이 아니라 매일(연 364회) "WHERE year=? AND status!='done'"
        # 으로 조회하는데(promotion_playoff_engine.py process_po_week), po_matches와
        # 똑같이 시즌마다 계속 쌓이기만 하는 테이블이라(po_matches 64,680행/35시즌과
        # 동일 스케일) 쌓인 시즌 수에 정확히 비례해 이 매일 호출 비용이 커지는
        # 구조였다. 실측(35시즌 규모, daily-hook 364회 흉내): 인덱스 없음 0.198s →
        # 인덱스 후 0.031s, 약 6.3배(테이블이 더 쌓일수록 격차는 계속 벌어짐).
        "CREATE INDEX IF NOT EXISTS idx_po_tournaments_year_status ON po_tournaments(year, status)",
        #   - cup_matches: career_window/retire_window "전체 이력"
        #     탭(get_full_history_extras_for_period)이 재직 기간마다
        #     "WHERE home_team_id=? OR away_team_id=?"로 조회 — OR 조건은
        #     복합 인덱스 하나보다 컬럼별 단일 인덱스 2개를 따로 둬야
        #     SQLite가 MULTI-INDEX OR로 최적화한다(복합 인덱스 1개로
        #     테스트했을 때는 여전히 풀스캔이었음). 실측 50회 1.174s
        #     (인덱스 없음, 복합인덱스도 동일) → 0.021s(개별 인덱스 2개),
        #     약 55배.
        "CREATE INDEX IF NOT EXISTS idx_cup_matches_home ON cup_matches(home_team_id)",
        "CREATE INDEX IF NOT EXISTS idx_cup_matches_away ON cup_matches(away_team_id)",
        # [2026-09 신설, time_probe_longrun.py 15년 장기실측으로 발견] 위
        # idx_cup_tournaments_year_country/idx_cwc_tournaments_year 추가
        # 당시("월드컵/대륙컵 등 열릴 때 렉이 심하다") cup_tournaments/
        # intl_tournaments/cwc_tournaments 3개는 고쳤는데, 같은 구조의
        # 형제 표들(cl_tournaments·el_tournaments·ecl_tournaments·
        # sc_tournaments·lower_cup_tournaments — 나중에 추가되거나
        # 다른 파일(lower_cup_engine.py)에서 만들어져 그때 같이 안
        # 잡혔던 것으로 보임)은 그대로 남아 있었다. power_ranking.
        # update_team_ratings_for_year/update_team_b_for_year가 둘 다
        # _CLUB_COMP_TABLES 루프로 이 5개 표를 연 2회씩 "WHERE year=?"로
        # 훑는데, year 인덱스가 없어 매번 풀스캔 — 15년 실측에서 파워랭킹
        # 팀A값 +92%/팀B값 +148%로 유난히 크게 자란 원인.
        "CREATE INDEX IF NOT EXISTS idx_cl_tournaments_year ON cl_tournaments(year)",
        "CREATE INDEX IF NOT EXISTS idx_el_tournaments_year ON el_tournaments(year)",
        "CREATE INDEX IF NOT EXISTS idx_ecl_tournaments_year ON ecl_tournaments(year)",
        "CREATE INDEX IF NOT EXISTS idx_sc_tournaments_year ON sc_tournaments(year)",
        "CREATE INDEX IF NOT EXISTS idx_lower_cup_tournaments_year ON lower_cup_tournaments(year)",
        # [2026-09 신설] 국내 슈퍼컵 — cup_tournaments/sc_tournaments와 동일한
        # 이유(매 시즌 나라 수만큼 쌓이는 표를 year+country_id로 자주 조회).
        "CREATE INDEX IF NOT EXISTS idx_dsc_tournaments_year_country ON domestic_sc_tournaments(year, country_id)",
        "CREATE INDEX IF NOT EXISTS idx_dsc_matches_tid ON domestic_sc_matches(tournament_id)",
        "CREATE INDEX IF NOT EXISTS idx_dsc_entries_tid ON domestic_sc_entries(tournament_id)",
        # [2026-09 신설, 같은 실측] hist.league_season_standings도 같은 병 —
        # 기존 idx_lss_league_season은 (league_id,season) 선두라 power_
        # ranking._update_team_a_from_league/update_team_b_for_year의
        # "WHERE s.year=?"(연 2회)엔 못 쓰인다. 이 표는 코드 주석대로
        # 매년 +약 10,700행씩 계속 커지는 표라(정리 없음) 풀스캔 비용도
        # 매년 늘어난다 — 위 두 항목과 함께 팀A값/팀B값 증가의 핵심 원인.
        "CREATE INDEX IF NOT EXISTS hist.idx_lss_year ON league_season_standings(year)",
        # [2026-09 신설, 신민용 리포트: "20년 쌓이면 세계기록실 선수 검색이 묵직"]
        # world_browser.get_team_history가 팀 기록을 계산할 때마다 맨 먼저
        # "이 팀이 뛴 (연도, 시즌, 리그)"를 match_results/archive와 이 표의
        # UNION으로 찾는데, 이 표만 team_id 선두 인덱스가 없어 호출마다
        # 풀스캔했다(EXPLAIN: SCAN USING INDEX idx_lss_unique — 기존 두
        # 인덱스는 league_id 선두). 매년 약 10,700행씩 영구히 쌓이는 표라
        # 20년이면 20만 행대 — 선수 한 명 커리어가 거쳐간 팀 수만큼 이
        # 스캔을 반복했다. match_results 쪽은 이미 home/away 인덱스로
        # MULTI-INDEX OR를 탄다(같은 EXPLAIN으로 확인).
        "CREATE INDEX IF NOT EXISTS hist.idx_lss_team ON league_season_standings(team_id)",
        # [2026-09 신설, 신민용 리포트: "들어갈 때랑 끌 때 데이터가 많으면
        # 시간이 걸린다(30년 vs 5년)"] load_from_disk() 직후 매번 도는
        # _repair_future_hist_data()가 _HIST_YEAR_TABLES_FOR_REPAIR 11개
        # 표 전부에 "DELETE FROM hist.{표} WHERE year > ?"를 돌리는데,
        # league_season_standings_half는 바로 위 league_season_standings
        # (idx_lss_year 추가 완료)와 완전히 같은 구조·같은 용도(하반기
        # 스냅샷 쌍둥이 표)인데 이 year 인덱스만 그때 같이 안 들어가 있었다
        # (기존 idx_lssh_league_season/idx_lssh_unique는 둘 다 league_id
        # 선두라 "WHERE year>?"엔 못 쓰임). 매년 +약 10,700행씩 쌓이는
        # 표라 이 풀스캔 비용도 세이브 연차에 비례해 커진다 — 정확히 이
        # 리포트의 증상(연차가 쌓일수록 로딩이 느려짐)과 일치.
        "CREATE INDEX IF NOT EXISTS hist.idx_lssh_year ON league_season_standings_half(year)",
        # [2026-09 신설, 같은 리포트] team_b_history(power_ranking.py에서
        # 생성, PRIMARY KEY(team_id, year) — team_id 선두)도 위와 같은
        # _repair_future_hist_data 대상 표인데 애초에 인덱스가 하나도 없어서
        # "WHERE year>?" 삭제가 매 로드마다 표 전체를 풀스캔했다(매년
        # +11,393행). team_b_history는 파워랭킹 화면을 한 번도 연 적 없는
        # 완전 신규 세이브에는 아직 표 자체가 없을 수 있어(지연 생성) 그런
        # 경우 이 CREATE INDEX는 "no such table"로 조용히 스킵되고(아래
        # try/except), 그 표가 실제로 생기는 다음 로드부터 정상적으로
        # 걸린다 — 다른 지연 생성 표들과 동일한 패턴.
        "CREATE INDEX IF NOT EXISTS hist.idx_team_b_history_year ON team_b_history(year)",
        # [2026-09 96차 — 인덱스를 추가할 때의 주의(실측으로 확인된 함정)]
        # ORDER BY 없는 JOIN은 인덱스 하나만 새로 생겨도 SQLite가 조인 순서를
        # 바꿔 "행이 나오는 순서"가 달라질 수 있다. 이 게임은 그 순서대로
        # 난수를 소비하는 곳이 많아서 결과 자체가 바뀐다. 실제로
        # countries(name) 인덱스를 넣었더니 _compute_league_individual_awards의
        # "leagues JOIN countries"(ORDER BY 없음)가 SCAN l → SCAN cn(이름순)으로
        # 뒤집혀 리그 개인상 처리 순서·결과가 달라졌다(345일 장기 비교에서 발견).
        # 그래서 그 인덱스는 넣지 않고, 중간 버전을 한 번이라도 돌린 DB에서도
        # 원래 실행계획으로 돌아가도록 아래에서 명시적으로 지운다.
        "DROP INDEX IF EXISTS idx_countries_name",
        #   - lower_cup_entries(tournament_id): lower_cup_engine._ensure_tables에도
        #     같이 둔다(표가 그쪽에서 만들어져 이 목록 시점엔 없을 수 있음).
        "CREATE INDEX IF NOT EXISTS idx_lower_cup_entries_tid ON lower_cup_entries(tournament_id)",
        # [2026-09 신설, 신민용 50년 로그: "25·26주차와 46주차 국제대회 처리가
        # 해마다 늘어난다"(1.4s → 17.8s / 0.5s → 16.4s)] 대표팀 선발이 후보
        # 수백 명의 통산 A매치 출전수를 묻는 쿼리
        #   SELECT player_id, SUM(appearances) FROM intl_squad WHERE player_id IN (...)
        # 를 나라·포지션군마다 부른다. intl_squad의 PK는 (tournament_id,
        # country, player_id)라서 player_id만으로 찾으면 스킵스캔이 되고,
        # (대회,나라) 프리픽스가 대회마다 211개씩 영구히 쌓이므로 비용이
        # 연수에 비례해 커진다. 50년 규모(71.9만 행·프리픽스 2.77만)로
        # 실측하니 한 번에 73.9ms(전체 SCAN)였고, 이 인덱스를 넣으면
        # 5.2ms(커버링 인덱스)로 떨어졌다(결과 동일 확인).
        # 그런데 이 인덱스를 넣으면 "WHERE tournament_id=? AND player_id=?"
        # 조회 두 곳의 계획까지 (player_id=?)로 뒤집혀서, 345일 장기 대조에서
        # 결과가 달라졌다(다국적 선수가 같은 대회에서 두 나라 명단에 들 수
        # 있어 fetchone()이 다른 행을 잡을 수 있다). 그래서 인덱스는 넣지 않고
        # get_player_total_intl_appearances 쪽에 "한 번만 읽어두는 캐시"로
        # 해결한다(실행계획을 전혀 바꾸지 않는다 — 아래 함수 주석 참고).
        # 중간 버전을 돌려 이 인덱스가 생긴 DB는 원래 계획으로 되돌린다.
        "DROP INDEX IF EXISTS idx_intl_squad_player",
    ]:
        try: c.execute(idx)
        except sqlite3.OperationalError: pass

    # [2026-09 신설] 연장 스코어 컬럼이 CREATE 경로(새 DB)와 ALTER 경로(기존
    # 세이브) 양쪽에서 실제로 같은 결과를 냈는지 확인한다. hist.* PK 불일치
    # 때처럼 "한쪽만 반영된 상태로 몇 달 굴러가다가 터지는" 걸 막는 안전장치다
    # — 정상이면 아무 일도 없고, 어긋났으면 그 자리에서 눈에 띈다(게임 진행을
    # 막을 정도의 문제는 아니므로 예외가 아니라 경고 로그로 남긴다).
    _et_missing = verify_et_score_columns(conn)
    if _et_missing:
        print("[WARN] 연장 스코어 컬럼 누락 — CREATE/ALTER 경로 불일치: "
              + ", ".join(f"{_t}.{_c}" for _t, _c in _et_missing))
    # 같은 이유로 ③-c 감독 실적/명성 컬럼도 확인한다.
    _rep_missing = verify_manager_rep_columns(conn)
    if _rep_missing:
        print("[WARN] 감독 실적/명성 컬럼 누락: "
              + ", ".join(f"{_t}.{_c}" for _t, _c in _rep_missing))
    _nat_missing = verify_national_manager_tables(conn)
    if _nat_missing:
        print("[WARN] 대표팀 감독 표/컬럼 누락: "
              + ", ".join(f"{_t}.{_c}" for _t, _c in _nat_missing))

    conn.commit()
    if not USE_MEMORY_DB:
        # WAL 모드는 DB 파일에 영구 저장되는 설정(디스크 직결 모드에서만 의미 있음).
        # 인메모리 DB는 애초에 디스크 파일이 아니라 WAL 저널이 필요 없어 스킵한다.
        conn.close()
        _conn = sqlite3.connect(DB_PATH, timeout=30)
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.close()
        # WAL을 켠 뒤 풀 커넥션을 새로 만들게 리셋(이전 풀 커넥션은 WAL 인식 전일 수 있음).
        reset_conn_pool()
    remap_all_ovr()   # calc_ovr 정규화에 맞춰 기존 AI OVR 일괄 재계산 (1회성)
    migrate_money_to_thousand()   # 금액 단위 만원→천원 전환 (1회성)
    repair_duplicate_season_schedules()   # 유령 중복 시즌 일정 정리 (1회성, 아래 참고)
    repair_stray_intl_is_my_flags()   # 복수국적 미선택국 is_my 오염 정리 (1회성, 아래 참고)
    repair_cwc_match_groups()   # 클럽월드컵 매치 grp 백필 (1회성, 아래 참고)
    _migrate_history_tables()   # 선수 이력 2표 고아행 정리 + WITHOUT ROWID 재구축 (1회성, 아래 참고)
    _migrate_history_db_split()   # 선수 이력 2표 main→history.db(hist) 이전 (1회성, 아래 참고)
    # [2026-09] hist 4표 PK를 (year, player_id...) 선행으로 재구축 (1회성).
    # 반드시 위 두 마이그레이션 뒤에 온다 — 고아행 정리·hist 이전이 끝난
    # 뒤의 깨끗한 데이터만 옮기기 위해서다.
    _migrate_history_pk_year_first()
    # [2026-09] hist 라인업 2표를 rowid 표 + UNIQUE(year,team_id)로 재구축
    # (1회성) — WITHOUT ROWID 오버플로로 실데이터 대비 4배 비대해지던 문제.
    # 반드시 위 PK 마이그레이션 뒤에 온다(그쪽이 먼저 스키마를 정리한 뒤의
    # 상태에서 판정해야 하므로).
    _migrate_lineup_tables_rowid()
    _migrate_history_db_split_v2()  # 파워랭킹/시즌순위 4표 main→history.db 이전 (1회성)
    _migrate_managers()   # [2026-09] 감독 표 생성 + tactic_tendency 이관 (①단계)
    _migrate_national_managers()   # [2026-09] 대표팀 감독 시드 (③-d)
    _migrate_national_manager_ability_v2()   # [2026-10] 대표팀 감독 능력 기준을 클럽과 통일(1회) — 반드시 아래보다 먼저
    _migrate_manager_abilities()   # [2026-10] 감독 능력치·숨은 상한 채움 (6번 1단계)
    _migrate_manager_tier_scale_v1()   # [2026-10] 부수 배수 6~8부 분리 — 무직 감독 자리 수준 1회 옮김
    _migrate_orphan_assistants()   # [2026-12] 없는 사람을 가리키는 수석 재임 정리(새 게임 감독 재생성 버그로 생긴 것) — 아래 시드보다 먼저
    _migrate_assistants()   # [2026-12] 수석코치 — 수석이 하나도 없으면 감독 자리마다 비선출 수석 1명(1회, 감독 능력 채움 뒤)
    _migrate_youth_coaches()   # [2026-12-18] 유스 감독 — 없으면 가상 유스 자리마다 비선출 시작 유스 감독(1회)
    _migrate_backfill_career_years()  # career_years 컬럼 1회성 백필 (아래 참고)
    _migrate_backfill_award_kind_competition()  # 개인상 award_kind/competition 1회성 백필 (아래 참고)
    _migrate_sia_unique_country()   # [2026-11] 개인상 중복 판정에 나라 포함 — 같은 이름 대회 상 누락 (1회성, 아래 참고)
    _migrate_backfill_intl_continent()   # 대륙컵 continent 컬럼 1회성 백필 (1회성, 아래 참고)
    _migrate_phantom_career_entries()   # 유령 재직기록(길이0·0경기) 정리 (1회성, 아래 참고)
    _migrate_preseason_stub_career_entries()   # [2026-11-28] 재계약 뒤 프리시즌 이적으로 남은 1주짜리 줄 정리(1회성)
    _migrate_orphaned_ai_players()   # 이름 지어놓고 통째로 사라진 고아 ai_players 복구 (1회성, 아래 참고)
    compact_existing_match_archive()   # 기존 세이브 match_results_archive 요약+정리 (1회성, 아래 참고)
    _migrate_ensure_military_world()   # [2026-10] 병역 시스템: 기존 세이브에 군데스리가 국가·리그·팀 추가 (기능 켜졌을 때만)
    _migrate_fix_military_log_years()  # [2026-10] 1년 밀려 적힌 군 이동 기록(입대/제대/진급/강등) 1회 보정
    _migrate_backfill_retired_peak_military()  # [2026-10] 기존 은퇴자 최고 OVR·병역 상태 1회 백필
    _migrate_best_ovr_v1()  # [2026-10] 은퇴 목록 최고 OVR을 실제 기록 기준으로 재계산(1회)
    _migrate_debut_contract_v1()  # [2026-10] 첫 계약 만료연도 — 기존 세이브 정리 (1회성, 아래 참고)
    _migrate_foot_distribution_v2()  # [2026-10] 주발 분포 개정(포지션별 표) — AI 주발 1회 재추첨
    _backfill_affiliate_callup_logs_v1()  # [2026-10] 산하팀→모팀 1군 콜업 누락 이적기록 1회 보정
    _past.migrate(get_conn())  # [2026-12-25] 5시즌 지난 이적·지난 해 상반기 추정 → 기록 DB(1회) — 이 표들을 고치는 위 보정 뒤
    # [2026-11-22] 기록 화면 통산 장부 — 무효(장부 없는 세이브·불러오기 복구로 시즌 기록이 지워짐)면 다시 만든다.
    try:
        from records import record_ledger as _rl_init
        _rl_init.ensure_valid(get_conn())
    except Exception as _rl_e:
        print("[RECORD-LEDGER] 장부 점검 실패(기록 화면만 영향):", _rl_e)
    # [2026-08 신설] init_db()는 QA/AB테스트 스크립트 등이 DB_PATH를 바꿔가며
    # 같은 프로세스 안에서 여러 번 호출하기도 한다 — 그때마다 get_state()
    # 캐시가 이전 DB의 season_state를 그대로 들고 있으면 안 되므로 비운다.
    try:
        import game_engine
        game_engine._invalidate_state_cache()
    except Exception:
        pass


# [2026-07 최적화, 신민용 리포트: "연도전환 최적화 더 해봐"] match_results엔
# 인덱스가 6개 걸려있는데(아래 리스트), archive_old_seasons()의 벌크 DELETE
# (직전 시즌 17만 행)와 _generate_all_league_schedules()의 벌크 INSERT(새
# 시즌 17만 행)가 항상 연달아 일어난다. 인덱스를 유지한 채 이 두 벌크
# 작업을 하면 매 행마다 6개 인덱스를 갱신해야 해서(SQLite 실측: 두 작업
# 합쳐 아카이브이동 0.58s + INSERT 0.73~0.81s ≈ 1.3~1.4s), 인덱스 유지비용이
# 두 번 청구되는 셈이다. 이 두 작업을 감싸는 동안만 인덱스를 통째로 DROP했다가
# 끝난 뒤 한 번에 CREATE INDEX로 재생성하면, SQLite가 내부적으로 정렬 스캔
# 1회로 인덱스를 만들어(벌크 빌드가 건별 갱신보다 훨씬 빠름) 같은 결과를
# 더 싸게 얻는다. 호출부(game_engine._generate_all_league_schedules)가
# drop→(archive_old_seasons + INSERT)→rebuild 순서로 감싸 쓴다.
MATCH_RESULTS_INDEXES = [
    ("idx_mr_week_season",   "match_results(week, season)"),
    ("idx_mr_league_season", "match_results(league_id, season)"),
    ("idx_mr_day_season",    "match_results(day, season)"),
    ("idx_mr_season_score",  "match_results(season, home_score)"),
    ("idx_mr_home_team",     "match_results(home_team_id, season)"),
    ("idx_mr_away_team",     "match_results(away_team_id, season)"),
]


def drop_match_results_indexes(c):
    """연도전환의 벌크 DELETE+INSERT 구간 동안 match_results 인덱스 6개를
    임시로 제거한다. 반드시 rebuild_match_results_indexes()와 짝으로 써야
    하며, 그 사이 구간에서 match_results를 쿼리하는 코드는 인덱스 없이
    돈다는 점을 감안해야 한다(이 구간에 걸리는 SELECT들은 이미 archive로
    걸러져 테이블이 거의 비어있는 상태라 문제 없음 — 설계 노트 참고)."""
    for name, _ in MATCH_RESULTS_INDEXES:
        try:
            c.execute(f"DROP INDEX IF EXISTS {name}")
        except sqlite3.OperationalError:
            pass


def rebuild_match_results_indexes(c):
    """drop_match_results_indexes()로 제거했던 인덱스 6개를 재생성한다."""
    for name, spec in MATCH_RESULTS_INDEXES:
        try:
            c.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {spec}")
        except sqlite3.OperationalError:
            pass


def _summarize_and_prune_archive(conn, seasons=None):
    """[2026-08 신설, 신민용 리포트: "게임.db가 너무 커져서 자동저장(2.3초)
    때문에 렉이 심하다"] match_results_archive의 (league_id,season) 조합별로
    팀 승/무/패/득실을 league_season_standings에 미리 계산해서 저장하고,
    "내 커리어에서 실제로 뛴 적 있는 팀"이 아닌 팀들의 원본 경기 행은
    지운다.

    - world_browser의 "역대 순위표"는 이제부터 league_season_standings를
      먼저 본다(game_engine.get_league_standings 참고) — 순위표 자체는
      원본 경기가 있든 없든 완전히 동일하게 보인다.
    - team_matches_played_in_window()처럼 "그 기간에 실제로 며칠에 경기가
      있었는지" 날짜 단위 원본이 필요한 건 career_entries.team_id(내가
      실제로 몸담았던 팀)에 한해서만이므로, 그 팀들의 원본 행은 그대로
      남긴다 — 이 함수가 지우는 건 "내 커리어와 무관한 나머지 9천여 개
      팀들"의 경기 원본뿐이다(대부분의 용량을 차지하지만 아무도 날짜
      단위로 다시 조회하지 않는 데이터).

    seasons를 넘기면 그 시즌들만(archive_old_seasons가 방금 옮긴 배치),
    None이면 아직 요약이 없는 모든 (league_id,season) 조합을 찾아 처리한다
    (기존에 이미 부풀어있는 세이브를 위한 1회성 전체 정리 — init_db에서
    meta 플래그로 딱 한 번만 실행)."""
    c = conn.cursor()

    if seasons is not None and not seasons:
        return
    season_filter = ""
    params: tuple = ()
    if seasons is not None:
        season_filter = f"AND season IN ({','.join('?' * len(seasons))})"
        params = tuple(seasons)

    # 1) 아직 요약이 없는 (league_id,season) 조합의 요약을 계산해 넣는다.
    # [2026-08 버그수정, 신민용 리포트: "요약INSERT루프만 갑자기 7초"]
    # 예전엔 이 단계를 리그별로 쪼개서 c.execute()를 (보통) 694번 따로
    # 호출했다 — 매번 (league_id,season) 두 값만 바뀌는 거의 동일한 쿼리를
    # 694번 반복 실행한 것. 실측 로그를 보면 같은 규모(리그 694개, 매 시즌
    # 거의 동일한 데이터량)인데도 어떤 시즌은 0.2~0.3초, 어떤 시즌은 7초대로
    # 튀는 등 데이터量과 무관하게 들쭉날쭉했다 — 694번의 개별 파라미터 쿼리를
    # SQLite 쿼리플래너가 그때그때 다르게(인덱스 사용 여부 등) 판단해서
    # 생기는 불안정성으로 보인다. 694번 호출 자체를 없애고 단일 INSERT...
    # SELECT...GROUP BY 쿼리 1번으로 합치면, 반복 호출에 의존하던 이 불안정성
    # 요인 자체가 사라진다(플래너가 한 번만 계획을 세우면 됨).
    _tp0 = time.perf_counter()
    todo = c.execute(
        f"""SELECT DISTINCT mra.league_id, mra.season FROM match_results_archive mra
            WHERE NOT EXISTS (
                SELECT 1 FROM league_season_standings lss
                WHERE lss.league_id=mra.league_id AND lss.season=mra.season)
            {season_filter}""", params).fetchall()
    _tp1 = time.perf_counter()
    if todo:
        not_exists_clause = """NOT EXISTS (
                SELECT 1 FROM league_season_standings lss
                WHERE lss.league_id=mra.league_id AND lss.season=mra.season)"""
        _bulk_params = (*params, *params) if params else ()
        c.execute(
            f"""INSERT OR IGNORE INTO league_season_standings
                   (league_id, season, year, team_id, wins, draws, losses, goals_for, goals_against)
               SELECT league_id, season, MAX(year), team_id,
                      SUM(CASE WHEN gf>ga THEN 1 ELSE 0 END),
                      SUM(CASE WHEN gf=ga THEN 1 ELSE 0 END),
                      SUM(CASE WHEN gf<ga THEN 1 ELSE 0 END),
                      SUM(gf), SUM(ga)
               FROM (
                   SELECT league_id, season, year, home_team_id AS team_id,
                          home_score AS gf, away_score AS ga
                   FROM match_results_archive mra
                   WHERE home_score>=0 {season_filter} AND {not_exists_clause}
                   UNION ALL
                   SELECT league_id, season, year, away_team_id AS team_id,
                          away_score AS gf, home_score AS ga
                   FROM match_results_archive mra
                   WHERE home_score>=0 {season_filter} AND {not_exists_clause}
               )
               GROUP BY league_id, season, team_id""",
            _bulk_params)
    _tp2 = time.perf_counter()

    # 2) 요약이 이미 있는 (league_id,season)에 한해, "내 커리어와 무관한 팀"의
    #    원본 경기 행을 지운다 — career_entries.team_id(내가 실제로 몸담았던
    #    팀들, 승강/이적과 무관하게 영구 불변값)만 원본을 보존한다.
    my_team_ids = {r["team_id"] for r in c.execute(
        "SELECT DISTINCT team_id FROM career_entries WHERE team_id != 0")}
    _tp3 = time.perf_counter()
    keep_clause = ""
    if my_team_ids:
        qmarks = ",".join("?" * len(my_team_ids))
        keep_clause = f"AND home_team_id NOT IN ({qmarks}) AND away_team_id NOT IN ({qmarks})"
    # [2026-08 버그수정, 신민용 리포트: "2년째부터 연도전환에 갑자기 7~8초"]
    # 아래 서브쿼리가 season_filter 없이 "SELECT league_id, season FROM
    # league_season_standings" 전체를 매번 다시 읽고 있었다 — 이 테이블은
    # 시즌이 지날 때마다 리그 수(694개)만큼 계속 불어나는데, 정작 이번
    # DELETE가 지우려는 대상은 방금 처리한 배치(seasons)뿐이다. 서브쿼리에도
    # 같은 season_filter를 걸어 "이번 배치 몫"만 비교하도록 좁힌다 — 시즌이
    # 쌓여도 서브쿼리 크기가 늘 일정해서 더 이상 해마다 느려지지 않는다.
    inner_season_filter = season_filter.replace("AND season", "WHERE season", 1) if season_filter else ""
    c.execute(
        f"""DELETE FROM match_results_archive
            WHERE (league_id, season) IN (
                SELECT league_id, season FROM league_season_standings {inner_season_filter})
            {keep_clause}
            {season_filter}""",
        (*params, *my_team_ids, *my_team_ids, *params) if my_team_ids else (*params, *params))
    _tp4 = time.perf_counter()
    conn.commit()
    _tp5 = time.perf_counter()
    print(f"[PERF]     _summarize_and_prune_archive 세부: todo조회 {_tp1-_tp0:.2f}s"
          f"({len(todo)}건) | 요약INSERT루프 {_tp2-_tp1:.2f}s | my_team조회 {_tp3-_tp2:.2f}s | "
          f"원본DELETE {_tp4-_tp3:.2f}s | commit {_tp5-_tp4:.2f}s")


def compact_existing_match_archive():
    """[2026-08 신설, 신민용 리포트: "20년대는 렉 때문에 플레이가 거의
    불가능"] archive_old_seasons()는 이제부터 시즌을 옮길 때마다 바로
    요약+정리하지만, 그건 '앞으로' 생기는 아카이브에만 적용된다 — 이미
    수백만 행이 쌓여있는 기존 세이브는 그대로다. 1회성으로 전체를 한 번
    훑어서 아직 요약이 없는 모든 (league_id,season)을 요약하고(1개월
    자동저장 배치가 아니라 한 번에 다 처리), 내 커리어와 무관한 팀들의
    원본 경기 행을 정리한다 — meta 플래그로 딱 한 번만 실행."""
    conn = get_conn()
    c = conn.cursor()
    try:
        row = c.execute("SELECT value FROM meta WHERE key='match_archive_compact_v1'").fetchone()
    except Exception:
        row = None
    if row:
        conn.close()
        return
    try:
        n_before = c.execute("SELECT COUNT(*) FROM match_results_archive").fetchone()[0]
        _summarize_and_prune_archive(conn, seasons=None)
        n_after = c.execute("SELECT COUNT(*) FROM match_results_archive").fetchone()[0]
        print(f"[MIGRATE] match_results_archive 1회성 정리: {n_before}행 → {n_after}행")
        # [2026-08] DELETE만으로는 페이지가 "재사용 가능"으로만 표시되고
        # 파일 자체는 안 줄어든다(그래서 flush_to_disk 백업 파일 크기도
        # 그대로였다) — VACUUM으로 실제 파일 크기까지 줄인다. 이 정리로
        # 지워지는 행 수가 워낙 커서(수백만 건) 여기서 한 번 VACUUM하는
        # 비용은 그만한 가치가 있다(실측: 3.46M행 정리 후 VACUUM 0.3초,
        # 이후 자동저장이 2.3초 → 0.3초로 빨라짐).
        conn.execute("VACUUM")
    except Exception as e:
        print("compact_existing_match_archive 오류:", e)
    c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('match_archive_compact_v1','1')")
    conn.commit()
    conn.close()



def archive_old_seasons(current_season):
    """[2026-07 신설, 성능] 진행 중인 시즌(current_season) 이전의 모든
    match_results 행을 match_results_archive로 옮긴다.

    새 시즌 일정을 match_results에 INSERT할 때마다 인덱스 6개가 테이블
    전체 크기에 비례해 느려지는데(실측: 3시즌 누적 52만 행 상태에서 새
    시즌 17만 행 삽입에 2.6초, 시즌이 쌓일수록 계속 나빠짐), 완료된 과거
    시즌을 이 아카이브로 옮겨 match_results를 '이번 시즌 것만' 유지하면
    삽입 비용이 시즌 수와 무관하게 항상 일정해진다.

    world_browser의 역대 순위/우승팀 조회(get_league_standings,
    get_league_standings_for_browser, get_league_champions)는 이미 이
    아카이브 테이블도 함께 보도록 수정되어 있으므로, 화면에 보이는 결과는
    바뀌지 않는다 — 데이터 삭제가 아니라 이동이며, id 값도 그대로 보존한다.

    _process_promotion_relegation이 '방금 끝난 시즌'의 match_results를
    이미 다 읽어들인 뒤(그 함수가 이 호출보다 항상 먼저 실행됨) 호출되므로
    안전하다. INSERT OR IGNORE라 중복 호출돼도(예: 재시도) 에러 없이
    멱등하게 동작한다.

    [2026-08 추가] 옮긴 직후 그 배치(seasons)만 바로 요약+정리
    (_summarize_and_prune_archive)한다 — 매 시즌 아주 조금씩만 처리하므로
    한 번에 몰아서 부담될 일이 없고, 그 덕분에 아카이브가 다시는 예전처럼
    무한정 부풀지 않는다."""
    conn = get_conn()
    c = conn.cursor()
    cols = "id,league_id,week,home_team_id,away_team_id,home_score,away_score,season,year,day"
    # [2026-08 계측 추가, 신민용 리포트: "연도전환 시 아카이브이동만 갑자기
    # 7~8초"] 여태 archive_old_seasons() 통짜 시간만 로그에 찍혀서, 그 안의
    # 어느 세부 단계(과거시즌 조회/이동INSERT/DELETE/요약+정리)가 실제
    # 병목인지 알 수 없었다. 기존 [PERF] 로그와 같은 스타일로 세부 타이머를
    # 추가한다 — 다음에 다시 느려지면 이 로그만으로 바로 원인 함수를 특정.
    _ta0 = time.perf_counter()
    seasons = [r["season"] for r in c.execute(
        "SELECT DISTINCT season FROM match_results WHERE season<?", (current_season,)).fetchall()]
    _ta1 = time.perf_counter()
    c.execute(
        f"""INSERT OR IGNORE INTO match_results_archive({cols})
            SELECT {cols} FROM match_results WHERE season<?""", (current_season,))
    _ta2 = time.perf_counter()
    c.execute("DELETE FROM match_results WHERE season<?", (current_season,))
    _ta3 = time.perf_counter()
    conn.commit()
    _ta4 = time.perf_counter()
    _tsp = 0.0
    if seasons:
        _tsp0 = time.perf_counter()
        _summarize_and_prune_archive(conn, seasons=seasons)
        _tsp = time.perf_counter() - _tsp0
    _tal = _prune_ai_transfer_log(conn, current_season)
    _tvac = _maybe_periodic_vacuum(conn)
    # [2026-09 신설] VACUUM 직후(파일 크기가 확정된 시점)에 mmap 창을 다시
    # 건다 — refresh_mmap_size 정의부 주석 참고.
    _tmm = time.perf_counter()
    _mm = refresh_mmap_size(conn)
    _tmm = time.perf_counter() - _tmm
    _msg = (f"[PERF]   archive_old_seasons 세부: 과거시즌조회 {_ta1-_ta0:.2f}s | "
            f"아카이브INSERT {_ta2-_ta1:.2f}s | match_results DELETE {_ta3-_ta2:.2f}s | "
            f"commit {_ta4-_ta3:.2f}s | 요약+정리 {_tsp:.2f}s | ai_transfer_log정리 {_tal:.2f}s | "
            f"주기VACUUM {_tvac:.2f}s | mmap재설정 {_tmm:.2f}s ({_mm}) | (대상시즌 {seasons})")
    print(_msg)
    # [2026-09] 이 줄도 여태 print로만 나가 live_sim.log에 안 남았다 —
    # 주기VACUUM 비용이 "아카이브이동" 시간에 섞여 보이던 혼선의 원인.
    try:
        from game_engine import _live_debug
        _live_debug(_msg)
    except Exception:
        pass


# [2026-08 신설, 신민용 리포트: "50년 세이브 실측 — ai_transfer_log가
# 152만 행까지 쌓였다"] 이 테이블은 AI 이적 시장 처리(ai_lifecycle.py)가
# 매 시즌 계속 INSERT만 하는 로그성 테이블이라 "최근 N시즌만" 유지하는
# 보존 정책을 도입했었다.
#
# [2026-08 버그수정, 신민용 리포트: "은퇴 선수 기록에서 모든 연도가
# 은퇴 전 마지막 팀 하나로 도배된다"] 위 전제("이걸 SELECT하는 곳이
# 단 한 곳도 없다")가 이후 world_browser.get_ai_player_team_timeline
# (선수 검색 "연도별 기록")이 생기면서 깨졌다 — 그 함수는 정확히 이
# 테이블에서 "그 선수가 실제로 몇 년도에 어느 팀에 있었는지"를
# 재구성하는데, 옛날 행이 통째로 DELETE되어 사라지면 "이적을 한 번도
# 안 한 선수"로 오판해 전체 커리어를 현재/마지막 소속팀 하나로 잘못
# 채워버린다 — 최근 N시즌 안에 이적하지 않은 선수(사실상 은퇴자 전원)가
# 여기 걸린다. 그렇다고 완전 무제한 보존은 원래 문제(50시즌에 152만 행)를
# 다시 불러오므로, DELETE 대신 "화면이 실제로 쓰는 컬럼만 남긴 슬림
# 테이블(ai_transfer_log_archive)로 옮겨 담기"로 바꾼다 — player_name/
# age/ovr, prestige, avg_ovr, transfer_type(코드베이스 어디서도 SELECT
# 안 되는 디버그 전용 컬럼, ai_lifecycle.py의 INSERT만 존재)는 버리고,
# world_browser.py가 실제로 읽는 컬럼(연도/소속팀/포지션/역할/반기여부)
# 만 영구 보존한다. world_browser.py의 관련 SELECT 3곳(get_ai_player_
# team_timeline, get_ai_player_career_history의 상반기 조회,
# _team_ever_player_ids)은 두 테이블을 UNION ALL로 함께 조회하도록
# 맞춰 고쳤다.
AI_TRANSFER_LOG_RETENTION_SEASONS = 5


def _backfill_affiliate_callup_logs_v1():
    """[2026-10 신설, 신민용 리포트: "B팀·II·U21 선수가 1군으로 올라갈 때
    이적 기록이 안 남아 선수 검색에서 그 해 소속이 틀리게 보인다"] 기존
    세이브 1회 보정. game_engine._affiliate_callup_from_child(모팀이 산하팀과
    같은 tier가 되면 산하팀 선수를 1군으로 올림)가 예전엔 소속만 바꾸고
    이적 기록을 안 남겼다 — 선수 검색의 연도별 소속은 이적 기록으로만
    재구성되므로, 그 선수들은 1군에서 뛴 해에도 계속 산하팀으로 보였다.

    찾는 방법: hist.ai_player_season_stats에서 "Y년엔 산하팀 → Y+1년엔 그
    산하팀의 모팀"인데, 그 경계(Y 오프시즌 또는 Y/Y+1 겨울)에 팀이 바뀌는
    이적 기록이 하나도 없는 경우. 이 패턴은 콜업 말고는 만들어지지 않는다
    (10시즌 헤드리스 실측 813건 전부 이 경우).
    기록 연도: 콜업이 Y 시즌 종료 뒤였다면 year=Y(오프시즌 이동). 다만 예전
    코드는 43주 콜업을 시즌 종료 스냅샷보다 먼저 해서, Y+1 시즌을 산하팀
    에서 다 뛰고도 Y+1 시즌 기록이 1군으로 찍힌 경우가 있다 — 그 해 상반기
    포메이션 스냅샷(team_season_lineup_half, 콜업보다 앞)에 산하팀 소속으로
    남아 있으면 그 경우로 보고 year=Y+1로 적는다(그 해 소속은 산하팀으로
    바로잡힌다. 그 해 평점 추정치 자체는 이미 저장된 값이라 그대로다).
    연봉·계약은 당시 값을 알 수 없어 0으로 둔다 — 선수 검색 연봉 줄은
    salary>0 기록만 보므로 직전 계약 표시가 그대로 이어진다."""
    conn = get_conn()
    c = conn.cursor()
    if c.execute("SELECT value FROM meta WHERE key='affiliate_callup_log_backfill_v1'").fetchone():
        conn.close()
        return
    _t0 = time.perf_counter()
    n_ins = 0
    try:
        st = c.execute("SELECT current_season, current_year FROM season_state WHERE id=1").fetchone()
        cands = []
        if st:
            # 산하팀 소속 행을 한 번만 훑고(CROSS JOIN = 바깥 루프 고정),
            # 다음 해 행은 기본키(player_id, year)로 바로 찾는다.
            cands = c.execute(
                """SELECT a.player_id AS pid, a.year AS y0, a.team_id AS child,
                          t.parent_team_id AS parent
                   FROM hist.ai_player_season_stats a
                   CROSS JOIN teams t ON t.id = a.team_id
                   JOIN hist.ai_player_season_stats b
                     ON b.player_id = a.player_id AND b.year = a.year + 1
                    AND b.team_id = t.parent_team_id
                   WHERE t.parent_team_id IS NOT NULL""").fetchall()
        if cands:
            _half_cache = {}

            def _in_half(team_id, year):
                k = (team_id, year)
                if k not in _half_cache:
                    r = c.execute("SELECT slots_json, bench_json FROM hist.team_season_lineup_half "
                                  "WHERE team_id=? AND year=?", k).fetchone()
                    ids = set()
                    if r:
                        for x in (_lineup_pack.loads(r[0], team_id, year, "slots_json", half=True)
                                  + _lineup_pack.loads(r[1], team_id, year, "bench_json", half=True)):
                            if x.get("id") is not None:
                                ids.add(x["id"])
                    _half_cache[k] = ids
                return _half_cache[k]

            rows = []
            for cd in cands:
                pid, y0 = cd["pid"], cd["y0"]
                # 이미 "그 경계에서 모팀으로 들어온" 기록(정식 이적·임대 복귀 등)이
                # 있으면 콜업이 아니다. 다음 시즌 끝(y0+1 오프시즌)의 기록은 그
                # 다음 해 이동이라 여기 해당하지 않는다 — 그걸 설명으로 치면
                # "콜업 후 1군에서 다시 팔린" 선수가 빠져서, 콜업 전 해들까지
                # 1군 소속으로 보이게 된다.
                expl = c.execute(
                    """SELECT 1 FROM (
                         SELECT year, is_mid_season, from_team_id, to_team_id FROM ai_transfer_log WHERE player_id=?
                         UNION ALL
                         SELECT year, is_mid_season, from_team_id, to_team_id FROM ai_transfer_log_archive WHERE player_id=?)
                       WHERE to_team_id=? AND from_team_id != to_team_id
                         AND ((is_mid_season=0 AND year=?) OR (is_mid_season=1 AND year IN (?, ?)))
                       LIMIT 1""", (pid, pid, cd["parent"], y0, y0, y0 + 1)).fetchone()
                if expl:
                    continue
                log_year = y0 + 1 if pid in _in_half(cd["child"], y0 + 1) else y0
                p = c.execute("SELECT name, position FROM ai_players WHERE id=?", (pid,)).fetchone() or \
                    c.execute("SELECT name, position FROM ai_players_retired WHERE id=?", (pid,)).fetchone()
                season = st["current_season"] - (st["current_year"] - log_year)
                rows.append((season, log_year, pid, (p["name"] if p else "") or "",
                             (p["position"] if p else "") or "", 0, 0, cd["child"], cd["parent"],
                             0, 0, 0.0, 0.0, "1군 콜업", 0, "", 0, 0, 0, 0, 0))
            # ── 2번째 패턴: 시즌 끝에 콜업되자마자 같은 오프시즌(또는 다음
            # 겨울)에 1군에서 다시 팔린 경우 — 시즌 기록상 1군에 있던 해가
            # 없어서 위 조회로는 안 잡힌다. "Y년 산하팀 → 그 다음 첫 이동
            # 기록이 모팀에서 출발"이면 그 사이에 콜업이 있었던 것이다.
            #  (world_browser의 이적기록 정렬이 같은 오프시즌 안에서 1군
            #   콜업을 맨 앞에 두므로, 나중에 추가되는 이 기록도 판매보다
            #   먼저 적용된다.)
            _done = {(r[2], r[1]) for r in rows}   # (player_id, log_year)
            # 모팀에서 "나가는" 이동 기록에서 출발한다(산하팀 시즌 행 전체를
            # 훑는 것보다 훨씬 적다 — from_team_id 인덱스 사용). 그 이동이
            # 적용되는 해(E)의 직전 시즌(E-1)에 그 선수가 이 모팀의 산하팀
            # 소속이었고, 같은 경계(E)에 모팀으로 들어온 기록이 없으면 그 사이
            # 콜업이 있었던 것이다.
            _child_parent = {r[0]: r[1] for r in c.execute(
                "SELECT id, parent_team_id FROM teams WHERE parent_team_id IS NOT NULL")}
            _parents = sorted(set(_child_parent.values()))
            outs = []
            for _i in range(0, len(_parents), 500):
                _ch = _parents[_i:_i + 500]
                _ph = ",".join("?" * len(_ch))
                for _tbl in ("ai_transfer_log", "ai_transfer_log_archive"):
                    outs += c.execute(
                        f"SELECT player_id, year, is_mid_season, from_team_id, to_team_id "
                        f"FROM {_tbl} WHERE from_team_id IN ({_ph}) AND to_team_id != from_team_id",
                        _ch).fetchall()
            for o in outs:
                pid, par_ = o["player_id"], o["from_team_id"]
                E = o["year"] if o["is_mid_season"] else o["year"] + 1
                y0 = E - 1
                if (pid, y0) in _done:
                    continue
                sr = c.execute("SELECT team_id FROM hist.ai_player_season_stats "
                               "WHERE player_id=? AND year=?", (pid, y0)).fetchone()
                if not sr or _child_parent.get(sr["team_id"]) != par_:
                    continue
                into = c.execute(
                    """SELECT 1 FROM (
                         SELECT year, is_mid_season, from_team_id, to_team_id FROM ai_transfer_log WHERE player_id=?
                         UNION ALL
                         SELECT year, is_mid_season, from_team_id, to_team_id FROM ai_transfer_log_archive WHERE player_id=?)
                       WHERE to_team_id=? AND from_team_id != to_team_id
                         AND ((is_mid_season=0 AND year=?) OR (is_mid_season=1 AND year=?))
                       LIMIT 1""", (pid, pid, par_, y0, E)).fetchone()
                if into:
                    continue
                p = c.execute("SELECT name, position FROM ai_players WHERE id=?", (pid,)).fetchone() or \
                    c.execute("SELECT name, position FROM ai_players_retired WHERE id=?", (pid,)).fetchone()
                season = st["current_season"] - (st["current_year"] - y0)
                rows.append((season, y0, pid, (p["name"] if p else "") or "",
                             (p["position"] if p else "") or "", 0, 0, sr["team_id"], par_,
                             0, 0, 0.0, 0.0, "1군 콜업", 0, "", 0, 0, 0, 0, 0))
                _done.add((pid, y0))
            # ── 3번째 패턴: 시즌 끝에 콜업된 뒤 더 이동이 없는 경우(그대로
            # 1군에 있거나 그 오프시즌에 은퇴) — 이동 기록이 아예 없으면
            # 선수 검색은 현재(은퇴 시 마지막) 팀으로 모든 해를 채워서,
            # 산하팀에서 뛴 해들까지 1군으로 보였다. "마지막 시즌 기록은
            # 산하팀인데 지금(마지막) 팀은 그 모팀"이고 그 시즌 뒤의 이동
            # 기록이 없으면 그 시즌 끝에 콜업된 것이다.
            _now_team = dict(c.execute("SELECT id, team_id FROM ai_players").fetchall())
            for _k, _v in c.execute("SELECT id, last_team_id FROM ai_players_retired").fetchall():
                _now_team.setdefault(_k, _v)
            _par_ids = set(_child_parent.values())
            for pid, tnow in _now_team.items():
                if tnow not in _par_ids:
                    continue
                last = c.execute("SELECT year, team_id FROM hist.ai_player_season_stats "
                                 "WHERE player_id=? ORDER BY year DESC LIMIT 1", (pid,)).fetchone()
                if not last or _child_parent.get(last["team_id"]) != tnow:
                    continue
                y0 = last["year"]
                if (pid, y0) in _done:
                    continue
                after = c.execute(
                    """SELECT 1 FROM (
                         SELECT year, is_mid_season, from_team_id, to_team_id FROM ai_transfer_log WHERE player_id=?
                         UNION ALL
                         SELECT year, is_mid_season, from_team_id, to_team_id FROM ai_transfer_log_archive WHERE player_id=?)
                       WHERE from_team_id != to_team_id
                         AND ((is_mid_season=0 AND year>=?) OR (is_mid_season=1 AND year>?))
                       LIMIT 1""", (pid, pid, y0, y0)).fetchone()
                if after:
                    continue
                p = c.execute("SELECT name, position FROM ai_players WHERE id=?", (pid,)).fetchone() or \
                    c.execute("SELECT name, position FROM ai_players_retired WHERE id=?", (pid,)).fetchone()
                season = st["current_season"] - (st["current_year"] - y0)
                rows.append((season, y0, pid, (p["name"] if p else "") or "",
                             (p["position"] if p else "") or "", 0, 0, last["team_id"], tnow,
                             0, 0, 0.0, 0.0, "1군 콜업", 0, "", 0, 0, 0, 0, 0))
                _done.add((pid, y0))
            # ── 4번째 패턴: 이적(또는 임대)으로 산하팀에 들어온 뒤 콜업된 경우 —
            # 위 1번은 "산하팀 시즌 → 다음 시즌 모팀"만 보므로, 산하팀에 들어온
            # 바로 그 시즌 끝에 콜업돼(옛 코드는 스냅샷보다 먼저 콜업) 시즌
            # 기록상 산하팀 시즌이 하나도 없으면 안 잡혔다. "산하팀으로 들어온
            # 기록 → 다음 이동 기록 전까지의 시즌 중 모팀 소속 시즌"이 있으면
            # 그 사이 콜업이 있었던 것이다. 콜업 연도는 1번과 같은 규칙(그 해
            # 상반기 명단에 산하팀으로 있으면 그 해 끝, 아니면 그 전 해 끝 —
            # 단 산하팀에 들어온 오프시즌보다 앞설 수는 없다).
            _child_ids = sorted(_child_parent)
            _into = set()
            for _i in range(0, len(_child_ids), 500):
                _ch = _child_ids[_i:_i + 500]
                _ph = ",".join("?" * len(_ch))
                for _tbl in ("ai_transfer_log", "ai_transfer_log_archive"):
                    for r in c.execute(
                            f"SELECT player_id FROM {_tbl} WHERE to_team_id IN ({_ph}) "
                            f"AND from_team_id != to_team_id", _ch).fetchall():
                        _into.add(r["player_id"])
            for pid in _into:
                lg = c.execute(
                    """SELECT id, year, is_mid_season, from_team_id, to_team_id, transfer_type
                       FROM ai_transfer_log WHERE player_id=?
                       UNION ALL
                       SELECT id, year, is_mid_season, from_team_id, to_team_id, transfer_type
                       FROM ai_transfer_log_archive WHERE player_id=?""", (pid, pid)).fetchall()
                lg = sorted(lg, key=lambda r: ((r["year"] if r["is_mid_season"] else r["year"] + 1),
                                               r["is_mid_season"],
                                               0 if r["transfer_type"] == "1군 콜업" else 1, r["id"]))
                lg = [r for r in lg if r["from_team_id"] != r["to_team_id"]]
                stats_p = dict(c.execute("SELECT year, team_id FROM hist.ai_player_season_stats "
                                         "WHERE player_id=?", (pid,)).fetchall())
                if not stats_p:
                    continue
                for _j, L in enumerate(lg):
                    C = L["to_team_id"]
                    P = _child_parent.get(C)
                    if not P:
                        continue
                    E = L["year"] if L["is_mid_season"] else L["year"] + 1
                    _nx = lg[_j + 1] if _j + 1 < len(lg) else None
                    _y_end = ((_nx["year"] if _nx["is_mid_season"] else _nx["year"] + 1) - 1
                              if _nx else max(stats_p))
                    if _nx is not None and _nx["is_mid_season"]:
                        _y_end = _nx["year"] - 1   # 겨울 이동이 있는 해는 다음 구간 소속
                    for y in range(E, _y_end + 1):
                        if stats_p.get(y) != P:
                            continue
                        # 콜업은 산하팀에 들어온 시즌(E) 이후의 시즌 끝에만 있을 수 있다.
                        log_year = y if (pid in _in_half(C, y) or y - 1 < E) else y - 1
                        if (pid, log_year) not in _done:
                            p = c.execute("SELECT name, position FROM ai_players WHERE id=?", (pid,)).fetchone() or \
                                c.execute("SELECT name, position FROM ai_players_retired WHERE id=?", (pid,)).fetchone()
                            season = st["current_season"] - (st["current_year"] - log_year)
                            rows.append((season, log_year, pid, (p["name"] if p else "") or "",
                                         (p["position"] if p else "") or "", 0, 0, C, P,
                                         0, 0, 0.0, 0.0, "1군 콜업", 0, "", 0, 0, 0, 0, 0))
                            _done.add((pid, log_year))
                        break
            if rows:
                # 오래된 시즌 행도 일단 원본 표에 넣는다 — 다음 연도전환의
                # _prune_ai_transfer_log가 다른 행과 똑같이 archive로 옮긴다
                # (archive에 직접 넣으면 id 충돌 처리를 따로 해야 한다).
                c.executemany(
                    """INSERT INTO ai_transfer_log(
                        season, year, player_id, player_name, player_position, player_age, player_ovr,
                        from_team_id, to_team_id, from_team_prestige, to_team_prestige,
                        from_team_avg_ovr, to_team_avg_ovr, transfer_type, is_mid_season, player_role,
                        fee, is_loan, loan_return_year, salary, contract_end_year)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", rows)
                n_ins = len(rows)
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('affiliate_callup_log_backfill_v1', '1')")
        conn.commit()
        print(f"[MIGRATE] 산하팀 1군 콜업 이적기록 보정 {n_ins}건 "
              f"({time.perf_counter() - _t0:.2f}s)")
    except Exception as _e:
        conn.rollback()
        print(f"[MIGRATE] 산하팀 1군 콜업 이적기록 보정 실패(다음 실행 때 재시도): {_e}")
    conn.close()


def _prune_ai_transfer_log(conn, current_season) -> float:
    """ai_transfer_log에서 (current_season - 보존시즌수) 이전 행을
    ai_transfer_log_archive(슬림 컬럼만)로 옮기고 원본에서는 삭제.
    archive_old_seasons와 같은 타이밍(연도전환)에 호출되며, 반환값은
    소요 시간(초) — [PERF] 로그용."""
    _t0 = time.perf_counter()
    c = conn.cursor()
    _cutoff = current_season - AI_TRANSFER_LOG_RETENTION_SEASONS
    from records import past_records as _past
    if _past.is_split(c):      # [2026-12-25] 보관표가 기록 DB에 있다 — 디스크에 확정·대조한 뒤에만 본 DB에서 지운다
        _past.archive_transfers(conn, _cutoff, "id, season, year, player_id, from_team_id, to_team_id, player_position, player_role, "
                                "is_mid_season, is_loan, salary, transfer_type, fee, contract_end_year, loan_return_year")
        return time.perf_counter() - _t0
    if _cutoff > 0:
        c.execute(
            """INSERT OR IGNORE INTO ai_transfer_log_archive(
                id, season, year, player_id, from_team_id, to_team_id,
                player_position, player_role, is_mid_season, is_loan, salary, transfer_type, fee,
                contract_end_year, loan_return_year)
               SELECT id, season, year, player_id, from_team_id, to_team_id,
                      player_position, player_role, is_mid_season, is_loan, salary, transfer_type, fee,
                      contract_end_year, loan_return_year
               FROM ai_transfer_log WHERE season<?""", (_cutoff,))
        c.execute("DELETE FROM ai_transfer_log WHERE season<?", (_cutoff,))
        conn.commit()
    return time.perf_counter() - _t0


# [2026-08 신설, 신민용 리포트: "이거 길게 가면(한 세이브를 오래 플레이하면)
# 렉이 심해진다"] "새 게임" 반복 사이클(reset_game_data)만이 아니라, 한
# 세이브를 계속 이어가는 경우도 매 시즌 archive_old_seasons의 대량
# DELETE+INSERT가 쌓이면서 파일 내부 페이지 단편화가 생긴다 — 실측
# (10시즌 헤드리스 추적): match_results 단편화가 시즌1 14%→시즌4 43%까지
# 빠르게 오르고, 이후 시즌10까지는 34~40% 선에서 계속 오르내리며 정체된다
# (한 세이브 안에서는 "새 게임" 반복 때처럼 끝없이 계속 불어나진 않지만,
# 30~40%대에서 계속 머물러 있는 것 자체가 이미 상당한 성능 손실이다).
# 매 시즌 VACUUM을 돌리면 그 비용(이 DB 크기 기준 약 0.8~1초)이 매년
# 누적되어 배보다 배꼽이 커지므로, meta 테이블에 "마지막 VACUUM 이후
# 지난 시즌 수"를 세어뒀다가 VACUUM_SEASON_INTERVAL(5)시즌마다 한 번만
# 돌린다 — 단편화가 정체 구간(30~40%)에 도달하기 전에 주기적으로
# 털어내면서도, 매 시즌 비용을 추가하지 않는다.
VACUUM_SEASON_INTERVAL = 5


def _maybe_periodic_vacuum(conn) -> float:
    """archive_old_seasons()가 매 시즌 전환 시 호출. meta.seasons_since_vacuum
    카운터를 증가시키고, VACUUM_SEASON_INTERVAL에 도달하면 VACUUM을 돌리고
    카운터를 0으로 리셋한다. 반환값은 이번 호출에서 실제로 VACUUM을 도는 데
    걸린 시간(초) — 안 돌았으면 0.0(archive_old_seasons의 [PERF] 로그용).

    [2026-08 DB 분리] bare VACUUM은 'main'(game.db) 스키마만 정리한다 —
    ai_player_ovr_history/ai_player_position_history가 이제 hist(별도
    파일 history.db)에 살고, 여기도 match_results와 똑같이 매 시즌
    INSERT OR REPLACE가 쌓이는 표라 안 돌보면 같은 단편화 문제가 그대로
    재현된다. main과 같은 주기로 hist도 같이 정리한다."""
    c = conn.cursor()
    row = c.execute("SELECT value FROM meta WHERE key='seasons_since_vacuum'").fetchone()
    try:
        n = int(row["value"]) + 1 if row and row["value"] else 1
    except (TypeError, ValueError):
        n = 1
    if n < VACUUM_SEASON_INTERVAL:
        c.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('seasons_since_vacuum', ?)",
                  (str(n),))
        conn.commit()
        return 0.0
    # [2026-09 성능, 신민용 50년 로그: 2018년 주기VACUUM 13.0s, 2048년 61.3s
    # — 연도전환 총 99.4초의 대부분] VACUUM 비용은 파일 크기에 비례해서
    # 커지는데, 정작 회수할 공간(프리리스트)이 거의 없으면 통째로 다시 쓰고
    # 끝나는 셈이다. 스키마별로 "회수 가능 비율"을 먼저 보고, 눈에 띄게
    # 쌓였을 때만 돈다(쌓였으면 예전과 똑같이 돈다). 판단 근거를 남기려고
    # 비율을 로그에 같이 찍는다 — 장기 세이브에서 이 수치를 보고 임계값을
    # 다시 조정할 수 있다.
    _VAC_MIN_FREE_RATIO = 0.05
    def _free_ratio(schema):
        try:
            pc = conn.execute(f"PRAGMA {schema}.page_count").fetchone()[0] or 0
            fl = conn.execute(f"PRAGMA {schema}.freelist_count").fetchone()[0] or 0
        except sqlite3.OperationalError:
            return None, 0, 0
        return (fl / pc if pc else 0.0), pc, fl
    _tv0 = time.perf_counter()
    _vac_note = []
    for _schema in ("main", "hist"):
        _ratio, _pc, _fl = _free_ratio(_schema)
        if _ratio is None:
            continue
        if _ratio < _VAC_MIN_FREE_RATIO:
            _vac_note.append(f"{_schema} 건너뜀(회수가능 {_ratio*100:.1f}%)")
            continue
        try:
            conn.execute("VACUUM" if _schema == "main" else "VACUUM hist")
            _vac_note.append(f"{_schema} 실행(회수가능 {_ratio*100:.1f}%)")
        except sqlite3.OperationalError:
            _vac_note.append(f"{_schema} 실패(건너뜀)")
    _history_log(f"[PERF]   주기VACUUM 판정: {' | '.join(_vac_note) if _vac_note else '대상 없음'}")
    _tv1 = time.perf_counter()
    c.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('seasons_since_vacuum', '0')")
    conn.commit()
    return _tv1 - _tv0


# [2026-09 신설, 성능 감사 후속 — 실측으로 확인된 "한 번 실행 안에서만
# 누적되는 저하"] _calc_mmap_size는 여태 _new_raw_conn()에서 '접속하는 그
# 순간의 파일 크기' 기준으로 딱 한 번만 걸렸다. 그런데 history.db는 게임을
# 켜 둔 채 시즌을 넘길 때마다 계속 커진다(실측 연 +26MB) — 즉 앱을 켠
# 시점에 잡아둔 mmap 창을 실행 도중 파일이 추월하고, 추월당한 뒤로는 그
# 초과분(=이번 시즌에 막 쓴 가장 뜨거운 페이지)이 mmap 밖으로 밀려난다.
#
# live_sim.log 실측이 정확히 이 모양이었다 — 한 번의 연속 실행 안에서
# 시즌전환이 44→58초로 단조 증가하는데 앱을 껐다 켜면 47초로 되돌아오고,
# 5시즌 주기 VACUUM으로는 회복되지 않는다(mmap_size는 파일 단편화가 아니라
# 커넥션 설정이라 VACUUM이 건드릴 수 없다). 같은 구간에서 hist를 전혀 안
# 건드리는 파워랭킹만 1.7초로 평평한 것도 이 진단과 일치한다.
#
# 해결: 시즌 전환마다 현재 파일 크기로 다시 계산해 건다. mmap_size는
# 파일 포맷과 무관한 '연결별 읽기 성능 힌트'라 값이 바뀌어도 데이터·로직·
# 결과에 영향이 전혀 없고(SQLite가 실패하면 조용히 일반 I/O로 폴백),
# 비용도 PRAGMA 한 줄이라 사실상 0이다.
def refresh_mmap_size(conn=None) -> str:
    """main/hist의 mmap_size를 현재 파일 크기 기준으로 다시 건다.
    반환값은 [PERF] 로그용 요약 문자열."""
    if conn is None:
        conn = get_conn()
    _parts = []
    for _schema, _path in (("main", DB_PATH), ("hist", _history_db_path())):
        try:
            _want = _calc_mmap_size(_path)
            conn.execute("PRAGMA %s.mmap_size=%d" % (_schema, _want))
            _parts.append("%s %dMB" % (_schema, _want // (1024 * 1024)))
        except sqlite3.OperationalError:
            pass
    return " | ".join(_parts)


def repair_duplicate_season_schedules():
    """[2026-07 버그 수정, 신민용 리포트: "2001년엔 14팀인데 2002년엔
    17팀으로 뜬다"] _generate_all_league_schedules()가 예전엔 완료돼
    아카이브로 넘어간 과거 시즌을 '이번 시즌 것만 있다'고 잘못 가정해
    완비 여부를 판정했다 — 그 버그 때문에 이미 끝난 시즌인데도 다른 팀
    구성으로 새 일정을 통째로 또 깔아버린 적이 있었다(그 원인 자체는
    _generate_all_league_schedules에서 이미 고쳐짐 — 아카이브+라이브
    합산 카운트로 완비 여부를 판정하도록 수정됨). 하지만 그 버그가
    고쳐지기 전에 이미 생겨버린 '유령 일정'(같은 league_id+season에
    결과가 하나도 안 채워진(-1,-1) 채로 남아있는, 실제 팀 구성과 다른
    중복 스케줄 뭉치)은 세이브 파일에 이미 저장돼 있어서, 코드를
    고쳐도 역대 기록 화면의 팀 수 집계는 계속 부풀어 보인다.

    이 함수는 1회성으로 그런 '유령 뭉치'만 정확히 골라 삭제한다:
      - 같은 (league_id, season) 안에서 같은 날짜(day)에 같은 팀이
        두 번 이상 등장하면(정상 라운드로빈이면 불가능) 중복 스케줄이
        겹쳐 있다는 확실한 신호.
      - 그중 결과가 전혀 기록되지 않은(all -1,-1) 쪽과, 팀 구성 자체가
        완료된(결과가 있는) 쪽과 다른 경우에만 유령으로 판정해 삭제한다.
      - 실제로 경기가 하나라도 진행된 데이터, 혹은 팀 구성이 동일해서
        그냥 '진행 중인 정상 시즌'인 경우는 절대 건드리지 않는다.
    """
    conn = get_conn()
    c = conn.cursor()
    try:
        row = c.execute("SELECT value FROM meta WHERE key='dup_season_repair_v1'").fetchone()
    except Exception:
        row = None
    if row:
        conn.close()
        return
    removed_total = 0
    try:
        for table in ("match_results", "match_results_archive"):
            groups = c.execute(
                f"SELECT DISTINCT league_id, season FROM {table} WHERE day IS NOT NULL"
            ).fetchall()
            for g in groups:
                lid, season = g["league_id"], g["season"]
                rows = c.execute(
                    f"SELECT id, day, home_team_id, away_team_id, home_score FROM {table} "
                    f"WHERE league_id=? AND season=? AND day IS NOT NULL",
                    (lid, season)).fetchall()
                if not rows:
                    continue
                day_team_count: dict = {}
                for r in rows:
                    for tid in (r["home_team_id"], r["away_team_id"]):
                        key = (r["day"], tid)
                        day_team_count[key] = day_team_count.get(key, 0) + 1
                if not any(v > 1 for v in day_team_count.values()):
                    continue   # 중복 신호 없음 — 정상 데이터, 스킵
                unplayed_ids = [r["id"] for r in rows if r["home_score"] == -1]
                played_ids   = [r["id"] for r in rows if r["home_score"] != -1]
                if not played_ids or not unplayed_ids:
                    continue   # 한쪽이 아예 없으면 그냥 진행중/미시작 시즌
                played_teams = {t for r in rows if r["home_score"] != -1
                                for t in (r["home_team_id"], r["away_team_id"])}
                unplayed_teams = {t for r in rows if r["home_score"] == -1
                                  for t in (r["home_team_id"], r["away_team_id"])}
                if played_teams == unplayed_teams:
                    continue   # 팀 구성 동일 = 그냥 진행 중인 정상 시즌
                ph = ",".join("?" * len(unplayed_ids))
                c.execute(f"DELETE FROM {table} WHERE id IN ({ph})", unplayed_ids)
                removed_total += len(unplayed_ids)
        c.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('dup_season_repair_v1',?)",
                  (str(removed_total),))
        conn.commit()
        if removed_total:
            print(f"[repair] 중복 유령 시즌 일정 {removed_total}건 정리 완료")
    except Exception as e:
        print("repair_duplicate_season_schedules 실패:", e)
        conn.rollback()
    finally:
        conn.close()


def repair_stray_intl_is_my_flags():
    """[2026-07 버그 수정, 신민용 리포트: "호주/앙골라 복수국적인데 호주를
    선택했는데 커리어에 앙골라 대륙컵 경기도 같이 기록됨"]

    복수국적 대회는 발탁창을 띄우기 전(선택 대기, my_selected=3)에도
    intl_matches.is_my=1이 후보국 경기에 미리 찍혀 있다. 실제 선택 시
    다른 후보 대회는 my_selected=2로 닫히는데, 그 대회의 is_my는 예전
    코드에선 그대로 1로 남았다(원인 자체는 intl_engine.choose_national_team
    / _close_other_pending_when_committed에서 이미 고쳐짐 — 이제 선택
    시점에 is_my도 함께 0으로 정리된다). 하지만 그 버그가 고쳐지기
    전에 이미 선택을 마친 기존 세이브에는 '선택 안 한 나라' 대회의
    is_my=1이 그대로 남아있어, 계속 커리어 로그에 잘못 기록된다.

    이 함수는 1회성으로 my_selected가 1이 아닌(출전 확정 안 된) 대회에
    남아있는 is_my=1을 전부 0으로 되돌린다 — 실제 출전 확정(my_selected=1)
    대회는 절대 건드리지 않는다."""
    conn = get_conn()
    c = conn.cursor()
    try:
        row = c.execute("SELECT value FROM meta WHERE key='intl_ismy_repair_v1'").fetchone()
    except Exception:
        row = None
    if row:
        conn.close()
        return
    removed = 0
    try:
        stray_ids = [r["id"] for r in c.execute(
            """SELECT id FROM intl_tournaments WHERE my_selected != 1"""
        ).fetchall()]
        if stray_ids:
            ph = ",".join("?" * len(stray_ids))
            cur = c.execute(
                f"SELECT COUNT(*) as n FROM intl_matches WHERE tournament_id IN ({ph}) AND is_my=1",
                stray_ids)
            removed = cur.fetchone()["n"]
            c.execute(
                f"UPDATE intl_matches SET is_my=0 WHERE tournament_id IN ({ph}) AND is_my=1",
                stray_ids)
        c.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('intl_ismy_repair_v1',?)",
                  (str(removed),))
        conn.commit()
        if removed:
            print(f"[repair] 복수국적 미선택국 is_my 오염 {removed}건 정리 완료")
    except Exception as e:
        print("repair_stray_intl_is_my_flags 실패:", e)
        conn.rollback()
    finally:
        conn.close()


def _migrate_history_tables():
    """[2026-08 신설, 전체 최적화 감사 중 발견] 선수 연도별 이력 2표
    (ai_player_ovr_history / ai_player_position_history)를 한 번만 손봐서
    (1) 고아행 정리 (2) WITHOUT ROWID 재구축 을 동시에 처리한다.
    meta 플래그로 세이브당 딱 1회만 돌고, 그 뒤로는 SELECT 한 번으로 끝난다.

    ── (1) 고아행 정리 ────────────────────────────────────────
    ai_player_position_history가 reset_game_data()의 삭제 목록에서 빠져
    있었다(쌍둥이 표인 ai_player_ovr_history는 들어 있었음 — 이 프로젝트에서
    반복돼온 "새 표를 삭제 목록에 넣는 걸 깜빡함" 패턴). 그래서 은퇴 후
    새 게임을 시작해도 이전 판의 포지션 이력이 통째로 남았고, 새 게임을
    반복할 때마다 이 표만 계속 불어났다. 실측 세이브 기준 7,344,610행 중
    7,064,538행(96%)이 아래 세 번째 범주였다:

        ai_player_position_history의 player_id
          ├─ ai_players에 있음          → 현역 선수    → 보존
          ├─ ai_players_retired에 있음  → 은퇴 선수    → 보존(은퇴 선수 검색용)
          └─ 둘 다 없음                 → 과거 판 선수 → 삭제 대상

    은퇴 선수 이력은 "선수 검색 > 은퇴" 기능이 실제로 읽는 정상 데이터라
    반드시 보존한다 — 삭제 대상은 어떤 선수 레코드에도 연결되지 않는
    고아행뿐이다. ai_players.id는 AUTOINCREMENT라 재사용되지 않으므로
    이 행들이 현재 게임 화면에 잘못 뜨고 있던 것은 아니지만, 인메모리
    DB 전체 크기를 키워 게임 시작 로딩과 자동저장(4주마다 flush_to_disk)을
    계속 느리게 만들고 있었다(실측: 로딩 1.30s→0.04s, 자동저장 1.66s→0.32s).

    ── (2) WITHOUT ROWID 재구축 ──────────────────────────────
    두 표 모두 (player_id, year) 복합 PK로만 읽고 쓰는 순수 키-값 아카이브라,
    일반(rowid) 테이블이면 데이터 B-tree와 PK 유니크 인덱스를 2벌 유지하게
    된다(실측: ovr 쪽 데이터 4.5MB + 자동 인덱스 4.7MB). WITHOUT ROWID면
    PK 자체가 저장 순서가 되어 인덱스가 사라지고, 매 시즌 전환의
    INSERT OR REPLACE 26만 건도 B-tree 한 개만 갱신하면 된다. 두 표에
    rowid를 참조하는 코드가 없음을 전수 확인했다(조회 결과·쿼리 문법 동일).

    DELETE 대신 "보존할 행만 새 표에 복사 → 원본 DROP → RENAME" 방식을
    쓰는 이유: 삭제 대상이 96%라 지울 행을 하나씩 지우는 것보다 남길
    행(28만)만 옮기는 쪽이 훨씬 싸다(실측 10.9s → 2.3s). 재구축이라
    WITHOUT ROWID 전환도 같은 작업 안에서 공짜로 같이 끝난다."""
    conn = get_conn(); c = conn.cursor()
    try:
        done = c.execute(
            "SELECT value FROM meta WHERE key='history_tables_migrated_v1'").fetchone()
    except sqlite3.OperationalError:
        return
    if done and done["value"] == "1":
        return

    import time as _t_mig
    _t0 = _t_mig.perf_counter()
    for tbl, cols, coldef in (
            ("ai_player_ovr_history", "player_id, year, ovr",
             "player_id INTEGER, year INTEGER, ovr INTEGER"),
            ("ai_player_position_history", "player_id, year, position, role",
             "player_id INTEGER, year INTEGER, position TEXT, role TEXT DEFAULT ''")):
        try:
            # 이미 WITHOUT ROWID이고 고아행도 없으면(=신규 세이브) 건너뛴다.
            sql_row = c.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (tbl,)).fetchone()
            if not sql_row:
                continue
            already_wr = "WITHOUT ROWID" in (sql_row["sql"] or "").upper()
            orphans = c.execute(
                f"""SELECT COUNT(*) AS n FROM {tbl} h
                    WHERE NOT EXISTS(SELECT 1 FROM ai_players p WHERE p.id = h.player_id)
                      AND NOT EXISTS(SELECT 1 FROM ai_players_retired r WHERE r.id = h.player_id)"""
            ).fetchone()["n"]
            if already_wr and orphans == 0:
                continue
            c.execute(f"DROP TABLE IF EXISTS _mig_{tbl}")
            c.execute(f"CREATE TABLE _mig_{tbl}({coldef}, "
                      f"PRIMARY KEY(player_id, year)) WITHOUT ROWID")
            c.execute(
                f"""INSERT INTO _mig_{tbl}({cols})
                    SELECT {cols} FROM {tbl} h
                    WHERE EXISTS(SELECT 1 FROM ai_players p WHERE p.id = h.player_id)
                       OR EXISTS(SELECT 1 FROM ai_players_retired r WHERE r.id = h.player_id)""")
            kept = c.execute(f"SELECT COUNT(*) AS n FROM _mig_{tbl}").fetchone()["n"]
            c.execute(f"DROP TABLE {tbl}")
            c.execute(f"ALTER TABLE _mig_{tbl} RENAME TO {tbl}")
            print(f"[MIGRATE] {tbl}: 고아행 {orphans:,}행 정리, {kept:,}행 보존"
                  f"{' (+WITHOUT ROWID 전환)' if not already_wr else ''}")
        except sqlite3.OperationalError as e:
            # 어느 한 표가 실패해도 게임 실행 자체를 막지 않는다(다음 실행에 재시도).
            print(f"[MIGRATE] {tbl} 건너뜀: {e}")
            try: c.execute(f"DROP TABLE IF EXISTS _mig_{tbl}")
            except sqlite3.OperationalError: pass
            conn.commit()
            return
    c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('history_tables_migrated_v1','1')")
    conn.commit()
    # DROP만으로는 비워진 페이지가 DB 안에 "빈 자리"로 남고, flush_to_disk()의
    # backup API는 그 빈 페이지까지 그대로 파일로 복사한다 — 자동저장 시간이
    # 안 줄어드는 원인이 되므로 여기서 한 번 정리한다(reset_game_data가
    # 대량 DELETE 뒤에 VACUUM을 도는 것과 같은 이유·같은 방식).
    try:
        conn.execute("VACUUM")
    except sqlite3.OperationalError:
        pass
    print(f"[MIGRATE] 선수 이력 표 재구축 완료 {_t_mig.perf_counter()-_t0:.2f}s")


def _migrate_history_pk_year_first():
    """[2026-09 신설, 신민용 승인: "history.db가 성장할수록 계속 악화되는
    구조를 평탄화하는 구조적 최적화"] hist의 선수/팀 이력 7표를
    PRIMARY KEY(player_id/team_id, year, ...) → PRIMARY KEY(year,
    player_id/team_id, ...)로 재구축한다. meta 플래그로 세이브당 딱 1회만 돈다.

    [2026-09 v2, 신민용 리포트: "들어갈 때랑 끌 때 데이터가 많으면 시간이
    걸린다(30년 vs 5년)"] 최초 버전(v1)은 아래 이유로 4표(선수 단위 아카이브)
    만 다뤘는데, load_from_disk() 직후 매번 도는 _repair_future_hist_data()가
    "DELETE FROM hist.{표} WHERE year > ?"를 돌리는 11개 표 목록
    (_HIST_YEAR_TABLES_FOR_REPAIR) 안에 이 4표와 완전히 같은 구조(WITHOUT
    ROWID, PRIMARY KEY(id, year), 시즌마다 한 번씩만 INSERT되는 순수
    아카이브)인 team_season_lineup/team_season_lineup_half/ai_player_
    position_history_half 3표가 더 있었다 — 이 3표는 여태 year 선두 PK도,
    보조 인덱스도 전혀 없어서 그 DELETE가 매 로드마다 표 전체를 풀스캔했다
    (세이브 연차에 비례해 느려지는, 바로 그 리포트의 증상). v1과 완전히
    같은 이유·같은 검증 절차(백업 + 행수/양방향 EXCEPT 대조)로 그대로
    확장한다 — 새 표라 로직 자체는 바꿀 필요가 없었다. 플래그를
    history_pk_year_first_v1 → _v2로 올려서, v1을 이미 끝낸 기존 세이브도
    이 3표만 다시 검사해 마저 재구축하게 한다(todo 판정은 표별 실제 스키마
    ("PRIMARY KEY(YEAR,"인지)를 직접 보고 정하므로, 이미 v1으로 끝난 4표는
    조용히 건너뛰고 새로 추가된 3표만 처리된다 — 중복 작업 없음).

    ── 왜 ────────────────────────────────────────────────────
    4표 전부 WITHOUT ROWID라 PK 순서가 곧 디스크 저장 순서다. player_id가
    선행키면 "새 연도 26만 행"이 트리 전체에 흩뿌려져 들어가서, 매년
    사실상 표 전체 페이지를 다시 만진다. 그래서 연도전환이 시즌마다
    단조 증가했다(실측 로그 4시즌: 평점스냅샷 +23%, OVR이력아카이브
    +59%, 포지션스냅샷 +22% — 반면 순수 계산인 성장/노화는 -2%, 전술
    셔플은 +7%로 평평했다).

    연도를 앞에 두면 새 연도 행이 전부 트리 꼬리에 이어붙어 삽입이
    평평해진다. 26만 행×24년 합성 실측:
        현행 PK(player_id, year)   0.33s → 1.08s  (+227%, 누적 17.6s)
        신규 PK(year, player_id)   0.37s → 0.39s  (  +5%, 누적  9.0s)
    보조 인덱스(player_id, year)를 같이 만드는 안도 재봤지만, 그 인덱스가
    흩뿌림 문제를 그대로 재현해서 누적 18.1s로 오히려 더 나빴고 파일만
    50% 커졌다 — 그래서 보조 인덱스는 만들지 않는다.

    ── 선수별 조회는 어떻게 되나 ─────────────────────────────
    "WHERE player_id=?"는 선행키가 아니게 되지만, 연도 가짓수가 수십 개
    뿐이라 SQLite가 skip-scan(SEARCH ... USING PRIMARY KEY (ANY(year) AND
    player_id=?))을 쓴다. 실제 세이브 실측 0.008ms → 0.015ms로 두 배지만
    절대값이 15마이크로초라 화면에서 체감되지 않는다. 연도 일괄 조회는
    0.42s → 0.40s(동등), 표 전체 읽기는 2.59s → 1.73s(오히려 개선).

    [중요] skip-scan은 sqlite_stat1(ANALYZE 결과)에 의존한다 — 통계가
    없으면 계획이 SCAN으로 떨어져 선수별 조회가 220ms/선수로 폭락한다
    (실측). 그래서 (1) 이 함수가 끝에 ANALYZE를 돌리고 sqlite_stat1이
    실제로 생겼는지 확인하며 (2) 그것과 별개로 선수별 조회 지점들은
    "WHERE year IN (연도목록) AND player_id=?" 형태로 연도 조건을 명시해
    통계와 무관하게 항상 PK를 쓰도록 고쳐두었다(world_browser.py 참고).
    (2)가 있으면 (1)이 실패해도 성능이 무너지지 않는다 — 이중 안전장치.

    ── 안전장치 ──────────────────────────────────────────────
    라이브 세이브의 스키마를 바꾸는 작업이라 성능보다 무결성이 우선이다.
      1. 시작 전 history.db 전체를 .pre_pk_migration.bak으로 백업하고,
         백업 파일이 실제로 열리고 행 수가 맞는지 확인한 뒤에만 진행한다.
         같은 이름 백업이 이미 있으면 절대 덮어쓰지 않는다(먼저 돌다 만
         흔적일 수 있으므로 .bak2, .bak3...으로 비켜서 만든다).
      2. 새 표를 만들고 옮긴 뒤, 행 수 비교 + 양방향 EXCEPT로 전 행을
         대조한다. 한 방향만 보면 누락은 잡아도 중복/변조는 놓친다.
         대조가 하나라도 어긋나면 새 표를 버리고 원본을 그대로 둔 채
         예외를 올린다(플래그도 안 세운다 → 다음 실행에서 재시도).
      3. 전부 통과한 뒤에만 DROP + RENAME 한다.
    백업 파일은 이 함수가 지우지 않는다 — 첫 실전 연도전환까지 확인한 뒤
    사용자가 직접 지우면 된다.
    """
    conn = get_conn()
    c = conn.cursor()
    try:
        done = c.execute(
            "SELECT value FROM meta WHERE key='history_pk_year_first_v2'").fetchone()
    except sqlite3.OperationalError:
        return
    if done and done["value"] == "1":
        return

    # (year, player_id/team_id, ...) 순으로 바꿀 7표 — (표이름, 새 PK 컬럼들, 컬럼 정의)
    TARGETS = (
        ("ai_player_season_stats", "year, player_id",
         "player_id INTEGER, year INTEGER, team_id INTEGER, matches INTEGER, "
         "goals INTEGER, assists INTEGER, rating REAL, clean_sheets INTEGER DEFAULT 0, "
         "saves INTEGER DEFAULT 0, goals_conceded INTEGER DEFAULT 0"),
        ("ai_player_season_stats_by_comp", "year, player_id, competition",
         "player_id INTEGER, year INTEGER, competition TEXT, matches INTEGER, "
         "goals INTEGER, assists INTEGER, rating REAL, clean_sheets INTEGER DEFAULT 0, "
         "saves INTEGER DEFAULT 0, goals_conceded INTEGER DEFAULT 0"),
        ("ai_player_ovr_history", "year, player_id",
         "player_id INTEGER, year INTEGER, ovr INTEGER"),
        ("ai_player_position_history", "year, player_id",
         "player_id INTEGER, year INTEGER, position TEXT, role TEXT DEFAULT ''"),
        # [2026-09 v2 신설] 아래 3표는 위 4표와 완전히 같은 구조(WITHOUT
        # ROWID, PK(id, year), 시즌마다 한 번씩만 INSERT)라 같은 이유로
        # 같이 재구축한다 — _repair_future_hist_data()의 풀스캔 대상이었다.
        ("ai_player_position_history_half", "year, player_id",
         "player_id INTEGER, year INTEGER, position TEXT, role TEXT DEFAULT ''"),
        # [2026-09 제외] team_season_lineup / team_season_lineup_half는 여기서
        # 빼고 _migrate_lineup_tables_rowid()가 담당한다 — 이 두 표는 한 행이
        # 1KB가 넘어서 WITHOUT ROWID로는 PK 순서를 어떻게 잡든 오버플로
        # 페이지 때문에 파일이 4배로 비대해진다(실측 50.3MB/12.9MB). rowid
        # 표 + UNIQUE INDEX(year, team_id)로 가면 "year 선두 인덱스"라는 이
        # 함수의 목적도 그대로 달성된다(자세한 근거는 그 함수 주석).
    )

    # 이미 전부 (year, ...) 선행이면(신규 세이브 등) 조용히 플래그만 세운다.
    todo = []
    for tbl, newpk, coldef in TARGETS:
        row = c.execute(
            "SELECT sql FROM hist.sqlite_master WHERE type='table' AND name=?", (tbl,)).fetchone()
        if not row or not row["sql"]:
            continue          # 표 자체가 없는 세이브 — 건너뛴다
        sql_up = " ".join((row["sql"] or "").split()).upper()
        if "PRIMARY KEY(YEAR," in sql_up.replace("PRIMARY KEY (", "PRIMARY KEY("):
            continue          # 이미 연도 선행
        todo.append((tbl, newpk, coldef))
    if not todo:
        c.execute("INSERT OR REPLACE INTO meta(key, value) "
                  "VALUES('history_pk_year_first_v2','1')")
        conn.commit()
        return

    import os as _os
    import time as _t_mig
    _t0 = _t_mig.perf_counter()

    # ── 1. 백업 ───────────────────────────────────────────────
    hist_path = _history_db_path()
    bak = hist_path + ".pre_pk_migration.bak"
    if _os.path.exists(bak):
        _n = 2
        while _os.path.exists(f"{bak}{_n}"):
            _n += 1
        bak = f"{bak}{_n}"
    # VACUUM INTO는 WAL 내용까지 반영한 '깨끗한 사본'을 만든다(단순 파일
    # 복사는 -wal에 아직 남아있는 최신 커밋을 놓칠 수 있다).
    c.execute("VACUUM hist INTO ?", (bak,))
    _bak_conn = sqlite3.connect(f"file:{bak}?mode=ro", uri=True)
    try:
        for tbl, _pk, _cd in todo:
            n_src = c.execute(f"SELECT COUNT(*) FROM hist.{tbl}").fetchone()[0]
            n_bak = _bak_conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            if n_src != n_bak:
                raise RuntimeError(
                    f"백업 검증 실패: {tbl} 원본 {n_src}행 vs 백업 {n_bak}행")
    finally:
        _bak_conn.close()
    print(f"[MIGRATE-PK] 백업 완료 → {_os.path.basename(bak)} "
          f"({_os.path.getsize(bak)/1e6:.0f}MB)")

    # ── 2~3. 표별 재구축 + 전 행 대조 ─────────────────────────
    for tbl, newpk, coldef in todo:
        _info = c.execute(f"PRAGMA hist.table_info({tbl})").fetchall()
        cols = [r["name"] for r in _info]
        collist = ", ".join(cols)
        # [2026-11-17 버그수정, 신민용 리포트: "table hist._pkmig_ai_player_season_stats has no column named
        # starts_est"] 위 TARGETS의 컬럼 정의는 이 마이그레이션을 만들 때의 스키마로 고정돼 있어서, 그 뒤 ALTER로
        # 추가된 컬럼(예: 2026-11-16 starts_est)이 있는 예전 세이브에서는 새 표에 그 컬럼이 없어 INSERT가 죽었다.
        # 원본 표에 있는데 정의에 없는 컬럼은 원본의 타입·기본값 그대로 새 표에 덧붙인다(값은 그대로 옮겨진다).
        _defined = {seg.strip().split()[0].lower() for seg in coldef.split(",") if seg.strip()}
        for r in _info:
            if r["name"].lower() not in _defined:
                _extra = f'{r["name"]} {r["type"] or ""}'.rstrip()
                if r["dflt_value"] is not None:
                    _extra += f' DEFAULT {r["dflt_value"]}'
                coldef = f"{coldef}, {_extra}"
        tmp = f"_pkmig_{tbl}"
        c.execute(f"DROP TABLE IF EXISTS hist.{tmp}")
        c.execute(f"CREATE TABLE hist.{tmp}({coldef}, PRIMARY KEY({newpk})) WITHOUT ROWID")
        c.execute(f"INSERT INTO hist.{tmp}({collist}) "
                  f"SELECT {collist} FROM hist.{tbl} ORDER BY {newpk}")
        n_old = c.execute(f"SELECT COUNT(*) FROM hist.{tbl}").fetchone()[0]
        n_new = c.execute(f"SELECT COUNT(*) FROM hist.{tmp}").fetchone()[0]
        # 양방향 EXCEPT — 값 변조/누락/중복을 전부 잡는다(행 수만 비교하면
        # "한 행이 사라지고 다른 행이 중복된" 경우를 놓친다).
        miss = c.execute(
            f"SELECT COUNT(*) FROM (SELECT {collist} FROM hist.{tbl} "
            f"EXCEPT SELECT {collist} FROM hist.{tmp})").fetchone()[0]
        extra = c.execute(
            f"SELECT COUNT(*) FROM (SELECT {collist} FROM hist.{tmp} "
            f"EXCEPT SELECT {collist} FROM hist.{tbl})").fetchone()[0]
        if n_old != n_new or miss or extra:
            c.execute(f"DROP TABLE IF EXISTS hist.{tmp}")
            conn.commit()
            raise RuntimeError(
                f"PK 마이그레이션 검증 실패({tbl}): 행수 {n_old}→{n_new}, "
                f"누락 {miss}, 초과 {extra} — 원본은 그대로 두었고 백업은 {bak}")
        c.execute(f"DROP TABLE hist.{tbl}")
        c.execute(f"ALTER TABLE hist.{tmp} RENAME TO {tbl}")
        print(f"[MIGRATE-PK] {tbl} 재구축 완료 {n_new:,}행 "
              f"(PK → {newpk}, 전 행 대조 통과)")
    conn.commit()

    # ── 4. ANALYZE + sqlite_stat1 확인 ────────────────────────
    # skip-scan 계획이 서려면 hist 쪽 sqlite_stat1이 있어야 한다. 실패해도
    # 게임은 진행돼야 하므로(위 이중 안전장치의 (2)가 있다) 경고만 남긴다.
    try:
        c.execute("ANALYZE hist")
        conn.commit()
        _has_stat = c.execute(
            "SELECT COUNT(*) FROM hist.sqlite_master WHERE name='sqlite_stat1'").fetchone()[0]
        _n_stat = 0
        if _has_stat:
            _n_stat = c.execute(
                "SELECT COUNT(*) FROM hist.sqlite_stat1 WHERE tbl LIKE 'ai_player_%'").fetchone()[0]
        if _n_stat:
            print(f"[MIGRATE-PK] ANALYZE 완료 (hist.sqlite_stat1 {_n_stat}행)")
        else:
            # [2026-09] 표가 비어 있는 상태(새 세이브)에서 ANALYZE를 돌면
            # SQLite가 통계 행 자체를 안 만든다. 그러면 나중에 26만 행이
            # 들어와도 통계는 여전히 없는 채라, "player_id만으로 거는
            # 조회"가 전부 전체 스캔이 된다(신민용 리포트 "새 선수 생성할
            # 때 멈춘다"의 실제 원인이 이것이었다). 그래서 이 프로젝트는
            # skip-scan에 성능을 의존하지 않는다 — 그런 조회는 전부
            # 연도 조건을 명시하거나 GROUP BY 한 번으로 바꿔뒀다.
            # 여기서는 사실을 정확히 남기기만 한다(경고가 아니라 정상 상황).
            print("[MIGRATE-PK] hist.sqlite_stat1 없음(표가 비어 있어 정상) — "
                  "선수별 조회는 통계에 의존하지 않도록 이미 고쳐져 있다")
    except sqlite3.OperationalError as _e:
        print(f"[MIGRATE-PK] 경고: ANALYZE 실패({_e}) — 연도 명시 쿼리로 동작은 유지된다")

    c.execute("INSERT OR REPLACE INTO meta(key, value) "
              "VALUES('history_pk_year_first_v2','1')")
    conn.commit()
    try:
        conn.execute("VACUUM hist")
    except sqlite3.OperationalError:
        pass
    print(f"[MIGRATE-PK] 선수 이력 PK 재설계 완료 {_t_mig.perf_counter()-_t0:.2f}s "
          f"(백업 보존: {_os.path.basename(bak)} — 첫 연도전환 확인 후 삭제해도 된다)")


def _migrate_lineup_tables_rowid():
    """[2026-09 신설, 신민용 리포트: "game.history.db가 실제 데이터량 대비
    4배 가까이 커진다 — hist.team_season_lineup이 WITHOUT ROWID인데 행이
    오버플로 페이지로 넘어가서"] 실측으로 원인과 배수까지 그대로 확인됐다.

    ── 실측 (신민용 실제 세이브 game.history.db, 63.9MB) ──────
        team_season_lineup   11,397행 · 실데이터 12.9MB · 디스크 50.3MB → 3.9배
        (이 표 하나가 history.db 전체 63.9MB의 79%를 차지)

    ── 왜 4배가 되나 ─────────────────────────────────────────
    이 표는 WITHOUT ROWID라 행이 PK 인덱스 B-tree에 직접 저장된다.
    인덱스 B-tree의 페이지 내 최대 지역 페이로드(max_local)는
        ((page_size-12) * 64 / 255) - 23  ≈ 1,002바이트 (4KB 페이지)
    인데, 이 표의 한 행은 슬롯 18개 × {"slot","id","salary"} JSON이라
    평균 1,090바이트로 그 한계를 **아주 살짝** 넘는다. 넘는 순간 SQLite는
    지역에 min_local(≈489바이트)만 남기고 나머지 약 600바이트를 별도
    오버플로 페이지 하나에 담는데, 그 페이지는 4,096바이트 전체를
    차지한다(600바이트만 쓰고 3,500바이트를 버림).
        행당 실제 점유 = 489(지역) + 4,096(오버플로 1페이지) ≈ 4.5KB
        행당 데이터    = 1.09KB
        → 약 4배. 정확히 리포트된 배수다.
    일반 rowid 표(table B-tree)는 max_local이 usable-35 = 4,061바이트라
    같은 1,090바이트 행이 오버플로 없이 리프 페이지에 그대로 들어간다.

    ── 무엇을 하나 ───────────────────────────────────────────
    team_season_lineup / team_season_lineup_half 두 표를 rowid 표로
    재구축하고, PK가 하던 역할(조회 + INSERT OR REPLACE의 충돌 판정)을
    UNIQUE INDEX(year, team_id)로 옮긴다.
      - 조회는 전부 "WHERE team_id=? AND year=?" 형태라 이 인덱스를 그대로
        탄다(실측 EXPLAIN QUERY PLAN: SEARCH ... USING INDEX (year=? AND
        team_id=?)). 읽기 코드는 한 줄도 안 바뀐다.
      - INSERT OR REPLACE는 UNIQUE 제약 위반으로 동작하므로 의미가 동일하다.
      - 인덱스를 (year, team_id) 순으로 잡아서 _repair_future_hist_data()의
        "DELETE ... WHERE year > ?"도 풀스캔이 아니게 된다(_migrate_history_
        pk_year_first가 WITHOUT ROWID PK로 얻으려던 것과 같은 효과 —
        그래서 그 함수의 TARGETS에서는 이 두 표를 뺐다).
      - rowid 표는 삽입이 항상 트리 꼬리(rowid 최댓값 뒤)에 붙으므로
        연도별 삽입 지역성도 PK(year, team_id)와 동등하거나 더 좋다.
      - 인덱스 비용은 정수 2개짜리 35,000행 수준이라 실측 0.15MB뿐이다
        (그 함수 주석이 "보조 인덱스는 파일을 50% 키운다"고 한 건 26만 행
        선수 표 얘기이고, 이 표는 행 수가 두 자릿수 배 적다).

    ── 실측 결과 ─────────────────────────────────────────────
        team_season_lineup   50.3MB → 14.87MB (실데이터 12.9MB 대비 +15%)
        history.db 전체      63.9MB → 25.6MB  (60% 감소)
        재구축 0.8s + VACUUM 0.2s (63.9MB 파일 기준)
    행수·양방향 EXCEPT 대조로 전 행 동일함을 확인한 뒤에만 원본을 지운다
    (_migrate_history_pk_year_first와 같은 안전장치 + 사전 백업).
    meta 플래그로 세이브당 1회만 돈다.
    """
    conn = get_conn()
    c = conn.cursor()
    try:
        done = c.execute(
            "SELECT value FROM meta WHERE key='lineup_rowid_v1'").fetchone()
    except sqlite3.OperationalError:
        return
    if done and done["value"] == "1":
        return

    TABLES = ("team_season_lineup", "team_season_lineup_half")
    COLDEF = ("team_id INTEGER, year INTEGER, formation TEXT DEFAULT '', "
              "slots_json TEXT DEFAULT '[]', bench_json TEXT DEFAULT '[]'")

    todo = []
    for tbl in TABLES:
        row = c.execute(
            "SELECT sql FROM hist.sqlite_master WHERE type='table' AND name=?",
            (tbl,)).fetchone()
        if not row or not row["sql"]:
            continue                      # 표 자체가 없는 세이브
        if "WITHOUT ROWID" not in " ".join((row["sql"] or "").split()).upper():
            continue                      # 이미 rowid 표
        todo.append(tbl)
    if not todo:
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('lineup_rowid_v1','1')")
        conn.commit()
        return

    import os as _os
    import time as _t_mig
    _t0 = _t_mig.perf_counter()
    hist_path = _history_db_path()
    _size0 = _os.path.getsize(hist_path) if _os.path.exists(hist_path) else 0

    # ── 1. 백업 (WAL 내용까지 반영된 깨끗한 사본) ─────────────
    bak = hist_path + ".pre_lineup_rowid.bak"
    if _os.path.exists(bak):
        _n = 2
        while _os.path.exists(f"{bak}{_n}"):
            _n += 1
        bak = f"{bak}{_n}"
    try:
        c.execute("VACUUM hist INTO ?", (bak,))
        _bak_conn = sqlite3.connect(f"file:{bak}?mode=ro", uri=True)
        try:
            for tbl in todo:
                n_src = c.execute(f"SELECT COUNT(*) FROM hist.{tbl}").fetchone()[0]
                n_bak = _bak_conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
                if n_src != n_bak:
                    raise RuntimeError(
                        f"백업 검증 실패: {tbl} 원본 {n_src}행 vs 백업 {n_bak}행")
        finally:
            _bak_conn.close()
    except Exception as _e:
        print(f"[MIGRATE-LINEUP] 백업 실패({_e}) — 마이그레이션을 건너뛴다"
              f"(다음 실행에서 다시 시도)")
        return

    # ── 2. 표별 재구축 + 전 행 대조 ───────────────────────────
    try:
        for tbl in todo:
            tmp = f"_lrmig_{tbl}"
            c.execute(f"DROP TABLE IF EXISTS hist.{tmp}")
            c.execute(f"CREATE TABLE hist.{tmp}({COLDEF})")
            c.execute(
                f"INSERT INTO hist.{tmp}(team_id, year, formation, slots_json, bench_json) "
                f"SELECT team_id, year, formation, slots_json, bench_json "
                f"FROM hist.{tbl} ORDER BY year, team_id")
            n0 = c.execute(f"SELECT COUNT(*) FROM hist.{tbl}").fetchone()[0]
            n1 = c.execute(f"SELECT COUNT(*) FROM hist.{tmp}").fetchone()[0]
            d1 = c.execute(f"SELECT COUNT(*) FROM (SELECT * FROM hist.{tbl} "
                           f"EXCEPT SELECT * FROM hist.{tmp})").fetchone()[0]
            d2 = c.execute(f"SELECT COUNT(*) FROM (SELECT * FROM hist.{tmp} "
                           f"EXCEPT SELECT * FROM hist.{tbl})").fetchone()[0]
            if n0 != n1 or d1 or d2:
                raise RuntimeError(
                    f"{tbl} 대조 실패: {n0}행 vs {n1}행, 누락 {d1} / 추가 {d2}")
            c.execute(f"DROP TABLE hist.{tbl}")
            c.execute(f"ALTER TABLE hist.{tmp} RENAME TO {tbl}")
            c.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS hist.idx_{tbl}_year_team "
                      f"ON {tbl}(year, team_id)")
            print(f"[MIGRATE-LINEUP] {tbl} rowid 표로 재구축 완료 ({n0:,}행, 대조 0건)")
        conn.commit()
    except Exception as _e:
        conn.rollback()
        print(f"[MIGRATE-LINEUP] 실패({_e}) — 원본 그대로 두고 중단했다"
              f"(백업: {_os.path.basename(bak)})")
        return

    c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('lineup_rowid_v1','1')")
    conn.commit()
    # 오버플로 페이지가 비면서 생긴 빈 공간은 VACUUM으로만 파일에서 회수된다.
    try:
        conn.execute("VACUUM hist")
    except sqlite3.OperationalError:
        pass
    _size1 = _os.path.getsize(hist_path) if _os.path.exists(hist_path) else 0
    print(f"[MIGRATE-LINEUP] 완료 {_t_mig.perf_counter()-_t0:.2f}s · "
          f"history.db {_size0/1e6:.1f}MB → {_size1/1e6:.1f}MB "
          f"(백업 보존: {_os.path.basename(bak)} — 확인 후 삭제해도 된다)")


def _migrate_history_db_split():
    """[2026-08 신설, DB 분리 — "선수 검색 은퇴 선수 기록이 전부 마지막
    팀으로 도배된다" 버그 조사 중 발견한 렉 원인 후속 조치] 선수 이력
    2표(ai_player_ovr_history/ai_player_position_history)를 game.db의
    'main' 스키마에서 별도 파일 history.db('hist'로 ATTACH, _history_
    db_path() 참고)로 옮긴다. 위 _migrate_history_tables()가 먼저
    끝나 있어야(고아행 정리 + WITHOUT ROWID 재구축) 이미 깨끗해진
    데이터만 옮긴다 — init_db()에서 반드시 그 다음 순서로 호출한다.

    meta 플래그로 세이브당 1회만 실행(그 뒤엔 SELECT 1번으로 끝).
    신규 세이브는 애초에 CREATE TABLE 자체가 hist에 생기므로(위 init_db()
    본문) main에 같은 이름 표가 없어 이 함수는 조용히 건너뛴다.

    [주의] main(인메모리 :memory:)과 hist(실제 디스크 파일) 사이의
    다중 DB 트랜잭션은 SQLite 규칙상 크래시 원자성이 보장되지 않는다
    (main이 ':memory:'면 rollback-journal이어도 원자적이지 않음 —
    공식 문서 확인함). 이 함수는 세이브당 딱 1번, 짧게 실행되는
    일회성 이전 작업이라 그 좁은 크래시 창에 걸릴 확률이 극히 낮고,
    설령 걸려도(main.X는 지워졌는데 hist.X insert가 아직 디스크에
    안 갔거나 등) 재시작 시 이 함수가 다시 시도할 뿐 데이터가 사라지진
    않는다(아래 두 단계 모두 재실행해도 안전하게 설계 — INSERT OR
    IGNORE + '테이블이 아직 main에 있으면'을 조건으로 삼음)."""
    conn = get_conn(); c = conn.cursor()
    try:
        done = c.execute(
            "SELECT value FROM meta WHERE key='history_db_split_v1'").fetchone()
    except sqlite3.OperationalError:
        return
    if done and done["value"] == "1":
        return

    import time as _t_mig
    _t0 = _t_mig.perf_counter()
    moved_any = False
    for tbl, cols in (
            ("ai_player_ovr_history", "player_id, year, ovr"),
            ("ai_player_position_history", "player_id, year, position, role")):
        try:
            # main 스키마(game.db)에 이 표가 아직 남아있는지 확인 — 신규
            # 세이브는 애초에 hist에서 시작했으므로 여기 안 걸리고 넘어간다.
            sql_row = c.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (tbl,)).fetchone()
            if not sql_row:
                continue
            n_before = c.execute(f"SELECT COUNT(*) AS n FROM main.{tbl}").fetchone()["n"]
            c.execute(f"INSERT OR IGNORE INTO hist.{tbl}({cols}) "
                      f"SELECT {cols} FROM main.{tbl}")
            n_hist = c.execute(f"SELECT COUNT(*) AS n FROM hist.{tbl}").fetchone()["n"]
            c.execute(f"DROP TABLE main.{tbl}")
            moved_any = True
            print(f"[MIGRATE] {tbl}: game.db → history.db 이전 "
                  f"{n_before:,}행 (hist 누적 {n_hist:,}행)")
        except sqlite3.OperationalError as e:
            # 한쪽 표가 실패해도 게임 실행 자체는 막지 않는다 — 다음 실행에
            # 재시도(meta 플래그를 아직 안 세웠으므로 자동으로 다시 시도됨).
            print(f"[MIGRATE] {tbl} history.db 이전 건너뜀(다음 실행에 재시도): {e}")
            conn.commit()
            return
    c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('history_db_split_v1','1')")
    conn.commit()
    if moved_any:
        # main(game.db)에서 표를 통째로 DROP한 직후라 비워진 페이지가 그대로
        # 파일에 남는다 — VACUUM으로 정리해야 flush_to_disk()가 실제로
        # 작아진 파일을 저장한다. hist(history.db)도 방금 대량 INSERT를
        # 받았으니 같이 정리한다(둘 다 각자의 파일이라 스키마별로 따로
        # VACUUM해야 함 — bare VACUUM은 main만 대상).
        try:
            conn.execute("VACUUM")
            conn.execute("VACUUM hist")
        except sqlite3.OperationalError:
            pass
    print(f"[MIGRATE] history.db 분리 완료 {_t_mig.perf_counter()-_t0:.2f}s")


# [2026-09 신설, 성능 감사 1위 — "형제 테이블에만 아카이빙이 빠져 있다"]
# _migrate_history_db_split()(선수 이력 2표)과 완전히 같은 일을, 그때
# 빠졌던 '형제' 표들에 대해 한 번 더 한다.
#
# 배경: match_results/ai_transfer_log에는 이미 시즌 컷오프+아카이빙+주기
# VACUUM이 붙어 있고, ai_player_ovr_history/position_history는 hist로
# 분리됐다. 그런데 구조적으로 완전히 똑같이 "매년 팀 수만큼 쌓이고 그
# 뒤로는 절대 안 바뀌는" 아래 표들만 아무 처리 없이 main에 남아 있었다
# (실측 15시즌 세이브):
#   team_power_rankings          182,288행 (매년 +11,393 = 전 세계 팀 수)
#   league_season_standings      170,895행 (매년 +약 10,700)
#   league_season_standings_half 170,895행 (매년 +약 10,700)
#   team_b_history               168,525행 (매년 +11,393)
# 합계 약 69만 행 — 전부 game.db(main) 안에 있어서, 인메모리 상주 →
# 4주마다 전체 backup → 시작 시 전체 로딩 → 주기 VACUUM 대상에 매년
# 그대로 얹혔다. "20년대는 렉 때문에 플레이 불가능했다"고 겪었던 그
# 문제와 원인이 같다.
#
# 왜 '삭제(prune)'가 아니라 '이전(move)'인가: 이 표들은 세계기록실의
# 역대 순위/역대 파워랭킹이 실제로 읽는 영구 기록이라, 오래된 시즌을
# 지우면 화면에서 과거가 사라진다(= 성능 개선이 아니라 기능 변경).
# hist로 옮기면 데이터는 한 줄도 안 잃고 backup/로딩 경로에서만 빠진다.
#
# 안전성: 무자격 테이블 이름은 SQLite가 main → 붙은 DB 순으로 찾으므로
# 기존 쿼리(전부 무자격)는 그대로 hist를 가리킨다. 이 함수는 재실행해도
# 안전하게 설계했다(INSERT OR IGNORE + "main에 아직 있으면"이 조건) —
# 한쪽이 실패하면 meta 플래그를 안 세우고 다음 실행에 다시 시도한다.
_HISTORY_SPLIT_V2_TABLES = (
    ("team_power_rankings",
     "ranking_year, evaluation_year, team_id, team_name, continent, country, "
     "rating, rank, prev_rank"),
    ("team_b_history", "team_id, year, b_gain"),
    ("league_season_standings",
     "id, league_id, season, year, team_id, wins, draws, losses, "
     "goals_for, goals_against"),
    ("league_season_standings_half",
     "id, league_id, season, year, team_id, wins, draws, losses, "
     "goals_for, goals_against"),
)


def _migrate_history_db_split_v2():
    conn = get_conn(); c = conn.cursor()
    try:
        done = c.execute(
            "SELECT value FROM meta WHERE key='history_db_split_v2'").fetchone()
    except sqlite3.OperationalError:
        return
    if done and done["value"] == "1":
        return

    import time as _t_mig
    _t0 = _t_mig.perf_counter()
    moved_any = False
    for tbl, cols in _HISTORY_SPLIT_V2_TABLES:
        try:
            # main에 아직 남아있는 세이브만 처리한다 — 신규 세이브는 애초에
            # hist에서 시작하므로 여기 안 걸리고 조용히 넘어간다.
            sql_row = c.execute(
                "SELECT sql FROM main.sqlite_master WHERE type='table' AND name=?",
                (tbl,)).fetchone()
            if not sql_row:
                continue
            n_before = c.execute(f"SELECT COUNT(*) AS n FROM main.{tbl}").fetchone()["n"]
            c.execute(f"INSERT OR IGNORE INTO hist.{tbl}({cols}) "
                      f"SELECT {cols} FROM main.{tbl}")
            n_hist = c.execute(f"SELECT COUNT(*) AS n FROM hist.{tbl}").fetchone()["n"]
            c.execute(f"DROP TABLE main.{tbl}")
            moved_any = True
            print(f"[MIGRATE] {tbl}: game.db → history.db 이전 "
                  f"{n_before:,}행 (hist 누적 {n_hist:,}행)")
        except sqlite3.OperationalError as e:
            print(f"[MIGRATE] {tbl} history.db 이전 건너뜀(다음 실행에 재시도): {e}")
            conn.commit()
            return
    c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('history_db_split_v2','1')")
    conn.commit()
    if moved_any:
        # main에서 표를 통째로 DROP한 직후라 빈 페이지가 파일에 그대로
        # 남는다 — VACUUM해야 flush_to_disk()가 실제로 작아진 파일을
        # 저장한다(v1과 동일한 마무리).
        try:
            conn.execute("VACUUM")
            conn.execute("VACUUM hist")
        except sqlite3.OperationalError:
            pass
    print(f"[MIGRATE] history.db 분리 2차 완료 {_t_mig.perf_counter()-_t0:.2f}s")


def is_preseason_stub_entry(c, row, end_week):
    """[2026-11-28 신설, 신민용 리포트: 재계약 뒤 프리시즌 오퍼로 이적하면 경력표에 "2003-01-01~01-07 RB 라이프치히
    0경기(연장 4년)" 같은 1주짜리 줄이 남는다] 연도가 바뀌면 같은 팀 재직이 새 연도 줄(1주차 시작)로 이어지는데,
    프리시즌 오퍼(1주차)를 받아 2주차(MY_PRESEASON_MOVE_WEEK)에 떠나면 그 새 줄이 경기 하나 없이 1주 만에 닫혀 남는다.
    이 줄이 그런 "프리시즌 껍데기"인지 판정한다(난수·게임 상태 변경 없음, 조회만).
    row: career_entries 한 행(sqlite Row/dict). end_week: 그 줄이 끝나는(끝난) 주차 — 열린 줄이면 지금 주차.
    조건(전부): 시작 연도의 프리시즌 이동 주차 이전에 시작해 그 주차 안에 끝남 · 리그 출전 0 · 같은 팀의 직전 줄이
    전년도 52주차에 닫힘(= 연도 전환으로 이어진 같은 재직) · 그 기간에 이 팀 소속으로 뛴 리그 외 경기 0."""
    from constants import MY_PRESEASON_MOVE_WEEK as _PMW
    y = row["start_year"] or 0
    sw = row["start_week"] or 1
    if not y or sw > _PMW or (end_week or 0) > _PMW:
        return False
    if row["end_year"] and row["end_year"] != y:
        return False
    if (row["matches"] or 0) > 0:
        return False
    prev = c.execute("""SELECT end_year, end_week FROM career_entries
        WHERE team_id=? AND end_year>0 AND id<>?
        ORDER BY end_year DESC, end_week DESC, id DESC LIMIT 1""", (row["team_id"], row["id"])).fetchone()
    if not prev or prev["end_year"] != y - 1 or (prev["end_week"] or 0) < 52:
        return False
    for tbl, tour in (("cup_matches", "cup_tournaments"), ("cl_matches", "cl_tournaments"),
                      ("el_matches", "el_tournaments"), ("ecl_matches", "ecl_tournaments"),
                      ("sc_matches", "sc_tournaments")):
        try:
            hit = c.execute(f"""SELECT 1 FROM {tbl} m JOIN {tour} t ON m.tournament_id=t.id
                WHERE t.year=? AND m.week BETWEEN ? AND ? AND m.my_played=1 AND m.my_team_id=? LIMIT 1""",
                            (y, sw, end_week, row["team_id"])).fetchone()
        except sqlite3.OperationalError:
            hit = None
        if hit:
            return False
    return True


def _migrate_preseason_stub_career_entries():
    """[2026-11-28 신설] 위 is_preseason_stub_entry에 걸리는, 이미 닫혀 남아 있는 1주짜리 줄을 지우고 그 줄의 떠난 경로
    (exit_type·임대 상대)를 같은 팀 직전 줄(전년도 줄)로 옮긴다 — 이번에 game_engine.join_team이 새로 만들지 않게
    고쳤지만 예전 플레이로 생긴 줄은 세이브에 남아 있으므로. 그 줄에만 있던 재계약 표시(연장·계약 연수)는 함께 사라진다
    (게임 로그에는 남아 있음). meta 플래그로 세이브당 1회."""
    conn = get_conn(); c = conn.cursor()
    try:
        done = c.execute("SELECT value FROM meta WHERE key='career_entries_preseason_stub_v1'").fetchone()
    except sqlite3.OperationalError:
        return
    if done and done["value"] == "1":
        return
    try:
        n = 0
        rows = c.execute("SELECT * FROM career_entries WHERE end_year>0 AND start_year=end_year "
                         "ORDER BY id").fetchall()
        for r in rows:
            if not is_preseason_stub_entry(c, r, r["end_week"]):
                continue
            prev = c.execute("""SELECT id, exit_type FROM career_entries
                WHERE team_id=? AND end_year>0 AND id<>?
                ORDER BY end_year DESC, end_week DESC, id DESC LIMIT 1""", (r["team_id"], r["id"])).fetchone()
            if r["exit_type"] and prev and not prev["exit_type"]:
                c.execute("UPDATE career_entries SET exit_type=?, loan_partner_team=COALESCE(?, loan_partner_team) "
                          "WHERE id=?", (r["exit_type"], r["loan_partner_team"] or None, prev["id"]))
            c.execute("DELETE FROM career_entries WHERE id=?", (r["id"],))
            n += 1
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('career_entries_preseason_stub_v1','1')")
        conn.commit()
        if n:
            print(f"[MIGRATE] career_entries 프리시즌 1주짜리 줄 {n}건 정리")
    except sqlite3.OperationalError as e:
        print(f"[MIGRATE] career_entries 프리시즌 1주짜리 줄 정리 건너뜀: {e}")


def _migrate_phantom_career_entries():
    """[2026-08 신설, 신민용 리포트: "선수 검색에 이전 팀+새 팀이 그 해에
    같이 뜬다 — 불필요한 중복"] game_engine.join_team()의 "이전 팀 커리어
    기록 닫기" 호출이 예전엔 이미 닫혀 있는 항목(예: 44~52주 국제
    오프시즌에 수락한 오퍟가 다음 시즌 시작 주차에 실행될 때, 그 사이
    연도가 넘어가면서 _advance_week가 먼저 닫아버린 경우)을 다시 닫으려
    하면 "닫을 게 없으면 그냥 새로 하나 INSERT"해버려서, 시작=끝이 완전히
    같은 시각(같은 연도·같은 주차)이고 경기 수도 0인 길이 0짜리 유령
    재직 기록이 생겼다(코드는 이번에 고쳤지만 — join_team() 호출부에
    allow_insert=False 추가 — 이미 지난 플레이에서 생성된 이 유령 행은
    세이브에 그대로 남아있으므로 별도로 정리해야 한다).

    이런 행은 진짜 재직 기록일 수가 없다(시작 시각과 끝 시각이 완전히
    같으면서 경기를 하나도 안 뛴 재직 기간은 이 게임에 존재하지 않음 —
    정상적인 재직은 항상 닫히는 시점이 시작 시점보다 뒤이거나, 적어도
    한 경기 이상의 활동 기록을 남긴다) — 조건에 맞는 행은 무조건 삭제해도
    안전하다. meta 플래그로 세이브당 1회만 돈다."""
    conn = get_conn(); c = conn.cursor()
    try:
        done = c.execute(
            "SELECT value FROM meta WHERE key='career_entries_phantom_cleanup_v1'").fetchone()
    except sqlite3.OperationalError:
        return
    if done and done["value"] == "1":
        return
    try:
        n = c.execute(
            """DELETE FROM career_entries
               WHERE end_year > 0
                 AND start_year = end_year AND start_week = end_week
                 AND matches = 0 AND wins = 0 AND draws = 0 AND losses = 0"""
        ).rowcount
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('career_entries_phantom_cleanup_v1','1')")
        conn.commit()
        if n:
            print(f"[MIGRATE] career_entries 유령 재직기록 {n}건 정리")
    except sqlite3.OperationalError as e:
        print(f"[MIGRATE] career_entries 유령 재직기록 정리 건너뜀: {e}")


def _migrate_orphaned_ai_players():
    """[2026-08 신설, 신민용 리포트: "'따효니'라고 이름 지어준 선수가
    세계 기록실 라인업에 '(공석)'으로 뜨고, 선수 검색에서도 아예 안
    보인다"] 원인규명: ai_lifecycle.py의 _rebalance_squad_sizes(포지션
    균형 조정)/apply_squad_turnover_after_movement(승강 후 물갈이) 두
    함수가 스쿼드에서 밀려난 선수를 DELETE FROM ai_players로 곧바로
    지우면서, 정상 은퇴 경로(_retire_and_replace)와 달리 ai_players_
    retired 아카이브를 전혀 안 남겼다(이번에 같이 고쳐서 앞으로는
    _archive_forced_out_players로 DELETE 직전에 항상 아카이브한다 —
    ai_lifecycle.py 참고). ai_player_custom_names(이름)는 player_id
    기준으로 별개 테이블이라 그대로 남아있었지만, 정작 그 id를 가리키는
    ai_players/ai_players_retired 행이 둘 다 없어져서 선수를 조회하는
    모든 화면에서 완전히 사라진 것처럼 보였다(사용자 세이브 실측:
    커스텀 이름 62명 중 5명, 전체로는 사상 존재했던 730,011명 중
    162,105명(22%)이 이 상태).

    이 함수는 세이브 로드 시 1회, 이미 이렇게 고아가 된 선수를
    복구한다 — hist.ai_player_position_history/ai_player_ovr_history
    (실제로 그 해에 뛰었다는 기록)에는 있는데 ai_players/ai_players_
    retired 둘 다에 없는 id를 찾아, 마지막으로 기록된 연도의 포지션/
    OVR로 ai_players_retired 행을 최선을 다해 재구성한다. 나이/마지막
    소속팀은 이력표 자체에 없는 정보라 복구 불가능(age=0, last_team_id
    =0으로 둔다) — 국적만 intl_squad(그 선수가 대표팀으로 뛴 기록)에
    남아있으면 거기 country 값으로 채우고, 없으면 빈 문자열. name은
    ai_player_code(id)로 채워(커스텀 이름이 있는 선수는 어차피 화면에
    항상 커스텀 이름이 우선 표시되므로 이 name 값 자체는 거의 안 보임).
    meta 플래그로 세이브당 1회만 돈다.

    [2026-08 추가 발견, 신민용 리포트: "파일 교체+재시작까지 했는데도
    (공석)이 그대로 뜬다"] 최초 구현은 orphan_ids(수십만 개일 수 있음)를
    통째로 하나의 `WHERE player_id IN (?,?,...)` 절에 다 밀어넣었다 —
    SQLite는 한 쿼리의 바인드 파라미터 개수에 상한이 있고(SQLITE_MAX_
    VARIABLE_NUMBER, 빌드에 따라 기본값이 999인 경우가 흔함), 그 상한을
    넘으면 sqlite3.OperationalError가 나는데 이 함수의 바깥 try/except가
    그 예외를 조용히 삼켜버린다(콘솔에만 찍히고 GUI 게임에선 아무도 못
    봄) — 그러면 이번 실행에서 meta 플래그가 안 세워지니 다음에 또
    시도는 하지만, 매번 같은 자리에서 같은 이유로 계속 실패해 사용자
    입장에선 "아무리 재시작해도 그대로"로 보인다(개발 환경 파이썬은
    이 상한이 커서 재현이 안 됐던 것 — 실제 배포 환경 SQLite 빌드에서만
    드러나는 문제). _chunked_in()으로 500개씩 나눠 여러 번 조회하도록
    고쳐서, 어떤 SQLite 빌드에서도 상한에 걸리지 않게 한다."""
    from constants import ai_player_code

    def _chunked_in(cur, sql_tmpl, ids, chunk=500):
        """sql_tmpl은 정확히 하나의 '{ph}' 자리표시자를 포함해야 하며,
        그 자리에 그때그때 청크 길이만큼의 '?,?,...'를 채워 넣는다.
        각 청크의 결과 행을 이어붙여 반환(전체 한 번에 IN(...)에 넣지
        않으므로 SQLite 파라미터 상한과 무관하게 항상 안전하다)."""
        out = []
        for i in range(0, len(ids), chunk):
            part = ids[i:i + chunk]
            ph = ",".join("?" * len(part))
            out.extend(cur.execute(sql_tmpl.format(ph=ph), part).fetchall())
        return out

    conn = get_conn(); c = conn.cursor()
    try:
        done = c.execute(
            "SELECT value FROM meta WHERE key='orphan_ai_players_repair_v1'").fetchone()
    except sqlite3.OperationalError:
        return
    if done and done["value"] == "1":
        return
    try:
        orphan_ids = [r["player_id"] for r in c.execute("""
            SELECT DISTINCT player_id FROM hist.ai_player_position_history ph
            WHERE NOT EXISTS (SELECT 1 FROM ai_players p WHERE p.id=ph.player_id)
              AND NOT EXISTS (SELECT 1 FROM ai_players_retired r WHERE r.id=ph.player_id)
        """).fetchall()]
        if orphan_ids:
            # [2026-09 재작성] 예전엔 orphan_ids를 청크로 쪼개
            # "WHERE player_id IN (...)"를 여러 번 돌렸다. PK가
            # (year, player_id)로 바뀐 뒤로는 player_id 단독 조건이
            # sqlite_stat1(ANALYZE) 없이는 전체 스캔이라, 청크 수만큼
            # 표를 통째로 훑게 된다(refresh_career_years와 같은 함정).
            # 표를 한 번만 순회하고 파이썬에서 고아 id만 골라낸다.
            _orphans = set(orphan_ids)
            last_pos = {}
            for _pid, _pos, _yr in c.execute(
                    "SELECT player_id, position, year "
                    "FROM hist.ai_player_position_history").fetchall():
                if _pid in _orphans and (_pid not in last_pos or _yr > last_pos[_pid][1]):
                    last_pos[_pid] = (_pos, _yr)
            last_ovr = {}
            for _pid, _ovr, _yr in c.execute(
                    "SELECT player_id, ovr, year "
                    "FROM hist.ai_player_ovr_history").fetchall():
                if _pid in _orphans and (_pid not in last_ovr or _yr > last_ovr[_pid][1]):
                    last_ovr[_pid] = (_ovr, _yr)
            nat_by_id = {}
            for r in _chunked_in(
                    c, "SELECT DISTINCT player_id, country FROM intl_squad "
                       "WHERE player_id IN ({ph})", orphan_ids):
                nat_by_id.setdefault(r["player_id"], r["country"])

            archive_rows = []
            for pid in orphan_ids:
                pos, pyear = last_pos.get(pid, ("", 0))
                ovr, oyear = last_ovr.get(pid, (0, 0))
                ret_year = max(pyear, oyear) or 0
                archive_rows.append((pid, ai_player_code(pid), pos, ovr, 0,
                                      nat_by_id.get(pid, ""), 0, "", ret_year))
            c.executemany(
                """INSERT OR REPLACE INTO ai_players_retired
                   (id, name, position, ovr, age, nationality, last_team_id,
                    last_team_name, retirement_year)
                   VALUES(?,?,?,?,?,?,?,?,?)""", archive_rows)
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('orphan_ai_players_repair_v1','1')")
        conn.commit()
        if orphan_ids:
            print(f"[MIGRATE] 고아 ai_players {len(orphan_ids)}명 ai_players_retired로 복구")
    except sqlite3.OperationalError as e:
        print(f"[MIGRATE] 고아 ai_players 복구 건너뜀: {e}")


def update_ai_best_ovr(c):
    """[2026-10 신설] 시즌 OVR 기록(hist.ai_player_ovr_history)을 남기는 순간마다 같이
    불러 ai_players.best_ovr(실제로 찍은 최고 OVR)을 갱신한다 — ALTER 목록의 best_ovr
    주석 참고. 전체 표 UPDATE 한 번(오른 선수만 쓰기)."""
    c.execute("UPDATE ai_players SET best_ovr = ovr WHERE ovr > COALESCE(best_ovr, 0)")


def _create_debut_contract_triggers(c):
    """[2026-10 신설] ai_players.debut_contract_end_year(첫 계약 만료연도,
    ALTER 목록 주석 참고)를 채우는 트리거 2개.

    [왜 트리거인가] AI 선수가 생기는 지점이 6곳 이상(월드 시드, 새 게임 시드
    복원, 은퇴대체, 오퍼 공석 충원, 스쿼드 보충, 승강 물갈이, 병역 빈자리
    채움)이고, 생성 직후 같은 오프시즌 안에서 이적·입대로 계약이 바로 덮일
    수 있다. 사후 백필(assign_missing_feet 방식)은 호출을 하나만 빠뜨려도
    그 경로가 조용히 틀리고, 실제로 그런 전례가 있다(CREATION_SOURCES 주석).
    트리거는 경로와 무관하게 "처음으로 0보다 큰 계약이 들어오는 순간"을
    잡는다:
      - INSERT 시 이미 계약이 있으면(은퇴대체 신인, 시드 스냅샷 복원 등) 그 값
      - INSERT 땐 0이고 나중에 UPDATE로 처음 채워지면(월드 시드: INSERT 후
        일괄 UPDATE) 그 첫 값
    한 번 채워지면(>0) WHEN 조건이 거짓이라 이후 이적·재계약은 건드리지
    않는다. 병역 빈자리 채움(행 복제)은 원본의 값을 그대로 복사하므로 원본과
    같은 계약을 물려받은 그 선수의 첫 계약이 맞다.

    [성능] 이미 채워진 행의 UPDATE는 WHEN 비교 한 번으로 끝난다(이적시장의
    수만 건 contract_end_year 갱신에 추가 쓰기 없음)."""
    c.execute("""CREATE TRIGGER IF NOT EXISTS trg_ai_debut_contract_ins
        AFTER INSERT ON ai_players
        WHEN COALESCE(NEW.debut_contract_end_year, 0) = 0
             AND COALESCE(NEW.contract_end_year, 0) > 0
        BEGIN
            UPDATE ai_players SET debut_contract_end_year = NEW.contract_end_year
            WHERE id = NEW.id;
        END""")
    c.execute("""CREATE TRIGGER IF NOT EXISTS trg_ai_debut_contract_upd
        AFTER UPDATE OF contract_end_year ON ai_players
        WHEN COALESCE(OLD.debut_contract_end_year, 0) = 0
             AND COALESCE(NEW.contract_end_year, 0) > 0
        BEGIN
            UPDATE ai_players SET debut_contract_end_year = NEW.contract_end_year
            WHERE id = NEW.id;
        END""")


def fill_retired_extra_fields(c, ids):
    """[2026-10 신설] ai_players_retired에 방금 넣은 은퇴자들의 최고 OVR(peak_ovr)과 병역
    상태(military_status)를 채운다. 반드시 ai_players에서 지우기 *전에* 불러야 한다.
    최고 OVR = max(은퇴 시 OVR, ai_players.best_ovr = 매 시즌 기록된 실제 OVR의 최댓값).
    [2026-10 버그수정, 신민용 리포트: "은퇴 목록 OVR이 100 넘게 뜬다 — 최대치 97인데"]
    처음엔 peak_ovr을 썼는데, 그건 노화 곡선의 기준점(시드 목표치·브레이크아웃 목표치가
    들어가 실제 OVR보다 높을 수 있음)이라 경력표에 없는 숫자가 떴다.
    [2026-10 성능 수정, 신민용 리포트: "50년 세이브가 켜다가 멈춘다"] 처음엔 시즌별 OVR
    기록(hist)까지 선수별로 조회했는데, 그 표는 PK가 (year, player_id)로 재구축돼 있어
    선수 단위 조회가 연도 수만큼 느려진다 — 위 두 값만으로 충분하므로 hist는 안 본다."""
    ids = [i for i in ids if i]
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        ph = ",".join("?" * len(part))
        # [2026-10] 첫 계약 만료연도도 같이 — 은퇴 후에도 선수 검색 경력표의
        # "(계약: N년)"이 맞게 나오도록(debut_contract_end_year ALTER 주석 참고).
        upd = [(max(ovr or 0, best or 0), mst, dce, pid)
               for pid, ovr, best, mst, dce in c.execute(
            f"SELECT id, ovr, COALESCE(best_ovr,0), COALESCE(military_status,''), "
            f"COALESCE(debut_contract_end_year,0) FROM ai_players "
            f"WHERE id IN ({ph})", part).fetchall()]
        if upd:
            c.executemany("UPDATE ai_players_retired SET peak_ovr=?, military_status=?, "
                          "debut_contract_end_year=? WHERE id=?", upd)
    # [2026-12-05 신설] 아카이브 age가 몇 년도 나이인지(age_year — ALTER 주석 참고). 화면 표시 전용, 게임 판정엔 안 쓴다.
    try:
        _r = c.execute("SELECT value FROM meta WHERE key='ai_age_year'").fetchone()
        _age_year = int(_r[0]) if _r and _r[0] else None
    except Exception:
        _age_year = None
    if _age_year is not None:
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            c.execute(f"UPDATE ai_players_retired SET age_year=? WHERE id IN ({','.join('?' * len(part))})",
                      [_age_year] + part)


def _migrate_backfill_retired_peak_military():
    """[2026-10 1회성] 이 기능 이전에 은퇴한 선수: 최고 OVR = max(은퇴 시 OVR, 시즌별 OVR
    기록 최댓값). 병역은 한국 국적만 — 제대 기록이 있으면 군필, 없으면 비워둔다(화면에서
    은퇴 나이로 추정: 31세+ 군필, 그 외 미필. 면제 여부는 기록이 없어 알 수 없음).
    [2026-10 성능 수정, 신민용 리포트: "50년 세이브가 켜다가 멈춘다"] 처음 버전은 은퇴자
    한 명마다 hist를 선수 단위로 조회했다 — hist PK가 (year, player_id)라 50년 세이브(은퇴자
    100만+)에선 사실상 멈춘 것처럼 보였다(합성 50년 130만 명: 약 75초, 통계 없으면 그 이상).
    이제 hist를 한 번만 훑어 선수별 최댓값을 만든 뒤 한 번에 갱신한다(같은 합성 세이브 8초)."""
    import time as _t
    conn = get_conn(); c = conn.cursor()
    try:
        if c.execute("SELECT value FROM meta WHERE key='retired_peak_military_v1'").fetchone():
            return
        _t0 = _t.perf_counter()
        print("[MIGRATE] 은퇴 선수 최고 OVR·병역 기록 채우는 중(최초 1회)...", flush=True)
        try:
            c.execute("UPDATE ai_players_retired SET peak_ovr = MAX(COALESCE(ai_players_retired.ovr,0), h.m) "
                      "FROM (SELECT player_id, MAX(ovr) AS m FROM hist.ai_player_ovr_history GROUP BY player_id) AS h "
                      "WHERE h.player_id = ai_players_retired.id AND COALESCE(ai_players_retired.peak_ovr,0)=0")
        except sqlite3.OperationalError:
            # UPDATE ... FROM이 없는 옛 SQLite(3.33 미만) — 파이썬으로 한 번 훑는다(같은 결과).
            best = {}
            for pid, o in c.execute("SELECT player_id, ovr FROM hist.ai_player_ovr_history"):
                if o is not None and o > best.get(pid, 0):
                    best[pid] = o
            todo = [r[0] for r in c.execute("SELECT id FROM ai_players_retired WHERE COALESCE(peak_ovr,0)=0")]
            c.executemany("UPDATE ai_players_retired SET peak_ovr=MAX(COALESCE(ovr,0),?) WHERE id=?",
                          [(best.get(p, 0), p) for p in todo])
        c.execute("UPDATE ai_players_retired SET peak_ovr=COALESCE(ovr,0) WHERE COALESCE(peak_ovr,0)=0")
        try:
            from constants import MILITARY_TARGET_NATIONALITY as _K, MILITARY_STATUS_SERVED as _SV
            for tbl in ("ai_transfer_log", "ai_transfer_log_archive"):
                try:
                    c.execute(f"UPDATE ai_players_retired SET military_status=? WHERE nationality=? AND "
                              f"COALESCE(military_status,'')='' AND id IN (SELECT player_id FROM {tbl} "
                              f"WHERE transfer_type='제대')", (_SV, _K))
                except sqlite3.OperationalError:
                    pass
        except Exception:
            pass
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('retired_peak_military_v1','1')")
        conn.commit()
        print(f"[MIGRATE] 은퇴 선수 최고 OVR·병역 기록 완료 {_t.perf_counter() - _t0:.1f}s", flush=True)
    except sqlite3.OperationalError as e:
        print(f"[MIGRATE] 은퇴자 최고 OVR·병역 백필 건너뜀: {e}")


def _migrate_foot_distribution_v2():
    """[2026-10 1회성, 신민용 확정: "주발이 포지션이랑 안 맞는다"] constants.
    FOOT_DIST_BY_POS를 포지션별 표로 개정했다. 주발은 (생성 포지션, player_id,
    foot_salt) 결정적 해시라 같은 함수(roll_foot)로 다시 뽑기만 하면 새 분포가
    된다 — 해시값은 그대로고 구간 경계만 바뀌므로, 예전 왼발 LB처럼 새 표에서도
    맞는 발이던 선수는 대부분 그대로 남는다. 현역(ai_players)과 새 게임 복원용
    시드(ai_players_seed)를 같이 고친다. 은퇴자(ai_players_retired)는 foot
    컬럼이 없고 화면에서 roll_foot로 즉석 계산하므로 자동으로 맞춰진다.
    내 선수(my_player)는 사용자가 키우는 캐릭터라 제외(신민용 확정).
    ai_players가 비어 있으면(월드 생성 전) salt를 확정하지 않고 플래그만 남긴다
    — 이후 생성되는 선수는 처음부터 새 분포로 뽑힌다."""
    conn = get_conn(); c = conn.cursor()
    try:
        if c.execute("SELECT value FROM meta WHERE key='foot_dist_v2'").fetchone():
            return
        n_active = c.execute("SELECT COUNT(*) FROM ai_players").fetchone()[0]
        changed = 0
        if n_active:
            salt = get_foot_salt(conn)
            for tbl in ("ai_players", "ai_players_seed"):
                try:
                    rows = c.execute(f"SELECT id, position, foot FROM {tbl} "
                                     f"WHERE position IS NOT NULL AND position!=''").fetchall()
                except sqlite3.OperationalError:
                    continue
                payload = []
                for r in rows:
                    nf = roll_foot(r["position"], r["id"], salt)
                    if nf != (r["foot"] or ""):
                        payload.append((nf, r["id"]))
                if payload:
                    c.executemany(f"UPDATE {tbl} SET foot=? WHERE id=?", payload)
                    if tbl == "ai_players":
                        changed = len(payload)
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('foot_dist_v2','1')")
        conn.commit()
        if n_active:
            print(f"[MIGRATE] 주발 분포 개정 — 현역 {n_active}명 중 {changed}명 주발 변경", flush=True)
    except sqlite3.OperationalError as e:
        print(f"[MIGRATE] 주발 분포 개정 건너뜀: {e}")


def _migrate_debut_contract_v1():
    """[2026-10 1회성] debut_contract_end_year(첫 계약 만료연도) 컬럼이 막 생긴
    세이브 정리. 컬럼은 전원 0으로 추가되는데, 그대로 두면 트리거
    (_create_debut_contract_triggers)가 "0 → 처음 바뀌는 계약"을 첫 계약으로
    잡으므로 기존 선수는 **다음 이적의 새 계약**이 첫 계약으로 잘못 박힌다.
      - 이적/연장/입대 등 계약 로그가 한 줄도 없는 선수: 지금 계약이 곧 생성 때
        받은 첫 계약(계약을 바꾸는 경로는 전부 로그를 남긴다) → 그 값으로 채운다.
      - 로그가 있는 선수: 첫 계약은 이미 덮여 알 수 없다 → -1(알 수 없음)로 막는다.
        화면은 -1/0이면 예전 추정 방식으로 폴백한다(world_browser 주석 참고).
    ai_players_seed는 건드리지 않는다 — 새 게임 시 시드 복원(INSERT)에서
    트리거가 시드 계약으로 정확히 채운다."""
    conn = get_conn(); c = conn.cursor()
    try:
        if c.execute("SELECT value FROM meta WHERE key='debut_contract_v1'").fetchone():
            return
        _logged = "SELECT player_id FROM ai_transfer_log"
        try:
            c.execute("SELECT 1 FROM ai_transfer_log_archive LIMIT 1")
            _logged += " UNION SELECT player_id FROM ai_transfer_log_archive"
        except sqlite3.OperationalError:
            pass
        c.execute(f"UPDATE ai_players SET debut_contract_end_year = -1 "
                  f"WHERE COALESCE(debut_contract_end_year,0) = 0 AND id IN ({_logged})")
        n_unknown = c.rowcount
        c.execute("UPDATE ai_players SET debut_contract_end_year = contract_end_year "
                  "WHERE COALESCE(debut_contract_end_year,0) = 0 AND COALESCE(contract_end_year,0) > 0")
        n_set = c.rowcount
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('debut_contract_v1','1')")
        conn.commit()
        if n_set or n_unknown:
            print(f"[MIGRATE] 첫 계약 만료연도 정리 — 채움 {n_set}명 / 알 수 없음 {n_unknown}명",
                  flush=True)
    except sqlite3.OperationalError as e:
        print(f"[MIGRATE] 첫 계약 만료연도 정리 건너뜀: {e}")


def _migrate_best_ovr_v1():
    """[2026-10 1회성, 신민용 리포트: "은퇴 목록 OVR이 100 넘게 뜬다"] (1) 현역
    ai_players.best_ovr을 시즌 OVR 기록 최댓값으로 채우고, (2) 이미 은퇴 목록에 들어간
    선수의 peak_ovr을 같은 기준(max(은퇴 시 OVR, 기록 최댓값))으로 전부 다시 계산한다 —
    fill_retired_extra_fields가 peak_ovr(노화 기준점)을 쓰던 동안 들어간 부풀려진 값을
    바로잡는다. hist는 한 번만 훑는다(_migrate_backfill_retired_peak_military와 같은 방식)."""
    import time as _t
    conn = get_conn(); c = conn.cursor()
    try:
        if c.execute("SELECT value FROM meta WHERE key='best_ovr_v1'").fetchone():
            return
        _t0 = _t.perf_counter()
        print("[MIGRATE] 선수 최고 OVR 기준 정리 중(최초 1회)...", flush=True)
        c.execute("DROP TABLE IF EXISTS temp._hist_best")
        c.execute("CREATE TEMP TABLE _hist_best AS SELECT player_id AS pid, MAX(ovr) AS m "
                  "FROM hist.ai_player_ovr_history GROUP BY player_id")
        c.execute("CREATE INDEX temp._hist_best_pid ON _hist_best(pid)")
        c.execute("UPDATE ai_players SET best_ovr = MAX(COALESCE(ovr,0), "
                  "COALESCE((SELECT m FROM temp._hist_best WHERE pid = ai_players.id), 0))")
        c.execute("UPDATE ai_players_retired SET peak_ovr = MAX(COALESCE(ovr,0), "
                  "COALESCE((SELECT m FROM temp._hist_best WHERE pid = ai_players_retired.id), 0))")
        c.execute("DROP TABLE IF EXISTS temp._hist_best")
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('best_ovr_v1','1')")
        conn.commit()
        print(f"[MIGRATE] 선수 최고 OVR 기준 정리 완료 {_t.perf_counter() - _t0:.1f}s", flush=True)
    except sqlite3.OperationalError as e:
        print(f"[MIGRATE] 최고 OVR 기준 정리 건너뜀: {e}")


def repair_cwc_match_groups():
    """[2026-07 버그 수정, 신민용 리포트: "클럽월드컵 경기 일정 여니
    'no such column: grp' 에러"] cwc_matches 테이블에 애초에 grp 컬럼이
    빠져 있었다(cl_matches엔 있었는데 클럽월드컵만 놓침) — 컬럼은 이번에
    ALTER TABLE로 추가했고 새로 생성되는 매치부터는 club_world_cup_engine.py
    가 정상적으로 채운다. 하지만 이 버그가 고쳐지기 전에 이미 생성된
    클럽월드컵 조별리그 매치는 grp가 빈 문자열로 남아있어 조별 순위표/
    일정 화면에서 계속 그룹 구분이 안 된다.

    이 함수는 1회성으로, 이미 grp가 채워져 있는 cwc_entries(팀별 조 배정)를
    기준으로 cwc_matches.grp를 역으로 채운다 — 조별리그 매치는 항상 같은
    조 안에서만 열리므로 home_team_id가 속한 조를 그대로 매치에 옮겨 적으면
    된다."""
    conn = get_conn()
    c = conn.cursor()
    try:
        row = c.execute("SELECT value FROM meta WHERE key='cwc_grp_backfill_v1'").fetchone()
    except Exception:
        row = None
    if row:
        conn.close()
        return
    fixed = 0
    try:
        blank_tids = [r["tournament_id"] for r in c.execute(
            """SELECT DISTINCT tournament_id FROM cwc_matches
               WHERE stage='group' AND (grp IS NULL OR grp='')""").fetchall()]
        for tid in blank_tids:
            entry_grp = {r["team_id"]: r["grp"] for r in c.execute(
                "SELECT team_id, grp FROM cwc_entries WHERE tournament_id=?", (tid,)).fetchall()}
            rows = c.execute(
                """SELECT id, home_team_id FROM cwc_matches
                   WHERE tournament_id=? AND stage='group' AND (grp IS NULL OR grp='')""",
                (tid,)).fetchall()
            for r in rows:
                g = entry_grp.get(r["home_team_id"])
                if g:
                    c.execute("UPDATE cwc_matches SET grp=? WHERE id=?", (g, r["id"]))
                    fixed += 1
        c.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('cwc_grp_backfill_v1',?)",
                  (str(fixed),))
        conn.commit()
        if fixed:
            print(f"[repair] 클럽월드컵 매치 grp 백필 {fixed}건 완료")
    except Exception as e:
        print("repair_cwc_match_groups 실패:", e)
        conn.rollback()
    finally:
        conn.close()


def remap_all_ovr():
    """calc_ovr 정규화(÷sum) 변경에 맞춰 기존 ai_players OVR을 전부 재계산.
    meta 플래그로 1회만 실행."""
    conn = get_conn(); c = conn.cursor()
    try:
        row = c.execute("SELECT value FROM meta WHERE key='ovr_remapped_v2'").fetchone()
    except Exception:
        row = None
    if row:
        conn.close(); return
    try:
        rows = c.execute(
            "SELECT id, position, " + ",".join(ALL_STATS) + " FROM ai_players"
        ).fetchall()
        # [최적화] 행마다 execute()를 개별 호출하던 것을 executemany()로 배치
        #  처리. 1회성 마이그레이션이지만 ai_players가 2.6만+ 행이라 배치로
        #  묶으면 첫 실행 시 버벅임을 줄일 수 있다. 계산 결과(new_ovr)는 동일.
        updates = [
            (calc_ovr(r["position"], {s: r[s] for s in ALL_STATS}), r["id"])
            for r in rows
        ]
        c.executemany("UPDATE ai_players SET ovr=? WHERE id=?", updates)
        c.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('ovr_remapped_v2','1')")
        conn.commit()
        # ai_players OVR이 바뀌었으므로 엔진의 팀 평균 OVR 캐시를 비운다.
        try:
            import game_engine
            game_engine._invalidate_team_ovr_cache()
        except Exception:
            pass
    except Exception as e:
        print("remap_all_ovr 실패:", e)
    finally:
        conn.close()


def migrate_money_to_thousand():
    """금액 저장 단위를 만원→천원(×10)으로 일괄 전환. meta 플래그로 1회만.
    기존 세이브의 salary/total_assets/total_earnings 및 커리어 salary를 보정."""
    conn = get_conn(); c = conn.cursor()
    try:
        row = c.execute("SELECT value FROM meta WHERE key='money_unit_thousand'").fetchone()
    except Exception:
        row = None
    if row:
        conn.close(); return
    try:
        # my_player 금액 컬럼
        c.execute("""UPDATE my_player SET
                        salary = salary * 10,
                        total_assets = total_assets * 10,
                        total_earnings = total_earnings * 10
                     WHERE id = 1""")
        # 커리어 기록의 연봉
        c.execute("UPDATE career_entries SET salary = salary * 10")
        c.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('money_unit_thousand','1')")
        conn.commit()
    except Exception as e:
        print("migrate_money_to_thousand 실패:", e)
    finally:
        conn.close()


def seed_initial_data(progress_cb=None, skip_ai_regen=False):
    """progress_cb(stage:str, done:int, total:int, detail:str)로 진행 상황을 알려준다.
    콜백이 없으면(None) 기존과 완전히 동일하게 동작 — 하위호환.

    skip_ai_regen: [2026-08 신설, 신민용 리포트: "game.db 삭제 후 앱을
    새로 켜면 전세계 선수단 생성을 하는데, 그 다음 '새 게임'→'생성'을
    눌러도 또 전세계 선수단 생성을 한다 — 왜 2번이냐"] 실제로 2번이
    맞았다: main.py 부트스트랩이 이 함수를 호출해 전세계 선수단(약
    12만 명, ~4~5초)을 한 번 생성하는데, 그 결과는 ai_players_seed에
    스냅샷만 되고 실제로는 전혀 안 쓰인다 — reset_game_data()(사용자가
    '생성'/'랜덤 생성'을 누르는 순간 호출됨)의 _regenerate_ai_players가
    그 스냅샷을 재사용하는 대신 매번 완전히 새로 무작위 재생성하도록
    이미 다른 버그(신민용 리포트: "새 게임을 눌러도 파워랭킹이 항상
    똑같다")를 고치며 바뀌어 있었기 때문이다(_regenerate_ai_players
    docstring 참고). 즉 부트스트랩 시점의 생성 결과는 사용자가 실제로
    캐릭터를 만드는 순간 통째로 버려지고 다시 만들어지는, 완전히
    낭비되는 작업이었다. True로 넘기면 국가/리그/팀/이름풀/산하팀
    분류/club_strength 초기화는 그대로 다 하되, 가장 비싼 단계(전세계
    선수단 생성 + ai_players_seed 스냅샷)만 건너뛴다 — 실제 생성은
    사용자가 '새 게임'을 실제로 시작하는 시점(reset_game_data)에
    한 번만 일어난다. 이미 seed된(기존) 세이브를 이어할 때는 이 함수가
    맨 위 조건에서 바로 return하므로 이 옵션 자체가 영향을 안 준다."""
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT value FROM meta WHERE key='seeded'")
    if c.fetchone(): conn.close(); return
    print("초기 데이터 삽입 중...")

    def _stage(name, total):
        if progress_cb: progress_cb(name, 0, total, "")

    _stage("국가 정보 생성", 1)
    _insert_countries(c)
    if progress_cb: progress_cb("국가 정보 생성", 1, 1, "")

    _stage("리그·팀 생성", len(LEAGUE_DATA))
    _insert_leagues_and_teams(
        c, progress_cb=(lambda d, t, name: progress_cb("리그·팀 생성", d, t, name)) if progress_cb else None)

    # [버그수정] 최초 시딩 직후(랜덤 배정 직후, 변형되기 전) 포메이션을
    # team_formation_seed에 스냅샷 — reset_game_data()가 이걸로 복원한다.
    # (원래도 랜덤 값이라 "정답"은 아니지만, ai_players_seed와 동일하게
    # "이번 세이브의 최초 상태"를 새 게임의 기준점으로 고정하는 목적)
    c.execute("DELETE FROM team_formation_seed")
    c.execute("INSERT INTO team_formation_seed(team_id, formation) SELECT id, formation FROM teams")

    # [2026-08 신설] 산하팀(리저브/B팀/유스팀) 분류 적용.
    # data/affiliate_raw.jsonl(GPT로 사전 분류·검증된 국가별 결과)을 읽어서
    # 방금 생성된 teams row들에 classification_status/parent_team_id를 채운다.
    # 이 시점에 해야 하는 이유: team_id가 실제로 배정된 직후라 이름 매칭이
    # 가장 정확하고, 아직 승강/시즌 진행이 전혀 없어 current_tier가
    # leagues.py 원본 tier와 100% 일치하는 상태이기 때문.
    _stage("산하팀 분류 적용", 1)
    try:
        from youth.affiliate_classify import apply_classification
        apply_classification(c)
    except Exception as _e:
        print(f"[산하팀 분류 적용 오류] {_e}")
    _fix_affiliate_start_tiers(c)   # [2026-10-31 유스팀 작업 A] 선수 생성 전에 부수 순서 위반 정리
    if progress_cb: progress_cb("산하팀 분류 적용", 1, 1, "")

    _stage("선수 이름 데이터 로딩", 1)
    _insert_player_names(c)
    if progress_cb: progress_cb("선수 이름 데이터 로딩", 1, 1, "")

    if skip_ai_regen:
        # [위 skip_ai_regen 주석 참고] 어차피 '새 게임 생성' 시점에
        # reset_game_data()가 다시 만들 것이므로 여기서는 건너뛴다.
        print("전세계 선수단 생성 건너뜀(새 게임 생성 시점에 다시 만들어짐)")
    else:
        # 팀 수를 미리 세어 진행률 total로 사용 (실제 처리 순서/개수와 100% 동일)
        _team_total = c.execute("SELECT COUNT(*) FROM teams").fetchone()[0]
        _stage("전세계 선수단 생성", _team_total)
        _generate_all_ai_players(
            c, progress_cb=(lambda d, t, name: progress_cb("전세계 선수단 생성", d, t, name)) if progress_cb else None)

        # [버그수정] 최초 시딩 직후(변형되기 전) ai_players 상태를 스냅샷으로 보관.
        # reset_game_data()가 이걸로 벌크 복원한다 — teams가 LEAGUE_DATA 원본으로
        # 결정론적으로 돌아가는 것과 동일하게, 선수단도 "최초 시딩 상태로 결정론적
        # 복귀"가 되도록 통일.
        ai_cols = [r["name"] for r in c.execute("PRAGMA table_info(ai_players)").fetchall()]
        col_list = ", ".join(ai_cols)
        c.execute(f"DELETE FROM ai_players_seed")
        c.execute(f"INSERT INTO ai_players_seed({col_list}) SELECT {col_list} FROM ai_players")

    # [2026-08 신설, 신민용 확정: 동적 팀 강도] 새 게임 최초 1회, 명문팀
    # 리스트를 club_strength 초기값으로 심는다. 이후로는 시즌마다
    # update_club_strength_after_season()이 실제 성적으로 이 값을
    # 계속 갱신하므로, 이 호출은 게임 시작 시 딱 한 번뿐이어야 한다.
    _stage("팀 위상 초기화", 1)
    try:
        seed_club_strength_from_prestige(conn)
    except Exception as _e:
        print(f"[club_strength 초기 시딩 오류] {_e}")
    if progress_cb: progress_cb("팀 위상 초기화", 1, 1, "")

    c.execute("INSERT INTO meta VALUES('seeded','1')")
    conn.commit(); conn.close()
    print("완료")

def _fix_affiliate_start_tiers(c):
    """[2026-10-31 신설, 신민용 확정 — 유스팀 작업 A] 새 월드의 산하팀 부수 순서 위반(모구단과 같은 부, 형제 산하팀이
    최하위가 아닌 같은 부 등)을 선수 생성 전에 맞교환으로 바로잡는다(affiliate_tiers.fix_start_tiers). 스위치
    (constants.AFFILIATE_LADDER_RULES)가 꺼져 있으면 아무것도 안 한다."""
    import constants as _C_aff
    if not getattr(_C_aff, "AFFILIATE_LADDER_RULES", False):
        return
    try:
        from youth import affiliate_tiers
        _n = affiliate_tiers.fix_start_tiers(c)
        if _n:
            print(f"[산하팀 부수 순서] 시작 월드 위반 {_n}건 맞교환으로 정리")
    except Exception as _e:
        print(f"[산하팀 부수 순서] 시작 월드 정리 오류(계속 진행): {_e}")


def _reset_teams_to_league_data(c):
    """[버그수정] '새 게임'을 눌러도 teams.league_id/current_tier가
    이전 플레이의 승강 결과 그대로 남아있던 문제를 고친다.
    reset_game_data()는 promotion_log 등 시즌 기록은 싹 지우면서도
    teams 테이블 자체(league_id, current_tier)는 건드리지 않았기 때문에,
    이전 판에서 승격/강등된 팀이 새 판에서도 엉뚱한 리그에서 시작했다.
    이 함수는 LEAGUE_DATA(leagues.py) 원본 배치를 기준으로 모든 팀의
    league_id/current_tier를 되돌린다. 팀 id(및 그에 딸린 선수단 등)는
    그대로 유지한 채 소속 리그 정보만 바로잡으므로 안전하다.

    [버그수정 2026-07, 신민용 리포트] 팀명이 같은 나라 안에서 중복되면
    (예: 데이터 오류로 '전북 현대 모터스'가 K리그1과 K3리그 양쪽에 잘못
    들어간 경우) (country_id, team_name)을 키로 쓰는 딕셔너리에서 나중에
    처리된 등급의 값이 먼저 값을 덮어써버려, 두 팀(서로 다른 team_id)이
    전부 같은(나중 값) 리그로 리셋되는 버그가 있었다 — 그 결과 한쪽 등급은
    팀이 하나 모자라고 다른 쪽은 하나 남는 현상이 생겼다(실측: 1부 11개/
    3부 15개, 원래는 12개/14개여야 함). 이제 이름이 같은 팀들을 id 오름차순
    으로 모아서, LEAGUE_DATA에 그 이름이 등장하는 순서와 1:1로 매칭한다 —
    이름 중복이 있어도 각 team_id가 자기 몫의 등급으로 정확히 돌아간다."""
    c.execute("SELECT id, name FROM countries")
    cid_by_name = {r["name"]: r["id"] for r in c.fetchall()}
    c.execute("SELECT id, country_id, tier FROM leagues")
    league_id_by_country_tier = {(r["country_id"], r["tier"]): r["id"] for r in c.fetchall()}

    # (country_id, team_name) -> [(league_id, tier), ...] — 이름이 중복되면
    # 리스트에 여러 항목이 쌓인다(등장 순서 그대로).
    target_lists = {}
    for country_name, tiers in LEAGUE_DATA.items():
        cid = cid_by_name.get(country_name)
        if cid is None:
            continue
        for tier_key, (league_name, team_names) in tiers.items():
            tier = _tier_to_int(tier_key)
            lid = league_id_by_country_tier.get((cid, tier))
            if lid is None:
                continue
            for team_name in team_names:
                target_lists.setdefault((cid, team_name), []).append((lid, tier))

    # DB의 팀들을 (country_id, name)별로 id 오름차순 그룹핑 — 최초 시딩 시
    # INSERT 순서(=LEAGUE_DATA 등장 순서)와 id 오름차순이 일치하므로, 이렇게
    # 모으면 이름이 중복돼도 각 team_id가 자기 원래 등급과 정확히 짝지어진다.
    c.execute("SELECT id, name, country_id FROM teams ORDER BY id")
    grouped = {}
    for r in c.fetchall():
        grouped.setdefault((r["country_id"], r["name"]), []).append(r["id"])

    updates = []
    for key, team_ids in grouped.items():
        dests = target_lists.get(key)
        if not dests:
            continue
        # 팀 추가/삭제로 개수가 어긋나는 예외적인 경우를 대비해 짧은 쪽 기준으로.
        n = min(len(team_ids), len(dests))
        for i in range(n):
            lid, tier = dests[i]
            updates.append((lid, tier, team_ids[i]))
    c.executemany("UPDATE teams SET league_id=?, current_tier=? WHERE id=?", updates)


def _reset_ai_players_from_seed(c):
    """[버그수정] '새 게임' 시 ai_players를 최초 시딩 상태로 벌크 복원.
    개별 재생성(_generate_all_ai_players, 5.9만 명 개별 INSERT + 팀당
    RANDOM() 조회) 대신, 미리 떠둔 스냅샷을 DELETE+INSERT SELECT 두 문장으로
    복사만 한다 — 랜덤 재계산이 없어 사실상 즉시 끝난다(인메모리 DB라 더더욱).
    [구버전 세이브 폴백] ai_players_seed가 비어있으면(이 패치 이전에 만든
    세이브 — 스냅샷을 못 떠둔 상태) 복원할 데이터가 없으므로, 지금의
    ai_players 상태를 그대로 시드로 확정해둔다. 그 판의 '새 게임'은
    1회에 한해 기존 동작(리셋 안 됨)과 같지만, 그 다음 '새 게임'부터는
    정상적으로 이번에 확정된 시드로 복원된다."""
    seed_cnt = c.execute("SELECT COUNT(*) c FROM ai_players_seed").fetchone()["c"]
    ai_cols = [r["name"] for r in c.execute("PRAGMA table_info(ai_players)").fetchall()]
    col_list = ", ".join(ai_cols)
    if seed_cnt == 0:
        c.execute(f"INSERT INTO ai_players_seed({col_list}) SELECT {col_list} FROM ai_players")
        return
    c.execute("DELETE FROM ai_players")
    c.execute(f"INSERT INTO ai_players({col_list}) SELECT {col_list} FROM ai_players_seed")


def _regenerate_ai_players(c, progress_cb=None, skip_generation=False):
    """[버그수정 2026-08, 신민용 리포트: "새 게임을 눌러도 같은 game.db에서는
    초기 파워랭킹(팀 순위·PS 수치)이 매번 완전히 똑같다"]

    원인: _reset_ai_players_from_seed()가 '재생성'이 아니라 '복사'였다 —
    ai_players_seed는 그 game.db가 최초 설치되던 딱 한 번의 순간에 뽑힌
    난수 결과(weighted_team_order의 팀 강도 순번, _gen_ai_stats의 가우시안
    노이즈, age 삼각분포 등)를 그대로 얼려둔 스냅샷이다. '새 게임'을 누를
    때마다 이 스냅샷을 그대로 복사만 해왔기 때문에, 선수단 OVR이 항상
    설치 시점과 완전히 동일했고 — power_ranking.py의 초기 PS 공식
    (PS = 1400 + (OVR-60)×30 + 리그등급보정)이 순수하게 이 OVR에서만
    나오므로, 파생되는 파워랭킹 1~20위 클럽·수치까지 소수점 단위로
    똑같이 반복됐다(신민용 실측 리포트와 일치).

    이 스냅샷 복사 방식 자체는 원래 다른 버그를 고치려고 도입됐다
    (아래 _reset_ai_players_from_seed 주석 참고 — '새 게임'을 눌러도
    이전 플레이에서 은퇴·성장으로 변형된 선수가 안 지워지던 문제).
    그 목적(선수단을 깨끗한 상태로 되돌리기)은 '복사' 대신 '재생성'으로도
    똑같이 달성되고, 매번 새 random 시퀀스가 뽑히므로 이번 리포트까지
    같이 해결된다 — 그래서 새 게임 리셋 경로를 이 함수로 교체한다.

    성능: _generate_all_ai_players는 이미 국가별 이름풀 캐싱(팀당 개별
    쿼리 10,423회 → 210회) + 팀당 executemany 배치(11번 INSERT → 1번)로
    최적화돼 있지만, 실측 결과 전세계 선수단(약 12만 명) 재생성 자체에
    약 4~5초가 걸린다(스냅샷 복사 방식은 거의 즉시였던 것과 대비됨) —
    "새 게임 버튼 반응성에 큰 영향 없다"던 최초 판단은 실측으로 정정한다.
    그래서 progress_cb를 그대로 _generate_all_ai_players에 전달해 UI가
    진행 상황을 보여줄 수 있게 한다(ui/start_screen.py의
    NewPlayerDialog._regenerate_world_with_progress 참고 — reset_game_data()
    호출 시점 자체도 '새 게임' 클릭이 아니라 '생성'/'랜덤 생성' 클릭으로
    옮겨서, 진행률 창이 실제로 오래 걸리는 지점에서만 뜨게 했다).
    ai_players_seed 스냅샷/구버전 세이브 폴백 로직(_reset_ai_players_from_seed)은
    혹시 모를 다른 용도를 위해 그대로 남겨두되, '새 게임' 경로에서는 더
    이상 쓰지 않는다.

    skip_generation: [2026-08 추가, 그런데 최초 구현에 버그 있었음 — 신민용
    리포트: "새 게임 하면 정상인데 나갔다 들어오니 모든 팀이 950.0으로
    뜬다"] MainWindow.go_to_start()(은퇴 화면의 "시작 화면으로" 버튼)처럼
    '지금 당장 화면을 시작 메뉴로 바꾸는 것'이 목적이고 실제 새 선수단은
    필요 없는 호출 지점을 위한 옵션이다.

    [버그 원인] 최초 구현은 skip_generation=True일 때도 "c.execute(DELETE
    FROM ai_players)"는 그대로 실행하고 재생성만 건너뛰어서, 시작 메뉴로
    돌아간 뒤 다음 "새 게임"→"생성"을 누르기 전까지 ai_players가 완전히
    빈 테이블로 남는 구간이 생겼다. 그런데 그 사이에 세계 파워랭킹 화면이
    열려 있거나(별도 창이라 시작메뉴로 안 닫힘) 다시 열리면
    ensure_initial_team_power_ranking()이 그 빈 테이블 기준으로 순위를
    계산해버린다 — _team_avg_ovr_seed()가 선수가 0명인 팀엔 폴백값 45.0을
    돌려주고, PS = 1400 + (45-60)×30 + 리그등급보정 = 950 + 리그등급보정
    인데 리그등급보정도 전 리그가 동일(45.0)해서 0이 되니 정확히 전 세계
    모든 팀이 950.0으로 동률 처리된다(신민용이 실측으로 보고한 수치와
    정확히 일치). 게다가 이 값이 team_power_rankings에 그대로 INSERT돼
    캐시되므로, 그 사이에 화면을 열어본 것만으로 오염된 값이 저장된다.

    [수정] "지금 당장 필요 없다"는 것과 "완전히 비워도 안전하다"는 것은
    다른 얘기였다 — 재생성(_generate_all_ai_players, ~5초)만 건너뛰고,
    DELETE도 하지 않는다. 대신 직전 플레이의 선수단이 그대로 남아있게
    되는데, 이건 화면이 시작 메뉴로 바뀐 뒤 실제로 "새 게임"→"생성"/
    "랜덤 생성"을 누르는 순간 어차피 (skip 없는) reset_game_data()가 다시
    호출되어 완전히 새로 재생성되므로 최종 결과에는 전혀 영향이 없다.
    그 사이 짧은 구간에 어쩌다 파워랭킹 화면이 열려도, 이제는 "완전히
    빈 테이블의 폴백값"이 아니라 "직전 플레이의 실제 OVR"을 기준으로
    계산되므로 최소한 950.0 균등 오염 같은 명백히 깨진 값은 나오지
    않는다."""
    if not skip_generation:
        c.execute("DELETE FROM ai_players")
        _generate_all_ai_players(c, progress_cb=progress_cb)


def _reset_formations_from_seed(c):
    """[버그수정] '새 게임' 시 teams.formation을 최초 시딩 상태로 복원.
    _shuffle_formations()가 시즌마다 팀의 ~20%를 랜덤 변경해도 reset_game_data()가
    이를 되돌리지 않아, 은퇴 후 새 게임을 해도 직전 플레이 말미의 포메이션이
    그대로 남아있던 문제를 고친다.
    [구버전 세이브 폴백] team_formation_seed가 비어있으면(이 패치 이전 세이브라
    스냅샷을 못 떠둔 상태) 복원할 데이터가 없으므로, 지금의 teams.formation 상태를
    그대로 시드로 확정해둔다 — ai_players_seed 폴백과 동일한 패턴. 그 판의
    '새 게임'은 1회에 한해 기존 동작(리셋 안 됨)과 같지만, 다음 '새 게임'부터는
    정상적으로 이번에 확정된 시드로 복원된다.
    """
    seed_cnt = c.execute("SELECT COUNT(*) c FROM team_formation_seed").fetchone()["c"]
    if seed_cnt == 0:
        c.execute("INSERT INTO team_formation_seed(team_id, formation) SELECT id, formation FROM teams")
    else:
        c.execute("""UPDATE teams SET formation = (
                        SELECT formation FROM team_formation_seed
                        WHERE team_formation_seed.team_id = teams.id)
                     WHERE id IN (SELECT team_id FROM team_formation_seed)""")
    # [2026-08 신설, 포메이션 20개 확장 + 스쿼드 적합도 시스템] formation_fit_bonus는
    # "그 세이브의 실제 로스터"를 기준으로 계산된 캐시값이라, 새 게임으로
    # 선수단이 통째로 재생성되면 그대로 두면 직전 플레이의 스쿼드 기준
    # 잔여값이 첫 시즌 매치 시뮬에 그대로 새어 들어간다 — 0으로 리셋해두면
    # 시즌 첫 전환(_shuffle_formations)에서 새 로스터 기준으로 다시 계산된다.
    c.execute("UPDATE teams SET formation_fit_bonus = 0")


def _reset_club_strength(c):
    """[버그수정] '새 게임' 시 teams.club_strength(동적 팀 강도)를 최초 명문팀
    시딩 상태로 복원. update_club_strength_after_season()이 매 시즌 실제 성적으로
    이 값을 계속 갱신하는데, reset_game_data()가 이를 안 건드려서 은퇴 후 새
    게임을 해도 직전 플레이에서 여러 시즌 누적된 club_strength가 그대로 남아
    매치 가중치 계산에 영향을 주고 있었다.
    seed_club_strength_from_prestige()는 "이미 0이 아닌 팀은 건드리지 않는다"는
    가드가 있어(기존 세이브에 안전하게 재적용하기 위함), 재시딩 전에 전부 0으로
    비워야 한다 — 그러면 최초 설치 때와 동일하게 명문팀 리스트에 있는 팀만
    시드 값으로 채워지고, 나머지는 0(=시즌 진행 전 초기 상태)으로 남는다.
    """
    c.execute("UPDATE teams SET club_strength = 0")
    seed_club_strength_from_prestige(c.connection)


def _recreate_history_db_empty():
    """[2026-10 성능, 신민용 리포트: "새 게임 시작이 오래 걸린다" — 2082년 세이브 표 비우기 17.1초 중 16.1초가
    기록 DB(7GB)의 DELETE] 새 게임은 지난 판 기록이 하나도 필요 없으므로, 기록 DB 파일을 **지금과 똑같은 표
    구조의 빈 파일**로 바꾼다. 표 구조는 지금 파일의 sqlite_master(표·인덱스·뷰·트리거 정의)를 그대로 옮겨
    만든다 — 그래서 PK 재구축 등 이미 끝난 기록 DB 마이그레이션 상태(meta 플래그)와 어긋나지 않는다.
      1) 대기 중인 기록 저장을 다 끝내고(history_drain) 기록 저장 스레드를 멈춘다
      2) 메인 연결을 닫는다(기록 DB를 붙여 쓰는 유일한 연결) — 그 전에 commit
      3) 빈 새 파일에 같은 정의를 만들고, 옛 파일(-wal/-shm 포함)을 지운 뒤 새 파일로 바꾼다
      4) 다음 get_conn()이 새 파일을 붙이고, 기록 저장 스레드는 다음 저장 때 다시 뜬다
    실패하면 False를 돌려주고 기존 파일을 그대로 둔다 — 호출부는 예전처럼 DELETE로 비운다.
    반환: 성공 여부."""
    global _history_worker_thread
    hist_path = _history_db_path()
    if not USE_MEMORY_DB or not os.path.exists(hist_path):
        return False
    try:
        history_drain()
    except Exception as _e:
        print(f"[RESET] 기록 DB 새로 만들기 건너뜀(기록 저장 오류): {_e}")
        return False
    conn = get_conn()
    try:
        conn.commit()
        defs = [r[0] for r in conn.execute(
            "SELECT sql FROM hist.sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' "
            "ORDER BY CASE type WHEN 'table' THEN 0 WHEN 'index' THEN 1 ELSE 2 END, rowid").fetchall()]
    except Exception as _e:
        print(f"[RESET] 기록 DB 새로 만들기 건너뜀(구조 읽기 실패): {_e}")
        return False
    if not defs:
        return False
    new_path = hist_path + ".new"
    for _p in (new_path, new_path + "-wal", new_path + "-shm"):
        if os.path.exists(_p):
            _retry_on_windows_lock(os.remove, _p)
    try:
        _nc = sqlite3.connect(new_path)
        try:
            for _sql in defs:
                _nc.execute(_sql)
            _nc.commit()
        finally:
            _nc.close()
    except Exception as _e:
        print(f"[RESET] 기록 DB 새로 만들기 건너뜀(새 파일 생성 실패): {_e}")
        try:
            os.remove(new_path)
        except Exception:
            pass
        return False
    # 기록 저장 스레드 정지(대기열 종료 신호) → 메인 연결 닫기 — 이 뒤로는 옛 파일을 쥔 연결이 없다
    _th = _history_worker_thread
    if _th is not None and _th.is_alive():
        _history_queue.put(None)
        _th.join(timeout=30)
    _history_worker_thread = None
    reset_conn_pool()
    try:
        for _p in (hist_path + "-wal", hist_path + "-shm"):
            if os.path.exists(_p):
                _retry_on_windows_lock(os.remove, _p)
        _retry_on_windows_lock(os.replace, new_path, hist_path)
    except Exception as _e:
        print(f"[RESET] 기록 DB 교체 실패(기존 파일 유지, DELETE로 비움): {_e}")
        try:
            os.remove(new_path)
        except Exception:
            pass
        get_conn()   # 기존 파일을 다시 붙인다
        return False
    get_conn()   # 새 파일을 붙인다
    return True


def reset_game_data(progress_cb=None, skip_ai_regen=False, start_year=None):
    """start_year: [2026-10 버그수정, 신민용 리포트: "1986년으로 처음 만든 뒤 새 게임을
    2000년으로 하면 감독 경력이 1986~2000년 '- -'로 남는다" / "선수가 팀에 들어가면 감독이
    다 사라진다"] 이번 새 게임에서 고른 시작 연도. 이 함수는 create_player(시작 연도를
    meta에 저장하는 곳)보다 **먼저** 돌면서 세계를 만드는데, 그동안 연도를 get_game_start_year()
    로 읽었다 — 그 값은 아직 **이전 판**의 시작 연도(meta + 모듈 캐시)였고, 설치 직후라면
    상수 기본값(2000)이었다. 그래서 감독 재임 시작·계약 만료·나이, 대표팀 감독, AI 선수
    계약/데뷔 연도·연봉 기준 연도, 초기 입대가 전부 엉뚱한 해로 찍혔다(실측 세이브: 2000년
    게임인데 감독 재임 1986년 시작, 첫 시즌 전환에 6,950팀 감독 동시 교체). 시작 연도를
    여기서 먼저 확정하고 세계를 만든다. None이면(시작 화면 복귀 등) 예전처럼 둔다.

    progress_cb(done:int, total:int, detail:str) — 선수단 재생성
    (_regenerate_ai_players, 전체 소요시간의 대부분을 차지) 단계에서만
    호출된다. 콜백이 없으면(None) 기존과 동일하게 동작한다.

    skip_ai_regen: [2026-08 추가, 신민용 리포트: "은퇴 후 '시작 화면으로'를
    누르면 진행률 창도 없이 5초 정도 멈춘다"] MainWindow.go_to_start()는
    NewPlayerDialog를 거치지 않고 곧바로 reset_game_data()를 불렀는데,
    _regenerate_ai_players 도입 이후 이 호출도 ~5초짜리 전세계 선수단
    재생성을 포함하게 돼버렸다 — "새 게임" 버튼과 똑같은 문제가 여기서도
    재발한 것. 이 지점의 진짜 목적은 my_player/career_entries 등 현재
    세이브를 지워서 '이어하기'를 비활성화하고 시작 메뉴로 돌아가는 것뿐,
    새 선수단이 그 순간 당장 필요한 게 아니다 — 그래서 True를 넘기면
    ai_players 재생성만 건너뛴다(그 외 teams/my_player/career_entries 등
    삭제는 그대로 다 수행). 실제 선수단 재생성은 그 다음 사용자가
    "새 게임"→"생성"/"랜덤 생성"을 눌러 reset_game_data()가 (skip 없이)
    다시 호출되는 시점에 진행률 창과 함께 정식으로 일어난다."""
    # [2026-12-12] 게임 모드 저장 파일(game_mode_state.json) — 참가팀이 이전 세계 선수단이라 새 게임에서 지운다.
    try:
        from mode.store import clear_state as _gm_clear_state
        _gm_clear_state()
    except Exception as _e_gm:
        print(f"[게임 모드] 저장 파일 정리 실패(건너뜀): {_e_gm}", flush=True)
    _apss_bump()        # [2026-11 성능] 새 게임 — 기록 DB 재사용 값 폐기
    _aip_bump()
    invalidate_intl_apps_cache()   # [2026-09] intl_squad 합계 캐시(새 DB/초기화 시 반드시 버린다)
    invalidate_military_cache()    # [2026-10] 군팀 id 캐시(team_id가 새 판에서 재사용되므로 반드시 버린다)
    _clear_world_browser_caches()   # [2026-09] 이전 판 팀 기록 캐시 제거
    # [2026-09 신설, 신민용 리포트: "새 선수 생성할 때 이렇게 멈추는데?"]
    # 새 게임(세계 생성) 경로는 단계가 10개가 넘는데 여태 구간 계측이
    # 하나도 없어서, 멈춘 것처럼 보일 때 어디가 범인인지 알 방법이 없었다
    # (진행률 콜백이 도는 _regenerate_ai_players 말고는 전부 깜깜이다).
    # 화면이 굳는 동안에도 터미널과 live_sim.log에 단계가 찍히게 한다.
    import time as _t_rst
    _rst_t0 = _t_rst.perf_counter()
    _rst_marks = []

    def _rst_mark(label):
        _now = _t_rst.perf_counter()
        _prev = _rst_marks[-1][1] if _rst_marks else _rst_t0
        _rst_marks.append((label, _now))
        print(f"[RESET] {label} {_now - _prev:.2f}s", flush=True)

    # [2026-10 성능] 기록 DB는 같은 구조의 빈 파일로 바꾼다(아래 DELETE 목록의 hist.* 는 빈 표라 즉시 끝남).
    # 메인은 디스크에서 다시 읽지 않는다(곧 다 지운다) — 스키마·마이그레이션 점검만.
    _hist_new = _recreate_history_db_empty()
    _rst_mark("기록 DB 새 파일" if _hist_new else "기록 DB 새 파일(건너뜀 — DELETE로 비움)")
    init_db(load=False)  # 마이그레이션 적용
    _rst_mark("init_db")
    # [2026-10 버그수정] 세계를 만들기 전에 이번 판 시작 연도부터 확정한다(위 docstring).
    # 아래 _regenerate_ai_players · run_initial_enlistment · _migrate_managers ·
    # _migrate_national_managers · 감독 능력치/연봉이 전부 get_game_start_year()를 읽는다.
    if start_year is not None:
        set_game_start_year(int(start_year))
    conn = get_conn(); c = conn.cursor()
    # [2026-08 버그수정, 신민용 리포트: "no such table: team_power_rating"
    # (완전히 새 설치본 등 파워랭킹 화면을 한 번도 연 적 없는 DB에서 새
    # 게임 시작 시 크래시)] power_ranking.py의 8개 테이블은 init_db()가
    # 아니라 power_ranking.ensure_power_ranking_tables()가 처음 쓰일 때
    # (파워랭킹 화면 조회, 시즌 종료 집계 등) 지연 생성한다 — 그래서 그
    # 시점이 한 번도 없었던 DB에는 테이블 자체가 없는 채로 아래 DELETE
    # 목록에 걸려 그대로 크래시났다. 지우기 전에 먼저 만들어서(없으면
    # CREATE, 있으면 그대로) DELETE가 항상 안전하게 돌도록 한다.
    try:
        from records.power_ranking import ensure_power_ranking_tables
        ensure_power_ranking_tables(conn)
    except Exception:
        pass
    # [2026-07 버그수정, 신민용 리포트: "새 게임 하면 이전 데이터가 다 안
    # 사라지는 거 아니냐"] 팀/리그 ID가 새 게임에서도 그대로 재사용되는데
    # (팀 row는 새로 안 만들고 UPDATE만 함), match_results_archive/
    # qual_results/offer_refused 3개가 이 삭제 목록에서 빠져 있었다 —
    # 그래서 이전 플레이의 과거 시즌 결과·예선 순위·오퍼 거절 이력이 새
    # 게임에도 그대로 남아, 같은 league_id에 "있어야 할 리 없는" 과거
    # 시즌 데이터가 섞여 보이는 버그(예: 방금 고친 "일정이 안 뜬다" 건도
    # 이게 원인의 일부였을 가능성이 높다)로 이어질 수 있었다.
    # [2026-08 버그수정, 신민용 리포트: "은퇴 후 새로 시작하면 팀이 있는데
    # 없는 것처럼 오류가 난다"] league_season_standings(이번 세션에 성능
    # 개선용으로 새로 추가한 시즌 요약 테이블)이 이 삭제 목록에서 빠져
    # 있었다 — 그래서 새 게임을 시작해도 이전 플레이의 시즌 요약이
    # 그대로 남아있었고, league_id/team_id가 새 게임에서도 재사용되는
    # 구조라 이전 플레이 때 그 자리에 있던 "다른 팀"의 승/무/패 기록이
    # 새 게임의 순위표 조회(get_league_standings)에 잘못 섞여 나왔다.
    # [2026-08 버그수정, 신민용 리포트: "은퇴 이후 새 게임을 시작해도
    # 부상 이력이 남아있다"] injury_history는 my_player(id=1)에만 종속되는
    # 테이블인데(위 스키마 주석 참고, ai_players 쪽 부상은 여기 기록 안 됨)
    # my_player 자체는 DELETE 후 새 id=1로 재생성되면서도 이 테이블은 삭제
    # 목록에서 빠져 있었다 — 그래서 이전 캐릭터의 과거 부상 이력이 새로
    # 시작한 캐릭터의 player_id=1과 그대로 매칭돼 커리어/은퇴 창에 이전
    # 플레이의 부상 기록이 섞여 나왔다.
    from founding import club_founding as _cf_rst
    _cf_rst.drop_all(c)   # [2026-12-23] 지난 판에서 만든 구단은 새 판에 남지 않게 팀 행까지 지운다(소유 기록 등은 아래 목록이 비운다)
    for t in ["military_po",   # [2026-10] 군데스리가 승강 플레이오프 기록
              # [2026-10 주포·부포] player_id가 ai_players.id(새 게임에서 재사용)와 내 선수(-1)라
              # 이전 판 부포가 새 판 선수에게 붙지 않도록 반드시 비운다(sub_positions.py).
              "ai_player_sub_positions",
              "my_player","injury_history","career_entries","promotion_log","trophy_log","awards",
              "my_youth_history",   # [2026-12-04 ③] 내 선수 가상 유스 기록
              # [2026-12-19 가문 시스템] 가문 구성원·임신·사건·키(family/core.py) — 새 게임 create_player가 뿌리를 다시 만든다.
              "family_members", "family_pregnancies", "family_events", "family_meta",
              # [2026-12-22 버그수정, 신민용 승인] 나라별 가문 지도자 자리 기록(연도 키) — 이전 판보다 늦은 연도로 새 게임을
              # 시작하면 3년 묶음 계산에 이전 판 기록이 섞일 수 있어 같이 비운다.
              "family_coach_quota",
              "nat_retirement_log",
              "game_log","match_results","match_results_archive","match_details",
              "season_state","qual_results","offer_refused",
              # [2026-09 DB 분리 2차] 이 표들은 이제 main이 아니라 hist에
              # 산다 — 이 목록은 그냥 f"DELETE FROM {t}"로 도는 단순
              # 루프라 스키마 접두어를 명시해야 한다(ai_player_ovr_history
              # 때와 같은 이유). 이전이 아직 안 끝난 세이브를 위한 main
              # 잔여분 정리는 이 루프 바로 뒤에서 따로 처리한다.
              "hist.league_season_standings",
              # [2026-08 신설, 상반기/하반기 이적 기록 분리 기능] 방금
              # 추가한 상반기 순위 스냅샷 표도 당연히 새 게임에서 비워야
              # 한다 — 안 비우면 이전 판의 "2010년 상반기 순위" 같은
              # 스냅샷이 새 게임의 (팀 id가 재사용된) 엉뚱한 팀 기록으로
              # 잘못 붙는다(이 세션에서 반복 확인된 패턴과 동일).
              "hist.league_season_standings_half",
              "intl_history","intl_tournaments","intl_entries","intl_matches","intl_squad","intl_formations","nat_generation",
              # [2026-10 신설] 대표팀 후보군(소집 경쟁에 포함됐으나 최종 명단에서 탈락).
              "intl_callup_pool",
              "intl_callup_role_pool",   # [2026-11-15] 선발 그룹별 후보 라인(표시 전용)
              # [2026-10-27 신설] 국가대표 출전 경력·국대 은퇴 기록(player_id가 새 게임에서 재사용된다).
              "ai_nt_career",
              "cl_tournaments","cl_entries","cl_matches","cl_history",
              "goal_events",
              "shootout_totals",   # [2026-12-01] 승부차기 선수별 통산(player_id가 새 게임에서 재사용된다)
              "league_live_stats", "league_live_teams",   # [2026-12-01] 내 리그 실시간 득점·도움
              "league_live_statlog",   # [2026-12] 시즌 중 AI 능력치 변화 기록(소급 복원용 — player_id 재사용)
              # [2026-08 버그수정, 신민용 리포트: "새 게임 시작하면 챔스는 새로
              # 시작하는데 세계 축구 기록실의 역대 유로파/컨퍼런스는 안 지워진다"]
              # el_*(유로파급)/ecl_*(컨퍼런스급)는 cl_*와 완전히 동일한 구조로
              # 2026-08에 새로 추가됐는데, 이 삭제 목록엔 반영이 안 돼있었다 —
              # 그래서 챔스는 새 게임 때 정상적으로 비워지는데 유로파/컨퍼런스만
              # 이전 플레이 기록이 그대로 남아 세계 축구 기록실에 미래 연도까지
              # 쌓여있는 것처럼 보였다.
              "el_tournaments","el_entries","el_matches","el_history",
              "ecl_tournaments","ecl_entries","ecl_matches","ecl_history",
              # [2026-08 신설, 10순위 슈퍼컵 시스템 구축 — el_*/ecl_*가 겪었던
              # 것과 완전히 같은 버그를 처음부터 막는다] sc_*도 el_*/ecl_*와
              # 동일한 구조라 새 게임 시작 시 반드시 같이 비워야 한다.
              "sc_tournaments","sc_entries","sc_matches","sc_history",
              "cwc_tournaments","cwc_entries","cwc_matches",
              "cup_tournaments","cup_entries","cup_matches","cup_history",
              # [2026-09 버그수정, 신민용 리포트: "새 게임을 시작해도 이전
              # 세계관의 3부/4부 컵대회가 그대로 남아있다"] lower_cup_*
              # (competition/lower_cup_engine.py, 2026-09 신설)는 바로 위
              # cup_*와 완전히 같은 구조·같은 수명인데 이 삭제 목록에만
              # 빠져 있었다 — 이 프로젝트가 el_*/ecl_*/sc_*에서 이미 세 번
              # 겪은 "새 대회 표를 이 목록에 추가하는 걸 깜빡함" 패턴의
              # 네 번째 재발이다. team_id/league_id가 새 게임에서도
              # 재사용되는 구조라, 안 지우면 이전 판의 3부/4부 컵 대진과
              # 우승 기록이 새 게임의 엉뚱한 팀 것으로 그대로 남는다.
              "lower_cup_tournaments","lower_cup_entries","lower_cup_matches","lower_cup_history",
              # [2026-12-12 신설] 카라바오컵 — 위 주석의 "새 대회 표 추가 깜빡함" 재발 방지로 만들 때 같이 넣는다.
              "carabao_tournaments","carabao_entries","carabao_matches","carabao_history",
              "league_team_regions", "league_playoffs",   # [2026-12-22 권역 리그] league_id·team_id 재사용 함정 동일
              "league_day_shifts",   # [2026-12-13] 리그 경기 날짜 조정 기록(5번) — 같은 이유로 만들 때 같이 넣는다
              # [2026-09 신설] 국내 슈퍼컵(domestic_super_cup_engine) — 위
              # lower_cup_*에서 이미 한 번 재발했던 "새 대회 표를 이 목록에
              # 추가하는 걸 깜빡함" 패턴의 다섯 번째 재발을 막기 위해,
              # 테이블을 만드는 바로 이 커밋에서 처음부터 같이 추가한다.
              "domestic_sc_tournaments","domestic_sc_entries","domestic_sc_matches","domestic_sc_history",
              "po_pending_slots","po_tournaments","po_matches","po_history",
              # [2026-09 신설 — 감독 시스템] managers/team_managers도 반드시
              # 같이 비운다. 위 lower_cup_*·domestic_sc_* 주석이 말하는 바로
              # 그 패턴의 여섯 번째 재발을 막는 것 — team_id가 새 게임에서도
              # 재사용되므로, 안 지우면 이전 세계관의 감독이 새 게임의 같은
              # id 팀에 그대로 붙어 있는다. 더 나쁜 건 그 감독의 style_attack이
              # 이전 월드의 tactic_tendency 사본이라, 새로 생성된 팀 성향과
              # 어긋난 채로 경기·포메이션에 영향을 준다는 점이다(②단계부터
              # 경기 로직이 감독을 읽는다). 비워두면 같은 init_db 안의
              # _migrate_managers가 새 월드 기준으로 전부 다시 만든다.
              "team_managers","managers",
              # [2026-12 수석코치] 수석 재임도 같은 함정 — 수석 사람(managers 행)은 위에서 지워지는데
              # 재임 기록만 남으면, 아래 _migrate_assistants가 "이미 있음"으로 보고 건너뛰어
              # 새 게임 시작 시즌 수석이 전부 없는 감독을 가리켰다(전 팀 수석 공석으로 보임).
              "team_assistants",
              # [2026-12-18 유스 감독] 유스 재임·자리 구조도 같은 함정(자리 구조는 새 세계 시점에 다시 정한다).
              "youth_coach_links", "youth_seat_plan",
              # [2026-10] 사용자 감독 팀 선발 선택 — team_id 재사용 함정 동일.
              "user_team_plans",
              # [2026-10] 구단 구매 — 소유·예산·예산 기록도 같은 함정.
              "club_ownership", "club_budget", "club_budget_log",
              # [2026-12-19] 구단 이름 바꾸기·대표 구단 — team_id 재사용 함정 동일(새 판에 바꾼 이름이 남지 않게).
              "team_custom_names", "club_owner_featured",
              "club_manager_orders",       # [2026-12-22] 구단주 감독 교체 기록·예약 — 같은 함정
              "club_staff_contracts", "club_staff_pay", "club_staff_payroll",   # [2026-12-22] 소유 구단 코치 계약·연봉 장부
              "club_staff_talks", "club_staff_codes",   # [2026-12-22] 후보 협상 상태·맡아 둔 MG 번호
              "spectator_match_details",   # [G2] 관전 기록
              # [2026-09 — ③-d] 대표팀 감독 재임 이력과 목표 스냅샷도 같은
              # 이유로 지운다. country_id/tournament_id 역시 새 게임에서
              # 재사용되므로, 안 지우면 이전 세계관의 대표팀 감독과 목표가
              # 새 게임에 그대로 남는다(위 team_managers와 똑같은 함정).
              "national_team_managers","national_objectives",
              # [2026-11-15] 시즌별 구단 목표 기록 — team_id 재사용 함정 동일.
              "team_season_ambition",
              "team_season_cont_goal",   # [2026-11 구단 목표 2단계] 대륙대회 목표 — 같은 함정
              "national_qual_objectives",   # [2026-11 국가대표 평가 v2] 예선 목표
              # [2026-08 버그수정, 신민용 리포트: "새 게임(2000년) 시작했는데
              # 2001년 파워랭킹이 남아있다"] power_ranking.py의 8개 테이블
              # (레이팅 원본 2개 + 연도별 스냅샷 2개 + 연속우승 카운터 2개 +
              # 리그파워 캐시 + 팀별 레이어B 이력)이 이 삭제 목록에서 통째로
              # 빠져 있었다 — team_id/league_id가 새 게임에서도 재사용되는
              # 구조라, 이전 플레이 때 쌓인 파워랭킹 데이터가 새 게임에도
              # 그대로 남아 아직 오지도 않은 미래 연도 순위까지 보이는
              # 버그로 이어졌다.
              "team_power_rating","country_power_rating",
              # [2026-09 DB 분리 2차] team_power_rankings는 hist로 이전됨.
              "hist.team_power_rankings","country_power_rankings",
              # [2026-10 버그수정, 신민용 리포트: "1986년 시작 3년 돌렸는데 이전 순위 맨 위에
              # 2000이 뜬다"] 리그 파워랭킹 저장표(2026-09 신설)만 이 목록에서 빠져 있어 이전 판
              # (2000년 시작)의 연도 행이 새 판 리그 이력에 그대로 남았다.
              "hist.league_power_rankings",
              "team_league_streak","country_regional_streak",
              # [2026-09 DB 분리 2차] team_b_history는 hist로 이전됨.
              "league_power","hist.team_b_history",
              # [2026-11] 세계 생성 직후 초기 리그 파워(power_ranking.store_initial_league_power) — 새 판에서 다시 쓴다.
              "league_power_initial",
              # [2026-08 v3.2 신설] 리그 상대강도 임시 테이블도 새 게임
              # 시작 시 당연히 비워야 한다(어차피 시즌 종료마다 자체
              # 정리되지만, 게임 중간에 리셋할 수도 있으므로 안전하게 포함).
              "team_season_opp_strength",
              # [2026-08 신설, 선수 이름 직접 입력 기능] ai_players.id는
              # 새 게임에서 AUTOINCREMENT로 재사용되므로, 이 표를 안 비우면
              # 이전 플레이에서 지어준 이름이 새 게임의 (우연히 같은 id를
              # 받은) 완전히 다른 선수에게 잘못 붙는다 — 이 프로젝트에서
              # 반복됐던 "새 테이블을 삭제 목록에 추가하는 걸 깜빡함" 버그를
              # 이번엔 처음부터 방지.
              "ai_player_custom_names",
              # [2026-10 신설] 감독 지정 이름 — 위와 같은 이유(감독도 새
              # 게임에서 재생성되며 managers.id가 재사용된다).
              "manager_custom_names",
              # [2026-08 버그수정, 신민용 리포트: "지금 2005년인데 선수
              # 검색에 2015년 은퇴로 뜬다 — 2001~2004년 실제 뛴 기록도
              # 같이 보인다"] 바로 위 ai_player_custom_names 추가할 때
              # 세웠던 원칙("ai_players.id는 새 게임에서 재사용된다")을
              # 정작 ai_players_retired/ai_transfer_log 자체에는 못
              # 적용해뒀다 — 이 둘은 원래부터 이 삭제 목록에 없었다.
              # ai_players.id가 새 게임에서 이전 판과 우연히 같은 값으로
              # 재사용되면, 그 id로 남아있던 이전 판의 은퇴 기록
              # (ai_players_retired, "2015년 은퇴, 35세" 같은 미래
              # 시점 기록)과 이적 기록(ai_transfer_log, get_ai_player_
              # team_timeline이 연도별 소속팀 재구성에 그대로 쓰는 표)이
              # 새 게임의 완전히 다른 선수 것인 양 화면에 섞여 나왔다.
              "ai_players_retired", "ai_transfer_log",
              # [2026-08 신설, 연도별 OVR 아카이브] 위와 같은 이유(id
              # 재사용) — 안 비우면 새 게임의 다른 선수가 이전 판 OVR
              # 이력을 이어받는다.
              # [2026-08 DB 분리] 이 표는 이제 main이 아니라 hist(별도
              # 파일 history.db, _history_db_path() 참고)에 산다 — 이
              # DELETE FROM 목록은 아래에서 그냥 f"DELETE FROM {t}"로
              # 도는 단순 루프라 스키마 접두어를 명시해야 한다(안 붙이면
              # SQLite가 main을 먼저 찾는데 이제 main엔 이 표가 없다).
              "hist.ai_player_ovr_history",
              # [2026-08 버그수정, 최적화 감사 중 발견 — 이 프로젝트에서
              # 반복돼온 "새 테이블을 이 삭제 목록에 추가하는 걸 깜빡함"
              # 패턴의 또 한 건] ai_player_position_history가 바로 위
              # ai_player_ovr_history와 완전히 같은 시점(run_ai_offseason)에
              # 같은 키(player_id, year)로 쌓이는 쌍둥이 표인데, ovr 쪽만
              # 삭제 목록에 들어있고 position 쪽은 빠져 있었다. 그 결과
              # 은퇴 후 새 게임을 시작해도 이전 판의 포지션 이력이 통째로
              # 남았고, 새 게임을 반복할수록 이 표만 무한 증식했다
              # (실측 세이브: 7,344,610행 중 7,064,538행(96%)이 이미
              # 존재하지 않는 이전 판 선수의 유령 행 — 그 세이브 파일
              # 333MB 중 236MB가 이 표 하나였다). 새 게임 시작 시 반드시
              # 같이 비운다. 기존 세이브에 이미 쌓인 유령 행은
              # _migrate_history_tables()가 1회 정리한다.
              # [2026-08 DB 분리] 위 ai_player_ovr_history와 같은 이유로
              # hist. 접두어 필요.
              "hist.ai_player_position_history",
              # [2026-09 신설] 이번에 새로 만든 상반기 역할 아카이브(위
              # ai_player_position_history의 반기 쌍둥이 표)도 신설
              # 시점에 바로 같이 비운다.
              "hist.ai_player_position_history_half",
              # [2026-09 버그수정, 이번 신설 작업 중 자체 발견] team_season_
              # lineup(팀 검색 "그 해 포메이션", 44차 신설)과 그 반기
              # 쌍둥이 team_season_lineup_half(같은 44차 신설)가 지금껏
              # 이 삭제 목록에 아예 없었다 — 바로 위 ai_player_position_
              # history와 완전히 같은 클래스의 버그(이 프로젝트에서
              # 반복돼온 "새 표를 이 목록에 추가하는 걸 깜빡함" 패턴)를
              # 신설 당시부터 놓치고 있었던 것. slots_json/bench_json의
              # player_id가 ai_players.id를 참조하므로, 새 게임을
              # 시작해도 이전 판 선수를 가리키는 포메이션이 팀 검색에
              # 그대로 남아있었을 것(season_individual_awards와 동일한
              # 유령참조 패턴 — 다만 아직 사용자 리포트는 없었다).
              "hist.team_season_lineup", "hist.team_season_lineup_half",
              # [2026-12-12] 위 두 표 선수들의 그 해 세부 능력치(게임 모드) — 같은 이유로 비운다.
              "hist.team_season_player_stats",
              # [2026-08 신설] 연도별 평점/골/도움 요약(세계 축구 기록실
              # 확장) 아카이브도 위 ai_player_position_history와 완전히
              # 같은 이유로 새 게임 시작 시 비운다 — 이 프로젝트에서
              # 반복돼온 "새 표를 이 목록에 추가하는 걸 깜빡함" 패턴을
              # 신설 시점에 바로 방지.
              "hist.ai_player_season_stats",
              # [2026-09 신설] 대회별(국내컵/클럽대항전/슈퍼컵/클럽월드컵)
              # 평점·골·도움 추정치 아카이브도 바로 위 ai_player_season_stats와
              # 완전히 같은 이유(같은 시점에 같이 쌓이는 쌍둥이 표)로 새 게임
              # 시작 시 반드시 같이 비운다 — 이 프로젝트가 반복해서 겪은 "새
              # 표를 이 목록에 추가하는 걸 깜빡함" 패턴을 신설 시점에 바로 방지.
              "hist.ai_player_season_stats_by_comp",
              "hist.ai_player_season_team_stats",   # [2026-10] 이적생 팀별 리그 기록
              # [2026-09 버그수정, 신민용 리포트: "새 게임 시작했는데 개인상에서
              # 상받은 선수를 클릭해도 안 뜨고, 팀 검색에 가보면 그 선수가
              # 없다"] hist.season_individual_awards("🎖 역대 개인상" 탭 —
              # 세계상(발롱도르/푸스카스)/국제대회/클럽 대항전/리그전/컵대회
              # 5개 카테고리가 전부 이 표 하나를 공유, get_league_awards 등
              # world_browser.py의 get_*_awards 계열이 전부 여기서 조회)가
              # 이 삭제 목록에서 빠져 있었다 — 이 표의 player_id는
              # ai_players.id를 참조하는데, ai_players는 몇 줄 아래
              # _regenerate_ai_players가 통째로 지우고 새로 만든다. 그래서
              # 새 게임을 시작해도 이전 판에서 상 받았던 (이제는 존재하지
              # 않는) player_id를 가리키는 행이 그대로 남고, 그 행을
              # 클릭하면 선수 상세가 안 뜨거나(open_to_player가 못 찾음)
              # 실제로 팀 검색에 들어가봐도 그 선수 자체가 없는 현상으로
              # 이어졌다. 이 프로젝트에서 반복돼온 "새 표를 이 목록에
              # 추가하는 걸 깜빡함" 패턴의 또 한 건.
              "hist.season_individual_awards",
              # [2026-08 신설] my_player 전용 연도별 OVR 아카이브도 새
              # 게임에서 비워야 한다 — 안 비우면 새로 만든 캐릭터의 선수
              # 검색 화면에 이전 캐릭터의 OVR 이력이 그대로 뜬다.
              "my_player_ovr_history",
              # [2026-08 신설] my_player 전용 연도별 포지션/역할 아카이브도
              # 같은 이유로 비운다 — 바로 위 my_player_ovr_history와 정확히
              # 같은 실수(새 표를 이 목록에 추가하는 걸 깜빡함)를 이 프로젝트가
              # 이미 ai_player_position_history에서 한 번 겪은 적이 있어서
              # (_migrate_history_tables 주석 참고) 신설 시점에 바로 같이 넣는다.
              "my_player_position_history",
              # [2026-08 신설] my_player 전용 연도별 평점/골/도움 아카이브도
              # 같은 이유로 비운다.
              "my_player_season_stats",
              # [2026-09 버그수정, 신민용 리포트: "은퇴 후 새 시작 하면 완전히
              # 처음 게임을 깔고 시작하는 거랑 같이 깨끗해야 하는데 뭐가
              # 남는 거 같다"] 전체 테이블 81개를 이 목록과 전수 대조하고 임시
              # DB에서 reset을 실제로 돌려 확인한 결과 아래 2개가 빠져 있었다.
              # (1) ai_transfer_log_archive — 5시즌 지난 이적 기록이 옮겨가는
              #     표(_prune_ai_transfer_log). world_browser.get_ai_player_team_
              #     timeline/_team_ever_player_ids가 player_id로 UNION 조회하는데
              #     ai_players.id가 새 게임에서 재사용되므로, 이전 판을 6년 이상
              #     했다면 이전 판 이적 기록이 새 판 선수의 "연도별 기록" 소속팀과
              #     팀 검색 "거쳐간 선수"에 섞여 나왔다. 바로 위 ai_transfer_log는
              #     있는데 그 아카이브 쌍둥이만 빠진, 이 목록의 반복 누락 패턴.
              # (2) ai_player_realstat_season — 내 경기 실측 골/도움 누적표.
              #     player_id가 역시 ai_players.id라 이전 판 행이 새 판 선수에
              #     붙는다(현재는 읽는 곳이 없어 화면 영향은 없지만 무한 누적).
              "ai_transfer_log_archive",
              "ai_player_realstat_season"]:
        c.execute(f"DELETE FROM {t}")
    # [2026-12-23 구단주 이적 투자] 표가 있을 때만 비운다(처음 투자할 때 생기는 표라 위 목록에 넣으면 투자한 적 없는 세이브에서 새 게임이 멈춘다).
    from club import club_invest as _cinv_reset
    _cinv_reset.reset(c)
    # [2026-11-25 SUB_POS_V2] 새 부포 표·생성 판정 완료 표·변환 표시도 비운다(표가 없으면 무동작 — V2를 켠 적 없는 세이브).
    try:
        from squad import sub_positions as _subp_v2r
        _subp_v2r.reset_v2(c)
    except Exception:
        pass
    # [2026-11-22] 기록 화면 통산 장부 — player_id·team_id가 새 판에서 재사용되므로 비우고, 빈 장부를 유효로 표시한다.
    from records import record_ledger as _rl_reset
    _rl_reset.reset_empty(c)
    # [2026-10 신설] U-23 올림픽 전용 표 — tournament_id·player_id가 새 게임에서 재사용되므로
    # 반드시 비운다(이 목록의 "새 표 추가를 깜빡함" 재발 방지). 꺼져 있으면 표 자체가 없다.
    for _t in ("oly_reserve_cut", "oly_squad_meta", "oly_squad_roles", "oly_military_benefit",
               "oly_team_managers", "oly_objectives",   # [2026-10 2단계] U-23 감독 재임·목표
               # [2026-11-26 버그수정, 신민용 리포트: "새 게임 시작하면 이전 데이터가 안 지워지는 것 같다"] 국대 선발
               # v4.1 AI 상반기 추정 기록(intl_engine._v41_ai_half_stats — (선수, 연도) 키로 저장값이 있으면 다시
               # 계산하지 않고 그대로 쓴다). player_id·연도가 새 판에서 재사용되므로 안 비우면 새 게임 국대 선발이
               # 이전 판 선수 기록을 읽는다(실측: 10시즌 판 → 새 게임 후 92만 행·2010년까지 그대로 남음). 처음 쓸 때
               # 만들어지는 표라 없을 수 있다.
               "intl_half_stats",
               "intl_half_stats_past", "ai_transfer_log_archive_undo"):   # [2026-12-25] 기록 DB 쪽(records/past_records.py)
        try:
            c.execute(f"DELETE FROM {_t}")
        except sqlite3.OperationalError:
            pass
    # [2026-12-08 버그수정, 신민용 확정] 가상 유스 V3·EX 기록 표 — 새 게임에서만 비운다(불러오기는 그대로 유지).
    # 처음 쓸 때 만들어지는 표라 없을 수 있다. 실측: 이전 판 행이 새 게임에 그대로 남았다(vy3_talent 2.5만 행·
    # vy_grace 541행·vy3_meta 월드 키 등 — id 비재사용이라 동작 영향은 없었지만 같은 "삭제 목록 누락" 유형).
    #   vy_exit_wait  95+ 유스 외부 진출 대기 기록(youth_paths.run_exit95)
    #   vy3_meta      V3 월드 키(virtual_youth._v3_key — 새 월드는 새 키)
    #   vy3_talent    V3 잠재력 단계(특급 판정 — youth_supply·youth_market)
    #   vy3_pot_lift  V3 잠재력 보정 기록(검증용)
    #   vy3_rare95    V3 희귀 95+ 기록(검증용)
    #   vy_grace      유스팀 자격 유예·폐쇄 상태(virtual_youth·my_youth)
    # 아래 build_world(새 월드 가상 유스 생성)보다 앞이라, 새 월드가 만든 기록은 지워지지 않는다.
    for _t in ("vy_exit_wait", "vy3_meta", "vy3_talent", "vy3_pot_lift", "vy3_rare95", "vy_grace"):
        try:
            c.execute(f"DELETE FROM {_t}")
        except sqlite3.OperationalError:
            pass
    # [2026-09 DB 분리 2차] hist로 옮긴 표들이 (마이그레이션이 아직 안
    # 끝났거나 한 번 실패한 세이브에서) main에 그대로 남아있을 수 있다 —
    # 그 경우 무자격 이름은 main을 먼저 가리키므로, 위 hist. DELETE만으론
    # 이전 판 데이터가 새 게임에 그대로 남는다(이 프로젝트에서 반복돼온
    # "새 게임인데 이전 판 기록이 남는다" 버그와 정확히 같은 유형).
    # 이미 옮겨간 세이브에서는 표 자체가 없어 조용히 건너뛴다(멱등).
    for _t in ("team_power_rankings", "team_b_history",
               "league_season_standings", "league_season_standings_half",
               "ai_player_ovr_history", "ai_player_position_history",
               "ai_player_season_stats", "ai_player_season_stats_by_comp"):
        try:
            c.execute(f"DELETE FROM main.{_t}")
        except sqlite3.OperationalError:
            pass
    # [2026-09 버그수정, 신민용 리포트: "새 게임 시작했는데 최근 검색이
    # 남아있다"] meta 테이블은 마이그레이션 완료 플래그(*_v1 등)·
    # game_start_year·seeded 같은 여러 종류의 키를 한 테이블에 같이
    # 담아 쓰는 범용 key-value 표라 통째로 비우면 안 된다(마이그레이션
    # 플래그를 지우면 init_db()가 다음 실행 때 이미 끝난 마이그레이션을
    # 다시 돌리려 함). world_browser.add/get/clear_recent_searches가
    # 쓰는 recent_search_league/team/country 3개 키만 새 게임 시작 시
    # 지운다 — 이것도 위와 동일한 "새로 생긴 종류의 데이터를 삭제
    # 목록에 추가하는 걸 깜빡함" 패턴이라, 새 게임을 시작해도 리그/팀/
    # 국가 검색창 밑 "최근 검색" 버튼에 이전 판에서 찾아봤던 항목이
    # 그대로 남아있었다.
    c.execute("DELETE FROM meta WHERE key LIKE 'recent_search_%'")
    # [2026-10 버그수정] 내 선수 입대 예약 키는 판(세이브)마다 달라야 한다 — 새 게임에 남으면
    # 17세 선수가 시즌 끝에 입대해버렸다(신민용 리포트).
    c.execute("DELETE FROM meta WHERE key='my_military_reserved_team'")
    # [2026-10] 출전정지 원인 기록(game_engine.suspension_log_text)도 판마다 다르다.
    c.execute("DELETE FROM meta WHERE key LIKE 'susp_cause:%'")
    # [2026-10] 대회별 카드 규칙 상태(card_rules) — 대회 id가 새 판에서 재사용된다.
    c.execute("DELETE FROM meta WHERE key LIKE 'card_state:%'")
    c.execute("DELETE FROM meta WHERE key='card_rules_legacy_v1'")
    c.execute("DELETE FROM meta WHERE key='career_season_salary'")   # [2026-12-11] 승강 전 시즌 연봉(커리어 표시용)
    # [2026-11-06] GK 2명 연속 판정 기록(ai_lifecycle._GK_SHORT_META_KEY) — team_id가 새 판에서 재사용된다.
    c.execute("DELETE FROM meta WHERE key='gk_short_after_offseason'")
    c.execute("DELETE FROM meta WHERE key='ai_age_year'")   # [2026-12-05] 새 게임 = 나이가 시작 연도 나이(fill_retired_extra_fields)
    # [2026-10] 내 경기 AI 선수 실측 기록 — player_id·tournament_id가 새 판에서 재사용된다.
    for _rt in ("real_match_stats", "real_team_matches", "form_log",
                "gerd_muller_goals"):   # [2026-10-30] 게르트 뮐러상 칸별 골 — player_id가 새 판에서 재사용된다
        try:
            c.execute(f"DELETE FROM {_rt}")
        except sqlite3.OperationalError:
            pass
    try:
        from match_sim import controlled_matches as _cm_rst
        _cm_rst._COVER_CACHE.clear()   # [2026-10 A안] 참가 대회 캐시 — 대회 id가 새 판에서 재사용된다
    except Exception:
        pass
    try:
        from squad import sub_positions as _subp_rst
        _subp_rst.clear()          # [2026-10 주포·부포] 메모리 캐시도 같이 비운다
    except Exception:
        pass
    _rst_mark("표 비우기(DELETE)")
    c.execute("UPDATE teams SET wins=0,draws=0,losses=0,goals_for=0,goals_against=0")
    # [2026-09 버그수정, 위 삭제 목록 주석과 같은 조사] 팀의 "흐름" 컬럼
    # 4개(모멘텀 종류/남은 시즌, 연속 강등 횟수, 중위권 정체 횟수)는 시즌
    # 전환마다 game_engine이 갱신하는데 새 게임에서 초기화되지 않았다 —
    # 이전 판 흐름이 새 판 첫 시즌들의 club_strength 변화와 승강 판정에
    # 그대로 이어졌다. 스키마 기본값(ALTER TABLE ... DEFAULT ''/0)과 같은
    # "완전 새 설치" 상태로 되돌린다.
    c.execute("UPDATE teams SET momentum_type='', momentum_seasons_left=0, "
              "relegation_streak=0, stagnation_streak=0")
    # [2026-09 신설 — 감독 시스템 ③단계] 구단 목표도 같은 이유로 되돌린다.
    # teams row는 DELETE가 아니라 UPDATE로 재사용되므로, 안 비우면 이전
    # 판에서 계산된 목표("우승 도전" 등)가 새 게임 첫 시즌의 감독 경질
    # 판정 기준으로 그대로 쓰인다.
    c.execute("UPDATE teams SET club_ambition=''")
    from youth import virtual_youth as _vy_rst
    _vy_rst.drop_world(c)   # [2026-11-22 1단계] 이전 판 가상 팀·선수 정리(새 월드 생성이 다시 만든다)
    _reset_teams_to_league_data(c)
    _fix_affiliate_start_tiers(c)   # [2026-10-31 유스팀 작업 A] 원본 배치의 부수 순서 위반 정리(선수 생성 전)
    try:
        # [2026-10-31 유스팀 작업 A] 산하팀 단계표는 판마다 달라야 한다(team_id가 새 판에서 재사용 —
        # 이전 판 단계가 남으면 최하위 리그 동률 순서가 이전 판 기준으로 정해진다).
        c.execute("DELETE FROM affiliate_ladder")
    except sqlite3.OperationalError:
        pass
    _rst_mark("팀/리그 원본 복원")
    _regenerate_ai_players(c, progress_cb=progress_cb, skip_generation=skip_ai_regen)
    if not skip_ai_regen and _vy_rst.active():
        # [2026-11-22 1단계] 가상 유스(대상 판정은 이 시점 기준으로 고정) [2026-11-26 VY_STANDALONE] 기본 게임 유스팀도
        # (보유 범위 S 1~4·A 1~3·B 1~2·C 이하 1부, 클럽당 VY_SA_POOL명 — 이후 매 오프시즌 재평가)
        _vy_rst.build_world(c, get_game_start_year())
    _rst_mark("선수단 재생성" + (" (건너뜀)" if skip_ai_regen else ""))
    _reset_formations_from_seed(c)
    _reset_club_strength(c)
    # [2026-10 병역 시스템 3단계] 월드를 평소대로 다 만든 뒤 "이미 군데스리가가
    # 돌아가고 있던 세계"로 초기 입대를 한 번 돌린다(기능 켜졌을 때만). 감독
    # 재생성(_migrate_managers)보다 앞이어야 군팀도 감독을 받는다 — 군팀 자체는
    # 이미 있으므로 순서상 문제는 없고, 선수 이동만 여기서 끝내 둔다.
    if military_enabled() and not skip_ai_regen:
        from military_service import run_initial_enlistment
        run_initial_enlistment(c, get_game_start_year())
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('military_init_year', ?)", (str(get_game_start_year()),))
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('military_log_year_v2', '1')")   # 새 게임은 고친 규약으로 기록됨
    if not skip_ai_regen:
        try:
            from squad import squad_depth as _sd_rst     # [2026-12-18 신민용 확정] 자리마다 후보 최소 1명 — 새 월드의 빈 후보 자리
            print(f"[DEPTH] 새 월드 {_sd_rst.repair(c, get_game_start_year(), new_only=True)}")
        except Exception as _sde:
            print(f"[선수단 깊이] 새 월드 보정 실패(계속 진행): {_sde}")
    conn.commit()
    _rst_mark("포메이션/클럽전력 + commit")
    # [2026-09 신설 — 감독 시스템] 감독을 새 월드 기준으로 다시 만든다.
    # [순서가 중요] reset_game_data는 맨 앞에서 init_db()를 부르고 **그
    # 뒤에** 표를 비우므로, init_db 안의 _migrate_managers는 아직 옛 감독이
    # 남아있는 상태에서 이미 지나갔다 — 여기서 다시 부르지 않으면 새 게임이
    # 감독 0명으로 시작해서, 다음 앱 실행 전까지 경질·포메이션 파생이 전부
    # 폴백 경로로만 돈다. _reset_teams_to_league_data로 tactic_tendency가
    # 새로 정해진 뒤에 불러야 그 값이 감독의 style_attack으로 옮겨간다.
    try:
        _migrate_managers()
    except Exception as _e:
        print(f"[RESET] 감독 재생성 실패(계속 진행): {_e}")
    # [2026-09 — ③-d] 대표팀 감독도 같은 이유로 여기서 다시 심는다. 위
    # DELETE 목록이 national_team_managers를 비웠으므로, 안 부르면 새 게임이
    # 대표팀 감독 0명으로 시작한다.
    try:
        _migrate_national_managers()
    except Exception as _e:
        print(f"[RESET] 대표팀 감독 재생성 실패(계속 진행): {_e}")
    # [2026-10 6번 1단계] 새 월드 감독들의 능력치 — 시작 자리(팀 전력·명문 등급)로 생성.
    try:
        _migrate_manager_abilities()
    except Exception as _e:
        print(f"[RESET] 감독 능력치 생성 실패(계속 진행): {_e}")
    # [2026-12 수석코치] 새 월드 감독 자리마다 시작 수석 — 감독 능력 채움 뒤(init_db와 같은 순서).
    try:
        _migrate_assistants()
    except Exception as _e:
        print(f"[RESET] 수석코치 생성 실패(계속 진행): {_e}")
    # [2026-12-18 유스 감독] 가상 유스 자리마다 시작 유스 감독 — 수석 뒤(init_db와 같은 순서).
    try:
        _migrate_youth_coaches()
    except Exception as _e:
        print(f"[RESET] 유스 감독 생성 실패(계속 진행): {_e}")
    # [2026-10] 새 월드는 처음부터 새 기준(대표팀 = 베스트11)으로 만들었다 — 대표팀
    # 감독 능력 재산정(_migrate_national_manager_ability_v2)이 다시 돌지 않게 표시.
    try:
        _cr = get_conn()
        _cr.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('mgr_nat_ability_v2','1')")
        # [2026-10] 새 월드는 처음부터 새 부수 배수(6~8부 분리) — 눈금 옮기기도 다시 안 돈다.
        _cr.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('mgr_tier_scale_v1','1')")
        _cr.commit()
        _cr.close()
    except Exception as _e:
        print(f"[RESET] 대표팀 감독 능력 기준 표시 실패(계속 진행): {_e}")
    # [2026-10 감독 연봉] 새 월드 시작 계약(클럽·대표팀)의 연봉 기록 — 리그 기준값 캐시는 이전 판
    # league_id를 들고 있을 수 있으므로 먼저 비운다. 기록 전용이라 실패해도 진행한다.
    try:
        from manager import manager_salary as _msal
        _msal.clear_cache()
        _msal.reconcile()
    except Exception as _e:
        print(f"[RESET] 감독 연봉 기록 실패(계속 진행): {_e}")
    _rst_mark("감독 재생성")
    # season_state가 방금 통째로 지워졌으므로 get_state() 캐시도 반드시
    # 비워야 한다 — 안 그러면 새 게임 시작 직후에도 이전 플레이의 연도/
    # 주차가 캐시에 남아 화면에 계속 보이는 버그가 생긴다.
    try:
        import game_engine
        game_engine._invalidate_state_cache()
    except Exception:
        pass
    # [2026-09 신설, 위 삭제 목록 주석과 같은 조사] "은퇴 → 새 게임"은 앱을
    # 새로 켜는 것과 달리 같은 파이썬 프로세스 안에서 이어지므로, DB를
    # 비워도 모듈 전역 캐시는 이전 판 값을 그대로 들고 있다. 대부분은 대회
    # 생성/시즌 전환 때 스스로 비워지지만 game_engine._week_intl_cl_day_cache
    # ((주차, 내 팀, 시즌) → 국제대회·챔스 경기일)는 어디서도 안 비워져서,
    # 같은 팀으로 다시 시작하면 이전 판 일정 기준 날짜가 쓰일 수 있었다.
    # 이 캐시와, 팀 OVR/포메이션 등 팀 단위 캐시 묶음을 같이 비운다.
    try:
        import game_engine
        game_engine._week_intl_cl_day_cache.clear()
        game_engine._invalidate_team_ovr_cache()
    except Exception:
        pass

    # [2026-09 신설, 신민용 지적: "새 게임 할 때 live_sim.log도 삭제하고
    # 다시 시작하는 로직을 안 만들면 계속 쌓일듯"] 위의 DELETE 목록과
    # 완전히 같은 취지인데, 대상이 DB 테이블이 아니라 파일(game_engine.py
    # 옆 live_sim.log)이라 그 목록에 안 걸려 있었다 — 새 게임을 시작해도
    # 이전 판의 계측 줄이 그대로 남아, tools/time_probe.py처럼 로그 끝에서
    # "[PERF] 연도전환 총"을 찾는 도구가 어느 판의 수치인지 구분할 수
    # 없었다. 통째로 지우지 않고 live_sim.prev.log로 한 세대 넘긴다
    # (game_engine.reset_live_log 주석 참고). 로그는 진단용 부산물이라
    # 실패해도 새 게임 진행을 막으면 안 된다.
    try:
        import game_engine
        game_engine.reset_live_log()
    except Exception:
        pass
    _rst_mark("상태캐시 무효화 + 로그 회전")

    # [2026-08 신설, 신민용 리포트: "은퇴 이후 새 게임을 반복할수록 렉이
    # 쌓이는 것 같다"] 실제 세이브 4개(설치 직후/1트/2트/3트)를 dbstat으로
    # 비교 검증한 결과, 행 개수·파일 크기는 사이클마다 거의 그대로였지만
    # (reset 자체는 깔끔하게 잘 지움) match_results/ai_players/
    # league_season_standings 같은 핵심 테이블의 "페이지 단편화율"이
    # 사이클을 반복할 때마다 계속 나빠지고 있었다(예: match_results
    # 35%→62%→72%). 원인: 위의 대량 DELETE + _reset_*_from_seed의 대량
    # UPDATE/INSERT가 반복되면서, SQLite가 지워진 페이지를 재활용은 하되
    # 테이블별로 순서 있게 재배치는 안 해준다 — 그 결과 한 테이블의 행들이
    # 파일 전체에 점점 더 흩어져 저장되고, 이게 인메모리 DB↔game.db
    # 백업(backup() API, load_from_disk/flush_to_disk)에도 그대로
    # 복제되어 앱을 껐다 켜도 안 없어지고 계속 누적된다. VACUUM으로
    # 테이블을 파일 안에서 다시 순서대로 재배치하면 이 단편화가 즉시
    # 해소된다(실측: match_results 단편화 71.7%→0.1%, 파일도 약간 축소).
    # 새 게임을 누를 때만 1회 도는 작업이라(인메모리 DB 기준 1초 내외)
    # 실제 플레이 중 버튼 반응성에는 영향이 없다.
    conn.execute("VACUUM")
    _rst_mark("VACUUM(main)")
    # [2026-08 DB 분리] 위 DELETE 목록의 hist.ai_player_ovr_history/
    # hist.ai_player_position_history도 방금 대량 삭제됐다 — bare VACUUM은
    # main만 정리하므로 hist도 따로 정리해야 history.db 파일 크기가
    # 실제로 줄어든다.
    try:
        conn.execute("VACUUM hist")
    except sqlite3.OperationalError:
        pass
    _rst_mark("VACUUM(hist)")
    conn.close()
    _rst_total = _t_rst.perf_counter() - _rst_t0
    _rst_detail = " | ".join(
        f"{_lab} {_tm - (_rst_marks[_i-1][1] if _i else _rst_t0):.2f}s"
        for _i, (_lab, _tm) in enumerate(_rst_marks))
    print(f"[RESET] 새 게임 세계 생성 총 {_rst_total:.2f}s ({_rst_detail})", flush=True)
    try:
        import game_engine
        game_engine._live_debug(
            f"[RESET] 새 게임 세계 생성 총 {_rst_total:.2f}s ({_rst_detail})")
    except Exception:
        pass

# ─── OVR 가중치 ───────────────────────────────────────────────
WEIGHTS = {
    "GK":  dict(stamina=8,speed=3,jump=10,strength=4,shooting=1,passing=3,dribbling=1,tackling=2,heading=3,positioning=15,setpiece=2,mental=8,confidence=5,leadership=5,concentration=15),
    "CB":  dict(stamina=8,speed=5,jump=10,strength=12,shooting=1,passing=5,dribbling=2,tackling=15,heading=12,positioning=10,setpiece=3,mental=5,confidence=5,leadership=5,concentration=10),
    "LB":  dict(stamina=8,speed=10,jump=3,strength=6,shooting=1,passing=8,dribbling=5,tackling=12,heading=5,positioning=8,setpiece=3,mental=5,confidence=5,leadership=5,concentration=8),
    "RB":  dict(stamina=8,speed=10,jump=3,strength=6,shooting=1,passing=8,dribbling=5,tackling=12,heading=5,positioning=8,setpiece=3,mental=5,confidence=5,leadership=5,concentration=8),
    "CDM": dict(stamina=8,speed=3,jump=3,strength=10,shooting=2,passing=8,dribbling=3,tackling=15,heading=5,positioning=12,setpiece=3,mental=8,confidence=5,leadership=5,concentration=10),
    "CM":  dict(stamina=8,speed=5,jump=3,strength=6,shooting=5,passing=12,dribbling=8,tackling=8,heading=3,positioning=10,setpiece=5,mental=5,confidence=5,leadership=5,concentration=8),
    "CAM": dict(stamina=5,speed=5,jump=3,strength=4,shooting=10,passing=12,dribbling=10,tackling=3,heading=3,positioning=12,setpiece=8,mental=5,confidence=5,leadership=5,concentration=8),
    "LW":  dict(stamina=5,speed=12,jump=3,strength=3,shooting=10,passing=8,dribbling=12,tackling=0,heading=3,positioning=10,setpiece=5,mental=5,confidence=5,leadership=5,concentration=8),
    "RW":  dict(stamina=5,speed=12,jump=3,strength=3,shooting=10,passing=8,dribbling=12,tackling=0,heading=3,positioning=10,setpiece=5,mental=5,confidence=5,leadership=5,concentration=8),
    "CF":  dict(stamina=5,speed=8,jump=8,strength=8,shooting=12,passing=10,dribbling=10,tackling=0,heading=10,positioning=10,setpiece=5,mental=5,confidence=5,leadership=3,concentration=8),
    "ST":  dict(stamina=5,speed=10,jump=10,strength=10,shooting=15,passing=3,dribbling=5,tackling=0,heading=15,positioning=13,setpiece=5,mental=5,confidence=5,leadership=3,concentration=8),
}
ALL_STATS = ["stamina","speed","jump","strength","shooting","passing","dribbling",
             "tackling","heading","positioning","setpiece",
             "mental","confidence","leadership","concentration"]

# 포지션별 가중치 합은 상수 → 1회만 계산해 재사용(calc_ovr 핫루프 분모 재계산 제거).
_WEIGHT_SUMS = {pos: sum(w.values()) for pos, w in WEIGHTS.items()}
# [최적화] w.items()를 튜플로 1회만 캐싱 → calc_ovr 핫루프(AI 5.9만명 시즌마다 호출)에서
# 매번 제너레이터+dict.get() 이중 호출을 하던 것을 단순 for문 + 단일 get()으로 대체.
# (동일 입력에 대해 완전히 동일한 결과를 반환함 — 순수 계산 방식만 최적화, 로직/수치 변경 없음)
_WEIGHT_ITEMS = {pos: tuple(w.items()) for pos, w in WEIGHTS.items()}
# ALL_STATS 이름→인덱스 맵 (리스트 기반 고속 경로용)
STAT_IDX = {s: i for i, s in enumerate(ALL_STATS)}
# [최적화] w를 (인덱스, 가중치) 튜플로도 캐싱 → calc_ovr_from_list에서 이름 조회 없이 처리.
_WEIGHT_IDX_ITEMS = {pos: tuple((STAT_IDX[s], wt) for s, wt in w.items())
                     for pos, w in WEIGHTS.items()}

def get_ai_player_custom_name(player_id: int, conn=None) -> str:
    """[2026-08 신설, 신민용 요청: "AICD8C 식별코드로 뜨는 선수 이름을
    직접 입력할 수 있게"] 저장된 사용자 지정 이름을 돌려준다 — 없으면
    빈 문자열(호출부가 이걸 보고 constants.ai_player_code(id)로 폴백)."""
    _own = conn is None
    conn = conn or get_conn()
    row = conn.execute("SELECT custom_name FROM ai_player_custom_names WHERE player_id=?",
                        (player_id,)).fetchone()
    if _own:
        conn.close()
    return row[0] if row else ""


def get_ai_player_custom_names(player_ids, conn=None) -> dict:
    """[2026-08 신설] 여러 선수의 사용자 지정 이름을 한 번의 쿼리로
    일괄 조회 — 포메이션 화면처럼 한 번에 11~23명을 그리는 곳에서
    선수마다 따로 쿼리(N+1)하지 않도록. 이름이 없는 선수는 반환 dict에
    아예 키가 없다(호출부가 .get(pid)로 없으면 코드 폴백)."""
    if not player_ids:
        return {}
    _own = conn is None
    conn = conn or get_conn()
    placeholders = ",".join("?" * len(player_ids))
    rows = conn.execute(
        f"SELECT player_id, custom_name FROM ai_player_custom_names WHERE player_id IN ({placeholders})",
        list(player_ids)).fetchall()
    if _own:
        conn.close()
    return {r["player_id"]: r["custom_name"] for r in rows}


import re as _re
_AI_CODE_IN_TEXT_RE = _re.compile(r"(?<![0-9A-Za-z])AI[0-9A-Z]{4,7}(?![0-9A-Za-z])")


_FAMILY_CODE_IN_TEXT_RE = _re.compile(r"(?<![0-9A-Za-z])FAMILY[0-9]{2,}(?![0-9A-Za-z])")


def _refresh_family_codes_in_texts(texts, conn=None):
    """[2026-12-19] 가족 코드(FAMILY01)판 refresh_ai_codes_in_texts — 이름을 짓기 전에 저장된 경기 로그 줄의
    "FAMILY01"을 지금 지어진 이름으로 바꿔 보여준다(저장된 글은 그대로). 가족 번호 = 플레이어를 뺀 가족 행의 순서."""
    if not any(t and "FAMILY" in t for t in texts):
        return texts
    codes = set()
    for t in texts:
        if t and "FAMILY" in t:
            codes.update(_FAMILY_CODE_IN_TEXT_RE.findall(t))
    _own = conn is None
    conn = conn or get_conn()
    rep = {}
    try:
        fam = conn.execute("""SELECT f.ai_player_id, f.manager_id, f.custom_name,
                                     (SELECT custom_name FROM ai_player_custom_names c WHERE c.player_id=f.ai_player_id),
                                     (SELECT custom_name FROM manager_custom_names c WHERE c.manager_id=f.manager_id)
                              FROM family_members f WHERE f.is_player=0 ORDER BY f.id""").fetchall()
        for code in codes:
            n = int(code[6:])
            if n < 1 or n > len(fam) or code != f"FAMILY{n:02d}":
                continue
            pid, mid, own_name, pname, mname = fam[n - 1]
            nm = (pname if pid else (mname if mid else own_name)) or ""
            nm = nm.strip()
            if nm and nm != code:
                rep[code] = nm
    except Exception:
        rep = {}
    finally:
        if _own:
            conn.close()
    if not rep:
        return texts
    return [(_FAMILY_CODE_IN_TEXT_RE.sub(lambda m: rep.get(m.group(0), m.group(0)), t)
             if (t and "FAMILY" in t) else t) for t in texts]


def refresh_ai_codes_in_texts(texts, conn=None):
    """[2026-10 신설, 신민용 리포트: "경기 로그에 바꾼 이름이 아니라 AI0JP4로 뜬다"] 경기 로그·경기
    상세 문구는 저장하는 순간의 표시명(이름이 없으면 AI 코드)이 글자로 박힌다 — 그 뒤에 이름을 지어도
    옛 줄엔 코드가 남는다. 저장된 글은 그대로 두고, 보여줄 때 글 속 AI 코드(AI0JP4 — 선수마다
    유일하고 id로 정확히 되돌릴 수 있음)를 지금 지어진 이름으로 바꿔 돌려준다. 이름이 아직 없는
    선수의 코드는 그대로. texts: 문자열 목록(None 허용) → 같은 길이의 새 목록."""
    texts = list(texts or [])
    texts = _refresh_family_codes_in_texts(texts, conn)
    codes = set()
    for t in texts:
        if t and "AI" in t:
            codes.update(_AI_CODE_IN_TEXT_RE.findall(t))
    if not codes:
        return texts
    from constants import ai_player_code, _AI_CODE_DIGITS
    id_by_code = {}
    for code in codes:
        n = 0
        for ch in code[2:]:
            n = n * 36 + _AI_CODE_DIGITS.index(ch)
        if ai_player_code(n) == code:          # 앞자리 0 변형 등 진짜 코드가 아닌 건 제외
            id_by_code[code] = n
    ids = sorted(set(id_by_code.values()))
    names = {}
    _own = conn is None
    conn = conn or get_conn()
    try:
        for k in range(0, len(ids), 500):
            chunk = ids[k:k + 500]
            for r in conn.execute(
                    f"SELECT player_id, custom_name FROM ai_player_custom_names "
                    f"WHERE player_id IN ({','.join('?' * len(chunk))})", chunk).fetchall():
                if (r[1] or "").strip():
                    names[r[0]] = r[1].strip()
    finally:
        if _own:
            conn.close()
    rep = {code: names[pid] for code, pid in id_by_code.items() if pid in names}
    if not rep:
        return texts
    return [(_AI_CODE_IN_TEXT_RE.sub(lambda m: rep.get(m.group(0), m.group(0)), t)
             if (t and "AI" in t) else t) for t in texts]


def family_default_name(player_id=None, manager_id=None, conn=None):
    """[2026-12-19 신설, 신민용 확정: "가족 이름은 FAMILY01 식으로"] 이 선수(또는 감독)가 플레이어 가문 사람이면
    가족 코드(FAMILY01 …)를, 아니면 None을 돌려준다 — 이름 칸을 비웠을 때 AI 코드·MG 코드 대신 이 이름으로
    되돌리는 데 쓴다. 가족 표가 없는 세이브·오류는 None(예전과 같은 동작)."""
    _own = conn is None
    conn = conn or get_conn()
    try:
        if player_id:
            r = conn.execute("SELECT id FROM family_members WHERE is_player=0 AND ai_player_id=? ORDER BY id LIMIT 1",
                             (int(player_id),)).fetchone()
        elif manager_id:
            r = conn.execute("SELECT id FROM family_members WHERE is_player=0 AND manager_id=? ORDER BY id LIMIT 1",
                             (int(manager_id),)).fetchone()
        else:
            r = None
        if not r:
            return None
        from family.core import family_code
        return family_code(int(r[0]), conn)
    except Exception:
        return None
    finally:
        if _own:
            conn.close()


def set_ai_player_custom_name(player_id: int, custom_name: str, conn=None):
    """[2026-08 신설, 신민용 요청] 사용자 지정 이름을 저장. 빈 문자열/
    공백만 있는 값이면 지정을 아예 지워서 원래 식별코드(AI+4자) 표시로
    되돌린다(별도의 "초기화" 버튼 없이 이름 칸을 비우면 바로 리셋되게).

    [2026-12-19] 플레이어 가문 사람이면 비웠을 때 AI 코드가 아니라 가족 코드(FAMILY01)로 되돌린다."""
    _own = conn is None
    conn = conn or get_conn()
    custom_name = (custom_name or "").strip() or (family_default_name(player_id=player_id, conn=conn) or "")
    if custom_name:
        conn.execute(
            """INSERT INTO ai_player_custom_names(player_id, custom_name) VALUES(?,?)
               ON CONFLICT(player_id) DO UPDATE SET custom_name=excluded.custom_name""",
            (player_id, custom_name))
    else:
        conn.execute("DELETE FROM ai_player_custom_names WHERE player_id=?", (player_id,))
    conn.commit()
    if _own:
        conn.close()


def get_manager_custom_names(manager_ids, conn=None) -> dict:
    """[2026-10 신설 — 감독 표시 ①단계] 감독 지정 이름 일괄 조회
    (get_ai_player_custom_names와 같은 규칙 — 없는 감독은 키 자체가 없다)."""
    ids = [i for i in (manager_ids or []) if i]
    if not ids:
        return {}
    _own = conn is None
    conn = conn or get_conn()
    try:
        ph = ",".join("?" * len(ids))
        rows = conn.execute(
            f"SELECT manager_id, custom_name FROM manager_custom_names "
            f"WHERE manager_id IN ({ph})", ids).fetchall()
        return {r[0]: r[1] for r in rows}
    except sqlite3.OperationalError:
        return {}
    finally:
        if _own:
            conn.close()


def get_manager_name_info(manager_ids, conn=None) -> dict:
    """[2026-10 신설 — 선출 감독 이름] 감독 이름 해석을 한 곳에서 —
    {manager_id: {"custom": 지은 이름 또는 "", "fallback": 지은 이름이 없을 때
    보일 코드, "player_id": 선수 출신이면 선수 id 아니면 None}}.

    · 비선출: custom = manager_custom_names, fallback = MG 코드(managers.name).
    · 선출(from_player_id): 선수 이름이 원본이다(신민용 확정) — custom =
      ai_player_custom_names, fallback = 선수 코드(AI…). manager_custom_names는
      보지 않는다(두 군데 저장하면 언젠가 어긋난다).
    표시 이름 = custom or fallback. 일괄 조회(IN 두 번)라 목록에서 써도 된다."""
    from constants import ai_manager_code, ai_player_code
    ids = [int(i) for i in (manager_ids or []) if i]
    if not ids:
        return {}
    _own = conn is None
    conn = conn or get_conn()
    try:
        out, xp = {}, {}
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            ph = ",".join("?" * len(chunk))
            try:
                rows = conn.execute(
                    f"SELECT id, name, from_player_id FROM managers WHERE id IN ({ph})",
                    chunk).fetchall()
            except sqlite3.OperationalError:
                return {}
            for r in rows:
                mid, pid = int(r[0]), r[2]
                if pid:
                    xp[mid] = int(pid)
                    out[mid] = {"custom": "", "fallback": ai_player_code(int(pid)),
                                "player_id": int(pid)}
                else:
                    out[mid] = {"custom": "", "fallback": r[1] or ai_manager_code(mid),
                                "player_id": None}
        plain = [m for m in out if m not in xp]
        for i in range(0, len(plain), 500):
            for mid, nm in get_manager_custom_names(plain[i:i + 500], conn).items():
                out[mid]["custom"] = nm or ""
        xp_items = list(xp.items())
        for i in range(0, len(xp_items), 500):
            chunk = xp_items[i:i + 500]
            pnames = get_ai_player_custom_names([pid for _m, pid in chunk], conn)
            for mid, pid in chunk:
                out[mid]["custom"] = pnames.get(pid) or ""
        return out
    finally:
        if _own:
            conn.close()


def get_manager_player_id(manager_id: int, conn=None):
    """선수 출신 감독이면 그 선수 id, 아니면 None."""
    _own = conn is None
    conn = conn or get_conn()
    try:
        r = conn.execute("SELECT from_player_id FROM managers WHERE id=?",
                         (manager_id,)).fetchone()
        return int(r[0]) if (r and r[0]) else None
    except sqlite3.OperationalError:
        return None
    finally:
        if _own:
            conn.close()


def get_player_manager_ids(player_ids, conn=None) -> dict:
    """[2026-10 선출 감독] 선수 id → 그 선수가 된 감독 id(감독이 된 선수만 키가
    있다). 선수 검색 목록·상세의 "감독 전향" 표시용 일괄 조회."""
    ids = [int(i) for i in (player_ids or []) if i and int(i) > 0]
    if not ids:
        return {}
    _own = conn is None
    conn = conn or get_conn()
    try:
        out = {}
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            ph = ",".join("?" * len(chunk))
            for r in conn.execute(
                    f"SELECT from_player_id, id FROM managers WHERE from_player_id IN ({ph})",
                    chunk):
                out[int(r[0])] = int(r[1])
        return out
    except sqlite3.OperationalError:
        return {}
    finally:
        if _own:
            conn.close()


def set_manager_custom_name(manager_id: int, custom_name: str, conn=None):
    """[2026-10 신설] 감독 지정 이름 저장 — 비우면 지정을 지워 MG 코드로
    되돌린다(set_ai_player_custom_name과 같은 동작).

    [2026-10 선출 감독] 선수 출신이면 선수 이름 표에 쓴다 — 감독 화면에서 바꿔도
    선수 검색·선수 시절 기록의 이름이 같이 바뀐다(비우면 선수 코드 AI…로)."""
    _pid = get_manager_player_id(manager_id, conn)
    if _pid:
        set_ai_player_custom_name(_pid, custom_name, conn)
        return
    _own = conn is None
    conn = conn or get_conn()
    # [2026-12-19] 플레이어 가문 사람(비선출 지도자)이면 비웠을 때 MG 코드가 아니라 가족 코드(FAMILY01)로
    custom_name = (custom_name or "").strip() or (family_default_name(manager_id=manager_id, conn=conn) or "")
    if custom_name:
        conn.execute(
            """INSERT INTO manager_custom_names(manager_id, custom_name) VALUES(?,?)
               ON CONFLICT(manager_id) DO UPDATE SET custom_name=excluded.custom_name""",
            (manager_id, custom_name))
    else:
        conn.execute("DELETE FROM manager_custom_names WHERE manager_id=?", (manager_id,))
    conn.commit()
    if _own:
        conn.close()


def is_current_national_manager(manager_id: int, conn=None) -> bool:
    """[2026-10 신설] 지금 대표팀을 맡고 있는 감독인가 — 국적 변경 잠금 기준
    (신민용 확정: "현직 대표팀 감독이면 국적 변경 불가"). 선수의 "국대 출전
    기록이 있으면 국적 변경 불가"(get_ai_player_intl_caps)와 같은 취지."""
    _own = conn is None
    conn = conn or get_conn()
    try:
        row = conn.execute(
            "SELECT 1 FROM national_team_managers WHERE manager_id=? AND end_year IS NULL "
            "LIMIT 1", (manager_id,)).fetchone()
        return row is not None
    except sqlite3.OperationalError:
        return False
    finally:
        if _own:
            conn.close()


def set_manager_nationality(manager_id: int, nationality: str, conn=None) -> bool:
    """[2026-10 신설 — 감독 표시 ①단계] 감독 국적 직접 지정. 선수
    (set_ai_player_nationality)와 같은 원칙: countries에 실제 있는 국가명만
    허용하고, 현직 대표팀 감독이면 거부한다(UI가 먼저 막지만 다른 경로가
    생겨도 뚫리지 않게 여기서도). 쉬움 난이도 게이트는 호출부 책임.
    바뀌면 True."""
    _own = conn is None
    conn = conn or get_conn()
    try:
        if not conn.execute("SELECT 1 FROM managers WHERE id=?", (manager_id,)).fetchone():
            return False
        if not conn.execute("SELECT 1 FROM countries WHERE name=?", (nationality,)).fetchone():
            return False
        if is_current_national_manager(manager_id, conn):
            return False
        # [2026-10 선출 감독] 선수 출신은 선수 규칙을 그대로 따른다(신민용 확정) —
        # 국가대표로 출전한 적이 있으면 변경 불가. 바꾸면 선수 기록의 국적도 같이
        # (같은 사람이라 감독 국적과 선수 국적이 갈리면 안 된다).
        _pid = get_manager_player_id(manager_id, conn)
        if _pid and get_ai_player_intl_caps(_pid, conn):
            return False
        conn.execute("UPDATE managers SET nationality=? WHERE id=?", (nationality, manager_id))
        if _pid:
            conn.execute("UPDATE ai_players_retired SET nationality=? WHERE id=?",
                         (nationality, _pid))
        conn.commit()
        return True
    finally:
        if _own:
            conn.close()


def get_ai_player_intl_caps(player_id: int, conn=None) -> dict:
    """[2026-10 신설, 신민용 확정: "국대를 나가면 국적 변경 불가, 안 나갔으면
    변경 가능"] 이 AI 선수가 국가대표로 실제 출전한 기록 — {국가명: 출전 수}.
    intl_squad.appearances(선발·교체 출전 모두 bump_intl_squad_appearances가
    올림)가 1 이상인 대회만 센다. 명단에만 들었다가 한 경기도 안 뛴 대회는
    포함하지 않는다(실제 축구의 "공식 경기 출전 시 대표팀 귀속"과 같은
    기준). 출전 기록이 있는 행은 명단 정리(get_or_create_intl_squad의
    appearances=0 행 DELETE) 대상도 아니라 시즌이 지나도 그대로 남는다.
    내 선수(my_player)는 intl_squad에 안 들어가므로 해당 없음(국적 편집
    자체가 AI 선수 전용)."""
    _own = conn is None
    conn = conn or get_conn()
    try:
        from competition.olympics import olympic_tournament_ids as _oly_tids
        _oly = _oly_tids(conn)   # [2026-10] 올림픽 대회가 없으면 예전 문장 그대로
        rows = conn.execute(
            ("SELECT country, SUM(appearances) FROM intl_squad "
            "WHERE player_id=? AND appearances>0 GROUP BY country" if not _oly else
            "SELECT country, SUM(appearances) FROM intl_squad WHERE player_id=? AND appearances>0 "
            f"AND tournament_id NOT IN ({','.join(str(int(i)) for i in sorted(_oly))}) GROUP BY country"
            ), (player_id,)).fetchall()
        return {r[0]: int(r[1] or 0) for r in rows if r[0]}
    finally:
        if _own:
            conn.close()


def set_ai_player_nationality(player_id: int, nationality: str, conn=None) -> bool:
    """[2026-09 신설, 신민용 요청: "국적도 내가 입력하면 변하게"] 이름/OVR
    편집과 같은 방식(쉬움 난이도 전용 조작, UI 쪽 게이트는 호출부 책임)으로
    AI 선수의 국적을 직접 지정한다. ai_players.nationality는 국가명 그대로
    담는 평문 텍스트 컬럼이라(countries.name과 LEFT JOIN으로 국기 등을
    붙여 표시 — get_ai_player_detail 등 참고), 임의 문자열이 그대로
    들어가면 화면상 국기가 안 붙거나 존재하지 않는 나라가 될 수 있다 —
    countries 테이블에 실제 존재하는 이름인지 검증한 뒤에만 반영한다.
    선수가 없거나 국가명이 유효하지 않으면 아무것도 바꾸지 않고 False.
    [2026-12-18 신민용 요청: "은퇴해도 국대를 나간 게 아니면 국적 변경 가능하게"] 은퇴 선수(ai_players_retired)도
    된다 — 조건은 국가대표 출전 기록 없음 하나(병역 조건은 이미 끝난 일이라 보지 않는다). 은퇴 후 감독·코치가 된
    선수면 감독 국적도 같이 바꾸고(set_manager_nationality와 같은 원칙), 현직 대표팀 감독이면 그쪽 규칙대로 거부.

    [2026-09 수정, 위 true_nationality 컬럼 주석 참고] 이건 클럽 쿼터
    전환(_enforce_foreign_quota_worldwide 등)과 달리 사용자가 그 선수의
    진짜 정체성을 직접 다시 지정하는 행위이므로, nationality와
    true_nationality를 함께 갱신한다 — 이렇게 편집한 선수는 곧바로 그
    나라 대표팀 자격도 갖게 된다(클럽 쿼터용 임시 전환과 달리 의도된
    변경)."""
    _own = conn is None
    conn = conn or get_conn()
    try:
        row = conn.execute("SELECT id FROM ai_players WHERE id=?", (player_id,)).fetchone()
        retired = row is None and conn.execute("SELECT 1 FROM ai_players_retired WHERE id=?",
                                               (player_id,)).fetchone() is not None
        if not row and not retired:
            return False
        valid = conn.execute("SELECT 1 FROM countries WHERE name=?", (nationality,)).fetchone()
        if not valid:
            return False
        # [2026-10 신설] 국가대표 출전 기록이 있으면 국적 변경 불가 — 위
        # get_ai_player_intl_caps 참고. UI(open_nationality_edit_dialog)가
        # 먼저 막고 안내하지만, 다른 호출 경로가 생겨도 뚫리지 않게 여기서도 막는다.
        if get_ai_player_intl_caps(player_id, conn):
            return False
        if retired:
            _mgr = get_player_manager_ids([player_id], conn).get(player_id)
            if _mgr:
                return set_manager_nationality(_mgr, nationality, conn)   # 선수 기록 국적도 같이 바꾼다
            conn.execute("UPDATE ai_players_retired SET nationality=? WHERE id=?", (nationality, player_id))
            conn.commit()
            return True
        # [2026-10 병역 시스템, 신민용 확정] 한국→타국은 미필만 가능(복무중·군필·면제 불가),
        # 바꾸면 "미필 이탈" 표시를 남긴다. 타국→한국은 귀화가 아니라 "원래 한국인" 취급:
        # 30세 이하 미필, 31세 이상 군필 — 단 미필 이탈 표시가 있으면 미필(다음 새해 강제 입대).
        from constants import MILITARY_TARGET_NATIONALITY as _MK, MILITARY_FORCED_AGE as _MFA
        _m = conn.execute("SELECT nationality, age, military_status, military_left_unserved "
                          "FROM ai_players WHERE id=?", (player_id,)).fetchone()
        _mil_upd = None
        if _m and _m[0] == _MK and nationality != _MK:
            if (_m[2] or "") in ("serving", "served", "exempt"):
                return False
            _mil_upd = ("", 0, 1)
        elif _m and _m[0] != _MK and nationality == _MK:
            _left = _m[3] or 0
            _mil_upd = (("served" if (_m[1] or 0) >= _MFA and not _left else "unserved"), 0, _left)
        # [2026-09 수정, quota_local_country 컬럼 주석 참고] 사용자가 국적을
        # 직접 지정하면 예전 쿼터 등록 표시도 지운다 — 새 국적 기준으로
        # 다음 시즌 _enforce_foreign_quota_worldwide가 필요하면 다시 건다.
        if _mil_upd is not None:
            conn.execute("UPDATE ai_players SET military_status=?, military_enlist_age=?, "
                         "military_left_unserved=? WHERE id=?", (*_mil_upd, player_id))
        conn.execute("UPDATE ai_players SET nationality=?, true_nationality=?, quota_local_country='' WHERE id=?",
                     (nationality, nationality, player_id))
        conn.commit()
        return True
    finally:
        if _own:
            conn.close()


def calc_ovr(position, stats, cap=100):
    """[2026-08 버그수정, 신민용 리포트: "신 등급을 100~105로 늘렸는데
    화면엔 여전히 100으로 뜬다"] TALENT_TIERS["god"]의 cap_max를 105까지
    올렸어도, 정작 OVR을 실제로 계산/저장하는 이 함수 자체가 항상
    min(100, ...)로 고정 클램프하고 있어서 그 위 talent_cap 설정이
    통째로 무효화되고 있었다. cap 파라미터를 받아 호출부(신 등급이면
    개인별 talent_cap을, 그 외/AI는 기존과 동일하게 100을 넘김)에서
    실제 상한을 결정하게 바꾼다 — 기본값 100이라 cap을 안 넘기는
    기존 모든 호출(AI 5.9만 명 포함)은 완전히 동일하게 동작한다."""
    items = _WEIGHT_ITEMS.get(position, _WEIGHT_ITEMS["CM"])
    wsum = _WEIGHT_SUMS.get(position, _WEIGHT_SUMS["CM"])
    g = stats.get
    total = 0
    for s, wt in items:
        total += g(s, 40) * wt
    total /= wsum
    return min(cap, max(1, int(round(total))))


def calc_ovr_from_list(position, vals, cap=100):
    """calc_ovr과 완전히 동일한 공식/결과를, dict 대신 ALL_STATS 순서의
    리스트(vals)를 직접 받아 계산한다 (dict 생성/조회 비용 제거).
    vals는 반드시 ALL_STATS와 같은 순서·같은 길이여야 하며 값이 이미 채워져
    있어야 한다(=원래 calc_ovr의 stats.get(s,40) 기본값이 필요 없는 경우 전용).
    핫루프(ai_lifecycle의 5.9만 AI 선수 시즌 처리) 전용 내부 함수.
    cap: calc_ovr과 동일 — 기본 100, AI 선수는 그대로 두면 됨."""
    items = _WEIGHT_IDX_ITEMS.get(position, _WEIGHT_IDX_ITEMS["CM"])
    wsum = _WEIGHT_SUMS.get(position, _WEIGHT_SUMS["CM"])
    total = 0
    for idx, wt in items:
        total += vals[idx] * wt
    total /= wsum
    return min(cap, max(1, int(round(total))))


def get_league_avg_ovr(league_id, conn=None, exclude_team_id=None):
    """해당 리그 소속 ai_players 전체의 평균 OVR. 경기 데이터 무관, 명단 기준.
    exclude_team_id: 이 팀은 평균 계산에서 제외 (승강 직후 목표치 산정용)."""
    own = False
    if conn is None:
        conn = get_conn(); own = True
    try:
        if exclude_team_id:
            row = conn.execute(
                """SELECT AVG(ap.ovr) AS v FROM ai_players ap
                   JOIN teams t ON ap.team_id=t.id
                   WHERE t.league_id=? AND t.id!=?""",
                (league_id, exclude_team_id)).fetchone()
        else:
            row = conn.execute(
                """SELECT AVG(ap.ovr) AS v FROM ai_players ap
                   JOIN teams t ON ap.team_id=t.id WHERE t.league_id=?""",
                (league_id,)).fetchone()
        return float(row["v"]) if row and row["v"] is not None else None
    finally:
        if own:
            conn.close()


def get_league_strong_ovr(league_id, pct=0.75, conn=None, exclude_team_id=None):
    """리그 '상위권' 팀 평균 OVR 추정치.
    팀별 평균 OVR을 구해 정렬한 뒤, 상위 분위(pct)에 해당하는 값을 반환한다.
    exclude_team_id: 이 팀은 계산에서 제외 (강등팀 본인 제외용)."""
    own = False
    if conn is None:
        conn = get_conn(); own = True
    try:
        if exclude_team_id:
            rows = conn.execute(
                """SELECT t.id AS tid, AVG(ap.ovr) AS v FROM teams t
                   JOIN ai_players ap ON ap.team_id=t.id
                   WHERE t.league_id=? AND t.id!=?
                   GROUP BY t.id HAVING v IS NOT NULL""",
                (league_id, exclude_team_id)).fetchall()
        else:
            rows = conn.execute(
                """SELECT t.id AS tid, AVG(ap.ovr) AS v FROM teams t
                   JOIN ai_players ap ON ap.team_id=t.id
                   WHERE t.league_id=? GROUP BY t.id HAVING v IS NOT NULL""",
                (league_id,)).fetchall()
        vals = sorted(r["v"] for r in rows)
        if not vals:
            return None
        # pct 분위(상위권). 예: pct=0.75 → 상위 25% 지점 팀 평균.
        idx = min(len(vals) - 1, max(0, int(round((len(vals) - 1) * pct))))
        return float(vals[idx])
    finally:
        if own:
            conn.close()


def rescale_team_to_target_ovr(team_id, target_ovr, conn=None):
    """팀 소속 ai_players 전원의 능력치를 동일 델타로 평행이동시켜
    팀 평균 OVR을 target_ovr 부근으로 맞춘다.

    - 모든 스탯에 같은 정수 델타를 더하므로 선수 간 강약·개성(분포)은 유지된다.
    - 각 스탯은 1~99로 클램프, OVR은 calc_ovr로 재계산해 저장.
    - 승격: 2부 명단을 1부 평균까지 끌어올림. 강등: 새 리그 상위권으로 조정.
    - [중요] 대상은 ai_players 뿐. 플레이어 본인(my_player 테이블)은
      구조적으로 분리되어 있어 절대 변경되지 않는다(내 팀 승격 시 동료 AI만 강화).

    [2026-08 버그수정, 신민용 리포트: "선수 검색에서 나이 먹고 OVR이
    떨어져야 할 시점(피크 지난 노쇠기)인데 오히려 오르는 애들이 있다"]
    원인: 이 델타는 나이·노화와 완전히 무관하게 팀 전원에게 균일 적용돼서,
    ai_lifecycle._age_and_progress가 그 시즌 이미 노화로 스탯을 깎아둔
    노쇠기(피크 이후, ai_lifecycle._AI_PEAK_END=29 초과) 선수도 팀이
    승격하면(delta가 +) 그 하락분을 덮어쓰고 OVR이 올라가 버렸다.
    "젊은 선수는 팀 승격에 따라 올라가는 게 맞지만, 이미 하락 구간에
    들어선 선수는 올라가면 안 된다"(신민용 확정)에 따라, delta가 +일
    때만 노쇠기 선수를 이 리스케일에서 제외한다(스탯·OVR 그대로 유지).
    delta가 -(강등 등)일 때는 노쇠기도 기존처럼 그대로 다 받는다 — 이미
    하락 중인 선수가 팀 수준까지 더 떨어지는 것 자체는 자연스러우므로.

    [2026-09 재설계, 신민용 리포트: "강등/승격당하면 선수 OVR이 9~12씩
    깎이는데 이건 너무 크다 — 현실적으로 팀 사정으로 선수 개인 실력이
    하루아침에 그렇게 안 변한다"] 예전엔 target_ovr(호출부가 percentile로
    계산한 "새 리그에서 이 팀이 착지할 지점")과 현재 팀 평균의 차이(gap)를
    그대로 델타로 썼다 — 그런데 이 gap은 등급/부수 조합에 따라 원래도
    10점 넘게 벌어질 수 있다(예: D등급은 tier1(53~63)/tier2(43~53)가
    이미 10점 차, 명문팀 강등 착지점(PRESTIGE_RELEGATION_LANDING_PCT
    최대 0.97=그 리그 최상위권)은 격차가 더 크다). 이제 한 번의 승격/
    강등 이벤트에서 실제로 적용하는 델타는 항상 작게(등급/부수 신인
    생성이 담당하는 "그 리그 평소 수준"과는 별개로) 캡을 씌운다 — gap이
    작으면(그 리그와 원래 수준 차이가 크지 않은 정상적인 1부수 이동)
    0~±2, gap이 5를 넘는 큰 폭의 리그 수준 변화면 ±1~±3로 캡한다(신민용
    확정 수치). 델타가 못 채운 나머지 격차는 인스턴트 스탯 조정이 아니라
    — 현실처럼 — 그 팀이 새 부수에 맞는 목표 OVR로 신인을 계속 뽑는
    ai_lifecycle._retire_and_replace(매 시즌 은퇴 교체가 이미 tier의
    get_ovr_range를 목표로 신인을 생성함)가 몇 시즌에 걸쳐 자연스럽게
    좁혀간다 — "승격팀이 신입답게 고전하다 자리를 잡는다"는 기존 설계
    의도와도 더 잘 맞는다.

    반환: (적용된 delta:int, before_avg:float, after_avg:float) — 변경 없으면 delta=0.

    [2026-10 신설, 신민용 확정 — 브레이크아웃 영구화와 같은 원칙] 승격(+델타)으로 실제
    OVR이 오른 선수는 potential_ovr = max(기존, 새 OVR). 예전엔 잠재력이 그대로라 승격
    선수가 잠재력보다 높은 OVR로 남았고(성장 단계 하락 버그 수정 후 5시즌 14,537명, 99.8%가
    승격팀 이력), 그 버그가 우연히 몇 시즌에 걸쳐 깎아 되돌리고 있었다. 강등(−델타)은
    잠재력을 건드리지 않는다. peak_ovr은 이번 수정 범위 밖(노화 영향) — 그대로.
    potential_ovr<=0(백필 전 구세이브)인 선수는 그대로 둔다(새 상한을 만들지 않음).
    """
    from ai_lifecycle import _AI_PEAK_END
    own = False
    if conn is None:
        conn = get_conn(); own = True
    try:
        rows = conn.execute(
            "SELECT * FROM ai_players WHERE team_id=?", (team_id,)).fetchall()
        if not rows:
            return (0, 0.0, 0.0)

        before_avg = sum(r["ovr"] for r in rows) / len(rows)
        gap = target_ovr - before_avg
        # [2026-09 재설계] 위 docstring 참고 — gap을 그대로 델타로 쓰지
        # 않고 항상 작게 캡한다. gap 크기(그 리그와 원래 수준 차이)가
        # 클수록("큰 폭의 리그 수준 변화") 캡도 조금 더 크게(최대 ±3)
        # 허용하되, 어느 쪽이든 gap 자체를 그대로 반영하는 일은 없다.
        _RESCALE_BIG_GAP_THRESHOLD = 5
        _RESCALE_SMALL_CAP = 2
        _RESCALE_BIG_CAP = 3
        if gap == 0:
            return (0, before_avg, before_avg)
        _cap = _RESCALE_BIG_CAP if abs(gap) > _RESCALE_BIG_GAP_THRESHOLD else _RESCALE_SMALL_CAP
        _lo = 1 if abs(gap) > _RESCALE_BIG_GAP_THRESHOLD else 0
        _mag = random.randint(_lo, _cap)
        delta = _mag if gap > 0 else -_mag
        if delta == 0:
            return (0, before_avg, before_avg)

        # [최적화] 선수마다 개별 execute() 대신 executemany()로 일괄 UPDATE.
        # 승강 시즌 전환 시 이 함수가 팀 수십~수백 개에 대해 호출되므로
        # (팀당 25~30명) 개별 쿼리 누적 시 수천 건까지 늘어날 수 있었음.
        # 계산 로직과 결과값은 기존과 완전히 동일 — 배치 방식만 바뀜.
        update_rows = []
        ovr_sum = 0
        for r in rows:
            age = r["age"]
            # 위 docstring 참고 — delta가 +인데 노쇠기 선수면 이 선수만
            # 델타 0(변경 없음) 처리하고, 그 외(delta가 - 이거나 아직
            # 노쇠기가 아님)엔 팀 델타를 그대로 적용.
            # [2026-09 버그수정, 신민용 리포트: "OVR을 100으로 편집한
            # 선수가 22~23세부터 서서히 줄어든다"] rescale_ai_player_
            # to_target_ovr(user_initiated=True)로 사용자가 직접 맞춘
            # 선수(ovr_user_locked=1)는 이 승격/강등 리스케일에서 통째로
            # 제외한다 — 다른 자동 조정 경로(_apply_intl_breakout,
            # ai_lifecycle의 growth_mask/peak_mask)는 이미 이 플래그를
            # 보고 있는데, 팀 단위 리스케일만 빠져 있었다. 방향(+/-)
            # 무관하게 항상 제외 — "사용자가 명시적으로 맞춘 값을
            # 시스템이 조용히 되돌리면 안 된다"는 원칙 그대로.
            player_delta = 0 if (r["ovr_user_locked"]
                                  or (delta > 0 and age is not None and age > _AI_PEAK_END)) else delta
            if player_delta == 0:
                ovr_sum += r["ovr"]
                continue
            new_stats = {}
            for s in ALL_STATS:
                new_stats[s] = min(99, max(1, int(r[s]) + player_delta))
            new_ovr = calc_ovr(r["position"], new_stats)
            ovr_sum += new_ovr
            update_rows.append((
                new_stats["stamina"], new_stats["speed"], new_stats["jump"],
                new_stats["strength"], new_stats["shooting"], new_stats["passing"],
                new_stats["dribbling"], new_stats["tackling"], new_stats["heading"],
                new_stats["positioning"], new_stats["setpiece"], new_stats["mental"],
                new_stats["confidence"], new_stats["leadership"],
                new_stats["concentration"], new_ovr,
                new_ovr if player_delta > 0 else 0, r["id"]))   # [2026-10] 승격분 잠재력 반영(아래 UPDATE 주석)

        if update_rows:
            conn.executemany(
                """UPDATE ai_players SET
                   stamina=?,speed=?,jump=?,strength=?,shooting=?,passing=?,
                   dribbling=?,tackling=?,heading=?,positioning=?,setpiece=?,
                   mental=?,confidence=?,leadership=?,concentration=?,ovr=?,
                   potential_ovr=CASE WHEN COALESCE(potential_ovr,0)>0
                                      THEN MAX(potential_ovr, ?) ELSE potential_ovr END
                   WHERE id=?""", update_rows)
        if own:
            conn.commit()

        # [최적화] 방금 계산해 저장한 new_ovr 합계(노쇠기 제외분은 원래
        # ovr을 그대로 더함)로 after_avg를 바로 구해 추가 SELECT(AVG)
        # 왕복을 없앰. DB에 저장된 값과 동일하므로 결과는 같음.
        after_avg = ovr_sum / len(rows)
        return (delta, before_avg, after_avg)
    finally:
        if own:
            conn.close()


def _stats_for_target_ovr(position, base_stats, target_ovr, before_ovr, cap=100):
    """[2026-09 신설, 신민용 리포트: "쉬움 난이도에서 목표 OVR을 99로
    입력해도 98로 뜬다 — 스탯 중 하나가 더 높아져서 그런 것 같다"] 사용자
    추정이 정확했다 — calc_ovr은 포지션별 가중평균(WEIGHTS)인데,
    rescale_ai_player_to_target_ovr은 예전엔 delta=target_ovr-before_ovr을
    "15개 스탯 전부에 같은 델타"로 한 번만 적용하고 끝났다. 그런데 가중치가
    높은 스탯 중 하나라도 이미 상한(cap) 근처라 그 델타만큼 다 못 오르고
    클램프되면, 그 스탯만 델타를 덜 받고 나머지는 다 받아서 가중평균이
    의도한 target보다 낮게(반대 방향이면 높게) 나온다 — 선수마다 스탯
    분포가 달라 어느 스탯이 먼저 클램프에 걸리는지도 다 다르므로, 고정
    보정치가 아니라 실제로 "target에 도달할 때까지" 델타를 한 칸씩
    밀며 재계산해야 한다.

    "15개 스탯 전부에 같은 델타"(그 선수만의 강약 분포 유지, 전부를
    target에 맞춰 똑같이 만드는 게 아님 — 도크스트링 상단 설명대로)라는
    설계 자체는 그대로 두고, 그 델타 값만 목표에 실제로 도달할 때까지
    탐색한다. calc_ovr은 델타가 target 방향으로 커질수록 단조 비감소(그
    반대 방향이면 단조 비증가)이므로 한 칸씩 미는 탐색으로 항상 수렴한다
    — 클램프 때문에 스탯 자체가 더는 안 변하는 지점에 닿으면(=그 이상은
    이 선수의 현재 스탯 분포로는 물리적으로 도달 불가능한 target) 그
    자리에서 멈춘다(가장 가까운 값으로 확정, 무한루프 방지).

    반환: (delta, new_stats(dict, ALL_STATS 전부), new_ovr).
    """
    direction = 1 if target_ovr >= before_ovr else -1
    delta = target_ovr - before_ovr
    prev_stats = None
    stats = {}
    cur = before_ovr
    for _ in range(cap * 2):  # 스탯 범위(1~cap) 안에서 항상 수렴 — 넉넉한 상한
        stats = {s: min(cap, max(1, base_stats[s] + delta)) for s in ALL_STATS}
        cur = calc_ovr(position, stats)
        if cur == target_ovr:
            break
        if stats == prev_stats:
            # 델타를 더 밀어도 클램프 때문에 스탯 자체가 더 안 바뀜
            # — 도달 불가능한 target. 지금까지 중 가장 가까운 값으로 확정.
            break
        prev_stats = stats
        if direction == 1 and cur < target_ovr:
            delta += 1
        elif direction == -1 and cur > target_ovr:
            delta -= 1
        else:
            break
    return delta, stats, cur


def rescale_ai_player_to_target_ovr(player_id, target_ovr, conn=None, user_initiated=False):
    """[2026-08 신설, 신민용 요청: "쉬움 난이도에서 상대팀이든 우리팀이든
    나만 빼고 선수들의 한계 스탯(OVR)을 조정할 수 있게, OVR을 올리면
    현재 스탯도 그에 맞춰 조정되게(플레이어가 OVR100과 70일 때 스탯이
    다른 것처럼)"] rescale_team_to_target_ovr()의 개인용 버전 — 팀 전체가
    아니라 선수 한 명만 대상으로 완전히 같은 델타 평행이동 방식을 쓴다.

    - 15개 스탯 전부에 같은 정수 델타를 더하므로(모자란 스탯 몰아주기가
      아니라 전체 평행이동) 그 선수 고유의 강약 분포(개성)는 그대로
      유지된 채 전체적으로만 오르내린다 — target_ovr가 100이든 70이든
      "그 선수다움"은 유지하되 수준만 달라지는 게 목표.
    - 각 스탯은 1~100으로 클램프(2026-09까지는 99였음 — calc_ovr 기본
      상한 100과 안 맞아 100을 목표로 잡을 방법 자체가 없었다), OVR은
      calc_ovr로 재계산해 저장. 클램프에 걸려 단순 델타로는 target에
      못 미칠 수 있어(_stats_for_target_ovr 참고) 델타 자체를 target에
      실제로 도달할 때까지 탐색한다.
    - 팀 버전과 달리 노쇠기(피크 이후) 제외 로직은 없다 — 이건 시즌
      자동 진행 중의 자연스러운 리스케일이 아니라, 쉬움 난이도에서
      사용자가 직접 그 선수의 OVR을 바꾸겠다고 명시적으로 누른 조작이라
      나이와 무관하게 그대로 반영한다.

    [2026-09 신설, 신민용 리포트: "OVR 한도에 사용자가 변경한 경우는
    예외처리 했나?"] user_initiated=True로 부르면(ui/formation_widget.py.
    open_ovr_edit_dialog — "쉬움 난이도" 편집창의 유일한 호출부만 이렇게
    부른다) ai_players.ovr_user_locked를 1로 찍는다. database.
    _apply_intl_breakout(등급별 확률로 자동 승격)와 ai_lifecycle.
    _enforce_intl_breakout_caps(등급별 상한 초과 시 자동 하향)는 둘 다
    이 값이 1인 선수를 건드리지 않는다 — 사용자가 명시적으로 맞춘 값을
    시스템이 조용히 되돌리면 안 되므로. 그 외 자동 호출부(승격/강등
    리스케일 등)는 이 인자를 안 넘기므로(기본값 False) 기존과 완전히
    동일하게 동작 — 락은 오직 이 사용자 편집 경로에서만 걸린다.

    [2026-09 버그수정, 신민용 리포트: "OVR을 100으로 편집했더니 수치가
    서서히 내려가더라"] 1차 수정: ai_lifecycle._age_and_progress가
    ovr_user_locked를 전혀 안 봐서, 노화기(30세+) 선수는 편집 전의 낮은
    peak_ovr(전성기 기준점) 대비 목표로 계속 깎여 되돌아갔다 — 이 함수를
    성장/피크/노화 세 단계에서 제외해 편집값을 완전히 얼려두는 방식으로
    1차 수정.

    [2026-09 버그수정 2차, 신민용 리포트: "35살에 100을 입력하면 100이
    아니라, 100을 찍은 선수가 나이에 맞게 노화된 OVR 수치로 자동저장
    되는게 맞지 않나? 18살에 100이면 100으로 입력되는게 맞지만, 노화가
    시작될 때부터는[다르다]"] 정확한 지적 — "완전히 얼려두기"(1차 수정)
    자체가 틀렸다. 이 입력값은 "지금 당장의 현재 스탯"이 아니라 그
    선수의 "한계"(=peak_ovr, 전성기 기준점)로 다뤄야 한다:
    - 아직 노화 전(29세 이하)인 선수는 peak==현재라 입력값이 그대로
      현재 OVR이 된다(기존과 동일 — 그 뒤 이 선수가 나중에 30세가 되면
      ai_lifecycle._age_and_progress의 "노화 첫 진입 시 현재값을 peak로
      확정"하는 기존 로직이 그 시점 현재값을 그대로 peak로 잡아준다.
      단, 그 사이(성장기/피크기)에 편집값이 깎이면 안 되므로 ai_lifecycle.
      _age_and_progress의 growth_mask/peak_mask는 여전히 ovr_user_locked=1인
      선수를 제외한다).
    - 이미 노화기(30세+)에 들어간 선수는 입력값을 peak_ovr로 저장하고,
      ai_lifecycle._aging_target_ovr(시즌 전환 엔진이 매 시즌 쓰는 것과
      완전히 동일한 공식)로 "그 나이 기준 지금 값"을 즉석 계산해 그
      값을 실제 현재 스탯/OVR로 반영한다(=반환되는 after_ovr도 입력한
      숫자가 아니라 이 계산값). aging_mask는 더 이상 ovr_user_locked를
      제외하지 않는다 — 이렇게 저장해둔 peak_ovr을 기준으로 다음
      시즌부터도 계속 정상적으로(나이가 들수록 더) 깎여나가는 게 이제
      의도된 동작이다(더는 "얼려두기"가 아니다).

    반환: (적용된 delta:int, before_ovr:int, after_ovr:int) — 노화기
    선수는 after_ovr이 입력한 target_ovr과 다를 수 있음(위 참고).
    선수가 없으면 (0, 0, 0)."""
    own = False
    if conn is None:
        conn = get_conn(); own = True
    try:
        row = conn.execute(
            "SELECT * FROM ai_players WHERE id=?", (player_id,)).fetchone()
        if not row:
            return (0, 0, 0)

        before_ovr = row["ovr"]
        # [2026-09 버그수정] 99 상한은 calc_ovr의 기본 상한(cap=100)보다
        # 낮아서 애초에 100을 목표로 잡을 방법이 없었다 — 100까지 허용.
        target_ovr = min(100, max(1, int(round(target_ovr))))

        # [2026-09 버그수정 2차] 위 docstring 참고 — 이미 노화기(30세+)인
        # 선수는 입력값을 peak_ovr로 저장하고, 실제로 반영할 현재 OVR은
        # 그 peak 기준 "지금 나이 값"으로 다시 계산한다.
        new_peak_ovr = None
        _effective_target = target_ovr
        _age = row["age"]
        from ai_lifecycle import _AI_PEAK_END
        if _age is not None and _age > _AI_PEAK_END:
            from ai_lifecycle import _aging_target_ovr
            new_peak_ovr = target_ovr
            _effective_target = _aging_target_ovr(target_ovr, _age, player_id)

        # [2026-09 신설, 신민용 리포트: "OVR 재능 높은 애들이 쉽게 해외로
        # 못 간다 — 내가 입력한 한계치랑 선수 실제 한계치랑 달라서 충돌나는
        # 것 같다. 18살 애 OVR을 100으로 올리면 한계 OVR도 100이 되어야
        # 하는데 22~23세부터 서서히 줄어든다"] 이 함수는 원래 ovr·스탯·
        # (노화기면) peak_ovr만 갱신하고, ai_lifecycle이 "이 선수가 어디까지
        # 클 수 있는가"의 진짜 기준으로 쓰는 potential_ovr(개인별 전성기
        # 도달 가능 상한 — database.roll_potential_ovr 정의부 참고)은 전혀
        # 안 건드렸다. 그 결과 (1) 해외 진출/발굴 스카우팅
        # (ai_lifecycle._scout_and_promote_talent류, potential_ovr 기준으로
        # "재목"을 판정)이 여전히 편집 전의 낮은 potential_ovr을 보고
        # 이 선수를 재능 있다고 인식하지 못했고, (2) 성장기(25세 이하)
        # 터치풀 계산의 상한(cap_by_row = min(team_cap, potential_ovr))도
        # 낮은 값에 눌려 있었다. 이제 "입력값이 기존 potential_ovr보다
        # 낮으면 그대로 두고, 높으면 입력값으로 끌어올린다"(신민용 확정
        # 규칙)를 적용 — potential_ovr을 낮추는 일은 절대 없다.
        new_potential_ovr = None
        _old_potential = row["potential_ovr"] if "potential_ovr" in row.keys() else 0
        if user_initiated and target_ovr > (_old_potential or 0):
            new_potential_ovr = target_ovr

        if _effective_target == before_ovr:
            if user_initiated:
                # [2026-10] 편집 전 OVR — 처음 편집일 때만(옛 ovr_user_locked=0 기준, UPDATE 우변은
                # 갱신 전 값을 본다) 저장, 이미 잠긴 선수는 그대로 둔다.
                _set_sql = ("edited_original_ovr=CASE WHEN COALESCE(ovr_user_locked,0)=0 "
                            "THEN ? ELSE edited_original_ovr END, ovr_user_locked=1")
                _params = [before_ovr]
                if new_peak_ovr is not None:
                    _set_sql += ", peak_ovr=?"
                    _params.append(new_peak_ovr)
                if new_potential_ovr is not None:
                    _set_sql += ", potential_ovr=?"
                    _params.append(new_potential_ovr)
                _params.append(player_id)
                conn.execute(f"UPDATE ai_players SET {_set_sql} WHERE id=?", _params)
                if own:
                    conn.commit()
            return (0, before_ovr, before_ovr)

        # [2026-09 버그수정, 신민용 리포트: "목표 OVR을 99로 입력해도 98로
        # 뜬다"] _stats_for_target_ovr 참고 — 단순 델타 1회 적용 대신
        # 실제로 target에 도달할 때까지 델타를 탐색한다. 스탯 상한도
        # calc_ovr과 맞춰 100까지 허용(기존 99).
        base_stats = {s: int(row[s]) for s in ALL_STATS}
        delta, new_stats, new_ovr = _stats_for_target_ovr(
            row["position"], base_stats, _effective_target, before_ovr, cap=100)

        # [2026-10] 편집 전 OVR 저장 — 위 동일 분기 주석 참고(처음 편집일 때만).
        _lock_sql = (", edited_original_ovr=CASE WHEN COALESCE(ovr_user_locked,0)=0 "
                     "THEN ? ELSE edited_original_ovr END, ovr_user_locked=1") if user_initiated else ""
        _lock_params = (before_ovr,) if user_initiated else ()
        _peak_sql = ", peak_ovr=?" if new_peak_ovr is not None else ""
        _peak_params = (new_peak_ovr,) if new_peak_ovr is not None else ()
        _potential_sql = ", potential_ovr=?" if new_potential_ovr is not None else ""
        _potential_params = (new_potential_ovr,) if new_potential_ovr is not None else ()
        # [2026-12 신설] 바뀌기 직전 선수 행을 남긴다(league_live 소급 기록의 경기 당시 능력치 복원용 — 기록만, 난수 없음)
        try:
            from competition import league_live as _ll_log
            _ll_log.stat_change_log(conn, player_id)
        except Exception:
            pass
        conn.execute(
            f"""UPDATE ai_players SET
               stamina=?,speed=?,jump=?,strength=?,shooting=?,passing=?,
               dribbling=?,tackling=?,heading=?,positioning=?,setpiece=?,
               mental=?,confidence=?,leadership=?,concentration=?,ovr=?{_lock_sql}{_peak_sql}{_potential_sql}
               WHERE id=?""",
            (new_stats["stamina"], new_stats["speed"], new_stats["jump"],
             new_stats["strength"], new_stats["shooting"], new_stats["passing"],
             new_stats["dribbling"], new_stats["tackling"], new_stats["heading"],
             new_stats["positioning"], new_stats["setpiece"], new_stats["mental"],
             new_stats["confidence"], new_stats["leadership"],
             new_stats["concentration"], new_ovr) + _lock_params + _peak_params + _potential_params + (player_id,))
        if user_initiated:
            _refresh_stat_snapshot_now(conn, player_id)
        if own:
            conn.commit()
        return (delta, before_ovr, new_ovr)
    finally:
        if own:
            conn.close()


def _refresh_stat_snapshot_now(conn, player_id):
    """[2026-12-18 신민용 리포트: "2000년 1주차에 OVR을 바꿨는데 게임 모드엔 2001·2002년부터 적용되는 것 같다"]
    게임 모드가 읽는 그 해 능력치 기록(hist.team_season_player_stats)은 시즌 시작·43주차·오프시즌에만 다시 찍혀서,
    시즌 중에 직접 바꾼 OVR은 그해 43주차가 지나야 반영됐다. 사용자가 직접 바꿀 때만, 올해 행이 이미 있으면 지금 값으로
    바로 바꾼다(게임 로직은 이 표를 읽지 않는다 — 기록·게임 모드 표시 전용). 실패해도 OVR 변경 자체는 그대로."""
    try:
        yr = conn.execute("SELECT current_year FROM season_state LIMIT 1").fetchone()
        if not yr:
            return
        history_drain()
        if not conn.execute("SELECT 1 FROM hist.team_season_player_stats WHERE year=? AND player_id=?",
                            (yr[0], player_id)).fetchone():
            return
        from ai_lifecycle import _STAT_SNAP_SQL
        r = conn.execute(f"SELECT {_STAT_SNAP_SQL} FROM ai_players WHERE id=?", (player_id,)).fetchone()
        if r:
            history_enqueue("team_season_player_stats", [(yr[0], player_id, r[0])])
    except Exception as _e:
        print(f"[게임 모드] 그 해 능력치 기록 갱신 실패(건너뜀): {_e}", flush=True)


def rescale_teams_to_target_ovr_batch(jobs, conn=None):
    """rescale_team_to_target_ovr을 여러 팀에 대해 한 번에 처리하는 배치 버전.
    [2026-12-22] 승강 PO 경로는 conn에 생 연결을 넘긴다(래퍼의 쓰기 감시를 안 거친다) — 아래에서 _aip_bump()를 직접 부른다.

    [최적화 배경] 승강제 시즌 전환 시 이동한 팀 수만큼(리그 수가 많은 세이브에선
    실측 1,000팀 이상) rescale_team_to_target_ovr이 팀마다 개별
    "SELECT * FROM ai_players WHERE team_id=?"를 날렸다 — 계산 자체는 가볍지만
    쿼리 왕복 횟수가 팀 수만큼 쌓여 시즌 전환 지연의 한 축이었다(실측 약 0.4초/
    1,308팀). 이 함수는 대상 팀 전체를 "team_id IN (...)" 단 1회 SELECT로 읽어
    파이썬에서 팀별로 묶은 뒤, 계산은 원본과 완전히 동일한 로직으로 수행하고
    UPDATE도 전체를 단 1회 executemany로 모아 실행한다 — 결과값·판정 로직은
    rescale_team_to_target_ovr과 100% 동일, 쿼리 횟수만 팀 수 → 1회로 감소.

    jobs: [(team_id, target_ovr), ...]
    반환: {team_id: (delta, before_avg, after_avg)} — 팀에 선수가 없으면 항목 생략.

    [2026-08 버그수정] rescale_team_to_target_ovr과 동일 — delta가 +
    (승격 등)일 때 노쇠기(ai_lifecycle._AI_PEAK_END 초과) 선수는 이
    리스케일에서 제외해 "나이 먹고 OVR이 오히려 오르는" 왜곡을 막는다.
    delta가 -(강등 등)면 노쇠기도 기존처럼 그대로 다 받는다.

    [2026-09 재설계] rescale_team_to_target_ovr과 동일 — delta를 gap
    그대로 쓰지 않고 작게 캡한다(그 함수 docstring 참고).

    [2026-10] rescale_team_to_target_ovr과 동일 — 승격(+델타)으로 오른 선수는
    potential_ovr = max(기존, 새 OVR). peak_ovr은 건드리지 않는다(그 함수 docstring 참고).
    """
    _aip_bump()
    if not jobs:
        return {}
    from ai_lifecycle import _AI_PEAK_END
    own = False
    if conn is None:
        conn = get_conn(); own = True
    try:
        team_ids = [tid for tid, _ in jobs]
        placeholders = ",".join("?" * len(team_ids))
        rows = conn.execute(
            f"SELECT * FROM ai_players WHERE team_id IN ({placeholders})",
            team_ids).fetchall()

        by_team: dict = {}
        for r in rows:
            by_team.setdefault(r["team_id"], []).append(r)

        results: dict = {}
        update_rows = []   # 전체 팀 통합 executemany용
        for team_id, target_ovr in jobs:
            team_rows = by_team.get(team_id)
            if not team_rows:
                continue

            before_avg = sum(r["ovr"] for r in team_rows) / len(team_rows)
            gap = target_ovr - before_avg
            # [2026-09 재설계] rescale_team_to_target_ovr과 완전히 동일한
            # 로직(그 함수 docstring 참고) — gap을 그대로 델타로 쓰지 않고
            # 항상 작게 캡한다("승격/강등으로 선수 개인 실력이 하루아침에
            # 9~12점씩 안 변한다", 신민용 확정).
            _RESCALE_BIG_GAP_THRESHOLD = 5
            _RESCALE_SMALL_CAP = 2
            _RESCALE_BIG_CAP = 3
            if gap == 0:
                results[team_id] = (0, before_avg, before_avg)
                continue
            _cap = _RESCALE_BIG_CAP if abs(gap) > _RESCALE_BIG_GAP_THRESHOLD else _RESCALE_SMALL_CAP
            _lo = 1 if abs(gap) > _RESCALE_BIG_GAP_THRESHOLD else 0
            _mag = random.randint(_lo, _cap)
            delta = _mag if gap > 0 else -_mag
            if delta == 0:
                results[team_id] = (0, before_avg, before_avg)
                continue

            ovr_sum = 0
            for r in team_rows:
                age = r["age"]
                # [2026-09 버그수정] rescale_team_to_target_ovr과 동일한
                # 이유로 ovr_user_locked=1(사용자가 직접 맞춘 선수)은
                # 방향 무관하게 이 배치 리스케일에서도 제외한다.
                player_delta = 0 if (r["ovr_user_locked"]
                                      or (delta > 0 and age is not None and age > _AI_PEAK_END)) else delta
                if player_delta == 0:
                    ovr_sum += r["ovr"]
                    continue
                new_stats = {}
                for s in ALL_STATS:
                    new_stats[s] = min(99, max(1, int(r[s]) + player_delta))
                new_ovr = calc_ovr(r["position"], new_stats)
                ovr_sum += new_ovr
                update_rows.append((
                    new_stats["stamina"], new_stats["speed"], new_stats["jump"],
                    new_stats["strength"], new_stats["shooting"], new_stats["passing"],
                    new_stats["dribbling"], new_stats["tackling"], new_stats["heading"],
                    new_stats["positioning"], new_stats["setpiece"], new_stats["mental"],
                    new_stats["confidence"], new_stats["leadership"],
                    new_stats["concentration"], new_ovr,
                new_ovr if player_delta > 0 else 0, r["id"]))   # [2026-10] 승격분 잠재력 반영(아래 UPDATE 주석)
            after_avg = ovr_sum / len(team_rows)
            results[team_id] = (delta, before_avg, after_avg)

        if update_rows:
            conn.executemany(
                """UPDATE ai_players SET
                   stamina=?,speed=?,jump=?,strength=?,shooting=?,passing=?,
                   dribbling=?,tackling=?,heading=?,positioning=?,setpiece=?,
                   mental=?,confidence=?,leadership=?,concentration=?,ovr=?,
                   potential_ovr=CASE WHEN COALESCE(potential_ovr,0)>0
                                      THEN MAX(potential_ovr, ?) ELSE potential_ovr END
                   WHERE id=?""", update_rows)
        if own:
            conn.commit()
        return results
    finally:
        if own:
            conn.close()


def update_club_strength_after_season(season: int, year: int, conn=None):
    """[2026-08 신설, 신민용 확정: 동적 팀 강도] 방금 끝난 시즌의
    league_season_standings를 리그별로 순위 매겨, 그 결과로 teams.club_strength를
    갱신한다. 하드코딩 명문팀 리스트(prestige_clubs.py)와 달리 그 세이브
    안에서 실제로 잘한/못한 팀만 강해지거나 약해진다.

    - 리그마다 승점(승*3+무) → 득실차 순으로 순위를 매기고,
      club_strength_delta_for_rank(순위, 참가팀수)로 델타를 구한다.
    - 새 값 = 이전 값 * CLUB_STRENGTH_DECAY + 델타, [MIN,MAX] 클램프.
    - 리그 수가 많은 세이브(수백 개)를 고려해 SELECT 1회 + UPDATE 1회
      executemany로 처리한다(rescale_teams_to_target_ovr_batch와 동일 패턴).

    반환: 갱신된 team_id 수.
    """
    from constants import (club_strength_delta_for_rank, CLUB_STRENGTH_DECAY,
                            CLUB_STRENGTH_MIN, CLUB_STRENGTH_MAX)
    own = False
    if conn is None:
        conn = get_conn(); own = True
    try:
        rows = conn.execute(
            """SELECT team_id, league_id, wins, draws, losses,
                      goals_for, goals_against
               FROM league_season_standings WHERE season=? AND year=?""",
            (season, year)).fetchall()
        if not rows:
            return 0

        by_league: dict = {}
        for r in rows:
            by_league.setdefault(r["league_id"], []).append(r)

        team_ids = [r["team_id"] for r in rows]
        placeholders = ",".join("?" * len(team_ids))
        cur_rows = conn.execute(
            f"SELECT id, club_strength FROM teams WHERE id IN ({placeholders})",
            team_ids).fetchall()
        cur_strength = {r["id"]: (r["club_strength"] or 0.0) for r in cur_rows}

        update_rows = []
        for league_id, teams_in_league in by_league.items():
            n = len(teams_in_league)

            def _key(r):
                pts = r["wins"] * 3 + r["draws"]
                gd = r["goals_for"] - r["goals_against"]
                return (-pts, -gd)

            ranked = sorted(teams_in_league, key=_key)
            from competition.league_regions import champion_first as _lg_champ_first   # [2026-12-22 권역 리그]
            ranked = _lg_champ_first(league_id, ranked, lambda r: r["team_id"], season=season, conn=conn)
            for idx, r in enumerate(ranked, start=1):
                delta = club_strength_delta_for_rank(idx, n)
                old = cur_strength.get(r["team_id"], 0.0)
                new = old * CLUB_STRENGTH_DECAY + delta
                new = max(CLUB_STRENGTH_MIN, min(CLUB_STRENGTH_MAX, new))
                update_rows.append((new, r["team_id"]))

        if update_rows:
            conn.executemany(
                "UPDATE teams SET club_strength=? WHERE id=?", update_rows)
        if own:
            conn.commit()
        return len(update_rows)
    finally:
        if own:
            conn.close()


def seed_club_strength_from_prestige(conn=None):
    """[2026-08 신설] new_game 1회성 시딩 전용. 정적 명문팀 리스트
    (data/prestige_clubs.py)의 등급을 초기 club_strength 값으로 환산해
    깔아준다 — 이후로는 update_club_strength_after_season()이 실제 성적으로
    이 값을 계속 갱신하므로, 이 함수는 게임 시작 시 딱 한 번만 불러야 한다.
    (기존 세이브에 뒤늦게 적용해도 안전 — club_strength가 이미 0이 아닌
    팀은 실적으로 이미 갱신된 것이므로 덮어쓰지 않고 건너뛴다.)
    """
    from constants import CLUB_STRENGTH_SEED_BY_PRESTIGE_LEVEL
    from data.prestige_clubs import PRESTIGE_TEAMS
    own = False
    if conn is None:
        conn = get_conn(); own = True
    try:
        rows = conn.execute(
            """SELECT t.id AS id, t.name AS tname, t.club_strength AS cs,
                      cn.name AS cname
               FROM teams t JOIN leagues l ON t.league_id = l.id
               JOIN countries cn ON l.country_id = cn.id""").fetchall()
        update_rows = []
        for r in rows:
            if r["cs"]:   # 이미 0이 아니면(실적 반영 시작됨) 건드리지 않음
                continue
            country_map = PRESTIGE_TEAMS.get(r["cname"], {})
            level = None
            for lvl, names in country_map.items():
                if r["tname"] in names:
                    level = lvl
                    break
            if level is None:
                continue
            seed = CLUB_STRENGTH_SEED_BY_PRESTIGE_LEVEL.get(level)
            if seed:
                update_rows.append((seed, r["id"]))
        if update_rows:
            conn.executemany(
                "UPDATE teams SET club_strength=? WHERE id=?", update_rows)
        if own:
            conn.commit()
        return len(update_rows)
    finally:
        if own:
            conn.close()


# ─── 국가 데이터 (등급: 명시 지정표 우선, 없으면 fifa_rank 경계) ─────
from constants import country_grade_for as _country_grade_for


def _grade_from_rank(rank):
    # [2026-10 재조정] constants._grade_from_rank와 같은 경계(S≤9/A≤23/
    # B≤49/C≤80/D≤117/E≤158) — 국대 서열 재배열(data/countries.py)과 짝.
    if rank <= 9: return "S"
    if rank <= 23: return "A"
    if rank <= 49: return "B"
    if rank <= 80: return "C"
    if rank <= 117: return "D"
    if rank <= 158: return "E"
    return "F"


def _insert_countries(c):
    # [최적화] 국가 수만큼 개별 execute() → executemany() 1회. 신규 게임
    # 생성(1회성) 시 초기 로딩 시간을 줄여준다. 삽입 데이터·순서는 동일.
    rows = [(name, flag, cont, lang, rank, _country_grade_for(name, rank))
            for (name, flag, cont, lang, rank) in COUNTRY_DATA]
    c.executemany(
        "INSERT INTO countries(name,flag,continent,language,fifa_rank,grade) VALUES(?,?,?,?,?,?)",
        rows)
    # [2026-10 신설] 병역 시스템이 켜져 있으면 가상 국가 "군대"를 맨 마지막에
    # 추가한다 — 그래야 _insert_leagues_and_teams가 LEAGUE_DATA['군대']로
    # 군데스리가 리그·팀을 만들고, 실제 나라들의 id는 하나도 안 바뀐다.
    if military_enabled():
        c.execute(
            "INSERT INTO countries(name,flag,continent,language,fifa_rank,grade) VALUES(?,?,?,?,?,?)",
            _military_country_row())


def _military_country_row():
    from constants import (MILITARY_COUNTRY, MILITARY_COUNTRY_FLAG, MILITARY_COUNTRY_CONTINENT,
                           MILITARY_COUNTRY_LANGUAGE, MILITARY_COUNTRY_FIFA_RANK)
    return (MILITARY_COUNTRY, MILITARY_COUNTRY_FLAG, MILITARY_COUNTRY_CONTINENT,
            MILITARY_COUNTRY_LANGUAGE, MILITARY_COUNTRY_FIFA_RANK, "")


def _migrate_ensure_military_world():
    """[2026-10 신설, 병역 시스템] 기능이 켜졌는데 이미 시딩된 세이브(기존
    세이브, 또는 main.py 부트스트랩이 만든 game.db)에 "군대"가 없으면 국가·
    리그·팀을 덧붙인다. seed_initial_data()는 seeded 표시가 있으면 바로
    return하므로 기존 세이브는 이 경로로만 군데스리가가 생긴다. 멱등 —
    이미 있는 국가/리그/팀은 건너뛴다. 팀 포메이션·성향은 전역 random을
    소비하지 않도록 팀 이름 기반 고정 시드로 고른다(기존 세이브의 이후
    난수 흐름을 이 1회성 작업이 흔들지 않게).
    새 게임은 _insert_countries가 "군대" 행을 넣고 _insert_leagues_and_teams가
    LEAGUE_DATA 순서대로 만들므로 여기서 할 일이 없다(seeded 없음 → return).
    기능이 꺼져 있으면 아무 것도 안 한다(이미 생긴 군대 데이터도 그대로 둠)."""
    if not military_enabled():
        return
    from constants import MILITARY_COUNTRY
    conn = get_conn(); c = conn.cursor()
    try:
        if not c.execute("SELECT value FROM meta WHERE key='seeded'").fetchone():
            return
        tiers = LEAGUE_DATA.get(MILITARY_COUNTRY) or {}
        if not tiers:
            return
        row = c.execute("SELECT id FROM countries WHERE name=?", (MILITARY_COUNTRY,)).fetchone()
        if row:
            cid = row[0]
        else:
            c.execute("INSERT INTO countries(name,flag,continent,language,fifa_rank,grade) VALUES(?,?,?,?,?,?)",
                      _military_country_row())
            cid = c.execute("SELECT id FROM countries WHERE name=?", (MILITARY_COUNTRY,)).fetchone()[0]
        changed = False
        for tier_key, (league_name, team_names) in tiers.items():
            tier = _tier_to_int(tier_key)
            lr = c.execute("SELECT id FROM leagues WHERE country_id=? AND tier=?", (cid, tier)).fetchone()
            if lr:
                lid = lr[0]
            else:
                c.execute("INSERT INTO leagues(country_id,tier,name) VALUES(?,?,?)", (cid, tier, league_name))
                lid = c.execute("SELECT id FROM leagues WHERE country_id=? AND tier=?", (cid, tier)).fetchone()[0]
                changed = True
            have = {r[0] for r in c.execute("SELECT name FROM teams WHERE country_id=?", (cid,)).fetchall()}
            for team_name in team_names:
                if team_name in have:
                    continue
                _rng = random.Random(f"military:{team_name}")
                tendency = _rng.choices(TACTIC_TENDENCIES, TACTIC_TENDENCY_WEIGHTS)[0]
                lean = TACTIC_TENDENCY_LEAN[tendency]
                _f_names = list(_WORLDGEN_FORMATIONS)
                _f_weights = [max(0.05, 1.5 - abs(lean - FORMATION_STYLE[f])) for f in _f_names]
                formation = _rng.choices(_f_names, _f_weights)[0]
                c.execute("""INSERT INTO teams(league_id,country_id,name,formation,current_tier,tactic_tendency)
                             VALUES(?,?,?,?,?,?)""", (lid, cid, team_name, formation, tier, tendency))
                tid = c.execute("SELECT MAX(id) FROM teams").fetchone()[0]
                c.execute("INSERT OR REPLACE INTO team_formation_seed(team_id, formation) VALUES(?,?)",
                          (tid, formation))
                changed = True
        if changed or not row:
            conn.commit()
            invalidate_military_cache()
    finally:
        conn.close()


def _migrate_fix_military_log_years():
    """[2026-10] military_service.fix_military_log_years를 1회 적용(meta로 멱등)."""
    conn = get_conn()
    try:
        from military_service import fix_military_log_years
        n = fix_military_log_years(conn)
        conn.commit()
        if n:
            print(f"[MIGRATE] 군 이동 기록 연도 보정 {n}건 (1년 앞으로)")
    except Exception as _e:
        print(f"[MIGRATE] 군 이동 기록 연도 보정 실패(계속 진행): {_e}")
    finally:
        conn.close()


def sync_countries():
    """COUNTRY_DATA 기준 동기화 (멱등, 매 실행 시 호출).
    - 신규 국가: INSERT (LEAGUE_DATA에 없으면 자동으로 '이름만 국가')
    - 기존 국가: fifa_rank/grade/flag/continent/language 갱신
    기존 세이브에도 새 국가가 반영되도록 seed 가드 바깥에서 실행."""
    conn = get_conn(); c = conn.cursor()
    # [최적화] 국가마다 SELECT 1회씩(존재 확인) 날리던 것을 없애고,
    # 기존 국가명→id를 1회 SELECT로 미리 읽어 메모리에서 분기.
    # UPDATE/INSERT 묶음은 각각 executemany()로 일괄 처리 — 결과는 기존과 동일.
    rows = c.execute("SELECT id, name, flag, continent, language, fifa_rank, grade FROM countries").fetchall()
    existing = {r["name"]: r["id"] for r in rows}
    same = {tuple(r)[2:] + (r["id"],) for r in rows}      # [2026-12-22] 값이 그대로인 나라는 다시 쓰지 않는다(안 바뀐 세이브 판단)
    to_update = []
    to_insert = []
    for (name, flag, cont, lang, rank) in COUNTRY_DATA:
        grade = _country_grade_for(name, rank)
        if name in existing:
            if (flag, cont, lang, rank, grade, existing[name]) not in same:
                to_update.append((flag, cont, lang, rank, grade, existing[name]))
        else:
            to_insert.append((name, flag, cont, lang, rank, grade))
    if to_update:
        c.executemany(
            """UPDATE countries SET flag=?, continent=?, language=?,
               fifa_rank=?, grade=? WHERE id=?""", to_update)
    if to_insert:
        c.executemany(
            """INSERT INTO countries(name,flag,continent,language,fifa_rank,grade)
               VALUES(?,?,?,?,?,?)""", to_insert)
    conn.commit(); conn.close()


# ─── 리그/팀 데이터 ───────────────────────────────────────────

# [2026-08 확장, 신민용 확정: 포메이션 7개 → 20개] constants.FORMATION_SLOTS의
# 키와 항상 동일하게 유지해야 한다 — 여기서 따로 하드코딩하지 않고
# 그 딕셔너리에서 직접 가져온다(예전엔 두 리스트가 따로 있어서 하나만
# 고치고 잊어버리는 사고가 날 수 있었다).
from constants import FORMATION_SLOTS as _FORMATION_SLOTS_FOR_SEED
from constants import FORMATION_STYLE, TACTIC_TENDENCIES, TACTIC_TENDENCY_WEIGHTS, TACTIC_TENDENCY_LEAN
FORMATIONS = list(_FORMATION_SLOTS_FOR_SEED.keys())
# [2026-11-24 신민용 확정] 월드 생성 추첨·월드클래스 보정 계수용 — constants.FORMATION_WORLDGEN_EXCLUDE(3-3-2-2 두 변형)를
# 뺀 목록. 빠진 포메이션은 시즌 전환 재추첨으로만 등장한다. 목록이 비어 있으면 FORMATIONS와 같다(순서도 같다).
from constants import FORMATION_WORLDGEN_EXCLUDE as _WORLDGEN_EXCLUDE
_WORLDGEN_FORMATIONS = [f for f in FORMATIONS if f not in _WORLDGEN_EXCLUDE]

def _tier_to_int(tier):
    """LEAGUE_DATA의 tier 키를 정수로 정규화.
    기존 국가는 1/2/3 (int), 신규 국가는 '1부'/'2부'/'3부' (str)로 섞여 있다.
    '1部'(한자) 같은 오타도 방어적으로 흡수한다.
    챔스 출전팀 선발·승강 로직이 모두 tier=1(정수)로 조회하므로 반드시 정수여야 한다."""
    if isinstance(tier, int):
        return tier
    s = str(tier).strip()
    for n in ("1", "2", "3", "4", "5"):
        if s.startswith(n):
            return int(n)
    digits = "".join(ch for ch in s if ch.isdigit())
    return int(digits) if digits else 1


def _insert_leagues_and_teams(c, progress_cb=None):
    # [최적화] 리그 INSERT는 lastrowid가 필요해 개별 execute()를 유지하되,
    # 그 리그 소속 팀들은 executemany()로 한 번에 넣는다(기존: 팀마다 execute()).
    # 삽입 순서·데이터·formation 랜덤 선택 순서는 원본과 동일하게 유지.
    c.execute("SELECT id, name FROM countries")
    cmap = {r["name"]: r["id"] for r in c.fetchall()}
    _total = len(LEAGUE_DATA)
    for _i, (country_name, tiers) in enumerate(LEAGUE_DATA.items(), 1):
        cid = cmap.get(country_name)
        if cid is None:
            if progress_cb: progress_cb(_i, _total, country_name)
            continue
        for tier_key, (league_name, teams) in tiers.items():
            tier = _tier_to_int(tier_key)
            c.execute("INSERT INTO leagues(country_id,tier,name) VALUES(?,?,?)",
                      (cid, tier, league_name))
            lid = c.lastrowid
            # [2026-08 신설, 신민용 확정] 팀 생성 시점엔 아직 로스터가 없어
            # (선수 생성은 이후 별도 패스인 _generate_all_ai_players에서
            # 진행) 스쿼드 적합도 기반 선택은 불가능하다 — 대신 전술 성향
            # (tactic_tendency)을 먼저 가중 랜덤으로 뽑고, 그 성향과 결이
            # 맞는 포메이션(FORMATION_STYLE 값이 성향의 TACTIC_TENDENCY_LEAN에
            # 가까울수록 더 잘 뽑히는 가중치)을 골라 최소한의 일관성은
            # 갖춘 상태로 시작한다. 첫 시즌 전환부터는 ai_lifecycle의
            # 스쿼드 적합도 기반 재평가가 정상적으로 이어받는다.
            team_rows = []
            for team_name in teams:
                tendency = random.choices(TACTIC_TENDENCIES, TACTIC_TENDENCY_WEIGHTS)[0]
                lean = TACTIC_TENDENCY_LEAN[tendency]
                _f_names = list(_WORLDGEN_FORMATIONS)
                _f_weights = [max(0.05, 1.5 - abs(lean - FORMATION_STYLE[f])) for f in _f_names]
                formation = random.choices(_f_names, _f_weights)[0]
                team_rows.append((lid, cid, team_name, formation, tier, tendency))
            if team_rows:
                c.executemany(
                    """INSERT INTO teams(league_id,country_id,name,formation,current_tier,tactic_tendency)
                       VALUES(?,?,?,?,?,?)""",
                    team_rows)
        if progress_cb: progress_cb(_i, _total, country_name)


# ─── 이름 데이터 ──────────────────────────────────────────────
def _clean(n):
    # "이름(Romanization)" 형태에서 앞부분만 추출
    return n.split("(")[0].strip()



def _insert_player_names(c):
    # [최적화] 이름 수만큼(수만 건) 개별 execute() → executemany() 1회.
    # 신규 게임 생성 시 초기 로딩 지연의 큰 비중을 차지하던 부분.
    c.execute("SELECT id, name FROM countries")
    cmap = {r["name"]: r["id"] for r in c.fetchall()}
    rows = []
    for country, names in NAME_DATA.items():
        cid = cmap.get(country)
        if cid is None: continue
        for n in names:
            clean = _clean(n)
            if clean:
                rows.append((cid, clean))
    if rows:
        c.executemany("INSERT INTO player_names(country_id,name) VALUES(?,?)", rows)


# ─── AI 선수 국적 배정 (2026-07 신설, 신민용 확정) ──────────────────
# 실제 축구처럼 리그마다 외국인 비율이 다르고(EPL은 외국인 많고 하위
# 리그일수록 자국 위주), 포지션별로도 다르며(공격수는 해외 스카우팅이
# 많고 GK는 자국 선호), 일부 아시아 리그는 외국인 등록 인원 자체를
# 제한한다(K리그 등). 월드컵 골든볼처럼 "실제 선수" 기반 국가대표 상을
# 만들기 위한 선행 작업.
# [2026-08 재조정, 신민용 확정: "국가급별 해외파 비율표"로 전면 교체]
# 기존 값은 등급 하나 전체가 한 단계씩 낮게 잡혀 있었다(예: 실측 기준
# S급이 55% 해외파여야 하는데 기존엔 SS만 55%였고 S는 45%) — 아래
# 표(기본값=base) 그대로 옮긴다. "권장 범위"는 팀별 자연스러운 변동폭
# 참고용이라 여기 단일 확률에는 안 넣고, 그 대신 팀마다 실제 굴러가는
# random() 결과 자체가 이미 자연스러운 편차를 만든다.
#   국가급   기본 해외파   권장 범위   특징
#   S        55%          45~70%     세계적인 선수층, 해외 빅리그 진출 활발
#   A        40%          30~55%     해외파와 자국리그 선수가 혼합
#   B        30%          20~45%     해외 진출 선수 일부 존재
#   C        20%          10~30%     대부분 자국/인접국 리그
#   D        12%          5~20%      해외파가 소수
#   E        7%           0~15%      대부분 국내리그
#   F 이하   3%           0~10%      극소수 해외파
# SS(잉글랜드 단독)는 표에 없는 최상위 등급이라 S(55%)에서 한 단계 더
# 올려 65%로 잡는다(세계 최고 리그·최고 연봉 — 자국 선수 비중이 오히려
# S급보다도 낮다는 통념 반영).
DOMESTIC_PROB_BY_GRADE = {
    "SS": 0.35, "S": 0.45, "A": 0.60, "B": 0.70,
    "C": 0.80, "D": 0.88, "E": 0.93, "F": 0.97,
}
POS_FOREIGN_MULT = {
    # [2026-07 조정, 신민용 지적: "국대 GK 경쟁 풀에 해외파가 있을 수
    # 있다는 전제로 봐야 한다"] 0.6은 다른 포지션 대비 너무 낮아서
    # 해외파 골키퍼 자체가 거의 안 나왔다 — 클럽이 골키퍼는 검증된
    # 자원을 선호한다는 현실은 유지하되(여전히 최저), 극단적으로
    # 낮추진 않도록 0.75로 완화.
    "GK": 0.75, "CB": 0.8, "LB": 0.9, "RB": 0.9,
    "CDM": 1.0, "CM": 1.0, "CAM": 1.1,
    "LW": 1.2, "RW": 1.2, "CF": 1.2, "ST": 1.3,
}
# [2026-09 신설, 신민용 확정: "외국인 용병들은 OVR가 상대적으로 높은게
# 맞는 것 같다 — 다만 유럽권은 용병이 무조건 높은 건 아니지만 평균은
# 해야 하고, 아프리카는 어느 정도 용병이 중점이며, 아시아는 나라마다
# 편차가 크다(한국=공격수/미드필더가 핵심인 경우 많음, 일본=자국
# 선수층이 좋아 한국보다 낮음, 사우디/카타르=자국 선수풀이 작아
# 외국인 의존도가 매우 높음(최근 사우디는 특히 강함), UAE/중국/태국=
# 외국인 핵심 의존도가 높은 편, 베트남=상위권 팀일수록 외국인 기여도
# 중요). 애초에 외국인 용병을 팀 OVR에서 상위권으로 잡고 가는 게
# 맞는 듯"] 위 POS_FOREIGN_MULT(포지션별)·DOMESTIC_PROB_BY_GRADE
# (등급별)만으로는 "외국인이 스쿼드 내 어느 위치(에이스급인지 벤치
# 막내인지)를 차지하는지"가 전혀 안 갈렸다(_pick_nationality가 슬롯의
# 랭크를 아예 모름) — 이 표는 스타 슬롯(월드클래스/엘리트)에서 외국인
# 확률에 곱해지는 배율이다(_pick_nationality의 rank_frac 파라미터
# 참고, 비스타 슬롯은 랭크가 낮을수록(에이스에 가까울수록) 이 배율이
# 선형으로 약해지다가 후보(벤치)에서는 배율 자체가 아예 안 붙는다 —
# "상위권일수록 용병 비중이 크다"는 취지를 스타에서 가장 강하게,
# 아래로 갈수록 자연스럽게 옅어지게 반영).
FOREIGN_STAR_PREFERENCE = {
    # 매우 높음 — 자국 선수풀이 작아 외국인 의존도가 구조적으로 최상위
    "사우디아라비아": 2.5, "카타르": 2.5,
    # 높음 — 외국인 핵심 의존도가 뚜렷
    "아랍에미리트": 1.8, "중국": 1.8, "태국": 1.7,
    "대한민국": 1.6,
    # 중간 — 상위권 팀일수록 중요(다른 슬롯보다는 낮게)
    "베트남": 1.3,
    # 낮음 — 외국인도 중요하지만 자국 선수층이 좋아 한국보다 낮게
    "일본": 1.2,
}
FOREIGN_STAR_PREFERENCE_BY_CONTINENT = {
    "아프리카": 1.25,   # 어느 정도 용병이 중점
    "유럽": 1.0,        # 무조건 높은 건 아니지만 평균(=배율 없음)은 유지
}

# [2026-08 전면 재설계, 신민용 확정: "18명 로스터 기준 국가별 외국인 보유
# 범위표"로 교체] 예전엔 5개국만 고정 상한(단일 숫자)을 가졌고 나머지는
# 전부 무제한이었다. 이제 (하한, 상한) 범위로 바꾸고, 표에 없는 나라도
# 대륙 기본값으로 전부 범위가 생긴다(더 이상 "무제한"인 나라 없음).
# 상한(hi)은 기존과 동일하게 _pick_nationality의 하드 캡으로 계속 쓰고,
# 하한(lo)은 팀 생성 시점에만 별도로 맞춰준다(_generate_team_players의
# _topup_foreign_floor 참고) — 이적/은퇴교체 등 세이브 진행 중에는 하한을
# 강제하지 않는다(실제 축구단도 시즌마다 외국인 비율이 자연스럽게
# 오르내리므로, 상한 위반만 계속 막고 하한은 그대로 흘러가게 둔다).
# [2026-10 조정, 신민용 확정 — 헤드리스 실험으로 검증] 5대 리그 중 4곳의
# 상한(최대 인원)을 2014년 현실 수준으로 올렸다: 잉글랜드 13→16, 이탈리아
# 12→14, 독일 11→13, 프랑스 10→12. 스페인은 현실에서도 비EU 제한 때문에
# 외국인 구성이 다른 리그와 달라 10 그대로 둔다. 최소 인원은 전부 그대로.
#   원인(2000→2014 기준선 실측): 팀당 외국인이 상한 바로 밑에 붙어 있어서
#   (선수단 약 25명 기준 상한이 허용하는 최대 40~50%) 국제 이적이 들어올
#   자리가 없었다 — 국제 이동 비중을 2배로 올려도(실험 K) 거의 안 늘었던
#   이유. 같은 시드 14시즌 비교에서 전체 외국인 비율 잉글랜드 45→55%,
#   이탈리아 42→49%, 독일 40→47%, 프랑스 37→44%(스페인 36→37%, 대조군),
#   주전급 외국인도 함께 상승, 국가 등급별 국대 베스트11은 변화 없음.
FOREIGN_QUOTA_RANGE = {
    "사우디아라비아": (6, 9), "카타르": (6, 9), "아랍에미리트": (5, 7),
    "일본": (4, 7), "태국": (5, 8), "호주": (4, 6),
    "대한민국": (3, 5), "중국": (3, 5), "인도네시아": (4, 7),
    "말레이시아": (5, 8), "베트남": (2, 4), "인도": (4, 6),
    "이란": (1, 3), "우즈베키스탄": (2, 4), "모로코": (2, 4),
    "이집트": (3, 5), "알제리": (1, 3), "튀니지": (2, 4),
    "남아프리카공화국": (3, 5), "나이지리아": (0, 2), "가나": (0, 2),
    "세네갈": (0, 2),
    "잉글랜드": (9, 16), "포르투갈": (8, 12), "벨기에": (7, 11),
    "네덜란드": (6, 10), "독일": (7, 13), "이탈리아": (8, 14),
    "스페인": (6, 10), "프랑스": (6, 12), "튀르키예": (7, 11),
    "그리스": (5, 9), "스위스": (6, 10), "오스트리아": (5, 9),
    "체코": (4, 7), "폴란드": (4, 7), "세르비아": (3, 5),
    "크로아티아": (3, 6), "루마니아": (3, 5),
    "브라질": (3, 6), "아르헨티나": (2, 4), "우루과이": (2, 4),
    "칠레": (3, 5), "콜롬비아": (2, 4), "에콰도르": (3, 5),
    "파라과이": (2, 4), "페루": (2, 4),
    "멕시코": (5, 8), "미국": (5, 8), "캐나다": (4, 6),
    "코스타리카": (2, 4), "자메이카": (1, 3), "뉴질랜드": (2, 4),
}

# 위 표에 없는 나라는 대륙 기본값으로 처리한다(북중미는 이 게임의 대륙
# 분류상 "북미"에 이미 포함돼 있다 — data/countries.py 참고: 코스타리카/
# 파나마/자메이카 등이 전부 "북미"로 태깅됨).
FOREIGN_QUOTA_RANGE_BY_CONTINENT = {
    "아시아": (1, 2), "아프리카": (1, 2), "남미": (1, 3),
    "북미": (1, 3), "오세아니아": (1, 3), "유럽": (3, 5),
}


def get_foreign_quota_range(country, continent=None, tier=None):
    """국가별 외국인 보유 목표 범위(lo, hi) 반환. 표에 등록된 나라는 그
    값을, 없으면 대륙 기본값을, 대륙 정보조차 없으면 안전 기본값(1,3)을
    반환한다 — 이제 어떤 나라도 "무제한"으로 남지 않는다.

    [2026-09 재설계, 신민용 확정: "1부는 5명 2부는 4명 3부는 3명 4부는
    2명 5부는 1명으로 — 다른 나라들도 부가 낮아질수록 외국인 숫자가
    줄어들어야 한다. 추가로 E등급 리그는 2부는 1~2명, 3부는 아예 없고,
    F등급은 2부도 이미 용병이 없게(1부만 있음)"] 예전엔 tier를 넘기면
    "이 나라 최하위 부수인지"를 leagues 테이블로 조회해 그 부수 하나만
    낮은 쿼터를 줬다(_foreign_quota_max_tier_cache) — 그래서 나라마다
    부수 개수가 다르면 정작 몇 부수부터 줄어드는지도 나라마다 달랐다.
    이제 "이 나라 부수가 총 몇 개인가"와 완전히 무관하게, tier 숫자
    자체를 기준으로 부수가 깊어질 때마다(2부부터) 1부 상한에서 1명씩
    빼는 일반 규칙으로 바꿨다 — DB 조회 자체가 필요 없어져 캐시도 같이
    제거했다.

    1부(tier=1 또는 tier 미지정)는 항상 표(FOREIGN_QUOTA_RANGE/_BY_
    CONTINENT) 값 그대로 돌려준다. 2부부터는 국가대표 등급(constants.
    get_country_league_grade)에 따라 갈린다:
      - 일반 등급(A 이상 ~ D): 1부 상한(hi)에서 (tier-1)만큼씩 빼되
        최소 1명은 유지(5부보다 깊어도 계속 1명) — 예: 1부 hi=5인
        나라는 2부4·3부3·4부2·5부1.
      - E등급: 2부는 (1, 2) 고정, 3부부터는 (0, 0) — 아예 없음.
      - F등급: 2부부터 이미 (0, 0) — 사실상 1부에만 외국인이 있다."""
    base = FOREIGN_QUOTA_RANGE.get(country)
    if not base and continent:
        base = FOREIGN_QUOTA_RANGE_BY_CONTINENT.get(continent)
    if not base:
        base = (1, 3)
    if tier is None or tier <= 1:
        return base
    from constants import get_country_league_grade
    grade = get_country_league_grade(country)
    if grade == "F":
        return (0, 0)
    if grade == "E":
        return (1, 2) if tier == 2 else (0, 0)
    _, base_hi = base
    target = max(1, base_hi - (tier - 1))
    return (target, target)


# [2026-09 신설, 신민용 리포트: "K리그는 외국인 제한이 있는데 시간을
# 오래 돌리다 보면 외국인이 팀에 10명 넘게 있을 때도 있다"] 한 팀이
# 보유할 수 있는 "자국 등록 전환"(quota_local_country) 인원 상한.
#
# ── 왜 필요한가(실측) ──────────────────────────────────────
# 쿼터 초과분을 quota_local_country로 돌려 자국 선수로 등록하는 방식은
# 진짜 국적을 안 건드린다는 점에서 옳았지만, 전환된 선수는 그 뒤로
# 영원히 "외국인이 아닌" 것으로 세어진다. 그런데 이적시장의 예방 필터도
# 같은 기준(is_quota_foreign)으로 세고 있어서, 전환이 쌓인 팀일수록
# 외국인 칸이 계속 비어 보였고 그만큼 새 외국인을 또 받았다 — 전환과
# 영입이 서로를 부추기는 되먹임이다. 4시즌 헤드리스 실측:
#     쿼터 기준 초과 팀        0 / 11,397
#     진짜 국적 기준 초과 팀   4,850 / 11,397 (42.6%)
#     자국 등록 전환 누적      12,248명
#     예) K리그 아미타이거 FC  외국인 10명(상한 5) — 전환 5명
# 리포트의 "10명 넘게"가 정확히 이 경로다.
#
# ── 고친 방식 ─────────────────────────────────────────────
# (1) 이적시장 예방 필터와 시즌말 사후 보정을 전부 "진짜 국적" 기준
#     (is_roster_foreign)으로 세게 바꿔서 전환이 외국인 칸을 비워주지
#     않게 하고, (2) 전환 자체도 팀당 이 상한까지만 허용한다. 귀화 선수가
#     한둘 있는 건 현실적이지만 열 명은 아니다.
FOREIGN_NATURALIZE_MAX_PER_TEAM = 2


def is_roster_foreign(nationality, team_country):
    """[2026-09 신설] 로스터 인원 제한용 "진짜 국적" 기준 외국인 판정 —
    quota_local_country(자국 등록 전환)를 일부러 보지 않는다. 화면에
    보이는 국적이 리그 나라와 다르면 외국인으로 센다(= 사용자가 스쿼드를
    볼 때 세는 것과 같은 기준). 등록 기준 판정은 is_quota_foreign이 그대로
    담당한다 — 둘은 용도가 다르다."""
    if not nationality or not team_country:
        return False
    return nationality != team_country


def is_quota_foreign(nationality, quota_local_country, team_country):
    """[2026-09 신설, ai_players.quota_local_country 컬럼 주석 참고] 클럽
    외국인 쿼터 기준으로 이 선수가 team_country 리그에서 "외국인 한 자리"를
    차지하는지. 진짜 국적이 리그 나라와 같거나, 그 나라에 자국 선수로
    등록(quota_local_country)돼 있으면 외국인이 아니다. 국적 정보가 비어
    있거나 리그 나라를 모르면 예전 판정들과 똑같이 외국인으로 안 센다."""
    if not nationality or not team_country:
        return False
    if nationality == team_country:
        return False
    return (quota_local_country or "") != team_country


def my_roster_foreign_team(conn=None):
    """[2026-10 신설, 신민용 리포트: "외국인 쿼터 제한이 있는 곳에 플레이어가 외국인이면 별도로
    계산해? 별도로 계산되면 안 돼"] 내 선수가 지금 외국인 한 자리를 차지하고 있는 팀 id(아니면 None).

    예전엔 쿼터를 세는 AI 쪽 경로(이적시장·은퇴 대체·인원 보충·쿼터 정리·임대 복귀 게이트 등)가
    전부 ai_players만 셌다 — 내 선수는 입단 순간 한 번만 확인되고 그 뒤엔 빠져서, 내가 외국인인
    팀에 AI가 쿼터만큼 외국인을 더 채웠다(재현: K리그1 쿼터 5에서 화면 외국인 6명). 쿼터를 세는
    모든 곳이 이 함수 하나로 내 선수를 같은 기준으로 더한다.

    기준은 로스터 인원 제한과 같은 is_roster_foreign(화면에 보이는 국적) — 다만 내 선수는 국적을
    여러 개 가질 수 있으므로, 보유 국적 중 하나라도 그 리그 나라면 자국 선수로 본다. 군팀은 쿼터가
    없다(대한민국 국민만 입대). 국적·소속을 못 읽으면 None(예전 동작)."""
    _own = conn is None
    if _own:
        conn = get_conn()
    cur = conn.connection.cursor() if isinstance(conn, sqlite3.Cursor) else conn
    try:
        try:
            p = cur.execute("SELECT current_team_id, nationality, nationality2, nationality3, nationality4 "
                            "FROM my_player WHERE id=1").fetchone()
        except sqlite3.OperationalError:
            return None
        if not p or not p[0]:
            return None
        tid = int(p[0])
        row = cur.execute(
            "SELECT cn.name, cn.id FROM teams t JOIN leagues l ON l.id=t.league_id "
            "JOIN countries cn ON cn.id=l.country_id WHERE t.id=?", (tid,)).fetchone()
        if not row or not row[0]:
            return None
        try:
            from military_service import get_military_country_id
            _mc = get_military_country_id(cur)
        except Exception:
            _mc = 0
        if _mc and row[1] == _mc:
            return None
        nats = {n for n in (p[1], p[2], p[3], p[4]) if n}
        if not nats or row[0] in nats:
            return None
        return tid
    finally:
        if _own:
            conn.close()
# [2026-07 리팩터] 예전엔 스타 슬롯 해외파 국가를 이 고정 목록에서만
# 뽑았는데, 그러면 목록 밖 나라(한국 등 대부분)는 빅클럽 스타 해외파가
# 사실상 나올 수 없었다. 이제 _pick_nationality()는 전세계 국가를 피파
# 랭킹 가중 추첨하는 방식으로 바뀌어 이 목록은 더 이상 직접 쓰이지 않는다
# (강국이 자연히 랭크 가중치로 우대받음) — 참고용으로 남겨둔다.
FOOTBALL_POWERHOUSES = ["브라질", "아르헨티나", "프랑스", "잉글랜드", "스페인",
                        "독일", "포르투갈", "네덜란드"]

_COUNTRY_CONTINENT = {}   # 나라명 -> 대륙 (지연 초기화)
_CONTINENT_COUNTRIES = {}  # 대륙 -> [(나라명, fifa_rank), ...] fifa_rank 오름차순(강한 순)
_ALL_COUNTRIES_BY_RANK = []  # [2026-07 신설] 대륙 무관 전세계 (나라명, fifa_rank) 목록 —
                              # 스타 슬롯 해외파 국가를 대륙 상관없이 가중 추첨할 때 사용.


def _VY_and_not_vt(conn, alias="t."):
    from youth import virtual_youth as _vy
    return _vy.and_not_vt(conn, alias)


def _VY_nt_join():
    """[2026-11-22 1단계] 국대 후보 조회의 팀→리그→나라 조인(virtual_youth.nt_join — 가상 유스 포함 여부는 그쪽이 판정)."""
    from youth import virtual_youth as _vy
    return _vy.nt_join()


def get_country_avg_squad_ovr(country, positions=None, min_count=8, top_n=3):
    """[2026-07 신설, 신민용 리포트: "국대 실제값이 밴드 상한을 훨씬
    넘어선다"] get_country_squad_players()(포지션당 '전 세계 태그 선수 중
    1등'만 픽)를 국가 평균 OVR 계산에 그대로 재사용했더니, 단 한 명의
    극단적 이상치에 전체 평균이 휘둘리는 문제가 있었다 — 실측: 대한민국
    국적 태그 CB 707명 중 우연히 잉글랜드 프리미어리그 소속인 1명이
    OVR97까지 찍혀서, 그 한 명 때문에 '국대 평균'이 88.6까지 치솟았다
    (반면 707명 전체 평균은 61.7). 선수 개인 OVR은 국적과 무관하게 순수히
    소속 클럽(리그 등급·팀 명성)으로 정해지므로, 태그된 선수 수가 많은
    나라일수록 이런 통계적 이상치가 나올 확률 자체가 높아진다.

    get_country_squad_players()는 그대로 둔다(포메이션 화면에서 "실제
    보유한 최고의 선수로 라인업을 짠다"는 목적엔 이 방식이 맞다 —
    손흥민이 토트넘 소속이면 당연히 그 선수로 스쿼드를 짜야 한다). 이
    함수는 "그 나라 수준을 대표하는 평균값" 계산 전용으로, 포지션당
    1명이 아니라 상위 top_n명을 뽑아 평균 내서 단일 이상치의 영향력을
    줄인다 — 여전히 '준수한 선수들' 수준을 반영하지만(전체 707명 평균
    보다는 높게, 그게 국가대표 선발 개념에 맞음), 극단값 하나가 전체를
    끌어올리지는 않는다. 3단계 폴백은 get_country_squad_players와 동일한
    구조를 그대로 따른다.
    """
    positions = positions or ["GK", "CB", "CB", "LB", "RB", "CDM", "CM", "CAM", "LW", "RW", "ST"]
    conn = get_conn()
    slot_groups: list = [[] for _ in positions]
    used_ids: set = set()
    _nt_excl = _nt_ret_excl_sql(conn, country)   # [2026-10-27] 국가대표 은퇴 선수 제외(군 복무자와 같은 자리)

    def _fill(where_sql, params, randomize=False):
        for i, pos in enumerate(positions):
            if slot_groups[i]:
                continue
            ph = ",".join(str(x) for x in used_ids) or "0"
            order_by = "RANDOM()" if randomize else "ap.ovr DESC"
            rows = conn.execute(
                f"""SELECT ap.id, ap.ovr
                    FROM ai_players ap JOIN teams t ON ap.team_id=t.id
                    {_VY_nt_join()}
                    WHERE {where_sql} AND ap.position=? AND ap.id NOT IN ({ph}){_mil_excl_sql(conn)}{_nt_excl}
                    ORDER BY {order_by} LIMIT ?""",
                (*params, pos, top_n)).fetchall()
            if rows:
                slot_groups[i] = [r["ovr"] for r in rows]
                used_ids.update(r["id"] for r in rows)

    # [2026-09 수정, 위 true_nationality 컬럼 주석 참고] 1단계(진짜 국적
    # 태그)는 nationality 대신 true_nationality로 필터한다 — nationality는
    # 클럽 외국인 쿼터 전환(_enforce_foreign_quota_worldwide 등)으로 바뀔
    # 수 있어 "그 나라 실제 대표팀 수준"과 무관한 값이 섞일 수 있었다.
    _fill("ap.true_nationality=?", (country,))
    if sum(1 for s in slot_groups if s) < min_count:
        _fill("cn.name=?", (country,))
    if sum(1 for s in slot_groups if s) < min_count:
        _init_nationality_tables()
        cont = _COUNTRY_CONTINENT.get(country, "")
        _fill("t.current_tier>=2 AND cn.continent=? AND cn.name!=?", (cont, country), randomize=True)
    if sum(1 for s in slot_groups if s) < min_count:
        _fill("t.current_tier>=2 AND cn.name!=?", (country,), randomize=True)
    conn.close()

    filled = [g for g in slot_groups if g]
    if len(filled) < min_count:
        return None
    # 포지션별 상위 top_n 평균 → 그 값들을 다시 포지션 간 평균.
    return sum(sum(g) / len(g) for g in filled) / len(filled)


def get_country_best_xi_ovr(country, n=11, min_count=8):
    """[2026-09 신설, 신민용 확정: "월드컵 등 국제대회도 리그처럼 선수 OVR
    평균으로 둬야 한다고 했었는데 안 되어 있는 것 같다"] 국가대표 전력값을
    클럽(리그)과 **완전히 같은 규칙**으로 계산한다 — game_engine._team_avg_ovr
    이 쓰는 "이 팀 선수 중 OVR 상위 11명의 단순 평균"을 그대로 국가 단위로
    옮긴 것이다(ORDER BY ovr DESC LIMIT 11 → AVG).

    ── 왜 바꾸나 ─────────────────────────────────────────────
    기존 get_country_avg_squad_ovr은 "포지션 11칸 × 칸마다 상위 3명 평균 →
    칸끼리 다시 평균"이라는 완전히 다른 규칙이었다. 그래서 같은 세계 안에서
    클럽 경기와 국가대표 경기가 서로 다른 잣대로 돌아갔고, 화면에 보이는
    실제 소집 26인·선발 11인(get_or_create_intl_squad → intl_engine.
    _pick_intl_starters)과 경기 계산에 쓰이는 숫자가 크게 어긋났다.
    실측(신규 세계 시딩 직후, 실제 선발 11인 평균 vs 기존 공식값):
        호주 93.18 vs 86.30 | 이란 92.73 vs 86.67 | 대한민국 85.73 vs 81.09
        아르헨티나 96.00 vs 95.03 | 산마리노 58.73 vs 48.94
    강팀일수록 오차가 작고 약팀일수록 크게 저평가돼서, "선수 OVR을 올려도
    국가대표 경기에 반영이 안 된다"는 체감으로 이어졌다.

    ── 이상치 문제는? ────────────────────────────────────────
    2026-07에 get_country_squad_players(포지션당 1등 픽)를 평균 계산에
    재사용했다가 "대한민국 CB 707명 중 EPL 소속 1명(OVR97) 때문에 국대
    평균이 88.6"이 나온 적이 있는데, 그건 (1) 국적 태그가 nationality
    (외국인 쿼터 전환으로 오염되는 컬럼)였고 (2) 포지션 11칸에 각각 1명씩만
    반영돼 한 명의 비중이 1/11이나 됐기 때문이다. 여기서는 true_nationality
    (진짜 국적)로만 뽑고 상위 11명 전체를 평균하므로, 특출난 1명의 비중이
    정확히 1/11로 제한된다 — 이건 "손흥민 한 명이 국대 평균을 조금 끌어올린다"
    는 자연스러운 결과이지 이상치 사고가 아니다(실측 재확인: 대한민국 86.27,
    실제 선발 11인 85.73과 거의 일치).

    min_count: 국적자가 이보다 적으면 None을 반환한다 — 호출부(intl_engine.
    _get_real_squad_ovr)가 기존 3단계 폴백(get_country_avg_squad_ovr) →
    등급 밴드 공식값 순으로 내려간다. 실측상 211개국 전부 국적자가 190명
    이상이라 정상 세이브에서는 이 폴백이 걸리지 않는다(구세이브 안전망).
    """
    if not country:
        return None
    conn = get_conn()
    rows = conn.execute(
        """SELECT ovr FROM ai_players
           WHERE true_nationality=? AND ovr IS NOT NULL"""
        + _mil_excl_team_sql(conn) + _nt_ret_excl_sql(conn, country, col="id") +   # [2026-10-27] 국대 은퇴 제외   # [2026-10] 군인(복무 중)은 국대 OVR에서도 제외 — 군대 없으면 문자열 동일
        """
           ORDER BY ovr DESC LIMIT ?""", (country, n)).fetchall()
    conn.close()
    vals = [r["ovr"] for r in rows]
    if len(vals) < min_count:
        return None
    return sum(vals) / len(vals)


def _mil_excl_team_sql(conn, col="team_id") -> str:
    """[2026-10 병역 시스템] teams 조인이 없는 ai_players 쿼리용 "군팀 소속 제외" 조건.
    군대가 월드에 없으면 빈 문자열(쿼리 문자열 원본과 동일)."""
    from military_service import get_military_team_ids
    _t = get_military_team_ids(conn)
    return (f" AND COALESCE({col},0) NOT IN ({','.join(str(x) for x in sorted(_t))})") if _t else ""


def _mil_excl_sql(conn) -> str:
    """[2026-10 병역 시스템] 국대 선발 쿼리에 붙이는 "군팀 소속(복무 중) 제외" 조건.
    군대가 월드에 없으면 빈 문자열 — 쿼리 문자열이 원본과 완전히 같아서
    실행계획·결과가 하나도 안 바뀐다. 군인은 국가대표에 뽑히지 않는다(확정)."""
    from military_service import get_military_country_id
    _cid = get_military_country_id(conn)
    return f" AND t.country_id != {int(_cid)}" if _cid else ""


def _nt_ret_excl_sql(conn, country, col="ap.id") -> str:
    """[2026-10-27 국가대표 은퇴] 국대 선발·전력 쿼리에 붙이는 "이 나라 국대 은퇴 선수 제외" 조건 —
    군 복무자 제외(_mil_excl_sql)와 같은 자리에 붙인다. 은퇴자가 없으면 빈 문자열(쿼리 원본과 동일)."""
    _ids = nt_retired_ids(conn, country) if country else set()
    return f" AND {col} NOT IN ({','.join(str(int(x)) for x in sorted(_ids))})" if _ids else ""


def get_country_squad_players(country, positions=None, min_count=8, target_ovr=None):
    """[2026-07 신설, 신민용 지적: "8명 미만인 나라는 자국 1부나 남의 나라
    2부에서도 채울 수 있지 않나 — 실제 카보베르데 키퍼가 터키 2부"]
    국적 태그된 선수만으론 소국의 스쿼드가 너무 얇을 수 있어서 3단계로
    폭을 넓힌다:
      1) nationality=country인 선수 (포지션별 최고 OVR)
      2) 그래도 부족하면: country의 자국 리그 소속 팀 선수를 국적 태그와
         무관하게 채움 (자국 리그 뛰는 선수는 사실상 그 나라 국적일
         가능성이 높다는 전제 — 애초에 국적 배정 자체가 자국 비율이
         높게 설계돼 있어서 태그 누락분을 보정하는 성격)
      3) 그래도 부족하면(자국 리그 자체가 게임에 없는 나라): 다른 나라
         2부 이하 리그에서 대륙 우선 → 전체 순으로 채움("해외 하위리그
         진출" 실제 패턴 반영)
    반환: 포지션 슬롯 순서(positions 인자 순서)대로 채워진 선수 dict 리스트
    (부족하면 그만큼 짧게 반환 — 호출부가 len()으로 판단).

    [2026-08 버그수정, 신민용 리포트: "베트남 대표팀인데 뜨는 선수가
    베트남인이 아닌 것 같다 + 개인 OVR은 77~84인데 팀 평균은 44로 뜬다"]
    3)단계(해외 하위리그 대타)가 RANDOM()으로 아무나 뽑다 보니, 그 나라의
    실제 계산된 대표팀 평균 실력(target_ovr)과 완전히 동떨어진 선수가
    태연히 섞여 들어갔다 — 이 나라 대표팀이 왜 갑자기 유럽 톱리그급
    선수를 보유하는지 설명이 안 되는 상황. target_ovr을 주면 이 두
    폭넓은 대타 단계(3·4)는 무작위 대신 target_ovr에 가장 가까운 OVR
    선수부터 채운다 — 어차피 국적 태그가 없는 임시 대타이므로, 최소한
    "이 나라 대표팀 평균 실력과 비슷한 선수"로 골라야 화면에 뜨는 개인
    OVR과 팀 평균이 말이 된다.

    [2026-08 버그수정, 신민용 리포트: "리그 선수들은 스탯이 들쭉날쭉한데
    국제대회 선수는 체력/스피드/슈팅 전부 89로 똑같이 뜬다 — 국제대회용
    가상 선수를 새로 만든 것 같다"] 실제로는 가상 생성이 아니라 이
    함수의 SELECT 자체가 개별 스탯 컬럼을 안 가져오고 ovr 하나만 가져온
    게 원인이었다 — 호출부(_make_intl_real_players 등)가 부족한 나머지
    스탯을 전부 ovr 값으로 채워 넣다 보니 "모든 스탯이 OVR과 똑같은"
    부자연스러운 선수가 됐다. ai_players의 실제 개별 스탯 컬럼을 전부
    SELECT하도록 고쳤다 — 이제 이 함수가 반환하는 선수는 진짜 그
    선수의 스탯(체력/스피드/슈팅 등 제각각)을 그대로 갖고 있다. 겸사겸사
    소속팀의 국가/tier도 같이 가져와("몇부" 표시용) 호출부가 추가 조회
    없이 쓸 수 있게 했다.

    [2026-08 신설, 신민용 요청: "OVR 50인 나라가 있으면 최대는 60~70이
    맞다 — 잉글랜드 1부에 베트남 선수가 있을 순 있지만, 자국 축구 수준에
    따라 진출 가능한 리그 수준도 나뉜다. 실제로 지금 빅5 등 메이저 1부
    주전엔 베트남 국적 선수가 없다"] 지금까지 target_ovr 매칭은
    3·4단계(국적 태그 없는 해외 대타)에만 적용됐고, 1·2단계(진짜 국적
    태그된 선수/자국 리그 선수)는 그냥 "가장 높은 OVR"을 무조건 뽑았다
    — 그래서 베트남 국적 태그가 우연히 EPL급 팀에서 생성됐다면(국적은
    전 세계 어디서든 무작위 배정되므로 이론상 가능), 국대 선발에서 그
    비현실적인 값을 그대로 최우선으로 뽑아버렸다. 이제 target_ovr이
    주어지면 모든 단계에 공통으로 "target_ovr + 18"을 상한으로 건다 —
    그 나라 대표팀 평균보다 최대 18 위까지만 허용한다는 뜻. +18은 "이
    나라 에이스가 평균보다 눈에 띄게 강할 수 있다"는 여지는 남기면서
    (튀르키예 1부에서 뛰는 핵심 대한민국 선수 같은 케이스), OVR 50짜리
    나라에 90대 선수가 뽑히는 극단치는 막는다. 국적 태그된 선수(1단계)가
    이 상한에 걸려 밀려나면, 그 선수는 그냥 그 나라 대표팀에 못 들어가는
    것으로 처리된다(실제로도 국가대표 발탁은 국적만으로 보장되지
    않는다)."""
    positions = positions or ["GK", "CB", "CB", "LB", "RB", "CDM", "CM", "CAM", "LW", "RW", "ST"]
    conn = get_conn()
    slots = [None] * len(positions)
    used_ids: set = set()
    _nt_excl = _nt_ret_excl_sql(conn, country)   # [2026-10-27] 국가대표 은퇴 선수 제외(군 복무자와 같은 자리)
    _stat_cols = ",".join(f"ap.{s}" for s in ALL_STATS)
    _OVR_CAP_MARGIN = 18
    _ovr_cap = round(target_ovr) + _OVR_CAP_MARGIN if target_ovr is not None else None
    # [2026-09 버그수정, 신민용 리포트: "국대를 어떻게 뽑는지 모르겠는데
    # 상위권이여도 안뽑히는 애들이 있던데 — 97을 거르고 85를 데려갈 때도
    # 있고, S/A급 국가인데 국대로 2부 팀에서 뛰는 선수를 데리고 가기도
    # 하더라"] 아래 _fill이 그동안 ap.position=?로 슬롯 포지션과 정확히
    # 글자가 같은 선수만 찾았다 — 같은 카테고리(공격/미드/수비)의 호환
    # 포지션(예: CAM 슬롯에 CM/LW/RW도 뛸 수 있음)은 아예 후보 취급을
    # 안 했다. 그러다 보니 예를 들어 CAM 태그 국가대표급 선수가 그
    # 나라에 부족하면, CM/LW/RW에 아무리 강한 선수가 넘쳐도 그 슬롯은
    # 그냥 빈 채로 남거나(아래 min_count 게이트 버그, 다음 주석 참고)
    # 곧장 해외 2부 대타로 건너뛰었다 — 신민용이 보고한 두 증상(고
    # OVR 스킵 / S·A급 국가에 2부 외국인) 둘 다 이 경로로 설명된다.
    # constants.POSITION_COMPAT(클럽 포메이션 배치·_pick_intl_starters가
    # 이미 쓰고 있는 그 호환표, 새로 만들지 않고 그대로 재사용)을 이용해
    # "정확 포지션" 단계 다음에 "호환 포지션" 단계를 추가한다 — 국적/
    # 리그 우선순위(아래 4단계 순서)는 그대로 두고 포지션 폭만 넓힌다.
    from constants import POSITION_COMPAT

    def _fill(where_sql, params, randomize=False, match_ovr=False, cap=True, compat=False):
        for i, pos in enumerate(positions):
            if slots[i] is not None:
                continue
            ph = ",".join(str(x) for x in used_ids) or "0"
            _cap = _ovr_cap if cap else None
            cap_sql = " AND ap.ovr<=?" if _cap is not None else ""
            cap_params = (_cap,) if _cap is not None else ()
            if compat:
                # 정확 포지션 단계에서 이미 못 찾은 슬롯만 여기 도달하므로,
                # 호환표에 그 슬롯 자신(예: "CAM")이 포함돼 있어도 중복
                # 걱정 없이 그대로 IN절에 넣는다(POSITION_COMPAT은 고정
                # 상수 목록이라 SQL 인젝션 위험 없음 — _check_selection의
                # group_members 조립과 동일한 기존 패턴).
                _compat_list = POSITION_COMPAT.get(pos, [pos])
                pos_ph = ",".join("'%s'" % pp for pp in _compat_list)
                pos_sql = f"ap.position IN ({pos_ph})"
                pos_params = ()
            else:
                pos_sql = "ap.position=?"
                pos_params = (pos,)
            if match_ovr and target_ovr is not None:
                order_by = "ABS(ap.ovr - ?) ASC"
                order_params = (target_ovr,)
            elif randomize:
                order_by = "RANDOM()"
                order_params = ()
            else:
                # [2026-09 재설계, 신민용 리포트: "노화 재설계 이후 40대가
                # 국대에 여러 명 뽑히는 이상한 상황이 생길 수 있다"] 예전
                # "(ap.ovr - ABS(ap.age-27)*0.3) DESC"는 27세 대칭이라
                # 유망주에게도 페널티를 먹였고, 40세도 겨우 -3.9점이라
                # OVR 5~10점 차이에 쉽게 뒤집혔다. constants.
                # intl_selection_score(SQL엔 intl_score로 등록, _new_raw_conn
                # 참고)로 교체 — 33세까지 페널티 없음, 그 이후 나이대별로
                # 가팔라지되 포지션군(GK 관대→CB→미드→윙어/공격수 민감)과
                # 전성기(peak_ovr, 레전드급이면 크게 감면)를 함께 반영한다.
                order_by = "intl_score(ap.ovr, ap.age, ap.position, ap.peak_ovr) DESC"
                order_params = ()
            try:
                row = conn.execute(
                    f"""SELECT ap.id, ap.name, ap.position, ap.ovr, ap.age, ap.foot, ap.sub_role, {_stat_cols},
                               t.name AS club, t.current_tier AS club_tier, cn.name AS club_country
                        FROM ai_players ap JOIN teams t ON ap.team_id=t.id
                        {_VY_nt_join()}
                        WHERE {where_sql} AND {pos_sql} AND ap.id NOT IN ({ph}){cap_sql}{_mil_excl_sql(conn)}{_nt_excl}
                        ORDER BY {order_by} LIMIT 1""",
                    (*params, *pos_params, *cap_params, *order_params)).fetchone()
            except sqlite3.OperationalError:
                # [방어] intl_score 커스텀 함수 등록이 어떤 이유로든 실패한
                # 아주 예외적인 환경 — 예전 27세 대칭 공식으로 폴백해 선발
                # 자체는 끊기지 않게 한다.
                _fallback_order = "(ap.ovr - ABS(ap.age - 27) * 0.3) DESC" if order_by.startswith("intl_score") else order_by
                row = conn.execute(
                    f"""SELECT ap.id, ap.name, ap.position, ap.ovr, ap.age, ap.foot, ap.sub_role, {_stat_cols},
                               t.name AS club, t.current_tier AS club_tier, cn.name AS club_country
                        FROM ai_players ap JOIN teams t ON ap.team_id=t.id
                        {_VY_nt_join()}
                        WHERE {where_sql} AND {pos_sql} AND ap.id NOT IN ({ph}){cap_sql}{_mil_excl_sql(conn)}{_nt_excl}
                        ORDER BY {_fallback_order} LIMIT 1""",
                    (*params, *pos_params, *cap_params, *order_params)).fetchone()
            if row:
                slots[i] = dict(row)
                used_ids.add(row["id"])

    # [2026-08 버그수정, 신민용 리포트: "국대 화면에서 후보가 나라마다
    # 6명/9명/11명/0명으로 들쭉날쭉하고, 심지어 가상 선수로 통째로
    # 대체될 때가 있다 — 1부 리그 하나만 해도 최소 88명은 있을 텐데"]
    # 위 target_ovr+18 상한을 모든 단계에 무조건 걸었던 게 원인이었다 —
    # 특히 2단계(cn.name=?, "이 나라 자국 리그 소속 선수 전체")는 애초에
    # 그 나라 리그 등급/tier로 이미 적절한 OVR 범위에서 생성된 선수들이라
    # 이 상한이 또 걸릴 이유가 없는데, 걸려 있다 보니 후보 12자리(특히
    # GK가 2번 나오는 등 포지션이 겹치는 자리)를 채울 만큼 남은 후보가
    # 자주 부족해졌다. 이제 2단계는 상한 없이(cap=False) 그 나라 리그
    # 전체를 그대로 쓴다 — 1단계(국적 태그, 세계 어디서든 뛸 수 있어
    # 상한이 필요)와 3·4단계(국적 무관 해외 대타, match_ovr로 이미 근접
    # 매칭 중이라 상한은 안전장치 역할만)는 그대로 상한을 유지한다.
    # [2026-09 재설계, 신민용 요청: "국가 등급은 90+ 선수를 배출할 확률을
    # 결정하는 것이지, OVR 상한이 아니다 — 아주 드물게 E급에서 96~98
    # 같은 괴물이 나오는 것도 가능해야 하고, 그 예외를 막지 않는 게
    # 중요하다"] 1단계(진짜 국적 태그된 선수)는 이제 상한을 안 건다
    # (cap=False로 변경) — 그 나라 국적을 실제로 가진 선수가 우연히
    # 세계 최정상급으로 자랐다면, 그 선수가 그 나라의 에이스로 대표팀에
    # 뽑히는 게 오히려 "황금세대 핵심"이라는 자연스러운 서사다. 2단계
    # (자국 리그 소속 전체)는 원래부터 상한 없음(위 2026-08 버그수정
    # 참고), 3·4단계(국적 태그가 아예 없는 해외 대타 — 그 나라 선수가
    # 진짜로 존재하는 게 아니라 그냥 자리를 채우는 임시 대역)만 여전히
    # target_ovr+18 상한을 유지한다 — 국적과 무관한 필러에 우연히 세계
    # 최정상급이 꽂히는 것까지 허용하면 그건 그 나라의 실제 실력과
    # 무관한 순수 난수 왜곡이라 막는 게 맞다.
    # [2026-09 버그수정, 신민용 리포트: "독일 대표팀에 스페인 사람이
    # 나온다"] 1단계(진짜 국적 태그된 선수)를 nationality 대신
    # true_nationality로 필터하도록 수정 — nationality는 클럽 외국인
    # 쿼터 초과시 강제 전환될 수 있어(_enforce_foreign_quota_worldwide/
    # _enforce_foreign_quota_on_join, 선수를 지우지 않고 국적만 자국으로
    # 바꾸는 방식) 그 흔적이 국가대표 선발에까지 그대로 흘러들어왔다.
    # true_nationality는 선수 생성 시점에 한 번만 정해지고 이후 절대
    # 안 바뀌므로(database.py true_nationality 컬럼 마이그레이션 주석
    # 참고), 이제 국가대표는 항상 "진짜" 그 나라 국적 선수만 1단계에서
    # 뽑힌다.
    # [2026-09 버그수정, 신민용 리포트: "상위권이여도 안뽑히는 애들이
    # 있던데" — 근본원인 조사] 예전엔 각 단계 진입 조건이 "지금까지
    # 채운 슬롯 합계가 min_count(8) 미만이면 다음 단계 실행"이었다 —
    # 슬롯 26개를 합쳐서 하나의 기준으로 본 것. 그런데 GK/CB/CM/ST처럼
    # 슬롯이 여러 개인 포지션이 먼저 다 채워져 합계가 금방 8을 넘어가
    # 버리면, 정작 그 나라에 CAM 태그 선수가 하나도 없어서 못 채운
    # 슬롯 하나만 남아있어도 다음 단계(자국리그/호환포지션/해외)가
    # 아예 실행되지 않고 그 슬롯만 영구히 빈 채로 남았다 — "상위권
    # 선수가 있는데도 그 나라 대표팀이 그 자리만 비어 보이거나, 다른
    # 나라에서 뽑아온 대타가 들어간" 원인. 이제 "아직 안 채워진 슬롯이
    # 하나라도 있으면" 다음 단계를 실행한다(이미 채운 슬롯은 _fill
    # 내부에서 곧바로 건너뛰므로 비용 증가는 미미하다) — 신민용 테스트
    # 케이스 "자국 1부에 적합 선수가 없지만 자국 2부에 있으면 그쪽을
    # 먼저 쓴다"도 이 수정으로 자연히 만족된다(2단계 cn.name=?은 원래
    # 그 나라 리그 전체·부수 무관이었는데, 예전엔 애초에 이 단계까지
    # 못 왔을 뿐).
    #
    # 순서(신민용 확정): ①정확 포지션·진짜 국적 → ②호환 포지션(POSITION_
    # COMPAT)·진짜 국적 → ③정확 포지션·자국 리그(부수 무관) → ④호환
    # 포지션·자국 리그 → ⑤그래도 부족할 때만 해외 대타(대륙 우선 →
    # 전체, target_ovr±상한 유지, 호환 포지션까지 포함해 더 잘 맞는
    # 대타를 찾는다).
    _fill("ap.true_nationality=?", (country,), cap=False)
    if any(s is None for s in slots):
        _fill("ap.true_nationality=?", (country,), cap=False, compat=True)
    if any(s is None for s in slots):
        _fill("cn.name=?", (country,), cap=False)
    if any(s is None for s in slots):
        _fill("cn.name=?", (country,), cap=False, compat=True)
    if any(s is None for s in slots):
        _init_nationality_tables()
        cont = _COUNTRY_CONTINENT.get(country, "")
        _fill("t.current_tier>=2 AND cn.continent=? AND cn.name!=?", (cont, country),
              match_ovr=True, compat=True)
    if any(s is None for s in slots):
        _fill("t.current_tier>=2 AND cn.name!=?", (country,), match_ovr=True, compat=True)
    conn.close()
    return [s for s in slots if s]


# [2026-09 신설 → 같은 세션에서 바로 재설계, 신민용+advisor 확정] 이
# 자리에 있던 get_country_squad_by_group(포지션 그룹별 intl_score 상위
# LIMIT)는 "①번 선발점수 다요소화" 단계에서 intl_engine._build_intl_
# squad_by_group으로 완전히 대체됐다(그룹별 목표 인원 자체는 그대로,
# 순위 기준만 순수 OVR-나이에서 OVR+폼+경험 다요소로 교체 — 폼 추정에
# 필요한 함수들이 intl_engine.py에 있어 그쪽에 두는 게 맞다). 이 자리엔
# 이제 그 다요소 함수가 쓰는 순수 데이터 조회 함수 두 개만 남는다.


# [2026-09 신설, 신민용+advisor 확정 — "①번 선발점수를 다요소화하되
# OVR/폼/경험은 데이터 접근(SQL)이고 실제 점수 계산·정규화는 game_engine/
# intl_engine의 폼 추정 함수들을 재사용해야 한다"] 다요소 선발점수 계산
# 자체는 intl_engine.py(_check_selection과 같은 위치)에 두는 게 맞다 —
# 거기 있는 _intl_form_raw/_normalize_form/_intl_tier_penalty를 그대로
# 재사용해야 "내 선수"와 "AI 선수"가 항상 같은 기준으로 경쟁한다.
# database.py는 아래 두 개의 순수 데이터 조회 함수만 제공하고, 점수
# 계산·정렬은 intl_engine._build_intl_squad_by_group(신설)이 담당한다.
def nt_retired_ids(conn, country):
    """[2026-10-27 국가대표 은퇴] 이 나라 대표팀에서 은퇴한 AI 선수 id 집합(ai_nt_career.retired_year > 0).
    대표팀 국적은 국대 출전 뒤 바뀌지 않으므로 나라별 조회로 충분하다(인덱스 조회). 표가 없으면 빈 집합."""
    try:
        return {r[0] for r in conn.execute(
            "SELECT player_id FROM ai_nt_career WHERE country=? AND retired_year>0", (country,))}
    except Exception:
        return set()


def drop_nt_retired(rows, conn, country):
    """rows(선수 행, "id" 키)에서 이 나라 국대 은퇴 선수를 뺀다 — 군 복무자 제외(drop_military_countries)와
    같은 자리에서 부른다. 은퇴자가 없으면 rows를 그대로 돌려준다(순서 불변)."""
    if not rows:
        return rows
    _ret = nt_retired_ids(conn, country)
    if not _ret:
        return rows
    return [r for r in rows if r["id"] not in _ret]


def get_country_nationals_for_positions(country, positions):
    """positions(포지션 문자열 목록)에 해당하는 이 나라(true_nationality)
    선수 전원을 제한 없이 반환 — 순위/필터링은 호출부(intl_engine) 담당.
    get_country_nationals_for_positions/get_country_squad_players와 같은 스탯 컬럼 구성."""
    if not positions:
        return []
    conn = get_conn()
    pos_ph = ",".join("'%s'" % p for p in positions)
    _stat_cols = ",".join(f"ap.{s}" for s in ALL_STATS)
    rows = conn.execute(
        f"""SELECT ap.id, ap.name, ap.position, ap.ovr, ap.age, ap.peak_ovr, ap.sub_role,
               ap.foot,
                   {_stat_cols},
                   t.name AS club, t.current_tier AS club_tier, cn.name AS club_country
            FROM ai_players ap JOIN teams t ON ap.team_id=t.id
            {_VY_nt_join()}
            WHERE ap.true_nationality=? AND ap.position IN ({pos_ph})""",
        (country,)).fetchall()
    from military_service import drop_military_countries   # [2026-10] 복무 중인 선수는 국대 제외
    rows = drop_military_countries(rows, "club_country")
    rows = drop_nt_retired(rows, conn, country)            # [2026-10-27] 국가대표 은퇴 선수는 국대 제외
    conn.close()
    return [dict(r) for r in rows]


def get_country_nationals_by_position(country, max_age=None):
    """[2026-09 성능, 신민용 리포트: "25·26주차(국제대회) 딜레이가 심하다"]
    위 get_country_nationals_for_positions를 "포지션별로 미리 나눠놓은" 형태로
    한 번에 돌려준다 — {position: [선수dict, ...]}.

    [왜] intl_engine._build_intl_squad_by_group은 한 나라 대표팀을 짤 때
    포지션 그룹(GK/CB/FB/DM/CM/WG/ST…)마다 위 함수를 따로 부른다. 그룹마다
    "핵심 포지션 + 적합도>0인 인접 포지션"을 후보로 넣기 때문에 같은 포지션이
    여러 그룹에 중복으로 들어가고, 그래서 한 나라 국적자 전체가 2~3번씩 거듭
    조회된다(4중 조인 + 30여 컬럼 dict화). 대표팀이 처음 꾸려지는 주차에
    211개국을 한꺼번에 도는데, 실측 프로파일링에서 이 조회만 한 시즌에
    1,316회 5.2초였다(25주차 첫 호출 5.9초의 대부분).

    [결과 불변] 쿼리는 position IN (...) 조건만 빠진 완전히 같은 문장이고,
    실행계획도 같은 인덱스(idx_aiplayers_truenat_pos_ovr)의 한 단계 짧은
    프리픽스를 탄다 — 즉 행 순서가 (position, ovr DESC, rowid)로 동일하다.
    호출부가 포지션별로 꺼내 쓰기만 하면 예전에 받던 목록과 순서까지
    완전히 같다(게임 내 직접 비교로 확인).
    """
    conn = get_conn()
    _stat_cols = ",".join(f"ap.{s}" for s in ALL_STATS)
    if max_age is not None:
        # [2026-12 성능] U-23 올림픽 후보(competition/olympics.build_pool)는 나이 상한 이하만 먼저 쓴다 — 같은 문장에
        # 나이 조건만 더하고, 행 순서는 원래 문장과 같은 인덱스 순서(포지션, OVR 내림차순, id)로 못박는다(위 "결과
        # 불변" 항목의 순서). 나이 판정은 호출부의 (age or 0) <= 상한과 같다.
        rows = conn.execute(
            f"""SELECT ap.id, ap.name, ap.position, ap.ovr, ap.age, ap.peak_ovr, ap.sub_role,
                   ap.foot,
                       {_stat_cols},
                       t.name AS club, t.current_tier AS club_tier, cn.name AS club_country
                FROM ai_players ap JOIN teams t ON ap.team_id=t.id
                {_VY_nt_join()}
                WHERE ap.true_nationality=? AND COALESCE(ap.age, 0) <= ?
                ORDER BY ap.position, ap.ovr DESC, ap.id""",
            (country, max_age)).fetchall()
    else:
        rows = conn.execute(
            f"""SELECT ap.id, ap.name, ap.position, ap.ovr, ap.age, ap.peak_ovr, ap.sub_role,
               ap.foot,
                   {_stat_cols},
                   t.name AS club, t.current_tier AS club_tier, cn.name AS club_country
            FROM ai_players ap JOIN teams t ON ap.team_id=t.id
            {_VY_nt_join()}
            WHERE ap.true_nationality=?""",
            (country,)).fetchall()
    # [2026-10 병역 시스템] 복무 중(군팀 소속)인 선수는 국가대표에 안 뽑힌다.
    from military_service import drop_military_countries
    rows = drop_military_countries(rows, "club_country")
    rows = drop_nt_retired(rows, conn, country)            # [2026-10-27] 국가대표 은퇴 선수는 국대 제외
    conn.close()
    out: dict = {}
    for r in rows:
        d = dict(r)
        out.setdefault(d["position"], []).append(d)
    return out


def get_country_nationals_shortlist(country, per_pos):
    """[2026-12 성능] get_country_nationals_by_position(country)에서 포지션마다 OVR 상위 per_pos명만 남긴 것과 같은
    결과 — {position: [선수dict, ...]}(목록은 OVR 내림차순, 같은 OVR은 원래 행 순서).

    [왜] 국가대표 v4 후보(intl_engine._v4_candidates)와 선발 지표(_intl_metrics_for_country)는 포지션별 OVR 상위
    _INTL_SEL_SHORTLIST_PER_POS(40)명만 쓰는데, 원래 함수는 그 나라 국적자 전원(브라질 5천여 명)을 스탯 30여 컬럼까지
    읽어 dict로 만들었다 — 네이션스 예선 명단 날 188개국 처리의 약 4분의 1.
    [결과 동일] ① 가벼운 조회(id·포지션·OVR·소속 나라)를 원래 문장과 같은 조인·조건·같은 인덱스 순서(포지션, OVR
    내림차순, id — idx_aiplayers_truenat_pos_ovr, 원래 함수 주석 참고)로 읽고 ② 원래와 같은 제외(군 복무·국대 은퇴)를
    한 뒤 ③ 포지션별로 OVR 내림차순 안정 정렬해 상위 per_pos명을 고르고 ④ 그 선수들만 원래 문장(컬럼 동일)으로
    다시 읽어 같은 dict를 만든다. 호출부는 어차피 포지션별로 OVR 내림차순 안정 정렬 후 상위 per_pos명을 쓰므로
    받는 목록·순서·내용이 원래와 같다."""
    conn = get_conn()
    _join = _VY_nt_join()
    light = conn.execute(
        f"""SELECT ap.id, ap.position, ap.ovr, cn.name AS club_country
            FROM ai_players ap JOIN teams t ON ap.team_id=t.id
            {_join}
            WHERE ap.true_nationality=?
            ORDER BY ap.position, ap.ovr DESC, ap.id""",
        (country,)).fetchall()
    from military_service import drop_military_countries
    light = drop_military_countries(light, "club_country")
    light = drop_nt_retired(light, conn, country)
    by_pos: dict = {}
    for r in light:
        by_pos.setdefault(r["position"], []).append(r)
    keep_ids = []
    order: dict = {}
    for _pos, lst in by_pos.items():
        top = sorted(lst, key=lambda r: -(r["ovr"] or 0))[:per_pos]
        order[_pos] = [r["id"] for r in top]
        keep_ids.extend(order[_pos])
    full: dict = {}
    if keep_ids:
        _stat_cols = ",".join(f"ap.{s}" for s in ALL_STATS)
        for i in range(0, len(keep_ids), 900):
            ch = keep_ids[i:i + 900]
            ph = ",".join("?" * len(ch))
            for r in conn.execute(
                    f"""SELECT ap.id, ap.name, ap.position, ap.ovr, ap.age, ap.peak_ovr, ap.sub_role,
                           ap.foot,
                               {_stat_cols},
                               t.name AS club, t.current_tier AS club_tier, cn.name AS club_country
                        FROM ai_players ap JOIN teams t ON ap.team_id=t.id
                        {_join}
                        WHERE ap.true_nationality=? AND ap.id IN ({ph})""",
                    (country, *ch)):
                full[r["id"]] = dict(r)
    conn.close()
    out: dict = {}
    for _pos, ids in order.items():
        out[_pos] = [full[i] for i in ids if i in full]
    return out


def get_player_total_intl_appearances(player_ids):
    """player_ids 각각의 역대(전 대회 합산) 국가대표 통산 출전 횟수 —
    intl_squad.appearances를 player_id로 묶어 합산한다. 다요소 선발점수의
    "대표팀 경험" 항목용(intl_engine._intl_experience_score가 이 값을
    포화함수에 넣는다)."""
    if not player_ids:
        return {}
    global _INTL_APPS_TOTAL_CACHE
    if _INTL_APPS_TOTAL_CACHE is None:
        # 전체를 한 번만 훑어 player_id별 합계를 만들어 둔다 — 예전 쿼리와
        # 같은 행을 같은 정수 합으로 더하므로 값이 완전히 같다(SUM은 순서
        # 무관). intl_squad에 쓰기가 들어오면 즉시 무효화된다.
        conn = get_conn()
        from competition.olympics import olympic_tournament_ids as _oly_tids
        _oly = _oly_tids(conn)   # [2026-10] U-23 올림픽 출전은 A매치 경험이 아니다
        rows = conn.execute(
            "SELECT player_id, SUM(appearances) AS total FROM intl_squad "
            "GROUP BY player_id" if not _oly else
            "SELECT player_id, SUM(appearances) AS total FROM intl_squad "
            f"WHERE tournament_id NOT IN ({','.join(str(int(i)) for i in sorted(_oly))}) "
            "GROUP BY player_id").fetchall()
        conn.close()
        _INTL_APPS_TOTAL_CACHE = {r["player_id"]: (r["total"] or 0) for r in rows}
    _m = _INTL_APPS_TOTAL_CACHE
    # 예전 반환값과 동일: intl_squad에 행이 있는 선수만 키로 들어간다.
    return {pid: _m[pid] for pid in dict.fromkeys(player_ids) if pid in _m}


def _my_player_intl_slot(tournament_id, country):
    """[2026-08 신설, 신민용 확정: "내가 뽑히면 나를 포함해서 인원을 뽑는 거고,
    내가 없으면 날 제외하고 인원을 뽑아야지"] 이 대회(tournament_id)에서
    이 나라(country) 대표팀에 '내 선수'가 실제로 발탁됐는지 판정해서,
    발탁됐으면 내 포지션을, 아니면 None을 돌려준다.

    intl_tournaments의 my_nat(내가 고른 나라)과 my_selected(1=선발,
    0=미선발, 2=예선 진출 실패)로 판정한다 — my_selected가 1일 때만
    내가 그 26인 엔트리의 한 자리를 실제로 차지한다.

    내 선수는 ai_players가 아니라 my_player 표에 따로 있어서 AI 26인 풀을
    뽑는 쿼리에는 절대 안 잡힌다. 그래서 이 판정 없이 26명을 그대로 뽑으면
    "AI 26 + 나 = 27"이 되어 엔트리가 한 명 늘어난다 — 호출부는 이 결과로
    뽑을 인원을 25로 줄이고 내 포지션 자리를 하나 비워둔다."""
    try:
        conn = get_conn()
        trow = conn.execute(
            "SELECT my_nat, my_selected FROM intl_tournaments WHERE id=?",
            (tournament_id,)).fetchone()
        if not trow or (trow["my_nat"] or "") != country or trow["my_selected"] != 1:
            conn.close()
            return None
        prow = conn.execute("SELECT position FROM my_player WHERE id=1").fetchone()
        conn.close()
        return (prow["position"] if prow else None) or "CM"
    except sqlite3.OperationalError:
        # 구버전 세이브 등 컬럼이 없으면 예전처럼 전원 AI로 뽑는다.
        return None


# [2026-09 신설, 신민용 요청: "국가 등급 = 90+ 선수를 얼마나 많이/자주
# 배출하는가를 결정하는 확률이지, 국가 등급 = OVR 상한은 아니다"] 등급별
# "이 나라 국적으로 현재 90+ OVR을 가진 선수가 최대 몇 명까지 동시에
# 존재할 수 있는가"(_INTL_BREAKOUT_MAX_COUNT)와, "그 인원이 0→1, 1→2...
# 로 하나씩 늘 때마다(국제대회를 새로 치를 때마다 한 번씩 굴림) 몇 %
# 확률로 실제로 늘어나는가"(_INTL_BREAKOUT_STEP_PROB, 인덱스=지금 인원수)
# — 신민용이 명시한 핵심 원칙 두 가지를 그대로 구현한다: (1) 다음 단계로
# 갈 확률이 그 앞 단계보다 항상 낮다(0→1보다 1→2가 항상 희귀) (2) 0→1도
# "높으면 안 됨"(무조건 1명이 생기면 안 되므로) — 그래서 가장 관대한
# B급도 30%(매 대회 굴려서 30%면 여러 대회를 거쳐야 비로소 "여러 명"이
# 쌓이는 속도이지 "항상 있다"가 절대 아니다).
# S/A급은 이 표에 없다 — 이미 tier1 OVR_RANGES 자체가 90대 이상을
# 정상적으로 포함하므로(그 등급 클럽에서 뛰면 자연스럽게 90+가 나옴)
# 별도 확률 장치가 필요 없다. [2026-09 확정, 신민용 재확인] 이 최대
# 인원/단계확률 표는 여러 차례 재검토를 거쳐 최종 확정 — 더는 안 바뀜.
# [2026-10 신설, 신민용 확정: "플레이어가 OVR을 건들면 그 선수는 OVR 제한 계산에서 빠져야
# 한다 — 편집으로 자리를 새로 차지하지 않는다"] 나라별 자리 계산(_apply_intl_breakout 인원,
# ai_lifecycle._enforce_intl_breakout_caps 정원, _ensure_top_grade_star_floor 95+ 최소 1명)에서
# 쓰는 OVR. 편집 안 한 선수 = 현재 OVR. 편집한 선수 = min(편집 전 OVR, 현재 OVR) — 편집으로
# 오른 몫은 세지 않고, 내리거나 노화로 기준선 아래가 되면 자리를 반납한다. 예: 70→100은 0자리,
# 92→100은 90+ 1자리(95+ 아님), 92→100→노화 87은 반납. 편집 전 값을 모르는 기존 세이브
# 편집 선수는 0(제외). 항상 ≤ 현재 OVR이라 "ovr>=?" 인덱스 조건과 같이 써도 된다.
CAP_COUNT_OVR_SQL = ("(CASE WHEN COALESCE(ovr_user_locked,0)=0 THEN ovr "
                     "WHEN edited_original_ovr IS NULL THEN 0 "
                     "ELSE MIN(edited_original_ovr, ovr) END)")


def cap_count_ovr(ovr, locked, edited_original_ovr):
    """CAP_COUNT_OVR_SQL의 파이썬 버전."""
    if not locked:
        return ovr or 0
    if edited_original_ovr is None:
        return 0
    return min(edited_original_ovr, ovr or 0)


_INTL_BREAKOUT_MAX_COUNT = {"B": 5, "C": 3, "D": 2, "E": 1, "F": 1}
_INTL_BREAKOUT_STEP_PROB = {
    "B": (0.30, 0.18, 0.10, 0.05, 0.02),
    "C": (0.15, 0.06, 0.02),
    "D": (0.07, 0.02),
    "E": (0.025,),
    "F": (0.012,),
}
# [2026-09 재설계 2차, 신민용 최종 확정] 이 시스템 전체가 보는 "등급"은
# **국가(국대) 등급**이지 리그 등급이 아니다 — get_country_league_grade
# (리그 세부 조정이 들어간, cn.grade와 달라질 수 있는 값)가 아니라
# constants.get_country_grade(FIFA 랭킹 기반 국대 등급, countries.grade와
# 동일 산식)를 써야 한다. 이 등급 체계엔 애초에 "SS"가 없다(_grade_
# from_rank 참고 — S/A/B/C/D/E/F 7단계뿐, S가 랭크1~10 최상위).
#
# [2026-09 재설계 2차, 신민용 최종 확정 — "95~99 이상은 B는 3%, C는
# 0.1%, D는 0.01%, E는 0.005%, F는 0.001%로 뜨는 거지, 이 등급은 리그
# 등급이 아닌 국가 등급을 말하는거고"] 등급별 목표 OVR "달성 가능 범위"
# 자체를 명시적 상한으로 못박는다(더는 등급을 초월하는 "천재 예외"가
# 없다 — 그 역할은 이제 각 등급 자체의 최상단 구간이 담당한다):
#   B: 90~99 (상단 95~99가 3%)   C: 85~97 (상단 93~97이 0.1%)
#   D: 80~95 (상단 91~95가 0.01%)   E: 75~90 (상단 86~90이 0.005%)
#   F: 70~85 (상단 81~85가 0.001%)
# 각 등급 범위의 "상단 5칸"에 위 확률을 걸고, 나머지(하단, 기준선부터
# 상단 시작 전까지)가 나머지 확률을 균등하게 나눠 갖는 2밴드 구조 —
# weights는 합이 1일 필요 없이 상대 비율이므로 그대로 튜플에 넣는다.
_INTL_BREAKOUT_FLOOR = {"B": 90, "C": 85, "D": 80, "E": 75, "F": 70}
# [2026-10 개정, 신민용 확정] B만 "일반 92~96 / 천재 97~99"로 올린다.
# 예전 B(90~94 97% / 95~99 3%)는 브레이크아웃 1회당 95+가 약 3%뿐이라,
# 한국처럼 클럽 성장 경로(K리그1 팀 상한 82)가 막힌 B국가는 95+가 사실상
# 100년에 1번 꼴이었다(60년간 0명 리포트와 일치). 목적은 97~99를 늘리는 게
# 아니라 95~96을 B에서도 현실적으로 만드는 것 — 천재 구간 3%는 그대로,
# 발생 확률(_INTL_BREAKOUT_STEP_PROB)·90+ 최대 인원(5명)·기준선(90)·
# 감쇠비(0.90)도 그대로다. 변경 후 브레이크아웃 1회당 95+ 약 36%.
# C~F는 변경 없음. 10시즌 헤드리스로 B 26개국 95+ 분포를 보고 재판단.
_INTL_BREAKOUT_BAND_WEIGHTS = {
    "B": ((92, 96, 0.97), (97, 99, 0.03)),
    "C": ((85, 92, 0.999), (93, 97, 0.001)),
    "D": ((80, 90, 0.9999), (91, 95, 0.0001)),
    "E": ((75, 85, 0.99995), (86, 90, 0.00005)),
    "F": ((70, 80, 0.99999), (81, 85, 0.00001)),
}

# [2026-09 추가, 신민용 지적: "밴드 선택 확률(main vs breakout)만 등급별로
# 차등화돼 있고, 정작 그 밴드 '안에서' 몇 OVR이 뽑히는지는 random.randint라
# 완전 균등이다 — 그러면 C등급(가나·남아공·보스니아급) 국가에서 85와
# 92(그 등급 최상단)가 똑같은 빈도로 나온다는 뜻이라 부자연스럽다"] 밴드
# 하한(lo)이 가장 흔하고 상한(hi)으로 갈수록 기하급수적으로 희귀해지는
# 가중치로 바꾼다. 등급이 낮을수록(국가 재능 풀이 얕을수록) 감쇠비를 더
# 가파르게 둔다 — "C는 완만하게 내려가고, D는 그보다 조금 더, E/F는 훨씬
# 가파르게"라는 요청 그대로. ratio가 1에 가까울수록 완만(거의 균등에
# 가까움), 0에 가까울수록 급격(하한에 쏠림). main band·breakout band
# 양쪽 다 이 원리를 그대로 적용한다(위 계층 구조 예시의 "93이 상대적으로
# 흔하고 97이 극희귀"도 같은 원리이므로 밴드별로 다른 ratio를 따로 둘
# 필요가 없다).
_INTL_BREAKOUT_DECAY_RATIO = {"B": 0.90, "C": 0.86, "D": 0.78, "E": 0.70, "F": 0.62}


def _decayed_band_ovr(lo, hi, ratio):
    """[lo, hi] 구간에서 lo가 가장 흔하고 hi로 갈수록 ratio배씩(0<ratio<1)
    희귀해지는 가중치로 정수 OVR 하나를 뽑는다. ratio가 작을수록(등급이
    낮을수록) 상단이 더 급격히 희귀해진다 — ratio=1이면 기존과 동일한
    완전 균등이 된다(회귀 시 안전한 폴백)."""
    n = hi - lo + 1
    if n <= 1 or ratio >= 1.0:
        return random.randint(lo, hi)
    weights = [ratio ** i for i in range(n)]
    offset = random.choices(range(n), weights=weights, k=1)[0]
    return lo + offset


# [2026-10 관찰 전용] _apply_intl_breakout이 실제로 올린 선수 기록 — [국가, 등급, 선수 id,
# 전 OVR, 후 OVR, 목표 OVR, 나이]. 게임 로직은 읽지 않는다(tools/manager_growth_longrun.py가 읽음).
INTL_BREAKOUT_LOG = []


def _apply_intl_breakout(country, picked):
    """[2026-09 신설] get_or_create_intl_squad가 이 나라 대표팀을 이번
    대회에서 "처음" 확정할 때 딱 한 번 호출한다 — 위 표 참고. 이 나라
    국적으로 현재 세계 어디서든(소속 클럽 무관) 이미 이 등급의 기준선
    (_INTL_BREAKOUT_FLOOR) 이상인 선수가 몇 명인지 세어(그 나라의 "지금
    실제 재능 풀" 상태), 아직 등급별 한계치(_INTL_BREAKOUT_MAX_COUNT)
    밑이면 그 단계의 확률만큼 한 명을 새로 "브레이크아웃"시킨다 —
    대상은 이번에 실제로 뽑힌 대표팀 후보(picked) 중 아직 이 기준선
    미만인 선수 중 OVR이 가장 높은 1명("이미 그 나라 에이스급인 선수가
    진짜 세계적 스타로 성장한다"는 서사에 맞음).
    rescale_ai_player_to_target_ovr(기존 함수, 스탯을 평행이동시켜 그
    선수 고유의 강약 분포는 유지한 채 OVR만 목표치로 맞춤)로 실제
    ai_players 테이블에 영구 반영한다 — 클럽 경기에도 그대로 적용되는
    진짜 성장이지, 이 화면에서만 보이는 눈속임이 아니다. 등급이 표에
    없으면(S/A) 아무 것도 안 한다.

    [2026-09 버그수정, 신민용 확정: "이 등급은 리그 등급이 아닌 국가
    등급을 말하는거고"] 예전엔 get_country_league_grade(리그 세부조정이
    들어간, 국대 등급과 달라질 수 있는 값)를 썼는데 — 이 시스템은 애초에
    "국제대회 소집" 맥락이라 국대 등급(FIFA 랭킹 기반, get_country_grade)
    이 맞다. 이 체계엔 SS가 없다(S/A/B/C/D/E/F 7단계뿐)."""
    from constants import get_country_grade
    grade = get_country_grade(country)
    step_probs = _INTL_BREAKOUT_STEP_PROB.get(grade)
    if not step_probs:
        return
    max_count = _INTL_BREAKOUT_MAX_COUNT.get(grade, 0)
    floor = _INTL_BREAKOUT_FLOOR.get(grade, 90)
    import constants as _C_bo
    if getattr(_C_bo, "INTL_BREAKOUT_POTENTIAL_ONLY", False):
        _apply_intl_breakout_potential(country, grade, picked, step_probs, max_count, floor)
        return
    conn = get_conn()
    # [2026-09 수정, 위 true_nationality 컬럼 주석 참고] "이 나라의 지금
    # 실제 재능 풀"은 진짜 국적 기준이어야 하므로 true_nationality로 센다.
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM ai_players WHERE true_nationality=? AND ovr>=? "
        f"AND {CAP_COUNT_OVR_SQL}>=?",   # [2026-10] 편집으로 오른 몫은 자리로 안 셈
        (country, floor, floor)).fetchone()
    conn.close()
    cur_count = row["n"] if row else 0
    if cur_count >= max_count or cur_count >= len(step_probs):
        return
    if random.random() >= step_probs[cur_count]:
        return
    # 밴드 가중 추첨(등급별 기준선 근처 종형분포 + 97~99 천재 예외) 후,
    # 그 구간 안에서도 하한이 가장 흔하고 상한으로 갈수록 등급별 감쇠비로
    # 희귀해지는 하향 분포로 뽑는다(균일 추첨 아님 — 위 _INTL_BREAKOUT_
    # DECAY_RATIO 정의부 참고).
    bands = _INTL_BREAKOUT_BAND_WEIGHTS.get(grade)
    weights = [w for _, _, w in bands]
    lo, hi, _ = random.choices(bands, weights=weights, k=1)[0]
    target_ovr = _decayed_band_ovr(lo, hi, _INTL_BREAKOUT_DECAY_RATIO.get(grade, 0.8))
    candidates = sorted(
        (r for r in picked if (r.get("ovr") or 0) < floor),
        key=lambda r: -(r.get("ovr") or 0))
    if not candidates:
        return
    # [2026-09 신설, 신민용 요청: "OVR 한도에 사용자가 변경한 경우는
    # 예외처리 했나?"] rescale_ai_player_to_target_ovr 정의부 주석 참고 —
    # "쉬움 난이도" 편집창으로 사용자가 직접 맞춘 선수(ovr_user_locked=1)는
    # 자동 승격 대상에서 제외한다. picked의 SELECT에 이 컬럼이 없어서
    # 후보 id만 모아 한 번 더 가볍게 조회한다.
    _cand_ids = [r["id"] for r in candidates]
    _ph = ",".join("?" * len(_cand_ids))
    conn_lk = get_conn()
    _locked_ids = {r["id"] for r in conn_lk.execute(
        f"SELECT id FROM ai_players WHERE id IN ({_ph}) AND ovr_user_locked=1",
        _cand_ids).fetchall()}
    conn_lk.close()
    candidates = [r for r in candidates if r["id"] not in _locked_ids]
    if not candidates:
        return
    chosen = candidates[0]
    # [2026-10 신설] 국적별 OVR 상한(NAT_OVR_CEILING) — 브레이크아웃 목표도 그 상한까지만.
    # 상한이 이미 이 선수 현재 OVR 이하면 이번 브레이크아웃은 없다(깎지 않는다).
    _nat_ceil = nat_ovr_ceiling(country, chosen["id"])
    if _nat_ceil is not None:
        if _nat_ceil <= (chosen.get("ovr") or 0):
            return
        target_ovr = min(target_ovr, _nat_ceil)
    delta, before_ovr, after_ovr = rescale_ai_player_to_target_ovr(chosen["id"], target_ovr)
    if delta:
        chosen["ovr"] = after_ovr
    # [2026-10 신설, 신민용 확정 — 실험 스위치] 브레이크아웃을 잠재력·최고점 상승으로도
    # 인정한다. 예전엔 현재 OVR만 올라가서(잠재력·최고점은 그대로) 25세 이하는 다음 성장
    # 단계가 옛 잠재력 쪽으로, 30세 진입 땐 노화가 옛 최고점 기준으로 되돌렸다(실측: 93 →
    # 89 / 30세 93 → 87~89, 10시즌 한국 브레이크아웃 1회가 다음 해 84/87로 원복).
    # 켜면 potential_ovr·peak_ovr = max(기존, 목표 OVR) — 낮추지는 않는다. 인원 상한
    # (_INTL_BREAKOUT_MAX_COUNT / _enforce_intl_breakout_caps)은 그대로.
    from constants import INTL_BREAKOUT_PERSIST_ENABLED as _bp_on
    if delta and _bp_on:
        conn_bp = get_conn()
        conn_bp.execute(
            "UPDATE ai_players SET potential_ovr=MAX(COALESCE(potential_ovr,0), ?), "
            "peak_ovr=MAX(COALESCE(peak_ovr,0), ?) WHERE id=?",
            (int(target_ovr), int(target_ovr), chosen["id"]))
        conn_bp.commit()
        conn_bp.close()
    # [관찰 전용] 누가 언제 브레이크아웃했는지 — 검증 도구가 시즌마다 읽고 비운다.
    if delta:
        INTL_BREAKOUT_LOG.append([country, grade, int(chosen["id"]), int(before_ovr),
                                  int(after_ovr), int(target_ovr), chosen.get("age")])


def intl_breakout_slot_count(country, floor, conn=None):
    """[2026-12 B+C안] 이 나라의 브레이크아웃 정원 사용 인원(가안) — constants.INTL_BREAKOUT_POTENTIAL_ONLY 참고.
    현재 OVR이 기준선 이상(편집으로 오른 몫은 CAP_COUNT_OVR_SQL로 제외 — 예전 조건 그대로)이거나,
    브레이크아웃 수혜자(intl_breakout_year>0)이면서 INTL_BREAKOUT_RESERVE_AGE 이하·잠재력 기준선 이상인
    선수(편집 선수·가상 유스 제외) 수. 선수 한 명을 OR 조건 하나로 판정하므로 두 조건을 다 만족해도 한 번만 센다."""
    import constants as _C_bo
    own = conn is None
    if own:
        conn = get_conn()
    try:
        _vy_sql = ""
        try:
            from youth import virtual_youth as _VY_bo
            _vy_sql = _VY_bo.and_not_vp(conn, "team_id")
        except Exception:
            _vy_sql = ""
        # [2026-12-19 가문] 가족 표에 연결된 AI 선수(모든 세대 후손)는 국가 등급별 정원에서 세지 않는다
        _fam_sql = ""
        try:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='family_members'").fetchone():
                _fam_sql = " AND id NOT IN (SELECT ai_player_id FROM family_members WHERE ai_player_id IS NOT NULL)"
        except Exception:
            _fam_sql = ""
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM ai_players WHERE true_nationality=? AND ("
            f"(ovr>=? AND {CAP_COUNT_OVR_SQL}>=?) OR "
            "(COALESCE(intl_breakout_year,0)>0 AND age<=? AND COALESCE(potential_ovr,0)>=? "
            "AND COALESCE(ovr_user_locked,0)=0"
            f"{_vy_sql})){_fam_sql}",
            (country, floor, floor, int(_C_bo.INTL_BREAKOUT_RESERVE_AGE), floor)).fetchone()
        return int(row[0]) if row else 0
    finally:
        if own:
            conn.close()


def _apply_intl_breakout_potential(country, grade, picked, step_probs, max_count, floor):
    """[2026-12 B+C안, 신민용 확정] 잠재력만 올리는 브레이크아웃 — constants.INTL_BREAKOUT_POTENTIAL_ONLY 참고.
    확률(_INTL_BREAKOUT_STEP_PROB)·최대 인원·목표 분포(밴드·감쇠비)·국적 상한(NAT_OVR_CEILING)은 예전과 같다.
    바뀌는 것: 정원 계산(가안 — 수혜자 잠재력 예약 포함), 대상(성장기 나이·아직 수혜 안 받은 선수),
    적용(잠재력만 + 수혜 연도 표시)."""
    import constants as _C_bo
    cur_count = intl_breakout_slot_count(country, floor)
    if cur_count >= max_count or cur_count >= len(step_probs):
        return
    if random.random() >= step_probs[cur_count]:
        return
    bands = _INTL_BREAKOUT_BAND_WEIGHTS.get(grade)
    weights = [w for _, _, w in bands]
    lo, hi, _ = random.choices(bands, weights=weights, k=1)[0]
    target_ovr = _decayed_band_ovr(lo, hi, _INTL_BREAKOUT_DECAY_RATIO.get(grade, 0.8))
    _max_age = int(_C_bo.INTL_BREAKOUT_MAX_AGE)
    pre = [r for r in picked if (r.get("ovr") or 0) < floor]   # 나이는 아래 DB 값으로 판정
    if not pre:
        return
    # 잠금(편집)·잠재력은 picked에 없을 수 있어 한 번 더 가볍게 조회한다(예전 경로와 같은 방식).
    _ids = [r["id"] for r in pre]
    _ph = ",".join("?" * len(_ids))
    conn = get_conn()
    info = {r["id"]: (int(r["ovr_user_locked"] or 0), int(r["potential_ovr"] or 0), int(r["intl_breakout_year"] or 0),
                      int(r["ovr"] or 0), r["age"])
            for r in conn.execute(
                "SELECT id, ovr_user_locked, potential_ovr, intl_breakout_year, ovr, age FROM ai_players "
                f"WHERE id IN ({_ph})", _ids).fetchall()}
    _yr_row = conn.execute("SELECT current_year FROM season_state WHERE id=1").fetchone()
    conn.close()
    _year = int(_yr_row[0]) if (_yr_row and _yr_row[0]) else 1
    # 이미 수혜를 받은 선수(정원 예약 중이거나 예약이 끝난 선수)에게는 다시 주지 않는다.
    cands = [r for r in pre
             if r["id"] in info and info[r["id"]][0] == 0 and info[r["id"]][2] == 0
             and info[r["id"]][4] is not None and int(info[r["id"]][4]) <= _max_age]
    if not cands:
        return
    cands.sort(key=lambda r: -(info[r["id"]][3]))   # DB 현재 OVR 높은 순 — 예전 경로와 같은 "명단 최고 OVR"
    chosen = cands[0]
    pid = chosen["id"]
    _lk, old_pot, _ib, cur_ovr, cur_age = info[pid]
    _nat_ceil = nat_ovr_ceiling(country, pid)
    if _nat_ceil is not None:
        target_ovr = min(target_ovr, _nat_ceil)
    # 잠재력은 낮추지 않는다(자연 잠재력이 목표보다 높으면 그대로) — 수혜 표시는 항상 남겨 정원 한 자리를 예약한다.
    new_pot = max(old_pot, int(target_ovr))
    conn = get_conn()
    conn.execute("UPDATE ai_players SET potential_ovr=?, intl_breakout_year=? WHERE id=?", (new_pot, _year, pid))
    conn.commit()
    conn.close()
    # [관찰 전용] 예전 7칸 형식 유지(전·후 OVR은 같은 값) + 끝에 전·후 잠재력 2칸 추가.
    INTL_BREAKOUT_LOG.append([country, grade, int(pid), int(cur_ovr), int(cur_ovr), int(target_ovr),
                              cur_age, int(old_pot), int(new_pot)])


def _intl_inherit_source(conn, trow, country):
    """[2026-12-25] 그 본선이 명단을 이어받을 예선 — 그 나라 명단이 있는 intl_squad 행(없으면 None).
    월드컵 = 같은 해 월드컵 예선, 유로 = 같은 해 유로 예선, 네이션스컵 = **전년도** 같은 대륙 네이션스 예선.
    지역컵·평가전 등 그 밖의 대회는 예전 그대로(같은 해의 월드컵·대륙컵 예선)."""
    from constants import EURO_NAME, is_nations_finals_year
    kind, year, cont = trow["kind"], trow["year"], trow["continent"] or ""
    kinds, qyear, extra, args = ("wc_qual", "cont_qual"), year, "", []
    if kind == "world":
        kinds = ("wc_qual",)
    elif kind == "continent":
        kinds = ("cont_qual",)
        if trow["name"] == EURO_NAME:
            extra, args = " AND t.name LIKE ?", [f"%{EURO_NAME}%"]
        else:
            if is_nations_finals_year(year):
                qyear = year - 1
            extra, args = " AND t.name NOT LIKE ?", [f"%{EURO_NAME}%"]
        if cont:
            extra += " AND COALESCE(t.continent,'') IN (?, '')"
            args.append(cont)
    return conn.execute(
        f"""SELECT s.tournament_id FROM intl_squad s
            JOIN intl_tournaments t ON t.id = s.tournament_id
            WHERE t.year=? AND t.kind IN ({",".join("?" * len(kinds))}) AND s.country=?{extra}
            ORDER BY t.id DESC LIMIT 1""",
        (qyear, *kinds, country, *args)).fetchone()


def _intl_ineligible(conn, ids, country):
    """[2026-12-25] ids 중 지금 국대에 뽑을 수 없는 선수(병역 복무 중·국가대표 은퇴) — 새 선발과 같은 규칙."""
    if not ids:
        return set()
    from military_service import drop_military_countries
    rows = conn.execute(
        f"""SELECT ap.id, cn.name AS club_country FROM ai_players ap JOIN teams t ON ap.team_id=t.id
            {_VY_nt_join()}
            WHERE ap.id IN ({",".join("?" * len(ids))})""", list(ids)).fetchall()
    ok = drop_nt_retired(drop_military_countries(rows, "club_country"), conn, country)
    return {r["id"] for r in rows} - {r["id"] for r in ok}


def get_or_create_intl_squad(tournament_id, country, avg_ovr, positions):
    """[2026-08 신설, 신민용 요청: "예선전 때 뽑은 애들 그대로 본선까지
    가는거야 — 지금은 경기할 때마다 국대 26명이 매번 새로 뽑힌다, 이러면
    안돼"] 이 대회(tournament_id)에서 이 나라(country)가 이미 26인을
    뽑아둔 적이 있으면(intl_squad 테이블) 그 명단을 그대로 재사용하고,
    없으면 이번에 처음 intl_engine._build_intl_squad_by_group으로 뽑아서
    고정 저장한다
    — 조별리그에서 만났든 결승에서 다시 만났든, 같은 대회 안에서는
    항상 같은 26명이다. tournament_id 기반이라 월드컵뿐 아니라 유로/
    AFCON/지역컵 등 모든 국제대회에 동일하게 적용된다.
    [2026-09 수정] positions 인자는 하위호환을 위해 계속 받지만 더는
    쓰이지 않는다(예전엔 고정 포지션 슬롯 리스트였으나, 이제 26인 선발
    자체는 constants.INTL_SQUAD_GROUP_QUOTA 기준 — get_country_squad_
    by_group 주석 참고). 호출부(intl_engine._pick_intl_starters 등)는
    여전히 _INTL_MATCHDAY_FULL_POS를 넘기고 있으며, 그건 그대로 두 번째
    용도(_pick_intl_starters가 26인 풀에서 실제 포메이션 슬롯에 주전을
    배치할 때)에 계속 쓰인다 — 이 함수 자체의 26인 "선발"과는 이제 무관.

    반환: get_country_squad_players와 동일한 필드 구성 + "appearances"
    (이 대회에서 실제 라인업에 포함된 횟수, 처음 뽑히면 전부 0).

    [2026-08 신설, 신민용 요청: "예선전 때 뽑은 애들 그대로 본선까지
    가는거야 — 2002년 예선이랑 2002년 월드컵 본선은 한 세트다"]
    월드컵/유로는 예선(kind='wc_qual'/'cont_qual')과 본선(kind='world'
    /'continent')이 intl_tournaments의 서로 다른 row(=다른
    tournament_id)라서, 이 대회에 아직 26인이 없을 때 곧장 새로 뽑아
    버리면 예선 때 고정해둔 명단이 본선에서 하나도 안 이어지고 통째로
    다시 뽑히는 빈틈이 있었다. 새로 뽑기 전에 "같은 해(year)에 이미
    치른 이 나라의 예선 intl_squad"가 있는지 먼저 확인해서, 있으면 그
    26명의 player_id를 그대로 복사해 이 대회에도 고정한다(포지션 등은
    ai_players에서 다시 조회하므로 재조회 없이 id만 옮겨도 안전) —
    조별리그에서 만났든 결승에서 다시 만났든 같은 대회 안에서는 항상
    같은 26명이라는 기존 원칙이 예선→본선 경계에서도 그대로 이어진다.
    이 대회 자기 자신이 예선(kind가 'wc_qual'/'cont_qual')이면 물려받을
    상위 예선이 없으므로 이 조회 자체를 건너뛴다."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT player_id, appearances, starter FROM intl_squad WHERE tournament_id=? AND country=?",
        (tournament_id, country)).fetchall()
    if rows:
        ids = [r["player_id"] for r in rows]
        appear_by_id = {r["player_id"]: r["appearances"] for r in rows}
        starter_by_id = {r["player_id"]: r["starter"] for r in rows}
        placeholders = ",".join("?" * len(ids))
        _stat_cols = ",".join(f"ap.{s}" for s in ALL_STATS)
        # [안전장치] 대회가 여러 시즌에 걸쳐 안 끝나는 극단적인 경우
        # (은퇴 등으로) 명단 선수가 사라졌을 수 있어 다시 조회해 존재
        # 확인 — 그런 선수는 그냥 명단에서 조용히 빠진다(재선발 안 함,
        # 실제로도 대회 도중 대표팀이 26인 미만으로 남는 일은 흔하다).
        prows = conn.execute(
            f"""SELECT ap.id, ap.name, ap.position, ap.ovr, ap.age, ap.foot, ap.sub_role, {_stat_cols},
                       t.name AS club, t.current_tier AS club_tier, cn.name AS club_country
                FROM ai_players ap JOIN teams t ON ap.team_id=t.id
                {_VY_nt_join()}
                WHERE ap.id IN ({placeholders})""", ids).fetchall()
        conn.close()
        result = [dict(r) for r in prows]
        for r in result:
            r["appearances"] = appear_by_id.get(r["id"], 0)
            r["starter"] = starter_by_id.get(r["id"], 0)
        # [2026-08 신설] 이 대회 명단이 이미 26인으로 고정된 뒤에 내가
        # 발탁될 수도 있다(예선 명단이 먼저 만들어지고, 그 다음에 내가
        # 그 나라를 골라 선발되는 순서). 그러면 "AI 26 + 나 = 27"이 되므로
        # 여기서 실제로 한 자리를 비워준다 — 화면 표시만 줄이는 게 아니라
        # intl_squad 행 자체를 지워야 상대팀 시뮬(로테이션·출전 카운트)과
        # 본선 명단 승계까지 25인으로 일관되게 이어진다.
        # 누구를 뺄지: 이 대회에서 아직 한 경기도 안 뛴(appearances=0)
        # 선수 중 OVR이 가장 낮은 쪽. 이미 뛴 선수는 기록이 남아 있으므로
        # 절대 건드리지 않는다(뺄 사람이 없으면 그냥 둔다).
        _my_pos = _my_player_intl_slot(tournament_id, country)
        if _my_pos:
            from constants import INTL_SQUAD_TOTAL
            from intl_engine import intl_size_for
            _size = intl_size_for(tournament_id)
            if len(result) > _size:     # 인원 규칙 전에 저장된 명단은 그대로(내 자리 1칸만)
                _size = INTL_SQUAD_TOTAL
            _target = _size - 1
            # [2026-11-21 신민용 확정 ①(가)] 명단이 25명(+나)이 될 만큼만, 아직 안 뛴 선수 중에서 뺀다 — 내 측면 칸 AI가
            # 2명 이상이면 그 칸 최저, 아니면 비측면 최저(채택된 측면 분류, intl_engine.intl_my_join_drops).
            from intl_engine import intl_my_join_drops, intl_side_recheck_after_join
            try:
                from squad import sub_positions as _sp_me
                _my_sub = _sp_me.my_sub()
            except Exception:
                _my_sub = None
            _drop_ids = set(intl_my_join_drops(result, _my_pos, _target, _my_sub))
            if _drop_ids:
                conn_d = get_conn()
                conn_d.executemany(
                    "DELETE FROM intl_squad WHERE tournament_id=? AND country=? AND player_id=?",
                    [(tournament_id, country, pid) for pid in _drop_ids])
                try:
                    conn_d.executemany(
                        "UPDATE intl_callup_role_pool SET picked=0 WHERE tournament_id=? AND country=? AND player_id=?",
                        [(tournament_id, country, pid) for pid in _drop_ids])
                except sqlite3.OperationalError:
                    pass
                conn_d.commit(); conn_d.close()
                result = [r for r in result if r["id"] not in _drop_ids]
                # 주전이 이미 정해진 대회면 저장된 포메이션·주전 기준으로 측면을 다시 확인(바뀌면 다시 읽는다)
                if intl_side_recheck_after_join(tournament_id, country, result):
                    return get_or_create_intl_squad(tournament_id, country, avg_ovr, positions)
        return result

    trow = conn.execute(
        "SELECT year, kind, name, continent FROM intl_tournaments WHERE id=?", (tournament_id,)).fetchone()
    conn.close()
    # [2026-10] U-23 올림픽 명단은 olympics가 대회 생성·발탁 때 미리 저장한다. 행이 없는 극단적인
    # 경우에도 성인 26인 선발(예선 명단 승계·국대 브레이크아웃)로 새지 않고 올림픽 규칙으로 다시 짠다.
    if trow and trow["kind"] in ("oly_qual", "olympic"):
        from competition.olympics import store_squad as _oly_store
        _oly_store(tournament_id, country)
        _c_chk = get_conn()
        _n_chk = _c_chk.execute("SELECT COUNT(*) FROM intl_squad WHERE tournament_id=? AND country=?",
                                (tournament_id, country)).fetchone()[0]
        _c_chk.close()
        return get_or_create_intl_squad(tournament_id, country, avg_ovr, positions) if _n_chk else []

    picked = None
    _inh_drop_all, _inh_add_all = [], []     # [2026-11-16] 승계 명단 측면 칸 보정(후보 라인 기록용)
    _callup_src_tid = None      # [2026-10] 예선 명단을 물려받으면 그 예선의 후보군도 물려받는다
    _callup_cands = None        # [2026-10] 이번에 새로 뽑으면 그때의 후보군
    _callup_roles = None        # [2026-11-15] 이번에 새로 뽑으면 그때의 선발 그룹별 후보 라인
    _formation = None           # [2026-12-25] 22·23명 대회에 고정할 포메이션(명단을 짠 값·예선 값)
    _inh_out = set()            # [2026-12-25] 승계 때 뺀 복무 중·대표팀 은퇴 선수
    if trow and trow["kind"] not in ("wc_qual", "cont_qual"):
        conn_s = get_conn()
        srow = _intl_inherit_source(conn_s, trow, country)
        source_ids = None
        if srow:
            source_ids = [r["player_id"] for r in conn_s.execute(
                "SELECT player_id FROM intl_squad WHERE tournament_id=? AND country=?",
                (srow["tournament_id"], country)).fetchall()]
        conn_s.close()
        if source_ids:
            _callup_src_tid = srow["tournament_id"]
            conn2 = get_conn()
            _stat_cols = ",".join(f"ap.{s}" for s in ALL_STATS)
            placeholders = ",".join("?" * len(source_ids))
            prows = conn2.execute(
                f"""SELECT ap.id, ap.name, ap.position, ap.ovr, ap.age, ap.foot, ap.sub_role, {_stat_cols},
                           t.name AS club, t.current_tier AS club_tier, cn.name AS club_country
                    FROM ai_players ap JOIN teams t ON ap.team_id=t.id
                    {_VY_nt_join()}
                    WHERE ap.id IN ({placeholders})""", source_ids).fetchall()
            _pool_ids = [r[0] for r in conn2.execute(
                "SELECT player_id FROM intl_callup_pool WHERE tournament_id=? AND country=?",
                (_callup_src_tid, country)).fetchall()]
            _inh_out = _intl_ineligible(conn2, set(source_ids) | set(_pool_ids), country)
            prows = [r for r in prows if r["id"] not in _inh_out]
            conn2.close()
            if len(prows) >= 8:
                picked = [dict(r) for r in prows]
                # [2026-08 신설] 예선 명단을 본선으로 물려받는 경로. 예선
                # 때는 내가 발탁이 안 됐다가 본선에서 발탁되는 경우가 있어
                # (예선 26인 → 본선에도 26인 + 나 = 27), 물려받은 명단도
                # 여기서 한 자리 줄인다. 뺄 대상은 OVR 최하위 — 이 시점엔
                # 아직 이 대회 출전 기록(appearances)이 없으므로 그것만
                # 기준으로 삼는다.
                _my_pos_inh = _my_player_intl_slot(tournament_id, country)
                from constants import INTL_SQUAD_TOTAL, intl_gk_total
                from intl_engine import intl_size_for
                _size_inh = intl_size_for(tournament_id)
                if len(source_ids) > _size_inh:     # 인원 규칙 전에 만든 예선 명단은 본선에도 그대로
                    _size_inh = INTL_SQUAD_TOTAL
                if _size_inh < INTL_SQUAD_TOTAL:     # [2026-12-25] 22·23명 본선은 예선 포메이션 그대로
                    _cq = get_conn()
                    _fr = _cq.execute("SELECT formation FROM intl_formations WHERE tournament_id=? AND country=?",
                                      (_callup_src_tid, country)).fetchone()
                    _cq.close()
                    _formation = _fr[0] if _fr else None
                # [2026-11-16 신설, 국대 측면 2:2 고정] 승계 명단의 측면 칸(원 예선 후보 라인 기준) — 줄이거나
                # 채울 때 좌우 칸 정원(LB·RB·LW·RW 각 2, 내가 그쪽이면 1)을 깨지 않는다.
                from intl_engine import (intl_inherit_side_cards, intl_my_join_drops, intl_inherit_vacancies,
                                         intl_pick_refill)
                _cs = get_conn()
                _side_cards_inh = intl_inherit_side_cards(_cs, _callup_src_tid, country, picked)
                _cs.close()
                _inh_drop, _inh_add = [], []      # 후보 라인 보정용(뺀 선수, (넣은 선수, 칸))
                if _my_pos_inh and len(picked) > _size_inh - 1:
                    try:
                        from squad import sub_positions as _sp_inh
                        _my_sub_inh = _sp_inh.my_sub()
                    except Exception:
                        _my_sub_inh = None
                    _inh_drop = intl_my_join_drops(picked, _my_pos_inh, _size_inh - 1, _my_sub_inh)
                    picked = [r for r in picked if r["id"] not in set(_inh_drop)]
                # [2026-10 신설, 국대 부상 소집 규칙] 예선 명단에 내가 있어서(AI 25명) 본선엔
                # 내가 없으면(부상 소집 해제·본선 미선발 등) 물려받은 명단이 25명으로 남았다 —
                # 예선 때 저장한 후보군(intl_callup_pool)에서 내 포지션 그룹 우선으로 채운다.
                _target_inh = _size_inh - (1 if _my_pos_inh else 0)
                if len(picked) < _target_inh:
                    from intl_engine import _INTL_CALLUP_BUCKET_OF
                    conn_f = get_conn()
                    _mp = conn_f.execute("SELECT position FROM my_player WHERE id=1").fetchone()
                    _my_bucket = _INTL_CALLUP_BUCKET_OF.get((_mp["position"] if _mp else "") or "", "")
                    _have = {r["id"] for r in picked}
                    _cp_rows = [dict(r) for r in conn_f.execute(
                        """SELECT cp.player_id, cp.bucket, cp.rank, cp.score FROM intl_callup_pool cp
                           JOIN ai_players ap ON ap.id = cp.player_id
                           WHERE cp.tournament_id=? AND cp.country=?
                           ORDER BY (cp.bucket = ?) DESC, cp.rank ASC, cp.score DESC""",
                        (_callup_src_tid, country, _my_bucket)).fetchall()
                        if r["player_id"] not in _have and r["player_id"] not in _inh_out]
                    # [2026-11-16] 빈 측면 칸부터(같은 쪽 전문 → 없을 때만 대체), 나머지는 측면 버킷을 뺀 예전 순서.
                    _pool = []
                    # [2026-12-25] GK가 정원보다 모자라면 GK부터 채운다
                    _gk_need = (intl_gk_total(_size_inh) - (1 if _my_pos_inh == "GK" else 0)
                                - sum((r.get("position") or "") == "GK" for r in picked))
                    if _gk_need > 0:
                        _pool += [r["player_id"] for r in _cp_rows if r["bucket"] == "GK"][
                            :min(_gk_need, _target_inh - len(picked))]
                    for _slot in (intl_inherit_vacancies(picked, _side_cards_inh, _my_pos_inh)
                                  if _size_inh >= INTL_SQUAD_TOTAL else []):
                        if len(picked) + len(_pool) >= _target_inh:
                            break
                        _got = intl_pick_refill([r for r in _cp_rows if r["player_id"] not in _pool], _slot)
                        if _got:
                            _pool.append(_got[0])
                            _inh_add.append((_got[0], _slot))
                    _need = _target_inh - len(picked) - len(_pool)
                    if _need > 0:
                        _rest = [r for r in _cp_rows if r["player_id"] not in _pool and r["bucket"] != "GK"]
                        if _size_inh >= INTL_SQUAD_TOTAL:
                            _pool += intl_pick_refill(_rest, None, my_bucket=_my_bucket, n=_need)
                        else:       # 22·23명: 측면 버킷도 그대로 — 내 포지션 우선, 순위·점수순
                            _pool += [r["player_id"] for r in sorted(_rest, key=lambda r: (
                                r["bucket"] != _my_bucket, r["rank"], -(r["score"] or 0)))[:_need]]
                    if _pool:
                        _ph_f = ",".join("?" * len(_pool))
                        _add = {r["id"]: dict(r) for r in conn_f.execute(
                            f"""SELECT ap.id, ap.name, ap.position, ap.ovr, ap.age, ap.foot, ap.sub_role, {_stat_cols},
                                       t.name AS club, t.current_tier AS club_tier, cn.name AS club_country
                                FROM ai_players ap JOIN teams t ON ap.team_id=t.id
                                {_VY_nt_join()}
                                WHERE ap.id IN ({_ph_f})""", _pool).fetchall()}
                        picked += [_add[i] for i in _pool if i in _add]
                    conn_f.close()
                _inh_drop_all, _inh_add_all = list(_inh_drop) + [i for i in source_ids if i in _inh_out], [(pid, sl) for pid, sl in _inh_add
                                                                 if any(r["id"] == pid for r in picked)]

    if picked is None:
        # [2026-09 재설계, 신민용 리포트: "RW 90/83/82가 있어도 최대 1명만
        # 뽑힌다" — get_country_squad_players(고정 포지션 슬롯) 대신
        # 포지션 그룹별 목표 인원으로 교체. [2026-09 추가 재설계, 신민용+
        # advisor 확정] 그룹 안의 순위도 더 이상 순수 OVR(intl_score)이
        # 아니라 다요소 선발점수(OVR+폼+경험, 나이별 가중치) — intl_engine.
        # _build_intl_squad_by_group이 담당(database.py는 데이터 조회만,
        # 점수 계산은 폼 추정 함수들이 있는 intl_engine.py 쪽에 둔다 —
        # get_country_nationals_for_positions/get_player_total_intl_
        # appearances 주석 참고). intl_engine.py가 이 함수(database.py)를
        # 이미 임포트하고 있어 반대 방향 임포트는 지연 임포트로 순환을
        # 피한다(intl_engine._pick_intl_starters의 "from database import
        # get_or_create_intl_squad"와 정확히 같은 패턴, 방향만 반대).
        # "내가 발탁되면 AI는 25명만" 원칙은 그대로 유지하되, 예전처럼
        # 고정 리스트에서 항목 하나를 빼는 대신 내 포지션이 속한 그룹의
        # 목표 인원을 1 줄인다(그룹 자체가 이미 0이면 — 있을 수 없는
        # 조합이지만 방어적으로 — 가장 인원이 많은 그룹에서 하나 뺀다).
        from constants import INTL_SQUAD_GROUP_QUOTA, INTL_POSITION_TO_GROUP
        from intl_engine import _build_intl_squad_by_group, intl_size_for
        _my_pos = _my_player_intl_slot(tournament_id, country)
        _quota = dict(INTL_SQUAD_GROUP_QUOTA)
        if _my_pos:
            _my_grp = INTL_POSITION_TO_GROUP.get(_my_pos)
            if _my_grp and _quota.get(_my_grp, 0) > 0:
                _quota[_my_grp] -= 1
            elif _quota:
                _biggest = max(_quota, key=_quota.get)
                _quota[_biggest] = max(0, _quota[_biggest] - 1)
        _callup_cands = []
        _callup_roles = []
        _callup_src_tid = None
        _formation_out = []
        picked = _build_intl_squad_by_group(country, quota_by_group=_quota,
                                            candidates_out=_callup_cands,
                                            role_out=_callup_roles,
                                            my_side=(_my_pos if _my_pos in ("LB", "RB", "LW", "RW") else None),
                                            size=intl_size_for(tournament_id),
                                            formation_out=_formation_out)
        _formation = _formation_out[0] if _formation_out else None
        # [2026-11-15 신민용 리포트] 내가 뽑힌 대회면 후보 라인(선발 그룹 카드)에도 내 줄을 넣고, 그 카드 순위를
        # 점수순으로 다시 매긴다(표시 전용 — AI 명단·순서는 그대로).
        if _my_pos:
            try:
                from intl_engine import intl_my_callup_role_row
                _me_row = intl_my_callup_role_row(country)
            except Exception:
                _me_row = None
            if _me_row:
                _same = [r_ for r_ in _callup_roles if r_.get("card") == _me_row["card"]]
                _me_row["quota"] = (_same[0]["quota"] if _same else 0)
                _same.append(_me_row)
                _same.sort(key=lambda r_: (r_.get("via") == "backfill", -float(r_.get("score") or 0), r_["id"]))
                for _rk, r_ in enumerate(_same, 1):
                    r_["rank"] = _rk
                _callup_roles.append(_me_row)
    if not picked:
        return []
    # [2026-09 신설, 신민용 요청: "국가 등급은 90+ 선수를 얼마나 자주
    # 배출하는가를 결정하는 확률이지, OVR 상한이 아니다 — D급에서 92짜리
    # 2명이 동시에 나오는 것도, 아주 드물게 E급에서 96~98 괴물이 나오는
    # 것도 가능해야 한다"] 이 대회 스쿼드가 "이번에 처음" 확정되는
    # 시점(재사용이 아니라 방금 새로 뽑힌 경우)에만 딱 한 번 굴린다 —
    # 함수 맨 위(rows가 있으면 그대로 반환)에서 이미 재사용 경로는
    # 걸러졌으므로, 여기 도달했다는 것 자체가 "이번 대회에서 이 나라가
    # 처음 소집됨"이라는 뜻이라 자연스럽게 "국제대회를 할 때마다 한 번"
    # 조건과 맞아떨어진다.
    _apply_intl_breakout(country, picked)
    conn3 = get_conn()
    # [2026-09 신설] 이 대회에서 처음 26인이 확정되는 "바로 이 시점"의
    # ap.position을 함께 스냅샷 저장 — 위 ALTER TABLE 주석 참고. picked의
    # 각 행은 get_country_squad_players/예선 승계 경로 둘 다 이미
    # ap.position을 "position" 키로 담고 있으므로 재조회 없이 그대로 쓴다.
    # [2026-09 성능] 이 INSERT는 appearances=0으로만 넣으므로 "통산 출전수
    # 합계"가 바뀌지 않는다. 그런데 일반 무효화 훅이 intl_squad 쓰기를 보고
    # 캐시를 버리면 나라마다 명단을 넣을 때마다 다음 나라가 69만 행을 다시
    # 훑는다(50년 규모 실측: 그 주차 83.8s 중 71.8s가 이 재구축이었다).
    # 여기서는 무효화를 막고, 새로 들어간 선수만 합계 0으로 채워 "행이 있으면
    # 키가 있다"는 예전 쿼리의 반환 규칙을 그대로 맞춘다.
    global _INTL_APPS_SUPPRESS
    _INTL_APPS_SUPPRESS = True
    try:
        conn3.executemany(
            "INSERT OR IGNORE INTO intl_squad(tournament_id, country, player_id, appearances, position) "
            "VALUES (?,?,?,0,?)",
            [(tournament_id, country, r["id"], r.get("position") or "") for r in picked])
        # [2026-12-25] 22·23명: 명단과 같은 포메이션으로 대회를 치른다(이미 저장된 값은 덮어쓰지 않음).
        if _formation:
            from intl_engine import _intl_manager_style
            conn3.execute("INSERT OR IGNORE INTO intl_formations(tournament_id, country, formation, "
                          "manager_id) VALUES(?,?,?,?)", (tournament_id, country, _formation,
                          _intl_manager_style(conn3, tournament_id, country)[0] or 0))
        # [2026-10 신설] 대표팀 후보군 저장(관찰용 — 선발 결과에는 영향 없음).
        _picked_ids = {r["id"] for r in picked}
        if _callup_cands:
            conn3.executemany(
                "INSERT OR IGNORE INTO intl_callup_pool(tournament_id, country, bucket, rank, "
                "player_id, score, position) VALUES (?,?,?,?,?,?,?)",
                [(tournament_id, country, cd["bucket"], cd["rank"], cd["id"],
                  round(float(cd["score"]), 2), cd.get("position") or "")
                 for cd in _callup_cands])
        elif _callup_src_tid is not None:
            conn3.execute(
                "INSERT OR IGNORE INTO intl_callup_pool(tournament_id, country, bucket, rank, "
                "player_id, score, position) SELECT ?, country, bucket, rank, player_id, score, "
                "position FROM intl_callup_pool WHERE tournament_id=? AND country=?",
                (tournament_id, _callup_src_tid, country))
        # [2026-12-25] 물려받은 후보군에서도 뺀다(부상 대체 소집이 다시 고르지 않게)
        if _inh_out and _callup_src_tid is not None:
            conn3.executemany("DELETE FROM intl_callup_pool WHERE tournament_id=? AND country=? AND player_id=?",
                              [(tournament_id, country, i) for i in _inh_out])
        # [2026-11-15] 선발 그룹별 후보 라인(표시 전용) — 새로 뽑았으면 그때 값, 예선 명단을 물려받았으면
        # 그 예선의 후보 라인을 그대로 물려받는다(후보군 표와 같은 규칙). 표가 없는 구세이브는 건너뛴다.
        try:
            if _callup_roles:
                conn3.executemany(
                    "INSERT OR IGNORE INTO intl_callup_role_pool(tournament_id, country, grp, quota, rank, "
                    "player_id, score, position, fit, picked, via, card) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    [(tournament_id, country, rd["grp"], rd["quota"], rd["rank"], rd["id"],
                      round(float(rd["score"]), 2), rd.get("position") or "", float(rd.get("fit") or 0),
                      1 if rd.get("picked") else 0, rd.get("via") or "", rd.get("card") or "")
                     for rd in _callup_roles])
            elif _callup_src_tid is not None and _callup_cands is None:
                conn3.execute(
                    "INSERT OR IGNORE INTO intl_callup_role_pool(tournament_id, country, grp, quota, rank, "
                    "player_id, score, position, fit, picked, via, card) SELECT ?, country, grp, quota, rank, "
                    "player_id, score, position, fit, picked, via, card FROM intl_callup_role_pool "
                    "WHERE tournament_id=? AND country=?",
                    (tournament_id, _callup_src_tid, country))
                # [2026-11-16] 승계하며 뺀 선수는 뽑힘 해제, 빈 측면 칸을 채운 선수는 그 칸 카드에 추가.
                if _inh_drop_all:
                    conn3.executemany(
                        "UPDATE intl_callup_role_pool SET picked=0 WHERE tournament_id=? AND country=? AND player_id=?",
                        [(tournament_id, country, pid) for pid in _inh_drop_all])
                if _inh_add_all:
                    _pos_of = {r["id"]: (r.get("position") or "") for r in picked}
                    conn3.executemany(
                        "INSERT INTO intl_callup_role_pool(tournament_id, country, grp, quota, rank, "
                        "player_id, score, position, fit, picked, via, card) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(tournament_id, country, grp, player_id) DO UPDATE SET picked=1, "
                        "via=excluded.via, card=excluded.card, quota=excluded.quota",
                        [(tournament_id, country, "FB" if slot_ in ("LB", "RB") else "WG", 2, 99, pid, 0.0,
                          _pos_of.get(pid, ""), None, 1, "inherit_fill", slot_) for pid, slot_ in _inh_add_all])
        except sqlite3.OperationalError:
            pass
        conn3.commit()
    finally:
        _INTL_APPS_SUPPRESS = False
    if _INTL_APPS_TOTAL_CACHE is not None:
        for r in picked:
            _INTL_APPS_TOTAL_CACHE.setdefault(r["id"], 0)
    conn3.close()
    for r in picked:
        r["appearances"] = 0
        r["starter"] = 0
    return picked


def set_intl_squad_starters(tournament_id, country, player_ids, slots=None):
    """[2026-08 버그수정, 신민용 리포트: "월드컵 출전기록이 이상하게
    흩어진다 — 주전 골키퍼도 3연속 못 뛰고 출전이 나뉜다"] 이 대회에서
    이 나라가 처음 소집됐을 때 딱 한 번 뽑은 주전 11명(player_ids)을
    intl_squad.starter=1로 영구 표시한다. get_or_create_intl_squad가
    이후 이 대회의 모든 경기에서 이 표시를 그대로 돌려주므로,
    intl_engine._pick_intl_starters가 매 경기 출전횟수 페널티로 포지션별
    선발을 다시 경쟁시키던 기존 동작(실제로는 있지도 않은 AI 26인 풀의
    "부상"을 흉내 내려다 OVR이 비슷한 후보끼리 한두 경기 만에 순위가
    뒤집혀 버렸다 — 특히 백업 GK끼리 OVR차가 작아 골키퍼가 제일 심하게
    영향받았다)이 사라지고, 실제 대표팀처럼 대회 내내 같은 주전이
    유지된다.

    [2026-08 버그수정, 신민용 리포트: "국제대회 왜 주전이 8명 이렇게
    떠?"] 예전엔 넘어온 player_ids만 starter=1로 켜고 나머지는 손대지
    않았다 — intl_engine._pick_intl_starters가 예전 알고리즘으로 이미
    불완전하게(예: 8명) 저장해둔 세이브를 새 알고리즘으로 다시 계산해
    이 함수를 또 부르면, 새로 뽑힌 11명은 켜지지만 예전에 잘못 켜져
    있던 표시는 그대로 남아 결과적으로 11명보다 많은 선수가 starter=1로
    뒤섞이는 문제가 있었다. 그래서 항상 "이 대회·이 나라의 starter 표시를
    통째로 지우고 새로 켜는" 방식(완전 교체)으로 바꿔 몇 번을 다시
    불러도 항상 정확히 player_ids만 starter=1이 되게 한다.

    [2026-09 확장, 신민용 리포트: "국가대표 출전 포지션이 무조건 주포로
    뜬다"] slots({player_id: 포메이션 슬롯})를 같이 넘기면 intl_squad.slot에
    함께 저장한다 — "이 선수가 이 대회에서 실제로 맡은 자리"라서, 나중에
    주포지션이 바뀌어도 이 대회 기록의 자리는 그대로 남는다. 안 넘기면
    빈 값으로 저장되고 화면은 예전처럼 position(주포) 스냅샷으로 폴백한다.
    """
    if not player_ids:
        return
    slots = slots or {}
    conn = get_conn()
    # starter와 slot은 항상 짝으로 움직인다 — 통째로 지우고 새로 켜는
    # 기존 원칙(위 docstring)을 slot에도 그대로 적용해, 몇 번을 다시
    # 불러도 "지금 주전인 11명만 slot을 갖는" 상태가 보장된다.
    conn.execute(
        "UPDATE intl_squad SET starter=0, slot='' WHERE tournament_id=? AND country=?",
        (tournament_id, country))
    conn.executemany(
        "UPDATE intl_squad SET starter=1, slot=? WHERE tournament_id=? AND country=? AND player_id=?",
        [(slots.get(pid, ""), tournament_id, country, pid) for pid in player_ids])
    conn.commit()
    conn.close()


def bump_intl_squad_appearances(tournament_id, country, player_ids):
    """[2026-08 신설, 신민용 요청: "월드컵 주전 로테이션도 중요하며
    출전을 몇 번 했는지만 표시해줘"] 이번 경기 라인업(player_ids)에
    포함된 선수들의 이 대회 출전 횟수를 +1 한다. 명단 자체(intl_squad)에
    이미 있는 선수만 대상 — 그 대회 스쿼드에도 없는 선수가 넘어오면
    조용히 무시."""
    if not player_ids:
        return
    conn = get_conn()
    # [2026-09 성능] 이 쓰기는 통산 출전수 합계를 실제로 바꾸므로 예전에는
    # 캐시를 통째로 버렸는데, 경기마다 불려서(50년 규모 실측: 그 주차에 105회)
    # 매번 69만 행을 다시 훑게 만들었다. 얼마나 바뀌는지 여기서 정확히 알
    # 수 있으니(실제로 갱신된 선수만 +1) 캐시를 그만큼만 고친다 — 값은
    # 다시 훑은 것과 같다.
    global _INTL_APPS_SUPPRESS
    _INTL_APPS_SUPPRESS = True
    try:
        conn.executemany(
            "UPDATE intl_squad SET appearances = appearances + 1 "
            "WHERE tournament_id=? AND country=? AND player_id=?",
            [(tournament_id, country, pid) for pid in player_ids])
        conn.commit()
    finally:
        _INTL_APPS_SUPPRESS = False
    _is_oly_t = False
    if _INTL_APPS_TOTAL_CACHE is not None:
        from competition.olympics import is_oly_tid as _is_oly_tid
        _is_oly_t = _is_oly_tid(tournament_id, conn)   # [2026-10] 올림픽 출전은 A매치 통산 밖
    if _INTL_APPS_TOTAL_CACHE is not None and not _is_oly_t:
        # UPDATE가 실제로 건드린 행 = 그 대회·그 나라 명단에 있는 선수뿐
        _present = {r[0] for r in conn.execute(
            "SELECT player_id FROM intl_squad WHERE tournament_id=? AND country=?",
            (tournament_id, country)).fetchall()}
        for pid in player_ids:
            if pid in _present:
                _INTL_APPS_TOTAL_CACHE[pid] = _INTL_APPS_TOTAL_CACHE.get(pid, 0) + 1
    conn.close()


def _init_nationality_tables():
    if _COUNTRY_CONTINENT:
        return
    by_cont = {}
    for name, _flag, cont, _lang, rank in COUNTRY_DATA:
        _COUNTRY_CONTINENT[name] = cont
        by_cont.setdefault(cont, []).append((name, rank))
        _ALL_COUNTRIES_BY_RANK.append((name, rank))
    for cont, lst in by_cont.items():
        lst.sort(key=lambda x: x[1])   # fifa_rank 낮을수록(=강할수록) 앞
        _CONTINENT_COUNTRIES[cont] = lst
    # [2026-09 신설, _nat_ovr_ceiling 정의부 주석 참고] 국적별 "이 나라
    # 국적으로 이 OVR을 달고 있어도 되는가"의 기준선을 미리 표로 펼쳐둔다
    # — 슬롯마다 get_country_grade()를 200번씩 다시 부르지 않기 위함.
    from constants import get_country_grade
    for name, _r in _ALL_COUNTRIES_BY_RANK:
        _fl = _INTL_BREAKOUT_FLOOR.get(get_country_grade(name))
        if _fl is not None:
            _NAT_OVR_FLOOR[name] = _fl
    # [2026-12-16] 국가별 기준선 덮어쓰기(constants.NAT_STAR_FLOOR_OVERRIDE 주석 참고)
    _NAT_OVR_FLOOR.update(getattr(_C_seed_age, "NAT_STAR_FLOOR_OVERRIDE", {}) or {})


# [2026-09 신설, 신민용 리포트: "레알 마드리드 후보로 OVR 70 이런 애들이
# 들어온다 / 20살이면 너무 낮다 — 유망주도 80 중반 이상이어야 명문팀에
# 들어갈 수 있다"] 실측으로 잡은 원인은 생성 곡선이 아니라 국적이었다.
# 새 게임 생성 직후 DB에서 명문3 빅5 팀의 90 미만 선수를 전수 조사한
# 결과가 전부 이 패턴이었다:
#     유벤투스 25세 CAM OVR 66 ← 통가(F등급)
#     파리 생제르맹 25세 LB OVR 72 ← 짐바브웨(E등급)
#     파리 생제르맹 20세 RW OVR 80 ← 우즈베키스탄(C등급)
#     아스널 24세 RB OVR 80 ← 보스니아 헤르체고비나(C등급)
# _generate_team_players의 생성 곡선/유스 하한은 정상적으로 88~90을
# 지키고 있었다 — 생성이 다 끝난 직후 ai_lifecycle._enforce_intl_breakout_
# caps(국가별 90+ 인원 상한, 신민용 요청으로 만든 장치)가 "소속 클럽은
# 전혀 안 보고 국적만 보고" 초과분을 그 등급 기준선 아래(F면 65~69)로
# 되돌리면서, 그 선수가 유벤투스 주전 자리에 그대로 남는 구조였다.
#
# 인원 상한 자체는 신민용이 확정한 설계라 그대로 둔다 — 대신 애초에
# 그런 조합이 만들어지지 않게 "국적 배정" 단계에서 막는다. 이 슬롯이
# 결국 도달할 성인 기준 목표 OVR이 그 나라 등급의 기준선(_INTL_BREAKOUT_
# FLOOR: B=90 C=85 D=80 E=75 F=70) 이상이면, 그 나라는 이 슬롯의 국적
# 후보에서 아예 빠진다. 상한이 없는 S/A 등급 국가는 어떤 슬롯에도
# 그대로 들어갈 수 있고, 기준선보다 낮은 슬롯(하부리그 대부분 — 세계
# 절대다수)은 필터가 통째로 무효라 기존과 100% 동일하게 동작한다.
_NAT_OVR_FLOOR: dict = {}


# 기준선을 넘기는 국적에 곱하는 가중치. 0(완전 배제)이 아니라 아주 작은
# 값인 이유 — 상한은 "0명"이 아니라 "B는 5명까지, C는 3명까지"이고, 그
# 소수의 예외(한국 국적 프리미어리그 주전 같은 경우)는 오히려 있어야 맞다.
# 완전히 빼버리면 B~F 등급 국가는 5대리그에 단 한 명도 못 들어가게 된다.
_NAT_OVER_CEIL_WEIGHT = 0.02


_EURO_B_NATS = None


def _euro_b_nats():
    """유럽 B급 국가 집합(국대 등급 B·유럽 대륙). 한 번만 계산."""
    global _EURO_B_NATS
    if _EURO_B_NATS is None:
        from constants import get_country_grade
        from data.countries import COUNTRY_DATA
        _EURO_B_NATS = {n for n, _f, c, _l, _r in COUNTRY_DATA if c == "유럽" and get_country_grade(n) == "B"}
    return _EURO_B_NATS


def _nat_ceiling_penalty(nat, slot_ovr):
    """이 국적이 이 슬롯 OVR을 감당할 수 있는지에 따른 가중치 배율."""
    if slot_ovr is None:
        return 1.0
    _fl = _NAT_OVR_FLOOR.get(nat)
    if not (_fl is not None and slot_ovr >= _fl):
        return 1.0
    # [2026-12-16 신민용 확정] 유럽 B급은 90~94 자리만 벌점 완화(95+ 자리는 기존 ×0.02 그대로)
    _w = getattr(_C_seed_age, "NAT_EURO_B_90_94_WEIGHT", 0) or 0
    if _w and slot_ovr < 95 and nat in _euro_b_nats():
        return _w
    return _NAT_OVER_CEIL_WEIGHT


_GRADE_TIER = {"F": 0, "E": 1, "D": 2, "C": 3, "B": 4, "A": 5, "S": 6, "SS": 7}

# [2026-08 재조정, GPT 리뷰 반영] 등급 gap 하나만으로 국적을 결정하면
# "비슷한 수준 국가끼리만 이동"이 되어 브라질처럼 전 세계에 고르게
# 퍼지는 실제 축구 이적 패턴(CIES 자료 기준 브라질이 세계에서 가장
# 폭넓게 선수를 수출하는 국가)을 못 담는다는 지적을 받아 두 가지를
# 추가한다.
#   1) EXPORTER_STRENGTH — "이 나라는 자국 등급과 무관하게 전 세계로
#      선수를 폭넓게 내보낸다"는 특성을 가진 소수 국가에 가중치 보너스.
#      실측 기반 정밀 마이그레이션 매트릭스(국가쌍 200x200)까지는 안
#      가고, 잘 알려진 "축구 수출국" 몇 곳만 손으로 올렸다 — 나머지는
#      기존 등급-근접 로직 그대로.
#   2) level_fit(구 exp(-gap/1.5))의 감쇠를 완화(1.5→2.5)하고 바닥값을
#      둬서(최소 0.10) "드물다"가 "존재하지 않는다"로 굳어지지 않게 한다.
EXPORTER_STRENGTH = {
    "브라질": 2.5, "아르헨티나": 1.8, "나이지리아": 1.6, "세네갈": 1.5,
    "가나": 1.4, "코트디부아르": 1.4, "카메룬": 1.4, "크로아티아": 1.5,
    "세르비아": 1.4, "우루과이": 1.6, "콜롬비아": 1.4, "모로코": 1.6,
    # [2026-08 추가, GPT 리뷰: "잉글랜드/독일처럼 랭크는 높은데 실제로는
    # 자국 리그에 대표팀 선수 대부분이 남는 나라를 별도로 눌러줘야 한다"]
    # 지금까지 EXPORTER_STRENGTH는 "보너스"만 있어서, 랭크가 높은데도
    # 실제 해외 진출은 적은 나라(잉글랜드·독일 등)가 다른 나라 로스터의
    # "외국인 슬롯" 후보로 뽑힐 때 순전히 랭크 가중치(1/(rank+5))만으로
    # 과대 대표됐다 — 잉글랜드 국대는 실제로 거의 EPL/EFL에만 남아있는데,
    # 시스템상으론 랭크 상위라 아무 나라 외국인 슬롯에나 자주 등장할 수
    # 있었다. 1.0 미만 값으로 "이 나라는 랭크에 비해 해외로 잘 안
    # 나간다"를 표현한다 — 폴란드/스위스처럼 반대로 유독 많이 나가는
    # 나라는 그대로 1.0 초과 보너스를 준다.
    "잉글랜드": 0.3, "독일": 0.5, "스페인": 0.6, "이탈리아": 0.6,
    "스위스": 1.6, "폴란드": 1.4,
    # [2026-09 추가, 신민용+GPT 협업: "잉글랜드 SS급 기준 대한민국 기대값을
    # 0.5~1명/16시즌에서 1~1.5명/16시즌 정도로 올려야 한다 — 다만 보장은
    # 아니고 확률적으로(0명도 정상, 2~3명이면 운 좋은 세대). 그리고 일본은
    # 한국보다 해외진출이 훨씬 많은 게 현실적(2025년 조사 기준 해외활동
    # 선수 일본287명 vs 한국138명, 유럽만 보면 일본137 vs 한국35)"] 대한민국은
    # 실측 잉글랜드 기대값이 대략 1.9배(=아래 MIGRATION_TIE_BONUS와 곱해진
    # 합산 배율) 오르도록 1.2, 일본은 그보다 뚜렷이 높게 2.0을 준다(EXPORTER_
    # STRENGTH만으로 정확한 실측 비율까지는 재현 못 하지만, "한국보다 훨씬
    # 흔하다"는 방향성은 확실히 담는다).
    "대한민국": 1.2, "일본": 2.0,
}

# [2026-08 참고, GPT가 제안한 "90개국×5단계 목적지리그 티어 비율표"는
# 채택하지 않음 — 이유: (1) 이미 target_ovr 매칭으로 "어느 나라의 몇 부에
# 있는가"가 선수 개인 OVR을 통해 자동으로 반영된다(잉글랜드 2부에서
# 생성된 선수는 이미 2부 수준 스탯을 가지므로, 그 OVR이 한국 대표팀
# 목표치와 가까울 때만 자연히 뽑힌다 — 별도 "몇 부 확률" 테이블이
# 필요 없다). (2) 국가 90개 × 목적지별 세분 비율을 손으로 다 채우는 건
# 앞서 합의한 "MIGRATION_TIE_BONUS를 무작정 늘리지 않는다" 원칙과
# 정면으로 배치되고, 결국 처음에 보류했던 200×200 매트릭스의 축소판이
# 된다. 대신 이미 있는 세 다이얼(EXPORTER_STRENGTH/MIGRATION_TIE_BONUS/
# CONTINENT_SAME_PROB)로 같은 효과의 상당 부분을 훨씬 적은 데이터로
# 낸다는 원칙을 유지한다.

# [2026-08 신설, 실측 검증 후 추가] 위 EXPORTER_STRENGTH(국가 단위 배율)만
# 있으면 "브라질은 어디서나 조금씩 보인다"는 되지만, 언어/식민지 관계로
# 유독 강하게 묶인 특정 목적지-출신 "경로"는 여전히 못 담는다 — 실측
# 시뮬레이션(200팀×18명)에서 포르투갈 팀의 해외 국적 상위 6개국에
# 브라질이 아예 안 들어간 게(0.58%) 대표적 사례. 브라질→포르투갈은
# CIES 등에서 반복적으로 확인되는 대표적 이적 경로라 이 결과는 명백히
# 비현실적이다. 국가쌍 200×200 전체 매트릭스(GPT가 제안했던 안)까지는
# 안 가고, 언어/식민지 관계로 특히 잘 알려진 경로 소수만 손으로 등록—
# (목적지, 출신) 튜플 키, EXPORTER_STRENGTH와 별개로 추가 곱해진다.
MIGRATION_TIE_BONUS = {
    ("포르투갈", "브라질"): 3.0, ("포르투갈", "앙골라"): 1.8,
    ("포르투갈", "카보베르데"): 1.8, ("포르투갈", "모잠비크"): 1.6,
    ("스페인", "아르헨티나"): 2.0, ("스페인", "콜롬비아"): 1.6,
    ("스페인", "멕시코"): 1.5, ("스페인", "우루과이"): 1.6,
    ("프랑스", "세네갈"): 1.8, ("프랑스", "코트디부아르"): 1.8,
    ("프랑스", "카메룬"): 1.6, ("프랑스", "알제리"): 1.8, ("프랑스", "모로코"): 1.6,
    ("잉글랜드", "나이지리아"): 1.5, ("잉글랜드", "가나"): 1.4,
    ("이탈리아", "알바니아"): 1.5,
    ("네덜란드", "수리남"): 2.0,
    # [2026-08 신설, 신민용 지적: "대한민국 국대 중 5대리그는 적어도
    # 튀르키예 1부 같은 데서 뛰는 경우가 있고, 그 선수들은 대표팀 핵심
    # 주전급이지 아무나가 아니다"] 실제로 손흥민 이전에도 이을용·박지성
    # 이후 세대에서 한국 선수의 튀르키예 진출 사례가 꾸준했다 — Korea가
    # EXPORTER_STRENGTH에 오를 만큼 전 세계적으로 폭넓게 퍼지는 수준은
    # 아니지만, 튀르키예라는 특정 목적지와는 유독 잘 연결된다는 점만
    # 별도로 반영한다. 참고로 이 선수의 "핵심 주전급" 실력 문제는 여기
    # (어느 나라 출신인가) 소관이 아니라 get_country_squad_players의
    # 국가대표 스쿼드 선발 로직(포지션당 OVR 최고 선수 선택, 어디서
    # 뛰든 상관없이 이미 그렇게 되어 있음) 쪽에서 자연히 해결된다 — 여기
    # 튀르키예 항목은 "그런 선수가 등장할 확률"만 올려준다.
    ("튀르키예", "대한민국"): 1.8,
    # [2026-09 추가, 신민용 요청: "2000~2024년 한국 선수 유럽 진출 — 독일
    # 32회, 프랑스·잉글랜드 14회, 벨기에·스페인 10회 정도로 목적지가
    # 균등하지 않고 독일에 뚜렷하게 쏠린다"] 위 튀르키예 항목과 같은
    # 원리로, 실측 빈도 순서(독일 > 프랑스=잉글랜드 > 벨기에=스페인)만
    # 상대적으로 반영한다 — EXPORTER_STRENGTH(대한민국 전체 보너스)와
    # 곱해져서 최종 배율이 되므로, 절대 수치보다 "독일이 확실히 더
    # 흔하다"는 순서/격차가 핵심이다.
    ("독일", "대한민국"): 2.2, ("프랑스", "대한민국"): 1.6,
    ("잉글랜드", "대한민국"): 1.6, ("벨기에", "대한민국"): 1.3,
    ("스페인", "대한민국"): 1.3,
}

def _weighted_country_pick(candidates, dest_grade=None, dest_country=None, slot_ovr=None, youth=False,
                           youth_top=False):
    """[(나라, fifa_rank), ...] 중 랭크가 좋을수록(숫자가 작을수록) 더 잘
    뽑히게 가중 추첨. 후보가 비어있으면 None.

    [2026-08 버그수정, 신민용 리포트: "B등급 국가 선수가 해외파로 나가도
    B 이하 리그가 대부분이어야 하는데, 지금은 목적지 리그 등급과 무관하게
    전세계에서 랭크 가중 추첨하니까 최약체 리그에도 브라질/프랑스 국적
    선수가 태연히 섞여 들어간다 — 반대로 최상위 리그에 하위권 국가 선수만
    잔뜩 있는 것도 이상하다"] dest_grade(목적지 팀 등급)를 주면, 후보의
    자체 등급이 목적지 등급과 가까울수록 가중치를 살리고 멀수록 깎는다.
    dest_grade를 안 주면(스타 슬롯 등 "그 나라의 예외적으로 뛰어난 수출
    자원" 개념) 예전처럼 순수 랭크 가중만 쓴다.

    [2026-08 재조정, GPT 리뷰: "gap 하나로는 브라질처럼 전 세계에 고르게
    퍼지는 실제 이적 패턴을 못 담는다 + 감쇠(1.5)가 너무 강해서 gap
    2~3만 돼도 사실상 배제 수준이 된다"] 두 가지 반영:
      - 감쇠 상수를 1.5→2.5로 완화하고 최소 가중치를 0.10으로 바닥을
        둔다(같은 등급 1.00, 1단계 0.67, 2단계 0.45, 3단계 0.30,
        4단계+ 0.10대까지만 떨어짐 — "드물다"와 "아예 없다"를 구분).
      - EXPORTER_STRENGTH에 등록된 나라는 gap 감쇠 적용 후에 추가
        배율을 곱한다 — 등급 격차가 있어도 브라질 같은 나라는 여전히
        상대적으로 자주 뽑힌다.
      - dest_country를 주면 MIGRATION_TIE_BONUS(언어/식민지 특정 경로)도
        추가로 곱한다."""
    if not candidates:
        return None
    if dest_grade is not None:
        dest_tier = _GRADE_TIER.get(dest_grade, 3)
        _youth_dest = (youth and dest_grade in _YOUTH_PATH_DEST_GRADES
                       and (slot_ovr is None or slot_ovr < STAR_EXPORT_SLOT_OVR))
        weights = []
        for n, rank in candidates:
            cand_tier = _GRADE_TIER.get(_country_grade_for(n, rank), 3)
            gap = abs(dest_tier - cand_tier)
            level_fit = max(0.10, math.exp(-gap / 2.5))
            tie = MIGRATION_TIE_BONUS.get((dest_country, n), 1.0)
            _yp = YOUTH_PATH_BONUS.get(n, 1.0) if _youth_dest else 1.0
            # [2026-10 A-2] SS/S 1부 고잠재 유망주 자리 — YOUTH_TOP_CEIL_EXEMPT 국적은 ×0.02 면제
            # + YOUTH_PATH_BONUS(×4.0)도 이 자리에 건다(2차 실험, 신민용 확정 — 면제만으로는
            # 5시즌 1부 한국 생성 1/0명). 둘 다 그 나라 자연 90+가 정원 미만일 때만.
            _ceil = _nat_ceiling_penalty(n, slot_ovr)
            if (_ceil < 1.0 and youth and youth_top and dest_grade in _YOUTH_PATH_DEST_GRADES
                    and n in YOUTH_TOP_CEIL_EXEMPT and _youth_top_ceil_exempt(n)):
                _ceil = 1.0
                _yp = YOUTH_PATH_BONUS.get(n, 1.0)
            weights.append((1.0 / (rank + 5)) * level_fit * _exporter_weight(n, slot_ovr) * tie * _yp
                           * _ceil)
    else:
        weights = [(1.0 / (rank + 5)) * _exporter_weight(n, slot_ovr)
                   * _nat_ceiling_penalty(n, slot_ovr) for n, rank in candidates]
    return random.choices([n for n, _ in candidates], weights=weights, k=1)[0]


# [2026-08 신설, GPT 리뷰: "대륙 내 70% / 대륙 간 30% 고정은 현실보다
# 단순하다 — 유럽은 대륙 내 이동이 압도적으로 강하고, 아프리카는 반대로
# 대륙 간(주로 유럽행) 이동이 대륙 내 이동보다 흔하다"] 대륙별로 다른
# 기본값을 준다. 실측 통계로 정밀 검증한 값은 아니고(CIES 자료 기반
# 방향성만 참고한 시작점), 나중에 더 다듬을 여지가 있다는 전제로 우선
# 반영한다 — 표에 없는 대륙은 기존 70%로 폴백.
# [2026-10 신민용 확정] EXPORTER_STRENGTH는 "해외 진출 인원"을 표현한다(일본 2.0 = 실제
# 해외파가 한국보다 훨씬 많음). 그런데 그 값이 90+ 스타 자리에도 그대로 쓰여 "해외파가
# 많다"가 "월드클래스가 많다"로 번역됐다 — 실측: 일본은 게임 시작 직후 90+ 21명·95+ 4~5명·
# 97 2명, 대부분 EPL 스타 자리(웨스트햄·레스터·맨유). 슬롯 OVR이 STAR_EXPORT_SLOT_OVR 이상인
# 자리에서만 STAR_EXPORTER_STRENGTH(등록국만)를 대신 쓴다 — 그 아래 자리(일반 해외 진출)는
# EXPORTER_STRENGTH 그대로.
STAR_EXPORT_SLOT_OVR = 90
STAR_EXPORTER_STRENGTH = {"일본": 1.0}


def _exporter_weight(n, slot_ovr):
    if slot_ovr is not None and slot_ovr >= STAR_EXPORT_SLOT_OVR and n in STAR_EXPORTER_STRENGTH:
        return STAR_EXPORTER_STRENGTH[n]
    return EXPORTER_STRENGTH.get(n, 1.0)


# [2026-10 신민용 확정] 한국은 "해외파를 늘리는" 게 아니라 "어린 나이에 유럽 상위 클럽에
# 들어가는 극소수 유망주 경로"만 넓힌다. 실측(22시즌): 게임 중 생긴 97+ 118명 전원이
# S·SS·A 클럽에서 데뷔했고, 유럽 B국 95+(세르비아 99·노르웨이 97·폴란드 98)도 전부 16~17세에
# 이미 그 클럽 소속이었다. 한국은 S·SS 데뷔가 22년간 38명(시즌당 약 2명, 노르웨이 6·세르비아
# 5)이라 95+가 0명 — 늦게(21~24세) 유럽에 간 잠재 97~98 선수는 남은 성장기 1~3년이라 93에서
# 멈췄다. 목적지가 SS/S 리그(전 부수, ai_lifecycle.YOUTH_PATH_MAX_TIER 참고)이고 슬롯 OVR이 90 미만인 자리(시즌 중 은퇴대체·보충 유망주가 97%)에서만
# 이 배율을 곱한다(시즌 중 생성 유망주만 — 게임 시작 시 월드 생성은 제외) — EXPORTER(전체 해외 진출)·아시아 진출·K리그 상한·B등급 표는 그대로.
# 단계적으로 올리며 장기 실측(10년당 S·SS 데뷔 수 → 95+ 도달 수 → 도달 간격)으로 맞춘다.
_YOUTH_PATH_DEST_GRADES = {"SS", "S"}
# 2.0 → 4.0(신민용 확정): 쿼터까지 반영한 실제 추첨 재생 실측 — SS/S 하위 부수 한국 유망주
# 0.95 → 3.08/시즌, 해외 데뷔 한국인 전체 11.5 → 13.8/시즌(+20%, 증가분은 전부 유럽), 아시아 진출 불변.
YOUTH_PATH_BONUS = {"대한민국": 4.0}

# [2026-10 신설, 신민용 확정 — A-2 첫 실험(보수적)] SS/S 1부의 목표 OVR 90+ 유망주 자리
# (시즌 중 생성 — 은퇴대체·보충·스왑)에서 이 나라들은 _nat_ceiling_penalty(×0.02)를
# 면제하고 YOUTH_PATH_BONUS(×4.0)도 같이 건다(1차 실험 = 면제만 → 5시즌 1부 한국 생성
# 1/0명이라 2차에서 배율 추가, 신민용 확정). 둘 다 그 나라 자연 90+ 인원(cap_count_ovr
# 기준 — 편집 선수는 편집 전 OVR)이 국대 등급 정원(_INTL_BREAKOUT_MAX_COUNT, B=5) 미만일
# 때만 — 정원에 닿으면 이 자리는 예전 로직(×0.02, 배율 없음)으로 돌아간다. 실측 근거(10시즌×2시드): 한국
# 90+는 전원 초기 세대(2000년 생성·해외 시작)였고 게임 중 생성 한국 선수의 90+ 도달은
# 0명 — 초기 세대가 은퇴하면 4~5명 → 0~1명으로 줄어 다시 채워지지 않았다. 원인은
# SS/S 1부 고잠재 자리에서 B급 국적이 ×0.02를 받아 한국 생성이 10년에 1~2명뿐인 것.
# 빈 집합이면 예전과 100% 같다.
YOUTH_TOP_CEIL_EXEMPT = {"대한민국"}


def _youth_top_ceil_exempt(n):
    """이 국적이 지금 SS/S 1부 고잠재 유망주 자리의 ×0.02 벌점 면제 대상인가."""
    if n not in YOUTH_TOP_CEIL_EXEMPT:
        return False
    from constants import get_country_grade
    cap = _INTL_BREAKOUT_MAX_COUNT.get(get_country_grade(n))
    if cap is None:
        return True          # 정원 없는 등급(S/A)은 벌점 자체가 거의 안 걸린다
    floor = 90
    row = get_conn().execute(
        f"SELECT COUNT(*) FROM ai_players WHERE true_nationality=? AND ovr>=? "
        f"AND {CAP_COUNT_OVR_SQL}>=?", (n, floor, floor)).fetchone()
    return (row[0] if row else 0) < cap


CONTINENT_SAME_PROB = {
    "유럽": 0.80, "남미": 0.75, "아시아": 0.65,
    "아프리카": 0.45, "북미": 0.65, "오세아니아": 0.40,
}

# [2026-08 신설, GPT 리뷰: "하위 리그 스타 슬롯까지 세계 최상급 인재를
# 60% 확률로 뽑으면 하위권 리그가 금방 비현실적으로 강해진다"] 스타
# 슬롯(전 세계 무관 랭크 가중 추첨) 발동 확률을 목적지 등급별로 나눈다
# — 상위 리그일수록 "세계 각지 특급 자원"이 실제로도 더 흔하고, 하위
# 리그일수록 그런 스타가 드물어야 한다는 방향.
STAR_PROB_BY_DEST_GRADE = {
    "SS": 0.75, "S": 0.65, "A": 0.50, "B": 0.35,
    "C": 0.25, "D": 0.15, "E": 0.10, "F": 0.05,
}

def _pick_nationality(team_country, team_continent, grade, pos, is_star, foreign_count, quota,
                       rank_frac=None, slot_ovr=None, youth=False, youth_top=False):
    """이 슬롯의 국적을 정한다. 반환: (nationality, new_foreign_count).

    [2026-09 신설] rank_frac: 이 슬롯이 스쿼드 내에서 얼마나 상위권인지
    (0.0=에이스/최상위 … 1.0=막내/최하위). None(기존 호출부 전부의
    기본값 — ai_lifecycle.py의 은퇴대체·스쿼드 보충·스카우팅 대체
    영입 5곳은 이 인자를 아직 안 넘긴다)이면 배율을 아예 안 걸어
    기존과 100% 동일하게 동작한다. FOREIGN_STAR_PREFERENCE(국가별)/
    FOREIGN_STAR_PREFERENCE_BY_CONTINENT(대륙 기본값) 정의부 주석
    참고 — is_star면 그 나라 배율을 그대로, 아니면 rank_frac이
    낮을수록(에이스에 가까울수록) 배율이 선형으로 옅어지다가 rank_frac
    이 1.0(막내/벤치)이면 배율이 완전히 사라진다(=기존과 동일)."""
    _init_nationality_tables()
    if quota is not None and foreign_count >= quota:
        return team_country, foreign_count   # 쿼터 다 찼으면 강제 자국

    domestic_base = DOMESTIC_PROB_BY_GRADE.get(grade, 0.85)
    foreign_prob = min(0.95, (1 - domestic_base) * POS_FOREIGN_MULT.get(pos, 1.0))

    if rank_frac is not None:
        _pref = FOREIGN_STAR_PREFERENCE.get(
            team_country, FOREIGN_STAR_PREFERENCE_BY_CONTINENT.get(team_continent, 1.0))
        _pref_applied = _pref if is_star else 1.0 + (_pref - 1.0) * max(0.0, 1.0 - rank_frac)
        foreign_prob = min(0.95, foreign_prob * _pref_applied)

    if random.random() >= foreign_prob:
        return team_country, foreign_count   # 자국 선수

    # 해외 출신 — 스타 슬롯은 축구 강국 우선
    # [2026-07 재설계, 신민용 지적: "국대 GK 선발 풀이 국적 기준으로 전세계를
    # 보는데, 스타 슬롯 해외파는 8개국 고정 목록에서만 나와서 그 목록 밖
    # 나라(한국 포함 대다수)는 빅클럽 스타 해외파가 사실상 나올 수 없었다"]
    # 고정 목록 대신 전세계 국가를 피파랭킹 가중 추첨한다 — 강국(랭크
    # 1~9위)은 가중치가 압도적으로 높아 여전히 대부분의 스타 해외파를
    # 차지하지만, 그 외 나라도 실력(랭크)에 비례한 실질적 확률을 갖는다.
    # [2026-09 신설, 신민용 확정: "브라질 용병이 전체 용병의 10% — S급 리그는
    # 이대로, A급 리그부터 아래까지"] 외국인으로 정해진 자리에서 정해진
    # 확률로 곧장 브라질을 고르고, 나머지 자리의 추첨(스타/대륙 풀)에서는
    # 브라질을 뺀다 — 기존 추첨이 우연히 뽑는 브라질까지 더해져 목표를
    # 넘지 않게. 브라질 리그(브라질 국적 = 자국)와 면제 등급(SS/S)은 이
    # 블록을 아예 안 타서 예전과 똑같다.
    from constants import BRAZIL_FOREIGN_SHARE, BRAZIL_FOREIGN_EXEMPT_GRADES
    _bra_rule = (team_country != "브라질" and grade not in BRAZIL_FOREIGN_EXEMPT_GRADES)
    if _bra_rule and random.random() < BRAZIL_FOREIGN_SHARE:
        return "브라질", foreign_count + 1
    _skip = {team_country, "브라질"} if _bra_rule else {team_country}
    if is_star and random.random() < STAR_PROB_BY_DEST_GRADE.get(grade, 0.6):
        cand = [(n, r) for n, r in _ALL_COUNTRIES_BY_RANK if n not in _skip]
        # [2026-09 신설, _nat_ceiling_penalty 정의부 주석 참고] 스타 슬롯이
        # 특히 문제였다 — 이 분기는 dest_grade조차 안 넘기고 전세계를
        # 순수 랭크 가중으로 뽑아서, 통가(F등급) 국적이 유벤투스 주전
        # 자리에 배정되는 경로가 여기였다.
        nat = _weighted_country_pick(cand, slot_ovr=slot_ovr) or team_country
        return nat, foreign_count + 1

    same_prob = CONTINENT_SAME_PROB.get(team_continent, 0.7)
    if random.random() < same_prob:
        # 같은 대륙 다른 나라 (FIFA랭크 가중 + 목적지 등급 근접 가중)
        pool = [(n, r) for n, r in _CONTINENT_COUNTRIES.get(team_continent, []) if n not in _skip]
    else:
        # 다른 대륙 (FIFA랭크 가중 + 목적지 등급 근접 가중, "축구 수출국"
        # 위주로 자연스럽게 쏠리되 목적지 등급과 너무 동떨어진 나라는 배제)
        pool = [(n, r) for cont, lst in _CONTINENT_COUNTRIES.items() if cont != team_continent
                for n, r in lst if n not in _skip]
    # youth=True: 시즌 중 생성되는 유망주(은퇴대체·스쿼드 보충 등, ai_lifecycle 호출부)만 —
    # 게임 시작 시 월드 생성(성인 포함)에는 YOUTH_PATH_BONUS를 안 건다.
    nat = _weighted_country_pick(pool, dest_grade=grade, dest_country=team_country,
                                  slot_ovr=slot_ovr, youth=youth,
                                  youth_top=youth_top) or team_country   # [2026-10 A-2] youth_top = 1부 여부
    return nat, foreign_count + 1


# ─── AI 선수 생성 ──────────────────────────────────────────────
# OVR_RANGES는 이제 파일 상단에서 constants.py로부터 가져온다 (단일 소스).
# [2026-08 신설, 신민용 확정: 벤치 인원 확장 1단계] 주전 11자리 뒤에 후보
# 7자리(GK1/DF2/MF2/FW2)를 추가. 아래 TEAM_STARTER_COUNT(=11)로 두 구간을
# 나눠서 쓴다 — 스타 슬롯 추첨(_star_counts)/역할 순번(role_idx, 0~10 고정
# 스케일)은 기존 그대로 앞 11자리(주전)에만 적용하고, 후보 7자리는 별도
# 감쇠 곡선(_bench_target_ovr)으로 생성한다(_generate_team_players 참고).
# 포지션 구성은 실제 벤치 뎁스 관례(GK 1명, 수비 2명, 미드필더 2명,
# 공격수 2명)를 따름 — DF는 CB+RB, MF는 CM+CAM, FW는 ST+LW로 분산.
TEAM_STARTER_COUNT = 11
TEAM_POSITIONS = ["GK","CB","CB","LB","RB","CDM","CM","CAM","LW","RW","ST",
                   "GK","GK","CB","LB","RB","CB","CDM","CM","CAM","ST","LW","RW"]

# [2026-08 신설, 신민용 리포트: "리그에서 아군 후보는 7명인데 적 후보는
# 8명이야 — 후보가 팀마다 다른데, 최소 GK2/DF3/MF3/FW3(11명)~최대
# GK2/DF4/MF4/FW4(14명)로 맞춰줘"] 예전엔 모든 팀이 TEAM_POSITIONS
# 하나(주전11+고정 벤치7)를 그대로 썼다 — 그러다 시즌이 지나 이적으로
# 팀별 인원이 15~22명 사이에서 자연스럽게 벌어지면서(이전에 합의한
# 스쿼드 크기 안전망) "몇 명이 후보인가"도 팀마다 들쭉날쭉해졌다. 이제
# 팀 생성 시점부터 벤치를 포지션 그룹별(GK 고정 2 / DF·MF·FW 각
# 3~4 무작위)로 만들어 벤치가 항상 11~14명, 총 스쿼드 22~25명이 되도록
# 한다 — 팀마다 벤치 "숫자"는 자연스럽게 다르되(11~14 사이), 포지션
# 구성비는 항상 이 틀을 지킨다.
_BENCH_DF_POOL = ["CB", "LB", "RB"]
_BENCH_MF_POOL = ["CDM", "CM", "CAM"]
_BENCH_FW_POOL = ["ST", "LW", "RW"]

# [2026-08 재조정, 신민용 확정: "후보 포지션 비율 — 미드필더 35~40%,
# 수비수 30~35%, 공격수·윙어 20~25%, 골키퍼 5~10%(13명 벤치 기준 각각
# 4~5/4~5/3/1~2명)"] 예전엔 벤치를 GK 고정 2명 + DF/MF/FW 각 3~4명
# (자릿수만 무작위, 그룹 간 비중은 사실상 균등)으로 뽑아서 이 비율과
# 안 맞았다(GK 비중이 과했고 DF·MF·FW가 거의 동률). 이제 자리 하나마다
# 아래 비율(각 구간의 중앙값 — 7.5/32.5/37.5/22.5, 합 100%)로 그룹을
# 먼저 뽑고 그 그룹 풀에서 구체 포지션을 고른다.
_BENCH_GROUP_WEIGHTS = [("GK", 7.5), ("DF", 32.5), ("MF", 37.5), ("FW", 22.5)]
_BENCH_GROUP_POOLS = {"GK": ["GK"], "DF": _BENCH_DF_POOL,
                       "MF": _BENCH_MF_POOL, "FW": _BENCH_FW_POOL}


def roll_bench_position():
    """벤치(후보) 포지션 하나를 위 비율대로 뽑아 구체 포지션 문자열로
    반환한다. _build_squad_positions(팀 최초 생성)와 ai_lifecycle.
    _rebalance_squad_sizes(이적으로 스쿼드가 얇아진 팀에 매 시즌 유망주를
    보충하는 함수)가 이 함수를 공유해야 한다 — 둘 중 하나라도 낡은
    TEAM_POSITIONS(그룹 비중이 이 비율과 다른 옛 고정 리스트)를 계속
    쓰면, 시즌을 거듭할수록 보충되는 인원이 그 낡은 비중 쪽으로 스쿼드
    구성을 다시 끌고 가 버려 이 비율이 서서히 무너진다."""
    groups = [g for g, _w in _BENCH_GROUP_WEIGHTS]
    weights = [w for _g, w in _BENCH_GROUP_WEIGHTS]
    grp = random.choices(groups, weights=weights, k=1)[0]
    return random.choice(_BENCH_GROUP_POOLS[grp])


# ── 주발(foot) ──────────────────────────────────────────────
# [2026-09 신설, 신민용 확정] 주발은 메인 random 스트림을 "한 번도"
# 소비하지 않는다 — player_id와 월드 salt만으로 결정된다.
#
# 이유가 기능이 아니라 실험 설계다. 생성 시점에 random을 한 번 더
# 굴리면 그 뒤 모든 난수가 밀려서, 같은 시드로 돌려도 월드 자체가
# 달라진다. 그러면 나중에 "반대발 풀백 페널티를 0.08로 할까 0.12로
# 할까"를 실측으로 고를 때 페널티 효과와 월드 변화가 섞여서 비교가
# 성립하지 않는다. 결정적 해시로 뽑으면:
#     같은 월드 ├─ 주발 OFF → 기존 월드 그대로
#               └─ 주발 ON  → 같은 선수/같은 세계 + 주발만 추가
# 라는 A/B가 가능하다. game_engine._make_season_estimate_rng이
# random.getrandbits() 대신 crc32 시드를 쓰는 것과 완전히 같은 철학.
#
# [salt를 world_salt와 분리한 이유] get_world_salt()는
# _make_season_estimate_rng이 쓰는 값이고, 최초 계산 시점의 세이브
# 내용(특히 my_player 신원)으로 값이 확정된다. 주발을 월드 생성
# 직후(= 아직 내 선수가 없는 시점)에 채우면서 get_world_salt()를
# 부르면 그 값이 예전보다 이르게, 내 선수 없이 확정돼 버린다 —
# 주발과 아무 상관 없는 시즌 스탯 추정치가 통째로 달라진다.
# 그래서 주발은 같은 방식으로 뽑되 meta 키만 다른 별도 salt를 쓴다.
_foot_salt_cache = None
_FOOT_NS = "player_foot"      # 다른 결정적 추첨과 섞이지 않게 하는 네임스페이스


def _derive_foot_salt(conn):
    """주발 전용 32비트 salt. _derive_world_salt와 같은 방식이되 내
    선수 신원은 쓰지 않는다(월드 생성 직후에도 값이 확정되어야 하므로).
    월드 간 유일성은 초기 로스터(무작위 생성)에서 나온다."""
    import zlib
    parts = [f"foot_start={get_game_start_year()}"]
    try:
        for r in conn.execute(
                "SELECT id, name, ovr FROM ai_players ORDER BY id LIMIT 500"):
            parts.append(f"{r['id']}|{r['name']}|{r['ovr']}")
    except Exception:
        pass
    return zlib.crc32("\x1f".join(parts).encode("utf-8")) & 0xFFFFFFFF


def get_foot_salt(conn=None):
    """meta.foot_salt를 읽거나 없으면 만들어 저장한다(한 번 정해지면
    로스터가 바뀌어도 고정)."""
    global _foot_salt_cache
    if _foot_salt_cache is not None:
        return _foot_salt_cache
    own = conn is None
    if own:
        conn = get_conn()
    try:
        row = conn.execute("SELECT value FROM meta WHERE key='foot_salt'").fetchone()
        if row and row["value"]:
            try:
                _foot_salt_cache = int(row["value"]) & 0xFFFFFFFF
                return _foot_salt_cache
            except (TypeError, ValueError):
                pass
        salt = _derive_foot_salt(conn)
        conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('foot_salt', ?)",
                     (str(salt),))
        _foot_salt_cache = salt
        return salt
    finally:
        if own:
            conn.commit()
            conn.close()


def roll_foot(position, player_id, salt):
    """(포지션, player_id, salt) → '왼발'/'오른발'/'양발'. 순수 함수이며
    random을 쓰지 않는다. 같은 입력이면 언제 불러도 같은 값."""
    import zlib
    from constants import (FOOT_DIST_BY_POS, FOOT_DIST_DEFAULT,
                           FOOT_LEFT, FOOT_RIGHT, FOOT_BOTH)
    left, right, both = FOOT_DIST_BY_POS.get(position or "", FOOT_DIST_DEFAULT)
    total = left + right + both
    if total <= 0:
        return FOOT_RIGHT
    h = zlib.crc32(f"{_FOOT_NS}\x1f{salt}\x1f{player_id}".encode("utf-8")) & 0xFFFFFFFF
    v = h % total
    if v < left:
        return FOOT_LEFT
    if v < left + right:
        return FOOT_RIGHT
    return FOOT_BOTH


def _sub_v2_grant(c):
    """[2026-11-25 SUB_POS_V2] 주발 백필과 같은 자리(새 선수가 생기는 모든 경로가 거치는 곳)에서 생성 부포도 판정한다
    — 주발이 정해진 뒤라야 발 규칙을 지킬 수 있다. V2가 꺼져 있으면 아무것도 안 한다(sub_positions.grant_innate_now)."""
    try:
        from squad import sub_positions as _sp_g
        if _sp_g.v2():
            _sp_g.grant_innate_now(c, "feet")
    except Exception as _e:
        print(f"[SUB-POS V2] 생성 부포 판정 실패(계속 진행): {_e}")


def assign_missing_feet(c=None):
    """foot이 아직 빈 ai_players 행에 결정적 주발을 채운다. 멱등이라
    몇 번을 불러도 결과가 같고, 이미 값이 있는 행은 건드리지 않는다.

    [왜 INSERT 지점마다 안 넣고 이 함수 하나로 모으나] ai_players의
    id가 AUTOINCREMENT라 INSERT를 만드는 시점엔 player_id를 알 수 없다
    — 결정적 해시의 입력이 없다. database._generate_team_players가
    contract_end_year를 "INSERT 직후 MAX(id)부터 역산"으로 채우는
    것과 같은 상황이라, 같은 방식(사후 백필)으로 통일한다. 생성
    지점이 5곳(은퇴교체/빈자리충원/스쿼드보충/물갈이/월드시드)이라
    지점마다 넣으면 하나 빠뜨렸을 때 조용히 빈 값이 남는데, 이
    함수 하나면 앞으로 생길 새 INSERT 경로까지 자동으로 덮는다.
    반환: 이번에 채운 인원 수."""
    own = c is None
    conn = None
    if own:
        conn = get_conn()
        c = conn.cursor()
    try:
        rows = c.execute(
            "SELECT id, position FROM ai_players "
            "WHERE foot IS NULL OR foot=''").fetchall()
        if not rows:
            _sub_v2_grant(c)
            return 0
        salt = get_foot_salt(c if not own else conn)
        payload = [(roll_foot(r["position"], r["id"], salt), r["id"]) for r in rows]
        c.executemany("UPDATE ai_players SET foot=? WHERE id=?", payload)
        _sub_v2_grant(c)
        return len(payload)
    finally:
        if own:
            conn.commit()
            conn.close()


def _build_squad_positions(grade=None, tier=None):
    """팀 하나의 포지션 목록(주전 11 + 벤치)을 새로 만든다. 주전은 기존
    4-4-2 기준 그대로(스타 슬롯/역할 배정 로직이 이 순서에 의존), 벤치는
    매 자리 roll_bench_position()으로 독립 추첨한다. 백업 골키퍼가 한
    명도 없는 팀이 나오지 않도록(주전 GK가 다치거나 이적하면 대체 불가)
    최소 1명은 강제로 보장한다.

    [2026-09 신설, 신민용 리포트: "SS/S 1부는 2부까지, A는 1부만 26명
    고정이라고 했는데 새 게임을 막 시작하면 그게 안 지켜져 있다(분데스
    리가 1부팀이 후보 11명뿐)"] ai_lifecycle._rebalance_squad_sizes가
    시즌 이적시장 이후에만 그 등급/부수 조합을 26명으로 강제하는데,
    이 함수(월드 최초 생성)는 grade/tier와 무관하게 항상 벤치 11~14명
    (=총 22~25명)만 뽑아서, 새 게임 첫 시즌(연도전환 전, 이 함수가 26명을
    맞춰줄 기회가 아직 한 번도 없었던 시점)엔 SS/S/A 최상위팀도 얇은
    스쿼드로 시작했다. ai_lifecycle._rebalance_squad_sizes와 완전히 같은
    등급/부수 조건을 여기서도 그대로 적용해, 최초 생성 시점부터 이미
    26명(벤치 15명)으로 채워지게 한다 — 조건에 안 걸리는 나머지 등급/
    부수는 기존처럼 11~14명 랜덤 그대로 둔다(이번 변경 범위 밖)."""
    starters = ["GK", "CB", "CB", "LB", "RB", "CDM", "CM", "CAM", "LW", "RW", "ST"]
    if (tier == 1 and grade in ("A", "S", "SS")) or (tier == 2 and grade in ("S", "SS")):
        bench_n = 15   # 11(주전) + 15 = 26명 고정
    else:
        bench_n = random.randint(11, 14)
    # [2026-11-02 GK 3명 설계안 1] 후보 GK가 이미 2명(선발 포함 3명)이면 GK가 뽑혀도 다시 뽑는다.
    bench = []
    _bench_gk = 0
    for _ in range(bench_n):
        _bp = roll_bench_position()
        while _bp == "GK" and _bench_gk >= 2:
            _bp = roll_bench_position()
        _bench_gk += (_bp == "GK")
        bench.append(_bp)
    if "GK" not in bench:
        bench[random.randrange(len(bench))] = "GK"
    return starters + bench


# [2026-10-30 신설, constants.WORLD_SQUAD_BY_FORMATION 정의부 주석 참고] 포메이션 선발 칸 → 등록 포지션.
# squad_targets.SLOT_TO_TARGET과 같은 치환이되 ST·CF는 FW로 합치지 않고 그대로 둔다.
_FORMATION_SLOT_TO_REGISTERED = {"LM": "LW", "RM": "RW", "LWB": "LB", "RWB": "RB"}


# [2026-11 신설, 신민용 확정 — 시작 선수단을 포메이션 기준으로 규칙적으로 배열] 예전 시작 생성은 팀 포메이션과
# 무관하게 선발 = 고정 4-4-2형 배열(GK CB CB LB RB CDM CM CAM LW RW ST), 후보 = 자리마다 독립 추첨(수비 자리는
# CB·LB·RB 각 1/3)이었다. 실측(새 월드, 약 11,400팀): 26명 팀 GK 2명 68~72%, CB 3명 이하 61%, 풀백이 CB보다
# 3명+ 많은 팀 27%, 한쪽 풀백 4명+ 27%, 포메이션 선발 칸을 제 포지션으로 못 채우는 팀 45%.
# 이제 선발 = 그 팀 시드 포메이션의 선발 칸(등록 포지션: LM→LW, RM→RW, LWB→LB, RWB→RB), 후보 = 아래 규칙으로
# 정한 인원표(난수 없음, 포메이션·인원별로 항상 같다):
#   · GK는 SEED_RULED_GK명(3) 고정 — 26명 팀은 반드시 3명(전 클럽 GK 3명 원칙).
#   · 필요 인원: CB = 선발 + 2, 선발에 있는 포지션 = 선발 + 1, 선발에 없는 포지션 = 1(포메이션이 바뀌어도
#     선발 칸이 비지 않게 — 시즌 중 포메이션 재검토는 선수단 적합도를 본다).
#   · 남는 자리는 CB → 선발 중원(선발 많은 순) → 없는 중원(2명까지) → FW → LB → RB → LW → RW 순서로 한 명씩,
#     상한 = max(SEED_RULED_HI_26, 필요 인원)(26명 기준 권장표: CB 4~5, LB·RB 2~3, CDM 2~3, CM 3~4, CAM 2~3,
#     LW·RW 1~2, ST 2~3 — 신민용 제시).
#   · 인원이 모자라는 작은 팀(22~25명)은 없는 중원 커버 → FW 백업 → 측면 백업 → 중원 백업 순으로 줄인다.
#   · 후보 순서(후보 목표 OVR이 순번마다 감쇠): 1번째 백업을 포지션마다 돌아가며 먼저, 3번째 GK는 맨 끝.
# 총원 규칙(SS·S·A 1부, S·SS 2부 26명 / 나머지 22~25명)과 스타 슬롯·OVR·국적 로직은 그대로다. 스타 가중치는
# 포메이션 선발 칸 기준 보정(star_slot_weights_calibrated)을 쓴다. 시즌 중 보충·이적시장은 이 스위치와 무관하다
# (다음 단계). False면 예전 경로 그대로(WORLD_SQUAD_BY_FORMATION 등 기존 스위치도 그대로 우선).
SEED_SQUAD_RULED_BY_FORMATION = True
SEED_RULED_GK = 3
SEED_RULED_HI_26 = {"CB": 5, "LB": 3, "RB": 3, "CDM": 3, "CM": 4, "CAM": 3, "LW": 2, "RW": 2, "FW": 3}
_RULED_FIELD = ("CB", "LB", "RB", "CDM", "CM", "CAM", "LW", "RW", "FW")
_RULED_MIDS = ("CDM", "CM", "CAM")
_RULED_PLAN_CACHE: dict = {}
import collections   # [2026-11] _ruled_squad_plan


def _ruled_squad_plan(formation, n):
    """(선발 등록 포지션 11개, 후보 포지션 목록) — 위 규칙. 포메이션·총원별 결정론(캐시)."""
    key = (formation, n)
    hit = _RULED_PLAN_CACHE.get(key)
    if hit is not None:
        return hit
    starters = [_FORMATION_SLOT_TO_REGISTERED.get(x, x) for x in _FORMATION_SLOTS_FOR_SEED[formation]]
    s = collections.Counter(("FW" if p in ("ST", "CF") else p) for p in starters if p != "GK")
    need = {p: (s[p] + 2 if p == "CB" else (s[p] + 1 if s[p] > 0 else 1)) for p in _RULED_FIELD}
    hi = {p: max(SEED_RULED_HI_26[p], need[p]) for p in _RULED_FIELD}
    cnt = dict(need)
    gk_total = max(1, SEED_RULED_GK)
    field_n = n - gk_total
    mids_present = sorted([m for m in _RULED_MIDS if s[m] > 0], key=lambda m: (-s[m], _RULED_MIDS.index(m)))
    mids_absent = [m for m in _RULED_MIDS if s[m] == 0]
    add_order = ["CB"] + mids_present + mids_absent + ["FW", "LB", "RB", "LW", "RW"]
    while sum(cnt.values()) < field_n:
        moved = False
        for p in add_order:
            if sum(cnt.values()) >= field_n:
                break
            if cnt[p] < hi[p] and not (p in mids_absent and cnt[p] >= 2):
                cnt[p] += 1
                moved = True
        if not moved:                      # 상한이 다 찼으면(이론상 28명 초과) 같은 순서로 그냥 더한다
            for p in add_order:
                if sum(cnt.values()) >= field_n:
                    break
                cnt[p] += 1
    floor = {p: (max(s[p] + 1, 3) if p == "CB" else max(s[p], 1)) for p in _RULED_FIELD}
    for m in mids_absent:
        floor[m] = 1 if m == "CM" else 0
    cut_order = mids_absent + ["FW", "LW", "RW"] + mids_present[::-1] + ["LB", "RB", "CB"]
    while sum(cnt.values()) > field_n:
        moved = False
        for p in cut_order:
            if sum(cnt.values()) <= field_n:
                break
            if cnt[p] > floor[p]:
                cnt[p] -= 1
                moved = True
        if not moved:
            break
    # 후보 목록 — 선발 인원을 뺀 나머지, 1번째 백업부터 포지션별로 돌아가며. 3번째 GK는 맨 끝.
    bench_left = {p: cnt[p] - s[p] for p in _RULED_FIELD}
    gk_bench = gk_total - 1
    bench = []
    if gk_bench >= 1:
        bench.append("GK")
    order = ["CB"] + mids_present + ["FW", "LB", "RB", "LW", "RW"] + mids_absent
    while any(v > 0 for v in bench_left.values()):
        for p in order:
            if bench_left[p] > 0:
                bench.append("ST" if p == "FW" else p)
                bench_left[p] -= 1
    bench.extend(["GK"] * max(0, gk_bench - 1))
    out = (starters, bench)
    _RULED_PLAN_CACHE[key] = out
    return out


def _build_squad_positions_ruled(grade=None, tier=None, formation=None, youth=False):
    """[2026-11] 시작 선수단 포지션 목록(선발 11 + 후보) — SEED_SQUAD_RULED_BY_FORMATION 주석 참고.
    총원 난수(22~25명 팀의 randint)는 _build_squad_positions와 같은 자리에서 한 번만 쓴다.
    [2026-11-21 클럽 선수단 운영 개편] CLUB_LEDGER_MODE가 "world"·"full"이면 후보 = 공통 수요 장부 목표표
    (포메이션, C안 인원 T) − 선발(club_ledger.bench_positions, T − 11명, 난수 없음). 선발 11명은 그대로."""
    from squad import squad_targets as _sqt
    f = _sqt._formation(formation)
    from squad import club_ledger as _cl
    if _cl.world_on():
        starters, _bench_old = _ruled_squad_plan(f, TEAM_STARTER_COUNT + 11)
        T = _cl.target_size(grade, tier, youth)
        return list(starters) + _cl.bench_positions(f, T)
    if (tier == 1 and grade in ("A", "S", "SS")) or (tier == 2 and grade in ("S", "SS")):
        bench_n = 15
    else:
        bench_n = random.randint(11, 14)
    starters, bench = _ruled_squad_plan(f, TEAM_STARTER_COUNT + bench_n)
    return list(starters) + list(bench)


def _world_squad_by_formation_on():
    import constants as _Cw
    # [2026-10-31] SQUAD_BY_FORMATION_V3(선수단 생성·보충만 떼어 낸 스위치)도 포메이션 기준 월드 생성.
    # [2026-10-31] V3.1도 같다(V3 선수단 생성 경로를 그대로 쓴다).
    return bool(getattr(_Cw, "WORLD_SQUAD_BY_FORMATION", False) or getattr(_Cw, "SQUAD_BY_FORMATION_V3", False)
                or getattr(_Cw, "SQUAD_BY_FORMATION_V31", False))


_GEN_ALTS_CACHE: dict = {}


def _gen_alt_formations(formation, n, tendency):
    """[2026-10-30 2차] 월드 생성용 대체 포메이션 — 포메이션 재검토와 같은 점수식
    (formation_logic.alt_formations, 상위 8개). 감독이 아직 없으므로 팀 전술 성향(tactic_tendency)만,
    계열 가산 없음. 선수단 적합도는 이 팀이 받을 기본 목표표(대비 인원 전) 포지션으로 계산한다
    (OVR은 아직 없으므로 같은 값) — (포메이션, 인원, 성향)마다 같은 값이라 캐시한다. 난수 미소비."""
    key = (formation, n, tendency)
    hit = _GEN_ALTS_CACHE.get(key)
    if hit is not None:
        return hit
    from squad import squad_targets as _sqt
    from squad import formation_logic as _fl
    tgt = _sqt.position_targets(formation, n)
    roster = []
    for p in _sqt.TARGET_POSITIONS:
        for _ in range(tgt[p]):
            roster.append({"position": ("ST" if p == "FW" else p), "ovr": 70})
    alts = _fl.alt_formations(_fl.prep_roster(roster), formation, tendency or "BALANCED")
    _GEN_ALTS_CACHE[key] = alts
    return alts


def _build_squad_positions_by_formation(grade=None, tier=None, formation=None, tendency=None):
    """[2026-10-30 신설, 신민용 승인] 포메이션 기준 선수단 포지션 목록(선발 11 + 후보).
    · 선발 11명 = 그 포메이션 선발 칸을 등록 포지션으로(순서도 슬롯 순서 그대로 — 스타 가중치가
      이 순서에 맞춰 계산된다, _generate_team_players).
    · 총원 규칙은 _build_squad_positions와 같다(SS·S·A 1부, S·SS 2부 26명 / 나머지 22~25명 무작위).
    · 후보: GK를 목표(3명)까지 먼저 채우고(난수 미소비), 나머지는 목표표 부족분 85% / 목표 비율 15%
      (squad_targets.choose_target_position, 시즌 보충과 같은 함수) — 상한(목표+1, 목표 0이면 1)에
      닿은 칸은 후보에서 빠져 다른 칸으로 넘어간다. FW는 ST 75 / CF 25(시즌 보충과 같은 비율).
    · 후보 순서는 마지막에 한 번 섞는다 — 후보 목표 OVR이 순번마다 감쇠(_bench_target_ovr)하므로,
      부족분 추첨 순서를 그대로 두면 부족이 큰 포지션이 높은 순번을 가져간다.
    · [2026-10-30 2차] 목표표에 대체 포메이션 대비 인원을 넣는다(squad_targets.team_targets —
      필수 대비 포지션 1명은 GK 다음에 확정(난수 미소비), 나머지는 같은 85/15 추첨)."""
    import constants as _Cw
    from squad import squad_targets as _sqt
    f = _sqt._formation(formation)
    starters = [_FORMATION_SLOT_TO_REGISTERED.get(s, s) for s in _FORMATION_SLOTS_FOR_SEED[f]]
    if (tier == 1 and grade in ("A", "S", "SS")) or (tier == 2 and grade in ("S", "SS")):
        bench_n = 15
    else:
        bench_n = random.randint(11, 14)
    n = TEAM_STARTER_COUNT + bench_n
    # [2026-10-31] V3만 켜져 있으면(기존 스위치 꺼짐) 대체 포메이션 대비 인원(2차)을 쓰지 않는다 — 빈 대체
    # 목록이면 team_targets/team_max/mandatory_cover가 기본 목표표(GK 3명)와 같다.
    alts = (_gen_alt_formations(f, n, tendency) if getattr(_Cw, "WORLD_SQUAD_BY_FORMATION", False) else ())
    tgt = _sqt.team_targets(f, n, alts)
    mx = _sqt.team_max(f, n, alts)
    held = _sqt.held_counter(starters)
    bench_tp = []
    while held["GK"] < tgt["GK"] and len(bench_tp) < bench_n:
        bench_tp.append("GK")
        held["GK"] += 1
    for p in sorted(_sqt.mandatory_cover(f, alts), key=_sqt.TARGET_POSITIONS.index):
        if held[p] == 0 and tgt[p] > 0 and len(bench_tp) < bench_n:
            bench_tp.append(p)
            held[p] += 1
    while len(bench_tp) < bench_n:
        tp = _sqt.choose_target_position(f, n, held, random, _Cw.SQUAD_TARGET_EXCEPTION_PROB,
                                         max_table=mx, alts=alts)
        if tp is None:   # 방어 — 합계상 일어나지 않는다(상한 합 > N)
            tp = next((p for p in _sqt.TARGET_POSITIONS if held[p] < mx[p]), "CM")
        held[tp] += 1
        bench_tp.append(tp)
    bench = []
    for tp in bench_tp:
        if tp == "FW":
            bench.append("CF" if random.random() < _Cw.SQUAD_TARGET_CF_SHARE else "ST")
        else:
            bench.append(tp)
    random.shuffle(bench)
    return starters + bench

KEY_STATS_BY_POS = {
    "GK":  ["positioning","concentration","mental","jump","stamina"],
    "CB":  ["tackling","heading","jump","positioning","concentration"],
    "LB":  ["tackling","speed","passing","stamina","positioning"],
    "RB":  ["tackling","speed","passing","stamina","positioning"],
    "CDM": ["tackling","passing","positioning","stamina","concentration"],
    "CM":  ["passing","dribbling","positioning","stamina","shooting"],
    "CAM": ["passing","dribbling","shooting","positioning","setpiece"],
    "LW":  ["dribbling","speed","shooting","passing","positioning"],
    "RW":  ["dribbling","speed","shooting","passing","positioning"],
    "CF":  ["shooting","dribbling","passing","positioning","heading"],
    "ST":  ["shooting","heading","jump","speed","positioning"],
}

# 등급별 팀내 역할 위계 프로파일.
#   ace_lo : 팀에이스 목표 = (tier top) * (ace_lo ~ 1.00)  (팀 강도에 따라)
#   spread : 에이스 대비 11번째(벤치) 하락폭. 상위 등급일수록 층이 얇음(다 잘함).
#   상위 리그는 선수층이 고르고(작은 spread), 하위 리그는 편차가 큼.
# [편차 축소] 기존 값은 A등급 기준 같은 K리그1 안에서도 최약팀 벤치가
# 최강팀 에이스보다 최대 -13(84*0.93*0.91=71 vs 84) 가까이 벌어져,
# 신민용이 "같은 1부인데 팀간 OVR 격차가 너무 크다"고 지적해 전 등급
# 공통으로 ace_lo를 올리고 spread를 줄여 팀간 편차를 좁혔다.
# (전 세계 모든 리그가 이 등급 중 하나를 쓰므로 국가 구분 없이 전부 적용됨)
#
# [2026-07 재조정 — 팀 "내" 편차 확대] 위 조정이 팀 간(강팀 vs 약팀) 편차는
# 잘 좁혔지만, 그 여파로 팀 "내" 편차(에이스 vs 막내)까지 SS/S/A에서
# 5~6%로 지나치게 좁아져 — 실측: EPL 최약팀도 11명 전원이 91~96 OVR로
# 몰림. 이러면 "이 팀에 월드클래스가 몇 명"이라는 개념 자체가 사라지고
# 다 고르게 최상급이 되어버린다(신민용 지적: SS/S는 팀에 월클 2~3명 —
# 강팀은 최대 4명 — 정도가 현실적이고, 나머지는 그보다 확실히 낮아야
# 한다). SS/S/A만 spread를 큰 폭으로 넓혀 팀 내 상~하위 격차를 되살렸다
# (B~F는 기존값 유지 — 그쪽은 지적 대상이 아니었음). 팀 간 편차(ace_lo)는
# 그대로 둬서 앞서 고친 부분은 유지된다 — 스타 몇 명은 여전히 리그
# 최상위에 근접하되(아래 STAR_COUNT_BY_GRADE로 명시적으로 보장), 나머지
# 다수는 확실히 그보다 낮은 지점으로 벌어진다.
TEAM_ROLE_PROFILE = {
    # ace_lo: 최약팀 에이스 = tier_top * ace_lo (강팀은 *1.0까지)
    # spread: 에이스 대비 11번째 선수(벤치) 하락폭.
    "SS": {"ace_lo": 0.96, "spread": 0.22},
    "S":  {"ace_lo": 0.96, "spread": 0.25},
    "A":  {"ace_lo": 0.95, "spread": 0.28},
    "B":  {"ace_lo": 0.94, "spread": 0.07},
    "C":  {"ace_lo": 0.93, "spread": 0.08},
    "D":  {"ace_lo": 0.92, "spread": 0.09},
    "E":  {"ace_lo": 0.91, "spread": 0.10},
    "F":  {"ace_lo": 0.90, "spread": 0.11},
}

# [2026-07 신설, 2차 개편] 등급별 '스타 슬롯' 개수 — 팀마다 실제로 월드클래스/
# 엘리트 선수가 몇 명인지 명시적으로 정해서 배치한다(스타는 위 spread에 따른
# 완만한 하락 곡선을 무시하고 리그 최상위권 OVR로 직접 꽂아 넣는다).
# team_strength(0~1, 1=리그 최강팀)가 높을수록 스타 수가 늘어난다.
#
# [2차 개편 — 신민용 지적] "SS/S 1부는 월드클래스+엘리트로만 구성돼야 한다
# (그냥 그런 선수가 없어야 함)" — 그래서 SS/S는 월드클래스를 뺀 나머지
# 11자리 전부를 엘리트로 채운다(el_fill_rest=True, el_base/el_bonus 무시).
# 반면 A등급은 "엘리트가 상위권뿐 아니라 하위권도 있고, 아예 엘리트가 없는
# 팀도 있다"는 지적대로 엘리트 슬롯 수 자체를 적게 두고 나머지는 기존
# 완만한 곡선(_target_ovr, 넓은 spread)에 맡긴다 — 그 결과 A는 최상위 몇
# 자리만 엘리트/월클이고 나머지는 자연스럽게 쭉 낮아지는 분포가 된다.
#
# el_offset: 그 등급의 '엘리트'가 리그 상한에서 얼마나 아래(오프셋 범위)에
# 형성되는지. SS/S는 상한 바로 아래(대부분 90 초중반) — "엘리트 대부분
# 상위권". A는 오프셋을 더 크게 둬서 상한보다 확실히 아래(하위권 엘리트,
# 88~91 안팎)로 형성되게 한다 — S와 A가 둘 다 "엘리트"를 갖더라도 실제
# OVR대가 다르게 나오는 이유.
STAR_COUNT_BY_GRADE = {
    "SS": {"wc_base": 2, "wc_bonus": 2, "el_fill_rest": True,  "el_offset": (4, 9)},
    "S":  {"wc_base": 2, "wc_bonus": 1, "el_fill_rest": True,  "el_offset": (4, 9)},
    "A":  {"wc_base": 0, "wc_bonus": 1, "el_fill_rest": False, "el_offset": (8, 16),
           "el_base": 1, "el_bonus": 2},
}

# [2026-10 신설, 신민용 확정 — 파워랭킹 2단계 ①] SS와 S의 차이는 "연봉(돈)"뿐이어야 한다.
# 그런데 선수단 생성 규칙 몇 곳이 SS(잉글랜드)에만 따로 후했다: 1부 월드클래스 자리
# (wc_bonus 2 vs 1), 스타 슬롯 약팀 감산 상한(1.0 vs 4.0), 2부 월드클래스 감산(-1 vs -2),
# 일반 곡선 하락폭(spread 0.22 vs 0.25), 은퇴대체 신인 스타 확률((0.20,0.45) vs (0.14,0.50)).
# 실측(새 월드 3시드): 잉글랜드 명문3 97+ 3.8명 vs 스페인 2.7명 — 처음 파워랭킹 1~4위가
# 항상 잉글랜드 명문3이던 원인 중 하나. True면 이 생성 규칙들만 SS를 S로 보고 처리한다.
# 리그 위상(COUNTRY_LEAGUE_OVR_OVERRIDE 범위·하한, 외국인 상한, 연봉, 이적 구매 확률,
# 리그 파워 보정 F1)은 그대로 — 바뀌는 건 "같은 리그 범위 안에서 스타를 몇 명, 얼마나
# 높게 꽂느냐"뿐이다. False면 예전과 100% 동일.
SS_STAR_RULES_AS_S = True


# [2026-10 신설] 새 월드 생성 때 선수 OVR이 그 팀 성장 상한(compute_ai_growth_cap)을 넘지 않게
# 한다 — _generate_team_players의 같은 이름 사용처 주석 참고.
SEED_OVR_WITHIN_GROWTH_CAP = True

# [2026-10 신설, 신민용 확정 — 일본 최상위층 완화] 새 월드 생성 때 이 국적 선수의 OVR이 cap을
# 넘으면 keep_prob 확률로만 그대로 두고, 나머지는 floor~cap 사이로 내린다(잠재력도 cap으로 제한).
# 지금은 cap 이하인데 잠재력만 cap을 넘는 선수도 같은 비율로만 남긴다. 실측(새 월드 3시드):
# 일본은 국대 A급 최하위(상위11 92.4, 미국·멕시코보다 낮음)인데 95+가 시드당 1.7명(리버풀
# RW 95 등) — 목표는 95+ 0~0.7명, 90~94 9~11명, 상위11 91.5~92.2, 상위23 89.0~89.8, 빅5 1부
# 10~14명. 국대 등급·J1 범위·수출 배율(EXPORTER_STRENGTH/STAR_EXPORTER_STRENGTH)은 그대로 —
# 바뀌는 건 "생성 직후 최상위 구간"뿐이다. 시즌 중 새로 생기는 선수(은퇴대체 등)에는 적용
# 안 됨. 빈 딕셔너리면 예전과 100% 동일.
NAT_TOP_OVR_SOFT_CAP = {"일본": {"cap": 94, "floor": 92, "keep_prob": 0.3},
                        # [2026-11 신설, 신민용 확정 — 미국 OVR 밸런스 3단계] 미국은 일본보다 느슨하게: 자연적인
                        # 95+는 남기고 시작 월드에서 튀는 경우(실측 10월드 중 한 곳 95+ 7명)만 줄인다. keep_prob는
                        # 시작 월드 12개 비교로 정함(사전 기준: 95+ 평균 ≤1.2, 4명+ 월드 ≤1, 97+ ≤1 전 월드, 90~94 ≥12,
                        # 상위11 ≥91.0 — 통과하는 가장 높은 값): 0.5는 97+ 2명 월드(98·97)·90~94 11.6으로 미달,
                        # 0.3 통과(95+ 평균 0.25, 97+ 최대 1, 90~94 12.3, 상위11 92.1).
                        "미국": {"cap": 94, "floor": 92, "keep_prob": 0.3}}

# [2026-10 신설, 신민용 확정 — 한국 최상위층 기준] 목표: 95+ 0명(역사적 예외도 기본값으론 없음),
# 92~94 0~1명(세계적 스타급), 90~91 1~3명(대표팀 핵심·유럽 상위권 경쟁력), 85~89 여러 명.
# 실측(새 월드 3시드): 게임 시작은 이미 기준 안(92+ 0명, 90~91 1~2명)인데 5시즌 뒤 95+가
# 3시드 중 2개에서 1명씩, 92~94가 한 시드에서 2명 — 경로는 (1) 국대 B등급 브레이크아웃
# (_apply_intl_breakout, 목표 92~96·3%는 97~99를 OVR에 직접 반영) (2) 시즌 중 성장(잠재력이 높은
# 유망주, 2026-10 A-2 유럽 상위 클럽 경로 포함). 이 국적은 OVR 상한을 cap으로 두고, 선수 ID로
# 정해지는 rare_prob 비율의 선수만 rare_cap까지 허용한다(난수 미사용 — 같은 선수는 항상 같은
# 판정). 적용 지점: ai_lifecycle._age_and_progress(성장 상한), _apply_intl_breakout(목표 OVR).
# 이미 상한 위에 있는 선수를 깎지는 않는다(성장만 막음). 빈 딕셔너리면 예전과 100% 동일.
# [2026-11-06 신민용 지시 — 한국 상한 해제] 한국에만 걸린 이 상한 때문에 한국은 95가 구조적으로 불가능했고, 상한이 없는
# 태국(D급)보다 최상위가 낮게 나오는 역전이 생겼다. 일단 비운다(빈 딕셔너리 = 이 상한이 생기기 전과 같은 동작 — 성장 상한·
# 브레이크아웃 목표 모두 다른 국가와 같은 규칙). 예전 값: {"대한민국": {"cap": 91, "rare_cap": 94, "rare_prob": 0.15}}
NAT_OVR_CEILING = {}


def nat_ovr_ceiling(nat, pid):
    """이 국적·선수의 OVR 상한. 표에 없는 국적이면 None."""
    cfg = NAT_OVR_CEILING.get(nat)
    if not cfg:
        return None
    rare = ((int(pid) * 2654435761) & 0xFFFFFFFF) % 10000 < cfg["rare_prob"] * 10000
    return cfg["rare_cap"] if rare else cfg["cap"]


def star_rule_grade(grade):
    """선수단 생성 규칙(스타 수·감산·곡선·신인 스타 확률)용 등급. SS_STAR_RULES_AS_S가
    켜져 있으면 SS를 S로 바꿔 돌려준다 — 리그 범위·연봉 등은 원래 등급을 그대로 쓴다."""
    return "S" if (SS_STAR_RULES_AS_S and grade == "SS") else grade


# [2026-08 신설, 신민용+GPT 교차검토 합의] B/C 등급 국가라도 그 나라의
# 진짜 간판 클럽(prestige_level 높은 팀)만 예외적으로 소규모 스타 슬롯을
# 받게 하는 화이트리스트. min_level 미만인(또는 등록 안 된) 팀은 전혀
# 영향 없음 — 그 나라의 일반 팀들은 기존 등급 그대로다. 남아공은 격차가
# 가장 커서(실측 68.56 → 목표 82) el_base/el_bonus를 가장 크게 뒀다.
GLOBAL_PRESTIGE_STAR_CFG = {
    # [2026-08 1차 실측 후 재조정] el_base=2/el_bonus=3(최대 5개 엘리트)로는
    # 11자리 중 나머지 6자리가 여전히 B급 완만한 곡선(ace_lo 0.94)에 깔려
    # 평균이 목표(86)에 크게 못 미쳤다(실측 80.44/81.14) — S등급의
    # el_fill_rest에 가깝게 슬롯 수를 대폭 늘린다.
    # [2026-08 2차 실측 후 재조정] slot 수만으로는 2차 실측(84.11/83.92)이
    # 여전히 목표(86)에 2점 가까이 못 미쳤다 — el_offset을 기본(6,14)보다
    # 좁혀서(4,9) 엘리트 슬롯 자체의 목표 OVR도 같이 끌어올린다.
    "이집트":       {"wc_base": 1, "wc_bonus": 1, "el_base": 7, "el_bonus": 3, "min_level": 2, "el_offset": (4, 9)},
    "모로코":       {"wc_base": 1, "wc_bonus": 1, "el_base": 7, "el_bonus": 3, "min_level": 2, "el_offset": (4, 9)},
    # [2026-08 2차 실측 후 재조정] 격차가 가장 커서(2차 실측 78.98, 목표
    # 81~82) 이집트/모로코보다도 더 크게 밀어올린다.
    "남아프리카공화국": {"wc_base": 1, "wc_bonus": 1, "el_base": 8, "el_bonus": 3, "min_level": 2, "el_offset": (3, 8)},
    # [2026-08 신설, 신민용 요청: "튀니지도 등급 B로, 1부 OVR 83대로"]
    # 에스페랑스 드 튀니스/클럽 아프리캥(레벨3) — 이집트·모로코와 동일 패턴,
    # 목표가 그보다 약간 낮아(83 vs 86) el_base/offset을 살짝 보수적으로.
    "튀니지":       {"wc_base": 0, "wc_bonus": 1, "el_base": 5, "el_bonus": 3, "min_level": 2, "el_offset": (5, 10)},
    # [2026-08 신설, 신민용 요청: "캐나다도 평균 OVR 82쯤으로, 등급도 B로"]
    # 포지 FC(레벨3)만 명문 등록돼 있어 min_level=2로 둬도 사실상 레벨3만
    # 해당 — 목표가 이집트/모로코/튀니지보다 낮아(82) 슬롯을 더 보수적으로.
    "캐나다":       {"wc_base": 0, "wc_bonus": 1, "el_base": 4, "el_bonus": 2, "min_level": 2, "el_offset": (5, 10)},
    # [2026-09 신설, 신민용 확정: "사우디는 prestige_clubs.py 소속 팀(알
    # 힐랄/알나스르/알이티하드/알아흘리)만 84~88로 하고 나머지 1부는 J리그
    # 상/중/하위권보다 낮게" — J리그 대비 목표: 빅4(레벨2 이상 전부 포함,
    # min_level=2)는 J리그 최상위(약 80~81)보다도 높은 84~88, 빅4를
    # 제외한 나머지 1부는 J리그 상/중/하위권 전부보다 낮게(위
    # COUNTRY_LEAGUE_OVR_OVERRIDE 사우디 항목을 68~79로 낮춰서 처리).
    # extra_bonus는 이 나라만의 추가 필드(_generate_team_players의
    # _star_prestige_bonus 계산부 참고) — 국가 상한(tier_top)을 낮추면서도
    # 빅4만 그 위로 다시 밀어올리기 위한 값이라, 다른 GLOBAL_PRESTIGE_
    # STAR_CFG 등록국(이집트 등, extra_bonus 키 자체가 없음)에는 전혀
    # 영향이 없다. el_base=10/wc_base=1로 11자리 대부분을 스타 슬롯으로
    # 채우고(이집트처럼 "거의 전원 스타"), 어린 스타 슬롯 선수가 country
    # 하한(68)까지 추락하지 않도록 하는 별도 하한도 같이 넣었다(아래
    # _generate_team_players의 "_is_gp_star_here" 분기 참고). 헤드리스
    # 재현(각 250회 평균): 알 힐랄(레벨3) 84.0~85.9, 알 나스르/알아흘리/
    # 알 이티하드(레벨2) 82.7~84.8 — 전 구간 84~88 목표 안에 들어옴.
    # [2026-09 재조정, 신민용 리포트: "28세 CAM OVR 99가 알 이티하드에서
    # 시작한다 — OVR 최상위는 무조건 5대리그여야 하고, 97 이상은 명문3
    # 보정을 받은 팀으로 가야 한다. 사우디는 딱 80 중후반이 맞다"]
    # extra_bonus 18은 사우디 상한(tier_top=79)에 그대로 얹혀서
    # 스타 슬롯 목표를 79-uniform(0,4)+(3.0|2.0+18) = 95~100으로 만들고
    # 있었다 — 유저가 본 99가 정확히 이 식에서 나온 값이다. 그런데 팀
    # '평균'은 84~85로 목표 안에 들어와 있었는데, 그건 _MAX_ELITE_PER_TEAM
    # (5) 때문에 스타 슬롯이 7자리에서 끊기고 남은 주전 4자리가 일반
    # 곡선(68~79)으로 떨어져 70대가 섞인 결과였다(실측 주전최저 69~72).
    # 그래서 "슬롯 수를 11자리 전부로 늘리고(max_elite=10) extra_bonus를
    # 18→7로 대폭 낮춘다"로 바꾼다 — 같은 평균을 기형 분포가 아니라
    # 균일 분포로 재현하는 쪽이다. el_offset도 슬롯이 늘어난 만큼
    # (1,4)→(0,3)으로 좁혀 엘리트 자리끼리의 편차를 줄였다.
    # 헤드리스 재현(각 200회, 실제 생성 함수 그대로):
    #   알 힐랄(레벨3, ts=1.0)  주전11평균 87.1 / 최고 90.5 / 주전최저 83.6
    #   레벨2 빅3(ts 0.6~0.9)   주전11평균 84.5~85.4 / 최고 88.1~89.2
    # → 기존 확정 목표(빅4 84~88) 안에 그대로 들어오면서, 최고 OVR이
    #   96~97 → 88~90으로 내려와 "97+는 전부 5대리그"가 성립한다.
    # wc_base/wc_bonus를 0으로 — 월드클래스 슬롯은 "리그 상한 바로 밑"
    # (tier_top - uniform(0,4))이라 엘리트보다 편차가 크고, 사우디처럼
    # 상한이 보너스로 끌어올려진 나라에서는 이 한 자리가 혼자 90~91까지
    # 튀어서 "사우디는 80 중후반" 원칙을 깬다(실측: 알 힐랄 최고 91).
    # 11자리 전부 엘리트(el_offset (0,3), 폭 3점)로 채워 균일하게 만들고,
    # 빠진 상단만큼 extra_bonus를 7→8로 1점 보정한다.
    "사우디아라비아": {"wc_base": 0, "wc_bonus": 0, "el_base": 11, "el_bonus": 0,
                    # [2026-09 재조정 3차, 신민용 확정: "사우디 명문팀은 85까지
                    # 갈 수 있는 느낌"] 국가 범위를 68~79→76~83으로 올린 만큼
                    # (tier_top 79→83) extra_bonus를 8→2로 내린다 — 알 힐랄
                    # 목표가 tier_top+extra ≈ 85~86(헤드리스: extra 2일 때 빅4 82.4~84.0
                    # → 1점 올려 3), 레벨2 빅3는 그보다 1~2점 아래.
                    "min_level": 2, "el_offset": (0, 3), "extra_bonus": 3,
                    "max_elite": 11, "young_gap": {3: 2, 2: 3, 1: 4},
                    # decoupled_young_floor: 아래 _generate_team_players의
                    # 어린 스타 슬롯 하한 계산에서, country override의 lo
                    # 대신 이 팀 자체 상한(tier_top+prestige_bonus) 기반
                    # 하한을 쓰게 하는 옵트인 플래그 — 명시적으로 True를
                    # 준 나라만 적용되고, 이 키가 없는 이집트/모로코/남아공/
                    # 튀니지/캐나다는 기존 동작 그대로다.
                    "decoupled_young_floor": True},
}

_MAX_WORLDCLASS_PER_TEAM = 4
# SS/S 1부는 "월클+엘리트로만" 구성이므로 엘리트에 상한을 두지 않는다
# (el_fill_rest=True면 남는 자리 전부). A처럼 el_fill_rest=False인 등급만
# 아래 상한이 적용된다.
_MAX_ELITE_PER_TEAM = 5
# [2026-07] SS/S 1부는 baseline(_target_ovr) 경로로 떨어지는 자리가 없어야
# 하지만(el_fill_rest=True라 전원 스타 배정), 방어적으로 혹시 남는 자리가
# 생기면 이 바닥 밑으로는 절대 안 내려가게 한다(TALENT_TIERS elite 하한과
# 동일한 88).
ELITE_FLOOR_BY_GRADE = {"SS": 88.0, "S": 88.0}


# [2026-09 신설, 신민용 요청] ai_players.creation_source에 들어가는 값.
# "어디에서 생성됐는가를 추측하면 안 되고 생성 함수 하나하나에 출처 태그를
# 박아서 추적하는 게 제일 빠름" — 실제 INSERT 지점은 6곳뿐이고, 각 지점의
# 사유는 정적으로 확정돼 있어서 INSERT 자리에 상수를 그대로 박는다
# (사후 백필 방식은 assign_missing_feet이 apply_squad_turnover_after_movement
# 뒤에서 호출되지 않아 한 경로를 놓쳤던 전례가 있어 쓰지 않는다).
CREATION_SOURCES = {
    "seed":          "월드 최초 생성(_generate_team_players)",
    "retire_repl":   "은퇴 대체(_retire_and_replace)",
    "offer_vacancy": "오퍼 공석 마감 충원(_fill_offer_vacancies)",
    "squad_topup":   "스쿼드 최소인원 미달 보충(_rebalance_squad_sizes)",
    "pos_swap":      "포지션 뎁스 교체(_rebalance_squad_sizes)",
    "promo_rebuild": "승강 직후 스쿼드 물갈이(apply_squad_turnover_after_movement)",
    "youth_intake":  "유스 영입 — 산하팀 연령 초과 정리로 나간 자리 1:1 충원(ai_lifecycle._affiliate_intake)",
}


def _squad_ovr_hard_min(country, tier, team_name):
    """[2026-09 신설, 신민용 요청] (리그 하한, 명문 하한) 두 값을 돌려준다.
    둘의 적용 규칙이 다르기 때문에 합치지 않는다:

      · 리그 하한(COUNTRY_LEAGUE_OVR_HARD_MIN) — **나이 무관** 적용.
        신민용 지정: "분데스 실제 최저 선수 너무 낮아 86정도는 높여줘,
        프랑스가 아무리 낮아도 85, 스페인과 이탈리아는 87." 즉 화면에
        보이는 그 리그의 최저 선수 자체를 올리라는 요구이므로 유망주도
        포함한다.
      · 명문 하한(PRESTIGE_OVR_HARD_MIN) — **나이 비율로 스케일**해 적용.
        신민용 지정: "명문팀 대기들도 OVR가 90 이상은 되어야지." 대기(벤치)는
        대부분 성인이고, 이걸 나이 무관으로 걸면 명문3의 17세 유스가
        92가 되어버린다("아직 다 크지 않은 유망주"라는 기존 설계가 무너짐).

    해당 없으면 (None, None) — 기존 동작 그대로.
    적용 범위를 등록된 나라로 좁힌 이유: 이 값은 "리그 평균"을 정하는
    COUNTRY_LEAGUE_OVR_OVERRIDE와 독립된 축이라, 전 세계에 일괄 적용하면
    평균 위계까지 흔들 수 있다. 명시적으로 등록한 나라만 적용한다.

    [2026-09 확장, 신민용 지정] 부수별 지정을 지원한다 — 표의 값이 int면
    그 나라 1부에만, {tier: int} 딕셔너리면 그 부수에만 적용된다("EFL
    챔십은 최저는 82로" = 잉글랜드 {1: 88, 2: 82}).
    명문 하한은 PRESTIGE_HARD_MIN_COUNTRIES(5대 리그) 1부에서만 붙는다 —
    새로 등록된 A급 나라(포르투갈·네덜란드·벨기에·스코틀랜드)의 간판
    클럽에까지 90+ 하한을 걸면 그 리그 평균(80~83)이 무너진다."""
    if not country:
        return None, None
    _ent = COUNTRY_LEAGUE_OVR_HARD_MIN.get(country)
    if isinstance(_ent, dict):
        _lg = _ent.get(tier)
    elif _ent is None:
        _lg = None
    else:
        _lg = _ent if tier == 1 else None
    if _lg is None:
        return None, None
    if tier != 1 or country not in PRESTIGE_HARD_MIN_COUNTRIES:
        return _lg, None
    try:
        from data.prestige_clubs import prestige_level as _plv
        _pl = _plv(country, team_name or "")
    except Exception:
        _pl = 0
    return _lg, PRESTIGE_OVR_HARD_MIN.get(_pl)


def _lift_stats_to_ovr(pos, stats, ovr, floor):
    """최종 OVR이 floor 미만이면 전 스탯에 같은 값을 더해 floor 이상으로
    끌어올린다(스탯 간 상대적 개성은 유지 — rescale_team_to_target_ovr과
    동일 원리). calc_ovr은 포지션별 가중합이라 "+1 스탯 = +1 OVR"이 아니고
    99 상한에도 걸리므로, 한 번에 계산하지 않고 수렴할 때까지 소폭씩
    올린다(최대 12회 — 그 이상 필요한 경우는 전 스탯이 이미 99에 닿은
    극단이라 더 올릴 여지가 없다). (변경된 stats, 새 ovr) 반환."""
    if floor is None or ovr >= floor:
        return stats, ovr
    for _ in range(12):
        _step = max(1, int(round(floor - ovr)))
        for _s in ALL_STATS:
            stats[_s] = min(99, max(1, stats[_s] + _step))
        ovr = calc_ovr(pos, stats)
        if ovr >= floor:
            break
        if all(stats[_s] >= 99 for _s in ALL_STATS):
            break
    return stats, ovr


def _lower_stats_to_ovr(pos, stats, ovr, cap):
    """[2026-10 신설] _lift_stats_to_ovr의 반대 — 최종 OVR이 cap을 넘으면 전 스탯에서
    같은 값을 빼 cap 이하로 내린다(스탯 간 개성 유지). 난수를 쓰지 않는다(생성 난수
    순서를 그대로 두기 위함). 한 번에 빼는 폭은 내림(int)으로 잡아 cap 밑으로 크게
    지나치지 않게 한다. (변경된 stats, 새 ovr) 반환."""
    if cap is None or ovr <= cap:
        return stats, ovr
    for _ in range(12):
        _step = max(1, int(ovr - cap))
        for _s in ALL_STATS:
            stats[_s] = min(99, max(1, stats[_s] - _step))
        ovr = calc_ovr(pos, stats)
        if ovr <= cap:
            break
    return stats, ovr


# [2026-10 신설, 신민용 확정 — 최상위층 초기 과잉 A안] 외국인 벤치 "주전급 하한"
# (_starter_floor)은 그대로 두되, 이 리그들의 1부에서는 외국인 벤치의 최종 OVR이
# 그 팀 성인(26세+) 주전 중 최저 OVR을 넘지 않게 한다. 이 리그 1부는 주전 11명이
# 전원 스타 슬롯(93~99)이라 "주전급" 하한에 생성 편차·명문 보너스가 얹히면 벤치가
# 주전보다 강해지고, 그게 초기 세계 95+의 약 18%(시드 10개 평균 56명)였다.
# 다른 리그·주전·국적 추첨·진행 중 규칙은 건드리지 않는다.
_BENCH_FOREIGN_CAP_COUNTRIES = frozenset({"잉글랜드", "스페인", "이탈리아", "독일", "프랑스"})


# [2026-11 신설, 신민용 확정 — 월드클래스 인원 "권장 목표"(시작·장기 97+ 35~45, 95+ 150~180, 명문 집중,
# 95~96 엘리트층 유지)] 게임 시작 직후 97+가 54~71명(5시드 평균 62)·95+ 약 250명. 실측 분해(빅5 1부, 5시드):
#   명문3(11팀) 97+ 28·95+ 77 / 명문2(4팀) 7·21 / 명문1(10팀) 12·49 / 비명문(71팀) 12·93
# 원인: ① 월드클래스 자리가 팀 위상과 무관하게 S등급 1부 전 팀 2~3자리, ② 엘리트 자리에도 명문 보너스가
# 붙어 명문3 엘리트의 약 20%가 97+, ③ 시작 시점 23세 이하 월드클래스 자리 선수(잠재력 = 성인 목표 95~99)가
# 1~6시즌에 33~35명 97+로 올라와 시즌 중 세대(5시즌째부터 시즌당 약 5명)와 겹쳤다(7~12시즌 50~65명).
# 1차 시도(명문 몫 밖의 월드클래스 자리를 없애 엘리트로)는 97+는 맞췄지만 95~96이 209 → 124~157명으로
# 빠져 불채택 — 자리 수는 그대로 두고 "명문 몫 밖"의 월드클래스 자리만 상한을 둔다:
#   WC_SLOTS_BY_PRESTIGE: 명문 등급 → (기본, 순위 보너스 × team_strength) = 상한 없는 월드클래스 자리 수.
#       SS/S 1·2부 팀의 월드클래스 자리 중 이 수를 넘는 자리는 WC_CAPPED_OVR(96)에서 자르고 잠재력도
#       엘리트 기준으로 뽑는다(95~96 "월드클래스 바로 아래" 층이 된다). A 이하·GLOBAL_PRESTIGE 나라는 그대로.
#   SEED_YOUNG_WC_*: 상한 없는 월드클래스 자리라도 시작 시점 23세 이하면 SEED_YOUNG_WC_KEEP 확률로만 그대로
#       두고, 나머지는 같은 상한(96·엘리트 잠재력)을 건다 — 시작 세대의 미래 97+ 공급을 시즌 중 세대와
#       겹치지 않는 수준으로 줄인다.
#   ELITE_SLOT_OVR_CAP: 엘리트 자리 목표 OVR 상한(엘리트는 월드클래스 바로 아래 — 97+는 월드클래스 자리만).
# 시즌 중 생성·성장 로직은 건드리지 않는다(원인 분리 실측: 시즌 중 세대 유입 시즌당 4.5~5.6명 × 97+ 유지
# 약 7년 ≈ 장기 32~40명). 셋 다 None/1.0이면 예전과 같다.
WC_SLOTS_BY_PRESTIGE = {3: (2, 1), 2: (2, 1), 1: (1, 1), 0: (0, 1)}
WC_CAPPED_OVR = 94
SEED_YOUNG_WC_AGE = 23
SEED_YOUNG_WC_KEEP = 0.85
ELITE_SLOT_OVR_CAP = 96


def _star_counts(grade, team_strength, continent_bonus=0, n_slots=11, tier=1,
                  country=None, prestige_level=0):
    """(월드클래스 슬롯 수, 엘리트 슬롯 수) 반환. SS/S/A 외 등급은 기본
    (0,0) — B급 이하는 이번 조정 대상이 아니라 기존 완만한 곡선 그대로 쓴다.

    [버그수정 2026-07] "SS/S는 월클+엘리트로만 구성"이라는 설계는 원래
    1부만을 의도한 것이었는데(코드 주석에도 '1부'라고 명시돼 있었음), 정작
    이 함수엔 tier 구분이 전혀 없어서 SS/S 등급 나라의 모든 부수(2~6부까지)
    팀 전원이 거의 엘리트/월드클래스로 채워지고 있었다 — 그 결과 6부 아마추어
    팀도 1부 수준(평균 89 이상) OVR이 나오는 심각한 버그로 이어졌다. 이제
    tier에 따라 스타 슬롯 배정을 계단식으로 줄인다: 1부만 원래 설계(거의
    전원 스타) 그대로, 2부는 대폭 축소, 3부 이상은 스타 슬롯 자체가 없어
    전원 _target_ovr(그 tier의 낮은 상한 기준)로만 결정된다.

    [2026-08 신설, 신민용+GPT 교차검토 합의 — "국가 리그 등급(연봉·뎁스
    등)은 그대로 두고, 그 나라의 진짜 간판 클럽(prestige_level 높은 팀)만
    별도로 강화한다"] B/C 등급은 위 STAR_COUNT_BY_GRADE에 항목이 아예
    없어서 스타 슬롯 자체가 안 생겼다 — 그 결과 알 아흘리(이집트)·마멜로디
    선다운즈(남아공)처럼 prestige_level=3(세계적 초명문) 태그가 붙어 있어도
    등급이 B/C면 그 태그가 사실상 무효화되고 있었다(실측: 세계 순위 900~
    2100위권). GLOBAL_PRESTIGE_STAR_CFG에 등록된 나라는, 그 나라의
    prestige_level이 등록된 min_level 이상인 팀에 한해서만(일반 팀은 전혀
    영향 없음) B/C 등급이어도 소규모 스타 슬롯을 받는다."""
    # [2026-09 신설, 신민용 확정: "사우디는 프레스티지 4팀(알힐랄/알나스르/
    # 알이티하드/알아흘리)만 J리그 최상위급(84~88)으로 튀고, 나머지 1부는
    # J리그보다 낮아야 한다"] GLOBAL_PRESTIGE_STAR_CFG는 원래 STAR_COUNT_
    # BY_GRADE에 등급 자체가 없는 B/C 등급 나라(이집트·모로코 등) 전용
    # 이었다 — A/S/SS처럼 등급 자체 커브(cfg)가 있으면 이 분기를 아예
    # 검사하지도 않았다. 그런데 사우디처럼 "등급은 A인데 그 안에서도 딱
    # 4팀만 극단적으로 강해야 한다"는 요구는 A등급 공용 커브(el_base=1)
    # 로는 표현이 안 된다(실측: 국가 상한을 크게 낮추면 4팀도 같이
    # 낮아지고, 안 낮추면 나머지 14팀까지 다 같이 높아짐 — 어느 쪽으로도
    # "4팀만 튀는" 분포가 안 나왔다). 그래서 등급 커브 유무와 무관하게,
    # GLOBAL_PRESTIGE_STAR_CFG에 등록된 나라는 항상 이 분기를 먼저
    # 검사한다 — 등록 안 된 나라(전 세계 대다수, SS/S/A 등급 전부 포함)는
    # gp가 None이라 그대로 아래 등급 커브로 내려가므로 기존 동작과
    # 100% 동일하다.
    gp = GLOBAL_PRESTIGE_STAR_CFG.get(country) if country else None
    if gp is not None:
        # [2026-09 신설] 이 나라가 GLOBAL_PRESTIGE_STAR_CFG에 등록돼 있으면
        # "그 나라의 스타 슬롯은 전적으로 이 표가 결정한다"로 의미를
        # 넓힌다 — 이집트/모로코(등급 자체가 B/C라 애초에 그랬음)와 똑같이,
        # 등록된 간판팀(prestige_level>=min_level)만 스타 슬롯을 받고
        # 나머지는 등급 커브(STAR_COUNT_BY_GRADE)로 안 내려가고 그냥 스타
        # 없음(0,0)으로 끝낸다. 사우디처럼 등급 자체는 A라 원래 cfg가
        # 있는 나라도 이 표에 등록하면 "그 등급 공용 커브 대신 이 나라만의
        # 소수 간판팀 커브"로 완전히 대체된다 — 안 그러면(이전 버전처럼
        # min_level 미달 팀을 그냥 아래 등급 커브로 흘려보내면) 비간판팀도
        # A등급 공용 커브(el_base=1)로 스타 슬롯을 받아버려서, "간판 4팀만
        # 튀고 나머지는 확실히 낮다"는 분리가 실측상 전혀 안 됐다(빅4
        # 84~86 vs 비간판 83~85로 사실상 차이가 없었음 — 리그 상한
        # (tier_top)을 공유하는 한 등급 커브 자체가 비간판팀도 거의 같은
        # 수준으로 밀어올렸기 때문).
        if tier == 1 and prestige_level >= gp.get("min_level", 2):
            n_world = min(gp.get("wc_base", 0) + round(gp.get("wc_bonus", 0) * team_strength),
                          _MAX_WORLDCLASS_PER_TEAM)
            # [2026-09 신설, 신민용 리포트: "97 이상이 사우디에서 시작한다 —
            # 사우디는 딱 80 중후반이 맞다"] 엘리트 슬롯 상한을 이 표에서
            # 나라별로 올릴 수 있게 한다(max_elite). 전역 _MAX_ELITE_PER_TEAM
            # (=5)에 묶여 있으면 주전 11자리 중 나머지 4자리가 일반 곡선
            # (사우디 기준 68~79)으로 떨어져서, "스타 6~7명은 90~97인데
            # 같은 주전에 70대가 4명" 하는 기형 스쿼드가 된다 — 실제로
            # 사우디 빅4가 정확히 그 상태였다(주전최저 실측 69~72). 슬롯
            # 수를 11자리 전부로 늘리는 대신 extra_bonus를 크게 낮춰서,
            # 같은 팀 평균(84~88)을 "전원 83~89"의 균일한 분포로 재현한다.
            # 이 키가 없는 이집트/모로코/남아공/튀니지/캐나다는 종전대로
            # _MAX_ELITE_PER_TEAM(5)이 그대로 적용돼 실측치가 안 바뀐다.
            n_elite = min(gp.get("el_base", 0) + round(gp.get("el_bonus", 0) * team_strength),
                          gp.get("max_elite", _MAX_ELITE_PER_TEAM),
                          max(0, n_slots - n_world))
            return n_world, n_elite
        return 0, 0
    # [2026-10 ①] SS 전용 스타 규칙(1부 wc_bonus·2부 감산·2부 엘리트 분기)을 S와 통일.
    grade = star_rule_grade(grade)
    cfg = STAR_COUNT_BY_GRADE.get(grade)
    if not cfg:
        return 0, 0
    if tier >= 3:
        return 0, 0   # 3부 이상은 스타 취급 없음 — 전원 일반 곡선(_target_ovr)

    n_world = cfg["wc_base"] + round(cfg["wc_bonus"] * team_strength)
    if tier == 2:
        # [2026-07 재조정, 신민용 지적: "잉글랜드 2부가 스페인 2부랑
        # 비슷하거나 낮다 — 챔피언십은 80후반~90대로 맞춰져야 한다"]
        # SS는 전 세계에서 잉글랜드 하나뿐이라(get_league_grade 참고),
        # 여기서 SS만 따로 후하게 줘도 다른 나라에 영향이 없다. 챔피언십은
        # 강등 팀들의 낙하산 지원금(parachute payment)·이적료 여력 덕에
        # 실제로도 유럽 5~6위권 리그 평가를 받는 이례적인 2부 리그이므로,
        # S급(세군다·세리에B 등, 평범한 2부) 대비 스타 슬롯을 훨씬 덜 깎는다.
        n_world = max(0, n_world - (1 if grade == "SS" else 2))
    if grade == "A" and continent_bonus < 0:
        # [신민용 요청] A등급 "상위" 리그(포르투갈/네덜란드 등 국가보정 양수)만
        # 월드클래스가 나오고, "중하위" 리그(한국/일본 등 국가보정 음수)는
        # 월드클래스 자체가 안 나온다 — 같은 A등급이라도 실질 수준이 다름을 반영.
        n_world = 0
    n_world = min(n_world, _MAX_WORLDCLASS_PER_TEAM)

    if cfg.get("el_fill_rest"):
        # SS/S 1부: 월클을 뺀 나머지 전부를 엘리트로 — "월클+엘리트로만 구성".
        # 2부는 그 설계를 적용하지 않고 소수 엘리트 슬롯만 남긴다.
        # [2026-07 재조정] SS(잉글랜드 챔피언십)만 예외 — 2부인데도 대부분
        # 엘리트급으로 채워지게(강등팀 스쿼드 그대로 유지 + 낙하산 지원금).
        if tier == 1:
            n_elite = max(0, n_slots - n_world)
        elif tier == 2 and grade == "SS":
            # [2026-07 재수정, 신민용 리포트: "잉글랜드 2부가 1부랑 OVR
            # 차이가 아예 안 난다"] 예전엔 8개(11자리 중 최대 8개)까지
            # 엘리트로 채워서 사실상 팀 전체가 스타였다 — 그래서 OVR_RANGES
            # 상한을 낮춰도 대부분의 선수가 여전히 스타 슬롯 값(상한 근처)에
            # 몰려 체감상 1부와 구분이 안 됐다. 5개로 줄여 나머지 절반
            # 가까이는 일반 곡선(_target_ovr, tier2 상한 기준)을 따르게 해
            # "에이스급 몇 명은 확실히 강하지만 전체 스쿼드는 확연히 아래"
            # 라는 현실적인 챔피언십 느낌을 되살린다.
            # [2026-08 재조정, 신민용 확정: "챔피언십 우승권도 89~90은
            # 되어야 한다"] 5개로는 STAR_STRENGTH_PENALTY_MAX_BY_GRADE
            # 조정만으론 최상위권 목표(89~90)에 못 미쳤다(실측) — 엘리트
            # 슬롯을 늘려 그 팀의 더 많은 자리가 일반 곡선(_target_ovr, 벤치
            # 쪽으로 갈수록 낮게 깎이는 완만한 커브) 대신 스타 슬롯값을
            # 받게 한다. SS 2부 전용 분기라 다른 나라 2부에는 영향 없음.
            n_elite = min(7, max(0, n_slots - n_world))
        elif tier == 2 and grade == "S":
            # [2026-07 신설, 신민용 지적: "세군다·세리에B·분데스2·리그2는
            # 현실에서도 상당히 강한 2부 리그인데 엘리트 슬롯이 3개로 확
            # 깎여서 S급 1→2부 하락폭(9.9)이 A/B급(7.8~7.9)보다도 커지는
            # 역전이 있었다" — SS(챔피언십)만큼은 아니어도 A/B보다는 완만하게
            # 떨어지도록 6개까지 허용한다.
            n_elite = min(9, max(0, n_slots - n_world))
        else:
            n_elite = min(3, max(0, n_slots - n_world))
    else:
        n_elite = cfg.get("el_base", 0) + round(cfg.get("el_bonus", 0) * team_strength)
        if grade == "A" and continent_bonus < 0:
            # [신민용 요청] "엘리트 유무도 있고" — 중하위 A리그는 엘리트 자체가
            # 없는 팀도 나오도록 카운트를 깎는다(완전히 0이 될 수도 있음).
            n_elite = max(0, n_elite - 2)
        n_elite = min(n_elite, _MAX_ELITE_PER_TEAM, max(0, n_slots - n_world))
    return n_world, n_elite


def _seed_star_ovr_cap(idx, star_kind_by_slot, wc_capped_slots):
    """[2026-11 월드클래스 인원] 시작 생성 스타 자리의 최종 OVR 상한 — 목표 OVR만 자르면 스탯 노이즈
    (_gen_ai_stats, 표준편차 3~4)로 96 목표가 97~98로 나온다. 상한 있는 월드클래스 자리는 WC_CAPPED_OVR,
    엘리트 자리는 ELITE_SLOT_OVR_CAP. 그 외(상한 없는 월드클래스·일반 자리)는 None."""
    if idx in wc_capped_slots:
        return WC_CAPPED_OVR
    if star_kind_by_slot.get(idx) == "elite":
        return ELITE_SLOT_OVR_CAP
    return None


def _star_target_ovr(tier_top, kind, el_offset=(6, 14), prestige_bonus=0.0, team_strength=1.0,
                      penalty_max=None):
    """스타 슬롯 하나의 목표 OVR. 리그 상한(tier_top) 바로 아래에서 결정 —
    월드클래스는 거의 상한 그 자체, 엘리트는 등급별 el_offset만큼 그 아래
    (SS/S는 좁은 오프셋 = 상위권 엘리트, A는 넓은 오프셋 = 하위권 엘리트).
    [2026-08 버그수정, 신민용 리포트: "S등급(레알/바르사 등) 명문팀이 SS등급
    (잉글랜드) 명문팀한테 밀리면 안 된다"] 기존엔 이 함수에 prestige_bonus
    인자 자체가 없었다. SS/S 1부는 el_fill_rest=True라 스쿼드 전원이 여기
    (스타 슬롯)로만 채워지는데, PRESTIGE_OVR_BONUS는 _target_ovr(일반
    곡선)에만 들어가고 있었다 - SS/S 1부 명문팀은 명문팀 보정이 적용될
    자리가 아예 없었던 것. 실측(맨유 94.1 vs 레알 93.3)에서 SS 명문팀이
    S 명문팀보다 높게 나온 원인이 정확히 이거였다. 이제 worldclass/elite
    목표치에도 prestige_bonus를 더한다.
    [2026-08 재수정, 신민용 확정 — 국가별 OVR 분포 실측 결과 반영: "SS/S
    1부가 el_fill_rest=True라 team_strength(순위)가 스타 슬롯 OVR에 전혀
    반영이 안 되고 있었다"] ace_lo/spread(_target_ovr 쪽 곡선)를 아무리
    조정해도 SS/S 1부는 스쿼드 전원이 이 함수(스타 슬롯)로만 채워져서
    그 조정이 무의미했다(실측으로 확인). 최소 변경으로 team_strength를
    연결한다 — team_strength가 낮을수록(하위권 팀일수록)
    STAR_STRENGTH_PENALTY_MAX에 비례한 추가 감쇠를 뺀다. 1위급(team_strength≈1)은
    감쇠가 거의 0, 최하위(team_strength≈0)는 감쇠가 STAR_STRENGTH_PENALTY_MAX
    그대로 적용된다. wc_base/wc_bonus/el_fill_rest/el_offset 등 스타 슬롯
    '개수' 구조는 이번엔 건드리지 않고, 가장 작은 변경(OVR 값 자체에만
    team_strength 연동)으로 먼저 실측한다."""
    # [2026-08 수정] 이 함수가 STAR_STRENGTH_PENALTY_MAX(모듈 하단에 정의)
    # 보다 파일상 앞에 있어서, 함수 정의 시점 기본값으로 그 상수를 직접
    # 참조하면 NameError가 난다 — None 기본값으로 받고 여기서 늦게 해석한다.
    if penalty_max is None:
        penalty_max = STAR_STRENGTH_PENALTY_MAX
    strength_penalty = (1.0 - team_strength) * penalty_max
    if kind == "worldclass":
        return tier_top - random.uniform(0, 4) - strength_penalty + prestige_bonus
    lo, hi = el_offset
    _el = tier_top - random.uniform(lo, hi) - strength_penalty + prestige_bonus  # elite
    # [2026-11 월드클래스 인원] 엘리트 자리는 월드클래스(97+)가 아니다 — ELITE_SLOT_OVR_CAP 주석 참고.
    # 난수 소비는 그대로(위 uniform 1회), 값만 위에서 자른다.
    if ELITE_SLOT_OVR_CAP is not None:
        _el = min(_el, ELITE_SLOT_OVR_CAP)
    return _el


# [2026-08 신설, 신민용 확정 — 국가별 OVR 분포 재조정 2차 실험] 스타 슬롯
# (worldclass/elite) OVR에 team_strength 기반으로 추가로 빼는 감쇠의 상한
# (최하위팀 기준). 0이면 기존과 완전히 동일(하위호환 기본값). 실측으로
# 4/7/10 세 후보를 13개국×15회 비교한 결과, 4(후보 A)가 프랑스/스페인
# 목표 밴드(1~3위 95~98, 4~6위 93~95, 7~10위 91~93, 11+ 88~91)에 가장
# 정확히 들어맞았고, 7/10은 과도하게 깎여 목표 밴드를 이탈했다. 독일은
# 4로도 11+가 목표(87~90)보다 0.3 높게 나왔지만, 이건 감쇠를 나라마다
# 다르게 주는 대신 독일 override 하한을 미세조정하는 쪽으로 흡수하기로
# 확정(감쇠는 전 국가 공통값 유지가 원칙) — COUNTRY_LEAGUE_OVR_OVERRIDE 참고.
STAR_STRENGTH_PENALTY_MAX = 4.0

# [2026-08 신설, 신민용 확정: "잉글랜드 하위권도 91~92는 되게, 챔피언십
# 우승권은 89~90은 되어야 한다"] 위 4.0은 S등급(스페인/프랑스/독일/
# 이탈리아/브라질 공용) 목표 밴드에 맞춰 이미 정밀 튜닝된 값이라(바로 위
# 주석 참고) 여기서 건드리면 그 나라들까지 같이 움직인다 — 그런데 SS등급은
# "전 세계에서 잉글랜드 하나뿐"(STAR_COUNT_BY_GRADE 주석 참고)이라, SS만
# 별도로 낮은 감쇠를 줘도 다른 나라엔 전혀 영향이 없다. 등급별 오버라이드가
# 없으면(S 등 나머지 전부) 위 전역값 그대로 쓴다.
STAR_STRENGTH_PENALTY_MAX_BY_GRADE = {"SS": 1.0}


# [2026-09 신설, 신민용+GPT 진단·설계: "강한 리그에서 9년 성장하면 누구나
# team_cap(리그 상한)에 수렴한다" 버그 대응] 헤드리스 10시즌 실측으로 확정한
# 원인 — AI 선수는 my_player와 달리 개인별 talent_cap이 없어 성장 목표가
# team_cap(팀/리그 단위) 하나뿐이었다. 그 결과 97+ 선수가 49→441명(9배)으로
# 폭증했는데, 그중 52.5%가 "성장기(25세)가 막 끝난" 25~27세에 몰려 있고
# 31세+는 0명이었다 — "재능이 뛰어나 오래 유지"가 아니라 "누구나 상한 근처
# 에서 잠깐 피크"였다는 뜻. ai_lifecycle._age_and_progress에 있던 team_cap
# 공식을 그대로 추출해 공용화한다 — _generate_team_players(생성 시점
# potential_ovr 산정)와 ai_lifecycle._retire_and_replace(신인 생성)도 이제
# 이 함수를 써서 항상 같은 기준을 공유한다(공식이 여러 곳에 따로 있으면
# 나중에 한쪽만 고쳐서 어긋나는 사고가 난다).
def compute_ai_growth_cap(grade, tier, cname, continent):
    """AI 선수 성장 상한(team_cap) — 그 팀이 속한 리그의 설계 OVR 상한
    + 대륙/국가 보정 + 3(여유폭), 최대 99. '이 환경에서 최대 얼마까지
    갈 수 있는가'라는 의미로, 개인별 potential_ovr과 별개로 유지한다
    (실제 성장 목표는 min(team_cap, potential_ovr) — roll_potential_ovr
    정의부 주석 참고)."""
    from constants import CONTINENT_OVR_BONUS, COUNTRY_OVR_ADJ, get_ovr_range
    rng = get_ovr_range(grade, tier or 1, cname)
    top = rng[1] if rng else 43
    bonus = round(CONTINENT_OVR_BONUS.get(continent, 0) + COUNTRY_OVR_ADJ.get(cname, 0))
    if grade == "SS":
        bonus = min(bonus, 0)
    return min(99, top + bonus + 3)


# [2026-09 신설, 위 compute_ai_growth_cap 주석 참고] AI 선수 개인별 "전성기
# 도달 가능 상한". star_kind(월드클래스/엘리트/일반 — 이미 스쿼드 생성 때
# 쓰는 분류, _star_counts 참고)별로 team_cap에서 얼마나 빼는지를 확률적으로
# 정해서, "어느 팀에 있느냐"가 아니라 "이 선수가 어떤 재목이냐"가 최종
# 도달치를 가르게 한다. [신민용+GPT 확정] 완전히 기계적으로 고정하지 않는다
# — 월드클래스 슬롯이어도 가끔(20%) 94~96 선에서 끝날 수 있고, 일반 슬롯도
# 아주 드물게(1.5%, "와일드카드") 엘리트~월드클래스급 잠재력을 받을 수 있다
# ("생성 당시엔 평범했는데 나중에 발굴되는 유망주" 서사). potential_ovr은
# 평생 고정 상한이 아니라 "전성기(peak)에 도달 가능한 상한"일 뿐 — 노화는
# 기존 peak_ovr 기반 감쇠 스케줄을 그대로 쓴다(별도 처리 불필요).
# 목표치(신민용+GPT 합의, 시즌10 헤드리스 기준 — 하드 조건 아닌 평가 기준):
#   97+ : 70~100명 / 98+ : 20~40명 / 99 : 5~15명 (전체 인구 약 28만 명 기준)
#
# [2026-09 2차 개편, 신민용 요청: "잠재력이 team_cap에 종속되면 안 된다 —
# 한국 하위팀에서도 극히 낮은 확률로 97+ 나와야 한다"] 실측 확인: 대한민국
# 소속 선수 2,279명 전원의 potential_ovr 최댓값이 79였다 — 위 '일반' 분기의
# 와일드카드(1.5%)조차 offset을 team_cap에서 빼는 구조라, team_cap 자체가
# 낮은 나라/팀에서는 와일드카드가 걸려도 team_cap을 절대 넘지 못해 97+가
# 원천 봉쇄돼 있었다(_star_counts가 (0,0)을 반환하는 국가는 모든 선수가
# 이 '일반' 분기 하나로만 생성되므로, 한국처럼 GLOBAL_PRESTIGE_STAR_CFG에도
# 없는 나라는 예외 없이 전원 여기 걸린다). '일반' 분기의 와일드카드만
# team_cap과 완전히 분리된 "세계 공통 희귀 분포"로 재설계한다 — 그 외
# (일반 비와일드카드, elite, worldclass) 분기는 기존 그대로 유지해 이미
# 검증된 부분을 건드리지 않는다.
_GLOBAL_WILDCARD_ABS_DIST = [
    # (하한, 상한, 가중치) — team_cap과 무관한 절대값. 위 목표치(97+/98+/99)
    # 예산의 극히 일부만 여기 배정한다 — 나머지 대부분은 기존처럼 강한
    # 리그의 worldclass/elite 슬롯에서 나온다(이 분포는 "약팀·약소국에도
    # 극히 드물게 원석이 있다"는 보조 경로일 뿐, 주 공급원이 아니다).
    (80, 92, 850),
    (93, 96, 128),
    (97, 97, 15),
    (98, 98, 6),
    (99, 99, 1),
]


def _roll_global_wildcard_abs():
    lo, hi, _w = random.choices(
        _GLOBAL_WILDCARD_ABS_DIST,
        weights=[w for *_, w in _GLOBAL_WILDCARD_ABS_DIST], k=1)[0]
    return random.randint(lo, hi)


# ══════════════════════════════════════════════════════════════
# 97~99 등장 포지션 가중치 적용 — 2026-09 신설
# (constants.STAR_POSITION_WEIGHT 정의부 주석 참고)
# ══════════════════════════════════════════════════════════════
def star_slot_weights(positions):
    """슬롯 포지션 목록 -> 슬롯별 월드클래스 추첨 가중치.

    같은 포지션이 여러 칸이면 그 포지션 몫을 칸 수로 나눈다 — 표의 12%가
    "CB 전체 몫"이라는 뜻이므로, 칸마다 12를 주면 CB가 24% 몫을 가져간다.
    """
    from constants import star_position_weight
    counts: dict = {}
    for p in positions:
        counts[p] = counts.get(p, 0) + 1
    return [star_position_weight(p) / counts[p] for p in positions]


_STAR_FORMATION_CALIB = None


def _star_formation_calibration():
    """[2026-10-30 신설, constants.WORLD_SQUAD_BY_FORMATION ⑤] 포지션별 보정 계수.

    선발 11명이 포메이션을 따르면 포메이션에 없는 포지션(4-4-2의 CDM·CAM 등)은 그 팀에서 월드클래스
    몫을 못 받고, 그 몫이 남은 포지션으로 재분배돼 세계 평균이 STAR_POSITION_WEIGHT 확정표에서
    벗어난다(보정 없으면 ST 20→25.7%, CAM 15→9.8%). 월드 생성 포메이션 분포(성향 가중 추첨 —
    _insert_leagues_and_teams와 같은 식)에서 '팀당 첫 월드클래스 슬롯의 포지션 기대 비율'이 확정표와
    같아지도록 포지션별 계수를 고정점 반복으로 구한다(난수 미소비, 결정론). GK 계수 = 1 기준."""
    global _STAR_FORMATION_CALIB
    if _STAR_FORMATION_CALIB is not None:
        return _STAR_FORMATION_CALIB
    from constants import FORMATION_SLOTS as _FS, star_position_weight
    from squad import squad_targets as _sqt
    tw = float(sum(TACTIC_TENDENCY_WEIGHTS))
    fnames = list(_WORLDGEN_FORMATIONS)   # [2026-11-24] 월드 생성 추첨과 같은 목록(재추첨 전용 포메이션 제외)
    pf = {}
    for tend, wt in zip(TACTIC_TENDENCIES, TACTIC_TENDENCY_WEIGHTS):
        lean = TACTIC_TENDENCY_LEAN[tend]
        ws = [max(0.05, 1.5 - abs(lean - FORMATION_STYLE[x])) for x in fnames]
        s = sum(ws)
        for fn, w in zip(fnames, ws):
            pf[fn] = pf.get(fn, 0.0) + wt / tw * w / s
    pos_list = [p for p in _sqt.TARGET_POSITIONS if p != "FW"] + ["ST"]
    total = sum(star_position_weight(p) for p in pos_list)
    target = {p: star_position_weight(p) / total for p in pos_list}
    present = {fn: set(_FORMATION_SLOT_TO_REGISTERED.get(s, s) for s in _FS[fn]) for fn in fnames}
    mult = {p: 1.0 for p in pos_list}
    for _ in range(500):
        agg = {p: 0.0 for p in pos_list}
        for fn, pr in pf.items():
            ws = {p: target[p] * mult[p] for p in present[fn] if p in mult}
            s = sum(ws.values())
            for p, v in ws.items():
                agg[p] += pr * v / s
        for p in pos_list:
            if agg[p] > 0:
                mult[p] *= target[p] / agg[p]
    g = mult.get("GK", 1.0) or 1.0
    _STAR_FORMATION_CALIB = {p: v / g for p, v in mult.items()}
    return _STAR_FORMATION_CALIB


def star_slot_weights_calibrated(positions):
    """[2026-10-30 신설] star_slot_weights와 같되 포지션별 보정 계수(_star_formation_calibration)를
    곱한다 — 포메이션 기준 월드 생성(WORLD_SQUAD_BY_FORMATION)에서만 쓴다."""
    from constants import star_position_weight
    mult = _star_formation_calibration()
    counts: dict = {}
    for p in positions:
        counts[p] = counts.get(p, 0) + 1
    return [star_position_weight(p) * mult.get(p, 1.0) / counts[p] for p in positions]


def _weighted_sample_no_replacement(indices, weights, k):
    """가중치 기반 비복원 추출 — random.choices를 k번 돌리되 뽑힌 항목을
    빼면서 진행한다. k가 1~3 수준이라 이 단순한 방식으로 충분하다."""
    pool = list(indices)
    w = list(weights)
    out = []
    for _ in range(min(k, len(pool))):
        if sum(w) <= 0:
            out.append(pool.pop(0)); w.pop(0); continue
        pick = random.choices(range(len(pool)), weights=w, k=1)[0]
        out.append(pool.pop(pick)); w.pop(pick)
    return out


# 주전 고정 배열(_build_squad_positions)과 벤치 추첨 분포(roll_bench_position)
# 각각에 대해 "가중치 평균"을 미리 구해둔다. 교체 생성 경로(은퇴 대체/
# 스쿼드 보충/스왑)는 포지션이 이미 정해진 상태에서 확률만 조정하므로,
# 이 평균으로 나눠 정규화해야 월드클래스 총원이 드리프트하지 않는다
# (메모리: 97+ 인원을 36~58명으로 안정화하는 데 여러 세션이 들었다).
_STARTER_POSITIONS_FOR_STAR = ["GK", "CB", "CB", "LB", "RB", "CDM", "CM", "CAM", "LW", "RW", "ST"]


# 문맥별 "그 포지션 한 자리의 가중치". 주전 배열에는 CB가 두 칸이라
# 포지션 몫(12)을 칸 수로 나눠야 한다 — 나누지 않으면 CB가 두 배로
# 계산돼 평균이 1.0을 넘고(실측 1.12) 월드클래스 총원이 늘어난다.
# 벤치는 칸마다 포지션을 독립 추첨하므로 나눌 필요가 없다.
_STAR_SLOT_WEIGHT_BY_CONTEXT: dict = {}


def _starter_slot_weight_map() -> dict:
    counts: dict = {}
    for p in _STARTER_POSITIONS_FOR_STAR:
        counts[p] = counts.get(p, 0) + 1
    from constants import star_position_weight
    return {p: star_position_weight(p) / counts[p] for p in counts}


def _star_slot_weight(pos, context) -> float:
    """그 문맥에서 포지션 한 자리가 갖는 가중치."""
    from constants import star_position_weight
    if context != "starter":
        return star_position_weight(pos)
    m = _STAR_SLOT_WEIGHT_BY_CONTEXT.get("starter")
    if m is None:
        m = _STAR_SLOT_WEIGHT_BY_CONTEXT["starter"] = _starter_slot_weight_map()
    # 주전 배열에 없는 포지션(이적/전환으로 생긴 변형)은 나눌 칸이 없으므로
    # 포지션 몫을 그대로 쓴다.
    return m.get(pos, star_position_weight(pos))


def _bench_position_probs() -> dict:
    probs: dict = {}
    total_w = sum(w for _g, w in _BENCH_GROUP_WEIGHTS)
    for grp, gw in _BENCH_GROUP_WEIGHTS:
        pool = _BENCH_GROUP_POOLS[grp]
        for pos in pool:
            probs[pos] = probs.get(pos, 0.0) + (gw / total_w) / len(pool)
    return probs


_STAR_POS_MULT_MEAN = {}


def star_position_multiplier(pos, context="starter") -> float:
    """포지션 -> 월드클래스 확률에 곱할 배율(평균 1.0으로 정규화).

    context: 'starter'(주전 자리를 메우는 경우) / 'bench'(벤치 보충).
    평균이 정확히 1.0이라 총 월드클래스 기대 인원은 그대로 유지되고,
    포지션 사이의 배분만 바뀐다 — 메모리에 남은 "97+ 인원 36~58명 안정화"
    튜닝을 흔들지 않는 것이 이 정규화의 목적이다.
    """
    mean = _STAR_POS_MULT_MEAN.get(context)
    if mean is None:
        if context == "starter":
            n = len(_STARTER_POSITIONS_FOR_STAR)
            mean = sum(_star_slot_weight(p, "starter")
                        for p in _STARTER_POSITIONS_FOR_STAR) / n
        else:
            mean = sum(p * _star_slot_weight(pos_, "bench")
                        for pos_, p in _bench_position_probs().items())
        _STAR_POS_MULT_MEAN[context] = mean
    if not mean:
        return 1.0
    return _star_slot_weight(pos, context) / mean


def split_star_prob_by_position(p_world, p_elite, pos, context="starter"):
    """(p_world, p_elite) -> 포지션 가중치를 반영한 (p_world', p_elite').

    총 스타 확률(p_world + p_elite)은 건드리지 않고 월드클래스/엘리트
    사이 배분만 옮긴다 — GK는 월드클래스 몫이 줄고 그만큼 엘리트로 가고,
    ST는 반대다. 그래서 "스타 슬롯 자체가 몇 개인가"를 튜닝해둔 기존
    밸런스(_star_counts/_prestige_star_prob)는 전혀 흔들리지 않는다.
    """
    total = (p_world or 0.0) + (p_elite or 0.0)
    if total <= 0:
        return p_world, p_elite
    new_world = min(total, max(0.0, (p_world or 0.0)
                                * star_position_multiplier(pos, context)))
    return new_world, total - new_world


def _wildcard_thin(team_cap, u):
    """[2026-11-26 B안, 신민용+GPT 확정] 일반 신인 와일드카드 확률을 출신 리그 성장 상한(team_cap)별로 낮춘다 —
    상한 80+ 1.5%(기존 그대로) · 70~79 0.5% · 70 미만 0.2%. 약한 리그에서도 극히 드물게 세계적 재능이 나올 가능성은
    남기되, 성장할 환경이 없는 리그에 잠재 90+를 매년 수십 명씩 만들지 않는다(실측: 3년간 성장 상한 60 미만 리그의
    잠재 90+ 211명 중 OVR 85 도달 0명). 와일드카드가 나오면 절대값 추첨 범위는 기존 그대로.
    u는 이미 뽑은 0~0.015 난수 — u < 확률이면 와일드카드 유지(None), 아니면 일반 분기 offset(12~25)을 u에서 고르게
    만들어 돌려준다(전용 계산 — 게임 난수를 더 뽑지 않음). 스위치 꺼짐이면 항상 None."""
    import constants as _Cw
    if not getattr(_Cw, "POT_WILDCARD_BY_CAP", False):
        return None
    base = 0.015
    p = base
    for lo, rate in getattr(_Cw, "POT_WILDCARD_CAP_RATES", ((80, 0.015), (70, 0.005), (0, 0.002))):
        if team_cap >= lo:
            p = rate
            break
    else:
        p = getattr(_Cw, "POT_WILDCARD_CAP_RATES")[-1][1]
    if p >= base or u < p:
        return None
    return 12 + min(13, int((u - p) / (base - p) * 14))


def roll_potential_ovr(team_cap, kind=None):
    """kind: 'worldclass' | 'elite' | None(일반 — 벤치 포함 나머지 전부)."""
    if kind == "worldclass":
        # [2026-09 재조정, 신민용+GPT 확정: "현실 축구는 97 스타가 제일
        # 많고 98은 그보다 적고 99는 극소수 — 97:98:99 ≈ 5:2:1 정도가
        # 자연스럽다"] 예전엔 offset 0~2를 균등추첨(0,1,2 각 1/3)해서
        # 97/98/99가 거의 비슷한 비율로 나왔다 — 이제 offset=2(→97)를
        # 가장 흔하게, 0(→99)을 가장 드물게 가중추첨한다. 99를 더 쉽게
        # 만들 목적이 아니라 정반대(99는 그대로 두고 97 유입만 늘리는
        # 목적)라, 정확히 이 가중치 뒤집기가 필요했다.
        if random.random() < 0.8:
            offset = random.choices([2, 1, 0], weights=[5, 2, 1], k=1)[0]
        else:
            offset = random.randint(3, 5)
    elif kind == "elite":
        offset = random.randint(4, 10)
    else:
        _u = random.random()
        if _u < 0.015:
            # [2026-09 수정] 와일드카드: team_cap과 무관한 세계 공통 희귀
            # 분포에서 절대값을 뽑는다 — 소속팀/소속국의 team_cap이 아무리
            # 낮아도(한국 하위팀 포함) 극히 낮은 확률로 97+가 나올 수 있다.
            # 이 값 자체가 team_cap보다 낮게 나올 수도 있다(무조건 상향이
            # 아니라 "team_cap 제약에서 풀려난 별도의 추첨"이라는 뜻) —
            # 호출부가 이미 max(ovr, roll_potential_ovr(...))로 감싸고
            # 있어 현재 OVR 밑으로 떨어지는 문제는 없다.
            # [2026-11-26 B안] 출신 리그 성장 상한별 와일드카드 확률(POT_WILDCARD_BY_CAP) — 기존 추첨(_u·절대값 추첨)을
            # 그대로 소비한 뒤 _u만으로 판정·대체하므로 게임 난수 흐름은 끔과 같다(_wildcard_thin 참고).
            _wv = max(1, min(99, _roll_global_wildcard_abs()))
            _thin = _wildcard_thin(team_cap, _u)
            if _thin is not None:
                return max(1, min(99, team_cap - _thin))
            return _wv
        offset = random.randint(12, 25)
    return max(1, min(99, team_cap - offset))


def _tier_top_ovr(grade, tier, continent_bonus=0, country=None):
    """그 등급·tier 리그에서 도달 가능한 최고 OVR.
    continent_bonus: 대륙별 OVR 보정치 (유럽+1, 아시아-3 등)
    country: [2026-08 신설] COUNTRY_LEAGUE_OVR_OVERRIDE에 등록된 나라면
        상한을 그 오버라이드 기반 값으로 대체한다(등급 문자는 그대로 두고
        실제 스쿼드 OVR 범위만 별도 조정하는 용도). 오버라이드가 적용되면
        continent_bonus는 더하지 않는다 — 오버라이드 값 자체가 이미 그
        나라에 특화된 값이라, 대륙 단위 보정을 얹으면 이중 보정이 된다.
        [2026-08 버그수정, 신민용 리포트: "K1 OVR을 내렸더니 K2랑 겹친다"]
        예전엔 이 대체가 tier==1일 때만 일어나고 tier2 이하는 대륙보정만
        더한 grade 기본표를 그대로 썼다 — get_ovr_range()가 이미
        "오버라이드가 tier1 기본값 대비 이동한 만큼(delta)을 tier2 이하에도
        동일 적용"하도록 고쳐졌으니, 여기서도 tier에 상관없이
        get_ovr_range()를 거쳐 그 값을 그대로 쓴다(로직 이원화 방지 —
        이번 버그 자체가 이 함수와 get_ovr_range가 따로 놀아서 생겼었다).

    [버그수정 2026-07] 예전엔 OVR_RANGES에 그 등급의 tier가 정의 안 돼
    있으면(예: SS 5부, S 6부처럼 나중에 부수가 늘었는데 표를 못 채운 경우)
    무조건 45로 떨어졌는데, 이게 등급별 실제 최상단 값(SS는 90~100대)과
    무관한 고정값이라 자칫 "정의 안 된 tier가 tier1과 비슷해지는" 것보다는
    낫지만, 반대로 "SS/S처럼 원래 높은 등급인데 갑자기 뚝 떨어지는" 부자연스러운
    단절이 생겼다. 이제는 그 등급 안에서 정의된 가장 깊은 부수를 기준으로,
    한 부수당 일정폭(STEP)씩 자연스럽게 더 깎아 내려가도록 한다 — 등급표에
    없는 부수가 나와도(향후 부수를 더 늘려도) 항상 "한 단계 위보다는 낮고,
    급격한 단절은 없는" 값이 나온다."""
    if country and country in COUNTRY_LEAGUE_OVR_OVERRIDE:
        _rng = get_ovr_range(grade, tier, country)
        if _rng:
            return min(100, _rng[1])
    grade_ranges = OVR_RANGES.get(grade, {})
    rng = grade_ranges.get(tier)
    if rng:
        return min(100, rng[1] + continent_bonus)
    if grade_ranges:
        deepest_tier = max(grade_ranges)
        deepest_top = grade_ranges[deepest_tier][1]
        STEP = 8   # 부수 하나 내려갈 때마다 대략적인 감쇠폭
        extra_tiers = tier - deepest_tier
        return min(100, max(15, deepest_top - extra_tiers * STEP) + continent_bonus)
    return 45


def _target_ovr(grade, tier, team_strength, role_idx, continent_bonus=0, prestige_bonus=0, country=None):
    """팀 강도(0~1) + 역할 순번(0=에이스 … 10=막내)으로 목표 OVR 산출.
    [2026-07 신설] prestige_bonus: 명문팀 전용 추가 보너스. continent_bonus처럼
    _tier_top_ovr()의 top 자체에 더하면 SS등급 클램프("if grade=='SS':
    continent_bonus=min(continent_bonus,0)")에 걸려 사라져버린다(하필 이
    보너스가 정작 필요한 EPL 등 SS등급 명문팀에서 무효화되는 것) — 그래서
    top 계산 이후, ace 산출 단계에서 따로 더한다. role_mult를 곱하기 전에
    더해서 에이스일수록 보너스를 온전히 받고 벤치로 갈수록 비례해 줄어들게
    한다(스카우팅/인프라 우위가 에이스급에서 가장 크게 드러난다는 설계).
    [2026-08 신설] country: COUNTRY_LEAGUE_OVR_OVERRIDE 조회용, _tier_top_ovr로
    그대로 전달.
    [2026-08 재수정] 위 클램프(하한 고정)를 실측해보니 부작용이 있었다 —
    약체팀(team_strength=0)과 최강팀(team_strength=1) 둘 다 벤치 포지션
    다수가 같은 고정 하한(84)에 몰려버려서, 정작 "팀간 실력 격차"가
    거의 사라졌다(신민용 리포트: "포르투갈 1부가 85~87로만 뜬다" — 실측:
    최약체 평균 85.0, 최강팀 평균 86.6, 격차 겨우 1.6점). 하한 자체를
    team_strength에 비례해서 올린다 — 약체팀은 여전히 lo 근처까지 내려갈
    수 있지만, 강팀은 그보다 확실히 높은 지점을 하한으로 삼는다. 그
    결과 "선수 개인이 lo 밑으로는 절대 안 내려간다"는 보장은 유지하면서,
    "약체팀 벤치 << 강팀 벤치"라는 팀간 격차도 되살아난다.
    """
    prof = TEAM_ROLE_PROFILE.get(star_rule_grade(grade), TEAM_ROLE_PROFILE["F"])   # [2026-10 ①]
    top = _tier_top_ovr(grade, tier, continent_bonus, country)
    # 팀 에이스 목표: 강팀일수록 리그 top에 근접
    ace = top * (prof["ace_lo"] + (1.0 - prof["ace_lo"]) * team_strength) + prestige_bonus
    role_mult = 1.0 - prof["spread"] * (role_idx / 10.0)
    result = ace * role_mult
    ovr_rng = get_ovr_range(grade, tier, country)
    if ovr_rng:
        lo, hi = ovr_rng
        # [2026-08] 하한 자체를 team_strength로 보간 — 0(최약체)이면 lo
        # 그대로, 1(최강팀)이면 lo와 hi 사이 BENCH_FLOOR_GROWTH만큼 올라간
        # 지점까지. 이렇게 하면 두 팀 다 "그 팀 나름의 하한" 밑으로는 안
        # 내려가면서도, 강팀 하한이 약체팀 하한보다 확실히 높아 팀간 격차가
        # 유지된다.
        BENCH_FLOOR_GROWTH = 0.5
        effective_lo = lo + (hi - lo) * BENCH_FLOOR_GROWTH * team_strength
        result = max(result, effective_lo)
    return result


# [2026-08 신설, 벤치 인원 확장 1단계] 후보(벤치) 슬롯 하나가 그 앞
# 슬롯보다 추가로 더 깎이는 폭. _target_ovr의 role_idx(0~10, "0=에이스…
# 10=막내") 스케일은 11자리(주전) 전제로 이미 정밀 튜닝돼 있어 그대로
# 두고, 벤치는 "막내(role_idx=10)" 지점을 출발선으로 삼아 거기서부터
# 서열(bench_rank)만큼 선형으로 더 깎는 별도 곡선을 쓴다.
BENCH_OVR_DECAY_PER_SLOT = 2.5


def _bench_target_ovr(grade, tier, team_strength, bench_rank, continent_bonus=0,
                       prestige_bonus=0, country=None):
    """벤치(후보) 선수 목표 OVR. bench_rank: 0=벤치 1번째(GK) … 6=벤치
    마지막(LW). 기존 _target_ovr(role_idx=10, 주전 중 가장 낮은 지점)을
    출발선으로 삼아 bench_rank가 깊어질수록 BENCH_OVR_DECAY_PER_SLOT만큼
    추가로 뺀다. _target_ovr 내부의 하한 클램프(effective_lo)를 그대로
    거친 뒤에 감쇠를 얹으므로, 주전 하한 로직(팀간 격차 유지용)에 영향을
    주지 않고 벤치만 그보다 확실히 낮게 내려간다. 절대 하한 30은 극단적인
    약체팀에서도 음수/비현실적 값이 나오지 않도록 하는 안전장치.
    """
    base = _target_ovr(grade, tier, team_strength, 10, continent_bonus, prestige_bonus, country)
    return max(30.0, base - BENCH_OVR_DECAY_PER_SLOT * (bench_rank + 1))


# [2026-11-06 신설, 신민용 요청 — 선수 공급원(feeder) 바탕] 1군이 선수를 끌어올 수 있는 "공급원"을 종류별로 한 곳에서
# 정의한다. 지금 있는 종류는 리그에 속한 산하팀(B팀·II·U21처럼 리그 표에 들어가 있는 팀, teams.parent_team_id가 모구단)뿐이다.
# 나중에 리그 밖 U-21 스쿼드(예: "첼시 U-21")를 넣으면 teams.classification_status=FEEDER_U21_CLASS로 만들고
# FEEDER_KINDS에 FEEDER_KIND_U21을 추가하면 된다 — 콜업 처리(game_engine._callup_from_feeder)·GK 규칙
# (ai_lifecycle.feeder_callup_gk_ok)·이적 기록 종류(FEEDER_CALLUP_LOG_TYPE)는 이미 공급원 종류와 무관하게 공통이다.
# U-21을 넣을 때 따로 정해야 하는 것(지금은 만들지 않음): ① 언제 콜업하나(산하팀은 "모구단 강등으로 같은 부수가 됐을 때"
# 라는 리그 규칙이 계기 — U-21은 리그가 없으니 부족 포지션 기준 등 별도 계기) ② 산하팀 연령 정리·신인 충원
# (ai_lifecycle._affiliate_age_cleanup/_affiliate_intake는 지금 AFFILIATE 팀만 본다) ③ GK 인원 규칙을 U-21에도 걸지.
FEEDER_KIND_AFFILIATE = "affiliate"
FEEDER_KIND_U21 = "u21"
FEEDER_U21_CLASS = "U21"
FEEDER_KINDS = (FEEDER_KIND_AFFILIATE,)          # 켜진 공급원 종류(지금은 산하팀만)
FEEDER_CALLUP_LOG_TYPE = {FEEDER_KIND_AFFILIATE: "1군 콜업", FEEDER_KIND_U21: "1군 콜업"}


def feeder_sources(c, parent_id, kinds=None):
    """모구단(parent_id)의 공급원 팀 목록 [(row, 종류)] — row는 id·name·current_tier·classification_status.
    산하팀(affiliate) = parent_team_id가 이 팀인 팀 중 U-21 스쿼드가 아닌 팀(지금은 U-21 스쿼드가 없어 예전 조회와 같다 —
    순서도 같은 표 순서). U-21(u21) = classification_status가 FEEDER_U21_CLASS인 팀(FEEDER_KINDS에 넣었을 때만)."""
    kinds = FEEDER_KINDS if kinds is None else kinds
    out = []
    for r in c.execute("SELECT id, name, current_tier, classification_status FROM teams WHERE parent_team_id=?",
                       (parent_id,)).fetchall():
        is_u21 = (r["classification_status"] or "") == FEEDER_U21_CLASS
        k = FEEDER_KIND_U21 if is_u21 else FEEDER_KIND_AFFILIATE
        if k in kinds:
            out.append((r, k))
    return out


def affiliate_parent_map(c):
    """[2026-10 유스 시스템] {산하팀 id: 모구단 id} — classification_status='AFFILIATE'이고 parent_team_id가
    있는 팀만(부모 미확인 REVIEW 팀은 독립 구단이라 제외)."""
    try:
        return {int(r[0]): int(r[1]) for r in c.execute(
            "SELECT id, parent_team_id FROM teams WHERE classification_status='AFFILIATE' "
            "AND parent_team_id IS NOT NULL").fetchall()}
    except Exception:
        return {}


# [2026-10 유스 시스템] 월드 생성 중에만 쓰는 산하팀 집합(_generate_all_ai_players가 채우고 비운다).
_YOUTH_GEN_AFF = None
# [2026-10-30, constants.WORLD_SQUAD_BY_FORMATION] 월드 생성 중에만 쓰는 {team_id: 시드 포메이션}.
_GEN_FORMATIONS = None
_GEN_TENDENCY = None   # [2026-10-30 2차] {team_id: tactic_tendency} — 대체 포메이션 산정용


def _seed_formation_map(c):
    """[2026-10-30] 월드 생성 기준 포메이션 — team_formation_seed 우선, 없으면 teams.formation.
    새 게임(reset_game_data)은 선수 생성 '뒤에' _reset_formations_from_seed로 포메이션을 되돌리므로
    생성 시점의 teams.formation은 직전 판 마지막 값이다 — 반드시 시드 표를 먼저 본다.
    기존 SELECT에 JOIN을 붙이지 않고 따로 읽는다(행 순서·난수 소비 보존)."""
    out = {}
    try:
        for r in c.execute("SELECT id, formation FROM teams"):
            out[r[0]] = r[1]
        for r in c.execute("SELECT team_id, formation FROM team_formation_seed"):
            if r[1]:
                out[r[0]] = r[1]
    except Exception:
        pass
    return out


def _youth_seed_age(base_age, over_used):
    """[2026-10 유스 시스템, constants.YOUTH_AGE_RULES] 산하팀 시작 나이. 기존 분포로 뽑힌 나이(base_age)가
    24세+이고 그 팀 예외 자리(YOUTH_OVERAGE_MAX)가 남았으면 그대로, 아니면 YOUTH_SEED_AGE_WEIGHTS에서 다시 뽑는다.
    반환: (나이, 예외 자리를 썼는지)."""
    import constants as _Cy
    if getattr(_Cy, "YOUTH_SEED_NO_OVERAGE", False):
        # [2026-10-31 변경, 신민용 확정] 산하팀은 일반 분포로 뽑은 나이를 쓰지 않고 항상 유스 생성 나이 분포
        # (YOUTH_SEED_AGE_WEIGHTS, 16~23세 — 시즌 중 생성과 같은 표)에서 뽑는다. 예전엔 일반 분포로 23세 이하가
        # 나오면 그 나이를 그대로 써서 실제 분포가 표와 달랐다.
        _ages = list(_Cy.YOUTH_SEED_AGE_WEIGHTS)
        return random.choices(_ages, weights=[_Cy.YOUTH_SEED_AGE_WEIGHTS[a] for a in _ages])[0], False
    if base_age > _Cy.YOUTH_MAX_AGE:
        # [2026-10] YOUTH_SEED_NO_OVERAGE면 월드 생성 때는 예외 자리를 쓰지 않는다(전원 17~23세).
        if over_used < _Cy.YOUTH_OVERAGE_MAX and not getattr(_Cy, "YOUTH_SEED_NO_OVERAGE", False):
            return base_age, True
        _ages = list(_Cy.YOUTH_SEED_AGE_WEIGHTS)
        return random.choices(_ages, weights=[_Cy.YOUTH_SEED_AGE_WEIGHTS[a] for a in _ages])[0], False
    return base_age, False


def _generate_all_ai_players(c, progress_cb=None):
    # 리그 단위로 묶어 8팀에 강→약 강도를 분배해야 팀 간 위계가 생긴다.
    # [리그등급 분리] cn.grade는 국대 등급 → 리그 OVR/연봉엔 COUNTRY_LEAGUE_GRADE 사용
    # [2026-07 신설, 신민용 지적: "네임드 팀들이 너무 쉽게 강등당한다"]
    # team_strength(팀 강도) 배정에 팀 이름(t.name)이 필요해져서 SELECT에 추가.
    c.execute("""SELECT t.id AS tid, t.name AS tname, t.current_tier AS tier,
                        cn.grade AS grade, cn.id AS cid, t.league_id AS lid,
                        cn.name AS cname, cn.continent AS continent
                 FROM teams t JOIN leagues l ON t.league_id=l.id
                 JOIN countries cn ON l.country_id=cn.id
                 ORDER BY t.league_id, t.id""")
    rows = [dict(r) for r in c.fetchall()]
    # [2026-10 병역 시스템] 군팀은 선수를 생성하지 않는다 — 군팀 선수는 입대한
    # 한국 선수뿐(보충 생성 금지 원칙과 동일). 군대가 없으면 rows 그대로.
    from military_service import drop_military_teams as _drop_mil_teams
    rows = _drop_mil_teams(c, rows, "tid")
    # [2026-10 유스 시스템] 산하팀은 시작 나이를 유스 규칙으로(_youth_seed_age). 스위치 OFF면 None.
    global _YOUTH_GEN_AFF
    import constants as _Cy
    _YOUTH_GEN_AFF = set(affiliate_parent_map(c)) if _Cy.YOUTH_AGE_RULES else None
    global _GEN_FORMATIONS, _GEN_TENDENCY
    _GEN_FORMATIONS = (_seed_formation_map(c)
                       if (_world_squad_by_formation_on() or SEED_SQUAD_RULED_BY_FORMATION) else None)
    _GEN_TENDENCY = ({r[0]: r[1] for r in c.execute("SELECT id, tactic_tendency FROM teams")}
                     if _world_squad_by_formation_on() else None)

    # 리그별 그룹핑
    leagues: dict = {}
    for r in rows:
        leagues.setdefault(r["lid"], []).append(r)

    _total_teams = len(rows)
    _done = 0
    # [2026-08 최적화] 팀마다 "SELECT name FROM player_names WHERE country_id=?
    # ORDER BY RANDOM()"을 새로 날렸었다 — 팀 수(10,423)만큼 쿼리가 나가는데,
    # 정작 국가 수는 210개뿐이라 대부분 같은 나라를 위해 매번 다시 조회하는
    # 중복 쿼리였다. 실측 결과 이 쿼리 하나가 전체 선수단 생성 시간의 40%
    # 가까이를 차지 — DB 쓰기(INSERT)보다 훨씬 큰 병목이었다.
    # ORDER BY RANDOM()의 "정렬"은 아래에서 random.choice()로 매번 무작위
    # 선택하는 로직상 순서에 아무 영향이 없으므로(균등 추출은 입력 순서와
    # 무관), 국가별로 딱 한 번만 조회해 캐싱하고 이후 같은 나라의 모든
    # 팀은 캐시를 재사용한다. 결과물(어떤 이름이 어떤 확률로 배정되는지)은
    # 기존과 동일 — 그냥 같은 조회를 10,423번이 아니라 210번만 한다.
    _name_pool_cache: dict = {}
    # [2026-07 신설, 신민용 확정] 명문팀 전용 team_strength 보너스. ace_lo
    # (팀 간 OVR 격차의 전체 폭)는 예전 지적("같은 1부인데 팀간 격차가
    # 너무 크다")대로 좁게 유지한다 — 이걸 다시 넓히면 명문팀 문제는
    # 고쳐져도 관련 없는 일반 팀들 간의 격차 문제가 되살아난다.
    # [2026-07 정리] 명문팀 보정은 _target_ovr의 prestige_bonus 파라미터
    # (SS등급 클램프를 피해가도록 설계된 쪽)로 일원화한다 — 한때 여기서도
    # team_strength 자체를 올리는 별도 보너스를 썼는데, 그러면 두 메커니즘이
    # 동시에 적용돼 이중 보정이 된다. team_strength 분포/곡선 자체는 순위
    # 뽑기 결과 그대로 두고 건드리지 않는다.
    for lid, teams in leagues.items():
        n = len(teams)
        # [2026-07 v2 확장, 신민용 제안: "명문도 위상이 다른데 이분법이면
        # 아쉽다 — 3단계(세계적 초명문/빅클럽/전통 강호) 체계가 활용도가
        # 높다"] data/prestige_clubs.py의 PRESTIGE_TEAMS를 3단계 등급
        # 구조로 재편했다 — 등급별 가중치는 prestige_weight()가
        # PRESTIGE_WEIGHT_BY_LEVEL에서 찾아 반환한다(3급=뮌헨/PSG/레알
        # 등, 2급=첼시/도르트문트 등, 1급=토트넘/레버쿠젠 등, 비명문=1.0).
        teams_info = [{"weight": prestige_weight(t.get("cname", ""), t.get("tname", ""))}
                      for t in teams]
        perm = weighted_team_order(teams_info)   # perm[0]=이번 시즌 최강팀 인덱스, ...
        league_used: set = set()
        for rank, team_idx in enumerate(perm):
            team = teams[team_idx]
            team_strength = 1.0 - (rank / (n - 1)) if n > 1 else 1.0
            # [리그등급 분리] 국대 등급(grade) 대신 리그 전용 등급 사용
            league_grade = get_country_league_grade(team.get("cname", ""), team["grade"])
            team_with_lg = dict(team)
            team_with_lg["grade"] = league_grade
            _generate_team_players(c, team_with_lg, team_strength, league_used,
                                    name_pool_cache=_name_pool_cache)
            _done += 1
            if progress_cb and (_done % 20 == 0 or _done == _total_teams):
                progress_cb(_done, _total_teams, team.get("cname", ""))

    # [2026-09 신설, 신민용 리포트: "새 게임 시작했는데 베트남(C등급,
    # 상한3)에 90+ OVR 5명이 그대로 있다 — 등급 상한이 안 지켜진다"]
    # ai_lifecycle._enforce_intl_breakout_caps(그 등급 기준선을 넘는
    # 인원이 상한을 초과하면 초과분만 트리밍)는 지금까지 "시즌 전환"
    # (run_ai_offseason) 시점에만 호출됐다 — 그런데 이 함수(전세계
    # 선수단 최초 생성, "새 게임"이 호출하는 _regenerate_ai_players와
    # seed_initial_data 둘 다 이 함수를 거친다)는 시즌이 한 번도 안
    # 지난 시점이라, 그 호출이 아직 한 번도 일어나지 않은 상태다.
    # 국적은 소속 클럽과 무관하게 배정되므로, 막 생성된 전세계 스쿼드
    # 안에서도 등급 낮은 나라 국적 선수가 우연히 강클럽 슬롯에 배정돼
    # 그 나라 상한을 초과하는 경우가 "새 게임 시작 즉시" 이미 있을 수
    # 있다 — 첫 시즌이 끝날 때까지 기다리지 않고, 여기서 바로 한 번
    # 상한을 강제해 새 게임 시작 시점부터 바로 지켜지게 한다.
    from ai_lifecycle import _enforce_intl_breakout_caps
    _enforce_intl_breakout_caps(c, get_game_start_year())

    # [2026-09 신설] 방금 만든 전 세계 선수단의 주발을 여기서 채운다.
    # 이 함수가 "새 게임"(_regenerate_ai_players)과 최초 설치
    # (seed_initial_data) 두 경로의 공통 생성 지점이라, 여기 한 곳이면
    # 두 경로가 모두 덮인다 — seed_initial_data 쪽은 이 호출 직후에
    # ai_players_seed 스냅샷을 뜨므로 그 스냅샷에도 주발이 들어간다.
    # id가 AUTOINCREMENT라 INSERT 시점엔 결정적 해시의 입력이 없어서
    # 사후 백필로 채운다(assign_missing_feet 주석 참고).
    assign_missing_feet(c)


def _topup_foreign_floor(_rows, star_kind_by_slot, team_country, team_continent,
                          quota_lo, foreign_count, starter_floor=None, grade=None,
                          bench_cap=None):
    """[2026-08 신설] 팀 생성 직후 실제 외국인 수가 국가별 목표 범위
    하한(quota_lo)에 못 미치면, 벤치(후보) 자리부터 우선해서 자국 선수
    일부를 외국인으로 바꿔 하한을 맞춘다. 스타 슬롯(star_kind_by_slot)은
    "축구 강국 우선" 로직으로 이미 국적이 확정된 자리라 건드리지 않는다.
    _rows는 (팀id,이름,포지션,...,국적,potential_ovr) 튜플 리스트. [2026-09
    수정] potential_ovr이 국적 뒤에 새로 추가되면서 국적은 더 이상 마지막
    원소가 아니다(인덱스 -2로 이동, potential_ovr이 -1) — 아래 두 군데
    (domestic_idx 필터, row[-1] 대입)를 그에 맞춰 고쳤다. potential_ovr
    자체는 국적이 바뀐다고 달라질 이유가 없으므로(재능은 국적과 무관) 그
    값은 그대로 둔다.

    [2026-09 신설, 신민용 리포트: "용병은 어지간하면 주전에 속할 OVR을
    가지고 있는 게 맞다"] _generate_team_players 본문(국적을 먼저
    정하고 그게 외국인이면 target을 starter_floor로 미리 플로어링)과
    똑같은 원칙을 여기도 적용해야 한다 — 이 함수는 "원래 자국 선수로
    생성된"(그래서 target이 보통 벤치 수준으로 낮게 잡혔을) 행의 국적만
    나중에 외국인으로 바꿔치기하므로, OVR을 그대로 두면 정확히 사용자가
    지적한 "로테이션/대기급 낮은 OVR 외국인"이 다시 생긴다. starter_floor
    가 주어지고 현재 OVR이 그보다 낮으면, 이미 이 프로젝트에서 쓰는
    패턴(스탯 전체에 부족분을 균등하게 더해 개성은 유지한 채 OVR만
    끌어올림)으로 15개 스탯과 OVR(인덱스 18)을 같이 갱신한다."""
    if foreign_count >= quota_lo:
        return foreign_count
    _init_nationality_tables()
    deficit = quota_lo - foreign_count
    domestic_idx = [i for i in range(len(_rows))
                    if i not in star_kind_by_slot and _rows[i][-2] == team_country]
    # 벤치(TEAM_STARTER_COUNT 이상)부터 우선 — bool 정렬(False가 먼저)로
    # "벤치인가(i>=TEAM_STARTER_COUNT)"가 True인 항목을 앞으로 보낸다.
    domestic_idx.sort(key=lambda i: i < TEAM_STARTER_COUNT)
    # [2026-09 신설, 신민용 확정: "브라질 용병 10% — A급 리그부터 아래까지"]
    # _pick_nationality와 같은 규칙. 이 경로는 같은 대륙에서만 뽑아서 남미
    # 밖 하위 리그(아시아·오세아니아 등)는 브라질이 사실상 0이었다 — 1시즌
    # 헤드리스 실측 F급 리그 3.2%가 이 때문. grade를 안 넘기면 예전과 동일.
    from constants import BRAZIL_FOREIGN_SHARE, BRAZIL_FOREIGN_EXEMPT_GRADES
    _bra_rule = (grade is not None and team_country != "브라질"
                 and grade not in BRAZIL_FOREIGN_EXEMPT_GRADES)
    for i in domestic_idx[:deficit]:
        _force_bra = _bra_rule and random.random() < BRAZIL_FOREIGN_SHARE
        pool = [(n, r) for n, r in _CONTINENT_COUNTRIES.get(team_continent, [])
                if n != team_country and not (_bra_rule and n == "브라질")]
        # [2026-09] _nat_ceiling_penalty 정의부 주석 참고 — 이 경로로
        # 외국인이 된 벤치 슬롯도 아래에서 target이 starter_floor까지
        # 올라가므로, 국적 추첨도 그 OVR 기준으로 걸러야 한다.
        nat = ("브라질" if _force_bra
               else _weighted_country_pick(pool, slot_ovr=starter_floor) or team_country)
        if nat == team_country:
            continue
        row = list(_rows[i])
        row[-2] = nat
        pos = row[2]
        cur_ovr = row[18]
        if starter_floor is not None and cur_ovr < starter_floor:
            _deficit = round(starter_floor) - cur_ovr
            _stats = {s: row[3 + si] for si, s in enumerate(ALL_STATS)}
            for _s in ALL_STATS:
                _stats[_s] = min(99, max(1, int(round(_stats[_s] + _deficit))))
            for si, s in enumerate(ALL_STATS):
                row[3 + si] = _stats[s]
            row[18] = calc_ovr(pos, _stats)
        # [2026-10 신설, 신민용 확정 — A안] 빅5 1부 외국인 벤치 상한(본문 경로와 같은 규칙,
        # _BENCH_FOREIGN_CAP_COUNTRIES 정의부 주석 참고). 아래 잠재력 보장보다 먼저 걸어야
        # 끌어올렸다 내린 OVR이 잠재력에 남지 않는다. 이 경로의 잠재력은 자국 선수로 만들
        # 때(하한 없는 목표) 이미 정해졌으므로 따로 낮추지 않는다. 난수 사용 없음.
        if bench_cap is not None and i >= TEAM_STARTER_COUNT and row[18] > bench_cap:
            _stats = {s: row[3 + si] for si, s in enumerate(ALL_STATS)}
            _stats, row[18] = _lower_stats_to_ovr(pos, _stats, row[18], bench_cap)
            for si, s in enumerate(ALL_STATS):
                row[3 + si] = _stats[s]
        if starter_floor is not None and cur_ovr < starter_floor:
            # [2026-09 버그수정, 헤드리스 스모크테스트로 발견] 이 보정이
            # ovr을 끌어올리는데 potential_ovr(마지막 원소)은 그대로 두면
            # "잠재력이 지금 실력보다 낮다"는 모순이 다시 생길 수 있다 —
            # database._generate_team_players 본문과 동일한 원칙으로
            # 최소한 방금 끌어올린 ovr만큼은 potential_ovr도 같이 보장한다.
            row[-1] = max(row[-1], row[18])
        _rows[i] = tuple(row)
        foreign_count += 1
    return foreign_count


# [2026-09 신설] 월드시드 신인에게도 연봉을 매긴다 — 예전엔 아래 INSERT가
# salary 컬럼을 아예 안 써서 최초 생성된 전 세계 26.9만 명이 전부 salary=0
# 이었다(이적한 선수만 연봉이 생겨, 실측 66.9%가 0). contract_end_year/
# created_year가 바로 이 INSERT에서 똑같은 이유로 빠져 있다가 고쳐진 적이
# 있는데(아래 주석 참고) salary가 그때 같이 안 고쳐진 잔여분이다.
#
# [성능] _calc_ai_salary(=economy._calc_salary)는 1회 약 11µs라 26.9만 번
# 부르면 실측 3.94초가 그대로 새 게임 생성 시간에 얹힌다. 그래서 메모한다.
# 키에서 팀명을 빼고 명문등급(prestige_level)을 쓰는 게 핵심인데, 이건
# 근거가 있다 — _calc_salary가 team_name을 쓰는 경로는 prestige_salary_mult
# 하나뿐이고 그 함수는 team_name을 곧바로 prestige_level(country, team_name)
# 으로 바꿔서만 쓴다. 즉 명문등급이 같으면 결과가 반드시 같다.
# 실측 검증: 실제 월드 26.9만 명 전수 대조에서 캐시 결과와 직접 계산
# 결과의 불일치 0건, 3.94s -> 0.55s(86% 절감, 호출 15,288회로 감소).
# 순수함수 메모라 난수를 소비하지 않으며(getstate 전후 동일 확인) 월드
# 분기를 일으키지 않는다.
_AI_SEED_SALARY_MEMO: dict = {}


def _seed_salary(grade, tier, ovr, cname, tname, plevel, year):
    """월드시드 신인 1명의 연봉. 위 메모 주석 참고 — 같은 (등급, 부수,
    OVR, 국가, 명문등급, 연도)면 항상 같은 값이므로 캐시가 안전하다."""
    key = (grade, tier, ovr, cname, plevel, year)
    val = _AI_SEED_SALARY_MEMO.get(key)
    if val is None:
        try:
            from economy import _calc_salary
            val = _calc_salary(grade, tier, ovr, country=cname,
                               team_name=tname, year=year)
        except Exception:
            # ai_lifecycle._calc_ai_salary와 동일한 정책 — 연봉 계산 실패가
            # 세계 생성 전체를 멈추면 안 되므로 조용히 0으로 흡수한다.
            val = 0
        _AI_SEED_SALARY_MEMO[key] = val
    return val


def _generate_team_players(c, team, team_strength, league_used: set = None, name_pool_cache: dict = None):
    grade = team["grade"]; tier = team["tier"]
    continent = team.get("continent", "유럽")
    if league_used is None:
        league_used = set()

    # 대륙별 OVR 보정치 + [신규] 나라별 미세조정(COUNTRY_OVR_ADJ)
    continent_bonus = CONTINENT_OVR_BONUS.get(continent, 0)
    continent_bonus += COUNTRY_OVR_ADJ.get(team.get("cname", ""), 0)
    # SS는 이미 상한(100)에 근접 → 보정 축소 (초과 방지)
    if grade == "SS":
        continent_bonus = min(continent_bonus, 0)

    # [2026-07 신설] 명문팀 전용 OVR 보너스 — ace_lo(팀간 전반 격차)는 건드리지
    # 않고, 명문팀에만 별도로 얹는다. continent_bonus와 달리 SS등급 클램프의
    # 영향을 안 받도록 _target_ovr 안에서 top 계산 이후 단계에 더해진다.
    prestige_bonus = PRESTIGE_OVR_BONUS if is_prestige(
        team.get("cname", ""), tier, team.get("tname", "")) else 0

    # [2026-08 순서 변경] GLOBAL_PRESTIGE_STAR_CFG(아래 _star_counts 호출)가
    # prestige_level을 알아야 해서, 원래 _star_prestige_bonus 계산 때 하던
    # prestige_level() 조회를 여기로 앞당긴다 — 계산 자체는 기존과 동일.
    _plevel = prestige_level(team.get("cname", ""), team.get("tname", ""))

    # [2026-08 신설, 신민용 요청: "S등급(레알/바르사 등) 명문팀이 SS등급
    # (잉글랜드) 명문팀한테 밀리면 안 된다 — 단, 브라질은 예외"] 위
    # prestige_bonus는 _target_ovr(일반 곡선)용이라 SS/S 1부(el_fill_rest=
    # True, 스쿼드 전원이 스타 슬롯)에는 적용될 자리가 없었다. 스타 슬롯
    # 전용 보정을 레벨별로 따로 둔다. 브라질은 이미 CONTINENT_OVR_BONUS
    # (남미=0 vs 유럽=+1)와 COUNTRY_OVR_ADJ(-1)로 tier_top 자체가 유럽
    # S등급보다 2점 낮게 잡혀 있어서, 이 보정을 브라질에 따로 빼지 않아도
    # 실측상 유럽 S등급 명문팀보다 확실히 아래에 남는다(검증 완료).
    _star_prestige_bonus = {3: 3.0, 2: 2.0, 1: 1.5}.get(_plevel, 0.0)
    # [2026-08 추가 → 2026-08 재수정, 신민용 리포트: "잉글랜드 명문팀들이
    # 파워랭킹 안에 들어갈 수 있는데 안 들어간다 — 다른 나라 최상위권보다
    # OVR가 낮은 듯하다"] 위 +2.0 보정은 "SS의 구조적 우위: tier_top 100
    # vs S 96~97"를 상쇄하려고 도입됐는데, 그 근거였던 tier_top 계산식
    # 자체가 이후(COUNTRY_LEAGUE_OVR_OVERRIDE 도입)에 바뀌었다 —
    # _tier_top_ovr()는 tier==1이고 그 나라가 오버라이드 표에 있으면 이제
    # OVR_RANGES 공식이 아니라 오버라이드 상한을 그대로 쓴다. 그 표를 보면
    # 잉글랜드(88~98)·스페인(89~98)·프랑스(88~98)의 tier_top은 이미
    # 전부 98로 동률이고, 독일·이탈리아(87~97)만 97로 한 단계 아래다 —
    # 즉 "SS가 100이라 압도적으로 유리하다"는 이 보정의 전제 자체가 더
    # 이상 사실이 아닌데, 보정만 그대로 남아서 이제는 반대로 S등급
    # (레알/바르사/PSG 등)이 잉글랜드보다 더 세게 나오는 원인이 됐다
    # (실측 5회 평균: 잉글랜드 레벨3 95.53 vs S(비브라질) 레벨3 96.10,
    # 잉글랜드가 오히려 0.56점 낮음 — 신민용 리포트와 일치). tier_top이
    # 이미 오버라이드로 동률(98=98) 맞춰져 있으므로, 이 보정은 더 이상
    # 필요 없어 제거한다 — 제거 후엔 잉글랜드/스페인/프랑스가 동일한
    # tier_top(98) + 동일한 레벨3 기본 보너스(3.0)로 사실상 동급이 되고,
    # 독일/이탈리아(tier_top 97)는 자연스럽게 한 단계 아래로 남는다.

    # [2026-09 신설, 신민용 확정: "사우디는 빅4만 84~88, 나머지 1부는
    # J리그보다 낮게"] 위 레벨별 기본 보너스(3.0/2.0/1.5)는 전 국가 공용
    # 이라 여기서 못 건드린다 — 그런데 tier_top(국가 공통 상한) 하나를
    # 낮추면 일반 커브(비간판팀)와 스타 커브(간판팀)가 같이 낮아져서
    # "간판 4팀만 J리그보다 높고 나머지는 J리그보다 낮다"는 분리 자체가
    # 안 나온다(실측 확인: 상한을 낮추면 비간판팀은 내려가지만 빅4도
    # 거의 같은 폭으로 같이 내려감). GLOBAL_PRESTIGE_STAR_CFG에 country별
    # extra_bonus를 추가로 두면, 그 나라만 "상한은 낮게(비간판팀 억제) +
    # 등록된 간판팀만 이 추가 보너스로 상한 위까지 다시 밀어올리기"가
    # 가능해진다 — Egypt/Morocco 등 기존 등록국은 extra_bonus 키 자체가
    # 없어 0으로 폴백, 기존 값에 전혀 영향 없다.
    if _plevel >= (GLOBAL_PRESTIGE_STAR_CFG.get(team.get("cname", ""), {})
                   .get("min_level", 2)):
        _star_prestige_bonus += GLOBAL_PRESTIGE_STAR_CFG.get(
            team.get("cname", ""), {}).get("extra_bonus", 0.0)

    # [2026-09 제거, 신민용 확정: "names.py는 플레이어가 국적 선택 후 이름
    # 고를 때 쓰는 용도고, AI 선수 이름으로 들어가면 그걸 제거해야 해"]
    # 예전엔 여기서 player_names 풀을 읽어 선수마다 실명을 뽑아
    # ai_players.name에 저장했다. 그런데 그 값은 화면에 단 한 번도 안
    # 나온다 — 모든 표시 경로가 custom_name or ai_player_code(id)로
    # 덮어쓴다(world_browser 3811/4146/4345/5634, ui/formation_widget.
    # _mask_ai_names, match_sim/tactical_engine._display_name — 그 함수
    # 주석 자체가 "ai_players.name은 data/names.py에서 뽑은 내부 시드값일
    # 뿐, 화면에는 항상 마스킹된 표시명"이라고 적어두고 있다).
    # 읽는 곳이 없는 값을 만들기 위해 국가별 풀 조회 + 선수당 random.choice
    # 를 돌리고 있었으므로 통째로 제거한다. name_pool_cache/league_used
    # 파라미터는 호출부 호환을 위해 시그니처에만 남겨둔다(미사용).
    # data/names.py와 player_names 표 자체는 그대로 유지한다 —
    # ui/start_screen.py의 "내 선수 이름 추천"이 계속 쓴다.

    # [2026-07 신설] 스타 슬롯(월드클래스/엘리트) 명시적 배정 — 완만한 곡선
    # (_target_ovr)만으로는 "이 팀에 월클이 몇 명"이 보장되지 않아서, 소수
    # 슬롯을 뽑아 리그 상한 근처 OVR로 직접 꽂아 넣는다.
    tier_top = _tier_top_ovr(grade, tier, continent_bonus, team.get("cname", ""))
    n_world, n_elite = _star_counts(grade, team_strength, continent_bonus, tier=tier,
                                     country=team.get("cname", ""), prestige_level=_plevel)
    # [2026-09 신설, roll_potential_ovr 정의부 주석 참고] 이 팀의 성장 상한
    # (team_cap) — 아래 루프에서 각 선수의 star_kind와 함께 개인별
    # potential_ovr(전성기 도달 가능 상한)을 정하는 기준이 된다.
    _team_growth_cap = compute_ai_growth_cap(grade, tier, team.get("cname", ""), continent)
    # [2026-08 수정, 벤치 인원 확장] 스타 슬롯은 후보(벤치) 자리엔 절대
    # 배정하지 않는다 — 주전 11자리(TEAM_STARTER_COUNT) 안에서만 추첨.
    # [2026-09 재설계, constants.STAR_POSITION_WEIGHT 정의부 주석 참고]
    # 월드클래스 슬롯은 포지션 가중치로 뽑는다(예전엔 균등 shuffle이라
    # GK 9.1% / CB 18.2%였다). 엘리트 슬롯은 남은 자리에서 종전처럼
    # 균등 추첨한다 — 이번 지시는 97~99(월드클래스)에 대한 것이다.
    # 뽑는 개수(n_world/n_elite)는 그대로라 스타 총원은 안 변한다.
    # [2026-10-30, constants.WORLD_SQUAD_BY_FORMATION] 켜져 있으면 포지션 목록(선발=시드 포메이션)을
    # 스타 추첨 전에 만들고, 스타 가중치를 그 선발 칸 순서에 맞춰 보정 계수와 함께 계산한다.
    # 꺼져 있으면 예전처럼 고정 목록 가중치 + 아래 루프에서 _build_squad_positions(난수 순서 그대로).
    _wsf_positions = None
    if _world_squad_by_formation_on():
        _wsf_positions = _build_squad_positions_by_formation(
            grade, tier, (_GEN_FORMATIONS or {}).get(team.get("tid")),
            (_GEN_TENDENCY or {}).get(team.get("tid")))
        _starter_pos = _wsf_positions[:TEAM_STARTER_COUNT]
        _star_w = star_slot_weights_calibrated(_starter_pos)
    elif SEED_SQUAD_RULED_BY_FORMATION:
        # [2026-11] 시작 선수단 포메이션 기준 규칙 배열 — SEED_SQUAD_RULED_BY_FORMATION 주석 참고.
        _wsf_positions = _build_squad_positions_ruled(
            grade, tier, (_GEN_FORMATIONS or {}).get(team.get("tid")),
            youth=(_YOUTH_GEN_AFF is not None and team.get("tid") in _YOUTH_GEN_AFF))
        _starter_pos = _wsf_positions[:TEAM_STARTER_COUNT]
        _star_w = star_slot_weights_calibrated(_starter_pos)
    else:
        _starter_pos = _STARTER_POSITIONS_FOR_STAR
        _star_w = star_slot_weights(_starter_pos)
    star_kind_by_slot = {}
    _world_idx = _weighted_sample_no_replacement(
        range(TEAM_STARTER_COUNT), _star_w, n_world)
    for i in _world_idx:
        star_kind_by_slot[i] = "worldclass"
    _rest = [i for i in range(TEAM_STARTER_COUNT) if i not in star_kind_by_slot]
    random.shuffle(_rest)
    for i in _rest[:n_elite]:
        star_kind_by_slot[i] = "elite"
    # [2026-11 월드클래스 인원] 명문 몫 밖의 월드클래스 자리(목표 상한 WC_CAPPED_OVR + 엘리트 잠재력) —
    # WC_SLOTS_BY_PRESTIGE 정의부 주석 참고. 자리 수·위치·난수 소비는 그대로, 어느 자리가 상한을 받는지만 정한다.
    # 23세 이하 젊은 월드클래스 자리는 아래 루프에서 나이를 뽑은 뒤 SEED_YOUNG_WC_KEEP로 추가 판정한다.
    _wc_capped_slots = set()
    if (WC_SLOTS_BY_PRESTIGE is not None and star_rule_grade(grade) in ("SS", "S") and tier in (1, 2)
            and team.get("cname", "") not in GLOBAL_PRESTIGE_STAR_CFG):
        _wb, _wbn = WC_SLOTS_BY_PRESTIGE.get(_plevel or 0, WC_SLOTS_BY_PRESTIGE[0])
        _wc_full = _wb + round(_wbn * team_strength)
        if tier == 2:
            _wc_full = max(0, _wc_full - 2)   # _star_counts의 2부 감산과 같은 폭
        _wc_capped_slots = set(_world_idx[_wc_full:])

    # [2026-07 신설, 버그수정] 역할 순번(role_idx) 랜덤화 — 어느 팀은
    # 스트라이커가, 어느 팀은 센터백이 에이스일 수 있으므로 팀마다 0~10을
    # 섞어서 배정한다(포지션 자체의 스탯 계산(_gen_ai_stats)은 그대로 pos
    # 기준이라 "센터백인데 슈팅 위주"처럼 어긋나지 않는다 — target OVR만
    # 랜덤한 포지션에 높게 배정될 뿐).
    # [버그수정] 원래는 스타 슬롯 포함 11자리 전체에 0~10을 셔플해 배정하고
    # 그 중 스타 슬롯에 떨어진 값은 그냥 버렸다 — 그 결과 스타 슬롯이 하필
    # 낮은(막내급) 값을 가져가면, 비스타 포지션들이 반대로 에이스급(0~2)
    # role_idx를 받아버려 "스타 제외 나머지는 확실히 낮은 지점" 설계 의도가
    # 깨지는 경우가 있었다. 이제 스타 인원수(n_star)만큼의 상위 랭크(0~n_star-1,
    # 에이스 쪽)는 스타 슬롯 몫으로 아예 비워두고, 비스타 포지션은 그 아래
    # 구간(n_star~10)의 role_idx만 셔플해서 나눠 갖는다 — _target_ovr의
    # role_idx 해석(0=에이스…10=막내)과 스케일(role_idx/10.0)은 그대로다.
    n_star = len(star_kind_by_slot)
    # [2026-08 수정, 벤치 인원 확장] 이 role_idx(0~10) 셔플도 주전 11자리
    # 안에서만 이뤄진다 — _target_ovr의 role_mult 스케일(role_idx/10.0)이
    # "11자리 중 순번"을 전제로 튜닝돼 있어, 후보 7자리를 여기 섞으면 그
    # 스케일이 깨진다(후보는 아래에서 _bench_target_ovr로 별도 처리).
    non_star_positions = [i for i in range(TEAM_STARTER_COUNT) if i not in star_kind_by_slot]
    remaining_ranks = list(range(n_star, TEAM_STARTER_COUNT))
    random.shuffle(remaining_ranks)
    role_indices = dict(zip(non_star_positions, remaining_ranks))

    _star_cfg = STAR_COUNT_BY_GRADE.get(grade, {})
    # [2026-08 신설] GLOBAL_PRESTIGE_STAR_CFG로 스타 슬롯을 받는 B/C 등급
    # 간판팀은 STAR_COUNT_BY_GRADE에 없어 el_offset이 기본값(6,14)으로
    # 넓게 깎였다 — 이 나라들이 등록한 el_offset이 있으면 그걸 우선한다.
    _gp_cfg = GLOBAL_PRESTIGE_STAR_CFG.get(team.get("cname", ""), {})
    _el_offset = _star_cfg.get("el_offset") or _gp_cfg.get("el_offset", (6, 14))
    # [버그수정 2026-07] 이 88 하한은 "SS/S 1부는 절대 엘리트 미만 없음"이라는
    # 의도였는데 tier 구분이 없어 하위 부수까지 적용되던 것 — 1부에서만
    # 걸리도록 한정한다. 2부 이하의 스타 슬롯(있다면)은 tier_top 기준으로
    # 자연스럽게 낮게 계산된 값을 그대로 쓴다.
    # [2026-08 재수정, 신민용 확정 — 국가별 OVR 분포 실측: "브라질 override
    # 하한(84)을 줘도 이 88 하드플로어에 막혀 84~87대가 아예 안 나온다"]
    # 이 등급 공용 88 하한은 그대로 안전장치로 남기되, 그 나라에
    # COUNTRY_LEAGUE_OVR_OVERRIDE가 명시돼 있으면 그 나라의 override 하한을
    # 우선 쓴다 — override가 없는 S/SS 나라는 기존 88 그대로, override로
    # 국가별 하위권 수준을 세분화한 나라는 그 세분화된 하한이 실제로
    # 의미를 갖도록(그렇지 않으면 override 하한을 아무리 낮춰도 무용지물).
    # [2026-08 버그수정, 신민용 리포트: "KeyError: 0" — 빅5/브라질/대한민국
    # 등 일부 나라를 COUNTRY_LEAGUE_OVR_OVERRIDE에서 딕셔너리 형식({tier:
    # (lo,hi)})으로 바꾸면서, 여기서 튜플 인덱싱(_country_override[0])을
    # 그대로 가정하던 코드가 깨졌다 — 딕셔너리는 정수 0으로 인덱싱할 수
    # 없다. get_ovr_range()가 튜플/딕셔너리 두 형식을 이미 다 처리하므로
    # 그걸 거쳐서 하한을 꺼내도록 통일한다(로직 이원화 방지 — _tier_top_ovr/
    # _target_ovr도 이미 같은 이유로 get_ovr_range를 거친다).
    _country_override = COUNTRY_LEAGUE_OVR_OVERRIDE.get(team.get("cname", ""))
    if tier == 1 and _country_override:
        _elite_floor = get_ovr_range(grade, 1, team.get("cname", ""))[0]
    else:
        _elite_floor = ELITE_FLOOR_BY_GRADE.get(grade) if tier == 1 else None
    _quota_lo, _quota_hi = get_foreign_quota_range(team.get("cname", ""), continent, tier=tier)
    _quota = _quota_hi
    _foreign_count = 0
    # [2026-09 신설, 신민용 리포트(실제 생성 결과 첨부): "용병들이 로테로
    # 가고 대기로 가고 그러는 게 아니라, 용병은 어지간하면 주전에 속할
    # OVR을 가지고 있는 게 맞다 — 각 리그별로 OVR 기준점이 있으니"]
    # 59차에서 만든 FOREIGN_STAR_PREFERENCE(상위권 슬롯일수록 외국인
    # "확률"이 높아지는 배율)만으로는 부족했다 — 확률만 올렸지, 정작
    # 그 슬롯이 role_idx 뒤쪽(하위 주전)이나 벤치로 뽑히면 target OVR
    # 자체는 여전히 그 낮은 순번 기준으로 정해져서, "외국인인데 낮은
    # OVR"이 그대로 나왔다(실측 예시: 로테이션/대기/전력외 외국인이
    # 51~65 OVR). "이 리그의 주전 최저 기준선"을 role_idx=10(정규
    # 주전 중 가장 낮은 지점)의 _target_ovr로 미리 구해두고, 아래
    # 루프에서 어느 슬롯이든(주전 하위권이든 벤치든) 외국인으로 뽑히면
    # 그 슬롯의 target을 이 기준선 아래로는 절대 안 내려가게 한다 —
    # "외국인은 벤치에 있어도 그 팀 주전급 기량은 갖추고 있다(그런데도
    # 스쿼드 뎁스 경쟁에서 밀려 로테이션/대기일 수는 있다)"는 취지.
    _starter_floor = _target_ovr(grade, tier, team_strength, 10, continent_bonus,
                                  prestige_bonus, team.get("cname", ""))
    # [2026-09 신설] 이 팀 성인 선수의 절대 최저 OVR(_squad_ovr_hard_min
    # 주석 참고). 5대리그 1부만 값이 잡히고 그 외에는 None이라 기존 동작
    # 그대로다. 팀당 1회만 조회한다(슬롯 루프 안에서 부르면 26배 반복).
    _league_hard_min, _prestige_hard_min = _squad_ovr_hard_min(
        team.get("cname", ""), tier, team.get("tname", ""))
    # [2026-08 최적화] 선수 11명치 INSERT를 한 명씩 execute()하는 대신 모아뒀다가
    # 팀 끝에서 executemany() 한 번으로 묶는다. 매 execute() 호출마다 발생하는
    # 파이썬↔SQLite 오가는 고정비용(재시도 래퍼/락 진입 등 포함)을 11번 대신 1번만
    # 치르게 된다. 삽입되는 데이터·순서·트랜잭션 범위는 기존과 완전히 동일.
    _rows = []
    # [2026-09 신설, 신민용 확정: "젊은 애들도 현재 수치가 낮더라도
    # 한계 OVR가 높아야 한다"] 상위권(스타/에이스급) 슬롯이 어린
    # 외국인으로 뽑히면, 성장기(16~25세) 나이 스케일링 "전"의 성인
    # 기준 목표치를 peak_ovr로 미리 심어둔다 — ai_lifecycle._age_and_
    # progress는 그 선수가 30세 이상 노화기에 처음 들어갈 때 peak_ovr이
    # 이미 있으면(0이 아니면) 그 값을 그대로 전성기 기준점으로 쓰므로
    # (57차에서 만든 로직 그대로 재사용), 지금 당장 어려서 낮은 현재
    # OVR과 무관하게 "이 선수는 원래 이 정도까지 크는 재목"이라는 정보가
    # 나중에 노화 곡선에 반영된다. (idx, adult_target_ovr) 쌍만 모아두고
    # 실제 INSERT 후 id를 알아야 UPDATE할 수 있으므로 아래에서 매칭한다.
    _peak_seed_candidates = []

    # [2026-08 신설, 신민용 요청: "16살부터 바로 99를 찍는데 어릴 때는
    # 어느정도 성장을 하는 원칙이 있어야 할듯"] 나이를 target 계산보다
    # 먼저 뽑아서, 그 나이에 맞는 비율만큼만 target(= 이 슬롯의 "성인
    # 잠재치", 계산 방식은 그대로)을 실제로 반영한다 — ai_lifecycle.
    # _AI_PEAK_START(constants.AGE_OVR_FRACTION_MATURE_AGE-1=25로 맞춤,
    # 아래 참고)가 이어받아 그 나이까지 매 시즌 실제로 스탯을 끌어올린다.
    # [2026-08 재설계] _AGE_MATURE(성인 취급 기준 나이)를 constants.
    # AGE_OVR_FRACTION_MATURE_AGE(26, 나이별 성장곡선 표가 100%에 도달하는
    # 나이)와 통일 — 예전엔 22로 따로 하드코딩돼 있어 표(25세=98%)와
    # 어긋났었다.
    _AGE_MATURE = AGE_OVR_FRACTION_MATURE_AGE
    # [2026-10 신설, _BENCH_FOREIGN_CAP_COUNTRIES 정의부 주석 참고] 외국인 벤치 상한.
    # 값은 주전 11자리가 다 만들어진 뒤(첫 벤치 슬롯에서) _rows[:11]로 한 번 구한다 —
    # 슬롯은 0번부터 순서대로 처리되고 슬롯마다 _rows에 정확히 한 행씩 들어간다.
    # 성인 주전이 없으면 None(상한 없음).
    _bench_cap_on = (tier == 1 and team.get("cname", "") in _BENCH_FOREIGN_CAP_COUNTRIES)
    _bench_cap = None
    _bench_cap_ready = False
    # [2026-10 신설, constants.SEED_AGE_EQUILIBRIUM 정의부 주석 참고] 시작 나이를
    # 부수·1부 리그 강도 구간별 평형 분포에서 뽑는다. 구간은 팀당 한 번만 정한다
    # (난수 소비 없음). 스위치가 꺼져 있으면 None → 아래에서 기존 triangular 그대로.
    _seed_age_bucket = None
    _youth_team = _YOUTH_GEN_AFF is not None and team.get("tid") in _YOUTH_GEN_AFF   # [2026-10 유스 시스템]
    _youth_over = 0
    if _C_seed_age.SEED_AGE_EQUILIBRIUM:
        _seed_age_bucket = seed_age_eq_bucket(
            tier, get_ovr_range(grade, 1, team.get("cname", ""))[0] if tier == 1 else 0)
    for idx, pos in enumerate(_wsf_positions if _wsf_positions is not None
                              else _build_squad_positions(grade, tier)):
        if _bench_cap_on and not _bench_cap_ready and idx >= TEAM_STARTER_COUNT:
            # r[18]=ovr, r[19]=age (INSERT 튜플 순서 그대로)
            _adult_st = [r[18] for r in _rows[:TEAM_STARTER_COUNT] if r[19] >= _AGE_MATURE]
            _bench_cap = min(_adult_st) if _adult_st else None
            _bench_cap_ready = True
        # [AI 생애] 초기 나이: 17~34 삼각분포(25 봉우리). 시즌마다 +1 되며
        # 성장/노화(ai_lifecycle.py) — target 스케일링에 쓰기 위해 여기서
        # (예전엔 루프 맨 끝에서) 미리 뽑는다.
        # [2026-09 신설, 신민용 리포트: "AI가 16세를 생성하자마자 1군으로
        # 등록하고 실제 경기/은퇴 사이클에 바로 넣는 구조라 비현실적이다 —
        # 유저 선수 생성 나이(PLAYER_START_AGE=16, 유저가 직접 고르는
        # 값)와는 분리해서, AI 월드 생성 쪽만 하한을 17세로 올려야 한다"]
        # 하한만 16→17로 올리고 봉우리(25)·상한(34)은 그대로 유지.
        if _seed_age_bucket is not None:
            age = roll_seed_age(_seed_age_bucket)
        else:
            age = int(round(random.triangular(17, 34, 25)))
        # [2026-10 유스 시스템] 산하팀: 24세+는 팀당 YOUTH_OVERAGE_MAX명까지, 나머지는 17~23세로 다시 뽑는다.
        if _youth_team:
            age, _yo = _youth_seed_age(age, _youth_over)
            _youth_over += 1 if _yo else 0
        # [2026-09 제거] AI 선수 실명 배정 폐지 — 위 주석 참고. 화면 표시는
        # 항상 ai_player_code(id)/커스텀 이름이므로 빈 문자열로 둔다.
        name = ""
        # [2026-09 재배치, 신민용 리포트: "용병은 어지간하면 주전에 속할
        # OVR을 가지고 있는 게 맞다"] 국적을 target OVR 계산보다 먼저
        # 정한다 — 외국인이면 아래에서 target을 _starter_floor 밑으로는
        # 안 내려가게 해야 하므로, "이 슬롯이 외국인인지"를 먼저 알아야
        # 한다(예전엔 stats/ovr을 다 만든 뒤에야 국적을 정해서, 하위
        # 주전·벤치로 뽑힌 외국인의 낮은 target을 바로잡을 방법이 없었다).
        if idx >= TEAM_STARTER_COUNT:
            _rank_frac = 1.0
        elif idx in star_kind_by_slot:
            _rank_frac = 0.0
        else:
            _rank_frac = role_indices[idx] / 10.0
        # [2026-09 신설, database._nat_ceiling_penalty 정의부 주석 참고] 이
        # 슬롯이 결국 도달할 "성인 기준" 목표 OVR의 하한 추정치를 국적
        # 추첨에 같이 넘긴다 — 그 나라 등급의 브레이크아웃 기준선을
        # 넘기는 국적은 이 슬롯 후보에서 빠진다. 추정치는 반드시 실제
        # target의 하한이어야 한다(과하게 잡으면 멀쩡한 국적까지 배제됨):
        #   - 스타 슬롯: _star_target_ovr가 random.uniform을 쓰므로 여기서
        #     미리 부를 수 없다(난수 순서가 어긋남) — 그 식에서 난수/감쇠가
        #     최대로 깎인 경우(uniform=상한, team_strength 감쇠 포함)를
        #     그대로 계산해 하한으로 쓴다.
        #   - 그 외: _target_ovr/_bench_target_ovr는 난수를 쓰지 않는
        #     순수 함수라 실제 값을 그대로 쓴다.
        # 기준선(최저 70)보다 낮은 슬롯 — 즉 세계 팀의 절대다수 — 은 어떤
        # 나라도 걸러지지 않아 기존 동작과 완전히 동일하다.
        if idx in star_kind_by_slot:
            _pen = (1.0 - team_strength) * STAR_STRENGTH_PENALTY_MAX_BY_GRADE.get(
                star_rule_grade(grade), STAR_STRENGTH_PENALTY_MAX)   # [2026-10 ①]
            _slot_ovr = (tier_top - (4 if star_kind_by_slot[idx] == "worldclass"
                                      else _el_offset[1]) - _pen + _star_prestige_bonus)
            if _elite_floor is not None:
                _slot_ovr = max(_slot_ovr, _elite_floor)
        elif idx >= TEAM_STARTER_COUNT:
            _slot_ovr = _bench_target_ovr(grade, tier, team_strength,
                                           idx - TEAM_STARTER_COUNT, continent_bonus,
                                           prestige_bonus, team.get("cname", ""))
        else:
            _slot_ovr = _target_ovr(grade, tier, team_strength, role_indices[idx],
                                     continent_bonus, prestige_bonus, team.get("cname", ""))
            if _elite_floor is not None and tier == 1:
                _slot_ovr = max(_slot_ovr, _elite_floor)
        # 이 필터는 "외국인으로 뽑힐 때" 후보를 좁히는 용도뿐인데, 외국인
        # 슬롯은 아래에서 target이 _starter_floor(이 리그 주전 최저선)
        # 밑으로 안 내려가게 보정된다 — 그러니 외국인 기준 하한은
        # _starter_floor다(벤치 슬롯이 특히 여기 걸린다).
        _slot_ovr = max(_slot_ovr, _starter_floor)
        nationality, _foreign_count = _pick_nationality(
            team.get("cname", ""), continent, grade, pos,
            idx in star_kind_by_slot, _foreign_count, _quota, rank_frac=_rank_frac,
            slot_ovr=_slot_ovr)
        _is_foreign_slot = nationality != team.get("cname", "")
        if idx >= TEAM_STARTER_COUNT:
            # [2026-08 신설, 벤치 인원 확장] 후보(벤치) 자리 — 스타 슬롯
            # 대상이 아니고, elite_floor(SS/S 1부 "전원 스타" 방어선)도
            # 적용하지 않는다(벤치는 그 방어선보다 확실히 아래여야 함).
            target = _bench_target_ovr(grade, tier, team_strength, idx - TEAM_STARTER_COUNT,
                                       continent_bonus, prestige_bonus, team.get("cname", ""))
        elif idx in star_kind_by_slot:
            # [2026-08 신설] 등급별 감쇠 오버라이드(현재 SS만) — 없으면
            # STAR_STRENGTH_PENALTY_MAX(전역값) 그대로 사용.
            _penalty_max = STAR_STRENGTH_PENALTY_MAX_BY_GRADE.get(star_rule_grade(grade),
                                                                  STAR_STRENGTH_PENALTY_MAX)   # [2026-10 ①]
            target = _star_target_ovr(tier_top, star_kind_by_slot[idx], _el_offset, _star_prestige_bonus,
                                      team_strength, penalty_max=_penalty_max)
            if _elite_floor is not None:
                # [2026-07 버그 수정] 엘리트 오프셋의 랜덤 폭(uniform 상한) 때문에
                # 국가보정이 낮은 S급 나라(예: 대륙보정 0인 브라질)에서 드물게
                # 87대까지 내려가 "SS/S는 절대 엘리트 미만 없음" 원칙이 깨질 수
                # 있었다 — 스타 슬롯에도 동일한 바닥을 걸어 항상 88 이상 보장.
                target = max(target, _elite_floor)
            # [2026-11 월드클래스 인원] 명문 몫 밖 자리 + 시작 시점 23세 이하 월드클래스 자리 일부는 상한을 둔다.
            if star_kind_by_slot[idx] == "worldclass" and (
                    idx in _wc_capped_slots
                    or (SEED_YOUNG_WC_KEEP < 1.0 and WC_SLOTS_BY_PRESTIGE is not None
                        and star_rule_grade(grade) in ("SS", "S") and tier in (1, 2)
                        and age <= SEED_YOUNG_WC_AGE and random.random() >= SEED_YOUNG_WC_KEEP)):
                _wc_capped_slots.add(idx)
                target = min(target, WC_CAPPED_OVR)
        else:
            target = _target_ovr(grade, tier, team_strength, role_indices[idx], continent_bonus,
                                 prestige_bonus, team.get("cname", ""))
            # [방어적 안전장치] SS/S 1부는 el_fill_rest=True라 이 분기(baseline)를
            # 정상적으로는 타지 않지만(전원 스타 배정), 혹시라도 남는 자리가
            # 생기면 "월클+엘리트로만 구성"이 깨지지 않도록 바닥을 걸어둔다.
            if _elite_floor is not None and tier == 1:
                target = max(target, _elite_floor)
        # [2026-09 신설, 신민용 리포트: "용병은 어지간하면 주전에 속할
        # OVR을 가지고 있는 게 맞다"] 위 _starter_floor 정의부 주석
        # 참고 — 외국인 슬롯이면(주전 하위권이든 벤치든) target이 이
        # 리그의 "주전 최저 기준선" 밑으로는 절대 안 내려가게 한다.
        # 나이 스케일링 "전"(성인 기준 target) 단계에서 걸어야, 어린
        # 외국인도 age별로 정상적으로 스케일되면서 동시에(peak_ovr
        # 프리셋용 _adult_target_ovr에도) 이 기준선이 반영된다.
        if _is_foreign_slot:
            target = max(target, _starter_floor)
        # [2026-08 재설계, 신민용 확정(GPT 협업)] 예전엔 "16세 86~93%→
        # 22세 100%" 선형보간(_AGE_MATURE=22)이었는데, 이제 constants.
        # AGE_OVR_FRACTION(나이별 명시적 표, 16세70%~25세98%, 26세부터
        # 100%)로 교체 — ai_lifecycle.py의 신인 생성(_retire_and_replace/
        # _rebalance_squad_sizes)도 같은 함수를 써서 두 경로가 항상
        # 일치한다(roll_age_ovr_fraction 참고). 1% 확률로 조숙형 표를
        # 써서 "16살인데 이미 주목받는 괴물"급 유망주도 드물게 나온다.
        # [2026-09 신설] peak_ovr 프리셋용 — 나이 스케일링 적용 "전"의
        # 성인 기준 목표치를 남겨둔다(아래에서 자격 판정 후에만 사용).
        _adult_target_ovr = target
        # [2026-09 신설] 이 선수에게 실제로 적용된 나이 비율 — 절대 최저선
        # (_squad_hard_min)을 같은 비율로 깎아서 쓴다. 성인(26세↑)은 1.0이라
        # 하한이 그대로 걸리고, 성장기는 "아직 다 크지 않은 유망주"라는 기존
        # 설계대로 그만큼 낮은 하한을 갖는다(예: 하한 92 × 25세 0.98 = 90.2).
        # 예전처럼 age >= _AGE_MATURE로 잘라내면 22~25세가 통째로 하한
        # 바깥에 남는다(실측: 파리 생제르맹·바이에른의 86이 정확히 이 구간).
        _age_frac = roll_age_ovr_fraction(age)
        target = target * _age_frac
        # [2026-08 신설, 신민용 리포트: "OVR81따리가 레알 마드리드나
        # 바르셀로나에 있을 수 있냐"] 위 나이별 성장곡선은 일반 팀
        # 기준으로 설계된 것이라, 이걸 그대로 진짜 명문팀(레알/바르사급,
        # prestige_level>=2)에도 적용하면 "그 팀 소속인데 성인 기준으로도
        # 한참 못 미치는" 비현실적 조합이 나온다 — 명문팀일수록 유스도
        # 이미 어느 정도 검증된 재원이라는 현실을 반영해, 그 팀/등급/
        # 부수의 기본 하한(get_ovr_range) 대비 일정 폭 이상은 못 내려가게
        # 바닥을 걸어준다(prestige_level 3=레알/바르사급은 -6, 2는 -10).
        #
        # [2026-08 확장, 신민용 리포트: "OVR 62짜리 16세가 크리스탈 팰리스
        # (프리미어리그 1부) 소속으로 들어가 있다 — 이런 애들은 하부리그나
        # 본인 수준에 맞는 팀에 있어야지 왜 1부 팀에 처박혀 있냐"] 위
        # 바닥이 prestige_level>=2(레알/바르사급 초명문)에만 걸려 있어서,
        # 그 외 절대다수(크리스탈 팰리스 같은 평범한 1부 팀 포함 — prestige
        # _level 0/1)는 나이 스케일링에 아무 하한도 없었다. 그 결과 잉글랜드
        # 1부 정상 하한이 88(COUNTRY_LEAGUE_OVR_OVERRIDE)인데도, 16세
        # 확률(AGE_OVR_FRACTION ≈70%)이 곱해지면 60대까지 떨어져 "1부
        # 팀인데 하부리그 선수보다 못한 애"가 나왔다. prestige_level이
        # 낮을수록(진짜 명문급 검증된 유스가 아니므로) 폭을 더 넉넉히
        # 열어주되(레벨1은 -12, 레벨0=나머지 전부는 -14), 어떤 팀도
        # "그 리그 최하한보다 10점 넘게 낮은 선수가 정규 스쿼드에 있다"는
        # 일은 없게 한다 — 그런 선수는 애초에 이 팀(이 리그)이 아니라
        # 하부리그·본인 나라의 다른 리그에 있어야 한다는 원칙을 하한으로
        # 근사한다(팀 배정 자체를 나이/OVR로 재설계하는 건 훨씬 큰 작업
        # 이라, 우선 "이 팀에 있는 한 이 정도는 돼야 한다"는 하한으로
        # 막는다).
        if age < AGE_OVR_FRACTION_MATURE_AGE:
            # [2026-09 신설, 신민용 확정 — 사우디 빅4 재조정] 아래 일반
            # 하한(country override의 lo 기반)은 "비간판팀도 어느 정도는
            # 보장"하는 용도라, 사우디처럼 lo를 크게 낮춰 비간판팀을
            # 억제하면 같은 나라 간판팀(빅4)의 어린 스타 슬롯 선수까지
            # 덩달아 lo 근처까지 추락한다(실측 확인: 알 힐랄 18세 스타
            # 슬롯이 69까지 떨어져 팀 평균을 8점 가까이 깎았다) — country
            # 하한 하나로 "비간판 억제"와 "간판 보호"를 동시에 만족시킬
            # 수 없는 구조적 충돌이다. GLOBAL_PRESTIGE_STAR_CFG에 등록된
            # 나라의 '이번 슬롯이 실제로 그 표 기준을 만족한 스타 슬롯'
            # 이라면, country lo 대신 이 팀의 실제 목표 상한(tier_top +
            # 이번에 적용된 prestige_bonus)에서 소폭만 뺀 값을 하한으로
            # 쓴다 — 등록 안 된 나라·비스타 슬롯·min_level 미달 팀은 이
            # 분기 자체를 안 타 기존 동작과 100% 동일하다(이집트/모로코
            # 등 이미 확정된 나라의 실측치에 영향 없음).
            _gp_here = GLOBAL_PRESTIGE_STAR_CFG.get(team.get("cname", ""))
            # [주의] decoupled_young_floor 키가 명시된 나라만 이 분기를
            # 탄다 — 이집트/모로코/남아공/튀니지/캐나다는 이 키가 없어
            # (gp.get(...)이 False로 폴백) 아래 else의 기존 country-lo
            # 기반 로직을 100% 그대로 타므로, 그 나라들의 이미 확정된
            # 실측치는 전혀 안 바뀐다 — 사우디만 새로 이 키를 True로 켰다.
            _is_gp_star_here = (idx in star_kind_by_slot and _gp_here
                                 and _gp_here.get("decoupled_young_floor")
                                 and _plevel >= _gp_here.get("min_level", 2))
            if _is_gp_star_here:
                # [2026-09 재조정] 이 하락폭(_yg)은 extra_bonus=18 시절에
                # 맞춰진 값이다 — 그때는 tier_top+bonus가 97~99라 8점을
                # 빼도 89~91이라 문제가 없었다. extra_bonus를 18→7로
                # 낮추면서 같은 8점을 빼면 어린 스타 슬롯이 성인 목표보다
                # 6점 아래(80)로 주저앉아 팀 평균을 4~5점 끌어내린다
                # (실측: 빅4 주전11평균이 84~86 목표 대비 80.0~82.5).
                # 폭 자체를 cfg에서 나라별로 지정할 수 있게 하고, 사우디는
                # young_gap을 좁게 준다 — 표에 없는 나라는 기존 값 그대로.
                _yg = (_gp_here.get("young_gap") or {3: 6, 2: 8, 1: 10}).get(_plevel, 12)
                target = max(target, tier_top + _star_prestige_bonus - _yg)
                stats = _gen_ai_stats(pos, target)
                ovr = calc_ovr(pos, stats)
                # [2026-09 신설] 리그/명문등급 절대 최저 OVR 보장 —
                # _squad_ovr_hard_min 주석 참고. 이 분기(스타 슬롯)는
                # 아래 일반 분기의 _abs_rng 보정을 continue로 건너뛰므로
                # 여기에도 같이 걸어야 한다(SS/S 1부는 주전 전원이 이
                # 분기를 탄다).
                if _league_hard_min is not None:
                    stats, ovr = _lift_stats_to_ovr(
                        pos, stats, ovr,
                        max(_league_hard_min,
                            (_prestige_hard_min or 0) * _age_frac))
                _scap = _seed_star_ovr_cap(idx, star_kind_by_slot, _wc_capped_slots)
                if _scap is not None and ovr > _scap:
                    stats, ovr = _lower_stats_to_ovr(pos, stats, ovr, _scap)
                sub_role = random.choice(SUB_ROLES.get(pos, ["기본"]))
                # [2026-09 신설] roll_potential_ovr 정의부 주석 참고 — 이
                # 분기는 항상 star_kind_by_slot[idx]가 정의된 스타 슬롯이다.
                # [2026-09 버그수정, 헤드리스 스모크테스트로 발견: "생성
                # 직후인데 벌써 potential_ovr보다 ovr이 높은 선수가
                # 23만+명"] potential_ovr은 target_ovr(기존 곡선)과 완전히
                # 독립적으로 굴리므로, 우연히 potential보다 이미 높은 ovr로
                # 태어날 수 있다(특히 이 분기처럼 ovr 자체가 높게 잡히는
                # 스타 슬롯에서 흔함) — "잠재력이 지금 실력보다 낮다"는
                # 모순이므로, 최소한 지금 ovr만큼은 항상 보장한다.
                # [2026-09 신설, 신민용 리포트 23번: "S급 리그 1부 평균
                # OVR가 진행될수록 88대까지 내려간다"] 헤드리스 6시즌
                # 실측으로 잡은 원인 중 하나 — 이 슬롯의 성인 기준 목표
                # (_adult_target_ovr)보다 potential_ovr이 낮게 뽑히면,
                # 그 선수는 "설계상 도달해야 할 수준"에조차 영원히 못
                # 간다. 스타가 아닌 슬롯(벤치 7자리 + 비스타 주전)은
                # roll_potential_ovr(kind=None)이 team_cap-randint(12,25)
                # 라, 레알(team_cap 99) 유스는 74~87이 뽑히고 max(ovr,...)
                # 로 결국 "태어난 OVR 그대로"에 고정된다 — 즉 명문팀
                # 유스 파이프라인이 통째로 죽어 있었다(실측: 빅5 1부
                # 18~22세 평균 OVR 87, 평균 잠재 89로 2점 차 — 사실상
                # 성장 여지 없음). 세계 생성 당시의 스타(96~99)가 은퇴한
                # 자리를 90짜리가 영구히 채우니 96+ 인구가 168명 → 69명
                # 으로 무너진다. 적어도 자기 설계 목표까지는 클 수 있게
                # 바닥을 걸어준다 — 성인(26세 이상)은 _adult_target_ovr이
                # 곧 지금 target이라 기존과 사실상 동일하다.
                # [2026-12-22 버그수정, 신민용 승인] 목표가 100을 넘는 최상위 스타 슬롯에서 잠재력 101~102가 나오던 것을
                # 100까지로 막는다(정상적인 100은 허용). 현재 OVR·난수 순서는 그대로 — 아래 두 번째 생성 분기도 같다.
                potential_ovr = max(ovr, min(100, int(round(_adult_target_ovr))),
                                    roll_potential_ovr(_team_growth_cap, "elite" if idx in _wc_capped_slots else star_kind_by_slot[idx]))
                # [2026-09 재배치] nationality는 이제 루프 맨 위에서 이미
                # 정해져 있다(_is_foreign_slot 정의부 주석 참고) — 여기서
                # 다시 뽑으면 같은 슬롯에 난수를 두 번 소비하고 결과가
                # 어긋날 수 있어 그대로 재사용한다.
                _rows.append((team["tid"],name,pos,
                     stats["stamina"],stats["speed"],stats["jump"],stats["strength"],
                     stats["shooting"],stats["passing"],stats["dribbling"],
                     stats["tackling"],stats["heading"],stats["positioning"],
                     stats["setpiece"],stats["mental"],stats["confidence"],
                     stats["leadership"],stats["concentration"],ovr,age,sub_role,nationality,
                     potential_ovr))
                continue
            _young_rng = get_ovr_range(grade, tier, team.get("cname", ""))
            if _young_rng:
                # [2026-08 재설계, 신민용 확정(GPT 협업) — "능력이 안 맞는
                # 유스를 억지로 1군 수준까지 끌어올리는 게 아니라, 원래
                # 그 정도인 채로 후보로 존재해야 한다. 다만 그 폭 자체가
                # 너무 넓으면 안 된다"] prestige_level(명문 등급)과 리그
                # 자체 등급(S~A/B~C/D~E/F)을 독립된 두 축으로 두고, 각각
                # 1단계씩 내려갈 때마다 허용폭을 1점씩만 넓히는 촘촘한
                # 표로 교체 — 예전(레벨 매핑 {6,10,12,14})은 최대 8점까지
                # 벌어져 있었는데, 이제 S~A 리그 기준 Lv3=-1~Lv0=-4, 리그
                # 등급이 내려갈 때마다(B~C/D~E/F) 추가로 -1씩만 더해
                # 최악의 경우(Lv0+F)도 -7로 묶인다. 산하팀(리저브/B팀)
                # 보유 여부는 여기 섞지 않는다 — "Prestige라서 좁다"와
                # "산하팀이 있어서 좁다"를 같은 자격으로 취급하면 원인이
                # 뒤섞이므로, 산하팀은 나중에 별도의 유스 공급/승격
                # 시스템에서 다룬다(이 하한은 "신규 생성 시 하한"일 뿐,
                # 이미 존재하는 선수를 승격/강등 때 재조정하는 데는
                # 쓰지 않는다 — 그건 여기서 손대는 부분이 아니다).
                _prestige_base = {3: 1, 2: 2, 1: 3}.get(_plevel, 4)
                _grade_adj = {"SS": 0, "S": 0, "A": 0, "B": 1, "C": 1,
                             "D": 2, "E": 2, "F": 3}.get(grade, 2)
                _young_floor_off = _prestige_base + _grade_adj
                target = max(target, _young_rng[0] - _young_floor_off)
        stats = _gen_ai_stats(pos, target)
        ovr = calc_ovr(pos, stats)
        # [2026-08 버그수정, 신민용 리포트: "새 게임으로 확인해도 여전히
        # 84 밑으로 새는 선수가 있다"] _target_ovr가 목표치는 하한 이상으로
        # 잘 잡아도, _gen_ai_stats가 그 목표 주변에 가우시안 노이즈(표준편차
        # 3~4)를 섞어 실제 스탯을 생성하다 보니, calc_ovr로 재계산한 최종
        # OVR이 우연히 목표보다 몇 점 낮게 나올 수 있었다(실측: 목표 84인데
        # 실제 78까지 하락). 최종 OVR이 그 등급/티어/나라의 절대 하한보다
        # 낮으면, 부족한 만큼 전체 스탯에 균등하게 더해 다시 맞춘다 — 스탯
        # 간 상대적 개성(강점/약점 분포)은 그대로 유지하면서 최종 OVR만
        # 하한 이상으로 끌어올린다(rescale_team_to_target_ovr과 동일 원리).
        # [2026-08 수정, 위 성장기 스케일링과 함께] 이 등급/티어 절대
        # 하한(_abs_rng[0]) 미달 시 끌어올리는 안전장치는 "성인" 선수에만
        # 적용한다 — 성장기(16~21세) 선수가 팀의 정규 하한보다 낮은 건
        # 이제 버그가 아니라 의도된 설계(아직 다 크지 않은 유망주)이므로,
        # 여기서 다시 끌어올려버리면 위 스케일링이 통째로 무효화된다.
        _abs_rng = get_ovr_range(grade, tier, team.get("cname", ""))
        if age >= _AGE_MATURE and _abs_rng and ovr < _abs_rng[0]:
            _deficit = _abs_rng[0] - ovr
            for _s in ALL_STATS:
                stats[_s] = min(99, max(1, int(round(stats[_s] + _deficit))))
            ovr = calc_ovr(pos, stats)
        # [2026-09 신설] 위 보정은 "리그 평균"에 대응하는 lo를 하한으로 쓰는데,
        # 실측하면 그 값에 도달하지 못하는 경우가 많다(전 스탯에 같은 값을
        # 한 번만 더하는 방식이라 calc_ovr의 포지션 가중합·99 상한에 막힌다 —
        # 잉글랜드 lo 92인데 성인 최저 87). 신민용이 지정한 절대 최저선은
        # 수렴 루프(_lift_stats_to_ovr)로 확실히 보장한다.
        if _league_hard_min is not None:
            stats, ovr = _lift_stats_to_ovr(
                pos, stats, ovr,
                max(_league_hard_min, (_prestige_hard_min or 0) * _age_frac))
        _scap = _seed_star_ovr_cap(idx, star_kind_by_slot, _wc_capped_slots)
        if _scap is not None and ovr > _scap:
            stats, ovr = _lower_stats_to_ovr(pos, stats, ovr, _scap)
        # [2026-10 신설, 신민용 확정 — A안] 빅5 1부 외국인 벤치: 최종 OVR을 그 팀 성인 주전
        # 최저 이하로. 성인(26세+)은 피크기라 잠재력을 향해 크지 않으므로, 잠재력 계산에
        # 쓰이는 성인 목표(_adult_target_ovr)에도 같은 상한을 건다(26세 미만은 성장 여지가
        # 있어 잠재력은 그대로). 난수를 쓰지 않고, 개인 잠재력 추첨(roll_potential_ovr)은
        # 그대로 둔다.
        if (_bench_cap is not None and idx >= TEAM_STARTER_COUNT and _is_foreign_slot):
            stats, ovr = _lower_stats_to_ovr(pos, stats, ovr, _bench_cap)
            if age >= _AGE_MATURE:
                _adult_target_ovr = min(_adult_target_ovr, _bench_cap)
        # [세부역할 2026-07] 포지션에 맞는 SUB_ROLES 중 하나를 무작위 배정.
        sub_role = random.choice(SUB_ROLES.get(pos, ["기본"]))
        # [2026-09 신설] roll_potential_ovr 정의부 주석 참고 — 스타 슬롯이면
        # 그 kind, 아니면(벤치 포함) None(일반, 와일드카드 확률 포함).
        # [2026-09 버그수정] 위 (idx in star_kind_by_slot) 분기와 동일한
        # 이유로 max(ovr, ...) 클램프 — "잠재력이 지금 실력보다 낮다"는
        # 모순을 막는다(어린 선수는 나이 스케일링으로 ovr이 이미 낮아서
        # 이 클램프가 거의 안 걸린다 — 주로 성인 선수에서만 의미 있음).
        # [2026-09] 위 스타 슬롯 분기와 동일 — _adult_target_ovr 바닥.
        potential_ovr = max(ovr, min(100, int(round(_adult_target_ovr))),
                            roll_potential_ovr(_team_growth_cap, "elite" if idx in _wc_capped_slots else star_kind_by_slot.get(idx)))
        # [2026-09 재배치] nationality는 루프 맨 위에서 이미 정해져 있다
        # (_is_foreign_slot 정의부 주석 참고) — 그대로 재사용.
        _rows.append((team["tid"],name,pos,
             stats["stamina"],stats["speed"],stats["jump"],stats["strength"],
             stats["shooting"],stats["passing"],stats["dribbling"],
             stats["tackling"],stats["heading"],stats["positioning"],
             stats["setpiece"],stats["mental"],stats["confidence"],
             stats["leadership"],stats["concentration"],ovr,age,sub_role,nationality,
             potential_ovr))

        # [2026-09 신설] 위 _peak_seed_candidates 정의부 주석 참고 —
        # 상위권(스타 또는 비스타 상위 랭크, role_indices[idx]<=4) 슬롯이
        # 어리고(성장기) 외국인이면 peak_ovr 프리셋 대상.
        _is_top_rank = (idx in star_kind_by_slot
                        or (idx < TEAM_STARTER_COUNT and role_indices.get(idx, 99) <= 4))
        if (_is_top_rank and age < _AGE_MATURE
                and nationality != team.get("cname", "")):
            _peak_seed_candidates.append((len(_rows) - 1, round(_adult_target_ovr)))


    # [2026-08 신설, 외국인 보유 범위표 하한 보장] 확률 기반 배정만으로는
    # 상한(quota_hi)은 정확히 지켜지지만 하한(quota_lo)은 못 미칠 수 있다
    # (특히 잉글랜드처럼 하한이 높은 나라). 벤치(후보) 자리부터 우선해서
    # 자국 선수 일부를 외국인으로 바꿔 하한을 맞춘다 — 팀 생성 시점 1회만
    # 적용, 이후 이적/은퇴교체는 자연스러운 변동을 그대로 둔다.
    _foreign_count = _topup_foreign_floor(
        _rows, star_kind_by_slot, team.get("cname", ""), continent,
        _quota_lo, _foreign_count, starter_floor=_starter_floor, grade=grade,
        bench_cap=_bench_cap)

    # [2026-10 신설, 신민용 리포트: "K1 최고 OVR이 81~82여야 하는데 시작할 때 84까지 나온다"]
    # 목표 OVR은 리그 범위 상한(K1 81) 근처에서 멈추지만, _gen_ai_stats가 목표보다 평균 +1.5
    # (19%는 +3 이상, 최대 +6) 높은 OVR을 만들어서 상한을 그대로 넘겼다(목표 85 이하 구간 공통 —
    # 95 이상은 스탯 99 상한 때문에 편차가 거의 없음). 시즌 중 성장은 그 팀 성장 상한(team_cap
    # = compute_ai_growth_cap, K1=82)에서 멈추는데 생성만 그 상한을 안 지켰던 것 — 새 월드
    # 기준 전 세계 약 8,500명(3%)이 시작부터 성장 상한 위에 있었다(아시아·북중미·아프리카
    # ·오세아니아 리그가 대부분 — 이 대륙들은 대륙 보정이 음수라 성장 상한이 범위 상한과 거의
    # 같다). 생성 마지막 단계에서 그 팀 성장 상한을 넘는 선수만 전 스탯을 같은 폭으로 깎아
    # 상한까지 내린다(스탯 개성 유지, 난수 미사용 — 이후 생성 순서는 그대로).
    # 잠재력(potential_ovr)은 건드리지 않는다(실제 성장 목표가 min(team_cap, potential)이라
    # 이 팀에 있는 동안엔 어차피 상한에 막힌다). SEED_OVR_WITHIN_GROWTH_CAP=False면 예전과 동일.
    if SEED_OVR_WITHIN_GROWTH_CAP and _team_growth_cap is not None:
        for _ri, _r in enumerate(_rows):
            if _r[18] > _team_growth_cap:
                _r = list(_r)
                _st = {s: _r[3 + si] for si, s in enumerate(ALL_STATS)}
                _st, _r[18] = _lower_stats_to_ovr(_r[2], _st, _r[18], _team_growth_cap)
                for si, s in enumerate(ALL_STATS):
                    _r[3 + si] = _st[s]
                _rows[_ri] = tuple(_r)

    # [2026-10 신설, 신민용 확정] 국적별 최상위 OVR 완화 — NAT_TOP_OVR_SOFT_CAP 정의부 참고.
    if NAT_TOP_OVR_SOFT_CAP:
        for _ri, _r in enumerate(_rows):
            _cfg = NAT_TOP_OVR_SOFT_CAP.get(_r[21])
            if not _cfg or (_r[18] <= _cfg["cap"] and _r[22] <= _cfg["cap"]):
                continue
            # 전역 random을 쓰지 않는다 — 이 선수의 스탯·팀으로 시드를 만든 지역 난수라
            # 다른 선수·팀의 생성 결과는 이 규칙이 켜져 있든 꺼져 있든 완전히 같다.
            _lr = random.Random(hash((team["tid"], _ri) + tuple(_r[3:18])))
            _r = list(_r)
            if _r[18] > _cfg["cap"] and _lr.random() >= _cfg["keep_prob"]:
                _new = _lr.randint(_cfg["floor"], _cfg["cap"])
                _st = {s: _r[3 + si] for si, s in enumerate(ALL_STATS)}
                _st, _r[18] = _lower_stats_to_ovr(_r[2], _st, _r[18], _new)
                for si, s in enumerate(ALL_STATS):
                    _r[3 + si] = _st[s]
                _r[22] = min(_r[22], _cfg["cap"])     # 내린 선수가 다시 95+로 자라지 않게
            elif _r[18] <= _cfg["cap"] and _r[22] > _cfg["cap"] and _lr.random() >= _cfg["keep_prob"]:
                # 지금은 94 이하지만 잠재력이 95+인 선수(주로 유망주)도 같은 비율로만 남긴다.
                _r[22] = max(_r[18], _lr.randint(_cfg["floor"], _cfg["cap"]))
            _rows[_ri] = tuple(_r)

    # [2026-09 신설, 위 true_nationality 컬럼 주석 참고] 월드시드 시점에
    # 정해진 국적(_topup_foreign_floor까지 전부 반영된 최종값)을 그대로
    # true_nationality에도 복사해 넣는다 — 이 시점 이후로 nationality가
    # 클럽 쿼터 때문에 바뀌어도 true_nationality는 절대 안 바뀐다.
    # [2026-09 신설] salary를 여기서 한 번에 붙인다 — _rows.append 분기가
    # 여러 곳이라 각 분기를 고치는 대신 INSERT 직전 한 지점에서만 계산한다.
    # r[18]=ovr (팀id,이름,포지션 + 스탯 14개 다음). grade/tier/cname/tname/
    # _plevel은 이 함수가 팀 하나를 처리하는 동안 전부 고정이다.
    _sal_year = get_game_start_year()
    _rows_ins = [r[:22] + (r[21],) + r[22:] +
                 (_seed_salary(grade, tier, r[18], team.get("cname", ""),
                               team.get("tname", ""), _plevel, _sal_year),)
                 for r in _rows]
    c.executemany("""INSERT INTO ai_players
        (team_id,name,position,stamina,speed,jump,strength,shooting,passing,
         dribbling,tackling,heading,positioning,setpiece,
         mental,confidence,leadership,concentration,ovr,age,sub_role,nationality,
         true_nationality,potential_ovr,salary,creation_source)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'seed')""", _rows_ins)
    # [2026-09 버그수정, 신민용 리포트: "첫 입단인데 계약년도만 뜨고
    # 계약기간이 안 뜬다 — 84억(계약년도:2000) 말고 84억(계약:5년)로
    # 떠야지"] ai_lifecycle.py의 신인생성 3곳(은퇴대체/스쿼드보충 등)은
    # 전부 contract_end_year/created_year를 채워서 만드는데, 정작 이
    # 최초 월드시드(새 게임 시작 시 전 세계 스쿼드 최초 생성)만 이 두
    # 컬럼을 안 채우고 있었다 — 그래서 게임 시작 연도(대개 2000년)에
    # 데뷔한 것으로 보이는 모든 선수가 "몇 년 계약인지 모른다"는 폴백
    # 표시로 빠졌다. 방금 넣은 행들은 AUTOINCREMENT라 직후 MAX(id)부터
    # 역산하면 정확히 그 id 범위를 알 수 있다(이 함수 호출 동안 다른
    # 코드가 ai_players에 끼어들 일이 없는 단일 스레드 순차 실행이라
    # 안전) — cursor.lastrowid는 executemany 뒤에는 신뢰할 수 없어서
    # (직접 확인: executemany 후 0을 반환) 쓰지 않는다.
    _last_id = c.execute("SELECT MAX(id) FROM ai_players").fetchone()[0]
    if _last_id and _rows:
        _first_id = _last_id - len(_rows) + 1
        _gsy = get_game_start_year()
        _contract_updates = [(_gsy + random.randint(3, 5), _gsy, _pid)
                              for _pid in range(_first_id, _last_id + 1)]
        c.executemany(
            "UPDATE ai_players SET contract_end_year=?, created_year=? WHERE id=?",
            _contract_updates)
        # [2026-09 신설] 위 _peak_seed_candidates 정의부 주석 참고 —
        # _rows의 몇 번째(0-base) 행인지만 모아뒀으므로, 방금 구한
        # _first_id로 실제 player_id를 역산해 peak_ovr을 채운다.
        if _peak_seed_candidates:
            _peak_updates = [(peak, _first_id + row_idx)
                              for row_idx, peak in _peak_seed_candidates]
            c.executemany(
                "UPDATE ai_players SET peak_ovr=? WHERE id=?", _peak_updates)


def _gen_ai_stats(pos, target):
    """목표 OVR을 받아 그 값에 수렴하도록 스탯을 역산 생성.
    키스탯은 가중치가 높으므로 목표보다 약간 높게, 비키스탯은 약간 낮게 둔다.
    + 신체 아키타입(체형)에 따른 stat_bias 를 더해 종결자/음속/포켓로켓/발전기
      유형의 개성을 부여한다(포지션이 확률을 기울이되 고정하지 않음)."""
    keys = KEY_STATS_BY_POS.get(pos, ALL_STATS[:5])
    adj = target + 1.0   # calc_ovr 하향편향(가중분산) 보정

    # 아키타입 추첨 (포지션 가중치 기반, 예외 허용)
    _w = BODY_TYPE_WEIGHTS_BY_POS.get(pos, [25, 25, 25, 25])
    body_type = random.choices(BODY_TYPE_NAMES, _w)[0]
    bias = BODY_TYPES[body_type]["stat_bias"]

    stats = {}
    for s in ALL_STATS:
        if s in keys:
            val = random.gauss(adj + 2, 3)
        else:
            val = random.gauss(adj - 3, 4)
        val += bias.get(s, 0)   # 아키타입 보정
        stats[s] = min(99, max(15, int(round(val))))
    return stats