# -*- coding: utf-8 -*-
"""[2026-12-19 신설, 신민용 요청] 구단 구매 창 — 메인 화면 '내 구단' 상자의 "구매하기" 버튼으로 연다(창은 하나만).

초기 버전 범위(신민용 확정): 구단을 사고팔 때만 돈이 오간다 — 구매 대금은 사비에서 빠지고, 매각 대금은 사비로 들어온다.
선수 연봉·운영비·중계권·관중 수입은 아직 없다(구단 재정 시스템은 별도 단계). 사비가 가격보다 적으면 살 수 없다.

  · 왼쪽 위: 구단 이름(또는 나라 이름) 검색 → 표(구단 | 나라 | 등급 | 부수 | 가격 | 상태). 산하(B)팀·군팀은 목록에 없다.
  · 오른쪽: 필터 — 등급 → 대륙 → 국가 → 부수 순서(신민용 요청). 위 필터를 고르면 아래 필터 목록이 그 안의 것만으로
    좁혀진다(예: 등급 A → 대륙은 A등급 나라가 있는 대륙만, 국가는 그 등급·대륙 나라만, 부수는 그 나라들에 있는 부수만).
    아래 필터에서 고른 값이 새 목록에 없으면 '전체'로 돌아간다. 검색어와 필터는 함께(AND) 걸린다.
  · 아래: 고른 구단 이름·리그와 [세계 축구 기록실에서 보기]([2026-12-22] 가격은 표에 이미 있어 구성 설명은 뺐다 — 구성은 운영
    창 재정 탭), 구매/매각 버튼. B군은 모구단과 함께 넘어온다(가격에 들어 있음). 이미 소유한 구단을 고르면 매각 버튼이 된다.
  · 사고팔기는 club_owner.buy_club / sell_club 그대로(1주차·45~52주 제한·자산 검사도 거기서) — 이 파일에는 규칙이 없다.

[2026-12-19 신민용 리포트: "검색할 때 렉 걸린다"] 예전엔 검색할 때마다 결과 구단 전부의 가격(선수 한 명 한 명 몸값
계산)을 다 끝낸 뒤에야 표를 그려서, 그동안 창이 멈췄다(한글은 글자가 조합될 때마다 다시 검색). 이제
  ① 표(이름·나라·등급·부수)는 바로 그리고, 가격은 짧은 조각(한 번에 약 25ms)으로 나눠 뒤에서 채운다 — 창이 멈추지 않는다.
  ② 계산한 가격은 같은 주차 안에서는 다시 계산하지 않는다(창 안 캐시 — 주차가 바뀌면 비운다).
  ③ 새로 검색하면 아직 못 채운 예전 가격 계산은 버린다.
  ④ 필터 목록(나라·등급·대륙·부수)은 창을 열 때 한 번만 읽는다.
가격 값 자체는 예전과 같다(club_owner.club_price 그대로)."""
import time

from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTableWidget,
                             QTableWidgetItem, QHeaderView, QAbstractItemView, QMessageBox, QComboBox, QFrame)

from founding import club_founding as CF
from club import club_owner as CO

SEARCH_LIMIT = 300            # 필터만으로 고르면 결과가 많을 수 있어 예전(50)보다 넉넉히 — 가격은 뒤에서 채우므로 가볍다
PRICE_SLICE_SEC = 0.025       # 가격 채우기 한 조각의 시간 — 이만큼 계산하고 화면에 양보한다
_ALL = "전체"
_GRADE_ORDER = ["SS", "S", "A", "B", "C", "D", "E", "F"]
_CONT_ORDER = ["유럽", "남미", "북미", "아시아", "아프리카", "오세아니아"]

_QSS = """
QDialog { background:#1a1a1a; color:#dddddd; }
QLabel { color:#cccccc; font-size:12px; }
QLineEdit { background:#2a2a2a; color:#ffffff; border:1px solid #444; border-radius:3px; padding:4px 6px; font-size:13px; }
QComboBox { background:#2a2a2a; color:#e0e0e0; border:1px solid #444; border-radius:3px; padding:3px 6px; font-size:12px; }
QComboBox QAbstractItemView { background:#2a2a2a; color:#e0e0e0; selection-background-color:#34404c; }
QTableWidget { background:#202020; color:#e0e0e0; gridline-color:#333; border:1px solid #3a3a3a; font-size:12px; }
QTableWidget::item:selected { background:#34404c; }
QHeaderView::section { background:#2a2a2a; color:#aaaaaa; border:none; padding:4px; font-size:11px; }
QPushButton { background:#2a2a2a; color:#cccccc; border:1px solid #444; border-radius:4px; padding:5px 14px; font-size:12px; }
QPushButton:hover { background:#383838; }
QPushButton:disabled { color:#555555; background:#222222; border-color:#333; }
QPushButton#buyBtn { background:#0d3d1a; color:#00cc44; border-color:#00cc44; }
QPushButton#sellBtn { background:#3d1a0d; color:#ff8844; border-color:#ff8844; }
QPushButton#resetBtn { color:#888888; font-size:11px; padding:4px 10px; }
QPushButton#resetBtn:hover { color:#cc4444; border-color:#cc4444; }
QFrame#filterPanel { background:#202020; border:1px solid #333; border-radius:4px; }
QLabel#filterTitle { color:#888888; font-size:11px; }
"""


def _fmt(v):
    from game_engine import fmt_money
    return fmt_money(int(v or 0))


def load_country_table(conn=None):
    """필터용 나라 표 — 살 수 있는 구단(리그 소속, 산하팀·군팀 제외)이 있는 나라만.
    반환: [{id, name, flag, grade(클럽 리그 등급), continent, tiers(그 나라에 살 수 있는 구단이 있는 부수 집합)}],
    등급 → 나라 이름 순."""
    from database import get_conn
    from constants import MILITARY_COUNTRY
    conn = conn or get_conn()
    rows = conn.execute(
        """SELECT cn.id, cn.name, cn.flag, cn.grade, cn.continent, l.tier
           FROM teams t JOIN leagues l ON t.league_id = l.id JOIN countries cn ON l.country_id = cn.id
           WHERE (t.parent_team_id IS NULL OR t.parent_team_id = 0) AND cn.name != ?
           GROUP BY cn.id, l.tier""", (MILITARY_COUNTRY,)).fetchall()
    by = {}
    for cid, name, flag, ngrade, cont, tier in rows:
        d = by.get(cid)
        if d is None:
            d = by[cid] = {"id": cid, "name": name, "flag": flag or "", "grade": CO._grade_of(name, ngrade),
                           "continent": cont or "", "tiers": set()}
        if tier is not None:
            d["tiers"].add(int(tier))
    go = {g: i for i, g in enumerate(_GRADE_ORDER)}
    return sorted(by.values(), key=lambda d: (go.get(d["grade"], 99), d["name"]))


def search_clubs(text, conn=None, limit=SEARCH_LIMIT, country_ids=None, tier=None, grade_of=None):
    """살 수 있는 구단(리그 소속, 산하팀·군팀 제외) 중 이름 또는 나라 이름에 text가 들어간 구단.
    country_ids: 이 나라들만(None = 제한 없음, 빈 집합 = 결과 없음). tier: 이 부수만.
    text도 필터도 없으면 빈 목록(전 세계 1만여 팀을 한꺼번에 띄우지 않는다).
    정렬: 등급 → 부수 → 나라 → 이름(세계 축구 기록실 팀 목록과 같은 순서), 최대 limit개.
    반환: ([{id, name, country, grade, tier, league}], 조건에 맞는 전체 개수)."""
    from database import get_conn
    from constants import MILITARY_COUNTRY
    text = (text or "").strip()
    if not text and country_ids is None and tier is None:
        return [], 0
    if country_ids is not None and not country_ids:
        return [], 0
    conn = conn or get_conn()
    # [2026-12-19] 이름을 바꾼 구단은 바꾼 이름으로 보이고, 바꾼 이름·원래 이름 어느 쪽으로도 찾힌다
    sql = ["""SELECT t.id, COALESCE(NULLIF(TRIM(tc.custom_name), ''), t.name), cn.name, cn.grade, l.tier, l.name
              FROM teams t JOIN leagues l ON t.league_id = l.id
              JOIN countries cn ON l.country_id = cn.id
              LEFT JOIN team_custom_names tc ON tc.team_id = t.id
              WHERE (t.parent_team_id IS NULL OR t.parent_team_id = 0) AND cn.name != ?"""]
    args = [MILITARY_COUNTRY]
    if text:
        like = f"%{text}%"
        sql.append("AND (t.name LIKE ? OR cn.name LIKE ? OR tc.custom_name LIKE ?)")
        args += [like, like, like]
    if country_ids is not None:
        ids = sorted(int(i) for i in country_ids)
        sql.append(f"AND cn.id IN ({','.join('?' * len(ids))})")
        args += ids
    if tier is not None:
        sql.append("AND l.tier = ?")
        args.append(int(tier))
    rows = conn.execute(" ".join(sql), args).fetchall()
    go = {g: i for i, g in enumerate(_GRADE_ORDER)}
    out = []
    for tid, name, cname, ngrade, tr, lname in rows:
        g = grade_of(cname, ngrade) if grade_of else CO._grade_of(cname, ngrade)
        out.append({"id": tid, "name": name, "country": cname, "grade": g, "tier": tr, "league": lname})
    out.sort(key=lambda r: (go.get(r["grade"], 99), r["tier"] or 99, r["country"], r["name"]))
    return out[:int(limit)], len(out)


class ClubBuyWindow(QDialog):
    changed = pyqtSignal()          # 사거나 판 뒤(메인 화면 재산·내 구단 상자 갱신용)
    open_record = pyqtSignal(str, int)      # [2026-12-22] 기록실 버튼("team", id) — 메인 화면이 기록실 창 하나로 연다

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("구단 구매")
        self.setModal(False)
        self.setStyleSheet(_QSS)
        self.resize(900, 580)
        self._rows = []
        self._sel = None
        self._pending = []                 # 가격을 아직 못 채운 줄 번호
        self._price_cache = {}             # team_id → 가격(같은 주차 안에서만 유효)
        self._price_stamp = None           # (연도, 주차)
        self._countries = load_country_table()
        self._grade_by_name = {c["name"]: c["grade"] for c in self._countries}

        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(8)
        top = QHBoxLayout()
        self.assets_lbl = QLabel("")
        self.window_lbl = QLabel("")
        top.addWidget(self.assets_lbl)
        top.addStretch(1)
        top.addWidget(self.window_lbl)
        v.addLayout(top)

        body = QHBoxLayout()
        body.setSpacing(8)
        left = QVBoxLayout()
        left.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔎 구단 이름 또는 나라 이름 (예: 리버풀, 대한민국)")
        left.addWidget(self.search)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["구단", "나라", "등급", "부수", "가격", "상태"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        # 칸 폭 고정 — 내용에 맞춰 폭을 재면(ResizeToContents) 줄이 많을 때 그 계산도 느려진다
        for i, w in ((1, 110), (2, 46), (3, 46), (4, 110), (5, 60)):
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(i, w)
        left.addWidget(self.table, 1)
        self.count_lbl = QLabel("")
        self.count_lbl.setStyleSheet("color:#888888;font-size:11px;")
        left.addWidget(self.count_lbl)
        body.addLayout(left, 1)
        body.addWidget(self._build_filter_panel())
        v.addLayout(body, 1)

        self.info = QLabel("구단을 검색하거나 오른쪽 필터로 고르세요.")
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color:#aaaaaa;font-size:12px;")
        irow = QHBoxLayout()
        irow.addWidget(self.info, 1)
        self.wb_btn = QPushButton("🏟 세계 축구 기록실에서 보기")
        self.wb_btn.setStyleSheet("QPushButton{background:transparent;color:#88aadd;border:1px solid #445566;border-radius:4px;"
                                  "padding:4px 12px;} QPushButton:hover{background:#2a3a4a;}")
        self.wb_btn.setAutoDefault(False)
        self.wb_btn.setDefault(False)
        self.wb_btn.clicked.connect(lambda: self._sel and self.open_record.emit("team", int(self._sel["id"])))
        keep = self.wb_btn.sizePolicy()
        keep.setRetainSizeWhenHidden(True)          # 버튼이 나타날 때 아래 줄이 밀리지 않게
        self.wb_btn.setSizePolicy(keep)
        self.wb_btn.setVisible(False)
        irow.addWidget(self.wb_btn)
        v.addLayout(irow)
        brow = QHBoxLayout()
        brow.addStretch(1)
        self.buy_btn = QPushButton("구매하기")
        self.buy_btn.setObjectName("buyBtn")
        self.sell_btn = QPushButton("매각하기")
        self.sell_btn.setObjectName("sellBtn")
        close_btn = QPushButton("닫기")
        for b in (self.buy_btn, self.sell_btn, close_btn):
            b.setAutoDefault(False)        # 검색창에서 엔터를 쳐도 구매 버튼이 눌리지 않게
            b.setDefault(False)
            brow.addWidget(b)
        v.addLayout(brow)
        self.buy_btn.clicked.connect(self._on_buy)
        self.sell_btn.clicked.connect(self._on_sell)
        close_btn.clicked.connect(self.close)

        self._deb = QTimer(self)
        self._deb.setSingleShot(True)
        self._deb.setInterval(300)
        self._deb.timeout.connect(self._refresh_list)
        self.search.textChanged.connect(lambda *_a: self._deb.start())
        self._price_timer = QTimer(self)
        self._price_timer.setSingleShot(True)
        self._price_timer.setInterval(0)
        self._price_timer.timeout.connect(self._price_tick)
        self.table.itemSelectionChanged.connect(self._on_select)
        self._refresh_header()
        self._update_buttons()

    # ── 필터(오른쪽) ──────────────────────────────────────────────────
    def _build_filter_panel(self):
        box = QFrame()
        box.setObjectName("filterPanel")
        box.setFixedWidth(190)
        f = QVBoxLayout(box)
        f.setContentsMargins(10, 10, 10, 10)
        f.setSpacing(4)
        self.grade_combo = QComboBox()
        self.cont_combo = QComboBox()
        self.country_combo = QComboBox()
        self.tier_combo = QComboBox()
        for title, cb in (("등급", self.grade_combo), ("대륙", self.cont_combo),
                          ("국가", self.country_combo), ("부수", self.tier_combo)):
            lb = QLabel(title)
            lb.setObjectName("filterTitle")
            f.addWidget(lb)
            cb.setMaxVisibleItems(20)
            f.addWidget(cb)
            f.addSpacing(6)
        reset = QPushButton("🔄 필터 초기화")
        reset.setObjectName("resetBtn")
        reset.setAutoDefault(False)
        reset.setDefault(False)
        reset.clicked.connect(self._on_reset_filters)
        f.addWidget(reset)
        f.addStretch(1)
        grades = {c["grade"] for c in self._countries}
        self._fill_combo(self.grade_combo, [(g, g) for g in _GRADE_ORDER if g in grades])
        self._cascade_from(1)
        self.grade_combo.currentIndexChanged.connect(lambda *_a: self._on_filter_changed(0))
        self.cont_combo.currentIndexChanged.connect(lambda *_a: self._on_filter_changed(1))
        self.country_combo.currentIndexChanged.connect(lambda *_a: self._on_filter_changed(2))
        self.tier_combo.currentIndexChanged.connect(lambda *_a: self._on_filter_changed(3))
        return box

    @staticmethod
    def _fill_combo(cb, items):
        """items: [(보이는 글자, 값)] — 맨 앞에 '전체'(값 None). 지금 고른 값이 새 목록에도 있으면 그대로 두고,
        없으면 '전체'로. 신호는 막는다(연쇄 갱신은 호출부가 한 번에)."""
        cur = cb.currentData()
        cb.blockSignals(True)
        cb.clear()
        cb.addItem(_ALL, None)
        for text, val in items:
            cb.addItem(text, val)
        idx = cb.findData(cur) if cur is not None else 0
        cb.setCurrentIndex(idx if idx >= 0 else 0)
        cb.blockSignals(False)

    def _filtered_countries(self, upto):
        """필터 upto(0=등급, 1=대륙, 2=국가)까지 걸린 나라 목록."""
        g = self.grade_combo.currentData()
        ct = self.cont_combo.currentData() if upto >= 1 else None
        cid = self.country_combo.currentData() if upto >= 2 else None
        return [c for c in self._countries
                if (g is None or c["grade"] == g) and (ct is None or c["continent"] == ct)
                and (cid is None or c["id"] == cid)]

    def _cascade_from(self, level):
        """level 번째 필터부터 아래 필터 목록을 다시 채운다(등급 0 → 대륙 1 → 국가 2 → 부수 3) — 등급이 바뀌면
        _cascade_from(1)로 대륙·국가·부수를, 대륙이 바뀌면 _cascade_from(2)로 국가·부수를 다시 채운다."""
        if level <= 1:
            conts = {c["continent"] for c in self._filtered_countries(0)}
            co = {n: i for i, n in enumerate(_CONT_ORDER)}
            self._fill_combo(self.cont_combo, [(n, n) for n in sorted(conts, key=lambda n: (co.get(n, 99), n))])
        if level <= 2:
            self._fill_combo(self.country_combo,
                             [(f"{c['flag']} {c['name']}".strip(), c["id"]) for c in self._filtered_countries(1)])
        if level <= 3:
            tiers = set()
            for c in self._filtered_countries(2):
                tiers |= c["tiers"]
            self._fill_combo(self.tier_combo, [(f"{t}부", t) for t in sorted(tiers)])

    def _on_filter_changed(self, level):
        self._cascade_from(level + 1)
        self._deb.stop()
        self._refresh_list()

    def _on_reset_filters(self):
        for cb in (self.grade_combo, self.cont_combo, self.country_combo, self.tier_combo):
            cb.blockSignals(True)
            cb.setCurrentIndex(0)
            cb.blockSignals(False)
        self._cascade_from(1)
        self._refresh_list()

    def _filter_args(self):
        """(country_ids 또는 None, tier 또는 None, 필터를 하나라도 골랐나)."""
        any_f = any(cb.currentData() is not None
                    for cb in (self.grade_combo, self.cont_combo, self.country_combo))
        ids = {c["id"] for c in self._filtered_countries(2)} if any_f else None
        tier = self.tier_combo.currentData()
        return ids, tier, any_f or tier is not None

    # ── 화면 ──────────────────────────────────────────────────────────
    def _refresh_header(self):
        from database import get_conn
        conn = get_conn()
        year, week = CO._clock(conn)
        self._open = CO.in_trade_window(week)
        self.assets_lbl.setText(f"내 재산: {_fmt(CO._assets(conn))}")
        self.window_lbl.setText(f"구단 매매 가능 기간: {CO.TRADE_WINDOW_TEXT} · 지금 {week}주"
                                + (" ✅" if self._open else " (매매 불가)"))
        self.window_lbl.setStyleSheet("color:#00cc44;" if self._open else "color:#ff8844;")

    def _check_price_stamp(self, conn):
        """게임 주차가 바뀌었으면(창을 열어 둔 채 진행) 가격 캐시를 비운다."""
        stamp = CO._clock(conn)
        if stamp != self._price_stamp:
            self._price_cache.clear()
            self._price_stamp = stamp
        return stamp

    def _refresh_list(self):
        from database import get_conn
        conn = get_conn()
        self._check_price_stamp(conn)
        owned = CO.owned_team_ids(conn)
        ids, tier, any_f = self._filter_args()
        text = self.search.text().strip()
        self._pending = []                     # 예전 검색의 가격 계산은 버린다
        self._price_timer.stop()
        self._rows, total = search_clubs(text, conn, country_ids=ids, tier=tier,
                                         grade_of=lambda n, g: self._grade_by_name.get(n) or CO._grade_of(n, g))
        self.table.setUpdatesEnabled(False)
        self.table.blockSignals(True)          # 새 목록에서는 아무것도 고르지 않은 상태로(예전 선택 줄이 남아 보이지 않게)
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)      # 같은 줄을 다시 눌러도 '선택 바뀜'이 오게 현재 칸도 비운다
        self.table.setRowCount(len(self._rows))
        for i, r in enumerate(self._rows):
            r["owned"] = r["id"] in owned
            r["price"] = self._price_cache.get(r["id"])
            if r["price"] is None:
                self._pending.append(i)
            vals = [r["name"], r["country"], r["grade"] or "-", f"{r['tier']}부", self._price_text(r),
                    "소유 중" if r["owned"] else ""]
            for j, t in enumerate(vals):
                it = QTableWidgetItem(t)
                if j == 4:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                elif j in (2, 3, 5):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if r["owned"]:
                    it.setForeground(Qt.GlobalColor.yellow)
                self.table.setItem(i, j, it)
        self.table.blockSignals(False)
        self.table.setUpdatesEnabled(True)
        if total > len(self._rows):
            self.count_lbl.setText(f"{total}개 중 앞 {len(self._rows)}개만 표시 — 필터나 검색어로 더 좁혀 보세요.")
        else:
            self.count_lbl.setText(f"{total}개" if self._rows else "")
        if not self._rows:
            self.info.setText("검색 결과가 없습니다." if (text or any_f) else "구단을 검색하거나 오른쪽 필터로 고르세요.")
        self._sel = None
        self._update_buttons()
        if self._pending:
            self._price_timer.start()

    @staticmethod
    def _price_text(r):
        if r.get("price") is None:
            return "…"
        return _fmt(r["price"]) if r["price"] else "-"

    def _set_price(self, i, price):
        r = self._rows[i]
        r["price"] = price
        self._price_cache[r["id"]] = price
        it = self.table.item(i, 4)
        if it is not None:
            it.setText(self._price_text(r))

    def _price_tick(self):
        """가격 채우기 한 조각 — PRICE_SLICE_SEC만큼 계산하고 남은 건 다음 조각으로(그 사이 화면·입력이 돈다)."""
        if not self._pending:
            return
        from database import get_conn
        from economy import display_rank_scope
        conn = get_conn()
        year = self._check_price_stamp(conn)[0]
        t0 = time.perf_counter()
        sel_done = False
        with display_rank_scope():             # 한 조각을 한 범위로 감싸 구단마다 순위표 보관·복원을 되풀이하지 않는다
            while self._pending and time.perf_counter() - t0 < PRICE_SLICE_SEC:
                i = self._pending.pop(0)
                if i >= len(self._rows):
                    continue
                r = self._rows[i]
                p = self._price_cache.get(r["id"])
                if p is None:
                    p = CO.club_price(r["id"], year, conn)
                self._set_price(i, p)
                sel_done = sel_done or (self._sel is r)
        if sel_done:
            self._update_buttons()
        if self._pending:
            self._price_timer.start()

    def _on_select(self):
        rows = self.table.selectionModel().selectedRows()
        self._sel = self._rows[rows[0].row()] if rows and rows[0].row() < len(self._rows) else None
        if self._sel:
            from database import get_conn
            conn = get_conn()
            year = self._check_price_stamp(conn)[0]
            p = self._price_cache.get(self._sel["id"])
            if p is None:                             # 고른 줄은 바로 가격을 확정(뒤에서 채우기를 기다리지 않게)
                p = CO.club_price(self._sel["id"], year, conn)
            if p is not None:
                i = rows[0].row()
                self._set_price(i, p)
                if i in self._pending:
                    self._pending.remove(i)
            self.info.setText(f"{self._sel['name']} ({self._sel['country']} · {self._sel['league']})")
        self._update_buttons()

    def _update_buttons(self):
        s = self._sel
        self.wb_btn.setVisible(bool(s))
        from database import get_conn
        assets = CO._assets(get_conn())
        priced = bool(s) and s.get("price") is not None
        can_buy = priced and self._open and not s.get("owned") and (s.get("price") or 0) <= assets
        self.buy_btn.setEnabled(can_buy)
        self.buy_btn.setVisible(not (s and s.get("owned")))
        self.sell_btn.setVisible(bool(s and s.get("owned")))
        block = CF.sale_block(s["id"], get_conn()) if s and s.get("owned") else None     # 직접 만든 구단은 3시즌 동안 못 판다
        self.sell_btn.setEnabled(bool(s and s.get("owned") and self._open and priced and not block))
        self.sell_btn.setToolTip(block or "")
        if priced and not s.get("owned") and (s.get("price") or 0) > assets:
            self.buy_btn.setToolTip(f"재산이 부족합니다 ({_fmt(s['price'] - assets)} 모자람)")
        elif s and not self._open:
            self.buy_btn.setToolTip(f"구단 매매는 {CO.TRADE_WINDOW_TEXT}에만 할 수 있습니다")
        else:
            self.buy_btn.setToolTip("")

    # ── 사고팔기 ──────────────────────────────────────────────────────
    def _confirm(self, title, msg):
        try:
            from ui.main_window import _game_confirm
            return _game_confirm(self, title, msg)
        except Exception:
            return QMessageBox.question(self, title, msg) == QMessageBox.StandardButton.Yes

    def _after(self, ok, msg):
        if ok:
            self.changed.emit()
        else:
            QMessageBox.information(self, "구단 구매", msg)
        self._refresh_header()
        self._refresh_list()

    def _on_buy(self):
        s = self._sel
        if not s or s.get("price") is None:
            return
        if not self._confirm("구단 구매", f"{s['name']}을(를) {_fmt(s['price'])}에 구매합니다.\n"
                                         "구매 대금은 내 재산에서 빠집니다.\n" + self._staff_cost_text(s["id"])
                                         + "\n구매하시겠습니까?"):
            return
        r = CO.buy_club(s["id"])
        self._after(r.get("ok"), r.get("reason") or "")

    @staticmethod
    def _staff_cost_text(tid):
        """[2026-12-23] 사면 해마다 시즌 결산(club_finance)으로 낼 돈의 예상 — 지금 명단, 중간 순위 기준."""
        try:
            from club import club_finance
            from database import get_conn
            d = club_finance.outlook(tid, get_conn())
            y, t = club_finance.last_transfers(tid, get_conn())
            v = t["sold"] - t["bought"]
            return (f"시즌 결산 예상: 비용 {_fmt(d['cost'])}(선수·감독·코치 연봉 + 운영비) − 구단 수입 {_fmt(d['income'])}\n"
                    + (f"→ 중간 순위면 매년 약 {_fmt(d['net'])}을 내 재산에서 냅니다.\n" if d["net"] >= 0 else
                       f"→ 중간 순위면 매년 약 {_fmt(-d['net'])} 흑자가 구단 예산에 쌓입니다.\n")
                    + f"이적료는 여기에 더해집니다 — {y}시즌 이 구단의 이적 손익은 {'+' if v > 0 else '-' if v < 0 else ''}{_fmt(abs(v))}"
                      f"(판 돈 {_fmt(t['sold'])} · 산 돈 {_fmt(t['bought'])}).\n")
        except Exception as e:
            print(f"[구단주] 시즌 결산 예상 오류({tid}): {e}")
            return ""

    @staticmethod
    def _debt_text(conn, tid):
        """[2026-12-23] 밀린 감독·코치 연봉과 시즌 결산 미지급 — 매각 대금에서 빠진다."""
        from club import club_finance, club_invest, owner_staff
        left = sum(d for _y, d in owner_staff.debts(conn, tid) + club_finance.debts(conn, tid))
        fund, cut = club_invest.balance(tid, conn), club_invest.price_cut(conn, tid, CO._clock(conn)[0])
        v = club_finance.pending(conn, tid)            # 아직 결산하지 않은 이적 손익(1주차면 직전 연말 이적)과 클럽 월드컵 상금
        what = "이적 손익·클럽 월드컵 상금" if club_finance._pending_cwc(conn, tid) else "이적 손익"
        return ((f"안 쓴 이적 투자금 {_fmt(fund)}은 내 재산으로 돌려받습니다.\n" if fund else "")
                + ("투자로 산 선수는 몸값의 2배가 아니라 낸 이적료까지만 쳐 줍니다(위 매각가에 반영).\n" if cut else "")
                + (f"밀린 미지급금 {_fmt(left)}은 매각 대금에서 뺍니다.\n" if left else "")
                + (f"아직 결산하지 않은 {what} {'+' if v > 0 else '-'}{_fmt(abs(v))}도 함께 정산합니다.\n" if v else ""))

    def _on_sell(self):
        s = self._sel
        if not s or s.get("price") is None:
            return
        from database import get_conn
        conn = get_conn()
        price = CF.sale_price(s["id"], CO._clock(conn)[0], conn)
        low = f"직접 만든 구단은 지금 가격({_fmt(s['price'])})보다 낮게 팔립니다.\n" if CF._mine(conn, s["id"]) else ""
        if not self._confirm("구단 매각", (f"{s['name']}을(를) 지금 가격 {_fmt(price)}에 매각합니다.\n" if price == s["price"] else
                                       f"{s['name']}을(를) {_fmt(price)}에 매각합니다.\n" + low) +
                                         "매각 대금은 내 재산으로 들어옵니다.\n" + self._debt_text(conn, s["id"]) + "\n매각하시겠습니까?"):
            return
        r = CO.sell_club(s["id"])
        self._after(r.get("ok"), r.get("reason") or "")