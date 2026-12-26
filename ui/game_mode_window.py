# -*- coding: utf-8 -*-
"""ui/game_mode_window.py — 게임 모드 창. [2026-12-12 신설, 신민용 확정]

메인 화면 "🌍 세계 기록실" 버튼 오른쪽 "🎮 게임 모드" 버튼으로 연다(2026-12-12 옮김 — center_panel._do_game_mode). 로직은 mode/ 폴더(roster·match·competition),
이 파일은 화면만.

흐름(신민용 확정)
  0) [2026-12-18] 맨 앞 "팀 만들기" — 연도가 다른 선수들로 나만의 팀을 만들어 저장한다(ui/game_team_maker.py). 저장한 팀은
     모든 모드의 "+ 팀 추가 → 내 팀"에서 넣는다.
  1) 위쪽에서 모드를 고른다: 1대1 친선전 | 리그 | 컵 | 챔피언스리그 | 월드컵
  2) "+ 팀 추가" → 팀명 또는 국가명과 연도를 입력 → 그 해 기록이 있으면 아래에 뜬다 → 추가하면 오른쪽
     "참가 팀" 목록에 들어간다(전 세계 팀을 미리 펼쳐 보여주지 않아 가볍다).
  3) "대회 시작" → "▶ 1라운드 진행"(모든 팀이 1경기씩) 또는 "⏩ 한번에 결과 보기".
     리그·리그 스테이지는 순위표, 월드컵은 조별 순위표, 토너먼트는 대진표가 진행에 따라 채워진다.
     개인상(MVP·베스트11 등)은 대회가 끝났을 때만 공개, 득점·도움 순위는 진행 중에도 본다.
     경기 결과 목록의 경기를 두 번 누르면 기존 경기 상세 창이 열린다(같은 시드로 다시 돌려 만든다).
  4) 오른쪽 참가 팀 목록 — 탈락 팀 회색, 우승 금색·준우승 은색. 팀 이름을 누르면 그 해 명단(창 하나만 —
     다른 팀을 누르면 그 창이 그 팀으로 바뀐다). 경기 상세도 창 하나만.

[2026-12-12 추가, 신민용 요청]
  · [2026-12-18] "베스트" 줄: 리그·대회 이름 + 연도 → 그 해 베스트 11이 선발인 팀(교체 없음, 감독·수석 = 우승팀).
  · [2026-12-18] 참가 팀 목록 위 "저장한 구성" 줄: 지금 참가 팀·설정을 이름 붙여 저장하고 다시 불러온다(모드마다 따로,
    대회 시작 전에만).
  · "전체" 줄: 리그·대회 이름 + 연도("2001 프리미어리그", "2006 월드컵", 챔스 등)로 그 해 참가팀을 한 번에 넣는다.
  · 다음 라운드 대진은 치르기 전에 보인다(조 추첨·순위표 0경기, 조별리그 끝나면 진출·탈락과 토너먼트 대진).
  · 경기 결과: 왼쪽 라운드 / 오른쪽 팀 선택(그 팀의 1라운드부터 지금까지). 이긴 팀 파랑, 진 팀 빨강.
  · 월드컵 모드는 항상 3·4위전(3위·4위), 챔스는 3·4위전 없이 "4강".
  · 참가 팀·설정·진행 중인 대회는 모드마다 저장된다(mode/store.py) — 창을 닫았다 열어도, 게임을 껐다 켜도 그대로.
  · 카드: 모든 모드 실제 퇴장(1대1 친선전은 단판이라 출전정지 없음). 리그·컵·챔스·월드컵은 그 대회 규칙의 경고 누적·출전정지를 이 대회
    안에서만 센다(mode/competition.py 머리 주석) — "🟨 카드·징계" 탭(누적 경고·출전정지), 명단 "카드" 칸, 경기 결과 비고 "팀 🟥 명수".

게임 DB는 읽기만 한다.
"""
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QIntValidator
from PyQt6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QFrame, QGridLayout,
                             QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                             QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
                             QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

import copy
import weakref

from mode import competition as C
from mode import custom_team as T
from mode import roster as R
from mode import store as S

# [2026-12-12 신민용 요청: "게임 모드를 띄워 둔 채 다른 곳에서 이름을 바꾸면 나갔다 들어와야 바뀐다"]
# 열린 게임 모드 창 목록 — formation_widget.apply_custom_name_live(이름 변경의 공통 끝점)가 apply_name_live를 부른다.
# [2026-12-18] 국적은 apply_nationality_edit_live → apply_nationality_live, 감독·코치 이름·국적은
# world_browser_window의 감독 변경 창 → apply_manager_live.
_LIVE_WINDOWS = weakref.WeakSet()


def apply_name_live(player_id, new_name):
    """이름이 바뀐 선수(원본 id)를 열려 있는 게임 모드 창 전부에 바로 반영 — 참가 팀 명단·검색 결과·
    진행 중/끝난 대회의 선수·기록·개인상까지. DB 조회 없이 들고 있는 dict만 고친다."""
    _apply_live("name", player_id, new_name)


def apply_nationality_live(player_id, new_nationality):
    """[2026-12-18] 국적 변경 — 이름과 같은 방식."""
    _apply_live("nationality", player_id, new_nationality)


def _apply_live(key, player_id, value):
    for w in list(_LIVE_WINDOWS):
        try:
            w._apply_field(key, player_id, value)
        except RuntimeError:
            _LIVE_WINDOWS.discard(w)


def apply_manager_live(manager_id):
    """[2026-12-18] 감독·코치의 이름·국적이 바뀐 직후 — 명단의 감독·코치 줄과 나만의 팀 감독 이름을 다시 읽게 하고,
    선수 출신이면 선수 시절 기록(같은 사람)도 고친다."""
    if not len(_LIVE_WINDOWS):
        return
    from database import get_manager_player_id, get_manager_name_info, get_conn
    pid = get_manager_player_id(manager_id)
    if pid:
        d = get_manager_name_info([manager_id]).get(manager_id) or {}
        conn = get_conn()
        try:
            r = conn.execute("SELECT nationality FROM managers WHERE id=?", (manager_id,)).fetchone()
        finally:
            conn.close()
        if d:
            apply_name_live(pid, d["custom"] or d["fallback"])
        if r:
            apply_nationality_live(pid, r[0] or "")
    for w in list(_LIVE_WINDOWS):
        try:
            w._queue_people_redraw(run=False)
        except RuntimeError:
            _LIVE_WINDOWS.discard(w)

_MODES = (("friendly", "1대1 친선전"), ("league", "리그"), ("cup", "컵 (토너먼트)"),
          ("champions", "챔피언스리그"), ("worldcup", "월드컵"))

_EXTRA_STYLE = """
QPushButton { background:#2a2a2a; color:#ccc; border:1px solid #444; border-radius:4px; padding:6px 12px; }
QPushButton:hover { background:#383838; }
QPushButton:disabled { color:#555; border-color:#333; }
QPushButton#modeBtn { padding:8px 18px; font-size:13px; }
QPushButton#modeBtn:checked { background:#213321; color:#00cc44; border:1px solid #00cc44; font-weight:bold; }
QPushButton#primary { background:#1f3a24; color:#7dff9a; border:1px solid #2f6b3a; font-weight:bold; }
QPushButton#primary:hover { background:#28502f; }
QPushButton#primary:disabled { background:#232823; color:#556655; border-color:#2a3a2a; }
QScrollArea { background:#1e1e1e; border:none; }
QScrollArea > QWidget > QWidget { background:#1e1e1e; }
QFrame#box { background:#222; border:1px solid #333; border-radius:6px; }
QLabel#title { color:#00cc44; font-size:14px; font-weight:bold; }
QLabel#sub { color:#888; font-size:11px; }
QFrame#statusBar { background:#222; border:1px solid #333; border-radius:6px; }
QFrame#statusBar QLabel { background:transparent; border:none; }
QFrame#statusSep { background:#3a3a3a; border:none; }
QProgressBar { background:#252525; border:1px solid #333; border-radius:3px; color:#ccc; text-align:center; }
QProgressBar::chunk { background:#2f6b3a; }
"""

_C_DIRECT = QColor("#7dff9a")
_C_PLAYOFF = QColor("#ffaa00")
_C_OUT = QColor("#ff6666")
_C_GOLD = QColor("#ffd700")
_C_SILVER = QColor("#c0c0c0")
_C_GREY = QColor("#666")
_C_BRONZE = QColor("#cd7f32")
_C_WIN = QColor("#4da6ff")     # [2026-12-12] 경기 결과 — 이긴 팀 파랑
_C_LOSE = QColor("#ff6666")    #                       진 팀 빨강
_C_STAFF = QColor("#8fc1ff")   # [2026-12-13] 명단 창 감독·코치 줄

# [2026-12-13 신민용 요청] 명단 창 칸 — 대회 전: 구분 | 자리 | 선수 | 포지션(당시) | OVR | 나이 | 국적,
# 대회 중(이 팀이 대회에 있을 때): 뒤에 선발·교체·골·도움·선방·카드 칸을 더 보인다(라운드마다 갱신).
# [2026-12-14 신민용 요청] "선발 | 교체" → "경기 | 선발"(출전 수 | 그중 선발), "선방" → "선방률"(우리팀 기록과 같은
# 표기: 선방 ÷ (선방 + 실점) — "75% (6/8)"). [2026-12-18 신민용 요청] 선발과 골 사이 "평점" = 이 대회 평균 평점(0.1 단위).
# [2026-12-18 신민용 요청] 자책골·차단·파울·카드(대회 전체 옐로·레드 합계) 추가, 예전 "카드"(지금 징계 상태)는 "징계"로.
# [2026-12-18 신민용 요청] "당시 팀" — 베스트 11·나만의 팀(선수마다 팀이 다른 팀)에서만 보인다.
_ROSTER_HEADS = ["구분", "자리", "선수", "포지션(당시)", "OVR", "나이", "국적", "당시 팀", "경기", "선발", "평점", "골", "도움",
                 "자책골", "차단", "파울", "카드", "징계", "선방률"]
_ROSTER_SUSP_COL = _ROSTER_HEADS.index("징계")
_ROSTER_TEAM_COL = _ROSTER_HEADS.index("당시 팀")
_ROSTER_OVR_COL = _ROSTER_HEADS.index("OVR")
_ROSTER_BASE_COLS = 8
# [2026-12-18 신민용 요청] 후보 정렬 — GK → 수비(LB·RB·CB) → 미드(측면 LM·RM → CDM·CM·CAM) → 공격(LW·RW·CF·ST), 같은 자리는 OVR 순
_BENCH_ORDER = {p: i for i, p in enumerate(("GK", "LB", "LWB", "RB", "RWB", "CB", "LM", "RM", "CDM", "CM", "CAM",
                                            "LW", "RW", "CF", "ST"))}


def _next_ban_at(rule, acc):
    """[2026-12-18] 다음 출전정지가 걸리는 누적 장수(없으면 None) — card_rules.suspends_at과 같은 규칙."""
    first, step = int(rule.get("first") or 0), int(rule.get("step") or 0)
    if not first:
        return None
    if acc < first:
        return first
    if not step:
        return None
    return first + ((acc - first) // step + 1) * step


def _item(text, align=Qt.AlignmentFlag.AlignCenter, color=None, data=None):
    it = QTableWidgetItem(str(text))
    it.setTextAlignment(align)
    if color is not None:
        it.setForeground(color)
    if data is not None:
        it.setData(Qt.ItemDataRole.UserRole, data)
    return it


def _table(headers, stretch_col=None):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.verticalHeader().setVisible(False)
    hh = t.horizontalHeader()
    hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    if stretch_col is not None:
        hh.setSectionResizeMode(stretch_col, QHeaderView.ResizeMode.Stretch)
    return t


def _min_key(m):
    """표시 분("45+2", "90+3", "105") → 정렬 키."""
    parts = str(m).split("+")
    try:
        return float(parts[0]) + (float(parts[1]) / 100.0 if len(parts) > 1 else 0.0)
    except ValueError:
        return 0.0


def _fit_height(t, min_rows=1):
    """표 높이 = 머리글 + 실제 행 높이 합(스크롤 없이 다 보이게)."""
    t.resizeRowsToContents()
    t.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    h = t.horizontalHeader().sizeHint().height() + 2 * t.frameWidth() + 10
    h += sum(t.rowHeight(i) for i in range(t.rowCount())) or t.verticalHeader().defaultSectionSize() * min_rows
    t.setFixedHeight(h)


from ui.my_team_window import block_text, card_text   # [2026-12-18] 메인 우리팀 창과 같은 표시
from ui.form_cells import FORM_HEAD, FORM_TIP, form_label, setup_form_column   # [2026-12-18] 순위표 최근 5경기


_BLOCK_COL = "__block__"     # [2026-12-18] 개인상 표의 "차단" 칸 표시(block_item)


def block_item(st):
    txt, tip = block_text(st)
    it = _item(txt)
    if tip:
        it.setToolTip(tip)
    return it


def _fill(t, rows):
    """rows: [[QTableWidgetItem 또는 문자열, ...]]
    [2026-12-25 신민용 리포트: "게임 모드에서 이름 변경할 때 렉"] 채우는 동안 칸 너비 자동 맞춤을 꺼 둔다 — 켜 두면 칸 하나를 넣을
    때마다 표 전체 너비를 다시 재서, 26명 명단 한 번 그리는 데 0.6초가 걸렸다(이름 한 번 바꾸면 2~3번 그린다). 다 채운 뒤 한 번만 잰다."""
    hh = t.horizontalHeader()
    modes = [hh.sectionResizeMode(c) for c in range(t.columnCount())]
    t.setUpdatesEnabled(False)
    hh.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
    try:
        t.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, v in enumerate(r):
                t.setItem(i, j, v if isinstance(v, QTableWidgetItem) else _item(v))
    finally:
        for c, m in enumerate(modes):
            hh.setSectionResizeMode(c, m)
        t.setUpdatesEnabled(True)


class _HWheelScroll(QScrollArea):
    """[2026-12-19 신민용 리포트: "예선처럼 쳤을 때 아래 고르기 버튼이 많아 창이 커진다"] 가로로만 넘기는 줄 — 내용이
    넓어도 창 폭을 늘리지 않고(가로 크기 정책 Ignored), 마우스 휠(위·아래)로 좌우 이동한다."""

    def wheelEvent(self, e):
        bar = self.horizontalScrollBar()
        if bar.maximum() > 0:
            d = e.angleDelta().y() or e.angleDelta().x()
            bar.setValue(bar.value() - d)
            e.accept()
            return
        super().wheelEvent(e)


class GameModeWindow(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("🎮 게임 모드")
        try:
            from ui.world_browser_window import STYLE as _WB
        except Exception:
            _WB = ""
        self.setStyleSheet(_WB + _EXTRA_STYLE)
        self.resize(1280, 800)
        self.mode = "league"
        # [2026-12-12 신민용 요청: "모드마다 참가 팀이 따로 표시돼야 한다 — 월드컵에 넣어 둔 팀이 1대1로 넘기면
        # 줄어들어서 다시 넣어야 한다"] 참가 팀·진행 중인 대회·설정값을 모드마다 따로 보관한다. self.entries /
        # self.comp는 지금 모드 것을 가리킨다(같은 리스트 객체라 추가·삭제가 그 모드 보관분에 그대로 반영).
        self._entries_by_mode = {k: [] for k, _l in _MODES}
        self._comp_by_mode = {k: None for k, _l in _MODES}
        self._opt_state = {}       # 모드 → {설정 키: 고른 칸 번호/체크}
        self.entries = self._entries_by_mode["league"]   # 참가 팀(roster entry)
        self.comp = None
        self._running_all = False
        self._results = []         # 검색 결과 후보
        self._detail_win = None    # [2026-12-12] 경기 상세 창 — 하나만
        self._roster_dlg = None    # [2026-12-12] 명단 창 — 하나만 {"dlg", "tbl", "info", "note", "entry"}
        self._comp_saved = {}      # [2026-12-12] 저장 파일에서 읽었지만 아직 되살리지 않은 대회 {모드: 저장값}
        self._loading = False      # 저장 상태 불러오는 중(저장 금지)
        self._world_no = S.world_no        # 이 창이 열린 세계 — 새 게임이 시작되면 더는 저장하지 않는다
        self._presets = S.load_presets()   # [2026-12-18] 이름 붙여 저장한 팀 구성 {모드: [...]}
        self._teams = S.load_teams()       # [2026-12-18] 나만의 팀 목록(모든 모드 공용, 팀 만들기 화면과 같은 리스트 객체)
        try:
            R.refresh_people(self._teams)
        except Exception as e:
            print(f"[게임 모드] 이름 다시 맞추기 실패(건너뜀): {e}", flush=True)
        _LIVE_WINDOWS.add(self)

        root = QVBoxLayout(self)
        # ── 모드 선택 ──
        mrow = QHBoxLayout()
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_btns = {}
        self.maker_btn = QPushButton("🛠 팀 만들기")
        self.maker_btn.setObjectName("modeBtn")
        self.maker_btn.setCheckable(True)
        self.maker_btn.clicked.connect(self._on_maker)
        self._mode_group.addButton(self.maker_btn)
        mrow.addWidget(self.maker_btn)
        for key, label in _MODES:
            b = QPushButton(label)
            b.setObjectName("modeBtn")
            b.setCheckable(True)
            b.clicked.connect(lambda _c=False, k=key: self._on_mode(k))
            self._mode_group.addButton(b)
            self._mode_btns[key] = b
            mrow.addWidget(b)
        mrow.addStretch(1)
        root.addLayout(mrow)

        body = QHBoxLayout()
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_setup_page())
        self.stack.addWidget(self._build_run_page())
        from ui.game_team_maker import TeamMaker
        self.maker = TeamMaker(self._teams, self._world_no)
        self.maker.teams_changed.connect(self._fill_mine_combo)
        self.stack.addWidget(self.maker)
        body.addWidget(self.stack, 1)
        self.team_panel = self._build_team_panel()
        body.addWidget(self.team_panel)
        root.addLayout(body, 1)

        close = QPushButton("닫기")
        close.setObjectName("closeBtn")
        close.clicked.connect(self.close)
        root.addWidget(close)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
            b.setDefault(False)
        self._opt = None
        start_mode = self._load_saved()
        self._mode_btns[start_mode].setChecked(True)
        self._on_mode(start_mode)

    # ═══════════════════════════ 설정 화면 ═══════════════════════════
    def _build_setup_page(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 8, 0)
        self.setup_title = QLabel("")
        self.setup_title.setObjectName("title")
        lay.addWidget(self.setup_title)
        self.setup_rule = QLabel("")
        self.setup_rule.setObjectName("sub")
        self.setup_rule.setWordWrap(True)
        lay.addWidget(self.setup_rule)

        # 모드별 설정
        self.opt_box = QFrame()
        self.opt_box.setObjectName("box")
        self.opt_lay = QGridLayout(self.opt_box)
        self.opt_lay.setContentsMargins(10, 8, 10, 8)
        lay.addWidget(self.opt_box)

        # + 팀 추가
        add_row = QHBoxLayout()
        self.add_btn = QPushButton("+ 팀 추가")
        self.add_btn.setObjectName("primary")
        self.add_btn.setCheckable(True)
        self.add_btn.toggled.connect(lambda on: self.add_frame.setVisible(on))
        add_row.addWidget(self.add_btn)
        add_row.addStretch(1)
        lay.addLayout(add_row)

        self.add_frame = QFrame()
        self.add_frame.setObjectName("box")
        af = QVBoxLayout(self.add_frame)
        af.setContentsMargins(10, 8, 10, 8)
        srow = QHBoxLayout()
        # [2026-12-12 신민용 요청] 두 입력 줄 맨 앞에 "단일"(팀 하나) / "전체"(리그·대회 참가팀 전부) 표시
        srow.addWidget(self._row_tag("단일"))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("팀명 또는 국가명 (예: 아스널, 수원 삼성 블루윙즈, 브라질)")
        self.year_edit = QLineEdit()
        self.year_edit.setPlaceholderText("연도")
        self.year_edit.setValidator(QIntValidator(1900, 2999, self))
        self.year_edit.setFixedWidth(80)
        go = QPushButton("🔎 찾기")
        go.clicked.connect(self._on_search)
        self.name_edit.returnPressed.connect(self._on_search)
        self.year_edit.returnPressed.connect(self._on_search)
        srow.addWidget(self.name_edit, 1)
        srow.addWidget(self.year_edit)
        srow.addWidget(go)
        af.addLayout(srow)
        # [2026-12-18 신설, 신민용 요청: "단일·전체 사이에 '베스트' — K리그 2011이면 그 해 베스트 11이 스쿼드인 팀"]
        trow = QHBoxLayout()
        trow.addWidget(self._row_tag("베스트"))
        self.best_edit = QLineEdit()
        self.best_edit.setPlaceholderText("리그·대회명 → 그 해 베스트 11 팀 (예: K리그1, 월드컵, UEFA 챔피언스리그)")
        self.best_edit.setToolTip("그 해 베스트 11이 선발인 팀을 만들어 넣습니다\n"
                                  "감독·수석코치 = 그 리그·대회 우승팀 · 교체 선수 없음(경고 누적·출전정지도 없음)")
        self.best_year = QLineEdit()
        self.best_year.setPlaceholderText("연도")
        self.best_year.setValidator(QIntValidator(1900, 2999, self))
        self.best_year.setFixedWidth(80)
        tgo = QPushButton("⭐ 베스트 찾기")
        tgo.clicked.connect(self._on_best)
        self.best_edit.returnPressed.connect(self._on_best)
        self.best_year.returnPressed.connect(self._on_best)
        trow.addWidget(self.best_edit, 1)
        trow.addWidget(self.best_year)
        trow.addWidget(tgo)
        af.addLayout(trow)
        # [2026-12-12 신설, 신민용 요청: "2001 프리미어리그처럼 리그나 월드컵 등 국제대회를 넣으면 그때 있던 라인업이
        # 자동으로 들어가게 — 하나하나 입력하는 칸 아래에"] 그 해 그 리그·대회 참가팀을 한 번에 참가 팀에 넣는다.
        brow = QHBoxLayout()
        brow.addWidget(self._row_tag("전체"))
        self.bulk_edit = QLineEdit()
        self.bulk_edit.setPlaceholderText("리그·대회명 (예: 프리미어리그, 월드컵, 유로, UEFA 챔피언스리그)")
        self.bulk_year = QLineEdit()
        self.bulk_year.setPlaceholderText("연도")
        self.bulk_year.setValidator(QIntValidator(1900, 2999, self))
        self.bulk_year.setFixedWidth(80)
        bgo = QPushButton("🔎 전체 찾기")
        bgo.clicked.connect(self._on_bulk)
        self.bulk_edit.returnPressed.connect(self._on_bulk)
        self.bulk_year.returnPressed.connect(self._on_bulk)
        brow.addWidget(self.bulk_edit, 1)
        brow.addWidget(self.bulk_year)
        brow.addWidget(bgo)
        af.addLayout(brow)
        # [2026-12-18 신설, 신민용 요청: "팀 만들기에서 저장한 팀을 나중에 팀 넣기에서"] 나만의 팀(사본이 들어간다)
        crow = QHBoxLayout()
        crow.addWidget(self._row_tag("내 팀"))
        self.mine_cb = QComboBox()
        cgo = QPushButton("🛠 내 팀 추가")
        cgo.clicked.connect(self._on_mine)
        self.mine_btn = cgo
        crow.addWidget(self.mine_cb, 1)
        crow.addWidget(cgo)
        af.addLayout(crow)
        self._fill_mine_combo()
        self.search_hint = QLabel("이름을 정확히 입력하고 연도를 넣어 찾기 — 연도를 비우면 있는 연도를 알려 줍니다")
        self.search_hint.setObjectName("sub")
        self.search_hint.setWordWrap(True)
        af.addWidget(self.search_hint)
        # [2026-12-19] 고르기 버튼 줄은 가로 스크롤 상자 안에 — 버튼이 많아도 창 크기는 그대로, 휠로 좌우 이동
        self.suggest_box = _HWheelScroll()
        self.suggest_box.setWidgetResizable(True)
        self.suggest_box.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.suggest_box.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.suggest_box.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        _sg_w = QWidget()
        self.suggest_row = QHBoxLayout(_sg_w)
        self.suggest_row.setContentsMargins(0, 0, 0, 0)
        self.suggest_box.setWidget(_sg_w)
        self.suggest_box.setFixedHeight(QPushButton("가").sizeHint().height() + 18)
        self.suggest_box.setVisible(False)
        af.addWidget(self.suggest_box)
        # [2026-12-12 신민용 요청: "아래 뜨는 UI가 눈이 아프다 — 그리드로, 연도 | 팀명 | 국가 | 포지션 | 선발 | 추가 유무"]
        # 포지션 칸 = 그 선수단의 포메이션. 팀명 뒤 괄호 = 구분(상반기·현재 시즌 / 국가대표는 대회명).
        # "+ 추가" 칸을 누르거나 줄을 두 번 누르면 추가된다.
        # [2026-12-19 신민용 요청] 전체 찾기 결과엔 "- 제거" 칸 — 찾은 목록에서 빼 '찾은 팀 모두 추가'에서 제외(참가 팀과 무관)
        self.result_tbl = _table(["연도", "팀명", "국가", "포메이션", "선발 OVR", "추가", "제거"], stretch_col=1)
        self.result_tbl.setColumnHidden(6, True)
        self._bulk_mode = False
        self.result_tbl.setMinimumHeight(140)
        self.result_tbl.setShowGrid(True)
        self.result_tbl.cellClicked.connect(self._on_result_cell)
        self.result_tbl.cellDoubleClicked.connect(lambda r, _c: self._add_result(r))
        af.addWidget(self.result_tbl)
        # [2026-12-18 신민용 요청: "베스트·전체도 엔터 누르면 바로 들어가지 말고 아래에 한 번 뜨게"] 전체 찾기 결과를 한 번에 넣는 버튼
        self.bulk_add_btn = QPushButton("➕ 찾은 팀 모두 추가")
        self.bulk_add_btn.setAutoDefault(False)
        self.bulk_add_btn.clicked.connect(self._on_bulk_add_all)
        self.bulk_add_btn.setVisible(False)
        # [2026-12-19 신민용 요청] 전체 찾기일 때 왼쪽 아래에 찾은 팀 수(- 제거하면 줄어든다)
        self.bulk_count_lbl = QLabel("")
        self.bulk_count_lbl.setObjectName("sub")
        self.bulk_count_lbl.setVisible(False)
        brow = QHBoxLayout()
        brow.addWidget(self.bulk_count_lbl)
        brow.addStretch(1)
        brow.addWidget(self.bulk_add_btn)
        af.addLayout(brow)
        self.add_frame.setVisible(False)
        lay.addWidget(self.add_frame)
        lay.addStretch(1)

        srow2 = QHBoxLayout()
        self.setup_msg = QLabel("")
        self.setup_msg.setObjectName("sub")
        srow2.addWidget(self.setup_msg, 1)
        self.start_btn = QPushButton("대회 시작 ▶")
        self.start_btn.setObjectName("primary")
        self.start_btn.clicked.connect(self._on_start)
        srow2.addWidget(self.start_btn)
        lay.addLayout(srow2)
        return w

    @staticmethod
    def _row_tag(text):
        lb = QLabel(text)
        lb.setFixedWidth(46)
        lb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lb.setStyleSheet("color:#7dff9a;background:#1f3a24;border:1px solid #2f6b3a;border-radius:3px;"
                         "font-weight:bold;padding:3px 0;")
        return lb

    def _on_maker(self):
        """[2026-12-18] 팀 만들기 화면 — 지금 모드의 참가 팀·대회는 그대로 두고 화면만 바꾼다."""
        if self._running_all:
            self._mode_btns[self.mode].setChecked(True)
            return
        self._save_state()
        self.maker_btn.setChecked(True)
        self.team_panel.setVisible(False)
        self.stack.setCurrentWidget(self.maker)

    def _on_mode(self, key):
        """모드 전환 — 그 모드의 참가 팀·진행 중인 대회·설정을 그대로 다시 보여 준다(다른 모드 것은 건드리지 않음)."""
        if self._running_all:
            self._mode_btns[self.mode].setChecked(True)
            return
        if getattr(self, "_opt", None) is not None and self.mode in self._comp_by_mode:
            self._save_opt_state()
            self._comp_by_mode[self.mode] = self.comp
        self.mode = key
        self._mode_btns[key].setChecked(True)
        self.team_panel.setVisible(True)
        self.entries = self._entries_by_mode[key]
        self.comp = self._comp_by_mode[key]
        self._rebuild_options()
        self._restore_opt_state()
        self._refresh_setup()
        if self.comp is None and key in self._comp_saved:
            self._fill_results()
            self._restore_comp(key)       # 저장된 진행 중 대회 — 같은 시드로 되살린다
            return
        if self.comp is not None:
            self.stack.setCurrentIndex(1)
            self._refresh_run()
        else:
            self.stack.setCurrentIndex(0)
            self._refresh_team_panel()
        self._fill_results()
        self._save_state()

    def _save_opt_state(self):
        st = {}
        for k, w in (self._opt or {}).items():
            try:
                st[k] = w.isChecked() if isinstance(w, QCheckBox) else w.currentIndex()
            except RuntimeError:
                pass
        self._opt_state[self.mode] = st

    def _restore_opt_state(self):
        st = self._opt_state.get(self.mode) or {}
        for k, v in st.items():
            w = self._opt.get(k)
            if w is None:
                continue
            if isinstance(w, QCheckBox):
                w.setChecked(bool(v))
            elif isinstance(v, int) and 0 <= v < w.count():
                w.setCurrentIndex(v)

    def _rebuild_options(self):
        while self.opt_lay.count():
            it = self.opt_lay.takeAt(0)
            wd = it.widget()
            if wd is not None:
                wd.setParent(None)
                wd.deleteLater()
        self._opt = {}
        self._opt_labels = {}
        k = self.mode

        def combo(row, label, items, key):
            lb = QLabel(label)
            self.opt_lay.addWidget(lb, row, 0)
            self._opt_labels[key] = lb
            cb = QComboBox()
            for text, val in items:
                cb.addItem(text, val)
            cb.currentIndexChanged.connect(lambda _i: self._refresh_setup())
            self.opt_lay.addWidget(cb, row, 1)
            self._opt[key] = cb
            return cb
        if k == "friendly":
            # [2026-12-14 신민용 요청] 장소에 두 번째 팀 홈 추가 + 1차전·2차전(홈·원정 2경기) — 2경기면 장소·무승부
            # 칸 대신 "1차전 홈(선)"을 고른다(2차전은 상대 홈, 합산 동점이면 2차전 연장 → 승부차기).
            combo(0, "경기 방식", [("단판", 1), ("1차전 · 2차전 (홈·원정)", 2)], "legs")
            combo(1, "장소", [("중립", "neutral"), ("첫 번째 팀 홈", "home0"), ("두 번째 팀 홈", "home1")], "venue")
            combo(2, "1차전 홈 (선)", [("첫 번째 팀 — 2차전은 두 번째 팀 홈", 0),
                                      ("두 번째 팀 — 2차전은 첫 번째 팀 홈", 1)], "first_home")
            combo(3, "무승부일 때", [("무승부로 끝", "draw"), ("연장 + 승부차기", "et_pso")], "decider")
        elif k == "league":
            # [2026-12-18 신민용 요청: "홈·원정 2번씩까지"] 저장된 설정은 칸 번호라 새 항목은 맨 뒤에 둔다.
            combo(0, "방식", [("홈·원정 1번씩 (2회전)", True), ("1회전", False), ("홈·원정 2번씩 (4회전)", 4)], "double")
            combo(1, "홈 이점", [("있음", True), ("없음 (전 경기 중립)", False)], "home_adv")
        elif k == "cup":
            combo(0, "토너먼트", [("단판 (결승 중립)", 1), ("홈·원정 2경기 (결승은 중립 단판)", 2)], "legs")
            cb = QCheckBox("3·4위전")
            cb.stateChanged.connect(lambda _s: self._refresh_setup())
            self.opt_lay.addWidget(cb, 1, 1)
            self._opt["third_place"] = cb
        elif k == "champions":
            # [2026-12-21 신민용 요청] 32팀은 남미(코파 리베르타도레스) / 유럽 2024 이전(UEFA 4×8) 중 고른다 — 32팀일 때만 보인다.
            combo(0, "32팀 형식", [(t, v) for v, t in C.CL32_FORMATS], "cl32")
        # [2026-12-12 신민용 확정] 컵·챔스·월드컵 형식은 팀 수로 정해진다 — 고르는 칸 대신 지금 팀 수의 형식을 보여 준다.
        row = self.opt_lay.rowCount() if k in ("cup", "champions") else 0
        if k in ("cup", "champions", "worldcup"):
            self.opt_lay.addWidget(QLabel("형식"), row, 0)
            self.format_lbl = QLabel("")
            self.format_lbl.setWordWrap(True)
            self.format_lbl.setStyleSheet("color:#ddd;")
            self.opt_lay.addWidget(self.format_lbl, row, 1)
        else:
            self.format_lbl = None
        self.opt_lay.setColumnStretch(1, 1)

    def _sync_opt_visibility(self):
        """[2026-12-14] 1대1 친선전 — 단판이면 장소·무승부 칸, 1차전·2차전이면 1차전 홈 칸만 보인다.
        [2026-12-21] 챔스 — "32팀 형식" 칸은 참가 팀이 32팀일 때만 보인다."""
        if self.mode == "champions" and self._opt:
            try:
                show = len(self.entries) == 32
                self._opt["cl32"].setVisible(show)
                self._opt_labels["cl32"].setVisible(show)
            except (KeyError, RuntimeError):
                pass
            return
        if self.mode != "friendly" or not self._opt:
            return
        try:
            two = self._opt["legs"].currentData() == 2
            for key, show in (("venue", not two), ("decider", not two), ("first_home", two)):
                self._opt[key].setVisible(show)
                self._opt_labels[key].setVisible(show)
        except (KeyError, RuntimeError):
            pass

    def _friendly_names(self):
        """설정 화면 안내용 첫 번째·두 번째 팀 이름(아직 없으면 "첫 번째 팀"·"두 번째 팀")."""
        n = [e["label"] for e in self.entries[:2]]
        return (n[0] if len(n) > 0 else "첫 번째 팀"), (n[1] if len(n) > 1 else "두 번째 팀")

    def _format_text(self):
        """지금 팀 수로 열리는 형식(컵·챔스·월드컵)."""
        n = len(self.entries)
        ok, msg = C.check_count(self.mode, n)
        if not ok:
            return f"가능한 팀 수: {C.count_rule(self.mode)}"
        if self.mode == "cup":
            return C.cup_plan(n)["label"]
        plan = C.champions_plan(n, self._options().get("cl32")) if self.mode == "champions" else C.worldcup_plan(n)
        return plan["label"] if plan else ""

    def _refresh_format_label(self):
        lbl = getattr(self, "format_lbl", None)
        if lbl is None:
            return
        try:
            lbl.setText(self._format_text())
        except RuntimeError:
            pass

    def _options(self):
        o = {}
        for key, w in self._opt.items():
            if isinstance(w, QCheckBox):
                o[key] = w.isChecked()
            else:
                o[key] = w.currentData()
        return o

    def _count_rule(self):
        # [2026-12-12 신민용 확정] 모든 모드에서 클럽과 국가대표를 섞을 수 있다.
        return f"{C.count_rule(self.mode)} — 클럽·국가대표 섞기 가능"

    def _valid(self):
        return C.check_count(self.mode, len(self.entries))

    def _refresh_setup(self):
        label = dict(_MODES)[self.mode]
        self.setup_title.setText(f"{label} — 참가 팀 {len(self.entries)}")
        rules = {
            "friendly": "단판 경기. 퇴장은 실제처럼 적용됩니다(단판이라 출전정지 없음).",
            "friendly2": "1차전 · 2차전(홈·원정). 합산 득점으로 승자를 정하고(원정 다득점 없음), 합산 동점이면 "
                         "2차전에서 연장 → 승부차기. 1차전 퇴장은 2차전 출전정지.",
            "league": "모든 팀이 서로 맞붙는 리그. 승점 → 득실차 → 다득점 → 승자승 순으로 순위를 정합니다.",
            "cup": "녹아웃 토너먼트. 선발 OVR 상위 절반은 본선에 바로, 나머지는 OVR 낮은 팀부터 예선을 치릅니다(부전승 없음).",
            "champions": "32팀은 남미(코파 리베르타도레스) 또는 유럽 2024 이전(UEFA) 방식 — 4팀×8조 홈·원정 → 16강, "
                         "36팀은 유럽 등 나머지 방식 — 리그 스테이지 8경기 → 직행·플레이오프(2경기)·탈락. "
                         "토너먼트 2경기, 결승은 중립 단판.",
            "worldcup": "팀 수마다 그 규모의 실제 국제대회 방식 — 조별리그 → 토너먼트 단판(연장·승부차기). 전 경기 중립.",
        }
        _cr = C.card_rule_for(self.mode, len(self.entries), self._options())
        self._sync_opt_visibility()
        rkey = self.mode
        if self.mode == "friendly" and (self._options().get("legs") == 2):
            a, b = self._friendly_names()
            first = self._options().get("first_home") or 0
            rkey = "friendly2"
            rules["friendly2"] += f"  ·  1차전 {(a, b)[first]} 홈 → 2차전 {(a, b)[1 - first]} 홈"
        self.setup_rule.setText(f"{rules[rkey]}  ·  {self._count_rule()}  ·  "
                                "명문·감독 능력 가산 없이 그 해 선수단과 감독 전술 성향만으로 겨룹니다."
                                + (f"\n카드: {C.rule_text(_cr)}" if self.mode != "friendly" else ""))
        self._refresh_format_label()
        ok, msg = self._valid()
        self.start_btn.setEnabled(ok)
        self.setup_msg.setText(msg)

    # ── 검색·추가 ──
    def _on_search(self):
        name = self.name_edit.text().strip()
        ytxt = self.year_edit.text().strip()
        year = int(ytxt) if ytxt else None
        self.result_tbl.setRowCount(0)
        self._results = []
        self._bulk_mode = False
        self._clear_suggest()
        self.bulk_add_btn.setVisible(False)
        self.bulk_count_lbl.setVisible(False)
        if not name:
            self.search_hint.setText("팀명 또는 국가명을 입력해 주세요")
            return
        try:
            res = R.search(name, year)
        except Exception as e:
            self.search_hint.setText(f"찾기 실패: {e}")
            return
        if not res["items"] and len(res["suggest"]) == 1 and res["suggest"][0] != name:
            # [2026-12-18 신민용 요청: "엔터 치면 아래 뜨는 이름이 1개면 자동으로 완성"]
            self.name_edit.setText(res["suggest"][0])
            self._on_search()
            return
        self._results = list(res["items"])
        self._fill_results()
        hints = list(res["hints"])
        if res["items"]:
            hints.insert(0, f"{len(res['items'])}개 찾음 — '+ 추가'를 누르거나 줄을 두 번 누르세요")
        self.search_hint.setText("\n".join(hints) if hints else "결과가 없습니다")
        for nm in res["suggest"]:
            b = QPushButton(nm)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, n=nm: (self.name_edit.setText(n), self._on_search()))
            self.suggest_row.addWidget(b)
        self.suggest_row.addStretch(1)
        self._update_suggest_box()

    def _fill_results(self):
        """검색 결과 그리드 — 추가 여부는 지금 참가 팀 기준으로 매번 다시 표시한다(오른쪽에서 빼면 다시 '+ 추가')."""
        added = {e["key"] for e in self.entries}
        rows = []
        for c in self._results:
            e = c["entry"]
            tag = c.get("tag") or ""
            name = f"{e['name']} 국가대표" if c["kind"] == "nat" else e["name"]
            if tag and tag != "시즌 전체(하반기)":
                name += f"  ({tag})"
            done = e["key"] in added
            grey = _C_GREY if done else None
            ovr = ("-" if self._hard_mode() else f"{e['ovr11']}") + (f"  (복원 {e['approx']})" if e.get("approx") else "")
            rows.append([_item(e["year"], color=grey),
                         _item(name, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, color=grey),
                         _item(c.get("country", ""),
                               Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, color=grey),
                         _item(e["formation"], color=grey), _item(ovr, color=grey),
                         _item("✓ 추가됨" if done else "+ 추가", color=(_C_GREY if done else _C_DIRECT)),
                         _item("- 제거" if self._bulk_mode else "", color=_C_OUT)])
        _fill(self.result_tbl, rows)
        self.result_tbl.setColumnHidden(6, not self._bulk_mode)
        self._update_bulk_count()

    def _update_bulk_count(self):
        """전체 찾기 결과 팀 수 — 왼쪽 아래 표시(제거하면 줄어든다)."""
        on = self._bulk_mode and bool(self._results)
        self.bulk_count_lbl.setVisible(on)
        if on:
            self.bulk_count_lbl.setText(f"{getattr(self, '_bulk_title', '')} 전체 {len(self._results)}팀")
        self.bulk_add_btn.setVisible(on)

    def _on_result_cell(self, row, col):
        if col == 5:
            self._add_result(row)
        elif col == 6 and self._bulk_mode:
            self._remove_result(row)

    def _remove_result(self, row):
        """[2026-12-19] 전체 찾기 목록에서 한 팀 빼기 — '찾은 팀 모두 추가' 대상에서 제외(이미 참가 팀이면 참가 팀은 그대로)."""
        if row < 0 or row >= len(self._results):
            return
        gone = self._results.pop(row)
        self._fill_results()
        self.search_hint.setText(f"{gone['entry'].get('label', '')} — 찾은 목록에서 뺐습니다 (남은 {len(self._results)}팀)")

    def _on_add_selected(self):
        self._add_result(self.result_tbl.currentRow())

    def _add_result(self, row):
        if row < 0 or row >= len(self._results):
            return
        e = self._results[row]["entry"]
        if e["key"] in {x["key"] for x in self.entries}:
            self.search_hint.setText(f"{e['label']} — 이미 참가 팀에 있습니다")
            return
        limit = C.max_teams(self.mode)
        if len(self.entries) >= limit:
            self.search_hint.setText(f"참가 팀이 가득 찼습니다({limit}팀)")
            return
        self.entries.append(e)
        self._fill_results()
        self.search_hint.setText(f"{e['label']} 추가 — 참가 팀 {len(self.entries)}")
        self._refresh_setup()
        self._refresh_team_panel()
        self._save_state()

    def _fill_mine_combo(self):
        cb, keep = self.mine_cb, self.mine_cb.currentData()
        cb.clear()
        for t in self._teams:
            cb.addItem(f"{t['name']}  ·  {t['formation']}  ·  " + (("주전 11/11" if self._hard_mode() else f"선발 OVR {T.ovr11(t)}")
                                                                  if T.complete(t) else
                                                                  f"미완성 — 주전 {T.n_starters(t)}/11명"), t["id"])
        cb.setPlaceholderText("저장한 팀 없음 — 맨 위 '팀 만들기'에서 만들어 주세요")
        cb.setCurrentIndex(max(0, cb.findData(keep)) if self._teams else -1)
        cb.setEnabled(bool(self._teams))
        self.mine_btn.setEnabled(bool(self._teams))

    def _on_mine(self):
        """[2026-12-18] 나만의 팀 넣기 — 저장된 모습의 사본. 같은 팀이 이미 있으면 고친 내용으로 바꾼다(대회 시작 전에만
        이 화면이 보인다)."""
        t = next((x for x in self._teams if x["id"] == self.mine_cb.currentData()), None)
        if t is None:
            return
        if not T.complete(t):
            self.search_hint.setText(f"{t['name']}: 주전이 {T.n_starters(t)}명입니다 — 11명을 채워야 넣을 수 있습니다")
            return
        e = T.to_entry(t)
        i = next((k for k, x in enumerate(self.entries) if x.get("custom_id") == t["id"]), None)
        if i is not None and self.entries[i]["key"] == e["key"]:
            self.search_hint.setText(f"{e['label']} — 이미 참가 팀에 있습니다")
            return
        if i is not None:
            self.entries[i] = e
            msg = f"{e['label']} — 고친 내용으로 바꿨습니다"
        elif len(self.entries) >= C.max_teams(self.mode):
            self.search_hint.setText(f"참가 팀이 가득 찼습니다({C.max_teams(self.mode)}팀)")
            return
        else:
            self.entries.append(e)
            msg = f"{e['label']} 추가 — 참가 팀 {len(self.entries)}"
        self.search_hint.setText(msg)
        self._refresh_setup()
        self._refresh_team_panel()
        self._save_state()

    def _on_best(self):
        """[2026-12-18] 베스트 추가 — 그 해 그 리그·대회 베스트 11 팀을 만들어 바로 참가 팀에 넣는다. 이름이 같은 리그가
        여러 나라에 있으면 아래 그리드에서 고른다."""
        name = self.best_edit.text().strip()
        ytxt = self.best_year.text().strip()
        self._clear_suggest()
        if not name:
            self.search_hint.setText("리그·대회명을 입력해 주세요")
            return
        try:
            res = R.best_search(name, int(ytxt) if ytxt else None)
        except Exception as e:
            self.search_hint.setText(f"베스트 추가 실패: {e}")
            return
        items = list(res["items"])
        hints = list(res["hints"])
        if res["name"]:
            self.best_edit.setText(res["name"])
        self.bulk_add_btn.setVisible(False)
        self._bulk_mode = False
        self.bulk_count_lbl.setVisible(False)
        if items:
            self._results = items
            self._fill_results()
            hints.insert(0, (f"{items[0]['tag']} — '+ 추가'를 누르면 참가 팀에 넣습니다" if len(items) == 1 else
                             f"이름이 같은 리그 {len(items)}개 — '+ 추가'를 눌러 고르세요"))
        self.search_hint.setText("\n".join(hints) if hints else "결과가 없습니다")
        for nm in res["suggest"]:
            b = QPushButton(nm)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, n=nm: (self.best_edit.setText(n), self._on_best()))
            self.suggest_row.addWidget(b)
        if res["suggest"]:
            self.suggest_row.addStretch(1)
        self._update_suggest_box()

    def _on_bulk(self):
        """[2026-12-12] 전체 추가 — 그 해 그 리그·대회 참가팀을 한 번에. 이미 있는 팀은 건너뛰고, 모드 최대 팀 수를
        넘으면 거기까지만 넣는다. 넣은 팀은 아래 검색 결과 그리드에도 보여 준다."""
        name = self.bulk_edit.text().strip()
        ytxt = self.bulk_year.text().strip()
        year = int(ytxt) if ytxt else None
        self._clear_suggest()
        if not name:
            self.search_hint.setText("리그·대회명을 입력해 주세요")
            return
        try:
            res = R.bulk_search(name, year)
        except Exception as e:
            self.search_hint.setText(f"전체 추가 실패: {e}")
            return
        items = list(res["items"])
        msgs = []
        self._bulk_title = res.get("title") or name
        if items:
            # [2026-12-19 신민용 요청] 선발 OVR 높은 순 — 어려움 모드는 강약이 드러나므로 원래 순서 그대로
            if not self._hard_mode():
                items.sort(key=lambda c: -(c["entry"].get("ovr11") or 0))
            self._bulk_mode = True
            self._results = items
            self._fill_results()
            msgs.append(f"{self._bulk_title} {len(items)}팀 — '➕ 찾은 팀 모두 추가'로 한 번에, '+ 추가'로 골라 넣거나 "
                        "'- 제거'로 목록에서 빼세요")
        else:
            self._bulk_mode = False
            self._results = []
            self._fill_results()
        msgs += res["hints"]
        self.search_hint.setText("\n".join(msgs) if msgs else "결과가 없습니다")
        for nm in res["suggest"]:
            b = QPushButton(nm)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, n=nm: (self.bulk_edit.setText(n), self._on_bulk()))
            self.suggest_row.addWidget(b)
        if res["suggest"]:
            self.suggest_row.addStretch(1)
        self._update_suggest_box()

    def _on_bulk_add_all(self):
        """전체 찾기 결과를 한 번에 넣는다 — 이미 있는 팀은 건너뛰고, 모드 최대 팀 수를 넘으면 거기까지만."""
        items = list(self._results)
        if not items:
            return
        have = {x["key"] for x in self.entries}
        limit = C.max_teams(self.mode)
        added = dup = full = 0
        for c in items:
            e = c["entry"]
            if e["key"] in have:
                dup += 1
                continue
            if len(self.entries) >= limit:
                full += 1
                continue
            self.entries.append(e)
            have.add(e["key"])
            added += 1
        msg = f"{getattr(self, '_bulk_title', '')} {len(items)}팀 중 {added}팀 추가 — 참가 팀 {len(self.entries)}"
        if dup:
            msg += f" · 이미 있던 {dup}팀 건너뜀"
        if full:
            msg += f" · 최대 {limit}팀이라 {full}팀은 못 넣음"
        self.search_hint.setText(msg)
        self._fill_results()
        self._refresh_setup()
        self._refresh_team_panel()
        self._save_state()

    def _clear_suggest(self):
        while self.suggest_row.count():
            it = self.suggest_row.takeAt(0)
            wd = it.widget()
            if wd is not None:
                wd.setParent(None)
                wd.deleteLater()
        self._update_suggest_box()

    def _update_suggest_box(self):
        """고르기 버튼이 있을 때만 줄을 보이고, 새로 채우면 맨 왼쪽부터 보이게."""
        has = any(self.suggest_row.itemAt(i).widget() is not None for i in range(self.suggest_row.count()))
        self.suggest_box.setVisible(has)
        self.suggest_box.horizontalScrollBar().setValue(0)

    def _remove_entry(self, idx):
        if self.comp is not None:
            return
        if 0 <= idx < len(self.entries):
            self.entries.pop(idx)
            self._refresh_setup()
            self._refresh_team_panel()
            self._fill_results()
            self._save_state()

    # ═══════════════════════════ 참가 팀(오른쪽) ═══════════════════════════
    def _build_team_panel(self):
        w = QFrame()
        w.setObjectName("box")
        w.setFixedWidth(330)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        self.team_title = QLabel("참가 팀")
        self.team_title.setObjectName("title")
        # [2026-12-12 신민용 요청: "참가 팀 한 번에 제거 — 제목 줄 오른쪽 ✕"] 대회 시작 전에만(진행 중엔 꺼 둔다)
        trow = QHBoxLayout()
        trow.addWidget(self.team_title, 1)
        self.clear_btn = QPushButton("✕ 전체 빼기")
        self.clear_btn.setAutoDefault(False)
        self.clear_btn.setToolTip("참가 팀을 모두 뺍니다(대회 시작 전)")
        self.clear_btn.setStyleSheet("QPushButton { color:#ff8888; padding:3px 8px; }")
        self.clear_btn.clicked.connect(self._on_clear_entries)
        trow.addWidget(self.clear_btn)
        lay.addLayout(trow)
        # [2026-12-18 신민용 요청: "내가 짜둔 리그·컵을 이름 적어 저장 — 모드마다 따로, 위치는 참가 팀 제목 줄과 표 사이,
        # 대회가 시작되면 못 쓰게"] 지금 참가 팀 + 설정(방식·홈 이점 등)을 저장·불러오기·삭제.
        prow = QHBoxLayout()
        prow.setSpacing(4)
        self.preset_combo = QComboBox()
        self.preset_combo.setMinimumWidth(80)
        self.preset_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.preset_combo.currentIndexChanged.connect(lambda _i: self._sync_preset_row())
        self.preset_load_btn = QPushButton("불러오기")
        self.preset_load_btn.setToolTip("고른 구성으로 참가 팀과 설정을 바꿉니다")
        self.preset_load_btn.clicked.connect(self._on_preset_load)
        self.preset_save_btn = QPushButton("💾 저장")
        self.preset_save_btn.setToolTip("지금 참가 팀과 설정을 이름을 붙여 저장합니다(모드마다 따로)")
        self.preset_save_btn.clicked.connect(self._on_preset_save)
        self.preset_del_btn = QPushButton("🗑")
        self.preset_del_btn.setToolTip("고른 저장 구성을 지웁니다")
        self.preset_del_btn.clicked.connect(self._on_preset_delete)
        prow.addWidget(self.preset_combo, 1)
        for b in (self.preset_load_btn, self.preset_save_btn, self.preset_del_btn):
            b.setAutoDefault(False)
            b.setStyleSheet("QPushButton { padding:4px 8px; }")
            prow.addWidget(b)
        lay.addLayout(prow)
        self.team_tbl = _table(["#", "팀", "OVR", ""], stretch_col=1)
        # [2026-12-12 신민용 요청] 팀 이름 칸을 누를 때만 명단이 뜬다(다른 칸은 아무 일 없음, ✕는 빼기)
        self.team_tbl.cellClicked.connect(self._on_team_cell)
        lay.addWidget(self.team_tbl, 1)
        hint = QLabel("팀 이름을 누르면 그 해 명단 · ✕ 빼기(대회 시작 전)")
        hint.setObjectName("sub")
        lay.addWidget(hint)
        return w

    # ── 저장한 구성 ──
    def _preset_list(self):
        return self._presets.setdefault(self.mode, [])

    def _fill_preset_combo(self, name=None):
        """이 모드의 저장 목록으로 채운다. name: 고를 이름(없으면 지금 고른 이름 유지, 그것도 없으면 안내 줄)."""
        cb = self.preset_combo
        if name is None and getattr(self, "_preset_mode", None) == self.mode:
            name = cb.currentData()
        self._preset_mode = self.mode
        lst = self._preset_list()
        cb.blockSignals(True)
        cb.clear()
        cb.addItem(f"저장한 구성 ({len(lst)})" if lst else "저장한 구성 없음", None)
        for p in lst:
            cb.addItem(f"{p['name']}  ({len(p['entries'])}팀)", p["name"])
        cb.setCurrentIndex(max(0, cb.findData(name)) if name else 0)
        cb.blockSignals(False)
        self._sync_preset_row()

    def _sync_preset_row(self):
        on = self.comp is None and not self._running_all and self.mode not in self._comp_saved
        picked = self.preset_combo.currentData() is not None
        self.preset_combo.setEnabled(on and bool(self._preset_list()))
        self.preset_load_btn.setEnabled(on and picked)
        self.preset_del_btn.setEnabled(on and picked)
        self.preset_save_btn.setEnabled(on and bool(self.entries))

    def _picked_preset(self):
        nm = self.preset_combo.currentData()
        return next((p for p in self._preset_list() if p["name"] == nm), None) if nm else None

    def _ask(self, text):
        return QMessageBox.question(self, "게임 모드", text, QMessageBox.StandardButton.Yes
                                    | QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    def _on_preset_save(self):
        if self.comp is not None or self._running_all or not self.entries or self._world_no != S.world_no:
            return
        name, ok = QInputDialog.getText(self, "구성 저장", f"{dict(_MODES)[self.mode]} 구성 이름 "
                                        f"(참가 팀 {len(self.entries)})", text=self.preset_combo.currentData() or "")
        name = " ".join((name or "").split())
        if not ok or not name:
            return
        lst = self._preset_list()
        old = next((p for p in lst if p["name"] == name), None)
        if old is not None and not self._ask(f"'{name}' 구성이 이미 있습니다. 지금 구성으로 바꿀까요?"):
            return
        self._save_opt_state()
        new = {"name": name, "entries": copy.deepcopy(self.entries), "opt": dict(self._opt_state.get(self.mode) or {})}
        if old is not None:
            lst[lst.index(old)] = new
        else:
            lst.append(new)
        if not S.save_presets(self._presets):
            QMessageBox.warning(self, "게임 모드", "저장 파일을 쓰지 못했습니다 — 게임을 끄면 이 구성은 사라집니다")
        self._fill_preset_combo(name)
        self.setup_msg.setText(f"'{name}' 저장 — 참가 팀 {len(self.entries)}")

    def _on_preset_load(self):
        p = self._picked_preset()
        if p is None or self.comp is not None or self._running_all:
            return
        keys = [e["key"] for e in self.entries]
        saved = any([e["key"] for e in q["entries"]] == keys for q in self._preset_list())
        if keys and not saved and not self._ask(f"지금 참가 팀 {len(keys)}개가 '{p['name']}' 구성으로 바뀝니다. "
                                                "지금 구성은 저장되어 있지 않습니다. 계속할까요?"):
            return
        ents = copy.deepcopy(p["entries"])
        try:
            R.refresh_people(ents)           # 저장한 뒤 바꾼 선수 이름·국적 반영
        except Exception as e:
            print(f"[게임 모드] 이름 다시 맞추기 실패(건너뜀): {e}", flush=True)
        self.entries[:] = ents               # 같은 리스트 객체(모드별 보관분)
        self._opt_state[self.mode] = dict(p.get("opt") or {})
        self._restore_opt_state()
        self._refresh_setup()
        self._refresh_team_panel()
        self._fill_results()
        self.search_hint.setText(f"'{p['name']}' 불러옴 — 참가 팀 {len(self.entries)}")
        self._save_state()

    def _on_preset_delete(self):
        p = self._picked_preset()
        if p is None or self.comp is not None or self._running_all:
            return
        if self._world_no != S.world_no:
            return
        if not self._ask(f"저장한 구성 '{p['name']}'을(를) 지울까요? 지금 참가 팀은 그대로 둡니다."):
            return
        self._preset_list().remove(p)
        S.save_presets(self._presets)
        self._fill_preset_combo()

    def _on_clear_entries(self):
        if self.comp is not None or not self.entries or self._running_all:
            return
        r = QMessageBox.question(self, "게임 모드", f"참가 팀 {len(self.entries)}개를 모두 뺄까요?",
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if r != QMessageBox.StandardButton.Yes:
            return
        self.entries.clear()            # 같은 리스트 객체(모드별 보관분)를 비운다
        self._refresh_setup()
        self._refresh_team_panel()
        self._fill_results()
        self._save_state()

    def _refresh_team_panel(self):
        """대회 전: 넣은 순서(# = 번호). [2026-12-12 신민용 요청] 대회가 시작되면 순위 순서 — comp.team_order()
        (리그는 지금 순위, 토너먼트는 남은 팀 위·탈락 팀은 떨어진 단계 순으로 아래, # = 순위 또는 GS·PO·Q1·P1·16…)."""
        comp = self.comp
        self.team_title.setText(f"참가 팀 {len(self.entries)}")
        self.clear_btn.setEnabled(comp is None and bool(self.entries))
        self._fill_preset_combo()
        rows = []
        hard = self._hard_mode()
        if comp is None:
            # [2026-12-18 신민용 요청] 대회 전엔 선발 OVR 높은 순(표시만 — 참가 팀 목록 순서·대회 추첨은 그대로).
            # 어려움 모드는 OVR 정렬이 강약을 알려 주므로 넣은 순서 그대로.
            idx = list(range(len(self.entries)))
            if not hard:
                idx.sort(key=lambda i: (-(self.entries[i].get("ovr11") or 0), i))
            order = [(i, self.entries[i], str(n + 1)) for n, i in enumerate(idx)]
            self._team_rows = idx
        else:
            ent_idx = {e["key"]: k for k, e in enumerate(self.entries)}
            order = [(t, comp.teams[t].entry, lab) for t, lab in comp.team_order()]
            self._team_rows = [ent_idx.get(e["key"], -1) for _t, e, _l in order]
        for i, e, num in order:
            color = None
            mark = "✕" if comp is None else ""
            name = e["label"]
            if comp is not None:
                fr = comp.final_ranks.get(i)
                if comp.done and self.mode == "friendly":
                    if comp.champion is None:
                        mark = "무"
                    elif comp.champion == i:
                        color, mark = _C_GOLD, "승"
                    else:
                        color, mark = _C_GREY, "패"
                elif comp.champion == i and comp.done:
                    color, mark = _C_GOLD, "🏆"
                elif comp.runner_up == i and comp.done:
                    color, mark = _C_SILVER, "준우승"
                elif comp.done and self.mode == "league" and fr:
                    mark = f"{fr}위"
                elif fr in (3, 4) and self._third_round() is not None:
                    # [2026-12-12 신민용 요청] 3·4위전이 있는 대회 — 치르기 전엔 "3·4위전", 끝나면 3위·4위
                    t3 = self._third_round()["ties"][0]
                    if t3.get("winner") is None:
                        mark = "3·4위전"
                    elif fr == 3:
                        color, mark = _C_BRONZE, "3위"
                    else:
                        mark = "4위"
                elif fr == 4 and i in comp.eliminated:
                    color, mark = _C_GREY, "4강"      # 3·4위전 없는 대회(챔스 등)
                elif i in comp.eliminated:
                    color, mark = _C_GREY, "탈락"
            rows.append([_item(num, color=color), _item(name, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                                                     color=color),
                         _item("-" if hard else e["ovr11"], color=color), _item(mark, color=color if comp else _C_OUT)])
        _fill(self.team_tbl, rows)
        self.team_tbl.setColumnHidden(2, hard)

    def _third_round(self):
        comp = self.comp
        if comp is None:
            return None
        return next((r for r in comp.rounds if r["stage"] == "3·4위전"), None)

    def _on_team_cell(self, row, col):
        rows = getattr(self, "_team_rows", None) or []
        idx = rows[row] if 0 <= row < len(rows) else row      # 표 줄 → 참가 팀 번호(대회 중엔 순위 순서라 다르다)
        if col == 3 and self.comp is None:
            self._remove_entry(idx)
        elif col == 1:
            self._show_roster(idx)

    def _show_roster(self, row):
        """[2026-12-12 신민용 요청: "명단 창은 하나만 — 다른 팀을 누르면 이전 것 닫히고 그 팀"] 창 하나를 다시 쓴다
        (이미 떠 있으면 내용만 바꾸고 앞으로)."""
        if not (0 <= row < len(self.entries)):
            return
        e = self.entries[row]
        rd = self._roster_dlg
        if rd is not None and not self._alive(rd["dlg"]):
            rd = self._roster_dlg = None
        if rd is None:
            dlg = QDialog(self)
            dlg.setStyleSheet(self.styleSheet())
            lay = QVBoxLayout(dlg)
            info = QLabel("")
            info.setObjectName("sub")
            info.setWordWrap(True)
            # [2026-12-12 신민용 요청: "명단 위에 이름 일괄변경 — 여기서 바꿔도 세계 축구 기록실 등에 반영"]
            top = QHBoxLayout()
            top.addWidget(info, 1)
            rn = QPushButton("✏ 이름 일괄변경")
            rn.setAutoDefault(False)
            rn.clicked.connect(self._on_roster_rename)
            top.addWidget(rn, 0, Qt.AlignmentFlag.AlignTop)
            lay.addLayout(top)
            t = _table(_ROSTER_HEADS, stretch_col=2)
            # [2026-12-14 신민용 리포트: "게임 모드 명단에서 이름 변경이 안 된다 / 코치는 클릭해도 아무것도 안 뜬다"]
            # 선수 칸 클릭 — 선수 = 이름 변경 창, 감독·코치 = 세계 기록실과 같은 간단 변경 팝업(세부정보 + 이름·국적 변경)
            t.cellClicked.connect(self._on_roster_cell)
            lay.addWidget(t)
            note = QLabel("* = 그 해 능력치 기록이 없어 OVR에 맞춰 복원한 선수  ·  선수 이름 칸을 누르면 이름 변경, "
                          "감독·코치를 누르면 세부정보(이름·국적 변경)")
            note.setObjectName("sub")
            lay.addWidget(note)
            dlg.resize(620, 640)
            rd = self._roster_dlg = {"dlg": dlg, "tbl": t, "info": info, "note": note, "entry": None}
        self._fill_roster_dlg(rd, e)
        rd["dlg"].show()
        rd["dlg"].raise_()
        rd["dlg"].activateWindow()

    def _on_roster_rename(self):
        """명단 창의 이름 일괄변경 — 본 게임과 같은 공용 창(formation_widget.open_bulk_rename_dialog). 실제 선수
        id(src_id)로 저장하므로 세계 축구 기록실·포메이션 화면·경기 상세 등 다른 화면과 이 창(참가 팀·진행 중
        대회·개인상)에 모두 바로 반영된다. 저장해도 창은 남는다(닫기 전까지)."""
        rd = self._roster_dlg
        if rd is None or rd.get("entry") is None or not self._alive(rd["dlg"]):
            return
        e = rd["entry"]

        def _row(p):
            sid = p.get("src_id")
            return {"id": sid if isinstance(sid, int) else None, "name": p.get("name"),
                    "nationality": p.get("nationality") or "", "is_me": sid == R.MY_ID}
        starters = [_row(p) for p in e["lineup"] if p]
        bench = [_row(p) for p in e["bench"]]
        if not any(r["id"] is not None and r["id"] >= 0 for r in starters + bench):
            QMessageBox.information(rd["dlg"], "게임 모드", "이름을 바꿀 수 있는 선수가 없습니다")
            return
        from ui.formation_widget import open_bulk_rename_dialog
        team_country = e.get("country") if e.get("kind") == "club" else None
        # 세계 축구 기록실은 지금 다시 그리지 않고, 그 창으로 돌아갈 때 반영(defer_browser) — 명단은 바로
        open_bulk_rename_dialog(rd["dlg"], starters, bench, team_country=team_country or None, keep_open=True,
                                defer_browser=True)

    def _fill_roster_dlg(self, rd, e):
        rd["entry"] = e
        rd["dlg"].setWindowTitle(f"{e['label']} 명단")
        st = e.get("style") or {}
        rd["info"].setText(f"{e['label']}  ·  {e['formation']}" + ("" if self._hard_mode() else f"  ·  선발 OVR {e['ovr11']}")
                           + (f"  ·  감독 {st.get('style_attack', '')}/{st.get('style_buildup', '')}/"
                              f"{st.get('style_press', '')}" if st else "")
                           + (f"  ·  능력치 복원 {e['approx']}명" if e.get("approx") else ""))
        rd["note"].setVisible(True)
        self._fill_roster(rd["tbl"], e)

    def _fill_roster(self, t, e):
        """[2026-12-13 개편, 신민용 요청]
          · 맨 위 감독·수석코치 줄 — 구분 빈칸, 자리 "감독"/"코치", 선수 = 이름, OVR = 감독 능력/코치 능력, 나이, 국적
            (그 해 그 팀 / 그 대회 그 나라. 어려움 모드는 선수 OVR 숨김 규칙처럼 능력을 "-"로).
          · 주포 칸 → 포지션(당시): 선발 = 선 자리, 후보 = 그 해 팀이 요구한 포지션(R.bench_positions_then).
          · 대회가 시작돼 이 팀이 대회에 있으면 경기·선발(출전 수)·골·도움·선방률(GK)·카드 칸을 더 보인다 — 라운드마다
            _refresh_run이 다시 그린다. 대회 전엔 그 칸들을 숨긴다(예전과 같은 7칸)."""
        stats, cards = self._roster_comp(e)
        in_comp = stats is not None
        for c in range(_ROSTER_BASE_COLS, len(_ROSTER_HEADS)):
            t.setColumnHidden(c, not in_comp)
        if in_comp and t.columnCount() == len(_ROSTER_HEADS):
            t.setColumnHidden(_ROSTER_SUSP_COL, self.comp.card_rule is None)
        clubs = self._roster_then_clubs(e)
        t.setColumnHidden(_ROSTER_TEAM_COL, clubs is None)
        t.setColumnHidden(_ROSTER_OVR_COL, self._hard_mode())     # [2026-12-18] 어려움 — 선수 OVR 안 보임
        rows = []
        mgr, asst = self._roster_staff(e)
        hard = self._hard_mode()
        staff = (("감독", mgr), ("코치", asst))[:1 if e.get("kind") == "custom" else 2]   # 나만의 팀은 수석코치 없음
        refs = [("staff", b) for _r, b in staff]     # [2026-12-14] 줄 → 클릭 대상(_on_roster_cell)

        def _nm(p):                                  # 나만의 팀은 선수마다 연도가 다르다
            return (f"{p['year']} " if p.get("year") else "") + p["name"] + ("" if p.get("exact") else " *")
        for role, b in staff:
            ab = (b or {}).get("ability")
            rows.append(["", _item(role, color=_C_STAFF),
                         _item((b or {}).get("display_name") or "-",
                               Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, color=_C_STAFF),
                         "", "-" if (hard or not ab) else ab, (b or {}).get("age") or "",
                         (b or {}).get("nationality") or "", ""] + [""] * (len(_ROSTER_HEADS) - _ROSTER_BASE_COLS))
        then = self._roster_then_pos(e)

        def _stat_cells(k, p):     # [2026-12-18] 순서: 경기 선발 평점 골 도움 자책골 차단 파울 카드 징계 선방률
            st = stats[k] if (in_comp and k < len(stats)) else None
            cd = cards[k] if k < len(cards) else ""
            if not st or not st.get("apps"):
                return ["", "", "", "", "", "", "", "", "", "", cd, ""]
            gk = p.get("position") == "GK" or st.get("gk_apps") or st.get("saves_all")
            sv_txt = ""
            if gk:
                sv = st.get("saves_all", st.get("saves", 0)) or 0
                shots = sv + (st.get("conceded_all") or 0)
                sv_txt = f"{sv * 100 / shots:.0f}% ({sv}/{shots})" if shots else "-"
            rt = f"{st['rating_sum'] / st['apps']:.1f}"
            fs = self.comp.form_status(st["id"])
            if fs:                                   # [2026-12-18] 부진 중 — 감독이 선발에서 뺄 수 있는 상태
                rt = _item(f"{rt} ▼", color=_C_LOSE)
                rt.setToolTip(f"최근 폼 부진: 팀 선발 평균보다 {abs(fs['gap']):.1f} 낮음\n"
                              + (f"다음 경기 선발 제외 확률 {fs['prob'] * 100:.0f}%" if fs["prob"] else
                                 "대신 뛸 후보가 없어 그대로 기용"))
            return [st["apps"], st.get("starts", 0), rt, st.get("goals") or "", st.get("assists") or "",
                    st.get("own_goals") or "", block_item(st), st.get("fouls") or "", card_text(st), cd, sv_txt]

        def _club(p):
            return _item((clubs or {}).get(p.get("src_id"), ""), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        k = 0
        for p in e["lineup"]:
            if p:
                rows.append(["주전", p.get("slot", ""), _nm(p),
                             p.get("slot") or p["position"], p["ovr"], p.get("age", ""), p.get("nationality", ""), _club(p)]
                            + _stat_cells(k, p))
                refs.append(("player", p))
                k += 1
        # [2026-12-18 신민용 요청] 후보는 포지션 순(_BENCH_ORDER) → 같은 포지션은 OVR 높은 순. 대회 기록(k)은 원래 순서로 짝지어 둔다.
        bench = [(k + j, p, then.get(p.get("src_id")) or p["position"]) for j, p in enumerate(e["bench"])]
        bench.sort(key=lambda x: (_BENCH_ORDER.get(x[2], 99), -(x[1].get("ovr") or 0), x[0]))
        for kk, p, pos in bench:
            rows.append([_item("후보", color=_C_GREY), "", _nm(p), pos, p["ovr"], p.get("age", ""),
                         p.get("nationality", ""), _club(p)] + _stat_cells(kk, p))
            refs.append(("player", p))
        _fill(t, rows)
        t._row_refs = refs
        dlg = (self._roster_dlg or {}).get("dlg")
        if in_comp and dlg is not None and t is (self._roster_dlg or {}).get("tbl") and dlg.width() < 1100:
            dlg.resize(1100, dlg.height())

    # ── [2026-12-14] 명단 클릭 — 선수 이름 변경 · 감독/코치 간단 변경 팝업 ──
    def _on_roster_cell(self, row, col):
        rd = self._roster_dlg
        if rd is None or col != 2 or not self._alive(rd["dlg"]):
            return
        refs = getattr(rd["tbl"], "_row_refs", None) or []
        if not (0 <= row < len(refs)):
            return
        kind, obj = refs[row]
        if kind == "staff":
            if obj and obj.get("id"):
                self._open_staff_popup(obj)
            return
        pid = (obj or {}).get("src_id")
        if not isinstance(pid, int) or pid < 0:
            QMessageBox.information(rd["dlg"], "게임 모드", "이 선수는 이름을 바꿀 수 없습니다(플레이어·가상 선수)")
            return
        try:
            from ui.world_browser_window import open_ai_rename_dialog, queue_renames_for_browser
        except Exception as ex:
            QMessageBox.warning(rd["dlg"], "게임 모드", f"이름 변경 창을 열지 못했습니다: {ex}")
            return
        # 저장되면 open_ai_rename_dialog → formation_widget.apply_custom_name_live → apply_name_live가 이 창(명단·대회)
        # 에 바로 반영한다. 세계 축구 기록실은 일괄변경과 같이 그 창으로 돌아갈 때 반영.
        if open_ai_rename_dialog(rd["dlg"], pid) is not None:
            try:
                queue_renames_for_browser([pid])
            except Exception:
                pass

    def _open_staff_popup(self, brief):
        """감독·수석코치 간단 변경 팝업 — 세계 축구 기록실 명단의 감독 줄 클릭과 같은 창(QuickManagerEditPopup).
        클릭 때마다 지금 값으로 다시 읽는다(다른 곳에서 이름·국적을 바꿨을 수 있다). 창은 하나만."""
        try:
            import world_browser as wb
            from ui.world_browser_window import QuickManagerEditPopup
        except Exception as ex:
            print(f"[게임 모드] 감독 팝업 실패: {ex}", flush=True)
            return
        b = dict(brief)
        try:
            if b.get("role") == "assistant":
                fresh = wb.get_assistant_brief(b["id"], b.get("ctx_country") or None, b.get("ctx_year"),
                                               b.get("job_kind") or "club")
            else:
                fresh = wb.get_manager_brief(b["id"], b.get("ctx_country") or None, b.get("ctx_year"))
        except Exception as ex:
            print(f"[게임 모드] 감독 조회 실패(카드 값 사용): {ex}", flush=True)
            fresh = None
        if fresh:
            for k in ("tenure_start", "tenure_end", "end_reason", "job_kind"):
                if k in b:
                    fresh[k] = b[k]
            b = fresh
        popup = getattr(self, "_quick_mgr_popup", None)
        if popup is not None:
            try:
                popup.load_manager(b)
            except RuntimeError:
                popup = None
        if popup is None:
            popup = QuickManagerEditPopup(self)
            popup.load_manager(b)
            self._quick_mgr_popup = popup
        popup.show()
        popup.raise_()
        popup.activateWindow()

    # QuickManagerEditPopup이 부르는 owner 쪽 함수들(세계 축구 기록실 창과 같은 이름)
    def _set_quick_manager_highlight(self, _manager_id):
        return None

    def apply_quick_manager_change(self, manager):
        """팝업에서 이름·국적을 바꾼 직후 — 명단의 감독·코치 줄을 다시 읽어 그린다(_queue_people_redraw — 저장 직후
        apply_manager_live가 이미 예약했으면 그 한 번으로 끝). 열린 세계 축구 기록실 창에는 그 창으로 돌아갈 때 반영한다.
        [2026-12-25] 예전엔 여기서 명단을 한 번 더 그리고, 기록실 지도자 검색(해가 쌓일수록 느려진다)까지 그 자리에서 다시 돌렸다."""
        if not (manager or {}).get("id"):
            return
        self._queue_people_redraw(run=False)
        try:
            from ui.world_browser_window import queue_manager_edit_for_browser
            queue_manager_edit_for_browser(manager)
        except Exception as ex:
            print(f"[게임 모드] 기록실 감독 반영 실패(건너뜀): {ex}", flush=True)

    def _refresh_manager_views_after_edit(self, _manager_id):
        return None

    def open_to_manager(self, manager_id):
        """팝업 "지도자 검색에서 보기" — 세계 축구 기록실 지도자 검색으로(경기 상세의 선수 이름 클릭과 같은 방식: 창 하나를
        다시 쓰고, 없으면 새로 연다)."""
        win = getattr(self, "_wb_win", None)
        if win is not None and not self._alive(win):
            win = None
        if win is None:
            from ui.world_browser_window import WorldBrowserWindow, STYLE as _WB_STYLE
            win = WorldBrowserWindow(self)
            win.setStyleSheet("QWidget { background-color: #1e1e1e; color: #cccccc; font-size: 12px; }\n"
                              + _WB_STYLE)
            win.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self._wb_win = win
            win.show()
        win.open_to_manager(manager_id)

        def _front(w=win):
            try:
                w.raise_()
                w.activateWindow()
            except RuntimeError:
                pass
        QTimer.singleShot(0, _front)      # 팝업이 이 창(owner)을 앞으로 올린 뒤에 기록실을 다시 앞으로

    @staticmethod
    def _hard_mode():
        try:
            from game_engine import is_hard_mode
            return bool(is_hard_mode())
        except Exception:
            return False

    def _roster_staff(self, e):
        """(감독 brief, 수석 brief) — 팀(entry key)마다 한 번만 조회해 둔다(명단은 라운드마다 다시 그린다)."""
        cache = self.__dict__.setdefault("_staff_cache", {})
        if e["key"] not in cache:
            try:
                from mode.match import entry_staff_info
                info = entry_staff_info(e)
            except Exception as ex:
                print(f"[게임 모드] 명단 감독 조회 실패: {ex}", flush=True)
                info = {}
            cache[e["key"]] = (info.get("manager"), info.get("assistant"))
        return cache[e["key"]]

    def _roster_then_clubs(self, e):
        """베스트 11·나만의 팀의 선수별 당시 팀(R.then_clubs) — 팀마다 한 번만. 그 밖의 팀은 None."""
        cache = self.__dict__.setdefault("_thenclub_cache", {})
        if e["key"] not in cache:
            try:
                cache[e["key"]] = R.then_clubs(e)
            except Exception as ex:
                print(f"[게임 모드] 당시 팀 실패: {ex}", flush=True)
                cache[e["key"]] = None
        return cache[e["key"]]

    def _roster_then_pos(self, e):
        """후보 당시 포지션 {실제 선수 id: 포지션} — 팀마다 한 번만 계산(R.bench_positions_then)."""
        cache = self.__dict__.setdefault("_thenpos_cache", {})
        if e["key"] not in cache:
            try:
                cache[e["key"]] = R.bench_positions_then(e)
            except Exception as ex:
                print(f"[게임 모드] 후보 당시 포지션 실패: {ex}", flush=True)
                cache[e["key"]] = {}
        return cache[e["key"]]

    def _roster_comp(self, e):
        """참가팀 명단 순서(선발 → 후보)대로 (이 대회 누적 기록 목록, 카드 상태 칸 목록). 대회 밖이면 (None, [])."""
        comp = self.comp
        if comp is None:
            return None, []
        team = next((t for t in comp.teams if t.key == e["key"]), None)
        if team is None:
            return None, []
        players = [q for q in team.lineup if q] + list(team.bench)
        stats = [comp.stats.get(p["id"]) for p in players]
        cards = []
        if comp.card_rule is not None:
            for p in players:
                sp, ac = comp.susp.get(p["id"], 0), comp.yellows.get(p["id"], 0)
                # [2026-12-18 신민용 리포트: "징계랑 카드가 같은 걸 보여 주는 것 같다"] 카드 = 대회 전체 받은 카드 합계,
                # 징계 = 지금 상태 — 정지 남은 경기, 또는 (단계 경계에서 소멸하는) 지금 누적 경고와 다음 정지 장수.
                nxt = _next_ban_at(comp.card_rule, ac) if ac else None
                if sp:
                    it = _item(f"정지 {sp}경기", color=_C_LOSE)
                    it.setToolTip("남은 출전정지 경기")
                    cards.append(it)
                elif ac:
                    it = _item(f"누적 {ac}/{nxt}" if nxt else f"누적 {ac}",
                               color=QColor("#ff9d3c") if nxt and nxt - ac == 1 else QColor("#d8c860"))
                    it.setToolTip("지금 누적 경고 / 출전정지가 걸리는 장수 — 단계가 넘어가면 소멸할 수 있다"
                                  + ("\n다음 경고를 받으면 출전정지" if nxt and nxt - ac == 1 else ""))
                    cards.append(it)
                else:
                    cards.append("")
        return stats, cards

    # ── 이름·국적 변경 실시간 반영 ──
    def _apply_field(self, key, player_id, value):
        """key: "name" / "nationality"."""
        if player_id is None or player_id < 0:
            return
        hit = False

        def fix(d):
            nonlocal hit
            if d and d.get("src_id") == player_id and d.get(key) != value:
                d[key] = value
                hit = True
        entries = [e for lst in self._entries_by_mode.values() for e in lst]
        entries += [c["entry"] for c in self._results]
        seen = set()
        for e in entries:
            if id(e) in seen:
                continue
            seen.add(id(e))
            for p in list(e.get("lineup") or []) + list(e.get("bench") or []):
                fix(p)
        self.maker.apply_people(fix)
        for comp in set(filter(None, list(self._comp_by_mode.values()) + [self.comp])):
            for t in comp.teams:
                for p in t.players.values():
                    fix(p)
            for st in comp.stats.values():
                fix(st)
            for v in comp.awards.values():
                for r in (v if isinstance(v, list) else []):
                    fix(r)
        if hit or any(b and b.get("from_player_id") == player_id      # 은퇴 후 감독·코치가 된 선수
                      for pair in self.__dict__.get("_staff_cache", {}).values() for b in pair):
            self._queue_people_redraw(run=hit)

    def _queue_people_redraw(self, run=True):
        """run: 진행 화면(순위표·대진·기록 …)도 다시 그릴지 — 감독·코치만 바뀌었으면 거기엔 안 나오므로 명단만."""
        # [2026-12-12 신민용 리포트: "이름 변경 딜레이"] 일괄변경은 선수마다 이 함수를 부르는데, 예전엔 부를
        # 때마다 명단·진행 화면 전체를 다시 그렸다(78팀 컵 23명 = 11.6초). 데이터만 지금 고치고, 다시 그리기는
        # 저장이 끝난 직후 한 번만(이벤트 루프로 미룸).
        self._name_redraw_run = run or getattr(self, "_name_redraw_run", False)
        if not getattr(self, "_name_redraw_pending", False):
            self._name_redraw_pending = True
            QTimer.singleShot(0, self._flush_name_redraw)

    def _flush_name_redraw(self):
        self._name_redraw_pending = False
        run, self._name_redraw_run = getattr(self, "_name_redraw_run", True), False
        try:
            self.__dict__.get("_staff_cache", {}).clear()      # 감독·코치 줄은 다음에 그릴 때 다시 조회
            held = [e for lst in self._entries_by_mode.values() for e in lst] + self.maker.held_teams()
            R.refresh_people([{"manager": e["manager"]} for e in held if e.get("manager")])     # 나만의 팀 감독 이름
            self.maker.redraw_people()
            if run and self.comp is not None and self.stack.currentIndex() == 1 and not self._running_all:
                self._refresh_run()                  # 열린 명단 창도 이 안에서 다시 그린다
            else:
                rd = self._roster_dlg
                if rd is not None and self._alive(rd["dlg"]) and rd["dlg"].isVisible() and rd["entry"] is not None:
                    self._fill_roster(rd["tbl"], rd["entry"])
        except RuntimeError:
            pass

    # ═══════════════════════════ 진행 화면 ═══════════════════════════
    def _build_run_page(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 8, 0)
        self.run_title = QLabel("")
        self.run_title.setObjectName("title")
        self.run_title.setWordWrap(True)
        lay.addWidget(self.run_title)
        # [2026-12-18 신민용 요청: "현재 라운드: 13 라운드 / 전체 라운드 | 65 / 90 경기 | 다음: 14 라운드 식으로 깔끔하게"]
        self.status_box = QFrame()
        self.status_box.setObjectName("statusBar")
        self.status_lay = QHBoxLayout(self.status_box)
        self.status_lay.setContentsMargins(14, 7, 14, 7)
        self.status_lay.setSpacing(14)
        srow = QHBoxLayout()
        srow.addWidget(self.status_box)
        srow.addStretch(1)
        lay.addLayout(srow)
        brow = QHBoxLayout()
        self.step_btn = QPushButton("▶ 1라운드 진행")
        self.step_btn.setObjectName("primary")
        self.step_btn.clicked.connect(self._on_step)
        self.all_btn = QPushButton("⏩ 한번에 결과 보기")
        self.all_btn.clicked.connect(self._on_all)
        self.again_btn = QPushButton("🔁 같은 팀으로 다시")
        self.again_btn.clicked.connect(self._on_again)
        self.back_btn = QPushButton("← 팀 구성으로")
        self.back_btn.clicked.connect(self._on_back)
        for b in (self.step_btn, self.all_btn, self.again_btn, self.back_btn):
            brow.addWidget(b)
        brow.addStretch(1)
        self.progress = QProgressBar()
        self.progress.setFixedWidth(220)
        self.progress.setVisible(False)
        brow.addWidget(self.progress)
        lay.addLayout(brow)

        self.tabs = QTabWidget()
        # 순위표
        self.tab_table = QWidget()
        tl = QVBoxLayout(self.tab_table)
        self.table_pick = self._make_round_picker(self._fill_table)
        tl.addWidget(self.table_pick["box"])
        self.table_note = QLabel("")
        self.table_note.setObjectName("sub")
        tl.addWidget(self.table_note)
        # [2026-12-18 신민용 요청] 우측 끝 "최근 5경기"(ui.form_cells — 메인 순위표와 같은 표시)
        self.stand_tbl = _table(["순위", "팀명", "경기", "승", "무", "패", "득점", "실점", "득실", "승점", FORM_HEAD],
                                stretch_col=1)
        self.stand_tbl.horizontalHeaderItem(10).setToolTip(FORM_TIP)
        setup_form_column(self.stand_tbl, 10)   # [2026-12-19] 아이콘 5개가 잘리지 않게 고정 폭
        tl.addWidget(self.stand_tbl)
        # 조별리그
        self.tab_groups = QWidget()
        gl = QVBoxLayout(self.tab_groups)
        self.groups_pick = self._make_round_picker(self._fill_groups)
        gl.addWidget(self.groups_pick["box"])
        gscroll = QScrollArea()
        gscroll.setWidgetResizable(True)
        self.groups_holder = QWidget()
        self.groups_grid = QGridLayout(self.groups_holder)
        gscroll.setWidget(self.groups_holder)
        gl.addWidget(gscroll, 1)
        # 토너먼트
        # [2026-12-12 신민용 요청: "챔스에서 플레이오프와 16강이 한 탭에 같이 있어 겹친다 — 리그 스테이지 | 플레이오프 |
        # 토너먼트 3개로"] 대진표(2의 거듭제곱 칸) 밖 단계(챔스 플레이오프 · 컵 예선 라운드)는 따로 탭.
        self.tab_po = QWidget()
        pl = QVBoxLayout(self.tab_po)
        self.po_title = QLabel("플레이오프")
        self.po_title.setObjectName("title")
        pl.addWidget(self.po_title)
        # [2026-12-12] 컵 예선 라운드도 이 표에 — 단계 칸 추가
        self.po_tbl = _table(["단계", "홈(상위 시드)", "1차전", "2차전", "합계", "원정(하위 시드)", "진출"], stretch_col=None)
        self.po_tbl.horizontalHeader().setStretchLastSection(True)
        pl.addWidget(self.po_tbl, 1)
        self.tab_ko = QWidget()
        kl = QVBoxLayout(self.tab_ko)
        self.bracket_scroll = QScrollArea()
        self.bracket_scroll.setWidgetResizable(False)
        kl.addWidget(self.bracket_scroll, 1)
        # 경기 결과
        self.tab_matches = QWidget()
        ml = QVBoxLayout(self.tab_matches)
        mr = QHBoxLayout()
        mr.addWidget(QLabel("라운드"))
        self.round_combo = QComboBox()
        self.round_combo.currentIndexChanged.connect(self._on_round_combo)
        mr.addWidget(self.round_combo, 1)
        # [2026-12-12 신민용 요청: "좌측엔 라운드, 우측엔 팀 선택 — 고른 팀은 1라운드부터 지금까지 기록 전부"]
        mr.addSpacing(16)
        mr.addWidget(QLabel("팀"))
        self.team_combo = QComboBox()
        self.team_combo.currentIndexChanged.connect(self._on_team_combo)
        mr.addWidget(self.team_combo, 1)
        ml.addLayout(mr)
        self.team_sum_lbl = QLabel("")
        self.team_sum_lbl.setStyleSheet("color:#ddd;font-size:12px;font-weight:bold;")
        self.team_sum_lbl.setVisible(False)
        ml.addWidget(self.team_sum_lbl)
        self.match_tbl = _table(["단계", "홈", "스코어", "원정", "비고"], stretch_col=None)
        self.match_tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.match_tbl.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.match_tbl.cellDoubleClicked.connect(self._on_match_dbl)
        ml.addWidget(self.match_tbl, 1)
        mh = QLabel("경기를 두 번 누르면 경기 상세 · 이긴 팀 파랑, 진 팀 빨강")
        mh.setObjectName("sub")
        ml.addWidget(mh)
        # 득점·도움
        self.tab_leaders = QWidget()
        ll = QHBoxLayout(self.tab_leaders)
        self.goals_tbl = _table(["순위", "선수", "팀", "골", "도움", "경기"], stretch_col=1)
        self.assists_tbl = _table(["순위", "선수", "팀", "도움", "골", "경기"], stretch_col=1)
        for title, t in (("⚽ 득점 순위", self.goals_tbl), ("🅰 도움 순위", self.assists_tbl)):
            col = QVBoxLayout()
            lb = QLabel(title)
            lb.setObjectName("title")
            col.addWidget(lb)
            col.addWidget(t)
            ll.addLayout(col)
        # 개인상
        self.tab_awards = QScrollArea()
        self.tab_awards.setWidgetResizable(True)
        self.awards_holder = QWidget()
        self.awards_lay = QVBoxLayout(self.awards_holder)
        self.tab_awards.setWidget(self.awards_holder)
        # 1대1 결과
        self.tab_friendly = QWidget()
        fl = QVBoxLayout(self.tab_friendly)
        self.friendly_lbl = QLabel("")
        self.friendly_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.friendly_lbl.setStyleSheet("font-size:22px;font-weight:bold;color:#eee;padding:24px;")
        self.friendly_lbl.setWordWrap(True)
        fl.addWidget(self.friendly_lbl)
        self.friendly_goals = QLabel("")
        self.friendly_goals.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.friendly_goals.setWordWrap(True)
        self.friendly_goals.setStyleSheet("color:#ccc;font-size:13px;line-height:150%;")
        fl.addWidget(self.friendly_goals)
        # [2026-12-14] 1차전·2차전이면 상세 버튼 두 개(단판이면 첫 버튼만 "경기 상세 보기")
        dbr = QHBoxLayout()
        dbr.addStretch(1)
        self.friendly_detail_btns = []
        for no in (1, 2):
            db = QPushButton("📋 경기 상세 보기")
            db.setObjectName("primary")
            db.setAutoDefault(False)
            db.clicked.connect(lambda _c=False, n=no: self._open_detail(n))
            dbr.addWidget(db)
            self.friendly_detail_btns.append(db)
        dbr.addStretch(1)
        fl.addLayout(dbr)
        fl.addStretch(1)
        # [2026-12-12] 카드·징계 — 이 대회 규칙, 누적 경고·출전정지(징계 기록 표는 뺐다)
        self.tab_cards = QWidget()
        cl = QVBoxLayout(self.tab_cards)
        self.card_rule_lbl = QLabel("")
        self.card_rule_lbl.setObjectName("sub")
        self.card_rule_lbl.setWordWrap(True)
        cl.addWidget(self.card_rule_lbl)
        lb1 = QLabel("🟨 누적 경고 · 출전정지")
        lb1.setObjectName("title")
        cl.addWidget(lb1)
        self.card_tbl = _table(["선수", "팀", "포지션", "누적 경고", "출전정지", "대회 옐로", "대회 레드"], stretch_col=0)
        cl.addWidget(self.card_tbl, 1)
        lay.addWidget(self.tabs, 1)
        return w

    def _set_status(self, *cells):
        """진행 상태 줄 — cells: (작은 제목, 값, 값 색(없으면 흰색)) 칸들을 세로줄로 나눠 한 줄로."""
        lay = self.status_lay
        while lay.count():
            wd = lay.takeAt(0).widget()
            if wd is not None:
                wd.hide()
                wd.deleteLater()
        for i, (cap, val, color) in enumerate(cells):
            if i:
                sep = QFrame()
                sep.setObjectName("statusSep")
                sep.setFixedSize(1, 16)
                lay.addWidget(sep)
            lb = QLabel(f"<span style='color:#888;font-size:11px;'>{cap}</span>&nbsp;&nbsp;"
                        f"<span style='color:{color or '#eee'};font-size:13px;font-weight:bold;'>{val}</span>")
            lay.addWidget(lb)

    def _set_tabs(self):
        """모드·진행 상황에 맞는 탭만 보인다 — 토너먼트는 시작된 뒤에만, 개인상은 끝난 뒤에만."""
        comp = self.comp
        cur = self.tabs.tabText(self.tabs.currentIndex()) if self.tabs.count() else ""
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        want = []
        if self.mode == "friendly":
            want.append((self.tab_friendly, "경기 결과"))
        else:
            if self.mode == "league":
                want.append((self.tab_table, "순위표"))
            elif self._has_table():
                want.append((self.tab_table, "리그 스테이지"))
            elif self._has_groups():
                want.append((self.tab_groups, "조별리그"))
            if any(self._is_pre_round(r["stage"]) for r in comp.rounds):
                want.append((self.tab_po, self._pre_round_title()))
            if any(not self._is_pre_round(r["stage"]) for r in comp.rounds):
                want.append((self.tab_ko, "토너먼트"))
            want.append((self.tab_matches, "경기 결과"))
            want.append((self.tab_leaders, "득점·도움"))
            want.append((self.tab_cards, "🟨 카드·징계"))
        if comp.done and self.mode != "friendly":
            want.append((self.tab_awards, "🏆 개인상"))
        for wdg, text in want:
            self.tabs.addTab(wdg, text)
        for i in range(self.tabs.count()):
            if self.tabs.tabText(i) == cur:
                self.tabs.setCurrentIndex(i)
        self.tabs.blockSignals(False)

    # ── 진행 ──
    def _on_start(self):
        ok, msg = self._valid()
        if not ok:
            self.setup_msg.setText(msg)
            return
        try:
            self.comp = C.Competition(self.mode, list(self.entries), self._options())
            self._comp_by_mode[self.mode] = self.comp
        except ValueError as e:
            self.setup_msg.setText(str(e))
            return
        self.stack.setCurrentIndex(1)
        if self.mode == "friendly":
            self._run_friendly()
        self._refresh_run()
        self._save_state()

    def _run_friendly(self):
        """1대1 친선전은 바로 끝까지(단판 1경기, 1차전·2차전이면 2경기)."""
        while not self.comp.done:
            self.comp.step()

    def _on_step(self):
        if self.comp is None or self.comp.done or self._running_all:
            return
        self.comp.step()
        self._refresh_run()
        if self.round_combo.count():
            self.round_combo.setCurrentIndex(self.round_combo.count() - 1)
        self._save_state()

    def _on_all(self):
        """끝까지 — 라운드 하나씩 타이머로 돌려 창이 멈추지 않게 한다(경기 엔진은 게임과 같은 스레드에서만 쓴다)."""
        if self.comp is None or self.comp.done or self._running_all:
            return
        self._running_all = True
        self.progress.setVisible(True)
        self.progress.setMaximum(max(1, self.comp.estimate_matches()))
        for b in (self.step_btn, self.all_btn, self.again_btn, self.back_btn):
            b.setEnabled(False)
        QTimer.singleShot(0, self._all_tick)

    def _all_tick(self):
        comp = self.comp
        if comp is None or self._world_no != S.world_no:
            self._running_all = False
            return
        comp.step()
        self.progress.setValue(len(comp.matches))
        self._set_status(("진행 중", comp.phase, "#7dff9a"),
                         ("경기", f"{len(comp.matches)} / {comp.estimate_matches()}", None))
        if comp.done:
            self._running_all = False
            self.progress.setVisible(False)
            for b in (self.again_btn, self.back_btn):
                b.setEnabled(True)
            self._refresh_run()
            self.tabs.setCurrentIndex(self.tabs.count() - 1)
            self._save_state()
            return
        QTimer.singleShot(0, self._all_tick)

    def _on_again(self):
        if self._running_all:
            return
        if self.comp is not None and not self.comp.done and self.comp.matches and not self._confirm_discard():
            return
        self.comp = C.Competition(self.mode, list(self.entries), self._options())
        self._comp_by_mode[self.mode] = self.comp
        if self.mode == "friendly":
            self._run_friendly()
        self._refresh_run()
        self._save_state()

    def _on_back(self):
        if self._running_all:
            return
        if self.comp is not None and not self.comp.done and self.comp.matches and not self._confirm_discard():
            return
        self.comp = None
        self._comp_by_mode[self.mode] = None
        self.stack.setCurrentIndex(0)
        self._refresh_setup()
        self._refresh_team_panel()
        self._save_state()

    def _confirm_discard(self):
        r = QMessageBox.question(self, "게임 모드", "진행 중인 대회가 사라집니다. 계속할까요?",
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        return r == QMessageBox.StandardButton.Yes

    def closeEvent(self, ev):
        if self._running_all:
            ev.ignore()
            return
        if self._world_no == S.world_no and not self.maker.confirm_leave():
            ev.ignore()
            return
        # [2026-12-12] 진행 중인 대회도 저장되므로 닫을 때 확인을 받지 않는다
        self._comp_by_mode[self.mode] = self.comp
        self._save_state()
        for w in (self._detail_win, (self._roster_dlg or {}).get("dlg")):
            if w is not None and self._alive(w):
                try:
                    w.close()
                except RuntimeError:
                    pass
        super().closeEvent(ev)

    # ═══════════════════════════ 저장·불러오기 ═══════════════════════════
    def _load_saved(self):
        """[2026-12-12] 저장 파일 → 모드별 참가 팀·설정, 진행 중 대회(시드·진행 횟수 — 그 모드를 처음 볼 때
        되살린다). 선수 이름·국적은 지금 값으로 다시 맞춘다. 반환: 처음 보여 줄 모드."""
        st = S.load_state()
        if not st:
            return "league"
        self._loading = True
        try:
            allents = []
            for key, _l in _MODES:
                m = st["modes"].get(key) or {}
                ents = [e for e in (m.get("entries") or []) if isinstance(e, dict) and e.get("key")]
                self._entries_by_mode[key][:] = ents
                allents += ents
                if isinstance(m.get("opt"), dict):
                    self._opt_state[key] = dict(m["opt"])
                cs = m.get("comp")
                if isinstance(cs, dict) and cs.get("seed") is not None:
                    self._comp_saved[key] = cs
            try:
                R.refresh_people(allents)
            except Exception as e:
                print(f"[게임 모드] 이름 다시 맞추기 실패(건너뜀): {e}", flush=True)
        finally:
            self._loading = False
        mode = st.get("mode")
        return mode if mode in self._entries_by_mode else "league"

    def _save_state(self):
        if self._loading or self._running_all or self._world_no != S.world_no:
            return
        if getattr(self, "_opt", None) is not None:
            self._save_opt_state()
        self._comp_by_mode[self.mode] = self.comp
        modes = {}
        for key, _l in _MODES:
            comp = self._comp_by_mode.get(key)
            if comp is not None:
                cs = {"seed": comp.seed, "steps": comp.steps, "options": comp.init_options,
                      "keys": [t.key for t in comp.teams], "card_v": comp.form_v}
            else:
                cs = self._comp_saved.get(key)
            modes[key] = {"entries": self._entries_by_mode[key], "opt": self._opt_state.get(key) or {},
                          "comp": cs}
        S.save_state({"mode": self.mode, "modes": modes})

    def _restore_comp(self, key):
        """저장된 대회를 같은 시드로 저장 때 진행 횟수만큼 다시 돌려 되살린다 — 라운드씩 타이머로(창이 멈추지 않게)."""
        cs = self._comp_saved.pop(key, None)
        if not cs:
            return
        # card_v 1 = 친선전만 퇴장 표시만 하던 때(2026-12-12) — 친선전이 아니면 결과가 같아 그대로 되살린다
        # card_v 2 = 부진 기용(2026-12-18) 전 — 예전 규칙(form=False)으로 되살려 결과가 그대로다. 3 = 국가대표도 클럽 기준이던 첫 판,
        # 4 = 경기 규칙 2판(2026-12-18 — 좌우·자책골·부상/하프타임 교체·PK) 전, 5 = 지금 규칙(국가대표는 아주 못할 때만).
        if not (cs.get("card_v") in (2, 3, 4, 5) or (cs.get("card_v") == 1 and key != "friendly")):
            # 카드 규칙(퇴장·출전정지) 도입 전에 저장된 대회 — 다시 돌리면 결과가 달라지므로 처음부터
            self.stack.setCurrentIndex(0)
            self._refresh_team_panel()
            self.setup_msg.setText("카드 규칙(퇴장·출전정지)이 추가되어, 전에 진행하던 대회는 처음부터 다시 시작합니다")
            self._save_state()
            return
        by_key = {e["key"]: e for e in self.entries}
        keys = cs.get("keys") or []
        if not keys or any(k not in by_key for k in keys):
            self.stack.setCurrentIndex(0)
            self._refresh_team_panel()
            self.setup_msg.setText("저장된 대회의 참가 팀이 맞지 않아 대회를 불러오지 못했습니다")
            return
        try:
            comp = C.Competition(key, [by_key[k] for k in keys], cs.get("options") or {}, seed=int(cs["seed"]),
                                 form={5: True, 4: "v4", 3: "v3"}.get(cs.get("card_v"), False))
        except Exception as e:
            self.stack.setCurrentIndex(0)
            self._refresh_team_panel()
            self.setup_msg.setText(f"저장된 대회를 불러오지 못했습니다: {e}")
            return
        target = int(cs.get("steps") or 0)
        self.comp = comp
        self._comp_by_mode[key] = comp
        self.stack.setCurrentIndex(1)
        if target <= 0:
            self._refresh_run()
            return
        self._running_all = True
        self.progress.setVisible(True)
        self.progress.setMaximum(max(1, target))
        self.progress.setValue(0)
        for b in (self.step_btn, self.all_btn, self.again_btn, self.back_btn):
            b.setEnabled(False)
        self._set_status(("저장된 대회 불러오는 중", f"0 / {target}", None))

        def tick():
            if self.comp is not comp:
                self._running_all = False
                return
            if comp.steps < target and not comp.done:
                comp.step()
                self.progress.setValue(comp.steps)
                self._set_status(("저장된 대회 불러오는 중", f"{comp.steps} / {target}", None))
                QTimer.singleShot(0, tick)
                return
            self._running_all = False
            self.progress.setVisible(False)
            for b in (self.again_btn, self.back_btn):
                b.setEnabled(True)
            self._refresh_run()
        QTimer.singleShot(0, tick)

    def keyPressEvent(self, ev):
        """[2026-12-12 버그수정, 신민용 리포트: "팀 검색 후 엔터를 누르면 1대1 친선으로 간다"] 입력칸에서 엔터를
        누르면 입력칸의 returnPressed(→ 찾기)와 별개로 그 키가 창까지 올라와, 창의 기본 버튼(맨 앞 '1대1 친선전'
        모드 버튼)이 눌렸다. 창 단계에서는 엔터를 먹고 아무 것도 하지 않는다 — 찾기는 입력칸이 처리한다."""
        if ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            ev.accept()
            return
        if ev.key() == Qt.Key.Key_Escape:        # [2026-12-18] Esc도 닫기 버튼과 같게(저장 안 한 팀 확인)
            ev.accept()
            self.close()
            return
        super().keyPressEvent(ev)

    # ── 진행 화면 그리기 ──
    def _label(self, idx):
        return self.comp.teams[idx].label      # [2026-12-12 신민용 요청] 게임 모드는 팀 이름 앞 국기 없이

    def _refresh_run(self):
        comp = self.comp
        if comp is None:
            return
        title = dict(_MODES)[self.mode]
        plan = comp.opt.get("plan")
        self.run_title.setText(f"{title}  ·  {len(comp.teams)}팀" + (f"  ·  {plan['label']}" if plan else "")
                               + (f"  ·  {C.CYCLE_LABEL[C.league_cycles(comp.opt)]}" if self.mode == "league" else ""))
        if comp.done:
            if self.mode == "friendly":
                champ = f"{self._label(comp.champion)} 승리" if comp.champion is not None else "무승부"
            else:
                champ = f"🏆 우승 {self._label(comp.champion)}" if comp.champion is not None else "무승부"
            total = comp.total_rounds()
            self._set_status(*([("전체 라운드", f"{total} 라운드", None)] if total else []),
                             ("경기", f"{len(comp.matches)} 경기", None),
                             ("종료", champ, "#ffd700" if comp.champion is not None else None))
        else:
            # 리그: 현재 라운드 13 / 18 라운드 │ 경기 65 / 90 │ 다음 14 라운드. 그 밖: 현재 조별리그 3차전 │ … │ 다음 8강
            total = comp.total_rounds()
            if total:
                now = ("현재 라운드", f"{len(comp.round_log)} / {total} 라운드" if comp.round_log
                       else f"시작 전 / {total} 라운드", "#7dff9a")
                nxt = f"{len(comp.round_log) + 1} 라운드"
            else:
                now = ("현재", comp.round_log[-1][0] if comp.round_log else "시작 전", "#7dff9a")
                nxt = comp.phase
            self._set_status(now, ("경기", f"{len(comp.matches)} / {comp.estimate_matches()}", None),
                             ("다음", nxt, None))
        running = not comp.done
        self.step_btn.setEnabled(running and not self._running_all)
        self.all_btn.setEnabled(running and not self._running_all)
        self.step_btn.setVisible(self.mode != "friendly")
        self.all_btn.setVisible(self.mode != "friendly")
        self._set_tabs()
        if self.mode == "friendly":
            self._fill_friendly()
        else:
            if self.mode == "league" or self._has_table():
                self._fill_table()
            if self._has_groups():
                self._fill_groups()
            if comp.rounds:
                self._fill_knockout()
            self._fill_round_combo()
            self._fill_leaders()
            self._fill_cards()
        if comp.done:
            self._fill_awards()
        self._refresh_team_panel()
        rd = self._roster_dlg     # [2026-12-12] 열린 명단의 카드 칸도 진행에 맞춰
        if rd is not None and self._alive(rd["dlg"]) and rd["dlg"].isVisible() and rd["entry"] is not None:
            self._fill_roster(rd["tbl"], rd["entry"])

    def _has_table(self):
        """챔스 리그 스테이지(36팀) — 한 순위표."""
        plan = self.comp.opt.get("plan") if self.comp else None
        return self.mode == "champions" and bool(plan) and plan.get("kind") == "league_stage"

    def _has_groups(self):
        """조별리그가 있는 형식(월드컵 4팀 = 네이션스리그 파이널스는 조별리그 없음)."""
        plan = self.comp.opt.get("plan") if self.comp else None
        return (self.mode in ("worldcup", "champions") and bool(plan) and plan.get("kind") == "groups"
                and bool(plan.get("sizes")))

    # ── 순위표 라운드 고르기 ──
    # [2026-12-16 신민용 요청: "순위표가 현 시점만 보이는데 라운드별로 순위가 어땠는지도"] 순위표(리그·챔스 리그 스테이지)와
    # 조별리그 위의 "◀ [N라운드] ▶" 줄. 기본은 최신 라운드이고, 새 라운드를 진행하면 최신으로 돌아온다.
    def _make_round_picker(self, on_change):
        box = QWidget()
        hl = QHBoxLayout(box)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)
        tag = QLabel("라운드")
        tag.setStyleSheet("color:#ddd;")
        hl.addWidget(tag)
        prev, nxt, last = QPushButton("◀"), QPushButton("▶"), QPushButton("최신")
        combo = QComboBox()
        combo.setMinimumWidth(150)
        for b, tip in ((prev, "이전 라운드"), (nxt, "다음 라운드"), (last, "가장 최근 라운드로")):
            b.setToolTip(tip)
            b.setAutoDefault(False)
            b.setStyleSheet("padding:4px 10px;")
        for wd in (prev, combo, nxt, last):
            hl.addWidget(wd)
        hl.addStretch(1)
        pk = {"box": box, "combo": combo, "prev": prev, "next": nxt, "last": last, "comp": None, "n": -1}

        def _buttons():
            i, n = combo.currentIndex(), combo.count()
            prev.setEnabled(i > 0)
            nxt.setEnabled(0 <= i < n - 1)
            last.setEnabled(0 <= i < n - 1)
        pk["sync_buttons"] = _buttons

        def _changed(_i):
            _buttons()
            if self.comp is not None:
                on_change()
        combo.currentIndexChanged.connect(_changed)
        prev.clicked.connect(lambda: combo.setCurrentIndex(max(0, combo.currentIndex() - 1)))
        nxt.clicked.connect(lambda: combo.setCurrentIndex(min(combo.count() - 1, combo.currentIndex() + 1)))
        last.clicked.connect(lambda: combo.setCurrentIndex(combo.count() - 1))
        return pk

    def _picked_round(self, pk, unit):
        """목록을 지금 대회에 맞추고 고른 지난 라운드 번호를 돌려준다 — 최신 라운드(또는 시작 전)면 None."""
        comp, combo = self.comp, pk["combo"]
        rounds = comp.table_rounds()
        stamp = len(comp.matches)          # 한 라운드라도 더 진행했으면 최신으로(토너먼트 진행 포함)
        if pk["comp"] is not comp or pk["n"] != stamp:
            pk["comp"], pk["n"] = comp, stamp
            combo.blockSignals(True)
            combo.clear()
            for r in rounds:
                combo.addItem(f"{r}{unit}" + ("  (최신)" if r == rounds[-1] else ""), r)
            combo.setCurrentIndex(combo.count() - 1)
            combo.blockSignals(False)
            pk["sync_buttons"]()
        pk["box"].setVisible(bool(rounds))
        i = combo.currentIndex()
        return combo.itemData(i) if 0 <= i < combo.count() - 1 else None

    def _fill_table(self):
        comp = self.comp
        plan = comp.opt.get("plan") if self._has_table() else None
        past = self._picked_round(self.table_pick, "차전" if plan else "라운드")
        rows = []
        for r in (comp.table if past is None else comp.table_at(past)) or []:
            pos = r["pos"]
            color = None
            if plan:
                if pos <= plan["direct"]:
                    color = _C_DIRECT
                elif pos <= plan["direct"] + plan["playoff"]:
                    color = _C_PLAYOFF
                else:
                    color = _C_OUT
            elif comp.done and pos == 1 and past is None:
                color = _C_GOLD
            rows.append([_item(pos, color=color),
                         _item(self._label(r["team"]), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                               color=color),
                         r["p"], r["w"], r["d"], r["l"], r["gf"], r["ga"], f"{r['gd']:+d}", _item(r["pts"], color=color), ""])
        _fill(self.stand_tbl, rows)
        # [2026-12-18] 최근 5경기 — 고른 라운드까지(지난 라운드 순위를 볼 때는 그 시점의 최근 5경기)
        form = comp.recent_form(past)
        for i, r in enumerate((comp.table if past is None else comp.table_at(past)) or []):
            self.stand_tbl.setCellWidget(i, 10, form_label(form.get(r["team"])))
        if plan:
            parts = []
            if plan["direct"]:
                parts.append(f"초록 = 1~{plan['direct']}위 토너먼트 직행")
            if plan["playoff"]:
                parts.append(f"주황 = {plan['direct'] + 1}~{plan['direct'] + plan['playoff']}위 플레이오프")
            if plan["direct"] + plan["playoff"] < len(comp.teams):
                parts.append("빨강 = 탈락")
            self.table_note.setText(" · ".join(parts) + f"  ·  팀당 {plan['games']}경기")
        else:
            self.table_note.setText("승점 → 득실차 → 다득점 → 승자승 → 승수")
        if past is not None:
            self.table_note.setText(f"{past}{'차전' if plan else '라운드'}까지의 순위  ·  " + self.table_note.text())

    def _fill_groups(self):
        comp = self.comp
        while self.groups_grid.count():
            it = self.groups_grid.takeAt(0)
            wd = it.widget()
            if wd is not None:
                wd.setParent(None)
                wd.deleteLater()
        plan = comp.opt["plan"]
        past = self._picked_round(self.groups_pick, "차전")
        for gi, g in enumerate(comp.groups):
            box = QFrame()
            box.setObjectName("box")
            bl = QVBoxLayout(box)
            lb = QLabel(g["name"])
            lb.setObjectName("title")
            bl.addWidget(lb)
            t = _table(["순위", "국가/팀", "승", "무", "패", "득실", "승점"], stretch_col=1)
            rows = []
            stage_over = bool(comp.rounds) and past is None
            for r in (g["table"] if past is None else comp.group_table_at(gi, past)):
                color = None
                if stage_over:
                    color = _C_OUT if r["team"] in comp.stage_out else _C_DIRECT
                elif r["pos"] <= plan["direct"]:
                    color = QColor("#ffffff")
                rows.append([_item(r["pos"], color=color),
                             _item(self._label(r["team"]), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                                   color=color),
                             r["w"], r["d"], r["l"], f"{r['gd']:+d}", _item(r["pts"], color=color)])
            _fill(t, rows)
            _fit_height(t)
            bl.addWidget(t)
            box.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
            self.groups_grid.addWidget(box, gi // 2, gi % 2, Qt.AlignmentFlag.AlignTop)
        self.groups_grid.setRowStretch((len(comp.groups) + 1) // 2, 1)

    def _fill_knockout(self):
        comp = self.comp
        po = [r for r in comp.rounds if self._is_pre_round(r["stage"])]
        if po:
            self.po_title.setText(self._pre_round_title())
            # [2026-12-12 신민용 리포트: "컵 예선 1라운드인데 1차전·2차전 표로 뜬다"] 단판 대회는 스코어 한 칸
            # (승부차기는 괄호), 2경기(챔스 플레이오프·2레그 컵)일 때만 1차전·2차전·합계 칸.
            two_leg = int(comp.opt.get("legs", 1)) == 2
            heads = (["단계", "홈(상위 시드)", "1차전", "2차전", "합계", "원정(하위 시드)", "진출"] if two_leg
                     else ["단계", "홈", "스코어", "원정", "진출"])
            if self.po_tbl.columnCount() != len(heads) or \
                    self.po_tbl.horizontalHeaderItem(2).text() != heads[2]:
                self.po_tbl.setColumnCount(len(heads))
                self.po_tbl.setHorizontalHeaderLabels(heads)
            rows = []
            for rd in po:
                for t in rd["ties"]:
                    legs = [comp.matches[n - 1] for n in t["legs"]]
                    win = self._label(t["winner"]) if t.get("winner") is not None else ""
                    hc = ac = None
                    if t.get("winner") is not None:     # [2026-12-12] 이긴 팀 파랑 · 진 팀 빨강
                        hc = _C_WIN if t["winner"] == t["home"] else _C_LOSE
                        ac = _C_WIN if t["winner"] == t["away"] else _C_LOSE
                    pso = f" (승부차기 {t['pso']})" if t.get("pso") else ""
                    if two_leg:
                        if len(legs) and legs[0].get("leg") == 1:      # 2레그: 1차전은 하위 시드 홈
                            l1 = f"{legs[0]['as']}-{legs[0]['hs']}"
                            l2 = f"{legs[1]['hs']}-{legs[1]['as']}" if len(legs) > 1 else ""
                            agg = f"{t['agg'][0]}-{t['agg'][1]}" if t.get("agg") and len(legs) == 2 else ""
                        else:
                            l1 = f"{legs[0]['hs']}-{legs[0]['as']}" if legs else ""
                            l2 = agg = ""
                        rows.append([rd["stage"], _item(self._label(t["home"]), color=hc), l1, l2, agg + pso,
                                     _item(self._label(t["away"]), color=ac), win])
                    else:
                        sc = (f"{legs[0]['hs']}-{legs[0]['as']}" + pso) if legs else ""
                        rows.append([rd["stage"], _item(self._label(t["home"]), color=hc), sc,
                                     _item(self._label(t["away"]), color=ac), win])
            _fill(self.po_tbl, rows)       # 자기 탭이라 높이 제한 없이 탭을 채운다(넘치면 스크롤)
        try:
            from ui.bracket_widget import BracketWidget
            ko = [r for r in comp.rounds if r["stage"] != "3·4위전" and not self._is_pre_round(r["stage"])]
            ko += [r for r in comp.rounds if r["stage"] == "3·4위전"]
            rounds = [self._bracket_round(r) for r in ko]
            bw = BracketWidget(rounds)
            self.bracket_scroll.setWidget(bw)
        except Exception as e:
            lb = QLabel(f"대진표를 그리지 못했습니다: {e}")
            self.bracket_scroll.setWidget(lb)

    def _pre_round_title(self):
        return "예선" if self.mode == "cup" else "플레이오프"

    @staticmethod
    def _is_pre_round(stage):
        """대진표(2의 거듭제곱 칸) 밖에 표로 보여 주는 단계 — 챔스 플레이오프, 컵 예선 라운드."""
        return stage == "플레이오프" or stage.startswith("예선")

    def _bracket_round(self, rd):
        comp = self.comp
        ms = []
        for t in rd["ties"]:
            home = comp.teams[t["home"]].label if t["home"] is not None else ""
            away = comp.teams[t["away"]].label if t["away"] is not None else ""
            legs = [comp.matches[n - 1] for n in t["legs"]]
            m = {"home": home, "away": away, "home_flag": "", "away_flag": "",
                 "hs": -1, "as_": -1, "winner": comp.teams[t["winner"]].label if t.get("winner") is not None else "",
                 "pso": t.get("pso") or "", "my_side": None}
            two_leg = (int(comp.opt.get("legs", 1)) == 2 and rd["stage"] not in ("결승", "3·4위전")
                       and not self._is_pre_round(rd["stage"]))
            if t.get("bye"):
                m["away"] = "(부전승)"
            elif two_leg and len(legs) < 2:
                # [2026-12-12] 아직 안 치른(또는 1차전만 치른) 2경기 대진 — 칸 모양은 그대로, 점수는 빈칸
                hn, an = m["home"], m["away"]
                m["legs"] = [{"label": "1차전", "home": an, "away": hn, "hs": -1, "as_": -1,
                              "home_mine": False, "away_mine": False},
                             {"label": "2차전", "home": hn, "away": an, "hs": -1, "as_": -1,
                              "home_mine": False, "away_mine": False}]
                if legs:
                    r = legs[0]
                    m["legs"][0].update(hs=r["hs"], as_=r["as"])
            elif len(legs) == 2 or (len(legs) == 1 and legs[0].get("leg") == 1):
                m["legs"] = []
                for r in legs:
                    m["legs"].append({"label": f"{r['leg']}차전", "home": comp.teams[r["home"]].label,
                                      "away": comp.teams[r["away"]].label, "hs": r["hs"], "as_": r["as"],
                                      "home_mine": False, "away_mine": False})
                if t.get("agg") and len(legs) == 2:
                    m["hs"], m["as_"] = t["agg"]
            elif legs:
                m["hs"], m["as_"] = legs[0]["hs"], legs[0]["as"]
            ms.append(m)
        return {"stage": rd["stage"], "matches": ms}

    def _fill_round_combo(self):
        comp = self.comp
        keep = self.round_combo.currentIndex()
        at_end = keep == self.round_combo.count() - 1
        # [2026-12-18 신민용 리포트: "팀을 골라 둔 채 라운드를 진행하면 '라운드별 보기'로 풀린다"] 라운드 목록을 다시
        # 채울 때 선택 변경 신호가 _on_round_combo(→ 라운드별 보기로 되돌림)를 불렀다 — 고른 팀을 먼저 읽고, 신호를 막은 채 채운다.
        tkeep = self.team_combo.currentData()
        self.round_combo.blockSignals(True)
        self.round_combo.clear()
        for label, nos in comp.round_log:
            self.round_combo.addItem(f"{label}  ({len(nos)}경기)")
        if self.round_combo.count():
            self.round_combo.setCurrentIndex(self.round_combo.count() - 1 if (at_end or keep < 0) else keep)
        self.round_combo.blockSignals(False)
        # 팀 목록 — 고른 팀은 유지(대회가 바뀌면 처음으로)
        self.team_combo.blockSignals(True)
        self.team_combo.clear()
        self.team_combo.addItem("— 라운드별 보기 —", None)
        for i, t in enumerate(comp.teams):
            self.team_combo.addItem(self._label(i), i)
        k = self.team_combo.findData(tkeep) if tkeep is not None else 0
        self.team_combo.setCurrentIndex(max(0, k))
        self.team_combo.blockSignals(False)
        self._fill_matches()

    def _on_round_combo(self, _i):
        """라운드를 고르면 라운드별 보기로 돌아간다."""
        if self.team_combo.currentIndex() > 0:
            self.team_combo.blockSignals(True)
            self.team_combo.setCurrentIndex(0)
            self.team_combo.blockSignals(False)
        self._fill_matches()

    def _on_team_combo(self, _i):
        self._fill_matches()

    @staticmethod
    def _match_winner(m):
        """이 경기의 승자 idx(무승부면 None) — 승부차기면 승부차기 승자."""
        if m["hs"] > m["as"]:
            return m["home"]
        if m["as"] > m["hs"]:
            return m["away"]
        if m.get("pso"):
            return m["home"] if m["pso_home_win"] else m["away"]
        return None

    def _fill_matches(self):
        comp = self.comp
        if comp is None:
            self.match_tbl.setRowCount(0)
            return
        team = self.team_combo.currentData() if self.team_combo.count() else None
        if team is not None:
            # [2026-12-12] 고른 팀의 1라운드부터 지금까지 전부
            nos = [m["no"] for m in comp.matches if team in (m["home"], m["away"])]
        else:
            idx = self.round_combo.currentIndex()
            if idx < 0 or idx >= len(comp.round_log):
                self.match_tbl.setRowCount(0)
                self.team_sum_lbl.setVisible(False)
                return
            _label, nos = comp.round_log[idx]
        rows = []
        w = d = l = gf = ga = 0
        for no in nos:
            m = comp.matches[no - 1]
            note = []
            if m.get("leg"):
                note.append(f"{m['leg']}차전")
            # [2026-12-12] 비고는 짧게 — 연장·중립·승부차기 승자 이름은 빼고 승부차기 점수만
            if m["pso"]:
                note.append(f"승부차기 {m['pso']}")
            # [2026-12-18] 부진으로 선발에서 뺀 인원 — 이름은 비고에 마우스를 올리면, 또는 경기 상세에서
            n_form = len(m.get("form_home") or []) + len(m.get("form_away") or [])
            if n_form:
                note.append(f"부진 제외 {n_form}")
            # [2026-12-12] 퇴장은 이름 없이 "팀 🟥 명수"만(선수별 내용은 경기 상세·카드 탭에서)
            if comp.card_rule is not None:
                red_ids = {x[2] for x in m.get("cards") or [] if x[3] == "red" and x[2] is not None}
                for side in ("home", "away"):
                    tm = comp.teams[m[side]]
                    n_red = sum(1 for pid in red_ids if pid in tm.players)
                    if n_red:
                        note.append(f"{tm.label} 🟥 {n_red}")
            stage = m["stage"].replace("조별리그 ", "")
            win = self._match_winner(m)
            hc = None if win is None else (_C_WIN if win == m["home"] else _C_LOSE)
            ac = None if win is None else (_C_WIN if win == m["away"] else _C_LOSE)
            note_it = _item(" · ".join(note), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            if n_form:
                note_it.setToolTip("\n".join(
                    f"{comp.teams[m[s]].label}: {comp.teams[m[s]].players[o]['name']} → {comp.teams[m[s]].players[i]['name']}"
                    for s in ("home", "away") for o, i in m.get("form_" + s) or []))
            rows.append([_item(stage, data=no),
                         _item(self._label(m["home"]), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                               color=hc),
                         _item(f"{m['hs']} - {m['as']}"),
                         _item(self._label(m["away"]), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                               color=ac),
                         note_it])
            if team is not None:
                mine, oth = (m["hs"], m["as"]) if m["home"] == team else (m["as"], m["hs"])
                gf += mine
                ga += oth
                if win == team:
                    w += 1
                elif win is None:
                    d += 1
                else:
                    l += 1
        _fill(self.match_tbl, rows)
        if team is not None:
            self.team_sum_lbl.setText(f"{self._label(team)} — {len(nos)}경기 {w}승 {d}무 {l}패 · "
                                      f"득점 {gf} 실점 {ga} (승부차기 승패는 승·패로 셈)")
            self.team_sum_lbl.setVisible(True)
        else:
            self.team_sum_lbl.setVisible(False)

    def _fill_cards(self):
        comp = self.comp
        self.card_rule_lbl.setText("이 대회 카드 규칙: " + C.rule_text(comp.card_rule)
                                   + "  ·  본 게임 선수 카드와는 따로 셉니다(이 대회 안에서만).")
        rows = []
        for r in comp.card_table():
            grey = None if r["alive"] else _C_GREY
            rows.append([_item(r["name"], Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, color=grey),
                         _item(self._label(r["team"]), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                               color=grey),
                         _item(r["position"], color=grey),
                         _item(r["acc"] or "", color=grey),
                         _item(f"{r['susp']}경기" if r["susp"] else "", color=_C_LOSE if r["susp"] else grey),
                         _item(r["yellow"] or "", color=grey), _item(r["red"] or "", color=grey)])
        _fill(self.card_tbl, rows)

    def _fill_leaders(self):
        lead = self.comp.leaders()

        def rows(lst, a, b):
            out = []
            for i, r in enumerate(lst, 1):
                if not r[a]:
                    break
                out.append([i, _item(r["name"], Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                            _item(r["team_label"], Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                            r[a], r[b], r["apps"]])
            return out
        _fill(self.goals_tbl, rows(lead["goals"], "goals", "assists"))
        _fill(self.assists_tbl, rows(lead["assists"], "assists", "goals"))

    def _fill_awards(self):
        comp = self.comp
        while self.awards_lay.count():
            it = self.awards_lay.takeAt(0)
            wd = it.widget()
            if wd is not None:
                wd.setParent(None)
                wd.deleteLater()
        a = comp.awards
        if comp.champion is not None:
            t3 = self._third_round()
            third = (t3["ties"][0].get("winner") if t3 else None)
            head = QLabel(f"🏆 우승 {self._label(comp.champion)}"
                          + (f"   ·   🥈 준우승 {self._label(comp.runner_up)}" if comp.runner_up is not None else "")
                          + (f"   ·   🥉 3위 {self._label(third)}" if third is not None else ""))
            head.setStyleSheet("color:#ffd700;font-size:16px;font-weight:bold;padding:4px;")
            self.awards_lay.addWidget(head)
        mvp_name = "🌟 골든볼 (대회 MVP)" if self.mode in ("cup", "champions", "worldcup") else "🌟 MVP"
        sections = ((mvp_name, a.get("mvp", []), ("평점", "rating"), ("골", "goals"), ("도움", "assists")),
                    ("⚽ 득점왕", a.get("top_scorers", [])[:5], ("골", "goals"), ("도움", "assists"), ("경기", "apps")),
                    ("🅰 도움왕", a.get("top_assists", [])[:5], ("도움", "assists"), ("골", "goals"), ("경기", "apps")),
                    ("🧤 골든글러브", a.get("golden_glove", []), ("클린시트", "clean_sheets"), ("실점", "conceded"),
                     ("평점", "rating")),
                    # [2026-12-18 신민용 요청] 무실점 다음에 차단(태클 성공+가로채기+슈팅 차단 — 명단 창 "차단"과 같은 값,
                    # 마우스를 올리면 세부·걷어내기·공중볼). 상 선정 기준은 그대로(점수 → 무실점).
                    ("🛡 올해의 수비수", a.get("defender", []), ("평점", "rating"), ("무실점", "def_cs"), ("차단", _BLOCK_COL),
                     ("골", "goals"), ("도움", "assists")),
                    ("🌱 영플레이어 (21세 이하)", a.get("young", []), ("평점", "rating"), ("나이", "age"), ("골", "goals")))
        grid = QGridLayout()
        for i, (title, lst, *cols) in enumerate(sections):
            box = QFrame()
            box.setObjectName("box")
            bl = QVBoxLayout(box)
            lb = QLabel(title)
            lb.setObjectName("title")
            bl.addWidget(lb)
            t = _table(["#", "선수", "팀", "포지션"] + [c[0] for c in cols], stretch_col=2)
            rows = []
            for k, r in enumerate(lst, 1):
                color = _C_GOLD if k == 1 else None
                rows.append([_item(k, color=color),
                             _item(r["name"], Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, color=color),
                             _item(r["team_label"], Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                             r["position"]] + [(block_item(r) if c[1] == _BLOCK_COL else r.get(c[1], "")) for c in cols])
            _fill(t, rows)
            _fit_height(t)
            bl.addWidget(t)
            grid.addWidget(box, i // 2, i % 2)
        holder = QWidget()
        holder.setLayout(grid)
        self.awards_lay.addWidget(holder)
        # 베스트 11
        box = QFrame()
        box.setObjectName("box")
        bl = QVBoxLayout(box)
        # [2026-12-18] 포메이션은 대회 결과로 정해진다(mode.competition._best_xi) — 예전 저장분은 4-3-3
        lb = QLabel(f"⭐ 베스트 11 ({a.get('best_xi_formation') or '4-3-3'})")
        lb.setObjectName("title")
        bl.addWidget(lb)
        t = _table(["자리", "선수", "팀", "주포", "평점", "골", "도움"], stretch_col=2)
        rows = []
        for r in a.get("best_xi", []):
            if r.get("id") is None:
                rows.append([r["xi_slot"], "-", "", "", "", "", ""])
            else:
                rows.append([r["xi_slot"], _item(r["name"], Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                             _item(r["team_label"], Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                             r["position"], r["rating"], r["goals"], r["assists"]])
        _fill(t, rows)
        _fit_height(t)
        bl.addWidget(t)
        self.awards_lay.addWidget(box)
        note = QLabel("MVP·올해의 수비수·베스트11 점수 = 평균 평점 + 팀 성적 가산(우승 +0.15 · 준우승 +0.08 · 4강 +0.04), "
                      "팀 경기 시간의 절반 이상 뛴 선수만. 올해의 수비수는 CB·LB·RB·LWB·RWB(무실점 = 60분 이상 뛴 "
                      "팀 무실점 경기). 영플레이어는 그 해 21세 이하·30% 이상. "
                      "베스트11 포메이션은 본 게임 대회 베스트11처럼 9개 중 그 대회 후보로 가장 잘 채워지는 것.")
        note.setObjectName("sub")
        note.setWordWrap(True)
        self.awards_lay.addWidget(note)
        self.awards_lay.addStretch(1)

    def _fill_friendly(self):
        """[2026-12-14 개편] 단판: 홈(또는 중립 첫 번째) 팀 기준 한 줄. 1차전·2차전: 두 경기 줄 + 합산·승자,
        득점·카드는 경기별로 나눠 보인다."""
        comp = self.comp
        if not comp.matches:
            return
        names = {}
        for t in comp.teams:
            for pid, p in t.players.items():
                names[pid] = p["name"]

        def _events(m):
            ev = []
            for mn, side, sid, aid, kind in m["goals"]:
                tag = {"pk": " (PK)", "og": " (자책골)"}.get(kind, "")
                a = f"  (도움 {names.get(aid, '')})" if aid is not None else ""
                team = self._label(m["home"] if side == "home" else m["away"])
                ev.append((_min_key(mn), f"{mn}'   {'🔴' if kind == 'og' else '⚽'} {names.get(sid, '?')}{tag}{a}   · {team}"))
            for mn, side, pid, kind in m["cards"]:
                team = self._label(m["home"] if side == "home" else m["away"])
                ev.append((_min_key(mn), f"{mn}'   {'🟨' if kind == 'yellow' else '🟥'} {names.get(pid, '?')}   · {team}"))
            ev.sort(key=lambda x: x[0])
            return [t for _k, t in ev]

        def _line(m):
            venue = "중립" if m.get("neutral") else f"{self._label(m['home'])} 홈"
            txt = f"{self._label(m['home'])}   {m['hs']} - {m['as']}   {self._label(m['away'])}"
            extra = f"  (연장, 90분 {m['hs90']}-{m['as90']})" if m["et"] else ""
            return txt, extra, venue

        two = len(comp.matches) >= 2 or comp.friendly_setup()[0] == 2
        btns = getattr(self, "friendly_detail_btns", [])
        if not two:
            m = comp.matches[0]
            txt, extra, venue = _line(m)
            if m["pso"]:
                w = self._label(m["home"] if m["pso_home_win"] else m["away"])
                extra += f"\n승부차기 {m['pso']} — {w} 승리"
            self.friendly_lbl.setText(f"{txt}{extra}")
            self.friendly_goals.setText("\n".join([f"── {venue} ──"] + (_events(m) or ["득점 없음"])))
            if btns:
                btns[0].setText("📋 경기 상세 보기")
                btns[0].setVisible(True)
                btns[1].setVisible(False)
            return
        lines, ev_lines = [], []
        for m in comp.matches:
            txt, extra, venue = _line(m)
            lines.append(f"{m.get('leg') or ''}차전   {txt}{extra}")
            ev = _events(m)
            ev_lines.append(f"── {m.get('leg') or ''}차전 ({venue}) ──")
            ev_lines.extend(ev or ["득점 없음"])
            out = [names.get(pid, "?") for pid in (m.get("out_home") or []) + (m.get("out_away") or [])]
            if out:
                ev_lines.append("출전정지: " + ", ".join(out))
            ev_lines.append("")
        last = comp.matches[-1]
        if last.get("leg") == 2:
            ag = last.get("agg") or (0, 0)
            ht, at = ag[0] + last["hs"], ag[1] + last["as"]
            res = f"합산  {self._label(last['home'])} {ht} - {at} {self._label(last['away'])}"
            if last["pso"]:
                w = self._label(last["home"] if last["pso_home_win"] else last["away"])
                res += f"\n승부차기 {last['pso']} — {w} 승리"
            elif comp.champion is not None:
                res += f"  — {self._label(comp.champion)} 승리"
            lines.append(res)
        self.friendly_lbl.setText("\n".join(lines))
        self.friendly_goals.setText("\n".join(ev_lines).rstrip())
        for k, b in enumerate(btns):
            b.setText(f"📋 {k + 1}차전 상세")
            b.setVisible(k < len(comp.matches))

    # ── 경기 상세 ──
    def _on_match_dbl(self, row, _col):
        it = self.match_tbl.item(row, 0)
        if it is None:
            return
        no = it.data(Qt.ItemDataRole.UserRole)
        if no:
            self._open_detail(int(no))

    def _open_detail(self, no):
        if self.comp is None or not (1 <= no <= len(self.comp.matches)):
            return
        try:
            from mode.match import detail_data
            from ui.match_detail_dialog import MatchDetailDialog
            data = detail_data(self.comp, no)
            dlg = MatchDetailDialog(data, self)
        except Exception as e:
            QMessageBox.warning(self, "게임 모드", f"경기 상세를 열지 못했습니다: {e}")
            return
        dlg.setWindowModality(Qt.WindowModality.NonModal)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        # [2026-12-12 신민용 요청: "경기 상세도 하나만 — 다른 경기를 누르면 이전 것 닫히고 그것"] 이전 창 자리에 띄운다.
        old = self._detail_win
        pos = None
        if old is not None and self._alive(old):
            try:
                pos = old.pos()
                old.close()
            except RuntimeError:
                pos = None
        self._detail_win = dlg
        dlg.show()
        if pos is not None:
            dlg.move(pos)
        dlg.raise_()

    @staticmethod
    def _alive(w):
        try:
            w.isVisible()
            return True
        except RuntimeError:
            return False