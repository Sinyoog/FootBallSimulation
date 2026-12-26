"""
ui/center_panel.py  ─  가운데 메인 패널
"""
import random
import json
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QComboBox, QFrame, QMessageBox,
    QGraphicsDropShadowEffect, QMenu, QProgressBar, QGridLayout, QSizePolicy
)
from PyQt6.QtCore import Qt, QEvent, QTimer, QPropertyAnimation, QEasingCurve, QThread, pyqtSignal
from PyQt6.QtGui import QColor, QAction

from game_engine import (
    get_player, get_state, set_state, advance_4weeks, advance_days,
    generate_offers, join_team, get_league_standings,
    get_schedule, fmt_money
)
from constants import TRAINING_CONFIG, FOCUS_TRAIN_STATS, ALL_STATS, MATCH_STRESS


# [2026-11-15 신설, 신민용 리포트: "슈퍼컵이 메인 화면에서 리그 색이랑 같다"] 국내(리그) 슈퍼컵은 카드 분기가
# 없어 마지막 else(리그 초록)로 떨어졌다. 대륙 슈퍼컵(골드 #ffd700)과 구분되는 브론즈로 분리한다.
_DSC_TXT_COLOR = "#d9955b"
# [2026-12-13 신설] 카라바오컵(잉글랜드 리그컵) — 일정 카드·다음 주 미리보기 색. 일정 창(schedule_window)·로그(log_panel)와 같은 값.
_CARABAO_TXT_COLOR = "#008F5E"
_CARABAO_BG_COLOR = "#0f2a20"
_DSC_BG_COLOR = "#33241a"


def _match_card_color(mi):
    """[2026-08 신설, 신민용 리포트: "다음주 미리보기 박스 색이 가운데
    일정 카드 색이랑 다르게 뜬다(예: 네이션스컵 예선이 카드에선 핑크인데
    미리보기에선 빨강)"] 예전엔 다음주 미리보기 박스(_update_next_week_preview)가
    자기만의 단순화된 색 규칙(국대=주황/빨강 2색만)을 따로 갖고 있어서,
    실제 주간일정카드가 2026-08에 세분화된 배색(국대 본선=레드/그 외=핑크,
    챔스=블루/유로파=오렌지/컨퍼런스=그린/슈퍼컵=골드 등)과 점점 어긋났다.
    두 군데서 색을 각자 판단하는 구조 자체가 드리프트의 원인이므로, 카드
    렌더링에 쓰이는 것과 동일한 판정 순서·색상표를 이 함수 하나로 통일해
    다음주 미리보기도 그대로 재사용한다(카드 쪽 코드는 라벨 텍스트/배경
    조합이라 그대로 유지, 이 함수는 "포인트 색상"만 뽑아낸 것)."""
    if not mi:
        return "#333"
    if mi.get("intl"):
        if mi.get("kind") in ("olympic", "oly_qual"):
            from constants import OLYMPIC_UI_COLOR
            return OLYMPIC_UI_COLOR          # [2026-10 4단계] U-23 올림픽 은색
        return "#ff3333" if mi.get("kind") in ("world", "continent") else "#ff66b2"
    if mi.get("cl"):
        _CL_KIND_COLOR = {
            "champions":  "#4466ff",
            "europa":     "#ff7700",
            "conference": "#215131",
            "super_cup":  "#ffd700",
        }
        return _CL_KIND_COLOR.get(mi.get("cl_kind"), "#ffd24d")
    if mi.get("domestic_sc"):
        return _DSC_TXT_COLOR
    if mi.get("cup"):
        return "#c48aff"
    if mi.get("lower_cup"):
        return "#00A6A6"
    if mi.get("carabao"):
        return _CARABAO_TXT_COLOR
    if mi.get("cwc"):
        return "#00bfff"
    if mi.get("po"):
        return "#ffee55"
    return "#66ff99"


def show_toast(parent, msg, color="#cc4400", duration=1200):
    """1초 뒤 사라지는 토스트 경고"""
    lbl = QLabel(msg, parent)
    lbl.setStyleSheet(f"""
        background:{color}; color:white; font-size:13px; font-weight:bold;
        border-radius:8px; padding:10px 20px;
    """)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.adjustSize()
    pw, ph = parent.width(), parent.height()
    lbl.move((pw - lbl.width())//2, ph//2 - 40)
    lbl.raise_()
    lbl.show()
    QTimer.singleShot(duration, lbl.deleteLater)


def _card_text(icon, name, mid, bottom):
    """[2026-10 신민용 요청] 주간 일정 칸 문구 — 대회명 / 단계 / vs 상대 3줄.
    한 줄로 이어 쓰면 대회명이 긴 날 그 칸만 가로로 길어져 7칸 줄이 무너졌다.
    단계(mid)가 비면 그 줄은 빼고 2줄로 쓴다."""
    lines = [f"{icon} {name}".strip()]
    mid = (mid or "").strip()
    if mid:
        lines.append(mid)
    if bottom:
        lines.append(bottom)
    return "\n".join(lines)



def _add_team_detail_btn(lay, owner, team_id, team_name):
    """[2026-12-01 신설, 신민용 요청] 판매추진·구단 매각·완전 이적 제안 카드에 "🏟 구단 상세 보기" 버튼 — 오퍼 카드의
    "📊 최근 성적"처럼 세계 기록실 그 구단 상세를 연다(ui/world_browser_window.open_team_detail_window). 구단 id가
    없거나 만들 수 없으면 아무것도 안 넣는다(제안 창 자체는 그대로 뜬다)."""
    try:
        from ui.world_browser_window import team_detail_button
        btn = team_detail_button(owner, team_id, team_name or "")
    except Exception as _e:
        print(f"[구단 상세 보기] 버튼 생성 실패(건너뜀): {_e}")
        btn = None
    if btn is not None:
        row = QHBoxLayout()
        row.setContentsMargins(0, 2, 0, 0)
        row.addWidget(btn)
        row.addStretch(1)
        lay.addLayout(row)

# [2026-12-23 신민용 승인] 진행 바를 실제 걸리는 시간에 맞춘다(ui/progress_time.py). 화면 전용이라 없거나 고장 나도 게임은 그대로
# 진행되고, 바만 예전 방식(주 수·단계 수)으로 보인다.
try:
    from ui import progress_time as _PT
except Exception as _pt_e:
    print(f"[진행 바] 시간 예측을 쓸 수 없어 예전 방식으로 표시합니다: {_pt_e!r}")
    _PT = None
_PT_MIN_BAR = 3.0        # 1주·하루 진행은 이보다 오래 걸릴 것 같을 때만 바를 보여준다(초)


def _pt_call(meter, name, *args):
    return _PT.call(meter, name, *args) if _PT is not None else None


class _ProcessingOverlay(QWidget):
    """[2026-07 추가] 진행 버튼 클릭 시 무거운 처리(advance_days, 특히
    52→1주 시즌전환)가 도는 동안 화면 전체를 덮는 반투명 오버레이.

    기존엔 main_win.setEnabled(False) + WaitCursor(커서만 모래시계로 바뀜)뿐이라,
    시즌 전환처럼 몇 초 걸리는 처리 중엔 사용자 눈엔 그냥 '앱이 멈춘 것'과
    구분이 안 갔다(마우스를 안 움직이면 커서 모양 변화조차 못 봄). 실제 처리
    시간 자체를 줄이는 것과 별개로, "지금 뭘 하고 있는지"를 화면에 명시해서
    같은 대기시간이라도 고장으로 오인하지 않게 한다.

    [2026-08 확장, 신민용 요청: "1년 넘기기 로딩 UI가 이상하다"] 처음엔
    1년 넘기기 전용으로 별도 오버레이 클래스(_YearProgressOverlay)를 새로
    만들었는데, 화면 전체를 덮지 못하고 엉뚱한 위치/크기로 뜨는 문제가
    있었다 — 원인을 오래 추적하는 대신, 이미 정상 동작이 검증된 이
    클래스에 진행률 바(옵션)만 추가해서 재사용하는 쪽으로 바꿨다. 같은
    부모(target)·같은 geometry 계산 경로를 그대로 타므로 위치 문제가
    구조적으로 재발할 수 없다."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setStyleSheet("background: rgba(10,10,10,0.72);")
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        box = QFrame()
        box.setStyleSheet("""
            background: rgba(30,30,30,0.9); border:1px solid #555;
            border-radius:10px;
        """)
        # [2026-08 버그수정, 신민용 리포트: "로딩창 바가 왼쪽 끝에 붙어있고
        # 박스도 그거에 맞춰 줄여달라"] 실제 메인윈도우 구조(QSplitter +
        # QScrollArea 3분할)로 재현해보니, lay.setAlignment(AlignCenter)를
        # 줬는데도 이 box가 sizeHint(~378px)를 무시하고 overlay 거의 전체
        # 너비(예: 1400px 창에서 1382px)까지 늘어나는 현상이 실제로
        # 있었다 — 그 결과 안에 있는 고정폭(320px) 진행률 바가 커진 박스의
        # 왼쪽에 쏠려 보였다. 최대 너비를 명시적으로 못박아 늘어남 자체를
        # 막는다(내용물 기준 380px면 여유 있게 들어감).
        box.setMaximumWidth(380)
        box_lay = QVBoxLayout(box)
        box_lay.setContentsMargins(28, 20, 28, 20)
        box_lay.setSpacing(10)

        self._label = QLabel("⏳ 처리 중...")
        self._label.setStyleSheet("color:white; font-size:16px; font-weight:bold; background:transparent; border:none;")
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box_lay.addWidget(self._label)

        # 진행률 바 + 보조 라벨(예: "3 / 52주") — 기본은 숨김, 1년 넘기기
        # 처럼 여러 단계를 밟는 작업일 때만 show_progress()로 켠다.
        self._bar = QProgressBar()
        self._bar.setMinimum(0)
        self._bar.setFixedWidth(320)
        self._bar.setTextVisible(True)
        self._bar.setStyleSheet("""
            QProgressBar { background:#222; border:1px solid #555; border-radius:6px;
                            color:white; font-weight:bold; text-align:center; height:22px; }
            QProgressBar::chunk { background-color:#006622; border-radius:5px; }
        """)
        box_lay.addWidget(self._bar, 0, Qt.AlignmentFlag.AlignHCenter)
        self._bar.hide()

        self._sub_label = QLabel("")
        self._sub_label.setStyleSheet("color:#999; font-size:11px; background:transparent; border:none;")
        self._sub_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box_lay.addWidget(self._sub_label)
        self._sub_label.hide()

        lay.addWidget(box, 0, Qt.AlignmentFlag.AlignCenter)
        self.hide()
        # [2026-12-23] 시간에 맞춘 바 — 0.1초마다 예측(meter)을 읽어 그리기만 한다. 게임은 다른 스레드에서 돌고 이걸 기다리지 않는다.
        self._meter, self._note = None, ""
        self._tick = QTimer(self)
        self._tick.setInterval(100)
        self._tick.timeout.connect(self._draw_meter)

    def show_timed(self, text, meter, note=""):
        """시간에 맞춘 바. meter: ui.progress_time.Meter, note: 아래 줄 앞에 붙일 글("31 / 52주")."""
        self._label.setText(text)
        self._meter, self._note = meter, note
        self._bar.setMaximum(1000)
        self._bar.show()
        self._sub_label.show()
        self._draw_meter()
        self._tick.start()
        self._reposition_and_show()

    def set_note(self, text, note):
        """떠 있는 바의 글만 바꾼다(바는 그대로 흘러간다)."""
        self._label.setText(text)
        self._note = note

    def _draw_meter(self):
        v = _pt_call(self._meter, "view")
        if v is None:
            return
        self._bar.setValue(int(v[0] * 1000))
        self._bar.setFormat(f"{int(v[0] * 100)}%")
        self._sub_label.setText(" · ".join(x for x in (self._note, _PT.left_text(v[1])) if x))

    def _stop_meter(self):
        self._tick.stop()
        self._meter = None
        self._bar.setFormat("%p%")

    def hideEvent(self, e):
        if not e.spontaneous():      # [2026-12-23 버그수정] 게임 창을 최소화한 것(운영체제가 보낸 숨김)이면 바를 멈추지 않는다
            self._stop_meter()
        super().hideEvent(e)

    def _reposition_and_show(self):
        if self.parent():
            self.setGeometry(self.parent().rect())
        self.raise_()
        self.show()
        from PyQt6.QtWidgets import QApplication
        QApplication.processEvents()

    def show_message(self, text):
        """단순 텍스트만 보여주는 기존 방식(진행률 바는 숨김)."""
        self._stop_meter()
        self._label.setText(text)
        self._bar.hide()
        self._sub_label.hide()
        self._reposition_and_show()

    def show_progress(self, text, done: int, total: int, unit: str = "주"):
        """[2026-08 신설] 진행률 바가 있는 버전 — 1년 넘기기처럼 여러 단계로
        나뉘는 작업에 쓴다. 이미 떠 있는 상태에서 done/total만 바꿔가며
        반복 호출해도 된다(매번 geometry를 다시 잡으므로 창 크기 변경에도
        안전).
        [2026-08 확장, 신민용 요청: "시즌전환도 얼마나 남았는지 보이면
        좋겠다"] unit 파라미터 추가 — 기존 1년 넘기기는 "N / 52주"(기본값
        그대로), 시즌전환 내부 단계 표시는 "N / 4단계"처럼 다른 단위를
        쓸 수 있게 일반화."""
        self._stop_meter()
        self._label.setText(text)
        self._bar.show()
        self._sub_label.show()
        self._bar.setMaximum(max(1, total))
        self._bar.setValue(done)
        self._sub_label.setText(f"{done} / {total}{unit}")
        self._reposition_and_show()

TRAIN_OPTS_KO = ["고강도","중강도","강점훈련","약점훈련","저강도","포지션 훈련","휴식","유스 경기"]
TRAIN_MAP_KO  = {"고강도":"고강도","중강도":"중강도",
                  "강점훈련":"강점훈련","약점훈련":"약점훈련","저강도":"저강도","휴식":"휴식",
                  "포지션 훈련":"포지션훈련",      # [2026-12-25] 익힐 자리 숙련도(subpos/my_subpos.py)
                  "유스 경기":"유스경기"}
# [2026-12-07 MYG, 신민용 확정] 유스 경기 — 가상 유스 소속 중, 시즌(전·후반기) 주에만, 7일 묶음에 1번,
# 그 묶음에 실제 경기(국대·올림픽 포함)가 하나라도 있으면 불가, 다음 날은 강제 휴식. 부상·복무 중 불가.
_YM_LABEL = "유스 경기"
# [2026-07 변경, 신민용 요청] 기존엔 월~금 중강도 위주 + 토 저강도 + 일 휴식
#   이었는데, 격일로 고강도 훈련 후 하루 쉬는 패턴(월 고강도-화 휴식-수 고강도-
#   목 휴식-금 고강도-토 휴식-일 휴식)으로 기본값을 변경. 실전처럼 하루
#   빡세게 훈련하고 다음날 회복하는 루틴을 기본으로 삼되, 사용자가 각 요일
#   콤보박스에서 언제든 자유롭게 바꿀 수 있는 건 그대로다(이건 어디까지나
#   초기 기본값일 뿐).
TRAIN_DEFAULTS = ["고강도","휴식","고강도","휴식","고강도","휴식","휴식"]


def _ym_pick_ok(d, p):
    """[2026-12-08 MYG] 그날 콤보에서 유스 경기를 고를 수 있는가 — 가상 유스 소속, 부상·복무 아님(시즌 여부 무관)."""
    if not p or not p.get("vy_team_id") or p.get("injured"):
        return False
    return not _mil_duty(d, p)


def _ym_season(d):
    """[MYG] 시즌(전·후반기) 주인가 — 아니면(프리시즌·중간 비시즌·국제대회 구간) 비시즌."""
    from constants import SEASON_PHASES, day_to_week
    w = day_to_week(d)
    a, b = SEASON_PHASES["first_half"]
    c, e = SEASON_PHASES["second_half"]
    return a <= w <= b or c <= w <= e


def _ym_day_ok(d, p):
    """[MYG] 그날 실제 유스 경기가 열리는가(묶음 단위 조건 — 실제 경기·1회 제한 — 은 호출부에서)."""
    return _ym_pick_ok(d, p) and _ym_season(d)


# [2026-12-08 신민용 확정] 비시즌에 고른 유스 경기는 고강도 훈련으로 처리 — 1주차에 유스 경기를 넣은 패턴으로 1년 넘기기를
# 해도 시즌 주엔 유스 경기, 비시즌 주엔 고강도로 돈다. 고강도로 바뀐 날은 다음 날 강제 휴식이 없다(실제 유스 경기만 있음).
_YM_OFF_AS = "고강도"


def _ym_sanitize(sched, p):
    """[MYG] 일정 묶음에 유스 경기 규칙 적용: 비시즌은 고강도로, 조건 미달·두 번째 선택은 휴식으로,
    (시즌 중 실제) 유스 경기 다음 날은 강제 휴식. 묶음 첫날은 직전 처리일 활동(last_training_type)으로 판정한다(주 경계)."""
    has_match = any(t == "경기" for _d, t, _x in sched)
    out, seen = [], False
    for i, (d, t, det) in enumerate(sched):
        if t == "유스경기":
            if seen or not _ym_pick_ok(d, p):
                t = "휴식"
            elif not _ym_season(d):
                t = _YM_OFF_AS              # [2026-12-08] 비시즌 → 고강도(묶음 1번 제한은 같이 센다)
                seen = True
            elif has_match:
                t = "휴식"
            else:
                seen = True
        prev = out[-1][1] if out else ("유스경기" if (p or {}).get("last_training_type") == "유스경기" else None)
        if prev == "유스경기" and t not in ("경기",) and not _mil_duty(d, p):
            t = "휴식"
        out.append((d, t, det))
    return out


def _mil_duty(d, p):
    """[2026-10 신민용 확정] 복무 중이면 그날 고정 일정("일과"/"유격"/"혹한기"/"휴식"), 아니면 None."""
    try:
        from game_engine import my_military_duty
        return my_military_duty(d, p)
    except Exception:
        return None


# 복무 일정 카드 표시(아이콘, 글자색, 배경)
_MIL_DUTY_STYLE = {
    "일과":   ("🪖 일과",   "#c5e17a", "#1f2a1a"),
    "유격":   ("🪖 유격",   "#ffb347", "#3a2a12"),
    "혹한기": ("❄️ 혹한기", "#a8e0ff", "#16263a"),
    "휴식":   ("🛌 휴식",   "#88bbff", "#1a243a"),
}
# [일 단위 전환] 진행 묶음 크기 = 7일(1주). 기존엔 4주(월 단위) 묶음이었다.
DAY_BUNDLE_SIZE = 7
# [2026-12-25] 주간 일정 카드가 처음부터 비워 두는 글자 줄 수(대회명·단계·상대가 이 줄 수 안이면 칸 높이가 안 변한다)
SCHED_RESERVE_LINES = 4

CENTER_STYLE = """
QWidget { background-color: #1e1e1e; color: #cccccc; font-size: 12px; }
#phaseLabel { color: #00cc44; font-size: 14px; font-weight: bold; }
#noMatch    { color: #666666; font-size: 12px; }
#weekFrame  { background-color: #252525; border:1px solid #333; border-radius:6px; }
#weekFrame[weekend="true"] { background-color: #3a1a1a; border:1px solid #7a3030; border-radius:6px; }
#weekTitle  { color: #aaaaaa; font-size: 11px; }
QComboBox   { background-color:#2a2a2a; color:#cccccc;
              border:1px solid #444; border-radius:4px; padding:4px; }
QComboBox QAbstractItemView { background-color:#2a2a2a; color:#cccccc;
                               selection-background-color:#3a6a3a; }
QComboBox:disabled { color:#666; background-color:#222; }
#stressHint { color: #888888; font-size: 10px; }
#advBtn     { background-color:#006622; color:white; font-size:14px;
              font-weight:bold; padding:10px; border-radius:6px; border:none; }
#advBtn:hover { background-color:#008833; }
#modeBtn    { background-color:#333; color:#cccccc; font-size:12px;
              font-weight:bold; padding:10px; border-radius:6px; border:1px solid #555; }
#modeBtn:hover  { background-color:#444; }
#modeBtn:checked { background-color:#664400; color:#ffdd88; border:1px solid #886600; }
/* 전환 가능할 때(묶음 시작 전) 파란색으로 강조 */
#modeBtn[switchable="true"] { background-color:#1a4d8f; color:#ffffff; border:1px solid #3a7fd5; }
#modeBtn[switchable="true"]:hover { background-color:#2360ad; }
#modeBtn:disabled { background-color:#2a2a2a; color:#555; border:1px solid #3a3a3a; }
#previewBox { background-color:#3a3a3a; border:none; border-radius:4px; }
#pvHead     { background-color:#2e2e2e; color:#dddddd; font-weight:bold;
              padding:5px 8px; }
#pvKey      { background-color:#262626; color:#bbbbbb; padding:4px 8px; }
#pvVal      { background-color:#202020; color:#eeeeee; padding:4px 8px; }
#actBtn     { background-color:#2a2a2a; color:#cccccc;
              border:1px solid #444; border-radius:4px; padding:6px; font-size:12px; }
#actBtn:hover { background-color:#383838; }
#actBtn:disabled { color:#444; }
#mgrLabel   { color: #888888; font-size: 12px; }
QFrame#div  { background-color: #2a2a2a; }
"""

# 팝업(재계약·대표팀 선택) 공용 다크 스타일 — offer_window 톤과 통일

def _sale_actual_discount_pct(proposal):
    """[2026-12-11 신민용 확정] 판매 금액의 실제 할인율(%) = 1 − 판매 금액 ÷ 시장가. 판매 금액에 새 연봉 하한이 걸리면
    명목 할인율(discount_pct)과 달라지므로 실제 값을 보여준다. 시장가가 없으면 명목 값."""
    try:
        mf = float(proposal.get("market_fee") or 0)
        if mf > 0:
            return max(0, int(round((1.0 - float(proposal.get("transfer_fee") or 0) / mf) * 100)))
    except Exception:
        pass
    return int((proposal.get("discount_pct") or 0) * 100)

_DIALOG_STYLE = """
QDialog { background:#1e1e1e; color:#ccc; }
QLabel  { color:#cccccc; font-size:13px; }
#dlgHeader { color:#00cc44; font-size:15px; font-weight:bold; }
#dlgCard   { background:#252525; border:1px solid #333; border-radius:8px; }
#dlgSpin   { background:#2a2a2a; color:#fff; border:1px solid #444;
             border-radius:4px; padding:6px; font-size:13px; }
#dlgSpin::up-button, #dlgSpin::down-button { width:18px; background:#333; border:none; }
#dlgSpin::up-arrow   { image:none; border-left:4px solid transparent; border-right:4px solid transparent;
                       border-bottom:6px solid #aaa; }
#dlgSpin::down-arrow { image:none; border-left:4px solid transparent; border-right:4px solid transparent;
                       border-top:6px solid #aaa; }
#dlgOk   { background:#2a6a2a; color:white; border:none; border-radius:6px;
           padding:9px 14px; font-size:13px; font-weight:bold; }
#dlgOk:hover { background:#3a8a3a; }
#dlgOk:disabled { background:#2a2a2a; color:#666; }
#dlgNo   { background:#7a2222; color:white; border:none; border-radius:6px;
           padding:9px 14px; font-size:13px; font-weight:bold; }
#dlgNo:hover { background:#9a3030; }
#dlgNo:disabled { background:#2a2a2a; color:#666; }
#dlgChoice { background:#1a4d8f; color:white; border:1px solid #3a7fd5;
             border-radius:6px; padding:12px 14px; font-size:14px; font-weight:bold; }
#dlgChoice:hover { background:#2360ad; }
#negBtn  { background:#2a2a6a; color:white; border:none; border-radius:4px;
           padding:6px 14px; font-size:12px; }
#negBtn:hover { background:#3a3a8a; }
#negBtn:disabled { background:#2a2a2a; color:#555; }
QPushButton { background:#333; color:#ccc; border:none; border-radius:6px;
              padding:9px 14px; font-size:13px; }
QPushButton:hover { background:#444; }
QPushButton:disabled { background:#2a2a2a; color:#555; }
QComboBox {
    background:#2a2a2a; color:#eee; border:1px solid #444;
    border-radius:4px; padding:4px 6px; font-size:13px;
}
QComboBox:disabled { color:#666; }
QComboBox QAbstractItemView {
    background:#2a2a2a; color:#ccc; selection-background-color:#3a6a3a;
}
"""


class _AdvanceWorker(QThread):
    """일자/시즌 진행(advance_days)을 백그라운드 스레드에서 처리.

    52→1주 시즌전환 시 _end_of_season → run_ai_offseason(AI 생애주기,
    수만 명 규모) 등 무거운 DB 작업이 한꺼번에 일어나는데, 이걸 메인(UI)
    스레드에서 그대로 부르면 그 시간만큼 화면이 완전히 멈춘다(체감 렉).
    실제 계산 시간 자체는 줄이지 않지만, 별도 스레드에서 돌려 이벤트 루프가
    막히지 않게 하면 사용자 입장에서 "멈춤"은 사라진다.

    [스레드 안전] database.py의 풀 커넥션은 check_same_thread=False로 열려
    있어 이 워커 스레드에서도 그대로 재사용 가능하다. 단, SQLite 커넥션을
    여러 스레드가 '동시에' 건드리는 건 안전하지 않으므로, 워커가 도는 동안
    메인 스레드가 DB에 접근하지 않도록 UI 쪽(CenterPanel._advance)에서
    main_win 전체를 비활성화해 직렬화를 보장한다."""
    finished_ok = pyqtSignal()
    failed = pyqtSignal(str)
    # [2026-08 신설, 신민용 요청: "시즌 전환 처리 중... 이거 얼마나 남았는지
    # 표시 안 되나"] run_ai_offseason의 4단계(나이/성장→은퇴/신인→이적시장→
    # 포메이션)마다 1회씩 emit — pyqtSignal은 워커 스레드에서 emit해도
    # Qt가 알아서 메인(GUI) 스레드로 큐잉해 전달하므로 직접 위젯을 건드리지
    # 않아도 스레드 안전하다.
    stage_progress = pyqtSignal(int, int, str)

    def __init__(self, schedule, parent=None):
        super().__init__(parent)
        self._schedule = schedule

    def run(self):
        try:
            advance_days(self._schedule,
                         progress_cb=lambda done, total, label:
                             self.stage_progress.emit(done, total, label))
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.failed.emit(str(e))
            return
        self.finished_ok.emit()


class CenterPanel(QWidget):
    def __init__(self, main_win=None):
        super().__init__()
        self.main_win = main_win
        self.setStyleSheet(CENTER_STYLE)
        self._join_used        = False   # 이번 달 팀 입단 버튼 사용 여부
        self._skip_join_lock   = False   # 전부 결렬→1년 훈련 보류 플래그
        self._auto_offer_shown = False   # 이번 구간 자동 오퍼 표시 여부
        self._join_reminder_shown_week = None   # 팀 없음 알림 중복 방지(주차별 1회)
        # ── 1주씩 보기 상태 ──
        # _step_mode : 1주씩 보기 on/off
        # _locked_sched : 하루씩 진행 시작 시 고정한 1주(7일) 일정 (7개)
        # _step_idx : 현재 묶음에서 진행한 주 수 (0~3). 0이면 묶음 시작 전.
        self._step_mode    = False
        self._locked_sched = None
        self._step_idx     = 0
        # ── 1년 넘기기 상태 ── [2026-08 신설, 신민용 요청: "팀 없을 때 1년
        # 넘기기". 팀이 없을 때만 선택 가능한 별도 모드 — 켜져 있으면
        # _advance()가 1주씩 52번을 자동으로 이어서 진행하며, 매 주마다
        # 처음 설정해둔 7일 패턴을 그대로 반복한다. day/week 모드와 달리
        # 세이브에 영속화하지 않는다(한 번 눌러 끝까지 도는 일회성 동작).
        self._year_mode        = False   # 모드 선택 상태(메뉴에서 "1년" 선택함)
        self._year_active      = False   # 실제로 52주 루프가 도는 중인지
        self._year_pattern     = None    # 반복할 7일 패턴(콤보 텍스트 리스트)
        self._year_weeks_total = 0
        self._year_weeks_done  = 0
        self._year_paused      = False   # 중단됐지만 이어서 재개 가능한 상태
        # [2026-08 신설, 신민용 요청: "1년 말고 내가 원하는 연도를 입력하는
        # 창도 추가해달라"] 몇 년을 반복할지 — 메뉴의 "1년 넘기기"는 1,
        # "원하는 연도 입력"으로 고르면 그 값(예: 10)이 들어간다.
        self._year_target_years = 1
        # [2026-12-25 신설, 신민용 요청: "정확한 날짜 — 1년 50주차처럼 세부적으로"] 0이 아니면 '정확한 날짜' 모드의 총 진행 주 수
        # (52×년 + 주). 0이면 예전 그대로 _year_target_years년.
        self._year_exact_weeks = 0
        self._restoring    = False   # 복원 중 콤보 시그널이 저장을 되부르는 것 방지
        # [2026-07 추가] 경기 전날 강제휴식이 원래 선택을 덮어쓴 뒤, 그 경기가
        # 없어졌을 때(일정 재생성 등) 원래 선택으로 되돌리기 위한 저장소.
        # {day(정수, 연중 일자): 사용자가 마지막으로 '직접' 고른 문자열}
        self._day_prefs    = {}
        self._proc_overlay = None   # 진행 중 오버레이(지연 생성)
        self._pt_meter = None       # [2026-12-23] 진행 바 시간 예측(ui/progress_time) — 없으면 예전 방식 바
        self._pt_at = []            # 1년 넘기기: 각 주가 시작하는 단계 번호
        self._pt_season = None      # 지금 도는 시즌 전환(52주차)의 첫 단계 번호
        self._build()
        # 세이브에 저장된 메인 화면 상태(모드/묶음/콤보)를 복원한다.
        self._restore_ui_state()
        # [2026-07 신설, 신민용 요청] 오퍼/입단 창을 결정 내리기 전에 껐다
        # 켰다면(또는 창이 열린 채로 앱이 종료됐다면), 새로 랜덤 생성하지
        # 않고 저장된 상태 그대로 창을 다시 띄운다(재접속 오퍼 리롤 방지).
        # 위젯이 완전히 표시된 뒤 뜨도록 한 틱 지연시킨다.
        QTimer.singleShot(0, self._restore_pending_offer_window)
        # [2026-08 신설, 3단계] 판매추진 제안 창도 결정 전에 앱을 껐다 켰으면
        # 그대로 다시 띄운다 — 저장된 proposal JSON을 새로 생성하지 않고
        # 그대로 재사용.
        QTimer.singleShot(0, self._restore_pending_sale_push)

    def _restore_pending_sale_push(self):
        p = get_player()
        if p and p.get("sale_push_proposal_json"):
            self._show_sale_push_proposal(p)
        # [2026-10 신설] 임대처 완전 영입 제안도 결정 전에 껐으면 다시 띄운다.
        p = get_player()
        if p and p.get("loan_buy_proposal_json"):
            self._show_loan_buy_proposal(p)
        # [2026-10 신설] 구단 임대 추진 제안도 결정 전에 껐으면 다시 띄운다.
        p = get_player()
        if p and p.get("club_loan_proposal_json"):
            self._show_club_loan_proposal(p, force=True)

    # ── 빌드 ─────────────────────────────────────

    def _build(self):
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(12,12,12,12)
        self.lay.setSpacing(8)
        self.lay.setAlignment(Qt.AlignmentFlag.AlignTop)

        # 페이즈 라벨 + [2026-07 신설] 우측에 다음 주 미리보기(작은 박스 7개).
        #   신민용 요청: "중앙 화면 우측에 다음주 일정이 간단하게 표시되는건
        #   어떨까? 네모 7개, 대회 종류에 따라 색이 다르게" — 리그=초록,
        #   컵=보라, 챔스=황금, 국대(월드컵/대륙컵)=주황, 국대(그 외)=빨강,
        #   경기 없는 날=회색. 4번 색상 규칙과 동일하게 맞춘다.
        phase_row = QHBoxLayout(); phase_row.setSpacing(8)
        self.lbl_phase = QLabel("비시즌  |  1990년 1시즌  1일차")
        self.lbl_phase.setObjectName("phaseLabel")
        phase_row.addWidget(self.lbl_phase, 1)

        self.nwp_boxes: list[QLabel] = []
        nwp_row = QHBoxLayout(); nwp_row.setSpacing(3)
        # [2026-08 신설, 신민용 요청] 이 박스 7개가 "다음주" 일정 미리보기라는
        # 걸 한눈에 알 수 있도록 좌측에 라벨을 붙인다(예전엔 라벨 없이
        # 박스만 있어서 뭘 나타내는지 문구로는 알 수 없었다 — 툴팁에만 있었음).
        nwp_lbl = QLabel("다음주"); nwp_lbl.setStyleSheet(
            "color:#999; font-size:11px; font-weight:bold;")
        nwp_row.addWidget(nwp_lbl)
        for _ in range(DAY_BUNDLE_SIZE):
            b = QLabel("")
            b.setFixedSize(14, 14)
            b.setStyleSheet("background:#333;border-radius:3px;")
            self.nwp_boxes.append(b)
            nwp_row.addWidget(b)
        nwp_wrap = QWidget(); nwp_wrap.setLayout(nwp_row)
        # [2026-08 색상 통일] 아래 색상 표는 이제 _match_card_color()가
        # 실제 주간일정카드와 공유하는 판정 순서를 그대로 따른다.
        nwp_wrap.setToolTip("다음 주 일정 미리보기 (초록=리그, 보라=컵, 하늘=CWC, "
                            "노랑=승강PO, 블루=챔스/오렌지=유로파/그린=컨퍼런스/골드=슈퍼컵, "
                            "레드=국대 본선/핑크=국대 예선·기타, 은색 테두리=U-23 올림픽, 회색=경기 없음)")
        phase_row.addWidget(nwp_wrap, 0)
        self.lay.addLayout(phase_row)

        self.lbl_no_match = QLabel("이번 주 경기 없음")
        self.lbl_no_match.setObjectName("noMatch")
        self.lay.addWidget(self.lbl_no_match)

        # [일 단위 전환] 1주(7일) 스케줄 — 하루에 콤보박스 1개(그날의 훈련/휴식,
        #   경기 있는 날은 자동으로 "⚽ 경기" 표시로 대체).
        sched_row = QHBoxLayout(); sched_row.setSpacing(6)
        self.week_combos : list[QComboBox] = []   # 이제 '주'가 아니라 '일' 7개를 담음
        self.week_ym_btns = []      # [MYG] 유스 경기 옮기기 버튼
        self.week_hints  : list[QLabel]    = []
        self.week_frames : list[QFrame]    = []

        day_labels_kr = ["월", "화", "수", "목", "금", "토", "일"]
        for i in range(DAY_BUNDLE_SIZE):
            f = QFrame(); f.setObjectName("weekFrame")
            is_weekend = i >= 5   # 토(5), 일(6)
            # [2026-07 수정] 예전엔 주말 콤보박스 자체를 빨갛게 칠했는데,
            # 원하는 모습은 "선택창(콤보박스)은 평일과 똑같은 회색이고, 그
            # 바깥 박스(프레임) 테두리만 빨간색"이었다. 그래서 색을
            # 콤보박스가 아니라 f(QFrame)에 dynamic property로 표시하고,
            # #weekFrame[weekend="true"] 스타일시트 규칙이 그걸 읽어서
            # 배경/테두리만 빨갛게 바꾼다 — 진행 중인 날(글로우 효과) 표시와
            # 겹쳐도 _set_glow()가 setStyleSheet("")로 되돌릴 때 이 규칙이
            # 그대로 다시 적용되므로 서로 안 부딪힌다.
            f.setProperty("weekend", True if is_weekend else False)
            fl = QVBoxLayout(f); fl.setContentsMargins(6,8,6,8); fl.setSpacing(4)

            wl = QLabel(day_labels_kr[i]); wl.setObjectName("weekTitle")
            wl.setAlignment(Qt.AlignmentFlag.AlignCenter)

            cb = QComboBox(); cb.addItems(TRAIN_OPTS_KO)
            cb.setCurrentText(TRAIN_DEFAULTS[i])
            cb.currentTextChanged.connect(self._update_preview)
            cb.currentTextChanged.connect(lambda t, _i=i: self._ym_combo_changed(_i, t))   # [MYG] 유스 경기
            # [2026-07 추가] 경기 전날 강제 휴식(_get_match_for_day 로직)이
            # 콤보를 "휴식"으로 덮어쓰는데, 이걸 currentText로만 관리하면
            # 나중에 그 경기가 사라졌을 때(일정 재생성 등) 원래 사용자가
            # 골라뒀던 훈련으로 못 돌아가고 "휴식"에 그대로 눌러앉는 버그가
            # 있었다. cb.isEnabled()가 False일 때(=강제 잠금 중일 때)는
            # 이 시그널이 내가 프로그램적으로 setCurrentText한 것이지 실제
            # 사용자 입력이 아니므로 저장하지 않는다 — 그래서 항상
            # setEnabled(False)를 setCurrentText보다 먼저 호출해야 한다
            # (아래 refresh()의 강제 잠금 코드도 그 순서를 지킨다).
            cb.currentTextChanged.connect(
                lambda text, idx=i: self._on_day_combo_changed(idx, text))

            # 경기 있을 때 대체 표시용 라벨
            ml = QLabel("⚽ 경기"); ml.setObjectName("matchLabel")
            ml.setAlignment(Qt.AlignmentFlag.AlignCenter)
            # [2026-10 신민용 요청: "대회명이 길면 칸이 무너진다"] 대회명/단계/상대를 줄로 나눠
            # 보여주고, 그래도 긴 팀명은 칸을 넓히지 않고 줄바꿈되게 한다.
            ml.setWordWrap(True)
            ml.setStyleSheet("color:#ffcc00;font-weight:bold;font-size:12px;"
                             "background:#1a3a1a;border-radius:4px;padding:4px;")
            ml.hide()

            hl = QLabel(""); hl.setObjectName("stressHint")
            hl.setAlignment(Qt.AlignmentFlag.AlignCenter)

            # [2026-12-07 MYG] 유스 경기 다음 날(강제 휴식) 카드에서도 유스 경기를 고를 수 있게 — 누르면 유스 경기를 이 날로 옮긴다
            ymb = QPushButton("⚽ 유스 경기로 변경"); ymb.setObjectName("ymMoveBtn")
            ymb.setStyleSheet("font-size:11px;padding:2px 4px;")
            ymb.clicked.connect(lambda _=False, idx=i: self._ym_move_here(idx))
            ymb.hide()
            self.week_ym_btns.append(ymb)

            # [2026-12-25] 남는 높이는 경기 카드(ml)가 다 받는다 — 요일·스트레스 줄은 제 높이 그대로.
            for _lb in (wl, hl):
                _lb.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            _mp = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
            _mp.setHeightForWidth(True)          # 줄바꿈 라벨: 폭에 따라 필요한 높이를 계속 계산하게
            ml.setSizePolicy(_mp)

            fl.addWidget(wl); fl.addWidget(cb); fl.addWidget(ml); fl.addWidget(hl); fl.addWidget(ymb)

            # "진행할 날" 강조용 형광 발광 효과 (평소엔 꺼둠)
            glow = QGraphicsDropShadowEffect(f)
            glow.setColor(QColor("#00ff88"))
            glow.setOffset(0, 0)
            glow.setBlurRadius(0)
            f.setGraphicsEffect(glow)
            glow.setEnabled(False)
            anim = QPropertyAnimation(glow, b"blurRadius", self)
            anim.setStartValue(10)
            anim.setEndValue(30)
            anim.setDuration(900)
            anim.setEasingCurve(QEasingCurve.Type.InOutSine)
            anim.setLoopCount(-1)      # 무한 반복 (숨쉬듯 펄스)
            f._glow = glow
            f._glow_anim = anim

            self.week_frames.append(f)
            self.week_combos.append(cb)
            self.week_hints.append(hl)
            # [2026-10] 7칸을 같은 폭으로 — 글자 길이에 따라 칸 폭이 들쭉날쭉해지지 않게.
            sched_row.addWidget(f, 1)

        self.lay.addLayout(sched_row)
        self._sched_row = sched_row

        # 진행 버튼 + 모드 토글
        adv_row = QHBoxLayout(); adv_row.setSpacing(8)
        self.adv_btn = QPushButton("▶▶  이번 주 진행")
        self.adv_btn.setObjectName("advBtn")
        self.adv_btn.clicked.connect(self._advance)
        adv_row.addWidget(self.adv_btn, 1)

        # 하루씩/1주씩/1년 모드 선택
        self.btn_mode = QPushButton("📅 1주씩")
        self.btn_mode.setObjectName("modeBtn")
        self.btn_mode.setToolTip("클릭하면 하루씩 / 1주씩 / 1년 넘기기 중 선택합니다")
        self.btn_mode.clicked.connect(self._show_mode_menu)
        adv_row.addWidget(self.btn_mode)
        self.lay.addLayout(adv_row)

        # [2026-11 신설, 신민용 요청: "키보드 엔터를 누르면 다음주(진행 버튼)를 클릭할 수 있게"]
        # 메인 창이 활성 창일 때 Enter(본체 Return·숫자패드 Enter 둘 다)를 누르면 진행 버튼을
        # 누른 것과 똑같이 동작한다(버튼에 떠 있는 모드 그대로 — 이번 주/하루/1년 넘기기).
        #   - WindowShortcut: 다른 창(경기 상세, 세계 기록실, 확인 창 등)이 앞에 있으면 그 창이
        #     Enter를 받고 여기선 반응하지 않는다. 콤보 목록이 펼쳐져 있을 때도 마찬가지.
        #   - 버튼이 비활성(진행 중)이면 무시 → 진행 중에 Enter를 눌러도 두 번 돌지 않는다.
        #   - setAutoRepeat(False): Enter를 꾹 누르고 있어도 한 번만 진행한다.
        from PyQt6.QtGui import QShortcut, QKeySequence
        self._enter_shortcuts = []
        for _key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            _sc = QShortcut(QKeySequence(_key), self)
            _sc.setContext(Qt.ShortcutContext.WindowShortcut)
            _sc.setAutoRepeat(False)
            _sc.activated.connect(self._on_enter_advance)
            self._enter_shortcuts.append(_sc)

        # 예상 변화 박스
        # [2026-11 레이아웃 변경, 신민용 요청: "이번 주 예상 변화가 한 줄을 다
        # 차지하는데, 좌측에 칸(표)으로 깔끔하게 밀어두고 우측에 다른 걸 만들
        # 공간을 비워줘"] 예전엔 QVBoxLayout에 "예상 스트레스: +0" 문장 라벨을
        # 세로로 쌓아 가로폭을 전부 썼다. 이제는 [항목 | 값] 2열 표를 좌측
        # 고정폭으로 두고, 그 오른쪽은 self.preview_side_lay(빈 영역)로 남겨
        # 이후 기능(구단 구매 등)을 붙일 수 있게 한다.
        # 표의 칸 구분선은 frame 배경(#3a3a3a)을 1px grid 간격으로 비치게 해서 그린다.
        pv_row = QHBoxLayout(); pv_row.setSpacing(10)
        pvbox = QFrame(); pvbox.setObjectName("previewBox")
        pvbox.setFixedWidth(230)
        pvgrid = QGridLayout(pvbox)
        pvgrid.setContentsMargins(1, 1, 1, 1)
        pvgrid.setSpacing(1)
        pvgrid.setColumnStretch(0, 3)
        pvgrid.setColumnStretch(1, 2)

        pv_head = QLabel("이번 주 예상 변화"); pv_head.setObjectName("pvHead")
        pv_head.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pvgrid.addWidget(pv_head, 0, 0, 1, 2)

        def _pv_row(r, name, init):
            k = QLabel(name); k.setObjectName("pvKey")
            v = QLabel(init); v.setObjectName("pvVal")
            v.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            pvgrid.addWidget(k, r, 0); pvgrid.addWidget(v, r, 1)
            return k, v

        # lbl_pv_* 는 이제 '값' 칸만 가리킨다(텍스트는 "+3"처럼 숫자만).
        # 하드모드 숨김은 행 단위여야 해서 항목명 칸(_key)도 따로 들고 있는다.
        self.lbl_pv_stress_key, self.lbl_pv_stress = _pv_row(1, "스트레스", "+0")
        self.lbl_pv_happy_key,  self.lbl_pv_happy  = _pv_row(2, "행복도", "+0")
        # [2026-08 신설, 신민용 확정: "예상 스트레스/예상 행복도는 있는데
        # 예상 신체부담 수치는 없어"] 신체 부담(injury_load)도 같은 자리에
        # 같은 형태로 미리보기 추가.
        self.lbl_pv_load_key,   self.lbl_pv_load   = _pv_row(3, "신체부담", "+0")
        self.lbl_pv_match_key,  self.lbl_pv_match  = _pv_row(4, "경기 수", "0경기")
        # refresh()의 주간 카드 루프에서 실제 경기일 수를 세어 여기에 담는다.
        self._pv_match_count = 0
        pv_row.addWidget(pvbox, 0, Qt.AlignmentFlag.AlignTop)

        # 우측 빈 영역 — 이후 기능 배치용 자리(현재는 비어 있음).
        self.preview_side = QWidget()
        self.preview_side_lay = QVBoxLayout(self.preview_side)
        self.preview_side_lay.setContentsMargins(0, 0, 0, 0)
        self.preview_side_lay.setSpacing(6)
        # [2026-12-19 가문 6단계] 가족 상자 — 가계도 간단보기(나·자녀·손주) + 결혼하기·자녀 갖기·그만 낳기.
        # 높이는 예상 변화 표와 같게(아래 일정·버튼 줄이 밀리지 않게). 남는 폭은 전부 쓴다.
        # [2026-12-19] 가족 상자(왼쪽 3) + 내 구단 상자(오른쪽 2)를 같은 줄에 — 내 구단은 아직 자리만(ui/owner_box.py).
        _side_row = QHBoxLayout()
        _side_row.setContentsMargins(0, 0, 0, 0)
        _side_row.setSpacing(6)
        try:
            from family.ui_box import FamilyBox
            self.family_box = FamilyBox(self, height_ref=pvbox)
            self.family_box.tree_clicked.connect(self._open_family_window)
            self.family_box.changed.connect(self._on_family_changed)
            self.family_box.hide()
            _side_row.addWidget(self.family_box, 3, Qt.AlignmentFlag.AlignTop)
        except Exception as _fe:
            print(f"[가문] 가족 상자 생성 오류: {_fe}")
            self.family_box = None
        try:
            from ui.owner_box import OwnerBox
            self.owner_box = OwnerBox(self, height_ref=pvbox)
            self.owner_box.changed.connect(self._on_owner_changed)
            self.owner_box.clicked.connect(self._open_owner_window)     # [2026-12-19] 누르면 내 구단 창
            self.owner_box.open_record.connect(self._open_world_record)     # [2026-12-22] 구단 구매 창의 기록실 버튼
            _side_row.addWidget(self.owner_box, 2, Qt.AlignmentFlag.AlignTop)
        except Exception as _oe:
            print(f"[구단주] 내 구단 상자 생성 오류: {_oe}")
            self.owner_box = None
        self.preview_side_lay.addLayout(_side_row)
        pv_row.addWidget(self.preview_side, 1)
        self.lay.addLayout(pv_row)

        # [2026-07 신설, 신민용 요청: "8강(예정)/4강(예정)처럼 참가팀이
        # 아직 안 정해진 다음 라운드도 메인 화면에 미리 보이면 좋겠다"]
        # 이번 주 그리드엔 '오늘' 기준 7일치만 보이는데, 국제대회 토너먼트는
        # 이제 라운드 전체가 대회 시작 시점에 이미 day가 확정돼 있으므로
        # (intl_engine._precreate_ko_shell), 아직 그 주가 오지 않았어도
        # "다음 라운드가 언제인지"는 미리 알 수 있다 — 내 국가가 아직
        # 대회에 살아있다면, 그 다음 라운드의 예정일을 별도 줄로 보여준다.
        self.lbl_next_intl = QLabel("")
        self.lbl_next_intl.setObjectName("nextIntlPreview")
        self.lbl_next_intl.setStyleSheet(
            "color:#ffaa33;font-weight:bold;font-size:12px;padding:2px 4px;")
        self.lbl_next_intl.hide()
        self.lay.addWidget(self.lbl_next_intl)

        # [2026-07 신설, 신민용 리포트: "이것도 월드컵처럼 다음 일정
        # 표시가 있어야 하는거 아냐?"] 승강 플레이오프도 intl과 동일한
        # 패턴 — 44주 전체에 걸쳐 내 팀 매치가 이미 day까지 확정된
        # 상태라 미리 보여줄 수 있다.
        self.lbl_next_po = QLabel("")
        self.lbl_next_po.setObjectName("nextPoPreview")
        self.lbl_next_po.setStyleSheet(
            "color:#ffee55;font-weight:bold;font-size:12px;padding:2px 4px;")
        self.lbl_next_po.hide()
        self.lay.addWidget(self.lbl_next_po)

        # 액션 버튼 행1
        row1 = QHBoxLayout()
        self.btn_join     = QPushButton("🏟 팀 입단");      self.btn_join.setObjectName("actBtn")
        # [2026-10 신설, 신민용 확정] 임대 버튼 — 팀 입단과 순위표 사이. 소속팀이 있을 때만
        # 누를 수 있다(팀 입단 버튼은 무소속일 때만 보이므로 둘이 자연스럽게 맞물린다).
        self.btn_loan     = QPushButton("🔄 임대 신청");    self.btn_loan.setObjectName("actBtn")
        # [2026-11-21 신설·재설계, 신민용 확정] 이적 요청 버튼 — 임대 신청 바로 옆. 내가 수락한 오퍼를 원 소속 구단이
        # 거절했을 때만 켜진다(그 오퍼 1건에 1번, 같은 오퍼 창 안). 누르면 구단이 그 오퍼를 다시 판정한다
        # (game_engine.request_transfer — 감독 관계 −25, 최소 요구액 비핵심 ×0.95 / 핵심 ×0.98).
        self.btn_transfer_req = QPushButton("📣 이적 요청"); self.btn_transfer_req.setObjectName("actBtn")
        # [2026-12-25 신설, 신민용 확정] 내 포지션 — 익힐 자리·숙련도·부포 교체·기용 희망(ui/my_position_window.py)
        self.btn_position = QPushButton("🎯 포지션"); self.btn_position.setObjectName("actBtn")
        self.btn_standing = QPushButton("📊 순위표");       self.btn_standing.setObjectName("actBtn")
        self.btn_schedule = QPushButton("📅 경기일정");     self.btn_schedule.setObjectName("actBtn")
        # [2026-12 신설, 신민용 요청] 우리팀 — 선수단 이번 시즌 리그 기록(출전·골·어시·선방률)
        self.btn_my_team = QPushButton("👥 우리팀");        self.btn_my_team.setObjectName("actBtn")
        for b in [self.btn_join, self.btn_loan, self.btn_transfer_req, self.btn_position, self.btn_standing, self.btn_schedule,
                  self.btn_my_team]:
            row1.addWidget(b)
        self.lay.addLayout(row1)

        # 액션 버튼 행2
        row2 = QHBoxLayout()
        self.btn_agent  = QPushButton("👔 에이전트");  self.btn_agent.setObjectName("actBtn")
        self.btn_offer_toggle = QPushButton("🔔 오퍼 ON"); self.btn_offer_toggle.setObjectName("actBtn")
        # [2026-07 신설, 신민용+GPT 다회 설계 확정: "구단 판매 추진" 시스템]
        # 기존 "오퍼 ON/OFF" 버튼 바로 옆에 배치 — 오퍼 토글(외부 구단의
        # 자발적 관심)과 판매추진 토글(내 구단이 나를 시장에 내놓는 것)은
        # 서로 다른 층위라 별개 버튼으로 둔다.
        self.btn_sale_push_toggle = QPushButton("🏟 판매추진 ON"); self.btn_sale_push_toggle.setObjectName("actBtn")
        # [2026-10 신설, 신민용 확정] 임대추진 토글 — 판매추진 토글 바로 옆. 판매추진과 같은
        # "알림만 숨김" 방식이라 OFF여도 구단은 임대를 추진하고, 그 제안은 자동 거부된다.
        self.btn_loan_push_toggle = QPushButton("🔄 임대추진 ON"); self.btn_loan_push_toggle.setObjectName("actBtn")
        # [2026-08 신설, 신민용 요청: "국대 발탁 자동 거절 버튼"] 22세 이후
        # 대표팀을 스스로 골랐다면, 그 뒤로도 매 대회 발탁 제안이 Yes/No
        # 팝업으로 뜬다(intl_engine._create_tournament의 my_sel=3 경로).
        # 이 버튼을 켜두면 그 팝업을 아예 띄우지 않고 자동으로 거절한다
        # (_auto_decline_all_pending과 동일한 방식 재사용).
        self.btn_nat_auto_decline = QPushButton("🌍 국대 발탁 자동거절 OFF"); self.btn_nat_auto_decline.setObjectName("actBtn")
        # [2026-09 신설, 신민용 요청: "국대 발탁 자동거절 on off 옆에 국대
        # 은퇴 버튼 — 누르면 커리어 성적에 국대 은퇴가 뜨고, 다시 끄면
        # 국대 은퇴 취소가 뜨게"] 자동거절 토글 바로 옆에 배치 — 자동거절이
        # "팝업이 귀찮아서 끔"이라면 이건 "국가대표를 그만두겠다는 선언"
        # 이라 커리어 기록(nat_retirement_log)에 남는다는 점이 다르다.
        # 실제 은퇴처럼 되돌릴 수 없게 하면 재미없다는 신민용 판단에 따라
        # 몇 번이든 켰다 껐다 할 수 있고, 그 번복 이력 전체가 그대로
        # 커리어 성적(career_window._intl_tab)에 남는다.
        self.btn_nat_retire = QPushButton("🏳 국가대표 은퇴 OFF"); self.btn_nat_retire.setObjectName("actBtn")
        # [2026-12-20 신민용 요청] 예전 "은퇴" 버튼(커리어 마감 창)은 "새 게임"으로 이름만 바꾸고(누르면 예전 은퇴 창 그대로),
        # "은퇴"는 프로 은퇴(선수 생활만 끝, 게임은 계속 — 되돌릴 수 없음) 버튼으로 새로 만든다.
        self.btn_pro_retire = QPushButton("🚪 은퇴");  self.btn_pro_retire.setObjectName("actBtn")
        self.btn_retire = QPushButton("🏁 새 게임");  self.btn_retire.setObjectName("actBtn")
        self.btn_world  = QPushButton("🌍 세계 기록실"); self.btn_world.setObjectName("actBtn")
        # [2026-12-12 신민용 요청: "게임 모드 버튼은 세계 기록실 안이 아니라 메인 화면 세계 기록실 우측에"]
        # (세계 기록실 탭 줄에 있던 버튼은 뺐다 — 그 창 검색칸에서 엔터를 누르면 이 버튼이 눌리던 버그도 같이 사라짐)
        self.btn_game_mode = QPushButton("🎮 게임 모드"); self.btn_game_mode.setObjectName("actBtn")
        for b in [self.btn_agent, self.btn_offer_toggle, self.btn_sale_push_toggle,
                  self.btn_loan_push_toggle,
                  self.btn_nat_auto_decline, self.btn_nat_retire, self.btn_pro_retire, self.btn_retire, self.btn_world,
                  self.btn_game_mode]:
            row2.addWidget(b)
        row2.addStretch()
        self.lay.addLayout(row2)

        # [2026-10 신설, 신민용 확정] 판매추진·임대추진 OFF 안내 — 끈 상태와 그로 인한 불이익을
        # 메인 화면에 항상 보여준다(둘 다 ON이면 숨김).
        self.lbl_push_off = QLabel("")
        self.lbl_push_off.setWordWrap(True)
        self.lbl_push_off.setStyleSheet(
            "color:#ff9966;font-size:12px;padding:2px 4px;")
        self.lbl_push_off.hide()
        self.lay.addWidget(self.lbl_push_off)

        # 팀 포메이션 (감독 관계는 위젯 내부에 표시)
        from ui.formation_widget import FormationWidget
        self.formation = FormationWidget()
        self.lay.addWidget(self.formation)

        # 버튼 연결
        self.btn_join.clicked.connect(self._do_join)
        self.btn_loan.clicked.connect(self._do_loan)
        self.btn_transfer_req.clicked.connect(self._do_transfer_request)
        self.btn_position.clicked.connect(self._do_position)
        self.btn_standing.clicked.connect(self._do_standings)
        self.btn_schedule.clicked.connect(self._do_schedule)
        self.btn_my_team.clicked.connect(self._do_my_team)
        self.btn_agent.clicked.connect(self._do_agent)
        self.btn_offer_toggle.clicked.connect(self._do_toggle_offers)
        self.btn_sale_push_toggle.clicked.connect(self._do_toggle_sale_push)
        self.btn_loan_push_toggle.clicked.connect(self._do_toggle_loan_push)
        self.btn_nat_auto_decline.clicked.connect(self._do_toggle_nat_auto_decline)
        self.btn_nat_retire.clicked.connect(self._do_toggle_nat_retire)
        self.btn_retire.clicked.connect(self._do_retire)
        self.btn_pro_retire.clicked.connect(self._do_pro_retire)
        self.btn_world.clicked.connect(self._do_world_browser)
        self.btn_game_mode.clicked.connect(self._do_game_mode)

    # ── 높이 고정(일정 칸 글자가 늘어도 아래 상자가 안 눌리게) ──────────

    def _sync_box_heights(self):
        """[2026-12-25 신설, 신민용 요청: "위에 글자가 늘어나면 아래가 잘린다 — 상자 형태는 유지한 채 아래로
        내려가거나, 처음부터 3~4줄을 대비해 일정 칸을 늘려라"] 둘 다 한다.
          1) 일정 7칸은 카드 글자 SCHED_RESERVE_LINES줄 높이를 처음부터 비워 둔다.
          2) 그보다 길어지거나 '다음 일정' 안내 줄이 생기면, 포메이션이 줄어드는 대신 제 높이를 지키고 아래로
             밀린다(모자란 만큼 세로 스크롤). 포메이션 높이 = 보이는 화면 높이 − 평소 위쪽 높이."""
        ml = self.week_frames[0].findChild(QLabel, "matchLabel")
        wl = self.week_frames[0].findChild(QLabel, "weekTitle")
        hl = self.week_hints[0]
        for w in (ml, wl, hl):
            w.ensurePolished()
        fl = self.week_frames[0].layout()
        m = fl.contentsMargins()
        reserve = (m.top() + m.bottom() + 2 * fl.spacing()
                   + wl.fontMetrics().height() + hl.fontMetrics().height()
                   + ml.fontMetrics().lineSpacing() * SCHED_RESERVE_LINES + 14)    # 카드 안쪽 여백 8 + 아이콘(이모지) 줄이 글자 줄보다 높은 만큼 6
        for f in self.week_frames:
            if f.minimumHeight() != reserve:
                f.setMinimumHeight(reserve)

        vp = self.parentWidget()
        if vp is None or not self.isVisible():
            return
        m = self.lay.contentsMargins()
        base = m.top() + m.bottom()
        for i in range(self.lay.count()):
            it = self.lay.itemAt(i)
            w = it.widget()
            if w is self.formation or w is self.lbl_next_intl or w is self.lbl_next_po:
                continue                         # 안내 줄은 생겼다 없어졌다 하므로 평소 높이에서 뺀다
            if it.layout() is self._sched_row:
                h = reserve
            elif w is self.lbl_no_match:
                h = w.sizeHint().height()        # 경기 없는 주 기준(숨겨져 있어도 센다)
            elif it.isEmpty():
                continue
            elif w is not None and w.hasHeightForWidth():
                h = w.heightForWidth(w.width())
            else:
                h = it.sizeHint().height()
            base += h + self.lay.spacing()
        need = max(self.formation.minimumSizeHint().height(), vp.height() - base)
        if self.formation.minimumHeight() != need:
            self.formation.setMinimumHeight(need)

    def showEvent(self, ev):
        super().showEvent(ev)
        vp = self.parentWidget()                 # 스크롤 영역의 보이는 부분 — 창 크기가 바뀌면 다시 맞춘다
        if vp is not None and getattr(self, "_height_vp", None) is not vp:
            self._height_vp = vp
            vp.installEventFilter(self)
        self._sync_box_heights()

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.Resize and obj is getattr(self, "_height_vp", None):
            self._sync_box_heights()
        return super().eventFilter(obj, ev)

    # ── 갱신 ─────────────────────────────────────

    def _save_ui_state(self):
        """메인 화면의 진행 상태(모드/묶음/콤보 일정)를 세이브에 영속화한다.
        상태가 바뀌는 모든 지점(모드 토글·콤보 변경·진행)에서 호출한다.
        복원 도중(_restoring)에는 저장을 건너뛴다(자기 자신을 되부르지 않게)."""
        if getattr(self, "_restoring", False):
            return
        try:
            combos = [cb.currentText() for cb in self.week_combos]
        except Exception:
            combos = []
        # locked_sched 직렬화: 각 항목은 (week, type, match_info).
        #   match_info(dict/Row)는 진행 시점에 _get_match 로 다시 조회하면 되므로
        #   저장하지 않는다(직렬화 깨짐 방지). 주차·훈련타입만 보존한다.
        locked = ""
        if self._locked_sched is not None:
            try:
                slim = []
                for item in self._locked_sched:
                    w, ttype = item[0], item[1]
                    slim.append([w, ttype])
                locked = json.dumps(slim, ensure_ascii=False)
            except Exception:
                locked = ""
        try:
            set_state(
                step_mode    = 1 if self._step_mode else 0,
                step_idx     = int(self._step_idx),
                locked_sched = locked,
                week_combos  = json.dumps(combos, ensure_ascii=False),
            )
        except Exception:
            # season_state 컬럼이 아직 없는 구버전 등 — 저장 실패해도 게임은 계속.
            pass

    def _restore_ui_state(self):
        """세이브에 저장된 진행 상태를 위젯에 복원한다(__init__ 빌드 직후 1회).
        저장된 값이 없으면(신규/구버전 세이브) 안전한 기본값으로 둔다."""
        self._restoring = True
        try:
            st = get_state() or {}

            # 1) 콤보(훈련 선택) 복원
            combos_raw = st.get("week_combos") or ""
            if combos_raw:
                try:
                    combos = json.loads(combos_raw)
                    for i, cb in enumerate(self.week_combos):
                        if i < len(combos) and combos[i] in TRAIN_OPTS_KO:
                            cb.setCurrentText(combos[i])
                except Exception:
                    pass

            # 2) 모드 복원
            self._step_mode = bool(st.get("step_mode", 0))

            # 3) 묶음 진행 위치 / 고정 일정 복원
            locked_raw = st.get("locked_sched") or ""
            if self._step_mode and locked_raw:
                try:
                    slim = json.loads(locked_raw)   # [[day, ttype], ...] 7개
                    if isinstance(slim, list) and len(slim) == DAY_BUNDLE_SIZE:
                        from game_engine import get_player
                        p = get_player() or {}
                        rebuilt = []
                        for d, ttype in slim:
                            mi = (self._get_match_for_day(d, p)
                                  if p.get("current_team_id") else None)
                            if mi and mi.get("pending"):
                                mi = None
                            if mi:
                                rebuilt.append((d, "경기", mi))
                            else:
                                rebuilt.append((d, ttype, None))
                        self._locked_sched = rebuilt
                        idx = int(st.get("step_idx", 0))
                        self._step_idx = max(0, min(idx, DAY_BUNDLE_SIZE - 1))
                    else:
                        self._locked_sched = None
                        self._step_idx     = 0
                except Exception:
                    self._locked_sched = None
                    self._step_idx     = 0
            else:
                # 1주 모드이거나 진행 중 묶음이 없음 → 깨끗한 시작 상태
                self._locked_sched = None
                self._step_idx     = 0

            # 버튼 라벨을 복원된 모드에 맞춘다(더 이상 체크형 토글이 아님).
            try:
                self.btn_mode.setText("📆 하루씩" if self._step_mode else "📅 1주씩")
            except Exception:
                pass
        finally:
            self._restoring = False

    def _set_glow(self, frame, on):
        """주차 프레임의 형광 발광 효과 on/off + 테두리 강조."""
        glow = getattr(frame, "_glow", None)
        anim = getattr(frame, "_glow_anim", None)
        if glow is None:
            return
        if on:
            if not glow.isEnabled():
                glow.setEnabled(True)
                # 형광 테두리로 박스 가장자리 자체도 강조
                frame.setStyleSheet(
                    "#weekFrame{background-color:#1f2a1f;"
                    "border:2px solid #00ff88;border-radius:6px;}")
                if anim:
                    anim.start()
        else:
            if glow.isEnabled():
                glow.setEnabled(False)
                if anim:
                    anim.stop()
                glow.setBlurRadius(0)
                # 기본 스타일 복귀 (전역 스타일시트에 위임) — [2026-07 성능
                # 수정, 신민용 리포트: "일 단위 전환 후 전체적으로 렉"] 원래
                # 이 setStyleSheet("")가 if 블록 밖에 있어서, 이미 꺼져있는
                # (아무 것도 안 바뀐) 프레임도 새로고침마다 매번 다시
                # 스타일시트를 재적용했다(Qt CSS 파싱은 결코 공짜가
                # 아니다 — 하루 셀 7개 x 매 새로고침마다 반복되며 누적).
                # "꺼짐 → 꺼짐"은 상태 변화가 없으니 그대로 둬도 이미 ""
                # 상태다 — 실제로 "켜짐 → 꺼짐"으로 전환되는 순간에만
                # 되돌리면 충분하다.
                frame.setStyleSheet("")

    def _match_stress_preview(self, p, is_home: bool) -> int:
        """[2026-07 버그수정, 신민용 리포트] 경기 스트레스 미리보기가
        game_engine._simulate_match의 실제 공식과 따로 놀아서(하드코딩된
        옛날 값 +5/+8/+8 을 그대로 표시), 실제 진행 시 적용되는 값(18/22,
        30세 이상은 13/16)과 화면 표시가 어긋났다. 실제 공식과 동일하게
        맞춘다 — 리그/챔스/컵/국제전 전부 이 함수 하나로 통일.

        [2026-11 수정] 리그는 2026-08 개편으로 홈/원정·나이 차등이 없어지고 결과 기반
        (game_engine.match_stress_gain — 승/무/패)이 됐는데 이 미리보기만 옛 홈/원정·나이
        공식이 남아 있었다(다른 대회도 이번에 같은 공식으로 통일). 경기 전엔 결과를 모르므로
        "최소~최대"(예: 6~16) 문자열을 돌려준다 — 호출부는 그대로 f"스트레스 +{...}".
        p·is_home 인자는 호출부 호환용으로만 남긴다(값에 영향 없음)."""
        from game_engine import match_stress_range
        lo, hi = match_stress_range()
        return f"{lo}~{hi}" if lo != hi else f"{lo}"

    def refresh(self):
        p  = get_player()
        st = get_state()
        if not p or not st:
            return
        self._refresh_family_box()      # [가문 6단계] 주간 진행·각종 처리 뒤 가족 상자 갱신

        # [2026-09 제거] 라이브 물리엔진을 없애면서(경기결정=tactical_engine,
        # 실측 0.002초) 프리페치 부트스트랩도 같이 제거했다 — 더는 미리
        # 돌려둘 무거운 계산이 없다.

        # [2026-08 버그수정, 신민용 리포트: "1년씩 돌린 후 팀 입단하면 이제
        # 1년씩 돌리진 못하는데, 우측 버튼엔 여전히 1년으로 남아있다"]
        # 1년 넘기기는 팀이 없을 때만 쓸 수 있는 모드(_set_mode_year 진입
        # 가드 참고)인데, 그 가드는 "새로 1년 모드를 선택하려는 시점"만
        # 막아서 이미 1년 모드였던 상태로 입단해버리면(오퍼/직접지원 성공)
        # 그 이후로도 버튼 표시가 "🗓 1년"에 그대로 멈춰있었다. refresh()는
        # 입단 처리 직후를 포함해 거의 모든 액션 뒤에 호출되므로, 여기서
        # "1년 모드인데 팀이 생겼다"를 감지해 1주씩 모드로 자동 전환한다.
        if self._year_mode and p.get("current_team_id"):
            self._year_mode    = False
            self._step_mode    = False
            self._locked_sched = None
            self._step_idx     = 0
            self._year_paused      = False
            self._year_pattern     = None
            self._year_weeks_done  = 0
            self._year_weeks_total = 0
            self._year_target_years = 1
            self._year_exact_weeks = 0
            self.btn_mode.setText("📅 1주")
            self.adv_btn.setText("▶▶  이번 주 진행")
            show_toast(self, "⚠  입단으로 1년 넘기기가 해제되어 1주씩 모드로 전환합니다",
                       "#cc6600", 2200)
            self._save_ui_state()

        from constants import day_to_week, DAYS_PER_WEEK, day_to_date_str, day_to_full_date_str
        year   = st["current_year"]
        week   = st["current_week"]
        season = st["current_season"]
        lang   = p.get("language","ko")
        day    = st.get("current_day") or ((week - 1) * DAYS_PER_WEEK + 1)

        # 하루씩 모드인데 고정된 묶음 일정이 없으면 '묶음 시작 전' 상태다.
        #   진행 상태는 _save/_restore_ui_state 로 정확히 영속화하므로,
        #   일정이 없으면 추측하지 말고 깨끗한 시작(idx=0)으로 둔다.
        if self._step_mode and self._locked_sched is None:
            self._step_idx = 0

        # 표시 기준 묶음 시작 일자 = 현재일 - 진행한 일수
        bundle_start = day - self._step_idx if self._step_mode else day

        try:
            from game_engine import my_league_first_week as _mlfw
            _fw = _mlfw()
        except Exception:
            _fw = None
        phase = _half(day_to_week(bundle_start), lang, _fw)

        if self._step_mode:
            done = self._step_idx
            self.lbl_phase.setText(
                f"{phase}  |  {season}시즌  "
                f"{day_to_full_date_str(year, bundle_start)} ({day_to_week(bundle_start)}주차)  (하루씩 {done}/{DAY_BUNDLE_SIZE})")
            self.adv_btn.setText(f"▶  하루 진행  ({day_to_full_date_str(year, day)}, {done+1}/{DAY_BUNDLE_SIZE}일차)")
        elif self._year_mode:
            # [2026-08 신설] 1년 넘기기 모드에서는 adv_btn 라벨을
            # _set_mode_year/_pause_year_mode가 이미 "N년 넘기기 (이어하기)"
            # 형태로 맞춰뒀다 — 여기서 "이번 주 진행"으로 되돌리면 안 된다.
            # 날짜 표시줄만 갱신하고 버튼 텍스트는 건드리지 않는다.
            self.lbl_phase.setText(
                f"{phase}  |  {season}시즌  "
                f"{day_to_full_date_str(year, day)} ({week}주차)  (🗓 {self._year_span_label()} 넘기기 모드)")
        else:
            self.lbl_phase.setText(
                f"{phase}  |  {season}시즌  "
                f"{day_to_full_date_str(year, day)} ({week}주차)")
            self.adv_btn.setText("▶▶  이번 주 진행")

        # 일자별 표시 (프레임 7칸은 항상 [묶음 시작 ~ +6])
        # [2026-07 버그수정, 신민용 리포트: "16세에 국대 발탁됐는데 일정
        # 화면엔 안 뜨고 로그에만 결과가 찍힘"] 예전엔 아래 _has_team이
        # False(소속 클럽 없음 — 어린 나이라 아직 입단 전인 경우 등)이면
        # _get_match_for_day() 호출 자체를 건너뛰고 무조건 None으로
        # 취급했다. 그런데 국가대표 경기는 클럽 소속과 무관하게 열릴 수
        # 있다(_get_match_for_day 내부는 이미 tid=0이어도 국제전/챔스/
        # 컵대회를 정상적으로 조회한다) — 그래서 실제로는 경기가 잡혀서
        # 진행까지 됐는데(로그엔 남음) 화면 미리보기에서만 빠져 보였다.
        # 이제 소속팀 유무와 무관하게 항상 조회한다.
        if self._step_mode and self._locked_sched is not None and len(self._locked_sched) == DAY_BUNDLE_SIZE:
            # [2026-07 버그수정] 하루씩 모드에서 미래 요일(아직 진행 안 한 날)의
            # 경기 정보가 화면에서 사라지던 문제. 원인: 하루씩 모드는 묶음 시작
            # 시점에 self._locked_sched(그 주 7일 확정 일정)를 이미 만들어두고
            # 그걸로 실제 진행을 하는데, 화면 표시는 이 확정본을 안 쓰고 매
            # 새로고침마다 _get_match_for_day()를 다시 호출해 재조회했다. 그런데
            # 하루씩 진행 중 앞선 날짜가 처리되면서(경기 결과 기록, AI 스캔 등)
            # DB 상태가 바뀌고, 그 여파로 재조회 결과가 확정 당시와 달라질 수
            # 있어(예: home_score 갱신 타이밍) 아직 오지 않은 날의 경기 라벨이
            # 통째로 빠져 보였다. 이제 하루씩 모드에서 묶음이 이미 고정된
            # 상태라면 그 확정본(self._locked_sched)을 그대로 화면에 반영해
            # "실제로 진행될 내용 = 화면에 보이는 내용"을 항상 일치시킨다.
            #
            # [2026-07 추가 버그수정, 신민용 리포트: "8강전이 화면엔 안
            # 뜨는데 로그엔 결과가 있다 — 말이 안 된다"] 위 '고정'이 너무
            # 완고했다 — 묶음이 월요일에 확정될 때(16강도 아직 안 뛴
            # 시점)는 8강 대진이 존재조차 안 해서 그 요일이 그냥 "고강도
            # 훈련"으로 고정돼버렸다. 그런데 game_engine.advance_days는
            # 실제 진행 시점엔 그날 다시 살아있는 조회(get_my_match)를
            # 하므로, 16강을 이겨 8강이 확정되면 표시(고정된 "훈련")와
            # 실제 결과(8강 승부)가 어긋났다 — 정확히 이 어긋남이 신고된
            # 증상이다. '아직 진행 안 한 날'만 매 새로고침마다 살아있는
            # 조회로 다시 확인해서, 그사이 새로 확정된 경기/미정 라운드를
            # 고정본에 반영(패치)한다 — 이미 지난 날은 절대 건드리지 않아
            # (원래 버그 재발 방지) "화면=실제" 원칙은 그대로 유지된다.
            for _i, (_d, _ttype, _detail) in enumerate(self._locked_sched):
                if _d < day:
                    continue   # 이미 지난 날 — 원래 버그 재발 방지를 위해 손대지 않음
                if _ttype == "경기":
                    # [2026-08 버그수정, 신민용 리포트: "경기 일정엔 상대가
                    # 뜨는데 메인 화면 카드는 계속 '?'"] 승강 플레이오프는
                    # 대진이 아직 안 풀린 시점(하위 브래킷 결과 대기 중)에도
                    # get_my_po_match가 "po":True 딕셔너리를 opp="?"로
                    # 채워 반환한다 — 그래서 이 값이 "?"인 채로 그대로
                    # (_d, "경기", mi) 형태로 락돼버리면, 바로 위
                    # "이미 실제 경기로 고정됨" 스킵 때문에 나중에 하위
                    # 브래킷 결과가 나와 실제 상대가 확정돼도 화면은 영원히
                    # 락 당시의 "?"만 보여줬다. PO이면서 상대가 아직 "?"인
                    # 경우만 예외로 라이브 재확인해서 갱신한다 — 다른 모든
                    # "경기" 타입(국제대회/챔스/컵대회 등)은 원래대로 손대지
                    # 않는다.
                    if isinstance(_detail, dict) and _detail.get("po") and _detail.get("opp") == "?":
                        _live = self._get_match_for_day(_d, p, st=st)
                        if _live and _live.get("opp") and _live.get("opp") != "?":
                            self._locked_sched[_i] = (_d, "경기", _live)
                    continue   # 이미 실제 경기로 고정돼 있음 — 그대로 둠
                _live = self._get_match_for_day(_d, p, st=st)
                if _live and _live.get("pending"):
                    # 아직 대진 미확정 — 훈련 스케줄 자체는 건드리지 않고
                    # 표시만 살아있는 정보로 갱신(아래 _match_cache가 사용).
                    self._locked_sched[_i] = (_d, _ttype, {"__pending_overlay__": _live})
                elif _live:
                    # 그사이 대진이 확정됐다 — 이제 진짜 경기이므로 고정본을
                    # 승격시킨다(advance_days도 라이브 조회로 어차피 이렇게
                    # 처리하니, 화면과 실제를 다시 일치시키는 것뿐).
                    self._locked_sched[_i] = (_d, "경기", _live)
                elif isinstance(_detail, dict) and "__pending_overlay__" in _detail:
                    # [2026-07 버그수정, 신민용 리포트: "3/4위전이면 결승전은
                    # 11월 29일처럼 훈련 선택 창으로 바뀌어야 하는데 계속
                    # '결승전 (미정)'으로 뜬다"] 위 두 분기는 '지금 라이브로
                    # 봤을 때 여전히 pending이거나(overlay 갱신) 이미 실제
                    # 경기로 확정된(승격) 경우만 다뤘다 — '한때는 내 경기가
                    # 될 수도 있어서 미정으로 표시됐지만, 그 사이 4강 결과가
                    # 나오면서 반대쪽 대진(결승/3-4위전)으로 확정돼 더 이상
                    # 내 경기가 아니게 된' 경우는 처리하지 않았다. 이땐
                    # get_my_pending_stage(intl/cwc 공통)가 이제 None을
                    # 돌려주므로 _live가 None인데, 예전 새로고침 때 붙여둔
                    # __pending_overlay__가 지워지지 않고 그대로 남아 "미정"
                    # 표시가 굳어버렸다. 더 이상 내 경기가 아님이 확인됐으니
                    # 낡은 오버레이를 지우고 원래 훈련일 상태로 되돌린다.
                    self._locked_sched[_i] = (_d, _ttype, None)

            # [2026-07 추가 버그수정, 신민용 리포트: "결승 진출이 확정됐는데
            # 그 전날(3/4위전 날)이 강제 휴식으로 안 바뀌고 그냥 고강도로
            # 뜬다"] 위 패치는 '오늘 경기가 생겼는지'만 확인했지, 강제
            # 휴식이 걸려야 할 다른 날도 다시 안 봤다. 대진이 잠금 시점
            # 이후에 결정되는 경우(4강 결과에 따라 결승/3-4위전 중 하나가
            # 확정)엔 이 관계도 매 새로고침마다 다시 확인해야 한다 —
            # _build_week_sched가 처음 잠글 때 쓰던 것과 동일한 규칙을
            # 여기서도 그대로 적용한다.
            # [2026-09 변경, 신민용 요청: "대회 전 휴식을 경기 다음날
            # 강제 휴식으로 바꿔줘"] 규칙 자체가 "내일이 경기면 오늘 휴식"
            # 에서 "어제가 경기였으면 오늘 휴식"으로 바뀌었으므로, 이
            # 재확인 패치도 어제(_d-1) 쪽을 본다.
            # [2026-09 버그수정, 신민용 리포트: "리그 마지막날 경기 후
            # 다음주 첫날에 경기 다음날 휴식이 안 뜬다"] _by_day는 이
            # 묶음(이번 주 7일)의 locked_sched에서만 만들어지므로, _d가
            # 이 묶음의 첫날이면 어제(_d-1)는 지난주 마지막 날이라
            # _by_day에 아예 없다 — 그래서 항상 "어제 경기 없음"으로
            # 잘못 판단해 주 경계에서만 강제 휴식이 안 걸렸다.
            # _build_week_sched와 동일하게, 묶음 밖(지난주) 날짜는
            # include_played=True로 실제 조회해 이미 끝난 경기도 찾는다.
            _by_day = {x[0]: x for x in self._locked_sched}
            for _i, (_d, _ttype, _detail) in enumerate(self._locked_sched):
                if _d < day or _ttype == "경기":
                    continue
                _prev_item = _by_day.get(_d - 1)
                if _prev_item is not None:
                    _prev_was_match = _prev_item[1] == "경기"
                else:
                    _prev_mi = self._get_match_for_day(_d - 1, p, st=st, include_played=True)
                    if _prev_mi and _prev_mi.get("pending"):
                        _prev_mi = None
                    _prev_was_match = bool(_prev_mi)
                if _prev_was_match and _ttype != "휴식":
                    self._locked_sched[_i] = (_d, "휴식", None)

            _match_cache = {}
            for item in self._locked_sched:
                if item[1] == "경기":
                    _match_cache[item[0]] = item[2]
                elif isinstance(item[2], dict) and "__pending_overlay__" in item[2]:
                    _match_cache[item[0]] = item[2]["__pending_overlay__"]
                else:
                    _match_cache[item[0]] = None
        else:
            _match_cache = {
                bundle_start + i: self._get_match_for_day(bundle_start + i, p, st=st)
                for i in range(DAY_BUNDLE_SIZE)
            }

        self._update_next_week_preview(bundle_start, p, st=st)
        self._update_next_intl_preview(bundle_start, p)
        self._update_next_po_preview(bundle_start, p)

        # [2026-12-07 MYG] 유스 경기 — 묶음에 실제 경기가 있는지, 어느 날이 유효한 유스 경기인지(다음 날 휴식 표시용)
        _ym_has_match = any(v and not v.get("pending") for v in _match_cache.values())
        _ym_idx = None
        if self._step_mode and self._locked_sched:
            for _k, _it in enumerate(self._locked_sched):
                if _it[1] == "유스경기":
                    _ym_idx = _k
                    break
        else:
            for _k, _cbk in enumerate(self.week_combos):
                if (_cbk.currentText() == _YM_LABEL and not _ym_has_match
                        and _ym_day_ok(bundle_start + _k, p)):
                    _ym_idx = _k
                    break
        _ym_first_rest = ((p or {}).get("last_training_type") == "유스경기"
                          and not (self._step_mode and self._step_idx > 0))

        day_labels_kr = ["월", "화", "수", "목", "금", "토", "일"]
        # [2026-11 버그수정] "경기 수" 칸은 만들어만 두고 갱신하는 곳이 없어 항상
        # 0경기였다. 아래 루프에서 실제 경기 카드(미정·부상일 제외)를 센다.
        self._pv_match_count = 0
        for i, (f, cb) in enumerate(zip(self.week_frames, self.week_combos)):
            d  = bundle_start + i
            w_of_d = day_to_week(d)
            ph = _phase_short(w_of_d, lang, _fw)
            dow = day_labels_kr[(d - 1) % DAYS_PER_WEEK]
            date_str = day_to_date_str(d)
            labels = f.findChildren(QLabel)
            # labels[0]=요일타이틀, labels[1]=matchLabel, labels[2]=stressHint

            if self._step_mode:
                # 하루씩: 콤보 잠금(묶음 일정 고정), 진행 상태 표시
                cb.setEnabled(False)
                if i < self._step_idx:
                    tag = "✓ 완료"; f.setEnabled(False)
                    self._set_glow(f, False)
                elif i == self._step_idx:
                    tag = "▶ 진행할 날"; f.setEnabled(True)
                    self._set_glow(f, True)      # 진행할 날만 형광 발광
                else:
                    tag = "대기"; f.setEnabled(False)
                    self._set_glow(f, False)
                if labels: labels[0].setText(f"{dow} {date_str}  {tag}")
            else:
                cb.setEnabled(True)
                f.setEnabled(True)
                self._set_glow(f, False)         # 1주 모드: 강조 없음
                if labels: labels[0].setText(f"{dow} {date_str}")

            match_info = _match_cache.get(d)
            # matchLabel, stressHint 찾기
            ml = next((l for l in labels if l.objectName()=="matchLabel"), None)
            hl = self.week_hints[i]
            _ymb = self.week_ym_btns[i] if i < len(getattr(self, "week_ym_btns", [])) else None
            if _ymb is not None:
                _ymb.hide()

            # [2026-07 추가] 부상 중이면 그 부상이 남아있는 날짜만큼은 무슨
            # 요일이든(경기 예정일이었어도) 훈련 선택 콤보 대신 "🚑 부상"을
            # 보여준다 — 실제 진행 로직(advance_days)도 부상 중엔 그날
            # 예정이 뭐였든 무시하고 부상 휴식으로 처리하므로, 화면도 그와
            # 똑같이 보여줘야 "왜 훈련이 안 먹히지" 하는 혼란이 없다.
            # injury_weeks는 이제(버그 수정 후) '남은 일수'를 담고 있어서,
            # 오늘(day)부터 d까지 며칠 지났는지로 그날도 부상 중인지 정확히
            # 계산할 수 있다.
            # [2026-08 버그수정, 신민용 리포트: "11/5~11/11 주에 11/7에
            # 부상당했는데 11/5부터 부상인 것처럼 뜬다"] 예전 조건은
            # (d-day) < 남은일수만 봐서 하한이 없었다 — 오늘(day)보다
            # 과거인 그 주의 앞쪽 날짜(d<day)는 (d-day)가 음수라 항상
            # 조건을 만족해버려서, 실제로 부상당하기 전 날짜까지 전부
            # "부상 중"으로 소급 표시됐다. d가 오늘 이후여야 한다는 하한을
            # 추가한다.
            _inj_days_left = p.get("injury_weeks", 0) if p.get("injured") else 0
            if _inj_days_left > 0 and day <= d < day + _inj_days_left:
                cb.hide()
                _idetail3 = p.get("injury_detail") or "부상"
                _days_left_that_day = _inj_days_left - (d - day)
                hl.setText(f"🚑 {_days_left_that_day}일 남음")
                if ml:
                    ml.setText(f"🚑 부상\n{_idetail3}")
                    # [2026-08 색상 확정, 신민용 최종 승인] 국대 메이저(#ff3333)와
                    # 겹치지 않게 배경을 더 어두운 적갈색으로 분리.
                    ml.setStyleSheet("color:#ff6666;font-weight:bold;font-size:12px;"
                                     "background:#3a2525;border-radius:4px;padding:4px;")
                    ml.show()
                continue

            if match_info:
                cb.hide()
                if not match_info.get("pending"):
                    self._pv_match_count += 1
                if match_info.get("pending"):
                    # [2026-07 신설, 신민용 요청: "8강 날짜가 되면 이기기
                    # 전까지는 미정으로 떠야 한다"] 아직 대진이 안 정해진
                    # 미래 라운드(intl_engine.get_my_pending_stage) —
                    # 상대/스트레스 등 실제 경기 정보가 아직 없으므로
                    # 전용 문구만 보여준다.
                    stage = match_info.get("stage_ko", "")
                    hl.setText("")
                    if ml:
                        # [2026-10] 대회별 아이콘(슈퍼컵 🏆) — 없으면 예전처럼 🌍
                        ml.setText(_card_text(match_info.get('icon') or '🌍', match_info['league_name'], stage, "(미정)"))
                        ml.setStyleSheet("color:#999999;font-weight:bold;font-size:12px;"
                                         "background:#2a2a2a;border-radius:4px;padding:4px;")
                        ml.show()
                elif match_info.get("intl"):
                    # 국가대표 경기 (월드컵/대륙컵/예선/지역컵/유로)
                    # [2026-08 색상 확정, 신민용 최종 승인] 월드컵·대륙
                    # 네이션스컵 본선(kind: world/continent)은 강렬한
                    # 레드, 그 외(예선/지역컵/유로 등)는 핑크로 분리한다
                    # — 예전엔 "그 외"가 전부 부상(#ff6666/#3a1a1a)과
                    # 똑같은 빨강이라 헷갈렸던 문제를 이 색 개편으로 해결.
                    stage = match_info.get("stage_ko", "")
                    grp   = f" {match_info['grp']}조" if match_info.get("grp") else ""
                    opp   = f"{match_info.get('opp_flag','')}{match_info.get('opp','')}"
                    hl.setText(f"스트레스 +{self._match_stress_preview(p, match_info.get('is_home', False))}")
                    if ml:
                        if match_info.get("kind") in ("olympic", "oly_qual"):
                            # [2026-10 4단계, 신민용 확정] U-23 올림픽 — 글자·테두리 은색,
                            # 배경 #1f2533, 아이콘 🏅(예선·본선 공통).
                            from constants import OLYMPIC_UI_COLOR, OLYMPIC_UI_CARD_BG, OLYMPIC_UI_ICON
                            ml.setText(_card_text(OLYMPIC_UI_ICON, match_info['league_name'], f"{stage}{grp}", f"vs {opp}"))
                            ml.setStyleSheet(f"color:{OLYMPIC_UI_COLOR};font-weight:bold;font-size:12px;"
                                             f"background:{OLYMPIC_UI_CARD_BG};border:1px solid {OLYMPIC_UI_COLOR};"
                                             "border-radius:4px;padding:4px;")
                            ml.show()
                        else:
                            _is_main = match_info.get("kind") in ("world", "continent")
                            _txt_c = "#ff3333" if _is_main else "#ff66b2"
                            _bg_c  = "#3a1a1a" if _is_main else "#3a1a2b"
                            ml.setText(_card_text("🌍", match_info['league_name'], f"{stage}{grp}", f"vs {opp}"))
                            ml.setStyleSheet(f"color:{_txt_c};font-weight:bold;font-size:12px;"
                                             f"background:{_bg_c};border-radius:4px;padding:4px;")
                            ml.show()
                elif match_info.get("cl"):
                    # [2026-08 색상 개편, 신민용 최종 승인: "챔스/유로파/
                    # 컨퍼런스/슈퍼컵이 전부 같은 황금색이라 안 구분된다"]
                    # cl_kind별로 색을 완전히 분리한다 —
                    #   챔피언스: 블루, 유로파: 오렌지,
                    #   컨퍼런스: 리그(초록)와 정반대 톤(짙은 그린 글자 +
                    #   밝은 연두 배경)으로 의도적으로 확 튀게, 슈퍼컵: 골드.
                    stage = match_info.get("stage_ko", "")
                    opp   = f"{match_info.get('opp_flag','')}{match_info.get('opp','')}"
                    loc   = "중립" if match_info.get("neutral") else ("홈" if match_info.get("is_home") else "원정")
                    hl.setText(f"스트레스 +{self._match_stress_preview(p, match_info.get('is_home', False))}")
                    if ml:
                        _CL_KIND_STYLE = {
                            "champions":  ("#4466ff", "#1a2b3a"),
                            "europa":     ("#ff7700", "#3a1f1a"),
                            "conference": ("#215131", "#b8e6c1"),
                            "super_cup":  ("#ffd700", "#3a321a"),
                        }
                        _txt_c, _bg_c = _CL_KIND_STYLE.get(
                            match_info.get("cl_kind"), ("#ffd24d", "#3a2f1a"))
                        ml.setText(_card_text("🏆", match_info['league_name'], f"{stage} ({loc})", f"vs {opp}"))
                        ml.setStyleSheet(f"color:{_txt_c};font-weight:bold;font-size:12px;"
                                         f"background:{_bg_c};border-radius:4px;padding:4px;")
                        ml.show()
                elif match_info.get("domestic_sc"):
                    # [2026-11-15 신설] 국내(리그) 슈퍼컵 — 단판 결승. 브론즈(대륙 슈퍼컵 골드와 구분).
                    opp   = f"{match_info.get('opp_flag','')}{match_info.get('opp','')}"
                    loc   = "중립" if match_info.get("neutral") else ("홈" if match_info.get("is_home") else "원정")
                    hl.setText(f"스트레스 +{self._match_stress_preview(p, match_info.get('is_home', False))}")
                    if ml:
                        ml.setText(_card_text("🏵", match_info['league_name'], f"결승 ({loc})", f"vs {opp}"))
                        ml.setStyleSheet(f"color:{_DSC_TXT_COLOR};font-weight:bold;font-size:12px;"
                                         f"background:{_DSC_BG_COLOR};border-radius:4px;padding:4px;")
                        ml.show()
                elif match_info.get("cup"):
                    # [2026-07 신설] 국내 컵대회(FA컵식)
                    rname = match_info.get("round_name", "")
                    opp   = match_info.get("opp", "")
                    _otier = match_info.get("opp_tier")
                    opp_disp = f"{opp} ({_otier}부)" if _otier else opp
                    loc   = "중립" if match_info.get("neutral") else ("홈" if match_info.get("is_home") else "원정")
                    hl.setText(f"스트레스 +{self._match_stress_preview(p, match_info.get('is_home', False))}")
                    if ml:
                        ml.setText(_card_text("🎖️", match_info['league_name'], f"{rname} ({loc})", f"vs {opp_disp}"))
                        ml.setStyleSheet("color:#c48aff;font-weight:bold;font-size:12px;"
                                         "background:#2a1a3a;border-radius:4px;padding:4px;")
                        ml.show()
                elif match_info.get("lower_cup"):
                    # [2026-09 버그수정, 신민용 리포트: "center_panel의
                    # _match_card_color()(다음주 미리보기용)는 lower_cup을
                    # #00A6A6(청록)으로 구분하는데, 정작 이 실제 일정카드
                    # elif 체인엔 lower_cup 분기 자체가 없어서 마지막 else
                    # (일반 리그, 초록)로 떨어져 리그 경기와 똑같이 보였다]
                    # cup 분기와 동일한 필드 셰이프(league_name/round_name/
                    # opp/opp_tier)를 그대로 쓰되, 색만 lower_cup 전용
                    # 청록(#00A6A6)으로 분리해 다음주 미리보기와 통일한다.
                    rname = match_info.get("round_name", "")
                    opp   = match_info.get("opp", "")
                    _otier = match_info.get("opp_tier")
                    opp_disp = f"{opp} ({_otier}부)" if _otier else opp
                    loc   = "중립" if match_info.get("neutral") else ("홈" if match_info.get("is_home") else "원정")
                    hl.setText(f"스트레스 +{self._match_stress_preview(p, match_info.get('is_home', False))}")
                    if ml:
                        ml.setText(_card_text("🎖️", match_info['league_name'], f"{rname} ({loc})", f"vs {opp_disp}"))
                        ml.setStyleSheet("color:#00A6A6;font-weight:bold;font-size:12px;"
                                         "background:#123333;border-radius:4px;padding:4px;")
                        ml.show()
                elif match_info.get("carabao"):
                    # [2026-12-13 신설] 카라바오컵 — 3·4부컵과 같은 필드 셰이프(league_name/round_name/opp/opp_tier),
                    # 색만 카라바오 전용. 이 분기가 없으면 마지막 else(일반 리그)로 떨어져 리그 경기처럼 보인다.
                    rname = match_info.get("round_name", "")
                    opp   = match_info.get("opp", "")
                    _otier = match_info.get("opp_tier")
                    opp_disp = f"{opp} ({_otier}부)" if _otier else opp
                    loc   = "중립" if match_info.get("neutral") else ("홈" if match_info.get("is_home") else "원정")
                    hl.setText(f"스트레스 +{self._match_stress_preview(p, match_info.get('is_home', False))}")
                    if ml:
                        ml.setText(_card_text("🥤", match_info['league_name'], f"{rname} ({loc})", f"vs {opp_disp}"))
                        ml.setStyleSheet(f"color:{_CARABAO_TXT_COLOR};font-weight:bold;font-size:12px;"
                                         f"background:{_CARABAO_BG_COLOR};border-radius:4px;padding:4px;")
                        ml.show()
                elif match_info.get("cwc"):
                    # [2026-07 신설, 신민용 리포트: "클럽월드컵이 안 뜬다/색이
                    # 이상하다"] 분기 자체가 없어서 일반 리그 경기(초록 ⚽)로
                    # 뭉뚱그려 표시되고 있었다 — 전용 아이콘/색으로 분리.
                    stage = match_info.get("stage_ko", "")
                    opp   = match_info.get("opp", "")
                    opp_country = match_info.get("opp_country", "")
                    opp_disp = f"{opp}({opp_country})" if opp_country else opp
                    loc   = "중립" if match_info.get("neutral") else ("홈" if match_info.get("is_home") else "원정")
                    hl.setText(f"스트레스 +{self._match_stress_preview(p, match_info.get('is_home', False))}")
                    if ml:
                        ml.setText(_card_text("🌍", "클럽 월드컵", f"{stage} ({loc})", f"vs {opp_disp}"))
                        # [2026-08 색상 확정, 신민용 최종 승인] 챔피언스가
                        # 블루(#4466ff)로 바뀌면서 헷갈리지 않게 클럽월드컵은
                        # 더 밝은 하늘색으로 확실히 구분한다.
                        ml.setStyleSheet("color:#00bfff;font-weight:bold;font-size:12px;"
                                         "background:#1a2a3a;border-radius:4px;padding:4px;")
                        ml.show()
                elif match_info.get("po"):
                    # [2026-07 신설, 승강 플레이오프] 다른 대회들과 동일한
                    # 패턴 — 색은 "이 경기 결과로 리그가 갈린다"는 긴장감을
                    # 주려고 경고성 노란색 계열로 골랐다(다른 어떤 대회
                    # 색과도 안 겹침: 리그=초록/컵=보라/챔스=황금/CWC=하늘/
                    # 국대=주황·빨강).
                    stage = match_info.get("stage_ko", "")
                    opp   = match_info.get("opp", "")
                    loc   = "홈" if match_info.get("is_home") else "원정"
                    hl.setText(f"스트레스 +{self._match_stress_preview(p, match_info.get('is_home', False))}")
                    if ml:
                        ml.setText(_card_text("⚖", match_info.get("league_name") or "승강 플레이오프", f"{stage} ({loc})", f"vs {opp}"))
                        ml.setStyleSheet("color:#ffee55;font-weight:bold;font-size:12px;"
                                         "background:#3a3315;border-radius:4px;padding:4px;")
                        ml.show()
                else:
                    league_name = match_info.get("league_name", "")
                    loc = "홈" if match_info.get("is_home") else "원정"
                    stress_val = self._match_stress_preview(p, match_info.get("is_home", False))
                    hl.setText(f"스트레스 +{stress_val}")
                    if ml:
                        # [2026-10 신민용 요청] 리그도 둘째 줄에 상대팀.
                        _lopp = match_info.get("opp", "")
                        ml.setText(f"⚽ {league_name} ({loc})" + (f"\nvs {_lopp}" if _lopp else ""))
                        # [2026-07 색상 규칙, 신민용 요청] 리그=초록. 예전엔
                        # 배경만 초록이고 글자색은 노란(#ffcc00)이라 다른
                        # 대회(컵=보라/챔스=황금) 색상 규칙과 안 맞았다.
                        ml.setStyleSheet("color:#66ff99;font-weight:bold;font-size:12px;"
                                         "background:#1a3a1a;border-radius:4px;padding:4px;")
                        ml.show()
            else:
                # [2026-07 재설계] 예전엔 경기 전날이면 콤보를 비활성화하고
                # 텍스트 자체를 "휴식"으로 덮어썼다 — 근데 이러면 사용자가
                # 원래 그날 뭘 골라놨었는지(예: 고강도)가 화면에서 아예
                # 사라지고, 진짜 사용자가 "휴식"을 고른 것처럼 보였다.
                # 이제는 경기 매치 라벨(ml)과 똑같은 방식으로 콤보 자체를
                # 숨기고 전용 라벨을 보여준다 — 콤보의 currentText는 절대
                # 안 건드리므로 사용자의 원래 선택이 화면 밑에 그대로
                # 보존되고, 그 경기가 없어지면 콤보가 다시 나타나면서
                # 원래 선택이 그대로 드러난다(별도 복원 로직이 필요
                # 없어짐).
                # [2026-09 변경, 신민용 요청: "대회 전 휴식을 경기 다음날
                # 강제 휴식으로 바꿔줘"] 강제 휴식 시점을 경기 "전날"에서
                # 경기 "다음날"로 바꾼다 — 실제 스트레스/휴식 효과는 이
                # 표시와 무관하게 _advance의 스케줄 빌더(_build_week_sched)
                # 가 "어제 경기 있었으면 오늘 무조건 휴식 처리"로 그대로
                # 적용한다.
                prev_mi = _match_cache.get(d - 1)
                if not prev_mi:
                    # [2026-07 버그수정, 신민용 리포트: "클럽 월드컵 16강이
                    # 11월 19일인데 그 전날(18일)에 파란색 '경기 전 휴식'
                    # 표시가 안 뜬다"] 예전엔 참조하는 날이 캐시에 아예
                    # 없을 때만(사실상 번들 경계 등 예외 상황) 라이브로
                    # 다시 확인했다 — 그런데 하루씩 모드에서 캐시는 번들이
                    # 잠긴 시점 기준이라, 그 범위 밖 날짜는 캐시에 없을 수
                    # 있다. 캐시가 "경기 없음"(None)이라고 할 때는 항상
                    # 가볍게 한 번 더 살아있는 조회로 재확인한다 — 실제
                    # 경기가 있으면 캐시보다 라이브가 항상 옳고, 없으면
                    # 조회 결과도 그대로 None이라 손해가 없다.
                    # [2026-09 버그수정] d-1이 이미 지난 날(주 경계 등)이면
                    # 그 경기는 이미 끝나 있는 게 정상이므로
                    # include_played=True로 조회해야 찾을 수 있다.
                    prev_mi = self._get_match_for_day(d - 1, p, st=st, include_played=True)
                # [2026-07 안전장치] "미정" placeholder(아직 대진 미확정
                # 미래 라운드)는 실제 경기가 아니라 advance_days의 강제
                # 휴식 로직도 이걸 모른다 — 여기서 "어제 경기 있음"으로
                # 취급해 "경기 다음날 휴식"을 미리 보여주면, 실제로
                # 진행했을 때 적용되는 훈련(사용자가 고른 값)과 화면
                # 미리보기가 어긋난다. pending은 이 미리보기 트리거에서
                # 제외한다.
                if prev_mi and prev_mi.get("pending"):
                    prev_mi = None
                # [2026-12-07 MYG] 유스 경기 다음 날도 강제 휴식(주 경계는 직전 처리일 기준)
                _ym_rest = (not prev_mi) and not _mil_duty(d, p) and (
                    (_ym_idx is not None and i == _ym_idx + 1) or (i == 0 and _ym_first_rest))
                if prev_mi or _ym_rest:
                    cb.hide()
                    if (_ym_rest and _ymb is not None and not self._step_mode and _ym_idx is not None
                            and i == _ym_idx + 1 and not _ym_has_match and _ym_day_ok(d, p)):
                        _ymb.show()
                    if _ym_rest:
                        try:   # 유스 경기 다음 날은 평범한 휴식 — 실제 휴식 스트레스를 보여준다
                            from game_engine import effective_training_stress as _ets_ym
                            hl.setText(f"🛌 유스 경기 다음날 (스트레스 {_ets_ym(p, '휴식'):+d})")
                        except Exception:
                            hl.setText("🛌 유스 경기 다음날 휴식")
                    else:
                        hl.setText("🛌 경기 다음날 (스트레스 -15)")
                    if ml:
                        ml.setText("🛌 유스 경기 다음날 휴식" if _ym_rest else "🛌 경기 다음날 휴식")
                        # [2026-08 색상 확정, 신민용 최종 승인]
                        ml.setStyleSheet("color:#88bbff;font-weight:bold;font-size:12px;"
                                         "background:#1a243a;border-radius:4px;padding:4px;")
                        ml.show()
                else:
                    _duty = _mil_duty(d, p)
                    if _duty:
                        # [2026-10 신민용 확정] 복무 중엔 훈련 선택이 잠기고 "일과"(평일)/"휴식"(주말)/
                        # "유격"(중간 비시즌 가운데 1주)/"혹한기"(51주)로 고정 — 능력치는 훈련·휴식으로 안 변한다.
                        cb.hide()
                        _txt, _fg, _bg = _MIL_DUTY_STYLE.get(_duty, _MIL_DUTY_STYLE["일과"])
                        try:
                            from game_engine import effective_training_stress as _ets
                            from constants import MILITARY_DUTY_LOAD_AS as _MDL
                            _sc = _ets(p, _MDL.get(_duty, "저강도"))
                            hl.setText(f"스트레스 {_sc:+d} · 능력치 고정")
                        except Exception:
                            hl.setText("복무 중 능력치 고정")
                        if ml:
                            ml.setText(_txt)
                            ml.setStyleSheet(f"color:{_fg};font-weight:bold;font-size:12px;"
                                             f"background:{_bg};border-radius:4px;padding:4px;")
                            ml.show()
                        continue
                    if ml: ml.hide()
                    cb.setEnabled(True)
                    hl.setText("")
                    cb.show()

        # [2026-12-07 MYG] 유스 경기 선택지 — 조건이 맞는 날만 고를 수 있게(묶음에 1번)
        # [2026-12-08] 비시즌 날도 고를 수 있다(실제 처리는 고강도 — _ym_sanitize). 시즌 날은 예전 조건 그대로.
        _ym_ok = set()
        _ym_off_idx = None      # 고강도로 처리될 비시즌 유스 경기 날(묶음 첫 번째 선택만 — _ym_sanitize와 같은 순서)
        for _k, _cbk in enumerate(self.week_combos):
            _ix = _cbk.findText(_YM_LABEL)
            if _ix < 0:
                continue
            _dk = bundle_start + _k
            _off = _ym_pick_ok(_dk, p) and not _ym_season(_dk)
            _ok = _off or (not _ym_has_match and _ym_day_ok(_dk, p))
            if (_off and _ym_off_idx is None and _cbk.currentText() == _YM_LABEL
                    and (_ym_idx is None or _ym_idx > _k)):
                _ym_off_idx = _k
            try:
                _it = _cbk.model().item(_ix)
                if _it is not None:
                    _it.setEnabled(bool(_ok))
            except Exception:
                pass
            if _ok:
                _ym_ok.add(_k)
        self._ym_ok = _ym_ok
        self._ym_idx_cur = None if (_ym_off_idx is not None and _ym_idx is not None and _ym_off_idx < _ym_idx) else _ym_idx
        self._ym_off_idx = _ym_off_idx
        self._ym_last_text = {_k: _cbk.currentText() for _k, _cbk in enumerate(self.week_combos)}
        self._ym_bundle_start = bundle_start

        # 버튼 활성/비활성
        from constants import SEASON_PHASES
        _ps_s, _ps_e = SEASON_PHASES["preseason1"]      # 1~3주
        _os_s, _os_e = SEASON_PHASES["postseason"]       # 44~52주 (국제대회 전용 비시즌)
        is_pre  = _ps_s <= week <= _ps_e
        is_post = _os_s <= week <= _os_e
        is_off  = is_pre or is_post

        from game_engine import my_join_window_min_age as _eff_mja   # [2026-11-19 MY_AGE16_RULES] 성인팀 16세(뛰어난 선수 14세)
        _min_join_age = _eff_mja(p)
        age = p.get("age", 16)
        has_team  = bool(p.get("current_team_id"))
        # [2026-11-01 신민용 승인 — 프리시즌 오퍼 1주차 제한] 무소속 입단은 프리시즌 오퍼 구간(1주차)에만 — 프리시즌(1~3주) 판정 is_pre는 다른 곳에서 그대로.
        from game_engine import preseason_offer_open as _pre_open
        can_join  = _pre_open(week) and age >= _min_join_age and not has_team and not self._join_used
        # [2026-12-04 신민용 확정 — 유스 흐름 A] 가상 유스 소속 중에는 팀에 들어가 있는 것과 같다 — 팀 입단은 닫고(버튼은 보이되
        # 비활성), 제안은 프리시즌 1주차 자동 오퍼 창으로 온다. 유스 계약 종료·이동 대기가 되면 다시 열린다(vy_team_id=0).
        _in_youth = bool(p.get("vy_team_id"))
        if _in_youth:
            can_join = False
        self.btn_join.setToolTip("유스 소속 중에는 팀 입단을 할 수 없습니다 — 제안은 프리시즌 1주차 오퍼 창으로 옵니다"
                                 if _in_youth else "")

        self.btn_join.setEnabled(can_join)
        self.btn_join.setVisible(not has_team)
        # [2026-07] 에이전트는 이제 비시즌 제한 없이 언제든 변경 가능하므로
        # 버튼도 항상 활성화한다(예전엔 is_off일 때만 눌렸음).
        # [은퇴] 리그 경기(신규 캘린더: 43주)가 끝나고 우승·수상이 확정 가능한
        #   국제대회 비시즌(44~52주), 그리고 새 시즌 시작 직후이자 계약 연장
        #   거절 타이밍인 프리시즌(1~3주)에 허용.
        #   - 프리시즌: 직전 시즌은 이미 시즌전환(_end_of_season)으로 우승·수상이
        #     확정됐고, 새 시즌은 아직 경기가 없어 누락 위험이 없다.
        #   - 그 외(4~43주) 리그 진행 중에는 여전히 은퇴 불가(우승 누락 방지).
        # [2026-07 요청 반영] 예전엔 리그 진행 중(4~43주)엔 은퇴가 막혀 있었다
        # (우승·수상 확정 전에 은퇴해서 누락되는 걸 막기 위함) — 신민용 요청으로
        # 항상 활성화한다. 트로피/수상 누락 위험은 여전히 존재할 수 있으니 참고.
        can_retire = True
        self.btn_retire.setEnabled(can_retire)
        # [2026-10] 복무 중 은퇴 예약 상태를 버튼에 표시
        self.btn_retire.setText("🏁 새 게임(예약됨)" if (p.get("military_status") == "serving"
                                                    and int(p.get("military_retire_pending") or 0) == 1)
                                else "🏁 새 게임")
        has_team = bool(p.get("current_team_id"))
        self.btn_standing.setEnabled(has_team)
        self.btn_schedule.setEnabled(has_team)
        self.btn_my_team.setEnabled(has_team)
        # [2026-10 신설] 임대 버튼 — 활성 조건·문구는 엔진 상태(my_loan) 그대로.
        try:
            from ui.loan_window import loan_button_state, loan_button_label
            _loan_ok, _loan_tip = loan_button_state(p)
            self.btn_loan.setEnabled(_loan_ok)
            self.btn_loan.setToolTip(_loan_tip)
            self.btn_loan.setText(loan_button_label(p))
        except Exception as _le:
            print("임대 버튼 갱신 오류:", _le)
        # [2026-11-21 신설] 이적 요청 버튼 — 임대 버튼과 같은 방식: 열 수 있는 상태면 켜고(창에서 상태·제출 가능
        # 여부를 엔진 판정 그대로 보여준다), 문구에 볼 것(구단 거절·결과)을 표시한다.
        try:
            from ui.transfer_request_window import transfer_button_state, transfer_button_label
            _tr_ok, _tr_tip = transfer_button_state(p)
            self.btn_transfer_req.setEnabled(_tr_ok)
            self.btn_transfer_req.setToolTip(_tr_tip)
            self.btn_transfer_req.setText(transfer_button_label(p))
        except Exception as _tre:
            print("이적 요청 버튼 갱신 오류:", _tre)
        try:
            from ui.my_position_window import position_button_label
            self.btn_position.setText(position_button_label())
        except Exception as _pbe:
            print("포지션 버튼 갱신 오류:", _pbe)

        # [오퍼 토글] 시즌 구간과 무관하게 언제든 켜고 끌 수 있다.
        #   [2026-11-21] 이적 요청 재설계로 "이적 요청 중이면 OFF여도 오퍼가 옴" 예외는 폐기.
        offers_on = bool(p.get("offers_enabled", 1))
        if offers_on:
            self.btn_offer_toggle.setText("🔔 오퍼 ON")
            self.btn_offer_toggle.setToolTip("클릭하면 자동 이적 오퍼 알림을 끕니다")
        else:
            self.btn_offer_toggle.setText("🔕 오퍼 OFF")
            self.btn_offer_toggle.setToolTip("클릭하면 자동 이적 오퍼 알림을 켭니다 (팀 입단에는 영향 없음)")

        # [2026-07 신설] 판매추진 토글 — 꺼도 조건이 매우 심각해지면
        # 구단이 최종 결정을 내릴 수 있다는 걸 항상 툴팁으로 알려준다.
        sale_push_on = bool(p.get("allow_club_sale_push", 1))
        if sale_push_on:
            self.btn_sale_push_toggle.setText("🏟 판매추진 ON")
            self.btn_sale_push_toggle.setToolTip(
                "구단이 이적을 추진할 수 있습니다. 클릭하면 억제합니다.")
        else:
            self.btn_sale_push_toggle.setText("🏟 판매추진 OFF")
            self.btn_sale_push_toggle.setToolTip(
                "구단의 판매 추진을 억제합니다(리스트 등재·오퍼 증가 없음). "
                "단, 매우 심각한 상황(강등+계약임박+불화 등 다수 겹침)에서는 "
                "그래도 구단이 최종 결정을 내릴 수 있습니다.")

        # [2026-10 신설] 임대추진 토글 + 판매·임대추진 OFF 안내 줄.
        loan_push_on = bool(p.get("allow_club_loan_push", 1))
        if loan_push_on:
            self.btn_loan_push_toggle.setText("🔄 임대추진 ON")
            self.btn_loan_push_toggle.setToolTip(
                "구단의 임대 제안을 받습니다. 클릭하면 구단 임대 제안을 자동으로 거절합니다.")
        else:
            self.btn_loan_push_toggle.setText("🔄 임대추진 OFF")
            self.btn_loan_push_toggle.setToolTip(
                "구단의 임대 제안을 창 없이 자동으로 거절합니다. 정리 목적 임대를 거절하면 "
                "출전 우선순위가 낮아집니다(육성 목적은 영향 없음). 내가 내는 임대 신청은 그대로 가능합니다.")
        _off_lines = []
        if not sale_push_on:
            _off_lines.append("⚠ 판매추진 OFF — 구단 동향 알림을 숨깁니다. "
                              "매우 심각한 상황의 판매 제안은 그래도 뜹니다.")
        if not loan_push_on:
            _off_lines.append("⚠ 임대추진 OFF — 구단의 임대 추진을 자동으로 거절해 불이익을 받을 수 있습니다 "
                              "(정리 목적 임대 거절 시 출전 기회 감소).")
        try:
            from player import my_loan as _ml
            if _ml.bench_mult(p) > 1.0:
                _off_lines.append(f"⚠ 정리 목적 임대 거절로 출전 불이익 적용 중 "
                                  f"({int(p.get('loan_refused_year') or 0) + 1}년 시즌까지, 팀을 옮기면 해제)")
        except Exception as _ble:
            print("임대 불이익 표시 오류:", _ble)
        self.lbl_push_off.setText("\n".join(_off_lines))
        self.lbl_push_off.setVisible(bool(_off_lines))

        # [국대 발탁 자동거절 토글] 켜져 있으면 대표팀 발탁 제안 Yes/No
        # 팝업 자체를 띄우지 않고 자동으로 거절한다.
        auto_decline_on = bool(p.get("auto_decline_callup", 0))
        if auto_decline_on:
            self.btn_nat_auto_decline.setText("🌍 국대 발탁 자동거절 ON")
            self.btn_nat_auto_decline.setToolTip(
                "대표팀 발탁 제안이 오면 팝업 없이 자동으로 거절합니다. 클릭하면 끕니다.")
        else:
            self.btn_nat_auto_decline.setText("🌍 국대 발탁 자동거절 OFF")
            self.btn_nat_auto_decline.setToolTip(
                "클릭하면 대표팀 발탁 제안을 팝업 없이 자동으로 거절하도록 켭니다. "
                "(22세 이후 대표팀을 선택해두면 그 나라에서만 발탁 제안이 옵니다)")

        # [2026-09 신설] 국가대표 은퇴 토글 — ON이면 위 자동거절과 같은
        # 경로로 대기 중인 발탁 제안을 전부 거절 처리하되(아래 세 호출부의
        # auto_decline_on 판정에 nat_retired도 같이 반영), 커리어 기록에
        # '국대 은퇴'/'국대 은퇴 취소'로 남는다는 점이 다르다.
        nat_retired_on = bool(p.get("nat_retired", 0))
        # [2026-09 신설, 신민용 요청: "이거 여러번 누를 수 있으면 안되니
        # 1년에 한 번만 누를 수 있게"] 가장 최근 토글이 올해 안에 있었으면
        # 버튼 자체를 비활성화 — 클릭 핸들러(_do_toggle_nat_retire)도
        # 같은 조건을 한 번 더 검사하지만(방어적 이중 체크), 평소엔 이
        # setEnabled(False)로 아예 눌리지 않아 사용자가 바로 알 수 있다.
        _nr_last_year = self._nat_retire_last_toggle_year()
        _nr_locked = (_nr_last_year is not None and _nr_last_year == year)
        self.btn_nat_retire.setEnabled(not _nr_locked)
        if nat_retired_on:
            self.btn_nat_retire.setText("🏳 국가대표 은퇴 ON")
            if _nr_locked:
                self.btn_nat_retire.setToolTip(
                    "국가대표팀에서 은퇴한 상태입니다(커리어 기록에 남음). "
                    f"{year}년엔 이미 상태를 변경했습니다 — 내년부터 다시 "
                    "누를 수 있습니다.")
            else:
                self.btn_nat_retire.setToolTip(
                    "국가대표팀에서 은퇴한 상태입니다(커리어 기록에 남음). "
                    "클릭하면 은퇴를 취소하고 대표팀에 복귀합니다. "
                    "(1년에 한 번만 변경 가능)")
        else:
            self.btn_nat_retire.setText("🏳 국가대표 은퇴 OFF")
            if _nr_locked:
                self.btn_nat_retire.setToolTip(
                    f"{year}년엔 이미 상태를 변경했습니다 — 국가대표 은퇴는 "
                    "1년에 한 번만 바꿀 수 있습니다. 내년부터 다시 누를 수 있습니다.")
            else:
                self.btn_nat_retire.setToolTip(
                    "클릭하면 국가대표팀에서 은퇴합니다 — 앞으로 발탁 제안을 받지 "
                    "않고, 커리어 기록에 '국대 은퇴'가 남습니다. 언제든 다시 눌러 "
                    "은퇴를 취소(복귀)할 수 있지만, 1년에 한 번만 변경 가능합니다.")

        # [2026-12-20 신설] 프로 은퇴 버튼 / 은퇴한 뒤에는 입단·오퍼·국가대표·에이전트 관련 버튼을 모두 닫는다.
        _pro_ret = bool(int(p.get("pro_retired") or 0))
        if _pro_ret:
            self.btn_pro_retire.setEnabled(False)
            self.btn_pro_retire.setText("🚪 은퇴함")
            self.btn_pro_retire.setToolTip(f"{p.get('pro_retired_year')}년에 프로 선수 생활을 마쳤습니다(되돌릴 수 없음).")
            for _b in (self.btn_join, self.btn_loan, self.btn_transfer_req, self.btn_position, self.btn_agent, self.btn_offer_toggle,
                       self.btn_sale_push_toggle, self.btn_loan_push_toggle, self.btn_nat_auto_decline,
                       self.btn_nat_retire):
                _b.setEnabled(False)
                _b.setToolTip("프로 은퇴한 선수입니다")
        else:
            self.btn_pro_retire.setText("🚪 은퇴")
            self.btn_pro_retire.setEnabled(True)
            self.btn_pro_retire.setToolTip("프로 선수 생활을 마칩니다(되돌릴 수 없음) — 게임은 계속됩니다. "
                                           "팀이 있으면 프리시즌·시즌 종료 뒤에, 팀이 없으면 언제든 가능합니다.")

        # 모드 토글 버튼: 묶음 진행 중(_step_idx>0)엔 전환 불가 → 회색 비활성.
        # 전환 가능할 때(묶음 시작 전)는 파란색으로 강조.
        switchable = (self._step_idx == 0)
        self.btn_mode.setEnabled(switchable)
        self.btn_mode.setProperty("switchable", "true" if switchable else "false")
        self.btn_mode.style().unpolish(self.btn_mode)
        self.btn_mode.style().polish(self.btn_mode)

        # 경기 있는지
        has_match = self._check_match(week, p)
        self.lbl_no_match.setVisible(not has_match)

        # 팀 있을 때만 감독/포메이션 표시
        self.formation.setVisible(has_team)
        if has_team:
            # 현재 대회 컨텍스트 감지 → 포메이션 위젯에 전달
            # [2026-08 v3.3 신설, 신민용 요청: "리그랑 챔스가 겹치는 주엔
            # 리그를 보고 싶을 때도 있는데, 1주씩 돌리면 챔스 처리하는
            # 동안 리그를 확인할 방법이 없다"] 이제 이번 주 내가 걸쳐
            # 있는 대회 전부를 options로 넘겨서, 포메이션 위젯이 필터
            # 버튼을 보여줄 수 있게 한다(대회가 하나뿐이면 필터 자체가
            # 안 뜨므로 화면은 예전과 동일).
            _options, _ctx = self._get_formation_context_options(week, p)
            self.formation.load_team(
                p["current_team_id"],
                context=_ctx,
                options=_options,
                manager_rel=p.get("manager_relation", 50),
                # [2026-08 버그수정] 상대팀 목록 캐시 무효화용 — 아래
                # formation_widget.load_team()의 ctx_key 주석 참고.
                year=p.get("current_year"))

        self._update_preview()
        self._sync_box_heights()      # [2026-12-25] 일정 칸·포메이션 높이

    def _get_formation_context_options(self, week, p):
        """이번 주 내가 걸쳐 있는 모든 대회를 [(label, context), ...]로
        모아서 돌려주고, 그 중 "자동으로 고를 기본값" context도 함께
        돌려준다(예전 _get_formation_context()와 동일한 우선순위:
        국가대표→챔피언스→유로파→컨퍼런스→슈퍼컵→클럽월드컵→국내컵 순으로
        가장 먼저 발견된 것이 기본값). "리그"는 팀이 있으면 항상 후보에
        넣는다 — 그래야 대회 경기가 진행 중인 주에도 필터로 언제든 리그
        화면으로 돌아갈 수 있다. 겹치는 대회가 없으면(옵션 1개) 포메이션
        위젯 쪽에서 필터 버튼 자체를 숨긴다."""
        options = []
        default_ctx = None
        default_set = False

        def _consider(label, ctx):
            nonlocal default_ctx, default_set
            options.append((label, ctx))
            if not default_set:
                default_ctx = ctx
                default_set = True

        # 국가대표 대회 확인
        try:
            import intl_engine
            from game_engine import get_state
            st = get_state()
            t = intl_engine.get_my_tournament(st["current_year"]) if st else None
            if t and t.get("my_selected") == 1 and t.get("status") != "done":
                nat = t.get("my_nat") or p.get("nationality1", "")
                if not nat:
                    nat = p.get("fixed_nat") or p.get("nationality1", "")
                # get_my_match로 정확한 stage/grp 파악 (조별리그면 내 그룹만 표시용)
                _im = intl_engine.get_my_match(week, p=p)
                _stage    = _im["stage"] if _im else (t.get("status") or "group")
                _stage_ko = _im.get("stage_ko", "") if _im else ""
                if _im:
                    _grp = _im["grp"]
                else:
                    # 비경기 주차: intl_entries에서 내 조 직접 조회
                    try:
                        from database import get_conn as _gc
                        _c = _gc()
                        _er = _c.execute(
                            "SELECT grp FROM intl_entries WHERE tournament_id=? AND country=?",
                            (t["id"], nat)).fetchone()
                        _c.close()
                        _grp = _er["grp"] if _er and _er["grp"] else ""
                    except Exception:
                        _grp = ""
                _consider("국가대표", {
                    "intl": True,
                    "tournament_id": t["id"],
                    "league_name": t["name"],
                    "my_nat": nat,
                    "stage": _stage,
                    "stage_ko": _stage_ko,
                    "grp": _grp,
                    "week": week,
                })
        except Exception:
            pass
        # 챔피언스리그 확인 (41~52주)
        try:
            from competition import champions_engine
            from game_engine import get_state as _gs
            _st = _gs()
            cl_m = champions_engine.get_my_cl_match(week, p=p)
            if cl_m:
                _consider("챔피언스", {
                    "cl": True,
                    "cl_kind": "champions",
                    "tournament_id": cl_m["tournament_id"],
                    "league_name": cl_m.get("league_name", ""),
                    "stage": cl_m.get("stage", "group"),
                    "stage_ko": cl_m.get("stage_ko", ""),
                    "grp": cl_m.get("grp", ""),
                    "week": week,
                })
            else:
                # 경기 없는 주차에도 대회 진행 중이면 조별리그 context 유지
                # (포메이션 위젯이 내 조 팀 목록을 표시하기 위해)
                if _st:
                    cl_gi = champions_engine.get_my_cl_group_info(_st["current_year"])
                    if cl_gi:
                        # _my_cl_tournament로 대회 정보 가져오기
                        from competition.champions_engine import _my_cl_tournament
                        _cp = p  # center_panel의 p
                        _ct = _my_cl_tournament(_cp, _st["current_year"])
                        if _ct and _ct.get("status") != "done":
                            _consider("챔피언스", {
                                "cl": True,
                                "cl_kind": "champions",
                                "tournament_id": _ct["id"],
                                "league_name": _ct["name"],
                                "stage": "group",
                                "stage_ko": "",
                                "grp": cl_gi["grp"],
                                "week": week,
                            })
        except Exception:
            pass
        # 유로파리그급/컨퍼런스리그급 확인 (2026-08 신설, 챔스와 동일 주차)
        try:
            from competition import europa_engine
            el_m = europa_engine.get_my_el_match(week, p=p)
            if el_m:
                _consider("유로파", {
                    "cl": True,
                    "cl_kind": "europa",
                    "tournament_id": el_m["tournament_id"],
                    "league_name": el_m.get("league_name", ""),
                    "stage": el_m.get("stage", "league"),
                    "stage_ko": el_m.get("stage_ko", ""),
                    "grp": el_m.get("grp", ""),
                    "week": week,
                })
        except Exception:
            pass
        try:
            from competition import conference_engine
            ecl_m = conference_engine.get_my_ecl_match(week, p=p)
            if ecl_m:
                _consider("컨퍼런스", {
                    "cl": True,
                    "cl_kind": "conference",
                    "tournament_id": ecl_m["tournament_id"],
                    "league_name": ecl_m.get("league_name", ""),
                    "stage": ecl_m.get("stage", "league"),
                    "stage_ko": ecl_m.get("stage_ko", ""),
                    "grp": ecl_m.get("grp", ""),
                    "week": week,
                })
        except Exception:
            pass
        # [2026-08 신설, 11순위] 슈퍼컵 확인 — 챔스/유로파/컨퍼런스와 같은
        # 방식(공용 get_my_match)이지만, 연 1회·4팀뿐이라 사실상 결승까지
        # 오른 팀만 이 분기를 탄다.
        try:
            from competition import super_cup_engine
            sc_m = super_cup_engine.get_my_super_cup_match(week, p=p)
            if sc_m:
                _consider("슈퍼컵", {
                    "cl": True,
                    "cl_kind": "super_cup",
                    "tournament_id": sc_m["tournament_id"],
                    "league_name": sc_m.get("league_name", ""),
                    "stage": sc_m.get("stage", "SF"),
                    "stage_ko": sc_m.get("stage_ko", ""),
                    "grp": sc_m.get("grp", ""),
                    "week": week,
                })
        except Exception:
            pass
        # 클럽 월드컵 확인 (43~52주, 4년에 한 번)
        try:
            from competition import club_world_cup_engine
            cwc_m = club_world_cup_engine.get_my_cwc_match(week, p=p)
            if cwc_m:
                _consider("클럽월드컵", {
                    "cwc": True,
                    "tournament_id": cwc_m["tournament_id"],
                    "league_name": cwc_m.get("league_name", "클럽 월드컵"),
                    "stage": cwc_m.get("stage", "group"),
                    "stage_ko": cwc_m.get("stage_ko", ""),
                    "grp": cwc_m.get("grp", ""),
                    "week": week,
                })
        except Exception:
            pass
        # [2026-08 v3.3 신설] 국내컵 — 예전엔 이 판정 자체가 없어서
        # 포메이션 위젯이 국내컵 상대를 절대 보여줄 수 없었다.
        try:
            from competition import cup_engine
            cup_m = cup_engine.get_my_cup_match(week, p=p)
            if cup_m:
                _consider("국내컵", {
                    "cup": True,
                    "tournament_id": cup_m["tournament_id"],
                    "league_name": cup_m.get("league_name", "국내컵"),
                    "week": week,
                })
        except Exception:
            pass
        # [2026-09 신설] 국내 슈퍼컵 — 연 1회, 4주차뿐이라 사실상 그 해
        # 결승에 오른(=리그 우승 또는 컵 우승/준우승) 팀만 이 분기를 탄다.
        try:
            from competition import domestic_super_cup_engine
            dsc_m = domestic_super_cup_engine.get_my_domestic_sc_match(week, p=p)
            if dsc_m:
                _consider("국내슈퍼컵", {
                    "domestic_sc": True,
                    "tournament_id": dsc_m["tournament_id"],
                    "league_name": dsc_m.get("league_name", "국내슈퍼컵"),
                    "week": week,
                })
        except Exception:
            pass

        # 리그는 팀이 있으면 항상 후보(필터로 언제든 돌아갈 수 있게).
        options.append(("리그", None))
        if not default_set:
            default_ctx = None

        return options, default_ctx

    def _check_match(self, week, p):
        lid = p.get("current_league_id",0)
        tid = p.get("current_team_id",0)
        if not lid or not tid: return False
        from database import get_conn
        conn = get_conn()
        row = conn.execute(
            "SELECT COUNT(*) as n FROM match_results WHERE league_id=? "
            "AND week=? AND (home_team_id=? OR away_team_id=?)",
            (lid, week, tid, tid)).fetchone()
        conn.close()
        if row["n"] > 0:
            return True
        import intl_engine
        if intl_engine.has_my_match_between(week, week):
            return True
        from competition import champions_engine
        if champions_engine.has_my_cl_match_between(week, week):
            return True
        from competition import europa_engine
        if europa_engine.has_my_el_match_between(week, week):
            return True
        from competition import conference_engine
        if conference_engine.has_my_ecl_match_between(week, week):
            return True
        from competition import super_cup_engine
        if super_cup_engine.has_my_super_cup_match_between(week, week):
            return True
        from competition import domestic_super_cup_engine
        if domestic_super_cup_engine.has_my_domestic_sc_match_between(week, week):
            return True
        from competition import cup_engine
        if cup_engine.has_my_cup_match_between(week, week):
            return True
        from competition import club_world_cup_engine
        return club_world_cup_engine.has_my_cwc_match_between(week, week)

    def _ym_combo_changed(self, idx, text):
        """[2026-12-07 MYG] 유스 경기 선택·해제·옮기기. 묶음에 유스 경기는 1번 — 다른 날에서 유스 경기를 고르면
        원래 유스 경기 날은 그 날의 이전 일정(유스 경기를 고르기 전 선택)으로 되돌린다. 그 뒤 화면을 다시 배치한다
        (다음 날 강제 휴식·옮기기 버튼). 유스 경기와 무관한 변경은 그대로."""
        last = getattr(self, "_ym_last_text", None)
        if last is None:
            last = self._ym_last_text = {}
        prev = last.get(idx)
        last[idx] = text
        if getattr(self, "_restoring", False) or getattr(self, "_ym_moving", False):
            return
        if text != _YM_LABEL and prev != _YM_LABEL:
            return
        prev_sel = getattr(self, "_ym_prev_sel", None)
        if prev_sel is None:
            prev_sel = self._ym_prev_sel = {}
        bs = getattr(self, "_ym_bundle_start", 0)
        if text == _YM_LABEL:
            if prev and prev != _YM_LABEL:
                prev_sel[bs + idx] = prev              # 이 날의 이전 일정(옮겨 가면 이걸로 되돌린다)
            self._ym_moving = True
            try:
                for _k, _cbk in enumerate(self.week_combos):
                    if _k != idx and _cbk.currentText() == _YM_LABEL:
                        _back = prev_sel.pop(bs + _k, None) or TRAIN_DEFAULTS[_k]
                        if _back == _YM_LABEL:
                            _back = "휴식"
                        _cbk.setCurrentText(_back)
            finally:
                self._ym_moving = False
        if getattr(self, "_ym_relayout_busy", False):
            return
        self._ym_relayout_busy = True

        def _go():
            try:
                self.refresh()
            finally:
                self._ym_relayout_busy = False
        QTimer.singleShot(0, _go)

    def _ym_move_here(self, idx):
        """[MYG] 유스 경기 다음 날(강제 휴식) 카드의 '유스 경기로 변경' 버튼 — 유스 경기를 이 날로 옮긴다."""
        if self._step_mode or idx >= len(self.week_combos):
            return
        self.week_combos[idx].setCurrentText(_YM_LABEL)

    def _on_day_combo_changed(self, idx, text):
        """[2026-07 추가] 콤보 idx번(0~6)이 바뀌었을 때, 지금 그게 실제로
        가리키는 연중 일자(day)를 계산해서 '사용자가 직접 고른 값'으로
        저장한다. 단, 지금 그 콤보가 비활성 상태(강제 휴식 잠금 중)라면
        이건 내가 setCurrentText로 프로그램적으로 바꾼 것뿐이라 저장하지
        않는다 — 그래야 나중에 강제 휴식이 풀렸을 때 사용자의 원래 선택을
        복원할 수 있다."""
        if self._restoring:
            return
        cb = self.week_combos[idx]
        if not cb.isEnabled():
            return
        st = get_state()
        if not st:
            return
        from constants import DAYS_PER_WEEK
        week = st["current_week"]
        day  = st.get("current_day") or ((week - 1) * DAYS_PER_WEEK + 1)
        bundle_start = day - self._step_idx if self._step_mode else day
        self._day_prefs[bundle_start + idx] = text

    def _update_preview(self):
        total_stress = 0
        total_stress_hi = 0   # [2026-11] 경기일은 "+6~16"처럼 범위라 최대값을 따로 더한다
        total_load = 0
        # 휴식 행복도는 실제로 random.randint(4,8) → 평균 6으로 추산하되,
        # 표시는 범위(+4~8)임을 알 수 있게 한다.
        rest_count = 0
        # 성격/신체특징 stress_mult 가 반영된 '실제 적용' 스트레스를 표시한다.
        from game_engine import (effective_training_stress, effective_training_injury_load,
                                  get_player, is_hard_mode)
        p = get_player() or {}
        # [2026-08 신설, 신민용 확정: "어려움 난이도일 때 얘네(예상 스트레스/
        # 행복도/신체부담) 보이는데 빼야해"] player_panel.py의 vitals_frame과
        # 같은 원칙 — 하드모드에서는 내부 컨디션 수치를 여기서도 숨긴다.
        # 경기 수(lbl_pv_match)는 일정 정보일 뿐 컨디션이 아니라서 계속 표시.
        _hard = is_hard_mode(p)
        # 표 형태라 항목명 칸(_key)과 값 칸을 같이 숨겨야 행이 통째로 빠진다.
        for _w in (self.lbl_pv_stress, self.lbl_pv_stress_key,
                   self.lbl_pv_happy,  self.lbl_pv_happy_key,
                   self.lbl_pv_load,   self.lbl_pv_load_key):
            _w.setVisible(not _hard)
        for i, cb in enumerate(self.week_combos):
            if not cb.isVisible():
                # [2026-07 버그수정, 신민용 리포트: "경기일엔 스트레스 +8이
                # 뜨는데 주간 합계는 +0으로 나옴"] 경기일은 훈련 콤보가
                # 아니라서 여기서 다시 계산은 못 하지만(부상/경기 등 종류가
                # 다양함), week_hints[i]에 이미 표시된 값을 그대로 파싱해서
                # 합계에 포함시킨다 — 표시값과 합계가 항상 일치하게.
                import re
                _hint_txt = self.week_hints[i].text()
                if "스트레스" in _hint_txt:   # 부상("N일 남음") 등은 제외
                    m = re.search(r"([+-]?\d+)(?:~([+-]?\d+))?", _hint_txt)
                    if m:
                        total_stress += int(m.group(1))
                        total_stress_hi += int(m.group(2) if m.group(2) else m.group(1))
                continue
            sel   = cb.currentText()
            ttype = TRAIN_MAP_KO.get(sel, "중강도")
            _ym_off = ttype == "유스경기" and i == getattr(self, "_ym_off_idx", None)
            _ym_no = ttype == "유스경기" and not _ym_off and (i not in getattr(self, "_ym_ok", set())
                                                              or i != getattr(self, "_ym_idx_cur", i))
            if _ym_off:
                ttype = _YM_OFF_AS      # [2026-12-08] 비시즌 유스 경기는 실제로 고강도로 처리된다(_ym_sanitize)
            elif _ym_no:
                ttype = "휴식"          # [MYG] 조건 미달 유스 경기는 실제로 휴식으로 처리된다(_ym_sanitize)
            s_chg = effective_training_stress(p, ttype)
            l_chg = effective_training_injury_load(p, ttype)
            total_stress += s_chg
            total_stress_hi += s_chg
            total_load += l_chg
            if ttype == "휴식":
                rest_count += 1
            sign = "+" if s_chg >= 0 else ""
            if _ym_off:
                self.week_hints[i].setText(f"비시즌 → {_YM_OFF_AS} 훈련 (스트레스 {sign}{s_chg})")
            else:
                self.week_hints[i].setText(f"유스 경기 불가 → 휴식 (스트레스 {sign}{s_chg})" if _ym_no
                                           else f"스트레스 {sign}{s_chg}")

        ss = "+" if total_stress >= 0 else ""
        if total_stress_hi != total_stress:
            sh = "+" if total_stress_hi >= 0 else ""
            self.lbl_pv_stress.setText(f"{ss}{total_stress}~{sh}{total_stress_hi}")
        else:
            self.lbl_pv_stress.setText(f"{ss}{total_stress}")
        ls = "+" if total_load >= 0 else ""
        self.lbl_pv_load.setText(f"{ls}{total_load}")
        if rest_count:
            # 휴식 1회당 +4~8 → 합산 범위로 표시
            self.lbl_pv_happy.setText(
                f"+{rest_count*4}~{rest_count*8}")
        else:
            self.lbl_pv_happy.setText("+0")
        self.lbl_pv_match.setText(f"{getattr(self, '_pv_match_count', 0)}경기")

        # 콤보(훈련 선택)가 바뀌었으니 세이브에 반영.
        self._save_ui_state()

    # ── 모드 토글 ────────────────────────────────

    _MODE_MENU_STYLE = """
        QMenu {
            background-color:#2a2a2a; color:#eee;
            border:1px solid #444; border-radius:6px; padding:4px;
        }
        QMenu::item {
            background-color:transparent; color:#eee;
            padding:8px 16px; border-radius:4px; margin:1px;
        }
        QMenu::item:selected { background-color:#3a6a3a; color:white; }
        QMenu::item:disabled { color: rgba(238,238,238,70); background-color:transparent; }
        QMenu::separator { height:1px; background:#444; margin:4px 6px; }
    """

    def _show_mode_menu(self):
        """[2026-08 신설] 진행 모드 선택 메뉴 — 하루씩/1주씩/1년 넘기기.
        기존엔 버튼 클릭이 곧바로 하루씩↔1주씩 토글이었는데, "1년 넘기기"
        옵션이 추가되면서 세 개 중 하나를 고르는 메뉴 방식으로 바꿨다.
        "1년 넘기기"는 팀이 없을 때만 활성화된다 — 있으면 기본 회색이 아니라
        앱 전체 다크 테마에 맞춘 반투명한 글자색으로 흐리게 표시된다."""
        if self._step_idx > 0 or self._year_active:
            show_toast(self, "⚠  진행 중인 1주를 끝낸 뒤 전환할 수 있습니다", "#cc6600", 1600)
            return

        p = get_player()
        has_team = bool(p and p.get("current_team_id"))

        menu = QMenu(self)
        menu.setStyleSheet(self._MODE_MENU_STYLE)
        act_day  = QAction("📆 하루씩", self)
        act_week = QAction("📅 1주씩", self)
        act_year = QAction("🗓 1년 넘기기 (팀 없을 때만)", self)
        act_year.setEnabled(not has_team)
        # [2026-08 신설, 신민용 요청: "1년 말고 내가 원하는 연도를 입력하는
        # 창도 추가해달라, 이것도 팀 입단하면 1년처럼 선택 불가능하게"]
        # 1년 넘기기와 완전히 같은 가드(팀 있으면 비활성화)를 그대로 쓴다.
        act_custom = QAction("🗓 원하는 연도 입력... (팀 없을 때만)", self)
        act_custom.setEnabled(not has_team)
        menu.addAction(act_day)
        menu.addAction(act_week)
        menu.addSeparator()
        menu.addAction(act_year)
        menu.addAction(act_custom)
        # [2026-12-25 신설, 신민용 요청] 정확한 날짜 — 년 + 주 단위로 넘기기(도착 시점을 입력창에서 미리 보여준다). 가드는 위 둘과 같다.
        act_exact = QAction("🎯 정확한 날짜... (팀 없을 때만)", self)
        act_exact.setEnabled(not has_team)
        menu.addAction(act_exact)

        act_day.triggered.connect(self._set_mode_day)
        act_week.triggered.connect(self._set_mode_week)
        # [2026-08 버그수정, 신민용 리포트: "1년 넘기기를 고르면 버튼에
        # '1년'이 아니라 'False'라고 뜬다"] 원인: QAction.triggered
        # 시그널은 항상 bool(checked) 인자를 하나 넘기는데, 이걸
        # self._set_mode_year(첫 인자가 years)에 그대로 연결해버려서
        # PyQt가 그 bool을 위치인자로 years 자리에 꽂아넣고 있었다 —
        # 그래서 "1년 넘기기"를 고르면 실제로는 _set_mode_year(False)가
        # 호출돼 self._year_target_years=False가 됐고, f"🗓 {years}년"이
        # "🗓 False년"으로 찍혔던 것("원하는 연도 입력"쪽은 _prompt_
        # custom_years를 거쳐 self._set_mode_year(years=spin.value())를
        # 키워드 인자로 명시해서 호출하므로 이 문제가 없었다). 람다로
        # 그 bool을 버리고 years=1을 명시적으로 넘기도록 수정.
        act_year.triggered.connect(lambda _checked=False: self._set_mode_year(years=1))
        act_custom.triggered.connect(self._prompt_custom_years)
        act_exact.triggered.connect(lambda _checked=False: self._prompt_exact_date())

        # [2026-08] 커서 위치가 아니라 버튼 바로 아래에 뜨도록 — 다른 앱
        # 메뉴/콤보박스와 동일한 위치 관례를 따른다(임의 커서 위치보다
        # 예측 가능함).
        menu.exec(self.btn_mode.mapToGlobal(self.btn_mode.rect().bottomLeft()))

    def _set_mode_day(self):
        """하루씩 보기로 전환. 대기 중인 1년 넘기기 재개 상태는 버린다."""
        self._year_mode        = False
        self._year_paused      = False
        self._year_pattern     = None
        self._year_weeks_done  = 0
        self._year_weeks_total = 0
        self._year_target_years = 1
        self._year_exact_weeks = 0
        self._step_mode = True
        self.btn_mode.setText("📆 하루씩")
        self.adv_btn.setText("▶▶  이번 주 진행")
        show_toast(self, "🔍 하루씩 보기  —  1주 일정대로 하루씩 진행", "#664400", 1500)
        self._save_ui_state()
        self.refresh()

    def _set_mode_week(self):
        """1주씩 보기로 전환. 대기 중인 1년 넘기기 재개 상태는 버린다."""
        self._year_mode        = False
        self._year_paused      = False
        self._year_pattern     = None
        self._year_weeks_done  = 0
        self._year_weeks_total = 0
        self._year_target_years = 1
        self._year_exact_weeks = 0
        self._step_mode    = False
        self._locked_sched = None
        self._step_idx     = 0
        self.btn_mode.setText("📅 1주씩")
        self.adv_btn.setText("▶▶  이번 주 진행")
        show_toast(self, "📅 1주씩 보기  —  한 주씩 진행", "#006622", 1400)
        self._save_ui_state()
        self.refresh()

    def _prompt_custom_years(self):
        """[2026-08 신설, 신민용 요청: "1년 말고 내가 원하는 연도를 입력하는
        창을 추가해달라"] 몇 년을 진행할지 물어보는 작은 입력창 — 앱
        다크 테마(_DIALOG_STYLE의 #dlgSpin/#dlgOk)를 그대로 따른다. 값을
        고르면 _set_mode_year(years=N)을 그대로 재사용해서, 이후 로직은
        기존 "1년 넘기기"와 완전히 동일한 경로(52주×N번 반복)를 탄다."""
        p = get_player()
        if p and p.get("current_team_id"):
            show_toast(self, "⚠  팀이 있으면 원하는 연도 넘기기를 쓸 수 없습니다", "#cc6600", 1600)
            return
        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QSpinBox
        dlg = QDialog(self)
        dlg.setWindowTitle("🗓 원하는 연도 입력")
        dlg.setMinimumWidth(320)
        dlg.setStyleSheet(_DIALOG_STYLE)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 16); lay.setSpacing(12)

        hdr = QLabel("🗓 몇 년을 진행할까요?"); hdr.setObjectName("dlgHeader")
        lay.addWidget(hdr)

        spin = QSpinBox(); spin.setObjectName("dlgSpin")
        # [2026-09 확장, 신민용 요청: "년도 기록해서 돌리는 거 최대가
        # 50년인데 99년까지 가능하게 범위 넓혀줘"] 진행 경로 자체는
        # 52주×N번 반복이라 N이 커져도 구조적으로 달라지는 건 없다.
        spin.setRange(1, 99)
        spin.setValue(getattr(self, "_year_target_years", 1) or 1)
        spin.setSuffix("년")
        lay.addWidget(spin)

        btn_row = QHBoxLayout()
        btn_cancel = QPushButton("취소")
        btn_ok = QPushButton("확인"); btn_ok.setObjectName("dlgOk")
        # [2026-08 신설, 신민용 요청: "연도 입력 후 엔터를 누르면 확인을
        # 누른 효과를 줘"] 기본 버튼(default button)으로 지정해두면, 이
        # 다이얼로그 안 어디서 Enter를 눌러도(스핀박스에 포커스가 있을
        # 때 포함) Qt가 자동으로 이 버튼의 클릭을 트리거해준다 — 별도로
        # 키 입력을 가로챌 필요가 없다. 취소 버튼은 autoDefault를 꺼서
        # Enter가 실수로 취소 쪽에 걸리지 않게 한다.
        btn_ok.setDefault(True)
        btn_ok.setAutoDefault(True)
        btn_cancel.setAutoDefault(False)
        btn_row.addWidget(btn_cancel); btn_row.addWidget(btn_ok)
        lay.addLayout(btn_row)

        btn_cancel.clicked.connect(dlg.reject)
        btn_ok.clicked.connect(dlg.accept)
        spin.setFocus()

        _yr_result = dlg.exec()
        dlg.deleteLater()
        if _yr_result == QDialog.DialogCode.Accepted:
            self._set_mode_year(years=spin.value())

    # ── 정확한 날짜(년 + 주) 넘기기 ── [2026-12-25 신설, 신민용 요청]
    def _year_span_label(self):
        """넘기기 길이 문구 — "3년" / 정확한 날짜 모드는 "1년 50주"."""
        n = self._year_exact_weeks
        if not n:
            return f"{getattr(self, '_year_target_years', 1) or 1}년"
        return " ".join(t for t in (f"{n // 52}년" if n >= 52 else "", f"{n % 52}주" if n % 52 else "") if t)

    @staticmethod
    def _date_after_weeks(year, week, n):
        """year년 week주차 시작에서 n주가 지난 시점 → (연도, 주차). 1년 = 52주(시즌 전환은 52주차 끝)."""
        k = int(week) - 1 + int(n)
        return int(year) + k // 52, k % 52 + 1

    def _prompt_exact_date(self):
        """'정확한 날짜' 입력창 — 년·주를 넣으면 도착 시점(연도·주차·날짜·나이)을 바로 보여준다.
        뜻: 지금부터 그만큼 '지난 뒤'. 1주차에 1년 50주 → 내년 50주차까지 지나고 51주차가 시작되는 시점."""
        p, st = get_player(), get_state()
        if not p or not st:
            return
        if p.get("current_team_id"):
            show_toast(self, "⚠  팀이 있으면 정확한 날짜 넘기기를 쓸 수 없습니다", "#cc6600", 1600)
            return
        from PyQt6.QtWidgets import QDialog, QSpinBox
        from constants import week_to_day, day_to_full_date_str
        year, week, age = st["current_year"], st["current_week"], p.get("age", 0)

        dlg = QDialog(self)
        dlg.setWindowTitle("🎯 정확한 날짜")
        dlg.setMinimumWidth(360)
        dlg.setStyleSheet(_DIALOG_STYLE)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 16); lay.setSpacing(12)
        hdr = QLabel("🎯 지금부터 얼마나 진행할까요?"); hdr.setObjectName("dlgHeader")
        lay.addWidget(hdr)

        prev = self._year_exact_weeks or 52
        spin_y = QSpinBox(); spin_y.setObjectName("dlgSpin"); spin_y.setRange(0, 99); spin_y.setSuffix("년")
        spin_w = QSpinBox(); spin_w.setObjectName("dlgSpin"); spin_w.setRange(0, 52); spin_w.setSuffix("주")
        spin_y.setValue(prev // 52); spin_w.setValue(prev % 52)
        row = QHBoxLayout(); row.setSpacing(8)
        row.addWidget(spin_y, 1); row.addWidget(spin_w, 1)
        lay.addLayout(row)

        now_lbl = QLabel(f"현재:  {year}년 {week}주차 ({day_to_full_date_str(year, week_to_day(week))}) · {age}세")
        now_lbl.setStyleSheet("color:#999999;")
        lay.addWidget(now_lbl)
        to_lbl = QLabel(""); to_lbl.setWordWrap(True)
        to_lbl.setMinimumHeight(to_lbl.fontMetrics().lineSpacing() * 3 + 16)
        to_lbl.setStyleSheet("color:#ffdd88;font-weight:bold;background:#252525;border-radius:4px;padding:6px 8px;")
        lay.addWidget(to_lbl)

        btn_row = QHBoxLayout()
        btn_cancel = QPushButton("취소"); btn_cancel.setAutoDefault(False)
        btn_ok = QPushButton("확인"); btn_ok.setObjectName("dlgOk")
        btn_ok.setDefault(True); btn_ok.setAutoDefault(True)      # Enter = 확인
        btn_row.addWidget(btn_cancel); btn_row.addWidget(btn_ok)
        lay.addLayout(btn_row)

        def _preview(*_a):
            n = spin_y.value() * 52 + spin_w.value()
            btn_ok.setEnabled(n > 0)
            if n <= 0:
                to_lbl.setText("1주 이상 입력하세요")
                return
            ty, tw = self._date_after_weeks(year, week, n)
            to_lbl.setText(f"도착:  {ty}년 {tw}주차 시작\n"
                           f"{day_to_full_date_str(ty, week_to_day(tw))} · {age + ty - year}세 · 총 {n}주 진행")

        spin_y.valueChanged.connect(_preview)
        spin_w.valueChanged.connect(_preview)
        _preview()
        btn_cancel.clicked.connect(dlg.reject)
        btn_ok.clicked.connect(dlg.accept)
        spin_y.setFocus(); spin_y.selectAll()
        ok = dlg.exec() == QDialog.DialogCode.Accepted
        n = spin_y.value() * 52 + spin_w.value()
        dlg.deleteLater()
        if ok and n > 0:
            self._set_mode_exact(n)

    def _set_mode_exact(self, weeks):
        """정확한 날짜 모드 선택 — '1년 넘기기'와 같은 반복 진행(_advance_year_start)을 쓰고 총 주 수만 다르다.
        실제 진행은 진행 버튼을 눌러야 시작된다. 입력창이 '지금부터'로 보여줬으므로 중단해 둔 넘기기는 버리고 새로 센다."""
        p, st = get_player(), get_state()
        if not p or not st or p.get("current_team_id"):
            return
        self._year_mode    = True
        self._step_mode    = False
        self._locked_sched = None
        self._step_idx     = 0
        self._year_paused      = False
        self._year_pattern     = None
        self._year_weeks_done  = 0
        self._year_weeks_total = 0
        self._year_exact_weeks = int(weeks)
        ty, tw = self._date_after_weeks(st["current_year"], st["current_week"], weeks)
        self.btn_mode.setText(f"🎯 {self._year_span_label()}")
        self.adv_btn.setText(f"▶▶  {ty}년 {tw}주차로 넘기기 (지금 일정 반복)")
        show_toast(self, f"🎯 {ty}년 {tw}주차까지 {weeks}주  —  진행 버튼을 누르면 지금 짜둔 일정이 반복됩니다",
                   "#664400", 2200)
        self.refresh()

    def _set_mode_year(self, years=1):
        """[2026-08 신설] 1년(또는 원하는 연도) 넘기기 모드 선택. 지금
        화면에 짜여 있는 7일 패턴을 그대로 52×years주 반복할 준비만 여기서
        하고, 실제 진행은 여전히 진행 버튼(adv_btn)을 눌러야 시작된다 —
        메뉴에서 고르자마자 바로 진행되면 실수로 여러 해를 통째로 날릴
        수 있어서다.

        [2026-08 재개 기능 추가] 국가대표 선택 등으로 중단됐던 진행이
        있으면(_year_paused) 그 진행 상황(_year_weeks_done/_year_pattern)을
        그대로 두고 "이어하기" 라벨만 보여준다 — 처음부터 다시 시작하지
        않는다."""
        p = get_player()
        if p and p.get("current_team_id"):
            show_toast(self, "⚠  팀이 있으면 1년 넘기기를 쓸 수 없습니다", "#cc6600", 1600)
            return
        self._year_mode    = True
        self._step_mode    = False
        self._locked_sched = None
        self._step_idx     = 0
        self._year_target_years = years
        if self._year_exact_weeks:               # 정확한 날짜 모드에서 바꿔 옴 — 그쪽의 중단된 진행은 이어받지 않는다
            self._year_exact_weeks = 0
            self._year_paused      = False
            self._year_pattern     = None
            self._year_weeks_done  = 0
            self._year_weeks_total = 0
        label = f"🗓 {years}년"
        self.btn_mode.setText(label)
        if self._year_paused and self._year_weeks_total:
            self.adv_btn.setText(
                f"▶▶  {years}년 넘기기 이어하기 ({self._year_weeks_done}/{self._year_weeks_total}주)")
            show_toast(self, f"🗓 {years}년 넘기기 이어서 진행합니다 "
                             f"({self._year_weeks_done}/{self._year_weeks_total}주 완료)",
                       "#664400", 2200)
        else:
            self.adv_btn.setText(f"▶▶  {years}년 넘기기 (지금 일정 반복)")
            show_toast(self, f"🗓 {years}년 넘기기 모드  —  지금 짜둔 일정이 {years}년 동안 반복됩니다",
                       "#664400", 2200)
        self.refresh()

    # ── 진행 ─────────────────────────────────────

    def _toggle_popup_timers(self, pause: bool):
        """[스레드 안전] schedule_window/standings_window의 5초 자동갱신,
        world_browser_window의 검색 디바운스 등 QTimer는 메인 스레드에서
        돈다 — main_win.setEnabled(False)로는 안 막힌다(그건 사용자 입력만
        차단). 워커가 DB에 쓰는 동안 이 타이머들이 같은 커넥션으로 SELECT를
        던지면 진짜 동시 접근이 되므로, 워커 시작 전에 명시적으로 멈추고
        끝나면 되돌린다. 창이 이미 닫혀 C++ 객체가 삭제된 경우도 있어
        RuntimeError는 조용히 무시한다.
        [2026-07 버그 수정] world_browser_window(세계기록실)가 이 목록에
        빠져있었다 — 그 창은 비모달 QDialog라 main_win.setEnabled(False)로도
        안 막히는데, 검색창 디바운스 타이머(250ms)가 워커와 같은 풀 커넥션을
        건드려서 "not an error"/"no transaction is active" 류 크래시의
        실제 원인 중 하나였다(다른 타이머는 이미 다 막아뒀는데 이 창만 누락)."""
        if pause:
            self._drop_world_keep()          # 진행하면 보관해 둔 기록실 창은 옛 내용이 된다
        for win in (getattr(self, "_schedule_win", None), getattr(self, "_standings_win", None),
                    getattr(self, "_world_win", None)):
            if win is None:
                continue
            try:
                win.pause_refresh() if pause else win.resume_refresh()
            except RuntimeError:
                pass  # 창이 이미 닫혀 C++ 객체가 삭제된 경우
        # [2026-10 신설, 신민용 요청] 진행이 끝나 워커가 DB를 놓은 뒤 — 열린 세계축구기록실
        # 창들의 상단 인구(선수·감독 수)를 다시 센다.
        if not pause:
            try:
                from ui.world_browser_window import refresh_population_in_open_browsers
                refresh_population_in_open_browsers()
            except Exception:
                pass

    def _show_processing_overlay(self, text):
        target = self.main_win if self.main_win else self
        if self._proc_overlay is None or self._proc_overlay.parent() is not target:
            self._proc_overlay = _ProcessingOverlay(target)
        self._proc_overlay.show_message(text)

    def _hide_processing_overlay(self):
        if self._proc_overlay is not None:
            self._proc_overlay.hide()

    def _on_enter_advance(self):
        """[2026-11 신설] Enter 단축키 → 진행 버튼 클릭(버튼이 보이고 눌릴 수 있을 때만)."""
        btn = getattr(self, "adv_btn", None)
        if btn is None or not btn.isVisible() or not btn.isEnabled():
            return
        from PyQt6.QtWidgets import QApplication
        if QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None:
            return
        btn.click()

    def _advance(self):
        if self._year_mode:
            self._advance_year_start()
            return
        from PyQt6.QtWidgets import QApplication
        from PyQt6.QtCore import Qt as _Qt
        # [UX] 진행 중 버튼 비활성화 + 로딩 커서 → 처리 완료 후 즉시 복원
        self.adv_btn.setEnabled(False)
        QApplication.setOverrideCursor(_Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        p  = get_player()
        st = get_state()
        if not p or not st:
            QApplication.restoreOverrideCursor()
            self.adv_btn.setEnabled(True)
            return

        # [복수국적] 대표팀 선택이 대기 중이면 그것부터 처리 (진행 차단)
        #   ※ 22세 1~4주차 강제확정은 '새해 진입 직후'에 띄운다(아래 advance_days 뒤).
        #     일정을 짜기 전에 먼저 국적을 정하도록 하기 위함.
        import intl_engine
        forced = intl_engine.get_forced_commit()
        if forced:
            self._show_forced_commit(forced)
            from PyQt6.QtWidgets import QApplication
            QApplication.restoreOverrideCursor()
            self.adv_btn.setEnabled(True)
            return
        pend = intl_engine.get_pending_choice()
        if pend:
            # [2026-08 신설, 2026-09 확장] 국대 발탁 자동거절 토글 또는
            # 국가대표 은퇴 상태면 팝업을 띄우지 않고 곧바로 자동 거절
            # 처리한 뒤 진행을 계속한다.
            if bool(p.get("auto_decline_callup", 0)) or bool(p.get("nat_retired", 0)):
                self._auto_decline_all_pending(intl_engine)
                show_toast(self, "🌍 국가대표 발탁을 자동으로 거절했습니다", "#666666", 1800)
            else:
                show_toast(self, "⚠  먼저 대표팀을 선택해야 합니다!", "#cc6600", 1600)
                self._show_nat_choice(pend)
                from PyQt6.QtWidgets import QApplication
                QApplication.restoreOverrideCursor()
                self.adv_btn.setEnabled(True)
                return

        week = st["current_week"]
        from constants import DAYS_PER_WEEK
        day  = st.get("current_day") or ((week - 1) * DAYS_PER_WEEK + 1)
        from constants import SEASON_PHASES
        from game_engine import my_join_window_min_age as _eff_mja   # [2026-11-19 MY_AGE16_RULES]
        _min_join_age = _eff_mja(p)
        _ps_s, _ps_e = SEASON_PHASES["preseason1"]

        # [2026-08 변경, 신민용 요청: "팀 없을 때는 진행 못 하는데 이때도
        # 진행할 수 있게 해줘"] 예전엔 여기서 17살 이상+팀 없음+프리시즌
        # (1~3주)이면 진행 자체를 강제로 막았다 — "1년 넘기기" 기능을 만들며
        # 팀 없이도 시간을 보낼 수 있게 하는 방향으로 정책이 바뀌었으므로,
        # 1주씩/하루씩 모드에서도 똑같이 막을 이유가 없다. 완전히 막는 대신
        # 입단을 잊지 않도록 알림만 띄우고 그대로 진행시킨다(버튼/오퍼는
        # 여전히 정상적으로 뜬다).
        from game_engine import preseason_offer_open as _pre_open_r   # [2026-11-01 신민용 승인 — 프리시즌 오퍼 1주차 제한]
        if (p["age"] >= _min_join_age and not p.get("current_team_id") and not p.get("vy_team_id")
                and not int(p.get("pro_retired") or 0)          # [2026-12-20] 프로 은퇴 뒤엔 입단 안내 없음
                and _pre_open_r(week) and not getattr(self, "_skip_join_lock", False)
                and self._join_reminder_shown_week != week):
            self._join_reminder_shown_week = week
            show_toast(self, "💡 아직 팀이 없습니다 — 입단하지 않고 계속 진행합니다", "#664400", 1800)

        # ── 진행할 일정 결정 ──
        # 1주씩 모드: 현재 콤보 7개(하루하루)로 일정 만들어 한 번에 진행.
        # 하루씩 모드: 묶음 시작 시 7일 일정을 확정·고정하고,
        #            누를 때마다 그 중 하루만 진행. 7일 다 지나면 자동 1주 복귀.
        def _build_week_sched():
            sched = []
            for i in range(DAY_BUNDLE_SIZE):
                cb    = self.week_combos[i]
                d     = day + i
                sel   = cb.currentText()
                ttype = TRAIN_MAP_KO.get(sel, "중강도")
                mi = self._get_match_for_day(d, p, st=st)
                # [2026-07 안전장치] "미정"(get_my_pending_stage) placeholder는
                # 화면 표시 전용이다 — 실제 상대/스탯이 없는데 이걸 "경기"로
                # 스케줄에 넣으면 advance_days의 매치 시뮬 경로가 받는 mi에
                # opp 등 필수 필드가 없어 오작동/크래시할 수 있다. 진짜 대진이
                # 잡히기 전까지는 평범한 훈련일로 취급한다.
                if mi and mi.get("pending"):
                    mi = None
                if mi:
                    sched.append((d, "경기", mi))
                else:
                    # [2026-09 변경, 신민용 요청: "대회 전 휴식을 경기 다음날
                    # 강제 휴식으로 바꿔줘"] 예전엔 경기 하루 "전"에 강제
                    # 휴식이었다(이동/컨디션 관리 목적) — 이제는 경기 하루
                    # "후"에 강제 휴식으로 바뀐다(경기를 뛴 다음날 회복
                    # 목적, 이틀 연속 경기 방지라는 원래 취지는 동일). 오늘
                    # 바로 전날(d-1)에 경기가 있었으면 오늘 훈련 선택을
                    # 덮어쓴다.
                    # [2026-09 버그수정, 신민용 리포트: "리그 마지막날
                    # 경기 후 다음주 첫날에 경기 다음날 휴식이 안 뜬다"]
                    # i=0(이 묶음의 첫날)이면 d-1은 지난주 마지막 날이라
                    # 이미 끝난 경기다 — include_played=True로 조회해야
                    # home_score=-1 제약에 안 걸리고 찾아진다.
                    prev_mi = self._get_match_for_day(d - 1, p, st=st, include_played=True)
                    if prev_mi and prev_mi.get("pending"):
                        prev_mi = None
                    if prev_mi:
                        ttype = "휴식"
                    elif _mil_duty(d, p):
                        ttype = _mil_duty(d, p)   # [2026-10] 복무 중 고정 일정
                    # 강점/약점훈련은 엔진이 스탯을 자동 선별하므로 detail 불필요.
                    sched.append((d, ttype, None))
            return _ym_sanitize(sched, p)      # [MYG] 유스 경기 규칙

        if not self._step_mode:
            # 1주(7일) 한 번에
            schedule = _build_week_sched()
        else:
            # 하루씩: 묶음 시작이면 7일 일정 확정·고정.
            #   _step_idx 가 0이 아니어도 _locked_sched 가 비어 있으면 새로 만든다.
            #   그리고 묶음의 시작일(day - _step_idx)부터 만들어야 인덱스가 맞음.
            if self._locked_sched is None:
                bundle_start = day - self._step_idx
                sched = []
                for i in range(DAY_BUNDLE_SIZE):
                    cb    = self.week_combos[i]
                    d     = bundle_start + i
                    sel   = cb.currentText()
                    ttype = TRAIN_MAP_KO.get(sel, "중강도")
                    mi = self._get_match_for_day(d, p, st=st)
                    if mi and mi.get("pending"):
                        mi = None
                    if mi:
                        sched.append((d, "경기", mi))
                    else:
                        # [2026-09 변경] 경기 다음날 휴식 강제로 변경 — 위
                        # _build_week_sched 주석 참고. [2026-09 버그수정]
                        # 마찬가지로 include_played=True로 지난주 마지막
                        # 날(이미 끝난 경기)도 찾는다.
                        prev_mi = self._get_match_for_day(d - 1, p, st=st, include_played=True)
                        if prev_mi and prev_mi.get("pending"):
                            prev_mi = None
                        if prev_mi:
                            ttype = "휴식"
                        elif _mil_duty(d, p):
                            ttype = _mil_duty(d, p)   # [2026-10] 복무 중 고정 일정
                        sched.append((d, ttype, None))
                self._locked_sched = _ym_sanitize(sched, p)      # [MYG] 유스 경기 규칙
            # 인덱스 안전 클램프 (혹시라도 범위를 벗어나면 마지막 날로)
            idx = max(0, min(self._step_idx, len(self._locked_sched) - 1))
            schedule = [self._locked_sched[idx]]

        # ── 여기까지는 UI/검증 로직이라 가볍다. 무거운 처리(advance_days,
        #    특히 52→1주 시즌전환의 AI 생애주기 계산)만 백그라운드로 뺀다. ──
        # [스레드 안전] 워커가 도는 동안 메인 윈도우 전체를 비활성화해서, 다른
        #   버튼(오퍼/입단/세계기록실 등)이 같은 DB 커넥션을 동시에 건드리는
        #   걸 막는다. SQLite 커넥션은 여러 스레드가 '동시에' 쓰면 안전하지
        #   않으므로, 처리 중엔 오직 워커 스레드만 DB에 접근하도록 보장해야 한다.
        if self.main_win:
            self.main_win.setEnabled(False)
        self._toggle_popup_timers(pause=True)

        # [UX] 처리 중 화면 전체가 그냥 멈춘 것처럼 보이던 문제 수정 —
        #   WaitCursor만으론 신호가 약해서(마우스 안 움직이면 못 봄) 오버레이로
        #   명시적으로 "지금 뭘 처리 중인지" 보여준다. 52주차 마지막 날(시즌
        #   전환이 걸리는 그 날)이면 별도 문구로 왜 좀 더 걸리는지 알려준다.
        from constants import DAYS_PER_WEEK, day_to_week
        _last_day = schedule[-1][0]
        _is_season_transition = (
            _last_day % DAYS_PER_WEEK == 0 and day_to_week(_last_day) == 52)
        # [2026-12-23] 1주(7일)·하루 진행 — 오래 걸릴 주와 시즌 전환은 시간에 맞춘 바로. 하루 진행은 한 주를 다 돈 것이 아니라 기록하지 않는다.
        _pt_whole = len(schedule) == DAYS_PER_WEEK
        if self._pt_begin(week, st["current_year"], 1, p) and (_is_season_transition or (
                _pt_whole and self._pt_meter.total >= _PT_MIN_BAR)):
            self._pt_keep = _pt_whole
            self._pt_season = 0 if _is_season_transition else None
            self._show_processing_overlay("⏳ 진행 중...")
            self._proc_overlay.show_timed("⏳ 시즌 전환 처리 중..." if _is_season_transition else "⏳ 진행 중...", self._pt_meter)
        elif _is_season_transition:
            self._show_processing_overlay(
                "⏳ 시즌 전환 처리 중...\n(전세계 이적시장 · 신인 영입 · 승강제 반영)")
            # [2026-08 신설, 신민용 요청] 정적 문구만으론 얼마나 남았는지
            # 알 수 없다는 지적 — run_ai_offseason의 4단계 진행을 그대로
            # 진행률 바로 보여준다(0/4에서 시작, stage_progress로 갱신).
            self._proc_overlay.show_progress(
                "⏳ 시즌 전환 처리 중...", 0, 4, unit="단계")
        else:
            self._pt_keep = _pt_whole
            self._show_processing_overlay("⏳ 진행 중...")

        self._advance_worker = _AdvanceWorker(schedule, self)
        # [2026-09] 예전엔 시즌 전환일 때만 진행률을 받았다. 이제는 평범한
        # 주 진행에도 경기 시뮬(약 7초)이 들어가므로 항상 연결한다.
        self._advance_worker.stage_progress.connect(self._on_advance_stage_progress)
        self._advance_worker.finished_ok.connect(
            lambda: self._on_advance_finished())
        self._advance_worker.failed.connect(self._on_advance_failed)
        # [2026-07 버그수정, 신민용 리포트: "QThread: Destroyed while thread
        # still running" 콘솔 경고 + 진행 스피너가 안 사라지고 멈춤]
        # 원인: _on_advance_finished 안에서 시즌전환 직후 국적 강제확정 체크
        # 시 self.main_win.refresh_all() + QApplication.processEvents()를
        # 수동 호출하는데, 이 재진입성 이벤트 처리 도중 self._advance_worker
        # 파이썬 참조가 아직 완전히 안 끝난(Qt 내부적으로 isRunning()이 아직
        # True인) 스레드 객체를 가리키는 채로 재사용되면서, 파이썬 GC가
        # 이 객체를 너무 일찍 정리해버릴 수 있었다. Qt의 자체 스레드 수명
        # 관리(finished 시그널→deleteLater)에 맡기면, 파이썬 쪽 참조 타이밍과
        # 무관하게 Qt가 안전한 시점에 알아서 정리해준다.
        self._advance_worker.finished.connect(self._advance_worker.deleteLater)
        self._advance_worker.start()

    def _on_advance_stage_progress(self, done, total, label):
        """[2026-08 신설] run_ai_offseason의 4단계 진행을 오버레이 진행률
        바에 반영. 워커 스레드가 emit한 신호를 메인 스레드에서 받아
        처리하므로 위젯 접근이 안전하다(Qt의 자동 큐 연결)."""
        if self._pt_meter is not None and self._pt_season is not None and self._proc_overlay is not None:
            _pt_call(self._pt_meter, "step", self._pt_season + int(done) + 1)
            if self._year_active:
                self._proc_overlay.set_note(self._proc_overlay._label.text(),
                                            f"{self._year_weeks_done} / {self._year_weeks_total}주 (시즌 전환)")
            else:
                self._proc_overlay.set_note(f"⏳ {label}...", "")
            return
        if self._year_active:
            return
        if self._proc_overlay is not None:
            self._proc_overlay.show_progress(
                f"⏳ {label}...", done, total, unit="단계")

    # ── 연도 전환이 끊겼을 때 알림 ──
    def _show_offseason_error(self, err):
        """err = game_engine.pop_offseason_error(). 저장하지 않고 끄면 돌아갈 시점(디스크에 있는 세이브)을 함께 보여준다."""
        import os
        import sqlite3
        import database
        from pathlib import Path
        back = None
        try:
            database.wait_for_pending_flush(timeout=60)          # 진행 중이던 자동저장이 있으면 끝난 뒤의 파일을 본다
            conn = sqlite3.connect(Path(database.DB_PATH).resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
            try:
                back = conn.execute("SELECT current_year, current_week FROM season_state WHERE id=1").fetchone()
            finally:
                conn.close()
        except Exception as e:
            print(f"[연도 전환 오류 안내] 저장된 시점을 읽지 못함: {e!r}")
        can_quit = bool(database.USE_MEMORY_DB and back and back[0] <= err["year"])
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle("연도 전환 오류")
        box.setText(f"{err['year']}년 연도 전환이 중간에 끊겼습니다.\n\n{err['msg']}")
        info = ("이적·보충·감독 교체·OVR 기록 가운데 뒤쪽 처리가 빠졌을 수 있습니다. 이 상태는 아직 저장하지 않았습니다.\n\n")
        if can_quit:
            info += (f"· 저장하지 않고 끄기: 다음에 켜면 {back[0]}년 {back[1]}주차부터 다시 진행합니다. "
                     "오류를 고친 뒤 이어 하려면 이쪽을 고르세요.\n"
                     "· 그대로 계속: 빠진 처리는 되돌릴 수 없습니다.\n\n")
        info += "어디서 난 오류인지는 DB 폴더의 live_sim.log에 적혀 있습니다."
        box.setInformativeText(info)
        quit_btn = box.addButton("저장하지 않고 끄기", QMessageBox.ButtonRole.DestructiveRole) if can_quit else None
        keep_btn = box.addButton("그대로 계속" if can_quit else "확인", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(keep_btn)
        box.setEscapeButton(keep_btn)
        box.exec()
        if quit_btn is not None and box.clickedButton() is quit_btn:
            # 보통 종료는 지금 상태를 저장하므로 여기서 바로 끝낸다. 기록 DB에 먼저 적힌 다음 해 기록은 다시 켤 때 정리된다
            # (database._repair_future_hist_data — 비정상 종료 때와 같은 길).
            try:
                database.history_drain()
            except Exception as e:
                print(f"[연도 전환 오류 안내] 기록 저장 대기 실패: {e!r}")
            database._history_log(f"[끄기] 연도 전환 오류로 저장하지 않고 끔 — 세이브는 {back[0]}년 {back[1]}주차")
            os._exit(0)

    # ── 진행 바 시간 예측(ui/progress_time — 화면 전용) ──
    def _pt_begin(self, week, year, n, p):
        """week주차부터 n주의 예측을 시작한다. 쓸 수 없으면 False(예전 방식 바)."""
        self._pt_meter, self._pt_at, self._pt_season, self._pt_keep = None, [], None, True
        if _PT is None:
            return False
        try:
            steps, self._pt_at = _PT.week_steps(int(week), int(year), int(n))
            self._pt_meter = _PT.start("team" if (p or {}).get("current_team_id") else "solo", steps)
        except Exception as e:
            print(f"[진행 바] 시간 예측 없이 진행합니다: {e!r}")
        return self._pt_meter is not None

    def _pt_end(self, ok):
        """진행이 끝났다 — 정상 완료일 때만 걸린 시간을 기록한다."""
        m, self._pt_meter, self._pt_season = self._pt_meter, None, None
        _pt_call(m, "finish" if ok and self._pt_keep else "abort")

    def _on_advance_finished(self):
        from game_engine import pop_offseason_error
        _terr = pop_offseason_error()
        self._pt_end(_terr is None)
        from PyQt6.QtWidgets import QApplication
        QApplication.restoreOverrideCursor()
        self._hide_processing_overlay()
        self.adv_btn.setEnabled(True)
        if self.main_win:
            self.main_win.setEnabled(True)
        self._toggle_popup_timers(pause=False)
        if _terr:
            self._show_offseason_error(_terr)

        # ── 묶음 진행 상태 갱신 ──
        if self._step_mode:
            self._step_idx += 1
            if self._step_idx >= DAY_BUNDLE_SIZE:
                # 1주(7일) 묶음 완료 → 잠금 해제, 다음 1주 묶음으로
                self._step_idx     = 0
                self._locked_sched = None

        # 묶음(7일=1주)이 완전히 끝났는가? (1주 모드는 항상 True)
        bundle_done = (not self._step_mode) or (self._step_idx == 0)

        # 진행으로 바뀐 묶음 위치/고정 일정을 세이브에 반영.
        #   (advance_days 가 current_week 등을 이미 갱신한 뒤이므로 충돌 없음)
        self._save_ui_state()

        # 입단 플래그는 묶음 완료 시에만 초기화
        if bundle_done:
            self._join_used = False

        p2 = get_player(); st2 = get_state()
        new_week = st2["current_week"]
        from game_engine import my_join_window_min_age as _eff_mja4   # [2026-11-19 MY_AGE16_RULES]

        # 구간 경계 진입 시 자동 오퍼 플래그 리셋
        from constants import OFFER_ZONES

        def _which_zone(w):
            for s, e in OFFER_ZONES:
                if s <= w <= e:
                    return (s, e)
            return None

        in_zone  = _which_zone(new_week)
        # [2026-12-25 버그수정, 신민용 리포트: "25주차 오퍼를 닫았는데 26·27주차에 똑같은 게 또 온다"] 직전 주와 비교한다. 예전엔 한 번에
        # 4주씩 진행하던 때의 값(new_week - 4)이 남아 있어, 1주 진행에서는 26주·46~48주도 "새 구간"으로 보고 같은 오퍼 창을 매주 다시 띄웠다.
        prev_week = new_week - 1
        if prev_week < 1:
            prev_week += 52
        prev_zone = _which_zone(prev_week)
        if in_zone and in_zone != prev_zone:
            self._auto_offer_shown = False

        # 소속 없으면 입단 안내
        from constants import SEASON_PHASES as _SP4
        _pss, _pse = _SP4["preseason1"]
        from game_engine import preseason_offer_open as _pre_open4   # [2026-11-01 신민용 승인 — 프리시즌 오퍼 1주차 제한] 입단 안내도 1주차만
        if _pre_open4(new_week) and p2.get("age",0) >= _eff_mja4(p2) and not p2.get("current_team_id") \
                and not p2.get("vy_team_id") \
                and not int(p2.get("pro_retired") or 0):     # [2026-12-04 유스 흐름 A] 유스 소속은 입단 안내 대신 자동 오퍼 창 · [2026-12-20] 프로 은퇴 제외
            # 새 시즌 프리시즌 진입 → 작년 '전부 결렬→1년 훈련' 보류를 해제하고
            #   올해 다시 입단(오퍼)에 도전하게 한다.
            self._skip_join_lock = False
            self._join_used = False
            self.btn_join.setEnabled(True)
            show_toast(self, f"⭐ {st2['current_year']}년 새 시즌!  팀 입단 기간입니다", "#006622", 2000)

        # [복수국적] ★새해 진입 직후★ 22세 프리시즌(1~3주) 미고정이면 '일정 짜기 전에'
        #   국적부터 강제 확정. 52주에서 진행 버튼을 눌러 1주차로 막 넘어온 이 시점에
        #   띄워야 사용자가 프리시즌 훈련을 선택하기 전에 대표팀을 정한다.
        import intl_engine
        forced = intl_engine.get_forced_commit()
        if forced:
            # [타이밍] 1주차 화면 먼저 갱신 후 팝업 표시
            if self.main_win:
                self.main_win.refresh_all()
            self._show_forced_commit(forced)
            # [2026-08 재수정, 신민용 리포트+실측 로그 확인: "국가대표 관련
            # 창이 흰 빈 창으로 여러 개 떠서 도배된다"] 예전엔 여기 두
            # processEvents() 호출로 "밀린 페인트를 흘려보낸다"고 생각했는데,
            # 실측 [GHOST-DEBUG] 로그로 추적해보니 반대 효과였다 —
            # _show_forced_commit 내부의 _do_commit도 QTimer.singleShot(0,
            # ...)으로 후속 토스트/refresh_all()을 예약해두는데, 바로 아래
            # processEvents()가 이벤트 루프를 재진입하면서 그 큐에 쌓인
            # 콜백을 여기 안에서 중첩 실행해버렸다 — 모달이 모달 안에서
            # 처리되는 재진입 구조 자체가 흰 창 문제의 원인이었다(아래
            # _show_nat_choice 쪽과 동일 — 그쪽은 QTimer.singleShot으로
            # 재진입 없이 순서대로 처리하도록 고쳤다). 여기는 그 뒤에
            # 이어지는 추가 작업이 없으므로 그냥 processEvents() 호출
            # 자체를 없앤다 — _do_commit의 QTimer(0)이 알아서 다음 이벤트
            # 루프 틱에 정상 처리된다.
        # [복수국적] 두 나라 다 본선 진출 → 대표팀 선택 팝업 (선택 전까지 차출 보류)
        # [2026-08 버그수정, 신민용 리포트+실측 로그 확인: "국가 선택 확인
        # 누르면 흰 창이 우다다닥 뜬다"] 실제 [GHOST-DEBUG] 로그로 추적한
        # 결과 — _show_nat_choice(모달)가 열려있는 "동안" 사용자가 나라를
        # 고르면(_do_choice) 그 안에서 QTimer.singleShot(0, ...)으로 후속
        # 다이얼로그·refresh_all()을 "다음 이벤트 루프 틱"으로 예약해둔다.
        # 그런데 _show_nat_choice() 자체가 반환되자마자(같은 콜스택 안에서)
        # 이 함수(_on_advance_finished)가 계속 실행되어 맨 아래에서 또
        # refresh_all()을 동기 호출했다 — 그 refresh_all()의
        # processEvents()가 이벤트 루프를 재진입하면서, 방금 큐에 쌓여있던
        # QTimer 콜백(_after_close — 결과창을 새로 열고 refresh_all()을
        # 또 부름)을 그 안에서 중첩 실행해버렸다. 즉 "모달 하나 처리 중에
        # 또 다른 모달이 processEvents() 안에서 중첩으로 열리고 닫히는"
        # 재진입 구조가 실제 원인이었다(로그에서 바깥쪽 refresh_all()의
        # processEvents()가 2.9초짜리로 찍힌 게 그 증거 — 그 안에 결과창
        # 상호작용 전체와 안쪽 refresh_all() 전체가 통째로 물려 있었다).
        # 고침: 대표팀 선택 팝업이 실제로 떴으면(pend가 참), 이 함수의
        # 나머지(재계약/판매추진/오퍼 팝업, 마지막 refresh_all() 등)를
        # 곧바로 이어서 실행하지 않고 QTimer.singleShot(0, ...)으로
        # 한 틱 늦춘다 — 그러면 이미 큐에 쌓여있던 _after_close가 먼저
        # 정상적으로(재진입 없이) 처리되고, 그 다음에 이 함수의 나머지가
        # 이어진다. 대표팀 선택 팝업이 안 떴으면(pend 없음) 기존과 동일하게
        # 즉시 이어서 실행한다(동작 변화 없음).
        pend = intl_engine.get_pending_choice()
        if pend:
            # [2026-08 신설, 2026-09 확장] 국대 발탁 자동거절 토글 또는
            # 국가대표 은퇴 상태면 팝업을 띄우지 않고 자동으로 거절한 뒤
            # 그대로 이어서 진행한다.
            if bool(p2.get("auto_decline_callup", 0)) or bool(p2.get("nat_retired", 0)):
                self._auto_decline_all_pending(intl_engine)
                show_toast(self, "🌍 국가대표 발탁을 자동으로 거절했습니다", "#666666", 1800)
            else:
                self._show_nat_choice(pend)
                QTimer.singleShot(0, lambda: self._on_advance_finished_continue(
                    p2, st2, bundle_done, new_week, in_zone))
                return
        self._on_advance_finished_continue(p2, st2, bundle_done, new_week, in_zone)

    def _on_advance_finished_continue(self, p2, st2, bundle_done, new_week, in_zone):
        """[2026-08 신설] _on_advance_finished의 나머지 절반 — 대표팀 선택
        팝업이 떴을 때만 QTimer로 한 틱 늦춰서 부르고, 안 떴으면 바로 이어서
        부른다(위 _on_advance_finished 끝부분 주석 참고). 원래 한 함수였던
        걸 재진입 방지를 위해 쪼갠 것뿐, 로직 자체는 그대로다."""
        from PyQt6.QtWidgets import QApplication

        # 재계약 팝업은 '새 시즌 진입 직후 즉시' 떠야 한다.
        #   오퍼 플래그(_contract_renew_offer)는 연말(52주) 처리에서 세팅되므로,
        #   1주차로 막 넘어온 이 시점에 이미 존재한다. bundle_done(1주 묶음 완료)을
        #   기다리면 '프리시즌 진행을 누른 뒤에야' 떠서 타이밍이 어긋난다.
        #   다이얼로그에서 수락/거절 시 플래그가 0으로 리셋되므로 반복 노출도 없다.
        if p2.get("_contract_renew_offer", 0) > 0:
            self._show_renew_dialog(p2)

        # [2026-08 신설, 3단계] 판매추진 제안 팝업 — 재계약 팝업과 마찬가지로
        # 새 주차 진입 직후 뜬다(오퍼 팝업과 달리 bundle_done을 기다리지
        # 않음 — 재계약과 동일한 우선순위).
        if p2.get("sale_push_proposal_json"):
            self._show_sale_push_proposal(p2)

        # [2026-10 신설] 임대처 완전 영입 제안 — 판매추진 팝업과 같은 시점.
        if p2.get("loan_buy_proposal_json"):
            self._show_loan_buy_proposal(p2)

        # [2026-10 신설] 구단 임대 추진 제안 — 같은 시점, 제안마다 한 번만 자동으로 띄운다
        # ("나중에 결정"을 고르면 임대 버튼으로 다시 열 수 있다).
        if p2.get("club_loan_proposal_json"):
            self._show_club_loan_proposal(p2)

        # 자동 오퍼 팝업은 1주 묶음이 완료됐을 때만
        # (1주씩 본다고 매주 오퍼가 뜨지 않음)
        if bundle_done:
            if p2.get("current_team_id") and in_zone:
                self._show_auto_offer(new_week)
            elif p2.get("vy_team_id") and in_zone:
                # [2026-12-04 신민용 확정 — 유스 흐름 A] 가상 유스 소속 선수의 자동 오퍼 창(프리시즌 1주차만).
                self._show_youth_offer(new_week)
            elif p2.get("current_team_id"):
                # [2026-10] 오퍼 구간 밖이어도(설정이 바뀌어 1·52주가 구간 밖이 되는 경우 포함) 입대 카드는 뜬다.
                self._show_military_only()

        # [2026-08 최적화, 신민용 리포트: "하루씩 진행이 1주씩보다 더 렉걸린다"]
        #   예전엔 여기서 무조건 refresh_all()을 불렀다 — 1주씩 모드는 버튼
        #   1클릭=1주 진행이라 딱 1번만 무거운 갱신(일정 창/순위표 창 재계산)이
        #   발생하는데, 하루씩 모드는 같은 1주를 진행해도 버튼을 7번 나눠 눌러
        #   그 무거운 갱신을 7번 반복하고 있었다([PERF-STAND] 로그 기준 순위표
        #   창이 열려있으면 회당 0.1~0.5s+). 실제 시뮬레이션(advance_days)
        #   비용은 동일한데 이 화면 갱신 오버헤드만 7배로 쌓였던 것.
        #   묶음(7일=1주) 도중(bundle_done=False)엔 날짜/선수패널/로그만
        #   갱신하는 refresh_light()로 충분하고, 묶음이 실제로 끝난 날에만
        #   기존처럼 refresh_all()(일정 창·순위표 창까지 포함)을 부른다 —
        #   1주씩 모드는 항상 bundle_done=True라 동작이 기존과 완전히 동일.
        if self.main_win:
            if bundle_done:
                self.main_win.refresh_all()
            else:
                self.main_win.refresh_light()

    def _on_advance_failed(self, msg):
        self._pt_end(False)
        from PyQt6.QtWidgets import QApplication
        QApplication.restoreOverrideCursor()
        self._hide_processing_overlay()
        self.adv_btn.setEnabled(True)
        if self.main_win:
            self.main_win.setEnabled(True)
        self._toggle_popup_timers(pause=False)
        QMessageBox.critical(self, "진행 중 오류",
                              f"시즌/주차 진행 중 오류가 발생했습니다:\n{msg}")

    # ── 1년 넘기기 ─────────────────────────────────
    # [2026-08 신설, 신민용 요청: "팀 없을 때는 1주씩 진행 못 하는데, 이때
    # 1주 일정을 정해두고 1년(52주) 자동 반복하는 버튼을 만들어줘"]
    #
    # 설계:
    #   - 팀이 없을 때만 켤 수 있다(_set_mode_year에서 이미 막지만, 실제
    #     시작 시점에도 한 번 더 확인한다 — 메뉴를 연 뒤 팀이 생겼을 수도
    #     있으므로).
    #   - 팀 입단 신청은 원래처럼 "1주차 일정 정하는 창"(=지금 이 화면,
    #     프리시즌 진입 시점)에서만 가능하고, 그 주가 지나면(=1년 넘기기를
    #     시작하면) 내년 1주가 될 때까지 입단 강제/자동 오퍼가 뜨지 않는다
    #     — 기존에 "모든 오퍼 결렬 시 1년 훈련" 케이스에 쓰던 _skip_join_lock
    #     플래그를 그대로 재사용한다(이 플래그는 이미 다음 시즌 프리시즌
    #     진입 시 자동으로 풀리도록 구현돼 있다).
    #   - 52주 전체를 advance_days() 한 번에 통째로 던지면 그동안 화면이
    #     그냥 멈춘 것처럼 보인다(체감 렉) — 대신 1주(7일)씩 나눠 기존
    #     _AdvanceWorker를 52번 이어서 돌리고, 매 주가 끝날 때마다
    #     진행률 바를 갱신한다. DB 접근은 항상 워커 스레드 하나만 하도록
    #     보장되는 기존 스레드 안전 규칙을 그대로 유지한다(워커가 끝나야
    #     다음 워커를 시작 — 동시에 두 개를 돌리지 않는다).
    #   - [2026-08 변경, 신민용 요청] 대표팀 발탁(call-up) 선택은 더 이상
    #     루프를 멈추지 않는다 — 1년 넘기기 동안은 전부 자동 거절하고
    #     계속 진행한다(headless_runner.py의 자동 테스트 루프와 동일한
    #     방식). 단, 복수국적 22세 영구 국적 확정(get_forced_commit)은
    #     되돌릴 수 없는 정체성 선택이라 자동으로 대신 고를 수 없으므로
    #     여전히 루프를 멈추고 사용자에게 맡긴다 — 처리 후 진행 버튼을
    #     다시 누르면 남은 주부터 이어갈 수 있다(처음부터 다시 시작 아님).

    def _auto_decline_all_pending(self, intl_engine):
        """[2026-08 신설] 대기 중인 대표팀 발탁 선택(get_pending_choice)이
        있으면 전부 자동 거절한다. headless_runner.py가 무인 테스트를 돌릴
        때 쓰는 것과 완전히 동일한 방식(intl_engine.decline_national_team)
        이라, 커리어 기록에도 정상적으로 '발탁 거절'로 남는다(트로피 로그
        중복 방지 로직까지 그대로 재사용됨 — decline_national_team 참고).
        같은 해에 선택 대기가 여러 건 겹쳐 있을 수 있어 while로 다 빌 때까지
        반복한다(한 번에 최대 3개까지만 반환되는 get_pending_choice 특성상)."""
        for _ in range(10):   # 안전 상한 — 정상적으로는 1~2회면 끝남
            pend = intl_engine.get_pending_choice()
            if not pend:
                break
            for opt in pend.get("options", []):
                intl_engine.decline_national_team(opt["tournament_id"])

    def _auto_commit_forced_nationality(self, intl_engine):
        """[2026-08 신설, 신민용 요청: "10년처럼 길게 돌릴 때 국적 확정
        창 때문에 멈추면 안 된다 — 오면 자동으로 뛰겠습니다 하고 넘어가야
        한다"] 22세 복수국적 영구 확정(get_forced_commit)이 뜨면, 예전
        처럼 팝업을 띄우고 루프를 멈추는 대신 첫 번째 보유 국적(원 국적,
        p['nationality'])으로 자동 확정하고 계속 진행한다 — 대표팀 발탁을
        자동 거절하는 _auto_decline_all_pending과 같은 원칙(1년/N년
        넘기기는 '사람이 지켜보지 않아도 끝까지 굴러가는' 모드여야 한다).
        되돌릴 수 없는 선택이라는 점은 그대로지만, 인터랙티브 팝업으로
        긴 자동진행을 막는 것보다는 원 국적으로 자동 확정하는 쪽이 이
        모드의 취지에 맞다고 판단해 변경. forced가 있었으면 True를
        반환(호출부에서 토스트 등 후속 처리에 쓸 수 있도록)."""
        forced = intl_engine.get_forced_commit()
        if not forced:
            return False
        opts = forced.get("options") or []
        if opts:
            intl_engine.commit_nationality(opts[0]["nat"])
        return True

    def _build_pattern_week_sched(self, day, p, st, pattern):
        """_build_week_sched와 동일한 규칙(경기 있는 날은 자동으로 "경기",
        경기 다음날은 강제 휴식)으로 7일 일정을 만들되, 콤보박스를 실시간
        으로 읽는 대신 고정된 pattern(7개 문자열)을 반복 소스로 쓴다 —
        1년 넘기기 동안 매주 똑같은 패턴을 재사용하기 위함."""
        sched = []
        for i in range(DAY_BUNDLE_SIZE):
            d     = day + i
            sel   = pattern[i % len(pattern)] if pattern else "휴식"
            ttype = TRAIN_MAP_KO.get(sel, "중강도")
            mi = self._get_match_for_day(d, p, st=st)
            if mi and mi.get("pending"):
                mi = None
            if mi:
                sched.append((d, "경기", mi))
            else:
                # [2026-09 변경] 경기 다음날 휴식 강제로 변경 — _build_week_sched 주석 참고.
                # [2026-09 버그수정] include_played=True로 지난주 마지막
                # 날(이미 끝난 경기)도 찾는다 — _build_week_sched 주석 참고.
                prev_mi = self._get_match_for_day(d - 1, p, st=st, include_played=True)
                if prev_mi and prev_mi.get("pending"):
                    prev_mi = None
                if prev_mi:
                    ttype = "휴식"
                elif _mil_duty(d, p):
                    ttype = _mil_duty(d, p)   # [2026-10] 복무 중 고정 일정
                sched.append((d, ttype, None))
        return _ym_sanitize(sched, p)      # [MYG] 유스 경기 규칙(1년 넘기기 패턴에도 동일)

    def _advance_year_start(self):
        from PyQt6.QtWidgets import QApplication
        p  = get_player()
        st = get_state()
        if not p or not st:
            return
        if p.get("current_team_id"):
            # 메뉴를 연 뒤~진행 버튼을 누른 사이 팀이 생긴 경우(입단 등) —
            # 1년 넘기기를 취소하고 평소 1주씩 모드로 되돌린다.
            self._finalize_year_mode(refresh=False)
            self._step_mode    = False
            self._locked_sched = None
            self._step_idx     = 0
            self._save_ui_state()
            show_toast(self, "⚠  팀이 생겨 1년 넘기기를 취소했습니다", "#cc6600", 1800)
            return

        # [2026-08 변경, 신민용 요청: "10년처럼 길게 돌릴 때 국적 확정
        # 창 때문에 멈추면 안 된다"] 예전엔 여기서 멈추고 팝업을 띄웠다 —
        # 이제는 _auto_commit_forced_nationality가 원 국적으로 자동
        # 확정하고 계속 진행한다(재개든 새 시작이든 매번 다시 확인 —
        # 그 사이 새로 떴을 수 있음).
        import intl_engine
        self._auto_commit_forced_nationality(intl_engine)

        # [2026-08 변경, 신민용 요청: "1년 돌리면 대표팀 발탁도 다 자동으로
        # 거부"] 예전엔 여기서 대기 중인 발탁 선택(get_pending_choice)이
        # 있으면 멈추고 선택창을 띄웠다 — 이제는 1년 넘기기 동안엔 국가대표
        # 발탁 자체를 전부 자동 거절하고 계속 진행한다. headless_runner.py의
        # 자동 테스트 루프와 동일한 방식(decline_national_team)을 써서,
        # 커리어 기록에도 정상적으로 "발탁 거절"로 남는다.
        self._auto_decline_all_pending(intl_engine)

        if self._year_paused and self._year_weeks_total:
            # ── 재개: 남아있던 패턴/진행률을 그대로 이어서 쓴다 ──
            self._year_paused = False
        else:
            # ── 새 시작: 지금 화면에 짜여 있는 7일 패턴을 반복 소스로 고정 ──
            try:
                self._year_pattern = [cb.currentText() for cb in self.week_combos]
            except Exception:
                self._year_pattern = list(TRAIN_DEFAULTS)
            # [2026-08 신설] 1년 고정 대신 사용자가 고른 연도 수(N)만큼
            # 52주씩 반복 — 메뉴에서 "1년 넘기기"를 골랐으면 N=1(기존과
            # 동일 동작), "원하는 연도 입력"을 골랐으면 그 값.
            # [2026-12-25] '정확한 날짜'로 골랐으면 그 주 수 그대로.
            self._year_weeks_total = self._year_exact_weeks or 52 * max(1, getattr(self, "_year_target_years", 1) or 1)
            self._year_weeks_done  = 0

        # 올해 남은 기간 동안 입단 강제/자동 오퍼를 막는다 — "모든 오퍼
        # 결렬 시 1년 훈련"과 동일한 플래그라, 다음 시즌 프리시즌 진입
        # 시 자동으로 풀린다(_on_year_step_finished 참고).
        self._skip_join_lock = True
        self._join_used = True
        self.btn_join.setEnabled(False)

        self._year_active = True

        self.adv_btn.setEnabled(False)
        self.btn_mode.setEnabled(False)
        if self.main_win:
            self.main_win.setEnabled(False)
        self._toggle_popup_timers(pause=True)

        target = self.main_win if self.main_win else self
        if self._proc_overlay is None or self._proc_overlay.parent() is not target:
            self._proc_overlay = _ProcessingOverlay(target)
        _st_pt, _pl_pt = get_state() or {}, get_player()
        if self._pt_begin(_st_pt.get("current_week") or 1, _st_pt.get("current_year") or 0,
                          self._year_weeks_total - self._year_weeks_done, _pl_pt):
            self._pt_first = self._year_weeks_done          # 이어하기면 0이 아니다
            self._proc_overlay.show_timed(f"🗓 {self._year_span_label()} 진행 중...", self._pt_meter,
                                          f"{self._year_weeks_done} / {self._year_weeks_total}주")
        else:
            self._proc_overlay.show_progress(f"🗓 {self._year_span_label()} 진행 중...", self._year_weeks_done, self._year_weeks_total)

        self._advance_year_step()

    def _advance_year_step(self):
        """1년 넘기기 중 한 주(7일)를 진행하는 워커를 시작한다. 이전 워커가
        끝난 뒤에만 다음 워커를 시작하므로(체이닝) 동시에 두 스레드가
        DB를 건드릴 일은 없다."""
        p  = get_player()
        st = get_state()
        if not p or not st:
            self._finalize_year_mode(refresh=True)
            return
        from constants import DAYS_PER_WEEK
        day = st.get("current_day") or ((st["current_week"] - 1) * DAYS_PER_WEEK + 1)
        schedule = self._build_pattern_week_sched(day, p, st, self._year_pattern)

        self._advance_worker = _AdvanceWorker(schedule, self)
        if self._pt_meter is not None and st["current_week"] == 52:      # 시즌 전환 — 단계 보고를 바에 반영
            self._pt_season = self._pt_at[self._year_weeks_done - self._pt_first]
            self._advance_worker.stage_progress.connect(self._on_advance_stage_progress)
        self._advance_worker.finished_ok.connect(self._on_year_step_finished)
        self._advance_worker.failed.connect(self._on_year_step_failed)
        self._advance_worker.finished.connect(self._advance_worker.deleteLater)
        self._advance_worker.start()

    def _on_year_step_finished(self):
        from PyQt6.QtWidgets import QApplication
        from game_engine import pop_offseason_error
        _terr = pop_offseason_error()          # 전환이 끊겼으면 여러 해를 넘기는 중이라도 멈추고 알린다
        self._year_weeks_done += 1
        # [2026-10] 1년 진행 중에도 주마다(워커가 끝난 직후 — DB를 아무도 안 쓰는 순간)
        # 세계축구기록실 상단 인구를 갱신한다 — 시즌 전환 직후 바로 바뀐 숫자가 보인다.
        try:
            from ui.world_browser_window import refresh_population_in_open_browsers
            refresh_population_in_open_browsers()
        except Exception:
            pass
        if self._pt_meter is not None:
            _pt_call(self._pt_meter, "step", self._pt_at[min(self._year_weeks_done - self._pt_first, len(self._pt_at) - 1)])
            if self._pt_season is not None:                  # 한 해가 정상으로 끝났다 — 여기까지 걸린 시간을 기록
                self._pt_season = None
                _pt_call(self._pt_meter, "commit")
            self._proc_overlay.set_note(self._proc_overlay._label.text(), f"{self._year_weeks_done} / {self._year_weeks_total}주")
        elif self._proc_overlay is not None:
            self._proc_overlay.show_progress(f"🗓 {self._year_span_label()} 진행 중...", self._year_weeks_done, self._year_weeks_total)

        # ── 중단 조건 확인 ──
        p2 = get_player()
        if not p2:
            self._finalize_year_mode(refresh=True)
            return
        if p2.get("current_team_id"):
            # 정상적으로는 _skip_join_lock 때문에 일어나지 않지만, 방어적으로.
            self._finalize_year_mode(refresh=True)
            if _terr:
                self._show_offseason_error(_terr)
            show_toast(self, "⚽ 팀에 입단해서 1년 넘기기를 마쳤습니다", "#006622", 2000)
            return

        # [2026-08 옛 버그수정 배경, 지금은 아래 두 분기 모두 자동확정으로
        # 바뀌어 직접적인 영향은 없어졌지만 순서는 그대로 유지] 52주 완료와
        # 22세 국적 강제확정이 같은 시점에 겹치는 경우가 있어(새해 1주차
        # 진입 직후), 완료 판정(weeks_done>=weeks_total)을 forced_commit
        # 처리보다 먼저 검사한다 — 이번 해는 정상적으로 딱 52×N주에서 완료
        # 처리하고, 국적 자동확정은 그 직후(완료 분기 안)에서 처리한다.
        import intl_engine
        self._auto_decline_all_pending(intl_engine)

        # 새 시즌 프리시즌으로 들어왔으면(정상적으로는 52주를 다 돌았을
        # 때 딱 여기 도달) 입단 잠금을 풀어준다 — 이 리셋을 안 하면 1년
        # 넘기기 후에도 입단 버튼이 계속 잠긴 채로 남는다
        # (_on_advance_finished의 동일 로직 참고).
        from constants import SEASON_PHASES as _SP_Y
        from game_engine import my_join_window_min_age as _eff_mja_y   # [2026-11-19 MY_AGE16_RULES]
        _min_join_age_y = _eff_mja_y(p2)
        _pss_y, _pse_y = _SP_Y["preseason1"]
        st2 = get_state()
        new_week = st2.get("current_week", 0) if st2 else 0
        from game_engine import preseason_offer_open as _pre_open_y   # [2026-11-01 신민용 승인 — 프리시즌 오퍼 1주차 제한]
        if (_pre_open_y(new_week) and p2.get("age", 0) >= _min_join_age_y
                and not p2.get("current_team_id") and not p2.get("vy_team_id")    # [2026-12-04 유스 흐름 A]
                and not int(p2.get("pro_retired") or 0)):                         # [2026-12-20] 프로 은퇴 제외
            self._skip_join_lock = False
            self._join_used = False
            self.btn_join.setEnabled(True)
            show_toast(self, f"⭐ {st2.get('current_year')}년 새 시즌!  팀 입단 기간입니다",
                       "#006622", 2000)

        if self._year_weeks_done >= self._year_weeks_total:
            # [2026-12-25] 정확한 날짜는 '그 시점에 도착'이 목적이라 끝나면 1주씩으로 돌아간다(한 번 더 눌러 또 넘어가지 않게).
            _exact = bool(self._year_exact_weeks)
            self._finalize_year_mode(refresh=True, revert_mode=_exact)
            if _terr:
                self._show_offseason_error(_terr)
            show_toast(self, f"🎯 {st2.get('current_year')}년 {new_week}주차 도착!" if _exact and st2
                       else "🗓 연도 넘기기 완료!", "#006622", 2000)
            # [2026-12-04 유스 흐름 A] 넘기기가 프리시즌 1주차에서 끝났고 유스 소속이면 그 주의 자동 오퍼 창을 띄운다.
            # [2026-12-11 버그수정, 신민용 리포트: "1년씩 돌리면 유스팀 1주차에 오퍼가 안 뜬다"] "이번 구간 자동 오퍼를 이미 띄움"
            # 표시(_auto_offer_shown)는 1주씩·하루씩 진행(_on_advance_finished)에서만 새 구간 진입 때 풀렸다 — 1년 넘기기는 이 표시를
            # 그대로 들고 52주를 지나, 작년 1주차에 유스 오퍼 창을 한 번 봤으면 올해 1주차 창이 "이미 띄움"으로 건너뛰어졌다(입대 카드만).
            # 1년 넘기기는 언제나 52주 단위라 끝난 주는 늘 새 구간 — 여기서 푼다. (정확한 날짜로 시즌 중간에 끝나도 유스 창은
            # 프리시즌 1주차가 아니면 _show_youth_offer가 스스로 안 띄운다.)
            self._auto_offer_shown = False
            self._show_youth_offer(new_week)
            # [2026-08 변경] 새해 국적 강제확정이 걸려 있어도 팝업으로
            # 멈추지 않고 원 국적으로 자동 확정한다(_auto_commit_forced_
            # nationality 참고) — 이미 완료 처리된 뒤라 별도 진행 흐름에
            # 영향은 없지만, 다음에 이 화면을 다시 열었을 때 팝업이 뜨는
            # 것 자체를 방지한다.
            self._auto_commit_forced_nationality(intl_engine)
            return

        if self._auto_commit_forced_nationality(intl_engine):
            show_toast(self, "🌍 만 22세 국적을 원 국적으로 자동 확정하고 계속 진행합니다",
                       "#1a4d8f", 2000)

        if _terr:                              # 고른 뒤 '이어하기' 버튼으로 남은 해를 계속할 수 있다
            self._pause_year_mode(refresh=True)
            self._show_offseason_error(_terr)
            return

        # 계속 다음 주로.
        QApplication.processEvents()
        self._advance_year_step()

    def _on_year_step_failed(self, msg):
        # [2026-08] 오류가 나도 그때까지의 진행률은 보존한다 — 원인을
        # 해결한 뒤(세이브 백업 등) 진행 버튼을 다시 누르면 실패했던 그
        # 주부터 다시 시도할 수 있다(완전히 처음으로 되돌리지 않는다).
        self._pause_year_mode(refresh=False)
        QMessageBox.critical(
            self, "진행 중 오류",
            f"{self._year_span_label()} 넘기기 진행 중 오류가 발생했습니다 "
            f"({self._year_weeks_done}/{self._year_weeks_total}주까지 완료):\n{msg}\n\n"
            "진행 버튼을 다시 누르면 이어서 시도합니다.")

    def _pause_year_mode(self, refresh: bool):
        """[2026-08 신설] 완료가 아니라 '일시 중단'만 한다 — _year_mode/
        _year_weeks_done/_year_pattern은 그대로 유지해서 나중에 진행
        버튼을 다시 누르면 _advance_year_start가 재개 경로를 타게 한다.
        UI만 평소대로(버튼 활성화, 오버레이 숨김) 되돌린다."""
        self._pt_end(False)
        from PyQt6.QtWidgets import QApplication
        QApplication.restoreOverrideCursor()
        if self._proc_overlay is not None:
            self._hide_processing_overlay()
        self._year_active = False
        self._year_paused = True
        self.adv_btn.setText(
            f"▶▶  {self._year_span_label()} 넘기기 이어하기 ({self._year_weeks_done}/{self._year_weeks_total}주)")
        self.adv_btn.setEnabled(True)
        self.btn_mode.setEnabled(True)
        if self.main_win:
            self.main_win.setEnabled(True)
        self._toggle_popup_timers(pause=False)
        if refresh and self.main_win:
            self.main_win.refresh_all()

    def _finalize_year_mode(self, refresh: bool, revert_mode: bool = True):
        """[2026-08] 진짜로 끝난 경우(52주 완료) 또는 더 이상 이어갈 이유가
        없는 경우(팀이 생김 등)에만 호출 — _pause_year_mode와 달리 진행
        상태(주차 카운트/패턴)는 항상 초기화한다.

        [2026-08 수정, 신민용 지적: "1주일이 기본인 건 처음 켰을 때뿐이고,
        내가 1일/1년을 고르면 그 후엔 진행해도 다시 1주일로 안 바뀌어야
        한다"] revert_mode=True(기본값)일 때만 모드 선택 자체를 1주씩으로
        되돌린다 — 팀이 생겨서 더 이상 1년 넘기기를 쓸 수 없게 된 경우처럼
        정말 강제로 되돌려야 할 때만 그렇게 하고, 52주를 다 채워 정상
        완료된 경우(revert_mode=False로 호출)엔 "🗓 1년" 선택 상태 자체는
        그대로 유지한다 — 진행 버튼을 또 누르면 바로 다음 1년을 새로
        시작할 수 있다."""
        self._pt_end(bool(self._year_weeks_total) and self._year_weeks_done >= self._year_weeks_total)
        from PyQt6.QtWidgets import QApplication
        QApplication.restoreOverrideCursor()
        if self._proc_overlay is not None:
            self._hide_processing_overlay()
        self._year_active      = False
        self._year_paused      = False
        self._year_pattern     = None
        self._year_weeks_done  = 0
        self._year_weeks_total = 0
        if revert_mode:
            self._year_mode = False
            self._year_target_years = 1
            self._year_exact_weeks = 0
            self.btn_mode.setText("📅 1주씩")
            self.adv_btn.setText("▶▶  이번 주 진행")
        else:
            # 모드 유지 — "1년 넘기기" 선택 상태 그대로, 바로 다음 1년을
            # 다시 시작할 수 있는 문구로 되돌린다(진행률 문구만 초기화).
            self.adv_btn.setText(f"▶▶  {self._year_span_label()} 넘기기 (지금 일정 반복)")
        self.adv_btn.setEnabled(True)
        self.btn_mode.setEnabled(True)
        if self.main_win:
            self.main_win.setEnabled(True)
        self._toggle_popup_timers(pause=False)
        if refresh and self.main_win:
            self.main_win.refresh_all()


    def _update_next_intl_preview(self, bundle_start, p):
        """[2026-07 신설, 신민용 요청: "8강(예정)/4강(예정)처럼 아직 상대가
        안 정해진 다음 라운드도 메인 화면에 미리 보이면 좋겠다"] 국제대회
        토너먼트(월드컵/대륙컵)는 이제 대회 시작 시점에 라운드 전체의
        day가 이미 확정돼 있다(intl_engine._precreate_ko_shell 참고) —
        아직 그 주가 안 왔어도 "다음 라운드가 언제인지"는 미리 알 수
        있다. 지금 보이는 7일 안에 이미 그 경기가 있으면(오늘 뛰는 중)
        중복 표시하지 않고, 그보다 뒤에 있는 라운드만 미리 보여준다.
        내 국가가 이미 탈락했으면(alive=0) 표시하지 않는다."""
        if not hasattr(self, "lbl_next_intl"):
            return
        self.lbl_next_intl.hide()
        try:
            import intl_engine
            from game_engine import get_state
            from database import get_conn
            from constants import day_to_date_str
            st = get_state()
            if not st:
                return
            t = intl_engine.get_my_tournament(st["current_year"])
            # [2026-10 4단계] 올림픽 본선도 다음 라운드를 미리 보여준다(은색 글자·테두리).
            if not t or t.get("kind") not in ("world", "continent", "olympic") or t.get("my_selected") != 1:
                return
            if t.get("status") not in ("group", "ko"):
                return
            conn = get_conn()
            nat = intl_engine._my_nat(t, p)
            if not nat:
                conn.close()
                return
            alive_row = conn.execute(
                "SELECT alive FROM intl_entries WHERE tournament_id=? AND country=?",
                (t["id"], nat)).fetchone()
            if alive_row and alive_row["alive"] == 0:
                conn.close()
                return
            # 아직 안 지난(지금 보이는 7일 범위보다 뒤인) 가장 가까운 미래
            # day를 먼저 찾는다. 조별리그는 제외(그건 이미 매주 정상 표시됨).
            window_end = bundle_start + DAY_BUNDLE_SIZE - 1
            day_row = conn.execute(
                """SELECT MIN(day) AS d FROM intl_matches
                   WHERE tournament_id=? AND stage!='group' AND day IS NOT NULL
                     AND day > ?""",
                (t["id"], window_end)).fetchone()
            if not day_row or day_row["d"] is None:
                conn.close()
                return
            next_day = day_row["d"]
            # 그 day에 속한 행들 중 내 국가가 이미 배정된 행이 있으면 그걸
            # 쓰고(상대까지 확정), 없으면(아직 미배정) 아무 행이나 하나
            # 골라 라운드 이름/날짜만 보여준다(같은 라운드는 전부 같은
            # day라 어느 행이든 정보는 동일).
            rows = [dict(r) for r in conn.execute(
                "SELECT stage, home, away FROM intl_matches WHERE tournament_id=? AND day=?",
                (t["id"], next_day)).fetchall()]
            conn.close()
            if not rows:
                return
            mine = next((r for r in rows if r["home"] == nat or r["away"] == nat), None)
            ref = mine or rows[0]
            stage_ko = intl_engine.STAGE_KO.get(ref["stage"], ref["stage"])
            date_str = day_to_date_str(next_day)
            _oly = t.get("kind") == "olympic"
            _ic = "🏅" if _oly else "🌍"
            if mine:
                opp = mine["away"] if mine["home"] == nat else mine["home"]
                txt = f"{_ic} 다음 일정: {t['name']} {stage_ko} ({date_str} 예정) vs {opp}"
            else:
                txt = f"{_ic} 다음 일정: {t['name']} {stage_ko} ({date_str} 예정) · 상대 미정"
            if _oly:
                from constants import OLYMPIC_UI_COLOR
                self.lbl_next_intl.setStyleSheet(
                    f"color:{OLYMPIC_UI_COLOR};font-weight:bold;font-size:12px;padding:2px 4px;"
                    f"border:1px solid {OLYMPIC_UI_COLOR};border-radius:4px;")
            else:
                self.lbl_next_intl.setStyleSheet(
                    "color:#ffaa33;font-weight:bold;font-size:12px;padding:2px 4px;")
            self.lbl_next_intl.setText(txt)
            self.lbl_next_intl.show()
        except Exception:
            # 미리보기는 부가 정보라 실패해도 메인 화면 동작에 영향 주면 안 됨.
            self.lbl_next_intl.hide()

    def _update_next_po_preview(self, bundle_start, p):
        """[2026-07 신설, 신민용 리포트: "이것도 월드컵처럼 다음 일정
        표시가 있어야 하는거 아냐?"] 위 _update_next_intl_preview와
        완전히 같은 패턴 — 승강 플레이오프도 44주 전체에 걸쳐 매치의
        day가 이미 확정돼 있으므로, 지금 보이는 7일 범위보다 뒤에 있는
        내 다음 경기를 미리 보여준다.

        [탈락 처리, 신민용 확인: "떨어지면 미리보기 표시가 사라져야
        한다"] intl은 alive 플래그로 명시적으로 판정하지만, PO는 그럴
        필요가 없다 — 브래킷 다음 라운드 매치는 "이전 매치 승자"로만
        채워지는 구조라(promotion_playoff.py의 winner 참조 방식), 내가
        졌으면 애초에 나를 참조하는 미래 매치 자체가 안 생긴다. 그래서
        "내 팀이 낀 미해결 매치가 남아있는가"만 확인하면 탈락 여부가
        자동으로 반영된다."""
        if not hasattr(self, "lbl_next_po"):
            return
        self.lbl_next_po.hide()
        try:
            from competition import promotion_playoff_engine as ppe
            from game_engine import get_state
            from database import get_conn
            from constants import day_to_date_str
            st = get_state()
            if not st or not p or not p.get("current_team_id"):
                return
            tid = p["current_team_id"]
            t = ppe.get_my_po_tournament(tid, st["current_year"])
            if not t or t.get("status") != "pending":
                return   # PO가 아예 없거나 이미 끝남(승패 무관 더 보여줄 게 없음)
            window_end = bundle_start + DAY_BUNDLE_SIZE - 1
            conn = get_conn()
            row = conn.execute(
                """SELECT * FROM po_matches WHERE tournament_id=? AND home_score=-1
                   AND (home_team_id=? OR away_team_id=?) AND day>?
                   ORDER BY day LIMIT 1""",
                (t["id"], tid, tid, window_end)).fetchone()
            if not row:
                conn.close()
                return
            opp_id = row["away_team_id"] if row["home_team_id"] == tid else row["home_team_id"]
            opp_row = conn.execute("SELECT name FROM teams WHERE id=?", (opp_id,)).fetchone() \
                if opp_id else None
            conn.close()
            date_str = day_to_date_str(row["day"])
            from competition import league_regions as _LR   # [2026-12-22 권역 리그]
            _po_nm = _LR.COMP_LABEL if t.get("rule_id") == _LR.MLS_RULE_ID else "승강 플레이오프"
            if opp_row:
                txt = f"⚖ 다음 일정: {_po_nm} ({date_str} 예정) vs {opp_row['name']}"
            else:
                txt = f"⚖ 다음 일정: {_po_nm} ({date_str} 예정) · 상대 미정"
            self.lbl_next_po.setText(txt)
            self.lbl_next_po.show()
        except Exception:
            self.lbl_next_po.hide()

    def _update_next_week_preview(self, bundle_start, p, st=None):
        """[2026-07 신설] 우측 상단 작은 박스 7개 — 다음 주(현재 표시 중인
        7일 묶음의 바로 다음 7일) 일정을 대회 종류별 색으로 간단히 미리
        보여준다. 경기 없는 날(훈련/휴식, "경기 다음날 휴식"인 하루 다음날
        포함)은 회색으로 둔다 — _get_match_for_day는 그날 실제 경기가
        있는지만 보므로(강제 휴식 여부와 무관) 이 함수가 따로 걸러낼
        필요는 없다.
        [2026-07 버그수정] 소속 클럽이 없어도(국대만 있는 어린 선수 등)
        국제전은 뜰 수 있으므로 has_team 게이트 없이 항상 조회한다.
        [2026-08 버그수정, 신민용 리포트: "미리보기 박스 색이 가운데
        일정카드 색이랑 다르게 뜬다"] 이 함수가 자체 색상표를 따로 갖고
        있어 주간일정카드(2026-08 세분화 배색)와 점점 어긋났던 게 원인
        → 카드와 동일한 판정을 쓰는 _match_card_color()로 교체해 항상
        같은 색이 뜨도록 통일."""
        if not hasattr(self, "nwp_boxes"):
            return
        next_start = bundle_start + DAY_BUNDLE_SIZE
        for i, box in enumerate(self.nwp_boxes):
            d = next_start + i
            mi = self._get_match_for_day(d, p, st=st)
            color = _match_card_color(mi)
            if mi and mi.get("intl") and mi.get("kind") in ("olympic", "oly_qual"):
                # [2026-10 4단계, 신민용 확정] 올림픽은 테두리만 은색 — 배경은 원래 빈 칸 배경 그대로.
                box.setStyleSheet(f"background:#333;border:2px solid {color};border-radius:3px;")
            else:
                box.setStyleSheet(f"background:{color};border-radius:3px;")

    def _get_match_for_day(self, day, p, st=None, include_played=False):
        """그 날짜(day)에 내 경기가 있는지 확인.
        클럽 리그 경기는 match_results.day로 정확한 날짜가 있어 그대로 대조.
        국제대회/챔스는 day 컬럼이 없어(주 단위 대회) game_engine의
        _week_intl_cl_day()가 정한 '그 주의 정확한 날'에 배정된 것으로
        취급한다 — advance_days의 실제 처리 시점과 반드시 같은 함수를
        써서 화면 표시와 실제 진행이 어긋나지 않게 한다(예전엔 화면은
        '주 마지막 날'로 보여주면서 실제 처리는 그 주 아무 날에나
        조용히 일어나던 불일치가 있었다).

        [2026-07 최적화, 신민용 리포트: "일 단위 전환 후 전체적으로 렉"]
        p와 마찬가지로 st(게임 상태)도 호출부가 이미 조회해둔 게 있으면
        넘겨서 get_state() 재조회를 생략한다 — 하루 셀 하나당 이 함수가
        내부에서 부르는 get_my_match/get_my_cl_match 등이 전부 각자
        get_state()를 다시 했었다.

        [2026-09 신설, 신민용 리포트: "리그 마지막날 경기 후 다음주 첫날에
        경기 다음날 휴식이 안 뜬다"] 기본값(include_played=False)은 "아직
        안 치른 경기만 찾는다"는 원래 뜻 그대로다 — 오늘/이후 날짜를 화면에
        보여줄 땐 이게 맞다(이미 끝난 경기를 마치 예정된 경기처럼 보여주면
        안 되므로). 그런데 "어제 경기가 있었는지"(경기 다음날 강제 휴식
        판정, _build_week_sched 등)를 물어보는 호출부는 정반대다 — 물어보는
        그 시점엔 어제 경기가 이미 끝나 있는 게 정상이다. 지금까지 이
        구분이 없어서, 리그 마지막날 경기가 다음 주(=새 묶음) 첫날의
        \"어제\"가 되는 경계에서만 그 경기가 이미 끝난 상태로 조회돼
        조용히 안 잡혔다(같은 주 안에서는 아직 안 끝난 채로 조회되니
        우연히 맞았을 뿐). include_played=True면 리그 조회의 home_score=-1
        제약과, 국내컵(cup_engine)의 동일한 제약+\"대회 끝나면 무조건
        None\" 게이트까지 함께 건너뛰어, 이미 끝난 경기도 그대로 찾는다.
        그 외 대회(챔스/유로파/컨퍼런스/승강PO/CWC/슈퍼컵/3~4부 컵)는 이번
        수정 범위 밖이라 이 플래그가 아직 안 통한다 — 다음에 그쪽에서도
        같은 증상이 보고되면 같은 방식으로 넓히면 된다."""
        from constants import day_to_week, DAYS_PER_WEEK
        week = day_to_week(day)
        tid = p.get("current_team_id", 0)
        if tid:
            from database import get_conn
            conn = get_conn()
            # 항상 DB에서 팀의 실제 league_id 재조회 (이적/승강 후 변경 반영)
            team_row = conn.execute(
                "SELECT l.id as lid, l.name as lname FROM teams t JOIN leagues l ON t.league_id=l.id WHERE t.id=?",
                (tid,)).fetchone()
            if team_row:
                lid = team_row["lid"]
                if st is None:
                    from game_engine import get_state
                    st = get_state()
                cur_season = st["current_season"] if st else 1
                _played_clause = "" if include_played else "AND home_score=-1 "
                # [2026-09 성능, 신민용 리포트: "플레이어가 직접 하면 딜레이가
                # 더 생긴다"] INDEXED BY가 붙은 이유 — 이 조회는 화면의 하루
                # 셀마다(한 주 7칸 + 각 칸의 "어제 경기" 확인까지 최대 14회)
                # 불린다. 그런데 통계(sqlite_stat1)가 아직 없는 세이브에서는
                # SQLite가 idx_mr_season_score(season, home_score)를 골라버린다
                # — home_score=-1은 "그 시즌 아직 안 치른 경기 전부"(시즌 초에는
                # 10만 행 규모)라 선택도가 사실상 없어서, 한 칸 조회에 24ms가
                # 걸렸다(실측). 주 단위로 보면 버튼 한 번에 0.2~0.3초가 순전히
                # 이 조회로만 나간다.
                #
                # league_id로 좁히면 그 리그 경기(수백 행)만 보므로 24ms →
                # 0.04ms(600배)가 된다. 통계가 생긴 뒤(첫 연도전환의 PRAGMA
                # optimize)에는 SQLite도 알아서 좋은 계획을 고르지만, 그때까지
                # (=새 게임 첫 해 내내) 이 비용을 그대로 물었다. INDEXED BY는
                # 이 쿼리 하나에만 적용되므로 다른 조회의 실행계획은 안 바뀐다.
                # 한 팀은 하루에 한 경기뿐이라 결과 행도 항상 같다.
                row = conn.execute(
                    "SELECT * FROM match_results INDEXED BY idx_mr_league_season "
                    "WHERE league_id=? AND week=? AND day=? "
                    f"AND (home_team_id=? OR away_team_id=?) {_played_clause}AND season=?",
                    (lid, week, day, tid, tid, cur_season)).fetchone()
                _opp_name = ""
                if row:
                    # [2026-10 신민용 요청] 일정 칸에 "vs 상대팀"을 보여주려고 상대 이름도 같이 읽는다.
                    _oid = row["away_team_id"] if row["home_team_id"] == tid else row["home_team_id"]
                    _orow = conn.execute("SELECT name FROM teams WHERE id=?", (_oid,)).fetchone()
                    _opp_name = _orow["name"] if _orow else ""
                conn.close()
                if row:
                    return {
                        "opp":         _opp_name,
                        "home_id":     row["home_team_id"],
                        "away_id":     row["away_team_id"],
                        "league_name": team_row["lname"],
                        "league_id":   lid,
                        "is_home":     row["home_team_id"] == tid,
                        "season":      row["season"],
                        "year":        row["year"],
                    }
            else:
                conn.close()

        # [2026-07 재수정] intl_matches(예선/본선)와 cwc_matches는 이제 둘 다
        # Phase 2로 실제 day가 채워져 있어서 day로 정확히 조회해도 되는데,
        # cl/cup_matches는 아직 day가 전부 0(스키마 기본값)이다 — day=0을
        # "미설정"으로 봐주는 폴백 때문에, 이번 주 어느 요일에 물어봐도
        # 전부 조건이 참이 되어 같은 미완료 경기가 그 주 내내(실제 처리되기
        # 전까지) 반복 표시됐다. 그래서 day가 진짜 있는 intl/cwc만 day로
        # 직접 조회하고, 아직 day가 없는 챔스/컵은 예전 방식대로
        # _week_intl_cl_day가 정한 '그 주의 딱 하루'에만 확인한다.
        import intl_engine
        im = intl_engine.get_my_match(week, day=day, p=p, st=st)
        if im:
            return im

        # [2026-07 신설, 신민용 요청: "8강 날짜가 되면 이기기 전까지는
        # 메인 화면에 미정으로 떠야 한다"] 실제 대진이 아직 안 정해진
        # 미래 라운드(_precreate_ko_shell placeholder)라도, 오늘이 바로
        # 그 라운드 예정일이면 "미정" 상태로라도 보여준다.
        pend = intl_engine.get_my_pending_stage(week, day=day, p=p, st=st)
        if pend:
            return pend

        from competition import club_world_cup_engine
        cw = club_world_cup_engine.get_my_cwc_match(week, day=day, p=p, st=st)
        if cw:
            return cw

        # [2026-07 신설] CWC도 intl과 동일한 사전생성 셸 구조라 똑같이
        # "미정" placeholder 확인이 필요하다 — club_world_cup_engine.
        # get_my_pending_stage 참고.
        cw_pend = club_world_cup_engine.get_my_pending_stage(week, day=day, p=p, st=st)
        if cw_pend:
            return cw_pend

        # [2026-07 버그수정, 신민용 리포트: "43주 마지막날에 44주 월요일
        # PO 경기 전 휴식이 안 뜰 수도 있잖아"] PO도 intl/cwc와 동일하게
        # po_matches.day가 실제 날짜로 채워져 있는데, 예전엔 이 조회가
        # 아래의 _week_intl_cl_day 게이트(챔스/컵처럼 아직 day가 없는
        # 대회 전용 — "그 주 딱 하루"에만 확인) *뒤에* 있어서, 그 게이트
        # 조건이 안 맞는 날엔 아예 PO 조회 자체가 호출되지도 않았다 —
        # intl/cwc처럼 이 게이트보다 앞에 둬야 day 기반 조회가 매일
        # 정상적으로 동작한다.
        from competition import promotion_playoff_engine
        po = promotion_playoff_engine.get_my_po_match(week, day=day, p=p, st=st)
        if po:
            return po

        # [2026-09 신설] 3부/4부 국내컵도 PO/CWC와 같은 부류 — lower_cup_
        # matches.day는 항상 실제 값이 채워져 있어(예선 여부와 무관하게
        # start_lower_cup 단계에서 이미 확정) _week_intl_cl_day 게이트가
        # 필요 없다. 국내컵(cup)은 아직 day가 없어 그 게이트 뒤에 남지만,
        # 이 대회는 day로 바로 조회한다.
        from competition import lower_cup_engine
        lcm = lower_cup_engine.get_my_lower_cup_match(week, day=day, p=p, st=st)
        if lcm:
            return lcm

        # [2026-12-13 신설, 신민용 확정 — 카라바오컵 화면 연결] 카라바오컵(잉글랜드 리그컵)도 3·4부컵과 같은 부류 —
        # carabao_matches.day가 날짜 배정(competition_common.assign_pending_club_cup_days)으로 실제 값이 채워지므로
        # _week_intl_cl_day 게이트 앞에서 day로 바로 조회한다. 예전엔 이 조회가 없어 경기는 엔진(advance_days의
        # 훈련일 폴백 분기)에서 진행되는데 화면엔 그날이 "훈련"으로 보였다. 반환 dict의 "carabao": True로
        # advance_days가 simulate_my_carabao_match를 부른다(진행 경로는 그대로, 미진행 경기만 조회 — 중복 진행 없음).
        from competition import carabao_engine
        kbm = carabao_engine.get_my_carabao_match(week, day=day, p=p, st=st)
        if kbm:
            return kbm

        # [2026-08 버그수정 2차, 신민용 리포트: "슈퍼컵이 경기가 진행됐다고는
        # 뜨는데 일정엔 안 보인다 — 리그랑 겹치면서 그러는 것 같다"]
        # 직전 수정(아래 챔스/유로파/컨퍼런스와 같은 줄에 슈퍼컵을 추가한
        # 것)이 잘못된 자리였다 — 바로 위 주석대로 "day가 진짜 있는
        # intl/cwc/PO만 day로 직접 조회하고, 아직 day가 없는 챔스/유로파/
        # 컨퍼런스/국내컵은 _week_intl_cl_day가 정한 '그 주의 딱 하루'에만
        # 확인한다"는 구분 기준을 그대로 따랐어야 했는데, 슈퍼컵은 사실
        # sc_matches.day에 실제 날짜(_SF_DAY/_FINAL_DAY, super_cup_engine.
        # _set_match_days 참고)가 채워지는 대회라 PO/CWC와 같은 부류다.
        # 그런데 실제로는 아래(챔스 등과 같은 줄)에 있어서 "그 주 딱 하루"
        # (_week_intl_cl_day, 국내리그와 안 겹치는 요일을 화→금→...
        # 순으로 고름) 게이트에 걸렸다 — 슈퍼컵의 진짜 날짜(_SF_DAY=그 주
        # 첫날=일요일)는 이 게이트가 거의 고르지 않는 요일(안 겹치는
        # 요일을 찾다가 최후순위로나 겨우 고르는 요일)이라, 사실상 게이트
        # 조건(day == _week_intl_cl_day(...))이 거의 항상 거짓이 되어
        # 슈퍼컵 당일에도 이 화면엔 절대 안 뜨고 있었다(실제 경기 처리는
        # advance_days→super_cup_engine.process_super_cup_week가 이 게이트와
        # 무관하게 별도로 진행되므로 정상적으로 진행/기록은 됐다 — 그래서
        # "경기는 됐는데 화면엔 안 보인다"는 리포트와 정확히 일치). 게다가
        # 하필 그 요일(일요일)은 국내리그 경기가 잦은 요일이라, PO/CWC와
        # 같은 줄로 옮겨 여기서 먼저 확인하더라도 실제로 같은 날 국내리그
        # 경기가 걸려 있으면 이 함수 맨 위 match_results 조회가 먼저
        # 걸려 슈퍼컵이 가려질 수 있다 — 그 요일 자체를 국내리그와 안
        # 겹치게 고르는 별도 수정을 super_cup_engine._pick_sc_days에 했다.
        from competition import super_cup_engine
        scm = super_cup_engine.get_my_super_cup_match(week, day=day, p=p, st=st)
        if scm:
            scm["cl_kind"] = "super_cup"
            return scm
        # [2026-10 버그수정, 신민용 리포트: "슈퍼컵 결승 일정이 안 보이다가 4강이 끝나면 갑자기 생긴다 —
        # 월드컵 8강(미정)처럼 미리 일정에 있어야 한다"] 결승·3·4위전이 만들어지기 전에도 내 다음 경기
        # 날을 "(미정)"으로 보여준다(super_cup_engine.get_my_pending_stage — 실제 경기와 같은 날).
        sc_pend = super_cup_engine.get_my_pending_stage(week, day=day, p=p, st=st)
        if sc_pend:
            return sc_pend

        # [2026-09 신설] 국내 슈퍼컵도 super_cup과 동일한 부류다 — domestic_
        # sc_matches.day에 실제 날짜(_pick_dsc_day, 4주차 안에서 국내리그
        # 경기일과 안 겹치는 요일)가 채워지므로 _week_intl_cl_day 게이트
        # (아직 day가 없는 챔스/컵 전용) 이전에 확인한다.
        from competition import domestic_super_cup_engine
        dscm = domestic_super_cup_engine.get_my_domestic_sc_match(week, day=day, p=p, st=st)
        if dscm:
            return dscm

        from game_engine import _week_intl_cl_day
        if day != _week_intl_cl_day(week, p, st=st):
            return None

        from competition import champions_engine
        cm = champions_engine.get_my_cl_match(week, day=day, p=p, st=st)
        if cm:
            cm["cl_kind"] = "champions"
            return cm
        from competition import europa_engine
        elm = europa_engine.get_my_el_match(week, day=day, p=p, st=st)
        if elm:
            elm["cl_kind"] = "europa"
            return elm
        from competition import conference_engine
        eclm = conference_engine.get_my_ecl_match(week, day=day, p=p, st=st)
        if eclm:
            eclm["cl_kind"] = "conference"
            return eclm
        from competition import cup_engine
        cum = cup_engine.get_my_cup_match(week, day=day, p=p, st=st, include_played=include_played)
        if cum:
            return cum
        # [2026-11-30 버그수정, 신민용 리포트: "다음 주 일정에 챔스 2차전만 뜨고 1차전은 안 뜬다 — 유로파·컨퍼런스도"]
        # 다음 라운드 대진은 이전 라운드가 끝나는 주의 마지막 날에야 생겨서, 그 전 주에 보는 다음 주 1차전은 경기 행이
        # 없다 — 아직 살아 있으면 "(미정)"으로 보여준다(competition_common.get_my_pending_ko_match). 실제 경기 행이
        # 생기면 위 get_my_*_match가 먼저 걸리므로 겹치지 않는다. 날짜는 위 게이트(_week_intl_cl_day) 그대로.
        if include_played:
            return None
        for _kind, _fn in (("champions", champions_engine.get_my_pending_cl_stage),
                           ("europa", europa_engine.get_my_pending_el_stage),
                           ("conference", conference_engine.get_my_pending_ecl_stage)):
            _pend = _fn(week, day=day, p=p, st=st)
            if _pend:
                _pend["cl_kind"] = _kind
                return _pend
        return None

    # ── 액션 ─────────────────────────────────────

    def _show_renew_dialog(self, p):
        """재계약 팝업.
        [2026-08 재설계, 신민용 확정] 예전엔 "팀이 정한 연봉·기간을 그대로
        제시 → 수락/거절만" 이었는데, 오퍼 창(OfferWindow)과 똑같은 방식의
        연봉 협상 + 기간 협상(1~6년, 콤보박스로 직접 선택) 버튼을 추가했다.
        연봉·기간 둘 다 결렬 없이 끝나야 재계약이 성사되고, 둘 중 하나라도
        마지막 시도에서 실패하면 이 재계약 제안 자체가 결렬되어(수락 버튼
        비활성화) 거절(방출/소속 없음)만 남는다 — OfferWindow와 동일한
        규칙."""
        from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout,
                                      QLabel, QPushButton, QFrame, QComboBox)
        from game_engine import (join_team, update_player, get_state, get_conn,
                                  _contract_years_neg_delta, _record_team_offer_cooldown,
                                  roll_negotiation_attempts, negotiation_success_prob,
                                  calc_apply_success_prob, my_salary_market_and_cap,
                                  salary_negotiation_success_prob, roll_salary_raise_pct)
        from constants import CONTRACT_YEARS_MIN, CONTRACT_YEARS_MAX
        import random

        _conn = get_conn()
        _row  = _conn.execute(
            "SELECT t.name, t.id, l.tier FROM teams t JOIN leagues l ON t.league_id=l.id "
            "WHERE t.id=?", (p.get("current_team_id",0),)).fetchone()
        _conn.close()
        team_name = _row["name"] if _row else "현재 팀"
        team_id   = _row["id"] if _row else p.get("current_team_id", 0)
        team_tier = _row["tier"] if _row else 3
        # [2026-08 재설계] 오퍼 협상(OfferWindow)과 동일하게, 재계약 협상도
        # "지금 팀에 실제로 입단할 수 있는 확률"(직접 지원 화면의 성공
        # 가능성과 같은 공식) 기반으로 시도 횟수·성공확률이 정해진다 —
        # 그 팀이 나한테 벅찬 수준이면(거의불가능) 한 번 튕기는 것만으로도
        # 재계약이 결렬될 수 있다.
        try:
            _prob, _ = calc_apply_success_prob(team_id)
        except Exception:
            _prob = 0.5

        # [2026-08 신설] 협상 상태 — 클로저 안에서 갱신할 수 있게 dict로.
        # [2026-10-30 신설] 조기 재계약(계약이 남아 있는 상태) — 거절해도 기존 계약 유지, 새 계약은
        # 기존 계약보다 길어야 한다(game_engine.renewal_min_years).
        from game_engine import renewal_min_years as _rmin, get_state as _gs_r
        _early = bool(p.get("_contract_renew_early", 0))
        _st_r = _gs_r() or {}
        _min_yrs = _rmin(p, _st_r.get("current_year") or 0, _st_r.get("current_week") or 1) if _early else 1
        state = {
            "sal": p.get("_contract_renew_offer", 0),
            "yrs": max(_min_yrs, p.get("_contract_renew_years", 0) or 2),   # 안전 기본값
            "sal_used": roll_negotiation_attempts(_prob),
            "yrs_used": roll_negotiation_attempts(_prob),
            "sal_failed": False,
            "yrs_failed": False,
        }
        state["target_yrs"] = state["yrs"]   # 콤보박스 기본값 = 초기 제시와 동일
        # [2026-11-17 신설, 신민용 확정 — 재계약 연봉 복리 상승 차단] 시장 연봉 M과 협상 상한 C.
        # C에 닿으면(또는 처음부터 넘으면) 연봉 협상 버튼을 없앤다. 판정 불가(0)면 상한 없이 기존처럼.
        try:
            _mkt, _sal_cap = my_salary_market_and_cap(p, _st_r.get("current_year"))
        except Exception as _mc_e:
            print(f"[RENEW] 시장 연봉 계산 실패(상한 없음): {_mc_e}")
            _mkt, _sal_cap = 0, 0
        def _at_cap():
            return _sal_cap > 0 and state["sal"] >= _sal_cap

        dlg = QDialog(self)
        dlg.setWindowTitle("📋 재계약 제안")
        dlg.setMinimumWidth(380)
        dlg.setStyleSheet(_DIALOG_STYLE)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18,16,18,16); lay.setSpacing(10)

        hdr = QLabel("📋 재계약 제안"); hdr.setObjectName("dlgHeader")
        lay.addWidget(hdr)

        card = QFrame(); card.setObjectName("dlgCard")
        cl = QVBoxLayout(card); cl.setContentsMargins(14,12,14,12); cl.setSpacing(6)
        cl.addWidget(QLabel(f"<b style='color:#fff'>{team_name}</b><span style='color:#bbb'>에서 재계약을 제안합니다.</span>"))
        if _early:
            cl.addWidget(QLabel(f"<span style='color:#88ccff'>조기 재계약 — 기존 계약(~{p.get('contract_end_year')})이 "
                                f"남아 있습니다. 새 계약은 올해부터 새로 계산되며 최소 {_min_yrs}년, "
                                f"거절해도 기존 계약은 유지됩니다.</span>"))
        yrs_lbl = QLabel()
        sal_lbl = QLabel()
        cl.addWidget(yrs_lbl); cl.addWidget(sal_lbl)
        lay.addWidget(card)

        # ── 연봉 협상 행 ──────────────────────────────
        sal_row = QHBoxLayout(); sal_row.setSpacing(6)
        sal_btn = QPushButton(); sal_btn.setObjectName("negBtn")
        sal_row.addWidget(sal_btn); sal_row.addStretch()
        lay.addLayout(sal_row)

        # ── 기간 협상 행 (목표 콤보박스 + 버튼) ──────────
        yrs_row = QHBoxLayout(); yrs_row.setSpacing(6)
        yrs_combo = QComboBox()
        _combo_min = max(CONTRACT_YEARS_MIN, _min_yrs)
        for y in range(_combo_min, max(CONTRACT_YEARS_MAX, _combo_min) + 1):
            yrs_combo.addItem(f"{y}년", y)
        yrs_combo.setCurrentIndex(max(0, min(state["target_yrs"] - _combo_min, yrs_combo.count() - 1)))
        yrs_btn = QPushButton(); yrs_btn.setObjectName("negBtn")
        yrs_row.addWidget(QLabel("🎯 희망:")); yrs_row.addWidget(yrs_combo)
        yrs_row.addWidget(yrs_btn); yrs_row.addStretch()
        lay.addLayout(yrs_row)

        btn_row = QHBoxLayout(); btn_row.setSpacing(8)
        btn_accept = QPushButton(); btn_accept.setObjectName("dlgOk")
        btn_reject = QPushButton("❌ 거절 (소속 없음)"); btn_reject.setObjectName("dlgNo")
        btn_row.addWidget(btn_accept, 1); btn_row.addWidget(btn_reject, 1)
        lay.addLayout(btn_row)

        def _refresh():
            yrs_lbl.setText(f"<span style='color:#bbb'>제시 조건</span>  "
                             f"<b style='color:#ffcc33'>{state['yrs']}년 계약</b>")
            sal_lbl.setText(f"<span style='color:#bbb'>제시 연봉</span>  "
                             f"<b style='color:#00cc66'>{fmt_money(state['sal'])} / 년</b>"
                             + ("  <span style='color:#888'>(협상 한도)</span>" if _at_cap() else ""))

            if _at_cap():
                sal_btn.setVisible(False)
            elif state["sal_failed"]:
                sal_btn.setText("❌ 연봉 협상 결렬"); sal_btn.setEnabled(False)
            else:
                sal_btn.setText(f"💬 연봉 협상 ({state['sal_used']}회)")
                sal_btn.setEnabled(state["sal_used"] > 0)

            yrs_combo.setEnabled(not state["yrs_failed"])
            if state["yrs_failed"]:
                yrs_btn.setText("❌ 기간 협상 결렬"); yrs_btn.setEnabled(False)
            elif state["yrs"] == state["target_yrs"]:
                yrs_btn.setText("✅ 기간 합의 완료"); yrs_btn.setEnabled(False)
            else:
                yrs_btn.setText(f"📋 기간 협상 ({state['yrs_used']}회)")
                yrs_btn.setEnabled(state["yrs_used"] > 0)

            dead = state["sal_failed"] or state["yrs_failed"]
            btn_accept.setText(f"✅ {state['yrs']}년 계약 수락")
            # [2026-08 버그수정, 신민용 리포트: "결렬되면 입단할 수 없는데
            # 수락 버튼이 눌리지는 않지만 표시를 안 해서 헷갈린다"] 비활성
            # 처리(setEnabled(False)) 자체는 원래도 하고 있었다 — 진짜
            # 원인은 _DIALOG_STYLE에 "#dlgOk:disabled" 규칙이 없어서,
            # 비활성 상태에서도 눌리는 것처럼 계속 초록색 그대로 보였던
            # 것. 스타일시트에 그 규칙을 추가해서(회색으로 바뀜) 이제
            # 비활성 상태가 눈으로도 명확히 구분된다.
            btn_accept.setEnabled(not dead)

        def _on_target_changed(_):
            state["target_yrs"] = yrs_combo.currentData()
            _refresh()

        def _negotiate_sal():
            if state["sal_used"] <= 0 or state["sal_failed"]:
                return
            if _at_cap():
                return
            state["sal_used"] -= 1
            old_sal = state["sal"]
            # [2026-11-17 재설계, 신민용 확정] 성공 1회 +2~5%(기본 3%), 상한 C 안에서만. 실패해도 연봉은
            # 그대로이고 결렬되지 않는다. 회당 성공확률은 시장 연봉보다 높게 부를수록 떨어진다.
            delta = roll_salary_raise_pct()
            proposed = int(old_sal * (1 + delta/100))
            if _sal_cap > 0:
                proposed = min(proposed, _sal_cap)
            if random.random() < salary_negotiation_success_prob(_prob, proposed, _mkt):
                state["sal"] = max(old_sal, proposed)
                _real = (state["sal"] / old_sal - 1) * 100 if old_sal > 0 else delta
                show_toast(self, f"✅ +{_real:.1f}%  {fmt_money(old_sal)} → {fmt_money(state['sal'])}"
                                 + ("  (협상 한도)" if _at_cap() else ""),
                          "#006622", 1400)
            else:
                show_toast(self, f"협상 실패 — 연봉 유지  남은 기회: {state['sal_used']}회", "#cc4400", 1200)
            _refresh()

        def _negotiate_yrs():
            if state["yrs_used"] <= 0 or state["yrs_failed"]:
                return
            state["yrs_used"] -= 1
            old_yrs = state["yrs"]
            target  = state["target_yrs"]
            delta   = _contract_years_neg_delta(team_tier)
            success = random.random() < negotiation_success_prob(_prob)
            if success and old_yrs != target:
                direction = 1 if target > old_yrs else -1
                step = min(delta, abs(target - old_yrs))
                new_yrs = old_yrs + direction * step
                new_yrs = max(CONTRACT_YEARS_MIN, min(CONTRACT_YEARS_MAX, new_yrs))
                state["yrs"] = new_yrs
                show_toast(self, f"✅ 기간 협상 성공  {old_yrs}년 → {new_yrs}년", "#006622", 1400)
            else:
                if state["yrs_used"] == 0:
                    state["yrs_failed"] = True
                    show_toast(self, "❌ 기간 협상 결렬", "#cc0000", 1400)
                else:
                    show_toast(self, f"기간 협상 실패  남은 기회: {state['yrs_used']}회",
                              "#cc4400", 1200)
            _refresh()

        def _accept():
            yrs = state["yrs"]
            offer_sal = state["sal"]
            st  = get_state()
            # 만료 연도 = 입단 로직과 동일 규칙.
            #  - 재계약 팝업은 만료 다음 해 프리시즌(1~3주)에 뜨므로 올해가 1년차 → -1 보정
            #  - 드물게 시즌 중(5주~) 수락이면 올해 미포함 → 보정 없음
            cur_y = st["current_year"]; cur_w = st["current_week"]
            # [2026-10-30] 새로 N년(남은 기간에 더하지 않음) — 조기 재계약은 기존 계약보다 짧아지지 않게.
            from game_engine import renewal_contract_end as _rce
            yrs = max(yrs, _min_yrs)
            end = _rce(cur_y, cur_w, yrs)
            # [2026-10 신민용 확정] 해외 구단 + 병역 미필 → 30세 시즌까지만
            from game_engine import my_clamp_contract_end
            _end2 = my_clamp_contract_end(end)
            if _end2 < end:
                yrs = max(1, yrs - (end - _end2))
                end = _end2
            from game_engine import update_player as upd
            upd(contract_years=yrs, contract_end_year=end,
                salary=offer_sal, _contract_renew_offer=0, _contract_renew_years=0,
                _contract_renew_early=0)
            from game_engine import mark_contract_extension
            mark_contract_extension(yrs)
            from game_engine import add_log, fmt_money
            add_log(f"✅ 재계약 완료! {yrs}년 계약  |  연봉 {fmt_money(offer_sal)}", "event")
            dlg.accept()
            if self.main_win: self.main_win.refresh_all()

        def _reject():
            if _early:   # [2026-10-30] 조기 재계약 거절 — 방출하지 않고 기존 계약 유지
                from game_engine import decline_early_renewal
                decline_early_renewal()
                dlg.reject()
                if self.main_win: self.main_win.refresh_all()
                return
            from game_engine import update_player as upd, _save_career_entry, get_player
            # [2026-08 신설] 협상 결렬로 거절한 것도 팀 오퍼 냉각기 대상.
            if state["sal_failed"] or state["yrs_failed"]:
                _record_team_offer_cooldown(team_id)
            p3 = get_player()
            st  = get_state()
            if p3:
                # 연말 항목은 이미 닫혔으므로 allow_insert=False (유령 행 방지)
                _save_career_entry(p3, st["current_year"], st["current_week"],
                                   transfer_type="방출", allow_insert=False)
            upd(current_team_id=0, current_league_id=0,
                salary=0, contract_years=0, contract_end_year=0,
                _contract_renew_offer=0, apply_attempts_used=0)
            from game_engine import add_log
            add_log("📋 재계약 거절. 소속 없음 상태가 됩니다.", "event")
            dlg.reject()
            if self.main_win: self.main_win.refresh_all()

        sal_btn.clicked.connect(_negotiate_sal)
        yrs_btn.clicked.connect(_negotiate_yrs)
        yrs_combo.currentIndexChanged.connect(_on_target_changed)
        btn_accept.clicked.connect(_accept)
        btn_reject.clicked.connect(_reject)
        _refresh()
        dlg.exec()
        dlg.deleteLater()

    def _show_sale_push_proposal(self, p):
        """[2026-08 신설, 3단계: 판매추진 전용 UI, 신민용+GPT 검토 확정]
        구단이 만든 판매 제안을 보여준다 — 일반 오퍼(OfferWindow)와
        완전히 다른 개념: "상대 구단이 나에게 이적을 제안"이 아니라
        "우리 구단이 이미 판매를 결정하고 완성된 조건을 승인받으려는
        것"이라서, 연봉/이적료를 협상하는 버튼이 없다 — 수락/거절만
        가능하다. 우측엔 "다른 구매 희망 구단" 목록 — [2026-12-11] 주 후보와 같은 적합성 검사(역할 대기·전력외
        제외, 하한·정원)를 통과한 구단과 그 구단에서의 역할을 보여준다(표시만, 수락은 주 후보로)."""
        raw = p.get("sale_push_proposal_json") or ""
        if not raw:
            return
        import json as _json
        try:
            proposal = _json.loads(raw)
        except Exception:
            return

        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame
        from game_engine import accept_sale_push_proposal, reject_sale_push_proposal

        dlg = QDialog(self)
        dlg.setWindowTitle("🏟 판매추진 제안")
        dlg.setMinimumWidth(440)
        dlg.setStyleSheet(_DIALOG_STYLE)
        root = QVBoxLayout(dlg)
        root.setContentsMargins(18, 16, 18, 16); root.setSpacing(10)

        hdr = QLabel("🏟 구단이 판매를 원합니다")
        hdr.setObjectName("dlgHeader")
        root.addWidget(hdr)

        body = QHBoxLayout(); body.setSpacing(12)

        card = QFrame(); card.setObjectName("dlgCard")
        cl = QVBoxLayout(card); cl.setContentsMargins(14, 12, 14, 12); cl.setSpacing(5)
        _flag = proposal.get("flag", "")
        cl.addWidget(QLabel(
            f"<b style='color:#fff;font-size:14px'>{_flag} {proposal['team_name']}</b>"))
        cl.addWidget(QLabel(
            f"<span style='color:#bbb'>{proposal['league_name']} ({proposal['country']}, "
            f"{proposal['tier']}부)</span>"))
        _add_team_detail_btn(cl, dlg, proposal.get("team_id"), proposal.get("team_name"))   # [2026-12-01]
        cl.addWidget(QLabel(""))
        cl.addWidget(QLabel(
            f"<span style='color:#bbb'>제시 연봉</span>  "
            f"<b style='color:#00cc66'>{fmt_money(proposal['salary'])} / 년</b>"))
        cl.addWidget(QLabel(
            f"<span style='color:#bbb'>판매 금액</span>  "
            f"<b style='color:#ffcc33'>{fmt_money(proposal['transfer_fee'])}</b>  "
            f"<span style='color:#888;font-size:11px'>"
            f"(시장가 {fmt_money(proposal['market_fee'])} 대비 "
            f"{_sale_actual_discount_pct(proposal)}% 할인)</span>"))
        cl.addWidget(QLabel(
            f"<span style='color:#bbb'>계약 기간</span>  "
            f"<b style='color:#fff'>{proposal['contract_years']}년</b>"))
        # [2026-10 신설] 입단 역할(연봉 → 계약 → 역할 순서). 수락하면 이 역할로 입단한다.
        if proposal.get("role"):
            cl.addWidget(QLabel(
                f"<span style='color:#bbb'>역할</span>  "
                f"<b style='color:#88ccff'>{proposal['role']}</b>"))
        # [2026-10 신설] 판매 사유(외국인 정원 초과 등) 표시.
        if proposal.get("reasons"):
            from game_engine import _SALE_PUSH_REASON_TEXT
            _rs = [(_SALE_PUSH_REASON_TEXT.get(r) or "") for r in proposal.get("reasons") or []]
            _rs = [x for x in _rs if x]
            if _rs:
                _rl = QLabel("<span style='color:#cc9966;font-size:11px'>" + "<br>".join(_rs) + "</span>")
                _rl.setWordWrap(True)
                cl.addWidget(_rl)
        body.addWidget(card, 3)

        interest = proposal.get("interest_teams") or []
        if interest:
            ibox = QFrame(); ibox.setObjectName("dlgCard")
            il = QVBoxLayout(ibox); il.setContentsMargins(10, 10, 10, 10); il.setSpacing(3)
            # [2026-12-11 신민용 확정] 장식용 무작위 목록 → 같은 적합성(역할 대기·전력외 제외 등)을 통과한 다른 구매 희망 구단.
            il.addWidget(QLabel("<span style='color:#888;font-size:11px'>다른 구매 희망 구단</span>"))
            for name in interest:
                # [2026-10 버그수정] 관심 구단이 팀 정보 dict로 바뀐 뒤(2026-08) 화면엔 dict 문자열이 그대로 찍혔다.
                if isinstance(name, dict):
                    _irole = name.get("role") or ""
                    name = f"{name.get('flag', '')} {name.get('team_name', '')}".strip() + (f" ({_irole})" if _irole else "")
                nl = QLabel(f"· {name}")
                nl.setStyleSheet("color:#999;font-size:11px;")
                il.addWidget(nl)
            il.addStretch()
            body.addWidget(ibox, 1)

        root.addLayout(body)

        note = QLabel(("※ 수락하면 이번 시즌 구간이 시작될 때(상반기 시작 주차) 이적합니다. "
                        if proposal.get("quota") else "※ 수락하면 시즌이 끝난 뒤 실제로 이적합니다. ")
                       + "조건 협상은 할 수 없습니다.")
        note.setStyleSheet("color:#666;font-size:11px;")
        note.setWordWrap(True)
        root.addWidget(note)

        btn_row = QHBoxLayout(); btn_row.setSpacing(8)
        btn_accept = QPushButton("✅ 수락"); btn_accept.setObjectName("dlgOk")
        btn_reject = QPushButton("❌ 거절"); btn_reject.setObjectName("dlgNo")
        btn_row.addWidget(btn_accept, 1); btn_row.addWidget(btn_reject, 1)
        root.addLayout(btn_row)

        def _accept():
            accept_sale_push_proposal()
            dlg.accept()
            if self.main_win:
                self.main_win.refresh_all()

        def _reject():
            reject_sale_push_proposal()
            dlg.accept()
            if self.main_win:
                self.main_win.refresh_all()

        btn_accept.clicked.connect(_accept)
        btn_reject.clicked.connect(_reject)
        dlg.exec()
        dlg.deleteLater()

    def _show_high_value_sale(self, hv) -> bool:
        """[2026-11-20 신설, 신민용+GPT 확정 — 고가 매각 검토] 판매추진 창과 같은 모양으로 "구단 매각 제안"을
        보여준다. 판매추진(구단이 정리하려고 압박)과 달리 좋은 금액이 와서 의사를 묻는 것 — 거절해도 불이익이
        없고, 창을 그냥 닫아도 거절과 같다. 반환 True = 수락(이적 예약됨)."""
        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame
        from game_engine import accept_high_value_sale, reject_high_value_sale

        dlg = QDialog(self)
        dlg.setWindowTitle("💰 구단 매각 제안")
        dlg.setMinimumWidth(440)
        dlg.setStyleSheet(_DIALOG_STYLE)
        root = QVBoxLayout(dlg)
        root.setContentsMargins(18, 16, 18, 16); root.setSpacing(10)

        hdr = QLabel("💰 좋은 제안이 왔습니다 — 구단은 매각할 의향이 있습니다")
        hdr.setObjectName("dlgHeader")
        hdr.setWordWrap(True)
        root.addWidget(hdr)

        card = QFrame(); card.setObjectName("dlgCard")
        cl = QVBoxLayout(card); cl.setContentsMargins(14, 12, 14, 12); cl.setSpacing(5)
        cl.addWidget(QLabel(
            f"<b style='color:#fff;font-size:14px'>{hv.get('flag', '')} {hv.get('team_name', '')}</b>"))
        cl.addWidget(QLabel(
            f"<span style='color:#bbb'>{hv.get('league_name', '')} ({hv.get('country', '')}, "
            f"{hv.get('tier', '?')}부)</span>"))
        _add_team_detail_btn(cl, dlg, hv.get("team_id"), hv.get("team_name"))   # [2026-12-01]
        cl.addWidget(QLabel(""))
        _info = hv.get("_hv") or {}
        _ratio = _info.get("ratio")
        _ratio_txt = (f"  <span style='color:#888;font-size:11px'>(시장가의 {_ratio:.2f}배)</span>"
                      if isinstance(_ratio, (int, float)) else "")
        cl.addWidget(QLabel(
            f"<span style='color:#bbb'>이적료</span>  "
            f"<b style='color:#ffcc33'>{fmt_money(hv.get('transfer_fee', 0))}</b>{_ratio_txt}"))
        cl.addWidget(QLabel(
            f"<span style='color:#bbb'>제시 연봉</span>  "
            f"<b style='color:#00cc66'>{fmt_money(hv.get('salary', 0))} / 년</b>"))
        if hv.get("contract_years"):
            cl.addWidget(QLabel(
                f"<span style='color:#bbb'>계약 기간</span>  "
                f"<b style='color:#fff'>{hv['contract_years']}년</b>"))
        if hv.get("role"):
            cl.addWidget(QLabel(
                f"<span style='color:#bbb'>역할</span>  "
                f"<b style='color:#88ccff'>{hv['role']}</b>"))
        root.addWidget(card)

        note = QLabel("※ 구단이 당신을 내보내려는 것이 아니라, 좋은 금액이 와서 의사를 묻는 것입니다. "
                      "거절해도 불이익은 없고, 이어서 이번 오퍼 목록을 평소처럼 볼 수 있습니다. "
                      "수락하면 다음 이동 시점에 이적합니다.")
        note.setStyleSheet("color:#888;font-size:11px;")
        note.setWordWrap(True)
        root.addWidget(note)

        btn_row = QHBoxLayout(); btn_row.setSpacing(8)
        btn_accept = QPushButton("✅ 이적하겠습니다"); btn_accept.setObjectName("dlgOk")
        btn_reject = QPushButton("❌ 남겠습니다"); btn_reject.setObjectName("dlgNo")
        btn_row.addWidget(btn_accept, 1); btn_row.addWidget(btn_reject, 1)
        root.addLayout(btn_row)

        result = {"accepted": False}

        def _accept():
            result["accepted"] = bool(accept_high_value_sale(hv))
            dlg.accept()

        btn_accept.clicked.connect(_accept)
        btn_reject.clicked.connect(dlg.reject)
        dlg.exec()
        dlg.deleteLater()
        if not result["accepted"]:
            reject_high_value_sale(hv)   # 거절·창 닫기 모두 같은 처리(불이익 없음)
        return result["accepted"]

    def _do_transfer_request(self):
        """[2026-11-21 재설계] 이적 요청 창 — 임대 창과 같은 형식(상태 표시 + 제출). 규칙은 엔진 그대로."""
        from ui.transfer_request_window import TransferRequestDialog
        dlg = TransferRequestDialog(self, _DIALOG_STYLE)
        dlg.exec()
        dlg.deleteLater()
        if self.main_win:
            self.main_win.refresh_all()

    def _do_position(self):
        """[2026-12-25 신설] 내 포지션 창 — 익힐 자리·숙련도·기용 희망. 규칙은 엔진(subpos/my_subpos.py) 그대로."""
        from ui.my_position_window import MyPositionDialog
        dlg = MyPositionDialog(self, _DIALOG_STYLE)
        dlg.exec()
        dlg.deleteLater()
        if self.main_win:
            self.main_win.refresh_all()

    def _do_loan(self):
        """[2026-10 신설] 임대 버튼 — 임대 희망 제출, 구단 제안·오퍼·예약 상태 확인."""
        from ui.loan_window import LoanDialog
        dlg = LoanDialog(self, _DIALOG_STYLE, "status")
        dlg.exec()
        dlg.deleteLater()
        if self.main_win:
            self.main_win.refresh_all()

    def _show_club_loan_proposal(self, p, force=False):
        """[2026-10 신설] 구단 임대 추진 제안 팝업 — 제안(만든 주차)마다 한 번만 자동으로 뜬다."""
        try:
            _prop = json.loads(p.get("club_loan_proposal_json") or "{}")
        except Exception:
            return
        _key = tuple(_prop.get("made") or ())
        if not force and getattr(self, "_club_loan_popup_seen", None) == _key:
            return
        self._club_loan_popup_seen = _key
        from ui.loan_window import LoanDialog
        dlg = LoanDialog(self, _DIALOG_STYLE, "club")
        dlg.exec()
        dlg.deleteLater()
        if self.main_win:
            self.main_win.refresh_all()

    def _show_loan_buy_proposal(self, p):
        """[2026-10 신설, 신민용 확정] 임대처가 임대 성과를 보고 완전 영입을
        제안한다. 판매추진 창과 같은 형식(조건 협상 없음, 수락/거절만) —
        수락하면 시즌 종료 때 원 소속팀 복귀 대신 이 팀과 새 계약을 맺는다."""
        raw = p.get("loan_buy_proposal_json") or ""
        if not raw:
            return
        import json as _json
        try:
            proposal = _json.loads(raw)
        except Exception:
            return

        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame
        from game_engine import accept_loan_buy_proposal, reject_loan_buy_proposal

        dlg = QDialog(self)
        dlg.setWindowTitle("🔄 완전 이적 제안")
        dlg.setMinimumWidth(420)
        dlg.setStyleSheet(_DIALOG_STYLE)
        root = QVBoxLayout(dlg)
        root.setContentsMargins(18, 16, 18, 16); root.setSpacing(10)

        hdr = QLabel("🔄 임대처가 완전 영입을 원합니다")
        hdr.setObjectName("dlgHeader")
        root.addWidget(hdr)

        card = QFrame(); card.setObjectName("dlgCard")
        cl = QVBoxLayout(card); cl.setContentsMargins(14, 12, 14, 12); cl.setSpacing(5)
        cl.addWidget(QLabel(
            f"<b style='color:#fff;font-size:14px'>{proposal.get('flag', '')} {proposal['team_name']}</b>"))
        cl.addWidget(QLabel(
            f"<span style='color:#bbb'>{proposal['league_name']} ({proposal['country']}, "
            f"{proposal['tier']}부)</span>"))
        _add_team_detail_btn(cl, dlg, proposal.get("team_id"), proposal.get("team_name"))   # [2026-12-01]
        cl.addWidget(QLabel(
            f"<span style='color:#888;font-size:11px'>이번 임대 시즌: 평균평점 "
            f"{proposal.get('rating', 0):.1f} · 출전 {int(round(proposal.get('play_ratio', 0)*100))}%</span>"))
        cl.addWidget(QLabel(""))
        cl.addWidget(QLabel(
            f"<span style='color:#bbb'>제시 연봉</span>  "
            f"<b style='color:#00cc66'>{fmt_money(proposal['salary'])} / 년</b>"))
        _fee = proposal.get("transfer_fee", 0)
        cl.addWidget(QLabel(
            f"<span style='color:#bbb'>이적료</span>  "
            f"<b style='color:#ffcc33'>{fmt_money(_fee) if _fee else '없음(계약 만료)'}</b>  "
            f"<span style='color:#888;font-size:11px'>→ {proposal.get('parent_name', '')}</span>"))
        cl.addWidget(QLabel(
            f"<span style='color:#bbb'>계약 기간</span>  "
            f"<b style='color:#fff'>{proposal['contract_years']}년</b>"))
        root.addWidget(card)

        from player import my_loan as _ml
        _when = _ml.loan_end_text(p)
        note = QLabel(f"※ 수락하면 {_when} 원 소속팀으로 복귀하지 않고 이 팀으로 "
                      "완전 이적합니다. 거절하면 예정대로 복귀합니다.")
        note.setStyleSheet("color:#666;font-size:11px;")
        note.setWordWrap(True)
        root.addWidget(note)

        btn_row = QHBoxLayout(); btn_row.setSpacing(8)
        btn_accept = QPushButton("✅ 수락"); btn_accept.setObjectName("dlgOk")
        btn_reject = QPushButton("❌ 거절 (복귀)"); btn_reject.setObjectName("dlgNo")
        btn_row.addWidget(btn_accept, 1); btn_row.addWidget(btn_reject, 1)
        root.addLayout(btn_row)

        def _accept():
            accept_loan_buy_proposal()
            dlg.accept()
            if self.main_win:
                self.main_win.refresh_all()

        def _reject():
            reject_loan_buy_proposal()
            dlg.accept()
            if self.main_win:
                self.main_win.refresh_all()

        btn_accept.clicked.connect(_accept)
        btn_reject.clicked.connect(_reject)
        dlg.exec()
        dlg.deleteLater()

    def _show_forced_commit(self, forced):
        """[복수국적] 22세 프리시즌(1~3주) — 평생 뛸 대표팀 국적을 강제로 확정.
        본선 진출 여부와 무관하게 보유 국적 전부 중에서 선택.
        선택해도 보유 국적은 사라지지 않고, '대표로 뛰는 국적'만 정해진다.
        닫기·취소 불가 — 반드시 하나를 골라야 진행된다."""
        if getattr(self, "_forced_commit_open", False):
            return
        self._forced_commit_open = True
        from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QLabel,
                                      QPushButton, QFrame)
        import intl_engine

        opts = forced.get("options", [])

        dlg = QDialog(self)
        dlg.setWindowTitle("🌍 국가대표 국적 확정")
        dlg.setMinimumWidth(420)
        dlg.setStyleSheet(_DIALOG_STYLE)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 16); lay.setSpacing(10)

        hdr = QLabel("🌍 국가대표 국적 확정 (만 22세)"); hdr.setObjectName("dlgHeader")
        lay.addWidget(hdr)

        nat_list = " / ".join(f"{o.get('flag','')}{o['nat']}" for o in opts)
        info = QLabel(
            f"<span style='color:#ddd; font-size:14px'>"
            f"만 22세가 되어 <b style='color:#ffcc66'>평생 뛸 국가대표 국적</b>을 "
            f"확정할 때입니다.<br><br>"
            f"보유 국적: <b style='color:#ffcc66'>{nat_list}</b><br><br>"
            f"이 중 어느 나라 대표로 뛸지 고르세요. "
            f"(본선 진출과 무관하게 선택 가능)<br>"
            f"<b style='color:#ff8866'>한 번 정하면 평생 그 나라 대표로만</b> 뛰게 됩니다.<br>"
            f"<span style='color:#88cc88'>※ 선택해도 보유 국적은 사라지지 않습니다.</span></span>")
        info.setWordWrap(True)
        card = QFrame(); card.setObjectName("dlgCard")
        cl = QVBoxLayout(card); cl.setContentsMargins(14, 12, 14, 12)
        cl.addWidget(info)
        lay.addWidget(card)

        def _do_commit(nat):
            intl_engine.commit_nationality(nat)
            dlg.accept()
            # [2026-08 버그수정] _show_nat_choice의 _do_choice와 동일한 이유로,
            # dlg가 완전히 닫힌 뒤에 토스트·refresh를 실행하도록 한 박자 늦춘다.
            def _after_close():
                show_toast(self, f"🌍 {nat} 대표로 국적을 확정했습니다!", "#1a4d8f", 2000)
                if self.main_win: self.main_win.refresh_all()
            QTimer.singleShot(0, _after_close)

        # 국적 수만큼 버튼을 세로로 쌓아 글자 잘림/창 크기 문제 방지
        for opt in opts:
            b = QPushButton(f"✅ {opt.get('flag','')} {opt['nat']} 대표로 뛰겠습니다")
            b.setObjectName("dlgChoice")
            b.clicked.connect(lambda _=False, n=opt["nat"]: _do_commit(n))
            lay.addWidget(b)

        # 닫기·취소 불가 (반드시 선택)
        dlg.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        dlg.exec()
        dlg.deleteLater()
        self._forced_commit_open = False

    def _show_nat_choice(self, pend):
        """[복수국적] 본선 진출국 대표팀 발탁 제안 팝업.
        - 진출국 1개: 그 나라로 뛸지 예/아니오 확인
        - 진출국 2~3개: 어느 나라로 뛸지 선택 (+ 이번엔 거절)
        선택해서 '예/국가'를 누르면 그 나라로 영구 고정(A매치 출전 = cap-tie)된다.
        거절하면 이번 대회만 출전하지 않고, 다음 대회에서 다시 제안된다."""
        # 이미 팝업이 떠 있으면 중복 생성 방지 (refresh가 여러 번 불려도 1개만)
        if getattr(self, "_nat_choice_open", False):
            return
        self._nat_choice_open = True
        from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout,
                                      QLabel, QPushButton, QFrame)
        import intl_engine

        opts = pend.get("options", [])
        single = (len(opts) == 1)
        # [2026-10 U-23 올림픽] 올림픽 발탁은 국적을 고정하지 않는다 — 안내 문구를 바꾼다.
        _OLY_K = ("oly_qual", "olympic")
        _oly_flags = [o.get("kind") in _OLY_K for o in opts]
        _all_oly = bool(opts) and all(_oly_flags)
        _any_oly = any(_oly_flags)
        _OLY_NOTE = ("<b style='color:#C0C0C0'>🏅 U-23 올림픽 출전은 국적을 고정하지 않습니다.</b><br>"
                     "성인 대표팀 국적 선택은 그대로 열려 있습니다.<br>"
                     "<span style='color:#aaa'>다만 같은 올림픽 안에서는 예선에서 뛴 나라로 본선도 뜁니다.<br>"
                     "이미 성인 A매치로 국적이 고정됐다면 그 나라 올림픽에만 나갈 수 있습니다.</span>")

        dlg = QDialog(self)
        dlg.setWindowTitle("🏅 U-23 올림픽 대표팀 발탁" if _all_oly else "🌍 대표팀 발탁")
        dlg.setMinimumWidth(400)
        dlg.setStyleSheet(_DIALOG_STYLE)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18,16,18,16); lay.setSpacing(10)

        hdr = QLabel(f"{'🏅' if _all_oly else '🌍'} {pend['name']} 대표팀 발탁"); hdr.setObjectName("dlgHeader")
        lay.addWidget(hdr)

        if single and _all_oly:
            opt = opts[0]
            info = QLabel(
                f"<span style='color:#ddd; font-size:14px'>"
                f"<b style='color:#C0C0C0; font-size:16px'>{opt.get('flag','')} {opt['nat']}</b> "
                f"U-23 올림픽 대표팀에서 발탁을 제안합니다.<br><br>"
                f"이 나라로 올림픽에 나가겠습니까?<br>{_OLY_NOTE}<br>"
                f"<span style='color:#aaa'>선택하면 선발 결과가 공개됩니다.</span></span>")
        elif _all_oly:
            nat_list = " / ".join(f"{o.get('flag','')}{o['nat']}" for o in opts)
            info = QLabel(
                f"<span style='color:#ddd; font-size:14px'>"
                f"여러 나라의 U-23 올림픽 대표팀이 당신을 원합니다.<br>"
                f"<b style='color:#C0C0C0'>{nat_list}</b><br><br>"
                f"어느 나라로 올림픽에 나갈지 선택하세요.<br>{_OLY_NOTE}<br>"
                f"<span style='color:#aaa'>선택하면 선발 결과가 공개됩니다.</span></span>")
        elif single:
            opt = opts[0]
            info = QLabel(
                f"<span style='color:#ddd; font-size:14px'>"
                f"<b style='color:#ffcc66; font-size:16px'>{opt.get('flag','')} {opt['nat']}</b> "
                f"대표팀에서 발탁을 제안합니다.<br><br>"
                f"이 나라로 국가대표 경기를 뛰겠습니까?<br>"
                f"<b style='color:#ff8866'>한 번 출전하면 그 나라로 영구 고정</b>되어<br>"
                f"다른 나라 대표로는 뛸 수 없습니다.<br>"
                f"<span style='color:#aaa'>선택하면 선발·예선 결과가 공개됩니다.</span>"
                f"<br><span style='color:#88cc88'>※ 보유 국적 자체는 사라지지 않습니다.</span></span>")
        else:
            nat_list = " / ".join(f"{o.get('flag','')}{o['nat']}" for o in opts)
            info = QLabel(
                f"<span style='color:#ddd; font-size:14px'>"
                f"여러 나라가 당신을 대표로 원합니다.<br>"
                f"<b style='color:#ffcc66'>{nat_list}</b><br><br>"
                f"어느 대표팀으로 뛸지 선택하세요.<br>"
                f"<b style='color:#ff8866'>한 번 출전하면 그 나라로 영구 고정</b>됩니다.<br>"
                f"<span style='color:#aaa'>선택하면 선발·예선 결과가 공개됩니다.</span>"
                f"<br><span style='color:#88cc88'>※ 보유 국적 자체는 사라지지 않습니다.</span>"
                + (f"<br><br>{_OLY_NOTE}<br><span style='color:#aaa'>(🏅 표시 선택지)</span>" if _any_oly else "")
                + "</span>")
        info.setWordWrap(True)
        card = QFrame(); card.setObjectName("dlgCard")
        cl = QVBoxLayout(card); cl.setContentsMargins(14,12,14,12)
        cl.addWidget(info)
        lay.addWidget(card)

        def _do_choice(opt):
            # [복수대륙컵] 선택한 옵션의 대회로 출전. 옵션에 tournament_id가
            #   있으면 그것을(각 대륙컵), 없으면 pend 대표 tid를 사용(구버전 호환).
            #
            # [2026-08 근본 수정, 신민용 리포트: "확인 눌러도 여전히 흰 창이
            # 여러 개 뜬다"] 진짜 원인 — intl_engine.choose_national_team()이
            # dlg.accept()보다도 먼저, 이 버튼 클릭 핸들러 안에서 곧바로
            # _enrich_countries()(대륙 전체 국가, 많으면 50~200개국 OVR
            # 재계산)를 동기 호출했다. 즉 지금 열려 있는 다이얼로그가 아직
            # 화면에서 안 닫힌 상태로 UI 스레드가 한참 막혀 있었고, 그 와중에
            # 대기 커서 + processEvents()로 페인트를 억지로 흘려보내려 하니
            # 다이얼로그들이 절반만 그려진 채 열렸다 닫혔다 하는 것처럼(흰
            # 빈 창 여러 개) 보였다 — WaitCursor/processEvents()는 증상만
            # 가릴 뿐 이 블로킹 자체를 없애지 못했다.
            #
            # 고침: 무거운 계산(choose_national_team)을 버튼 클릭 핸들러
            # 안에서 곧바로 부르지 않는다. ①dlg.accept()로 지금 창부터
            # 완전히 닫고 → ②QTimer.singleShot(0, ...)으로 "다음 이벤트
            # 루프 틱"에 무거운 계산을 실행 → ③계산이 끝난 뒤 다시
            # QTimer.singleShot(0, ...)으로 결과 다이얼로그를 연다. 각
            # 단계 사이에 실제 창닫기/그리기가 이벤트 루프를 한 번씩
            # 거치도록 강제해서, 두 모달이 화면 위에서 겹치거나 덜 그려진
            # 채 남는 상황 자체를 없앤다(재진입 없이 순서대로 처리).
            #
            # [참고] 같은 다이얼로그 그룹의 다른 두 곳(_show_forced_commit.
            # _do_commit → commit_nationality, _do_decline/_do_decline_option
            # → decline_national_team*)은 둘 다 update_player() 한 번 +
            # 가벼운 기록 저장뿐이라 이 문제가 없다 — 무거운 호출이 있는
            # 여기만 이렇게 단계를 나눠야 한다.
            tid = opt.get("tournament_id", pend["tournament_id"])
            nat = opt["nat"]
            dlg.accept()

            def _run_heavy_choice():
                from PyQt6.QtWidgets import QApplication
                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
                try:
                    res = intl_engine.choose_national_team(tid, nat)
                finally:
                    QApplication.restoreOverrideCursor()

                def _after_close():
                    if res:
                        self._show_callup_result(nat, res)
                    if self.main_win:
                        self.main_win.refresh_all()
                QTimer.singleShot(0, _after_close)

            QTimer.singleShot(0, _run_heavy_choice)

        def _do_decline():
            # [단일 후보 전용] 후보가 1개뿐일 때의 "아니오" — 그 대회 전체를 닫는다.
            intl_engine.decline_national_team(pend["tournament_id"])
            dlg.accept()
            _nat_str = "/".join(o["nat"] for o in opts)
            # [2026-08 버그수정] 위 _do_choice와 동일한 이유로, dlg가 완전히
            # 닫힌 뒤에 토스트·refresh를 실행하도록 한 박자 늦춘다.
            def _after_close():
                show_toast(self, f"🚫 {_nat_str} 발탁을 거절했습니다 (기록에 남음)",
                           "#aa6633", 2000)
                if self.main_win: self.main_win.refresh_all()
            QTimer.singleShot(0, _after_close)

        # [2026-08 재설계, 신민용 요청: "그레나다에서 아니요를 누르면 그
        # 나라 버튼만 회색으로 비활성화되고, 나머지 나라는 같은 창에 그대로
        # 남아있어야 한다 — 마지막 하나까지 전부 아니오면 그때 창이
        # 닫히는 거고, 그 전에 어느 쪽이든 예를 누르면 그 나라가 선택되는
        # 거다"] 예전엔 "아니오" 한 번마다 dlg.accept()로 창을 통째로 닫고
        # 남은 후보만으로 새 다이얼로그를 재귀적으로 다시 띄웠다 — 동작은
        # 맞았지만 화면상 매번 새 창이 뜨는 것처럼 보였다. 이제 버튼 쌍을
        # opt_buttons에 보관해두고, "아니오"를 누르면 그 나라의 버튼 쌍만
        # 그 자리에서 비활성화(회색 처리)한다 — 창은 안 닫힌다. 남은 후보가
        # 하나도 없을 때만(전부 아니오) 실제로 창을 닫는다.
        opt_buttons = {}

        def _do_decline_option(opt):
            tid = opt.get("tournament_id", pend["tournament_id"])
            intl_engine.decline_national_team_option(tid, opt["nat"])
            show_toast(self, f"🚫 {opt['nat']} 발탁을 거절했습니다 (기록에 남음)",
                       "#aa6633", 1800)
            pair = opt_buttons.get(opt["nat"])
            if pair:
                for b in pair:
                    b.setEnabled(False)
                    b.setStyleSheet("color:#777; background-color:#2a2a2a;")
            remaining = intl_engine.get_pending_choice()
            if not remaining:
                # 마지막 후보까지 전부 거절됐으면 그제서야 창을 닫는다.
                dlg.accept()
                # [2026-08 버그수정] 위와 동일한 이유로 refresh를 한 박자 늦춘다.
                if self.main_win:
                    QTimer.singleShot(0, self.main_win.refresh_all)

        btn_row = QHBoxLayout(); btn_row.setSpacing(8)
        if single:
            opt = opts[0]
            b_yes = QPushButton(f"✅ 예, {opt['nat']}로 뛰겠습니다")
            b_yes.setObjectName("dlgChoice")
            b_yes.clicked.connect(lambda _=False, o=opt: _do_choice(o))
            b_no = QPushButton("❌ 아니오 (보류)")
            b_no.setObjectName("dlgNo")
            b_no.clicked.connect(lambda _=False: _do_decline())
            btn_row.addWidget(b_yes, 2); btn_row.addWidget(b_no, 1)
            lay.addLayout(btn_row)
        else:
            # [2026-08 변경] 나라마다 독립된 "예/아니오" 쌍으로 표시 —
            # 하나를 "예" 하면 choose_national_team이 같은 해 나머지 대회를
            # 이미 자동으로 닫아주고(기존 로직), 하나를 "아니오" 하면 그
            # 나라 버튼 쌍만 이 자리에서 회색으로 비활성화되고 나머지는
            # 그대로 같은 창에 남는다(위 _do_decline_option).
            for opt in opts:
                _comp = opt.get("competition", "")
                _label = f"{opt.get('flag','')} {opt['nat']}"
                if _comp:
                    _label += f" ({_comp})"
                col = QFrame(); col_l = QVBoxLayout(col)
                col_l.setContentsMargins(0,0,0,0); col_l.setSpacing(4)
                _o_oly = opt.get("kind") in _OLY_K        # [2026-10] 올림픽 선택지는 🏅 + 은색
                if _o_oly:
                    _label = f"🏅 {_label}"
                nat_lbl = QLabel(_label); nat_lbl.setWordWrap(True)
                nat_lbl.setStyleSheet("color:#C0C0C0; font-weight:bold;" if _o_oly
                                      else "color:#ffcc66; font-weight:bold;")
                col_l.addWidget(nat_lbl)
                pair = QHBoxLayout(); pair.setSpacing(4)
                b_yes = QPushButton("✅ 예")
                b_yes.setObjectName("dlgChoice")
                b_yes.clicked.connect(lambda _=False, o=opt: _do_choice(o))
                b_no = QPushButton("❌ 아니오")
                b_no.setObjectName("dlgNo")
                b_no.clicked.connect(lambda _=False, o=opt: _do_decline_option(o))
                pair.addWidget(b_yes); pair.addWidget(b_no)
                col_l.addLayout(pair)
                btn_row.addWidget(col, 1)
                opt_buttons[opt["nat"]] = (b_yes, b_no)
            lay.addLayout(btn_row)

        # 선택을 강제 (닫기 버튼 비활성 — 예/아니오/거절 중 하나는 눌러야 함)
        dlg.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        dlg.exec()
        dlg.deleteLater()
        self._nat_choice_open = False

    def _show_callup_result(self, nat, res):
        """[복수국적] 대표 선택 직후 결과를 '순서대로' 공개하는 다이얼로그.
        순서:  ① 국가 선택(어느 나라에 도전할지)  →  ② 국가대표 선발 여부
        →  ③ 예선 통과/본선 진출.
        ①은 스쿼드 확정이 아니라 "이번엔 이 나라 쪽으로 도전한다"는
        선택일 뿐이고, 실제 승선 여부는 ②에서 갈린다(미선발일 수 있음).
        선택한 뒤에야 선발·예선 결과가 단계적으로 드러난다."""
        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton, QFrame

        _rs = res.get("result", "")
        _kind = res.get("kind", "")
        _oly = _kind in ("oly_qual", "olympic")     # [2026-10 U-23 올림픽]
        # [2026-08 버그수정, 신민용 리포트: "유로 예선 관련 국제전 표시가
        # 이상하다"] 같은 wc_qual-only 필터 버그 — 유로 예선(cont_qual)으로
        # 선발됐을 때도 "본선 진출!"이 아니라 "예선 소집!"으로 떠야 한다.
        _is_qual = (_kind in ("wc_qual", "cont_qual", "oly_qual"))
        # 각 단계 라인 구성 (결과에 따라 ②③ 색/내용 분기)
        # [버그 수정] line1이 "확정했습니다"라고 단독으로 뜨는 순간, 아직
        # 실제 선발 여부(line2)가 공개되기도 전인데 마치 대표팀 승선이
        # 이미 확정된 것처럼 읽혔다. 실제로는 복수 국적 중 "이번엔 이
        # 나라 쪽으로 도전해보겠다"를 고른 것뿐이고, 진짜 확정(선발 여부)
        # 은 바로 다음 줄(line2)에서 갈린다 — "확정이라 뜨면 헷갈린다"는
        # 지적 그대로. "확정" 대신 "선택"으로 바꿔서 이건 후보 등록일
        # 뿐임을 분명히 한다.
        line1 = f"🏳️ <b style='color:#ffcc66'>{nat}</b> 대표팀에 도전합니다."
        if _rs == "미선발":
            line2 = f"📋 <span style='color:#ff8866'>국가대표 미선발</span> — 이번엔 부름을 받지 못했습니다."
            line3 = ""
        elif _rs == "예선탈락":
            line2 = f"📣 <span style='color:#88cc88'>국가대표 선발!</span>"
            line3 = f"📋 <span style='color:#ff8866'>…하지만 {nat}은(는) 예선 탈락</span> — 이번 대회 출전 없음."
        elif _rs == "선발":
            line2 = f"📣 <span style='color:#88cc88'>국가대표 선발!</span>"
            if _is_qual:
                line3 = f"🌏 <span style='color:#66ccff'>{nat} 예선 소집!</span> — 예선 조별리그에 출전합니다."
            else:
                line3 = f"🌍 <span style='color:#66ccff'>{nat} 본선 진출!</span> — 조별리그에 소집됩니다."
        else:
            line2 = ""; line3 = ""
        if _oly:
            # [2026-10] 올림픽 — 은색·🏅, 후보 탈락 구분, 국적 고정 없음 안내.
            line1 = f"🏳️ <b style='color:#C0C0C0'>{nat}</b> U-23 올림픽 대표팀에 도전합니다."
            if _rs == "미선발":
                line2 = ("📋 <span style='color:#ff8866'>U-23 올림픽 대표팀 후보 탈락</span> — 최종 18명에 들지 못했습니다."
                         if res.get("reserve") else
                         "📋 <span style='color:#ff8866'>U-23 올림픽 대표팀 미선발</span> — 이번엔 부름을 받지 못했습니다.")
                line3 = ""
            elif _rs == "예선진출실패":
                line2 = f"📋 <span style='color:#ff8866'>{nat}은(는) 올림픽 예선 진출 실패</span> — 이번 올림픽 출전 없음."
                line3 = ""
            elif _rs == "선발":
                line2 = "📣 <span style='color:#88cc88'>U-23 올림픽 대표팀 선발!</span>"
                line3 = (f"🏅 <span style='color:#C0C0C0'>{nat} 올림픽 예선 소집!</span> — 예선 조별리그에 출전합니다."
                         if _is_qual else
                         f"🏅 <span style='color:#C0C0C0'>{nat} 올림픽 본선 출전!</span> — 조별리그에 소집됩니다.")
            line3 = (line3 + "<br><br>" if line3 else "") + \
                "<span style='color:#aaa'>※ 올림픽 출전은 국적을 고정하지 않습니다.</span>"

        dlg = QDialog(self)
        dlg.setWindowTitle("🏅 U-23 올림픽 대표팀 발탁 결과" if _oly else "🌍 대표팀 발탁 결과")
        dlg.setMinimumWidth(400)
        dlg.setStyleSheet(_DIALOG_STYLE)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 16); lay.setSpacing(10)

        hdr = QLabel("🏅 U-23 올림픽 대표팀 발탁 결과" if _oly else "🌍 대표팀 발탁 결과"); hdr.setObjectName("dlgHeader")
        lay.addWidget(hdr)

        body = "<br><br>".join(x for x in (line1, line2, line3) if x)
        info = QLabel(f"<span style='color:#ddd; font-size:14px'>{body}</span>")
        info.setWordWrap(True)
        card = QFrame(); card.setObjectName("dlgCard")
        cl = QVBoxLayout(card); cl.setContentsMargins(14, 12, 14, 12)
        cl.addWidget(info)
        lay.addWidget(card)

        btn = QPushButton("확인"); btn.setObjectName("dlgChoice")
        btn.clicked.connect(dlg.accept)
        lay.addWidget(btn)
        dlg.exec()
        dlg.deleteLater()

    def _do_toggle_offers(self):
        """오퍼 알림 ON/OFF 토글. 팀 입단(무소속 강제 입단)에는 영향 없음."""
        p = get_player()
        if not p: return
        from game_engine import update_player
        cur = bool(p.get("offers_enabled", 1))
        new_val = 0 if cur else 1
        update_player(offers_enabled=new_val)
        if new_val:
            show_toast(self, "🔔 오퍼 알림을 켰습니다", "#006622", 1500)
        else:
            msg = "🔕 오퍼 알림을 껐습니다  (팀 입단은 계속 가능)"
            show_toast(self, msg, "#666666", 2000)
        if self.main_win: self.main_win.refresh_all()

    def _do_toggle_sale_push(self):
        """판매추진 ON/OFF 토글. 꺼도 매우 심각한 상황(4개+ 조건 겹침)에서는
        구단이 최종 결정을 내릴 수 있다 — 설계 확정 사항, 토글로 완전히
        막을 수 있는 건 아니다."""
        p = get_player()
        if not p: return
        from game_engine import update_player
        cur = bool(p.get("allow_club_sale_push", 1))
        new_val = 0 if cur else 1
        update_player(allow_club_sale_push=new_val)
        if new_val:
            show_toast(self, "🏟 구단 판매 추진을 허용합니다", "#006622", 1500)
        else:
            show_toast(self, "🏟 구단 판매 추진을 억제합니다  (단, 매우 심각한 상황에선 최종 결정 가능)",
                      "#666666", 2500)
        if self.main_win: self.main_win.refresh_all()

    def _do_toggle_loan_push(self):
        """[2026-10 신설] 임대추진 ON/OFF 토글. OFF여도 구단은 임대를 추진하고, 그 제안은
        창 없이 자동 거부된다(정리 목적이면 직접 거부와 같은 출전 불이익). 이미 떠 있는
        제안은 그대로 남아 직접 답해야 한다."""
        p = get_player()
        if not p: return
        from game_engine import update_player
        cur = bool(p.get("allow_club_loan_push", 1))
        new_val = 0 if cur else 1
        update_player(allow_club_loan_push=new_val)
        if new_val:
            show_toast(self, "🔄 구단 임대 제안을 받습니다", "#006622", 1500)
        else:
            show_toast(self, "🔄 구단 임대 제안을 자동으로 거절합니다  (정리 목적이면 출전 불이익)",
                      "#666666", 2500)
        if self.main_win: self.main_win.refresh_all()

    def _do_toggle_nat_auto_decline(self):
        """[2026-08 신설] 국대 발탁 자동거절 ON/OFF 토글.
        ON이면 대표팀 발탁 제안(Yes/No 팝업)이 뜨지 않고 자동으로 거절
        처리된다 — _auto_decline_all_pending과 동일한 경로(decline_national_team)를
        타므로 커리어 기록에도 정상적으로 '발탁 거절'로 남는다."""
        p = get_player()
        if not p: return
        from game_engine import update_player
        cur = bool(p.get("auto_decline_callup", 0))
        new_val = 0 if cur else 1
        update_player(auto_decline_callup=new_val)
        if new_val:
            show_toast(self, "🌍 국대 발탁을 앞으로 자동 거절합니다", "#666666", 2000)
            # 켜는 즉시 이미 대기 중인 발탁 제안이 있으면 곧바로 정리한다.
            import intl_engine
            self._auto_decline_all_pending(intl_engine)
        else:
            show_toast(self, "🌍 국대 발탁 제안을 다시 팝업으로 물어봅니다", "#006622", 2000)
        if self.main_win: self.main_win.refresh_all()

    def _nat_retire_last_toggle_year(self):
        """[2026-09 신설] database.nat_retirement_log에서 가장 최근 은퇴/
        복귀 토글이 있었던 연도(없으면 None) — refresh()의 버튼 활성화
        판정과 _do_toggle_nat_retire의 클릭 시점 이중 체크 둘 다 이
        함수 하나로 통일해서 기준이 어긋나지 않게 한다."""
        from database import get_conn
        conn = get_conn()
        row = conn.execute(
            "SELECT year FROM nat_retirement_log ORDER BY id DESC LIMIT 1").fetchone()
        conn.close()
        return row[0] if row else None

    def _do_toggle_nat_retire(self):
        """[2026-09 신설, 신민용 요청: "국대 발탁 자동거절 옆에 국대 은퇴
        버튼 — 누르면 커리어 성적에 국대 은퇴가 뜨고, 다시 끄면 국대 은퇴
        취소가 뜨게"] ON이면 국가대표에서 은퇴한 상태 — _do_toggle_nat_
        auto_decline과 같은 방식으로 대기 중인 발탁 제안을 곧바로 정리
        하지만, 그와 별도로 database.nat_retirement_log에 '은퇴'/'은퇴
        취소' 한 줄을 남긴다 — ui/career_window.py._intl_tab이 이 이력을
        그대로 보여준다. 실제 은퇴처럼 되돌릴 수 없게 하면 재미없다는
        판단에 따라 몇 번이든 다시 켜고 끌 수 있다(번복 자체가 정상 동작).

        [참고, 지금 당장 반영하는 건 아님] 이 토글이 쌓는 은퇴/복귀 이력은
        나중에 story_generator.py가 "은퇴했다가 복귀한 선수" 같은 서사를
        만들 때 쓸 수 있는 원재료다 — 스토리 쪽에 바로 연결하지는 않되,
        이런 용도로 재사용할 수 있다는 점만 염두에 둔다."""
        p = get_player()
        if not p: return
        from game_engine import update_player, get_state, add_log
        from database import get_conn
        st = get_state()
        year, week = st["current_year"], st["current_week"]
        # [2026-09 신설, 신민용 요청: "1년에 한 번만 누를 수 있게"] refresh()의
        # setEnabled(False)로 평소엔 버튼 자체가 안 눌리지만, 혹시 화면이
        # 아직 갱신되기 전에 연속 클릭되는 경우까지 막는 방어적 이중 체크.
        _last_year = self._nat_retire_last_toggle_year()
        if _last_year is not None and _last_year == year:
            show_toast(self, f"⚠ 국가대표 은퇴 상태는 1년에 한 번만 바꿀 수 있습니다 "
                              f"({year}년엔 이미 변경했습니다)", "#cc6600", 2200)
            return
        cur = bool(p.get("nat_retired", 0))
        new_val = 0 if cur else 1
        update_player(nat_retired=new_val)
        action = "은퇴" if new_val else "은퇴 취소"
        conn = get_conn()
        conn.execute("INSERT INTO nat_retirement_log(year, week, action) VALUES(?,?,?)",
                     (year, week, action))
        conn.commit()
        conn.close()
        if new_val:
            add_log(f"🏳 {year}년  국가대표 은퇴", "event", year, week)
            show_toast(self, "🏳 국가대표팀에서 은퇴했습니다 (커리어 기록에 남음)", "#666666", 2200)
            # 켜는 즉시 이미 대기 중인 발탁 제안이 있으면 곧바로 정리한다.
            import intl_engine
            self._auto_decline_all_pending(intl_engine)
        else:
            add_log(f"🏳 {year}년  국가대표 은퇴 취소 (복귀)", "event", year, week)
            show_toast(self, "🏳 국가대표 은퇴를 취소하고 복귀합니다", "#006622", 2200)
        if self.main_win: self.main_win.refresh_all()

    def _do_join(self):
        """소속 없음일 때만 수동 팀 입단 (프리시즌 1~3주차)."""
        p = get_player()
        if not p: return
        if int(p.get("pro_retired") or 0):   # [2026-12-20] 프로 은퇴 뒤에는 입단 창이 닫혀 있다
            show_toast(self, "⚠  프로 은퇴한 선수는 팀에 입단할 수 없습니다")
            return
        if p.get("current_team_id"):
            show_toast(self, "⚠  소속 팀이 있을 때는 오퍼를 기다리세요")
            return
        if p.get("vy_team_id"):          # [2026-12-04 유스 흐름 A] 유스 소속 중에는 팀 입단이 닫혀 있다
            show_toast(self, "⚠  유스 소속 중에는 프리시즌 1주차 오퍼 창에서 제안을 고르세요")
            return
        from game_engine import my_join_window_min_age as _eff_mja   # [2026-11-19 MY_AGE16_RULES]
        _min_join_age = _eff_mja(p)
        if p["age"] < _min_join_age:
            show_toast(self, f"⚠  {_min_join_age}살부터 팀에 입단할 수 있습니다")
            return
        self._join_used = True
        self.btn_join.setEnabled(False)
        # [2026-07 신설, 신민용 요청] 결정 전에 껐다 켰을 때 오퍼가 새로
        # 랜덤 생성되는(=재접속 리롤) 걸 막기 위해, 저장된 상태가 있으면
        # 그걸 그대로 복원해서 쓰고 없을 때만 새로 생성한다.
        from game_engine import load_pending_offer_state
        restore = load_pending_offer_state(kind="join")
        # [2026-07 버그수정, 신민용 리포트: "계약만료 이후 팀 입단할 때 왜
        # 아무것도 안떠?"] force=True — 이 창은 "🔔 오퍼 ON/OFF" 토글과
        # 무관하게 항상 떠야 한다(버튼 자체 툴팁에도 "팀 입단에는 영향
        # 없음"이라고 이미 써있었다). 토글을 꺼둔 채로 계약이 만료되면
        # 강제 입단 창인데도 오퍼가 0개로 떠서 "직접 지원" 슬롯만 덩그러니
        # 남는 문제가 있었다.
        offers = restore.get("offers", []) if restore else generate_offers(force=True)
        # [2026-12-04 ③] 가상 유스 오퍼·자기 구단 제안 — 성인 오퍼(표시 상한 16)와 따로 만들어 뒤에 붙인다(창에서도 별도 구역).
        if not restore:
            try:
                from youth.my_youth import generate_youth_offers
                offers = list(offers) + generate_youth_offers(adult=offers)   # [2026-12-05] 같은 구단은 성인 구역 오퍼 우선(구단당 1개)
            except Exception as _e:
                print(f"[유스 오퍼 생성 오류] {_e}")
        if restore:
            from game_engine import refresh_offer_rank_info
            refresh_offer_rank_info(offers)
        # [2026-07] 개수는 이제 함수 내부 고정값(자국10+타국6)이 결정
        from ui.offer_window import OfferWindow
        # 이 창은 소속 팀이 없을 때만 뜨므로(위에서 이미 체크) 첫 입단이든
        # 퇴출/계약종료 후 재입단이든 항상 강제 입단 모드로 띄운다.
        # force_select=False면 닫기로 그냥 빠져나갈 수 있는데, 그러면 입단할
        # 곳이 없는 채로 진행이 막히거나 강제 은퇴로 이어질 수 있다.
        # [2026-12-04 ③] 가상 유스 소속 선수는 고르지 않고 닫아도 된다(유스에 그대로 남는다).
        dlg = OfferWindow(offers, p.get("language","ko"), self,
                          title="🏟 팀 입단", force_select=not p.get("vy_team_id"), grid=True, apply_slots=4,
                          kind="join", restore_state=restore)
        self._offer_dlg = dlg
        # 모달로 띄워 다이얼로그가 열려 있는 동안 진행(next day)을 차단.
        # 비모달(show)이면 오퍼창을 띄운 채 시간을 더 진행시킨 뒤 수락할 수 있어
        # join_team이 엉뚱한 주차/시즌 기준으로 실행되는 정합성 버그가 생긴다.
        dlg.exec()
        # [전부 결렬 → 1년 훈련] 모든 오퍼가 결렬되어 입단할 곳이 없으면,
        #   이번 시즌은 입단 강제를 풀고 그대로 훈련하며 보낸다. (다음 해 재도전)
        if not dlg.chosen and getattr(dlg, "all_failed", False):
            self._skip_join_lock = True
            self._join_used = True
            self.btn_join.setEnabled(False)
            show_toast(self, "📅 모든 협상 결렬 — 올해는 입단을 보류하고 1년 더 훈련합니다.",
                       "#cc6600", 2200)
            if self.main_win: self.main_win.refresh_all()
            return
        if not dlg.chosen:
            # [2026-07 신설, 신민용 지적: "왜 닫기를 잠궈버렸어"] 팀을 안
            # 고르고 그냥 닫은 경우 — 오퍼 상태는 저장돼 있으니(dlg.reject()
            # 참고) 버튼을 다시 눌러 열면 완전히 같은 목록이 그대로 뜬다.
            self._join_used = False
            self.btn_join.setEnabled(True)
            return
        self._on_join_done(dlg)

    def _on_join_done(self, dlg):
        if dlg.chosen:
            # [2026-08 재수정, 신민용 리포트: "팀이 없을 때 입단해도 시즌
            # 시작 주차까지 기다려야 하는 건 이상하다 — 이건 원래 소속팀이
            # 있다가 다른 팀으로 옮기는 경우(오퍼 수락)에만 필요한
            # 지연이지, 무소속 상태에서 새로 입단하는 경우엔 지연시킬
            # 이유가 없다"] 이 핸들러(_on_join_done)는 btn_join
            # ("🏟 팀 입단") 클릭으로만 도달하는데, btn_join 자체가
            # setVisible(not has_team)이라 무소속일 때만 노출된다 — 즉
            # 여기 들어오는 시점엔 항상 current_team_id가 비어 있다.
            # 2026-08 1차 수정 때 "클럽월드컵 도중 소속이 바뀌면 오류날 수
            # 있다"는 이유로 이 흐름도 reserve_join_transfer(예약, 다음
            # 상/하반기 시작 주차에 실행)로 함께 바꿨는데, 그 사고 시나리오는
            # "이미 어느 팀 소속으로 그 팀의 진행 중인 대회에 참가하고
            # 있다가 다른 팀으로 갈아타는" 경우에만 해당한다 — 무소속
            # 상태에는애초에 내가 얽혀 있는 진행 중인 내 대회 참가 이력
            # 자체가 없으므로 즉시 입단해도 그 문제가 재발하지 않는다.
            # 그래서 무소속→입단은 join_team()을 즉시 호출(2026-08 이전
            # 원래 동작)하도록 되돌리고, 소속팀이 있는 상태에서 다른 팀
            # 오퍟를 받는 _on_auto_offer_done 쪽만 reserve_join_transfer
            # (시즌 시작 시점 반영)로 그대로 유지한다.
            # [2026-12-04 ③] 가상 유스 오퍼는 유스 소속만 바꾼다(프로 계약·커리어 기록 없음).
            if dlg.chosen.get("contract_kind") == "vyouth":
                from youth.my_youth import join_youth
                join_youth(dlg.chosen)
                if self.main_win: self.main_win.refresh_all()
                return
            from game_engine import join_team
            join_team(dlg.chosen["team_id"], dlg.chosen["salary"],
                      transfer_type="입단", offer=dlg.chosen)
            if self.main_win: self.main_win.refresh_all()

    def _show_youth_offer(self, week: int):
        """[2026-12-04 신설, 신민용 확정 — 유스 흐름 A] 가상 유스 소속 선수의 자동 오퍼 창(프리시즌 1주차, 구간당 1번).
        구역: ① 자기 구단 제안(1군 콜업·산하팀 승격 — 오퍼 ON/OFF와 무관) ② 성인 구단 오퍼 ③ 다른 유스팀 오퍼(②③은 오퍼 ON일 때만).
        직접 지원 칸은 무소속 입단 창과 같이 4칸. 고르지 않고 닫으면 유스에 그대로 남는다. 카드 난수는 offer_rng(공용 random 미사용)."""
        from game_engine import load_pending_offer_state
        from youth import my_youth as _MYV
        p = get_player()
        if not p or not _MYV.auto_window_due(p, week):
            return
        if self._auto_offer_shown:
            self._show_military_only()
            return
        _mil_due = self._military_card_due()
        _ext = bool(p.get("offers_enabled", 1))
        restore = load_pending_offer_state(kind="youth_offer")
        if restore:
            offers = restore.get("offers", [])
            if not _ext and any(o.get("_zone") != "vy_own" for o in offers):
                # 저장 뒤 오퍼를 껐으면 외부 제안 없이 새로(자기 구단 제안만) 연다.
                from game_engine import clear_pending_offer_state
                clear_pending_offer_state()
                restore = None
            else:
                from game_engine import refresh_offer_rank_info
                refresh_offer_rank_info(offers)
        if not restore:
            offers = _MYV.auto_window_offers(p, external=_ext)
            if not offers:
                if _mil_due:
                    self._show_military_only()
                else:
                    # [2026-12-11] 제안이 하나도 없으면 예전엔 아무 표시 없이 지나가 "창이 안 뜨는 것"과 구분이 안 됐다.
                    self._auto_offer_shown = True
                    show_toast(self, "🌱 이번 프리시즌 유스 소속 오퍼·제안이 없습니다 — 유스팀에 그대로 남습니다",
                               "#556677", 2200)
                return
        self._auto_offer_shown = True
        if _mil_due:
            self._mark_military_card_shown()
        from ui.offer_window import OfferWindow
        dlg = OfferWindow(offers, p.get("language", "ko"), self, title="✈ 오퍼 (유스)", grid=True,
                          apply_slots=4, kind="youth_offer", restore_state=restore)
        self._offer_dlg = dlg
        dlg.exec()
        self._on_youth_offer_done(dlg)

    def _on_youth_offer_done(self, dlg):
        """유스 소속 선수가 오퍼 창에서 고른 결과 — 다른 유스팀이면 유스 이적, 그 밖(자기 구단 콜업·산하팀 승격·성인 구단)은
        곧바로 입단(유스 소속 종료·보상금은 join_team 안에서). 안 고르거나 전부 결렬이면 유스 잔류."""
        if not dlg.chosen:
            if self.main_win: self.main_win.refresh_all()
            return
        if dlg.chosen.get("contract_kind") == "vyouth":
            from youth.my_youth import join_youth
            join_youth(dlg.chosen)
        else:
            from game_engine import join_team
            join_team(dlg.chosen["team_id"], dlg.chosen["salary"], transfer_type="입단", offer=dlg.chosen)
        if self.main_win: self.main_win.refresh_all()

    def _military_card_due(self):
        """[2026-10 버그수정, 신민용 리포트: "대한민국 선수는 군대를 가야 하니 1주차에 입대 오퍼가 무조건
        와야 하는데 안 온다"] 군팀 입대 카드는 1주차·52주차에 미필 20세 이상이면 오퍼 확률·오퍼 토글과
        무관하게 반드시 떠야 한다. 이번 주에 이미 띄웠으면 False(같은 주 중복 방지)."""
        try:
            from game_engine import my_player_military_offer_teams, military_choice_week_open
            if not military_choice_week_open():
                return False
            st = get_state() or {}
            if getattr(self, "_mil_card_key", None) == (st.get("current_year"), st.get("current_week")):
                return False
            return bool(my_player_military_offer_teams())
        except Exception:
            return False

    def _mark_military_card_shown(self):
        st = get_state() or {}
        self._mil_card_key = (st.get("current_year"), st.get("current_week"))

    def _show_military_only(self):
        """[2026-10] 이번 구간 오퍼 창이 이미 지나간 뒤(예: 45주에 오퍼 창 → 52주)에도 입대 카드만 띄운다."""
        if not self._military_card_due():
            return
        self._mark_military_card_shown()
        p = get_player() or {}
        from ui.offer_window import OfferWindow
        dlg = OfferWindow([], p.get("language", "ko"), self, title="🪖 입대", grid=True)
        dlg.exec()
        if self.main_win:
            self.main_win.refresh_all()

    def _show_auto_offer(self, week: int):
        """소속 있을 때 자동 오퍼 팝업 (이적시장: 여름 1~3주, 겨울 28~29주)."""
        from game_engine import load_pending_offer_state
        p = get_player()
        if not p or not p.get("current_team_id"): return
        # [2026-12-25] 이미 봤는지는 세이브에도 남는다(offer_window_seen) — 하루씩 진행하거나 껐다 켜도 같은 이적 시장엔 한 번만.
        from game_engine import offer_window_seen
        if self._auto_offer_shown or offer_window_seen():
            self._show_military_only()   # [2026-10] 오퍼 창은 이미 봤어도 1·52주 입대 카드는 뜬다
            return
        # [2026-11-01 신민용 승인 — 프리시즌 오퍼 1주차 제한] 무소속으로 입단한 이적 기간엔 다른 팀 오퍼를 띄우지 않는다(입대 카드는 그대로).
        from game_engine import joined_this_offer_window
        if joined_this_offer_window():
            self._show_military_only()
            return
        _mil_due = self._military_card_due()

        # [2026-07 신설, 신민용 요청] 저장된 오퍼 상태가 있으면(결정 전에
        # 껐다 켠 경우) 확률/토글 체크를 다시 하지 않고 그대로 복원한다 —
        # 이미 한 번 통과해서 뜬 오퍼이므로 재판정하면 안 된다.
        restore = load_pending_offer_state(kind="auto_offer")
        if restore:
            # [버그수정 2026-07] 저장된 오퍼가 있어도 그 사이 사용자가 토글을
            #   껐다면 무시하고 보여주지 않아야 한다.
            #   기존엔 이 체크가 없어서 "토글을 꺼도 오퍼가 뜬다"는 문제가 있었다.
            # [2026-12] 일반 이적 요청 승인(이적 명단) 이적 시장이면 OFF여도 보여준다.
            from game_engine import transfer_listing_active as _tl_on
            if not p.get("offers_enabled", 1) and not _tl_on(p):
                from game_engine import clear_pending_offer_state
                clear_pending_offer_state()
                self._show_military_only()
                return
            offers = restore.get("offers", [])
            from game_engine import refresh_offer_rank_info
            refresh_offer_rank_info(offers)
        else:
            # [오퍼 토글] 꺼져 있으면 자동 오퍼 팝업을 건너뛴다(2026-11-21: 이적 요청 예외 폐기).
            # [2026-12] 단, 일반 이적 요청이 승인돼 이적 명단에 오른 그 이적 시장은 예외(엔진 generate_offers와 같은 판정).
            from game_engine import transfer_listing_active as _tl_on2
            if not p.get("offers_enabled", 1) and not _tl_on2(p):
                # [2026-10] 오퍼 토글이 꺼져 있어도 1·52주 입대 카드는 뜬다(일반 오퍼는 그대로 숨김).
                self._show_military_only()
                return

            # [2026-11-16 O-1] 창 확률 게이트(_offer_probability) 폐기 — 오퍼가 생길지는 구단 관심·연결이 정한다.
            # 관심이 생긴 구단이 없으면 빈 목록 → 아래에서 창 없이 끝난다(입대 카드는 그대로).
            offers = generate_offers()
            if not offers:
                # [2026-10 병역 7단계] 오퍼가 0건이어도 미필 20세 이상이면 군팀 카드만 있는 창을 띄운다.
                if not _mil_due:
                    return
            else:
                # [2026-11-20 신설, 신민용+GPT 확정 — 고가 매각 검토] 방금 온 오퍼 중 구단이 먼저 팔고 싶어질
                # 만큼 큰 금액이 있으면 오퍼 창보다 먼저 구단이 매각 의사를 묻는다(창당 1회, 거절 불이익 없음).
                # 수락하면 그 팀으로 이적이 예약되고 이번 오퍼 창은 띄우지 않는다(입대 카드는 그대로).
                # 거절하면 평소처럼 오퍼 창이 뜬다(같은 오퍼도 그대로 고를 수 있음).
                from game_engine import pick_high_value_sale
                _hv = pick_high_value_sale(offers)
                if _hv is not None and self._show_high_value_sale(_hv):
                    self._auto_offer_shown = True
                    from game_engine import mark_offer_window_seen
                    mark_offer_window_seen()
                    self._show_military_only()
                    if self.main_win:
                        self.main_win.refresh_all()
                    return

        self._auto_offer_shown = True
        if _mil_due:
            self._mark_military_card_shown()   # 이 창 맨 위에 군팀 카드가 같이 뜬다
        from ui.offer_window import OfferWindow
        dlg = OfferWindow(offers, p.get("language","ko"), self, title="✈ 오퍼", grid=True,
                          kind="auto_offer", restore_state=restore)
        self._offer_dlg = dlg
        # 모달(exec)로 띄워 오퍼창이 열려 있는 동안 next day 진행을 차단.
        dlg.exec()
        self._on_auto_offer_done(dlg)

    def _on_auto_offer_done(self, dlg):
        # [2026-12-25] 고르지 않은 구단은 거절당한 것 — 한동안 관심이 줄어 다음 창에 같은 팀이 또 줄줄이 뜨지 않게(constants.O1_MEMORY_*)
        from game_engine import mark_offer_window_seen, note_declined_offers
        mark_offer_window_seen()
        note_declined_offers(dlg.offers, dlg.chosen.get("team_id") if dlg.chosen else None)
        if dlg.chosen:
            # [2026-08 수정, 신민용 요청: "클럽월드컵 도중 소속이 바뀌면
            # 오류날 수 있다"] join_team() 즉시 실행 대신 예약만 해두고,
            # 실제 이적은 다음 상/하반기 시작 주차에 실행된다. 이 구간
            # 안에서 더 좋은 오퍟를 다시 수락하면 자동으로 마지막 선택으로
            # 교체된다(reserve_join_transfer가 같은 필드를 덮어씀).
            from game_engine import reserve_join_transfer, transfer_request_state
            _ok_res = reserve_join_transfer(dlg.chosen["team_id"], dlg.chosen["salary"],
                                            dlg.chosen.get("team_name", ""),
                                            transfer_type="오퍼", offer=dlg.chosen)
            # [2026-11-21] 구단이 판매를 거절했으면 이적 요청으로 다시 요구할 수 있다고 알려준다.
            if _ok_res is False and transfer_request_state()[0]:
                show_toast(self, "🚫 구단이 이적을 거절했습니다 — '📣 이적 요청'으로 다시 요구할 수 있습니다",
                           "#cc4400", 2600)
            if self.main_win: self.main_win.refresh_all()

    def _restore_pending_offer_window(self):
        """[2026-07 신설, 신민용 요청] 앱 시작 시 저장된 오퍼 상태가 있으면
        (결정을 내리기 전에 게임을 껐다 켠 경우) 새로 뽑지 않고 그 상태
        그대로 오퍼/입단 창을 다시 띄운다 — _do_join/_show_auto_offer와
        각각 동일한 흐름을 그대로 재현한다."""
        from game_engine import load_pending_offer_state, clear_pending_offer_state
        restore = load_pending_offer_state()
        if not restore:
            return
        p = get_player()
        if not p:
            return
        kind = restore.get("kind")
        from ui.offer_window import OfferWindow

        if kind == "join":
            # [2026-08 수정, 신민용 리포트: "1주차에 게임 껐다 이어하기 하면
            # 팀 입단 창이 강제로 뜬다"] 예전엔 여기서 곧바로 dlg.exec()로
            # 입단 창을 자동으로 다시 띄웠는데, 그러면 사용자가 "🏟 팀 입단"
            # 버튼을 누르기도 전에(다른 걸 먼저 하고 싶어도) 매 접속마다
            # 강제로 그 창부터 봐야 했다. 오퍼 리롤 방지(같은 목록 유지)는
            # DB에 저장된 상태(restore)가 이미 하고 있으므로, 여기서는 그냥
            # 저장된 상태를 건드리지 않고 둔다 — 버튼은 기본값(_join_used
            # =False)대로 활성화된 채 남고, 사용자가 실제로 "🏟 팀 입단"을
            # 누르면 _do_join()이 이 저장된 상태를 그대로 불러와 새로
            # 리롤하지 않고 이어서 보여준다.
            if p.get("current_team_id"):
                # 이미 소속 팀이 생긴 비정상 상태 — 남은 상태만 정리.
                clear_pending_offer_state()
            return

        elif kind == "youth_offer":
            # [2026-12-04 유스 흐름 A] 유스 자동 오퍼 창 — 자동 오퍼 창과 같이 다시 띄운다(만료·소속 변화는 _show_youth_offer가 판단).
            from youth import my_youth as _MYV_r
            st_r = get_state() or {}
            if not _MYV_r.auto_window_due(p, st_r.get("current_week")):
                clear_pending_offer_state()
                return
            self._auto_offer_shown = False
            self._show_youth_offer(st_r.get("current_week"))

        elif kind == "auto_offer":
            if not p.get("current_team_id"):
                # 소속이 없어진(방출 등) 비정상 상태 — 남은 상태만 정리.
                clear_pending_offer_state()
                return
            # [버그수정 2026-07] 오퍼 창을 띄운 채(또는 뜨기 직전 상태로) 게임을
            #   종료했다가, 재시작 전/후 사이에 토글을 껐다면 그대로 복원하지
            #   않고 정리한다. (기존엔 무조건 복원)
            if not p.get("offers_enabled", 1):
                clear_pending_offer_state()
                return
            # [2026-11-01 신민용 승인 — 프리시즌 오퍼 1주차 제한] 입단한 이적 기간이면 복원하지 않는다(프리시즌 구간이 지난 상태는 load에서 이미 만료).
            from game_engine import joined_this_offer_window as _jtw_r
            if _jtw_r():
                clear_pending_offer_state()
                return
            self._auto_offer_shown = True
            _restored_offers2 = restore.get("offers", [])
            from game_engine import refresh_offer_rank_info
            refresh_offer_rank_info(_restored_offers2)
            dlg = OfferWindow(_restored_offers2, p.get("language", "ko"), self,
                              title=restore.get("title", "✈ 오퍼"),
                              grid=restore.get("grid", True),
                              kind="auto_offer", restore_state=restore)
            self._offer_dlg = dlg
            dlg.exec()
            self._on_auto_offer_done(dlg)

    def _do_world_browser(self):
        # [2026-08 신설, 신민용 요청: "같은 종류의 창은 하나만 뜨게"] 이미
        # 열려 있으면 새로 안 만들고 기존 창을 앞으로 가져온다.
        if getattr(self, "_world_win", None) is not None:
            self._world_win.raise_(); self._world_win.activateWindow()
            return
        self._new_world_win().show()

    def _new_world_win(self):
        """기록실 창을 만들기만 한다(표시는 부른 쪽에서) — 이 창 하나를 메인 메뉴·가족·내 구단·구단 구매가 같이 쓴다.
        [2026-12-23 성능, 신민용 승인] 닫은 창은 하나만 보관해 두고, 만든 뒤로 세이브가 전혀 바뀌지 않았으면 그대로 다시 쓴다(마지막에 보던
        화면으로 열린다). 조금이라도 바뀌었거나 진행을 시작하면 버리고 새로 만든다."""
        import database
        keep = getattr(self, "_world_keep", None)
        if keep is not None and keep[1] is not None and keep[1] == database._main_mark():
            self._world_win, self._world_keep = keep[0], None
            return self._world_win
        self._drop_world_keep()
        from ui.world_browser_window import WorldBrowserWindow
        mark = database._main_mark()
        win = self._world_win = WorldBrowserWindow(self)

        def _clear_world(*_a):
            self._world_win = None
            self._drop_world_keep()
            self._world_keep = (win, mark)
        win.finished.connect(_clear_world)
        return win

    def _drop_world_keep(self):
        """보관해 둔 기록실 창을 지운다. 그 창에서 연 다른 창이 아직 떠 있으면 같이 닫히지 않게 그대로 둔다."""
        keep, self._world_keep = getattr(self, "_world_keep", None), None
        if keep is None:
            return
        try:
            if not any(w.isWindow() and w.isVisible() for w in keep[0].findChildren(QWidget)):
                keep[0].deleteLater()
        except RuntimeError:
            pass

    def _do_game_mode(self):
        """[2026-12-12] 게임 모드 창 — 같은 종류 창은 하나만(이미 떠 있으면 앞으로)."""
        win = getattr(self, "_game_mode_win", None)
        if win is not None:
            try:
                win.isVisible()
            except RuntimeError:
                win = None
        if win is None:
            from ui.game_mode_window import GameModeWindow
            win = GameModeWindow(self)
            win.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            win.destroyed.connect(lambda *_a: setattr(self, "_game_mode_win", None))
            self._game_mode_win = win
        win.show()
        win.raise_()
        win.activateWindow()

    def _do_my_team(self):
        """[2026-12 신설, 신민용 요청] 우리팀 창 — 같은 종류 창은 하나만(순위표와 같은 방식)."""
        if getattr(self, "_myteam_win", None) is not None:
            self._myteam_win.refresh()
            self._myteam_win.raise_(); self._myteam_win.activateWindow()
            return
        p = get_player()
        if not p or not p.get("current_team_id"):
            show_toast(self, "⚠  소속 팀이 없습니다"); return
        from ui.my_team_window import MyTeamWindow
        self._myteam_win = MyTeamWindow(self)

        def _clear_my_team(*_a):
            self._myteam_win = None
        self._myteam_win.finished.connect(_clear_my_team)
        self._myteam_win.show()

    def _do_standings(self):
        # [2026-08 신설, 신민용 요청: "같은 종류의 창은 하나만"] 이미 열려
        # 있으면 새로 만들지 않고 기존 창을 앞으로 가져온다.
        if getattr(self, "_standings_win", None) is not None:
            self._standings_win.raise_(); self._standings_win.activateWindow()
            return
        p = get_player()
        if not p or not p.get("current_league_id"):
            show_toast(self, "⚠  소속 팀이 없습니다"); return
        from database import get_conn
        from game_engine import _team_league_id_for_season
        st = get_state()
        conn = get_conn()
        c = conn.cursor()
        # [버그수정 2026-08, 신민용 리포트: "승강전에서 승급/강등되면 바로
        # 반영되는거 같은데, 다음 연도 1주차에 반영돼야 하지 않나 — 경기
        # 일정 다 사라지고 좌측에 정보 없음 뜨더라"] teams.league_id는
        # 43주 승강 처리 즉시 새 리그를 가리키도록 바뀌는데(사이드바에
        # 승격/강등을 바로 보여주려는 의도적 설계), 44~52주 국제대회
        # 기간엔 아직 "이번 시즌"이 진행 중이라 실제 경기는 전부 옛
        # 리그에 남아있다 — 그 상태로 새 리그+이번 시즌을 조회하면 내
        # 팀이 없는 리그를 보게 돼 순위표가 텅 비거나 "정보 없음"이 뜬다.
        # career_entries와 동일하게 _team_league_id_for_season으로 이번
        # 시즌에 실제로 뛴 리그를 먼저 찾고, 없으면(막 이적 직후 등)
        # 지금 소속 리그로 폴백한다.
        lid = _team_league_id_for_season(c, p["current_team_id"], st["current_season"])
        if lid is None:
            row = c.execute(
                "SELECT l.id FROM teams t JOIN leagues l ON t.league_id=l.id WHERE t.id=?",
                (p["current_team_id"],)).fetchone()
            lid = row["id"] if row else p["current_league_id"]
        conn.close()
        from ui.standings_window import StandingsWindow
        self._standings_win = StandingsWindow(lid, p.get("current_team_id", 0),
                                              p.get("language", "ko"), self)
        # 창이 닫히면 핸들을 비워 둔다(진행 시 refresh_all 이 죽은 위젯을
        # 건드리지 않도록). 다시 열면 새로 만든다.
        def _clear_standings(*_a):
            self._standings_win = None
        self._standings_win.finished.connect(_clear_standings)
        self._standings_win.show()

    def _do_schedule(self):
        # [2026-08 신설, 신민용 요청: "같은 종류의 창은 하나만"] 이미 열려
        # 있으면 새로 만들지 않고 기존 창을 앞으로 가져온다.
        if getattr(self, "_schedule_win", None) is not None:
            self._schedule_win.raise_(); self._schedule_win.activateWindow()
            return
        p  = get_player()
        st = get_state()
        if not p or not p.get("current_league_id"):
            show_toast(self, "⚠  소속 팀이 없습니다"); return
        from database import get_conn
        from game_engine import _team_league_id_for_season
        conn = get_conn()
        c = conn.cursor()
        # [버그수정 2026-08, 신민용 리포트: "승강전에서 승급/강등되면 바로
        # 반영되는거 같은데, 다음 연도 1주차에 반영돼야 하지 않나 — 경기
        # 일정 다 사라지고 좌측에 정보 없음 뜨더라"] _do_standings와 동일한
        # 원인 — teams.league_id는 43주 승강 처리 즉시 새 리그를 가리키게
        # 바뀌지만, 44~52주 국제대회 기간엔 이번 시즌 실제 경기가 전부
        # 옛 리그에 남아있다. 그 상태로 새 리그+이번 시즌을 조회하면
        # get_schedule()이 빈 결과를 반환해 일정이 통째로 사라져 보인다.
        lid = _team_league_id_for_season(c, p["current_team_id"], st["current_season"])
        if lid is None:
            row = c.execute(
                "SELECT l.id FROM teams t JOIN leagues l ON t.league_id=l.id WHERE t.id=?",
                (p["current_team_id"],)).fetchone()
            lid = row["id"] if row else p["current_league_id"]
        conn.close()
        from ui.schedule_window import ScheduleWindow
        self._schedule_win = ScheduleWindow(lid, p.get("current_team_id", 0),
                                            st["current_season"], p.get("language", "ko"), self)
        # 창이 닫히면 핸들을 비워 둔다(진행 시 refresh_all 이 죽은 위젯을
        # 건드리지 않도록). 다시 열면 _do_schedule 이 새로 만든다.
        def _clear_handle(*_a):
            self._schedule_win = None
        self._schedule_win.finished.connect(_clear_handle)
        self._schedule_win.show()

    def _do_agent(self):
        # [2026-08 신설, 신민용 요청: "같은 종류의 창은 하나만"] 이미 열려
        # 있으면 새로 만들지 않고 기존 창을 앞으로 가져온다.
        if getattr(self, "_agent_dlg", None) is not None:
            self._agent_dlg.raise_(); self._agent_dlg.activateWindow()
            return
        p = get_player()
        if not p: return
        # [2026-07 요청 반영] 예전엔 비시즌(5~11주/26~32주)에만 에이전트를
        # 바꿀 수 있었는데, 그 제한을 없애고 언제든 변경 가능하게 한다.
        from ui.agent_window import AgentWindow
        self._agent_dlg = AgentWindow(p.get("language", "ko"), self)

        def _clear_agent(*_a):
            self._agent_dlg = None
        _dlg_ref = self._agent_dlg
        self._agent_dlg.finished.connect(_clear_agent)
        self._agent_dlg.finished.connect(lambda: self._on_agent_done(_dlg_ref))
        self._agent_dlg.show()

    def _on_agent_done(self, dlg):
        if self.main_win: self.main_win.refresh_all()

    def _do_pro_retire(self):
        """[2026-12-20 신설, 신민용 요청] 프로 은퇴 — 선수 생활만 끝내고 게임은 계속. 되돌릴 수 없다.
        은퇴 가능 시기는 새 게임(예전 은퇴) 버튼과 같다. 은퇴하면 열려 있던 입단·에이전트 창을 닫고 관련 버튼을 모두 막는다."""
        from game_engine import pro_retire_status, pro_retire_my_player
        stt = pro_retire_status()
        if not stt["ok"]:
            from constants import SEASON_PHASES as _SPp
            _a, _b = _SPp["preseason1"]
            _c, _d = _SPp["postseason"]
            msg = {"already": "⚠  이미 프로 은퇴했습니다",
                   "military": "⚠  복무 중에는 프로 은퇴할 수 없습니다 — 제대한 뒤에 가능합니다",
                   "season": f"⚠  은퇴는 시즌 종료 후({_c}주차~) 또는 새 시즌 {_a}~{_b}주차에 가능합니다"}.get(stt["reason"])
            if msg:
                show_toast(self, msg, "#cc6600", 1900)
            return
        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame
        p = get_player() or {}
        nm, age = p.get("name", "선수"), p.get("age", "")
        dlg = QDialog(self)
        dlg.setWindowTitle("프로 은퇴 확인")
        dlg.setMinimumWidth(380)
        dlg.setStyleSheet(_DIALOG_STYLE)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 16); lay.setSpacing(12)
        hdr = QLabel("🚪 프로 은퇴")
        hdr.setStyleSheet("color:#e0a020; font-size:16px; font-weight:bold;")
        lay.addWidget(hdr)
        card = QFrame(); card.setObjectName("dlgCard")
        cl = QVBoxLayout(card); cl.setContentsMargins(14, 14, 14, 14); cl.setSpacing(6)
        cl.addWidget(QLabel(
            f"<span style='color:#ddd; font-size:14px'>"
            f"<b style='color:#fff'>{nm}</b>{(' (' + str(age) + '세)') if age else ''} 선수의<br>"
            f"프로 선수 생활을 여기서 마칠까요?</span>"))
        info = QLabel("게임은 계속됩니다(가족·구단 운영 등). 소속 팀을 떠나고, 팀 입단·오퍼·국가대표 발탁이 모두 닫히며, "
                      "커리어에 은퇴한 해가 기록됩니다.")
        info.setStyleSheet("color:#bbbbbb; font-size:12px;")
        info.setWordWrap(True)
        cl.addWidget(info)
        warn = QLabel("⚠ 프로 은퇴는 되돌릴 수 없습니다.")
        warn.setStyleSheet("color:#cc7766; font-size:12px;")
        warn.setWordWrap(True)
        cl.addWidget(warn)
        lay.addWidget(card)
        btn_row = QHBoxLayout(); btn_row.setSpacing(8)
        b_no = QPushButton("계속 선수 생활"); b_no.setObjectName("dlgOk")
        b_yes = QPushButton("🏁 은퇴하기");   b_yes.setObjectName("dlgNo")
        b_no.clicked.connect(dlg.reject); b_yes.clicked.connect(dlg.accept)
        btn_row.addWidget(b_no, 1); btn_row.addWidget(b_yes, 1)
        lay.addLayout(btn_row)
        b_no.setDefault(True)
        ok = dlg.exec()
        dlg.deleteLater()
        if ok != QDialog.DialogCode.Accepted:
            return
        res = pro_retire_my_player()
        if not res.get("ok"):
            show_toast(self, "⚠  지금은 프로 은퇴할 수 없습니다", "#cc6600", 1800)
            return
        # 입단 관련 창 닫기(에이전트 창은 모달이 아니라 열려 있을 수 있다)
        for _attr in ("_agent_dlg",):
            _w = getattr(self, _attr, None)
            if _w is not None:
                try:
                    _w.close()
                except RuntimeError:
                    pass
                setattr(self, _attr, None)
        self._join_used = True
        show_toast(self, f"🏁 {res['year']}년 프로 선수 생활을 마쳤습니다 — 게임은 계속됩니다", "#666666", 2400)
        if self.main_win:
            self.main_win.refresh_all()

    def _do_retire(self):
        # [2026-10 병역, 신민용 확정: "복무 중 은퇴는 복무 끝날 때까지 하고 은퇴"] 복무 중엔
        # 바로 은퇴하지 않고 "제대하면 은퇴"를 예약/취소한다.
        try:
            from game_engine import my_military_retire_info, set_my_military_retire_reservation
            _mil_rt = my_military_retire_info()
        except Exception:
            _mil_rt = None
        if _mil_rt is not None:
            from PyQt6.QtWidgets import QMessageBox
            _reserved, _end_y = _mil_rt
            if _reserved:
                _ans = QMessageBox.question(
                    self, "🏁 은퇴 예약",
                    f"은퇴가 예약돼 있습니다.\n{_end_y}년 시즌을 마치고 제대하면 은퇴합니다.\n\n"
                    "예약을 취소할까요?")
                if _ans == QMessageBox.StandardButton.Yes:
                    set_my_military_retire_reservation(False)
            else:
                _ans = QMessageBox.question(
                    self, "🏁 은퇴 예약",
                    "복무 중에는 바로 은퇴할 수 없습니다.\n"
                    f"{_end_y}년 시즌을 마치고 제대하면 바로 은퇴합니다(원소속팀으로 돌아가지 않음).\n\n"
                    "은퇴를 예약할까요?")
                if _ans == QMessageBox.StandardButton.Yes:
                    set_my_military_retire_reservation(True)
            if self.main_win: self.main_win.refresh_all()
            return
        st = get_state()
        week = st["current_week"]
        from constants import SEASON_PHASES as _SP5
        _pss5, _pse5 = _SP5["preseason1"]
        _oss5, _ose5 = _SP5["postseason"]
        p = get_player() or {}
        has_team = bool(p.get("current_team_id"))
        # 은퇴 가능 구간: 프리시즌(1~3주, 새 시즌 직후·연장 거절 타이밍) 또는
        #   국제대회 비시즌(44~52주, 리그 종료 후).
        # [2026-08 신설, 신민용 요청: "팀이 없으면 언제든 은퇴 가능하게"]
        #   이 주차 제한은 애초에 "리그 진행 중에 은퇴하면 그 시즌 우승·
        #   개인수상이 확정되기 전이라 누락될 수 있다"는 이유로 있었다 —
        #   그런데 팀이 없는 선수는애초에 리그 성적·수상 자체가 없으니
        #   이 위험이 성립하지 않는다. 팀이 없으면 주차와 무관하게 상시
        #   은퇴를 허용하고, 팀이 있을 때만 기존 제한을 그대로 유지한다.
        if not has_team:
            pass  # 팀 없음 — 언제든 은퇴 가능
        elif not ((_pss5 <= week <= _pse5) or (_oss5 <= week <= _ose5)):
            show_toast(self, f"⚠  은퇴는 시즌 종료 후({_oss5}주차~) 또는 새 시즌 {_pss5}~{_pse5}주차에 가능합니다", "#cc6600", 1900)
            return

        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame
        nm  = p.get("name", "선수")
        age = p.get("age", "")

        dlg = QDialog(self)
        dlg.setWindowTitle("은퇴 확인")
        dlg.setMinimumWidth(360)
        dlg.setStyleSheet(_DIALOG_STYLE)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18,16,18,16); lay.setSpacing(12)

        hdr = QLabel("🏁 은퇴")
        hdr.setStyleSheet("color:#e0a020; font-size:16px; font-weight:bold;")
        lay.addWidget(hdr)

        card = QFrame(); card.setObjectName("dlgCard")
        cl = QVBoxLayout(card); cl.setContentsMargins(14,14,14,14); cl.setSpacing(6)
        cl.addWidget(QLabel(
            f"<span style='color:#ddd; font-size:14px'>"
            f"<b style='color:#fff'>{nm}</b>{(' ('+str(age)+'세)') if age else ''} 선수의<br>"
            f"선수 생활을 여기서 마칠까요?</span>"))
        warn = QLabel("⚠ 은퇴하면 되돌릴 수 없으며, 커리어가 마감됩니다.")
        warn.setStyleSheet("color:#cc7766; font-size:12px;")
        warn.setWordWrap(True)
        cl.addWidget(warn)
        lay.addWidget(card)

        btn_row = QHBoxLayout(); btn_row.setSpacing(8)
        # [2026-12-22 신민용 요청] "계속 선수 생활 / 은퇴하기" → "계속 하기 / 새 게임"(이 창은 "새 게임" 버튼으로 연다)
        b_no  = QPushButton("계속 하기")
        b_no.setObjectName("dlgOk")          # 안전한 선택을 초록(기본)으로
        b_yes = QPushButton("새 게임")
        b_yes.setObjectName("dlgNo")          # 되돌릴 수 없는 선택을 빨강으로
        b_no.clicked.connect(dlg.reject)
        b_yes.clicked.connect(dlg.accept)
        btn_row.addWidget(b_no, 1); btn_row.addWidget(b_yes, 1)
        lay.addLayout(btn_row)

        b_no.setDefault(True)   # 엔터 시 기본은 '계속'

        _retire_confirm = dlg.exec()
        dlg.deleteLater()
        if _retire_confirm == QDialog.DialogCode.Accepted:
            self._open_retire_window()

    def _refresh_family_box(self):
        """[가문 6단계] 가족 상자 다시 읽기 — 실패해도 메인 화면 갱신은 계속."""
        ob = getattr(self, "owner_box", None)      # [2026-12-19] 내 구단 상자 — 대표 구단 순위(실시간)
        if ob is not None:
            try:
                ob.refresh()
            except Exception as e:
                print(f"[구단주] 내 구단 상자 갱신 오류: {e}")
        ow = getattr(self, "_owner_win", None)     # 내 구단 창이 열려 있으면 이번 시즌 순위·가격 줄도 같이
        if ow is not None:
            try:
                ow.refresh_live()
            except RuntimeError:
                self._owner_win = None
            except Exception as e:
                print(f"[구단주] 내 구단 창 갱신 오류: {e}")
        fb = getattr(self, "family_box", None)
        if fb is None:
            return
        try:
            fb.refresh()
        except Exception as e:
            print(f"[가문] 가족 상자 갱신 오류: {e}")

    def _open_owner_window(self):
        """[2026-12-19 신민용 요청] 내 구단 창 — 가족 창과 같은 방식(이미 열려 있으면 앞으로, 한 개만)."""
        win = getattr(self, "_owner_win", None)
        if win is not None:
            try:
                win.refresh()
                win.raise_(); win.activateWindow()
                return
            except RuntimeError:
                self._owner_win = None
        from ui.owner_window import OwnerWindow
        self._owner_win = OwnerWindow(self.window())

        def _box_refresh(*_a):
            ob = getattr(self, "owner_box", None)
            if ob is not None:
                ob.refresh()
        self._owner_win.changed.connect(_box_refresh)
        self._owner_win.open_record.connect(self._open_world_record)       # [2026-12-22] 감독 후보 기록실 버튼
        self._owner_win.money_changed.connect(self._on_owner_changed)     # [2026-12-22] 감독 위약금 — 상단 재산 갱신
        if getattr(self, "owner_box", None) is not None:
            self._owner_win.buy_requested.connect(self.owner_box.open_buy_window)     # [2026-12-24] 내 구단 창의 구단 구매하기

        def _clear_owner(*_a):
            self._owner_win = None
        self._owner_win.finished.connect(_clear_owner)
        self._owner_win.show()

    def _on_owner_changed(self):
        """[2026-12-19] 구단을 사거나 판 뒤 — 상단 재산 칸·선수 패널(총자산)을 다시 읽는다(내 구단 창도 목록 다시)."""
        ow = getattr(self, "_owner_win", None)
        if ow is not None:
            try:
                ow.refresh()
            except RuntimeError:
                self._owner_win = None
        try:
            w = self.window()
            if hasattr(w, "refresh_light"):
                w.refresh_light(_sched=False)
        except Exception as e:
            print(f"[구단주] 화면 갱신 오류: {e}")

    def _on_family_changed(self):
        """결혼·출산·그만 낳기 뒤 — 가족 창이 열려 있으면 같이 갱신(7단계), 능력치 변화는 출산(41주) 때라 여기선 없음."""
        win = getattr(self, "_family_win", None)
        if win is not None:
            try:
                win.refresh()
            except Exception:
                self._family_win = None

    def _open_family_window(self):
        """[가문 6·7단계] 가족 창 — 은퇴 창(_retire_win)과 같은 방식(이미 열려 있으면 앞으로, 한 개만)."""
        win = getattr(self, "_family_win", None)
        if win is not None:
            try:
                win.raise_(); win.activateWindow()
                return
            except RuntimeError:
                self._family_win = None
        # [가문 7단계] 가족 창 — 가계도 + 구성원 카드 + 이름 변경. 닫히면 핸들을 비운다.
        from family.window import FamilyWindow
        self._family_win = FamilyWindow(self.window())
        self._family_win.changed.connect(self._refresh_family_box)
        self._family_win.open_record.connect(self._open_world_record)

        def _clear_family(*_a):
            self._family_win = None
        self._family_win.finished.connect(_clear_family)
        self._family_win.show()

    def _open_world_record(self, kind, rid):
        """[2026-12-19 신민용 요청] 가족 창 '세계 축구 기록실 가기' — 기록실 창은 하나만(이미 열려 있으면 그 창을 쓴다),
        선수 검색/지도자 검색 탭에서 그 사람을 검색한 결과와 상세를 연다.
        [2026-12-22 신민용 요청: "켜지는데 1초 걸리더라"] kind "team"(내 구단·구단 구매 창)은 팀 검색 탭에서 그 구단만 찾는다.
        창이 없으면 찾을 내용을 먼저 채운 뒤 한 번만 그린다(예전엔 첫 탭을 그렸다가 다시 바꿔 그렸다)."""
        w = getattr(self, "_world_win", None) or self._new_world_win()
        try:
            {"manager": w.open_search_manager, "team": w.open_search_team}.get(kind, w.open_search_player)(rid)
        finally:
            if w.isMinimized():
                w.setWindowState(w.windowState() & ~Qt.WindowState.WindowMinimized)
            w.show()
        w.raise_()
        w.activateWindow()

    def _open_retire_window(self):
        """은퇴 확정 후 은퇴 창을 연다. [2026-10] 복무 중 예약한 은퇴가 제대 때 실행될 때도
        (main_window 병역 안내 "retire") 같은 경로를 쓰려고 _do_retire에서 분리했다."""
        # [2026-08 신설, 신민용 요청: "같은 종류의 창은 하나만"]
        if getattr(self, "_retire_win", None) is not None:
            self._retire_win.raise_(); self._retire_win.activateWindow()
            return
        # 리그가 끝난 시즌의 우승·개인수상을 trophy_log/awards에 먼저 확정한 뒤
        #   은퇴 창을 띄운다. (시즌전환 부작용 없이 성과만 기록)
        from game_engine import finalize_season_for_retire
        finalize_season_for_retire()
        from ui.retire_window import RetireWindow
        main_win = self.window()
        self._retire_win = RetireWindow(get_player().get("language", "ko"), main_win)

        def _clear_retire(*_a):
            self._retire_win = None
        self._retire_win.finished.connect(_clear_retire)
        self._retire_win.show()


# ── 헬퍼 ──────────────────────────────────────────────────────

def _half(week, lang, first_week=None):
    from constants import SEASON_PHASES
    fs, fe = SEASON_PHASES["first_half"]; ss, se = SEASON_PHASES["second_half"]
    # [2026-12-13 카라바오컵 6번] 내 리그가 3주차에 개막하면(잉글랜드 1부) 그 주부터 상반기 — 다른 리그는 예전 그대로
    if first_week and first_week < fs:
        fs = first_week
    if fs<=week<=fe: return "🏆 상반기"  if lang=="ko" else "🏆 First Half"
    if ss<=week<=se: return "🏆 하반기"  if lang=="ko" else "🏆 Second Half"
    return "☀ 비시즌" if lang=="ko" else "☀ Off-Season"

def _phase_short(week, lang, first_week=None):
    from constants import SEASON_PHASES
    fs, fe = SEASON_PHASES["first_half"]; ss, se = SEASON_PHASES["second_half"]
    # [2026-12-13 카라바오컵 6번] 내 리그가 3주차에 개막하면(잉글랜드 1부) 그 주부터 상반기 — 다른 리그는 예전 그대로(1~4주 비시즌)
    if first_week and first_week < fs and first_week <= week <= fe:
        return "상반기" if lang=="ko" else "1st"
    if 1<=week<=4:   return "비시즌" if lang=="ko" else "Pre"
    if fs<=week<=fe: return "상반기" if lang=="ko" else "1st"
    if ss<=week<=se: return "하반기" if lang=="ko" else "2nd"
    return "비시즌" if lang=="ko" else "Off"