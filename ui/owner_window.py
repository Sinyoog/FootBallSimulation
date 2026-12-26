# -*- coding: utf-8 -*-
"""[2026-12-19 신설, 신민용 요청] 내 구단 창 — 메인 화면 '내 구단' 상자를 누르면 연다(창은 하나만, 가족 창과 같은 방식).

  · 왼쪽(그리드 — [2026-12-19 신민용 확정 배치]):
      맨 위 '메인 화면 구단'(최대 3개) — 구단 | 리그 | 나라·부수 | [내리기]
      그 아래 '구매한 구단'(구매 순)   — 구단 | 리그 | 나라·부수 | [올리기](이미 올라간 구단은 회색 '올라감')
      맨 아래 '매각한 구단'(있을 때만, 회색) — 기록은 그대로 볼 수 있다.
    올리기·내리기는 누르는 즉시 저장되고 메인 화면 상자에 바로 반영된다(저장 버튼 없음).
    '내 구단' 줄 오른쪽 — [구단 구매하기](메인 화면 상자의 구매하기와 같은 창) · [내 구단 만들기].
  · 오른쪽: 처음엔 비어 있고, 왼쪽에서 구단 줄을 누르면 그 구단 정보가 뜬다:
      머리 — 구단 이름(바꾼 이름) · [🛠 운영](소유 중일 때) · [세계 축구 기록실에서 보기]
             이름 변경은 [2026-12-22 신민용 확정] 숨겼다(RENAME_ENABLED) — 이미 바꾼 구단만 [원래 이름으로]가 보인다
      요약 — 나라 · 리그(부수) · 이번 시즌 순위(현/전체, 승강 구역 색) · 전적 · 승점 / 구매 시점·구매가·지금 가격·평가 손익
      우승 — 대회 이름별 "K리그1 우승 3회 · K리그2 우승 1회"
      탭 — 순위 기록([리그 | 컵 | 클럽 대항전] 꺾은선 그래프, 10년 단위로 넘김 + 시즌 표) · 우승 기록(대회별 횟수·연도) ·
           구단주 거래(구매·매각 ±). 명세서는 [2026-12-22] 운영 창(ui/owner_ops_window.py)의 재정 탭으로 옮겼다
      [🛠 운영] — 소유 중인 구단만. 감독·코치 · 선수단(보기 전용) · 유스·B군 · 재정 창(하나만)을 연다.
자료는 owner_records(읽기 전용)와 club_owner(이름 변경·대표 구단 저장)만 쓴다 — 이 파일에는 규칙이 없다."""
from PyQt6.QtCore import Qt, pyqtSignal, QRect, QPointF, QTimer
from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QFontMetrics, QBrush, QPolygonF
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTabWidget, QTableWidget,
                             QTableWidgetItem, QHeaderView, QAbstractItemView, QWidget, QLineEdit, QMessageBox,
                             QSplitter, QFrame, QStackedWidget, QComboBox)

from founding import club_founding as CF
from club import club_owner as CO
from club import owner_records as OR

_QSS = """
QDialog { background:#1a1a1a; color:#dddddd; }
QLabel { color:#cccccc; font-size:12px; }
QTableWidget#clubGrid { background:#202020; border:1px solid #3a3a3a; gridline-color:#333333; }
QTableWidget#clubGrid::item:selected { background:#34404c; color:#ffffff; }
QPushButton#upBtn { background:#0d3d1a; color:#00cc44; border-color:#00cc44; padding:1px 8px; font-size:11px; }
QPushButton#downBtn { background:#3d1a0d; color:#ff8844; border-color:#ff8844; padding:1px 8px; font-size:11px; }
QPushButton#upBtn:disabled { background:#222222; color:#666666; border-color:#333333; }
QLabel#secTitle { color:#dddddd; font-weight:bold; font-size:12px; }
QLabel#placeholder { color:#777777; font-size:13px; }
QTabWidget::pane { border:1px solid #3a3a3a; background:#1e1e1e; }
QTabBar::tab { background:#262626; color:#aaaaaa; padding:5px 14px; border:1px solid #3a3a3a; border-bottom:none; }
QTabBar::tab:selected { background:#1e1e1e; color:#ffffff; }
QTableWidget { background:#1e1e1e; color:#e0e0e0; gridline-color:#2e2e2e; border:none; font-size:12px; }
QHeaderView::section { background:#262626; color:#999999; border:none; padding:4px; font-size:11px; }
QPushButton { background:#2a2a2a; color:#cccccc; border:1px solid #444; border-radius:4px; padding:4px 12px; font-size:12px; }
QPushButton:hover { background:#383838; }
QPushButton:disabled { color:#555555; background:#222222; border-color:#333; }
QPushButton#saveBtn { background:#0d3d1a; color:#00cc44; border-color:#00cc44; }
QPushButton#saveBtn:disabled { background:#222222; color:#666666; border-color:#333333; }
QPushButton#wbBtn { background:transparent; color:#88aadd; border-color:#445566; }
QPushButton#wbBtn:hover { background:#2a3a4a; }
QFrame#card { background:#202020; border:1px solid #333; border-radius:4px; }
QLabel#clubName { color:#ffffff; font-size:17px; font-weight:bold; }
QLabel#sub { color:#999999; font-size:11px; }
"""
# world_browser 승강 결과 값: promo·po_promo(승격) / releg·po_releg(강등) / po_fail(승격 PO 탈락 — 부수 그대로) /
# po_survive(강등 PO 생존 — 부수 그대로) / mil_promo·mil_releg(군데스리가)
_RESULT_MARK = {"promo": ("▲", "#00cc44"), "po_promo": ("▲", "#00cc44"), "mil_promo": ("▲", "#00cc44"),
                "releg": ("▼", "#ff4444"), "po_releg": ("▼", "#ff4444"), "mil_releg": ("▼", "#ff4444"),
                "po_fail": ("–", "#ffdd44"), "po_survive": ("–", "#ffdd44")}
_RESULT_TEXT = {"promo": "승격", "po_promo": "PO 승격", "releg": "강등", "po_releg": "PO 강등",
                "po_fail": "승격 PO 탈락", "po_survive": "강등 PO 생존", "mil_promo": "승격", "mil_releg": "강등"}


def _fmt(v):
    from game_engine import fmt_money
    return fmt_money(int(v or 0))


def _signed(v):
    v = int(v or 0)
    return ("+" if v > 0 else ("−" if v < 0 else "")) + _fmt(abs(v))


# [2026-12-22 신민용 확정: "이름 변경은 일단 없애고"] 새로 바꾸기는 숨긴다. 저장된 이름·규칙(club_owner.rename_club)은 그대로라
# 다시 켜려면 True로만 바꾸면 된다. 예전에 이름을 바꿔 둔 구단은 되돌릴 길이 없어지지 않게 "원래 이름으로" 버튼만 보인다.
RENAME_ENABLED = False


# [2026-12-22 신민용 확정] 순위 기록의 클럽 대항전 색 — 챔스 파랑 · 유로파 주황 · 컨퍼런스 초록(기록실과 같은 구분), 클럽 월드컵 보라
_COMP_COLOR = {"champions": "#4d8dff", "europa": "#F28C28", "conference": "#A3C940", "cwc": "#b48cff"}
_COMP_TEXT = {"champions": "챔스", "europa": "유로파", "conference": "컨퍼런스", "cwc": "클럽 월드컵"}
_CHAMP_COLOR = "#ffcc33"


class RankChart(QWidget):
    """시즌별 리그 순위 꺾은선 — 10년 단위(2000~2009 …). 세로축은 나라 전체 피라미드 위치(위 부수 팀 수 + 순위)라
    승격·강등이 높이로 바로 보인다. 부수 경계선과 '1부/2부' 띠 이름, 점 옆에 순위. 내가 소유한 시즌은 녹색 점,
    진행 중인 시즌은 속이 빈 점, 우승은 금색 별, 승격 ▲ · 강등 ▼."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = []
        self.start = None
        self.loading = False
        self.setMinimumHeight(230)

    def set_data(self, data, start, loading=False):
        self.data = list(data)
        self.start = start
        self.loading = loading
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#1e1e1e"))
        if self.start is None:
            p.setPen(QColor("#777777"))
            p.drawText(QRect(0, 0, w, h), Qt.AlignmentFlag.AlignCenter,
                       "불러오는 중…" if self.loading else "리그 기록이 아직 없습니다")
            p.end()
            return
        years = list(range(self.start, self.start + 10))
        pts = [d for d in self.data if self.start <= d["year"] < self.start + 10]
        left, right, top, bottom = 52, 16, 14, 26
        cw, ch = w - left - right, h - top - bottom
        # 세로 범위 — 이 10년에 나온 부수 띠 전체(띠 경계가 잘리지 않게)
        bands = {}
        for d in pts:
            lo, hi = d["above"] + 1, d["above"] + max(d["total"], d["rank"])
            b = bands.setdefault(d["tier"], [lo, hi])
            b[0], b[1] = min(b[0], lo), max(b[1], hi)
        if not bands:
            p.setPen(QColor("#777777"))
            p.drawText(QRect(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, f"{self.start}~{self.start + 9}년 기록 없음")
            p.end()
            return
        ymin = min(b[0] for b in bands.values())
        ymax = max(b[1] for b in bands.values())
        span = max(1, ymax - ymin)

        def ypos(v):
            return top + (v - ymin) / span * ch

        def xpos(y):
            return left + (years.index(y) + 0.5) * cw / 10.0

        small = QFont(self.font()); small.setPointSizeF(max(7.5, small.pointSizeF() - 1.5))
        p.setFont(small)
        # 부수 띠
        for i, (tier, (lo, hi)) in enumerate(sorted(bands.items())):
            y0, y1 = ypos(lo - 0.5 if lo > ymin else lo), ypos(hi + 0.5 if hi < ymax else hi)
            if i % 2 == 1:
                p.fillRect(QRect(left, int(y0), cw, int(y1 - y0)), QColor("#232323"))
            p.setPen(QColor("#888888"))
            p.drawText(QRect(0, int(y0), left - 6, int(max(14, y1 - y0))),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{tier}부")
            if lo > ymin:
                p.setPen(QPen(QColor("#555555"), 1, Qt.PenStyle.DashLine))
                p.drawLine(left, int(y0), left + cw, int(y0))
        # 연도 눈금
        p.setPen(QColor("#666666"))
        for y in years:
            x = xpos(y)
            p.drawLine(int(x), top + ch, int(x), top + ch + 3)
            p.drawText(QRect(int(x) - 22, top + ch + 4, 44, 16), Qt.AlignmentFlag.AlignCenter, str(y))
        p.setPen(QColor("#3a3a3a"))
        p.drawRect(left, top, cw, ch)
        # 꺾은선
        seq = sorted(pts, key=lambda d: d["year"])
        p.setPen(QPen(QColor("#6b8cae"), 2))
        for a, b in zip(seq, seq[1:]):
            if b["year"] - a["year"] == 1:
                p.drawLine(QPointF(xpos(a["year"]), ypos(a["above"] + a["rank"])),
                           QPointF(xpos(b["year"]), ypos(b["above"] + b["rank"])))
        # 점 · 순위 · 표시
        bold = QFont(small); bold.setBold(True)
        for d in seq:
            x, y = xpos(d["year"]), ypos(d["above"] + d["rank"])
            champ = d["title"] and not d["live"]
            fill = QColor("#00cc44") if d["owned"] else QColor("#9a9a9a")
            if champ:
                self._star(p, x, y, 7, QColor("#ffcc33"))
            elif d["live"]:
                p.setPen(QPen(fill, 2)); p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(x, y), 4.5, 4.5)
            else:
                p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(fill))
                p.drawEllipse(QPointF(x, y), 4.5, 4.5)
            p.setFont(bold)
            p.setPen(QColor("#ffcc33") if champ else QColor("#dddddd"))
            label = f"{d['rank']}위" + (" (진행)" if d["live"] else "")
            ty = y - 18 if y - 18 > top else y + 6
            p.drawText(QRect(int(x) - 40, int(ty), 80, 14), Qt.AlignmentFlag.AlignCenter, label)
            mk = _RESULT_MARK.get(d.get("result") or "")
            if mk and not d["live"]:
                p.setPen(QColor(mk[1]))
                p.drawText(QRect(int(x) + 6, int(y) - 7, 14, 14), Qt.AlignmentFlag.AlignCenter, mk[0])
        p.end()

    @staticmethod
    def _star(p, x, y, r, color):
        import math
        poly = QPolygonF()
        for k in range(10):
            ang = -math.pi / 2 + k * math.pi / 5
            rr = r if k % 2 == 0 else r * 0.45
            poly.append(QPointF(x + rr * math.cos(ang), y + rr * math.sin(ang)))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(color))
        p.drawPolygon(poly)


class StageChart(RankChart):
    """[2026-12-22 신설, 신민용 확정] 컵·클럽 대항전에서 해마다 어디까지 갔는지 — 10년 단위 꺾은선. 세로축은 그 대회에 있는
    라운드(위로 갈수록 높은 성적, 맨 위 우승), 못 나간 해는 비운다. 자료 = owner_records.comp_history의 한 묶음."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.stages = []

    def set_comp(self, comp, start, loading=False):
        self.stages = list(comp["stages"]) if comp else []
        self.set_data(comp["rows"] if comp else [], start, loading)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#1e1e1e"))
        if self.start is None or not self.stages:
            p.setPen(QColor("#777777"))
            p.drawText(QRect(0, 0, w, h), Qt.AlignmentFlag.AlignCenter,
                       "불러오는 중…" if self.loading else "이 대회에 나간 기록이 아직 없습니다")
            p.end()
            return
        years = list(range(self.start, self.start + 10))
        pts = [d for d in self.data if self.start <= d["year"] < self.start + 10]
        left, right, top, bottom = 52, 16, 14, 26
        cw, ch = w - left - right, h - top - bottom
        n = len(self.stages)
        step = ch / n

        def ypos(i):
            return top + (n - 1 - i + 0.5) * step

        def xpos(y):
            return left + (years.index(y) + 0.5) * cw / 10.0
        small = QFont(self.font()); small.setPointSizeF(max(7.5, small.pointSizeF() - 1.5))
        p.setFont(small)
        for i, name in enumerate(self.stages):
            y0 = top + (n - 1 - i) * step
            if i % 2:
                p.fillRect(QRect(left, int(y0), cw, int(y0 + step) - int(y0)), QColor("#232323"))
            p.setPen(QColor(_CHAMP_COLOR) if i == n - 1 else QColor("#999999"))
            p.drawText(QRect(0, int(y0 + step / 2) - 8, left - 6, 16),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, name)
        p.setPen(QColor("#666666"))
        for y in years:
            x = xpos(y)
            p.drawLine(int(x), top + ch, int(x), top + ch + 3)
            p.drawText(QRect(int(x) - 22, top + ch + 4, 44, 16), Qt.AlignmentFlag.AlignCenter, str(y))
        p.setPen(QColor("#3a3a3a"))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(left, top, cw, ch)
        seq = sorted(pts, key=lambda d: d["year"])
        p.setPen(QPen(QColor("#56687a"), 2))
        for a, b in zip(seq, seq[1:]):
            if b["year"] - a["year"] == 1 and a["kind"] == b["kind"]:       # 빠진 해·다른 대회로 바뀐 해는 잇지 않는다
                p.drawLine(QPointF(xpos(a["year"]), ypos(a["stage"])), QPointF(xpos(b["year"]), ypos(b["stage"])))
        bold = QFont(small); bold.setBold(True)
        p.setFont(bold)
        for d in seq:
            x, y = xpos(d["year"]), ypos(d["stage"])
            intl = _COMP_COLOR.get(d["kind"])
            fill = QColor(intl or ("#00cc44" if d["owned"] else "#9a9a9a"))
            if d["place"] == "champ":
                self._star(p, x, y, 7, QColor(_CHAMP_COLOR))
                if intl:                                   # 어느 대회 우승인지 — 별 아래 대회 색 줄
                    p.fillRect(QRect(int(x) - 6, int(y) + 7, 12, 3), fill)
            elif d["live"]:
                p.setPen(QPen(fill, 2)); p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(x, y), 4.5, 4.5)
            else:
                p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(fill))
                p.drawEllipse(QPointF(x, y), 4.5, 4.5)
            if intl and d["owned"] and d["place"] != "champ":
                p.setPen(QPen(QColor("#ffffff"), 1)); p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(x, y), 7, 7)
            label = {"third": "3위", "fourth": "4위"}.get(d["place"]) or ("진행" if d["live"] else "")
            if label:
                p.setPen(QColor("#dddddd"))
                p.drawText(QRect(int(x) - 20, int(y) - 19, 40, 14), Qt.AlignmentFlag.AlignCenter, label)
        p.end()


class OwnerWindow(QDialog):
    changed = pyqtSignal()          # 이름 변경·대표 구단 저장 뒤(메인 화면 상자 갱신용)
    open_record = pyqtSignal(str, int)      # [2026-12-22] 기록실 버튼("manager"/"player"/"team", id) — 메인 화면이 창 하나로 연다
    money_changed = pyqtSignal()    # [2026-12-22] 감독 위약금으로 내 재산이 바뀐 뒤(메인 화면 재산 갱신용)
    buy_requested = pyqtSignal()    # [2026-12-24 신민용 요청] '구단 구매하기' — 메인 화면 상자의 구매 창을 같이 쓴다(창은 하나만)

    def __init__(self, parent=None, team_id=None):
        super().__init__(parent)
        self.setWindowTitle("내 구단")
        self.setModal(False)
        self.setStyleSheet(_QSS)
        self.resize(1240, 760)
        self._tid = None
        self._hist = []
        self._comps = []                # owner_records.comp_history — 컵·클럽 대항전
        self._mode = "league"           # 순위 기록 필터: league / cup / club
        self._decade = None
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self._build_left())
        split.addWidget(self._build_right())
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([500, 740])
        v.addWidget(split, 1)
        self.refresh(select=team_id)          # team_id 없으면 오른쪽은 비어 있는 채로 연다

    # ── 왼쪽: 메인 화면 구단 · 구매한 구단 · 매각한 구단(그리드) ────────
    _GRID_COLS = ["구단", "리그", "나라·부수", ""]

    def _build_left(self):
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 4, 0)
        lay.setSpacing(6)
        t1 = QLabel(f"⭐ 메인 화면 구단 (최대 {CO.FEATURED_MAX}개)")
        t1.setObjectName("secTitle")
        lay.addWidget(t1)
        self.feat_grid = self._club_grid()
        lay.addWidget(self.feat_grid)
        # [2026-12-23 신민용 확정] 관전 기록(경기 상세)은 메인 화면에 올린 구단만 — controlled_matches.target_team_ids
        self.feat_note = QLabel("여기 올린 구단의 1군 경기만 경기 상세(라인업·평점·득점자)가 남습니다. "
                                "내리면 다음 경기부터 남지 않고, 이미 남은 기록은 계속 볼 수 있습니다.")
        self.feat_note.setWordWrap(True)
        self.feat_note.setStyleSheet("color:#9a9a9a; font-size:11px;")
        lay.addWidget(self.feat_note)
        t2 = QLabel("🏟️ 내 구단")
        t2.setObjectName("secTitle")
        # [2026-12-23] 구단 창설 — 1주차가 아니거나 올해 이미 만들었으면 잠그고 이유를 버튼 아래에 적는다
        self.found_why = QLabel("")
        self.found_why.setStyleSheet("color:#999999; font-size:11px;")
        self.found_why.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.buy_btn = QPushButton("🏟️ 구단 구매하기")
        self.buy_btn.setAutoDefault(False)
        self.buy_btn.clicked.connect(self.buy_requested.emit)
        self.found_btn = QPushButton("🏗 내 구단 만들기")
        self.found_btn.setObjectName("saveBtn")
        self.found_btn.clicked.connect(self._on_found)
        hr = QHBoxLayout()
        hr.addWidget(t2)
        hr.addStretch(1)
        hr.addWidget(self.buy_btn)
        hr.addWidget(self.found_btn)
        lay.addLayout(hr)
        lay.addWidget(self.found_why)
        self.own_grid = self._club_grid()
        lay.addWidget(self.own_grid, 1)
        self.sold_title = QLabel("매각한 구단")
        self.sold_title.setObjectName("secTitle")
        self.sold_title.setStyleSheet("color:#888888;")
        lay.addWidget(self.sold_title)
        self.sold_grid = self._club_grid()
        lay.addWidget(self.sold_grid)
        self._grids = (self.feat_grid, self.own_grid, self.sold_grid)
        return box

    def _club_grid(self):
        g = QTableWidget(0, len(self._GRID_COLS))
        g.setObjectName("clubGrid")
        g.setHorizontalHeaderLabels(self._GRID_COLS)
        g.verticalHeader().setVisible(False)
        g.verticalHeader().setDefaultSectionSize(28)
        g.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        g.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        g.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        g.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        g.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        g.setWordWrap(False)
        hh = g.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        # 버튼 칸 — 칸 너비 자동 맞춤은 버튼 크기를 세지 않아 글자가 잘렸다. 가장 긴 버튼 글자에 맞춰 고정한다.
        b = QPushButton("올리기")
        b.setObjectName("upBtn")
        b.setStyleSheet(_QSS)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        g.setColumnWidth(3, max(b.sizeHint().width(), QFontMetrics(b.font()).horizontalAdvance("올리기") + 22) + 14)
        hh.setMinimumSectionSize(40)
        g.cellClicked.connect(lambda r, _c, grid=g: self._on_grid_click(grid, r))
        return g

    def _fit_grid(self, g, min_rows=1):
        """행 수만큼만 높이를 잡는다(메인 화면 구단·매각한 구단 칸이 빈 공간을 먹지 않게)."""
        n = max(min_rows, g.rowCount())
        g.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        g.setFixedHeight(g.horizontalHeader().sizeHint().height() + n * g.verticalHeader().defaultSectionSize()
                         + 2 * g.frameWidth() + 2)

    # ── 오른쪽: 고른 구단 상세 ─────────────────────────────────────────
    def _build_right(self):
        self.right_stack = QStackedWidget()
        ph = QLabel("왼쪽에서 구단을 누르면 여기에 정보가 뜹니다")
        ph.setObjectName("placeholder")
        ph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.right_stack.addWidget(ph)
        self.right_stack.addWidget(self._build_detail())
        return self.right_stack

    def _build_detail(self):
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(4, 0, 0, 0)
        lay.setSpacing(6)
        card = QFrame(); card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 10, 12, 10)
        cl.setSpacing(4)
        top = QHBoxLayout()
        self.name_lbl = QLabel("")
        self.name_lbl.setObjectName("clubName")
        self.orig_lbl = QLabel("")
        self.orig_lbl.setObjectName("sub")
        self.rename_btn = QPushButton("✏️ 이름 변경")
        self.rename_btn.clicked.connect(self._on_rename)
        self.wb_btn = QPushButton("🏟 세계 축구 기록실에서 보기")
        self.wb_btn.setObjectName("wbBtn")
        self.wb_btn.clicked.connect(self._on_world_browser)
        top.addWidget(self.name_lbl)
        top.addWidget(self.orig_lbl)
        top.addStretch(1)
        self.ops_btn = QPushButton("🛠 운영")
        self.ops_btn.setObjectName("saveBtn")
        self.ops_btn.clicked.connect(self._on_ops)
        top.addWidget(self.rename_btn)
        top.addWidget(self.ops_btn)
        top.addWidget(self.wb_btn)
        cl.addLayout(top)
        self.live_lbl = QLabel("")
        self.live_lbl.setTextFormat(Qt.TextFormat.RichText)
        cl.addWidget(self.live_lbl)
        self.money_lbl = QLabel("")
        self.money_lbl.setTextFormat(Qt.TextFormat.RichText)
        cl.addWidget(self.money_lbl)
        self.trophy_lbl = QLabel("")
        self.trophy_lbl.setWordWrap(True)
        self.trophy_lbl.setStyleSheet("color:#ffcc33;font-size:12px;")
        cl.addWidget(self.trophy_lbl)
        lay.addWidget(card)

        self.tabs = QTabWidget()
        # 순위 기록
        rk = QWidget()
        rl = QVBoxLayout(rk)
        rl.setContentsMargins(8, 8, 8, 8)
        # [2026-12-22 신민용 확정] 리그 | 컵 | 클럽 대항전 — 컵이 여러 개면 옆에서 고른다
        filt = QHBoxLayout()
        self.mode_btns = {}
        for mode, text in (("league", "리그"), ("cup", "컵"), ("club", "클럽 대항전")):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setStyleSheet("QPushButton:checked{background:#2d4a6b;color:#ffffff;border-color:#4a7ab0;}")
            b.clicked.connect(lambda _=False, m=mode: self._set_mode(m))
            self.mode_btns[mode] = b
            filt.addWidget(b)
        self.mode_btns["league"].setChecked(True)
        self.comp_combo = QComboBox()
        self.comp_combo.setMinimumWidth(190)
        self.comp_combo.setStyleSheet("QComboBox{background:#2a2a2a;color:#dddddd;border:1px solid #444;border-radius:4px;padding:3px 8px;}"
                                      "QComboBox QAbstractItemView{background:#2a2a2a;color:#dddddd;selection-background-color:#34404c;}")
        self.comp_combo.currentIndexChanged.connect(lambda *_a: self._draw_rank())
        self.comp_combo.setVisible(False)
        filt.addSpacing(8)
        filt.addWidget(self.comp_combo)
        filt.addStretch(1)
        rl.addLayout(filt)
        nav = QHBoxLayout()
        self.prev_btn = QPushButton("◀ 이전 10년")
        self.next_btn = QPushButton("다음 10년 ▶")
        self.decade_lbl = QLabel("")
        self.decade_lbl.setStyleSheet("color:#dddddd;font-weight:bold;")
        self.prev_btn.clicked.connect(lambda: self._move_decade(-10))
        self.next_btn.clicked.connect(lambda: self._move_decade(10))
        legend = self.legend = QLabel("")
        legend.setTextFormat(Qt.TextFormat.RichText)
        legend.setObjectName("sub")
        nav.addWidget(self.prev_btn)
        nav.addWidget(self.decade_lbl)
        nav.addWidget(self.next_btn)
        nav.addStretch(1)
        nav.addWidget(legend)
        rl.addLayout(nav)
        self.chart = RankChart()
        self.stage_chart = StageChart()
        self.season_tbl = self._table(["연도", "리그", "순위", "전적", "승점", "결과", "소유"])
        self.comp_tbl = self._table(["연도", "대회", "성적", "전적", "소유"])
        self.chart_stack, self.table_stack = QStackedWidget(), QStackedWidget()
        for st, a, b in ((self.chart_stack, self.chart, self.stage_chart), (self.table_stack, self.season_tbl, self.comp_tbl)):
            st.addWidget(a)
            st.addWidget(b)
        rl.addWidget(self.chart_stack, 3)
        rl.addWidget(self.table_stack, 2)
        self.tabs.addTab(rk, "📈 순위 기록")
        # 우승 기록
        self.trophy_tbl = self._table(["대회", "대회 국가", "우승", "연도"])
        self.tabs.addTab(self.trophy_tbl, "🏆 우승 기록")
        # 구단주 거래(구매·매각·예산 이동 ± — 내 재산 기준)
        st = QWidget()
        sl = QVBoxLayout(st)
        sl.setContentsMargins(8, 8, 8, 8)
        self.stmt_sum = QLabel("")
        self.stmt_sum.setTextFormat(Qt.TextFormat.RichText)
        self.stmt_sum.setWordWrap(True)
        sl.addWidget(self.stmt_sum)
        self.stmt_tbl = self._table(["시점", "항목", "금액(내 재산 ±)", "비고"])
        sl.addWidget(self.stmt_tbl, 1)
        self.tabs.addTab(st, "🏦 구단주 거래")
        lay.addWidget(self.tabs, 1)
        return box

    @staticmethod
    def _table(cols):
        t = QTableWidget(0, len(cols))
        t.setHorizontalHeaderLabels(cols)
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        t.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        hh = t.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hh.setStretchLastSection(True)
        return t

    @staticmethod
    def _cell(t, i, j, text, color=None, align=None):
        it = QTableWidgetItem(text)
        if color:
            it.setForeground(QColor(color))
        if align is not None:
            it.setTextAlignment(align | Qt.AlignmentFlag.AlignVCenter)
        t.setItem(i, j, it)

    # ── 목록 ──────────────────────────────────────────────────────────
    def refresh(self, select=None):
        """목록 다시 읽기. select가 있으면 그 구단 정보를 띄우고, 없으면 지금 보던 구단을 그대로(처음엔 비어 있음)."""
        if getattr(self, "_fresh", False) or getattr(self, "_drawn", False):
            return
        from database import get_conn
        conn = get_conn()
        owned = [int(o["team_id"]) for o in CO.current_ownerships(conn)]
        featured = CO.featured_team_ids(conn)
        try:
            sold = [int(r[0]) for r in conn.execute(
                "SELECT team_id FROM club_ownership WHERE end_year IS NOT NULL GROUP BY team_id ORDER BY MAX(id) DESC")]
        except Exception:
            sold = []
        sold = [t for t in sold if t not in owned]
        self._sync_found(conn)
        info = self._club_infos(conn, owned + sold)
        self._fill_grid(self.feat_grid, featured, info, "down")
        self._fill_grid(self.own_grid, owned, info, "up", list(featured))
        self._fill_grid(self.sold_grid, sold, info, None)
        self._fit_grid(self.feat_grid, CO.FEATURED_MAX)   # 칸 3개 자리는 늘 잡아 둔다(올리고 내려도 아래가 출렁이지 않게)
        self._fit_grid(self.sold_grid, 1)
        self.sold_title.setVisible(bool(sold))
        self.sold_grid.setVisible(bool(sold))
        target = select if select is not None else self._tid
        if target is not None and target not in owned + sold:
            target = None
        self._select(target)
        self._sync_ops()

    def _club_infos(self, conn, ids):
        """{tid: (표시 이름, 리그 이름, "나라 N부")}."""
        if not ids:
            return {}
        names = CO.display_team_names(ids, conn)
        out = {}
        for tid, tname, lname, tier, cname in conn.execute(
                f"""SELECT t.id, t.name, l.name, l.tier, cn.name FROM teams t LEFT JOIN leagues l ON l.id=t.league_id
                    LEFT JOIN countries cn ON cn.id=l.country_id WHERE t.id IN ({','.join('?' * len(ids))})""", ids):
            p = None if lname else CF.preparing(tid, conn)
            if p:                                          # 창설 준비 중 — 다음 시즌에 참가할 리그
                lname, tier, cname = p["league"] + " (준비 중)", p["tier"], p["country"]
            out[int(tid)] = (names.get(int(tid)) or tname, lname or "-",
                             f"{cname} {tier}부" if cname and tier else "-")
        return out

    def _fill_grid(self, g, ids, info, action, featured=()):
        g.blockSignals(True)
        g.clearSelection()
        g.setRowCount(len(ids))
        sold = action is None
        for i, tid in enumerate(ids):
            name, league, where = info.get(tid, ("?", "-", "-"))
            for j, text in enumerate((name, league, where)):
                it = QTableWidgetItem(text)
                it.setData(Qt.ItemDataRole.UserRole, tid)
                it.setToolTip(f"{name} | {league} | {where}")
                if j == 0:
                    f = it.font(); f.setBold(True); it.setFont(f)
                if sold:
                    it.setForeground(QColor("#888888"))
                elif j > 0:
                    it.setForeground(QColor("#b0b0b0"))
                g.setItem(i, j, it)
            if action == "down":
                b = QPushButton("내리기")
                b.setToolTip("메인 화면에서 내립니다")
                b.setObjectName("downBtn")
                b.clicked.connect(lambda _=False, t=tid: self._on_feature(t, False))
                g.setCellWidget(i, 3, self._wrap(b))
            elif action == "up":
                on = tid in featured
                full = len(featured) >= CO.FEATURED_MAX
                b = QPushButton("올라감" if on else "올리기")
                b.setToolTip("이미 메인 화면에 있습니다" if on else "메인 화면에 올립니다")
                b.setObjectName("upBtn")
                b.setEnabled(not on and not full)     # 3칸이 차 있으면 올리기 잠금(먼저 하나를 내려야 한다)
                if full and not on:
                    b.setToolTip(f"메인 화면이 가득 찼습니다({CO.FEATURED_MAX}개) — 위에서 하나를 내린 뒤 올릴 수 있습니다")
                b.clicked.connect(lambda _=False, t=tid: self._on_feature(t, True))
                g.setCellWidget(i, 3, self._wrap(b))
            else:
                g.setItem(i, 3, QTableWidgetItem(""))
        if not ids and action == "down":
            g.setRowCount(1)
            it = QTableWidgetItem("메인 화면에 올린 구단이 없습니다")
            it.setForeground(QColor("#777777"))
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            g.setItem(0, 0, it)
            g.setSpan(0, 0, 1, 4)
        else:
            g.clearSpans()
        g.blockSignals(False)

    @staticmethod
    def _wrap(btn):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(4, 2, 4, 2)
        h.addWidget(btn)
        return w

    def _on_grid_click(self, grid, row):
        it = grid.item(row, 0)
        tid = it.data(Qt.ItemDataRole.UserRole) if it is not None else None
        if tid is None:
            return
        self._select(tid, source=grid)

    def _select(self, tid, source=None):
        """그 구단 줄을 고른 상태로(다른 그리드 선택은 지움) 오른쪽에 정보를 띄운다. tid None = 오른쪽 비움."""
        for g in self._grids:
            g.blockSignals(True)
            g.clearSelection()
            if tid is not None and (source is None or g is source):
                for r in range(g.rowCount()):
                    it = g.item(r, 0)
                    if it is not None and it.data(Qt.ItemDataRole.UserRole) == tid:
                        g.selectRow(r)
                        break
                if source is None and g.selectedItems():
                    source = g
            g.blockSignals(False)
        self.show_club(tid)

    def _on_feature(self, tid, add):
        r = CO.feature_add(tid) if add else CO.feature_remove(tid)
        if not r.get("ok"):
            QMessageBox.information(self, "메인 화면 구단", r.get("reason") or "바꾸지 못했습니다")
            return
        self.refresh()
        self.changed.emit()

    # ── 상세 ──────────────────────────────────────────────────────────
    def show_club(self, tid):
        """[2026-12-19 신민용 리포트: "우측에 화면 띄워질 때 딜레이"] 가벼운 줄(이름·이번 시즌 순위·가격·구단주 거래)을
        먼저 그리고, 무거운 부분(역대 기록 → 그래프·시즌 표·우승)은 화면이 한 번 뜬 뒤에 채운다.
        역대 기록은 게임 시점(연·주·일)이 그대로인 동안 구단별로 기억해 두므로 같은 구단을 다시 누르면 바로 뜬다."""
        self._tid = tid
        self._load_gen = getattr(self, "_load_gen", 0) + 1
        if tid is None:
            self.right_stack.setCurrentIndex(0)          # 아무 구단도 안 골랐으면 오른쪽은 비워 둔다
            self._hist = []
            self._comps = []
            self._decade = None
            return
        self.right_stack.setCurrentIndex(1)
        from database import get_conn
        conn = get_conn()
        orig = CO.original_team_name(tid, conn)
        name = CO.display_team_name(tid, orig, conn)
        owning = CO.current_ownership(tid, conn) is not None
        self.name_lbl.setText(name)
        self.orig_lbl.setText(f"(원래 이름: {orig})" if name != orig else "")
        renamed = name != orig
        self.rename_btn.setText("✏️ 이름 변경" if RENAME_ENABLED else "↩ 원래 이름으로")
        self.rename_btn.setVisible(owning and (RENAME_ENABLED or renamed))
        self.ops_btn.setVisible(owning)
        self._fill_live(conn)
        self._fill_money(conn)
        self._fill_statement(conn)
        cached = self._cache_get(conn, tid)
        if cached is not None:
            self._apply_heavy(cached)
            return
        self._hist = []
        self._comps = []
        self._decade = None
        self.trophy_lbl.setText("🏆 불러오는 중…")
        for t in (self.season_tbl, self.trophy_tbl, self.comp_tbl):
            t.setRowCount(0)
        self.chart.set_data([], None, loading=True)
        self.stage_chart.set_comp(None, None, loading=True)
        self.decade_lbl.setText("")
        self.prev_btn.setEnabled(False); self.next_btn.setEnabled(False)
        gen = self._load_gen
        QTimer.singleShot(0, lambda: self._load_heavy(tid, gen))

    def _stamp(self, conn):
        r = conn.execute("SELECT current_year, current_week, current_day FROM season_state WHERE id=1").fetchone()
        return tuple(r) if r else None

    def _cache_get(self, conn, tid):
        c = getattr(self, "_heavy_cache", {}).get(tid)
        return c[1] if c and c[0] == self._stamp(conn) else None

    def _load_heavy(self, tid, gen):
        if gen != self._load_gen or tid != self._tid:
            return                                       # 그 사이 다른 구단을 눌렀다
        from database import get_conn
        conn = get_conn()
        try:
            years = OR._team_years(tid)
        except Exception as e:
            print(f"[구단주] 구단 기록 읽기 오류({tid}): {e}")
            years = []
        data = {"tid": tid, "hist": OR.rank_history(tid, conn, years), "trophies": OR.trophy_summary(tid, conn, years),
                "comps": OR.comp_history(tid, conn)}
        cache = self.__dict__.setdefault("_heavy_cache", {})
        if len(cache) > 30:
            cache.clear()
        cache[tid] = (self._stamp(conn), data)
        if gen == self._load_gen and tid == self._tid:
            self._apply_heavy(data)

    def _apply_heavy(self, data):
        self._hist = data["hist"]
        self._comps = data["comps"]
        trophies = data["trophies"]
        self.trophy_lbl.setText("🏆 " + (OR.trophy_text(trophies) if trophies else "우승 기록 없음"))
        self._fill_seasons()
        self._fill_trophies(trophies)
        last = max([d["year"] for d in self._hist] + [r["year"] for c in self._comps for r in c["rows"]], default=None)
        self._decade = (last // 10) * 10 if last is not None else None
        self._set_mode(self._mode)

    def refresh_live(self):
        """주간 진행 뒤 가벼운 갱신 — 이번 시즌 순위·가격 줄만(그래프·표는 창을 다시 열거나 구단을 다시 고를 때).
        운영 창이 열려 있으면 그 창도(지금 보는 탭만)."""
        if getattr(self, "_drawn", False):
            return
        self._sync_ops()
        from database import get_conn
        conn = get_conn()
        self._sync_found(conn)
        if self._tid is None:
            return
        self._fill_live(conn)
        self._fill_money(conn)

    def _fill_live(self, conn):
        st = None
        try:
            st = OR.live_standing(self._tid, conn)
        except Exception as e:
            print(f"[구단주] 순위 읽기 오류: {e}")
        text = self.live_text(st, CF.preparing(self._tid, conn) if not st else None)
        try:                 # [2026-12-26] 올해로 계약이 끝나는데 아직 안 정한 감독(1군·B군)
            from club import owner_manager as OM
            wait = [x["name"] for x in OM.expiring(conn, self._tid) if not x["next"] and x["choice"] != "renew"]
            if wait:
                text += f"<br><b style='color:#ff8844'>⏳ 올해로 계약이 끝나는 감독: {', '.join(wait)}</b> — 🛠 운영 > 감독·코치에서 정하세요"
        except Exception as e:
            print(f"[구단주] 감독 계약 만료 읽기 오류: {e}")
        self.live_lbl.setText(text)

    @staticmethod
    def live_text(st, prep=None):
        """이번 시즌 순위 줄(운영 창 머리와 같이 쓴다). st = owner_records.live_standing 결과, prep = club_founding.preparing 결과."""
        if prep:
            lg, y = f"{prep['league']} ({prep['tier']}부)", prep["year"]
            return (f"{prep['country']} · <b style='color:#ffdd44'>창설 준비 중</b> — "
                    + (f"<b style='color:#ff8844'>감독을 뽑아야 참가</b> · 지금 뽑으면 {y}시즌부터 {lg}" if not prep["manager"] else
                       f"{'새 감독 ' + str(y - 1) + '년 1주 부임 · ' if prep['manager'] == 'next' else ''}{y}시즌부터 {lg} 참가"))
        if not st:
            return "<span style='color:#888'>리그 정보 없음</span>"
        zone = st.get("zone")
        col = OR.ZONE_COLOR.get(zone, "#ffffff")
        if st.get("played"):
            rank = f"<b style='color:{col}'>{st['rank']}위 / {st['total']}팀</b>" + \
                   (f" <span style='color:{col}'>({OR.ZONE_TEXT[zone]})</span>" if zone else "")
            rec = f" · {st['w']}승 {st['d']}무 {st['l']}패 · 승점 {st['pts']} · 득실 {st['gd']:+d}"
        else:
            rank, rec = f"<b>개막 전</b> ({st['total']}팀)", ""
        return (f"{st['country']} · {st['league']} ({st['tier']}부) · {st['year']}시즌 {rank}{rec}")

    def _fill_money(self, conn):
        items, s = OR.statement(self._tid, conn)
        o = CO.current_ownership(self._tid, conn)
        plc = "#00cc44" if s["pl"] > 0 else ("#ff6644" if s["pl"] < 0 else "#cccccc")
        if o:
            self.money_lbl.setText(
                (f"창설 {o['start_year']}년 {o['start_week']}주 · 창설비 {_fmt(o['price_paid'])} · 매각가 {_fmt(s['value'])} · "
                 if s["founded"] else
                 f"구매 {o['start_year']}년 {o['start_week']}주 · 구매가 {_fmt(o['price_paid'])} · 지금 가격 {_fmt(s['value'])} · ") + (f"구단 예산 {_fmt(s['budget'])} · " if s["budget"] else "") +
                f"평가 손익 <b style='color:{plc}'>{_signed(s['pl'])}</b>")
        else:
            self.money_lbl.setText(f"매각한 구단 · 실현 손익 <b style='color:{plc}'>{_signed(s['pl'])}</b>")

    def _fill_seasons(self):
        t = self.season_tbl
        rows = list(reversed(self._hist))
        t.setRowCount(len(rows))
        c = Qt.AlignmentFlag.AlignCenter
        for i, d in enumerate(rows):
            col = "#ffcc33" if (d["title"] and not d["live"]) else None
            self._cell(t, i, 0, str(d["year"]) + (" (진행)" if d["live"] else ""), align=c)
            self._cell(t, i, 1, f"{d['league']} ({d['tier']}부)")
            self._cell(t, i, 2, f"{d['rank']}/{d['total']}", col, c)
            self._cell(t, i, 3, d["record"])
            self._cell(t, i, 4, "" if d["pts"] is None else str(d["pts"]), align=c)
            res = _RESULT_TEXT.get(d.get("result") or "", "")
            if d["title"] and not d["live"]:
                res = "우승" + (f" · {res}" if res else "")
            mk = _RESULT_MARK.get(d.get("result") or "")
            self._cell(t, i, 5, res, col or (mk[1] if mk else None), c)
            self._cell(t, i, 6, "●" if d["owned"] else "", "#00cc44", c)

    def _fill_trophies(self, groups):
        """대회 | 대회 국가(부수) | 우승 | 연도 — 예: K리그1 | 대한민국(1부) · 카라바오컵 | 잉글랜드(1부/4부)."""
        t = self.trophy_tbl
        t.setRowCount(len(groups) or 1)
        if not groups:
            self._cell(t, 0, 0, "우승 기록 없음", "#888888")
            for j in (1, 2, 3):
                self._cell(t, 0, j, "")
            return
        for i, g in enumerate(groups):
            self._cell(t, i, 0, g["title"], "#ffcc33")
            self._cell(t, i, 1, g.get("where") or "")
            self._cell(t, i, 2, f"{g['count']}회", align=Qt.AlignmentFlag.AlignCenter)
            self._cell(t, i, 3, ", ".join(str(y) for y in g["years"]))

    def _fill_statement(self, conn):
        items, s = OR.statement(self._tid, conn)
        t = self.stmt_tbl
        t.setRowCount(len(items))
        for i, it in enumerate(reversed(items)):
            self._cell(t, i, 0, f"{it['year']}년 {it['week']}주" if it.get("year") else "-")
            self._cell(t, i, 1, it["item"])
            amt = it["amount"]
            self._cell(t, i, 2, "" if amt is None else _signed(amt),
                       None if not amt else ("#00cc44" if amt > 0 else "#ff6644"),
                       Qt.AlignmentFlag.AlignRight)
            self._cell(t, i, 3, it.get("note") or "")
        plc = "#00cc44" if s["pl"] > 0 else ("#ff6644" if s["pl"] < 0 else "#cccccc")
        lines = [f"낸 돈: {'창설' if s['founded'] else '구매'} {_fmt(s['paid'])}" + (f" + 예산 투자 {_fmt(s['invested'])}" if s["invested"] else "")
                 + (f" + 감독·코치 위약금 {_fmt(s['severance'])}" if s.get("severance") else "")
                 + (f" + 감독·코치 연봉 {_fmt(s['staff'])}" if s.get("staff") else ""),
                 f"받은 돈: {_fmt(s['returned'])}"]
        if s["owning"]:
            lines.append(f"지금 가치: {'매각가' if s['founded'] else '구단 가격'} {_fmt(s['value'])}" + (f" + 남은 예산 {_fmt(s['budget'])}" if s["budget"] else ""))
            lines.append(f"평가 손익: <b style='color:{plc}'>{_signed(s['pl'])}</b>")
        else:
            lines.append(f"실현 손익: <b style='color:{plc}'>{_signed(s['pl'])}</b>")
        lines.append("<span style='color:#777'>※ 구단 가격에는 B군도 포함됩니다. 선수 연봉·중계권 같은 구단 수입·지출은 없습니다 — 사고판 돈, 감독·코치 연봉과 위약금만.</span>")
        self.stmt_sum.setText("<br>".join(lines))

    # ── 그래프(10년 단위) ─────────────────────────────────────────────
    def _move_decade(self, step):
        if self._decade is not None:
            self._decade += step
            self._draw_chart()

    def _set_mode(self, mode):
        """[2026-12-22] 리그 | 컵 | 클럽 대항전. 고를 대회 목록은 이 구단이 실제로 나간 것만."""
        self._mode = mode
        for m, b in self.mode_btns.items():
            b.setChecked(m == mode)
        cb, cur = self.comp_combo, self.comp_combo.currentData()
        cb.blockSignals(True)
        cb.clear()
        for c in self._comps:
            if c["group"] == mode:
                cb.addItem(c["name"], c["key"])
        cb.setCurrentIndex(max(0, cb.findData(cur)))
        cb.blockSignals(False)
        cb.setVisible(cb.count() > 0)
        self._draw_rank()

    def _comp(self):
        key = self.comp_combo.currentData()
        return next((c for c in self._comps if c["group"] == self._mode and c["key"] == key), None)

    def _draw_rank(self):
        league = self._mode == "league"
        self.chart_stack.setCurrentIndex(0 if league else 1)
        self.table_stack.setCurrentIndex(0 if league else 1)
        dot = "<span style='color:{}'>●</span> {}  "
        own = dot.format("#00cc44", "소유한 시즌") + dot.format("#9a9a9a", "그 밖")
        tail = "○ 진행 중  <span style='color:#ffcc33'>★</span> 우승"
        if league:
            self.legend.setText(own + tail + "  <span style='color:#00cc44'>▲</span> 승격  <span style='color:#ff4444'>▼</span> 강등")
        elif self._mode == "cup":
            self.legend.setText(own + tail)
        else:
            c = self._comp()
            kinds = ("cwc",) if c and c["key"] == "cwc" else ("champions", "europa", "conference")
            self.legend.setText("".join(dot.format(_COMP_COLOR[k], _COMP_TEXT[k]) for k in kinds) + "◎ 소유한 시즌  " + tail)
        if not league:
            self._fill_comp()
        self._draw_chart()

    def _fill_comp(self):
        t, c = self.comp_tbl, self._comp()
        rows = list(reversed(c["rows"])) if c else []
        t.setRowCount(len(rows))
        mid = Qt.AlignmentFlag.AlignCenter
        for i, d in enumerate(rows):
            col = {"champ": _CHAMP_COLOR, "runner": "#dddddd"}.get(d["place"])
            self._cell(t, i, 0, str(d["year"]) + (" (진행)" if d["live"] else ""), align=mid)
            self._cell(t, i, 1, d["comp"], _COMP_COLOR.get(d["kind"]))
            self._cell(t, i, 2, d["result"], col, mid)
            self._cell(t, i, 3, d["record"])
            self._cell(t, i, 4, "●" if d["owned"] else "", "#00cc44", mid)

    def _draw_chart(self):
        comp = self._comp() if self._mode != "league" else None
        if self._decade is None:
            self.chart.set_data([], None)
            self.stage_chart.set_comp(None, None)
            self.decade_lbl.setText("")
            self.prev_btn.setEnabled(False); self.next_btn.setEnabled(False)
            return
        ys = [d["year"] for d in self._hist] + [d["year"] for d in (comp["rows"] if comp else [])]
        first = (min(ys) // 10) * 10 if ys else self._decade
        last = (max(ys) // 10) * 10 if ys else self._decade
        self._decade = max(first, min(last, self._decade))
        self.decade_lbl.setText(f"  {self._decade}~{self._decade + 9}  ")
        self.prev_btn.setEnabled(self._decade > first)
        self.next_btn.setEnabled(self._decade < last)
        self.chart.set_data(self._hist, self._decade)
        self.stage_chart.set_comp(comp, self._decade)

    # ── 행동 ──────────────────────────────────────────────────────────
    def _sync_found(self, conn):
        why = CF.found_block(conn)
        self.found_btn.setEnabled(not why)
        self.found_why.setText(f"내 구단 만들기: {why}" if why else "")
        self.found_why.setVisible(bool(why))

    def _on_found(self):
        from founding.club_found_window import ClubFoundWindow
        win = ClubFoundWindow(self)
        win.exec()
        tid = win.made
        win.deleteLater()
        if tid is not None:
            self.refresh(select=tid)
            QTimer.singleShot(0, self._after_found)        # 이 창을 먼저 그리고 나서 메인 화면 → 저장 순서로

    def _after_found(self):
        self._fresh = True                 # 메인 화면이 이 창까지 다시 읽게 하는데, 방금 읽었으므로 그 한 번은 건너뛴다
        try:
            self.changed.emit()
            self.money_changed.emit()
        finally:
            self._fresh = False
        QTimer.singleShot(200, CO.save_soon)

    def _on_ops(self):
        """운영 창 — 하나만. 이미 열려 있으면 그 창을 고른 구단으로 바꿔 앞으로."""
        if self._tid is None:
            return
        win = getattr(self, "_ops_win", None)
        if win is None:
            from ui.owner_ops_window import OwnerOpsWindow
            win = self._ops_win = OwnerOpsWindow(self)
            self.finished.connect(win.close)          # 내 구단 창을 닫으면 같이 닫힌다
            win.changed.connect(self._on_ops_changed)
            win.open_record.connect(self.open_record)
        win.set_team(self._tid)
        win.show()
        win.raise_()
        win.activateWindow()

    def _on_ops_changed(self):
        """운영 창에서 감독을 바꾼 뒤 — 이 창의 손익·거래 줄과 메인 화면 재산을 다시 읽는다."""
        self.refresh(select=self._tid)      # 이 창과 운영 창(_sync_ops)을 한 번 갱신
        self._drawn = True                  # [2026-12-25] 메인 화면 갱신이 방금 그린 두 창을 다시 읽지 않게
        try:
            self.money_changed.emit()
        finally:
            self._drawn = False

    def _sync_ops(self):
        """열려 있는 운영 창을 지금 상태로 — 그 구단을 팔았으면 닫는다."""
        win = getattr(self, "_ops_win", None)
        if win is None or not win.isVisible():
            return
        if CO.current_ownership(win._tid) is None:
            win.close()
        else:
            win.refresh()

    def _on_rename(self):
        if self._tid is None:
            return
        from database import get_conn
        conn = get_conn()
        orig = CO.original_team_name(self._tid, conn)
        if not RENAME_ENABLED:                        # 숨김 상태 — 예전에 바꾼 이름을 되돌리기만
            if QMessageBox.question(self, "원래 이름으로", f"구단 이름을 원래 이름 \"{orig}\"(으)로 되돌립니다.\n"
                                    "지금은 이름을 다시 바꿀 수 없습니다. 되돌릴까요?") == QMessageBox.StandardButton.Yes:
                CO.rename_club(self._tid, "", conn)
                self.refresh(select=self._tid)
                self.changed.emit()
            return
        cur = CO.display_team_names([self._tid], conn).get(self._tid, "")
        dlg = QDialog(self)
        dlg.setWindowTitle("구단 이름 변경")
        dlg.setStyleSheet("QDialog{background:#1e1e1e;color:#ccc;} QLabel{color:#999;font-size:11px;}")
        dlg.setMinimumWidth(320)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(f"원래 이름: {orig}\n이 구단에 붙일 이름을 지어주세요."))
        ed = QLineEdit(cur)
        ed.setMaxLength(CO.CLUB_NAME_MAX)
        ed.setPlaceholderText(f"비워두면 다시 \"{orig}\"로 표시됩니다")
        ed.setStyleSheet("QLineEdit{background:#161616;color:#eee;font-size:13px;border:1px solid #333;"
                         "border-radius:4px;padding:6px 8px;} QLineEdit:focus{border:1px solid #4da6ff;}")
        ed.selectAll()
        lay.addWidget(ed)
        row = QHBoxLayout()
        ok, no = QPushButton("저장"), QPushButton("취소")
        row.addStretch(1); row.addWidget(no); row.addWidget(ok)
        lay.addLayout(row)
        ok.clicked.connect(dlg.accept); no.clicked.connect(dlg.reject); ed.returnPressed.connect(dlg.accept)
        accepted = dlg.exec() == QDialog.DialogCode.Accepted
        text = ed.text()
        dlg.deleteLater()
        if not accepted:
            return
        r = CO.rename_club(self._tid, text, conn)
        if not r.get("ok"):
            QMessageBox.information(self, "구단 이름 변경", r.get("reason") or "바꾸지 못했습니다")
            return
        self.refresh(select=self._tid)
        self.changed.emit()

    def _on_world_browser(self):
        """[2026-12-22 신민용 요청] 누를 때마다 새 창을 만들지 않고 메인 화면의 기록실 창 하나를 같이 쓴다."""
        if self._tid is not None:
            self.open_record.emit("team", int(self._tid))