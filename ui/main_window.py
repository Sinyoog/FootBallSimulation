"""
ui/main_window.py
"""
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QLabel, QPushButton, QFrame, QSplitter, QScrollArea
)
from PyQt6.QtCore import Qt

from game_engine import get_player, get_state, fmt_money, get_difficulty
from constants import SEASON_PHASES

# [2026-09 신설] 상단 표시줄용 난이도 한글/영문 라벨 — start_screen.py의
# 쉬움/보통/어려움 표기와 동일하게 맞춘다.
_DIFF_LABELS = {
    "easy":   ("쉬움",   "Easy"),
    "normal": ("보통",   "Normal"),
    "hard":   ("어려움", "Hard"),
}

# [2026-11-27] 상단 칸 순서 — "_k"로 끝나는 칸은 뒤 값이 무엇인지 알려 주는 설명 칸(회색)
_TOP_CELL_KEYS = ("diff_k", "diff", "year_k", "year", "season_k", "season", "phase", "age_k", "age",
                  "nat_k", "nat", "name_k", "name", "team_k", "team",
                  "assets_k", "assets", "salary_k", "salary")

STYLE = """
QMainWindow, QWidget { background-color: #1a1a1a; color: #e0e0e0;
    font-family: 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif; }
#topBar { background-color: #111111; border-bottom: 1px solid #2a2a2a; }
#topInfo { color: #00cc44; font-size: 13px; font-weight: bold; }
#topGrid { background-color: #161616; border: 1px solid #3a3a3a; border-radius: 4px; }
#topCell, #topKey { color: #00cc44; font-size: 13px; font-weight: bold;
           background: transparent; padding: 0px 10px; }
#topKey  { color: #9aa0a6; font-size: 12px; }
#topSep  { background-color: #3a3a3a; border: none; }
#topBtn  { background-color: #2a2a2a; color: #00cc44;
           border: 1px solid #3a3a3a; border-radius: 4px;
           padding: 2px 10px; font-size: 12px; }
#topBtn:hover { background-color: #3a3a3a; }
QScrollArea { border: none; background-color: #1a1a1a; }
QScrollBar:vertical { background: #1a1a1a; width: 6px; }
QScrollBar::handle:vertical { background: #3a3a3a; border-radius: 3px; }
QSplitter::handle { background-color: #2a2a2a; }
"""



def _game_confirm(parent, title: str, message: str) -> bool:
    # [2026-08 버그수정, 신민용 리포트: "국가 선택이든 뭐든, 확인 버튼
    # 눌러서 창 닫히면 흰 창이 우다다닥 떴다가 한번에 사라진다"] 지난
    # 시도들(다이얼로그 순서 조정, WaitCursor 등)은 전부 헛다리였다 —
    # 진짜 원인은 이 앱의 QDialog(self)/QDialog(parent) 생성부 전체가
    # (center_panel.py 7곳, formation_widget.py의 PlayerStatPopup —
    # 선수 클릭할 때마다 뜨는 가장 빈번한 팝업, 이 파일과
    # retire_window.py의 공용 헬퍼까지) dlg.exec() 이후 한 번도
    # deleteLater()를 안 불렀다는 것 — Qt 객체 소멸을 파이썬 GC에게
    # 통째로 맡긴 셈이다. 참조 순환(시그널 연결이 dlg↔버튼↔람다를 서로
    # 물고 있음) 때문에 단순 참조카운트로는 안 지워지고 GC 사이클이 돌
    # 때까지 미뤄지는데, 그 사이클이 한 번에 여러 개를 몰아서 정리하면
    # 그때마다 각 다이얼로그의 네이티브 창이 파괴되면서 잠깐씩
    # 깜빡이다 한꺼번에 사라지는 것으로 보인다 — "여러 개가 우다다닥
    # 나왔다 한번에 사라진다"는 목격담과 정확히 일치. dlg.exec()
    # 직후 deleteLater()를 명시로 호출해 즉시(다음 이벤트 루프 틱)
    # 파괴되도록 고친다.
    from PyQt6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton
    from PyQt6.QtCore import Qt
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setFixedWidth(320)
    dlg.setStyleSheet("""
        QDialog { background:#1a1a2e; border:1px solid #333; }
        QLabel  { color:#e0e0e0; font-size:13px; padding:8px; }
        QPushButton { padding:8px 28px; border-radius:4px; font-size:13px; font-weight:bold; }
    """)
    lay = QVBoxLayout(dlg); lay.setSpacing(16); lay.setContentsMargins(20,20,20,16)
    lbl = QLabel(message); lbl.setWordWrap(True)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lay.addWidget(lbl)
    btn_row = QHBoxLayout(); btn_row.setSpacing(12)
    yes = QPushButton("✅ 확인"); no = QPushButton("❌ 취소")
    yes.setStyleSheet("background:#005522;color:white;")
    no.setStyleSheet("background:#440000;color:white;")
    btn_row.addWidget(yes); btn_row.addWidget(no)
    lay.addLayout(btn_row)
    result = [False]
    yes.clicked.connect(lambda: (result.__setitem__(0,True), dlg.accept()))
    no.clicked.connect(dlg.reject)
    dlg.exec()
    dlg.deleteLater()
    return result[0]


def _game_warning(parent, title: str, message: str):
    from PyQt6.QtWidgets import QDialog, QVBoxLayout, QPushButton, QLabel
    from PyQt6.QtCore import Qt
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setFixedWidth(280)
    dlg.setStyleSheet("""
        QDialog { background:#1a1a2e; border:1px solid #555; }
        QLabel  { color:#ffcc44; font-size:13px; padding:8px; }
        QPushButton { padding:7px 32px; border-radius:4px; font-size:13px;
                      background:#333; color:white; font-weight:bold; }
    """)
    lay = QVBoxLayout(dlg); lay.setSpacing(12); lay.setContentsMargins(20,20,20,16)
    lbl = QLabel(f"⚠  {message}"); lbl.setWordWrap(True)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lay.addWidget(lbl)
    ok = QPushButton("확인")
    ok.clicked.connect(dlg.accept)
    lay.addWidget(ok, alignment=Qt.AlignmentFlag.AlignCenter)
    dlg.exec()
    dlg.deleteLater()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.lang = "ko"
        self.setWindowTitle("축구 선수 커리어 시뮬레이션")
        self.setMinimumSize(1280, 720)
        self.setStyleSheet(STYLE)
        self._build()
        # [2026-12-19 가문 7단계] 가족 기능 이전 세이브도 불러오자마자 가족 상자가 보이게 — 플레이어 가족 행이
        # 없으면 한 번 만든다(가족 표에만 기록, AI 세계·게임 난수 무관. 새 게임은 이미 있어 아무것도 안 함).
        try:
            import family as _family
            from database import get_conn as _gc
            _fc = _gc()
            if _family.ensure_player_root(_fc) is not None:
                _fc.commit()
        except Exception as _fe:
            print(f"[가문] 가족 행 확인 오류: {_fe}")
        self.refresh_all()

    # ── 빌드 ──────────────────────────────────────

    def _build(self):
        root = QWidget()
        self.setCentralWidget(root)
        vlay = QVBoxLayout(root)
        vlay.setContentsMargins(0,0,0,0)
        vlay.setSpacing(0)

        # 상단 바
        self.top_bar = self._make_top_bar()
        vlay.addWidget(self.top_bar)

        # 3패널
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(2)

        from ui.player_panel  import PlayerPanel
        from ui.center_panel  import CenterPanel
        from ui.log_panel     import LogPanel

        self.player_panel = PlayerPanel(self)
        self.center_panel = CenterPanel(self)
        self.log_panel    = LogPanel(self)

        def scroll(w, minw, maxw):
            s = QScrollArea()
            s.setWidgetResizable(True)
            s.setWidget(w)
            s.setMinimumWidth(minw)
            s.setMaximumWidth(maxw)
            return s

        # 좌측 선수 패널: 박스 레이아웃 + 복수국적/긴 팀명 등 긴 텍스트를 수용하도록
        #   최소/최대폭을 넉넉히. (글자가 길면 이 범위 안에서 스플리터로 넓힐 수 있음)
        # [2026-11-13 변경, 신민용 요청: "플레이어 패널이 약간 잘릴 때가 있다 — 좌측 화면(패널 폭)을 지금 뜬
        #   내용이 다 보이는 폭에 맞춰라(최대로 늘린 폭이 기준이 아니라)"] 폭을 _fit_left_panel이 내용 폭으로
        #   정한다(패널을 갱신하거나 탭을 바꿀 때마다). 창을 키워도 좌측은 늘어나지 않고 가운데가 받는다.
        self._left_scroll = scroll(self.player_panel, 250, 380)
        self._left_fit_w = 0
        splitter.addWidget(self._left_scroll)
        splitter.addWidget(scroll(self.center_panel, 400, 9999))
        splitter.addWidget(scroll(self.log_panel,    240, 340))
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 5)
        splitter.setStretchFactor(2, 3)

        vlay.addWidget(splitter)

    def _fit_left_panel(self):
        """[2026-11-13 신설] 좌측 선수 패널 폭 = 지금 보이는 내용이 잘리지 않는 폭(내용의 sizeHint + 세로
        스크롤바·테두리). 250px 아래로는 안 줄이고, 화면을 지나치게 먹지 않게 560px에서 자른다(그보다 긴
        내용은 예전처럼 줄바꿈·가로 스크롤). 폭이 바뀔 때만 다시 정한다."""
        s = getattr(self, "_left_scroll", None)
        if s is None:
            return
        try:
            pp = self.player_panel
            if pp.layout() is not None:
                pp.layout().activate()
            need = max(pp.sizeHint().width(), pp.minimumSizeHint().width())
            need += s.verticalScrollBar().sizeHint().width() + 2 * s.frameWidth() + 2
            need = max(250, min(560, need))
            if abs(need - self._left_fit_w) <= 2:
                return
            self._left_fit_w = need
            s.setMinimumWidth(need)
            s.setMaximumWidth(need)
        except RuntimeError:
            pass

    def _make_top_bar(self):
        bar = QFrame()
        bar.setObjectName("topBar")
        bar.setFixedHeight(40)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(10,0,10,0)

        # [2026-11-27 변경, 신민용 요청: "메인 화면 좌측 위 '쉬움 | 1991년 …' 한 줄을 그리드로 감싸서 깔끔하게"]
        # 테두리 상자 안 칸들 — 설명 칸(회색: 난이도·연도·시즌·나이·국적·이름·소속·재산·연봉) 뒤에 값 칸(초록):
        # 난이도 | 쉬움 | 연도 | 1991 | 시즌 | 6시즌 1주차 | 비시즌 | 나이 | 20세 | 국적 | 라이베리아 | 이름 | … |
        # (소속 | 팀) | 재산 | 0원 | 연봉 | 0원. 칸 사이는 1px 세로 구분선(따로 만든 선이라 글꼴·스타일과 무관하게 보인다).
        # 칸은 한 번만 만들고 _update_top이 글자만 바꾼다.
        self.top_grid = QFrame()
        self.top_grid.setObjectName("topGrid")
        self.top_grid.setFixedHeight(28)
        g = QHBoxLayout(self.top_grid)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(0)
        self._top_cells = {}
        self._top_seps = {}
        for i, key in enumerate(_TOP_CELL_KEYS):
            if i:
                sep = QFrame()
                sep.setObjectName("topSep")
                sep.setFixedWidth(1)
                g.addWidget(sep)
                self._top_seps[key] = sep
            c = QLabel("")
            c.setObjectName("topKey" if key.endswith("_k") else "topCell")
            c.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if key == "nat":
                c.setTextFormat(Qt.TextFormat.RichText)
            if key == "assets":
                c.installEventFilter(self)   # [2026-12-19] 쉬움 모드 재산 추가(_open_asset_cheat)
            g.addWidget(c)
            self._top_cells[key] = c
        lay.addWidget(self.top_grid)
        self.top_label = self.top_grid   # 예전 이름으로 쓰던 곳이 있어도 깨지지 않게
        lay.addStretch()

        self.lang_btn = QPushButton("EN")
        self.lang_btn.setObjectName("topBtn")
        self.lang_btn.setFixedSize(40,28)
        self.lang_btn.clicked.connect(self._toggle_lang)
        lay.addWidget(self.lang_btn)

        career_btn = QPushButton("📋 지금까지")
        career_btn.setObjectName("topBtn")
        career_btn.setFixedHeight(28)
        career_btn.clicked.connect(self._show_career)
        lay.addWidget(career_btn)

        return bar

    # ── 갱신 ──────────────────────────────────────

    def refresh_all(self):
        # [2026-08 버그수정, 신민용 리포트: "오퍼든 입단이든 국가대표든
        # 뭐든 창이 뜨면 흰 작은 창이 깜빡인다"] 국가대표 발탁 다이얼로그는
        # "닫히기 전에 다음 모달을 또 여는" 중첩 타이밍이 원인이라 그
        # 지점만 따로 고쳤지만(QTimer.singleShot), 오퍼/입단 등 다른 흐름은
        # 그 패턴이 아니라 단순히 "다이얼로그가 막 닫힌 직후 refresh_all()
        # 이 무거운 작업(일정 창 13탭 재구성 등)을 곧바로 동기 실행"하는
        # 구조였다 — 즉 다이얼로그가 실제로 화면에서 사라지는 페인트
        # 이벤트가 처리되기도 전에 다음 무거운 작업이 이어져서, 그 동안
        # OS가 "응답 없음"으로 보고 유령 창을 잠깐 띄우는 것으로 보인다.
        # refresh_all()은 다이얼로그가 닫힌 뒤 거의 모든 흐름(오퍼 수락/
        # 입단/국가대표 확정 등)이 공통으로 부르는 지점이라, 여기 맨 앞에서
        # 한 번 이벤트 루프에 제어권을 돌려주면(processEvents) 밀린 페인트/
        # 창닫힘 이벤트부터 먼저 처리되고 나서 무거운 갱신이 시작된다 —
        # 개별 다이얼로그 호출부를 하나하나 찾아 고치는 대신 한 곳에서
        # 공통으로 막는다. advance_days의 매일/매주 반복 호출(hot path)은
        # 그대로 두되(성능 이슈로 이미 세심하게 조율된 구간), 여기 진입
        # 시점의 processEvents() 자체는 대기 이벤트가 없으면 사실상 즉시
        # 반환되어 그 경로 성능에 미치는 영향은 미미하다.
        # [2026-10 병역 시스템 7단계] 시즌 전환 뒤 병역 안내: 강제 입대 알림(X로 닫아도 이미
        # 입대 처리됨), 그리고 미필 20세 이상이면 새 시즌마다 입대 여부를 묻는다(오퍼 0건이어도).
        try:
            from game_engine import pop_military_notices, reserve_my_player_enlistment
            from PyQt6.QtWidgets import QMessageBox
            for _kind, _payload in pop_military_notices():
                if _kind == "forced":
                    QMessageBox.information(self, "🪖 강제 입대", _payload)
                elif _kind == "retire":
                    # [2026-10] 복무 중 예약한 은퇴 — 제대 처리 뒤 은퇴 창으로(확인 창 생략)
                    QMessageBox.information(self, "🏁 은퇴", _payload)
                    self.center_panel._open_retire_window()
                elif _kind == "toast":
                    from ui.center_panel import show_toast
                    show_toast(self, _payload, color="#556b2f", duration=1000)
                elif _kind == "choice":
                    _box = QMessageBox(self)
                    _box.setWindowTitle("🪖 입대 안내")
                    _box.setText("이번 시즌이 끝나면 입대할 수 있습니다. 입대할 부대를 고르세요.\n"
                                 "(복무 2년 · 연봉 0원 · 31세가 되는 해에는 강제 입대)")
                    _btns = {}
                    for _t in _payload:
                        _b = _box.addButton(f"🪖 {_t['team_name']} ({'1부' if _t.get('tier') == 1 else '2부'})",
                                            QMessageBox.ButtonRole.AcceptRole)
                        _btns[_b] = _t["team_id"]
                    _box.addButton("이번엔 안 감", QMessageBox.ButtonRole.RejectRole)
                    _box.exec()
                    _sel = _btns.get(_box.clickedButton())
                    if _sel:
                        reserve_my_player_enlistment(_sel)
        except Exception:
            pass
        from PyQt6.QtWidgets import QApplication
        import time as _time_dbg
        _t0 = _time_dbg.perf_counter()
        print(f"[GHOST-DEBUG] refresh_all() 진입 {_t0:.3f}")
        QApplication.processEvents()
        print(f"[GHOST-DEBUG] processEvents() 완료, 소요 {(_time_dbg.perf_counter()-_t0)*1000:.1f}ms")
        _t1 = _time_dbg.perf_counter()
        self.refresh_light(_sched=False)
        print(f"[GHOST-DEBUG] refresh_light() 완료, 소요 {(_time_dbg.perf_counter()-_t1)*1000:.1f}ms")
        # 진행(NEXT DAY) 직후 열려 있는 보조 창들을 함께 갱신한다.
        #   - 순위표 창은 이미 refresh_light()에서 매일 갱신되므로 여기선
        #     일정 창만 추가로 갱신한다(묶음/1주 끝에만 — 13개 탭 동기
        #     렌더링 비용이 있어 매일 부르면 안 됨).
        #   - 창이 닫혔거나 파괴됐으면 조용히 건너뛴다(비용 0).
        _t2 = _time_dbg.perf_counter()
        self._refresh_aux_window("_schedule_win")
        print(f"[GHOST-DEBUG] _refresh_aux_window(일정창) 완료, 소요 {(_time_dbg.perf_counter()-_t2)*1000:.1f}ms")
        print(f"[GHOST-DEBUG] refresh_all() 전체 종료, 총 소요 {(_time_dbg.perf_counter()-_t0)*1000:.1f}ms")

    def refresh_light(self, _sched=True):
        """[2026-08 신설, 신민용 리포트: "하루씩 진행이 1주씩보다 더 렉걸린다"]
        [2026-08 수정, 신민용 리포트: "순위표가 하루씩 모드에서 실시간
        반영이 안 됨"] 하루씩(스텝) 모드에서 묶음(7일) 도중 매일 부르기
        위한 갱신 — 순위표 창은 매일, 일정 창은 묶음(1주) 끝에만.

        원인 재실측 결과: 애초에 순위표 창(get_league_standings())은
        실제 세이브 50팀 리그 기준 1.5~4.5ms로 원래도 가벼웠다 —
        "0.1~0.5s+"라던 예전 추정은 부정확했다. 진짜 무거운 쪽은 일정
        창(_schedule_win) 하나였다 — 13개 탭(내경기/전체일정/국제대회
        예선·본선/챔스/컵대회 등)을 매번 동기적으로 다 그리는 고정비용이
        실측 0.05초 이상으로 이미 별도 진단된 바 있다(관련 계측 코드가
        ui/schedule_window.py._fill_tabs()에 남아있음). 하루씩 모드가
        1주씩보다 느렸던 진짜 원인은 이 일정 창 갱신을 매일 반복한
        것이었다 — 순위표는 애초에 범인이 아니었다.

        그래서 "일정 창/순위표 창을 묶어서 둘 다 주 1회만" 갱신하던
        기존 방식을 풀어, 순위표만 따로 매일 갱신한다(가벼우니 매일
        갱신해도 체감 렉이 없다) — 일정 창은 여전히 묶음 끝(refresh_all,
        bundle_done=True)에만 갱신해 렉 재발을 막는다.

        날짜/진행률(center_panel의 phase 라벨·요일 콤보 표시)·선수
        패널·로그는 하루하루 실제로 바뀌므로 step_mode 중에도 매일
        갱신해야 화면이 밀리지 않는다."""
        self._update_top()
        self.player_panel.refresh()
        from PyQt6.QtCore import QTimer as _QT_fit
        _QT_fit.singleShot(0, self._fit_left_panel)   # [2026-11-13] 좌측 폭을 내용에 맞춘다
        self.center_panel.refresh()
        self.log_panel.refresh()
        # [2026-08 신설] 순위표만 매일 갱신 — _refresh_aux_window가 창이
        # 닫혀있으면 알아서 스킵하므로(비용 0), 열려있을 때만 실제로
        # get_league_standings()가 매일 다시 도는 구조다(1.5~4.5ms 수준).
        self._refresh_aux_window("_standings_win")
        self._refresh_aux_window("_myteam_win")      # [2026-12] 우리팀 창도 매일(열려 있을 때만)
        self._refresh_aux_window("_family_win")      # [2026-12-19 가문 7단계] 가족 창도(열려 있을 때만)
        # [2026-10 버그수정, 신민용 리포트: "1일 진행으로 했을 때 16강 진행하고 8강이 일정에
        # 뜨는데, 경기 일정에 16강 결과가 안 보이고 나중에 다 끝나야 적용돼 — 승강 플레이오프 등
        # 다른 토너먼트도 그렇고, 나갔다 들어오면 적용된다"] 원인: 하루씩 모드에선 일정 창을
        # 묶음 끝(refresh_all)에만 갱신했고, 창의 5초 폴링 타이머는 매일 진행 때마다 멈췄다가
        # 다시 시작(start=카운트 처음부터)되므로 5초 안에 다음 날을 누르면 한 번도 돌지 않았다.
        # 일정 창은 2026-09 2단 구조 개편 이후 "지금 고른 대분류 하나"의 탭(2~4개)만 다시 그려
        # 매일 갱신해도 가볍다 — 날짜가 실제로 바뀌었을 때만(_poll_refresh의 시그니처 비교)
        # 다시 그린다. refresh_all()은 바로 뒤에 일정 창을 무조건 refresh()하므로 여기선 건너뛴다.
        if _sched:
            self._refresh_aux_window("_schedule_win", poll=True)

    def _refresh_aux_window(self, attr, poll=False):
        """center_panel 에 보관된 보조 창(attr) 이 열려 있으면 refresh() 한다.
        닫힘/파괴된 창이면 핸들을 비워 둔다."""
        win = getattr(self.center_panel, attr, None)
        if win is None:
            return
        try:
            if win.isVisible():
                if poll and hasattr(win, "_poll_refresh"):
                    win._poll_refresh()
                else:
                    win.refresh()
        except RuntimeError:
            # 닫기/파괴된 QDialog 접근 → 핸들 정리
            setattr(self.center_panel, attr, None)
        except Exception:
            pass

    def _nationality_html(self, p):
        """[2026-11-27 변경, 신민용 요청] 상단 국적 칸 — A매치 국적이 정해졌으면(intl_committed) 그 나라를 지금처럼
        금색 굵게 + ★, 정해지기 전에는 고향(맨 처음 국적 = nationality)을 다른 칸과 같은 색으로. 국기 이모지는 빼고
        나라 이름만(윈도에서 국기 이모지가 "LR"처럼 글자로 보였다)."""
        committed = (p.get("intl_committed", "") or "")
        nats = [p.get(k, "") or "" for k in ("nationality", "nationality2", "nationality3")]
        if committed and committed in nats:
            return (f"<span style='font-size:15px; font-weight:bold; color:#ffd24d'>"
                    f"{committed}★</span>")
        home = nats[0] or next((n for n in nats if n), "")
        return home

    def _update_top(self):
        p  = get_player()
        st = get_state()
        if not p or not st:
            return

        year   = st["current_year"]
        week   = st["current_week"]
        season = st["current_season"]
        try:
            from game_engine import my_league_first_week as _mlfw
            _fw = _mlfw(p)
        except Exception:
            _fw = None
        phase  = _phase_label(week, self.lang, _fw)

        # [2026-09 신설] 년도 앞에 현재 난이도, "N시즌 M주차"와 시즌 표시 사이에 나이 — 년생(생년)은 노출하지 않고 나이만.
        diff_idx   = 0 if self.lang == "ko" else 1
        diff_label = _DIFF_LABELS.get(get_difficulty(p), _DIFF_LABELS["easy"])[diff_idx]
        team_name = ""
        if p.get("current_team_id"):
            from database import get_conn
            conn = get_conn()
            row = conn.execute("SELECT name FROM teams WHERE id=?",
                               (p["current_team_id"],)).fetchone()
            conn.close()
            if row:
                team_name = row["name"]
        ko = self.lang == "ko"
        vals = {
            "diff_k": "난이도" if ko else "Difficulty", "diff": diff_label,
            "year_k": "연도" if ko else "Year", "year": str(year),
            "season_k": "시즌" if ko else "Season",
            "season": f"{season}시즌 {week}주차" if ko else f"S{season} W{week}",
            "phase": phase,
            "age_k": "나이" if ko else "Age", "age": f"{p['age']}세" if ko else str(p["age"]),
            "nat_k": "국적" if ko else "Nation", "nat": self._nationality_html(p),
            "name_k": "이름" if ko else "Name", "name": p["name"],
            "team_k": "소속" if ko else "Club", "team": team_name,
            "assets_k": "재산" if ko else "Assets", "assets": fmt_money(p.get("total_assets", 0)),
            "salary_k": "연봉" if ko else "Salary", "salary": fmt_money(p.get("salary", 0)),
        }
        # [2026-12-19 신민용 요청] 쉬움 모드에서는 재산 칸을 파란색으로 — 누르면 재산 추가 창
        _ac = self._top_cells.get("assets")
        if _ac is not None:
            _easy = get_difficulty(p) == "easy"
            self._asset_cheat_on = _easy
            _ac.setStyleSheet("color:#4ea3ff;" if _easy else "")
            _ac.setCursor(Qt.CursorShape.PointingHandCursor if _easy else Qt.CursorShape.ArrowCursor)
            _ac.setToolTip("쉬움 모드: 누르면 재산을 추가할 수 있습니다" if _easy else "")
        for key, cell in self._top_cells.items():
            # 값이 비면(소속팀 없음 등) 설명 칸까지 같이 숨긴다
            base = key[:-2] if key.endswith("_k") else key
            show = bool(vals.get(base, ""))
            cell.setText(vals.get(key, ""))
            cell.setVisible(show)
            sep = self._top_seps.get(key)
            if sep is not None:
                sep.setVisible(show)

    # ── 액션 ──────────────────────────────────────

    def eventFilter(self, obj, ev):
        from PyQt6.QtCore import QEvent
        if (ev.type() == QEvent.Type.MouseButtonRelease and getattr(self, "_asset_cheat_on", False)
                and obj is getattr(self, "_top_cells", {}).get("assets")
                and ev.button() == Qt.MouseButton.LeftButton):
            self._open_asset_cheat()
            return True
        return super().eventFilter(obj, ev)

    def _open_asset_cheat(self):
        """[2026-12-19 신설, 신민용 요청] 쉬움 모드 전용 — 재산 추가 창. 금액 + 단위(만원·억원·조원·경원)를 넣으면
        추가 후 재산을 미리 보여주고, 추가를 누르면 game_engine.add_assets_cheat로 더한다(쉬움이 아니면 거기서도 막힌다)."""
        from PyQt6.QtWidgets import QDialog, QLineEdit, QComboBox, QMessageBox
        from game_engine import add_assets_cheat, is_easy_mode, ASSET_CHEAT_MAX_K
        p = get_player()
        if not p or not is_easy_mode(p):
            return
        units = (("만원", 10 ** 4), ("억원", 10 ** 8), ("조원", 10 ** 12), ("경원", 10 ** 16))
        dlg = QDialog(self)
        dlg.setWindowTitle("재산 추가 (쉬움 모드)")
        dlg.setMinimumWidth(360)
        dlg.setStyleSheet("QDialog{background:#1e1e1e;} QLabel{color:#cccccc;font-size:12px;}"
                          "QLineEdit,QComboBox{background:#2a2a2a;color:#ffffff;border:1px solid #444;"
                          "border-radius:3px;padding:3px 6px;font-size:13px;}"
                          "QPushButton{background:#2a2a2a;color:#cccccc;border:1px solid #444;border-radius:4px;"
                          "padding:4px 14px;} QPushButton:hover{background:#383838;}"
                          "QPushButton:disabled{color:#555555;}")
        v = QVBoxLayout(dlg)
        cur_k = int(p.get("total_assets", 0) or 0)
        v.addWidget(QLabel(f"지금 재산: {fmt_money(cur_k)}"))
        row = QHBoxLayout()
        ed = QLineEdit()
        ed.setPlaceholderText("더할 금액 (예: 100, 2.5)")
        unit = QComboBox()
        for name, _m in units:
            unit.addItem(name)
        unit.setCurrentIndex(1)
        row.addWidget(ed, 1)
        row.addWidget(unit)
        v.addLayout(row)
        preview = QLabel("")
        preview.setStyleSheet("color:#4ea3ff;font-weight:bold;")
        v.addWidget(preview)
        brow = QHBoxLayout()
        ok = QPushButton("추가")
        no = QPushButton("취소")
        brow.addStretch(1)
        brow.addWidget(ok)
        brow.addWidget(no)
        v.addLayout(brow)
        amt = [0]

        def _upd(*_a):
            txt = ed.text().strip().replace(",", "")
            try:
                val = float(txt) if txt else 0.0
            except ValueError:
                val = -1.0
            if val != val or val in (float("inf"), float("-inf")):
                val = -1.0
            k = int(round(val * units[unit.currentIndex()][1] / 1000)) if val > 0 else 0
            if val < 0:
                preview.setText("숫자만 넣어 주세요")
            elif k <= 0:
                preview.setText("")
            else:
                new_k = min(cur_k + k, ASSET_CHEAT_MAX_K)
                preview.setText(f"+{fmt_money(new_k - cur_k)}  →  추가 후 {fmt_money(new_k)}"
                                + ("  (상한)" if cur_k + k > ASSET_CHEAT_MAX_K else ""))
            amt[0] = k
            ok.setEnabled(k > 0 and cur_k < ASSET_CHEAT_MAX_K)

        ed.textChanged.connect(_upd)
        unit.currentIndexChanged.connect(_upd)
        ed.returnPressed.connect(lambda: ok.isEnabled() and dlg.accept())
        ok.clicked.connect(dlg.accept)
        no.clicked.connect(dlg.reject)
        _upd()
        res = dlg.exec()
        dlg.deleteLater()
        if res != QDialog.DialogCode.Accepted or amt[0] <= 0:
            return
        done, _added, info = add_assets_cheat(amt[0])
        if not done:
            QMessageBox.information(self, "재산 추가", str(info))
            return
        self.refresh_light(_sched=False)

    def _toggle_lang(self):
        self.lang = "en" if self.lang == "ko" else "ko"
        self.lang_btn.setText("KO" if self.lang == "en" else "EN")
        from game_engine import update_player
        update_player(language=self.lang)
        self.refresh_all()

    def _show_career(self):
        # [2026-08 신설, 신민용 요청: "같은 종류의 창은 하나만"]
        if getattr(self, "_career_win", None) is not None:
            self._career_win.raise_(); self._career_win.activateWindow()
            return
        from ui.career_window import CareerWindow
        self._career_win = CareerWindow(self.lang, self)

        def _clear_career(*_a):
            self._career_win = None
        self._career_win.finished.connect(_clear_career)
        self._career_win.show()

    def go_to_start(self):
        """데이터 초기화 후 현재 창을 시작 화면 UI로 완전 교체.
        [2026-08 버그수정, 신민용 리포트: "은퇴 후 '시작 화면으로'를 누르면
        진행률 창도 없이 5초 정도 멈춘다"] reset_game_data()가
        _regenerate_ai_players(전세계 선수단 재생성, ~5초)를 포함하게 된
        뒤로 이 호출도 같이 느려졌는데, 여기선 아직 새 선수단이 필요
        없다(그냥 시작 메뉴로 돌아갈 뿐) — skip_ai_regen=True로 그 부분만
        건너뛴다. 실제 재생성은 사용자가 "새 게임"→"생성"/"랜덤 생성"을
        누르는 시점에 NewPlayerDialog._regenerate_world_with_progress가
        진행률 창과 함께 정식으로 수행한다."""
        from database import reset_game_data
        reset_game_data(skip_ai_regen=True)
        self._show_start_ui()

    def _show_start_ui(self):
        """현재 MainWindow 안에 StartScreen UI를 직접 그림."""
        from PyQt6.QtWidgets import (
            QWidget, QVBoxLayout, QLabel, QPushButton, QDialog,
            QMessageBox, QApplication
        )
        from PyQt6.QtGui import QFont
        from PyQt6.QtCore import Qt
        from database import reset_game_data, get_conn
        from game_engine import get_player
        from constants import GAME_START_YEAR, PLAYER_START_AGE

        DARK_STYLE = """
        QWidget { background-color: #1a1a1a; color: #e0e0e0;
                  font-family: 'Malgun Gothic', sans-serif; }
        QPushButton {
            background-color: #2a6a2a; color: white;
            border: none; border-radius: 6px; padding: 10px 20px;
            font-size: 14px; font-weight: bold; }
        QPushButton:hover  { background-color: #3a8a3a; }
        QPushButton:disabled { background-color: #333333; color: #666666; }
        QPushButton#danger { background-color: #6a1a1a; }
        QPushButton#danger:hover { background-color: #8a2a2a; }
        QPushButton#gray   { background-color: #3a3a3a; }
        QPushButton#gray:hover { background-color: #4a4a4a; }
        """

        root = QWidget()
        root.setStyleSheet(DARK_STYLE)
        lay = QVBoxLayout(root)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(16)

        ico = QLabel("⚽")
        ico.setFont(QFont("Arial", 40))
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(ico)

        title = QLabel("축구 선수 커리어 시뮬레이션")
        title.setFont(QFont("Malgun Gothic", 22, QFont.Weight.Bold))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("color: #00cc44;")
        lay.addWidget(title)

        sub = QLabel(f"{GAME_START_YEAR}년, {PLAYER_START_AGE}살의 당신. 전설이 되어보세요.")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setStyleSheet("color: #888888; font-size: 13px;")
        lay.addWidget(sub)
        lay.addSpacing(20)

        new_btn = QPushButton("새 게임")
        new_btn.setFixedWidth(200)
        lay.addWidget(new_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        cont_btn = QPushButton("이어하기")
        cont_btn.setObjectName("gray")
        cont_btn.setFixedWidth(200)
        p = get_player()
        cont_btn.setEnabled(p is not None)
        lay.addWidget(cont_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        quit_btn = QPushButton("종료")
        quit_btn.setObjectName("danger")
        quit_btn.setFixedWidth(200)
        quit_btn.clicked.connect(self.close)
        lay.addWidget(quit_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        self.setCentralWidget(root)
        if hasattr(self, 'top_bar'):
            self.top_bar.hide()
        # [버그수정] 게임 화면(showMaximized 상태)에서 넘어올 때 최대화 플래그가
        #   안 풀려서 창이 좌측 위에 눌려붙고, 드래그하면 최대화 크기로
        #   복원돼버리는 문제. 최대화 해제 → 크기 조정 → 화면 중앙 배치 순서로 처리.
        self.showNormal()
        self.setMinimumSize(500, 400)
        self.resize(600, 450)
        screen = self.screen() if self.screen() else QApplication.primaryScreen()
        geo = screen.availableGeometry()
        self.move(geo.center().x() - self.width() // 2,
                  geo.center().y() - self.height() // 2)

        def do_new_game():
            # [2026-08 수정, 신민용 요청: "진행률 창은 새 게임 버튼이 아니라
            # '생성'/'랜덤 생성'을 누른 후에 떠야 하고, 새 게임 누르는
            # 시점엔 바가 안 보여야 한다"] reset_game_data()를 여기서
            # 더 이상 부르지 않는다 — NewPlayerDialog의 "생성"/"랜덤 생성"
            # 버튼을 눌렀을 때(_regenerate_world_with_progress) 진행률
            # 창과 함께 실행된다. start_screen.py의 StartScreen._new_game()과
            # 완전히 동일한 패턴.
            if not _game_confirm(self, "새 게임", "기존 저장 데이터가 삭제됩니다.\n계속하시겠습니까?"):
                return
            from ui.start_screen import NewPlayerDialog
            dlg = NewPlayerDialog(self)
            if dlg.exec():
                self._rebuild_main()

        def do_continue():
            self._rebuild_main()

        new_btn.clicked.connect(do_new_game)
        cont_btn.clicked.connect(do_continue)

    def _rebuild_main(self):
        """게임 창 UI를 다시 빌드해서 게임 화면으로 전환."""
        self.lang = "ko"
        self.setMinimumSize(1280, 720)
        self.resize(1280, 720)
        self._build()
        self.refresh_all()
        # 게임 화면은 기본 전체화면(최대화)으로 — 좌측/중앙/우측 패널이 넓게 보이도록.
        self.showMaximized()

    def closeEvent(self, event):
        # [최적화] 인메모리 라이브 DB를 쓰는 경우, 앱 종료 시 마지막으로
        # 한 번 더 game.db에 백업해서 마지막 자동저장(4주 주기) 이후 진행분이
        # 유실되지 않게 한다.
        # [2026-08 수정, 신민용 리포트: "진행 버튼 누를 때 4주마다 멈춘다"]
        # 게임 진행 중 자동저장을 백그라운드 스레드(flush_to_disk_async)로
        # 옮기면서, 앱을 닫는 바로 그 순간 그 백그라운드 백업이 아직 안
        # 끝났을 수 있다 — 같은 임시파일(game.db.tmp)에 두 저장이 동시에
        # 접근하는 걸 막기 위해, 먼저 진행 중인 백업을 기다린 뒤 마지막
        # 동기 저장을 한 번 더 실행해 최신 상태를 확실히 남긴다.
        # [2026-09 신설, 히스토리 writer 불변식 5] 진행 중이던 자동저장
        # (이미 그 안에서 history_drain을 먼저 함)을 기다린 뒤, 그 사이
        # 새로 쌓였을 수 있는 history task까지 한 번 더 마저 비우고, 그
        # 다음에야 마지막 동기 main 저장을 한다 — main이 hist보다 앞서지
        # 않는다는 불변식을 종료 시점에도 그대로 지킨다. drain이 실패하면
        # (히스토리 워커 오류) 이번 종료 시 최종 저장은 건너뛴다 — main만
        # 먼저 저장해버리면 main이 hist보다 앞서가는 상태가 되므로, 최후의
        # 자동저장 시점 그대로 남기는 쪽이 더 안전하다(앱 종료 자체는
        # 막지 않는다).
        import time
        t0, note = time.perf_counter(), "저장 실패"      # [2026-12-23] 끄는 시간 로그용(main._log_close)
        try:
            # [2026-12-22 신민용 승인] 위 순서(자동저장 대기 → 기록 큐 비우기 → 마지막 저장)는 save_session 안에 그대로 있고,
            # 마지막으로 저장한 뒤 바뀐 것이 없으면 저장만 건너뛴다.
            from database import save_session
            # [2026-09 신설, 신민용 리포트: "끌 때 데이터가 많으면 시간이
            # 걸린다"] 여기 도달한 시점엔 위 wait_for_pending_flush()로
            # 진행 중이던 자동저장까지 이미 다 끝났고, 앱이 닫히는 중이라
            # 더 이상 게임 진행 스레드가 같은 DB를 건드리지 않는다 —
            # final=True로 자동저장용 청크(sleep 누적) 백업을 건너뛰고
            # 한 번에 저장한다(database.flush_to_disk 참고).
            note = "저장함" if save_session() else "바뀐 것이 없어 저장 안 함"
        except Exception as e:
            print(f"[저장] 종료 저장 실패(마지막 자동저장까지 남음): {e!r}")
        try:
            from PyQt6.QtWidgets import QApplication
            QApplication.instance()._close_info = (time.perf_counter() - t0, note)
        except Exception:
            pass
        event.accept()


# ── 유틸 ──────────────────────────────────────────────────────

def _phase_label(week, lang, first_week=None):
    """[2026-07 수정, 신민용 요청: "여름/겨울에 비시즌이 한 번씩 있으니
    상반기·하반기·비시즌 이렇게 1년에 비시즌이 2번 뜨면 좋겠다"]
    예전엔 여름(프리시즌, 1~3주)은 '비시즌'으로 뜨는데 겨울(국제대회
    구간, 44~52주)은 '국제대회 시즌'이라는 다른 문구로 떠서, 사용자
    입장에선 겨울 비시즌 표시가 아예 안 되는 것처럼 보였다. 이제 두
    구간 모두 동일하게 '비시즌'으로 표시하고, 국제대회가 실제로 열리는
    구간이라는 건 괄호로 부기해 정보 손실 없이 통일한다."""
    ps, pe = SEASON_PHASES["preseason1"]
    fs, fe = SEASON_PHASES["first_half"]; ss, se = SEASON_PHASES["second_half"]
    # [2026-12-13 카라바오컵 6번] 내 리그가 3주차에 개막하면(잉글랜드 1부) 그 주부터 상반기 — 다른 리그는 예전 그대로
    if first_week and first_week < fs and first_week <= week < fs:
        return "상반기"  if lang=="ko" else "First Half"
    if   ps <= week <= pe:  return "비시즌"  if lang=="ko" else "Off-Season"
    elif fs <= week <= fe:  return "상반기"  if lang=="ko" else "First Half"
    elif week < ss:         return "비시즌"  if lang=="ko" else "Mid-Season"
    elif week <= se:        return "하반기"  if lang=="ko" else "Second Half"
    else:                   return "비시즌 (국제대회)"  if lang=="ko" else "Off-Season (International)"