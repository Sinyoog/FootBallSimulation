# -*- coding: utf-8 -*-
"""[2026-12-23 신설, 신민용 확정] 구단 창설 창 — 내 구단 창의 "내 구단 만들기"로 연다. 규칙·계산은 전부 founding/club_founding.py.
  왼쪽: 만들 수 있는 리그 표(나라 | 등급 | 리그 | 부수 | 팀 | 상태) — 나라·리그 이름 검색과 등급·대륙 필터.
  아래: 고른 리그의 창설비·지도자 연봉, 구단 이름, [만들기].
  창설비는 리그를 고를 때 조금씩(STEP_SEC) 나눠 계산하고, 창이 열려 있는 동안 리그마다 기억한다(열려 있는 동안 게임은 멈춰 있다)."""
import time

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                             QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from founding import club_founding as CF
from club import club_finance as FIN
from club import club_owner as CO
from ui.club_buy_window import _ALL, _CONT_ORDER, _GRADE_ORDER, _QSS, _fmt

STEP_SEC = 0.02
_COLS = ("나라", "등급", "리그", "부수", "팀", "상태")


class ClubFoundWindow(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("내 구단 만들기")
        self.setStyleSheet(_QSS + "QPushButton#buyBtn:disabled { color:#666666; background:#222222; border-color:#333333; }")
        self.resize(820, 640)
        self.made = None                   # 만든 구단 id
        self._all, self._rows, self._sel, self._quote = [], [], None, None
        self._cost, self._job = {}, None   # {리그 id: 계산이 끝난 비용}, 지금 계산 중인 것
        self._year_cost = {}               # {리그 id: 참가한 뒤 한 시즌에 낼 돈 예상(보통 구단)}
        self._taken = CF.taken_names(self._conn())
        self._tick = QTimer(self)
        self._tick.setSingleShot(True)
        self._tick.timeout.connect(self._step)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)
        intro = QLabel("감독을 뽑아야 리그에 참가합니다. 1~43주에 뽑으면 다음 해부터, 44주부터는 다음 해 1주에 부임해 그다음 해부터 "
                       "참가합니다. 수석코치는 감독과 함께 오고, 선수 23명은 참가하기 직전 연말에 들어옵니다.\n"
                       "만든 구단이 참가하기 전에는 다른 구단을 만들 수 없습니다. 1년에 1개, 나라마다 2개, 같은 리그에는 1개까지이고, 팔아도 "
                       "횟수는 돌아오지 않습니다.")
        intro.setWordWrap(True)
        v.addWidget(intro)
        f = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("나라나 리그 이름 검색")
        self.grade, self.cont = QComboBox(), QComboBox()
        for cb, title, items in ((self.grade, "등급", _GRADE_ORDER), (self.cont, "대륙", _CONT_ORDER)):
            cb.addItem(f"{title}: {_ALL}", None)
            for x in items:
                cb.addItem(x, x)
            cb.currentIndexChanged.connect(lambda *_a: self._fill())
        self.search.textChanged.connect(lambda *_a: self._fill())
        f.addWidget(self.search, 1)
        f.addWidget(self.grade)
        f.addWidget(self.cont)
        v.addLayout(f)
        t = self.table = QTableWidget(0, len(_COLS))
        t.setHorizontalHeaderLabels(_COLS)
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        hh = t.horizontalHeader()
        for j in range(len(_COLS)):
            hh.setSectionResizeMode(j, QHeaderView.ResizeMode.Stretch if j == 2 else QHeaderView.ResizeMode.ResizeToContents)
        t.itemSelectionChanged.connect(self._on_select)
        v.addWidget(t, 1)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        self.info.setMinimumHeight(66)
        self.info.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        v.addWidget(self.info)
        n = QHBoxLayout()
        n.addWidget(QLabel("구단 이름"))
        self.name = QLineEdit()
        self.name.setMaxLength(CO.CLUB_NAME_MAX)
        self.name.setPlaceholderText(f"{CO.CLUB_NAME_MAX}자까지 — 나중에 바꿀 수 없습니다")
        self.name.textChanged.connect(lambda *_a: self._sync())
        n.addWidget(self.name, 1)
        self.ok = QPushButton("만들기")
        self.ok.setObjectName("buyBtn")
        close = QPushButton("닫기")
        for b in (self.ok, close):
            b.setAutoDefault(False)
            n.addWidget(b)
        self.ok.clicked.connect(self._on_found)
        close.clicked.connect(self.close)
        v.addLayout(n)
        self.why = QLabel("")
        self.why.setStyleSheet("color:#ff8844;")
        v.addWidget(self.why)
        self.reload()

    @staticmethod
    def _conn():
        from database import get_conn
        return get_conn()

    def reload(self):
        self._all = CF.open_leagues(self._conn())
        self._fill()

    def _fill(self):
        text, g, ct = self.search.text().strip().casefold(), self.grade.currentData(), self.cont.currentData()
        self._rows = [d for d in self._all if (g is None or d["grade"] == g) and (ct is None or d["continent"] == ct)
                      and (not text or text in d["country"].casefold() or text in d["league"].casefold())]
        t = self.table
        t.blockSignals(True)
        t.clearSelection()
        t.setCurrentCell(-1, -1)
        t.setRowCount(len(self._rows))
        for i, d in enumerate(self._rows):
            for j, x in enumerate((f"{d['flag']} {d['country']}".strip(), d["grade"] or "-", d["league"], f"{d['tier']}부", str(d["n"]),
                                   d["reason"] or "")):
                it = QTableWidgetItem(x)
                if j in (1, 3, 4):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if d["reason"]:
                    it.setForeground(Qt.GlobalColor.gray)
                t.setItem(i, j, it)
        t.blockSignals(False)
        self._sel = self._quote = self._job = None
        self._draw()

    def _on_select(self):
        r = self.table.selectionModel().selectedRows()
        self._sel = self._rows[r[0].row()] if r and r[0].row() < len(self._rows) else None
        self._quote = self._job = None
        if self._sel:
            lid = self._sel["league_id"]
            if lid in self._cost:
                self._quote = CF.quote(lid, self._conn(), self._cost[lid])
            else:
                self._job = CF.cost_steps(lid, self._conn())
                self._tick.start(15)           # 고른 줄과 '계산 중'을 먼저 그린 뒤 시작
        self._draw()

    def _step(self):
        """창설비 계산 한 조각 — 그 사이 화면과 입력이 돈다."""
        if self._job is None or self._sel is None:
            return
        t0 = time.perf_counter()
        try:
            while time.perf_counter() - t0 < STEP_SEC:
                next(self._job)
        except StopIteration as e:
            lid = self._sel["league_id"]
            self._cost[lid], self._job = e.value, None
            try:
                self._year_cost[lid] = FIN.league_outlook(lid, self._conn())
            except Exception as err:
                print(f"[구단 창설] 시즌 결산 예상 오류({lid}): {err}")
            self._quote = CF.quote(lid, self._conn(), e.value)
            self._draw()
            return
        self._tick.start(0)

    def _draw(self):
        d, q = self._sel, self._quote
        if not d:
            self.info.setText(f"내 재산 {_fmt(CO._assets(self._conn()))}\n리그를 고르면 창설비가 나옵니다.")
        else:
            out = [f"{d['country']} · {d['league']} ({d['tier']}부) — 지금 {d['n']}팀, 참가하면 {d['n'] + 1}팀"]
            if q is None:
                out.append("창설비 계산 중…")
            elif q["fee"] is not None:
                out.append(f"창설비 {_fmt(q['fee'])} · 내 재산 {_fmt(q['assets'])} · 준비하는 동안은 감독·코치 연봉만(이 리그 평균 {_fmt(q['staff'])})")
                y = self._year_cost.get(d["league_id"])
                if y is not None:
                    out.append(f"참가한 뒤에는 선수 연봉과 운영비에서 구단 수입을 뺀 돈을 매년 냅니다 — 이 리그 보통 구단이면 약 {_fmt(y)}")
            self.info.setText("\n".join(out))
        self._sync()

    def _sync(self):
        """못 만드는 이유를 버튼 아래에 — 리그 조건 → 이름 순서."""
        conn = self._conn()
        why = CF.found_block(conn)
        if not why and self._quote:
            why = self._quote["reason"] or (CF.name_block(self.name.text(), conn, self._taken) if self.name.text().strip() else "")
        self.why.setText(why or "")
        self.ok.setEnabled(bool(self._quote and not why and self.name.text().strip()))

    def _on_found(self):
        d, q, name = self._sel, self._quote, " ".join(self.name.text().split())
        if not d or not q:
            return
        from ui.main_window import _game_confirm
        if not _game_confirm(self, "내 구단 만들기", f"{d['league']}({d['tier']}부)에 \"{name}\"을(를) 만듭니다.\n창설비 {_fmt(q['fee'])}은 "
                             "바로 내 재산에서 빠지고, 취소하거나 돌려받을 수 없습니다.\n감독을 뽑아야 리그에 참가합니다.\n"
                             + (f"참가한 뒤에는 매년 약 {_fmt(self._year_cost[d['league_id']])}(보통 구단 기준)을 냅니다.\n" if self._year_cost.get(d["league_id"]) is not None else "") +
                             f"첫 참가 시즌부터 {CF.SALE_LOCK_SEASONS}시즌 동안은 팔 수 없습니다.\n\n만들까요?"):
            return
        r = CF.found_club(d["league_id"], name, cost=self._cost[d["league_id"]], save=False)
        if not r["ok"]:
            QMessageBox.information(self, "내 구단 만들기", r.get("reason") or "만들지 못했습니다")
            self.reload()
            return
        self.made = int(r["team_id"])
        self.accept()