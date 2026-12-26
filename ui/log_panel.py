"""
ui/log_panel.py  ─  우측 로그 패널 (HTML 컬러 로그)
"""
import re
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                              QTextBrowser, QPushButton)
from PyQt6.QtCore import Qt, QUrl
from game_engine import get_logs, get_match_detail

# 로그 줄별 색상 규칙
# (패턴, 색상)
COLOR_RULES = [
    # 부정 (빨간)
    (r"(슬럼프|부상|결렬|강등|🔽|방출|레드카드|퇴장|결장|최악|부진|실점|실수|미스|실패|오프사이드|턴오버|\-\d+)", "#ff4444"),
    # 경고/옐로카드 (노란)
    (r"(🟨|경고누적|경고)", "#ffdd44"),
    # 긍정 (금색)
    (r"(승격|🔼|수상|입단|⭐|🎖|🌱|클린시트|훌륭|완벽|좋은|성공|골!|멀티골|어시스트|선방|해소|회복|✅)", "#ffcc00"),
    # 경기 헤더 (하늘색)
    (r"^⚽ 경기", "#44ccff"),
    # 경기 결과 승 (파랑)
    (r"\(승\)", "#4488ff"),
    # 경기 결과 패 (빨강)
    (r"\(패\)", "#ff4444"),
    # 경기 결과 무 (회색)
    (r"\(무\)", "#888888"),
    # 주급/자산 (금색)
    (r"💰", "#ffcc00"),
    # 슬럼프/부상 뱃지
    (r"(😰|🚑)", "#ff4444"),
    # 구분선
    (r"^─+$", "#2a2a2a"),
]

# 스탯 변화 색상: "+숫자"=파랑, "-숫자"=빨강
STAT_UP_RE   = re.compile(r'(\+\d+)')
STAT_DOWN_RE = re.compile(r'(?<![0-9])(-\d+)')


def _win_alive(w):
    """w의 C++ 쪽 QObject가 아직 살아있는지 확인 (deleteLater로 이미
    지워진 창을 리스트에 남겨두면 나중에 접근할 때 RuntimeError가 남)."""
    try:
        w.isVisible()
        return True
    except RuntimeError:
        return False

# [2026-08 신설, 신민용 요청: "경기 상자를 각 대회 색으로 구별하고 싶다 —
# 리그는 녹색, 컵대회는 보라색, 다른 대회들도 각자 색으로"] 각 대회 엔진의
# add_log() 마커가 이제 "[match:{id}:{kind}]" 형태로 대회 종류(kind)까지
# 함께 실어보낸다(구버전 세이브에 남은 마커는 kind가 없을 수 있어 그 경우엔
# _DEFAULT_BOX_COLOR로 폴백). ui/world_browser_window.py의 기존 대회별
# 색 관례(챔스/유로파/컨퍼런스/클럽월드컵/국내컵)를 그대로 재사용하고,
# 리그·국제전(국가대표)·승강 플레이오프는 기존에 전용 색이 없어 새로
# 골랐다.
_COMP_COLORS = {
    "league":     "#2ecc71",  # 리그 (초록)
    "cl":         "#1E4DB7",  # UEFA 챔피언스리그 (기존 관례)
    "europa":     "#F28C28",  # UEFA 유로파리그 (기존 관례)
    "conference": "#A3C940",  # UEFA 컨퍼런스리그 — [2026-12-14] #20A464 → #A3C940(카라바오컵 #008F5E와 구분, 신민용 확정)
    "supercup":   "#800020",  # 슈퍼컵 (버건디, 기존 관례)
    "cwc":        "#4dd0e1",  # FIFA 클럽 월드컵 (기존 관례)
    "cup":        "#c48aff",  # 국내컵 (보라, 기존 관례)
    "lower_cup":  "#00A6A6",  # 3부·4부 국내컵 (청록, 신설)
    "intl":       "#e91e63",  # 국가대표 A매치 (신설)
    "po":         "#78909c",  # 승강 플레이오프 (신설)
    # [2026-09 신설, 신민용 리포트: "국내 슈퍼컵도 로그에 뜨나?"] 클릭
    # 자체는 match_id만 있으면 kind와 무관하게 항상 되지만(아래 120번째
    # 줄 .get() 폴백), 상자 색은 이 표에 없으면 기본 회색(_DEFAULT_BOX_
    # COLOR)으로 떨어진다 — world_browser_window.py의 BROWN(#8B5A2B)과
    # 맞춰서 여기도 등록해둔다.
    "domestic_sc": "#8B5A2B",
    # [2026-10 4단계, 신민용 확정] U-23 올림픽 — 테두리·글자 은색, 배경은 로그 원래 배경 그대로.
    "olympic":     "#C0C0C0",
    # [2026-12-13 신설] 카라바오컵(잉글랜드 리그컵) — 경기 마커 ":carabao"(carabao_engine). 일정 카드·일정 창과 같은 색.
    "carabao":     "#008F5E",
}
_DEFAULT_BOX_COLOR = "#3d7a99"  # kind 정보 없는 구버전 로그용 폴백(예전 고정색)

# [2026-11-28 신설, 신민용 요청: "경기 필터를 했을 때 위에 전체 | 리그 | 컵 | 대항전 | 국제로 나눠지게 하고
# 거기에 맞는 것만 뜨게 — 기본 상태는 전체"] "경기" 탭 아래 하위 필터. 경기 헤더 마커의 kind로 나눈다.
#   리그 = 리그 + 승강 플레이오프, 컵 = 국내컵·3·4부 컵·국내 슈퍼컵,
#   대항전 = 챔스·유로파·컨퍼런스·(대륙) 슈퍼컵·클럽 월드컵, 국제 = 국가대표 A매치·U-23 올림픽.
# kind가 없는 구버전 로그 상자는 "전체"에서만 보인다.
_MATCH_SUB_OF_KIND = {
    "league": "league", "po": "league",
    "cup": "cup", "lower_cup": "cup", "domestic_sc": "cup", "carabao": "cup",
    "cl": "cont", "europa": "cont", "conference": "cont", "supercup": "cont", "cwc": "cont",
    "intl": "intl", "olympic": "intl",
}
_MATCH_SUB_MODES = (("all", "전체"), ("league", "리그"), ("cup", "컵"), ("cont", "대항전"), ("intl", "국제"))


def _box_bg(hex_color: str, alpha: float = 0.15) -> str:
    """대회 테두리색을 은은한 반투명 배경색으로 변환(rgba)."""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"


def _colorize(line: str) -> str:
    """줄 하나를 HTML span으로 변환"""
    # 경기 헤더의 [match:{id}] 또는 [match:{id}:{kind}] 마커 → 클릭 앵커로
    # 분리 추출. 마커는 표시에서 제거하고, 헤더 전체를 <a>로 감싸 클릭
    # 가능하게 만든다. kind가 있으면 대회별 색을, 없으면(구버전 로그)
    # 기존 고정색을 쓴다.
    m_match = re.search(r'\[match:(\d+)(?::([a-z_]+))?\]', line)
    match_id = m_match.group(1) if m_match else None
    match_kind = m_match.group(2) if m_match else None
    if m_match:
        line = line.replace(m_match.group(0), "").rstrip()

    escaped = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    # 구분선
    if re.match(r'^─+$', line):
        return f'<span style="color:#2a2a2a;">{escaped}</span>'

    # 줄 전체 색 결정
    line_color = "#cccccc"  # 기본
    for pattern, color in COLOR_RULES:
        if re.search(pattern, line):
            line_color = color
            break

    # 스탯 +N/-N 인라인 색상 적용
    def repl_up(m):   return f'<span style="color:#4499ff;">{m.group(1)}</span>'
    def repl_down(m): return f'<span style="color:#ff4444;">{m.group(1)}</span>'

    is_stat_line = re.match(r'^\s+\S+.*[+-]\d', line)
    if is_stat_line:
        escaped = STAT_UP_RE.sub(repl_up, escaped)
        escaped = STAT_DOWN_RE.sub(repl_down, escaped)

    # 경기 헤더는 클릭 앵커로 (손가락 커서 효과는 QTextBrowser가 처리).
    # [2026-08 신설, 신민용 요청: "경기 글자는 클릭하면 볼 수 있는데
    # 로그에 특별한 표시가 없으니 모를 수 있으니 상자로 감싸서 표시하고
    # 싶다"] 예전엔 밑줄도 없이 문장 끝에 🔎 하나만 붙어서 클릭 가능한
    # 줄이라는 게 잘 안 보였다 — 헤더 전체를 테두리 있는 상자(칩)로
    # 감싸 한눈에 "누르는 곳"으로 보이게 한다.
    if match_id:
        box_color = _COMP_COLORS.get(match_kind, _DEFAULT_BOX_COLOR)
        if match_kind == "olympic":
            return (f'<a href="match:{match_id}" style="color:{box_color};'
                    f'text-decoration:none; border:1px solid {box_color}; border-radius:4px;'
                    f'padding:1px 7px;">🔎 {escaped}</a>')
        box_bg = _box_bg(box_color)
        return (f'<a href="match:{match_id}" style="color:{line_color};'
                f'text-decoration:none; border:1px solid {box_color}; border-radius:4px;'
                f'padding:1px 7px; background-color:{box_bg};">🔎 {escaped}</a>')

    return f'<span style="color:{line_color};">{escaped}</span>'


# [2026-08 신설, 로그 필터 버튼(전체/핵심/경기) 신설, 신민용 요청: "로그
# 글자 옆에 3개 버튼을 만들고 전체는 지금처럼, 핵심은 휴식·훈련 스탯 +
# 경기 기록만, 경기는 순수하게 경기 기록만"] "경기" 블록(log_type="match")
# 안에는 헤더/결과/평점 말고도 📊 리그 순위, 🪑 벤치대기·🚑 부상결장,
# 다득점 등 하이라이트 배너처럼 같은 log_type을 공유하는 줄이 여럿
# 섞여 있다 — 이것들은 log_type만으로는 못 걸러내서 텍스트 화이트리스트로
# "경기 기록 3줄"(헤더/결과/평점)만 남긴다. 하이라이트 배너는 고정
# 접두사가 없어(예: "🅰🔥 멀티 어시스트!", "극장골!" 등 매번 다름)
# 블랙리스트로는 새로 추가되는 문구를 놓칠 수 있으므로, 반대로 "남길
# 것"만 화이트리스트로 정의해 항상 안전하게 걸러지도록 했다.
# [2026-10] 승부차기 경기는 결과 칸이 "승부차기 (5-3) 패배"로 바뀌었다 — 이것도 결과 줄로 인정.
# 예전 저장 로그("(무)  (승부차기 5-3 패)")도 줄 끝이 "(승|무|패)"가 아니라 "…패)"라서 '경기'
# 필터에서 결과 줄이 통째로 빠졌다(신민용 리포트: 챔스 4강 승부차기 패배 줄이 안 보임) — 같이 인정한다.
_MATCH_RESULT_RE = re.compile(
    r'\d+\s*-\s*\d+.*(\((승|무|패)\)|승부차기 \(\d+-\d+\) (승리|패배)|\(승부차기 [^)]*\))\s*$')


def _is_match_core_line(stripped: str) -> bool:
    """경기 로그 한 줄이 "순수 경기 기록"(헤더/결과/평점)인지 판정.

    [2026-08 버그수정, 신민용 리포트: "경기 필터로 걸러보면 리그만 뜨고
    챔피언스리그 같은 다른 대회는 안 뜬다"] 예전엔 헤더 판정을
    `stripped.startswith("⚽ 경기")`로만 했는데, 이건 리그 헤더
    (game_engine.py의 "⚽ 경기  [...]  ...")에만 해당하는 접두사였다 —
    챔피언스리그/유로파/컨퍼런스/슈퍼컵/클럽월드컵("🏆 ..."), 국제전
    ("🌍 ..."), 승강 플레이오프("⚖ ...")는 전부 다른 접두사를 쓰다 보니
    화이트리스트를 통과 못 하고 걸러졌다 — 헤더 줄은 정작 log_type이
    "match"로 똑같이 저장되는데도 "경기" 필터에서만 사라져 보였던 것.
    모든 대회 엔진이 헤더에 공통으로 심어두는 "[match:{id}]" 마커(클릭
    앵커용, _colorize 참고)를 "이 줄은 경기 헤더다"의 대회 무관 보편
    신호로 대신 쓴다 — 이 검사는 _colorize가 마커를 지우기 전의 원본
    텍스트를 받으므로 항상 안전하게 잡힌다."""
    if "[match:" in stripped:
        return True
    if stripped.startswith("⚽ 경기"):
        return True
    if stripped.startswith("평점"):
        return True
    if _MATCH_RESULT_RE.search(stripped):
        return True
    return False


# [2026-12-25 신설, 신민용 요청: "필터에 관전을 추가 — 전체는 내가 선수일 때 뜨는 것, 내 구단들 관전은 관전에서만"]
# 새 로그는 저장할 때부터 log_type이 "spect"다(controlled_matches._save_spectator). 그 전에 "match"로 저장된 로그는
# 헤더("👀 관전 … [match:")와 바로 뒤의 결과 줄·득점자 줄을 읽을 때 "spect"로 바꿔 본다(DB는 그대로).
_OLD_SPECT_HEAD = "👀 관전"


def _tag_old_spectator(entries):
    """get_logs 결과 [(text, year, week, log_type)] — 예전 관전 로그의 log_type을 "spect"로 바꾼 목록."""
    out = []
    left = 0                  # 헤더 뒤에 남은 관전 줄 수(결과 1 + 득점자 1)
    for text, year, week, log_type in entries:
        if log_type == "match":
            if text.startswith(_OLD_SPECT_HEAD) and "[match:" in text:
                log_type, left = "spect", 2
            elif left and text.startswith("   ") and "[match:" not in text:
                log_type, left = "spect", left - 1
            else:
                left = 0
        else:
            left = 0
        out.append((text, year, week, log_type))
    return out


def _passes_filter(text: str, log_type: str, mode: str) -> bool:
    """mode: "all"(전체) | "core"(핵심) | "match"(경기) | "spect"(관전) | "news"(뉴스).
    "spect" 줄(내 구단·감독 팀 관전)은 관전 탭에서만 보인다.

    log_type은 add_log() 호출부가 이미 붙여서 game_log 테이블에 저장해온
    값(event/injury/match/normal/salary/sep/slump/training)을 그대로
    쓴다 — 신민용이 "쓸데없는 글"로 지목한 주급(salary)/대진·진출 등
    안내(event)/구분선(sep)은 log_type만으로 걸러진다. "휴식에서 얻는
    스탯, 훈련에서 얻는 스탯, 그리고 경기 기록만"이라는 확정에 따라
    injury(부상 발생 알림)·slump(슬럼프)·normal(구단 목표 변경 등)도
    "핵심"/"경기" 어느 쪽에도 포함하지 않는다 — 화이트리스트 방식이라
    이 목록에 없는 log_type이 새로 생겨도 기본적으로 숨겨진다."""
    if mode == "spect" or log_type == "spect":
        return mode == log_type
    if mode == "all":
        return True
    if mode == "news":
        return log_type == "news"
    if log_type == "training":
        return mode == "core"
    if log_type == "match":
        return _is_match_core_line(text.strip())
    return False


def _colorize_news(year, week, text: str) -> str:
    """[2026-08 신설, "뉴스" 필터 전용] 다른 탭과 달리 연도 경계에서
    화면이 안 비워지고 여러 해가 한 화면에 계속 쌓이므로, 각 줄이 몇
    년도 소식인지 앞에 회색으로 붙여준다. _colorize()가 쓰는 정규식
    중 일부(^⚽ 경기, ^─+$)는 줄 맨 앞을 기준으로 매칭하므로, 연도
    표시는 _colorize()가 처리한 결과 바깥에 별도로 붙여서 그 매칭에
    전혀 영향을 안 준다.

    [2026-08 확장, 신민용 요청: "[2008년]만 뜨는데 [2008년 1주차]
    처럼 주차까지 표시하는 게 좋을듯"] 연도만으로는 그 해 안에서 몇
    주차 소식인지 구분이 안 돼 표시를 week까지 넓힌다."""
    return f'<span style="color:#666;">[{year}년 {week}주차]</span> ' + _colorize(text)


# [2026-10 신설, 신민용 요청: "경기를 선택한 후 경기들을 보면 각 경기별로 겉부분을 테두리 치는 게
# 시각적으로 좋을 듯 — 전체·핵심·경기·뉴스 다 같은 날짜는 겉테두리로 감싸는 느낌으로", "테두리는
# 대회마다 적용된 색상에 맞게 — 리그는 녹색, 챔피언스리그는 블루"] 같은 날짜 줄들을 한 상자로 묶는다.
#   - 날짜: 줄 안의 "YYYY년 M월 D일"(_day_label)로 판별. 날짜가 없는 줄(경기 결과·평점·주급·시즌 종료
#     이벤트 등)은 바로 앞 상자에 붙는다(신민용 확정 (a)).
#   - 경기 헤더([match:...])는 새 상자를 연다 — 단, 같은 날짜 상자에 아직 경기가 없으면 그 상자에
#     합친다(경기 전 불참·부상 줄이 같은 날 상자에 남게). 챔스 등 "N주차"로 찍히는 헤더도 새 상자.
#   - 경기 앞 구분선(─)은 상자 테두리와 역할이 겹쳐 그리지 않는다(신민용 확정 (b)).
#   - 테두리 색: 상자 안 경기의 대회 색(_COMP_COLORS), 경기 없는 날은 은은한 회색.
#   - 뉴스 탭은 줄에 날짜가 없고 "[YYYY년 N주차]"만 있어 (연도, 주차) 단위로 묶는다.
# QTextBrowser(Qt 리치 텍스트)는 div/span 테두리를 그리지 않아 한 칸짜리 표로 그린다(모서리는 직각).
_DATE_RE = re.compile(r'(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일')
_MATCH_KIND_RE = re.compile(r'\[match:\d+(?::([a-z_]+))?\]')
_SEP_LINE_RE = re.compile(r'^─+$')
_PLAIN_BOX_COLOR = "#3a3a3a"   # 경기 없는 날(훈련·휴식 등) 상자 테두리


def _line_date(text: str):
    m = _DATE_RE.search(text)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def _group_day_lines(texts, last=None):
    """texts: 필터를 통과한 원본 줄(표시 순서). last: 화면 맨 끝 상자의 상태
    {"date", "match", "kind"} 또는 None.
    반환: (groups, continues_last) — groups는 [{"date","match","kind","lines"}...],
    continues_last는 앞쪽 줄이 화면 맨 끝 상자에 이어 붙어야 하는지(그러면 호출부가 통째로 다시 그린다)."""
    groups = []
    cur = None
    if last is not None:
        cur = {"date": last.get("date"), "match": last.get("match", False),
               "kind": last.get("kind"), "lines": [], "_prev": True}
    continues = False
    for t in texts:
        if _SEP_LINE_RE.match(t.strip()):
            continue
        d = _line_date(t)
        mk = _MATCH_KIND_RE.search(t)
        if mk:
            same_day = (cur is not None and not cur["match"] and d is not None and cur["date"] == d)
            if not same_day:
                cur = {"date": d, "match": False, "kind": None, "lines": []}
                groups.append(cur)
            cur["match"] = True
            cur["kind"] = mk.group(1)
        elif d is not None and (cur is None or cur["date"] != d):
            cur = {"date": d, "match": False, "kind": None, "lines": []}
            groups.append(cur)
        elif cur is None:
            cur = {"date": None, "match": False, "kind": None, "lines": []}
            groups.append(cur)
        if cur.get("_prev"):
            continues = True
        cur["lines"].append(t)
    return groups, continues


def _group_news(entries, last_key=None):
    """entries: [(year, week, text)]. 같은 (연도, 주차)끼리 묶는다. 반환: (groups, continues_last)."""
    groups = []
    continues = False
    cur_key = last_key
    for year, week, text in entries:
        k = (year, week)
        if not groups and k == last_key:
            continues = True
        if not groups or k != cur_key:
            groups.append({"key": k, "lines": []})
            cur_key = k
        groups[-1]["lines"].append((year, week, text))
    return groups, continues


def _box_html(color: str, inner: str) -> str:
    return (f'<table width="100%" cellspacing="0" cellpadding="5" border="1" '
            f'style="border-collapse:collapse; border-style:solid; border-color:{color}; '
            f'margin-top:2px; margin-bottom:4px;">'
            f'<tr><td style="border-style:solid; border-color:{color};">{inner}</td></tr></table>')


def _day_group_html(g) -> str:
    color = (_COMP_COLORS.get(g["kind"], _DEFAULT_BOX_COLOR) if g["match"] else _PLAIN_BOX_COLOR)
    return _box_html(color, "<br>".join(_colorize(t) for t in g["lines"]))


def _news_group_html(g) -> str:
    return _box_html(_PLAIN_BOX_COLOR, "<br>".join(_colorize_news(y, w, t) for y, w, t in g["lines"]))


# 필터 버튼 공통 스타일 — "로그" 칸 옆 토글 버튼.
# [2026-11 변경] 버튼이 줄을 꽉 채우도록(같은 폭으로 늘어남) 좌우 여백을 없애고, 플레이어 패널
# 탭 버튼(전체/기본/시즌/신체/스탯)처럼 11px 굵게. 색(선택=파랑)은 예전 그대로.
_LOG_HEADER_H = 26
_LOG_SUB_H = 22   # [2026-11-28] 경기 탭 하위 필터 줄 높이
_LOG_MODE_BTN_QSS = """
QPushButton {
    background:#232323; color:#999; border:1px solid #333;
    border-radius:4px; padding:0px 2px; font-size:11px; font-weight:bold;
}
QPushButton:checked {
    background:#2d4a6b; color:#eee; border:1px solid #4a7ab0;
}
QPushButton:hover:!checked { background:#2a2a2a; color:#bbb; }
"""
# [2026-11 신설] 정렬 토글 — 켜짐(아래에서 위로)은 필터 선택(파랑)과 헷갈리지 않게 호박색.
_LOG_SORT_BTN_QSS = """
QPushButton {
    background:#232323; color:#999; border:1px solid #333;
    border-radius:4px; padding:0px 2px; font-size:11px; font-weight:bold;
}
QPushButton:checked {
    background:#5a4614; color:#fff; border:1px solid #c9a227;
}
QPushButton:hover:!checked { background:#2a2a2a; color:#bbb; }
"""
# [2026-11 신설] "로그" 제목 칸 — 줄 높이에 맞춘 큰 글자 + 플레이어 패널 정보칸 같은 테두리 상자.
_LOG_TITLE_QSS = (
    "color:#d0d0d0; font-size:16px; font-weight:bold;"
    "background-color:#262626; border:1px solid #3a3a3a; border-radius:4px;"
    "padding:0px 2px;"
)



# [2026-10] 앱 전체에서 하나만 띄우는 경기 상세 창 — (match id, 창). LogPanel._on_anchor 참고.
_OPEN_MATCH_DETAIL = None


class LogPanel(QWidget):
    def __init__(self, main_win=None):
        super().__init__()
        self.main_win = main_win
        # [2026-07 성능 수정] 아래 refresh() 참고 — 마지막으로 읽은 로그
        # id를 기억해서 다음부터는 새로 생긴 줄만 가져오기 위한 상태.
        # 이 위젯은 새 게임/이어하기(_rebuild_main)마다 새로 만들어지므로
        # (main_window.py에서 매번 LogPanel(self)로 재생성) 0으로 시작해도
        # 이전 세이브의 로그 id와 섞일 걱정이 없다.
        self._last_log_id = 0
        self._initialized = False
        # [2026-09 신설, 신민용 요청: "경기 상세를 켰다고 다른 창을 못
        # 만지게 하지 마 — 세계 기록실 선수 검색도 같이 되게"] 경기 상세
        # 창을 모달(exec)이 아니라 비모달(show)로 띄우면서, 파이썬 GC가
        # 곧바로 회수해 창이 뜨자마자 닫혀버리지 않도록 참조를 붙잡아둔다
        # (ui/offer_window.py._team_info_wins와 동일한 패턴) — 닫히면
        # finished 시그널로 알아서 목록에서 제거된다.
        self._match_detail_wins = []
        # [2026-08 신설, 신민용 요청: "로그를 1년 단위로, 새해 시작하면
        # 깨끗해지고 다시 쌓이게"] 지금 화면에 쌓여 있는 내용이 어느
        # 연도(year) 소속인지 기억한다 — refresh()에서 새로 들어온 줄의
        # year가 이거랑 다르면 그 지점에서 화면을 비우고 새로 시작한다.
        self._last_year = None
        # [2026-08 신설, 로그 필터 버튼] 지금 화면에 쌓인(=올해 분량)
        # 원본 로그를 (text, log_type) 형태로 따로 캐시해둔다 — 필터
        # 버튼을 눌러 모드를 바꿀 때 DB를 다시 안 읽고 이 캐시만 다시
        # 걸러서 그리기 위함. 매년 초기화되므로(연도 경계에서 리셋)
        # "20년 쌓인 로그" 성능 문제와는 무관하게 항상 최대 1년치만 쌓인다.
        self._year_entries = []  # [(text, log_type), ...]
        # [2026-08 신설, 신민용 요청: "뉴스를 선택하고 게임을 끄면 다시
        # 켰을 때도 뉴스가 고정되어 있으면 좋겠다"] ui/player_panel.py의
        # 탭 선택 저장과 동일한 방식(meta 표)으로 마지막 선택 필터를
        # 기억해서 시작할 때 복원한다. "all" | "core" | "match" | "news"
        self._filter_mode = self._load_saved_filter_mode()
        # [2026-08 신설, 신민용 요청: "이적 뉴스가 뜨자마자 지워진다 —
        # 뉴스 탭은 연도별로 계속 쌓이고 1년 단위로 안 잘렸으면"] 다른
        # 탭(all/core/match)은 self._year_entries가 매년 통째로 갈아
        # 끼워지지만(위 refresh() 참고), 뉴스는 게임 세션 내내 전부
        # 누적한다 — [(year, week, text), ...]. log_type="news"인 줄만
        # 담는다(ai_lifecycle.py의 주요 이적/영입·방출/이적시장 마감 로그).
        # [2026-08 확장, 신민용 요청: 주차까지 표시] week도 같이 담는다.
        self._news_entries = []  # [(year, week, text), ...]
        # [2026-10 신설] 화면 맨 끝 상자의 상태 — 다음 증분 갱신 때 새 줄이 그 상자에 이어
        # 붙어야 하는지(같은 날짜·날짜 없는 줄) 판단용. 뉴스 탭은 (연도, 주차) 키.
        self._last_group = None
        self._last_news_key = None

        lay = QVBoxLayout(self); lay.setContentsMargins(8,8,8,8); lay.setSpacing(4)

        # [2026-11 신설, 신민용 요청: "로그 정렬(오름차순/내림차순) 버튼 — 끄면 지금처럼 위에서
        # 아래, 켜면 아래에서 위로. 글자를 뒤집는 게 아니라 상자로 묶인 덩어리의 순서만 반대로"]
        # 켜면 날짜(뉴스는 주차) 상자의 순서만 거꾸로 — 최신 상자가 맨 위에 오고, 상자 안 줄 순서는
        # 그대로다. 필터 모드처럼 meta 표에 저장해 다음 실행 때도 유지한다.
        self._sort_desc = self._load_saved_sort_desc()

        # [2026-11 레이아웃 변경, 신민용 요청: "로그 글자가 잘 안 보인다 — 줄 높이만큼 키우고
        # 그리드 상자로 감싸고, 버튼들이 줄을 꽉 채우게(플레이어 패널의 전체/기본/시즌/신체/스탯처럼)"]
        # [로그 | 정렬 | 전체 | 핵심 | 경기 | 뉴스] 6칸을 같은 높이·같은 폭으로 나란히 둔다.
        header_w = QWidget()
        header_w.setStyleSheet("border-bottom:1px solid #2a2a2a;")
        header_row = QHBoxLayout(header_w)
        header_row.setContentsMargins(0, 0, 0, 4)
        header_row.setSpacing(3)
        t = QLabel("로그")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t.setFixedHeight(_LOG_HEADER_H)
        t.setStyleSheet(_LOG_TITLE_QSS)
        header_row.addWidget(t, 1)

        self._sort_btn = QPushButton("정렬")
        self._sort_btn.setCheckable(True)
        self._sort_btn.setFixedHeight(_LOG_HEADER_H)
        self._sort_btn.setStyleSheet(_LOG_SORT_BTN_QSS)
        self._sort_btn.setChecked(self._sort_desc)
        self._update_sort_tooltip()
        self._sort_btn.clicked.connect(self._set_sort_desc)
        header_row.addWidget(self._sort_btn, 1)

        self._mode_buttons = {}
        for mode_key, mode_label in (("all", "전체"), ("core", "핵심"), ("match", "경기"), ("spect", "관전"), ("news", "뉴스")):
            btn = QPushButton(mode_label)
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.setFixedHeight(_LOG_HEADER_H)
            btn.setStyleSheet(_LOG_MODE_BTN_QSS)
            btn.clicked.connect(lambda _checked, m=mode_key: self._set_filter_mode(m))
            header_row.addWidget(btn, 1)
            self._mode_buttons[mode_key] = btn
        self._mode_buttons["spect"].setToolTip("메인 화면에 올린 내 구단(최대 3개)과 내가 감독인 팀의 경기 — 누르면 경기 상세")
        self._mode_buttons[self._filter_mode].setChecked(True)
        lay.addWidget(header_w)

        # [2026-11-28 신설] "경기" 탭 하위 필터 [전체 | 리그 | 컵 | 대항전 | 국제] — 경기 탭일 때만 보인다.
        # 게임을 켤 때마다 "전체"로 시작한다(신민용 요청: 기본 상태는 전체).
        self._match_sub = "all"
        self._sub_w = QWidget()
        sub_row = QHBoxLayout(self._sub_w)
        sub_row.setContentsMargins(0, 0, 0, 2)
        sub_row.setSpacing(3)
        self._sub_buttons = {}
        for sub_key, sub_label in _MATCH_SUB_MODES:
            b = QPushButton(sub_label)
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setFixedHeight(_LOG_SUB_H)
            b.setStyleSheet(_LOG_MODE_BTN_QSS)
            b.clicked.connect(lambda _checked, k=sub_key: self._set_match_sub(k))
            sub_row.addWidget(b, 1)
            self._sub_buttons[sub_key] = b
        self._sub_buttons["all"].setChecked(True)
        self._sub_w.setVisible(self._filter_mode == "match")
        lay.addWidget(self._sub_w)

        self.te = QTextBrowser()
        self.te.setReadOnly(True)
        self.te.setOpenLinks(False)              # 링크 클릭을 직접 처리(외부 브라우저 X)
        self.te.setOpenExternalLinks(False)
        self.te.anchorClicked.connect(self._on_anchor)
        self.te.setStyleSheet("""
            QTextBrowser {
                background:#1a1a1a; color:#cccccc;
                font-size:12px;
                font-family:'Malgun Gothic','D2Coding',monospace;
                border:none;
                line-height:150%;
            }
            QScrollBar:vertical { background:#1a1a1a; width:6px; }
            QScrollBar::handle:vertical { background:#3a3a3a; border-radius:3px; }
        """)
        lay.addWidget(self.te)

    def _on_anchor(self, url: QUrl):
        """경기 헤더 클릭 → 상세 다이얼로그."""
        s = url.toString()
        if not s.startswith("match:"):
            return
        try:
            mid = int(s.split(":", 1)[1])
        except (ValueError, IndexError):
            return
        # [2026-10 신민용 요청: "경기 상세 보기는 하나만 띄울 수 있게"] 이미 열린 경기 상세 창이
        # 있으면 — 같은 경기면 그 창을 앞으로 가져오고, 다른 경기면 그 창을 닫고 새로 연다.
        # 로그 패널이 여러 개여도 앱 전체에서 한 창만 유지한다(모듈 전역 _OPEN_MATCH_DETAIL).
        global _OPEN_MATCH_DETAIL
        _cur = _OPEN_MATCH_DETAIL
        if _cur is not None and _win_alive(_cur[1]):
            if _cur[0] == mid:
                _cur[1].show(); _cur[1].raise_(); _cur[1].activateWindow()
                return
            try:
                _cur[1].close()
            except RuntimeError:
                pass
        _OPEN_MATCH_DETAIL = None
        data = get_match_detail(mid)
        if not data:
            return
        from ui.match_detail_dialog import MatchDetailDialog
        # [2026-09 변경, 신민용 리포트: "경기 상세를 켰다고 다른 창(다른
        # 로그, 세계 기록실 등)을 못 만지게 하지 마"] 예전엔 dlg.exec()
        # (애플리케이션 모달)로 띄워서 이 창이 떠 있는 동안 다른 모든
        # 창(방금 이 창 안에서 새로 연 세계 기록실 포함)이 입력을 못 받았다.
        # 이제 비모달로 띄워서 동시에 다른 창도 그대로 조작 가능하다.
        dlg = MatchDetailDialog(data, self)
        dlg.setWindowModality(Qt.WindowModality.NonModal)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._match_detail_wins = [w for w in self._match_detail_wins if _win_alive(w)]
        self._match_detail_wins.append(dlg)
        dlg.finished.connect(lambda *_a, d=dlg: self._on_match_detail_closed(d))
        _OPEN_MATCH_DETAIL = (mid, dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _on_match_detail_closed(self, dlg):
        global _OPEN_MATCH_DETAIL
        try:
            self._match_detail_wins.remove(dlg)
        except ValueError:
            pass
        if _OPEN_MATCH_DETAIL is not None and _OPEN_MATCH_DETAIL[1] is dlg:
            _OPEN_MATCH_DETAIL = None

    def _set_filter_mode(self, mode: str):
        """[2026-08 신설, 로그 필터 버튼] 전체/핵심/경기 버튼 클릭 시
        호출. DB를 다시 읽지 않고 self._year_entries 캐시를 새 모드로
        다시 걸러서 통째로 다시 그린다(버튼 클릭 시 1회뿐이라 연차가
        쌓여도 비용은 항상 "올해분"으로 고정 — refresh()의 증분 갱신
        성능 원칙과 무관)."""
        if mode == self._filter_mode:
            return
        self._filter_mode = mode
        self._save_filter_mode()
        self._sub_w.setVisible(mode == "match")
        self._render_full()

    def _set_match_sub(self, sub: str):
        """[2026-11-28 신설] 경기 탭 하위 필터(전체/리그/컵/대항전/국제) — 캐시만 다시 걸러 그린다."""
        if sub == self._match_sub:
            return
        self._match_sub = sub
        if self._initialized:
            self._render_full()

    def _group_shown(self, g) -> bool:
        """경기 탭 하위 필터를 통과하는 상자인가. 경기 탭이 아니거나 "전체"면 항상 True."""
        if self._filter_mode != "match" or self._match_sub == "all":
            return True
        return bool(g.get("match")) and _MATCH_SUB_OF_KIND.get(g.get("kind")) == self._match_sub

    # ── 필터 선택 저장/복원 ─────────────────────────
    # [2026-08 신설, 신민용 요청: "뉴스를 선택하고 게임을 끄면 다시 켰을
    # 때 뉴스가 고정되어 있었으면"] ui/player_panel.py._ORDER_META_KEY와
    # 완전히 동일한 패턴 — 세이브의 meta 표에 마지막 선택을 얹어둔다(이
    # 게임은 설정 파일을 따로 안 두고 meta를 잡다한 1회성 플래그
    # 보관소로 이미 쓰고 있음). 저장/복원 실패는 전부 조용히 삼키고
    # 기본값("전체")으로 폴백 — 화면 설정일 뿐이라 실패해도 게임
    # 진행에는 아무 영향이 없어야 한다.
    _MODE_META_KEY = "ui_log_panel_filter_mode"
    _VALID_MODES = ("all", "core", "match", "spect", "news")

    def _load_saved_filter_mode(self) -> str:
        try:
            from database import get_conn
            row = get_conn().execute(
                "SELECT value FROM meta WHERE key=?", (self._MODE_META_KEY,)).fetchone()
            if row and row["value"] in self._VALID_MODES:
                return row["value"]
        except Exception:
            pass
        return "all"

    def _save_filter_mode(self):
        try:
            from database import get_conn
            conn = get_conn()
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)",
                         (self._MODE_META_KEY, self._filter_mode))
            conn.commit()
        except Exception:
            pass

    # ── 정렬(아래에서 위로) 저장/복원 ─────────────── [2026-11 신설]
    _SORT_META_KEY = "ui_log_panel_sort_desc"

    def _load_saved_sort_desc(self) -> bool:
        try:
            from database import get_conn
            row = get_conn().execute(
                "SELECT value FROM meta WHERE key=?", (self._SORT_META_KEY,)).fetchone()
            return bool(row) and row["value"] == "1"
        except Exception:
            return False

    def _save_sort_desc(self):
        try:
            from database import get_conn
            conn = get_conn()
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)",
                         (self._SORT_META_KEY, "1" if self._sort_desc else "0"))
            conn.commit()
        except Exception:
            pass

    def _update_sort_tooltip(self):
        self._sort_btn.setToolTip(
            "정렬: 최신이 맨 위 (아래에서 위로) — 누르면 원래대로(위에서 아래로)" if self._sort_desc
            else "정렬: 최신이 맨 아래 (위에서 아래로) — 누르면 최신이 맨 위로")

    def _set_sort_desc(self, checked: bool):
        """정렬 버튼 클릭 — 상자 순서만 뒤집어 다시 그린다(필터 모드 전환과 같은 비용)."""
        checked = bool(checked)
        if checked == self._sort_desc:
            return
        self._sort_desc = checked
        self._save_sort_desc()
        self._update_sort_tooltip()
        if self._initialized:
            self._render_full()

    def _add_groups_html(self, chunk_html: str):
        """증분 갱신으로 새로 생긴 상자들을 화면에 붙인다.
        기본(위→아래): 끝에 append. 정렬 켜짐(아래→위): 맨 앞에 끼워 넣는다 — 이미 그려진
        내용은 다시 그리지 않아 증분 갱신 성능 원칙은 그대로다."""
        if not self._sort_desc:
            self.te.append(chunk_html)
            return
        from PyQt6.QtGui import QTextCursor
        cur = QTextCursor(self.te.document())
        cur.movePosition(QTextCursor.MoveOperation.Start)
        cur.insertHtml(chunk_html)

    def _render_full(self):
        """self._year_entries 전체를 현재 필터 모드로 걸러 setHtml로
        다시 그린다 — 연도 경계(새해)나 필터 모드 변경 시 사용.

        [2026-08 신설] "뉴스" 모드는 self._year_entries(매년 갈아 끼워짐)
        대신 self._news_entries(세션 내내 누적, 연도 포함)를 쓰고, 각
        줄 앞에 연도를 붙인다(_colorize_news) — 그 외 모드는 기존과
        동일."""
        # [2026-10] 같은 날짜(뉴스는 같은 주차) 줄을 대회 색 테두리 상자로 묶어 그린다.
        # [2026-11] 정렬이 켜져 있으면 상자 순서만 거꾸로(최신 상자가 맨 위) 그린다. "마지막 상자"
        # 상태(_last_group/_last_news_key)는 정렬과 무관하게 항상 시간상 마지막 상자를 가리킨다.
        if self._filter_mode == "news":
            groups, _ = _group_news(self._news_entries)
            shown = reversed(groups) if self._sort_desc else groups
            chunk_html = "".join(_news_group_html(g) for g in shown)
            self._last_news_key = groups[-1]["key"] if groups else None
        else:
            texts = [text for text, log_type in self._year_entries
                     if _passes_filter(text, log_type, self._filter_mode)]
            groups, _ = _group_day_lines(texts)
            # [2026-11-28] 경기 탭 하위 필터 — 보여줄 상자만 거르고, "마지막 상자" 상태는 거르기 전 기준.
            visible = [g for g in groups if self._group_shown(g)]
            shown = reversed(visible) if self._sort_desc else visible
            chunk_html = "".join(_day_group_html(g) for g in shown)
            self._last_group = groups[-1] if groups else None
        self.te.setHtml(f'<div style="font-family:\'Malgun Gothic\',monospace;'
                        f'font-size:12px;">{chunk_html}</div>')
        self._scroll_to_bottom()

    def _scroll_to_bottom(self):
        """최신 쪽 끝으로 스크롤 — 기본은 맨 아래, 정렬이 켜져 있으면 맨 위."""
        if getattr(self, "_sort_desc", False):
            from PyQt6.QtCore import QTimer
            sb = self.te.verticalScrollBar()
            QTimer.singleShot(0, lambda: sb.setValue(sb.minimum()))
            return
        self._scroll_to_bottom_raw()

    def _scroll_to_bottom_raw(self):
        # [2026-08 버그수정, 신민용 리포트: "패널을 나갔다 들어오면 로그가
        # 맨 아래가 아니라 위쪽에서 시작한다"] setHtml()/append() 직후
        # 곧바로 verticalScrollBar().setValue(maximum())을 부르면, 그
        # 시점엔 아직 QTextBrowser가 방금 넣은 내용의 레이아웃 계산을
        # 끝내지 않아 maximum()이 옛 값(갱신 전 스크롤 범위)을 돌려주는
        # 경우가 있었다 — QTimer.singleShot(0, …)으로 한 이벤트 루프 턴
        # 뒤로 미루면 그 시점엔 레이아웃이 이미 끝나 있어 maximum()이 정확하다.
        from PyQt6.QtCore import QTimer
        sb = self.te.verticalScrollBar()
        QTimer.singleShot(0, lambda: sb.setValue(sb.maximum()))

    def refresh(self):
        """[2026-07 성능 수정, 신민용 리포트: "20년 쌓였을 때랑 방금
        시작했을 때랑 next day 속도가 같아야 하는데 다른 것 같다"]

        예전엔 매번 get_logs()로 game_log 테이블 전체(계속 쌓이기만
        하는 테이블)를 처음부터 다시 읽고, 그 전부를 다시 색칠해서
        setHtml()로 통째로 다시 그렸다 — 즉 "다음 날" 한 번의 비용이
        지금까지 쌓인 전체 로그 양에 비례해서 계속 커졌다(플레이 연차가
        쌓일수록 매일 느려짐).

        이제 마지막으로 읽은 로그 id(self._last_log_id) 이후에 새로
        생긴 줄만 가져와서 기존 내용 뒤에 append한다 — 하루치 새로
        생기는 로그 줄 수는 연차와 무관하게 거의 일정하므로, "다음 날"
        1회당 처리 비용도 항상 일정해진다. 최초 1회(패널이 막 만들어져
        내용이 하나도 없을 때)만 그때까지의 전체 로그를 한 번에 채운다.

        [2026-08 확장, 신민용 요청: "로그를 1년 단위로 보이게, 새해
        시작하면 깨끗해지고 다시 쌓이는 걸로"] get_logs()가 이제 각 줄의
        year도 같이 준다. 이번에 새로 받아온 줄들 중 마지막으로 연도가
        바뀌는 지점을 찾아, 그 지점 이전(지난 연도) 줄들은 애초에
        색칠(_colorize)조차 하지 않고 버린다 — 화면엔 어차피 최신 연도
        분량만 남기면 되므로, 지난 연도 몫을 굳이 그렸다 지울 필요가
        없다. 1년 넘기기처럼 한 번에 여러 주(심하면 여러 해)치 로그가
        몰려 들어와도 이 처리는 그대로 안전하다 — 배치 안에서 연도가
        몇 번을 바뀌든 마지막 전환 지점 하나만 찾으면 되기 때문.

        [2026-08 확장, 로그 필터 버튼(전체/핵심/경기) 신설] get_logs()가
        이제 log_type도 같이 준다. 새로 받아온 줄은 원본 그대로
        self._year_entries에 캐시해두고(필터 모드 전환용), 화면에는
        현재 필터 모드를 통과한 줄만 이어붙인다(_passes_filter)."""
        entries, new_last_id = get_logs(self._last_log_id)
        if not entries:
            return
        entries = _tag_old_spectator(entries)

        # [2026-08 신설] "뉴스"(log_type="news")는 연도 슬라이싱(아래
        # visible_entries) 전에, 이번에 새로 받아온 entries 전체에서
        # 뽑아 self._news_entries에 누적한다 — 슬라이싱 이후 값을 쓰면
        # "지난 연도 마지막 주(52주)에 찍힌 뉴스가, 같은 배치 안에서
        # 새해로 넘어가는 순간 그 지난 연도 몫과 함께 통째로 버려지는"
        # 문제가 그대로 재현된다(이게 바로 "뉴스가 뜨자마자 지워진다"던
        # 원인) — 뉴스만은 연도 경계와 무관하게 항상 전부 챙긴다.
        self._news_entries.extend(
            (year, week, text) for text, year, week, log_type in entries if log_type == "news")

        # 이 배치 안에서 마지막으로 연도가 바뀌는 지점을 찾는다.
        start_idx = 0
        year_changed = False
        last_year = self._last_year
        for i, (_text, year, _week, _log_type) in enumerate(entries):
            if last_year is not None and year != last_year:
                start_idx = i
                year_changed = True
            last_year = year
        self._last_year = last_year

        visible_entries = entries[start_idx:]
        if year_changed:
            self._year_entries = [(text, log_type) for text, _year, _week, log_type in visible_entries]
        else:
            self._year_entries.extend((text, log_type) for text, _year, _week, log_type in visible_entries)
        self._last_log_id = new_last_id

        if not self._initialized or year_changed:
            self._render_full()
            self._initialized = True
            return

        # 증분 갱신: 이번에 새로 들어온 줄 중 현재 필터를 통과한 것만
        # append(기존 내용은 다시 그리지 않는다 — 위 refresh() docstring의
        # "다음 날" 성능 원칙 유지).
        # [2026-08 신설] "뉴스" 모드는 연도 표시가 붙은 별도 포맷을 쓴다.
        # [2026-10] 새 줄도 날짜별 상자로 묶는다. 첫 줄이 화면 맨 끝 상자에 이어 붙어야 하면
        # (같은 날짜·날짜 없는 줄 — 이미 그려진 상자는 고칠 수 없으므로) 올해분을 통째로 다시 그린다.
        # 하루치 로그는 보통 한 번의 갱신에 같이 들어와서 이 경로는 드물다.
        if self._filter_mode == "news":
            groups, continues = _group_news(
                [(year, week, text) for text, year, week, log_type in visible_entries if log_type == "news"],
                self._last_news_key)
        else:
            groups, continues = _group_day_lines(
                [text for text, _year, _week, log_type in visible_entries
                 if _passes_filter(text, log_type, self._filter_mode)],
                self._last_group)
        if continues:
            self._render_full()
            return
        if groups:
            # [2026-11] 정렬이 켜져 있으면 새 상자들도 거꾸로 이어 붙여 맨 앞에 끼워 넣는다.
            if self._filter_mode == "news":
                shown = list(reversed(groups)) if self._sort_desc else groups
                chunk_html = "".join(_news_group_html(g) for g in shown)
                self._last_news_key = groups[-1]["key"]
            else:
                # [2026-11-28] 경기 탭 하위 필터 — 새 상자 중 통과한 것만 붙인다(마지막 상자 상태는 거르기 전 기준).
                visible = [g for g in groups if self._group_shown(g)]
                shown = list(reversed(visible)) if self._sort_desc else visible
                chunk_html = "".join(_day_group_html(g) for g in shown)
                self._last_group = groups[-1]
            if not chunk_html:
                return
            # QTextBrowser.append()은 기존 내용을 다시 파싱/렌더링하지 않고
            # 끝에 새 블록만 덧붙인다 — 여기가 "증분" 갱신의 핵심.
            # (정렬 켜짐이면 맨 앞에 끼워 넣는다 — _add_groups_html)
            self._add_groups_html(chunk_html)
            self._scroll_to_bottom()