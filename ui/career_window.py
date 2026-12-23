"""
ui/career_window.py
"""
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QPushButton, QTabWidget, QWidget, QFrame, QSpinBox
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

from game_engine import get_player, fmt_money, get_my_promotions, get_state
from database import get_conn
from constants import format_result_with_absence

# [2026-08 신설, 14순위] world_browser_window.py의 BURGUNDY 상수와 같은 값
# (#800020) — 두 파일이 서로 import하지 않는 기존 원칙(_fmt_loan_months
# 주석과 동일한 이유, 순환 참조 방지)에 따라 여기도 값만 그대로 복제한다.
BURGUNDY = "#800020"
BROWN = "#8B5A2B"   # 국내 슈퍼컵 전용색


def _fmt_loan_months(total_weeks):
    """주 단위 기간을 '1년', '1년 3개월', '3개월'처럼 사람이 읽는 형태로.
    retire_window.py의 동명 함수와 동일 로직(중복 정의 — import 순환을
    피하려고 각 파일에 독립적으로 둔다)."""
    months = max(1, round(total_weeks / 4.33))
    if months >= 12:
        yrs, rem = divmod(months, 12)
        return f"{yrs}년" if rem == 0 else f"{yrs}년 {rem}개월"
    return f"{months}개월"


def _loan_out_duration_str(entry_list, idx, partner, fallback_sy, fallback_sw):
    """[2026-08 버그수정, 신민용 리포트: "임대 기간이 실제(1년)와 다르게
    2개월로 뜬다"] 원소속팀 행(exit_type='임대')의 시작~종료는 '임대를
    보내기 전까지 원소속팀에 있었던 기간'일 뿐 실제 임대 기간이 아니다 —
    실제 임대 기간은 목적지 팀(partner)에서 뛴 기간이므로, 이 행 뒤에
    나오는 행들 중 팀명이 partner와 일치하는 행을 찾아 그 행의 시작~종료로
    계산한다. 못 찾거나 아직 안 끝났으면 '진행중'."""
    for fut in entry_list[idx + 1:]:
        if fut.get("team_name") == partner:
            fsy = fut.get("start_year", fallback_sy); fsw = fut.get("start_week", 1)
            fey = fut.get("end_year"); few = fut.get("end_week", 52)
            if fey:
                total_weeks = max(1, (fey - fsy) * 52 + (few - fsw))
                return _fmt_loan_months(total_weeks)
            return "진행중"
    return "진행중"


def _loan_in_duration_str(entry_list, idx):
    """[2026-09 버그수정, 신민용 리포트: "임대 간 곳 계약 컬럼에 원소속팀
    계약기간(예: 5년)이 뜨는데, 그 팀에서 실제로 뛰는 기간은 임대기간
    (예: 1년)뿐이니 계약 컬럼에도 임대기간이 떠야 한다"] 임대로 도착한
    쪽(entry_list[idx], in_type=='임대')의 실제 임대 기간을 계산한다.
    단년 임대(대부분)면 이 행 자기 자신의 시작~종료가 곧 전체 임대
    기간이지만, 다년 임대(같은 팀에서 행이 여러 해로 이어지는 경우)일
    수도 있으므로 idx부터 팀명이 같은 행이 이어지는 동안 계속 따라가
    마지막 행의 종료 시점까지를 잰다. 아직 안 끝났으면(연속된 마지막
    행에 end_year가 없으면) '진행중'."""
    first = entry_list[idx]
    team = first.get("team_name")
    sy = first.get("start_year"); sw = first.get("start_week", 1)
    last = first
    for nxt in entry_list[idx + 1:]:
        if nxt.get("team_name") != team:
            break
        last = nxt
    ey = last.get("end_year"); ew = last.get("end_week", 52)
    if not (sy and ey):
        # [2026-10 신민용 요청: "임대 간 기간엔 계약에 '진행중'이 아니라 몇 년 임대인지(1년이면 1년)"]
        # 진행 중인 임대는 예정 기간을 보여준다. 끝난 임대는 아래처럼 실제로 뛴 기간(예: 11개월).
        try:
            from player import my_loan as _ml
            _plan = _ml.planned_loan_text(team_id=first.get("team_id"))
        except Exception:
            _plan = ""
        return _plan or "진행중"
    total_weeks = max(1, (ey - sy) * 52 + (ew - sw))
    return _fmt_loan_months(total_weeks)

# [2026-07 신설, 신민용 리포트: "은퇴창엔 부상/벤치/출전정지로 뜨는데
# 커리어 창(이 파일)엔 여전히 0.0/원문 영어(red_card)로 뜬다"] retire_window.py
# 에서 만든 것과 동일한 결장 라벨 체계를 여기서도 그대로 쓴다 — injury/
# suspension만 완전 결장(스탯 자체가 없음)이고, red_card는 실제로 뛴
# 경기(my_played=1, 스탯도 진짜)라 결장 취급하면 안 된다.
_ABSENCE_LABEL = {"injury": "부상", "suspension": "출전정지"}
_FULL_ABSENCE_REASONS = ("injury", "suspension")


def _career_summary_box(it, center=False, margins=(12, 8, 12, 8)):
    """[2026-12-01 신설] 커리어 요약 상자 하나(game_engine.my_career_summary_items 항목). 위 = 이름(작게), 가운데 = 값
    (크게, 출전은 뒤에 "(선발 N)"을 작게), 아래 = 나눔(A매치·클럽, 작게). 경고·레드카드는 한 상자를 좌·우로 나눈다.
    은퇴 창(retire_window._retire_summary_box)도 같은 모양 — 두 파일은 서로 import하지 않는 원칙이라 따로 둔다."""
    box = QFrame()
    bl = QVBoxLayout(box)
    bl.setContentsMargins(*margins)
    bl.setSpacing(1)
    box.setStyleSheet("background:#252525;border-radius:6px;")
    _al = Qt.AlignmentFlag.AlignCenter if center else (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    if it.get("key") == "cards":
        row = QHBoxLayout()
        row.setSpacing(10)
        for lab, val in (("🟨경고", it.get("yellow", 0)), ("🟥레드카드", it.get("red", 0))):
            col = QVBoxLayout()
            col.setSpacing(1)
            kl = QLabel(lab); kl.setStyleSheet("color:#888;font-size:11px;"); kl.setAlignment(_al)
            vl = QLabel(f"{val}회"); vl.setStyleSheet("color:#00cc44;font-size:15px;font-weight:bold;")
            vl.setAlignment(_al)
            col.addWidget(kl); col.addWidget(vl)
            row.addLayout(col)
        bl.addLayout(row)
        box.setToolTip("전 대회 합산 경고 / 퇴장 횟수")
        return box
    kl = QLabel(it.get("key", "")); kl.setStyleSheet("color:#888;font-size:11px;"); kl.setAlignment(_al)
    _v = it.get("value", "")
    if it.get("key") == "총 출전" and it.get("sub"):
        vl = QLabel(f"{_v}<span style='font-size:11px;font-weight:normal;color:#9ad9a9'> {it['sub']}</span>")
        vl.setTextFormat(Qt.TextFormat.RichText)
    else:
        vl = QLabel(_v)
    vl.setStyleSheet("color:#00cc44;font-size:15px;font-weight:bold;")
    vl.setAlignment(_al)
    bl.addWidget(kl)
    bl.addWidget(vl)
    if it.get("sub") and it.get("key") != "총 출전":
        sl = QLabel(it["sub"]); sl.setStyleSheet("color:#8a8a8a;font-size:10px;"); sl.setAlignment(_al)
        bl.addWidget(sl)
    if it.get("tip"):
        box.setToolTip(it["tip"])
    return box


def _absence_override(m, ncols, rating_col_idx):
    """전체 결장(부상/출전정지)이면 스탯 칸들을 "—"로, 평점 칸을 사유로
    덮어쓸 (col_idx, value) 리스트를 반환한다. red_card·정상 출전·벤치는
    None(덮어쓸 필요 없음 — red_card와 정상 출전은 진짜 스탯을 그대로
    보여주고, 벤치는 호출부에서 별도 처리)."""
    reason = m.get("absence_reason")
    if reason in _FULL_ABSENCE_REASONS:
        label = _ABSENCE_LABEL.get(reason, reason)
        return label
    return None


# 개인 수상으로 분류할 키워드 (trophy_log에 섞여 들어온 발롱도르·MVP 행 식별)
_PERSONAL_AWARD_KEYWORDS = (
    "발롱도르", "야신상", "MVP", "득점왕", "도움왕", "베스트11",
    "골든글러브", "영플레이어", "푸스카스", "사모라",
    "올해의 수비수", "구단 올해의 선수",
)


def _is_personal_award(trophy):
    """trophy_log 한 행이 '개인 수상'인지 판별.

    리그/국제대회 우승은 competition이 '... 우승' / '... 32강 탈락' 형태이고,
    개인 수상은 'MVP (...)' / '발롱도르 (...)' 형태로 적재된다.
    competition 문자열에 개인 수상 키워드가 들어 있으면 개인 수상으로 본다.
    """
    comp = (trophy.get("competition") or "")
    return any(k in comp for k in _PERSONAL_AWARD_KEYWORDS)


# [2026-09 신설, 신민용 요청: "커리어 기록 위에 연도 필터 — 기본은 전체,
# 특정 연도 선택하면 그 해 기록만"] 탭마다 원본 데이터 모양이 달라서
# (단발성 이벤트 vs 팀 재직 기간) 필터 함수를 용도별로 3개 나눈다.
# [2026-12-14 신설, 신민용 확정] 카라바오컵(잉글랜드 리그컵) 표시색 — 세계 기록실·일정과 같은 값.
_CARABAO_COLOR = "#008F5E"


def _filter_by_year(rows, year, key="year"):
    """year=None(전체)이면 그대로, 아니면 row[key]==year인 것만. 트로피/
    개인수상/승강/A매치/컵·챔스류 매치(키는 종류마다 'year' 또는 't_year')
    처럼 "그 해에 일어난 단발 이벤트" 데이터에 공통으로 쓴다."""
    if year is None:
        return rows
    return [r for r in rows if r.get(key) == year]


def _filter_entries_by_year(entries, year):
    """career_entries(팀 재직 기간, start_year~end_year)는 단발 이벤트가
    아니라 기간이므로 별도 처리 — 그 해가 재직 기간에 걸쳐 있으면 포함.
    end_year=0은 "현재도 재직 중"이라는 뜻이라 현재 연도를 상한으로 쓴다."""
    if year is None:
        return entries
    cur_year = get_state().get("current_year") or 0
    out = []
    for e in entries:
        sy = e.get("start_year", 0) or 0
        ey = e.get("end_year", 0) or 0
        if not ey:
            ey = cur_year or sy
        if sy and sy <= year <= ey:
            out.append(e)
    return out


def _filter_injuries_by_year(injuries, year):
    """injury_history는 year 컬럼이 없고 start_date(문자열, 'YYYY-MM-DD')
    만 있어서 앞 4자리로 연도를 추출해 비교한다."""
    if year is None:
        return injuries
    out = []
    for inj in injuries:
        sd = inj.get("start_date") or ""
        if sd[:4].isdigit() and int(sd[:4]) == year:
            out.append(inj)
    return out


STYLE = """
QDialog { background:#1e1e1e; color:#ccc; }
QTabWidget::pane { border:1px solid #333; background:#1e1e1e; }
QTabBar::tab { background:#252525; color:#888; padding:6px 16px; }
QTabBar::tab:selected { background:#1e1e1e; color:#00cc44; border-bottom:2px solid #00cc44; }
QTableWidget { background:#1e1e1e; color:#ccc; gridline-color:#2a2a2a; border:none; font-size:12px; }
QHeaderView::section { background:#252525; color:#888; border:none; padding:4px; }
QTableWidget::item { padding: 4px 8px; }
"""

# [2026-11-29 신민용 확정] 유료로 들어온 행 — 곧장 임대를 나가도 이적란에 들어온 경로와 영입 이적료를
# 우선 표시한다(예전엔 이적/오퍼/구매만 봐서 판매추진·정원 정리 매각·완전 이적은 임대 표시 뒤에 금액이 붙었다).
_PAID_IN_TYPES = ("이적", "오퍼", "구매", "판매추진", "정원 정리 매각", "완전 이적")


class CareerWindow(QDialog):
    def __init__(self, lang="ko", parent=None):
        super().__init__(parent)
        from PyQt6.QtCore import Qt
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setWindowTitle("커리어 기록")
        self.setMinimumHeight(500)
        self.setStyleSheet(STYLE)
        self.lang = lang
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        p = get_player()
        if not p:
            root.addWidget(QLabel("선수 데이터 없음")); return

        hdr = QLabel(f"📋 {p['name']} 커리어 기록")
        hdr.setStyleSheet("color:#00cc44;font-size:15px;font-weight:bold;")
        root.addWidget(hdr)

        from intl_engine import fmt_nationalities, fmt_rep_nationality
        _nats = fmt_nationalities(p) or f"{p.get('flag','')}{p.get('nationality','')}"
        _rep  = fmt_rep_nationality(p)
        nat_lbl = QLabel(f"🌍 국적: {_nats}    ⚽ 대표: {_rep}")
        nat_lbl.setStyleSheet("color:#aaa;font-size:12px;")
        root.addWidget(nat_lbl)

        summary = QHBoxLayout()
        # [2026-12-01 재구성, 신민용 요청] 총 출전(경기·선발) | 총 골(아래 A매치·클럽) | 총 어시 | 총 시즌 | 자산 |
        # 누적 수입 | 경고·레드카드(한 상자 좌·우). 내용은 game_engine.my_career_summary_items(은퇴 창과 같은 내용).
        from game_engine import my_career_summary_items
        for it in my_career_summary_items(p):
            summary.addWidget(_career_summary_box(it))
        root.addLayout(summary)

        conn = get_conn(); c = conn.cursor()
        self._entries  = [dict(r) for r in c.execute("SELECT * FROM career_entries ORDER BY id").fetchall()]
        # trophy_log에는 리그/국제대회 우승뿐 아니라 발롱도르·MVP 같은 개인 수상도
        # 함께 적재된다. 우승 탭에는 '진짜 우승'만 보여야 하므로 개인 수상 행은 제외한다.
        # (개인 수상은 아래 awards 테이블 기반으로 '개인 수상' 탭에서 따로 표시됨)
        # [2026-07 버그+성능 수정] trophy_log를 필터 없이 통째로 읽으면 전 세계
        # 모든 AI 팀의 우승까지 섞여 보이고(기능 버그), 연차가 쌓일수록 창을
        # 여는 속도도 느려진다(log_panel의 game_log와 같은 유형의 문제).
        # get_my_trophies()가 내 재직 기간 기준으로 미리 걸러서 반환한다.
        from game_engine import get_my_trophies
        all_trophies = get_my_trophies()
        self._trophies = [t for t in all_trophies if not _is_personal_award(t)]
        # [2026-12-01 신민용 요청] 국가대표 은퇴·은퇴 취소도 성적에 한 줄씩(기간 | 본인 국가 | 국가대표 | 결과)
        from game_engine import merge_nat_retirement_trophy_rows
        self._trophies = merge_nat_retirement_trophy_rows(self._trophies, p)
        try:
            self._awards = [dict(r) for r in c.execute(
                "SELECT * FROM awards WHERE is_mine=1 ORDER BY year").fetchall()]
        except Exception:
            self._awards = []
        # [2026-11 신민용 요청] 발롱도르 2~30위 순위권도 개인 수상 목록에(수상 건수에는 안 셈)
        from game_engine import merge_ballon_rank_rows
        self._awards = merge_ballon_rank_rows(self._awards)
        # 내가 그 팀에 실제로 있던 기간의 승강 기록 (공용 헬퍼)
        self._promos = get_my_promotions()
        # [2026-08 신설, 부상 시스템 확장 — 커리어 기록] 부상 이력.
        # 최신순 고정(history_id DESC) — "이번 시즌 얼마나 다쳤나"부터
        # 바로 보이는 게 과거 기록부터 스크롤해서 찾는 것보다 자연스럽다.
        self._injuries = [dict(r) for r in c.execute(
            "SELECT * FROM injury_history WHERE player_id=1 ORDER BY history_id DESC"
        ).fetchall()]
        conn.close()

        import intl_engine
        self._intl_ms = intl_engine.get_my_intl_matches()
        self._qual_ms = intl_engine.get_my_qual_matches()

        from competition import champions_engine
        self._cl_ms = champions_engine.get_my_cl_matches()

        from competition import europa_engine
        self._el_ms = europa_engine.get_my_el_matches()

        from competition import conference_engine
        self._ecl_ms = conference_engine.get_my_ecl_matches()

        # [2026-08 신설, 14순위] 슈퍼컵 — 위와 완전히 같은 패턴(_champions_tab
        # 재사용). 연 1회·4팀뿐이라 대부분의 커리어에선 0경기로 나오는 게
        # 정상이다.
        from competition import super_cup_engine
        self._sc_ms = super_cup_engine.get_my_sc_matches()

        # [2026-09 신설] 국내 슈퍼컵 — 위 슈퍼컵과 이름 패턴만 다르고 완전히
        # 같은 방식(get_my_matches(cfg) 재사용, _champions_tab 그대로).
        from competition import domestic_super_cup_engine
        self._dsc_ms = domestic_super_cup_engine.get_my_domestic_sc_matches()

        from competition import cup_engine
        self._cup_ms = cup_engine.get_my_cup_matches()
        from competition import lower_cup_engine
        self._lc_ms = lower_cup_engine.get_my_lower_cup_matches()
        # [2026-12-14 신설, 신민용 확정: "선수 커리어에도 카라바오컵은 국내컵에 같이"] 카라바오컵 경기 —
        # 컵대회 탭 안에 국내컵 경기와 함께(대회 칸은 #008F5E).
        try:
            from competition import carabao_engine
            self._kb_ms = carabao_engine.get_my_carabao_matches()
        except Exception:
            self._kb_ms = []

        from competition import club_world_cup_engine
        self._cwc_ms = club_world_cup_engine.get_my_cwc_matches()

        from competition import promotion_playoff_engine
        self._po_ms = promotion_playoff_engine.get_my_po_matches()
        self._p = p

        # [2026-09 신설, 신민용 요청: "커리어 기록 위에 연도 필터 — 기본은
        # 전체, 연도 직접 입력하거나 화살표로 위아래 가능하게, 우측에
        # 전체 버튼"] 세계 축구 기록실 파워랭킹 탭(pr_year_spin)과 똑같은
        # 패턴 — 콤보박스 드롭다운 대신 QSpinBox(직접 입력+화살표)를 쓴다.
        # "전체" 상태는 QSpinBox.specialValueText로 표현한다 — 범위의
        # 최솟값(실제 기록 최소 연도-1)일 때만 숫자 대신 "전체" 문자를
        # 보여주는 Qt 표준 기능이라, 별도 플래그 없이 스핀박스 값 하나가
        # 곧 필터 상태의 유일한 출처가 된다. "전체" 버튼은 스핀박스를 그
        # 최솟값으로 되돌리기만 하면 되므로(valueChanged가 알아서
        # _populate_tabs를 다시 부름) 로직 중복이 없다.
        filt_row = QHBoxLayout()
        filt_lbl = QLabel("연도")
        filt_lbl.setStyleSheet("color:#888;font-size:12px;")
        _years = self._collect_available_years()  # 최신순 정렬돼 있음
        if _years:
            _min_y, _max_y = _years[-1], _years[0]
        else:
            _min_y = _max_y = get_state().get("current_year") or 2000
        self._year_spin = QSpinBox()
        self._year_spin.setRange(_min_y - 1, _max_y)
        self._year_spin.setSpecialValueText("전체")
        self._year_spin.setValue(_min_y - 1)
        self._year_spin.setStyleSheet(
            "QSpinBox { background:#252525; color:#ccc; border:1px solid #444;"
            " border-radius:4px; padding:4px 8px; min-width:70px; }")
        self._year_spin.valueChanged.connect(self._on_year_filter_changed)
        self._year_all_btn = QPushButton("전체")
        self._year_all_btn.setToolTip("연도 필터 해제 — 전체 기간 표시")
        self._year_all_btn.clicked.connect(
            lambda: self._year_spin.setValue(self._year_spin.minimum()))
        filt_row.addWidget(filt_lbl)
        filt_row.addWidget(self._year_spin)
        filt_row.addWidget(self._year_all_btn)
        filt_row.addStretch()
        root.addLayout(filt_row)

        self._tabs = QTabWidget()
        self._populate_tabs(None)
        root.addWidget(self._tabs)

        # [2026-08 신설, 신민용 요청: "커리어 기록이 없으면 창이 제일
        # 작게 뜨는데, 창 기본 크기를 위에 탭 버튼들 크기에 맞춰달라"]
        # 커리어 데이터가 거의 없는 캐릭터(막 시작한 선수 등)는 각 탭
        # 내용이 "기록 없음" 한 줄뿐이라 Qt가 다이얼로그를 아주 작게
        # 잡는데, 그러면 탭 버튼 12개(팀 이력~승강 플레이오프)가 한 줄에
        # 안 들어가서 두 줄로 줄바꿈되며 뭉개져 보인다. 탭 바가 실제로
        # 필요로 하는 폭(sizeHint)을 그대로 다이얼로그 최소 폭으로 잡아서,
        # 데이터가 얼마나 있든 탭 버튼 한 줄은 항상 안 깨지게 한다.
        _tabbar_w = self._tabs.tabBar().sizeHint().width()
        self.setMinimumWidth(max(900, _tabbar_w + 40))
        self._tabs.currentChanged.connect(lambda: self._fit_width())

        btn = QPushButton("닫기")
        btn.setStyleSheet("background:#2a2a2a;color:#ccc;border:1px solid #444;"
                          "border-radius:4px;padding:6px;")
        btn.clicked.connect(self.close)
        root.addWidget(btn)
        self.adjustSize()

    def _collect_available_years(self):
        """연도 필터 스핀박스의 범위(최소~최대) 산정에 쓸 연도 목록 —
        실제로 뭔가 기록이 있는 연도만 최신순으로. 팀 재직 기간
        (career_entries)은 그 기간 전체(start_year~end_year, 진행중이면
        현재 연도까지)를 펼쳐 담고, 나머지(트로피/개인수상/승강/A매치/
        컵·챔스류 매치)는 단발 이벤트라 year(또는 t_year) 값 하나만
        담는다. 부상은 start_date 앞 4자리."""
        years = set()
        cur_year = get_state().get("current_year") or 0
        for e in self._entries:
            sy = e.get("start_year", 0) or 0
            ey = e.get("end_year", 0) or 0
            if not ey:
                ey = cur_year or sy
            if sy and ey and sy <= ey:
                years.update(range(sy, ey + 1))
        for rows, key in (
            (self._trophies, "year"), (self._awards, "year"), (self._promos, "year"),
            (self._intl_ms, "year"), (self._qual_ms, "year"), (self._po_ms, "year"),
            (self._cl_ms, "t_year"), (self._el_ms, "t_year"), (self._ecl_ms, "t_year"),
            (self._sc_ms, "t_year"), (self._dsc_ms, "t_year"),
            (self._cup_ms, "t_year"), (self._lc_ms, "t_year"),
            (self._cwc_ms, "t_year"),
        ):
            for r in rows:
                y = r.get(key)
                if y:
                    years.add(y)
        for inj in self._injuries:
            sd = inj.get("start_date") or ""
            if sd[:4].isdigit():
                years.add(int(sd[:4]))
        # [2026-12-04 ③] 가상 유스 재적 연도도 필터 범위에 넣는다(my_youth_history 조회만).
        try:
            from youth import my_youth as _MYV
            for _y in _MYV.career_youth_rows():
                _ey = _y["end_year"] or cur_year or _y["start_year"]
                if _y["start_year"] and _y["start_year"] <= _ey:
                    years.update(range(_y["start_year"], _ey + 1))
        except Exception:
            pass
        return sorted(years, reverse=True)

    def _on_year_filter_changed(self, value):
        year = None if value <= self._year_spin.minimum() else value
        self._populate_tabs(year)
        self._fit_width()

    def _populate_tabs(self, year):
        """연도 필터(year=None이면 전체) 적용해 탭 내용을 다시 채운다.
        QTabWidget 자체는 재사용하고 내용물만 지웠다 다시 채운다 — 필터를
        바꿀 때마다 다이얼로그 전체를 새로 만들 필요는 없다. _make_table이
        쌓아두는 _all_tables도 매번 리셋해야 한다(안 그러면 이전 필터에서
        만든, 이미 탭에서 떨어져나간 표까지 _finalize_tables가 계속
        다시 리사이즈 계산하게 된다). 탭이 바뀌어도 가능하면 같은 탭이
        선택된 채로 유지되도록 탭 제목(카운트 숫자 제외)으로 복원한다."""
        cur_title = (self._tabs.tabText(self._tabs.currentIndex()).split(" (")[0]
                     if self._tabs.count() else None)
        self._tabs.clear()
        self._all_tables = []
        p = self._p

        entries  = _filter_entries_by_year(self._entries, year)
        trophies = _filter_by_year(self._trophies, year)
        awards   = _filter_by_year(self._awards, year)
        promos   = _filter_by_year(self._promos, year)
        injuries = _filter_injuries_by_year(self._injuries, year)

        self._tabs.addTab(self._team_tab(entries, year),  "팀 이력")
        self._tabs.addTab(self._club_totals_tab(entries), "전체 이력")
        self._tabs.addTab(self._trophy_tab(trophies), f"성적 ({len(trophies)})")
        self._tabs.addTab(self._award_tab(awards),
                          f"개인 수상 ({sum(1 for a in awards if not a.get('is_ballon_rank'))})")
        self._tabs.addTab(self._promo_tab(promos),  f"승강 ({len(promos)})")
        self._tabs.addTab(self._injury_tab(injuries), f"부상 이력 ({len(injuries)})")

        intl_ms = _filter_by_year(self._intl_ms, year)
        self._tabs.addTab(self._intl_tab(intl_ms, p, year=year), f"국제전 ({len(intl_ms)})")

        # [기존 동작 유지] 국제전(예선) 탭은 "커리어 통틀어 예선 출전이
        # 한 번도 없으면" 아예 숨긴다 — 연도 필터로 그 해에 0건이 된
        # 것과는 다른 경우이므로, 탭 존재 여부는 필터 이전(self._qual_ms)
        # 기준으로, 탭 안의 내용/카운트만 필터링한다.
        if self._qual_ms:
            qual_ms = _filter_by_year(self._qual_ms, year)
            self._tabs.addTab(self._intl_tab(qual_ms, p, year=year),
                               f"국제전(예선) ({len(qual_ms)})")

        cl_ms = _filter_by_year(self._cl_ms, year, key="t_year")
        self._tabs.addTab(self._champions_tab(cl_ms, p, year=year), f"챔피언스 ({len(cl_ms)})")

        el_ms = _filter_by_year(self._el_ms, year, key="t_year")
        self._tabs.addTab(self._champions_tab(el_ms, p, history_table="el_history",
                                               label="유로파리그", icon="🥈", color="#F28C28",
                                               year=year),
                           f"유로파 ({len(el_ms)})")

        ecl_ms = _filter_by_year(self._ecl_ms, year, key="t_year")
        self._tabs.addTab(self._champions_tab(ecl_ms, p, history_table="ecl_history",
                                               label="컨퍼런스리그", icon="🥉", color="#A3C940",
                                               year=year),
                           f"컨퍼런스 ({len(ecl_ms)})")

        sc_ms = _filter_by_year(self._sc_ms, year, key="t_year")
        self._tabs.addTab(self._champions_tab(sc_ms, p, history_table="sc_history",
                                               label="슈퍼컵", icon="🏵", color=BURGUNDY,
                                               year=year),
                           f"슈퍼컵 ({len(sc_ms)})")

        # [2026-09 신설] 국내 슈퍼컵 — 위 슈퍼컵과 완전히 같은 패턴(색만 BROWN).
        dsc_ms = _filter_by_year(self._dsc_ms, year, key="t_year")
        self._tabs.addTab(self._champions_tab(dsc_ms, p, history_table="domestic_sc_history",
                                               label="국내 슈퍼컵", icon="🟤", color=BROWN,
                                               year=year),
                           f"국내슈퍼컵 ({len(dsc_ms)})")

        cup_ms = _filter_by_year(self._cup_ms, year, key="t_year")
        kb_ms = _filter_by_year(self._kb_ms, year)      # [2026-12-14] 카라바오컵(경기 dict의 연도 키는 "year")
        self._tabs.addTab(self._cup_tab(cup_ms, year=year, kb_matches=kb_ms),
                          f"컵대회 ({len(cup_ms) + len(kb_ms)})")

        lc_ms = _filter_by_year(self._lc_ms, year, key="t_year")
        self._tabs.addTab(self._lower_cup_tab(lc_ms, year=year), f"3부·4부컵 ({len(lc_ms)})")

        # [기존 동작 유지] 클럽 월드컵도 국제전(예선)과 같은 원칙 —
        # 커리어 통틀어 한 번도 없으면 탭 자체를 숨긴다.
        if self._cwc_ms:
            cwc_ms = _filter_by_year(self._cwc_ms, year, key="t_year")
            self._tabs.addTab(self._cwc_tab(cwc_ms, year=year), f"클럽 월드컵 ({len(cwc_ms)})")

        po_ms = _filter_by_year(self._po_ms, year)
        # [2026-07 버그수정, 신민용 리포트: "컵대회(0)/챔피언스(0)처럼
        # 승강전(0) 탭이 안 뜬다"] 클럽월드컵(4년에 한 번뿐)처럼 조건부로
        # 숨기면 안 된다 — 승강 PO는 매년 누구에게나 열릴 수 있는 흔한
        # 가능성이라 컵대회/챔피언스와 같은 급으로, 0건이어도 항상 탭을
        # 보여줘야 "이번엔 왜 안 걸렸지"가 아니라 "0건 = 안 걸렸구나"로
        # 명확히 보인다.
        self._tabs.addTab(self._po_tab(po_ms, p), f"⚖ 플레이오프 ({len(po_ms)})")

        # [2026-08 성능수정] 위 탭들이 만든 모든 표에 이제서야 한 번만
        # ResizeToContents를 건다 — _make_table 주석 참고.
        self._finalize_tables()

        if cur_title:
            for i in range(self._tabs.count()):
                if self._tabs.tabText(i).split(" (")[0] == cur_title:
                    self._tabs.setCurrentIndex(i)
                    break

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_width()

    def _fit_width(self):
        w = self._tabs.currentWidget()
        if not w: return
        tbls = w.findChildren(QTableWidget)
        if not tbls: return
        tbl = tbls[0]
        total_w = sum(tbl.columnWidth(i) for i in range(tbl.columnCount())) + 60
        self.resize(max(700, min(1600, total_w)), self.height())

    def _make_table(self, rows, cols):
        tbl = QTableWidget(rows, len(cols))
        tbl.setHorizontalHeaderLabels(cols)
        tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tbl.verticalHeader().setVisible(False)
        # [2026-08 성능수정, 신민용 리포트: "커리어가 화려해질수록(경기/
        # 수상 기록이 많을수록) 커리어창이 렉걸린다"] 여기서 바로
        # ResizeToContents를 걸면, 이 표를 채우는 각 탭 메서드가 뒤이어
        # 부르는 setItem() 수백~수천 번(경기 기록이 많은 탭일수록 더
        # 많음)마다 그 컬럼 폭을 다시 계산한다 — 행이 늘어날수록 이
        # 재계산이 누적돼 체감 렉으로 이어진다. 지금은 가벼운 기본
        # (Interactive) 모드로만 두고 이 표를 리스트에 등록해뒀다가,
        # _build()가 모든 탭의 데이터를 다 채운 맨 끝에서 딱 한 번만
        # ResizeToContents로 전환한다(_finalize_tables 참고) — 최종
        # 화면(컬럼 폭)은 완전히 동일하고, "행마다 반복 계산" →
        # "한 번만 계산"으로 바뀔 뿐이다.
        if not hasattr(self, "_all_tables"):
            self._all_tables = []
        self._all_tables.append(tbl)
        return tbl

    def _finalize_tables(self):
        """_make_table로 만든 모든 표에 ResizeToContents를 한 번에
        적용 — _build() 끝에서 1회만 호출한다."""
        for tbl in getattr(self, "_all_tables", []):
            for i in range(tbl.columnCount()):
                tbl.horizontalHeader().setSectionResizeMode(
                    i, QHeaderView.ResizeMode.ResizeToContents)

    def _set(self, tbl, r, c, v, color=None):
        item = QTableWidgetItem(str(v))
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        if color: item.setForeground(QColor(color))
        tbl.setItem(r, c, item)

    def _team_tab(self, entries, year=None):
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0,0,0,0)
        # [2026-12-04 ③] 가상 유스 경력(my_youth_history, 조회만)을 프로 경력 사이에 시작 시점 순으로 끼워 보여준다.
        # career_entries는 건드리지 않는다 — 유스 줄은 출전·기록 칸이 모두 "—".
        from youth import my_youth as _MYV
        try:
            _y_all = _MYV.career_youth_rows()
        except Exception:
            _y_all = []
        _yrows = _MYV.youth_rows_in_year(_y_all, year)
        if not entries and not _yrows:
            lay.addWidget(QLabel("기록 없음")); return w

        # [2026-07 재수정, 신민용 리포트: "세리에 A인데 국가가 브라질로
        # 뜬다"] league_name(문자열)만으로 조회하면 이탈리아 세리에 A와
        # 브라질 세리에 A(브라질레이랑 통칭)처럼 리그명이 같은 나라가
        # 있을 때 엉뚱한 나라가 캐시에 박힌다 — team_id로 직접 조회.
        conn = get_conn()
        c = conn.cursor()
        team_country = {}
        for e in entries:
            tid = e.get("team_id")
            if tid and tid not in team_country:
                row = c.execute("""SELECT cn.flag, cn.name as cname
                                   FROM teams t JOIN leagues l ON t.league_id=l.id
                                   JOIN countries cn ON l.country_id=cn.id
                                   WHERE t.id=? LIMIT 1""", (tid,)).fetchone()
                team_country[tid] = f"{row['flag']} {row['cname']}" if row else ""
        conn.close()

        # 선수의 현재 포지션 그룹에 맞춰 '지표 칸'을 다르게 구성한다.
        #   공통: 기간/포지션/국가/리그/팀명/연봉/출전 ... 평균평점/팀순위/승무패/계약/이적
        #   중간 지표 칸만 그룹별로 교체.
        from constants import position_group
        _mypos = get_player().get("position", "")
        _grp = position_group(_mypos)
        if _grp == "GK":
            stat_cols = ["골","어시","선방","실점","선방률","CS"]
        elif _grp == "DEF":
            stat_cols = ["골","어시","무실점","차단","패스%","평점기여"]
        elif _mypos in ("CM","CDM","CAM"):
            stat_cols = ["골","어시","기회창출","패스%","차단","드리블"]
        else:  # 공격수/윙어
            stat_cols = ["골","어시","슈팅","유효","기회창출","드리블"]
        cols = (["기간", "나이", "포지션", "국가", "리그", "팀명", "연봉", "출전"]
                + stat_cols
                + ["평균평점","팀순위","승무패","🟨","🟥","계약","이적"])

        # 이슈3: 1~4주차 이적 노이즈만 숨김 (4주 이하 머문 0경기 항목)
        # 여름 이적시장(37주~) 입단처럼 경기 없이 보낸 정상 재직 기간은 표시
        def _is_empty_short(e):
            # [버그수정 2026-07, 신민용 리포트: "시즌 시작 전에 바로
            # 이적하면 원래 있던 팀이 커리어에서 아예 안 보인다"] 이
            # 필터는 원래 '같은 재직의 스퓨리어스 중복 행'(이벤트 없이
            # 잔류만 하는데 실수로 새 행이 또 생기는 버그, transfer_type=
            # '')을 숨기려는 목적이었다. 그런데 진짜 이적/입단/오퍼
            # 이벤트(transfer_type이 채워짐)로 생긴 항목도 우연히 기간이
            # 짧으면(0경기) 똑같이 걸러져서, "2001-01-01 입단 → 01-15
            # 오퍼로 즉시 이적" 같은 정상적인 실제 기록까지 함께
            # 사라졌다. transfer_type이 실제로 채워져 있으면(진짜
            # 이벤트) 기간과 무관하게 항상 보여준다.
            if e.get("transfer_type"):
                return False
            if e.get("end_year", 0) == 0:  return False  # 현재 팀
            if e.get("matches", 0) != 0:   return False
            sy = e.get("start_year", 0); ey = e.get("end_year", 0)
            sw = e.get("start_week", 1); ew = e.get("end_week", 0)
            return sy == ey and (ew - sw) <= 4

        visible = [e for e in entries if not _is_empty_short(e)]
        _order = _MYV.merge_order(visible, _yrows)
        _rowpos = {i: r for r, (k, i) in enumerate(_order) if k == "pro"}
        tbl = self._make_table(len(_order), cols)
        # [2026-08 신설, 15순위, 신민용 요청: "팀 이력/전체 이력에 나이도
        # 표시 — 2028~2031 | FC 서울 | 21~24세처럼"] birth_year가 이미
        # my_player에 저장돼 있으므로(create_player 시점에 시작연도-
        # 시작나이로 계산해 저장) 그 해의 나이는 year-birth_year로 바로
        # 계산 가능하다 — 별도 나이 이력 테이블이 필요 없다.
        _birth_year = get_player().get("birth_year")
        prev_team = None
        for i, e in enumerate(visible):
            rc  = e.get("season_rating_cnt", 0)
            rs  = e.get("season_rating_sum", 0) or e.get("avg_rating", 0)
            avg = round(rs/rc, 1) if rc > 0 else (round(float(rs), 1) if rs else "—")
            # 출전이 없으면(여름 이적시장 입단 등) 팀 순위·승무패는 그 선수의
            # 성적이 아니므로 — 로 표시 (안 뛴 경기의 팀 기록을 본인 기록처럼
            # 보여주지 않도록)
            if e.get("matches", 0) > 0:
                wdl       = f"{e.get('wins',0)}승{e.get('draws',0)}무{e.get('losses',0)}패"
                # [2026-07 신설, 신민용 요청] "12위" 대신 "12위/18팀"으로.
                from game_engine import league_total_teams_by_name, career_rank_text
                rank_disp = career_rank_text(e, league_total_teams_by_name(e.get("league_name", "")))
            else:
                wdl       = "—"
                rank_disp = "—"

            sy = e.get("start_year", ""); sw = e.get("start_week", 1)
            ey = e.get("end_year", 0);    ew = e.get("end_week", 0)

            from constants import week_to_iso_date_str, week_to_iso_date_str_end
            start_str = week_to_iso_date_str(sy, sw) if sy else ""
            if ey == 0:
                period = f"{start_str} ~ 현재"
            else:
                # 실제 종료 주차를 그대로 표시. (예전엔 37주 이상이면 무조건 52로
                # 뭉개서, 44주에 이적해도 '52주'로 잘못 보였다.) 50주 이상만
                # 시즌 끝까지 채운 것으로 보고 52로 정리.
                ew_disp = 52 if ew >= 50 else ew
                end_str = week_to_iso_date_str_end(ey, ew_disp)
                period = f"{start_str} ~ {end_str}"

            # [2026-08 신설, 15순위] 나이 — 시작 연도/(진행중이면 현재
            # 연도 또는 종료 연도) 각각의 나이를 birth_year로 계산해서,
            # 같으면 "21세" 하나만, 다르면 "21~24세" 범위로 보여준다.
            if _birth_year and sy:
                _age_end_year = ey if ey else get_state().get("current_year", sy)
                age_start = sy - _birth_year
                age_end = _age_end_year - _birth_year
                age_str = f"{age_start}세" if age_start == age_end else f"{age_start}~{age_end}세"
            else:
                age_str = "—"

            pos   = e.get("position","")
            sv  = e.get("saves", 0)
            ga  = e.get("goals_against", 0)
            total_shots = sv + ga
            save_rate = f"{round(sv/total_shots*100,1)}%" if total_shots > 0 else "—"
            _pac = e.get("pass_acc", 0)
            pac_str = f"{round(_pac*100)}%" if _pac else "—"

            # 테이블 컬럼 세트(stat_cols)에 맞춰 각 지표 칸 값을 매핑.
            # 그 행 선수가 안 하는 지표는 "—".
            _val_map = {
                "골":      str(e.get("goals", 0)),
                "어시":    str(e.get("assists", 0)),
                "선방":    str(sv) if pos == "GK" else "—",
                "실점":    str(ga) if pos == "GK" else "—",
                "선방률":  save_rate if pos == "GK" else "—",
                "CS":      str(e.get("clean_sheets", 0)),
                "무실점":  str(e.get("clean_sheets", 0)),
                "차단":    str(e.get("blocks", 0)),
                "패스%":   pac_str,
                "평점기여": str(round(e.get("avg_rating", 0), 1)) if e.get("avg_rating") else "—",
                "기회창출": str(e.get("key_passes", 0)),
                "드리블":  str(e.get("dribbles", 0)),
                "슈팅":    str(e.get("shots", 0)),
                "유효":    str(e.get("shots_on", 0)),
            }
            stat_vals = [_val_map.get(sc, "—") for sc in stat_cols]
            # [2026-07 신설, 신민용 요청: "연봉까지만 뜨고 출전 이런거 다
            # 빈칸으로"] 출전 0경기(방금 입단/이적해서 아직 안 뛴 경우)면
            # 세부 스탯을 전부 "—"로 덮어쓴다 — 숫자 0은 "0경기 뛰고
            # 0골 넣었다"처럼 보이지만, 실제로는 "아직 데이터 없음"이
            # 맞는 의미라서 구분한다.
            if e.get("matches", 0) == 0:
                stat_vals = ["—"] * len(stat_vals)

            tn = e.get("team_name","")
            ln = e.get("league_name","")
            country_str = team_country.get(e.get("team_id"), "")
            league_str  = f"{ln} ({e.get('tier','')}부)"

            c_yrs  = e.get("contract_years", 0)
            in_type  = e.get("transfer_type", "입단")   # 들어온 경로
            exit_t   = e.get("exit_type", "")            # 나간 경로
            # [2026-07 신설, 신민용 리포트: "2001년은 입단, 2002년은 팔려서
            # 왔다는 표시가 맞는듯 아님 구매라고 표시하던가"] "팔림"은 원래
            # '그 팀에서 방출성으로 팔려 나갔다'는 뜻(나간 쪽 관점)인데,
            # 들어온 경로에도 똑같이 "팔림"이 찍히면 이 팀에 입단할 때도
            # "팔렸다"는 것처럼 보여 헷갈린다. 들어온 경로가 강제이적(팔림)
            # 이면 "구매"로 구분한다 — 나간 경로 쪽 "팔림" 표기(빨간 강조
            # 포함)는 그대로 둔다.
            if in_type == "팔림":
                in_type = "구매"
            # [2026-08 신설, 신민용 지적: "2001년 팔림 표시는 안 뜨고 2002년
            # 구매만 뜨는게 맞는듯"] 강제이적(팔림)은 나가는 팀 행(exit_t)과
            # 들어오는 팀 행(in_type→"구매") 양쪽에 다 찍혀서 같은 사건이
            # 두 번 보였다 — 들어오는 쪽 "구매"만 남기고, 나가는 쪽은 exit_t가
            # "팔림"일 때만 없는 것처럼 취급해 그 행 자체의 in_type(원래
            # 어떻게 이 팀에 왔는지)으로 대체한다. 다른 나간 경로(방출/이적/
            # 계약만료)는 그대로 우선 표시한다.
            # [2026-10 신민용 요청: "입대는 이전 구단 줄이 아니라 새 구단(군팀) 줄에 — 2010 대구 → 2011 입대면
            # 2011년에만 입대"] 입대도 팔림처럼 떠나는 구단 줄에서는 숨긴다(군팀 줄의 들어온 경로 "입대"로만 보임).
            _exit_disp = "" if exit_t in ("팔림", "입대") else exit_t
            # [2026-10 신민용 요청: "군대 갔다 오면 이적: 전역"] 제대도 입대처럼 떠나는 군팀 줄에선 숨기고
            # 돌아간 팀 줄(들어온 경로 "제대" → "전역")에만 보인다. 제대 후 FA라 다음 줄이 없으면 군팀 줄에 남긴다.
            if exit_t == "제대" and i + 1 < len(visible) and visible[i + 1].get("transfer_type") == "제대":
                _exit_disp = ""
            # [2026-08 버그수정, 신민용 리포트: "유료로 들어왔다가 곧장 임대
            # 나간 경우, 임대 표시가 이적료 표시를 덮어써서 이적료가 아예
            # 안 보인다"] exit_t가 "임대"인데 이 행 자체가 유료로 들어온
            # 행(이적/오퍼/구매 + 실제 이적료 있음)이면, 들어온 이유(이적료
            # 포함)를 우선한다 — 임대 나간 사실은 받는 팀 행에 "임대(진행중)"
            # 으로 이미 뜨니 여기서 또 보여줄 필요가 없다.
            if (exit_t == "임대" and in_type in _PAID_IN_TYPES
                    and e.get("transfer_fee", 0)):
                _exit_disp = ""
                exit_t = ""
            # 이적란: 나간 경로가 있으면 그걸 우선 표시(방출/이적/계약만료),
            # 없으면(재직 중이거나 정상, 또는 팔림으로 나간 경우) 들어온 경로 표시
            t_type = _exit_disp if _exit_disp else in_type
            # [2026-07 재수정, 신민용 지적: "임대(2003)이 아니라 임대(임대기간)로,
            # 계약엔 임대보낸 팀 계약 기간을 그대로 가져가는 게 맞다"]
            # 계약 컬럼은 다시 원소속팀 계약년수(c_yrs)를 그대로 보여주고
            # (임대는 새 계약이 아니라 원소속팀 계약을 유지한 채 팀만 옮기는
            # 것이므로), 대신 "이적" 컬럼 쪽에 실제 임대 기간(개월/년)을
            # "임대(N개월)"처럼 표기한다.
            if in_type == "임대" and exit_t in ("", "임대 종료"):
                # [2026-10 신민용 요청: "이적 표시는 임대만 — OO에서 임대(11개월) 후 복귀 같은 변화 필요 없다"]
                # 임대로 온 팀 줄은 진행 중이든 끝났든 "임대"만. 기간은 계약 칸에 있다.
                t_type = "임대"
            elif t_type in ("임대", "임대 종료"):
                # [2026-07 재수정, 신민용 지적: "임대(1년)/임대 종료(1년)만
                # 뜨면 어느 팀으로 갔는지/어디로 복귀했는지 안 보인다"]
                # exit_type='임대'(원소속팀에서 떠나는 행)는 도착지 팀명을
                # 붙여 "OO에 임대(N개월)"로, exit_type='임대 종료'(임대처에서
                # 떠나는 행)는 기간 표기 없이 "OO 복귀"로 표시한다 — 임대가
                # '끝났다'는 사실보다 '어디로 돌아갔는지'가 의미 있는 정보다.
                _partner = e.get("loan_partner_team", "") or ""
                if t_type == "임대 종료":
                    # [2026-08 버그수정, 신민용 리포트: "임대 온 것도 표시해야
                    # 한다"] 이 행 자체가 임대처에서 뛴 기간이라 이 행의
                    # 시작~종료가 곧 실제 임대 기간이다 — "OO 복귀"만
                    # 보여주지 말고 어디서 얼마나 임대로 왔었는지도 같이
                    # 보여준다.
                    if ey:
                        dur = _fmt_loan_months(max(1, (ey - sy) * 52 + (ew - sw)))
                        t_type = f"{_partner}에서 임대({dur}) 후 복귀" if _partner else f"임대({dur}) 후 복귀"
                    else:
                        t_type = f"{_partner} 복귀" if _partner else "복귀"
                else:
                    # [2026-08 버그수정, 신민용 리포트: "임대 기간이
                    # 실제(1년)와 다르게 2개월로 뜬다"] 이 행(원소속팀)의
                    # 시작~종료는 임대 가기 전 원소속팀 재직 기간일 뿐이라
                    # 부정확하다 — 목적지 팀에서 뛴 실제 기간(뒤에 나오는
                    # 그 팀 행)으로 계산한다.
                    dur = _loan_out_duration_str(visible, i, _partner, sy, sw)
                    t_type = f"{_partner}에 임대({dur})" if _partner else f"임대({dur})"
            if t_type == "제대":   # [2026-10 신민용 요청] 군대 갔다 오면 이적 칸은 "전역"
                t_type = "전역"
            # [2026-07 신설] 이적료 표시 — transfer_type/exit_type(어떻게
            # 왔는지)과 별개 축인 transfer_fee(얼마에 왔는지)를 괄호로
            # 덧붙인다. transfer_fee는 실제 "이적"(유료 이적) 행에만
            # 0보다 큰 값이 저장돼 있고, 그 외(입단/FA/임대/연장/같은 팀
            # 재직 중 행)는 자연히 0이라 별도 블랭크 규칙 없이 조건 하나로
            # 충분하다(계약 컬럼처럼 팀 변경 여부를 따로 볼 필요 없음).
            _fee = e.get("transfer_fee", 0)
            if _fee:
                t_type = f"{t_type} ({fmt_money(_fee)})"
            cur_team = e.get("team_name", "")

            # 계약 컬럼: 팀 변경 또는 연장 시에만 년수 표시
            # [2026-07 신설, 신민용 지적: "커리어 UI에도 임대 처리했나"]
            # 임대는 원소속팀 계약(연봉·계약년수·contract_end_year)을 그대로
            # 유지한 채 팀만 임시로 옮기는 것이므로, 계약 컬럼엔 다른 팀
            # 이적/입단과 동일하게 원소속팀 계약 년수를 그대로 보여준다
            # (신민용 지적: "계약에는 임대보낸 팀 계약 기간을 그대로 가는
            # 게 맞다" — 임대처와 새로 계약을 맺은 것처럼 보이지 않도록
            # 별도 문구로 덮어쓰지 않는다).
            #
            # [2026-09 재수정, 신민용 리포트: "임대 기간도 어차피 임대
            # 보낸 팀의 계약기간과 같으니, 5년 이런게 뜨는 게 아니라
            # 임대 기간(1년) 이게 떠야 한다"] 위 결정을 뒤집는다 — 임대
            # 목적지 팀 행(in_type=='임대')에 원소속팀의 총 계약년수(예:
            # 5년)를 그대로 보여주면, 실제로는 그 팀에서 1년만 뛰는데도
            # 마치 그 팀과 5년 계약을 맺은 것처럼 읽힌다. 계약 컬럼은
            # 이제 "이 행의 팀에서 실제로 뛰는 기간"을 뜻하도록 통일해,
            # 임대 목적지 행에는 실제 임대 기간(_loan_in_duration_str)을
            # 보여준다. 원소속팀 쪽 계약년수는 여전히 "이적" 컬럼의
            # "OO에 임대(N년)" 표기와, 임대 간 곳이 아닌 다른 모든 행
            # (입단/이적/연장/복귀)의 계약 컬럼에 그대로 남아 있다.
            if in_type == "임대":
                c_str = _loan_in_duration_str(visible, i)
                prev_team = cur_team
            elif in_type in ("임대 복귀", "제대", "진급", "강등"):
                # [2026-10 신민용 요청: "임대 복귀 후 계약에 5년이 다시 뜨면 새로 5년 계약한 것처럼 보인다 — -로"]
                # 복귀·전역은 새 계약이 아니라 원 소속 계약이 이어지는 것(계약 기간은 그동안에도 흘렀다).
                # 진급·강등도 입대 때의 복무 2년이 이어질 뿐이다.
                c_str = "—"
            elif in_type == "입대":
                # 입대 줄은 원 소속 계약 유지 여부와 무관하게 복무 기간(2년) — 계약 유지면 c_yrs가 원래 계약년수다.
                from constants import MILITARY_SERVICE_YEARS as _MSY
                c_str = f"{_MSY}년"
            elif i == 0 or cur_team != entries[i-1].get("team_name"):
                # 팀이 바뀌었거나 첫 행(임대 아닌 정상 이적/입단) → 계약년수 표시
                c_str = f"{c_yrs}년" if c_yrs else "—"
                prev_team = cur_team
            elif in_type in ("연장", "완전 이적") or t_type == "연장":  # [2026-10] 임대 후 완전 이적 = 같은 팀 새 계약
                # 같은 팀에서 연장 (연장 년수 표시)
                c_str = f"{c_yrs}년" if c_yrs else "—"
            else:
                # 같은 팀 계속 (대시)
                c_str = "—"
            # [2026-07 추가] 리그마다 팀 수·다전제가 달라 풀시즌 경기 수가
            # 14~58경기로 다 다르다 — "출전 26"만 보면 시즌을 거의 다 뛴
            # 건지 절반만 뛴 건지 알 수 없어서, 그 리그의 풀시즌 경기 수를
            # 분모로 같이 보여준다("26/38"). 못 찾으면(리그명 매칭 실패 등)
            # 그냥 숫자만 표시.
            from game_engine import team_matches_played_in_window
            _total_g = team_matches_played_in_window(e.get("team_id", 0), ln, sy, sw, ey, ew)
            # [2026-11 신민용 요청] 팀 이력 출전 = 리그만 "출전/경기(선발 N)"
            from game_engine import format_apps_with_starts
            _apps_str = format_apps_with_starts(e.get("matches", 0), _total_g, e.get("league_starts"))
            _cn = _MYV.comp_note(e, _y_all)   # [2026-12-04 ③] 유스에서 온 프로 입단이면 육성 보상금(표시만)
            if _cn:
                t_type = f"{t_type} · {_cn}"
            vals = ([period, age_str, pos, country_str, league_str, tn,
                     fmt_money(e.get("salary",0)),
                     _apps_str]
                    + stat_vals
                    + [str(avg), rank_disp, wdl,
                       (str(e.get("yellow_cards", 0)) if e.get("yellow_cards", 0) else "—"),
                       (str(e.get("red_cards", 0)) if e.get("red_cards", 0) else "—"),
                       c_str, t_type])
            # 팔림/방출/계약만료는 빨간색 강조
            tt_color = "#cc4444" if t_type in ("팔림", "방출", "계약만료") else None
            for j, v in enumerate(vals):
                self._set(tbl, _rowpos[i], j, v, tt_color if j == len(vals)-1 else None)
        _cy = get_state().get("current_year", 0)
        for _r, (_k, _i) in enumerate(_order):
            if _k == "youth":
                for j, v in enumerate(_MYV.youth_row_values(_yrows[_i], cols, _mypos, _cy)):
                    self._set(tbl, _r, j, v, "#88ddaa" if j == len(cols) - 1 else None)
        lay.addWidget(tbl)
        return w

    def _club_totals_tab(self, entries):
        """[2026-07 신설 → 재수정 → 재작성 → 재확장, 신민용 지적/요청]
        팀 이력과 동일한 포지션별 상세 컬럼 구조로 리그 외(컵+챔스+
        클럽월드컵+국가대표) 기록까지 합산해서 보여준다. 처음엔 슈팅/
        드리블 등 세부 스탯이 컵대회·클럽월드컵엔 저장 안 된다고 판단했지만
        (챔스/국제전은 이미 저장하고 있었음), cup_matches/cwc_matches에
        컬럼을 추가하고 cup_engine.py/club_world_cup_engine.py가 이미
        _player_perf로 계산해두고 버리던 detail을 저장하도록 고쳐서
        이제 4개 대회 전부 실제 값으로 합산된다."""
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0)
        if not entries:
            lay.addWidget(QLabel("기록 없음")); return w

        def _is_empty_short(e):
            # [버그수정 2026-07, 신민용 리포트: "시즌 시작 전에 바로
            # 이적하면 원래 있던 팀이 커리어에서 아예 안 보인다"] 이
            # 필터는 원래 '같은 재직의 스퓨리어스 중복 행'(이벤트 없이
            # 잔류만 하는데 실수로 새 행이 또 생기는 버그, transfer_type=
            # '')을 숨기려는 목적이었다. 그런데 진짜 이적/입단/오퍼
            # 이벤트(transfer_type이 채워짐)로 생긴 항목도 우연히 기간이
            # 짧으면(0경기) 똑같이 걸러져서, "2001-01-01 입단 → 01-15
            # 오퍼로 즉시 이적" 같은 정상적인 실제 기록까지 함께
            # 사라졌다. transfer_type이 실제로 채워져 있으면(진짜
            # 이벤트) 기간과 무관하게 항상 보여준다.
            if e.get("transfer_type"):
                return False
            if e.get("end_year", 0) == 0:  return False
            if e.get("matches", 0) != 0:   return False
            sy = e.get("start_year", 0); ey = e.get("end_year", 0)
            sw = e.get("start_week", 1); ew = e.get("end_week", 0)
            return sy == ey and (ew - sw) <= 4

        from constants import position_group
        _mypos = get_player().get("position", "")
        _grp = position_group(_mypos)
        if _grp == "GK":
            stat_cols = ["골", "어시", "선방", "실점", "선방률", "CS"]
        elif _grp == "DEF":
            stat_cols = ["골", "어시", "무실점", "차단", "패스%", "평점기여"]
        elif _mypos in ("CM", "CDM", "CAM"):
            stat_cols = ["골", "어시", "기회창출", "패스%", "차단", "드리블"]
        else:
            stat_cols = ["골", "어시", "슈팅", "유효", "기회창출", "드리블"]
        cols = ["기간", "나이", "팀명", "리그", "출전"] + stat_cols + ["평균평점", "승무패", "🟨", "🟥"]

        visible = [e for e in entries if not _is_empty_short(e)]
        tbl = self._make_table(len(visible), cols)

        from game_engine import (get_full_history_extras_for_window, career_entry_windows,
                                 team_matches_played_in_window)
        _nat = get_player().get("nationality", "")
        # [2026-11-28] 줄마다 유효 주차 구간 — 전체 줄(숨긴 줄 포함) 기준으로 겹치지 않게 나눈다.
        _windows = career_entry_windows(entries)
        # [2026-08 신설, 15순위] 팀 이력 탭과 동일한 방식(birth_year 기준).
        _birth_year = get_player().get("birth_year")
        for i, e in enumerate(visible):
            sy = e.get("start_year", ""); sw = e.get("start_week", 1)
            ey = e.get("end_year", "");   ew = e.get("end_week", 0)
            from constants import week_to_iso_date_str, week_to_iso_date_str_end
            start_str = week_to_iso_date_str(sy, sw) if sy else ""
            if ey == 0:
                period = f"{start_str} ~ 현재"
            else:
                ew_disp = 52 if ew >= 50 else ew
                period = f"{start_str} ~ {week_to_iso_date_str_end(ey, ew_disp)}"

            if _birth_year and sy:
                _age_end_year = ey if ey else get_state().get("current_year", sy)
                age_start = sy - _birth_year
                age_end = _age_end_year - _birth_year
                age_str = f"{age_start}세" if age_start == age_end else f"{age_start}~{age_end}세"
            else:
                age_str = "—"

            # [2026-07 버그수정, 위 평균평점 버그를 추적하다 같이 발견]
            # ey가 0(진행 중인 현재 스틴트)일 때 "ey or sy or 0"으로 넘기면
            # end_year가 시작 연도(sy) 그 자체가 되어버려서, 실제로는
            # "start_year ~ 현재"까지 열린 컵/챔스/클럽WC/국가대표 경기를
            # "start_year ~ start_year"(그 해 단 1년) 범위로 뭉개버렸다 —
            # 진행 중인 스틴트일수록 이 창(extras)이 놓치는 기간이 커진다.
            # team_matches_played_in_window와 동일하게, 진행 중이면 현재
            # 연도까지로 맞춘다.
            # [2026-11-28 수정, 신민용 리포트: 2003년 시즌 전에 떠난 라이프치히 줄에 13경기(레알 소속 챔스 1경기·
            # 이적 뒤 라이프치히 일정·말라위 국대 4경기)가 붙음] 예전엔 리그 외 대회를 "그 팀 · 그 해(연도만)"로 찾았다.
            # 이제 이 줄의 유효 주차 구간 안 경기만, 클럽 대회 출전은 내 소속팀이 이 팀일 때만, 국대는 그 주차의 줄
            # 하나에만 센다(game_engine.career_entry_windows / get_full_history_extras_for_window).
            _sk, _ek = _windows.get(e.get("id"), (0, 0))
            extras = get_full_history_extras_for_window(e.get("team_id", 0), _nat, _sk, _ek)

            # 출전: 리그 출전/분모 + 그 외 대회 출전/분모 (팀 이력의 '22/24'와 동일 원리)
            _league_total = team_matches_played_in_window(
                e.get("team_id", 0), e.get("league_name", ""), sy, sw, ey, ew or 52) or 0
            grand_played = e.get("matches", 0) + extras["matches_played"]
            grand_avail = _league_total + extras["matches_available"]
            # [2026-11 신민용 요청] 전체 이력 출전 = 모든 대회 "출전/경기(선발 N)". 선발 기록이 없는 예전 기간은 예전 형식.
            from game_engine import format_apps_with_starts
            _grand_starts = (None if (e.get("league_starts") is None or extras["starts_unknown"])
                             else e.get("league_starts") + extras["starts"])
            apps_str = format_apps_with_starts(grand_played, grand_avail, _grand_starts)

            g = e.get("goals", 0) + extras["goals"]
            a = e.get("assists", 0) + extras["assists"]
            sv = e.get("saves", 0) + extras["saves"]
            ga = e.get("goals_against", 0) + extras["goals_against"]
            cs = e.get("clean_sheets", 0) + extras["clean_sheets"]
            save_rate = f"{round(sv/(sv+ga)*100,1)}%" if (sv + ga) > 0 else "—"

            # 평점: 리그 평점 합계·횟수 + 그 외 대회 평점 합계·횟수를 합쳐 가중평균
            # [2026-07 버그수정, 신민용 리포트: "전체 이력 평균평점이 빈칸(-)으로
            # 나온다"] career_entries 테이블엔 애초에 season_rating_cnt/
            # season_rating_sum 컬럼이 없다(avg_rating만 있음) — 그런데 이 줄은
            # "e.get('season_rating_cnt', 0)"으로 항상 0을 얻어놓고, 그 0을
            # "_rc"(가중치)로 써서 "avg_rating * _rc"를 계산하니 실제 평점이
            # 9.9든 뭐든 상관없이 무조건 0 * 어떤값 = 0으로 지워져버렸다(심지어
            # 삼항식이 _rc==0이면 곱셈 자체를 안 하고 그냥 0을 반환하도록 짜여
            # 있어서 더 명확한 버그). 리그 실적을 다른 대회(컵/챔스/클럽WC)
            # 실적과 가중평균으로 합치려면 "이 스틴트에서 몇 경기를 뛰었는가"가
            # 가중치여야 하는데, 그 값은 career_entries에 실제로 존재하는
            # "matches" 컬럼을 쓰면 된다.
            _rc = e.get("matches", 0)
            _av = e.get("avg_rating", 0)
            _rs = (_av * _rc) if (_av and _rc) else 0
            _tot_rs = _rs + extras["rating_sum"]
            _tot_rc = _rc + extras["rating_cnt"]
            avg = f"{round(_tot_rs/_tot_rc, 1)}" if _tot_rc else "—"

            # [2026-07 신설, 신민용 요청: "테이블 컬럼에 추가해서 ㄱㄱ"]
            # cup_matches/cwc_matches에도 my_shots 등 컬럼을 추가하고
            # cup_engine.py/club_world_cup_engine.py가 이미 계산해뒀던
            # detail을 저장하도록 고쳐서, 이제 진짜로 합산 가능해졌다.
            shots = e.get("shots", 0) + extras["shots"]
            shots_on = e.get("shots_on", 0) + extras["shots_on"]
            key_passes = e.get("key_passes", 0) + extras["key_passes"]
            dribbles = e.get("dribbles", 0) + extras["dribbles"]
            blocks = e.get("blocks", 0) + extras["blocks"]
            # 패스%: 리그는 스틴트당 평균값 하나만 저장돼 있어 출전 경기수로
            # 가중치를 줘서(그 경기수만큼의 표본으로 취급) 대회별 평균과 합친다.
            _lg_pa = e.get("pass_acc", 0); _lg_m = e.get("matches", 0)
            _pa_sum = (_lg_pa * _lg_m if _lg_pa and _lg_m else 0) + extras["pass_acc_sum"]
            _pa_cnt = (_lg_m if _lg_pa and _lg_m else 0) + extras["pass_acc_cnt"]
            pass_acc_str = f"{round(_pa_sum/_pa_cnt*100)}%" if _pa_cnt else "—"

            _val_map = {
                "골": str(g), "어시": str(a),
                "선방": str(sv), "실점": str(ga), "선방률": save_rate, "CS": str(cs),
                "무실점": str(cs),
                "차단": str(blocks), "패스%": pass_acc_str, "평점기여": avg,
                "기회창출": str(key_passes), "드리블": str(dribbles),
                "슈팅": str(shots), "유효": str(shots_on),
            }
            stat_vals = [_val_map.get(sc, "—") for sc in stat_cols]

            # [2026-07 신설, 신민용 리포트: "전체 이력에 승패 표시가 사라졌어"]
            _tw = e.get("wins", 0) + extras["wins"]
            _td = e.get("draws", 0) + extras["draws"]
            _tl = e.get("losses", 0) + extras["losses"]
            wdl_str = f"{_tw}승{_td}무{_tl}패"

            # [2026-08 신설, 신민용 리포트: "전체 이력엔 그 해 컵대회/챔스/
            # 월드컵 등 대회 레드카드가 안 잡힌다"] e["red_cards"]는 그
            # 재직기간 동안의 리그 전용 누적값(career_entries.red_cards,
            # season_red_cards_league가 재직 종료/갱신 시점에 스냅샷됨).
            # extras["red_cards"]는 방금 위에서 추가한 컵+챔스+클럽월드컵+
            # 국가대표 합산값 — 둘을 더하면 "팀 이력" 탭의 🟥(리그만)과
            # 달리 이 탭 취지(모든 대회 합산)에 맞는 진짜 전체 합계가 된다.
            red_cards_str = str(e.get("red_cards", 0) + extras["red_cards"])
            # [2026-08 신설, 옐로카드 시스템] red_cards_str과 동일 원리 —
            # career_entries.yellow_cards(리그 전용 스냅샷) + extras["yellow_cards"]
            # (컵+챔스+클럽월드컵+국가대표 합산)를 더해 전 대회 합계.
            yellow_cards_str = str(e.get("yellow_cards", 0) + extras["yellow_cards"])

            vals = ([period, age_str, e.get("team_name", ""),
                     f"{e.get('league_name','')} ({e.get('tier','')}부)",
                     apps_str]
                    + stat_vals + [avg, wdl_str, yellow_cards_str, red_cards_str])
            for j, v in enumerate(vals):
                self._set(tbl, i, j, v)
        lay.addWidget(tbl)
        hint = QLabel("리그 + 컵대회 + 챔피언스리그 + 유로파리그 + 컨퍼런스리그 + 클럽월드컵 + 승강PO + 국가대표(예선 포함) 합산  ·  🟨/🟥은 전 대회 합산 경고/퇴장 횟수")
        hint.setStyleSheet("color:#666;font-size:10px;padding:4px;")
        lay.addWidget(hint)
        return w

    def _country_of_league(self, league_name, team_name=None):
        """리그명(+가능하면 팀명) → 국가명. 조회 결과 캐싱.

        [2026-07 재수정, 신민용 리포트: "세리에 A인데 국가가 브라질로
        뜬다"] 리그명만으로 조회하면 이탈리아 세리에 A와 브라질 세리에 A
        (브라질레이랑 통칭)처럼 같은 이름을 쓰는 나라가 있을 때 엉뚱한
        나라가 나온다. trophy_log/promotion_log에는 team_id가 없어서(팀
        이름만 저장) 여기서는 팀명까지 같이 매치해 리그명 충돌을 피한다
        — "AC 밀란"은 이탈리아 세리에 A에만 있고 브라질 세리에 A에는
        없으므로 팀명을 같이 걸면 정확한 쪽으로 좁혀진다."""
        if not hasattr(self, "_lc_cache"):
            self._lc_cache = {}
        cache_key = (league_name, team_name)
        if cache_key in self._lc_cache:
            return self._lc_cache[cache_key]
        conn = get_conn()
        row = None
        if team_name:
            row = conn.execute(
                """SELECT cn.name as cname FROM teams t
                   JOIN leagues l ON t.league_id=l.id
                   JOIN countries cn ON l.country_id=cn.id
                   WHERE l.name=? AND t.name=? LIMIT 1""",
                (league_name, team_name)).fetchone()
        if not row:
            row = conn.execute("""SELECT cn.name as cname
                                  FROM leagues l JOIN countries cn ON l.country_id=cn.id
                                  WHERE l.name=? LIMIT 1""", (league_name,)).fetchone()
        conn.close()
        name = row["cname"] if row else ""
        self._lc_cache[cache_key] = name
        return name

    def _trophy_tab(self, trophies):
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0,0,0,0)
        if not trophies:
            lay.addWidget(QLabel("수상 기록 없음")); return w
        cols = ["기간","팀/국가","대회","결과"]
        tbl  = self._make_table(len(trophies), cols)
        for i, t in enumerate(trophies):
            yr     = str(t.get("year",""))
            tier_t = t.get("tier", 0)
            tname  = t.get("team_name","")
            lname  = t.get("league_name","")

            if t.get("_nat_retire"):
                # [2026-12-01] 국가대표 은퇴 / 은퇴 취소 — 국제전 탭의 은퇴 이력과 같은 색
                team_str, comp_str, result = tname, (t.get("competition") or "국가대표"), lname   # [2026-12-20] 프로 은퇴 줄은 대회 "프로"
                color = "#66cc88" if t.get("_nat_action") == "은퇴 취소" else "#ff8844"
            elif tier_t and tier_t > 0 and not _is_personal_award(t):
                # 리그 우승: 팀 (국가) / 리그 (N부) / 우승
                country  = self._country_of_league(lname, tname)
                team_str = f"{tname} ({country})" if country else tname
                comp_str = f"{lname} ({tier_t}부)"
                result   = "우승"
                color    = "#00cc44"
            else:
                # 국제대회: 국가 / 대회 / 결과
                team_str = tname
                comp_str = t.get('competition','')
                result   = lname  # league_name 자리에 결과 저장됨
                from constants import OLYMPIC_MEDAL_COLOR as _OMC   # [2026-10 4단계] 올림픽 메달
                if result in _OMC:         color = _OMC[result]
                elif "우승" in result:     color = "#00cc44"
                elif "준우승" in result: color = "#aaddff"
                elif "3위" in result:   color = "#ffd700"
                elif "4위" in result:   color = "#cc9944"
                elif "8강" in result:   color = "#aaaaff"
                elif "16강" in result:  color = "#8888cc"
                elif "32강" in result:  color = "#666699"
                elif "탈락" in result:   color = "#ff6666"
                elif "미선발" in result:  color = "#ff9944"
                elif "진출 실패" in result: color = "#cc6600"
                elif "진출실패" in result:  color = "#cc6600"
                else:                    color = None

            for j, v in enumerate([yr, team_str, comp_str, result]):
                self._set(tbl, i, j, v, color if j == 3 else None)
        lay.addWidget(tbl)
        return w

    def _award_tab(self, awards):
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0,0,0,0)
        if not awards:
            lay.addWidget(QLabel("개인 수상 기록 없음")); return w

        # 수상 종류별 횟수 요약
        from collections import Counter
        from constants import normalize_award_bucket, award_icon
        cnt = Counter(normalize_award_bucket(a.get("award_type","")) for a in awards
                      if not a.get("is_ballon_rank"))
        order = ["발롱도르","야신상","MVP","득점왕","도움왕","베스트11","골든글러브","영플레이어",
                 "올해의 수비수","구단 올해의 선수",
                 "FIFA 푸스카스상","대회 최고의 골","리그 올해의 골"]
        summary_parts = []
        for k in order:
            if cnt.get(k):
                summary_parts.append(f"{k} {cnt[k]}회")
        from game_engine import ballon_rank_summary
        _br = ballon_rank_summary(awards)
        if _br:
            summary_parts.append(_br)
        if summary_parts:
            sl = QLabel("  ·  ".join(summary_parts))
            sl.setStyleSheet("color:#ffcc00;font-size:14px;font-weight:bold;padding:6px;")
            lay.addWidget(sl)

        cols = ["연도","수상","리그","상세"]
        tbl  = self._make_table(len(awards), cols)
        icon = {"득점왕":"⚽","도움왕":"🎯","베스트11":"⭐","MVP":"🏅",
                "발롱도르":"🏆","야신상":"🥅","영플레이어":"🌟","골든글러브":"🧤",
                "올해의 수비수":"🛡️","구단 올해의 선수":"🎖️"}
        for i, a in enumerate(awards):
            atype = a.get("award_type","")
            label = f"{award_icon(atype, icon)} {atype}"
            # 발롱도르/야신상/MVP/득점왕은 강조색
            color = "#ffcc00" if atype in ("발롱도르","야신상","MVP") else (
                    "#00cc44" if atype in ("득점왕","도움왕") else None)
            if a.get("is_ballon_rank"):   # [2026-11] 발롱도르 순위권(2~30위) — 기록실 발롱 30인과 같은 빨강
                label, color = f"🏆 {atype}", "#ff6666"
            vals = [str(a.get("year","")), label, a.get("league_name",""), a.get("detail","")]
            for j, v in enumerate(vals):
                self._set(tbl, i, j, v, color if j == 1 else None)
        lay.addWidget(tbl)
        return w

    def _promo_tab(self, promos):
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0,0,0,0)
        if not promos:
            lay.addWidget(QLabel("승강 기록 없음")); return w
        cols = ["기간","팀/국가","대회","결과"]
        tbl  = self._make_table(len(promos), cols)
        for i, t in enumerate(promos):
            ft = t.get("from_tier", 0)
            tt = t.get("to_tier", 0)
            color  = "#00cc44" if tt < ft else "#ff6666"
            result = f"{ft}부 → {tt}부"
            lname  = t.get("league_name","")
            tname  = t.get("team_name","")
            country  = self._country_of_league(lname, tname)
            team_str = f"{tname} ({country})" if country else tname
            comp_str = f"{lname} ({ft}부)" if ft else lname
            vals = [str(t.get("year","")), team_str, comp_str, result]
            for j, v in enumerate(vals):
                self._set(tbl, i, j, v, color if j == 3 else None)
        lay.addWidget(tbl)
        return w

    def _injury_tab(self, injuries):
        """[2026-08 신설] 부상 이력 탭 — 최신순 고정(호출부에서 정렬 완료).
        진행 중인 부상(복귀 전, return_date NULL)은 "(진행중)"으로 표시."""
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0,0,0,0)
        if not injuries:
            lay.addWidget(QLabel("부상 이력 없음")); return w
        from ui.player_panel import zone_label_ko
        from constants import INJURY_POOL
        _name_by_id = {e["id"]: e["name"] for e in INJURY_POOL}
        _tier_color = {"경미": "#d4b106", "중간": "#e07b1a",
                       "심각": "#cc3333", "매우 심각": "#8b0000"}
        cols = ["기간", "결장일", "부상명", "부위", "등급", "재발"]
        tbl = self._make_table(len(injuries), cols)
        for i, inj in enumerate(injuries):
            if inj.get("return_date"):
                period = f"{inj['start_date']} ~ {inj['return_date']}"
                days = str(inj.get("actual_days") or "")
            else:
                period = f"{inj['start_date']} ~ (진행중)"
                days = "진행중"
            body = zone_label_ko(inj.get("body_part") or "")
            tier = inj.get("tier") or ""
            name = _name_by_id.get(inj.get("injury_id"), inj.get("injury_id") or "")
            recur = "재발" if inj.get("was_recurrence") else ""
            vals = [period, days, name, body, tier, recur]
            for j, v in enumerate(vals):
                self._set(tbl, i, j, v, _tier_color.get(tier) if j == 4 else None)
        lay.addWidget(tbl)
        return w

    def _intl_tab(self, matches, p, year=None):
        """국제전(A매치) 경기별 기록: 기간/포지션/국가/대회/상대/스탯/평점/스코어/결과."""
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0,0,0,0)

        # [2026-09 신설, 신민용 요청: "국대 발탁 자동거절 옆에 국대 은퇴
        # 버튼 — 누르면 커리어 성적에 국대 은퇴가 뜨게"] center_panel.py의
        # 국가대표 은퇴 토글이 database.nat_retirement_log에 쌓아둔 은퇴/
        # 복귀 이력을 한 줄씩 보여준다. A매치 기록(matches)이 하나도 없어도
        # (예: 대표팀 선택 직후 바로 은퇴한 경우) 이 이력만은 보여야 하므로
        # 아래 "기록 없음" 조기 반환보다 먼저 조회해둔다.
        conn = get_conn()
        _nat_events = conn.execute(
            "SELECT year, week, action FROM nat_retirement_log ORDER BY id ASC").fetchall()
        conn.close()
        if year is not None:
            _nat_events = [e for e in _nat_events if e["year"] == year]

        if not matches:
            if _nat_events:
                for _yr, _wk, _act in _nat_events:
                    _color = "#ff8844" if _act == "은퇴" else "#66cc88"
                    el = QLabel(f"🏳 {_yr}년 {_wk}주차  국가대표 {_act}")
                    el.setStyleSheet(f"color:{_color};font-size:11px;padding:1px 4px;")
                    lay.addWidget(el)
            lay.addWidget(QLabel("국제전 기록 없음")); return w

        # 통산 A매치 요약
        # [2026-10 신민용 확정: "올림픽은 A매치가 아니니 통산 A매치 기록엔 추가 안 되게"] 올림픽
        # 경기(is_olympic)는 A매치 요약(선방·실점·평균 평점)에서 빼고 아래에 따로 한 줄로 보여준다.
        # intl_caps/intl_goals/intl_assists는 경기 처리 쪽에서 이미 올림픽을 안 센다.
        _a_ms = [m for m in matches if not m.get("is_olympic")]
        _oly_ms = [m for m in matches if m.get("is_olympic")]
        caps = p.get("intl_caps", 0)
        if p.get("position") == "GK":
            sv = sum(m["saves"] for m in _a_ms)
            ga = sum(m["conceded"] for m in _a_ms)
            summary = f"통산 A매치 {caps}경기  |  선방 {sv}  실점 {ga}"
        else:
            summary = (f"통산 A매치 {caps}경기  |  {p.get('intl_goals',0)}골 "
                       f"{p.get('intl_assists',0)}어시")
        ratings = [m["rating"] for m in _a_ms if m["rating"]]
        if ratings:
            summary += f"  |  평균 평점 {sum(ratings)/len(ratings):.1f}"
        sl = QLabel(f"🌍 {summary}")
        sl.setStyleSheet("color:#66ccff;font-size:12px;font-weight:bold;padding:4px;")
        lay.addWidget(sl)
        if _oly_ms:
            _op = [m for m in _oly_ms if m.get("my_played")]
            if p.get("position") == "GK":
                _os = (f"선방 {sum(m['saves'] or 0 for m in _op)}  "
                       f"실점 {sum(m['conceded'] or 0 for m in _op)}")
            else:
                _os = (f"{sum(m['goals'] or 0 for m in _op)}골 "
                       f"{sum(m['assists'] or 0 for m in _op)}어시")
            _or = [m["rating"] for m in _op if m["rating"]]
            _otxt = f"🏅 U-23 올림픽 {len(_op)}경기  |  {_os}"
            if _or:
                _otxt += f"  |  평균 평점 {sum(_or)/len(_or):.1f}"
            _otxt += "  (A매치 아님 — 통산 A매치에 미포함)"
            ol = QLabel(_otxt)
            ol.setStyleSheet("color:#C0C0C0;font-size:11px;font-weight:bold;padding:2px 4px;")
            lay.addWidget(ol)

        if _nat_events:
            for _yr, _wk, _act in _nat_events:
                _color = "#ff8844" if _act == "은퇴" else "#66cc88"
                el = QLabel(f"🏳 {_yr}년 {_wk}주차  국가대표 {_act}")
                el.setStyleSheet(f"color:{_color};font-size:11px;padding:1px 4px;")
                lay.addWidget(el)

        from constants import position_group
        _pos = p.get("position", "")
        _grp = position_group(_pos)
        if _grp == "GK":
            extra_cols = ["선방","실점"]
        elif _grp == "DEF":
            extra_cols = ["차단","패스%"]
        elif _pos in ("CM","CDM","CAM"):
            extra_cols = ["기회창출","패스%","차단"]
        else:
            extra_cols = ["슈팅","유효","기회창출","드리블"]
        cols = (["기간","포지션","국가","대회","상대","골","어시"]
                + extra_cols + ["평점","스코어","결과"])
        tbl = self._make_table(len(matches), cols)
        for i, m in enumerate(matches):
            res   = m["result"]
            color = ("#00cc44" if res.startswith("승")
                     else "#888888" if res == "무" else "#cc4444")
            _pac = m.get("pass_acc", 0)
            pac = f"{round(_pac*100)}%" if _pac else "—"
            _emap = {
                "선방": str(m.get("saves",0)), "실점": str(m.get("conceded",0)),
                "차단": str(m.get("blocks",0)), "패스%": pac,
                "기회창출": str(m.get("key_passes",0)), "드리블": str(m.get("dribbles",0)),
                "슈팅": str(m.get("shots",0)), "유효": str(m.get("shots_on",0)),
            }
            vals = ([m['date'], m["position"],
                    f"{m['nat_flag']}{m['nat']}",
                    f"{m['comp']} {m['stage']}",
                    f"{m['opp_flag']}{m['opp']}",
                    str(m["goals"]), str(m["assists"])]
                    + [_emap.get(c, "—") for c in extra_cols]
                    + [str(m["rating"]), m["score"], format_result_with_absence(m)])
            _reason_label = _absence_override(m, len(vals), 7 + len(extra_cols))
            if _reason_label is None and not m.get("my_played", 1) and not m.get("absence_reason"):
                _reason_label = "벤치"
            if _reason_label:
                vals = list(vals)
                vals[5] = "—"; vals[6] = "—"
                for _k in range(7, 7 + len(extra_cols)):
                    vals[_k] = "—"
                vals[7 + len(extra_cols)] = _reason_label
            _is_oly_row = "U-23 올림픽" in (m.get("comp") or "")   # [2026-10 4단계]
            if _is_oly_row:
                vals = list(vals)
                vals[3] = f"🏅 {vals[3]}"
            for j, v in enumerate(vals):
                self._set(tbl, i, j, v, color if j == len(vals) - 1 else
                          ("#C0C0C0" if (_is_oly_row and j == 3) else None))
        lay.addWidget(tbl)
        return w

    def _champions_tab(self, matches, p, history_table="cl_history", label="챔피언스리그",
                        icon="🏆", color="#ffd24d", year=None):
        """챔피언스리그 경기별 기록: 기간/포지션/팀/대회/상대/스탯/평점/스코어/결과.
        [2026-08 확장] history_table/label/icon/color를 매개변수로 빼서
        유로파리그(el_history)/컨퍼런스리그(ecl_history) 탭도 이 함수를
        그대로 재사용한다 — 로직은 100% 동일, 표시만 다르다."""
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0,0,0,0)

        # 대회별 성적(우승/몇강) 요약
        # [2026-07 주의] cl_history는 클럽월드컵 기록도 competition="클럽 월드컵"으로
        # 같이 저장되므로(재사용), 이 챔스 탭에서는 반드시 제외해야 섞이지 않는다.
        conn = get_conn()
        try:
            sql = f"SELECT * FROM {history_table} WHERE competition!=?"
            params = ["클럽 월드컵"]
            if year is not None:
                sql += " AND year=?"
                params.append(year)
            hist = [dict(r) for r in conn.execute(sql + " ORDER BY year", params).fetchall()]
        except Exception:
            hist = []
        conn.close()

        if hist:
            parts = [f"{h['year']}년 {h['result']}" for h in hist]
            hl = QLabel(f"{icon} " + "   ·   ".join(parts))
            hl.setStyleSheet(f"color:{color};font-size:12px;font-weight:bold;padding:4px;")
            hl.setWordWrap(True)
            lay.addWidget(hl)

        if not matches:
            lay.addWidget(QLabel(f"{label} 출전 기록 없음"))
            return w

        from constants import position_group
        _pos = p.get("position", "")
        _grp = position_group(_pos)
        if _grp == "GK":
            extra_cols = ["선방","실점"]
        elif _grp == "DEF":
            extra_cols = ["차단","패스%"]
        elif _pos in ("CM","CDM","CAM"):
            extra_cols = ["기회창출","패스%","차단"]
        else:
            extra_cols = ["슈팅","유효","기회창출","드리블"]
        cols = (["기간","포지션","소속팀","대회","상대","골","어시"]
                + extra_cols + ["평점","스코어","결과"])
        tbl = self._make_table(len(matches), cols)
        for i, m in enumerate(matches):
            res   = m["result"]
            color = ("#00cc44" if res.startswith("승")
                     else "#888888" if res == "무" else "#cc4444")
            _pac = m.get("pass_acc", 0)
            pac = f"{round(_pac*100)}%" if _pac else "—"
            _emap = {
                "선방": str(m.get("saves",0)), "실점": str(m.get("conceded",0)),
                "차단": str(m.get("blocks",0)), "패스%": pac,
                "기회창출": str(m.get("key_passes",0)), "드리블": str(m.get("dribbles",0)),
                "슈팅": str(m.get("shots",0)), "유효": str(m.get("shots_on",0)),
            }
            vals = ([m['date'], m["position"],
                    f"{m['team_flag']}{m['team']}",
                    f"{m['comp']} {m['stage']}",
                    f"{m['opp_flag']}{m['opp']}",
                    str(m["goals"]), str(m["assists"])]
                    + [_emap.get(c, "—") for c in extra_cols]
                    + [str(m["rating"]), m["score"], format_result_with_absence(m)])
            _reason_label = _absence_override(m, len(vals), 7 + len(extra_cols))
            if _reason_label is None and not m.get("my_played", 1) and not m.get("absence_reason"):
                _reason_label = "벤치"
            if _reason_label:
                vals = list(vals)
                vals[5] = "—"; vals[6] = "—"
                for _k in range(7, 7 + len(extra_cols)):
                    vals[_k] = "—"
                vals[7 + len(extra_cols)] = _reason_label
            for j, v in enumerate(vals):
                self._set(tbl, i, j, v, color if j == len(vals) - 1 else None)
        lay.addWidget(tbl)
        return w

    def _cwc_tab(self, matches, year=None):
        """[2026-07 신설] 클럽 월드컵 경기별 기록. cup_tab과 같은 톤(세부 스탯 없이
        골/어시/선방/평점 중심)으로 보여준다. cl_history를 재사용하므로
        competition='클럽 월드컵'으로 반드시 필터링해서 챔스 기록과 안 섞이게 한다."""
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0)

        conn = get_conn()
        try:
            sql = "SELECT * FROM cl_history WHERE competition=?"
            params = ["클럽 월드컵"]
            if year is not None:
                sql += " AND year=?"
                params.append(year)
            hist = [dict(r) for r in conn.execute(sql + " ORDER BY year", params).fetchall()]
        except Exception:
            hist = []
        conn.close()

        if hist:
            parts = [f"{h['year']}년 {h['result']}" for h in hist]
            hl = QLabel("🌍 " + "   ·   ".join(parts))
            hl.setStyleSheet("color:#4dd2ff;font-size:12px;font-weight:bold;padding:4px;")
            hl.setWordWrap(True)
            lay.addWidget(hl)

        if not matches:
            lay.addWidget(QLabel("클럽 월드컵 출전 기록 없음"))
            return w

        cols = ["기간", "포지션", "대회", "상대", "골", "어시", "선방", "실점", "평점", "스코어", "결과"]
        tbl = self._make_table(len(matches), cols)
        for i, m in enumerate(matches):
            res = m["result"]
            color = ("#00cc44" if res.startswith("승")
                     else "#888888" if res == "무" else "#cc4444")
            vals = [m['date'], m.get("position", ""), f"{m['comp']} {m['stage']}", m["opp"],
                    str(m["goals"]), str(m["assists"]), str(m["saves"]), str(m["conceded"]),
                    str(m["rating"]), m["score"], format_result_with_absence(m)]
            _reason_label = _absence_override(m, len(vals), 8)
            if _reason_label is None and not m.get("my_played", 1) and not m.get("absence_reason"):
                _reason_label = "벤치"
            if _reason_label:
                vals[4] = "—"; vals[5] = "—"; vals[6] = "—"; vals[7] = "—"
                vals[8] = _reason_label
            for j, v in enumerate(vals):
                self._set(tbl, i, j, v, color if j == len(vals) - 1 else None)
        lay.addWidget(tbl)
        return w

    def _lower_cup_tab(self, matches, year=None):
        """3·4부컵 경기별 기록 — _cup_tab과 100% 동일한 패턴, 대상
        테이블/색만 lower_cup_history / #00A6A6로 교체."""
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0)

        conn = get_conn()
        try:
            sql = "SELECT * FROM lower_cup_history"
            params = []
            if year is not None:
                sql += " WHERE year=?"
                params.append(year)
            hist = [dict(r) for r in conn.execute(sql + " ORDER BY year", params).fetchall()]
        except Exception:
            hist = []
        conn.close()

        if hist:
            parts = [f"{h['year']}년 {h['result']}" for h in hist]
            hl = QLabel("🎗️ " + "   ·   ".join(parts))
            hl.setStyleSheet("color:#00A6A6;font-size:12px;font-weight:bold;padding:4px;")
            hl.setWordWrap(True)
            lay.addWidget(hl)

        if not matches:
            lay.addWidget(QLabel("3부·4부컵 출전 기록 없음"))
            return w

        cols = ["기간", "대회", "상대", "골", "어시", "선방", "실점", "평점", "스코어", "결과"]
        tbl = self._make_table(len(matches), cols)
        for i, m in enumerate(matches):
            res = m["result"]
            color = ("#00cc44" if res.startswith("승")
                     else "#888888" if res == "무" else "#cc4444")
            opp = m["opp"] + (f" ({m['opp_tier']}부)" if m.get("opp_tier") else "")
            vals = [m['date'], f"{m['comp']} {m['stage']}", opp,
                    str(m["goals"]), str(m["assists"]), str(m["saves"]), str(m["conceded"]),
                    str(m["rating"]), m["score"], format_result_with_absence(m)]
            _reason_label = _absence_override(m, len(vals), 7)
            if _reason_label is None and not m.get("my_played", 1) and not m.get("absence_reason"):
                _reason_label = "벤치"
            if _reason_label:
                vals[3] = "—"; vals[4] = "—"; vals[5] = "—"; vals[6] = "—"
                vals[7] = _reason_label
            for j, v in enumerate(vals):
                self._set(tbl, i, j, v, color if j == len(vals) - 1 else None)
        lay.addWidget(tbl)
        return w

    def _cup_tab(self, matches, year=None, kb_matches=None):
        """[2026-07 신설] 국내 컵대회 경기별 기록: 기간/라운드/상대/스탯/평점/스코어/결과.
        cup_matches는 챔스처럼 슈팅·패스% 같은 세부 스탯이 없어(모듈 스코프가
        더 작다), 골/어시/선방/평점 중심으로 국제전·챔스와 같은 톤으로 보여준다."""
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0)

        conn = get_conn()
        try:
            sql = "SELECT * FROM cup_history"
            params = []
            if year is not None:
                sql += " WHERE year=?"
                params.append(year)
            hist = [dict(r) for r in conn.execute(sql + " ORDER BY year", params).fetchall()]
        except Exception:
            hist = []
        conn.close()

        if hist:
            parts = [f"{h['year']}년 {h['result']}" for h in hist]
            hl = QLabel("🎖️ " + "   ·   ".join(parts))
            hl.setStyleSheet("color:#c48aff;font-size:12px;font-weight:bold;padding:4px;")
            hl.setWordWrap(True)
            lay.addWidget(hl)

        # [2026-12-14 신설] 카라바오컵 — 해마다 마지막 경기 라운드로 성적 한 줄(#008F5E), 경기는 아래 표에 국내컵과 같이.
        kb_matches = list(kb_matches or [])
        if kb_matches:
            _kb_last = {}
            for _m in kb_matches:
                _kb_last[_m["year"]] = _m
            _kb_parts = []
            for _y, _m in sorted(_kb_last.items()):
                _won = str(_m.get("result") or "").startswith("승")
                if _m.get("stage") == "결승":
                    _txt = "우승" if _won else "준우승"
                elif _won:
                    _txt = f"{_m.get('stage')} 진행 중"
                else:
                    _txt = f"{_m.get('stage')} 탈락"
                _kb_parts.append(f"{_y}년 {_m.get('comp') or '카라바오컵'} {_txt}")
            kl = QLabel("🥤 " + "   ·   ".join(_kb_parts))
            kl.setStyleSheet(f"color:{_CARABAO_COLOR};font-size:12px;font-weight:bold;padding:4px;")
            kl.setWordWrap(True)
            lay.addWidget(kl)
        _kb_ids = {id(m) for m in kb_matches}
        matches = sorted(list(matches) + kb_matches, key=lambda m: (m.get("year") or 0, m.get("week") or 0))

        if not matches:
            lay.addWidget(QLabel("컵대회 출전 기록 없음"))
            return w

        cols = ["기간", "대회", "상대", "골", "어시", "선방", "실점", "평점", "스코어", "결과"]
        tbl = self._make_table(len(matches), cols)
        for i, m in enumerate(matches):
            res = m["result"]
            color = ("#00cc44" if res.startswith("승")
                     else "#888888" if res == "무" else "#cc4444")
            opp = m["opp"] + (f" ({m['opp_tier']}부)" if m.get("opp_tier") else "")
            vals = [m['date'], f"{m['comp']} {m['stage']}", opp,
                    str(m["goals"]), str(m["assists"]), str(m["saves"]), str(m["conceded"]),
                    str(m["rating"]), m["score"], format_result_with_absence(m)]
            _reason_label = _absence_override(m, len(vals), 7)
            if _reason_label is None and not m.get("my_played", 1) and not m.get("absence_reason"):
                _reason_label = "벤치"
            if _reason_label:
                vals[3] = "—"; vals[4] = "—"; vals[5] = "—"; vals[6] = "—"
                vals[7] = _reason_label
            _is_kb = id(m) in _kb_ids      # [2026-12-14] 카라바오컵 경기 — 대회 칸을 #008F5E로
            for j, v in enumerate(vals):
                self._set(tbl, i, j, v, color if j == len(vals) - 1 else (_CARABAO_COLOR if (_is_kb and j == 1) else None))
        lay.addWidget(tbl)
        return w
    def _po_tab(self, matches, p):
        """[2026-08 수정, 신민용 리포트: "승강 플레이오프는 골/어시/결과만
        뜨는데 다른 대회처럼 슈팅/유효/기회창출/드리블도 떠야 한다"]
        po_history에 스탯 컬럼(shots/shots_on/key_passes/dribbles/blocks/
        pass_acc/saves/conceded/score)이 다 채워지므로, 이제 _champions_tab/
        _intl_tab과 완전히 같은 포지션별 extra_cols 패턴을 쓴다."""
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0)
        if not matches:
            lay.addWidget(QLabel("플레이오프 출전 기록 없음"))
            return w

        from constants import position_group
        _pos = p.get("position", "")
        _grp = position_group(_pos)
        if _grp == "GK":
            extra_cols = ["선방", "실점"]
        elif _grp == "DEF":
            extra_cols = ["차단", "패스%"]
        elif _pos in ("CM", "CDM", "CAM"):
            extra_cols = ["기회창출", "패스%", "차단"]
        else:
            extra_cols = ["슈팅", "유효", "기회창출", "드리블"]
        cols = (["연도", "포지션", "우리 팀", "상대", "골", "어시"]
                + extra_cols + ["평점", "스코어", "결과"])
        cols.insert(3, "대회")   # [2026-12-22 권역 리그] "MLS컵 1라운드 1차전" 등(그 밖은 승강 PO)
        tbl = self._make_table(len(matches), cols)
        for i, m in enumerate(matches):
            res = m["result"]
            color = ("#00cc44" if res == "승" else "#888888" if res == "무" else "#cc4444")
            _pac = m.get("pass_acc", 0)
            pac = f"{round(_pac*100)}%" if _pac else "—"
            _emap = {
                "선방": str(m.get("saves", 0)), "실점": str(m.get("conceded", 0)),
                "차단": str(m.get("blocks", 0)), "패스%": pac,
                "기회창출": str(m.get("key_passes", 0)), "드리블": str(m.get("dribbles", 0)),
                "슈팅": str(m.get("shots", 0)), "유효": str(m.get("shots_on", 0)),
            }
            vals = ([str(m["year"]), m.get("position", ""), m["team_name"], m["opp_name"],
                    str(m["goals"]), str(m["assists"])]
                    + [_emap.get(c, "—") for c in extra_cols]
                    + [str(m["rating"]), m.get("score", "") or "—", res])
            _reason_label = _absence_override(m, len(vals), 6 + len(extra_cols))
            # [2026-08 버그수정, 신민용 리포트: "컵대회/챔스처럼 승강 PO도
            # 벤치가 표시돼야 한다"] 다른 대회 탭들은 my_played=0 +
            # absence_reason=NULL을 "벤치"로 추론하는데, po_history엔
            # my_played 컬럼 자체가 없어(그 추론이 불가능해서) 대신
            # promotion_playoff_engine.py가 벤치일 때 absence_reason에
            # 직접 "bench" 문자열을 남긴다 — 그 값을 그대로 라벨링한다.
            if _reason_label is None and m.get("absence_reason") == "bench":
                _reason_label = "벤치"
            if _reason_label:
                vals = list(vals)
                vals[4] = "—"; vals[5] = "—"
                for _k in range(6, 6 + len(extra_cols)):
                    vals[_k] = "—"
                vals[6 + len(extra_cols)] = _reason_label
                color = "#888888"
            vals = [*vals[:3], m.get("competition") or "승강 PO", *vals[3:]]
            for j, v in enumerate(vals):
                self._set(tbl, i, j, v, color if j == len(vals) - 1 else None)
        lay.addWidget(tbl)
        return w