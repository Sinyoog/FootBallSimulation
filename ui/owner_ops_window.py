# -*- coding: utf-8 -*-
"""[2026-12-22 신설, 신민용 확정 — 구단 운영 1단계] 구단 운영 창 — 내 구단 창에서 소유 구단을 고르고 "🛠 운영"을 누르면 연다
(창은 하나만 — 다른 구단의 운영을 누르면 같은 창이 그 구단으로 바뀐다).

  · 📊 현황      : 이번 시즌 순위 · 감독 · 선수단 요약(인원·나이·외국인·몸값·연봉·계약 만료) · B군 · 최근 이적
  · 🧑‍🏫 감독·코치 : 1군·B군 감독과 수석코치, 유스 감독 — 연봉·계약, 올해 낼 감독·코치 연봉
  · 👥 선수단    : 1군·B군·유스를 골라 본다. 보기 전용 — 선수 영입·판매는 감독 몫(역할 구분, 신민용 확정)
  · 🧾 재정      : 구단 가격 구성·구단 예산 + 명세서(예전 내 구단 창의 명세서 탭을 옮겨 옴 — 감독·코치 줄 추가)
[2026-12-22 2단계] 감독·코치 탭의 감독 줄(1군·B군)에 "감독 교체" — ManagerChangeDialog에서 후보(무직 → 신인 → 수석 승격)와
계약 기간을 고른다. 위약금·부임 규칙은 owner_manager.py. 나머지는 보기 전용.
[2026-12-26 계약 만료] 올해로 계약이 끝나는 감독이 있으면 감독·코치 탭 맨 위에 재계약 / 이번 시즌까지만을 고르는 칸이 나온다. "이번 시즌까지만"이면
시즌 중에도 다음 감독을 미리 정한다(ManagerChangeDialog at_end=True — 위약금 없음, 연말 부임).
[2026-12-26 조건부 계약] 감독을 뽑거나 재계약할 때 리그·컵 조건을 걸 수 있다(_CondRow, RenewCondDialog). 걸린 조건과 45주 판정·해지권은 감독·코치 탭에.
규칙은 전부 owner_conditions.py. constants.OWNER_CONTRACT_COND_ON을 끄면 이 칸들이 모두 사라진다.
[2026-12-22 3-1단계] 유스 감독 줄에도 교체 버튼(YouthChangeDialog). 감독 교체 창은 수석코치의 뜻(동행·잔류·감독 희망)과 새 수석을
같이 보여준다. 후보의 희망 연봉·기간 협상과 가족·은퇴를 앞둔 선수 후보는 owner_talks.py. '유스·B군' 탭은 없앴다 — B군 표는 현황, 유스 감독은 감독·코치 탭. 연봉·계약 규칙은 owner_staff.py.
탭은 볼 때 만든다 — 창을 열거나 주가 넘어가면 지금 보는 탭만 다시 읽고 나머지는 열 때 읽는다.
자료는 owner_records(읽기 전용)와 club_owner만 쓴다 — 이 파일에는 규칙이 없다."""
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTabWidget, QTableWidget,
                             QHeaderView, QWidget, QFrame, QComboBox, QScrollArea, QAbstractItemView, QMessageBox, QCheckBox, QRadioButton,
                             QSpinBox)

from founding import club_founding as CF
from club import club_finance as FIN
from club import club_invest as CI
from club import club_owner as CO
from club import owner_conditions as CD
from club import owner_manager as OM
from club import owner_records as OR
from club import owner_staff as OS
from club import owner_talks as OT
from ui.owner_window import OwnerWindow, _QSS, _fmt

_table = OwnerWindow._table
_cell = OwnerWindow._cell
_COMBO_QSS = """
QComboBox { background:#2a2a2a; color:#e0e0e0; border:1px solid #444; border-radius:3px; padding:3px 6px; font-size:12px; }
QComboBox QAbstractItemView { background:#2a2a2a; color:#e0e0e0; selection-background-color:#34404c; }
QTableWidget::item:selected { background:#34404c; color:#ffffff; }
QCheckBox { color:#e0e0e0; font-size:12px; }
QCheckBox:disabled { color:#777777; }
QPushButton#saveBtn:disabled { background:#222222; color:#555555; border-color:#333333; }
"""
_CENTER = Qt.AlignmentFlag.AlignCenter
_RIGHT = Qt.AlignmentFlag.AlignRight


def _section(text):
    lb = QLabel(text)
    lb.setStyleSheet("color:#ffc14d;font-size:12px;font-weight:bold;")
    return lb


def _note(text):
    lb = QLabel(text)
    lb.setWordWrap(True)
    lb.setStyleSheet("color:#888888;font-size:11px;")
    return lb


def _rich(text=""):
    lb = QLabel(text)
    lb.setTextFormat(Qt.TextFormat.RichText)
    lb.setWordWrap(True)
    return lb


def _fixed_table(cols, nrows):
    """안쪽 스크롤 없이 줄 수만큼 높이를 잡는 표(스크롤 영역 안에 쌓을 때)."""
    t = _table(cols)
    t.setRowCount(nrows)
    t.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    t.verticalHeader().setDefaultSectionSize(24)
    t.horizontalHeader().setFixedHeight(28)      # 창에 붙기 전엔 스타일이 안 먹어 높이를 작게 잰다 — 마지막 줄이 잘리지 않게 고정
    t.setFixedHeight(28 + max(1, nrows) * 24 + 2 * t.frameWidth() + 4)
    t.setStyleSheet("QTableWidget{background:#1e1e1e;border:1px solid #3a3a3a;gridline-color:#333;}")
    return t


def _stretch(t, col):
    hh = t.horizontalHeader()
    hh.setStretchLastSection(False)
    hh.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
    return t


SETTLEMENT_NOTE = ("※ 이적 손익은 직전 연말과 겨울에 다른 구단과 한 거래의 이적료(임대료 포함)입니다. 1군·B군·유스끼리 옮긴 것은 뺍니다.\n"
                   "※ 리그가 끝나면(44주) 한 번 결산합니다. 적자는 구단 예산 → 내 재산 순으로 내고, 모자라면 미지급금으로 남습니다. 흑자는 구단 "
                   "예산에 쌓이고, 구단을 팔면 돌려받습니다. 쌓인 예산이 비용의 50%를 넘으면 넘은 만큼 결산 때 내 재산으로 배당합니다.\n"
                   "※ 대회 상금의 한 시즌 한도는 대륙 대회가 구단 비용의 50%, 국내컵이 20%입니다. 클럽 월드컵 상금은 다음 시즌 결산에 들어갑니다.")


def prize_note(p):
    """대회 상금 비고 — "유럽 챔피언스리그 8강 · …"."""
    return " · ".join(f"{i['name']} {i['result']}" for i in p["items"]) if p["items"] else "상금을 받은 대회 없음"


def prize_cuts(p):
    """한도를 넘어 받지 못한 금액 (대륙 대회, 국내 대회)."""
    home = p.get("home") or {"raw": 0, "total": 0}       # 국내컵 상금이 생기기 전에 결산한 해에는 없다
    cut = home["raw"] - home["total"]
    return p["raw"] - p["total"] - cut, cut


def settlement_table(conn, d):
    """시즌 결산 표(club_finance.view의 내역) — 구단 운영 창과 세계 축구 기록실(내가 결산한 해)이 같이 쓴다."""
    out, inc = "#ff7b7b", "#6fcf8b"
    rows = [("선수 연봉", "1군·B군·유스", -d["players"])] + ([("내 선수 연봉", "규모와 수입 계산에서는 뺌", -d["me"])] if d["me"] else [])
    rows.append(("감독·코치 연봉", "", -d["staff"]))
    if d["scale"] is None:
        rows.append(("운영비·구단 수입", "리그에 참가하면 생김", None))
    else:
        rows += [("운영비", f"{d['league']}({d['tier']}부) · 구단 규모 {d['scale']:.2f}배", -d["opex"]),
                 ("리그 배분금", "모든 구단 같은 금액", d["share"]), ("스폰서·관중", "구단 규모에 따라", d["commercial"]),
                 ("성적 보정", f"{d['rank']}위 / {d['teams']}팀" if d.get("rank") else "순위가 정해지면 반영", d["merit"])]
    tr = d.get("tr")                               # 이적 손익 — 이 기능 전에 결산한 해에는 없다
    inv = tr.get("inv_sold", 0) if tr else 0          # 투자로 산 선수를 되판 돈 — 판 돈에서 떼어 따로 한 줄(두 번 세지 않는다)
    if tr:
        ns = tr["n_sold"] - tr.get("n_inv", 0)
        rows.append(("이적 손익", f"판 돈 {_fmt(tr['sold'] - inv)}({ns}건) − 산 돈 {_fmt(tr['bought'])}({tr['n_bought']}건)"
                     if ns or tr["n_bought"] else "이적료가 있는 거래 없음", d["transfer"] - inv))
        if inv:
            rows.append(("투자 선수 매각", f"이적 투자금으로 샀던 선수 {tr['n_inv']}명을 판 돈", inv))
        import world_browser as wb

        def team_name(tid):
            r = conn.execute("SELECT name FROM teams WHERE id=?", (tid,)).fetchone()
            return CO.display_team_name(tid, r[0] if r else "?", conn)
        names = OR._player_names(conn, [wb.MY_PLAYER_ID if t["pid"] is None else t["pid"] for t in (tr["top_sold"], tr["top_bought"]) if t])
        for key, label, way, sign in (("top_sold", "　가장 비싸게 판 선수", "→", 1), ("top_bought", "　가장 비싸게 산 선수", "←", -1)):
            t = tr[key]
            if t:
                rows.append((label, f"{names.get(wb.MY_PLAYER_ID if t['pid'] is None else t['pid'], '?')} {way} {team_name(t['team'])}", sign * t["fee"]))
    pz = d.get("prize")                            # 대회 상금 — 이 기능 전에 결산한 해에는 없다
    if pz:
        rows.append(("대회 상금", "" if pz["items"] else prize_note(pz), pz["total"]))
        rows += [(f"　{i['name']}", i["result"], i["amount"]) for i in pz["items"]]
        for cut, what in zip(prize_cuts(pz), ("대륙 대회 상금은 구단 비용의 50%까지", "국내컵 상금은 구단 비용의 20%까지")):
            if cut:
                rows.append(("　한도를 넘은 금액", what, -cut))
    net = d["net"]
    mv, aw = (d.get("transfer") or 0) - inv, d.get("award") or 0
    rows.append(("구단주 부담" if net >= 0 else "흑자 → 구단 예산", f"수입 {_fmt(d['income'])}"
                 + (f" {'+' if mv > 0 else '−'} 이적 손익 {_fmt(abs(mv))}" if mv else "")
                 + (f" + 투자 선수 매각 {_fmt(inv)}" if inv else "") + (f" + 대회 상금 {_fmt(aw)}" if aw else "") + f" − 비용 {_fmt(d['cost'])}", -net))
    if d.get("dividend"):
        rows.append(("　내 재산으로 배당", "구단 예산이 비용의 50%를 넘은 만큼", d["dividend"]))
    if d["settled"] and net > 0:
        left = d["due"] - d["paid"]
        rows += ([("　구단 예산에서", "", -d["from_budget"])] if d["from_budget"] else []) + \
            [("　내 재산에서", "", -(d["paid"] - d["from_budget"]))] + ([("　미지급", "재산이 생기면 먼저 빠짐", -left)] if left else [])
    t = _fixed_table(["항목", "비고", "금액"], len(rows))
    for i, (name, note, v) in enumerate(rows):
        _cell(t, i, 0, name, "#ffdd44" if name.startswith(("구단주", "흑자")) else "#bbbbbb")
        _cell(t, i, 1, note, "#999999")
        _cell(t, i, 2, "-" if v is None or not v else ("-" if v < 0 else "+") + _fmt(abs(v)), "#777777" if not v else out if v < 0 else inc, _RIGHT)
    return _stretch(t, 1)


def _staff_table(rows, on_change=None, hard=False):
    """소속 | 직책 | 이름 | 국적 | 나이 | 능력 | 성향 | 부임 | 계약 | 연봉 (| 감독·유스 감독 줄의 [교체] — on_change(줄)을 준 경우)."""
    cols = ["소속", "직책", "이름", "국적", "나이", "OVR", "성향", "부임", "계약", "연봉"]
    t = _fixed_table(cols + ([""] if on_change else []), len(rows))
    if on_change:
        for i, r in enumerate(rows):
            if r.get("next"):
                _cell(t, i, len(cols), f"다음 시즌: {r['next']}", "#6fcf8b", _CENTER)
                continue
            if r["job"] == "수석코치":          # 감독 사단 — 따로 바꾸는 버튼은 없다
                continue
            b = QPushButton("감독 교체")
            b.setStyleSheet("padding:0px 8px;font-size:11px;")
            b.clicked.connect(lambda _=False, x=r: on_change(x))
            t.setCellWidget(i, len(cols), b)
    for i, r in enumerate(rows):
        head = r["job"] != "수석코치"
        _cell(t, i, 0, r["team"], "#b0b0b0")
        _cell(t, i, 1, r["job"], "#ffc14d" if head else "#cccccc")
        _cell(t, i, 2, r["name"], "#777777" if r["vacant"] else "#eeeeee")
        _cell(t, i, 3, r["nat"], "#b0b0b0")
        _cell(t, i, 4, "" if r["age"] is None else str(r["age"]), None, _CENTER)
        _cell(t, i, 5, "-" if hard else str(r["ability"] or "-"), None, _CENTER)
        _cell(t, i, 6, r["style"], "#b0b0b0")
        _cell(t, i, 7, f"{r['since']}년" if r["since"] else "-", None, _CENTER)
        _cell(t, i, 8, f"~{r['until']}년" if r["until"] else "-", None, _CENTER)
        _cell(t, i, 9, _fmt(r["salary"]) if r["salary"] else "-", "#ff9f7b" if r["salary"] else "#777777", _RIGHT)
    return _stretch(t, 6)


class _ScrollTab(QWidget):
    """세로로 쌓는 탭 — draw(레이아웃)이 내용을 채운다."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("QScrollArea{border:none;background:#1e1e1e;}")
        self.scroll.viewport().setStyleSheet("background:#1e1e1e;")
        lay.addWidget(self.scroll, 1)

    def fill(self, draw):
        pos = self.scroll.verticalScrollBar().value()
        body = QWidget()
        body.setObjectName("opsBody")
        body.setStyleSheet("QWidget#opsBody{background:#1e1e1e;}")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 6, 0)
        bl.setSpacing(8)
        try:
            draw(bl)
        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"[구단주] 운영 창 읽기 오류: {e}")
            bl.addWidget(QLabel("자료를 읽지 못했습니다"))
        bl.addStretch(1)
        old = self.scroll.takeWidget()
        if old is not None:
            old.deleteLater()
        self.scroll.setWidget(body)
        self.scroll.verticalScrollBar().setValue(pos)      # 주가 넘어가 다시 그려도 보던 자리 유지


def _fee_parts(s):
    """위약금 식의 괄호 안 — "남은 21주 ÷ 43주 + 이후 2시즌"."""
    return " + ".join(x for x in ((f"남은 {s['weeks']}주 ÷ {OM.SEASON_WEEKS}주" if s["weeks"] else ""),
                                  (f"이후 {s['seasons']}시즌" if s["seasons"] else "")) if x)


def _hard():
    """어려움 난이도 — OVR·능력을 숨긴다(세계 축구 기록실과 같은 기준)."""
    from game_engine import is_hard_mode
    return is_hard_mode()


class _CondRow(QWidget):
    """[2026-12-26] 계약 조건 고르기 — 리그 하나와 컵 하나까지. 둘 다 걸면 하나만 지켜도 달성(OR)."""
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(QLabel("계약 조건"))
        self.league, self.cup = QComboBox(), QComboBox()
        for cb in (self.league, self.cup):
            cb.currentIndexChanged.connect(lambda *_a: self.changed.emit())
        h.addWidget(self.league)
        h.addWidget(QLabel("또는"))
        h.addWidget(self.cup)
        self.info = _rich("")
        h.addWidget(self.info, 1)
        self.ref = None

    def fill(self, ref):
        """ref: owner_conditions.reference — 없으면(창설 준비 중) 숨긴다. 이미 고른 것은 남긴다."""
        self.ref = ref
        self.setVisible(ref is not None)
        old = self.value()
        for cb, first, items, key in ((self.league, "리그 조건 없음", CD.league_options(ref) if ref else [], old["league"]),
                                      (self.cup, "컵 조건 없음", CD.cup_options() if ref else [], old["cup"])):
            cb.blockSignals(True)
            cb.clear()
            cb.addItem(first, None)
            for v, name in items:
                cb.addItem(name, v)
            cb.setCurrentIndex(next((i for i in range(cb.count()) if cb.itemData(i) == key), 0) if key is not None else 0)
            cb.blockSignals(False)

    def value(self):
        cup = self.cup.currentData()
        return {"league": self.league.currentData(), "cup": tuple(cup) if cup else None}

    def show_quote(self, q):
        """대가·판정 시즌 한 줄. q가 없으면 비운다."""
        if not q:
            self.info.setText("<span style='color:#999'>걸지 않으면 조건 없는 계약입니다</span>")
        elif not q["ok"]:
            self.info.setText(f"<b style='color:#ff7b7b'>{q['reason']}</b>")
        else:
            y = q["judged"]
            self.info.setText((f"<b style='color:#ff9f7b'>연봉 +{q['mult'] * 100 - 100:.0f}%</b> · " if q["mult"] > 1 else "추가 연봉 없음 · ")
                              + f"판정 {y[0]}" + (f"~{y[-1]}" if len(y) > 1 else "") + "시즌 · 못 지키면 45~52주에 위약금 없이 해지 가능")
            self.setToolTip("추가 연봉은 이 감독에게만, 계약이 끝날 때까지 적용됩니다(승격·강등해도 유지).\n컵에 나가지 못한 시즌은 리그 조건으로, "
                            "리그 조건이 없으면 그 시즌 구단 목표로 판정합니다.")


class _HireDialog(QDialog):
    """감독·유스 감독 교체 공통 창 — 창을 먼저 띄우고(후보를 찾는 중) 바로 이어서 후보를 채운다. 위: 지금 사람·위약금, 가운데: 후보 표,
    아래: 고른 후보의 설명, 연봉·기간 협상, 확정. 규칙은 전부 owner_manager·owner_staff·owner_talks.
    열어 둔 채 기록실을 보거나 게임을 진행할 수 있게 다른 창을 막지 않는다."""
    open_record = pyqtSignal(str, int)              # 기록실에서 열 곳("manager"/"player", id)
    COLS = ()
    STRETCH = 1
    HINT = ""
    SRC = OM.SOURCE_KO                              # 구분 이름(보여줄 순서)
    SRC_COLOR = {"family": "#e59ad8", "club": "#ffb27d", "nation": "#f2d16b", "free": "#7fb2e5", "player": "#c9a0ff",
                 "low": "#7fb2e5", "high": "#9fd0ff", "coach": "#8fd3d9", "rookie": "#6fcf8b", "assistant": "#ffc14d", "own": "#ffc14d", "asst": "#8fd3d9"}

    def __init__(self, parent, title):
        super().__init__(parent)
        self.setModal(False)
        self.setWindowTitle(title)
        self.setStyleSheet(_QSS + _COMBO_QSS)
        self.resize(940, 600)
        self.cands, self.sv, self._clk, self._assets = [], None, None, 0
        self._hard = _hard()
        v = self._lay = QVBoxLayout(self)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(8)
        self.head_lbl = _rich("후보를 찾는 중입니다…")
        v.addWidget(self.head_lbl)
        self.tbl = _table(list(self.COLS))
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tbl.itemSelectionChanged.connect(self._sync)
        self.tbl.setColumnHidden(self.COLS.index("OVR"), self._hard)
        # 칸 폭 고정 — 후보를 채울 때마다 폭을 다시 재지 않게(선수단 탭과 같은 이유)
        hh = self.tbl.horizontalHeader()
        hh.setStretchLastSection(False)
        width = {"구분": 76, "이름": 130, "국적": 96, "나이": 44, "OVR": 48, "희망 연봉": 110, "기록실": 84}
        for i, name in enumerate(self.COLS):
            if i == self.STRETCH:
                hh.setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch)
            else:
                hh.setSectionResizeMode(i, QHeaderView.ResizeMode.Fixed)
                self.tbl.setColumnWidth(i, width.get(name, 90))
        v.addWidget(self.tbl, 1)
        self.notes = []                          # [2026-12-24 신민용 요청] 후보에 없는 가족과 이유 [(이름, 이유)]
        self.fam_lbl = _rich("")
        self.fam_lbl.setVisible(False)
        v.addWidget(self.fam_lbl)
        self.pick_lbl = _rich("후보를 고르면 희망 조건이 나옵니다")
        v.addWidget(self.pick_lbl)
        row = QHBoxLayout()
        self.sal_btn = QPushButton("연봉 협상")
        self.sal_btn.clicked.connect(self._on_talk_salary)
        self.sal_lbl = QLabel("")
        self.years = QComboBox()
        for y in range(OM.CONTRACT_YEARS[0], OM.CONTRACT_YEARS[1] + 1):
            self.years.addItem(f"{y}년", y)
        self.years.currentIndexChanged.connect(lambda *_a: self._sync_talk())
        self.yrs_btn = QPushButton("기간 협상")
        self.yrs_btn.clicked.connect(self._on_talk_years)
        self.yrs_lbl = QLabel("")
        self.agreed_lbl = QLabel("")             # [2026-12-23 신민용 리포트] 실제 계약은 늘 "합의된" 기간 — 고르는 칸은 협상에서 부를 기간
        self.agreed_lbl.setStyleSheet("color:#6fcf8b;font-weight:bold;")
        for w in (self.sal_btn, self.sal_lbl, self.agreed_lbl, QLabel("원하는 기간"), self.years, self.yrs_btn, self.yrs_lbl):
            row.addWidget(w)
        for lb in (self.sal_lbl, self.yrs_lbl):
            lb.setObjectName("sub")
        row.addStretch(1)
        no = QPushButton("닫기")
        no.clicked.connect(self.reject)
        self.ok_btn = QPushButton("교체하기")
        self.ok_btn.setObjectName("saveBtn")
        self.ok_btn.clicked.connect(self._on_ok)
        for b in (self.sal_btn, self.yrs_btn, no, self.ok_btn):
            b.setAutoDefault(False)
        row.addWidget(no)
        row.addWidget(self.ok_btn)
        v.addLayout(row)
        self._sync_talk()
        self.ok_btn.setEnabled(False)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.load)
        self._timer.start(0)

    # ── 자료 ──
    def _read(self, conn):
        """후보·위약금을 읽는다(하위 클래스)."""
        raise NotImplementedError

    def load(self):
        """후보를 (다시) 읽어 채운다 — 창을 연 직후와, 창을 열어 둔 채 주가 넘어갔을 때."""
        from database import get_conn
        self._timer.stop()
        old = self._picked()
        import time
        t0, OM.PERF[:] = time.perf_counter(), []
        conn = get_conn()
        try:
            self._clk = OS.refresh(conn)
            OM.PERF.append(("계약·장부", time.perf_counter() - t0))
            self._assets = CO._assets(conn)
            self._read(conn)
            conn.commit()                            # 맡아 둔 MG 번호
        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"[구단주] 교체 후보 읽기 오류: {e}")
            self.cands = []
            self.head_lbl.setText("후보를 읽지 못했습니다")
            return
        if self._hard:                               # 능력순 정렬도 실력을 드러내므로 구분 안에서 이름순
            order = {s: i for i, s in enumerate(self.SRC)}
            self.cands.sort(key=lambda c: (order[c["source"]], c["name"]))
        t1 = time.perf_counter()
        self._fill()
        self._fill_notes()
        t2 = time.perf_counter()
        if t2 - t0 > 1.0:            # [2026-12-22] 느린 곳을 바로 알 수 있게 부분별 시간을 남긴다
            got = sum(s for _n, s in OM.PERF)
            print(f"[구단주] 후보 찾기 {t2 - t0:.2f}초 — " + " · ".join(f"{n} {s:.2f}" for n, s in OM.PERF if s >= 0.05)
                  + f" · 위약금·수석 {max(0.0, t1 - t0 - got):.2f} · 표 {t2 - t1:.2f}")
        i = next((k for k, c in enumerate(self.cands) if old and c["cand"] == old["cand"]), None)
        if i is not None:
            self.tbl.selectRow(i)
        self._sync()

    def _cells(self, c):
        """{칸 이름: (글, 색, 정렬)}"""
        t = c["terms"]
        return {"구분": (self.SRC[c["source"]], self.SRC_COLOR[c["source"]], _CENTER), "이름": (c["name"], "#eeeeee", None),
                "국적": (c["nationality"], "#b0b0b0", None), "나이": (str(c["age"]), None, _CENTER),
                "OVR": ("-" if self._hard else str(c["ability"] or "-"), None, _CENTER), "성향": (c.get("style", ""), "#b0b0b0", None),
                "희망 연봉": ("결렬" if t["broken"] else _fmt(t["salary"]),
                          "#777777" if t["broken"] else "#6fcf8b" if t["salary"] < t["ask_salary"] else "#ff9f7b", _RIGHT)}

    def _fill(self):
        t = self.tbl
        t.blockSignals(True)
        t.setUpdatesEnabled(False)
        t.clearSelection()
        t.setRowCount(0)
        t.setRowCount(len(self.cands))
        rec = self.COLS.index("기록실")
        for i, c in enumerate(self.cands):
            for name, (text, col, al) in self._cells(c).items():
                if name in self.COLS:
                    _cell(t, i, self.COLS.index(name), text, col, *((al,) if al is not None else ()))
            if c["record"]:
                b = QPushButton("기록실")
                b.setStyleSheet("padding:0px 6px;font-size:11px;")
                b.setAutoDefault(False)
                b.clicked.connect(lambda _=False, r=c["record"]: self.open_record.emit(r[0], int(r[1])))
                t.setCellWidget(i, rec, b)
        t.setUpdatesEnabled(True)
        t.blockSignals(False)

    NOTE_MAX = 3

    def _fill_notes(self):
        """후보에 없는 가족 — 세 명까지 한 줄씩, 나머지는 인원만(마우스를 올리면 전부)."""
        import html
        ls = [f"{html.escape(n)}: {html.escape(w)}" for n, w in self.notes]
        more = f"<br>외 {len(ls) - self.NOTE_MAX}명" if len(ls) > self.NOTE_MAX else ""
        self.fam_lbl.setText("<span style='color:#e59ad8'>후보가 아닌 가족</span> · " + "<br>".join(ls[:self.NOTE_MAX]) + more if ls else "")
        self.fam_lbl.setToolTip("<br>".join(ls))
        self.fam_lbl.setVisible(bool(ls))

    def _picked(self):
        rows = self.tbl.selectionModel().selectedRows()
        return self.cands[rows[0].row()] if rows and rows[0].row() < len(self.cands) else None

    # ── 협상 ──
    def _talk_key(self):
        """(팀 id, 자리) — owner_talks 협상 저장 자리."""
        raise NotImplementedError

    def _talk(self, fn, *args):
        from database import get_conn
        c = self._picked()
        if not c:
            return None
        r = fn(get_conn(), *self._talk_key(), self._clk[0], c["terms"], *args)
        i = self.cands.index(c)
        _cell(self.tbl, i, self.COLS.index("희망 연봉"), *self._cells(c)["희망 연봉"])
        self._sync(keep_years=True)
        return r

    def _on_talk_salary(self):
        c = self._picked()
        before = c["terms"]["salary"] if c else 0
        r = self._talk(OT.talk_salary)
        if r and r["ok"]:
            self.sal_lbl.setText((f"✅ {_fmt(before)} → {_fmt(c['terms']['salary'])}  " if r["success"] else "❌ 연봉 그대로  ")
                                 + self.sal_lbl.text())

    def _on_talk_years(self):
        c = self._picked()
        r = self._talk(OT.talk_years, self.years.currentData())
        if not r or not r["ok"]:
            return
        if c["terms"]["broken"]:
            QMessageBox.information(self, "협상 결렬", f"{c['name']}과(와)의 계약 기간 협상이 결렬됐습니다. 올해는 데려올 수 없습니다.")
            return
        self.yrs_lbl.setText((f"✅ {c['terms']['years']}년으로  " if r["success"] else "❌ 기간 그대로  ") + self.yrs_lbl.text())

    def _sync_talk(self):
        """협상 버튼·남은 기회 — 성공률은 쉬움에서만, 어려움에서는 남은 기회도 숨긴다(선수 협상과 같은 규칙)."""
        c = self._picked() if self.cands else None
        t = c["terms"] if c else None
        self.agreed_lbl.setText(f"   합의된 계약 {t['years']}년  " if t and not t["broken"] else "   ")
        self.years.setEnabled(bool(t) and not t["broken"])
        if not t or t["broken"]:
            for b in (self.sal_btn, self.yrs_btn):
                b.setEnabled(False)
            self.sal_lbl.setText("")
            self.yrs_lbl.setText("")
            return
        from game_engine import get_difficulty
        easy = get_difficulty() == "easy"
        at_floor = t["salary"] <= t["floor"]
        self.sal_btn.setEnabled(bool(t["sal_left"]) and not at_floor)
        self.sal_lbl.setText("더 내릴 수 없음" if at_floor else "" if self._hard else
                             f"남은 기회 {t['sal_left']}번" + (f" · 성공률 {OT.salary_chance(t) * 100:.0f}%" if easy and t["sal_left"] else ""))
        other = self.years.currentData() != t["years"]
        self.yrs_btn.setEnabled(bool(t["yrs_left"]) and other)
        self.yrs_lbl.setText("" if self._hard else
                             f"남은 기회 {t['yrs_left']}번" + (f" · 성공률 {OT.years_chance(t) * 100:.0f}%" if easy and t["yrs_left"] else ""))

    def _set_years(self, y):
        self.years.blockSignals(True)
        self.years.setCurrentIndex(self.years.findData(y))
        self.years.blockSignals(False)

    # ── 고르기·확정 ──
    def _total_fee(self):
        raise NotImplementedError

    def _comp(self):
        """고른 후보가 다른 구단·대표팀 현직이면 그쪽에 낼 보상금."""
        c = self._picked()
        return c["comp"]["fee"] if c and c["source"] in OM.AWAY else 0

    @staticmethod
    def _comp_line(c):
        s = c["comp"]
        return (f"<br>{c['club']['team']}에 줄 보상금 <b style='color:#ff7b7b'>{_fmt(s['fee'])}</b> = 다음 시즌 연봉 {_fmt(s['salary'])} × 남은 "
                f"{s['seasons']}년" if s["fee"] else "<br><span style='color:#6fcf8b'>올해로 계약이 끝나 보상금 없음</span>")

    def _head(self):
        raise NotImplementedError

    def _detail(self, c):
        """고른 후보 설명 줄(하위 클래스가 덧붙인다)."""
        t = c["terms"]
        cut = f" (희망 {_fmt(t['ask_salary'])})" if t["salary"] < t["ask_salary"] else ""
        return (f"<b>{c['name']}</b> · {c['note']} · 연봉 <b style='color:#ff9f7b'>{_fmt(t['salary'])}</b>{cut} · 희망 기간 "
                f"{t['ask_years']}년" + (f" → {t['years']}년" if t["years"] != t["ask_years"] else ""))

    def _sync(self, *_a, keep_years=False):
        if self.sv is None:
            return
        c = self._picked()
        total = self._total_fee()
        stop = "재산이 부족해 교체할 수 없습니다" if total > self._assets else None
        self.head_lbl.setText("<br>".join(self._head() + [
            f"내는 위약금{'·보상금' if c and c['source'] in OM.AWAY else ''} <b style='color:#ff7b7b'>{_fmt(total) if total else '없음'}</b> · 내 재산 {_fmt(self._assets)}"
            + (f" <b style='color:#ff4444'>— {stop}</b>" if stop else "")]))
        if c and not keep_years:
            self._set_years(c["terms"]["years"])
        self._sync_talk()
        ok = c is not None and not stop and not c["terms"]["broken"]
        self.ok_btn.setEnabled(ok)
        if c is None:
            self.pick_lbl.setText("후보를 고르면 희망 조건이 나옵니다" + self.HINT if self.cands else "지금은 이 자리의 수준에 맞는 후보가 없습니다")
        elif c["terms"]["broken"]:
            self.pick_lbl.setText(f"<b>{c['name']}</b> · 협상이 결렬돼 올해는 데려올 수 없습니다")
        else:
            self.pick_lbl.setText(self._detail(c))

    def _confirm_text(self, c):
        raise NotImplementedError

    def _cost_text(self, c):
        fee = self._total_fee()
        return f"위약금 {_fmt(fee)}이 내 재산에서 빠집니다.\n" if fee else "위약금은 없습니다.\n"

    def _apply(self, c):
        raise NotImplementedError

    def _on_ok(self):
        c = self._picked()
        if not c:
            return
        t = c["terms"]
        want = self.years.currentData()
        msg = (self._confirm_text(c) + f"\n\n합의된 계약 {t['years']}년"
               + (f" (원하는 기간 {want}년은 협상에서 합의되지 않음)" if want != t["years"] else "")
               + f" · 연봉 {_fmt(t['salary'])}\n" + self._cost_text(c) + "\n진행할까요?")
        if QMessageBox.question(self, "교체 확인", msg) != QMessageBox.StandardButton.Yes:
            return
        r = self._apply(c)
        if not r.get("ok"):
            QMessageBox.information(self, "교체", r.get("reason") or "바꾸지 못했습니다")
            self.load()
            return
        self.accept()


class YouthChangeDialog(_HireDialog):
    """유스 감독 교체 — U-15: 가족 · 무직 유스 감독 · 신인. U-18·U-21: 가족 · 승격 · 현직(44~52주) · 무직 유스 감독 · 무직 수석코치,
    맞는 경력자가 5명이 안 되면 신인도(owner_staff.youth_candidates)."""
    COLS = ("구분", "이름", "국적", "나이", "OVR", "경력", "희망 연봉", "기록실")
    STRETCH = 5
    SRC = OS.YOUTH_SOURCE_KO

    def __init__(self, parent, vy_id, seat, title):
        self._vy, self._seat, self._title = int(vy_id), seat, title
        self.HINT = "" if "U-15" in title else " · 다른 구단의 현직 유스 감독은 44~52주에 연락할 수 있습니다."
        super().__init__(parent, title + " 교체")

    def _talk_key(self):
        return self._vy, self._seat

    def _read(self, conn):
        owner = conn.execute("SELECT parent_team_id FROM teams WHERE id=?", (self._vy,)).fetchone()[0]
        self.cands = OS.youth_candidates(owner, self._vy, self._seat, conn, self._clk)
        self.sv = OS.coach_severance(conn, self._vy, self._seat, self._clk)
        here = [{"source": "family", "key": self.sv["manager_id"], "cand": ""}] if self.sv["manager_id"] else []      # 지금 이 자리 감독
        self.notes = OT.family_notes(conn, "youth", self._clk, None, self.cands + here, self._hard)
        self._old = OM._name(conn, self.sv["manager_id"]) if self.sv["manager_id"] else None

    def _total_fee(self):
        return self.sv["fee"] + self._comp()

    def _late(self):
        c = self._picked()
        return bool(c and c["source"] == "club")

    def _cells(self, c):
        return dict(super()._cells(c), 경력=(c["note"], "#b0b0b0", None))

    def _detail(self, c):
        return super()._detail(c) + (self._comp_line(c) if c["source"] == "club" else
                                     f"<br>올라가면 {c['club']['title']} 감독 자리는 비고, 새로 뽑지 않으면 연말에 저절로 채워집니다."
                                     if c["source"] == "own" else "")

    def _cost_text(self, c):
        if c["source"] != "club":
            return super()._cost_text(c)
        t, comp, old = c["terms"], self._comp(), self.sv["fee"]
        return (f"  · {c['club']['team']} 보상금: {_fmt(comp) if comp else '없음 (올해 계약 만료)'}\n"
                f"  · 지금 감독 위약금: {_fmt(old) if old else '없음'}\n"
                f"  · 오늘 내 재산에서 빠지는 돈: {_fmt(self._total_fee())}\n"
                f"  · 새 감독 연봉: 해마다 {_fmt(t['salary'])}, {t['years']}년 모두 {_fmt(t['salary'] * t['years'])}\n")

    def _head(self):
        s = self.sv
        when = "다음 시즌부터 부임(그때까지는 지금 감독이 맡습니다)" if self._late() else "바로 부임"
        if not self._old:
            return ["지금 공석입니다" + (f" · 새 감독은 {when}" if self._late() else "")]
        return [f"지금 <b>{self._old}</b> · 계약 ~{s['until']}년 · 새 감독은 {when}",
                f"위약금 {_fmt(s['fee'])} = 연봉 {_fmt(s['salary'])} × ({_fee_parts(s)})" if s["fee"] else "계약이 끝나 위약금 없음"]

    def _confirm_text(self, c):
        return (f"{self._title}을 {c['name']}({self.SRC[c['source']]})(으)로 바꿉니다."
                + ("\n합의하면 올해 12월까지는 지금 구단에 남고 다음 해 1주차에 부임하며, 취소하거나 바꿀 수 없습니다." if c["source"] == "club" else
                   f"\n{c['club']['title']} 감독 자리는 비게 됩니다." if c["source"] == "own" else ""))

    def _apply(self, c):
        return OS.change_youth_coach(self._vy, self._seat, c["source"], c["key"])


class ManagerChangeDialog(_HireDialog):
    """1군·B군 감독 교체 — 가족 · 무직 · 은퇴를 앞둔 선수 · 신인 · 수석 승격. 수석코치의 뜻과 새 수석도 같이 보여준다."""
    COLS = ("구분", "이름", "국적", "나이", "OVR", "성향", "희망 연봉", "기록실")
    STRETCH = 5
    HINT_NEW = " · 하부 경험 7 · 상위 경험 5 · 현직 수석 5 · 신인 3명까지(이 리그 평균에 맞는 사람만)"
    HINT = " · 다른 구단·대표팀 감독은 44~52주에 연락할 수 있습니다(대표팀은 그 나라의 대회가 끝난 뒤). 51~52주에 후보가 가장 많습니다."

    def __init__(self, parent, team_id, team_name, at_end=False):
        self._tid, self._team, self.wish, self._asst_line = int(team_id), team_name, None, ""
        self._at_end = bool(at_end)              # 시즌 중에 다음 감독만 미리 정한다("이번 시즌까지만"을 고른 감독)
        super().__init__(parent, f"{'다음 감독 선임' if at_end else '감독 교체'} — {team_name}")
        if at_end:
            self.ok_btn.setText("선임하기")
        self.keep = QCheckBox("수석코치 잔류를 허용합니다 (수석 위약금 없음)")
        self.keep.setVisible(False)
        self.keep.toggled.connect(lambda *_a: self._sync(keep_years=True))
        self._lay.insertWidget(1, self.keep)
        self.cond, self._cq = None, None
        if CD.on():
            self.cond = _CondRow(self)
            self.cond.setVisible(False)
            self.cond.changed.connect(lambda *_a: self._sync(keep_years=True))
            self._lay.insertWidget(self._lay.count() - 1, self.cond)

    def _talk_key(self):
        return self._tid, "manager"

    def _read(self, conn):
        self.cands = OM.candidates(self._tid, conn, late=self._at_end)
        self.notes = OM.family_notes(self._tid, conn, self._clk, self.cands, self._hard)
        self._prep = CF.preparing(self._tid, conn)          # 창설 준비 중
        if self._prep:
            self.HINT = self.HINT_NEW
        end = OM.end_clock(self._clk)
        self.sv = OM.severance(self._tid, conn)
        self.sv_end = OM.severance(self._tid, conn, at_end=True)        # 은퇴를 앞둔 선수 — 지금 감독이 시즌을 마친다
        self.wish = OS.assistant_wish(conn, self._tid, self._clk)
        self.asv = OS.coach_severance(conn, self._tid, "assistant", self._clk, with_manager=True)
        self.asv_end = OS.coach_severance(conn, self._tid, "assistant", end, with_manager=True)
        self._old = OM._name(conn, self.sv["manager_id"]) if self.sv["manager_id"] else None
        self._plan = OM.plan_of(conn, self._tid, self.sv["manager_id"], self._clk[0]) if self.sv["manager_id"] else None
        self._asst = OM._name(conn, self.wish["manager_id"]) if self.wish else None
        self.keep.setVisible(bool(self.wish and self.wish["stay"]))
        if self.cond is not None:
            self.cond.fill(CD.reference(conn, self._tid))

    def _late(self):
        """고른 후보가 연말에 부임하나(은퇴를 앞둔 선수 · 다음 감독을 미리 정하는 창)."""
        if self._at_end:
            return True
        c = self._picked()
        return bool(c and c["source"] == "player")

    def _asst_fee(self):
        """지금 고른 대로면 낼 수석 위약금 — 남거나 승격하면 0."""
        c = self._picked()
        if not self.wish or self.keep.isChecked() or (c and c["source"] == "assistant"):
            return 0
        return (self.asv_end if self._late() else self.asv)["fee"]

    def _total_fee(self):
        return (self.sv_end if self._late() else self.sv)["fee"] + self._asst_fee() + self._comp()

    def _cost_text(self, c):
        if c["source"] not in OM.AWAY:
            return self._cond_line(c) + super()._cost_text(c)
        t, m, comp = dict(c["terms"], salary=self._pay(c)), c["club"], self._comp()
        old = self.sv["fee"]
        return self._cond_line(c) + (f"  · {m['team']} 보상금: {_fmt(comp) if comp else '없음 (올해 계약 만료)'}\n"
                f"  · 지금 감독 위약금: {_fmt(old) if old else '없음'}\n"
                f"  · 지금 수석코치 위약금: {_fmt(self._asst_fee()) if self._asst_fee() else '없음'}\n"
                f"  · 오늘 내 재산에서 빠지는 돈: {_fmt(self._total_fee())}\n"
                f"  · 새 감독 연봉: 해마다 {_fmt(t['salary'])}, {t['years']}년 모두 {_fmt(t['salary'] * t['years'])}\n")

    def _head(self):
        late = self._late()
        s, a = (self.sv_end, self.asv_end) if late else (self.sv, self.asv)
        when = "바로 부임" if self.sv["in_season"] and not late else "다음 시즌부터 부임(올해 시즌은 지금 감독 기록으로 남습니다)"
        out = []
        if self._prep and not self.sv["in_season"]:
            when = "다음 해 1주에 부임"
        if not self._old:
            out.append(f"지금 감독이 없습니다 · 새 감독은 {when}" + (f" · <b style='color:#ffdd44'>{self._prep['year']}시즌부터 리그 참가</b>"
                                                                  if self._prep else ""))
        elif s.get("waived"):
            out.append(f"지금 감독 <b>{self._old}</b> · 계약 ~{s['until']}년 · <b style='color:#6fcf8b'>조건 미달 해지 — 위약금 없음</b> "
                       f"<span style='color:#999'>(원래 {_fmt(s['waived'])}, 수석코치도 없음)</span> · 새 감독은 {when}")
        elif s["fee"]:
            out += [f"지금 감독 <b>{self._old}</b> · 계약 ~{s['until']}년 · 새 감독은 {when}",
                    f"감독 위약금 {_fmt(s['fee'])} = 연봉 {_fmt(s['salary'])} × ({_fee_parts(s)})"]
        elif self._at_end:
            out.append(f"지금 감독 <b>{self._old}</b> · 이번 시즌까지만 맡고 <b style='color:#6fcf8b'>위약금 없이</b> 떠납니다 · 새 감독은 다음 시즌부터 부임")
        else:
            out.append(f"지금 감독 <b>{self._old}</b> · 이번 시즌으로 계약이 끝나 <b style='color:#6fcf8b'>위약금 없음</b> · 새 감독은 {when}"
                       + ("" if self.sv["in_season"] else
                          "<br><span style='color:#ff8844'>" + ("다음 감독을 정하지 않으면 감독 시장이 새 감독을 뽑습니다." if self._plan == "leave" else
                                                                f"올해 안에 바꾸지 않으면 {CO.OWNER_AUTO_RENEW_YEARS}년 자동 재계약됩니다.") + "</span>"))
        w = self.wish
        if not w:
            return out + ["수석코치 공석"]
        mind = " · ".join(x for x in ("감독이 되기를 원함" if w["head"] else "", "팀에 남기를 원함" if w["stay"] else "") if x) \
            or "감독과 함께 떠남"
        return out + [f"수석코치 <b>{self._asst}</b> · 계약 ~{a['until']}년 · <span style='color:#ffc14d'>{mind}</span>"
                      + (f" · 위약금 {_fmt(a['fee'])} = 연봉 {_fmt(a['salary'])} × ({_fee_parts(a)})" if a["fee"] else "")]

    def _sync(self, *_a, keep_years=False):
        c = self._picked()
        if self.sv is not None:
            self.keep.setEnabled(not (c and c["source"] == "assistant"))
        self._cq = None
        if self.cond is not None and self.cond.ref is not None:
            v = self.cond.value()
            if c and not c["terms"]["broken"] and not CD.empty(v):
                from database import get_conn
                self._cq = CD.quote(get_conn(), self._tid, v, c["terms"]["years"], c["terms"]["willing"], c["ease"], c["cand"],
                                    self._late() or not self.sv["in_season"], self.cond.ref)
            self.cond.show_quote(self._cq)
        super()._sync(keep_years=keep_years)
        if self._cq and not self._cq["ok"]:
            self.ok_btn.setEnabled(False)

    def _detail(self, c):
        from database import get_conn
        conn = get_conn()
        sp = OM.staff_plan(self._tid, c["source"], c["key"], self.keep.isChecked(), conn, self._clk, self._at_end)
        conn.commit()
        n = sp["new"]
        self._asst_line = (f"수석코치는 {self._asst} 그대로" if sp["keep"] else
                           f"새 수석코치 {n['name']} ({OS.ASST_SOURCE_KO[n['source']]} · {n['age']}세"
                           + ("" if self._hard else f" · 능력 {n['ability'] or '-'}") + ")")
        out = super()._detail(c)
        if c["source"] in OM.AWAY:
            out += self._comp_line(c)
        if self._cq and self._cq["ok"] and self._cq["mult"] > 1:
            out += f"<br>조건을 받는 대신 연봉 <b style='color:#ff9f7b'>{_fmt(self._pay(c))}</b>"
        return out + f"<br>{self._asst_line}"

    def _pay(self, c):
        """조건의 대가까지 넣은 연봉."""
        return int(round(c["terms"]["salary"] * (self._cq["mult"] if self._cq and self._cq["ok"] else 1.0)))

    def _cond_line(self, c):
        if not (self._cq and self._cq["ok"]):
            return ""
        return (f"계약 조건: {CD.text(self.cond.value(), self.cond.ref['league'])}"
                + (f" · 연봉은 {_fmt(self._pay(c))}으로 오릅니다" if self._cq["mult"] > 1 else "") + "\n")

    def _confirm_text(self, c):
        if self._at_end and self.sv["in_season"]:
            return (f"{self._team}의 다음 감독으로 {c['name']}({OM.SOURCE_KO[c['source']]})을(를) 정합니다.\n{self._asst_line}"
                    + f"\n{self._old} 감독은 이번 시즌을 마치고 떠나며, 새 감독은 다음 시즌부터 부임합니다. 정한 뒤에는 바꿀 수 없습니다."
                    + ("\n이 선수는 이번 시즌 뒤 반드시 은퇴합니다." if c["source"] == "player" else ""))
        return (f"{self._team} 감독을 {c['name']}({OM.SOURCE_KO[c['source']]})(으)로 바꿉니다.\n{self._asst_line}"
                + (f"\n합의하면 올해 12월까지는 지금 {'구단' if c['source'] == 'club' else '대표팀'}에 남고 다음 해 1주차에 부임하며, 취소하거나 바꿀 수 "
                   "없습니다." if c["source"] in OM.AWAY else
                   "\n이 선수는 이번 시즌 뒤 반드시 은퇴하고 다음 시즌부터 부임하며, 정한 뒤에는 바꿀 수 없습니다." if c["source"] == "player" else
                   "" if self.sv["in_season"] else "\n연말까지는 지금 구단의 수석코치로 남고 다음 해 1주에 부임하며, 정한 뒤에는 바꿀 수 없습니다."
                   if c["source"] == "coach" else "\n새 감독은 다음 시즌부터 부임하며, 정한 뒤에는 바꿀 수 없습니다."))

    def _apply(self, c):
        return OM.change_manager(self._tid, c["source"], c["key"], keep_assistant=self.keep.isChecked(), at_end=self._at_end,
                                 cond=self.cond.value() if self._cq else None)


class RenewCondDialog(QDialog):
    """[2026-12-26] 조건을 걸고 재계약 — 1단계의 재계약(2년)에 조건만 붙인다."""

    def __init__(self, parent, team_id, team_name, name):
        super().__init__(parent)
        from database import get_conn
        self._tid, n = int(team_id), CO.OWNER_AUTO_RENEW_YEARS
        self.setWindowTitle(f"조건 걸고 재계약 — {team_name}")
        self.setStyleSheet(_QSS + _COMBO_QSS)
        self.resize(820, 190)
        v = QVBoxLayout(self)
        v.addWidget(_rich(f"<b>{team_name}</b> 감독 <b>{name}</b> · 시즌이 끝나면 {n}년 재계약<br><span style='color:#999'>둘 다 걸면 하나만 지켜도 "
                          "달성입니다. 계약 마지막 해는 원래 위약금이 없어 판정하지 않습니다.</span>"))
        self.cond = _CondRow(self)
        self.cond.fill(CD.reference(get_conn(), self._tid))
        self.cond.changed.connect(self._sync)
        v.addWidget(self.cond)
        row = QHBoxLayout()
        row.addStretch(1)
        no = QPushButton("닫기")
        no.clicked.connect(self.reject)
        self.ok_btn = QPushButton("재계약하기")
        self.ok_btn.setObjectName("saveBtn")
        self.ok_btn.clicked.connect(self._on_ok)
        row.addWidget(no)
        row.addWidget(self.ok_btn)
        v.addLayout(row)
        self._sync()

    def _sync(self, *_a):
        from database import get_conn
        c = self.cond.value()
        q = None if CD.empty(c) else CD.renew_quote(get_conn(), self._tid, c, self.cond.ref)
        self.cond.show_quote(q)
        self.ok_btn.setEnabled(bool(q and q["ok"]))

    def _on_ok(self):
        r = CD.sign_renew(self._tid, self.cond.value())
        if not r["ok"]:
            QMessageBox.information(self, "재계약", r["reason"])
            return
        self.accept()


# 최근 이적 '구분' 색 — owner_records.transfer_label
_DIR_COLOR = {"영입": "#7fb2e5", "매각": "#6fcf8b", "방출": "#ff9f7b", "연장": "#e0d08a", "임대": "#b9a3e3"}


class InvestDialog(QDialog):
    """[2026-12-23 신민용 확정] 이적 투자 — 규칙과 한도는 club_invest, 여기는 금액과 출처만 고른다."""

    def __init__(self, parent, team_id, team_name):
        super().__init__(parent)
        from database import get_conn
        self._tid, self.lim, y = int(team_id), CI.limits(team_id, get_conn()), CO._clock(get_conn())[0]
        self.setWindowTitle(f"이적 투자 — {team_name}")
        self.setStyleSheet(_QSS + _COMBO_QSS + "QRadioButton{color:#e0e0e0;font-size:12px;} QRadioButton:disabled{color:#777777;}"
                           "QSpinBox{background:#2a2a2a;color:#e0e0e0;border:1px solid #444;border-radius:3px;padding:4px 6px;font-size:13px;}")
        self.resize(520, 330)
        v, m = QVBoxLayout(self), self.lim
        v.setSpacing(8)
        v.addWidget(_rich(f"구단 비용 <b>{_fmt(m['cost'])}</b> · 이번 시즌 한도 <b>{_fmt(m['season_cap'])}</b> (비용의 20%) · 쌓아 둘 수 있는 한도 "
                          f"<b>{_fmt(m['total_cap'])}</b> (40%)<br>지금 투자금 {_fmt(m['balance'])} · 이번 시즌에 넣은 돈 {_fmt(m['used'])} · "
                          f"<b>더 넣을 수 있는 돈 {_fmt(m['room'])}</b>"))
        self.src = {"assets": QRadioButton(f"내 재산에서 ({_fmt(m['assets'])})"), "budget": QRadioButton(f"구단 예산에서 ({_fmt(m['budget'])})")}
        for k, b in self.src.items():
            b.setEnabled(m[k] > 0)
            b.toggled.connect(lambda *_a: self._sync())
            v.addWidget(b)
        row = QHBoxLayout()
        self.amount = QSpinBox()                  # 만원 단위
        self.amount.setSuffix(" 만원")
        self.amount.setGroupSeparatorShown(True)
        self.amount.setMinimumWidth(190)
        self.amount.valueChanged.connect(lambda *_a: self._sync())
        row.addWidget(self.amount)
        for text, part in (("25%", 0.25), ("50%", 0.5), ("최대", 1.0)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, p=part: self.amount.setValue(int(self.amount.maximum() * p)))
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.info = _rich()
        v.addWidget(self.info)
        v.addWidget(_note(f"※ 언제든 넣을 수 있고, {y}년에 넣은 돈은 {y}년 연말에 {y + 1}년 팀을 맞출 때 씁니다 — AI 이적이 모두 끝난 뒤 감독이 약한 자리를 최대 2명까지 보강합니다. 골키퍼는 사지 않고, 선발 평균보다 OVR이 "
                          "3 넘게 높은 선수도 사지 않습니다.\n※ 못 쓴 돈은 다음 시즌으로 넘어가고, 구단을 팔면 돌려받습니다. 적자를 메우는 데는 쓰이지 않습니다(44주차 "
                          "시즌 결산이 적자면 구단 예산·내 재산에서 따로 나가니 남겨 두세요)."))
        v.addStretch(1)
        foot = QHBoxLayout()
        foot.addStretch(1)
        self.ok = QPushButton("투자하기")
        self.ok.setObjectName("saveBtn")
        self.ok.clicked.connect(self._on_ok)
        no = QPushButton("닫기")
        no.clicked.connect(self.reject)
        foot.addWidget(self.ok)
        foot.addWidget(no)
        v.addLayout(foot)
        next((b for k, b in self.src.items() if m[k] > 0), self.src["assets"]).setChecked(True)
        self._sync()

    def _source(self):
        return "budget" if self.src["budget"].isChecked() else "assets"

    def _sync(self):
        if not hasattr(self, "ok"):
            return
        m = self.lim
        self.amount.setMaximum(max(0, min(m["room"], m[self._source()])) // 10 if m["ok"] else 0)
        x = self.amount.value() * 10
        self.info.setText(f"<span style='color:#ff7b7b'>{m['reason']}</span>" if not m["ok"] else
                          f"투자할 돈 <b>{_fmt(x)}</b> → 투자금 {_fmt(m['balance'] + x)}")
        self.ok.setEnabled(m["ok"] and x > 0)

    def _on_ok(self):
        r = CI.invest(self._tid, self.amount.value() * 10, self._source())
        if r.get("ok"):
            self.accept()
        else:
            QMessageBox.information(self, "이적 투자", r.get("reason") or "실패")


class OwnerOpsWindow(QDialog):
    open_record = pyqtSignal(str, int)      # 후보의 기록실 버튼 — 메인 화면이 기록실 창을 연다
    changed = pyqtSignal()          # 감독을 바꾼 뒤(위약금으로 내 재산이 바뀐다 — 메인 화면 갱신용)
    TABS = ("now", "staff", "squad", "money")

    def __init__(self, parent=None, team_id=None):
        super().__init__(parent)
        self.setModal(False)
        self.setStyleSheet(_QSS + _COMBO_QSS)
        self.resize(1040, 720)
        self._tid = None
        self._dirty = set(self.TABS)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(6)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 8, 12, 8)
        cl.setSpacing(3)
        self.name_lbl = QLabel("")
        self.name_lbl.setObjectName("clubName")
        self.live_lbl = _rich()
        cl.addWidget(self.name_lbl)
        cl.addWidget(self.live_lbl)
        v.addWidget(card)

        self.tabs = QTabWidget()
        self.now_tab, self.staff_tab = _ScrollTab(), _ScrollTab()
        self.tabs.addTab(self.now_tab, "📊 현황")
        self.tabs.addTab(self.staff_tab, "🧑‍🏫 감독·코치")
        self.tabs.addTab(self._build_squad(), "👥 선수단")
        self.tabs.addTab(self._build_money(), "🧾 재정")
        self.tabs.currentChanged.connect(lambda *_a: self._draw_current())
        v.addWidget(self.tabs, 1)
        if team_id is not None:
            self.set_team(team_id)

    # ── 공통 ──────────────────────────────────────────────────────────
    def set_team(self, tid):
        from database import get_conn
        conn = get_conn()
        if tid != self._tid:
            self._tid = int(tid)
            name = CO.display_team_name(tid, CO.original_team_name(tid, conn), conn)
            self.setWindowTitle(f"구단 운영 — {name}")
            self.name_lbl.setText(name)
            self._fill_team_combo(conn)
            self._fill_fin_years(conn)
        self.refresh()

    def refresh(self):
        """주가 넘어갔거나 구단이 바뀜 — 머리 줄과 지금 보는 탭만 다시 읽고, 나머지는 열 때 읽는다."""
        if self._tid is None:
            return
        self._dirty = set(self.TABS)
        self._draw_head()
        self._draw_current()
        dlg = getattr(self, "_hire", None)
        if dlg is not None and dlg._clk is not None:         # 교체 창을 열어 둔 채 주가 넘어갔으면 후보·위약금도 다시
            from database import get_conn
            if tuple(dlg._clk) != tuple(OM._now(get_conn())):
                dlg.load()

    def _draw_head(self):
        from database import get_conn
        try:
            st = OR.live_standing(self._tid, get_conn())
        except Exception as e:
            print(f"[구단주] 순위 읽기 오류: {e}")
            st = None
        self.live_lbl.setText(OwnerWindow.live_text(st, CF.preparing(self._tid, get_conn()) if not st else None))

    def _draw_current(self):
        key = self.TABS[self.tabs.currentIndex()]
        if self._tid is None or key not in self._dirty:
            return
        self._dirty.discard(key)
        {"now": lambda: self.now_tab.fill(self._draw_now), "staff": lambda: self.staff_tab.fill(self._draw_staff),
         "squad": self._draw_squad, "money": self._draw_finance}[key]()

    # ── 현황 ──────────────────────────────────────────────────────────
    def _draw_now(self, bl):
        from database import get_conn
        conn = get_conn()
        year = OR._state(conn)[0]
        hard = _hard()
        sq = OR.live_squad(self._tid, conn)
        mgr = next((r for r in OR.staff_rows(self._tid, conn) if r["job"] == "감독"), None)
        lines = []
        if mgr and mgr.get("next"):
            lines.append(f"다음 시즌 감독 <b style='color:#6fcf8b'>{mgr['next']}</b> (연말에 부임)")
        if mgr and not mgr["vacant"]:
            more = " · ".join(x for x in ("" if hard else f"능력 {mgr['ability'] or '-'}",
                                          f"계약 ~{mgr['until']}년" if mgr["until"] else "",
                                          f"연봉 {_fmt(mgr['salary'])}" if mgr["salary"] else "") if x)
            lines.append(f"감독 <b>{mgr['name']}</b>" + (f" ({more})" if more else ""))
            ends = [x for x in OM.expiring(conn, self._tid) if not x["next"]] if self._tid in CO.owned_team_ids(conn, with_b=False) else []
            wait = [x["name"] for x in ends if x["choice"] != "renew"]
            if wait:
                lines.append(f"<b style='color:#ff8844'>⏳ 올해로 계약이 끝나는 감독: {', '.join(wait)}</b> — 감독·코치 탭에서 정하세요")
        else:
            lines.append("감독 <b style='color:#ff6644'>공석</b>")
        if sq:
            home = conn.execute("SELECT cn.name FROM teams t JOIN countries cn ON cn.id=t.country_id WHERE t.id=?",
                                (self._tid,)).fetchone()
            ages = [p["age"] for p in sq if p["age"]]
            first = [p["ovr"] or 0 for p in sq if p["slot"]]
            foreign = sum(1 for p in sq if home and p["nat"] and p["nat"] != home[0])
            end = [p for p in sq if p["until"] and p["until"] <= year]
            lines.append(f"선수 <b>{len(sq)}명</b> · 평균 {sum(ages) / max(1, len(ages)):.1f}세 · 외국인 {foreign}명"
                         + ("" if hard else f" · 주전 11명 평균 OVR <b>{sum(first) / max(1, len(first)):.1f}</b>"))
            lines.append(f"선수단 몸값 합 <b>{_fmt(sum(p['value'] or 0 for p in sq))}</b> · "
                         f"선수 연봉 합 <b>{_fmt(sum(p['salary'] for p in sq))}</b>(1년)")
            lines.append(f"올해 계약이 끝나는 선수 <b>{len(end)}명</b>"
                         + (": " + ", ".join(f"{p['name']}({p['pos']}" + ("" if hard else f" {p['ovr']}") + ")" for p in end[:8])
                            + (" …" if len(end) > 8 else "") if end else ""))
        bl.addWidget(_section("📋 지금 상태"))
        bl.addWidget(_rich("<br>".join(lines)))
        self._draw_b_teams(bl, conn)
        rows = OR.recent_transfers(self._tid, conn)
        bl.addWidget(_section("🔁 최근 이적 (올해·지난해)"))
        if not rows:
            bl.addWidget(_note("최근 2년 이적 기록이 없습니다"))
            return
        t = _fixed_table(["시점", "구분", "이름", "포지션", "OVR", "상대 구단", "이적료", "방식"], len(rows))
        for i, r in enumerate(rows):
            _cell(t, i, 0, r["when"])
            _cell(t, i, 1, r["dir"], _DIR_COLOR.get(r["dir"], "#bbbbbb"), _CENTER)
            _cell(t, i, 2, r["name"], "#eeeeee")
            _cell(t, i, 3, r["pos"], "#b0b0b0", _CENTER)
            _cell(t, i, 4, "-" if hard else str(r["ovr"] or "-"), None, _CENTER)
            _cell(t, i, 5, r["other"], "#b0b0b0")
            _cell(t, i, 6, ("−" if r["in"] else "+") + _fmt(r["fee"]) if r["fee"] else "-",
                  "#777777" if not r["fee"] else ("#ff7b7b" if r["in"] else "#6fcf8b"), _RIGHT)
            _cell(t, i, 7, r["type"], "#999999")
        bl.addWidget(_stretch(t, 5))

    def _draw_b_teams(self, bl, conn):
        rows = OR.b_team_rows(self._tid, conn)
        if not rows:
            return
        bl.addWidget(_section("🅱 B군 — 구단을 살 때 함께 넘어온 팀"))
        t = _fixed_table(["팀", "리그", "순위", "선수", "구단 가격 속 몫"], len(rows))
        for i, r in enumerate(rows):
            _cell(t, i, 0, r["name"], "#eeeeee")
            _cell(t, i, 1, r["league"], "#b0b0b0")
            _cell(t, i, 2, f"{r['rank']}/{r['total']}" if r["rank"] and r["played"] else
                  (f"-/{r['total']}" if r["total"] else "-"), None, _CENTER)
            _cell(t, i, 3, f"{r['n']}명", None, _CENTER)
            _cell(t, i, 4, _fmt(r["part"]), None, _RIGHT)
        bl.addWidget(_stretch(t, 0))

    # ── 감독·코치 ─────────────────────────────────────────────────────
    def _draw_staff(self, bl):
        from database import get_conn
        conn = get_conn()
        pv = None
        if self._tid in CO.owned_team_ids(conn, with_b=False):      # 매각한 구단 창이 열려 있을 때는 연봉 줄 없이
            pv = OS.payroll_view(conn, self._tid, OS.refresh(conn))
        rows = OR.staff_rows(self._tid, conn)
        coming = OS.arrivals(conn)               # 다음 해 부임이 정해진 유스 감독 — 그 자리는 교체 버튼 대신 이름
        for r in rows:
            o = coming.get((r["team_id"], r.get("seat")))
            if o:
                r["next"] = OM._name(conn, o["manager_id"])
        if pv:
            debt = (f"<br><b style='color:#ff4444'>미지급 {_fmt(pv['debt'])}</b> — 재산이 생기면 먼저 빠지고, 구단을 팔면 매각 대금에서 뺍니다"
                    if pv["debt"] else "")
            bl.addWidget(_rich(
                f"💰 {pv['year']}년 감독·코치 연봉 {'' if pv['settled'] else '예상 '}<b style='color:#ff7b7b'>{_fmt(pv['total'])}</b> · 시즌 결산"
                "(재정 탭)에 합쳐 한 번만 나갑니다" + (f" · 다음 시즌 예상 <b>{_fmt(pv['next'])}</b>" if pv["settled"] else "") + debt
                if pv["merged"] else
                (f"💰 {pv['year']}년 감독·코치 연봉 <b style='color:#ff7b7b'>{_fmt(pv['total'])}</b>을 냈습니다 · 다음 시즌 예상 "
                 f"<b>{_fmt(pv['next'])}</b>" if pv["settled"] and pv["total"] else
                 f"💰 {pv['year'] + 1}년 감독·코치 연봉 예상 <b>{_fmt(pv['next'])}</b> · {pv['year'] + 1}년 시즌 결산(재정 탭)에 "
                 "합쳐 나갑니다" if pv["settled"] else
                 f"💰 {pv['year']}년 감독·코치 연봉 예상 <b style='color:#ff7b7b'>{_fmt(pv['total'])}</b> · 리그가 끝나면 내 재산에서 한 번 "
                 "나갑니다" + (f" ({pv['from_week']}주차부터 계산)" if pv["from_week"] > 1 else ""))
                + debt))
        if pv:
            self._draw_conditions(bl, conn)
            self._draw_expiring(bl, conn)
        first = rows[0]["team"] if rows else ""
        own = [r for r in rows if r["team"] == first]
        b = [r for r in rows if r["job"] in ("감독", "수석코치") and r["team"] != first]
        y = [r for r in rows if r not in own and r not in b]
        for title, part in (("🏟 1군", own), ("🅱 B군", b), ("🌱 유스", y)):
            if part:
                bl.addWidget(_section(title))
                bl.addWidget(_staff_table(part, self._on_change_manager if pv else None, _hard()))
        bl.addWidget(_note("※ 감독과 유스 감독은 언제든 바꿀 수 있습니다. 위약금 = 남은 계약 기간 × 연봉(내 재산에서). 감독은 시즌 중에는 바로, "
                           "시즌이 끝난 뒤에는 다음 시즌부터 부임합니다. 수석코치는 감독과 함께 떠나며, 남기를 원하면 교체할 때 남길 수 있습니다."))

    def _draw_conditions(self, bl, conn):
        """[2026-12-26 신민용 확정] 걸려 있는 계약 조건과 올해 판정 — 미달이면 45~52주에 위약금 없이 해지하는 버튼. 규칙은 owner_conditions."""
        rows = CD.overview(conn, self._tid)
        if not rows:
            return
        bl.addWidget(_section("📜 감독 계약 조건"))
        for x in rows:
            box = QFrame()
            box.setObjectName("card")
            h = QHBoxLayout(box)
            h.setContentsMargins(10, 6, 10, 6)
            r = x["result"]
            if r and r["league_ok"] is None and r["cup_ok"] is None:
                st = f"<span style='color:#999'>올해는 판정하지 않았습니다 ({r['detail']})</span>"
            elif r and r["met"]:
                st = f"<span style='color:#6fcf8b'>올해 달성 ({r['detail']})</span>"
            elif r:
                st = (f"<b style='color:#ff8844'>올해 미달</b> <span style='color:#bbb'>({r['detail']})</span>"
                      + ("<br>52주까지 위약금 없이 해지할 수 있습니다. 그대로 두면 계약이 이어집니다." if x["right"] else ""))
            elif x["judged"]:
                st = "<span style='color:#999'>45주에 판정합니다</span>"
            else:
                st = "<span style='color:#999'>올해는 판정하지 않습니다(" + (f"{x['first']}시즌부터" if x["first"] > self._year(conn) else "계약 마지막 해") + ")</span>"
            nx = CD.next_text(conn, x["team_id"], self._year(conn))
            if nx:
                st += f"<br><span style='color:#6fcf8b'>다음 감독의 계약 조건: {nx}</span>"
            h.addWidget(_rich(f"<b>{x['team']}</b> 감독 <b>{x['name']}</b> · 계약 ~{x['until']}년 · <b>{x['text']}</b><br>{st}"), 1)
            if x["right"]:
                b = QPushButton("위약금 없이 해지")
                b.setAutoDefault(False)
                b.clicked.connect(lambda _=False, y=x: self._open_hire(ManagerChangeDialog(self, y["team_id"], y["team"])))
                h.addWidget(b)
            bl.addWidget(box)

    @staticmethod
    def _year(conn):
        return OM._now(conn)[0]

    def _draw_expiring(self, bl, conn):
        """[2026-12-26 신민용 확정] 올해로 계약이 끝나는 감독 — 재계약 / 이번 시즌까지만 / 다음 감독 선임. 규칙은 owner_manager."""
        rows, n = OM.expiring(conn, self._tid), CO.OWNER_AUTO_RENEW_YEARS
        if not rows:
            return
        bl.addWidget(_section("⏳ 올해로 계약이 끝나는 감독"))
        for x in rows:
            box = QFrame()
            box.setObjectName("card")
            h = QHBoxLayout(box)
            h.setContentsMargins(10, 6, 10, 6)
            who = f"<b>{x['team']}</b> 감독 <b>{x['name']}</b> · "
            btns = []
            nx = CD.next_text(conn, x["team_id"], self._year(conn))
            nx = f"<br><span style='color:#bbb'>계약 조건: {nx}</span>" if nx else ""
            if x["next"]:
                text = "<span style='color:#6fcf8b'>다음 감독이 정해졌습니다 — 이번 시즌을 마치고 떠납니다</span>" + nx
            elif x["choice"] == "renew":
                text = f"<span style='color:#6fcf8b'>시즌이 끝나면 {n}년 재계약합니다</span>" + nx
                btns = [("이번 시즌까지만으로 변경", "leave")]
            elif x["choice"] == "leave":
                text = ("<span style='color:#ffdd44'>이번 시즌까지만 — 위약금 없이 떠납니다</span><br><span style='color:#999'>다음 감독을 정하지 않으면 "
                        "감독 시장이 새 감독을 뽑습니다</span>")
                btns = [("다음 감독 선임", "next"), ("재계약으로 변경", "renew")]
            else:
                text = f"<span style='color:#ff8844'>아직 정하지 않았습니다</span><br><span style='color:#999'>그대로 두면 시즌이 끝날 때 {n}년 자동 재계약됩니다</span>"
                btns = [(f"재계약 ({n}년)", "renew")] + ([("조건 걸고 재계약", "cond")] if CD.on() else []) + [("이번 시즌까지만", "leave")]
            h.addWidget(_rich(who + text), 1)
            for name, act in btns:
                b = QPushButton(name)
                b.setAutoDefault(False)
                b.clicked.connect(lambda _=False, a=act, r=x: self._on_expiring(r, a))
                h.addWidget(b)
            bl.addWidget(box)

    def _on_expiring(self, x, act):
        if act == "next":
            self._open_hire(ManagerChangeDialog(self, x["team_id"], x["team"], at_end=True))
            return
        if act == "cond":
            if RenewCondDialog(self, x["team_id"], x["team"], x["name"]).exec() == QDialog.DialogCode.Accepted.value:
                self.changed.emit()
            return
        r = OM.set_plan(x["team_id"], act)
        if not r["ok"]:
            QMessageBox.information(self, "감독 계약", r["reason"])
            self.refresh()
            return
        self.changed.emit()             # 이 창·내 구단 창·메인 상자의 알림을 한 번에 다시 읽는다

    def _on_change_manager(self, row):
        self._open_hire(YouthChangeDialog(self, row["team_id"], row["seat"], f"{row['team']} {row['job']}") if row.get("seat") else
                        ManagerChangeDialog(self, row["team_id"], row["team"]))

    def _open_hire(self, dlg):
        self._close_hire()
        self._hire = dlg
        dlg.open_record.connect(self.open_record)
        dlg.finished.connect(lambda code, d=dlg: self._on_hire_done(d, code))
        dlg.show()

    def _close_hire(self):
        old = getattr(self, "_hire", None)
        if old is not None:
            old.close()

    def _on_hire_done(self, dlg, code):
        if getattr(self, "_hire", None) is dlg:
            self._hire = None
        dlg.deleteLater()
        if code == QDialog.DialogCode.Accepted.value:
            self.changed.emit()     # [2026-12-25] 화면 갱신은 받는 쪽(내 구단 창 → 이 창)이 한 번만 한다

    # ── 선수단(보기 전용) ─────────────────────────────────────────────
    def _build_squad(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        top = QHBoxLayout()
        self.team_combo = QComboBox()
        self.team_combo.setMinimumWidth(260)
        self.team_combo.currentIndexChanged.connect(lambda *_a: self._draw_squad())
        top.addWidget(self.team_combo)
        self.squad_sum = QLabel("")
        self.squad_sum.setObjectName("sub")
        top.addWidget(self.squad_sum)
        top.addStretch(1)
        lay.addLayout(top)
        self.squad_tbl = _table(["자리", "이름", "국적", "나이", "포지션", "OVR", "역할", "연봉", "몸값", "계약", "비고"])
        # 칸 폭 고정 — 내용에 맞춰 폭을 재면(ResizeToContents) 칸을 채울 때마다 다시 재서 한 번에 0.25~0.6초 걸렸다
        hh = self.squad_tbl.horizontalHeader()
        hh.setStretchLastSection(False)
        for i, cw in ((0, 50), (2, 100), (3, 44), (4, 56), (5, 48), (6, 70), (7, 105), (8, 105), (9, 72), (10, 190)):
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.Fixed)
            self.squad_tbl.setColumnWidth(i, cw)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.squad_tbl, 1)
        lay.addWidget(_note("※ 보기 전용 — 선수 영입·판매는 감독이 합니다."))
        return w

    def _fill_team_combo(self, conn):
        cb = self.team_combo
        cb.blockSignals(True)
        cb.clear()
        teams = OR.club_teams(self._tid, conn)
        for t in teams:
            if t["kind"] == "youth":            # [2026-12-22] 유스는 저장된 팀이 하나 — 나이로 U-21·U-18·U-15를 나눠 보여 준다
                for name, lo, hi in OR.youth_stages(self._tid, conn):
                    cb.addItem(f"[유스] {teams[0]['name']} {name}", (t["id"], (lo, hi)))
                continue
            tag = {"first": "1군", "b": "B군"}[t["kind"]]
            cb.addItem(f"[{tag}] {t['name']}" + (f" · {t['league']}" if t["league"] != "-" else ""), (t["id"], None))
        cb.setCurrentIndex(0)
        cb.blockSignals(False)

    def _draw_squad(self):
        from database import get_conn
        tid, ages = self.team_combo.currentData() or (None, None)
        rows = []
        if tid is not None:
            try:
                rows = OR.live_squad(tid, get_conn(), ages)
            except Exception as e:
                import traceback
                traceback.print_exc()
                print(f"[구단주] 선수단 읽기 오류({tid}): {e}")
        val = [p["value"] for p in rows if p["value"] is not None]
        self.squad_sum.setText(f"{len(rows)}명 · 연봉 합 {_fmt(sum(p['salary'] for p in rows))}"
                               + (f" · 몸값 합 {_fmt(sum(val))}" if val else ""))
        hard = _hard()
        if hard:                    # 후보 줄은 원래 OVR 순 — 실력이 드러나므로 포지션·이름 순으로
            rows.sort(key=lambda p: (p["slot"] is None, 0 if p["slot"] else OR._pos_key(p["pos"]), "" if p["slot"] else p["name"]))
        t = self.squad_tbl
        t.setUpdatesEnabled(False)
        for col in (0, 6, 8):               # 유스는 경기를 뛰지 않는다 — 자리·역할·몸값 칸을 감춘다
            t.setColumnHidden(col, bool(ages))
        t.setRowCount(len(rows))
        for i, p in enumerate(rows):
            _cell(t, i, 0, p["slot"] or "후보", "#4da6ff" if p["slot"] else "#777777", _CENTER)
            _cell(t, i, 1, p["name"], "#eeeeee")
            _cell(t, i, 2, p["nat"], "#b0b0b0")
            _cell(t, i, 3, str(p["age"] or "-"), None, _CENTER)
            _cell(t, i, 4, p["pos"], None, _CENTER)
            _cell(t, i, 5, "-" if hard else str(p["ovr"] or "-"), None, _CENTER)
            _cell(t, i, 6, p["role"], "#b0b0b0", _CENTER)
            _cell(t, i, 7, _fmt(p["salary"]) if p["salary"] else "-", None, _RIGHT)
            _cell(t, i, 8, _fmt(p["value"]) if p["value"] else "-", None, _RIGHT)
            _cell(t, i, 9, f"~{p['until']}년" if p["until"] else "-", None, _CENTER)
            _cell(t, i, 10, f"임대 (원소속 {p['loan_from']})" if p["loan_from"] else "", "#999999")
        t.setUpdatesEnabled(True)

    # ── 재정(명세서 — 내 구단 창에서 옮겨 옴) ─────────────────────────
    def _build_money(self):
        fw = QWidget()
        fl = QVBoxLayout(fw)
        fl.setContentsMargins(8, 8, 8, 8)
        self.price_lbl = _rich()
        fl.addWidget(self.price_lbl)
        fund = QHBoxLayout()
        self.fund_lbl = _rich()
        self.fund_btn = QPushButton("💼 이적 투자")
        self.fund_btn.clicked.connect(self._on_invest)
        fund.addWidget(self.fund_lbl, 1)
        fund.addWidget(self.fund_btn)
        fl.addLayout(fund)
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
        self.fin_body = _ScrollTab()
        self.fin_body.layout().setContentsMargins(0, 0, 0, 0)
        fl.addWidget(self.fin_body, 1)
        self._fin_mode = None
        return fw

    def _fill_fin_years(self, conn):
        """연도 목록 = 이 구단 리그 기록이 있는 해 + 올해(최근부터). 보던 연도가 있으면 그대로."""
        cur = self.fin_year.currentData()
        years = OR.finance_years(self._tid, conn)
        self.fin_year.blockSignals(True)
        self.fin_year.clear()
        for y in years:
            self.fin_year.addItem(f"{y}년", y)
        i = self.fin_year.findData(cur) if cur is not None else -1
        self.fin_year.setCurrentIndex(max(0, i))
        self.fin_year.blockSignals(False)
        self._fin_mode = None

    def _on_fin_year(self):
        self._draw_finance()

    def _set_fin_mode(self, mode):
        self._fin_mode = mode
        self._draw_finance()

    def _pick_fin_mode(self, conn):
        """볼 수 있는 반기만 켠다. 고른 반기가 이 연도에 없으면 볼 수 있는 가장 최근 반기로."""
        import world_browser as wb
        y = self.fin_year.currentData()
        avail = wb.finance_availability(conn, y) if y is not None else {}
        for m, b in self.fin_btns.items():
            b.setEnabled(bool(avail.get(m)))
            b.setToolTip("" if avail.get(m) else "아직 진행되지 않은 기간입니다")
        if not avail.get(self._fin_mode or ""):
            self._fin_mode = "second" if avail.get("second") else ("first" if avail.get("first") else None)
        for m, b in self.fin_btns.items():
            b.setChecked(m == self._fin_mode)

    def _draw_finance(self):
        """위: 구단 가격 구성·구단 예산 / 아래: 구단 재정 요약(세계 축구 기록실과 같은 표) → 감독·코치 → 선수 거래 세부 →
        선수단(주전 → 후보, 포지션 순)."""
        if self._tid is None:
            return
        from database import get_conn
        conn = get_conn()
        now = OR._state(conn)[0]
        if now and self.fin_year.findData(now) < 0:        # 창을 열어 둔 채 해가 바뀜 — 새 해를 목록 맨 위에
            follow = self.fin_year.currentIndex() == 0      # 올해를 보고 있었으면 새 올해로 따라간다
            self._fill_fin_years(conn)
            if follow:
                self.fin_year.blockSignals(True)
                self.fin_year.setCurrentIndex(0)
                self.fin_year.blockSignals(False)
        self._draw_price(conn)
        self._draw_fund(conn)
        self._pick_fin_mode(conn)
        self.fin_body.fill(self._draw_finance_body)

    def _draw_price(self, conn):
        p = CO.club_price_parts(self._tid, None, conn) or {}
        o = CO.current_ownership(self._tid, conn)
        budget = CO.club_budget(self._tid, conn)
        if o and CF.preparing(self._tid, conn):
            self.price_lbl.setText(f"창설비 {_fmt(o['price_paid'])} ({o['start_year']}년 {o['start_week']}주) · 구단 가격은 선수단이 들어온 "
                                   f"뒤부터 나옵니다<br><span style='color:#999'>{CF.sale_block(self._tid, conn)}</span>")
            return
        txt = (f"구단 가격 <b>{_fmt(p.get('price'))}</b> = 선수단 {_fmt(p.get('squad_part'))} + 브랜드 {_fmt(p.get('brand'))}"
               + (f" + B군 {len(p['b_teams'])}팀 {_fmt(p.get('b_part'))}" if p.get("b_teams") else "")
               + (f"<br>구단 예산 <b>{_fmt(budget)}</b>" if budget else ""))      # 시즌 결산 흑자가 쌓인 돈 — 있을 때만
        if o:
            made = CF._mine(conn, self._tid)
            txt += (" · " if budget else "<br>") + f"{'창설비' if made else '구매가'} {_fmt(o['price_paid'])} ({o['start_year']}년 {o['start_week']}주)"
            if made:
                txt += (f" · 매각가 <b>{_fmt(CF.sale_price(self._tid, CO._clock(conn)[0], conn))}</b>"
                        + (f"<br><span style='color:#999'>{CF.sale_block(self._tid, conn)}</span>" if CF.sale_block(self._tid, conn) else ""))
        self.price_lbl.setText(txt)

    def _draw_fund(self, conn):
        """이적 투자금 한 줄 — 소유한 구단만."""
        own = CO.current_ownership(self._tid, conn) is not None
        self.fund_lbl.setVisible(own)
        self.fund_btn.setVisible(own)
        if not own:
            return
        m = CI.limits(self._tid, conn)
        if m["ok"] and m["room"] < 10:            # 투자는 만원 단위 — 그보다 적게 남았으면 다 채운 것이다
            m = dict(m, ok=False, reason="한도를 다 채움")
        self.fund_lbl.setText(f"이적 투자금 <b>{_fmt(m['balance'])}</b>" + (f" · 지금 {_fmt(m['room'])}까지 더 넣을 수 있음" if m["ok"] else
                              f" <span style='color:#999'>· {m['reason']}</span>"))
        self.fund_btn.setEnabled(m["ok"])

    def _on_invest(self):
        dlg = InvestDialog(self, self._tid, self.name_lbl.text())
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.changed.emit()     # [2026-12-25] 화면 갱신은 받는 쪽(내 구단 창 → 이 창)이 한 번만 한다

    def _draw_signings(self, bl, conn):
        """투자로 산 선수 — 한 번이라도 있으면."""
        rows = CI.players(conn, self._tid)
        if not rows:
            return
        names, hard = OR._player_names(conn, [r[k] for r in rows for k in ("player_id", "out_id")]), _hard()
        bl.addWidget(_section("💼 투자 영입"))
        t = _fixed_table(["연말", "영입", "포지션", "OVR(기존 주전)", "이적료", "내보낸 선수"], len(rows))
        for i, r in enumerate(reversed(rows)):
            _cell(t, i, 0, f"{r['year']}년", "#bbbbbb")
            _cell(t, i, 1, names.get(r["player_id"], "?"), "#7fb2e5")
            _cell(t, i, 2, r["position"], "#bbbbbb", _CENTER)
            _cell(t, i, 3, "-" if hard else f"{r['ovr']} ({r['old_ovr']})", "#6fcf8b", _CENTER)
            _cell(t, i, 4, "-" + _fmt(r["fee"]), "#ff7b7b", _RIGHT)
            _cell(t, i, 5, names.get(r["out_id"], "?"), "#999999")
        bl.addWidget(_stretch(t, 1))

    def _draw_finance_body(self, bl):
        import world_browser as wb
        from ui.world_browser_window import _build_team_finance_summary
        from database import get_conn
        y, mode = self.fin_year.currentData(), self._fin_mode
        if y is not None:
            self._draw_settlement(bl, get_conn(), y)
            self._draw_signings(bl, get_conn())
        if y is None or not mode:
            bl.addWidget(_note("아직 볼 수 있는 명세서 기간이 없습니다(상반기가 끝나면 나옵니다)"))
            return
        conn = get_conn()
        fin = wb.get_team_season_finance(self._tid, y, mode)
        summ = _build_team_finance_summary(fin, mode)
        for st in summ.findChildren(QTableWidget):     # 요약 표는 내용 높이 그대로(안쪽 스크롤 없이)
            st.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            st.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            st.setFixedHeight(st.horizontalHeader().sizeHint().height()
                              + sum(st.rowHeight(r) for r in range(st.rowCount())) + 2 * st.frameWidth() + 2)
        bl.addWidget(summ)
        word = {"first": "상반기", "second": "하반기", "both": "전체"}[mode]
        # [2026-12-22 신민용 요청: "명세서에 감독이랑 코치들도 떠야"] 감독 연봉은 위 '연봉 지출'에 이미 들어 있는 값 그대로
        bl.addWidget(_section(f"🧑‍🏫 감독·코치 ({word})"))
        staff = OR.finance_staff_rows(self._tid, y, fin, conn, mode)
        t = _fixed_table(["직책", "이름", "연봉"], len(staff))
        for i, r in enumerate(staff):
            _cell(t, i, 0, r["job"], "#bbbbbb")
            _cell(t, i, 1, r["name"], "#7fb2e5" if r["name"] != "공석" else "#777777")
            _cell(t, i, 2, "-" + _fmt(r["amount"]) if r["amount"] else "-", "#ff7b7b" if r["amount"] else "#777777", _RIGHT)
        bl.addWidget(_stretch(t, 1))
        bl.addWidget(_note("※ 감독·코치 연봉은 B군까지 합쳐 위 시즌 결산에 한 번만 들어갑니다. 수석코치·유스 감독 연봉은 "
                           "위 구단 재정 요약의 연봉 지출에는 들어가지 않습니다."))
        bl.addWidget(_section(f"💰 선수 거래 세부 ({word})"))
        bl.addWidget(self._detail_table(OR.finance_detail_rows(fin, conn)))
        sal_note = "연봉 = 그 반기 연봉(1년 연봉 ÷ 2)" if mode != "both" else \
            "연봉 = 상반기분 + 하반기분(두 반기 다 있었으면 1년치)"
        bl.addWidget(_section(f"👥 선수단 ({word})  ·  {sal_note}"))
        bl.addWidget(self._fin_squad_table(OR.squad_rows(self._tid, y, mode, conn)))

    def _draw_settlement(self, bl, conn, y):
        """시즌 결산(club_finance) — 결산 전이면 지금 순위 기준 예상."""
        d = FIN.view(conn, self._tid, y) if self._tid in CO.owned_team_ids(conn, with_b=False) else None
        if not d:
            return
        bl.addWidget(_section(f"🏦 {y}시즌 결산" + ("" if d["settled"] else " (예상 — 리그가 끝나면 확정)")))
        bl.addWidget(settlement_table(conn, d))
        bl.addWidget(_note(SETTLEMENT_NOTE))

    def _detail_table(self, rows):
        t = _fixed_table(["항목", "이름", "금액", "건수"], len(rows))
        right = Qt.AlignmentFlag.AlignRight
        for i, r in enumerate(rows):
            _cell(t, i, 0, r["item"], "#bbbbbb")
            _cell(t, i, 1, r["name"], "#666666" if r["name"] == "기록 없음" else "#7fb2e5")
            col = "#999999" if r.get("zero") else ("#ff7b7b" if r["negative"] else "#6fcf8b")
            _cell(t, i, 2, r["amount"], col, right)
            _cell(t, i, 3, r["count"], "#777777", Qt.AlignmentFlag.AlignCenter)
        hh = t.horizontalHeader()
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setStretchLastSection(False)
        return t

    def _fin_squad_table(self, rows):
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
        t = _fixed_table(["이름", "국적", "포지션", "연봉", "이적료(영입 당시)", "몸값"], len(lines))
        right, center = Qt.AlignmentFlag.AlignRight, Qt.AlignmentFlag.AlignCenter
        for i, (kind, r) in enumerate(lines):
            if kind == "sec":
                t.setSpan(i, 0, 1, 6)
                n = sum(1 for k, x in lines if k == "row" and x["section"] == r)
                _cell(t, i, 0, f"{r} ({n}명)", "#4da6ff")
                continue
            _cell(t, i, 0, r["name"] + (f"  ({r['only']}만)" if r.get("only") else ""), "#eeeeee")
            _cell(t, i, 1, r["nat"], "#b0b0b0")
            _cell(t, i, 2, r["pos"], "#b0b0b0", center)
            _cell(t, i, 3, _fmt(r["salary"]) if r["salary"] else "-", "#ff9f7b" if r["salary"] else "#777777",
                       right)
            if r["fee"] is None:
                fee_txt = r["fee_note"] or "-"
            else:
                fee_txt = _fmt(r["fee"]) + (f" ({r['fee_note']})" if r["fee_note"] == "임대" else "")
            _cell(t, i, 4, fee_txt, "#cccccc" if r["fee"] else "#777777", right)
            _cell(t, i, 5, _fmt(r["value"]) if r["value"] else "-", "#cccccc" if r["value"] else "#777777",
                       right)
        hh = t.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setStretchLastSection(False)
        return t