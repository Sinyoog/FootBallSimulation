# -*- coding: utf-8 -*-
"""[2026-12-19 신설, 신민용 요청] 내 구단 창 — 메인 화면 '내 구단' 상자를 누르면 연다(창은 하나만, 가족 창과 같은 방식).

  · 왼쪽(그리드 — [2026-12-19 신민용 확정 배치]):
      맨 위 '메인 화면 구단'(최대 3개) — 구단 | 리그 | 나라·부수 | [메인에서 내리기]
      그 아래 '구매한 구단'(구매 순)   — 구단 | 리그 | 나라·부수 | [메인 화면 올리기](이미 올라간 구단은 '메인에 있음')
      맨 아래 '매각한 구단'(있을 때만, 회색) — 기록은 그대로 볼 수 있다.
    올리기·내리기는 누르는 즉시 저장되고 메인 화면 상자에 바로 반영된다(저장 버튼 없음).
  · 오른쪽: 처음엔 비어 있고, 왼쪽에서 구단 줄을 누르면 그 구단 정보가 뜬다:
      머리 — 구단 이름(바꾼 이름) · [이름 변경](소유 중일 때, 비우면 원래 이름) · [세계 축구 기록실에서 보기]
      요약 — 나라 · 리그(부수) · 이번 시즌 순위(현/전체, 승강 구역 색) · 전적 · 승점 / 구매 시점·구매가·지금 가격·평가 손익
      우승 — 대회 이름별 "K리그1 우승 3회 · K리그2 우승 1회"
      탭 — 순위 기록(꺾은선 그래프, 10년 단위로 넘김 + 시즌 표) · 우승 기록(대회별 횟수·연도) ·
           명세서(세계 축구 기록실 '구단 재정'과 같은 표 — 연도 선택 + 상반기/하반기/전체) · 구단주 거래(구매·매각 ±)
자료는 owner_records(읽기 전용)와 club_owner(이름 변경·대표 구단 저장)만 쓴다 — 이 파일에는 규칙이 없다."""
from PyQt6.QtCore import Qt, pyqtSignal, QRect, QPointF, QTimer
from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QFontMetrics, QBrush, QPolygonF
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTabWidget, QTableWidget,
                             QTableWidgetItem, QHeaderView, QAbstractItemView, QWidget, QLineEdit, QMessageBox,
                             QSplitter, QFrame, QStackedWidget, QComboBox, QScrollArea)

import club_owner as CO
import owner_records as OR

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
            champ = d["rank"] == 1 and not d["live"]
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


class OwnerWindow(QDialog):
    changed = pyqtSignal()          # 이름 변경·대표 구단 저장 뒤(메인 화면 상자 갱신용)

    def __init__(self, parent=None, team_id=None):
        super().__init__(parent)
        self.setWindowTitle("내 구단")
        self.setModal(False)
        self.setStyleSheet(_QSS)
        self.resize(1240, 760)
        self._tid = None
        self._hist = []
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
        t2 = QLabel("🏟️ 구매한 구단")
        t2.setObjectName("secTitle")
        lay.addWidget(t2)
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
        for c in (1, 2, 3):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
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
        top.addWidget(self.rename_btn)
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
        nav = QHBoxLayout()
        self.prev_btn = QPushButton("◀ 이전 10년")
        self.next_btn = QPushButton("다음 10년 ▶")
        self.decade_lbl = QLabel("")
        self.decade_lbl.setStyleSheet("color:#dddddd;font-weight:bold;")
        self.prev_btn.clicked.connect(lambda: self._move_decade(-10))
        self.next_btn.clicked.connect(lambda: self._move_decade(10))
        legend = QLabel("<span style='color:#00cc44'>●</span> 소유한 시즌  <span style='color:#9a9a9a'>●</span> 그 밖  "
                        "○ 진행 중  <span style='color:#ffcc33'>★</span> 우승  <span style='color:#00cc44'>▲</span> 승격  "
                        "<span style='color:#ff4444'>▼</span> 강등")
        legend.setTextFormat(Qt.TextFormat.RichText)
        legend.setObjectName("sub")
        nav.addWidget(self.prev_btn)
        nav.addWidget(self.decade_lbl)
        nav.addWidget(self.next_btn)
        nav.addStretch(1)
        nav.addWidget(legend)
        rl.addLayout(nav)
        self.chart = RankChart()
        rl.addWidget(self.chart, 3)
        self.season_tbl = self._table(["연도", "리그", "순위", "전적", "승점", "결과", "소유"])
        rl.addWidget(self.season_tbl, 2)
        self.tabs.addTab(rk, "📈 순위 기록")
        # 우승 기록
        self.trophy_tbl = self._table(["대회", "대회 국가", "우승", "연도"])
        self.tabs.addTab(self.trophy_tbl, "🏆 우승 기록")
        # 명세서 — [2026-12-19 신민용 확정] 세계 축구 기록실 팀 연도 펼침의 '구단 재정'과 같은 표(이적료·연봉 등)를
        # 연도·반기(상반기/하반기/전체)로 골라 본다. 금액 계산은 world_browser.get_team_season_finance 그대로.
        fw = QWidget()
        fl = QVBoxLayout(fw)
        fl.setContentsMargins(8, 8, 8, 8)
        ctrl = QHBoxLayout()
        ctrl.addWidget(QLabel("연도"))
        self.fin_year = QComboBox()
        self.fin_year.setMinimumWidth(90)
        self.fin_year.currentIndexChanged.connect(lambda *_a: self._on_fin_year())
        ctrl.addWidget(self.fin_year)
        ctrl.addSpacing(10)
        self.fin_btns = {}
        for mode, text in (("first", "상반기"), ("second", "하반기"), ("both", "전체")):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setStyleSheet("QPushButton:checked{background:#2d4a6b;color:#ffffff;border-color:#4a7ab0;}")
            b.clicked.connect(lambda _=False, m=mode: self._set_fin_mode(m))
            self.fin_btns[mode] = b
            ctrl.addWidget(b)
        ctrl.addStretch(1)
        fl.addLayout(ctrl)
        self.fin_scroll = QScrollArea()
        self.fin_scroll.setWidgetResizable(True)
        self.fin_scroll.setStyleSheet("QScrollArea{border:none;background:#1e1e1e;}")
        self.fin_scroll.viewport().setStyleSheet("background:#1e1e1e;")
        fl.addWidget(self.fin_scroll, 1)
        self._fin_mode = None
        self._fin_dirty = False
        self._fin_tab_idx = self.tabs.addTab(fw, "🧾 명세서")
        self.tabs.currentChanged.connect(self._on_tab_changed)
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

    def _club_infos(self, conn, ids):
        """{tid: (표시 이름, 리그 이름, "나라 N부")}."""
        if not ids:
            return {}
        names = CO.display_team_names(ids, conn)
        out = {}
        for tid, tname, lname, tier, cname in conn.execute(
                f"""SELECT t.id, t.name, l.name, l.tier, cn.name FROM teams t LEFT JOIN leagues l ON l.id=t.league_id
                    LEFT JOIN countries cn ON cn.id=l.country_id WHERE t.id IN ({','.join('?' * len(ids))})""", ids):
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
                b = QPushButton("메인에서 내리기")
                b.setObjectName("downBtn")
                b.clicked.connect(lambda _=False, t=tid: self._on_feature(t, False))
                g.setCellWidget(i, 3, self._wrap(b))
            elif action == "up":
                on = tid in featured
                full = len(featured) >= CO.FEATURED_MAX
                b = QPushButton("메인에 있음" if on else "메인 화면 올리기")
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
        먼저 그리고, 무거운 부분(역대 기록 → 그래프·시즌 표·우승, 명세서)은 화면이 한 번 뜬 뒤에 채운다.
        역대 기록은 게임 시점(연·주·일)이 그대로인 동안 구단별로 기억해 두므로 같은 구단을 다시 누르면 바로 뜬다.
        명세서(구단 재정 표)는 그 탭을 볼 때만 만든다."""
        self._tid = tid
        self._load_gen = getattr(self, "_load_gen", 0) + 1
        if tid is None:
            self.right_stack.setCurrentIndex(0)          # 아무 구단도 안 골랐으면 오른쪽은 비워 둔다
            self._hist = []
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
        self.rename_btn.setVisible(owning)
        self._fill_live(conn)
        self._fill_money(conn)
        self._fill_statement(conn)
        cached = self._cache_get(conn, tid)
        if cached is not None:
            self._apply_heavy(cached)
            return
        self._hist = []
        self._decade = None
        self.trophy_lbl.setText("🏆 불러오는 중…")
        for t in (self.season_tbl, self.trophy_tbl):
            t.setRowCount(0)
        self.chart.set_data([], None, loading=True)
        self.decade_lbl.setText("")
        self.prev_btn.setEnabled(False); self.next_btn.setEnabled(False)
        self.fin_year.blockSignals(True); self.fin_year.clear(); self.fin_year.blockSignals(False)
        self._set_fin_body(QLabel("불러오는 중…"))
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
        data = {"tid": tid, "hist": OR.rank_history(tid, conn, years), "trophies": OR.trophy_summary(tid, conn, years)}
        cache = self.__dict__.setdefault("_heavy_cache", {})
        if len(cache) > 30:
            cache.clear()
        cache[tid] = (self._stamp(conn), data)
        if gen == self._load_gen and tid == self._tid:
            self._apply_heavy(data)

    def _apply_heavy(self, data):
        from database import get_conn
        self._hist = data["hist"]
        trophies = data["trophies"]
        self.trophy_lbl.setText("🏆 " + (OR.trophy_text(trophies) if trophies else "우승 기록 없음"))
        self._fill_seasons()
        self._fill_trophies(trophies)
        last = self._hist[-1]["year"] if self._hist else None
        self._decade = (last // 10) * 10 if last is not None else None
        self._draw_chart()
        self._fill_fin_years(get_conn())

    def refresh_live(self):
        """주간 진행 뒤 가벼운 갱신 — 이번 시즌 순위·가격 줄만(그래프·표는 창을 다시 열거나 구단을 다시 고를 때)."""
        if self._tid is None:
            return
        from database import get_conn
        conn = get_conn()
        self._fill_live(conn)
        self._fill_money(conn)

    def _fill_live(self, conn):
        st = None
        try:
            st = OR.live_standing(self._tid, conn)
        except Exception as e:
            print(f"[구단주] 순위 읽기 오류: {e}")
        if not st:
            self.live_lbl.setText("<span style='color:#888'>리그 정보 없음</span>")
            return
        zone = st.get("zone")
        col = OR.ZONE_COLOR.get(zone, "#ffffff")
        if st.get("played"):
            rank = f"<b style='color:{col}'>{st['rank']}위 / {st['total']}팀</b>" + \
                   (f" <span style='color:{col}'>({OR.ZONE_TEXT[zone]})</span>" if zone else "")
            rec = f" · {st['w']}승 {st['d']}무 {st['l']}패 · 승점 {st['pts']} · 득실 {st['gd']:+d}"
        else:
            rank, rec = f"<b>개막 전</b> ({st['total']}팀)", ""
        self.live_lbl.setText(f"{st['country']} · {st['league']} ({st['tier']}부) · {st['year']}시즌 {rank}{rec}")

    def _fill_money(self, conn):
        items, s = OR.statement(self._tid, conn)
        o = CO.current_ownership(self._tid, conn)
        plc = "#00cc44" if s["pl"] > 0 else ("#ff6644" if s["pl"] < 0 else "#cccccc")
        if o:
            self.money_lbl.setText(
                f"구매 {o['start_year']}년 {o['start_week']}주 · 구매가 {_fmt(o['price_paid'])} · "
                f"지금 가격 {_fmt(s['value'])} · 구단 예산 {_fmt(s['budget'])} · "
                f"평가 손익 <b style='color:{plc}'>{_signed(s['pl'])}</b>")
        else:
            self.money_lbl.setText(f"매각한 구단 · 실현 손익 <b style='color:{plc}'>{_signed(s['pl'])}</b>")

    def _fill_seasons(self):
        t = self.season_tbl
        rows = list(reversed(self._hist))
        t.setRowCount(len(rows))
        c = Qt.AlignmentFlag.AlignCenter
        for i, d in enumerate(rows):
            col = "#ffcc33" if (d["rank"] == 1 and not d["live"]) else None
            self._cell(t, i, 0, str(d["year"]) + (" (진행)" if d["live"] else ""), align=c)
            self._cell(t, i, 1, f"{d['league']} ({d['tier']}부)")
            self._cell(t, i, 2, f"{d['rank']}/{d['total']}", col, c)
            self._cell(t, i, 3, d["record"])
            self._cell(t, i, 4, "" if d["pts"] is None else str(d["pts"]), align=c)
            res = _RESULT_TEXT.get(d.get("result") or "", "")
            if d["rank"] == 1 and not d["live"]:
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
        lines = [f"낸 돈: 구매 {_fmt(s['paid'])} + 예산 투자 {_fmt(s['invested'])}",
                 f"받은 돈: {_fmt(s['returned'])}"]
        if s["owning"]:
            lines.append(f"지금 가치: 구단 가격 {_fmt(s['value'])} + 남은 예산 {_fmt(s['budget'])}")
            lines.append(f"평가 손익: <b style='color:{plc}'>{_signed(s['pl'])}</b>")
        else:
            lines.append(f"실현 손익: <b style='color:{plc}'>{_signed(s['pl'])}</b>")
        lines.append("<span style='color:#777'>※ 아직 구단 수입·지출(연봉·중계권 등)은 없습니다 — 사고판 돈과 예산 이동만.</span>")
        self.stmt_sum.setText("<br>".join(lines))

    # ── 명세서(구단 재정 — 세계 축구 기록실과 같은 표) ───────────────
    def _fill_fin_years(self, conn):
        """연도 목록 = 이 구단 리그 기록이 있는 해 + 올해(최근부터). 처음엔 올해, 반기는 볼 수 있는 가장 최근 반기."""
        year_now = OR._state(conn)[0]
        years = sorted({d["year"] for d in self._hist} | ({year_now} if year_now else set()), reverse=True)
        self.fin_year.blockSignals(True)
        self.fin_year.clear()
        for y in years:
            self.fin_year.addItem(f"{y}년", y)
        self.fin_year.setCurrentIndex(0)
        self.fin_year.blockSignals(False)
        self._fin_mode = None
        self._on_fin_year()

    def _on_fin_year(self):
        import world_browser as wb
        from database import get_conn
        y = self.fin_year.currentData()
        avail = wb.finance_availability(get_conn(), y) if y is not None else {}
        for m, b in self.fin_btns.items():
            b.setEnabled(bool(avail.get(m)))
            b.setToolTip("" if avail.get(m) else "아직 진행되지 않은 기간입니다")
        if not avail.get(self._fin_mode or ""):
            self._fin_mode = "second" if avail.get("second") else ("first" if avail.get("first") else None)
        self._draw_finance()

    def _set_fin_mode(self, mode):
        self._fin_mode = mode
        self._draw_finance()

    def _fin_visible(self):
        return self.tabs.currentIndex() == self._fin_tab_idx

    def _on_tab_changed(self, idx):
        if idx == self._fin_tab_idx and getattr(self, "_fin_dirty", False):
            self._draw_finance()

    def _set_fin_body(self, widget):
        old = self.fin_scroll.takeWidget()
        if old is not None:
            old.deleteLater()
        self.fin_scroll.setWidget(widget)

    def _draw_finance(self):
        """명세서 — 위: 구단 재정 요약(세계 축구 기록실과 같은 표) / 가운데: 선수 거래 세부(항목 | 이름 | 금액 | 건수,
        한 줄씩) / 아래: 선수단(주전 → 후보, 포지션 순 — 이름 | 국적 | 포지션 | 연봉 | 이적료(영입 당시) | 몸값).
        탭이 안 보이는 동안엔 만들지 않고 표시만 해 둔다(탭을 열 때 그린다)."""
        for m, b in self.fin_btns.items():
            b.setChecked(m == self._fin_mode)
        if not self._fin_visible():
            self._fin_dirty = True
            return
        self._fin_dirty = False
        import world_browser as wb
        from ui.world_browser_window import _build_team_finance_summary
        from database import get_conn
        body = QWidget()
        body.setObjectName("finBody")
        body.setStyleSheet("QWidget#finBody{background:#1e1e1e;}")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 6, 0)
        bl.setSpacing(8)
        y = self.fin_year.currentData()
        if self._tid is None or y is None or not self._fin_mode:
            lb = QLabel("볼 수 있는 기간이 없습니다")
            lb.setObjectName("placeholder")
            bl.addWidget(lb)
        else:
            try:
                conn = get_conn()
                fin = wb.get_team_season_finance(self._tid, y, self._fin_mode)
                summ = _build_team_finance_summary(fin, self._fin_mode)
                for st in summ.findChildren(QTableWidget):     # 요약 표는 내용 높이 그대로(안쪽 스크롤 없이)
                    st.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                    st.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                    st.setFixedHeight(st.horizontalHeader().sizeHint().height()
                                      + sum(st.rowHeight(r) for r in range(st.rowCount())) + 2 * st.frameWidth() + 2)
                bl.addWidget(summ)
                word = {"first": "상반기", "second": "하반기", "both": "전체"}[self._fin_mode]
                bl.addWidget(self._section(f"💰 선수 거래 세부 ({word})"))
                bl.addWidget(self._detail_table(OR.finance_detail_rows(fin, conn)))
                sal_note = "연봉 = 그 반기 연봉(1년 연봉 ÷ 2)" if self._fin_mode != "both" else \
                    "연봉 = 상반기분 + 하반기분(두 반기 다 있었으면 1년치)"
                bl.addWidget(self._section(f"👥 선수단 ({word})  ·  {sal_note}"))
                bl.addWidget(self._squad_table(OR.squad_rows(self._tid, y, self._fin_mode, conn)))
            except Exception as e:
                import traceback
                traceback.print_exc()
                print(f"[구단주] 구단 재정 읽기 오류: {e}")
                bl.addWidget(QLabel("구단 재정을 읽지 못했습니다"))
        bl.addStretch(1)
        self._set_fin_body(body)

    @staticmethod
    def _section(text):
        lb = QLabel(text)
        lb.setStyleSheet("color:#ffc14d;font-size:12px;font-weight:bold;")
        return lb

    def _fixed_table(self, cols, nrows):
        t = self._table(cols)
        t.setRowCount(nrows)
        t.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        t.verticalHeader().setDefaultSectionSize(24)
        t.setFixedHeight(t.horizontalHeader().sizeHint().height() + max(1, nrows) * 24 + 2 * t.frameWidth() + 2)
        t.setStyleSheet("QTableWidget{background:#1e1e1e;border:1px solid #3a3a3a;gridline-color:#333;}")
        return t

    def _detail_table(self, rows):
        t = self._fixed_table(["항목", "이름", "금액", "건수"], len(rows))
        right = Qt.AlignmentFlag.AlignRight
        for i, r in enumerate(rows):
            self._cell(t, i, 0, r["item"], "#bbbbbb")
            self._cell(t, i, 1, r["name"], "#666666" if r["name"] == "기록 없음" else "#7fb2e5")
            col = "#999999" if r.get("zero") else ("#ff7b7b" if r["negative"] else "#6fcf8b")
            self._cell(t, i, 2, r["amount"], col, right)
            self._cell(t, i, 3, r["count"], "#777777", Qt.AlignmentFlag.AlignCenter)
        hh = t.horizontalHeader()
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setStretchLastSection(False)
        return t

    def _squad_table(self, rows):
        if not rows:
            lb = QLabel("이 기간 선수단 기록이 없습니다")
            lb.setObjectName("placeholder")
            return lb
        # 구역 줄(주전 / 후보) 포함
        lines, cur = [], None
        for r in rows:
            if r["section"] != cur:
                cur = r["section"]
                lines.append(("sec", cur))
            lines.append(("row", r))
        t = self._fixed_table(["이름", "국적", "포지션", "연봉", "이적료(영입 당시)", "몸값"], len(lines))
        right, center = Qt.AlignmentFlag.AlignRight, Qt.AlignmentFlag.AlignCenter
        for i, (kind, r) in enumerate(lines):
            if kind == "sec":
                t.setSpan(i, 0, 1, 6)
                n = sum(1 for k, x in lines if k == "row" and x["section"] == r)
                self._cell(t, i, 0, f"{r} ({n}명)", "#4da6ff")
                continue
            self._cell(t, i, 0, r["name"] + (f"  ({r['only']}만)" if r.get("only") else ""), "#eeeeee")
            self._cell(t, i, 1, r["nat"], "#b0b0b0")
            self._cell(t, i, 2, r["pos"], "#b0b0b0", center)
            self._cell(t, i, 3, _fmt(r["salary"]) if r["salary"] else "-", "#ff9f7b" if r["salary"] else "#777777",
                       right)
            if r["fee"] is None:
                fee_txt = r["fee_note"] or "-"
            else:
                fee_txt = _fmt(r["fee"]) + (f" ({r['fee_note']})" if r["fee_note"] == "임대" else "")
            self._cell(t, i, 4, fee_txt, "#cccccc" if r["fee"] else "#777777", right)
            self._cell(t, i, 5, _fmt(r["value"]) if r["value"] else "-", "#cccccc" if r["value"] else "#777777",
                       right)
        hh = t.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setStretchLastSection(False)
        return t

    # ── 그래프(10년 단위) ─────────────────────────────────────────────
    def _move_decade(self, step):
        if self._decade is not None:
            self._decade += step
            self._draw_chart()

    def _draw_chart(self):
        if self._decade is None:
            self.chart.set_data([], None)
            self.decade_lbl.setText("")
            self.prev_btn.setEnabled(False); self.next_btn.setEnabled(False)
            return
        first = (self._hist[0]["year"] // 10) * 10 if self._hist else self._decade
        last = (self._hist[-1]["year"] // 10) * 10 if self._hist else self._decade
        self._decade = max(first, min(last, self._decade))
        self.decade_lbl.setText(f"  {self._decade}~{self._decade + 9}  ")
        self.prev_btn.setEnabled(self._decade > first)
        self.next_btn.setEnabled(self._decade < last)
        self.chart.set_data(self._hist, self._decade)

    # ── 행동 ──────────────────────────────────────────────────────────
    def _on_rename(self):
        if self._tid is None:
            return
        from database import get_conn
        conn = get_conn()
        orig = CO.original_team_name(self._tid, conn)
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
        if self._tid is None:
            return
        from ui.world_browser_window import open_team_detail_window
        open_team_detail_window(self, self._tid, CO.original_team_name(self._tid))