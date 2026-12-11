"""
ui/apply_window.py — [2026-07 신설] 직접 지원 (팀 검색 후 지원하기)

패시브 오퍼(오퍼/입단 창에서 자동으로 뜨는 목록)와 별개로, 플레이어가 직접
팀을 검색해서 골라 지원하는 능동적 채널. 무소속(첫 입단/계약종료·방출 후)
기간에만 열 수 있고, 시도 횟수가 제한된다(game_engine.DIRECT_APPLY_MAX).

성공하면 game_engine.apply_to_team()이 만든 오퍼 dict를 self.chosen에 담아
다이얼로그를 accept()로 닫는다 — 호출부(center_panel._do_join 등)는 기존
OfferWindow와 동일하게 `dlg.chosen`을 보고 join_team()을 호출하면 된다.
"""
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QComboBox,
    QPushButton, QTableWidget, QTableWidgetItem, QHeaderView
)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor

import world_browser as wb
from game_engine import (
    get_apply_attempts_left, get_apply_player_context, calc_apply_prob_with_context, direct_apply_view,
    direct_apply_scale, direct_apply_ceiling_ref, get_player,
    apply_to_team, DIRECT_APPLY_MAX, is_hard_mode,
)
from ui.center_panel import show_toast

STYLE = """
QDialog { background:#1e1e1e; color:#ccc; }
QLineEdit, QComboBox { background:#2a2a2a; color:#eee; border:1px solid #444;
                        border-radius:4px; padding:4px 6px; }
QTableWidget { background:#232323; color:#ddd; gridline-color:#3a3a3a;
               border:1px solid #333; }
QHeaderView::section { background:#2a2a2a; color:#aaa; border:none; padding:4px; }
#applyBtn { background:#2a6a2a; color:white; border:none; border-radius:4px;
            padding:8px 18px; font-size:13px; font-weight:bold; }
#applyBtn:hover { background:#3a8a3a; }
#applyBtn:disabled { background:#333; color:#555; }
#attemptsLbl { color:#ffcc00; font-size:13px; font-weight:bold; }
#hintLbl { color:#888; font-size:11px; }
"""

# 확률 구간별 표시 라벨/색상.
_PROB_BANDS = [
    (0.70, "🟢 유력", "#3ad13a"),
    (0.40, "🟡 가능성 있음", "#e0c030"),
    (0.15, "🟠 쉽지 않음", "#e08030"),
    (0.0,  "🔴 거의 불가능", "#e04040"),
]


def _prob_label(prob: float, blocked, scale: float = 1.0):
    """[2026-09 확장, 신민용 리포트 17번] blocked가 이제 사유 문자열이다
    (game_engine.calc_apply_prob_with_context 참고) — "full"은 로스터 정원
    마감, 그 외 참(예전 True / "talent")은 재능 미달. 둘은 플레이어가
    취할 행동이 완전히 달라서(정원은 기다리면 열리고, 재능은 성장해야
    한다) 라벨을 구분해줘야 한다."""
    if blocked == "full":
        return "⛔ 정원 마감 (불가)", "#888888"
    if blocked == "youth_age":    # [2026-11-18] 산하팀은 19세까지만 지원
        return "⛔ 유스 입단 연령 초과 (불가)", "#888888"
    if blocked == "youth":        # [2026-11-18] 유스 오퍼 자격(모구단 하한·산하팀 재능·역할) 미달
        return "⛔ 유스 자격 미달 (불가)", "#888888"
    if blocked == "age_min":      # [2026-11-19 MY_AGE16_RULES] 16세 미만은 성인팀 불가(뛰어난 선수만 자국 산하팀)
        return "⛔ 16세부터 입단 가능 (불가)", "#888888"
    if blocked == "age_foreign":  # [2026-11-19 MY_AGE16_RULES] 16세 미만 해외 산하팀 불가
        return "⛔ 16세 미만 해외 입단 불가", "#888888"
    if blocked == "youth_lower":  # [2026-11-21] 산하팀은 같은 구단 중 가장 낮은 리그 팀부터
        return "⛔ 하위 유스팀부터 지원 (불가)", "#888888"
    if blocked == "applied":      # [2026-11-18] 같은 구단은 한 지원 기간에 1번
        return "⛔ 이미 지원함 (이번 기간)", "#888888"
    # [2026-12-06] 리그 밖 유스팀(U-15·U-18·U-21) 직접 지원 막힘 사유
    if blocked == "youth_pro":
        return "⛔ 프로 경력 있음 — 유스 불가", "#888888"
    if blocked == "youth_mine":
        return "⛔ 현재 소속 유스팀", "#888888"
    if blocked == "youth_grace":
        return "⛔ 해체 예정 유스팀 (불가)", "#888888"
    if blocked == "youth_closed":
        return "⛔ 해체된 유스팀", "#888888"
    if blocked == "youth_foreign_u15":   # [2026-12-11 변경] U-15 해외는 그 유스팀 같은 나이대 중앙보다 잘해야 지원 가능
        return "⛔ U-15 해외는 그 팀 동나이 중앙 이상만", "#888888"
    if blocked == "youth_scope":
        return "⛔ 해외 유스 영입 안 하는 구단", "#888888"
    if blocked:
        return "⛔ 재능 부족 (불가)", "#888888"
    # [2026-11-18, DIRECT_APPLY_HARDER] 첫 입단 단계는 확률이 배율만큼 낮아졌으니 구간도 같은 배율로(28% / 16% / 6%) —
    # scale = game_engine.direct_apply_scale(ctx)(커리어 중 FA는 1.0 → 기존 구간).
    for th, label, color in _PROB_BANDS:
        if prob >= th * scale:
            return label, color
    return _PROB_BANDS[-1][1], _PROB_BANDS[-1][2]


# [2026-11-21 신설, 신민용 리포트: "팀 검색할 때 렉 너무 심하다"] 이름 검색은 search_teams가 최대 500팀을 돌려주는데
# 팀마다 성공 확률 계산(DB 조회 여러 번)을 해서 한 번에 1초 가까이 걸렸고, 글자 하나 칠 때마다 그걸 다시 했다.
# ① 입력이 멈춘 뒤 한 번만 검색(_SEARCH_DEBOUNCE_MS) ② 표시는 앞쪽 _MAX_SHOW_ROWS팀까지(정확 일치 > 접두 일치 > 이름순이라
# 찾는 팀은 앞에 온다 — 더 넓으면 국가·부 필터로 좁힌다) ③ 창이 열려 있는 동안 팀별 확률을 캐시(지원하면 비움).
_SEARCH_DEBOUNCE_MS = 300


def _tier_text(r):
    """[2026-12-06] "부" 칸 — 리그 밖 유스팀은 리그가 없으므로 "유스 (모구단 N부)"."""
    if r.get("is_virtual"):
        return f"유스 (모구단 {r['tier']}부)"
    return f"{r['tier']}부"
_MAX_SHOW_ROWS = 100


class ApplyWindow(QDialog):
    def __init__(self, lang="ko", parent=None):
        super().__init__(parent)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setWindowTitle("🔎 직접 지원")
        # [2026-12-06 신민용 요청: "유스 필터를 넣어도 검색창이 작아지지 말고 창을 넓혀서"] 유스 필터 칸만큼 창을 넓힌다
        # (720 → 860) — 검색창 비율(3 : 콤보 1씩)은 그대로라 검색창 실제 폭이 예전보다 좁아지지 않는다.
        self.setMinimumSize(860, 520)
        self.setStyleSheet(STYLE)
        self.lang = lang
        self.chosen = None
        self._rows = []          # 현재 검색 결과 (search_teams 반환값)
        self._selected_team_id = None
        self._selected_team_name = None
        self._team_info_wins = []  # [2026-08 신설] "📊 최근 성적"으로 띄운 창들 — GC 방지용 보관
        self._ctx = None           # [2026-11-21] 선수측 계산 캐시(창 열린 동안 동일 — 지원 후 비움)
        self._view_cache = {}      # [2026-11-21] {team_id: (prob, blocked)}
        self._youth_mode = False   # [2026-12-06] 유스 필터(유스팀만) — 켜면 world_browser.search_youth_teams
        # [2026-08 신설, 난이도 시스템] 어려움 난이도는 "누가 강팀인지" 알
        # 수 없어야 하므로(신민용 확정) 평균OVR 컬럼과 OVR 정렬 필터를
        # 뺀다 — 부(1부/2부)·국가등급(S/A/B..)·이름검색은 그대로 유지
        # (이건 강함의 정확한 수치가 아니라 리그 소속·국가 수준일 뿐이라
        # 문제없다고 확정됨).
        self._hard = is_hard_mode()
        self._build()
        self._do_search()

    def _build(self):
        root = QVBoxLayout(self)

        top = QHBoxLayout()
        self.attempts_lbl = QLabel()
        self.attempts_lbl.setObjectName("attemptsLbl")
        top.addWidget(self.attempts_lbl)
        top.addStretch()
        self.count_lbl = QLabel()   # [2026-11-21] 결과가 표시 상한보다 많을 때 안내
        self.count_lbl.setObjectName("hintLbl")
        top.addWidget(self.count_lbl)
        root.addLayout(top)

        hint = QLabel("팀을 검색해서 원하는 곳에 직접 지원해보세요. "
                      "무리한 도전일수록 성공 확률이 낮아지지만 완전히 불가능하진 않습니다.")
        hint.setObjectName("hintLbl")
        hint.setWordWrap(True)
        root.addWidget(hint)
        # [2026-12-06 DIRECT_APPLY_CEILING] 직접 지원 기준선 안내 — 첫 입단 단계에서만 보인다.
        self.ceil_lbl = QLabel()
        self.ceil_lbl.setObjectName("hintLbl")
        self.ceil_lbl.setWordWrap(True)
        self.ceil_lbl.setStyleSheet("color:#c9a35a;")
        root.addWidget(self.ceil_lbl)

        search_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("팀명 · 리그명 · 국가명 검색")
        # [2026-11-21] 글자마다 검색하지 않고 입력이 멈추면 한 번만(_SEARCH_DEBOUNCE_MS).
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(_SEARCH_DEBOUNCE_MS)
        self._search_timer.timeout.connect(self._do_search)
        self.search_edit.textChanged.connect(lambda *_: self._search_timer.start())
        search_row.addWidget(self.search_edit, 3)

        self.grade_combo = QComboBox()
        self.grade_combo.addItem("전체 등급", None)
        for g in ["SS", "S", "A", "B", "C", "D", "E", "F"]:
            self.grade_combo.addItem(g, g)
        self.grade_combo.currentIndexChanged.connect(self._on_grade_changed)
        search_row.addWidget(self.grade_combo, 1)

        # [2026-07 추가] 국가 필터 — 등급 하나 골라도 그 등급 나라가 여러 개
        # 나와서(예: S급이면 스페인·독일·프랑스·이탈리아·브라질) 특정 나라
        # 하나로 더 좁히고 싶을 때를 위함. 등급을 바꾸면 그 등급에 속한
        # 나라만 이 드롭다운에 다시 채워진다(전체 200여 개국을 매번 다
        # 보여주면 오히려 찾기 불편해서).
        self.country_combo = QComboBox()
        self._refresh_country_options(grade=None)
        self.country_combo.currentIndexChanged.connect(self._do_search)
        search_row.addWidget(self.country_combo, 1)

        # [2026-07 추가] 부수(tier) 필터 — 예전엔 검색어 없이 훑어보면 1부
        # 팀만 잔뜩 보이고 하위리그는 사실상 안 보였다(1부 팀 수가 워낙
        # 많아 LIMIT을 다 채워버림). 현실엔 3부·5부에 직접 지원하는 경우도
        # 흔하니, 원하는 부수를 콕 집어 볼 수 있게 한다.
        self.tier_combo = QComboBox()
        self.tier_combo.addItem("전체 부", None)
        for t in range(1, wb.list_max_tier() + 1):
            self.tier_combo.addItem(f"{t}부", t)
        self.tier_combo.currentIndexChanged.connect(self._do_search)
        search_row.addWidget(self.tier_combo, 1)

        # [2026-12-06 신설, 신민용 요청: "부수와 정렬 필터 사이에 유스 필터 — 구단의 B팀이랑 U-18 이런 팀들이 뜨게, 지금 있는
        # 유스팀만"] 켜면 리그 소속 산하팀(B·C팀)과 리그 밖 유스팀(내 나이 단계 U-15·U-18·U-21)만 — 폐쇄된 유스팀은 안 뜨고
        # 승강으로 새로 생긴 유스팀은 뜬다(world_browser.search_youth_teams). 부·등급·국가는 리그 밖 유스면 모구단 기준.
        # [2026-12-11 신민용 요청: "드롭다운을 눌러 두 번 고르는 게 비효율적 — 기본은 꺼짐, 누르면 녹색으로 켜지고 유스팀만"]
        # 기록실 팀 검색의 "유스" 버튼과 같은 모양의 켜고 끄는 버튼. 꺼짐 = 예전 "유스 OFF", 켜짐 = 예전 "유스팀만".
        self.youth_btn = QPushButton("유스")
        self.youth_btn.setCheckable(True)
        self.youth_btn.setChecked(False)
        self.youth_btn.setAutoDefault(False)
        self.youth_btn.setDefault(False)
        self.youth_btn.setStyleSheet(
            "QPushButton{background:#2a2a2a;color:#888;border:1px solid #3a3a3a;"
            "border-radius:4px;padding:4px 10px;font-size:11px;}"
            "QPushButton:checked{background:#0d3d1a;color:#00cc44;border-color:#00cc44;}")
        self.youth_btn.setToolTip("꺼짐(기본): 유스팀 제외\n"
                                  "켜짐: 구단의 B·C팀(리그 소속)과 U-15·U-18·U-21 유스팀(리그 없음)만\n"
                                  "해체된 유스팀은 뜨지 않습니다")
        self.youth_btn.toggled.connect(self._do_search)
        search_row.addWidget(self.youth_btn)

        # [2026-08 신설, 신민용 리포트: "부수 표시 옆에 평균OVR 오름차순/
        # 내림차순 필터 만들어줘"] 기본값은 기존 동작 그대로 무작위 셔플
        # (부수가 고르게 섞여 나옴) — 오름/내림차순을 고르면 world_browser.
        # search_teams가 그 기준으로 SQL ORDER BY까지 걸어서 실제 상/하위
        # N팀을 반환한다(무작위 30팀 안에서 다시 정렬하는 게 아님).
        # [2026-08 수정, 난이도 시스템] 어려움 난이도에서는 이 콤보 자체를
        # 만들지 않는다 — OVR 정렬이 있으면 그 자체로 "누가 강팀인지"가
        # 드러나 버리기 때문(신민용 확정).
        self.sort_combo = QComboBox()
        self.sort_combo.addItem("정렬: 무작위", None)
        self.sort_combo.addItem("평균OVR ▲ 오름차순", "ovr_asc")
        self.sort_combo.addItem("평균OVR ▼ 내림차순", "ovr_desc")
        self.sort_combo.currentIndexChanged.connect(self._do_search)
        if not self._hard:
            search_row.addWidget(self.sort_combo, 1)
        root.addLayout(search_row)

        self.table = QTableWidget()
        # [2026-08 수정, 난이도 시스템] 어려움 난이도는 "평균OVR" 컬럼에
        # 이어 "성공 가능성"도 뺀다(신민용 재확인: "지원 가능성도 결국
        # OVR 격차로 계산된 값이라 안 뜨는 게 맞다") — ⛔ 지원 불가
        # 표시조차 "이 팀이 나보다 훨씬 강하다"는 정보가 되므로 예외 없이
        # 뺀다. 6열→4열(국가/팀/부/등급만).
        if self._hard:
            self.table.setColumnCount(4)
            self.table.setHorizontalHeaderLabels(["국가", "팀", "부", "등급"])
        else:
            self.table.setColumnCount(6)
            self.table.setHorizontalHeaderLabels(
                ["국가", "팀", "부", "등급", "평균OVR", "성공 가능성"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._on_select)
        root.addWidget(self.table, 1)

        bottom = QHBoxLayout()
        self.detail_lbl = QLabel("팀을 선택하세요")
        bottom.addWidget(self.detail_lbl, 1)
        # [2026-08 신설, 신민용 요청: "입단/오퍼 창이 떠 있는 동안에도 다른
        # 창(팀 성적 등)을 열어서 비교하고 싶다"] 이 창도 OfferWindow에서
        # exec()로 열리는 자식 다이얼로그라 그 문제를 똑같이 겪는다 —
        # 선택된 팀의 세계 기록실을 비모달로 띄우는 버튼을 추가한다.
        self.info_btn = QPushButton("📊 최근 성적")
        self.info_btn.setEnabled(False)
        self.info_btn.clicked.connect(self._open_team_info)
        bottom.addWidget(self.info_btn)
        self.apply_btn = QPushButton("🔎 이 팀에 지원하기")
        self.apply_btn.setObjectName("applyBtn")
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self._do_apply)
        bottom.addWidget(self.apply_btn)
        root.addLayout(bottom)

        close_row = QHBoxLayout()
        close_row.addStretch()
        self.close_btn = QPushButton("닫기")
        self.close_btn.clicked.connect(self.reject)
        close_row.addWidget(self.close_btn)
        root.addLayout(close_row)

        self._refresh_attempts()

    def _refresh_country_options(self, grade):
        """등급이 바뀔 때마다 그 등급에 속한 나라만 국가 드롭다운에 다시 채운다.
        직전에 골라둔 나라가 새 목록에도 있으면 선택을 유지한다."""
        prev_id = self.country_combo.currentData() if self.country_combo.count() else None
        self.country_combo.blockSignals(True)
        self.country_combo.clear()
        self.country_combo.addItem("전체 국가", None)
        try:
            from military_service import is_military_country as _is_mil
        except Exception:
            _is_mil = lambda _n: False
        for c in wb.list_countries(grade=grade):
            # [2026-10] 군대는 직접 지원 대상이 아니다(입대는 오퍼 창 맨 위 군팀 카드로만) — 국가 목록에서도 뺀다.
            if _is_mil(c.get("name")):
                continue
            # [2026-11-21 신민용 요청] 국기 이모지 없이 국가명만(윈도우에선 "🇪🇸"가 글자로 보여 지저분함).
            self.country_combo.addItem(c["name"], c["id"])
        idx = self.country_combo.findData(prev_id)
        self.country_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.country_combo.blockSignals(False)

    def _open_team_info(self):
        """[2026-08 신설] 선택된 팀의 세계 기록실(연도별 성적/수상)을
        이 창을 닫지 않고 별도 비모달 창으로 띄운다 — offer_window.py의
        동명 메서드와 동일 패턴."""
        tid, tname = self._selected_team_id, self._selected_team_name
        if tid is None:
            return
        # [2026-12-06] 리그 밖 유스팀은 기록실에 따로 팀 화면이 없다 — 모구단 기록을 연다.
        _r = next((x for x in self._rows if x["id"] == tid), None)
        if _r and _r.get("is_virtual") and _r.get("parent_id"):
            tid, tname = _r["parent_id"], _r.get("parent_name") or tname
        for w in self._team_info_wins:
            if getattr(w, "_info_team_id", None) == tid:
                w.raise_(); w.activateWindow()
                return
        from ui.world_browser_window import WorldBrowserWindow
        win = WorldBrowserWindow(self)
        win._info_team_id = tid
        win.tabs.setCurrentIndex(1)          # "🏟 팀 검색" 탭
        win._show_team_detail(tid, tname)
        self._team_info_wins.append(win)

        def _cleanup(*_a, w=win):
            if w in self._team_info_wins:
                self._team_info_wins.remove(w)
        win.finished.connect(_cleanup)
        win.show()
        win.raise_(); win.activateWindow()

    def _on_grade_changed(self, *_):
        self._refresh_country_options(grade=self.grade_combo.currentData())
        self._do_search()

    def _refresh_ceiling(self):
        """[2026-12-06 DIRECT_APPLY_CEILING] 기준선 안내 문구 — 첫 입단 단계가 아니거나 스위치가 꺼지면 숨긴다."""
        if self._ctx is None:
            self._ctx = get_apply_player_context()
        ref, why = direct_apply_ceiling_ref(self._ctx)
        if ref is None:
            self.ceil_lbl.setVisible(False)
            return
        self.ceil_lbl.setVisible(True)
        if self._hard:
            self.ceil_lbl.setText("📏 직접 지원은 받은 오퍼보다 낮은 곳에 가는 길입니다 — 받은 오퍼 팀(또는 내 실력)보다 강한 팀은 "
                                  "성공 확률이 크게 떨어집니다.")
            return
        src = "받은 오퍼 중 가장 강한 팀" if why == "offer" else "내 OVR"
        self.ceil_lbl.setText(f"📏 직접 지원 기준선 {ref:.1f} ({src}) — 평균OVR이 이보다 높은 팀은 3 높을 때마다 "
                              f"성공 확률이 절반으로 떨어집니다. 유스팀(리그 없음)은 그 팀 안 내 실력으로 판정합니다.")

    def _refresh_attempts(self):
        left = get_apply_attempts_left()
        self.attempts_lbl.setText(f"남은 직접 지원 횟수: {left} / {DIRECT_APPLY_MAX}")
        if left <= 0:
            self.apply_btn.setEnabled(False)
            self.search_edit.setEnabled(False)
            self.grade_combo.setEnabled(False)

    def _do_search(self, *_):
        self._search_timer.stop()
        name_query = self.search_edit.text().strip() or None
        grade = self.grade_combo.currentData()
        country_id = self.country_combo.currentData()
        tier = self.tier_combo.currentData()
        sort = self.sort_combo.currentData()
        self._youth_mode = bool(self.youth_btn.isChecked())
        self._refresh_ceiling()
        if self._youth_mode:
            _p = get_player() or {}
            self._rows = wb.search_youth_teams(name_query=name_query, grade=grade, country_id=country_id, tier=tier,
                                               sort=sort, limit=30, exclude_military=True, age=_p.get("age"),
                                               with_ovr=not self._hard)
            _n = len(self._rows)
            if _n > _MAX_SHOW_ROWS:
                self._rows = self._rows[:_MAX_SHOW_ROWS]
                self.count_lbl.setText(f"검색 결과 {_n}팀 중 {_MAX_SHOW_ROWS}팀 표시 — 국가·부 필터로 좁혀 보세요")
            else:
                self.count_lbl.setText("")
            self._populate_table()
            return
        # [2026-10 신민용 확정: "다른 나라 국민도 군대에 직접 지원이 된다 — 막아라. 군대는 대한민국
        # 국민만, 오퍼든 입단이든 위에 뜨는 선택지로만 입단"] 직접 지원 목록에서 군팀을 아예 뺀다
        # (대한민국 국민도 마찬가지 — 입대는 오퍼 창 맨 위 군팀 카드로만 한다).
        self._rows = wb.search_teams(name_query=name_query, grade=grade, country_id=country_id,
                                      tier=tier, sort=sort, limit=30, exclude_military=True)
        _n = len(self._rows)
        if _n > _MAX_SHOW_ROWS:
            self._rows = self._rows[:_MAX_SHOW_ROWS]
            self.count_lbl.setText(f"검색 결과 {_n}팀 중 {_MAX_SHOW_ROWS}팀 표시 — 국가·부 필터로 좁혀 보세요")
        else:
            self.count_lbl.setText("")
        self._populate_table()

    def _view(self, team_id):
        """[2026-11-21] 팀별 (확률, 막힘 사유, 배율) — 창이 열린 동안 캐시."""
        if self._ctx is None:
            self._ctx = get_apply_player_context()
        v = self._view_cache.get(team_id)
        if v is None:
            v = self._view_cache[team_id] = direct_apply_view(team_id, self._ctx)
        return v[0], v[1], direct_apply_scale(self._ctx)

    def _populate_table(self):
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(self._rows))
        for i, r in enumerate(self._rows):
            if self._hard:
                vals = [
                    r["country"], r["name"],
                    _tier_text(r), r["grade"],
                ]
                prob_col = None
            else:
                avg_ovr = r.get("avg_ovr") or 0
                prob, blocked, _sc = self._view(r["id"])
                label, color = _prob_label(prob, blocked, _sc)
                vals = [
                    r["country"], r["name"],
                    _tier_text(r), r["grade"],
                    f"{avg_ovr:.1f}", label,
                ]
                prob_col = 5
            for j, v in enumerate(vals):
                item = QTableWidgetItem(v)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if prob_col is not None and j == prob_col:
                    item.setForeground(QColor(color))
                item.setData(Qt.ItemDataRole.UserRole, r["id"])
                self.table.setItem(i, j, item)
        self.table.setUpdatesEnabled(True)
        self.table.clearSelection()
        self._selected_team_id = None
        self._selected_team_name = None
        self.detail_lbl.setText("팀을 선택하세요")
        self.apply_btn.setEnabled(False)

    def _on_select(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            self._selected_team_id = None
            self._selected_team_name = None
            self.apply_btn.setEnabled(False)
            self.info_btn.setEnabled(False)
            return
        idx = rows[0].row()
        r = self._rows[idx]
        self._selected_team_id = r["id"]
        self._selected_team_name = r["name"]
        self.info_btn.setEnabled(True)
        # [2026-08 수정, 난이도 시스템] 어려움 난이도는 성공 가능성을
        # 아예 계산해서 보여주지 않는다 — 현실처럼 "일단 지원해봐야 아는"
        # 상태로 둔다(신민용 확정).
        if self._hard:
            self.detail_lbl.setText(f"{r['name']} ({r['country']}, {_tier_text(r)})")
        else:
            prob, blocked, _sc = self._view(r["id"])
            label, _ = _prob_label(prob, blocked, _sc)
            self.detail_lbl.setText(f"{r['name']} ({r['country']}, {r['grade']}급 {_tier_text(r)}) "
                                     f"— 예상 성공 가능성: {label} (약 {prob*100:.0f}%)")
        self.apply_btn.setEnabled(get_apply_attempts_left() > 0)

    def _do_apply(self):
        if self._selected_team_id is None:
            return
        team_name = next((r["name"] for r in self._rows if r["id"] == self._selected_team_id), "그 팀")
        success, prob, offer = apply_to_team(self._selected_team_id)
        self._ctx = None              # [2026-11-21] 지원하면 "이미 지원함"·남은 횟수가 바뀌므로 캐시를 비운다
        self._view_cache.clear()
        self._refresh_attempts()

        if success and offer:
            self.chosen = offer
            if offer.get("contract_kind") == "vyouth":   # [2026-12-06] 유스팀 — 협상 없이 입단 카드만 추가된다
                show_toast(self, f"🎉 {team_name} 지원 성공! 오퍼 창에 유스 입단 카드가 추가됐습니다.", "#3ad13a", 2000)
            else:
                show_toast(self, f"🎉 {team_name} 지원 성공! 협상을 진행합니다.", "#3ad13a", 2000)
            self.accept()
            return

        left = get_apply_attempts_left()
        if left <= 0:
            # [2026-07 수정] 클릭해서 닫아야 하는 QMessageBox 대신, 다른 토스트처럼
            # 0.5초만 표시되고 자동으로 사라지는 짧은 알림으로 교체(신민용 요청).
            show_toast(self, f"😢 {team_name} 지원 결렬 — 직접 지원 시도를 모두 사용했습니다",
                       "#cc4400", 500)
            QTimer.singleShot(500, self.reject)
        else:
            # [2026-08 수정, 난이도 시스템] 어려움 난이도는 결과 통보에도
            # 정확한 확률(%)을 남기지 않는다 — 실패했다는 사실만 안다.
            if self._hard:
                show_toast(self, f"😢 {team_name} 지원 결렬", "#e04040", 2200)
            else:
                show_toast(self, f"😢 {team_name} 지원 결렬 (성공확률 {prob*100:.0f}%였습니다)",
                           "#e04040", 2200)
            # 같은 팀 재지원은 의미 없으니(결과 이미 소비) 다시 선택하도록 유도.
            self.table.clearSelection()
            self._selected_team_id = None
            self.apply_btn.setEnabled(False)
            self._populate_table()